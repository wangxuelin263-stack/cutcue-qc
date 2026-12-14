# CutCue QC

**Catch export mistakes before publishing a short video.** CutCue scans a local video, an SRT subtitle file, or both. It creates a timecoded list of moments to review. Open the HTML report in a browser, select your original clip, and click a time to inspect the cut.

[简体中文](README.zh-CN.md) · [How to contribute](CONTRIBUTING.md) · [Report a bug](https://github.com/wangxuelin263-stack/cutcue-qc/issues/new/choose)

## Try it in a minute

Use Python 3.10 or newer. The subtitle checker runs on the Python standard library alone. Video scans use the `ffmpeg` and `ffprobe` commands from [FFmpeg](https://ffmpeg.org/download.html) 5 or newer.

```sh
git clone https://github.com/wangxuelin263-stack/cutcue-qc.git
cd cutcue-qc
python3 -m cutcue --srt examples/review.srt --html reports/subtitles.html
```

On Windows, substitute `py -3` for `python3`. No account, model weights or API key required. To install the optional `cutcue` command in a virtual environment, run `python3 -m pip install .` from the project root.

### Review an actual clip

```sh
python3 -m cutcue edit.mp4 --srt edit.srt --html reports/cut-01.html --json reports/cut-01.json
```

Open the HTML file locally. Choose the matching clip in **Preview a local video** to enable the timestamp buttons. Search for a check such as `silence` or filter by severity. Playback depends on browser codec support. The list remains readable without JavaScript. Use a fresh output name for each cut. Existing files are never overwritten.

### See what it catches

```sh
python3 examples/demo.py --out reports/demo
```

The demo needs FFmpeg with libx264 and AAC encoding. It creates a synthetic eight-second vertical video, runs the checker, and verifies six types of findings. Open `reports/demo/demo.html` and select `demo.mp4` in the same folder. One intentionally late subtitle ends outside the video.

| Time (s) | Finding | What to review |
| --- | --- | --- |
| 1.00–1.50 | Black picture | Is a shot missing? |
| 1.60–1.70 | Overlap | Cues 1 and 2 share 100 ms |
| 1.60–2.00 | Fast caption | The second cue needs 22.5 characters per second |
| 2.50–3.70 | Silence | Is the gap intentional? |
| 4.50–7.00 | Frozen picture | The simulated title card is static |
| 7.50–8.50 | Overrun and fast caption | The last cue ends 0.5 seconds late |

## What the checks measure

| Check | Default | Adjustment |
| --- | --- | --- |
| Near-black picture | ≥98% of pixels near black for 0.3 s | `--black 0.3` |
| Frozen picture | FFmpeg frame difference under −60 dB for 2 s | `--freeze 2` |
| Silence | All channels under −45 dB for 0.8 s | `--silence 0.8` |
| Audio coverage | The audio track starts at least 0.8 s late or ends at least 0.8 s early. Requires known start times and, for the tail, both stream durations | `--silence 0.8` |
| Peak or missing audio | Decoded sample peak above −0.1 dBFS in ~100 ms windows, or no audio track | Review by ear |
| Reading speed | Over 12 visible, non-space characters/s | `--max-cps 12` |
| Line width | Over 38 columns, wide and full-width characters count as two | `--max-columns 38` |
| Subtitle validity | Malformed blocks, empty cues, nonpositive duration, order, overlap, video overruns | UTF-8 SRT with optional BOM |

CutCue inspects the first regular video stream and first audio stream. Use local MP4, MOV, MKV, WebM, AVI, FLV or MPEG/TS files. Select `--lang zh` for Chinese reports. Run `python3 -m cutcue --help` for all options.

Treat each result as a review suggestion. Slides, fades and pauses can be intentional. A sample peak cannot establish audible distortion. Width and reading speed are estimates. Timings may vary with codecs and frame rates. CutCue does not transcribe speech, interpret the story, or check burned-in captions. The demo is synthetic.

## Automation

```sh
python3 -m cutcue --srt examples/review.srt --json - --fail-on warning
```

This example intentionally exits with status 1. `--json -` reserves standard output for JSON. Times are seconds from the playback origin. Cue numbers are one-based block positions. `media` and `subtitles` are null if omitted. Each issue has a stable code, severity, start, end, message and hint. Use the code for automation. Messages vary by language.

- **0** completed. The default `--fail-on none` allows findings.
- **1** findings met the selected threshold. `error` covers invalid subtitles and overruns. `warning` also includes media and readability warnings.
- **2** invalid arguments, input, dependencies or output path.

## Privacy and scope

Files are analyzed locally. Reports include base filenames, technical details and timings. They omit video bytes, full source paths and caption text. Check filenames before sharing a report. Keep FFmpeg up to date and use trusted inputs. Playback requires you to select a compatible file each time you reopen the report.

## Development

```sh
python3 -m unittest discover -s tests -v
```

Media tests skip when FFmpeg or ffprobe is absent. See [CONTRIBUTING.md](CONTRIBUTING.md) for a reproducible test workflow. CutCue QC is licensed under [MIT](LICENSE). FFmpeg is installed separately under its own license.
