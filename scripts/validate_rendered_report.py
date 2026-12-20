#!/usr/bin/env python3
"""Fail closed unless the report PNG matches the shared renderer contract."""
from pathlib import Path
from PIL import Image
from report_spec import REPORT_OUTPUT_WIDTH, REPORT_OUTPUT_HEIGHT, REPORT_FORMAT

p=Path("output/cricket_match_analysis.png")
expected_size=(REPORT_OUTPUT_WIDTH,REPORT_OUTPUT_HEIGHT)
if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    if im.format != REPORT_FORMAT or im.size != expected_size:
        raise SystemExit(
            f"Telegram blocked: expected {REPORT_FORMAT} {expected_size[0]}x{expected_size[1]} PNG, "
            f"got {im.format} {im.size}."
        )
    im.verify()
print(f"Report image passed integrity and {expected_size[0]}x{expected_size[1]} reference-dimension checks.")
