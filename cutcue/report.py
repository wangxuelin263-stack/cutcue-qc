"""Render a portable review sheet without embedding media or subtitle text."""

from __future__ import annotations

import base64
import hashlib
import math
from html import escape

_LEVELS = {"error": "Errors", "warning": "Warnings", "info": "Notes"}
_ZH = {
    "Review sheet": "质检报告", "Audio present": "有音轨", "No audio": "无音轨",
    "Subtitles only": "仅检查字幕", "Timeline": "时间轴", "Findings": "检查结果",
    "All": "全部", "Errors": "错误", "Warnings": "提醒", "Notes": "提示",
    "error": "错误", "warning": "提醒", "info": "提示", "cue": "字幕",
    "Seek to": "跳转到", "to": "至", "No findings": "未发现异常",
    "Filter by severity": "按严重程度筛选", "Find a check…": "搜索检查项…",
    "Search findings": "搜索检查结果", "Check settings": "检测参数",
    "Local preview": "本地预览", "Preview a local video": "预览本地视频",
    "Choose the matching video to jump to a timecode. Playback stays on this device.":
        "选择对应的原视频，点击时间码跳转复查。视频仅在本机播放。",
    "Play the full cut to check pacing, picture and sound by ear and eye.":
        "建议完整回看一遍，确认节奏、画面与声音。",
    "Automatic checks flag moments for review. Verify them against the original cut.":
        "自动检测只能标记疑点，请结合原片逐项复查。",
    "silence_seconds": "静音时长（秒）", "black_seconds": "黑屏时长（秒）",
    "freeze_seconds": "静帧时长（秒）", "max_cps": "每秒最多字符数",
    "max_columns": "每行最大显示宽度（列）",
}


def _text(value: object) -> str:
    return escape(str(value))


def _basename(value: object) -> str:
    return _text(str(value).replace("\\", "/").rsplit("/", 1)[-1])


def _seconds(value: object) -> float:
    try:
        seconds = float(value)
    except (ValueError, TypeError, OverflowError):
        return 0.0
    return max(0.0, seconds) if math.isfinite(seconds) else 0.0


def _timecode(seconds: float) -> str:
    minutes, ms = divmod(round(seconds * 1000), 60_000)
    hours, minutes = divmod(minutes, 60)
    prefix = f"{hours:02d}:" if hours else ""
    return f"{prefix}{minutes:02d}:{ms // 1000:02d}.{ms % 1000:03d}"


def _description(media: dict, subs: dict, ui, zh: bool) -> str:
    items = []
    if media:
        items.append(_timecode(_seconds(media.get("duration"))))
        if media.get("width") and media.get("height"):
            items.append(f'{media["width"]} × {media["height"]}')
        if media.get("fps"):
            items.append(f'{media["fps"]} fps')
        items.append(ui("Audio present" if media.get("has_audio") else "No audio"))
    else:
        items.append(ui("Subtitles only"))
    if subs:
        if media:
            items.append(str(subs.get("filename", "")).replace("\\", "/").rsplit("/", 1)[-1])
        count = subs.get("cue_count", 0)
        items.append(f"{count} 条字幕" if zh else f"{count} cue" + ("" if count == 1 else "s"))
    return " · ".join(map(_text, items))


def _findings(issues: list[dict], duration: float, ui, zh: bool) -> str:
    """Render a time-ordered list and one track per severity in the same order."""
    rows = []
    marks = {level: [] for level in _LEVELS}
    scale = duration or 1.0
    for n, issue in enumerate(sorted(issues, key=lambda i: _seconds(i.get("start")))):
        level = issue.get("severity")
        if level not in marks:
            level = "info"
        start = _seconds(issue.get("start"))
        end = max(start, _seconds(issue.get("end")))
        left = min(start / scale, 1.0) * 100
        width = min((end - start) / scale * 100, 100 - left)
        timestamp = _timecode(start)
        code = _text(issue["code"])
        cue = f' · {ui("cue")} {_text(issue["cue"])}' if issue.get("cue") is not None else ""
        marks[level].append(
            f'<a href="#item-{n}" tabindex="-1" title="{timestamp} · {code}" '
            f'style="left:{left:.5f}%;width:{width:.5f}%"></a>'
        )
        rows.append(f"""
        <li id="item-{n}" class="{level}" tabindex="-1">
          <div class="time"><button type="button" data-at="{start:.3f}" disabled
              aria-label="{ui('Seek to')} {timestamp}">{timestamp}</button>
            <small>{ui('to') + ' ' + _timecode(end) if end > start else ''}</small></div>
          <div><div class="tag"><strong>{ui(level)}</strong> {code}{cue}</div>
            <p>{_text(issue["message"])}</p>
            <small>{_text(issue.get("hint", ""))}</small></div>
        </li>""")

    if not rows:
        return f"""<section class="clear"><h2>{ui("No findings")}</h2>
        <p>{ui("Play the full cut to check pacing, picture and sound by ear and eye.")}</p></section>"""

    tracks = "".join(
        f'<div class="track {level}">{"".join(pins)}</div>'
        for level, pins in marks.items() if pins
    )
    filters = "".join(
        f'<button type="button" data-filter="{k}" aria-pressed="{str(k == "all").lower()}">'
        f'{ui(label)} <b>{len(rows) if k == "all" else len(marks[k])}</b></button>'
        for k, label in {"all": "All", **_LEVELS}.items()
    )
    count = f"共 {len(rows)} 项" if zh else f"{len(rows)} finding" + ("" if len(rows) == 1 else "s")
    return f"""
    <section aria-label="{ui('Findings')}">
      <div class="scale"><span>00:00.000</span>{ui('Timeline')}<span>{_timecode(duration)}</span></div>
      <div class="tracks" aria-hidden="true">{tracks}</div>
      <div class="filters js" role="group" aria-label="{ui('Filter by severity')}">
        {filters}
        <input type="search" placeholder="{ui('Find a check…')}" aria-label="{ui('Search findings')}">
      </div>
      <p id="count" role="status">{count}</p>
      <ol>{"".join(rows)}</ol>
    </section>"""


