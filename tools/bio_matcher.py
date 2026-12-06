"""Shared section-level matcher between Anki biology cards and Obsidian notes."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ANKI_CONNECT_URL = "http://127.0.0.1:8765"
DECK_ROOT = "每日卡组::②生物"
VAULT_ROOT = Path(r"D:\Aheiw_notes")
BIO_ROOT = VAULT_ROOT / "Aheiw" / "生物"

BOOK_MAP = {
    "①必修一 分子与细胞": "01 必修一 分子与细胞",
    "②必修二 遗传与进化": "02 必修二 遗传与进化",
    "③选必一 稳态与调节": "03 选必一 稳态与调节",
    "④选必二 生物与环境": "04 选必二 生物与环境",
    "⑤选必三 生物技术与工程": "05 选修三 生物技术与工程",
}

CHAPTER_ALIASES = {
    "1走进细胞": "01 走进细胞",
    "2组成细胞的分子": "02 组成细胞的分子",
    "3细胞的基本结构": "03 细胞的基本结构",
    "4细胞的物质输入与输出": "04 细胞的物质输入与输出",
    "5细胞的能量供应和利用": "05 细胞的能量供应和利用",
    "6细胞的生命历程": "06 细胞的生命历程",
    "1孟德尔定律": "01 孟德尔定律",
    "3伴性遗传": "03 伴性遗传",
    "5遗传的分子基础": "05 遗传的分子基础",
    "1人体的内环境与稳态": "01 人体的内环境与稳态",
    "2神经调节": "02 神经调节",
    "3体液调节": "03 体液调节",
    "4免疫调节": "04 免疫调节",
    "5植物生命活动的调节": "05 植物生命活动的调节",
    "1种群及其动态": "01 种群及其动态",
    "2群落及其演替": "02 群落及其演替",
    "3生态系统及其稳定性": "03 生态系统及其稳定性",
    "4人与环境": "04 人与环境",
    "1发酵工程": "01 发酵工程",
    "2细胞工程": "02 细胞工程",
    "3基因工程": "03 基因工程",
}

FRONT_FIELDS = ("正面", "文字", "文本", "标题", "问题", "Front", "Text")


def ac(action: str, **params: Any) -> Any:
    """Invoke AnkiConnect JSON-RPC endpoint."""
    payload = json.dumps({"action": action, "version": 6, "params": params}).encode("utf-8")
    req = urllib.request.Request(
        ANKI_CONNECT_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            "无法连接 AnkiConnect (http://127.0.0.1:8765)，请确认 Anki 已打开并启用了 AnkiConnect。"
        ) from exc
    if data.get("error"):
        raise RuntimeError(f"AnkiConnect 返回错误: {data['error']}")
    return data["result"]


def clean_html_text(raw: str, strip_math: bool = False) -> str:
    """Strip HTML tags, cloze markers, and collapse whitespace."""
    text = html.unescape(raw)
    if strip_math:
        text = re.sub(r"\\\[.*?\\\]|\\\(.*?\\\)", " ", text, flags=re.S)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\{\{c\d+::(.*?)(?:::(.*?))?\}\}", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_prompt(note: dict[str, Any]) -> str:
    """Pick the front/prompt text from an Anki note."""
    fields = note.get("fields", {})
    for key in FRONT_FIELDS:
        val = fields.get(key, {}).get("value", "")
        if val and val.strip():
            cleaned = clean_html_text(val)
            if cleaned:
                return cleaned
    for val_obj in fields.values():
        val = val_obj.get("value", "")
        if val and val.strip():
            cleaned = clean_html_text(val)
            if cleaned:
                return cleaned
    return "(图片/无文字卡片)"


def extract_full_note_text(note: dict[str, Any]) -> str:
    """Combine front and back fields for accurate section matching."""
    fields = note.get("fields", {})
    parts = []
    for k, v in fields.items():
        if k == "遮盖":
            continue
        raw = v.get("value", "")
        if raw and raw.strip():
            parts.append(clean_html_text(raw))
    return " ".join(parts)


def make_dom_key(note: dict[str, Any]) -> str:
    """Build a deterministic lookup key matching rendered Anki DOM text or image src."""
    fields = note.get("fields", {})
    for key in FRONT_FIELDS:
        val = fields.get(key, {}).get("value", "")
        if val and val.strip():
            txt = clean_html_text(val, strip_math=True)
            norm = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", txt).lower()
            if norm:
                return norm[:16]
    for key in ("图片", "文本", "正面"):
        val = fields.get(key, {}).get("value", "")
        m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', val, flags=re.I)
        if m:
            return "img:" + m.group(1).split("/")[-1].split("\\")[-1].lower()
    return ""


def parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse simple YAML frontmatter keys without external dependencies."""
    if not raw.startswith("---\n"):
        return {}, raw
    parts = raw.split("---\n", 2)
    if len(parts) != 3:
        return {}, raw
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, parts[2]


def slugify_quartz_heading(heading: str) -> str:
    """Match Quartz / github-slugger heading IDs."""
    s = heading.strip().lower()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9_-]", "", s)
    return s


