import argparse
import logging
import sys
from pathlib import Path

from .pipeline import ROOT, run


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a notation PDF for a DCS service.")
    ap.add_argument("url")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    ap.add_argument("--sources", type=Path, default=ROOT / "hymn-sources")
    ap.add_argument("--prefs", type=Path, default=ROOT / "preferences.txt", help="preference rules file")
    ap.add_argument("-v", "--verbose", action="store_true", help="show DEBUG lines on the console")
    args = ap.parse_args()
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if args.verbose else logging.INFO)
    s = run(args.url, args.out, args.sources, extra_handler=console, prefs_path=args.prefs)
    print(f"\nstatus: {s.status}")
    for k in ("pdf_path", "log_path", "report_path", "error"):
        if getattr(s, k):
            print(f"{k}: {getattr(s, k)}")
    return {"completed": 0, "completed_with_warnings": 2}.get(s.status, 1)


sys.exit(main())
