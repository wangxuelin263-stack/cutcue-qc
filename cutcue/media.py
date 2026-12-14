"""Flag review points in a local video, using a single FFmpeg decode pass."""

from __future__ import annotations

import json
import math
import re
import subprocess
from fractions import Fraction
from pathlib import Path

# Deny network protocols and avoid demuxers that interpret input as a playlist.
_INPUT_OPTIONS = [
    "-protocol_whitelist", "file",
    "-format_whitelist", "mov,matroska,avi,flv,mpeg,mpegts",
]
_MESSAGES = {
    "black": (
        "At least 98% of the picture is near black.",
        "Check the cut for a missing shot or an intentional fade.",
    ),
    "freeze": (
        "The picture barely changes.",
        "Check for a stalled frame. A title card or slide may be intentional.",
    ),
    "silence": (
        "All audio channels are quiet (below -45 dB).",
        "Listen for a dropped line or an intentional pause.",
    ),
    "audio_head_gap": (
        "The audio track starts after the picture begins.",
        "Check the first line of narration and the audio track's position on the timeline.",
    ),
    "audio_tail_gap": (
        "The audio track ends before the picture does.",
        "Check the last line of narration and the audio export range.",
    ),
    "near_clip": (
        "A decoded sample peak exceeds -0.1 dBFS.",
        "Listen for distortion and check headroom. A high peak alone does not prove clipping.",
    ),
    "no_audio": (
        "No audio stream was found.",
        "Confirm that the export should be silent.",
    ),
}
_ZH_MESSAGES = {
    "black": (
        "画面中至少 98% 的像素接近黑色。",
        "检查剪辑点是否缺少素材，或确认这里需要淡入淡出。",
    ),
    "freeze": (
        "画面几乎没有变化。",
        "检查画面是否卡住。如果是标题卡或幻灯片，请确认停留时长。",
    ),
    "silence": (
        "所有声道的电平均低于 -45 dB。",
        "回听这段，确认旁白是否缺失，或是否需要保留停顿。",
    ),
    "audio_head_gap": (
        "音轨晚于画面开始，片头有一段没有音轨。",
        "检查第一句旁白是否完整，以及音轨起点是否对齐。",
    ),
    "audio_tail_gap": (
        "音轨早于画面结束，片尾有一段没有音轨。",
        "检查最后一句旁白是否完整，以及音频导出范围是否覆盖片尾。",
    ),
    "near_clip": (
        "解码后的音频采样峰值超过 -0.1 dBFS。",
        "回听是否有失真并检查音量余量。仅凭峰值偏高无法判定发生了削波。",
    ),
    "no_audio": (
        "未检测到音轨。",
        "确认是否有意导出无声视频。",
    ),
}


def _run(tool: str, args: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            [tool, *args], stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"Cannot run {tool}. Install FFmpeg and check PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{tool} exceeded the {timeout}s time limit.") from exc
    if result.returncode:
        detail = result.stderr.strip()[-500:]
        raise RuntimeError(f"{tool} failed on this input. {detail}")
    return result


def _probe(path: Path) -> tuple[dict, dict, dict | None, float, float | None]:
    entries = (
        "stream=index,codec_type,width,height,sample_rate,avg_frame_rate,"
        "r_frame_rate,start_time,duration:stream_disposition=attached_pic:"
        "format=duration,start_time"
    )
    probe = _run("ffprobe", [
        "-v", "error", "-show_entries", entries, "-of", "json", *_INPUT_OPTIONS, str(path)
    ], 60)
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError("A video stream with valid dimensions is required.")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    container = data.get("format", {})
    duration = float(container.get("duration", video.get("duration", 0)))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Cannot determine the clip duration.")
    origin = float(container.get("start_time", 0))
    offset = float(video.get("start_time", origin)) - origin
    video_end = min(duration, offset + float(video.get("duration", duration)))
    fps = 0.0
    for name in ("avg_frame_rate", "r_frame_rate"):
        try:
            fps = float(Fraction(video[name]))
            if fps > 0:
                break
        except (KeyError, ValueError, ZeroDivisionError):
            continue
    metadata = {
        "duration": duration, "width": video["width"], "height": video["height"],
        "fps": round(fps, 3), "has_audio": audio is not None,
    }
    return metadata, video, audio, video_end, origin if "start_time" in container else None


def _check_audio_coverage(spans: dict, video: dict, audio: dict,
                          origin: float | None, video_end: float) -> None:
    """silencedetect only sees decoded samples. Check the track edges separately."""
    if origin is None or "start_time" not in video or "start_time" not in audio:
        return
    video_start = float(video["start_time"]) - origin
    audio_start = float(audio["start_time"]) - origin
    if not all(map(math.isfinite, (video_start, audio_start, video_end))):
        return
    if audio_start > video_start:
        spans["audio_head_gap"].append((video_start, min(audio_start, video_end)))

    # A container duration cannot establish where either stream ends.
    video_duration = float(video.get("duration", 0))
    audio_duration = float(audio.get("duration", 0))
    if not all(math.isfinite(d) and d > 0 for d in (video_duration, audio_duration)):
        return
    audio_end = audio_start + audio_duration
    if audio_end < video_end:
        spans["audio_tail_gap"].append((max(audio_end, video_start), video_end))

    # Codec padding or a partial last peak window may extend past the track.
    for code in ("silence", "near_clip"):
        spans[code] = [(max(start, audio_start), min(end, audio_end))
                       for start, end in spans[code]]


