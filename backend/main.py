from datetime import datetime, timezone
import os

from anyio import to_thread
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.analytics import calcular_resumen_interacciones
from backend.audit_log import detectar_origen, leer_logs_recientes, registrar_log
from backend.auth import (
    crear_token_acceso,
    decodificar_token,
    esta_revocado,
    extraer_token,
    obtener_admin_actual,
    obtener_admin_opcional,
    revocar_token,
    verificar_password,
)
from backend.config import COOKIE_NAME, COOKIE_SECURE, JWT_EXPIRE_MINUTES
from backend.deps import get_admins_collection, get_interacciones_collection
from backend.routers import analitica, interacciones
from backend.ws import _timestamp_utc_iso, autenticar_websocket, difundir_log, manager

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")
STATIC_DIR = os.path.join(FRONTEND_DIR, "static")

app = FastAPI(
    title="Community 360 API",
    description="Backend seguro con autenticación JWT, API REST y WebSockets sobre DataStax Astra DB.",
    version="1.0.0",
)

if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Routers de Fase 4 (protegidos con JWT)
app.include_router(analitica.router)
app.include_router(interacciones.router)

_EVENTOS_HTTP = {
    400: "SOLICITUD_INVALIDA",
    401: "ACCESO_DENEGADO",
    403: "ACCESO_PROHIBIDO",
    404: "RECURSO_NO_ENCONTRADO",
    409: "CONFLICTO_DUPLICADO",
    422: "VALIDACION_RECHAZADA",
}


@app.middleware("http")
async def middleware_auditoria_errores(request: Request, call_next):
    """Registra automáticamente errores y rechazos (4xx/5xx) en la API REST."""
    try:
        response = await call_next(request)
    except Exception as exc:
        if request.url.path.startswith("/api/"):
            admin_opt = obtener_admin_opcional(request)
            actor = admin_opt["sub"] if admin_opt else "anonimo"
            log_err = registrar_log(
                "ERROR_SERVIDOR",
                f"{request.method} {request.url.path} · {type(exc).__name__}",
                nivel="ERROR",
                actor=actor,
                origen=detectar_origen(request),
                metodo=request.method,
                ruta=request.url.path,
                codigo_http=500,
            )
            await difundir_log(log_err)
        raise

    if request.url.path.startswith("/api/") and response.status_code >= 400:
        # /api/auth/login (401) se registra explícitamente como LOGIN_FALLIDO con el usuario intentado
        if not (request.url.path == "/api/auth/login" and response.status_code == 401):
            admin_opt = obtener_admin_opcional(request)
            actor = admin_opt["sub"] if admin_opt else "anonimo"
            nivel = "ERROR" if response.status_code >= 500 else "WARN"
            evento = _EVENTOS_HTTP.get(
                response.status_code,
                "ERROR_SERVIDOR" if response.status_code >= 500 else "ERROR_SOLICITUD",
            )
            log_err = registrar_log(
                evento,
                f"{request.method} {request.url.path} respondió HTTP {response.status_code}",
                nivel=nivel,
                actor=actor,
                origen=detectar_origen(request),
                metodo=request.method,
                ruta=request.url.path,
                codigo_http=response.status_code,
            )
            await difundir_log(log_err)

    return response


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=72)


def _sin_cache(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    return response


# --- Rutas web (HTML) ---
@app.get("/", include_in_schema=False)
def ruta_raiz(request: Request):
    destino = "/dashboard" if obtener_admin_opcional(request) else "/login"
    return RedirectResponse(url=destino, status_code=status.HTTP_302_FOUND)


@app.get("/login", include_in_schema=False)
def pagina_login(request: Request):
    if obtener_admin_opcional(request):
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)
    return _sin_cache(FileResponse(os.path.join(FRONTEND_DIR, "login.html")))


@app.get("/dashboard", include_in_schema=False)
def pagina_dashboard(request: Request):
    if not obtener_admin_opcional(request):
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    return _sin_cache(FileResponse(os.path.join(FRONTEND_DIR, "dashboard.html")))


# --- API de Autenticación (Fase 3) ---
@app.post("/api/auth/login", tags=["Autenticación"])
async def login(
    datos: LoginRequest,
    request: Request,
    response: Response,
    col_admins=Depends(get_admins_collection),
):
    username = datos.username.strip()
    admin = await to_thread.run_sync(lambda: col_admins.find_one({"_id": username}))
    password_hash = admin.get("password_hash") if admin else None

    if not admin or not verificar_password(datos.password, password_hash):
        log_fail = registrar_log(
            "LOGIN_FALLIDO",
            f"Credenciales inválidas para usuario '{username}'",
            nivel="WARN",
            actor=username or "anonimo",
            origen=detectar_origen(request),
            metodo="POST",
            ruta="/api/auth/login",
            codigo_http=401,
        )
        await difundir_log(log_fail)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
        )

    rol = admin.get("rol", "administrador")
    token, payload = crear_token_acceso(username=username, rol=rol)

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )

    log_ok = registrar_log(
        "LOGIN_OK",
        f"Sesión iniciada correctamente (rol: {rol})",
        nivel="INFO",
        actor=username,
        origen=detectar_origen(request),
        metodo="POST",
        ruta="/api/auth/login",
        codigo_http=200,
    )
    await difundir_log(log_ok)

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": JWT_EXPIRE_MINUTES * 60,
        "usuario": {
            "username": payload["sub"],
            "rol": payload["rol"],
        },
    }


