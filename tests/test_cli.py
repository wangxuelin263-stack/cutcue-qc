"""Public CLI contract: safe paths, stable JSON and severity gates."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cutcue import __version__
from cutcue.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.srt = self.root / "短片 example.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nSecret words!\n",
                            encoding="utf-8")

    def invoke(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(map(str, argv)))
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_srt_alone_is_offline_and_json_is_clean(self):
        with patch("cutcue.cli.inspect_media", side_effect=AssertionError):
            status, text, error = self.invoke("--srt", self.srt, "--json", "-")
        data = json.loads(text)
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(data["version"], __version__)
        self.assertIsNone(data["media"])
        self.assertEqual(data["subtitles"], {"filename": self.srt.name, "cue_count": 1})
        self.assertEqual(data["issues"], [])
        self.assertNotIn(str(self.root), text)
        self.assertNotIn("Secret", text)

    def test_severity_gate_and_reports(self):
        html, data = self.root / "a/b.html", self.root / "a/b.json"
        args = ["--srt", self.srt, "--max-cps", "5", "--lang", "zh"]
        self.assertEqual(self.invoke(*args, "--fail-on", "error")[0], 0)
        status, _, _ = self.invoke(*args, "--fail-on", "warning", "--html", html, "--json", data)
        self.assertEqual(status, 1)
        self.assertIn("质检报告", html.read_text(encoding="utf-8"))
        self.assertNotIn("Secret", html.read_text(encoding="utf-8"))
        report = json.loads(data.read_text(encoding="utf-8"))
        self.assertEqual(report["issues"][0]["code"], "subtitle_speed")
        self.assertEqual(report["settings"]["max_cps"], 5)

    def test_media_duration_and_errors(self):
        meta = {"duration": 0.5, "width": 120, "height": 120, "fps": 24, "has_audio": False}
        video = self.root / "video.mp4"
        video.touch()
        with patch("cutcue.cli.inspect_media", return_value=(meta, [])):
            status, text, _ = self.invoke(video, "--srt", self.srt, "--json", "-", "--fail-on", "error")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(text)["issues"][0]["code"], "subtitle_bounds")

    def test_safety_existing_and_colliding_targets(self):
        original = self.srt.read_bytes()
        html = self.root / "new.html"
        for a, b in ((html, self.srt), (self.srt, html), (html, html)):
            status, _, _ = self.invoke("--srt", self.srt, "--html", a, "--json", b)
            self.assertEqual(status, 2)
            self.assertEqual(self.srt.read_bytes(), original)
            self.assertFalse(html.exists())

    def test_missing_files_and_invalid_arguments(self):
        for args in [[], ["missing.mp4"], ["--srt", self.root], ["--srt", self.srt, "--freeze", "nan"],
                     ["--srt", self.srt, "--max-columns", 0], ["--srt", self.srt, "--max-cps", -1]]:
            with self.subTest(args=args):
                status, _, error = self.invoke(*args)
                self.assertEqual(status, 2)
                self.assertNotIn("Traceback", error)


if __name__ == "__main__":
    unittest.main()
