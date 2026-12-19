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
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import BattingLine, Game, GameInning, GameLineup, GameTeamTotals, PitchingLine, Team


@dataclass
class CheckTotal:
    """One side of a comparison and where its cells live (see schemas.validate)."""

    side: str  # "home" | "away"
    team_id: int
    team_name: str
    role: str  # "batting" | "pitching" | "innings"
    fields: list[str]
    value: int


@dataclass
class CheckComparison:
    stat: str  # "h" | "r" | "so" | "bb_hp"
    ok: bool
    batting: CheckTotal
    pitching: CheckTotal
    difference: int  # batting.value - pitching.value
    innings: CheckTotal | None = None
    innings_difference: int | None = None  # batting.value - innings.value


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str
    comparisons: list[CheckComparison] = field(default_factory=list)


@dataclass(frozen=True)
class TeamRef:
    id: int
    name: str


class StatLine(Protocol):
    """What the cross-team checks read from a batting or pitching line."""

    h: int
    r: int
    so: int
    bb: int
    hp: int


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


_OTHER = {"home": "away", "away": "home"}


def _compare(
    teams: dict[str, TeamRef], stat: str, fields: list[str], batting_side: str,
    batting_value: int, pitching_value: int, innings_value: int | None = None,
) -> CheckComparison:
    """`batting_side`'s batters vs the other team's pitchers (and, for runs,
    `batting_side`'s own line-score total)."""
    pitching_side = _OTHER[batting_side]

    def total(side: str, role: str, cols: list[str], value: int) -> CheckTotal:
        return CheckTotal(side, teams[side].id, teams[side].name, role, list(cols), value)

    innings = total(batting_side, "innings", ["runs"], innings_value) if innings_value is not None else None
    ok = batting_value == pitching_value and (innings_value is None or innings_value == batting_value)
    return CheckComparison(
        stat=stat, ok=ok,
        batting=total(batting_side, "batting", fields, batting_value),
        pitching=total(pitching_side, "pitching", fields, pitching_value),
        difference=batting_value - pitching_value,
        innings=innings,
        innings_difference=None if innings_value is None else batting_value - innings_value,
    )


def _check_hits(
    teams: dict[str, TeamRef],
    home_batting: list[StatLine], away_batting: list[StatLine],
    home_pitching: list[StatLine], away_pitching: list[StatLine],
) -> CheckResult:
    home_h, away_h = sum(bl.h for bl in home_batting), sum(bl.h for bl in away_batting)
    away_pitch_h, home_pitch_h = sum(pl.h for pl in away_pitching), sum(pl.h for pl in home_pitching)
    ok = home_h == away_pitch_h and away_h == home_pitch_h
    detail = (
        "ok" if ok else
        f"home batting H={home_h} vs away pitching H={away_pitch_h}; "
        f"away batting H={away_h} vs home pitching H={home_pitch_h}"
    )
    comparisons = [
        _compare(teams, "h", ["h"], "home", home_h, away_pitch_h),
        _compare(teams, "h", ["h"], "away", away_h, home_pitch_h),
    ]
    return CheckResult("batting_h_vs_opponent_pitching_h", ok, detail, comparisons)


def _check_runs(
    teams: dict[str, TeamRef],
    home_batting: list[StatLine], away_batting: list[StatLine],
    home_pitching: list[StatLine], away_pitching: list[StatLine],
    home_innings_total: int, away_innings_total: int,
) -> CheckResult:
    home_r, away_r = sum(bl.r for bl in home_batting), sum(bl.r for bl in away_batting)
    away_pitch_r, home_pitch_r = sum(pl.r for pl in away_pitching), sum(pl.r for pl in home_pitching)

    ok = (
        home_r == away_pitch_r == home_innings_total
        and away_r == home_pitch_r == away_innings_total
    )
    detail = (
        "ok" if ok else
        f"home: batting R={home_r}, opponent pitching R={away_pitch_r}, innings total={home_innings_total}; "
        f"away: batting R={away_r}, opponent pitching R={home_pitch_r}, innings total={away_innings_total}"
    )
    comparisons = [
        _compare(teams, "r", ["r"], "home", home_r, away_pitch_r, home_innings_total),
        _compare(teams, "r", ["r"], "away", away_r, home_pitch_r, away_innings_total),
    ]
    return CheckResult("batting_r_vs_opponent_pitching_r_and_innings", ok, detail, comparisons)


