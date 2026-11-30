# Arquitectura: Objects in Meta Quest

> Paso 1 del plan. Este documento fija los componentes, el ciclo de vida de un objeto
> anclado, el modelo de datos y el contrato de la API. El contrato formal está en
> [`docs/api/openapi.yaml`](api/openapi.yaml).

## 1. Objetivo y alcance

El usuario, con un Meta Quest 3 en modo passthrough, coloca figuras geométricas de color
en su espacio físico. Al cerrar y volver a abrir la app, cada figura reaparece en el mismo
lugar físico.

**MVP (pasos 2 y 3)**
- Un visor por espacio.
- Figuras: `cube`, `sphere`, `cylinder` y `pyramid`.
- Colores pastel medios: `blue`, `green`, `yellow` y `pink`.
- Crear, listar, mover, recolorear y borrar objetos.

**Preparado, pero fuera del MVP (paso 4)**
- Varios visores que ven los mismos objetos (Shared Spatial Anchors por grupo).
- Multi-tenant (organizaciones y usuarios) en lugar de llaves por dispositivo.

### Supuestos (editables)
| # | Supuesto | Impacto si cambia |
|---|----------|-------------------|
| S1 | Uso en interiores, en espacios que el visor ya escaneó. | Para exteriores o espacios grandes habría que añadir marcadores (QR) o geoposicionamiento externo. |
| S2 | El MVP usa un visor por espacio. | Con varios visores, el paso 4 activa el modo `shared` (ver §5.4). |
| S3 | Hay conectividad a internet al colocar objetos. | Si no la hay, se encola localmente (outbox, §5.1). |
| S4 | Usamos Unity 6 LTS con Meta XR SDK v71 o superior. | Las APIs de anclas cambian entre versiones mayores del SDK. |

## 2. Decisión clave: Spatial Anchors y no GPS

El Quest 3 **no tiene GPS** y su sistema de coordenadas de mundo se reinicia en cada sesión.
Por eso, "guardar la ubicación" significa:

1. Crear un **Spatial Anchor** (`OVRSpatialAnchor`) donde el usuario suelta el objeto.
2. Persistirlo con el SDK de Meta. El SDK guarda la información espacial (mapa de
   características) en el dispositivo o, en modo compartido, en la nube de Meta.
3. Guardar en **nuestro backend** el UUID del ancla junto con los metadatos del objeto
   (forma, color, escala y offset relativo al ancla).

Al arrancar, la app pide al backend la lista de UUIDs, le pide al SDK que los relocalice
en el espacio físico y coloca cada objeto como hijo de su ancla.

> **Regla de oro:** el backend nunca guarda coordenadas de mundo como verdad. Solo guarda
> la pose **relativa al ancla**. La pose de mundo (`lastWorldPose`) se registra únicamente
> con fines de diagnóstico.

## 3. Componentes

```mermaid
flowchart LR
  subgraph Quest3["Meta Quest 3 (Unity)"]
    UI["Interacción<br/>(controles / manos)"]
    PM["PlacementManager"]
    AS["AnchorService<br/>(OVRSpatialAnchor)"]
    OS["ObjectSync<br/>(cliente REST + outbox)"]
    UI --> PM --> AS
    PM --> OS
  end
  AS <-->|"save / load / erase"| MetaStore[("Almacenamiento de anclas<br/>local o nube de Meta")]
  OS <-->|"HTTPS + X-Device-Key"| API["Backend API<br/>FastAPI (Python)"]
  API --> DB[("PostgreSQL")]
```

| Componente | Responsabilidad |
|------------|-----------------|
| **PlacementManager** (Unity) | Selección de forma y color, previsualización (ghost), confirmar colocación, mover y borrar. |
| **AnchorService** (Unity) | Envoltorio sobre `OVRSpatialAnchor`: crear, guardar, cargar por UUID, localizar, enlazar y borrar. Aísla la versión del SDK. |
| **ObjectSync** (Unity) | Cliente de la API. Mantiene un *outbox* persistente para operaciones pendientes y reintentos con backoff. |
| **Backend API** (FastAPI, Python 3.12) | Fuente de verdad de los objetos y sus metadatos. Valida con Pydantic v2, versiona y aplica *soft delete*. Persiste con SQLAlchemy 2 (async) y migra con Alembic. |
| **PostgreSQL** | Persistencia. |

