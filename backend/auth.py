from datetime import datetime, timedelta, timezone
from threading import Lock
import uuid

import bcrypt
import jwt
from fastapi import HTTPException, Request, status

from backend.config import (
    COOKIE_NAME,
    JWT_ALGORITHM,
    JWT_EXPIRE_MINUTES,
    JWT_SECRET_KEY,
    validar_configuracion_jwt,
)

# Hash ficticio precalculado para igualar tiempos cuando el usuario no existe
_DUMMY_HASH = bcrypt.hashpw(b"dummy_password_community360", bcrypt.gensalt(rounds=12))

# Lista de revocación en memoria (jti -> timestamp de expiración) para invalidar tokens al cerrar sesión
_REVOCADOS_LOCK = Lock()
_TOKENS_REVOCADOS: dict[str, float] = {}


def generar_hash_password(password_plana: str) -> str:
    """Valida y genera un hash bcrypt seguro con salt aleatorio."""
    password_bytes = password_plana.encode("utf-8")
    if len(password_plana) < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres.")
    if len(password_bytes) > 72:
        raise ValueError("La contraseña no puede exceder los 72 bytes (límite de bcrypt).")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verificar_password(password_plana: str, password_hash: str | None) -> bool:
    """Compara una contraseña en texto plano contra su hash bcrypt de forma segura."""
    password_bytes = password_plana.encode("utf-8")
    if len(password_bytes) > 72:
        return False
    if not password_hash:
        bcrypt.checkpw(password_bytes, _DUMMY_HASH)
        return False
    try:
        return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))
    except ValueError:
        return False


def _limpiar_revocados_expirados(ahora_ts: float) -> None:
    expirados = [jti for jti, exp_ts in _TOKENS_REVOCADOS.items() if exp_ts <= ahora_ts]
    for jti in expirados:
        _TOKENS_REVOCADOS.pop(jti, None)


def revocar_token(payload: dict) -> None:
    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti:
        return
    ahora_ts = datetime.now(timezone.utc).timestamp()
    exp_ts = float(exp) if exp is not None else ahora_ts + JWT_EXPIRE_MINUTES * 60
    with _REVOCADOS_LOCK:
        _limpiar_revocados_expirados(ahora_ts)
        _TOKENS_REVOCADOS[jti] = exp_ts


def esta_revocado(jti: str) -> bool:
    ahora_ts = datetime.now(timezone.utc).timestamp()
    with _REVOCADOS_LOCK:
        _limpiar_revocados_expirados(ahora_ts)
        return jti in _TOKENS_REVOCADOS


def crear_token_acceso(username: str, rol: str) -> tuple[str, dict]:
    validar_configuracion_jwt()
    ahora = datetime.now(timezone.utc)
    expira = ahora + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {
        "sub": username,
        "rol": rol,
        "jti": str(uuid.uuid4()),
        "iat": int(ahora.timestamp()),
        "exp": int(expira.timestamp()),
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, payload


def decodificar_token(token: str) -> dict:
    validar_configuracion_jwt()
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El token ha expirado. Inicia sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti")
    if not payload.get("sub") or not jti or esta_revocado(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida o cerrada. Inicia sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def extraer_token(request: Request) -> str | None:
    """Lee el JWT desde el header Authorization: Bearer (Postman/API) o desde la cookie HttpOnly."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def obtener_admin_actual(request: Request) -> dict:
    """Dependencia de FastAPI para proteger todos los endpoints REST."""
    token = extraer_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No autenticado. Proporciona un token Bearer válido o inicia sesión.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decodificar_token(token)


def obtener_admin_opcional(request: Request) -> dict | None:
    """Versión no bloqueante usada para decidir redirecciones en rutas HTML."""
    token = extraer_token(request)
    if not token:
        return None
    try:
        return decodificar_token(token)
    except HTTPException:
        return None
