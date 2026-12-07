#!/usr/bin/env python3
"""
Mensajes de voz para las tarjetas de regalo.

El cliente te manda una nota de voz por WhatsApp, tú la subes en /admin y esto:

  1. La deja con el volumen parejo y en AAC (.m4a), que suena en cualquier
     teléfono. El .opus de WhatsApp no lo abren todos los iPhone.
  2. La transcribe en esta máquina con Whisper, con el segundo exacto en que se
     dice cada palabra. Nada del mensaje sale de tu computadora para eso.
  3. Cuando corriges el texto (los nombres propios, casi siempre), reparte los
     tiempos entre las palabras corregidas para que el resaltado siga al audio.
  4. Mete audio, texto y nombres en un «sobre» cifrado con AES-GCM y una llave
     al azar que es solo de ese mensaje.
  5. Genera el QR que va impreso en la tarjeta.

La llave viaja dentro del QR, después del # del enlace:

    https://decogarden.pages.dev/m/<id>#<llave>

Esa parte del enlace el navegador no se la manda nunca a ningún servidor: ni
Cloudflare, ni GitHub, ni nadie la ve. En internet solo hay sobres ilegibles, y
quien tiene la tarjeta tiene la llave. Es el mismo principio que la guía de
cuidado, con una diferencia: aquí la llave es al azar y de 128 bits, así que no
hace falta derivarla de un código con PBKDF2, y el teléfono la usa directa.

Todo lo de cada mensaje vive en privado/mensajes/<id>/, fuera de git:

    original.*      el audio tal como llegó
    audio.m4a       el audio normalizado: el que va dentro del sobre
    mensaje.json    el texto, los tiempos, los nombres y LA LLAVE
    sobre.bin       lo único que se sube a internet
    qr.png          el QR solo, en alta resolución
    tarjeta-qr.png  el QR con su texto, listo para imprimir (300 ppp)

Desde la terminal, sin el panel:

    python scripts/mensajes.py nota.ogg --de Mariana --para Rosa
    python scripts/mensajes.py --lista
    python scripts/mensajes.py --tarjetas   (rehace las tarjetas, mismo QR)
"""

import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import secrets
import shutil
import struct
import subprocess
import sys
import threading
import time
import unicodedata
from array import array
from datetime import datetime
from pathlib import Path

from rutas import MENSAJES, SITIO

# --- El sobre -------------------------------------------------------------
# Si cambias algo de esto, cámbialo también en public/assets/js/mensaje.js.
#
#   MAGIA (4) | IV (12) | AES-GCM( largo del JSON (4) | JSON | audio )
#
# El dato adicional autenticado (AAD) es MAGIA + id: un sobre solo abre en
# su propia dirección. Sin eso, alguien con acceso al almacén podría cambiar
# un sobre de sitio y el navegador lo abriría como si fuera otro mensaje.
MAGIA = b"DGV1"

# 12 bytes al azar: 96 bits, imposible de adivinar o de recorrer.
RE_ID = re.compile(r"^[A-Za-z0-9_-]{16}$")

# Whisper large-v3-turbo convertido para faster-whisper: casi la calidad de
# large-v3 al doble de velocidad. Sin tarjeta gráfica, int8 es lo más rápido.
MODELO = os.environ.get("DG_WHISPER_MODELO", "mobiuslabsgmbh/faster-whisper-large-v3-turbo")
DISPOSITIVO = os.environ.get("DG_WHISPER_DISPOSITIVO", "cpu")
PRECISION = os.environ.get("DG_WHISPER_PRECISION", "int8")

# Una frase con su puntuación: Whisper imita el estilo de lo que «oyó antes»,
# y sin esto a veces entrega el texto de corrido, sin comas ni signos. Tiene
# que ser corta y sin contenido: con «Te mando este mensaje con cariño», un
# «Te mando este bonsái» mal pronunciado salía como «Te mando este mensaje».
PISTA = "Hola, ¿cómo estás?"

# Lo que Whisper escribe de una forma y la marca de otra.
ORTOGRAFIA = {"bonsai": "bonsái", "bonsais": "bonsáis", "decogarden": "DecoGarden"}

# Por debajo de esta confianza, el panel marca la palabra para que la revises.
DUDA = 0.55

# Barras de la forma del sonido que dibuja la página.
BARRAS = 64

# Cuánto conviene que dure un mensaje. Hasta 1 minuto es lo ideal: se escucha
# entero, el texto cabe en una pantalla y ocupa ~0,33 MB en la web. Pasados
# 2 minutos el panel lo marca como largo (pesa más y se lee peor en el
# teléfono). Más de 10 minutos no se acepta: tardaría otros tantos en
# transcribirse y ya no es un mensaje de tarjeta.
DURACION_LARGA = 120
DURACION_MAXIMA = 600

# Formatos que acepta la subida. WhatsApp manda .opus/.ogg; el iPhone, .m4a.
EXTENSIONES = {".ogg", ".opus", ".oga", ".m4a", ".mp3", ".wav", ".aac", ".mp4", ".webm", ".amr", ".3gp", ".flac"}


