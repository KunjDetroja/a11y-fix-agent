"""The verify-and-retry loop, with a fake page and a scripted LLM (no browser, no model)."""
from pathlib import Path

from a11yfix.agent import run_page
from a11yfix.llm import LLMError


class FakePage:
    """Two unnamed buttons. Naming #search clears its violation; any label containing 'Bad'
    also breaks something else on the page, like a real regression would."""

    def __init__(self, noisy=False):
        self.attrs = {"#search": {}, "#fav": {}}
        self.noisy = noisy
        self.scans = 0

    def scan(self):
        self.scans += 1
        nodes = [{"target": [s], "html": f'<button id="{s[1:]}" class="{s[1:]}">', "impact": "critical",
                  "summary": "Element does not have an accessible name", "data": None}
                 for s, a in self.attrs.items() if not a.get("aria-label")]
        out = [{"id": "button-name", "impact": "critical", "help": "Buttons must have discernible text",
                "helpUrl": "https://dequeuniversity.com/rules/axe/button-name", "nodes": nodes}] if nodes else []
        if any("Bad" in (a.get("aria-label") or "") for a in self.attrs.values()):
            out.append({"id": "aria-allowed-attr", "impact": "critical", "help": "", "helpUrl": "",
                        "nodes": [{"target": ["#other"], "html": "<div>", "impact": "critical", "summary": "", "data": None}]})
        if self.noisy and self.scans % 2 == 0:  # a carousel that changes between scans on its own
            out.append({"id": "image-alt", "impact": "critical", "help": "", "helpUrl": "",
                        "nodes": [{"target": [f"#slide{self.scans}"], "html": "<img>", "impact": "critical", "summary": "", "data": None}]})
        return out

    def context(self, sel):
        return {"tag": "button", "attrs": {"class": sel[1:]}, "html": "<button>", "near_text": "Shop"}

    def layout(self, sels):
        return {"page": [1280, 900], "els": [[0, 0, 40, 40] for _ in sels]}

    def screenshot(self, sel, path):
        return False

    def set_attr(self, sel, attr, value):
        old = self.attrs[sel].get(attr)
        self.attrs[sel][attr] = value
        return old


class ScriptedLLM:
    def __init__(self, answers):
        self.answers = answers
        self.feedback = []

    def ask(self, task, ctx, feedback=None):
        self.feedback.append(feedback)
        answer = self.answers[ctx["attrs"]["class"]].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def run(page, answers, tmp_path: Path):
    llm = ScriptedLLM(answers)
    result = run_page(page, llm, "https://shop.example/", tmp_path, 0, max_fixes=10, log=lambda *a: None)
    return result, {f["nodes"][0]["selector"]: f for f in result["fixes"]}, llm


def test_rejected_answer_is_retried_with_feedback(tmp_path):
    page = FakePage()
    _, fixes, llm = run(page, {"search": [{"label": "button", "reason": ""}, {"label": "Search", "reason": ""}],
                               "fav": [{"label": "Favourite", "reason": ""}]}, tmp_path)
    assert fixes["#search"]["status"] == "verified"
    assert len(fixes["#search"]["attempts"]) == 2
    assert "generic" in llm.feedback[1]
    assert page.attrs["#search"]["aria-label"] == "Search"


def test_fix_that_causes_a_new_violation_is_reverted_and_retried(tmp_path):
    page = FakePage()
    _, fixes, _ = run(page, {"search": [{"label": "Bad search", "reason": ""}, {"label": "Search", "reason": ""}],
                             "fav": [{"label": "Favourite", "reason": ""}]}, tmp_path)
    first = fixes["#search"]["attempts"][0]["result"]
    assert "aria-allowed-attr" in first
    assert fixes["#search"]["status"] == "verified"


def test_gives_up_after_three_attempts_and_leaves_page_unchanged(tmp_path):
    page = FakePage()
    bad = {"label": "Bad", "reason": ""}
    result, fixes, _ = run(page, {"search": [{"label": "Search", "reason": ""}],
                                  "fav": [bad, dict(bad), LLMError("timed out")]}, tmp_path)
    assert fixes["#fav"]["status"] == "needs_human"
    assert len(fixes["#fav"]["attempts"]) == 3
    assert not page.attrs["#fav"].get("aria-label")
    assert result["after"] == {"button-name": 1}


def test_page_noise_is_not_blamed_on_the_fix(tmp_path):
    page = FakePage(noisy=True)
    _, fixes, _ = run(page, {"search": [{"label": "Search", "reason": ""}],
                             "fav": [{"label": "Favourite", "reason": ""}]}, tmp_path)
    assert all(f["status"] == "verified" for f in fixes.values())


def test_crash_in_one_fix_does_not_stop_the_run(tmp_path):
    page = FakePage()
    _, fixes, _ = run(page, {"search": [KeyError("boom")], "fav": [{"label": "Favourite", "reason": ""}]}, tmp_path)
    assert fixes["#search"]["status"] == "error"
    assert fixes["#fav"]["status"] == "verified"
