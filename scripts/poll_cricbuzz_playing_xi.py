#!/usr/bin/env python3
"""Validate saved official XI provenance; performs no API calls."""
import json, os
from pathlib import Path
from xi_validation import validate_official_xi

DATA=Path(__file__).resolve().parents[1]/"data"/"research.json"

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    confirmed, reason = validate_official_xi(data)
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:
        out.write("confirmed="+("true" if confirmed else "false")+"\n")
    if confirmed:
        print("Verified saved official XI: 11 distinct players per team; timestamp and source host validated.")
    else:
        print("No verifiable first-party official XI is stored for this fixture; report delivery remains blocked.")
        print(reason)

if __name__=="__main__":
    main()