def render_html(report: dict) -> str:
    """Build a standalone HTML5 document from a CutCue QC report dictionary."""
    zh = report.get("language", "en") == "zh"

    def ui(label: str) -> str:
        return _ZH.get(label, label) if zh else label

    media = report.get("media") or {}
    subs = report.get("subtitles") or {}
    issues = report["issues"]
    title = _basename(media.get("filename") or subs.get("filename") or "Review")
    # Include overruns in the scale, even when they point past the end of the media.
    duration = max(
        [_seconds(media.get("duration"))]
        + [_seconds(i.get(key)) for i in issues for key in ("start", "end")]
    )
    settings = "".join(
        f"<dt>{_text(ui(key))}</dt><dd>{_text(value)}</dd>"
        for key, value in report.get("settings", {}).items()
    )
    controls = (
        f'<details><summary>{ui("Check settings")}</summary><dl>{settings}</dl></details>'
        if settings else ""
    )
    digest = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="{'zh-Hans' if zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src blob:;
  style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>{title} · CutCue QC</title>
<style>{_STYLE}</style>
</head>
<body>
<header><div class="wrap"><b><i></i>CutCue QC</b><span>{ui('Review sheet')} &nbsp; / &nbsp; v{_text(report["version"])}</span></div></header>
<main class="wrap">
  <h1>{title}</h1>
  <p class="meta">{_description(media, subs, ui, zh)}</p>
  <div class="layout">
    <aside class="js">
      <video hidden controls playsinline preload="metadata" aria-label="{ui('Local preview')}"></video>
      <label>{ui("Preview a local video")}<input type="file" accept="video/*"></label>
      <p id="status" role="status">{ui("Choose the matching video to jump to a timecode. Playback stays on this device.")}</p>
    </aside>
    {_findings(issues, duration, ui, zh)}
  </div>
  {controls}
  <footer>{ui("Automatic checks flag moments for review. Verify them against the original cut.")}</footer>
