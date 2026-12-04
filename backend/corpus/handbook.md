# LedgerGuard risk operations handbook (synthetic, corpus 1.0)

All policies, names and numbers in this handbook are invented for the LedgerGuard simulation. Each `## H-xx` section is one retrievable document.

## H-01 Purpose of manual review
Manual review exists for payments the automated engine cannot settle with confidence. The engine approves or declines most traffic on its own; a payment lands in the review queue when a soft rule fires or the combined score falls between the review and decline thresholds. An analyst's job is to confirm or overturn that outcome using the evidence attached to the case, never to re-run the engine by hand. Reviews protect two things at once: customers who would be hurt by a wrong decline, and merchants who would absorb the loss of a fraudulent approval.

## H-02 Decision outcomes
Every payment receives exactly one of three outcomes. Approve means the payment proceeds with no analyst involvement. Review means the payment was accepted by the platform but an investigation case is opened, and an analyst must decide whether to keep it or reverse it. Decline means the payment is refused immediately; a hard rule or a combined score at or above 0.80 causes a decline. The outcome, the score, the reason codes and the exact rules, model and threshold versions are stored with the decision so it can be replayed later.

## H-03 Queue priority and response times
Cases are ordered by priority first and age second. High priority cases must receive a first analyst action within 2 hours during staffed hours, medium within 8 hours, and low within 2 business days. Priority comes from the decision: declines with a high score and reviews involving amounts above 2,500.00 are high; other reviews are medium; cases opened only for quality sampling are low. A case that breaches its response time is flagged on the team board and the shift lead reassigns it.

## H-04 Card testing
Card testing is the practice of checking whether stolen card numbers work by making many tiny purchases in quick succession. Typical signs are bursts of payments under 5.00, often at digital goods merchants, donation pages or app stores, several of them failing with incorrect security codes. The VELOCITY_5M rule catches four or more payments from one customer token in five minutes. Analysts should decline the remaining attempts, mark the token as compromised and note the merchant so its checkout can be protected with stronger authentication.

## H-05 Velocity limits and why they exist
Velocity rules count how many payments the same customer token made in a recent window. Four payments in five minutes or eight in one hour trigger a review. Genuine customers rarely pay that often; fraudsters testing or draining a card do. Velocity windows are kept in Redis for speed, with the same answer recomputed from Postgres history when Redis is unavailable, so the rule never silently switches off. Legitimate bursts do happen, for example a parent buying several school items or a commuter topping up transit passes, which is why velocity alone sends a payment to review rather than declining it.

## H-06 Unusual amounts
The AMOUNT_ZSCORE rule compares a payment with the customer's own history. It uses the logarithm of the amount and flags payments whose z-score is 3.5 or more, which in practice means far larger than anything the customer usually spends. The rule needs at least five earlier payments; a brand-new customer has no baseline. When reviewing, check whether the merchant category explains the jump, such as a first airline ticket or furniture purchase, and whether other signals such as a new device or a changed address appear at the same time.

## H-07 First payment to a new merchant
A first payment to a merchant is normal on its own. It becomes a signal when it is also unusually large for the customer: NEW_MERCHANT fires for a first-time merchant combined with an amount z-score of at least 2. Fraudsters who take over an account often spend at a merchant the real owner never used. Analysts should look at the merchant category and the time since the customer's last ordinary payment. A long-standing customer buying from a well-known retailer is usually fine; a sudden high-value purchase at an unfamiliar electronics shop is not.

## H-08 Spending in a new category
CATEGORY_SHIFT fires when a customer with at least ten payments in thirty days pays in a merchant category they have never used, with an amount above their usual level. Customers change habits, so this rule carries a low weight. It is most useful together with other signals: a sudden jump from groceries and restaurants to jewelry, money transfer or betting merchants deserves a closer look. Travel often explains it, because hotels, airlines and car rentals are new categories for many people.

## H-09 Repeated failed payments
REPEAT_FAIL_24H is a hard rule: three or more failed payments from the same customer token in twenty-four hours decline the next attempt outright, with no review. Repeated failures usually mean someone is guessing a security code, an expiry date or a billing postcode. The decline protects the card until the pattern stops. If a genuine customer is affected, they should contact their card issuer; analysts cannot override a hard-rule decline into an approval without the shift lead's sign-off.

