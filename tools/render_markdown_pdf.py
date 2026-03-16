from __future__ import annotations

import argparse
import html
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_styles() -> dict[str, ParagraphStyle]:
    styles = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "TitleCustom",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=27,
            textColor=HexColor("#111111"),
            spaceAfter=10,
            alignment=TA_LEFT,
        ),
        "h1": ParagraphStyle(
            "Heading1Custom",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=HexColor("#111111"),
            spaceBefore=10,
            spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "Heading2Custom",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=HexColor("#222222"),
            spaceBefore=8,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "BodyCustom",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=10.5,
            leading=14,
            textColor=HexColor("#222222"),
            spaceAfter=4,
        ),
        "bullet": ParagraphStyle(
            "BulletCustom",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=10.5,
            leading=14,
            leftIndent=12,
            firstLineIndent=-8,
            bulletIndent=0,
            textColor=HexColor("#222222"),
            spaceAfter=3,
        ),
        "mono": ParagraphStyle(
            "MonoCustom",
            parent=styles["Code"],
            fontName="Courier",
            fontSize=9,
            leading=12,
            leftIndent=10,
            textColor=HexColor("#222222"),
            backColor=HexColor("#f4f4f4"),
            borderPadding=5,
            spaceAfter=4,
        ),
    }


def inline_markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    parts = escaped.split("`")
    if len(parts) == 1:
        return escaped
    rebuilt: list[str] = []
    for index, part in enumerate(parts):
        if index % 2 == 1:
            rebuilt.append(f"<font face='Courier'>{part}</font>")
        else:
            rebuilt.append(part)
    return "".join(rebuilt)


def markdown_to_story(text: str) -> list:
    styles = build_styles()
    story: list = []
    in_code = False
    code_lines: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip()

        if line.strip().startswith("```"):
            if in_code:
                block = "<br/>".join(html.escape(item) for item in code_lines)
                story.append(Paragraph(block, styles["mono"]))
                story.append(Spacer(1, 3))
                code_lines = []
                in_code = False
            else:
                in_code = True
            continue

        if in_code:
            code_lines.append(line)
            continue

        if not line.strip():
            story.append(Spacer(1, 5))
            continue

        if line.startswith("# "):
            story.append(Paragraph(inline_markdown_to_html(line[2:].strip()), styles["title"]))
            continue

        if line.startswith("## "):
            story.append(Paragraph(inline_markdown_to_html(line[3:].strip()), styles["h1"]))
            continue

        if line.startswith("### "):
            story.append(Paragraph(inline_markdown_to_html(line[4:].strip()), styles["h2"]))
            continue

        if line.lstrip().startswith("- "):
            content = line.lstrip()[2:].strip()
            story.append(
                Paragraph(
                    inline_markdown_to_html(content),
                    styles["bullet"],
                    bulletText="•",
                )
            )
            continue

        if line[:2].isdigit() and line[2:4] == ". ":
            story.append(
                Paragraph(
                    inline_markdown_to_html(line.strip()),
                    styles["bullet"],
                )
            )
            continue

        story.append(Paragraph(inline_markdown_to_html(line), styles["body"]))

    if code_lines:
        block = "<br/>".join(html.escape(item) for item in code_lines)
        story.append(Paragraph(block, styles["mono"]))

    return story


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    text = args.input.read_text(encoding="utf-8")
    story = markdown_to_story(text)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(args.output),
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=args.input.stem,
        author="Codex",
    )
    doc.build(story)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
