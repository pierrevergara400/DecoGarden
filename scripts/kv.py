#!/usr/bin/env python3
"""
Subir y borrar los sobres de los mensajes de voz en Cloudflare Workers KV.

Cada mensaje es una entrada del espacio KV, con su id por nombre: es lo que lee
functions/sobres/[id].js cuando alguien escanea la tarjeta. Aquí solo se sube
sobre.bin, que va cifrado: ni el audio en claro, ni el texto, ni la llave.

Por qué KV y no R2: KV viene en el plan gratis de Workers sin pedir tarjeta.
Y sin tarjeta Cloudflare no tiene a quién cobrarle: si algún día se pasara de
lo gratis, lo que pasa es que esa operación falla hasta el día siguiente, no
que llegue una factura. Lo gratis (docs de Cloudflare, diciembre de 2026):

    1 GB guardado · 100.000 lecturas al día · 1.000 escrituras al día
    1.000 borrados al día · 25 MiB por entrada
    Los contadores diarios vuelven a cero a las 00:00 UTC (19:00 en Ecuador).

Habla con la API de Cloudflare con un token que solo puede editar KV. La
conexión vive en privado/kv.json, fuera de git. La escribe el panel (Mensajes
de voz → Conectar con la web), y solo después de probar que puede escribir y
borrar en ese espacio:

    {"cuenta": "<Account ID>", "espacio": "<Namespace ID>", "token": "<API token>"}
"""

import hashlib
import json
import os
import re
import secrets
import urllib.error
import urllib.request
from urllib.parse import quote

from rutas import PRIVADO

CONFIG = PRIVADO / "kv.json"
API = "https://api.cloudflare.com/client/v4"

# Lo que da gratis el plan de Workers. El panel no deja pasar del TOPE: deja
# un margen para que nunca se roce el límite de verdad.
LIMITE = 1_000_000_000  # 1 GB
TOPE = 900_000_000  # 900 MB
MAX_ENTRADA = 25 * 1024 * 1024  # 25 MiB por mensaje

RE_ID_CLOUDFLARE = re.compile(r"^[0-9a-f]{32}$")
RE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,200}$")

# Un nombre que no puede ser el de un mensaje (los ids no llevan punto): así
# la prueba de conexión nunca pisa un sobre de verdad.
PRUEBA = "prueba.conexion"


class ErrorKV(Exception):
    """Un error que se le puede enseñar tal cual a quien usa el panel."""


# ==========================================================================
#  La conexión
# ==========================================================================


def leer_config():
    """La conexión guardada, o None si todavía no se conectó."""
    try:
        datos = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if all(datos.get(c) for c in ("cuenta", "espacio", "token")):
        return datos
    return None


def _limpiar(datos):
    config = {c: str(datos.get(c) or "").strip() for c in ("cuenta", "espacio", "token")}
    config["cuenta"] = config["cuenta"].lower()
    config["espacio"] = config["espacio"].lower()
    if not RE_ID_CLOUDFLARE.match(config["cuenta"]):
        raise ErrorKV("El Account ID son 32 letras y números (0-9, a-f). Está en Workers & Pages, a la derecha.")
    if not RE_ID_CLOUDFLARE.match(config["espacio"]):
        raise ErrorKV("El ID del espacio KV son 32 letras y números (0-9, a-f). Está en Workers KV, junto a su nombre.")
    if not RE_TOKEN.match(config["token"]):
        raise ErrorKV("Falta el token de la API, o se copió con espacios. Cópialo otra vez desde Cloudflare.")
    return config


