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


@unittest.skipUnless(shutil.which("sips"), "prepare_photos.py converts with macOS sips")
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


def pattern_entry(name="结论先行清单", seen_in="3 posts by 2 authors, read 2026-11-02 to 2026-12-20",
                  sources=3, shape="the title gives the verdict and each item opens with its own."):
    """One entry of a project's patterns file, in the fields the shipped templates use."""
    lines = [
        f"### {name}",
        "",
        "- Suits: a comparison of four to eight things the reader could buy.",
        f"- Shape: {shape}",
        f"- Seen in: {seen_in}",
        "- Why it worked: the reader gets the answer before the reasons.",
        "- Sources:",
    ]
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


if __name__ == "__main__":
    unittest.main()
