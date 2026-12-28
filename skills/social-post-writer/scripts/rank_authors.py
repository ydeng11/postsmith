#!/usr/bin/env python3
"""Rank authors by how their typical post does for the size of their following."""

import argparse
import json
import statistics
from pathlib import Path


def read_authors(path):
    try:
        authors = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: not JSON ({error})") from error
    if not isinstance(authors, list) or not authors:
        raise ValueError(f"{path}: expected a non-empty JSON array of authors")
    names = set()
    for index, entry in enumerate(authors, start=1):
        if not isinstance(entry, dict) or not isinstance(entry.get("author"), str) \
                or not entry["author"].strip():
            raise ValueError(f"{path}: author {index} needs a name under \"author\"")
        if entry["author"] in names:
            raise ValueError(f"{path}: two authors are named {entry['author']!r}")
        names.add(entry["author"])
        counts = [entry.get("followers"), *(entry.get("likes") if isinstance(
            entry.get("likes"), list) and entry["likes"] else [None])]
        if any(isinstance(count, bool) or not isinstance(count, int) or count < 0
               for count in counts):
            raise ValueError(f"{path}: author {index} needs whole numbers for \"followers\" "
                             "and a non-empty \"likes\" list, one count per post")
    return authors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("authors", type=Path,
                        help="JSON array of {author, followers, likes: [one count per post]}")
    parser.add_argument("--min-followers", type=int, default=200,
                        help="below this a rate is mostly noise (default 200)")
    parser.add_argument("--min-posts", type=int, default=10,
                        help="posts needed before a median is trusted (default 10)")
    parser.add_argument("--min-rate", type=float, default=0.025,
                        help="median likes per follower to count as consistent (default 0.025)")
    args = parser.parse_args()
    try:
        authors = read_authors(args.authors)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))

    ranked = []
    for entry in authors:
        followers, likes = entry["followers"], entry["likes"]
        median = statistics.median(likes)
        rate = median / followers if followers else 0.0
        why_not = [reason for failed, reason in (
            (followers < args.min_followers, f"fewer than {args.min_followers} followers"),
            (len(likes) < args.min_posts, f"fewer than {args.min_posts} posts"),
            (rate < args.min_rate, f"median likes per follower below {args.min_rate}"),
        ) if failed]
        ranked.append({
            "author": entry["author"], "followers": followers, "posts": len(likes),
            "median_likes": median, "median_likes_per_follower": round(rate, 4),
            "consistent": not why_not, "why_not": why_not,
        })
    ranked.sort(key=lambda entry: (not entry["consistent"], -entry["median_likes_per_follower"]))
    print(json.dumps({
        "thresholds": {"min_followers": args.min_followers, "min_posts": args.min_posts,
                       "min_rate": args.min_rate},
        "authors": ranked,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
