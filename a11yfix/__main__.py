import argparse
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(prog="a11yfix", description="Find, fix and verify accessibility problems.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fix", help="scan a URL or a folder of HTML, propose fixes and verify them")
    f.add_argument("target", help="https://... URL, an .html file, or a folder of static HTML")
    f.add_argument("--llm", default="ollama", choices=["mock", "ollama", "gemini"], help="default: ollama")
    f.add_argument("--model", help="model name (default: qwen2.5:3b for ollama, gemini-2.5-flash for gemini)")
    f.add_argument("--max-fixes", type=int, default=25, help="cap per page, worst impact first (default 25)")
    f.add_argument("--crawl", action="store_true",
                   help="also fix other public pages of the same site (sitemap.xml and links; obeys robots.txt)")
    f.add_argument("--max-pages", type=int, default=10, help="page cap with --crawl (default 10)")
    f.add_argument("--runs", default="runs", help="where to store runs (default ./runs)")
    s = sub.add_parser("serve", help="open the review page for a run")
    s.add_argument("run", help="run folder, e.g. runs/20261206-101500-example-com")
    s.add_argument("--port", type=int, default=8765)
    e = sub.add_parser("export", help="write the report, overrides CSS and patch for approved fixes")
    e.add_argument("run")
    e.add_argument("--all-verified", action="store_true", help="treat every verified fix as approved")
    args = ap.parse_args(argv)

    if args.cmd == "fix":
        from .agent import run
        from .llm import LLMError
        try:
            out = run(args.target, args.llm, args.model, args.max_fixes, Path(args.runs),
                      crawl=args.crawl, max_pages=args.max_pages)
        except LLMError as err:
            sys.exit(f"LLM provider error: {err}")
        print(f"\nRun saved to {out}\nReview it:  python -m a11yfix serve {out}")
    elif args.cmd == "serve":
        from .server import serve
        serve(Path(args.run), args.port)
    elif args.cmd == "export":
        from .export import export
        for p in export(Path(args.run), all_verified=args.all_verified):
            print(p)


if __name__ == "__main__":
    main()
