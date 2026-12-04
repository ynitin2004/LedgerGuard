Before adding a vector database to LedgerGuard, I measured whether it needed one. It didn't, yet.

Milestone 7 of my payment-risk side project is the groundwork for retrieval: a 350-document policy corpus (handbook, glossary, 300 case notes), Postgres full-text search as the baseline, and 60 analyst questions with known answers.

The part I'd recommend to anyone building RAG: I wrote the decision rule before running anything. "pgvector is justified if recall@6 is below 0.85 AND at least half the misses are vocabulary mismatches", the kind of miss embeddings actually fix.

The results:
🔍 Requiring every word to match found the answer in the top 6 for 15 % of the questions. Matching any word: 93 %, recall@6 0.80.
📉 0.80 is below the bar, so on recall alone the vector index wins.
🧭 But only 5 of the 22 misses were vocabulary problems. In 20, search found the right topic in the wrong kind of document: policy pages for "show me past cases like this", case notes for "what's the rule".

That is a ranking problem, so the next milestone gets a reranker and query routing, not pgvector. The decision record also lists what would reopen it: real notes instead of templates, 10 k+ documents, or a second, independent question set.

Searches take about 3–9 ms in Postgres. LLM spend this milestone: $0.

🔗 github.com/ynitin2004/LedgerGuard

#RAG #InformationRetrieval #Postgres #MachineLearning #SoftwareEngineering
