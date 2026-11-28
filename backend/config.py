import os
from dotenv import load_dotenv

load_dotenv()

ASTRA_DB_API_ENDPOINT = os.getenv("ASTRA_DB_API_ENDPOINT", "").strip()
ASTRA_DB_APPLICATION_TOKEN = os.getenv("ASTRA_DB_APPLICATION_TOKEN", "").strip()

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

COOKIE_NAME = "community360_token"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"


def validar_configuracion_astra():
    if not ASTRA_DB_API_ENDPOINT or not ASTRA_DB_APPLICATION_TOKEN:
        raise RuntimeError(
            "Faltan ASTRA_DB_API_ENDPOINT o ASTRA_DB_APPLICATION_TOKEN en el archivo .env"
        )


def validar_configuracion_jwt():
    if not JWT_SECRET_KEY or len(JWT_SECRET_KEY) < 16:
        raise RuntimeError(
            "JWT_SECRET_KEY debe estar definida en .env con al menos 16 caracteres."
        )
