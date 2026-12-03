Milestone 4 of **LedgerGuard**, my payment-risk platform: an AI investigator that is not allowed to make things up, on a budget of $2 for the whole project.

When a payment is sent to review or declined, the system builds an evidence pack: rule hits, scores, recent payments and merchant stats, each with a stable ID. An LLM (gpt-5.4-nano) writes a short case summary for a human analyst. Three things I cared about:

🧾 **Citations or nothing.** The model must cite evidence IDs that exist. A fabricated citation is rejected, retried once, then handed to a human. No unvalidated text is ever stored.

🔒 **Advisory only.** The AI runs under a database role that physically cannot change a payment or a decision. Timeouts, errors and invalid output all fall back to human review.

💸 **A hard budget, enforced in code.** Every call reserves its worst-case cost in Postgres before it's sent: $2 all-time, $0.25 per day. Real cost per case is about $0.0005. The whole milestone, including a bug hunt, spent half a cent.

Lessons I didn't expect:
- The cheaper model (gpt-4o-mini) read "4 payments in 5 minutes" as *low* velocity. Test models on your data, not on price.
- Responses cut off at the token limit still come back as billed 200s. My first version recorded them at $0, which is exactly how budgets quietly leak.
- One extra sentence in the prompt fixed a summary that blamed a low fraud score for a review. Small prompt changes, measured, beat big ones.

Stack: Python, FastAPI, Postgres, Redpanda, OpenAI structured outputs. Synthetic data only.

🔗 github.com/ynitin2004/LedgerGuard

#AIEngineering #LLM #SystemDesign #Python #FinTech
