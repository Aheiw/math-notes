"""Sync Anki biology weakness items (leech tags & high-lapse cards) to Obsidian.

- Reads checked `[x]` leech items from the generated Obsidian note and removes
  the `leech` tag in Anki via AnkiConnect (non-intrusive: never edits card text).
- Queries `每日卡组::②生物` via AnkiConnect for `leech` notes and cards with
  `lapses >= min_lapses`, matches them to exact Obsidian notes & sections in
  `Aheiw/生物`, and writes `D:/Aheiw_notes/Aheiw/生物薄弱点复习.md`.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from bio_matcher import (  # noqa: E402
    BIO_ROOT,
    DECK_ROOT,
    VAULT_ROOT,
    ac,
    extract_full_note_text,
    extract_prompt,
    load_vault_sections,
    match_note_and_section,
    resolve_deck_scope,
)

OUTPUT_NOTE = VAULT_ROOT / "Aheiw" / "生物薄弱点复习.md"


def truncate(text: str, limit: int = 72) -> str:
    """Truncate text cleanly for single-line list items."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def parse_checked_leech_ids(note_path: Path) -> list[int]:
    """Read noteIds whose checkbox has been ticked (`- [x]`) in Obsidian."""
    if not note_path.exists():
        return []
    checked_ids: list[int] = []
    for line in note_path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\s*-\s*\[[xX]\]\s+", line):
            m = re.search(r"nid:(\d+)", line)
            if m:
                checked_ids.append(int(m.group(1)))
    return checked_ids


def remove_leech_tags(note_ids: list[int]) -> int:
    """Remove `leech` tag from the given Anki note IDs via AnkiConnect."""
    if not note_ids:
        return 0
    ac("removeTags", notes=note_ids, tags="leech")
    return len(note_ids)


def format_deck_group(deck_name: str) -> str:
    """Format Anki deckName into a clean readable section heading."""
    book, chapter = resolve_deck_scope(deck_name)
    if book and chapter:
        return f"{book} / {chapter}"
    if book:
        sub = deck_name.split("::")[-1]
        return f"{book} / {sub}"
    return deck_name.replace(f"{DECK_ROOT}::", "")


def format_wikilink(matched: dict[str, str]) -> str:
    """Build an Obsidian wikilink pointing to the exact note and section heading."""
    stem = matched["stem"]
    heading = matched["heading"]
    if heading:
        return f"[[{stem}#{heading}|{stem} · {heading}]]"
    return f"[[{stem}]]"


