# Contributing to CutCue QC

Bug reports and small patches are welcome in English or Chinese. Start with a reproducible example and the expected result.

## Local checks

Use Python 3.10+ and FFmpeg 5+ with ffprobe. The demo also needs libx264 and AAC encoders. Run from the repository root.

```sh
python3 -m unittest discover -s tests -v
python3 examples/demo.py --out reports/review
python3 -m pip wheel . --no-deps -w dist
```

Open the generated report, choose the matching clip, select **Errors**, then **All**. Search for `black` and jump to the first timestamp. Check the same flow in Chinese with a new directory and `--lang zh`. CI also runs a browser smoke check using Playwright and Chrome.

## Changes

1. Keep the runtime dependency-free apart from the FFmpeg executables.
2. Add a focused regression test. Use synthetic clips or short, invented captions.
3. Keep issue codes stable and messages actionable in both languages. Document new thresholds and units in both READMEs.
4. Explain the expected effect and a false-positive case in the pull request.

Please leave customer media, private captions, credentials and absolute paths out of issues and commits. To report a sensitive defect, use GitHub's private vulnerability reporting option if available. Otherwise open a minimal issue asking for a private contact without disclosing the sensitive details.

## Release checklist

Run tests and the demo from a clean checkout, install the wheel in a fresh environment, review both READMEs, check the version in `pyproject.toml` and `cutcue/__init__.py`, and update the changelog. Publish the tag against the tested commit.
