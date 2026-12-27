#!/usr/bin/env python3
"""
Genera las páginas de producto a partir de:
  - plantillas/producto.html   (el diseño, compartido por todas)
  - datos/productos.json       (el texto propio de cada producto)
  - public/data/catalog.json   (nombre, especie, altura, edad, precio, imagen)

Uso:
    python scripts/generar_productos.py

Crea/actualiza bonsais/<slug>.html (la URL /bonsais/<slug>) por cada producto de
productos.json, y las páginas de los anuncios (/set-de-3 y /regalo) desde
datos/anuncios.json. No edites esos archivos a mano: se sobrescriben en cada ejecución.

También escribe el sitemap, paginas.json, tienda.json (lo que lee el pedido) y las redirecciones de las URLs
antiguas (/producto-x y /blog-x) en _redirects.
"""

import io
import json
import re
import subprocess
import sys
from datetime import date
from html import unescape
from urllib.parse import quote

try:
    from PIL import Image
except ImportError:  # sin Pillow se sigue publicando, con la imagen genérica
    Image = None

from rutas import (
    RAIZ,
    ANUNCIOS, TEXTOS, RINCONES,
    BLOG, CARPETA_BLOG, CARPETA_BONSAIS, CATALOGO, ENVIOS as RUTA_ENVIOS,
    IMAGENES_PRODUCTOS, PAGINAS, PLANTILLAS, PRODUCTOS, PUBLICO, REDIRECCIONES,
    SITEMAP, SITIO, TIENDA,
)
from comun import (
    esc, escribir_si_cambia, html_seguro, json_en_html, leer_json, renderizar, ruta_publica,
)
import fotos
from sellado import cambiar_dominio, pegar_cabecera, pegar_pedido, pegar_pie, rutas_absolutas, sellar_assets

PLANTILLA = PLANTILLAS / "producto.html"

def leer_articulos():
    """Los artículos de blog.json, o nada si todavía no hay blog."""
    if not BLOG.is_file():
        return []
    datos = leer_json(BLOG)
    posts = datos.get("posts", []) if isinstance(datos, dict) else datos
    return [p for p in posts if p.get("slug") and p.get("fecha")]


def esta_publicado(producto, por_id=None):
    """Un bonsái se publica salvo que se diga lo contrario.

    "activo": false en catalog.json lo saca del sitio sin borrar sus datos: no
    se le genera ficha, no entra en el sitemap ni en paginas.json, y desaparece
    de los relacionados y de las productos del pedido (tienda.json). Sirve para
    preparar un árbol con calma —las fotos, el texto— y encenderlo cuando esté
    listo. Que la ausencia del campo signifique publicado evita tener que marcar
    uno por uno los que ya estaban en línea.

    Un conjunto (con "piezas", como el Set de 3) necesita además todas sus
    piezas publicadas: no se puede vender un set con un árbol que no está. Para
    saberlo hace falta por_id, el catálogo entero por id. Lo mismo en app.js.
    """
    if not producto:
        return True
    if producto.get("activo") is False:
        return False
    if por_id is None:
        return True
    return all(
        pieza in por_id and esta_publicado(por_id[pieza], por_id)
        for pieza in producto.get("piezas", [])
    )


IMAGENES = (".webp", ".jpg", ".jpeg", ".png", ".avif")
VIDEOS = (".mp4", ".webm", ".mov")

# El nombre del archivo define el texto alternativo, para no tener que
# escribirlo a mano. Se compara sin el prefijo numérico: "2-tronco.webp" -> "tronco"
TEXTOS_ALT = {
    "principal": "{n}",
    "frontal": "{n}, árbol completo de frente",
    "perspectiva": "{n} visto en perspectiva",
    "trasera": "{n} visto desde atrás",
    "tronco": "Detalle del tronco de {n}",
    "follaje": "Detalle del follaje de {n}",
    "hoja": "Detalle de la hoja de {n}",
    "maceta": "Maceta de {n}",
    "escala": "{n} junto a un objeto que muestra su tamaño real",
    "tamano": "{n} junto a un objeto que muestra su tamaño real",
    "conjunto": "{n} junto a otros bonsáis del vivero",
    "entrega": "Cómo llega empacado {n}",
    "empaque": "Cómo llega empacado {n}",
    "raiz": "Detalle de la base y las raíces de {n}",
    "video": "Video de {n}",
    "giro": "Video de {n} girando",
}


def descubrir_galeria(pid, nombre):
    """Lee Images/productos/<id>/ y arma la galería sola.

    Así basta con dejar los archivos en la carpeta: no hay que declararlos.
    El orden lo da el nombre del archivo (por eso conviene 1-, 2-, 3-...).
    Un video toma como portada el archivo <mismo-nombre>-poster.<ext> si existe.
    """
    carpeta = IMAGENES_PRODUCTOS / pid
    if not carpeta.is_dir():
        return []

    archivos = sorted(
        (f for f in carpeta.iterdir() if f.is_file() and not f.name.startswith(".")),
        key=lambda f: f.name.lower(),
    )
    posters = {f.stem[: -len("-poster")] for f in archivos if f.stem.endswith("-poster")}

    galeria = []
    for f in archivos:
        ext = f.suffix.lower()
        if f.stem.endswith("-poster"):
            continue  # es la portada de un video, no una foto suelta

        # "2-tronco" -> "tronco"
        clave = re.sub(r"^\d+[-_]?", "", f.stem).lower()
        alt = TEXTOS_ALT.get(clave, "{n}").format(n=nombre)
        ruta = f"Images/productos/{pid}/{f.name}"

        if ext in VIDEOS:
            item = {"tipo": "video", "src": ruta, "alt": alt}
            if f.stem in posters:
                for p in archivos:
                    if p.stem == f.stem + "-poster":
                        item["poster"] = f"Images/productos/{pid}/{p.name}"
                        break
            galeria.append(item)
        elif ext in IMAGENES:
            galeria.append({"src": ruta, "alt": alt})
        else:
            print(f"  ! {f.name}: formato no soportado, se omite")

    return galeria


# --- Previsualización al compartir el enlace -------------------------------
# Cuadrada porque las fotos de producto lo son: un 1200x630 le cortaría la copa
# y la maceta al árbol, que es justo lo que se quiere enseñar.
OG_DIR = PUBLICO / "Images" / "og"
OG_LADO = 1200
OG_GENERICA = "Images/og-preview.jpg"
OG_GENERICA_LADO = 1254
# Pasado ese peso WhatsApp empieza a no renderizar la tarjeta
OG_MAX_BYTES = 300 * 1024


def foto_principal(producto, galeria):
    """La foto que abre la ficha: es la que se espera ver al compartirla."""
    for item in galeria:
        if item.get("tipo") != "video":
            return item["src"]
    return producto["imagen"]


