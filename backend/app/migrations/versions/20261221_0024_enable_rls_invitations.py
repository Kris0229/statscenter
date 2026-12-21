"""enable_rls_invitations — close PostgREST exposure on invitations (T51)

`invitations` stores invite tokens, but RLS was never enabled on it.
20260903_0010 enabled RLS on a fixed list of the tables that existed at
the time, and 20260905_0012 created `invitations` two days later without
doing the same. Tables added after that (league_memberships,
refresh_tokens, the life_ tables) each enable RLS in their own migration,
so `invitations` is the only table in `public` left with RLS disabled
(confirmed on a database built from these migrations, and in the Supabase
dashboard on prod).

RLS is enabled with no policy, for the same reason as 20260903_0010:
PostgREST's `anon`/`authenticated` roles then see zero rows and have all
writes denied, while this backend, which connects as the `postgres` table
owner via DATABASE_URL, is not affected. RLS never restricts the table
owner unless `FORCE ROW LEVEL SECURITY` is also set, which this migration
deliberately does not do.

How to revert
-------------
    alembic downgrade 20261220_0023

Downgrade only disables RLS on `invitations` again; no data is touched.

Revision ID: 20261221_0024
Revises: 20261220_0023
Create Date: 2026-12-21
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261221_0024"
down_revision: Union[str, None] = "20261220_0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.invitations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("ALTER TABLE public.invitations DISABLE ROW LEVEL SECURITY")
