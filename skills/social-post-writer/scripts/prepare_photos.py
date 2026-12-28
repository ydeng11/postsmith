#!/usr/bin/env python3
"""Turn phone photos into a small JPEG to view and a full-size JPEG to upload.

Converts with macOS `sips`, which reads HEIC. Originals are never changed.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

JPEG_QUALITY = "90"


def sips(*arguments):
    result = subprocess.run(["sips", *arguments], text=True, capture_output=True, check=False)
    if result.returncode != 0 or "Error" in result.stderr:
        output = (result.stderr or result.stdout).strip()
        if "Cannot write to file" in output:
            # sips keeps its temporary file in the system's per-user folder, not in $TMPDIR.
            raise ValueError("sips could not write its temporary file; in a sandboxed shell, "
                             "run this command outside the sandbox")
        raise ValueError(output.splitlines()[0] if output else "sips failed")
    return result.stdout


def convert(source, target, long_edge=None):
    """Write `source` to `target` as a JPEG, shrunk to `long_edge` when it is larger."""
    resize = []
    if long_edge is not None:
        size = sips("-g", "pixelWidth", "-g", "pixelHeight", str(source))
        if max(int(value) for value in re.findall(r"pixel(?:Width|Height): (\d+)", size)) > long_edge:
            resize = ["-Z", str(long_edge)]
    sips("-s", "format", "jpeg", "-s", "formatOptions", JPEG_QUALITY, *resize,
         str(source), "--out", str(target))
    size = sips("-g", "pixelWidth", "-g", "pixelHeight", str(target))
    return {
        "path": target.as_posix(),
        "width": int(re.search(r"pixelWidth: (\d+)", size).group(1)),
        "height": int(re.search(r"pixelHeight: (\d+)", size).group(1)),
        "bytes": target.stat().st_size,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", nargs="+", type=Path, help="photos in the post's image order")
    parser.add_argument("--out", type=Path, required=True,
                        help="the post's folder; writes upload/ and .work/view/ inside it")
    parser.add_argument("--view-edge", type=int, default=1600,
                        help="long edge of the copy to view, in pixels (default 1600)")
    parser.add_argument("--max-mb", type=float,
                        help="fail when an upload JPEG is larger than this many megabytes")
    args = parser.parse_args()

    if shutil.which("sips") is None:
        parser.error("sips not found; this script needs macOS")
    for photo in args.photos:
        if not photo.is_file():
            parser.error(f"{photo}: no such photo")
    stems = [photo.stem for photo in args.photos]
    if len(set(stems)) != len(stems):
        parser.error("two photos share a file name, so their JPEGs would overwrite each other")

    upload_dir = args.out / "upload"
    view_dir = args.out / ".work" / "view"
    report = {"ok": True, "photos": [], "errors": []}
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
        view_dir.mkdir(parents=True, exist_ok=True)
        for photo in args.photos:
            name = photo.stem + ".jpg"
            report["photos"].append({
                "source": photo.as_posix(),
                "upload": convert(photo, upload_dir / name),
                "view": convert(photo, view_dir / name, args.view_edge),
            })
    except (OSError, ValueError) as error:
        parser.error(f"{photo}: {error}")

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
