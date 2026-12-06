"""Install or remove non-intrusive, section-level Obsidian & Quartz links in Anki Back Templates.

Only modifies card templates (never touches individual card/note fields),
and only displays when {{Deck}} starts with `每日卡组::②生物`.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from bio_matcher import (  # noqa: E402
    DECK_ROOT,
    ac,
    clean_html_text,
    extract_full_note_text,
    load_vault_sections,
    make_dom_key,
    match_note_and_section,
)

TARGET_MODELS = [
    "问答题",
    "填空题",
    "图片遮盖",
    "问答题-左对齐",
    "问答题（附翻转卡片）",
    "看看就好(Anki高考)",
    "填空题-左对齐",
]

MARKER_START = "<!-- BIO_OBSIDIAN_LINK_START -->"
MARKER_END = "<!-- BIO_OBSIDIAN_LINK_END -->"

CHAPTER_FALLBACK = [
    ["1走进细胞", "01 必修一 分子与细胞/01 走进细胞", "01-必修一-分子与细胞/01-走进细胞", "必修一 · 走进细胞"],
    ["2组成细胞的分子", "01 必修一 分子与细胞/02 组成细胞的分子", "01-必修一-分子与细胞/02-组成细胞的分子", "必修一 · 组成细胞的分子"],
    ["3细胞的基本结构", "01 必修一 分子与细胞/03 细胞的基本结构", "01-必修一-分子与细胞/03-细胞的基本结构", "必修一 · 细胞的基本结构"],
    ["4细胞的物质输入与输出", "01 必修一 分子与细胞/04 细胞的物质输入与输出", "01-必修一-分子与细胞/04-细胞的物质输入与输出", "必修一 · 物质输入与输出"],
    ["5细胞的能量供应和利用", "01 必修一 分子与细胞/05 细胞的能量供应和利用", "01-必修一-分子与细胞/05-细胞的能量供应和利用", "必修一 · 能量供应和利用"],
    ["6细胞的生命历程", "01 必修一 分子与细胞/06 细胞的生命历程", "01-必修一-分子与细胞/06-细胞的生命历程", "必修一 · 细胞的生命历程"],
    ["①必修一 分子与细胞", "01 必修一 分子与细胞/必修一·知识地图", "01-必修一-分子与细胞/必修一·知识地图", "必修一 · 知识地图"],
    ["②必修二 遗传与进化", "02 必修二 遗传与进化/必修二·知识地图", "02-必修二-遗传与进化/必修二·知识地图", "必修二 · 知识地图"],
    ["③选必一 稳态与调节", "03 选必一 稳态与调节/选必一·知识地图", "03-选必一-稳态与调节/选必一·知识地图", "选必一 · 知识地图"],
    ["④选必二 生物与环境", "04 选必二 生物与环境/选必二·知识地图", "04-选必二-生物与环境/选必二·知识地图", "选必二 · 知识地图"],
    ["1发酵工程", "05 选修三 生物技术与工程/选修三·发酵工程", "05-选修三-生物技术与工程/选修三·发酵工程", "选修三 · 发酵工程"],
    ["2细胞工程", "05 选修三 生物技术与工程/选修三·细胞工程", "05-选修三-生物技术与工程/选修三·细胞工程", "选修三 · 细胞工程"],
    ["3基因工程", "05 选修三 生物技术与工程/选修三·基因工程", "05-选修三-生物技术与工程/选修三·基因工程", "选修三 · 基因工程"],
    ["⑤选必三 生物技术与工程", "05 选修三 生物技术与工程/选修三·知识地图", "05-选修三-生物技术与工程/选修三·知识地图", "选修三 · 知识地图"],
]


def build_lookup_payload() -> dict[str, Any]:
    """Match all biology notes to exact Obsidian notes and sections."""
    vault = load_vault_sections()
    cids = ac("findCards", query=f'deck:"{DECK_ROOT}"')
    cards = ac("cardsInfo", cards=cids) if cids else []
    nids = sorted({c["note"] for c in cards})
    notes_by_id = {n["noteId"]: n for n in (ac("notesInfo", notes=nids) if nids else [])}

    # Prefer the deepest deckName for each note
    deck_by_note: dict[int, str] = {}
    for c in cards:
        nid = c["note"]
        d = c.get("deckName", DECK_ROOT)
        if nid not in deck_by_note or len(d) > len(deck_by_note[nid]):
            deck_by_note[nid] = d

    note_list: list[list[str]] = []
    note_idx_map: dict[str, int] = {}
    head_list: list[list[str]] = [["", ""]]
    head_idx_map: dict[tuple[str, str], int] = {("", ""): 0}

    raw_entries: list[tuple[str, str, int, int]] = []
    key_counts: collections.Counter[str] = collections.Counter()

    for nid, n in notes_by_id.items():
        deck = deck_by_note.get(nid, DECK_ROOT)
        matched = match_note_and_section(deck, extract_full_note_text(n), vault)

        rel = matched["rel_no_ext"]
        if rel not in note_idx_map:
            note_idx_map[rel] = len(note_list)
            note_list.append([rel, matched["web_path"], matched["stem"]])
        ni = note_idx_map[rel]

        hk = (matched["heading"], matched["slug"])
        if hk not in head_idx_map:
            head_idx_map[hk] = len(head_list)
            head_list.append([matched["heading"], matched["slug"]])
        hi = head_idx_map[hk]

        keys_for_note = []
        k_front = make_dom_key(n)
        if k_front:
            keys_for_note.append(k_front)
        # Reversed cards also show 背面 on the FrontSide
        if n.get("modelName") == "问答题（附翻转卡片）":
            back_val = n.get("fields", {}).get("背面", {}).get("value", "")
            if back_val.strip():
                b_norm = re.sub(
                    r"[^\u4e00-\u9fffA-Za-z0-9]+",
                    "",
                    clean_html_text(back_val, strip_math=True),
                ).lower()[:16]
                if b_norm and b_norm not in keys_for_note:
                    keys_for_note.append(b_norm)

        for k in keys_for_note:
            key_counts[k] += 1
            raw_entries.append((deck, k, ni, hi))

    mapping: dict[str, list[int]] = {}
    for deck, k, ni, hi in raw_entries:
        if key_counts[k] == 1:
            mapping[k] = [ni, hi]
        else:
            mapping[f"{deck}|{k}"] = [ni, hi]
            mapping.setdefault(k, [ni, hi])

    return {
        "N": note_list,
        "H": head_list,
        "M": mapping,
        "F": CHAPTER_FALLBACK,
    }


def render_template_block(payload: dict[str, Any]) -> str:
    """Render the self-contained HTML + JS backlink widget for Anki Back Templates."""
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"""{MARKER_START}
<div id="bio-kb-links" style="display:none;margin-top:18px;padding-top:10px;border-top:1px dashed rgba(128,128,128,0.35);font-size:12px;text-align:center;line-height:1.8;">
  <span style="opacity:0.7;margin-right:6px;">知识库联动</span>
  <a id="bio-obs-link" href="#" style="display:inline-block;padding:2px 9px;margin:0 4px;border-radius:12px;background:rgba(39,99,75,0.12);color:#27634b;text-decoration:none;font-weight:600;">Obsidian</a>
  <a id="bio-web-link" href="#" style="display:inline-block;padding:2px 9px;margin:0 4px;border-radius:12px;background:rgba(116,137,87,0.14);color:#4f6137;text-decoration:none;">网页版</a>
