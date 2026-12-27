"""One canonical ground name for every collector, validator and report."""
import re

# Sponsor, short and city-qualified names -> the name used by Cricsheet.
ALIASES = {
    "engie stadium": "sydney showground stadium",
    "optus stadium": "perth stadium",
    "scg": "sydney cricket ground",
    "sydney cricket ground sydney": "sydney cricket ground",
    "sydney cricket ground sydney australia": "sydney cricket ground",
    "eden park outer oval": "kennards hire community oval",
    "subrata roy sahara stadium": "maharashtra cricket association stadium",
    "maharashtra cricket association stadium gahunje": "maharashtra cricket association stadium",
    "mca international stadium": "maharashtra cricket association stadium",
}


def canonical_ground(value):
    """Drop the city suffix and parenthetical alias, then resolve known names."""
    base = re.sub(r"\s*\([^)]*\)", "", str(value or "").split(",", 1)[0])
    key = " ".join(re.sub(r"[^a-z0-9]+", " ", base.casefold()).split())
    return ALIASES.get(key, key)
