My search pipeline was 18× slower than it should have been, and the code was fine. The container was lying to it about how many CPUs it had.

Milestone 8.1 of LedgerGuard, my payment-risk side project: optimise retrieval over a fraud handbook and case-note corpus against targets I wrote down first.

Before touching anything I fixed the rules:
📋 A separate agent wrote a second test set I never tuned on. I ran it exactly twice: before and after.
🛡️ A speed change only counts if quality holds. At most 1 point lost overall, and at most 2 in any category.

What I found:
🐢 Inside a 4-CPU container, Python sees 28 CPUs. The model runtime started 28 threads and got throttled. Pinning it to 2 threads took p99 from 3.5 s to 0.43 s. Same results.
⚡ An int8 reranker over 15 candidates brought p99 to 173 ms. The guard rejected 3 faster options that hurt a category.
🧭 Weighting titles and boosting the likely document type when the query is clearly about it (never filtering) lifted recall.

On the untouched test set: recall@6 0.91 → 0.94, MRR 0.90 → 0.93, p99 195 ms over HTTP.
One target missed: hit@6 stayed at 0.967 against a goal of 0.97.

Answers grounded in whole parent documents scored 100 % on a stronger judge model. That's too perfect to trust yet, so 40 claims are waiting for a human check.

LLM spend: $0.14 (project total $0.18 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#RAG #InformationRetrieval #Performance #LLM #SoftwareEngineering
