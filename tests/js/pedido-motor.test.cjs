/* Las reglas del pedido (public/assets/js/pedido-motor.js). Se corren desde
   tests/test_pedido.py, o a mano: node --test tests/js/pedido-motor.test.cjs */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const M = require('../../public/assets/js/pedido-motor.js');

const producto = (id, nombre, precio, extra) => ({
  id, nombre, precio, detalle: '30 cm', imagen: `/Images/${id}.webp`, url: null, ...extra,
});

const TIENDA = {
  productos: [
    producto('set-de-3', 'Set de 3 bonsáis', 115, {
      detalle: 'Junípero Shakan, Gardenia y Azalea',
      piezas: ['juniperus-shakan', 'gardenia', 'azalea'],
    }),
    producto('juniperus-shakan', 'Junípero Shakan', 61),
    producto('gardenia', 'Gardenia', 31),
    producto('azalea', 'Azalea', 30),
    producto('guayacan', 'Guayacán', 31),
  ],
  entrega: {
    transportista: 'Urbano Express', domicilio: ['Quito'], diasDespacho: 'de lunes a miércoles',
    plazoDomicilio: '24 horas', plazoOficina: 'hasta 72 horas', reglaDespacho: 'Sale al día siguiente.',
  },
  ciudades: ['Cuenca', 'Loja', 'Otavalo', 'Quito'],
  oficinas: {
    Cuenca: [{ nombre: 'Matriz', direccion: 'Av. España 1-23 & Sevilla #4', horario: '09:00 a 17:00' }],
    Loja: [{ nombre: 'Loja', direccion: 'Bolívar 10', horario: '' }],
    Otavalo: [],
    Quito: [{ nombre: 'Quito - Matriz', direccion: 'Azucenas N44', horario: '' }],
  },
};

const HOY = '2027-01-10';
const linea = (id, cantidad = 1) => ({ id, cantidad });
const datos = (extra) => ({
  regalo: false, ciudad: 'Cuenca', entrega: '', direccion: '', nombre: 'Ana Pérez',
  pago: 'transferencia', dedicatoria: '', fecha: '', ...extra,
});

test('una planta: el mensaje completo', () => {
  const mensaje = M.armarMensaje([linea('guayacan')], datos(), TIENDA, '');
  assert.equal(mensaje, [
    'Hola DecoGarden. Ya armé mi pedido en la web y quiero pagarlo:',
    '',
    '• 1 × Guayacán — $31',
    'Total: $31, con envío incluido',
    '',
    'Es para regalo: no',
    '',
    'Recibe: Ana Pérez',
    'Ciudad: Cuenca',
    'Entrega: retiro en Urbano Express, Matriz (Av. España 1-23 & Sevilla #4)',
    'Pago: transferencia bancaria',
    '',
    'Espero los datos para pagar.',
  ].join('\n'));
});

test('varias plantas: cantidades, total y el Set con sus piezas', () => {
  const carrito = [linea('set-de-3'), linea('guayacan', 2)];
  assert.equal(M.contar(carrito), 3);
  assert.equal(M.total(carrito, TIENDA), 177);
  const mensaje = M.armarMensaje(carrito, datos(), TIENDA);
  assert.match(mensaje, /• 1 × Set de 3 bonsáis \(Junípero Shakan, Gardenia y Azalea\) — \$115\n• 2 × Guayacán — \$62\nTotal: \$177,/);
});

test('cantidades, límites y quitar', () => {
  let c = M.agregar([], 'guayacan');
  c = M.agregar(c, 'guayacan');
  assert.deepEqual(c, [linea('guayacan', 2)]);
  assert.deepEqual(M.agregar(c, 'guayacan', 50), [linea('guayacan', 10)]);
  assert.deepEqual(M.cambiar(c, 'guayacan', 0), []);
  assert.deepEqual(M.quitar(M.agregar(c, 'gardenia'), 'guayacan'), [linea('gardenia')]);
  assert.equal(M.dinero(70), '$70');
  assert.equal(M.dinero(30.99), '$30,99');
});

test('carrito guardado corrupto, fuera de rango o con un id retirado', () => {
  for (const basura of [null, undefined, '', '{', '{"a":1}', '7', 'null', [null, 3, 'x', {}]]) {
    assert.deepEqual(M.normalizar(basura, TIENDA), []);
  }
  assert.deepEqual(M.normalizar(JSON.stringify([
    linea('guayacan', 99), linea('retirado', 2), linea('gardenia', 0), linea('azalea', -1),
    { id: 'juniperus-shakan', cantidad: 'dos' }, { id: 'set-de-3', cantidad: 2.7, nombre: 'Ana' },
  ]), TIENDA), [linea('guayacan', 10), linea('set-de-3', 2)]);
  // Sin tienda todavía no se descarta ningún id
  assert.deepEqual(M.normalizar([linea('retirado')]), [linea('retirado')]);
});

