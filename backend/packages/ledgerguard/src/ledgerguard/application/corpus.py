"""Sync the retrieval corpus into the documents table (M7): insert new, update changed,
delete removed, leave unchanged rows alone. Idempotent; runs as the schema owner."""

from __future__ import annotations

from dataclasses import dataclass

from ledgerguard.application.ports import UnitOfWorkFactory
from ledgerguard.rag.corpus import SourceDocument


@dataclass(frozen=True)
class SyncResult:
    inserted: int
    updated: int
    deleted: int
    unchanged: int


async def sync_corpus(
    uow_factory: UnitOfWorkFactory, docs: list[SourceDocument], *, corpus_version: str
) -> SyncResult:
    keys = [d.source_key for d in docs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate source keys in the corpus")
    async with uow_factory() as uow:
        stored = await uow.documents.content_hashes()
        new = [d for d in docs if d.source_key not in stored]
        changed = [
            d for d in docs if d.source_key in stored and stored[d.source_key] != d.content_sha256
        ]
        removed = sorted(stored.keys() - set(keys))
        await uow.documents.insert(new, corpus_version=corpus_version)
        await uow.documents.update(changed, corpus_version=corpus_version)
        await uow.documents.delete(removed)
        await uow.commit()
    return SyncResult(len(new), len(changed), len(removed), len(docs) - len(new) - len(changed))
