"""Webhook receiver stub: verifies LedgerGuard signatures and prints events (local demo).

    uv run python scripts/webhook_receiver.py --secret whsec_... --port 9009 [--fail-first 2]

Shows what a merchant must do: verify the signature and timestamp on the RAW body,
deduplicate by LedgerGuard-Event-Id (deliveries are at-least-once), answer 2xx fast.
``--fail-first N`` answers 503 to the first N requests to demonstrate retries.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from ledgerguard.domain.webhooks import SIGNATURE_HEADER, verify


def make_handler(secret: str, fail_first: int) -> type[BaseHTTPRequestHandler]:
    seen: set[str] = set()
    state = {"failures_left": fail_first}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if not verify(secret, self.headers.get(SIGNATURE_HEADER, ""), body, int(time.time())):
                self.send_response(400)
                self.end_headers()
                sys.stdout.write("REJECTED: bad signature or stale timestamp\n")
                return
            if state["failures_left"] > 0:
                state["failures_left"] -= 1
                self.send_response(503)
                self.end_headers()
                sys.stdout.write(
                    f"503 on purpose (attempt {self.headers.get('LedgerGuard-Attempt')})\n"
                )
                return
            event_id = self.headers.get("LedgerGuard-Event-Id", "")
            duplicate = event_id in seen
            seen.add(event_id)
            event = json.loads(body)
            sys.stdout.write(
                f"OK {event['type']} {event_id} attempt={self.headers.get('LedgerGuard-Attempt')}"
                f"{' (duplicate, ignored)' if duplicate else ''}\n"
            )
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="LedgerGuard webhook receiver stub")
    parser.add_argument("--secret", required=True)
    parser.add_argument("--port", type=int, default=9009)
    parser.add_argument("--fail-first", type=int, default=0)
    args = parser.parse_args()
    server = HTTPServer(("127.0.0.1", args.port), make_handler(args.secret, args.fail_first))
    sys.stdout.write(f"listening on http://127.0.0.1:{args.port}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
