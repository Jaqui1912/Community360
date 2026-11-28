import json
import logging
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

import pandas as pd
from astrapy.constants import Environment
from astrapy.data.utils.collection_converters import (
    postprocess_collection_response,
    preprocess_collection_payload,
)
from astrapy.data_types import DataAPITimestamp
from astrapy.utils.api_options import defaultAPIOptions

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from etl import etl_community360 as etl  # noqa: E402


def fila_usuario(**cambios):
    base = {
        "id_usuario": "U000001",
        "alias": "PixelZac83",
        "fecha_ingreso": "21/04/2026",
        "pais": "México",
        "estado": "Yucatán",
        "ciudad": "Mérida",
        "latitud": "20.936",
        "longitud": "-89.6843",
        "zona_horaria": "America/Merida",
        "rango_edad": "18-24",
        "especie_fursona": "Reptil",
        "interes_principal": "Arte digital",
        "plataforma_principal": "Facebook",
        "es_artista": "1",
        "mensajes_30d": "4",
        "reacciones_30d": "13",
        "eventos_asistidos": "0",
        "comisiones_compradas": "0",
        "sentimiento_promedio": "0.394",
        "ultima_actividad": "04/10/2026",
        "estatus": "en_riesgo",
        "consentimiento_datos": "si",
    }
    base.update(cambios)
    return base


def fila_interaccion(**cambios):
    base = {
        "id_interaccion": "I0000001",
        "id_usuario": "U000001",
        "timestamp": "2026-10-28T16:59:03Z",
        "canal": "Facebook",
        "tipo": "comentario",
        "texto": "Hola comunidad",
        "tema": "musica",
        "sentimiento": "0.86",
        "idioma": "es",
        "pais": "México",
        "estado": "Yucatán",
        "ciudad": "Mérida",
        "dispositivo": "Android",
        "longitud_texto": "14",
        "reacciones_recibidas": "2",
        "etiquetas": "arte|musica",
    }
    base.update(cambios)
    return base


class FakeCollection:
    """Simula una colección de Astra DB para probar >1,000 docs sin red."""

    def __init__(self, docs):
        self.docs = docs

    def find(self, filtro=None, projection=None):
        filtro = filtro or {}
        for d in self.docs:
            if not filtro:
                yield {"_id": d["_id"]}
            elif "consentimiento_datos" in filtro:
                if d.get("consentimiento_datos") == "no" and "ubicacion" in d:
                    yield {"_id": d["_id"]}
            elif "$or" in filtro:
                if any(k in d for k in ("pais", "estado", "ciudad")):
                    yield {"_id": d["_id"]}

    def find_one(self, filtro=None, projection=None):
        return self.docs[0] if self.docs else None


class FakeDB:
    def __init__(self, colecciones):
        self.colecciones = colecciones

    def get_collection(self, nombre):
        return self.colecciones[nombre]


