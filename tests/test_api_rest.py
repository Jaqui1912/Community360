from datetime import datetime, timezone
import os
import sys
import unittest

from fastapi.testclient import TestClient

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend import auth  # noqa: E402
from backend.deps import (  # noqa: E402
    get_admins_collection,
    get_bitacora_collection,
    get_interacciones_collection,
    get_usuarios_collection,
)
from backend.main import app  # noqa: E402


class FakeDeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class FakeCollection:
    """Simula una colección de Astra DB con filtros de igualdad, arreglos y rangos $gte/$lte."""

    def __init__(self, docs=None):
        self.docs: dict[str, dict] = {}
        for d in docs or []:
            self.docs[d["_id"]] = dict(d)

    def _coincide(self, doc: dict, filtro: dict) -> bool:
        for clave, esperado in filtro.items():
            valor = doc.get(clave)
            if isinstance(esperado, dict):
                if "$gte" in esperado and (valor is None or valor < esperado["$gte"]):
                    return False
                if "$lte" in esperado and (valor is None or valor > esperado["$lte"]):
                    return False
            elif isinstance(valor, list):
                if esperado not in valor:
                    return False
            else:
                if valor != esperado:
                    return False
        return True

    def find(self, filtro=None, projection=None):
        filtro = filtro or {}
        for d in self.docs.values():
            if self._coincide(d, filtro):
                if projection == {"_id": 1}:
                    yield {"_id": d["_id"]}
                else:
                    yield dict(d)

    def find_one(self, filtro, projection=None):
        for doc in self.find(filtro, projection=projection):
            return doc
        return None

    def insert_one(self, doc):
        self.docs[doc["_id"]] = dict(doc)

    def replace_one(self, filtro, doc, upsert=False):
        doc_id = filtro["_id"]
        if doc_id in self.docs or upsert:
            self.docs[doc_id] = dict(doc)

    def delete_one(self, filtro):
        doc_id = filtro["_id"]
        if doc_id in self.docs:
            del self.docs[doc_id]
            return FakeDeleteResult(1)
        return FakeDeleteResult(0)