@app.get("/api/auth/me", tags=["Autenticación"])
def perfil_actual(admin: dict = Depends(obtener_admin_actual)):
    exp_iso = datetime.fromtimestamp(admin["exp"], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "username": admin["sub"],
        "rol": admin["rol"],
        "expira_en": exp_iso,
    }


@app.post("/api/auth/logout", tags=["Autenticación"])
async def logout(request: Request, response: Response):
    token = extraer_token(request)
    actor = "anonimo"
    if token:
        try:
            payload = decodificar_token(token)
            actor = payload.get("sub", "anonimo")
            revocar_token(payload)
        except HTTPException:
            pass
    response.delete_cookie(key=COOKIE_NAME, path="/")

    log_out = registrar_log(
        "LOGOUT",
        "Sesión cerrada y token revocado en servidor",
        nivel="INFO",
        actor=actor,
        origen=detectar_origen(request),
        metodo="POST",
        ruta="/api/auth/logout",
        codigo_http=200,
    )
    await difundir_log(log_out)

    return {"mensaje": "Sesión cerrada correctamente."}


# --- Endpoints de sistema y logs ---
@app.get("/api/estado", tags=["Sistema"])
def estado_sistema(admin: dict = Depends(obtener_admin_actual)):
    return {
        "estado": "ok",
        "sistema": "Community 360",
        "usuario_autenticado": admin["sub"],
        "rol": admin["rol"],
        "clientes_ws_conectados": manager.total_conectados,
    }


@app.get("/api/logs", tags=["Sistema"])
def obtener_logs(
    limit: int = Query(default=30, ge=1, le=100),
    admin: dict = Depends(obtener_admin_actual),
):
    """Devuelve el registro cronológico persistente de eventos, acciones y errores del sistema."""
    registros = leer_logs_recientes(limit=limit)
    return {
        "total": len(registros),
        "logs": registros,
    }


# --- Endpoint WebSocket bidireccional en tiempo real (Fase 5) ---
@app.websocket("/ws/interacciones")
async def websocket_interacciones(
    websocket: WebSocket,
    col_interacciones=Depends(get_interacciones_collection),
):
    admin = autenticar_websocket(websocket)
    if admin is None:
        log_rech = registrar_log(
            "WS_RECHAZADO",
            "Intento de conexión WebSocket sin token válido",
            nivel="WARN",
            actor="anonimo",
            origen=detectar_origen(websocket),
            metodo="WS",
            ruta="/ws/interacciones",
            codigo_http=1008,
        )
        await difundir_log(log_rech)
        await websocket.close(code=1008, reason="No autenticado")
        return

    await manager.conectar(websocket)
    origen_ws = detectar_origen(websocket)
    log_ws = registrar_log(
        "WS_CONECTADO",
        f"Canal en tiempo real activo · clientes conectados: {manager.total_conectados}",
        nivel="INFO",
        actor=admin["sub"],
        origen=origen_ws,
        metodo="WS",
        ruta="/ws/interacciones",
    )
    try:
        await manager.enviar_a(
            websocket,
            {
                "tipo_evento": "conectado",
                "usuario": admin["sub"],
                "rol": admin["rol"],
                "clientes_activos": manager.total_conectados,
                "timestamp_evento": _timestamp_utc_iso(),
                "log": log_ws,
            },
        )

        while True:
            mensaje = await websocket.receive_json()
            if esta_revocado(admin["jti"]):
                await websocket.close(code=1008, reason="Sesión cerrada")
                break

            accion = mensaje.get("accion") if isinstance(mensaje, dict) else None
            if accion == "ping":
                await manager.enviar_a(
                    websocket,
                    {
                        "tipo_evento": "pong",
                        "timestamp_evento": _timestamp_utc_iso(),
                        "clientes_activos": manager.total_conectados,
                    },
                )
            elif accion == "sincronizar":
                docs_i = await to_thread.run_sync(lambda: list(col_interacciones.find({})))
                await manager.enviar_a(
                    websocket,
                    {
                        "tipo_evento": "sincronizacion",
                        "timestamp_evento": _timestamp_utc_iso(),
                        "clientes_activos": manager.total_conectados,
                        "resumen": calcular_resumen_interacciones(docs_i),
                    },
                )
            else:
                await manager.enviar_a(
                    websocket,
                    {
                        "tipo_evento": "error",
                        "detalle": "Acción no reconocida. Usa 'ping' o 'sincronizar'.",
                    },
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.desconectar(websocket)
