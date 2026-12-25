"""La tarjeta en palabras: nombres de canales, tiras del mezclador, resumen y niveles."""

import math
import re
import unicodedata

from .reglas import a_db

_OTROS_NOMBRES = {"audifonos": "phones", "auriculares": "phones", "principal": "main", "computador": "computer",
                  "guitarra": "guitar", "microfono": "mic"}
_TIRAS = {"grupo": "group", "auxiliar": "aux", "canal": "chan", "monitores": "monitor", "principal": "main"}


def simple(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


def canales(ds, lado, todos=False):
    """[{id, banco, defecto, nombre}] de las entradas ('ibank') o salidas ('obank') activas."""
    out, b = [], 0
    while f"ext/{lado}/{b}/name" in ds:
        banco = ds[f"ext/{lado}/{b}/name"]
        for c in range(int(ds.get(f"ext/{lado}/{b}/{'numCh' if todos else 'calcCh'}", 0))):
            r = f"ext/{lado}/{b}/ch/{c}/"
            defecto = str(ds.get(r + "defaultName", f"{banco} {c + 1}"))
            out.append({"id": f"{b}:{c}", "banco": banco, "defecto": defecto,
                        "nombre": str(ds.get(r + "name", "")).strip() or defecto, "ruta": r})
        b += 1
    return out


def canal(ds, lado, cual):
    """El canal que la persona nombra: "0:1", "Mic 2" (el nombre de fábrica) o el nombre que le puso.
    Si el nombre está repetido, ValueError con los candidatos."""
    lista = canales(ds, lado)
    t = simple(cual)
    for c in lista:
        if c["id"] == t:
            return c
    palabra, _, resto = t.partition(" ")
    variantes = {t, f"{_OTROS_NOMBRES.get(palabra, palabra)} {resto}".strip()}
    for campo in ("defecto", "nombre"):
        hallados = [c for c in lista if simple(c[campo]) in variantes]
        if len(hallados) == 1:
            return hallados[0]
        if hallados:
            raise ValueError(f"«{cual}» está repetido; indicar cuál: "
                             + ", ".join(f"{c['id']} ({c['defecto']})" for c in hallados))
    if lado == "obank":                          # "audífonos", "Main": la salida entera
        for c in lista:
            if simple(c["banco"]) in variantes and c["ruta"] + "stereoTrim" in ds:
                return c
    raise ValueError(f"no hay un canal activo «{cual}»; hay: " + ", ".join(c["defecto"] for c in lista))


def _banco_mezcla(ds):
    return next((c["id"].split(":")[0] for c in canales(ds, "obank", True) if c["banco"] == "Mix In"), None)


def nombre_fuente(ds, src):
    if not src:
        return "nada"
    b, c = str(src).split(":")
    r = f"ext/ibank/{b}/ch/{c}/"
    return str(ds.get(r + "name", "")).strip() or str(ds.get(r + "defaultName", src))


def tiras(ds):
    """Canales activos del mezclador: [{n, nombre, ruta}]."""
    b = _banco_mezcla(ds)
    if b is None:
        return []
    out = []
    for n in range(int(ds.get(f"ext/obank/{b}/calcCh", 0))):
        if f"mix/chan/{n}/matrix/fader" in ds:
            r = f"ext/obank/{b}/ch/{n}/"
            out.append({"n": n, "nombre": str(ds.get(r + "name", "")).strip() or nombre_fuente(ds, ds.get(r + "src")),
                        "ruta": f"mix/chan/{n}/"})
    return out


def tira(ds, cual):
    """Prefijo de ruta de una tira: "main", "monitor", "reverb", "aux 3", "group 1", "canal 5" o el
    nombre de lo que entra a ese canal."""
    if _banco_mezcla(ds) is None:
        raise ValueError("esta tarjeta no tiene mezclador")
    t = simple(cual)
    palabra, _, resto = t.partition(" ")
    tipo = _TIRAS.get(palabra, palabra)
    if tipo in ("main", "monitor", "reverb") and resto in ("", "1") and f"mix/{tipo}/0/matrix/fader" in ds:
        return f"mix/{tipo}/0/"
    if tipo in ("aux", "group", "chan") and resto.isdigit():
        r = f"mix/{tipo}/{int(resto) - 1}/"
        if r + "matrix/fader" in ds:
            return r
        hay = sorted(int(m[1]) + 1 for k in ds if (m := re.match(rf"mix/{tipo}/(\d+)/matrix/fader$", k)))
        raise ValueError(f"no existe {cual}; hay: " + ", ".join(f"{palabra} {n}" for n in hay))
    hallados = [x for x in tiras(ds) if simple(x["nombre"]) == t]
    if len(hallados) == 1:
        return hallados[0]["ruta"]
    if hallados:
        raise ValueError(f"«{cual}» está repetido; usar " + " o ".join(f"canal {x['n'] + 1}" for x in hallados))
    raise ValueError(f"no hay una tira «{cual}»; hay main, monitor, reverb, aux N, group N y: "
                     + ", ".join(f"canal {x['n'] + 1} ({x['nombre']})" for x in tiras(ds)))


def _fader(ds, r):
    v = ds.get(r + "matrix/fader")
    if v is None:
        return "?"
    d = a_db(v)
    return ("−∞" if d is None else f"{d:+.1f}") + " dB" + (" (mute)" if ds.get(r + "matrix/mute") else "")


def resumen(ds):
    uid = ds.get("uid")
    cfg = f"avb/{uid}/cfg/0/"
    reloj = ds.get(cfg + f"clock_sources/{ds.get(cfg + 'clock_source_index', 0)}/object_name", "?")
    L = [f"{ds.get(f'avb/{uid}/model_name', 'MOTU')} — {ds.get('host_type', '?')}, "
         f"{ds.get(cfg + 'current_sampling_rate', '?')} Hz, reloj {reloj}"
         + (f", búfer {ds['host/win/current_buffer_size_1x']}" if "host/win/current_buffer_size_1x" in ds else ""),
         "", "ENTRADAS"]
    for c in canales(ds, "ibank"):
        r, x = c["ruta"], []
        if r + "trim" in ds:
            x.append(f"ganancia {ds[r + 'trim']} dB")
        x += [t for k, t in (("48V", "48V"), ("pad", "pad"), ("phase", "fase invertida")) if ds.get(r + k)]
        if x or c["banco"] in ("Mic", "Guitar", "Analog"):
            L.append(f"  {c['id']} {c['defecto']}" + (f" «{c['nombre']}»" if c["nombre"] != c["defecto"] else "")
                     + (": " + ", ".join(x) if x else ""))
    L += ["", "SALIDAS (← lo que reciben)"]
    for c in canales(ds, "obank"):
        r = c["ruta"]
        if c["banco"] == "Mix In":
            continue
        v = ds.get(r + "stereoTrim", ds.get(r + "trim"))
        L.append(f"  {c['id']} {c['defecto']}" + (f" «{c['nombre']}»" if c["nombre"] != c["defecto"] else "")
                 + f" ← {nombre_fuente(ds, ds.get(r + 'src'))}" + (f", {v} dB" if v is not None else ""))
    if tiras(ds):
        L += ["", "MEZCLADOR"]
        for x in tiras(ds):
            uso = [n for k, n in (("hpf", "corta bajos"), ("gate", "compuerta"), ("comp", "compresor"))
                   if ds.get(x["ruta"] + k + "/enable")]
            if any(ds.get(x["ruta"] + f"eq/{b}/enable") for b in ("highshelf", "mid1", "mid2", "lowshelf")):
                uso.append("ecualizador")
            L.append(f"  canal {x['n'] + 1} ({x['nombre']}): {_fader(ds, x['ruta'])}" + (", " + ", ".join(uso) if uso else ""))
        for t in ("main", "monitor", "reverb"):
            if f"mix/{t}/0/matrix/fader" in ds:
                L.append(f"  {t}: {_fader(ds, f'mix/{t}/0/')}")
    return "\n".join(L)


def niveles(ds, muestras):
    """Máximo por entrada en una lista de lecturas de `ext/input`.

    El arreglo trae los canales activos de todos los bancos de entrada, en orden, de 0 a 255. Los
    dB suponen que la escala es lineal y que 255 es el tope digital: tomarlos como aproximados."""
    out = []
    for i, c in enumerate(canales(ds, "ibank")):
        v = max((m[i] for m in muestras if i < len(m)), default=0)
        if v:
            out.append({"id": c["id"], "canal": c["defecto"], "nombre": c["nombre"], "valor": v,
                        "db_aprox": round(20 * math.log10(v / 255), 1)})
    return out
