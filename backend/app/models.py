import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SHAPES = ("cube", "sphere", "cylinder", "pyramid")
COLORS = ("blue", "green", "yellow", "pink")
ANCHOR_STORAGES = ("local", "shared")
MIN_SCALE = 0.05
MAX_SCALE = 2.0


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text)
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Space(Base):
    __tablename__ = "spaces"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text)
    sharing_group_uuid: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlacedObject(Base):
    __tablename__ = "placed_objects"
    __table_args__ = (
        CheckConstraint(_in("anchor_storage", ANCHOR_STORAGES), name="ck_placed_objects_anchor_storage"),
        CheckConstraint(_in("shape", SHAPES), name="ck_placed_objects_shape"),
        CheckConstraint(_in("color", COLORS), name="ck_placed_objects_color"),
        CheckConstraint(f"scale >= {MIN_SCALE} AND scale <= {MAX_SCALE}", name="ck_placed_objects_scale"),
        Index("idx_placed_objects_space_updated", "space_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    space_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"))
    anchor_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True)
    anchor_storage: Mapped[str] = mapped_column(Text, server_default="local")
    shape: Mapped[str] = mapped_column(Text)
    color: Mapped[str] = mapped_column(Text)
    scale: Mapped[float] = mapped_column(Float, server_default="0.2")
    local_pose: Mapped[dict[str, Any]] = mapped_column(JSONB)
    last_world_pose: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_by_device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
