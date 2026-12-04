Adding a reranker to my side project's search beat everything else I tried, and I picked it by a rule I wrote before running anything.

Milestone 8 of LedgerGuard, my payment-risk project: retrieval over a 350-document fraud handbook, glossary and case-note corpus, scored on 60 analyst questions with known answers.

I compared 16 setups: 4 ways to cut documents into chunks × 4 retrievers (Postgres full-text, embeddings, both fused, both fused + a cross-encoder reranker). The winner was chosen on half the questions and reported on the other half.

What I found:
🎯 The reranker added 3–8 points on top of every chunker. Held-out recall@6 went from 0.77 to 0.82.
✂️ The chunking strategy barely mattered. The documents are short, so there was little to split.
🧮 Embeddings alone were no better than full-text search. Fusing the two helped a little.
⏱️ The cost is about 0.75 s per query on a CPU. That's fine for an analyst's question, and it never touches the payment path.

Then I checked whether answers built on it stay honest. A small model answers citing chunk IDs, and a judge call checks every claim against the chunks it cites: 94 % of claims were supported, and none cited a chunk it hadn't been given.

A CI job now fails if recall drops more than 3 points. Models run locally, so embeddings cost $0. LLM spend this milestone: $0.04 (the whole project: $0.044 of a $2 budget).

🔗 github.com/ynitin2004/LedgerGuard

#RAG #InformationRetrieval #LLM #MachineLearning #SoftwareEngineering
