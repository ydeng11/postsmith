#!/usr/bin/env python3
"""Check explicit length targets and ordered text preservation, without editing files."""

import argparse
import json
import re
import unicodedata
from pathlib import Path

DEFAULT_CONVENTION = (
    "Unicode code points excluding whitespace; punctuation, emoji variation selectors and "
    "zero-width joiners count separately; not a platform-specific or grapheme counter"
)

# X weights, from https://github.com/twitter/twitter-text/blob/master/config/v3.json:
# code points in these ranges weigh 1, every other code point weighs 2, a link weighs 23.
X_LIGHT_RANGES = ((0x0000, 0x10FF), (0x2000, 0x200D), (0x2010, 0x201F), (0x2032, 0x2037))
X_URL_WEIGHT = 23
X_EMOJI_WEIGHT = 2

# X counts one emoji as 2 however many code points build it. X matches its own emoji list;
# this follows the Unicode sequence shapes instead: flags, keycaps, and symbols joined by
# zero-width joiners, each with an optional variation selector or skin tone.
_EMOJI_BASE = (
    "[\u203c\u2049\u2122\u2139\u2194-\u21aa\u231a-\u23ff\u24c2\u25aa-\u27bf"
    "\u2934\u2935\u2b05-\u2b55\u3030\u303d\u3297\u3299\U0001f000-\U0001faff]"
)
_EMOJI_ELEMENT = _EMOJI_BASE + "(?:\ufe0f|[\U0001f3fb-\U0001f3ff])?"
_X_TOKEN = re.compile(
    r"(?P<url>[Hh][Tt][Tt][Pp][Ss]?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*[A-Za-z0-9_/#=&+\-])"
    "|(?P<emoji>[\U0001f1e6-\U0001f1ff]{2}"
    "|[0-9#*]\ufe0f?\u20e3"
    "|[\u00a9\u00ae]\ufe0f"
    "|\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f"
    f"|{_EMOJI_ELEMENT}(?:\u200d{_EMOJI_ELEMENT})*)"
    "|(?P<character>.)",
    re.DOTALL,
)

# Author placeholders ({emoji:捂脸}), copy-file questions ({{问：…}}) and TODOs never ship.
UNRESOLVED_MARKER = re.compile(r"\{\{|\}\}|emoji\s*[:：]|TODO|待补", re.IGNORECASE)

# Wording a Xiaohongshu note is reported for, with the rule each group comes from. The
# community rules were read on 2026-12-28 and name no word list, so the contact and trade
# patterns cover the examples those rules give. The Advertising Law binds a note that
# promotes something; its Article 9 names the three absolute terms, and the medical terms
# are this script's examples of the 医疗用语 that Article 17 bars. A hit is a reason to
# look, never a verdict, so it is a warning and changes no exit code.
XIAOHONGSHU_WORDING = (
    ("contact", "社区规范 3.2 导流行为: contact details, links and QR codes",
     re.compile(r"微信\s*[:：号]|(?<![参增])加\s*我?\s*(?:微信|vx|wx|v(?![A-Za-z]))"
                r"|[+＋]\s*v(?![A-Za-z])|v信|(?<![A-Za-z])(?:vx|wx)(?![A-Za-z])|二维码"
                r"|(?<!\d)(?:\+?86[ -]?)?1[3-9]\d(?:[ -]?\d{4}){2}(?!\d)"
                r"|[A-Za-z0-9.+_-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+|https?://|www\.",
                re.IGNORECASE)),
    ("trade", "社区规范 3.1 交易行为: reselling and high-risk selling",
     re.compile(r"代购|转卖|拼单|医美|(?<![调完])整形|医疗器械")),
    ("absolute", "广告法 第九条(三): absolute terms in a note that promotes something",
     re.compile(r"国家级|最高级|最佳")),
    ("medical", "广告法 第十七条: medical terms for a product that is not a medicine",
     re.compile(r"治疗|根治|疗效")),
)


