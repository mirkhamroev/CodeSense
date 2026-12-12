"""Associate GitHub login with a stable numeric provider identity."""
from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("ALTER TABLE users ADD COLUMN github_id bigint UNIQUE")


def downgrade():
    op.drop_column("users", "github_id")