</div>
<script>
(function() {{
  var deck = "{{{{Deck}}}}";
  if (deck.indexOf("每日卡组::②生物") !== 0) return;
  var D = {data_json};
  var qa = document.getElementById("qa") || document.body;
  var clone = qa.cloneNode(true);
  var kill = clone.querySelectorAll("#bio-kb-links,.MathJax,.MathJax_Preview,mjx-container,script,style");
  for (var i = 0; i < kill.length; i++) {{
    if (kill[i].parentNode) kill[i].parentNode.removeChild(kill[i]);
  }}
  var hrs = clone.getElementsByTagName("hr");
  var frontText = "";
  if (hrs.length > 0) {{
    var range = document.createRange();
    range.setStart(clone, 0);
    range.setEndBefore(hrs[0]);
    frontText = range.cloneContents().textContent || "";
  }} else {{
    frontText = clone.textContent || "";
  }}
  var norm = frontText.replace(/[^\\u4e00-\\u9fffA-Za-z0-9]+/g, "").toLowerCase().slice(0, 16);
  var hit = D.M[deck + "|" + norm] || D.M[norm];
  if (!hit && !norm) {{
    var imgs = qa.getElementsByTagName("img");
    for (var j = 0; j < imgs.length; j++) {{
      var src = (imgs[j].getAttribute("src") || "").split("/").pop().split("\\\\").pop().split("?")[0].toLowerCase();
      if (src && D.M["img:" + src]) {{
        hit = D.M["img:" + src];
        break;
      }}
    }}
  }}
  var obs = "00 生物知识库";
  var web = "";
  var label = "生物知识库";
  var obsHash = "";
  var webHash = "";
  if (hit) {{
    var n = D.N[hit[0]];
    var h = D.H[hit[1]];
    obs = n[0];
    web = n[1];
    label = n[2] + (h[0] ? " · " + h[0] : "");
    obsHash = h[0] ? "#" + h[0] : "";
    webHash = h[1] ? "#" + encodeURIComponent(h[1]) : "";
  }} else {{
    for (var k = 0; k < D.F.length; k++) {{
      if (deck.indexOf(D.F[k][0]) !== -1) {{
        obs = D.F[k][1];
        web = D.F[k][2];
        label = D.F[k][3];
        break;
      }}
    }}
  }}
  var box = document.getElementById("bio-kb-links");
  var obsA = document.getElementById("bio-obs-link");
  var webA = document.getElementById("bio-web-link");
  if (!box || !obsA || !webA) return;
  obsA.href = "obsidian://open?vault=Aheiw_notes&file=" + encodeURIComponent("Aheiw/生物/" + obs + obsHash);
  obsA.textContent = "Obsidian: " + label;
  webA.href = "https://aheiw.github.io/biology-notes/" + encodeURI(web) + webHash;
  box.style.display = "block";
}})();
</script>
{MARKER_END}"""


def strip_existing(back: str) -> str:
    pattern = re.compile(
        rf"\n*{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}\s*",
        flags=re.S,
    )
    return pattern.sub("", back).rstrip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Install or remove Anki backlinks.")
    parser.add_argument("--remove", action="store_true", help="Remove installed links.")
    args = parser.parse_args()

    template_block = "" if args.remove else render_template_block(build_lookup_payload())

    available = set(ac("modelNames"))
    updated: list[str] = []
    for model in TARGET_MODELS:
        if model not in available:
            continue
        templates = ac("modelTemplates", modelName=model)
        new_templates: dict[str, dict[str, str]] = {}
        changed = False
        for card_name, tmpl in templates.items():
            back = tmpl.get("Back", "")
            cleaned = strip_existing(back)
            new_back = cleaned if args.remove else (cleaned + "\n\n" + template_block if cleaned else template_block)
            if new_back != back:
                changed = True
            new_templates[card_name] = {"Front": tmpl.get("Front", ""), "Back": new_back}
        if changed:
            ac("updateModelTemplates", model={"name": model, "templates": new_templates})
            updated.append(model)

    print(
        json.dumps(
            {
                "action": "remove" if args.remove else "install",
                "updated_models": updated,
                "widget_bytes": len(template_block.encode("utf-8")),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
