"""Default per-league position list, by sport (§3, §5.2). Also duplicated
(frozen) in migrations 20260826_0005/0006 — migrations stay self-contained
historical snapshots, so this module is the copy new leagues actually seed
from.
"""
from sqlalchemy.orm import Session

from app.models import Position

# (code, name_zh, sort_order)
DEFAULT_POSITIONS_BASEBALL = [
    ("P", "投手", 1),
    ("C", "捕手", 2),
    ("1B", "一壘手", 3),
    ("2B", "二壘手", 4),
    ("3B", "三壘手", 5),
    ("SS", "游擊手", 6),
    ("LF", "左外野手", 7),
    ("CF", "中外野手", 8),
    ("RF", "右外野手", 9),
    ("DH", "指定打擊", 10),
]

# Slow-pitch softball: 10 fielders, 自由手 (rover/short fielder) instead of DH.
# TODO(confirm): adjust to this league's exact rule variant if it differs
# (e.g. co-ed leagues sometimes use 4 outfielders instead of a rover).
DEFAULT_POSITIONS_SOFTBALL = [
    ("P", "投手", 1),
    ("C", "捕手", 2),
    ("1B", "一壘手", 3),
    ("2B", "二壘手", 4),
    ("3B", "三壘手", 5),
    ("SS", "游擊手", 6),
    ("LF", "左外野手", 7),
    ("CF", "中外野手", 8),
    ("RF", "右外野手", 9),
    ("SF", "自由手", 10),
]

DEFAULT_POSITIONS_BY_SPORT = {
    "baseball": DEFAULT_POSITIONS_BASEBALL,
    "softball": DEFAULT_POSITIONS_SOFTBALL,
}


def seed_default_positions(db: Session, league_id: int, sport: str = "baseball") -> None:
    db.add_all(
        Position(league_id=league_id, code=code, name_zh=name_zh, sort_order=sort_order)
        for code, name_zh, sort_order in DEFAULT_POSITIONS_BY_SPORT[sport]
    )
