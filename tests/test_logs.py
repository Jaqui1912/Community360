from datetime import datetime, timezone
import os
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend import audit_log, auth  # noqa: E402
from backend.deps import (  # noqa: E402
    get_admins_collection,
    get_interacciones_collection,
    get_usuarios_collection,
)
from backend.main import app  # noqa: E402
from tests.test_api_rest import FakeCollection  # noqa: E402


class TestAuditLogsSistema(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.orig_log_path = audit_log.LOG_FILE_PATH
        audit_log.LOG_FILE_PATH = os.path.join(self.tmp_dir.name, "sistema_eventos.jsonl")

        self.password = "AdminLogs2026!"
        self.col_admins = FakeCollection([
            {
                "_id": "admin_jaqui",
                "password_hash": auth.generar_hash_password(self.password),
                "rol": "administrador",
                "fecha_creacion": datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc),
            }
        ])
        self.col_usuarios = FakeCollection([
            {"_id": "U000001", "alias": "PixelZac83", "consentimiento_datos": "si"}
        ])
        self.col_interacciones = FakeCollection([])

        app.dependency_overrides[get_admins_collection] = lambda: self.col_admins
        app.dependency_overrides[get_usuarios_collection] = lambda: self.col_usuarios
        app.dependency_overrides[get_interacciones_collection] = lambda: self.col_interacciones

        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        audit_log.LOG_FILE_PATH = self.orig_log_path
        self.tmp_dir.cleanup()

    def test_logs_persisten_login_acciones_errores_y_origen_postman(self):
        # 1. Login fallido -> registra WARN LOGIN_FALLIDO con actor intentado
        r_fail = self.client.post(
            "/api/auth/login",
            json={"username": "intruso", "password": "mal"},
            headers={"User-Agent": "PostmanRuntime/7.40.0"},
        )
        self.assertEqual(r_fail.status_code, 401)

        # 2. Login correcto desde Postman
        r_ok = self.client.post(
            "/api/auth/login",
            json={"username": "admin_jaqui", "password": self.password},
            headers={"User-Agent": "PostmanRuntime/7.40.0"},
        )
        self.assertEqual(r_ok.status_code, 200)
        headers_pm = {
            "Authorization": f"Bearer {r_ok.json()['access_token']}",
            "User-Agent": "PostmanRuntime/7.40.0",
        }

        # 3. POST interacción válida -> registra INTERACCION_CREADA con actor y origen Postman
        r_post = self.client.post(
            "/api/interacciones",
            json={
                "id_usuario": "U000001",
                "canal": "Discord",
                "tipo": "mensaje",
                "texto": "Probando logs",
                "tema": "arte_comisiones",
                "sentimiento": 0.5,
                "dispositivo": "Web",
            },
            headers=headers_pm,
        )
        self.assertEqual(r_post.status_code, 201)

        # 4. PUT intentando cambiar campo inmutable -> 422 registrado como VALIDACION_RECHAZADA
        r_422 = self.client.put(
            "/api/interacciones/I0000001",
            json={"id_usuario": "U000002"},
            headers=headers_pm,
        )
        self.assertEqual(r_422.status_code, 422)

        # 5. Consultar GET /api/logs (persistente en archivo .jsonl)
        r_logs = self.client.get("/api/logs?limit=20", headers=headers_pm)
        self.assertEqual(r_logs.status_code, 200)
        logs = r_logs.json()["logs"]
        eventos = [l["evento"] for l in logs]

        self.assertIn("VALIDACION_RECHAZADA", eventos)
        self.assertIn("INTERACCION_CREADA", eventos)
        self.assertIn("LOGIN_OK", eventos)
        self.assertIn("LOGIN_FALLIDO", eventos)

        log_post = next(l for l in logs if l["evento"] == "INTERACCION_CREADA")
        self.assertEqual(log_post["actor"], "admin_jaqui")
        self.assertIn("Postman", log_post["origen"])
        self.assertEqual(log_post["codigo_http"], 201)

        log_422 = next(l for l in logs if l["evento"] == "VALIDACION_RECHAZADA")
        self.assertEqual(log_422["nivel"], "WARN")
        self.assertEqual(log_422["actor"], "admin_jaqui")
        self.assertEqual(log_422["codigo_http"], 422)

    def test_websocket_recibe_log_de_error_en_tiempo_real(self):
        r_ok = self.client.post(
            "/api/auth/login",
            json={"username": "admin_jaqui", "password": self.password},
        )
        headers_pm = {
            "Authorization": f"Bearer {r_ok.json()['access_token']}",
            "User-Agent": "PostmanRuntime/7.40.0",
        }
        postman = TestClient(app)

        with self.client.websocket_connect("/ws/interacciones") as ws:
            bienvenida = ws.receive_json()
            self.assertEqual(bienvenida["tipo_evento"], "conectado")
            self.assertEqual(bienvenida["log"]["evento"], "WS_CONECTADO")

            # Error 404 desde Postman debe llegar al dashboard como nuevo_log en tiempo real
            r_404 = postman.delete("/api/interacciones/I9999999", headers=headers_pm)
            self.assertEqual(r_404.status_code, 404)

            msg = ws.receive_json()
            self.assertEqual(msg["tipo_evento"], "nuevo_log")
            self.assertEqual(msg["log"]["evento"], "RECURSO_NO_ENCONTRADO")
            self.assertEqual(msg["log"]["actor"], "admin_jaqui")
            self.assertIn("Postman", msg["log"]["origen"])


if __name__ == "__main__":
    unittest.main()
