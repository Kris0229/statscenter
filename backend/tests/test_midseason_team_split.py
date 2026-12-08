"""Midseason team split: finalize + MV refresh + leaderboards + player per_season (SPEC §5.2/§5.4, TASKS T17).

Without a transfer endpoint yet (T18), constructs a player with finalized games
for two different teams within the same season directly via ORM (inactive
season_roster for Team A + active season_roster for Team B) and drives real
finalize / leaderboard / player stats endpoints.
"""
from datetime import date

from app.models import Game, GameInning, Player, Season, SeasonRoster, Team
from tests.conftest import (
    auth_headers,
    make_batting_line,
    make_league,
    make_lineup,
    make_pitching_line,
    make_season_roster,
    make_user,
)


def _setup_midseason_split(client, db_session):
    """Build a season where `split_player` plays G1 for Team A (inactive roster)
    and G2 for Team B (active roster) — both batting and pitching — plus a peer
    player on Team C so leaderboard ranking & ties are exercised too."""
    league = make_league(db_session, name="Midseason Split", slug="midseason-split")
    admin = make_user(db_session, email="admin@split.test", role="admin", league_id=league.id)
    season = Season(
        league_id=league.id, year=2026, name="2026", innings_per_game=7, is_current=True,
    )
    team_a = Team(league_id=league.id, name="Team A")
    team_b = Team(league_id=league.id, name="Team B")
    team_c = Team(league_id=league.id, name="Team C")
    db_session.add_all([season, team_a, team_b, team_c])
    db_session.flush()

    split_player = Player(league_id=league.id, team_id=team_b.id, name="Split Star", number=10)
    peer = Player(league_id=league.id, team_id=team_c.id, name="Peer C", number=5)
    db_session.add_all([split_player, peer])
    db_session.flush()

    # Team A roster (inactive after midseason move) + Team B roster (active)
    roster_a = SeasonRoster(
        league_id=league.id, season_id=season.id, team_id=team_a.id,
        player_id=split_player.id, number=10, status="inactive",
    )
    roster_b = SeasonRoster(
        league_id=league.id, season_id=season.id, team_id=team_b.id,
        player_id=split_player.id, number=10, status="active",
    )
    db_session.add_all([roster_a, roster_b])
    db_session.flush()
    roster_c = make_season_roster(
        db_session, league_id=league.id, season=season, team=team_c, player=peer,
    )

    # Game 1: Team A vs Team C — Split Star plays for Team A
    # Batting: ab=4, h=3, hr=1, r=2, rbi=2 (avg=.750)
    # Pitching: outs=15 (5.0 IP), h=2, r=1, er=1, bb=1, so=4, ab=5, gs=True, is_win=True (ERA=1.40)
    g1 = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 4, 1),
        home_team_id=team_a.id, away_team_id=team_c.id, status="in_progress", code="SP1",
    )
    db_session.add(g1)
    db_session.flush()
    lu1_a = make_lineup(db_session, game=g1, team=team_a, roster=roster_a, bat_order=1)
    lu1_c = make_lineup(db_session, game=g1, team=team_c, roster=roster_c, bat_order=1)
    make_batting_line(db_session, lineup=lu1_a, ab=4, h=3, hr=1, r=2, rbi=2)
    make_batting_line(db_session, lineup=lu1_c, ab=5, bb=1, h=2, r=1, rbi=1, so=4)
    make_pitching_line(
        db_session, game=g1, team=team_a, roster=roster_a,
        outs=15, h=2, r=1, er=1, bb=1, so=4, ab=5, gs=True, is_win=True,
    )
    make_pitching_line(
        db_session, game=g1, team=team_c, roster=roster_c,
        outs=18, h=3, hr=1, r=2, er=2, ab=4, gs=True, is_loss=True,
    )
    db_session.add(GameInning(league_id=league.id, game_id=g1.id, inning_no=1, away_runs=1, home_runs=2))

    # Game 2: Team B vs Team C — Split Star now plays for Team B
    # Batting: ab=4, h=1, b2=1, r=1, rbi=1, so=1 (avg=.250) -> season merged: ab=8, h=4, hr=1, b2=1 -> avg=.500
    # Pitching: outs=6 (2.0 IP), h=3, r=2, er=2, bb=1, so=2, ab=5 -> season merged: outs=21 (7.0 IP), er=3 -> ERA=3.00
    g2 = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=team_b.id, away_team_id=team_c.id, status="in_progress", code="SP2",
    )
    db_session.add(g2)
    db_session.flush()
    lu2_b = make_lineup(db_session, game=g2, team=team_b, roster=roster_b, bat_order=1)
    lu2_c = make_lineup(db_session, game=g2, team=team_c, roster=roster_c, bat_order=1)
    make_batting_line(db_session, lineup=lu2_b, ab=4, h=1, b2=1, r=1, rbi=1, so=1)
    make_batting_line(db_session, lineup=lu2_c, ab=5, bb=1, h=3, r=2, rbi=2, so=2)
    make_pitching_line(
        db_session, game=g2, team=team_b, roster=roster_b,
        outs=6, h=3, r=2, er=2, bb=1, so=2, ab=5, is_loss=True,
    )
    make_pitching_line(
        db_session, game=g2, team=team_c, roster=roster_c,
        outs=18, h=1, r=1, er=1, so=1, ab=4, gs=True, is_win=True,
    )
    db_session.add(GameInning(league_id=league.id, game_id=g2.id, inning_no=1, away_runs=2, home_runs=1))
    db_session.commit()

    headers = auth_headers(admin)
    for g in (g1, g2):
        resp = client.post(
            f"/api/v1/games/{g.id}/finalize",
            json={"data_version": g.data_version},
            headers={**headers, "Idempotency-Key": f"split-{g.id}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["needs_confirmation"] is False, resp.json()["checks"]

    return {
        "headers": headers,
        "season": season,
        "team_a": team_a,
        "team_b": team_b,
        "team_c": team_c,
        "split_player": split_player,
        "peer": peer,
    }


def test_finalize_and_leaderboards_handle_midseason_two_team_rows(client, db_session) -> None:
    fx = _setup_midseason_split(client, db_session)
    headers = fx["headers"]
    sid = fx["season"].id
    split_id = fx["split_player"].id
    peer_id = fx["peer"].id

    # Batting leaderboard: Split Star appears twice (once for Team A, once for Team B) with accurate stats & ranks.
    bat_all = client.get(
        f"/api/v1/leaderboards/batting?season_id={sid}&sort=h&order=desc&qualified=false",
        headers=headers,
    )
    assert bat_all.status_code == 200
    bat_rows = bat_all.json()
    split_bat = [r for r in bat_rows if r["player_id"] == split_id]
    assert len(split_bat) == 2
    by_team = {r["team_id"]: r for r in split_bat}
    assert by_team[fx["team_a"].id]["h"] == 3 and by_team[fx["team_a"].id]["avg"] == 0.75
    assert by_team[fx["team_b"].id]["h"] == 1 and by_team[fx["team_b"].id]["avg"] == 0.25

    # Peer C has 5 hits (2 + 3) -> rank 1; Split Star Team A has 3 hits -> rank 2; Split Star Team B has 1 hit -> rank 3.
    ranks = {(r["player_id"], r["team_id"]): r["rank"] for r in bat_rows}
    assert ranks[(peer_id, fx["team_c"].id)] == 1
    assert ranks[(split_id, fx["team_a"].id)] == 2
    assert ranks[(split_id, fx["team_b"].id)] == 3

    # team_id filter returns only the corresponding team's row for Split Star.
    bat_team_a = client.get(
        f"/api/v1/leaderboards/batting?season_id={sid}&team_id={fx['team_a'].id}&qualified=false",
        headers=headers,
    ).json()
    assert len(bat_team_a) == 1
    assert bat_team_a[0]["player_id"] == split_id and bat_team_a[0]["team_id"] == fx["team_a"].id
    assert bat_team_a[0]["h"] == 3

    bat_team_b = client.get(
        f"/api/v1/leaderboards/batting?season_id={sid}&team_id={fx['team_b'].id}&qualified=false",
        headers=headers,
    ).json()
    assert len(bat_team_b) == 1
    assert bat_team_b[0]["player_id"] == split_id and bat_team_b[0]["team_id"] == fx["team_b"].id
    assert bat_team_b[0]["h"] == 1

    # Pitching leaderboard: Split Star appears twice (Team A ERA=1.40, Team B ERA=7.00),
    # and team_id filter isolates each stint.
    pit_all = client.get(
        f"/api/v1/leaderboards/pitching?season_id={sid}&sort=era&order=asc&qualified=false",
        headers=headers,
    ).json()
    split_pit = [r for r in pit_all if r["player_id"] == split_id]
    assert len(split_pit) == 2
    pit_by_team = {r["team_id"]: r for r in split_pit}
    assert pit_by_team[fx["team_a"].id]["outs"] == 15 and pit_by_team[fx["team_a"].id]["era"] == 1.4
    assert pit_by_team[fx["team_b"].id]["outs"] == 6 and pit_by_team[fx["team_b"].id]["era"] == 7.0

    # Ranks by ERA asc: Team A (1.40) -> 1, Peer C (1.75: 3 ER / 36 outs = 12 IP, 3*7/12 = 1.75) -> 2, Team B (7.00) -> 3.
    pit_ranks = {(r["player_id"], r["team_id"]): r["rank"] for r in pit_all}
    assert pit_ranks[(split_id, fx["team_a"].id)] == 1
    assert pit_ranks[(peer_id, fx["team_c"].id)] == 2
    assert pit_ranks[(split_id, fx["team_b"].id)] == 3

    pit_team_b = client.get(
        f"/api/v1/leaderboards/pitching?season_id={sid}&team_id={fx['team_b'].id}&qualified=false",
        headers=headers,
    ).json()
    assert len(pit_team_b) == 1
    assert pit_team_b[0]["team_id"] == fx["team_b"].id and pit_team_b[0]["outs"] == 6


def test_player_per_season_sums_both_teams_and_recomputes_rates(client, db_session) -> None:
    fx = _setup_midseason_split(client, db_session)
    resp = client.get(f"/api/v1/players/{fx['split_player'].id}/stats", headers=fx["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # Only ONE per_season row for the 2026 season, combining Team A + Team B totals.
    assert len(body["per_season"]) == 1
    season_line = body["per_season"][0]
    assert season_line["season_id"] == fx["season"].id

    bat = season_line["batting"]
    assert bat["g"] == 2
    assert bat["pa"] == 8
    assert bat["ab"] == 8
    assert bat["h"] == 4
    assert bat["b2"] == 1
    assert bat["hr"] == 1
    assert bat["r"] == 3
    assert bat["rbi"] == 3
    assert bat["so"] == 1
    # Rates computed from summed totals: AVG = 4/8 = .500, SLG = (2 + 2 + 4)/8 = 1.000, OPS = 1.500
    assert bat["avg"] == 0.5
    assert bat["obp"] == 0.5
    assert bat["slg"] == 1.0
    assert bat["ops"] == 1.5
    assert bat["team_id"] is None

    pit = season_line["pitching"]
    assert pit["g"] == 2
    assert pit["gs"] == 1
    assert pit["w"] == 1
    assert pit["l"] == 1
    assert pit["outs"] == 21  # 15 + 6 = 7.0 IP
    assert pit["h"] == 5      # 2 + 3
    assert pit["bb"] == 2     # 1 + 1
    assert pit["er"] == 3     # 1 + 2
    assert pit["so"] == 6     # 4 + 2
    # Rates computed from summed totals: ERA = 3*7/7 = 3.00, WHIP = (2+5)/7 = 1.00, OPPAVG = 5/10 = .500
    assert pit["era"] == 3.0
    assert pit["whip"] == 1.0
    assert pit["oppavg"] == 0.5
    assert pit["team_id"] is None
