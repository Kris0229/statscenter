import openpyxl

from tests.conftest import auth_headers
from tests.rtba_sample import build_rtba_game, finalize_rtba_game


def _load_workbook(content: bytes) -> openpyxl.Workbook:
    import io
    return openpyxl.load_workbook(io.BytesIO(content))


def test_export_leaderboards_xlsx_has_batting_and_pitching_sheets(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ExportLB")
    finalize_rtba_game(client, fixture)
    admin = fixture["admin"]

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(admin),
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    wb = _load_workbook(resp.content)
    assert wb.sheetnames == ["打擊排行", "投手排行"]

    batting_ws = wb["打擊排行"]
    header_row = [c.value for c in batting_ws[2]]
    assert "球員" in header_row
    assert "打擊率" in header_row
    player_names = {row[1].value for row in batting_ws.iter_rows(min_row=3)}
    assert "李耀明" in player_names


def test_export_leaderboards_accessible_to_non_admin(client, db_session) -> None:
    from tests.conftest import make_user

    fixture = build_rtba_game(client, db_session, "ExportPerm")
    finalize_rtba_game(client, fixture)
    league = fixture["league"]
    user = make_user(db_session, email="user@export-perm.test", role="user", league_id=league.id)

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(user),
    )
    assert resp.status_code == 200


def test_export_boxscore_xlsx(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ExportBox")
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    admin = fixture["admin"]

    resp = client.get(f"/api/v1/games/{game_id}/boxscore.xlsx", headers=auth_headers(admin))
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    wb = _load_workbook(resp.content)
    assert wb.sheetnames == ["比分", "打擊", "投手"]

    batting_ws = wb["打擊"]
    names = {row[2].value for row in batting_ws.iter_rows(min_row=2)}  # 球隊,打序,姓名,...
    assert "李耀明" in names
    assert "巨人先發" in names


def test_export_boxscore_xlsx_cross_tenant_is_404(client, db_session) -> None:
    fixture_a = build_rtba_game(client, db_session, "ExportBoxTenA")
    fixture_b = build_rtba_game(client, db_session, "ExportBoxTenB")
    finalize_rtba_game(client, fixture_b)

    resp = client.get(
        f"/api/v1/games/{fixture_b['game'].id}/boxscore.xlsx", headers=auth_headers(fixture_a["admin"]),
    )
    assert resp.status_code == 404
