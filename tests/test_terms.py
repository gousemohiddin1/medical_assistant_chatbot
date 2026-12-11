from collections import Counter

from app.terms import missing_rare_words, stems


def test_stems_keep_the_first_five_letters_of_long_words_only() -> None:
    assert stems("Dosing of Edoxabans in an ICU, 4 mg") == {"dosin", "edoxa"}


def test_a_rare_word_missing_from_the_passage_is_reported() -> None:
    counts = Counter({"edoxa": 0, "pulmo": 40, "embol": 40})
    assert missing_rare_words(
        "dose of edoxaban for pulmonary embolism", "heparin pulmonary", counts, 3
    ) == ["edoxaban"]


def test_a_rare_word_found_in_the_passage_is_fine() -> None:
    counts = Counter({"edoxa": 1})
    assert missing_rare_words("edoxaban dose", "Edoxabans are given daily", counts, 3) == []


def test_a_common_word_missing_from_the_passage_is_ignored() -> None:
    counts = Counter({"spray": 52, "nasal": 251})
    assert missing_rare_words("nasal spray", "an injection", counts, 3) == []


def test_a_short_word_is_never_checked() -> None:
    assert missing_rare_words("tPA window", "stroke", Counter(), 3) == ["window"]


def test_two_uncommon_missing_words_together_are_reported() -> None:
    counts = Counter({"nasal": 251, "spray": 52, "epine": 9})
    question = "epinephrine nasal spray"
    assert missing_rare_words(question, "epinephrine injection", counts, 3, 300) == [
        "nasal",
        "spray",
    ]


def test_one_uncommon_missing_word_is_not_enough() -> None:
    counts = Counter({"nasal": 251, "epine": 9})
    assert missing_rare_words("epinephrine nasal", "epinephrine injection", counts, 3, 300) == []


def test_the_uncommon_rule_is_off_by_default() -> None:
    counts = Counter({"nasal": 251, "spray": 52})
    assert missing_rare_words("nasal spray", "injection", counts, 3) == []


def test_a_brand_name_is_added_when_its_generic_name_is_in_the_passage() -> None:
    from app.terms import with_brands_of_found_generics

    text = with_brands_of_found_generics(
        "Oseltamivir is given for influenza.", ["oseltamivir (Tamiflu) dosage for influenza"]
    )
    assert "Tamiflu" in text and text.startswith("Oseltamivir is given")


def test_a_brand_name_is_not_added_when_its_generic_name_is_missing() -> None:
    from app.terms import with_brands_of_found_generics

    text = with_brands_of_found_generics(
        "Anti-VEGF drugs treat wet macular degeneration.",
        ["aflibercept (Eylea) for macular degeneration", "plain query"],
    )
    assert "Eylea" not in text


def test_a_query_without_the_generic_and_brand_pattern_adds_nothing() -> None:
    from app.terms import with_brands_of_found_generics

    assert with_brands_of_found_generics("text", ["just a query", "dose (mg)"]) == "text"


def test_a_contraction_does_not_leave_a_fake_rare_word() -> None:
    counts = Counter()  # nothing in the book, so any checked word would be "rare"
    assert missing_rare_words("what if a seizure doesn't stop", "seizure stop", counts, 3) == []
    assert missing_rare_words("a fever that isn't treated", "fever treated", counts, 3) == []
    assert missing_rare_words("eylea", "unrelated text", counts, 3) == ["eylea"]


def test_a_brand_name_the_question_used_is_paired_with_the_generic_the_book_prints() -> None:
    from app.terms import book_names_for

    pairs = book_names_for(
        "What's the Zyvox dose for MRSA pneumonia?",
        ["What's the Zyvox dose for MRSA pneumonia?", "linezolid (Zyvox) dosage for MRSA"],
        "Linezolid 600 mg IV q 12 h may be used for some pulmonary infections.",
    )
    assert pairs == [("Zyvox", "linezolid")]


def test_no_pair_when_the_book_prints_the_brand_name_itself() -> None:
    from app.terms import book_names_for

    text = "Linezolid (Zyvox) 600 mg IV q 12 h."
    assert book_names_for("Zyvox dose?", ["linezolid (Zyvox) dose"], text) == []


def test_no_pair_when_the_generic_is_not_in_the_passage() -> None:
    from app.terms import book_names_for

    text = "Anti-VEGF drugs treat wet macular degeneration."
    assert book_names_for("Does Eylea work?", ["aflibercept (Eylea) for AMD"], text) == []


def test_no_pair_when_the_brand_was_not_in_the_question() -> None:
    from app.terms import book_names_for

    # the planner added a brand the person never typed: it must not reach the screen
    assert book_names_for("linezolid dose?", ["linezolid (Zyvox) dose"], "Linezolid 600 mg.") == []


def test_pairs_are_limited_and_not_repeated() -> None:
    from app.terms import book_names_for

    queries = [
        "alphadrug (Aaaaa) x",
        "alphadrug (Aaaaa) y",
        "bravodrug (Bbbbb)",
        "charliedrug (Ccccc)",
        "deltadrug (Ddddd)",
    ]
    asked = "Aaaaa Bbbbb Ccccc Ddddd?"
    text = "alphadrug bravodrug charliedrug deltadrug"
    assert [b for b, _ in book_names_for(asked, queries, text)] == ["Aaaaa", "Bbbbb", "Ccccc"]
