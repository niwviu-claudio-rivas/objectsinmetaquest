import re
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentDevice, current_device
from app.db import get_session
from app.models import PlacedObject
from app.routers.spaces import get_space_or_404
from app.schemas import CreatePlacedObject, PlacedObjectOut, UpdatePlacedObject

router = APIRouter(prefix="/v1", tags=["Objects"], dependencies=[Depends(current_device)])
Session = Annotated[AsyncSession, Depends(get_session)]

_IF_MATCH = re.compile(r'^(?:W/)?"?(\d+)"?$')
_ANCHOR_TAKEN = "anchorUuid ya está registrado en otro objeto"


def _etag(version: int) -> str:
    return f'"{version}"'


def _parse_if_match(value: str | None) -> int:
    if value is None or not value.strip():
        raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED, "Falta el encabezado If-Match")
    match = _IF_MATCH.match(value.strip())
    if not match:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "If-Match debe ser la versión numérica del objeto")
    return int(match.group(1))


async def _get_active(session: AsyncSession, object_id: uuid.UUID) -> PlacedObject:
    obj = await session.scalar(
        select(PlacedObject).where(PlacedObject.id == object_id, PlacedObject.deleted_at.is_(None))
    )
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Objeto no encontrado")
    return obj


def _reusable(existing: PlacedObject, space_id: uuid.UUID) -> PlacedObject:
    if existing.space_id != space_id or existing.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, _ANCHOR_TAKEN)
    return existing


@router.get(
    "/spaces/{space_id}/objects",
    operation_id="listObjects",
    summary="Lista los objetos activos de un espacio",
    response_model=list[PlacedObjectOut],
)
async def list_objects(
    space_id: uuid.UUID,
    session: Session,
    updated_since: Annotated[datetime | None, Query(alias="updatedSince")] = None,
):
    await get_space_or_404(session, space_id)
    query = select(PlacedObject).where(PlacedObject.space_id == space_id)
    if updated_since is not None:
        # Sincronización incremental: incluye los borrados para que el visor los quite.
        query = query.where(PlacedObject.updated_at >= updated_since)
    else:
        query = query.where(PlacedObject.deleted_at.is_(None))
    return (await session.scalars(query.order_by(PlacedObject.created_at))).all()


@router.post(
    "/spaces/{space_id}/objects",
    operation_id="createObject",
    summary="Registra un objeto colocado (idempotente por anchorUuid)",
    status_code=status.HTTP_201_CREATED,
    response_model=PlacedObjectOut,
    responses={200: {"description": "Ya existía (reintento idempotente)"}},
)
async def create_object(
    space_id: uuid.UUID,
    body: CreatePlacedObject,
    session: Session,
    device: CurrentDevice,
    response: Response,
):
    await get_space_or_404(session, space_id)

    existing = await session.scalar(select(PlacedObject).where(PlacedObject.anchor_uuid == body.anchor_uuid))
    if existing is not None:
        obj = _reusable(existing, space_id)
        response.status_code = status.HTTP_200_OK
        response.headers["ETag"] = _etag(obj.version)
        return obj

    obj = PlacedObject(
        space_id=space_id,
        anchor_uuid=body.anchor_uuid,
        anchor_storage=body.anchor_storage,
        shape=body.shape,
        color=body.color,
        scale=body.scale,
        local_pose=body.local_pose.model_dump(),
        last_world_pose=body.last_world_pose.model_dump() if body.last_world_pose else None,
        created_by_device_id=device.id,
    )
    session.add(obj)
    try:
        await session.commit()
    except IntegrityError:
        # Carrera entre dos reintentos simultáneos con el mismo anchorUuid.
        await session.rollback()
        winner = await session.scalar(select(PlacedObject).where(PlacedObject.anchor_uuid == body.anchor_uuid))
        if winner is None:
            raise
        obj = _reusable(winner, space_id)
        response.status_code = status.HTTP_200_OK
    else:
        await session.refresh(obj)
    response.headers["ETag"] = _etag(obj.version)
    return obj


@router.get(
    "/objects/{object_id}", operation_id="getObject", summary="Obtiene un objeto", response_model=PlacedObjectOut
)
async def get_object(object_id: uuid.UUID, session: Session, response: Response):
    obj = await _get_active(session, object_id)
    response.headers["ETag"] = _etag(obj.version)
    return obj


@router.patch(
    "/objects/{object_id}",
    operation_id="updateObject",
    summary="Actualiza forma, color, escala, pose o ancla",
    response_model=PlacedObjectOut,
)
async def update_object(
    object_id: uuid.UUID,
    body: UpdatePlacedObject,
    session: Session,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
):
    expected = _parse_if_match(if_match)
    stmt = (
        update(PlacedObject)
        .where(
            PlacedObject.id == object_id,
            PlacedObject.version == expected,
            PlacedObject.deleted_at.is_(None),
        )
        .values(**body.changes(), version=PlacedObject.version + 1, updated_at=func.now())
        .returning(PlacedObject.id)
    )
    try:
        updated = await session.scalar(stmt)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _ANCHOR_TAKEN) from None

    if updated is None:
        current = await _get_active(session, object_id)  # 404 si no existe o está borrado
        raise HTTPException(
            status.HTTP_412_PRECONDITION_FAILED,
            f"La versión no coincide (actual: {current.version}); recarga y reintenta",
        )
    session.expire_all()
    obj = await _get_active(session, object_id)
    response.headers["ETag"] = _etag(obj.version)
    return obj


@router.delete(
    "/objects/{object_id}",
    operation_id="deleteObject",
    summary="Borra (soft delete) un objeto; idempotente",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_object(object_id: uuid.UUID, session: Session) -> Response:
    obj = await session.get(PlacedObject, object_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Objeto no encontrado")
    if obj.deleted_at is None:
        await session.execute(
            update(PlacedObject)
            .where(PlacedObject.id == object_id, PlacedObject.deleted_at.is_(None))
            .values(deleted_at=func.now(), updated_at=func.now(), version=PlacedObject.version + 1)
        )
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
