"""Search result types shared by the retriever, the investigator (M8) and the evals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

# M7 baseline variants over the documents' tsvector, both ranked by ts_rank_cd:
#   and = websearch_to_tsquery (every term must match)
#   or  = the same lexemes joined with | (any term may match)
SearchMode = Literal["and", "or"]
SEARCH_MODES: tuple[SearchMode, ...] = ("and", "or")


@dataclass(frozen=True)
class SearchHit:
    source_key: str
    kind: str
    title: str
    score: float
