# Mensajes de voz en la tarjeta del regalo

El cliente que compra un bonsái de regalo te manda por WhatsApp una nota de voz
para la persona que lo recibe. Tú la subes en el panel y sale un QR para la
tarjeta. Quien recibe el regalo lo escanea y ve una página con el audio, el
texto que se ilumina palabra por palabra mientras suena, y un botón para
compartir una imagen con la frase.

**Estado (5/12/2026): publicado y conectado a Cloudflare KV (gratis y sin
tarjeta).** Falta subir el primer mensaje desde el panel y probarlo con una
tarjeta impresa: ver «Ponerlo en línea», más abajo.

## Cómo se usa

1. Guarda la nota de voz que te mandó el cliente (en WhatsApp Web o Desktop:
   menú del audio → Descargar). Sale como `.opus` u `.ogg`.
2. `python scripts/servidor.py` y entra a <http://localhost:8435/admin>, pestaña
   **Mensajes de voz**.
3. Suelta el audio en el recuadro. Si quieres, escribe **De** y **Para**: con
   nombre, la página dice «Mariana te mandó un mensaje»; sin nombre, «Alguien
   que te quiere te mandó un mensaje». Y el **WhatsApp de quien regala**, para
   avisarle cuando lo escuchen (solo vive en tu computadora: no va en la web).
4. **Transcribir y crear el QR.** Tarda más o menos lo que dura el audio (una
   nota de 30 segundos, unos 30 segundos).
5. **Revisa el texto.** En «Lo que entendió Whisper» salen en amarillo las
   palabras de las que no está seguro. Corrige en el cuadro de abajo (nombres
   propios, sobre todo) y pulsa **Guardar corrección**. Los tiempos de cada
   palabra se conservan, y el QR no cambia.
6. **Ver la página** te la abre tal como la verá quien reciba el regalo.
7. **Descargar la tarjeta** o **Descargar solo el QR**, para meterlo en tu
   propio diseño. La tarjeta mide 6,4 × 7,9 cm a 300 ppp y lleva, encima del
   QR, una tira como la de una nota de voz del chat: el botón de play, **la
   forma de la voz de ese mensaje** y lo que dura. Se entiende de un vistazo
   que ahí hay un audio, y no hay dos tarjetas iguales.
8. **Subir a la web** (cuando el texto esté revisado). Desde ese momento el QR
   impreso abre.
9. Cuando quien recibió el regalo lo escuche, el mensaje sale con **«♪ Lo
   escuchó el …»** y un botón, **Avisarle a Mariana por WhatsApp**, con el
   mensaje ya escrito. Sin su WhatsApp, el botón copia el aviso para que lo
   pegues en su chat.

Desde la terminal, sin el panel:

```bash
python scripts/mensajes.py nota.opus --de Mariana --para Rosa
python scripts/mensajes.py --lista
python scripts/mensajes.py --tarjetas
```

`--tarjetas` rehace las tarjetas de todos los mensajes con el diseño actual.
El QR, el enlace y la llave no cambian: una tarjeta ya impresa sigue sirviendo.

## Lo que ve quien recibe el regalo

Una hoja de papel: fondo crema, letra verde casi negra y nada que grite. Si el
teléfono está en modo oscuro, la misma hoja de noche (pino casi negro).

- Un sobre cerrado: «Para Rosa», «Mariana te mandó un mensaje» y un botón,
  **Escuchar · 0:13**. El audio no suena solo: el momento lo elige la persona.
- El reproductor, como una nota de voz del chat: play, la forma del sonido y el
  tiempo. Se queda arriba mientras el texto corre por debajo.
- El texto en grande: cada palabra pasa de gris a tinta mientras se dice, de
  izquierda a derecha, al ritmo de la voz. Tocar una palabra lleva el audio a
  ese momento. Si el mensaje es largo, la página sigue a la palabra que suena
  (salvo que la persona esté moviendo la página ella misma).
- Arriba, como el membrete de una carta: quién lo manda, a quién, la fecha, y
  **el bonsái de la marca, que crece mientras suena la voz**: se llena de tinta
  desde la maceta hasta la copa, y al terminar queda entero.
