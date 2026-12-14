"""SRT timing and readability checks. No caption text is retained in reports."""

from __future__ import annotations

import html
import math
from pathlib import Path
import re
import unicodedata

_STAMP = r"([0-9]{1,6}):([0-5][0-9]):([0-5][0-9])[,.]([0-9]{3})"
_TIMING = re.compile(rf"{_STAMP}\s*-->\s*{_STAMP}(?:\s+[XY][12]:[0-9]+)*")
_MARKUP = re.compile(r"</?(?:b|i|u|s|font)\b[^<>]*>|\{\\[^{}]*\}", re.I)
_BREAK = re.compile(r"<br\s*/?>", re.I)


_MESSAGES = {
    "en": {
        "syntax": (
            "Unreadable SRT block starting on line {line}.",
            "Use HH:MM:SS,mmm --> HH:MM:SS,mmm after an optional number.",
        ),
        "timing": (
            "Cue {cue} ends at or before its start ({finish:.3f} s).",
            "Set an end time later than the start.",
        ),
        "order": (
            "Cue {cue} starts before the previous cue.",
            "Verify the timing and sort cues by start time.",
        ),
        "bounds": (
            "Cue {cue} extends beyond the video by {overrun:.3f} s.",
            "Check the edit offset or trim the cue to the video.",
        ),
        "empty": ("Cue {cue} has no visible text.", "Add text or remove the empty cue."),
        "speed": (
            "Cue {cue} needs {cps:.1f} characters/s (limit {limit:g}).",
            "Shorten the text or extend the cue without creating overlap.",
        ),
        "width": (
            "Cue {cue} reaches {width} columns (limit {limit}).",
            "Wrap the line or shorten the caption.",
        ),
        "empty_file": ("Empty SRT file.", "Export at least one cue."),
        "overlap": (
            "Cues {owner} and {cue} overlap.",
            "Adjust cue boundaries unless simultaneous captions are intentional.",
        ),
    },
    "zh": {
        "syntax": (
            "无法解析从第 {line} 行开始的 SRT 字幕。",
            "检查时间码格式 HH:MM:SS,mmm --> HH:MM:SS,mmm。序号可省略。",
        ),
        "timing": (
            "第 {cue} 条字幕的结束时间（{finish:.3f} 秒）不晚于开始时间。",
            "将结束时间设在开始时间之后。",
        ),
        "order": (
            "第 {cue} 条字幕比上一条更早出现。",
            "核对时间码，按开始时间重新排序。",
        ),
        "bounds": (
            "第 {cue} 条字幕超出视频时长 {overrun:.3f} 秒。",
            "检查字幕是否整体偏移，或将结束时间提前到片尾。",
        ),
        "empty": ("第 {cue} 条字幕没有可见文字。", "补上文字或删除这条空字幕。"),
        "speed": (
            "第 {cue} 条字幕每秒需读 {cps:.1f} 个字符，超过上限 {limit:g}。",
            "精简文字或延长显示时间，避免与下一条重叠。",
        ),
        "width": (
            "第 {cue} 条字幕最长一行占 {width} 列，超过上限 {limit} 列。",
            "在合适的停顿处换行或精简文字。",
        ),
        "empty_file": ("SRT 文件为空。", "请至少导出一条字幕。"),
        "overlap": (
            "第 {owner} 条与第 {cue} 条字幕的显示时间重叠。",
            "如果无需同时显示，请调整两条字幕的起止时间。",
        ),
    },
}


def _seconds(parts: tuple[str, ...]) -> float:
    h, m, s, ms = map(int, parts)
    return h * 3600 + m * 60 + s + ms / 1000


def _blocks(lines):
    """Stream (file line number, block), recovering from missing blank lines."""
    block = []
    start = 1
    for line_no, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            if block:
                yield start, block
                block = []
            continue
        if _TIMING.fullmatch(line) and block and not (len(block) == 1 and block[0].isdigit()):
            # An adjacent numeric line is likely the next sequence number.
            boundary = int(block[-1].isdigit())
            yield start, block[:len(block) - boundary]
            start = line_no - boundary
            block = block[len(block) - boundary:]
        if not block:
            start = line_no
        block.append(line)
    if block:
        yield start, block


