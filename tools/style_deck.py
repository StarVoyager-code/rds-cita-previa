#!/usr/bin/env python3
"""Option 2 of the final presentation: the same deck with the look of the app.

    python tools/style_deck.py
    # presentacion/rds-cita-previa-deck.pptx -> presentacion/rds-cita-previa-deck-estilo.pptx

It reads the deck that tools/make_template_deck.py generates and only restyles
it: same 11 slides, same order, same text. Colours are the ones of the
interface (green #1D5F4F and mint #5EC2A6), content sits on white cards like
the app does, and every slide gets its icon, the RDS logo and a page number.
Regenerate the base deck first, then run this, and both stay in sync.

Dev dependency: python-pptx (same rule as tools/make_template_deck.py).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
except ImportError:  # pragma: no cover - dev tool
    sys.exit("python-pptx is missing: this is a dev tool, not part of the app.")

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "presentacion" / "rds-cita-previa-deck.pptx"
TARGET = ROOT / "presentacion" / "rds-cita-previa-deck-estilo.pptx"
ICONS = ROOT / "assets" / "estilo"

GREEN = RGBColor(0x1D, 0x5F, 0x4F)   # theme-color of the app
GREEN_DARK = RGBColor(0x17, 0x4E, 0x41)
MINT = RGBColor(0x5E, 0xC2, 0xA6)
MINT_LIGHT = RGBColor(0xE3, 0xF4, 0xEE)
BG = RGBColor(0xF4, 0xF7, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x1F, 0x2A, 0x2E)
MUTED = RGBColor(0x5B, 0x6B, 0x70)
LINE = RGBColor(0xD5, 0xDE, 0xDA)

ICON_BY_SLIDE = {
    2: "02-motivacion", 3: "03-objetivos", 4: "04-requisitos", 5: "05-diseno",
    6: "06-arquitectura", 7: "07-tecnologias", 8: "08-implementacion", 9: "09-demo",
    10: "10-lecciones", 11: "11-conclusiones",
}
TEXT_SLIDES = {2, 3, 4, 7, 8, 10}   # title + bullets: the bullets go on a white card
DARK_SLIDES = {1, 11}               # cover and closing: green background
BODY_SIZE = {2: 22, 3: 22, 4: 17, 7: 20, 8: 17, 10: 21, 11: 20}  # fill the card, stay readable


# -- helpers -----------------------------------------------------------------
def _placeholder(slide, idx):
    for shape in slide.shapes:
        if shape.is_placeholder and shape.placeholder_format.idx == idx:
            return shape
    return None


def _send_to_back(slide, shape) -> None:
    tree = slide.shapes._spTree
    tree.remove(shape._element)
    tree.insert(2, shape._element)  # after nvGrpSpPr and grpSpPr


def _background(slide, colour) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = colour


def _shape(slide, kind, x, y, w, h, fill, line=None, name=""):
    shape = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(1)
    shape.shadow.inherit = False
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shape.adjustments[0] = 0.06
    if name:
        shape.name = name
    return shape


def _text(slide, x, y, w, h, text, size, colour, *, bold=False, align=PP_ALIGN.LEFT,
          anchor=MSO_ANCHOR.TOP, name=""):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = colour
    if name:
        box.name = name
    return box


def _recolour_text(shape, colour, size=None, bold=None) -> None:
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.color.rgb = colour
            if size is not None:
                run.font.size = Pt(size)
            if bold is not None:
                run.font.bold = bold


def _bullet_colour(shape, colour) -> None:
    """Colour the bullet glyph only (a:buClr), keeping the layout's bullet."""
    order = ("a:lnSpc", "a:spcBef", "a:spcAft")
    for paragraph in shape.text_frame.paragraphs:
        pPr = paragraph._p.get_or_add_pPr()
        for old in pPr.findall(qn("a:buClr")):
            pPr.remove(old)
        bu = pPr.makeelement(qn("a:buClr"), {})
        srgb = bu.makeelement(qn("a:srgbClr"), {"val": str(colour)})
        bu.append(srgb)
        anchors = [child for child in pPr if child.tag in {qn(tag) for tag in order}]
        if anchors:
            anchors[-1].addnext(bu)
        else:
            pPr.insert(0, bu)


def _logo(slide, x, y, size, fill, ink, font) -> None:
    badge = _shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, size, size, fill, name="logo RDS")
    badge.adjustments[0] = 0.22
    tf = badge.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "RDS"
    run.font.size = Pt(font)
    run.font.bold = True
    run.font.color.rgb = ink


def _icon(slide, number, x, y, size, circle) -> None:
    _shape(slide, MSO_SHAPE.OVAL, x, y, size, size, circle, name="icono fondo")
    inner = size * 0.52
    slide.shapes.add_picture(str(ICONS / f"{ICON_BY_SLIDE[number]}.png"),
                             Inches(x + (size - inner) / 2), Inches(y + (size - inner) / 2),
                             Inches(inner), Inches(inner)).name = "icono"


def _footer(slide, number, total, colour) -> None:
    _text(slide, 0.92, 7.0, 6.0, 0.3, "RDS · Cita previa automatizada", 11, colour, name="pie")
    _text(slide, 10.42, 7.0, 2.0, 0.3, f"{number} / {total}", 11, colour,
          align=PP_ALIGN.RIGHT, name="número")


