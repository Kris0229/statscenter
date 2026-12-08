"""Contact PII visibility (BUILD_SPEC §8: email/phone visible only to Admin
and the player's own linked account; everyone else sees them as None).
"""
from typing import TYPE_CHECKING

from app.models import Player

if TYPE_CHECKING:  # app.api.deps imports services; keep this a type-only import
    from app.api.deps import Principal


def visible_pii(player: Player, viewer: "Principal") -> dict:
    is_admin = viewer.role == "admin"
    is_self = player.user_id is not None and player.user_id == viewer.id
    if is_admin or is_self:
        return {"email": player.email, "phone": player.phone}
    return {"email": None, "phone": None}