</main>
<script>{_SCRIPT}</script>
</body>
</html>
"""


_STYLE = """
* {box-sizing:border-box}
:root {--ink:#192d33;--muted:#50646b;--line:#d3ddd9;--mint:#78edc0}
body {margin:0;background:#f7f8f4;color:var(--ink);font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
.wrap {max-width:1160px;width:91%;margin:auto}
header {background:var(--ink);color:white}
header .wrap,.scale,.filters {display:flex;align-items:center;justify-content:space-between}
header .wrap {height:62px}
header b {letter-spacing:-.04em;font-size:20px}
i {display:inline-block;width:15px;height:15px;margin-right:10px;transform:skew(-20deg);
   border-inline:6px solid var(--mint)}
header span,.scale,.tag,#count {font:13px/1.5 ui-monospace,monospace}
header span {color:#c6ded6}
h1 {font-size:clamp(25px,4vw,42px);line-height:1.2;letter-spacing:-.04em;margin:36px 0 10px}
.meta,small,footer,#count,#status {color:var(--muted);font-size:14px}
.meta {margin:0 0 24px;font-variant-numeric:tabular-nums}
.error {--tone:#ad2645;--bar:#da3c58}
.warning {--tone:#8c5000;--bar:#e69521}
.info {--tone:#185c91;--bar:#3886be}
.scale {color:var(--muted);margin:0 0 7px}
.tracks {display:grid;gap:4px;margin-bottom:22px}
.track {height:12px;background:#e1e7e2;position:relative;overflow:hidden;border-radius:3px}
.track a {position:absolute;height:100%;min-width:4px;max-width:100%;background:var(--bar);
          margin-left:-2px;border-radius:2px}
.track a:hover {background:var(--ink)}
.layout {display:flex;align-items:flex-start;gap:32px}
section {flex:1;min-width:0}
aside {order:2;position:sticky;top:16px;width:30%;background:#e7eee8;padding:16px;border-radius:10px}
video {width:100%;max-height:48vh;border-radius:6px;background:var(--ink)}
label {display:block;font-weight:650}
label input {display:block;width:100%;margin-top:10px}
button,input::file-selector-button,summary {cursor:pointer}
button,input::file-selector-button,input[type=search] {color:var(--ink);background:white;
    font:600 14px/1.5 system-ui,sans-serif;border:1px solid var(--line);border-radius:6px;padding:7px 11px}
button[aria-pressed=true],input::file-selector-button {background:var(--ink);color:white}
button[aria-pressed=true] b {color:var(--mint)}
.filters {justify-content:flex-start;gap:5px;flex-wrap:wrap}
input[type=search] {flex:1;min-width:125px;max-width:100%;font-weight:400}
button:enabled:hover,input::file-selector-button:hover {background:#cbf8e5;color:var(--ink)}
button[aria-pressed=true]:hover b {color:var(--ink)}
:focus-visible {outline:3px solid #00735e;outline-offset:2px}
ol {padding:0;list-style:none;margin:0}
li {display:grid;grid-template-columns:115px minmax(0,1fr);padding:17px;gap:12px;
    background:white;border:1px solid var(--line);border-left:4px solid var(--bar);
    border-radius:6px;margin-bottom:9px;scroll-margin:12px}
li:target {box-shadow:0 0 0 3px var(--bar)}
.time button {font:600 15px/1.5 ui-monospace,monospace;padding:2px 0;color:#006151;
    border:0;text-decoration:underline}
.time button:disabled {cursor:default;color:inherit;text-decoration:none}
.time small {display:block;font:12px/1.7 ui-monospace,monospace}
.tag {color:var(--tone)}
.tag strong {text-transform:uppercase;margin-right:6px}
p {margin:6px 0 0}
summary {font-weight:600}
details,footer {border-top:1px solid var(--line);margin:24px 0;padding-top:16px}
dl {display:grid;grid-template-columns:minmax(0,1fr) 1fr;max-width:600px;font:14px/1.7 ui-monospace,monospace}
dd {margin:0}
.js,[hidden] {display:none}
.ready aside {display:block}
.ready .filters {display:flex}
@media (max-width:820px) {
  .layout {display:block}
  aside {position:static;width:100%;margin-bottom:18px}
  video {max-height:32vh}
  li {grid-template-columns:1fr;gap:4px;padding:12px}
  .time small {display:inline;margin-left:6px}
  header span,.scale {font-size:11px}
}
@media print {
  body {background:white}
  .layout {display:block}
  .ready .js,.tracks,.scale {display:none}
  li {break-inside:avoid}
}
"""


_SCRIPT = r"""
const zh = document.documentElement.lang.startsWith('zh');
const file = document.querySelector('input[type=file]');
const video = document.querySelector('video');
const statusLine = document.getElementById('status');
const times = document.querySelectorAll('[data-at]');
file.addEventListener('change', () => {
  if (!file.files.length) return;
  if (video.src) URL.revokeObjectURL(video.src);
  for (const t of times) t.disabled = true;
  video.src = URL.createObjectURL(file.files[0]);
  video.hidden = false;
  statusLine.textContent = zh ? '正在加载预览…' : 'Loading preview…';
});
video.addEventListener('loadedmetadata', () => {
  for (const t of times) t.disabled = false;
  statusLine.textContent = times.length
    ? (zh ? '点击开始时间查看对应画面。' : 'Select a start time to inspect the frame.')
    : (zh ? '预览已就绪。' : 'Preview ready.');
});
video.addEventListener('error', () => {
  for (const t of times) t.disabled = true;
  statusLine.textContent = zh ? '无法预览，请使用浏览器兼容的 MP4 文件。'
    : 'Cannot preview this file. Try a browser-compatible MP4.';
});
for (const t of times) t.addEventListener('click', () => {
  video.pause();
  const start = Number(t.dataset.at);
  video.currentTime = Math.min(video.duration, start);
  statusLine.textContent = start > video.duration
    ? (zh ? '该时间超过了视频时长。' : 'This time exceeds the preview duration.') : t.textContent;
  video.scrollIntoView({block: 'nearest'});
});
const buttons = document.querySelectorAll('[data-filter]');
const search = document.querySelector('input[type=search]');
const rows = Array.from(document.querySelectorAll('ol li'));
const pins = Array.from(document.querySelectorAll('.track a'));
const text = rows.map(row => row.textContent.toLowerCase());
function filter() {
  const level = document.querySelector('[aria-pressed=true]').dataset.filter;
  const term = search.value.trim().toLowerCase();
  let visible = 0;
  rows.forEach((row, i) => {
    row.hidden = (level !== 'all' && !row.classList.contains(level)) || !text[i].includes(term);
    if (!row.hidden) visible++;
  });
  for (const pin of pins) pin.hidden = document.getElementById(pin.hash.slice(1)).hidden;
  document.getElementById('count').textContent = zh
    ? '显示 ' + visible + ' 项，共 ' + rows.length + ' 项'
    : visible + ' of ' + rows.length + (rows.length === 1 ? ' finding' : ' findings');
}
for (const b of buttons) b.addEventListener('click', () => {
  for (const option of buttons) option.setAttribute('aria-pressed', String(b === option));
  filter();
});
if (search) search.addEventListener('input', filter);
document.body.classList.add('ready');
"""
