import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]

from motu_mcp import instalar, reglas, respaldo, servidor as S          # noqa: E402
from tarjeta_falsa import UID, TarjetaFalsa                              # noqa: E402

TRIM = "ext/ibank/0/ch/1/trim"
FONOS = "ext/obank/0/ch/0/stereoTrim"


class Base(unittest.TestCase):
    def setUp(self):
        self.t = TarjetaFalsa()
        self.addCleanup(self.t.cerrar)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.datos = Path(tmp.name)
        p = mock.patch.dict(os.environ, {"MCP_MOTU_URL": self.t.url, "MCP_MOTU_DATOS": tmp.name})
        p.start()
        self.addCleanup(p.stop)


class Cambios(Base):
    def test_ganancia_se_aplica_y_se_deshace(self):
        self.assertTrue(S.ajustar_entrada("mic 2", ganancia=40)["aplicado"])
        self.assertEqual(self.t.d[TRIM], 40)
        self.assertTrue(S.deshacer()["aplicado"])
        self.assertEqual(self.t.d[TRIM], 10)
        self.assertEqual(S.deshacer()["nota"], "no hay cambios por deshacer")

    def test_fuera_de_rango_no_escribe(self):
        for malo in (61, -1, 10.5, float("nan"), "mucho"):
            with self.assertRaises(ValueError):
                S.ajustar_entrada("Mic 1", ganancia=malo)
        self.assertEqual(self.t.escrituras, [])

    def test_delicado_espera_confirmacion(self):
        r = S.ajustar_entrada("Mic 1", ganancia=20, phantom=True)
        self.assertFalse(r["aplicado"])
        self.assertEqual(len(r["falta_confirmar"]), 1)
        self.assertEqual(self.t.escrituras, [])
        self.assertTrue(S.ajustar_entrada("Mic 1", ganancia=20, phantom=True, confirmado=True)["aplicado"])

    def test_volumen_baja_directo_y_sube_con_confirmacion(self):
        self.assertTrue(S.ajustar_salida("audífonos", volumen=-40)["aplicado"])
        self.assertFalse(S.ajustar_salida("Phones R", volumen=-20)["aplicado"])
        self.assertEqual(self.t.d[FONOS], -40)

    def test_avisa_lo_que_no_quedo(self):
        self.t.ignorar.add(TRIM)
        r = S.ajustar_entrada("Mic 2", ganancia=40)
        self.assertFalse(r["aplicado"])
        self.assertEqual(r["no_quedaron"][0]["quedo"], 10)

    def test_ruteo(self):
        self.assertFalse(S.conectar("Phones L", "Mic 1")["aplicado"])
        S.conectar("Phones L", "Mic 1", confirmado=True)
        self.assertEqual(self.t.d["ext/obank/0/ch/0/src"], "0:0")
        with self.assertRaises(ValueError):
            S.conectar("Phones L", "ADAT 1", confirmado=True)          # banco apagado

    def test_mezcla(self):
        S.ajustar_mezcla("Mic 1", fader="-6 dB", envios={"aux 1": "-inf dB"}, corta_bajos_hz=80,
                         ecualizador={"graves": {"gain": -3, "mode": "Para"}})
        self.assertAlmostEqual(self.t.d["mix/chan/0/matrix/fader"], 0.501187, 5)
        self.assertEqual(self.t.d["mix/chan/0/hpf/freq"], 80)
        self.assertEqual((self.t.d["mix/chan/0/eq/lowshelf/enable"], self.t.d["mix/chan/0/eq/lowshelf/mode"]), (1, 1))
        with self.assertRaises(ValueError):
            S.ajustar_mezcla("canal 1", fader="+13 dB")
        with self.assertRaises(ValueError):
            S.ajustar_mezcla("aux 7", mute=True)

    def test_solo_lo_permitido(self):
        for ruta in ("locked", "uid", f"avb/{UID}/entity_name", "ext/presets/load", "mix/ctrls/matrix/fader", "ext/ibank/0/ch/9/trim"):
            with self.assertRaises(ValueError):
                S.ajustar_rutas({ruta: 1}, confirmado=True)
        self.assertEqual(self.t.escrituras, [])

    def test_frecuencia_solo_de_la_lista(self):
        r = f"avb/{UID}/cfg/0/current_sampling_rate"
        with self.assertRaises(ValueError):
            S.ajustar_rutas({r: 47000}, confirmado=True)
        self.assertFalse(S.ajustar_rutas({r: 44100})["aplicado"])
        self.assertTrue(S.ajustar_rutas({r: 44100}, confirmado=True)["aplicado"])

    def test_nombre_repetido(self):
        with self.assertRaisesRegex(ValueError, "2:0.*2:1"):
            S.ajustar_entrada("dúo", ganancia=1)
        self.assertTrue(S.ajustar_entrada("2:1", ganancia=1)["aplicado"])


