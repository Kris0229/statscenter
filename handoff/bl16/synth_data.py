"""BL16 合成一季資料產生器（固定種子、可重跑、零真實資料）＋ 完整合成影子試算。

支援：
- 標準試算規模：20 場、每場 30 人出賽（主客各 15 人含先發與替補＋投手）、36 名角色。
- 大型規模：300 與 1000 個角色（多隊、每場 30 人出賽或平均涵蓋每位角色）。
- 可選寫入 12 名虛構合成參照球員（life_ref_players，絕不含真實球員姓名）。
- CLI 執行 `--shadow-trial` 時於獨立暫存庫跑完整一季合成影子試算並輸出 JSON 報告。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

TAIPEI = ZoneInfo("Asia/Taipei")

ORIGINS = ("city", "countryside", "prestige", "amateur")
LINEAGES = ("batter", "pitcher", "two_way")
DEFAULT_ORIGIN_BASE: dict[str, dict[str, int]] = {
    "city": {"POW": 30, "CON": 36, "EYE": 34, "SPD": 30, "DEF": 30, "ARM": 30, "CTL": 30, "STA": 30},
    "countryside": {"POW": 34, "CON": 30, "EYE": 30, "SPD": 34, "DEF": 32, "ARM": 30, "CTL": 30, "STA": 34},
    "prestige": {"POW": 32, "CON": 32, "EYE": 32, "SPD": 31, "DEF": 32, "ARM": 32, "CTL": 32, "STA": 31},
    "amateur": {"POW": 31, "CON": 31, "EYE": 31, "SPD": 31, "DEF": 31, "ARM": 31, "CTL": 31, "STA": 31},
}


def taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=TAIPEI).astimezone(timezone.utc)


def seed_synthetic_season(
    db: Session,
    *,
    seed: int = 20261219,
    slug: str = "bl16-synth",
    n_games: int = 20,
    players_per_game: int = 30,
    n_characters: int = 36,
    initial_game_status: str = "in_progress",
    life_enabled: bool = True,
    capabilities: dict[str, str] | None = None,
    with_challenges: bool = True,
    with_ref_pool: bool = False,
    season_year: int = 2026,
    season_name: str = "2026 合成春季",
) -> dict[str, Any]:
    """建立固定種子合成聯盟、賽季、球隊、球員、角色、比賽與完整攻守明細（可用於 finalize 測試或直接 final）。"""
    from app.core.security import hash_password
    from app.life.models import (
        LifeChallengeChoice,
        LifeCharacter,
        LifeLeagueSettings,
        LifeRefPlayer,
    )
    from app.life.rulesets import create_ruleset_version
    from app.models.game import BattingLine, Game, GameInning, GameLineup, PitchingLine
    from app.models.roster import Player, Season, SeasonRoster, Team
    from app.models.tenancy import League, LeagueMembership, User
    from app.services.position_seed import seed_default_positions

    rng = random.Random(seed)

    league = League(name=f"合成測試聯盟-{slug}", slug=slug, status="active", sport="baseball")
    db.add(league)
    db.flush()
    seed_default_positions(db, league.id, "baseball")
    db.flush()

    from app.models.roster import Position

    pos_by_code = {
        p.code: p.id
        for p in db.execute(select(Position).where(Position.league_id == league.id)).scalars().all()
    }
    pos_cycle = ["CF", "SS", "1B", "3B", "LF", "RF", "C", "2B", "P", "DH"]

    season = Season(league_id=league.id, year=season_year, name=season_name, is_current=True)
    db.add(season)
    db.flush()

    eff_caps = dict(capabilities or {})
    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=life_enabled,
        timezone="Asia/Taipei",
        capabilities=eff_caps,
    )
    db.add(settings)
    db.flush()

    if life_enabled:
        create_ruleset_version(
            db,
            league.id,
            "R1",
            effective_at=taipei_utc(season_year, 3, 1, 0, 0),
        )

    pw_hash = hash_password("SynthPass123!")
    admin = User(
        league_id=league.id,
        email=f"admin-{slug}@synth.invalid",
        password_hash=pw_hash,
        display_name=f"合成管理員-{slug}",
        role="admin",
        status="active",
    )
    db.add(admin)
    db.flush()
    db.add(LeagueMembership(user_id=admin.id, league_id=league.id, role="admin", status="active"))

    # 依角色總數決定球隊數（每隊約 18–25 人，至少 2 隊）
    per_side = max(9, players_per_game // 2)
    n_teams = max(2, (n_characters + per_side - 1) // per_side)
    if n_teams % 2 == 1:
        n_teams += 1

    teams: list[Team] = []
    for t_idx in range(n_teams):
        t = Team(league_id=league.id, name=f"合成隊{t_idx + 1:02d}", status="active")
        db.add(t)
        teams.append(t)
    db.flush()

    # 建立所有球員、使用者與確認創角角色
    players_per_team = max(per_side, (n_characters + n_teams - 1) // n_teams)
    team_players: dict[int, list[Player]] = {t.id: [] for t in teams}
    team_rosters: dict[int, list[SeasonRoster]] = {t.id: [] for t in teams}
    users: list[User] = []
    players: list[Player] = []
    characters: list[LifeCharacter] = []

    char_created = 0
    for t_idx, team in enumerate(teams):
        for slot in range(players_per_team):
            p_num = slot + 1
            p_global = t_idx * players_per_team + slot + 1
            is_char = char_created < n_characters
            u: User | None = None
            if is_char:
                u = User(
                    league_id=league.id,
                    email=f"u{p_global:04d}-{slug}@synth.invalid",
                    password_hash=pw_hash,
                    display_name=f"合成會員{p_global:04d}",
                    role="user",
                    status="active",
                )
                db.add(u)
                users.append(u)
            p = Player(
                league_id=league.id,
                team_id=team.id,
                name=f"合成球員{p_global:04d}",
                number=p_num,
                positions=pos_cycle[slot % len(pos_cycle)],
                status="active",
            )
            db.add(p)
            players.append(p)
            team_players[team.id].append(p)
            char_created += 1 if is_char else 0

    db.flush()

    # 綁定 user_id 與 membership
    for idx, u in enumerate(users):
        db.add(LeagueMembership(user_id=u.id, league_id=league.id, role="user", status="active"))
        players[idx].user_id = u.id
    db.flush()

    # 建立 SeasonRoster
    roster_by_player_id: dict[int, SeasonRoster] = {}
    for team in teams:
        for p in team_players[team.id]:
            r = SeasonRoster(
                league_id=league.id,
                season_id=season.id,
                team_id=team.id,
                player_id=p.id,
                number=p.number,
                positions=p.positions,
                status="active",
            )
            db.add(r)
            team_rosters[team.id].append(r)
            roster_by_player_id[p.id] = r
    db.flush()

    # 建立確認創角的 LifeCharacter
    activated_ts = taipei_utc(season_year, 3, 25, 10, 0)
    for idx in range(min(n_characters, len(players))):
        p = players[idx]
        origin = ORIGINS[idx % len(ORIGINS)]
        # 大多打者、約 1/5 投手、1/10 二刀流
        mod = idx % 10
        lineage = "two_way" if mod == 9 else ("pitcher" if mod in (7, 8) else "batter")
        base_attrs = dict(DEFAULT_ORIGIN_BASE[origin])
        # 固定種子小幅分配 16 點
        keys = list(base_attrs.keys())
        for _ in range(16):
            k = rng.choice(keys)
            base_attrs[k] += 1
        ch = LifeCharacter(
            league_id=league.id,
            season_id=season.id,
            player_id=p.id,
            status="active",
            version=1,
            origin_code=origin,
            lineage_code=lineage,
            initial_attributes=base_attrs,
            roll_log={"seed": seed, "idx": idx, "rolls": [6, 4, 3, 2, 1]},
            activated_at=activated_ts,
        )
        db.add(ch)
        characters.append(ch)
    db.flush()

    # 幫前 20 位角色建一筆開季挑戰選擇（模擬玩家日常選挑戰）
    if with_challenges and characters:
        targets = ("plate_appearance", "hit", "walk", "strikeout", "appearance")
        for idx, ch in enumerate(characters[: min(20, len(characters))]):
            db.add(
                LifeChallengeChoice(
                    league_id=league.id,
                    character_id=ch.id,
                    target_code=targets[idx % len(targets)],
                    selected_at=taipei_utc(season_year, 4, 1, 8, 0),
                    idempotency_key=f"synth-{slug}-ch-{idx}",
                )
            )
        db.flush()

    # 建立 n_games 場完整合規比賽（每場 players_per_game 人，含 7 局比分、雙方投打、跨隊核對吻合）
    games: list[Game] = []
    start_day = date(season_year, 4, 5)
    for g_idx in range(n_games):
        # 偶爾安排同日雙重賽（每 10 場安排 1 組）
        day_offset = (g_idx // 2) * 3 if (g_idx % 10 in (8, 9)) else g_idx * 2
        g_date = start_day + timedelta(days=day_offset)
        g_start = time(10, 0) if (g_idx % 10 == 8) else (time(14, 0) if (g_idx % 10 == 9) else time(13, 0))

        home_t = teams[(g_idx * 2) % n_teams]
        away_t = teams[(g_idx * 2 + 1) % n_teams]
        if home_t.id == away_t.id:
            away_t = teams[(g_idx * 2 + 1) % n_teams - 1]

        g = Game(
            league_id=league.id,
            season_id=season.id,
            code=f"S{g_idx + 1:03d}",
            game_date=g_date,
            start_time=g_start,
            home_team_id=home_t.id,
            away_team_id=away_t.id,
            status=initial_game_status,
            data_version=1,
            finalized_at=(taipei_utc(g_date.year, g_date.month, g_date.day, 17, 0) if initial_game_status == "final" else None),
        )
        db.add(g)
        db.flush()
        games.append(g)

        # 為兩隊各生成 per_side 人的打線（9 先發 + (per_side - 9) 代打替補）與 2 位投手
        side_totals: dict[int, dict[str, int]] = {}
        side_rosters_used: dict[int, list[SeasonRoster]] = {}
        for side_team in (home_t, away_t):
            pool = team_rosters[side_team.id]
            rot = (g_idx * 3) % len(pool)
            ordered = pool[rot:] + pool[:rot]
            chosen = ordered[:per_side]
            side_rosters_used[side_team.id] = chosen

            tot_h = 0
            tot_hr = 0
            tot_bb = 0
            tot_hp = 0
            tot_so = 0
            tot_r = 0
            tot_pa = 0
            for slot_i, roster in enumerate(chosen):
                bat_order = (slot_i % 9) + 1
                sub_index = slot_i // 9
                is_sub = sub_index > 0
                ab = 1 if is_sub else rng.choice((3, 4))
                bb = 0 if is_sub else (1 if rng.random() < 0.25 else 0)
                hp = 0
                sh = 1 if (not is_sub and rng.random() < 0.1) else 0
                sf = 0
                h = rng.randint(0, min(ab, 2 if not is_sub else 1))
                b2 = 1 if (h >= 1 and rng.random() < 0.25) else 0
                b3 = 1 if (h - b2 >= 1 and rng.random() < 0.05) else 0
                hr = 1 if (h - b2 - b3 >= 1 and rng.random() < 0.12) else 0
                so = rng.randint(0, ab - h)
                r_val = 1 if (h >= 1 and rng.random() < 0.45) else 0
                rbi_val = r_val
                sb_val = 1 if (h >= 1 and rng.random() < 0.2) else 0
                pa = ab + bb + hp + sh + sf

                pos_code = pos_cycle[slot_i % len(pos_cycle)]
                lineup = GameLineup(
                    league_id=league.id,
                    game_id=g.id,
                    team_id=side_team.id,
                    roster_id=roster.id,
                    bat_order=bat_order,
                    sub_index=sub_index,
                    is_pinch=is_sub,
                    number_snapshot=roster.number,
                    position_id=pos_by_code.get(pos_code),
                )
                db.add(lineup)
                db.flush()
                db.add(
                    BattingLine(
                        league_id=league.id,
                        lineup_id=lineup.id,
                        ab=ab,
                        bb=bb,
                        hp=hp,
                        sh=sh,
                        sf=sf,
                        r=r_val,
                        h=h,
                        b2=b2,
                        b3=b3,
                        hr=hr,
                        rbi=rbi_val,
                        so=so,
                        sb=sb_val,
                        cs=0,
                        e=0,
                    )
                )
                tot_h += h
                tot_hr += hr
                tot_bb += bb
                tot_hp += hp
                tot_so += so
                tot_r += r_val
                tot_pa += pa

            side_totals[side_team.id] = {
                "h": tot_h,
                "hr": tot_hr,
                "bb": tot_bb,
                "hp": tot_hp,
                "so": tot_so,
                "r": tot_r,
                "pa": tot_pa,
            }

        # 依兩隊總得分寫入 7 局 GameInning（與個人得分合計一致，確保通過所有跨隊檢核）
        home_r = side_totals[home_t.id]["r"]
        away_r = side_totals[away_t.id]["r"]
        for inn in range(1, 8):
            hr_i = home_r if inn == 3 else 0
            ar_i = away_r if inn == 2 else 0
            db.add(
                GameInning(
                    league_id=league.id,
                    game_id=g.id,
                    inning_no=inn,
                    home_runs=hr_i,
                    away_runs=ar_i,
                )
            )

        # 兩隊各 2 名投手，合計精準對齊對方打線（21 outs = 7 局）
        for pitch_team, opp_team in ((home_t, away_t), (away_t, home_t)):
            opp = side_totals[opp_team.id]
            p_rosters = side_rosters_used[pitch_team.id]
            p1, p2 = p_rosters[-1], p_rosters[-2]
            bf1 = opp["pa"] // 2
            bf2 = opp["pa"] - bf1
            h1 = opp["h"] // 2
            h2 = opp["h"] - h1
            hr1 = opp["hr"] // 2
            hr2 = opp["hr"] - hr1
            bb1 = opp["bb"] // 2
            bb2 = opp["bb"] - bb1
            so1 = opp["so"] // 2
            so2 = opp["so"] - so1
            r1 = opp["r"] // 2
            r2 = opp["r"] - r1
            db.add_all(
                [
                    PitchingLine(
                        league_id=league.id,
                        game_id=g.id,
                        team_id=pitch_team.id,
                        roster_id=p1.id,
                        seq=1,
                        outs=12,
                        bf=bf1,
                        h=h1,
                        hr=hr1,
                        bb=bb1,
                        hp=0,
                        so=so1,
                        r=r1,
                        er=r1,
                    ),
                    PitchingLine(
                        league_id=league.id,
                        game_id=g.id,
                        team_id=pitch_team.id,
                        roster_id=p2.id,
                        seq=2,
                        outs=9,
                        bf=bf2,
                        h=h2,
                        hr=hr2,
                        bb=bb2,
                        hp=0,
                        so=so2,
                        r=r2,
                        er=r2,
                    ),
                ]
            )
        # 指定主隊第一棒為 MVP
        g.mvp_roster_id = side_rosters_used[home_t.id][0].id
        db.flush()

    # 可選寫入 12 名虛構合成參照球員（打者 12 + 投手 12）
    if with_ref_pool:
        for i in range(1, 13):
            db.add(
                LifeRefPlayer(
                    source="bl16_synth_pool",
                    pool_tier="base" if i <= 10 else "expanded",
                    display_name=f"合成風格範本打{i:02d}",
                    data_season="2025",
                    player_type="batter",
                    stats={
                        "pa": 50,
                        "ab": 42,
                        "h": 8 + i,
                        "b2": i % 5,
                        "b3": i % 2,
                        "hr": i // 3,
                        "so": max(2, 14 - i),
                        "bb": 4 + (i % 6),
                        "sb": i % 6,
                    },
                    positions=[pos_cycle[i % 8]],
                    allowed_uses=["personal_view"],
                    enabled=True,
                )
            )
            db.add(
                LifeRefPlayer(
                    source="bl16_synth_pool",
                    pool_tier="base" if i <= 10 else "expanded",
                    display_name=f"合成風格範本投{i:02d}",
                    data_season="2025",
                    player_type="pitcher",
                    stats={
                        "outs": 36 + i * 3,
                        "bf": 52 + i * 4,
                        "so": 8 + i,
                        "bb": 3 + (i % 4),
                        "hp": 0,
                        "h": 9 + (i % 5),
                        "appearances": 6,
                    },
                    positions=["P"],
                    allowed_uses=["personal_view"],
                    enabled=True,
                )
            )
        db.flush()

    return {
        "league_id": league.id,
        "season_id": season.id,
        "admin_id": admin.id,
        "team_ids": [t.id for t in teams],
        "user_ids": [u.id for u in users],
        "player_ids": [p.id for p in players],
        "character_ids": [c.id for c in characters],
        "game_ids": [g.id for g in games],
    }


def run_synthetic_shadow_trial() -> dict[str, Any]:
    """在獨立暫存庫執行完整一季合成影子試算（創角→逐場結算→改判→封季→報告）。"""
    import os
    from sqlalchemy import create_engine, func
    from sqlalchemy.orm import sessionmaker

    from _env import isolated_temp_db

    with isolated_temp_db("shadow") as env_info:
        os.environ["DATABASE_URL"] = env_info["db_url"]
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ["MEDIA_LOCAL_DIR"] = env_info["media_dir"]
        os.environ["LIFE_ENABLED"] = "true"

        from app.core import config as core_config
        from app.life.models import (
            LifeBadge,
            LifeChallengeResult,
            LifeCharacter,
            LifeCharacterState,
            LifeGameResult,
            LifeSeasonSummary,
        )
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
        )
        from app.life.worker import run_worker_once_in_session
        from app.models.game import BattingLine, Game, GameLineup
        from app.models.roster import Season

        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20261219,
                slug="shadow-s1",
                n_games=20,
                players_per_game=30,
                n_characters=36,
                initial_game_status="final",
                life_enabled=True,
                capabilities={
                    "reliable_start_time": "complete",
                    "reliable_doubleheader_order": "complete",
                    "batting_extra_base": "complete",
                    "batting_bb_separate": "complete",
                    "batting_steals": "complete",
                    "batting_sacrifices": "complete",
                    "pitching_bf_control": "complete",
                    "game_mvp": "complete",
                },
                with_challenges=True,
                with_ref_pool=True,
            )
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(info["league_id"])
            core_config.get_settings.cache_clear()
            db.commit()

            # 1. 跑一輪完整結算（20 場 × 30 人）
            t1 = taipei_utc(2026, 6, 1, 12, 0)
            cyc1 = run_worker_once_in_session(db, now=t1)
            db.commit()

            # 2. 改判第 1 場的一筆打擊紀錄（模擬賽後修訂）
            g1 = db.get(Game, info["game_ids"][0])
            assert g1 is not None
            bl = db.execute(
                select(BattingLine)
                .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                .where(GameLineup.game_id == g1.id)
                .order_by(BattingLine.id.asc())
                .limit(1)
            ).scalar_one()
            bl.h = min(bl.ab, bl.h + 1)
            g1.data_version += 1
            db.commit()
            cyc_rev = run_worker_once_in_session(db, now=t1 + timedelta(hours=1))
            db.commit()

            # 3. 封季並產出年度球探報告
            season = db.get(Season, info["season_id"])
            assert season is not None
            lock_season_for_close(db, league_id=info["league_id"], season_id=season.id)
            chk = evaluate_season_close_check(db, league_id=info["league_id"], season=season)
            assert chk.can_close, f"封季被擋：{chk.blockers}"
            close_ts = t1 + timedelta(hours=2)
            execute_season_close(
                db,
                league_id=info["league_id"],
                season=season,
                actor_id=info["admin_id"],
                reason="BL16 合成影子試算封季",
                accepted_exceptions=[],
                idempotency_key="shadow-close-1",
                request_fingerprint=compute_close_request_fingerprint(
                    season_id=season.id, reason="BL16 合成影子試算封季", accepted_exceptions=[]
                ),
                check=chk,
                now=close_ts,
            )
            db.commit()
            cyc_close = run_worker_once_in_session(db, now=close_ts + timedelta(minutes=1))
            db.commit()

            # 4. 彙總影子試算分布指標（陣營成長差距、屬性分布、徽章、挑戰、報告）
            chars = db.execute(
                select(LifeCharacter).where(LifeCharacter.league_id == info["league_id"])
            ).scalars().all()
            states = {
                s.character_id: s
                for s in db.execute(
                    select(LifeCharacterState).where(LifeCharacterState.league_id == info["league_id"])
                ).scalars().all()
            }
            by_origin: dict[str, list[float]] = {o: [] for o in ORIGINS}
            max_attr_val = Decimal("0")
            for c in chars:
                st = states.get(c.id)
                if st is None or not c.initial_attributes:
                    continue
                total_gain = sum(
                    Decimal(str(st.current_attributes[k])) - Decimal(str(c.initial_attributes[k]))
                    for k in c.initial_attributes
                )
                for k, v in st.current_attributes.items():
                    dv = Decimal(str(v))
                    if dv > max_attr_val:
                        max_attr_val = dv
                by_origin[c.origin_code or "unknown"].append(float(total_gain))

            origin_summary = {
                o: {
                    "count": len(vals),
                    "avg_total_gain": round(sum(vals) / len(vals), 2) if vals else 0.0,
                    "min_gain": round(min(vals), 2) if vals else 0.0,
                    "max_gain": round(max(vals), 2) if vals else 0.0,
                }
                for o, vals in by_origin.items()
            }
            card_cnt = db.execute(
                select(func.count()).select_from(LifeGameResult).where(LifeGameResult.league_id == info["league_id"])
            ).scalar_one()
            badge_cnt = db.execute(
                select(func.count())
                .select_from(LifeBadge)
                .where(LifeBadge.league_id == info["league_id"], LifeBadge.superseded_at.is_(None))
            ).scalar_one()
            ch_statuses = dict(
                db.execute(
                    select(LifeChallengeResult.status, func.count())
                    .where(LifeChallengeResult.league_id == info["league_id"])
                    .group_by(LifeChallengeResult.status)
                ).all()
            )
            sum_cnt = db.execute(
                select(func.count())
                .select_from(LifeSeasonSummary)
                .where(LifeSeasonSummary.league_id == info["league_id"])
            ).scalar_one()
            matched_cnt = sum(
                1
                for s in db.execute(
                    select(LifeSeasonSummary).where(LifeSeasonSummary.league_id == info["league_id"])
                ).scalars().all()
                if any(t.get("outcome") == "matched" for t in (s.content.get("style") or {}).get("tracks", ()))
            )

        engine.dispose()
        return {
            "seed": 20261219,
            "n_games": 20,
            "players_per_game": 30,
            "n_characters": 36,
            "jobs_initial_settle": len(cyc1.results),
            "jobs_after_revision": len(cyc_rev.results),
            "jobs_after_close": len(cyc_close.results),
            "total_cards": int(card_cnt),
            "active_badges": int(badge_cnt),
            "challenge_results_by_status": {str(k): int(v) for k, v in ch_statuses.items()},
            "summaries_generated": int(sum_cnt),
            "summaries_with_template_match": matched_cnt,
            "max_single_attribute": str(max_attr_val),
            "origin_growth_comparison": origin_summary,
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shadow-trial", action="store_true")
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()
    if args.shadow_trial:
        res = run_synthetic_shadow_trial()
        text_out = json.dumps(res, ensure_ascii=False, indent=2)
        print(text_out)
        if args.out:
            Path(args.out).write_text(text_out + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
