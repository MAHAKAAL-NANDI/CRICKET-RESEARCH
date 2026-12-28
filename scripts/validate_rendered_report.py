#!/usr/bin/env python3
"""Fail closed unless report PNG integrity and content-trimmed canvas bounds are valid."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_WIDTH, REPORT_HEIGHT

p = Path("output/cricket_match_analysis.png")
RENDER_SCALE = 2
EXPECTED_WIDTH = REPORT_WIDTH * RENDER_SCALE
MIN_CONTENT_HEIGHT = 1400
MAX_CONTENT_HEIGHT = REPORT_HEIGHT * RENDER_SCALE

if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
try:
    with Image.open(p) as im:
        if (
            im.format != "PNG"
            or im.width != EXPECTED_WIDTH
            or im.height < MIN_CONTENT_HEIGHT
            or im.height > MAX_CONTENT_HEIGHT
        ):
            raise SystemExit(
                f"Telegram blocked: expected a content-trimmed PNG with width "
                f"{EXPECTED_WIDTH}px and height {MIN_CONTENT_HEIGHT}-{MAX_CONTENT_HEIGHT}px "
                f"(source canvas {REPORT_WIDTH}x{REPORT_HEIGHT} at {RENDER_SCALE}x), "
                f"got {im.format} {im.size}."
            )
        im.verify()
except (OSError, ValueError) as exc:
    raise SystemExit(f"Telegram blocked: report PNG integrity check failed: {exc}")
print(
    f"Report image passed PNG integrity and content-trim bounds "
    f"(width={EXPECTED_WIDTH}px; height={MIN_CONTENT_HEIGHT}-{MAX_CONTENT_HEIGHT}px)."
)
