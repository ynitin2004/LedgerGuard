# LedgerGuard AI task runner (Linux/macOS/CI/EC2).
# Windows equivalent with identical targets: ./scripts/dev.ps1 <target>
# Python code lives in backend/; uv commands run there (uv --directory backend).
.DEFAULT_GOAL := help
.PHONY: help env install up down down-volumes ps logs db-role migrate api worker-janitor api-client train train-v2 evaluate-models train-challenger register-model seed demo-setup demo-merchant simulate-outcomes model-metrics verify-decisions ingest-corpus eval-retrieval eval-rag eval-rag-matrix rag-up rag-bench rag-cold-start image bench-up workers-up reconcile replay-dlq webhook-redeliver activate-model rollback-model load load-soak load-mixed chaos bench-check test test-linux test-unit lint fmt typecheck check

help:  ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

env:  ## Create .env from .env.example if missing
	@test -f .env || cp .env.example .env

install:  ## Install locked dependencies into .venv
	uv sync --frozen --directory backend

up: env  ## Start local infrastructure and wait until healthy
	docker compose up -d --wait --wait-timeout 180

down:  ## Stop local infrastructure (data kept)
	docker compose --profile bench down

down-volumes:  ## Stop local infrastructure and DELETE its data
	docker compose --profile bench down -v

ps:  ## Show service health
	docker compose ps

logs:  ## Tail infrastructure logs
	docker compose logs -f --tail 100

db-role: env  ## Give the runtime DB role a login (only needed for volumes created before M1)
	docker compose exec -T postgres sh /docker-entrypoint-initdb.d/10-app-role.sh

migrate: env  ## Apply database migrations
	uv run --directory backend python -m alembic -c migrations/alembic.ini upgrade head

api: env  ## Run the API with reload on http://127.0.0.1:8000
	uv run --directory backend python -m uvicorn --factory apps.api.main:create_app --reload --host 127.0.0.1 --port 8000

worker-janitor: env  ## Run the janitor worker (purges expired idempotency keys)
	uv run --directory backend python -m apps.worker janitor

api-client: env  ## Create an API client: make api-client NAME=demo
	uv run --directory backend python scripts/create_api_client.py --name $(or $(NAME),demo)

train:  ## Train the risk model on synthetic data -> models/lr-v1.json (needs numpy)
	uv run --directory backend python scripts/train_model.py

train-v2:  ## M11: lr-v2 (device features) + with/without comparison -> models/lr-v2.json (needs numpy)
	uv run --directory backend python scripts/train_model.py --model-version v2 --rules-version 1.1

evaluate-models:  ## M12: challengers, calibration, cohorts, threshold search (ADR-048; needs numpy, lightgbm)
	uv run --directory backend python scripts/evaluate_models.py

train-challenger:  ## M12: LightGBM shadow challenger -> models/lgbm-v3.json, pure-Python trees (needs numpy, lightgbm)
	uv run --directory backend python scripts/train_challenger.py

register-model: env  ## Register lr-v1 (replay), lr-v2 (active) and lgbm-v3 (shadow, M12) (schema owner)
	uv run --directory backend python scripts/register_model.py models/lr-v1.json
	uv run --directory backend python scripts/register_model.py models/lr-v2.json --activate
	uv run --directory backend python scripts/register_model.py models/lgbm-v3.json --shadow

seed: env  ## Seed 30 days of synthetic history for a new client: make seed NAME=demo
	uv run --directory backend python scripts/seed_history.py --name $(or $(NAME),demo)

demo-setup: env  ## ADR-055: demo merchant client + history + live stream (once; then set LG_DEMO_TENANT_ID)
	uv run --directory backend python scripts/demo_merchant.py setup

demo-merchant: env  ## ADR-055: run the demo merchant (the console's Demo traffic panel starts and attacks it)
	uv run --directory backend python scripts/demo_merchant.py run

simulate-outcomes: env  ## M13: new client, 120 days of history + outcomes arrived by now: make simulate-outcomes NAME=m13
	uv run --directory backend python scripts/simulate_outcomes.py history --name $(or $(NAME),m13) --truth evals/results/$(or $(NAME),m13)-history-labels.jsonl

model-metrics: env  ## M13: weekly metrics of the active and shadow models, appended to model_metric_snapshots: make model-metrics CLIENT_ID=<uuid>
	uv run --directory backend python scripts/model_metrics.py --client-id $(CLIENT_ID)

verify-decisions: env  ## Replay every stored decision; fails on any mismatch
	uv run --directory backend python scripts/verify_decisions.py

ingest-corpus: env  ## Sync corpus, chunks and embeddings (owner; idempotent): ARGS="--no-embed --chunkers none"
	uv run --directory backend python scripts/ingest_corpus.py $(ARGS)

eval-retrieval: env  ## Retrieval eval on the golden set: recall@6, MRR, latency p50/p93/p97/p99
	uv run --directory backend python scripts/eval_retrieval.py

eval-rag: env  ## M8 gate: the selected RAG pipeline vs evals/baseline.json (fails on a >3-point drop)
	uv run --directory backend python scripts/eval_rag.py --config recursive/hybrid_rerank --repeat 1 --gate evals/baseline.json

eval-rag-matrix: env  ## M8 chunker x retriever matrix -> evals/results/m8-matrix.json
	uv run --directory backend python scripts/eval_rag.py --out evals/results/m8-matrix.json