def generar_og(pid, origen, entera=False):
    """Escribe Images/og/<id>.jpg, cuadrada de 1200, para la previsualización.

    Casi todo se comparte por WhatsApp y su rastreador trata mal el WebP: si el
    og:image apuntara al archivo del catálogo, buena parte de las tarjetas
    saldrían en blanco. Por eso se genera un JPEG aparte en vez de reutilizar
    la foto que ya existe.
    """
    if Image is None:
        return None

    ruta = PUBLICO / origen
    if not ruta.is_file():
        print(f"  ! {origen} no existe — la previsualización cae en la genérica")
        return None

    with Image.open(ruta) as original:
        im = original.convert("RGB")

    # Recorte centrado y luego escalado. Las fotos ya son casi cuadradas, así
    # que esto solo lima el borde largo. La del Set es apaisada y el recorte le
    # cortaría dos árboles: va entera, sobre el crema de la marca.
    if entera:
        lado = max(im.size)
        lienzo = Image.new("RGB", (lado, lado), (240, 234, 214))  # --paper-deep
        lienzo.paste(im, ((lado - im.width) // 2, (lado - im.height) // 2))
        im = lienzo
    else:
        lado = min(im.size)
        izq = (im.width - lado) // 2
        arriba = (im.height - lado) // 2
        im = im.crop((izq, arriba, izq + lado, arriba + lado))
    im = im.resize((OG_LADO, OG_LADO), Image.LANCZOS)

    # Se baja la calidad solo si hace falta, para no degradar sin motivo
    for calidad in (88, 82, 76, 70):
        buffer = io.BytesIO()
        im.save(buffer, "JPEG", quality=calidad, optimize=True, progressive=True)
        datos = buffer.getvalue()
        if len(datos) <= OG_MAX_BYTES:
            break

    OG_DIR.mkdir(parents=True, exist_ok=True)
    destino = OG_DIR / f"{pid}.jpg"
    # Solo se escribe si cambió: si no, cada ejecución ensuciaría el diff
    if not destino.exists() or destino.read_bytes() != datos:
        destino.write_bytes(datos)
        print(f"  IMG Images/og/{pid}.jpg ({len(datos) // 1024} KB, calidad {calidad})")
    return f"Images/og/{pid}.jpg"


def foto_ficha(item, nombre, primera, pie):
    """Una celda de la galería. La foto se amplía al tocarla (app.js) y con
    Enter o espacio (ficha.js); el video trae sus controles."""
    alt = esc(item.get("alt", nombre))
    if item.get("tipo") == "video":
        poster = f' poster="{esc(item["poster"])}"' if item.get("poster") else ""
        return (f'            <figure class="foto"><video src="{esc(item["src"])}"{poster} '
                f'aria-label="{alt}" controls playsinline preload="metadata"></video></figure>')
    carga = ' loading="eager" fetchpriority="high"' if primera else ' loading="lazy"'
    recorte = item.get("recorte", False)  # solo la primera, si la tiene
    medidas_recorte = (f' srcset="{esc("/" + srcset_recorte(item["src"]).replace(", ", ", /"))}"'
                       f' width="{RECORTE_LADO}" height="{RECORTE_LADO}"') if recorte else ""
    nota = f'<p class="pie-foto">{esc(pie)}</p>' if pie else ""
    clase = f"foto {clase_recorte(item['src'])}" if recorte else "foto"
    piso = piso_recorte(item["src"]) if recorte else ""
    tamanos = TAMANOS_RINCON_FICHA if recorte else "(max-width: 900px) 100vw, 660px"
    return (f'            <figure class="{clase}"{piso}><img class="gallery-shot" src="{esc(item["src"])}" '
            f'alt="{alt}" role="button" tabindex="0" aria-label="Ampliar: {alt}"{medidas_recorte} '
            f'sizes="{tamanos}" decoding="async"{carga}>{nota}</figure>')


def bloque_galeria(producto, galeria, pie=""):
    """Todas las fotos a la vista. La primera es el recorte en su rincón blanco,
    si el bonsái lo tiene; detrás van las reales, sin tocar."""
    nombre = producto["nombre"]
    medios = list(galeria) or [{"src": producto["imagen"], "alt": nombre}]
    # El pie ("Base decorada no incluida") va en la primera foto real: en el
    # recorte la base no se ve
    real = next((i for i, m in enumerate(medios) if m.get("tipo") != "video"), 0)
    if producto.get("recorte"):
        medios.insert(0, {"src": producto["recorte"], "alt": nombre, "recorte": True})
        real += 1

    celdas = "\n".join(foto_ficha(m, nombre, i == 0, pie if i == real else "")
                       for i, m in enumerate(medios))
    contador = (f'\n          <p class="contador" aria-hidden="true"><span>1</span>/{len(medios)}</p>'
                if len(medios) > 1 else "")
    return f'          <div class="galeria">\n{celdas}\n          </div>{contador}'


def bloque_specs(producto, specs_extra):
    """La tabla de datos: primero lo que decide (altura, luz, dificultad)."""
    filas = [
        ("Altura", producto.get("altura", "")),
        ("Luz", specs_extra.get("Luz") or specs_extra.get("Ubicación")),
        ("Dificultad", specs_extra.get("Nivel")),
        *((k, v) for k, v in specs_extra.items() if k not in ("Luz", "Ubicación", "Nivel")),
        ("Edad", producto.get("edad", "")),
        ("Especie", producto.get("especie", "")),
    ]
    return "\n".join(
        f"            <div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>"
        for k, v in filas
        if v
    )


# --- Reglas de envío -------------------------------------------------------
# Desde el 29/11/2026 hay una sola política de precios en todos los canales: el
# precio de cada bonsái ya incluye el envío a cualquier ciudad del país. No hay
# recargo ni umbral de envío gratis, y por eso la web no hace cuentas de envío:
# lo dice ("Envío incluido") y suma solo los precios. Lo mismo en app.js.
ENVIO_ETIQUETA = "Envío incluido"

# Cómo se entrega. Vive en envios.json porque cambia por motivos de negocio
# —un transportista nuevo, una ciudad más— y no debería obligar a tocar código.
ENVIOS = leer_json(RUTA_ENVIOS) if RUTA_ENVIOS.is_file() else {}
ENTREGA = ENVIOS.get("entrega", {})
TRANSPORTISTA = ENTREGA.get("transportista", "nuestro transportista")
CIUDADES_DOMICILIO = ENTREGA.get("domicilio", [])
DIAS_DESPACHO = ENTREGA.get("diasDespacho", "")
REGLA_DESPACHO = ENTREGA.get("reglaDespacho", "")
PLAZO_DOMICILIO = ENTREGA.get("plazoDomicilio", "")
PLAZO_OFICINA = ENTREGA.get("plazoOficina", "")

# "a domicilio en Quito" / "a domicilio en Quito y Guayaquil": el texto se arma
# solo para que añadir una ciudad a domicilio no obligue a repasar la web entera.
def lista_natural(items):
    items = list(items)
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " y " + items[-1]


DOMICILIO_TXT = lista_natural(CIUDADES_DOMICILIO)

# Todas las ciudades a las que se envía, con su oficina de retiro. Quito también
# entra: que ahí haya entrega a domicilio no quita que alguien prefiera pasar a
# recogerlo cuando le venga bien, en vez de esperar en casa. Una lista vacía es
# una ciudad sin oficina propia de Urbano: la oficina se confirma por WhatsApp.
OFICINAS = {
    c: ENVIOS["oficinas"][c]
    for c in ENVIOS.get("ciudades", [])
    if c in ENVIOS.get("oficinas", {})
}


def precio_num(precio):
    """"$30,99" -> 30.99. El pedido recibe ya el número (tienda.json) y el
    schema del catálogo sale de aquí. En el navegador solo los lee el test
    (precioNumero() en test-motor.js), para el presupuesto.

    Los precios se escriben como en WhatsApp y en los anuncios, con coma
    decimal. Un precio con punto ("$30.99") también se lee bien; lo que no se
    admite es el punto de miles, que en un bonsái no hace falta.
    """
    limpio = re.sub(r"[^0-9.,]", "", precio or "").replace(",", ".")
    try:
        return float(limpio)
    except ValueError:
        return 0.0


def dinero(n):
    """30.99 -> "$30,99" y 70 -> "$70": como se escribe en catalog.json."""
    n = round(n, 2)
    if n == int(n):
        return f"${int(n)}"
    return f"${n:.2f}".replace(".", ",")


def precio_schema(precio):
    """Para los datos estructurados, que piden punto decimal: "30.99"."""
    n = round(precio_num(precio), 2)
    return str(int(n)) if n == int(n) else f"{n:.2f}"


def etiqueta_envio():
    return ENVIO_ETIQUETA


VENDIDO = re.compile(r"vendid|agotad|reservad", re.I)


def esta_vendido(producto, por_id):
    """Vendido, agotado o reservado: él o, si es un conjunto, alguna pieza."""
    if VENDIDO.search(producto.get("badgeTexto") or ""):
        return True
    return any(
        pieza in por_id and esta_vendido(por_id[pieza], por_id)
        for pieza in producto.get("piezas", [])
    )


def nombre_corto(pid, producto, cortos):
    """El nombre que cabe en una fila del pedido, sin el "Bonsái" de adelante."""
    return cortos.get(pid) or re.sub(r"^Bons[aá]i\s+", "", producto["nombre"]).strip()


def numero(precio):
    """El precio como número para tienda.json: 115 y no 115.0."""
    n = round(precio_num(precio), 2)
    return int(n) if n == int(n) else n


# Lo que se entrega coordinando (piezas muy grandes) no entra al pedido: su botón
# abre WhatsApp. Se declara en catalog.json con "entrega": "coordinada".
TEXTO_COORDINADA = "Es una pieza grande: coordinamos la entrega contigo antes del pago."
BOTON_COORDINAR = "Coordinar por WhatsApp"


def es_coordinada(producto):
    return producto.get("entrega") == "coordinada"


def enlace_coordinar(producto):
    """El mensaje ya escrito. La marca de la campaña la añade origen.js al tocar."""
    mensaje = (
        f"Hola DecoGarden. Me interesa {producto.get('nombreCoordinar') or producto['nombre']} "
        f"({producto['precio']}, con envío incluido). ¿Cómo coordinamos la entrega?"
    )
    return f"https://wa.me/593963136655?text={quote(mensaje, safe='')}"


def a_la_venta(catalogo):
    """Los ids que de verdad se pueden pedir: publicados, con precio y sin vender."""
    return [
        pid for pid, producto in catalogo.items()
        if esta_publicado(producto, catalogo) and not esta_vendido(producto, catalogo)
        and precio_num(producto.get("precio")) > 0
    ]


def datos_tienda(catalogo, enlaces, cortos):
    """Lo que lee el pedido en el navegador: data/tienda.json.

    Solo entra lo que de verdad se puede pedir: publicado, con precio y sin
    vender. El carrito del teléfono guarda id y cantidad, así que el precio
    sale siempre de aquí y nadie arrastra uno viejo.
    """
    productos = []
    coordinados = {}
    for pid in a_la_venta(catalogo):
        producto = catalogo[pid]
        if es_coordinada(producto):
            nombre = producto.get("nombreCoordinar") or producto["nombre"]
            coordinados[pid] = {
                "aviso": f"{nombre[0].upper()}{nombre[1:]} se coordina por WhatsApp.",
                "url": enlace_coordinar(producto),
            }
            continue
        piezas = producto.get("piezas")
        if piezas:
            nombres = [nombre_corto(p, catalogo[p], cortos) for p in piezas]
            detalle = lista_natural(nombres)
        else:
            detalle = producto.get("altura", "")
        item = {
            "id": pid,
            "nombre": nombre_corto(pid, producto, cortos),
            "detalle": detalle,
            "precio": numero(producto["precio"]),
            # Absoluta: el pedido también se abre desde /bonsais/
            "imagen": "/" + fotos.miniatura(producto["imagen"]).lstrip("/"),
            "url": enlaces.get(pid),
        }
        if piezas:
            item["piezas"] = piezas
        productos.append(item)

    # Con su nombre, para decirle a quien lo tenía guardado que se quitó. Solo
    # lo publicado: un bonsái oculto nunca se anunció y su nombre no sale de aquí
    pedibles = {p["id"] for p in productos}
    retirados = {
        pid: nombre_corto(pid, producto, cortos)
        for pid, producto in catalogo.items()
        if pid not in pedibles and esta_publicado(producto, catalogo)
    }

    return {
        "productos": productos,
        "retirados": retirados,
        "coordinados": coordinados,
        "entrega": {
            "transportista": TRANSPORTISTA,
            "domicilio": CIUDADES_DOMICILIO,
            "diasDespacho": DIAS_DESPACHO,
            "plazoDomicilio": PLAZO_DOMICILIO,
            "plazoOficina": PLAZO_OFICINA,
            "reglaDespacho": REGLA_DESPACHO,
        },
        "ciudades": sorted(OFICINAS),
        "oficinas": {
            ciudad: [
                {k: o.get(k, "") for k in ("nombre", "direccion", "horario")}
                for o in OFICINAS[ciudad]
            ]
            for ciudad in sorted(OFICINAS)
        },
    }


def enlaces_de_conjuntos(catalogo):
    """Las páginas propias que declara el catálogo ("pagina": "/set-de-3").

    Solo cuentan si el archivo ya existe en public/: enlazar antes de tiempo
    sería mandar a alguien al 404.
    """
    enlaces = {}
    for pid, producto in catalogo.items():
        ruta = (producto.get("pagina") or "").strip("/")
        if ruta and (PUBLICO / f"{ruta}.html").is_file():
            enlaces[pid] = f"/{ruta}"
    return enlaces


def bloque_badge(badge):
    """El badge manual manda; si no hay, se muestra la regla de envío."""
    return f'          <span class="etiqueta-envio">{esc(badge or etiqueta_envio())}</span>'


def bloque_porque(tarjetas):
    return "\n".join(
        f'          <h3>{esc(t["titulo"])}</h3>\n          <p>{esc(t["texto"])}</p>'
        for t in tarjetas
    )


def bloque_cuidado(filas):
    """Solo texto. El campo "foto" de productos.json es la lista de fotos que
    faltan hacer: no se pinta ningún cuadro mientras no haya una foto real."""
    return "\n".join(
        f'          <h3>{esc(fila["titulo"])}</h3>\n          <p>{esc(fila["texto"])}</p>'
        for fila in filas
    )


def bloque_relacionados(relacionados, catalogo, con_pagina):
    """"Otros árboles del vivero": las mismas tarjetas del catálogo."""
    conjuntos = enlaces_de_conjuntos(catalogo)
    partes = []
    for entrada in relacionados:
        pid = entrada if isinstance(entrada, str) else entrada["id"]
        prod = catalogo.get(pid)
        if not prod:
            print(f"  ! Relacionado '{pid}' no existe en catalog.json — se omite")
            continue
        pagina = con_pagina.get(pid)
        pagina = f"/{ruta_publica(pagina)}" if pagina else conjuntos.get(pid)
        partes.append(tarjeta_home(prod, pagina, esta_vendido(prod, catalogo),
                                   altura_tarjeta(prod, catalogo), rincon=True))
    return "\n".join(partes)


def bloque_faq(preguntas):
    return "\n".join(
        '        <details class="dg-acordeon">\n'
        f'          <summary>{esc(item["p"])}<span class="plus" aria-hidden="true"></span></summary>\n'
        f'          <div class="dg-cont"><p>{esc(item["r"])}</p></div>\n'
        "        </details>"
        for item in preguntas
    )


RESENAS = ANUNCIOS.with_name("resenas.json")


def linea_google(google):
    """La nota de la ficha de Google, con su enlace."""
    return (f'<p class="resenas-google">{esc(google["nota"])} en Google · {google["total"]} reseñas · '
            f'<a href="{esc(google["url"])}" target="_blank" rel="noopener">Ver en Google</a></p>')


def bloque_resenas(pagina):
    """Las reseñas que salen en una página: "home", "ficha" o "anuncio". Todas
    con el mismo formato, sin foto."""
    tarjetas = []
    for r in leer_json(RESENAS)["resenas"]:
        if pagina not in r["paginas"]:
            continue
        partes = ['          <article class="card resena">']
        if r["estrellas"]:
            partes.append(f'            <div class="stars" role="img" aria-label="{r["estrellas"]} de 5 '
                          f'estrellas">{"★" * r["estrellas"]}</div>')
        partes.append(f'            <div class="quote">{esc(r["cita"])}</div>')
        if r.get("completa"):
            partes.append('            <details class="dg-acordeon resena-completa"><summary>Leer la reseña completa'
                          '<span class="plus" aria-hidden="true"></span></summary>'
                          f'<div class="dg-cont"><p>{esc(r["completa"])}</p></div></details>')
        partes.append(f'            <div class="who">— {esc(r["nombre"])} · {esc(r["fuente"])}</div>')
        partes.append('          </article>')
        tarjetas.append("\n".join(partes))
    return "\n".join(tarjetas)


def resenas_destacadas(pagina):
    """La primera reseña grande, con la nota de Google debajo; las demás,
    plegadas en "Leer más reseñas". La usan la portada y las fichas."""
    primera, separador, resto = bloque_resenas(pagina).partition('\n          <article')
    return (primera + "\n          " + linea_google(leer_json(RESENAS)["google"]) +
            '\n          <details class="dg-acordeon resenas-resto">'
            '\n          <summary>Leer más reseñas<span class="plus" aria-hidden="true"></span></summary>'
            '\n          <div class="dg-cont resenas-mas">'
            + separador + resto + "\n          </div>\n          </details>")


# Los plazos en una frase, la misma junto al precio y bajo el botón de los anuncios
PLAZOS = (
    f"En {DOMICILIO_TXT}, a domicilio {PLAZO_DOMICILIO} después del despacho. En otras ciudades, "
    f"retiras en {TRANSPORTISTA} en {PLAZO_OFICINA}."
)

# Los textos de productos.json pueden llevar estas marcas (las preguntas
# frecuentes, por ejemplo, hablan de los plazos): así un cambio en envios.json
# llega también a ellos sin tener que repasar ficha por ficha.
MARCAS_EN_TEXTOS = {
    "{{DIAS_DESPACHO}}": DIAS_DESPACHO,
    "{{REGLA_DESPACHO}}": REGLA_DESPACHO,
    "{{PLAZO_DOMICILIO}}": PLAZO_DOMICILIO,
    "{{PLAZO_OFICINA}}": PLAZO_OFICINA,
    "{{PLAZOS}}": PLAZOS,
    "{{GARANTIA}}": leer_json(TEXTOS)["garantia"],
    "{{GARANTIA_CORTA}}": leer_json(TEXTOS)["garantiaCorta"],
}


def con_plazos(valor):
    """Rellena las MARCAS_EN_TEXTOS en todos los textos de una ficha."""
    if isinstance(valor, str):
        for marca, texto in MARCAS_EN_TEXTOS.items():
            valor = valor.replace(marca, texto)
        return valor
    if isinstance(valor, list):
        return [con_plazos(v) for v in valor]
    if isinstance(valor, dict):
        return {k: con_plazos(v) for k, v in valor.items()}
    return valor


def generar(pid, datos, catalogo, con_pagina):
    producto = catalogo.get(pid)
    if not producto:
        print(f"  ! '{pid}' no existe en catalog.json — se omite")
        return None

    datos = con_catalogo(datos, catalogo, {}, set(a_la_venta(catalogo)))
    nombre = producto["nombre"]
    precio = producto["precio"]
    archivo = con_pagina[pid]

    # La edad va entera: "6 a 8 años" no se parte entre dos líneas
    edad = (producto.get("edad") or "").replace(" ", "\u00a0")
    dato = "".join(f"<span>{esc(v)}</span>" for v in (producto.get("altura"), edad, producto.get("luz")) if v)

    # Lo declarado a mano manda; si no, se descubre leyendo la carpeta
    galeria = datos.get("galeria") or descubrir_galeria(pid, nombre)
    og_imagen = generar_og(pid, foto_principal(producto, galeria))

    # Los textos van tal cual: la plantilla los escapa. Lo que ya llega armado
    # como HTML (o como JSON para un <script>) va en html_seguro().
    salida = renderizar(
        "producto.html",
        sitio=SITIO,
        titulo=datos.get("titulo", nombre),
        og_imagen=og_imagen or OG_GENERICA,
        og_lado=OG_LADO if og_imagen else OG_GENERICA_LADO,
        meta_desc=datos["metaDescripcion"],
        ruta=ruta_publica(archivo),
        nombre=nombre,
        nombre_corto=datos.get("nombreCorto", nombre),
        imagen=producto["imagen"],
        dato=html_seguro(dato),
        precio=precio,
        precio_num=precio_schema(precio),
        envio_tag=etiqueta_envio(),
        plazos=PLAZOS,
        pid=pid,
        disponible=not esta_vendido(producto, catalogo),
        coordinada=es_coordinada(producto),
        enlace_coordinar=enlace_coordinar(producto),
        boton_coordinar=BOTON_COORDINAR,
        texto_coordinada=TEXTO_COORDINADA,
        mensaje_duda=quote(f"Hola DecoGarden, tengo una duda sobre {nombre}.", safe=""),
        resumen=datos["resumen"],
        transportista=TRANSPORTISTA,
        domicilio_txt=DOMICILIO_TXT,
        regla_despacho=REGLA_DESPACHO,
        garantia=MARCAS_EN_TEXTOS["{{GARANTIA}}"],
        resenas=html_seguro(resenas_destacadas("ficha")),
        garantia_corta=MARCAS_EN_TEXTOS["{{GARANTIA_CORTA}}"],
        plazo_domicilio=PLAZO_DOMICILIO,
        plazo_oficina=PLAZO_OFICINA,
        # El mismo nombre que en la portada; el largo queda para buscadores
        h1=producto.get("nombreCorto") or nombre,
        galeria=html_seguro(bloque_galeria(producto, galeria, datos.get("pieFoto", ""))),
        badge_precio=html_seguro(bloque_badge(datos.get("badgePrecio"))),
        specs=html_seguro(bloque_specs(producto, datos.get("specsExtra", {}))),
        por_que=html_seguro(bloque_porque(datos["porQue"])),
        cuidado=html_seguro(bloque_cuidado(datos["cuidado"])),
        relacionados=html_seguro(bloque_relacionados(
            datos.get("relacionados", []), catalogo, con_pagina
        )),
        faq=html_seguro(bloque_faq(datos["faq"])),
        # Literales JS (json.dumps escapa comillas y acentos correctamente).
        # Para el píxel de Meta: el nombre y el id del catálogo.
        producto_js=html_seguro(json.dumps(datos.get("nombreCorto", nombre), ensure_ascii=False)),
        id_js=html_seguro(json.dumps(pid, ensure_ascii=False)),
    )

    # La ficha vive en /bonsais/: sin esto, cada Images/... buscaría /bonsais/Images/...
    salida = sellar_assets(fotos.completar(rutas_absolutas(salida)))
    return archivo, escribir_si_cambia(PUBLICO / archivo, salida)


# --- Las páginas de los anuncios ---
#
# /set-de-3 y /regalo repiten lo que dice el anuncio. El texto es de
# datos/anuncios.json; precios, medidas y nombres, del catálogo. Las mismas
# marcas sirven en datos/productos.json: ningún precio se escribe a mano.

MARCA_CATALOGO = re.compile(r"\{(precio|suelto|nombre|altura|edad):([a-z0-9-]+)\}")


def con_catalogo(valor, catalogo, cortos, disponibles):
    """Rellena {precio:id} y compañía, y quita lo que hable de algo que no se vende.

    Un trozo con "requiere" solo sale si ese producto está a la venta; con
    "sin", solo si no lo está. Una marca mal escrita o de un id que no existe
    detiene la generación: si no, saldría publicada tal cual.
    """
    def dato(m):
        que, pid = m.groups()
        producto = catalogo.get(pid)
        if not producto or (que == "suelto" and not producto.get("piezas")):
            sys.exit(f"Marca desconocida {m.group(0)}: revisa el id en catalog.json")
        if que == "precio":
            return dinero(precio_num(producto["precio"]))
        if que == "suelto":  # lo que cuestan las piezas una por una: una suma
            return dinero(sum(precio_num(catalogo[p]["precio"]) for p in producto["piezas"]))
        if que == "nombre":
            return nombre_corto(pid, producto, cortos)
        return producto[que]

    def va(v):
        if not isinstance(v, dict):
            return True
        if "requiere" in v and v["requiere"] not in disponibles:
            return False
        return v.get("sin") not in disponibles

    if isinstance(valor, str):
        texto = MARCA_CATALOGO.sub(dato, con_plazos(valor))
        sobra = re.search(r"\{+[^{}]*\}*|\}+", texto)
        if sobra:
            sys.exit(f"Marca desconocida {sobra.group(0)} en: {valor}")
        return texto
    if isinstance(valor, list):
        return [con_catalogo(v, catalogo, cortos, disponibles) for v in valor if va(v)]
    if isinstance(valor, dict):
        return {k: con_catalogo(v, catalogo, cortos, disponibles) for k, v in valor.items()}
    return valor


def medidas(src):
    """Ancho y alto de una foto, para que la página reserve su sitio."""
    if Image is None:
        sys.exit("Falta Pillow para las páginas de anuncio: python -m pip install -r requirements.txt")
    with Image.open(PUBLICO / src) as foto:
        return foto.size


def pagina_anuncio(slug, datos, catalogo, cortos, disponibles):
    """El HTML de una página de anuncio, o None si su producto no está a la venta."""
    pid = datos["producto"]
    if pid not in disponibles:
        return None
    # Los bloques se filtran antes de rellenar: así no se piden datos de lo que falta
    datos = con_catalogo(datos, catalogo, cortos, disponibles)
    producto = catalogo[pid]

    foto = dict(datos["foto"])
    foto["ancho"], foto["alto"] = medidas(foto["src"])
    # Primero el recorte (o el trío) en su rincón; detrás, la foto real
    escena = escena_anuncio(pid, catalogo, cortos, clase="foto ", portada=True,
                            alt=f"Bonsái {nombre_corto(pid, producto, cortos)} en su maceta")
    fichas = {k: v for k, v in leer_json(PRODUCTOS).items() if not k.startswith("_")}
    for bloque in datos["bloques"]:
        if bloque["tipo"] == "tarjetas":
            for item in bloque["items"]:
                pieza = item.get("pieza", "")
                item["escena"] = html_seguro(escena_anuncio(pieza, catalogo, cortos, "span",
                                                            "an-marco ", item["alt"]))
                if not item["escena"]:
                    item["ancho"], item["alto"] = medidas(item["foto"])
                # En el Set, la foto y el nombre llevan a la ficha
                if not datos["regalo"] and pieza in fichas:
                    item["ficha"] = f"/{CARPETA_BONSAIS}/{fichas[pieza].get('slug', pieza)}"

    filas = 1
    for bloque in datos["bloques"]:
        if bloque["tipo"] == "preguntas" or (bloque["tipo"] not in ("cierre", "tarjetas")
                                             and not bloque.get("abierto")):
            filas += 1
            bloque["fila"] = filas

    og = generar_og(slug, datos["og"], entera=True)
    precio = dinero(precio_num(producto["precio"]))
    schema = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": producto["nombre"],
        "image": SITIO + datos["og"],
        "description": datos["descripcion"],
        "brand": {"@type": "Brand", "name": "DecoGarden"},
        "offers": {
            "@type": "Offer",
            "priceCurrency": "USD",
            "price": precio_schema(producto["precio"]),
            "url": SITIO + slug,
            "shippingDetails": {
                "@type": "OfferShippingDetails",
                "shippingRate": {"@type": "MonetaryAmount", "value": "0", "currency": "USD"},
                "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "EC"},
            },
        },
    }
    pixel = {"id": pid, "nombre": nombre_corto(pid, producto, cortos),
             "precio": numero(producto["precio"])}
    salida = renderizar(
        "anuncio.html",
        sitio=SITIO,
        ruta=slug,
        pid=pid,
        regalo=datos["regalo"],
        titulo=datos["titulo"],
        descripcion=datos["descripcion"],
        og_imagen=og or OG_GENERICA,
        og_lado=OG_LADO if og else OG_GENERICA_LADO,
        foto=foto,
        escena=html_seguro(escena),
        filas=filas,
        h1=datos["h1"],
        linea=datos["linea"],
        precio=precio,
        nota_precio=datos.get("nota_precio", ""),
        boton=datos["boton"],
        entrega=datos["entrega"],
        confianza=datos["confianza"],
        garantia_corta=MARCAS_EN_TEXTOS["{{GARANTIA_CORTA}}"],
        barra=datos["barra"],
        resenas=html_seguro(resenas_destacadas("anuncio")),
        bloques=[
            # La plantilla pregunta por campos que no todos los bloques traen
            {**dict.fromkeys(("entrada", "items", "subtitulo", "estilo", "parrafos",
                              "cita", "nota", "enlace", "abierto", "fila"), ""), **b,
             **({"items": [{**dict.fromkeys(("titulo", "enlace", "boton", "icono", "escena", "ficha"), ""), **i}
                           for i in b["items"]]} if "items" in b else {})}
            for b in datos["bloques"]
        ],
        schema=html_seguro(json_en_html(schema)),
        producto_js=html_seguro(json_en_html(pixel)),
    )
    return sellar_assets(fotos.completar(salida))


def generar_anuncios(catalogo, cortos):
    """Escribe las páginas de anuncio. Devuelve las que hay y las que cambiaron.

    La de un producto que ya no se vende se borra: Cloudflare la seguiría
    sirviendo, con un precio que ya no se puede pedir.
    """
    disponibles = set(a_la_venta(catalogo))
    creadas, cambiadas = [], []
    for slug, datos in leer_json(ANUNCIOS).items():
        if slug.startswith("_"):
            continue
        archivo = f"{slug}.html"
        html = pagina_anuncio(slug, datos, catalogo, cortos, disponibles)
        if html is None:
            (PUBLICO / archivo).unlink(missing_ok=True)
            print(f"  ! /{slug} no se genera: '{datos['producto']}' no está a la venta")
            continue
        creadas.append(archivo)
        if escribir_si_cambia(PUBLICO / archivo, html):
            cambiadas.append(archivo)
        print(f"  {'ACT' if archivo in cambiadas else ' = '} {archivo}")
    return creadas, cambiadas


# --- Los precios y textos compartidos de la home ---
#
# index.html se escribe a mano, pero lo que puede cambiar no: los precios van en
# <span data-precio="...">, la garantía y la regla de despacho en
# <span data-texto="...">, y la etiqueta de la apertura y las puertas de los
# anuncios entre sus marcas.

INICIO_PUERTAS = "<!-- puertas:inicio -->"
FIN_PUERTAS = "<!-- puertas:fin -->"
HUECO = re.compile(r'(<span data-(precio|texto)="([a-z0-9-]+)">)[^<]*(</span>)')


def puertas_home(catalogo, cortos):
    """El bloque noche de los anuncios que tienen "puerta" en anuncios.json (hoy
    solo Para regalar), con la foto de tarjeta de su árbol. El anuncio que no
    puede publicarse no sale."""
    disponibles = set(a_la_venta(catalogo))
    partes = []
    anuncios = sorted(
        ((s, d) for s, d in leer_json(ANUNCIOS).items() if not s.startswith("_") and d.get("puerta")),
        key=lambda par: par[1]["puerta"]["orden"],
    )
    for slug, datos in anuncios:
        if datos["producto"] not in disponibles:
            continue
        puerta = con_catalogo(datos["puerta"], catalogo, cortos, disponibles)
        imagenes = "".join(
            f'\n          <img src="{esc(catalogo[pid]["fotoTarjeta"])}" '
            f'alt="Bonsái {esc(catalogo[pid].get("nombreCorto") or catalogo[pid]["nombre"])} en maceta de barro" '
            f'sizes="(max-width: 899px) 100vw, 560px" loading="lazy" decoding="async">'
            for pid in puerta["fotos"] if pid in disponibles and catalogo[pid].get("fotoTarjeta"))
        partes.append(
            f'    <section class="regalo" aria-labelledby="{slug}Titulo">\n'
            f'      <div class="wrap regalo-caja">{imagenes}\n'
            '        <div>\n'
            f'          <h2 id="{slug}Titulo">{esc(puerta["titulo"])}</h2>\n'
            f'          <p>{esc(puerta["texto"])}</p>\n'
            f'          <a class="btn-flecha btn-flecha--claro" href="/{slug}">'
            f'<span class="btn-flecha-texto">{esc(puerta["boton"])}</span>{FLECHA}</a>\n'
            "        </div>\n"
            "      </div>\n"
            "    </section>"
        )
    return "\n".join(partes)


# El círculo de los botones con flecha
FLECHA = ('<span class="btn-flecha-circulo"><svg viewBox="0 0 24 24" aria-hidden="true">'
          '<path d="M4 12h16M13 5l7 7-7 7"/></svg></span>')

# El árbol de la foto de la apertura: la etiqueta lleva a su ficha
ARBOL_APERTURA = "juniperus-shakan"


def etiqueta_apertura(catalogo, cortos, enlaces=None):
    """"Junípero Shakan · $61" sobre la foto. Si no está a la venta, no sale."""
    pid = ARBOL_APERTURA
    if pid not in a_la_venta(catalogo):
        return ""
    item = catalogo[pid]
    ficha = (enlaces or {}).get(pid)
    if ficha is None and PAGINAS.is_file():
        ficha = leer_json(PAGINAS).get(pid)
    destino = "/" + ruta_publica(ficha).lstrip("/") if ficha else "#catalogo"
    nombre = nombre_corto(pid, item, cortos).split(",")[0]
    return (f'      <a class="apertura-cual" href="{esc(destino)}">{esc(nombre)} · '
            f'<span data-precio="{pid}">{dinero(precio_num(item["precio"]))}</span></a>')


def rellenar_home(html, catalogo, cortos):
    """Pone en la home los precios del catálogo y los textos compartidos."""
    precios = {pid: precio_num(catalogo[pid]["precio"]) for pid in a_la_venta(catalogo)}
    desde = dinero(min(precios.values()))
    textos = {"garantia": MARCAS_EN_TEXTOS["{{GARANTIA}}"],
              "garantia-corta": MARCAS_EN_TEXTOS["{{GARANTIA_CORTA}}"], "regla-despacho": REGLA_DESPACHO,
              "entrega-portada": (f"A Ecuador continental: a domicilio en {DOMICILIO_TXT}; "
                                  f"en otras ciudades, retiras en {TRANSPORTISTA}.")}

    def hueco(m):
        abre, tipo, clave, cierra = m.groups()
        if tipo == "texto":
            valor = textos[clave]
        elif clave == "desde":
            valor = desde
        elif clave in precios:
            valor = dinero(precios[clave])
        else:  # sin precio que decir: se queda el que estaba y lo caza la prueba
            print(f"  ! index.html: '{clave}' no está a la venta y la home da su precio")
            return m.group(0)
        return abre + esc(valor) + cierra

    ini, fin = "<!-- apertura:inicio -->", "<!-- apertura:fin -->"
    a, b = html.find(ini), html.find(fin)
    if a < 0 or b < a:
        sys.exit(f"index.html no tiene las marcas {ini} {fin}: la portada quedaría vieja")
    html = html[:a] + ini + "\n" + etiqueta_apertura(catalogo, cortos) + "\n      " + html[b:]

    google = leer_json(RESENAS)["google"]
    resenas = resenas_destacadas("home")
    for ini, fin, bloque in (("<!-- resenas:inicio -->", "<!-- resenas:fin -->", resenas),):
        a, b = html.find(ini), html.find(fin)
        if a < 0 or b < a:
            sys.exit(f"index.html no tiene las marcas {ini} {fin}: las reseñas quedarían viejas")
        html = html[:a] + ini + "\n" + bloque + "\n          " + html[b:]
    # El enlace al mapa de los datos estructurados es la misma ficha de Google
    html = re.sub(r'("hasMap": ")[^"]*(")', lambda m: m.group(1) + google["url"] + m.group(2), html)
    html = HUECO.sub(hueco, html)
    # En los atributos no cabe una marca: "desde $N" de las descripciones
    html = re.sub(
        r"<meta [^>]*>",
        lambda m: re.sub(r"([Dd]esde )\$\d+(?:,\d+)?", lambda d: d.group(1) + desde, m.group(0)),
        html,
    )
    i, f = html.find(INICIO_PUERTAS), html.find(FIN_PUERTAS)
    if 0 <= i < f:
        bloque = puertas_home(catalogo, cortos)
        html = html[:i] + INICIO_PUERTAS + "\n" + bloque + "\n    " + html[f:]
    return html


def sellar_paginas_a_mano():
    """Sella los assets de las páginas que no genera este script.

    index.html y las legales se escriben a mano pero enlazan los mismos .css y
    .js, así que sufren el mismo problema de caché vieja — y la home es
    justamente la que más gente revisita.

    Solo escribe si el sello cambió: la fecha de modificación de estos archivos
    alimenta el lastmod del sitemap y no queremos falsearla en cada ejecución.
    """
    tocadas = []
    # Solo la raíz: las fichas (bonsais/) y los artículos (blog/) ya salen
    # sellados de su generador.
    for ruta in sorted(PUBLICO.glob("*.html")):
        antes = ruta.read_text(encoding="utf-8")
        # Las páginas escritas a mano también piden las copias pequeñas. Las de
        # los anuncios ya las traen de su plantilla.
        despues = sellar_assets(fotos.completar(antes))
        if despues != antes:
            ruta.write_text(despues, encoding="utf-8")
            tocadas.append(ruta.name)
    return tocadas


# --- Catálogo de la home, escrito en el HTML ---
#
# app.js pinta el catálogo desde catalog.json, pero Google no siempre ejecuta
# ese JavaScript: al indexar la home se saltó app.js y catalog.json ("Other
# error" en Search Console) y se quedó con los esqueletos de carga. Para él la
# home no enlazaba a ninguna ficha, y las fichas no tenían por dónde ser
# descubiertas. Por eso escribimos aquí las primeras tarjetas en el HTML, con el
# mismo marcado que renderCatalog(); app.js las reemplaza al cargar, para el
# "Ver más".

# Tarjetas que se ven antes del "Ver más". Igual que LIMIT en app.js.
TARJETAS_HOME = 6

# Lo que app.js exige para pintar una tarjeta (REQUIRED_FIELDS en app.js).
# Lo que mide la foto de una tarjeta, para que el navegador elija la copia.
# Los mismos valores que en renderCatalog() de app.js.
TAMANOS_TARJETA = "(max-width: 599px) 100vw, (max-width: 899px) 45vw, 380px"

CAMPOS_TARJETA = ("nombre", "imagen", "categoria", "precio", "whatsappMsg")

INICIO_CATALOGO = "<!-- catalogo:inicio"
FIN_CATALOGO = "<!-- catalogo:fin -->"

def tarjeta_valida(item):
    """La misma condición que isValidCatalogItem() en app.js."""
    if not all(isinstance(item.get(c), str) and item[c].strip() for c in CAMPOS_TARJETA):
        return False
    return item["categoria"] in ("entrada", "coleccion")


def altura_tarjeta(item, catalogo):
    """"40 cm"; de un conjunto, entre qué alturas van sus árboles."""
    piezas = item.get("piezas")
    if not piezas:
        return item.get("altura", "")
    cm = [precio_num(catalogo.get(p, {}).get("altura", "")) for p in piezas]
    if not all(cm):
        return ""
    bajo, alto = int(min(cm)), int(max(cm))
    return f"{bajo} cm" if bajo == alto else f"{bajo} a {alto} cm"


# --- Recortes sin fondo -----------------------------------------------------
#
# catalog.json dice qué bonsái tiene recorte ("recorte"): lo usan las fichas y
# la página del Set. Todos son cuadrados de 1000 px con la misma
# norma (planta y maceta en 820 x 780, base en 900) y su copia "-480".
RECORTE_LADO = 1000


# El rincón blanco de las fichas (rincon.css): pared, repisa y sombras. El
# generador mide cada recorte para que el árbol llene el cuadro, la maceta se
# apoye en la superficie y la sombra siga la forma de su base. La Cascada va
# sobre un bloque de estudio: su maceta queda más arriba y la cola cae al lado.
# Si cambia un recorte, basta con regenerar.
BASE_MACETA = {"Images/recortes/bonsai-mini-juniperus-horizontalis.webp": 759}
BASE_COMUN = 900
# Cuánto sobre la base de la maceta queda el borde de atrás de la mesa (px)
FONDO_MESA = 95
# Inclinación de la cámara: una foto tomada casi de frente pide la línea del
# fondo cerca de la base ("fondo") y el conjunto más abajo ("baja", % del alto)
CAMARA = {"Images/recortes/bequia-pequena.webp": {"fondo": 42, "baja": 2.5}}
# El bloque de la Cascada, en px del lienzo: sus lados y dónde apoya en la mesa.
# El lado izquierdo queda antes de la cola, que cae libre
BLOQUE = {"Images/recortes/bonsai-mini-juniperus-horizontalis.webp":
          {"izq": 376, "der": 936, "mesa": 985, "lleno": 86}}
# El recorte se pinta más grande que su celda (el lienzo trae margen)
TAMANOS_RINCON_FICHA = "(max-width: 900px) 140vw, 900px"
TAMANOS_RINCON_TARJETA = "(max-width: 599px) 120vw, (max-width: 899px) 56vw, 480px"
# Las tarjetas del Set y de Regalo: a un lado del texto en el teléfono, tres en fila después
TAMANOS_RINCON_ANUNCIO = "(max-width: 699px) 50vw, (max-width: 899px) 38vw, 480px"
TAMANOS_TRIO_TARJETA = "(max-width: 699px) 60vw, (max-width: 899px) 22vw, 240px"


def clase_recorte(src):
    return "es-recorte rincon"


def medir_maceta(solido, base):
    """El contorno de abajo de la maceta: (x, y) de su punto más bajo en cada
    columna. Su ancho es el tramo seguido más largo 90 px sobre la base: así no
    cuentan las ramas que pasan por al lado."""
    pix = solido.load()
    tramos, inicio = [], None
    for x in range(RECORTE_LADO + 1):
        lleno = x < RECORTE_LADO and pix[x, base - 90]
        if lleno and inicio is None:
            inicio = x
        elif not lleno and inicio is not None:
            tramos.append((inicio, x - 1))
            inicio = None
    if not tramos:
        return []
    izq, der = max(tramos, key=lambda t: t[1] - t[0])
    contorno = []
    for x in list(range(izq + 3, der - 2, 4)) + [der - 3]:
        y = next((y for y in range(base + 2, base - 130, -1) if pix[x, y]), None)
        if y is not None:
            contorno.append((x, y))
    return contorno


def linea_del_suelo(contorno):
    """Donde la maceta toca la mesa: el casco inferior del contorno (une las
    patas), sin las puntas que ya suben por los costados."""
    suelo = []
    for x, y in contorno:
        while len(suelo) > 1:
            (xa, ya), (xb, yb) = suelo[-2], suelo[-1]
            if yb > ya + (y - ya) * (xb - xa) / (x - xa):
                break
            suelo.pop()
        suelo.append((x, y))
    while len(suelo) > 2 and suelo[0][1] < suelo[1][1] - (suelo[1][0] - suelo[0][0]):
        suelo.pop(0)
    while len(suelo) > 2 and suelo[-1][1] < suelo[-2][1] - (suelo[-1][0] - suelo[-2][0]):
        suelo.pop()
    return suelo


def simplificar(linea, margen):
    """La misma línea con menos puntos (Douglas-Peucker), para que pese poco."""
    if len(linea) < 3:
        return list(linea)
    (xa, ya), (xb, yb) = linea[0], linea[-1]
    lejos = [abs(y - (ya + (yb - ya) * (x - xa) / ((xb - xa) or 1))) for x, y in linea[1:-1]]
    peor = max(lejos)
    if peor <= margen:
        return [linea[0], linea[-1]]
    i = lejos.index(peor) + 1
    return simplificar(linea[:i + 1], margen)[:-1] + simplificar(linea[i:], margen)


def huecos(contorno, suelo):
    """Lo que queda entre la línea de apoyo y la base de la maceta donde no
    toca: el hueco entre las patas."""
    def apoyo(x):
        for (xa, ya), (xb, yb) in zip(suelo, suelo[1:]):
            if xa <= x <= xb:
                return ya + (yb - ya) * (x - xa) / (xb - xa)
        return 0

    tramos, tramo = [], []
    for x, y in contorno + [(10 ** 6, 0)]:
        if apoyo(x) - y > 6:
            tramo.append((x, y))
        elif tramo:
            if len(tramo) > 3:
                a, b = tramo[0][0] - 4, tramo[-1][0] + 4
                tramos.append([(a, apoyo(a))] + simplificar(tramo, 3) + [(b, apoyo(b))])
            tramo = []
    return tramos


def svg_bloque(bloque, base):
    """El bloque sobre la mesa: su cara de arriba (fina, con la perspectiva de
    la foto) y la de frente, con su sombra hacia la izquierda."""
    izq, der, mesa = bloque["izq"], bloque["der"], bloque["mesa"]
    atras, arista = base - 60, base + 24

    def cara(puntos, nombre, x2, y2, a, b):
        return (f"<linearGradient id='{nombre}' x2='{x2}' y2='{y2}'><stop stop-color='{a}'/>"
                f"<stop offset='1' stop-color='{b}'/></linearGradient>"
                f"<path d='M{puntos}Z' fill='url(#{nombre})' stroke='url(#{nombre})' stroke-width='10' "
                "stroke-linejoin='round'/>")

    def difuso(puntos, borroso, resto):
        return f"<path d='M{puntos}' filter='url(#b{borroso})' {resto}/>"

    return (
        # Sombra muy difusa en la pared, justo detrás: lo separa sin contorno
        difuso(f"{izq - 14},{arista}V{atras - 22}H{der + 14}V{arista}Z", 11, "opacity='.11'")
        # La sombra nace en el borde de abajo a la izquierda y se va por la mesa
        + difuso(f"{izq + 30},{mesa + 8}H{izq - 100}L{izq - 160},{mesa - 6} {izq - 50},{mesa - 34} "
               f"{izq + 30},{mesa - 46}Z", 11, "opacity='.34'")
        # El contacto, en toda la base
        + difuso(f"{izq},{mesa}H{der}", 2, "stroke='#000' stroke-width='7' opacity='.42'")
        # De frente, en sombra y algo más claro hacia la luz; y la de arriba
        + cara(f"{izq},{arista}H{der}V{mesa - 6}H{izq}", "f", "-.3", 1, "#ede6da", "#e4dbcd")
        + cara(f"{izq + 12},{atras}H{der - 12}L{der},{arista - 4}H{izq}", "t", 1, 0, "#ede6da", "#f4efe5")
        # El brillo de la arista
        + difuso(f"{izq + 6},{arista}H{der - 6}", 2, "stroke='#fffdf8' stroke-width='4' opacity='.7'")
    )


def svg_sombra(contorno, base, fondo=FONDO_MESA, copa=None, bloque=None):
    """Las sombras, en el mismo lienzo de 1000 px que el recorte. Todas quedan
    en el suelo, debajo de la línea donde apoya la maceta. La luz entra por la
    derecha: la sombra nace en la base y se pierde hacia la izquierda."""
    completo = linea_del_suelo(contorno)
    suelo = simplificar(completo, 4)
    (izq, y_izq), (der, y_der) = suelo[0], suelo[-1]
    ancho = der - izq
    # Sobre el bloque casi no hay dónde caer: la sombra larga es corta
    largo = ancho * (.12 if bloque else .55)

    def puntos(lista):
        return " ".join(f"{x:.0f},{y:.0f}" for x, y in lista)

    def capa(forma, borroso):
        return f"<g filter='url(#b{borroso})'>{forma}</g>"

    def degradado(nombre, x1, x2, *paradas):
        return (f"<linearGradient id='{nombre}' gradientUnits='userSpaceOnUse' x1='{x1:.0f}' x2='{x2:.0f}'>"
                + "".join(f"<stop offset='{o}' stop-opacity='{a}'/>" for o, a in paradas)
                + "</linearGradient>")

    # Una sola sombra que nace en la base: por arriba sigue la maceta, por
    # abajo corre desde su punto más bajo, y se afina hacia la izquierda. No
    # llega al borde de atrás de la mesa, que está "fondo" px sobre la base
    techo = base - min(52, round(fondo * .6))
    punta = (izq - largo, max(base - min(40, round(fondo * .45)), min(y_izq - 8, base - 24)))
    xm, ym = max(suelo, key=lambda p: p[1])
    larga = ([(izq + 15, max(base - 48, techo))]
             + [(x, max(y - 4, techo)) for x, y in simplificar([p for p in suelo if p[0] <= xm], 8)]
             + [(xm, ym - 3), (xm - ancho * .45, ym - 4), punta,
                (izq - largo * .55, max(punta[1] - 16, base - round(fondo * .65)))])
    # Debajo de la línea de apoyo: la de contacto no sube por los costados
    # (8 px por detrás de la maceta, para que no asome un filo de mesa)
    bajo_la_maceta = ([(izq - 45, y_izq + 30)] + [(x, y - 8) for x, y in suelo]
                      + [(der + 45, y_der + 30), (der + 45, 1100), (izq - 45, 1100)])
    luz = degradado("l", izq - largo, izq + ancho * .3, (0, 0), (".45", ".34"), (1, ".62"))
    tono = degradado("k", izq, der, (0, ".8"), (".6", ".55"), (1, ".12"))
    borroso = 11 if fondo >= FONDO_MESA else 7
    # Una maceta en esquina apoya un canto recto que sube hacia la izquierda: la
    # sombra es el triángulo del suelo pegado a él, más oscura junto al canto, y
    # el otro lado apenas lleva línea
    if len([p for p in suelo if p[0] <= xm]) == 2 and ym - y_izq > ancho * .15:
        larga = [(izq + 14, y_izq - 4), (xm, ym - 8), (xm - 30, ym + 1), (izq - largo * .35, y_izq + 58),
                 (izq - largo * .8, y_izq + 34), (izq - largo * .45, y_izq + 18)]
        # El degradado cae en perpendicular al canto
        dx, dy = xm - izq, ym - y_izq
        caida = 95 / (dx * dx + dy * dy) ** .5
        x, y = (izq + xm) / 2, (y_izq + ym) / 2
        luz = (f"<linearGradient id='l' gradientUnits='userSpaceOnUse' x1='{x:.0f}' y1='{y:.0f}' "
               f"x2='{x - dy * caida:.0f}' y2='{y + dx * caida:.0f}'><stop offset='0' stop-opacity='.7'/>"
               "<stop offset='.5' stop-opacity='.42'/><stop offset='1' stop-opacity='0'/></linearGradient>")
        frente = (xm - izq) / ancho
        tono = degradado("k", izq, der, (0, ".65"), (f"{frente:.2f}", ".55"), (f"{frente + .1:.2f}", ".07"),
                         (1, ".04"))
        borroso = 8
    contacto = (f"<polyline points='{puntos(suelo)}' fill='none' stroke='url(#k)' stroke-width='17' "
                "stroke-linejoin='round' clip-path='url(#s)'/>")
    capas = capa(f"<polygon points='{puntos(larga)}' fill='url(#l)'/>", borroso) + capa(contacto, 5)
    # El hueco entre las patas, lo más oscuro: va por detrás del recorte para
    # que no asome un filo de mesa
    patas = "".join(f"<polygon points='{puntos([(x, y - 10 if 0 < i < len(h) - 1 else y) for i, (x, y) in enumerate(h)])}' "
                    "opacity='.86'/>" for h in huecos(contorno, completo))
    if patas:
        capas += capa(patas, 2)
    if copa:
        # Sombra ambiental de la copa sobre la mesa: ancha y sin borde
        x0, x1 = copa
        capas = ("<radialGradient id='a'><stop stop-opacity='.1'/><stop offset='.6' stop-opacity='.05'/>"
                 "<stop offset='1' stop-opacity='0'/></radialGradient>"
                 f"<ellipse cx='{(x0 + x1) / 2:.0f}' cy='{base - 4}' rx='{(x1 - x0) * .58:.0f}' ry='36' "
                 f"fill='url(#a)'/>" + capas)
    if bloque:
        # La de la maceta no pasa del canto de arriba del bloque
        capas = (svg_bloque(bloque, base) + f"<clipPath id='c'><rect x='{bloque["izq"] + 6}' width='{bloque["der"] - bloque["izq"] - 12}' height='{base + 22}'/>"
                 f"</clipPath><g clip-path='url(#c)'>{capas}</g>")
    filtros = "".join(
        f"<filter id='b{n}' filterUnits='userSpaceOnUse' x='-200' y='0' width='1400' height='1100'>"
        f"<feGaussianBlur stdDeviation='{n}'/></filter>"
        for n in (2, 5, 7, 8, 11, 14) if f"#b{n})" in capas)
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='-200 0 1400 1100' fill='#3a2a19'>"
        + filtros
        + luz + tono
        + f"<clipPath id='s'><polygon points='{puntos(bajo_la_maceta)}'/></clipPath>"
        + capas + "</svg>"
    )


