"""Contact PII visibility (BUILD_SPEC §8: email/phone visible only to Admin
and the player's own linked account; everyone else sees them as None).
"""
from app.models import Player, User


def visible_pii(player: Player, viewer: User) -> dict:
    is_admin = viewer.role == "admin"
    is_self = player.user_id is not None and player.user_id == viewer.id
    if is_admin or is_self:
        return {"email": player.email, "phone": player.phone}
    return {"email": None, "phone": None}
