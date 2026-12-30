#!/usr/bin/env python3
"""MONITOR ROOM-only source adapters. Never reads or writes GOOGLE IT research files."""
from __future__ import annotations
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "scripts"))
import monitor_room as mr

OFFICIAL_HOSTS = (
    "icc-cricket.com", "bcci.tv", "scores-bcci.epicon.in", "bccitv-widget.epicon.in",
    "ecb.co.uk", "pcb.com.pk", "cricket.co.za", "nzc.nz", "windiescricket.com",
    "tigercricket.com.bd", "bcb.bd", "srilankacricket.lk", "cricket.af", "cricketireland.ie",
    "afghanistancricket.net", "zimcricket.org", "kncb.nl", "hkcricket.org",
    "cricketnepal.org.np", "cricketmalaysia.com", "cricketnamibia.com",
    "cricketscotland.com", "emiratescricket.com", "usacricket.org", "ugandacricket.com",
    "cricket.com.au", "cricket-australia.pulselive.com", "nzcricket.co.nz", "bcb.com.bd", "bigbash.com.au", "bplt20.com.bd", "sa20.co.za",
    "perthscorchers.com.au", "hobarthurricanes.com.au", "gulfgiants.com",
    "dubaicapitals.com", "ilt20.ae",
)
CRICBUZZ = "https://www.cricbuzz.com/api/mcenter"


def fetch(url, accept="application/json,text/plain,*/*"):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiMonitorRoom/1.0)", "Accept": accept
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return response.read().decode("utf-8", "replace"), response.geturl()


def fetch_json(url):
    body, final_url = fetch(url)
    return json.loads(body), final_url


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def official_source(url):
    from urllib.parse import urlparse
    p = urlparse(str(url or ""))
    host = (p.hostname or "").casefold().rstrip(".")
    return p.scheme == "https" and not p.username and not p.password and any(
        host == h or host.endswith("." + h) for h in OFFICIAL_HOSTS
    )


def official_terminal_status(text, teams):
    """Recognize explicit terminal states or official team win-margin result text."""
    terminal = re.search(
        r"\\bmatch\\s+(?:is\\s+)?(?:completed|complete|ended|tied|abandoned|cancelled|canceled)\\b|\\bno\\s+result\\b|\\bdrawn\\b",
        text, re.I,
    )
    if terminal:
        return terminal
    for team in teams:
        terminal = re.search(r"\\b" + re.escape(team) + r"\\s+won\\s+by\\s+\\d+", text, re.I)
        if terminal:
            return terminal
    return None


def poll_official_sources(state):
    """Read only explicitly configured official URLs attached to this report fixture."""
    match = state["match"]
    urls = match.get("official_sources") or []
    if match.get("icc_match_url"):
        urls = [match["icc_match_url"], *urls]
    events = []
    try:
        from scripts.verify_official_board_xi import extract_rendered_board_xi, VisibleText, visible_name_match
        from scripts.player_name_aliases import canonical_player_name
    except Exception as exc:
        return events, [f"official parser unavailable: {exc}"]
    for url in list(dict.fromkeys(str(x).strip() for x in urls if str(x).strip()))[:8]:
        if not official_source(url):
            continue
        try:
            page, final_url = fetch(url, "text/html,application/xhtml+xml")
            if not official_source(final_url):
                continue
            visible = VisibleText(); visible.feed(page)
            text = " ".join(visible.parts)
            teams = (match["team_1"], match["team_2"])
            date = datetime.strptime(str(match["date"]), "%Y-%m-%d")
            date_forms = (date.strftime("%-d %B %Y"), date.strftime("%d %B %Y").lstrip("0"),
                          date.strftime("%B %-d, %Y"))
            date_pattern = re.compile(
                rf"\b{date.day}(?:st|nd|rd|th)?\s+{date.strftime('%B')}[,]?\s+{date.year}\b", re.I
            )
            date_ok = any(form.casefold() in text.casefold() for form in date_forms) or bool(date_pattern.search(text))
            fixture_page_ok = date_ok and all(visible_name_match(text, team) for team in teams)
            if fixture_page_ok:
                toss = re.search(
                    r"([A-Za-z0-9 .&'()-]+?)\s+won\s+the\s+toss\s+and\s+elected\s+to\s+(bat|field)",
                    text, re.I,
                )
                if toss:
                    winner = norm(toss.group(1))
                    if any(winner == norm(team) for team in teams):
                        events.append({"kind":"toss","match_key":state["match_key"],
                            "source_url":final_url,"source_type":"official",
                            "observed_at":datetime.now(timezone.utc).isoformat(),
                            "outcome":toss.group(0).strip()})
            if fixture_page_ok:
                terminal = official_terminal_status(text, teams)
                if terminal:
                    events.append({"kind":"terminal","match_key":state["match_key"],
                        "source_url":final_url,"source_type":"official",
                        "observed_at":datetime.now(timezone.utc).isoformat(),
                        "provider_status":terminal.group(0).strip()})
            xi = extract_rendered_board_xi(page, teams) if fixture_page_ok else None
            if xi:
                squads = state.get("published_squads") or {}
                resolved = {}
                for team in teams:
                    roster = {canonical_player_name(n): n for n in squads.get(team, [])}
                    names = []
                    for candidate in xi[team]:
                        key = canonical_player_name(candidate)
                        if key not in roster:
                            names = []; break
                        names.append(roster[key])
                    if len(names) != 11 or len({canonical_player_name(n) for n in names}) != 11:
                        resolved = {}; break
                    resolved[team] = names
                if len(resolved) == 2:
                    events.append({"kind":"xi","match_key":state["match_key"],
                        "source_url":final_url,"source_type":"official_live_scorecard",
                        "observed_at":datetime.now(timezone.utc).isoformat(),
                        "verification_method":"Official scorecard exact fixture teams and date; explicit Playing XI section contained exactly 11 roster-matched players per team.",
                        "teams":resolved})
        except Exception as exc:
            events.append({"kind":"source_error","source":url,"error":str(exc)})
    return events, []


