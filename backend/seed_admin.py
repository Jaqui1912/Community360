import argparse
import getpass
import os
import sys
from datetime import datetime, timezone

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend.auth import generar_hash_password  # noqa: E402
from backend.db import obtener_coleccion  # noqa: E402


def crear_admin(username: str, password_plana: str, rol: str = "administrador") -> None:
    username = username.strip()
    if not username:
        raise ValueError("El nombre de usuario no puede estar vacío.")

    password_hash = generar_hash_password(password_plana)
    col_admins = obtener_coleccion("admins")

    doc_admin = {
        "_id": username,
        "password_hash": password_hash,
        "rol": rol,
        "fecha_creacion": datetime.now(timezone.utc),
    }

    col_admins.replace_one({"_id": username}, doc_admin, upsert=True)
    print(f"Administrador '{username}' guardado con hash bcrypt seguro en Astra DB.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crea o actualiza una cuenta de administrador con hash bcrypt en Astra DB."
    )
    parser.add_argument("--username", help="Nombre de usuario del administrador (ej. admin_jaqui)")
    parser.add_argument("--rol", default="administrador", help="Rol del usuario (por defecto: administrador)")
    args = parser.parse_args()

    username = args.username or input("Usuario administrador [admin_jaqui]: ").strip() or "admin_jaqui"
    password = getpass.getpass("Contraseña (mínimo 8 caracteres, no se mostrará): ")
    confirmacion = getpass.getpass("Confirma la contraseña: ")

    if password != confirmacion:
        sys.exit("Error: las contraseñas no coinciden.")

    try:
        crear_admin(username, password, rol=args.rol)
    except Exception as e:
        sys.exit(f"Error al crear administrador: {e}")


if __name__ == "__main__":
    main()
