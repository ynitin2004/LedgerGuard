# Handoff to a new machine (written 2026-12-04, after M8.1)

This note is for a Claude Code (or Codex) session on a new machine. It holds what the first machine knew that git does not. The steps themselves are in the one-time section at the top of `CLAUDE.md`. Once setup is done, save the "Standing rules" below into your own memory, then delete this folder in the setup commit.

## State at handoff
- **Milestones:** M0–M8.1 are done. CI (both `ci` and `evals`) was green on every M8.1 commit, up to and including the one that added this folder.
- **Next milestone:** M9, the analyst dashboard. **Do not start it without the user's approval.** M10 (AWS EC2 deployment) comes after it, with the same rule.
- **Waiting on the user:** the human review of 40 judged claims, in `backend/evals/human_review/m81-claims.csv`. The user fills in the `human` column with yes/no; then run `uv run --directory backend python scripts/sample_claims_for_review.py score` and add the judge–human agreement to the ADR-044 outcome and to BENCHMARK.md (M8.1).
- **Spent:** Golden v2 has been evaluated twice, as ADR-044 allows. Don't tune against it. Any further retrieval tuning needs a new test set (v3).

## What git doesn't carry, and how to restore it
| What | How |
|---|---|
| `.env` (OpenAI key, secrets) | `cp .env.example .env` (`dev.ps1 up` does this). **The user enters the key themselves.** Never ask them to paste it in chat, and never print or commit it. |
| Postgres data | Rebuild it: `up`, `migrate`, `register-model`, `ingest-corpus`. Everything comes from the repo. |
| **LLM spend ledger** | `uv run --directory backend python scripts/import_llm_ledger.py` imports `docs/handoff/llm_usage.csv`. The file is refreshed with `--export` before any Docker reset ([DOCKER_RESET.md](../DOCKER_RESET.md)); as of 2026-12-17 it has 803 rows totalling **$0.433999**. Without this, the $2 budget guard would start again at $0. The import is idempotent. Check with `python -m apps.worker llm-spend`. |
| fastembed models | Downloaded on first use, or baked in by `dev.ps1 rag-up`. |
| Claude's memory | Rebuild it from "Standing rules" below. |
| Logins | Supabase MCP: `/mcp` → supabase → Authenticate. `gh auth login`, if `gh` is installed (ask first; it's a system install). |

## Standing rules (user preferences, saved as memory on the first machine)
- **Git identity:** commit only as `ynitin2004` / `ynitin2004@users.noreply.github.com`, set repo-locally. Never use a work or company email in commits, docs or external requests.
- **Commits and pushes:** pushing to GitHub is fine. After a milestone or phase, push and keep watching CI until it's green, then have **one** subagent check that the docs agree with the code and the result files. Fix what it finds.
- **Design before code:** for a new milestone or target, explain the design in chat first and wait for approval. Record settled choices as ADRs in `docs/DECISIONS.md`.
- **Benchmarks:** always report p50, p93, p97 and p99. BENCHMARK.md and MODEL_CARD.md hold only numbers produced by repo scripts. If a number was computed ad hoc, turn the computation into a script first.
- **LLM budget:**
  - **Limits:** $2 total for the whole project, and $0.25 a day.
  - **Before paid runs:** check the model's price on the provider's page, announce a cost estimate, and get approval.
  - **After every phase:** report that phase's cost and the cumulative cost, and update `docs/LLM_COSTS.md`.
  - **Remaining at handoff:** $1.816917.
- **RAG targets (ADR-044):**
  - recall@6 ≥ 0.85
  - MRR ≥ 0.93
  - hit@6 ≥ 0.97 (**not met**: 0.967)
  - p99 ≤ 300 ms
  - faithfulness ≥ 0.97 (1.000 as reported by the judge, pending human review)
- **Milestone end:** write a LinkedIn post draft and a summary, as two separate files in `docs/updates/`.
- **Supabase:** local only. Nothing goes to the cloud project unless the user asks.
- **Always ask before:** system installs, deleting data, changing settled architecture, or adding paid services.
