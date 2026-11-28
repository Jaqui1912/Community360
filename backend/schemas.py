from datetime import datetime, timezone
import math
import unicodedata
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

try:
    from astrapy.data_types import DataAPITimestamp
except ImportError:  # pragma: no cover
    DataAPITimestamp = None


def normalizar_clave(texto: str) -> str:
    """Normaliza texto a minúsculas sin tildes ni espacios repetidos para homologar catálogos."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto.strip().lower())
        if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split())


def _mapa_catalogo(valores: list[str]) -> dict[str, str]:
    return {normalizar_clave(v): v for v in valores}


# Catálogos alineados con la Fase 1 y el ETL de la Fase 2
MAPA_TIPOS = _mapa_catalogo([
    "mensaje", "comentario", "reaccion", "respuesta_encuesta", "rsvp_evento",
])
MAPA_DISPOSITIVOS = _mapa_catalogo(["Android", "iOS", "Web", "Escritorio"])
MAPA_CANALES = _mapa_catalogo([
    "Discord", "Facebook", "Instagram", "Telegram", "TikTok", "Twitter/X",
])
MAPA_TEMAS = _mapa_catalogo([
    "arte_comisiones", "eventos_convenciones", "fursuits", "memes_humor",
    "musica", "reglas_moderacion", "seguridad_privacidad", "videojuegos",
])
MAPA_ETIQUETAS = _mapa_catalogo([
    "arte", "aviso", "evento", "humor", "juegos", "musica", "reglas",
])

CAMPOS_GEO_PROHIBIDOS = ("pais", "estado", "ciudad", "latitud", "longitud", "zona_horaria")


def a_datetime_utc(valor: Any) -> datetime:
    """Convierte DataAPITimestamp, datetime o cadena ISO-8601 a datetime UTC consciente."""
    if DataAPITimestamp is not None and isinstance(valor, DataAPITimestamp):
        return valor.to_datetime(tz=timezone.utc)
    if isinstance(valor, datetime):
        if valor.tzinfo is None:
            return valor.replace(tzinfo=timezone.utc)
        return valor.astimezone(timezone.utc)
    if isinstance(valor, str):
        texto = valor.strip()
        if texto.endswith(("Z", "z")):
            texto = texto[:-1] + "+00:00"
        dt = datetime.fromisoformat(texto)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    raise ValueError(f"Valor de fecha no soportado: {valor!r}")


def serializar_fecha(valor: Any) -> str | None:
    if valor is None:
        return None
    return a_datetime_utc(valor).strftime("%Y-%m-%d")


def serializar_timestamp(valor: Any) -> str | None:
    if valor is None:
        return None
    return a_datetime_utc(valor).strftime("%Y-%m-%dT%H:%M:%SZ")


def serializar_usuario(doc: dict[str, Any]) -> dict[str, Any]:
    """Convierte un documento de Astra DB a JSON limpio, reforzando la regla de privacidad."""
    salida = dict(doc)
    if "fecha_ingreso" in salida:
        salida["fecha_ingreso"] = serializar_fecha(salida["fecha_ingreso"])
    if "ultima_actividad" in salida:
        salida["ultima_actividad"] = serializar_fecha(salida["ultima_actividad"])
    # Defensa en profundidad: nunca exponer ubicación si no hay consentimiento explícito
    if salida.get("consentimiento_datos") != "si":
        salida.pop("ubicacion", None)
    return salida


def serializar_interaccion(doc: dict[str, Any]) -> dict[str, Any]:
    """Convierte un documento de interacción de Astra DB a JSON limpio para la API REST."""
    salida = dict(doc)
    if "timestamp" in salida:
        salida["timestamp"] = serializar_timestamp(salida["timestamp"])
    for campo_geo in CAMPOS_GEO_PROHIBIDOS:
        salida.pop(campo_geo, None)
    return salida


def serializar_bitacora(doc: dict[str, Any]) -> dict[str, Any]:
    salida = dict(doc)
    if "fecha_ejecucion" in salida:
        salida["fecha_ejecucion"] = serializar_timestamp(salida["fecha_ejecucion"])
    return salida


def _validar_etiquetas(valores: list[str] | None) -> list[str]:
    if not valores:
        return []
    limpias: list[str] = []
    vistas: set[str] = set()
    for tag in valores:
        if not isinstance(tag, str):
            raise ValueError("Cada etiqueta debe ser una cadena de texto.")
        clave = normalizar_clave(tag)
        if not clave:
            continue
        canonica = MAPA_ETIQUETAS.get(clave, clave)
        if canonica not in vistas:
            limpias.append(canonica)
            vistas.add(canonica)
    return limpias


class InteraccionCreate(BaseModel):
    """Esquema de entrada para POST /api/interacciones (rechaza campos extra o geográficos)."""

    model_config = ConfigDict(extra="forbid")

    id_interaccion: str | None = Field(default=None, min_length=2, max_length=40)
    id_usuario: str = Field(..., min_length=2, max_length=40)
    timestamp: datetime | None = None
    canal: str = Field(..., min_length=2, max_length=40)
    tipo: str = Field(..., min_length=2, max_length=30)
    texto: str | None = Field(default=None, max_length=2000)
    tema: str = Field(..., min_length=2, max_length=60)
    sentimiento: float = Field(..., ge=-1.0, le=1.0)
    idioma: str = Field(default="es", min_length=2, max_length=10)
    dispositivo: str = Field(..., min_length=2, max_length=30)
    reacciones_recibidas: int = Field(default=0, ge=0)
    etiquetas: list[str] = Field(default_factory=list)

    @field_validator("id_interaccion")
    @classmethod
    def validar_id_interaccion(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip().upper()
        if not limpio:
            raise ValueError("id_interaccion no puede estar vacío.")
        return limpio

    @field_validator("id_usuario")
    @classmethod
    def validar_id_usuario(cls, v: str) -> str:
        limpio = v.strip().upper()
        if not limpio:
            raise ValueError("id_usuario es obligatorio.")
        return limpio

    @field_validator("timestamp")
    @classmethod
    def validar_timestamp(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        return a_datetime_utc(v)

    @field_validator("tipo")
    @classmethod
    def validar_tipo(cls, v: str) -> str:
        clave = normalizar_clave(v)
        if clave not in MAPA_TIPOS:
            permitidos = ", ".join(sorted(MAPA_TIPOS.values()))
            raise ValueError(f"tipo inválido. Valores permitidos: {permitidos}")
        return MAPA_TIPOS[clave]

    @field_validator("dispositivo")
    @classmethod
    def validar_dispositivo(cls, v: str) -> str:
        clave = normalizar_clave(v)
        if clave not in MAPA_DISPOSITIVOS:
            permitidos = ", ".join(sorted(MAPA_DISPOSITIVOS.values()))
            raise ValueError(f"dispositivo inválido. Valores permitidos: {permitidos}")
        return MAPA_DISPOSITIVOS[clave]

    @field_validator("canal")
    @classmethod
    def validar_canal(cls, v: str) -> str:
        clave = normalizar_clave(v)
        if not clave:
            raise ValueError("canal no puede estar vacío.")
        return MAPA_CANALES.get(clave, " ".join(v.strip().split()))

    @field_validator("tema")
    @classmethod
    def validar_tema(cls, v: str) -> str:
        clave = normalizar_clave(v)
        if not clave:
            raise ValueError("tema no puede estar vacío.")
        return MAPA_TEMAS.get(clave, clave.replace(" ", "_"))

    @field_validator("idioma")
    @classmethod
    def validar_idioma(cls, v: str) -> str:
        limpio = v.strip().lower()
        if not limpio:
            raise ValueError("idioma no puede estar vacío.")
        return limpio

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        return limpio if limpio else None

    @field_validator("sentimiento")
    @classmethod
    def validar_sentimiento_finito(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError("sentimiento debe ser un número finito entre -1 y 1.")
        return round(float(v), 4)

    @field_validator("etiquetas")
    @classmethod
    def validar_lista_etiquetas(cls, v: list[str]) -> list[str]:
        return _validar_etiquetas(v)


class InteraccionUpdate(BaseModel):
    """Esquema para PUT/PATCH /api/interacciones/{id}.
    Campos inmutables/protegidos rechazados con 422 (extra='forbid'):
    _id, id_usuario, timestamp, usuario_registrado, longitud_texto y campos geográficos.
    """

    model_config = ConfigDict(extra="forbid")

    canal: str | None = Field(default=None, min_length=2, max_length=40)
    tipo: str | None = Field(default=None, min_length=2, max_length=30)
    texto: str | None = Field(default=None, max_length=2000)
    tema: str | None = Field(default=None, min_length=2, max_length=60)
    sentimiento: float | None = Field(default=None, ge=-1.0, le=1.0)
    idioma: str | None = Field(default=None, min_length=2, max_length=10)
    dispositivo: str | None = Field(default=None, min_length=2, max_length=30)
    reacciones_recibidas: int | None = Field(default=None, ge=0)
    etiquetas: list[str] | None = None

    @field_validator("tipo")
    @classmethod
    def validar_tipo(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clave = normalizar_clave(v)
        if clave not in MAPA_TIPOS:
            permitidos = ", ".join(sorted(MAPA_TIPOS.values()))
            raise ValueError(f"tipo inválido. Valores permitidos: {permitidos}")
        return MAPA_TIPOS[clave]

    @field_validator("dispositivo")
    @classmethod
    def validar_dispositivo(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clave = normalizar_clave(v)
        if clave not in MAPA_DISPOSITIVOS:
            permitidos = ", ".join(sorted(MAPA_DISPOSITIVOS.values()))
            raise ValueError(f"dispositivo inválido. Valores permitidos: {permitidos}")
        return MAPA_DISPOSITIVOS[clave]

    @field_validator("canal")
    @classmethod
    def validar_canal(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clave = normalizar_clave(v)
        if not clave:
            raise ValueError("canal no puede estar vacío.")
        return MAPA_CANALES.get(clave, " ".join(v.strip().split()))

    @field_validator("tema")
    @classmethod
    def validar_tema(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clave = normalizar_clave(v)
        if not clave:
            raise ValueError("tema no puede estar vacío.")
        return MAPA_TEMAS.get(clave, clave.replace(" ", "_"))

    @field_validator("idioma")
    @classmethod
    def validar_idioma(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip().lower()
        if not limpio:
            raise ValueError("idioma no puede estar vacío.")
        return limpio

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        return limpio if limpio else None

    @field_validator("sentimiento")
    @classmethod
    def validar_sentimiento_finito(cls, v: float | None) -> float | None:
        if v is None:
            return None
        if math.isnan(v) or math.isinf(v):
            raise ValueError("sentimiento debe ser un número finito entre -1 y 1.")
        return round(float(v), 4)

    @field_validator("etiquetas")
    @classmethod
    def validar_lista_etiquetas(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _validar_etiquetas(v)


def construir_documento_interaccion(
    datos: InteraccionCreate,
    doc_id: str,
    usuario_registrado: bool,
) -> dict[str, Any]:
    """Arma el documento final listo para guardar en la colección 'interacciones' de Astra DB."""
    ts = datos.timestamp or datetime.now(timezone.utc).replace(microsecond=0)
    longitud = len(datos.texto) if datos.texto else 0

    doc: dict[str, Any] = {
        "_id": doc_id,
        "id_usuario": datos.id_usuario,
        "usuario_registrado": usuario_registrado,
        "timestamp": ts,
        "canal": datos.canal,
        "tipo": datos.tipo,
        "tema": datos.tema,
        "sentimiento": datos.sentimiento,
        "idioma": datos.idioma,
        "dispositivo": datos.dispositivo,
        "longitud_texto": longitud,
        "reacciones_recibidas": datos.reacciones_recibidas,
    }
    if datos.texto:
        doc["texto"] = datos.texto
    if datos.etiquetas:
        doc["etiquetas"] = datos.etiquetas
    return doc
