#!/usr/bin/env python3
"""Validate a squad preview using the same complete research gate as final XI reports.

The only difference is that published full squads may contain 11–30 names and
are not represented as official XIs. Every report section and player history
must still pass before a preview can be rendered or sent.
"""
from validate_research_ready import validate

def main():
    validate(require_official_xi=False)

if __name__ == "__main__":
    main()