class ErrorMensaje(Exception):
    """Un error que se le puede enseñar tal cual a quien usa el panel."""


# ==========================================================================
#  Identificadores, llaves y carpetas
# ==========================================================================


def b64url(datos):
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode("ascii")


def de_b64url(texto):
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def carpeta(mid):
    if not RE_ID.match(mid or ""):
        raise ErrorMensaje("Ese identificador de mensaje no es válido")
    return MENSAJES / mid


def enlace(m):
    """La URL que va en el QR. La llave, después del #, nunca sale del teléfono."""
    return f"{SITIO.rstrip('/')}/m/{m['id']}#{m['llave']}"


def leer(mid):
    ruta = carpeta(mid) / "mensaje.json"
    if not ruta.is_file():
        raise ErrorMensaje("Ese mensaje no existe")
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar(m):
    ruta = carpeta(m["id"]) / "mensaje.json"
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporal, ruta)


def ruta_sobre(mid):
    """El sobre cifrado de un mensaje, o None. Es lo que sirve /sobres/<id>."""
    if not RE_ID.match(mid or ""):
        return None
    ruta = MENSAJES / mid / "sobre.bin"
    return ruta if ruta.is_file() else None


# ==========================================================================
#  Audio
# ==========================================================================


def ffmpeg():
    """El ffmpeg que trae imageio-ffmpeg, o el del sistema si lo hay."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        encontrado = shutil.which("ffmpeg")
        if encontrado:
            return encontrado
    raise ErrorMensaje(
        "Falta ffmpeg para convertir el audio. Instálalo con: python -m pip install imageio-ffmpeg"
    )


def _correr(argumentos):
    proceso = subprocess.run(
        argumentos, capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proceso.returncode != 0:
        # El detalle de ffmpeg va a la consola del servidor; al panel, algo
        # que se entienda sin saber qué es un códec.
        detalle = proceso.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        print("  ! ffmpeg:", " ".join(detalle), file=sys.stderr)
        raise ErrorMensaje(
            "No se pudo leer el audio. Puede que el archivo esté dañado o no sea una nota de voz: "
            "vuelve a descargarlo de WhatsApp y súbelo otra vez."
        )
    return proceso.stdout


def normalizar_audio(origen, destino):
    """Cualquier nota de voz -> AAC mono a 40 kbps y 24 kHz, con el volumen parejo.

    Por qué 40 kbps: WhatsApp manda las notas de voz en Opus a unos 20 kbps.
    Volver a guardarlas a 64 kbps (lo de antes) las hacía 3 veces más pesadas
    sin sonar mejor: la calidad que no trae el original no aparece. AAC a
    40 kbps y 24 kHz guarda todo lo que hay en una voz (hasta 12 kHz) y pesa
    ~0,33 MB por minuto, un 38 % menos. Es lo que más rinde lo gratis de
    Cloudflare KV (ver kv.py). Sigue siendo AAC porque es lo que abren todos
    los teléfonos: el Opus de WhatsApp no lo abren los iPhone viejos.

    loudnorm lleva la voz a -16 LUFS, lo que recomiendan para escuchar en el
    teléfono: una nota grabada lejos del micrófono suena igual de presente que
    una grabada pegada a la boca. El filtro de graves quita el retumbe del
    viento y de las manos. +faststart pone el índice al principio del archivo
    para que empiece a sonar sin tener que leerlo entero.
    """
    _correr([
        ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(origen),
        "-vn", "-ac", "1",
        "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar", "24000", "-c:a", "aac", "-b:a", "40k", "-movflags", "+faststart",
        str(destino),
    ])


def forma_del_sonido(ruta, barras=BARRAS):
    """(duración en segundos, [altura de cada barra entre 0 y 1]).

    Se calcula aquí y viaja dentro del sobre, así la página dibuja la onda sin
    tener que decodificar el audio entero en el teléfono.
    """
    tasa = 8000
    crudo = _correr([
        ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(ruta),
        "-ac", "1", "-ar", str(tasa), "-f", "s16le", "-",
    ])
    muestras = array("h")
    muestras.frombytes(crudo[: len(crudo) // 2 * 2])
    if sys.byteorder == "big":
        muestras.byteswap()
    duracion = len(muestras) / tasa
    if not muestras:
        return 0.0, [0.0] * barras

    trozo = max(1, len(muestras) // barras)
    picos = []
    for i in range(barras):
        parte = muestras[i * trozo:(i + 1) * trozo]
        if not parte:
            picos.append(0.0)
            continue
        # La media de la energía, no el pico: un golpe suelto no debe
        # dibujar una barra gigante en medio de una frase en voz baja.
        energia = (sum(x * x for x in parte[::4]) / len(parte[::4])) ** 0.5
        picos.append(energia)
    techo = max(picos) or 1.0
    return round(duracion, 2), [round(min(1.0, (p / techo) ** 0.7), 3) for p in picos]


# ==========================================================================
#  Transcripción (en esta máquina)
# ==========================================================================

_modelo = None
_cerrojo = threading.Lock()


def estado_motor():
    """¿Puede transcribir esta máquina? Para que el panel lo diga antes de subir."""
    import importlib.util

    if importlib.util.find_spec("faster_whisper") is None:
        return {
            "listo": False,
            "detalle": "Falta instalar Whisper: python -m pip install faster-whisper",
        }
    try:
        from huggingface_hub import snapshot_download

        snapshot_download(MODELO, local_files_only=True)
    except Exception:
        return {
            "listo": False,
            "detalle": "Whisper está instalado pero falta el modelo. La primera transcripción lo descarga (~1,6 GB).",
        }
    return {"listo": True, "detalle": f"Whisper large-v3-turbo en esta máquina ({DISPOSITIVO})"}


def _cargar_modelo():
    global _modelo
    if _modelo is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise ErrorMensaje("Falta instalar Whisper: python -m pip install faster-whisper")
        _modelo = WhisperModel(MODELO, device=DISPOSITIVO, compute_type=PRECISION)
    return _modelo


def transcribir(ruta):
    """El audio -> (texto, [[palabra, inicio, fin, confianza], ...]).

    word_timestamps saca el tiempo de cada palabra de la atención del propio
    modelo: sobra para resaltar palabra por palabra (se desvía unas décimas
    de segundo, menos de lo que el ojo nota). vad_filter salta los silencios,
    que es donde Whisper tiende a inventarse frases.
    """
    # El audio se le pasa ya decodificado a 16 kHz, que es lo que Whisper
    # usa por dentro. Abrirlo él mismo pasa por PyAV, y la versión 19 de PyAV
    # rompe faster-whisper 1.2 (`metadata_errors`); ffmpeg ya lo tenemos.
    import numpy

    crudo = _correr([
        ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(ruta),
        "-ac", "1", "-ar", "16000", "-f", "f32le", "-",
    ])
    senal = numpy.frombuffer(crudo[: len(crudo) // 4 * 4], dtype="<f4").copy()

    with _cerrojo:  # un modelo de 1,6 GB, una transcripción a la vez
        modelo = _cargar_modelo()
        segmentos, _info = modelo.transcribe(
            senal, language="es", task="transcribe", beam_size=5,
            word_timestamps=True, vad_filter=True, initial_prompt=PISTA,
            condition_on_previous_text=False,
        )
        palabras = []
        for segmento in segmentos:
            for p in segmento.words or []:
                texto = _ortografia(p.word.strip())
                if texto:
                    palabras.append([texto, round(float(p.start), 2), round(float(p.end), 2),
                                     round(float(p.probability), 2)])
    return " ".join(p[0] for p in palabras), palabras


def _ortografia(palabra):
    """«bonsai,» -> «bonsái,»: cambia la palabra y respeta sus signos."""
    m = re.match(r"^(\W*)(\w+)(\W*)$", palabra)
    if not m or m.group(2).lower() not in ORTOGRAFIA:
        return palabra
    nueva = ORTOGRAFIA[m.group(2).lower()]
    if m.group(2)[0].isupper() and nueva[0].islower():
        nueva = nueva[0].upper() + nueva[1:]
    return m.group(1) + nueva + m.group(3)


# ==========================================================================
#  Corrección: el texto nuevo hereda los tiempos del de Whisper
# ==========================================================================


def _clave(palabra):
    """La palabra sin tildes, mayúsculas ni signos: lo que se compara."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", palabra.lower()) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^\w]", "", sin_tildes)


