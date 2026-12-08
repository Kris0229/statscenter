"""Unauthenticated public read-only endpoints (SPEC §6.2, §6.3).

All routes are GET-only, scoped strictly by `slug -> league_id`, and return an
identical 404 whenever the slug does not exist, the league is inactive, or
`public_enabled` is false. Every response carries `Cache-Control: public, max-age=60`
and serializes through dedicated allowlist schemas in `app.schemas.public`.
"""
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.session import get_db
from app.models import BattingLine, Game, GameLineup, League, Player, Report, ReportImage, Season, Team
from app.schemas.public import (
    PublicBattingLeaderboardRow,
    PublicBoxscoreBattingNotes,
    PublicBoxscoreBattingRow,
    PublicBoxscorePitchingRow,
    PublicBoxscoreTeamSide,
    PublicLeagueOut,
    PublicLineScore,
    PublicLineScoreTotals,
    PublicPitchingLeaderboardRow,
    PublicReportDetail,
    PublicReportListItem,
    PublicSeasonOut,
    PublicStandingsGroupOut,
    PublicStandingsOut,
    PublicStandingsTeamOut,
)
from app.services.boxscore import build_boxscore
from app.services.leaderboard import (
    build_batting_leaderboard,
    build_pitching_leaderboard,
    resolve_season,
)
from app.services.report_template import TEMPLATE_VERSION
from app.services.standings import StandingsGroup, build_standings, games_back

PUBLIC_CACHE_CONTROL = "public, max-age=60"
PUBLIC_MAX_LIMIT = 50


def _set_public_cache(response: Response) -> None:
    response.headers["Cache-Control"] = PUBLIC_CACHE_CONTROL


router = APIRouter(prefix="/public", tags=["public"], dependencies=[Depends(_set_public_cache)])


def _get_public_league_or_404(db: Session, slug: str) -> League:
    league = (
        db.query(League)
        .filter(
            League.slug == slug,
            League.status == "active",
            League.public_enabled.is_(True),
        )
        .one_or_none()
    )
    if league is None:
        raise ApiError(404, "league not found", "not_found")
    return league


def _active_team_names(db: Session, league_id: int) -> dict[int, str]:
    return {
        t.id: t.name
        for t in db.query(Team).filter(Team.league_id == league_id, Team.status == "active")
    }


def _active_player_ids(db: Session, league_id: int) -> set[int]:
    return {
        pid
        for (pid,) in db.query(Player.id).filter(
            Player.league_id == league_id, Player.status == "active",
        )
    }


def _rerank(rows: list[dict], sort: str) -> list[dict]:
    ranked = []
    prev_val = object()
    rank = 0
    for idx, row in enumerate(rows, start=1):
        val = row.get(sort)
        if val != prev_val:
            rank = idx
        ranked.append({**row, "rank": rank})
        prev_val = val
    return ranked


@router.get("/leagues/{slug}", response_model=PublicLeagueOut)
def get_public_league(slug: str, db: Session = Depends(get_db)) -> PublicLeagueOut:
    league = _get_public_league_or_404(db, slug)
    seasons = (
        db.query(Season)
        .filter(Season.league_id == league.id)
        .order_by(Season.year.desc(), Season.id.desc())
        .all()
    )
    return PublicLeagueOut(
        name=league.name,
        sport=league.sport,
        seasons=[
            PublicSeasonOut(id=s.id, name=s.name, year=s.year, is_current=s.is_current)
            for s in seasons
        ],
    )


@router.get("/leagues/{slug}/standings", response_model=PublicStandingsOut)
def get_public_standings(
    slug: str,
    season_id: int | None = Query(None),
    db: Session = Depends(get_db),
) -> PublicStandingsOut:
    league = _get_public_league_or_404(db, slug)
    season = resolve_season(db, league.id, season_id)
    active_teams = _active_team_names(db, league.id)

    raw_groups = build_standings(db, league.id, season.id)
    filtered_groups: list[StandingsGroup] = []
    for grp in raw_groups:
        teams = [t for t in grp.teams if t.team_id in active_teams]
        if teams:
            filtered_groups.append(StandingsGroup(division=grp.division, teams=teams))

    grouped = any(g.division is not None for g in filtered_groups)
    out_groups: list[PublicStandingsGroupOut] = []
    for grp in filtered_groups:
        gbs = games_back(grp)
        out_groups.append(
            PublicStandingsGroupOut(
                division=grp.division,
                teams=[
                    PublicStandingsTeamOut(
                        rank=idx,
                        team_name=team.team_name,
                        division=team.division,
                        wins=team.wins,
                        losses=team.losses,
                        ties=team.ties,
                        win_pct=round(team.win_pct, 3) if team.win_pct is not None else None,
                        games_back=gb,
                        runs_for=team.runs_for,
                        runs_against=team.runs_against,
                    )
                    for idx, (team, gb) in enumerate(zip(grp.teams, gbs), start=1)
                ],
            )
        )
    return PublicStandingsOut(grouped=grouped, groups=out_groups)


