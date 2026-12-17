#!/usr/bin/env python3
"""Detect only explicitly labelled Cricbuzz Playing XI groups; never promote squad/bench lists."""
import json, os, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://www.cricbuzz.com/api/mcenter/v1"

def get_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
        "Accept": "application/json,text/plain,*/*",
    })
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode("utf-8"))

def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()

def walk(obj, path=()):
    if isinstance(obj, dict):
        yield obj, path
        for key, value in obj.items():
            yield from walk(value, path + (str(key),))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from walk(value, path + (str(i),))

def extract_playing_xi(payload, expected_teams):
    found = {}
    for node, path in walk(payload):
        category = norm(node.get("category") or node.get("teamCategory") or node.get("title") or node.get("name"))
        if category not in {"playing xi", "playing 11", "playing eleven"}:
            continue
        players = node.get("player") or node.get("players") or node.get("playerList") or []
        if isinstance(players, dict):
            players = list(players.values())
        if not isinstance(players, list):
            continue
        team_name = (node.get("teamname") or node.get("teamName") or node.get("team_name") or "")
        if not team_name:
            # Cricbuzz player rows often repeat their owning team name.
            team_name = next((str(p.get("teamname") or p.get("teamName") or p.get("team_name"))
                              for p in players if isinstance(p, dict)
                              and (p.get("teamname") or p.get("teamName") or p.get("team_name"))), "")
        if not team_name:
            # Some payload variants name the team container one level above the category.
            team_name = next((p for p in reversed(path[:-1])
                              if not str(p).isdigit() and norm(p) not in {"team1", "team2", "players"}), "")
        names = []
        roles = {}
        for player in players:
            if not isinstance(player, dict):
                continue
            name = (player.get("name") or player.get("playerName") or player.get("fullName") or "").strip()
            if name:
                names.append(name)
                roles[name] = player.get("role") or player.get("playingRole") or ""
        if team_name and len(names) == 11:
            found[str(team_name)] = {"names": names, "roles": roles}
    # Resolve each expected team by normalized exact name/alias containment.
    resolved = {}
    for expected in expected_teams:
        key = norm(expected)
        matches = [(name, item) for name, item in found.items()
                   if norm(name) == key or key in norm(name) or norm(name) in key]
        if len(matches) != 1:
            return None
        resolved[expected] = matches[0][1]
    if len(resolved) != 2 or any(len(set(norm(n) for n in v["names"])) != 11 for v in resolved.values()):
        return None
    return resolved

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match", {})
    match_id = os.getenv("CRICBUZZ_MATCH_ID", match.get("cricbuzz_match_id", "")).strip()
    if not re.fullmatch(r"\d{4,}", match_id):
        raise SystemExit("Invalid/missing Cricbuzz match ID.")
    expected = [t.get("name", "") for t in data.get("teams", [])[:2]]
    if len(expected) != 2 or not all(expected):
        raise SystemExit("Exactly two configured team names are required.")
    payload = get_json(f"{BASE}/{match_id}/teams")
    xi = extract_playing_xi(payload, expected)
    if not xi:
        print("No verified Playing XI groups (exactly 11 each) found yet; no changes made.")
        return 0
    # Idempotent: don't overwrite researched records or silently swap players.
    old = data.get("official_playing_xi") or {}
    xi_teams = {name: item["names"] for name, item in xi.items()}
    if old.get("status") == "confirmed" and old.get("teams") == xi_teams:
        print("Official XI already recorded; unchanged.")
        return 0
    for team in data["teams"][:2]:
        incoming = xi[team["name"]]
        by_name = {norm(p.get("name")): p for p in team.get("players", []) if p.get("name")}
        new_players = []
        for name in incoming["names"]:
            prior = by_name.get(norm(name), {})
            new_players.append({
                "name": name,
                "role": incoming["roles"].get(name) or prior.get("role", ""),
                "recent_matches": prior.get("recent_matches", []),
            })
        team["players"] = new_players
    data["official_playing_xi"] = {
        "status": "confirmed",
        "source": f"Cricbuzz match-centre Playing XI groups: {BASE}/{match_id}/teams",
        "announced_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "teams": xi_teams,
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out = os.getenv("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("xi_detected=true\n")
    print("Confirmed both official XIs (11 each). Player-history research is still required before report delivery.")
if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"XI polling failed safely: {exc}", file=sys.stderr)
        raise
