"""Command-line interface and stable machine-readable report assembly."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from . import __version__
from .captions import inspect_srt
from .media import inspect_media
from .report import render_html


def _seconds(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite number")
    return number


def _parser():
    parser = argparse.ArgumentParser(
        prog="cutcue", description="Review a local video, an SRT, or both.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"CutCue QC {__version__}")
    parser.add_argument("video", nargs="?", type=Path, help="local video file")
    parser.add_argument("--srt", type=Path, help="UTF-8 SubRip file")
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="report language")
    parser.add_argument("--silence", type=_seconds, default=0.8, help="minimum quiet or uncovered audio seconds")
    parser.add_argument("--black", type=_seconds, default=0.3, help="minimum near-black seconds")
    parser.add_argument("--freeze", type=_seconds, default=2.0, help="minimum still seconds")
    parser.add_argument("--max-cps", type=_seconds, default=12.0, help="characters per second")
    parser.add_argument("--max-columns", type=int, default=38, help="columns per subtitle line")
    parser.add_argument("--html", type=Path, help="new offline HTML report path")
    parser.add_argument("--json", metavar="PATH", help="new JSON report path or - for stdout")
    parser.add_argument("--fail-on", choices=("none", "error", "warning"), default="none",
                        help="minimum severity that should return status 1")
    return parser


def _scan(args):
    settings = {
        "silence_seconds": args.silence, "black_seconds": args.black,
        "freeze_seconds": args.freeze, "max_cps": args.max_cps,
        "max_columns": args.max_columns,
    }
    media = subtitles = None
    issues = []
    if args.video:
        media, found = inspect_media(
            args.video, language=args.lang, silence_seconds=args.silence,
            black_seconds=args.black, freeze_seconds=args.freeze,
        )
        media["filename"] = args.video.name
        issues.extend(found)
    if args.srt:
        subtitles, found = inspect_srt(
            args.srt, duration=media["duration"] if media else None,
            language=args.lang, max_cps=args.max_cps, max_columns=args.max_columns,
        )
        subtitles["filename"] = args.srt.name
        issues.extend(found)
    issues.sort(key=lambda x: (x["start"], x["end"], x["code"]))
    return {
        "version": __version__, "language": args.lang, "media": media,
        "subtitles": subtitles, "settings": settings, "issues": issues,
    }


def _write_new(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def _summary(report):
    issues = report["issues"]
    zh = report["language"] == "zh"
    errors = sum(i["severity"] == "error" for i in issues)
    if zh:
        print(f"CutCue QC · 共 {len(issues)} 项，其中 {errors} 项错误")
    else:
        print(f"CutCue QC · {len(issues)} finding(s), {errors} error(s)")
    for item in issues[:20]:
        print(f"{item['start']:8.3f}–{item['end']:.3f}s  {item['code']}  {item['message']}")
    if len(issues) > 20:
        print("仅显示前 20 项，使用 --html 或 --json 查看全部。" if zh else
              "Showing the first 20 findings. Use --html or --json for the full list.")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not (args.video or args.srt):
        parser.error("provide VIDEO, --srt FILE, or both")
    if args.max_columns < 1:
        parser.error("--max-columns must be positive")
    try:
        paths = [p for p in (args.video, args.srt) if p]
        for path in paths:
            if not path.is_file():
                raise ValueError(f"Expected a local file: {path}")
        outputs = [args.html] if args.html else []
        if args.json and args.json != "-":
            outputs.append(Path(args.json))
        for path in outputs:
            if path.exists() or path.is_symlink():
                raise ValueError(f"Refusing to overwrite {path}. Choose a new report path.")
        if len({path.resolve() for path in outputs}) != len(outputs):
            raise ValueError("HTML and JSON need different output paths.")
        report = _scan(args)
        if args.html:
            _write_new(args.html, render_html(report))
        if args.json:
            payload = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
            if args.json == "-":
                print(payload)
            else:
                _write_new(Path(args.json), payload + "\n")
        if args.json != "-":
            _summary(report)
            for path in outputs:
                print(f"  → {path}")
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"cutcue: {exc}", file=sys.stderr)
        return 2
    failed = any(
        item["severity"] == "error" or
        (args.fail_on == "warning" and item["severity"] == "warning")
        for item in report["issues"]
    )
    return int(args.fail_on != "none" and failed)
