"""enable recipient-scoped Supabase Realtime for notifications

Revision ID: 20261202_03
Revises: 20261202_02
"""
from collections.abc import Sequence

from alembic import op

revision: str = "20261202_03"
down_revision: str | None = "20261202_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regprocedure('auth.uid()') IS NOT NULL
               AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
                EXECUTE 'CREATE POLICY notifications_select_own
                    ON notifications FOR SELECT TO authenticated
                    USING (recipient_id = auth.uid())';
                GRANT SELECT ON notifications TO authenticated;

                IF EXISTS (
                    SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime'
                ) AND NOT EXISTS (
                    SELECT 1 FROM pg_publication_tables
                    WHERE pubname = 'supabase_realtime'
                      AND schemaname = current_schema()
                      AND tablename = 'notifications'
                ) THEN
                    ALTER PUBLICATION supabase_realtime ADD TABLE notifications;
                END IF;
            END IF;
        END;
        $$
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_publication_tables
                WHERE pubname = 'supabase_realtime'
                  AND schemaname = current_schema()
                  AND tablename = 'notifications'
            ) THEN
                ALTER PUBLICATION supabase_realtime DROP TABLE notifications;
            END IF;

            IF EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = current_schema()
                  AND tablename = 'notifications'
                  AND policyname = 'notifications_select_own'
            ) THEN
                DROP POLICY notifications_select_own ON notifications;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE SELECT ON notifications FROM authenticated;
            END IF;
            ALTER TABLE notifications DISABLE ROW LEVEL SECURITY;
        END;
        $$
        """
    )
