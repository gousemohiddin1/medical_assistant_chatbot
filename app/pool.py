"""The pool of passages for the online reader.

Each search query (the question as typed, plus whatever the planner wrote) is searched on its own
with the hybrid search, re-ranked, and trimmed to its best few. The lists are then merged one rank
at a time, so every part of a multi-part question gets its best passages in before any part gets
its third. Duplicates are dropped, and the pool is cut to `settings.reader_pool`.
"""

from collections.abc import Sequence

import chromadb

from app.abbreviations import expand_question
from app.config import Settings
from app.keyword import hybrid_search
from app.rerank import Scorer, rerank
from app.search import Hit

SINGLE_QUERY_KEEP = 10  # with one query there is nothing to merge, so it keeps more


def build_pool(
    collection: chromadb.Collection,
    scorer: Scorer,
    settings: Settings,
    queries: Sequence[str],
    known: dict[str, str],
) -> list[Hit]:
    """The merged, re-ranked passages for `queries`, best first, at most `settings.reader_pool`."""
    keep = settings.reader_per_query if len(queries) > 1 else SINGLE_QUERY_KEEP
    ranked: list[list[Hit]] = []
    for text in queries:
        spelled = expand_question(text, known) if settings.expand else text
        also = [spelled] if spelled != text else []
        hits = hybrid_search(collection, text, settings.reader_pool, also)
        ranked.append(rerank(scorer, spelled, hits)[:keep])
    merged: list[Hit] = []
    seen: set[str] = set()
    for rank in range(keep):
        for hits in ranked:
            if rank < len(hits) and hits[rank].id not in seen:
                seen.add(hits[rank].id)
                merged.append(hits[rank])
    return merged[: settings.reader_pool]
