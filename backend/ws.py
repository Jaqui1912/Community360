from datetime import datetime, timezone
from typing import Any

from anyio import to_thread
from fastapi import HTTPException, WebSocket

from backend.analytics import calcular_resumen_interacciones
from backend.auth import decodificar_token
from backend.config import COOKIE_NAME


class ConnectionManager:
    """Administra las conexiones WebSocket autenticadas y difunde eventos en tiempo real."""

    def __init__(self) -> None:
        self._conexiones: list[WebSocket] = []

    @property
    def total_conectados(self) -> int:
        return len(self._conexiones)

    def tiene_clientes(self) -> bool:
        return len(self._conexiones) > 0

    async def conectar(self, websocket: WebSocket) -> None:
        await websocket.accept()
        if websocket not in self._conexiones:
            self._conexiones.append(websocket)

    def desconectar(self, websocket: WebSocket) -> None:
        if websocket in self._conexiones:
            self._conexiones.remove(websocket)

    async def enviar_a(self, websocket: WebSocket, payload: dict[str, Any]) -> None:
        await websocket.send_json(payload)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        """Envía un mensaje JSON a todos los dashboards conectados, limpiando sockets caídos."""
        desconectados: list[WebSocket] = []
        for ws in list(self._conexiones):
            try:
                await ws.send_json(payload)
            except Exception:
                desconectados.append(ws)
        for ws in desconectados:
            self.desconectar(ws)


manager = ConnectionManager()


def autenticar_websocket(websocket: WebSocket) -> dict[str, Any] | None:
    """Extrae y valida el JWT desde cookie HttpOnly, header Authorization o query ?token=."""
    token: str | None = None

    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip() or None

    if not token:
        token = websocket.cookies.get(COOKIE_NAME)

    if not token:
        token = websocket.query_params.get("token")

    if not token:
        return None

    try:
        return decodificar_token(token)
    except HTTPException:
        return None


def _timestamp_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def notificar_cambio_interacciones(
    tipo_evento: str,
    col_interacciones,
    interaccion: dict[str, Any] | None = None,
    id_interaccion: str | None = None,
    log: dict[str, Any] | None = None,
) -> None:
    """Recalcula los indicadores desde Astra DB y los difunde por WebSocket si hay clientes."""
    if not manager.tiene_clientes():
        return

    docs_i = await to_thread.run_sync(lambda: list(col_interacciones.find({})))
    resumen = calcular_resumen_interacciones(docs_i)

    mensaje: dict[str, Any] = {
        "tipo_evento": tipo_evento,
        "timestamp_evento": _timestamp_utc_iso(),
        "clientes_activos": manager.total_conectados,
        "resumen": resumen,
    }
    if interaccion is not None:
        mensaje["interaccion"] = interaccion
    if id_interaccion is not None:
        mensaje["id_interaccion"] = id_interaccion
    if log is not None:
        mensaje["log"] = log

    await manager.broadcast(mensaje)


async def difundir_log(log: dict[str, Any]) -> None:
    """Envía un evento de log independiente (login, logout, error HTTP) a dashboards conectados."""
    if not manager.tiene_clientes():
        return
    await manager.broadcast({
        "tipo_evento": "nuevo_log",
        "timestamp_evento": log.get("timestamp") or _timestamp_utc_iso(),
        "log": log,
    })
