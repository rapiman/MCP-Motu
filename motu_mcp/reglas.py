"""Qué se puede escribir, con qué valores y qué conviene confirmar.

Solo se escriben las rutas de ESCRIBIBLES. Los rangos no están fijos aquí: los publica cada
tarjeta (`trimRange` en entradas y salidas, `mix/ctrls/...` en el mezclador), así que sirven
para cualquier modelo. Clave, firmware, nombre de red y conexiones AVB quedan fuera.
"""

import math
import re

_CANAL = r"ext/{b}/\d+/ch/\d+/"
ESCRIBIBLES = [re.compile("^" + p + "$") for p in (
    _CANAL.format(b="ibank") + r"(name|trim|pad|phase|48V)",
    _CANAL.format(b="obank") + r"(name|src|trim|stereoTrim)",
    r"ext/[io]bank/\d+/(userCh|mode|smux)",
    r"mix/chan/\d+/(hpf|eq|gate|comp|matrix|config)/.+",
    r"mix/(main|aux|group|reverb)/\d+/(eq|leveler|matrix|reverb|config|tb)/.+",
    r"mix/monitor/\d+/(matrix/.+|assign|override|auto)",
    r"mix/talkback/(enable|sticky|dim|chan)",
    r"avb/[^/]+/cfg/0/(current_sampling_rate|clock_source_index)",
    r"smpte/(channel|stopfreewheel|freewheel|format|enableautodetect)",
    r"ext/(enableHostVolControls|wordClockMode|wordClockThru|vlimit/lookahead)",
    r"host/win/current_buffer_size_1x",
)]
# cambian cuántos canales hay o cómo funciona la tarjeta: van antes que el resto
_ESTRUCTURA = re.compile(r"(/userCh|/mode|/smux|/config/format|current_sampling_rate|clock_source_index|"
                         r"wordClockMode|current_buffer_size_1x)$")
_VOLUMEN = re.compile(r"^(ext/obank/\d+/ch/\d+/(trim|stereoTrim)|mix/(main|monitor)/\d+/matrix/fader)$")
_SI = {"1", "si", "sí", "on", "true", "encendido", "activado"}
_NO = {"0", "no", "off", "false", "apagado", "desactivado"}


def escribible(ruta):
    return any(p.match(ruta) for p in ESCRIBIBLES)


def estructural(ruta):
    return bool(_ESTRUCTURA.search(ruta)) and not ruta.startswith("mix/ctrls") and "/eq/" not in ruta


def iguales(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-4, abs_tol=1e-4)
    return a == b


# ------------------------------------------------------------------ rangos

def _spec(texto):
    """"real:0:-20:20:dB" → {tipo, defecto, min, max, unidad}; "enum:0:0=Shelf:1=Para" → opciones."""
    p = str(texto).split(":")
    if p[0] == "bool":
        return {"tipo": "si_no", "defecto": float(p[1])}
    if p[0] == "enum":
        return {"tipo": "opcion", "defecto": float(p[1]),
                "opciones": {n: v for v, _, n in (x.partition("=") for x in p[2:])}}
    if p[0] in ("int", "real") and len(p) >= 4:
        return {"tipo": "numero", "entero": p[0] == "int", "defecto": float(p[1]), "min": float(p[2]),
                "max": float(p[3]), "unidad": p[4] if len(p) > 4 else ""}
    return None


def rango(ds, ruta):
    """Lo que la ruta acepta, según la propia tarjeta; None si no lo publica."""
    hoja = ruta.rsplit("/", 1)[1] if "/" in ruta else ruta
    if ruta.startswith(("ext/ibank/", "ext/obank/")):
        if hoja in ("trim", "stereoTrim"):
            r = ds.get(ruta + "Range")
            if r:
                a, b = str(r).split(":")[:2]
                return {"tipo": "numero", "entero": True, "min": float(a), "max": float(b), "unidad": "dB"}
        if hoja in ("48V", "pad", "phase"):
            return {"tipo": "si_no"}
        if hoja == "userCh":
            tope = ds.get(ruta[:-len("userCh")] + "maxCh")
            return {"tipo": "numero", "entero": True, "min": 0.0, "max": float(tope), "unidad": "canales"} if tope is not None else None
        if hoja == "mode":
            return {"tipo": "texto", "opciones": ["adat", "toslink"]}
        if hoja == "smux":
            return {"tipo": "texto", "opciones": ["standard", "typeII"]}
        return None
    if ruta.startswith("mix/"):
        p = ruta.split("/")
        resto = p[2:] if p[1] == "talkback" else p[3:]
        clave = "mix/ctrls/talkback/" + resto[0] if p[1] == "talkback" else "mix/ctrls/" + "/".join(resto)
        if resto[0] == "matrix" and len(resto) == 4:              # envíos: matrix/aux/2/send
            clave = "mix/ctrls/matrix/" + {"send": "fader", "pan": "pan"}.get(resto[3], "?")
        return _spec(ds[clave]) if clave in ds else None
    if hoja == "current_sampling_rate":
        o = str(ds.get(ruta.replace("current_sampling_rate", "sample_rates"), ""))
        return {"tipo": "lista", "opciones": [int(x) for x in o.split(":") if x]}
    if hoja == "clock_source_index":
        n = int(ds.get(ruta.replace("clock_source_index", "clock_sources/num"), 0))
        return {"tipo": "lista", "opciones": list(range(n))}
    if hoja == "current_buffer_size_1x":
        o = str(ds.get("host/win/buffer_sizes_1x", ""))
        return {"tipo": "lista", "opciones": [int(x) for x in o.split(":") if x]}
    return None


