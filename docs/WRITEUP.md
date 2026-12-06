# Write-up: a11yfix, an accessibility fix agent

Kunj Detroja, Round 2

## 1. The problem

Frontend developers and small web agencies have to keep sites accessible. Scanners such as axe, Lighthouse and WAVE find the problems but do not fix them. For each violation, a developer has to:

1. read the rule;
2. find the element;
3. decide on the fix;
4. re-run the scan.

The slow part is judgement. What is this icon button called? Is this image decorative? Which darker shade of the brand colour passes contrast? Content changes every week, so new violations keep appearing.

The scale is large. WebAIM's yearly scan of the top million home pages finds detectable WCAG failures on about 95% of them, and six error types account for most of them. The European Accessibility Act has applied since June 2025. A fix cycle takes 30 to 60 minutes per site. For an agency with 10 sites, that is **5 to 10 hours a week**.

## 2. From brief to plan

I wrote [SPEC.md](SPEC.md) before any code and committed it first.

**Requirements**
- It must work on real, JavaScript-heavy sites, not only on a demo.
- The LLM's job must be judgement that code cannot do, and every answer must be checked.
- No paid keys.
- One failing fix must never stop a run.
- The output must say honestly what was not checked.

**Scope.** Eight rules cover most real failures: contrast, alt text, button, link and form-field names, page language and page title. Each rule is either:
- **computable**, so code fixes it (contrast uses the WCAG formula; language comes from the text); or
- **judgement**, so the LLM proposes and code checks.

**Cuts** (each is listed in the spec with the reason):
- source patches for React or Vue, because mapping rendered DOM back to components is its own project;
- crawling and pages behind a login;
- automatic pull requests;
- keyboard and focus testing.

**A change of plan during the build.** The first design verified fixes against source files, which only works on static HTML. Reviewers will try their own URLs, so I moved verification into the live browser DOM. Folder mode keeps the source patch as an extra.

## 3. Architecture and tech choices

```
scan (axe in Chromium) -> group by root cause -> propose (code | LLM) -> apply in live page
   -> verify: target gone + no new violations + layout unchanged -> retry with feedback (max 3)
   -> review UI (approve/reject) -> export: report, overrides CSS, source patch
```

- **Playwright and axe-core.** axe is the industry-standard rule engine, and a real browser sees the page users get, including script-rendered content.
  - axe is injected inside a function scope, so sites that ship their own module loader do not capture it.
  - CSP is bypassed only inside the tool's own browser context.
- **Chrome DevTools Protocol for contrast.** `CSS.getMatchedStylesForNode` finds the rule that actually sets the colour, including one inherited from an ancestor. The tool then edits that rule and re-checks the whole page. This fixes the root cause, catches side effects on other elements, and tells the developer the exact file and line.
  - On python.org, eight failing links came down to one rule, `.sitemap .tier-1 > a`, at line 2816 of the site's stylesheet.
  - If editing the rule causes a regression elsewhere, the next attempt uses a targeted override instead.
- **The LLM as a checked proposer, not an oracle.**
  - Prompts put the element's own evidence first: attributes, file name, enclosing link, a keyword hint, and a screenshot for vision models. Page text is labelled as belonging to *other* elements.
  - Output is JSON against a schema with length caps. Code then rejects generic, over-long or duplicate names, file names as alt text, and alt text that repeats the caption next to the image.
  - Every rejection, and every failed verification, goes back to the model as feedback.
- **Providers.**
  - Ollama is the default (local, free; `gemma3:4b` sees images).
  - Gemini free tier is an option.
  - `mock` is a rule-based baseline, so the LLM has something to beat.
  - All three use stdlib HTTP, so there is no SDK dependency.
- **A human gate.** Nothing is written to the user's code. A FastAPI page shows each verified fix with screenshots and reasoning. Only approved fixes are exported. The review page itself passes axe with zero violations.

## 4. How I verified it

1. **Unit tests** (30, no browser or model needed):
   - contrast maths and the closest-colour search;
   - answer validation;
   - grouping;
   - patch generation, which must apply with `git apply` and keep CRLF line endings;
   - the retry loop, using a fake page and a scripted LLM: a rejected answer is retried with feedback, a regression is reverted, the loop gives up after 3 attempts and leaves the page unchanged, page noise is not blamed on the fix, and one crashing fix does not stop the run.
