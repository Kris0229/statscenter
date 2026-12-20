from app.core.security import decode_token
from tests.conftest import auth_headers, make_league, make_user


def _make_super_admin(db_session):
    return make_user(
        db_session, email="super@statscenter.test", role="super_admin", league_id=None,
    )


def test_super_admin_creates_league_and_bootstraps_admin_who_can_log_in(
    client, db_session,
) -> None:
    super_admin = _make_super_admin(db_session)

    create_resp = client.post(
        "/api/v1/admin/leagues",
        json={"name": "League B", "slug": "league-b", "sport": "baseball"},
        headers=auth_headers(super_admin),
    )
    assert create_resp.status_code == 201
    league_b = create_resp.json()
    assert league_b["slug"] == "league-b"
    assert league_b["sport"] == "baseball"

    bootstrap_resp = client.post(
        f"/api/v1/admin/leagues/{league_b['id']}/admins",
        json={
            "email": "admin@league-b.test",
            "display_name": "League B Admin",
            "password": "LeagueB-Pass1!",
        },
        headers=auth_headers(super_admin),
    )
    assert bootstrap_resp.status_code == 201
    assert bootstrap_resp.json()["league_id"] == league_b["id"]

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@league-b.test", "password": "LeagueB-Pass1!"},
    )
    assert login_resp.status_code == 200
    claims = decode_token(login_resp.json()["access_token"], expected_type="access")
    assert claims["role"] == "admin"
    assert claims["league_id"] == league_b["id"]


