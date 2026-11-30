"""Finding the chunks closest to a question. Chroma is read here and nowhere else.

`search` applies no cutoff: the evaluation needs the raw distances. The "I don't know"
decision is `within_cutoff`, kept separate so the cutoff can change without touching the search.
"""

import json
from dataclasses import dataclass

import chromadb
from chromadb.errors import NotFoundError

from app.config import Settings, collection_name
from app.extract import Placeholder


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    doc_name: str
    pdf_index: int
    page_label: str
    continues_prev: bool
    continues_next: bool
    distance: float  # cosine distance: 0 is the same direction, 1 is unrelated, 2 is opposite
    placeholders: tuple[Placeholder, ...] = ()
    score: float | None = None  # the re-ranker's score; None when the hit was not re-ranked
    context: str = ""  # "chapter > disease > section: " label; search and re-ranking only

    @property
    def search_text(self) -> str:
        """What the re-ranker reads: the label and the text. The quote is `text` alone."""
        return self.context + self.text


def open_collection(
    settings: Settings,
    pdf_hash: str,
    client: chromadb.ClientAPI,
    embedding_function: chromadb.EmbeddingFunction,
) -> chromadb.Collection | None:
    """The collection the current settings name, or None when it is missing or empty.

    None means "the index must be (re)built". A settings change gives a new name, so an old
    collection is never opened by mistake.
    """
    try:
        collection = client.get_collection(
            collection_name(settings, pdf_hash), embedding_function=embedding_function
        )
    except NotFoundError:
        return None
    return collection if collection.count() > 0 else None


def hit_from_row(chunk_id: str, text: str, meta: dict, distance: float) -> Hit:
    """Rebuild a Hit from what Chroma stored for a chunk."""
    placeholders = tuple(
        Placeholder(p["kind"], p["id"], p["title"]) for p in json.loads(meta["placeholders"])
    )
    return Hit(
        id=chunk_id,
        text=text,
        doc_name=meta["doc_name"],
        pdf_index=meta["pdf_index"],
        page_label=meta["page_label"],
        continues_prev=meta["continues_prev"],
        continues_next=meta["continues_next"],
        distance=distance,
        placeholders=placeholders,
        context=meta.get("context", ""),
    )


def search(collection: chromadb.Collection, question_text: str, top_k: int) -> list[Hit]:
    """The `top_k` chunks closest to the question, nearest first. No cutoff is applied.

    A blank question finds nothing. Fewer than `top_k` hits come back when the collection is
    smaller than that.
    """
    if not question_text.strip() or top_k < 1:
        return []
    result = collection.query(
        query_texts=[question_text],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    rows = zip(
        result["ids"][0],
        result["documents"][0],
        result["metadatas"][0],
        result["distances"][0],
        strict=True,
    )
    return [hit_from_row(*row) for row in rows]


def within_cutoff(hits: list[Hit], cutoff: float) -> Hit | None:
    """The best hit when its distance is at or below the cutoff; None otherwise."""
    if hits and hits[0].distance <= cutoff:
        return hits[0]
    return None


def within_score(hits: list[Hit], cutoff: float) -> Hit | None:
    """The first hit (the best after re-ranking) when its score is at or above the cutoff."""
    if hits and hits[0].score is not None and hits[0].score >= cutoff:
        return hits[0]
    return None
