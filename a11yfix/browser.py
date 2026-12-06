"""A live browser page: scan with axe, read element context, apply and revert fixes.

Everything that touches the browser lives here, so the agent logic can be tested with a fake page.
"""
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

AXE_SOURCE = (Path(__file__).parent / "vendor" / "axe.min.js").read_text(encoding="utf-8")
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"]

# Run axe's UMD bundle inside a function whose parameters hide any AMD/CommonJS loader the
# site defines (otherwise axe registers itself with the site's loader and window.axe stays empty).
_INJECT = """src => {
  if (window.axe) return;
  window.axe = new Function('define', 'module', 'exports', src + '\\n;return axe;')();
}"""

_SCAN = """async tags => {
  const r = await axe.run(document, {runOnly: {type: 'tag', values: tags}, resultTypes: ['violations']});
  return r.violations.map(v => ({
    id: v.id, impact: v.impact, help: v.help, helpUrl: v.helpUrl,
    nodes: v.nodes.map(n => ({
      target: n.target, html: n.html, impact: n.impact, summary: n.failureSummary,
      data: ([...n.any, ...n.all, ...n.none].find(c => c.data && typeof c.data === 'object') || {}).data || null,
    })),
  }));
}"""

_CONTEXT = """sel => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
  let near = el.parentElement, nearText = '';
  while (near && near !== document.body) {
    nearText = clean(near.innerText);
    if (nearText.length > 15) break;
    near = near.parentElement;
  }
  let heading = '';
  for (const h of document.querySelectorAll('h1,h2,h3,h4,h5,h6')) {
    if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) heading = clean(h.innerText);
  }
  const labelEl = el.id ? document.querySelector('label[for="' + CSS.escape(el.id) + '"]') : null;
  const r = el.getBoundingClientRect();
  return {
    tag: el.tagName.toLowerCase(),
    html: el.outerHTML.slice(0, 700),
    text: clean(el.innerText).slice(0, 200),
    attrs: Object.fromEntries([...el.attributes].map(a => [a.name, a.value.slice(0, 200)])),
    href: el.href ? String(el.href) : '',
    src: el.currentSrc || el.src || '',
    svg_title: clean(el.querySelector('svg title')?.textContent),
    // Icon names from child icons (lucide-heart, fa-search, <use href="#icon-cart">): axe's HTML
    // snippet often stops at the opening tag, so without this the model never sees the icon.
    icons: [...new Set([...el.querySelectorAll('svg, i, span, use')].flatMap(n => [
      ...String(n.getAttribute('class') || '').split(/\\s+/)
        .filter(c => /^(lucide|fa|bi|icon|ri|mdi|ti|ph|heroicon|glyphicon)-/.test(c) && !/^fa-(solid|regular|brands|light|lg|xl|\\dx)$/.test(c))
        .map(c => c.replace(/^(lucide|fa|bi|icon|ri|mdi|ti|ph|heroicon|glyphicon)-/, '')),
      ...[n.getAttribute('data-icon'), n.getAttribute('data-lucide'),
          (n.getAttribute('href') || n.getAttribute('xlink:href') || '').split('#')[1]].filter(Boolean),
    ]))].slice(0, 5),
    link_only: (() => { const a = el.closest('a[href]'); return a && !clean(a.innerText) ? String(a.href) : ''; })(),
    label_text: clean(labelEl?.innerText),
    near_text: nearText.slice(0, 400),
    neighbours: [el.previousElementSibling, el.nextElementSibling].map(n => !n ? '' :
      '<' + n.tagName.toLowerCase() + (n.name ? ' name="' + n.name + '"' : '') + (n.id ? ' id="' + n.id + '"' : '')
      + '> ' + clean(n.innerText || n.value || n.getAttribute('aria-label') || '').slice(0, 40)),
    heading: heading.slice(0, 150),
    page_title: document.title,
    h1: clean(document.querySelector('h1')?.innerText).slice(0, 150),
    page_text: clean(document.body?.innerText).slice(0, 1500),
    lang_hints: {
      content_language: document.querySelector('meta[http-equiv="content-language" i]')?.content || '',
      og_locale: document.querySelector('meta[property="og:locale"]')?.content || '',
    },
    size: [Math.round(r.width), Math.round(r.height)],
  };
}"""

_SET_ATTR = """([sel, attr, value]) => {
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    out.push(el.getAttribute(attr));
    if (value === null) el.removeAttribute(attr); else el.setAttribute(attr, value);
    break;
  }
  return out.length ? {old: out[0]} : null;
}"""

_SET_TITLE = """value => {
  const had = !!document.querySelector('title');
  const old = document.title;
  if (value === null) { document.querySelector('title')?.remove(); return {old, had}; }
  document.title = value;
  return {old, had};
}"""

_LAYOUT = """sels => ({
  page: [document.documentElement.scrollWidth, document.documentElement.scrollHeight],
  els: sels.map(s => { const e = document.querySelector(s); if (!e) return null;
                       const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); }),
})"""


class PageError(RuntimeError):
    pass