def _frame_picture(picture) -> None:
    picture.line.color.rgb = LINE
    picture.line.width = Pt(1)


# -- slides ------------------------------------------------------------------
def _cover(slide) -> None:
    _background(slide, GREEN)
    _logo(slide, (13.333 - 1.15) / 2, 0.85, 1.15, MINT, GREEN, 28)
    title = _placeholder(slide, 0)
    title.left, title.top, title.width, title.height = Inches(1.17), Inches(2.25), Inches(11.0), Inches(1.3)
    _recolour_text(title, WHITE, size=46, bold=True)
    _text(slide, 1.17, 3.6, 11.0, 0.6, "Un solo formulario: seguro, hospital y cita confirmada",
          22, MINT, align=PP_ALIGN.CENTER, name="lema")
    team = _placeholder(slide, 1)
    team.left, team.top, team.width, team.height = Inches(1.17), Inches(4.65), Inches(11.0), Inches(0.9)
    _recolour_text(team, WHITE, size=20)
    _text(slide, 1.17, 6.55, 11.0, 0.4, "Español · English · 中文", 14, MINT,
          align=PP_ALIGN.CENTER, name="idiomas")


def _content(slide, number, total) -> None:
    dark = number in DARK_SLIDES
    _background(slide, GREEN if dark else BG)

    title = _placeholder(slide, 0)
    title.left, title.top, title.width, title.height = Inches(1.95), Inches(0.5), Inches(9.6), Inches(0.85)
    title.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    _recolour_text(title, WHITE if dark else GREEN, size=32, bold=True)
    _icon(slide, number, 0.92, 0.5, 0.85, MINT if dark else MINT_LIGHT)
    _logo(slide, 11.82, 0.62, 0.6, MINT if dark else GREEN, GREEN if dark else WHITE, 12)

    body = _placeholder(slide, 1)
    if body is not None:
        card = _shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, 0.92, 1.7, 11.5, 5.05,
                      GREEN_DARK if dark else WHITE, None if dark else LINE, name="tarjeta")
        card.adjustments[0] = 0.03
        _send_to_back(slide, card)
        body.left, body.top, body.width, body.height = Inches(1.3), Inches(1.95), Inches(10.75), Inches(4.6)
        _recolour_text(body, WHITE if dark else INK, size=BODY_SIZE.get(number))
        for paragraph in body.text_frame.paragraphs:
            paragraph.space_after = Pt(12)
        _bullet_colour(body, MINT)

    _footer(slide, number, total, MINT if dark else MUTED)


def _captions(slide) -> None:
    for shape in slide.shapes:
        if shape.shape_type == 13:  # picture
            if shape.name not in ("icono",):
                _frame_picture(shape)
        elif shape.has_text_frame and not shape.is_placeholder and shape.name.startswith("TextBox"):
            text = shape.text_frame.text
            if len(text) < 90:
                _recolour_text(shape, MUTED, size=12)


def _architecture(slide) -> None:
    for shape in slide.shapes:
        if shape.name.startswith("Right Arrow"):
            shape.fill.solid()
            shape.fill.fore_color.rgb = MINT
            shape.line.fill.background()
            continue
        if not shape.has_text_frame:
            continue
        text = shape.text_frame.text
        if shape.name.startswith("Rounded Rectangle"):
            core = text.startswith("D1")
            shape.fill.solid()
            shape.fill.fore_color.rgb = GREEN if core else (MINT_LIGHT if text.startswith("D4") else WHITE)
            shape.line.color.rgb = GREEN if core else MINT
            shape.line.width = Pt(1.25)
            _recolour_text(shape, WHITE if core else INK)
            first = shape.text_frame.paragraphs[0]
            for run in first.runs:
                run.font.bold = True
                run.font.color.rgb = WHITE if core else GREEN
        elif shape.name.startswith("TextBox"):
            _summary_card(slide, shape, 4.5, 1.95)


def _summary_card(slide, box, top, height) -> None:
    card = _shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, 0.92, top, 11.5, height, WHITE, LINE, name="tarjeta")
    card.adjustments[0] = 0.08
    _send_to_back(slide, card)
    box.left, box.top, box.width = Inches(1.3), Inches(top + 0.2), Inches(10.75)
    _recolour_text(box, INK)


def _demo(slide) -> None:
    for shape in slide.shapes:
        if shape.name == "TextBox 8":
            _summary_card(slide, shape, 4.95, 1.75)


def _closing(slide) -> None:
    _text(slide, 0.92, 6.25, 11.5, 0.5, "¡Gracias!  ·  ¿Preguntas?", 24, MINT,
          bold=True, align=PP_ALIGN.CENTER, name="gracias")


def style(source: Path, target: Path) -> None:
    prs = Presentation(source)
    slides = list(prs.slides)
    total = len(slides)
    if total != 11:
        raise RuntimeError(f"expected the 11 slides of the template, got {total}")

    _cover(slides[0])
    for number, slide in enumerate(slides[1:], start=2):
        _content(slide, number, total)
    _captions(slides[4])
    _architecture(slides[5])
    _captions(slides[8])
    _demo(slides[8])
    _closing(slides[10])

    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Restyle the final deck with the look of the app.")
    parser.add_argument("--source", default=str(SOURCE))
    parser.add_argument("--out", default=str(TARGET))
    args = parser.parse_args(argv)
    style(Path(args.source), Path(args.out))
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
