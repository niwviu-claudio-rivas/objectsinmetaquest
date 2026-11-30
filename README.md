# Objects in Meta Quest

Aplicación de realidad mixta para Meta Quest 3 que permite colocar objetos virtuales
(figuras geométricas de color pastel) en el espacio físico, usando passthrough, y
volver a encontrarlos en el mismo lugar al abrir la aplicación.

La posición se persiste con **Spatial Anchors** de Meta y los metadatos del objeto
se almacenan en un backend propio.

## Estructura (prevista)

```
docs/        Arquitectura, decisiones y contrato de la API
backend/     API REST (FastAPI + PostgreSQL)
quest-app/   Proyecto Unity (Meta XR SDK)
```