def a_db(lineal):
    return None if lineal <= 0 else round(20 * math.log10(lineal), 1)


def _si_no(valor, ruta):
    if isinstance(valor, (bool, int, float)) and valor in (0, 1):
        return int(valor)
    t = str(valor).strip().lower()
    if t in _SI:
        return 1
    if t in _NO:
        return 0
    raise ValueError(f"{ruta} acepta sí o no; llegó «{valor}»")


def _numero(valor, r, ruta):
    if isinstance(valor, bool):
        raise ValueError(f"{ruta} espera un número")
    if isinstance(valor, str):
        t = valor.strip().lower().replace("−", "-").replace(",", ".")
        en_db = t.endswith("db")
        t = t[:-2].strip() if en_db else t
        try:
            n = float("-inf") if t in ("-inf", "-infinito") else float(t)
        except ValueError:
            raise ValueError(f"{ruta} espera un número; llegó «{valor}»") from None
        if r.get("unidad") == "linear":
            if not en_db and n == float("-inf"):
                n = 0.0
            elif en_db:                                # los faders van en escala lineal
                n = 10 ** (n / 20)
    else:
        n = float(valor)
    if not math.isfinite(n):
        raise ValueError(f"{ruta}: «{valor}» no es un valor posible")
    # "+12 dB" es 3,98 en lineal, y el máximo que publica la tarjeta es 4
    if "min" in r and not (r["min"] - 1e-6 <= n <= r["max"] + 1e-6):
        limites = f"{r['min']:g} a {r['max']:g} {r.get('unidad', '')}".strip()
        if r.get("unidad") == "linear":
            limites += f" (hasta {a_db(r['max']):+g} dB)"
        raise ValueError(f"{ruta}: {valor} está fuera del rango de la tarjeta ({limites})")
    if r.get("entero"):
        if n != int(n):
            raise ValueError(f"{ruta} solo acepta números enteros; llegó {valor}")
        return int(n)
    return n


def normalizar(ds, ruta, valor):
    """El valor listo para enviar, o ValueError con el motivo."""
    if not escribible(ruta):
        raise ValueError(f"{ruta} no se puede escribir desde aquí")
    if ruta not in ds:
        raise ValueError(f"{ruta} no existe en esta tarjeta")
    hoja = ruta.rsplit("/", 1)[1]
    if hoja == "name":
        t = str(valor).strip()
        if len(t.encode("utf-8")) > 64 or any(ord(c) < 32 for c in t):
            raise ValueError("el nombre debe ser de una línea y de hasta 64 bytes")
        return t
    if hoja == "src":
        t = str(valor).strip()
        if t == "":
            return t
        m = re.fullmatch(r"(\d+):(\d+)", t)
        if not m or int(m[2]) >= int(ds.get(f"ext/ibank/{m[1]}/calcCh", 0)):
            raise ValueError(f"«{t}» no es una fuente activa de esta tarjeta")
        return t
    r = rango(ds, ruta)
    if r is None:
        actual = ds[ruta]
        if isinstance(actual, str):
            t = str(valor)
            if not re.fullmatch(r"[\w.:+\- ]{0,64}", t):
                raise ValueError(f"{ruta}: «{valor}» no es un valor posible")
            return t
        return _numero(valor, {"entero": isinstance(actual, int)}, ruta)
    if r["tipo"] == "si_no":
        return _si_no(valor, ruta)
    if r["tipo"] == "opcion":
        for nombre, n in r["opciones"].items():
            if str(valor).strip().lower() == nombre.lower() or str(valor) in (n, n + ".0"):
                return int(n)
        raise ValueError(f"{ruta} acepta: {', '.join(r['opciones'])}")
    if r["tipo"] == "texto":
        if str(valor) not in r["opciones"]:
            raise ValueError(f"{ruta} acepta: {', '.join(r['opciones'])}")
        return str(valor)
    if r["tipo"] == "lista":
        n = _numero(valor, {"entero": True}, ruta)
        if n not in r["opciones"]:
            raise ValueError(f"{ruta} acepta: {', '.join(map(str, r['opciones']))}")
        return n
    return _numero(valor, r, ruta)


# ------------------------------------------------------------------ confirmación y orden

def motivo_delicado(ruta, antes, nuevo):
    """Por qué conviene confirmar este cambio, o None."""
    if ruta.endswith("/48V"):
        return "48V " + ("encendido: puede dañar micrófonos de cinta" if nuevo else "apagado: puede sonar un golpe")
    if ruta.endswith("/src"):
        return "cambia el ruteo"
    if estructural(ruta):
        return "cambia la configuración general y puede cortar el audio"
    if _VOLUMEN.match(ruta) and nuevo > antes:
        return "sube el volumen de una salida"
    if re.match(r"mix/(main|monitor)/\d+/matrix/mute$", ruta) and not nuevo:
        return "deja sonar una salida que estaba muda"
    return None


def orden(ruta, antes, nuevo):
    """Primero bajar volúmenes, después la estructura, el ruteo y el resto; subir volúmenes, al final."""
    if _VOLUMEN.match(ruta):
        return 9 if nuevo > antes else 0
    if ruta.endswith("/matrix/mute"):
        return 1 if nuevo else 8
    if estructural(ruta):
        return 2
    return 3 if ruta.endswith("/src") else 4
