"""The fix loop: scan, group, propose, apply in the live page, verify, retry or give up.

A fix is only marked "verified" when, in the live page:
  1. axe no longer reports the targeted violation on any of the group's elements,
  2. no new violation appeared anywhere on the page, and
  3. the fixed elements did not move or resize.
"""
import base64
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from . import contrast
from .llm import LLMError, Rejected, keyword_hints, validate

IN_SCOPE = ("html-has-lang", "document-title", "color-contrast", "image-alt",
            "button-name", "link-name", "label", "select-name")
ATTR_RULES = {"button-name": "name", "link-name": "name", "label": "name", "select-name": "name", "image-alt": "alt"}
IMPACT = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}
MAX_ATTEMPTS = 3

WHY = {
    "html-has-lang": "Screen readers pick their pronunciation from the page language. Without it, text may be read with the wrong voice.",
    "document-title": "The title is the first thing a screen reader announces and the label of the browser tab.",
    "color-contrast": "Text below the WCAG contrast ratio is hard to read for people with low vision, and for anyone on a phone in sunlight.",
    "image-alt": "Screen readers cannot see images. Without alt text they read out the file name or nothing.",
    "button-name": "This button has no text a screen reader can announce; it is read as just \"button\".",
    "link-name": "This link has no text a screen reader can announce, so its purpose is unknown.",
    "label": "This form field has no label, so screen-reader users do not know what to type.",
    "select-name": "This drop-down has no label, so screen-reader users do not know what it chooses.",
}


def keys(violations: list[dict]) -> set[tuple[str, str]]:
    return {(v["id"], _sel(n)) for v in violations for n in v["nodes"]}


def counts(violations: list[dict]) -> dict[str, int]:
    return {v["id"]: len(v["nodes"]) for v in violations}


def _sel(node: dict) -> str:
    t = node["target"]
    return t[0] if len(t) == 1 and isinstance(t[0], str) else " >>> ".join(map(str, t))


def make_groups(violations: list[dict]) -> tuple[list[dict], list[dict]]:
    """Merge violations that one change fixes, e.g. the same icon in several places, or every
    element with the same failing colour pair. Returns (groups, not_attempted)."""
    groups: dict[tuple, dict] = {}
    skipped = []
    for v in violations:
        if v["id"] not in IN_SCOPE:
            skipped.append({"rule": v["id"], "help": v["help"], "impact": v["impact"], "count": len(v["nodes"]),
                            "why": "rule not covered by this version"})
            continue
        for n in v["nodes"]:
            if not (len(n["target"]) == 1 and isinstance(n["target"][0], str)):
                skipped.append({"rule": v["id"], "help": v["help"], "impact": v["impact"], "count": 1,
                                "why": "element is inside an iframe or shadow DOM"})
                continue
            if v["id"] == "color-contrast":
                d = n.get("data") or {}
                if not (d.get("fgColor") and d.get("bgColor")):
                    skipped.append({"rule": v["id"], "help": v["help"], "impact": v["impact"], "count": 1,
                                    "why": "background is an image or gradient"})
                    continue
                key = (v["id"], d["fgColor"], d["bgColor"], d.get("expectedContrastRatio"))
            elif v["id"] in ATTR_RULES:
                key = (v["id"], re.sub(r"\s+", " ", n["html"]))
            else:
                key = (v["id"],)
            g = groups.setdefault(key, {"rule": v["id"], "help": v["help"], "help_url": v["helpUrl"],
                                        "impact": n.get("impact") or v["impact"], "nodes": []})
            g["nodes"].append({"selector": _sel(n), "html": n["html"], "summary": n["summary"], "data": n.get("data")})
    ordered = sorted(groups.values(), key=lambda g: (IMPACT.get(g["impact"], 9), -len(g["nodes"])))
    return ordered, skipped


# ---------------------------------------------------------------- proposals