def _repartir(tokens, inicio, fin):
    """Reparte [inicio, fin] entre los tokens, a proporción de sus letras."""
    if fin - inicio < 0.08 * len(tokens):
        fin = inicio + 0.08 * len(tokens)
    pesos = [max(1, len(_clave(t))) for t in tokens]
    total = sum(pesos)
    salida, cursor = [], inicio
    for token, peso in zip(tokens, pesos):
        tramo = (fin - inicio) * peso / total
        salida.append([token, round(cursor, 2), round(cursor + tramo, 2)])
        cursor += tramo
    return salida


def _emparejar(tokens, originales):
    """Un trozo cambiado: cada palabra nueva busca su pareja entre las viejas.

    «cumpleños Te mando este mensaje» -> «cumpleaños»: sin esto, la palabra
    corregida heredaba el hueco de las cinco y se quedaba resaltada tres
    segundos. Cada token nuevo se queda con el tiempo de la vieja que más se le
    parece (en orden, sin volver atrás); los que no se parecen a ninguna se
    reparten el hueco entre sus vecinas.
    """
    inicio, fin = originales[0][1], originales[-1][2]
    pareja = [None] * len(tokens)
    desde = 0
    for j, token in enumerate(tokens):
        mejor, parecido = None, 0.6
        for i in range(desde, len(originales)):
            r = difflib.SequenceMatcher(None, _clave(token), _clave(originales[i][0])).ratio()
            if r > parecido:
                mejor, parecido = i, r
        if mejor is not None:
            pareja[j] = mejor
            desde = mejor + 1

    salida, j = [], 0
    while j < len(tokens):
        if pareja[j] is not None:
            o = originales[pareja[j]]
            salida.append([tokens[j], o[1], o[2]])
            j += 1
            continue
        k = j
        while k < len(tokens) and pareja[k] is None:
            k += 1
        desde_t = salida[-1][2] if salida else inicio
        hasta_t = originales[pareja[k]][1] if k < len(tokens) else fin
        salida += _repartir(tokens[j:k], desde_t, max(desde_t, hasta_t))
        j = k
    return salida


