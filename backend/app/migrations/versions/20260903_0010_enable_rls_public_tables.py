"""enable_rls_public_tables — close the Supabase PostgREST exposure

This app never uses Supabase Auth/PostgREST — the FastAPI backend is the
only intended data path, connecting as the `postgres` table owner via
DATABASE_URL, and enforcing its own JWT auth per request. But every
Supabase project auto-provisions a REST API (`/rest/v1/<table>`) over
every table in the `public` schema, reachable with the project's `anon`
key. With RLS disabled, Supabase's default grants let that API read and
write every row in every table — including `users.password_hash` and
`users.email` — regardless of whether the app ever calls it itself.

Enabling RLS with *no* policies makes PostgREST's `anon`/`authenticated`
roles see zero rows and have all writes denied (the Postgres default
when RLS is on and unpoliced), while leaving this backend's own access
untouched: RLS never restricts the table owner unless `FORCE ROW LEVEL
SECURITY` is also set, which this migration deliberately does not do.

Revision ID: 20260903_0010
Revises: 20260827_0009
Create Date: 2026-09-03
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20260903_0010"
down_revision: Union[str, None] = "20260827_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = [
    "alembic_version",
    "audit_logs",
    "batting_lines",
    "game_innings",
    "game_lineups",
    "game_team_totals",
    "games",
    "leagues",
    "media",
    "pitching_lines",
    "players",
    "positions",
    "report_images",
    "reports",
    "season_rosters",
    "season_team_divisions",
    "seasons",
    "teams",
    "users",
]


def upgrade() -> None:
    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
