from datetime import datetime, timedelta, timezone

from app.core.security import decode_token
from app.models import Player, Team, User
from tests.conftest import auth_headers, make_league, make_user


def _setup(db_session, suffix: str):
    league = make_league(db_session, name=f"Invite {suffix}", slug=f"invite-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@invite-{suffix.lower()}.test", role="admin", league_id=league.id,
    )
    team = Team(league_id=league.id, name=f"{suffix} Team")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name="Roster Player", number=4)
    db_session.add(player)
    db_session.flush()
    return league, admin, team, player


def _accept_body(email: str, password: str = "pw123456", display_name: str | None = None) -> dict:
    body = {"email": email, "password": password}
    if display_name is not None:
        body["display_name"] = display_name
    return body


# --- creating invitations ---

def test_admin_creates_captain_invitation(client, db_session) -> None:
    _, admin, team, _player = _setup(db_session, "A")

    resp = client.post(
        f"/api/v1/teams/{team.id}/invitations/captain", headers=auth_headers(admin),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["role"] == "power"
    assert body["team_id"] == team.id
    assert body["player_id"] is None
    assert body["status"] == "pending"
    assert body["token"]


def test_cannot_create_captain_invitation_if_team_already_has_captain(client, db_session) -> None:
    league, admin, team, _player = _setup(db_session, "B")
    captain = make_user(db_session, email="captain@invite-b.test", role="power", league_id=league.id)
    team.captain_user_id = captain.id
    db_session.flush()

    resp = client.post(
        f"/api/v1/teams/{team.id}/invitations/captain", headers=auth_headers(admin),
    )
    assert resp.status_code == 409


def test_power_cannot_create_captain_invitation(client, db_session) -> None:
    league, _admin, team, _player = _setup(db_session, "C")
    power = make_user(db_session, email="power@invite-c.test", role="power", league_id=league.id)

    resp = client.post(
        f"/api/v1/teams/{team.id}/invitations/captain", headers=auth_headers(power),
    )
    assert resp.status_code == 403


def test_admin_creates_player_invitation(client, db_session) -> None:
    _, admin, team, player = _setup(db_session, "D")

    resp = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["role"] == "user"
    assert body["player_id"] == player.id
    assert body["team_id"] == team.id


def test_own_captain_creates_player_invitation(client, db_session) -> None:
    league, _admin, team, player = _setup(db_session, "E")
    captain = make_user(db_session, email="captain@invite-e.test", role="power", league_id=league.id)
    team.captain_user_id = captain.id
    db_session.flush()

    resp = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(captain),
    )
    assert resp.status_code == 201


def test_other_teams_captain_cannot_invite_player(client, db_session) -> None:
    league, _admin, team, player = _setup(db_session, "F")
    other_team = Team(league_id=league.id, name="Other Team")
    db_session.add(other_team)
    db_session.flush()
    other_captain = make_user(
        db_session, email="othercap@invite-f.test", role="power", league_id=league.id,
    )
    other_team.captain_user_id = other_captain.id
    db_session.flush()

    resp = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(other_captain),
    )
    assert resp.status_code == 403


def test_cannot_invite_player_who_already_has_account(client, db_session) -> None:
    league, admin, _team, player = _setup(db_session, "G")
    existing = make_user(db_session, email="already@invite-g.test", role="user", league_id=league.id)
    player.user_id = existing.id
    db_session.flush()

    resp = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    )
    assert resp.status_code == 409


# --- preview ---

