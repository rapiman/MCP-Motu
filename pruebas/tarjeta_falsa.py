"""Una tarjeta simulada en un puerto local, con datos inventados: las pruebas no tocan una real."""

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UID = "0000000000000001"


def datos():
    d = {"uid": UID, "host_type": "USB", "locked": 0, "ext/presets/load": 0,
         "ext/presets/device": "1:Fábrica:1000:Propio",
         f"avb/{UID}/model_name": "Modelo de prueba", f"avb/{UID}/entity_name": "Prueba",
         f"avb/{UID}/cfg/0/current_sampling_rate": 48000, f"avb/{UID}/cfg/0/sample_rates": "44100:48000",
         f"avb/{UID}/cfg/0/clock_source_index": 0, f"avb/{UID}/cfg/0/clock_sources/num": 1,
         f"avb/{UID}/cfg/0/clock_sources/0/object_name": "Internal"}

    def banco(lado, b, nombre, canales, activos=None):
        d[f"ext/{lado}/{b}/name"] = nombre
        d[f"ext/{lado}/{b}/numCh"] = d[f"ext/{lado}/{b}/maxCh"] = len(canales)
        d[f"ext/{lado}/{b}/calcCh"] = len(canales) if activos is None else activos
        for c, x in enumerate(canales):
            for k, v in x.items():
                d[f"ext/{lado}/{b}/ch/{c}/{k}"] = v

    mic = {"trim": 10, "trimRange": "0:60", "48V": 0, "pad": 0, "phase": 0}
    banco("ibank", 0, "Mic", [{"defaultName": f"Mic {i}", "name": "", **mic} for i in (1, 2)])
    banco("ibank", 1, "ADAT", [{"defaultName": "ADAT 1", "name": ""}], 0)
    banco("ibank", 2, "Analog", [{"defaultName": f"Analog {i}", "name": "dúo", "trim": 0, "trimRange": "-96:22"} for i in (1, 2)])
    banco("ibank", 3, "Mix Main", [{"defaultName": f"Main {i}", "name": ""} for i in (1, 2)])
    banco("obank", 0, "Phones", [{"defaultName": "Phones L", "name": "", "src": "3:0", "stereoTrim": -30, "stereoTrimRange": "-127:0"},
                                 {"defaultName": "Phones R", "name": "", "src": "3:1"}])
    banco("obank", 1, "Mix In", [{"name": "", "src": "0:0"}, {"name": "", "src": "2:0"}])
    d.update({"mix/ctrls/matrix/fader": "real:0:0:4:linear", "mix/ctrls/matrix/mute": "bool:1",
              "mix/ctrls/matrix/pan": "real:0:-1:1:pan", "mix/ctrls/hpf/enable": "bool:0",
              "mix/ctrls/hpf/freq": "int:100:20:20000:Hz", "mix/ctrls/eq/lowshelf/enable": "bool:0",
              "mix/ctrls/eq/lowshelf/gain": "real:0:-20:20:dB", "mix/ctrls/eq/lowshelf/mode": "enum:0:0=Shelf:1=Para"})
    for r in ("chan/0", "chan/1", "main/0", "aux/0"):
        d.update({f"mix/{r}/matrix/fader": 1.0, f"mix/{r}/matrix/mute": 0.0, f"mix/{r}/eq/lowshelf/enable": 0.0,
                  f"mix/{r}/eq/lowshelf/gain": 0.0, f"mix/{r}/eq/lowshelf/mode": 0.0})
    for r in ("chan/0", "chan/1"):
        d.update({f"mix/{r}/matrix/pan": 0.0, f"mix/{r}/matrix/aux/0/send": 0.0, f"mix/{r}/hpf/enable": 0.0,
                  f"mix/{r}/hpf/freq": 100.0})
    return d


class TarjetaFalsa:
    def __init__(self):
        self.d, self.escrituras, self.ignorar, self.presets = datos(), [], set(), {}
        self.medidor = [0, 255, 0, 26, 0, 0]
        yo = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def responder(self, cuerpo, codigo=200):
                b = cuerpo.encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                ruta = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path).strip("/")
                if ruta == "datastore":
                    return self.responder(json.dumps(yo.d))
                if ruta == "meters":
                    return self.responder(json.dumps({"ext/input": yo.medidor}))
                if ruta.startswith("presets/device/"):
                    return self.responder(json.dumps({"PresetName": "Fábrica", "EncodingVersion": "1", "Preset":
                                                      {"ext/ibank/0/ch/0/trim": "0", "mix/main/0/matrix/fader": "1"}}))
                clave = ruta[len("datastore/"):]
                if clave in yo.d:
                    return self.responder(json.dumps({"value": yo.d[clave]}))
                self.responder("no", 404)

            def do_POST(self):
                form = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                cuerpo = json.loads(form["json"][0])
                if self.path == "/presets/device":
                    yo.presets[1001] = cuerpo
                    return self.responder("1001")
                yo.escrituras.append(cuerpo)
                yo.d.update({k: v for k, v in cuerpo.items() if k not in yo.ignorar})
                if cuerpo.get("ext/presets/load"):
                    yo.d.update({"ext/presets/load": 0, "ext/ibank/0/ch/0/trim": 33})
                self.responder("")

            def do_DELETE(self):
                yo.presets.pop(int(self.path.rsplit("/", 1)[1]), None)
                self.responder("")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def cerrar(self):
        self.srv.shutdown()
        self.srv.server_close()