def test_super_admin_lists_admins_for_a_league(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League C", slug="league-c")
    other_league = make_league(db_session, name="League D", slug="league-d")
    make_user(db_session, email="admin1@league-c.test", role="admin", league_id=league.id)
    make_user(db_session, email="admin2@league-c.test", role="admin", league_id=league.id)
    make_user(db_session, email="admin@league-d.test", role="admin", league_id=other_league.id)
    make_user(db_session, email="player@league-c.test", role="user", league_id=league.id)

    resp = client.get(
        f"/api/v1/admin/leagues/{league.id}/admins", headers=auth_headers(super_admin),
    )
    assert resp.status_code == 200
    emails = {row["email"] for row in resp.json()}
    assert emails == {"admin1@league-c.test", "admin2@league-c.test"}


def test_list_admins_for_nonexistent_league_is_404(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)

    resp = client.get(
        "/api/v1/admin/leagues/999999/admins", headers=auth_headers(super_admin),
    )
    assert resp.status_code == 404


def test_league_admin_cannot_access_admin_leagues_router(client, db_session) -> None:
    league_a = make_league(db_session, name="League A", slug="league-a")
    admin_a = make_user(
        db_session, email="admin@league-a.test", role="admin", league_id=league_a.id,
    )

    resp = client.get("/api/v1/admin/leagues", headers=auth_headers(admin_a))
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


def test_super_admin_can_suspend_a_league(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="Suspend Me", slug="suspend-me")

    resp = client.patch(
        f"/api/v1/admin/leagues/{league.id}",
        json={"status": "inactive"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "inactive"

    list_resp = client.get("/api/v1/admin/leagues", headers=auth_headers(super_admin))
    body_by_id = {row["id"]: row for row in list_resp.json()}
    assert body_by_id[league.id]["status"] == "inactive"


def test_bootstrap_admin_for_nonexistent_league_is_404(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)

    resp = client.post(
        "/api/v1/admin/leagues/999999/admins",
        json={"email": "ghost@nowhere.test", "display_name": "Ghost", "password": "GhostPass1!"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 404


def test_create_league_duplicate_slug_is_409(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    make_league(db_session, name="Existing", slug="dup-slug")

    resp = client.post(
        "/api/v1/admin/leagues",
        json={"name": "Duplicate", "slug": "dup-slug", "sport": "baseball"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 409


def test_lists_promotable_users_excludes_admins_and_other_leagues(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League E", slug="league-e")
    other_league = make_league(db_session, name="League F", slug="league-f")
    captain = make_user(
        db_session, email="captain@league-e.test", role="power", league_id=league.id,
    )
    player = make_user(
        db_session, email="player@league-e.test", role="user", league_id=league.id,
    )
    make_user(db_session, email="admin@league-e.test", role="admin", league_id=league.id)
    make_user(db_session, email="captain@league-f.test", role="power", league_id=other_league.id)

    resp = client.get(
        f"/api/v1/admin/leagues/{league.id}/users", headers=auth_headers(super_admin),
    )
    assert resp.status_code == 200
    emails = {row["email"] for row in resp.json()}
    assert emails == {captain.email, player.email}


def test_super_admin_promotes_existing_captain_to_league_admin_who_can_log_in(
    client, db_session,
) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League G", slug="league-g")
    captain = make_user(
        db_session, email="captain@league-g.test", role="power", league_id=league.id,
        password="Captain-Pass1!",
    )

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        json={"user_id": captain.id},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["id"] == captain.id
    assert body["email"] == captain.email
    assert body["role"] == "admin"

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": captain.email, "password": "Captain-Pass1!"},
    )
    assert login_resp.status_code == 200
    claims = decode_token(login_resp.json()["access_token"], expected_type="access")
    assert claims["role"] == "admin"
    assert claims["league_id"] == league.id


def test_promote_user_from_another_league_is_404(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League H", slug="league-h")
    other_league = make_league(db_session, name="League I", slug="league-i")
    outsider = make_user(
        db_session, email="outsider@league-i.test", role="power", league_id=other_league.id,
    )

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        json={"user_id": outsider.id},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 404


def test_promote_already_admin_is_409(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League J", slug="league-j")
    admin = make_user(
        db_session, email="admin@league-j.test", role="admin", league_id=league.id,
    )

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        json={"user_id": admin.id},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 409


# --- membership-based admin lists / promote by email (SPEC §3.3, §3.5; T09) ---

def _membership_roles(db_session, user_id: int) -> dict[int, str]:
    from app.models import LeagueMembership
    db_session.expire_all()
    rows = db_session.query(LeagueMembership).filter(LeagueMembership.user_id == user_id).all()
    return {m.league_id: m.role for m in rows}


def test_promote_by_email_adds_admin_membership_in_another_league(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League K", slug="league-k")
    home = make_league(db_session, name="League L", slug="league-l")
    outsider = make_user(
        db_session, email="outsider@league-l.test", role="power", league_id=home.id,
        password="Outsider-Pass1!",
    )

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        json={"email": outsider.email},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["role"] == "admin"
    assert resp.json()["league_id"] == league.id
    assert _membership_roles(db_session, outsider.id) == {home.id: "power", league.id: "admin"}

    login = client.post(
        "/api/v1/auth/login",
        json={"email": outsider.email, "password": "Outsider-Pass1!", "league_id": league.id},
    )
    assert login.status_code == 200
    assert decode_token(login.json()["access_token"], expected_type="access")["role"] == "admin"


def test_promote_by_email_of_existing_member_changes_role(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League M", slug="league-m")
    player = make_user(db_session, email="player@league-m.test", role="user", league_id=league.id)

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        json={"email": player.email},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 201
    assert _membership_roles(db_session, player.id) == {league.id: "admin"}


def test_promote_by_email_super_admin_or_unknown(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League N", slug="league-n")
    url = f"/api/v1/admin/leagues/{league.id}/admins/promote"
    headers = auth_headers(super_admin)
    assert client.post(url, json={"email": super_admin.email}, headers=headers).status_code == 409
    assert client.post(url, json={"email": "nobody@x.test"}, headers=headers).status_code == 404


def test_promote_requires_exactly_one_of_user_id_or_email(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League O", slug="league-o")
    user = make_user(db_session, email="u@league-o.test", role="user", league_id=league.id)
    url = f"/api/v1/admin/leagues/{league.id}/admins/promote"
    headers = auth_headers(super_admin)
    for body in ({"user_id": user.id, "email": user.email}, {}):
        resp = client.post(url, json=body, headers=headers)
        assert resp.status_code == 422, body
        assert resp.json()["code"] == "invalid_input"
    assert _membership_roles(db_session, user.id) == {league.id: "user"}


def test_admin_and_promotable_lists_follow_memberships(client, db_session) -> None:
    from app.services.memberships import add_membership

    super_admin = _make_super_admin(db_session)
    league_a = make_league(db_session, name="League P", slug="league-p")
    league_b = make_league(db_session, name="League Q", slug="league-q")
    both = make_user(db_session, email="both@league-p.test", role="admin", league_id=league_a.id)
    add_membership(db_session, both.id, league_b.id, "user")
    headers = auth_headers(super_admin)

    a_admins = client.get(f"/api/v1/admin/leagues/{league_a.id}/admins", headers=headers).json()
    b_admins = client.get(f"/api/v1/admin/leagues/{league_b.id}/admins", headers=headers).json()
    a_users = client.get(f"/api/v1/admin/leagues/{league_a.id}/users", headers=headers).json()
    b_users = client.get(f"/api/v1/admin/leagues/{league_b.id}/users", headers=headers).json()

    assert [(r["email"], r["role"], r["league_id"]) for r in a_admins] == [(both.email, "admin", league_a.id)]
    assert b_admins == []
    assert a_users == []
    assert [(r["email"], r["role"]) for r in b_users] == [(both.email, "user")]


def test_bootstrap_existing_email_is_409_pointing_to_promote(client, db_session) -> None:
    super_admin = _make_super_admin(db_session)
    league = make_league(db_session, name="League R", slug="league-r")
    make_user(db_session, email="taken@league-r.test", role="user", league_id=league.id)
    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins",
        json={"email": "taken@league-r.test", "display_name": "X", "password": "pw123456"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 409
    assert "promote" in resp.json()["detail"]


def test_league_public_enabled_defaults_false_and_only_super_admin_can_toggle(
    client, db_session,
) -> None:
    super_admin = _make_super_admin(db_session)
    sa_headers = auth_headers(super_admin)

    created = client.post(
        "/api/v1/admin/leagues",
        json={"name": "Public Opt-In", "slug": "public-opt-in", "sport": "baseball"},
        headers=sa_headers,
    )
    assert created.status_code == 201
    league = created.json()
    assert league["public_enabled"] is False

    # League admin cannot toggle public_enabled -> 403.
    league_admin = make_user(
        db_session, email="admin@public-opt-in.test", role="admin", league_id=league["id"],
    )
    forbidden = client.patch(
        f"/api/v1/admin/leagues/{league['id']}",
        json={"public_enabled": True},
        headers=auth_headers(league_admin),
    )
    assert forbidden.status_code == 403

    # super_admin can enable and disable public_enabled, and LeagueOut reflects it.
    enabled = client.patch(
        f"/api/v1/admin/leagues/{league['id']}",
        json={"public_enabled": True},
        headers=sa_headers,
    )
    assert enabled.status_code == 200
    assert enabled.json()["public_enabled"] is True

    listed = {r["id"]: r for r in client.get("/api/v1/admin/leagues", headers=sa_headers).json()}
    assert listed[league["id"]]["public_enabled"] is True

    disabled = client.patch(
        f"/api/v1/admin/leagues/{league['id']}",
        json={"public_enabled": False},
        headers=sa_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["public_enabled"] is False

    # Null is rejected cleanly with 422.
    bad_null = client.patch(
        f"/api/v1/admin/leagues/{league['id']}",
        json={"public_enabled": None},
        headers=sa_headers,
    )
    assert bad_null.status_code == 422
