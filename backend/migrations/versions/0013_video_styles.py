"""Store editable production guides and per-run snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0013_video_styles"
down_revision = "0012_schedule_effective"
branch_labels = None
depends_on = None


def upgrade():
    schema = sa.inspect(op.get_bind())
    if not schema.has_table("video_styles"):
        op.create_table("video_styles", sa.Column("slug", sa.String(80), primary_key=True),
                        sa.Column("name", sa.String(120), nullable=False), sa.Column("markdown", sa.Text(), nullable=False))
    if "style_snapshot" not in {col["name"] for col in schema.get_columns("automation_runs")}:
        op.add_column("automation_runs", sa.Column("style_snapshot", sa.JSON()))


def downgrade():
    op.drop_column("automation_runs", "style_snapshot")
    op.drop_table("video_styles")
