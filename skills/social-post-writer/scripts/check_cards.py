#!/usr/bin/env python3
"""Check rendered cards' text and photo boxes for overflow, overlap, contrast and blank space."""

import argparse
import json
import math
import re
from pathlib import Path

_HEX = re.compile(r"#([0-9a-f]{6})", re.IGNORECASE)
_RGB = re.compile(r"rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:[\s,/]+([\d.]+))?\s*\)")


def parse_color(value):
    """Read #rrggbb or a computed-style rgb()/rgba() as (red, green, blue, alpha)."""
    if isinstance(value, str):
        if match := _HEX.fullmatch(value.strip()):
            return (*(int(match.group(1)[index:index + 2], 16) for index in (0, 2, 4)), 1.0)
        if match := _RGB.fullmatch(value.strip()):
            red, green, blue = (float(match.group(index)) for index in (1, 2, 3))
            alpha = float(match.group(4) or 1)
            if max(red, green, blue) <= 255 and alpha <= 1:
                return (red, green, blue, alpha)
    raise ValueError(f"unreadable colour {value!r}: use #rrggbb, rgb() or rgba()")


def contrast(color, background):
    """WCAG 2 contrast ratio of text on an opaque background, after applying the text's alpha."""
    *text, alpha = color
    *base, _ = background

    def luminance(channels):
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                  for value in (channel / 255 for channel in channels)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    shown = [alpha * channel + (1 - alpha) * behind for channel, behind in zip(text, base)]
    lighter, darker = sorted((luminance(shown), luminance(base)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def overlaps(a, b):
    """True when two boxes share more than half a pixel each way; layout is sub-pixel."""
    return (min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]) > 0.5
            and min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]) > 0.5)


def largest_blank(card):
    """Share of the card taken by the largest rectangle that no box touches."""
    xs = sorted({0, card["width"], *(edge for box in card["boxes"]
                                     for edge in (box["x"], box["x"] + box["w"])
                                     if 0 < edge < card["width"])})
    ys = sorted({0, card["height"], *(edge for box in card["boxes"]
                                      for edge in (box["y"], box["y"] + box["h"])
                                      if 0 < edge < card["height"])})
    free = [[not any(box["x"] < xs[column + 1] and xs[column] < box["x"] + box["w"]
                     and box["y"] < ys[row + 1] and ys[row] < box["y"] + box["h"]
                     for box in card["boxes"])
             for column in range(len(xs) - 1)] for row in range(len(ys) - 1)]
    best = 0
    for top in range(len(free)):
        open_columns = [True] * (len(xs) - 1)
        for bottom in range(top, len(free)):
            open_columns = [was and now for was, now in zip(open_columns, free[bottom])]
            start = None
            for column, is_open in enumerate([*open_columns, False]):
                if is_open and start is None:
                    start = column
                elif not is_open and start is not None:
                    best = max(best, (xs[column] - xs[start]) * (ys[bottom + 1] - ys[top]))
                    start = None
    return best / (card["width"] * card["height"])


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def read_cards(path):
    cards = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cards, list) or not cards:
        raise ValueError(f"{path}: expected a non-empty JSON array of cards")
    for card in cards:
        if not isinstance(card, dict) or not isinstance(card.get("name"), str):
            raise ValueError(f"{path}: every card needs a name")
        boxes = card.get("boxes")
        if not isinstance(boxes, list) or not boxes:
            raise ValueError(f"{path}: card {card['name']} has no boxes")
        if not all(is_number(card.get(key)) and card[key] > 0 for key in ("width", "height")):
            raise ValueError(f"{path}: card {card['name']} needs a width and a height")
        for box in boxes:
            if not isinstance(box, dict) or box.get("kind") not in ("text", "photo"):
                raise ValueError(f"{path}: card {card['name']} has a box that is not text or photo")
            if not all(is_number(box.get(key)) for key in "xywh") or box["w"] <= 0 or box["h"] <= 0:
                raise ValueError(f"{path}: card {card['name']} has a box without a position and "
                                 "a size above zero")
            if box["kind"] == "text":
                box["color"] = parse_color(box.get("color"))
                if box.get("background") is not None:
                    box["background"] = parse_color(box["background"])
    return cards


def check_card(card, min_contrast, max_blank):
    errors, warnings, unchecked = [], [], 0
    texts = [box for box in card["boxes"] if box["kind"] == "text"]
    photos = [box for box in card["boxes"] if box["kind"] == "photo"]
    for number, box in enumerate(texts, start=1):
        if min(box["x"], box["y"], card["width"] - box["x"] - box["w"],
               card["height"] - box["y"] - box["h"]) < -0.5:
            errors.append(f"text {number} runs outside the card")
        for other in range(number + 1, len(texts) + 1):
            if overlaps(box, texts[other - 1]):
                errors.append(f"text {number} overlaps text {other}")
        if not box.get("over_photo"):
            errors.extend(f"text {number} overlaps photo {index}"
                          for index, photo in enumerate(photos, start=1) if overlaps(box, photo))
        if box.get("background") is None or box.get("over_photo"):
            unchecked += 1
        elif (ratio := contrast(box["color"], box["background"])) < min_contrast:
            errors.append(f"text {number} has contrast {ratio:.2f}, below {min_contrast:g}")
    blank = largest_blank(card)
    if blank > max_blank:
        warnings.append(f"a blank block covers {blank:.0%} of the card")
    return {"name": card["name"], "largest_blank": round(blank, 3),
            "contrast_unchecked": unchecked}, errors, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boxes", type=Path, help="JSON array of cards, as card_boxes.js returns it")
    parser.add_argument("--min-contrast", type=float, default=4.5,
                        help="lowest text contrast ratio allowed (default 4.5, WCAG AA body text)")
    parser.add_argument("--max-blank", type=float, default=0.15,
                        help="largest blank block allowed before a warning, as a share of the card")
    args = parser.parse_args()
    try:
        cards = read_cards(args.boxes)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))

    report = {"ok": True, "cards": [], "errors": [], "warnings": []}
    for card in cards:
        summary, errors, warnings = check_card(card, args.min_contrast, args.max_blank)
        report["cards"].append(summary)
        report["errors"].extend(f"{card['name']}: {error}" for error in errors)
        report["warnings"].extend(f"{card['name']}: {warning}" for warning in warnings)
    report["ok"] = not report["errors"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
