/* ==========================================================================
   /sobres/<id> — entrega el sobre cifrado de un mensaje de voz desde KV.

   Es una Pages Function: Cloudflare la ejecuta cuando alguien abre el QR de
   una tarjeta. Lee de Workers KV la entrada con ese nombre y la devuelve tal
   cual. No sabe lo que hay dentro ni puede saberlo: la llave va en el enlace
   después del #, y esa parte se queda en el teléfono de quien lo abre.

   Necesita un enlace (binding) de KV llamado MENSAJES en el proyecto de
   Pages: Settings → Bindings → KV namespace → MENSAJES → el espacio de los
   mensajes. Mientras no exista, responde 404 y la página dice «No
   encontramos este mensaje»: publicar esto antes de tiempo no rompe nada.

   Todo cabe en el plan gratis y sin tarjeta: cada apertura es una lectura
   de KV (100.000 al día) y una petición de Functions (100.000 al día,
   compartidas con los Workers). public/_routes.json hace que solo esta ruta
   gaste peticiones: el resto del sitio son archivos, gratis y sin límite.

   En local, scripts/servidor.py hace lo mismo leyendo privado/mensajes/.
   ========================================================================== */

// 12 bytes al azar en base64url: lo que genera scripts/mensajes.py.
const ID = /^[A-Za-z0-9_-]{16}$/;

const PRIVADA = {
  'X-Robots-Tag': 'noindex, nofollow, noarchive, nosnippet, noimageindex',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
};

// El teléfono puede guardarse el sobre (va cifrado: sin la llave es ruido),
// pero cada vez que lo abre pregunta si cambió. Si no cambió, la respuesta
// es «igual que antes» (304) sin mandar el audio otra vez: quien vuelve a
// escuchar su mensaje no gasta sus datos. «private» deja fuera las cachés
// intermedias.
const CACHE = 'private, no-cache';

function noExiste() {
  return new Response('No existe', {
    status: 404,
    headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', ...PRIVADA },
  });
}

export async function onRequestGet({ request, params, env }) {
  const id = String(params.id || '');
  // Un id con mala forma no llega a KV: no gasta lecturas.
  if (!ID.test(id) || !env.MENSAJES) return noExiste();

  // KV guarda cada lectura un minuto en el borde de Cloudflare: una
  // corrección o un borrado se notan en el teléfono como mucho un minuto
  // después.
  const { value, metadata } = await env.MENSAJES.getWithMetadata(id, { type: 'arrayBuffer' });
  if (value === null) return noExiste();

  // La huella la pone el panel al subir el sobre (scripts/kv.py).
  const etag = metadata && metadata.huella ? `"${metadata.huella}"` : null;
  const cabeceras = { 'Cache-Control': CACHE, ...PRIVADA };
  if (etag) cabeceras.ETag = etag;

  if (etag && request.headers.get('If-None-Match') === etag) {
    return new Response(null, { status: 304, headers: cabeceras });
  }

  return new Response(value, {
    headers: {
      ...cabeceras,
      'Content-Type': 'application/octet-stream',
      'Content-Length': String(value.byteLength),
    },
  });
}
