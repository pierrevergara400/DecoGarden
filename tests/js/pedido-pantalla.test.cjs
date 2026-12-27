/* La ventana del pedido y el historial (pedido.js), con una página de mentira:
   cerrar y volver a abrir antes de que llegue el "atrás". */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function montar() {
  const location = { href: '' };
  const oyentes = {};
  const escuchar = (donde) => (tipo, fn) => { (oyentes[`${donde}:${tipo}`] ||= []).push(fn); };
  const elementos = {};
  // Un elemento que acepta todo lo que pedido.js le pide
  const elemento = () => ({
    hidden: true,
    dataset: {},
    style: {},
    children: [],
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {},
    querySelector: () => elemento(),
    querySelectorAll: () => [],
    setAttribute() {},
    removeAttribute() {},
    hasAttribute: () => false,
    getAttribute: () => null,
    focus() {},
    reset() {},
  });
  const porId = (id) => (elementos[id] ||= elemento());
  porId('dgPedido').addEventListener = escuchar('ventana');

  // Como en el navegador: back() llega después, con su popstate
  const pila = [null];
  let donde = 0;
  let pendientes = 0;
  const history = {
    get state() { return pila[donde]; },
    pushState(estado) { pila.splice(donde + 1); pila.push(estado); donde += 1; },
    back() { pendientes += 1; },
  };
  const llegar = () => {
    while (pendientes) {
      pendientes -= 1;
      donde -= 1;
      (oyentes['window:popstate'] || []).forEach((fn) => fn({ stopImmediatePropagation() {} }));
    }
  };

  const window = {
    DGPedido: require('../../public/assets/js/pedido-motor.js'),
    addEventListener: escuchar('window'),
    matchMedia: () => ({ matches: false }),
  };
  const document = {
    getElementById: porId,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: escuchar('document'),
    body: { children: [], classList: elemento().classList },
    documentElement: { style: { setProperty() {}, removeProperty() {}, getPropertyValue: () => '' } },
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../public/assets/js/pedido.js'), 'utf8'), {
    window,
    document,
    history,
    location,
    localStorage: { getItem: () => null, setItem() {} },
    fetch: () => new Promise(() => {}),
    setTimeout,
    clearTimeout,
    console,
  });

  const boton = (atributo) => ({
    ...elemento(),
    hasAttribute: (a) => a === atributo,
    closest() { return this; },
  });
  const tocar = (clave, atributo) => oyentes[clave].forEach(
    (fn) => fn({ target: boton(atributo), preventDefault() {} }));
  const enlace = { ...boton('data-ir'), getAttribute: () => '/#catalogo' };
  return {
    // Un enlace de la ventana que la cierra y después navega
    irA: () => (oyentes['ventana:click'] || []).forEach(
      (fn) => fn({ target: enlace, preventDefault() {} })),
    destino: () => location.href,
    abrir: () => tocar('document:click', 'data-abrir-pedido'),
    cerrar: () => tocar('ventana:click', 'data-cerrar-pedido'),
    atras: () => { history.back(); llegar(); },
    llegar,
    cerrada: () => porId('dgPedido').hidden,
    paso: () => donde,
    enLaVentana: () => !!(history.state && history.state.dgPedido),
  };
}

test('cerrar y volver a abrir antes de que llegue el "atrás"', () => {
  const p = montar();
  p.abrir();
  p.cerrar();
  p.abrir();
  p.llegar();
  assert.strictEqual(p.cerrada(), false);
  assert.ok(p.enLaVentana());
  assert.strictEqual(p.paso(), 1);
  p.atras();
  assert.strictEqual(p.cerrada(), true);
  assert.strictEqual(p.paso(), 0);
});

test('abrir, cerrar, abrir y cerrar de golpe no retrocede de más', () => {
  const p = montar();
  p.abrir();
  p.cerrar();
  p.abrir();
  p.cerrar();
  p.llegar();
  assert.strictEqual(p.cerrada(), true);
  assert.strictEqual(p.paso(), 0);
});

test('un enlace de la ventana navega cuando llega el "atrás"', () => {
  const p = montar();
  p.abrir();
  p.irA();
  p.llegar();
  assert.strictEqual(p.destino(), '/#catalogo');
});

test('si se vuelve a abrir antes del "atrás", ya no navega', () => {
  const p = montar();
  p.abrir();
  p.irA();
  p.abrir();
  p.llegar();
  assert.strictEqual(p.destino(), '');
  assert.strictEqual(p.cerrada(), false);
});
