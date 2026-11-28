from functools import lru_cache
from astrapy import DataAPIClient

from backend.config import (
    ASTRA_DB_API_ENDPOINT,
    ASTRA_DB_APPLICATION_TOKEN,
    validar_configuracion_astra,
)


@lru_cache(maxsize=1)
def obtener_db():
    validar_configuracion_astra()
    client = DataAPIClient(ASTRA_DB_APPLICATION_TOKEN)
    return client.get_database(ASTRA_DB_API_ENDPOINT)


def obtener_coleccion(nombre: str):
    return obtener_db().get_collection(nombre)


def contar_exacto(coleccion, filtro: dict | None = None) -> int:
    """Conteo exacto compatible con colecciones de más de 1,000 documentos en Astra DB."""
    return sum(1 for _ in coleccion.find(filtro or {}, projection={"_id": 1}))
