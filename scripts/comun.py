"""Lo que comparten los generadores: leer los datos, escapar texto, traducir
un archivo a su URL y escribir sin tocar lo que no cambió.

Antes cada generador tenía su copia de estas funciones, y ya empezaban a
diferir (la ruta_publica del blog no sabía qué hacer con index.html).
"""

import html
import json
from functools import cache

from rutas import CANAL_WHATSAPP, PLANTILLAS

try:
    from jinja2 import Environment, FileSystemLoader, StrictUndefined
    from markupsafe import Markup
except ImportError:
    raise SystemExit(
        "Falta Jinja2, el motor de las plantillas:\n"
        "    python -m pip install -r requirements.txt"
    )


@cache
def _entorno():
    entorno = Environment(
        loader=FileSystemLoader(PLANTILLAS),
        # Todo lo que llega a la plantilla se escapa, salvo lo marcado con
        # html_seguro(): el escape deja de depender de acordarse de llamar a esc().
        autoescape=True,
        # Una variable que la plantilla pide y nadie le pasa es un error, no un
        # hueco en blanco en la página publicada.
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    # Lo que es igual en todo el sitio, para que ningún generador tenga que
    # acordarse de pasarlo.
    entorno.globals["canal"] = CANAL_WHATSAPP
    return entorno


def renderizar(plantilla, /, **valores):
    """Rellena plantillas/<plantilla> con los valores dados."""
    return _entorno().get_template(plantilla).render(**valores)


def html_seguro(fragmento):
    """Marca un fragmento de HTML que ya armó el generador para que la
    plantilla lo inserte tal cual, sin escaparlo otra vez."""
    return Markup(fragmento)


def leer_json(ruta):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def esc(texto):
    """Escapa texto para insertarlo como contenido HTML o en un atributo."""
    return html.escape(str(texto), quote=True)


def json_en_html(datos):
    """JSON para un <script type="application/json"> dentro de la página.

    Lo único que puede romper ese bloque es un "</script>" dentro de un texto:
    con la barra escapada ("<\\/") el navegador no lo ve como cierre, y para
    JSON.parse sigue siendo la misma cadena.
    """
    return json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")


def ruta_publica(archivo):
    """La URL con la que se anuncia un archivo, que no es su nombre en disco.

    Cloudflare Pages sirve bonsais/x.html en /bonsais/x y redirige la versión
    con extensión con un 308. Si declaramos las URLs con .html —en el canonical,
    el sitemap o los enlaces internos— estamos anunciando rutas que redirigen.
    Esta es la única función que traduce archivo -> URL: en disco los archivos
    siguen llamándose igual.

        bonsais/guayacan.html -> bonsais/guayacan
        index.html            -> ''   (para que SITIO + ruta dé la home)
    """
    if archivo == "index.html":
        return ""
    if archivo.endswith(".html"):
        return archivo[: -len(".html")]
    return archivo


def escribir_si_cambia(ruta, contenido):
    """Escribe solo si el contenido cambió, y dice si lo hizo.

    La fecha de modificación de las páginas alimenta el lastmod del sitemap:
    reescribirlas idénticas le diría a Google que cambiaron cuando no.
    """
    if ruta.exists() and ruta.read_text(encoding="utf-8") == contenido:
        return False
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    return True
