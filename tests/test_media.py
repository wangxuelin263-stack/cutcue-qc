"""Media checks against tiny synthetic videos; no fixture files required."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cutcue.media import _check_audio_coverage, inspect_media


class InputTests(unittest.TestCase):
    def test_invalid_thresholds(self):
        for threshold in (0, -0.5, float("nan"), float("inf")):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                inspect_media(Path("unused"), freeze_seconds=threshold)

    def test_missing_video(self):
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            inspect_media(Path(temp) / "missing.mkv")

    @patch("cutcue.media.subprocess.run", side_effect=FileNotFoundError)
    def test_missing_probe(self, _):
        with self.assertRaisesRegex(RuntimeError, "ffprobe"):
            inspect_media(Path(__file__))

    def test_unknown_track_timing_does_not_imply_a_gap(self):
        complete = {"start_time": "2", "duration": "1"}
        for video, audio, origin in (
            (complete, {"duration": "1"}, 2),
            ({"start_time": "2"}, complete, 2),
            (complete, {"start_time": "2"}, 2),
            (complete, complete, None),
        ):
            with self.subTest(video=video, audio=audio, origin=origin):
                spans = {"audio_head_gap": [], "audio_tail_gap": []}
                _check_audio_coverage(spans, video, audio, origin, 4)
                self.assertFalse(any(spans.values()))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "-cut 02 测试.mkv"

    def render(self, video, audio=None, *, audio_offset=0):
        args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", video]
        if audio:
            if audio_offset:
                args += ["-itsoffset", str(audio_offset)]
            args += ["-f", "lavfi", "-i", audio, "-c:a", "pcm_s16le"]
        subprocess.run([*args, "-c:v", "ffv1", str(self.path)], check=True, timeout=30)

    def test_black_silence_and_peak_runs(self):
        self.render(
            "testsrc2=s=64x64:r=10:d=3,drawbox=color=black:t=fill:enable='between(n,10,19)'",
            r"aevalsrc=if(lt(t\,1)\,sin(2*PI*440*t)\,0):s=8000:d=3",
        )
        meta, issues = inspect_media(self.path)
        self.assertTrue(meta["has_audio"])
        self.assertEqual((meta["width"], meta["height"], meta["fps"]), (64, 64, 10))
        self.assertAlmostEqual(meta["duration"], 3)
        spans = {i["code"]: (i["start"], i["end"]) for i in issues}
        self.assertEqual(spans, {"black": (1, 2), "silence": (1, 3), "near_clip": (0, 1)})
        self.assertEqual(len(issues), 3)
        _, fewer = inspect_media(self.path, black_seconds=1.1, silence_seconds=2.1)
        self.assertEqual([i["code"] for i in fewer], ["near_clip"])

    def test_freeze_at_end_and_missing_audio(self):
        self.render("color=red:s=64x64:r=10:d=3")
        meta, issues = inspect_media(self.path)
        self.assertFalse(meta["has_audio"])
        self.assertEqual({i["code"] for i in issues}, {"freeze", "no_audio"})
        for i in issues:
            self.assertEqual((i["start"], i["end"]), (0, 3))

    def test_end_of_file_threshold_and_chinese_messages(self):
        self.render("color=black:s=64x64:r=10:d=2", "anullsrc=r=8000:cl=mono:d=2")
        _, issues = inspect_media(self.path, black_seconds=2, language="zh")
        self.assertEqual({i["code"] for i in issues}, {"black", "freeze", "silence"})
        for i in issues:
            self.assertEqual((i["start"], i["end"]), (0, 2))
            self.assertIn("。", i["message"])
            self.assertIn("。", i["hint"])

    def test_zero_findings(self):
        self.render("testsrc2=s=64x64:r=10:d=3", "sine=frequency=300:duration=3")
        self.assertEqual(inspect_media(self.path)[1], [])

    def test_delayed_audio_keeps_its_offset(self):
        self.render("testsrc2=s=64x64:r=10:d=3", "anullsrc=r=8000:cl=mono:d=2", audio_offset=0.4)
        _, issues = inspect_media(self.path)
        self.assertEqual([i["code"] for i in issues], ["silence"])
        self.assertAlmostEqual(issues[0]["start"], 0.4, places=2)
        self.assertAlmostEqual(issues[0]["end"], 2.4, places=2)

    def test_short_aac_track(self):
        self.path = self.path.with_suffix(".mp4")
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x64:r=30:d=4",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
            "-c:v", "mpeg4", "-c:a", "aac", str(self.path),
        ], check=True, timeout=30)
        _, issues = inspect_media(self.path)
        self.assertEqual([i["code"] for i in issues], ["audio_tail_gap"])
        self.assertAlmostEqual(issues[0]["start"], 1, delta=0.03)
        self.assertAlmostEqual(issues[0]["end"], 4, places=2)
        self.assertEqual(inspect_media(self.path, silence_seconds=3.1)[1], [])

    def test_track_gaps_and_quiet_samples_are_distinct(self):
        self.path = self.path.with_suffix(".mov")
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x64:r=10:d=4",
            "-itsoffset", "1", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=2",
            "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(self.path),
        ], check=True, timeout=30)
        _, issues = inspect_media(self.path, silence_seconds=1, language="zh")
        self.assertEqual([(i["code"], i["start"], i["end"]) for i in issues], [
            ("audio_head_gap", 0, 1), ("silence", 1, 3), ("audio_tail_gap", 3, 4),
        ])
        for i in issues:
            self.assertIn("。", i["message"])
            self.assertIn("。", i["hint"])
        _, fewer = inspect_media(self.path, silence_seconds=1.1)
        self.assertEqual([i["code"] for i in fewer], ["silence"])

    def test_disallow_playlist(self):
        self.render("testsrc2=s=64x64:r=10:d=1")
        playlist = self.path.with_name("list.mkv")
        playlist.write_text(f"ffconcat version 1.0\nfile '{self.path.name}'\n", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            inspect_media(playlist)

    def test_malformed_input(self):
        self.path.write_bytes(b"broken")
        with self.assertRaises(RuntimeError):
            inspect_media(self.path)


if __name__ == "__main__":
    unittest.main()
