from datetime import datetime, timezone
import re

from anyio import to_thread
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.audit_log import detectar_origen, registrar_log
from backend.auth import obtener_admin_actual
from backend.deps import get_interacciones_collection, get_usuarios_collection
from backend.schemas import (
    InteraccionCreate,
    InteraccionUpdate,
    MAPA_CANALES,
    MAPA_DISPOSITIVOS,
    MAPA_ETIQUETAS,
    MAPA_TEMAS,
    MAPA_TIPOS,
    a_datetime_utc,
    construir_documento_interaccion,
    normalizar_clave,
    serializar_interaccion,
)
from backend.ws import notificar_cambio_interacciones

router = APIRouter(
    prefix="/api/interacciones",
    tags=["Interacciones"],
    dependencies=[Depends(obtener_admin_actual)],
)


_PATRON_ID = re.compile(r"^I(\d+)$")


def _generar_siguiente_id(col_interacciones) -> str:
    """Genera el siguiente _id respetando el formato del dataset (I + 7 dígitos, ej. I0010001)."""
    max_num = 0
    for doc in col_interacciones.find({}, projection={"_id": 1}):
        m = _PATRON_ID.match(str(doc.get("_id", "")))
        if m:
            num = int(m.group(1))
            if num > max_num:
                max_num = num
    return f"I{max_num + 1:07d}"


def _parsear_fecha_query(valor: str, nombre: str, fin_del_dia: bool = False) -> datetime:
    texto = valor.strip()
    solo_fecha = len(texto) == 10 and "T" not in texto and " " not in texto
    try:
        dt = a_datetime_utc(texto)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Parámetro '{nombre}' con fecha inválida: '{valor}'. Usa ISO-8601 (ej. 2026-10-28 o 2026-10-28T00:00:00Z).",
        )
    if solo_fecha and fin_del_dia:
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt


@router.get("")
def listar_interacciones(
    canal: str | None = Query(default=None),
    tema: str | None = Query(default=None),
    tipo: str | None = Query(default=None),
    dispositivo: str | None = Query(default=None),
    etiqueta: str | None = Query(default=None),
    id_usuario: str | None = Query(default=None),
    busqueda: str | None = Query(default=None, description="Busca por _id de interacción (I...) o id_usuario (U...)"),
    usuario_registrado: bool | None = Query(default=None),
    desde: str | None = Query(default=None, description="Fecha/hora inicio ISO-8601 (UTC)"),
    hasta: str | None = Query(default=None, description="Fecha/hora fin ISO-8601 (UTC)"),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    col_interacciones=Depends(get_interacciones_collection),
):
    """Lista interacciones con filtros (incluyendo rangos de fecha sobre $date) y paginación."""
    filtro: dict = {}

    if canal:
        clave = normalizar_clave(canal)
        filtro["canal"] = MAPA_CANALES.get(clave, canal.strip())
    if tema:
        clave = normalizar_clave(tema)
        filtro["tema"] = MAPA_TEMAS.get(clave, clave.replace(" ", "_"))
    if tipo:
        clave = normalizar_clave(tipo)
        if clave not in MAPA_TIPOS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"tipo inválido: '{tipo}'.",
            )
        filtro["tipo"] = MAPA_TIPOS[clave]
    if dispositivo:
        clave = normalizar_clave(dispositivo)
        if clave not in MAPA_DISPOSITIVOS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"dispositivo inválido: '{dispositivo}'.",
            )
        filtro["dispositivo"] = MAPA_DISPOSITIVOS[clave]
    if etiqueta:
        clave = normalizar_clave(etiqueta)
        filtro["etiquetas"] = MAPA_ETIQUETAS.get(clave, clave)
    if id_usuario:
        filtro["id_usuario"] = id_usuario.strip().upper()
    if busqueda:
        termino = busqueda.strip().upper()
        if termino.startswith("I"):
            filtro["_id"] = termino
        else:
            filtro["id_usuario"] = termino
    if usuario_registrado is not None:
        filtro["usuario_registrado"] = usuario_registrado

    if desde or hasta:
        rango_ts: dict = {}
        dt_desde = _parsear_fecha_query(desde, "desde") if desde else None
        dt_hasta = _parsear_fecha_query(hasta, "hasta", fin_del_dia=True) if hasta else None
        if dt_desde and dt_hasta and dt_desde > dt_hasta:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El parámetro 'desde' no puede ser posterior a 'hasta'.",
            )
        if dt_desde:
            rango_ts["$gte"] = dt_desde
        if dt_hasta:
            rango_ts["$lte"] = dt_hasta
        filtro["timestamp"] = rango_ts

    docs = list(col_interacciones.find(filtro))
    docs.sort(
        key=lambda d: a_datetime_utc(d["timestamp"]) if d.get("timestamp") else a_datetime_utc("1970-01-01T00:00:00Z"),
        reverse=True,
    )
    total = len(docs)
    pagina = [serializar_interaccion(d) for d in docs[offset : offset + limit]]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": pagina,
    }