def count_characters(text):
    """Count Unicode code points except whitespace, including punctuation and emoji."""
    return sum(not character.isspace() for character in text)


def count_x_weighted(text):
    """Count a post the way X does against its 280 limit.

    Follows twitter-text: the text is NFC-normalised, each http(s) link weighs 23, each
    emoji weighs 2, and every other code point weighs 1 or 2 by range, so Chinese, Japanese
    and Korean characters and full-width punctuation weigh 2. Spaces and line breaks count.
    X also turns a bare domain such as example.com, and a domain in a non-Latin script,
    into a 23-character link; neither is detected here.
    """
    def weight(match):
        if match.lastgroup == "url":
            return X_URL_WEIGHT
        if match.lastgroup == "emoji":
            return X_EMOJI_WEIGHT
        code_point = ord(match.group())
        return 1 if any(start <= code_point <= end for start, end in X_LIGHT_RANGES) else 2

    return sum(weight(match) for match in _X_TOKEN.finditer(unicodedata.normalize("NFC", text)))


def count_xiaohongshu_title(text):
    """Count a title the way the Xiaohongshu web publisher does against its limit of 20.

    Read from the publisher's code on 2026-12-13: an ASCII character counts half, except
    "^", and every other UTF-16 code unit counts 1, so most emoji count 2 and a flag 4.
    Spaces count, and the total is rounded up. The phone app's count is unconfirmed.
    """
    halves = sum(
        4 if ord(character) > 0xFFFF else 2 if ord(character) > 127 or character == "^" else 1
        for character in text
    )
    return -(-halves // 2)


def count_xiaohongshu_body(text):
    """Count a body, topics included, the way the Xiaohongshu web editor does against 1,000.

    Inferred from three counts read in the live editor on 2026-12-16 and 2026-12-27, which
    it reproduces exactly; not read from the publisher's code. Every UTF-16 code unit
    counts 1, so most emoji count 2. Spaces count and line breaks do not. The topic picker
    leaves a space after each linked topic, so a body that ends in a topic counts one more.
    """
    text = text.rstrip()
    units = sum(2 if ord(character) > 0xFFFF else 1
                for character in text if character not in "\r\n")
    return units + bool(re.search(r"(?:^|\s)#\S+$", text))


# The counter for each field a platform counts in its own way, and how to describe it.
PLATFORM_COUNTERS = {
    "x": {
        "body": (count_x_weighted, "X weighted characters: a link is 23, an emoji is 2, CJK "
                 "and full-width punctuation are 2, other characters, spaces and line "
                 "breaks are 1; a link without http(s):// or with a non-Latin domain is "
                 "counted character by character, though X counts it as 23"),
    },
    "xiaohongshu": {
        "title": (count_xiaohongshu_title, "Xiaohongshu web publisher title count: an ASCII "
                  "character is half, any other UTF-16 code unit is 1, rounded up; the "
                  "phone app's count is unconfirmed"),
        "body": (count_xiaohongshu_body, "Xiaohongshu web editor body count, inferred from "
                 "three live counts: every UTF-16 code unit is 1, spaces count, line breaks "
                 "do not, and a body ending in a topic counts one more"),
    },
}


def compare_segments(source, rendered):
    """Compare logical segments, collapsing whitespace runs but preserving word spaces."""
    errors = []
    if len(source) != len(rendered):
        errors.append(f"segment count differs: source={len(source)}, rendered={len(rendered)}")
    for index, (expected, actual) in enumerate(zip(source, rendered), start=1):
        if " ".join(expected.split()) != " ".join(actual.split()):
            errors.append(f"segment {index} differs")
    return errors


def find_markers(label, texts):
    """Name the texts that still hold a placeholder, without echoing their content."""
    return [f"{label} {index} has an unresolved placeholder or question marker"
            for index, text in enumerate(texts, start=1) if UNRESOLVED_MARKER.search(text)]


def find_wording(field, text):
    """List each distinct term in the text that a Xiaohongshu rule names, with its rule."""
    return [{"field": field, "category": category, "term": term, "rule": rule}
            for category, rule, pattern in XIAOHONGSHU_WORDING
            for term in dict.fromkeys(match.group() for match in pattern.finditer(text))]


def read_segments(path):
    segments = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(segments, list) or not segments:
        raise ValueError(f"{path}: expected a non-empty JSON array of text segments")
    if any(not isinstance(text, str) or not text.strip() for text in segments):
        raise ValueError(f"{path}: segments must be non-empty strings")
    return segments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title-file", type=Path, help="UTF-8 plain title, without labels")
    parser.add_argument("--body-file", type=Path, help="UTF-8 public body, without editor notes")
    parser.add_argument("--max-title", type=int, help="title limit, in the units being counted")
    parser.add_argument("--max-body", type=int, help="body limit, in the units being counted")
    parser.add_argument(
        "--platform", choices=sorted(PLATFORM_COUNTERS),
        help="count as this platform does: x weighs the body as X does (limit 280); "
             "xiaohongshu counts the title (limit 20) and the body with its topics "
             "(limit 1000) as the web publisher does, and reports wording its rules name "
             "as warnings. "
             "No limit is applied unless --max-title or --max-body is given.",
    )
    parser.add_argument("--source-segments", type=Path, help="frozen public text segments as JSON")
    parser.add_argument("--rendered-segments", type=Path, help="matching ordered DOM text as JSON")
    args = parser.parse_args()

    if not (args.title_file or args.body_file or args.source_segments or args.rendered_segments):
        parser.error("provide title/body files or both segment files")
    if bool(args.source_segments) != bool(args.rendered_segments):
        parser.error("--source-segments and --rendered-segments must be provided together")
    if args.platform == "x" and args.title_file:
        parser.error("an X post has no title; pass the post as --body-file")
    platform_counters = PLATFORM_COUNTERS.get(args.platform, {})
    for label in ("title", "body"):
        limit = getattr(args, f"max_{label}")
        if limit is not None:
            if limit < 0:
                parser.error(f"--max-{label} must be non-negative")
            if getattr(args, f"{label}_file") is None:
                parser.error(f"--max-{label} requires --{label}-file")

    report = {
        "ok": True,
        "counting_convention": DEFAULT_CONVENTION,
        "counts": {},
        "errors": [],
        "warnings": [],
    }
    conventions = {}
    try:
        for label in ("title", "body"):
            path = getattr(args, f"{label}_file")
            if path is None:
                continue
            text = path.read_text(encoding="utf-8")
            if not text.strip():
                raise ValueError(f"{path}: {label} must not be empty")
            if label in platform_counters:
                counter, conventions[label] = platform_counters[label]
                # The line break that ends a text file is not part of the post.
                count = counter(text.rstrip("\r\n"))
            else:
                conventions[label] = DEFAULT_CONVENTION
                count = count_characters(text)
            report["counts"][label] = count
            report["errors"].extend(find_markers(label, [text]))
            if args.platform == "xiaohongshu":
                report["warnings"].extend(find_wording(label, text))
            limit = getattr(args, f"max_{label}")
            if limit is not None and count > limit:
                report["errors"].append(f"{label} length {count} exceeds limit {limit}")
        if args.source_segments:
            source = read_segments(args.source_segments)
            rendered = read_segments(args.rendered_segments)
            errors = compare_segments(source, rendered)
            report["coverage"] = {
                "matches": not errors,
                "source_segments": len(source),
                "rendered_segments": len(rendered),
                "normalization": "strip edges and collapse whitespace runs to one space per segment",
            }
            report["errors"].extend(errors)
            report["errors"].extend(find_markers("rendered segment", rendered))
            if args.platform == "xiaohongshu":
                for index, text in enumerate(rendered, start=1):
                    report["warnings"].extend(find_wording(f"rendered segment {index}", text))
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))

    if args.platform and conventions:
        report["counting_convention"] = "; ".join(
            f"{label}: {convention}" for label, convention in conventions.items()
        )
    report["ok"] = not report["errors"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
