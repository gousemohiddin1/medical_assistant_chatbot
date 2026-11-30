"""Chunking the cleaned pages and writing them to Chroma. Run: python -m app.index [--rebuild]

The chunk rules come from Phase 1 (spike_decisions.md sections 4 to 8): sentences packed in
order up to a maximum number of characters, never across a page, with a table or figure
placeholder lifted out of the text and kept as information on the chunk.
"""

import argparse
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import (
    Settings,
    cache_path,
    collection_name,
    load_settings,
    page_indexes,
    pdf_sha256,
)
from app.context import ContextState, labels_for_page
from app.extract import (
    PLACEHOLDER,
    Page,
    Placeholder,
    WordLists,
    build_word_lists,
    clean_text,
    page_count,
    page_edge_flags,
    read_pages,
    strip_watermark,
)

PDF_HASH_ID_LENGTH = 12
COLLECTION_PREFIX = "merck19_"
# A sentence end: . ? ! (a closing bracket or quote may follow), spaces, then a capital or a bullet.
SENTENCE_BREAK = re.compile(r"(?<=[.?!])([)\"'”]?) +(?=[A-Z•])")
BULLET_BREAK = re.compile(r" +(?=• )")


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str  # cleaned, placeholders removed
    pdf_index: int
    page_label: str
    chunk_no: int  # counted from 0 within the page
    continues_prev: bool
    continues_next: bool
    placeholders: tuple[Placeholder, ...] = ()
    context: str = ""  # "chapter > disease > section: " for the embedder; never part of the quote


@dataclass
class IndexReport:
    collection: str = ""
    pages_read: int = 0  # read without an error
    pages_failed: int = 0
    pages_empty: int = 0  # read, but no text is left after cleanup
    chunks_written: int = 0
    chunks_with_placeholders: int = 0
    chunks_under_min: int = 0  # not the last on their page, and shorter than the minimum
    other_collections: list[str] = field(default_factory=list)


def split_sentences(text: str, abbreviations: Sequence[str]) -> list[str]:
    """Cut after . ? ! before a capital or a bullet, except after an abbreviation or a number.

    A heading line has no end punctuation, so it stays in front of the sentence after it.
    Each bullet is its own sentence.
    """
    known = set(abbreviations)
    parts: list[str] = []
    start = 0
    for match in SENTENCE_BREAK.finditer(text):
        words = text[start : match.start(1)].split()
        last = words[-1].lstrip("([\"'") if words else ""  # "(e.g." counts as "e.g."
        if last in known or (len(last) > 1 and last[-2].isdigit()):
            continue
        parts.append(text[start : match.start()].strip() + match.group(1))
        start = match.end()
    parts.append(text[start:].strip())
    sentences: list[str] = []
    for part in parts:
        sentences.extend(piece for piece in BULLET_BREAK.split(part) if piece)
    return sentences


def chunk_page(text: str, max_chars: int, abbreviations: Sequence[str]) -> list[str]:
    """Pack the sentences of one page, in order, into chunks of at most `max_chars`.

    A sentence longer than the maximum becomes a chunk of its own. A short last chunk stays
    short: it is never joined with the next page.
    """
    chunks: list[str] = []
    current = ""
    for sentence in split_sentences(text, abbreviations):
        if current and len(current) + 1 + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def lift_placeholders(text: str) -> tuple[str, list[tuple[int, Placeholder]]]:
    """Take the placeholders out of the text.

    Returns the text without them (a placeholder in the middle of a sentence leaves the
    sentence joined around it) and, for each placeholder, the position in that text where it
    was taken out.
    """
    pieces: list[str] = []
    found: list[tuple[int, Placeholder]] = []
    last = 0
    collapsed = " ".join(text.split())

    def length_so_far() -> int:
        return len(" ".join(pieces))

    for match in PLACEHOLDER.finditer(collapsed):
        piece = collapsed[last : match.start()].strip()
        if piece:
            pieces.append(piece)
        kind = "Table" if match.group(1) == "Table" else "Figure"
        found.append((length_so_far(), Placeholder(kind, match.group(2), match.group(3).strip())))
        last = match.end()
    tail = collapsed[last:].strip()
    if tail:
        pieces.append(tail)
    return " ".join(pieces), found


def assign_placeholders(
    text: str, chunks: Sequence[str], lifted: Sequence[tuple[int, Placeholder]]
) -> list[tuple[Placeholder, ...]]:
    """For each chunk, the placeholders that were taken out of the text it covers.

    Chunks are consecutive pieces of `text`, so each one is located by searching forward. A
    placeholder that sat between two chunks goes with the earlier one.
    """
    ends: list[int] = []
    cursor = 0
    for chunk in chunks:
        start = max(text.find(chunk, cursor), cursor)
        cursor = start + len(chunk)
        ends.append(cursor)
    owned: list[list[Placeholder]] = [[] for _ in chunks]
    for offset, placeholder in lifted:
        for number, end in enumerate(ends):
            if offset <= end:
                owned[number].append(placeholder)
                break
        else:
            if owned:
                owned[-1].append(placeholder)
    return [tuple(group) for group in owned]