@router.get("/leagues/{slug}/leaderboards/batting", response_model=list[PublicBattingLeaderboardRow])
def get_public_batting_leaderboard(
    slug: str,
    season_id: int | None = Query(None),
    sort: str = Query("hr"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    qualified: bool = Query(True),
    limit: int = Query(PUBLIC_MAX_LIMIT, ge=1, le=PUBLIC_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[PublicBattingLeaderboardRow]:
    league = _get_public_league_or_404(db, slug)
    season = resolve_season(db, league.id, season_id)
    active_teams = _active_team_names(db, league.id)
    active_players = _active_player_ids(db, league.id)

    all_rows = build_batting_leaderboard(
        db, league.id, season, None, sort, order, qualified, limit=10_000, offset=0,
    )
    visible = [
        r for r in all_rows
        if r["player_id"] in active_players and r["team_id"] in active_teams
    ]
    paged = _rerank(visible, sort)[offset:offset + limit]
    return [
        PublicBattingLeaderboardRow(
            rank=r["rank"],
            player_name=r["player_name"],
            team_name=active_teams[r["team_id"]],
            qualified=r["qualified"],
            g=r["g"], pa=r["pa"], ab=r["ab"], r=r["r"], h=r["h"],
            b2=r["b2"], b3=r["b3"], hr=r["hr"], rbi=r["rbi"],
            bb=r["bb"], hp=r["hp"], sf=r["sf"], sh=r["sh"],
            so=r["so"], sb=r["sb"], cs=r["cs"],
            avg=r["avg"], obp=r["obp"], slg=r["slg"], ops=r["ops"],
        )
        for r in paged
    ]


@router.get("/leagues/{slug}/leaderboards/pitching", response_model=list[PublicPitchingLeaderboardRow])
def get_public_pitching_leaderboard(
    slug: str,
    season_id: int | None = Query(None),
    sort: str = Query("era"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    qualified: bool = Query(True),
    limit: int = Query(PUBLIC_MAX_LIMIT, ge=1, le=PUBLIC_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[PublicPitchingLeaderboardRow]:
    league = _get_public_league_or_404(db, slug)
    season = resolve_season(db, league.id, season_id)
    active_teams = _active_team_names(db, league.id)
    active_players = _active_player_ids(db, league.id)

    all_rows = build_pitching_leaderboard(
        db, league.id, season, None, sort, order, qualified, limit=10_000, offset=0,
    )
    visible = [
        r for r in all_rows
        if r["player_id"] in active_players and r["team_id"] in active_teams
    ]
    paged = _rerank(visible, sort)[offset:offset + limit]
    return [
        PublicPitchingLeaderboardRow(
            rank=r["rank"],
            player_name=r["player_name"],
            team_name=active_teams[r["team_id"]],
            qualified=r["qualified"],
            g=r["g"], gs=r["gs"], w=r["w"], l=r["l"], sv=r["sv"],
            cg=r["cg"], sho=r["sho"], outs=r["outs"], np=r["np"],
            bf=r["bf"], ab=r["ab"], h=r["h"], hr=r["hr"],
            bb=r["bb"], hp=r["hp"], so=r["so"], r=r["r"], er=r["er"],
            era=r["era"], whip=r["whip"], oppavg=r["oppavg"],
        )
        for r in paged
    ]


@router.get("/leagues/{slug}/reports", response_model=list[PublicReportListItem])
def list_public_reports(
    slug: str,
    season_id: int | None = Query(None),
    limit: int = Query(PUBLIC_MAX_LIMIT, ge=1, le=PUBLIC_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[PublicReportListItem]:
    league = _get_public_league_or_404(db, slug)
    query = (
        db.query(Report, Game)
        .join(Game, Game.id == Report.game_id)
        .filter(
            Game.league_id == league.id,
            Game.status == "final",
            Report.published_at.isnot(None),
        )
    )
    if season_id is not None:
        query = query.filter(Game.season_id == season_id)

    rows = (
        query.order_by(Report.published_at.desc(), Report.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    if not rows:
        return []

    game_ids = [game.id for _rep, game in rows]
    team_ids = {t for _rep, g in rows for t in (g.home_team_id, g.away_team_id)}
    team_names = {
        t.id: t.name
        for t in db.query(Team).filter(Team.league_id == league.id, Team.id.in_(team_ids))
    }
    # Sum batting_lines.r per (game_id, team_id) without joining players, so Ghost runs count too.
    score_rows = (
        db.query(
            GameLineup.game_id,
            GameLineup.team_id,
            func.coalesce(func.sum(BattingLine.r), 0),
        )
        .join(BattingLine, BattingLine.lineup_id == GameLineup.id)
        .filter(GameLineup.league_id == league.id, GameLineup.game_id.in_(game_ids))
        .group_by(GameLineup.game_id, GameLineup.team_id)
        .all()
    )
    scores = {(gid, tid): int(runs) for gid, tid, runs in score_rows}

    return [
        PublicReportListItem(
            id=report.id,
            title=report.title,
            published_at=report.published_at,
            game_date=game.game_date,
            home_team_name=team_names.get(game.home_team_id, ""),
            away_team_name=team_names.get(game.away_team_id, ""),
            home_score=scores.get((game.id, game.home_team_id), 0),
            away_score=scores.get((game.id, game.away_team_id), 0),
        )
        for report, game in rows
    ]


def _public_boxscore_side(side: dict) -> PublicBoxscoreTeamSide:
    notes = side["batting_notes"]
    return PublicBoxscoreTeamSide(
        team_name=side["team"]["name"],
        batting=[
            PublicBoxscoreBattingRow(
                order=r["order"],
                sub=r["sub"],
                name=r["name"],
                is_ghost=r["is_ghost"],
                pos=r["pos"],
                ab=r["ab"],
                r=r["r"],
                h=r["h"],
                rbi=r["rbi"],
                bb=r["bb"],
                so=r["so"],
                avg=r["avg"],
            )
            for r in side["batting"]
        ],
        batting_notes=PublicBoxscoreBattingNotes(
            doubles=notes["2B"],
            triples=notes["3B"],
            HR=notes["HR"],
            SB=notes["SB"],
            LOB=notes["LOB"],
        ),
        pitching=[
            PublicBoxscorePitchingRow(
                name=p["name"],
                is_ghost=p["is_ghost"],
                ip=p["ip"],
                h=p["h"],
                r=p["r"],
                er=p["er"],
                bb=p["bb"],
                so=p["so"],
                hr=p["hr"],
                era=p["era"],
                decision=p["decision"],
            )
            for p in side["pitching"]
        ],
    )


@router.get("/leagues/{slug}/reports/{report_id}", response_model=PublicReportDetail)
def get_public_report_detail(
    slug: str,
    report_id: int,
    db: Session = Depends(get_db),
) -> PublicReportDetail:
    league = _get_public_league_or_404(db, slug)
    pair = (
        db.query(Report, Game)
        .join(Game, Game.id == Report.game_id)
        .filter(
            Report.id == report_id,
            Game.league_id == league.id,
            Game.status == "final",
            Report.published_at.isnot(None),
        )
        .one_or_none()
    )
    if pair is None:
        raise ApiError(404, "report not found", "not_found")
    report, game = pair

    box = build_boxscore(db, game)
    ls = box["line_score"]

    # Cache-only lookup: anonymous requests must NEVER trigger Playwright rendering (SPEC §6.2).
    cached_img = (
        db.query(ReportImage)
        .filter(
            ReportImage.league_id == league.id,
            ReportImage.game_id == game.id,
            ReportImage.variant == "template",
            ReportImage.data_version == game.data_version,
            ReportImage.template_version == TEMPLATE_VERSION,
        )
        .one_or_none()
    )

    return PublicReportDetail(
        id=report.id,
        title=report.title,
        content=report.content,
        published_at=report.published_at,
        game_date=game.game_date,
        venue=game.venue,
        line_score=PublicLineScore(
            home=ls["home"],
            away=ls["away"],
            home_totals=PublicLineScoreTotals(**ls["home_totals"]),
            away_totals=PublicLineScoreTotals(**ls["away_totals"]),
        ),
        home=_public_boxscore_side(box["home"]),
        away=_public_boxscore_side(box["away"]),
        image_url=cached_img.url if cached_img is not None else None,
    )