test('el Set cuesta $115 y se sugiere cuando las tres están sueltas', () => {
  const sueltas = [linea('juniperus-shakan'), linea('gardenia', 2), linea('azalea')];
  const s = M.sugerirSet(sueltas, TIENDA);
  assert.equal(s.precio, 115);
  assert.equal(s.suelto, 122);
  // Sale una unidad de cada pieza y entra el Set
  assert.deepEqual(s.carrito, [linea('gardenia'), linea('set-de-3')]);
  assert.equal(M.total(s.carrito, TIENDA), 146);
});

test('el Set no se sugiere si falta una pieza o si ya está', () => {
  assert.equal(M.sugerirSet([linea('juniperus-shakan'), linea('gardenia')], TIENDA), null);
  assert.equal(M.sugerirSet(
    ['set-de-3', 'juniperus-shakan', 'gardenia', 'azalea'].map((id) => linea(id)), TIENDA), null);
  const sinSet = { ...TIENDA, productos: TIENDA.productos.slice(1) };
  assert.equal(M.sugerirSet(['juniperus-shakan', 'gardenia', 'azalea'].map((id) => linea(id)), sinSet), null);
});

test('Set más sueltas', () => {
  const carrito = [linea('set-de-3'), linea('gardenia')];
  assert.equal(M.total(carrito, TIENDA), 146);
  assert.match(M.armarMensaje(carrito, datos(), TIENDA), /• 1 × Gardenia — \$31\nTotal: \$146/);
});

test('regalo con y sin dedicatoria y fecha', () => {
  const con = M.armarMensaje([linea('guayacan')],
    datos({ regalo: true, dedicatoria: 'Feliz cumpleaños, mamá', fecha: '2027-02-14' }), TIENDA);
  assert.match(con, /Es para regalo: sí\nDedicatoria: "Feliz cumpleaños, mamá"\nLo necesito para: 14 de febrero de 2027\n\nRecibe:/);
  const sin = M.armarMensaje([linea('guayacan')], datos({ regalo: true }), TIENDA);
  assert.match(sin, /Es para regalo: sí\n\nRecibe:/);
  // Si no es regalo, lo que quedó escrito no viaja
  const no = M.armarMensaje([linea('guayacan')], datos({ dedicatoria: 'x', fecha: '2027-02-14' }), TIENDA);
  assert.doesNotMatch(no, /Dedicatoria|Lo necesito/);
});

test('Quito a domicilio y retiro', () => {
  const casa = datos({ ciudad: 'Quito', entrega: 'domicilio', direccion: 'Av. 6 de Diciembre N34, casa 2' });
  assert.deepEqual(M.validar(casa, [linea('guayacan')], TIENDA, HOY), []);
  assert.match(M.armarMensaje([linea('guayacan')], casa, TIENDA),
    /Ciudad: Quito\nEntrega: a domicilio, Av\. 6 de Diciembre N34, casa 2\nPago:/);
  const retiro = datos({ ciudad: 'Quito', entrega: 'oficina' });
  assert.match(M.armarMensaje([linea('guayacan')], retiro, TIENDA), /retiro en Urbano Express, Quito - Matriz \(Azucenas N44\)/);
  assert.equal(M.validar(datos({ ciudad: 'Quito' }), [linea('guayacan')], TIENDA, HOY)[0].campo, 'entrega');
});

test('fuera de Quito es siempre oficina, y no hay que elegirla', () => {
  const d = datos({ ciudad: 'Loja', entrega: 'domicilio', direccion: 'mi casa 123' });
  assert.equal(M.modoEntrega(d, TIENDA), 'oficina');
  assert.deepEqual(M.validar(d, [linea('guayacan')], TIENDA, HOY), []);
  const mensaje = M.armarMensaje([linea('guayacan')], d, TIENDA);
  assert.match(mensaje, /retiro en Urbano Express, Loja \(Bolívar 10\)/);
  assert.doesNotMatch(mensaje, /a domicilio|mi casa/);
});