- Al terminar, el botón de play cambia a «escuchar otra vez» y aparece, una
  sola vez y con calma: «Guarda la tarjeta junto a tu bonsái: cada vez que la
  escanees, volverás a escuchar esta voz», y **Darle las gracias a Mariana**,
  que abre el menú de compartir del teléfono con «Mariana, escuché tu mensaje
  de voz. ¡Gracias por el bonsái!» ya escrito. La página no sabe el número de
  quien lo mandó: la persona elige a quién mandárselo.
- **Compartir la frase**: una imagen vertical (tamaño de historia de WhatsApp o
  Instagram) en papel, con la frase en cursiva, **la forma de su voz como
  firma** (distinta en cada mensaje), el nombre de quien lo mandó y tu marca
  pequeña. **No lleva el audio ni el enlace.**
- **Guardar audio**, para conservarlo.
- **Copiar enlace**, con el aviso de que quien lo tenga podrá escucharlo.
- Abajo, «Este mensaje llegó con un bonsái de DecoGarden» y el enlace a la tienda.
- Funciona con los controles de la pantalla bloqueada y de los auriculares.

### Por qué carga rápido

- El sobre se pide en la primera línea de la página, a la vez que el diseño y
  las fuentes, no después.
- Las fuentes no frenan la página: solo se bajan los tres cortes que se usan.
- La forma del sonido es una sola pieza dibujada con una máscara, no cien
  barras sueltas; mientras suena, cada fotograma cambia un número y nada más.
- Al resaltar, solo se tocan las palabras que cambian, no el párrafo entero.
- Quien vuelve a abrir su mensaje no lo descarga otra vez: el teléfono guarda
  el sobre (cifrado) y solo pregunta si cambió. Si corriges el texto o lo
  borras, se nota al momento.

## «Ya lo escuchó»: el aviso para quien regaló

La primera vez que el audio suena en el teléfono de quien recibió el regalo, la
página se lo cuenta a Cloudflare, y la función anota **solo la fecha** de esa
primera escucha (en una entrada `escuchado:<id>` de KV). Nada más: ni quién, ni
desde dónde, ni cuántas veces. El panel la recoge al abrir la pestaña (como
mucho una consulta cada 2 minutos) y la guarda en el mensaje.

Es un momento que vale oro: quien regaló se entera de que su mensaje llegó, en
el mejor momento para volver a escribirte.

Cómo no se puede falsear:

- La página manda un **comprobante** que solo se puede calcular con la llave del
  QR (`comprobante()` en `scripts/mensajes.py`, y lo mismo en `mensaje.js`). El
  panel sube el que corresponde en los metadatos del sobre, y la función los
  compara. Sin la tarjeta, nadie puede marcar un mensaje como escuchado, ni
  llenar KV de escrituras.
- Se manda una sola vez por teléfono, al empezar a sonar (no al abrir el
  enlace: abrirlo no es escucharlo).
- Tus pruebas en `servidor.py` no cuentan: en local no se anota nada.
- Los mensajes subidos **antes** de esta función (5/12/2026) no llevan
  comprobante: hay que darles **Volver a subir** una vez.
- Al borrar un mensaje se borra también su marca de escuchado.

Gasta, en lo gratis de KV, una lectura del sobre, una de la marca y una
escritura la primera vez; y una lista cada vez que el panel pregunta.

## Copia de seguridad

`privado/` vive solo en esta computadora. Si el disco se muere, las tarjetas ya
impresas siguen abriendo (la llave va en el QR y el sobre está en Cloudflare),
pero ya no se podrían corregir, borrar ni volver a imprimir, y se pierde la
conexión con Cloudflare y la guía.

En el panel, **Mensajes de voz → Copia de seguridad**: contraseña dos veces y
**Descargar respaldo**. Sale `respaldo-decogarden-AAAA-MM-DD.dgr`, un solo
archivo con todo `privado/` cifrado con esa contraseña (AES-256-GCM, la llave
sale de la contraseña con scrypt). Sin la contraseña es ruido: se puede guardar
en un USB o en Google Drive. **La contraseña no se puede recuperar.**

El panel avisa cuando hay mensajes nuevos desde el último respaldo. Lo sensato:
uno nuevo cada vez que lo diga, y guardar los dos últimos.

Desde la terminal:

```bash
python scripts/respaldo.py                       # hace el respaldo
python scripts/respaldo.py --restaurar archivo.dgr   # lo abre en privado-restaurado/
```

