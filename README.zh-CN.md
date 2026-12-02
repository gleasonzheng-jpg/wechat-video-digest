<div align="center">

# wechat-video-digest

**面向 AI Agent 的微信公众号视频与长文深度总结 Skill（`SKILL.md`）：多模态精读、联网事实核查与 Obsidian 知识库自动归档**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)](./scripts/fetch_wechat.py)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-10B981)](./SKILL.md)
[![Obsidian](https://img.shields.io/badge/Obsidian-兼容库-7C3AED?logo=obsidian&logoColor=white)](#效果样例)

<p>
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

</div>

---

## 为什么需要它

微信公众号里的深度视频和长文常常信息密度不均、难以全文检索，还容易夹杂未经查证的论断或软广倾向。**wechat-video-digest** 能把公众号内嵌视频、腾讯视频链接、纯图文长文以及本地导出的微信视频，自动提炼为「核心结论 + 通俗降维 + 底层深挖 + 时间戳/图页溯源 + 联网核查 + 行动清单」的 6 模块笔记，直接归档至 Obsidian 兼容的知识库并刷新 `INDEX.md`。

![wechat-video-digest 架构预览](./assets/preview.svg)

---

## 核心特性与流程

- **多形态内容支持（[fetch_wechat.py](./scripts/fetch_wechat.py)）**：支持文章内嵌视频（`video_with_article`）、纯视频（`video`）、纯图文公众号长文（`article`）、内嵌腾讯视频（`v.qq.com`）以及本地导出的视频/音频/图片（`--file`，可与 `--input` 联合使用）。
- **三层阶梯合规兜底**：优先脚本抓取并用 `ffmpeg` 将长视频压缩至 720p、按约 6 分钟切段；遇频控或视频号限制时**严禁绕过验证码**，提示由用户在可见浏览器处理或通过 AirDrop 本地 `--file` 接续。
- **多模态交叉互证**：结合视频画面（PPT/图表/公式/字幕）、口播论点与公众号正文相互印证，标注绝对时间戳（`[V1 01:35]`）与配图序号（`[P1]`）。
- **5 级联网事实核查**：针对关键论断、统计数字与引用开展联网核查，明确区分客观核验与作者观点（`✅ 有据可查/主流共识` / `⚠️ 有前提条件` / `❓ 存疑/存在争议` / `❌ 存在夸大或误导` / `💬 主观观点/经验法则`）。
- **Obsidian 知识库自动维护（[save_note.py](./scripts/save_note.py)）**：按一级主题归档至 `~/Documents/WeChat-Knowledge/<主题>/`，基于 YAML frontmatter 重建 `INDEX.md`，并只清理 `.tmp/<run_id>` 临时文件。

```mermaid
flowchart LR
    A["公众号链接 / 腾讯视频 / 本地 --file"] --> B["1. fetch_wechat.py (三层阶梯提取)"]
    B --> C["2. 多模态精读 (画面 + 口播 + 正文)"]
    C --> D["3. 联网事实核查 (5 级客观评级)"]
    D --> E["4. 撰写 6 模块深度笔记 (note-template.md)"]
    E --> F["5. save_note.py -> 重建 INDEX.md 并清理 .tmp"]
```

---

## 效果样例

<details>
<summary>查看生成的 6 模块 Markdown 深度笔记结构示例（脱敏合成样例）</summary>

```markdown
---
title: "Agent 记忆系统架构实战拆解"
source_title: "<原公众号文章或视频标题>"
author: "<公众号名称>"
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

# Agent 记忆系统架构实战拆解

> **内容信息**：公众号/作者 `<公众号名称>` · 形态 `图文+视频` · 来源 [原文链接](https://mp.weixin.qq.com/s/...) · 核查评级 **`⚠️ 基本成立但有前提`**

## 1. 核心结论与结构化框架
- 一句话结论 + 完整逻辑脉络与核心概念表...

## 2. 通俗降维解释
- 用日常类比解释情景记忆与语义记忆的分层取舍...

## 3. 底层逻辑与原理深挖
- 补齐视频省略的延迟/Token 开销权衡与常见失效边界...

## 4. 关键证据、画面要点与溯源
- `[V1 04:12]` 演示画面中 KV-Cache 复用与外置向量库延迟对比...
- `[P2]` 文章配图中的基准测试数据与口播论断交叉印证...

## 5. 事实核查与批判性审视
| 关键论断 | 评级 | 核查依据 |
|---|---|---|
| 论断 A（某延迟下降比例） | ⚠️ 有前提条件 | 仅在热缓存单租户工作负载下成立 |
| 论断 B（引用的论文实验结论） | ✅ 有据可查/主流共识 | 经查证与原论文/官方文档一致 |

## 6. 可落地行动清单与避坑指南
- 可直接执行的检查项与适用边界提醒...
```

</details>

---

## 环境依赖

| 依赖 | 是否必需 | 说明 |
|---|---|---|
| **Python 3** | 必需 | 核心脚本主要基于 Python 3 标准库实现 |
| **ffmpeg** | 推荐安装 | 用于长视频 720p 压缩与约 6 分钟自动分段（`--chunk-seconds 360`） |
| **yt-dlp** | 可选 | 用于抓取部分外嵌视频流 |

---

## 快速开始

### 1. 安装到 Agent Skills 目录

```bash
git clone https://github.com/gleasonzheng-jpg/wechat-video-digest.git

# 软链到 Antigravity / Gemini 配置目录
ln -s "$(pwd)/wechat-video-digest" ~/.gemini/config/skills/wechat-video-digest

# 或复制到 Claude Code / WorkBuddy
cp -R wechat-video-digest ~/.claude/skills/wechat-video-digest
```

### 2. 在对话中直接触发

- `帮我深度总结这篇公众号视频并归档：https://mp.weixin.qq.com/s/...`
- `把这份从微信导出的视频整理成深度笔记：/path/to/video.mp4`

### 3. 单独运行脚本调试

```bash
# 抓取文章正文、配图与内嵌视频
python3 scripts/fetch_wechat.py --input "https://mp.weixin.qq.com/s/..."

# 处理本地导出的视频/音频/图片（可与 --input 搭配使用）
python3 scripts/fetch_wechat.py --file "/path/to/video.mp4"

# 将 6 模块笔记落盘并重建 INDEX.md
python3 scripts/save_note.py \
  --topic "AI与技术" \
  --title "Agent-记忆系统拆解" \
  --content-file "/path/to/.tmp/run_id/note_draft.md" \
  --cleanup "/path/to/.tmp/run_id"
```

---

## 目录结构

```text
wechat-video-digest/
├── SKILL.md                      # Skill 主指令（6 步流程、核查标准与合规边界）
├── assets/
│   └── preview.svg               # 架构预览图
├── references/
│   └── note-template.md          # 6 模块深度笔记规范与 YAML frontmatter 模板
├── scripts/
│   ├── fetch_wechat.py           # 公众号文章/视频抓取、本地媒体准备与 ffmpeg 分段
│   └── save_note.py              # 笔记落盘、INDEX.md 重建与临时目录安全清理
├── LICENSE
├── README.md
└── README.zh-CN.md
```

---

## 隐私与合规边界

- 可选 Netscape Cookie 文件位于 `~/.gemini/config/skills/wechat-video-digest/cookies.txt`（已加入 `.gitignore`，切勿提交公开仓库）。
- **严禁绕过验证码或反爬校验**：触发访问验证时停下交由用户在可见窗格验证，或使用本地 `--file` 接续。
- 清理步骤只删除 `.tmp/<run_id>` 临时目录，绝不删除用户本地原始素材。

---

## 系列 Skill 导航

完整合集见 [gleasonzheng-jpg](https://github.com/gleasonzheng-jpg)：

| Skill | 核心功能 | 传送门 |
|---|---|---|
| **prompt-enhancer** | 结构化提示词增强器与确定性自检 | [仓库](https://github.com/gleasonzheng-jpg/prompt-enhancer/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/prompt-enhancer) |
| **wechat-video-digest** | 微信公众号视频与长文深度总结沉淀（Obsidian） | [仓库](./README.zh-CN.md) · [English](./README.md) |
| **xhs-science-digest** | 小红书科普视频与图文深度核查沉淀（Obsidian） | [仓库](https://github.com/gleasonzheng-jpg/xhs-science-digest/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/xhs-science-digest) |
| **chat-digest** | 微信 / QQ 跨平台本地聊天日报与信号提取 | [仓库](https://github.com/gleasonzheng-jpg/chat-digest/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/chat-digest) |
| **todo-sync** | 聊天待办自动抽取去重、标准 outbox 与 QQ 官方机器人 | [仓库](https://github.com/gleasonzheng-jpg/todo-sync/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/todo-sync) |

## License

[MIT](./LICENSE)
