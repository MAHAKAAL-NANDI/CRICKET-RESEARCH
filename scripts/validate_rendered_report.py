#!/usr/bin/env python3
"""Fail closed unless the report PNG matches the approved reference dimensions."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_WIDTH, REPORT_HEIGHT, REPORT_FORMAT
p=Path("output/cricket_match_analysis.png")
if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    if im.format != REPORT_FORMAT or im.size != (REPORT_WIDTH, REPORT_HEIGHT):
        raise SystemExit(f"Telegram blocked: expected approved {REPORT_WIDTH}x{REPORT_HEIGHT} {REPORT_FORMAT}, got {im.format} {im.size}.")
    im.verify()
print(f"Report image passed integrity and {REPORT_WIDTH}x{REPORT_HEIGHT} approved-reference checks.")
