#!/usr/bin/env python3
"""Save a structured Markdown note into ~/Documents/WeChat-Knowledge,
rebuild INDEX.md from all notes' YAML frontmatter, and safely clean temp media.
"""

import argparse
import datetime
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_KB_ROOT = Path.home() / "Documents" / "WeChat-Knowledge"


def sanitize_filename(name: str, max_len: int = 60) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "-", name).strip(" .-_")
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    if not cleaned:
        cleaned = "untitled-note"
    return cleaned[:max_len].rstrip(" .-_")


def parse_frontmatter(text: str) -> Dict[str, object]:
    """Minimal dependency-free parser for standard YAML frontmatter."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if not m:
        return {}
    block = m.group(1)
    data: Dict[str, object] = {}
    current_list_key: str = ""
    for raw_line in block.splitlines():
        line = raw_line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        list_match = re.match(r"^\s*-\s+(.*)$", line)
        if list_match and current_list_key:
            val = list_match.group(1).strip().strip('"').strip("'")
            existing = data.setdefault(current_list_key, [])
            if isinstance(existing, list):
                existing.append(val)
            continue
        kv_match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if kv_match:
            key = kv_match.group(1).strip()
            val = kv_match.group(2).strip()
            if val == "":
                data[key] = []
                current_list_key = key
            elif val.startswith("[") and val.endswith("]"):
                items = [
                    x.strip().strip('"').strip("'")
                    for x in val[1:-1].split(",")
                    if x.strip()
                ]
                data[key] = items
                current_list_key = ""
            else:
                data[key] = val.strip('"').strip("'")
                current_list_key = ""
    return data


def escape_md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def rebuild_index(kb_root: Path) -> Tuple[Path, int]:
    """Scan all topic subdirectories and rebuild INDEX.md deterministically."""
    notes_by_domain: Dict[str, List[Dict[str, str]]] = {}
    total_notes = 0

    for md_path in sorted(kb_root.rglob("*.md")):
        rel = md_path.relative_to(kb_root)
        # Skip root-level files (INDEX.md, README.md) and hidden folders (.tmp, .obsidian)
        if len(rel.parts) < 2 or any(part.startswith(".") for part in rel.parts):
            continue
        try:
            content = md_path.read_text(encoding="utf-8")
        except Exception:
            continue
        fm = parse_frontmatter(content)
        domain = str(fm.get("domain") or rel.parts[0]).strip() or rel.parts[0]
        title = str(fm.get("title") or md_path.stem).strip()
        content_type = str(
            fm.get("content_type") or fm.get("note_type") or "公众号视频"
        ).strip()
        author = str(fm.get("author") or "未知").strip()
        date_saved = str(fm.get("date_saved") or md_path.stem[:10]).strip()
        fact_check = str(fm.get("fact_check") or "-").strip()
        tags_raw = fm.get("tags") or []
        if isinstance(tags_raw, list):
            tags_str = " ".join(f"`#{t}`" for t in tags_raw if t)
        else:
            tags_str = str(tags_raw)

        rel_posix = rel.as_posix()
        notes_by_domain.setdefault(domain, []).append(
            {
                "date": date_saved,
                "title": title,
                "rel_path": rel_posix,
                "content_type": content_type,
                "author": author,
                "fact_check": fact_check,
                "tags": tags_str,
            }
        )
        total_notes += 1

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines: List[str] = [
        "# 微信公众号知识库总索引",
        "",
        f"> 自动维护 · 共收录 **{total_notes}** 篇深度笔记 · 覆盖 **{len(notes_by_domain)}** 个主题 · 最近更新 `{now_str}`",
        "",
        "可用 **Obsidian** 直接打开本目录（`~/Documents/WeChat-Knowledge`）作为 Vault，支持双向链接、YAML 属性筛选与全局标签检索。",
        "",
    ]

    if not notes_by_domain:
        lines.extend(
            [
                "## 暂无笔记",
                "",
                "在 Antigravity 对话中发送微信公众号视频链接（`mp.weixin.qq.com`）、视频号/本地保存视频或公众号文章链接，并说「总结这个公众号视频」即可自动生成并归档第一篇笔记。",
                "",
            ]
        )
    else:
        lines.append("## 主题导航")
        lines.append("")
        for domain in sorted(notes_by_domain.keys()):
            count = len(notes_by_domain[domain])
            lines.append(f"- **{domain}**（{count} 篇）")
        lines.append("")

        for domain in sorted(notes_by_domain.keys()):
            items = sorted(
                notes_by_domain[domain],
                key=lambda x: (x["date"], x["title"]),
                reverse=True,
            )
            lines.append(f"## {domain}")
            lines.append("")
            lines.append("| 日期 | 标题 | 形态 | 公众号/作者 | 核查评级 | 标签 |")
            lines.append("|---|---|---|---|---|---|")
            for item in items:
                link = f"[{escape_md_cell(item['title'])}](./{item['rel_path']})"
                lines.append(
                    f"| {escape_md_cell(item['date'])} "
                    f"| {link} "
                    f"| {escape_md_cell(item['content_type'])} "
                    f"| {escape_md_cell(item['author'])} "
                    f"| {escape_md_cell(item['fact_check'])} "
                    f"| {item['tags']} |"
                )
            lines.append("")

    index_path = kb_root / "INDEX.md"
    index_path.write_text("\n".join(lines), encoding="utf-8")
    return index_path, total_notes


def safe_cleanup_workdir(workdir_str: str, kb_root: Path) -> bool:
    """Only delete directories strictly inside <kb_root>/.tmp/."""
    if not workdir_str:
        return False
    tmp_root = (kb_root / ".tmp").resolve()
    target = Path(workdir_str).expanduser().resolve()
    try:
        rel = target.relative_to(tmp_root)
    except ValueError:
        return False
    if not rel.parts or target == tmp_root or not target.exists():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return not target.exists()


def main() -> None:
    parser = argparse.ArgumentParser(description="Save WeChat note and rebuild INDEX.md.")
    parser.add_argument("--kb-root", default=str(DEFAULT_KB_ROOT), help="Knowledge base root.")
    parser.add_argument("--topic", help="Topic directory name (e.g. AI与技术).")
    parser.add_argument("--title", help="Clean note title for filename.")
    parser.add_argument("--content-file", help="Path to Markdown content file.")
    parser.add_argument("--stdin", action="store_true", help="Read Markdown content from stdin.")
    parser.add_argument(
        "--date",
        default=datetime.date.today().strftime("%Y-%m-%d"),
        help="Date prefix YYYY-MM-DD.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Overwrite if file exists.")
    parser.add_argument("--cleanup", help="Temp workdir inside <kb-root>/.tmp/ to remove.")
    parser.add_argument(
        "--rebuild-only",
        action="store_true",
        help="Only initialize directory and rebuild INDEX.md without writing a note.",
    )
    args = parser.parse_args()

    kb_root = Path(args.kb_root).expanduser().resolve()
    kb_root.mkdir(parents=True, exist_ok=True)

    saved_path: str = ""
    if not args.rebuild_only:
        if not args.topic or not args.title:
            print(
                json.dumps(
                    {"status": "error", "error": "保存笔记时必须提供 --topic 和 --title。"},
                    ensure_ascii=False,
                )
            )
            sys.exit(1)

        if args.stdin:
            content = sys.stdin.read()
        elif args.content_file:
            content = Path(args.content_file).expanduser().read_text(encoding="utf-8")
        else:
            print(
                json.dumps(
                    {"status": "error", "error": "必须提供 --content-file 或 --stdin。"},
                    ensure_ascii=False,
                )
            )
            sys.exit(1)

        topic_dir = kb_root / sanitize_filename(args.topic, max_len=30)
        topic_dir.mkdir(parents=True, exist_ok=True)

        base_name = f"{args.date}-{sanitize_filename(args.title)}"
        out_path = topic_dir / f"{base_name}.md"
        if out_path.exists() and not args.overwrite:
            counter = 2
            while (topic_dir / f"{base_name}-{counter}.md").exists():
                counter += 1
            out_path = topic_dir / f"{base_name}-{counter}.md"

        out_path.write_text(content.rstrip() + "\n", encoding="utf-8")
        saved_path = str(out_path)

    index_path, total_notes = rebuild_index(kb_root)
    cleaned = safe_cleanup_workdir(args.cleanup or "", kb_root)

    print(
        json.dumps(
            {
                "status": "ok",
                "saved_path": saved_path,
                "index_path": str(index_path),
                "total_notes": total_notes,
                "cleaned_workdir": cleaned,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
