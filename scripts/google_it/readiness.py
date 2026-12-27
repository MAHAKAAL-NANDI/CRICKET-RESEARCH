"""GOOGLE IT isolated Google provenance readiness checks."""
from urllib.parse import urlparse

def validate_google_venue_discovery(data):
    """Audit Google provenance only when Google actually contributed venue rows.

    Google is a gap-filling discovery route, not a prerequisite for research
    readiness. The primary and alternative collectors run first; the ordinary
    venue-panel validator independently enforces the complete ten-match sample.
    Any rows credited to Google must still have canonical, matching provenance.
    """
    credited = [row for row in (data.get("venue_last_10_matches") or [])
                if isinstance(row, dict) and row.get("google_discovered") is True]
    if not credited:
        return True, ""

    status = str(data.get("google_discovered_venue_status") or "")
    if status != "success":
        return False, "Google-contributed venue rows have discovery status " + (status or "missing") + ", not success."
    urls = data.get("google_discovered_venue_source_urls")
    if not isinstance(urls, list) or not urls:
        return False, "Google-contributed venue rows have no canonical source URLs."
    canonical = set()
    for value in urls:
        parsed = urlparse(str(value or ""))
        if parsed.scheme != "https" or not parsed.netloc or parsed.fragment:
            return False, "Google venue discovery contains a non-canonical or invalid source URL."
        canonical.add(str(value))
    for row in credited:
        row_urls = {str(row.get("source") or ""), str(row.get("source_url") or "")}
        if not row_urls.issubset(canonical):
            return False, "A Google-credited venue row references a URL absent from the canonical discovery list."
    return True, ""


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    # Google is optional: primary and alternative source collectors run first.
    # If Google contributed rows, their canonical provenance is still audited;
    # full venue completeness is enforced below from the actual ten records.
    google_ok, google_reason = validate_google_venue_discovery(data)
    if not google_ok:
        raise SystemExit("Report blocked: " + google_reason)
    # Research completeness is independent of delivery timing. A completed
    # scorecard/XI can be validated after kickoff; the Telegram delivery gate
    # separately decides whether to create a new page or edit an existing one.
    xi_verified, xi_reason = validate_official_xi(data)
    if not xi_verified:
        raise SystemExit("Report blocked: official playing XI is not verified for this exact fixture. " + xi_reason)
    target_match=data.get("target_match") or {}
    target_date=str(target_match.get("date") or "")
    target_sides={norm_team(target_match.get("team_1")),norm_team(target_match.get("team_2"))}
    if len(target_sides)!=2 or not target_date:
        raise SystemExit("Report blocked: target fixture identity/date is incomplete.")
    target_format=str(target_match.get("format") or "T20").upper()
    target_gender=fixture_gender(target_match)
    if target_format in {"T20","T20I","IT20"} and target_gender=="male":
        accepted_formats={"T20","T20I","IT20"}
        target_format_aliases={"T20","T20I","IT20"}
    elif target_gender=="female":
        accepted_formats={"WT20","WT20I","W-T20","W-T20I"}
        target_format_aliases=accepted_formats
    else:
        accepted_formats={target_format}
        target_format_aliases={target_format}
    xi=data.get("official_playing_xi") or {}
    xi_teams=xi.get("teams") or {}
    teams=data.get("teams",[])
    if len(teams)!=2: raise SystemExit("Report blocked: exactly two teams are required.")
    xi_teams=xi.get("teams") or {}
    for team in teams:
        name=team.get("name","")
        players=[p for p in team.get("players",[]) if str(p.get("name","")).strip()]
        if len(players)!=11:
            raise SystemExit(f"Report blocked: {name} has {len(players)} named players; exactly 11 official XI members are required.")
        names=[str(p["name"]).strip().casefold() for p in players]
        if len(set(names))!=11:
            raise SystemExit(f"Report blocked: {name} has duplicate player names.")
        declared=[str(n).strip().casefold() for n in xi_teams.get(name,[])]
        if len(declared)!=11 or set(declared)!=set(names):
            raise SystemExit(f"Report blocked: {name} does not match the confirmed official XI.")
        for player in players:
            history_ok, history_reason=validate_player_history_coverage(player)
            if not history_ok:
                raise SystemExit("Report blocked: "+history_reason)
            records=player.get("recent_matches") or []
            seen_ids=set()
            for idx,record in enumerate(records):
                match_id=str(record.get("match_id") or "").strip()
                record_format=str(record.get("format") or "").upper()
                source=record.get("source_url") or record.get("source")
                if not match_id or not record.get("date") or str(record.get("date")) >= target_date or not source or not str(source).startswith("https://"):
                    raise SystemExit(f"Report blocked: {player['name']} match[{idx}] is missing match ID, date, or HTTPS provenance.")
                if record_format not in accepted_formats:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has unsupported format "+(record_format or "unlabelled")+".")
                record_gender=str(record.get("gender") or "").casefold()
                if record_gender and record_gender != target_gender:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has the wrong gender.")
                if record_format not in target_format_aliases and record_gender != target_gender:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has no verified "+target_gender+" gender tag for cross-format history.")
                if match_id in seen_ids:
                    raise SystemExit(f"Report blocked: {player['name']} has duplicate match ID {match_id}.")
                seen_ids.add(match_id)
                if record.get("is_estimated") or record.get("placeholder"):
                    raise SystemExit(f"Report blocked: {player['name']} match {match_id} contains estimated or placeholder data.")
                batting = record.get("batting")
                bowling = record.get("bowling")
                if not (isinstance(batting, dict) and batting and isinstance(bowling, dict) and bowling):
                    raise SystemExit(
                        f"Report blocked: {player['name']} match {match_id} lacks batting/bowling figures or an explicit did-not-bat/did-not-bowl status."
                    )
            # A player may have fewer than 10 verified appearances in the checked
            # sources. Missing slots render as N/R; they are never converted to 0.
    venue=data.get("venue_last_10_matches") or []
    if len(venue)!=10:
        raise SystemExit(f"Report blocked: venue panel has {len(venue)}/10 verified matches.")
    venue_keys=[]
    for record in venue[:10]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source","format","gender")) or str(record.get("date")) >= target_date or not secure_source(record):
            raise SystemExit("Report blocked: venue match record is missing a required sourced field, HTTPS provenance, or predates no target fixture.")
        if str(record.get("format") or "").upper() not in {"T20","T20I","IT20"} or str(record.get("gender") or "").casefold() != "male":
            raise SystemExit("Report blocked: venue sample must contain explicitly men's T20/T20I/IT20 scorecards only.")
        if any(tag in str(record.get("result") or "").casefold() for tag in ("dls","revised target","no result","abandoned","match abandoned")):
            raise SystemExit("Report blocked: venue sample contains a DLS, no-result or abandoned match.")
        key=venue_match_key(record)
        if key is None:
            raise SystemExit("Report blocked: venue scoreline cannot be parsed into two innings totals.")
        venue_keys.append(key)
    if len(set(venue_keys))!=10:
        raise SystemExit("Report blocked: venue last-ten sample contains duplicate fixtures; deduplicate source scorecards before rendering.")
    # Validate successful chase and defence values used in the six-metric venue panel.
    chase_values=[]
    defence_values=[]
    for record in venue[:10]:
        score_parts=re.split(r"\s+vs\s+",str(record.get("score") or ""),maxsplit=1,flags=re.I)
        team_parts=re.split(r"\s+vs\s+",str(record.get("teams") or ""),maxsplit=1,flags=re.I)
        if len(score_parts)!=2 or len(team_parts)!=2:
            raise SystemExit("Report blocked: venue scoreline/team labels cannot be parsed for venue metrics.")
        totals=[]
        for part in score_parts:
            m=re.match(r"\s*(\d+)",part)
            if m: totals.append(int(m.group(1)))
        if len(totals)!=2:
            raise SystemExit("Report blocked: venue innings totals cannot be parsed for venue metrics.")
        result=str(record.get("result") or "")
        winner=result.split(" won by ",1)[0].strip().casefold()
        winner_idx=next((i for i,t in enumerate(team_parts) if t.strip().casefold()==winner),None)
        if winner_idx is not None and "wicket" in result.casefold():
            chase_values.append(totals[winner_idx])
        elif winner_idx is not None and "run" in result.casefold():
            defence_values.append(totals[winner_idx])
    if not chase_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate highest successful chase.")
    if not defence_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate lowest successful defence.")
    ground_ok, ground_reason = validate_ground_stats(venue, data.get("ground_stats") or {})
    if not ground_ok:
        raise SystemExit("Report blocked: " + ground_reason)
    same=data.get("same_ground_last_5") or {}
    same_by_team=same.get("by_team") or {}
    for team in teams:
        name=str(team.get("name") or "")
        records=same_by_team.get(name) or []
        coverage_count=(same.get("coverage_by_team") or {}).get(name)
        coverage_source=same.get("coverage_source_url")
        if (same.get("verified") is not True or same.get("coverage_complete") is not True
                or not secure_source({"source": coverage_source})
                or not isinstance(coverage_count, int) or isinstance(coverage_count, bool)
                or coverage_count < 1 or coverage_count > 5 or len(records) != coverage_count):
            raise SystemExit(f"Report blocked: {name} same-ground history coverage is not independently complete ({len(records)}/{coverage_count or 5}).")
        keys=set()
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","teams","score","result","venue","source","format","opponent")) or str(record.get("date"))>=target_date or not secure_source(record):
                raise SystemExit(f"Report blocked: incomplete or unsourced same-ground record for {name}.")
            if str(record.get("format") or "").upper() not in {"T20","T20I","IT20"} or str(record.get("gender") or "").casefold() != "male":
                raise SystemExit(f"Report blocked: {name} same-ground sample must contain explicitly men's T20/T20I/IT20 records only.")
            if any(tag in str(record.get("result") or "").casefold() for tag in ("dls","revised target","no result","abandoned","match abandoned")):
                raise SystemExit(f"Report blocked: {name} same-ground sample contains a DLS, no-result or abandoned match.")
            if norm_team(record.get("team"))!=norm_team(name) or not norm_team(record.get("opponent")):
                raise SystemExit(f"Report blocked: same-ground record is not bound to {name} and its opponent.")
            if norm_team(str(record.get("venue")).split(",")[0])!=norm_team(str(target_match.get("venue") or "").split(",")[0]):
                raise SystemExit(f"Report blocked: same-ground record for {name} is from another venue.")
            key=(str(record.get("date")), tuple(sorted(norm_team(x) for x in re.split(r"\s+vs\s+",str(record.get("teams") or ""),flags=re.I))))
            if key in keys: raise SystemExit(f"Report blocked: duplicate same-ground fixture for {name}.")
            keys.add(key)
    h2h=data.get("h2h_last_5") or []
    if len(h2h)<5:
        raise SystemExit("Report blocked: head-to-head last-five panel is incomplete.")
    h2h_keys=[]
    for record in h2h[:5]:
        score_nums=[]
        for part in str(record.get("score") or "").split(" vs "):
            match=re.match(r"\s*(\d+)",part)
            if match: score_nums.append(int(match.group(1)))
        sides=tuple(sorted(" ".join(str(side).casefold().split()) for side in str(record.get("teams") or "").split(" vs ")))
        if len(score_nums)!=2 or len(sides)!=2 or not record.get("date") or str(record.get("date")) >= target_date:
            raise SystemExit("Report blocked: H2H record score/date or team labels are unparseable or not pre-match.")
        if set(sides)!=target_sides:
            raise SystemExit("Report blocked: H2H sample contains a fixture other than the exact target-team matchup.")
        h2h_keys.append((str(record.get("date")),sides,tuple(sorted(score_nums))))
    if len(set(h2h_keys))<5:
        raise SystemExit("Report blocked: H2H last-five panel contains duplicate fixtures; five unique sourced meetings are required.")

    # Every left-column section must have its full sample before rendering.
    for team in teams:
        records=(data.get("team_last_5") or {}).get(team.get("name"),[]) or []
        if len(records)<5:
            raise SystemExit(f"Report blocked: {team.get('name')} overall-form panel has {len(records)}/5 matches.")
        form_keys=set()
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source")) or str(record.get("date")) >= target_date or not secure_source(record):
                raise SystemExit(f"Report blocked: incomplete, unsourced, or non-pre-match overall-form record for {team.get('name')}.")
            key=(str(record.get("date")),norm_team(record.get("opponent")))
            if key in form_keys or not key[1] or key[1]==norm_team(team.get("name")):
                raise SystemExit(f"Report blocked: duplicate or invalid opponent in overall-form records for {team.get('name')}.")
            form_keys.add(key)
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source")) or not secure_source(record):
            raise SystemExit("Report blocked: incomplete head-to-head record or missing HTTPS provenance.")
    print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
if __name__=="__main__": main()