_STOPWORDS = {
    "en": "the and of to is in for you with are this that",
    "de": "der die und ist nicht das mit für sie ein eine",
    "fr": "le la les et est des pour une vous dans sur",
    "es": "el la los y es de para una que con por",
    "it": "il la che di per una non sono con del",
    "nl": "de het een en van is niet voor met zijn",
    "pt": "o os e de para uma não que com por",
}


def guess_lang(ctx: dict) -> str:
    """Language from page metadata, else from the most common function words in the text."""
    for hint in (ctx["lang_hints"].get("content_language"), ctx["lang_hints"].get("og_locale")):
        if hint and re.match(r"^[a-z]{2,3}([-_][A-Za-z]{2})?$", hint.strip()):
            return hint.strip().replace("_", "-").split("-")[0].lower()
    words = re.findall(r"\w+", ctx.get("page_text", "").lower())
    score = {lang: sum(w in set(sw.split()) for w in words) for lang, sw in _STOPWORDS.items()}
    return max(score, key=score.get) if any(score.values()) else "en"


def check_in_page(task: str, answer: dict, ctx: dict, used_names: dict, attempt: int) -> None:
    """Checks that need the page: two different controls must not share a name, an icon button's name
    should agree with the keywords on it, and alt text must not repeat the text right next to the
    image (a screen reader would read it twice)."""
    if task == "name":
        hints = keyword_hints(ctx)
        if attempt == 1 and ctx.get("tag") == "button" and hints and \
                not any(w.rstrip("s") in answer["label"].lower() for h in hints for w in h.lower().split() if len(w) > 3):
            raise Rejected(f"the button's own attributes suggest '{hints[0]}', but '{answer['label']}' does not "
                           "match; nearby text belongs to other elements")
        if sum(len(w) == 1 for w in answer["label"].split()) >= 3:
            raise Rejected(f"'{answer['label']}' copies a list of option values; name the control itself")
        other = used_names.get(answer["label"].lower())
        if other:
            raise Rejected(f"'{answer['label']}' is already the name of another control on this page ({other}); "
                           "say what makes this one different")
    if task == "alt" and answer["decorative"] and ctx.get("link_only"):
        raise Rejected("this image is the only content of a link, so it is not decorative: "
                       "its alt text must say where the link goes")
    if task == "alt" and not answer["decorative"]:
        alt_words = re.findall(r"\w+", answer["alt"].lower())
        near = set(re.findall(r"\w+", (ctx.get("near_text") or "").lower()))
        if len(alt_words) >= 4 and sum(w in near for w in alt_words) / len(alt_words) > 0.8:
            raise Rejected("the alt text repeats the text next to the image; describe what the image shows "
                           "in a few words, or mark it decorative if the text already says it all")


def propose(page, llm, group: dict, ctx: dict, attempt: int, feedback: str | None, used_names: dict) -> dict:
    rule = group["rule"]
    if rule == "html-has-lang":
        if attempt > 1:
            raise Rejected("language detection is deterministic; no other answer to try")
        return {"kind": "attr", "attr": "lang", "value": guess_lang(ctx), "reason": "detected from the page text"}
    if rule == "color-contrast":
        d = group["nodes"][0]["data"]
        required = float(str(d["expectedContrastRatio"]).split(":")[0])
        mode = "source" if attempt == 1 else "override"
        new = contrast.closest_passing(d["fgColor"], d["bgColor"], required, margin=0.05 if attempt < 3 else 0.3)
        if not new:
            raise Rejected(f"no shade of {d['fgColor']} reaches {required}:1 on {d['bgColor']}")
        return {"kind": "css", "mode": mode, "old": d["fgColor"], "bg": d["bgColor"], "value": new,
                "ratio_before": d.get("contrastRatio"), "ratio_after": round(contrast.ratio(new, d["bgColor"]), 2),
                "required": required, "reason": f"closest shade of {d['fgColor']} that passes {required}:1"}
    if rule == "document-title":
        answer = validate("title", llm.ask("title", ctx, feedback))
        return {"kind": "title", "value": answer["title"], "reason": answer["reason"]}
    task = ATTR_RULES[rule]
    if task == "alt" and ctx["tag"] != "img":
        raise Rejected(f"image role on a <{ctx['tag']}>; needs a person to choose between aria-label and role=presentation")
    answer = validate(task, llm.ask(task, ctx, feedback))
    check_in_page(task, answer, ctx, used_names, attempt)
    if task == "alt":
        return {"kind": "attr", "attr": "alt", "value": answer["alt"], "decorative": answer["decorative"],
                "reason": answer["reason"]}
    return {"kind": "attr", "attr": "aria-label", "value": answer["label"], "reason": answer["reason"]}


