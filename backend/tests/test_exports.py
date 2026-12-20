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
    assert "四壞" in header_row
    assert "盜壘失敗" in header_row
    assert "保送" not in header_row
    assert "盜壘刺" not in header_row
    pitching_header = [c.value for c in wb["投手排行"][2]]
    assert "四壞" in pitching_header
    assert "保送" not in pitching_header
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
    batting_headers = [c.value for c in batting_ws[1]]
    assert "四壞" in batting_headers
    assert "保送" not in batting_headers
    pitching_headers = [c.value for c in wb["投手"][1]]
    assert "四壞" in pitching_headers
    assert "保送" not in pitching_headers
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


# --- T30: non-ASCII / unsafe season names in Content-Disposition -------------

def _content_disposition_params(header: str) -> dict[str, str]:
    """`attachment; a="b; c"; d=e` -> {"a": '"b; c"', "d": "e"}. Quoted values
    may contain `; `, so split on the parameter grammar rather than on `; `."""
    import re

    kind, _, rest = header.partition("; ")
    assert kind == "attachment"
    params = re.findall(r'([A-Za-z*]+)=("[^"]*"|[^;"]*)(?:; |$)', rest)
    # Every character of the header must be accounted for by the parameters.
    assert "; ".join(f"{k}={v}" for k, v in params) == rest
    return dict(params)


def _rename_season(db_session, fixture, name: str) -> None:
    fixture["season"].name = name
    db_session.commit()


def test_export_leaderboards_with_chinese_season_name(client, db_session) -> None:
    from urllib.parse import unquote

    fixture = build_rtba_game(client, db_session, "ExportCJK")
    finalize_rtba_game(client, fixture)
    _rename_season(db_session, fixture, "2026 春季聯賽")

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    assert _load_workbook(resp.content).sheetnames == ["打擊排行", "投手排行"]

    header = resp.headers["content-disposition"]
    header.encode("latin-1")  # must not raise
    params = _content_disposition_params(header)
    assert set(params) == {"filename", "filename*"}
    assert params["filename"] == '"leaderboards-2026.xlsx"'
    assert params["filename"].isascii()
    assert params["filename*"].startswith("UTF-8''")
    assert unquote(params["filename*"].removeprefix("UTF-8''")) == "leaderboards-2026 春季聯賽.xlsx"


def test_export_boxscore_with_chinese_season_name(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ExportBoxCJK")
    finalize_rtba_game(client, fixture)
    _rename_season(db_session, fixture, "2026 春季聯賽")

    resp = client.get(
        f"/api/v1/games/{fixture['game'].id}/boxscore.xlsx", headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    resp.headers["content-disposition"].encode("latin-1")


def test_export_leaderboards_with_quote_and_newline_in_season_name(client, db_session) -> None:
    from urllib.parse import unquote

    fixture = build_rtba_game(client, db_session, "ExportQuote")
    finalize_rtba_game(client, fixture)
    name = 'Spring "A"\r\nX-Injected: 1; filename=evil.exe\\'
    _rename_season(db_session, fixture, name)

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    assert "x-injected" not in resp.headers

    header = resp.headers["content-disposition"]
    assert "\r" not in header and "\n" not in header
    params = _content_disposition_params(header)
    assert set(params) == {"filename", "filename*"}
    fallback = params["filename"]
    assert fallback.startswith('"') and fallback.endswith('"')
    assert '"' not in fallback[1:-1] and "\\" not in fallback[1:-1]
    assert fallback.endswith('.xlsx"')
    encoded = params["filename*"].removeprefix("UTF-8''")
    assert all(c not in encoded for c in ' "\';\\')
    assert unquote(encoded) == f"leaderboards-{name}.xlsx"


def test_export_leaderboards_all_non_ascii_name_falls_back_to_season_id(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ExportAllCJK")
    finalize_rtba_game(client, fixture)
    _rename_season(db_session, fixture, "春季聯賽")

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    params = _content_disposition_params(resp.headers["content-disposition"])
    assert params["filename"] == f'"leaderboards-{fixture["season"].id}.xlsx"'


def test_export_leaderboards_ascii_season_name_keeps_filename(client, db_session) -> None:
    from urllib.parse import unquote

    fixture = build_rtba_game(client, db_session, "ExportAscii")
    finalize_rtba_game(client, fixture)
    _rename_season(db_session, fixture, "2026")

    resp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?season_id={fixture['season'].id}",
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    params = _content_disposition_params(resp.headers["content-disposition"])
    assert params["filename"] == '"leaderboards-2026.xlsx"'
    assert unquote(params["filename*"].removeprefix("UTF-8''")) == "leaderboards-2026.xlsx"


def test_export_boxscore_with_chinese_game_code(client, db_session) -> None:
    """Same bug class as the season name: the boxscore filename uses game.code,
    which is free text and may be Chinese."""
    from urllib.parse import unquote

    fixture = build_rtba_game(client, db_session, "ExportBoxCode")
    finalize_rtba_game(client, fixture)
    _rename_season(db_session, fixture, "2026 春季聯賽")
    fixture["game"].code = "春季G1"
    db_session.commit()

    resp = client.get(
        f"/api/v1/games/{fixture['game'].id}/boxscore.xlsx", headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    assert _load_workbook(resp.content).sheetnames == ["比分", "打擊", "投手"]
    header = resp.headers["content-disposition"]
    header.encode("latin-1")
    params = _content_disposition_params(header)
    assert set(params) == {"filename", "filename*"}
    assert params["filename"] == '"boxscore-G1.xlsx"'
    assert unquote(params["filename*"].removeprefix("UTF-8''")) == "boxscore-春季G1.xlsx"


def test_export_boxscore_ascii_code_keeps_filename(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ExportBoxAscii")
    finalize_rtba_game(client, fixture)
    fixture["game"].code = "G7"
    db_session.commit()

    resp = client.get(
        f"/api/v1/games/{fixture['game'].id}/boxscore.xlsx", headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200, resp.text
    params = _content_disposition_params(resp.headers["content-disposition"])
    assert params["filename"] == '"boxscore-G7.xlsx"'