def test_preview_pending_invitation(client, db_session) -> None:
    _, admin, _team, player = _setup(db_session, "H")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    resp = client.get(f"/api/v1/invitations/{created['token']}/preview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is True
    assert body["league_name"] == "Invite H"
    assert body["team_name"] == "H Team"
    assert body["role"] == "user"
    assert body["player_name"] == "Roster Player"


def test_preview_unknown_token_is_invalid(client) -> None:
    resp = client.get("/api/v1/invitations/does-not-exist/preview")
    assert resp.status_code == 200
    assert resp.json() == {
        "valid": False, "reason": "not_found",
        "league_name": None, "team_name": None, "role": None, "player_name": None,
    }


def test_preview_expired_invitation(client, db_session) -> None:
    _, admin, _team, player = _setup(db_session, "I")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    from app.models import Invitation
    invitation = db_session.get(Invitation, created["id"])
    invitation.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.flush()

    resp = client.get(f"/api/v1/invitations/{created['token']}/preview")
    assert resp.json()["valid"] is False
    assert resp.json()["reason"] == "expired"


# --- accept ---

def test_accept_captain_invitation_creates_power_login(client, db_session) -> None:
    _, admin, team, _player = _setup(db_session, "J")
    created = client.post(
        f"/api/v1/teams/{team.id}/invitations/captain", headers=auth_headers(admin),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("newcaptain@invite-j.test", display_name="New Captain"),
    )
    assert resp.status_code == 200
    body = resp.json()
    claims = decode_token(body["access_token"], expected_type="access")
    assert claims["role"] == "power"

    db_session.refresh(team)
    new_user = db_session.query(User).filter(User.email == "newcaptain@invite-j.test").one()
    assert team.captain_user_id == new_user.id


def test_accept_player_invitation_defaults_display_name_to_player_name(client, db_session) -> None:
    _, admin, _team, player = _setup(db_session, "K")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("newplayer@invite-k.test"),
    )
    assert resp.status_code == 200
    claims = decode_token(resp.json()["access_token"], expected_type="access")
    assert claims["role"] == "user"

    db_session.refresh(player)
    new_user = db_session.query(User).filter(User.email == "newplayer@invite-k.test").one()
    assert player.user_id == new_user.id
    assert new_user.display_name == "Roster Player"


def test_accept_invitation_twice_is_conflict(client, db_session) -> None:
    _, admin, _team, player = _setup(db_session, "L")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()
    first = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("first@invite-l.test"),
    )
    assert first.status_code == 200

    second = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("second@invite-l.test"),
    )
    assert second.status_code == 409


def test_accept_invitation_duplicate_email_is_conflict(client, db_session) -> None:
    league, admin, _team, player = _setup(db_session, "M")
    make_user(db_session, email="taken@invite-m.test", role="user", league_id=league.id)
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    # T09 / SPEC §3.5: an existing email must prove its password first (a
    # wrong one is 401); with the right one, already being a member is 409.
    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("taken@invite-m.test", password="TestPass123!"),
    )
    assert resp.status_code == 409


def test_accept_unknown_token_is_404(client) -> None:
    resp = client.post(
        "/api/v1/invitations/does-not-exist/accept",
        json=_accept_body("nobody@invite.test"),
    )
    assert resp.status_code == 404


# --- listing & revoking ---

def test_list_team_invitations(client, db_session) -> None:
    _, admin, team, player = _setup(db_session, "N")
    client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    client.post(f"/api/v1/teams/{team.id}/invitations/captain", headers=auth_headers(admin))

    resp = client.get(f"/api/v1/teams/{team.id}/invitations", headers=auth_headers(admin))
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_other_teams_captain_cannot_list_invitations(client, db_session) -> None:
    league, admin, team, player = _setup(db_session, "O")
    client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    other_captain = make_user(
        db_session, email="othercap@invite-o.test", role="power", league_id=league.id,
    )

    resp = client.get(f"/api/v1/teams/{team.id}/invitations", headers=auth_headers(other_captain))
    assert resp.status_code == 403


def test_revoke_invitation_prevents_acceptance(client, db_session) -> None:
    _, admin, _team, player = _setup(db_session, "P")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    revoke_resp = client.delete(
        f"/api/v1/invitations/{created['id']}", headers=auth_headers(admin),
    )
    assert revoke_resp.status_code == 204

    preview = client.get(f"/api/v1/invitations/{created['token']}/preview")
    assert preview.json() == {
        "valid": False, "reason": "revoked",
        "league_name": None, "team_name": None, "role": None, "player_name": None,
    }

    accept_resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("toolate@invite-p.test"),
    )
    assert accept_resp.status_code == 409


# --- an existing account joins a second league by invitation (SPEC §3.5, T09) ---

def _existing_member_of_a(db_session):
    """An account that is a `user` in league A, linked to a player there."""
    league_a, _admin_a, team_a, player_a = _setup(db_session, "ExA")
    account = make_user(db_session, email="multi@invite.test", role="user", league_id=league_a.id)
    player_a.user_id = account.id
    db_session.flush()
    return league_a, team_a, player_a, account


def _memberships(db_session, user_id: int) -> dict[int, tuple[str, str]]:
    from app.models import LeagueMembership
    db_session.expire_all()
    rows = db_session.query(LeagueMembership).filter(LeagueMembership.user_id == user_id).all()
    return {m.league_id: (m.role, m.status) for m in rows}


