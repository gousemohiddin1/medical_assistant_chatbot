import numpy as np

from app.keyword import build_index, fuse, tokens

IDS = ["a", "b", "c"]
DOCS = [
    "Edoxaban is given once daily for venous thrombosis.",
    "Heparin is given by infusion for venous thrombosis and thrombosis prophylaxis.",
    "Measles begins with fever cough and rash.",
]
METAS = [{"context": ""}, {"context": "Chapter 1. Blood > "}, {}]


def test_tokens_lowercase_and_drop_stop_words() -> None:
    assert tokens("What is the Dose of Heparin, 5000 units?") == [
        "dose",
        "heparin",
        "5000",
        "units",
    ]


def test_a_rare_exact_word_ranks_its_chunk_first() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("edoxaban dose", 3)[0] == 0
    assert index.top("measles", 3) == [2]


def test_chunks_without_a_matching_word_are_left_out() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("quantum", 3) == []
    assert np.all(index.scores("quantum") == 0)


def test_the_label_is_searched_too() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("blood", 3) == [1]


def test_fuse_puts_a_chunk_in_both_lists_first() -> None:
    assert fuse(["x", "y", "z"], ["y", "q"])[0] == "y"
    assert set(fuse(["x"], ["q"])) == {"x", "q"}


def test_fuse_of_nothing_is_empty() -> None:
    assert fuse([], []) == []