def _check_so(
    teams: dict[str, TeamRef],
    home_batting: list[StatLine], away_batting: list[StatLine],
    home_pitching: list[StatLine], away_pitching: list[StatLine],
) -> CheckResult:
    home_so, away_so = sum(bl.so for bl in home_batting), sum(bl.so for bl in away_batting)
    away_pitch_so, home_pitch_so = sum(pl.so for pl in away_pitching), sum(pl.so for pl in home_pitching)
    ok = home_so == away_pitch_so and away_so == home_pitch_so
    detail = (
        "ok" if ok else
        f"home batting SO={home_so} vs away pitching SO={away_pitch_so}; "
        f"away batting SO={away_so} vs home pitching SO={home_pitch_so}"
    )
    comparisons = [
        _compare(teams, "so", ["so"], "home", home_so, away_pitch_so),
        _compare(teams, "so", ["so"], "away", away_so, home_pitch_so),
    ]
    return CheckResult("batting_so_vs_opponent_pitching_so", ok, detail, comparisons)


def _check_bb_hp(
    teams: dict[str, TeamRef],
    home_batting: list[StatLine], away_batting: list[StatLine],
    home_pitching: list[StatLine], away_pitching: list[StatLine],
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
    comparisons = [
        _compare(teams, "bb_hp", ["bb", "hp"], "home", home_bbhp, away_pitch_bbhp),
        _compare(teams, "bb_hp", ["bb", "hp"], "away", away_bbhp, home_pitch_bbhp),
    ]
    return CheckResult("batting_bbhp_vs_opponent_pitching_bbhp", ok, detail, comparisons)


def cross_team_checks(
    teams: dict[str, TeamRef],
    home_batting: list[StatLine], away_batting: list[StatLine],
    home_pitching: list[StatLine], away_pitching: list[StatLine],
    home_innings_total: int, away_innings_total: int,
) -> list[CheckResult]:
    """The four cross-team checks from plain totals — no DB. Shared by
    run_validation_checks and the cross-stack fixture tests (BL03)."""
    return [
        _check_hits(teams, home_batting, away_batting, home_pitching, away_pitching),
        _check_runs(
            teams, home_batting, away_batting, home_pitching, away_pitching,
            home_innings_total, away_innings_total,
        ),
        _check_so(teams, home_batting, away_batting, home_pitching, away_pitching),
        _check_bb_hp(teams, home_batting, away_batting, home_pitching, away_pitching),
    ]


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

    names = dict(
        db.query(Team.id, Team.name).filter(Team.id.in_([game.home_team_id, game.away_team_id])).all()
    )
    teams = {
        "home": TeamRef(game.home_team_id, names.get(game.home_team_id, "")),
        "away": TeamRef(game.away_team_id, names.get(game.away_team_id, "")),
    }
    innings = db.query(GameInning).filter(GameInning.game_id == game.id).all()
    home_innings_total = sum(i.home_runs or 0 for i in innings)
    away_innings_total = sum(i.away_runs for i in innings)

    checks = cross_team_checks(
        teams, home_batting, away_batting, home_pitching, away_pitching,
        home_innings_total, away_innings_total,
    )
    errors_check = _check_errors_advisory(db, game, home_batting, away_batting)
    if errors_check is not None:
        checks.append(errors_check)
    return checks


def overall_ok(checks: list[CheckResult]) -> bool:
    return all(c.ok for c in checks)
