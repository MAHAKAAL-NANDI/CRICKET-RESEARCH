#!/usr/bin/env python3
"""Fail closed unless the report PNG matches the approved reference dimensions."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_WIDTH, REPORT_HEIGHT, REPORT_FORMAT
p=Path("output/cricket_match_analysis.png")
if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    expected_size = (REPORT_WIDTH * 2, REPORT_HEIGHT * 2)
    if im.format != REPORT_FORMAT or im.size != expected_size:
        raise SystemExit(f"Telegram blocked: expected high-resolution 2x reference {expected_size[0]}x{expected_size[1]} {REPORT_FORMAT}, got {im.format} {im.size}.")
    im.verify()
print(f"Report image passed integrity and 2x {REPORT_WIDTH}x{REPORT_HEIGHT} reference checks.")
