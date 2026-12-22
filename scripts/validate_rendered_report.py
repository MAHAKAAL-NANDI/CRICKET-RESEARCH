#!/usr/bin/env python3
"""Fail closed unless report PNG matches the canonical report canvas at renderer scale."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_WIDTH, REPORT_HEIGHT

p = Path("output/cricket_match_analysis.png")
RENDER_SCALE = 2
EXPECTED_SIZE = (REPORT_WIDTH * RENDER_SCALE, REPORT_HEIGHT * RENDER_SCALE)

if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
try:
    with Image.open(p) as im:
        if im.format != "PNG" or im.width != EXPECTED_SIZE[0] or im.height < 1400 or im.height > EXPECTED_SIZE[1]:
            raise SystemExit(
                f"Telegram blocked: expected canonical {EXPECTED_SIZE[0]}x{EXPECTED_SIZE[1]} PNG "
                f"(report canvas {REPORT_WIDTH}x{REPORT_HEIGHT} at {RENDER_SCALE}x), got {im.format} {im.size}."
            )
        im.verify()
except (OSError, ValueError) as exc:
    raise SystemExit(f"Telegram blocked: report PNG integrity check failed: {exc}")
print(f"Report image passed integrity and canonical {EXPECTED_SIZE[0]}x{EXPECTED_SIZE[1]} reference-dimension checks.")