# ---------------------------------------------------------------- apply / revert

def apply(page, group: dict, change: dict):
    """Apply a change to the live page. Returns (undo function, details for the report)."""
    sels = [n["selector"] for n in group["nodes"]]
    if change["kind"] == "attr":
        targets = ["html"] if change["attr"] == "lang" else sels
        olds = [(s, page.set_attr(s, change["attr"], change["value"])) for s in targets]
        return lambda: [page.set_attr(s, change["attr"], old) for s, old in reversed(olds)], {}
    if change["kind"] == "title":
        prev = page.set_title(change["value"])
        return lambda: page.set_title(prev["old"] if prev["had"] else None), {}
    # css: edit the rule that sets the colour (mode=source), or add a scoped override
    backups, sources, overrides, seen = {}, [], [], set()
    for s in sels:
        src = page.color_source(s) if change["mode"] == "source" else None
        if not src or src["prop_value"].strip().lower() in ("inherit", "currentcolor", "unset", "initial"):
            overrides.append(s)
            continue
        if (src["sheet_id"], src["selector"], src["line"]) in seen:
            continue
        seen.add((src["sheet_id"], src["selector"], src["line"]))
        backups.setdefault(src["sheet_id"], page.sheet_text(src["sheet_id"]))
        new_prop = f"color: {change['value']}{' !important' if 'important' in src['prop_text'] else ''};"
        page.set_style_text(src, src["css_text"].replace(src["prop_text"], new_prop, 1))
        sources.append({"url": src["url"], "line": src["line"], "selector": src["selector"],
                        "inline_sheet": src["inline_sheet"], "old": src["prop_text"].strip(), "new": new_prop})
    handle = page.add_style(f"{', '.join(overrides)} {{ color: {change['value']} !important; }}") if overrides else None

    def undo():
        if handle:
            page.remove_style(handle)
        for sheet_id, text in backups.items():
            page.set_sheet_text(sheet_id, text)
    return undo, {"sources": sources, "override_selectors": overrides}


# ---------------------------------------------------------------- verify

def verify(page, group: dict, base: set, layout_before: dict, undo, reapply):
    """Returns (ok, reason, keys_after). On a new violation, checks whether the fix caused it:
    busy real pages (carousels, ads) change between scans on their own. A new violation counts only
    if it is still there on a second scan and is gone once the fix is undone."""
    sels = [n["selector"] for n in group["nodes"]]
    after = page.scan()
    now = keys(after)
    for v in after:
        if v["id"] == group["rule"]:
            for n in v["nodes"]:
                if _sel(n) in sels:
                    return False, f"axe still reports it on {_sel(n)}: {n['summary']}", now
    layout_after = page.layout(sels)
    for s, a, b in zip(sels, layout_before["els"], layout_after["els"]):
        if a and b and any(abs(x - y) > 2 for x, y in zip(a, b)):
            return False, f"the layout changed: {s} moved or resized from {a} to {b}", now
    # `region` flags named content outside landmarks. Naming an empty link always "creates" one,
    # but the missing landmark was there before; it is not a regression of this fix.
    new = {k for k in now - base if k[0] != "region"}
    if new:
        new &= keys(page.scan())  # transient: gone on a second scan with the fix still applied
    if new:
        undo()
        noise = keys(page.scan())  # persistent but there without the fix too
        reapply()
        caused = sorted(new - noise)
        if caused:
            return False, "it caused new violations: " + "; ".join(f"{r} on {s}" for r, s in caused[:3]), now
    return True, "", now


