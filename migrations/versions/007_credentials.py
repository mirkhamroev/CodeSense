"""Encrypted repository credentials and social sign-in settings."""
from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("ALTER TABLE users ADD COLUMN google_id text UNIQUE")
    op.execute("""CREATE TABLE github_credentials (
        user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        repository text NOT NULL, secret bytea NOT NULL)""")
    op.execute("""CREATE TABLE oauth_settings (
        provider text PRIMARY KEY, client_id text NOT NULL, secret bytea NOT NULL)""")


def downgrade():
    op.drop_table("oauth_settings")
    op.drop_table("github_credentials")
    op.drop_column("users", "google_id")