def _measure(lines: list[str]) -> tuple[int, int]:
    """Approximate visible characters and widest line. No font shaping."""
    count = widest = 0
    for raw in lines:
        plain = html.unescape(_MARKUP.sub("", _BREAK.sub("\n", raw)))
        for line in unicodedata.normalize("NFC", plain).splitlines():
            width = 0
            for char in line.strip().expandtabs(4):
                if unicodedata.category(char) in {"Mn", "Me", "Cf", "Cc"}:
                    continue
                width += 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
                count += not char.isspace()
            widest = max(widest, width)
    return count, widest


def inspect_srt(
    path: Path,
    *,
    duration: float | None = None,
    max_cps: float = 12.0,
    max_columns: int = 38,
    language: str = "en",
) -> tuple[dict, list[dict]]:
    """Check UTF-8 SRT, accepting optional sequence numbers and comma/dot milliseconds.

    Cue numbers in findings are 1-based file order. cue_count includes all
    positive time ranges. Speed counts non-space characters, not display cells.
    Width is a Unicode heuristic, so check emoji and styled captions visually.
    """
    zh = language == "zh"
    messages = _MESSAGES["zh" if zh else "en"]
    if duration is not None and (not math.isfinite(duration) or duration < 0):
        raise ValueError("时长必须是非负有限数。" if zh else "duration must be a non-negative finite number.")
    if not math.isfinite(max_cps) or max_cps <= 0 or not isinstance(max_columns, int) or max_columns < 1:
        raise ValueError("阅读速度和每行列数上限必须是正的有限数。" if zh else
                         "max_cps and max_columns must be positive finite limits.")

    issues = []
    ranges = []

    def flag(code, severity, cue, start, end, **values):
        template, hint = messages[code]
        message = template.format(cue=cue, **values)
        if code == "empty_file":
            code = "syntax"
        issues.append({
            "code": f"subtitle_{code}", "severity": severity, "cue": cue,
            "start": start, "end": end, "message": message, "hint": hint,
        })

    try:
        with Path(path).open(encoding="utf-8-sig") as stream:
            for cue, (line, block) in enumerate(_blocks(stream), 1):
                offset = int(block[0].isdigit())
                match = _TIMING.fullmatch(block[offset]) if len(block) > offset else None
                if not match:
                    flag("syntax", "error", cue, 0.0, 0.0, line=line)
                    continue
                start, end = _seconds(match.groups()[:4]), _seconds(match.groups()[4:])
                if end <= start:
                    flag("timing", "error", cue, start, start, finish=end)
                    continue
                if ranges and start < ranges[-1][0]:
                    flag("order", "warning", cue, start, end)
                ranges.append((start, end, cue))
                if duration is not None and end > duration + 0.001:
                    flag("bounds", "error", cue, start, end, overrun=end - duration)
                chars, width = _measure(block[offset + 1:])
                if not chars:
                    flag("empty", "error", cue, start, end)
                cps = chars / (end - start)
                if cps > max_cps + 1e-8:
                    flag("speed", "warning", cue, start, end, cps=cps, limit=max_cps)
                if width > max_columns:
                    flag("width", "warning", cue, start, end, width=width, limit=max_columns)
    except UnicodeDecodeError:
        raise ValueError("请将 SRT 字幕转为 UTF-8 编码后重试。" if zh else
                         "SRT must be UTF-8. Convert the subtitle file and retry.") from None

    if not ranges and not issues:
        flag("empty_file", "error", 1, 0.0, 0.0)

    # Keep the farthest end to catch nested cues without reporting every pair.
    latest_end, owner = -1.0, None
    for start, end, cue in sorted(ranges, key=lambda row: row[0]):
        if start < latest_end:
            flag("overlap", "warning", cue, start, min(end, latest_end), owner=owner)
        if end > latest_end:
            latest_end, owner = end, cue
    issues.sort(key=lambda item: (item["start"], item["cue"]))
    return {"cue_count": len(ranges)}, issues
