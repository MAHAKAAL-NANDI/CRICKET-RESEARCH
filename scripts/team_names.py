"""Canonical identity mapping for cricket teams across scorecard providers.

Cricsheet uses short domestic team names while fixtures often use franchise
branding. Only explicit, well-known aliases are collapsed; unknown names are
left unchanged so unrelated teams are never conflated.
"""
import re

_TEAM_ALIASES = {
    "otago volts": "otago",
    "canterbury kings": "canterbury",
    "auckland aces": "auckland",
    "central stags": "central districts",
    "northern brave": "northern districts",
    "wellington firebirds": "wellington",
}

def normalize_team_name(value):
    value = str(value or "").casefold().strip()
    value = re.sub(r"\\s+(women|womens|female|men|mens|male)$", "", value)
    value = " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())
    return _TEAM_ALIASES.get(value, value)
