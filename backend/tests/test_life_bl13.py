"""BL13a：BL12 審查事項（§11.6）＋ 里程碑、挑戰、徽章引擎、結算與 API 完整測試（§11.1–§11.5）。

涵蓋：
- A 部分（BL12 審查事項）：上限不砍既有成長、Python/SQL 非單調版本歸屬一致、拒收未來生效時間、
  作廢後重開更新修訂原因、修訂獨立欄位與上一版成績快照。
- B 部分（里程碑與挑戰）：四種里程碑（含創角前、缺開關）、SPEC §9.2（20 安章移動＋保留置頂、
  保送挑戰缺欄順延＋明確 0 保送結束）、§11.4 全部九條規則（含 waiting_previous、D02 雙重賽反序、
  版本交界）、增量重播 vs 清空衍生表全季重跑（保留 life_challenge_choices）。
- API 與授權（P01）、Idempotency-Key、不遞增 version、草稿／封存行為、鎖逾時 503 busy、
  多連線並發（雙裝置、玩家與重播並發、雙 worker 並發）。
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core import config as core_config
from app.core.security import hash_password
from app.life import cards as life_cards
from app.life import settlement as life_settlement
from app.life.aggregation import (
    AppearanceBasis,
    AppearanceStatus,
    BattingAggregate,
    GameSortKey,
    OfficialScore,
    PitchingAggregate,
    PlayerGameAggregate,
    TeamResult,
)
from app.life.capabilities import LeagueCapabilities
from app.life.challenge_engine import (
    ChallengeChoiceInput,
    ChallengeStatus,
    ChallengeTarget,
    UnfinalizedTeamGame,
    evaluate_challenges,
)
from app.life.engine import CharacterSnapshot, simulate_character_season
from app.life.milestones import MilestoneCode
from app.life.models import (
    LifeBadge,
    LifeChallengeChoice,
    LifeChallengeResult,
    LifeCharacter,
    LifeGameResult,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
)
from app.life.r1_params import DEFAULT_R1_PARAMS, AttributeCode, LineageCode, R1Params
from app.life.rulesets import create_ruleset_version, list_ruleset_versions, resolve_game_ruleset
from app.life.worker import run_worker_once, run_worker_once_in_session
from app.models.game import Game, GameInning, PitchingLine
from app.models.roster import Player, Season, SeasonRoster, Team
from app.models.tenancy import League, LeagueMembership, User
from tests.conftest import auth_headers, make_batting_stat_line, make_user
from tests.test_life_bl12 import assert_incremental_matches_full_replay

TAIPEI = ZoneInfo("Asia/Taipei")
_ALL_TIME_CAPS = {
    "reliable_start_time": "complete",
    "reliable_doubleheader_order": "complete",
}


def _taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=TAIPEI).astimezone(timezone.utc)


def _spec_city_attrs() -> dict[str, int]:
    return {
        "POW": 34,
        "CON": 42,
        "EYE": 37,
        "SPD": 32,
        "DEF": 30,
        "ARM": 30,
        "CTL": 30,
        "STA": 31,
    }


def _enable_life_env(monkeypatch, *, enabled: bool, pilot_ids: list[int]) -> None:
    monkeypatch.setenv("LIFE_ENABLED", "true" if enabled else "false")
    monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", ",".join(str(i) for i in pilot_ids))
    core_config.get_settings.cache_clear()


def _setup_world(
    db,
    *,
    slug: str,
    capabilities: dict[str, str] | None = None,
    tz: str = "Asia/Taipei",
) -> dict[str, Any]:
    league = League(name=f"BL13-{slug}", slug=slug, status="active")
    db.add(league)
    db.flush()
    season = Season(league_id=league.id, year=2026, name="2026", is_current=True)
    home = Team(league_id=league.id, name="合成紅隊", status="active")
    away = Team(league_id=league.id, name="合成藍隊", status="active")
    db.add_all([season, home, away])
    db.flush()

    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=True,
        timezone=tz,
        capabilities=dict(capabilities or {}),
    )
    db.add(settings)
    db.flush()

    def _mk_user_player(prefix: str, name: str, team: Team, number: int, role: str = "user"):
        u = User(
            league_id=league.id,
            email=f"{prefix}-{slug}@bl13.invalid",
            password_hash=hash_password("pass1234"),
            display_name=name,
            role=role,
            status="active",
        )
        db.add(u)
        db.flush()
        db.add(LeagueMembership(user_id=u.id, league_id=league.id, role=role, status="active"))
        p = Player(league_id=league.id, team_id=team.id, name=name, number=number, user_id=u.id)
        db.add(p)
        db.flush()
        return u, p

    user_a, player_a = _mk_user_player("pa", "合成甲", home, 1)
    user_b, player_b = _mk_user_player("pb", "合成乙", home, 2)
    admin = User(
        league_id=league.id,
        email=f"adm-{slug}@bl13.invalid",
        password_hash=hash_password("pass1234"),
        display_name="合成管理員",
        role="admin",
        status="active",
    )
    db.add(admin)
    db.flush()
    db.add(LeagueMembership(user_id=admin.id, league_id=league.id, role="admin", status="active"))

    return {
        "league": league,
        "season": season,
        "home": home,
        "away": away,
        "settings": settings,
        "user_a": user_a,
        "player_a": player_a,
        "user_b": user_b,
        "player_b": player_b,
        "admin": admin,
    }


def _make_character(
    db,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    status: str = "active",
    lineage: str = LineageCode.BATTER.value,
    initial_attributes: dict[str, int] | None = None,
    activated_at: datetime | None = None,
) -> LifeCharacter:
    c = LifeCharacter(
        league_id=league_id,
        season_id=season_id,
        player_id=player_id,
        status=status,
        version=1,
        origin_code="city",
        lineage_code=lineage,
        initial_attributes=dict(initial_attributes or _spec_city_attrs()) if status != "draft" else None,
        activated_at=(activated_at or _taipei_utc(2026, 4, 1, 10, 0)) if status != "draft" else None,
    )
    db.add(c)
    db.flush()
    return c


def _make_game(
    db,
    *,
    world: dict[str, Any],
    game_date: date,
    code: str,
    start_time: time | None = None,
    home_runs: int = 1,
    away_runs: int = 3,
    status: str = "final",
    data_version: int = 1,
) -> Game:
    g = Game(
        league_id=world["league"].id,
        season_id=world["season"].id,
        code=code,
        game_date=game_date,
        start_time=start_time,
        home_team_id=world["home"].id,
        away_team_id=world["away"].id,
        status=status,
        data_version=data_version,
    )
    db.add(g)
    db.flush()
    db.add(
        GameInning(
            league_id=world["league"].id,
            game_id=g.id,
            inning_no=1,
            away_runs=away_runs,
            home_runs=home_runs,
        )
    )
    db.flush()
    return g


def _add_pitching_line(
    db,
    *,
    game: Game,
    season: Season,
    team: Team,
    player: Player,
    outs: int = 3,
    bf: int = 4,
    so: int = 1,
) -> PitchingLine:
    roster = db.execute(
        select(SeasonRoster).where(
            SeasonRoster.league_id == game.league_id,
            SeasonRoster.season_id == season.id,
            SeasonRoster.team_id == team.id,
            SeasonRoster.player_id == player.id,
        )
    ).scalar_one_or_none()
    if roster is None:
        roster = SeasonRoster(
            league_id=game.league_id,
            season_id=season.id,
            team_id=team.id,
            player_id=player.id,
            number=player.number,
            status="active",
        )
        db.add(roster)
        db.flush()
    pl = PitchingLine(
        league_id=game.league_id,
        game_id=game.id,
        team_id=team.id,
        roster_id=roster.id,
        seq=1,
        outs=outs,
        bf=bf,
        so=so,
    )
    db.add(pl)
    db.flush()
    return pl


def _make_agg(
    *,
    game_id: int,
    game_date: date,
    start_time: time | None = time(10, 0),
    ordering_reliable: bool = True,
    appearance_status: AppearanceStatus = AppearanceStatus.APPEARED,
    pa: int = 3,
    h: int = 0,
    bb: int = 0,
    hp: int = 0,
    outs: int = 0,
    bf: int = 0,
    p_so: int = 0,
    team_id: int = 10,
    caps: LeagueCapabilities | None = None,
) -> PlayerGameAggregate:
    caps_eff = caps or LeagueCapabilities()
    return PlayerGameAggregate(
        league_id=1,
        season_id=1,
        game_id=game_id,
        game_code=f"G-{game_id}",
        game_date=game_date,
        start_time=start_time,
        data_version=1,
        player_id=100,
        team_id=team_id,
        opponent_team_id=20,
        official_score=OfficialScore(
            home_runs=1, away_runs=3, winner_team_id=20, is_tie=False, has_innings=True
        ),
        team_result=TeamResult.LOSS,
        appearance_status=appearance_status,
        appearance_basis=(
            AppearanceBasis.VERIFIED_ABSENCE
            if appearance_status is AppearanceStatus.ABSENT_VERIFIED
            else (AppearanceBasis.BATTING_PA if appearance_status is AppearanceStatus.APPEARED else AppearanceBasis.LINEUP_OR_ZERO_ONLY)
        ),
        is_two_way=(pa > 0 and (outs > 0 or bf > 0)),
        has_indirect_pinch_run_evidence=False,
        is_mvp=False,
        batting=BattingAggregate(
            lineup_row_count=(1 if pa > 0 else 0),
            batting_line_count=(1 if pa > 0 else 0),
            pa=pa,
            ab=max(0, pa - bb - hp),
            h=h,
            bb=bb,
            hp=hp,
        ),
        pitching=PitchingAggregate(
            pitching_line_count=(1 if (outs > 0 or bf > 0 or p_so > 0) else 0),
            outs=outs,
            bf=bf,
            so=p_so,
        ),
        sort_key=GameSortKey(
            game_date=game_date,
            game_id=game_id,
            effective_start_time=(start_time if ordering_reliable else None),
        ),
        ordering_reliable=ordering_reliable,
        start_time_reliable=ordering_reliable,
        observability=caps_eff.observability(),
    )


# ---------------------------------------------------------------------------
# A. BL12 審查事項（§11.6）
# ---------------------------------------------------------------------------

def test_part_a_cap_only_blocks_increase_never_cuts_existing_growth() -> None:
    """重要 1：新版調低上限只擋增加、不砍已高於新上限的既有成長；缺賽調整仍可降；低於上限照常停在上限。"""
    char = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes={
            "POW": 84,
            "CON": 88,
            "EYE": 50,
            "SPD": 50,
            "DEF": 50,
            "ARM": 50,
            "CTL": 50,
            "STA": 50,
        },
        activated_at=_taipei_utc(2026, 4, 1, 9, 0),
    )
    params_v1 = DEFAULT_R1_PARAMS
    params_v2 = R1Params.from_json_dict({**DEFAULT_R1_PARAMS.to_json_dict(), "cap_standard": "85"})
    caps_abs = LeagueCapabilities.from_mapping(
        {"batting_extra_base": "complete", "game_available_roster": "complete"}
    )

    g1 = _make_agg(game_id=1, game_date=date(2026, 4, 2), pa=4, h=2, caps=caps_abs)
    g2 = _make_agg(game_id=2, game_date=date(2026, 4, 3), pa=4, h=3, caps=caps_abs)
    # 連續 3 場確定缺賽以驗證已高於新上限的屬性仍可因缺賽調整下降
    g3 = _make_agg(game_id=3, game_date=date(2026, 4, 4), pa=0, appearance_status=AppearanceStatus.ABSENT_VERIFIED, caps=caps_abs)
    g4 = _make_agg(game_id=4, game_date=date(2026, 4, 5), pa=0, appearance_status=AppearanceStatus.ABSENT_VERIFIED, caps=caps_abs)
    g5 = _make_agg(game_id=5, game_date=date(2026, 4, 6), pa=0, appearance_status=AppearanceStatus.ABSENT_VERIFIED, caps=caps_abs)

    # 讓 g2 有全壘打把 POW 推過 85 以驗證停在 85.00
    g2 = PlayerGameAggregate(
        **{
            **g2.__dict__,
            "batting": BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=4, ab=4, h=3, hr=2),
        }
    )

    res = simulate_character_season(
        char,
        [g1, g2, g3, g4, g5],
        params=params_v1,
        params_by_game={1: params_v1, 2: params_v2, 3: params_v2, 4: params_v2, 5: params_v2},
    )

    def _attr(idx: int, code: AttributeCode):
        return {a.attribute: a for a in res.games[idx].attributes}[code]

    # G1（v1 cap=99）：CON 從 88.00 正常增加
    con_g1 = _attr(0, AttributeCode.CON)
    assert con_g1.post_value > Decimal("88.00")

    # G2（v2 cap=85）：CON 已高於 85，不可被砍回 85，維持 pre_value（增量為 0 且標記 was_capped）
    con_g2 = _attr(1, AttributeCode.CON)
    assert con_g2.pre_value == con_g1.post_value
    assert con_g2.post_value == con_g1.post_value
    assert con_g2.actual_delta == Decimal("0.00")
    assert con_g2.was_capped is True

    # G2（v2 cap=85）：POW 從 84.00 成長並停在 85.00
    pow_g2 = _attr(1, AttributeCode.POW)
    assert pow_g2.post_value == Decimal("85.00")
    assert pow_g2.was_capped is True

    # G5（第 3 場確定缺賽）：CON 仍可因缺賽調整正常扣 0.50
    con_g5 = _attr(4, AttributeCode.CON)
    assert con_g5.absence_adjustment_applied is True
    assert con_g5.actual_delta == Decimal("-0.50")
    assert con_g5.post_value == con_g2.post_value - Decimal("0.50")

    # 單版規格算例（42.00 → 45.51 與 44.47）逐位不變
    spec_char = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes=_spec_city_attrs(),
        activated_at=_taipei_utc(2026, 4, 1, 9, 0),
    )
    caps_sac = LeagueCapabilities.from_mapping({"batting_sacrifices": "complete"})
    rec_2h = PlayerGameAggregate(
        **{
            **_make_agg(game_id=10, game_date=date(2026, 4, 2), pa=4, h=2, caps=caps_sac).__dict__,
            "batting": BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=4, ab=3, h=2, sh=1),
        }
    )
    rec_1h = PlayerGameAggregate(
        **{
            **_make_agg(game_id=10, game_date=date(2026, 4, 2), pa=4, h=1, caps=caps_sac).__dict__,
            "batting": BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=4, ab=3, h=1, sh=1),
        }
    )
    assert dict(simulate_character_season(spec_char, [rec_2h]).final_attributes)[AttributeCode.CON] == Decimal("45.51")
    assert dict(simulate_character_season(spec_char, [rec_1h]).final_attributes)[AttributeCode.CON] == Decimal("44.47")


def test_part_a_non_monotonic_legacy_ruleset_python_matches_sql(db_session) -> None:
    """細節 1：生效時間不單調的舊資料下，Python resolve_game_ruleset 與 SQL 表達式歸屬結果完全一致。"""
    w = _setup_world(db_session, slug="nonmono-rs")
    # 故意寫入非單調舊資料：v1 生效於 04-10（關閉時間開關），v2 生效於 04-05（開啟時間開關）
    rs1 = LifeRuleset(
        league_id=w["league"].id,
        code="R1",
        version=1,
        effective_at=_taipei_utc(2026, 4, 10, 0, 0),
        capabilities={},
        params=DEFAULT_R1_PARAMS.to_json_dict(),
    )
    rs2 = LifeRuleset(
        league_id=w["league"].id,
        code="R1",
        version=2,
        effective_at=_taipei_utc(2026, 4, 5, 0, 0),
        capabilities=dict(_ALL_TIME_CAPS),
        params=DEFAULT_R1_PARAMS.to_json_dict(),
    )
    db_session.add_all([rs1, rs2])
    db_session.flush()

    g_mid = _make_game(db_session, world=w, game_date=date(2026, 4, 6), start_time=time(14, 0), code="NM-1")
    g_late = _make_game(db_session, world=w, game_date=date(2026, 4, 12), start_time=time(14, 0), code="NM-2")
    g_early = _make_game(db_session, world=w, game_date=date(2026, 4, 2), start_time=time(14, 0), code="NM-0")

    versions = list_ruleset_versions(db_session, w["league"].id)
    sql_expr = life_cards._sql_game_time_enabled_expr(
        Game.game_date,
        Game.start_time,
        ruleset_versions=versions,
        fallback_caps=LeagueCapabilities(),
        league_timezone="Asia/Taipei",
    )
    sql_results = dict(
        db_session.execute(
            select(Game.id, sql_expr).where(Game.id.in_([g_early.id, g_mid.id, g_late.id]))
        ).all()
    )

    for g in (g_early, g_mid, g_late):
        py_rs = resolve_game_ruleset(
            game_date=g.game_date,
            start_time=g.start_time,
            versions=versions,
            league_timezone="Asia/Taipei",
        )
        py_flag = life_cards._use_verified_start_time(LeagueCapabilities.from_mapping(py_rs.capabilities))
        assert bool(sql_results[g.id]) is py_flag, f"game={g.code} py={py_flag} sql={sql_results[g.id]}"

    # 04-06 與 04-12 皆滿足 v2.effective_at <= ts，最高版本為 v2（True）；04-02 早於所有版本退回 v1（False）
    assert sql_results[g_early.id] is False
    assert sql_results[g_mid.id] is True
    assert sql_results[g_late.id] is True


def test_part_a_create_ruleset_version_rejects_future_effective_at(db_session) -> None:
    """細節 2：create_ruleset_version 拒收晚於現在的生效時間，歷史時間仍可正常建立。"""
    w = _setup_world(db_session, slug="future-rs")
    now = datetime.now(timezone.utc)
    past = create_ruleset_version(
        db_session, w["league"].id, "R1", effective_at=now - timedelta(hours=2)
    )
    assert past.version == 1
    with pytest.raises(ValueError, match="effective_at"):
        create_ruleset_version(
            db_session, w["league"].id, "R1", effective_at=now + timedelta(minutes=10)
        )


def test_part_a_void_then_reopened_updates_revision_reason_and_previous_stats(
    db_session, client, monkeypatch
) -> None:
    """細節 3＋細節 4：作廢後重開更新 revision.reason 為 game_reopened；修訂存獨立欄位並含 previous_stats。"""
    w = _setup_world(db_session, slug="rev-col", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="REV-1")
    bl = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )

    t1 = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t1)

    # 1. 改判 2 安 → 1 安：驗證獨立欄位 revision、detail 無 _revision、API 回傳 previous_stats
    bl.h = 1
    g1.data_version = 2
    db_session.flush()
    t2 = t1 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t2)

    card = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g1.id)
    ).scalar_one()
    assert "_revision" not in card.detail and "_revision_anchor" not in card.detail
    assert card.revision is not None
    assert card.revision["reason"] == "game_revised"
    assert card.revision["previous_stat_snapshot"]["batting"]["h"] == 2

    resp = client.get(f"/api/v1/life/characters/{char.id}/games/{g1.id}", headers=auth_headers(w["user_a"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["stats"]["batting"]["h"] == 1
    assert body["revision"]["reason"] == "game_revised"
    assert body["revision"]["previous_stats"]["batting"]["h"] == 2
    assert body["revision"]["previous_after_attrs"]["CON"] == "45.51"
    assert body["revision"]["after_diffs"]["CON"] == "-1.04"

    # 2. 作廢 → revision.reason = game_void
    g1.status = "void"
    db_session.flush()
    t3 = t2 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t3)
    db_session.refresh(card)
    assert card.state == "cancelled"
    assert card.revision["reason"] == "game_void"
    void_rev_at = card.revision["revised_at"]

    # 3. 作廢後重開 → revision.reason 必須更新為 game_reopened，不可停在 game_void
    g1.status = "reopened"
    db_session.flush()
    t4 = t3 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t4)
    db_session.refresh(card)
    assert card.state == "revising"
    assert card.revision["reason"] == "game_reopened"
    assert card.revision["revised_at"] != void_rev_at


# ---------------------------------------------------------------------------
# B1. 里程碑推導（§11.3）與 SPEC §9.2（20 安章移動＋保留置頂）
# ---------------------------------------------------------------------------

def test_milestones_all_four_pre_activation_and_unrecorded_capability(db_session, client, monkeypatch) -> None:
    """四種里程碑：創角前場次計入里程碑、不可觀測開關回 league_not_recorded 不當 0。"""
    # 關閉 pitching_core 驗證 season_first_so 標示為未記錄
    w = _setup_world(
        db_session,
        slug="ms-four",
        capabilities={"batting_core": "complete", "pitching_core": "not_recorded"},
    )
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    # 角色於 04-10 創角；04-02 為創角前場次
    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 10, 12, 0),
    )
    g_pre = _make_game(db_session, world=w, game_date=date(2026, 4, 2), code="MS-PRE")
    make_batting_stat_line(
        db_session, game=g_pre, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )
    _add_pitching_line(db_session, game=g_pre, season=w["season"], team=w["home"], player=w["player_a"], so=2)

    # 再打 9 場（共 10 場出賽）達成本季第 10 場出賽
    games_post: list[Game] = []
    for i in range(9):
        g = _make_game(db_session, world=w, game_date=date(2026, 4, 11 + i), code=f"MS-P{i}")
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=0
        )
        games_post.append(g)

    t_now = _taipei_utc(2026, 4, 25, 12, 0)
    run_worker_once_in_session(db_session, now=t_now)

    headers = auth_headers(w["user_a"])
    resp = client.get(f"/api/v1/life/characters/{char.id}/badges", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    badge_map = {b["badge_code"]: b for b in body["badges"]}
    # 創角前那場 g_pre 雖不計屬性，仍授與 season_first_hit
    assert badge_map["season_first_hit"]["game_id"] == g_pre.id
    assert badge_map["season_games_10"]["game_id"] == games_post[-1].id
    assert "season_first_so" not in badge_map  # pitching_core=not_recorded

    ms_map = {m["code"]: m for m in body["milestones"]}
    assert ms_map["season_first_hit"]["achieved"] is True
    assert ms_map["season_games_10"]["achieved"] is True
    assert ms_map["season_hits_20"]["current"] == 1
    assert ms_map["season_hits_20"]["remaining"] == 19
    assert ms_map["season_first_so"]["observable"] is False
    assert ms_map["season_first_so"]["current"] is None
    assert ms_map["season_first_so"]["reason_code"] == "league_not_recorded"

    # 驗證創角前場次卡片確實不計成長但帶有 season_first_hit 徽章
    pre_card = client.get(f"/api/v1/life/characters/{char.id}/games/{g_pre.id}", headers=headers).json()
    assert pre_card["counts_for_growth"] is False
    assert pre_card["skip_growth_reason"] == "before_activation"
    assert pre_card["badges"] == ["season_first_hit"]

    # 驗證 /me 的 next_milestone 選到下一個未達成且可觀測的里程碑（season_hits_20）
    me = client.get("/api/v1/life/me", headers=headers).json()
    assert me["next_milestone"]["code"] == "season_hits_20"
    assert me["next_milestone"]["remaining"] == 19

    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t_now, character_ids=[char.id])


def test_spec_9_2_hits_20_moves_from_game_24_to_25_preserving_pin_and_disappears(
    db_session, client, monkeypatch
) -> None:
    """SPEC §9.2：第 24 場前 18 安、第 24 場 2 安、第 25 場 1 安 → 改判第 24 場 1 安後章移至第 25 場且保留置頂。"""
    w = _setup_world(db_session, slug="spec-20h")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    base = date(2026, 4, 2)
    games: list[Game] = []
    bat_lines = []
    # 1–18 場各 1 安（累計 18 安），19–23 場各 0 安（累計仍 18 安）
    for i in range(23):
        g = _make_game(db_session, world=w, game_date=base + timedelta(days=i), code=f"H20-{i+1:02d}")
        bl = make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=(1 if i < 18 else 0)
        )
        games.append(g)
        bat_lines.append(bl)

    g24 = _make_game(db_session, world=w, game_date=base + timedelta(days=23), code="H20-24")
    bl24 = make_batting_stat_line(
        db_session, game=g24, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2
    )
    g25 = _make_game(db_session, world=w, game_date=base + timedelta(days=24), code="H20-25")
    bl25 = make_batting_stat_line(
        db_session, game=g25, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=1
    )

    t1 = _taipei_utc(2026, 5, 1, 12, 0)
    run_worker_once_in_session(db_session, now=t1)

    headers = auth_headers(w["user_a"])
    # 置頂第 24 場
    pin_resp = client.patch(
        f"/api/v1/life/characters/{char.id}/games/{g24.id}", json={"pinned": True}, headers=headers
    )
    assert pin_resp.status_code == 200 and pin_resp.json()["pinned"] is True

    # 確認 20 安章一開始在第 24 場
    b1 = {b["badge_code"]: b for b in client.get(f"/api/v1/life/characters/{char.id}/badges", headers=headers).json()["badges"]}
    assert b1["season_hits_20"]["game_id"] == g24.id
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t1, character_ids=[char.id])

    # 改判第 24 場為 1 安 → 20 安章移到第 25 場，第 24 場置頂保留，舊徽章標記 superseded_at
    bl24.h = 1
    g24.data_version = 2
    db_session.flush()
    t2 = t1 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t2)

    b2 = {b["badge_code"]: b for b in client.get(f"/api/v1/life/characters/{char.id}/badges", headers=headers).json()["badges"]}
    assert b2["season_hits_20"]["game_id"] == g25.id

    all_20h_rows = db_session.execute(
        select(LifeBadge)
        .where(LifeBadge.character_id == char.id, LifeBadge.badge_code == MilestoneCode.SEASON_HITS_20.value)
        .order_by(LifeBadge.id.asc())
    ).scalars().all()
    assert len(all_20h_rows) == 2
    assert all_20h_rows[0].game_id == g24.id and all_20h_rows[0].superseded_at is not None
    assert all_20h_rows[1].game_id == g25.id and all_20h_rows[1].superseded_at is None

    c24_detail = client.get(f"/api/v1/life/characters/{char.id}/games/{g24.id}", headers=headers).json()
    assert c24_detail["pinned"] is True
    assert "season_hits_20" not in c24_detail["badges"]
    c25_detail = client.get(f"/api/v1/life/characters/{char.id}/games/{g25.id}", headers=headers).json()
    assert "season_hits_20" in c25_detail["badges"]
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t2, character_ids=[char.id])

    # 再把第 25 場改判為 0 安（累計剩 19 安）→ 20 安章完全消失
    bl25.h = 0
    g25.data_version = 2
    db_session.flush()
    t3 = t2 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t3)

    b3_body = client.get(f"/api/v1/life/characters/{char.id}/badges", headers=headers).json()
    assert "season_hits_20" not in {b["badge_code"] for b in b3_body["badges"]}
    ms20 = {m["code"]: m for m in b3_body["milestones"]}["season_hits_20"]
    assert ms20["current"] == 19 and ms20["remaining"] == 1 and ms20["achieved"] is False
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t3, character_ids=[char.id])


# ---------------------------------------------------------------------------
# B2. 挑戰推導（§11.4 #1–#9）＋ SPEC §9.2 保送挑戰 ＋ 版本交界 ＋ D02 雙重賽反序
# ---------------------------------------------------------------------------

def test_spec_9_2_walk_challenge_deferred_then_zero_walk_not_achieved_with_version_switch(
    db_session, client, monkeypatch
) -> None:
    """SPEC §9.2：保送挑戰遇缺欄（v1 未開 batting_bb_separate）順延；v2 開啟後遇明確 0 保送（含 1 觸身）結束為未達成且不扣屬性。"""
    w = _setup_world(db_session, slug="spec-walk", capabilities=dict(_ALL_TIME_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    t_v1 = _taipei_utc(2026, 4, 1, 8, 0)
    create_ruleset_version(db_session, w["league"].id, "R1", effective_at=t_v1)

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )

    # 選定 walk（於 G1 開賽前）
    choice = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char.id,
        target_code=ChallengeTarget.WALK.value,
        selected_at=_taipei_utc(2026, 4, 2, 8, 0),
        idempotency_key="walk-k1",
    )
    db_session.add(choice)
    db_session.flush()

    # G1（v1，batting_bb_separate=not_recorded）：即使有 bb=1，缺欄須順延
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 2), start_time=time(10, 0), code="WK-1")
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=2, bb=1, hp=1, h=0
    )
    t1 = _taipei_utc(2026, 4, 2, 18, 0)
    run_worker_once_in_session(db_session, now=t1)

    res1 = db_session.execute(
        select(LifeChallengeResult).where(LifeChallengeResult.choice_id == choice.id)
    ).scalar_one()
    assert res1.status == ChallengeStatus.SELECTED.value
    assert res1.game_id is None

    # v2 於 04-04 00:00 開啟 batting_bb_separate=complete
    t_v2 = _taipei_utc(2026, 4, 4, 0, 0)
    w["settings"].capabilities = {**_ALL_TIME_CAPS, "batting_bb_separate": "complete"}
    db_session.flush()
    create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        effective_at=t_v2,
    )

    # G2（v2）：明確 bb=0, hp=1（觸身球不算保送！）→ 正常結束為 not_achieved，不扣任何屬性
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), start_time=time(10, 0), code="WK-2")
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=2, bb=0, hp=1, h=0
    )
    t2 = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t2)

    db_session.refresh(res1)
    assert res1.status == ChallengeStatus.NOT_ACHIEVED.value
    assert res1.game_id == g2.id
    assert res1.reason_code == "target_not_met"

    # 不扣任何屬性（所有屬性 delta >= 0）
    c2 = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g2.id)
    ).scalar_one()
    for code, after_s in c2.after_attrs.items():
        assert Decimal(after_s) >= Decimal(c2.before_attrs[code])

    # 無任何挑戰章
    ch_badges = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code.like("challenge_%"),
            LifeBadge.superseded_at.is_(None),
        )
    ).scalars().all()
    assert ch_badges == []

    # 卡片 API 呈現當場挑戰未達成
    d2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g2.id}", headers=auth_headers(w["user_a"])).json()
    assert d2["challenge"] == {
        "choice_id": choice.id,
        "target_code": "walk",
        "status": "not_achieved",
        "reason_code": "target_not_met",
    }
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t2, character_ids=[char.id])


def test_challenge_pure_engine_all_nine_rules() -> None:
    """純函式驗證 §11.4 全部 9 條規則：創角前、開賽後、不可信時間／排序、不重發、順延、改選、waiting_previous、略過。"""
    char = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes=_spec_city_attrs(),
        activated_at=_taipei_utc(2026, 4, 5, 12, 0),
    )
    caps_on = LeagueCapabilities.from_mapping(_ALL_TIME_CAPS)
    caps_pilot = LeagueCapabilities()  # 試辦預設：時間開關關閉

    # 規則 1：創角前比賽不補挑戰
    g_pre = _make_agg(game_id=1, game_date=date(2026, 4, 2), start_time=time(10, 0), h=2)
    c_pre = ChallengeChoiceInput(1, ChallengeTarget.HIT, _taipei_utc(2026, 4, 1, 8, 0))
    ev1 = evaluate_challenges(
        character=char,
        choices=[c_pre],
        final_records=[g_pre],
        caps_by_game={1: caps_on},
        current_caps=caps_on,
    )
    assert ev1.results[0].status is ChallengeStatus.SELECTED
    assert ev1.badges == ()

    # 規則 2：開賽後才選（或晚補登）不套用該場，只套用下一場
    g10 = _make_agg(game_id=10, game_date=date(2026, 4, 6), start_time=time(10, 0), h=2)
    g11 = _make_agg(game_id=11, game_date=date(2026, 4, 7), start_time=time(10, 0), h=1)
    c_late = ChallengeChoiceInput(2, ChallengeTarget.HIT, _taipei_utc(2026, 4, 6, 10, 30))  # 晚於 G10 開賽
    ev2 = evaluate_challenges(
        character=char,
        choices=[c_late],
        final_records=[g10, g11],
        caps_by_game={10: caps_on, 11: caps_on},
        current_caps=caps_on,
    )
    assert ev2.results[0].status is ChallengeStatus.ACHIEVED
    assert ev2.results[0].game_id == 11  # 不是 G10！

    # 規則 3a：試辦預設（無可信開賽時間）→ personal_goal_only (unreliable_game_time)
    ev3a = evaluate_challenges(
        character=char,
        choices=[ChallengeChoiceInput(3, ChallengeTarget.HIT, _taipei_utc(2026, 4, 5, 18, 0))],
        final_records=[g10],
        caps_by_game={10: caps_pilot},
        current_caps=caps_pilot,
    )
    assert ev3a.results[0].status is ChallengeStatus.PERSONAL_GOAL_ONLY
    assert ev3a.results[0].reason_code == "unreliable_game_time"
    assert ev3a.badges == ()

    # 規則 3b：雙重賽排序不可靠 → personal_goal_only (unreliable_game_order)
    g_unrel = _make_agg(game_id=12, game_date=date(2026, 4, 6), start_time=None, ordering_reliable=False, h=2)
    ev3b = evaluate_challenges(
        character=char,
        choices=[ChallengeChoiceInput(4, ChallengeTarget.HIT, _taipei_utc(2026, 4, 5, 18, 0))],
        final_records=[g_unrel],
        caps_by_game={12: caps_on},
        current_caps=caps_on,
    )
    assert ev3b.results[0].status is ChallengeStatus.PERSONAL_GOAL_ONLY
    assert ev3b.results[0].reason_code == "unreliable_game_order"

    # 規則 4 & 9：雙重賽兩場皆有安打，單一選擇只在第一場結算並只發一枚挑戰章
    g_dh1 = _make_agg(game_id=20, game_date=date(2026, 4, 8), start_time=time(9, 0), h=1)
    g_dh2 = _make_agg(game_id=21, game_date=date(2026, 4, 8), start_time=time(14, 0), h=2)
    ev4 = evaluate_challenges(
        character=char,
        choices=[ChallengeChoiceInput(5, ChallengeTarget.HIT, _taipei_utc(2026, 4, 7, 20, 0))],
        final_records=[g_dh1, g_dh2],
        caps_by_game={20: caps_on, 21: caps_on},
        current_caps=caps_on,
    )
    assert len(ev4.badges) == 1
    assert ev4.badges[0].game_id == 20 and ev4.badges[0].badge_code == "challenge_hit"

    # 規則 5：投手目標但當場未投球 → 順延至下一場有投球再判定；未知出賽亦順延
    g_nopitch = _make_agg(game_id=30, game_date=date(2026, 4, 9), start_time=time(10, 0), pa=3, h=1, outs=0, bf=0)
    g_unknown = _make_agg(
        game_id=31, game_date=date(2026, 4, 10), start_time=time(10, 0), pa=0, appearance_status=AppearanceStatus.UNKNOWN
    )
    g_pitch = _make_agg(game_id=32, game_date=date(2026, 4, 11), start_time=time(10, 0), pa=0, outs=3, bf=4, p_so=2)
    ev5 = evaluate_challenges(
        character=char,
        choices=[ChallengeChoiceInput(6, ChallengeTarget.STRIKEOUT, _taipei_utc(2026, 4, 8, 20, 0))],
        final_records=[g_nopitch, g_unknown, g_pitch],
        caps_by_game={30: caps_on, 31: caps_on, 32: caps_on},
        current_caps=caps_on,
    )
    assert ev5.results[0].status is ChallengeStatus.ACHIEVED and ev5.results[0].game_id == 32
    assert ev5.badges[0].badge_code == "challenge_strikeout"

    # 規則 6 & 8：順延期間改選取代舊選擇；略過清除進行中挑戰
    c_old = ChallengeChoiceInput(7, ChallengeTarget.STRIKEOUT, _taipei_utc(2026, 4, 8, 20, 0))
    c_new = ChallengeChoiceInput(8, ChallengeTarget.APPEARANCE, _taipei_utc(2026, 4, 9, 18, 0))
    c_skip = ChallengeChoiceInput(9, None, _taipei_utc(2026, 4, 10, 18, 0))
    ev6 = evaluate_challenges(
        character=char,
        choices=[c_old, c_new],
        final_records=[g_nopitch, g_pitch],
        caps_by_game={30: caps_on, 32: caps_on},
        current_caps=caps_on,
    )
    assert ev6.results[0].status is ChallengeStatus.SUPERSEDED and ev6.results[0].reason_code == "replaced_by_new_choice"
    assert ev6.results[1].status is ChallengeStatus.ACHIEVED and ev6.results[1].game_id == 32

    ev8 = evaluate_challenges(
        character=char,
        choices=[c_old, c_skip],
        final_records=[g_nopitch, g_pitch],
        caps_by_game={30: caps_on, 32: caps_on},
        current_caps=caps_on,
    )
    assert ev8.results[0].status is ChallengeStatus.SUPERSEDED and ev8.results[0].reason_code == "skipped_by_player"
    assert ev8.results[1].status is ChallengeStatus.SUPERSEDED and ev8.results[1].reason_code == "skipped"
    assert ev8.badges == ()

    # 規則 7：waiting_previous — scheduled/in_progress/reopened 阻擋；void/cancelled/postponed 不阻擋
    for blocking_status in ("scheduled", "in_progress", "reopened"):
        ev7_block = evaluate_challenges(
            character=char,
            choices=[ChallengeChoiceInput(10, ChallengeTarget.HIT, _taipei_utc(2026, 4, 10, 8, 0))],
            final_records=[_make_agg(game_id=40, game_date=date(2026, 4, 12), start_time=time(14, 0), h=1)],
            caps_by_game={40: caps_on},
            current_caps=caps_on,
            unfinalized_team_games=[
                UnfinalizedTeamGame(
                    game_id=39,
                    game_date=date(2026, 4, 11),
                    start_time=time(10, 0),
                    status=blocking_status,
                    home_team_id=10,
                    away_team_id=20,
                )
            ],
        )
        assert ev7_block.results[0].status is ChallengeStatus.WAITING_PREVIOUS, blocking_status
        assert ev7_block.badges == ()

    for non_blocking_status in ("void", "cancelled", "postponed"):
        ev7_pass = evaluate_challenges(
            character=char,
            choices=[ChallengeChoiceInput(11, ChallengeTarget.HIT, _taipei_utc(2026, 4, 10, 8, 0))],
            final_records=[_make_agg(game_id=40, game_date=date(2026, 4, 12), start_time=time(14, 0), h=1)],
            caps_by_game={40: caps_on},
            current_caps=caps_on,
            unfinalized_team_games=[
                UnfinalizedTeamGame(
                    game_id=39,
                    game_date=date(2026, 4, 11),
                    start_time=time(10, 0),
                    status=non_blocking_status,
                    home_team_id=10,
                    away_team_id=20,
                )
            ],
        )
        assert ev7_pass.results[0].status is ChallengeStatus.ACHIEVED, non_blocking_status
        assert ev7_pass.results[0].game_id == 40


def test_d02_reverse_doubleheader_and_waiting_previous_unblock_on_void_integration(
    db_session, monkeypatch
) -> None:
    """整合測試：D02 同日雙重賽反序定稿只授章一次、且前場從 scheduled 改 void 時自動解除 waiting_previous。"""
    w = _setup_world(db_session, slug="d02-dh", capabilities=dict(_ALL_TIME_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    create_ruleset_version(
        db_session, w["league"].id, "R1", effective_at=_taipei_utc(2026, 4, 1, 0, 0)
    )
    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)

    choice = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char.id,
        target_code=ChallengeTarget.HIT.value,
        selected_at=_taipei_utc(2026, 4, 5, 8, 0),
        idempotency_key="d02-k1",
    )
    db_session.add(choice)
    db_session.flush()

    # 同日雙重賽：G1（10:00）尚未定稿（scheduled），G2（14:00）先定稿且敲安
    g1 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 6), start_time=time(10, 0), code="D02-G1", status="scheduled"
    )
    g2 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 6), start_time=time(14, 0), code="D02-G2", status="final"
    )
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )

    t1 = _taipei_utc(2026, 4, 6, 17, 0)
    run_worker_once_in_session(db_session, now=t1)

    res = db_session.execute(
        select(LifeChallengeResult).where(LifeChallengeResult.choice_id == choice.id)
    ).scalar_one()
    assert res.status == ChallengeStatus.WAITING_PREVIOUS.value
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t1, character_ids=[char.id])

    # 狀況 A：G1 後補定稿且敲安 → 挑戰應改結算在較早的 G1，且全季僅 1 枚挑戰章（D02）
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )
    g1.status = "final"
    g1.data_version = 2
    db_session.flush()
    t2 = t1 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t2)

    db_session.refresh(res)
    assert res.status == ChallengeStatus.ACHIEVED.value and res.game_id == g1.id
    active_ch_badges = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code == "challenge_hit",
            LifeBadge.superseded_at.is_(None),
        )
    ).scalars().all()
    assert len(active_ch_badges) == 1 and active_ch_badges[0].game_id == g1.id
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t2, character_ids=[char.id])

    # 狀況 B：G1 作廢 → 順延並自動在 G2 達成，舊章 superseded、新章在 G2，仍只有 1 枚有效挑戰章
    g1.status = "void"
    db_session.flush()
    t3 = t2 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t3)

    db_session.refresh(res)
    assert res.status == ChallengeStatus.ACHIEVED.value and res.game_id == g2.id
    active_ch_badges_2 = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code == "challenge_hit",
            LifeBadge.superseded_at.is_(None),
        )
    ).scalars().all()
    assert len(active_ch_badges_2) == 1 and active_ch_badges_2[0].game_id == g2.id
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t3, character_ids=[char.id])


# ---------------------------------------------------------------------------
# B3. API（§11.5）、Idempotency-Key、P01 授權、草稿／封存、不遞增 version、503 busy
# ---------------------------------------------------------------------------

def test_api_challenge_badges_idempotency_no_version_bump_and_draft_archived(
    db_session, client, monkeypatch
) -> None:
    """端點契約、Idempotency-Key、不遞增 version／不生工作、草稿與封存行為、no-store。"""
    w = _setup_world(db_session, slug="api-e2e")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    headers = auth_headers(w["user_a"])

    # 1. GET /challenge（試辦預設：personal_goal_only=True，所有目標 can_auto_judge=False）
    r_get = client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers)
    assert r_get.status_code == 200
    assert r_get.headers["cache-control"] == "private, no-store"
    body_get = r_get.json()
    assert body_get["personal_goal_only"] is True
    assert body_get["personal_goal_reason"] == "unreliable_game_time"
    assert body_get["current"] is None
    assert len(body_get["available_targets"]) == 5
    assert all(not t["can_auto_judge"] for t in body_get["available_targets"])

    # 2. PUT /challenge 缺 Idempotency-Key -> 422；超長 -> 422
    r_no_idem = client.put(
        f"/api/v1/life/characters/{char.id}/challenge", json={"target_code": "hit"}, headers=headers
    )
    assert r_no_idem.status_code == 422 and r_no_idem.json()["code"] == "idempotency_key_required"
    assert r_no_idem.headers["cache-control"] == "private, no-store"

    r_long_idem = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "hit"},
        headers={**headers, "Idempotency-Key": "x" * 129},
    )
    assert r_long_idem.status_code == 422 and r_long_idem.json()["code"] == "invalid_idempotency_key"

    # 3. PUT /challenge 成功建立，不遞增 character.version、不建立 LifeJob
    orig_ver = char.version
    jobs_before = db_session.execute(select(func.count(LifeJob.id))).scalar_one()
    r_put = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "hit"},
        headers={**headers, "Idempotency-Key": "idem-1"},
    )
    assert r_put.status_code == 200, r_put.text
    put_body = r_put.json()
    assert put_body["target_code"] == "hit"
    assert put_body["status"] == "personal_goal_only"
    assert put_body["effective_after"] == put_body["selected_at"]

    db_session.refresh(char)
    assert char.version == orig_ver
    assert db_session.execute(select(func.count(LifeJob.id))).scalar_one() == jobs_before

    # 4. 同 Idempotency-Key 同內容重送 -> 回同一筆不新增；同 key 不同內容 -> 409 idempotency_conflict
    r_replay = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "hit"},
        headers={**headers, "Idempotency-Key": "idem-1"},
    )
    assert r_replay.status_code == 200
    assert r_replay.json()["choice_id"] == put_body["choice_id"]

    r_conflict = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "walk"},
        headers={**headers, "Idempotency-Key": "idem-1"},
    )
    assert r_conflict.status_code == 409 and r_conflict.json()["code"] == "idempotency_conflict"

    # 5. GET /me 帶出 active_challenge 與 next_milestone
    r_me = client.get("/api/v1/life/me", headers=headers)
    assert r_me.status_code == 200
    me_body = r_me.json()
    assert me_body["active_challenge"]["choice_id"] == put_body["choice_id"]
    assert me_body["active_challenge"]["target_code"] == "hit"
    assert me_body["next_milestone"]["code"] == "season_first_hit"

    # 6. 略過挑戰（target_code=null）→ current 變 None，/me.active_challenge 變 None
    r_skip = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": None},
        headers={**headers, "Idempotency-Key": "idem-skip"},
    )
    assert r_skip.status_code == 200
    assert r_skip.json()["target_code"] is None and r_skip.json()["status"] == "superseded"
    assert client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).json()["current"] is None
    assert client.get("/api/v1/life/me", headers=headers).json()["active_challenge"] is None

    # 7. 草稿角色：GET 200 空、PUT 409 character_not_active
    draft_char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_b"].id, status="draft"
    )
    headers_b = auth_headers(w["user_b"])
    assert client.get(f"/api/v1/life/characters/{draft_char.id}/challenge", headers=headers_b).json()["current"] is None
    assert client.get(f"/api/v1/life/characters/{draft_char.id}/badges", headers=headers_b).json()["milestones"] == []
    r_draft_put = client.put(
        f"/api/v1/life/characters/{draft_char.id}/challenge",
        json={"target_code": "hit"},
        headers={**headers_b, "Idempotency-Key": "draft-k"},
    )
    assert r_draft_put.status_code == 409 and r_draft_put.json()["code"] == "character_not_active"

    # 8. 封存角色：GET 200 唯讀、PUT 409 character_archived
    char.status = "archived"
    db_session.flush()
    assert client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).status_code == 200
    assert client.get(f"/api/v1/life/characters/{char.id}/badges", headers=headers).status_code == 200
    r_arch_put = client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "hit"},
        headers={**headers, "Idempotency-Key": "arch-k"},
    )
    assert r_arch_put.status_code == 409 and r_arch_put.json()["code"] == "character_archived"


def test_api_p01_auth_matrix_and_cross_league_isolation(db_session, client, monkeypatch) -> None:
    """P01 授權與跨聯盟隔離：未登入 401、super_admin 403、他人／管理員／跨聯盟／開關關閉一律同一 404。"""
    wa = _setup_world(db_session, slug="p01-a")
    wb = _setup_world(db_session, slug="p01-b")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wa["league"].id, wb["league"].id])

    char_a = _make_character(db_session, league_id=wa["league"].id, season_id=wa["season"].id, player_id=wa["player_a"].id)
    sa = make_user(db_session, email="sa-bl13@bl13.invalid", role="super_admin", league_id=None)

    endpoints = [
        ("get", f"/api/v1/life/characters/{char_a.id}/challenge", {}),
        ("put", f"/api/v1/life/characters/{char_a.id}/challenge", {"json": {"target_code": "hit"}, "headers": {"Idempotency-Key": "k1"}}),
        ("get", f"/api/v1/life/characters/{char_a.id}/badges", {}),
    ]

    for method, url, extra in endpoints:
        # 401 未登入
        assert getattr(client, method)(url, **extra).status_code == 401
        # 403 super_admin
        hdr_sa = {**extra.get("headers", {}), **auth_headers(sa)}
        assert getattr(client, method)(url, **{**extra, "headers": hdr_sa}).status_code == 403
        # 404 同聯盟他人、同聯盟管理員、跨聯盟使用者、不存在的 id
        for other_user in (wa["user_b"], wa["admin"], wb["user_a"]):
            hdr = {**extra.get("headers", {}), **auth_headers(other_user)}
            resp = getattr(client, method)(url, **{**extra, "headers": hdr})
            assert resp.status_code == 404, (method, url, other_user.email, resp.text)
            assert resp.headers["cache-control"] == "private, no-store"

    # 三層開關任一層關閉皆 404
    wa["settings"].enabled = False
    db_session.flush()
    assert client.get(f"/api/v1/life/characters/{char_a.id}/challenge", headers=auth_headers(wa["user_a"])).status_code == 404
    assert client.get(f"/api/v1/life/characters/{char_a.id}/badges", headers=auth_headers(wa["user_a"])).status_code == 404


def _cleanup_bl13_league(db_engine, league_id: int) -> None:
    tables = [
        "life_season_summaries",
        "life_season_closures",
        "life_badges",
        "life_challenge_results",
        "life_challenge_choices",
        "life_game_results",
        "life_events",
        "life_character_state",
        "life_batches",
        "life_game_sources",
        "life_jobs",
        "life_audit",
        "life_characters",
        "life_rulesets",
        "life_league_settings",
        "batting_lines",
        "pitching_lines",
        "game_lineups",
        "game_innings",
        "games",
        "season_rosters",
        "players",
        "teams",
        "seasons",
        "league_memberships",
        "users",
    ]
    with db_engine.begin() as conn:
        for tbl in tables:
            conn.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": league_id})
        conn.execute(text("DELETE FROM leagues WHERE id = :lid"), {"lid": league_id})


def test_api_put_challenge_lock_timeout_returns_503_busy(db_engine, client, monkeypatch) -> None:
    """等鎖逾時（55P03）回 503 busy + Retry-After + Cache-Control: private, no-store。"""
    SessionLocal = sessionmaker(bind=db_engine, future=True)
    with SessionLocal() as s:
        w = _setup_world(s, slug="lock-503")
        char = _make_character(s, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
        league_id, char_id, user_a = w["league"].id, char.id, w["user_a"]
        s.commit()
        headers = {**auth_headers(user_a), "Idempotency-Key": "lock-k1"}

    try:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[league_id])
        monkeypatch.setattr(life_cards, "_API_LOCK_TIMEOUT_MS", 120)

        # 第二條獨立連線持有該角色列鎖（附 statement_timeout 防止卡死）
        with SessionLocal() as locker:
            locker.execute(text("SET LOCAL statement_timeout = '5000ms'"))
            locker.execute(
                select(LifeCharacter).where(LifeCharacter.id == char_id).with_for_update()
            ).scalar_one()
            try:
                resp = client.put(
                    f"/api/v1/life/characters/{char_id}/challenge",
                    json={"target_code": "hit"},
                    headers=headers,
                )
                assert resp.status_code == 503, resp.text
                assert resp.json()["code"] == "busy"
                assert "retry-after" in {k.lower() for k in resp.headers}
                assert resp.headers["cache-control"] == "private, no-store"
            finally:
                locker.rollback()
    finally:
        _cleanup_bl13_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# B4. 多連線並發：雙裝置選挑戰、玩家選挑戰與重播並發、雙 worker 並發
# ---------------------------------------------------------------------------

def test_concurrency_two_devices_and_player_vs_worker_replay(db_engine, monkeypatch) -> None:
    """多連線實測（皆設 lock_timeout 與 statement_timeout）：雙裝置並發選挑戰、玩家與重播並發、雙 worker 並發。"""
    SessionLocal = sessionmaker(bind=db_engine, future=True)

    with SessionLocal() as s:
        w = _setup_world(s, slug="conc-bl13", capabilities=dict(_ALL_TIME_CAPS))
        create_ruleset_version(
            s, w["league"].id, "R1", effective_at=_taipei_utc(2026, 4, 1, 0, 0)
        )
        char = _make_character(s, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
        g1 = _make_game(s, world=w, game_date=date(2026, 4, 10), start_time=time(14, 0), code="CONC-1")
        make_batting_stat_line(
            s, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
        )
        league_id, char_id, g1_id = w["league"].id, char.id, g1.id
        s.commit()

    try:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[league_id])

        # 1. 雙裝置並發寫入挑戰（不同 Idempotency-Key，皆走角色 FOR UPDATE 串行）
        barrier_dev = threading.Barrier(2, timeout=10)
        dev_errors: list[Exception] = []

        def _device_pick(target: str, key: str, ts: datetime) -> None:
            try:
                with SessionLocal() as s:
                    s.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                    s.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                    barrier_dev.wait()
                    s.execute(select(LifeCharacter).where(LifeCharacter.id == char_id).with_for_update()).scalar_one()
                    s.add(
                        LifeChallengeChoice(
                            league_id=league_id,
                            character_id=char_id,
                            target_code=target,
                            selected_at=ts,
                            idempotency_key=key,
                        )
                    )
                    s.commit()
            except Exception as exc:
                dev_errors.append(exc)

        th1 = threading.Thread(target=_device_pick, args=("plate_appearance", "dev-1", _taipei_utc(2026, 4, 9, 9, 0)))
        th2 = threading.Thread(target=_device_pick, args=("hit", "dev-2", _taipei_utc(2026, 4, 9, 10, 0)))
        th1.start()
        th2.start()
        th1.join(timeout=15)
        th2.join(timeout=15)
        assert not dev_errors, dev_errors

        # 2. 玩家新增挑戰與 worker 重播並發（透過 before_commit_hook 製造「計算完、提交前有新選擇」→ 放棄並重排）
        injected = {"done": False}
        hook_errors: list[Exception] = []

        def _inject_choice_before_commit(_sess, _job) -> None:
            if injected["done"]:
                return
            injected["done"] = True
            try:
                with SessionLocal() as s2:
                    s2.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                    s2.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                    s2.add(
                        LifeChallengeChoice(
                            league_id=league_id,
                            character_id=char_id,
                            target_code="appearance",
                            selected_at=_taipei_utc(2026, 4, 9, 11, 0),
                            idempotency_key="dev-race-3",
                        )
                    )
                    s2.commit()
            except Exception as exc:
                hook_errors.append(exc)

        t_run = _taipei_utc(2026, 4, 10, 18, 0)
        # 兩條 worker 同時執行：第一個遇到 hook 注入新選擇而放棄並重排，下一輪完成收斂
        @contextmanager
        def _factory():
            s = SessionLocal()
            try:
                s.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                s.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                yield s
            finally:
                s.close()

        # 先跑一輪注入並發選擇
        with _factory() as s:
            life_settlement.scan_pending_work(s, now=t_run)
            s.commit()
        with _factory() as s:
            claimed = life_settlement.claim_next_job(s, now=t_run)
            assert claimed is not None
            s.commit()
            res_exec = life_settlement.execute_claimed_job(
                s,
                claimed,
                now=t_run,
                before_commit_hook=_inject_choice_before_commit,
            )
            s.commit()
        assert not hook_errors, hook_errors
        assert res_exec.outcome == "discarded_stale" and res_exec.batches_discarded == 1

        # 3. 兩個獨立 worker 同時跑 run_worker_once，無例外且收斂到最新選擇 appearance
        barrier_w = threading.Barrier(2, timeout=10)
        w_errors: list[Exception] = []

        def _worker_thread(_wid: str) -> None:
            try:
                barrier_w.wait()
                run_worker_once(
                    SessionLocal,
                    now=t_run + timedelta(seconds=5),
                    max_jobs=10,
                    lock_timeout_ms=5000,
                )
            except Exception as exc:
                w_errors.append(exc)

        tw1 = threading.Thread(target=_worker_thread, args=("w-a",))
        tw2 = threading.Thread(target=_worker_thread, args=("w-b",))
        tw1.start()
        tw2.start()
        tw1.join(timeout=20)
        tw2.join(timeout=20)
        assert not w_errors, w_errors

        with SessionLocal() as s:
            # 應收斂於最後一筆 dev-race-3（appearance）達成，且只有一枚有效挑戰章
            c3 = s.execute(
                select(LifeChallengeChoice).where(
                    LifeChallengeChoice.character_id == char_id,
                    LifeChallengeChoice.idempotency_key == "dev-race-3",
                )
            ).scalar_one()
            r3 = s.execute(select(LifeChallengeResult).where(LifeChallengeResult.choice_id == c3.id)).scalar_one()
            assert r3.status == ChallengeStatus.ACHIEVED.value and r3.game_id == g1_id

            active_ch_badges = s.execute(
                select(LifeBadge).where(
                    LifeBadge.character_id == char_id,
                    LifeBadge.badge_code.like("challenge_%"),
                    LifeBadge.superseded_at.is_(None),
                )
            ).scalars().all()
            assert len(active_ch_badges) == 1 and active_ch_badges[0].badge_code == "challenge_appearance"
    finally:
        _cleanup_bl13_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# B5. BL13a 補充：同場重寫沿用 awarded_at、waiting_game（僅本人球隊）與 last_result
# ---------------------------------------------------------------------------

def test_badge_same_game_rewrite_preserves_awarded_at_and_move_updates_it(
    db_session, monkeypatch
) -> None:
    """細節 3：達標場次未變而僅 data_version 遞增重寫時沿用原 awarded_at；徽章移至他場時更新為新時間。"""
    w = _setup_world(db_session, slug="badge-awarded")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 10), code="AW-2")
    bl2 = make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )

    t1 = _taipei_utc(2026, 4, 10, 18, 0)
    run_worker_once_in_session(db_session, now=t1)

    b1 = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code == MilestoneCode.SEASON_FIRST_HIT.value,
            LifeBadge.superseded_at.is_(None),
        )
    ).scalar_one()
    assert b1.game_id == g2.id and b1.data_version == 1 and b1.awarded_at == t1

    # 同場改判（1 安 → 2 安，data_version=2）：所在場次不變，重寫列必須沿用原 awarded_at == t1
    bl2.h = 2
    g2.data_version = 2
    db_session.flush()
    t2 = t1 + timedelta(hours=3)
    run_worker_once_in_session(db_session, now=t2)

    b2 = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code == MilestoneCode.SEASON_FIRST_HIT.value,
            LifeBadge.superseded_at.is_(None),
        )
    ).scalar_one()
    assert b2.id != b1.id
    assert b2.game_id == g2.id and b2.data_version == 2
    assert b2.awarded_at == t1  # 沿用原獲得時間，不跳動為 t2

    # 補登較早的 g1（1 安）：徽章移至 g1，awarded_at 更新為 t3
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="AW-1")
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )
    t3 = t1 + timedelta(hours=6)
    run_worker_once_in_session(db_session, now=t3)

    b3 = db_session.execute(
        select(LifeBadge).where(
            LifeBadge.character_id == char.id,
            LifeBadge.badge_code == MilestoneCode.SEASON_FIRST_HIT.value,
            LifeBadge.superseded_at.is_(None),
        )
    ).scalar_one()
    assert b3.game_id == g1.id and b3.awarded_at == t3


def test_challenge_waiting_game_and_last_result_and_team_isolation(
    db_session, client, monkeypatch
) -> None:
    """獨立判斷 a #1 & #2：waiting_game 僅顯示本人所屬球隊的較早未定稿比賽；last_result 回最近已結算結果。"""
    w = _setup_world(db_session, slug="wait-last", capabilities=dict(_ALL_TIME_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    create_ruleset_version(
        db_session, w["league"].id, "R1", effective_at=_taipei_utc(2026, 4, 1, 0, 0)
    )
    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)

    # 建立另外兩支與本人無關的球隊，以及更早的未定稿比賽，確認 waiting_game 絕不會洩漏他隊比賽
    other_c = Team(league_id=w["league"].id, name="合成他隊丙", status="active")
    other_d = Team(league_id=w["league"].id, name="合成他隊丁", status="active")
    db_session.add_all([other_c, other_d])
    db_session.flush()
    g_other = Game(
        league_id=w["league"].id,
        season_id=w["season"].id,
        code="WL-OTHER",
        game_date=date(2026, 4, 6),
        start_time=time(8, 0),
        home_team_id=other_c.id,
        away_team_id=other_d.id,
        status="scheduled",
        data_version=1,
    )
    db_session.add(g_other)
    db_session.flush()

    c1 = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char.id,
        target_code=ChallengeTarget.HIT.value,
        selected_at=_taipei_utc(2026, 4, 5, 8, 0),
        idempotency_key="wl-k1",
    )
    db_session.add(c1)
    db_session.flush()

    # 本人所屬球隊（合成紅隊）較早的未定稿比賽 g1（10:00 對 合成藍隊），與較晚已定稿的 g2（14:00）
    g1 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 6), start_time=time(10, 0), code="WL-G1", status="scheduled"
    )
    g2 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 6), start_time=time(14, 0), code="WL-G2", status="final"
    )
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )

    t1 = _taipei_utc(2026, 4, 6, 17, 0)
    run_worker_once_in_session(db_session, now=t1)

    headers = auth_headers(w["user_a"])
    expected_waiting = {
        "game_id": g1.id,
        "game_date": "2026-04-06",
        "opponent": "合成藍隊",
    }

    # 1. waiting_previous 狀態：GET challenge.current.waiting_game 與 /me.active_challenge.waiting_game 皆為 g1，絕非 g_other
    ch_body = client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).json()
    assert ch_body["current"]["status"] == "waiting_previous"
    assert ch_body["current"]["waiting_game"] == expected_waiting
    assert ch_body["last_result"] is None

    me_body = client.get("/api/v1/life/me", headers=headers).json()
    assert me_body["active_challenge"]["status"] == "waiting_previous"
    assert me_body["active_challenge"]["waiting_game"] == expected_waiting

    # 2. g1 定稿且敲安 → c1 結算為 achieved；GET challenge 呈現 last_result = c1，current = None
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )
    g1.status = "final"
    g1.data_version = 2
    db_session.flush()
    t2 = t1 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t2)

    ch_body_2 = client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).json()
    assert ch_body_2["current"] is None
    assert ch_body_2["last_result"] is not None
    assert ch_body_2["last_result"]["choice_id"] == c1.id
    assert ch_body_2["last_result"]["status"] == "achieved"
    assert ch_body_2["last_result"]["game_id"] == g1.id
    assert ch_body_2["last_result"]["game_date"] == "2026-04-06"

    # 3. 玩家改選新挑戰 c2 再改選 c3（c2 成為 superseded，c3 為 selected）：
    #    非 waiting_previous 時 waiting_game 必為 null；last_result 仍指向最近已結算的 c1（略過 superseded）
    assert client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "plate_appearance"},
        headers={**headers, "Idempotency-Key": "wl-k2"},
    ).status_code == 200
    assert client.put(
        f"/api/v1/life/characters/{char.id}/challenge",
        json={"target_code": "appearance"},
        headers={**headers, "Idempotency-Key": "wl-k3"},
    ).status_code == 200

    ch_body_3 = client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).json()
    assert ch_body_3["current"]["status"] == "selected"
    assert ch_body_3["current"]["waiting_game"] is None
    assert ch_body_3["last_result"]["choice_id"] == c1.id
    assert ch_body_3["last_result"]["status"] == "achieved"

    me_body_3 = client.get("/api/v1/life/me", headers=headers).json()
    assert me_body_3["active_challenge"]["status"] == "selected"
    assert me_body_3["active_challenge"]["waiting_game"] is None

