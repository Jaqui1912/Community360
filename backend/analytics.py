from collections import Counter, defaultdict
from typing import Any

from backend.schemas import (
    a_datetime_utc,
    serializar_interaccion,
)

DIAS_SEMANA = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def _porcentaje(parte: int, total: int) -> float:
    return round((parte / total) * 100.0, 2) if total > 0 else 0.0


def _promedio(suma: float, total: int, decimales: int = 4) -> float:
    return round(suma / total, decimales) if total > 0 else 0.0


def _conteo_ordenado(contador: Counter) -> list[dict[str, Any]]:
    return [{"categoria": k, "total": v} for k, v in contador.most_common()]


def calcular_resumen_usuarios(docs_u: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcula KPIs y distribuciones históricas del padrón de usuarios."""
    total = len(docs_u)
    estatus_c = Counter()
    plataforma_c = Counter()
    interes_c = Counter()
    edad_c = Counter()
    especie_c = Counter()

    artistas = 0
    con_consentimiento = 0
    sin_consentimiento = 0
    con_coordenadas = 0
    suma_sentimiento = 0.0
    totales_act = {
        "mensajes_30d": 0,
        "reacciones_30d": 0,
        "eventos_asistidos": 0,
        "comisiones_compradas": 0,
    }

    for u in docs_u:
        estatus_c[u.get("estatus", "desconocido")] += 1
        plataforma_c[u.get("plataforma_principal", "desconocido")] += 1
        interes_c[u.get("interes_principal", "desconocido")] += 1
        edad_c[u.get("rango_edad", "desconocido")] += 1
        especie_c[u.get("especie_fursona", "desconocido")] += 1

        if u.get("es_artista"):
            artistas += 1

        if u.get("consentimiento_datos") == "si":
            con_consentimiento += 1
            ubic = u.get("ubicacion") or {}
            if ubic.get("latitud") is not None and ubic.get("longitud") is not None:
                con_coordenadas += 1
        else:
            sin_consentimiento += 1

        suma_sentimiento += float(u.get("sentimiento_promedio", 0.0))
        for k in totales_act:
            totales_act[k] += int(u.get(k, 0))

    en_riesgo = estatus_c.get("en_riesgo", 0)
    activos = estatus_c.get("activo", 0)
    inactivos = estatus_c.get("inactivo", 0)

    return {
        "total_usuarios": total,
        "kpis": {
            "activos": activos,
            "en_riesgo": en_riesgo,
            "inactivos": inactivos,
            "tasa_actividad_pct": _porcentaje(activos, total),
            "tasa_riesgo_pct": _porcentaje(en_riesgo, total),
            "tasa_inactividad_pct": _porcentaje(inactivos, total),
            "artistas": artistas,
            "tasa_artistas_pct": _porcentaje(artistas, total),
            "sentimiento_promedio": _promedio(suma_sentimiento, total),
        },
        "privacidad": {
            "con_consentimiento": con_consentimiento,
            "sin_consentimiento": sin_consentimiento,
            "tasa_consentimiento_pct": _porcentaje(con_consentimiento, total),
            "con_coordenadas_mapa": con_coordenadas,
        },
        "totales_actividad": totales_act,
        "por_estatus": _conteo_ordenado(estatus_c),
        "por_plataforma": _conteo_ordenado(plataforma_c),
        "por_interes": _conteo_ordenado(interes_c),
        "por_rango_edad": _conteo_ordenado(edad_c),
        "por_especie": _conteo_ordenado(especie_c),
    }


def construir_mapa_usuarios(docs_u: list[dict[str, Any]]) -> dict[str, Any]:
    """Devuelve datos geográficos ÚNICAMENTE de usuarios con consentimiento_datos == 'si'."""
    por_pais = Counter()
    por_ciudad = Counter()
    puntos: list[dict[str, Any]] = []
    excluidos_privacidad = 0

    for u in docs_u:
        if u.get("consentimiento_datos") != "si":
            excluidos_privacidad += 1
            continue
        ubic = u.get("ubicacion")
        if not isinstance(ubic, dict):
            continue
        pais = ubic.get("pais")
        ciudad = ubic.get("ciudad")
        if pais:
            por_pais[pais] += 1
        if ciudad:
            etiqueta_ciudad = f"{ciudad}, {pais}" if pais else ciudad
            por_ciudad[etiqueta_ciudad] += 1
        if ubic.get("latitud") is not None and ubic.get("longitud") is not None:
            puntos.append({
                "id_usuario": u.get("_id"),
                "alias": u.get("alias"),
                "es_artista": bool(u.get("es_artista", False)),
                "eventos_asistidos": int(u.get("eventos_asistidos", 0)),
                "comisiones_compradas": int(u.get("comisiones_compradas", 0)),
                "pais": pais,
                "estado": ubic.get("estado"),
                "ciudad": ciudad,
                "latitud": ubic["latitud"],
                "longitud": ubic["longitud"],
            })

    return {
        "total_con_coordenadas": len(puntos),
        "excluidos_sin_consentimiento": excluidos_privacidad,
        "por_pais": _conteo_ordenado(por_pais),
        "por_ciudad_top10": _conteo_ordenado(por_ciudad)[:10],
        "puntos": puntos,
    }


def calcular_resumen_interacciones(docs_i: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcula KPIs dinámicos, distribuciones y mapas de calor para REST y WebSockets."""
    total = len(docs_i)
    canal_c = Counter()
    tema_c = Counter()
    tipo_c = Counter()
    dispositivo_c = Counter()
    etiqueta_c = Counter()

    registradas = 0
    huerfanas = 0
    suma_sentimiento = 0.0
    positivos = 0
    neutros = 0
    negativos = 0
    total_reacciones = 0

    sent_por_tema_suma: dict[str, float] = defaultdict(float)
    sent_por_tema_n: dict[str, int] = defaultdict(int)
    matriz_canal_tema: dict[str, Counter] = defaultdict(Counter)
    matriz_dia_hora = [[0 for _ in range(24)] for _ in range(7)]

    con_dt: list[tuple[Any, dict[str, Any]]] = []

    for it in docs_i:
        canal = it.get("canal", "desconocido")
        tema = it.get("tema", "desconocido")
        tipo = it.get("tipo", "desconocido")
        disp = it.get("dispositivo", "desconocido")

        canal_c[canal] += 1
        tema_c[tema] += 1
        tipo_c[tipo] += 1
        dispositivo_c[disp] += 1
        matriz_canal_tema[canal][tema] += 1

        if it.get("usuario_registrado"):
            registradas += 1
        else:
            huerfanas += 1

        sent = float(it.get("sentimiento", 0.0))
        suma_sentimiento += sent
        sent_por_tema_suma[tema] += sent
        sent_por_tema_n[tema] += 1
        if sent > 0.05:
            positivos += 1
        elif sent < -0.05:
            negativos += 1
        else:
            neutros += 1

        total_reacciones += int(it.get("reacciones_recibidas", 0))

        for tag in it.get("etiquetas") or []:
            etiqueta_c[tag] += 1

        ts_raw = it.get("timestamp")
        if ts_raw is not None:
            dt = a_datetime_utc(ts_raw)
            matriz_dia_hora[dt.weekday()][dt.hour] += 1
            con_dt.append((dt, it))

    # Ordenar recientes por timestamp descendente
    con_dt.sort(key=lambda par: par[0], reverse=True)
    ultimas = [serializar_interaccion(it) for _, it in con_dt[:10]]

    canales_ord = [c["categoria"] for c in _conteo_ordenado(canal_c)]
    temas_ord = [t["categoria"] for t in _conteo_ordenado(tema_c)]
    celdas_canal_tema = [
        [matriz_canal_tema[c].get(t, 0) for t in temas_ord]
        for c in canales_ord
    ]

    sentimiento_por_tema = [
        {
            "tema": t,
            "promedio": _promedio(sent_por_tema_suma[t], sent_por_tema_n[t]),
            "total": sent_por_tema_n[t],
        }
        for t in temas_ord
    ]

    return {
        "total_interacciones": total,
        "kpis": {
            "registradas": registradas,
            "huerfanas": huerfanas,
            "porcentaje_registradas": _porcentaje(registradas, total),
            "porcentaje_huerfanas": _porcentaje(huerfanas, total),
            "sentimiento_promedio": _promedio(suma_sentimiento, total),
            "reacciones_totales": total_reacciones,
            "reacciones_promedio": _promedio(total_reacciones, total, decimales=2),
        },
        "polaridad_sentimiento": [
            {"categoria": "Positivo (> 0.05)", "total": positivos},
            {"categoria": "Neutro (-0.05 a 0.05)", "total": neutros},
            {"categoria": "Negativo (< -0.05)", "total": negativos},
        ],
        "sentimiento_por_tema": sentimiento_por_tema,
        "por_canal": _conteo_ordenado(canal_c),
        "por_tema": _conteo_ordenado(tema_c),
        "por_tipo": _conteo_ordenado(tipo_c),
        "por_dispositivo": _conteo_ordenado(dispositivo_c),
        "por_etiqueta": _conteo_ordenado(etiqueta_c),
        "mapa_calor_canal_tema": {
            "canales": canales_ord,
            "temas": temas_ord,
            "valores": celdas_canal_tema,
        },
        "mapa_calor_dia_hora": {
            "dias": DIAS_SEMANA,
            "horas": [f"{h:02d}:00" for h in range(24)],
            "valores": matriz_dia_hora,
        },
        "ultimas_interacciones": ultimas,
    }
