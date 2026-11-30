import uuid

import pytest
from httpx import AsyncClient

ROTATED_POSE = {
    "position": {"x": 0.1, "y": 0.0, "z": -0.2},
    "rotation": {"x": 0, "y": 0.7071068, "z": 0, "w": 0.7071068},
}


def new_object(**overrides):
    body = {"anchorUuid": str(uuid.uuid4()), "shape": "cube", "color": "blue"}
    body.update(overrides)
    return body


# ---------- Salud y autenticación ----------
async def test_health_is_public(anon_client: AsyncClient):
    res = await anon_client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


async def test_missing_key_returns_401(anon_client: AsyncClient):
    res = await anon_client.get("/v1/spaces")
    assert res.status_code == 401
    assert res.json() == {"statusCode": 401, "message": "Falta X-Device-Key"}


async def test_invalid_key_returns_401(anon_client: AsyncClient):
    res = await anon_client.get("/v1/spaces", headers={"X-Device-Key": "oqd_nope"})
    assert res.status_code == 401


# ---------- Espacios ----------
async def test_create_and_get_space(client: AsyncClient):
    res = await client.post("/v1/spaces", json={"name": "  Oficina  "})
    assert res.status_code == 201
    space = res.json()
    assert space["name"] == "Oficina"
    assert space["sharingGroupUuid"] is None
    assert (await client.get(f"/v1/spaces/{space['id']}")).json() == space
    assert [s["id"] for s in (await client.get("/v1/spaces")).json()] == [space["id"]]


async def test_space_validation_and_404(client: AsyncClient):
    assert (await client.post("/v1/spaces", json={"name": "   "})).status_code == 400
    assert (await client.get(f"/v1/spaces/{uuid.uuid4()}")).status_code == 404
    assert (await client.get("/v1/spaces/no-es-uuid")).status_code == 400


# ---------- Objetos: creación ----------
async def test_create_object_with_defaults(client: AsyncClient, space_id: str):
    body = new_object(color="pink", shape="pyramid")
    res = await client.post(f"/v1/spaces/{space_id}/objects", json=body)
    assert res.status_code == 201
    obj = res.json()
    assert obj["anchorUuid"] == body["anchorUuid"]
    assert obj["anchorStorage"] == "local"
    assert obj["scale"] == 0.2
    assert obj["localPose"] == {
        "position": {"x": 0, "y": 0, "z": 0},
        "rotation": {"x": 0, "y": 0, "z": 0, "w": 1},
    }
    assert obj["version"] == 1
    assert obj["deletedAt"] is None
    assert res.headers["etag"] == '"1"'


async def test_create_is_idempotent_by_anchor_uuid(client: AsyncClient, space_id: str):
    body = new_object()
    first = await client.post(f"/v1/spaces/{space_id}/objects", json=body)
    again = await client.post(f"/v1/spaces/{space_id}/objects", json=body)
    assert first.status_code == 201
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert len((await client.get(f"/v1/spaces/{space_id}/objects")).json()) == 1


async def test_same_anchor_in_other_space_conflicts(client: AsyncClient, space_id: str):
    other = (await client.post("/v1/spaces", json={"name": "Otro"})).json()["id"]
    body = new_object()
    await client.post(f"/v1/spaces/{space_id}/objects", json=body)
    res = await client.post(f"/v1/spaces/{other}/objects", json=body)
    assert res.status_code == 409


@pytest.mark.parametrize(
    "override",
    [
        {"shape": "star"},
        {"color": "red"},
        {"scale": 0.01},
        {"scale": 5},
        {"anchorUuid": "abc"},
        {"localPose": {"position": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 0}}},
        {"unknownField": 1},
    ],
)
async def test_create_validation(client: AsyncClient, space_id: str, override: dict):
    res = await client.post(f"/v1/spaces/{space_id}/objects", json=new_object(**override))
    assert res.status_code == 400
    assert res.json()["message"] == "Datos inválidos"
    assert isinstance(res.json()["details"], list)