2. **Evaluation against hand-written answers** on the bundled demo shop (18 seeded bugs): see the table below and [eval/results.md](../eval/results.md).
3. **Real sites**, with results below, failures included.

**Demo shop, 18 hand-written answers.** A fix is "verified" when axe passes in the live page. It is "correct" when the wording matches the expected answer.

| LLM | Fix groups verified | Answers correct | In-scope violations | Time |
| --- | --- | --- | --- | --- |
| mock (rule-based, no model) | 21/23 | 10/18 | 29 -> 2 | 8 s |
| Ollama qwen2.5:3b | 20/23 | 13/18 | 29 -> 3 | 104 s |
| Ollama gemma3:4b (vision) | 23/24 | 15/18 | 29 -> 1 | 132 s |

**Real public pages** (gemma3:4b on a laptop RTX 3050, 25 fixes per page at most, no regressions on any page):

| Page | axe violations (all rules) | In scope: before -> after | Fixes verified | Time |
| --- | --- | --- | --- | --- |
| Deque "Mars" demo (deliberately broken) | 65 | 22 -> 0 | 15/15 | 111 s |
| UW "Accessible University" before page | 50 | 17 -> 0 | 14/14 | 83 s |
| Wikipedia, "Web accessibility" article | 28 | 21 -> 1 | 7/8 | 70 s |
| Hacker News front page | 219 | 216 -> 0 | 4/4 | 33 s |
| python.org | 105 | 8 -> 0 | 1/1 | 5 s |
| books.toscrape.com (demo shop) | 221 | 135 -> 0 | 5/5 | 11 s |
| craigslist.org/about/sites | 46 | 1 -> 0 | 1/1 | 15 s |

Several fixes were large because grouping found the root cause. On Hacker News, one edit to the rule setting `#828282` fixed 212 elements. On books.toscrape, two edits fixed 92. Most of the violations left are rules outside version 1, such as `list`, `region` and `aria-*`. The report lists them as not attempted.

**What these numbers do not show.** "Verified" means the rule now passes. It does not mean the wording is good, and the tool makes mistakes:
- It marked a CAPTCHA image on the UW page as decorative.
- Wikipedia's citation backlinks got vague names such as "Jump to reference".
- The duplicate-name check made the Mars video links *different* ("Watch Mars video", "View Mars video") but not more *meaningful*.
- On the demo shop, gemma named the quantity −/+ buttons after the size picker next to them.

This is why nothing ships without a person's approval. The review page shows the reasoning and a screenshot for each fix, so a wrong label takes seconds to spot and reject. The code checks catch the mistakes they can. When a model gives a poor answer, the usual result is "needs a person", not a shipped error.

**Problems found by testing on real sites, and what changed:**
- **Bot checks.** The W3C "BAD" demo sits behind a Cloudflare check, so headless Chromium got the challenge page. The tool now detects this and stops with a clear message. It does not try to get past it.
- **Runaway generation.** On a marketing-heavy page, the 3B model kept writing inside a JSON string until its context filled, and one run took 12 minutes. Now the schema caps string length, the token count is capped, and over-long answers are rejected so the next attempt can correct them. The run dropped to 75 seconds.
- **Copied nearby text.** A small model labelled a heart icon "Add to bag" because that text sat next to it. Now the prompt lists the element's own clues and keyword hints, and code rejects labels that ignore them.
- **Wrongly blamed regressions.** Naming a link made axe's `region` rule report it as content outside a landmark, so correct fixes were being rejected. That landmark problem existed before the fix, so `region` is excluded from the regression check.
- **A hanging screenshot.** Screenshotting a zero-size element blocked for 30 seconds despite its timeout. The tool now clips the page instead.

## 5. Version 2

- Source mapping for frameworks: use source maps and React or Vue dev-tools hooks to map DOM nodes to components, then open a pull request.
- Crawl a whole site, with login support. Then group fixes across pages: one header fix applies to every page.
- More rules (`aria-*` validity, `heading-order`, `autocomplete`) and keyboard checks (focus visible, tab order) using Playwright key presses.
- A scheduled run in CI that comments on pull requests, so new violations are caught when the content changes.
- Show labels visibly: suggest a visible `<label>` where the layout allows, not only `aria-label`.
