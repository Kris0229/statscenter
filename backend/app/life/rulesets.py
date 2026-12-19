"""規則集（life_rulesets）：只增不改的規則與能力快照（BL05，設計文件 §2.1）。

`params` 由 BL09 填（§15 的數值參數）；BL05 先存空物件。
`capabilities` 是建立當時聯盟生效的完整能力開關（試辦預設值合併聯盟覆寫）。
"""
from collections.abc import Sequence
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.life.access import advisory_xact_lock, league_capabilities, league_settings
from app.life.capabilities import CapabilityState, LeagueCapabilities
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
    n+1, n+2, … instead of a unique-key violation.

    BL12 (§9.1): effective_at must be monotonically non-decreasing relative to
    the latest existing version of (league, code).
    """
    _lock(db, league_id, code)
    latest_row = (
        db.query(LifeRuleset.version, LifeRuleset.effective_at)
        .filter(LifeRuleset.league_id == league_id, LifeRuleset.code == code)
        .order_by(LifeRuleset.version.desc())
        .first()
    )
    now_utc = datetime.now(timezone.utc)
    eff_ts = effective_at if effective_at is not None else now_utc
    if eff_ts.tzinfo is None:
        raise ValueError("effective_at must include timezone info")
    if effective_at is not None and eff_ts > now_utc:
        raise ValueError("new ruleset effective_at cannot be in the future")
    if latest_row is not None and eff_ts < latest_row.effective_at:
        raise ValueError("new ruleset effective_at cannot be earlier than the latest version")

    next_version = (int(latest_row.version) if latest_row is not None else 0) + 1
    ruleset = LifeRuleset(
        league_id=league_id,
        code=code,
        version=next_version,
        params=dict(params or {}),
        capabilities=league_capabilities(league_settings(db, league_id)).to_dict(),
        effective_at=eff_ts,
        created_by=created_by,
    )
    db.add(ruleset)
    db.flush()
    return ruleset


def list_ruleset_versions(
    db: Session,
    league_id: int,
    code: str = DEFAULT_CODE,
) -> list[LifeRuleset]:
    """依 version 升冪回傳該聯盟指定 code 的所有規則集版本（BL12 §9.1）。"""
    return list(
        db.query(LifeRuleset)
        .filter(LifeRuleset.league_id == league_id, LifeRuleset.code == code)
        .order_by(LifeRuleset.version.asc())
        .all()
    )


def _ruleset_at_timestamp(versions: Sequence[LifeRuleset], ts: datetime) -> LifeRuleset:
    """取 effective_at <= ts 的最高 version；若全部版本皆晚於 ts 則取第 1 版。

    由高版本往低版本掃描（不提前 break），與 cards.py 的 SQL CASE 完全一致，
    即使舊資料存在生效時間不單調的版本仍保證兩邊判定相同（BL12 審查細節 1）。
    """
    for rs in reversed(versions):
        if rs.effective_at <= ts:
            return rs
    return versions[0]


def resolve_game_ruleset(
    *,
    game_date: date,
    start_time: time | None,
    versions: Sequence[LifeRuleset],
    league_timezone: str = "Asia/Taipei",
) -> LifeRuleset:
    """依設計文件 §9.1 二段歸屬演算法判定單場比賽適用的規則集版本。

    1. 先取 effective_at <= local(game_date, 00:00) 的最新一版作為當日版 v_day（早於第 1 版取第 1 版）。
    2. 唯有當日版 v_day 的 reliable_start_time == COMPLETE 且該場 start_time 非空時，
       才改以 local(game_date, start_time) 再取一次最新版；否則直接採用 v_day。
    """
    if not versions:
        raise ValueError("versions must be non-empty")
    tz = ZoneInfo(league_timezone)
    day_start = datetime.combine(game_date, time.min, tzinfo=tz)
    v_day = _ruleset_at_timestamp(versions, day_start)
    if start_time is None:
        return v_day
    v_day_caps = LeagueCapabilities.from_mapping(v_day.capabilities)
    if v_day_caps.reliable_start_time is CapabilityState.COMPLETE:
        exact_ts = datetime.combine(game_date, start_time, tzinfo=tz)
        return _ruleset_at_timestamp(versions, exact_ts)
    return v_day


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