class TestFase4APIRest(unittest.TestCase):
    def setUp(self):
        self.password = "AdminRest2026!"
        self.col_admins = FakeCollection([
            {
                "_id": "admin_jaqui",
                "password_hash": auth.generar_hash_password(self.password),
                "rol": "administrador",
                "fecha_creacion": datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc),
            }
        ])
        self.col_usuarios = FakeCollection([
            {
                "_id": "U000001",
                "alias": "PixelZac83",
                "fecha_ingreso": datetime(2026, 4, 21, 0, 0, 0, tzinfo=timezone.utc),
                "ultima_actividad": datetime(2026, 10, 4, 0, 0, 0, tzinfo=timezone.utc),
                "rango_edad": "18-24",
                "especie_fursona": "Reptil",
                "interes_principal": "Arte digital",
                "plataforma_principal": "Discord",
                "es_artista": True,
                "mensajes_30d": 10,
                "reacciones_30d": 25,
                "eventos_asistidos": 2,
                "comisiones_compradas": 1,
                "sentimiento_promedio": 0.4,
                "estatus": "en_riesgo",
                "consentimiento_datos": "si",
                "ubicacion": {
                    "pais": "México",
                    "estado": "Yucatán",
                    "ciudad": "Mérida",
                    "zona_horaria": "America/Merida",
                    "latitud": 20.936,
                    "longitud": -89.6843,
                },
            },
            {
                "_id": "U000002",
                "alias": "Privado99",
                "fecha_ingreso": datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc),
                "ultima_actividad": datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc),
                "rango_edad": "25-31",
                "especie_fursona": "Lobo",
                "interes_principal": "Videojuegos",
                "plataforma_principal": "Telegram",
                "es_artista": False,
                "mensajes_30d": 20,
                "reacciones_30d": 40,
                "eventos_asistidos": 1,
                "comisiones_compradas": 0,
                "sentimiento_promedio": 0.6,
                "estatus": "activo",
                "consentimiento_datos": "no",
            },
        ])
        self.col_interacciones = FakeCollection([
            {
                "_id": "I0000001",
                "id_usuario": "U000001",
                "usuario_registrado": True,
                "timestamp": datetime(2026, 10, 28, 16, 0, 0, tzinfo=timezone.utc),
                "canal": "Discord",
                "tipo": "mensaje",
                "texto": "Hola comunidad de arte",
                "tema": "arte_comisiones",
                "sentimiento": 0.8,
                "idioma": "es",
                "dispositivo": "Android",
                "longitud_texto": 22,
                "reacciones_recibidas": 4,
                "etiquetas": ["arte", "evento"],
            },
            {
                "_id": "I0000002",
                "id_usuario": "U009999",
                "usuario_registrado": False,
                "timestamp": datetime(2026, 11, 2, 10, 0, 0, tzinfo=timezone.utc),
                "canal": "Facebook",
                "tipo": "reaccion",
                "tema": "videojuegos",
                "sentimiento": -0.4,
                "idioma": "es",
                "dispositivo": "Web",
                "longitud_texto": 0,
                "reacciones_recibidas": 0,
                "etiquetas": ["humor"],
            },
        ])
        self.col_bitacora = FakeCollection([
            {
                "_id": "etl_20261123_usuarios",
                "fecha_ejecucion": datetime(2026, 11, 23, 9, 0, 0, tzinfo=timezone.utc),
                "archivo_origen": "comunidad_virtual_usuarios.csv",
                "recibidos": 1068,
                "aceptados": 1068,
                "transformados": 1068,
                "rechazados": 0,
                "ubicacion_eliminada": 171,
            }
        ])

        app.dependency_overrides[get_admins_collection] = lambda: self.col_admins
        app.dependency_overrides[get_usuarios_collection] = lambda: self.col_usuarios
        app.dependency_overrides[get_interacciones_collection] = lambda: self.col_interacciones
        app.dependency_overrides[get_bitacora_collection] = lambda: self.col_bitacora

        self.client = TestClient(app)
        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin_jaqui", "password": self.password},
        )
        self.token = login.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.anon = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_todos_los_endpoints_exigen_autenticacion(self):
        rutas_get = [
            "/api/analitica/resumen",
            "/api/analitica/usuarios",
            "/api/analitica/interacciones",
            "/api/analitica/mapa",
            "/api/analitica/bitacora",
            "/api/usuarios",
            "/api/usuarios/U000001",
            "/api/interacciones",
            "/api/interacciones/I0000001",
        ]
        for ruta in rutas_get:
            self.assertEqual(self.anon.get(ruta).status_code, 401, f"Debió pedir auth en {ruta}")

        self.assertEqual(self.anon.post("/api/interacciones", json={}).status_code, 401)
        self.assertEqual(self.anon.put("/api/interacciones/I0000001", json={}).status_code, 401)
        self.assertEqual(self.anon.delete("/api/interacciones/I0000001").status_code, 401)

    def test_analitica_historica_y_privacidad_en_mapa(self):
        res = self.anon.get("/api/analitica/resumen", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["usuarios"]["total_usuarios"], 2)
        self.assertEqual(body["usuarios"]["kpis"]["en_riesgo"], 1)
        self.assertEqual(body["interacciones"]["total_interacciones"], 2)
        self.assertEqual(body["interacciones"]["kpis"]["huerfanas"], 1)

        mapa = self.anon.get("/api/analitica/mapa", headers=self.headers)
        self.assertEqual(mapa.status_code, 200)
        m = mapa.json()
        self.assertEqual(m["total_con_coordenadas"], 1)
        self.assertEqual(m["excluidos_sin_consentimiento"], 1)
        self.assertEqual(m["puntos"][0]["id_usuario"], "U000001")

        # Usuario sin consentimiento nunca devuelve 'ubicacion'
        u2 = self.anon.get("/api/usuarios/U000002", headers=self.headers)
        self.assertEqual(u2.status_code, 200)
        self.assertNotIn("ubicacion", u2.json())

        # Usuario inexistente -> 404
        self.assertEqual(
            self.anon.get("/api/usuarios/U999999", headers=self.headers).status_code, 404
        )

        # Bitácora
        bit = self.anon.get("/api/analitica/bitacora", headers=self.headers)
        self.assertEqual(bit.status_code, 200)
        self.assertEqual(bit.json()["total"], 1)

    def test_filtros_interacciones_etiquetas_y_rango_fechas_nativo(self):
        # Filtro por etiqueta dentro del arreglo
        r_tag = self.anon.get("/api/interacciones?etiqueta=arte", headers=self.headers)
        self.assertEqual(r_tag.status_code, 200)
        self.assertEqual(r_tag.json()["total"], 1)
        self.assertEqual(r_tag.json()["items"][0]["_id"], "I0000001")

        # Filtro por usuario_registrado=false (huérfanas)
        r_huerf = self.anon.get("/api/interacciones?usuario_registrado=false", headers=self.headers)
        self.assertEqual(r_huerf.status_code, 200)
        self.assertEqual(r_huerf.json()["total"], 1)
        self.assertEqual(r_huerf.json()["items"][0]["_id"], "I0000002")

        # Filtro por rango de fechas nativo ($gte / $lte)
        r_fecha = self.anon.get(
            "/api/interacciones?desde=2026-11-01&hasta=2026-11-05", headers=self.headers
        )
        self.assertEqual(r_fecha.status_code, 200)
        self.assertEqual(r_fecha.json()["total"], 1)
        self.assertEqual(r_fecha.json()["items"][0]["_id"], "I0000002")

        # Búsqueda inteligente por ID de interacción (I...) o ID de usuario (U...)
        r_busq_i = self.anon.get("/api/interacciones?busqueda=i0000002", headers=self.headers)
        self.assertEqual(r_busq_i.status_code, 200)
        self.assertEqual(r_busq_i.json()["total"], 1)
        self.assertEqual(r_busq_i.json()["items"][0]["_id"], "I0000002")

        r_busq_u = self.anon.get("/api/interacciones?busqueda=u000001", headers=self.headers)
        self.assertEqual(r_busq_u.status_code, 200)
        self.assertEqual(r_busq_u.json()["total"], 1)
        self.assertEqual(r_busq_u.json()["items"][0]["_id"], "I0000001")

        # Rango inválido (desde > hasta) -> 400
        r_bad = self.anon.get(
            "/api/interacciones?desde=2026-11-10&hasta=2026-11-01", headers=self.headers
        )
        self.assertEqual(r_bad.status_code, 400)

    def test_crud_completo_interacciones_y_campos_inmutables(self):
        # 1. POST con usuario existente -> 201 y usuario_registrado=True
        payload = {
            "id_interaccion": "I_POSTMAN_01",
            "id_usuario": "u000001",
            "canal": "discord",
            "tipo": "comentario",
            "texto": "Excelente torneo de videojuegos",
            "tema": "videojuegos",
            "sentimiento": 0.9,
            "dispositivo": "android",
            "reacciones_recibidas": 5,
            "etiquetas": ["juegos", "evento", "juegos"],
        }
        r_post = self.anon.post("/api/interacciones", json=payload, headers=self.headers)
        self.assertEqual(r_post.status_code, 201)
        creada = r_post.json()["interaccion"]
        self.assertEqual(creada["_id"], "I_POSTMAN_01")
        self.assertTrue(creada["usuario_registrado"])
        self.assertEqual(creada["longitud_texto"], len("Excelente torneo de videojuegos"))
        self.assertEqual(creada["etiquetas"], ["juegos", "evento"])
        self.assertIsInstance(self.col_interacciones.docs["I_POSTMAN_01"]["timestamp"], datetime)

        # 2. POST con mismo _id -> 409 Conflict
        r_dup = self.anon.post("/api/interacciones", json=payload, headers=self.headers)
        self.assertEqual(r_dup.status_code, 409)

        # 3. POST con usuario no registrado -> 201 y usuario_registrado=False (referencia blanda)
        r_huerf = self.anon.post(
            "/api/interacciones",
            json={
                "id_usuario": "U007777",
                "canal": "TikTok",
                "tipo": "reaccion",
                "tema": "memes_humor",
                "sentimiento": 0.2,
                "dispositivo": "iOS",
            },
            headers=self.headers,
        )
        self.assertEqual(r_huerf.status_code, 201)
        self.assertEqual(r_huerf.json()["interaccion"]["_id"], "I0000003")
        self.assertFalse(r_huerf.json()["interaccion"]["usuario_registrado"])
        self.assertEqual(r_huerf.json()["interaccion"]["longitud_texto"], 0)

        # 4. POST intentando inyectar datos geográficos -> 422
        r_geo = self.anon.post(
            "/api/interacciones",
            json={
                "id_usuario": "U000001",
                "canal": "Discord",
                "tipo": "mensaje",
                "tema": "musica",
                "sentimiento": 0.5,
                "dispositivo": "Web",
                "ciudad": "Mérida",
            },
            headers=self.headers,
        )
        self.assertEqual(r_geo.status_code, 422)

        # 5. PUT intentando modificar campos inmutables (id_usuario, timestamp, _id, usuario_registrado) -> 422
        for intento_prohibido in (
            {"id_usuario": "U000002"},
            {"timestamp": "2026-12-01T00:00:00Z"},
            {"_id": "OTRO_ID"},
            {"usuario_registrado": False},
            {"longitud_texto": 999},
            {"pais": "México"},
        ):
            r_inmut = self.anon.put(
                "/api/interacciones/I_POSTMAN_01", json=intento_prohibido, headers=self.headers
            )
            self.assertEqual(
                r_inmut.status_code, 422, f"Debió bloquear cambio inmutable: {intento_prohibido}"
            )

        # 6. PUT con cuerpo vacío -> 400
        self.assertEqual(
            self.anon.put("/api/interacciones/I_POSTMAN_01", json={}, headers=self.headers).status_code,
            400,
        )

        # 7. PUT válido -> 200, recalcula longitud_texto y refleja cambios en analítica
        r_put = self.anon.put(
            "/api/interacciones/I_POSTMAN_01",
            json={"texto": "Editado", "sentimiento": -0.5, "reacciones_recibidas": 12},
            headers=self.headers,
        )
        self.assertEqual(r_put.status_code, 200)
        editada = r_put.json()["interaccion"]
        self.assertEqual(editada["texto"], "Editado")
        self.assertEqual(editada["longitud_texto"], 7)
        self.assertEqual(editada["sentimiento"], -0.5)
        self.assertEqual(editada["reacciones_recibidas"], 12)

        # 8. DELETE -> 200, y repetir DELETE o GET -> 404
        r_del = self.anon.delete("/api/interacciones/I_POSTMAN_01", headers=self.headers)
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(r_del.json()["id_interaccion"], "I_POSTMAN_01")
        self.assertEqual(
            self.anon.get("/api/interacciones/I_POSTMAN_01", headers=self.headers).status_code, 404
        )
        self.assertEqual(
            self.anon.delete("/api/interacciones/I_POSTMAN_01", headers=self.headers).status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
