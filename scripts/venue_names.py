"""One canonical ground name for every collector, validator and report."""
import re

# Sponsor, short and city-qualified names -> the name used by Cricsheet.
ALIASES = {
    "engie stadium": "sydney showground stadium",
    "optus stadium": "perth stadium",
    "scg": "sydney cricket ground",
    "mcg": "melbourne cricket ground",
    "the mcg": "melbourne cricket ground",
    "melbourne cricket ground": "melbourne cricket ground",
    "sydney cricket ground sydney": "sydney cricket ground",
    "sydney cricket ground sydney australia": "sydney cricket ground",
    "eden park outer oval": "kennards hire community oval",
    "subrata roy sahara stadium": "maharashtra cricket association stadium",
    "maharashtra cricket association stadium gahunje": "maharashtra cricket association stadium",
    "mca international stadium": "maharashtra cricket association stadium",
    # The Gabba is also listed in scorecard archives as Brisbane Cricket Ground.
    # These are the same exact venue; normalize both names before venue filtering.
    "the gabba": "brisbane cricket ground",
    "gabba": "brisbane cricket ground",
    "brisbane cricket ground": "brisbane cricket ground",
    # Ninja Stadium is the current sponsor name for Bellerive Oval, Hobart.
    "ninja stadium": "bellerive oval",
    "blundstone arena": "bellerive oval",
    "bellerive oval hobart": "bellerive oval",
    # JB Marks Oval is also published as NWC Oval, Senwes Park or JB Marks Cricket Oval.
    "nwc oval": "jb marks oval",
    "senwes park": "jb marks oval",
    "jb marks cricket oval": "jb marks oval",
    "jb marks oval": "jb marks oval",
}


def canonical_ground(value):
    """Drop the city suffix and parenthetical alias, then resolve known names."""
    base = re.sub(r"\s*\([^)]*\)", "", str(value or "").split(",", 1)[0])
    key = " ".join(re.sub(r"[^a-z0-9]+", " ", base.casefold()).split())
    return ALIASES.get(key, key)
