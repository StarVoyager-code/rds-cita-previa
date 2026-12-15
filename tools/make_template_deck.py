#!/usr/bin/env python3
"""Build the final presentation from the course template.

The template is the source of truth for structure: 11 slides in a fixed order,
white background, same master and layouts. This script only fills the
placeholders and adds screenshots / one diagram. It does not add or reorder
slides.

Dev dependency: python-pptx (same rule as the other tools; the app itself has
no dependencies).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
except ImportError:  # pragma: no cover - dev tool
    sys.exit("python-pptx is missing; run with the bundled Python that has it")

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "assets" / "plantilla_presentacion.pptx"
SHOTS = ROOT / "assets" / "screenshots"
if not SHOTS.is_dir():
    SHOTS = ROOT / "dist" / "screenshots"
DIST = ROOT / "dist"
PRESENTACION = ROOT / "presentacion"

ACCENT = RGBColor(0x15, 0x60, 0x82)      # theme accent1
LIGHT = RGBColor(0xE8, 0xF1, 0xF7)       # soft fill for diagram boxes
INK = RGBColor(0x0E, 0x28, 0x41)         # theme dk1
MUTED = RGBColor(0x55, 0x66, 0x77)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
def _set_title(slide, text: str) -> None:
    for shape in slide.shapes:
        if shape.is_placeholder and shape.placeholder_format.idx == 0:
            shape.text_frame.text = text
            return
    raise RuntimeError("slide has no title placeholder")


def _fill_body(slide, bullets: list[str], size: int = 18) -> None:
    for shape in slide.shapes:
        if shape.is_placeholder and shape.placeholder_format.idx == 1:
            tf = shape.text_frame
            tf.clear()
            for index, text in enumerate(bullets):
                paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
                paragraph.text = text
                paragraph.level = 0
                for run in paragraph.runs:
                    run.font.size = Pt(size)
                    run.font.color.rgb = INK
                paragraph.space_after = Pt(8)
            return
    raise RuntimeError("slide has no body placeholder")


def _remove_body_placeholder(slide) -> None:
    for shape in list(slide.shapes):
        if shape.is_placeholder and shape.placeholder_format.idx == 1:
            shape._element.getparent().remove(shape._element)


def _caption(slide, text: str, left: float, top: float, width: float) -> None:
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(0.32))
    tf = box.text_frame
    tf.word_wrap = True
    paragraph = tf.paragraphs[0]
    paragraph.text = text
    for run in paragraph.runs:
        run.font.size = Pt(10)
        run.font.color.rgb = MUTED


def _picture(slide, name: str, left: float, top: float, width: float) -> float:
    path = SHOTS / name
    if not path.is_file():
        raise FileNotFoundError(path)
    picture = slide.shapes.add_picture(str(path), Inches(left), Inches(top), width=Inches(width))
    return picture.height / 914400


def _box(slide, left: float, top: float, width: float, height: float,
         text: str, *, size: int = 13, fill=LIGHT, font_color=INK, bold_first_line=True) -> None:
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = ACCENT
    shape.line.width = Pt(1.25)
    tf = shape.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.12)
    tf.margin_right = Inches(0.12)
    tf.margin_top = Inches(0.06)
    tf.margin_bottom = Inches(0.06)
    lines = text.split("\n")
    for index, line in enumerate(lines):
        paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        paragraph.text = line
        paragraph.alignment = 2  # center
        for run in paragraph.runs:
            run.font.size = Pt(size)
            run.font.color.rgb = font_color
            run.font.bold = bold_first_line and index == 0
    tf.vertical_anchor = 3  # middle


def _arrow(slide, left: float, top: float) -> None:
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RIGHT_ARROW, Inches(left), Inches(top), Inches(0.42), Inches(0.26)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = ACCENT
    shape.line.fill.background()


# ---------------------------------------------------------------------------
# Slides
# ---------------------------------------------------------------------------
def _build(template: Path, out: Path) -> None:
    prs = Presentation(template)
    if len(prs.slides) != 11:
        raise RuntimeError(f"expected 11 template slides, got {len(prs.slides)}")

    slides = list(prs.slides)

    # 1. Portada ------------------------------------------------------------
    _set_title(slides[0], "RDS · Cita previa automatizada")
    for shape in slides[0].shapes:
        if shape.is_placeholder and shape.placeholder_format.idx == 1:
            shape.text_frame.text = "Simón Ren · David Pillco · Alexis (Kyrz95)"

    # 2. Motivación ---------------------------------------------------------
    _set_title(slides[1], "Motivación")
    _fill_body(slides[1], [
        "Pedir una cita no urgente obliga a tratar con dos sistemas desconectados: primero la aseguradora y después el hospital.",
        "El paciente repite los mismos datos en cada paso y busca los huecos a mano.",
        "RDS propone un único formulario y un flujo automático: seguro → hospital → hueco → cita confirmada.",
        "El prototipo es local y usa datos 100 % ficticios: no contacta con ninguna aseguradora ni hospital real.",
    ], size=19)

    # 3. Objetivos ----------------------------------------------------------
    _set_title(slides[2], "Objetivos")
    _fill_body(slides[2], [
        "Demostrar de punta a punta el flujo de cita previa con un único formulario.",
        "Verificar pólizas simuladas: estado, cobertura, carencia y autorización previa con caducidad.",
        "Buscar huecos por centro, especialidad y ventana temporal, y reservarlos sin dobles citas.",
        "Permitir consultar, cancelar, reprogramar y ejercer el borrado de los datos.",
        "Proteger la privacidad por diseño y cumplir los plazos de conservación.",
        "Ofrecer una interfaz accesible, en tres idiomas y con vista móvil instalable.",
    ], size=18)

    # 4. Análisis de requisitos --------------------------------------------
    _set_title(slides[3], "Análisis de requisitos")
    _fill_body(slides[3], [
        "Must: formulario único; aseguradora simulada; catálogo de hospitales y huecos; crear, consultar y cancelar; persistencia en SQLite.",
        "Should: detección de conflictos; rutas de fallo claras; registro de auditoría de las escrituras.",
        "Won't: APIs reales, datos personales reales, pagos, SMS o correo y app nativa.",
        "Privacidad: minimización, pseudonimización, póliza solo como hash y derecho de supresión.",
        "Seguridad: token de acceso, un paciente solo ve sus citas, borrado en cascada y auditoría sin datos personales.",
        "Calidad: contratos entre dominios, pruebas automatizadas y CI en cada push.",
    ], size=17)

    # 5. Diseño (prototipos de la interfaz) --------------------------------
    _set_title(slides[4], "Diseño (prototipos de la interfaz)")
    _remove_body_placeholder(slides[4])
    _picture(slides[4], "01-form-es-desktop.png", 0.92, 1.95, 5.35)
    _picture(slides[4], "03-slots-es.png", 6.72, 1.95, 5.35)
    _caption(slides[4], "Un solo formulario y tres idiomas (es / en / zh).", 0.92, 5.85, 5.35)
    _caption(slides[4], "Huecos filtrados por centro, especialidad y ventana temporal.", 6.72, 5.85, 5.35)

    # 6. Arquitectura -------------------------------------------------------
    _set_title(slides[5], "Arquitectura")
    _remove_body_placeholder(slides[5])
    _box(slides[5], 2.1, 1.95, 9.1, 0.68,
         "D4 · Interfaz accesible (WCAG 2.1 AA) y vista móvil instalable — David", size=13)
    _box(slides[5], 0.92, 3.02, 3.15, 1.22,
         "D2 · Seguros — David\ncarencia · cobertura\nautorización con caducidad", size=12)
    _box(slides[5], 4.72, 3.02, 3.95, 1.22,
         "D1 · Orquestación — Simón\nbooking · HTTP · privacidad\ni18n · auditoría · retención", size=12)
    _box(slides[5], 9.25, 3.02, 3.15, 1.22,
         "D3 · Agenda — Alexis\nduración · capacidad\nbloqueos · hold persistente", size=12)
    _arrow(slides[5], 4.18, 3.50)
    _arrow(slides[5], 8.72, 3.50)
    box = slides[5].shapes.add_textbox(Inches(0.92), Inches(4.55), Inches(11.5), Inches(1.85))
    tf = box.text_frame
    tf.word_wrap = True
    lines = [
        "Contratos versionados (D2 v1.0 · D3 v1.1) y mismos tipos en Python: las implementaciones se cambian sin tocar D1.",
        "python -m contracts.check: 32 casos en verde · 215 pruebas · SQLite con WAL.",
        "Confirmar un hueco y guardar la cita ocurre en la misma transacción (hold + confirm + cita + auditoría).",
    ]
    for index, line in enumerate(lines):
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.text = line
        for run in p.runs:
            run.font.size = Pt(15)
            run.font.color.rgb = INK
        p.space_after = Pt(6)

    # 7. Tecnologías implicadas --------------------------------------------
    _set_title(slides[6], "Tecnologías implicadas")
    _fill_body(slides[6], [
        "Python 3.12 y solo biblioteca estándar: cero dependencias en producción.",
        "SQLite con WAL, transacciones BEGIN IMMEDIATE e índices parciales.",
        "Servidor HTTP con http.server y API JSON propia; interfaz HTML, CSS y JavaScript vanilla.",
        "Internacionalización con catálogos es/en/zh y errores que viajan como códigos.",
        "HMAC-SHA256 para pólizas, SHA-256 para tokens y cabeceras CSP.",
        "Calidad: unittest, contracts.check y CI en GitHub Actions (Ubuntu, Python 3.12).",
    ], size=18)

    # 8. Implementación -----------------------------------------------------
    _set_title(slides[7], "Implementación")
    _fill_body(slides[7], [
        "Modelo: patient, policy, hospital, slot, appointment y audit_log; D2 y D3 añaden tablas d2_* y d3_*.",
        "Flujo: match (póliza y huecos) → confirm (hold + cita + auditoría en una transacción) → código y token.",
        "La póliza nunca se guarda en claro: HMAC con la clave fuera de la base; alias y tokens sin datos personales.",
        "D2: cobertura, carencia y autorización por especialidad; D3: duración, capacidad > 1, bloqueos, hold persistente y reprogramación.",
        "Retención: purga por plazos (30 días canceladas, 6 meses confirmadas, 12 meses pacientes y auditoría).",
        "215 pruebas (32 de contrato) y un paquete que se extrae y se ejecuta solo.",
    ], size=16)

    # 9. Demo ---------------------------------------------------------------
    _set_title(slides[8], "Demo")
    _remove_body_placeholder(slides[8])
    width = 3.55
    gap = 0.31
    lefts = [0.92, 0.92 + width + gap, 0.92 + 2 * (width + gap)]
    images = ["03-slots-es.png", "05-confirmed-es.png", "08-error-expired-es.png"]
    captions = ["Huecos disponibles", "Cita confirmada", "Fallo explicado"]
    for left, image, caption in zip(lefts, images, captions):
        height = _picture(slides[8], image, left, 1.95, width)
        _caption(slides[8], caption, left, 1.95 + height + 0.05, width)
    box = slides[8].shapes.add_textbox(Inches(0.92), Inches(4.98), Inches(11.5), Inches(1.6))
    tf = box.text_frame
    tf.word_wrap = True
    for index, line in enumerate([
        "Escritorio: python seed.py --reset y python -m app.",
        "Rutas de fallo: póliza no vigente · sin huecos · hospital que rechaza la aseguradora.",
        "Tres idiomas (es / en / zh), accesibilidad y móvil instalable; también hay demo en vivo.",
    ]):
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.text = line
        for run in p.runs:
            run.font.size = Pt(15)
            run.font.color.rgb = INK
        p.space_after = Pt(6)

    # 10. Lecciones aprendidas ---------------------------------------------
    _set_title(slides[9], "Lecciones aprendidas")
    _fill_body(slides[9], [
        "Contratos primero: permiten trabajar en paralelo y comprobar el ensamblaje con un comando.",
        "La revisión cruzada funciona: D4 detectó que el manifest bloqueaba la orientación (WCAG 1.3.4).",
        "Pruebas de integración reales: concurrencia, hold caducado, purga y cambio de implementación.",
        "La privacidad es más fácil si se diseña en el esquema que si se añade después.",
        "La implementación de referencia de cada dominio permite avanzar en paralelo sin bloquear la integración.",
        "Repartir no basta: cada dominio necesita dueño, fecha y revisión.",
    ], size=16)

    # 11. Conclusiones ------------------------------------------------------
    _set_title(slides[10], "Conclusiones")
    _fill_body(slides[10], [
        "Prototipo funcional, local y reproducible: un formulario y todo el flujo de cita previa.",
        "Cuatro dominios ensamblados con contrato: 32/32 en verde y 215 pruebas.",
        "Privacidad por diseño, tres idiomas, accesibilidad WCAG 2.1 AA y vista móvil instalable.",
        "Fuera de alcance: APIs reales, app nativa, SMS/correo y cuentas de usuario.",
        "Siguientes pasos: autenticación, limitación de peticiones, capacidad > 1 en el flujo de D1 y copias de seguridad.",
    ], size=18)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

    parser = argparse.ArgumentParser(description="Fill the course template for RDS.")
    parser.add_argument("--template", default=str(TEMPLATE))
    parser.add_argument("--out", default=str(PRESENTACION / "rds-cita-previa-deck.pptx"))
    args = parser.parse_args(argv)
    _build(Path(args.template), Path(args.out))
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
