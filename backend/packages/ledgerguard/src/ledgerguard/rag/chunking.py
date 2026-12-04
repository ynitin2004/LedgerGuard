"""Chunkers behind one interface (M8, ADR-041). Pure: the semantic chunker receives its
embedding function from the caller.

Every chunk gets a header naming its document kind and title ("Case note: CN-0012 …"),
so a chunk cut from the middle of a document still says what it belongs to; both the
lexical index and the embeddings see the header. Chunk IDs are ``<source_key>#<ordinal>``
and are unique per chunker.
"""

from __future__ import annotations

import hashlib
import itertools
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from ledgerguard.rag.corpus import SourceDocument
from ledgerguard.rag.evals import percentile

KIND_LABEL = {"handbook": "Handbook", "glossary": "Glossary", "case_note": "Case note"}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

Embed = Callable[[list[str]], list[list[float]]]


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # <source_key>#<ordinal>, e.g. handbook/H-04#0
    source_key: str
    kind: str
    ordinal: int
    text: str  # header + body piece
    title: str = ""  # the document's title, weighted above the text in lexical search

    @property
    def content_sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


class Chunker(Protocol):
    @property
    def name(self) -> str: ...

    def split(self, body: str) -> list[str]: ...


def sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text.strip()) if s]


def _words(text: str) -> list[str]:
    return text.split()


def _pack(pieces: Sequence[str], max_words: int) -> list[str]:
    """Greedily join consecutive pieces while the result stays within ``max_words``; a piece
    longer than that on its own is cut at word boundaries."""
    out: list[str] = []
    current: list[str] = []
    for piece in pieces:
        words = _words(piece)
        if len(words) > max_words:
            if current:
                out.append(" ".join(current))
                current = []
            out.extend(" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words))
            continue
        if current and len(current) + len(words) > max_words:
            out.append(" ".join(current))
            current = []
        current.extend(words)
    if current:
        out.append(" ".join(current))
    return out


class WholeChunker:
    """The document is the chunk (the M7 unit), kept as the reference point."""

    name = "none"

    def split(self, body: str) -> list[str]:
        return [body]


@dataclass(frozen=True)
class FixedChunker:
    """Windows of ``words`` words, each overlapping the previous one by ``overlap`` words."""

    words: int = 60
    overlap: int = 15
    name: str = "fixed"

    def __post_init__(self) -> None:
        if not 0 <= self.overlap < self.words:
            raise ValueError("overlap must be smaller than the window")

    def split(self, body: str) -> list[str]:
        words = _words(body)
        step = self.words - self.overlap
        out = []
        for start in range(0, len(words), step):
            out.append(" ".join(words[start : start + self.words]))
            if start + self.words >= len(words):
                break
        return out


@dataclass(frozen=True)
class RecursiveChunker:
    """Paragraphs, then sentences, then words: the largest natural units within ``max_words``."""

    max_words: int = 80
    name: str = "recursive"

    def split(self, body: str) -> list[str]:
        out: list[str] = []
        for paragraph in (p for p in re.split(r"\n\s*\n", body) if p.strip()):
            if len(_words(paragraph)) <= self.max_words:
                out.append(" ".join(_words(paragraph)))
            else:
                out.extend(_pack(sentences(paragraph), self.max_words))
        return out


@dataclass(frozen=True)
class SemanticChunker:
    """Split between consecutive sentences whose embedding similarity is below this
    document's ``percentile``-th percentile (a relative threshold, so no absolute cut-off is
    tuned), then keep each piece within ``max_words``."""

    embed: Embed
    max_words: int = 80
    percentile: float = 25.0
    name: str = "semantic"

    def split(self, body: str) -> list[str]:
        sents = sentences(body)
        if len(sents) < 3:
            return _pack(sents, self.max_words)
        vectors = self.embed(sents)
        sims = [cosine(a, b) for a, b in itertools.pairwise(vectors)]
        threshold = percentile(sims, self.percentile)
        groups: list[list[str]] = [[sents[0]]]
        for sentence, sim in zip(sents[1:], sims, strict=True):
            if sim < threshold:
                groups.append([sentence])
            else:
                groups[-1].append(sentence)
        out: list[str] = []
        for group in groups:
            out.extend(_pack(group, self.max_words))
        return out


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def chunk_document(doc: SourceDocument, chunker: Chunker) -> list[Chunk]:
    header = f"{KIND_LABEL[doc.kind]}: {doc.title}."
    return [
        Chunk(f"{doc.source_key}#{i}", doc.source_key, doc.kind, i, f"{header} {piece}", doc.title)
        for i, piece in enumerate(chunker.split(doc.body))
        if piece.strip()
    ]


def chunk_corpus(docs: Sequence[SourceDocument], chunker: Chunker) -> list[Chunk]:
    return [chunk for doc in docs for chunk in chunk_document(doc, chunker)]
