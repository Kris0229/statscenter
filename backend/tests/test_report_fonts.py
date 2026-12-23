"""T53: the report PNG must not depend on host fonts. Production (Render's
native Python runtime) has no CJK fonts, so Chinese came out as tofu while
local renders looked fine on PingFang. The template now ships its own fonts
(app/assets/fonts) and the renderer refuses to screenshot if one fails."""
import pathlib
import tempfile

import pytest
from playwright.sync_api import sync_playwright

from app.services import report_render, report_template
from app.services.report_render import _LOAD_FONTS_JS, ReportFontError

_DATA = {
    "league_name": "字型測試聯盟", "game_code": "F1", "game_date": "2026-05-01", "venue": "河濱球場",
    "home_team_name": "Thunder 雷鷹", "away_team_name": "客隊",
    "innings": [{"inning_no": n, "away_runs": 1, "home_runs": 0} for n in range(1, 8)],
    "home_totals": {"r": 0, "h": 5, "b": 3, "k": 6, "e": 1},
    "away_totals": {"r": 7, "h": 12, "b": 4, "k": 3, "e": 0},
    "is_tie": False, "winner": "away", "ended_early": True, "end_reason": "mercy",
    "home_pitchers": [{"name": "陳堃喆", "ip": "7.0", "h": 12, "r": 7, "er": 6, "bb": 4,
                       "so": 3, "era": "6.00", "badge": "敗"}],
    "away_pitchers": [{"name": "林峯𡘙", "ip": "7.0", "h": 5, "r": 0, "er": 0, "bb": 3,
                       "so": 6, "era": "0.00", "badge": "勝"}],
    "mvp_name": "黃喆堃", "home_runs": [{"player": "許瑋", "count": 1}],
    "multi_hit_batters": [], "big_strikeout_pitchers": [],
}


def test_bundled_fonts_and_licenses_ship_with_the_app() -> None:
    fonts_dir = report_template.FONTS_DIR
    for _family, file, _weight in report_template.REPORT_FONTS:
        assert (fonts_dir / file).is_file(), file
    for license_file in ("OFL-NotoSansCJK.txt", "OFL-Barlow.txt", "OFL-JetBrainsMono.txt"):
        assert "SIL Open Font License" in (fonts_dir / license_file).read_text(encoding="utf-8")


def test_template_declares_every_bundled_font_first() -> None:
    html = report_template.render_report_html(_DATA)
    for family, file, _weight in report_template.REPORT_FONTS:
        assert f'font-family: "{family}"; src: url("{(report_template.FONTS_DIR / file).as_uri()}")' in html
    assert f"font-family: {report_template._FONT_TC};" in html
    assert report_template._FONT_TC.startswith('"Report Noto Sans TC"')
    assert report_template._FONT_MONO.startswith('"Report JetBrains Mono"')


def test_every_text_node_renders_with_a_bundled_font() -> None:
    """CSS.getPlatformFontsForNode reports the font each glyph actually came
    from; isCustomFont is false for a system font."""
    html = report_template.render_report_html(_DATA)
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": report_template.CANVAS_W,
                                              "height": report_template.CANVAS_H})
            page_file = pathlib.Path(tmp) / "report.html"
            page_file.write_text(html, encoding="utf-8")
            page.goto(page_file.as_uri(), wait_until="load")
            statuses = page.evaluate(_LOAD_FONTS_JS)
            cdp = page.context.new_cdp_session(page)
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            root = cdp.send("DOM.getDocument", {"depth": -1})["root"]["nodeId"]
            used = {}
            for node_id in cdp.send("DOM.querySelectorAll", {"nodeId": root, "selector": "body *"})["nodeIds"]:
                for font in cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node_id})["fonts"]:
                    used[font["familyName"]] = font["isCustomFont"]
        finally:
            browser.close()

    assert sorted(status for _family, status in statuses) == ["loaded"] * len(report_template.REPORT_FONTS)
    assert used, "no text was laid out"
    assert all(used.values()), f"system font used: {used}"
    assert {"Noto Sans CJK TC", "Barlow Condensed", "JetBrains Mono"} <= set(used)


