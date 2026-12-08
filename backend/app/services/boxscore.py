"""Boxscore payload assembly (BUILD_SPEC §6.7, Phase 5)."""
from app.models import (
    BattingLine,
    Game,
    GameInning,
    GameLineup,
    GameTeamTotals,
    PitchingLine,
    Player,
    Position,
    Season,
    SeasonRoster,
    Team,
)
from app.services import stats
from app.services.ghost import ghost_label


def _team_summary(team: Team) -> dict:
    return {"id": team.id, "name": team.name, "logo_url": team.logo_url}


def _running_avg_as_of(db, player_id: int, season_id: int, as_of_game: Game) -> str:
    """Season AVG through and including `as_of_game`, ordered by game_date
    then id so same-date games have a deterministic cutoff."""
    lines = (
        db.query(BattingLine)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        .join(SeasonRoster, SeasonRoster.id == GameLineup.roster_id)
        .join(Game, Game.id == GameLineup.game_id)
        .filter(
            SeasonRoster.player_id == player_id,
            Game.season_id == season_id,
            Game.status == "final",
            (Game.game_date < as_of_game.game_date)
            | ((Game.game_date == as_of_game.game_date) & (Game.id <= as_of_game.id)),
        )
        .all()
    )
    total_h = sum(line.h for line in lines)
    total_ab = sum(line.ab for line in lines)
    return stats.format_rate3(stats.avg(total_h, total_ab))


def _batting(db, game: Game, team_id: int) -> tuple[list[dict], list[BattingLine]]:
    rows_raw = (
        db.query(BattingLine, GameLineup, Player)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        # OUTER: Ghost rows have no roster/player (SPEC §2.4) and must still show.
        .outerjoin(SeasonRoster, SeasonRoster.id == GameLineup.roster_id)
        .outerjoin(Player, Player.id == SeasonRoster.player_id)
        .filter(GameLineup.game_id == game.id, GameLineup.team_id == team_id)
        .order_by(GameLineup.bat_order, GameLineup.sub_index)
        .all()
    )
    positions = {p.id: p for p in db.query(Position).filter(Position.league_id == game.league_id)}

    rows = []
    lines = []
    for line, lineup, player in rows_raw:
        lines.append(line)
        position = positions.get(lineup.position_id) if lineup.position_id else None
        is_ghost = lineup.ghost_no is not None
        rows.append({
            "order": lineup.bat_order, "sub": lineup.sub_index,
            "player_id": None if is_ghost else player.id,
            "name": ghost_label(lineup.ghost_no) if is_ghost else player.name,
            "is_ghost": is_ghost,
            "pos": position.code if position else None,
            "ab": line.ab, "r": line.r, "h": line.h, "rbi": line.rbi,
            "bb": line.bb, "so": line.so,
            # A Ghost has no season to accumulate an average over.
            "avg": None if is_ghost else _running_avg_as_of(db, player.id, game.season_id, game),
        })
    return rows, lines


def _batting_notes(rows: list[dict], lines: list[BattingLine]) -> dict:
    notes: dict = {"2B": [], "3B": [], "HR": [], "SB": [], "LOB": None}
    for row, line in zip(rows, lines):
        if line.b2:
            notes["2B"].append(row["name"])
        if line.b3:
            notes["3B"].append(row["name"])
        if line.hr:
            notes["HR"].append(row["name"])
        if line.sb:
            notes["SB"].append(row["name"])
    return notes


def _pitching(db, game: Game, team_id: int, season: Season) -> list[dict]:
    rows_raw = (
        db.query(PitchingLine, Player)
        .outerjoin(SeasonRoster, SeasonRoster.id == PitchingLine.roster_id)
        .outerjoin(Player, Player.id == SeasonRoster.player_id)
        .filter(PitchingLine.game_id == game.id, PitchingLine.team_id == team_id)
        .order_by(PitchingLine.seq)
        .all()
    )

    rows = []
    for line, player in rows_raw:
        decision = None
        if line.is_win:
            decision = "W"
        elif line.is_loss:
            decision = "L"
        elif line.is_save:
            decision = "SV"
        is_ghost = line.ghost_no is not None
        rows.append({
            "player_id": None if is_ghost else player.id,
            "name": ghost_label(line.ghost_no) if is_ghost else player.name,
            "is_ghost": is_ghost,
            "ip": stats.ip_display(line.outs),
            "h": line.h, "r": line.r, "er": line.er, "bb": line.bb, "so": line.so, "hr": line.hr,
            "era": stats.format_rate2(stats.era(line.er, line.outs, season.innings_per_game)),
            "decision": decision,
        })
    return rows


def build_boxscore(db, game: Game) -> dict:
    season = db.get(Season, game.season_id)
    home_team = db.get(Team, game.home_team_id)
    away_team = db.get(Team, game.away_team_id)

    home_batting_rows, home_batting_lines = _batting(db, game, home_team.id)
    away_batting_rows, away_batting_lines = _batting(db, game, away_team.id)

    innings = (
        db.query(GameInning).filter(GameInning.game_id == game.id).order_by(GameInning.inning_no).all()
    )
    totals = {t.team_id: t for t in db.query(GameTeamTotals).filter(GameTeamTotals.game_id == game.id)}
    home_totals = totals.get(game.home_team_id)
    away_totals = totals.get(game.away_team_id)

    home_notes = _batting_notes(home_batting_rows, home_batting_lines)
    away_notes = _batting_notes(away_batting_rows, away_batting_lines)
    home_notes["LOB"] = home_totals.lob if home_totals else None
    away_notes["LOB"] = away_totals.lob if away_totals else None

    return {
        "game": {
            "id": game.id, "date": game.game_date.isoformat(), "venue": game.venue,
            "code": game.code, "status": game.status, "data_version": game.data_version,
            "mvp_roster_id": game.mvp_roster_id,
        },
        "line_score": {
            "home": [i.home_runs for i in innings],
            "away": [i.away_runs for i in innings],
            "home_totals": {
                "r": sum(line.r for line in home_batting_lines),
                "h": sum(line.h for line in home_batting_lines),
                "e": home_totals.errors if home_totals else 0,
            },
            "away_totals": {
                "r": sum(line.r for line in away_batting_lines),
                "h": sum(line.h for line in away_batting_lines),
                "e": away_totals.errors if away_totals else 0,
            },
        },
        "home": {
            "team": _team_summary(home_team),
            "batting": home_batting_rows,
            "batting_notes": home_notes,
            "pitching": _pitching(db, game, home_team.id, season),
        },
        "away": {
            "team": _team_summary(away_team),
            "batting": away_batting_rows,
            "batting_notes": away_notes,
            "pitching": _pitching(db, game, away_team.id, season),
        },
    }
