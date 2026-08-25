"""Finalize-time validation checks (BUILD_SPEC §4.4).

Per-line rules (`h >= b2+b3+hr`, `er <= r`, non-negativity) are already
enforced by DB CHECK constraints at insert time (§3); this module is
specifically the four cross-team checks plus the advisory error check.

None of these block finalize outright — a failing check sets
`needs_confirmation=true` on the first /finalize call; a second call with
the same `data_version` and `force=true` finalizes anyway (§4.4). The
advisory error check is the one exception: a league that only tracks
team-level errors leaves every player's `e` at 0, which trivially satisfies
"sum equals team total (0)" and never itself trips `needs_confirmation`.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import BattingLine, Game, GameInning, GameLineup, GameTeamTotals, PitchingLine


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def _batting_lines_for_team(db: Session, game_id: int, team_id: int) -> list[BattingLine]:
    return (
        db.query(BattingLine)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        .filter(GameLineup.game_id == game_id, GameLineup.team_id == team_id)
        .all()
    )


def _pitching_lines_for_team(db: Session, game_id: int, team_id: int) -> list[PitchingLine]:
    return (
        db.query(PitchingLine)
        .filter(PitchingLine.game_id == game_id, PitchingLine.team_id == team_id)
        .all()
    )


def _check_hits(
    home_batting: list[BattingLine], away_batting: list[BattingLine],
    home_pitching: list[PitchingLine], away_pitching: list[PitchingLine],
) -> CheckResult:
    home_h, away_h = sum(bl.h for bl in home_batting), sum(bl.h for bl in away_batting)
    away_pitch_h, home_pitch_h = sum(pl.h for pl in away_pitching), sum(pl.h for pl in home_pitching)
    ok = home_h == away_pitch_h and away_h == home_pitch_h
    detail = (
        "ok" if ok else
        f"home batting H={home_h} vs away pitching H={away_pitch_h}; "
        f"away batting H={away_h} vs home pitching H={home_pitch_h}"
    )
    return CheckResult("batting_h_vs_opponent_pitching_h", ok, detail)


def _check_runs(
    db: Session, game: Game,
    home_batting: list[BattingLine], away_batting: list[BattingLine],
    home_pitching: list[PitchingLine], away_pitching: list[PitchingLine],
) -> CheckResult:
    home_r, away_r = sum(bl.r for bl in home_batting), sum(bl.r for bl in away_batting)
    away_pitch_r, home_pitch_r = sum(pl.r for pl in away_pitching), sum(pl.r for pl in home_pitching)

    innings = db.query(GameInning).filter(GameInning.game_id == game.id).all()
    home_innings_total = sum(i.home_runs or 0 for i in innings)
    away_innings_total = sum(i.away_runs for i in innings)

    ok = (
        home_r == away_pitch_r == home_innings_total
        and away_r == home_pitch_r == away_innings_total
    )
    detail = (
        "ok" if ok else
        f"home: batting R={home_r}, opponent pitching R={away_pitch_r}, innings total={home_innings_total}; "
        f"away: batting R={away_r}, opponent pitching R={home_pitch_r}, innings total={away_innings_total}"
    )
    return CheckResult("batting_r_vs_opponent_pitching_r_and_innings", ok, detail)


def _check_so(
    home_batting: list[BattingLine], away_batting: list[BattingLine],
    home_pitching: list[PitchingLine], away_pitching: list[PitchingLine],
) -> CheckResult:
    home_so, away_so = sum(bl.so for bl in home_batting), sum(bl.so for bl in away_batting)
    away_pitch_so, home_pitch_so = sum(pl.so for pl in away_pitching), sum(pl.so for pl in home_pitching)
    ok = home_so == away_pitch_so and away_so == home_pitch_so
    detail = (
        "ok" if ok else
        f"home batting SO={home_so} vs away pitching SO={away_pitch_so}; "
        f"away batting SO={away_so} vs home pitching SO={home_pitch_so}"
    )
    return CheckResult("batting_so_vs_opponent_pitching_so", ok, detail)


def _check_bb_hp(
    home_batting: list[BattingLine], away_batting: list[BattingLine],
    home_pitching: list[PitchingLine], away_pitching: list[PitchingLine],
) -> CheckResult:
    home_bbhp = sum(bl.bb + bl.hp for bl in home_batting)
    away_bbhp = sum(bl.bb + bl.hp for bl in away_batting)
    away_pitch_bbhp = sum(pl.bb + pl.hp for pl in away_pitching)
    home_pitch_bbhp = sum(pl.bb + pl.hp for pl in home_pitching)
    ok = home_bbhp == away_pitch_bbhp and away_bbhp == home_pitch_bbhp
    detail = (
        "ok" if ok else
        f"home batting BB+HP={home_bbhp} vs away pitching BB+HP={away_pitch_bbhp}; "
        f"away batting BB+HP={away_bbhp} vs home pitching BB+HP={home_pitch_bbhp}"
    )
    return CheckResult("batting_bbhp_vs_opponent_pitching_bbhp", ok, detail)


def _check_errors_advisory(
    db: Session, game: Game,
    home_batting: list[BattingLine], away_batting: list[BattingLine],
) -> CheckResult | None:
    """§4.4: "If a league only tracks team-level errors, per-player E may be
    left 0 and this check is skipped rather than warned" — so an all-zero
    per-player E is treated as "not entered", not as a real mismatch, even
    when the team total is nonzero.
    """
    home_player_e = sum(bl.e for bl in home_batting)
    away_player_e = sum(bl.e for bl in away_batting)
    if home_player_e == 0 and away_player_e == 0:
        return None

    totals = {t.team_id: t for t in db.query(GameTeamTotals).filter(GameTeamTotals.game_id == game.id)}
    home_team_e = totals[game.home_team_id].errors if game.home_team_id in totals else 0
    away_team_e = totals[game.away_team_id].errors if game.away_team_id in totals else 0

    ok = home_player_e == home_team_e and away_player_e == away_team_e
    detail = (
        "ok" if ok else
        f"home: per-player E sum={home_player_e} vs team E={home_team_e}; "
        f"away: per-player E sum={away_player_e} vs team E={away_team_e}"
    )
    return CheckResult("per_player_errors_vs_team_errors", ok, detail)


def run_validation_checks(db: Session, game: Game) -> list[CheckResult]:
    home_batting = _batting_lines_for_team(db, game.id, game.home_team_id)
    away_batting = _batting_lines_for_team(db, game.id, game.away_team_id)
    home_pitching = _pitching_lines_for_team(db, game.id, game.home_team_id)
    away_pitching = _pitching_lines_for_team(db, game.id, game.away_team_id)

    checks = [
        _check_hits(home_batting, away_batting, home_pitching, away_pitching),
        _check_runs(db, game, home_batting, away_batting, home_pitching, away_pitching),
        _check_so(home_batting, away_batting, home_pitching, away_pitching),
        _check_bb_hp(home_batting, away_batting, home_pitching, away_pitching),
    ]
    errors_check = _check_errors_advisory(db, game, home_batting, away_batting)
    if errors_check is not None:
        checks.append(errors_check)
    return checks


def overall_ok(checks: list[CheckResult]) -> bool:
    return all(c.ok for c in checks)
