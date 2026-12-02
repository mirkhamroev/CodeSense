"""Durable service jobs and hashed browser sessions."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
        CREATE TABLE browser_sessions (
            digest text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id),
            expires_at timestamptz NOT NULL DEFAULT now() + interval '12 hours'
        );
        CREATE TABLE service_jobs (
            id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES users(id),
            kind text NOT NULL, payload jsonb NOT NULL,
            status text NOT NULL DEFAULT 'queued', result jsonb,
            attempts integer NOT NULL DEFAULT 0,
            available_at timestamptz NOT NULL DEFAULT now(),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX service_queue ON service_jobs(kind,status,available_at);
    """)


def downgrade():
    op.drop_table("service_jobs")
    op.drop_table("browser_sessions")
