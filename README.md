# DecoGarden

Sitio estático publicado en Cloudflare Pages desde la rama `main` de este
repositorio. No hay base de datos ni servidor en producción: todo el HTML se
genera aquí, en tu máquina, a partir de unos pocos archivos de datos.

## Cómo está organizado

```
public/        Lo que se publica. Cloudflare sirve esta carpeta tal cual
               (Build output directory = public, sin comando de build).
  *.html         las páginas: a mano (index, legales, 404) o generadas
  bonsais/       las fichas, generadas: bonsais/guayacan.html -> /bonsais/guayacan
  blog/          los artículos, generados: blog/<slug>.html -> /blog/<slug>
  assets/css/    estilos
  assets/js/     scripts del navegador
  data/          catalog.json y paginas.json, que lee app.js en el navegador
  Images/ Icons/ Media/   fotos, iconos y logos (sus URLs no cambian)
  _headers _redirects robots.txt sitemap.xml manifest.json

datos/         Fuentes que no se publican: productos.json, blog.json, envios.json
plantillas/    El diseño de las páginas generadas (producto, post, blog, guia)
panel/         El panel de /admin. Solo existe en local, nunca se publica
scripts/       Generadores, servidor local y mantenimiento
  rutas.py       el único sitio que sabe dónde está cada carpeta
  sellado.py     la huella ?v= de los .css y .js, compartida por los generadores
docs/          Roadmap y notas
privado/       La guía en claro, su secreto, los QR y los mensajes de voz. Fuera de git (ver .gitignore)
originales/    Las fotos en bruto de cada bonsái, originales/<id>/. Fuera de git y fuera de public/
functions/     Las funciones de Cloudflare Pages (el sobre de los mensajes de voz)
```

La regla es simple: **si no está en `public/`, no sale a internet** (salvo
`functions/`, que es código que Cloudflare ejecuta, no archivos que sirva). Los scripts,
las plantillas, los datos de trabajo y el panel ya no se publican.

## Instalar

```bash
python -m pip install -r requirements.txt       # generadores y panel
python -m pip install -r requirements-voz.txt   # además, los mensajes de voz (Whisper, ~200 MB)
python -m pip install -r requirements-dev.txt   # además, las pruebas
```

## El día a día

```bash
python scripts/servidor.py
```

Levanta el sitio en <http://localhost:8435> y el panel en
<http://localhost:8435/admin>. El servidor imita las reglas de Cloudflare
(`/privacidad` en vez de `/privacidad.html`, el 404 propio, etc.), así que lo
que ves ahí es lo que se publica.

Desde el panel puedes:

- **Apagar y encender productos.** Un producto apagado desaparece de la home,
  del sitemap, de los datos estructurados y de los "relacionados" de las otras
  fichas. Si tenía página propia, esa página se retira del disco. Nada se borra
  de `public/data/catalog.json`: lo enciendes y vuelve igual.
- **Editar productos.** Precio, etiqueta, descripción, altura, edad, categoría.
- **Ver qué fotos faltan.** Lee `public/Images/productos/<id>/` y te dice, producto por
  producto, qué tomas tienes y cuáles no.
- **Escribir el blog.** Cada artículo se convierte en una página HTML real, con
  su fecha, su resumen y sus datos estructurados.

"Guardar cambios" escribe los JSON. "Publicar al sitio" corre los generadores.
Son dos botones distintos a propósito: editar y publicar son dos decisiones.

Después de publicar, los cambios están en tu disco pero todavía no en línea.
Para eso:

```bash
git add -A && git commit -m "..." && git push
```

Cloudflare reconstruye solo en cuanto llega el push.

## Los archivos que importan

| Archivo | Qué guarda |
| --- | --- |
| `public/data/catalog.json` | Los bonsáis: nombre, precio, foto, categoría, si está publicado |
| `datos/productos.json` | El texto largo de las fichas que tienen página propia |
| `datos/blog.json` | Los artículos, con el cuerpo en Markdown |
| `datos/resenas.json` | Las reseñas reales y la nota de Google (con la fecha en que se revisó) |
| `datos/envios.json` | Transportista, ciudades y oficinas |
| `public/data/paginas.json` | Generado. Mapa id → URL que usa la home para enlazar las tarjetas |
| `public/data/tienda.json` | Generado. Lo que se puede pedir, con su precio, y las oficinas: lo lee el pedido |
| `public/data/test-bonsai.json` | El test «Encuentra tu bonsái ideal»: preguntas, pesos y perfil de cada bonsái |

