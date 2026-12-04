# LedgerGuard glossary (synthetic, corpus 1.0)

Each `## TERM` entry is one retrievable document. Reason codes match rule set 1.0 (`backend/rules/v1.0.yaml`).

## VELOCITY_5M
Reason code for four or more payments by the same customer token within the previous five minutes. Soft rule with weight 0.35, so the payment goes to review. Its usual meaning is card testing or a card being drained quickly.

## VELOCITY_1H
Reason code for eight or more payments by the same customer token within the previous hour. Soft rule with weight 0.20. It catches slower bursts that stay under the five-minute count, for example a stolen card used at several shops in an afternoon.

## AMOUNT_ZSCORE
Reason code for a payment far above the customer's usual spending: the z-score of the log amount against the customer's own 30-day history is 3.5 or more, with at least five earlier payments. Soft rule with weight 0.20.

## NEW_MERCHANT
Reason code for a first payment to a merchant the customer has never paid before, combined with an amount z-score of at least 2. Soft rule with weight 0.10. It needs at least five earlier payments.

## CATEGORY_SHIFT
Reason code for a payment in a merchant category the customer has not used in thirty days, with an above-usual amount, for a customer with at least ten payments in that period. Soft rule with weight 0.10.

## REPEAT_FAIL_24H
Reason code for three or more failed payments by the customer token in the previous twenty-four hours. Hard rule: the payment is declined outright without review.

## HIGH_AMOUNT_ABS
Reason code for a single payment of 10,000.00 or more in a two-decimal currency. Hard rule reflecting a business limit agreed with merchants, not a fraud score.

## Combined score
The model's probability plus the weights of every soft rule that fired, clamped between 0 and 1. A combined score of 0.30 or more means review and 0.80 or more means decline, under thresholds version 1.0.

## Customer token
An opaque identifier the merchant sends instead of card or personal details. LedgerGuard never sees card numbers. Velocity, history and failure counts are all keyed by customer token.

## Merchant category code (MCC)
A four-digit ISO 18245 code describing what a merchant sells, for example 5411 grocery stores, 5812 restaurants, 5732 electronics, 5944 jewelry, 4829 money transfer, 6051 quasi-cash, 7995 betting, 4511 airlines and 7011 hotels.

## Chargeback
A reversal of a card payment initiated by the cardholder's bank after a dispute. The merchant loses the money and pays a fee unless it can contest the dispute with evidence.

## False positive
A legitimate payment that the engine sent to review or declined. False positives cost customer goodwill and merchant revenue, so analysts should overturn them quickly with an override.

## Override
An analyst's approve or decline action on a reviewed payment. It is stored as a new decision row linked to the original; the original decision is never changed.

## Evidence ID
A stable identifier for one piece of evidence in a case, such as a fired rule or a feature value. AI summaries must cite evidence IDs that exist in the case, or they are rejected.

## Policy version
The combination of rules, model and threshold versions that produced a decision, written as rules@1.0+model@v1+thresholds@1.0. Stored on every decision so it can be replayed.

## Idempotency key
A key the merchant sends with each payment request so that retries are safe. The same key with the same body returns the stored response; the same key with a different body is rejected.

## Card testing
Checking stolen card numbers with many small purchases in quick succession to see which ones work. Usually caught by VELOCITY_5M.

## Account takeover
Unauthorised use of a real customer's account or credentials, typically shown by a sudden change in device, address or spending pattern followed by high-value purchases.

## Friendly fraud
A dispute raised by the genuine cardholder for a purchase they made, claiming it was unauthorised or not received. Also called first-party misuse.

## Bust-out
A pattern in which a merchant or customer builds a clean history with small payments and then suddenly runs large payments before disappearing.
