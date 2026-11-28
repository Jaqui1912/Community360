import os
import re
import sys
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")


class TestFase6FrontendIntegridad(unittest.TestCase):
    def _leer(self, *partes: str) -> str:
        with open(os.path.join(FRONTEND_DIR, *partes), encoding="utf-8") as f:
            return f.read()

    def test_dashboard_no_tiene_formularios_de_escritura(self):
        html = self._leer("dashboard.html")
        self.assertNotIn("<form", html.lower(), "El dashboard no debe incluir formularios (Fase 5).")

    def test_todos_los_ids_usados_en_js_existen_en_html(self):
        pares = [
            ("login.html", ("static", "login.js")),
            ("dashboard.html", ("static", "dashboard.js")),
        ]
        for html_file, js_parts in pares:
            html = self._leer(html_file)
            js = self._leer(*js_parts)
            ids_html = set(re.findall(r'id="([^"]+)"', html))
            ids_js = set(re.findall(r'getElementById\("([^"]+)"\)', js))
            faltantes = ids_js - ids_html
            self.assertEqual(
                faltantes,
                set(),
                f"IDs usados en {'/'.join(js_parts)} no existen en {html_file}: {faltantes}",
            )

    def test_frontend_no_expone_credenciales_ni_tokens(self):
        archivos = [
            ("login.html",),
            ("dashboard.html",),
            ("static", "login.js"),
            ("static", "dashboard.js"),
            ("static", "styles.css"),
        ]
        prohibidos = ("AstraCS:", "ASTRA_DB_APPLICATION_TOKEN", "JWT_SECRET_KEY", "localStorage")
        for partes in archivos:
            contenido = self._leer(*partes)
            for secreto in prohibidos:
                self.assertNotIn(
                    secreto,
                    contenido,
                    f"El frontend {'/'.join(partes)} no debe contener '{secreto}'.",
                )

    def test_dashboard_incluye_barras_dona_mapas_de_calor_y_mapa_privacidad(self):
        html = self._leer("dashboard.html")
        js = self._leer("static", "dashboard.js")
        self.assertIn("chart-inter-canal", html)
        self.assertIn("chart-inter-polaridad", html)
        self.assertIn("heatmap-canal-tema", html)
        self.assertIn("heatmap-dia-hora", html)
        self.assertIn("users-map", html)
        self.assertIn('"bar"', js)
        self.assertIn('"doughnut"', js)
        self.assertIn("/ws/interacciones", js)
        self.assertIn("/api/analitica/mapa", js)


if __name__ == "__main__":
    unittest.main()
