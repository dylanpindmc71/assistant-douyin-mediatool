# Account Analysis

Use this reference when building a creator account analyzer.

## Single Video Link Deconstruction Standard

Use this standard whenever the user gives one video URL, short link, or share text and asks to analyze/deconstruct it.

Examples:

- `给你一个短链，拆这个视频`
- `这条视频帮我抽帧分析`
- `学这条的爆款结构`
- `短链 -> 跳转 -> 视频ID -> 网页打开 -> 临时下载 -> 抽帧分析 -> 总结结构`

### Single-Link Flow

Run this exact workflow:

1. **Short link intake**
   - Extract the first URL from user text.
   - Omit raw user text and save only a sanitized public URL in `resolved_link.json`.
2. **Redirect resolution**
   - Resolve short link to final page URL.
   - Use only ego-lite in an isolated Agent task space.
   - Do not read cookies, localStorage, sessionStorage, browser profile credentials, or exported cookie jars.
3. **Video ID extraction**
   - Extract ID from URL patterns such as `/video/{id}`, `modal_id=`, `aweme_id=`, item IDs, or page metadata.
   - Store `platform`, `canonical_url`, `video_id`, and `resolution_method`.
4. **Web page open**
   - Open canonical video page.
   - Collect visible metadata, public page detail JSON, cover images, captions/chapter fields if present, and authorized visual evidence, without retaining signed URLs.
5. **Temporary download**
   - Only use visual media explicitly authorized for local analysis and allowed by the platform. Otherwise record the blocker and use visible metadata.
   - Use authorized visual tracks for frame analysis. Do not fetch or merge separate audio.
   - Store sanitized source paths without headers, signed parameters or credentials, local paths, and failures in `download_manifest.json`.
   - Default retention: keep temporary media until user confirms deletion.
6. **Probe and frames**
   - Run `ffprobe`.
   - Extract hook frames at 0s, 1s, 3s, 5s when available.
   - Extract keyframes every 5-10 seconds or scene-change frames for longer videos.
   - Store file paths and timestamps in `frame_analysis.json`.
7. **Analysis**
   - Analyze first 3 seconds, narrative structure, visual/effect grammar, retention devices, copywriting pattern, subtitle/cover/overlay style, and remake method.
8. **Delivery**
   - Produce Markdown and JSON outputs.
   - If requested, create Word output and render-verify it with the Documents skill.

### Single Video Required Artifacts

```text
resolved_link.json
download_manifest.json
video_profile.json
frames/
frame_analysis.json
single_video_deconstruction.md
single_video_deconstruction.json
remake_script.md
```

### `resolved_link.json` Field Contract

```json
{
  "input": {
    "raw_user_text": "",
    "extracted_url": ""
  },
  "resolution": {
    "platform": "douyin|tiktok|youtube|instagram|xiaohongshu|unknown",
    "initial_url": "",
    "final_url": "",
    "canonical_url": "",
    "video_id": "",
    "method": "ego_lite|page_metadata|manual",
    "redirect_chain": []
  },
  "safety": {
    "cookies_read": false,
    "local_storage_read": false,
    "credential_files_read": false,
    "blocked_by_captcha_or_private": false
  },
  "quality_notes": []
}
```

### `download_manifest.json` Field Contract

```json
{
  "video_id": "",
  "canonical_url": "",
  "download_status": "downloaded|partial|blocked|not_attempted",
  "source_policy": "public page streams observed from rendered page only",
  "raw_streams": [
    {
      "kind": "video|audio|muxed|cover",
      "url": "",
      "content_type": "",
      "path": "",
      "status": "ok|failed",
      "failure_reason": null
    }
  ],
  "merged_media": {
    "path": "",
    "duration_seconds": null,
    "width": null,
    "height": null,
    "fps": null,
    "video_codec": "",
    "audio_codec": ""
  },
  "retention": {
    "temporary": true,
    "delete_after_user_confirmation": true
  },
  "quality_notes": []
}
```

### `single_video_deconstruction.json` Field Contract

