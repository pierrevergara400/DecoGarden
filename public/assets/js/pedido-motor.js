/* ==========================================================================
   pedido-motor.js — las reglas del pedido, sin pantalla.

   El carrito, los totales, la sugerencia del Set, la validación, el mensaje de
   WhatsApp y el enlace. No toca el DOM ni guarda nada: recibe datos y
   devuelve datos, así se prueba con Node (tests/js/pedido-motor.test.cjs).

   El carrito es una lista de {id, cantidad}. Los precios no se guardan nunca:
   salen de data/tienda.json.
   ========================================================================== */
(function (raiz) {
  'use strict';

  const MAXIMO = 10;
  const WHATSAPP = 'https://wa.me/593963136655';
  // El mismo número, como se lee: "+593 96 313 6655"
  const TELEFONO = WHATSAPP.replace(/^\D+(\d{3})(\d{2})(\d{3})(\d{4})$/, '+$1 $2 $3 $4');
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
    'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const SIN_OFICINA = 'Te confirmamos por WhatsApp la oficina de retiro.';
  const LARGOS = { nombre: 80, direccion: 160, dedicatoria: 200 };
  const PAGOS = {
    transferencia: ['transferencia bancaria', 'Espero los datos para pagar.'],
    tarjeta: ['tarjeta con link de pago', 'Espero el link para pagar.'],
  };

  const porId = (tienda) => new Map(tienda.productos.map((p) => [p.id, p]));

  /* --- El carrito ---------------------------------------------------------
     Lo guardado puede venir roto, de una versión vieja o nombrar un bonsái que
     ya no se vende: aquí se limpia en vez de fallar. Sin tienda (todavía no
     cargó) no se descarta ningún id. */

  function normalizar(guardado, tienda) {
    let lista = guardado;
    if (typeof lista === 'string') {
      try { lista = JSON.parse(lista); } catch (e) { return []; }
    }
    if (!Array.isArray(lista)) return [];
    const validos = tienda ? porId(tienda) : null;
    const carrito = [];
    lista.forEach((linea) => {
      if (!linea || typeof linea.id !== 'string' || !linea.id) return;
      if (validos && !validos.has(linea.id)) return;
      const n = Math.floor(Number(linea.cantidad));
      if (!Number.isFinite(n) || n < 1) return;
      const ya = carrito.find((l) => l.id === linea.id);
      if (ya) ya.cantidad = Math.min(MAXIMO, ya.cantidad + n);
      else carrito.push({ id: linea.id, cantidad: Math.min(MAXIMO, n) });
    });
    return carrito;
  }

  // Cambiar a 0 (o menos) quita la línea. Una línea nueva va al final.
  function cambiar(carrito, id, cantidad) {
    const n = Math.min(MAXIMO, Math.floor(Number(cantidad)) || 0);
    if (n < 1) return carrito.filter((l) => l.id !== id);
    if (!carrito.some((l) => l.id === id)) return carrito.concat({ id, cantidad: n });
    return carrito.map((l) => (l.id === id ? { id, cantidad: n } : l));
  }

  const cantidadDe = (carrito, id) => (carrito.find((l) => l.id === id) || { cantidad: 0 }).cantidad;
  const agregar = (carrito, id, n = 1) => cambiar(carrito, id, cantidadDe(carrito, id) + n);
  const quitar = (carrito, id) => cambiar(carrito, id, 0);
  const contar = (carrito) => carrito.reduce((t, l) => t + l.cantidad, 0);

  function total(carrito, tienda) {
    const productos = porId(tienda);
    const suma = carrito.reduce(
      (t, l) => t + (productos.has(l.id) ? productos.get(l.id).precio * l.cantidad : 0), 0);
    return Math.round(suma * 100) / 100;
  }

  // Como en el catálogo: "$30,99", y "$70" si es redondo.
  function dinero(n) {
    const r = Math.round(n * 100) / 100;
    return '$' + (Number.isInteger(r) ? String(r) : r.toFixed(2).replace('.', ','));
  }

  /* Si están sueltas todas las piezas de un set y juntas suman más que él, se
     propone el cambio: sale UNA unidad de cada pieza y entra el set. Con el
     set ya en el pedido no se insiste. */
  function sugerirSet(carrito, tienda) {
    const productos = porId(tienda);
    for (const set of tienda.productos) {
      if (!set.piezas || !set.piezas.length || cantidadDe(carrito, set.id)) continue;
      if (!set.piezas.every((id) => productos.has(id) && cantidadDe(carrito, id))) continue;
      const suelto = set.piezas.reduce((t, id) => t + productos.get(id).precio, 0);
      if (suelto <= set.precio) continue;
      let nuevo = carrito;
      set.piezas.forEach((id) => { nuevo = cambiar(nuevo, id, cantidadDe(nuevo, id) - 1); });
      return { id: set.id, precio: set.precio, suelto, carrito: agregar(nuevo, set.id) };
    }
    return null;
  }

  /* --- Entrega ------------------------------------------------------------ */

  // Donde no hay domicilio, el retiro es la única forma y no se pregunta.
  function modoEntrega(datos, tienda) {
    if (!datos.ciudad) return null;
    if (!tienda.entrega.domicilio.includes(datos.ciudad)) return 'oficina';
    return datos.entrega === 'domicilio' || datos.entrega === 'oficina' ? datos.entrega : null;
  }

  // Una oficina por ciudad: no se elige. null donde Urbano no tiene la suya.
  const oficinaElegida = (datos, tienda) => (tienda.oficinas[datos.ciudad] || [])[0] || null;

  /* --- Textos libres ------------------------------------------------------
     Sin saltos de línea: nadie debe poder escribir en la dedicatoria una
     línea que parezca otro total u otra forma de pago. Se corta por letras y
     no por unidades UTF-16, para no partir un carácter por la mitad. */
  function limpiar(texto, maximo) {
    const plano = String(texto == null ? '' : texto)
      .replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    const letras = Array.from(plano).filter((c) => !/^[\ud800-\udfff]$/.test(c));
    return letras.slice(0, maximo || letras.length).join('').trim();
  }

  // hoy: "AAAA-MM-DD". La fecha más temprana que se puede pedir es mañana.
  function manana(hoy) {
    const d = new Date(hoy + 'T12:00:00Z');
    d.setUTCDate(d.getUTCDate() + 1);
    return d.toISOString().slice(0, 10);
  }

  // "2027-02-30" tiene la forma de una fecha, pero no existe
  function fechaReal(fecha) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(fecha)) return false;
    const d = new Date(fecha + 'T12:00:00Z');
    return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === fecha;
  }

  // "14 de febrero de 2027": en números se confunde el día con el mes
  function fechaEscrita(fecha) {
    const [anio, mes, dia] = fecha.split('-').map(Number);
    return `${dia} de ${MESES[mes - 1]} de ${anio}`;
  }

  /* Los errores en el orden en que aparecen en pantalla: [] si todo está. */
  function validar(datos, carrito, tienda, hoy) {
    const errores = [];
    const falta = (campo, mensaje) => errores.push({ campo, mensaje });
    if (!normalizar(carrito, tienda).length) falta('carrito', 'Agrega al menos un bonsái.');
    const conCiudad = tienda.ciudades.includes(datos.ciudad);
    if (!conCiudad) falta('ciudad', 'Elige la ciudad de entrega.');
    const modo = conCiudad ? modoEntrega(datos, tienda) : null;
    if (conCiudad && !modo) falta('entrega', 'Dinos si va a domicilio o si lo retiras en oficina.');
    const direccion = limpiar(datos.direccion);
    if (modo === 'domicilio' && !direccion) {
      falta('direccion', `Escribe la dirección para la entrega en ${datos.ciudad}.`);
    } else if (modo === 'domicilio' && direccion.length < 5) {
      falta('direccion', 'Falta un poco más: agrega calle, número y una referencia.');
    }
    if (limpiar(datos.nombre).length < 2) falta('nombre', 'Escribe el nombre de quien lo recibe.');
    if (!Object.prototype.hasOwnProperty.call(PAGOS, datos.pago)) {
      falta('pago', 'Elige transferencia o tarjeta.');
    }
    const sobran = Array.from(limpiar(datos.dedicatoria)).length - LARGOS.dedicatoria;
    if (datos.regalo && sobran > 0) {
      falta('dedicatoria', `Está un poco larga para la tarjeta. Quita ${sobran} letras.`);
    }
    if (datos.regalo && datos.fecha && hoy
        && (!fechaReal(datos.fecha) || datos.fecha < manana(hoy))) {
      falta('fecha', datos.fecha === hoy
        ? 'Para hoy no alcanza. Elige otra fecha o déjala en blanco.'
        : 'Esa fecha ya pasó. Elige otra o déjala en blanco.');
    }
    return errores;
  }

  /* --- El mensaje ---------------------------------------------------------
     Sin emojis: en algunos navegadores de escritorio llegan rotos. La marca
     de la campaña (dgOrigen()) va al final, tal como llega. */
  function armarMensaje(carrito, datos, tienda, marca) {
    const productos = porId(tienda);
    const lineas = normalizar(carrito, tienda).map((l) => {
      const p = productos.get(l.id);
      const piezas = p.piezas ? ` (${p.detalle})` : '';
      return `• ${l.cantidad} × ${p.nombre}${piezas} — ${dinero(p.precio * l.cantidad)}`;
    });

    const regalo = [`Es para regalo: ${datos.regalo ? 'sí' : 'no'}`];
    if (datos.regalo) {
      const dedicatoria = limpiar(datos.dedicatoria, LARGOS.dedicatoria);
      if (dedicatoria) regalo.push(`Dedicatoria: "${dedicatoria}"`);
      if (fechaReal(datos.fecha)) {
        regalo.push(`Lo necesito para: ${fechaEscrita(datos.fecha)}`);
      }
    }

    let entrega;
    if (modoEntrega(datos, tienda) === 'domicilio') {
      entrega = `Entrega: a domicilio, ${limpiar(datos.direccion, LARGOS.direccion)}`;
    } else {
      const o = oficinaElegida(datos, tienda);
      const direccion = o ? limpiar(o.direccion) : '';
      entrega = `Entrega: retiro en ${tienda.entrega.transportista}` + (o
        ? `, ${limpiar(o.nombre)}` + (direccion ? ` (${direccion})` : '')
        : `. ${SIN_OFICINA}`);
    }

    const [pago, cierre] = PAGOS[datos.pago] || PAGOS.transferencia;

    return [
      'Hola DecoGarden. Ya armé mi pedido en la web y quiero pagarlo:',
      '',
      ...lineas,
      `Total: ${dinero(total(carrito, tienda))}, con envío incluido`,
      '',
      ...regalo,
      '',
      `Recibe: ${limpiar(datos.nombre, LARGOS.nombre)}`,
      `Ciudad: ${datos.ciudad}`,
      entrega,
      `Pago: ${pago}`,
      '',
      cierre,
    ].join('\n') + (marca || '');
  }

  const enlace = (mensaje) => `${WHATSAPP}?text=${encodeURIComponent(mensaje)}`;

  const DGPedido = {
    MAXIMO, TELEFONO, SIN_OFICINA, normalizar, agregar, cambiar, quitar, cantidadDe, contar, total, dinero, sugerirSet,
    modoEntrega, oficinaElegida, limpiar, manana, validar, armarMensaje, enlace,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = DGPedido;
  else raiz.DGPedido = DGPedido;
})(typeof window !== 'undefined' ? window : globalThis);
