@AGENTS.md

# LedgerGuard analyst dashboard (M9, ADR-045)

Next.js 16 (App Router) + Supabase Auth (hosted project, login only). All LedgerGuard data comes from the FastAPI analyst API. The **Next.js server** calls it with the user's access token (`lib/api.ts`), and the browser never calls the API directly. The root `CLAUDE.md` rules still apply.

## Layers (don't bypass them)
- `proxy.ts` + `lib/supabase/proxy.ts`: refreshes the session cookie and redirects signed-out users to `/login`. This check is optimistic only.
- `lib/session.ts`: `getAnalyst()` / `requireAnalyst()`. Every page and server action verifies the session here. Role and tenant come **only** from `app_metadata`.
- `lib/api.ts`: the typed, server-only API client. `lib/types.ts` holds the API shapes.
- Server actions: `app/login/actions.ts` (login, logout) and `app/cases/[id]/actions.ts` (case actions).
- Secrets: only `NEXT_PUBLIC_SUPABASE_URL` and the **publishable** key reach the browser. The Supabase secret key is used only by `backend/scripts/seed_dashboard_users.py` and never appears here.

## Frontend Development Standards (user's standing rule)
Whenever building frontend UI:
1. Use the frontend-design skill for visual direction.
2. Use UI UX Pro Max for design-system decisions, typography, colours and UX.
3. Prefer shadcn/ui components over reinventing existing components.
4. Follow Vercel React best practices for component architecture and performance.
5. Apply Emil Kowalski's animation and interaction principles.
6. Build responsive, accessible, production-quality interfaces.
7. Avoid generic AI-generated designs, excessive gradients, unnecessary glassmorphism and repetitive card layouts.
8. Prioritise consistency, visual hierarchy, clean spacing and polished interactions.
9. Reuse existing project components and design tokens.
10. Test the final UI at desktop, tablet and mobile sizes.

## Commands (run inside `backend/apps/web`)
```
npm run dev -- -H 127.0.0.1 -p 3001   # http://127.0.0.1:3001 (Grafana owns 3000)
npm run lint                # eslint
npm run typecheck           # next typegen + tsc (route types first)
npm run build               # production build
npx playwright test         # end-to-end flow (needs the stack, seeded users)
SCREENSHOTS=1 npx playwright test screenshots          # review screenshots, 3 sizes -> e2e/screenshots/
LANDING_ASSETS=1 npx playwright test landing-assets    # recapture public/landing/ console images
```

The landing page (`/`) is public and light; the console behind sign-in is dark. Numbers on the landing page come only from `lib/landing-facts.ts`, which quotes repository results (BENCHMARK.md, MODEL_CARD.md, LLM_COSTS.md). Never add a number there that a repo script didn't produce.