class LivePage:
    """One page open in headless Chromium, with a DevTools Protocol session for CSS edits."""

    def __init__(self, url: str, headless: bool = True):
        self.url = url
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=headless)
            # bypass_csp lets axe run on sites with a strict Content-Security-Policy.
            ctx = self._browser.new_context(viewport={"width": 1280, "height": 900}, bypass_csp=True)
            self.page = ctx.new_page()
            try:
                self.page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            except PlaywrightError as e:
                raise PageError(f"could not load {url}: {e.message.splitlines()[0]}") from None
            try:
                self.page.wait_for_load_state("networkidle", timeout=10_000)
            except PlaywrightError:
                pass  # busy pages (analytics, live chat) never go idle; the DOM is ready anyway
            self.page.wait_for_timeout(500)
            if any("challenges.cloudflare.com" in f.url for f in self.page.frames) or                     self.page.title().strip().lower() in ("just a moment...", "attention required!"):
                raise PageError(f"{url} is behind a bot check (Cloudflare challenge). The tool does not "
                                "bypass these; scan a page you control, a staging copy, or a local folder.")
            self.sheets: dict[str, dict] = {}
            self.cdp = ctx.new_cdp_session(self.page)
            self.cdp.on("CSS.styleSheetAdded", lambda e: self.sheets.__setitem__(e["header"]["styleSheetId"], e["header"]))
            self.cdp.send("DOM.enable")
            self.cdp.send("CSS.enable")
        except Exception:
            self.close()
            raise

    def close(self):
        try:
            self._browser.close()
        except Exception:
            pass
        self._pw.stop()

    # ---- scanning and reading ----
    def scan(self) -> list[dict]:
        self.page.evaluate(_INJECT, AXE_SOURCE)
        return self.page.evaluate(_SCAN, AXE_TAGS)

    def context(self, selector: str) -> dict | None:
        return self.page.evaluate(_CONTEXT, selector)

    def links(self) -> list[str]:
        """Same-site links in the rendered page, including menus built by JavaScript."""
        return self.page.evaluate("""() => [...new Set([...document.querySelectorAll('a[href]')]
            .map(a => a.href).filter(h => h.startsWith(location.origin)))]""")

    def layout(self, selectors: list[str]) -> dict:
        return self.page.evaluate(_LAYOUT, selectors)

    def screenshot(self, selector: str, path: Path) -> bool:
        # Locator.screenshot can wait ~30s on hidden or zero-size elements, so clip the page instead.
        try:
            box = self.page.locator(selector).first.bounding_box(timeout=1_000)
            if not box or box["width"] < 1 or box["height"] < 1:
                return False
            pad = 12
            clip = {"x": max(box["x"] - pad, 0), "y": max(box["y"] - pad, 0),
                    "width": min(box["width"] + 2 * pad, 1280), "height": min(box["height"] + 2 * pad, 600)}
            self.page.screenshot(path=str(path), clip=clip, timeout=5_000)
            return True
        except PlaywrightError:
            return False

    # ---- applying and reverting ----
    def set_attr(self, selector: str, attr: str, value: str | None) -> str | None:
        res = self.page.evaluate(_SET_ATTR, [selector, attr, value])
        if res is None:
            raise PageError(f"element not found: {selector}")
        return res["old"]

    def set_title(self, value: str | None) -> dict:
        return self.page.evaluate(_SET_TITLE, value)

    def add_style(self, css: str):
        """Inject an override stylesheet. Returns a handle for remove_style."""
        return self.page.add_style_tag(content=css)

    def remove_style(self, handle) -> None:
        handle.evaluate("el => el.remove()")

    # ---- CSS source lookup through the DevTools Protocol ----
    def _node_id(self, selector: str) -> int:
        root = self.cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
        node = self.cdp.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
        if not node:
            raise PageError(f"element not found: {selector}")
        return node

    def color_source(self, selector: str) -> dict | None:
        """Find the author CSS declaration that gives this element its text colour: its own rules
        first, then the nearest ancestor that sets `color` (colour is inherited)."""
        matched = self.cdp.send("CSS.getMatchedStylesForNode", {"nodeId": self._node_id(selector)})
        levels = [(matched.get("inlineStyle"), matched.get("matchedCSSRules", []))]
        levels += [(i.get("inlineStyle"), i.get("matchedCSSRules", [])) for i in matched.get("inherited", [])]
        for inline, rules in levels:
            if inline and _color_prop(inline):
                return None  # colour set in a style="" attribute: handled with an override
            for match in reversed(rules):  # last matching rule wins (ignores !important ordering)
                rule = match["rule"]
                prop = _color_prop(rule["style"])
                if rule.get("origin") != "regular" or not prop or "range" not in rule["style"]:
                    continue
                sheet = self.sheets.get(rule["styleSheetId"], {})
                rng = rule["style"]["range"]
                return {
                    "sheet_id": rule["styleSheetId"],
                    "range": rng,
                    "css_text": rule["style"]["cssText"],
                    "prop_text": prop["text"],
                    "prop_value": prop["value"],
                    "selector": rule["selectorList"]["text"],
                    "url": sheet.get("sourceURL", ""),
                    "line": sheet.get("startLine", 0) + rng["startLine"] + 1,
                    "inline_sheet": bool(sheet.get("isInline")),
                }
        return None

    def sheet_text(self, sheet_id: str) -> str:
        return self.cdp.send("CSS.getStyleSheetText", {"styleSheetId": sheet_id})["text"]

    def set_sheet_text(self, sheet_id: str, text: str) -> None:
        self.cdp.send("CSS.setStyleSheetText", {"styleSheetId": sheet_id, "text": text})

    def set_style_text(self, src: dict, new_css_text: str) -> None:
        self.cdp.send("CSS.setStyleTexts", {"edits": [
            {"styleSheetId": src["sheet_id"], "range": src["range"], "text": new_css_text}]})


def _color_prop(style: dict) -> dict | None:
    for p in style.get("cssProperties", []):
        if p.get("name") == "color" and p.get("text") and not p.get("disabled") and p.get("parsedOk", True):
            return p
    return None