def _intervals(log: str, video_end: float, window: float):
    """Parse detector logs on the shared playback timeline, in seconds."""
    spans = {code: [] for code in _MESSAGES}
    opened = {}
    for line in log.splitlines():
        # Ignore user-provided container tags and filenames in the FFmpeg log.
        if not line.startswith("["):
            continue
        if "freezedetect" in line or "silencedetect" in line or "lavfi.black_" in line:
            event = re.search(r"(freeze|silence|black)_(start|end)[:=]\s*(\S+)", line)
            if event:
                kind, edge, stamp = event.groups()
                if edge == "start":
                    opened[kind] = float(stamp)
                elif kind in opened:
                    spans[kind].append((opened.pop(kind), float(stamp)))
        elif "ametadata" in line:
            # Only windows passing the peak threshold produce a metadata frame.
            frame = re.search(r"pts_time:\s*(\S+)", line)
            if frame and frame[1] != "NOPTS":
                start = float(frame[1])
                peaks = spans["near_clip"]
                if peaks and start <= peaks[-1][1] + 0.002:
                    start_of_run, _ = peaks.pop()
                else:
                    start_of_run = start
                peaks.append((start_of_run, start + window))
    # No transition out is emitted when a black or frozen shot reaches EOF.
    for kind in ("freeze", "black"):
        if kind in opened:
            spans[kind].append((opened[kind], video_end))
    return spans


def inspect_media(
    path: Path, *, silence_seconds: float = 0.8, black_seconds: float = 0.3,
    freeze_seconds: float = 2.0, language: str = "en",
) -> tuple[dict, list[dict]]:
    """Inspect the first regular video and first audio stream. Files stay local."""
    thresholds = {
        "silence": silence_seconds, "audio_head_gap": silence_seconds,
        "audio_tail_gap": silence_seconds, "black": black_seconds, "freeze": freeze_seconds,
    }
    if any(not math.isfinite(t) or t <= 0 for t in thresholds.values()):
        raise ValueError("Detection thresholds must be finite positive seconds.")
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"Expected a local video file: {path.name}")
    meta, video, audio, video_end, origin = _probe(path)
    # Include the final frame of still shots, then apply the exact duration
    # threshold after pairing transitions. FFmpeg emits frame *start* times.
    frame_seconds = 1 / meta["fps"] if meta["fps"] else 0
    freeze_trigger = max(0.000001, freeze_seconds - frame_seconds)
    video_filters = (
        "blackdetect=d=0,metadata=mode=print:key=lavfi.black_start,"
        "metadata=mode=print:key=lavfi.black_end,"
        f"freezedetect=d={freeze_trigger:.6f}"
    )
    args = [
        "-hide_banner", "-nostats", "-nostdin", "-xerror", *_INPUT_OPTIONS, "-i", str(path),
        "-map", f"0:{video['index']}", "-vf", video_filters,
    ]
    window = 0.1
    if audio:
        rate = int(audio.get("sample_rate", 0))
        if rate <= 0:
            raise ValueError("The audio sample rate is invalid.")
        samples = max(1, round(rate * window))
        window = samples / rate
        audio_filters = (
            f"silencedetect=n=-45dB:d={silence_seconds:.6f},"
            f"asetnsamples=n={samples}:p=0,"
            "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,"
            "ametadata=mode=print:key=lavfi.astats.Overall.Peak_level:value=-0.1:function=greater"
        )
        args.extend(["-map", f"0:{audio['index']}", "-af", audio_filters])
    log = _run("ffmpeg", [*args, "-f", "null", "-"], 1800).stderr
    spans = _intervals(log, video_end, window)
    if audio is None:
        spans["no_audio"].append((0.0, meta["duration"]))
    else:
        _check_audio_coverage(spans, video, audio, origin, video_end)

    issues = []
    messages = _ZH_MESSAGES if language == "zh" else _MESSAGES
    for code, intervals in spans.items():
        message, hint = messages[code]
        for start, end in intervals:
            start, end = max(start, 0.0), min(end, meta["duration"])
            if end <= start or end - start + 1e-6 < thresholds.get(code, 0):
                continue
            issues.append({
                "code": code, "severity": "warning",
                "start": round(start, 3), "end": round(end, 3),
                "message": message, "hint": hint,
            })
    issues.sort(key=lambda issue: (issue["start"], issue["code"]))
    return meta, issues