def poll_cricbuzz(state):
    """Cricbuzz is a third-party live scorecard fallback, never an XI authority."""
    match = state["match"]
    match_id = str(match.get("cricbuzz_match_id") or "").strip()
    if not re.fullmatch(r"\d{4,}", match_id):
        return None
    from scripts.poll_cricbuzz_dismissals import (
        fetch_json as cb_fetch_json, extract_status, fixture_matches_payload,
        is_terminal_status, is_live_status, scorecard_teams, normalize_team,
    )
    live = cb_fetch_json(f"{CRICBUZZ}/comm/{match_id}")
    status = extract_status(live)
    if not fixture_matches_payload(match, live):
        raise RuntimeError("Cricbuzz live fixture teams do not exactly match this report.")
    source = f"https://www.cricbuzz.com/cricket-match-center/{match_id}"
    observed = datetime.now(timezone.utc).isoformat()
    if is_terminal_status(status):
        return {"kind":"terminal","match_key":state["match_key"],"source_url":source,
                "source_type":"approved_live_scorecard","observed_at":observed,"provider_status":status}
    if not is_live_status(status) or state.get("match_status") != "live":
        return None
    scorecard = cb_fetch_json(f"{CRICBUZZ}/scorecard/{match_id}")
    extracted = scorecard_teams(scorecard)
    xi = state["official_xi"]["teams"]
    by_team = {normalize_team(t["name"]): t.get("players", []) for t in extracted}
    team_rows = {}
    for team in (match["team_1"], match["team_2"]):
        out = {norm(p["name"]) for p in by_team.get(normalize_team(team), []) if p.get("status") == "out"}
        team_rows[team] = [{"name": name, "status":"out" if norm(name) in out else "not_out"}
                           for name in xi[team]]
    return {"kind":"scorecard","match_key":state["match_key"],"source_url":source,
            "source_type":"approved_live_scorecard","observed_at":observed,"teams":team_rows}


