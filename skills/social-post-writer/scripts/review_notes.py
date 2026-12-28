#!/usr/bin/env python3
"""Work out each published note's rates and compare them with the author's own median."""

import argparse
import json
import statistics
from pathlib import Path

# Each rate is one step of the funnel: reads per impression, then actions per read.
ACTIONS = {"like": "likes", "save": "saves", "comment": "comments",
           "share": "shares", "follow": "follows"}


def read_notes(path):
    notes = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(notes, list) or not notes:
        raise ValueError(f"{path}: expected a non-empty JSON array of notes")
    names = set()
    for index, entry in enumerate(notes, start=1):
        if not isinstance(entry, dict) or not isinstance(entry.get("note"), str) \
                or not entry["note"].strip():
            raise ValueError(f"{path}: note {index} needs a name under \"note\"")
        if entry["note"] in names:
            raise ValueError(f"{path}: two notes are named {entry['note']!r}")
        names.add(entry["note"])
        for key in ("impressions", "reads", *ACTIONS.values()):
            required = key in ("impressions", "reads")
            if key not in entry and not required:
                continue
            count = entry.get(key)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError(f"{path}: note {index} needs a whole number for {key!r}")
    return notes


def rates(entry):
    """Rates for the counts this note has; a rate with a zero denominator is left out."""
    found = {}
    if entry["impressions"]:
        found["open"] = entry["reads"] / entry["impressions"]
    if entry["reads"]:
        for rate, key in ACTIONS.items():
            if key in entry:
                found[rate] = entry[key] / entry["reads"]
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="JSON array of notes with their counts")
    parser.add_argument("--min-impressions", type=int, default=1000,
                        help="a note below this is too small to read (default 1000)")
    parser.add_argument("--min-reads", type=int, default=100,
                        help="a note below this is too small to read (default 100)")
    parser.add_argument("--min-notes", type=int, default=5,
                        help="readable notes needed before a median is given (default 5)")
    args = parser.parse_args()
    if args.min_impressions < 0 or args.min_reads < 0 or args.min_notes < 1:
        parser.error("--min-impressions and --min-reads must be non-negative, --min-notes at least 1")
    try:
        notes = read_notes(args.results)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))

    entries = [{"note": entry["note"],
                "readable": (entry["impressions"] >= args.min_impressions
                             and entry["reads"] >= args.min_reads),
                "rates": rates(entry)} for entry in notes]
    readable = [entry for entry in entries if entry["readable"]]
    notices = []
    medians = None
    if len(readable) < args.min_notes:
        notices.append(f"{len(readable)} readable notes, {args.min_notes} needed: "
                       "no median, and no pattern can be read from these notes")
    else:
        medians = {}
        for rate in ("open", *ACTIONS):
            values = [entry["rates"][rate] for entry in readable if rate in entry["rates"]]
            if len(values) >= args.min_notes:
                medians[rate] = statistics.median(values)
            elif values:
                notices.append(f"{rate}: {len(values)} readable notes have it, "
                               f"{args.min_notes} needed, so it has no median")
        for entry in readable:
            entry["against_median"] = {rate: round(entry["rates"][rate] / median, 2)
                                       for rate, median in medians.items()
                                       if median and rate in entry["rates"]}
    if len(readable) < len(entries):
        notices.append(f"{len(entries) - len(readable)} notes have under {args.min_impressions} "
                       f"impressions or {args.min_reads} reads: their rates are noise")

    for entry in entries:
        entry["rates"] = {rate: round(value, 4) for rate, value in entry["rates"].items()}
    print(json.dumps({
        "limits": {"min_impressions": args.min_impressions, "min_reads": args.min_reads,
                   "min_notes": args.min_notes},
        "readable_notes": len(readable),
        "medians": medians and {rate: round(value, 4) for rate, value in medians.items()},
        "notes": entries,
        "notices": notices,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
