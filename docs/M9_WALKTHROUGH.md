# M9 walkthrough: the analyst dashboard, end to end

How to run the dashboard and test the whole flow on your machine: a risky payment arrives, a case opens, an analyst signs in, works the case and overrides the decision, and the override flows back to the merchant as an event.

Every step below was run on 2026-12-07 on the Windows dev PC. Commands are for PowerShell from the repo root unless noted (`make` equivalents work on Linux). Design: [ADR-045](DECISIONS.md). Recording of the flow: [`docs/demo/m9/`](demo/m9/).

## How it fits together
```
Browser ──cookie──▶ Next.js server (127.0.0.1:3001, backend/apps/web)
                     │  proxy.ts refreshes the Supabase session; every page/action verifies it (getClaims)
                     ├──▶ Supabase Auth (hosted project "LedgerGuard"): login only, issues ES256 tokens
                     └──Bearer token──▶ LedgerGuard API (127.0.0.1:8000)
                                         │ verifies the token against the project's JWKS
                                         │ role + tenant from app_metadata (ADR-038)
                                         └──▶ Postgres (local, 55432): cases, decisions, audit, outbox
Payments ──▶ API ──outbox──▶ Redpanda ──▶ investigator worker (opens + summarises cases, mock LLM, $0)
                                        └──▶ webhook-sender (merchant webhooks for overrides)
```
- **The browser never calls the API.** It gets HTML from the Next.js server and holds a session cookie. The only Supabase values it ever sees are the project URL and the *publishable* key.
- **Supabase stores only the user accounts.** All case and payment data stays in your local Postgres.

## 0. One-time setup
1. **Supabase project:** the `LedgerGuard` project already exists.
   - **Sign-up:** in the dashboard, Authentication → Sign In / Providers → turn **off** "Allow new users to sign up". Only the seed script creates users.
   - **Secret key:** copy it (Project Settings → API Keys → Secret keys) into **`.env.supabase-admin`** at the repo root. That file is git-ignored and read only by the seed script:
     ```
     LG_SUPABASE_URL=https://gmfkmcuhkbphtolehvhe.supabase.co
     LG_SUPABASE_SECRET_KEY=sb_secret_...
     ```
     Don't put it in `.env`: Compose passes `.env` into every container, and none of them need it.
2. **API auth.** In `.env`, point the API at the project's keys:
   ```
   LG_SUPABASE_JWKS_URL=https://gmfkmcuhkbphtolehvhe.supabase.co/auth/v1/.well-known/jwks.json
   LG_JWT_ISSUER=https://gmfkmcuhkbphtolehvhe.supabase.co/auth/v1
   ```
   With the JWKS URL set, HS256 dev tokens (`mint_dev_jwt.py`) no longer work. Remove the line to go back to them.
3. **Web app env.** `backend/apps/web/.env.local` (copy `.env.example`): the Supabase URL, the publishable key and `LG_API_URL=http://127.0.0.1:8000`; optionally `LG_PROMETHEUS_URL=http://127.0.0.1:9090` for the Overview's system-health panel (that is also the default).
4. **Install the web app.** `cd backend/apps/web; npm ci`. For the end-to-end test, also run `npx playwright install chromium`.

## 1. Start the stack
```powershell
./scripts/dev.ps1 up              # Postgres, Redis, Redpanda, observability
./scripts/dev.ps1 migrate
./scripts/dev.ps1 register-model  # once per database
docker compose --profile workers up -d outbox-publisher feature-updater investigator webhook-sender
./scripts/dev.ps1 api             # API on 127.0.0.1:8000 (leave running)
```
**Check:** `curl http://127.0.0.1:8000/readyz` returns `"status":"ready"`. Calling `/v1/investigations` without a token returns 401.

