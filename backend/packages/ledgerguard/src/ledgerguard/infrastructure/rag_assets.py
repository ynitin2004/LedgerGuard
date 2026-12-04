"""Load the retrieval corpus and golden sets from the repository (``corpus/``, ``evals/``)."""

from __future__ import annotations

from pathlib import Path

import yaml

from ledgerguard.rag.corpus import SourceDocument, build_corpus
from ledgerguard.rag.evals import GoldenQuestion, load_golden


def load_corpus(root: Path) -> list[SourceDocument]:
    """``root`` is the backend directory (it holds ``corpus/handbook.md`` and ``glossary.md``)."""
    return build_corpus(
        (root / "corpus" / "handbook.md").read_text(encoding="utf-8"),
        (root / "corpus" / "glossary.md").read_text(encoding="utf-8"),
    )


def load_golden_file(path: Path, corpus: list[SourceDocument]) -> tuple[str, list[GoldenQuestion]]:
    """(golden-set version, validated questions)."""
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return str(data["version"]), load_golden(data, corpus)
