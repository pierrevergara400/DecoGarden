/* La medición sin navegador: origen.js (la marca del mensaje) y pixel.js
   (qué se le manda a Meta, con un fbq de mentira; no se descarga nada). */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const JS = path.join(__dirname, '..', '..', 'public', 'assets', 'js');
const leer = (archivo) => fs.readFileSync(path.join(JS, archivo), 'utf-8');

/* Una visita: la URL con la que se entra y lo que ya recordaba la pestaña. */
function visitar(busqueda, guardado = new Map()) {
  const window = {};
  vm.runInNewContext(leer('origen.js'), {
    window,
    location: { search: busqueda },
    URLSearchParams,
    URL,
    sessionStorage: {
      getItem: (k) => (guardado.has(k) ? guardado.get(k) : null),
      setItem: (k, v) => guardado.set(k, v),
    },
    document: { addEventListener() {} },
  });
  return window.dgOrigen();
}

test('campaña y anuncio', () => {
  assert.strictEqual(visitar('?utm_campaign=set-3&utm_content=c1-foto'), '\n· web/set-3/c1-foto');
});

test('sin utm no hay marca', () => {
  assert.strictEqual(visitar(''), '');
  assert.strictEqual(visitar('?utm_content=c1-foto'), '');
});

test('solo campaña, solo origen o solo fbclid', () => {
  assert.strictEqual(visitar('?utm_campaign=set-3'), '\n· web/set-3');
  assert.strictEqual(visitar('?utm_source=instagram&utm_content=bio'), '\n· web/instagram/bio');
  assert.strictEqual(visitar('?fbclid=abc'), '\n· web/meta');
});

test('un valor raro se limpia y se recorta', () => {
  const raro = `?utm_campaign=${encodeURIComponent('Set 3 ¡YA!\nTotal: $1')}`
    + `&utm_content=${encodeURIComponent('<b>a/b</b>' + 'x'.repeat(80))}`;
  const marca = visitar(raro);
  assert.match(marca, /^\n· web\/[a-z0-9_-]{1,24}\/[a-z0-9_-]{1,24}$/);
  assert.strictEqual(marca, '\n· web/set-3-ya-total-1/b-a-b-b-xxxxxxxxxxxxxxxx');
  assert.strictEqual(visitar('?utm_campaign=%2F%2F%2F&utm_content=a'), '');
  assert.strictEqual(visitar(`?utm_campaign=${'a'.repeat(23)}-b`), `\n· web/${'a'.repeat(23)}`);
});

test('se recuerda entre páginas y un anuncio nuevo reemplaza a los dos', () => {
  const pestana = new Map();
  visitar('?utm_campaign=set-3&utm_content=c1-foto', pestana);
  assert.strictEqual(visitar('', pestana), '\n· web/set-3/c1-foto');
  assert.strictEqual(visitar('?utm_campaign=regalo', pestana), '\n· web/regalo');
  assert.strictEqual(visitar('', pestana), '\n· web/regalo');
});

/* pixel.js con las cookies como se diga. Devuelve lo que se le pidió a Meta. */
function pixel({ cookie = '', producto } = {}) {
  const meta = [];
  const scripts = [];
  const oyentes = [];
  const window = { DG_PRODUCTO: producto, fbq: (...args) => meta.push(args) };
  const nodo = { parentNode: { insertBefore: (s) => scripts.push(s.src) } };
  vm.runInNewContext(leer('pixel.js'), {
    window,
    fbq: window.fbq,
    document: {
      cookie,
      title: 'Prueba',
      readyState: 'loading',
      addEventListener: (tipo, fn) => oyentes.push([tipo, fn]),
      createElement: () => ({}),
      getElementsByTagName: () => [nodo],
    },
  });
  const tocar = (atributos) => oyentes.filter(([t]) => t === 'click').forEach(([, fn]) => fn({
    target: {
      closest: (s) => (s === 'a[href*="wa.me"]' ? { hasAttribute: (a) => a in atributos } : null),
    },
    preventDefault() {},
  }));
  return { meta, window, tocar };
}

const AZALEA = { id: 'azalea', nombre: 'Azalea', precio: 30 };

test('sin cookies aceptadas no se le manda nada a Meta', () => {
  ['', 'dg_consent=denied'].forEach((cookie) => {
    const p = pixel({ cookie, producto: AZALEA });
    p.window.dgTrack('AddToCart', {});
    p.tocar({});
    assert.deepStrictEqual(p.meta, []);
  });
});

test('con cookies: ViewContent del producto y Contact solo en enlaces sueltos', () => {
  const p = pixel({ cookie: 'dg_consent=granted', producto: AZALEA });
  const eventos = () => p.meta.filter((a) => a[0] === 'track').map((a) => a[1]);
  assert.deepStrictEqual(eventos(), ['PageView', 'ViewContent']);
  p.tocar({ 'data-sin-contacto': true });
  p.tocar({});
  assert.deepStrictEqual(eventos(), ['PageView', 'ViewContent', 'Contact']);
});

test('el enlace de WhatsApp sale con %20 y la marca una sola vez', () => {
  let alTocar;
  vm.runInNewContext(leer('origen.js'), {
    window: {},
    location: { search: '?utm_campaign=prueba' },
    URLSearchParams,
    URL,
    sessionStorage: { getItem: () => null, setItem() {} },
    document: { addEventListener: (tipo, fn) => { alTocar = fn; } },
  });
  const link = { href: `https://wa.me/593963136655?text=${encodeURIComponent('Hola, 2 + 1 bonsáis')}` };
  const toque = { target: { closest: () => link } };
  alTocar(toque);
  alTocar(toque);
  const consulta = link.href.split('?')[1];
  assert.ok(!consulta.includes('+'), consulta);
  assert.ok(consulta.includes('%20') && consulta.includes('%2B'), consulta);
  assert.strictEqual(decodeURIComponent(consulta.replace('text=', '')), 'Hola, 2 + 1 bonsáis\n· web/prueba');
});
