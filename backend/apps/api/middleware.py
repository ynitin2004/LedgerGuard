"""Request body size limit (blueprint security baseline), as pure ASGI middleware.

Rejects with 413 before the body is parsed: early when ``Content-Length`` is too large,
and while streaming when a chunked body grows past the limit.
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ledgerguard.observability.correlation import HEADER_NAME


class BodyTooLargeError(Exception):
    pass


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for name, value in scope["headers"]:
            if name == b"content-length" and value.isdigit() and int(value) > self.max_bytes:
                await self._reject(scope, send)
                return
        seen = 0

        async def limited_receive() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise BodyTooLargeError
            return message

        try:
            await self.app(scope, limited_receive, send)
        except BodyTooLargeError:
            await self._reject(scope, send)

    async def _reject(self, scope: Scope, send: Send) -> None:
        cid = (scope.get("state") or {}).get("correlation_id")
        body = {
            "type": "urn:ledgerguard:problem:payload-too-large",
            "title": "Request body too large",
            "status": 413,
            "detail": f"The limit is {self.max_bytes} bytes.",
            "instance": scope.get("path"),
        }
        if cid:
            body["correlation_id"] = cid
        raw = json.dumps(body).encode()
        headers = [
            (b"content-type", b"application/problem+json"),
            (b"content-length", str(len(raw)).encode()),
        ]
        if cid:
            headers.append((HEADER_NAME.encode(), str(cid).encode()))
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": raw})