class Volver(Base):
    def test_volver_al_inicio_incluye_lo_movido_a_mano(self):
        original = dict(self.t.d)
        S.ajustar_entrada("Mic 1", ganancia=50)
        S.conectar("Phones L", "", confirmado=True)
        self.t.d[FONOS] = -50                                            # la persona movió la perilla
        self.assertFalse(S.volver_al_inicio()["aplicado"])                # sube volumen y cambia ruteo
        self.assertTrue(S.volver_al_inicio(confirmado=True)["aplicado"])
        self.assertEqual(self.t.d, original)
        S.ajustar_entrada("Mic 1", ganancia=5)
        self.assertEqual(len(S.historial()["puntos"]), 2)                 # se abrió uno nuevo

    def test_punto_viejo_no_se_pierde_al_volver(self):
        original = dict(self.t.d)
        S.ajustar_entrada("Mic 1", ganancia=50)
        uid = respaldo.Respaldo(UID)
        e = uid._estado()
        respaldo._escribir_json(uid.dir / "estado.json", {**e, "ultimo": "2020-01-01T00:00:00"})
        self.assertTrue(S.volver_al_inicio()["aplicado"])
        self.assertEqual(self.t.d, original)
        self.assertEqual(len(uid.puntos()), 1)

    def test_subir_volumen_va_al_final(self):
        S.ajustar_rutas({FONOS: -10, "ext/obank/0/ch/0/src": "0:0", TRIM: 3}, confirmado=True)
        self.assertEqual([list(e) for e in self.t.escrituras], [["ext/obank/0/ch/0/src"], [TRIM], [FONOS]])

    def test_deshacer_varios_deja_el_valor_mas_antiguo(self):
        for g in (20, 30, 40):
            S.ajustar_entrada("Mic 2", ganancia=g)
        S.deshacer(cuantos=3)
        self.assertEqual(self.t.d[TRIM], 10)

    def test_configuraciones(self):
        original = dict(self.t.d)
        S.guardar_configuracion("grabar kultrun", "mic cerca")
        with self.assertRaises(ValueError):
            S.guardar_configuracion("grabar kultrun")
        for malo in ("../fuera", "", "a/b", "c:x"):
            with self.assertRaises(ValueError):
                S.guardar_configuracion(malo)
        S.ajustar_entrada("Mic 1", ganancia=50)
        self.assertEqual(S.comparar_configuracion("grabar kultrun")["diferencias"], 1)
        self.assertTrue(S.recuperar_configuracion("grabar kultrun")["aplicado"])
        self.assertEqual(self.t.d, original)
        self.assertEqual(S.configuraciones()["configuraciones"][0]["nota"], "mic cerca")

    def test_presets_de_la_tarjeta(self):
        self.assertFalse(S.cargar_preset_tarjeta(1)["aplicado"])
        self.assertEqual(S.cargar_preset_tarjeta(1, confirmado=True)["total_cambios"], 1)
        S.deshacer()
        self.assertEqual(self.t.d["ext/ibank/0/ch/0/trim"], 10)
        S.guardar_preset_tarjeta("mío")
        p = self.t.presets[1001]
        self.assertEqual((p["PresetName"], p["EncodingVersion"]), ("mío", "1"))
        self.assertEqual((p["Preset"]["ext/ibank/0/ch/0/trim"], p["Preset"]["mix/chan/0/matrix/pan"]), ("10", "0"))
        self.assertFalse([k for k in p["Preset"] if k.startswith(("avb/", "host/")) or not reglas.escribible(k)])
        with self.assertRaises(ValueError):
            S.borrar_preset_tarjeta(1, confirmado=True)
        self.assertFalse(S.borrar_preset_tarjeta(1000)["borrado"])


class Lectura(Base):
    def test_resumen_y_niveles(self):
        t = S.estado()
        self.assertIn("Mic 1: ganancia 10 dB", t)
        self.assertNotIn("ADAT", t)
        n = S.niveles(0.2)["con_senal"]
        self.assertEqual([(x["canal"], x["db_aprox"]) for x in n], [("Mic 2", 0.0), ("Analog 2", -19.8)])

    def test_buscar(self):
        r = S.buscar("chan/0 fader")
        self.assertEqual(r["controles"][0]["acepta"]["max"], 4)


class Servidor(Base):
    def test_se_registran_todas(self):
        nombres = {h.name: h for h in asyncio.run(S.crear().list_tools())}
        self.assertEqual(set(nombres), {f.__name__ for f in S.HERRAMIENTAS})
        self.assertLessEqual(S.SOLO_LEEN, set(nombres))

    def test_instalar_no_toca_lo_demas(self):
        c = self.datos / "claude_desktop_config.json"
        c.write_text('{"otra": 1, "mcpServers": {"x": {"command": "y"}}}', encoding="utf-8")
        _, copia = instalar.instalar(c)
        d = json.loads(c.read_text(encoding="utf-8"))
        self.assertEqual((d["otra"], d["mcpServers"]["x"]), (1, {"command": "y"}))
        self.assertIn("motu", d["mcpServers"])
        self.assertTrue(copia.exists())
        c.write_text("{roto", encoding="utf-8")
        with self.assertRaises(ValueError):
            instalar.instalar(c)
        self.assertEqual(c.read_text(encoding="utf-8"), "{roto")


if __name__ == "__main__":
    unittest.main()