def test_render_refuses_to_screenshot_when_a_font_is_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(report_template, "FONTS_DIR", tmp_path / "missing")
    html = report_template.render_report_html(_DATA)
    with pytest.raises(ReportFontError, match="Report Noto Sans TC"):
        report_render.render_html_to_png(html)


# --- T53 補充 1: user text in a file:// page ---------------------------------

_EVIL = '<iframe src="file:///etc/hosts"></iframe><img src=x onerror=alert(1)><script>x()</script>'


def test_every_user_supplied_string_is_html_escaped() -> None:
    data = {
        **_DATA,
        "league_name": _EVIL, "game_code": _EVIL, "game_date": _EVIL, "venue": _EVIL,
        "home_team_name": _EVIL, "away_team_name": _EVIL, "mvp_name": _EVIL,
        "end_reason": _EVIL,
        "home_pitchers": [{**_DATA["home_pitchers"][0], "name": _EVIL, "ip": _EVIL,
                           "era": _EVIL, "badge": _EVIL}],
        "home_runs": [{"player": _EVIL, "count": _EVIL}],
        "multi_hit_batters": [{"player": _EVIL, "hits": 2}],
        "big_strikeout_pitchers": [{"player": _EVIL, "so": 10}],
    }
    html = report_template.render_report_html(data)
    body = html.split("<body>", 1)[1]
    for raw in ("<iframe", "<img", "<script"):
        assert raw not in body, raw
    assert body.count("&lt;iframe src=&quot;file:///etc/hosts&quot;&gt;") >= 13


def test_csp_blocks_local_files_even_if_markup_slipped_through(tmp_path) -> None:
    """Defence in depth: inject raw markup *after* templating (as if escaping
    had a hole) and confirm the page's CSP stops it reading local files,
    while the bundled fonts still load."""
    local_file = report_template._BACKGROUND_IMAGE_PATH.as_uri()  # exists on every checkout
    injected = (f'<iframe src="{local_file}"></iframe><img src="{local_file}">'
                '<script>document.title = "script ran"</script>')
    html = report_template.render_report_html(_DATA).replace("</body>", injected + "</body>")
    assert 'http-equiv="Content-Security-Policy"' in html

    page_file = tmp_path / "report.html"
    page_file.write_text(html, encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            finished = []
            page.on("requestfinished", lambda r: finished.append(r.url))
            page.goto(page_file.as_uri(), wait_until="load")
            statuses = page.evaluate(_LOAD_FONTS_JS)
            title = page.title()
        finally:
            browser.close()

    assert all(status == "loaded" for _family, status in statuses)
    assert local_file not in finished
    assert title != "script ran"


def test_image_endpoint_answers_503_and_caches_nothing_when_fonts_are_missing(
    client, db_session, monkeypatch, tmp_path,
) -> None:
    from app.models import ReportImage
    from tests.conftest import auth_headers
    from tests.rtba_sample import build_rtba_game, finalize_rtba_game

    fixture = build_rtba_game(client, db_session, "FontGone")
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    db_session.query(ReportImage).filter(ReportImage.game_id == game_id).delete()
    db_session.commit()

    def must_not_launch(*_args, **_kwargs):
        raise AssertionError("Chromium must not start when font files are missing")

    monkeypatch.setattr(report_template, "FONTS_DIR", tmp_path / "missing")
    monkeypatch.setattr(report_render, "sync_playwright", must_not_launch)
    resp = client.get(f"/api/v1/games/{game_id}/report/image", headers=auth_headers(fixture["admin"]))

    assert resp.status_code == 503, resp.text
    assert resp.json() == {"detail": "戰報圖暫時無法產生，請稍後再試。", "code": "report_image_unavailable"}
    assert db_session.query(ReportImage).filter(ReportImage.game_id == game_id).count() == 0
