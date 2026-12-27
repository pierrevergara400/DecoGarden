"""Las versiones pequeñas de las fotos, para que el móvil no baje la grande.

El original es el archivo de public/Images/ (la foto de un producto, la de un
anuncio...). De cada uno salen copias de 160 (miniatura), 480 (tarjeta) y 720
(pantalla de teléfono) en public/Images/w/, y public/data/fotos.json apunta las
medidas y la huella del original.

Una copia se vuelve a hacer solo si falta o si cambió la huella. Comprimir WebP
no da los mismos bytes en todas las máquinas y la CI compara public/: si se
rehicieran siempre, fallaría sin que nadie hubiera tocado una foto.

Para cambiar una foto: reemplaza el archivo y ejecuta
    python scripts/generar_productos.py
"""

import hashlib
import io
import json
import re
from pathlib import Path

from rutas import PUBLICO

try:
    from PIL import Image, ImageOps
except ImportError:  # sin Pillow se publica con las copias que ya estén
    Image = None

ANCHOS = (160, 480, 720)
CARPETA = "Images/w"
MANIFIESTO = "data/fotos.json"
EXTENSIONES = {".webp", ".jpg", ".jpeg", ".png"}
FUENTES = ("Images/productos/**/*", "Images/tarjetas/*", "Images/portada/*", "Images/anuncios/*", "Images/bonsai-*", "Images/testimonio-*")

# La imagen para compartir la portada sale de esta foto
PORTADA_ORIGEN = "Images/bonsai-bequia-imperial.webp"
PORTADA_OG = "Images/og-preview.jpg"
PORTADA_OG_LADO = 1254


def huella(ruta):
    return hashlib.sha1(ruta.read_bytes()).hexdigest()


def copia(rel, ancho):
    """Images/productos/x/1.webp -> Images/w/productos/x/1-480.webp"""
    base = Path(rel).relative_to("Images").with_suffix("")
    return f"{CARPETA}/{base.as_posix()}-{ancho}.webp"


def originales(publico):
    hallados = {
        ruta.relative_to(publico).as_posix()
        for patron in FUENTES
        for ruta in publico.glob(patron)
        if ruta.is_file() and ruta.suffix.lower() in EXTENSIONES
    }
    return sorted(hallados)


def leer_manifiesto(publico=PUBLICO):
    ruta = publico / MANIFIESTO
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {"fotos": {}}


def _abrir(ruta):
    with Image.open(ruta) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def _guardar(im, destino, formato, **opciones):
    """Sin EXIF ni GPS: solo se escriben los píxeles."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    im.info.clear()
    im.save(buffer, formato, **opciones)
    destino.write_bytes(buffer.getvalue())


def actualizar(publico=PUBLICO):
    """Pone al día las copias y el manifiesto. Devuelve cuántas fotos rehízo."""
    antes = leer_manifiesto(publico)
    fotos, rehechas = {}, 0
    for rel in originales(publico):
        sha = huella(publico / rel)
        vieja = antes["fotos"].get(rel)
        if vieja and vieja["sha1"] == sha and all((publico / copia(rel, a)).is_file() for a in vieja["anchos"]):
            fotos[rel] = vieja
            continue
        if Image is None:
            print(f"  ! {rel}: falta Pillow para hacer sus copias pequeñas")
            continue
        im = _abrir(publico / rel)
        anchos = [a for a in ANCHOS if a < im.width]
        for ancho in anchos:
            chica = im.resize((ancho, round(im.height * ancho / im.width)), Image.LANCZOS)
            _guardar(chica, publico / copia(rel, ancho), "WEBP", quality=78, method=6)
        fotos[rel] = {"sha1": sha, "ancho": im.width, "alto": im.height, "anchos": anchos}
        rehechas += 1

    sobran = {copia(rel, a) for rel, f in fotos.items() for a in f["anchos"]}
    for ruta in sorted((publico / CARPETA).rglob("*.webp")):
        if ruta.relative_to(publico).as_posix() not in sobran:
            ruta.unlink()

    despues = {"fotos": fotos}
    origen = publico / PORTADA_ORIGEN
    if origen.is_file():
        sha = huella(origen)
        despues["portada"] = sha
        if Image is not None and (antes.get("portada") != sha or not (publico / PORTADA_OG).is_file()):
            im = ImageOps.fit(_abrir(origen), (PORTADA_OG_LADO, PORTADA_OG_LADO), Image.LANCZOS)
            _guardar(im, publico / PORTADA_OG, "JPEG", quality=82, optimize=True, progressive=True)

    if despues != antes:
        destino = publico / MANIFIESTO
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(despues, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return rehechas


def miniatura(src, ancho=160):
    """La copia de ese ancho si existe; si no, la foto de siempre."""
    rel = src.lstrip("/")
    foto = leer_manifiesto()["fotos"].get(rel)
    if not foto or ancho not in foto["anchos"]:
        return src
    return ("/" if src.startswith("/") else "") + copia(rel, ancho)


_IMG = re.compile(r"<img\b[^>]*>")
_SRC = re.compile(r'\ssrc="([^"]*)"')


def completar(html):
    """Añade width, height y, donde hay `sizes`, el srcset a cada <img> con copias."""
    fotos = leer_manifiesto()["fotos"]

    def etiqueta(m):
        tag = m.group(0)
        src = _SRC.search(tag)
        if not src:
            return tag
        ruta = src.group(1)
        foto = fotos.get(ruta.lstrip("/"))
        if not foto:
            return tag
        tag = re.sub(r'\ssrcset="[^"]*"', "", tag)
        extra = ""
        if re.search(r"\ssizes=", tag):
            raiz = "/" if ruta.startswith("/") else ""
            lista = [f"{raiz}{copia(ruta.lstrip('/'), a)} {a}w" for a in foto["anchos"] if a >= 480]
            extra += f' srcset="{", ".join(lista + [f"{ruta} {foto["ancho"]}w"])}"'
        if not re.search(r"\swidth=", tag):
            extra += f' width="{foto["ancho"]}" height="{foto["alto"]}"'
        fin = "/>" if tag.endswith("/>") else ">"
        return tag[: -len(fin)].rstrip() + extra + (" /" if fin == "/>" else "") + ">"

    return _IMG.sub(etiqueta, html)
