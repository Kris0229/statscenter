"""規則集（life_rulesets）：只增不改的規則與能力快照（BL05，設計文件 §2.1）。

`params` 由 BL09 填（§15 的數值參數）；BL05 先存空物件。
`capabilities` 是建立當時聯盟生效的完整能力開關（試辦預設值合併聯盟覆寫）。
"""
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.life.access import advisory_xact_lock, league_capabilities, league_settings
from app.life.models import LifeRuleset
from app.life.r1_params import DEFAULT_R1_PARAMS

DEFAULT_CODE = "R1"


def create_ruleset_version(
    db: Session,
    league_id: int,
    code: str = DEFAULT_CODE,
    *,
    params: dict | None = None,
    created_by: int | None = None,
    effective_at: datetime | None = None,
) -> LifeRuleset:
    """Appends the next version for (league, code). Concurrent callers are
    serialised by a transaction lock on (league, code), so they get versions
    n+1, n+2, … instead of a unique-key violation."""
    _lock(db, league_id, code)
    latest = (
        db.query(func.max(LifeRuleset.version))
        .filter(LifeRuleset.league_id == league_id, LifeRuleset.code == code)
        .scalar()
    )
    ruleset = LifeRuleset(
        league_id=league_id,
        code=code,
        version=(latest or 0) + 1,
        params=dict(params or {}),
        capabilities=league_capabilities(league_settings(db, league_id)).to_dict(),
        created_by=created_by,
    )
    if effective_at is not None:
        ruleset.effective_at = effective_at
    db.add(ruleset)
    db.flush()
    return ruleset


def current_ruleset(
    db: Session,
    league_id: int,
    code: str = DEFAULT_CODE,
    *,
    params: dict | None = None,
    created_by: int | None = None,
    now: datetime | None = None,
) -> LifeRuleset:
    """The league's ruleset in effect now: the highest version whose
    effective_at has passed. If the league has none at all, creates version 1."""
    fixed_now = now
    now = fixed_now or datetime.now(timezone.utc)
    effective = _effective(db, league_id, code, now)
    if effective is not None:
        return effective
    # Lazy init: take the lock, then look again — a concurrent caller may have
    # just created version 1 (READ COMMITTED: the re-query sees its commit).
    # Without a caller-fixed `now`, re-read the clock after the lock: the
    # winner may have stamped version 1 later than our first reading.
    _lock(db, league_id, code)
    if fixed_now is None:
        now = datetime.now(timezone.utc)
    effective = _effective(db, league_id, code, now)
    if effective is not None:
        return effective
    any_version = (
        db.query(LifeRuleset.id).filter(LifeRuleset.league_id == league_id, LifeRuleset.code == code).first()
    )
    if any_version is not None:
        raise LookupError(f"ruleset {code} of league {league_id} has no version in effect yet")
    return create_ruleset_version(
        db, league_id, code, params=params, created_by=created_by, effective_at=now,
    )


def current_r1_ruleset(
    db: Session,
    league_id: int,
    *,
    created_by: int | None = None,
    now: datetime | None = None,
) -> LifeRuleset:
    """BL10：取得聯盟生效的 R1 規則集；若尚未建立，將 R1 參數寫入 params 建立第 1 版。"""
    return current_ruleset(
        db,
        league_id,
        DEFAULT_CODE,
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        created_by=created_by,
        now=now,
    )


def _lock(db: Session, league_id: int, code: str) -> None:
    advisory_xact_lock(db, f"life_rulesets:{league_id}:{code}")


def _effective(db: Session, league_id: int, code: str, now: datetime) -> LifeRuleset | None:
    return (
        db.query(LifeRuleset)
        .filter(
            LifeRuleset.league_id == league_id,
            LifeRuleset.code == code,
            LifeRuleset.effective_at <= now,
        )
        .order_by(LifeRuleset.version.desc())
        .populate_existing()
        .first()
    )
