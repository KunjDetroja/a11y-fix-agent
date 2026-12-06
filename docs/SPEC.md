# Spec: accessibility fix agent

This spec was written before any code. It turns the one-line brief ("build an AI tool that saves a real person or team at least one hour a week") into something buildable in about six hours.

## Problem

**Who:** frontend developers and small web agencies that maintain several websites.

**The problem today:**
- Automated checkers such as axe, Lighthouse and WAVE are good at *finding* WCAG violations. They do not fix them.
- A developer reads each rule ("buttons must have discernible text"), finds the element in the code and decides on the right fix. Then they re-run the checker, and repeat.
- The fiddly part is judgement:
  - What should this icon button be called?
  - Is this image decorative or informative, and what should its alt text say?
  - Which darker shade of the brand colour passes contrast?
- Content changes every week, so new violations keep appearing.

**Why it matters:**
- Most pages have these problems. WebAIM's annual scan of the top million home pages finds detectable WCAG failures on about 95% of them.
- A few error types account for most failures: low contrast, missing alt text, unlabelled form fields, empty links and buttons, and a missing page language.
- The European Accessibility Act has applied since June 2025. In the US, website accessibility lawsuits run into the thousands per year.

**Time it costs:** a scan, fix and re-check cycle takes roughly 30 to 60 minutes per site. For an agency looking after 10 sites with weekly content updates, that is 5 to 10 hours a week. The goal is to cut that to reviewing a list of proven fixes, a few minutes per site.

## What the tool does

```
a11yfix fix https://example.com/        # any live page
a11yfix fix ./my-static-site/           # a folder of HTML and CSS
a11yfix serve runs/<run-id>             # review, approve, export
```

1. **Scan.** Open the page in a real browser (Playwright, Chromium) and run axe-core with the WCAG 2.1 A and AA rules plus best practices.
2. **Group.** Combine violations that share one root cause into one fix. Examples: the same header icon on every page, or one CSS rule behind 12 low-contrast elements.
3. **Propose.** Each group goes to the right fixer:
   - **Code** where the answer is calculable. The page language comes from the text. Contrast colours come from the WCAG formula, choosing the passing colour closest to the original.
   - **LLM** where the answer needs judgement: names for icon buttons and links, form field labels, image alt text (including "decorative or not"), and page titles. Prompts include the element, nearby text, headings and page purpose. The LLM returns JSON, and code validates it: length limits, no generic labels such as "button" or "click here", and no file names as alt text.
4. **Verify in the live page.** Apply the fix to the rendered page: set the attribute, or edit the matched CSS rule through the Chrome DevTools Protocol. Then:
   - re-run axe, and the target violation must be gone;
   - check that no new violation appeared anywhere on the page;
   - check that the layout did not move (element bounding boxes compared before and after).

   If any check fails, the error goes back to the LLM for another attempt, up to 3. After that, the fix is reverted and marked **needs human**.
5. **Review.** A local web page lists every fix with the rule, a plain-English reason, the change, its verification result and before/after screenshots. A person approves or rejects each one.
6. **Export.**
   - For any URL: a fix report (Markdown and JSON) with the element, an HTML snippet to search for in the code, and the exact change. Contrast fixes also give the stylesheet URL and line, plus a ready `a11y-overrides.css`.
   - For a local folder of static HTML: also a `.patch` file for the source, with minimal diffs that change only the affected tag or CSS value.

## Requirements

- Works on **real websites**, including JavaScript-rendered ones. Verification happens in the browser, so it does not depend on having the source.
- Runs with **no paid keys**. LLM providers: `mock` (rule-based, no setup), `ollama` (local, default model `qwen2.5:3b`) and `gemini` (free-tier key). The provider is chosen with a flag.
- One failing fix never stops the run. Network, LLM and page errors are reported per fix.
- Bounded runs: a cap on fixes per run (critical and serious impact first) and on LLM attempts per fix.
- Honest output. Automated checks catch only part of WCAG; keyboard, focus and screen-reader flow need manual testing. The report says so, and lists the violations the tool did not attempt.

## Scope for version 1

**In scope:**
- These rules: `html-has-lang`, `document-title`, `color-contrast`, `image-alt`, `button-name`, `link-name`, `label`, `select-name`.
- One page per run, or every `.html` file in a folder.
- A bundled demo shop with seeded bugs, used for tests and the evaluation.
- Testing on real public sites.

**Cut, and why:**

| Cut | Why |
| --- | --- |
| Source patches for React, Vue or other frameworks | Mapping rendered DOM to component source is a project on its own. Version 1 gives a snippet and selector instead. |
| Crawling a whole site, and pages behind a login | Not needed to prove the core loop. |
| Opening pull requests automatically | Easy to add once the fixes are trusted. |
| Keyboard, focus order and screen-reader testing | Needs a different kind of check, and human judgement. |
| Content inside iframes and shadow DOM | Reported as needs human. |

## How we will know it works

1. **Unit tests** for the contrast maths, colour search, source patching, output validation and the retry loop (with a fake LLM that fails first).
2. **Demo site evaluation:** violations before and after, fixes verified, regressions (target 0), and label quality against hand-written expected keywords. Run with `mock` and with `ollama` to compare a rule-based baseline against the LLM.
3. **Real sites:** W3C's deliberately inaccessible "BAD" demo, plus several real public pages. Results are recorded in the write-up, failures included.
4. **A fresh clone,** following the README exactly, on a clean virtual environment.
