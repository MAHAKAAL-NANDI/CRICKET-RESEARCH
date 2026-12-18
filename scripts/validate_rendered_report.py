#!/usr/bin/env python3
"""Fail closed unless the report PNG matches the approved reference dimensions."""
from pathlib import Path
from PIL import Image
p=Path("output/cricket_match_analysis.png")
if not p.is_file() or p.stat().st_size < 12000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    if im.format != "PNG" or im.size != (1254,1254):
        raise SystemExit(f"Telegram blocked: expected reference 1254x1254 PNG, got {im.format} {im.size}.")
    im.verify()
print("Report image passed integrity and 1254x1254 reference-dimension checks.")
