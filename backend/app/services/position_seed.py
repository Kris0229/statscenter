"""Default per-league position list (§3, §5.2). Also duplicated (frozen) in
migration 20260826_0005 — migrations stay self-contained historical
snapshots, so this module is the copy new leagues actually seed from.
"""
from sqlalchemy.orm import Session

from app.models import Position

# (code, name_zh, sort_order)
DEFAULT_POSITIONS = [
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


def seed_default_positions(db: Session, league_id: int) -> None:
    db.add_all(
        Position(league_id=league_id, code=code, name_zh=name_zh, sort_order=sort_order)
        for code, name_zh, sort_order in DEFAULT_POSITIONS
    )
