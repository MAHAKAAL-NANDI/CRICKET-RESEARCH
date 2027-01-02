"""Exact, provider-specific player-name aliases shared by XI and live-scorecard matching.

Aliases are deliberately explicit; this is not fuzzy name matching.
"""

import re

ALIASES = {
    "thomas stewart rogers": "tom rogers",
    "tom rogers": "tom rogers",
    "shahbaz ahamad": "shahbaz ahmed",
    "tharindu ratnayake": "tharindu rathnayake",
    "lachy shaw": "lachlan shaw",
    "lachlan shaw": "lachlan shaw",
    "oli patterson": "oliver patterson",
    # Exact display-name variants on Cricbuzz profiles for the current official women’s squads.
    "chloé tryon": "chloe tryon",
    "chloe tryon": "chloe tryon",
    "shree charani": "sree charani",
    "nandani sharma": "nandni sharma",
    "gunalan kamalini": "g kamalini",
    "oliver patterson": "oliver patterson",
    # Published squad short name; provider profiles use the full first name.
    "mitch perry": "mitchell perry",
    # The Thunder squad article uses "Matt"; CA/Cricbuzz player records use "Matthew".
    "matt gilkes": "matthew gilkes",
}


def normalize_player_name(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def canonical_player_name(value):
    raw = " ".join(str(value or "").casefold().split())
    canonical = ALIASES.get(raw, raw)
    return normalize_player_name(canonical)