def piso_recorte(src):
    """El style del rincón: la caja real del recorte (para agrandarlo), dónde
    apoya la maceta y sus sombras. Sin Pillow, lo que diga rincon.css."""
    if Image is None:
        return ""
    base = BASE_MACETA.get(src, BASE_COMUN)
    with Image.open(PUBLICO / src) as im:
        alfa = im.convert("RGBA").getchannel("A")
    caja = alfa.point(lambda a: 255 if a > 12 else 0).getbbox()
    contorno = medir_maceta(alfa.point(lambda a: 255 if a > 128 else 0), base)
    if not caja or not contorno:
        return ' style="--maceta:0"'  # nada en el piso: sin sombra
    x0, y0, x1, y1 = (v / RECORTE_LADO for v in caja)
    pie = base / RECORTE_LADO
    bajo = y1 - pie
    camara, bloque = CAMARA.get(src), BLOQUE.get(src)
    fondo, copa, extra = FONDO_MESA, None, ""
    if camara:
        fondo, copa = camara["fondo"], (x0 * RECORTE_LADO, x1 * RECORTE_LADO)
        extra = f'--fondo:{fondo / RECORTE_LADO:.3f};--baja:{camara["baja"]}cqh;'
    if bloque:
        # La mesa queda bajo el bloque: su borde de atrás, 110 px sobre su pie
        bajo = bloque["mesa"] / RECORTE_LADO - pie
        extra = (f'--fondo:{(base - bloque["mesa"] + 110) / RECORTE_LADO:.3f};'
                 f'--lleno:{bloque["lleno"]}cqw;--baja:-2cqh;')
    # Las comillas del SVG van sueltas: el url() va entre &quot; y pesa menos
    sombra = quote(svg_sombra(contorno, base, fondo, copa, bloque), safe=" =:/,.-'()")
    return (f' style="--cx:{(x0 + x1) / 2:.3f};--w:{x1 - x0:.3f};--alto:{pie - y0:.3f};'
            f'--bajo:{bajo:.3f};--pie:{pie:.3f};{extra}--sombra:url(&quot;data:image/svg+xml,{sombra}&quot;)"')