## H-10 Business limit for single payments
HIGH_AMOUNT_ABS declines any single payment of 10,000.00 or more in a two-decimal currency. This is a business limit agreed with merchants, not a fraud judgement, so the case note should say so plainly. Merchants with a genuine need for larger payments, for example furniture, travel packages or jewelry, can request a raised limit through their account manager. Analysts must not advise customers to split a large purchase into smaller payments to get around the limit.

## H-11 Account takeover
Account takeover happens when someone gains control of a real customer's credentials and spends as them. Warning signs are a burst of spending soon after a password reset or an email change, a new device, delivery to a new address, and purchases of easily resold goods such as phones, laptops and gift cards. The customer's earlier history looks normal, which is why history-based rules such as AMOUNT_ZSCORE and NEW_MERCHANT matter. Confirmed takeover cases are declined, the token is blocked, and the customer is told to reset credentials through their bank.

## H-12 Friendly fraud
Friendly fraud, also called first-party misuse, is when the genuine cardholder makes a purchase and later disputes it, claiming it was unauthorised or never arrived. The payment itself usually looks normal at decision time. Evidence that helps the merchant includes delivery confirmation, device and IP consistency with earlier undisputed orders, and logins to the merchant account after the purchase. Analysts record the evidence in the case note; the dispute itself is handled by the merchant and the card scheme, not by LedgerGuard.

## H-13 Refund abuse
Refund abuse is a pattern in which a customer repeatedly claims refunds for items they keep, such as reporting parcels as empty or damaged. It shows up as a high ratio of refund requests to purchases at one merchant or across several merchants in the same category. LedgerGuard sees it indirectly through failed payments and reversals. When a case mentions refund abuse, analysts should note the number of refunds in the last ninety days and recommend that the merchant require signatures or photos on delivery.

## H-14 Travel and cross-border false positives
Customers who travel generate payments in new places, new merchant categories and sometimes new currencies, which can trigger CATEGORY_SHIFT, NEW_MERCHANT or AMOUNT_ZSCORE. A common false positive is a customer who books a flight and then pays for a hotel and car rental within the same day. Before declining, check whether the purchases form a coherent trip, whether the customer used the same token for an airline or hotel booking shortly before, and whether amounts are typical for the destination. Wrong declines abroad are costly, because the customer may have no other way to pay.

## H-15 High-risk merchant categories
Some merchant categories carry more risk because goods are easy to resell or money is easy to move. They include electronics (MCC 5732), jewelry (5944), money transfer (4829), quasi-cash and crypto purchases (6051), betting and gambling (7995), and digital goods. A payment in these categories is not suspicious by itself, but analysts should apply less benefit of the doubt when other signals are present. Grocery (5411) and restaurants (5812) are low-risk categories whose sudden replacement by high-risk ones is a classic takeover sign.

## H-16 Overrides are new decisions, not edits
When an analyst approves or declines a payment from the review queue, LedgerGuard stores a new override decision; it never modifies the original. The original keeps its score, reason codes and versions, so anyone can replay it and see exactly what the engine did. The override records who made it, when and why, and the case action log keeps the full history. This is why there is no edit button on a decision, and why undoing an override means adding another override.

## H-17 When to escalate
Escalate a case to the shift lead when it involves a suspected organised ring affecting several merchants, a merchant that may be colluding with fraudsters, an amount above 25,000.00 across related payments, a request from law enforcement, or a customer complaint that mentions legal action. Escalation changes the case status and records the reason; the shift lead then owns the decision. Do not escalate simply because a case is hard; ask a colleague first, and note what you discussed.

## H-18 Writing case notes
Case notes are read by other analysts, auditors and, in summarised form, by merchants. Write what you checked, what you found and why you decided, in plain language. Refer to customers only by their customer token and to payments by transaction ID; never write card numbers, full names, addresses, email addresses or phone numbers. Keep opinions about people out of notes. A good note lets a colleague who has never seen the case reach the same decision from the note alone.

## H-19 AI summaries are advisory
Each case may include an AI-generated summary. The summary can only cite evidence IDs that exist in the case, and summaries that cite anything else are rejected automatically. Summaries never change a decision, a score or a case status; only analysts do. Treat the summary as a starting point: check every cited factor against the evidence before relying on it, and ignore recommendations that the evidence does not support. If the summary failed validation, the case shows as needing manual review without a summary.

