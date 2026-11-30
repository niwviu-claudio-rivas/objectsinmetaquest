import math
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from app.models import MAX_SCALE, MIN_SCALE

Shape = Literal["cube", "sphere", "cylinder", "pyramid"]
Color = Literal["blue", "green", "yellow", "pink"]
AnchorStorage = Literal["local", "shared"]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
Scale = Annotated[float, Field(ge=MIN_SCALE, le=MAX_SCALE, allow_inf_nan=False)]


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class Vector3(CamelModel):
    x: FiniteFloat
    y: FiniteFloat
    z: FiniteFloat


class Quaternion(CamelModel):
    x: FiniteFloat
    y: FiniteFloat
    z: FiniteFloat
    w: FiniteFloat


class Pose(CamelModel):
    """Metros, sistema de coordenadas de Unity (Y arriba)."""

    position: Vector3
    rotation: Quaternion

    @field_validator("rotation")
    @classmethod
    def _unit_quaternion(cls, q: Quaternion) -> Quaternion:
        length = math.sqrt(q.x**2 + q.y**2 + q.z**2 + q.w**2)
        if not 0.9 <= length <= 1.1:
            raise ValueError("rotation debe ser un cuaternión unitario")
        return Quaternion(x=q.x / length, y=q.y / length, z=q.z / length, w=q.w / length)


IDENTITY_POSE = Pose(position=Vector3(x=0, y=0, z=0), rotation=Quaternion(x=0, y=0, z=0, w=1))


# ---------- Spaces ----------
class CreateSpace(CamelModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name no puede estar vacío")
        return v


class SpaceOut(CamelModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    sharing_group_uuid: uuid.UUID | None
    created_at: datetime


# ---------- Objects ----------
class CreatePlacedObject(CamelModel):
    anchor_uuid: uuid.UUID
    anchor_storage: AnchorStorage = "local"
    shape: Shape
    color: Color
    scale: Scale = 0.2
    local_pose: Pose = IDENTITY_POSE
    last_world_pose: Pose | None = None


class UpdatePlacedObject(CamelModel):
    anchor_uuid: uuid.UUID | None = None
    anchor_storage: AnchorStorage | None = None
    shape: Shape | None = None
    color: Color | None = None
    scale: Scale | None = None
    local_pose: Pose | None = None
    last_world_pose: Pose | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "UpdatePlacedObject":
        sent = {k: v for k, v in self.model_dump(exclude_unset=True).items()}
        if not sent:
            raise ValueError("Debe enviar al menos un campo")
        if any(v is None for v in sent.values()):
            raise ValueError("Los campos enviados no pueden ser null")
        return self

    def changes(self) -> dict[str, Any]:
        """Campos enviados, con las poses serializadas como dict para JSONB."""
        out: dict[str, Any] = {}
        for field in self.model_fields_set:
            value = getattr(self, field)
            out[field] = value.model_dump() if isinstance(value, Pose) else value
        return out


class PlacedObjectOut(CamelModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    space_id: uuid.UUID
    anchor_uuid: uuid.UUID
    anchor_storage: AnchorStorage
    shape: Shape
    color: Color
    scale: float
    local_pose: Pose
    last_world_pose: Pose | None
    created_by_device_id: uuid.UUID
    version: int
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    @field_validator("scale")
    @classmethod
    def _round(cls, v: float) -> float:
        return round(v, 4)


class ErrorOut(BaseModel):
    statusCode: int
    message: str
    details: Any | None = None