def rincon_datos(catalogo):
    """Lo que lee el test para pintar cada bonsái en su rincón: foto y variables."""
    datos = {}
    for pid, producto in catalogo.items():
        src = producto.get("recorte") if esta_publicado(producto) else ""
        piso = piso_recorte(src) if src else ""
        if piso:
            datos[pid] = {"src": src, "srcset": srcset_recorte(src),
                          "style": unescape(piso[len(' style="'):-1])}
    return datos


# La foto del inicio del test: el mismo árbol de la portada, en su rincón
TAMANOS_INICIO_TEST = "(max-width: 899px) 115vw, 720px"


def rellenar_test(html, catalogo):
    """Escribe en la página del test la foto de inicio y su precarga, entre sus
    marcas: así la sombra sigue al recorte sin copiarla a mano. Sin recorte, la
    foto de siempre."""
    item = catalogo.get(ARBOL_APERTURA) or {}
    src = item.get("recorte")
    piso = piso_recorte(src) if src else ""
    alt = esc(f'{item.get("nombre", "Bonsái")} en su maceta de barro')
    if piso:
        precarga = (f'  <link rel="preload" as="image" href="{esc(src)}" imagesrcset="{esc(srcset_recorte(src))}" '
                    f'imagesizes="{TAMANOS_INICIO_TEST}" fetchpriority="high">')
        foto = (f'      <div class="t-inicio-foto {clase_recorte(src)}"{piso}>\n'
                f'        <img src="{esc(src)}" srcset="{esc(srcset_recorte(src))}" sizes="{TAMANOS_INICIO_TEST}" '
                f'width="{RECORTE_LADO}" height="{RECORTE_LADO}" alt="{alt}" fetchpriority="high">\n'
                '      </div>')
    else:
        src = esc(item.get("imagen") or "Images/productos/juniperus-shakan/1-principal.webp")
        precarga = f'  <link rel="preload" as="image" href="{src}" fetchpriority="high">'
        foto = (f'      <div class="t-inicio-foto">\n'
                f'        <img src="{src}" width="1080" height="1080" alt="{alt}" fetchpriority="high">\n'
                '      </div>')
    for marca, bloque in (("foto-precarga", precarga), ("foto-inicio", foto)):
        ini = html.find(f"<!-- {marca}:inicio")
        fin = html.find(f"<!-- {marca}:fin -->")
        if ini < 0 or fin < ini:
            sys.exit(f"encuentra-tu-bonsai.html no tiene las marcas {marca}: la foto quedaría vieja")
        abre = html.index("-->", ini) + len("-->")
        sangria = html[html.rfind("\n", 0, fin) + 1:fin]
        html = html[:abre] + "\n" + bloque + "\n" + sangria + html[fin:]
    return html


