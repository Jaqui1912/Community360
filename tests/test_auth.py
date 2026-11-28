from datetime import datetime, timedelta, timezone
import os
import sys
import unittest
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend import auth, config, seed_admin  # noqa: E402
from backend.main import app, get_admins_collection  # noqa: E402


class FakeAdminsCollection:
    def __init__(self):
        self.docs = {}

    def find_one(self, filtro):
        return self.docs.get(filtro.get("_id"))

    def replace_one(self, filtro, doc, upsert=False):
        self.docs[filtro["_id"]] = doc


class TestFase3Auth(unittest.TestCase):
    def setUp(self):
        self.fake_admins = FakeAdminsCollection()
        self.password_valida = "AdminSegura2026!"
        self.fake_admins.docs["admin_jaqui"] = {
            "_id": "admin_jaqui",
            "password_hash": auth.generar_hash_password(self.password_valida),
            "rol": "administrador",
            "fecha_creacion": datetime.now(timezone.utc),
        }
        app.dependency_overrides[get_admins_collection] = lambda: self.fake_admins
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_hash_bcrypt_seguro_y_validaciones(self):
        h1 = auth.generar_hash_password("ClaveSegura123")
        h2 = auth.generar_hash_password("ClaveSegura123")
        self.assertNotEqual(h1, "ClaveSegura123")
        self.assertNotEqual(h1, h2)  # salt aleatorio
        self.assertTrue(auth.verificar_password("ClaveSegura123", h1))
        self.assertFalse(auth.verificar_password("OtraClave123", h1))

        with self.assertRaises(ValueError):
            auth.generar_hash_password("corta")  # < 8 caracteres
        with self.assertRaises(ValueError):
            auth.generar_hash_password("a" * 73)  # > 72 bytes

    def test_seed_admin_guarda_hash_y_fecha_nativa(self):
        with patch.object(seed_admin, "obtener_coleccion", return_value=self.fake_admins):
            seed_admin.crear_admin("admin_prueba", "MiPassword123!")
        doc = self.fake_admins.docs["admin_prueba"]
        self.assertEqual(doc["_id"], "admin_prueba")
        self.assertEqual(doc["rol"], "administrador")
        self.assertNotEqual(doc["password_hash"], "MiPassword123!")
        self.assertTrue(auth.verificar_password("MiPassword123!", doc["password_hash"]))
        self.assertIsInstance(doc["fecha_creacion"], datetime)
        self.assertEqual(doc["fecha_creacion"].tzinfo, timezone.utc)

    def test_rutas_protegidas_sin_sesion(self):
        resp_dash = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(resp_dash.status_code, 302)
        self.assertEqual(resp_dash.headers["location"], "/login")

        resp_me = self.client.get("/api/auth/me")
        self.assertEqual(resp_me.status_code, 401)

        resp_estado = self.client.get("/api/estado")
        self.assertEqual(resp_estado.status_code, 401)

    def test_login_credenciales_invalidas(self):
        r1 = self.client.post("/api/auth/login", json={"username": "admin_jaqui", "password": "incorrecta"})
        self.assertEqual(r1.status_code, 401)

        r2 = self.client.post("/api/auth/login", json={"username": "no_existe", "password": self.password_valida})
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r1.json()["detail"], r2.json()["detail"])

    def test_login_cookie_dashboard_y_logout_revocacion(self):
        # 1. Login exitoso
        resp = self.client.post(
            "/api/auth/login",
            json={"username": "admin_jaqui", "password": self.password_valida},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("access_token", body)
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["usuario"]["username"], "admin_jaqui")
        self.assertIn("httponly", resp.headers.get("set-cookie", "").lower())

        # 2. Acceso a dashboard protegido y API con cookie HttpOnly
        dash = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(dash.status_code, 200)
        self.assertIn("no-store", dash.headers.get("cache-control", ""))

        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["username"], "admin_jaqui")

        # 3. Acceso estilo Postman con Authorization: Bearer (cliente nuevo sin cookies)
        token = body["access_token"]
        postman = TestClient(app)
        estado = postman.get("/api/estado", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(estado.status_code, 200)
        self.assertEqual(estado.json()["usuario_autenticado"], "admin_jaqui")

        # 4. Logout revoca el token en servidor y elimina la cookie
        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)

        # Cookie eliminada -> redirige a /login
        dash_post = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(dash_post.status_code, 302)
        self.assertEqual(dash_post.headers["location"], "/login")

        # Incluso si Postman intenta reutilizar el mismo Bearer token tras logout -> 401
        estado_revocado = postman.get("/api/estado", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(estado_revocado.status_code, 401)

    def test_token_expirado_rechazado(self):
        expirado = datetime.now(timezone.utc) - timedelta(minutes=5)
        token_exp = jwt.encode(
            {"sub": "admin_jaqui", "rol": "administrador", "jti": "exp-1", "exp": int(expirado.timestamp())},
            config.JWT_SECRET_KEY,
            algorithm=config.JWT_ALGORITHM,
        )
        resp = self.client.get("/api/estado", headers={"Authorization": f"Bearer {token_exp}"})
        self.assertEqual(resp.status_code, 401)


if __name__ == "__main__":
    unittest.main()
