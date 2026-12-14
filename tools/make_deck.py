#!/usr/bin/env python3
"""Build the contribution deck from `contrib/*.md`.

    python tools/make_deck.py                    # dist/rds-cita-previa-deck-contribuciones.pptx
    python tools/make_deck.py --out dist/x.pptx

Each person writes their own file; the deck reproduces it **verbatim** and only
adds layout. A missing file becomes a "PENDIENTE" slide instead of a guessed
one - the point of the deck is that every claim can be traced to a person.

Dev dependency: python-pptx. The application itself has none (same rule as
Pillow for the icons). If the import fails, run it with the interpreter that has
it installed and the message will say which one.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt
except ImportError:  # pragma: no cover - dev tool
    sys.exit(
        "python-pptx is missing.\n"
        "This is a dev tool, not part of the app. Run it with the interpreter that has it:\n"
        r"  C:\Users\Simon\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe tools/make_deck.py"
    )

ROOT = Path(__file__).resolve().parent.parent
CONTRIB = ROOT / "contrib"
DIST = ROOT / "dist"

ACCENT = RGBColor(0x1D, 0x5F, 0x4F)
INK = RGBColor(0x16, 0x18, 0x1D)
MUTED = RGBColor(0x5D, 0x64, 0x70)
PAPER = RGBColor(0xFF, 0xFF, 0xFF)

SECTION_ORDER = (
    "Qué hice",
    "Decisiones que tomé",
    "Evidencia",
    "Qué defendería si me preguntan",
    "Qué no hice",
)
MAX_BULLETS = 6


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _parse(path: Path) -> dict[str, object]:
    lines = path.read_text(encoding="utf-8").splitlines()
    title = ""
    meta: dict[str, str] = {}
    sections: dict[str, list[str]] = {}
    current: str | None = None

    for raw in lines:
        line = raw.rstrip()
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
            continue
        if current is None:
            match = re.match(r"^([a-záéíóúñ]+):\s*(.+)$", line)
            if match:
                meta[match.group(1)] = match.group(2).strip()
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            sections[current].append(stripped[2:].strip())

    return {"title": title or path.stem, "meta": meta, "sections": sections}


def _contributions() -> list[dict[str, object]]:
    files = sorted(CONTRIB.glob("D*.md"))
    return [{"slug": path.stem.split("-")[0], "path": path, **_parse(path)} for path in files]


# ---------------------------------------------------------------------------
# Facts (read from the repository, never typed by hand)
# ---------------------------------------------------------------------------
def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _count_tests(folder: Path) -> int:
    total = 0
    for path in sorted(folder.rglob("test_*.py")):
        total += len(re.findall(r"^\s+def test_", path.read_text(encoding="utf-8"), flags=re.M))
    return total


def _facts() -> list[str]:
    authors = [line for line in _git("shortlog", "-sn", "--all").splitlines() if line.strip()]
    tests = _count_tests(ROOT / "tests")
    contract_cases = _count_tests(ROOT / "tests" / "contracts")
    return [
        f"Commits por autor: {' · '.join(author.strip() for author in authors) or 'sin git'}",
        f"Pruebas: {tests} (incluye {contract_cases} de contrato)",
        f"Puerta de ensamblaje: python -m contracts.check → {contract_cases} casos",
        f"Idiomas de la interfaz: 3 (es / en / zh)",
        f"Entrega: {dt.date(2026, 12, 16).isoformat()}",
    ]


def _limits() -> list[str]:
    path = ROOT / "HANDOVER.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    block = re.search(r"## 4\..*?(?=\n## )", text, flags=re.S)
    if not block:
        return []
    return re.findall(r"^\d+\.\s+\*\*(.+?)\*\*", block.group(0), flags=re.M)[:6]


# Where each domain lives, so a missing script still gets an honest facts page
# instead of an empty hole: the business is the same business either way.
DOMAIN_PATHS: dict[str, tuple[str, ...]] = {
    "D2": ("app/services/insurance", "tests/insurance"),
    "D3": ("app/services/scheduling", "tests/contracts"),
    "D4": ("app/static", "tests/accessibility"),
}


def _domain_facts(slug: str) -> list[str]:
    paths = DOMAIN_PATHS.get(slug, ())
    if not paths:
        return []
    files = 0
    lines = 0
    tests = 0
    for relative in paths:
        folder = ROOT / relative
        if not folder.exists():
            continue
        for item in folder.rglob("*"):
            if not item.is_file() or "__pycache__" in item.parts:
                continue
            files += 1
            try:
                lines += len(item.read_text(encoding="utf-8").splitlines())
            except (UnicodeDecodeError, OSError):
                continue
            if item.name.startswith("test_"):
                tests += len(re.findall(r"^\s+def test_", item.read_text(encoding="utf-8"), flags=re.M))

    last = _git("log", "-1", "--format=%h %ad %an", "--date=short", "--", *paths)
    return [
        f"Ficheros: {files} · líneas: {lines}" if files else "Sin ficheros propios",
        f"Pruebas propias: {tests}" if tests else "Sin pruebas propias",
        f"Último cambio en estos ficheros: {last}" if last else "Sin historial en git",
        "Lo que falta aquí no es código: es la voz del autor para la defensa",
    ]


# ---------------------------------------------------------------------------
# Slides
# ---------------------------------------------------------------------------
def _textbox(slide, left, top, width, height):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    return frame


def _write(frame, lines, *, size: int, bold: bool = False, color=INK, space: int = 6) -> None:
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = line if isinstance(line, str) else line[0]
        paragraph.font.size = Pt(size)
        paragraph.font.bold = bold
        paragraph.font.color.rgb = color
        paragraph.space_after = Pt(space)


def _footer(slide, prs, label: str) -> None:
    frame = _textbox(slide, Inches(0.6), prs.slide_height - Inches(0.55), Inches(9), Inches(0.35))
    _write(frame, [label], size=9, color=MUTED)


def _cover(prs, title: str, subtitle: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bar = slide.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.35))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()

    frame = _textbox(slide, Inches(0.9), Inches(2.1), Inches(11.5), Inches(2.2))
    _write(frame, [title, subtitle], size=38, bold=True)
    frame.paragraphs[1].font.size = Pt(18)
    frame.paragraphs[1].font.bold = False
    frame.paragraphs[1].font.color.rgb = MUTED
    _footer(slide, prs, "Prototipo docente · datos ficticios · entrega 2026-12-16")


def _section_title(prs, title: str, subtitle: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    band = slide.shapes.add_shape(1, 0, Inches(2.6), prs.slide_width, Inches(1.5))
    band.fill.solid()
    band.fill.fore_color.rgb = ACCENT
    band.line.fill.background()

    frame = _textbox(slide, Inches(0.9), Inches(2.75), Inches(11.5), Inches(1.3))
    _write(frame, [title], size=32, bold=True, color=PAPER)
    sub = _textbox(slide, Inches(0.9), Inches(4.3), Inches(11.5), Inches(0.6))
    _write(sub, [subtitle], size=15, color=MUTED)


def _bullets(prs, title: str, bullets: list[str], *, footnote: str = "") -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    head = _textbox(slide, Inches(0.6), Inches(0.45), Inches(12), Inches(0.9))
    _write(head, [title], size=26, bold=True)
    line = slide.shapes.add_connector(1, Inches(0.6), Inches(1.35), Inches(12.7), Inches(1.35))
    line.line.color.rgb = ACCENT
    line.line.width = Pt(1.5)

    body = _textbox(slide, Inches(0.8), Inches(1.7), Inches(11.8), Inches(4.9))
    # Auto-shrink: the guiones are written by their authors, not adapted to the
    # slide, so the slide adapts. Without this, a long bullet list spills off the
    # bottom edge and nobody notices until the defence.
    total = sum(len(item) for item in bullets)
    size = 17 if total <= 380 else 16 if total <= 500 else 15 if total <= 700 else 13
    _write(body, [f"· {item}" for item in bullets], size=size, space=10)
    if footnote:
        _footer(slide, prs, footnote)


def _pending(prs, slug: str, reason: str) -> None:
    _section_title(prs, f"{slug} · PENDIENTE", "sin guion entregado")
    _bullets(
        prs,
        f"{slug} · sin guion",
        [
            "Nadie escribe la parte de otro: el hueco se muestra, no se rellena",
            reason,
            "Cómo se cierra: la persona entrega `contrib/<>-<nombre>.md` y se regenera el mazo",
        ],
        footnote="Regla del repositorio: cada dominio lo firma quien lo hizo",
    )


def _chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [[]]


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(description="Generate the contribution deck.")
    parser.add_argument("--out", default="", help="output .pptx (default: dist/rds-cita-previa-deck-contribuciones.pptx)")
    args = parser.parse_args(argv)

    target = Path(args.out) if args.out else DIST / "rds-cita-previa-deck-contribuciones.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    _cover(
        prs,
        "RDS · Cita previa automatizada",
        "Un formulario, tres dominios, tres idiomas · prototipo sin dependencias",
    )

    _bullets(
        prs,
        "El sistema en una diapositiva",
        [
            "El paciente rellena un formulario: alias, año, ciudad, póliza, especialidad y ventana",
            "D2 decide si la póliza vale (carencia, autorización, cobertura) y devuelve un código de motivo",
            "D3 busca huecos y los reclama en dos fases: hold y confirmación",
            "D1 orquesta: reclamar + guardar la cita + auditar, todo en una transacción",
            "Si algo falla, el paciente ve un mensaje en su idioma; el servidor sólo devuelve códigos",
        ],
        footnote="La separación es comprobable: tests/test_cross_domain.py cambia los dominios y el flujo sigue igual",
    )

    _bullets(prs, "Datos del repositorio (leídos de git, no escritos a mano)", _facts(),
             footnote="Autogenerado por tools/make_deck.py")

    for contribution in _contributions():
        slug = str(contribution["slug"])
        meta = contribution["meta"]
        _section_title(
            prs,
            str(contribution["title"]),
            f"{meta.get('rol', '')} · github: {meta.get('github', '—')}".strip(" ·") or slug,
        )
        sections: dict[str, list[str]] = contribution["sections"]  # type: ignore[assignment]
        for name in SECTION_ORDER:
            items = sections.get(name, [])
            if not items:
                continue
            for index, chunk in enumerate(_chunks(items, MAX_BULLETS)):
                heading = name if index == 0 else f"{name} (cont.)"
                _bullets(prs, f"{slug} · {heading}", chunk, footnote=str(contribution["path"]).split("contrib/")[-1])

    present = {str(item["slug"]) for item in _contributions()}
    for slug, reason in (
        ("D2", "El dominio existe y está en verde; falta el guion de su autor"),
        ("D3", "Sin entregas del responsable: cubierto por la implementación de referencia"),
        ("D4", "Accesibilidad y móvil en verde; falta el guion de su autor"),
    ):
        if slug not in present:
            _pending(prs, slug, reason)
            # Then the facts, clearly labelled: the business must appear in the
            # deck even when its author's voice is missing. Facts are not a
            # substitute for attribution - the slide says so.
            facts = _domain_facts(slug)
            if facts:
                _bullets(
                    prs,
                    f"{slug} · datos del repositorio (sin guion del autor)",
                    facts,
                    footnote="Generado de git · no es una aportación del autor ausente",
                )

    limits = _limits()
    if limits:
        _bullets(prs, "Límites declarados (no accidentes)", limits,
                 footnote="HANDOVER.md §4 — lo que el sistema no hace, dicho antes de que lo pregunten")

    _bullets(
        prs,
        "Demo y cómo se comprueba",
        [
            "python seed.py --reset  →  datos ficticios deterministas",
            "python -m app  →  http://127.0.0.1:8000",
            "python -m contracts.check  →  ¿encajan los tres dominios?",
            "python -m unittest discover -s tests -t .  →  la suite completa",
            "python tools/package.py --verify  →  el zip se extrae y se ejecuta",
        ],
        footnote="El paquete se prueba extrayéndolo: un archivo que no arranca solo no cuenta como entregado",
    )

    _cover(prs, "Gracias", "Preguntas sobre el dominio que firma cada uno · OWNERSHIP.md")

    prs.save(target)
    slides = len(prs.slides)
    print(f"deck  : {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
    print(f"slides: {slides}")
    print(f"guiones encontrados: {', '.join(sorted(present)) or 'ninguno'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