## 2. Create a merchant and send risky payments
```powershell
./scripts/dev.ps1 seed -Name m9-demo     # new merchant + 30 days of history; prints its API key ONCE
uv run --directory backend python scripts/demo_payments.py --api-key <key>
```
- **Expected output:** `18 payments: {'approve': 12, 'review': 3, 'decline': 3}`.
- **What happens next:** each review or decline writes a `transaction.evaluated` event to the outbox. The publisher sends it to Redpanda, the investigator opens a case (P1 = declined, P2 = review), and a mock AI summary follows ($0).
- **Find the tenant ID** for step 3: it's `tenant_id` on the merchant's `api_clients` row.

> **Backlog note (this PC):** the investigator was 749,130 events behind, all synthetic traffic from the M6 load tests. With approval, its read position was moved to the first demo payment. Nothing was deleted (ADR-045):
> ```
> docker compose stop investigator          # wait until `rpk group describe investigator` shows MEMBERS 0
> docker compose exec redpanda rpk group seek investigator --to <epoch-ms> --topics txn.events
> docker compose start investigator
> ```
> Old open cases then drain at about 50 per second with `docker compose --profile workers up -d --scale investigator=4 investigator`. The summariser claims cases with `SKIP LOCKED`, so replicas are safe.

## 3. Create the dashboard users
```powershell
uv run --directory backend python scripts/seed_dashboard_users.py --tenant-a <tenant-id-from-step-2>
```
| User | Role | Sees |
|---|---|---|
| `analyst-a@example.com` | analyst, tenant A | the demo merchant's cases |
| `analyst-b@example.com` | analyst, tenant B (a new, empty tenant) | nothing from tenant A |
| `admin@example.com` | admin | every tenant |

- **Passwords:** every run sets new random ones. They're printed once and saved to `backend/apps/web/e2e/.users.json` (git-ignored).
- **Role and tenant:** stored in `app_metadata`, which users can't edit.
- **No secret key?** `--emit-sql FILE` writes the same users as SQL, for the Supabase SQL editor or MCP.

**Verified result:** a token for analyst A returned 6 cases, analyst B 0 and admin 100 (one page). All tokens were ES256 and verified by the API.

## 4. Use the dashboard
```powershell
cd backend/apps/web
npm run dev -- -H 127.0.0.1 -p 3001       # or: npm run build; npm run start -- -H 127.0.0.1 -p 3001
```
Open http://127.0.0.1:3001.
1. **Sign in** as analyst A. Any console page (`/overview`, `/cases`, `/rules`) you open while signed out redirects to `/login`; `/` is the public landing page, with a Sign in link. A wrong password shows "Email or password is incorrect.", the same message whether or not the account exists.
2. **Queue (`/cases`):** declined payments (P1) come first, then reviews (P2), oldest first within each. You can filter by priority and status. Each row shows the decision, the status, one line of the AI summary (labelled *advisory*), the assignee and the age.
3. **Open a case (`/cases/<id>`).** The page shows:
   - **Header:** the amount (from integer minor units), the merchant, and "Engine *Review* → Now *Declined* (analyst override)" once overridden.
   - **AI summary:** advisory only. Each risk factor's citations jump to the evidence item they cite.
   - **Evidence:** scores, rule hits, features, this and earlier payments, merchant stats and handbook excerpts (`kb:` chunks).
   - **History:** a timeline of every action.
4. **Act on the case:**
   - **Assign to me**, then **Add note**.
   - **Approve** or **Decline**: a confirm dialog opens, because this overrides the engine's decision and closes the case.
   - **On a closed case:** only notes are allowed.
5. **Two tabs on the same case:** approve in one tab. Approving in the stale tab shows the API's 409 ("case is closed; only notes are allowed") and writes nothing.
6. **Tenant isolation:** sign in as analyst B and open analyst A's case URL. You get "Case not found". The API returns 404 for another tenant's case, so the page has no data to show. Because the page streams, the HTTP status stays 200 (documented Next.js behaviour). Every page is `noindex` anyway (root layout).
7. **Sign out:** in the account menu → Sign out. `/cases` redirects to login again.