# El trío del Set, en cm: cuánto se tapan las copas, cuánto más atrás va el del
# centro, cuánto más adelante el de la derecha y dónde empieza la mesa
SOLAPE, ATRAS, ADELANTE, MESA_TRIO = 5, 2.5, .8, 5.5


def escena_trio(pid, catalogo, cortos, etiqueta="figure", clase="", portada=False):
    """Los árboles de un conjunto juntos sobre una mesa, a escala por su altura
    del catálogo (con maceta). El primero va al centro y un poco atrás. Son los
    mismos recortes de las fichas: aquí no se crea ninguna imagen. "" si falta
    algo para componerlo."""
    ids = catalogo.get(pid, {}).get("piezas") or []
    piezas = []
    for i in ids:
        src = catalogo.get(i, {}).get("recorte")
        piso = piso_recorte(src) if src else ""
        cm = precio_num(catalogo.get(i, {}).get("altura", ""))
        v = dict(re.findall(r"--(cx|w|alto|bajo|pie|sombra):(.+?)(?=;--|\"$)", piso))
        if "sombra" not in v or not cm:
            return ""
        cx, w, alto, pie = (float(v[n]) for n in ("cx", "w", "alto", "pie"))
        s = float(cm) / alto  # cm que mide el lienzo entero
        piezas.append({"id": i, "src": src, "s": s, "cx": cx * s, "medio": w * s / 2,
                       "arriba": alto * s, "pie": pie * s, "sombra": v["sombra"]})
    if len(piezas) != 3:
        return ""
    centro, izq, der = piezas
    centro.update(x=0, y=-ATRAS)
    izq.update(x=-(centro["medio"] + izq["medio"] - SOLAPE), y=0)
    der.update(x=centro["medio"] + der["medio"] - SOLAPE, y=ADELANTE)
    a = min(p["x"] - p["medio"] for p in piezas)
    b = max(p["x"] + p["medio"] for p in piezas)
    alto = max(p["arriba"] - p["y"] for p in piezas)
    nombres = [nombre_corto(p["id"], catalogo[p["id"]], cortos) for p in piezas]
    partes = []
    for p in piezas:
        sitio = (f'--x:{p["x"] - (a + b) / 2 - p["cx"]:.2f};--y:{p["y"] - p["pie"]:.2f};'
                 f'--s:{p["s"]:.2f}')
        partes.append(f'<span style="{sitio};--sombra:{p["sombra"]}"></span>')
        delante = ' class="delante"' if p["y"] >= 0 else ""
        tamanos = "(max-width: 900px) 70vw, 520px" if portada else TAMANOS_TRIO_TARJETA
        partes.append(f'<img{delante} {fuente_anuncio(p["src"], portada, tamanos)} '
                      f'width="{RECORTE_LADO}" height="{RECORTE_LADO}" alt="" style="{sitio}" decoding="async">')
    return (f'<{etiqueta} class="{clase}rincon trio es-recorte" role="img" '
            f'aria-label="Bonsáis {esc(lista_natural(nombres))} en sus macetas" '
            f'style="--w:{b - a:.2f};--alto:{alto:.2f};--bajo:{ADELANTE};--fondo:{MESA_TRIO};--lleno:94cqw">'
            + "".join(partes) + f"</{etiqueta}>")