@router.get("/{id_interaccion}")
def obtener_interaccion(
    id_interaccion: str,
    col_interacciones=Depends(get_interacciones_collection),
):
    """Obtiene una interacción específica por su _id."""
    doc_id = id_interaccion.strip().upper()
    doc = col_interacciones.find_one({"_id": doc_id})
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interacción '{doc_id}' no encontrada.",
        )
    return serializar_interaccion(doc)


@router.post("", status_code=status.HTTP_201_CREATED)
async def crear_interaccion(
    datos: InteraccionCreate,
    request: Request,
    admin: dict = Depends(obtener_admin_actual),
    col_interacciones=Depends(get_interacciones_collection),
    col_usuarios=Depends(get_usuarios_collection),
):
    """Crea una interacción (desde Postman), persiste en Astra DB, registra log y notifica por WS."""
    if datos.id_interaccion:
        doc_id = datos.id_interaccion
        existe = await to_thread.run_sync(
            lambda: col_interacciones.find_one({"_id": doc_id}, projection={"_id": 1})
        )
        if existe:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ya existe una interacción con _id '{doc_id}'.",
            )
    else:
        doc_id = await to_thread.run_sync(lambda: _generar_siguiente_id(col_interacciones))

    usuario_registrado = bool(
        await to_thread.run_sync(
            lambda: col_usuarios.find_one({"_id": datos.id_usuario}, projection={"_id": 1})
        )
    )
    doc = construir_documento_interaccion(datos, doc_id, usuario_registrado)
    await to_thread.run_sync(lambda: col_interacciones.insert_one(doc))

    interaccion_json = serializar_interaccion(doc)
    log_entry = registrar_log(
        "INTERACCION_CREADA",
        f"ID {doc_id} · {interaccion_json['canal']} · tema {interaccion_json['tema']} · sentimiento {interaccion_json['sentimiento']}",
        nivel="INFO",
        actor=admin["sub"],
        origen=detectar_origen(request),
        metodo="POST",
        ruta="/api/interacciones",
        codigo_http=201,
    )
    await notificar_cambio_interacciones(
        "interaccion_creada",
        col_interacciones,
        interaccion=interaccion_json,
        log=log_entry,
    )

    return {
        "mensaje": "Interacción creada correctamente.",
        "interaccion": interaccion_json,
    }


