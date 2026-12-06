import subprocess

from a11yfix.export import overrides_css, report_md, source_patch

HTML = """<!DOCTYPE html>\r\n<html>\r\n<head><title></title></head>\r\n<body>\r\n  <button class="fav" type="button"><svg></svg></button>\r\n  <img src="a.png" alt>\r\n</body>\r\n</html>\r\n"""
CSS = ".note {\n  color: #999999;\n  font-size: 13px;\n}\n"


def fix(fid, rule, change, sels):
    return {"id": fid, "rule": rule, "help": rule, "help_url": "", "impact": "serious", "why": "", "status": "verified",
            "decision": "approved", "change": change, "attempts": [{"n": 1, "change": change, "result": "verified"}],
            "nodes": [{"selector": s, "html": "<x>", "summary": "", "data": None} for s in sels], "shots": {}}


def test_patch_is_minimal_and_applies(tmp_path):
    (tmp_path / "index.html").write_bytes(HTML.encode())
    (tmp_path / "style.css").write_text(CSS)
    page = {"url": (tmp_path / "index.html").as_uri(), "file": str(tmp_path / "index.html"), "fixes": [],
            "not_attempted": [], "before": {}, "after": {}}
    fixes = [
        fix("f1", "html-has-lang", {"kind": "attr", "attr": "lang", "value": "en"}, ["html"]),
        fix("f2", "button-name", {"kind": "attr", "attr": "aria-label", "value": 'Save "favourite"'}, [".fav"]),
        fix("f3", "image-alt", {"kind": "attr", "attr": "alt", "value": "", "decorative": True}, ["img"]),
        fix("f4", "document-title", {"kind": "title", "value": "Shop - Northwind"}, []),
        fix("f5", "color-contrast", {"kind": "css", "old": "#999999", "value": "#767676", "ratio_before": 2.8,
                                     "ratio_after": 4.54, "required": 4.5, "override_selectors": [],
                                     "sources": [{"url": (tmp_path / "style.css").as_uri(), "line": 1, "selector": ".note",
                                                  "inline_sheet": False, "old": "color: #999999;", "new": "color: #767676;"}]},
            [".note"]),
        fix("f6", "button-name", {"kind": "attr", "attr": "aria-label", "value": "Menu"}, [".missing"]),
    ]
    record = {"root": str(tmp_path), "mode": "folder"}
    patch, unmapped = source_patch(record, [(page, f) for f in fixes])
    assert '<html lang="en">' in patch
    assert 'aria-label="Save &quot;favourite&quot;"' in patch
    assert '<img src="a.png" alt="">' in patch
    assert "<title>Shop - Northwind</title>" in patch
    assert "+  color: #767676;" in patch
    assert [u[0] for u in unmapped] == ["f6"]
    # only the changed lines are touched
    assert sum(1 for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++")) == 5
    (tmp_path / "fixes.patch").write_text(patch, newline="")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "apply", "fixes.patch"], cwd=tmp_path, check=True)
    assert "\r\n" in (tmp_path / "index.html").read_bytes().decode()  # line endings kept


def test_overrides_and_report():
    f = fix("f1", "color-contrast", {"kind": "css", "old": "#999", "value": "#767676", "ratio_before": 2.8,
                                     "ratio_after": 4.54, "required": 4.5, "override_selectors": ["#promo > p"],
                                     "sources": [{"url": "https://x/s.css", "line": 12, "selector": ".note",
                                                  "inline_sheet": False, "old": "color: #999;", "new": "color: #767676;"}]},
            [".note"])
    css = overrides_css([f])
    assert ".note { color: #767676; }" in css and "#promo > p { color: #767676 !important; }" in css
    record = {"target": "https://x/", "id": "r", "started": "now", "provider": "mock",
              "pages": [{"url": "https://x/", "before": {"color-contrast": 3}, "after": {}, "fixes": [f],
                         "not_attempted": [{"rule": "region", "impact": "moderate", "count": 2, "why": "rule not covered"}]}]}
    md = report_md(record, all_verified=False)
    assert "Fixes approved for export | 1" in md and "| region | moderate | 2 |" in md


def test_tailwind_rule_points_back_to_the_class():
    from a11yfix.export import _utility_hint
    assert "`text-[#a8a29e]`" in _utility_hint(r".text-\[\#a8a29e\]")
    assert _utility_hint(".sitemap .tier-1 > a") == ""
