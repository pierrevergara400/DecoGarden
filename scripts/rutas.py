"""Dónde vive cada cosa del proyecto.

Es el único archivo que conoce la estructura de carpetas: los generadores, el
servidor y los guiones de mantenimiento importan de aquí en vez de armar rutas
por su cuenta. Si una carpeta cambia de sitio, se cambia aquí y en nada más.

    public/      lo que publica Cloudflare Pages, tal cual
    datos/       las fuentes que editas tú o el panel, y que no se publican
    plantillas/  el diseño de las páginas generadas
    panel/       el panel de /admin, que solo sirve servidor.py en local
    privado/     la guía en claro, su secreto, los QR y los mensajes de voz (fuera de git)
    scripts/     generadores, servidor y mantenimiento
"""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

PUBLICO = RAIZ / "public"
DATOS = RAIZ / "datos"
PLANTILLAS = RAIZ / "plantillas"
PANEL = RAIZ / "panel"
PRIVADO = RAIZ / "privado"
SCRIPTS = RAIZ / "scripts"

# El catálogo y el mapa de páginas los lee app.js en el navegador, así que
# viven dentro de public/. El resto de los datos no sale nunca de esta máquina.
CATALOGO = PUBLICO / "data" / "catalog.json"
PAGINAS = PUBLICO / "data" / "paginas.json"
# Lo que lee el pedido (assets/js/pedido.js): productos, precios y oficinas.
TIENDA = PUBLICO / "data" / "tienda.json"
# Cada recorte con sus variables del rincón blanco; lo lee el test.
RINCONES = PUBLICO / "data" / "rincones.json"
# El test «Encuentra tu bonsái ideal» también lo lee el navegador.
TEST_BONSAI = PUBLICO / "data" / "test-bonsai.json"
PRODUCTOS = DATOS / "productos.json"
BLOG = DATOS / "blog.json"
ENVIOS = DATOS / "envios.json"
# Las páginas de los anuncios (/set-de-3, /regalo) y los textos que salen en varias.
ANUNCIOS = DATOS / "anuncios.json"
TEXTOS = DATOS / "textos.json"

# Los mensajes de voz de las tarjetas de regalo: un audio de un cliente, su
# texto y la llave que lo abre. Datos personales: viven fuera de git, siempre.
MENSAJES = PRIVADO / "mensajes"

# El certificado de prueba para abrir los mensajes desde el móvil en el wifi de
# casa (servidor.py --movil). Lleva una llave privada: fuera de git, como todo
# lo de privado/.
CERTIFICADO_MOVIL = PRIVADO / "certificado-movil"

IMAGENES_PRODUCTOS = PUBLICO / "Images" / "productos"
SITEMAP = PUBLICO / "sitemap.xml"
REDIRECCIONES = PUBLICO / "_redirects"

# Las páginas generadas viven en carpetas, y la carpeta es la URL:
#   public/bonsais/guayacan.html          -> /bonsais/guayacan
#   public/blog/bonsai-de-interior.html   -> /blog/bonsai-de-interior
# El índice del blog sigue siendo public/blog.html -> /blog.
CARPETA_BONSAIS = "bonsais"
CARPETA_BLOG = "blog"

SITIO = "https://decogarden.pages.dev/"

# El canal de WhatsApp: sale en el pie de todas las páginas y en el de las
# fichas. Vacío, desaparece de los dos.
CANAL_WHATSAPP = "https://whatsapp.com/channel/0029Vb8QEhIAYlUGzhu3G60J"