Restaurar nunca pisa `privado/`: lo abre en `privado-restaurado/`, y si está
todo, se le cambia el nombre.

## Cómo se protege cada mensaje

Es el mismo principio de la guía de cuidado, con una llave distinta por mensaje.

```
https://decogarden.pages.dev/m/AbCdEfGh12345678#EjemploDeLlave22Letras
                               └── dónde está ─┘ └──── la llave ────┘
```

- El **identificador** (16 caracteres) dice dónde está el sobre. Es al azar: no
  se puede adivinar ni recorrer.
- La **llave** (22 caracteres, 128 bits) abre el sobre. Va después del `#`, y esa
  parte del enlace el navegador **no se la manda nunca a ningún servidor**: ni a
  Cloudflare, ni a GitHub, ni a nadie. El teléfono abre el mensaje ahí mismo.
- El **sobre** (`sobre.bin`) lleva cifrados con AES-GCM el audio, el texto, los
  tiempos y los nombres. Es lo único que se sube a internet. Sin la llave es
  ruido, también para quien entrara a tu cuenta de Cloudflare.
- El sobre solo abre en su propia dirección: no se puede cambiar de sitio para
  que pase por otro mensaje.
- La página no sale en Google, no deja vista previa al pegar el enlace en
  WhatsApp y no lleva analítica ni el píxel de Meta.

**El límite:** quien tenga el QR, o una foto del QR, puede escuchar el mensaje.
Eso es «solo quien recibió la tarjeta». Por eso el QR no se sube a redes ni se
manda por chat a quien no sea su destinatario.

## Dónde está cada cosa

| Archivo | Qué hace |
| --- | --- |
| `scripts/mensajes.py` | Todo el proceso: convierte el audio, transcribe, reparte los tiempos al corregir, cifra el sobre y hace el QR |
| `scripts/servidor.py` | La API del panel (`/api/mensajes`) y, en local, `/m/<id>` y `/sobres/<id>` |
| `panel/mensajes.js`, `panel/mensajes.css` | La pestaña del panel |
| `public/mensaje.html`, `public/assets/js/mensaje.js`, `public/assets/css/mensaje.css` | La página que ve quien recibe el regalo |
| `functions/sobres/[id].js` | En Cloudflare: entrega el sobre desde Workers KV. En local no se usa |
| `public/_routes.json` | Que solo `/sobres/*` gaste peticiones de Functions: el resto del sitio son archivos, gratis y sin límite |
| `scripts/kv.py` | Sube y borra los sobres en KV (el botón «Subir a la web» del panel) |
| `scripts/movil.py` | El https de prueba para abrir los mensajes en el móvil (`servidor.py --movil`) |
| `privado/kv.json` | La conexión con KV: el token de la API. Fuera de git |
| `scripts/respaldo.py` | La copia de seguridad cifrada de `privado/` (también desde el panel) |
| `privado/respaldo.json` | Cuándo fue el último respaldo y qué mensajes llevaba |
| `public/_redirects`, `public/_headers` | `/m/*` sirve `mensaje.html`; las dos rutas, privadas |
| `privado/mensajes/<id>/` | Cada mensaje: el original, el audio, el texto, **la llave**, el sobre y los QR. Fuera de git |

`privado/` nunca entra en git: el repositorio es público, y ahí están las llaves
y los audios de tus clientes.

## Lo que necesita tu computadora

