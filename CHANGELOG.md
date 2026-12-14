# Changelog

## Unreleased

- Warn when the first audio track starts late or ends early. Track gaps are separate from quiet samples and use the same `--silence` threshold. The end check runs only when both stream durations are available.

## 0.1.0 — 2026-12-14

Initial public version.

- Local video checks for black frames, frozen shots, silent stretches, sample peaks and missing audio.
- UTF-8 SRT checks for timing, overlaps, empty cues, reading speed and CJK-aware line width.
- English and Simplified Chinese reports with local playback, searchable findings and timecode navigation.
- JSON output, severity-based exit codes and a synthetic eight-second demo.
