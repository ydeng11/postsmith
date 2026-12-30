#!/usr/bin/env python3
"""Turn phone photos into upload JPEGs without location or camera data, plus copies to view.

For each photo it reports when and where it was taken, writes a small copy with a labelled
grid for choosing a crop, and writes an upload JPEG turned the right way up, cropped to the
recipe's aspect ratio, with EXIF, GPS, XMP and comments removed. Originals are never changed.
Needs Pillow, and pillow-heif for HEIC.
"""

import argparse
import json
import re
import sys
from pathlib import Path

JPEG_QUALITY = 90
GRID = 10  # columns A to J, rows 1 to 10
COLUMNS = "ABCDEFGHIJ"
RECIPE_KEYS = {"source", "aspect", "focus", "width"}
CELL = re.compile(r"([A-J])(10|[1-9])")


def parse_aspect(value):
    match = re.fullmatch(r"(\d+):(\d+)", str(value))
    if not match or 0 in (int(match.group(1)), int(match.group(2))):
        raise ValueError(f"aspect {value!r} is not like 3:4")
    return int(match.group(1)), int(match.group(2))


def parse_focus(value):
    """Read a grid cell such as E4, or a range such as D3:F5, as (first column, first row, last column, last row)."""
    cells = str(value).upper().split(":")
    matches = [CELL.fullmatch(cell) for cell in cells]
    if len(cells) > 2 or not all(matches):
        raise ValueError(f"focus {value!r} is not a grid cell like E4 or a range like D3:F5")
    columns = [COLUMNS.index(match.group(1)) for match in matches]
    rows = [int(match.group(2)) - 1 for match in matches]
    return min(columns), min(rows), max(columns), max(rows)


def read_recipe(path):
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path}: the recipe must be a non-empty JSON array, one object per photo")
    photos = []
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or not isinstance(entry.get("source"), str):
            raise ValueError(f"{path}: photo {number} needs a \"source\" path")
        if unknown := set(entry) - RECIPE_KEYS:
            raise ValueError(f"{path}: photo {number} has unknown keys {sorted(unknown)}; "
                             f"use {sorted(RECIPE_KEYS)}")
        if "focus" in entry and "aspect" not in entry:
            raise ValueError(f"{path}: photo {number} has a focus but no aspect to crop to")
        width = entry.get("width")
        if width is not None and (not isinstance(width, int) or width <= 0):
            raise ValueError(f"{path}: photo {number} width must be a whole number of pixels")
        photos.append({
            "given": entry["source"],
            "path": path.parent / entry["source"],
            "aspect": parse_aspect(entry["aspect"]) if "aspect" in entry else None,
            "focus": parse_focus(entry["focus"]) if "focus" in entry else None,
            "width": width,
        })
    return photos


def rational(value):
    return float(value[0]) / float(value[1]) if isinstance(value, tuple) else float(value)


