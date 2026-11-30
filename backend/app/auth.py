import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import Device

DEVICE_KEY_PREFIX = "oqd_"
_LAST_SEEN_THROTTLE = timedelta(minutes=1)


def generate_device_key() -> str:
    """Llave aleatoria de 256 bits. Solo se muestra una vez."""
    return DEVICE_KEY_PREFIX + secrets.token_urlsafe(32)


def hash_device_key(key: str) -> str:
    """SHA-256 basta porque la llave tiene alta entropía (no es una contraseña)."""
    return hashlib.sha256(key.encode()).hexdigest()


class _RateLimiter:
    """Ventana deslizante en memoria por dispositivo. Para varias réplicas, mover a Redis."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiadas peticiones")
        hits.append(now)


rate_limiter = _RateLimiter()


async def current_device(
    session: Annotated[AsyncSession, Depends(get_session)],
    x_device_key: Annotated[str | None, Header()] = None,
) -> Device:
    if not x_device_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta X-Device-Key")
    device = await session.scalar(
        select(Device).where(Device.api_key_hash == hash_device_key(x_device_key), Device.revoked_at.is_(None))
    )
    if device is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "X-Device-Key inválida")

    rate_limiter.check(str(device.id), get_settings().rate_limit_per_minute)

    now = datetime.now(UTC)
    if device.last_seen_at is None or now - device.last_seen_at > _LAST_SEEN_THROTTLE:
        await session.execute(update(Device).where(Device.id == device.id).values(last_seen_at=now))
        await session.commit()
    return device


CurrentDevice = Annotated[Device, Depends(current_device)]
