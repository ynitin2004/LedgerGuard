On my own synthetic data, my fraud model scores PR-AUC 0.97. On 590,000 real payments it scores 0.10.

That second number is the one I'm keeping. Milestone 16 of LedgerGuard, my payment-risk side project, was about testing the claims I had been making. I wrote each test's rule down before running it.

📉 Real data. The IEEE-CIS dataset holds real card payments with fraud labels. My 13 features reach 0.10 (chance is 0.034). The dataset's own 431 columns reach 0.55. I tried a finer customer key, card plus address plus start date, and got 0.095, so the gap comes from the features themselves. They were designed around fraud I generated myself.

🌲 The better model still isn't serving. LightGBM catches 126 more frauds without an analyst. That costs 14 more genuine customers declined out of 28,843. My first rule allowed no extra declines, so it failed. A second rule passed: a decline has to be at least as likely to be fraud as before. Then the latency test failed. With LightGBM deciding at 200 requests/s, p99 went from 85 ms to 438 ms, and p93 from 24 to 70 ms. It stays in shadow until scoring the trees gets cheaper.

🏷️ Noisy labels. Measured on every label, recall read 30.6% while the true figure was 82.6%. Measured only on frauds customers confirmed, it read 88.2% (interval 78.5–93.9).

🤖 Real LLM. The case investigator ran on a real model for 297 cases. 99.7% of its citations pointed to evidence the case actually holds. A second model judged 90% of its claims supported. It cost $0.0005 a case.

📚 Real text. On US payment regulations, my retrieval finds the right section in the top 6 for 67.5% of questions. On my own made-up handbook it was 94%. Most misses come down to wording.

⚡ Capacity. On one laptop it holds 200 requests/s (p99 77 ms) and breaks at 300 (p99 676 ms). The database is the limit.

Every decision the platform ever made, 1.89 million of them, still replays exactly.

LLM spend this milestone: $0.20 (project total $0.39 of a $2 cap).

🔗 github.com/ynitin2004/LedgerGuard

#MachineLearning #FraudDetection #Python
