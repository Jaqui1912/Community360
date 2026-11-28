import argparse
import json
import logging
import math
import os
import sys
import unicodedata
from datetime import datetime, timezone

import pandas as pd
from dotenv import load_dotenv

# Variables de entorno (.env): el token y el endpoint nunca van en el código
load_dotenv()
ASTRA_ENDPOINT = os.getenv("ASTRA_DB_API_ENDPOINT")
ASTRA_TOKEN = os.getenv("ASTRA_DB_APPLICATION_TOKEN")

# Rutas por defecto (alineadas a la estructura del proyecto)
RAW_USERS = "data/raw/comunidad_virtual_usuarios.csv"
RAW_INTER = "data/raw/comunidad_virtual_1000_interacciones.csv"
RAW_INTER_ALT = "data/raw/comunidad_virtual_interacciones_1000.csv"
CLEAN_DIR = "data/clean"
QUARANTINE_DIR = "data/quarantine"
LOGS_DIR = "logs"
ARCHIVO_RECHAZADOS = "registros_rechazados.csv"
ARCHIVO_HUERFANAS = "interacciones_huerfanas_auditoria.csv"
ARCHIVO_LOG = "etl_community360.log"

# Columnas requeridas en cada CSV
COLUMNAS_U = [
    "id_usuario", "alias", "fecha_ingreso", "pais", "estado", "ciudad",
    "latitud", "longitud", "zona_horaria", "rango_edad", "especie_fursona",
    "interes_principal", "plataforma_principal", "es_artista", "mensajes_30d",
    "reacciones_30d", "eventos_asistidos", "comisiones_compradas",
    "sentimiento_promedio", "ultima_actividad", "estatus", "consentimiento_datos",
]
COLUMNAS_I = [
    "id_interaccion", "id_usuario", "timestamp", "canal", "tipo", "texto", "tema",
    "sentimiento", "idioma", "pais", "estado", "ciudad", "dispositivo",
    "longitud_texto", "reacciones_recibidas", "etiquetas",
]

# Campos obligatorios (según diccionario de datos de la Fase 1)
OBLIGATORIOS_U = [
    "id_usuario", "alias", "fecha_ingreso", "rango_edad", "especie_fursona",
    "interes_principal", "plataforma_principal", "es_artista", "mensajes_30d",
    "reacciones_30d", "eventos_asistidos", "comisiones_compradas",
    "sentimiento_promedio", "ultima_actividad", "estatus", "consentimiento_datos",
]
OBLIGATORIOS_I = [
    "id_interaccion", "id_usuario", "timestamp", "canal", "tipo", "tema",
    "sentimiento", "idioma", "dispositivo", "longitud_texto", "reacciones_recibidas",
]

# Campos geográficos
GEO_U = ["pais", "estado", "ciudad", "zona_horaria", "latitud", "longitud"]
GEO_I = ["pais", "estado", "ciudad"]

# Tokens que representan valores nulos/vacíos al normalizar CSVs
TOKENS_NULOS = {"", "null", "none", "na", "n/a", "nan", "nil", "n/d"}

# Formatos de fecha aceptados para columnas Date (sin hora)
FORMATOS_FECHA = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d")