def fuente_anuncio(src, portada, tamanos):
    """La de la primera pantalla, con prioridad. Las de las tarjetas, sin lazy
    (si no, se ve un momento la sombra sin árbol) y detrás de la principal; el
    navegador elige la copia según la pantalla."""
    grande = src if portada else srcset_recorte(src).split()[0]
    return (f'srcset="{esc(srcset_recorte(src))}" sizes="{tamanos}" src="{esc(grande)}" '
            f'loading="eager" fetchpriority="{"high" if portada else "low"}"')


def escena_anuncio(pid, catalogo, cortos, etiqueta="figure", clase="", alt="", portada=False):
    """El rincón de un producto en una página de anuncio: su recorte, o el trío
    si es un conjunto. "" si no tiene con qué."""
    src = catalogo.get(pid, {}).get("recorte")
    piso = piso_recorte(src) if src else ""
    if not piso:
        return escena_trio(pid, catalogo, cortos, etiqueta, clase, portada)
    tamanos = TAMANOS_RINCON_FICHA if portada else TAMANOS_RINCON_ANUNCIO
    return (f'<{etiqueta} class="{clase}{clase_recorte(src)}"{piso}>'
            f'<img {fuente_anuncio(src, portada, tamanos)} width="{RECORTE_LADO}" '
            f'height="{RECORTE_LADO}" alt="{esc(alt)}" decoding="async"></{etiqueta}>')