def alinear(originales, texto, duracion):
    """Las palabras del texto corregido, cada una con su inicio y su fin.

    Se comparan las dos listas de palabras (la de Whisper y la tuya) como hace
    un «comparar documentos»: las que no cambiaron conservan su tiempo exacto;
    las cambiadas ocupan el hueco de las que reemplazan; las añadidas se meten
    en el silencio entre sus vecinas. Así corregir «Rosy» por «Rossy» o añadir
    una coma no estropea el resaltado.
    """
    tokens = texto.split()
    if not tokens:
        return []
    if not originales:
        return _repartir(tokens, 0.0, max(duracion, 0.1))

    a = [_clave(p[0]) for p in originales]
    b = [_clave(t) for t in tokens]
    salida = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                p = originales[i1 + k]
                salida.append([tokens[j1 + k], p[1], p[2]])
        elif op == "replace":
            salida += _emparejar(tokens[j1:j2], originales[i1:i2])
        elif op == "insert":
            antes = originales[i1 - 1][2] if i1 > 0 else 0.0
            despues = originales[i1][1] if i1 < len(originales) else max(duracion, antes)
            salida += _repartir(tokens[j1:j2], antes, despues)
        # "delete": la palabra ya no está en tu texto, y su tiempo queda libre

    # Que ninguna empiece antes de que acabe la anterior empezó.
    for anterior, actual in zip(salida, salida[1:]):
        if actual[1] < anterior[1]:
            actual[1] = anterior[1]
        if actual[2] < actual[1]:
            actual[2] = actual[1]
    return salida


# ==========================================================================
#  El sobre cifrado
# ==========================================================================


def contenido_del_sobre(m):
    """Lo que ve la página al abrir el sobre. Ni la llave ni el original."""
    return {
        "v": 1,
        "de": m.get("de", ""),
        "para": m.get("para", ""),
        "texto": m.get("texto", ""),
        "palabras": [[p[0], p[1], p[2]] for p in m.get("palabras", [])],
        "duracion": m.get("duracion", 0),
        "picos": m.get("picos", []),
        "tipo": "audio/mp4",
        "fecha": m.get("creado", "")[:10],
    }


