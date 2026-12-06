# Write-up: a11yfix, an accessibility fix agent

Kunj Detroja, Round 2

## 1. Problem

Scanners such as axe, Lighthouse and WAVE *find* accessibility violations. They do not fix them. A developer still reads each rule, finds the element, decides on the fix, and re-scans. The slow part is judgement:
- What is this icon button called?
- Is this image decorative?
- Which darker shade of the brand colour passes contrast?

WebAIM finds detectable WCAG failures on about 95% of the top million home pages, and the European Accessibility Act has applied since June 2025. A fix cycle takes 30 to 60 minutes per site. For an agency with 10 sites and weekly content changes, that is **5 to 10 hours a week**. a11yfix turns it into a few minutes of reviewing fixes that have already been proven.

## 2. From brief to plan

I wrote [SPEC.md](SPEC.md) before any code.

**Requirements:**
- It works on real, JavaScript-heavy sites.
- The LLM does only the judgement code cannot do, and every answer is checked.
- No paid keys.
- One failing fix never stops a run.
- The output states what was not checked.

**Scope:** eight rules that cover most real failures. Each is either computable, so code fixes it (contrast, page language), or a judgement call, so the LLM proposes and code checks (names for buttons, links and form fields; alt text; page title).

**Cuts** (reasons are in the spec):
- source patches for React or Vue;
- pages behind a login (a sampling `--crawl` was added late; a full-site crawl is cut);
- automatic pull requests;
- keyboard and focus testing.

**A change of plan during the build:** I first verified fixes against source files. That only works for static HTML, and reviewers will try their own URLs, so verification moved into the live browser. The source patch stays as an extra for static folders.

## 3. Architecture and tech choices

```
scan (axe-core in Chromium) -> group by root cause -> propose (code or LLM) -> apply in the live page
 -> verify: target gone + no new violations + layout unchanged -> else retry with feedback (max 3)
 -> review page (approve / reject) -> export: report, overrides CSS, source patch for static sites
```

- **Playwright and axe-core.** A real browser sees what users get, including content rendered by scripts. axe is injected inside a function scope, so sites with their own module loader cannot capture it.
- **Chrome DevTools Protocol for contrast.** It finds the CSS rule that really sets the colour, including inherited ones. The tool edits that rule and re-checks the whole page. This fixes the root cause and catches side effects, and the report gives the exact file and line. If the edit causes a regression, the next attempt uses a targeted override instead.
- **The LLM proposes; code checks.**
  - Prompts put the element's own evidence first: attributes, file name, neighbouring elements, keyword hints, and a screenshot for vision models.
  - Answers are JSON against a length-capped schema.
  - Code rejects generic, over-long or duplicate names, file names used as alt text, alt text that repeats the caption next to it, and a "decorative" decision on an image that is the only content of a link.
  - Each rejection, and each failed verification, goes back to the model as feedback.
- **Providers.** Ollama is the default: local, free, and `gemma3:4b` can see images. The Gemini free tier is an option; testing it found that the documented default model had been retired for new keys, so the default is now one that works. `mock` is a rule-based baseline for the LLM to beat. All use stdlib HTTP.
- **A human gate.** Nothing touches the user's code until a person approves it on the review page, which shows the reasoning and screenshots. The review page itself has zero axe violations.

## 4. How I verified it

**30 unit tests**, with no browser or model needed:
- contrast maths and the colour search;
- answer validation and grouping;
- patches, which must pass `git apply` and keep CRLF line endings;
- the retry loop, with a fake page and a scripted LLM: a rejected answer is retried with feedback; a regression is reverted; the loop stops after 3 attempts and leaves the page unchanged; page noise is not blamed on the fix; and one crashing fix does not stop the run.

**Demo shop with 18 hand-written answers** ([eval/results.md](../eval/results.md)). "Verified" means axe passes in the live page. "Correct" means the wording matches the expected answer.

