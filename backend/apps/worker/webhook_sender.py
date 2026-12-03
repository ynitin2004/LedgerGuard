"""webhook-sender role (M5): fan out events to endpoints, deliver signed, retry, give up."""

from __future__ import annotations

import asyncio

import httpx

from ledgerguard.application.webhooks import WebhookFanout, WebhookSender
from ledgerguard.config import Settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.observability.logging import get_logger

log = get_logger(__name__)


async def run_webhook_sender(settings: Settings, stop: asyncio.Event) -> None:
    from apps.api.main import webhook_url_checker
    from apps.worker.events import ConsumerRunner, _sleep
    from ledgerguard.infrastructure.kafka import KafkaPublisher, ensure_topics

    if settings.webhook_master_key is None:
        raise SystemExit("webhook-sender needs LG_WEBHOOK_MASTER_KEY")
    ensure_topics(settings.kafka_bootstrap_servers)
    engine = create_engine(settings)
    # No redirects: a 3xx to an internal address would bypass the SSRF check.
    http = httpx.AsyncClient(timeout=settings.webhook_timeout_s, follow_redirects=False)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        fanout = WebhookFanout()
        consumer = ConsumerRunner(
            fanout.name,
            fanout,
            factory,
            settings.kafka_bootstrap_servers,
            KafkaPublisher(settings.kafka_bootstrap_servers, fanout.name),
        )
        sender = WebhookSender(
            factory,
            http,
            settings.webhook_master_key.get_secret_value(),
            webhook_url_checker(settings),
        )

        async def send_loop() -> None:
            while not stop.is_set():
                try:
                    if not await sender.run_once():
                        await _sleep(stop, 1.0)
                except Exception:
                    log.exception("webhook.send_loop_failed")
                    await _sleep(stop, 5.0)

        log.info("worker.started", role="webhook-sender")
        await asyncio.gather(consumer.run(stop), send_loop())
    finally:
        await http.aclose()
        await engine.dispose()
