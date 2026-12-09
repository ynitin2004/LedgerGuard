According to the fraud labels my platform collects, my model catches 30.6% of fraud. The true figure is 82.6%.

Milestone 13 of LedgerGuard, my payment-risk side project: outcomes feedback. Merchants can now report chargebacks, refunds and fraud confirmations through the API. Every label records when the platform learned it, so any training set or metric can be rebuilt as of a past moment. The server sets that time, so a client cannot backdate what it knew.

To test it, I simulated outcomes on 120 days of synthetic payments (367,533 payments, 939 fraud): chargebacks arriving days or weeks late, 5% of frauds never labelled, and 0.3% of legitimate payments getting a "friendly fraud" chargeback, a wrong label on purpose.

That 0.3% swamped the signal. On the payments old enough to judge there were 1,403 fraud labels but only 540 true frauds. The wrong labels land mostly on payments the model rightly approved, so they count as misses: recall drops from 82.6% to 30.6% while precision barely moves (7.6% vs 7.4%).

Before measuring, I wrote down when a week counts as "degraded": recall more than 10 points below the previous 4 weeks' mean, with at least 30 frauds. On the labels it never fired. Against the ground truth it fired once (75.0% against a mean of 87.2%). With 56 to 164 fraud labels a full week, label noise can hide a real drop, as it did here, and could just as well invent one. I kept the rule as written and documented the caveat.

What I'm happier about:
🕰️ The dataset builder takes any past cut-off. Hypothesis tests check that nothing known after it gets in, and I confirmed they catch three deliberate leaks.
👀 Analyst decisions are stored as labels but kept out of training by default: analysts only see what the model flagged.
🌳 The shadow tree model still leads on both views: recall 92.2% against 82.6% on the truth, 34.1% against 30.6% on labels.

All of this is synthetic data with simulated label noise, so it says nothing about real fraud or real chargeback rates.

LLM spend this milestone: $0.000000 (the project total is still $0.183083 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#MachineLearning #MLOps #FraudDetection
