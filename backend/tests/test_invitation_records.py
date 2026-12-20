"""T43: league admins view and revoke their league's invitations per team;
the list never exposes a token; a used invitation cannot be revoked."""
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import invitations as invitations_api
from app.core.security import create_access_token, hash_password
from app.main import app as fastapi_app
from app.models import Invitation, League, Player, Team, User
from app.services.memberships import add_membership
from tests.conftest import auth_headers, make_league, make_user


def _league(db_session, suffix: str):
    league = make_league(db_session, name=f"邀請紀錄 {suffix}", slug=f"t43-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@t43-{suffix.lower()}.test", role="admin",
        league_id=league.id, display_name=f"管理員{suffix}",
    )
    team = Team(league_id=league.id, name=f"{suffix} 隊")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name=f"球員{suffix}", number=7)
    db_session.add(player)
    db_session.commit()
    return league, admin, team, player


def test_admin_lists_team_invitations_with_names_and_no_token(client, db_session) -> None:
    _, admin, team, player = _league(db_session, "A")
    h = auth_headers(admin)
    p_inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=h).json()
    c_inv = client.post(f"/api/v1/teams/{team.id}/invitations/captain", headers=h).json()
    assert "token" in p_inv  # the creation response still carries the one-time link

    resp = client.get(f"/api/v1/teams/{team.id}/invitations", headers=h)
    assert resp.status_code == 200
    rows = resp.json()
    assert [r["id"] for r in rows] == [c_inv["id"], p_inv["id"]]  # newest first
    for r in rows:
        assert "token" not in r
        assert r["created_by_name"] == "管理員A"
        assert r["status"] == "pending"
        assert r["team_id"] == team.id
        assert r["expires_at"]
    captain_row, player_row = rows
    assert captain_row["role"] == "power" and captain_row["player_name"] is None
    assert player_row["role"] == "user" and player_row["player_name"] == "球員A"
    assert p_inv["token"] not in resp.text


def test_own_captain_still_lists_and_revokes_player_invitations(client, db_session) -> None:
    league, admin, team, player = _league(db_session, "B")
    captain = make_user(
        db_session, email="cap@t43-b.test", role="power", league_id=league.id, display_name="隊管B",
    )
    team.captain_user_id = captain.id
    db_session.commit()
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(captain),
    ).json()

    rows = client.get(f"/api/v1/teams/{team.id}/invitations", headers=auth_headers(captain)).json()
    assert [r["id"] for r in rows] == [created["id"]]
    assert rows[0]["created_by_name"] == "隊管B"
    assert "token" not in rows[0]

    assert client.delete(f"/api/v1/invitations/{created['id']}", headers=auth_headers(captain)).status_code == 204
    db_session.expire_all()
    assert db_session.get(Invitation, created["id"]).status == "revoked"


def test_admin_cannot_see_or_revoke_other_leagues_invitations(client, db_session) -> None:
    _, admin_a, team_a, player_a = _league(db_session, "C")
    _, admin_b, _team_b, _player_b = _league(db_session, "D")
    created = client.post(
        f"/api/v1/players/{player_a.id}/invitations", headers=auth_headers(admin_a),
    ).json()

    assert client.get(f"/api/v1/teams/{team_a.id}/invitations", headers=auth_headers(admin_b)).status_code == 404
    assert client.delete(f"/api/v1/invitations/{created['id']}", headers=auth_headers(admin_b)).status_code == 404
    db_session.expire_all()
    assert db_session.get(Invitation, created["id"]).status == "pending"


