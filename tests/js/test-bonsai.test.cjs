/* El test «Encuentra tu bonsái ideal» con los datos reales: todas las
   combinaciones de respuestas, y las pruebas del panel (pruebas-test.js). */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const RAIZ = path.join(__dirname, '..', '..');
const leer = (ruta) => fs.readFileSync(path.join(RAIZ, ruta), 'utf-8');
const M = require(path.join(RAIZ, 'public', 'assets', 'js', 'test-motor.js'));
const config = JSON.parse(leer('public/data/test-bonsai.json'));
const catalogo = JSON.parse(leer('public/data/catalog.json'));

const SIN_SOL = ['poca', 'indirecta'];
// Las que la web vende como de exterior: a quien solo tiene ventana no se le ofrecen
const DE_EXTERIOR = ['juniperus-shakan', 'bonsai-mini-juniperus-horizontalis', 'azalea', 'bosque-guayacanes',
  'bequia-imperial', 'bequia-pequena', 'junipero-dorado', 'junipero-shakan-mayor', 'flor-arana'];

/* Recorre el test como lo haría una persona: la pregunta siguiente depende de
   lo ya contestado. Las omitibles cuentan también sin respuesta. */
function* caminos(respuestas = {}, desde = null) {
  const lista = M.preguntasVisibles(config, respuestas);
  const i = desde ? lista.findIndex((p) => p.id === desde) + 1 : 0;
  const pregunta = lista[i];
  if (!pregunta) { yield respuestas; return; }
  const valores = pregunta.opciones.map((o) => o.id).concat(pregunta.omitible ? [null] : []);
  for (const v of valores) yield* caminos({ ...respuestas, [pregunta.id]: v }, pregunta.id);
}

test('todas las combinaciones dan un resultado honesto', () => {
  const productos = M.prepararProductos(catalogo, config);
  const colecciones = M.prepararColecciones(config, productos);
  let total = 0;
  let sinSol = 0;
  for (const respuestas of caminos()) {
    total += 1;
    const r = M.respuestasEfectivas(config, respuestas);
    const res = M.recomendar(productos, r, config, { colecciones });
    const caso = JSON.stringify(respuestas);
    if (SIN_SOL.includes(r.luz)) {
      sinSol += 1;
      assert.strictEqual(res.estado, 'sin-compatibles', caso);
      assert.ok(res.sinSol, caso);
      assert.strictEqual(res.resultados.length, 0, caso);
      assert.strictEqual(res.coleccion, null, caso);
      continue;
    }
    assert.ok(res.resultados.length, `con sol y sin nada que ofrecer: ${caso}`);
    for (const c of res.resultados) {
      const luz = res.luzAlternativa || r.luz;
      if (luz && luz !== 'nose') assert.ok(c.producto.perfil.luz.includes(luz), `${c.producto.id} ${caso}`);
      if (r.luz === 'sol' && !res.luzAlternativa) assert.ok(!DE_EXTERIOR.includes(c.producto.id), `${c.producto.id} ${caso}`);
    }
  }
  assert.ok(total > 1000 && sinSol > 100, `${total} combinaciones, ${sinSol} sin sol`);
});

test('lo de exterior solo dice exterior', () => {
  DE_EXTERIOR.forEach((id) => {
    assert.deepStrictEqual(config.perfiles[id].luz, ['exterior'], id);
    assert.deepStrictEqual(config.perfiles[id].lugares, ['jardin'], id);
  });
});

test('las pruebas del panel (/admin/pruebas-test) pasan', async () => {
  const window = { DGMotor: M };
  const nodo = () => ({});
  vm.runInNewContext(leer('panel/pruebas-test.js'), {
    window,
    document: { getElementById: nodo },
    console,
    fetch: async (url) => ({
      ok: true,
      json: async () => JSON.parse(leer(url.includes('catalog') ? 'public/data/catalog.json' : 'public/data/test-bonsai.json')),
    }),
  });
  for (let i = 0; i < 50 && !window.RESULTADO_PRUEBAS; i += 1) await new Promise((r) => setTimeout(r, 10));
  assert.ok(window.RESULTADO_PRUEBAS.total > 20);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(window.RESULTADO_PRUEBAS.fallos)), []);
});
