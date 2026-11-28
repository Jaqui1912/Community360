from datetime import datetime, timezone
import json
import os
from threading import Lock
from typing import Any

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOG_FILE_PATH = os.path.join(ROOT_DIR, "logs", "sistema_eventos.jsonl")
_LOG_LOCK = Lock()


def detectar_origen(conexion: Any) -> str:
    """Identifica IP y tipo de cliente (Postman, Navegador, API) desde Request o WebSocket."""
    ip = "local"
    cliente_obj = getattr(conexion, "client", None)
    if cliente_obj and getattr(cliente_obj, "host", None):
        ip = str(cliente_obj.host)

    headers = getattr(conexion, "headers", {}) or {}
    ua = str(headers.get("user-agent", "")).lower()

    if "postman" in ua:
        cliente = "Postman"
    elif "insomnia" in ua:
        cliente = "Insomnia"
    elif "curl" in ua:
        cliente = "cURL"
    elif any(k in ua for k in ("edg/", "chrome/", "firefox/", "safari/", "mozilla/")):
        cliente = "Navegador"
    elif any(k in ua for k in ("python", "httpx", "testclient")):
        cliente = "Cliente API"
    else:
        cliente = "Cliente"

    return f"{ip} · {cliente}"


def registrar_log(
    evento: str,
    detalle: str,
    *,
    nivel: str = "INFO",
    actor: str = "sistema",
    origen: str = "servidor",
    metodo: str | None = None,
    ruta: str | None = None,
    codigo_http: int | None = None,
) -> dict[str, Any]:
    """Guarda un registro cronológico en logs/sistema_eventos.jsonl y devuelve el evento."""
    registro: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "nivel": nivel.upper(),
        "evento": evento,
        "actor": actor,
        "origen": origen,
        "detalle": detalle,
    }
    if metodo:
        registro["metodo"] = metodo
    if ruta:
        registro["ruta"] = ruta
    if codigo_http is not None:
        registro["codigo_http"] = codigo_http

    ruta_archivo = LOG_FILE_PATH
    with _LOG_LOCK:
        os.makedirs(os.path.dirname(ruta_archivo), exist_ok=True)
        with open(ruta_archivo, "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")

    return registro


def leer_logs_recientes(limit: int = 30) -> list[dict[str, Any]]:
    """Lee los últimos 'limit' eventos en orden cronológico inverso (más reciente primero)."""
    ruta_archivo = LOG_FILE_PATH
    if not os.path.exists(ruta_archivo):
        return []

    with _LOG_LOCK:
        with open(ruta_archivo, "r", encoding="utf-8") as f:
            lineas = f.readlines()

    eventos: list[dict[str, Any]] = []
    for linea in reversed(lineas):
        linea = linea.strip()
        if not linea:
            continue
        try:
            eventos.append(json.loads(linea))
        except json.JSONDecodeError:
            continue
        if len(eventos) >= limit:
            break
    return eventos
