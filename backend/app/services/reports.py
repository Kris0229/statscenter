"""Auto-fill helpers for the admin report editor (§4.7: derives score, W/L,
hold/save, multi-hit batters, HR counts, and notable pitching totals)."""
from app.models import BattingLine, Game, GameLineup, PitchingLine, Player, SeasonRoster, Team


def _team_batting(db, game_id: int, team_id: int) -> list[tuple[BattingLine, Player]]:
    return (
        db.query(BattingLine, Player)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        .join(SeasonRoster, SeasonRoster.id == GameLineup.roster_id)
        .join(Player, Player.id == SeasonRoster.player_id)
        .filter(GameLineup.game_id == game_id, GameLineup.team_id == team_id)
        .all()
    )


def _team_pitching(db, game_id: int, team_id: int) -> list[tuple[PitchingLine, Player]]:
    return (
        db.query(PitchingLine, Player)
        .join(SeasonRoster, SeasonRoster.id == PitchingLine.roster_id)
        .join(Player, Player.id == SeasonRoster.player_id)
        .filter(PitchingLine.game_id == game_id, PitchingLine.team_id == team_id)
        .all()
    )


def build_report_highlights(db, game: Game) -> dict:
    home_team = db.get(Team, game.home_team_id)
    away_team = db.get(Team, game.away_team_id)

    home_batting = _team_batting(db, game.id, game.home_team_id)
    away_batting = _team_batting(db, game.id, game.away_team_id)
    home_pitching = _team_pitching(db, game.id, game.home_team_id)
    away_pitching = _team_pitching(db, game.id, game.away_team_id)
    all_batting = home_batting + away_batting
    all_pitching = home_pitching + away_pitching

    win = next(((pl, p) for pl, p in all_pitching if pl.is_win), None)
    loss = next(((pl, p) for pl, p in all_pitching if pl.is_loss), None)
    save = next(((pl, p) for pl, p in all_pitching if pl.is_save), None)

    return {
        "home_team_name": home_team.name if home_team else "",
        "away_team_name": away_team.name if away_team else "",
        "home_score": sum(bl.r for bl, _p in home_batting),
        "away_score": sum(bl.r for bl, _p in away_batting),
        "winning_pitcher": win[1].name if win else None,
        "losing_pitcher": loss[1].name if loss else None,
        "save_pitcher": save[1].name if save else None,
        "home_runs": [
            {"player": p.name, "count": bl.hr}
            for bl, p in all_batting if bl.hr > 0
        ],
        "multi_hit_batters": [
            {"player": p.name, "hits": bl.h}
            for bl, p in all_batting if bl.h >= 2
        ],
        "big_strikeout_pitchers": [
            {"player": p.name, "so": pl.so}
            for pl, p in all_pitching if pl.so >= 10
        ],
    }


def default_report_title(game: Game, highlights: dict) -> str:
    return (
        f"{highlights['away_team_name']} {highlights['away_score']} - "
        f"{highlights['home_score']} {highlights['home_team_name']} ({game.game_date})"
    )


def render_auto_content(highlights: dict) -> str:
    lines = [
        f"{highlights['away_team_name']} {highlights['away_score']} - "
        f"{highlights['home_score']} {highlights['home_team_name']}",
    ]
    if highlights["winning_pitcher"]:
        lines.append(f"勝投:{highlights['winning_pitcher']}")
    if highlights["losing_pitcher"]:
        lines.append(f"敗投:{highlights['losing_pitcher']}")
    if highlights["save_pitcher"]:
        lines.append(f"救援:{highlights['save_pitcher']}")
    if highlights["home_runs"]:
        hr_list = ", ".join(
            h["player"] + (f" x{h['count']}" if h["count"] > 1 else "")
            for h in highlights["home_runs"]
        )
        lines.append(f"全壘打:{hr_list}")
    if highlights["multi_hit_batters"]:
        mh_list = ", ".join(f"{m['player']}({m['hits']}安)" for m in highlights["multi_hit_batters"])
        lines.append(f"多安打:{mh_list}")
    if highlights["big_strikeout_pitchers"]:
        so_list = ", ".join(
            f"{s['player']}({s['so']}K)" for s in highlights["big_strikeout_pitchers"]
        )
        lines.append(f"單場十振以上:{so_list}")
    return "\n".join(lines)
