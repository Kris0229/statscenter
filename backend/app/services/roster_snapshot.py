"""Lazily materialize season_rosters (§3, see SeasonRoster docstring).

Resolving a jersey number for a game always goes through here: number ->
active Player on that team -> get-or-create that player's season_rosters row
for the game's season, snapshotting their current number/positions. Once a
row exists for a (season, team, player), it never changes even if the
player's team assignment later changes for a future season.
"""
from collections.abc import Collection

from sqlalchemy.orm import Session

from app.models import GameLineup, PitchingLine, Player, SeasonRoster


def get_or_create_season_roster(
    db: Session, *, league_id: int, season_id: int, team_id: int, player: Player,
) -> SeasonRoster:
    """Get or lazily create the (season, team, player) roster snapshot.

    If a player transferred away earlier in the season (leaving an `inactive`
    row) and later transfers back to the same team, reactivate that existing
    row and update its jersey number/positions rather than inserting a new row
    (SPEC §5.4).
    """
    existing = (
        db.query(SeasonRoster)
        .filter(
            SeasonRoster.season_id == season_id,
            SeasonRoster.team_id == team_id,
            SeasonRoster.player_id == player.id,
        )
        .one_or_none()
    )
    if existing is not None:
        if existing.status != "active":
            existing.status = "active"
            existing.number = player.number
            existing.positions = player.positions
            db.flush()
        return existing

    roster = SeasonRoster(
        league_id=league_id, season_id=season_id, team_id=team_id, player_id=player.id,
        number=player.number, positions=player.positions,
    )
    db.add(roster)
    db.flush()
    return roster


def game_team_roster_ids(db: Session, *, game_id: int, team_id: int) -> set[int]:
    """`roster_id`s this team already has in this game, across both
    `game_lineups` and `pitching_lines` (union, SPEC §5.4). Callers must read
    this *before* their delete-then-insert save wipes the old rows."""
    lineup_ids = db.query(GameLineup.roster_id).filter(
        GameLineup.game_id == game_id, GameLineup.team_id == team_id, GameLineup.roster_id.isnot(None),
    )
    pitching_ids = db.query(PitchingLine.roster_id).filter(
        PitchingLine.game_id == game_id, PitchingLine.team_id == team_id,
        PitchingLine.roster_id.isnot(None),
    )
    return {rid for (rid,) in lineup_ids.union(pitching_ids).all()}


def resolve_roster_by_number(
    db: Session, *, league_id: int, season_id: int, team_id: int, number: int,
    existing_roster_ids: Collection[int],
) -> SeasonRoster | None:
    """Number -> active Player on the team -> that player's season snapshot.

    If no active player currently wears `number` on `team_id`, falls back to an
    existing `season_rosters` snapshot (including `inactive` rows) matching
    `(season_id, team_id, number)` — but only one whose id is in
    `existing_roster_ids`, i.e. a roster row this game already had for this
    team before the current save (see `game_team_roster_ids`). That lets
    reopening a pre-transfer game and re-saving its lineup/pitching still
    resolve a departed player's old jersey number, while a *new* game (or one
    the player never appeared in) gets `None` -> 422 instead of silently
    crediting a transferred-away player to his old team (SPEC §5.4).

    Known limitation: if a new active player on `team_id` has since taken over
    the same jersey number, the currently active player takes precedence over
    any historical inactive snapshot, so re-saving an old game maps the number
    to the new player.
    """
    player = (
        db.query(Player)
        .filter(Player.team_id == team_id, Player.number == number, Player.status == "active")
        .one_or_none()
    )
    if player is not None:
        return get_or_create_season_roster(
            db, league_id=league_id, season_id=season_id, team_id=team_id, player=player,
        )

    if not existing_roster_ids:
        return None
    return (
        db.query(SeasonRoster)
        .filter(
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.team_id == team_id,
            SeasonRoster.number == number,
            SeasonRoster.id.in_(list(existing_roster_ids)),
        )
        .order_by(SeasonRoster.id.desc())
        .first()
    )
