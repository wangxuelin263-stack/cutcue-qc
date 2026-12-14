"""Checks for the portable HTML report, without a browser dependency."""

import base64
import hashlib
import unittest

from cutcue.report import render_html


def issue(start=1.25, severity="warning"):
    return dict(code="silence", severity=severity, start=start, end=start+1,
                message="Check silence.", hint="Listen here.")


def example(*issues):
    return dict(version="0.1.0",
                media=dict(filename="demo.mp4", duration=5, fps=25, width=900,
                           height=1600, has_audio=True),
                subtitles=dict(filename="track.srt", cue_count=1),
                issues=list(issues), settings={"max_cps": 12})


class ReportTests(unittest.TestCase):
    def test_offline_and_chronological(self):
        report = example(issue(2.5), issue(0, "error"))
        html = render_html(report)
        self.assertIn("900 × 1600", html)
        self.assertIn("track.srt", html)
        self.assertIn("Audio present", html)
        self.assertIn("Check silence.", html)
        self.assertIn("Listen here.", html)
        self.assertLess(html.index('data-at="0.000"'), html.index('data-at="2.500"'))
        self.assertEqual(report["issues"][0]["start"], 2.5)
        self.assertNotIn("https:", html)
        self.assertIn("default-src 'none'", html)
        script = html.split("<script>")[1].split("</script>")[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)

    def test_empty_report_and_no_audio(self):
        report = example()
        report["media"]["has_audio"] = False
        report["subtitles"] = None
        html = render_html(report)
        self.assertIn("No findings", html)
        self.assertIn("No audio", html)
        self.assertNotIn("data-at=", html)

    def test_srt_only_and_long_times(self):
        report = example(dict(issue(3601.234), cue=10))
        report["media"] = None
        html = render_html(report)
        self.assertIn("Subtitles only", html)
        self.assertIn("01:00:01.234", html)
        self.assertIn("cue 10", html)

    def test_html_escaping_and_basename(self):
        attack = '"><script>alert(1)</script>'
        report = example(dict(issue(), severity=attack, message=attack, hint=attack,
                              code=attack, cue=attack))
        report["version"] = attack
        report["media"]["filename"] = '/private/<b>.mp4'
        report["subtitles"]["filename"] = r'C:\private\<b>.srt'
        report["settings"] = {attack: attack}
        html = render_html(report)
        self.assertEqual(html.count("<script>"), 1)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;b&gt;.mp4", html)
        self.assertIn("&lt;b&gt;.srt", html)
        self.assertNotIn("private", html)
        self.assertNotIn(attack, html)

    def test_zero_time_and_many_findings(self):
        report = example(*[dict(issue(0), end=0) for _ in range(500)])
        report["media"] = None
        html = render_html(report)
        self.assertEqual(html.count('href="#item-'), 500)
        self.assertEqual(html.count('id="item-'), 500)
        self.assertIn('href="#item-499"', html)

    def test_chinese_report(self):
        report = example(issue())
        report["language"] = "zh"
        html = render_html(report)
        self.assertIn('lang="zh-Hans"', html)
        self.assertIn("共 1 项", html)
        self.assertIn("预览本地视频", html)
        self.assertIn("每秒最多字符数", html)
        self.assertIn("提醒", html)
        report["issues"] = []
        self.assertIn("未发现异常", render_html(report))
