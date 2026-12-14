"""Checks for the stand-alone SRT inspector, with no media dependency."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cutcue.captions import inspect_srt


class CaptionTests(unittest.TestCase):
    def scan(self, text, **kwargs):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "字幕.srt"
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
            return inspect_srt(path, **kwargs)

    def test_bom_crlf_timestamps_tags_and_adjoining_cues(self):
        meta, found = self.scan(
            "\ufeff9\r\n00:00:00,000 --> 00:00:01,000\r\n<i>开场</i>\r\n\r\n"
            "00:00:01.000 --> 00:00:02.000\r\nA&amp;B<br>e\u0301",
            max_columns=4, max_cps=4, duration=2.0,
        )
        self.assertEqual(meta["cue_count"], 2)
        self.assertEqual(found, [])

    def test_cjk_width_differs_from_reading_speed(self):
        _, found = self.scan(
            "4\n00:00:00,100 --> 00:00:01,100\n<font color='yellow'>你好，世界</font>",
            max_columns=9, max_cps=5,
        )
        self.assertEqual([i["code"] for i in found], ["subtitle_width"])
        self.assertIn("10 columns", found[0]["message"])
        self.assertEqual(found[0]["cue"], 1)
        self.assertNotIn("你好", json.dumps(found, ensure_ascii=False))

    def test_speed_and_end_of_video(self):
        _, found = self.scan(
            "00:00:01,000 --> 00:00:01,500\nPRIVATE WORDS", duration=1.25,
        )
        self.assertEqual({i["code"] for i in found}, {"subtitle_speed", "subtitle_bounds"})
        self.assertNotIn("PRIVATE", json.dumps(found))

    def test_nested_overlap_and_out_of_order(self):
        meta, found = self.scan(
            "00:00:01,000 --> 00:00:08,000\nA\n\n"
            "00:00:05,000 --> 00:00:06,000\nB\n\n"
            "00:00:02,000 --> 00:00:03,000\nC",
        )
        self.assertEqual(meta["cue_count"], 3)
        self.assertIn("subtitle_order", [i["code"] for i in found])
        overlaps = [(i["start"], i["end"]) for i in found if i["code"] == "subtitle_overlap"]
        self.assertEqual(overlaps, [(2, 3), (5, 6)])

    def test_invalid_blocks_do_not_hide_valid_cues(self):
        meta, found = self.scan(
            "1\n00:61:01,000 --> 01:02:01,000\nsecret\n\n"
            "2\n00:00:06,000 --> 00:00:02,000\nprivate\n\n"
            "3\n00:00:03,000 --> 00:00:04,000\n<i></i>\n\n"
            "4\n00:00:04,000 --> 00:00:06,000\nOK",
        )
        self.assertEqual(meta["cue_count"], 2)
        self.assertEqual({i["code"] for i in found},
                         {"subtitle_syntax", "subtitle_timing", "subtitle_empty"})
        for issue in found:
            self.assertLessEqual(issue["start"], issue["end"])
            self.assertEqual(issue["severity"], "error")

    def test_no_blank_line_between_numbered_cues(self):
        meta, found = self.scan(
            "1\n00:00:01,000 --> 00:00:02,000\nA\n"
            "2\n00:00:02,000 --> 00:00:03,000\nB",
            max_cps=1,
        )
        self.assertEqual(meta["cue_count"], 2)
        self.assertEqual(found, [])

    def test_empty_or_broken_file(self):
        for text in ("", "\n \t", "4", "broken"):
            with self.subTest(text=text):
                meta, found = self.scan(text)
                self.assertEqual(meta["cue_count"], 0)
                self.assertEqual(found[0]["code"], "subtitle_syntax")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.scan(b"\xff\xfe")

    def test_invalid_thresholds(self):
        for kwargs in ({"max_cps": 0}, {"max_columns": -2}, {"duration": float("nan")}):
            with self.subTest(options=kwargs), self.assertRaises(ValueError):
                self.scan("", **kwargs)

    def test_many_cues(self):
        text = "".join(
            f"{n}\n00:{n // 60:02d}:{n % 60:02d},000 --> "
            f"00:{n // 60:02d}:{n % 60:02d},999\nText\n\n" for n in range(1500)
        )
        meta, found = self.scan(text)
        self.assertEqual(meta["cue_count"], 1500)
        self.assertEqual(found, [])

    def test_chinese_messages_preserve_evidence_and_issue_codes(self):
        text = (
            "not timed\n\n"
            "00:00:03,000 --> 00:00:02,000\ninvalid\n\n"
            "00:00:01,000 --> 00:00:01,500\nPRIVATE\n\n"
            "00:00:00,000 --> 00:00:01,200\n<i></i>"
        )
        options = dict(duration=1.25, max_columns=6)
        en_meta, en = self.scan(text, **options)
        zh_meta, zh = self.scan(text, language="zh", **options)
        self.assertEqual(en_meta, zh_meta)
        self.assertEqual(len(zh), 8)
        for original, translated in zip(en, zh):
            for key in ("code", "start", "end", "severity", "cue"):
                self.assertEqual(translated[key], original[key])
            for key in ("message", "hint"):
                self.assertRegex(translated[key], "[一-鿿]")
        rendered = json.dumps(zh, ensure_ascii=False)
        self.assertNotIn("PRIVATE", rendered)
        self.assertIn("14.0 个字符", rendered)
        self.assertIn("7 列", rendered)
        self.assertIn("0.250 秒", rendered)
        self.assertIn("2.000 秒", rendered)
        _, empty = self.scan("", language="zh")
        self.assertIn("文件为空", empty[0]["message"])
