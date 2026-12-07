#!/usr/bin/env python3
"""
Genera las páginas de producto a partir de:
  - plantillas/producto.html   (el diseño, compartido por todas)
  - datos/productos.json       (el texto propio de cada producto)
  - public/data/catalog.json   (nombre, especie, altura, edad, precio, imagen)

Uso:
    python scripts/generar_productos.py

Crea/actualiza bonsais/<slug>.html (la URL /bonsais/<slug>) por cada producto de
productos.json. No edites esos archivos a mano: se sobrescriben en cada ejecución.

También escribe el sitemap, paginas.json y las redirecciones de las URLs
antiguas (/producto-x y /blog-x) en _redirects.
"""

import io
import json
import re
import subprocess
import sys
from datetime import date
from urllib.parse import quote

try:
    from PIL import Image
except ImportError:  # sin Pillow se sigue publicando, con la imagen genérica
    Image = None

from rutas import (
    RAIZ,
    BLOG, CARPETA_BLOG, CARPETA_BONSAIS, CATALOGO, ENVIOS as RUTA_ENVIOS,
    IMAGENES_PRODUCTOS, PAGINAS, PLANTILLAS, PRODUCTOS, PUBLICO, REDIRECCIONES,
    SITEMAP, SITIO, CANAL_WHATSAPP,
)
from comun import (
    esc, escribir_si_cambia, html_seguro, json_en_html, leer_json, renderizar, ruta_publica,
)
from sellado import cambiar_dominio, pegar_pie, rutas_absolutas, sellar_assets

PLANTILLA = PLANTILLAS / "producto.html"

# Canal de WhatsApp del pie de página. Mientras esté vacío, la columna no se
# imprime: mejor un pie de tres columnas que un botón que no lleva a ninguna
# parte. Pega aquí la URL del canal (https://whatsapp.com/channel/...).

PLANTILLA_CANAL = """      <div>
        <h4>Árboles nuevos cada temporada</h4>
        <p class="canal-texto">Sigue el canal y te aviso cuando llega un lote nuevo al vivero. No es un grupo: nadie
          ve tu número y nadie puede escribir ahí más que yo.</p>
        <a class="canal-btn" href="{url}" target="_blank" rel="noopener">
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path
              d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2 22l5.25-1.38c1.45.79 3.08 1.21 4.79 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2m0 18.15c-1.53 0-3.03-.41-4.34-1.19l-.31-.18-3.12.82.83-3.04-.2-.32a8.19 8.19 0 0 1-1.26-4.35c0-4.54 3.7-8.23 8.24-8.23 2.2 0 4.27.86 5.82 2.42a8.18 8.18 0 0 1 2.41 5.82c0 4.54-3.7 8.23-8.24 8.23" />
          </svg>
          Seguir el canal
        </a>
      </div>
"""

CHECK_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" '
    'aria-hidden="true">\n              <path d="M20 6 9 17l-5-5" />\n            </svg>'
)

# Fondos de las tarjetas "Por qué este árbol", en orden.
FONDOS_PORQUE = [
    ("var(--pine)", "#D7E8C4"),
    ("var(--pine-light)", "#EAF3E5"),
    ("var(--pine-soft)", "#E2EFE6"),
]


def leer_articulos():
    """Los artículos de blog.json, o nada si todavía no hay blog."""
    if not BLOG.is_file():
        return []
    datos = leer_json(BLOG)
    posts = datos.get("posts", []) if isinstance(datos, dict) else datos
    return [p for p in posts if p.get("slug") and p.get("fecha")]


def esta_publicado(producto):
    """Un bonsái se publica salvo que se diga lo contrario.

    "activo": false en catalog.json lo saca del sitio sin borrar sus datos: no
    se le genera ficha, no entra en el sitemap ni en paginas.json, y desaparece
    de los relacionados y de las piezas sumables de la pasarela. Sirve para
    preparar un árbol con calma —las fotos, el texto— y encenderlo cuando esté
    listo. Que la ausencia del campo signifique publicado evita tener que marcar
    uno por uno los que ya estaban en línea.
    """
    return not producto or producto.get("activo") is not False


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