```json
{
  "video_id": "",
  "title": "",
  "url": "",
  "metrics": {
    "likes": null,
    "comments": null,
    "favorites": null,
    "shares": null,
    "views": null,
    "raw_text": {}
  },
  "evidence_basis": {
    "observed": [],
    "inferred": [],
    "missing": []
  },
  "hook_analysis": {
    "first_3_seconds": "",
    "opening_frame": "",
    "opening_line": "",
    "viewer_question_created": "",
    "scroll_stop_reason": ""
  },
  "narrative_structure": [
    {
      "time_range": "",
      "beat": "",
      "purpose": "",
      "retention_device": ""
    }
  ],
  "visual_effect_structure": {
    "canvas": "",
    "shot_types": [],
    "caption_style": "",
    "overlay_style": "",
    "transitions": [],
    "motion": [],
    "color_palette": [],
    "sound_music": ""
  },
  "frame_findings": [
    {
      "timestamp": "",
      "frame_path": "",
      "what_is_visible": "",
      "why_it_matters": ""
    }
  ],
  "viral_mechanism": {
    "trigger": "",
    "audience_psychology": "",
    "share_or_save_reason": "",
    "comment_trigger": ""
  },
  "replication": {
    "template_name": "",
    "copy_principle": "",
    "same_kind_topics": [],
    "shooting_recipe": [],
    "editing_recipe": [],
    "risk_notes": []
  },
  "remake_script": {
    "title": "",
    "opening_3s": "",
    "full_script": "",
    "shot_list": []
  },
  "confidence": "high|medium|low",
  "quality_notes": []
}
```

### `single_video_deconstruction.md` Required Sections

Use this order:

1. `先说清楚`
   - Link, final URL, video ID, download status, what was observed vs inferred.
2. `一句话拆这条`
   - What the video is really doing.
3. `前三秒`
   - Opening frame, opening line, scroll-stop mechanism.
4. `结构时间线`
   - Time-coded beats.
5. `抽帧发现`
   - Key frame findings and why each matters.
6. `特效和剪辑模式`
   - Captions, overlays, camera, transitions, rhythm, sound.
7. `爆款机制`
   - Why people click, watch, save, share, comment.
8. `可复刻模板`
   - A reusable structure.
9. `同类选题`
   - 10-20 same-kind topics.
10. `可直接拍脚本`
   - One remake script.
11. `风险`
   - What not to copy and what can fail.

### Single Video Quality Gates

- `resolved_link.json` has final URL and video ID or clear blocker.
- `download_manifest.json` records download status and source policy.
- If media downloads, `ffprobe` must succeed.
- If media downloads, frames must exist and be referenced in `frame_analysis.json`.
- Observed and inferred claims must be separated.
- If download fails, still produce a structure analysis from visible metadata/title/page content and record confidence lower.

## Account Deconstruction Standard

Use this standard whenever the user asks:

- `拆账号`
- `拆这个账号`
- `学它的爆款结构`
- `做同类账号`
- `学它的特效模式`
- `下载 Top N 深度分析`

The output must be a usable creator playbook, not a list of videos.

### Non-Negotiable Output Logic

Every account deconstruction must answer these questions:

1. What is this account really selling? Not category, but viewer value.
2. Why do its top videos work?
3. What repeatable content machine is behind the account?
4. What narrative structures recur?
5. What visual/effect grammar recurs?
6. What can the user copy?
7. What should the user avoid copying?
8. How should a same-kind account launch its first 30 videos?
9. Which scripts can be recorded immediately?
10. Which observations are evidence, and which are inference?

### Required Core Artifacts

For every account deconstruction, create these files in the run directory:

```text
deep_deconstruction.md
account_strategy.json
top_videos_deconstruction.json
script_templates.json
visual_templates.json
topic_bank.json
content_calendar.json
collection_log.json
```

If the user asks for a Word file, convert `deep_deconstruction.md` into:

```text
account_deconstruction.docx
```

For Word output, follow the Documents skill render-and-verify workflow.

### `deep_deconstruction.md` Required Sections

Use this order unless the user gives a stronger structure:

1. `先说清楚`
   - State sample size, data source, what was downloaded, what was inferred, and any blockers.
2. `一句话拆账号`
   - One-line account positioning.
   - One-line content formula.
   - What the account is really selling to viewers.
3. `内容飞轮`
   - Step-by-step explanation of how the account earns attention, trust, saves, shares, and follows.
4. `Top N 逐条拆`
   - Each selected top video gets a full breakdown using the field contract below.
5. `真正该学的结构`
   - 3-6 reusable narrative/content templates.
