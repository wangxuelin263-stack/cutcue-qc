# CutCue QC · 短视频成片质检

导出短视频后，用 CutCue 检查黑屏、卡帧、静音、音量峰值和字幕时间轴。打开报告，选择本机原片，点时间码就能回到对应画面。分析在本机完成，支持中英文报告。

[English](README.md) · [参与开发](CONTRIBUTING.md) · [反馈问题](https://github.com/wangxuelin263-stack/cutcue-qc/issues/new/choose)

## 第一次使用

需要 Python 3.10 或更高版本。只检查 SRT 字幕时，Python 自带的标准库就够了。检查视频还需安装 [FFmpeg](https://ffmpeg.org/download.html) 5 或更高版本，确保终端能运行 `ffmpeg -version` 和 `ffprobe -version`。macOS 已安装 Homebrew 时可以运行 `brew install ffmpeg`。Windows 用户可将下文的 `python3` 换成 `py -3`。

下载项目 ZIP 后解压，在项目目录打开终端。也可以使用 Git 下载。

```sh
git clone https://github.com/wangxuelin263-stack/cutcue-qc.git
cd cutcue-qc
```

**先试字幕检查**。不需要视频，也不需要安装第三方 Python 包。

```sh
python3 -m cutcue --srt examples/review.srt --lang zh --html reports/字幕.html
```

**再试完整样片**。此步骤需要 FFmpeg 能够编码 H.264（libx264）与 AAC。

```sh
python3 examples/demo.py --lang zh --out reports/演示
```

打开 `reports/演示/demo.html`，在「预览本地视频」中选择同一目录下的 `demo.mp4`。点 00:01.000 可以看到半秒黑屏，点 00:02.500 可以回听静音段，点 00:04.500 可以检查定格。最后一条字幕故意多留了半秒，报告会标出越界。演示素材由程序在本地合成。

## 检查自己的成片

将命令中的文件名换成自己的路径。路径包含空格时保留引号。没有独立 SRT 文件时，去掉 `--srt` 和它后面的文件名。

```sh
python3 -m cutcue "第八期.mp4" --srt "第八期.srt" --lang zh --html "reports/第八期-01.html" --json "reports/第八期-01.json"
```

每次输出都要使用新文件名，避免覆盖已有文件。HTML 适合人工复核，JSON 用于自动化。可用关键词筛选疑点。网页预览依赖浏览器的解码能力。重新打开报告后需要重新选择原片。

| 检查项 | 默认判定 | 调节参数 |
| --- | --- | --- |
| 黑屏 | 至少 98% 像素接近黑色，持续 0.3 秒 | `--black 0.3` |
| 定格 | 帧间变化低于 −60 dB，持续 2 秒 | `--freeze 2` |
| 静音 | 全部声道低于 −45 dB，持续 0.8 秒 | `--silence 0.8` |
| 音轨首尾缺失 | 音轨晚于画面起点或早于画面终点至少 0.8 秒。缺少起点信息时跳过，片尾还需已知两条轨道的时长 | `--silence 0.8` |
| 峰值偏高、无音轨 | 约每 100 毫秒检查解码采样峰值是否高于 −0.1 dBFS，另检查音轨是否存在 | 建议戴耳机复听 |
| 阅读速度 | 每秒超过 12 个非空白可见字符 | `--max-cps 12` |
| 行宽 | 单行超过 38 列，宽字符和全角字符占两列 | `--max-columns 38` |
| 字幕时间轴 | 检查格式、空字幕、起止时间、倒序、重叠和超出片尾 | UTF-8 编码的 SRT |

例如，课程课件画面经常停留五秒以上，可以加 `--freeze 8` 减少提醒。标题卡、淡出、刻意停顿有时应当保留。峰值偏高只能提示复听，无法证明已经爆音。程序不识别烧录在画面中的字幕，不转录语音，也不判断文案与画面在语义上是否相符。

## 输出和隐私

- 支持本地 MP4、MOV、MKV、WebM、AVI、FLV 和 MPEG/TS，检查首个正常视频流和首个音轨。编码及帧率可能造成时间误差。
- 报告保留文件名、技术参数和时间点，不嵌入视频、字幕原文或源文件完整路径。公开分享前检查文件名。
- 自动化可用 `--json -` 将 JSON 写到标准输出。时间单位为秒，字幕序号按文件内的段落顺序从 1 开始计算。
- 默认完成返回 0。加 `--fail-on error` 遇到错误返回 1，加 `--fail-on warning` 遇到提醒或错误均返回 1。输入、工具或写入失败返回 2。

维护说明见 [贡献指南](CONTRIBUTING.md)。本项目使用 [MIT 许可证](LICENSE)，FFmpeg 单独安装并遵循其自身的许可条款。
