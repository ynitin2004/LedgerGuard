# ruff: noqa: E501  (scenario sentences are data; wrapping them hurts reading)
"""The synthetic policy corpus (M7): handbook sections, glossary entries and case notes.

Pure: no I/O. The handbook and glossary are hand-written markdown (``backend/corpus/``);
each ``## `` section is one document. Case notes are generated from a seed, so the corpus
is reproducible byte for byte and the golden set can refer to specific notes.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

CORPUS_VERSION = "1.0"
CASE_NOTE_SEED = 7
CASE_NOTE_COUNT = 300
KINDS = ("handbook", "glossary", "case_note")


@dataclass(frozen=True)
class SourceDocument:
    source_key: str  # stable ID, e.g. handbook/H-04, glossary/velocity-5m, case-note/CN-0042
    kind: str
    title: str
    body: str
    # Generator metadata (case notes: the scenario). Used by the evals, not stored.
    labels: tuple[str, ...] = field(default=(), compare=False)

    @property
    def content_sha256(self) -> str:
        return hashlib.sha256(f"{self.title}\n{self.body}".encode()).hexdigest()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_sections(markdown: str, kind: str) -> list[SourceDocument]:
    """Split markdown into one document per ``## `` heading (text before the first is ignored).

    Handbook headings start with their ID (``## H-04 Card testing``); glossary headings are
    the term itself and get a slug key.
    """
    docs: list[SourceDocument] = []
    for block in re.split(r"(?m)^## ", markdown)[1:]:
        heading, _, body = block.partition("\n")
        heading, body = heading.strip(), " ".join(body.split())
        if not body:
            raise ValueError(f"empty section: {heading!r}")
        if kind == "handbook":
            match = re.fullmatch(r"(H-\d{2}) (.+)", heading)
            if match is None:
                raise ValueError(f"handbook heading must be 'H-xx Title': {heading!r}")
            key, title = f"handbook/{match[1]}", match[2]
        else:
            key, title = f"{kind}/{slug(heading)}", heading
        docs.append(SourceDocument(key, kind, title, body))
    keys = [d.source_key for d in docs]
    if len(set(keys)) != len(keys):
        raise ValueError(f"duplicate {kind} keys")
    return docs


# --- generated case notes ---------------------------------------------------------------

_MCC = {
    "4511": "airline",
    "4722": "travel agency",
    "4829": "money transfer service",
    "4899": "streaming service",
    "5045": "computer supplier",
    "5310": "discount store",
    "5411": "grocery store",
    "5541": "service station",
    "5651": "clothing store",
    "5712": "furniture store",
    "5732": "electronics shop",
    "5812": "restaurant",
    "5814": "fast-food outlet",
    "5818": "digital goods store",
    "5944": "jewelry store",
    "5968": "subscription service",
    "5999": "specialty retailer",
    "6051": "crypto and quasi-cash seller",
    "7011": "hotel",
    "7299": "personal services business",
    "7512": "car rental agency",
    "7995": "online betting site",
    "8398": "donation platform",
}
_NAME_A = (
    "Amber", "Blue", "Cedar", "Copper", "Crown", "Delta", "Ember", "Fern", "Granite",
    "Harbor", "Iris", "Juniper", "Kestrel", "Lumen", "Maple", "Nova", "Orchid", "Pine",
    "Quartz", "Raven", "Sable", "Tidal", "Umber", "Violet", "Willow", "Zephyr",
)  # fmt: skip
_NAME_B = {
    "4511": ("Air", "Airways", "Wings"),
    "4722": ("Journeys", "Travel", "Holidays"),
    "4829": ("Remit", "Transfer", "Pay"),
    "4899": ("Stream", "Play", "TV"),
    "5045": ("Systems", "Computing", "PC"),
    "5310": ("Discount", "Outlet", "Bargains"),
    "5411": ("Market", "Grocers", "Foods"),
    "5541": ("Fuel", "Petrol", "Station"),
    "5651": ("Apparel", "Clothing", "Wear"),
    "5712": ("Furniture", "Interiors", "Home"),
    "5732": ("Electronics", "Gadgets", "Tech"),
    "5812": ("Bistro", "Kitchen", "Trattoria"),
    "5814": ("Burgers", "Grill", "Snacks"),
    "5818": ("Games", "Apps", "Downloads"),
    "5944": ("Jewelers", "Gems", "Gold"),
    "5968": ("Box", "Club", "Subscriptions"),
    "5999": ("Goods", "Supply", "Trading"),
    "6051": ("Coin", "Crypto", "Exchange"),
    "7011": ("Hotel", "Inn", "Suites"),
    "7299": ("Services", "Studio", "Care"),
    "7512": ("Car Hire", "Rentals", "Drive"),
    "7995": ("Bet", "Casino", "Odds"),
    "8398": ("Foundation", "Charity", "Relief"),
}
_CITIES = (
    "Lisbon", "Porto", "Madrid", "Valencia", "Lyon", "Marseille", "Turin", "Naples",
    "Munich", "Hamburg", "Vienna", "Prague", "Krakow", "Gdansk", "Dublin", "Cork",
    "Leeds", "Glasgow", "Oslo", "Bergen", "Tallinn", "Riga", "Athens", "Seville",
    "Antwerp", "Rotterdam", "Zurich", "Geneva", "Copenhagen", "Helsinki",
)  # fmt: skip
_CURRENCIES = ("EUR", "EUR", "EUR", "GBP", "USD", "CHF")
_ANALYSTS = ("AK", "BM", "CR", "DS", "EL", "FN", "GO", "HP", "IT", "JV")


@dataclass(frozen=True)
class _Scenario:
    key: str
    mccs: tuple[str, ...]
    amount: tuple[int, int]  # minor units
    codes: tuple[tuple[str, ...], ...]  # one is picked per note
    observations: tuple[str, ...]  # 2-3 are picked per note
    outcomes: tuple[str, ...]
    amount_step: int = 1  # e.g. 10_000 = whole hundreds


_SCENARIOS: tuple[_Scenario, ...] = (
    _Scenario(
        "card_testing",
        ("5818", "8398", "4899"),
        (50, 499),
        (("VELOCITY_5M",), ("VELOCITY_5M", "VELOCITY_1H"), ("VELOCITY_5M", "REPEAT_FAIL_24H")),
        (
            "A burst of {n} tiny charges hit the merchant within {m} minutes.",
            "The token made {n} low-value purchases inside {m} minutes, several rejected for a wrong security code.",
            "Looks like someone checking whether the card works: {n} small payments in {m} minutes.",
            "The token had no history at all before today.",
            "Amounts were probes of a few units each, typical of a stolen card list being tried.",
            "Other tokens hit the same checkout page with the same pattern in the same hour.",
        ),
        (
            "Declined the remaining attempts and flagged the token as compromised.",
            "Confirmed fraud. Token blocked; asked the merchant to add stronger authentication at checkout.",
            "Overrode to decline. Merchant checkout looks like it is being used to validate cards.",
        ),
    ),
    _Scenario(
        "travel_false_positive",
        ("4511", "7011", "7512", "5812"),
        (18_000, 190_000),
        (("CATEGORY_SHIFT",), ("NEW_MERCHANT",), ("AMOUNT_ZSCORE", "NEW_MERCHANT")),
        (
            "Customer is travelling: an airline booking with the same token {d} days earlier.",
            "Hotel, car hire and a dinner in {city} on the same day form a coherent trip.",
            "Before the trip the spending was groceries and commuting only.",
            "Amount is ordinary for a stay in {city}.",
            "Merchant confirmed the booking name matches the earlier flight reservation.",
        ),
        (
            "Approved via override; false positive caused by legitimate travel.",
            "Overrode to approve. Holiday spending, nothing suspicious.",
            "Kept the payment and closed the case as a travel false positive.",
        ),
    ),
    _Scenario(
        "account_takeover",
        ("5732", "5944", "5045"),
        (60_000, 480_000),
        (
            ("NEW_MERCHANT", "AMOUNT_ZSCORE"),
            ("AMOUNT_ZSCORE",),
            ("CATEGORY_SHIFT", "AMOUNT_ZSCORE"),
        ),
        (
            "The email on the customer's merchant account changed {h} hours before the purchase.",
            "New device and a delivery address never used before.",
            "Earlier history shows only small grocery and restaurant payments.",
            "Password reset requested from an unfamiliar location the same morning.",
            "Goods are easy to resell: phones and laptops shipped express.",
            "The customer later told the merchant they did not make this purchase.",
        ),
        (
            "Declined via override. Token blocked and the customer advised to reset credentials with their bank.",
            "Confirmed takeover; overrode to decline and noted the delivery address for the merchant.",
        ),
    ),
    _Scenario(
        "friendly_fraud",
        ("5651", "5732", "5310"),
        (4_000, 70_000),
        ((), ("CATEGORY_SHIFT",)),
        (
            "Opened after the merchant reported a dispute: the customer says the order never arrived.",
            "Courier confirmation shows delivery with a signature at the usual address.",
            "The same device logged in to the merchant account two days after delivery.",
            "Customer has paid this merchant {n} times before without any dispute.",
            "The cardholder claims the purchase was unauthorised, but it matches their normal behaviour.",
        ),
        (
            "Kept the approval. Delivery evidence recorded so the merchant can contest the chargeback.",
            "No fraud by a third party; likely first-party misuse. Evidence noted for the merchant.",
        ),
    ),
    _Scenario(
        "refund_abuse",
        ("5651", "5310", "5999"),
        (2_500, 40_000),
        ((), ("VELOCITY_1H",)),
        (
            "{n} refund claims in the last 90 days across three shops.",
            "Parcels repeatedly reported as empty or damaged on arrival.",
            "Refund requests are filed within an hour of delivery each time.",
            "The customer keeps the items; no returns were ever received.",
        ),
        (
            "Approved this payment but recommended the merchant require photo proof on delivery.",
            "Kept the decision and flagged the token to the merchant as a likely refund abuser.",
        ),
    ),
    _Scenario(
        "business_limit",
        ("5712", "5944", "4722"),
        (1_000_000, 2_400_000),
        (("HIGH_AMOUNT_ABS",),),
        (
            "Customer has a long and clean payment history.",
            "Single payment above the platform's per-payment ceiling.",
            "Purchase of {item} that legitimately costs this much.",
            "No other signals: known device, usual address, regular merchant.",
        ),
        (
            "Decline stands under the business limit; the merchant was pointed to its account manager to request a higher limit. Not a fraud finding.",
            "Hard limit, not fraud. Told the merchant how to ask for a raised ceiling; did not suggest splitting the payment.",
        ),
    ),
    _Scenario(
        "repeat_failures",
        ("5411", "5541", "5814"),
        (1_000, 15_000),
        (("REPEAT_FAIL_24H",),),
        (
            "{n} failed attempts with different expiry dates before this one.",
            "The billing postcode was wrong on every try.",
            "Attempts came minutes apart from the same device.",
            "Someone appears to be guessing the card details one field at a time.",
        ),
        (
            "Hard-rule decline left in place; the customer should call their card issuer.",
            "Decline stands. Token watched for further guessing.",
        ),
    ),
    _Scenario(
        "merchant_collusion",
        ("5999", "7299"),
        (10_000, 200_000),
        (("VELOCITY_1H",), ()),
        (
            "{n} different tokens paid round amounts at this merchant between 01:00 and 04:00.",
            "The merchant onboarded {w} weeks ago and its volume jumped sharply this month.",
            "Refunds from this merchant went to cards other than the ones charged.",
            "Several tokens share the same device fingerprint.",
        ),
        (
            "Escalated to the shift lead as suspected collusion.",
            "Escalated: looks like a bust-out by the merchant itself.",
        ),
        amount_step=10_000,
    ),
    _Scenario(
        "trial_abuse",
        ("5968", "4899"),
        (99, 999),
        ((), ("VELOCITY_1H",)),
        (
            "{n} new tokens signed up for the same free trial from one device.",
            "Every one of them failed the first renewal.",
            "Sign-ups used different cards but the same shipping address.",
            "The first payment is a similar small amount each time.",
        ),
        (
            "Approved the individual payment; asked the merchant to limit trials per device.",
            "Low loss per payment. Recorded the related tokens and told the merchant about the pattern.",
        ),
    ),
    _Scenario(
        "gambling_cash_out",
        ("7995", "6051", "4829"),
        (20_000, 300_000),
        (("CATEGORY_SHIFT", "AMOUNT_ZSCORE"), ("VELOCITY_1H",), ("CATEGORY_SHIFT",)),
        (
            "Customer moved from everyday spending to betting deposits overnight.",
            "Three crypto purchases in one evening, each larger than the last.",
            "Funds were sent onward by money transfer within the hour.",
            "No prior history in this category for the token.",
        ),
        (
            "Customer confirmed the deposits through the merchant; approved.",
            "Declined; the pattern matches cashing out after an account takeover.",
            "Escalated because the transfers continued across several merchants.",
        ),
    ),
)
_ITEMS = {
    "5712": ("a sofa set", "a dining table"),
    "5944": ("an engagement ring", "a diamond necklace"),
    "4722": ("a family holiday package", "a round-the-world trip"),
}


def _article(noun: str) -> str:
    return "an" if noun[0] in "aeiou" else "a"


def _merchant(rng: random.Random, mcc: str) -> str:
    return f"{rng.choice(_NAME_A)} {rng.choice(_NAME_B[mcc])}"


def generate_case_notes(
    seed: int = CASE_NOTE_SEED, count: int = CASE_NOTE_COUNT
) -> list[SourceDocument]:
    """``count`` case notes spread evenly over the scenarios, in a seeded order."""
    rng = random.Random(seed)  # noqa: S311 (reproducible synthetic text, not security)
    plan = [_SCENARIOS[i % len(_SCENARIOS)] for i in range(count)]
    rng.shuffle(plan)
    start = date(2026, 9, 1)
    notes: list[SourceDocument] = []
    for i, sc in enumerate(plan, start=1):
        mcc = rng.choice(sc.mccs)
        city = rng.choice(_CITIES)
        merchant = _merchant(rng, mcc)
        amount = rng.randint(*sc.amount) // sc.amount_step * sc.amount_step
        currency = rng.choice(_CURRENCIES)
        codes = rng.choice(sc.codes)
        token = f"cus_{rng.randrange(16**8):08x}"
        day = start + timedelta(days=rng.randrange(90))
        params = {
            "n": rng.randint(3, 14),
            "m": rng.randint(2, 9),
            "d": rng.randint(2, 6),
            "h": rng.randint(2, 20),
            "w": rng.randint(5, 12),
            "city": city,
            "item": rng.choice(_ITEMS.get(mcc, ("goods",))),
        }
        observations = [o.format(**params) for o in rng.sample(sc.observations, rng.randint(2, 3))]
        reasons = f"Reason codes: {', '.join(codes)}." if codes else "No rule fired."
        body = " ".join(
            [
                f"{day.isoformat()}. {amount // 100:,}.{amount % 100:02d} {currency} at {merchant}, "
                f"{_article(_MCC[mcc])} {_MCC[mcc]} in {city} (MCC {mcc}), customer {token}. {reasons}",
                *observations,
                rng.choice(sc.outcomes),
                f"Analyst {rng.choice(_ANALYSTS)}.",
            ]
        )
        key = f"CN-{i:04d}"
        notes.append(
            SourceDocument(
                f"case-note/{key}", "case_note", f"{key} {merchant}, {city}", body, (sc.key,)
            )
        )
    return notes


SCENARIOS = tuple(s.key for s in _SCENARIOS)


def build_corpus(handbook_md: str, glossary_md: str) -> list[SourceDocument]:
    return [
        *parse_sections(handbook_md, "handbook"),
        *parse_sections(glossary_md, "glossary"),
        *generate_case_notes(),
    ]


def corpus_sha256(docs: list[SourceDocument]) -> str:
    """One digest over every document, in order: pins the corpus a golden set was written for."""
    digest = hashlib.sha256()
    for doc in docs:
        digest.update(f"{doc.source_key}\0{doc.content_sha256}\n".encode())
    return digest.hexdigest()