6. `特效到底学什么`
   - Visual grammar, subtitle style, cover style, screen recording style, overlays, pacing, transitions.
7. `如果做同类账号`
   - Positioning, columns, first 30 videos, publishing rhythm.
8. `可直接复刻的拍摄脚本`
   - 3-5 ready-to-record scripts.
9. `最终判断`
   - What to copy, what not to copy, and the account's core machine in one sentence.

### Per-Top-Video Field Contract

Every top video in `Top N 逐条拆` and `top_videos_deconstruction.json` must include:

```json
{
  "rank": 1,
  "video_id": "string or null",
  "url": "string or null",
  "title": "string",
  "metrics": {
    "likes": 0,
    "comments": 0,
    "favorites": 0,
    "shares": 0,
    "views": 0,
    "raw_text": {}
  },
  "evidence_basis": {
    "observed": ["facts visible in page/media/transcript"],
    "inferred": ["reasoned claims based on title/account pattern/media"],
    "missing": ["unavailable media/transcript/stats"]
  },
  "viral_trigger": "why this topic attracts clicks",
  "hook": "first 1-3 second promise or implied title hook",
  "narrative_structure": ["beat 1", "beat 2", "beat 3"],
  "audience_psychology": "viewer desire/fear/curiosity being activated",
  "replicable_principle": "what to copy at the structure level",
  "same_kind_topic": "one new topic using the same structure",
  "visual_effect_mode": "subtitle/cover/overlay/screen-recording/pacing pattern",
  "shoot_edit_notes": ["how to shoot/edit a same-kind video"],
  "risk_notes": ["what would make copying this fail"],
  "confidence": "high|medium|low",
  "quality_notes": []
}
```

Do not leave these as vague labels. For example, do not write only “风口”. Write “new-term curiosity plus ordinary-person entry point”.

### Account Strategy Field Contract

`account_strategy.json` must include:

```json
{
  "account": {
    "name": "",
    "handle_or_id": "",
    "url": "",
    "platform": "",
    "sample_size": 0
  },
  "one_sentence_positioning": "",
  "what_it_really_sells": "",
  "core_formula": "",
  "persona": "",
  "audience": {
    "primary": "",
    "desires": [],
    "fears": [],
    "jobs_to_be_done": []
  },
  "content_flywheel": [
    {
      "step": "",
      "mechanism": "",
      "evidence_video_ids": []
    }
  ],
  "content_pillars": [
    {
      "name": "",
      "viewer_value": "",
      "source_video_ids": [],
      "replication_notes": ""
    }
  ],
  "viral_templates": [
    {
      "name": "",
      "source_video_ids": [],
      "trigger": "",
      "structure": [],
      "copy_rule": "",
      "avoid_rule": ""
    }
  ],
  "visual_grammar": [],
  "publishing_rhythm": "",
  "same_kind_account_plan": {
    "positioning": "",
    "columns": [],
    "first_30_video_plan": []
  }
}
```

### `script_templates.json` Field Contract

```json
[
  {
    "name": "",
    "source_video_ids": [],
    "best_for": "",
    "beats": [
      {"time": "0-3s", "goal": "", "example_line": ""},
      {"time": "3-15s", "goal": "", "example_line": ""}
    ],
    "ready_to_record_script": "",
    "shooting_notes": [],
    "editing_notes": []
  }
]
```

### `visual_templates.json` Field Contract

```json
[
  {
    "name": "",
    "source_video_ids": [],
    "observed_evidence": "",
    "use_for": [],
    "recipe": {
      "canvas": "",
      "opening_frame": "",
      "caption_style": "",
      "overlay_style": "",
      "motion": "",
      "transition": "",
      "pacing": "",
      "sound": ""
    },
    "copy_notes": [],
    "avoid_notes": []
  }
]
```

### `content_calendar.json` Field Contract

Give the user a same-kind-account launch plan:

```json
{
  "positioning": "",
  "publishing_window": "first 30 videos",
  "weeks": [
    {
      "week": 1,
      "goal": "",
      "videos": [
        {
          "day": 1,
          "pillar": "",
          "title": "",
          "hook": "",
          "structure_template": "",
          "visual_mode": ""
        }
      ]
    }
  ]
}
```

### Evidence and Confidence Rules

