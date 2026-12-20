#!/usr/bin/env python3
"""Fail closed unless the report PNG matches the shared report specification."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_FORMAT, REPORT_WIDTH, REPORT_HEIGHT

p = Path("output/cricket_match_analysis.png")
if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    expected = (REPORT_WIDTH, REPORT_HEIGHT)
    if im.format != REPORT_FORMAT or im.size != expected:
        raise SystemExit(
            f"Telegram blocked: expected {REPORT_FORMAT} {REPORT_WIDTH}x{REPORT_HEIGHT}, "
            f"got {im.format} {im.size}."
        )
    im.verify()
print(f"Report image passed integrity and {REPORT_WIDTH}x{REPORT_HEIGHT} reference-dimension checks.")