def quartz_web_path(rel_no_ext: str) -> str:
    """Convert Obsidian relative path (no .md) to Quartz URL path."""
    return "/".join(part.replace(" ", "-") for part in rel_no_ext.split("/"))


def load_vault_sections(bio_root: Path = BIO_ROOT) -> list[dict[str, Any]]:
    """Index every biology note and its ## / ### sections for fine-grained matching."""
    notes: list[dict[str, Any]] = []
    for md in bio_root.rglob("*.md"):
        rel = md.relative_to(bio_root)
        stem = md.stem
        if stem == "00 生物知识库" or any(
            tag in stem for tag in ("通读", "索引", "知识地图")
        ):
            continue
        raw = md.read_text(encoding="utf-8-sig")
        meta, body = parse_frontmatter(raw)
        rel_no_ext = rel.with_suffix("").as_posix()

        sections: list[dict[str, Any]] = []
        current_heading = ""
        current_lines: list[str] = []
        for line in body.splitlines():
            m = re.match(r"^(#{2,3})\s+(.+?)\s*$", line)
            if m:
                if current_lines or current_heading:
                    sections.append(
                        {
                            "heading": current_heading,
                            "slug": slugify_quartz_heading(current_heading),
                            "text": "\n".join(current_lines),
                        }
                    )
                current_heading = m.group(2).strip()
                current_lines = []
            else:
                current_lines.append(line)
        if current_lines or current_heading:
            sections.append(
                {
                    "heading": current_heading,
                    "slug": slugify_quartz_heading(current_heading),
                    "text": "\n".join(current_lines),
                }
            )

        notes.append(
            {
                "stem": stem,
                "rel_no_ext": rel_no_ext,
                "web_path": quartz_web_path(rel_no_ext),
                "book": rel.parts[0] if len(rel.parts) > 1 else "",
                "chapter": rel.parts[1] if len(rel.parts) > 2 else "",
                "is_chapter_overview": len(rel.parts) == 2 and "·" in stem,
                "overview": meta.get("概述", ""),
                "sections": sections,
            }
        )
    return notes


def bigrams(text: str) -> set[str]:
    """Extract CJK/alphanumeric character bigrams."""
    cleaned = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", text.lower())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def resolve_deck_scope(deck_name: str) -> tuple[str, str]:
    """Map an Anki deckName to (book_folder, chapter_folder)."""
    parts = deck_name.split("::")
    book = ""
    chapter = ""
    for p in parts:
        if p in BOOK_MAP:
            book = BOOK_MAP[p]
        if p in CHAPTER_ALIASES:
            chapter = CHAPTER_ALIASES[p]
    return book, chapter


def match_note_and_section(
    deck_name: str, query_text: str, vault_notes: list[dict[str, Any]]
) -> dict[str, str]:
    """Find the best matching Obsidian note and section heading for an Anki card."""
    book, chapter = resolve_deck_scope(deck_name)
    candidates = [
        n
        for n in vault_notes
        if (not book or n["book"] == book)
        and (not chapter or n["chapter"] == chapter or n["is_chapter_overview"])
    ]
    if not candidates and book:
        candidates = [n for n in vault_notes if n["book"] == book]
    if not candidates:
        return {
            "stem": "00 生物知识库",
            "rel_no_ext": "00 生物知识库",
            "web_path": "",
            "heading": "",
            "slug": "",
        }

    topic_candidates = [n for n in candidates if not n["is_chapter_overview"]]
    pool = topic_candidates or candidates

    q_grams = bigrams(query_text)
    best_note = pool[0]
    best_sec = {"heading": "", "slug": ""}
    best_score = -1.0

    for n in pool:
        stem_score = len(q_grams & bigrams(n["stem"])) * 3.0
        overview_score = len(q_grams & bigrams(n["overview"])) * 1.2
        best_sec_for_note = {"heading": "", "slug": ""}
        best_sec_score = -1.0
        for sec in n["sections"]:
            h_score = len(q_grams & bigrams(sec["heading"])) * 2.5
            b_score = len(q_grams & bigrams(sec["text"])) * 1.0
            sec_score = h_score + b_score
            if sec_score > best_sec_score:
                best_sec_score = sec_score
                best_sec_for_note = sec
        total_score = stem_score + overview_score + max(best_sec_score, 0.0)
        if total_score > best_score:
            best_score = total_score
            best_note = n
            best_sec = best_sec_for_note if best_sec_score > 0 else {"heading": "", "slug": ""}

    if best_score <= 0:
        overview = [
            n
            for n in candidates
            if n["is_chapter_overview"]
            and (not chapter or chapter.split(" ", 1)[-1] in n["stem"])
        ]
        if overview:
            best_note = overview[0]
            best_sec = {"heading": "", "slug": ""}

    return {
        "stem": best_note["stem"],
        "rel_no_ext": best_note["rel_no_ext"],
        "web_path": best_note["web_path"],
        "heading": best_sec["heading"],
        "slug": best_sec["slug"],
    }
