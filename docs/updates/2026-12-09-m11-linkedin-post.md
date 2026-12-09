My fraud model got a lot better this week, and most of the gain is my own doing.

Milestone 11 of LedgerGuard, my payment-risk side project: device signals. A payment can now say which device it came from. The engine counts how many customers have used that device, and analysts can see who else is on it.

The headline number: on synthetic data, adding five device features took the model's PR-AUC from 0.67 to 0.87 on the same split. On held-out payments the full policy caught 351 of 478 frauds, up from 134.

The honest part: I wrote the fraud generator and the features together, so the generator's "device ring" is exactly what the features look for. The model card says so in its first caveat. It also records that payments without a device got slightly worse (11 of 21 frauds caught instead of 13).

What I'm happier about:
🏠 Families share devices. On held-out data, 3.6% of legitimate payments with a device already show 3 customers on it, so the shared-device rule starts at 4, not the 3 I had planned.
🔒 The cross-tenant test fails if you remove the tenant filter. I checked by removing it.
🧾 1,109,912 stored decisions replayed with 0 mismatches, old model and new side by side.

LLM spend this milestone: $0 (the project total is still $0.18 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#FraudDetection #MachineLearning #Postgres #FinTech #SoftwareEngineering
