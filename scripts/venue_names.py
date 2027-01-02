"""One canonical ground name for every collector, validator and report."""
import re

# Sponsor, short and city-qualified names -> the name used by Cricsheet.
ALIASES = {
    "engie stadium": "sydney showground stadium",
    "optus stadium": "perth stadium",
    "scg": "sydney cricket ground",
    # Current Manuka Oval sponsor aliases all identify the same Canberra ground.
    "corroboree group oval manuka": "manuka oval",
    "corroboree group manuka oval": "manuka oval",
    "manuka oval canberra": "manuka oval",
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
    # Cello is the naming-rights sponsor for Basin Reserve, Wellington.
    "cello basin reserve": "basin reserve",
    "basin reserve wellington": "basin reserve",
    "cello basin reserve wellington": "basin reserve",
    "basin reserve": "basin reserve",
}


def target_match_gender(target):
    """Resolve fixture gender from explicit metadata before any name fallback."""
    target = target if isinstance(target, dict) else {}
    explicit = str(target.get("gender") or target.get("match_gender") or "").casefold()
    if re.search(r"\b(women|womens|woman|female|f)\b", explicit):
        return "female"
    if re.search(r"\b(men|mens|man|male|m)\b", explicit):
        return "male"
    labels = " ".join(str(target.get(key) or "") for key in ("team_1", "team_2", "competition", "series", "format")).casefold()
    if re.search(r"\b(women|womens|woman|female|wbb|wt20)\b", labels):
        return "female"
    if re.search(r"\b(men|mens|man|male|mbb)\b", labels):
        return "male"
    return "male"


def canonical_ground(value):
    """Drop the city suffix and parenthetical alias, then resolve known names."""
    base = re.sub(r"\s*\([^)]*\)", "", str(value or "").split(",", 1)[0])
    key = " ".join(re.sub(r"[^a-z0-9]+", " ", base.casefold()).split())
    return ALIASES.get(key, key)
