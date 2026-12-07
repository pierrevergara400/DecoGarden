#!/usr/bin/env python3
"""
Copia de seguridad cifrada de privado/.

privado/ no entra en git y vive solo en esta computadora: los audios de los
clientes, la llave de cada mensaje de voz, la conexión con Cloudflare, el
secreto de la guía y sus QR. Si el disco se muere, las tarjetas ya impresas
siguen funcionando (la llave va en el QR y el sobre está en Cloudflare), pero
ya no se podrían corregir, borrar ni volver a imprimir.

Esto mete todo privado/ en un solo archivo cifrado con una contraseña que solo
sabe el dueño (AES-256-GCM, la llave sale de la contraseña con scrypt). Sin la
contraseña el archivo es ruido: se puede guardar en un USB, en Google Drive o
mandárselo a uno mismo por correo.

    python scripts/respaldo.py                       hace el respaldo (pide la contraseña)
    python scripts/respaldo.py --restaurar ARCHIVO   lo abre en privado-restaurado/

El panel también lo hace: Mensajes de voz → Copia de seguridad.

**La contraseña no se puede recuperar.** Si se olvida, el respaldo no sirve.

Formato del archivo:

    MAGIA "DGR1" (4) | sal (16) | nonce (12) | AES-GCM( zip de privado/ )
    dato adicional autenticado: MAGIA + sal
"""

import argparse
import getpass
import io
import json
import os
import secrets
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from rutas import CERTIFICADO_MOVIL, PRIVADO, RAIZ

MAGIA = b"DGR1"
MINIMO = 10  # caracteres de la contraseña

# El certificado de prueba del móvil se rehace solo: no hace falta guardarlo.
FUERA = {CERTIFICADO_MOVIL}

ESTADO = PRIVADO / "respaldo.json"  # cuándo fue el último respaldo


class ErrorRespaldo(Exception):
    """Un error que se le puede enseñar tal cual a quien usa el panel."""


def _llave(contrasena, sal):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    # n=2**15: ~0,1 s y 32 MB por intento. Lento para quien quiera adivinar
    # la contraseña a fuerza bruta, instantáneo para el dueño.
    return Scrypt(salt=sal, length=32, n=2**15, r=8, p=1).derive(contrasena.encode("utf-8"))


def _archivos():
    for ruta in sorted(PRIVADO.rglob("*")):
        if not ruta.is_file() or ruta.suffix == ".tmp":
            continue
        if any(ruta.is_relative_to(f) for f in FUERA):
            continue
        yield ruta


def crear(contrasena):
    """Todo privado/ -> los bytes del respaldo cifrado, y cuántos archivos lleva."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if len(contrasena or "") < MINIMO:
        raise ErrorRespaldo(f"La contraseña tiene que tener al menos {MINIMO} caracteres.")
    if not PRIVADO.is_dir():
        raise ErrorRespaldo("No hay carpeta privado/ que respaldar.")

    zipeado = io.BytesIO()
    cuantos = 0
    # Los audios ya van comprimidos: ZIP_DEFLATED apenas les gana y tarda.
    with zipfile.ZipFile(zipeado, "w", zipfile.ZIP_STORED) as z:
        for ruta in _archivos():
            z.write(ruta, ruta.relative_to(PRIVADO).as_posix())
            cuantos += 1
    sal = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    cifrado = AESGCM(_llave(contrasena, sal)).encrypt(nonce, zipeado.getvalue(), MAGIA + sal)
    return MAGIA + sal + nonce + cifrado, cuantos


def anotar(cuantos, mensajes):
    """Guarda cuándo se hizo el último respaldo, para que el panel avise."""
    ESTADO.write_text(json.dumps({
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "archivos": cuantos,
        "mensajes": sorted(mensajes),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def estado(mensajes_ahora):
    """Para el panel: cuándo fue el último respaldo y qué mensajes no tiene."""
    try:
        datos = json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"fecha": None, "sinRespaldo": len(mensajes_ahora)}
    faltan = set(mensajes_ahora) - set(datos.get("mensajes", []))
    return {"fecha": datos.get("fecha"), "sinRespaldo": len(faltan)}


def nombre_de_archivo():
    return f"respaldo-decogarden-{datetime.now():%Y-%m-%d}.dgr"


def abrir(datos, contrasena, destino):
    """El respaldo cifrado -> sus archivos, en destino/ (que tiene que estar vacía)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if datos[:4] != MAGIA or len(datos) < 4 + 16 + 12 + 16:
        raise ErrorRespaldo("Ese archivo no es un respaldo de DecoGarden.")
    sal, nonce, cifrado = datos[4:20], datos[20:32], datos[32:]
    try:
        zipeado = AESGCM(_llave(contrasena, sal)).decrypt(nonce, cifrado, MAGIA + sal)
    except InvalidTag:
        raise ErrorRespaldo("La contraseña no es la de este respaldo (o el archivo está dañado).")
    if destino.exists() and any(destino.iterdir()):
        raise ErrorRespaldo(f"{destino} ya tiene archivos: elige una carpeta vacía.")
    destino.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zipeado)) as z:
        for nombre in z.namelist():
            final = (destino / nombre).resolve()
            if not final.is_relative_to(destino.resolve()):
                raise ErrorRespaldo("El respaldo trae una ruta rara: no se abre.")
            final.parent.mkdir(parents=True, exist_ok=True)
            final.write_bytes(z.read(nombre))
        return len(z.namelist())


def _mensajes_actuales():
    carpeta = PRIVADO / "mensajes"
    return [p.name for p in carpeta.iterdir() if p.is_dir()] if carpeta.is_dir() else []


def main():
    ap = argparse.ArgumentParser(description="Copia de seguridad cifrada de privado/.")
    ap.add_argument("--restaurar", metavar="ARCHIVO", help="abre un respaldo en privado-restaurado/")
    ap.add_argument("--destino", help="carpeta donde guardar el respaldo (por defecto, la del proyecto)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    try:
        if args.restaurar:
            datos = Path(args.restaurar).read_bytes()
            contrasena = getpass.getpass("Contraseña del respaldo: ")
            destino = RAIZ / "privado-restaurado"
            cuantos = abrir(datos, contrasena, destino)
            print(f"\n  {cuantos} archivos en {destino}")
            print("  Revísalos y, si está todo, cámbiale el nombre a la carpeta: privado/")
            return

        contrasena = getpass.getpass(f"Contraseña para el respaldo (mínimo {MINIMO} caracteres): ")
        if getpass.getpass("Repítela: ") != contrasena:
            sys.exit("  !! Las dos contraseñas no son iguales.")
        datos, cuantos = crear(contrasena)
        carpeta = Path(args.destino) if args.destino else RAIZ
        salida = carpeta / nombre_de_archivo()
        salida.write_bytes(datos)
        anotar(cuantos, _mensajes_actuales())
        print(f"\n  {cuantos} archivos, {len(datos) / 1e6:.1f} MB, en {salida}")
        print("  Guárdalo fuera de esta computadora (USB, Google Drive) y no olvides la contraseña.")
    except ErrorRespaldo as e:
        sys.exit(f"  !! {e}")


if __name__ == "__main__":
    main()
