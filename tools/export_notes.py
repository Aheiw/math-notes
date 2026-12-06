"""Export the math folder from the Obsidian vault into Quartz content/."""
from pathlib import Path
import argparse
import re
import shutil

PROJECT = Path(__file__).resolve().parents[1]
PREFIX = "Aheiw/数学/"
ALLOWED_EXTS = {".md", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf"}


def rewrite_links(text: str) -> str:
    def replace_wikilink(m: re.Match[str]) -> str:
        embed, target = m.group(1), m.group(2)
        if target.startswith(PREFIX):
            target = target[len(PREFIX) :]
        base, *alias = target.split("|", 1)
        name, *anchor = base.split("#", 1)
        if name in ("00 数学知识库", "00 数学知识库.md", "数学知识库", "数学知识库.md"):
            base = "index" + ("#" + anchor[0] if anchor else "")
            return f"{embed}[[{base}|{alias[0] if alias else '数学知识库'}]]"
        return f"{embed}[[{target}]]"

    return re.sub(r"(!?)\[\[([^\]]+)\]\]", replace_wikilink, text)


def export(source: Path) -> None:
    source = source.resolve()
    home_file = source / "00 数学知识库.md"
    if not home_file.is_file():
        raise ValueError(f"Expected {home_file} to exist")

    dest = PROJECT / "content"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    count = 0
    for p in source.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in ALLOWED_EXTS:
            continue
        rel = p.relative_to(source)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if p.name == "00 数学知识库.md":
            rel = Path("index.md")

        out_path = dest / rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() == ".md":
            content = p.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
            out_path.write_text(rewrite_links(content), encoding="utf-8")
        else:
            shutil.copy2(p, out_path)
        count += 1

    print(f"Exported {count} files to {dest}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    export(args.source)


if __name__ == "__main__":
    main()
