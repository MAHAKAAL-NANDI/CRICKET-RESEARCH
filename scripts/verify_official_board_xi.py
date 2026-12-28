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

def page_confirms_playing_xi(visible_text, team_names):
    """Pure text predicate retained for tests; never fetches or verifies a source."""
    import re
    text=str(visible_text or "")
    has_heading=re.search(r"\\b(?:playing\\s*(?:xi|11)|starting\\s*(?:xi|11)|confirmed\\s*(?:xi|11))\\b",text,re.I) is not None
    normalized=re.sub(r"[^a-z0-9]+"," ",text.casefold())
    return has_heading and all(re.sub(r"[^a-z0-9]+"," ",str(team).casefold()).strip() in normalized for team in team_names)

def main():
    print("External official-board page fetching is disabled. Use scripts/verify_google_search_xi.py; no result URL is opened.")
    return 2

if __name__=="__main__":
    raise SystemExit(main())
