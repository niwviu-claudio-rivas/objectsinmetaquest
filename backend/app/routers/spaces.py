import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_device
from app.db import get_session
from app.models import Space
from app.schemas import CreateSpace, SpaceOut

router = APIRouter(prefix="/v1/spaces", tags=["Spaces"], dependencies=[Depends(current_device)])
Session = Annotated[AsyncSession, Depends(get_session)]


async def get_space_or_404(session: AsyncSession, space_id: uuid.UUID) -> Space:
    space = await session.get(Space, space_id)
    if space is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Espacio no encontrado")
    return space


@router.get("", operation_id="listSpaces", summary="Lista los espacios", response_model=list[SpaceOut])
async def list_spaces(session: Session):
    return (await session.scalars(select(Space).order_by(Space.created_at))).all()


@router.post(
    "",
    operation_id="createSpace",
    summary="Crea un espacio",
    status_code=status.HTTP_201_CREATED,
    response_model=SpaceOut,
)
async def create_space(body: CreateSpace, session: Session):
    space = Space(name=body.name)
    session.add(space)
    await session.commit()
    await session.refresh(space)
    return space


@router.get("/{space_id}", operation_id="getSpace", summary="Obtiene un espacio", response_model=SpaceOut)
async def get_space(space_id: uuid.UUID, session: Session):
    return await get_space_or_404(session, space_id)