## 4. Modelo de datos

```mermaid
erDiagram
  DEVICE ||--o{ PLACED_OBJECT : creates
  SPACE  ||--o{ PLACED_OBJECT : contains
  DEVICE {
    uuid id PK
    text name
    text api_key_hash
    timestamptz created_at
    timestamptz last_seen_at
  }
  SPACE {
    uuid id PK
    text name
    uuid sharing_group_uuid "nullable; para Shared Anchors"
    timestamptz created_at
  }
  PLACED_OBJECT {
    uuid id PK
    uuid space_id FK
    uuid anchor_uuid UK "UUID de OVRSpatialAnchor"
    text anchor_storage "local | shared"
    text shape "cube | sphere | cylinder | pyramid"
    text color "blue | green | yellow | pink"
    real scale
    jsonb local_pose "posición y rotación relativas al ancla"
    jsonb last_world_pose "solo diagnóstico"
    uuid created_by_device_id FK
    int version "concurrencia optimista"
    timestamptz created_at
    timestamptz updated_at
    timestamptz deleted_at "soft delete"
  }
```

### Catálogo de colores (pastel medio)
| Clave | Hex | Uso en Unity |
|-------|-----|--------------|
| `blue`   | `#9EC5E8` | `new Color32(158,197,232,255)` |
| `green`  | `#A8D8B9` | `new Color32(168,216,185,255)` |
| `yellow` | `#F6E3A1` | `new Color32(246,227,161,255)` |
| `pink`   | `#F4B6C8` | `new Color32(244,182,200,255)` |

El backend guarda la **clave** y no el hex, para poder ajustar la paleta sin migrar datos.

### Pose
```json
{
  "position": { "x": 0, "y": 0, "z": 0 },
  "rotation": { "x": 0, "y": 0, "z": 0, "w": 1 }
}
```
- Las unidades son metros y el sistema de coordenadas es el de Unity (Y arriba, mano izquierda).
- En el MVP el ancla se crea exactamente en la pose del objeto, así que `localPose` es la
  identidad. El campo existe para permitir **mover un objeto sin recrear su ancla**, siempre
  que la distancia sea pequeña (menos de 3 m, por precisión).

## 5. Flujos

### 5.1 Colocar un objeto
```mermaid
sequenceDiagram
  participant U as Usuario
  participant PM as PlacementManager
  participant AS as AnchorService
  participant OS as ObjectSync
  participant API as Backend
  U->>PM: Elige forma y color, apunta y confirma
  PM->>AS: CreateAnchor(pose)
  AS-->>PM: anchor (esperar a Created y Localized)
  PM->>AS: SaveAnchorAsync()
  alt guardado OK
    PM->>OS: CreateObject(anchorUuid, shape, color, localPose)
    OS->>API: POST /v1/spaces/{spaceId}/objects
    alt red OK
      API-->>OS: 201 PlacedObject
    else sin red
      OS->>OS: Encolar en outbox y reintentar con backoff
    end
  else falla el guardado
    PM->>AS: Destroy(anchor)
    PM-->>U: Aviso "No se pudo fijar, intenta de nuevo"
  end
```

**Orden de operaciones:** primero se persiste el ancla en el SDK y después se registra en el
backend. Así el backend nunca apunta a un ancla que nunca existió. El caso contrario (un ancla
guardada sin registro en el backend) lo resuelve el outbox.

### 5.2 Arranque y relocalización
1. `GET /v1/spaces/{spaceId}/objects` devuelve los objetos activos.
2. `OVRSpatialAnchor.LoadUnboundAnchorsAsync(uuids, results)` (o
   `LoadUnboundSharedAnchorsAsync(groupUuid, …)` en modo compartido).
3. Para cada `UnboundAnchor`: `LocalizeAsync()`, luego `BindTo(newAnchorComponent)` e
   instanciar la figura como hija aplicando `localPose`.
4. Los objetos que no se localizan en N segundos (por defecto 10) quedan en estado
   **`unresolved`** en la UI ("Busca alrededor"). Se reintenta mientras el usuario se mueve.
5. Si el SDK no devuelve el UUID (porque el ancla se borró en el dispositivo o el espacio se
   reescaneó), el objeto se marca como **huérfano** en la UI y el usuario decide entre
   re-colocarlo y borrarlo.

