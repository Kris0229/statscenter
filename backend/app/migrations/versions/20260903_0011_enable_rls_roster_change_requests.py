"""enable_rls_roster_change_requests — close PostgREST exposure on an out-of-band table

`roster_change_requests` is not created by any migration in this repo
and isn't referenced anywhere in the backend — it exists on the Supabase
database but was created directly against it (SQL editor / Table
Editor), outside Alembic. Guard the ALTER TABLE on its existence so this
migration is a safe no-op on a database provisioned purely from this
repo's migrations (local dev, CI), while still closing the PostgREST
exposure where the table actually lives (Supabase prod).

Revision ID: 20260903_0011
Revises: 20260903_0010
Create Date: 2026-09-03
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20260903_0011"
down_revision: Union[str, None] = "20260903_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('public.roster_change_requests') IS NOT NULL THEN
                ALTER TABLE public.roster_change_requests ENABLE ROW LEVEL SECURITY;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('public.roster_change_requests') IS NOT NULL THEN
                ALTER TABLE public.roster_change_requests DISABLE ROW LEVEL SECURITY;
            END IF;
        END $$;
        """
    )
