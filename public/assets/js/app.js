// Configuración del catálogo dinámico
const LIMIT = 6;
// Al volver con "atrás" desde una ficha, la página se deja como estaba: con
// "Ver más" abierto si lo estaba, en el mismo punto y sin nada por aparecer
const [navegacion] = performance.getEntriesByType('navigation');
const vuelve = !!navegacion && navegacion.type === 'back_forward';
const recordado = (clave) => {
  try { return sessionStorage.getItem(clave); } catch (e) { return null; }
};
const recordar = (clave, valor) => {
  try { sessionStorage.setItem(clave, valor); } catch (e) { /* sin memoria */ }
};
let expanded = vuelve && recordado('dg_ver_mas') === '1';
let catalogData = [];
// id -> archivo de su página de producto. Lo genera scripts/generar_productos.py.
let paginasProducto = {};

const grid = document.querySelector('.catalog-grid');
const moreWrap = document.querySelector('.more-wrap');
const moreBtn = document.getElementById('verMas');

// Para todo lo que se pinta con innerHTML: un nombre con comillas no rompe el
// alt, y lo que venga en catalog.json se lee como texto, no como HTML. Es lo
// mismo que hace esc() en generar_productos.py con las tarjetas que ya trae la home.
function esc(texto) {
  return String(texto == null ? '' : texto)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Campos sin los que una tarjeta no se puede mostrar de forma confiable
const REQUIRED_FIELDS = ['nombre', 'imagen', 'categoria', 'precio', 'whatsappMsg'];

/* Un bonsai se publica salvo que se diga lo contrario.

   "activo": false lo saca del catalogo sin borrar sus datos: no aparece en la
   home, no entra en el schema y el generador lo deja fuera del sitemap y de los
   relacionados. Sirve para preparar un arbol con calma —las fotos, la ficha— y
   encenderlo cuando este listo. Que la ausencia del campo signifique publicado
   evita tener que marcar uno por uno los que ya estaban en linea.

   Un conjunto (con "piezas", como el Set de 3) necesita ademas todas sus
   piezas publicadas. Lo mismo que esta_publicado() en generar_productos.py. */
function estaPublicado(item, porId) {
  if (!item) return true;
  if (item.activo === false) return false;
  if (!porId) return true;
  return (item.piezas || []).every(id => porId.has(id) && estaPublicado(porId.get(id), porId));
}

// Vendido, agotado o reservado: él o alguna de sus piezas
const VENDIDO = /vendid|agotad|reservad/i;

function estaVendido(item, porId) {
  if (VENDIDO.test(item.badgeTexto || '')) return true;
  return (item.piezas || []).some(id => porId.has(id) && estaVendido(porId.get(id), porId));
}

function isValidCatalogItem(item) {
  if (!item || typeof item !== 'object') return false;
  const hasRequiredFields = REQUIRED_FIELDS.every(field => typeof item[field] === 'string' && item[field].trim() !== '');
  if (!hasRequiredFields) return false;
  if (item.categoria !== 'entrada' && item.categoria !== 'coleccion') return false;
  return true;
}

// Completa campos opcionales ausentes para que nunca se imprima "undefined" en una tarjeta
function normalizeCatalogItem(item) {
  return {
    especie: '', altura: '', edad: '', descripcion: '', detallePrecio: '',
    badgeClass: 'ok', badgeTexto: 'Disponible',
    ...item
  };
}

// Las copias pequeñas de cada foto (las hace scripts/fotos.py). Sin la lista se
// pinta la foto grande, como antes.
let fotos = {};
// Lo que no entra al pedido y se coordina por WhatsApp (tienda.json)
let coordinados = {};
function copias(src) {
  const rel = String(src).replace(/^\//, '');
  const foto = fotos[rel];
  if (!foto) return '';
  const raiz = String(src).startsWith('/') ? '/' : '';
  const base = rel.replace(/^Images\//, 'Images/w/').replace(/\.\w+$/, '');
  const lista = foto.anchos.filter((a) => a >= 480).map((a) => `${raiz}${base}-${a}.webp ${a}w`);
  // Los mismos tamaños que TAMANOS_TARJETA en generar_productos.py
  const sizes = '(max-width: 599px) 100vw, (max-width: 899px) 45vw, 380px';
  return ` srcset="${esc(lista.concat(`${src} ${foto.ancho}w`).join(', '))}" sizes="${sizes}" width="${foto.ancho}" height="${foto.alto}"`;
}

// "40 cm"; de un conjunto, entre qué alturas van sus árboles. Lo mismo
// que altura_tarjeta() en generar_productos.py.
let porIdCatalogo = new Map();
function alturaTarjeta(item) {
  if (!item.piezas) return item.altura || '';
  const cm = item.piezas.map((id) => parseInt((porIdCatalogo.get(id) || {}).altura, 10));
  if (!cm.every(Boolean)) return '';
  const bajo = Math.min(...cm);
  const alto = Math.max(...cm);
  return bajo === alto ? `${bajo} cm` : `${bajo} a ${alto} cm`;
}

/* --- Aparecer al bajar ------------------------------------------------------
   Cada bloque sube y se funde una sola vez. Lo que ya está en pantalla al
   cargar no se toca, y lo que quedó arriba (un salto, bajar de golpe) se
   muestra sin animar. */
const BLOQUES = '.blk h2, .sec-sub, .bonsai-card, .resenas > .card, .resenas-google, .resenas-resto, '
  + '.pasos li, .regalo-caja > *, .ayuda .wrap > p, .ayuda .btn-flecha, .faq-list > *';
const conMovimiento = !vuelve && 'IntersectionObserver' in window
  && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function animarEntrada(el, turno) {
  el.style.setProperty('--retraso', `${turno * 80}ms`);
  el.classList.remove('por-aparecer');
  el.classList.add('aparece');
  const limpiar = (e) => {
    if (e.target !== el) return;
    el.classList.remove('aparece');
    el.style.removeProperty('--retraso');
    el.removeEventListener('animationend', limpiar);
  };
  el.addEventListener('animationend', limpiar);
}

// El margen de arriba, enorme: lo que ya pasó también avisa. El de abajo, para
// empezar un poco antes de que entre.
const vigia = conMovimiento && new IntersectionObserver((entradas) => {
  const filas = new Map();
  entradas.filter((e) => e.isIntersecting).forEach(({ target, boundingClientRect: caja }) => {
    vigia.unobserve(target);
    if (caja.bottom <= 0) {
      target.classList.remove('por-aparecer');
      return;
    }
    // Las de una misma fila entran una detrás de otra
    const fila = Math.round(caja.top);
    const turno = filas.get(fila) || 0;
    filas.set(fila, turno + 1);
    animarEntrada(target, turno);
  });
}, { rootMargin: '100000px 0px 48px 0px' });

function ocultarHastaVer(el) {
  // En un carrusel las de al lado no "entran" hasta deslizar: se quedan a la vista
  if (!vigia || el.getBoundingClientRect().top < window.innerHeight
    || ['auto', 'scroll'].includes(getComputedStyle(el.parentElement).overflowX)) return;
  el.classList.add('por-aparecer');
  vigia.observe(el);
}

document.querySelectorAll(BLOQUES).forEach(ocultarHastaVer);

// Las fotos que llegan tarde se funden (el load no sube: se oye en captura). Las
// de un bloque que todavía está apareciendo no: ya entran con él.
document.addEventListener('load', (e) => {
  const foto = e.target;
  if (foto.tagName === 'IMG' && foto.loading === 'lazy' && !foto.closest('.por-aparecer, .aparece')) foto.classList.add('llego');
}, true);

// Lo que distingue a una tarjeta de otra, venga del HTML o de catalog.json
function firma(tarjeta) {
  const atributos = [...tarjeta.querySelectorAll('[href], [src], [data-agregar]')].map((el) => (
    ['href', 'src', 'srcset', 'alt', 'data-agregar'].map((a) => el.getAttribute(a)).join('|')));
  return tarjeta.className.replace(/ (por-)?aparecer?\b/g, '')
    + tarjeta.textContent.replace(/\s+/g, '') + atributos.join();
}

/* Deja la rejilla como diga el HTML nuevo sin repintar lo que ya está igual:
   así nada parpadea. Devuelve las tarjetas que se agregaron al final. */
function ponerTarjetas(html) {
  const molde = document.createElement('template');
  molde.innerHTML = html;
  const antes = [...grid.querySelectorAll('.bonsai-card')];
  const despues = [...molde.content.querySelectorAll('.bonsai-card')];
  antes.slice(despues.length).forEach((tarjeta) => tarjeta.remove());
  const agregadas = [];
  despues.forEach((nueva, i) => {
    const vieja = antes[i];
    if (!vieja) {
      grid.appendChild(nueva);
      agregadas.push(nueva);
    } else if (firma(vieja) !== firma(nueva)) {
      vieja.replaceWith(nueva);
      if (vieja.classList.contains('por-aparecer')) ocultarHastaVer(nueva);
    }
  });
  return agregadas;
}

// Renderizar las tarjetas de bonsáis
function renderCatalog() {
  // Sin datos (aún no llegan o fallaron) se quedan las tarjetas del HTML
  if (!grid || !catalogData.length) return [];

  // Cortar por el límite si no está expandido
  const visibleItems = expanded ? catalogData : catalogData.slice(0, LIMIT);

  // Generar HTML: lo mismo que tarjeta_home()
  const html = visibleItems.map(item => {
    const pagina = paginasProducto[item.id];
    const nombre = esc(item.nombreCorto || item.nombre);

    // La etiqueta solo sale si ya no está: "Disponible" no dice nada
    const badge = item.vendido
      ? `\n        <span class="badge sold">${esc(VENDIDO.test(item.badgeTexto) ? item.badgeTexto : 'Agotado')}</span>`
      : '';
    const src = item.fotoTarjeta || item.imagen;
    const imagen = `<img src="${esc(src)}" alt="${nombre}"${copias(src)} onerror="this.remove()" loading="lazy" decoding="async">`;

    const foto = pagina
      ? `<a class="shot" href="${esc(pagina)}" aria-label="Ver ${nombre}">
        ${imagen}${badge}
      </a>`
      : `<div class="shot">
        ${imagen}${badge}
      </div>`;

    const titulo = pagina
      ? `<h3><a href="${esc(pagina)}">${nombre}</a></h3>`
      : `<h3>${nombre}</h3>`;

    let boton = '';
    const coordinar = coordinados[item.id];
    // La misma condición que en tarjeta_home(): sin vender y con precio
    const seVende = !item.vendido && /[1-9]/.test(item.precio);
    if (seVende && item.entrega === 'coordinada') {
      if (coordinar) {
        boton = `<a class="btn btn-primary" href="${esc(coordinar.url)}" target="_blank" rel="noopener">Coordinar por WhatsApp</a>`;
      }
    } else if (seVende) {
      boton = `<button type="button" class="btn btn-primary" data-agregar="${esc(item.id)}">Agregar</button>`;
    }

    const altura = alturaTarjeta(item);
    let datos = altura ? `<span class="altura">${esc(altura)}</span>` : '';
    if (item.luz) datos += `<span class="luz">${esc(item.luz)}</span>`;
    const frase = item.fraseTarjeta ? `\n        <p class="frase">${esc(item.fraseTarjeta)}</p>` : '';
    const incluido = /[1-9]/.test(item.precio) ? '<span>envío incluido</span>' : '';

    return `
    <article class="bonsai-card${item.piezas ? ' es-set' : ''}">
      ${foto}
      <div class="info">
        ${titulo}${frase}
        <p class="datos">${datos}</p>
        <div class="compra">
          <div class="price"><b>${esc(item.precio)}</b>${incluido}</div>
          <div class="buy">${boton}</div>
        </div>
      </div>
    </article>
  `;
  }).join('');
  const agregadas = ponerTarjetas(html);

  // Controlar visibilidad del botón "Ver más"
  if (catalogData.length > LIMIT) {
    moreWrap.style.display = 'flex';
    moreBtn.querySelector('.btn-flecha-texto').textContent = expanded ? 'Ver menos' : 'Ver más bonsáis';
    moreBtn.setAttribute('aria-expanded', String(expanded));
  } else {
    moreWrap.style.display = 'none';
  }
  return agregadas;
}

// Cargar catálogo desde JSON
async function loadCatalog() {
  try {
    // paginas.json es opcional: si falta, las tarjetas no enlazan a ninguna ficha.
    const [res, resPaginas] = await Promise.all([
      fetch('/data/catalog.json'),
      fetch('/data/paginas.json').catch(() => null),
      fetch('/data/tienda.json').then((r) => (r.ok ? r.json() : null))
        .then((d) => { coordinados = (d && d.coordinados) || {}; }).catch(() => null),
      fetch('/data/fotos.json').then((r) => (r.ok ? r.json() : null))
        .then((d) => { fotos = (d && d.fotos) || {}; }).catch(() => null)
    ]);
    if (resPaginas && resPaginas.ok) {
      paginasProducto = await resPaginas.json().catch(() => ({}));
    }
    if (!res.ok) throw new Error('Error al cargar catálogo');
    const data = await res.json();
    const porId = new Map((Array.isArray(data) ? data : []).map(item => [item.id, item]));
    porIdCatalogo = porId;
    const publicados = [...porId.values()].filter(item => estaPublicado(item, porId));
    catalogData = publicados.filter(isValidCatalogItem)
      .map(item => ({ ...normalizeCatalogItem(item), vendido: estaVendido(item, porId) }));
    if (publicados.length !== catalogData.length) {
      console.warn(`Catálogo: se omitieron ${publicados.length - catalogData.length} bonsái(s) con datos incompletos.`);
    }
    // Un catálogo que llega vacío: se quedan las del HTML y no hay más que ver
    if (!catalogData.length && moreWrap) moreWrap.style.display = 'none';
    renderCatalog().forEach(ocultarHastaVer);
    // Con "Ver más" abierto la página no tenía su alto cuando el navegador
    // quiso volver al punto
    const punto = Number(recordado('dg_punto'));
    if (vuelve && expanded && punto) window.scrollTo({ top: punto, behavior: 'instant' });
  } catch (err) {
    console.error('Error cargando los bonsáis:', err);
    // Sin catálogo no hay más que ver
    if (moreWrap) moreWrap.style.display = 'none';
    // Fallback: mostrar mensaje en el catálogo. Si el HTML ya trae las tarjetas
    // que escribe generar_productos.py, se quedan: siguen siendo válidas.
    if (grid && !grid.querySelector('.bonsai-card')) {
      grid.innerHTML = '<p style="grid-column: 1/-1; text-align: center; color: var(--muted); padding: 40px 0;">No se pudo cargar el catálogo de bonsáis en este momento. Por favor, escríbeme directamente por WhatsApp.</p>';
    }
  }
}

// Inicializar botón "Ver más"
if (moreBtn) {
  moreBtn.addEventListener('click', () => {
    expanded = !expanded;
    recordar('dg_ver_mas', expanded ? '1' : '');
    // Si el catálogo aún no llega, se abre cuando llegue (loadCatalog)
    moreBtn.setAttribute('aria-expanded', String(expanded));
    const agregadas = renderCatalog();
    if (vigia) agregadas.forEach((tarjeta, i) => animarEntrada(tarjeta, i));
  });
}

// Cargar catálogo inicial. Solo en la home: app.js va también en las fichas y
// en el blog, que no tienen catálogo, y ahí sería bajarse dos JSON para nada.
// Los datos estructurados del catálogo los escribe generar_productos.py en
// index.html.
if (grid) {
  loadCatalog();
  window.addEventListener('pagehide', () => recordar('dg_punto', window.scrollY));
}

// --- Lógica del Lightbox (Event Delegation para compatibilidad dinámica) ---
// Los estilos viven en style.css (.dg-lightbox), no se inyectan desde aquí.
const lightbox = document.createElement('div');
lightbox.className = 'dg-lightbox';
lightbox.innerHTML = '<div class="dg-inner"><img alt=""></div>';
document.body.appendChild(lightbox);
const lightboxImg = lightbox.querySelector('img');
const lightboxInner = lightbox.querySelector('.dg-inner');

// Delegación de eventos para imágenes estáticas y dinámicas
document.body.addEventListener('click', (event) => {
  const foto = event.target;
  // Si la foto está dentro de un enlace (tarjeta que lleva a su página), dejamos navegar.
  if (foto.matches('.shot img, .gallery-shot') && !foto.closest('a')) abrirLightbox(foto);
});

function abrirLightbox(foto) {
  // Un cierre a medias no puede llevarse la foto que se abre ahora
  soltarCierre();
  lightbox.classList.remove('closing');
  // El recorte se amplía en el mismo rincón blanco (rincon.css)
  const rincon = foto.closest('.rincon');
  lightboxInner.className = rincon ? 'dg-inner rincon' : 'dg-inner';
  lightboxInner.style.cssText = rincon ? rincon.style.cssText : '';
  lightboxImg.src = foto.src;
  lightboxImg.alt = foto.alt || '';
  lightbox.classList.add('open');
  // Sin esto la página seguía desplazándose por detrás de la foto ampliada
  document.body.style.overflow = 'hidden';
}

let finLightbox;
// Quitarlo a mano y no fiarlo a { once: true }: si cierra el temporizador, el
// listener seguiría vivo y mataría la apertura siguiente en cuanto terminara su
// animación de entrada.
function soltarCierre() {
  clearTimeout(finLightbox);
  lightbox.removeEventListener('animationend', terminarCierre);
}

function terminarCierre() {
  soltarCierre();
  lightbox.classList.remove('open', 'closing');
  lightboxImg.removeAttribute('src');
}

function cerrarLightbox() {
  if (!lightbox.classList.contains('open') || lightbox.classList.contains('closing')) return;
  lightbox.classList.add('closing');
  document.body.style.overflow = '';
  // El temporizador es el respaldo: si la animación no llega a correr, la foto
  // no se queda congelada en pantalla.
  finLightbox = setTimeout(terminarCierre, 300);
  lightbox.addEventListener('animationend', terminarCierre);
}

// Cualquier punto del lightbox cierra, la foto incluida: lleva cursor
// zoom-out desde siempre y hasta ahora no hacía nada al pulsarla.
lightbox.addEventListener('click', cerrarLightbox);

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') cerrarLightbox();
});
// Un enlace a un acordeón (/#incluye) lo abre: llegar y verlo cerrado confunde.
function abrirAncla() {
  const destino = location.hash && document.getElementById(location.hash.slice(1));
  if (destino && destino.tagName === 'DETAILS') destino.open = true;
}
window.addEventListener('hashchange', abrirAncla);
document.addEventListener('click', (e) => {
  if (e.target.closest('a[href$="#incluye"]')) setTimeout(abrirAncla);
});
abrirAncla();
