One tab in my new case queue, "Approved after review", took 5.5 s to load. Now it takes 0.1 ms.

Milestone 14 of LedgerGuard, my payment-risk side project: the analyst console, rebuilt on the structure of four reference layouts while keeping its dark theme. One rule throughout: no screen shows a number the backend does not produce. So the backend came first.

The 5.5 s came from reading the latest decision row for every case (378k local cases). Overrides only ever happen through the approve and decline actions, so the closing action now stores its decision on the case, with a partial index. A test checks that the stored value always matches the latest decision.

What's new on screen:
📋 A queue with a risk score and band per row, due and overdue badges (4 h for declines, 24 h for reviews), and an analysis panel beside it.
🕸️ A "Related" tab: the customers who share a device, as a connection graph, with a table view for accessibility.
📈 A Models page: weekly precision and recall since deployment, champion against challenger, and a call-out written by a fixed template, not by an LLM.

Three problems were caught before release: two by verifier passes, one in the screenshot review:
🔒 An analyst could take a case, escalate it, then close it themselves. Escalating now clears the assignee, and only an admin can reassign.
📉 A degraded week was drawn at 0% when the chart's metric had no value that week (nothing declined, say). Now it is left out of the line instead of faking a zero.
🗓️ The call-out quoted a partial week as if it were a full one. It now quotes the latest complete week, and a Playwright test checks it.

What I left out on purpose: a threshold line (the "degraded" rule is relative to earlier weeks, so a fixed line would mislead), top issues with sparklines and a calibration plot (the backend doesn't serve that data), a time scrubber, a map (there is no location data), and live push (nothing needs it yet).

All data in the screenshots is synthetic.

LLM spend this milestone: $0.000000 (the project total is still $0.183083 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#FraudDetection #NextJS #Python