Added in M9.1:
- **Landing page (`/`):** public, no sign-in. Every number on it comes from BENCHMARK.md, MODEL_CARD.md or LLM_COSTS.md (`lib/landing-facts.ts`). The live decision stream in the hero is an illustration on synthetic payments, decided with the released rules and thresholds.
- **Overview (`/overview`, the page you land on after sign-in):** decision mix and hourly series, top reason codes, case backlog and analyst actions for 1 h / 24 h / 7 d (`GET /v1/overview`), plus system health from Prometheus (throughput, hot-path p50/p93/p97/p99, outbox backlog, consumer lag). Admins also see LLM spend against the $2 budget.
- **Rules (`/rules`):** the rules, thresholds and model the engine serves right now (`GET /v1/risk/config`), read-only.

## 5. Check what an action wrote
```powershell
uv run --directory backend python scripts/show_case_trail.py <case-id>
```
Output for the case approved by the end-to-end test (abridged: times shortened, actions and audits folded onto one line each):
```
== decision history (append-only): 2
  03:38:21 | review  | rules@1.0+model@v1+thresholds@1.0                  | ['VELOCITY_5M']
  04:06:54 | approve | rules@1.0+model@v1+thresholds@1.0+analyst_override | ['VELOCITY_5M', 'ANALYST_OVERRIDE']
== case actions: 3        assign (open→open), note (open→open), approve (open→closed)
== audit events: 3        case.assign / case.note / case.approve by user:<supabase user id>
== override events (outbox): 1   transaction.decision_overridden | published: True
```
- **The engine's original decision is never changed.** The override is a new row, and the case actions and audit events are append-only.
- **Merchant notification:** the published event is what notifies the merchant. To watch it arrive, register a webhook endpoint (`POST /v1/webhook-endpoints` with the merchant's API key) and run `scripts/webhook_receiver.py`.

## 6. The automated flow (recorded)
```powershell
cd backend/apps/web
npx playwright test          # reuses a server on :3001, or builds and starts one
```
Three tests against the real stack, each recorded as video (names shortened):
| Test | Checks |
|---|---|
| signed-out visitors are sent to the login page | redirect, wrong-password message |
| analyst A triages a case | assign → note → approve (confirm dialog) → closed; the stale second tab gets the 409; sign out ends the session |
| analyst B cannot see analyst A's case | not-found UI, no case ID and no case data |

- **Result on 2026-12-07:** `3 passed (7.3s)`. With the M9.1 `console-pages.spec.ts` (landing, Overview, Rules) the full run is `5 passed, 4 skipped`; the skipped ones are the opt-in capture specs (`SCREENSHOTS=1`, `LANDING_ASSETS=1`).
- **Videos:** copied to `docs/demo/m9/` (1-login-guard, 2-analyst-a-triage, 3-stale-tab-409, 4-analyst-b-isolation).
- **Note on reruns:** every run approves one open case, so send more payments (step 2) when the queue runs out.
- **CI:** CI has no Supabase secret, so it doesn't run this. It runs lint, type check, production build and `npm audit` for the web app (`ci.yml` job `web`).

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| API returns 401 `DecodeError` for a real login | `LG_SUPABASE_JWKS_URL` / `LG_JWT_ISSUER` not set, or the API was started before you set them. Restart it. |
| Signed in, but "No dashboard access" | The user has no `role` in `app_metadata`. Run the seed script. A changed role appears after the token refreshes (sign out and in). |
| Queue empty for analyst A | Wrong `--tenant-a`, or the investigator hasn't opened the cases yet (check `rpk group describe investigator`). |
| "Summary in progress" for a long time | The summariser works on the highest priority first, then the oldest. Old open cases run first. Scale the investigator (step 2 note). |
| `seed_dashboard_users.py` says to set the key | `.env.supabase-admin` is missing or empty. |
