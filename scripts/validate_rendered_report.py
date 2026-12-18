#!/usr/bin/env python3
"""Fail closed if the renderer did not produce the approved-size report image."""
from pathlib import Path
from PIL import Image
p=Path("output/cricket_match_analysis.png")
if not p.is_file() or p.stat().st_size < 20000:
    raise SystemExit("Telegram blocked: report image is missing or implausibly small.")
with Image.open(p) as im:
    if im.format != "PNG" or im.size != (1152,864):
        raise SystemExit(f"Telegram blocked: expected approved 1152x864 PNG, got {im.format} {im.size}.")
    im.verify()
print("Rendered report image passed file-integrity and approved-dimension checks.")
