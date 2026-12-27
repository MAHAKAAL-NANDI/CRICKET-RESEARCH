"""Player selection rules for pre-XI squad and confirmed-XI reports."""


def select_report_players(team_players, partial_squad_report):
    """Keep every published squad member pre-XI; narrow only after confirmed XI."""
    players = list(team_players or [])
    return players if partial_squad_report else players[:11]
