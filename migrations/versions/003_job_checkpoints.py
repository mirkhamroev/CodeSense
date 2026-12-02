"""Tie service graph checkpoints to durable queue identities."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""CREATE TABLE job_checkpoints (
        job_id uuid NOT NULL REFERENCES service_jobs(id) ON DELETE CASCADE,
        checkpoint_id text NOT NULL, checkpoint jsonb NOT NULL,
        PRIMARY KEY(job_id,checkpoint_id))""")


def downgrade():
    op.drop_table("job_checkpoints")
