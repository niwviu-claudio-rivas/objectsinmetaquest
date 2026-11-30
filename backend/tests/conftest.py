"""Pruebas contra un PostgreSQL real.

Define TEST_DATABASE_URL (por defecto la base `quest_objects_test` local). La base se
recrea con las migraciones de Alembic al inicio de la sesión, lo que también prueba la
migración.
"""

import os

TEST_DB = os.environ.setdefault(
    "TEST_DATABASE_URL", "postgresql+asyncpg://quest:quest@localhost:5432/quest_objects_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "0")

import asyncio  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from alembic import command  # noqa: E402
from app.auth import generate_device_key, hash_device_key  # noqa: E402
from app.db import dispose_engine, get_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Device  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _alembic(cmd: str, revision: str) -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["database_url"] = TEST_DB
    getattr(command, cmd)(cfg, revision)


async def _reset_schema() -> None:
    engine = create_async_engine(TEST_DB)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
async def database():
    await _reset_schema()
    # alembic/env.py usa asyncio.run, así que se ejecuta fuera del loop actual.
    await asyncio.to_thread(_alembic, "upgrade", "head")
    yield
    await dispose_engine()


@pytest.fixture(autouse=True)
async def clean_tables(database):
    async with get_sessionmaker()() as session:
        await session.execute(text("TRUNCATE placed_objects, spaces, devices CASCADE"))
        await session.commit()


@pytest.fixture
async def device_key() -> str:
    key = generate_device_key()
    async with get_sessionmaker()() as session:
        session.add(Device(name="Quest de prueba", api_key_hash=hash_device_key(key)))
        await session.commit()
    return key


@pytest.fixture
async def client(device_key: str):
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test", headers={"X-Device-Key": device_key}) as c:
        yield c


@pytest.fixture
async def anon_client():
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c


@pytest.fixture
async def space_id(client: AsyncClient) -> str:
    res = await client.post("/v1/spaces", json={"name": "Sala"})
    assert res.status_code == 201
    return res.json()["id"]
