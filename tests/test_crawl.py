from a11yfix.agent import SharedAnswers
from a11yfix.crawl import pick, sitemap_urls, template_keys


def test_pick_stays_on_site_skips_files_and_samples_templates():
    links = ["/about", "/listing/a", "/listing/b", "/listing/c", "https://other.com/x", "/menu.pdf",
             "/about#team", "/c?x=1", "mailto:hi@shop.example"]
    assert pick("https://shop.example/", links, 10) == [
        "https://shop.example/", "https://shop.example/about", "https://shop.example/listing/a",
        "https://shop.example/listing/b", "https://shop.example/c"]


def test_pick_respects_cap_and_robots():
    links = [f"/p{i}" for i in range(20)]
    assert len(pick("https://s.example/", links, 5)) == 5
    got = pick("https://s.example/", ["/admin", "/shop"], 10, allowed=lambda u: "/admin" not in u)
    assert got == ["https://s.example/", "https://s.example/shop"]


def test_sitemap_and_index():
    pages, nested = sitemap_urls('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                 "<url><loc>https://s.example/a</loc></url><url><loc> https://s.example/b </loc></url></urlset>")
    assert pages == ["https://s.example/a", "https://s.example/b"] and nested == []
    pages, nested = sitemap_urls('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                 "<sitemap><loc>https://s.example/s1.xml</loc></sitemap></sitemapindex>")
    assert pages == [] and nested == ["https://s.example/s1.xml"]
    assert sitemap_urls("not xml") == ([], [])


def test_template_keys():
    assert template_keys("https://s.example/listing/farm-1") == ["/listing/*", "/*/farm-1"]
    assert template_keys("https://s.example/about") == ["/about"]
    cities = [f"/{c}/hotels" for c in ("pune", "anand", "delhi", "surat")]
    assert pick("https://s.example/", cities + ["/index.html"], 10) == [
        "https://s.example/", "https://s.example/pune/hotels", "https://s.example/anand/hotels"]


def test_same_element_asked_once_across_pages():
    calls = []

    class LLM:
        name = "fake"

        def ask(self, task, ctx, feedback=None):
            calls.append(feedback)
            return {"label": "Search", "reason": ""}

    shared = SharedAnswers(LLM())
    ctx = {"html": '<button class="search">\n</button>'}
    shared.ask("name", ctx)
    shared.ask("name", {"html": '<button class="search"> </button>'})
    assert len(calls) == 1
    shared.ask("name", ctx, feedback="too generic")  # a retry always asks the model again
    assert len(calls) == 2
