The most important screen in my fraud dashboard is the one where an analyst gets an error.

Milestone 9 of LedgerGuard, my payment-risk side project: the analyst dashboard. Analysts sign in, work a queue of flagged payments, read an AI summary of each case, and approve or decline. Doing either overrides the engine's decision.

A few choices I made on purpose:
🔐 The browser never calls the API. A Next.js server forwards the analyst's login token, and the API checks it again on its own. Each analyst's company comes from data the user can't edit.
📎 The AI summary sits in a dashed box marked "advisory". Every claim in it links to the evidence it cites, and the AI can't change a decision.
🧾 An override never edits history. It adds a new decision row, an audit entry and an event that tells the merchant.

The test I like most: open the same case in two tabs and approve it in the first. When you approve in the stale second tab, the API refuses with a 409 and nothing is written.

A recorded browser test runs the whole flow against the real system, including an analyst from another company opening the case's link and seeing nothing.

LLM spend this milestone: $0 (the project total is still $0.18 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#NextJS #Supabase #FinTech #SoftwareEngineering #Security
