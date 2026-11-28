from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.analytics import (
    calcular_resumen_interacciones,
    calcular_resumen_usuarios,
    construir_mapa_usuarios,
)
from backend.auth import obtener_admin_actual
from backend.deps import (
    get_bitacora_collection,
    get_interacciones_collection,
    get_usuarios_collection,
)
from backend.schemas import (
    MAPA_CANALES,
    a_datetime_utc,
    normalizar_clave,
    serializar_bitacora,
    serializar_usuario,
)

router = APIRouter(
    prefix="/api",
    dependencies=[Depends(obtener_admin_actual)],
)


@router.get("/analitica/resumen", tags=["Analítica Histórica"])
def resumen_completo(
    col_usuarios=Depends(get_usuarios_collection),
    col_interacciones=Depends(get_interacciones_collection),
):
    """Devuelve el resumen consolidado de usuarios e interacciones para el dashboard."""
    docs_u = list(col_usuarios.find({}))
    docs_i = list(col_interacciones.find({}))
    return {
        "usuarios": calcular_resumen_usuarios(docs_u),
        "interacciones": calcular_resumen_interacciones(docs_i),
    }


@router.get("/analitica/usuarios", tags=["Analítica Histórica"])
def analitica_usuarios(col_usuarios=Depends(get_usuarios_collection)):
    """Indicadores históricos del padrón de miembros (retención, plataformas, intereses, privacidad)."""
    docs_u = list(col_usuarios.find({}))
    return calcular_resumen_usuarios(docs_u)


@router.get("/analitica/interacciones", tags=["Analítica Histórica"])
def analitica_interacciones(col_interacciones=Depends(get_interacciones_collection)):
    """Indicadores, sentimiento, distribuciones y mapas de calor de las interacciones."""
    docs_i = list(col_interacciones.find({}))
    return calcular_resumen_interacciones(docs_i)


@router.get("/analitica/mapa", tags=["Analítica Histórica"])
def mapa_usuarios(col_usuarios=Depends(get_usuarios_collection)):
    """Datos geográficos exclusivos de usuarios con consentimiento_datos = 'si'."""
    docs_u = list(col_usuarios.find({"consentimiento_datos": "si"}))
    total_sin_consentimiento = sum(
        1 for _ in col_usuarios.find({"consentimiento_datos": "no"}, projection={"_id": 1})
    )
    resultado = construir_mapa_usuarios(docs_u)
    resultado["excluidos_sin_consentimiento"] = total_sin_consentimiento
    return resultado


@router.get("/analitica/bitacora", tags=["Analítica Histórica"])
def historial_bitacora(col_bitacora=Depends(get_bitacora_collection)):
    """Historial de ejecuciones del ETL registradas en Astra DB."""
    docs = list(col_bitacora.find({}))
    docs.sort(
        key=lambda d: a_datetime_utc(d["fecha_ejecucion"]) if d.get("fecha_ejecucion") else a_datetime_utc("1970-01-01T00:00:00Z"),
        reverse=True,
    )
    return {
        "total": len(docs),
        "registros": [serializar_bitacora(d) for d in docs],
    }


@router.get("/usuarios", tags=["Usuarios"])
def listar_usuarios(
    estatus: str | None = Query(default=None, description="activo, en_riesgo o inactivo"),
    plataforma: str | None = Query(default=None, description="Plataforma principal"),
    interes: str | None = Query(default=None, description="Interés principal"),
    consentimiento: str | None = Query(default=None, description="si o no"),
    es_artista: bool | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    col_usuarios=Depends(get_usuarios_collection),
):
    """Lista usuarios del padrón con filtros y paginación, respetando la privacidad."""
    filtro: dict = {}
    if estatus:
        clave = normalizar_clave(estatus).replace(" ", "_")
        if clave not in {"activo", "en_riesgo", "inactivo"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="estatus inválido. Valores permitidos: activo, en_riesgo, inactivo.",
            )
        filtro["estatus"] = clave
    if plataforma:
        clave = normalizar_clave(plataforma)
        filtro["plataforma_principal"] = MAPA_CANALES.get(clave, plataforma.strip())
    if interes:
        filtro["interes_principal"] = interes.strip()
    if consentimiento:
        clave = normalizar_clave(consentimiento)
        if clave not in {"si", "no"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="consentimiento inválido. Usa 'si' o 'no'.",
            )
        filtro["consentimiento_datos"] = clave
    if es_artista is not None:
        filtro["es_artista"] = es_artista

    docs = list(col_usuarios.find(filtro))
    docs.sort(key=lambda d: d.get("_id", ""))
    total = len(docs)
    pagina = [serializar_usuario(d) for d in docs[offset : offset + limit]]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": pagina,
    }


@router.get("/usuarios/{id_usuario}", tags=["Usuarios"])
def obtener_usuario(
    id_usuario: str,
    col_usuarios=Depends(get_usuarios_collection),
):
    """Consulta un miembro específico por su _id (omitiendo ubicación si no hay consentimiento)."""
    doc_id = id_usuario.strip().upper()
    doc = col_usuarios.find_one({"_id": doc_id})
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Usuario '{doc_id}' no encontrado.",
        )
    return serializar_usuario(doc)