- Separate observed facts from inference in every artifact.
- If media/transcript is missing, still produce a strategic deconstruction from titles, metrics, account pattern, and visible metadata, but mark `confidence: medium` or `low`.
- Do not claim transcript-level certainty without transcript or media.
- A raw Top N list is never a final deliverable.
- If downloads fail, still finish the account deconstruction and record download blockers in `collection_log.json`.

## Inputs

Accept:

- account URL or handle
- optional local folder of videos
- target sample size, default 50, allowed 30-100
- platform: Douyin, TikTok, YouTube Shorts, Instagram Reels, Xiaohongshu
- target output language

Use public/authorized data only.

## Douyin Browser Rules

Use only ego-lite through ego-browser in an isolated Agent task space. Read the installed ego-browser Skill and CLI guide first. Never access everyday windows, cookies, credentials or browser storage. Use the same space throughout each browser task. Hand off verification to the user and wait for explicit return. Finish owned task pages when done.
Use batch.py for public Douyin profiles. Verify the canonical URL and handle. Keep unlabeled counts as raw text, never infer likes or views from card position. If comparable metrics are unavailable, provide an unranked sample and disclose the limitation. Separate missing evidence from observed facts. A batch covers only public cards. Use authorized visual evidence for deeper analysis.

## Per-Video Schema

Store one `video_profile.json` per video:

```json
{
  "video_id": "string",
  "url": "string",
  "title": "string",
  "published_at": "ISO-8601 or null",
  "metrics": {
    "likes": 0,
    "favorites": 0,
    "comments": 0,
    "shares": 0,
    "views": 0
  },
  "media": {
    "video_path": "videos/id.mp4",
    "cover_path": "covers/id.jpg",
    "first_3s_frames": ["frames/id_000.jpg"],
    "keyframes": ["frames/id_005.jpg"]
  },
  "transcript": {
    "text": "full transcript",
    "segments": [],
    "words": []
  },
  "narrative": {
    "hook": "opening hook",
    "pain": "pain point",
    "promise": "viewer promise",
    "proof": "proof/evidence",
    "turn": "emotional or logical turn",
    "cta": "call to action",
    "retention_devices": []
  },
  "visual": {
    "caption_style": "font/color/position",
    "icons": [],
    "panels": [],
    "motion": [],
    "palette": [],
    "composition": "layout summary"
  },
  "topic": {
    "pillar": "content pillar",
    "series": "series name or null",
    "angle": "specific angle",
    "audience_problem": "problem addressed"
  },
  "quality_notes": []
}
```

## Analysis Steps

1. Rank videos by engagement. If views are missing, use weighted score:
   `likes*1 + favorites*2 + comments*3 + shares*4`.
2. Cluster videos by topic pillar and format.
3. Identify top recurring hooks:
   - challenge
   - mistake
   - secret/process
   - transformation
   - contrarian claim
   - template/tutorial
4. Extract common narrative beats:
   - first 3 seconds
   - problem setup
   - proof
   - step-by-step body
   - payoff
   - CTA
5. Extract visual grammar:
   - subtitle density
   - keyword emphasis
   - icon vocabulary
   - HUD/panel style
   - color roles
   - transitions
   - overlay frequency
6. Build reusable templates.

## Output Contract Reminder

Use the required artifact list and field contracts above as the source of truth.

For account work, deliver `deep_deconstruction.md`, `account_strategy.json`,
`top_videos_deconstruction.json`, `script_templates.json`, `visual_templates.json`,
`topic_bank.json`, `content_calendar.json`, and `collection_log.json`.

For single-video work, deliver `resolved_link.json`, `download_manifest.json`,
`video_profile.json`, `frames/`, `frame_analysis.json`,
`single_video_deconstruction.md`, `single_video_deconstruction.json`, and
`remake_script.md`.

Do not output legacy `account_report.md` unless the user explicitly asks for that filename.

## Prompt Contract

When asking an LLM to analyze a batch, force structured output:

```text
Return JSON only. Separate observed evidence from inference.
For every template, cite 3+ source video IDs that support it.
If data is missing, use null and add a quality_note.
```

## Validation

Sample 5 videos:

- transcript matches the spoken content
- first 3 seconds hook is correctly identified
- visual tags match screenshots
- high-performing templates cite real examples
- generated scripts are plausible for the account voice
