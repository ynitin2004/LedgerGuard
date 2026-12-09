"""Worker entrypoint: ``python -m apps.worker <role> [options]``.

Roles: ``janitor`` (M1); ``outbox-publisher``, ``feature-updater``, ``replay-dlq``,
``reconcile`` (M3); ``investigator``, ``investigate-once``, ``case``, ``llm-spend`` (M4);
``webhook-sender`` (M5); ``rag-ingest`` (M8); ``shadow-scorer`` (M12).

Kafka roles need confluent-kafka, which only loads on Linux on the primary dev PC:
run them with ``docker compose --profile workers up`` (ADR-022).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
import sys
from collections.abc import Awaitable, Callable, Sequence
from uuid import UUID

from apps.worker.janitor import run_janitor
from ledgerguard.config import Settings, get_settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.observability.logging import configure_logging, get_logger
from ledgerguard.observability.tracing import configure_process_telemetry

log = get_logger(__name__)


async def _until_signalled(work: Callable[[asyncio.Event], Awaitable[None]]) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        # Not supported by the Windows event loop (Ctrl+C raises there instead).
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    await work(stop)


async def _publisher(settings: Settings, stop: asyncio.Event) -> None:
    from apps.worker.events import run_publisher
    from ledgerguard.infrastructure.kafka import KafkaPublisher, ensure_topics

    ensure_topics(settings.kafka_bootstrap_servers)
    engine = create_engine(settings)
    try:
        uow_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        publisher = KafkaPublisher(settings.kafka_bootstrap_servers, "outbox-publisher")
        log.info("worker.started", role="outbox-publisher")
        await run_publisher(uow_factory, publisher, stop)
    finally:
        await engine.dispose()


async def _feature_updater(settings: Settings, stop: asyncio.Event) -> None:
    from apps.worker.events import ConsumerRunner
    from ledgerguard.application.events import FeatureUpdater
    from ledgerguard.infrastructure.kafka import KafkaPublisher, ensure_topics
    from ledgerguard.infrastructure.redis import RedisVelocityStore, create_redis

    ensure_topics(settings.kafka_bootstrap_servers)
    engine = create_engine(settings)
    # Background worker: a slower Redis timeout than the hot path is fine here.
    redis = create_redis(settings.redis_url, timeout_s=1.0)
    try:
        uow_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        handler = FeatureUpdater(RedisVelocityStore(redis))
        runner = ConsumerRunner(
            handler.name,
            handler,
            uow_factory,
            settings.kafka_bootstrap_servers,
            KafkaPublisher(settings.kafka_bootstrap_servers, handler.name),
        )
        log.info("worker.started", role=handler.name)
        await runner.run(stop)
    finally:
        await redis.aclose()
        await engine.dispose()


async def _shadow_scorer(settings: Settings, stop: asyncio.Event) -> None:
    from apps.worker.events import ConsumerRunner
    from ledgerguard.application.shadow import CachedShadowModel, ShadowScorer
    from ledgerguard.infrastructure.kafka import KafkaPublisher, ensure_topics

    ensure_topics(settings.kafka_bootstrap_servers)
    engine = create_engine(settings)
    try:
        uow_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        handler = ShadowScorer(CachedShadowModel(uow_factory))
        runner = ConsumerRunner(
            handler.name,
            handler,
            uow_factory,
            settings.kafka_bootstrap_servers,
            KafkaPublisher(settings.kafka_bootstrap_servers, handler.name),
        )
        log.info("worker.started", role=handler.name)
        await runner.run(stop)
    finally:
        await engine.dispose()


async def _replay(settings: Settings, event_id: str | None) -> None:
    from apps.worker.events import replay_dlq
    from ledgerguard.infrastructure.kafka import KafkaPublisher

    count = await replay_dlq(
        settings.kafka_bootstrap_servers,
        KafkaPublisher(settings.kafka_bootstrap_servers, "replay-dlq"),
        event_id=event_id,
    )
    sys.stdout.write(f"replayed {count} message(s) from the DLQ to the retry topic\n")


# Every consumer that must see every event (shadow-scorer since M12).
RECONCILED_CONSUMERS = ("feature-updater", "shadow-scorer")

# Per consumer: published outbox events it processed, events it is missing, and events it
# could never read. The last were published before the topic retention (Redpanda default
# 7 days, counted from the message's publish time) AND before the first event the consumer
# processed: a consumer added to a long-lived stack (shadow-scorer, M12). On a fresh stack,
# as in CI, the set is empty and every event is checked.
COVERAGE_SQL = """
WITH first_seen AS (
    SELECT coalesce(min(o.published_at), '-infinity') AS since
    FROM consumer_inbox i JOIN outbox_events o ON o.event_id = i.event_id
    WHERE i.consumer_name = :consumer
), events AS (
    SELECT i.event_id IS NOT NULL AS seen,
           o.published_at < f.since AND o.published_at < now() - interval '7 days' AS unreadable
    FROM outbox_events o
    CROSS JOIN first_seen f
    LEFT JOIN consumer_inbox i ON i.consumer_name = :consumer AND i.event_id = o.event_id
    WHERE o.published_at IS NOT NULL
)
SELECT count(*) FILTER (WHERE seen),
       count(*) FILTER (WHERE NOT seen AND NOT unreadable),
       count(*) FILTER (WHERE NOT seen AND unreadable)
