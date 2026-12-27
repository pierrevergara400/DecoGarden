/* app.js con una página de mentira: el catálogo de la portada que no llega y la
   foto ampliada que se cierra y se vuelve a abrir. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const CODIGO = fs.readFileSync(path.join(__dirname, '../../public/assets/js/app.js'), 'utf8');

function elemento() {
  const clases = new Set();
  const oyentes = {};
  const atributos = {};
  return {
    style: {},
    classList: {
      add: (...c) => c.forEach((x) => clases.add(x)),
      remove: (...c) => c.forEach((x) => clases.delete(x)),
      contains: (c) => clases.has(c),
    },
    addEventListener(tipo, fn) { (oyentes[tipo] ||= new Set()).add(fn); },
    removeEventListener(tipo, fn) { oyentes[tipo]?.delete(fn); },
    lanzar(tipo, evento = {}) { [...(oyentes[tipo] || [])].forEach((fn) => fn(evento)); },
    setAttribute(a, v) { atributos[a] = v; },
    getAttribute: (a) => atributos[a] ?? null,
    removeAttribute(a) { delete atributos[a]; if (a === 'src') this.src = ''; },
    querySelector: () => null,
    querySelectorAll: () => [],
    appendChild() {},
  };
}

function montar({ conCatalogo, fetch }) {
  const lightbox = elemento();
  const img = elemento();
  const interior = elemento();
  lightbox.querySelector = (s) => (s === 'img' ? img : interior);
  const rejilla = elemento();
  rejilla.querySelector = () => elemento(); // ya trae tarjetas del HTML
  // Cualquier cambio en las tarjetas pasa por aquí
  let tocada = false;
  rejilla.querySelectorAll = () => { tocada = true; return []; };
  const masCaja = elemento();
  const boton = elemento();
  boton.querySelector = () => elemento();
  const body = elemento();
  const documento = elemento();
  Object.assign(documento, {
    body,
    getElementById: () => (conCatalogo ? boton : null),
    querySelector: (s) => (!conCatalogo ? null : s === '.catalog-grid' ? rejilla : masCaja),
    createElement: (t) => (t === 'div' ? lightbox : Object.assign(elemento(), { content: elemento() })),
  });
  // Un reloj que se adelanta a mano
  let ahora = 0;
  let relojes = [];
  const ventana = Object.assign(elemento(), { matchMedia: () => ({ matches: true }), scrollY: 0 });
  vm.runInNewContext(CODIGO, {
    document: documento,
    window: ventana,
    location: { hash: '' },
    performance: { getEntriesByType: () => [] },
    sessionStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, warn() {}, error() {} },
    fetch,
    setTimeout: (fn, ms) => { const r = { fn, en: ahora + ms }; relojes.push(r); return r; },
    clearTimeout: (r) => { relojes = relojes.filter((x) => x !== r); },
  });
  return {
    boton,
    masCaja,
    tocada: () => tocada,
    lightbox,
    img,
    abrir: (src) => body.lanzar('click', {
      target: { src, alt: '', matches: () => true, closest: () => null },
    }),
    escape: () => documento.lanzar('keydown', { key: 'Escape' }),
    pasar(ms) {
      ahora += ms;
      relojes.filter((r) => r.en <= ahora).forEach((r) => { relojes = relojes.filter((x) => x !== r); r.fn(); });
    },
  };
}

const vacio = () => new Promise((r) => setImmediate(r));

test('"Ver más" antes de que llegue el catálogo no borra las tarjetas', () => {
  const p = montar({ conCatalogo: true, fetch: () => new Promise(() => {}) });
  p.boton.lanzar('click');
  assert.strictEqual(p.tocada(), false);
  assert.strictEqual(p.boton.getAttribute('aria-expanded'), 'true');
});

test('si el catálogo falla, "Ver más" se oculta y las tarjetas se quedan', async () => {
  const p = montar({ conCatalogo: true, fetch: () => Promise.reject(new Error('sin red')) });
  await vacio();
  p.boton.lanzar('click');
  assert.strictEqual(p.masCaja.style.display, 'none');
  assert.strictEqual(p.tocada(), false);
});

test('si el catálogo llega vacío, "Ver más" se oculta', async () => {
  const p = montar({
    conCatalogo: true,
    fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve([]) }),
  });
  await vacio();
  assert.strictEqual(p.masCaja.style.display, 'none');
  assert.strictEqual(p.tocada(), false);
});

for (const espera of [0, 50, 150, 250]) {
  test(`cerrar la foto y abrir otra a los ${espera} ms no la cierra`, () => {
    const p = montar({ conCatalogo: false });
    p.abrir('uno.webp');
    p.escape();
    p.pasar(espera);
    p.abrir('dos.webp');
    p.lightbox.lanzar('animationend'); // termina la entrada de la nueva
    p.pasar(400);
    assert.ok(p.lightbox.classList.contains('open'));
    assert.strictEqual(p.img.src, 'dos.webp');
  });
}

test('al cerrar, la foto se quita cuando termina la animación', () => {
  const p = montar({ conCatalogo: false });
  p.abrir('uno.webp');
  p.escape();
  p.lightbox.lanzar('animationend');
  assert.strictEqual(p.lightbox.classList.contains('open'), false);
  assert.strictEqual(p.img.src, '');
});