def test_used_invitation_cannot_be_revoked(client, db_session) -> None:
    _, admin, _team, player = _league(db_session, "E")
    created = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin)).json()
    accepted = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json={"email": "newplayer@t43-e.test", "password": "pw123456"},
    )
    assert accepted.status_code == 200

    resp = client.delete(f"/api/v1/invitations/{created['id']}", headers=auth_headers(admin))
    assert resp.status_code == 409
    assert resp.json()["detail"] == "invitation has already been used"
    db_session.expire_all()
    inv = db_session.get(Invitation, created["id"])
    assert inv.status == "accepted"
    assert db_session.get(Player, player.id).user_id is not None

    rows = client.get(f"/api/v1/teams/{player.team_id}/invitations", headers=auth_headers(admin)).json()
    assert rows[0]["status"] == "accepted" and rows[0]["accepted_at"] is not None


def test_expired_unused_invitation_can_still_be_revoked(client, db_session) -> None:
    _, admin, _team, player = _league(db_session, "F")
    created = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin)).json()
    inv = db_session.get(Invitation, created["id"])
    inv.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    assert client.delete(f"/api/v1/invitations/{created['id']}", headers=auth_headers(admin)).status_code == 204


def test_super_admin_and_players_cannot_list_or_revoke(client, db_session) -> None:
    league, admin, team, player = _league(db_session, "G")
    created = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin)).json()
    sa = make_user(db_session, email="sa@t43-g.test", role="super_admin", league_id=None)
    member = make_user(db_session, email="member@t43-g.test", role="user", league_id=league.id)
    db_session.commit()

    for who in (sa, member):
        assert client.get(f"/api/v1/teams/{team.id}/invitations", headers=auth_headers(who)).status_code == 403
        assert client.delete(f"/api/v1/invitations/{created['id']}", headers=auth_headers(who)).status_code == 403
    db_session.expire_all()
    assert db_session.get(Invitation, created["id"]).status == "pending"


# --- revoke vs accept on two real connections (T43 fix 1) -------------------
# Both endpoints lock the invitation row FOR UPDATE, so whichever reads it
# first wins and the other sees the result: never "revoked but accepted" and
# never "accepted, then overwritten as revoked".

RACE_PASSWORD = "RacePassword1!"


@contextmanager
def _committed_invitation(db_engine, suffix: str):
    """A committed league, admin, team, player and pending player invitation,
    visible to separate connections; everything is deleted afterwards."""
    with Session(bind=db_engine) as s:
        league = League(name=f"T43 並發 {suffix}", slug=f"t43-race-{suffix}")
        s.add(league)
        s.flush()
        admin = User(email=f"admin@t43-race-{suffix}.test", role="admin", league_id=league.id,
                     password_hash=hash_password(RACE_PASSWORD), display_name="並發管理員")
        s.add(admin)
        s.flush()
        add_membership(s, admin.id, league.id, "admin")
        team = Team(league_id=league.id, name="並發隊")
        s.add(team)
        s.flush()
        player = Player(league_id=league.id, team_id=team.id, name="並發球員", number=9)
        s.add(player)
        s.flush()
        invitation = Invitation(
            league_id=league.id, team_id=team.id, player_id=player.id, role="user",
            token=secrets.token_urlsafe(24), created_by_user_id=admin.id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
        s.add(invitation)
        s.commit()
        world = {
            "league": league.id, "player": player.id, "team": team.id, "admin": admin.id,
            "invitation": invitation.id, "token": invitation.token,
            "invitee": f"invitee@t43-race-{suffix}.test",
            "admin_headers": {
                "Authorization": "Bearer " + create_access_token(
                    user_id=admin.id, role="admin", league_id=league.id,
                    token_version=admin.token_version,
                ),
                "X-Requested-With": "statscenter",
            },
        }
    try:
        yield world
    finally:
        with db_engine.begin() as conn:
            conn.execute(text("UPDATE players SET user_id = NULL WHERE id = :p"), {"p": world["player"]})
            conn.execute(text("DELETE FROM invitations WHERE league_id = :l"), {"l": world["league"]})
            conn.execute(text("DELETE FROM players WHERE id = :p"), {"p": world["player"]})
            conn.execute(text("DELETE FROM teams WHERE id = :t"), {"t": world["team"]})
            users = "SELECT id FROM users WHERE id = :a OR email = :e"
            params = {"a": world["admin"], "e": world["invitee"]}
            conn.execute(text(f"DELETE FROM refresh_tokens WHERE user_id IN ({users})"), params)
            conn.execute(text(f"DELETE FROM league_memberships WHERE user_id IN ({users})"), params)
            conn.execute(text("DELETE FROM users WHERE id = :a OR email = :e"), params)
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), {"l": world["league"]})


