"""Aplicar cambios sin perder cómo estaba la tarjeta.

Antes del primer cambio se guarda un «punto de inicio»: todo lo escribible. Cada cambio queda
en un historial con su valor anterior. Todo va en la carpeta de datos de la persona
(`~/.mcp-motu` o MCP_MOTU_DATOS), nunca junto al código.
"""

import contextlib
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import reglas

HORAS_PUNTO = 12          # sin cambios por este tiempo, el próximo abre un punto de inicio nuevo
LOTE = 200


def ahora():
    return datetime.now().isoformat(timespec="seconds")


def foto(ds):
    return {k: v for k, v in ds.items() if reglas.escribible(k)}


def _escribir_json(ruta, d):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


class Respaldo:
    def __init__(self, uid):
        raiz = os.environ.get("MCP_MOTU_DATOS")
        raiz = Path(raiz) if raiz else Path.home() / ".mcp-motu"
        self.dir = raiz / re.sub(r"[^\w-]", "_", uid)

    @contextlib.contextmanager
    def candado(self):
        """Claude puede tener dos copias del servidor abiertas: que no escriban a la vez."""
        self.dir.mkdir(parents=True, exist_ok=True)
        ruta, limite = self.dir / "candado", time.monotonic() + 15
        while True:
            try:
                os.close(os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except (FileExistsError, PermissionError):
                with contextlib.suppress(OSError):
                    if time.time() - ruta.stat().st_mtime > 60:          # quedó de un proceso que murió
                        ruta.unlink()
                        continue
                if time.monotonic() > limite:
                    raise ValueError("otro cambio está en curso en esta tarjeta; intentar de nuevo") from None
                time.sleep(0.1)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                ruta.unlink()

    # ---------------------------------------------------------------- punto de inicio

    def _estado(self):
        try:
            return json.loads((self.dir / "estado.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def punto_activo(self):
        e = self._estado()
        if not e.get("punto") or not (self.dir / "puntos" / e["punto"]).exists():
            return None
        if datetime.now() - datetime.fromisoformat(e["ultimo"]) > timedelta(hours=HORAS_PUNTO):
            return None
        return e["punto"]

    def puntos(self):
        return sorted((p.name for p in (self.dir / "puntos").glob("*.json")), reverse=True)

    def abrir_punto(self, ds):
        nombre = f"{datetime.now():%Y-%m-%d_%H%M%S_%f}.json"
        _escribir_json(self.dir / "puntos" / nombre, {"fecha": ahora(), "valores": foto(ds)})
        _escribir_json(self.dir / "estado.json", {"punto": nombre, "ultimo": ahora()})
        return nombre

    def cerrar_punto(self):
        _escribir_json(self.dir / "estado.json", {})

    def leer_punto(self, nombre=""):
        """El punto pedido; si no, el activo o el más reciente."""
        nombre = nombre or self.punto_activo() or (self.puntos() or [None])[0]
        if nombre and not nombre.endswith(".json"):
            nombre += ".json"
        if nombre not in self.puntos():
            raise ValueError("no hay ningún punto de inicio guardado" if not nombre else f"no existe el punto «{nombre}»")
        return nombre, json.loads((self.dir / "puntos" / nombre).read_text(encoding="utf-8"))["valores"]

    # ---------------------------------------------------------------- historial

    def historial(self):
        try:
            texto = (self.dir / "historial.jsonl").read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        out = []
        for linea in texto.splitlines():
            with contextlib.suppress(ValueError):          # una línea a medio escribir no arruina el resto
                out.append(json.loads(linea))
        return out

    def anotar(self, motivo, cambios, **extra):
        h = self.historial()
        entrada = {"id": max((e["id"] for e in h), default=0) + 1, "fecha": ahora(), "motivo": motivo,
                   "cambios": cambios, **extra}
        with open(self.dir / "historial.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
        return entrada["id"]

    def por_deshacer(self, cuantos):
        h = self.historial()
        ya = {i for e in h for i in e.get("deshace", [])}
        return [e for e in reversed(h) if "deshace" not in e and e["id"] not in ya][:cuantos]

    # ---------------------------------------------------------------- configuraciones con nombre

    def _ruta_config(self, nombre):
        n = nombre.strip()
        if not re.fullmatch(r"[\w][\w .-]{0,59}", n) or n.endswith("."):
            raise ValueError("el nombre solo puede llevar letras, números, espacios, punto, guion y guion bajo")
        return self.dir / "configuraciones" / f"{n}.json"

    def guardar_config(self, nombre, nota, ds, reemplazar=False):
        r = self._ruta_config(nombre)
        if r.exists() and not reemplazar:
            raise ValueError(f"ya existe la configuración «{nombre}»; usar otro nombre o reemplazar=True")
        valores = foto(ds)
        _escribir_json(r, {"nombre": nombre.strip(), "fecha": ahora(), "nota": nota, "valores": valores})
        return len(valores)

    def configs(self):
        out = []
        for p in sorted((self.dir / "configuraciones").glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append({k: d.get(k) for k in ("nombre", "fecha", "nota")})
        return out

    def leer_config(self, nombre):
        r = self._ruta_config(nombre)
        if not r.exists():
            raise ValueError(f"no existe «{nombre}»; hay: " + (", ".join(c["nombre"] for c in self.configs()) or "ninguna"))
        return json.loads(r.read_text(encoding="utf-8"))["valores"]


# -------------------------------------------------------------------- aplicar

def _lista(cambios):
    return [{"ruta": k, "antes": a, "nuevo": n} for k, (a, n) in cambios.items()]


def _diferencias(ds, valores):
    return {k: (ds[k], v) for k, v in valores.items() if k in ds and not reglas.iguales(ds[k], v)}


def _comprobar(motu, valores, espera):
    """Espera a que la tarjeta muestre los valores pedidos. Devuelve (árbol, los que no quedaron)."""
    limite = time.monotonic() + espera
    while True:
        ds = motu.leer()
        faltan = [k for k, v in valores.items() if not reglas.iguales(ds.get(k), v)]
        if not faltan or time.monotonic() > limite:
            return ds, faltan
        time.sleep(0.15)


def aplicar(motu, resp, valores, motivo, confirmado=False, copia=False, espera=3.0, punto="", **extra):
    """Escribe {ruta: valor}, comprueba leyendo de vuelta y anota en el historial.

    `copia`: los valores vienen de una foto de la misma tarjeta, así que se devuelven tal cual y lo que
    ya no existe se informa en vez de fallar. Lo delicado sin `confirmado` no escribe nada: devuelve qué
    se haría y por qué hay que confirmarlo."""
    with resp.candado():
        ds = motu.leer()
        no_existen = [k for k in valores if k not in ds] if copia else []
        if copia:
            valores = {k: v for k, v in valores.items() if k in ds and reglas.escribible(k)}
        else:
            valores = {k: reglas.normalizar(ds, k, v) for k, v in valores.items()}
        dif = _diferencias(ds, valores)
        if not dif:
            return {"aplicado": True, "cambios": [], "nota": "la tarjeta ya estaba así", "no_existen": no_existen}
        delicados = [{"ruta": k, "antes": a, "nuevo": n, "motivo": m}
                     for k, (a, n) in dif.items() if (m := reglas.motivo_delicado(k, a, n))]
        if delicados and not confirmado:
            return {"aplicado": False, "falta_confirmar": delicados, "total_cambios": len(dif),
                    "cambios": _lista(dict(list(dif.items())[:60])), "no_existen": no_existen}

        punto = punto or resp.punto_activo() or resp.abrir_punto(ds)
        _escribir_json(resp.dir / "estado.json", {"punto": punto, "ultimo": ahora()})
        # se anota antes de escribir: si algo se corta a la mitad, igual se puede deshacer
        numero = resp.anotar(motivo, _lista(dif), **extra)

        rutas = sorted(dif, key=lambda k: reglas.orden(k, *dif[k]))
        etapas = []
        for k in rutas:
            o = reglas.orden(k, *dif[k])
            if not etapas or etapas[-1][0] != o or len(etapas[-1][1]) >= LOTE:
                etapas.append((o, {}))
            etapas[-1][1][k] = dif[k][1]
        for o, grupo in etapas:
            motu.escribir(grupo)
            if o == 2:                              # la tarjeta se reorganiza: esperar antes de seguir
                _comprobar(motu, grupo, 8.0)
        pedido = {k: n for k, (_, n) in dif.items()}
        ds, faltan = _comprobar(motu, pedido, espera)
        out = {"aplicado": not faltan, "numero": numero, "cambios": _lista(dict(list(dif.items())[:60])),
               "total_cambios": len(dif), "punto_inicio": punto, "no_existen": no_existen}
        if faltan:
            out["no_quedaron"] = [{"ruta": k, "pedido": pedido[k], "quedo": ds.get(k)} for k in faltan[:60]]
        return out


def deshacer(motu, resp, cuantos=1, confirmado=False):
    entradas = resp.por_deshacer(max(1, int(cuantos)))
    if not entradas:
        return {"aplicado": False, "nota": "no hay cambios por deshacer"}
    valores = {}
    for e in entradas:                              # de la más nueva a la más vieja: gana el valor más antiguo
        valores.update({c["ruta"]: c["antes"] for c in e["cambios"]})
    r = aplicar(motu, resp, valores, f"deshacer {', '.join(str(e['id']) for e in entradas)}", confirmado,
                copia=True, deshace=[e["id"] for e in entradas])
    r["deshace"] = [{"id": e["id"], "motivo": e["motivo"]} for e in entradas]
    if r["aplicado"] and "numero" not in r:         # ya estaba así: dejarlos por deshechos
        resp.anotar("deshacer (ya estaba así)", [], deshace=[e["id"] for e in entradas])
    return r


def volver_al_inicio(motu, resp, punto="", confirmado=False):
    nombre, valores = resp.leer_punto(punto)
    r = aplicar(motu, resp, valores, f"volver al inicio {nombre}", confirmado, copia=True, punto=nombre)
    r["punto"] = nombre
    if r["aplicado"]:
        resp.cerrar_punto()
    return r
