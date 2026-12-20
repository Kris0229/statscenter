"""Request-field types for columns stored as Postgres ENUMs (T47).

The allowed values are read from the ENUM declarations the migrations use, so
the API accepts exactly what the database accepts; anything else is a 422 at
validation instead of a failed enum cast (500) at commit.
"""
from typing import Annotated, Literal

from pydantic import BeforeValidator

from app.models.enums import entity_status_enum, game_status_enum, player_title_enum

EntityStatus = Literal[tuple(entity_status_enum.enums)]
GameStatus = Literal[tuple(game_status_enum.enums)]
PlayerTitle = Literal[tuple(player_title_enum.enums)]

# POST players has always treated "" like an omitted title ("member").
PlayerTitleOrDefault = Annotated[
    PlayerTitle | None, BeforeValidator(lambda v: None if v == "" else v),
]