def test_existing_account_accepts_captain_invite_into_second_league(client, db_session) -> None:
    league_a, _team_a, _player_a, account = _existing_member_of_a(db_session)
    league_b, admin_b, team_b, _player_b = _setup(db_session, "ExB")
    created = client.post(
        f"/api/v1/teams/{team_b.id}/invitations/captain", headers=auth_headers(admin_b),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("multi@invite.test", password="TestPass123!"),
    )
    assert resp.status_code == 200, resp.text
    claims = decode_token(resp.json()["access_token"], expected_type="access")
    assert claims["league_id"] == league_b.id
    assert claims["role"] == "power"

    assert _memberships(db_session, account.id) == {
        league_a.id: ("user", "active"),   # unchanged
        league_b.id: ("power", "active"),
    }
    db_session.refresh(team_b)
    assert team_b.captain_user_id == account.id
    assert db_session.query(User).filter(User.email == "multi@invite.test").count() == 1

    # the returned token works as B's captain
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {resp.json()['access_token']}"})
    assert me.json()["league_id"] == league_b.id and me.json()["role"] == "power"


def test_existing_account_wrong_password_is_401_and_changes_nothing(client, db_session) -> None:
    league_a, _team_a, _player_a, account = _existing_member_of_a(db_session)
    _league_b, admin_b, team_b, _player_b = _setup(db_session, "ExC")
    created = client.post(
        f"/api/v1/teams/{team_b.id}/invitations/captain", headers=auth_headers(admin_b),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("multi@invite.test", password="wrong-password"),
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_credentials"
    assert _memberships(db_session, account.id) == {league_a.id: ("user", "active")}
    preview = client.get(f"/api/v1/invitations/{created['token']}/preview").json()
    assert preview["valid"] is True  # still pending
    db_session.refresh(team_b)
    assert team_b.captain_user_id is None


def test_existing_member_of_same_league_is_409_already_member(client, db_session) -> None:
    league, admin, _team, player = _setup(db_session, "ExD")
    member = make_user(db_session, email="member@invite-exd.test", role="power", league_id=league.id)
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body(member.email, password="TestPass123!"),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "already_member"
    assert _memberships(db_session, member.id) == {league.id: ("power", "active")}


def test_super_admin_accepting_invite_is_409(client, db_session) -> None:
    _league, admin, _team, player = _setup(db_session, "ExE")
    make_user(db_session, email="sa@invite-exe.test", role="super_admin", league_id=None)
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("sa@invite-exe.test", password="TestPass123!"),
    )
    assert resp.status_code == 409
    db_session.refresh(player)
    assert player.user_id is None


def test_existing_account_accepts_player_invite_into_second_league(client, db_session) -> None:
    league_a, _team_a, player_a, account = _existing_member_of_a(db_session)
    league_b, admin_b, _team_b, player_b = _setup(db_session, "ExF")
    created = client.post(
        f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept",
        json=_accept_body("multi@invite.test", password="TestPass123!"),
    )
    assert resp.status_code == 200, resp.text
    assert decode_token(resp.json()["access_token"], expected_type="access")["league_id"] == league_b.id

    db_session.refresh(player_b)
    db_session.refresh(player_a)
    assert player_b.user_id == account.id
    assert player_a.user_id == account.id  # A's linked player untouched
    assert _memberships(db_session, account.id) == {
        league_a.id: ("user", "active"),
        league_b.id: ("user", "active"),
    }


def test_accept_sets_refresh_cookie_not_body(client, db_session) -> None:
    """T12 / SPEC §4.3: accepting signs in like login — sc_refresh cookie,
    no refresh token in the body, and the cookie works for /auth/refresh."""
    league, admin, _team, player = _setup(db_session, "Ck")
    created = client.post(
        f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin),
    ).json()

    resp = client.post(
        f"/api/v1/invitations/{created['token']}/accept", json=_accept_body("cookie@invite-ck.test"),
    )
    assert resp.status_code == 200, resp.text
    assert "refresh_token" not in resp.json()
    set_cookie = [h for h in resp.headers.get_list("set-cookie") if h.startswith("sc_refresh=")]
    assert len(set_cookie) == 1
    assert "httponly" in set_cookie[0].lower()

    refreshed = client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "statscenter"})
    assert refreshed.status_code == 200
    claims = decode_token(refreshed.json()["access_token"], expected_type="access")
    assert (claims["league_id"], claims["role"]) == (league.id, "user")