def build_chunks(
    page: Page,
    pdf_hash: str,
    settings: Settings,
    word_lists: WordLists | None = None,
    state: ContextState | None = None,
) -> list[Chunk]:
    """The chunks of one page: none for a failed page or a page with no text left.

    With `settings.context_prefix` and a `state` (shared by the pages in reading order) each chunk
    also carries its "chapter > disease > section" label.
    """
    if page.failed:
        return []
    text, lifted = lift_placeholders(clean_text(page.raw_text, page.label, word_lists))
    pieces = chunk_page(text, settings.chunk_max_chars, settings.abbreviations)
    owners = assign_placeholders(text, pieces, lifted)
    if settings.context_prefix and state is not None:
        labels = labels_for_page(page.pdf_index, page.raw_text, text, pieces, state)
    else:
        labels = [""] * len(pieces)
    chunks = []
    for number, (body, inside, label) in enumerate(zip(pieces, owners, labels, strict=True)):
        prev_flag, next_flag = page_edge_flags(body, number == 0, number == len(pieces) - 1)
        chunks.append(
            Chunk(
                id=f"{pdf_hash[:PDF_HASH_ID_LENGTH]}:{page.pdf_index}:{number}",
                text=body,
                pdf_index=page.pdf_index,
                page_label=page.label,
                chunk_no=number,
                continues_prev=prev_flag,
                continues_next=next_flag,
                placeholders=inside,
                context=label,
            )
        )
    return chunks


def write_cache(pages: Sequence[Page], path: Path) -> None:
    """Write the raw-page cache: one JSON line per page, sorted by pdf_index.

    The text keeps its raw form except that the watermark (which holds a personal email
    address) is removed, because the UI can show this text. Failed pages are left out.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted((p for p in pages if not p.failed), key=lambda p: p.pdf_index)
    lines = [
        json.dumps(
            {"pdf_index": p.pdf_index, "label": p.label, "text": strip_watermark(p.raw_text)},
            ensure_ascii=False,
        )
        for p in rows
    ]
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    temporary.replace(path)


def chunk_metadata(chunk: Chunk, settings: Settings) -> dict[str, str | int | bool]:
    """The values stored beside a chunk in Chroma (Chroma allows only plain values)."""
    return {
        "doc_name": settings.doc_name,
        "pdf_index": chunk.pdf_index,
        "page_label": chunk.page_label,
        "chunk_no": chunk.chunk_no,
        "continues_prev": chunk.continues_prev,
        "continues_next": chunk.continues_next,
        "context": chunk.context,
        "placeholders": json.dumps(
            [{"kind": p.kind, "id": p.id, "title": p.title} for p in chunk.placeholders]
        ),
    }


def index_pdf(
    settings: Settings,
    client: chromadb.ClientAPI,
    embedding_function: chromadb.EmbeddingFunction,
    rebuild: bool = False,
) -> IndexReport:
    """Read the pages in the active scope, write the cache and the chunks, return a report.

    Chunk ids are fixed by the PDF, the page and the position, so running again with the same
    settings overwrites the chunks instead of adding copies. `rebuild` deletes the collection first.
    """
    if not settings.pdf_path.exists():
        raise FileNotFoundError(f"The PDF was not found at {settings.pdf_path}. Put it there.")
    pdf_hash = pdf_sha256(settings.pdf_path)
    indexes = page_indexes(settings, page_count(settings.pdf_path))
    pages = list(read_pages(settings.pdf_path, indexes))
    word_lists = build_word_lists(pages)
    write_cache(pages, cache_path(settings))

    name = collection_name(settings, pdf_hash)
    if rebuild and any(c.name == name for c in client.list_collections()):
        client.delete_collection(name)
    collection = client.get_or_create_collection(
        name,
        embedding_function=embedding_function,
        configuration={"hnsw": {"space": "cosine"}},
    )

    report = IndexReport(collection=name)
    chunks: list[Chunk] = []
    state = ContextState()
    for page in pages:
        if page.failed:
            report.pages_failed += 1
            continue
        report.pages_read += 1
        page_chunks = build_chunks(page, pdf_hash, settings, word_lists, state)
        if not page_chunks:
            report.pages_empty += 1
        report.chunks_under_min += sum(
            1 for c in page_chunks[:-1] if len(c.text) < settings.chunk_min_chars
        )
        chunks.extend(page_chunks)
    report.chunks_with_placeholders = sum(1 for c in chunks if c.placeholders)

    size = settings.chroma_batch_size
    for start in range(0, len(chunks), size):
        batch = chunks[start : start + size]
        # The embedder reads label + text; Chroma stores the text alone, so a quote is the chunk.
        collection.upsert(
            ids=[c.id for c in batch],
            documents=[c.text for c in batch],
            embeddings=embedding_function([c.context + c.text for c in batch]),
            metadatas=[chunk_metadata(c, settings) for c in batch],
        )
    report.chunks_written = len(chunks)
    report.other_collections = sorted(
        c.name
        for c in client.list_collections()
        if c.name.startswith(COLLECTION_PREFIX) and c.name != name
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Index the PDF into Chroma.")
    parser.add_argument("--rebuild", action="store_true", help="delete the collection first")
    args = parser.parse_args(argv)
    settings = load_settings()
    if not settings.pdf_path.exists():
        print(f"The PDF was not found at {settings.pdf_path}. Put it there and run again.")
        return 2
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    report = index_pdf(settings, client, DefaultEmbeddingFunction(), rebuild=args.rebuild)
    print(f"scope: {settings.scope}")
    for key, value in vars(report).items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
