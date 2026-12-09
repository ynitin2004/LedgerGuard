My new fraud model beat the old one by a wide margin, and it still isn't making any decisions.

Milestone 12 of LedgerGuard, my payment-risk side project: ML evaluation and governance. Before training any challenger, I wrote down how it would be judged: customers in the test set never seen in training, 5 seeds, and a bootstrap interval on the gain.

LightGBM passed: PR-AUC 0.97 against 0.84 for the current logistic regression, with a 95% interval on the gain of 0.11 to 0.16. Passing earns it shadow mode, not production. It scores every live payment after the decision is committed, and nothing on the decision path reads that score.

On 17,597 synthetic payments sent through the real API, the shadow model reached a PR-AUC of 0.90 against 0.64 for the live one. The caveats: I sent a day of traffic in about 7 minutes, which inflated the velocity rules. It was one run on synthetic data, and the fraud labels sit in a local file until the next milestone adds outcomes.

What I'm happier about:
📉 Isotonic calibration improved the Brier score, but after its own threshold search it flagged a little less of the fraud amount (82.9% vs 83.2%), so I left it out.
🔁 Models now switch and roll back without a restart, audited. In the middle of a 200 RPS run, all four API workers switched within about 6 s, with 0 errors (p50 14 ms, p93 28, p97 40, p99 71).
🌳 The tree model is exported to JSON and scored in pure Python, matching LightGBM to 4.4e-16, so the API needs no native library.

Still failing: with the AI investigators on the same machine, the 200 RPS benchmark missed its p99 target in 3 of 3 runs (p99 120 ms to 1.88 s; worst run p50 36 ms, p93 436, p97 791, p99 1,880). That's a later milestone.

LLM spend this milestone: $0 (the project total is still $0.18 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#MachineLearning #MLOps #FraudDetection #FinTech #SoftwareEngineering
