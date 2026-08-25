"""Lazily materialize season_rosters (§3, see SeasonRoster docstring).

Resolving a jersey number for a game always goes through here: number ->
active Player on that team -> get-or-create that player's season_rosters row
for the game's season, snapshotting their current number/positions. Once a
row exists for a (season, team, player), it never changes even if the
player's team assignment later changes for a future season.
"""
from sqlalchemy.orm import Session

from app.models import Player, SeasonRoster


def get_or_create_season_roster(
    db: Session, *, league_id: int, season_id: int, team_id: int, player: Player,
) -> SeasonRoster:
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
        return existing

    roster = SeasonRoster(
        league_id=league_id, season_id=season_id, team_id=team_id, player_id=player.id,
        number=player.number, positions=player.positions,
    )
    db.add(roster)
    db.flush()
    return roster


def resolve_roster_by_number(
    db: Session, *, league_id: int, season_id: int, team_id: int, number: int,
) -> SeasonRoster | None:
    """Number -> active Player on the team -> that player's season snapshot.

    Returns None if no active player on the team currently has this number
    (the caller decides how to surface that — e.g. §5.2's "not found, confirm
    to proceed" prompt in the score-entry UI).
    """
    player = (
        db.query(Player)
        .filter(Player.team_id == team_id, Player.number == number, Player.status == "active")
        .one_or_none()
    )
    if player is None:
        return None
    return get_or_create_season_roster(
        db, league_id=league_id, season_id=season_id, team_id=team_id, player=player,
    )
