"""Esquema inicial: devices, spaces y placed_objects.

Revision ID: 0001_init
Revises:
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "devices",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("api_key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "spaces",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("sharing_group_uuid", UUID(as_uuid=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "placed_objects",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("space_id", UUID(as_uuid=True), sa.ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("anchor_uuid", UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("anchor_storage", sa.Text, nullable=False, server_default="local"),
        sa.Column("shape", sa.Text, nullable=False),
        sa.Column("color", sa.Text, nullable=False),
        sa.Column("scale", sa.Float, nullable=False, server_default="0.2"),
        sa.Column("local_pose", JSONB, nullable=False),
        sa.Column("last_world_pose", JSONB),
        sa.Column("created_by_device_id", UUID(as_uuid=True), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("anchor_storage IN ('local', 'shared')", name="ck_placed_objects_anchor_storage"),
        sa.CheckConstraint("shape IN ('cube', 'sphere', 'cylinder', 'pyramid')", name="ck_placed_objects_shape"),
        sa.CheckConstraint("color IN ('blue', 'green', 'yellow', 'pink')", name="ck_placed_objects_color"),
        sa.CheckConstraint("scale >= 0.05 AND scale <= 2.0", name="ck_placed_objects_scale"),
    )
    op.create_index("idx_placed_objects_space_updated", "placed_objects", ["space_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("idx_placed_objects_space_updated", table_name="placed_objects")
    op.drop_table("placed_objects")
    op.drop_table("spaces")
    op.drop_table("devices")
