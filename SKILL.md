---
name: wechat-video-digest
description: >-
  Use this skill when the user wants to summarize, analyze, fact-check, or archive
  a WeChat Official Account (微信公众号) video, WeChat article (mp.weixin.qq.com)
  with embedded video or pure graphic-text content, embedded Tencent Video
  (v.qq.com), WeChat Channels (视频号) video, or locally saved WeChat video/image/audio
  files into their local Markdown knowledge base (~/Documents/WeChat-Knowledge).
---

# 微信公众号视频与深度内容总结沉淀（wechat-video-digest）

将微信公众号**文章内嵌视频**、**视频号/本地导出视频**以及**配套或纯图文公众号长文**转化为「核心提炼清晰 + 通俗降维 + 底层机制深挖 + 经联网核验 + 可落地行动」的高密度 Markdown 深度笔记，在对话中直接呈现，并自动归档至 `~/Documents/WeChat-Knowledge`（兼容 Obsidian），同步更新总目录索引 `INDEX.md` 且自动清理临时下载媒体。

## 核心配置

- **知识库根目录**：`~/Documents/WeChat-Knowledge`
- **总索引文件**：`~/Documents/WeChat-Knowledge/INDEX.md`
- **临时工作目录**：`~/Documents/WeChat-Knowledge/.tmp/<run_id>`（分析落盘后自动删除）
- **可选 Cookie 文件**：`~/.gemini/config/skills/wechat-video-digest/cookies.txt`（若存在会自动加载）
- **笔记模板规范**：[note-template.md](./references/note-template.md)

## 标准执行流程（6 步）

### 第 1 步：抓取与准备素材（三层阶梯兜底）

优先调用 [fetch_wechat.py](./scripts/fetch_wechat.py) 提取素材：

- **输入为微信公众号文章链接、腾讯视频链接或视频号链接时**：
  ```bash
  python3 ~/.gemini/config/skills/wechat-video-digest/scripts/fetch_wechat.py \
    --input "<用户发来的原文或链接>"
  ```
- **输入为本地保存的视频、音频或图片文件时**（支持传入多个 `--file`）：
  ```bash
  python3 ~/.gemini/config/skills/wechat-video-digest/scripts/fetch_wechat.py \
    --file "/path/to/video_or_img1" [--file "/path/to/img2"]
  ```
- **同时拥有原公众号文章链接与本地导出的视频文件时**（例如文章正文可抓、但内嵌视频号需本地兜底）：
  ```bash
  python3 ~/.gemini/config/skills/wechat-video-digest/scripts/fetch_wechat.py \
    --input "<原公众号链接>" \
    --file "/path/to/exported_video.mp4"
  ```

根据脚本输出的 JSON `status` 与 `note_type` 分流处理：
1. **`status == "ok"`**：直接使用返回的 `media_files` 与 `article_text_file`（如有）及 `metadata` 进入第 2 步。
2. **`status == "need_browser_or_local"`**：
   - **若 `looks_blocked == true`（触发微信访问频控、`环境异常` 验证码或权限拦截）**：**严禁绕过任何验证码或反爬校验**。如实向用户说明情况，优先请用户用 `browser` 窗格自行完成验证，或直接保存/录屏视频及文章截图并通过隔空投送（AirDrop）传到 Mac 后用 `--file` 模式接续。
   - **若 `note_type == "videosnap_article"` 或 `note_type == "channels_video"`（视频号卡片或视频号链接）**：向用户说明视频号通常不直接暴露公开 MP4 视频流，请用户在微信中保存视频或录屏并隔空投送至 Mac 后通过 `--file`（可同时附带原链接 `--input`）传入；若 `article_text_file` 已提取出公众号正文，同时询问或按需先基于文章正文进行精读。
   - **其他网页受限或未抓全情形**：可尝试使用 `browser` subagent（`Model: "flash"`）打开 `resolved_url` 查看完整页面正文、图集或视频播放状态（若出现验证/登录提示，同样暂停并交由用户在可见窗格亲自处理，**绝不绕过验证码**）；若网页仍受限，则引导用户提供本地视频或截图走 `--file` 模式。

