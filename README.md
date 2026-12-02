<div align="center">

# wechat-video-digest

**An AI Agent Skill (`SKILL.md`) to summarize, fact-check, and archive WeChat Official Account videos & long articles into an Obsidian-ready Markdown knowledge base · 微信公众号视频与长文深度总结**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)](./scripts/fetch_wechat.py)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-10B981)](./SKILL.md)
[![Obsidian](https://img.shields.io/badge/Obsidian-Compatible-7C3AED?logo=obsidian&logoColor=white)](#example-output)

<p>
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

</div>

---

## Why This Exists

Long WeChat Official Account videos and in-depth articles are hard to search, easy to forget, and often mix solid insight with unverified claims or sponsored hype. **wechat-video-digest** turns any `mp.weixin.qq.com` article, embedded Tencent Video (`v.qq.com`), or locally exported WeChat video into a verified, 6-module Obsidian note with timestamps, visual anchors, and an auto-maintained `INDEX.md`.

![wechat-video-digest preview](./assets/preview.svg)

---

## Key Features & Workflow

- **Multi-Format Ingestion (`scripts/fetch_wechat.py`)**: Handles articles with embedded video (`video_with_article`), standalone videos (`video`), pure graphic-text articles (`article`), and local AirDropped video/audio/image files (`--file`, combinable with `--input`).
- **3-Tier Compliant Fallback**: Uses `fetch_wechat.py` first (`ffmpeg` auto-compresses long videos to 720p in ~6-minute clips); if WeChat rate-limits or shows verification/Channels restrictions, it **never bypasses captchas** and seamlessly switches to user-assisted browser view or local `--file` ingestion.
- **Multimodal Cross-Verification**: Reads both video frames/slides/speech and full article text, anchoring claims with exact timestamps (`[V1 01:35]`) and image indices (`[P1]`).
- **5-Level Web Fact-Checking**: Audits 2–4 key claims, metrics, or citations via web search using `✅ Verified`, `⚠️ Conditional`, `❓ Disputed`, `❌ Misleading`, and `💬 Author Opinion`, while flagging promotional bias.
- **Obsidian Vault Automation (`scripts/save_note.py`)**: Writes structured notes into `~/Documents/WeChat-Knowledge/<Topic>/YYYY-MM-DD-<Title>.md`, deterministically rebuilds `INDEX.md` from YAML frontmatter, and safely cleans only `.tmp/<run_id>`.

```mermaid
flowchart LR
    A["mp.weixin.qq.com / v.qq.com / --file"] --> B["1. fetch_wechat.py (3-Tier Fallback)"]
    B --> C["2. Multimodal Read (Video + Text + Charts)"]
    C --> D["3. Web Fact-Check (5-Level Ratings)"]
    D --> E["4. Draft 6-Module Note (note-template.md)"]
    E --> F["5. save_note.py -> Rebuild INDEX.md & Clean .tmp"]
```

---

## Example Output

<details>
<summary>View sample generated Obsidian note structure (synthesized example)</summary>

```markdown
---
title: "Agent Memory Architectures in Practice"
source_title: "<Original WeChat Article / Video Title>"
author: "<Official Account Name>"
source_url: "https://mp.weixin.qq.com/s/..."
content_type: "图文+视频"
domain: "AI与技术"
tags:
  - AgentMemory
  - ContextEngineering
  - RAG
date_saved: "2026-11-28"
fact_check: "⚠️ 基本成立但有前提"
---

# Agent Memory Architectures in Practice

> **内容信息**：公众号/作者 `<Official Account Name>` · 形态 `图文+视频` · 来源 [原文链接](https://mp.weixin.qq.com/s/...) · 核查评级 **`⚠️ 基本成立但有前提`**

## 1. 核心结论与结构化框架
- One-sentence takeaway + structured thesis & key metrics...

## 2. 通俗降维解释
- Jargon-free analogy explaining episodic vs. semantic memory...

## 3. 底层逻辑与原理深挖
- Causal mechanisms, latency/token trade-offs, failure modes...

## 4. 关键证据、画面要点与溯源
- `[V1 04:12]` Slide comparison of KV-cache reuse vs. external vector store...
- `[P2]` Benchmark table from article body cross-checked against oral claims...

## 5. 事实核查与批判性审视
| 论断 | 评级 | 核查依据 |
|---|---|---|
| Claim A (latency reduction figure) | ⚠️ 有前提条件 | Holds only under warm-cache single-tenant workloads |
| Claim B (benchmark citation) | ✅ 有据可查/主流共识 | Confirmed in official paper / documentation |

## 6. 可落地行动清单与避坑指南
- Concrete steps to apply + boundary warnings...
```

</details>

---

## Prerequisites

| Dependency | Required | Purpose |
|---|---|---|
| **Python 3** | Yes | Core scripts (`fetch_wechat.py`, `save_note.py`) use standard library modules |
| **ffmpeg** | Recommended | Compresses long videos to 720p and splits into ~6 min chunks (`--chunk-seconds 360`) |
| **yt-dlp** | Optional | Downloads certain embedded external video streams |

---

## Quick Start

### 1. Install the Skill

```bash
git clone https://github.com/gleasonzheng-jpg/wechat-video-digest.git

# Symlink for Antigravity / Gemini CLI
ln -s "$(pwd)/wechat-video-digest" ~/.gemini/config/skills/wechat-video-digest

# Or copy to Claude Code / WorkBuddy
cp -R wechat-video-digest ~/.claude/skills/wechat-video-digest
```

### 2. Trigger via Your AI Agent

- `Summarize and archive this WeChat video article: https://mp.weixin.qq.com/s/...`
- `Digest this locally exported WeChat video into my knowledge base: /path/to/video.mp4`

### 3. Run Scripts Directly

```bash
# Fetch article text, images, and embedded videos
python3 scripts/fetch_wechat.py --input "https://mp.weixin.qq.com/s/..."

# Process local video/audio/image files (can combine with --input)
python3 scripts/fetch_wechat.py --file "/path/to/video.mp4"

# Save the 6-module note, rebuild INDEX.md, and clean temp folder
python3 scripts/save_note.py \
  --topic "AI与技术" \
  --title "Agent-Memory-Notes" \
  --content-file "/path/to/.tmp/run_id/note_draft.md" \
  --cleanup "/path/to/.tmp/run_id"
```

---

## Repository Structure

```text
wechat-video-digest/
├── SKILL.md                      # Main skill workflow (6 steps, compliance & output rules)
├── assets/
│   └── preview.svg               # Architecture preview graphic
├── references/
│   └── note-template.md          # 6-module Markdown note spec & YAML frontmatter schema
├── scripts/
│   ├── fetch_wechat.py           # Article/video extractor, local prep & ffmpeg chunking
│   └── save_note.py              # Vault saver, INDEX.md rebuilder & safe temp cleanup
├── LICENSE
├── README.md
└── README.zh-CN.md
```

---

## Privacy & Compliance

- Optional Netscape cookies reside locally at `~/.gemini/config/skills/wechat-video-digest/cookies.txt` (ignored by `.gitignore`).
- **Never bypasses captchas or anti-bot checks**: if WeChat triggers verification (`环境异常`), it pauses for manual verification or switches to local `--file` input.
- Only `.tmp/<run_id>` download caches are cleaned; user-supplied local files are never deleted.

---

## Related Agent Skills

Explore the complete suite at [gleasonzheng-jpg](https://github.com/gleasonzheng-jpg):

| Skill | Focus | Links |
|---|---|---|
| **prompt-enhancer** | Intent-preserving prompt optimizer & deterministic validator | [Repo](https://github.com/gleasonzheng-jpg/prompt-enhancer) · [中文](https://github.com/gleasonzheng-jpg/prompt-enhancer/blob/main/README.zh-CN.md) |
| **wechat-video-digest** | WeChat articles & videos → fact-checked Obsidian notes | [Repo](https://github.com/gleasonzheng-jpg/wechat-video-digest) · [中文](./README.zh-CN.md) |
| **xhs-science-digest** | Xiaohongshu science posts → verified Obsidian cards | [Repo](https://github.com/gleasonzheng-jpg/xhs-science-digest) · [中文](https://github.com/gleasonzheng-jpg/xhs-science-digest/blob/main/README.zh-CN.md) |
| **chat-digest** | Cross-platform WeChat & QQ local daily chat digest | [Repo](https://github.com/gleasonzheng-jpg/chat-digest) · [中文](https://github.com/gleasonzheng-jpg/chat-digest/blob/main/README.zh-CN.md) |
| **todo-sync** | Actionable todo extractor, outbox contract & guarded QQ bot | [Repo](https://github.com/gleasonzheng-jpg/todo-sync) · [中文](https://github.com/gleasonzheng-jpg/todo-sync/blob/main/README.zh-CN.md) |

## License

[MIT](./LICENSE)
