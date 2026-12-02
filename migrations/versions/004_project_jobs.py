"""Scope review jobs to shared projects while preserving private account jobs."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute(
        "ALTER TABLE service_jobs ADD COLUMN project_id uuid REFERENCES projects(id) ON DELETE CASCADE"
    )
    op.execute(
        "CREATE INDEX service_jobs_project_history ON service_jobs(project_id,created_at DESC)"
    )


def downgrade():
    op.drop_column("service_jobs", "project_id")