async def _aplicar_actualizacion(
    id_interaccion: str,
    datos: InteraccionUpdate,
    request: Request,
    admin: dict,
    col_interacciones,
    metodo: str,
):
    doc_id = id_interaccion.strip().upper()
    cambios = datos.model_dump(exclude_unset=True)
    if not cambios:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes enviar al menos un campo válido para actualizar.",
        )

    actual = await to_thread.run_sync(lambda: col_interacciones.find_one({"_id": doc_id}))
    if not actual:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interacción '{doc_id}' no encontrada.",
        )

    actualizado = dict(actual)
    actualizado["_id"] = doc_id

    # Preservar timestamp original como datetime UTC nativo ($date)
    if "timestamp" in actualizado and actualizado["timestamp"] is not None:
        actualizado["timestamp"] = a_datetime_utc(actualizado["timestamp"])

    for campo, valor in cambios.items():
        if campo == "texto":
            if valor is None:
                actualizado.pop("texto", None)
                actualizado["longitud_texto"] = 0
            else:
                actualizado["texto"] = valor
                actualizado["longitud_texto"] = len(valor)
        elif campo == "etiquetas":
            if valor:
                actualizado["etiquetas"] = valor
            else:
                actualizado.pop("etiquetas", None)
        else:
            actualizado[campo] = valor

    await to_thread.run_sync(lambda: col_interacciones.replace_one({"_id": doc_id}, actualizado))

    interaccion_json = serializar_interaccion(actualizado)
    campos_mod = ", ".join(sorted(cambios.keys()))
    log_entry = registrar_log(
        "INTERACCION_ACTUALIZADA",
        f"ID {doc_id} · campos modificados: {campos_mod}",
        nivel="INFO",
        actor=admin["sub"],
        origen=detectar_origen(request),
        metodo=metodo,
        ruta=f"/api/interacciones/{doc_id}",
        codigo_http=200,
    )
    await notificar_cambio_interacciones(
        "interaccion_actualizada",
        col_interacciones,
        interaccion=interaccion_json,
        log=log_entry,
    )

    return {
        "mensaje": "Interacción actualizada correctamente.",
        "interaccion": interaccion_json,
    }


@router.put("/{id_interaccion}")
async def actualizar_interaccion_put(
    id_interaccion: str,
    datos: InteraccionUpdate,
    request: Request,
    admin: dict = Depends(obtener_admin_actual),
    col_interacciones=Depends(get_interacciones_collection),
):
    """Actualiza campos editables de una interacción existente (PUT) y notifica por WebSocket."""
    return await _aplicar_actualizacion(id_interaccion, datos, request, admin, col_interacciones, "PUT")


@router.patch("/{id_interaccion}")
async def actualizar_interaccion_patch(
    id_interaccion: str,
    datos: InteraccionUpdate,
    request: Request,
    admin: dict = Depends(obtener_admin_actual),
    col_interacciones=Depends(get_interacciones_collection),
):
    """Actualiza parcialmente una interacción existente (PATCH) y notifica por WebSocket."""
    return await _aplicar_actualizacion(id_interaccion, datos, request, admin, col_interacciones, "PATCH")


@router.delete("/{id_interaccion}")
async def eliminar_interaccion(
    id_interaccion: str,
    request: Request,
    admin: dict = Depends(obtener_admin_actual),
    col_interacciones=Depends(get_interacciones_collection),
):
    """Elimina una interacción existente (DELETE), registra log y notifica por WebSocket."""
    doc_id = id_interaccion.strip().upper()
    resultado = await to_thread.run_sync(lambda: col_interacciones.delete_one({"_id": doc_id}))
    if resultado.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interacción '{doc_id}' no encontrada.",
        )

    log_entry = registrar_log(
        "INTERACCION_ELIMINADA",
        f"ID {doc_id} eliminado de Astra DB",
        nivel="WARN",
        actor=admin["sub"],
        origen=detectar_origen(request),
        metodo="DELETE",
        ruta=f"/api/interacciones/{doc_id}",
        codigo_http=200,
    )
    await notificar_cambio_interacciones(
        "interaccion_eliminada",
        col_interacciones,
        id_interaccion=doc_id,
        log=log_entry,
    )

    return {
        "mensaje": "Interacción eliminada correctamente.",
        "id_interaccion": doc_id,
    }
