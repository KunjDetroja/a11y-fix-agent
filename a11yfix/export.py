"""Turn approved fixes into things a developer can use: a report, an overrides stylesheet and,
for a folder of static HTML, a patch for the source files."""
import difflib
import html
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from bs4 import BeautifulSoup


def load(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


def save(run_dir: Path, record: dict) -> None:
    (run_dir / "run.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


def chosen(fix: dict, all_verified: bool) -> bool:
    return fix["status"] == "verified" and (fix["decision"] == "approved" or (all_verified and fix["decision"] != "rejected"))


def export(run_dir: Path, all_verified: bool = False) -> list[Path]:
    record = load(run_dir)
    out = run_dir / "export"
    out.mkdir(exist_ok=True)
    approved = [(p, f) for p in record["pages"] for f in p["fixes"] if chosen(f, all_verified)]
    written = [out / "report.md", out / "fixes.json"]
    written[0].write_text(report_md(record, all_verified), encoding="utf-8")
    written[1].write_text(json.dumps([dict(f, page=p["url"]) for p, f in approved], indent=2), encoding="utf-8")
    css = overrides_css([f for _, f in approved])
    if css:
        (out / "a11y-overrides.css").write_text(css, encoding="utf-8")
        written.append(out / "a11y-overrides.css")
    if record["mode"] == "folder":
        patch, unmapped = source_patch(record, approved)
        if patch:
            (out / "fixes.patch").write_text(patch, encoding="utf-8", newline="")
            written.append(out / "fixes.patch")
        for fid, why in unmapped:
            for _, f in approved:
                if f["id"] == fid:
                    f["patch_note"] = why
        written[1].write_text(json.dumps([dict(f, page=p["url"]) for p, f in approved], indent=2), encoding="utf-8")
    return written


# ---------------------------------------------------------------- overrides CSS

def overrides_css(fixes: list[dict]) -> str:
    rules = []
    for f in fixes:
        c = f["change"]
        if c["kind"] != "css":
            continue
        for s in c.get("sources", []):
            rules.append(f"/* {f['id']}: was {s['old']} at {s['url']}:{s['line']} */\n{s['selector']} {{ {s['new']} }}")
        if c.get("override_selectors"):
            rules.append(f"/* {f['id']}: colour set inline or by the browser default */\n"
                         f"{', '.join(c['override_selectors'])} {{ color: {c['value']} !important; }}")
    seen, unique = set(), []  # the same rule fixed on several pages of a crawl is written once
    for r in rules:
        body = r.split("*/", 1)[1]
        if body not in seen:
            seen.add(body)
            unique.append(r)
    rules = unique
    if not rules:
        return ""
    return ("/* Contrast fixes verified by a11yfix. Load this file after your other stylesheets,\n"
            "   or better, copy each value into the original rule shown in the comment. */\n\n" + "\n\n".join(rules) + "\n")


# ---------------------------------------------------------------- source patch (static HTML)

def _path(url: str) -> Path | None:
    u = urlparse(url)
    return Path(url2pathname(unquote(u.path))) if u.scheme == "file" else None


def _read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as f:  # keep CRLF so offsets and diffs match the file
        return f.read()


def _offsets(text: str) -> list[int]:
    starts, pos = [0], 0
    for line in text.splitlines(keepends=True):
        pos += len(line)
        starts.append(pos)
    return starts


def _tag_end(text: str, start: int) -> int:
    """Index of the '>' that closes the opening tag starting at text[start] == '<'."""
    quote = None
    for i in range(start + 1, len(text)):
        ch = text[i]
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == ">":
            return i
    raise ValueError("unclosed tag")


def _set_attr_edit(text: str, start: int, attr: str, value: str) -> tuple[int, int, str]:
    end = _tag_end(text, start)
    tag = text[start:end + 1]
    new_attr = f'{attr}="{html.escape(value, quote=True)}"'
    m = re.search(rf"\s{re.escape(attr)}(\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+))?(?=[\s/>])", tag, re.I)
    if m:
        return start + m.start(), start + m.end(), " " + new_attr
    at = end - 1 if text[end - 1] == "/" else end
    return at, at, " " + new_attr


def _find(soup_cache: dict, file: Path, selector: str):
    if file not in soup_cache:
        text = _read(file)
        soup_cache[file] = (text, BeautifulSoup(text, "html.parser"), _offsets(text))
    text, soup, starts = soup_cache[file]
    try:
        hits = soup.select(selector)
    except Exception:
        return None
    if len(hits) != 1 or hits[0].sourceline is None:
        return None
    el = hits[0]
    return text, el, starts[el.sourceline - 1] + el.sourcepos


def source_patch(record: dict, approved: list) -> tuple[str, list]:
    edits: dict[Path, list] = {}
    unmapped, cache = [], {}
    for page, fix in approved:
        file, c = Path(page["file"]) if page.get("file") else None, fix["change"]
        try:
            if c["kind"] == "attr":
                sels = ["html"] if c["attr"] == "lang" else [n["selector"] for n in fix["nodes"]]
                for sel in sels:
                    hit = _find(cache, file, sel)
                    if not hit:
                        raise LookupError(f"'{sel}' does not match exactly one tag in the source (the page may change the DOM with JavaScript)")
                    text, _, start = hit
                    edits.setdefault(file, []).append(_set_attr_edit(text, start, c["attr"], c["value"]))
            elif c["kind"] == "title":
                hit = _find(cache, file, "title") or _find(cache, file, "head")
                if not hit:
                    raise LookupError("no <head> in the source")
                text, el, start = hit
                end = _tag_end(text, start) + 1
                new = html.escape(c["value"])
                if el.name == "title":
                    close = text.lower().index("</title>", end)
                    edits.setdefault(file, []).append((end, close, new))
                else:
                    edits.setdefault(file, []).append((end, end, f"\n  <title>{new}</title>"))
            elif c["kind"] == "css":
                for s in c.get("sources", []):
                    css_file = _path(s["url"])
                    if not css_file or not css_file.exists():
                        raise LookupError(f"stylesheet {s['url']} is not a local file")
                    text = _read(css_file)
                    starts = _offsets(text)
                    line = text[starts[s["line"] - 1]:starts[s["line"]]] if s["line"] < len(starts) else ""
                    col = line.find(s["old"])
                    if col < 0:  # rule text spans lines; look in the rule's first few lines
                        window = text[starts[s["line"] - 1]:starts[min(s["line"] + 8, len(starts) - 1)]]
                        col = window.find(s["old"])
                    if col < 0:
                        raise LookupError(f"'{s['old']}' not found near {css_file.name}:{s['line']}")
                    at = starts[s["line"] - 1] + col
                    edits.setdefault(css_file, []).append((at, at + len(s["old"]), s["new"]))
                if c.get("override_selectors"):
                    unmapped.append((fix["id"], "part of this fix is only in a11y-overrides.css"))
        except (LookupError, ValueError) as e:
            unmapped.append((fix["id"], f"no source patch: {e}"))
    root = Path(record["root"])
    root = root if root.is_dir() else root.parent
    chunks = []
    for file, file_edits in sorted(edits.items()):
        orig = _read(file)
        new = orig
        for start, end, repl in sorted(set(file_edits), reverse=True):
            new = new[:start] + repl + new[end:]
        try:
            rel = file.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = file.name
        diff = difflib.unified_diff(orig.splitlines(keepends=True), new.splitlines(keepends=True),
                                    fromfile=f"a/{rel}", tofile=f"b/{rel}")
        chunks.append("".join(l if l.endswith("\n") else l + "\n\\ No newline at end of file\n" for l in diff))
    return "".join(chunks), unmapped


# ---------------------------------------------------------------- report

def _utility_hint(selector: str) -> str:
    """Tailwind and similar build CSS from class names, so the stylesheet line is generated code.
    Point at the class instead: searching the source for it finds the component."""
    if re.fullmatch(r"\.(\\.|[\w-])+", selector) and "\\" in selector:
        cls = re.sub(r"\\(.)", r"\1", selector[1:])
        return f" (generated CSS: search your source for the class `{cls}`)"
    return ""


def _change_text(c: dict) -> str:
    if c["kind"] == "css":
        where = "; ".join(f"`{s['selector']}` in {s['url']} line {s['line']}{_utility_hint(s['selector'])}"
                          for s in c.get("sources", []))
        extra = f" (override for {len(c['override_selectors'])} element(s))" if c.get("override_selectors") else ""
        return (f"text colour `{c['old']}` -> `{c['value']}`, contrast {c['ratio_before']}:1 -> "
                f"{c['ratio_after']}:1 (needs {c['required']}:1). Rule: {where or 'n/a'}{extra}")
    if c["kind"] == "title":
        return f"`<title>{c['value']}</title>`"
    if c.get("decorative"):
        return '`alt=""` (decorative image)'
    return f'`{c["attr"]}="{c["value"]}"`'


def report_md(record: dict, all_verified: bool) -> str:
    L = [f"# Accessibility fix report: {record['target']}", "",
         f"Run `{record['id']}`, {record['started']}, LLM: {record['provider']}.", ""]
    for p in record["pages"]:
        L += [f"## {p['url']}", ""]
        if p.get("error"):
            L += [f"Could not process this page: {p['error']}", ""]
            continue
        fixes = p["fixes"]
        verified = [f for f in fixes if f["status"] == "verified"]
        approved = [f for f in fixes if chosen(f, all_verified)]
        human = [f for f in fixes if f["status"] != "verified"]
        before, after = sum(p["before"].values()), sum(p["after"].values())
        L += ["| | |", "| --- | --- |",
              f"| Violations found by axe (all rules) | {before} |",
              f"| Violations left with the verified fixes applied | {after} |",
              f"| Fixes verified in the browser | {len(verified)} |",
              f"| Fixes approved for export | {len(approved)} |",
              f"| Need a person | {len(human)} |", ""]
        for title, items in (("Approved fixes", approved), ("Needs a person", human)):
            if not items:
                continue
            L += [f"### {title}", ""]
            for f in items:
                L += [f"**{f['id']}: {f['help']}** ({f['rule']}, {f['impact']}, {len(f['nodes'])} element(s))", "",
                      f"- Why it matters: {f['why']}"]
                if f["change"]:
                    L.append(f"- Change: {_change_text(f['change'])}")
                    if f["change"].get("reason"):
                        L.append(f"- Reasoning: {f['change']['reason']}")
                else:
                    L.append(f"- Last attempt: {f['attempts'][-1]['result'] if f['attempts'] else 'none'}")
                if f.get("patch_note"):
                    L.append(f"- Note: {f['patch_note']}")
                L.append(f"- Attempts: {len(f['attempts'])}. Rule help: {f['help_url']}")
                for n in f["nodes"][:5]:
                    L.append(f"- Element `{n['selector']}`: `{n['html'][:160]}`")
                if len(f["nodes"]) > 5:
                    L.append(f"- ... and {len(f['nodes']) - 5} more")
                L.append("")
        if p["not_attempted"]:
            L += ["### Not attempted", "", "| Rule | Impact | Elements | Why |", "| --- | --- | --- | --- |"]
            merged: dict[tuple, int] = {}
            for s in p["not_attempted"]:
                merged[(s["rule"], s["impact"], s["why"])] = merged.get((s["rule"], s["impact"], s["why"]), 0) + s["count"]
            L += [f"| {r} | {i} | {c} | {w} |" for (r, i, w), c in merged.items()]
            L.append("")
    L += ["## What this report does not cover", "",
          "Automated rules catch only part of WCAG. Keyboard access, focus order, screen-reader flow, captions and "
          "meaningful reading order still need a person to test. Labels added as `aria-label` are announced by screen "
          "readers but not shown; a visible `<label>` is better where the design allows it.", ""]
    return "\n".join(L)