Y los tres generadores:

| Script | Qué hace |
| --- | --- |
| `scripts/generar_blog.py` | `blog.json` → `blog.html` (/blog) y un `blog/<slug>.html` por artículo |
| `scripts/generar_productos.py` | `productos.json` + `catalog.json` → las fichas en `bonsais/`, `tienda.json`, el sitemap, las redirecciones y el sellado de assets |
| `scripts/generar_guia.py` | La guía de cuidado cifrada |
| `scripts/generar_qr.py` | Los QR de la guía de cuidado |
| `scripts/mensajes.py` | Los mensajes de voz de las tarjetas de regalo (lo usa el panel) |

El orden importa: **primero el blog, después los productos**. El segundo es el
que sella los assets de todas las páginas y rehace el sitemap contando ya lo que
escribió el primero. El botón "Publicar" del panel los corre en ese orden.

```bash
python scripts/generar_blog.py && python scripts/generar_productos.py
```

Los `bonsais/*.html`, `blog.html`, `blog/*.html`, `sitemap.xml` y `paginas.json` se
sobrescriben enteros en cada ejecución: no los edites a mano, edita la plantilla
(`plantillas/`) o el JSON.

### Las URLs

Las fichas viven en `/bonsais/<slug>` y los artículos en `/blog/<slug>`. Hasta
octubre de 2026 eran `/producto-<slug>` y `/blog-<slug>`: esos enlaces siguen
circulando (WhatsApp, Instagram, anuncios, Google), así que `generar_productos.py`
escribe en `public/_redirects` un 301 de cada URL antigua a la nueva, entre dos
marcas que rehace en cada ejecución. El resto de `_redirects` es tuyo.

Las plantillas y el catálogo usan rutas relativas (`Images/...`), que sirven en
la home. Como las fichas y los artículos están un nivel más abajo, los
generadores las pasan a absolutas (`/Images/...`) al escribir la página
(`rutas_absolutas()` en `scripts/sellado.py`).

## Envíos

Quién transporta, a dónde y qué promete la web vive en `datos/envios.json`. La web no
tiene ningún dato de envío escrito a mano: todo sale de ahí.

```
entrega    a domicilio en Quito; al resto, retiro en oficina de Urbano Express
ciudades   las 28 a las que se envía
oficinas   una oficina propia de Urbano por ciudad, con dirección, horario y coordenadas
```

**Quito es el único sitio con entrega a domicilio.** Desde Ibarra el paquete
llega al día siguiente y sale a reparto esa misma tarde. En el resto del país el
reparto a domicilio añade varios días, y un bonsái encajonado no aguanta esa
espera: por eso va a oficina, donde el cliente elige el punto que le queda cerca
y lo recoge cuando quiere. En Quito caben las dos cosas.

La regla de despacho se escribe una sola vez, en `entrega.reglaDespacho` (la home y
los términos la copian a mano y una prueba lo vigila). No hay hora de corte.

El pedido **pregunta primero la ciudad**. Quien compra sabe dónde vive; lo que
no tiene por qué saber es si en su ciudad hay entrega a domicilio. Con la ciudad
puesta, cada quien ve solo lo que existe para él: en Quito, las dos opciones; en
el resto, el retiro directamente, sin presentarlo como una elección que no es
tal. La oficina no se elige: la dirección y el horario salen en pantalla, y la
dirección viaja en el mensaje de WhatsApp del pedido. Donde Urbano no tiene
oficina propia, se confirma por WhatsApp.

Para añadir una ciudad con entrega a domicilio, métela en `entrega.domicilio`
dentro de `datos/envios.json`: el pedido y las fichas se adaptan solos. La home y los
términos se escriben a mano: repásalos.

### Cuando Urbano abre o cierra una oficina

```bash
python scripts/actualizar_oficinas.py
```

Baja el listado de la web de Urbano y reescribe la parte `oficinas` de
`datos/envios.json`. Avisa de las ciudades nuevas y de las que desaparecieron. Lo que
NO toca es `entrega` ni `ciudades`: esos son tuyos y se conservan.

Revisa siempre lo que sale antes de publicar. Es la dirección a la que va a ir
un cliente a recoger un árbol, y si Urbano la tiene mal en su web, la tendrás
mal tú también.

Solo entra el mapa 1 (el de la página de agencias) y solo oficinas de Urbano:
quedan fuera los agentes autorizados, los locales ajenos, las bodegas y los
centros logísticos. Va **una por ciudad**: la matriz donde existe. Si una ciudad
sin matriz aparece con dos oficinas propias, el script se detiene sin escribir.

