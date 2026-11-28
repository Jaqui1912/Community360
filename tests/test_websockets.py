from datetime import datetime, timezone
import os
import sys
import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend import auth  # noqa: E402
from backend.deps import (  # noqa: E402
    get_admins_collection,
    get_interacciones_collection,
    get_usuarios_collection,
)
from backend.main import app  # noqa: E402
from tests.test_api_rest import FakeCollection  # noqa: E402


class TestFase5WebSockets(unittest.TestCase):
    def setUp(self):
        self.password = "AdminWS2026!"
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
                "estatus": "activo",
                "consentimiento_datos": "si",
            }
        ])
        self.col_interacciones = FakeCollection([
            {
                "_id": "I0000001",
                "id_usuario": "U000001",
                "usuario_registrado": True,
                "timestamp": datetime(2026, 10, 28, 16, 0, 0, tzinfo=timezone.utc),
                "canal": "Discord",
                "tipo": "mensaje",
                "texto": "Mensaje inicial",
                "tema": "arte_comisiones",
                "sentimiento": 0.6,
                "idioma": "es",
                "dispositivo": "Web",
                "longitud_texto": 15,
                "reacciones_recibidas": 2,
                "etiquetas": ["arte"],
            }
        ])

        app.dependency_overrides[get_admins_collection] = lambda: self.col_admins
        app.dependency_overrides[get_usuarios_collection] = lambda: self.col_usuarios
        app.dependency_overrides[get_interacciones_collection] = lambda: self.col_interacciones

        self.client = TestClient(app)
        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin_jaqui", "password": self.password},
        )
        self.token = login.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_websocket_rechaza_sin_autenticacion(self):
        anon = TestClient(app)
        with self.assertRaises(WebSocketDisconnect) as ctx:
            with anon.websocket_connect("/ws/interacciones"):
                pass
        self.assertEqual(ctx.exception.code, 1008)

    def test_websocket_bidireccional_ping_y_sincronizar(self):
        with self.client.websocket_connect("/ws/interacciones") as ws:
            bienvenida = ws.receive_json()
            self.assertEqual(bienvenida["tipo_evento"], "conectado")
            self.assertEqual(bienvenida["usuario"], "admin_jaqui")

            ws.send_json({"accion": "ping"})
            pong = ws.receive_json()
            self.assertEqual(pong["tipo_evento"], "pong")

            ws.send_json({"accion": "sincronizar"})
            sync = ws.receive_json()
            self.assertEqual(sync["tipo_evento"], "sincronizacion")
            self.assertEqual(sync["resumen"]["total_interacciones"], 1)

            ws.send_json({"accion": "invalida"})
            err = ws.receive_json()
            self.assertEqual(err["tipo_evento"], "error")

    def test_broadcast_en_vivo_desde_post_put_y_delete(self):
        postman = TestClient(app)
        with self.client.websocket_connect("/ws/interacciones") as ws:
            self.assertEqual(ws.receive_json()["tipo_evento"], "conectado")

            # 1. POST desde Postman -> broadcast interaccion_creada con totales recalculados
            r_post = postman.post(
                "/api/interacciones",
                json={
                    "id_interaccion": "I_WS_001",
                    "id_usuario": "U000001",
                    "canal": "TikTok",
                    "tipo": "comentario",
                    "texto": "Llegó en tiempo real",
                    "tema": "videojuegos",
                    "sentimiento": 1.0,
                    "dispositivo": "Android",
                    "reacciones_recibidas": 8,
                    "etiquetas": ["juegos"],
                },
                headers=self.headers,
            )
            self.assertEqual(r_post.status_code, 201)

            ev_create = ws.receive_json()
            self.assertEqual(ev_create["tipo_evento"], "interaccion_creada")
            self.assertEqual(ev_create["interaccion"]["_id"], "I_WS_001")
            self.assertEqual(ev_create["resumen"]["total_interacciones"], 2)
            self.assertEqual(ev_create["resumen"]["kpis"]["reacciones_totales"], 10)
            self.assertAlmostEqual(ev_create["resumen"]["kpis"]["sentimiento_promedio"], 0.8, places=4)

            # 2. PUT desde Postman -> broadcast interaccion_actualizada con recálculo inmediato
            r_put = postman.put(
                "/api/interacciones/I_WS_001",
                json={"sentimiento": -0.6, "reacciones_recibidas": 20},
                headers=self.headers,
            )
            self.assertEqual(r_put.status_code, 200)

            ev_upd = ws.receive_json()
            self.assertEqual(ev_upd["tipo_evento"], "interaccion_actualizada")
            self.assertEqual(ev_upd["interaccion"]["reacciones_recibidas"], 20)
            self.assertEqual(ev_upd["resumen"]["kpis"]["reacciones_totales"], 22)
            self.assertAlmostEqual(ev_upd["resumen"]["kpis"]["sentimiento_promedio"], 0.0, places=4)

            # 3. DELETE desde Postman -> broadcast interaccion_eliminada vuelve a 1 registro
            r_del = postman.delete("/api/interacciones/I_WS_001", headers=self.headers)
            self.assertEqual(r_del.status_code, 200)

            ev_del = ws.receive_json()
            self.assertEqual(ev_del["tipo_evento"], "interaccion_eliminada")
            self.assertEqual(ev_del["id_interaccion"], "I_WS_001")
            self.assertEqual(ev_del["resumen"]["total_interacciones"], 1)
            self.assertEqual(ev_del["resumen"]["kpis"]["reacciones_totales"], 2)


if __name__ == "__main__":
    unittest.main()
