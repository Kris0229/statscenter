"""Report scoreboard PNG data + HTML (BUILD_SPEC §4.7, DESIGN_SPEC §9).

`build_report_data` derives everything from the DB (line score, team
R/H/B/K/E, pitcher cards, highlights, MVP) — it never invents inning/out
detail beyond what score entry actually captured. `render_report_html`
turns that into a self-contained 2048x1280 HTML document; the caller
(app/services/report_render.py) screenshots it with Playwright.
"""
import base64
import html
from functools import lru_cache
from pathlib import Path

from app.models import (
    BattingLine,
    Game,
    GameInning,
    GameLineup,
    GameTeamTotals,
    League,
    PitchingLine,
    Player,
    Season,
    SeasonRoster,
    Team,
)
from app.services import stats
from app.services.ghost import ghost_label
from app.services.reports import build_report_highlights

# "2": Ghost rows (SPEC §2.4) now appear in pitcher cards / highlights, so
# cached images rendered under "1" must be regenerated.
# "3": fonts ship with the app (T53). Images cached under "2" on production
# were rendered without any CJK font (tofu), so they must not be served.
# Until a game's image is re-rendered (a signed-in member opening its
# Boxscore page does that), the public report page shows no image.
TEMPLATE_VERSION = "3"

CANVAS_W = 2048
CANVAS_H = 1280
SAFE_MARGIN = 96

_BACKGROUND_IMAGE_PATH = Path(__file__).resolve().parent.parent / "assets" / "dawn-field.jpg"

# Fonts ship with the app (app/assets/fonts, SIL OFL — see README.md there)
# because Render's native Python runtime has no CJK fonts: relying on system
# font names rendered Chinese as tofu in production (T53). The renderer loads
# the HTML from a file:// URL so these file:// fonts are reachable, and waits
# for them before the screenshot (app/services/report_render.py).
FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
# (family, file, CSS font-weight) — weight is a range for variable fonts.
REPORT_FONTS = (
    ("Report Noto Sans TC", "NotoSansCJKtc-VF.otf", "100 900"),
    ("Report Barlow Condensed", "BarlowCondensed-Bold.ttf", "700"),
    ("Report JetBrains Mono", "JetBrainsMono[wght].ttf", "100 800"),
)
_FONT_TC = '"Report Noto Sans TC", "Noto Sans TC", "Noto Sans CJK TC", "PingFang TC", "Microsoft JhengHei", sans-serif'
_FONT_CONDENSED = '"Report Barlow Condensed", "Barlow Condensed", ' + _FONT_TC
_FONT_MONO = '"Report JetBrains Mono", "JetBrains Mono", monospace'
# The renderer opens this page from a file:// URL (so the fonts above load),
# and a file:// page may load any local file. Every user-supplied string is
# HTML-escaped (_e); this policy is the second wall in case one ever isn't:
# only the bundled fonts (file:) and the data: background may load — no
# scripts, frames, or other local files.
_CSP = "default-src 'none'; font-src file:; img-src data:; style-src 'unsafe-inline'"


def _font_face_css() -> str:
    return "\n".join(
        f'  @font-face {{ font-family: "{family}"; src: url("{(FONTS_DIR / file).as_uri()}"); '
        f"font-weight: {weight}; font-style: normal; font-display: block; }}"
        for family, file, weight in REPORT_FONTS
    )