def sellar(m):
    """Escribe sobre.bin: lo único de un mensaje que llega a internet."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise ErrorMensaje("Falta la librería de cifrado: python -m pip install cryptography")

    base = carpeta(m["id"])
    audio = (base / "audio.m4a").read_bytes()
    datos = json.dumps(contenido_del_sobre(m), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    claro = struct.pack(">I", len(datos)) + datos + audio
    iv = secrets.token_bytes(12)
    cifrado = AESGCM(de_b64url(m["llave"])).encrypt(iv, claro, MAGIA + m["id"].encode("ascii"))
    (base / "sobre.bin").write_bytes(MAGIA + iv + cifrado)


# ==========================================================================
#  QR
# ==========================================================================


def qr_png(url, lado=600):
    """Un QR suelto, en PNG, para enseñarlo en pantalla (el de prueba del móvil)."""
    import io

    try:
        import generar_qr as gq
    except (ImportError, SystemExit):
        raise ErrorMensaje("Faltan librerías para el QR: python -m pip install qrcode pillow")
    salida = io.BytesIO()
    gq.hacer_qr(url, lado).save(salida, format="PNG")
    return salida.getvalue()


def _remuestrear(valores, n):
    """Reduce la forma del sonido a n barras, quedándose con el pico de cada tramo."""
    if len(valores) <= n:
        return list(valores)
    paso = len(valores) / n
    salida = []
    for i in range(n):
        desde = int(i * paso)
        hasta = max(desde + 1, int((i + 1) * paso))
        salida.append(max(valores[desde:hasta]))
    return salida


def _mezcla(a, b, t):
    """Un color entre a (t=0) y b (t=1): un verde más suave sin inventar colores."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def nota_de_voz(picos, duracion, ancho, alto=58, escala=4):
    """La tira de la tarjeta: play, la forma de ESTA voz y lo que dura.

    Se ve como una nota de voz del chat, así que se entiende de un vistazo que
    ahí hay un audio, antes de escanear nada. Y como la forma sale de la voz de
    quien regaló, no hay dos tarjetas iguales.

    Se dibuja a 4 veces su tamaño y se reduce: PIL no suaviza los bordes, y sin
    esto las barras y el círculo saldrían dentados en la impresión.
    """
    from PIL import Image, ImageDraw

    import generar_qr as gq

    W, H = ancho * escala, alto * escala
    tira = Image.new("RGB", (W, H), gq.PAPEL)
    d = ImageDraw.Draw(tira)

    # El botón de play: un círculo verde con el triángulo en papel.
    d.ellipse([0, 0, H - 1, H - 1], fill=gq.VERDE)
    lado = H * 0.34
    cx, cy = H / 2 + lado * 0.12, H / 2
    d.polygon(
        [(cx - lado * 0.45, cy - lado * 0.55), (cx - lado * 0.45, cy + lado * 0.55), (cx + lado * 0.6, cy)],
        fill=gq.PAPEL,
    )

    # Lo que dura, a la derecha, como en el chat.
    segundos = max(1, round(duracion or 0))
    texto = f"{segundos // 60}:{segundos % 60:02d}"
    f = gq.fuente(24 * escala)
    caja = d.textbbox((0, 0), texto, font=f)
    ancho_texto, alto_texto = caja[2] - caja[0], caja[3] - caja[1]
    d.text((W - ancho_texto - caja[0], (H - alto_texto) / 2 - caja[1]), texto, font=f, fill=gq.GRIS)

    # La forma de la voz, en medio: una barra cada ~11 px de la tarjeta.
    x0 = H + 20 * escala
    x1 = W - ancho_texto - 20 * escala
    barras = _remuestrear(picos, max(12, int((x1 - x0) / (11 * escala))))
    paso = (x1 - x0) / len(barras)
    grueso = paso * 0.48
    tinta = _mezcla(gq.VERDE, gq.PAPEL, 0.18)
    for i, h in enumerate(barras):
        alto_barra = max(0.14, min(1.0, h)) * H * 0.86
        bx = x0 + i * paso + (paso - grueso) / 2
        by = (H - alto_barra) / 2
        d.rounded_rectangle([bx, by, bx + grueso, by + alto_barra], radius=int(grueso / 2), fill=tinta)

    return tira.resize((ancho, alto), Image.LANCZOS)


def generar_qr(m):
    """qr.png (el QR solo) y tarjeta-qr.png (el QR con su texto, a 300 ppp).

    Reutiliza el QR de la guía de cuidado: tinta verde de la marca sobre
    papel, con corrección de errores alta. Una tarjeta pasa por muchas manos
    y un doblez no debería dejarla muda.
    """
    try:
        from PIL import Image, ImageDraw

        import generar_qr as gq
    except (ImportError, SystemExit):
        raise ErrorMensaje("Faltan librerías para el QR: python -m pip install qrcode pillow")

    base = carpeta(m["id"])
    url = enlace(m)
    gq.hacer_qr(url, 1200).save(base / "qr.png", dpi=(300, 300))

    # La tarjeta: 760 × 932 px a 300 ppp son 6,4 × 7,9 cm. Cabe en la esquina
    # de una tarjeta de regalo o se pega dentro, como la etiqueta de la guía.
    # La medida no cambia aunque lleve la nota de voz: el QR es un poco más
    # pequeño (5 cm de lado), que sigue siendo de sobra para cualquier cámara.
    ancho, alto = 760, 932
    lado = 600
    izquierda = (ancho - lado) // 2
    f_marca = gq.fuente(21, negrita=True)
    f_titulo = gq.fuente(42, negrita=True)
    f_texto = gq.fuente(24)

    lienzo = Image.new("RGB", (ancho, alto), gq.PAPEL)
    d = ImageDraw.Draw(lienzo)
    y = gq.centrar(d, 50, "D E C O G A R D E N", f_marca, gq.GRIS, ancho) + 22
    y = gq.centrar(d, y, "Tienes un mensaje de voz", f_titulo, gq.VERDE, ancho) + 32

    qr = gq.hacer_qr(url, lado)
    if m.get("picos"):
        # La tira va justo del borde izquierdo al derecho de los cuadros del
        # QR, no del margen blanco que lo rodea: así se leen como una pieza.
        tinta_qr = qr.convert("L").point(lambda v: 255 if v < 128 else 0).getbbox() or (0, 0, lado, lado)
        tira = nota_de_voz(m["picos"], m.get("duracion", 0), tinta_qr[2] - tinta_qr[0])
        lienzo.paste(tira, (izquierda + tinta_qr[0], y))
        y += tira.height + 20
    else:
        y += 78  # un mensaje sin forma del sonido conserva la misma composición

    lienzo.paste(qr, (izquierda, y))
    y += lado + 18
    gq.centrar(d, y, "Escanéalo con la cámara de tu teléfono", f_texto, gq.GRIS, ancho)
    d.rounded_rectangle([(6, 6), (ancho - 7, alto - 7)], radius=28, outline=gq.VERDE, width=2)
    lienzo.save(base / "tarjeta-qr.png", dpi=(300, 300))


