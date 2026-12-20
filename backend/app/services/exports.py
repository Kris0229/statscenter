"""Excel exports (BUILD_SPEC §6.5): league leaderboards and a single game's
boxscore, both as openpyxl workbooks — all-Chinese headers, matching the
league's own rule that no bare English stat abbreviation appears anywhere
a person reads it (§4.6).
"""
import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

_HEADER_STYLE = (Font(bold=True), PatternFill("solid", fgColor="F0E8D6"))

_BATTING_HEADERS = [
    ("rank", "名次"), ("player_name", "球員"), ("g", "出賽"), ("pa", "打席"), ("ab", "打數"),
    ("r", "得分"), ("h", "安打"), ("b2", "二壘打"), ("b3", "三壘打"), ("hr", "全壘打"),
    ("rbi", "打點"), ("bb", "四壞"), ("hp", "觸身"), ("so", "三振"), ("sb", "盜壘"), ("cs", "盜壘失敗"),
    ("avg", "打擊率"), ("obp", "上壘率"), ("slg", "長打率"), ("ops", "OPS"), ("qualified", "達標"),
]
_PITCHING_HEADERS = [
    ("rank", "名次"), ("player_name", "球員"), ("g", "出賽"), ("gs", "先發"), ("w", "勝"), ("l", "敗"),
    ("sv", "救援成功"), ("cg", "完投"), ("sho", "完封"), ("outs", "局數(出局數)"), ("bb", "四壞"),
    ("so", "三振"), ("h", "被安打"), ("hr", "被全壘打"), ("r", "失分"), ("er", "自責分"),
    ("era", "防禦率"), ("whip", "WHIP"), ("oppavg", "被打擊率"), ("qualified", "達標"),
]


def _write_sheet(ws: Worksheet, headers: list[tuple[str, str]], rows: list[dict]) -> None:
    ws.append([label for _, label in headers])
    for cell in ws[1]:
        cell.font, cell.fill = _HEADER_STYLE
    for row in rows:
        ws.append([row.get(key) for key, _ in headers])
    for i, (_key, label) in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(len(label) * 2, 8)


def build_leaderboard_workbook(
    batting_rows: list[dict], pitching_rows: list[dict], *, season_name: str,
) -> openpyxl.Workbook:
    wb = openpyxl.Workbook()
    batting_ws = wb.active
    batting_ws.title = "打擊排行"
    _write_sheet(batting_ws, _BATTING_HEADERS, batting_rows)

    pitching_ws = wb.create_sheet("投手排行")
    _write_sheet(pitching_ws, _PITCHING_HEADERS, pitching_rows)

    for ws in (batting_ws, pitching_ws):
        ws.insert_rows(1)
        ws["A1"] = f"賽季:{season_name}"
        ws["A1"].font = Font(bold=True, italic=True)

    return wb


def build_boxscore_workbook(boxscore: dict) -> openpyxl.Workbook:
    wb = openpyxl.Workbook()

    summary_ws = wb.active
    summary_ws.title = "比分"
    game = boxscore["game"]
    summary_ws.append([f"{boxscore['away']['team']['name']} @ {boxscore['home']['team']['name']}"])
    summary_ws.append([game["date"], game.get("venue") or "", game.get("code") or ""])
    summary_ws.append([])
    innings = list(
        range(1, max(len(boxscore["line_score"]["home"]), len(boxscore["line_score"]["away"])) + 1),
    )
    summary_ws.append(["球隊", *[str(i) for i in innings], "得分", "安打", "失誤"])
    for side_key in ("away", "home"):
        side = boxscore[side_key]
        ls = boxscore["line_score"]
        runs = ls[side_key]
        totals = ls[f"{side_key}_totals"]
        row = [side["team"]["name"]]
        row += ["" if runs[i] is None else runs[i] if i < len(runs) else "" for i in range(len(innings))]
        row += [totals["r"], totals["h"], totals["e"]]
        summary_ws.append(row)

    batting_headers = [
        ("order", "打序"), ("name", "姓名"), ("pos", "守位"), ("ab", "打數"), ("r", "得分"),
        ("h", "安打"), ("rbi", "打點"), ("bb", "四壞"), ("so", "三振"), ("avg", "打擊率"),
    ]
    batting_ws = wb.create_sheet("打擊")
    batting_ws.append(["球隊", *[label for _, label in batting_headers]])
    for cell in batting_ws[1]:
        cell.font, cell.fill = _HEADER_STYLE
    for side_key in ("away", "home"):
        side = boxscore[side_key]
        for row in side["batting"]:
            batting_ws.append([side["team"]["name"], *[row.get(key) for key, _ in batting_headers]])

    pitching_headers = [
        ("name", "投手"), ("ip", "投球局數"), ("h", "被安打"), ("r", "失分"), ("er", "自責分"),
        ("bb", "四壞"), ("so", "三振"), ("hr", "被全壘打"), ("era", "防禦率"), ("decision", "勝敗"),
    ]
    pitching_ws = wb.create_sheet("投手")
    pitching_ws.append(["球隊", *[label for _, label in pitching_headers]])
    for cell in pitching_ws[1]:
        cell.font, cell.fill = _HEADER_STYLE
    for side_key in ("away", "home"):
        side = boxscore[side_key]
        for row in side["pitching"]:
            pitching_ws.append([side["team"]["name"], *[row.get(key) for key, _ in pitching_headers]])

    for ws in (summary_ws, batting_ws, pitching_ws):
        for col in ws.columns:
            length = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[col[0].column_letter].width = max(length + 2, 8)

    return wb
