from backend.db import obtener_coleccion


def get_admins_collection():
    return obtener_coleccion("admins")


def get_usuarios_collection():
    return obtener_coleccion("usuarios")


def get_interacciones_collection():
    return obtener_coleccion("interacciones")


def get_bitacora_collection():
    return obtener_coleccion("bitacora_etl")