# ==========================================================================
#  Lo que usa el panel
# ==========================================================================


def resumen(m):
    """Lo que el panel necesita de un mensaje para pintarlo."""
    dudas = sum(1 for p in m.get("whisper", []) if len(p) > 3 and p[3] < DUDA)
    sobre = MENSAJES / m["id"] / "sobre.bin"
    return {
        "id": m["id"],
        "de": m.get("de", ""),
        "para": m.get("para", ""),
        "texto": m.get("texto", ""),
        "whisper": m.get("whisper", []),
        "corregido": m.get("corregido", False),
        "duracion": m.get("duracion", 0),
        "creado": m.get("creado", ""),
        "dudas": dudas,
        "segundosTranscribiendo": m.get("segundosTranscribiendo"),
        "pesoSobre": sobre.stat().st_size if sobre.is_file() else 0,
        "enlace": enlace(m),
        # Lo que se abre en este mismo servidor, para probar sin publicar.
        "ruta": f"/m/{m['id']}#{m['llave']}",
        "subido": m.get("subido"),
        # La web tiene una versión anterior: falló la subida de una corrección.
        "desactualizado": bool(m.get("desactualizado")),
        "largo": m.get("duracion", 0) > DURACION_LARGA,
        # El WhatsApp de quien regala: solo vive aquí, no va en el sobre.
        "whatsapp": m.get("whatsapp", ""),
        # Cuándo lo escuchó por primera vez quien lo recibió (UTC, ISO), o None.
        "escuchado": m.get("escuchado"),
    }


