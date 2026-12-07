# LedgerGuard analyst dashboard (M9)

Next.js 16 + Supabase Auth. Analysts work the investigation-case queue, read the advisory AI summary with its citations, and approve, decline, escalate, assign or annotate cases through the LedgerGuard API.

- **Design and security model:** [ADR-045](../../../docs/DECISIONS.md)
- **Run it and test the whole flow:** [docs/M9_WALKTHROUGH.md](../../../docs/M9_WALKTHROUGH.md)
- **Conventions for agents and contributors:** [CLAUDE.md](CLAUDE.md), which includes the frontend standards

```bash
cp .env.example .env.local   # Supabase URL + publishable key, LG_API_URL
npm ci
npm run dev -- -H 127.0.0.1 -p 3001
npx playwright test          # end-to-end flow against the running stack
```
