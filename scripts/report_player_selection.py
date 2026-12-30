"""Player selection rules for pre-XI squad and confirmed-XI reports."""


def select_report_players(team_players, partial_squad_report, live_dismissed_players=None):
    """Select report-history rows, not the active batting pair.

    Dismissal state belongs to the live strip only. A dismissed player remains
    in the official-XI/player-history section, so live_dismissed_players is
    accepted as context but intentionally never used to remove a history row.
    """
    players = list(team_players or [])
    return players if partial_squad_report else players[:11]
