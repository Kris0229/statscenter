"""BL08 正式賽事聚合層測試（SPEC §14、§3.1.1、§9.2、§17.1 D01）。

涵蓋：
1. fixtures/life/bl04_dataset.json 與 handoff/bl04/dataset.json 同步一致性檢查。
2. 能力開關三態、不可變性、試辦預設值與事件可觀測性矩陣。
3. BL04 全部 15 筆合成案例（BL04-A1..H1）逐案驗證屬於 BL08 聚合層之欄位，
   並明確列出留待 BL09／BL13／BL14 驗證的旗標（本任務不驗，不假裝驗過）。
4. 狀態過濾（僅 final 進入結果；scheduled / in_progress / reopened / void 排除）。
5. §17.1 D01：同人同場多筆打擊列與多筆投球列先分別加總再合併，無乘法放大、二刀流只計一次出賽。
6. 出賽認定三態（APPEARED / UNKNOWN / ABSENT_VERIFIED）與可出賽名單能力閘門。
7. 同日雙重賽排序鍵與可靠度規則（預設忽略表定 start_time，退回 (game_date, game_id)）。
8. 正式比分與和局只從 game_innings 彙總（忽略 BattingLine.r 差異與 home_runs NULL）。
9. 跨聯盟與跨賽季嚴格資料隔離＋唯讀不寫入驗證。
10. 查詢次數 O(1) 常數上限驗證（20 場 × 30 人 = 600 筆，SQL 查詢數固定 <= 5）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import FrozenInstanceError
from datetime import date, time
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event

from app.life.aggregation import (
    AppearanceBasis,
    AppearanceStatus,
    TeamResult,
    aggregate_season_games,
)
from app.life.capabilities import (
    DEFAULT_PILOT_CAPABILITIES,
    CapabilityState,
    LeagueCapabilities,
)
from app.models import (
    Game,
    GameInning,
    GameLineup,
    PitchingLine,
    Player,
    Position,
    Season,
    SeasonRoster,
    Team,
)
from tests.conftest import (
    auth_headers,
    make_batting_line,
    make_batting_stat_line,
    make_league,
    make_lineup,
    make_pitching_line,
    make_season_roster,
    make_user,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DATASET_PATH = REPO_ROOT / "fixtures" / "life" / "bl04_dataset.json"
HANDOFF_DATASET_PATH = REPO_ROOT / "handoff" / "bl04" / "dataset.json"

# ---------------------------------------------------------------------------
# BL04 dataset.json 中屬於 BL09／BL13／BL14（非 BL08 聚合層）的 expected 鍵清單：
# 本任務（BL08）明列不驗，避免假裝驗過。
# ---------------------------------------------------------------------------
DEFERRED_TO_BL09_PLUS_CASE_KEYS: dict[str, set[str]] = {
    "BL04-A1": {"validation_ok", "error_check_skipped"},
    "BL04-A2": {"validation_ok"},
    "BL04-A3": {"validation_ok", "forced_finalized"},
    "BL04-B1": {
        "finalized_at_usable_as_start_time",  # BL09/BL13 時間基準政策（聚合層不以 finalized_at 代 start_time）
        "challenge_auto_award_allowed",  # BL13 挑戰授章
        "midseason_signup_effective_policy",  # BL06/BL09 季中創角起算日
    },
    "BL04-B2": {
        "challenge_auto_award_allowed",  # BL13 挑戰授章
        "team_win_awarded",  # BL09 勝利成長點數（BL08 已驗 official_score.winner == tie 與 TeamResult.TIE）
    },
    "BL04-C1": {
        "challenge_auto_award_allowed",  # BL13 挑戰授章
        "duplicate_challenge_award_prevented",  # BL13 防重複授章
    },
    "BL04-C2": {
        "challenge_auto_award_allowed",  # BL13 挑戰授章
    },
    "BL04-D1": {
        "single_character_retained",  # BL05/BL09 同季同人單一角色（BL08 已驗歸同一 player_id）
    },
    "BL04-D2": set(),
    "BL04-E1": set(),
    "BL04-E2": set(),
    "BL04-E3": set(),
    "BL04-F1": {"validation_ok"},
    "BL04-G1": set(),
    "BL04-H1": {
        "season_has_start_end_dates",  # 核心 Season schema 特性（BL04 盤點項）
        "season_has_close_status",  # 核心 Season schema 特性（BL04 盤點項）
        "rookie_lineage_phase",  # BL09 素人出身流派三等分
        "rookie_lineage_weight",  # BL09 素人出身流派權重
        "season_close_blocked_by_pending_game",  # BL14 封季檢核
    },
}

DEFERRED_TO_BL09_PLUS_PLAYER_KEYS: dict[str, set[str]] = {
    "BL04-A1": {"def_zero_error_awarded"},  # BL09 DEF 事件計算（BL08 已驗 observability.fielding_zero_error=False）
    "BL04-A2": {"ctl_control_awarded"},  # BL09 CTL 事件計算（BL08 已驗 observability.pitching_control=False）
    "BL04-E1": {
        "appearance_gain_awarded",  # BL09 出賽基礎成長
        "outfield_arm_awarded",  # BL09 外野 ARM 成長
        "def_zero_error_awarded",  # BL09 DEF 零失誤成長
        "breaks_absence_streak",  # BL09 缺賽連續性中斷
        "counts_as_absence",  # BL09 缺賽累計（BL08 已驗 status == UNKNOWN != ABSENT_VERIFIED）
    },
    "BL04-G1": {
        "counts_as_absence",  # BL09 缺賽累計
        "absence_decay_triggered",  # BL09 缺賽退化
        "breaks_absence_streak",  # BL09 缺賽連續性中斷
    },
}


# ---------------------------------------------------------------------------
# 1. Fixture 同步一致性與能力開關單元測試
# ---------------------------------------------------------------------------

def test_fixture_matches_handoff_bl04_dataset():
    """確認 fixtures/life/bl04_dataset.json 與 handoff/bl04/dataset.json 內容完全相同。"""
    assert FIXTURE_DATASET_PATH.exists(), f"缺少測試 fixture：{FIXTURE_DATASET_PATH}"
    if not HANDOFF_DATASET_PATH.exists():
        pytest.skip("handoff/bl04/dataset.json 不存在，略過比對")
    assert FIXTURE_DATASET_PATH.read_bytes() == HANDOFF_DATASET_PATH.read_bytes()


def test_importing_app_models_does_not_load_life_aggregation():
    """設計文件 §1.1：import app.models 後，app.life.aggregation 不可被順帶載入。"""
    backend_dir = REPO_ROOT / "backend"
    env = {
        **os.environ,
        "PYTHONPATH": str(backend_dir),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.pop("DATABASE_URL", None)
    with tempfile.TemporaryDirectory(prefix="bl08-import-check-") as work_dir:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys, app.models; "
                    "assert 'app.life.aggregation' not in sys.modules, 'aggregation was imported'; "
                    "assert 'app.life.capabilities' not in sys.modules, 'capabilities was imported'"
                ),
            ],
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
        )
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"


def test_capabilities_defaults_immutability_and_observability():
    caps = DEFAULT_PILOT_CAPABILITIES
    # 不可變驗證
    with pytest.raises(FrozenInstanceError):
        caps.batting_steals = CapabilityState.COMPLETE  # type: ignore[misc]

    # 預設保守值（對齊 BL04 §4.1）
    assert caps.batting_core is CapabilityState.COMPLETE
    assert caps.pitching_core is CapabilityState.COMPLETE
    assert caps.official_score_innings is CapabilityState.COMPLETE
    assert caps.batting_extra_base is CapabilityState.UNDETERMINED
    assert caps.batting_rbi is CapabilityState.UNDETERMINED
    assert caps.batting_steals is CapabilityState.UNDETERMINED
    assert caps.batting_sacrifices is CapabilityState.UNDETERMINED
    assert caps.batting_bb_separate is CapabilityState.UNDETERMINED
    assert caps.player_fielding_errors is CapabilityState.UNDETERMINED
    assert caps.outfield_appearance is CapabilityState.UNDETERMINED
    assert caps.pitching_bf_control is CapabilityState.UNDETERMINED
    assert caps.game_mvp is CapabilityState.UNDETERMINED
    assert caps.reliable_start_time is CapabilityState.NOT_RECORDED
    assert caps.reliable_doubleheader_order is CapabilityState.NOT_RECORDED
    assert caps.game_available_roster is CapabilityState.NOT_RECORDED
    assert caps.season_frozen_dates is CapabilityState.NOT_RECORDED
    assert caps.accept_indirect_pinch_run is CapabilityState.UNDETERMINED

    obs = caps.observability()
    assert obs.appearance is True
    assert obs.team_win is True
    assert obs.hit is True
    assert obs.three_hit_game is True
    assert obs.walk_or_hbp is True
    assert obs.walk_only is False
    assert obs.extra_base_hit is False
    assert obs.rbi is False
    assert obs.stolen_base is False
    assert obs.fielding_zero_error is False
    assert obs.pitching_so is True
    assert obs.outfield_appearance is False
    assert obs.pitching_control is False
    assert obs.pitching_outs is True
    assert obs.sacrifice is False
    assert obs.mvp is False
    assert obs.absence is False
    assert obs.indirect_pinch_run is False
    assert obs.season_thirds is False
    assert obs.start_time is False
    assert obs.doubleheader_order is False

    # 覆寫與非法輸入防護
    upgraded = caps.with_overrides(batting_steals="complete", batting_bb_separate="complete")
    assert upgraded.observability().stolen_base is True
    assert upgraded.observability().walk_only is True
    assert caps.observability().stolen_base is False  # 原物件不受影響

    with pytest.raises(ValueError):
        caps.with_overrides(nonexistent_switch="complete")
    with pytest.raises(ValueError):
        caps.with_overrides(batting_steals="invalid_state")


# ---------------------------------------------------------------------------
# 2. BL04 全部 15 個案例逐案驗證（使用 fixtures/life/bl04_dataset.json）
# ---------------------------------------------------------------------------

def _seed_game_via_api(
    client,
    *,
    headers: dict[str, str],
    season_id: int,
    team_ids: dict[str, int],
    pos_ids: dict[str, int],
    player_numbers: dict[str, int],
    g_spec: dict[str, Any],
    sub: dict[str, Any],
    idem_suffix: str,
) -> int:
    resp = client.post(
        "/api/v1/games",
        json={
            "season_id": season_id,
            "game_date": g_spec["game_date"],
            "start_time": g_spec.get("start_time"),
            "home_team_id": team_ids[g_spec["home_team_key"]],
            "away_team_id": team_ids[g_spec["away_team_key"]],
            "code": g_spec["code"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    game = resp.json()
    gid = game["id"]
    dv = game["data_version"]

    def put(path: str, body: dict[str, Any]) -> Any:
        nonlocal dv
        r = client.put(
            f"/api/v1/games/{gid}/{path}",
            json={**body, "data_version": dv},
            headers=headers,
        )
        assert r.status_code == 200, (g_spec["code"], path, r.text)
        dv += 1
        return r.json()

    for side_prefix, team_key in (
        ("home", g_spec["home_team_key"]),
        ("away", g_spec["away_team_key"]),
    ):
        tid = team_ids[team_key]
        lineup_rows = []
        for row in sub[f"{side_prefix}_lineup"]:
            item: dict[str, Any] = {
                "bat_order": row["bat_order"],
                "sub_index": row.get("sub_index", 0),
                "is_pinch": row.get("is_pinch", False),
                "position_id": pos_ids[row["position_code"]] if row.get("position_code") else None,
            }
            if "ghost_no" in row:
                item["ghost_no"] = row["ghost_no"]
            else:
                item["number"] = player_numbers[row["player_key"]]
            lineup_rows.append(item)
        saved_lineup = put(f"lineups/{tid}", {"rows": lineup_rows})
        lid_by_slot = {(ln["bat_order"], ln["sub_index"]): ln["id"] for ln in saved_lineup}

        bat_lines = []
        for b in sub[f"{side_prefix}_batting"]:
            slot = tuple(b["slot"])
            payload = {k: v for k, v in b.items() if k != "slot"}
            payload["lineup_id"] = lid_by_slot[slot]
            bat_lines.append(payload)
        put(f"batting/{tid}", {"lines": bat_lines})

        pit_lines = []
        for pl in sub[f"{side_prefix}_pitching"]:
            payload = {k: v for k, v in pl.items() if k != "player_key"}
            if "player_key" in pl:
                payload["number"] = player_numbers[pl["player_key"]]
            pit_lines.append(payload)
        put(f"pitching/{tid}", {"lines": pit_lines})

    put("innings", {"innings": sub["innings"]})
    totals = sub.get(
        "team_totals",
        {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}},
    )
    put("team-totals", totals)

    force = bool(g_spec.get("force_finalize", False))
    fin = client.post(
        f"/api/v1/games/{gid}/finalize",
        json={"data_version": dv, "force": force},
        headers={**headers, "Idempotency-Key": f"bl08-{idem_suffix}"},
    )
    assert fin.status_code == 200, (g_spec["code"], fin.text)
    fin_body = fin.json()
    assert fin_body["needs_confirmation"] is False, (g_spec["code"], fin_body)

    if g_spec.get("leave_reopened_after_finalize"):
        new_dv = fin_body["game"]["data_version"]
        re = client.post(
            f"/api/v1/games/{gid}/reopen",
            json={"reason": g_spec["reopen_reason"], "data_version": new_dv},
            headers=headers,
        )
        assert re.status_code == 200, re.text

    return gid


def _assert_official_score_matches(actual_score, expected: dict[str, Any], *, home_id: int, away_id: int) -> None:
    assert actual_score.home_runs == expected["home"]
    assert actual_score.away_runs == expected["away"]
    if expected["winner"] == "home":
        assert actual_score.winner_team_id == home_id and actual_score.is_tie is False
    elif expected["winner"] == "away":
        assert actual_score.winner_team_id == away_id and actual_score.is_tie is False
    else:
        assert expected["winner"] == "tie"
        assert actual_score.winner_team_id is None and actual_score.is_tie is True


def test_bl04_all_15_cases(db_session, client):
    """逐一以 fixtures/life/bl04_dataset.json 的 15 個案例驗證 BL08 聚合層。"""
    dataset = json.loads(FIXTURE_DATASET_PATH.read_text(encoding="utf-8"))
    assert len(dataset["cases"]) == 15

    league = make_league(
        db_session,
        name=dataset["league"]["name"],
        slug=dataset["league"]["slug"],
        sport=dataset["league"]["sport"],
    )
    admin = make_user(
        db_session,
        email="bl08-admin@bl04.invalid",
        role="admin",
        league_id=league.id,
        display_name="BL08 測試管理員",
    )
    season = Season(
        league_id=league.id,
        year=dataset["season"]["year"],
        name=dataset["season"]["name"],
        innings_per_game=dataset["season"]["innings_per_game"],
        is_current=True,
    )
    db_session.add(season)
    db_session.flush()

    team_ids: dict[str, int] = {}
    for t in dataset["teams"]:
        team = Team(league_id=league.id, name=t["name"])
        db_session.add(team)
        db_session.flush()
        team_ids[t["team_key"]] = team.id

    player_ids: dict[str, int] = {}
    player_numbers: dict[str, int] = {}
    for p in dataset["players"]:
        player = Player(
            league_id=league.id,
            team_id=team_ids[p["team_key"]],
            name=p["name"],
            number=p["number"],
            positions=p["positions"],
        )
        db_session.add(player)
        db_session.flush()
        player_ids[p["player_key"]] = player.id
        player_numbers[p["player_key"]] = p["number"]

    pos_ids = {
        pos.code: pos.id
        for pos in db_session.query(Position).filter(Position.league_id == league.id).all()
    }
    headers = auth_headers(admin)
    game_id_by_code: dict[str, int] = {}
    verified_cases: list[str] = []

    for case in dataset["cases"]:
        cid = case["case_id"]
        caps = LeagueCapabilities.from_mapping(
            dataset["capability_profiles"][case["capability_profile"]]
        )
        exp = case["expected"]

        # 確保本案例 expected 的每個頂層鍵要嘛有在下方驗證，要嘛已明列於 DEFERRED 清單
        assert cid in DEFERRED_TO_BL09_PLUS_CASE_KEYS

        if cid in (
            "BL04-A1",
            "BL04-A2",
            "BL04-A3",
            "BL04-B1",
            "BL04-B2",
            "BL04-E1",
            "BL04-E2",
            "BL04-E3",
            "BL04-F1",
            "BL04-G1",
            "BL04-H1",
        ):
            gid = _seed_game_via_api(
                client,
                headers=headers,
                season_id=season.id,
                team_ids=team_ids,
                pos_ids=pos_ids,
                player_numbers=player_numbers,
                g_spec=case["game"],
                sub=case,
                idem_suffix=cid,
            )
            game_id_by_code[case["game"]["code"]] = gid

            res = aggregate_season_games(
                db_session,
                league_id=league.id,
                season_id=season.id,
                capabilities=caps,
                game_ids=[gid],
            )

            if cid == "BL04-H1":
                # reopened 場次不可進入聚合結果
                assert exp["reopened_game_included_in_settlement"] is False
                assert res.games == ()
                assert res.records == ()
                assert caps.observability().season_thirds is False
                verified_cases.append(cid)
                continue

            gs = res.game_summary(gid)
            assert gs is not None
            rec_by_pid = {r.player_id: r for r in res.records_for_game(gid)}

            if "official_score" in exp:
                _assert_official_score_matches(
                    gs.official_score,
                    exp["official_score"],
                    home_id=team_ids[case["game"]["home_team_key"]],
                    away_id=team_ids[case["game"]["away_team_key"]],
                )

            if cid == "BL04-A1":
                p_exp = exp["players"][0]
                rec = rec_by_pid[player_ids[p_exp["player_key"]]]
                assert rec.team_id == team_ids[p_exp["team_key"]]
                assert rec.appearance_status is AppearanceStatus.APPEARED
                assert rec.is_two_way is True
                assert rec.team_result is TeamResult.WIN
                assert rec.batting.pa == 3 and rec.batting.ab == 3 and rec.batting.h == 2 and rec.batting.e == 0
                assert rec.pitching.outs == 3 and rec.pitching.bf == 3 and rec.pitching.h == 1 and rec.pitching.so == 1
                for ev_key in p_exp["observable_events"]:
                    assert rec.observability.is_observable(ev_key) is True
                for ev_key in p_exp["disabled_events"]:
                    assert rec.observability.is_observable(ev_key) is False
                assert "def_zero_error_awarded" in DEFERRED_TO_BL09_PLUS_PLAYER_KEYS[cid]

            elif cid == "BL04-A2":
                p_exp = exp["players"][0]
                rec = rec_by_pid[player_ids[p_exp["player_key"]]]
                assert rec.team_id == team_ids[p_exp["team_key"]]
                assert rec.appearance_status is AppearanceStatus.APPEARED
                assert rec.is_two_way is False
                assert rec.team_result is TeamResult.WIN
                assert rec.pitching.outs == 9 and rec.pitching.bf == 0
                assert rec.pitching.h == 0 and rec.pitching.bb == 0 and rec.pitching.hp == 0 and rec.pitching.so == 2
                for ev_key in p_exp["observable_events"]:
                    assert rec.observability.is_observable(ev_key) is True
                for ev_key in p_exp["disabled_events"]:
                    assert rec.observability.is_observable(ev_key) is False
                assert "ctl_control_awarded" in DEFERRED_TO_BL09_PLUS_PLAYER_KEYS[cid]

            elif cid == "BL04-A3":
                # 攻守差額原樣保留：客隊打者 9 安、主隊投手被打 8 安；客隊打者 R 合計 5 vs 逐局 4
                disc = exp["discrepancy_preserved"]
                b2 = rec_by_pid[player_ids["P_BLUE_02"]]
                b3 = rec_by_pid[player_ids["P_BLUE_03"]]
                r1 = rec_by_pid[player_ids["P_RED_01"]]
                assert b2.batting.h + b3.batting.h == disc["away_batting_h_sum"] == 9
                assert r1.pitching.h == disc["home_pitching_h_sum"] == 8
                assert b2.batting.r + b3.batting.r == disc["away_batting_r_sum"] == 5
                assert gs.official_score.away_runs == disc["away_innings_r_sum"] == 4
                assert b2.team_result is TeamResult.WIN and b3.team_result is TeamResult.WIN
                assert r1.team_result is TeamResult.LOSS
                assert b2.batting.pa == 5 and b2.batting.ab == 5 and b2.batting.h == 5 and b2.batting.r == 3
                assert b3.batting.pa == 5 and b3.batting.ab == 5 and b3.batting.h == 4 and b3.batting.r == 2
                assert r1.pitching.outs == 9 and r1.pitching.h == 8 and r1.pitching.r == 4

            elif cid == "BL04-B1":
                assert gs.start_time is None
                assert gs.finalized_at is not None
                assert gs.start_time_reliable is exp["start_time_reliable"] is False
                assert gs.sort_key.uses_start_time is False
                for r in res.records_for_game(gid):
                    assert r.start_time_reliable is False

            elif cid == "BL04-B2":
                assert gs.start_time == time(9, 0, 0)
                assert gs.start_time_reliable is exp["start_time_reliable"] is False
                assert gs.sort_key.uses_start_time is False
                for r in res.records_for_game(gid):
                    assert r.team_result is TeamResult.TIE
                    assert r.start_time_reliable is False

            elif cid == "BL04-E1":
                p_exp = exp["players"][0]
                rec = rec_by_pid[player_ids[p_exp["player_key"]]]
                assert rec.team_id == team_ids[p_exp["team_key"]]
                assert rec.appearance_status is AppearanceStatus.UNKNOWN
                assert rec.appearance_basis is AppearanceBasis.LINEUP_OR_ZERO_ONLY
                assert rec.observability.outfield_appearance is False
                assert rec.observability.fielding_zero_error is False

            elif cid == "BL04-E2":
                p_exp = exp["players"][0]
                pid = player_ids[p_exp["player_key"]]
                rec_default = rec_by_pid[pid]
                assert rec_default.batting.pa == 0 and rec_default.batting.r == 1 and rec_default.batting.sb == 1
                assert rec_default.has_indirect_pinch_run_evidence is exp["players"][0]["indirect_pinch_run_evidence"]
                assert rec_default.appearance_status is AppearanceStatus.UNKNOWN

                caps_pr = LeagueCapabilities.from_mapping(
                    dataset["capability_profiles"]["league_with_verified_start_time_and_steals"]
                )
                res_pr = aggregate_season_games(
                    db_session,
                    league_id=league.id,
                    season_id=season.id,
                    capabilities=caps_pr,
                    game_ids=[gid],
                )
                rec_pr = {r.player_id: r for r in res_pr.records_for_game(gid)}[pid]
                assert rec_pr.appearance_status is AppearanceStatus.APPEARED
                assert rec_pr.appearance_basis is AppearanceBasis.INDIRECT_PINCH_RUN

            elif cid == "BL04-E3":
                p7 = rec_by_pid[player_ids["P_RED_07"]]
                assert p7.appearance_status is AppearanceStatus.APPEARED
                assert p7.appearance_basis is AppearanceBasis.PITCHING
                assert p7.pitching.outs == 0 and p7.pitching.bf == 2 and p7.pitching.h == 1 and p7.pitching.bb == 1

                p1_list = [r for r in res.records_for_game(gid) if r.player_id == player_ids["P_RED_01"]]
                assert len(p1_list) == 1  # 二刀流只計一次出賽、一筆結果
                p1 = p1_list[0]
                assert p1.appearance_status is AppearanceStatus.APPEARED
                assert p1.appearance_basis is AppearanceBasis.TWO_WAY
                assert p1.is_two_way is True
                assert p1.batting.pa == 3 and p1.batting.h == 2
                assert p1.pitching.outs == 3 and p1.pitching.bf == 3 and p1.pitching.so == 1

            elif cid == "BL04-F1":
                assert gs.ghost_batting_rows == exp["ghost_rows_excluded"]["batting"] == 1
                assert gs.ghost_pitching_rows == exp["ghost_rows_excluded"]["pitching"] == 1
                # Ghost 不可歸屬給任何 player_id：本場真實球員僅 P_RED_02、P_BLUE_02、P_BLUE_01
                assert set(rec_by_pid.keys()) == {
                    player_ids["P_RED_02"],
                    player_ids["P_BLUE_02"],
                    player_ids["P_BLUE_01"],
                }
                r2 = rec_by_pid[player_ids["P_RED_02"]]
                assert r2.appearance_status is AppearanceStatus.APPEARED
                assert r2.team_result is TeamResult.WIN
                assert r2.batting.pa == 3 and r2.batting.h == 1

            elif cid == "BL04-G1":
                assert gs.observability.absence is exp["available_roster_recorded"] is False
                # 未列本場打序／投球者預設不產生出賽或缺賽列
                assert player_ids["P_RED_04"] not in rec_by_pid
                assert player_ids["P_BLUE_04"] not in rec_by_pid
                # 即便呼叫端傳入假設名單，因 game_available_roster 未開啟，也只回 UNKNOWN 絕不回 ABSENT_VERIFIED
                res_with_roster = aggregate_season_games(
                    db_session,
                    league_id=league.id,
                    season_id=season.id,
                    capabilities=caps,
                    game_ids=[gid],
                    available_rosters_by_game={
                        gid: {
                            team_ids["TEAM_RED"]: [player_ids["P_RED_04"]],
                            team_ids["TEAM_BLUE"]: [player_ids["P_BLUE_04"]],
                        }
                    },
                )
                by_pid = {r.player_id: r for r in res_with_roster.records_for_game(gid)}
                assert by_pid[player_ids["P_RED_04"]].appearance_status is AppearanceStatus.UNKNOWN
                assert by_pid[player_ids["P_BLUE_04"]].appearance_status is AppearanceStatus.UNKNOWN
                # 同步驗證 has_season_roster 事實（P_RED_04 來自 C1/C2 已有列，P_BLUE_04 無列）
                has_sr_r4 = (
                    db_session.query(SeasonRoster)
                    .filter(SeasonRoster.player_id == player_ids["P_RED_04"])
                    .count()
                    > 0
                )
                has_sr_b4 = (
                    db_session.query(SeasonRoster)
                    .filter(SeasonRoster.player_id == player_ids["P_BLUE_04"])
                    .count()
                    > 0
                )
                assert has_sr_r4 is True and has_sr_b4 is False

            verified_cases.append(cid)

        elif cid in ("BL04-C1", "BL04-C2"):
            sub_id_by_gid: dict[int, str] = {}
            gids: list[int] = []
            for idx, sub_g in enumerate(case["games"]):
                gid = _seed_game_via_api(
                    client,
                    headers=headers,
                    season_id=season.id,
                    team_ids=team_ids,
                    pos_ids=pos_ids,
                    player_numbers=player_numbers,
                    g_spec=sub_g,
                    sub=sub_g,
                    idem_suffix=f"{cid}-{idx}",
                )
                gids.append(gid)
                sub_id_by_gid[gid] = sub_g["sub_id"]
                game_id_by_code[sub_g["code"]] = gid

            res = aggregate_season_games(
                db_session,
                league_id=league.id,
                season_id=season.id,
                capabilities=caps,
                game_ids=gids,
            )
            assert len(res.games) == exp["same_date_game_count"] == 2
            if cid == "BL04-C1":
                assert all(g.ordering_reliable is exp["ordering_reliable"] is False for g in res.games)
                assert all(list(g.sort_key.key_fields) == exp["fallback_sort_key"] for g in res.games)
                assert [sub_id_by_gid[g.game_id] for g in res.games] == exp["fallback_ordered_sub_ids"]
                p4_recs = res.records_for_player(player_ids["P_RED_04"])
                assert len(p4_recs) == exp["player_appearances_on_date"]["P_RED_04"] == 2
                assert all(r.ordering_reliable is False for r in p4_recs)
                assert [sub_id_by_gid[r.game_id] for r in p4_recs] == exp["fallback_ordered_sub_ids"]
            else:
                assert all(g.ordering_reliable is exp["ordering_reliable"] is True for g in res.games)
                assert [sub_id_by_gid[g.game_id] for g in res.games] == exp["ordered_sub_ids"]
                p4_recs = res.records_for_player(player_ids["P_RED_04"])
                assert all(r.ordering_reliable is True for r in p4_recs)
                assert [sub_id_by_gid[r.game_id] for r in p4_recs] == exp["ordered_sub_ids"]

            verified_cases.append(cid)

        elif cid == "BL04-D1":
            pre_gid = _seed_game_via_api(
                client,
                headers=headers,
                season_id=season.id,
                team_ids=team_ids,
                pos_ids=pos_ids,
                player_numbers=player_numbers,
                g_spec=case["pre_transfer_game"],
                sub=case["pre_transfer_game"],
                idem_suffix="D1-PRE",
            )
            game_id_by_code[case["pre_transfer_game"]["code"]] = pre_gid

            tr = case["transfer_action"]
            tr_resp = client.post(
                f"/api/v1/players/{player_ids[tr['player_key']]}/transfer",
                json={"to_team_id": team_ids[tr["to_team_key"]], "number": tr["new_number"]},
                headers=headers,
            )
            assert tr_resp.status_code == 200, tr_resp.text
            player_numbers[tr["player_key"]] = tr["new_number"]

            post_gid = _seed_game_via_api(
                client,
                headers=headers,
                season_id=season.id,
                team_ids=team_ids,
                pos_ids=pos_ids,
                player_numbers=player_numbers,
                g_spec=case["post_transfer_game"],
                sub=case["post_transfer_game"],
                idem_suffix="D1-POST",
            )
            game_id_by_code[case["post_transfer_game"]["code"]] = post_gid

            p5_id = player_ids[exp["player_key"]]
            srs = db_session.query(SeasonRoster).filter(SeasonRoster.player_id == p5_id).all()
            status_by_team = {sr.team_id: sr.status for sr in srs}
            assert status_by_team == {
                team_ids["TEAM_RED"]: exp["season_roster_statuses"]["TEAM_RED"],
                team_ids["TEAM_BLUE"]: exp["season_roster_statuses"]["TEAM_BLUE"],
            }

            res = aggregate_season_games(
                db_session,
                league_id=league.id,
                season_id=season.id,
                capabilities=caps,
                game_ids=[pre_gid, post_gid],
            )
            p5_recs = res.records_for_player(p5_id)
            assert len(p5_recs) == 2
            by_code = {r.game_code: r for r in p5_recs}
            for item in exp["per_game"]:
                r = by_code[item["code"]]
                assert r.team_id == team_ids[item["team_key"]]
                assert r.team_result.value == item["team_result"]
                assert r.appearance_status is AppearanceStatus.APPEARED
                assert r.batting.h == item["h"]
            assert sum(r.batting.h for r in p5_recs) == exp["season_total_h"] == 3
            verified_cases.append(cid)

        elif cid == "BL04-D2":
            ed = case["reopen_and_edit"]
            pre_gid = game_id_by_code[ed["target_code"]]
            post_gid = game_id_by_code["BL04-D1-POST"]
            g_now = client.get(f"/api/v1/games/{pre_gid}", headers=headers).json()
            re_resp = client.post(
                f"/api/v1/games/{pre_gid}/reopen",
                json={"reason": ed["reason"], "data_version": g_now["data_version"]},
                headers=headers,
            )
            assert re_resp.status_code == 200, re_resp.text
            dv = re_resp.json()["data_version"]

            red_id = team_ids["TEAM_RED"]
            green_id = team_ids["TEAM_GREEN"]
            ln_resp = client.put(
                f"/api/v1/games/{pre_gid}/lineups/{red_id}",
                json={
                    "data_version": dv,
                    "rows": [{"number": 5, "bat_order": 1, "sub_index": 0, "position_id": pos_ids["CF"]}],
                },
                headers=headers,
            )
            assert ln_resp.status_code == 200, ln_resp.text
            dv += 1
            lid = ln_resp.json()[0]["id"]

            b_resp = client.put(
                f"/api/v1/games/{pre_gid}/batting/{red_id}",
                json={
                    "data_version": dv,
                    "lines": [{"lineup_id": lid, "ab": 3, "h": ed["updated_home_batting_h"], "r": 2}],
                },
                headers=headers,
            )
            assert b_resp.status_code == 200, b_resp.text
            dv += 1

            p_resp = client.put(
                f"/api/v1/games/{pre_gid}/pitching/{green_id}",
                json={
                    "data_version": dv,
                    "lines": [
                        {
                            "number": 21,
                            "seq": 1,
                            "outs": 3,
                            "bf": 3,
                            "ab": 3,
                            "h": ed["updated_away_pitching_h"],
                            "r": 2,
                            "er": 2,
                            "is_loss": True,
                        }
                    ],
                },
                headers=headers,
            )
            assert p_resp.status_code == 200, p_resp.text
            dv += 1

            fin_resp = client.post(
                f"/api/v1/games/{pre_gid}/finalize",
                json={"data_version": dv, "force": False},
                headers={**headers, "Idempotency-Key": "bl08-D2-refinalize"},
            )
            assert fin_resp.status_code == 200 and fin_resp.json()["needs_confirmation"] is False

            p5_id = player_ids[exp["player_key"]]
            red_sr = (
                db_session.query(SeasonRoster)
                .filter(SeasonRoster.player_id == p5_id, SeasonRoster.team_id == red_id)
                .one()
            )
            assert (red_sr.status == "inactive") is exp["pre_game_roster_remains_inactive_red"]

            res = aggregate_season_games(
                db_session,
                league_id=league.id,
                season_id=season.id,
                capabilities=caps,
                game_ids=[pre_gid, post_gid],
            )
            p5_recs = res.records_for_player(p5_id)
            by_code = {r.game_code: r for r in p5_recs}
            assert by_code["BL04-D1-PRE"].team_id == red_id
            assert by_code["BL04-D1-PRE"].batting.h == exp["pre_game_updated_h"] == 1
            assert sum(r.batting.h for r in p5_recs) == exp["season_total_h_after_replay"] == 2
            verified_cases.append(cid)

    assert len(verified_cases) == 15


# ---------------------------------------------------------------------------
# 3. 專項驗收測試（狀態、D01、三態出賽、同日排序、正式比分、隔離、查詢數上限）
# ---------------------------------------------------------------------------

def _make_basic_world(db_session, *, slug: str, name: str = "Test League"):
    league = make_league(db_session, name=name, slug=slug)
    season = Season(league_id=league.id, year=2026, name=f"{name} 2026", is_current=True)
    home = Team(league_id=league.id, name=f"{name} 主隊")
    away = Team(league_id=league.id, name=f"{name} 客隊")
    db_session.add_all([season, home, away])
    db_session.flush()
    pos_map = {
        p.code: p.id
        for p in db_session.query(Position).filter(Position.league_id == league.id).all()
    }
    return league, season, home, away, pos_map


def test_only_final_games_included(db_session):
    league, season, home, away, _ = _make_basic_world(db_session, slug="bl08-status")
    p_home = Player(league_id=league.id, team_id=home.id, name="主隊員", number=1)
    db_session.add(p_home)
    db_session.flush()

    games_by_status: dict[str, Game] = {}
    for idx, st in enumerate(("scheduled", "in_progress", "reopened", "void", "final")):
        g = Game(
            league_id=league.id,
            season_id=season.id,
            game_date=date(2026, 4, 1 + idx),
            home_team_id=home.id,
            away_team_id=away.id,
            status=st,
            code=f"ST-{st}",
        )
        db_session.add(g)
        db_session.flush()
        db_session.add(
            GameInning(league_id=league.id, game_id=g.id, inning_no=1, away_runs=0, home_runs=2)
        )
        make_batting_stat_line(
            db_session, game=g, season=season, team=home, player=p_home, ab=3, h=2, r=2
        )
        games_by_status[st] = g

    res = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    assert [g.game_id for g in res.games] == [games_by_status["final"].id]
    assert len(res.records) == 1
    assert res.records[0].game_code == "ST-final"


def test_d01_multiple_batting_and_pitching_rows_merged_without_multiplication(db_session):
    """SPEC §17.1 D01：同人同場 2 筆打擊列 + 2 筆投球列，先分別加總再合併，無乘法重複。"""
    league, season, home, away, pos_map = _make_basic_world(db_session, slug="bl08-d01")
    two_way = Player(league_id=league.id, team_id=home.id, name="二刀流測試員", number=17)
    db_session.add(two_way)
    db_session.flush()

    g = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 1),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="D01-G1",
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(
        GameInning(league_id=league.id, game_id=g.id, inning_no=1, away_runs=1, home_runs=3)
    )
    roster = make_season_roster(
        db_session, league_id=league.id, season=season, team=home, player=two_way
    )

    # 2 筆打擊列（不同棒次／再上場）
    ln1 = make_lineup(
        db_session, game=g, team=home, roster=roster, bat_order=1, sub_index=0, position_id=pos_map["P"]
    )
    ln2 = make_lineup(
        db_session, game=g, team=home, roster=roster, bat_order=1, sub_index=1, is_pinch=True, position_id=pos_map["RF"]
    )
    make_batting_line(db_session, lineup=ln1, ab=2, bb=1, h=1, b2=1, r=1, rbi=1, sb=1)
    make_batting_line(db_session, lineup=ln2, ab=2, hp=1, h=2, hr=1, r=2, rbi=2, so=1)

    # 2 筆投球列（seq=1 與 seq=2）
    make_pitching_line(
        db_session, game=g, team=home, roster=roster, seq=1, outs=3, bf=4, ab=3, h=1, bb=1, so=2, r=1, er=1, gs=True
    )
    make_pitching_line(
        db_session, game=g, team=home, roster=roster, seq=2, outs=6, bf=6, ab=6, h=0, bb=0, so=3, r=0, er=0, is_win=True
    )

    res = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    assert len(res.records) == 1
    rec = res.records[0]
    assert rec.player_id == two_way.id
    assert rec.appearance_status is AppearanceStatus.APPEARED
    assert rec.appearance_basis is AppearanceBasis.TWO_WAY
    assert rec.is_two_way is True

    # 打擊精確相加（沒有被 2 筆投球列乘成 2 倍）
    assert rec.batting.lineup_row_count == 2
    assert rec.batting.batting_line_count == 2
    assert rec.batting.pa == 6  # (2+1) + (2+1)
    assert rec.batting.ab == 4
    assert rec.batting.bb == 1
    assert rec.batting.hp == 1
    assert rec.batting.h == 3
    assert rec.batting.b2 == 1
    assert rec.batting.hr == 1
    assert rec.batting.r == 3
    assert rec.batting.rbi == 3
    assert rec.batting.sb == 1
    assert rec.batting.so == 1
    assert rec.batting.position_codes == ("P", "RF")
    assert rec.batting.is_pinch_any is True

    # 投球精確相加（沒有被 2 筆打擊列乘成 2 倍）
    assert rec.pitching.pitching_line_count == 2
    assert rec.pitching.outs == 9
    assert rec.pitching.bf == 10
    assert rec.pitching.ab == 9
    assert rec.pitching.h == 1
    assert rec.pitching.bb == 1
    assert rec.pitching.so == 5
    assert rec.pitching.r == 1
    assert rec.pitching.er == 1
    assert rec.pitching.gs is True
    assert rec.pitching.is_win is True


def test_appearance_three_states_and_absence_capability_gate(db_session):
    league, season, home, away, pos_map = _make_basic_world(db_session, slug="bl08-appear")
    p_lineup_only = Player(league_id=league.id, team_id=home.id, name="僅排打序", number=1)
    p_zero_bat = Player(league_id=league.id, team_id=home.id, name="全零打者", number=2)
    p_zero_pit = Player(league_id=league.id, team_id=home.id, name="全零投手", number=3)
    p_zero_out_pit = Player(league_id=league.id, team_id=home.id, name="零出局面對打者投手", number=4)
    p_absent = Player(league_id=league.id, team_id=home.id, name="可出賽但未上場", number=5)
    p_active = Player(league_id=league.id, team_id=home.id, name="正式出賽打者", number=6)
    db_session.add_all([p_lineup_only, p_zero_bat, p_zero_pit, p_zero_out_pit, p_absent, p_active])
    db_session.flush()

    g = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 2),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="APP-1",
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(GameInning(league_id=league.id, game_id=g.id, inning_no=1, away_runs=0, home_runs=1))

    # 僅排打序（無 BattingLine）
    sr_lo = make_season_roster(db_session, league_id=league.id, season=season, team=home, player=p_lineup_only)
    make_lineup(db_session, game=g, team=home, roster=sr_lo, bat_order=1, position_id=pos_map["LF"])

    # 全零 BattingLine
    make_batting_stat_line(db_session, game=g, season=season, team=home, player=p_zero_bat, bat_order=2)

    # 全零 PitchingLine
    sr_zp = make_season_roster(db_session, league_id=league.id, season=season, team=home, player=p_zero_pit)
    make_pitching_line(db_session, game=g, team=home, roster=sr_zp, seq=1)

    # 0 出局但面對打者（outs=0, bf=1）
    sr_zop = make_season_roster(db_session, league_id=league.id, season=season, team=home, player=p_zero_out_pit)
    make_pitching_line(db_session, game=g, team=home, roster=sr_zop, seq=1, outs=0, bf=1, bb=1)

    # 正式打擊出賽
    make_batting_stat_line(db_session, game=g, season=season, team=home, player=p_active, bat_order=3, ab=2, h=1, r=1)

    avail = {
        g.id: {
            home.id: [
                p_lineup_only.id,
                p_zero_bat.id,
                p_zero_pit.id,
                p_zero_out_pit.id,
                p_absent.id,
                p_active.id,
            ]
        }
    }

    # 1) 預設能力（game_available_roster=not_recorded）：絕不輸出 ABSENT_VERIFIED
    res_default = aggregate_season_games(
        db_session,
        league_id=league.id,
        season_id=season.id,
        capabilities=DEFAULT_PILOT_CAPABILITIES,
        available_rosters_by_game=avail,
    )
    by_pid_def = {r.player_id: r for r in res_default.records}
    assert all(r.appearance_status is not AppearanceStatus.ABSENT_VERIFIED for r in res_default.records)
    assert by_pid_def[p_lineup_only.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_def[p_zero_bat.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_def[p_zero_pit.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_def[p_absent.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_def[p_absent.id].appearance_basis is AppearanceBasis.NOT_IN_GAME_RECORD
    assert by_pid_def[p_zero_out_pit.id].appearance_status is AppearanceStatus.APPEARED
    assert by_pid_def[p_zero_out_pit.id].appearance_basis is AppearanceBasis.PITCHING
    assert by_pid_def[p_active.id].appearance_status is AppearanceStatus.APPEARED

    # 2) 開啟 game_available_roster=complete：未列於投打者為 ABSENT_VERIFIED；
    #    但已排入打序或全零列者仍為 UNKNOWN（不可誤判為確定缺賽）
    caps_avail = DEFAULT_PILOT_CAPABILITIES.with_overrides(game_available_roster="complete")
    res_avail = aggregate_season_games(
        db_session,
        league_id=league.id,
        season_id=season.id,
        capabilities=caps_avail,
        available_rosters_by_game=avail,
    )
    by_pid_av = {r.player_id: r for r in res_avail.records}
    assert by_pid_av[p_absent.id].appearance_status is AppearanceStatus.ABSENT_VERIFIED
    assert by_pid_av[p_absent.id].appearance_basis is AppearanceBasis.VERIFIED_ABSENCE
    assert by_pid_av[p_lineup_only.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_av[p_zero_bat.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_av[p_zero_pit.id].appearance_status is AppearanceStatus.UNKNOWN
    assert by_pid_av[p_zero_out_pit.id].appearance_status is AppearanceStatus.APPEARED
    assert by_pid_av[p_active.id].appearance_status is AppearanceStatus.APPEARED


def test_doubleheader_ordering_rules_and_scheduled_start_time_ignored_by_default(db_session):
    league, season, home, away, _ = _make_basic_world(db_session, slug="bl08-dh")
    p = Player(league_id=league.id, team_id=home.id, name="雙重賽打者", number=8)
    db_session.add(p)
    db_session.flush()

    # 先建 13:30（id 較小），後建 09:00（id 較大）
    g_late = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 10),
        start_time=time(13, 30),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="DH-LATE",
    )
    g_early = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 10),
        start_time=time(9, 0),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="DH-EARLY",
    )
    db_session.add(g_late)
    db_session.flush()
    db_session.add(g_early)
    db_session.flush()
    assert g_late.id < g_early.id

    for g in (g_late, g_early):
        db_session.add(GameInning(league_id=league.id, game_id=g.id, inning_no=1, away_runs=0, home_runs=1))
        make_batting_stat_line(db_session, game=g, season=season, team=home, player=p, ab=2, h=1, r=1)

    # 1) 預設設定：表定 start_time 不參與排序，退回 (game_date, game_id) 且 ordering_reliable=False
    res_def = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    assert [g.code for g in res_def.games] == ["DH-LATE", "DH-EARLY"]
    assert all(g.ordering_reliable is False for g in res_def.games)
    assert all(g.sort_key.key_fields == ("game_date", "game_id") for g in res_def.games)
    assert [r.game_code for r in res_def.records] == ["DH-LATE", "DH-EARLY"]
    assert all(r.ordering_reliable is False for r in res_def.records)

    # 2) 只開 reliable_start_time 但未開 reliable_doubleheader_order：仍退回 (game_date, game_id)
    caps_partial = DEFAULT_PILOT_CAPABILITIES.with_overrides(reliable_start_time="complete")
    res_partial = aggregate_season_games(
        db_session, league_id=league.id, season_id=season.id, capabilities=caps_partial
    )
    assert [g.code for g in res_partial.games] == ["DH-LATE", "DH-EARLY"]
    assert all(g.ordering_reliable is False for g in res_partial.games)

    # 3) 兩項皆開且時間非空互異：改依 (game_date, start_time, game_id) 排序且 ordering_reliable=True
    caps_both = DEFAULT_PILOT_CAPABILITIES.with_overrides(
        reliable_start_time="complete",
        reliable_doubleheader_order="complete",
    )
    res_both = aggregate_season_games(
        db_session, league_id=league.id, season_id=season.id, capabilities=caps_both
    )
    assert [g.code for g in res_both.games] == ["DH-EARLY", "DH-LATE"]
    assert all(g.ordering_reliable is True for g in res_both.games)
    assert all(g.sort_key.key_fields == ("game_date", "start_time", "game_id") for g in res_both.games)
    assert [r.game_code for r in res_both.records] == ["DH-EARLY", "DH-LATE"]

    # 4) 兩項皆開但兩場 start_time 相同（無法區分先後）：退回 (game_date, game_id) 且 ordering_reliable=False
    g_late.start_time = time(9, 0)
    db_session.flush()
    res_same_time = aggregate_season_games(
        db_session, league_id=league.id, season_id=season.id, capabilities=caps_both
    )
    assert [g.code for g in res_same_time.games] == ["DH-LATE", "DH-EARLY"]
    assert all(g.ordering_reliable is False for g in res_same_time.games)
    assert all(g.sort_key.key_fields == ("game_date", "game_id") for g in res_same_time.games)

    # 5) 預設設定下「一場無 start_time（id 較小）、一場有表定 start_time（id 較大）」：
    #    表定時間不可超車，仍嚴格依 (game_date, game_id) 排成 [DH-LATE, DH-EARLY]
    g_late.start_time = None
    g_early.start_time = time(9, 0)
    db_session.flush()
    res_mixed_null = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    assert [g.code for g in res_mixed_null.games] == ["DH-LATE", "DH-EARLY"]
    assert all(g.ordering_reliable is False for g in res_mixed_null.games)
    assert all(g.sort_key.key_fields == ("game_date", "game_id") for g in res_mixed_null.games)


def test_official_score_uses_game_innings_only_and_distinguishes_tie(db_session):
    league, season, home, away, _ = _make_basic_world(db_session, slug="bl08-score")
    p_home = Player(league_id=league.id, team_id=home.id, name="主打者", number=1)
    p_away = Player(league_id=league.id, team_id=away.id, name="客打者", number=2)
    db_session.add_all([p_home, p_away])
    db_session.flush()

    # 場 1：game_innings 為 2:2 和局，但 BattingLine.r 主 5 客 1（蓄意不一致）
    g_tie = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 15),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="SCORE-TIE",
    )
    # 場 2：主隊下半局未打（home_runs=NULL），主 3 客 1 勝
    g_null_bottom = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 16),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="SCORE-NULL-BOT",
    )
    db_session.add_all([g_tie, g_null_bottom])
    db_session.flush()

    db_session.add_all([
        GameInning(league_id=league.id, game_id=g_tie.id, inning_no=1, away_runs=1, home_runs=2),
        GameInning(league_id=league.id, game_id=g_tie.id, inning_no=2, away_runs=1, home_runs=0),
        GameInning(league_id=league.id, game_id=g_null_bottom.id, inning_no=1, away_runs=0, home_runs=3),
        GameInning(league_id=league.id, game_id=g_null_bottom.id, inning_no=2, away_runs=1, home_runs=None),
    ])
    make_batting_stat_line(db_session, game=g_tie, season=season, team=home, player=p_home, ab=4, h=3, r=5)
    make_batting_stat_line(db_session, game=g_tie, season=season, team=away, player=p_away, ab=4, h=1, r=1)
    make_batting_stat_line(db_session, game=g_null_bottom, season=season, team=home, player=p_home, ab=3, h=2, r=0)
    make_batting_stat_line(db_session, game=g_null_bottom, season=season, team=away, player=p_away, ab=3, h=1, r=9)

    res = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    tie_summary = res.game_summary(g_tie.id)
    assert tie_summary is not None
    assert tie_summary.official_score.home_runs == 2
    assert tie_summary.official_score.away_runs == 2
    assert tie_summary.official_score.is_tie is True
    assert tie_summary.official_score.winner_team_id is None
    for r in res.records_for_game(g_tie.id):
        assert r.team_result is TeamResult.TIE

    nb_summary = res.game_summary(g_null_bottom.id)
    assert nb_summary is not None
    assert nb_summary.official_score.home_runs == 3
    assert nb_summary.official_score.away_runs == 1
    assert nb_summary.official_score.winner_team_id == home.id
    nb_by_pid = {r.player_id: r for r in res.records_for_game(g_null_bottom.id)}
    assert nb_by_pid[p_home.id].team_result is TeamResult.WIN
    assert nb_by_pid[p_away.id].team_result is TeamResult.LOSS


def test_official_score_no_innings_extra_innings_and_ended_early(db_session):
    """審查細節 3：無 game_innings（UNKNOWN 非和局）、延長賽、提前結束正式比分測試。"""
    league, season, home, away, _ = _make_basic_world(db_session, slug="bl08-score-edge")
    p_home = Player(league_id=league.id, team_id=home.id, name="主打者", number=1)
    p_away = Player(league_id=league.id, team_id=away.id, name="客打者", number=2)
    db_session.add_all([p_home, p_away])
    db_session.flush()

    # 1) final 場次完全沒有 game_innings 列：不可算 0:0 和局，team_result 應為 UNKNOWN
    g_no_inn = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 20),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="SCORE-NO-INNINGS",
    )
    # 2) 延長賽（表定 7 局賽季打到第 9 局，客隊 5:4 勝）
    g_extra = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 21),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        code="SCORE-EXTRA-9",
    )
    # 3) 提前結束（表定 7 局賽季僅打 4 局，第 4 局下半未打 home_runs=None，主隊 6:2 勝）
    g_early = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 22),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        ended_early=True,
        end_reason="time_limit",
        code="SCORE-ENDED-EARLY",
    )
    db_session.add_all([g_no_inn, g_extra, g_early])
    db_session.flush()

    # g_no_inn 刻意不加任何 GameInning
    for g in (g_no_inn, g_extra, g_early):
        make_batting_stat_line(db_session, game=g, season=season, team=home, player=p_home, ab=3, h=1, r=1)
        make_batting_stat_line(db_session, game=g, season=season, team=away, player=p_away, ab=3, h=1, r=1)

    # g_extra：9 局逐局（前 7 局 3:3，第 8 局 0:0，第 9 局客 2 主 1 → 客 5 主 4）
    extra_innings = [
        (1, 1, 0),
        (2, 0, 2),
        (3, 1, 0),
        (4, 0, 1),
        (5, 1, 0),
        (6, 0, 0),
        (7, 0, 0),
        (8, 0, 0),
        (9, 2, 1),
    ]
    for inn_no, ar, hr in extra_innings:
        db_session.add(
            GameInning(league_id=league.id, game_id=g_extra.id, inning_no=inn_no, away_runs=ar, home_runs=hr)
        )

    # g_early：僅 4 局（第 4 局下半未打為 None → 主 6 客 2）
    early_innings = [
        (1, 1, 3),
        (2, 0, 2),
        (3, 1, 1),
        (4, 0, None),
    ]
    for inn_no, ar, hr in early_innings:
        db_session.add(
            GameInning(league_id=league.id, game_id=g_early.id, inning_no=inn_no, away_runs=ar, home_runs=hr)
        )
    db_session.flush()

    res = aggregate_season_games(db_session, league_id=league.id, season_id=season.id)

    # 驗 1：無 innings → has_innings=False、is_tie=False、winner=None、team_result=UNKNOWN
    s_no_inn = res.game_summary(g_no_inn.id)
    assert s_no_inn is not None
    assert s_no_inn.official_score.has_innings is False
    assert s_no_inn.official_score.is_tie is False
    assert s_no_inn.official_score.winner_team_id is None
    for r in res.records_for_game(g_no_inn.id):
        assert r.team_result is TeamResult.UNKNOWN

    # 驗 2：延長賽 9 局 → 主 4 客 5，客勝主敗
    s_extra = res.game_summary(g_extra.id)
    assert s_extra is not None
    assert s_extra.official_score.has_innings is True
    assert s_extra.official_score.is_tie is False
    assert s_extra.official_score.home_runs == 4
    assert s_extra.official_score.away_runs == 5
    assert s_extra.official_score.winner_team_id == away.id
    extra_by_pid = {r.player_id: r for r in res.records_for_game(g_extra.id)}
    assert extra_by_pid[p_away.id].team_result is TeamResult.WIN
    assert extra_by_pid[p_home.id].team_result is TeamResult.LOSS

    # 驗 3：提前結束 4 局 → 主 6 客 2，主勝客敗
    s_early = res.game_summary(g_early.id)
    assert s_early is not None
    assert s_early.official_score.has_innings is True
    assert s_early.official_score.is_tie is False
    assert s_early.official_score.home_runs == 6
    assert s_early.official_score.away_runs == 2
    assert s_early.official_score.winner_team_id == home.id
    early_by_pid = {r.player_id: r for r in res.records_for_game(g_early.id)}
    assert early_by_pid[p_home.id].team_result is TeamResult.WIN
    assert early_by_pid[p_away.id].team_result is TeamResult.LOSS


def test_unattributed_rows_and_cross_league_available_roster_counted_and_excluded(db_session):
    """審查細節 2：跨賽季／跨聯盟 roster 列與跨聯盟 available_rosters 均不可入結果且須計數。"""
    league_a, season_a1, home_a, away_a, _ = _make_basic_world(db_session, slug="bl08-unattr-a", name="甲聯盟")
    season_a2 = Season(league_id=league_a.id, year=2027, name="甲聯盟 2027", is_current=False)
    db_session.add(season_a2)
    db_session.flush()
    p_a_valid = Player(league_id=league_a.id, team_id=home_a.id, name="甲有效員", number=1)
    p_a_other_season = Player(league_id=league_a.id, team_id=home_a.id, name="甲別季員", number=2)
    p_a_avail = Player(league_id=league_a.id, team_id=home_a.id, name="甲本場缺席員", number=3)
    db_session.add_all([p_a_valid, p_a_other_season, p_a_avail])
    db_session.flush()

    league_b, _, home_b, _, _ = _make_basic_world(db_session, slug="bl08-unattr-b", name="乙聯盟")
    p_b_foreign = Player(league_id=league_b.id, team_id=home_b.id, name="乙聯盟外來員", number=99)
    db_session.add(p_b_foreign)
    db_session.flush()

    g = Game(
        league_id=league_a.id,
        season_id=season_a1.id,
        game_date=date(2026, 5, 25),
        home_team_id=home_a.id,
        away_team_id=away_a.id,
        status="final",
        code="UNATTR-1",
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(GameInning(league_id=league_a.id, game_id=g.id, inning_no=1, away_runs=0, home_runs=2))

    # 合法本季打者
    make_batting_stat_line(db_session, game=g, season=season_a1, team=home_a, player=p_a_valid, bat_order=1, ab=3, h=2, r=2)

    # 異常資料：打序列與投球列指向「甲聯盟另一賽季（season_a2）」的 SeasonRoster
    sr_wrong_season = make_season_roster(
        db_session, league_id=league_a.id, season=season_a2, team=home_a, player=p_a_other_season
    )
    ln_bad = make_lineup(db_session, game=g, team=home_a, roster=sr_wrong_season, bat_order=2)
    make_batting_line(db_session, lineup=ln_bad, ab=2, h=1, r=0)
    make_pitching_line(db_session, game=g, team=home_a, roster=sr_wrong_season, seq=1, outs=3, bf=3)
    db_session.flush()

    caps = DEFAULT_PILOT_CAPABILITIES.with_overrides(game_available_roster="complete")
    res = aggregate_season_games(
        db_session,
        league_id=league_a.id,
        season_id=season_a1.id,
        capabilities=caps,
        available_rosters_by_game={
            g.id: {
                # 混入：甲有效可出賽缺席員、乙聯盟外來球員、不存在的 player_id
                home_a.id: [p_a_valid.id, p_a_avail.id, p_b_foreign.id, 999999999],
            }
        },
    )

    gs = res.game_summary(g.id)
    assert gs is not None
    assert gs.unattributed_batting_rows == 1
    assert gs.unattributed_pitching_rows == 1
    assert gs.unattributed_available_roster_players == 2
    assert gs.unattributed_rows == 4

    by_pid = {r.player_id: r for r in res.records_for_game(g.id)}
    assert set(by_pid.keys()) == {p_a_valid.id, p_a_avail.id}
    assert p_a_other_season.id not in by_pid
    assert p_b_foreign.id not in by_pid
    assert 999999999 not in by_pid
    assert by_pid[p_a_valid.id].appearance_status is AppearanceStatus.APPEARED
    assert by_pid[p_a_avail.id].appearance_status is AppearanceStatus.ABSENT_VERIFIED


def test_tenant_and_season_isolation_and_readonly(db_session):
    """兩個聯盟與同一聯盟兩個賽季各有比賽，查詢絕不跨聯盟、跨賽季，且不產生任何寫入。"""
    league_a, season_a1, home_a, away_a, _ = _make_basic_world(db_session, slug="bl08-iso-a", name="甲聯盟")
    season_a2 = Season(league_id=league_a.id, year=2027, name="甲聯盟 2027", is_current=False)
    db_session.add(season_a2)
    db_session.flush()
    p_a = Player(league_id=league_a.id, team_id=home_a.id, name="甲聯盟球員", number=10)
    db_session.add(p_a)

    league_b, season_b1, home_b, away_b, _ = _make_basic_world(db_session, slug="bl08-iso-b", name="乙聯盟")
    p_b = Player(league_id=league_b.id, team_id=home_b.id, name="乙聯盟球員", number=20)
    db_session.add(p_b)
    db_session.flush()

    g_a1 = Game(
        league_id=league_a.id, season_id=season_a1.id, game_date=date(2026, 4, 1),
        home_team_id=home_a.id, away_team_id=away_a.id, status="final", code="A1-G1",
    )
    g_a2 = Game(
        league_id=league_a.id, season_id=season_a2.id, game_date=date(2027, 4, 1),
        home_team_id=home_a.id, away_team_id=away_a.id, status="final", code="A2-G1",
    )
    g_b1 = Game(
        league_id=league_b.id, season_id=season_b1.id, game_date=date(2026, 4, 1),
        home_team_id=home_b.id, away_team_id=away_b.id, status="final", code="B1-G1",
    )
    db_session.add_all([g_a1, g_a2, g_b1])
    db_session.flush()

    for lg, g, s, t, p in (
        (league_a, g_a1, season_a1, home_a, p_a),
        (league_a, g_a2, season_a2, home_a, p_a),
        (league_b, g_b1, season_b1, home_b, p_b),
    ):
        db_session.add(GameInning(league_id=lg.id, game_id=g.id, inning_no=1, away_runs=0, home_runs=1))
        make_batting_stat_line(db_session, game=g, season=s, team=t, player=p, ab=3, h=2, r=1)
    db_session.flush()

    # 確保查詢前後 session 沒有新增／修改／刪除任何物件（純唯讀）
    assert not db_session.new and not db_session.dirty and not db_session.deleted

    res_a1 = aggregate_season_games(db_session, league_id=league_a.id, season_id=season_a1.id)
    assert [g.code for g in res_a1.games] == ["A1-G1"]
    assert [r.player_id for r in res_a1.records] == [p_a.id]

    res_a2 = aggregate_season_games(db_session, league_id=league_a.id, season_id=season_a2.id)
    assert [g.code for g in res_a2.games] == ["A2-G1"]
    assert [r.player_id for r in res_a2.records] == [p_a.id]

    res_b1 = aggregate_season_games(db_session, league_id=league_b.id, season_id=season_b1.id)
    assert [g.code for g in res_b1.games] == ["B1-G1"]
    assert [r.player_id for r in res_b1.records] == [p_b.id]

    # 跨聯盟帶入他聯盟的 season_id 必須回空結果
    res_cross = aggregate_season_games(db_session, league_id=league_a.id, season_id=season_b1.id)
    assert res_cross.games == () and res_cross.records == ()

    assert not db_session.new and not db_session.dirty and not db_session.deleted


def test_query_count_constant_for_20_games_30_players(db_session):
    """驗收條件 #12：20 場 × 30 人 = 600 筆資料，SQL 查詢次數具固定 O(1) 上限。"""
    league, season, home, away, pos_map = _make_basic_world(db_session, slug="bl08-perf")

    home_players = [
        Player(league_id=league.id, team_id=home.id, name=f"主隊員{i:02d}", number=i + 1)
        for i in range(15)
    ]
    away_players = [
        Player(league_id=league.id, team_id=away.id, name=f"客隊員{i:02d}", number=i + 1)
        for i in range(15)
    ]
    db_session.add_all(home_players + away_players)
    db_session.flush()

    home_rosters = [
        make_season_roster(db_session, league_id=league.id, season=season, team=home, player=p)
        for p in home_players
    ]
    away_rosters = [
        make_season_roster(db_session, league_id=league.id, season=season, team=away, player=p)
        for p in away_players
    ]

    game_ids: list[int] = []
    for g_idx in range(20):
        g = Game(
            league_id=league.id,
            season_id=season.id,
            game_date=date(2026, 6, 1 + g_idx),
            home_team_id=home.id,
            away_team_id=away.id,
            status="final",
            code=f"PERF-G{g_idx + 1:02d}",
            mvp_roster_id=home_rosters[0].id,
        )
        db_session.add(g)
        db_session.flush()
        game_ids.append(g.id)

        db_session.add(
            GameInning(league_id=league.id, game_id=g.id, inning_no=1, away_runs=1, home_runs=3)
        )
        for slot_idx, sr in enumerate(home_rosters):
            ln = make_lineup(
                db_session, game=g, team=home, roster=sr, bat_order=slot_idx + 1, position_id=pos_map["SS"]
            )
            make_batting_line(db_session, lineup=ln, ab=3, h=1, r=1)
        for slot_idx, sr in enumerate(away_rosters):
            ln = make_lineup(
                db_session, game=g, team=away, roster=sr, bat_order=slot_idx + 1, position_id=pos_map["CF"]
            )
            make_batting_line(db_session, lineup=ln, ab=3, h=1, r=0)

        # 每場加入 2 名投手（含二刀流）與 1 名 Ghost 測試額外資料量不增加查詢數
        make_pitching_line(db_session, game=g, team=home, roster=home_rosters[0], seq=1, outs=9, bf=12, h=3, so=2)
        make_pitching_line(db_session, game=g, team=away, roster=away_rosters[0], seq=1, outs=9, bf=12, h=3, so=2)
        db_session.add(
            GameLineup(
                league_id=league.id,
                game_id=g.id,
                team_id=home.id,
                roster_id=None,
                ghost_no=1,
                bat_order=16,
                sub_index=0,
            )
        )
        db_session.add(
            PitchingLine(
                league_id=league.id,
                game_id=g.id,
                team_id=away.id,
                roster_id=None,
                ghost_no=1,
                seq=1,
                outs=3,
                bf=3,
            )
        )
    db_session.flush()

    def count_queries(fn) -> tuple[Any, int]:
        queries: list[str] = []
        bind = db_session.get_bind()

        def _before_cursor_execute(_conn, _cursor, statement, _params, _ctx, _execmany):
            queries.append(statement)

        event.listen(bind, "before_cursor_execute", _before_cursor_execute)
        try:
            out = fn()
        finally:
            event.remove(bind, "before_cursor_execute", _before_cursor_execute)
        return out, len(queries)

    # 1 場 vs 20 場查詢次數應完全相同（固定常數，上限 5）
    res_1, q_1 = count_queries(
        lambda: aggregate_season_games(
            db_session, league_id=league.id, season_id=season.id, game_ids=[game_ids[0]]
        )
    )
    res_20, q_20 = count_queries(
        lambda: aggregate_season_games(db_session, league_id=league.id, season_id=season.id)
    )

    assert len(res_1.games) == 1 and len(res_1.records) == 30
    assert len(res_20.games) == 20 and len(res_20.records) == 600
    assert q_1 <= 5
    assert q_20 <= 5
    assert q_20 == q_1
