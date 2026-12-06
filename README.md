# a11yfix: an accessibility fix agent

Point it at a web page. It finds WCAG violations, works out a fix for each one, and **proves every fix in a real browser** before a person sees it. You review a list of verified changes, approve the ones you want, and export them as a report, a CSS file and, for static sites, a patch.

```
python -m a11yfix fix https://dequeuniversity.com/demo/mars/
  65 violations, 16 fix groups in scope
  [ok]   button-name     x1  aria-label="Select Date"
  [ok]   select-name     x1  aria-label="Select traveler type"
  [ok]   color-contrast  x3  color #acbad0 -> #aebbd1 (4.49:1 -> 4.55:1)
  [ok]   link-name       x1  aria-label="Go to Mars Map"
  ...
```

**Watch the 5-minute walkthrough:** [docs/walkthrough.mp4](docs/walkthrough.mp4)

**Who it is for:** frontend developers and small agencies that look after several sites. A scan, fix and re-check cycle takes 30 to 60 minutes per site by hand. With weekly content changes across 10 sites, that is 5 to 10 hours a week. This tool cuts it to a few minutes of review per site. See [docs/SPEC.md](docs/SPEC.md) for the problem and scope, and [docs/WRITEUP.md](docs/WRITEUP.md) for the design and results.

## Setup

You need Python 3.10 or newer.

```bash
git clone <this repo> a11y-fix-agent
cd a11y-fix-agent
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev]"
playwright install chromium
```

Then choose an LLM. None of them needs a paid key.

| `--llm` | Setup | Use it for |
| --- | --- | --- |
| `ollama` (default) | Install [Ollama](https://ollama.com), then `ollama pull gemma3:4b` | Real use. Runs locally, and the model can see images for alt text. Other models work with `--model`, for example `qwen2.5:3b`. |
| `gemini` | Free key from [Google AI Studio](https://aistudio.google.com/apikey), then set `GEMINI_API_KEY` | The best wording in the evaluation, and the fastest. Uses `gemini-3.5-flash-lite` by default; set `GEMINI_MODEL` to change it. Free-tier rate limits apply. |
| `mock` | Nothing | A rule-based baseline with no model. Handy to try the tool in seconds, and the yardstick the LLM is measured against. |

## Use it

**1. Fix a page.** Give it a live URL, a single `.html` file, or a folder of static HTML:

```bash
python -m a11yfix fix demo-site --llm mock                    # bundled demo shop, no model needed
python -m a11yfix fix https://dequeuniversity.com/demo/mars/  # a live site
```

To cover more of a site, add `--crawl`. The tool reads `sitemap.xml` and the links on the page, then fixes up to `--max-pages` pages (default 10):

```bash
python -m a11yfix fix https://books.toscrape.com/ --crawl --max-pages 10
```

The crawl stays on the same site, obeys `robots.txt`, and skips files. It covers one page of each template (`/listing/*`, `/*/hotels`) before taking second samples, because fixing the template fixes every page built from it. The same element on several pages gets the same name.

Each run is saved in `runs/<run-id>/`.

**2. Review.** Open the run in the browser, look at each fix (before and after screenshots, reasoning, the attempts), and approve or reject it:

```bash
python -m a11yfix serve runs/<run-id>      # then open http://127.0.0.1:8765/
```

**3. Export.** Click **Export approved**, or run `python -m a11yfix export runs/<run-id>`. The files go to `runs/<run-id>/export/`:

| File | What it is |
| --- | --- |
| `report.md` | Every fix with the element, the change, why it matters and where it lives in the code. Also what was not attempted, and why. |
| `fixes.json` | The same, for scripts. |
| `a11y-overrides.css` | Contrast fixes as CSS. Each rule names the original stylesheet and line, so you can copy the value into your source. |
| `fixes.patch` | Folder mode only. A patch for your HTML and CSS files that changes only the affected attributes and values. Apply it with `git apply fixes.patch`. |

Options: `--max-fixes N` (default 25 per page, worst impact first) and `--model NAME`.

## How it works

```
 scan          group              propose                  verify in the live page            review
 axe-core  ->  one fix per    ->  code: contrast, lang  ->  apply the change                ->  approve /
 in Chromium   root cause         LLM: names, alt text,     re-run axe: target gone?            reject,
                                  titles (JSON, checked      no new violations?                  export
                                  by code)                   layout unchanged?
                                       ^                           |
                                       +---- feedback, up to 3 ----+   then: revert, "needs a person"
```

- **Scan.** Playwright opens the page in Chromium and runs axe-core 4.14 with the WCAG 2.1 A/AA rules and best practices.
- **Group.** Violations that one change fixes become one fix: the same icon in five places, or every element that fails with the same colour pair.
- **Propose.** Code handles what can be calculated:
  - **Contrast:** the nearest passing shade of the same hue, from the WCAG formula. The Chrome DevTools Protocol finds the CSS rule that sets the colour, including inherited ones, and the tool edits that rule.
  - **Page language:** from page metadata and common words.

  The LLM handles judgement: accessible names for icon buttons, links and form fields, alt text (including whether an image is decorative), and page titles. It gets the element's own clues first (class, `data-*`, file name), then the page context. Vision models also get a screenshot of the image.
- **Check the answer.** Code rejects answers that are generic ("button", "click here"), too long, a file name, the same as another control's name, or a copy of the caption next to an image. The rejection reason goes back to the model.
- **Verify.** The change is applied to the live page and axe runs again. A fix passes only if:
  - the target violation is gone;
  - no new violation appeared anywhere (re-checked to rule out page noise such as carousels);
  - the elements did not move.

  Otherwise the reason goes back to the LLM for up to 3 attempts. Then the change is reverted and marked "needs a person".

Code map: [agent.py](a11yfix/agent.py) (the loop), [browser.py](a11yfix/browser.py) (Playwright, axe, CDP), [llm.py](a11yfix/llm.py) (providers, prompts, validation), [contrast.py](a11yfix/contrast.py), [export.py](a11yfix/export.py), [server.py](a11yfix/server.py) (review page).

## Tests and evaluation

```bash
python -m pytest -q                       # unit tests: no browser or model needed
python eval/run_eval.py mock ollama       # demo shop scored against hand-written answers
```

The evaluation runs the agent on [demo-site/](demo-site/), a small shop with 18 seeded bugs. It scores each answer against [eval/expected.json](eval/expected.json) and writes [eval/results.md](eval/results.md).

## Limits

- It fixes 8 common rules: `color-contrast`, `image-alt`, `button-name`, `link-name`, `label`, `select-name`, `html-has-lang` and `document-title`. Every other violation is listed in the report as not attempted.
- Automated checks cover only part of WCAG. Keyboard access, focus order and screen-reader flow still need a person.
- It finds only what axe flags. For example, axe accepts a placeholder such as "98765 43210" as a field's label, so that field is not reported.
- On Tailwind and similar sites, a contrast fix points to generated CSS. The report names the utility class to search for in your source, for example `text-[#a8a29e]`.
- It does not get past bot checks such as Cloudflare challenges. It stops with a clear message instead.
- Pages behind a login and content inside iframes or shadow DOM are not handled. `--crawl` samples a site; it does not scan every page.
- Source patches are for static HTML. For React, Vue and similar frameworks, use the report: it gives the element, an HTML snippet to search for, and the exact change.
- `aria-label` makes a control's name audible but not visible. A visible `<label>` is better where the design allows it.

## Licence

axe-core is vendored in `a11yfix/vendor/` under the Mozilla Public License 2.0 (see `AXE-LICENSE.txt`).