def srcset_recorte(src):
    chica = re.sub(r"\.webp$", "-480.webp", src)
    return f"{chica} 480w, {src} {RECORTE_LADO}w"


def img_recorte(src, alt, tamanos, raiz=""):
    ruta = raiz + src
    return (f'<img src="{esc(ruta)}" srcset="{esc(raiz + srcset_recorte(src).replace(", ", ", " + raiz))}" '
            f'sizes="{tamanos}" width="{RECORTE_LADO}" height="{RECORTE_LADO}" alt="{esc(alt)}" '
            f'onerror="this.remove()" loading="lazy" decoding="async">')


def tarjeta_home(item, pagina, vendido=False, altura="", rincon=False):
    """Una tarjeta del catálogo, como la arma renderCatalog() en app.js: foto
    4:5, nombre corto, frase, altura y luz, precio y un botón. La etiqueta solo
    sale si el árbol ya no está: "Disponible" no dice nada.

    La foto es la de la pared verde; con rincon=True (las fichas), el recorte
    en su rincón blanco o, si no tiene, su foto normal.
    """
    nombre = esc(item.get("nombreCorto") or item["nombre"])
    badge = ""
    if vendido:
        texto = item.get("badgeTexto", "")
        badge = (
            f'\n              <span class="badge sold">'
            f'{esc(texto if VENDIDO.search(texto) else "Agotado")}</span>'
        )
    shot, piso = "shot", ""
    if rincon and item.get("recorte"):
        shot = f"shot {clase_recorte(item['recorte'])}"
        piso = piso_recorte(item["recorte"])
        imagen = img_recorte(item["recorte"], item.get("nombreCorto") or item["nombre"], TAMANOS_RINCON_TARJETA, "/")
    else:
        src = (not rincon and item.get("fotoTarjeta")) or item["imagen"]
        imagen = (
            f'<img src="{esc(src)}" alt="{nombre}" '
            f'sizes="{TAMANOS_TARJETA}" onerror="this.remove()" loading="lazy" decoding="async">'
        )

    if pagina:
        foto = f"""<a class="{shot}"{piso} href="{pagina}" aria-label="Ver {nombre}">
              {imagen}{badge}
            </a>"""
        titulo = f'<h3><a href="{pagina}">{nombre}</a></h3>'
    else:
        foto = f"""<div class="{shot}"{piso}>
              {imagen}{badge}
            </div>"""
        titulo = f"<h3>{nombre}</h3>"

    # La misma condición que en renderCatalog(): sin vender y con precio
    boton = ""
    se_vende = not vendido and precio_num(item["precio"]) > 0
    if se_vende and es_coordinada(item):
        boton = (f'<a class="btn btn-primary" href="{esc(enlace_coordinar(item))}" target="_blank" '
                 f'rel="noopener">{BOTON_COORDINAR}</a>')
    elif se_vende:
        boton = (f'<button type="button" class="btn btn-primary" data-agregar="{esc(item["id"])}">'
                 f"Agregar</button>")

    datos = f'<span class="altura">{esc(altura)}</span>' if altura else ""
    if item.get("luz"):
        datos += f'<span class="luz">{esc(item["luz"])}</span>'
    frase = f'\n              <p class="frase">{esc(item["fraseTarjeta"])}</p>' if item.get("fraseTarjeta") else ""
    # El Set va de borde a borde en el teléfono
    clase = "bonsai-card es-set" if item.get("piezas") else "bonsai-card"
    incluido = "<span>envío incluido</span>" if precio_num(item["precio"]) > 0 else ""

    return f"""          <article class="{clase}">
            {foto}
            <div class="info">
              {titulo}{frase}
              <p class="datos">{datos}</p>
              <div class="compra">
                <div class="price"><b>{esc(item["precio"])}</b>{incluido}</div>
                <div class="buy">{boton}</div>
              </div>
            </div>
          </article>"""


# --- Datos estructurados del catálogo, en la home ---
#
# Antes los inyectaba app.js al cargar, y como app.js va en todas las páginas,
# cada ficha y cada artículo acababan declarando a Google la lista entera de
# bonsáis. Ahora van escritos en index.html, y solo ahí.

INICIO_SCHEMA = "<!-- schema-catalogo:inicio -->"
FIN_SCHEMA = "<!-- schema-catalogo:fin -->"

def schema_catalogo(items, enlaces):
    """El ItemList de los bonsáis publicados. Cada uno apunta a su ficha si la tiene."""
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "item": {
                    "@type": "Product",
                    "name": item["nombre"],
                    "image": SITIO + item["imagen"].lstrip("/"),
                    "description": item.get("descripcion", ""),
                    "category": "Para empezar" if item["categoria"] == "entrada" else "De colección",
                    "brand": {"@type": "Brand", "name": "DecoGarden"},
                    "offers": {
                        "@type": "Offer",
                        "priceCurrency": "USD",
                        "price": precio_schema(item["precio"]),
                        "url": SITIO + (enlaces[item["id"]].lstrip("/")
                                        if item["id"] in enlaces else "#catalogo"),
                        "shippingDetails": {
                            "@type": "OfferShippingDetails",
                            # El envío va incluido en el precio
                            "shippingRate": {"@type": "MonetaryAmount", "value": "0", "currency": "USD"},
                            "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "EC"},
                        },
                    },
                },
            }
            for i, item in enumerate(items, start=1)
        ],
    }


def bloque_schema_catalogo(catalogo, enlaces):
    items = [p for p in catalogo.values() if tarjeta_valida(p)]
    datos = json.dumps(schema_catalogo(items, enlaces), ensure_ascii=False, indent=2)
    datos = "\n".join("  " + linea for linea in datos.replace("</", "<\\/").splitlines())
    return f'{INICIO_SCHEMA}\n  <script type="application/ld+json">\n{datos}\n  </script>\n  {FIN_SCHEMA}'


def escribir_catalogo_home(catalogo, enlaces, cortos):
    """Escribe en index.html las tarjetas que la home muestra al abrir.

    Va entre las marcas catalogo:inicio y catalogo:fin. Solo escribe si algo
    cambió: la fecha de index.html es el lastmod de la home en el sitemap.
    Devuelve cuántas tarjetas escribió, o None si index.html no tiene las marcas.
    """
    index = PUBLICO / "index.html"
    antes = index.read_text(encoding="utf-8")
    inicio = antes.find(INICIO_CATALOGO)
    fin = antes.find(FIN_CATALOGO)
    if inicio < 0 or fin < inicio:
        return None

    # La marca de inicio es un comentario de varias líneas: se conserva entero
    cierre = antes.index("-->", inicio) + len("-->")
    visibles = [p for p in catalogo.values() if tarjeta_valida(p)][:TARJETAS_HOME]
    tarjetas = "\n".join(
        tarjeta_home(p, enlaces.get(p["id"]), esta_vendido(p, catalogo),
                     altura_tarjeta(p, catalogo)) for p in visibles
    )

    despues = antes[:cierre] + "\n" + tarjetas + "\n          " + antes[fin:]

    # Y los datos estructurados de todo el catálogo, en el <head>
    i, f = despues.find(INICIO_SCHEMA), despues.find(FIN_SCHEMA)
    if i < 0 or f < i:
        print(f"  ! index.html no tiene las marcas {INICIO_SCHEMA}: schema del catálogo sin escribir")
    else:
        despues = despues[:i] + bloque_schema_catalogo(catalogo, enlaces) + despues[f + len(FIN_SCHEMA):]

    despues = fotos.completar(rellenar_home(despues, catalogo, cortos))

    if despues != antes:
        index.write_text(despues, encoding="utf-8")
    return len(visibles)


