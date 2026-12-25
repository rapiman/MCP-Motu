"""Comunicación con la tarjeta: descubrirla, leer, escribir y pedir los medidores.

La API es HTTP con JSON. `datastore` es un árbol de rutas y valores; se lee con GET y se
escribe con un POST de formulario cuyo campo `json` lleva {ruta: valor}.
"""

import gzip
import json
import os
import urllib.error
import urllib.parse
import urllib.request

SERVICIO_LOCAL = "http://localhost:1280/"      # el que instala el driver de MOTU
ESPERA = 10
_abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open     # sin proxy: es local


class ErrorMotu(Exception):
    """Un problema que se puede explicar a la persona."""


def _pedir(url, metodo="GET", formulario=None, espera=ESPERA):
    cuerpo = None if formulario is None else urllib.parse.urlencode(formulario).encode("ascii")
    pedido = urllib.request.Request(url, data=cuerpo, method=metodo)
    if cuerpo is not None:
        pedido.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with _abrir(pedido, timeout=espera) as r:
            datos = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ErrorMotu("la tarjeta tiene clave y este servidor no la maneja: hay que quitarla o "
                            "autorizar desde la página de MOTU") from e
        raise ErrorMotu(f"la tarjeta respondió {e.code} a {metodo} {url}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ErrorMotu(f"no hay respuesta en {url}: revisar que la tarjeta esté encendida y conectada, y "
                        f"que el servicio de MOTU esté corriendo ({e})") from e
    if datos[:2] == b"\x1f\x8b":
        datos = gzip.decompress(datos)
    return datos.decode("utf-8", "replace")


def _json(texto, url):
    try:
        return json.loads(texto)
    except ValueError as e:
        raise ErrorMotu(f"respuesta inesperada de {url}: ¿es una MOTU con esta API?") from e


class Motu:
    def __init__(self, base):
        self.base = base if base.endswith("/") else base + "/"

    def leer(self, rama=""):
        """El árbol completo ({ruta: valor}), una rama (rutas relativas) o un valor suelto."""
        url = self.base + "datastore" + ("/" + urllib.parse.quote(rama.strip("/")) if rama.strip("/") else "")
        d = _json(_pedir(url), url)
        return d["value"] if rama and isinstance(d, dict) and set(d) == {"value"} else d

    def escribir(self, valores):
        _pedir(self.base + "datastore", "POST", {"json": json.dumps(valores, ensure_ascii=False)})

    def medidores(self, grupo="ext/input"):
        url = self.base + "meters?" + urllib.parse.urlencode({"meters": grupo}, safe="/:")
        texto = _pedir(url)
        return _json(texto, url) if texto.strip() else {}

    # presets guardados en la propia tarjeta

    def preset_leer(self, numero):
        url = f"{self.base}presets/device/{int(numero)}"
        return _json(_pedir(url), url)

    def preset_crear(self, contenido):
        return int(_pedir(self.base + "presets/device", "POST",
                          {"json": json.dumps(contenido, ensure_ascii=False)}).strip())

    def preset_borrar(self, numero):
        _pedir(f"{self.base}presets/device/{int(numero)}", "DELETE")


def descubrir():
    """[{uid, url, modelo, nombre}] de las tarjetas al alcance.

    Se pregunta al servicio local. Con MCP_MOTU_URL (una o varias direcciones separadas por
    coma) se usan esas: la página de una tarjeta en la red, por ejemplo."""
    dadas = [u.strip() for u in os.environ.get("MCP_MOTU_URL", "").split(",") if u.strip()]
    if dadas:
        bases = [u if u.endswith("/") else u + "/" for u in dadas]
    else:
        url = SERVICIO_LOCAL + "connected_devices"
        bases = [urllib.parse.urljoin(SERVICIO_LOCAL, d["url"]) for d in _json(_pedir(url), url)]
    out = []
    for base in bases:
        m = Motu(base)
        uid = str(m.leer("uid"))
        out.append({"uid": uid, "url": m.base, "modelo": str(m.leer(f"avb/{uid}/model_name")),
                    "nombre": str(m.leer(f"avb/{uid}/entity_name"))})
    return out


def elegir(tarjeta=""):
    """La única tarjeta conectada o, si hay varias, la que calce por nombre, modelo o uid."""
    hay = descubrir()
    if not hay:
        raise ErrorMotu("no hay ninguna tarjeta MOTU conectada")
    if tarjeta:
        t = tarjeta.strip().lower()
        hay = [d for d in hay if t in (d["uid"].lower(), d["nombre"].lower(), d["modelo"].lower())]
        if not hay:
            raise ErrorMotu(f"no hay una tarjeta «{tarjeta}» conectada")
    if len(hay) > 1:
        raise ErrorMotu("hay varias tarjetas; indicar cuál en 'tarjeta': "
                        + ", ".join(f"{d['nombre']} ({d['uid']})" for d in hay))
    return Motu(hay[0]["url"]), hay[0]