def _pause_once_after(monkeypatch, name: str, seconds: float = 0.8) -> threading.Event:
    """invitations_api.<name> sleeps once after running, while its request
    still holds the invitation row lock; the event is set when it starts."""
    original = getattr(invitations_api, name)
    started = threading.Event()

    def paused(*args, **kwargs):
        result = original(*args, **kwargs)
        if not started.is_set():
            started.set()
            time.sleep(seconds)
        return result

    monkeypatch.setattr(invitations_api, name, paused)
    return started


def _in_thread(fn):
    out: list = []
    thread = threading.Thread(target=lambda: out.append(fn()))
    thread.start()
    return thread, out


def _final_state(db_engine, world) -> dict:
    with db_engine.connect() as conn:
        inv = conn.execute(text(
            "SELECT status, accepted_at, accepted_by_user_id FROM invitations WHERE id = :i"),
            {"i": world["invitation"]}).one()
        bound = conn.execute(text("SELECT user_id FROM players WHERE id = :p"),
                             {"p": world["player"]}).scalar_one()
        invitee = conn.execute(text("SELECT count(*) FROM users WHERE email = :e"),
                               {"e": world["invitee"]}).scalar_one()
    return {"status": inv.status, "accepted_at": inv.accepted_at,
            "accepted_by": inv.accepted_by_user_id, "player_user": bound, "invitee_accounts": invitee}


def _accept(world):
    return TestClient(fastapi_app).post(
        f"/api/v1/invitations/{world['token']}/accept",
        json={"email": world["invitee"], "password": RACE_PASSWORD},
    )


def _revoke(world):
    return TestClient(fastapi_app).delete(
        f"/api/v1/invitations/{world['invitation']}", headers=world["admin_headers"],
    )


def test_revoke_during_an_accept_waits_and_is_refused(db_engine, migrated_schema, monkeypatch) -> None:
    """Accept has read 'pending' and is hashing the password when the admin
    revokes: the revoke waits for the accept, then sees it used (409)."""
    with _committed_invitation(db_engine, "a") as world:
        paused = _pause_once_after(monkeypatch, "hash_password")
        accept_thread, accept_out = _in_thread(lambda: _accept(world))
        assert paused.wait(10)
        revoke = _revoke(world)
        accept_thread.join(30)

        assert accept_out[0].status_code == 200, accept_out[0].text
        assert revoke.status_code == 409, revoke.text
        state = _final_state(db_engine, world)
        assert state["status"] == "accepted"
        assert state["accepted_at"] is not None
        assert state["player_user"] == state["accepted_by"] is not None


def test_accept_during_a_revoke_waits_and_is_refused(db_engine, migrated_schema, monkeypatch) -> None:
    """The revoke has read 'pending' but not committed when the invitee
    accepts: the accept waits, then sees it revoked (409) — no account, no
    binding, and the row is not left 'revoked' with an acceptance on it."""
    with _committed_invitation(db_engine, "b") as world:
        paused = _pause_once_after(monkeypatch, "_require_admin_or_own_captain")
        revoke_thread, revoke_out = _in_thread(lambda: _revoke(world))
        assert paused.wait(10)
        accept = _accept(world)
        revoke_thread.join(30)

        assert revoke_out[0].status_code == 204, revoke_out[0].text
        assert accept.status_code == 409, accept.text
        state = _final_state(db_engine, world)
        assert state == {"status": "revoked", "accepted_at": None, "accepted_by": None,
                         "player_user": None, "invitee_accounts": 0}
