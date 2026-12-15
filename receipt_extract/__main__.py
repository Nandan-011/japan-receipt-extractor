"""Extract one receipt from a text file (or stdin) and print JSON.

  python -m receipt_extract receipt.txt --extractor claude
"""
import argparse
import sys

from .schema import consistency_issues


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?", help="OCR text file; reads stdin if omitted")
    ap.add_argument("--extractor", default="rules", choices=["rules", "claude"])
    a = ap.parse_args()
    text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.read()
    if a.extractor == "rules":
        from .extractors.rules import extract
    else:
        from .extractors.llm import ClaudeExtractor
        extract = ClaudeExtractor().extract
    r = extract(text)
    print(r.model_dump_json(indent=2))
    for issue in consistency_issues(r):
        print(f"NEEDS REVIEW: {issue}", file=sys.stderr)


if __name__ == "__main__":
    main()