async def test_create_in_missing_space_returns_404(client: AsyncClient):
    res = await client.post(f"/v1/spaces/{uuid.uuid4()}/objects", json=new_object())
    assert res.status_code == 404


async def test_quaternion_is_normalized(client: AsyncClient, space_id: str):
    pose = {"position": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1.05}}
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object(localPose=pose))).json()
    assert obj["localPose"]["rotation"]["w"] == pytest.approx(1.0)


# ---------- Objetos: actualización ----------
async def test_patch_with_if_match(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    res = await client.patch(
        f"/v1/objects/{obj['id']}",
        json={"color": "yellow", "localPose": ROTATED_POSE},
        headers={"If-Match": '"1"'},
    )
    assert res.status_code == 200, res.text
    updated = res.json()
    assert updated["color"] == "yellow"
    assert updated["shape"] == "cube"
    assert updated["version"] == 2
    assert updated["localPose"]["position"] == ROTATED_POSE["position"]
    assert res.headers["etag"] == '"2"'


async def test_patch_requires_if_match(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    res = await client.patch(f"/v1/objects/{obj['id']}", json={"color": "green"})
    assert res.status_code == 428


async def test_patch_stale_version_returns_412(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    url = f"/v1/objects/{obj['id']}"
    assert (await client.patch(url, json={"color": "green"}, headers={"If-Match": "1"})).status_code == 200
    stale = await client.patch(url, json={"color": "pink"}, headers={"If-Match": "1"})
    assert stale.status_code == 412
    assert (await client.get(url)).json()["color"] == "green"


async def test_patch_empty_or_null_body_is_rejected(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    url = f"/v1/objects/{obj['id']}"
    assert (await client.patch(url, json={}, headers={"If-Match": "1"})).status_code == 400
    assert (await client.patch(url, json={"color": None}, headers={"If-Match": "1"})).status_code == 400


async def test_patch_to_taken_anchor_conflicts(client: AsyncClient, space_id: str):
    a = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    b = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    res = await client.patch(f"/v1/objects/{b['id']}", json={"anchorUuid": a["anchorUuid"]}, headers={"If-Match": "1"})
    assert res.status_code == 409


async def test_move_far_replaces_anchor(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    new_anchor = str(uuid.uuid4())
    res = await client.patch(f"/v1/objects/{obj['id']}", json={"anchorUuid": new_anchor}, headers={"If-Match": "1"})
    assert res.json()["anchorUuid"] == new_anchor


# ---------- Objetos: borrado y sincronización ----------
async def test_delete_is_soft_and_idempotent(client: AsyncClient, space_id: str):
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    url = f"/v1/objects/{obj['id']}"
    assert (await client.delete(url)).status_code == 204
    assert (await client.delete(url)).status_code == 204
    assert (await client.get(url)).status_code == 404
    assert (await client.get(f"/v1/spaces/{space_id}/objects")).json() == []
    assert (await client.patch(url, json={"color": "pink"}, headers={"If-Match": "2"})).status_code == 404
    assert (await client.delete(f"/v1/objects/{uuid.uuid4()}")).status_code == 404


async def test_deleted_anchor_cannot_be_reused(client: AsyncClient, space_id: str):
    body = new_object()
    obj = (await client.post(f"/v1/spaces/{space_id}/objects", json=body)).json()
    await client.delete(f"/v1/objects/{obj['id']}")
    assert (await client.post(f"/v1/spaces/{space_id}/objects", json=body)).status_code == 409


async def test_incremental_sync_includes_deleted(client: AsyncClient, space_id: str):
    keep = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    gone = (await client.post(f"/v1/spaces/{space_id}/objects", json=new_object())).json()
    since = keep["createdAt"]
    await client.delete(f"/v1/objects/{gone['id']}")

    res = await client.get(f"/v1/spaces/{space_id}/objects", params={"updatedSince": since})
    by_id = {o["id"]: o for o in res.json()}
    assert by_id[gone["id"]]["deletedAt"] is not None
    assert keep["id"] in by_id

    assert (await client.get(f"/v1/spaces/{space_id}/objects", params={"updatedSince": "ayer"})).status_code == 400
