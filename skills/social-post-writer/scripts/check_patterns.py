#!/usr/bin/env python3
"""Check a project's patterns file, and export one entry without its sources for sharing."""

import argparse
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# An entry holds the fields of a template in references/<platform>.md, so sharing is a copy.
REQUIRED_FIELDS = ("Suits", "Shape", "Seen in", "Why it worked")
SOURCES = "Sources"
KNOWN_FIELDS = (*REQUIRED_FIELDS, "Vary it", SOURCES)

# One author repeating a form is a habit; the bar asks for the form to recur across authors.
MIN_POSTS = 3
MIN_AUTHORS = 2
BAR = f"{MIN_POSTS} posts by {MIN_AUTHORS} authors"

# A quoted word can name a device, such as a title that says 「存」. A longer quotation is the
# post's own wording, which a shared entry must not carry.
MAX_QUOTED = 10

SEEN_IN = re.compile(
    r"(\d+) posts? by (\d+) authors?, read (\d{4}-\d{2}-\d{2})(?: to (\d{4}-\d{2}-\d{2}))?\.?"
)
FIELD = re.compile(r"- ([^:：]+)[:：]\s*(.*)")
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)
QUOTED = re.compile(r"「([^」]*)」|『([^』]*)』|“([^”]*)”|\"([^\"]*)\"")


@dataclass
class Entry:
    platform: str
    name: str
    line: int
    fields: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    posts: int = 0
    authors: int = 0

    @property
    def meets_bar(self):
        return self.posts >= MIN_POSTS and self.authors >= MIN_AUTHORS


def parse(text):
    """Read `## platform` sections of `### name` entries; prose outside an entry is ignored."""
    entries, errors = [], []
    platform = entry = current_field = None
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("### "):
            current_field = None
            if platform is None:
                entry = None
                errors.append(f"line {number}: entry is not under a '## <platform>' heading")
                continue
            entry = Entry(platform, line[4:].strip(), number)
            entries.append(entry)
        elif line.startswith("#"):
            entry = current_field = None
            platform = line[3:].strip() if line.startswith("## ") else None
        elif entry is None or not line.strip():
            continue
        elif current_field == SOURCES and line.startswith(("  - ", "\t- ")):
            entry.sources.append(line.strip()[2:])
        elif match := FIELD.fullmatch(line.rstrip()):
            current_field, value = match.group(1).strip(), match.group(2)
            if current_field not in KNOWN_FIELDS:
                errors.append(f"line {number}: unknown field '{current_field}'")
            elif current_field in entry.fields:
                errors.append(f"line {number}: field '{current_field}' appears twice")
            else:
                entry.fields[current_field] = value
        else:
            errors.append(f"line {number}: expected '- Field: text' or an indented source")
    return entries, errors


def check_entry(entry):
    """Check that an entry can be copied into a template and that its count is recorded."""
    where = f"'{entry.name}' (line {entry.line})"
    errors = [f"{where}: missing field '{name}'"
              for name in (*REQUIRED_FIELDS, SOURCES) if name not in entry.fields]
    errors += [f"{where}: field '{name}' is empty"
               for name, value in entry.fields.items() if name != SOURCES and not value.strip()]
    match = SEEN_IN.fullmatch(entry.fields.get("Seen in", "").strip())
    if "Seen in" in entry.fields and not match:
        errors.append(f"{where}: 'Seen in' must read like '{BAR}, read 2026-11-02 to 2026-12-20'")
    if match:
        entry.posts, entry.authors = int(match.group(1)), int(match.group(2))
        if not 1 <= entry.authors <= entry.posts:
            errors.append(f"{where}: {entry.authors} authors cannot have written "
                          f"{entry.posts} posts")
        try:
            first = date.fromisoformat(match.group(3))
            last = date.fromisoformat(match.group(4) or match.group(3))
            if last < first:
                errors.append(f"{where}: 'Seen in' dates are out of order")
        except ValueError:
            errors.append(f"{where}: 'Seen in' holds a date that does not exist")
        if SOURCES in entry.fields and entry.posts != len(entry.sources):
            errors.append(f"{where}: 'Seen in' says {entry.posts} posts but lists "
                          f"{len(entry.sources)} sources")
    return errors


def shared_fields(entry):
    return {name: entry.fields[name] for name in KNOWN_FIELDS
            if name != SOURCES and name in entry.fields}


def check_shareable(entry):
    """Name what stops an entry from being shared: the bar, a link, or a post's wording."""
    errors = []
    if not entry.meets_bar:
        errors.append(f"'{entry.name}' is below the sharing bar of {BAR}")
    for name, value in {"name": entry.name, **shared_fields(entry)}.items():
        if LINK.search(value):
            errors.append(f"'{entry.name}': {name} holds a link; links belong under Sources")
        if any(len(next(filter(None, groups), "")) > MAX_QUOTED
               for groups in QUOTED.findall(value)):
            errors.append(f"'{entry.name}': {name} quotes more than {MAX_QUOTED} characters; "
                          "describe the form in your own words")
    return errors


def render_shared(entry):
    lines = [f"## {entry.platform}", "", f"### {entry.name}", ""]
    lines += [f"- {name}: {value}" for name, value in shared_fields(entry).items()]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patterns_file", type=Path, help="the project's patterns file")
    parser.add_argument("--export", metavar="NAME", help="entry to write without its sources")
    parser.add_argument("--out", type=Path, help="file to write the exported entry to")
    args = parser.parse_args()
    if bool(args.export) != bool(args.out):
        parser.error("--export and --out must be given together")
    try:
        entries, errors = parse(args.patterns_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as error:
        parser.error(str(error))

    names = [entry.name for entry in entries]
    errors += [f"'{name}' names more than one entry" for name in sorted(set(names))
               if names.count(name) > 1]
    for entry in entries:
        errors += check_entry(entry)

    report = {
        "sharing_bar": BAR,
        "entries": [{"platform": entry.platform, "name": entry.name, "posts": entry.posts,
                     "authors": entry.authors, "meets_bar": entry.meets_bar}
                    for entry in entries],
    }
    if args.export:
        if args.export not in names:
            parser.error(f"no entry named '{args.export}' in {args.patterns_file}")
        chosen = entries[names.index(args.export)]
        errors += check_shareable(chosen)
        if not errors:
            args.out.write_text(render_shared(chosen), encoding="utf-8")
            report["exported"] = str(args.out)
    report = {"ok": not errors, **report, "errors": errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
