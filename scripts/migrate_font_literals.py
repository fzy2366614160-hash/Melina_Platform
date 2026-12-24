# -*- coding: utf-8 -*-
"""Migrate hardcoded font-size:Npx to FONT_* tokens in a Python file."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SIZE_TOKEN = {
    13: "FONT_XS",
    14: "FONT_XS",
    15: "FONT_XS",
    16: "FONT_XS",
    17: "FONT_BODY",
    18: "FONT_BODY",
    20: "FONT_EMPH",
    22: "FONT_H3",
    24: "FONT_H2",
    26: "FONT_PAGE",
    28: "FONT_PAGE",
    32: "FONT_PAGE",
}

IMPORT_LINE = (
    "from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, "
    "FONT_PAGE, FONT_XS, label_css\n"
)


def px_to_token(px: int) -> str:
    return SIZE_TOKEN.get(px, "FONT_XS")


def ensure_import(text: str) -> str:
    if "from app.common.typography import" in text:
        return text
    m = re.search(r"(from __future__ import annotations\n\n)", text)
    if m:
        return text.replace(m.group(1), m.group(1) + IMPORT_LINE, 1)
    return IMPORT_LINE + text


def repl_setstyle(match: re.Match[str]) -> str:
    body = match.group(1)
    fs = re.search(r"font-size:(\d+)px", body)
    if not fs:
        return match.group(0)
    token = px_to_token(int(fs.group(1)))
    body = re.sub(r"font-size:\d+px;\s*", "", body)
    fw = re.search(r"font-weight:(\d+)", body)
    body = re.sub(r"font-weight:\d+;\s*", "", body)
    color_m = re.search(r"color:([^;\"]+)", body)
    if not color_m:
        return match.group(0)
    color = color_m.group(1).strip()
    extra_parts: list[str] = []
    for prop in ("padding", "background", "border-radius", "min-width", "min-height"):
        pm = re.search(rf"{prop}:([^;\"]+)", body)
        if pm:
            extra_parts.append(f"{prop}:{pm.group(1).strip()}")
    extra = " ".join(extra_parts)
    if fw:
        if extra:
            return (
                f'.setStyleSheet(label_css({token}, "{color}", '
                f'weight={fw.group(1)}, extra="{extra}"))'
            )
        return f'.setStyleSheet(label_css({token}, "{color}", weight={fw.group(1)}))'
    if extra:
        return f'.setStyleSheet(label_css({token}, "{color}", extra="{extra}"))'
    return f'.setStyleSheet(label_css({token}, "{color}"))'


def migrate_file(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    text = ensure_import(text)
    text = re.sub(r'\.setStyleSheet\("([^"]+)"\)', repl_setstyle, text)
    text = re.sub(
        r"font-size:(\d+)px",
        lambda m: f'font-size:" + str({px_to_token(int(m.group(1)))}) + "px',
        text,
    )
    path.write_text(text, encoding="utf-8")
    return len(re.findall(r"font-size:\d+px", text))


def main() -> None:
    targets = [Path(p) for p in sys.argv[1:]]
    if not targets:
        print("usage: migrate_font_literals.py <file> ...")
        sys.exit(1)
    for path in targets:
        remaining = migrate_file(path if path.is_absolute() else ROOT / path)
        print(f"{path}: remaining literal font-size:Npx = {remaining}")


if __name__ == "__main__":
    main()