# ---------------------------------------------------------------- the loop

def fix_group(page, llm, group: dict, base: set, url: str, shots: Path, fid: str, log,
              used_names: dict) -> tuple[dict, set]:
    first = group["nodes"][0]["selector"]
    ctx = page.context(first) or {}
    ctx["url"] = url
    fix = {"id": fid, "rule": group["rule"], "help": group["help"], "help_url": group["help_url"],
           "impact": group["impact"], "why": WHY[group["rule"]], "nodes": group["nodes"],
           "status": "needs_human", "change": None, "attempts": [], "shots": {}, "decision": None}
    if page.screenshot(first, shots / f"{fid}-before.png"):
        fix["shots"]["before"] = f"shots/{fid}-before.png"
        if group["rule"] == "image-alt":  # vision models describe the picture itself
            ctx["image_b64"] = base64.b64encode((shots / f"{fid}-before.png").read_bytes()).decode()
    feedback = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            change = propose(page, llm, group, ctx, attempt, feedback, used_names)
        except (Rejected, LLMError) as e:
            fix["attempts"].append({"n": attempt, "change": None, "result": str(e)})
            feedback = str(e)
            if isinstance(e, Rejected) and ("deterministic" in str(e) or "baseline" in str(e) or "needs a person" in str(e)):
                break
            continue
        layout_before = page.layout([n["selector"] for n in group["nodes"]])
        undo, details = apply(page, group, change)
        state = {"undo": undo}

        def reapply():
            state["undo"], _ = apply(page, group, change)
        ok, reason, now = verify(page, group, base, layout_before, lambda: state["undo"](), reapply)
        change.update(details)
        fix["attempts"].append({"n": attempt, "change": change, "result": "verified" if ok else reason})
        if ok:
            fix.update(status="verified", change=change)
            if change.get("attr") == "aria-label":
                used_names[change["value"].lower()] = first
            if change["kind"] == "css" and page.screenshot(first, shots / f"{fid}-after.png"):
                fix["shots"]["after"] = f"shots/{fid}-after.png"
            log(f"  [ok]   {group['rule']:<15} x{len(group['nodes'])}  {_describe(change)}")
            return fix, now
        state["undo"]()
        feedback = f"after applying {_describe(change)}, {reason}"
    last = fix["attempts"][-1]["result"] if fix["attempts"] else "no attempt"
    log(f"  [human] {group['rule']:<15} x{len(group['nodes'])}  {last[:90]}")
    return fix, base


def _describe(change: dict) -> str:
    if change["kind"] == "css":
        return f"color {change['old']} -> {change['value']} ({change['ratio_before']}:1 -> {change['ratio_after']}:1)"
    if change["kind"] == "title":
        return f'<title>{change["value"]}</title>'
    if change.get("decorative"):
        return 'alt="" (decorative)'
    return f'{change["attr"]}="{change["value"]}"'