### 5.3 Mover, editar y borrar
- **Recolorear o cambiar forma:** `PATCH /v1/objects/{id}` con `If-Match: <version>`.
- **Mover poco (menos de 3 m):** se actualiza `localPose` con PATCH y el ancla no cambia.
- **Mover lejos:** se crea un ancla nueva, se guarda, se hace PATCH con el nuevo
  `anchorUuid` y `localPose` identidad, y se borra el ancla vieja (`EraseAnchorAsync`).
- **Borrar:** `DELETE /v1/objects/{id}` (soft delete) y luego `EraseAnchorAsync()`. Ambos
  pasos son idempotentes. Si el segundo falla, queda en el outbox.

### 5.4 Varios visores (paso 4)
- Cada `Space` tiene un `sharingGroupUuid`.
- El visor que crea el objeto, además de guardarlo, llama a
  `OVRSpatialAnchor.ShareAsync(anchors, groupUuid)` y registra `anchorStorage = "shared"`.
- Los demás visores cargan con `LoadUnboundSharedAnchorsAsync(groupUuid, …)`.
- Requisitos: que el usuario active *Enhanced Spatial Services* en el visor y que la app
  tenga la configuración de plataforma de Meta (App ID).

## 6. Seguridad
- **MVP:** cada visor tiene una llave (`X-Device-Key`) aleatoria de 256 bits. El backend
  guarda solo su hash SHA-256, que basta para llaves de alta entropía y permite buscarlas
  por hash. Las llaves se dan de alta con un script de administración y se muestran una
  sola vez.
- **Producto:** migrar a OAuth2/OIDC con organizaciones y roles. El contrato ya separa
  `Device` de la autoría, así que el cambio no rompe el modelo.
- Solo HTTPS. Hay rate limiting por llave y validación estricta de enums y rangos
  (`scale` entre 0.05 y 2.0 m).

## 7. Permisos y configuración en Unity
- Permisos de Android: `com.oculus.permission.USE_ANCHOR_API` y
  `com.oculus.permission.USE_SCENE` (para MR Utility Kit).
- `OVRManager`: Passthrough habilitado, *Anchor Support* habilitado y, en el paso 4,
  *Shared Spatial Anchor Support* habilitado.
- La cámara usa fondo transparente y una capa `OVRPassthroughLayer` en modo underlay.

## 8. Decisiones (resumen ADR)
| ID | Decisión | Alternativas descartadas | Razón |
|----|----------|--------------------------|-------|
| ADR-1 | Unity 6 LTS con Meta XR SDK | Unreal, WebXR | Es el soporte más maduro de anclas, passthrough y MRUK, con muchos ejemplos oficiales. |
| ADR-2 | Spatial Anchors con UUID en el backend | GPS, coordenadas de mundo | El Quest no tiene GPS y el origen de mundo cambia en cada sesión. |
| ADR-3 | FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL | NestJS, Firebase, Supabase | Es el stack preferido del equipo. Es una base de producto propia y portable, con tipado (Pydantic) y OpenAPI nativo. Además encaja con la línea de IA del equipo, que ya trabaja en Python. |
| ADR-4 | El backend guarda metadatos y no la geometría del espacio | Exportar mapas espaciales | Meta no expone el mapa. El ancla es la abstracción soportada. |
| ADR-5 | Soft delete y versión optimista | Borrado físico | Permite auditar y sincronizar entre visores. |

## 9. Riesgos
| Riesgo | Mitigación |
|--------|-----------|
| El ancla no relocaliza (por cambios de iluminación o mobiliario). | Estados `unresolved` y huérfano en la UI y re-colocación guiada. |
| El usuario borra el espacio o resetea el visor. | Las anclas locales se pierden, pero el backend conserva los metadatos para re-colocar. El modo shared mitiga el problema. |
| Hay cambios de API entre versiones del Meta XR SDK. | `AnchorService` aísla el SDK y se fija la versión en `Packages/manifest.json`. |
| Hay deriva en objetos lejanos al ancla. | Un ancla por objeto y movimientos de más de 3 m crean un ancla nueva. |

## 10. Siguiente paso
Paso 2: implementar el backend según [`openapi.yaml`](api/openapi.yaml) en `backend/` con FastAPI,
migraciones de Alembic, docker-compose y pruebas con pytest.
