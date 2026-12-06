"""Find the public pages of a site: sitemap.xml plus the links on the start page.

Rules: same host only, robots.txt is obeyed, files (PDF, images...) are skipped, and pages that share a
template (/listing/a, /listing/b...) are sampled, not all scanned: fixing the template fixes them all.
"""
import re
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from urllib.parse import urldefrag, urljoin, urlparse

AGENT = "a11yfix"
SKIP_EXT = re.compile(r"\.(pdf|jpe?g|png|gif|svg|webp|avif|ico|zip|gz|mp4|mp3|webm|docx?|xlsx?|pptx?|csv|json|xml|txt|css|js)$", re.I)


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(5_000_000).decode("utf-8", errors="replace")


def sitemap_urls(xml_text: str) -> tuple[list[str], list[str]]:
    """Returns (page URLs, nested sitemap URLs) from a sitemap or sitemap index."""
    try:
        root = ET.fromstring(xml_text.encode())
    except ET.ParseError:
        return [], []
    locs = [e.text.strip() for e in root.iter() if e.tag.endswith("loc") and e.text]
    if root.tag.endswith("sitemapindex"):
        return [], locs
    return locs, []


def template_keys(url: str) -> list[str]:
    """Pages that differ in one path part usually share a template: /listing/x -> /listing/*, and
    /pune/hotels, /delhi/hotels -> /*/hotels. A page counts against both shapes."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) < 2:
        return ["/" + "/".join(parts)]
    return ["/" + "/".join(parts[:-1] + ["*"]), "/" + "/".join(["*"] + parts[1:])]


def pick(start: str, candidates: list[str], max_pages: int, per_template: int = 2, allowed=lambda u: True) -> list[str]:
    host = urlparse(start).netloc
    seen, per, out = set(), {}, []
    for raw in [start] + candidates:
        url = urldefrag(urljoin(start, raw.strip()))[0].split("?")[0]
        u = urlparse(url)
        if u.scheme not in ("http", "https") or u.netloc != host or SKIP_EXT.search(u.path):
            continue
        key = re.sub(r"/(index\.html?)?$", "", url)
        if key in seen or not allowed(url):
            continue
        seen.add(key)
        tpls = template_keys(url)
        if any(per.get(t, 0) >= per_template for t in tpls) and url != start:
            continue
        for t in tpls:
            per[t] = per.get(t, 0) + 1
        out.append(url)
        if len(out) >= max_pages:
            break
    return out


def discover(start: str, max_pages: int, page_links: list[str], log=print) -> list[str]:
    """page_links: links read from the rendered start page (so JavaScript-built menus count too)."""
    origin = f"{urlparse(start).scheme}://{urlparse(start).netloc}"
    robots = urllib.robotparser.RobotFileParser(origin + "/robots.txt")
    sitemaps = [origin + "/sitemap.xml"]
    try:
        text = _get(origin + "/robots.txt")
        robots.parse(text.splitlines())
        sitemaps = [l.split(":", 1)[1].strip() for l in text.splitlines() if l.lower().startswith("sitemap:")] or sitemaps
    except Exception:
        robots.parse([])  # no robots.txt: everything allowed
    found: list[str] = []
    for sm in sitemaps[:3]:
        try:
            pages, nested = sitemap_urls(_get(sm))
            for n in nested[:5]:
                pages += sitemap_urls(_get(n))[0]
            found += pages
        except Exception:
            continue
    log(f"  crawl: {len(found)} URLs in the sitemap, {len(page_links)} links on the start page")
    # Shortest paths first: section pages before deep pages, so a small budget still covers the site.
    candidates = sorted(dict.fromkeys(found + page_links), key=lambda u: (urlparse(u).path.count("/"), len(u)))
    allowed = lambda u: robots.can_fetch(AGENT, u)
    # One page per template first, so a small budget reaches every kind of page; then second samples.
    first = pick(start, candidates, max_pages, per_template=1, allowed=allowed)
    return pick(start, first + candidates, max_pages, allowed=allowed)


if __name__ == "__main__":
    links = ["/about", "/index.html", "/listing/a", "/listing/b", "/listing/c", "https://other.com/x", "/menu.pdf", "/about#team", "/c?x=1"]
    got = pick("https://shop.example/", links, 10)
    assert got == ["https://shop.example/", "https://shop.example/about", "https://shop.example/listing/a",
                   "https://shop.example/listing/b", "https://shop.example/c"], got
    print("ok", got)