def run_page(page, llm, url: str, out_dir: Path, page_idx: int, max_fixes: int, log=print) -> dict:
    shots = out_dir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    before = page.scan()
    groups, skipped = make_groups(before)
    for g in groups[max_fixes:]:
        skipped.append({"rule": g["rule"], "help": g["help"], "impact": g["impact"], "count": len(g["nodes"]),
                        "why": f"over the cap of {max_fixes} fixes per page"})
    log(f"{url}\n  {sum(map(len, (v['nodes'] for v in before)))} violations, {len(groups)} fix groups in scope")
    base, fixes, used_names = keys(before), [], {}
    for i, g in enumerate(groups[:max_fixes]):
        fid = f"p{page_idx}f{i}"
        if not any((g["rule"], n["selector"]) in base for n in g["nodes"]):
            log(f"  [skip] {g['rule']:<15} already fixed by an earlier fix")
            continue
        try:
            fix, base = fix_group(page, llm, g, base, url, shots, fid, log, used_names)
        except Exception as e:  # one broken fix must not stop the run
            fix = {"id": fid, "rule": g["rule"], "help": g["help"], "help_url": g["help_url"], "impact": g["impact"],
                   "why": WHY[g["rule"]], "nodes": g["nodes"], "status": "error", "change": None,
                   "attempts": [{"n": 0, "change": None, "result": f"{type(e).__name__}: {e}"}], "shots": {},
                   "decision": None}
            log(f"  [error] {g['rule']:<15} {type(e).__name__}: {str(e)[:90]}")
        fixes.append(fix)
    after = page.scan()
    return {"url": url, "before": counts(before), "after": counts(after), "fixes": fixes, "not_attempted": skipped}


class SharedAnswers:
    """Within one run, the same element (same HTML) gets the same first answer on every page, so a header
    icon is named once, not once per page, and consistently. Each page still verifies the fix itself."""

    def __init__(self, llm):
        self.llm, self.name, self.memo = llm, getattr(llm, "name", "llm"), {}

    def ask(self, task: str, ctx: dict, feedback: str | None = None) -> dict:
        if feedback or task == "title":  # titles are per page; retries need a fresh answer
            return self.llm.ask(task, ctx, feedback)
        key = (task, re.sub(r"\s+", " ", ctx.get("html", "")))
        if key not in self.memo:
            self.memo[key] = self.llm.ask(task, ctx)
        return dict(self.memo[key])


def run(target: str, provider: str, model: str | None, max_fixes: int, runs_dir: Path, log=print,
        crawl: bool = False, max_pages: int = 10) -> Path:
    import json
    from .browser import LivePage, PageError
    from .llm import make

    llm = SharedAnswers(make(provider, model))
    path = Path(target)
    if path.is_dir():
        files = sorted(p for p in path.rglob("*.html") if ".git" not in p.parts)
        pages = [(f.resolve().as_uri(), str(f.resolve())) for f in files]
        mode = "folder"
    elif path.is_file():
        pages, mode = [(path.resolve().as_uri(), str(path.resolve()))], "folder"
    else:
        url = target if re.match(r"^https?://", target) else f"https://{target}"
        pages, mode = [(url, None)], "url"
        if crawl:
            from .crawl import discover
            try:
                first = LivePage(url)
                try:
                    links = first.links()
                finally:
                    first.close()
            except PageError as e:
                raise SystemExit(str(e)) from None
            pages = [(u, None) for u in discover(url, max_pages, links, log)]
            log(f"  crawl: scanning {len(pages)} pages (same site, robots.txt obeyed, 2 pages per template)")
    if not pages:
        raise SystemExit(f"no .html files found in {target}")

    slug = re.sub(r"[^a-z0-9]+", "-", (urlparse(pages[0][0]).netloc or path.name).lower()).strip("-") or "site"
    out = runs_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
    out.mkdir(parents=True)
    record = {"id": out.name, "target": target, "mode": mode, "root": str(path.resolve()) if mode == "folder" else None,
              "provider": llm.name, "crawl": crawl, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "pages": []}
    t0 = time.time()
    for i, (url, file) in enumerate(pages):
        try:
            page = LivePage(url)
        except PageError as e:
            log(f"{url}\n  [error] {e}")
            record["pages"].append({"url": url, "file": file, "error": str(e), "fixes": [], "not_attempted": []})
            continue
        try:
            result = run_page(page, llm, url, out, i, max_fixes, log)
        except Exception as e:
            result = {"url": url, "error": f"{type(e).__name__}: {e}", "fixes": [], "not_attempted": []}
            log(f"  [error] {result['error']}")
        finally:
            page.close()
        result["file"] = file
        record["pages"].append(result)
    record["seconds"] = round(time.time() - t0, 1)
    (out / "run.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return out
