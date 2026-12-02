#!/usr/bin/env python3
"""Fetch and prepare WeChat Official Account videos, articles, and local media.

Supports:
1. WeChat Official Account article links (mp.weixin.qq.com) containing:
   - Native mpvideo / videoPageInfos / mp_video_trans_info MP4 streams
   - Native wxv_... video IDs via mp/videoplayer API
   - Embedded Tencent Video (v.qq.com) via yt-dlp
   - Embedded WeChat Channels cards (<mp-common-videosnap>) detection
   - Pure graphic-text articles (#js_content text + images)
2. Direct Tencent Video URLs (v.qq.com) via yt-dlp
3. WeChat Channels (视频号) URLs (guided local fallback)
4. Local video, image, or audio files (--file), also combinable with --input

Outputs a single JSON object to stdout describing extracted metadata, article text file,
and ready-to-read media file paths inside ~/Documents/WeChat-Knowledge/.tmp/<run_id>.
"""

import argparse
import datetime
import html
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_KB_ROOT = Path.home() / "Documents" / "WeChat-Knowledge"
DEFAULT_COOKIES_FILE = (
    Path.home() / ".gemini" / "config" / "skills" / "wechat-video-digest" / "cookies.txt"
)

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".aac", ".ogg"}

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

URL_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("mp_article", re.compile(r"https?://mp\.weixin\.qq\.com/[^\s\"'<>，。！？、）】》]*")),
    ("vqq", re.compile(r"https?://v\.qq\.com/[^\s\"'<>，。！？、）】》]*")),
    (
        "channels",
        re.compile(r"https?://(?:channels|finder)\.weixin\.qq\.com/[^\s\"'<>，。！？、）】》]*"),
    ),
    (
        "weixin_other",
        re.compile(r"https?://(?:[a-zA-Z0-9-]+\.)?weixin\.qq\.com/[^\s\"'<>，。！？、）】》]*"),
    ),
]

BLOCK_MARKERS_CAPTCHA = (
    "wappoc_appmsgcaptcha",
    "secitptpage",
    "当前环境异常",
    "环境异常",
    "完成验证后即可继续访问",
)

BLOCK_MARKERS_UNAVAILABLE = (
    "此内容因违规无法查看",
    "该内容已被发布者删除",
    "此账号已被屏蔽",
    "请在微信客户端打开链接",
)


def find_bin(name: str) -> Optional[str]:
    found = shutil.which(name)
    if found:
        return found
    local_candidate = Path.home() / ".local" / "bin" / name
    if local_candidate.exists() and os.access(local_candidate, os.X_OK):
        return str(local_candidate)
    return None


def extract_wechat_url(raw_text: str) -> Tuple[Optional[str], str]:
    """Extract WeChat/Tencent URL and classify its kind."""
    if not raw_text:
        return None, "unknown"
    for kind, pattern in URL_PATTERNS:
        m = pattern.search(raw_text)
        if m:
            url = m.group(0).rstrip(".,;:!?)]}>，。；：！？】》")
            url = url.replace("&amp;", "&")
            return url, kind
    return None, "unknown"


def build_opener(cookies_path: Optional[Path]) -> urllib.request.OpenerDirector:
    """Create urllib opener optionally backed by a Netscape cookies.txt file."""
    if cookies_path and cookies_path.exists():
        try:
            cj = http.cookiejar.MozillaCookieJar(str(cookies_path))
            cj.load(ignore_discard=True, ignore_expires=True)
            return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        except Exception:
            pass
    return urllib.request.build_opener()


def unescape_js_text(text: str) -> str:
    """Decode WeChat inline JS hex/slash escapes and double-escaped HTML entities."""
    if not text:
        return ""
    replacements = (
        ("\\x26", "&"),
        ("\\x2f", "/"),
        ("\\x2F", "/"),
        ("\\x3d", "="),
        ("\\x3D", "="),
        ("\\x3c", "<"),
        ("\\x3C", "<"),
        ("\\x3e", ">"),
        ("\\x3E", ">"),
        ("\\x22", '"'),
        ("\\x27", "'"),
        ("\\/", "/"),
    )
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    out = html.unescape(out)
    out = html.unescape(out)
    return out


def _normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    return url


def _is_ignored_image_url(url: str, width_attr: str = "", height_attr: str = "") -> bool:
    lower = url.lower()
    if not lower.startswith("http"):
        return True
    if "res.wx.qq.com/mmbizwap/" in lower:
        return True
    if any(tok in lower for tok in ("qrcode", "headimg", "wx_fmt=svg")):
        return True
    for dim in (width_attr, height_attr):
        if dim.isdigit() and 0 < int(dim) <= 32:
            return True
    return False


