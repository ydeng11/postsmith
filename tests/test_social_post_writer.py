import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "skills" / "social-post-writer" / "scripts" / "check_post.py"
PHOTO_PREP = ROOT / "skills" / "social-post-writer" / "scripts" / "prepare_photos.py"
PATTERN_CHECKER = ROOT / "skills" / "social-post-writer" / "scripts" / "check_patterns.py"
AUTHOR_RANKER = ROOT / "skills" / "social-post-writer" / "scripts" / "rank_authors.py"
NOTE_REVIEW = ROOT / "skills" / "social-post-writer" / "scripts" / "review_notes.py"
CARD_CHECKER = ROOT / "skills" / "social-post-writer" / "scripts" / "check_cards.py"


class PostCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("check_post", CHECKER)
        cls.checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.checker)

    def test_count_retains_punctuation_and_all_emoji_code_points(self):
        # A visible emoji is not always one code point; don't understate this count.
        self.assertEqual(self.checker.count_characters(" 看完了！\n 👩‍💻 ☕️ "), 9)

    def test_reflow_preserves_words_and_segment_order(self):
        self.assertEqual(
            self.checker.compare_segments(
                ["  Keep this\nphrase. ", "我会想，她会不会？👩‍💻"],
                ["Keep this phrase.", "我会想，她会不会？👩‍💻"],
            ),
            [],
        )

    def test_content_changes_fail_even_when_layout_looks_plausible(self):
        source = ["A part of it.", "我会想，会不会？☕️", "Keep this ending."]
        variants = {
            "missing": source[:-1],
            "duplicated": source + [source[-1]],
            "reordered": [source[1], source[0], source[2]],
            "punctuation": [source[0], "我会想，会不会！☕️", source[2]],
            "emoji_selector": [source[0], "我会想，会不会？☕", source[2]],
            "emoji_joiner": [source[0], source[1] + "👩💻", source[2]],
            "word_boundary": ["Apart of it.", *source[1:]],
            "private_notes": source + ["Editor only: private background."],
        }
        for name, rendered in variants.items():
            with self.subTest(name=name):
                self.assertTrue(self.checker.compare_segments(source, rendered))

    def test_zero_width_joiner_is_not_ignored_as_layout_whitespace(self):
        self.assertTrue(self.checker.compare_segments(["👩‍💻"], ["👩💻"]))

    def run_checker(self, files, arguments):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, content in files.items():
                (root / name).write_text(content, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CHECKER), *arguments],
                cwd=root, text=True, capture_output=True, check=False,
            )

    def test_length_boundary_enforces_the_authors_limit(self):
        for length, code in [(700, 0), (701, 1)]:
            with self.subTest(length=length):
                result = self.run_checker(
                    {"body.txt": "字" * length},
                    ["--body-file", "body.txt", "--max-body", "700"],
                )
                self.assertEqual(result.returncode, code, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["counts"]["body"], length)
                self.assertEqual(report["ok"], code == 0)
                self.assertIn("code points", report["counting_convention"])

    def test_title_limit_is_independent_of_body_limit(self):
        result = self.run_checker(
            {"title.txt": "Too long", "body.txt": "Fine."},
            ["--title-file", "title.txt", "--max-title", "3",
             "--body-file", "body.txt", "--max-body", "700"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["errors"]), 1)

    def test_no_platform_limit_is_assumed(self):
        result = self.run_checker({"body.txt": "字" * 1200}, ["--body-file", "body.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_x_count_matches_twitter_text_conformance_vectors(self):
        # Texts and expected weights are X's own, from twitter-text conformance/validate.yml.
        vectors = [
            ("Hi http://test.co", 26),
            ("H\U0001f431\u263a\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466", 7),
            ("\U0001f64b\U0001f3fd\U0001f468\u200d\U0001f3a4", 4),
            ("1\u20e3", 2),
            ("Unicode 10.0 emoji: \U0001f92a; \U0001f9d5; \U0001f9d5\U0001f3fe; "
             "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f", 34),
            ("randomurlrandomurlrandomurlrandomurlrandomurlrandomurlrandomurls.com", 68),
            # 282 code points; A + combining acute normalises to one character.
            ("282 chars" + "-xxxxxxxxxx" * 24 + "-xxxxxA\u0301x", 281),
        ]
        for text, weighted in vectors:
            with self.subTest(text=text):
                self.assertEqual(self.checker.count_x_weighted(text), weighted)

    def test_x_platform_fails_a_chinese_post_that_the_default_count_passes(self):
        # X holds 140 Chinese characters, full-width punctuation included.
        for length, code in [(140, 0), (141, 1)]:
            with self.subTest(length=length):
                files = {"post.txt": "字" * (length - 1) + "。\n"}
                arguments = ["--body-file", "post.txt", "--max-body", "280"]
                self.assertEqual(self.run_checker(files, arguments).returncode, 0)
                result = self.run_checker(files, ["--platform", "x", *arguments])
                self.assertEqual(result.returncode, code, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["counts"]["body"], 2 * length)
                self.assertIn("X weighted", report["counting_convention"])

    def test_xiaohongshu_title_count_matches_the_web_publisher(self):
        # Expected values come from running the publisher's own counting function.
        vectors = [
            ("J 人花 72h 总结的大连攻略已经 next level", 20),  # published title, 29 code points
            ("\U0001f1eb\U0001f1f7巴黎一个人怎么玩｜6天5晚含地图路线版", 22),  # the flag counts 4
            ("字" * 20, 20),
            ("a" * 40, 20),
            ("a" * 41, 21),
            ("^" * 20, 20),
        ]
        for title, count in vectors:
            with self.subTest(title=title):
                self.assertEqual(self.checker.count_xiaohongshu_title(title), count)

    def test_xiaohongshu_body_count_matches_the_web_editor(self):
        # The rule reproduces three counts read from the live editor: 571 and 585 for one
        # note before and after seven emoji went in, and 904 for an earlier note. A body
        # near 1,000 by the default count can already be over the editor's limit.
        vectors = [
            ("正文 a b", 6),  # spaces count
            ("第一段\n\n第二段", 6),  # line breaks do not
            ("最佳🏆", 4),  # an emoji outside the basic plane counts 2
            ("正文\n\n#牛排 #烤章鱼", 11),  # the picker leaves a space after the last topic
        ]
        for body, count in vectors:
            with self.subTest(body=body):
                self.assertEqual(self.checker.count_xiaohongshu_body(body), count)

    def test_xiaohongshu_platform_counts_title_and_body_as_the_publisher_does(self):
        for title, code in [("字" * 19 + "ab", 0), ("字" * 19 + "abc", 1)]:
            with self.subTest(title=title):
                result = self.run_checker(
                    {"title.txt": title + "\n", "body.txt": "正文 a b\n"},
                    ["--platform", "xiaohongshu", "--title-file", "title.txt", "--max-title", "20",
                     "--body-file", "body.txt", "--max-body", "1000"],
                )
                self.assertEqual(result.returncode, code, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["counts"], {"title": 20 + code, "body": 6})
                self.assertIn("title: Xiaohongshu", report["counting_convention"])
                self.assertIn("body: Xiaohongshu", report["counting_convention"])

    def test_xiaohongshu_body_limit_fails_a_body_the_default_count_passes(self):
        body = "a b " * 300  # 600 without whitespace, 1,200 in the editor
        self.assertEqual(self.run_checker(
            {"body.txt": body}, ["--body-file", "body.txt", "--max-body", "1000"]).returncode, 0)
        self.assertEqual(self.run_checker(
            {"body.txt": body},
            ["--platform", "xiaohongshu", "--body-file", "body.txt", "--max-body", "1000"],
        ).returncode, 1)

    def test_coverage_command_reports_mismatch_without_echoing_private_text(self):
        result = self.run_checker(
            {"source.json": '["Public copy."]',
             "rendered.json": '["Public copy.", "SECRET EDITOR NOTE"]'},
            ["--source-segments", "source.json", "--rendered-segments", "rendered.json"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(json.loads(result.stdout)["coverage"]["matches"])
        self.assertNotIn("SECRET", result.stdout + result.stderr)

    def test_coverage_command_accepts_valid_ordered_text(self):
        segments = json.dumps(["我会想，会不会？👩‍💻", "One last thought."])
        result = self.run_checker(
            {"source.json": segments, "rendered.json": segments},
            ["--source-segments", "source.json", "--rendered-segments", "rendered.json"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["coverage"]["source_segments"], 2)

    def test_unresolved_markers_block_publication_text(self):
        # Placeholders the author typed, and open-question markers from the copy file,
        # must never reach a card or caption, even when length and coverage pass.
        for text in ["吃完了 {emoji:捂脸}", "卖完了「emoji：震惊」。",
                     "很推荐 {{问：哪里好吃？}}", "价格 TODO"]:
            with self.subTest(text=text):
                result = self.run_checker({"body.txt": text}, ["--body-file", "body.txt"])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertTrue(json.loads(result.stdout)["errors"])
        segments = json.dumps(["卖完了「emoji：震惊」。"])
        result = self.run_checker(
            {"source.json": segments, "rendered.json": segments},
            ["--source-segments", "source.json", "--rendered-segments", "rendered.json"],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("震惊", result.stdout)

    def test_real_emoji_and_braces_free_text_pass_marker_check(self):
        result = self.run_checker({"body.txt": "卖完了😱，只能站着吃🤦"}, ["--body-file", "body.txt"])
        self.assertEqual(result.returncode, 0, result.stdout)

    def wording(self, text, *arguments):
        result = self.run_checker({"body.txt": text},
                                  [*(arguments or ("--platform", "xiaohongshu")),
                                   "--body-file", "body.txt"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["ok"])
        return report["warnings"]

    def test_xiaohongshu_wording_is_reported_with_its_rule_and_never_blocks(self):
        # A hit is a reason for the author to look, not a verdict: the same word is fine
        # in a diary note and risky in a note that promotes something.
        warnings = self.wording("想要的加我微信 abc123\n这款是国家级的，还能治疗失眠，可代购")
        self.assertEqual({(warning["category"], warning["term"]) for warning in warnings},
                         {("contact", "加我微信"), ("absolute", "国家级"),
                          ("medical", "治疗"), ("trade", "代购")})
        for warning in warnings:
            self.assertEqual(warning["field"], "body")
            self.assertTrue(warning["rule"])

    def test_everyday_wording_is_not_reported(self):
        # These lines are the kind of note the skill writes most. A scan that fires on
        # them would be ignored the first time it mattered.
        self.assertEqual(self.wording(
            "最好吃的还是最简单的，第一次用微信支付，vxworks 是别的东西。"
            "参加微信读书的活动，调整形状，被治愈了 #治愈系"), [])

    def test_the_ways_people_write_a_contact_detail_are_reported(self):
        for text in ["微信：abc123", "加vxabc123", "+V abc", "v信 abc", "vx:abc", "138 1234 5678",
                     "+8613812345678", "写信到abc@x.com找我玩", "见 https://example.com", "扫二维码"]:
            with self.subTest(text=text):
                self.assertEqual([warning["category"] for warning in self.wording(text)], ["contact"])
        # The report names the detail, not the sentence around it.
        self.assertEqual(self.wording("写信到abc@x.com找我玩")[0]["term"], "abc@x.com")

    def test_wording_rules_are_xiaohongshu_rules_and_apply_to_no_other_platform(self):
        self.assertEqual(self.wording("加我微信 abc123，国家级", "--platform", "x"), [])
        result = self.run_checker({"body.txt": "加我微信 abc123，国家级"}, ["--body-file", "body.txt"])
        self.assertEqual(json.loads(result.stdout)["warnings"], [])

    def test_wording_on_a_card_is_reported_by_segment_without_blocking(self):
        segments = json.dumps(["扫二维码进群", "很好吃"])
        result = self.run_checker(
            {"source.json": segments, "rendered.json": segments},
            ["--platform", "xiaohongshu",
             "--source-segments", "source.json", "--rendered-segments", "rendered.json"],
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            [(warning["field"], warning["term"]) for warning in json.loads(result.stdout)["warnings"]],
            [("rendered segment 1", "二维码")],
        )

    def test_invalid_inputs_never_report_success(self):
        files = {"empty.txt": " \n", "empty.json": "[]", "object.json": "{}",
                 "bad.json": "[", "number.json": '["Text", 3]',
                 "blank.json": '[" "]', "valid.json": '["Text"]', "post.txt": "Text"}
        cases = [
            [],
            ["--platform", "x", "--title-file", "post.txt"],
            ["--platform", "instagram", "--body-file", "post.txt"],
            ["--max-body", "700"],
            ["--body-file", "empty.txt"],
            ["--body-file", "missing.txt"],
            ["--body-file", "empty.txt", "--max-body", "-1"],
            ["--source-segments", "valid.json"],
            ["--rendered-segments", "valid.json"],
        ]
        cases += [
            ["--source-segments", name, "--rendered-segments", "valid.json"]
            for name in ["empty.json", "object.json", "bad.json", "number.json", "blank.json"]
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments):
                result = self.run_checker(files, arguments)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_non_utf8_input_reports_an_input_error_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "body.txt"
            path.write_bytes(b"\xff")
            result = subprocess.run(
                [sys.executable, str(CHECKER), "--body-file", str(path)],
                text=True, capture_output=True, check=False,
            )
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)


def write_png(path, width, height):
    """Write a plain grey PNG with the standard library, as a stand-in for a phone photo."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = (b"\x00" + b"\x80" * (3 * width)) * height
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def write_phone_jpeg(path, width, height, paint=None, orientation=1):
    """Write a JPEG carrying what a phone photo carries: time, place, camera, XMP and a comment."""
    from PIL import Image
    image = Image.new("RGB", (width, height), "blue")
    if paint:
        image.paste("red", paint)
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0112] = "Apple", "iPhone 15 Pro", orientation
    exif.get_ifd(0x8769).update({0x9003: "2026:12:24 19:05:12", 0x9011: "-05:00"})
    # 27°20'15.6" N, 82°31'48" W
    exif.get_ifd(0x8825).update({1: "N", 2: (27.0, 20.0, 15.6), 3: "W", 4: (82.0, 31.0, 48.0)})
    image.save(path, "JPEG", exif=exif, comment=b"Sarasota trip",
               xmp=b"<x:xmpmeta xmlns:x='adobe:ns:meta/'>Siesta Key</x:xmpmeta>")


def has_pillow():
    return importlib.util.find_spec("PIL") is not None


@unittest.skipUnless(has_pillow(), "prepare_photos.py needs Pillow")
class PhotoPrepTests(unittest.TestCase):
    def run_prep(self, directory, *arguments):
        return subprocess.run(
            [sys.executable, str(PHOTO_PREP), *arguments],
            cwd=directory, text=True, capture_output=True, check=False,
        )

    def test_one_run_gives_a_small_copy_to_view_and_a_full_size_jpeg_to_upload(self):
        # The agent reads the small copy; the editor gets the photo at the size it was shot.
        with tempfile.TemporaryDirectory() as directory:
            write_png(Path(directory, "IMG_1.png"), 2400, 1800)
            result = self.run_prep(directory, "IMG_1.png", "--out", "post")
            self.assertEqual(result.returncode, 0, result.stderr)
            [photo] = json.loads(result.stdout)["photos"]
            self.assertEqual(photo["upload"]["path"], "post/upload/IMG_1.jpg")
            self.assertEqual((photo["upload"]["width"], photo["upload"]["height"]), (2400, 1800))
            self.assertEqual(photo["view"]["path"], "post/.work/view/IMG_1.jpg")
            self.assertEqual((photo["view"]["width"], photo["view"]["height"]), (1600, 1200))
            for kind in ("upload", "view"):
                data = Path(directory, photo[kind]["path"]).read_bytes()
                self.assertEqual(data[:2], b"\xff\xd8", f"{kind} copy is not a JPEG")
                self.assertEqual(photo[kind]["bytes"], len(data))

    def test_photos_keep_the_order_given_because_it_is_the_image_order(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("b.png", "a.png"):
                write_png(Path(directory, name), 40, 30)
            result = self.run_prep(directory, "b.png", "a.png", "--out", ".")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                [photo["source"] for photo in json.loads(result.stdout)["photos"]],
                ["b.png", "a.png"],
            )

    def test_an_upload_over_the_editor_limit_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            write_png(Path(directory, "IMG_1.png"), 400, 300)
            result = self.run_prep(directory, "IMG_1.png", "--out", ".", "--max-mb", "0.0001")
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertFalse(report["ok"])
            self.assertIn("IMG_1.jpg", report["errors"][0])

    def test_a_missing_or_unreadable_photo_never_reports_success(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "broken.png").write_text("not an image", encoding="utf-8")
            for name in ("missing.heic", "broken.png"):
                with self.subTest(name=name):
                    result = self.run_prep(directory, name, "--out", ".")
                    self.assertEqual(result.returncode, 2)
                    self.assertNotIn('"ok": true', result.stdout)

    def test_two_photos_that_would_share_an_output_name_are_refused(self):
        # IMG_1.HEIC and IMG_1.png would both become IMG_1.jpg, and one would be lost.
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "other").mkdir()
            write_png(Path(directory, "IMG_1.png"), 40, 30)
            write_png(Path(directory, "other", "IMG_1.png"), 40, 30)
            result = self.run_prep(directory, "IMG_1.png", "other/IMG_1.png", "--out", "post")
            self.assertEqual(result.returncode, 2)
            self.assertFalse(Path(directory, "post").exists())

    def test_the_report_says_when_and_where_and_the_upload_carries_neither(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            write_phone_jpeg(Path(directory, "IMG_1.jpg"), 400, 300)
            result = self.run_prep(directory, "IMG_1.jpg", "--out", "post")
            self.assertEqual(result.returncode, 0, result.stderr)
            [photo] = json.loads(result.stdout)["photos"]
            self.assertEqual(photo["taken"], "2026-12-24T19:05:12-05:00")
            self.assertEqual(photo["gps"], {"latitude": 27.337667, "longitude": -82.53})
            self.assertEqual(photo["camera"], "Apple iPhone 15 Pro")
            self.assertEqual(sorted(photo["removed_from_upload"]), ["comment", "exif", "gps", "xmp"])
            for kind in ("upload", "view", "grid"):
                path = Path(directory, photo[kind]["path"])
                data = path.read_bytes()
                for leak in (b"iPhone", b"Siesta Key", b"Sarasota", b"2026:12:24"):
                    self.assertNotIn(leak, data, f"{kind} copy still holds {leak!r}")
                with Image.open(path) as image:
                    self.assertFalse(image.getexif(), f"{kind} copy still has EXIF")

    def test_a_sideways_photo_is_turned_upright_before_its_rotation_tag_is_dropped(self):
        # Orientation 6 means "turn 90° clockwise to view", so the stored top edge shows on the right.
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            write_phone_jpeg(Path(directory, "IMG_1.jpg"), 400, 300, paint=(0, 0, 400, 60),
                             orientation=6)
            result = self.run_prep(directory, "IMG_1.jpg", "--out", ".")
            self.assertEqual(result.returncode, 0, result.stderr)
            [photo] = json.loads(result.stdout)["photos"]
            self.assertEqual((photo["upload"]["width"], photo["upload"]["height"]), (300, 400))
            with Image.open(Path(directory, photo["upload"]["path"])) as image:
                right, left = image.getpixel((290, 200)), image.getpixel((10, 200))
            self.assertGreater(right[0], 200, "the stored top edge should show on the right")
            self.assertGreater(left[2], 200, "the left edge should be the blue background")

    def write_recipe(self, directory, entries):
        Path(directory, "photos.json").write_text(json.dumps(entries), encoding="utf-8")

    def test_a_recipe_crops_around_its_focus_and_stops_at_the_photo_edge(self):
        # A 3:4 crop of an 800 x 600 photo is 450 x 600. Centred on column J it would run past
        # the right edge, so it is pushed back to end there: x 350 to 800.
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "photos").mkdir()
            write_phone_jpeg(Path(directory, "photos", "IMG_1.jpg"), 800, 600,
                             paint=(700, 0, 800, 600))
            self.write_recipe(directory, [{"source": "photos/IMG_1.jpg", "aspect": "3:4",
                                           "focus": "J5", "width": 300}])
            result = self.run_prep(directory, "--recipe", "photos.json", "--out", "post")
            self.assertEqual(result.returncode, 0, result.stderr)
            [photo] = json.loads(result.stdout)["photos"]
            self.assertEqual(photo["crop"], {"aspect": "3:4", "box": [350, 0, 800, 600]})
            self.assertEqual((photo["upload"]["width"], photo["upload"]["height"]), (300, 400))
            with Image.open(Path(directory, photo["upload"]["path"])) as image:
                self.assertGreater(image.getpixel((295, 200))[0], 200, "the red subject was cropped off")
                self.assertGreater(image.getpixel((20, 200))[2], 200)
            # The grid shows the whole photo, because focus cells name places in the original.
            self.assertEqual((photo["grid"]["width"], photo["grid"]["height"]), (800, 600))

    def test_a_recipe_the_photo_cannot_satisfy_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            write_phone_jpeg(Path(directory, "IMG_1.jpg"), 800, 600)
            for entry, message in (
                ({"source": "IMG_1.jpg", "aspect": "3:4", "focus": "A1:J1"}, "do not fit"),
                ({"source": "IMG_1.jpg", "preset": "xiaohongshu"}, "unknown keys"),
                ({"source": "IMG_1.jpg", "aspect": "3:4", "focus": "K1"}, "not a grid cell"),
            ):
                with self.subTest(entry=entry):
                    self.write_recipe(directory, [entry])
                    result = self.run_prep(directory, "--recipe", "photos.json", "--out", "post")
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn('"ok": true', result.stdout)

    def test_a_crop_narrower_than_the_width_asked_is_kept_and_named(self):
        with tempfile.TemporaryDirectory() as directory:
            write_phone_jpeg(Path(directory, "IMG_1.jpg"), 800, 600)
            self.write_recipe(directory, [{"source": "IMG_1.jpg", "aspect": "3:4", "width": 1080}])
            result = self.run_prep(directory, "--recipe", "photos.json", "--out", ".")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["photos"][0]["upload"]["width"], 450)
            self.assertIn("1080", report["warnings"][0])


def pattern_entry(name="结论先行清单", seen_in="3 posts by 2 authors, read 2026-11-02 to 2026-12-20",
                  sources=3, shape="the title gives the verdict and each item opens with its own.",
                  repeated_by=()):
    """One entry of a project's patterns file, in the fields the shipped templates use."""
    lines = [
        f"### {name}",
        "",
        "- Suits: a comparison of four to eight things the reader could buy.",
        f"- Shape: {shape}",
        f"- Seen in: {seen_in}",
        "- Why it worked: the reader gets the answer before the reasons.",
    ]
    if repeated_by:
        lines += ["- Repeated by:", *(f"  - {item}" for item in repeated_by)]
    lines.append("- Sources:")
    lines += [f"  - https://example.com/post/{index} (author {index}), read 2026-11-02, note"
              for index in range(1, sources + 1)]
    return "\n".join(lines) + "\n"


def patterns_file(*entries):
    return "# Patterns\n\nForms learned from shared posts.\n\n## Xiaohongshu\n\n" + "\n".join(entries)


class PatternCheckTests(unittest.TestCase):
    def run_patterns(self, content, *arguments):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "patterns.md").write_text(content, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(PATTERN_CHECKER), "patterns.md", *arguments],
                cwd=root, text=True, capture_output=True, check=False,
            )
            exported = root / "share.md"
            result.exported = exported.read_text(encoding="utf-8") if exported.exists() else None
            return result

    def entries(self, result):
        return {entry["name"]: entry for entry in json.loads(result.stdout)["entries"]}

    def test_a_form_seen_once_is_kept_locally_but_is_not_ready_to_share(self):
        # Learning starts from one post; only sharing needs the form to have repeated.
        result = self.run_patterns(patterns_file(
            pattern_entry(seen_in="1 post by 1 author, read 2026-12-20", sources=1)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.entries(result)["结论先行清单"]["meets_bar"])

    def test_the_sharing_bar_is_three_posts_by_two_authors(self):
        # One author repeating a form is their habit, not a form that works on the platform.
        result = self.run_patterns(patterns_file(
            pattern_entry(name="ready"),
            pattern_entry(name="one author", seen_in="3 posts by 1 author, read 2026-12-20"),
            pattern_entry(name="two posts", seen_in="2 posts by 2 authors, read 2026-12-20",
                          sources=2),
        ))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        entries = self.entries(result)
        self.assertTrue(entries["ready"]["meets_bar"])
        self.assertFalse(entries["one author"]["meets_bar"])
        self.assertFalse(entries["two posts"]["meets_bar"])

    def test_a_post_count_must_be_backed_by_that_many_recorded_sources(self):
        # The count is the evidence other installers rely on, so it cannot exceed the record.
        result = self.run_patterns(patterns_file(pattern_entry(sources=2)))
        self.assertEqual(result.returncode, 1)
        self.assertIn("3 posts but lists 2 sources", result.stdout)

    def test_an_entry_that_cannot_be_copied_into_a_template_fails(self):
        broken = {
            "missing field": pattern_entry().replace("- Why it worked: the reader gets the "
                                                     "answer before the reasons.\n", ""),
            "unknown field": pattern_entry().replace("- Sources:", "- Likes: 4,000\n- Sources:"),
            "more authors than posts": pattern_entry(
                seen_in="3 posts by 4 authors, read 2026-12-20"),
            "dates out of order": pattern_entry(
                seen_in="3 posts by 2 authors, read 2026-12-20 to 2026-11-02"),
            "impossible date": pattern_entry(seen_in="3 posts by 2 authors, read 2026-13-40"),
            "evidence in prose": pattern_entry(seen_in="a few popular notes last month"),
            "same name twice": pattern_entry() + "\n" + pattern_entry(),
            "no platform heading": None,
        }
        for name, entry in broken.items():
            with self.subTest(name=name):
                content = pattern_entry() if entry is None else patterns_file(entry)
                result = self.run_patterns(content)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertFalse(json.loads(result.stdout)["ok"])

    def test_export_writes_the_entry_without_its_sources(self):
        # Sources stay on the contributor's machine; what is shared names no post.
        result = self.run_patterns(patterns_file(pattern_entry()),
                                   "--export", "结论先行清单", "--out", "share.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("## Xiaohongshu", result.exported)
        self.assertIn("### 结论先行清单", result.exported)
        self.assertIn("- Seen in: 3 posts by 2 authors, read 2026-11-02 to 2026-12-20",
                      result.exported)
        self.assertIn("- Why it worked:", result.exported)
        self.assertNotIn("Sources", result.exported)
        self.assertNotIn("example.com", result.exported)

    def test_export_refuses_an_entry_below_the_sharing_bar(self):
        result = self.run_patterns(
            patterns_file(pattern_entry(seen_in="2 posts by 2 authors, read 2026-12-20",
                                        sources=2)),
            "--export", "结论先行清单", "--out", "share.md")
        self.assertEqual(result.returncode, 1)
        self.assertIsNone(result.exported)
        self.assertIn("3 posts by 2 authors", result.stdout)

    def test_export_refuses_an_entry_that_would_carry_a_post_with_it(self):
        # A link or a quoted line identifies the post and ships someone else's words.
        carried = {
            "link": "as in https://example.com/post/1, the title gives the verdict.",
            "quoted line": "the title reads 「今年冬天吃了很多三文鱼饭」 and items follow.",
        }
        for name, shape in carried.items():
            with self.subTest(name=name):
                result = self.run_patterns(patterns_file(pattern_entry(shape=shape)),
                                           "--export", "结论先行清单", "--out", "share.md")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIsNone(result.exported)

    def test_export_allows_a_quoted_word_that_names_a_device(self):
        # Saying a title uses 「存」 describes the form; it does not reproduce the post.
        result = self.run_patterns(
            patterns_file(pattern_entry(shape="the title says 「存」 and what the list is.")),
            "--export", "结论先行清单", "--out", "share.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("「存」", result.exported)

    def test_the_entry_the_skill_shows_as_its_example_is_one_the_checker_accepts(self):
        # An agent copies this example; if it drifts from the checker, every new file fails.
        skill = (PATTERN_CHECKER.parents[1] / "SKILL.md").read_text(encoding="utf-8")
        example = next(block for block in skill.split("```markdown\n")[1:]
                       if "- Sources:" in block).split("```")[0]
        result = self.run_patterns(example, "--export", "结论先行清单 (a list that gives each "
                                   "verdict first)", "--out", "share.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Sources", result.exported)

    def test_an_author_who_repeats_the_form_can_stand_in_for_the_third_post(self):
        # A form one author keeps getting results from is stronger evidence than a third
        # post read, but a second author is still needed: alone it is that author's habit.
        strong = "8 of 30 posts seen, 19,623 followers, median 0.04 likes per follower"
        two_by_two = dict(seen_in="2 posts by 2 authors, read 2026-12-28", sources=2)
        cases = {
            "repeated and strong": (dict(two_by_two, repeated_by=[strong]), True),
            "repeated too few times": (dict(two_by_two, repeated_by=[
                "3 of 30 posts seen, 19,623 followers, median 0.04 likes per follower"]), False),
            "repeated without results": (dict(two_by_two, repeated_by=[
                "8 of 30 posts seen, 539,913 followers, median 0.004 likes per follower"]), False),
            "too small an account to trust the rate": (dict(two_by_two, repeated_by=[
                "8 of 30 posts seen, 58 followers, median 2.29 likes per follower"]), False),
            "no second author": (dict(seen_in="2 posts by 1 author, read 2026-12-28", sources=2,
                                      repeated_by=[strong]), False),
            "no repeat recorded": (two_by_two, False),
        }
        for name, (arguments, expected) in cases.items():
            with self.subTest(name=name):
                result = self.run_patterns(patterns_file(pattern_entry(**arguments)))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.entries(result)["结论先行清单"]["meets_bar"], expected)

    def test_a_repeat_count_can_be_a_stated_minimum(self):
        # A profile is often read in part; a floor that says so beats a count that looks exact.
        repeat = "at least 7 of 26 posts seen, 4,455 followers, median 0.10 likes per follower"
        result = self.run_patterns(
            patterns_file(pattern_entry(seen_in="2 posts by 2 authors, read 2026-12-28",
                                        sources=2, repeated_by=[repeat])),
            "--export", "结论先行清单", "--out", "share.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.entries(result)["结论先行清单"]["meets_bar"])
        self.assertIn("  - " + repeat, result.exported)

    def test_a_repeat_record_that_cannot_be_read_as_numbers_fails(self):
        broken = {
            "prose": ["most of their posts look like this"],
            "more of the form than posts seen": [
                "31 of 30 posts seen, 4,455 followers, median 0.10 likes per follower"],
            "more records than authors": [
                "8 of 30 posts seen, 4,455 followers, median 0.10 likes per follower"] * 3,
            "names the author": [
                "某作者, 8 of 30 posts seen, 4,455 followers, median 0.10 likes per follower"],
        }
        for name, repeated_by in broken.items():
            with self.subTest(name=name):
                result = self.run_patterns(patterns_file(pattern_entry(repeated_by=repeated_by)))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_export_keeps_the_repeat_numbers_because_they_name_nobody(self):
        # Sources go, so these numbers are the only evidence of results a shared entry keeps.
        repeat = "8 of 30 posts seen, 19,623 followers, median 0.04 likes per follower"
        result = self.run_patterns(
            patterns_file(pattern_entry(seen_in="2 posts by 2 authors, read 2026-12-28",
                                        sources=2, repeated_by=[repeat])),
            "--export", "结论先行清单", "--out", "share.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("- Repeated by:\n  - " + repeat, result.exported)
        self.assertNotIn("Sources", result.exported)
        self.assertNotIn("example.com", result.exported)

    def test_invalid_requests_never_report_success(self):
        content = patterns_file(pattern_entry())
        cases = {
            "unknown entry": ["--export", "no such form", "--out", "share.md"],
            "export without a destination": ["--export", "结论先行清单"],
        }
        for name, arguments in cases.items():
            with self.subTest(name=name):
                result = self.run_patterns(content, *arguments)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIsNone(result.exported)
        missing = subprocess.run(
            [sys.executable, str(PATTERN_CHECKER), "no-such-patterns.md"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertNotIn("Traceback", missing.stderr)


class AuthorRankTests(unittest.TestCase):
    def rank(self, authors, *arguments):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "authors.json").write_text(
                authors if isinstance(authors, str) else json.dumps(authors, ensure_ascii=False),
                encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(AUTHOR_RANKER), "authors.json", *arguments],
                cwd=directory, text=True, capture_output=True, check=False,
            )

    def authors(self, result):
        return {entry["author"]: entry for entry in json.loads(result.stdout)["authors"]}

    def test_results_are_judged_against_the_size_of_the_following(self):
        # Raw likes pick the big account; the reader wants the one whose posts earn theirs.
        result = self.rank([
            {"author": "big", "followers": 540000, "likes": [2000] * 12},
            {"author": "small", "followers": 800, "likes": [40] * 12},
        ])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        authors = self.authors(result)
        self.assertFalse(authors["big"]["consistent"])
        self.assertTrue(authors["small"]["consistent"])
        self.assertEqual(authors["small"]["median_likes_per_follower"], 0.05)
        self.assertEqual(list(authors), ["small", "big"])

    def test_one_hit_does_not_make_an_author_consistent(self):
        # The typical post decides, so a single viral post cannot carry the rest.
        result = self.rank([{"author": "one hit", "followers": 400,
                             "likes": [18600] + [3] * 11}])
        self.assertFalse(self.authors(result)["one hit"]["consistent"])

    def test_too_little_to_judge_is_not_consistent_and_says_why(self):
        strong = [500] * 12
        cases = {
            "tiny following": {"author": "a", "followers": 58, "likes": strong},
            "few posts": {"author": "a", "followers": 5000, "likes": [5000] * 4},
        }
        for name, author in cases.items():
            with self.subTest(name=name):
                entry = self.authors(self.rank([author]))["a"]
                self.assertFalse(entry["consistent"])
                self.assertTrue(entry["why_not"])

    def test_thresholds_are_the_readers_to_set(self):
        author = [{"author": "a", "followers": 1000, "likes": [20] * 12}]
        self.assertFalse(self.authors(self.rank(author))["a"]["consistent"])
        self.assertTrue(self.authors(self.rank(author, "--min-rate", "0.02"))["a"]["consistent"])

    def test_invalid_input_never_reports_success(self):
        broken = {
            "not a list": "{}",
            "no followers": json.dumps([{"author": "a", "likes": [1]}]),
            "likes not numbers": json.dumps([{"author": "a", "followers": 10, "likes": ["1.2万"]}]),
            "same author twice": json.dumps([{"author": "a", "followers": 10, "likes": [1]}] * 2),
            "not json": "followers: 10",
        }
        for name, content in broken.items():
            with self.subTest(name=name):
                result = self.rank(content)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)


def note(name, impressions, reads, **counts):
    return {"note": name, "impressions": impressions, "reads": reads, **counts}


class NoteReviewTests(unittest.TestCase):
    def run_review(self, notes, *arguments):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = notes if isinstance(notes, str) else json.dumps(notes, ensure_ascii=False)
            (root / "results.json").write_text(content, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(NOTE_REVIEW), "results.json", *arguments],
                cwd=root, text=True, capture_output=True, check=False,
            )

    def by_name(self, result):
        return {entry["note"]: entry for entry in json.loads(result.stdout)["notes"]}

    def test_rates_follow_the_funnel_reads_per_impression_then_actions_per_read(self):
        result = self.run_review([note("a", 2000, 200, likes=20, saves=10, follows=1)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.by_name(result)["a"]["rates"],
                         {"open": 0.1, "like": 0.1, "save": 0.05, "follow": 0.005})

    def test_a_note_with_few_impressions_is_marked_unreadable_and_left_out_of_the_baseline(self):
        # One like moves a small note's rate by whole points, so it must not shift the
        # author's baseline or be judged against it.
        notes = [note(str(index), 2000, 200, likes=20) for index in range(5)]
        notes.append(note("small", 300, 150, likes=90))
        result = self.run_review(notes)
        report = json.loads(result.stdout)
        small = self.by_name(result)["small"]
        self.assertFalse(small["readable"])
        self.assertNotIn("against_median", small)
        self.assertEqual(report["medians"], {"open": 0.1, "like": 0.1})
        self.assertEqual(report["readable_notes"], 5)

    def test_no_baseline_is_given_from_fewer_than_five_readable_notes(self):
        # A median of three notes is one note. The script refuses so that no pattern
        # can be read from it.
        result = self.run_review([note(str(index), 2000, 200, likes=20) for index in range(4)])
        report = json.loads(result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIsNone(report["medians"])
        self.assertTrue(any("4" in notice and "5" in notice for notice in report["notices"]))
        self.assertTrue(all("against_median" not in entry for entry in report["notes"]))

    def test_each_readable_note_is_compared_with_the_authors_own_median(self):
        notes = [note(str(index), 2000, 200, saves=10) for index in range(4)]
        notes.append(note("strong", 2000, 400, saves=40))
        strong = self.by_name(self.run_review(notes))["strong"]
        self.assertTrue(strong["readable"])
        self.assertEqual(strong["against_median"], {"open": 2.0, "save": 2.0})

    def test_the_floors_can_be_changed_and_are_reported(self):
        result = self.run_review([note("a", 500, 50), note("b", 500, 100)],
                                 "--min-impressions", "400", "--min-notes", "2")
        report = json.loads(result.stdout)
        self.assertEqual(report["limits"],
                         {"min_impressions": 400, "min_reads": 100, "min_notes": 2})
        self.assertIsNone(report["medians"])
        result = self.run_review([note("a", 500, 50), note("b", 500, 100)],
                                 "--min-impressions", "400", "--min-reads", "40", "--min-notes", "2")
        self.assertEqual(json.loads(result.stdout)["medians"], {"open": 0.15})

    def test_a_widely_shown_note_that_almost_nobody_opened_is_unreadable(self):
        # Two reads and one like is a 50% like rate that means nothing.
        notes = [note(str(index), 2000, 200, likes=20) for index in range(5)]
        notes.append(note("unopened", 1000, 2, likes=1))
        result = self.run_review(notes)
        self.assertFalse(self.by_name(result)["unopened"]["readable"])
        self.assertEqual(json.loads(result.stdout)["medians"], {"open": 0.1, "like": 0.1})

    def test_a_count_that_few_notes_have_gets_a_notice_instead_of_a_median(self):
        notes = [note(str(index), 2000, 200, saves=10) for index in range(4)]
        notes.append(note("no saves shown", 2000, 200))
        report = json.loads(self.run_review(notes).stdout)
        self.assertEqual(report["medians"], {"open": 0.1})
        self.assertTrue(any(notice.startswith("save:") for notice in report["notices"]))

    def test_the_results_file_the_skill_shows_as_its_example_is_one_the_script_accepts(self):
        # An agent starts the author's results.json from this example.
        reference = (NOTE_REVIEW.parents[1] / "references" / "post-review.md").read_text(encoding="utf-8")
        example = reference.split("```json\n")[1].split("```")[0]
        result = self.run_review(example)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(set(self.by_name(result)["石蟹的季节到了"]["rates"]),
                         {"open", "like", "save", "comment", "share", "follow"})

    def test_invalid_results_never_report_success(self):
        cases = {
            "not a list": {"note": "a"},
            "empty list": [],
            "missing reads": [{"note": "a", "impressions": 10}],
            "missing name": [{"impressions": 10, "reads": 1}],
            "negative count": [note("a", 10, 1, likes=-1)],
            "count as text": [note("a", "5000+", 1)],
            "duplicate name": [note("a", 10, 1), note("a", 20, 2)],
            "not json": "{",
        }
        for name, notes in cases.items():
            with self.subTest(name=name):
                result = self.run_review(notes)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")


def text_box(x, y, w, h, color="#22323c", background="#ffffff", **extra):
    return {"kind": "text", "x": x, "y": y, "w": w, "h": h,
            "color": color, "background": background, **extra}


def photo_box(x, y, w, h):
    return {"kind": "photo", "x": x, "y": y, "w": w, "h": h}


def card(*boxes, name="01"):
    return {"name": name, "width": 1080, "height": 1440, "boxes": list(boxes)}


FULL_CARD = (text_box(72, 80, 936, 500), photo_box(0, 640, 1080, 800))


class CardCheckTests(unittest.TestCase):
    def run_cards(self, cards, *arguments):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = cards if isinstance(cards, str) else json.dumps(cards)
            (root / "boxes.json").write_text(content, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CARD_CHECKER), "boxes.json", *arguments],
                cwd=root, text=True, capture_output=True, check=False,
            )

    def report(self, *boxes):
        result = self.run_cards([card(*boxes)])
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_a_card_with_text_beside_its_photo_passes(self):
        code, report = self.report(*FULL_CARD)
        self.assertEqual((code, report["ok"], report["errors"], report["warnings"]),
                         (0, True, [], []))

    def test_text_that_leaves_the_card_fails(self):
        self.assertEqual(self.report(text_box(72, 80, 1008.2, 500), FULL_CARD[1])[0], 0)
        for box in (text_box(72, 1300, 936, 200), text_box(900, 80, 300, 100),
                    text_box(-4, 80, 300, 100)):
            with self.subTest(box=box):
                code, report = self.report(box, photo_box(0, 640, 1080, 600))
                self.assertEqual(code, 1)
                self.assertIn("outside", report["errors"][0])

    def test_text_that_runs_into_other_text_or_a_photo_fails(self):
        # Longer copy pushing into the photo is the failure an edge-only check misses.
        code, report = self.report(text_box(72, 80, 936, 600), photo_box(0, 640, 1080, 800))
        self.assertEqual(code, 1)
        self.assertIn("photo", report["errors"][0])
        code, report = self.report(text_box(72, 80, 936, 300), text_box(72, 360, 936, 200),
                                   photo_box(0, 640, 1080, 800))
        self.assertEqual(code, 1)
        self.assertIn("text 1 overlaps text 2", report["errors"][0])

    def test_boxes_that_only_touch_do_not_overlap(self):
        # Two lines of one heading meet at a fractional pixel in a real render.
        code, _ = self.report(text_box(72, 80, 936, 280.04), text_box(72, 360, 936, 280),
                              photo_box(0, 640, 1080, 800))
        self.assertEqual(code, 0)
        code, _ = self.report(text_box(72, 80, 936, 281), text_box(72, 360, 936, 280),
                              photo_box(0, 640, 1080, 800))
        self.assertEqual(code, 1)

    def test_a_headline_set_on_its_photo_is_allowed_and_reported_as_unchecked(self):
        # The one exception: a cover headline on the photo. Its contrast cannot be
        # computed from a colour pair, so the report says so instead of passing it.
        code, report = self.report(
            text_box(72, 80, 936, 300, background=None, over_photo=True),
            photo_box(0, 0, 1080, 1440),
        )
        self.assertEqual(code, 0, report)
        self.assertEqual(report["cards"][0]["contrast_unchecked"], 1)
        code, report = self.report(
            text_box(72, 80, 936, 300, over_photo=True), text_box(72, 200, 936, 300, over_photo=True),
            photo_box(0, 0, 1080, 1440),
        )
        self.assertEqual(code, 1)

    def test_text_too_faint_for_its_background_fails(self):
        cases = {
            "grey on white": text_box(72, 80, 936, 500, color="#999999"),
            "computed-style colours": text_box(72, 80, 936, 500, color="rgb(153, 153, 153)",
                                               background="rgb(255, 255, 255)"),
            # Dark text made faint by its alpha, the usual way a readable colour fails.
            "alpha text": text_box(72, 80, 936, 500, color="rgba(0, 0, 0, 0.4)"),
        }
        for name, box in cases.items():
            with self.subTest(name=name):
                code, report = self.report(box, photo_box(0, 640, 1080, 800))
                self.assertEqual(code, 1)
                self.assertIn("contrast", report["errors"][0])
        code, _ = self.report(text_box(72, 80, 936, 500, color="rgba(0, 0, 0, 0.8)"),
                              photo_box(0, 640, 1080, 800))
        self.assertEqual(code, 0)

    def test_the_contrast_floor_is_the_one_asked_for(self):
        box = text_box(72, 80, 936, 500, color="#767676")  # 4.54:1 on white
        self.assertEqual(self.run_cards([card(box, FULL_CARD[1])]).returncode, 0)
        self.assertEqual(
            self.run_cards([card(box, FULL_CARD[1])], "--min-contrast", "7").returncode, 1)

    def test_a_large_blank_block_is_flagged_without_failing(self):
        # Blank height under a short card, and a blank column beside a short list, are
        # both one large empty block. Margins and gaps between paragraphs are not.
        cases = {
            "blank height": (text_box(72, 80, 936, 500), photo_box(0, 640, 1080, 300)),
            "blank column": (text_box(72, 80, 400, 1280), photo_box(540, 80, 468, 500)),
        }
        for name, boxes in cases.items():
            with self.subTest(name=name):
                code, report = self.report(*boxes)
                self.assertEqual(code, 0)
                self.assertEqual(len(report["warnings"]), 1)
                self.assertGreater(report["cards"][0]["largest_blank"], 0.15)
        _, report = self.report(*FULL_CARD)
        self.assertLess(report["cards"][0]["largest_blank"], 0.15)

    def test_every_card_is_checked_and_named(self):
        result = self.run_cards([card(*FULL_CARD, name="01-cover"),
                                 card(text_box(72, 1300, 936, 200), name="02-size")])
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual([entry["name"] for entry in report["cards"]], ["01-cover", "02-size"])
        self.assertTrue(report["errors"][0].startswith("02-size:"))

    def test_invalid_boxes_never_report_success(self):
        cases = {
            "not a list": {"name": "01"},
            "no cards": [],
            "card without boxes": [{"name": "01", "width": 1080, "height": 1440, "boxes": []}],
            "unknown kind": [card({"kind": "shape", "x": 0, "y": 0, "w": 1, "h": 1})],
            "missing size": [card({"kind": "photo", "x": 0, "y": 0, "w": 10})],
            "empty box": [card(photo_box(0, 0, 0, 10))],
            "text without a colour": [card({"kind": "text", "x": 0, "y": 0, "w": 9, "h": 9})],
            "unreadable colour": [card(text_box(0, 0, 9, 9, color="navy"))],
            "alpha above one": [card(text_box(0, 0, 9, 9, color="rgba(0, 0, 0, 5)"))],
            "position that is not a number": '[{"name": "01", "width": 1080, "height": 1440, '
                                             '"boxes": [{"kind": "photo", "x": NaN, "y": 0, "w": 9, "h": 9}]}]',
            "card without an end": '[{"name": "01", "width": Infinity, "height": 1440, '
                                   '"boxes": [{"kind": "photo", "x": 0, "y": 0, "w": 9, "h": 9}]}]',
            "not json": "[",
        }
        for name, cards in cases.items():
            with self.subTest(name=name):
                result = self.run_cards(cards)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")


BOX_COLLECTOR = CARD_CHECKER.with_name("card_boxes.js")
COLLECT = """
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.setContent(process.argv[2]);
  await page.addScriptTag({ path: process.argv[1] });
  try { console.log(JSON.stringify(await page.evaluate(() => cardBoxes('.card')))); }
  catch (error) { console.log(JSON.stringify({ error: String(error) })); }
  await browser.close();
})();
"""
CARD_STYLE = ("<style>*{margin:0}.card{position:relative;width:400px;height:600px}"
              "p{font:20px/1.5 sans-serif;width:300px}</style>")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BoxCollectorTests(unittest.TestCase):
    """Runs card_boxes.js in a browser. Needs Playwright where node can find it (NODE_PATH)."""

    def collect(self, body):
        result = subprocess.run(["node", "-e", COLLECT, str(BOX_COLLECTOR), CARD_STYLE + body],
                                text=True, capture_output=True, check=False)
        if result.returncode:
            self.skipTest("Playwright or its browser is unavailable: "
                          + (result.stderr.strip().splitlines() or ["no output"])[0])
        return json.loads(result.stdout)

    def check(self, cards):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boxes.json"
            path.write_text(json.dumps(cards), encoding="utf-8")
            result = subprocess.run([sys.executable, str(CARD_CHECKER), str(path)],
                                    text=True, capture_output=True, check=False)
            return result.returncode, json.loads(result.stdout)

    def test_dark_text_on_a_black_card_fails_and_white_text_on_a_black_label_passes(self):
        # A black or yellow background must not be mistaken for a transparent one.
        cards = self.collect(
            '<div class="card" id="dark" style="background:#000"><p style="color:#111">看不见</p></div>'
            '<div class="card" id="label" style="background:#fff">'
            '<p style="color:#fff;background:#000">标签</p></div>'
            '<div class="card" id="yellow" style="background:#ff0"><p style="color:#fff">看不见</p></div>')
        code, report = self.check(cards)
        self.assertEqual(code, 1)
        self.assertEqual([error.split(":")[0] for error in report["errors"]], ["dark", "yellow"])

    def test_text_whose_background_is_not_one_solid_colour_is_left_unchecked(self):
        cards = self.collect(
            '<div class="card" style="background:#fff">'
            '<p style="background:rgba(0,0,0,.1)">半透明</p>'
            '<p style="color:#fff;background:linear-gradient(#000,#333)">渐变</p>'
            '<p data-over-photo>图上</p></div>')
        self.assertEqual([box["background"] for box in cards[0]["boxes"]], [None, None, None])
        code, report = self.check(cards)
        self.assertEqual((code, report["cards"][0]["contrast_unchecked"]), (0, 3))

    def test_only_what_the_reader_sees_becomes_a_box(self):
        # Hidden text and an inline emoji image must not stop the run or count as a photo.
        cards = self.collect(
            '<div class="card" style="background:#fff"><style>p{color:#222}</style>'
            '<p style="display:none">藏起来</p>'
            '<p>一行字 <img style="width:20px;height:20px" alt=""> <b>加粗</b></p>'
            '<img style="position:absolute;left:0;top:300px;width:400px;height:300px" alt=""></div>')
        self.assertEqual([box["kind"] for box in cards[0]["boxes"]], ["text", "photo"])
        self.assertEqual(self.check(cards)[0], 0)

    def test_two_tight_lines_of_one_heading_do_not_collide(self):
        cards = self.collect(
            '<div class="card" style="background:#fff"><h1 style="font:60px/1 serif">'
            '<span style="display:block">第一行</span><span style="display:block">第二行</span>'
            '</h1></div>')
        self.assertEqual(self.check(cards)[0], 0)

    def test_text_typed_straight_into_the_card_is_refused_not_skipped(self):
        result = self.collect('<div class="card" id="c1">直接写的标题<p>正文</p></div>')
        self.assertIn("card c1", result["error"])


if __name__ == "__main__":
    unittest.main()
