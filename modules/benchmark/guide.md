# 拆解规范

仅处理抖音和有权分析的本地视频。先核对平台规则及使用许可。逐帧分析须在私有批次目录中先建 frames 目录。

Read [references/account-analysis.md](references/account-analysis.md) before doing account analysis, single-video deconstruction, frame analysis, viral-structure extraction, remake scripts, topic banks, or content calendars.

Use the bundled schemas as output contracts:

- [references/account-deconstruction-schema.json](references/account-deconstruction-schema.json) for account deconstruction.
- [references/single-video-deconstruction-schema.json](references/single-video-deconstruction-schema.json) for one short-video link.

For local media evidence, use standard media tools:

```bash
ffprobe -v error -print_format json -show_format -show_streams video.mp4 > metadata.json
ffmpeg -hide_banner -n -i video.mp4 -vf fps=1/5 frames/frame_%04d.jpg
ffmpeg -hide_banner -n -ss 0 -i video.mp4 -frames:v 1 frames/hook_000s.jpg
ffmpeg -hide_banner -n -ss 1 -i video.mp4 -frames:v 1 frames/hook_001s.jpg
ffmpeg -hide_banner -n -ss 3 -i video.mp4 -frames:v 1 frames/hook_003s.jpg
```

## Boundaries

- Do analyze accounts, single videos, hooks, frames, narrative structures, visual/effect grammar, viral mechanisms, remake scripts, topic banks, and 30-video calendars.
- Do separate observed evidence from inference.
- Do record blockers for missing media, transcript, CAPTCHA, private accounts, paywalls, DRM, or failed downloads.
- Do use only public or authorized data.
- Do not create edit plans, overlay plans, Remotion scenes, HyperFrames projects, FFmpeg compositions, QA renders, or `final.mp4`.
- Do not bypass platform controls or read cookies, localStorage, sessionStorage, browser credential files, or exported cookie jars.

## Deliverables

For account work, produce the artifacts required by `account-analysis.md`, including `deep_deconstruction.md`, strategy JSON, top-video breakdowns, reusable script templates, visual templates, topic bank, and content calendar.

For single-video work, produce the required link-resolution, download/probe/frame metadata, Markdown deconstruction, JSON deconstruction, and remake script artifacts.