def build_markdown(
    leech_items: list[dict[str, Any]],
    grouped_lapses: dict[str, list[dict[str, Any]]],
    min_lapses: int,
    cleared_count: int,
) -> str:
    """Render the Obsidian weakness-review markdown note."""
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    total_lapse_cards = sum(len(v) for v in grouped_lapses.values())

    lines: list[str] = [
        "---",
        "tags:",
        "  - anki-sync",
        "  - 生物复习",
        f"updated: {now_str}",
        "---",
        "",
        "# 生物 Anki 薄弱点总览",
        "",
        f"> 最近同步：{now_str} ｜ 来源卡组：`{DECK_ROOT}` ｜ 回到 [[00 生物知识库]]",
        "",
        f"- **Leech 难点待消化**：{len(leech_items)} 条",
        f"- **高频遗忘卡片（遗忘次数 >= {min_lapses}）**：{total_lapse_cards} 张",
    ]
    if cleared_count:
        lines.append(f"- **本次已移除 `leech` 标签**：{cleared_count} 条")
    lines.extend(
        [
            "",
            "## Leech 难点卡（理解后勾选 `[x]`，下次同步自动移除 Anki 中的 `leech` 标签）",
            "",
        ]
    )

    if not leech_items:
        lines.append("当前没有带 `leech` 标签的生物卡片啦。")
    else:
        for item in leech_items:
            lines.append(
                f"- [ ] **{item['group']}** · 遗忘 {item['lapses']} 次 · {item['note_link']} — {item['prompt']} <!-- nid:{item['note_id']} -->"
            )

    lines.extend(["", f"## 高频遗忘卡片（按章节汇总，遗忘 >= {min_lapses} 次）", ""])
    if not grouped_lapses:
        lines.append(f"当前没有遗忘次数达到 {min_lapses} 次的卡片。")
    else:
        sorted_groups = sorted(
            grouped_lapses.items(), key=lambda kv: (-len(kv[1]), kv[0])
        )
        for group_name, items in sorted_groups:
            items.sort(key=lambda x: (-x["lapses"], x["prompt"]))
            lines.append(f"### {group_name}（{len(items)} 张）")
            lines.append("")
            for item in items[:20]:
                lines.append(
                    f"- 遗忘 **{item['lapses']}** 次 · {item['note_link']} — {item['prompt']}"
                )
            if len(items) > 20:
                lines.append(f"- *其余 {len(items) - 20} 张卡片已省略*")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def sync(min_lapses: int = 3, clear_ids: list[int] | None = None) -> dict[str, int]:
    """Run full Anki -> Obsidian weakness sync and optional leech tag cleanup."""
    to_clear = set(clear_ids or [])
    to_clear.update(parse_checked_leech_ids(OUTPUT_NOTE))
    cleared_count = remove_leech_tags(sorted(to_clear))

    vault_sections = load_vault_sections(BIO_ROOT)

    card_ids = ac("findCards", query=f'deck:"{DECK_ROOT}"')
    cards = ac("cardsInfo", cards=card_ids) if card_ids else []
    note_ids = sorted({c["note"] for c in cards})
    notes_list = ac("notesInfo", notes=note_ids) if note_ids else []
    notes_by_id = {n["noteId"]: n for n in notes_list}

    leech_by_note: dict[int, dict[str, Any]] = {}
    grouped_lapses: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)

    for c in cards:
        nid = c["note"]
        note = notes_by_id.get(nid)
        if not note:
            continue
        tags = note.get("tags", [])
        lapses = c.get("lapses", 0)
        deck_name = c.get("deckName", DECK_ROOT)
        prompt = truncate(extract_prompt(note))
        group_name = format_deck_group(deck_name)
        matched = match_note_and_section(
            deck_name, extract_full_note_text(note), vault_sections
        )
        note_link = format_wikilink(matched)

        if "leech" in tags:
            prev = leech_by_note.get(nid)
            if not prev or lapses > prev["lapses"]:
                leech_by_note[nid] = {
                    "note_id": nid,
                    "lapses": lapses,
                    "group": group_name,
                    "note_link": note_link,
                    "prompt": prompt,
                }

        if lapses >= min_lapses:
            grouped_lapses[group_name].append(
                {
                    "note_id": nid,
                    "lapses": lapses,
                    "note_link": note_link,
                    "prompt": prompt,
                }
            )

    leech_items = sorted(
        leech_by_note.values(), key=lambda x: (-x["lapses"], x["group"])
    )
    md_text = build_markdown(leech_items, grouped_lapses, min_lapses, cleared_count)
    OUTPUT_NOTE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_NOTE.write_text(md_text, encoding="utf-8")

    return {
        "cleared_leech": cleared_count,
        "leech_remaining": len(leech_items),
        "high_lapse_cards": sum(len(v) for v in grouped_lapses.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Anki biology weaknesses to Obsidian.")
    parser.add_argument(
        "--min-lapses",
        type=int,
        default=3,
        help="Minimum card lapses to include in high-lapse summary (default: 3).",
    )
    parser.add_argument(
        "--clear-leech",
        type=int,
        nargs="*",
        default=[],
        help="Explicit Anki note IDs to remove the `leech` tag from.",
    )
    args = parser.parse_args()

    try:
        stats = sync(min_lapses=args.min_lapses, clear_ids=args.clear_leech)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
