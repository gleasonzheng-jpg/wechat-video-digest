# wechat-video-digest

一个面向 AI Agent 的**微信公众号视频与长文深度总结沉淀 Skill**：将微信公众号文章内嵌视频、腾讯视频（`v.qq.com`）、视频号或本地导出的视频/音频/图片文件，以及配套或纯图文公众号长文，转化为高密度的 6 模块 Markdown 深度笔记，自动归档至 `~/Documents/WeChat-Knowledge`（兼容 Obsidian），同步刷新总目录 `INDEX.md` 并清理临时下载媒体。

## 核心特性

- **多形态内容支持**：支持公众号内嵌视频（`video_with_article` / `video`）、纯图文公众号长文（`article`）、内嵌腾讯视频链接，以及本地保存/录屏的视频、音频与图片（`--file`）。
- **三层阶梯抓取（合规兜底）**：
  1. `scripts/fetch_wechat.py` 自动提取正文、配图与公开视频流；长视频自动用 `ffmpeg` 压缩至 720p 并按约 6 分钟切段。
  2. 遇网页受限或验证拦截时严禁绕过验证码，交由可见浏览器窗格由用户自行处理。
  3. 对视频号或受限资源无缝切换至本地 `--file` 模式接续分析。
- **多模态精读与溯源**：结合视频画面（PPT/图表/代码/字幕）、口播论点与公众号正文互证，标注绝对时间戳（如 `[V1 01:35]`）或配图编号（`[P1]`）。
- **联网事实核查与 5 级评级**：对最关键的 2～4 个论断、数据或因果声称进行联网查证，区分客观核查与主观观点（`✅` / `⚠️` / `❓` / `❌` / `💬`）。
- **固定 6 模块笔记 + 自动归档索引**：落盘到按主题分类的 Markdown 文件并自动重建 `INDEX.md`，同时仅清理 `.tmp/` 临时媒体，绝不误删用户本地原文件。

## 目录结构

```text
wechat-video-digest/
├── SKILL.md                      # Skill 主指令（6 步标准执行流程、核查标准与输出契约）
├── references/
│   └── note-template.md          # 6 模块深度笔记规范与 YAML frontmatter 模板
├── scripts/
│   ├── fetch_wechat.py           # 公众号文章/视频抓取、本地媒体准备与长视频自动分段
│   └── save_note.py              # Markdown 笔记落盘、INDEX.md 重建与临时目录安全清理
├── LICENSE
└── README.md
```

## 环境依赖

- **Python 3**（核心脚本主要使用标准库）
- **ffmpeg**（可选，推荐安装，用于长视频压缩与自动分段）
- **yt-dlp**（可选，用于部分视频流下载）

## 安装方式

将本仓库克隆或软链到你的 Agent Skills 目录中即可：

```bash
git clone https://github.com/gleasonzheng-jpg/wechat-video-digest.git

# 例如安装到 Antigravity / Gemini 配置目录
ln -s "$(pwd)/wechat-video-digest" ~/.gemini/config/skills/wechat-video-digest

# 或复制到 Claude Code / WorkBuddy 等支持 SKILL.md 规范的 skills 目录
cp -R wechat-video-digest ~/.claude/skills/wechat-video-digest
```

## 使用示例

安装后，直接向 Agent 发送公众号链接、本地导出的视频路径或混合输入即可触发：

- `帮我深度总结这篇公众号视频并归档：https://mp.weixin.qq.com/s/...`
- `把这份从微信导出的视频整理成深度笔记：/path/to/video.mp4`

也可以单独运行内置脚本调试：

```bash
# 抓取文章与媒体素材
python3 scripts/fetch_wechat.py --input "https://mp.weixin.qq.com/s/..."

# 处理本地视频/图片文件
python3 scripts/fetch_wechat.py --file "/path/to/video.mp4"

# 将撰写好的笔记落盘并更新总索引
python3 scripts/save_note.py \
  --topic "AI与技术" \
  --title "笔记标题" \
  --content-file "/path/to/note_draft.md" \
  --cleanup "/path/to/.tmp/run_id"
```

## 隐私与合规说明

- 可选 Cookie 文件默认位于 `~/.gemini/config/skills/wechat-video-digest/cookies.txt`（已加入 `.gitignore`，请勿提交到任何公开仓库）。
- 遇到平台频控或验证码时不会尝试绕过，请直接在可见浏览器中完成验证或使用本地 `--file` 模式。

## License

[MIT](./LICENSE)
