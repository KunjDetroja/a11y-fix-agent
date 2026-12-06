import pytest

from a11yfix.agent import check_in_page, guess_lang, make_groups
from a11yfix.llm import Mock, Rejected, build_prompt, keyword_hints, validate


@pytest.mark.parametrize("label", ["button", "Click here", "icon", "Button to search", "IMG_2041.jpg", ""])
def test_generic_or_filename_names_are_rejected(label):
    with pytest.raises(Rejected):
        validate("name", {"label": label, "reason": "x"})


def test_long_names_are_rejected():
    with pytest.raises(Rejected, match="words"):
        validate("name", {"label": "Book your Mars crater adventure package today and save ten percent", "reason": ""})


def test_good_name_is_cleaned():
    assert validate("name", {"label": ' "Open cart" ', "reason": "bag icon"})["label"] == "Open cart"


def test_alt_rules():
    assert validate("alt", {"decorative": True, "alt": "anything", "reason": ""})["alt"] == ""
    assert validate("alt", {"decorative": False, "alt": "image of a red wool scarf", "reason": ""})["alt"] == "A red wool scarf"
    for bad in ("hero_banner_v2", "DSC 0042", "x" * 200):
        with pytest.raises(Rejected):
            validate("alt", {"decorative": False, "alt": bad, "reason": ""})


def test_answer_must_be_an_object():
    with pytest.raises(Rejected):
        validate("title", ["not", "an", "object"])


def test_keyword_hints_from_attributes():
    assert keyword_hints({"attrs": {"class": "icon-btn fav"}}) == ["Save to favourites"]
    assert keyword_hints({"attrs": {"name": "qty"}}) == ["Quantity"]
    assert keyword_hints({"attrs": {"class": "btnSearch"}}) == ["Search"]
    assert keyword_hints({"attrs": {"class": "favicon-list"}}) == []  # whole words only
    # Tailwind utilities are not clues (size-11 is not about clothing sizes)
    assert keyword_hints({"attrs": {"class": "grid size-11 place-items-center md:flex"}}) == []
    # child icon names are
    assert keyword_hints({"attrs": {"class": "size-11"}, "icons": ["chevron-left"]}) == ["Previous"]
    assert keyword_hints({"attrs": {}, "icons": ["heart"]}) == ["Save to favourites"]


def test_in_page_checks():
    ctx = {"tag": "button", "attrs": {"class": "fav"}, "near_text": "Linen shirt 45 GBP Natural undyed flax"}
    with pytest.raises(Rejected, match="favourites"):
        check_in_page("name", {"label": "Add to bag"}, ctx, {}, attempt=1)
    check_in_page("name", {"label": "Add to bag"}, ctx, {}, attempt=2)  # only pushes back once
    with pytest.raises(Rejected, match="already"):
        check_in_page("name", {"label": "Favourite"}, ctx, {"favourite": "#other"}, attempt=2)
    with pytest.raises(Rejected, match="option values"):
        check_in_page("name", {"label": "Choose size S M L"}, {"tag": "input"}, {}, attempt=1)
    with pytest.raises(Rejected, match="only content of a link"):
        check_in_page("alt", {"decorative": True, "alt": ""}, {"link_only": "https://x/p"}, {}, attempt=1)
    with pytest.raises(Rejected, match="repeats"):
        check_in_page("alt", {"decorative": False, "alt": "Linen shirt 45 GBP natural flax"}, ctx, {}, attempt=1)


def test_feedback_reaches_the_prompt():
    p = build_prompt("name", {"tag": "button", "attrs": {"class": "fav"}}, "'Add to bag' does not match")
    assert "rejected: 'Add to bag' does not match" in p and "favourites" in p


def test_mock_baseline():
    assert Mock().ask("name", {"attrs": {"class": "search-toggle"}})["label"] == "Search"
    assert Mock().ask("alt", {"src": "https://x/img/divider.svg"})["decorative"] is True
    with pytest.raises(Rejected):
        Mock().ask("name", {}, feedback="try again")


def test_guess_lang():
    hints = {"content_language": "", "og_locale": ""}
    assert guess_lang({"lang_hints": hints, "page_text": "Der Hund und die Katze sind nicht mit der Maus"}) == "de"
    assert guess_lang({"lang_hints": {"content_language": "", "og_locale": "fr_FR"}, "page_text": ""}) == "fr"


def test_grouping_merges_same_cause_and_skips_out_of_scope():
    node = lambda sel, html, data=None: {"target": [sel], "html": html, "impact": "serious", "summary": "", "data": data}
    pair = {"fgColor": "#999", "bgColor": "#fff", "expectedContrastRatio": "4.5:1", "contrastRatio": 2.8}
    violations = [
        {"id": "color-contrast", "impact": "serious", "help": "", "helpUrl": "",
         "nodes": [node(".a", "<p>", pair), node(".b", "<p>", pair), node(".c", "<p>", {"fgColor": None})]},
        {"id": "link-name", "impact": "serious", "help": "", "helpUrl": "",
         "nodes": [node("#x", '<a href="/ig"></a>'), node("#y", '<a href="/ig"></a>'),
                   {"target": [["iframe", "a"]], "html": "<a>", "impact": "serious", "summary": "", "data": None}]},
        {"id": "region", "impact": "moderate", "help": "", "helpUrl": "", "nodes": [node("p", "<p>")]},
    ]
    groups, skipped = make_groups(violations)
    assert sorted(len(g["nodes"]) for g in groups) == [2, 2]
    assert {s["why"] for s in skipped} == {"background is an image or gradient", "element is inside an iframe or shadow DOM",
                                           "rule not covered by this version"}