| LLM | Groups verified | Correct | In-scope violations | Time |
| --- | --- | --- | --- | --- |
| mock (no model) | 21/23 | 10/18 | 29 -> 2 | 8 s |
| Ollama qwen2.5:3b | 21/23 | 14/18 | 29 -> 2 | 105 s |
| Ollama gemma3:4b (vision) | 22/24 | 15/18 | 29 -> 2 | 152 s |
| Gemini 3.5 Flash-Lite (free tier, vision) | 22/24 | 15-17/18 over two runs | 29 -> 2 | 81 s |

**Real public pages** (gemma3:4b on a laptop GPU; no regressions on any page):

| Page | axe violations | In scope: before -> after | Verified | Time |
| --- | --- | --- | --- | --- |
| Deque "Mars" demo (deliberately broken) | 65 | 22 -> 0 | 15/15 | 111 s |
| UW "Accessible University" before page | 50 | 17 -> 0 | 14/14 | 83 s |
| Wikipedia, "Web accessibility" | 28 | 21 -> 1 | 7/8 | 70 s |
| Hacker News | 219 | 216 -> 0 | 4/4 | 33 s |
| books.toscrape.com | 221 | 135 -> 0 | 5/5 | 11 s |

**A real production codebase (Rentra, Next.js and Tailwind).** On the live site, 6 of 8 pages have 0 violations. The other 2 show 2 real `label-content-name-mismatch` issues, traced to `BookingPriceBox.jsx` and reported as outside scope. In a throwaway copy with 5 seeded bugs, it named the photo arrows "Go back to previous photo" and "View next photo", named the heart button "Save to favourites", and fixed the contrast and traced it to the Tailwind class. The other two seeds were correctly not flagged (Next.js adds `alt=""` itself; axe accepts a placeholder as a label). The first run named the arrows "View larger photo" because the class `size-11` was read as a clue; utility classes are now ignored and the icon names inside the button (`lucide-chevron-left`) are used instead.

**Whole sites (`--crawl`).** On Rentra, the crawl read 1,101 sitemap URLs, picked 10 pages, one per template first, and reached the listing page with the 2 known issues. On books.toscrape, it fixed 10 pages, and each repeated element was named once for the whole site.

Grouping by root cause pays off: on Hacker News, one CSS rule edit fixed 212 elements. Most of the violations left belong to rules outside version 1, which the report lists as not attempted.

**Where it is wrong.** "Verified" means the rule passes, not that the wording is good.
- It called a CAPTCHA image decorative.
- Wikipedia's citation backlinks got vague names ("Jump to reference").
- On the demo shop, it named the quantity −/+ buttons after the size picker beside them.

So nothing ships without approval. When the model gives a poor answer, the usual result is "needs a person", not a shipped error.

**Found by real-site testing and fixed:**
- **Cloudflare bot checks:** the tool now detects them and stops with a clear message. It does not bypass them.
- **Runaway generation:** the 3B model kept writing inside a JSON string until its context filled, so one run took 12 minutes. The schema now caps string length and the token count is capped; the run took 75 seconds.
- **Copied nearby text:** a heart icon was labelled "Add to bag". The element's own clues are now in the prompt, and code cross-checks them.
- **Wrongly blamed regressions:** axe's `region` rule flagged correct fixes, and carousels changed between scans. A new violation now counts only if it survives a second scan and disappears when the fix is undone.

## 5. Version 2

- Framework source mapping (source maps, React and Vue hooks) and automatic pull requests.
- Crawl whole sites, including pages behind a login, and merge fixes to shared templates into a single change.
- More rules (`aria-*`, `heading-order`, `autocomplete`) and keyboard checks with Playwright.
- A CI job that comments on pull requests when content adds violations.
- Suggest visible `<label>`s, not only `aria-label`.
- Use a stronger model to review what axe *passes*: useless alt text ("image123"), vague links ("read more"), labels that don't match the field. A better model finds more problems here; for the rules axe checks, it only writes better fixes.
