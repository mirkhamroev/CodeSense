"""Keep human decisions independently of job processing and export outcomes."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""CREATE TABLE review_decisions(
        review_id uuid NOT NULL REFERENCES service_jobs(id) ON DELETE CASCADE,
        artifact text NOT NULL CHECK(artifact IN ('summary','patch','commit')),
        actor uuid NOT NULL REFERENCES users(id), decision text NOT NULL CHECK(decision IN ('approved','rejected')),
        decided_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(review_id,artifact))""")
    op.execute("""INSERT INTO review_decisions(review_id,artifact,actor,decision,decided_at)
        SELECT DISTINCT ON (entity_id,details->>'artifact') entity_id, details->>'artifact', user_id,'approved',a.created_at
        FROM audit_log a JOIN service_jobs j ON j.id=a.entity_id
        WHERE a.action='approve_export' AND details->>'artifact' IN ('summary','patch','commit')
        ORDER BY entity_id,details->>'artifact',a.created_at DESC""")


def downgrade():
    op.drop_table("review_decisions")