def metadata(image):
    """What the photo says about itself, and which of it would leave with an unedited upload."""
    exif = image.getexif()
    details = exif.get_ifd(0x8769)  # Exif IFD
    gps_ifd = exif.get_ifd(0x8825)
    taken = details.get(0x9003) or exif.get(0x0132)  # DateTimeOriginal, else DateTime
    if isinstance(taken, str) and re.fullmatch(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d", taken.strip()):
        taken = taken.strip().replace(":", "-", 2).replace(" ", "T") + (details.get(0x9011) or "")
    gps = None
    if gps_ifd.get(2) and gps_ifd.get(4):
        latitude = sum(rational(part) / 60 ** index for index, part in enumerate(gps_ifd[2]))
        longitude = sum(rational(part) / 60 ** index for index, part in enumerate(gps_ifd[4]))
        gps = {"latitude": round(latitude * (-1 if gps_ifd.get(1) == "S" else 1), 6),
               "longitude": round(longitude * (-1 if gps_ifd.get(3) == "W" else 1), 6)}
    camera = " ".join(str(exif[tag]).strip() for tag in (0x010F, 0x0110) if exif.get(tag)) or None
    found = {"exif": bool(exif), "gps": bool(gps_ifd), "xmp": bool(image.info.get("xmp")),
             "comment": bool(image.info.get("comment"))}
    return {
        "taken": taken or None,
        "gps": gps,
        "camera": camera,
        "orientation": exif.get(0x0112, 1),
        "removed_from_upload": [name for name, present in found.items() if present],
    }


def crop_box(size, aspect, focus):
    """The largest box of `aspect` inside `size`, centred on the focus cells as far as the edges allow."""
    width, height = size
    across, down = aspect
    if width * down > height * across:
        box_width, box_height = round(height * across / down), height
    else:
        box_width, box_height = width, round(width * down / across)
    first_column, first_row, last_column, last_row = focus or (0, 0, GRID - 1, GRID - 1)
    focus_box = (first_column * width / GRID, first_row * height / GRID,
                 (last_column + 1) * width / GRID, (last_row + 1) * height / GRID)
    centre_x, centre_y = (focus_box[0] + focus_box[2]) / 2, (focus_box[1] + focus_box[3]) / 2
    left = min(max(round(centre_x - box_width / 2), 0), width - box_width)
    top = min(max(round(centre_y - box_height / 2), 0), height - box_height)
    box = (left, top, left + box_width, top + box_height)
    if focus and (focus_box[0] < box[0] - 1 or focus_box[1] < box[1] - 1
                  or focus_box[2] > box[2] + 1 or focus_box[3] > box[3] + 1):
        raise ValueError(f"the focus cells do not fit in a {across}:{down} crop of this photo; "
                         "choose fewer cells or another aspect")
    return box


def save_jpeg(image, target, icc_profile):
    clean = image.convert("RGB")
    clean.info = {}  # Pillow would otherwise copy comments and XMP into the JPEG
    options = {"icc_profile": icc_profile} if icc_profile else {}
    clean.save(target, "JPEG", quality=JPEG_QUALITY, **options)
    return {"path": target.as_posix(), "width": clean.width, "height": clean.height,
            "bytes": target.stat().st_size}


def shrink(image, long_edge):
    from PIL import Image
    copy = image.copy()
    copy.thumbnail((long_edge, long_edge), Image.Resampling.LANCZOS)
    return copy


def draw_grid(image):
    """Label a GRID x GRID grid of cells A1 to J10 so a crop can be named by cell."""
    from PIL import ImageDraw, ImageFont
    image = image.convert("RGB")
    draw = ImageDraw.Draw(image)
    width, height = image.size
    line = max(1, round(min(width, height) / 400))
    font = ImageFont.load_default(size=max(10, round(min(width / GRID, height / GRID) / 4)))
    for index in range(1, GRID):
        for start, end in (((index * width / GRID, 0), (index * width / GRID, height)),
                           ((0, index * height / GRID), (width, index * height / GRID))):
            draw.line([start, end], fill="black", width=line + 2)
            draw.line([start, end], fill="white", width=line)
    for row in range(GRID):
        for column in range(GRID):
            draw.text((column * width / GRID + 3 * line, row * height / GRID + 2 * line),
                      f"{COLUMNS[column]}{row + 1}", font=font, fill="white",
                      stroke_width=max(1, line), stroke_fill="black")
    return image


def prepare(photo, out, view_edge):
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(photo["path"]) as opened:
            facts = metadata(opened)
            icc_profile = opened.info.get("icc_profile")
            upright = ImageOps.exif_transpose(opened)
    except UnidentifiedImageError as error:
        if photo["path"].suffix.lower() in (".heic", ".heif"):
            raise ValueError("cannot read HEIC; install pillow-heif") from error
        raise ValueError("not an image Pillow can read") from error
    edited, crop = upright, None
    if photo["aspect"]:
        box = crop_box(upright.size, photo["aspect"], photo["focus"])
        edited = upright.crop(box)
        crop = {"aspect": "{}:{}".format(*photo["aspect"]), "box": list(box)}
    warnings = []
    if photo["width"] and edited.width > photo["width"]:
        edited = edited.resize(
            (photo["width"], round(photo["width"] * edited.height / edited.width)),
            Image.Resampling.LANCZOS)
    elif photo["width"] and edited.width < photo["width"]:
        warnings.append(f"{photo['given']}: {edited.width} px wide, under the {photo['width']} "
                        "asked; kept at its own size rather than enlarged")
    name = photo["path"].stem + ".jpg"
    report = {
        "source": photo["given"],
        **facts,
        "upload": save_jpeg(edited, out / "upload" / name, icc_profile),
        "view": save_jpeg(shrink(edited, view_edge), out / ".work" / "view" / name, icc_profile),
        "grid": save_jpeg(draw_grid(shrink(upright, view_edge)), out / ".work" / "grid" / name,
                          None),
    }
    if crop:
        report["crop"] = crop
    return report, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photos", nargs="*", type=Path, help="photos in the post's image order")
    parser.add_argument("--recipe", type=Path,
                        help="JSON array, one object per photo in image order: "
                             "{\"source\", optional \"aspect\" like \"3:4\", \"focus\" grid cells "
                             "like \"E4\" or \"D3:F5\", \"width\" in pixels}")
    parser.add_argument("--out", type=Path, required=True,
                        help="the post's folder; writes upload/, .work/view/ and .work/grid/ inside it")
    parser.add_argument("--view-edge", type=int, default=1600,
                        help="long edge of the copies to view, in pixels (default 1600)")
    parser.add_argument("--max-mb", type=float,
                        help="fail when an upload JPEG is larger than this many megabytes")
    args = parser.parse_args()

    try:
        import PIL  # noqa: F401
    except ImportError:
        parser.error("needs Pillow: python3 -m pip install Pillow pillow-heif")
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass  # only HEIC needs it; prepare() says so when one fails to open

    if bool(args.photos) == bool(args.recipe):
        parser.error("give either photos or --recipe")
    try:
        photos = (read_recipe(args.recipe) if args.recipe else
                  [{"given": path.as_posix(), "path": path, "aspect": None, "focus": None,
                    "width": None} for path in args.photos])
    except ValueError as error:
        parser.error(str(error))
    for photo in photos:
        if not photo["path"].is_file():
            parser.error(f"{photo['given']}: no such photo")
    stems = [photo["path"].stem for photo in photos]
    if len(set(stems)) != len(stems):
        parser.error("two photos share a file name, so their JPEGs would overwrite each other")

    report = {"ok": True, "photos": [], "warnings": [], "errors": []}
    for folder in ("upload", ".work/view", ".work/grid"):
        (args.out / folder).mkdir(parents=True, exist_ok=True)
    for photo in photos:
        try:
            prepared, warnings = prepare(photo, args.out, args.view_edge)
        except (OSError, ValueError) as error:
            parser.error(f"{photo['given']}: {error}")
        report["photos"].append(prepared)
        report["warnings"] += warnings

    if args.max_mb is not None:
        for photo in report["photos"]:
            megabytes = photo["upload"]["bytes"] / 1_000_000
            if megabytes > args.max_mb:
                report["errors"].append(
                    f"{photo['upload']['path']} is {megabytes:.1f} MB, over {args.max_mb:g} MB")
    report["ok"] = not report["errors"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