def normalizar_clave(texto):
    """Minúsculas, sin espacios extremos ni tildes, para comparar catálogos."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto.strip().lower())
        if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split())


def construir_mapa_catalogo(valores):
    return {normalizar_clave(v): v for v in valores}


# Catálogos cerrados (se homologan mayúsculas/tildes y se rechaza lo inválido)
MAPA_ESTATUS = {
    "activo": "activo",
    "en_riesgo": "en_riesgo",
    "en riesgo": "en_riesgo",
    "inactivo": "inactivo",
}
MAPA_CONSENTIMIENTO = {"si": "si", "no": "no"}
MAPA_BOOLEANO = {"1": True, "0": False, "true": True, "false": False}
MAPA_TIPOS = construir_mapa_catalogo([
    "mensaje", "comentario", "reaccion", "respuesta_encuesta", "rsvp_evento",
])
MAPA_DISPOSITIVOS = construir_mapa_catalogo(["Android", "iOS", "Web", "Escritorio"])

# Catálogos observados (se homologan a su forma canónica; valores nuevos se preservan limpios)
MAPA_PLATAFORMAS = construir_mapa_catalogo([
    "Discord", "Facebook", "Instagram", "Telegram", "TikTok", "Twitter/X",
])
MAPA_ESPECIES = construir_mapa_catalogo([
    "Ave", "Conejo", "Coyote", "Dragón", "Gato", "Husky",
    "Híbrido/Otro", "Lobo", "Perro", "Reptil", "Tigre", "Zorro",
])
MAPA_INTERESES = construir_mapa_catalogo([
    "Arte digital", "Arte tradicional", "Convenciones", "Cosplay", "Cómics",
    "Escritura/Historias", "Fursuit", "Música", "Streaming/Contenido", "Videojuegos",
])
MAPA_RANGOS_EDAD = construir_mapa_catalogo(["18-24", "25-31", "32-38", "39+"])
MAPA_TEMAS = construir_mapa_catalogo([
    "arte_comisiones", "eventos_convenciones", "fursuits", "memes_humor",
    "musica", "reglas_moderacion", "seguridad_privacidad", "videojuegos",
])
MAPA_ETIQUETAS = construir_mapa_catalogo([
    "arte", "aviso", "evento", "humor", "juegos", "musica", "reglas",
])


# Configuración de logging (consola + archivo en logs/)
def configurar_logger(logs_dir):
    os.makedirs(logs_dir, exist_ok=True)
    ruta_log = os.path.join(logs_dir, ARCHIVO_LOG)

    logger = logging.getLogger("community360_etl")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    fmt_archivo = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fmt_consola = logging.Formatter("%(message)s")

    fh = logging.FileHandler(ruta_log, encoding="utf-8")
    fh.setFormatter(fmt_archivo)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt_consola)

    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


# Funciones de apoyo
def resolver_ruta_interacciones(ruta):
    if os.path.exists(ruta):
        return ruta
    if ruta == RAW_INTER and os.path.exists(RAW_INTER_ALT):
        return RAW_INTER_ALT
    return ruta


def leer_csv(ruta, columnas):
    # dtype=str y keep_default_na=False: pandas no infiere tipos ni nulos por su cuenta.
    # encoding="utf-8-sig" tolera CSVs exportados con BOM desde Excel.
    if not os.path.exists(ruta):
        sys.exit(f"No se encontró el archivo: {ruta}")
    df = pd.read_csv(ruta, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    faltan = [c for c in columnas if c not in df.columns]
    if faltan:
        sys.exit(f"Al archivo {ruta} le faltan las columnas: {faltan}")
    return df


def normalizar_serie_nulos(serie):
    limpia = serie.str.strip()
    es_nulo = limpia.str.lower().isin(TOKENS_NULOS)
    return limpia.mask(es_nulo, pd.NA)


def preparar(df):
    """Recorta espacios y convierte vacíos y tokens nulos literales en pd.NA."""
    return df.apply(normalizar_serie_nulos)


def vacios_por_columna(df_prep):
    conteo = df_prep.isna().sum()
    return {c: int(n) for c, n in conteo.items() if n > 0}


def rechazo(archivo, id_registro, motivo):
    return {"archivo": archivo, "id_registro": id_registro, "motivo": motivo}


def separar_duplicados_pk(df, clave, archivo):
    """Elimina duplicados por llave primaria (insensible a mayúsculas, ignorando vacíos)."""
    valor = df[clave].str.strip().str.lower()
    es_valido = ~valor.isin(TOKENS_NULOS)
    repetido = valor.duplicated(keep="first") & es_valido
    rechazadas = [
        rechazo(archivo, r[clave].strip().upper(), f"{clave} duplicado")
        for _, r in df[repetido].iterrows()
    ]
    return df[~repetido].copy(), rechazadas


def homologar_cerrado(valor, mapa, nombre):
    clave = normalizar_clave(valor)
    if clave not in mapa:
        raise ValueError(f"{nombre} fuera de catálogo: '{valor}'")
    return mapa[clave]


def homologar_abierto(valor, mapa, por_defecto_minuscula=False):
    clave = normalizar_clave(valor)
    if clave in mapa:
        return mapa[clave]
    limpio = " ".join(valor.strip().split())
    return limpio.lower() if por_defecto_minuscula else limpio


def a_fecha_utc(valor):
    """Convierte dd/mm/aaaa (o ISO aaaa-mm-dd) a datetime UTC 00:00:00 (nativo Astra DB)."""
    for fmt in FORMATOS_FECHA:
        try:
            dt = datetime.strptime(valor, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"fecha inválida: '{valor}'")


def a_timestamp_utc(valor):
    """Convierte ISO 8601 con hora a datetime UTC nativo para Astra DB."""
    if "T" not in valor and "t" not in valor and " " not in valor:
        raise ValueError(f"timestamp sin componente de hora: '{valor}'")
    texto = valor[:-1] + "+00:00" if valor.endswith(("Z", "z")) else valor
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"fecha-hora inválida: '{valor}'")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def entero(valor, nombre, minimo=0):
    try:
        n = int(valor)
    except ValueError:
        raise ValueError(f"{nombre} no es un entero: '{valor}'")
    if n < minimo:
        raise ValueError(f"{nombre} negativo")
    return n


def decimal(valor, nombre, minimo, maximo):
    try:
        x = float(valor)
    except ValueError:
        raise ValueError(f"{nombre} no es un número: '{valor}'")
    if math.isnan(x) or math.isinf(x) or not (minimo <= x <= maximo):
        raise ValueError(f"{nombre} fuera de rango")
    return x


def serializar_doc_para_json(doc, campos_fecha=(), campos_datetime=()):
    """Convierte datetimes UTC nativos a ISO-8601 limpio para los archivos JSON locales."""
    copia = dict(doc)
    for campo in campos_fecha:
        if isinstance(copia.get(campo), datetime):
            copia[campo] = copia[campo].strftime("%Y-%m-%d")
    for campo in campos_datetime:
        if isinstance(copia.get(campo), datetime):
            copia[campo] = copia[campo].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return copia


# Auditoría de calidad (antes y después)
def auditoria_previa(df_u_raw, df_i_raw):
    df_u = preparar(df_u_raw)
    df_i = preparar(df_i_raw)

    ids_u = df_u["id_usuario"].dropna().str.upper()
    aliases_u = df_u["alias"].dropna().str.lower()
    consentimiento = df_u["consentimiento_datos"].dropna().map(normalizar_clave)

    ids_i = df_i["id_interaccion"].dropna().str.upper()
    ids_u_en_i = df_i["id_usuario"].dropna().str.upper()
    ids_padron = set(ids_u)

    # Detectar inconsistencias de longitud_texto antes de limpiar
    long_inconsistentes = 0
    for _, r in df_i.iterrows():
        if pd.notna(r["longitud_texto"]):
            try:
                esperada = len(r["texto"]) if pd.notna(r["texto"]) else 0
                if int(r["longitud_texto"]) != esperada:
                    long_inconsistentes += 1
            except ValueError:
                pass

    return {
        "usuarios": {
            "registros": len(df_u_raw),
            "id_duplicados": int(ids_u.duplicated().sum()),
            "alias_duplicados": int(aliases_u.duplicated().sum()),
            "sin_consentimiento": int((consentimiento == "no").sum()),
            "vacios_por_columna": vacios_por_columna(df_u),
        },
        "interacciones": {
            "registros": len(df_i_raw),
            "id_duplicados": int(ids_i.duplicated().sum()),
            "huerfanas": int((~ids_u_en_i.isin(ids_padron)).sum()),
            "longitud_texto_inconsistente": long_inconsistentes,
            "vacios_por_columna": vacios_por_columna(df_i),
        },
    }


def auditoria_posterior(docs_u, docs_i, detalle_u, detalle_i):
    return {
        "usuarios_aceptados": len(docs_u),
        "usuarios_sin_consentimiento": sum(d["consentimiento_datos"] == "no" for d in docs_u),
        # Estas dos cifras deben ser 0: son la prueba de privacidad
        "usuarios_sin_consentimiento_con_ubicacion": sum(
            d["consentimiento_datos"] == "no" and "ubicacion" in d for d in docs_u
        ),
        "usuarios_transformaciones": detalle_u,
        "interacciones_aceptadas": len(docs_i),
        "interacciones_con_pais_estado_ciudad": sum(
            any(k in d for k in GEO_I) for d in docs_i
        ),
        "interacciones_usuario_registrado": sum(d["usuario_registrado"] for d in docs_i),
        "interacciones_sin_usuario": sum(not d["usuario_registrado"] for d in docs_i),
        "interacciones_transformaciones": detalle_i,
    }


# Limpieza de usuarios
def limpiar_usuarios(df_raw, archivo, marca, ahora, ruta_rechazados):
    recibidos = len(df_raw)

    # 1. Duplicados por llave primaria (id_usuario)
    df, rechazados = separar_duplicados_pk(df_raw, "id_usuario", archivo)

    # 2. Normalización de vacíos y nulos
    df = preparar(df)

    docs = []
    aliases_aceptados = set()
    ubicacion_eliminada = 0
    transformados = 0
    detalle = {
        "fechas_convertidas": 0,
        "booleanos_convertidos": 0,
        "categorias_homologadas": 0,
        "ubicacion_eliminada_sin_consentimiento": 0,
        "coordenadas_incompletas_omitidas": 0,
    }

    for _, row in df.iterrows():
        id_u = row["id_usuario"].upper() if pd.notna(row["id_usuario"]) else "(sin id)"
        try:
            # 4. Validación estricta de obligatorios
            faltantes = [c for c in OBLIGATORIOS_U if pd.isna(row[c])]
            if faltantes:
                raise ValueError(f"Campos obligatorios vacíos: {faltantes}")

            # 1b. Duplicados por alias validados contra registros válidos aceptados
            alias_norm = row["alias"].lower()
            if alias_norm in aliases_aceptados:
                raise ValueError("alias duplicado")

            # 3. Estandarización de fechas (a datetime UTC nativo) y categorías
            fecha_ingreso = a_fecha_utc(row["fecha_ingreso"])
            ultima_actividad = a_fecha_utc(row["ultima_actividad"])
            if ultima_actividad < fecha_ingreso:
                raise ValueError("ultima_actividad anterior a fecha_ingreso")

            consentimiento = homologar_cerrado(
                row["consentimiento_datos"], MAPA_CONSENTIMIENTO, "consentimiento_datos"
            )
            estatus = homologar_cerrado(row["estatus"], MAPA_ESTATUS, "estatus")
            es_artista = homologar_cerrado(row["es_artista"], MAPA_BOOLEANO, "es_artista")

            rango_edad = homologar_abierto(row["rango_edad"], MAPA_RANGOS_EDAD)
            especie = homologar_abierto(row["especie_fursona"], MAPA_ESPECIES)
            interes = homologar_abierto(row["interes_principal"], MAPA_INTERESES)
            plataforma = homologar_abierto(row["plataforma_principal"], MAPA_PLATAFORMAS)

            mensajes = entero(row["mensajes_30d"], "mensajes_30d")
            reacciones = entero(row["reacciones_30d"], "reacciones_30d")
            eventos = entero(row["eventos_asistidos"], "eventos_asistidos")
            comisiones = entero(row["comisiones_compradas"], "comisiones_compradas")
            sentimiento = decimal(row["sentimiento_promedio"], "sentimiento_promedio", -1.0, 1.0)

            # 6. Privacidad: SOLO se validan y conservan coordenadas cuando consentimiento == "si"
            ubicacion = None
            coordenada_incompleta = False
            if consentimiento == "si":
                ubicacion = {
                    k: row[k]
                    for k in ("pais", "estado", "ciudad", "zona_horaria")
                    if pd.notna(row[k])
                }
                tiene_lat = pd.notna(row["latitud"])
                tiene_lon = pd.notna(row["longitud"])
                if tiene_lat and tiene_lon:
                    ubicacion["latitud"] = decimal(row["latitud"], "latitud", -90.0, 90.0)
                    ubicacion["longitud"] = decimal(row["longitud"], "longitud", -180.0, 180.0)
                elif tiene_lat or tiene_lon:
                    # Validar el dato presente pero no almacenar media coordenada en el mapa
                    if tiene_lat:
                        decimal(row["latitud"], "latitud", -90.0, 90.0)
                    if tiene_lon:
                        decimal(row["longitud"], "longitud", -180.0, 180.0)
                    coordenada_incompleta = True
        except Exception as e:
            rechazados.append(rechazo(archivo, id_u, str(e)))
            continue

        aliases_aceptados.add(alias_norm)

        # Registro de transformaciones aplicadas al documento aceptado
        hubo_cambio = False
        if row["fecha_ingreso"] != fecha_ingreso.strftime("%Y-%m-%d") or (
            row["ultima_actividad"] != ultima_actividad.strftime("%Y-%m-%d")
        ):
            detalle["fechas_convertidas"] += 1
            hubo_cambio = True
        detalle["booleanos_convertidos"] += 1
        hubo_cambio = True

        if (
            row["estatus"] != estatus
            or row["consentimiento_datos"] != consentimiento
            or row["rango_edad"] != rango_edad
            or row["especie_fursona"] != especie
            or row["interes_principal"] != interes
            or row["plataforma_principal"] != plataforma
            or row["id_usuario"] != id_u
        ):
            detalle["categorias_homologadas"] += 1
            hubo_cambio = True

        doc = {
            "_id": id_u,
            "alias": row["alias"],
            "fecha_ingreso": fecha_ingreso,
            "rango_edad": rango_edad,
            "especie_fursona": especie,
            "interes_principal": interes,
            "plataforma_principal": plataforma,
            "es_artista": es_artista,
            "mensajes_30d": mensajes,
            "reacciones_30d": reacciones,
            "eventos_asistidos": eventos,
            "comisiones_compradas": comisiones,
            "sentimiento_promedio": sentimiento,
            "ultima_actividad": ultima_actividad,
            "estatus": estatus,
            "consentimiento_datos": consentimiento,
        }

        if consentimiento == "si":
            if ubicacion:
                doc["ubicacion"] = ubicacion
            if coordenada_incompleta:
                detalle["coordenadas_incompletas_omitidas"] += 1
                hubo_cambio = True
        elif any(pd.notna(row[c]) for c in GEO_U):
            ubicacion_eliminada += 1
            detalle["ubicacion_eliminada_sin_consentimiento"] += 1
            hubo_cambio = True

        if hubo_cambio:
            transformados += 1

        docs.append(doc)

    bitacora = {
        "_id": f"etl_{marca}_usuarios",
        "fecha_ejecucion": ahora,
        "archivo_origen": archivo,
        "recibidos": recibidos,
        "aceptados": len(docs),
        "transformados": transformados,
        "rechazados": len(rechazados),
        "archivo_rechazados": ruta_rechazados,
        "ubicacion_eliminada": ubicacion_eliminada,
    }
    return docs, rechazados, bitacora, detalle


# Limpieza de interacciones
def limpiar_interacciones(
    df_raw, archivo, marca, ahora, ids_padron, ids_aceptados, ruta_rechazados
):
    recibidos = len(df_raw)

    # 1. Duplicados por llave primaria (id_interaccion)
    df, rechazados = separar_duplicados_pk(df_raw, "id_interaccion", archivo)

    # 2. Normalización de vacíos y nulos
    df = preparar(df)

    docs = []
    huerfanas = []
    transformados = 0
    ubicacion_eliminada = 0
    detalle = {
        "longitud_texto_corregida": 0,
        "ubicacion_eliminada": 0,
        "etiquetas_separadas": 0,
        "etiquetas_duplicadas_internas_eliminadas": 0,
        "categorias_homologadas": 0,
    }

    for _, row in df.iterrows():
        id_i = row["id_interaccion"].upper() if pd.notna(row["id_interaccion"]) else "(sin id)"
        try:
            # 4. Validación estricta de obligatorios, tipos y rangos
            faltantes = [c for c in OBLIGATORIOS_I if pd.isna(row[c])]
            if faltantes:
                raise ValueError(f"Campos obligatorios vacíos: {faltantes}")

            # 3. Estandarización de timestamp (datetime UTC nativo) y categorías
            timestamp = a_timestamp_utc(row["timestamp"])
            tipo = homologar_cerrado(row["tipo"], MAPA_TIPOS, "tipo")
            dispositivo = homologar_cerrado(row["dispositivo"], MAPA_DISPOSITIVOS, "dispositivo")
            canal = homologar_abierto(row["canal"], MAPA_PLATAFORMAS)
            tema = homologar_abierto(row["tema"], MAPA_TEMAS, por_defecto_minuscula=True)
            idioma = row["idioma"].lower()

            sentimiento = decimal(row["sentimiento"], "sentimiento", -1.0, 1.0)
            longitud = entero(row["longitud_texto"], "longitud_texto")
            reacciones = entero(row["reacciones_recibidas"], "reacciones_recibidas")
        except Exception as e:
            rechazados.append(rechazo(archivo, id_i, str(e)))
            continue

        hubo_cambio = False
        id_usr = row["id_usuario"].upper()

        if (
            row["id_interaccion"] != id_i
            or row["id_usuario"] != id_usr
            or row["tipo"] != tipo
            or row["dispositivo"] != dispositivo
            or row["canal"] != canal
            or row["tema"] != tema
            or row["idioma"] != idioma
        ):
            detalle["categorias_homologadas"] += 1
            hubo_cambio = True

        # Coherencia: longitud_texto debe reflejar la longitud real del texto
        esperada = len(row["texto"]) if pd.notna(row["texto"]) else 0
        if longitud != esperada:
            longitud = esperada
            detalle["longitud_texto_corregida"] += 1
            hubo_cambio = True

        # 5. Referencia blanda contra el padrón (Fase 1): se marcan y se documentan en cuarentena
        registrado = id_usr in ids_aceptados
        if not registrado:
            huerfanas.append({
                "id_interaccion": id_i,
                "id_usuario": id_usr,
                "motivo": (
                    "usuario del padrón rechazado en la limpieza"
                    if id_usr in ids_padron
                    else "usuario no existe en el padrón"
                ),
            })

        # 6. Privacidad: interacciones no conservan país, estado ni ciudad
        if any(pd.notna(row[c]) for c in GEO_I):
            ubicacion_eliminada += 1
            detalle["ubicacion_eliminada"] += 1
            hubo_cambio = True

        doc = {
            "_id": id_i,
            "id_usuario": id_usr,
            "usuario_registrado": registrado,
            "timestamp": timestamp,
            "canal": canal,
            "tipo": tipo,
            "tema": tema,
            "sentimiento": sentimiento,
            "idioma": idioma,
            "dispositivo": dispositivo,
            "longitud_texto": longitud,
            "reacciones_recibidas": reacciones,
        }
        if pd.notna(row["texto"]):
            doc["texto"] = row["texto"]
        if pd.notna(row["etiquetas"]):
            brutas = [t.strip() for t in row["etiquetas"].split("|") if t.strip()]
            etiquetas = []
            vistas = set()
            for t in brutas:
                if t.lower() in TOKENS_NULOS:
                    continue
                norm = homologar_abierto(t, MAPA_ETIQUETAS, por_defecto_minuscula=True)
                if norm not in vistas:
                    etiquetas.append(norm)
                    vistas.add(norm)
                else:
                    detalle["etiquetas_duplicadas_internas_eliminadas"] += 1
            if etiquetas:
                doc["etiquetas"] = etiquetas
                detalle["etiquetas_separadas"] += 1
                hubo_cambio = True

        if hubo_cambio:
            transformados += 1

        docs.append(doc)

    bitacora = {
        "_id": f"etl_{marca}_interacciones",
        "fecha_ejecucion": ahora,
        "archivo_origen": archivo,
        "recibidos": recibidos,
        "aceptados": len(docs),
        "transformados": transformados,
        "marcados_sin_usuario": len(huerfanas),
        "rechazados": len(rechazados),
        "archivo_rechazados": ruta_rechazados,
        "ubicacion_eliminada": ubicacion_eliminada,
    }
    return docs, rechazados, huerfanas, bitacora, detalle


# 7. Exportación de archivos depurados, cuarentena y logs
def guardar_json(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def exportar(clean_dir, quarantine_dir, logs_dir, docs_u, docs_i, rechazados, huerfanas, bitacoras, auditoria):
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(quarantine_dir, exist_ok=True)
    os.makedirs(logs_dir, exist_ok=True)

    docs_u_json = [
        serializar_doc_para_json(d, campos_fecha=("fecha_ingreso", "ultima_actividad"))
        for d in docs_u
    ]
    docs_i_json = [
        serializar_doc_para_json(d, campos_datetime=("timestamp",))
        for d in docs_i
    ]
    bitacoras_json = [
        serializar_doc_para_json(b, campos_datetime=("fecha_ejecucion",))
        for b in bitacoras
    ]

    guardar_json(os.path.join(clean_dir, "usuarios_limpios.json"), docs_u_json)
    guardar_json(os.path.join(clean_dir, "interacciones_limpias.json"), docs_i_json)
    guardar_json(os.path.join(logs_dir, "bitacora_etl.json"), bitacoras_json)
    guardar_json(os.path.join(logs_dir, "auditoria_calidad.json"), auditoria)

    # Los archivos de cuarentena se escriben siempre, aunque estén vacíos (evidencia)
    pd.DataFrame(rechazados, columns=["archivo", "id_registro", "motivo"]).to_csv(
        os.path.join(quarantine_dir, ARCHIVO_RECHAZADOS), index=False, encoding="utf-8"
    )
    pd.DataFrame(huerfanas, columns=["id_interaccion", "id_usuario", "motivo"]).to_csv(
        os.path.join(quarantine_dir, ARCHIVO_HUERFANAS), index=False, encoding="utf-8"
    )


# 8. Carga y verificación en Astra DB
def obtener_coleccion(db, nombre, definition=None):
    # Si ya existe se reutiliza; así el script es idempotente
    if nombre in db.list_collection_names():
        return db.get_collection(nombre)
    if definition is not None:
        return db.create_collection(nombre, definition=definition)
    return db.create_collection(nombre)


def contar_exacto(coleccion, filtro=None):
    """Conteo exacto sin el límite de 1,000 documentos de countDocuments en Astra DB."""
    return sum(1 for _ in coleccion.find(filtro or {}, projection={"_id": 1}))


def verificar_carga(db, esperados_u, esperados_i, logger):
    usuarios = db.get_collection("usuarios")
    interacciones = db.get_collection("interacciones")

    n_u = contar_exacto(usuarios)
    n_i = contar_exacto(interacciones)
    fugas = contar_exacto(
        usuarios, {"consentimiento_datos": "no", "ubicacion": {"$exists": True}}
    )
    fugas_geo_i = contar_exacto(
        interacciones,
        {"$or": [{"pais": {"$exists": True}}, {"estado": {"$exists": True}}, {"ciudad": {"$exists": True}}]},
    )

    # Confirmar persistencia de fecha nativa ($date -> DataAPITimestamp o datetime en AstraPy)
    tipos_fecha = (datetime,)
    try:
        from astrapy.data_types import DataAPITimestamp
        tipos_fecha = (datetime, DataAPITimestamp)
    except ImportError:
        pass

    muestra_i = interacciones.find_one({}, projection={"timestamp": 1}) if esperados_i > 0 else None
    muestra_u = usuarios.find_one({}, projection={"fecha_ingreso": 1}) if esperados_u > 0 else None
    fecha_nativa_ok = True
    if muestra_i is not None and not isinstance(muestra_i.get("timestamp"), tipos_fecha):
        fecha_nativa_ok = False
    if muestra_u is not None and not isinstance(muestra_u.get("fecha_ingreso"), tipos_fecha):
        fecha_nativa_ok = False

    logger.info("\n--- VERIFICACIÓN EN LA NUBE ---")
    logger.info(f"usuarios cargados: {n_u} (esperados {esperados_u})")
    logger.info(f"interacciones cargadas: {n_i} (esperadas {esperados_i})")
    logger.info(f"usuarios sin consentimiento que conservan ubicación: {fugas} (debe ser 0)")
    logger.info(f"interacciones que conservan país/estado/ciudad: {fugas_geo_i} (debe ser 0)")
    logger.info(f"fechas nativas ($date) verificadas: {fecha_nativa_ok}")

    return (
        n_u == esperados_u
        and n_i == esperados_i
        and fugas == 0
        and fugas_geo_i == 0
        and fecha_nativa_ok
    )


def cargar_en_astra(docs_u, docs_i, bitacoras, logger):
    if not ASTRA_ENDPOINT or not ASTRA_TOKEN:
        sys.exit("Faltan ASTRA_DB_API_ENDPOINT o ASTRA_DB_APPLICATION_TOKEN en el archivo .env")

    from astrapy import DataAPIClient
    from astrapy.info import CollectionDefinition

    logger.info("\nConectando a Astra DB...")
    try:
        client = DataAPIClient(ASTRA_TOKEN)
        db = client.get_database(ASTRA_ENDPOINT)

        # En Astra DB todos los campos se indexan automáticamente (SAI);
        # se excluye 'texto' en interacciones para evitar límites de 8 KB en textos largos.
        def_interacciones = CollectionDefinition.builder().with_indexing("deny", ["texto"]).build()

        col_usuarios = obtener_coleccion(db, "usuarios")
        col_interacciones = obtener_coleccion(db, "interacciones", definition=def_interacciones)
        col_bitacora = obtener_coleccion(db, "bitacora_etl")
        obtener_coleccion(db, "admins")  # lista para la Fase 3

        # Vaciado previo para garantizar reproducibilidad en re-ejecuciones
        col_usuarios.delete_many({})
        col_interacciones.delete_many({})

        if docs_u:
            col_usuarios.insert_many(docs_u)
        logger.info(f"  -> usuarios: {len(docs_u)} documentos cargados")

        if docs_i:
            col_interacciones.insert_many(docs_i)
        logger.info(f"  -> interacciones: {len(docs_i)} documentos cargados")

        if bitacoras:
            col_bitacora.insert_many(bitacoras)
        logger.info(f"  -> bitacora_etl: {len(bitacoras)} registros guardados")

        return verificar_carga(db, len(docs_u), len(docs_i), logger)
    except Exception as e:
        logger.error(f"\nError durante la carga en Astra DB: {e}")
        return False


# Programa principal
def main():
    parser = argparse.ArgumentParser(description="ETL Community 360")
    parser.add_argument("--usuarios", default=RAW_USERS)
    parser.add_argument("--interacciones", default=RAW_INTER)
    parser.add_argument("--salida", default=CLEAN_DIR, help="carpeta para datasets limpios")
    parser.add_argument("--cuarentena", default=QUARANTINE_DIR, help="carpeta para rechazados y huérfanas")
    parser.add_argument("--logs", default=LOGS_DIR, help="carpeta para bitácoras y auditoría")
    parser.add_argument("--sin-carga", action="store_true", help="solo limpia y genera los archivos locales")
    args = parser.parse_args()

    logger = configurar_logger(args.logs)
    logger.info("=== INICIANDO ETL COMMUNITY 360 ===")

    ahora = datetime.now(timezone.utc).replace(microsecond=0)
    marca = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    ruta_inter = resolver_ruta_interacciones(args.interacciones)
    nombre_u = os.path.basename(args.usuarios)
    nombre_i = os.path.basename(ruta_inter)
    ruta_rechazados = os.path.join(args.cuarentena, ARCHIVO_RECHAZADOS).replace("\\", "/")

    df_u = leer_csv(args.usuarios, COLUMNAS_U)
    df_i = leer_csv(ruta_inter, COLUMNAS_I)
    antes = auditoria_previa(df_u, df_i)

    docs_u, rech_u, bit_u, detalle_u = limpiar_usuarios(
        df_u, nombre_u, marca, ahora, ruta_rechazados
    )
    ids_padron = set(preparar(df_u)["id_usuario"].dropna().str.upper())
    ids_aceptados = {d["_id"] for d in docs_u}
    docs_i, rech_i, huerfanas, bit_i, detalle_i = limpiar_interacciones(
        df_i, nombre_i, marca, ahora, ids_padron, ids_aceptados, ruta_rechazados
    )

    despues = auditoria_posterior(docs_u, docs_i, detalle_u, detalle_i)
    auditoria = {"antes": antes, "despues": despues}
    exportar(
        args.salida,
        args.cuarentena,
        args.logs,
        docs_u,
        docs_i,
        rech_u + rech_i,
        huerfanas,
        [bit_u, bit_i],
        auditoria,
    )

    bit_u_vis = serializar_doc_para_json(bit_u, campos_datetime=("fecha_ejecucion",))
    bit_i_vis = serializar_doc_para_json(bit_i, campos_datetime=("fecha_ejecucion",))

    logger.info("\n--- AUDITORÍA PREVIA ---")
    logger.info(json.dumps(antes, indent=2, ensure_ascii=False))
    logger.info("\n--- BITÁCORA ---")
    logger.info("Usuarios: " + json.dumps(bit_u_vis, indent=2, ensure_ascii=False))
    logger.info("Interacciones: " + json.dumps(bit_i_vis, indent=2, ensure_ascii=False))
    logger.info("\n--- AUDITORÍA POSTERIOR ---")
    logger.info(json.dumps(despues, indent=2, ensure_ascii=False))
    logger.info(f"\nDatasets depurados: {args.salida}/")
    logger.info(f"Cuarentena y auditoría de huérfanas: {args.cuarentena}/")
    logger.info(f"Bitácoras y logs: {args.logs}/")

    if args.sin_carga:
        logger.info("\n(Carga a la nube omitida: --sin-carga)")
        return

    if cargar_en_astra(docs_u, docs_i, [bit_u, bit_i], logger):
        logger.info("\n=== ETL COMPLETADO CON ÉXITO ===")
    else:
        sys.exit("\nLa verificación en la nube no coincide con lo esperado. Revisa la carga.")


if __name__ == "__main__":
    main()
