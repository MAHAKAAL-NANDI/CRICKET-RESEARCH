"""Candidate ESPNcricinfo profile IDs shared by diagnostic-only collectors.

These IDs are lookup candidates, not independently corroborated player identities.
Visible-name matching is only sufficient to attach diagnostic observations; no
ESPN-derived record may be promoted to verified history without separate
identity corroboration and independently fetched full-scorecard evidence.
"""
import re
import unicodedata


def name_key(value):
    """Return NFC-normalized Unicode letter/number tokens, preserving accents."""
    normalized = unicodedata.normalize("NFC", str(value or "").casefold())
    tokens = []
    current = []
    for character in normalized:
        category = unicodedata.category(character)
        if character != "_" and category[0] in {"L", "M", "N"}:
            current.append(character)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return " ".join(tokens)


def norm(value):
    # Registry keys are stored compactly; identity_name_matches uses tokens
    # so a missing token boundary cannot make two different names equivalent.
    return name_key(value).replace(" ", "")


def identity_name_matches(identity_value, requested_name):
    """Match exact leading name tokens plus known ESPN heading suffixes."""
    wanted = name_key(requested_name).split()
    value = str(identity_value or "").strip()
    if not wanted or not value:
        return False
    leading = re.split(r"\s*[|–—:]\s*|\s+-\s+", value, maxsplit=1)[0]
    actual = name_key(leading).split()
    return actual in (wanted, wanted + ["profile"], wanted + ["home"], wanted + ["statsguru"])

PROFILE_IDS = {
    # Current BBL|16 published-squad profile ID candidates; not identity proof.
    "hugoburdon": ("1292752", "hugo-burdon"),
    "matthewgilkes": ("1081730", "matthew-gilkes"),
    "albertesterhuysen": ("1499151", "albert-esterhuysen"),
    "willmalajczuk": ("1503855", "will-malajczuk"),
    # Candidate ESPNcricinfo profile ID; visible identity is checked when fetched.
    "calvinharrison": ("859899", "calvin-harrison"),
    "joelcurtis": ("1334874", "joel-curtis"),
    "reileymark": ("1446917", "reiley-mark"),
    "aidanoconnor": ("1415033", "aidan-o-connor"),
    "harrydixon": ("1357423", "harry-dixon"),
    "samelliott": ("1219974", "sam-elliott"),
    "matthennig": ("1446921", "matt-hennig"),
    "callumstow": ("1446918", "callum-stow"),
    "rileykingsell": ("1451790", "riley-kingsell"),
    "brycejackson": ("1337529", "bryce-jackson"),
    "fergusoneill": ("1304286", "fergus-o-neill"),
    "coreyrocchiccioli": ("1205981", "corey-rocchiccioli"),
    "jakescott": ("1512023", "jake-scott"),
    "lachlanhearne": ("1170468", "lachlan-hearne"),
    "callumvidler": ("1357426", "callum-vidler"),
    "olipatterson": ("1451793", "oli-patterson"),
    "thomasbalkin": ("1356604", "thomas-balkin"),
    # Candidate ESPNcricinfo profile IDs for current Strikers/Stars squads.
    "tomstraker": ("1356606", "tom-straker"),
    "matthewspoors": ("1062334", "matthew-spoors"),
    "mitchperry": ("1088619", "mitchell-perry"),
    # Candidate profile IDs for BBL|16 Melbourne Stars published-squad players.
    "austinanlezark": ("1357425", "austin-anlezark"),
    "liamblackford": ("1295849", "liam-blackford"),
}

# Statsguru lookup uses these registry IDs as candidates; this registry alone does not independently confirm a Statsguru identity.
PLAYER_IDS = {name: profile[0] for name, profile in PROFILE_IDS.items()}
