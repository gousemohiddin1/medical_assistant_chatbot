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