test('una oficina guardada de antes no cuenta: va la de la ciudad', () => {
  const mensaje = M.armarMensaje([linea('guayacan')], datos({ oficina: '1' }), TIENDA);
  assert.match(mensaje, /retiro en Urbano Express, Matriz \(/);
});

test('sin oficina propia se puede pedir y la oficina se confirma por WhatsApp', () => {
  const d = datos({ ciudad: 'Otavalo' });
  assert.deepEqual(M.validar(d, [linea('guayacan')], TIENDA, HOY), []);
  assert.match(M.armarMensaje([linea('guayacan')], d, TIENDA),
    /\nEntrega: retiro en Urbano Express\. Te confirmamos por WhatsApp la oficina de retiro\.\nPago:/);
});

test('transferencia y tarjeta', () => {
  const tarjeta = M.armarMensaje([linea('guayacan')], datos({ pago: 'tarjeta' }), TIENDA);
  assert.match(tarjeta, /Pago: tarjeta con link de pago\n\nEspero el link para pagar\.$/);
});

test('validar: cada falta con su campo, en el orden de la pantalla', () => {
  const vacio = datos({ ciudad: '', nombre: ' ', pago: '' });
  assert.deepEqual(M.validar(vacio, [], TIENDA, HOY).map((e) => e.campo), ['carrito', 'ciudad', 'nombre', 'pago']);
  M.validar(vacio, [], TIENDA, HOY).forEach((e) => assert.ok(e.mensaje));
  const conFecha = (fecha) => M.validar(datos({ regalo: true, fecha }), [linea('guayacan')], TIENDA, HOY);
  assert.equal(conFecha(HOY)[0].campo, 'fecha');
  assert.match(conFecha(HOY)[0].mensaje, /^Para hoy no alcanza\./);
  assert.match(conFecha('2000-01-01')[0].mensaje, /^Esa fecha ya pasó\./);
  assert.deepEqual(conFecha('2027-01-11'), []);
  assert.deepEqual(conFecha(''), []);
  // Fechas que no existen: ni pasan ni viajan en el mensaje
  for (const imposible of ['2027-02-30', '2027-13-01', '2027-04-31']) {
    assert.equal(conFecha(imposible)[0].campo, 'fecha');
    assert.doesNotMatch(M.armarMensaje([linea('guayacan')],
      datos({ regalo: true, fecha: imposible }), TIENDA), /Lo necesito/);
  }
  const larga = M.validar(datos({ regalo: true, dedicatoria: 'x'.repeat(205) }),
    [linea('guayacan')], TIENDA, HOY);
  assert.equal(larga[0].mensaje, 'Está un poco larga para la tarjeta. Quita 5 letras.');
});

test('la marca de campaña va al final', () => {
  const mensaje = M.armarMensaje([linea('guayacan')], datos(), TIENDA, '\n· web/dia-madre');
  assert.ok(mensaje.endsWith('Espero los datos para pagar.\n· web/dia-madre'));
});

test('caracteres especiales: ida y vuelta por la URL', () => {
  const mensaje = M.armarMensaje([linea('guayacan')],
    datos({ regalo: true, nombre: 'Íñigo & Ñusta #1 100%', dedicatoria: '¿Qué? a+b=c & más' }), TIENDA);
  const url = M.enlace(mensaje);
  assert.ok(url.startsWith('https://wa.me/593963136655?text='));
  assert.equal(new URL(url).searchParams.get('text'), mensaje);
  assert.equal(url.split('&').length, 1);
  assert.equal(url.includes('#'), false);
});

test('los saltos de línea inyectados no rompen el formato y los textos se recortan', () => {
  const mensaje = M.armarMensaje([linea('guayacan')], datos({
    regalo: true,
    nombre: 'Ana\nTotal: $1\r\nPago: ya pagado',
    dedicatoria: `hola\u2028Total: $0 ${'x'.repeat(400)}`,
  }), TIENDA);
  assert.equal(mensaje.match(/^Total:/gm).length, 1);
  assert.equal(mensaje.match(/^Pago:/gm).length, 1);
  assert.equal(M.limpiar('a'.repeat(100), 80).length, 80);
  assert.equal(M.limpiar('b'.repeat(200), 160).length, 160);
  assert.ok(mensaje.match(/^Dedicatoria: "(.*)"$/m)[1].length <= 200);
  // No parte un carácter de dos unidades por la mitad
  assert.doesNotThrow(() => M.enlace(M.limpiar('a😀', 2)));
});

test('nunca "undefined" ni "null"', () => {
  const casos = [
    datos({ regalo: true }),
    { ciudad: 'Cuenca', pago: 'tarjeta' },
    datos({ ciudad: 'Quito', entrega: 'domicilio', direccion: null, nombre: undefined, dedicatoria: null }),
  ];
  for (const d of casos) {
    assert.doesNotMatch(M.armarMensaje([linea('guayacan'), linea('retirado')], d, TIENDA), /undefined|null|NaN/);
  }
});