- `python -m pip install faster-whisper` (ya instalado, unos 200 MB).
- El modelo Whisper **large-v3-turbo** (ya descargado, unos 1,6 GB, en
  `C:\Users\Pierre\.cache\huggingface\`).
- `cryptography`, `qrcode`, `pillow` e `imageio-ffmpeg`, que ya tenías.

Transcribe con el procesador. Si algún día quieres que vaya más rápido, la
tarjeta gráfica (RTX 2060) puede hacerlo en pocos segundos: hay que instalar las
librerías CUDA de NVIDIA y arrancar el servidor con
`DG_WHISPER_DISPOSITIVO=cuda` y `DG_WHISPER_PRECISION=float16`.

Un detalle técnico: faster-whisper 1.2.1 no sabe abrir audios con PyAV 19 (la
versión que se instala hoy). Por eso `mensajes.py` le pasa el audio ya
decodificado con ffmpeg. Si una versión nueva lo arregla, no hace falta tocar
nada.

## Cuánto cuesta

**$0, y no puede cobrar.** Los sobres viven en **Cloudflare Workers KV**, que
viene en el plan gratis de Workers **sin tarjeta registrada**. Sin tarjeta,
Cloudflare no tiene a quién cobrarle: si algún día se pasara de lo gratis, lo
que pasa es que esa operación falla hasta las 00:00 UTC (19:00 en Ecuador), no
que llegue una factura. (R2, lo primero que se planeó, pedía una tarjeta aunque
costara $0: por eso se cambió a KV.)

| Pieza | Lo gratis | Tu caso |
| --- | --- | --- |
| Transcribir | En tu computadora | $0 |
| Guardar los sobres (KV) | 1 GB | Un minuto de mensaje pesa ~0,33 MB. **El panel no deja pasar de 900 MB** y avisa al acercarse |
| Abrir un mensaje (lectura de KV) | 100.000 al día | Muy lejos |
| Subir o corregir (escritura de KV) | 1.000 al día | Muy lejos |
| Borrar | 1.000 al día | Muy lejos |
| La función que entrega el sobre | 100.000 peticiones al día, compartidas con los Workers | `_routes.json` hace que solo `/sobres/*` cuente; el resto del sitio es gratis y sin límite |

Si se llegara al tope diario de peticiones de Functions, el proyecto está en
«Fail open»: el resto del sitio sigue funcionando y solo los mensajes fallarían
hasta el día siguiente.

### Cuánto dura lo gratis

Lo único que se puede llenar es el espacio (900 MB, el tope del panel). Las
lecturas y las subidas diarias quedan lejísimos de cualquier volumen de regalos.

Cada mensaje pesa **~0,33 MB por minuto** (medido con una nota de voz real de
WhatsApp). Antes eran 0,52 MB: WhatsApp manda las notas a ~20 kbps y se
guardaban a 64 kbps, tres veces más pesadas sin sonar mejor. Ahora se guardan
a 40 kbps y 24 kHz, que conserva todo lo que hay en una voz.

| Duración media | Pesa | Caben en 900 MB |
| --- | --- | --- |
| 30 segundos | ~0,17 MB | ~5.400 mensajes |
| 45 segundos | ~0,25 MB | ~3.600 mensajes |
| 1 minuto | ~0,33 MB | ~2.700 mensajes |
| 2 minutos | ~0,66 MB | ~1.350 mensajes |

Con mensajes de 45 segundos de media:

| Tarjetas con mensaje al mes | Se llena en |
| --- | --- |
| 20 | ~15 años |
| 50 | ~6 años |
| 100 | ~3 años |
| 300 | ~1 año |

El panel enseña arriba cuánto va usado. Si algún día se acerca al tope, se
borran mensajes viejos (lo más probable es que ya nadie escanee una tarjeta de
hace años), o se decide entonces si vale la pena pagar más espacio.

### Qué duración recomendar a los clientes

- **Lo ideal: de 20 segundos a 1 minuto.** Se escucha entero sin cansar, el
  texto cabe en la pantalla del teléfono mientras suena, la imagen para
  compartir saca una frase completa y Whisper se equivoca menos.
- **Hasta 2 minutos, bien.** Ocupa el doble que uno de 1 minuto, pero sigue
  siendo poco.
- **Más de 2 minutos:** el panel lo marca como «Mensaje largo». Funciona, pero
  ocupa más, se hace largo de leer en el teléfono y hay más texto que revisar.
- **Más de 10 minutos:** el panel no lo acepta.

Un texto para mandarle al cliente por WhatsApp:

> Para la tarjeta de tu regalo, mándanos una nota de voz de **hasta 1 minuto**,
> en un lugar sin ruido y con el teléfono cerca de la boca. Si dices el nombre
> de quien la recibe, dínoslo también por escrito para que salga bien.

## Ponerlo en línea

Hecho el 5/12/2026, en tu Cloudflare y sin datos de pago:

- El espacio KV **`decogarden-mensajes`** (Workers KV).
- El enlace **`MENSAJES`** → `decogarden-mensajes` en el proyecto de Pages
  `decogarden` (Settings → Bindings, producción). Vale desde el próximo
  despliegue.
- El token **«DecoGarden panel - mensajes de voz (KV)»**: solo el permiso
  *Workers KV Storage: Edit*, solo en tu cuenta, sin caducidad. Si algún día
  se filtrara, se borra en My Profile → API Tokens y se crea otro.
- El panel conectado: el token está en `privado/kv.json` (fuera de git).
- El código publicado (5/12/2026). Cloudflare despliega solo al recibir el push.

Falta:

1. **En el panel, «Subir a la web»** en cada mensaje revisado. Desde ese
   momento el QR impreso abre. Las correcciones posteriores se suben solas, y
   «Borrar mensaje» lo quita primero de la web (si eso falla, no borra nada).
   KV guarda cada lectura un minuto en el borde de Cloudflare: una corrección o
   un borrado se nota en el teléfono como mucho un minuto después.
2. **Probar con la tarjeta impresa**, con un iPhone y con un Android: el audio,
   el resaltado, «Compartir la frase», «Guardar audio» y «Darle las gracias».
   Comprobar también que `/m/<id>` abre la página: la reescritura de
   `_redirects` se verifica en el primer despliegue.

La subida la hace `scripts/kv.py`, con la API de Cloudflare y lo que trae
Python, sin instalar nada. Solo sube `sobre.bin`, que va cifrado, con su huella
como metadato (la ETag con la que el teléfono pregunta si cambió).

**Si un QR dice «No encontramos este mensaje»:** ese mensaje todavía no se
subió a la web desde el panel (o se borró).

### Probar en el móvil antes de publicar

```bash
python scripts/servidor.py --movil
```

Además del servidor de siempre, enciende uno **https** en el puerto 8443 del
wifi de casa (`https://192.168.x.x:8443`), con un certificado de prueba hecho en
tu computadora. Hace falta el candado: sin él, el navegador del teléfono no deja
descifrar el sobre.

1. En el panel, abre un mensaje: debajo de la tarjeta sale **Probar en tu
   móvil**, con un QR de borde discontinuo. Ese es el de prueba: abre el
   mensaje en tu computadora, no en la web. **No lo imprimas.**
2. Escanéalo desde la pantalla con el móvil conectado al mismo wifi.
3. La primera vez el teléfono avisa de que la conexión no es privada: es tu
   certificado de prueba. En Android, «Configuración avanzada» → «Continuar»;
   en iPhone, «Mostrar detalles» → «visitar este sitio web».
4. **La primera vez que arranques con `--movil`, Windows pregunta si dejas que
   Python reciba conexiones.** Marca «Redes privadas» y acepta. Si dijiste que
   no, o si el teléfono se queda cargando, busca en Windows «Permitir una
   aplicación a través del Firewall de Windows» y activa Python en «Privada».

Lo que conviene saber:

- El certificado vive en `privado/certificado-movil/` (fuera de git), dura 90
  días y se rehace solo si caduca o si cambia la IP de tu computadora.
- Mientras está encendido, cualquiera de tu wifi puede ver el sitio y pedir
  sobres, igual que con `--red`. Sin la llave del QR, los sobres son ruido. El
  panel sigue funcionando solo en tu computadora.
- Lo hace `scripts/movil.py`.

## Ideas para después

- **Cuidados para quien recibe el regalo**: al terminar el mensaje, la especie y
  tres cuidados clave (luz, «riega cuando el sustrato esté ligeramente seco»,
  «escanea la etiqueta de la maceta»). Quien recibe un bonsái de regalo suele
  ser primerizo, y un regalo que se muere es lo peor que le puede pasar a la
  marca. Siempre con la regla de la casa: nunca sombra ni interior sin luz.
- Elegir en el panel qué frase va en la imagen para compartir, cuando el mensaje
  es largo.
- Imprimir varias tarjetas en una hoja A4, como las etiquetas de la guía.
- Antes de imprimir muchas tarjetas, decidir el dominio (ver ROADMAP §3): cada
  QR impreso lleva `decogarden.pages.dev` para siempre. Si se cambia, la
  redirección tiene que conservar la ruta `/m/...`.
- Que el cliente suba el audio él mismo desde la web. Eso sí necesitaría
  transcribir en la nube (Cloudflare Workers AI) y protección contra abusos.
