"""Escribe la entrada «motu» en la configuración de Claude Desktop, sin tocar las demás."""

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path


def rutas_config():
    out = []
    if sys.platform == "win32":
        if os.environ.get("APPDATA"):
            out.append(Path(os.environ["APPDATA"]) / "Claude")
        if os.environ.get("LOCALAPPDATA"):
            local = Path(os.environ["LOCALAPPDATA"])
            out += [p for p in sorted((local / "Claude-Data").glob("*")) if p.is_dir()]       # versión de la tienda
            out += [p / "LocalCache" / "Roaming" / "Claude" for p in (local / "Packages").glob("Claude_*")]
    elif sys.platform == "darwin":
        out.append(Path.home() / "Library" / "Application Support" / "Claude")
    else:
        out.append(Path.home() / ".config" / "Claude")
    out = [p / "claude_desktop_config.json" for p in out]
    return [r for r in out if r.exists()] + [r for r in out if not r.exists()]


def instalar(config=None):
    ruta = Path(config) if config else rutas_config()[0]
    d, copia = {}, None
    if ruta.exists():
        try:
            d = json.loads(ruta.read_text(encoding="utf-8-sig") or "{}")
        except ValueError as e:
            raise ValueError(f"{ruta} no es un JSON válido; no se modificó") from e
        if not isinstance(d, dict) or not isinstance(d.get("mcpServers", {}), dict):
            raise ValueError(f"{ruta} no tiene la forma esperada; no se modificó")
        copia = ruta.with_name(f"{ruta.name}.motu-{datetime.now():%Y%m%d_%H%M%S}.bak")
        shutil.copy2(ruta, copia)
    servidores = d.setdefault("mcpServers", {})
    antes = servidores.get("motu")
    entorno = dict(antes.get("env") or {}) if isinstance(antes, dict) else {}
    entorno["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)      # corre desde esta carpeta, sin pip
    entorno.setdefault("PYTHONIOENCODING", "utf-8")
    servidores["motu"] = {"command": sys.executable, "args": ["-m", "motu_mcp", "mcp"], "env": entorno}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".motu-tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ruta)
    return ruta, copia