class WeChatArticleParser(HTMLParser):
    """Extract #js_content text, images, videosnap cards, iframes, and video tags."""

    BLOCK_END_TAGS = {"p", "section", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "tr", "div"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_js_content = False
        self.js_content_depth = 0
        self.skip_depth = 0

        self.in_title_el = False
        self.title_chunks: List[str] = []
        self.in_author_el = False
        self.author_chunks: List[str] = []

        self.text_chunks: List[str] = []
        self.images: List[str] = []
        self._seen_images: set = set()

        self.videosnaps: List[Dict[str, str]] = []
        self._seen_videosnaps: set = set()

        self.iframe_urls: List[str] = []
        self.iframe_mpvids: List[str] = []
        self.direct_tag_videos: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag_l in ("script", "style"):
            self.skip_depth += 1
            return

        if tag_l == "h1" and attr_map.get("id") == "activity-name":
            self.in_title_el = True
        if attr_map.get("id") == "js_name":
            self.in_author_el = True

        if tag_l == "div":
            if self.in_js_content:
                self.js_content_depth += 1
            elif attr_map.get("id") == "js_content":
                self.in_js_content = True
                self.js_content_depth = 1

        if tag_l == "mp-common-videosnap":
            snap_id = attr_map.get("data-id", "").strip()
            nickname = (attr_map.get("data-nickname") or attr_map.get("data-username") or "").strip()
            desc = (attr_map.get("data-desc") or attr_map.get("data-title") or "").strip()
            cover = _normalize_url(unescape_js_text(attr_map.get("data-coverurl", "")))
            key = (snap_id, desc)
            if key not in self._seen_videosnaps:
                self._seen_videosnaps.add(key)
                self.videosnaps.append(
                    {
                        "id": snap_id,
                        "author": html.unescape(nickname),
                        "title": html.unescape(desc),
                        "cover_url": cover,
                    }
                )

        if tag_l == "iframe":
            mpvid = attr_map.get("data-mpvid", "").strip()
            if mpvid and mpvid not in self.iframe_mpvids:
                self.iframe_mpvids.append(mpvid)
            src = _normalize_url(unescape_js_text(attr_map.get("data-src") or attr_map.get("src") or ""))
            if src and any(
                hint in src
                for hint in ("v.qq.com", "mp.weixin.qq.com/mp/readtemplate", "videoplayer")
            ):
                if src not in self.iframe_urls:
                    self.iframe_urls.append(src)

        if tag_l in ("video", "source"):
            v_src = _normalize_url(unescape_js_text(attr_map.get("data-src") or attr_map.get("src") or ""))
            if v_src.startswith("http") and v_src not in self.direct_tag_videos:
                self.direct_tag_videos.append(v_src)

        if self.in_js_content and self.skip_depth == 0:
            if tag_l == "br":
                self.text_chunks.append("\n")
            elif tag_l in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self.text_chunks.append("\n\n")
            elif tag_l == "li":
                self.text_chunks.append("\n- ")
            elif tag_l == "img":
                img_url = _normalize_url(
                    unescape_js_text(attr_map.get("data-src") or attr_map.get("src") or "")
                )
                if img_url and not _is_ignored_image_url(
                    img_url, attr_map.get("width", ""), attr_map.get("height", "")
                ):
                    if img_url not in self._seen_images:
                        self._seen_images.add(img_url)
                        self.images.append(img_url)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style"):
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return

        if tag_l == "h1" and self.in_title_el:
            self.in_title_el = False
        if self.in_author_el and tag_l in ("a", "span", "strong", "div"):
            self.in_author_el = False

        if self.in_js_content:
            if self.skip_depth == 0 and tag_l in self.BLOCK_END_TAGS:
                self.text_chunks.append("\n")
            if tag_l == "div":
                self.js_content_depth -= 1
                if self.js_content_depth <= 0:
                    self.in_js_content = False

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_title_el:
            self.title_chunks.append(data)
        if self.in_author_el:
            self.author_chunks.append(data)
        if self.in_js_content:
            self.text_chunks.append(data)


def _get_meta_values(page_html: str, prop_or_name: str) -> List[str]:
    pattern = re.compile(
        r'<meta[^>]+(?:property|name)=["\']'
        + re.escape(prop_or_name)
        + r'["\'][^>]+content=["\']([^"\']*)["\']',
        re.IGNORECASE,
    )
    alt_pattern = re.compile(
        r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']'
        + re.escape(prop_or_name)
        + r'["\']',
        re.IGNORECASE,
    )
    vals = [html.unescape(x.strip()) for x in pattern.findall(page_html)]
    if not vals:
        vals = [html.unescape(x.strip()) for x in alt_pattern.findall(page_html)]
    return [v for v in vals if v]


def _extract_js_string_var(page_html: str, var_names: Tuple[str, ...]) -> str:
    for name in var_names:
        patterns = (
            rf"(?:var|let|const|window\.)?\s*{re.escape(name)}\s*=\s*(['\"])(.*?)\1",
            rf"(?:var|let|const|window\.)?\s*{re.escape(name)}\s*=\s*htmlDecode\(\s*(['\"])(.*?)\1\s*\)",
        )
        for pat in patterns:
            m = re.search(pat, page_html, re.DOTALL)
            if m:
                val = unescape_js_text(m.group(2)).strip()
                if val:
                    return val
    return ""


def _extract_balanced_bracket(text: str, start_idx: int) -> Optional[str]:
    """Return balanced [...] slice starting at start_idx, respecting strings."""
    if start_idx < 0 or start_idx >= len(text) or text[start_idx] != "[":
        return None
    depth = 0
    in_quote: Optional[str] = None
    escaped = False
    for idx in range(start_idx, len(text)):
        ch = text[idx]
        if escaped:
            escaped = False
            continue
        if in_quote:
            if ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'"):
            in_quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[start_idx : idx + 1]
    return None


def _select_best_trans_variant(variants: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    valid = [v for v in variants if str(v.get("url", "")).startswith("http")]
    if not valid:
        return None
    under_1080 = [v for v in valid if 0 < int(v.get("height") or 0) <= 1080]
    if under_1080:
        return max(
            under_1080,
            key=lambda v: (
                int(v.get("width") or 0) * int(v.get("height") or 0),
                int(v.get("video_quality_level") or 0),
                -int(v.get("filesize") or 0),
            ),
        )
    above_720 = [v for v in valid if int(v.get("height") or 0) >= 720]
    if above_720:
        return min(
            above_720,
            key=lambda v: (
                int(v.get("height") or 0),
                -int(v.get("video_quality_level") or 0),
            ),
        )
    return max(
        valid,
        key=lambda v: (
            int(v.get("video_quality_level") or 0),
            int(v.get("filesize") or 0),
        ),
    )


def _parse_trans_info_array(array_src: str) -> List[Dict[str, Any]]:
    """Parse a mp_video_trans_info JS/JSON array into normalized variant dicts."""
    # Pre-clean hex escapes except quotes so strict json.loads succeeds on WeChat SSR JSON.
    pre_json = array_src
    for old, new in (
        ("\\x26", "&"),
        ("\\x2f", "/"),
        ("\\x2F", "/"),
        ("\\x3d", "="),
        ("\\x3D", "="),
        ("\\x3c", "<"),
        ("\\x3C", "<"),
        ("\\x3e", ">"),
        ("\\x3E", ">"),
        ("\\x27", "'"),
        ("\\/", "/"),
    ):
        pre_json = pre_json.replace(old, new)

    variants: List[Dict[str, Any]] = []
    try:
        parsed = json.loads(pre_json)
        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict) and item.get("url"):
                    url = _normalize_url(unescape_js_text(str(item.get("url", ""))))
                    variants.append(
                        {
                            "url": url,
                            "width": int(item.get("width") or 0),
                            "height": int(item.get("height") or 0),
                            "video_quality_level": int(item.get("video_quality_level") or 0),
                            "filesize": int(item.get("filesize") or 0),
                            "duration_ms": int(item.get("duration_ms") or 0),
                        }
                    )
            if variants:
                return variants
    except Exception:
        pass

    # Fallback: parse JS object literals ({ url: '...', width: 1280, ... }) via regex.
    for obj_m in re.finditer(r"\{[^{}]*\}", array_src, re.DOTALL):
        obj_txt = obj_m.group(0)
        url_m = re.search(r"""["']?url["']?\s*:\s*(['"])(.*?)\1""", obj_txt, re.DOTALL)
        if not url_m:
            continue
        url = _normalize_url(unescape_js_text(url_m.group(2)))
        if not url.startswith("http"):
            continue

        def _num(field: str) -> int:
            fm = re.search(rf"""["']?{field}["']?\s*:\s*["']?(\d+)["']?""", obj_txt)
            return int(fm.group(1)) if fm else 0

        variants.append(
            {
                "url": url,
                "width": _num("width"),
                "height": _num("height"),
                "video_quality_level": _num("video_quality_level"),
                "filesize": _num("filesize"),
                "duration_ms": _num("duration_ms"),
            }
        )
    return variants


def _video_url_stem(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    path_stem = re.sub(r"\.f\d+\.mp4$", "", parsed.path, flags=re.IGNORECASE)
    return f"{parsed.netloc.lower()}{path_stem}"


def _extract_mp_video_candidates(
    page_html: str, direct_tag_videos: List[str]
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    seen_stems: set = set()

    # 1. Extract best variant from each mp_video_trans_info array.
    for m in re.finditer(r"""["']?mp_video_trans_info["']?\s*:\s*\[""", page_html):
        bracket_idx = m.end() - 1
        arr_src = _extract_balanced_bracket(page_html, bracket_idx)
        if not arr_src:
            continue
        variants = _parse_trans_info_array(arr_src)
        best = _select_best_trans_variant(variants)
        if not best:
            continue
        stem = _video_url_stem(best["url"])
        if stem in seen_stems:
            continue
        seen_stems.add(stem)

        ctx_start = max(0, m.start() - 1200)
        ctx_end = min(len(page_html), m.end() + len(arr_src) + 400)
        ctx = page_html[ctx_start:ctx_end]
        vid_m = re.search(r"wxv_[0-9a-zA-Z_]{10,}", ctx)
        best["vid"] = vid_m.group(0).replace("\\", "") if vid_m else ""
        candidates.append(best)

    # 2. Fallback scan for standalone mpvideo.qpic.cn URLs not already covered.
    unescaped_html = unescape_js_text(page_html)
    for m in re.finditer(r"""https?://mpvideo\.qpic\.cn/[^\s"'<>\\]+""", unescaped_html):
        url = m.group(0).rstrip(".,;:!?)]}>")
        stem = _video_url_stem(url)
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        candidates.append({"url": url, "width": 0, "height": 0, "video_quality_level": 0, "filesize": 0, "duration_ms": 0, "vid": ""})

    # 3. Direct <video>/<source> and og:video MP4 URLs.
    extra_urls = list(direct_tag_videos) + _get_meta_values(page_html, "og:video") + _get_meta_values(page_html, "og:video:url")
    for raw_u in extra_urls:
        url = _normalize_url(unescape_js_text(raw_u))
        if not url.startswith("http"):
            continue
        stem = _video_url_stem(url)
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        candidates.append({"url": url, "width": 0, "height": 0, "video_quality_level": 0, "filesize": 0, "duration_ms": 0, "vid": ""})

    return candidates


def parse_wechat_html(page_html: str, page_url: str) -> Dict[str, Any]:
    """Parse WeChat article HTML into metadata, video candidates, text, and images."""
    parser = WeChatArticleParser()
    try:
        parser.feed(page_html)
        parser.close()
    except Exception:
        pass

    lower_html = page_html.lower()
    looks_blocked = False
    block_reason = ""
    if any(marker.lower() in lower_html for marker in BLOCK_MARKERS_CAPTCHA):
        looks_blocked = True
        block_reason = "微信返回访问频控/环境异常验证页，需在可见浏览器中自行完成验证或直接提供本地视频/截图。"
    elif any(marker.lower() in lower_html for marker in BLOCK_MARKERS_UNAVAILABLE):
        looks_blocked = True
        block_reason = "目标公众号内容当前不可公开查看（可能已删除、违规或仅限微信客户端打开）。"

    title = (
        _extract_js_string_var(page_html, ("msg_title",))
        or ( _get_meta_values(page_html, "og:title")[0] if _get_meta_values(page_html, "og:title") else "" )
        or "".join(parser.title_chunks).strip()
    )
    if not title:
        tm = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.IGNORECASE | re.DOTALL)
        if tm:
            title = html.unescape(tm.group(1).strip())
    title = re.sub(r"\s+", " ", title).strip()

    author = (
        _extract_js_string_var(page_html, ("nickname", "author"))
        or ( _get_meta_values(page_html, "author")[0] if _get_meta_values(page_html, "author") else "" )
        or "".join(parser.author_chunks).strip()
        or ( _get_meta_values(page_html, "og:article:author")[0] if _get_meta_values(page_html, "og:article:author") else "" )
    )
    author = re.sub(r"\s+", " ", author).strip() or "未知"

    desc_vals = _get_meta_values(page_html, "og:description") or _get_meta_values(page_html, "description")
    description = (
        _extract_js_string_var(page_html, ("msg_desc",))
        or (desc_vals[0] if desc_vals else "")
    ).strip()

    upload_date = ""
    ct_m = re.search(r"""(?:var\s+ct|["']?create_time["']?)\s*[:=]\s*["']?(\d{10})["']?""", page_html)
    if ct_m:
        try:
            upload_date = datetime.datetime.fromtimestamp(int(ct_m.group(1))).strftime("%Y-%m-%d")
        except Exception:
            upload_date = ""

    parsed_u = urllib.parse.urlparse(page_url)
    qs = urllib.parse.parse_qs(parsed_u.query)
    biz = (qs.get("__biz") or [""])[0]
    if not biz:
        bm = re.search(
            r"""(?:["']?__biz["']?\s*[:=]\s*|\bvar\s+biz\s*=\s*|__biz=)["']?([A-Za-z0-9+/=_-]+)""",
            page_html,
        )
        if bm:
            biz = bm.group(1).strip("'\"")
    mid = (qs.get("mid") or [""])[0]
    if not mid:
        mm = re.search(
            r"""(?:\bvar\s+mid\s*=\s*|["']?\bmid\b["']?\s*:\s*|\bmid=)["']?(\d+)""",
            page_html,
        )
        if mm:
            mid = mm.group(1)
    idx = (qs.get("idx") or [""])[0]
    if not idx:
        im = re.search(
            r"""(?:\bvar\s+idx\s*=\s*|["']?\bidx\b["']?\s*:\s*|\bidx=)["']?(\d+)""",
            page_html,
        )
        if im:
            idx = im.group(1)
    idx = idx or "1"

    direct_mp4_candidates = _extract_mp_video_candidates(page_html, parser.direct_tag_videos)

    wxv_ids: List[str] = []
    seen_wxv: set = set()
    for raw_vid in list(parser.iframe_mpvids) + re.findall(r"wxv_[0-9a-zA-Z_]{10,}", page_html):
        cleaned_vid = raw_vid.replace("\\", "").strip()
        if cleaned_vid and cleaned_vid not in seen_wxv:
            seen_wxv.add(cleaned_vid)
            wxv_ids.append(cleaned_vid)

    vqq_vids: List[str] = []
    seen_vqq: set = set()
    vqq_search_space = "\n".join(parser.iframe_urls) + "\n" + unescape_js_text(page_html)
    for pat in (
        r"v\.qq\.com/iframe/(?:player|preview)\.html[^\s\"'<>]*?[?&]vid=([a-zA-Z0-9]+)",
        r"v\.qq\.com/x/page/([a-zA-Z0-9]+)\.html",
        r"v\.qq\.com/x/cover/[^/\"'\s]+/([a-zA-Z0-9]+)\.html",
    ):
        for vid in re.findall(pat, vqq_search_space):
            if vid and vid not in seen_vqq:
                seen_vqq.add(vid)
                vqq_vids.append(vid)

    raw_text = "".join(parser.text_chunks)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in raw_text.splitlines()]
    cleaned_lines: List[str] = []
    blank_run = 0
    for ln in lines:
        if not ln:
            blank_run += 1
            if blank_run <= 1 and cleaned_lines:
                cleaned_lines.append("")
        else:
            blank_run = 0
            cleaned_lines.append(ln)
    article_text = "\n".join(cleaned_lines).strip()

    return {
        "title": title,
        "author": author,
        "description": description,
        "upload_date": upload_date,
        "biz": biz,
        "mid": mid,
        "idx": idx,
        "looks_blocked": looks_blocked,
        "block_reason": block_reason,
        "direct_mp4_candidates": direct_mp4_candidates,
        "wxv_ids": wxv_ids,
        "vqq_vids": vqq_vids,
        "videosnaps": parser.videosnaps,
        "article_text": article_text,
        "images": parser.images,
    }


def fetch_html(url: str, opener: urllib.request.OpenerDirector, timeout: int = 20) -> Tuple[str, str, Optional[str]]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            final_url = resp.geturl()
            raw = resp.read(4 * 1024 * 1024)
            charset = resp.headers.get_content_charset() or "utf-8"
            return final_url, raw.decode(charset, errors="replace"), None
    except urllib.error.HTTPError as exc:
        return url, "", f"HTTP {exc.code}: {exc.reason}"
    except Exception as exc:
        return url, "", str(exc)


def download_mp4_url(
    url: str,
    out_path: Path,
    opener: urllib.request.OpenerDirector,
    referer: str = "https://mp.weixin.qq.com/",
    timeout: int = 60,
) -> Optional[str]:
    """Download an MP4 stream and verify it is non-HTML media > 10 KB. Returns error string on failure."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": referer or "https://mp.weixin.qq.com/",
        },
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                return f"HTTP {status}"
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype.startswith("text/html") or ctype.startswith("application/json"):
                return f"非视频响应 Content-Type={ctype}"
            with out_path.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
        if not out_path.exists() or out_path.stat().st_size <= 10240:
            out_path.unlink(missing_ok=True)
            return "下载文件为空或过小"
        return None
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        return str(exc)


def resolve_wxv_play_url(
    vid: str,
    biz: str,
    mid: str,
    idx: str,
    article_url: str,
    opener: urllib.request.OpenerDirector,
) -> Tuple[Optional[str], Optional[str]]:
    """Query mp/videoplayer API for a wxv_... video ID."""
    params = urllib.parse.urlencode(
        {
            "action": "get_mp_video_play_url",
            "preview": "0",
            "__biz": biz,
            "mid": mid,
            "idx": idx or "1",
            "vid": vid,
            "f": "json",
        }
    )
    player_url = f"https://mp.weixin.qq.com/mp/videoplayer?{params}"
    req = urllib.request.Request(
        player_url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": article_url or "https://mp.weixin.qq.com/",
            "Accept": "application/json, text/plain, */*",
        },
    )
    try:
        with opener.open(req, timeout=15) as resp:
            raw = resp.read(1024 * 1024).decode("utf-8", errors="replace")
        data = json.loads(raw)
        url_info = data.get("url_info") or []
        if not isinstance(url_info, list) or not url_info:
            return None, f"videoplayer 未返回 url_info (vid={vid}, ret={data.get('base_resp', {}).get('ret', data.get('ret', ''))})"
        best = _select_best_trans_variant(
            [
                {
                    "url": _normalize_url(unescape_js_text(str(item.get("url", "")))),
                    "width": int(item.get("width") or 0),
                    "height": int(item.get("height") or 0),
                    "video_quality_level": int(item.get("video_quality_level") or item.get("format_id") or 0),
                    "filesize": int(item.get("filesize") or 0),
                }
                for item in url_info
                if isinstance(item, dict)
            ]
        )
        if best and best.get("url"):
            return str(best["url"]), None
        first_url = str(url_info[0].get("url", "")).strip()
        if first_url:
            return _normalize_url(unescape_js_text(first_url)), None
        return None, f"url_info 中缺少有效播放链接 (vid={vid})"
    except Exception as exc:
        return None, f"videoplayer 解析失败 (vid={vid}): {exc}"


def download_vqq_with_ytdlp(
    vqq_url: str,
    dl_dir: Path,
    idx: int,
    cookies_path: Optional[Path],
    ytdlp_bin: Optional[str],
    ffmpeg_bin: Optional[str],
) -> Tuple[Optional[Path], Dict[str, Any], Optional[str]]:
    if not ytdlp_bin:
        return None, {}, "本机未找到 yt-dlp"
    dl_dir.mkdir(parents=True, exist_ok=True)
    stem = f"vqq_{idx:02d}"
    out_tmpl = str(dl_dir / f"{stem}.%(ext)s")
    cmd = [
        ytdlp_bin,
        "--no-playlist",
        "--no-warnings",
        "--write-info-json",
        "-f",
        "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        out_tmpl,
    ]
    if ffmpeg_bin:
        cmd.extend(["--ffmpeg-location", str(Path(ffmpeg_bin).parent)])
    if cookies_path and cookies_path.exists():
        cmd.extend(["--cookies", str(cookies_path)])
    cmd.append(vqq_url)

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    video_candidates = [
        p for p in sorted(dl_dir.glob(f"{stem}.*")) if p.suffix.lower() in VIDEO_EXTS
    ]
    info_candidates = sorted(dl_dir.glob(f"{stem}*.info.json"))
    info: Dict[str, Any] = {}
    if info_candidates:
        try:
            info = json.loads(info_candidates[0].read_text(encoding="utf-8"))
        except Exception:
            info = {}

    if proc.returncode == 0 and video_candidates:
        return video_candidates[0], info, None

    err = (proc.stderr or proc.stdout or "yt-dlp 下载失败").strip()[:400]
    return None, info, err


def probe_video_duration_sec(video_path: Path, ffmpeg_bin: Optional[str]) -> Optional[float]:
    if not ffmpeg_bin:
        return None
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        return None
    hours, minutes, seconds = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return hours * 3600 + minutes * 60 + seconds


def prepare_video_for_read(
    video_path: Path,
    workdir: Path,
    ffmpeg_bin: Optional[str],
    max_mb: float,
    chunk_seconds: int,
    video_index: int = 1,
) -> List[Dict[str, Any]]:
    """Return one or more compact, slide-readable mp4 files ready for multimodal read_file."""
    size_mb = round(video_path.stat().st_size / (1024 * 1024), 2)
    duration = probe_video_duration_sec(video_path, ffmpeg_bin)

    needs_split = duration is not None and duration > (chunk_seconds + 45)
    needs_compress = size_mb > max_mb

    if not ffmpeg_bin or (not needs_split and not needs_compress):
        return [
            {
                "media_type": "video",
                "video_index": video_index,
                "path": str(video_path.resolve()),
                "start_sec": 0,
                "end_sec": round(duration, 1) if duration is not None else None,
                "size_mb": size_mb,
            }
        ]

    prep_dir = workdir / "prepared" / f"video_{video_index:02d}"
    prep_dir.mkdir(parents=True, exist_ok=True)

    compact_path = prep_dir / "compact.mp4"
    transcode_cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vf",
        "scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-ac",
        "1",
        "-movflags",
        "+faststart",
        str(compact_path),
    ]
    res = subprocess.run(transcode_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    source_for_output = compact_path if (res.returncode == 0 and compact_path.exists()) else video_path

    if not needs_split:
        out_size = round(source_for_output.stat().st_size / (1024 * 1024), 2)
        return [
            {
                "media_type": "video",
                "video_index": video_index,
                "path": str(source_for_output.resolve()),
                "start_sec": 0,
                "end_sec": round(duration, 1) if duration is not None else None,
                "size_mb": out_size,
            }
        ]

    seg_pattern = str(prep_dir / "part_%03d.mp4")
    split_cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source_for_output),
        "-c",
        "copy",
        "-map",
        "0",
        "-f",
        "segment",
        "-segment_time",
        str(chunk_seconds),
        "-reset_timestamps",
        "1",
        seg_pattern,
    ]
    split_res = subprocess.run(split_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    parts = sorted(prep_dir.glob("part_*.mp4"))
    if split_res.returncode != 0 or not parts:
        out_size = round(source_for_output.stat().st_size / (1024 * 1024), 2)
        return [
            {
                "media_type": "video",
                "video_index": video_index,
                "path": str(source_for_output.resolve()),
                "start_sec": 0,
                "end_sec": round(duration, 1) if duration is not None else None,
                "size_mb": out_size,
            }
        ]

    if compact_path.exists():
        compact_path.unlink(missing_ok=True)

    segments: List[Dict[str, Any]] = []
    cursor = 0.0
    for part in parts:
        p_dur = probe_video_duration_sec(part, ffmpeg_bin)
        p_size = round(part.stat().st_size / (1024 * 1024), 2)
        end_sec = round(cursor + p_dur, 1) if p_dur is not None else None
        segments.append(
            {
                "media_type": "video",
                "video_index": video_index,
                "path": str(part.resolve()),
                "start_sec": round(cursor, 1),
                "end_sec": end_sec,
                "size_mb": p_size,
            }
        )
        if p_dur is not None:
            cursor += p_dur
    return segments


def download_images(
    image_urls: List[str],
    workdir: Path,
    opener: urllib.request.OpenerDirector,
    max_images: int,
) -> List[Dict[str, Any]]:
    img_dir = workdir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    downloaded: List[Dict[str, Any]] = []
    for img_url in image_urls:
        if len(downloaded) >= max_images:
            break
        try:
            req = urllib.request.Request(
                img_url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Referer": "https://mp.weixin.qq.com/",
                },
            )
            with opener.open(req, timeout=15) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                ext = ".jpg"
                if "png" in ctype or "wx_fmt=png" in img_url.lower():
                    ext = ".png"
                elif "webp" in ctype or "wx_fmt=webp" in img_url.lower():
                    ext = ".webp"
                elif "gif" in ctype or "wx_fmt=gif" in img_url.lower():
                    ext = ".gif"
                data = resp.read(15 * 1024 * 1024)
            # Skip tiny icons / tracking pixels (< 8 KB)
            if len(data) < 8192:
                continue
            page_num = len(downloaded) + 1
            out_path = img_dir / f"img_{page_num:02d}{ext}"
            out_path.write_bytes(data)
            downloaded.append(
                {
                    "media_type": "image",
                    "page": page_num,
                    "path": str(out_path.resolve()),
                    "size_mb": round(len(data) / (1024 * 1024), 2),
                }
            )
        except Exception:
            continue
    return downloaded


def prepare_local_files(
    file_paths: List[str],
    workdir: Path,
    ffmpeg_bin: Optional[str],
    max_mb: float,
    chunk_seconds: int,
) -> Tuple[List[Dict[str, Any]], List[str], bool, bool, bool]:
    """Prepare local video, image, or audio files. Never deletes source files."""
    media_files: List[Dict[str, Any]] = []
    missing: List[str] = []
    has_video = False
    has_image = False
    has_audio = False
    video_counter = 0
    image_counter = 0

    for raw_p in file_paths:
        p = Path(raw_p).expanduser().resolve()
        if not p.exists():
            missing.append(raw_p)
            continue
        ext = p.suffix.lower()
        size_mb = round(p.stat().st_size / (1024 * 1024), 2)
        if ext in VIDEO_EXTS:
            has_video = True
            video_counter += 1
            media_files.extend(
                prepare_video_for_read(
                    p, workdir, ffmpeg_bin, max_mb, chunk_seconds, video_index=video_counter
                )
            )
        elif ext in IMAGE_EXTS:
            has_image = True
            image_counter += 1
            media_files.append(
                {
                    "media_type": "image",
                    "page": image_counter,
                    "path": str(p),
                    "size_mb": size_mb,
                }
            )
        elif ext in AUDIO_EXTS:
            has_audio = True
            dur = probe_video_duration_sec(p, ffmpeg_bin)
            media_files.append(
                {
                    "media_type": "audio",
                    "path": str(p),
                    "duration_sec": round(dur, 1) if dur is not None else None,
                    "size_mb": size_mb,
                }
            )
        else:
            media_files.append({"media_type": "file", "path": str(p), "size_mb": size_mb})

    return media_files, missing, has_video, has_image, has_audio


def _write_article_text(workdir: Path, title: str, author: str, text: str) -> Tuple[str, int]:
    if not text:
        return "", 0
    article_path = workdir / "article.txt"
    header_parts = []
    if title:
        header_parts.append(f"标题：{title}")
    if author and author != "未知":
        header_parts.append(f"作者/公众号：{author}")
    body = ("\n".join(header_parts) + "\n\n" + text) if header_parts else text
    article_path.write_text(body.strip() + "\n", encoding="utf-8")
    return str(article_path.resolve()), len(text)


def handle_request(
    raw_input: Optional[str],
    file_paths: Optional[List[str]],
    workdir: Path,
    cookies_path: Optional[Path],
    ytdlp_bin: Optional[str],
    ffmpeg_bin: Optional[str],
    max_mb: float,
    chunk_seconds: int,
    max_videos: int,
    max_images: int,
) -> Dict[str, Any]:
    opener = build_opener(cookies_path)

    # Case 1: Only local files provided
    if file_paths and not raw_input:
        media_files, missing, has_video, has_image, has_audio = prepare_local_files(
            file_paths, workdir, ffmpeg_bin, max_mb, chunk_seconds
        )
        if missing and not media_files:
            return {
                "status": "error",
                "note_type": "unknown",
                "workdir": str(workdir),
                "source_url": "本地素材",
                "resolved_url": "",
                "error": f"找不到本地文件: {', '.join(missing)}",
                "media_files": [],
            }
        note_type = "video" if has_video else ("audio" if has_audio else ("article" if has_image else "unknown"))
        v_end = next((m.get("end_sec") for m in reversed(media_files) if m.get("media_type") == "video"), None)
        return {
            "status": "ok",
            "note_type": note_type,
            "workdir": str(workdir),
            "source_url": "本地素材",
            "resolved_url": "",
            "metadata": {
                "title": Path(file_paths[0]).stem,
                "author": "未知",
                "description": "",
                "upload_date": "",
                "duration_sec": v_end,
                "tags": [],
                "article_char_count": 0,
            },
            "article_text_file": "",
            "media_files": media_files,
            "missing_files": missing,
        }

    assert raw_input is not None
    extracted_url, url_kind = extract_wechat_url(raw_input)
    if not extracted_url:
        if file_paths:
            # Fallback gracefully to local files if raw_input had no valid WeChat URL
            return handle_request(
                None, file_paths, workdir, cookies_path, ytdlp_bin, ffmpeg_bin,
                max_mb, chunk_seconds, max_videos, max_images
            )
        return {
            "status": "error",
            "note_type": "unknown",
            "workdir": str(workdir),
            "source_url": "",
            "resolved_url": "",
            "error": "未在输入中识别到微信公众号（mp.weixin.qq.com）、腾讯视频（v.qq.com）或微信视频号链接。",
            "media_files": [],
        }

    # Case 2: WeChat Channels direct link
    if url_kind == "channels" and not file_paths:
        return {
            "status": "need_browser_or_local",
            "note_type": "channels_video",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": extracted_url,
            "metadata": {
                "title": "",
                "author": "未知",
                "description": "",
                "upload_date": "",
                "duration_sec": None,
                "tags": [],
                "article_char_count": 0,
            },
            "article_text_file": "",
            "media_files": [],
            "videosnaps": [],
            "looks_blocked": False,
            "block_reason": "",
            "fallback_hint": (
                "微信视频号链接通常不直接暴露公开 MP4 视频流。请在手机或桌面微信中保存/录屏该视频，"
                "通过隔空投送（AirDrop）传到 Mac 后使用 --file 参数传入本地视频路径。"
            ),
        }

    # Case 3: Direct Tencent Video link (v.qq.com)
    if url_kind == "vqq" and not file_paths:
        dl_dir = workdir / "download"
        v_path, info, err = download_vqq_with_ytdlp(
            extracted_url, dl_dir, 1, cookies_path, ytdlp_bin, ffmpeg_bin
        )
        if v_path:
            prepared = prepare_video_for_read(
                v_path, workdir, ffmpeg_bin, max_mb, chunk_seconds, video_index=1
            )
            return {
                "status": "ok",
                "note_type": "video",
                "workdir": str(workdir),
                "source_url": extracted_url,
                "resolved_url": info.get("webpage_url") or extracted_url,
                "metadata": {
                    "title": (info.get("title") or "").strip(),
                    "author": (info.get("uploader") or info.get("channel") or "未知").strip(),
                    "description": (info.get("description") or "").strip(),
                    "upload_date": info.get("upload_date") or "",
                    "duration_sec": info.get("duration") or (prepared[-1].get("end_sec") if prepared else None),
                    "tags": info.get("tags") or [],
                    "article_char_count": 0,
                },
                "article_text_file": "",
                "media_files": prepared,
                "videosnaps": [],
            }
        return {
            "status": "need_browser_or_local",
            "note_type": "video",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": extracted_url,
            "metadata": {
                "title": (info.get("title") or "").strip(),
                "author": "未知",
                "description": "",
                "upload_date": "",
                "duration_sec": None,
                "tags": [],
                "article_char_count": 0,
            },
            "article_text_file": "",
            "media_files": [],
            "videosnaps": [],
            "looks_blocked": False,
            "block_reason": "",
            "errors": [err] if err else [],
            "fallback_hint": "腾讯视频直接下载受限（可能需要会员/Cookie）。可使用 browser subagent 打开页面或提供本地视频文件 --file。",
        }

    # Case 4: WeChat Official Account article (or combined --input + --file)
    resolved_url, page_html, html_err = fetch_html(extracted_url, opener)
    parsed = parse_wechat_html(page_html, resolved_url) if page_html else {
        "title": "",
        "author": "未知",
        "description": "",
        "upload_date": "",
        "biz": "",
        "mid": "",
        "idx": "1",
        "looks_blocked": False,
        "block_reason": "",
        "direct_mp4_candidates": [],
        "wxv_ids": [],
        "vqq_vids": [],
        "videosnaps": [],
        "article_text": "",
        "images": [],
    }

    article_text_file, article_char_count = _write_article_text(
        workdir, parsed["title"], parsed["author"], parsed["article_text"]
    )

    # Combined mode: --input (metadata + article text) + --file (local video/images)
    if file_paths:
        local_media, missing, has_video, has_image, has_audio = prepare_local_files(
            file_paths, workdir, ffmpeg_bin, max_mb, chunk_seconds
        )
        if local_media:
            if has_video and article_char_count >= 80:
                note_type = "video_with_article"
            elif has_video:
                note_type = "video"
            elif has_audio:
                note_type = "audio"
            else:
                note_type = "article"
            v_end = next((m.get("end_sec") for m in reversed(local_media) if m.get("media_type") == "video"), None)
            return {
                "status": "ok",
                "note_type": note_type,
                "workdir": str(workdir),
                "source_url": extracted_url,
                "resolved_url": resolved_url,
                "metadata": {
                    "title": parsed["title"] or Path(file_paths[0]).stem,
                    "author": parsed["author"],
                    "description": parsed["description"],
                    "upload_date": parsed["upload_date"],
                    "duration_sec": v_end,
                    "tags": [],
                    "article_char_count": article_char_count,
                },
                "article_text_file": article_text_file,
                "media_files": local_media,
                "videosnaps": parsed["videosnaps"],
                "missing_files": missing,
                "looks_blocked": parsed["looks_blocked"],
                "block_reason": parsed["block_reason"],
            }

    if parsed["looks_blocked"]:
        return {
            "status": "need_browser_or_local",
            "note_type": "unknown",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": resolved_url,
            "metadata": {
                "title": parsed["title"],
                "author": parsed["author"],
                "description": parsed["description"],
                "upload_date": parsed["upload_date"],
                "duration_sec": None,
                "tags": [],
                "article_char_count": article_char_count,
            },
            "article_text_file": article_text_file,
            "media_files": [],
            "videosnaps": parsed["videosnaps"],
            "looks_blocked": True,
            "block_reason": parsed["block_reason"],
            "fallback_hint": (
                "微信页面触发验证或受访问限制。严禁绕过任何验证码；请使用 browser subagent 打开页面由用户在可见窗格自行完成验证，"
                "或请用户保存本地视频/截图后通过 --file 传入。"
            ),
        }

    # Try extracting & downloading embedded videos up to max_videos
    dl_dir = workdir / "download"
    dl_dir.mkdir(parents=True, exist_ok=True)
    downloaded_videos: List[Path] = []
    covered_wxv_ids: set = set()
    errors: List[str] = []
    if html_err:
        errors.append(html_err)

    for cand in parsed["direct_mp4_candidates"]:
        if len(downloaded_videos) >= max_videos:
            break
        v_idx = len(downloaded_videos) + 1
        out_mp4 = dl_dir / f"mpvideo_{v_idx:02d}.mp4"
        err = download_mp4_url(cand["url"], out_mp4, opener, referer=resolved_url)
        if err is None:
            downloaded_videos.append(out_mp4)
            if cand.get("vid"):
                covered_wxv_ids.add(cand["vid"])
        else:
            errors.append(f"mpvideo直链下载失败: {err}")

    for vid in parsed["wxv_ids"]:
        if len(downloaded_videos) >= max_videos:
            break
        if vid in covered_wxv_ids:
            continue
        play_url, err = resolve_wxv_play_url(
            vid, parsed["biz"], parsed["mid"], parsed["idx"], resolved_url, opener
        )
        if not play_url:
            if err:
                errors.append(err)
            continue
        v_idx = len(downloaded_videos) + 1
        out_mp4 = dl_dir / f"wxv_{v_idx:02d}.mp4"
        dl_err = download_mp4_url(play_url, out_mp4, opener, referer=resolved_url)
        if dl_err is None:
            downloaded_videos.append(out_mp4)
            covered_wxv_ids.add(vid)
        else:
            errors.append(f"wxv 视频下载失败 ({vid}): {dl_err}")

    for vid in parsed["vqq_vids"]:
        if len(downloaded_videos) >= max_videos:
            break
        vqq_url = f"https://v.qq.com/x/page/{vid}.html"
        v_path, _info, err = download_vqq_with_ytdlp(
            vqq_url, dl_dir, len(downloaded_videos) + 1, cookies_path, ytdlp_bin, ffmpeg_bin
        )
        if v_path:
            downloaded_videos.append(v_path)
        elif err:
            errors.append(f"腾讯视频嵌入下载失败 ({vid}): {err}")

    # Prepare downloaded videos with isolated per-video subfolders
    if downloaded_videos:
        prepared_media: List[Dict[str, Any]] = []
        for idx, v_path in enumerate(downloaded_videos, start=1):
            prepared_media.extend(
                prepare_video_for_read(
                    v_path, workdir, ffmpeg_bin, max_mb, chunk_seconds, video_index=idx
                )
            )
        note_type = "video_with_article" if article_char_count >= 80 else "video"
        total_dur = None
        if len(downloaded_videos) == 1 and prepared_media:
            total_dur = prepared_media[-1].get("end_sec")
        return {
            "status": "ok",
            "note_type": note_type,
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": resolved_url,
            "metadata": {
                "title": parsed["title"],
                "author": parsed["author"],
                "description": parsed["description"],
                "upload_date": parsed["upload_date"],
                "duration_sec": total_dur,
                "tags": [],
                "article_char_count": article_char_count,
            },
            "article_text_file": article_text_file,
            "media_files": prepared_media,
            "videosnaps": parsed["videosnaps"],
            "errors": errors,
        }

    # No videos downloaded. Check if WeChat Channels videosnaps are embedded in article.
    if parsed["videosnaps"]:
        downloaded_imgs = download_images(parsed["images"], workdir, opener, max_images)
        return {
            "status": "need_browser_or_local",
            "note_type": "videosnap_article",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": resolved_url,
            "metadata": {
                "title": parsed["title"],
                "author": parsed["author"],
                "description": parsed["description"],
                "upload_date": parsed["upload_date"],
                "duration_sec": None,
                "tags": [],
                "article_char_count": article_char_count,
            },
            "article_text_file": article_text_file,
            "media_files": downloaded_imgs,
            "videosnaps": parsed["videosnaps"],
            "looks_blocked": False,
            "block_reason": "",
            "errors": errors,
            "fallback_hint": (
                "检测到文章内嵌微信视频号卡片（<mp-common-videosnap>），网页源码通常不直接暴露视频号 MP4 直链。"
                "已提取文章正文与配图（如有）；请用户在微信中保存或录屏视频号视频，隔空投送至 Mac 后通过 --file 与原链接 --input 一起传入即可合并分析（或先只精读文章正文）。"
            ),
        }

    # Check if video IDs were present but all failed to download
    had_video_refs = bool(parsed["direct_mp4_candidates"] or parsed["wxv_ids"] or parsed["vqq_vids"])
    if had_video_refs:
        downloaded_imgs = download_images(parsed["images"], workdir, opener, max_images)
        return {
            "status": "need_browser_or_local",
            "note_type": "video_with_article" if article_char_count >= 80 else "video",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": resolved_url,
            "metadata": {
                "title": parsed["title"],
                "author": parsed["author"],
                "description": parsed["description"],
                "upload_date": parsed["upload_date"],
                "duration_sec": None,
                "tags": [],
                "article_char_count": article_char_count,
            },
            "article_text_file": article_text_file,
            "media_files": downloaded_imgs,
            "videosnaps": [],
            "looks_blocked": False,
            "block_reason": "",
            "errors": errors,
            "fallback_hint": (
                "文章内嵌视频直链抓取或下载失败（可能签名过期或需登录态/Cookie）。"
                "可使用 browser subagent 打开 resolved_url 检查播放状态，或请用户保存本地视频通过 --file 与 --input 传入。"
            ),
        }

    # Pure WeChat graphic-text article
    downloaded_imgs = download_images(parsed["images"], workdir, opener, max_images)
    if article_char_count >= 50 or downloaded_imgs:
        return {
            "status": "ok",
            "note_type": "article",
            "workdir": str(workdir),
            "source_url": extracted_url,
            "resolved_url": resolved_url,
            "metadata": {
                "title": parsed["title"],
                "author": parsed["author"],
                "description": parsed["description"],
                "upload_date": parsed["upload_date"],
                "duration_sec": None,
                "tags": [],
                "article_char_count": article_char_count,
            },
            "article_text_file": article_text_file,
            "media_files": downloaded_imgs,
            "videosnaps": [],
            "errors": errors,
        }

    return {
        "status": "need_browser_or_local",
        "note_type": "unknown",
        "workdir": str(workdir),
        "source_url": extracted_url,
        "resolved_url": resolved_url,
        "metadata": {
            "title": parsed["title"],
            "author": parsed["author"],
            "description": parsed["description"],
            "upload_date": parsed["upload_date"],
            "duration_sec": None,
            "tags": [],
            "article_char_count": 0,
        },
        "article_text_file": "",
        "media_files": [],
        "videosnaps": [],
        "looks_blocked": False,
        "block_reason": "",
        "errors": errors,
        "fallback_hint": "未能从页面静态 HTML 中提取到有效视频或文章正文。请使用 browser subagent 打开 resolved_url 查看，或提供本地视频/截图。",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and prepare WeChat video/article content.")
    parser.add_argument("--input", help="WeChat Official Account / Tencent Video / Channels URL or text.")
    parser.add_argument(
        "--file",
        action="append",
        dest="files",
        help="Local video, image, or audio file path (repeatable; combinable with --input).",
    )
    parser.add_argument("--kb-root", default=str(DEFAULT_KB_ROOT), help="Knowledge base root.")
    parser.add_argument("--workdir", help="Optional explicit temp directory.")
    parser.add_argument(
        "--cookies",
        default=str(DEFAULT_COOKIES_FILE),
        help="Optional Netscape cookies.txt path.",
    )
    parser.add_argument("--max-mb", type=float, default=18.0, help="Target max MB per video clip.")
    parser.add_argument(
        "--chunk-seconds",
        type=int,
        default=360,
        help="Segment length in seconds for long videos (default: 360s = 6 min).",
    )
    parser.add_argument(
        "--max-videos",
        type=int,
        default=5,
        help="Maximum embedded videos to download per article (default: 5).",
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=12,
        help="Maximum article images to download for pure/fallback articles (default: 12).",
    )
    args = parser.parse_args()

    if not args.input and not args.files:
        print(
            json.dumps(
                {"status": "error", "error": "必须提供 --input 或 --file 参数。"},
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(1)

    kb_root = Path(args.kb_root).expanduser().resolve()
    if args.workdir:
        workdir = Path(args.workdir).expanduser().resolve()
    else:
        run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:20]
        workdir = kb_root / ".tmp" / run_id
    workdir.mkdir(parents=True, exist_ok=True)

    ytdlp_bin = find_bin("yt-dlp")
    ffmpeg_bin = find_bin("ffmpeg")
    cookies_path = Path(args.cookies).expanduser().resolve() if args.cookies else None

    result = handle_request(
        raw_input=args.input,
        file_paths=args.files,
        workdir=workdir,
        cookies_path=cookies_path,
        ytdlp_bin=ytdlp_bin,
        ffmpeg_bin=ffmpeg_bin,
        max_mb=args.max_mb,
        chunk_seconds=args.chunk_seconds,
        max_videos=args.max_videos,
        max_images=args.max_images,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
