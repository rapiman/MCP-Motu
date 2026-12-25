import argparse
import sys


def main():
    p = argparse.ArgumentParser(prog="motu_mcp", description="Control de tarjetas MOTU por su API web")
    s = p.add_subparsers(dest="orden", required=True)
    s.add_parser("mcp", help="iniciar el servidor MCP (stdio)")
    s.add_parser("estado", help="mostrar cómo está la tarjeta")
    i = s.add_parser("instalar", help="agregar el servidor a Claude Desktop")
    i.add_argument("--config", help="ruta de claude_desktop_config.json")
    a = p.parse_args()
    if a.orden == "mcp":
        from .servidor import crear
        crear().run()
        return
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from .cliente import ErrorMotu
    try:
        if a.orden == "estado":
            from .servidor import estado
            print(estado())
        else:
            from .instalar import instalar
            ruta, copia = instalar(a.config)
            print(f"listo: {ruta}" + (f"\ncopia anterior: {copia}" if copia else "")
                  + "\nFalta cerrar Claude Desktop por completo y volver a abrirlo.")
    except (ErrorMotu, ValueError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