### Cambiar a dónde envías

Quita o añade ciudades en `ciudades` dentro de `datos/envios.json`. Están las 28 con
oficina, no solo aquellas donde corres anuncios: quien te encuentre por el blog
o por Instagram desde otra ciudad también puede comprar. Después:

```bash
python scripts/generar_productos.py
```

## El pedido

Una sola ventana para la home, las fichas y el test. La web no cobra: arma el
mensaje de WhatsApp para que la persona pague en el chat.

| Archivo | Qué hace |
| --- | --- |
| `public/assets/js/pedido-motor.js` | Las reglas sin pantalla: carrito, totales, el Set, el mensaje |
| `public/assets/js/pedido.js` | La pantalla. Botones `data-agregar="id"` y `data-pedir="id"` |
| `public/assets/css/pedido.css` | El diseño |
| `plantillas/parciales/pedido.html` | La ventana |

En el teléfono solo se guardan ids y cantidades (`localStorage`, `dg_pedido`).

Un conjunto como el Set de 3 es un producto más de `catalog.json` con
`"piezas": [...]`. Si una pieza se apaga, el Set desaparece; si se vende, no se
puede pedir. Su `"pagina"` se enlaza solo cuando el archivo existe en `public/`.

## Escribir un artículo

En la pestaña Blog del panel, "+ Artículo nuevo". Nace como borrador, así que
puedes dejarlo a medias sin que se publique.

Al publicarlo aparece en `/blog`. La home ya no tiene sección del blog: se llega
por el menú y el pie.

El cuerpo es Markdown, con lo justo:

```
## Un subtítulo
### Uno más pequeño

Un párrafo con **negrita**, *cursiva* y [un enlace](/blog).

- una lista
- otra línea

1. una lista numerada
2. otra

> una cita

![texto alternativo](Images/foto.webp)

---
```

El titular de la página se parte en dos: la segunda mitad sale en cursiva, igual
que en las fichas de producto. Si lo dejas vacío se usa el título.

## Test «Encuentra tu bonsái ideal»

`/encuentra-tu-bonsai`: unas preguntas y tres recomendaciones con botón a
WhatsApp. Los perfiles se editan en la pestaña **Test de bonsái** del panel y el
motor se prueba en `/admin/pruebas-test`. Todo —cómo decide, cómo medirlo, las
UTM y qué falta validar antes de lanzarlo— en
[docs/test-bonsai.md](docs/test-bonsai.md).

## Mensajes de voz en la tarjeta del regalo

En la pestaña **Mensajes de voz** del panel subes la nota de voz que te manda el
cliente por WhatsApp. Whisper la transcribe en tu computadora, el panel la cifra
y te da el QR para la tarjeta. Quien recibe el regalo lo escanea en `/m/<id>` y
escucha el mensaje con el texto iluminándose palabra por palabra. Todo, incluido
qué falta para ponerlo en línea, en [docs/mensajes-de-voz.md](docs/mensajes-de-voz.md).

## Reseñas de la home

Están escritas a mano en `public/index.html`, en la sección "Quienes ya lo
tienen". Cada reseña es un `<article class="card resena">` con sus fotos arriba
y el texto debajo. Para sumar una, copia uno de esos bloques:

- Sin fotos: quita el `<div class="resena-fotos">`.
- Con varias fotos: mételas todas en el mismo `<div class="resena-fotos">` y se
  convierten solas en un carrusel.

Cómo se ven depende de cuántas haya:

- **Escritorio:** tres a la vista. Si hay más, pasan solas en un carrusel sin
  fin, una tarjeta cada 3 segundos, con flechas debajo. Se detiene con el ratón
  encima y cuando no está en pantalla.
- **Tableta:** lo mismo, con dos a la vista.
- **Móvil:** las tres primeras y un botón "Ver más reseñas".

El orden es el del HTML: la primera reseña es la primera que se ve.

Si quieres que Google las vea como reseñas, añádelas también al bloque
`"review"` de los datos estructurados, arriba en el mismo archivo, y sube
`reviewCount` al total.

## Fotos de producto

Van en `public/Images/productos/<id>/`, y el nombre del archivo define de qué es la
foto. El número solo ordena la galería. Las fotos en bruto (los .png de la
cámara, antes de pasarlas a .webp) se guardan en `originales/<id>/`, en la raíz
del proyecto: dentro de `public/` cualquier forma de publicar que no pase por
git, como `wrangler pages deploy public`, las subiría.

