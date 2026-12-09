#!/usr/bin/env python3
"""Generate the installability icons (dev tool, not part of the app).

    python tools/make_icons.py

Requires Pillow. The application itself has zero dependencies; this script is
only needed when the icon design changes, and its output is committed so a
checkout does not need Pillow at all.

Two families, on purpose:
  * ``icon-<n>.png``           - "any": the OS may round it, so the artwork
                                 already has rounded corners;
  * ``icon-maskable-<n>.png``  - "maskable": the OS crops it to its own shape,
                                 so the artwork sits inside the safe zone
                                 (80% of the canvas) and the background bleeds
                                 to the edges.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"
ACCENT = (29, 95, 79)  # #1d5f4f, the --accent of style.css
INK = (255, 255, 255)
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    raise SystemExit("no bold font found; edit FONT_CANDIDATES")


def _draw(size: int, *, maskable: bool) -> Image.Image:
    image = Image.new("RGB", (size, size), ACCENT)
    draw = ImageDraw.Draw(image)

    if not maskable:
        # Rounded square: matches the app's --radius language.
        radius = int(size * 0.22)
        draw.rounded_rectangle(
            [(0, 0), (size - 1, size - 1)], radius=radius, fill=ACCENT
        )

    # Maskable art must stay inside the safe zone: 80% of the canvas.
    box = size * 0.8 if maskable else size
    font = _font(int(box * 0.34))
    text = "RDS"
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    draw.text(
        (
            (size - (right - left)) / 2 - left,
            (size - (bottom - top)) / 2 - top - box * 0.02,
        ),
        text,
        font=font,
        fill=INK,
    )

    # A subtle calendar tick under the wordmark: reads as "cita", not as a logo.
    bar_w = box * 0.30
    bar_h = max(2, int(box * 0.035))
    y = (size + (bottom - top)) / 2 + box * 0.06
    draw.rounded_rectangle(
        [((size - bar_w) / 2, y), ((size + bar_w) / 2, y + bar_h)],
        radius=bar_h / 2,
        fill=INK,
    )
    return image


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    OUT.mkdir(parents=True, exist_ok=True)
    outputs = []
    for size in (192, 512):
        any_icon = _draw(size, maskable=False)
        path = OUT / f"icon-{size}.png"
        any_icon.save(path, "PNG", optimize=True)
        outputs.append(path)

        mask_icon = _draw(size, maskable=True)
        path = OUT / f"icon-maskable-{size}.png"
        mask_icon.save(path, "PNG", optimize=True)
        outputs.append(path)

    # iOS ignores the manifest icons for the home screen; it wants its own.
    apple = _draw(180, maskable=False)
    path = OUT / "apple-touch-icon-180.png"
    apple.save(path, "PNG", optimize=True)
    outputs.append(path)

    for path in outputs:
        print(f"  {path.relative_to(OUT.parent.parent.parent)}  {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