## H-20 Tenant isolation
Each merchant platform is a separate tenant. Analysts see only the cases of their own tenant; a case from another tenant simply does not exist for them, and requests for it return not found. Administrators can see all tenants. Never copy evidence from one tenant's case into another's note, even if the same fraud ring seems to affect both; escalate instead, and the shift lead coordinates across tenants.

## H-21 Notifying merchants
Merchants subscribe to webhooks for evaluated payments and for analyst overrides. Each webhook is signed so the merchant can verify it came from LedgerGuard, and failed deliveries are retried after 10 seconds, 1 minute, 5 minutes and 30 minutes before being marked dead. Analysts do not contact merchants about routine overrides, because the webhook already informs them. For escalated cases, the shift lead contacts the merchant directly.

## H-22 Versions and replay
Rules, model and thresholds are versioned, and released versions never change. Every decision stores the versions that produced it, together with the exact features, so it can be recomputed later and must give the same answer. When a new rule set or model is released, old decisions keep their old versions. If an analyst thinks the engine got a decision wrong, the right outcome is an override plus a note explaining the pattern, which feeds the next rule or model version, not a change to the existing one.

## H-23 What analysts see during outages
If the cache behind velocity counts is unavailable, the engine computes the same counts from the database, slightly slower, and decisions are unchanged. Rate limiting fails open during such an outage, so merchants are not blocked. If the database itself is unavailable, payments are refused with a temporary error and merchants retry; nothing is half-saved. Analysts may notice cases arriving in bursts after an event pipeline outage, because events are delivered at least once and processed exactly once after recovery.

## H-24 Records and audit trail
Payments, decisions and audit events are append-only: they are never edited or deleted by the application. Every analyst action, administrative change and override writes an audit event. Idempotency records expire after 24 hours, and event-delivery bookkeeping is purged after seven to fourteen days, but the financial and audit records stay. Auditors can therefore reconstruct who decided what, when, and with which versions.

## H-25 Merchant collusion and bust-out
Collusion is when a merchant knowingly processes fraudulent payments, often with cards it controls, to receive the money before chargebacks arrive. Bust-out is the related pattern in which a new merchant processes small, clean volumes to build trust and then suddenly runs large payments before disappearing. Signs include many different customer tokens paying round amounts at odd hours, a sharp volume jump in a new merchant's second or third month, and refunds sent to different cards. These cases are always escalated.

## H-26 Synthetic identities and new customer bursts
Synthetic identities combine real and invented details to create customers who look legitimate. Such customers often behave perfectly for weeks, building a history, before a burst of high-value purchases. Because the history is short, AMOUNT_ZSCORE may not apply yet, and velocity may be the first signal. Analysts should look for several new customer tokens sharing a device or shipping pattern, and note it so the ring can be linked across cases.

## H-27 Subscriptions and free-trial abuse
Recurring payments are usually low risk, but free-trial abuse creates many short-lived customers who sign up with different cards to repeat a trial. The pattern shows as many first payments of a small fixed amount at one subscription merchant, followed by failed renewals. These rarely trigger engine rules. When a case mentions trial abuse, record the merchant and the number of related tokens, and suggest that the merchant limit trials per device.

## H-28 Disputes and chargeback timelines
Cardholders can dispute payments for a long time after purchase; in this simulation the dispute window is 120 days. A chargeback may therefore arrive months after an analyst approved a payment. Analysts are not expected to predict every dispute, but the case note should record the evidence available at the time, so the merchant can contest the chargeback with it. Approved cases later found fraudulent are reviewed weekly to improve rules and models.

## H-29 Quality assurance
Every week, five percent of closed cases are sampled at random and re-reviewed by a second analyst who does not see the first analyst's decision. Disagreements are discussed at the weekly review and, where the handbook was unclear, the handbook is updated. Quality sampling also opens low priority cases for a small share of automatically approved payments, so the team can measure what the engine misses.

## H-30 Shift handover
At the end of a shift, analysts hand over open high priority cases in person or in the handover channel, listing the case, what was checked and what remains. Cases assigned to someone going off shift are returned to the queue unless they are close to a decision. Notes must be up to date before handover, because the next analyst may decide the case without being able to ask.