rag-up: env  ## Build and start the internal retrieval service (models loaded once) on 127.0.0.1:8002
	docker compose --profile rag build rag-bench
	docker compose --profile rag up -d --wait rag

rag-bench: env  ## Service latency over HTTP, 600 sequential requests (p50/p93/p97/p99)
	docker compose --profile rag run --rm rag-bench /opt/venv/bin/python scripts/bench_rag_service.py --url http://rag:8000 --repeat 10 --out evals/results/m81-service-v1-linux.json

rag-cold-start: env  ## Retrieval service cold start, 3 runs
	bash scripts/rag_cold_start.sh 3

image:  ## Build the app image (API + workers)
	docker build -f infra/api/Dockerfile -t ledgerguard-app:local .

bench-up: env image  ## Containerised API (4 workers) on 127.0.0.1:8001 + event workers
	docker compose --profile bench up -d --no-build --wait api outbox-publisher feature-updater shadow-scorer

workers-up: env image  ## Start the event workers (outbox-publisher, feature-updater, shadow-scorer)
	docker compose --profile workers up -d --no-build outbox-publisher feature-updater shadow-scorer

reconcile: env  ## Every published outbox event in each consumer's inbox (fails if not)
	docker compose --profile workers run --rm --no-deps feature-updater /opt/venv/bin/python -m apps.worker reconcile --strict

webhook-redeliver: env  ## One more attempt for a dead webhook delivery: make webhook-redeliver DELIVERY=<id>  (or DELIVERY=all), OPERATOR=<name>
	uv run --directory backend python -m apps.worker webhook-redeliver --operator $(or $(OPERATOR),cli) $(if $(filter all,$(DELIVERY)),--all,--delivery-id $(DELIVERY))

activate-model: env  ## M12: make activate-model VERSION=v2 OPERATOR=<name> (every API process within 5 s; audited)
	uv run --directory backend python scripts/activate_model.py --version $(VERSION) --operator $(or $(OPERATOR),cli)

rollback-model: env  ## M12: reactivate the previous model version: make rollback-model OPERATOR=<name> (audited)
	uv run --directory backend python scripts/activate_model.py --rollback --operator $(or $(OPERATOR),cli)

replay-dlq: env  ## Replay dead-lettered events: make replay-dlq EVENT=<id>  (or EVENT=all)
	docker compose --profile workers run --rm --no-deps feature-updater /opt/venv/bin/python -m apps.worker replay-dlq $(if $(filter all,$(EVENT)),--all,--event-id $(EVENT))

load: env  ## k6 hot path: LOAD_API_KEY=<key from make seed> make load (LOAD_RATE, LOAD_DURATION)
	docker compose --profile bench run --rm --no-deps k6 run --summary-export /load/results/hot-latest.json /load/transactions.js

load-soak: env  ## k6 soak: 100 RPS for 10 min (LOAD_API_KEY required)
	LOAD_RATE=$${LOAD_RATE:-100} LOAD_DURATION=$${LOAD_DURATION:-10m} docker compose --profile bench run --rm --no-deps k6 run --summary-export /load/results/soak-latest.json /load/transactions.js

load-mixed: env  ## k6 mixed reads + writes; mints an analyst token for the key's tenant
	LOAD_ANALYST_TOKEN=$$(uv run --directory backend python scripts/mint_dev_jwt.py --role analyst --api-key "$$LOAD_API_KEY") \
	docker compose --profile bench run --rm --no-deps k6 run --summary-export /load/results/mixed-latest.json /load/mixed.js

chaos:  ## FAILURE_MATRIX drill under load (after bench-up): LOAD_API_KEY=<key> make chaos
	python3 scripts/chaos.py --api-key "$$LOAD_API_KEY"

bench-check:  ## Regression check (ADR-054): BASE="b1.txt b2.txt b3.txt" RUNS="c1.txt c2.txt c3.txt" make bench-check; same session, interleaved. Without BASE: the M15 fixed file (record only)
	@if [ -n "$(BASE)" ]; then python3 scripts/bench_regression.py compare --baseline $(BASE) --candidate $(RUNS); \
	else python3 scripts/bench_regression.py check $(RUNS); fi

test:  ## All tests (integration tests need Docker)
	uv run --directory backend python -m pytest

test-linux:  ## Full test suite inside Linux (hosts where Kafka/numpy wheels cannot load)
	docker build -q -t ledgerguard-ml:local infra/ml
	docker run --rm -v "$$PWD:/repo" -v ledgerguard-uv-cache:/root/.cache/uv -v /var/run/docker.sock:/var/run/docker.sock -e TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal -e TESTCONTAINERS_RYUK_DISABLED=true -w /repo/backend ledgerguard-ml:local uv run --frozen python -m pytest -p no:cacheprovider

test-unit:  ## Unit tests only (no Docker)
	uv run --directory backend python -m pytest -m "not integration"

lint:  ## Ruff lint + format check
	uv run --directory backend python -m ruff check .
	uv run --directory backend python -m ruff format --check .

fmt:  ## Apply Ruff fixes and formatting
	uv run --directory backend python -m ruff check --fix .
	uv run --directory backend python -m ruff format .

typecheck:  ## mypy (strict)
	uv run --directory backend python -m mypy

check: lint typecheck test  ## Everything CI runs
