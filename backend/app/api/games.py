"""Games, lineups, score entry, validation, and finalize lifecycle (BUILD_SPEC §6.4, §4.4, §4.5)."""
import io
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_league_id, get_readable_league_id, require_role
from app.api.exports import xlsx_content_disposition
from app.core.errors import ApiError
from app.db.session import get_db
from app.models.enums import game_status_enum
from app.models import (
    AuditLog,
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
from app.schemas.batting import BattingLineOut, BattingLinesUpsert
from app.schemas.boxscore import BoxscoreOut
from app.schemas.game import (
    FinalizeRequest,
    GameCreate,
    GameListOut,
    GameOut,
    GameUpdate,
    ReopenRequest,
    VoidRequest,
)
from app.schemas.innings import InningRow, InningsUpsert, TeamTotalsUpsert
from app.schemas.lineup import LineupRowOut, LineupUpsert
from app.schemas.pitching import PitchingLineOut, PitchingLinesUpsert
from app.schemas.validate import FinalizeResponse, ValidateCheck, ValidateResult
from app.services import report_image
from app.services.boxscore import build_boxscore
from app.services.exports import build_boxscore_workbook
from app.services.game_validation import overall_ok, run_validation_checks
from app.services.ghost import GHOST_FORBIDDEN_DECISIONS, ghost_label
from app.services.materialized_views import refresh_leaderboard_views
from app.services.roster_snapshot import game_team_roster_ids, resolve_roster_by_number

router = APIRouter(tags=["games"])

_require_admin = require_role("admin")

_EDITABLE_STATUSES = ("scheduled", "in_progress", "reopened")


def _json_safe(value: object) -> object:
    if isinstance(value, (date, time, datetime)):
        return value.isoformat()
    return value


def _json_safe_dict(d: dict) -> dict:
    return {k: _json_safe(v) for k, v in d.items()}


def _get_game_or_404(db: Session, game_id: int, league_id: int) -> Game:
    game = db.query(Game).filter(Game.id == game_id, Game.league_id == league_id).one_or_none()
    if game is None:
        raise ApiError(404, "game not found", "not_found")
    return game


def _require_team_in_game(game: Game, team_id: int) -> None:
    if team_id not in (game.home_team_id, game.away_team_id):
        raise ApiError(422, "team_id must be the game's home or away team", "invalid_input")


def _require_editable(game: Game) -> None:
    if game.status not in _EDITABLE_STATUSES:
        raise ApiError(
            409, f"game status '{game.status}' cannot be edited directly; reopen it first", "conflict",
        )


def _require_current_version(game: Game, data_version: int) -> None:
    if game.data_version != data_version:
        raise ApiError(
            409, f"stale data_version (have {game.data_version}, got {data_version})", "conflict",
        )


_GAME_STATUS_PATTERN = f"^({'|'.join(game_status_enum.enums)})$"


@router.get("/games", response_model=list[GameListOut])
def list_games(
    season_id: int | None = Query(None),
    team_id: int | None = Query(None),
    # Validated here: an unknown value would fail the Postgres enum cast (500).
    status: str | None = Query(None, pattern=_GAME_STATUS_PATTERN),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[GameListOut]:
    query = db.query(Game).filter(Game.league_id == league_id)
    if season_id is not None:
        query = query.filter(Game.season_id == season_id)
    if team_id is not None:
        query = query.filter((Game.home_team_id == team_id) | (Game.away_team_id == team_id))
    if status is not None:
        query = query.filter(Game.status == status)
    games = query.order_by(Game.id).all()

    final_ids = [g.id for g in games if g.status == "final"]
    scores: dict[int, tuple[int, int]] = {}
    if final_ids:
        score_rows = (
            db.query(
                GameInning.game_id,
                func.sum(GameInning.home_runs).label("home_runs"),
                func.sum(GameInning.away_runs).label("away_runs"),
            )
            .filter(GameInning.league_id == league_id, GameInning.game_id.in_(final_ids))
            .group_by(GameInning.game_id)
            .all()
        )
        scores = {r.game_id: (int(r.home_runs or 0), int(r.away_runs or 0)) for r in score_rows}

    out: list[GameListOut] = []
    for g in games:
        item = GameListOut.model_validate(g)
        if g.id in scores:
            item.home_score, item.away_score = scores[g.id]
        out.append(item)
    return out


@router.post("/games", response_model=GameOut, status_code=201)
def create_game(
    payload: GameCreate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Game:
    season = db.query(Season).filter(
        Season.id == payload.season_id, Season.league_id == league_id,
    ).one_or_none()
    if season is None:
        raise ApiError(404, "season not found", "not_found")

    for label, team_id in (("home_team_id", payload.home_team_id), ("away_team_id", payload.away_team_id)):
        team = db.query(Team).filter(Team.id == team_id, Team.league_id == league_id).one_or_none()
        if team is None:
            raise ApiError(404, f"{label} not found", "not_found")

    if payload.home_team_id == payload.away_team_id:
        raise ApiError(422, "home_team_id and away_team_id must differ", "invalid_input")

    game = Game(
        league_id=league_id, season_id=payload.season_id, game_date=payload.game_date,
        start_time=payload.start_time, venue=payload.venue, game_type=payload.game_type,
        home_team_id=payload.home_team_id, away_team_id=payload.away_team_id, code=payload.code,
    )
    db.add(game)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid game data", "invalid_input") from exc
    db.refresh(game)
    return game


@router.get("/games/{game_id}", response_model=GameOut)
def get_game(
    game_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> Game:
    return _get_game_or_404(db, game_id, league_id)


@router.patch("/games/{game_id}", response_model=GameOut)
def update_game(
    game_id: int,
    payload: GameUpdate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Game:
    game = _get_game_or_404(db, game_id, league_id)

    updates = payload.model_dump(exclude_unset=True)
    if updates.get("status") == "final":
        raise ApiError(422, "use POST /games/{id}/finalize to mark a game final", "invalid_input")

    # MVP is decided once the game is over, so it's exempt from the
    # editable-status gate that protects the score data itself — everything
    # else still requires reopening a final game first.
    non_mvp_updates = {k: v for k, v in updates.items() if k != "mvp_roster_id"}
    if game.status not in _EDITABLE_STATUSES and non_mvp_updates:
        raise ApiError(409, f"game status '{game.status}' cannot be edited directly", "conflict")

    if "mvp_roster_id" in updates and updates["mvp_roster_id"] is not None:
        roster = db.query(SeasonRoster).filter(
            SeasonRoster.id == updates["mvp_roster_id"], SeasonRoster.league_id == league_id,
        ).one_or_none()
        if roster is None or roster.team_id not in (game.home_team_id, game.away_team_id):
            raise ApiError(
                422, "mvp_roster_id must belong to one of this game's teams", "invalid_input",
            )

    for field, value in updates.items():
        setattr(game, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid game data", "invalid_input") from exc
    db.refresh(game)
    return game


# ---------------------------------------------------------------------------
# Lineups (§5.2 step 1) — the batting order. Pitchers who never bat don't
# need a lineup row at all; see PUT .../pitching/{team_id} below.
# ---------------------------------------------------------------------------

def _get_position_or_404(db: Session, position_id: int, league_id: int) -> Position:
    position = db.query(Position).filter(
        Position.id == position_id, Position.league_id == league_id,
    ).one_or_none()
    if position is None:
        raise ApiError(422, f"position_id {position_id} not found in this league", "invalid_input")
    return position


def _identity_out(db: Session, roster_id: int | None, ghost_no: int | None, number: int | None) -> dict:
    """Who a lineup/pitching row is: a rostered player, or a Ghost (SPEC §2.3)."""
    if roster_id is None:
        return {
            "roster_id": None, "player_id": None, "name": ghost_label(ghost_no), "number": None,
            "is_ghost": True, "ghost_no": ghost_no,
        }
    roster = db.get(SeasonRoster, roster_id)
    player = db.get(Player, roster.player_id)
    return {
        "roster_id": roster.id, "player_id": player.id, "name": player.name,
        "number": roster.number if number is None else number, "is_ghost": False, "ghost_no": None,
    }


def _require_number_xor_ghost(number: int | None, ghost_no: int | None) -> None:
    if (number is None) == (ghost_no is None):
        raise ApiError(422, "each row needs exactly one of number or ghost_no", "invalid_input")
    if ghost_no is not None and ghost_no < 1:
        raise ApiError(422, f"ghost_no must be >= 1 (got {ghost_no})", "invalid_input")


def _lineup_row_out(db: Session, lineup: GameLineup) -> dict:
    position = db.get(Position, lineup.position_id) if lineup.position_id else None
    return {
        "id": lineup.id,
        **_identity_out(db, lineup.roster_id, lineup.ghost_no, lineup.number_snapshot),
        "bat_order": lineup.bat_order, "sub_index": lineup.sub_index,
        "is_pinch": lineup.is_pinch, "position_id": lineup.position_id,
        "position_code": position.code if position else None,
        "position_name_zh": position.name_zh if position else None,
    }


@router.get("/games/{game_id}/lineups/{team_id}", response_model=list[LineupRowOut])
def get_lineup(
    game_id: int,
    team_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    _require_team_in_game(game, team_id)
    lineups = (
        db.query(GameLineup)
        .filter(GameLineup.game_id == game_id, GameLineup.team_id == team_id)
        .order_by(GameLineup.bat_order, GameLineup.sub_index)
        .all()
    )
    return [_lineup_row_out(db, ln) for ln in lineups]


@router.put("/games/{game_id}/lineups/{team_id}", response_model=list[LineupRowOut])
def put_lineup(
    game_id: int,
    team_id: int,
    payload: LineupUpsert,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    _require_team_in_game(game, team_id)
    _require_editable(game)
    _require_current_version(game, payload.data_version)

    ghost_nos: list[int] = []
    for row in payload.rows:
        _require_number_xor_ghost(row.number, row.ghost_no)
        if row.ghost_no is not None:
            ghost_nos.append(row.ghost_no)
    if len(ghost_nos) != len(set(ghost_nos)):
        raise ApiError(422, "duplicate ghost_no in this team's lineup", "invalid_input")

    # Before the delete below: which roster rows this game already had (SPEC §5.4).
    existing_roster_ids = game_team_roster_ids(db, game_id=game_id, team_id=team_id)
    db.query(GameLineup).filter(
        GameLineup.game_id == game_id, GameLineup.team_id == team_id,
    ).delete(synchronize_session=False)
    db.flush()

    new_lineups: list[GameLineup] = []
    for row in payload.rows:
        if row.position_id is not None:
            _get_position_or_404(db, row.position_id, league_id)
        if row.ghost_no is not None:
            lineup = GameLineup(
                league_id=league_id, game_id=game_id, team_id=team_id, roster_id=None,
                bat_order=row.bat_order, sub_index=row.sub_index, is_pinch=row.is_pinch,
                number_snapshot=None, ghost_no=row.ghost_no, position_id=row.position_id,
            )
            db.add(lineup)
            new_lineups.append(lineup)
            continue
        roster = resolve_roster_by_number(
            db, league_id=league_id, season_id=game.season_id, team_id=team_id, number=row.number,
            existing_roster_ids=existing_roster_ids,
        )
        if roster is None:
            raise ApiError(
                422, f"no active player with number {row.number} on team {team_id}", "invalid_input",
            )
        lineup = GameLineup(
            league_id=league_id, game_id=game_id, team_id=team_id, roster_id=roster.id,
            bat_order=row.bat_order, sub_index=row.sub_index, is_pinch=row.is_pinch,
            number_snapshot=roster.number, position_id=row.position_id,
        )
        db.add(lineup)
        new_lineups.append(lineup)

    game.data_version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid lineup data (duplicate bat_order/sub_index?)", "invalid_input") from exc
    for ln in new_lineups:
        db.refresh(ln)
    return [_lineup_row_out(db, ln) for ln in new_lineups]


# ---------------------------------------------------------------------------
# Innings and team totals (line score)
# ---------------------------------------------------------------------------

@router.get("/games/{game_id}/innings", response_model=list[InningRow])
def get_innings(
    game_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[GameInning]:
    game = _get_game_or_404(db, game_id, league_id)
    return (
        db.query(GameInning)
        .filter(GameInning.game_id == game.id)
        .order_by(GameInning.inning_no)
        .all()
    )


@router.put("/games/{game_id}/innings", response_model=list[InningRow])
def put_innings(
    game_id: int,
    payload: InningsUpsert,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> list[GameInning]:
    game = _get_game_or_404(db, game_id, league_id)
    _require_editable(game)
    _require_current_version(game, payload.data_version)

    db.query(GameInning).filter(GameInning.game_id == game_id).delete(synchronize_session=False)
    db.flush()

    new_innings = [
        GameInning(
            league_id=league_id, game_id=game_id, inning_no=row.inning_no,
            away_runs=row.away_runs, home_runs=row.home_runs,
        )
        for row in payload.innings
    ]
    db.add_all(new_innings)
    game.data_version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid innings data", "invalid_input") from exc
    for i in new_innings:
        db.refresh(i)
    return new_innings


@router.get("/games/{game_id}/team-totals", response_model=dict)
def get_team_totals(
    game_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    game = _get_game_or_404(db, game_id, league_id)
    totals = {t.team_id: t for t in db.query(GameTeamTotals).filter(GameTeamTotals.game_id == game.id)}
    home = totals.get(game.home_team_id)
    away = totals.get(game.away_team_id)
    return {
        "home": {"errors": home.errors if home else 0, "lob": home.lob if home else None},
        "away": {"errors": away.errors if away else 0, "lob": away.lob if away else None},
    }


@router.put("/games/{game_id}/team-totals", response_model=dict)
def put_team_totals(
    game_id: int,
    payload: TeamTotalsUpsert,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> dict:
    game = _get_game_or_404(db, game_id, league_id)
    _require_editable(game)
    _require_current_version(game, payload.data_version)

    for team_id, side in ((game.home_team_id, payload.home), (game.away_team_id, payload.away)):
        row = db.query(GameTeamTotals).filter(
            GameTeamTotals.game_id == game_id, GameTeamTotals.team_id == team_id,
        ).one_or_none()
        if row is None:
            row = GameTeamTotals(league_id=league_id, game_id=game_id, team_id=team_id)
            db.add(row)
        row.errors = side.errors
        row.lob = side.lob

    game.data_version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid team totals data", "invalid_input") from exc
    return {
        "home": {"team_id": game.home_team_id, "errors": payload.home.errors, "lob": payload.home.lob},
        "away": {"team_id": game.away_team_id, "errors": payload.away.errors, "lob": payload.away.lob},
    }


# ---------------------------------------------------------------------------
# Batting and pitching aggregate entry (§5.2 step 2)
# ---------------------------------------------------------------------------

def _batting_line_out(db: Session, line: BattingLine) -> dict:
    lineup = db.get(GameLineup, line.lineup_id)
    position = db.get(Position, lineup.position_id) if lineup.position_id else None
    return {
        "id": line.id, "lineup_id": line.lineup_id,
        **_identity_out(db, lineup.roster_id, lineup.ghost_no, lineup.number_snapshot),
        "bat_order": lineup.bat_order,
        "sub_index": lineup.sub_index, "is_pinch": lineup.is_pinch,
        "position_id": lineup.position_id,
        "position_code": position.code if position else None,
        "position_name_zh": position.name_zh if position else None,
        "ab": line.ab, "bb": line.bb, "hp": line.hp, "sh": line.sh, "sf": line.sf, "pa": line.pa,
        "r": line.r, "h": line.h, "b2": line.b2, "b3": line.b3, "hr": line.hr, "rbi": line.rbi,
        "so": line.so, "sb": line.sb, "cs": line.cs, "gidp": line.gidp, "e": line.e,
    }


@router.get("/games/{game_id}/batting", response_model=list[BattingLineOut])
def get_batting_lines(
    game_id: int,
    team_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    query = (
        db.query(BattingLine)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        .filter(GameLineup.game_id == game.id)
    )
    if team_id is not None:
        query = query.filter(GameLineup.team_id == team_id)
    lines = query.order_by(GameLineup.bat_order, GameLineup.sub_index).all()
    return [_batting_line_out(db, line) for line in lines]


@router.put("/games/{game_id}/batting/{team_id}", response_model=list[BattingLineOut])
def put_batting_lines(
    game_id: int,
    team_id: int,
    payload: BattingLinesUpsert,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    _require_team_in_game(game, team_id)
    _require_editable(game)
    _require_current_version(game, payload.data_version)

    team_lineup_ids = {
        lid for (lid,) in db.query(GameLineup.id).filter(
            GameLineup.game_id == game_id, GameLineup.team_id == team_id,
        )
    }
    bad = {line.lineup_id for line in payload.lines} - team_lineup_ids
    if bad:
        raise ApiError(422, f"lineup_id(s) not in this game/team: {sorted(bad)}", "invalid_input")

    db.query(BattingLine).filter(BattingLine.lineup_id.in_(team_lineup_ids)).delete(
        synchronize_session=False,
    )
    db.flush()

    new_lines = [
        BattingLine(league_id=league_id, **line.model_dump())
        for line in payload.lines
    ]
    db.add_all(new_lines)
    game.data_version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid batting line data (check constraints failed)", "invalid_input") from exc
    for line in new_lines:
        db.refresh(line)
    return [_batting_line_out(db, line) for line in new_lines]


def _pitching_line_out(db: Session, line: PitchingLine) -> dict:
    return {
        "id": line.id, **_identity_out(db, line.roster_id, line.ghost_no, None),
        "seq": line.seq, "outs": line.outs, "np": line.np, "bf": line.bf,
        "ab": line.ab, "h": line.h, "hr": line.hr, "bb": line.bb, "hp": line.hp, "so": line.so,
        "r": line.r, "er": line.er, "wp": line.wp, "gs": line.gs, "cg": line.cg, "sho": line.sho,
        "is_win": line.is_win, "is_loss": line.is_loss, "is_save": line.is_save,
        "is_hold": line.is_hold, "is_blown_save": line.is_blown_save,
        "is_save_opportunity": line.is_save_opportunity,
    }


@router.get("/games/{game_id}/pitching", response_model=list[PitchingLineOut])
def get_pitching_lines(
    game_id: int,
    team_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    query = db.query(PitchingLine).filter(PitchingLine.game_id == game.id)
    if team_id is not None:
        query = query.filter(PitchingLine.team_id == team_id)
    lines = query.order_by(PitchingLine.seq).all()
    return [_pitching_line_out(db, line) for line in lines]


@router.put("/games/{game_id}/pitching/{team_id}", response_model=list[PitchingLineOut])
def put_pitching_lines(
    game_id: int,
    team_id: int,
    payload: PitchingLinesUpsert,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> list[dict]:
    game = _get_game_or_404(db, game_id, league_id)
    _require_team_in_game(game, team_id)
    _require_editable(game)
    _require_current_version(game, payload.data_version)

    for line in payload.lines:
        _require_number_xor_ghost(line.number, line.ghost_no)
        if line.ghost_no is not None:
            set_flags = [f for f in GHOST_FORBIDDEN_DECISIONS if getattr(line, f)]
            if set_flags:
                raise ApiError(
                    422,
                    f"Ghost 投手不記勝敗救援（{ghost_label(line.ghost_no)} 不可設定 {', '.join(set_flags)}）",
                    "invalid_input",
                )

    # Before the delete below: which roster rows this game already had (SPEC §5.4).
    existing_roster_ids = game_team_roster_ids(db, game_id=game_id, team_id=team_id)
    db.query(PitchingLine).filter(
        PitchingLine.game_id == game_id, PitchingLine.team_id == team_id,
    ).delete(synchronize_session=False)
    db.flush()

    new_lines: list[PitchingLine] = []
    for line in payload.lines:
        data = line.model_dump(exclude={"number", "ghost_no"})
        if line.ghost_no is not None:
            pl = PitchingLine(
                league_id=league_id, game_id=game_id, team_id=team_id,
                roster_id=None, ghost_no=line.ghost_no, **data,
            )
            db.add(pl)
            new_lines.append(pl)
            continue
        roster = resolve_roster_by_number(
            db, league_id=league_id, season_id=game.season_id, team_id=team_id, number=line.number,
            existing_roster_ids=existing_roster_ids,
        )
        if roster is None:
            raise ApiError(
                422, f"no active player with number {line.number} on team {team_id}", "invalid_input",
            )
        pl = PitchingLine(league_id=league_id, game_id=game_id, team_id=team_id, roster_id=roster.id, **data)
        db.add(pl)
        new_lines.append(pl)

    game.data_version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid pitching line data (check constraints failed)", "invalid_input") from exc
    for line in new_lines:
        db.refresh(line)
    return [_pitching_line_out(db, line) for line in new_lines]


# ---------------------------------------------------------------------------
# Validate, finalize, reopen, void
# ---------------------------------------------------------------------------

@router.post("/games/{game_id}/validate", response_model=ValidateResult)
def validate_game(
    game_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> ValidateResult:
    game = _get_game_or_404(db, game_id, league_id)
    checks = run_validation_checks(db, game)
    return ValidateResult(
        ok=overall_ok(checks),
        checks=[ValidateCheck.from_check(c) for c in checks],
    )


@router.post("/games/{game_id}/finalize", response_model=FinalizeResponse)
def finalize_game(
    game_id: int,
    body: FinalizeRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
) -> FinalizeResponse:
    game = _get_game_or_404(db, game_id, league_id)

    if game.status == "final":
        if game.last_finalize_idempotency_key == idempotency_key:
            return FinalizeResponse(needs_confirmation=False, checks=[], game=GameOut.model_validate(game))
        raise ApiError(409, "game is already final", "conflict")
    if game.status == "void":
        raise ApiError(409, "game is void", "conflict")
    _require_current_version(game, body.data_version)

    checks = run_validation_checks(db, game)
    check_results = [ValidateCheck.from_check(c) for c in checks]
    if not overall_ok(checks) and not body.force:
        return FinalizeResponse(needs_confirmation=True, checks=check_results, game=None)

    before_status = game.status
    game.status = "final"
    game.finalized_at = datetime.now(timezone.utc)
    game.data_version += 1
    game.last_finalize_idempotency_key = idempotency_key
    db.add(
        AuditLog(
            entity="game", entity_id=game.id, action="finalize",
            before={"status": before_status}, after={"status": "final"}, actor_id=admin.id,
        ),
    )
    # The MV refresh below is raw SQL that reads the tables directly — it
    # must see this transaction's own pending status change, which requires
    # flushing it first (ORM writes aren't sent to Postgres until flush/commit).
    db.flush()
    refresh_leaderboard_views(db)
    db.commit()
    db.refresh(game)
    # Only after a real, committed finalize (SPEC §9.4); runs after the
    # response is sent, in its own session, and never fails the request.
    background_tasks.add_task(report_image.generate_report_image_job, game.id)
    return FinalizeResponse(needs_confirmation=False, checks=check_results, game=GameOut.model_validate(game))


@router.post("/games/{game_id}/reopen", response_model=GameOut)
def reopen_game(
    game_id: int,
    payload: ReopenRequest,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Game:
    game = _get_game_or_404(db, game_id, league_id)
    if game.status != "final":
        raise ApiError(422, "only a final game can be reopened", "invalid_input")
    if not payload.reason.strip():
        raise ApiError(422, "reason is required", "invalid_input")
    _require_current_version(game, payload.data_version)

    before = {"status": game.status}
    game.status = "reopened"
    game.reopen_reason = payload.reason
    db.add(
        AuditLog(
            entity="game", entity_id=game.id, action="reopen", reason=payload.reason,
            before=before, after={"status": "reopened"}, actor_id=admin.id,
        ),
    )
    db.flush()  # see finalize_game's comment — MV refresh needs the pending status change flushed first
    refresh_leaderboard_views(db)  # game no longer counts toward leaderboards until re-finalized
    db.commit()
    db.refresh(game)
    return game


@router.post("/games/{game_id}/void", response_model=GameOut)
def void_game(
    game_id: int,
    payload: VoidRequest,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Game:
    game = _get_game_or_404(db, game_id, league_id)
    if not payload.reason.strip():
        raise ApiError(422, "reason is required", "invalid_input")
    _require_current_version(game, payload.data_version)

    before = {"status": game.status}
    game.status = "void"
    db.add(
        AuditLog(
            entity="game", entity_id=game.id, action="void", reason=payload.reason,
            before=before, after={"status": "void"}, actor_id=admin.id,
        ),
    )
    db.flush()  # see finalize_game's comment — MV refresh needs the pending status change flushed first
    refresh_leaderboard_views(db)
    db.commit()
    db.refresh(game)
    return game


@router.get("/games/{game_id}/boxscore", response_model=BoxscoreOut)
def get_boxscore(
    game_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    # Read-only and available to every league role (admin/power/user) per §2 —
    # unlike score entry/finalize, viewing a boxscore isn't admin-only.
    game = _get_game_or_404(db, game_id, league_id)
    return build_boxscore(db, game)


@router.get("/games/{game_id}/boxscore.xlsx")
def get_boxscore_xlsx(
    game_id: int,
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> StreamingResponse:
    game = _get_game_or_404(db, game_id, league_id)
    boxscore = build_boxscore(db, game)
    wb = build_boxscore_workbook(boxscore)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": xlsx_content_disposition("boxscore", game.code or str(game.id), str(game.id)),
        },
    )