class TestETLCommunity360(unittest.TestCase):
    def setUp(self):
        self.ahora = datetime(2026, 11, 23, 12, 0, 0, tzinfo=timezone.utc)
        self.serdes = defaultAPIOptions(environment=Environment.PROD).serdes_options

    def test_datos_reales_y_serializacion_astrapy(self):
        df_u = etl.leer_csv(os.path.join(ROOT_DIR, etl.RAW_USERS), etl.COLUMNAS_U)
        df_i = etl.leer_csv(os.path.join(ROOT_DIR, etl.RAW_INTER), etl.COLUMNAS_I)

        docs_u, rech_u, bit_u, det_u = etl.limpiar_usuarios(
            df_u, "u.csv", "m1", self.ahora, "data/quarantine/registros_rechazados.csv"
        )
        ids_p = set(etl.preparar(df_u)["id_usuario"].dropna().str.upper())
        ids_a = {d["_id"] for d in docs_u}
        docs_i, rech_i, huerf, bit_i, det_i = etl.limpiar_interacciones(
            df_i, "i.csv", "m1", self.ahora, ids_p, ids_a, "data/quarantine/registros_rechazados.csv"
        )

        self.assertEqual(len(docs_u), 1068)
        self.assertEqual(len(rech_u), 0)
        self.assertEqual(bit_u["ubicacion_eliminada"], 171)
        self.assertEqual(bit_u["transformados"], 1068)

        self.assertEqual(len(docs_i), 1000)
        self.assertEqual(len(rech_i), 0)
        self.assertEqual(len(huerf), 793)
        self.assertEqual(bit_i["ubicacion_eliminada"], 827)
        self.assertEqual(det_i["longitud_texto_corregida"], 144)

        # Privacidad estricta
        self.assertEqual(
            sum(d["consentimiento_datos"] == "no" and "ubicacion" in d for d in docs_u), 0
        )
        self.assertEqual(
            sum(any(k in d for k in etl.GEO_I) for d in docs_i), 0
        )

        # Fechas nativas UTC y serialización EJSON real de AstraPy
        for d in docs_u:
            self.assertIsInstance(d["fecha_ingreso"], datetime)
            self.assertEqual(d["fecha_ingreso"].tzinfo, timezone.utc)
            payload = preprocess_collection_payload(d, self.serdes)
            self.assertIn("$date", payload["fecha_ingreso"])
            self.assertIn("$date", payload["ultima_actividad"])

        for d in docs_i:
            self.assertIsInstance(d["timestamp"], datetime)
            self.assertEqual(d["timestamp"].tzinfo, timezone.utc)
            payload = preprocess_collection_payload(d, self.serdes)
            self.assertIn("$date", payload["timestamp"])

        for b in (bit_u, bit_i):
            payload = preprocess_collection_payload(b, self.serdes)
            self.assertIn("$date", payload["fecha_ejecucion"])

    def test_duplicados_y_orden_alias(self):
        df_u = pd.DataFrame([
            # Fila 1 con alias "Rescatado" pero sentimiento inválido -> debe rechazarse
            fila_usuario(id_usuario="U000010", alias="Rescatado", sentimiento_promedio="9.9"),
            # Fila 2 con mismo alias pero válida -> debe ACEPTARSE
            fila_usuario(id_usuario="U000011", alias="Rescatado"),
            # Fila 3 duplica ID de fila 2 en minúsculas -> rechazada por id_usuario duplicado
            fila_usuario(id_usuario="u000011", alias="OtroAlias"),
            # Fila 4 duplica alias de fila 2 en minúsculas -> rechazada por alias duplicado
            fila_usuario(id_usuario="U000012", alias="rescatado"),
            # Dos filas sin ID -> ambas rechazadas por obligatorio vacío, NO por duplicado
            fila_usuario(id_usuario="", alias="SinId1"),
            fila_usuario(id_usuario="NULL", alias="SinId2"),
        ])
        docs_u, rech_u, _, _ = etl.limpiar_usuarios(df_u, "u.csv", "m2", self.ahora, "q.csv")
        self.assertEqual([d["_id"] for d in docs_u], ["U000011"])
        motivos = {r["motivo"] for r in rech_u}
        self.assertEqual(len(rech_u), 5)
        self.assertIn("id_usuario duplicado", motivos)
        self.assertIn("alias duplicado", motivos)
        self.assertIn("sentimiento_promedio fuera de rango", motivos)
        self.assertIn("Campos obligatorios vacíos: ['id_usuario']", motivos)

    def test_privacidad_y_coordenadas_corruptas(self):
        df_u = pd.DataFrame([
            # Sin consentimiento + coordenadas basura -> ACEPTADO y sin 'ubicacion'
            fila_usuario(
                id_usuario="U000001", alias="Privado1", consentimiento_datos="NO",
                latitud="basura", longitud="9999", pais="México", ciudad="Mérida",
            ),
            # Con consentimiento + media coordenada -> ACEPTADO sin lat/lon parciales
            fila_usuario(
                id_usuario="U000002", alias="MediaCoord", consentimiento_datos="SÍ",
                latitud="20.936", longitud="N/A",
            ),
            # Con consentimiento + latitud fuera de rango -> RECHAZADO
            fila_usuario(
                id_usuario="U000003", alias="CoordMala", consentimiento_datos="si",
                latitud="95.0", longitud="-89.6",
            ),
        ])
        docs_u, rech_u, bit_u, det_u = etl.limpiar_usuarios(df_u, "u.csv", "m3", self.ahora, "q.csv")
        self.assertEqual(len(docs_u), 2)
        self.assertEqual(len(rech_u), 1)
        self.assertEqual(rech_u[0]["id_registro"], "U000003")

        u1 = next(d for d in docs_u if d["_id"] == "U000001")
        self.assertNotIn("ubicacion", u1)
        self.assertEqual(bit_u["ubicacion_eliminada"], 1)

        u2 = next(d for d in docs_u if d["_id"] == "U000002")
        self.assertEqual(u2["consentimiento_datos"], "si")
        self.assertIn("ubicacion", u2)
        self.assertNotIn("latitud", u2["ubicacion"])
        self.assertNotIn("longitud", u2["ubicacion"])
        self.assertEqual(det_u["coordenadas_incompletas_omitidas"], 1)

    def test_nulos_categorias_tildes_fechas_y_huerfanas(self):
        df_u = pd.DataFrame([
            fila_usuario(
                id_usuario="u000001", alias="User1", fecha_ingreso="2026-04-21",
                ultima_actividad="2026-10-04", estatus="EN RIESGO", es_artista="true",
                especie_fursona="dragon", interes_principal="comics",
                plataforma_principal="tiktok", consentimiento_datos="sí",
            ),
            fila_usuario(
                id_usuario="U000002", alias="UserInvalido", fecha_ingreso="31/02/2026",
            ),
            fila_usuario(
                id_usuario="U000003", alias="FechaInvertida",
                fecha_ingreso="10/10/2026", ultima_actividad="01/10/2026",
            ),
        ])
        docs_u, rech_u, _, _ = etl.limpiar_usuarios(df_u, "u.csv", "m4", self.ahora, "q.csv")
        self.assertEqual(len(docs_u), 1)
        self.assertEqual(len(rech_u), 2)
        u = docs_u[0]
        self.assertEqual(u["_id"], "U000001")
        self.assertEqual(u["estatus"], "en_riesgo")
        self.assertTrue(u["es_artista"])
        self.assertEqual(u["especie_fursona"], "Dragón")
        self.assertEqual(u["interes_principal"], "Cómics")
        self.assertEqual(u["plataforma_principal"], "TikTok")

        ids_p = set(etl.preparar(df_u)["id_usuario"].dropna().str.upper())
        ids_a = {d["_id"] for d in docs_u}
        df_i = pd.DataFrame([
            # Coincide con U000001 en minúsculas, offset -06:00 -> UTC, etiquetas duplicadas + tilde + NULL
            fila_interaccion(
                id_interaccion="i0001", id_usuario="u000001",
                timestamp="2026-10-28T10:00:00-06:00", canal="twitter/x",
                tipo="REACCION", texto="NULL", dispositivo="ios",
                longitud_texto="55", etiquetas="arte|música|ARTE|NULL|podcast",
            ),
            # Usuario estaba en padrón pero fue rechazado
            fila_interaccion(
                id_interaccion="I0002", id_usuario="U000002",
                timestamp="2026-10-28T16:00:00z", canal="Twitch",
                dispositivo="web",
            ),
            # Usuario no existe en padrón
            fila_interaccion(
                id_interaccion="I0003", id_usuario="U999999",
                dispositivo="escritorio",
            ),
            # Timestamp sin hora -> rechazado
            fila_interaccion(
                id_interaccion="I0004", id_usuario="U000001",
                timestamp="2026-10-28",
            ),
            # Dispositivo inválido -> rechazado
            fila_interaccion(
                id_interaccion="I0005", id_usuario="U000001",
                dispositivo="SmartTV",
            ),
        ])
        docs_i, rech_i, huerf, _, det_i = etl.limpiar_interacciones(
            df_i, "i.csv", "m4", self.ahora, ids_p, ids_a, "q.csv"
        )
        self.assertEqual(len(docs_i), 3)
        self.assertEqual(len(rech_i), 2)
        self.assertEqual(len(huerf), 2)

        i1 = next(d for d in docs_i if d["_id"] == "I0001")
        self.assertTrue(i1["usuario_registrado"])
        self.assertEqual(i1["timestamp"], datetime(2026, 10, 28, 16, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(i1["canal"], "Twitter/X")
        self.assertEqual(i1["dispositivo"], "iOS")
        self.assertNotIn("texto", i1)
        self.assertEqual(i1["longitud_texto"], 0)
        self.assertEqual(i1["etiquetas"], ["arte", "musica", "podcast"])
        self.assertEqual(det_i["etiquetas_duplicadas_internas_eliminadas"], 1)

        motivos_h = {h["id_interaccion"]: h["motivo"] for h in huerf}
        self.assertEqual(motivos_h["I0002"], "usuario del padrón rechazado en la limpieza")
        self.assertEqual(motivos_h["I0003"], "usuario no existe en el padrón")

    def test_csv_vacio_y_bom_y_exportacion(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta_u = os.path.join(tmp, "u_bom.csv")
            pd.DataFrame([fila_usuario(sentimiento_promedio="no_es_numero")]).to_csv(
                ruta_u, index=False, encoding="utf-8-sig"
            )
            df_u = etl.leer_csv(ruta_u, etl.COLUMNAS_U)
            docs_u, rech_u, bit_u, det_u = etl.limpiar_usuarios(df_u, "u_bom.csv", "m5", self.ahora, "q.csv")
            self.assertEqual(len(docs_u), 0)
            self.assertEqual(len(rech_u), 1)

            clean_d = os.path.join(tmp, "clean")
            quar_d = os.path.join(tmp, "quarantine")
            logs_d = os.path.join(tmp, "logs")
            etl.exportar(clean_d, quar_d, logs_d, docs_u, [], rech_u, [], [bit_u], {"antes": {}, "despues": {}})

            self.assertTrue(os.path.exists(os.path.join(clean_d, "usuarios_limpios.json")))
            self.assertTrue(os.path.exists(os.path.join(quar_d, "registros_rechazados.csv")))
            self.assertTrue(os.path.exists(os.path.join(logs_d, "bitacora_etl.json")))
            with open(os.path.join(logs_d, "bitacora_etl.json"), encoding="utf-8") as f:
                bits = json.load(f)
            self.assertEqual(bits[0]["fecha_ejecucion"], "2026-11-23T12:00:00Z")

    def test_verificar_carga_mas_de_1000_docs(self):
        ts_nativo = postprocess_collection_response(
            {"t": preprocess_collection_payload(self.ahora, self.serdes)}, self.serdes
        )["t"]
        self.assertIsInstance(ts_nativo, DataAPITimestamp)
        docs_u = [
            {
                "_id": f"U{i:06d}",
                "consentimiento_datos": "no" if i % 5 == 0 else "si",
                "fecha_ingreso": ts_nativo,
                **({} if i % 5 == 0 else {"ubicacion": {"pais": "México"}}),
            }
            for i in range(1250)
        ]
        docs_i = [
            {"_id": f"I{i:06d}", "timestamp": ts_nativo}
            for i in range(1100)
        ]
        db = FakeDB({
            "usuarios": FakeCollection(docs_u),
            "interacciones": FakeCollection(docs_i),
        })
        logger = logging.getLogger("test_fake_astra")
        logger.addHandler(logging.NullHandler())
        ok = etl.verificar_carga(db, 1250, 1100, logger)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
