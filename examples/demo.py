"""Build an eight-second synthetic test clip, then run the same CLI as users."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument("--lang", choices=("zh", "en"), default="en")
    args = parser.parse_args()
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    video, report, result = [folder / f"demo.{ext}" for ext in ("mp4", "html", "json")]
    if any(p.exists() for p in (video, report, result)):
        parser.error("demo outputs already exist. Pass --out with a fresh directory.")
    pattern = (
        "testsrc2=s=360x640:r=30:d=8,"
        "drawbox=color=black:t=fill:enable='between(n,30,44)',"
        "drawbox=color=0x155e60:t=fill:enable='between(n,135,209)'"
    )
    tone = r"aevalsrc=0.04*sin(2*PI*330*t)*not(between(t\,2.5\,3.7)):s=48000:d=8"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-n", "-nostdin",
        "-f", "lavfi", "-i", pattern, "-f", "lavfi", "-i", tone,
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-movflags", "+faststart", str(video),
    ], check=True, timeout=90)
    subprocess.run([
        sys.executable, "-m", "cutcue", str(video),
        "--srt", str(ROOT / "examples" / "review.srt"), "--lang", args.lang,
        "--html", str(report), "--json", str(result),
    ], cwd=ROOT, check=True, timeout=90)
    data = json.loads(result.read_text(encoding="utf-8"))
    required = {"black", "silence", "freeze", "subtitle_bounds",
                "subtitle_speed", "subtitle_overlap"}
    missing = required - {row["code"] for row in data["issues"]}
    if missing:
        raise SystemExit("Demo did not detect: " + ", ".join(sorted(missing)))
    print("打开 demo.html，选择同一目录的 demo.mp4。" if args.lang == "zh"
          else "Open demo.html and choose demo.mp4 from the same folder.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, OSError) as error:
        raise SystemExit(f"Demo failed. Check FFmpeg with libx264 and AAC support. {error}")