FROM events
"""


async def _reconcile(settings: Settings, strict: bool) -> int:
    """Every outbox event published, and in the inbox of every consumer (exactly once by PK)."""
    from sqlalchemy import text

    coverage_sql = text(COVERAGE_SQL)

    from ledgerguard.events.schemas import TOPIC_DLQ, TOPIC_EVENTS
    from ledgerguard.infrastructure.kafka import end_offsets

    # A full scan of the outbox and the inboxes: more than the 5 s hot-path query timeout.
    engine = create_engine(settings.model_copy(update={"db_command_timeout_s": 300.0}))
    try:
        async with engine.connect() as conn:
            counts = (
                await conn.execute(
                    text(
                        "SELECT count(*), count(*) FILTER (WHERE published_at IS NULL) "
                        "FROM outbox_events"
                    )
                )
            ).one()
            coverage = {
                name: (await conn.execute(coverage_sql, {"consumer": name})).one()
                for name in RECONCILED_CONSUMERS
            }
    finally:
        await engine.dispose()
    outbox, unpublished = int(counts[0]), int(counts[1])
    sent = end_offsets(settings.kafka_bootstrap_servers, TOPIC_EVENTS)
    dead = end_offsets(settings.kafka_bootstrap_servers, TOPIC_DLQ)
    # Set inclusion, not counts: the janitor purges old outbox rows while inbox rows stay,
    # so equal counts proved nothing on a long-lived stack (M12).
    ok = unpublished == 0 and all(int(row[1]) == 0 for row in coverage.values())
    lines = [
        f"outbox events:                {outbox}\n",
        f"  still unpublished:          {unpublished}\n",
        # Not compared with the outbox: offsets only grow, the janitor shrinks the outbox.
        f"messages on {TOPIC_EVENTS}:      {sent}\n",
    ]
    for name, (processed, missing, unreadable) in coverage.items():
        lines.append(f"{'processed by ' + name + ':':<30}{processed} (missing: {missing})\n")
        if unreadable:
            lines.append(
                f"  not checked:                {unreadable} (past topic retention before "
                f"{name} first ran)\n"
            )
    lines.append(f"dead-lettered:                {dead}\n")
    unchecked = any(int(row[2]) for row in coverage.values())
    if not ok:
        lines.append("NOT RECONCILED\n")
    else:
        scope = "every checked event" if unchecked else "every event"
        lines.append(f"RECONCILED: {scope} published and processed exactly once\n")
    sys.stdout.write("".join(lines))
    return 0 if ok or not strict else 1


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m apps.worker")
    roles = parser.add_subparsers(dest="role", required=True)

    janitor = roles.add_parser(
        "janitor", help="purge expired idempotency records and old outbox/inbox rows"
    )
    janitor.add_argument("--once", action="store_true", help="run one pass and exit")
    janitor.add_argument("--interval", type=float, default=300.0, help="seconds between passes")
    janitor.add_argument("--batch-size", type=int, default=1000)

    roles.add_parser("investigator", help="open cases from txn.events and summarise them (M4)")
    once = roles.add_parser("investigate-once", help="summarise up to N open cases, then exit")
    once.add_argument("--limit", type=int, default=3)
    case = roles.add_parser("case", help="print the investigation case of a transaction")
    case.add_argument("--transaction-id", type=UUID, required=True)
    roles.add_parser("llm-spend", help="print cumulative recorded LLM spend (USD)")
    roles.add_parser("webhook-sender", help="fan out events to webhook endpoints and deliver (M5)")
    ingest = roles.add_parser(
        "rag-ingest", help="sync the retrieval corpus, chunks and embeddings (owner, M8)"
    )
    ingest.add_argument("--chunkers", nargs="+", default=None, help="default: all")
    ingest.add_argument("--no-embed", action="store_true", help="lexical chunks only")
    roles.add_parser("outbox-publisher", help="publish the transactional outbox to Kafka")
    roles.add_parser("feature-updater", help="consume txn.events into Redis velocity windows")
    roles.add_parser("shadow-scorer", help="score each decision with the shadow model (M12)")
    reconcile = roles.add_parser(
        "reconcile", help="every published outbox event in each consumer's inbox"
    )
    reconcile.add_argument("--strict", action="store_true", help="exit 1 if not reconciled")
    replay = roles.add_parser("replay-dlq", help="send dead-lettered events back for retry")
    target = replay.add_mutually_exclusive_group(required=True)
    target.add_argument("--event-id")
    target.add_argument("--all", action="store_true")

    redeliver = roles.add_parser(
        "webhook-redeliver", help="one more attempt for dead webhook deliveries (F11)"
    )
    which = redeliver.add_mutually_exclusive_group(required=True)
    which.add_argument("--delivery-id", type=UUID)
    which.add_argument("--all", action="store_true")
    redeliver.add_argument("--operator", default="cli", help="name recorded in the audit log")

    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    if args.role == "janitor":
        asyncio.run(
            run_janitor(
                settings, once=args.once, interval_s=args.interval, batch_size=args.batch_size
            )
        )
    elif args.role == "outbox-publisher":
        configure_process_telemetry(settings, "ledgerguard-outbox-publisher")
        asyncio.run(_until_signalled(lambda stop: _publisher(settings, stop)))
    elif args.role == "feature-updater":
        configure_process_telemetry(settings, "ledgerguard-feature-updater")
        asyncio.run(_until_signalled(lambda stop: _feature_updater(settings, stop)))
    elif args.role == "shadow-scorer":
        configure_process_telemetry(settings, "ledgerguard-shadow-scorer")
        asyncio.run(_until_signalled(lambda stop: _shadow_scorer(settings, stop)))
    elif args.role == "replay-dlq":
        asyncio.run(_replay(settings, None if args.all else args.event_id))
    elif args.role == "webhook-redeliver":
        from ledgerguard.application.webhooks import redeliver_dead

        async def run_redeliver() -> list[tuple[UUID, UUID, int]]:
            engine = create_engine(settings)
            try:
                factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
                return await redeliver_dead(
                    factory, None if args.all else args.delivery_id, args.operator
                )
            finally:
                await engine.dispose()

        scheduled = asyncio.run(run_redeliver())
        for new_id, event_id, attempt in scheduled:
            sys.stdout.write(f"scheduled {new_id}: event {event_id}, attempt {attempt}\n")
        sys.stdout.write(f"{len(scheduled)} delivery(ies) scheduled\n")
        if not args.all and not scheduled:
            sys.exit(
                "not scheduled: no such dead delivery, a later attempt exists, "
                "or the endpoint is disabled"
            )
    elif args.role == "investigator":
        from apps.worker.investigator import run_investigator

        configure_process_telemetry(settings, "ledgerguard-investigator")
        asyncio.run(_until_signalled(lambda stop: run_investigator(settings, stop)))
    elif args.role == "webhook-sender":
        from apps.worker.webhook_sender import run_webhook_sender

        configure_process_telemetry(settings, "ledgerguard-webhook-sender")
        asyncio.run(_until_signalled(lambda stop: run_webhook_sender(settings, stop)))
    elif args.role == "investigate-once":
        from apps.worker.investigator import investigate_once

        outcomes = asyncio.run(investigate_once(settings, args.limit))
        for o in outcomes:
            sys.stdout.write(f"{o.status} after {o.attempts} attempt(s) {o.error or ''}\n")
        sys.stdout.write(f"{len(outcomes)} case(s) processed\n")
    elif args.role == "case":
        from apps.worker.investigator import show_case

        asyncio.run(show_case(settings, args.transaction_id))
    elif args.role == "llm-spend":
        from apps.worker.investigator import llm_spend

        async def spend() -> str:
            engine = create_engine(settings)
            try:
                return await llm_spend(SqlAlchemyUnitOfWorkFactory(create_session_factory(engine)))
            finally:
                await engine.dispose()

        sys.stdout.write(f"cumulative LLM spend: ${asyncio.run(spend())}\n")
    elif args.role == "rag-ingest":
        from apps.worker.rag import rag_ingest
        from ledgerguard.application.retrieval import CHUNKERS

        lines = asyncio.run(
            rag_ingest(settings, args.chunkers or CHUNKERS, embed=not args.no_embed)
        )
        for line in lines:
            sys.stdout.write(line + "\n")
    elif args.role == "reconcile":
        sys.exit(asyncio.run(_reconcile(settings, args.strict)))


if __name__ == "__main__":
    main()