def main():
    for ruta in (PLANTILLA, PRODUCTOS, CATALOGO):
        if not ruta.exists():
            sys.exit(f"Falta el archivo {ruta.name}")

    for nombre in cambiar_dominio():
        print(f"  ACT {nombre} (dominio de rutas.py)")
    for nombre in pegar_cabecera():
        print(f"  ACT {nombre} (cabecera común)")
    for nombre in pegar_pie():
        print(f"  ACT {nombre} (pie común)")
    for nombre in pegar_pedido():
        print(f"  ACT {nombre} (ventana del pedido)")

    productos = leer_json(PRODUCTOS)
    # Solo el catálogo publicado llega a las plantillas: así el filtro se aplica
    # de una vez a la ficha, a los relacionados y a lo que se puede pedir.
    por_id = {p["id"]: p for p in leer_json(CATALOGO)}
    catalogo = {pid: p for pid, p in por_id.items() if esta_publicado(p, por_id)}

    paginas = {k: v for k, v in productos.items() if not k.startswith("_")}

    # Antes que las páginas: las necesitan para su srcset
    rehechas = fotos.actualizar()
    if rehechas:
        print(f"  OK  copias pequeñas de {rehechas} foto(s)")

    ocultos = [pid for pid in paginas if pid not in catalogo]

    # Mapa id -> archivo, para que los "relacionados" enlacen a su página si existe.
    con_pagina = {
        pid: f"{CARPETA_BONSAIS}/{datos.get('slug', pid)}.html" for pid, datos in paginas.items()
    }

    print(f"Generando {len(paginas) - len(ocultos)} página(s) de producto"
          + (f", {len(ocultos)} oculta(s)" if ocultos else "") + "...\n")
    # Nombre corto de cada pieza, para las filas del pedido.
    cortos = {
        pid: datos.get("nombreCorto")
        for pid, datos in paginas.items()
        if datos.get("nombreCorto")
    }

    # La ficha de un bonsái oculto se retira del disco. Se puede: estos archivos
    # se regeneran enteros en cada ejecución. Dejarla sería peor que borrarla,
    # porque Cloudflare la seguiría sirviendo en su URL aunque ya no la enlace
    # nadie, y Google la conservaría indexada desde el sitemap anterior.
    for pid in ocultos:
        ficha = PUBLICO / con_pagina[pid]
        if ficha.exists():
            ficha.unlink()
            print(f"  DEL {ficha.name} (oculto en catalog.json)")

    # Las fichas con la URL antigua (producto-x.html en la raíz) se retiran:
    # ahora viven en bonsais/, y _redirects lleva a quien llegue por la vieja.
    for vieja in sorted(PUBLICO.glob("producto-*.html")):
        vieja.unlink()
        print(f"  DEL {vieja.name} (ahora en /{CARPETA_BONSAIS}/)")

    creados, cambiados = [], []
    for pid, datos in paginas.items():
        if pid in ocultos:
            continue
        resultado = generar(pid, datos, catalogo, con_pagina)
        if resultado:
            archivo, cambio = resultado
            creados.append(archivo)
            if cambio:
                cambiados.append(archivo)
            print(f"  {'ACT' if cambio else ' = '} {archivo}")

    # Antes que los enlaces: solo se enlaza la página que de verdad se escribió
    anuncios, anuncios_cambiados = generar_anuncios(por_id, cortos)

    # Mapa que lee app.js para enlazar las tarjetas del catálogo a su página.
    solo_creados = {
        pid: f"/{ruta_publica(arch)}"
        for pid, arch in con_pagina.items()
        if arch in creados
    }
    solo_creados.update(enlaces_de_conjuntos(catalogo))
    PAGINAS.write_text(
        json.dumps(solo_creados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"  OK  paginas.json ({len(solo_creados)} enlace(s))")

    rincones = rincon_datos(catalogo)
    escribir_si_cambia(RINCONES, json.dumps(rincones, ensure_ascii=False, indent=1) + "\n")
    print(f"  OK  rincones.json ({len(rincones)} bonsái(s))")

    tienda = datos_tienda(por_id, solo_creados, cortos)
    escribir_si_cambia(TIENDA, json.dumps(tienda, ensure_ascii=False, indent=1) + "\n")
    print(f"  OK  tienda.json ({len(tienda['productos'])} producto(s))")

    # Antes de sellar: el sellado vuelve a leer index.html del disco
    tarjetas = escribir_catalogo_home(catalogo, solo_creados, cortos)
    if tarjetas is None:
        sys.exit("index.html no tiene las marcas catalogo:inicio/fin: ni el catálogo ni los bonsáis "
                 "de la portada se pueden actualizar")
    else:
        print(f"  OK  index.html ({tarjetas} tarjeta(s) del catálogo)")

    pagina_test = PUBLICO / "encuentra-tu-bonsai.html"
    if escribir_si_cambia(pagina_test, rellenar_test(pagina_test.read_text(encoding="utf-8"), catalogo)):
        print("  ACT encuentra-tu-bonsai.html (foto de inicio)")

    selladas = sellar_paginas_a_mano()
    for nombre in selladas:
        print(f"  ACT {nombre} (assets sellados)")

    escribir_sitemap(creados + anuncios, cambiados + anuncios_cambiados)
    print("  OK  sitemap.xml")

    total = escribir_redirecciones(creados)
    print(f"  OK  _redirects ({total} URL(s) antiguas)")

    sin_cambio = len(creados) - len(cambiados)
    print(f"\nListo: {len(cambiados)} actualizada(s), {sin_cambio} sin cambios.")


def articulos_publicados():
    """Los artículos que están en línea: publicados y con su página en disco."""
    return [
        post for post in leer_articulos()
        if not post.get("borrador")
        and (PUBLICO / CARPETA_BLOG / f"{post['slug']}.html").is_file()
    ]


INICIO_REDIRECCIONES = "# --- URLs antiguas: las escribe generar_productos.py, no las edites ---"
FIN_REDIRECCIONES = "# --- fin de las URLs antiguas ---"


def escribir_redirecciones(fichas):
    """Las URLs antiguas llevan a las nuevas con un 301, en _redirects.

    Hasta octubre de 2026 las fichas eran /producto-x y los artículos /blog-x.
    Esos enlaces ya circulan por WhatsApp, Instagram, anuncios y el índice de
    Google: el 301 los lleva a la nueva y le dice a Google que el cambio es
    definitivo, así la página conserva lo que ya había ganado.

    Se escriben entre dos marcas y se rehacen en cada ejecución; lo demás del
    archivo es tuyo y no se toca. Van todas las páginas actuales, también las
    que nacieron después del cambio: una regla de más no hace daño.
    """
    lineas = [INICIO_REDIRECCIONES]
    for archivo in sorted(fichas):
        nueva = "/" + ruta_publica(archivo)
        slug = nueva.rsplit("/", 1)[1]
        lineas += [f"/producto-{slug}  {nueva}  301", f"/producto-{slug}.html  {nueva}  301"]
    for post in articulos_publicados():
        nueva = f"/{CARPETA_BLOG}/{post['slug']}"
        lineas += [f"/blog-{post['slug']}  {nueva}  301", f"/blog-{post['slug']}.html  {nueva}  301"]
    # /bonsais a secas no es una página: lleva al catálogo de la home.
    lineas += [f"/{CARPETA_BONSAIS}  /#catalogo  302", f"/{CARPETA_BONSAIS}/  /#catalogo  302"]
    lineas.append(FIN_REDIRECCIONES)
    bloque = "\n".join(lineas)

    actual = REDIRECCIONES.read_text(encoding="utf-8") if REDIRECCIONES.exists() else ""
    patron = re.compile(re.escape(INICIO_REDIRECCIONES) + r".*?" + re.escape(FIN_REDIRECCIONES), re.S)
    if patron.search(actual):
        nuevo = patron.sub(lambda _: bloque, actual)
    else:
        nuevo = actual.rstrip("\n") + "\n\n" + bloque + "\n"
    if nuevo != actual:
        REDIRECCIONES.write_text(nuevo, encoding="utf-8")
    return sum(1 for ln in lineas if ln.endswith(" 301")) // 2


def _git(*argumentos):
    """La salida de un git en la raíz del proyecto, o None si no hay git."""
    try:
        r = subprocess.run(
            ["git", *argumentos], cwd=RAIZ, capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return r.stdout.strip()


def fecha_pagina_a_mano(ruta, loc, previas, hoy):
    """El lastmod de una página que no genera este script (la home, las legales).

    Antes salía de la fecha del archivo en disco, que miente con facilidad: un
    clon, un checkout o restaurar una copia la ponen a hoy sin que la página
    haya cambiado. Ahora se le pregunta a git:

      - Si la página cambió desde el último commit, cambió hoy.
      - Si no, se queda la fecha que ya tenía el sitemap: es la que se calculó
        cuando cambió de verdad. Así un clon nuevo da el mismo sitemap.
      - Si el sitemap todavía no la tenía, la fecha de su último commit.

    Sin git (una copia suelta del proyecto) se vuelve a la fecha del archivo.
    """
    relativa = ruta.relative_to(RAIZ).as_posix()
    estado = _git("status", "--porcelain", "--", relativa)
    if estado is None:
        return date.fromtimestamp(ruta.stat().st_mtime).isoformat()
    if estado:
        return hoy
    if loc in previas:
        return previas[loc]
    return _git("log", "-1", "--format=%cs", "--", relativa) or hoy


def escribir_sitemap(archivos, cambiados):
    """Reescribe sitemap.xml con la home + las páginas de producto.

    lastmod solo avanza para lo que realmente cambió: si le decimos a Google
    que todo se modificó en cada ejecución, deja de confiar en el dato.
    """
    hoy = date.today().isoformat()
    ruta = SITEMAP

    # Fechas que ya estaban publicadas, para conservarlas.
    # Los sitemaps antiguos declaraban las URLs con .html; se les quita al leer
    # para que el cambio de forma no reinicie todas las fechas de golpe.
    previas = {}
    if ruta.exists():
        xml = ruta.read_text(encoding="utf-8")
        for loc, fecha in re.findall(
            r"<loc>\s*(.*?)\s*</loc>\s*<lastmod>\s*(.*?)\s*</lastmod>", xml, re.S
        ):
            previas[loc.removesuffix(".html")] = fecha

    def fecha_de(loc, cambio):
        if cambio or loc not in previas:
            return hoy
        return previas[loc]

    # La home no la genera este script (solo le escribe partes): su fecha, de git
    urls = [(SITIO, fecha_pagina_a_mano(PUBLICO / "index.html", SITIO, previas, hoy), "weekly", "1.0")]
    for a in sorted(archivos):
        loc = SITIO + ruta_publica(a)
        urls.append((loc, fecha_de(loc, a in cambiados), "monthly", "0.8"))

    # Páginas legales: se escriben a mano, así que su fecha también sale de git
    for legal in ("privacidad.html", "terminos.html"):
        ruta_legal = PUBLICO / legal
        if not ruta_legal.exists():
            continue
        loc = SITIO + ruta_publica(legal)
        urls.append((loc, fecha_pagina_a_mano(ruta_legal, loc, previas, hoy), "yearly", "0.3"))

    # El blog: la fecha sale de blog.json, no del archivo en disco.
    #
    # La fecha del archivo miente con demasiada facilidad: un clone, un checkout
    # o restaurar una copia la ponen a hoy sin que el artículo haya cambiado una
    # coma, y el sitemap acaba diciéndole a Google que revisara algo que está
    # igual. El dato bueno es "actualizado", que el panel sella cuando de verdad
    # editas el texto. Un retoque del CSS o de la plantilla no mueve esa fecha, y
    # está bien que no la mueva: lo que le importa a Google es si cambió lo que
    # se lee, no cómo se ve.
    publicados = articulos_publicados()
    for post in publicados:
        urls.append((
            SITIO + f"{CARPETA_BLOG}/{post['slug']}",
            post.get("actualizado") or post["fecha"],
            "monthly",
            "0.6",
        ))

    # El índice cambia cuando entra o se toca un artículo, así que su fecha es
    # la más reciente de los que lista. Sin artículos no hay índice que ofrecer.
    if publicados and (PUBLICO / "blog.html").is_file():
        urls.append((
            SITIO + "blog",
            max(p.get("actualizado") or p["fecha"] for p in publicados),
            "weekly",
            "0.7",
        ))

    lineas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, fecha, freq, prio in urls:
        lineas += [
            "  <url>",
            f"    <loc>{loc}</loc>",
            f"    <lastmod>{fecha}</lastmod>",
            f"    <changefreq>{freq}</changefreq>",
            f"    <priority>{prio}</priority>",
            "  </url>",
        ]
    lineas.append("</urlset>")
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
