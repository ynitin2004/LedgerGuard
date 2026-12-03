Two milestones of **LedgerGuard**, my payment-risk platform, shipped today.

**M4: an AI investigator that isn't allowed to make things up, on a $2 budget.**
When a payment is reviewed or declined, an LLM (gpt-5.4-nano) writes a case summary for a human analyst, but every claim must cite an evidence ID that exists. Fabricated citations are rejected; timeouts and errors fall back to a human. The AI runs under a database role that physically cannot change a decision. A hard budget is enforced in Postgres ($2 all-time, $0.25 a day): about $0.0005 per case, half a cent for the whole milestone.

**M5: the analyst side and merchant webhooks.**
🔐 Analysts log in with Supabase. Tokens are fully verified, and role and tenant come only from admin-controlled claims. Another tenant's case is a 404, not a hint that it exists.
🧾 Case actions run through a state machine. Approving or declining **adds** a decision row and never edits history. Every action is audited, and the merchant is notified.
📬 Webhooks are HMAC-signed with replay protection, secrets are derived (never stored), URLs are SSRF-checked before every send, and failed deliveries retry at 10 s, 1 min, 5 min, 30 min and then stop. The schedule is asserted in tests.

The bug I'm happiest I caught: a library was used at runtime but declared only for development. All 196 tests passed, yet the production image wouldn't start. CI now imports every entrypoint inside the real image.

Hot path is still 200 requests/second at p99 ≈ 45–63 ms.

🔗 github.com/ynitin2004/LedgerGuard

#SystemDesign #BackendEngineering #AIEngineering #Security #FinTech