```
public/Images/productos/guayacan/
  1-principal.webp
  2-tronco.webp
  3-follaje.webp
  4-escala.webp
  5-maceta.webp
  6-giro.mp4
  6-giro-poster.webp
```

No hay que declararlas en ningún sitio: el generador lee la carpeta. La pestaña
"Fotos pendientes" del panel te dice cuáles faltan. Los nombres que entiende
están en [docs/fotos-productos.md](docs/fotos-productos.md).

## Pruebas y comprobación automática

```bash
python -m pytest -q
```

Las reglas del pedido se prueban con Node (`tests/js/`). Sin Node, esa prueba se
salta en tu máquina; en GitHub falla.

`tests/` prueba los generadores (el Markdown del blog, los precios, el sellado,
el cambio de dominio) y revisa `public/` tal como está: que no queden marcas
`{{...}}` sin rellenar, que cada `?v=` sea la huella del archivo actual, y que
el sitemap, las redirecciones, los canonical y los enlaces internos lleven a
páginas que existen.

En cada push, GitHub hace lo mismo (`.github/workflows/comprobar.yml`) y además
corre los dos generadores: si cambian algo, es que se subió una plantilla, un
JSON o un CSS sin publicar, y te llega un aviso. No publica nada: eso sigue
siendo cosa de Cloudflare.

## El dominio

Vive en `SITIO`, en `scripts/rutas.py`, y en ningún otro sitio. Las plantillas
llevan `{{ sitio }}`; en las páginas escritas a mano (la home, las legales,
`robots.txt`, `app.js`, `mensaje.js`) los generadores reescriben el dominio
viejo al publicar. Para cambiarlo, cambia `SITIO` y publica.

## Las plantillas

`plantillas/` usa [Jinja2](https://jinja.palletsprojects.com/): `{{ nombre }}` es
un valor que pone el generador, y sale escapado solo (un `<` en un texto no rompe
la página). Si la plantilla pide un valor que el generador no le pasa, la
publicación se para con un error que dice cuál falta.

- `producto.html` — la ficha: las fotos a la vista (en el teléfono se pasan con
  el dedo) y la compra al lado. El contador y el teclado van en
  `public/assets/js/ficha.js`. La primera foto es el recorte en su rincón
  blanco (pared, mesa y sombras, en `public/assets/css/rincon.css`, que
  comparten fichas, Set, Regalo y test); el generador mide cada recorte para
  apoyarlo. También escribe `public/data/rincones.json` (id → foto y medidas
  del recorte, solo productos publicados), que `public/assets/js/test.js` lee
  para las fotos del test (opciones y resultado); no se edita a mano. Un
  producto sin recorte no aparece ahí y sale con su foto normal.
- `parciales/pedido.html` — la ventana del pedido. Las fichas la traen con
  `{% include %}`; en `index.html` y `encuentra-tu-bonsai.html` la pegan los
  generadores entre las marcas `pedido:inicio` y `pedido:fin`.
- `post.html` y `blog.html` — el blog. Comparten cabecera y pie, en
  `plantillas/parciales/`: se cambian una vez para las dos.
- `parciales/pie.html` — el pie de la home, el blog y las legales. En
  `index.html`, `privacidad.html` y `terminos.html` lo pegan los generadores
  entre las marcas `pie:inicio` y `pie:fin`: no lo edites ahí, edita el
  parcial y publica. Las fichas tienen su propio pie, más completo, en
  `producto.html`. El enlace al Canal sale de `CANAL_WHATSAPP` en `rutas.py`.
- `guia.html` — la guía cifrada, que tiene su propio generador y sus marcas
  `{{ASI}}`.

En los textos de `datos/productos.json` siguen valiendo `{{DIAS_DESPACHO}}`,
`{{REGLA_DESPACHO}}`, `{{PLAZO_DOMICILIO}}` y `{{PLAZO_OFICINA}}`: se rellenan con
lo que diga `datos/envios.json`.

## Sobre el panel

Solo funciona con `scripts/servidor.py` corriendo, y la API únicamente atiende
peticiones que vienen de tu propia máquina: escribe archivos y ejecuta guiones,
así que no tiene por qué estar disponible para el resto de la red. Vive en
`panel/`, fuera de `public/`, así que en `decogarden.pages.dev` ni siquiera
existe: `/admin` rebota a la home. No guarda contraseñas ni claves: estar en el
repositorio no significa nada.

Al guardar deja una copia `.bak` del archivo anterior (ignorada por git), por si
te arrepientes antes de hacer commit.
