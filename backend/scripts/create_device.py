"""Da de alta un visor y muestra su llave una sola vez.

Uso:  python -m scripts.create_device "Quest de Claudio"
"""

import asyncio
import sys

from app.auth import generate_device_key, hash_device_key
from app.db import dispose_engine, get_sessionmaker
from app.models import Device


async def main(name: str) -> None:
    key = generate_device_key()
    async with get_sessionmaker()() as session:
        device = Device(name=name, api_key_hash=hash_device_key(key))
        session.add(device)
        await session.commit()
        print(f"Dispositivo: {device.id}  ({name})")
        print(f"X-Device-Key: {key}")
        print("Guarda la llave ahora: no se puede recuperar después.")
    await dispose_engine()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Uso: python -m scripts.create_device "<nombre del visor>"')
    asyncio.run(main(sys.argv[1]))