def generar_og(pid, origen):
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
    # que esto solo lima el borde largo.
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


def bloque_galeria(producto, galeria):
    """Construye el visor + miniaturas. Si no hay fotos propias,
    usa la foto única de catalog.json."""
    if not galeria:
        galeria = [{"src": producto["imagen"], "alt": producto["nombre"]}]

    medios, miniaturas = [], []
    for i, item in enumerate(galeria):
        es_video = item.get("tipo") == "video"
        activo = i == 0
        clases = "gallery-media" + (" gallery-shot" if not es_video else "")
        if activo:
            clases += " is-active"
        oculto = "" if activo else " hidden"
        alt = esc(item.get("alt", producto["nombre"]))

        if es_video:
            poster = f' poster="{esc(item["poster"])}"' if item.get("poster") else ""
            medios.append(
                f'          <video class="{clases}" src="{esc(item["src"])}"{poster} '
                f'controls playsinline preload="metadata"{oculto}></video>'
            )
            # La miniatura del video usa el poster; si no hay, queda el ícono de play
            fondo = (
                f'<img src="{esc(item["poster"])}" alt="" loading="lazy">'
                if item.get("poster")
                else ""
            )
            miniaturas.append(
                f'          <button type="button" class="gallery-thumb is-video'
                f'{" active" if activo else ""}" aria-label="Ver video: {alt}">'
                f"{fondo}"
                f'<span class="play-badge" aria-hidden="true">'
                f'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7Z"/></svg>'
                f"</span></button>"
            )
        else:
            carga = (
                ' loading="eager" fetchpriority="high"' if activo else ' loading="lazy"'
            )
            medios.append(
                f'          <img class="{clases}" src="{esc(item["src"])}" '
                f'alt="{alt}"{carga}{oculto}>'
            )
            miniaturas.append(
                f'          <button type="button" class="gallery-thumb'
                f'{" active" if activo else ""}" aria-label="Ver foto: {alt}">'
                f'<img src="{esc(item["src"])}" alt="" loading="lazy"></button>'
            )

    # El contador solo tiene sentido con más de un medio
    contador = (
        f'          <span class="counter"><span class="counter-actual">1</span> / {len(galeria)}</span>\n'
        if len(galeria) > 1
        else ""
    )

    # Con una sola foto mostramos el recuadro "Pronto" invitando a que haya más
    pronto = (
        '          <div class="more-slot">\n'
        '            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">\n'
        '              <line x1="12" y1="5" x2="12" y2="19" />\n'
        '              <line x1="5" y1="12" x2="19" y2="12" />\n'
        "            </svg>\n"
        "            <span>Pronto</span>\n"
        "          </div>"
        if len(galeria) == 1
        else ""
    )

    zoom = (
        '          <button type="button" class="gallery-zoom" aria-label="Ampliar foto">\n'
        '            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">\n'
        '              <circle cx="11" cy="11" r="7" />\n'
        '              <line x1="21" y1="21" x2="16.65" y2="16.65" />\n'
        '              <line x1="8" y1="11" x2="14" y2="11" />\n'
        '              <line x1="11" y1="8" x2="11" y2="14" />\n'
        "            </svg>\n"
        "          </button>"
    )

    # Flechas para pasar de un medio a otro. Con uno solo no hay a dónde ir, así que
    # no se imprimen: un control que no lleva a ninguna parte estorba más de lo que ayuda.
    flechas = (
        """          <button type="button" class="gallery-nav prev" aria-label="Foto anterior">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true">
              <path d="m15 18-6-6 6-6" />
            </svg>
          </button>
          <button type="button" class="gallery-nav next" aria-label="Foto siguiente">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true">
              <path d="m9 18 6-6-6-6" />
            </svg>
          </button>"""
        if len(galeria) > 1
        else ""
    )

    partes = [
        '        <div class="main-shot">',
        contador.rstrip("\n") if contador else None,
        "\n".join(medios),
        flechas if flechas else None,
        zoom,
        "        </div>",
        '        <div class="thumbs">',
        "\n".join(miniaturas),
        pronto if pronto else None,
        "        </div>",
    ]
    return "\n".join(p for p in partes if p)


