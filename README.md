# MCP-Motu

Servidor MCP para ver y controlar una tarjeta de sonido MOTU conversando con Claude: «sube Mic 2 a
40», «¿qué está llegando a la salida Main?», «deja todo como estaba».

Usa la misma API web de la página de control de MOTU (`http://localhost:1280`). No graba ni
reproduce audio. No es un producto de MOTU ni tiene relación con la empresa. La API está documentada
por MOTU en [MOTU AVB Datastore API](https://cdn-data.motu.com/downloads/audio/AVB/avb_osc_api.pdf).

## Qué hace

- **Ver**: entradas, salidas, ruteo, mezclador, reloj y niveles.
- **Cambiar**: ganancias, 48V, pad, volúmenes, ruteo, faders, envíos, ecualizador, compresor,
  compuerta, reverb, frecuencia y reloj. Los rangos los dice la propia tarjeta.
- **Volver atrás**: antes del primer cambio guarda cómo estaba todo. Se puede deshacer lo último o
  volver completo al inicio.
- **Configuraciones**: guardar y recuperar el estado completo con un nombre, en el computador o como
  preset dentro de la tarjeta.

¿Configuración o preset? La configuración del computador guarda todo lo que este servidor puede
escribir. El preset vive en la tarjeta y se puede cargar sin computador; lleva lo mismo, salvo la
frecuencia, el reloj y el búfer.

48V, subir volúmenes de salida, el ruteo y la frecuencia piden confirmación. No toca la clave, el
firmware, el nombre de red ni las conexiones AVB.

## Tarjetas

Probado solo con una UltraLite AVB por USB en Windows. Debería servir para las que se controlan con
la página web de MOTU: 1248, 112D, 16A, 24Ai, 24Ao, 624, 828es, 8A, 8D, 8M, 8pre-es, LP32, M64,
Monitor 8, Stage-B16, UltraLite AVB y UltraLite-mk4. Las que usan CueMix 5, como la UltraLite-mk5,
son otra familia y no están contempladas.

## Instalar

Requiere Python 3.10 o posterior.

    pip install mcp
    python -m motu_mcp estado      # comprueba que ve la tarjeta
    python -m motu_mcp instalar    # agrega el servidor a Claude Desktop

Los comandos se corren desde esta carpeta. Después hay que cerrar Claude Desktop por completo y
volver a abrirlo.

| Variable | Para qué |
|---|---|
| `MCP_MOTU_URL` | dirección de una tarjeta en la red, si no se usa la local (varias, separadas por coma) |
| `MCP_MOTU_DATOS` | dónde guardar respaldos y configuraciones; por defecto `~/.mcp-motu` |

Los respaldos contienen los nombres de los canales y el identificador de la tarjeta. Se guardan
fuera de esta carpeta para que no terminen en el repositorio.

## Seguridad

La API de MOTU no pide clave salvo que se le ponga una, y el servicio escucha en la red: cualquiera
en la misma red podría controlar la tarjeta si el firewall lo permite. Este servidor no maneja clave.

## Pruebas

    python -m unittest discover -s pruebas

Usan una tarjeta simulada con datos inventados.

## Licencia

Copyright (C) 2026 Juan Pablo Rapiman Risco. AGPL-3.0 o posterior; ver [LICENSE](LICENSE).