### 第 2 步：多模态精读（视频画面 + 口播 + 公众号正文）

- 逐一使用 `read_file` 读取 `media_files` 列表中的每个视频/音频/图片文件（较长视频已自动用 `ffmpeg` 压缩至 720p 并按约 6 分钟切段），同时若 `article_text_file` 非空，务必使用 `read_file` 通读完整公众号正文。
- **视频内容重点捕捉**：口播核心论点、画面中的 PPT/图表/公式/代码/字幕演示、关键论据对应的**绝对时间戳**（分段视频需加上该段 `start_sec` 换算回原视频时间；若文章含多段视频，标注 `[V1 01:35]`、`[V2 00:42]`）。
- **图文与正文协同**：当文章既有视频又有配套正文（`video_with_article`）时，将视频口播细节与正文数据/背景/延伸阅读互证互补；遇到纯公众号图文文章（`note_type == "article"`）时，结合完整正文与已下载的关键配图（标注 `[P1]`、`[P2]`）进行结构化精读。

### 第 3 步：联网事实核查与批判性审视

- 针对视频或文章中**最关键的 2～4 个事实论断、统计数字、因果声称、论文/报告引用或行业判断**，使用 `search_web` 查证权威来源（学术文献、官方财报/统计公报、行业权威媒体或技术文档等）。
- 明确区分客观事实核查与主观观点分析：
  - `✅ 有据可查/主流共识`：有可靠一手数据、官方资料或权威共识支持
  - `⚠️ 有前提条件`：基本成立，但原内容省略了适用范围、时间窗口、样本条件或边界限制
  - `❓ 存疑/存在争议`：目前证据不足、多方数据打架或尚无业界/学界定论
  - `❌ 存在夸大或误导`：与现有可靠事实矛盾、偷换概念或明显标题党
  - `💬 主观观点/经验法则`：属于作者个人研判、商业直觉或方法论偏好，客观评估其逻辑与局限
- 若原内容存在商业推广、带货、利益相关倾向或过度简化，在报告中客观标注提醒。

### 第 4 步：按 6 模块模板撰写深度笔记

开始撰写前先阅读 [note-template.md](./references/note-template.md)，严格落实全部 6 大固定模块与 YAML frontmatter 字段：
1. 核心结论与结构化框架（一句话结论 + 逻辑脉络 + 关键概念与核心数据）
2. 通俗降维解释（少黑话、多类比，外行 30 秒秒懂）
3. 底层逻辑与原理深挖（补齐受篇幅限制略过的因果链、机制与关键变量约束）
4. 关键证据、画面要点与溯源（时间戳/视频编号/图页号、口播与正文互证、文献或出处线索）
5. 事实核查与批判性审视（逐条评级 + 权威参考链接 + 原内容盲区）
6. 可落地行动清单与避坑指南（具体可执行做法 + 避坑与边界提醒）

**写作约束**：高信息密度、层次清爽、绝不凑字数；未在原视频/正文出现且未经核查的数据、论文或出处绝不编造。

### 第 5 步：自动归档、更新总索引与清理临时文件

将写好的完整 Markdown 内容先写入 `<workdir>/note_draft.md`（若无 `workdir` 可通过 `--stdin`），再运行 [save_note.py](./scripts/save_note.py)：

```bash
python3 ~/.gemini/config/skills/wechat-video-digest/scripts/save_note.py \
  --topic "<一级主题目录，如：AI与技术>" \
  --title "<简洁清晰的笔记标题>" \
  --content-file "<workdir>/note_draft.md" \
  --cleanup "<workdir>"
```

验证输出 JSON 中：
- `saved_path` 已成功生成；
- `index_path`（`INDEX.md`）已刷新；
- `cleaned_workdir` 为 `true`（仅清理 `~/Documents/WeChat-Knowledge/.tmp/` 下的临时下载文件，**绝不删除**用户自行传入的本地文件）。

### 第 6 步：对话直接呈现与文件链接

在最终回复中：
1. **直接展示完整的 6 模块深度笔记**（让用户在当前对话即可顺畅读完）；
2. 在文末给出可点击的本地文件链接：新建的 Markdown 笔记与总索引 `INDEX.md`。
