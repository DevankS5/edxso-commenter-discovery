"""CLI: python -m discovery "K12 B2B Sales" [--mode recorded|live|supplied] [--url ...] [--out runs]"""

import argparse
import asyncio
from pathlib import Path

from .pipeline import run, to_csv
from .providers import slug


def main() -> None:
    ap = argparse.ArgumentParser(description="Find and rank school-ecosystem people commenting on LinkedIn posts.")
    ap.add_argument("phrase", nargs="?", default="K12 B2B Sales")
    ap.add_argument("--mode", choices=["recorded", "live", "supplied"], default="recorded")
    ap.add_argument("--url", action="append", help="post URL for --mode supplied (repeat up to 5x)")
    ap.add_argument("--out", default="runs")
    a = ap.parse_args()

    result = asyncio.run(run(a.phrase, a.mode, a.url))
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    base = out / slug(a.phrase)
    base.with_suffix(".json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    base.with_suffix(".csv").write_text(to_csv(result), encoding="utf-8")

    print(f"Provider: {result.provider}\n\nPosts ({len(result.posts)}):")
    for p in result.posts:
        print(f"  {p.date[:10] if p.date else '?'}  {p.author_name}  {p.url}")
    print(f"\nCommenters ({len(result.commenters)}), {result.stats}:")
    for c in result.commenters:
        print(f"  #{c.rank:<2} {c.relevance_score:5.1f}  {c.name}  {c.profile_url}\n        {c.analysis.explanation}")
    for w in result.method["warnings"]:
        print("WARNING:", w)
    print(f"\nWrote {base}.json and {base}.csv")


if __name__ == "__main__":
    main()
