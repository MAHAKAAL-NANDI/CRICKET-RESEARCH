#!/usr/bin/env python3
"""Deprecated compatibility entrypoint.

The former verifier fetched external board pages. That behavior is prohibited
by the repository's Google Search-only source policy. All active watcher runs
use verify_google_search_xi.py, which reads Google Search result snippets only.
"""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

def main():
    print("External official-board page fetching is disabled. Use scripts/verify_google_search_xi.py; no result URL is opened.")
    return 2

if __name__=="__main__":
    raise SystemExit(main())
