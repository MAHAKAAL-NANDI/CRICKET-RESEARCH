#!/usr/bin/env python3
"""Load the exact fixture's published squads; never hard-code a previous match."""
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from html import unescape
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())



class CricbuzzSquadParser(HTMLParser):
    """Extract the two roster columns from Cricbuzz's rendered match-squad page."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.column_depth = None
        self.depth = 0
        self.columns = []
        self.anchor_depth = None
        self.anchor_href = ""
        self.anchor_text = []
        self.current_column = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            self.depth += 1
            if self.column_depth is None and "w-1/2" in (attrs.get("class") or "").split():
                self.column_depth = self.depth
                self.current_column = []
                self.columns.append(self.current_column)
        if tag == "a" and self.column_depth is not None and self.anchor_depth is None:
            href = attrs.get("href") or ""
            if re.search(r"/profiles/\d+/", href):
                self.anchor_depth = self.depth + (1 if tag == "div" else 0)
                self.anchor_href = href
                self.anchor_text = []

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor_depth is not None:
            raw = " ".join(part.strip() for part in self.anchor_text if part.strip())
            raw = re.sub(r"\s+", " ", unescape(raw)).strip()
            raw = re.sub(r"\s*\((?:C|WK)\)\s*", " ", raw).strip()
            # Profile cards expose player name followed by a role label.
            name = raw
            for role in ("Batting Allrounder", "Bowling Allrounder", "WK-Batter",
                         "Wicketkeeper Batter", "Wicketkeeper", "Batter", "Batting",
                         "Bowler", "Bowling", "Allrounder"):
                name = re.sub(r"\s+" + re.escape(role) + r"$", "", name, flags=re.I).strip()
            if name:
                self.current_column.append(name)
            self.anchor_depth = None
            self.anchor_href = ""
            self.anchor_text = []
        if tag == "div":
            if self.column_depth == self.depth:
                self.column_depth = None
                self.current_column = None
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.anchor_depth is not None:
            self.anchor_text.append(data)


def fetch_live_published_squads(url, target, expected):
    """Fetch and validate live Cricbuzz squad evidence for the exact fixture."""
    if not url.startswith("https://www.cricbuzz.com/cricket-match-squads/"):
        raise SystemExit("Squad refresh: only the configured exact-match Cricbuzz squads URL is supported.")
    match_id = str(target.get("cricbuzz_match_id") or "").strip()
    if not match_id or not re.search(r"/cricket-match-squads/" + re.escape(match_id) + r"(?:/|$)", url):
        raise SystemExit("Squad refresh: source URL does not carry the configured Cricbuzz fixture ID.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; CricketResearchBot/1.0)",
                 "Accept": "text/html,application/xhtml+xml"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if getattr(response, "status", 200) != 200:
                raise SystemExit(f"Squad refresh: Cricbuzz returned HTTP {response.status}.")
            html = response.read().decode("utf-8", errors="replace")
    except Exception as exc:
        raise SystemExit(f"Squad refresh: live Cricbuzz fetch failed: {exc}") from exc
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    title = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", title_match.group(1)))).strip() if title_match else ""
    identity = norm(expected[0] + " vs " + expected[1])
    page_identity = norm(title)
    if identity not in page_identity or "squads" not in page_identity:
        raise SystemExit("Squad refresh: live page title does not match both fixture teams and squads page.")
    # Require a meaningful competition/round overlap; the match ID alone is not enough.
    competition_tokens = [token for token in re.findall(r"[a-z0-9]+", str(target.get("competition") or "").casefold()) if len(token) > 2]
    if competition_tokens and sum(token in page_identity for token in competition_tokens) < min(2, len(competition_tokens)):
        raise SystemExit("Squad refresh: live page competition does not match the configured fixture.")
    venue_tokens = [token for token in re.findall(r"[a-z0-9]+", str(target.get("venue") or "").casefold()) if len(token) > 3]
    page_text = norm(html)
    if venue_tokens and sum(token in page_text for token in venue_tokens) < min(2, len(venue_tokens)):
        raise SystemExit("Squad refresh: live page venue does not match the configured fixture.")
    parser = CricbuzzSquadParser()
    parser.feed(html)
    columns = [column for column in parser.columns if column]
    if len(columns) != 2:
        raise SystemExit(f"Squad refresh: expected two team roster columns, found {len(columns)}.")
    live = {expected[0]: columns[0], expected[1]: columns[1]}
    for team, names in live.items():
        cleaned = [re.sub(r"\s+", " ", name).strip() for name in names]
        if len(cleaned) < 11 or len({norm(name) for name in cleaned}) != len(cleaned):
            raise SystemExit(f"Squad refresh: {team} live roster is incomplete or contains duplicate names.")
        live[team] = cleaned
    return live, {
        "provider": "Cricbuzz",
        "source_url": url,
        "page_title": title,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "team_counts": {team: len(names) for team, names in live.items()},
    }


def main(apply_verified_xi=False, preserve_published_squads=False):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    expected = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    date = str(target.get("date") or "").strip()
    key = "|".join(expected + [date])
    source = str(fixture.get("squad_source") or "").strip()
    squad_sources = fixture.get("squad_sources") or {}
    squads = fixture.get("squads") or {}
    if not all(expected) or expected[0] == expected[1] or not date:
        raise SystemExit("Fixture squad loader: data/fixture.json has no valid target fixture.")
    if not source.startswith("https://"):
        raise SystemExit("Fixture squad loader: squad_source must be an HTTPS source.")
    team_sources = {team: str(squad_sources.get(team) or source).strip() for team in expected}
    if any(not value.startswith("https://") for value in team_sources.values()):
        raise SystemExit("Fixture squad loader: each team squad source must be HTTPS.")
    if any(value != source for value in team_sources.values()):
        raise SystemExit("Fixture squad loader: per-team source URLs must agree with the single configured match-squads page.")
    # Never treat fixture.json's cached names as a live squad refresh. Fetch the
    # exact provider page now and use only its parsed roster as the player source.
    live_squads, live_evidence = fetch_live_published_squads(source, target, expected)
    squads = live_squads

    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    active_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    if active_key != key:
        raise SystemExit("Fixture squad loader: loaded research target does not match data/fixture.json.")

    role_config = fixture.get("player_roles") or {}
    role_maps = {}
    for team in expected:
        role_maps[team] = {}
        for role, players_in_role in (role_config.get(team) or {}).items():
            for player_name in players_in_role:
                role_maps[team][norm(player_name)] = {"role": role, "verified": role != "Unverified"}

    xi = data.get("official_playing_xi") or {}
    try:
        try:
            from xi_validation import validate_official_xi
        except ModuleNotFoundError:
            from scripts.xi_validation import validate_official_xi
        xi_confirmed = validate_official_xi(data)[0]
    except Exception:
        xi_confirmed = False
    xi_teams = xi.get("teams") or {}
    if apply_verified_xi and not xi_confirmed:
        raise SystemExit("Fixture squad loader: --apply-verified-xi requires verified exact-fixture official XIs.")
    if apply_verified_xi and preserve_published_squads:
        raise SystemExit("Fixture squad loader: choose either --apply-verified-xi or --preserve-published-squads.")
    if xi.get("status") == "confirmed" and not xi_confirmed:
        data["official_playing_xi_candidate"] = {
            **xi, "status": "candidate_unverified",
            "note": "Saved XI failed first-party source, timestamp, fixture, or 11-player validation."
        }
        data["official_playing_xi"] = {
            "status": "unconfirmed", "target_match_key": key,
            "source": None, "announced_at": None, "teams": {},
            "note": "Waiting for valid first-party XI evidence."
        }
        xi_teams = {}

    previous_squad_state = data.get("squad_source") or {}
    same_fixture_history = previous_squad_state.get("fixture_key") == key
    prior_teams = (
        {str(team.get("name") or ""): team for team in data.get("teams", [])}
        if same_fixture_history else {}
    )
    checked = datetime.now(timezone.utc).isoformat()
    output = []
    for team in expected:
        # Setup 2 always collects every published-squad member first. The
        # final-XI list is applied only in the explicit post-collection pass.
        filter_to_xi = apply_verified_xi or (xi_confirmed and not preserve_published_squads)
        selected = (
            [str(name).strip() for name in (xi_teams.get(team) or [])]
            if filter_to_xi else
            [str(name).strip() for name in squads[team] if str(name).strip()]
        )
        if filter_to_xi and (len(selected) != 11 or len({norm(name) for name in selected}) != 11):
            raise SystemExit(f"Fixture squad loader: confirmed XI for {team} is malformed.")
        old_players = {
            norm(player.get("name")): player
            for player in (prior_teams.get(team) or {}).get("players", [])
            if player.get("name")
        }
        players = []
        for name in selected:
            old = dict(old_players.get(norm(name)) or {})
            old["name"] = name
            role_info = role_maps[team].get(norm(name), {"role": "Unverified", "verified": False})
            old["role"] = role_info["role"]
            old["role_verified"] = role_info["verified"]
            old.setdefault("batting", {})
            old.setdefault("bowling", {})
            old.setdefault("recent_matches", [])
            old.setdefault("history_required_records", 10)
            if filter_to_xi and old.get("history_status") == "pending_official_xi":
                # Preserve prefetch rows for the confirmed XI; squad extras are
                # removed because selected now contains only the official 11.
                # Strict history marking and source collectors revalidate coverage.
                for field in ("history_status", "history_checked_at", "history_sources_checked",
                              "history_verified_records", "history_deferred_record_count"):
                    old.pop(field, None)
            # Keep all history fields intact while the full published squads
            # are being researched. Filtering must never happen before this pass.
            players.append(old)
        output.append({"name": team, "players": players, "squad_source": team_sources[team], "squad_snapshot_loaded_at": checked, "squad_refresh_verified": True, "live_evidence": live_evidence})

    data["teams"] = output
    data["squad_source"] = {
        "source": source, "sources": team_sources,
        "status": "official_playing_xi" if filter_to_xi else "published_match_squads",
        "fixture_key": key,
        "snapshot_loaded_at": checked, "refresh_verified": True, "live_evidence": live_evidence,
        "note": ("Verified official XI applied after full-squad history collection; non-playing squad members removed."
                 if apply_verified_xi else "Verified official XI retained; squad extras removed."
                 if filter_to_xi else
                 "Full published squads retained for independent player-history collection; official XI filtering is deferred." if preserve_published_squads else
                 "Published squads for this fixture; not the official playing XI.")
    }
    data["published_squads"] = {
        "source": source, "sources": team_sources, "status": "published_match_squads",
        "fixture_key": key, "snapshot_loaded_at": checked, "refresh_verified": True, "live_evidence": live_evidence,
        "teams": {team: [str(n).strip() for n in squads[team] if str(n).strip()] for team in expected}
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = [len(team["players"]) for team in output]
    stage = ("verified official XI after full-squad collection" if apply_verified_xi else
             "verified official XI" if filter_to_xi else "full published squads")
    print(f"Fetched live published squads: {expected[0]} {counts[0]}, {expected[1]} {counts[1]}; source={source}")
    print("Verified source page identity, fixture ID, competition and both roster columns.")


if __name__ == "__main__":
    args = set(sys.argv[1:])
    allowed = {"--apply-verified-xi", "--preserve-published-squads"}
    if args - allowed or len(args) != len(set(args)) or len(args) > 1:
        raise SystemExit("Usage: fetch_match_squads.py [--apply-verified-xi|--preserve-published-squads]")
    main(
        apply_verified_xi="--apply-verified-xi" in args,
        preserve_published_squads="--preserve-published-squads" in args,
    )
