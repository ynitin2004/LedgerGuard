"""Download Regulation E and Regulation Z from the eCFR as the real-text corpus (M16,
ADR-054 section 4).

    uv run python scripts/fetch_regulations.py --date 2026-12-10

Writes ``corpus/regulations/reg-e.md`` (12 CFR 1005) and ``reg-z.md`` (12 CFR 1026): one
``## <section number> <heading>`` per section, its paragraphs below. The sections of the
regulation only; appendices and the official interpretations (Supplement I) are left out.
The Code of Federal Regulations is a work of the US government and in the public domain.
``--date`` fixes the eCFR point in time, so the files are reproducible.
"""

from __future__ import annotations

import argparse
import gzip
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
OUT = BACKEND / "corpus" / "regulations"
API = "https://www.ecfr.gov/api/versioner/v1/full/{date}/title-12.xml?part={part}"
PARTS = {"1005": ("reg-e", "Regulation E"), "1026": ("reg-z", "Regulation Z")}
SKIPPED = {"CITA", "EDNOTE", "SECAUTH"}  # amendment history and notes, not regulation text


def _text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def sections(xml: bytes) -> list[tuple[str, str, list[str]]]:
    """(number, heading, paragraphs) for each section that has text."""
    out = []
    for div in ET.fromstring(xml).iter("DIV8"):  # noqa: S314 - eCFR API output, parsed once offline
        head = div.find("HEAD")
        number = div.attrib["N"].removeprefix("§").strip()
        heading = _text(head) if head is not None else ""
        heading = re.sub(r"^§\s*[\d.]+\s*", "", heading)
        paragraphs = [
            t for child in div if child.tag not in SKIPPED | {"HEAD"} and (t := _text(child))
        ]
        if paragraphs:
            out.append((number, heading, paragraphs))
    return out


def markdown(name: str, part: str, date: str, parsed: list[tuple[str, str, list[str]]]) -> str:
    lines = [
        f"# {name} (12 CFR Part {part})",
        "",
        f"Source: the eCFR as of {date}, {API.format(date=date, part=part)}. US federal "
        "regulation text, in the public domain. Sections only: no appendices, no official "
        "interpretations. Written by scripts/fetch_regulations.py; do not edit.",
        "",
    ]
    for number, heading, paragraphs in parsed:
        lines += [f"## {number} {heading}", "", *[f"{p}\n" for p in paragraphs]]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--date", required=True, help="eCFR point in time, YYYY-MM-DD")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for part, (stem, name) in PARTS.items():
        request = urllib.request.Request(  # noqa: S310 - fixed https URL
            API.format(date=args.date, part=part),
            headers={"Accept-Encoding": "gzip", "User-Agent": "research-script"},
        )
        with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
            raw = response.read()
        xml = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        parsed = sections(xml)
        text = markdown(name, part, args.date, parsed)
        (OUT / f"{stem}.md").write_text(text, encoding="utf-8", newline="\n")
        words = sum(len(p.split()) for _, _, ps in parsed for p in ps)
        sys.stdout.write(f"{stem}.md: {len(parsed)} sections, {words} words\n")


if __name__ == "__main__":
    main()