def bloque_beneficios(beneficios):
    partes = []
    for texto in beneficios:
        partes.append(
            f"          <li>\n            {CHECK_SVG}\n            {esc(texto)}\n          </li>"
        )
    return "\n".join(partes)


def bloque_specs(producto, specs_extra):
    filas = [
        ("Altura", producto.get("altura", "")),
        ("Edad", producto.get("edad", "")),
        ("Especie", producto.get("especie", "")),
    ]
    filas += list(specs_extra.items())
    return "\n".join(
        f"          <div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>"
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
HORA_CORTE = ENTREGA.get("horaCorte", "")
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

# Todas las ciudades a las que se envía, con sus puntos de retiro. Quito también
# entra: que ahí haya entrega a domicilio no quita que alguien prefiera pasar a
# recogerlo cuando le venga bien, en vez de esperar en casa.
OFICINAS = {
    c: ENVIOS.get("oficinas", {}).get(c, [])
    for c in ENVIOS.get("ciudades", [])
    if ENVIOS.get("oficinas", {}).get(c)
}
ENTREGA_RESUMEN = (
    f"a domicilio en {DOMICILIO_TXT}, o a la oficina de {TRANSPORTISTA} de tu "
    f"ciudad en el resto del país"
)


def precio_num(precio):
    """"$30,99" -> 30.99. La pasarela recibe ya el número (pieza_js) y el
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


def nota_envio():
    return f"El envío ya está incluido en el precio: llega {ENTREGA_RESUMEN}."


VENDIDO = re.compile(r"vendid|agotad|reservad", re.I)


def nombre_corto(pid, producto, cortos):
    """El nombre que cabe en una fila del pedido, sin el "Bonsái" de adelante."""
    return cortos.get(pid) or re.sub(r"^Bons[aá]i\s+", "", producto["nombre"]).strip()


def nota_pieza(producto):
    """La línea chica bajo el nombre. Si queda una sola pieza, eso es lo que importa."""
    badge = (producto.get("badgeTexto") or "").strip()
    if badge and badge.lower() != "disponible":
        return badge
    partes = [producto.get("especie"), producto.get("altura")]
    return " · ".join(v for v in partes if v) or producto.get("detallePrecio", "")


def pieza_js(pid, producto, cortos):
    return {
        "id": pid,
        "nombre": nombre_corto(pid, producto, cortos),
        "precio": precio_num(producto["precio"]),
        "imagen": producto["imagen"],
        "nota": nota_pieza(producto),
    }


def bloque_sumables(pid, catalogo, cortos):
    """El resto del catálogo disponible, para que el pedido pueda crecer.

    Sin esto la pasarela solo sabe vender una pieza, y quien quiere uno para
    regalar y otro para su casa tendría que pedir dos veces. Van ordenados de
    menor a mayor precio.
    """
    lista = [
        pieza_js(otro, prod, cortos)
        for otro, prod in catalogo.items()
        if otro != pid and not VENDIDO.search(prod.get("badgeTexto") or "")
    ]
    lista.sort(key=lambda p: p["precio"])
    return lista


def opciones_ciudad():
    """El desplegable de ciudades, escrito en el HTML y no pintado por JS.

    Quien llega con la conexión a medias o con el JavaScript bloqueado sigue
    viendo a qué ciudades enviamos, que es una de las primeras cosas que se
    pregunta alguien que compra una planta viva por internet.
    """
    partes = ['          <option value="">Elige tu ciudad…</option>']
    for ciudad in sorted(OFICINAS):
        partes.append(
            f'          <option value="{esc(ciudad)}">{esc(ciudad)}</option>'
        )
    return "\n".join(partes)


def bloque_badge(badge):
    """El badge manual manda; si no hay, se muestra la regla de envío."""
    return f'          <span class="save-tag">{esc(badge or etiqueta_envio())}</span>'


def bloque_porque(tarjetas):
    partes = []
    for i, tarjeta in enumerate(tarjetas):
        fondo, color_p = FONDOS_PORQUE[i % len(FONDOS_PORQUE)]
        partes.append(
            f'        <div class="why-card" style="background:{fondo}">\n'
            f'          <div class="n" style="background:var(--paper);color:var(--pine)">{i + 1:02d}</div>\n'
            f'          <h3 style="color:#F3F0E6">{esc(tarjeta["titulo"])}</h3>\n'
            f'          <p style="color:{color_p}">{esc(tarjeta["texto"])}</p>\n'
            f"        </div>"
        )
    return "\n".join(partes)


def bloque_cuidado(filas):
    partes = []
    for i, fila in enumerate(filas):
        invertida = i % 2 == 1
        clase = "care-row reverse" if invertida else "care-row"
        foto = (
            f'        <div class="care-photo">{esc(fila["foto"])}<br>(pendiente)</div>'
        )
        texto = (
            f"        <div>\n"
            f'          <span class="tag-label">{esc(fila["etiqueta"])}</span>\n'
            f"          <h3>{esc(fila['titulo'])}</h3>\n"
            f"          <p>{esc(fila['texto'])}</p>\n"
            f"        </div>"
        )
        interior = f"{texto}\n{foto}" if invertida else f"{foto}\n{texto}"
        partes.append(f'      <div class="{clase}">\n{interior}\n      </div>')
    return "\n\n".join(partes)


def bloque_relacionados(relacionados, catalogo, con_pagina):
    partes = []
    for entrada in relacionados:
        if isinstance(entrada, str):
            entrada = {"id": entrada}
        pid = entrada["id"]
        prod = catalogo.get(pid)
        if not prod:
            print(f"  ! Relacionado '{pid}' no existe en catalog.json — se omite")
            continue
        nombre = entrada.get("nombre", prod["nombre"])
        pagina = con_pagina.get(pid)
        if not pagina:
            # Cae al catálogo genérico: se pierde justo la intención de quien
            # hizo clic en ese árbol concreto. Vale la pena saberlo.
            print(f"  ! Relacionado '{pid}' no tiene página — su tarjeta caerá en el catálogo")
        destino = f"/{ruta_publica(pagina)}" if pagina else "/#catalogo"
        partes.append(
            f'        <a class="related-card" href="{esc(destino)}" style="text-decoration:none">\n'
            f'          <div class="pic"><img src="{esc(prod["imagen"])}" '
            f'alt="{esc(prod["nombre"])}" loading="lazy"></div>\n'
            f"          <strong>{esc(nombre)}</strong>\n"
            f'          <span>{esc(prod["precio"])}</span>\n'
            f"        </a>"
        )
    return "\n".join(partes)


def bloque_faq(preguntas):
    partes = []
    for i, item in enumerate(preguntas):
        abierto = " open" if i == 0 else ""
        partes.append(
            f"        <details{abierto}>\n"
            f'          <summary>{esc(item["p"])}<span class="plus"></span></summary>\n'
            f"          <p>{esc(item['r'])}</p>\n"
            f"        </details>"
        )
    return "\n".join(partes)


def bloque_canal():
    """La columna del canal de WhatsApp, o nada si todavía no hay canal."""
    if not CANAL_WHATSAPP:
        return ""
    return PLANTILLA_CANAL.format(url=CANAL_WHATSAPP)


# Los textos de productos.json pueden llevar estas marcas (las preguntas
# frecuentes, por ejemplo, hablan de los plazos): así un cambio en envios.json
# llega también a ellos sin tener que repasar ficha por ficha.
MARCAS_EN_TEXTOS = {
    "{{DIAS_DESPACHO}}": DIAS_DESPACHO,
    "{{HORA_CORTE}}": HORA_CORTE,
    "{{PLAZO_DOMICILIO}}": PLAZO_DOMICILIO,
    "{{PLAZO_OFICINA}}": PLAZO_OFICINA,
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


def generar(pid, datos, catalogo, con_pagina, cortos):
    producto = catalogo.get(pid)
    if not producto:
        print(f"  ! '{pid}' no existe en catalog.json — se omite")
        return None

    datos = con_plazos(datos)
    nombre = producto["nombre"]
    precio = producto["precio"]
    archivo = con_pagina[pid]

    h1_partes = datos["h1"]
    h1 = f"{esc(h1_partes[0])} <em>{esc(h1_partes[1])}</em>" if len(h1_partes) > 1 else esc(h1_partes[0])

    eyebrow = " · ".join(
        v for v in (producto.get("especie"), producto.get("altura"), producto.get("edad")) if v
    )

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
        eyebrow=eyebrow,
        precio=precio,
        precio_num=precio_schema(precio),
        envio_tag=etiqueta_envio(),
        envio_nota=nota_envio(),
        envio_total=dinero(precio_num(precio)),
        resumen=datos["resumen"],
        cierre_titulo=datos["cierre"]["titulo"],
        cierre_texto=datos["cierre"]["texto"],
        transportista=TRANSPORTISTA,
        domicilio_txt=DOMICILIO_TXT,
        dias_despacho=DIAS_DESPACHO,
        hora_corte=HORA_CORTE,
        plazo_domicilio=PLAZO_DOMICILIO,
        plazo_oficina=PLAZO_OFICINA,
        h1=html_seguro(h1),
        galeria=html_seguro(bloque_galeria(producto, galeria)),
        beneficios=html_seguro(bloque_beneficios(datos["beneficios"])),
        badge_precio=html_seguro(bloque_badge(datos.get("badgePrecio"))),
        specs=html_seguro(bloque_specs(producto, datos.get("specsExtra", {}))),
        por_que=html_seguro(bloque_porque(datos["porQue"])),
        cuidado=html_seguro(bloque_cuidado(datos["cuidado"])),
        relacionados=html_seguro(bloque_relacionados(
            datos.get("relacionados", []), catalogo, con_pagina
        )),
        faq=html_seguro(bloque_faq(datos["faq"])),
        canal=html_seguro(bloque_canal()),
        ciudades_opciones=html_seguro(opciones_ciudad()),
        # Literales JS (json.dumps escapa comillas y acentos correctamente).
        # Para el píxel de Meta: el nombre y el id del catálogo.
        producto_js=html_seguro(json.dumps(datos.get("nombreCorto", nombre), ensure_ascii=False)),
        id_js=html_seguro(json.dumps(pid, ensure_ascii=False)),
        # Lo que lee assets/js/ficha.js
        ficha_datos=html_seguro(json_en_html({
            "producto": datos.get("nombreCorto", nombre),
            # El pedido arranca con esta pieza y puede crecer con las demás
            "pieza": pieza_js(pid, producto, cortos),
            "sumables": bloque_sumables(pid, catalogo, cortos),
            "oficinas": OFICINAS,
            "domicilio": CIUDADES_DOMICILIO,
            "entrega": {
                "transportista": TRANSPORTISTA,
                "plazoDomicilio": PLAZO_DOMICILIO,
                "plazoOficina": PLAZO_OFICINA,
                "diasDespacho": DIAS_DESPACHO,
                "horaCorte": HORA_CORTE,
            },
        })),
    )

    # La ficha vive en /bonsais/: sin esto, cada Images/... buscaría /bonsais/Images/...
    salida = sellar_assets(rutas_absolutas(salida))
    return archivo, escribir_si_cambia(PUBLICO / archivo, salida)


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
        despues = sellar_assets(antes)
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
# mismo marcado que renderCatalog(); app.js las reemplaza al cargar, para los
# filtros y el "Ver más".

# Tarjetas que se ven antes del "Ver más". Igual que LIMIT en app.js.
TARJETAS_HOME = 6

# Lo que app.js exige para pintar una tarjeta (REQUIRED_FIELDS en app.js).
CAMPOS_TARJETA = ("nombre", "imagen", "categoria", "precio", "whatsappMsg")

INICIO_CATALOGO = "<!-- catalogo:inicio"
FIN_CATALOGO = "<!-- catalogo:fin -->"

WHATSAPP_TARJETA = "https://wa.me/593963136655?text="

FLECHA_SVG = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                  <path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
                </svg>"""

WHATSAPP_SVG = """<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path
                    d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2 22l5.25-1.38c1.45.79 3.08 1.21 4.79 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2m0 18.15c-1.53 0-3.03-.41-4.34-1.19l-.31-.18-3.12.82.83-3.04-.2-.32a8.19 8.19 0 0 1-1.26-4.35c0-4.54 3.7-8.23 8.24-8.23 2.2 0 4.27.86 5.82 2.42a8.18 8.18 0 0 1 2.41 5.82c0 4.54-3.7 8.23-8.24 8.23m4.52-6.16c-.25-.12-1.47-.72-1.69-.81-.23-.08-.39-.12-.56.12-.16.25-.64.81-.79.97-.14.17-.29.19-.54.06-.25-.12-1.05-.39-1.99-1.23-.74-.66-1.23-1.47-1.38-1.72-.14-.25-.02-.38.11-.51.11-.11.25-.29.37-.43.12-.14.16-.25.25-.41.08-.17.04-.31-.02-.43-.06-.12-.56-1.34-.76-1.84-.2-.48-.4-.42-.56-.43-.14 0-.31-.01-.48-.01a.92.92 0 0 0-.66.31c-.23.25-.87.85-.87 2.07 0 1.22.89 2.4 1.01 2.56.12.17 1.75 2.67 4.23 3.74.59.26 1.05.41 1.41.52.59.19 1.13.16 1.56.1.48-.07 1.47-.6 1.68-1.18.21-.58.21-1.07.14-1.18-.06-.1-.22-.16-.47-.28" />
                </svg>"""


def tarjeta_valida(item):
    """La misma condición que isValidCatalogItem() en app.js."""
    if not all(isinstance(item.get(c), str) and item[c].strip() for c in CAMPOS_TARJETA):
        return False
    return item["categoria"] in ("entrada", "coleccion")


def tarjeta_home(item, pagina):
    """Una tarjeta del catálogo, como la arma renderCatalog() en app.js.

    La foto lleva ya la clase "loaded": en la versión de app.js la pone el
    script al cargar la imagen, y sin ella la foto queda invisible (opacity 0).
    """
    nombre = esc(item["nombre"])
    imagen = (
        f'<img class="loaded" src="{esc(item["imagen"])}" alt="{nombre}" '
        f'onerror="this.remove()" loading="lazy" decoding="async">'
    )
    badge = (
        f'<span class="badge {esc(item.get("badgeClass", "ok"))}">'
        f'{esc(item.get("badgeTexto", "Disponible"))}</span>'
    )

    if pagina:
        foto = f"""<a class="shot" href="{pagina}" aria-label="Ver {nombre}">
              {imagen}
              {badge}
            </a>"""
        titulo = f'<h3><a href="{pagina}">{nombre}</a></h3>'
        cta = f"""<a class="btn btn-primary" href="{pagina}">
                Ver bonsái
                {FLECHA_SVG}
              </a>"""
    else:
        foto = f"""<div class="shot">
              {imagen}
              {badge}
            </div>"""
        titulo = f"<h3>{nombre}</h3>"
        # Como encodeURIComponent() de JavaScript
        texto = quote(item["whatsappMsg"], safe="-_.!~*'()")
        cta = f"""<a class="btn btn-primary" href="{WHATSAPP_TARJETA}{texto}" target="_blank" rel="noopener">
                {WHATSAPP_SVG}
                Lo quiero
              </a>"""

    chip = "Para empezar" if item["categoria"] == "entrada" else "De colección"
    meta = " · ".join(esc(item.get(c, "")) for c in ("especie", "altura", "edad"))

    return f"""          <article class="bonsai-card" data-cat="{esc(item["categoria"])}">
            {foto}
            <div class="info">
              <div class="card-tags">
                <span class="chip">{chip}</span>
                <span class="ship-tag free">{etiqueta_envio()}</span>
              </div>
              {titulo}
              <div class="meta">{meta}</div>
              <p class="desc">{esc(item.get("descripcion", ""))}</p>
              <div class="price">{esc(item["precio"])} <small>· {esc(item.get("detallePrecio", ""))}</small></div>
              <div class="buy">
              {cta}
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
NO_DISPONIBLE = re.compile(r"vendid|agotad|reservad", re.I)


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
                        "availability": (
                            "https://schema.org/OutOfStock"
                            if NO_DISPONIBLE.search(item.get("badgeTexto", ""))
                            else "https://schema.org/InStock"
                        ),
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


def escribir_catalogo_home(catalogo, enlaces):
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
    tarjetas = "\n".join(tarjeta_home(p, enlaces.get(p["id"])) for p in visibles)

    despues = antes[:cierre] + "\n" + tarjetas + "\n          " + antes[fin:]

    # Y los datos estructurados de todo el catálogo, en el <head>
    i, f = despues.find(INICIO_SCHEMA), despues.find(FIN_SCHEMA)
    if i < 0 or f < i:
        print(f"  ! index.html no tiene las marcas {INICIO_SCHEMA}: schema del catálogo sin escribir")
    else:
        despues = despues[:i] + bloque_schema_catalogo(catalogo, enlaces) + despues[f + len(FIN_SCHEMA):]

    if despues != antes:
        index.write_text(despues, encoding="utf-8")
    return len(visibles)


def main():
    for ruta in (PLANTILLA, PRODUCTOS, CATALOGO):
        if not ruta.exists():
            sys.exit(f"Falta el archivo {ruta.name}")

    for nombre in cambiar_dominio():
        print(f"  ACT {nombre} (dominio de rutas.py)")
    for nombre in pegar_pie():
        print(f"  ACT {nombre} (pie común)")

    productos = leer_json(PRODUCTOS)
    # Solo el catálogo publicado llega a las plantillas: así el filtro se aplica
    # de una vez a la ficha, a los relacionados y a las piezas de la pasarela.
    catalogo = {p["id"]: p for p in leer_json(CATALOGO) if esta_publicado(p)}

    paginas = {k: v for k, v in productos.items() if not k.startswith("_")}

    ocultos = [pid for pid in paginas if pid not in catalogo]

    # Mapa id -> archivo, para que los "relacionados" enlacen a su página si existe.
    con_pagina = {
        pid: f"{CARPETA_BONSAIS}/{datos.get('slug', pid)}.html" for pid, datos in paginas.items()
    }

    print(f"Generando {len(paginas) - len(ocultos)} página(s) de producto"
          + (f", {len(ocultos)} oculta(s)" if ocultos else "") + "...\n")
    # Nombre corto de cada pieza, para las filas del pedido en la pasarela.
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
        resultado = generar(pid, datos, catalogo, con_pagina, cortos)
        if resultado:
            archivo, cambio = resultado
            creados.append(archivo)
            if cambio:
                cambiados.append(archivo)
            print(f"  {'ACT' if cambio else ' = '} {archivo}")

    # Mapa que lee app.js para enlazar las tarjetas del catálogo a su página.
    solo_creados = {
        pid: f"/{ruta_publica(arch)}"
        for pid, arch in con_pagina.items()
        if arch in creados
    }
    PAGINAS.write_text(
        json.dumps(solo_creados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"  OK  paginas.json ({len(solo_creados)} enlace(s))")

    # Antes de sellar: el sellado vuelve a leer index.html del disco
    tarjetas = escribir_catalogo_home(catalogo, solo_creados)
    if tarjetas is None:
        print("  ! index.html no tiene las marcas catalogo:inicio/fin: catálogo sin escribir")
    else:
        print(f"  OK  index.html ({tarjetas} tarjeta(s) del catálogo)")

    selladas = sellar_paginas_a_mano()
    for nombre in selladas:
        print(f"  ACT {nombre} (assets sellados)")

    escribir_sitemap(creados, cambiados)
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