def _pedir(config, metodo, nombre, valor=None, metadatos=None):
    base = os.environ.get("DG_KV_API") or API  # en las pruebas, un KV de mentira
    url = (f"{base}/accounts/{config['cuenta']}/storage/kv/namespaces/{config['espacio']}"
           f"/values/{quote(nombre, safe='')}")
    cabeceras = {"Authorization": f"Bearer {config['token']}"}
    cuerpo = None
    if valor is not None:
        # Valor y metadatos van juntos en un formulario multipart: es la
        # única forma de que el sobre lleve su huella (la ETag de la función).
        limite = "dg" + secrets.token_hex(12)
        partes = [
            f'--{limite}\r\nContent-Disposition: form-data; name="value"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode() + valor + b"\r\n",
            f'--{limite}\r\nContent-Disposition: form-data; name="metadata"\r\n\r\n'.encode()
            + json.dumps(metadatos or {}).encode() + b"\r\n",
            f"--{limite}--\r\n".encode(),
        ]
        cuerpo = b"".join(partes)
        cabeceras["Content-Type"] = f"multipart/form-data; boundary={limite}"
    peticion = urllib.request.Request(url, data=cuerpo, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(peticion, timeout=60) as respuesta:
            return respuesta.status
    except urllib.error.HTTPError as e:
        try:
            errores = json.loads(e.read().decode("utf-8", "replace")).get("errors") or []
        except ValueError:
            errores = []
        detalle = "; ".join(str(x.get("message", "")) for x in errores if isinstance(x, dict))
        if e.code in (401, 403):
            raise ErrorKV(
                "Cloudflare no aceptó el token. Revisa que lo copiaste entero y que tenga el permiso "
                "«Workers KV Storage: Edit» en esta cuenta."
            )
        if e.code == 404 or "namespace" in detalle.lower():
            raise ErrorKV("En esa cuenta no hay ningún espacio KV con ese ID. Revisa el Account ID y el ID del espacio.")
        if e.code == 429 or "limit" in detalle.lower():
            raise ErrorKV(
                "Se alcanzó el límite gratis de hoy en Cloudflare KV. No cobra nada: vuelve a intentarlo "
                "después de las 7 de la noche (00:00 UTC), cuando se reinicia."
            )
        raise ErrorKV(f"Cloudflare respondió con un error ({e.code}{': ' + detalle if detalle else ''}).")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErrorKV("No se pudo hablar con Cloudflare. Revisa la conexión a internet.")


def conectar(datos):
    """Prueba la conexión (escribe y borra una entrada de prueba) y, si va, la guarda."""
    config = _limpiar(datos)
    _pedir(config, "PUT", PRUEBA, b"DecoGarden", {"prueba": True})
    _pedir(config, "DELETE", PRUEBA)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporal = CONFIG.with_suffix(".tmp")
    temporal.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.replace(temporal, CONFIG)
    return True


def _config():
    config = leer_config()
    if not config:
        raise ErrorKV("Falta conectar el panel con la web (arriba, en esta misma pestaña).")
    return config


def huella(datos):
    """La huella del sobre: la ETag con la que el teléfono pregunta si cambió."""
    return hashlib.sha256(datos).hexdigest()[:20]


def subir(nombre, datos, metadatos=None):
    """Sube (o reemplaza) un sobre en el espacio KV, con su huella y lo que se añada."""
    if len(datos) > MAX_ENTRADA:
        raise ErrorKV("Este mensaje pesa más de 25 MB, lo máximo que guarda KV. Tendría que ser un audio más corto.")
    _pedir(_config(), "PUT", nombre, datos, {"huella": huella(datos), **(metadatos or {})})


def borrar(nombre):
    """Borra una entrada del espacio KV. Si no estaba, no pasa nada."""
    _pedir(_config(), "DELETE", nombre)


# La primera escucha de cada mensaje la anota functions/sobres/[id].js en una
# entrada «escuchado:<id>», con la fecha en sus metadatos. Una sola consulta
# de lista las trae todas (lo gratis da 1.000 listas al día).
PREFIJO_ESCUCHADO = "escuchado:"


def listar_escuchados():
    """{id del mensaje: fecha ISO en UTC de la primera escucha}."""
    config = _config()
    base = os.environ.get("DG_KV_API") or API
    url = f"{base}/accounts/{config['cuenta']}/storage/kv/namespaces/{config['espacio']}/keys"
    salida, cursor = {}, ""
    for _ in range(50):  # 50 páginas de 1.000: de sobra
        consulta = f"?prefix={quote(PREFIJO_ESCUCHADO)}&limit=1000" + (f"&cursor={quote(cursor)}" if cursor else "")
        peticion = urllib.request.Request(url + consulta, headers={"Authorization": f"Bearer {config['token']}"})
        try:
            with urllib.request.urlopen(peticion, timeout=30) as respuesta:
                datos = json.loads(respuesta.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise ErrorKV("No se pudo preguntar a Cloudflare qué mensajes se escucharon.")
        for entrada in datos.get("result") or []:
            nombre = entrada.get("name", "")
            fecha = (entrada.get("metadata") or {}).get("fecha")
            if nombre.startswith(PREFIJO_ESCUCHADO) and fecha:
                salida[nombre[len(PREFIJO_ESCUCHADO):]] = fecha
        cursor = (datos.get("result_info") or {}).get("cursor") or ""
        if not cursor:
            break
    return salida
