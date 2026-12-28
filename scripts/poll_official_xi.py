#!/usr/bin/env python3
"""Run exactly one Google Search-only official-XI check per five-minute cycle."""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from scripts.xi_validation import validate_official_xi
except ImportError:
    from xi_validation import validate_official_xi

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
IST=ZoneInfo("Asia/Kolkata")
UTC=ZoneInfo("UTC")

def parse_kickoff_ist(match):
    date_text=str(match.get("date") or "").strip()
    time_text=str(match.get("time") or "").strip().upper()
    if time_text.endswith(" IST"):
        time_text=time_text[:-4].strip()
        source_tz=IST
    elif time_text.endswith(" UTC"):
        time_text=time_text[:-4].strip()
        source_tz=UTC
    else:
        source_tz=IST
    for fmt in ("%Y-%m-%d %I:%M %p","%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(date_text+" "+time_text,fmt).replace(tzinfo=source_tz).astimezone(IST)
        except ValueError:
            pass
    raise ValueError("Unsupported fixture date/time: "+date_text+" "+time_text)

def xi_watch_window_open(kickoff,now):
    return kickoff-timedelta(hours=1)<=now.astimezone(IST)

def write_confirmation(value):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as output:
            output.write("confirmed="+("true" if value else "false")+"\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds",type=int,default=0)
    args=parser.parse_args()
    if args.timeout_seconds not in (0,):
        raise SystemExit("Google-only watcher performs one check per five-minute cycle; non-zero in-run retry windows are prohibited.")
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    try:
        kickoff=parse_kickoff_ist(target)
    except ValueError as exc:
        print("Cannot establish exact fixture kickoff; refusing XI verification: "+str(exc))
        write_confirmation(False)
        return 0
    now=datetime.now(IST)
    if not xi_watch_window_open(kickoff,now):
        print("Outside official-XI watch window; activation is "+(kickoff-timedelta(hours=1)).isoformat())
        write_confirmation(False)
        return 0
    result=subprocess.run([sys.executable,str(ROOT/"scripts"/"verify_google_search_xi.py")],cwd=ROOT,check=False)
    if result.returncode:
        print("Google Search XI verifier failed; no other source or fallback will be used.")
    current=json.loads(DATA.read_text(encoding="utf-8"))
    valid,reason=validate_official_xi(current)
    write_confirmation(valid)
    if valid:
        print("Both official XIs verified for the exact fixture from Google Search evidence.")
    else:
        print("Official XI remains pending; next five-minute watcher cycle will search Google again. "+reason)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