def poll_sportmonks(state):
    """Optional licensed live feed; exact fixture and XI/player-ID matching required."""
    token = os.getenv("SPORTMONKS_API_TOKEN", "").strip()
    if not token or state.get("match_status") != "live":
        return None
    from scripts import poll_sportmonks_dismissals as sm
    match = state["match"]
    target = {
        "team_1": match["team_1"], "team_2": match["team_2"],
        "date": match["date"], "venue": match["venue"],
    }
    xi = state.get("official_xi") or {}
    research = {
        "target_match": target,
        "teams": [{"name": team, "players": [{"name": name} for name in xi["teams"][team]]}
                  for team in (match["team_1"], match["team_2"])],
    }
    livescores = sm.fetch_json("/livescores", token, {
        "include": "balls,lineup,venue,localteam,visitorteam"
    })
    fixture_id = sm.resolve_fixture(livescores, target)
    fixture = sm.fetch_json("/fixtures/" + fixture_id, token, {
        "include": "balls,lineup,venue,localteam,visitorteam"
    })
    if not isinstance(fixture, dict) or str(fixture.get("id") or "") != fixture_id:
        raise RuntimeError("Sportmonks fixture-by-ID response does not match the resolved fixture.")
    if fixture.get("live") is not True or not sm.fixture_matches(fixture, target):
        raise RuntimeError("Sportmonks returned a non-live or mismatched fixture.")
    snapshot = sm.build_snapshot(fixture, research)
    teams = {}
    for item in snapshot.get("teams") or []:
        team = str(item.get("name") or "")
        if team not in (match["team_1"], match["team_2"]):
            raise RuntimeError("Sportmonks scorecard contains an unexpected team.")
        teams[team] = list(item.get("players") or [])
    if set(teams) != {match["team_1"], match["team_2"]}:
        raise RuntimeError("Sportmonks scorecard does not contain both exact fixture teams.")
    return {
        "kind": "scorecard", "match_key": state["match_key"],
        "source_url": f"https://cricket.sportmonks.com/api/v2.0/fixtures/{fixture_id}",
        "source_type": "approved_live_scorecard",
        "observed_at": datetime.now(timezone.utc).isoformat(), "teams": teams,
    }


def poll_all(state):
    results, errors = poll_official_sources(state)
    for provider_name, poller in (("Cricbuzz", poll_cricbuzz), ("Sportmonks", poll_sportmonks)):
        try:
            live = poller(state)
            if live:
                results.append(live)
        except Exception as exc:
            errors.append(provider_name + " live reader: " + str(exc))
    return results, errors


def main():
    for path in sorted(mr.STATE.glob("*.json")):
        state = mr.read_json(path)
        now = datetime.now(timezone.utc)
        start = mr.parse_time(state["match"]["scheduled_start_utc"])
        if now < start - mr.timedelta(hours=1):
            continue
        events, errors = poll_all(state)
        for event in events:
            if event["kind"] == "toss":
                mr.record_toss(state, event)
            elif event["kind"] == "xi":
                mr.record_official_xi(state, event)
            elif event["kind"] == "scorecard" and state.get("match_status") == "live":
                mr.apply_live_scorecard(state, event)
            elif event["kind"] == "terminal":
                observed = mr.verify_event_identity(event, state)
                if event.get("source_type") == "official":
                    if not mr.official_source_url(event.get("source_url")):
                        raise ValueError("Terminal status is not from an approved official source.")
                elif event.get("source_type") == "approved_live_scorecard":
                    if not mr.approved_scorecard_url(event.get("source_url")):
                        raise ValueError("Terminal status is not from an approved scorecard source.")
                else:
                    raise ValueError("Terminal status source type is not approved.")
                state["match_status"] = "completed"
                state["terminal_evidence"] = {"source_url":event["source_url"],
                    "observed_at":observed.isoformat(),"provider_status":event["provider_status"]}
        errors.extend(e.get("error", "official source read failed") for e in events if e.get("kind") == "source_error")
        state["provider_errors"] = errors[-10:]
        if state.get("match_status") == "completed":
            mr.cleanup_match(state["match_key"])
            print(json.dumps({"match_key":state["match_key"],"cleanup_verified":True}))
        else:
            now = datetime.now(timezone.utc)
            mr.tick(state, now)
            after_state = dict(state)
            before_state = mr.read_json(path)
            for transient in ("last_checked_at", "last_scorecard_observed_at", "last_scorecard_source"):
                after_state.pop(transient, None)
                before_state.pop(transient, None)
            if json.dumps(after_state, sort_keys=True, ensure_ascii=False) != json.dumps(before_state, sort_keys=True, ensure_ascii=False):
                mr.write_json(path, state)
            mr.write_live_output(state)
            print(json.dumps({"match_key":state["match_key"],"events":[e["kind"] for e in events],
                              "errors":errors,"status":state["match_status"]},ensure_ascii=False))


if __name__ == "__main__":
    main()
