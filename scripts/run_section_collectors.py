#!/usr/bin/env python3
"""Single permitted research route: Google Search only.

No cricket provider collectors, APIs, website fetchers, scorecard scrapers or
secondary search engines are executed from this runner.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
GOOGLE_COLLECTOR=ROOT/"scripts"/"google_search_only.py"

def run_collectors():
    if not GOOGLE_COLLECTOR.is_file():
        print("ERROR: Google-only collector is missing; refusing all alternative sources.",file=sys.stderr)
        return 2
    env=os.environ.copy()
    # Remove credentials for disallowed data providers from the child process.
    for key in list(env):
        if key in {"GOOGLE_CSE_API_KEY","GOOGLE_CSE_CX"}:
            continue
        if any(token in key.casefold() for token in ("api_key","api_token")):
            env.pop(key,None)
    print("RESEARCH POLICY: Google Search only. External result pages and all other providers are prohibited.",flush=True)
    result=subprocess.run([sys.executable,str(GOOGLE_COLLECTOR)],cwd=ROOT,env=env,check=False)
    if result.returncode:
        print("Google Search-only collector failed; no fallback provider will be used.",file=sys.stderr)
        return result.returncode
    print("Google Search-only intake finished. Strict validators decide whether the report is complete.")
    return 0

if __name__=="__main__":
    raise SystemExit(run_collectors())
