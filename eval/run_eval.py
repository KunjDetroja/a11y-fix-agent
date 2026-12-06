"""Run the agent on demo-site/ with each provider and score it against eval/expected.json.

    python eval/run_eval.py mock ollama ollama:qwen2.5:3b
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from a11yfix.agent import IN_SCOPE, run  # noqa: E402

EXPECTED = json.loads((ROOT / "eval" / "expected.json").read_text())["cases"]


def score(run_dir: Path) -> dict:
    record = json.loads((run_dir / "run.json").read_text())
    pages = {Path(p["file"]).name: p for p in record["pages"]}
    rows, correct = [], 0
    for case in EXPECTED:
        page = pages[case["page"]]
        fix = next((f for f in page["fixes"] if f["rule"] == case["rule"]
                    and (case["html"] == "<html" or any(case["html"] in n["html"] for n in f["nodes"]))), None)
        if fix is None:  # e.g. a link fixed by the alt text of the image inside it
            got, ok = "not attempted", False
        elif fix["status"] != "verified":
            got, ok = f"{fix['status']}: {fix['attempts'][-1]['result'][:60]}", False
        elif "decorative" in case:
            got, ok = 'alt=""' if fix["change"].get("decorative") else fix["change"]["value"], bool(fix["change"].get("decorative")) == case["decorative"]
        elif fix["change"].get("decorative"):
            got, ok = 'alt=""', bool(case.get("decorative_ok"))
        else:
            got = fix["change"]["value"]
            ok = any(k in got.lower() for k in case["keywords"])
        correct += ok
        rows.append((case["page"], case["rule"], case["html"], got, ok))
    in_scope = lambda c: sum(v for k, v in c.items() if k in IN_SCOPE)
    fixes = [f for p in record["pages"] for f in p["fixes"]]
    return {
        "provider": record["provider"], "seconds": record["seconds"],
        "before": sum(in_scope(p["before"]) for p in record["pages"]),
        "after": sum(in_scope(p["after"]) for p in record["pages"]),
        "new_rules": sorted({r for p in record["pages"] for r in p["after"] if r not in p["before"]}),
        "verified": sum(f["status"] == "verified" for f in fixes), "groups": len(fixes),
        "correct": correct, "cases": len(EXPECTED), "rows": rows,
    }


def main(providers):
    results = []
    for provider in providers:
        name, _, model = provider.partition(":")  # e.g. ollama:qwen2.5:3b
        out = run(str(ROOT / "demo-site"), name, model or None, 25, ROOT / "runs", log=lambda *a: None)
        results.append(score(out))
        r = results[-1]
        print(f"{r['provider']:<22} verified {r['verified']}/{r['groups']}  correct {r['correct']}/{r['cases']}  "
              f"in-scope violations {r['before']} -> {r['after']}  {r['seconds']}s")
    lines = [f"# Evaluation on demo-site ({time.strftime('%Y-%m-%d')})", "",
             "| Provider | Fix groups verified | Answers correct | In-scope violations before -> after | New rule types after | Time |",
             "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {r['provider']} | {r['verified']}/{r['groups']} | {r['correct']}/{r['cases']} | {r['before']} -> {r['after']} | "
              f"{', '.join(r['new_rules']) or 'none'} | {r['seconds']}s |" for r in results]
    for r in results:
        lines += ["", f"## {r['provider']}", "", "| Page | Rule | Element | Result | Correct |", "| --- | --- | --- | --- | --- |"]
        lines += [f"| {p} | {rule} | `{h}` | {got.replace('|', '/')} | {'yes' if ok else 'no'} |" for p, rule, h, got, ok in r["rows"]]
    (ROOT / "eval" / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote eval/results.md")


if __name__ == "__main__":
    main(sys.argv[1:] or ["mock", "ollama"])
