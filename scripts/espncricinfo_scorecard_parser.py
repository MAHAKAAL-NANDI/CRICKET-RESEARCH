#!/usr/bin/env python3
"""Strict ESPNcricinfo full-scorecard HTML extractor.

The match-specific __NEXT_DATA__ object is primary. Rendered scorecard text is
an independent lightweight cross-check. Any identity, shape, or DOM mismatch
fails closed before a record can be validated or cached.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

from scripts.scorecard_validation import ScorecardCache, canonicalize_url, validate_scorecard


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title_parts = []
        self.in_title = False
        self.skip_tag = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "title":
            self.in_title = True
        if tag in {"script", "style"}:
            self.skip_tag = tag

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        if tag == self.skip_tag:
            self.skip_tag = None

    def handle_data(self, data):
        if self.skip_tag:
            return
        text = " ".join(str(data).split())
        if text:
            self.parts.append(text)
            if self.in_title:
                self.title_parts.append(text)


class _NextDataExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found = False
        self.capture = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            attrs = dict(attrs)
            if attrs.get("id") == "__NEXT_DATA__":
                if self.found:
                    raise ValueError("multiple __NEXT_DATA__ scripts")
                self.found = True
                self.capture = True
                if attrs.get("type") != "application/json":
                    raise ValueError("__NEXT_DATA__ is not application/json")

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.capture:
            self.capture = False

    def handle_data(self, data):
        if self.capture:
            self.parts.append(data)


def _page_text(html: str):
    parser = _TextExtractor()
    parser.feed(html)
    return " ".join(parser.parts)


def _visible_html_title(html: str):
    parser = _TextExtractor()
    parser.feed(html)
    return " ".join(parser.title_parts).strip()


def _next_data(html: str):
    parser = _NextDataExtractor()
    parser.feed(html)
    if not parser.found or parser.capture:
        raise ValueError("missing or unterminated __NEXT_DATA__ script")
    try:
        return json.loads("".join(parser.parts))
    except json.JSONDecodeError as exc:
        raise ValueError("malformed __NEXT_DATA__ JSON") from exc


def _requested_match_id(url: str):
    path = urlsplit(url).path.rstrip("/")
    match = re.search(r"/([^/]+)-(\d+)/full-scorecard$", path)
    if not match:
        raise ValueError("requested URL is not a canonical ESPNcricinfo full-scorecard URL")
    return match.group(2), match.group(1)


def _int(value, field):
    if value is None or isinstance(value, bool):
        raise ValueError(f"missing numeric field: {field}")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid numeric field: {field}") from exc


def _overs_from_balls(value):
    balls = _int(value, "bowler balls")
    if balls < 0:
        raise ValueError("negative bowler legal-ball count")
    return f"{balls // 6}.{balls % 6}"


def _extract_innings(raw_innings):
    output = []
    if not isinstance(raw_innings, list):
        raise ValueError("innings is not an array")
    for raw in raw_innings:
        if not isinstance(raw, dict):
            raise ValueError("malformed innings object")
        batters = []
        for row in raw.get("inningBatsmen") or []:
            if not isinstance(row, dict):
                continue
            # DNB and absent rows have no score; retired-hurt rows may have
            # zero balls and remain valid when a numeric score is present.
            if str(row.get("battedType") or "").upper() in {"DNB", "ABSENT", "ABSENT HURT"}:
                continue
            if row.get("runs") is None:
                continue
            player = row.get("player") or {}
            batters.append({
                "name": player.get("name") or player.get("longName") or "Unknown",
                "runs": _int(row.get("runs"), "batter runs"),
                "balls": _int(row.get("balls") or 0, "batter balls"),
                "dismissal": (row.get("dismissalText") or {}).get("long") or "",
                "status": str(row.get("battedType") or ""),
            })

        bowlers = []
        for row in raw.get("inningBowlers") or []:
            if not isinstance(row, dict):
                raise ValueError("malformed bowler row")
            player = row.get("player") or {}
            total_balls = row.get("balls")
            if total_balls is None:
                raise ValueError("missing bowler legal-ball count")
            bowlers.append({
                "name": player.get("name") or player.get("longName") or "Unknown",
                "overs": _overs_from_balls(total_balls),
                "runs_conceded": _int(row.get("conceded"), "bowler runs conceded"),
            })

        extras = {
            "byes": _int(raw.get("byes") or 0, "byes"),
            "legbyes": _int(raw.get("legbyes") or 0, "legbyes"),
            "wides": _int(raw.get("wides") or 0, "wides"),
            "no_balls": _int(raw.get("noballs") or 0, "no-balls"),
            "penalty": _int(raw.get("penalties") or 0, "penalties"),
        }
        output.append({
            "team": (raw.get("team") or {}).get("name") or "",
            "total_runs": _int(raw.get("runs"), "innings runs"),
            "wickets": _int(raw.get("wickets") or 0, "innings wickets"),
            "legal_balls": _int(raw.get("balls"), "innings legal balls"),
            "target": _int(raw.get("target") or 0, "innings target"),
            "scheduled_overs": _int(raw.get("totalOvers") or raw.get("overs") or 0, "scheduled innings overs"),
            "batters": batters,
            "bowlers": bowlers,
            "extras": extras,
        })
    return output


def parse_espncricinfo_scorecard(html: str, requested_url: str, fetched_at=None):
    """Extract only the match addressed by requested_url; never guess a match."""
    stamp = fetched_at or datetime.now(timezone.utc).isoformat()
    try:
        requested_id, requested_slug = _requested_match_id(requested_url)
        document = _next_data(html)
        page = document.get("props", {}).get("appPageProps", {}).get("data", {})
        match = page.get("match")
        content = page.get("content")
        if not isinstance(match, dict) or not isinstance(content, dict):
            raise ValueError("expected appPageProps.data.match/content structure")
        if str(match.get("objectId") or "") != requested_id:
            raise ValueError("match objectId does not match requested URL")
        if str(match.get("id") or "") != requested_id and str(match.get("scribeId") or "") != requested_id:
            raise ValueError("match id/scribeId does not match requested URL")
        if match.get("slug") != requested_slug:
            raise ValueError("match slug does not match requested URL")

        status = str(match.get("status") or "").upper()
        result = str(match.get("statusText") or match.get("statusEng") or "").strip()
        notes = content.get("notes") or {}
        note_text = " ".join(
            str(note)
            for group in notes.get("groups", [])
            if isinstance(group, dict)
            for note in (group.get("notes") or [])
        )
        dls_applied = bool(re.search(r"\b(DLS|D/L method|Duckworth.?Lewis|revised DLS target)\b",
                                     result + " " + note_text, re.I))
        if status in {"NO RESULT", "ABANDONED", "CANCELLED"} or re.search(
            r"\b(no result|abandoned|match abandoned)\b", result, re.I
        ):
            scorecard = {
                "match_id": requested_id, "format": match.get("format", ""),
                "gender": "female" if re.search(r"women", str((match.get("series") or {}).get("slug", "")) + " " + requested_slug, re.I) else "male", "result": result or status,
                "innings": [], "dls_applied": False,
            }
        else:
            raw_innings = content.get("innings")
            extracted_innings = _extract_innings(raw_innings)
            dls_note_candidates = [
                str(note).strip()
                for group in notes.get("groups", [])
                if isinstance(group, dict)
                for note in (group.get("notes") or [])
                if re.search(r"(revised|DLS target|target)", str(note), re.I)
            ]
            dls_target_note = dls_note_candidates[0] if dls_note_candidates else ""
            if dls_applied and not dls_target_note and len(extracted_innings) >= 2:
                chase = extracted_innings[1]
                if chase["target"] > 0 and chase["scheduled_overs"] > 0:
                    dls_target_note = (
                        f'Revised DLS Target - {chase["target"]} runs '
                        f'in {chase["scheduled_overs"]} overs'
                    )
            scorecard = {
                "match_id": requested_id,
                "format": match.get("format") or "",
                "gender": "female" if re.search(
                    r"women", str((match.get("series") or {}).get("slug", "")) + " " + requested_slug, re.I
                ) else "male",
                "result": result,
                "dls_applied": dls_applied,
                "dls_target_note": dls_target_note,
                "innings": extracted_innings,
            }

        raw_teams = match.get("teams")
        if not isinstance(raw_teams, list) or len(raw_teams) != 2:
            raise ValueError("structured match team identities are missing")
        team_identities = []
        for entry in raw_teams:
            if not isinstance(entry, dict) or not isinstance(entry.get("team"), dict):
                raise ValueError("malformed structured team identity")
            team = entry["team"]
            team_id = team.get("objectId") or team.get("id")
            team_slug = str(team.get("slug") or "").strip()
            team_name = str(team.get("longName") or team.get("name") or "").strip()
            if not team_id or not team_slug or not team_name:
                raise ValueError("canonical team ID/slug/name is missing")
            team_identities.append({
                "team_id": str(team_id), "team_slug": team_slug,
                "team_name": team_name,
            })
        if (len({item["team_id"] for item in team_identities}) != 2
                or len({item["team_slug"] for item in team_identities}) != 2):
            raise ValueError("duplicate canonical team identity")
        by_exact_name = {item["team_name"].casefold(): item for item in team_identities}
        for inning in scorecard["innings"]:
            identity = by_exact_name.get(str(inning.get("team") or "").strip().casefold())
            if identity is None:
                raise ValueError("innings team does not exactly match a structured team identity")
            inning["team_id"] = identity["team_id"]
            inning["team_slug"] = identity["team_slug"]
        scorecard["teams"] = team_identities

        ground = match.get("ground") or {}
        if not isinstance(ground, dict):
            raise ValueError("structured ground identity is missing")
        ground_id = ground.get("objectId") or ground.get("id")
        ground_slug = str(ground.get("slug") or "").strip()
        ground_name = str(ground.get("longName") or ground.get("name") or "").strip()
        start_date = str(match.get("startDate") or "").strip()
        if not ground_id or not ground_slug or not ground_name or not start_date:
            raise ValueError("canonical ground ID/slug/name or match start date is missing")
        scorecard.update({
            "venue_id": str(ground_id), "venue_slug": ground_slug,
            "venue_name": ground_name, "match_date": start_date[:10],
        })

        visible = _page_text(html)
        title = str(match.get("title") or "").strip()
        visible_title = _visible_html_title(html)
        if not title:
            raise ValueError("structured match title is missing")
        if not visible_title:
            raise ValueError("visible HTML title is missing")
        if title.casefold() not in visible_title.casefold():
            raise ValueError("visible HTML title does not match structured match title")
        if not result or result.casefold() not in visible.casefold():
            raise ValueError("visible HTML result string does not match extracted result")
        for inn in scorecard["innings"]:
            expected_total = f'{inn["total_runs"]}/{inn["wickets"]}'
            if expected_total not in visible:
                raise ValueError(f"visible HTML is missing innings total {expected_total}")
        if not visible.strip():
            raise ValueError("visible HTML text is empty")

        return scorecard
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return {
            "match_id": "", "format": "", "gender": "male", "result": "",
            "innings": [], "parser_error": str(exc),
        }


def validate_espncricinfo_html(html: str, requested_url: str, fetched_at=None):
    """Return validator output; parser or DOM mismatches are explicitly rejected."""
    parsed = parse_espncricinfo_scorecard(html, requested_url, fetched_at)
    if parsed.get("parser_error"):
        return {
            "record_type": "innings_scorecard",
            "source_tier": "retrieved_scorecard",
            "source_url": canonicalize_url(requested_url),
            "source": canonicalize_url(requested_url),
            "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(),
            "validation_status": "rejected",
            "validation_reason": f'parser_error: {parsed["parser_error"]}',
        }
    result = validate_scorecard(parsed, requested_url, fetched_at)
    result["source"] = result["source_url"]
    result["match_id"] = parsed.get("match_id", result.get("match_id", ""))
    result["match_format"] = parsed.get("format", result.get("format", ""))
    result["match_gender"] = parsed.get("gender", result.get("gender", ""))
    result["match_result"] = parsed.get("result", result.get("result", ""))
    for field in ("venue_id", "venue_slug", "venue_name", "match_date",
                  "dls_applied", "innings", "teams"):
        if field in parsed:
            result[field] = parsed[field]
    return result


def cache_finalized_scorecard(cache: ScorecardCache, html: str, requested_url: str,
                              validation_result: dict | None = None, fetched_at=None):
    """Persist HTML permanently only after this parser obtains a finalized validator status."""
    validation_result = validate_espncricinfo_html(html, requested_url, fetched_at)
    status = validation_result.get("validation_status")
    if status not in ScorecardCache.PERMANENT_STATUSES:
        return None
    return cache.put(
        requested_url, html, permanent=True, match_status=status,
        fetched_at=fetched_at,
    )
