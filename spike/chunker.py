"""Phase 1, step 6: prototype chunker and token counts.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/chunker.py

Needs the embedder's tokenizer file (downloaded by Chroma's default embedder, see
spike_decisions.md section 6). It never downloads anything itself.

Chunking rules (design, "Chunking rules"): clean the page, lift each table or figure
placeholder out, split into sentences, pack sentences in order up to a maximum number of
characters, never cross a page. A heading line has no end punctuation, so it stays with
the sentence after it. It counts the tokens of every chunk with truncation turned off.
"""

import collections
import re
import statistics
import sys
from pathlib import Path

from cleanup import build_word_lists, join_lines, page_lines
from common import load_pages, sample_indexes
from tokenizers import Tokenizer

TOKENIZER_PATH = (
    Path.home() / ".cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/tokenizer.json"
)
TOKEN_LIMIT = 256
MIN_CHARS = 500
MAX_STEPS = (800, 700, 600, 500, 400, 300)
PLACEHOLDER = re.compile(r"\[(?:Table|Fig\.) \d+-\d+\.[^\]]*\]")
# A sentence end: . ? ! (a bracket or quote may follow), a space, then a capital or a bullet.
SENTENCE_BREAK = re.compile(r"(?<=[.?!])([)\"'”]?) +(?=[A-Z•])")
BULLET_BREAK = re.compile(r" +(?=• )")
ABBREVIATIONS = (
    "e.g.",
    "i.e.",
    "vs.",
    "approx.",
    "etc.",
    "Fig.",
    "No.",
    "Dr.",
    "St.",
    "Jr.",
    "Sr.",
    "cf.",
    "ca.",
    "spp.",
    "Inc.",
)
SHORT_FRAGMENT = 3


def split_sentences(text: str, guard: bool = True) -> list[str]:
    """Cut after . ? ! before a capital or bullet, except after a number or an abbreviation."""
    parts: list[str] = []
    start = 0
    for m in SENTENCE_BREAK.finditer(text):
        before = text[start : m.start(1)]
        word = before.split()[-1] if before.split() else ""
        after_number = len(word) > 1 and word[-2].isdigit()
        if guard and (word in ABBREVIATIONS or after_number):
            continue
        parts.append(text[start : m.start()].strip() + m.group(1))
        start = m.end()
    parts.append(text[start:].strip())
    out: list[str] = []
    for part in parts:
        out.extend(p for p in BULLET_BREAK.split(part) if p)
    return out


def chunk_page(text: str, max_chars: int, guard: bool = True) -> list[dict]:
    """Chunks as {"text", "placeholder", "long"} for one cleaned page text."""
    flags = bool(PLACEHOLDER.search(text))
    text = re.sub(r" +", " ", PLACEHOLDER.sub("", text)).strip()
    chunks: list[dict] = []
    current = ""
    for sentence in split_sentences(text, guard):
        if current and len(current) + 1 + len(sentence) > max_chars:
            chunks.append({"text": current})
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append({"text": current})
    for chunk in chunks:
        chunk["placeholder"] = flags
        chunk["long"] = len(chunk["text"]) > max_chars
    return chunks


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def measure(label, texts, tokenizer, max_chars) -> None:
    chunks = [(c, i) for i, t in enumerate(texts) for c in chunk_page(t, max_chars)]
    tokens = [len(tokenizer.encode(c["text"]).ids) for c, _ in chunks]
    chars = [len(c["text"]) for c, _ in chunks]
    over = sum(1 for n in tokens if n > TOKEN_LIMIT)
    long_ = sum(1 for c, _ in chunks if c["long"])
    last = {i for i in range(len(texts))}
    under = 0
    seen: collections.Counter[int] = collections.Counter(i for _, i in chunks)
    counted: collections.Counter[int] = collections.Counter()
    for c, i in chunks:
        counted[i] += 1
        if counted[i] < seen[i] and len(c["text"]) < MIN_CHARS:
            under += 1
    del last
    print(
        f"{label:<14} max {max_chars:4d}: {len(chunks):6d} chunks, chars median "
        f"{int(statistics.median(chars))} max {max(chars)}, tokens median "
        f"{int(statistics.median(tokens))} p95 {percentile(tokens, 0.95)} max {max(tokens)}; "
        f"over {TOKEN_LIMIT} tokens: {over} ({over / len(chunks):.1%}); "
        f"single sentence over max: {long_}; non-last chunks under {MIN_CHARS} chars: {under}"
    )


def main() -> int:
    if not TOKENIZER_PATH.exists():
        print(f"tokenizer not found at {TOKENIZER_PATH}: load the embedder once first")
        return 1
    tokenizer = Tokenizer.from_file(str(TOKENIZER_PATH))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    pages = load_pages()
    all_lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(all_lines)
    cleaned = [
        join_lines(lines, words, compounds, collections.Counter())
        for lines in all_lines
    ]
    sample = [cleaned[i] for i in sample_indexes(len(pages)) if cleaned[i]]
    whole = [t for t in cleaned if t]
    for max_chars in MAX_STEPS:
        measure("random sample", sample, tokenizer, max_chars)
    print()
    for max_chars in MAX_STEPS:
        measure("whole book", whole, tokenizer, max_chars)
    guarded = sum(len(split_sentences(t, True)) for t in whole)
    unguarded = sum(len(split_sentences(t, False)) for t in whole)
    print(
        f"\nsentence cuts avoided by the abbreviation and number guard: {unguarded - guarded} "
        f"({unguarded} sentences without the guard, {guarded} with it)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
