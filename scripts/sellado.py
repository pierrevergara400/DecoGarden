"""La huella de contenido de los .css y .js: style.css?v=a1b2c3d4.

Sin esto, el navegador se queda con la copia vieja: cambias el CSS, recargas y
no ves nada. Pasa en local y también tras un despliegue, con quien ya había
visitado la página. Como la huella sale del contenido, la URL solo cambia
cuando el archivo cambia de verdad, así que la caché sigue sirviendo de algo.

Vive en un módulo propio porque la usan los tres generadores: si cada uno
tuviera su copia, a la primera que se desincronizaran las páginas empezarían a
pedir un CSS con la versión equivocada.
"""

import hashlib
import re
from urllib.parse import urlsplit

from rutas import PUBLICO, SITIO

_ENLACE = re.compile(r'(href|src)="([^"?:]+\.(?:css|js))(?:\?v=[0-9a-f]+)?"')

# Una ruta relativa que empieza por una de estas carpetas del sitio, justo
# después de una comilla o de un paréntesis: en atributos (src="Images/..."),
# en JSON y JS dentro de la página ("imagen": "Images/...") y en url(...).
_RELATIVA = re.compile(r'(["\'(])(?=(?:assets|Images|Media|Icons|data)/|manifest\.json)')


def rutas_absolutas(html):
    """Images/x.webp -> /Images/x.webp en toda la página.

    Las fichas y los artículos viven en /bonsais/ y /blog/: desde ahí una ruta
    relativa buscaría /bonsais/Images/x.webp, que no existe. Las rutas del
    catálogo y de las plantillas se escriben relativas (así sirven en la home),
    y esto las fija al generar, estén donde estén: en un src, en el JSON de la
    página o en el Markdown de un artículo. Una URL completa no se toca: ahí
    la carpeta va después de una barra, no de una comilla.
    """
    return _RELATIVA.sub(r"\1/", html)


def sellar_assets(html):
    """Pega la huella a cada href/src local que apunte a un .css o un .js."""

    def reemplazo(m):
        atributo, archivo = m.group(1), m.group(2)
        ruta = PUBLICO / archivo.lstrip("/")
        if not ruta.is_file():
            return m.group(0)
        # Normalizamos los saltos de línea antes de la huella. Con
        # core.autocrlf git escribe CRLF en Windows y LF en el clon que
        # compila Cloudflare: sin esto el mismo archivo daría dos sellos
        # distintos y cada checkout ensuciaría el diff de todas las páginas.
        contenido = ruta.read_bytes().replace(b"\r\n", b"\n")
        huella = hashlib.sha1(contenido).hexdigest()[:8]
        return f'{atributo}="{archivo}?v={huella}"'

    return _ENLACE.sub(reemplazo, html)


# --- El dominio de las páginas escritas a mano ---
#
# Las plantillas llevan {{SITIO}}, pero index.html, las legales, robots.txt y
# un par de scripts se escriben a mano y llevan el dominio en claro (canonical,
# og:url, datos estructurados, la imagen que se comparte de un mensaje de voz).
# Para cambiar de dominio basta con cambiar SITIO en rutas.py: al publicar, esto
# reescribe el dominio viejo en todos ellos.

_CANONICAL = re.compile(r'<link rel="canonical" href="(https?://[^/"]+)/')


def dominio_escrito():
    """El dominio que llevan hoy las páginas a mano: el canonical de la home."""
    m = _CANONICAL.search((PUBLICO / "index.html").read_text(encoding="utf-8"))
    return urlsplit(m.group(1)).netloc if m else None


def archivos_con_dominio():
    """Los archivos publicados que no salen de ningún generador y llevan el dominio."""
    return [
        *sorted(PUBLICO.glob("*.html")),
        PUBLICO / "robots.txt",
        *sorted((PUBLICO / "assets" / "js").glob("*.js")),
    ]


def cambiar_dominio():
    """Pasa las páginas a mano al dominio de rutas.py, si no lo llevan ya.

    La llaman los dos generadores, lo primero de todo: si cambia un .js,
    cambia su sello, y las páginas que se generen después ya tienen que pedir
    el nuevo. El blog va antes que los productos, así que no puede esperar.
    """
    viejo, nuevo = dominio_escrito(), urlsplit(SITIO).netloc
    if not viejo or viejo == nuevo:
        return []
    tocados = []
    for ruta in archivos_con_dominio():
        if not ruta.is_file():
            continue
        antes = ruta.read_text(encoding="utf-8")
        despues = antes.replace(viejo, nuevo)
        if despues != antes:
            ruta.write_text(despues, encoding="utf-8")
            tocados.append(ruta.relative_to(PUBLICO).as_posix())
    return tocados


# --- El pie común de las páginas a mano ---
#
# La home y las legales se escriben a mano, pero su pie es el mismo que el del
# blog: plantillas/parciales/pie.html. Los generadores lo pegan entre estas dos
# marcas, así que para cambiar el pie se cambia el parcial y se publica.

INICIO_PIE = "<!-- pie:inicio"
FIN_PIE = "<!-- pie:fin -->"
PAGINAS_CON_PIE = ("index.html", "encuentra-tu-bonsai.html", "privacidad.html", "terminos.html")


def pegar_pie():
    """Pone el pie común en las páginas a mano que lo llevan. Devuelve cuáles cambió."""
    return _pegar_parcial("parciales/pie.html", INICIO_PIE, FIN_PIE, PAGINAS_CON_PIE)


# --- La ventana del pedido ---
#
# Las plantillas la traen con {% include %}. La home, el test y las legales se
# escriben a mano, así que se les pega igual que el pie.

INICIO_CABECERA = "<!-- cabecera:inicio"
FIN_CABECERA = "<!-- cabecera:fin -->"


def pegar_cabecera():
    """Pone la cabecera común en las páginas a mano. Devuelve cuáles cambió."""
    return _pegar_parcial("parciales/cabecera.html", INICIO_CABECERA, FIN_CABECERA, PAGINAS_CON_PIE)


INICIO_PEDIDO = "<!-- pedido:inicio"
FIN_PEDIDO = "<!-- pedido:fin -->"
PAGINAS_CON_PEDIDO = ("index.html", "encuentra-tu-bonsai.html", "privacidad.html", "terminos.html")


def pegar_pedido():
    """Pone la ventana del pedido en las páginas a mano. Devuelve cuáles cambió."""
    return _pegar_parcial("parciales/pedido.html", INICIO_PEDIDO, FIN_PEDIDO, PAGINAS_CON_PEDIDO)


def _pegar_parcial(parcial, marca_inicio, marca_fin, paginas):
    from comun import renderizar  # aquí, para que sellado.py no exija Jinja a quien solo sella

    # Ya sellado: si no, cada publicación vería la página "cambiada" y la reescribiría
    fragmento = sellar_assets(renderizar(parcial))
    tocadas = []
    for nombre in paginas:
        ruta = PUBLICO / nombre
        antes = ruta.read_text(encoding="utf-8")
        inicio, fin = antes.find(marca_inicio), antes.find(marca_fin)
        if inicio < 0 or fin < inicio:
            print(f"  ! {nombre} no tiene las marcas {marca_inicio} … {marca_fin}: sin actualizar")
            continue
        # La marca de inicio es un comentario: se conserva entero
        cierre = antes.index("-->", inicio) + len("-->")
        despues = antes[:cierre] + "\n" + fragmento + "  " + antes[fin:]
        if despues != antes:
            ruta.write_text(despues, encoding="utf-8")
            tocadas.append(nombre)
    return tocadas
