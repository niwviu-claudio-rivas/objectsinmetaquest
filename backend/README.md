# Backend: Objects in Meta Quest

API REST (FastAPI + SQLAlchemy 2 async + Alembic + PostgreSQL) que registra los objetos
anclados con Spatial Anchors. El contrato de referencia está en
[`../docs/api/openapi.yaml`](../docs/api/openapi.yaml) y la arquitectura en
[`../docs/architecture.md`](../docs/architecture.md).

## Arranque rápido con Docker

```bash
cd backend
docker compose up --build -d
# Dar de alta un visor (la llave se muestra una sola vez):
docker compose exec api python -m scripts.create_device "Quest de pruebas"
curl http://localhost:8000/health
```

La documentación interactiva queda en http://localhost:8000/docs.

## Desarrollo local

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -e ".[dev]"
cp .env.example .env            # ajusta DATABASE_URL
alembic upgrade head
python -m scripts.create_device "Mi Quest"
uvicorn app.main:app --reload
```

## Pruebas

Las pruebas corren contra un PostgreSQL real. La base indicada en `TEST_DATABASE_URL` se
**borra y recrea** con las migraciones al inicio.

```bash
createdb quest_objects_test     # una sola vez
TEST_DATABASE_URL=postgresql+asyncpg://quest:quest@localhost:5432/quest_objects_test pytest
ruff check . && ruff format --check .
```

## Ejemplo de uso

```bash
KEY="oqd_..."   # la llave del visor
SPACE=$(curl -s -X POST localhost:8000/v1/spaces -H "X-Device-Key: $KEY" \
  -H "Content-Type: application/json" -d '{"name":"Sala"}' | jq -r .id)

curl -s -X POST localhost:8000/v1/spaces/$SPACE/objects -H "X-Device-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"anchorUuid":"6f1c2a3e-1d2b-4c5d-8e9f-0a1b2c3d4e5f","shape":"sphere","color":"green"}'
```

## Comportamiento clave

| Caso | Respuesta |
|------|-----------|
| `POST` repetido con el mismo `anchorUuid` en el mismo espacio | `200` con el objeto existente (idempotente) |
| `anchorUuid` ya usado en otro espacio o en un objeto borrado | `409` |
| `PATCH` sin `If-Match` | `428` |
| `PATCH` con versión vieja | `412` (recargar y reintentar) |
| `DELETE` repetido | `204` (soft delete idempotente) |
| `GET …/objects?updatedSince=` | Incluye objetos borrados, para sincronización incremental |
| Más de `RATE_LIMIT_PER_MINUTE` peticiones por visor | `429` |

El rate limit vive en memoria. Si el despliegue tiene varias réplicas, hay que moverlo a Redis.