def listar():
    if not MENSAJES.is_dir():
        return []
    todos = []
    for sub in MENSAJES.iterdir():
        if sub.is_dir() and RE_ID.match(sub.name) and (sub / "mensaje.json").is_file():
            try:
                todos.append(json.loads((sub / "mensaje.json").read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
    _anotar_escuchas(todos)
    return sorted((resumen(m) for m in todos), key=lambda m: m["creado"], reverse=True)


# Cuándo se preguntó por última vez a Cloudflare quién escuchó qué. El panel
# recarga la lista a menudo; con esto, como mucho una consulta cada 2 minutos.
_ultima_consulta = 0.0
ESPERA_CONSULTA = 120


def _anotar_escuchas(todos):
    """Trae de Cloudflare las primeras escuchas y las guarda en cada mensaje.

    Solo pregunta si hay algún mensaje subido que todavía no conste como
    escuchado. Una vez anotada, la fecha ya no cambia ni se vuelve a pedir.
    Si Cloudflare no contesta, la lista se pinta igual, sin las novedades.
    """
    global _ultima_consulta
    import kv

    pendientes = [m for m in todos if m.get("subido") and not m.get("escuchado")]
    if not pendientes or not kv.leer_config() or time.monotonic() - _ultima_consulta < ESPERA_CONSULTA:
        return
    _ultima_consulta = time.monotonic()
    try:
        escuchas = kv.listar_escuchados()
    except kv.ErrorKV as e:
        print(f"  ! escuchas: {e}", file=sys.stderr)
        return
    for m in pendientes:
        if m["id"] in escuchas:
            m["escuchado"] = escuchas[m["id"]]
            guardar(m)


def comprobante(m):
    """La prueba de que quien avisa «lo escuché» tiene la llave del QR.

    La página la calcula igual (assets/js/mensaje.js) y la manda al empezar a
    sonar; functions/sobres/[id].js la compara con la que se subió en los
    metadatos del sobre. Sin la llave no se puede calcular, así que nadie sin
    la tarjeta puede marcar un mensaje como escuchado. Si cambias esto,
    cambia los dos lados.
    """
    prefijo = f"DGV1-escuchado:{m['id']}:".encode("ascii")
    return b64url(hashlib.sha256(prefijo + de_b64url(m["llave"])).digest())[:22]


def _whatsapp(texto):
    """Un WhatsApp con código de país, solo dígitos (593…), o vacío."""
    digitos = re.sub(r"\D", "", str(texto or ""))
    if digitos.startswith("0") and len(digitos) == 10:
        digitos = "593" + digitos[1:]  # 0991234567 -> 593991234567
    if digitos and not 10 <= len(digitos) <= 15:
        raise ErrorMensaje("El WhatsApp tiene que llevar el código del país, por ejemplo 593991234567.")
    return digitos


def _nombre(texto):
    """Un nombre de quien manda o recibe: una línea, sin espacios de más."""
    return re.sub(r"\s+", " ", str(texto or "")).strip()[:60]


def crear(nombre_archivo, datos, de="", para="", whatsapp=""):
    """Un audio recién llegado -> un mensaje transcrito, sellado y con su QR."""
    extension = Path(nombre_archivo or "").suffix.lower()
    if extension not in EXTENSIONES:
        raise ErrorMensaje(
            f"No reconozco el formato «{extension or 'sin extensión'}». "
            "Sube la nota de voz tal como la guarda WhatsApp (.opus u .ogg) o un .m4a/.mp3."
        )
    if len(datos) < 1000:
        raise ErrorMensaje("Ese archivo está vacío o no es un audio")
    whatsapp = _whatsapp(whatsapp)

    mid = b64url(secrets.token_bytes(12))
    base = MENSAJES / mid
    base.mkdir(parents=True)
    try:
        original = base / f"original{extension}"
        original.write_bytes(datos)
        normalizar_audio(original, base / "audio.m4a")
        duracion, picos = forma_del_sonido(base / "audio.m4a")
        if duracion < 0.5:
            raise ErrorMensaje("El audio dura menos de medio segundo")
        if duracion > DURACION_MAXIMA:
            raise ErrorMensaje(
                f"El audio dura {int(duracion // 60)} minutos: el máximo es {DURACION_MAXIMA // 60}. "
                "Pídele al cliente una versión más corta (lo ideal es hasta 1 minuto)."
            )

        reloj = time.monotonic()
        texto, palabras = transcribir(base / "audio.m4a")
        segundos = round(time.monotonic() - reloj, 1)

        m = {
            "id": mid,
            # La llave: 128 bits al azar. Sin ella el sobre es ruido. Vive
            # solo aquí y en el QR, y por eso privado/ no entra nunca en git.
            "llave": b64url(secrets.token_bytes(16)),
            "creado": datetime.now().isoformat(timespec="seconds"),
            "archivo": Path(nombre_archivo).name,
            "de": _nombre(de),
            "para": _nombre(para),
            "whatsapp": whatsapp,
            "texto": texto,
            "whisper": palabras,  # lo que entendió Whisper, intacto
            "palabras": [p[:3] for p in palabras],  # lo que se resalta
            "corregido": False,
            "duracion": duracion,
            "picos": picos,
            "segundosTranscribiendo": segundos,
            "subido": None,
        }
        guardar(m)
        sellar(m)
        generar_qr(m)
        return resumen(m)
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)  # nada a medias en privado/
        raise


def actualizar(mid, cambios):
    """Tu corrección del texto o de los nombres. Rehace el sobre; el QR no cambia."""
    m = leer(mid)
    antes = contenido_del_sobre(m)
    if "de" in cambios:
        m["de"] = _nombre(cambios["de"])
    if "para" in cambios:
        m["para"] = _nombre(cambios["para"])
    if "whatsapp" in cambios:
        m["whatsapp"] = _whatsapp(cambios["whatsapp"])
    if "texto" in cambios:
        texto = re.sub(r"\s+", " ", str(cambios["texto"] or "")).strip()
        if not texto:
            raise ErrorMensaje("El texto no puede quedar vacío")
        if len(texto) > 5000:
            raise ErrorMensaje("El texto es demasiado largo")
        m["texto"] = texto
        m["palabras"] = alinear(m.get("whisper", []), texto, m.get("duracion", 0))
        m["corregido"] = texto != " ".join(p[0] for p in m.get("whisper", []))
    guardar(m)
    aviso = None
    if contenido_del_sobre(m) == antes:
        # Solo cambió algo que no va en el sobre (el WhatsApp de quien regala):
        # ni se vuelve a cifrar ni se gasta una subida.
        return resumen(m)
    sellar(m)
    if m.get("subido"):
        # Ya estaba en la web: la corrección se sube sola, para que quien
        # escanee la tarjeta vea el texto bueno. Si no se puede, la web sigue
        # con la versión anterior y el panel lo dice, para subirla a mano.
        import kv

        try:
            kv.subir(mid, (carpeta(mid) / "sobre.bin").read_bytes(), {"comprobante": comprobante(m)})
            m["subido"] = datetime.now().isoformat(timespec="seconds")
            m.pop("desactualizado", None)
        except kv.ErrorKV as e:
            m["desactualizado"] = True
            aviso = f"Guardado aquí, pero la web sigue con la versión anterior: {e}"
        guardar(m)
    salida = resumen(m)
    if aviso:
        salida["aviso"] = aviso
    return salida


def uso_en_la_web(excepto=None):
    """Cuánto ocupan en KV los sobres subidos, en bytes (sin contar `excepto`)."""
    total = 0
    if not MENSAJES.is_dir():
        return 0
    for sub in MENSAJES.iterdir():
        if sub.name == excepto or not (sub / "mensaje.json").is_file():
            continue
        try:
            if json.loads((sub / "mensaje.json").read_text(encoding="utf-8")).get("subido"):
                total += (sub / "sobre.bin").stat().st_size
        except (OSError, ValueError):
            continue
    return total


def estado_web():
    """Para el panel: si hay conexión con la web y cuánto de lo gratis se usa."""
    import kv

    return {
        "conectado": bool(kv.leer_config()),
        "usado": uso_en_la_web(),
        "limite": kv.LIMITE,
        "tope": kv.TOPE,
    }


def subir(mid):
    """Sube el sobre a la web (KV). Desde ese momento, el QR de la tarjeta abre.

    No deja pasar del tope (900 MB de los 1 GB gratis): mejor un aviso en el
    panel que un mensaje que no se pueda abrir.
    """
    import kv

    m = leer(mid)
    sobre = (carpeta(mid) / "sobre.bin").read_bytes()
    ocupado = uso_en_la_web(excepto=mid)
    if ocupado + len(sobre) > kv.TOPE:
        mb = lambda b: f"{b / 1e6:.1f}".replace(".", ",") if b < 1e7 else f"{b / 1e6:.0f}"  # noqa: E731
        raise ErrorMensaje(
            f"No queda espacio gratis en la web: hay {mb(ocupado)} MB subidos, este mensaje pesa "
            f"{mb(len(sobre))} MB y el tope es {mb(kv.TOPE)} MB (Cloudflare da 1 GB gratis y el panel se frena "
            "antes, para no cobrarte nunca). Borra mensajes viejos que ya no hagan falta."
        )
    try:
        kv.subir(mid, sobre, {"comprobante": comprobante(m)})
    except kv.ErrorKV as e:
        raise ErrorMensaje(str(e))
    m["subido"] = datetime.now().isoformat(timespec="seconds")
    m.pop("desactualizado", None)
    guardar(m)
    return resumen(m)


def borrar(mid):
    """Borra el mensaje: de la web si estaba, y de esta máquina. Sin vuelta atrás.

    Primero de la web: si eso falla, no se borra nada aquí. Al revés, el sobre
    se quedaría en internet sin forma de quitarlo, y la tarjeta impresa (que
    lleva la llave) lo seguiría abriendo.
    """
    import kv

    base = carpeta(mid)
    if not base.is_dir():
        raise ErrorMensaje("Ese mensaje no existe")
    m = leer(mid)
    if kv.leer_config():
        # Aunque no conste como subido: borrar algo que no está no cuesta nada,
        # y así no queda en la web un sobre subido a mano desde Cloudflare.
        try:
            kv.borrar(mid)
            if m.get("escuchado"):
                kv.borrar(kv.PREFIJO_ESCUCHADO + mid)
        except kv.ErrorKV as e:
            raise ErrorMensaje(f"No se pudo borrar de la web, así que no se borró nada: {e}")
    elif m.get("subido"):
        raise ErrorMensaje(
            "Este mensaje está en la web y el panel no está conectado con Cloudflare para quitarlo de allí. "
            "Conéctalo arriba y vuelve a borrarlo."
        )
    shutil.rmtree(base)


def archivo_del_panel(mid, nombre):
    """Los archivos que el panel puede pedir de un mensaje, y ninguno más."""
    permitidos = {"qr.png": "image/png", "tarjeta-qr.png": "image/png", "audio.m4a": "audio/mp4"}
    if nombre not in permitidos:
        return None, None
    ruta = carpeta(mid) / nombre
    return (ruta, permitidos[nombre]) if ruta.is_file() else (None, None)


# ==========================================================================


def main():
    ap = argparse.ArgumentParser(description="Mensajes de voz para las tarjetas de regalo.")
    ap.add_argument("audio", nargs="?", help="la nota de voz (.opus, .ogg, .m4a, .mp3…)")
    ap.add_argument("--de", default="", help="quién manda el mensaje (opcional)")
    ap.add_argument("--para", default="", help="quién lo recibe (opcional)")
    ap.add_argument("--lista", action="store_true", help="enseña los mensajes que hay")
    ap.add_argument("--tarjetas", action="store_true",
                    help="rehace las tarjetas con el diseño actual (el QR y el enlace no cambian)")
    args = ap.parse_args()
    # La consola de Windows no siempre es UTF-8, y el texto lleva tildes.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.tarjetas:
        for resumido in listar():
            try:
                generar_qr(leer(resumido["id"]))
            except ErrorMensaje as e:
                print(f"  !! {resumido['id']}: {e}")
                continue
            print(f"  {resumido['id']}  tarjeta rehecha  (de {resumido['de'] or '—'} para {resumido['para'] or '—'})")
        return

    if args.lista or not args.audio:
        for m in listar():
            print(f"{m['creado'][:16]}  {m['id']}  {m['duracion']:>5.1f}s  de {m['de'] or '—'}  para {m['para'] or '—'}")
            print(f"    {m['enlace']}")
        return

    ruta = Path(args.audio)
    print(f"Transcribiendo {ruta.name}...")
    try:
        m = crear(ruta.name, ruta.read_bytes(), args.de, args.para)
    except ErrorMensaje as e:
        sys.exit(f"  !! {e}")
    print(f"\n  {m['texto']}\n")
    print(f"  {m['duracion']} s de audio, transcrito en {m['segundosTranscribiendo']} s")
    print(f"  Palabras dudosas: {m['dudas']}")
    print(f"  Carpeta : privado/mensajes/{m['id']}/")
    print(f"  QR      : {m['enlace']}")


if __name__ == "__main__":
    main()