@lru_cache(maxsize=1)
def _background_data_uri() -> str | None:
    """DESIGN_SPEC §1.1/§9: 清晨麥田球場 background, dawn-lit. Embedded as a
    data URI since Playwright's set_content() has no base URL to resolve a
    relative file path against. Falls back to None (plain gradient) if the
    asset isn't present."""
    if not _BACKGROUND_IMAGE_PATH.exists():
        return None
    encoded = base64.b64encode(_BACKGROUND_IMAGE_PATH.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def _team_batting_totals(db, game: Game, team_id: int) -> dict:
    lines = (
        db.query(BattingLine)
        .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
        .filter(GameLineup.game_id == game.id, GameLineup.team_id == team_id)
        .all()
    )
    totals = db.query(GameTeamTotals).filter(
        GameTeamTotals.game_id == game.id, GameTeamTotals.team_id == team_id,
    ).one_or_none()
    return {
        "r": sum(bl.r for bl in lines),
        "h": sum(bl.h for bl in lines),
        "b": sum(bl.bb for bl in lines),
        "k": sum(bl.so for bl in lines),
        "e": totals.errors if totals else 0,
    }


def _decision_badge(line: PitchingLine) -> str:
    parts = []
    if line.is_win:
        parts.append("勝")
    if line.is_loss:
        parts.append("敗")
    if line.is_save:
        parts.append("救")
    if line.is_hold:
        parts.append("中繼")
    if line.is_blown_save:
        parts.append("救援失敗")
    return "／".join(parts)


def _pitcher_cards(db, game: Game, team_id: int, season: Season) -> list[dict]:
    rows = (
        db.query(PitchingLine, Player)
        # OUTER: a Ghost pitcher has no roster/player (SPEC §2.4).
        .outerjoin(SeasonRoster, SeasonRoster.id == PitchingLine.roster_id)
        .outerjoin(Player, Player.id == SeasonRoster.player_id)
        .filter(PitchingLine.game_id == game.id, PitchingLine.team_id == team_id)
        .order_by(PitchingLine.seq)
        .all()
    )
    return [
        {
            "name": ghost_label(line.ghost_no) if line.ghost_no is not None else player.name,
            "ip": stats.ip_display(line.outs),
            "h": line.h, "r": line.r, "er": line.er, "bb": line.bb, "so": line.so,
            "era": stats.format_rate2(stats.era(line.er, line.outs, season.innings_per_game)),
            "badge": _decision_badge(line),
        }
        for line, player in rows
    ]


def build_report_data(db, game: Game) -> dict:
    league = db.get(League, game.league_id)
    season = db.get(Season, game.season_id)
    home_team = db.get(Team, game.home_team_id)
    away_team = db.get(Team, game.away_team_id)

    innings = (
        db.query(GameInning).filter(GameInning.game_id == game.id).order_by(GameInning.inning_no).all()
    )
    home_totals = _team_batting_totals(db, game, game.home_team_id)
    away_totals = _team_batting_totals(db, game, game.away_team_id)

    is_tie = not game.ended_early and home_totals["r"] == away_totals["r"]
    winner = None
    if not is_tie:
        winner = "home" if home_totals["r"] > away_totals["r"] else "away"

    highlights = build_report_highlights(db, game)

    mvp_name = None
    if game.mvp_roster_id:
        roster = db.get(SeasonRoster, game.mvp_roster_id)
        if roster:
            player = db.get(Player, roster.player_id)
            mvp_name = player.name if player else None

    return {
        "league_name": league.name if league else "",
        "game_code": game.code,
        "game_date": game.game_date.isoformat(),
        "venue": game.venue,
        "home_team_name": home_team.name if home_team else "",
        "away_team_name": away_team.name if away_team else "",
        "innings": [
            {"inning_no": i.inning_no, "away_runs": i.away_runs, "home_runs": i.home_runs}
            for i in innings
        ],
        "home_totals": home_totals,
        "away_totals": away_totals,
        "is_tie": is_tie,
        "winner": winner,
        "ended_early": game.ended_early,
        "end_reason": game.end_reason,
        "home_pitchers": _pitcher_cards(db, game, game.home_team_id, season)[:6],
        "away_pitchers": _pitcher_cards(db, game, game.away_team_id, season)[:6],
        "mvp_name": mvp_name,
        "home_runs": highlights["home_runs"],
        "multi_hit_batters": highlights["multi_hit_batters"],
        "big_strikeout_pitchers": highlights["big_strikeout_pitchers"],
    }


_END_REASON_ZH = {
    "time_limit": "時間到",
    "mercy": "扣殺(超過分差)",
    "forfeit": "棄權",
    "weather": "天候",
    "other": "其他",
}


def _e(value) -> str:
    return html.escape(str(value))


def _inning_headers(innings: list[dict]) -> str:
    return "".join(f'<div class="inn-cell inn-head">{i["inning_no"]}</div>' for i in innings)


def _inning_row(innings: list[dict], side: str) -> str:
    cells = []
    for i in innings:
        value = i[f"{side}_runs"]
        if value is None:
            cells.append('<div class="inn-cell not-played">/</div>')
        else:
            cells.append(f'<div class="inn-cell">{value}</div>')
    return "".join(cells)


def _totals_cell(value: int, *, big: bool, win: bool | None) -> str:
    cls = "totals-cell"
    if big:
        cls += " totals-big"
        if win is True:
            cls += " totals-win"
        elif win is False:
            cls += " totals-lose"
    return f'<div class="{cls}">{value}</div>'


def _pitcher_card_html(card: dict) -> str:
    badge = f'<span class="pitcher-badge">{_e(card["badge"])}</span>' if card["badge"] else ""
    return f"""
    <div class="pitcher-card">
      <div class="pitcher-name">{_e(card["name"])}{badge}</div>
      <div class="pitcher-line">
        <span>IP {_e(card["ip"])}</span>
        <span>H {card["h"]}</span>
        <span>R {card["r"]}</span>
        <span>ER {card["er"]}</span>
        <span>BB {card["bb"]}</span>
        <span>SO {card["so"]}</span>
        <span>ERA {_e(card["era"])}</span>
      </div>
    </div>
    """


def _highlight_list(entries: list[dict], key: str, suffix: str) -> str:
    if not entries:
        return '<p class="highlight-empty">無</p>'
    items = "".join(
        f'<span class="highlight-pill">{_e(e["player"])} {_e(e[key])}{suffix}</span>' for e in entries
    )
    return f'<div class="highlight-row">{items}</div>'


def render_report_html(data: dict) -> str:
    innings = data["innings"]
    home_win = data["winner"] == "home" if not data["is_tie"] else None
    away_win = data["winner"] == "away" if not data["is_tie"] else None

    # DESIGN_SPEC §1.1: background must carry a >=.82-opacity paper overlay
    # wherever text sits, so the photo reads as ambience, not a legibility
    # risk — stacked as a second background-image layer, photo underneath.
    bg_uri = _background_data_uri()
    body_background = (
        f'linear-gradient(rgba(247,236,210,.85), rgba(244,239,226,.87)), '
        f'url("{bg_uri}") center / cover no-repeat'
        if bg_uri
        else "linear-gradient(160deg, #f7ecd2 0%, #f4efe2 45%, #efe6d0 100%)"
    )

    status_line = ""
    if data["is_tie"]:
        status_line = '<span class="status-pill">和局</span>'
    elif data["ended_early"]:
        reason = _END_REASON_ZH.get(data["end_reason"] or "", data["end_reason"] or "")
        status_line = f'<span class="status-pill">提前結束・{_e(reason)}</span>'

    meta_bits = [data["league_name"]]
    if data["game_code"]:
        meta_bits.append(data["game_code"])
    meta_bits.append(data["game_date"])
    if data["venue"]:
        meta_bits.append(data["venue"])
    meta_line = " · ".join(_e(b) for b in meta_bits if b)

    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Security-Policy" content="{_CSP}" />
<style>
{_font_face_css()}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {CANVAS_W}px; height: {CANVAS_H}px; overflow: hidden;
    background: {body_background};
    font-family: {_FONT_TC};
    /* Pinned rather than "normal": normal line height comes from the font's
       own metrics (Noto Sans CJK ~1.45 vs the PingFang ~1.375 this layout
       was tuned on in T45), and the taller lines overflowed a 3x3 pitcher
       panel. 1.375 keeps the T45 geometry with the bundled fonts. */
    line-height: 1.375;
    color: #14312a;
  }}
  .canvas {{
    width: 100%; height: 100%; padding: {SAFE_MARGIN}px;
    display: flex; flex-direction: column; gap: 28px;
  }}
  .header {{
    display: flex; align-items: baseline; justify-content: space-between; flex: none;
  }}
  .header .meta {{ font-size: 28px; color: #3c5b51; letter-spacing: 0.02em; }}
  .status-pill {{
    font-size: 26px; font-weight: 700; color: #8c5a10;
    background: rgba(245,181,61,0.22); border: 2px solid #d98b1c;
    border-radius: 999px; padding: 6px 24px;
  }}

  .scoreboard {{
    flex: none;
    background: #0f2b26;
    border-radius: 24px;
    padding: 36px 40px;
    color: #e8f0ed;
    display: flex; flex-direction: column; gap: 18px;
  }}
  .score-row {{ display: flex; align-items: center; gap: 12px; }}
  .team-name {{
    width: 320px; font-size: 40px; font-weight: 700;
    font-family: {_FONT_CONDENSED};
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .innings {{ display: flex; gap: 6px; flex: none; }}
  .inn-cell {{
    width: 56px; height: 64px; display: flex; align-items: center; justify-content: center;
    font-family: {_FONT_MONO}; font-weight: 700; font-size: 30px;
    background: #123530; border: 1px solid #1e4a42; border-radius: 6px;
  }}
  .inn-head {{
    height: 32px; font-size: 24px; font-weight: 600; background: transparent; border: none;
    color: #8aa89f;
  }}
  .not-played {{ background: #0d2622; color: #5f7a6f; }}
  .totals {{ display: flex; gap: 10px; flex: none; margin-left: 12px; }}
  .totals-group {{ display: flex; flex-direction: column; align-items: center; gap: 4px; }}
  .totals-label {{ font-size: 24px; color: #8aa89f; }}
  .totals-cell {{
    width: 64px; height: 64px; display: flex; align-items: center; justify-content: center;
    font-family: {_FONT_MONO}; font-weight: 800; font-size: 30px;
    background: #123530; border: 1px solid #1e4a42; border-radius: 6px;
  }}
  .totals-big {{ width: 88px; height: 88px; font-size: 56px; }}
  .totals-win {{ color: #f5b53d; text-shadow: 0 0 22px rgba(245,181,61,0.45); }}
  .totals-lose {{ color: #e8654f; }}

  .lower {{ flex: 1; display: flex; gap: 32px; min-height: 0; }}
  .panel {{
    flex: 1; background: #fffdf7; border: 1px solid #e3d8c0; border-radius: 20px;
    padding: 28px 32px; display: flex; flex-direction: column; gap: 16px; min-height: 0;
    overflow: hidden;
  }}
  .panel-title {{
    font-size: 28px; font-weight: 700; color: #14312a;
    font-family: {_FONT_CONDENSED};
    border-bottom: 2px solid #e3d8c0; padding-bottom: 10px; flex: none;
  }}
  /* Spare height in both panels is shared out by auto margins around each
     team's pitchers and each highlight category, so a short game no longer
     leaves the lower half of the panels empty. Auto margins drop to 0 when
     there is no spare height, so a full panel lays out exactly as before. */
  .pitcher-cards {{ flex: 1 1 auto; display: flex; flex-direction: column; gap: 10px; overflow: hidden; }}
  .team-group {{ flex: none; display: flex; flex-direction: column; gap: 10px; margin: auto 0; }}
  .team-label {{ font-size: 24px; color: #5f7a6f; }}
  .team-group + .team-group .team-label {{ margin-top: 8px; }}
  .pitcher-card {{ flex: none; }}
  .pitcher-name {{
    font-size: 26px; font-weight: 700; display: flex; align-items: center; gap: 10px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .pitcher-badge {{
    font-size: 22px; font-weight: 700; color: #8c5a10; background: rgba(245,181,61,0.18);
    border: 1px solid #d98b1c; border-radius: 999px; padding: 2px 14px;
  }}
  .pitcher-line {{
    font-family: {_FONT_MONO}; font-size: 24px; color: #3c5b51; line-height: 28px;
    display: flex; gap: 18px; flex-wrap: wrap;
  }}
  .highlight-section {{ flex: none; margin: auto 0; }}
  .highlight-label {{ font-size: 24px; color: #5f7a6f; margin-bottom: 8px; }}
  .highlight-row {{ display: flex; flex-wrap: wrap; gap: 10px; }}
  .highlight-pill {{
    font-size: 24px; font-weight: 600; color: #8c5a10; background: rgba(245,181,61,0.16);
    border: 1px solid #d98b1c; border-radius: 999px; padding: 6px 18px;
  }}
  .highlight-empty {{ font-size: 24px; color: #8aa89f; }}
  .mvp-box {{
    flex: none; margin-top: auto; background: #0f2b26; border-radius: 16px; padding: 20px 28px;
    display: flex; align-items: center; gap: 16px;
  }}
  .mvp-label {{ font-size: 24px; color: #f5b53d; font-weight: 700; }}
  .mvp-name {{ font-size: 34px; color: #e8f0ed; font-weight: 800; }}
</style>
</head>
<body>
  <div class="canvas">
    <div class="header">
      <div class="meta">{meta_line}</div>
      {status_line}
    </div>

    <div class="scoreboard">
      <div class="score-row" style="padding-left: 332px;">
        {_inning_headers(innings)}
        <div class="totals" style="margin-left:18px;">
          <div class="totals-group"><span class="totals-label">得分</span></div>
          <div class="totals-group"><span class="totals-label">安打</span></div>
          <div class="totals-group"><span class="totals-label">四壞</span></div>
          <div class="totals-group"><span class="totals-label">三振</span></div>
          <div class="totals-group"><span class="totals-label">失誤</span></div>
        </div>
      </div>
      <div class="score-row">
        <div class="team-name">{_e(data["away_team_name"])}</div>
        <div class="innings">{_inning_row(innings, "away")}</div>
        <div class="totals">
          {_totals_cell(data["away_totals"]["r"], big=True, win=away_win)}
          {_totals_cell(data["away_totals"]["h"], big=False, win=None)}
          {_totals_cell(data["away_totals"]["b"], big=False, win=None)}
          {_totals_cell(data["away_totals"]["k"], big=False, win=None)}
          {_totals_cell(data["away_totals"]["e"], big=False, win=None)}
        </div>
      </div>
      <div class="score-row">
        <div class="team-name">{_e(data["home_team_name"])}</div>
        <div class="innings">{_inning_row(innings, "home")}</div>
        <div class="totals">
          {_totals_cell(data["home_totals"]["r"], big=True, win=home_win)}
          {_totals_cell(data["home_totals"]["h"], big=False, win=None)}
          {_totals_cell(data["home_totals"]["b"], big=False, win=None)}
          {_totals_cell(data["home_totals"]["k"], big=False, win=None)}
          {_totals_cell(data["home_totals"]["e"], big=False, win=None)}
        </div>
      </div>
    </div>

    <div class="lower">
      <div class="panel">
        <div class="panel-title">投手成績</div>
        <div class="pitcher-cards">
          <div class="team-group">
            <div class="team-label">{_e(data["away_team_name"])}</div>
            {"".join(_pitcher_card_html(c) for c in data["away_pitchers"])}
          </div>
          <div class="team-group">
            <div class="team-label">{_e(data["home_team_name"])}</div>
            {"".join(_pitcher_card_html(c) for c in data["home_pitchers"])}
          </div>
        </div>
      </div>
      <div class="panel">
        <div class="panel-title">本場亮點</div>
        <div class="highlight-section">
          <div class="highlight-label">全壘打</div>
          {_highlight_list(data["home_runs"], "count", " 支")}
        </div>
        <div class="highlight-section">
          <div class="highlight-label">猛打賞（單場 2 安以上）</div>
          {_highlight_list(data["multi_hit_batters"], "hits", " 安")}
        </div>
        <div class="highlight-section">
          <div class="highlight-label">單場十振以上</div>
          {_highlight_list(data["big_strikeout_pitchers"], "so", " K")}
        </div>
        {f'<div class="mvp-box"><span class="mvp-label">MVP</span><span class="mvp-name">{_e(data["mvp_name"])}</span></div>' if data["mvp_name"] else ""}
      </div>
    </div>
  </div>
</body>
</html>
"""
