/* ==========================================================================
   pedido.js — la pantalla del pedido: el botón del carrito, los botones
   [data-agregar] y [data-pedir], la ventana con sus pasos y la barra fija de
   las fichas. Las reglas están en pedido-motor.js.

   En el teléfono solo se guarda qué bonsáis y cuántos (localStorage,
   dg_pedido). Nunca el nombre, la dirección ni la dedicatoria.
   ========================================================================== */
(function () {
  'use strict';

  const M = window.DGPedido;
  const CLAVE = 'dg_pedido';
  const CLAVE_LEAD = 'dg_pedido_lead';
  const $ = (id) => document.getElementById(id);

  const ventana = $('dgPedido');
  if (!M || !ventana) return;

  const panel = ventana.querySelector('.dg-panel');
  const form = $('dgForm');
  const pasos = [...form.querySelectorAll('[data-paso]')];
  const aviso = $('dgAviso');

  let tienda = null;
  let cargando = null;
  let paso = 1;
  let quitado = null;      // lo recién quitado (una línea o todo), para "Deshacer"
  let mensaje = '';
  let quienAbrio = null;
  let inertes = [];
  let porMedir = false;    // falta el InitiateCheckout de esta apertura
  let estado = '';         // lo que acaba de pasar, arriba del paso 1

  function esc(texto) {
    return String(texto == null ? '' : texto)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* --- Guardado -------------------------------------------------------------
     Si el navegador no deja guardar (modo privado, cuota llena), el pedido
     vive en memoria mientras dure la página. */
  let memoria = [];
  let sinAlmacen = false;

  function leer() {
    if (!sinAlmacen) {
      try {
        memoria = M.normalizar(localStorage.getItem(CLAVE), tienda);
      } catch (e) {
        sinAlmacen = true;
      }
    }
    return M.normalizar(memoria, tienda);
  }

  function guardar(carrito) {
    memoria = carrito;
    try {
      localStorage.setItem(CLAVE, JSON.stringify(carrito));
      sinAlmacen = false;
    } catch (e) {
      sinAlmacen = true;
    }
    pintarContador();
  }

  function pintarContador() {
    const n = M.contar(leer());
    document.querySelectorAll('.dg-carrito').forEach((boton) => {
      boton.setAttribute('aria-label',
        n ? `Ver mi pedido, ${n} ${n === 1 ? 'bonsái' : 'bonsáis'}` : 'Ver mi pedido');
      const num = boton.querySelector('.dg-carrito-num');
      num.textContent = n;
      num.hidden = n === 0;
    });
  }

  /* --- La tienda ------------------------------------------------------------ */

  function cargar() {
    if (!cargando) {
      cargando = fetch('/data/tienda.json')
        .then((r) => {
          if (!r.ok) throw new Error(`tienda.json: ${r.status}`);
          return r.json();
        })
        .then((datos) => {
          tienda = datos;
          limpiarRetirados();
          prepararCiudades();
          pintarContador();
          return datos;
        })
        .catch((e) => {
          // Con la tienda ya cargada el fallo no es de la red: fue al pintarla
          if (!tienda) cargando = null; // la próxima vez se vuelve a intentar
          console.warn('No se pudo cargar la tienda', e);
          throw e;
        });
    }
    return cargando;
  }

  const producto = (id) => tienda && tienda.productos.find((p) => p.id === id);

  /* --- Medición ------------------------------------------------------------- */

  function medir(evento, carrito, extra) {
    if (typeof window.dgTrack !== 'function' || !carrito.length) return;
    window.dgTrack(evento, Object.assign({
      content_ids: carrito.map((l) => l.id),
      contents: carrito.map((l) => ({ id: l.id, quantity: l.cantidad })),
      content_name: carrito.map((l) => (producto(l.id) || {}).nombre || l.id).join(', '),
      content_type: 'product',
      value: M.total(carrito, tienda),
      currency: 'USD',
    }, extra));
  }

  /* --- Agregar -------------------------------------------------------------- */

  // Dice si de verdad entró: al tope no cambia nada y no hay que celebrarlo
  function sumar(id) {
    const antes = leer();
    const despues = M.agregar(antes, id);
    guardar(despues);
    const entro = M.cantidadDe(despues, id) > M.cantidadDe(antes, id);
    if (entro) medir('AddToCart', [{ id, cantidad: 1 }]);
    return entro;
  }

  function mostrarAviso(p, entro) {
    const img = $('dgAvisoImagen');
    img.src = p.imagen;
    img.classList.toggle('es-set', !!p.piezas);
    $('dgAvisoTitulo').textContent = entro ? 'Agregado a tu pedido'
      : `Ya tienes ${M.MAXIMO} bonsáis en tu pedido. Para más, escríbenos por WhatsApp.`;
    $('dgAvisoNombre').textContent = p.nombre;
    $('dgAvisoPrecio').textContent = M.dinero(p.precio);
    aviso.hidden = false;
    $('dgAnuncio').textContent = entro
      ? `${p.nombre}, ${M.dinero(p.precio)}, agregado a tu pedido.` : $('dgAvisoTitulo').textContent;
  }

  /* Lo que estaba guardado y ya no se vende se quita, avisando. */
  function limpiarRetirados() {
    let antes = memoria;
    if (!sinAlmacen) {
      try { antes = M.normalizar(localStorage.getItem(CLAVE)); } catch (e) { sinAlmacen = true; }
    }
    const fuera = antes.filter((l) => !producto(l.id));
    if (!fuera.length) return;
    guardar(M.normalizar(antes, tienda));
    // Sin nombre publicado (oculto o desconocido) se avisa sin nombrarlo
    const avisos = fuera.map((l) => {
      const coordinado = (tienda.coordinados || {})[l.id];
      if (coordinado) return coordinado.aviso;
      return `${(tienda.retirados || {})[l.id] || 'Un bonsái'} ya no está en el catálogo y lo quitamos de tu pedido.`;
    });
    estado = [...new Set(avisos)].join(' ');
  }

  function cerrarAviso() {
    aviso.hidden = true;
    $('dgAnuncio').textContent = '';
  }

  function agregarDesdePagina(id, boton) {
    cargar().then(() => {
      const p = producto(id);
      if (!p) { abrir(boton); return; }
      mostrarAviso(p, sumar(id));
    }).catch((e) => {
      if (tienda) console.error(e);
      else abrir(boton);
    });
  }

  /* --- Abrir y cerrar -------------------------------------------------------
     La ventana tiene su propia entrada en el historial: el botón "atrás" del
     teléfono la cierra en vez de sacar a la persona de la página. */
  let atrasPendiente = 0;
  let despuesDeCerrar = null;

  function apagarFondo(si) {
    if (si) {
      inertes = [...document.body.children].filter((el) => el !== ventana && !el.inert
        && el.tagName !== 'SCRIPT');
      inertes.forEach((el) => { el.inert = true; });
    } else {
      inertes.forEach((el) => { el.inert = false; });
      inertes = [];
    }
  }

  /* Al cerrar, la ventana se sigue pintando lo que tarda en bajar (pedido.css):
     para todo lo demás ya está cerrada. */
  let finSalida = 0;
  function terminarSalida() {
    clearTimeout(finSalida);
    ventana.classList.remove('saliendo');
    ventana.inert = false;
  }

  function abrir(boton, pedir) {
    const nueva = ventana.hidden;
    // Lo pendiente de un cierre anterior ya no vale: la volvieron a abrir
    despuesDeCerrar = null;
    terminarSalida();
    cerrarAviso();
    if (nueva) {
      quienAbrio = boton;
      porMedir = true;
      ventana.hidden = false;
      document.body.classList.add('dg-abierto');
      apagarFondo(true);
      // Si el "atrás" del cierre todavía no llega, la entrada se pone cuando llegue
      if (!atrasPendiente) apuntar();
      irA(1);
      quitado = null;
      $('dgSumar').open = false;
    }
    if (boton && boton.hasAttribute('data-regalo')) {
      form.querySelector('input[name="para"][value="regalo"]').checked = true;
    }
    $('dgFallo').hidden = true;
    $('dgCargando').hidden = !!tienda;
    pintar();
    panel.focus({ preventScroll: true });

    cargar().then(() => {
      $('dgCargando').hidden = true;
      if (pedir && producto(pedir) && !M.cantidadDe(leer(), pedir)) sumar(pedir);
      pintar();
      // Una vez por apertura, también si hubo que tocar "Intentar otra vez"
      if (porMedir) {
        porMedir = false;
        medir('InitiateCheckout', leer(), { num_items: M.contar(leer()) });
      }
    }).catch((e) => {
      $('dgCargando').hidden = true;
      // Solo es "no cargaron los precios" si de verdad no llegaron
      if (tienda) console.error(e);
      else $('dgFallo').hidden = false;
    });
  }

  function ocultar() {
    if (ventana.hidden) return;
    estado = '';
    ventana.hidden = true;
    ventana.classList.add('saliendo');
    ventana.inert = true;
    finSalida = setTimeout(terminarSalida, 400);
    document.body.classList.remove('dg-abierto');
    apagarFondo(false);
    // Si quien abrió ya no está a la vista (el aviso, una tarjeta repintada),
    // el foco vuelve al botón del carrito.
    const destino = quienAbrio && quienAbrio.isConnected && quienAbrio.offsetParent
      ? quienAbrio : document.querySelector('.dg-carrito');
    if (destino) destino.focus({ preventScroll: true });
  }

  function apuntar() {
    history.pushState(Object.assign({}, history.state, { dgPedido: true }), '');
  }

  function cerrar(luego) {
    if (ventana.hidden) return;
    despuesDeCerrar = luego || null;
    ocultar();
    // Con un "atrás" en camino no hay entrada nuestra que quitar
    if (atrasPendiente) return;
    if (history.state && history.state.dgPedido) {
      atrasPendiente += 1;
      history.back();
    } else if (despuesDeCerrar) {
      despuesDeCerrar();
    }
  }

  // En captura y cortando el evento: el test tiene su propio popstate y
  // repintaría los resultados al cerrar el pedido.
  window.addEventListener('popstate', (e) => {
    if (atrasPendiente) {
      atrasPendiente -= 1;
      e.stopImmediatePropagation();
      if (despuesDeCerrar) despuesDeCerrar();
      despuesDeCerrar = null;
      // La volvieron a abrir mientras tanto
      if (!ventana.hidden) apuntar();
    } else if (!ventana.hidden) {
      e.stopImmediatePropagation();
      ocultar();
    }
  }, true);

  /* --- Pintar --------------------------------------------------------------- */

  function datos() {
    const f = new FormData(form);
    return {
      regalo: f.get('para') === 'regalo',
      ciudad: f.get('ciudad') || '',
      entrega: f.get('entrega') || '',
      direccion: f.get('direccion') || '',
      nombre: f.get('nombre') || '',
      pago: f.get('pago') || '',
      dedicatoria: f.get('dedicatoria') || '',
      fecha: f.get('fecha') || '',
    };
  }

  function irA(n) {
    paso = n;
    pintar();
    $('dgCuerpo').scrollTop = 0;
  }

  function pintar() {
    pasos.forEach((s) => { s.hidden = !tienda || Number(s.dataset.paso) !== paso; });
    $('dgPasoNum').hidden = paso === 3;
    [...$('dgPasoNum').children].forEach((s, i) => {
      if (i === paso - 1) s.setAttribute('aria-current', 'step');
      else s.removeAttribute('aria-current');
    });
    $('dgTitulo').textContent = paso === 3
      ? 'Tu pedido está listo. Falta enviarlo por WhatsApp.' : 'Tu pedido';
    const carrito = leer();
    $('dgPie').hidden = !tienda || paso === 3 || !carrito.length;
    $('dgVolver').hidden = paso !== 2;
    if (!tienda) return;
    $('dgTotal').textContent = M.dinero(M.total(carrito, tienda));
    $('dgSinPago').hidden = paso !== 2;
    $('dgSeguir').textContent = paso === 2 ? 'Enviar pedido por WhatsApp' : 'Continuar con la entrega';
    if (paso === 1) pintarPedido(carrito);
    if (paso === 2) pintarEntrega();
  }

  const foto = (p) =>
    `<img src="${esc(p.imagen)}" alt="" class="${p.piezas ? 'es-set' : ''}" width="58" height="58">`;

  function pintarPedido(carrito) {
    $('dgLineas').innerHTML = carrito.map((l) => {
      const p = producto(l.id);
      return `<li class="dg-linea" data-linea="${esc(p.id)}" tabindex="-1">
        ${foto(p)}
        <div><strong>${esc(p.nombre)}</strong><small>${esc(p.detalle)}</small></div>
        <span class="dg-precio">${M.dinero(p.precio * l.cantidad)}</span>
        <div class="dg-cantidad">
          <button type="button" data-menos="${esc(p.id)}" aria-label="Quitar uno de ${esc(p.nombre)}">−</button>
          <output>${l.cantidad}</output>
          <button type="button" data-mas="${esc(p.id)}" aria-label="Agregar uno de ${esc(p.nombre)}"${l.cantidad >= M.MAXIMO ? ' disabled' : ''}>+</button>
          <button type="button" class="dg-enlace" data-quitar="${esc(p.id)}" aria-label="Quitar ${esc(p.nombre)}">Quitar</button>
        </div>
      </li>`;
    }).join('');

    $('dgVacio').hidden = carrito.length > 0;
    $('dgEstado').hidden = !estado;
    $('dgEstado').textContent = estado;
    // La página del Set se enlaza solo cuando existe (tienda.json trae su url)
    const set = tienda.productos.find((p) => p.piezas && p.url);
    $('dgVerSet').hidden = !set;
    if (set) $('dgVerSet').href = set.url;
    $('dgExtras').hidden = !carrito.length;
    $('dgDeshacer').hidden = !quitado;
    if (quitado) {
      $('dgDeshacerTexto').textContent = quitado.todo
        ? 'Vaciaste tu pedido.' : `Quitaste ${producto(quitado.id).nombre}.`;
    }

    const s = M.sugerirSet(carrito, tienda);
    $('dgSugerencia').hidden = !s;
    if (s) {
      const juego = producto(s.id);
      const nombres = juego.piezas.map((id) => producto(id).nombre);
      const juntas = `${nombres.slice(0, -1).join(', ')} y ${nombres[nombres.length - 1]}`;
      $('dgSugerenciaTexto').textContent = `${juntas} juntas son el ${juego.nombre.replace(/ bonsáis$/, '')}: `
        + `${M.dinero(s.precio)}. Por separado, ${M.dinero(s.suelto)}.`;
    }

    const libres = tienda.productos.filter((p) => !M.cantidadDe(carrito, p.id));
    $('dgSumar').hidden = !libres.length;
    $('dgSumables').innerHTML = libres.map((p) => `<li class="dg-linea">
      ${foto(p)}
      <div><strong>${esc(p.nombre)}</strong><small>${esc(p.detalle)}</small>
        <span class="dg-precio">${M.dinero(p.precio)}</span></div>
      <button type="button" class="dg-btn dg-btn-sec" data-sumar="${esc(p.id)}" aria-label="Agregar ${esc(p.nombre)}">Agregar</button>
    </li>`).join('');
  }

  function prepararCiudades() {
    $('dgCiudad').innerHTML = '<option value="">Elige la ciudad</option>'
      + tienda.ciudades.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
  }

  function pintarEntrega() {
    const e = tienda.entrega;
    const d = datos();
    const conDomicilio = e.domicilio.includes(d.ciudad);
    const modo = M.modoEntrega(d, tienda);

    $('dgModo').hidden = !conDomicilio;
    $('dgModoCasa').textContent = `A domicilio en ${d.ciudad}`;
    $('dgModoDomicilio').textContent = `Llega ${e.plazoDomicilio} después del despacho.`;
    $('dgModoRetiro').textContent = `Retiro en la oficina de ${e.transportista}`;
    $('dgDireccionEtiqueta').textContent = `Dirección en ${d.ciudad}`;
    $('dgCampoDireccion').hidden = modo !== 'domicilio';
    $('dgCampoOficina').hidden = modo !== 'oficina';

    // Una oficina por ciudad: no se elige, se dice dónde es
    const o = modo === 'oficina' ? M.oficinaElegida(d, tienda) : null;
    $('dgOficinaUnica').hidden = !o;
    $('dgDatosOficina').hidden = !o;
    $('dgDatosOficina').innerHTML = o
      ? `<strong>${esc(o.direccion)}</strong>` + (o.horario ? `<span>${esc(o.horario)}</span>` : '')
      : '';
    $('dgSinOficina').hidden = modo !== 'oficina' || !!o;
    $('dgSinOficina').textContent = M.SIN_OFICINA;

    let nota = '';
    if (modo === 'domicilio') {
      nota = `Llega ${e.plazoDomicilio} después del despacho.`;
    } else if (d.ciudad && !conDomicilio) {
      nota = `En ${d.ciudad} se retira en la oficina de ${e.transportista}. `
        + `Tarda ${e.plazoOficina} desde el despacho.`;
    }
    $('dgNotaEntrega').textContent = nota;
    $('dgReglaDespacho').textContent = e.reglaDespacho;
    $('dgRegalo').hidden = !d.regalo;
    $('dgAyudaCiudad').hidden = !d.regalo;
    $('dgFecha').min = M.manana(hoy());
  }

  // La fecha de hoy en el teléfono, no en UTC
  function hoy() {
    const d = new Date();
    return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  }

  /* --- Errores -------------------------------------------------------------- */

  const campoDe = (nombre) => form.querySelector(
    nombre === 'carrito' ? '#dgLineas' : `[name="${nombre}"]`);

  function borrarError(nombre) {
    const p = $(`dgError-${nombre}`);
    if (p) p.hidden = true;
    form.querySelectorAll(`[name="${nombre}"]`).forEach((c) => c.removeAttribute('aria-invalid'));
  }

  function mostrarErrores(errores) {
    ['carrito', 'ciudad', 'entrega', 'direccion', 'nombre', 'dedicatoria', 'pago', 'fecha']
      .forEach(borrarError);
    errores.forEach((e) => {
      const p = $(`dgError-${e.campo}`);
      p.textContent = e.mensaje;
      p.hidden = false;
      const campo = campoDe(e.campo);
      if (campo) campo.setAttribute('aria-invalid', 'true');
    });
    const primero = errores[0] && campoDe(errores[0].campo);
    if (primero) {
      primero.focus({ preventScroll: true });
      primero.closest('[data-campo]')?.scrollIntoView({ block: 'center' });
    }
  }

  /* --- Enviar --------------------------------------------------------------- */

  // En el teléfono se navega a WhatsApp; en el computador, pestaña nueva. Sin
  // 'noopener' en window.open: con él devuelve siempre null y no habría cómo
  // saber si el navegador la bloqueó.
  function abrirWhatsApp(url) {
    if (window.matchMedia('(pointer: coarse)').matches) {
      location.href = url;
      return;
    }
    const pestana = window.open(url, '_blank');
    if (pestana) pestana.opener = null;
    else location.href = url;
  }

  // Un Lead por pedido: se recuerda la huella del mensaje, no el mensaje.
  const enviados = [];
  function primerEnvio(texto) {
    let h = 5381;
    for (let i = 0; i < texto.length; i += 1) h = ((h * 33) ^ texto.charCodeAt(i)) >>> 0;
    const huella = h.toString(36);
    let previos = enviados;
    try {
      previos = enviados.concat((sessionStorage.getItem(CLAVE_LEAD) || '').split(','));
    } catch (e) { /* sin almacenamiento: basta con la memoria */ }
    if (previos.includes(huella)) return false;
    enviados.push(huella);
    try {
      sessionStorage.setItem(CLAVE_LEAD, previos.concat(huella).filter(Boolean).join(','));
    } catch (e) { /* nada */ }
    return true;
  }

  function enviar() {
    const carrito = leer();
    const d = datos();
    const errores = M.validar(d, carrito, tienda, hoy());
    mostrarErrores(errores);
    if (errores.length) return;

    const marca = typeof window.dgOrigen === 'function' ? window.dgOrigen() : '';
    mensaje = M.armarMensaje(carrito, d, tienda, marca);
    const url = M.enlace(mensaje);
    $('dgOtraVez').href = url;
    $('dgCopia').hidden = true;
    $('dgCopiado').textContent = '';
    irA(3);
    $('dgTitulo').focus();
    if (primerEnvio(mensaje)) medir('Lead', carrito, { num_items: M.contar(carrito) });
    window.DGPedidoPantalla.abrir(url);
  }

  function copiar() {
    const caja = $('dgCopia');
    const listo = () => { $('dgCopiado').textContent = `Pedido copiado. Pégalo en el chat del ${M.TELEFONO}.`; };
    // Plan B: el texto a la vista y seleccionado
    const aMano = () => {
      caja.value = mensaje;
      caja.hidden = false;
      caja.focus();
      caja.select();
      let pudo = false;
      try { pudo = document.execCommand('copy'); } catch (e) { /* a mano */ }
      if (pudo) listo();
      else $('dgCopiado').textContent = 'No se pudo copiar. Mantén presionado el texto y cópialo tú.';
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(mensaje).then(listo, aMano);
    } else {
      aMano();
    }
  }

  function vaciar() {
    const todo = leer();
    guardar([]);
    form.reset();
    mensaje = '';
    quitado = todo.length ? { todo } : null;
    estado = '';
    irA(1);
    panel.focus();
  }

  /* --- Toques --------------------------------------------------------------- */

  document.addEventListener('click', (e) => {
    const boton = e.target.closest('[data-agregar], [data-pedir], [data-abrir-pedido]');
    if (!boton) return;
    e.preventDefault();
    // El detalle del test es un <dialog> modal: taparía el aviso y el pedido
    const dialogo = boton.closest('dialog');
    if (dialogo && dialogo.open) dialogo.close();
    if (boton.hasAttribute('data-agregar')) agregarDesdePagina(boton.dataset.agregar, boton);
    else abrir(boton, boton.dataset.pedir);
  });

  ventana.addEventListener('click', (e) => {
    const b = e.target.closest('button, a, .dg-fondo');
    if (!b) return;
    if (b.hasAttribute('data-cerrar-pedido')) { cerrar(); return; }
    if (b.hasAttribute('data-ir')) {
      e.preventDefault();
      cerrar(() => { location.href = b.getAttribute('href'); });
      return;
    }
    const carrito = leer();
    let agregado = null;
    if (b.id === 'dgReintentar') {
      abrir(quienAbrio);
      return;
    }
    if (b.hasAttribute('data-vaciar')) {
      vaciar();
      return;
    }
    if (b.dataset.quitar) {
      const id = b.dataset.quitar;
      // "Deshacer" devuelve una unidad: solo se ofrece si era una
      quitado = M.cantidadDe(carrito, id) === 1
        ? { id, indice: carrito.findIndex((l) => l.id === id) } : null;
      estado = '';
      guardar(M.quitar(carrito, id));
    } else if (b.dataset.mas) {
      quitado = null;
      sumar(b.dataset.mas);
    } else if (b.dataset.menos) {
      const id = b.dataset.menos;
      const n = M.cantidadDe(carrito, id) - 1;
      quitado = n ? null : { id, indice: carrito.findIndex((l) => l.id === id) };
      guardar(M.cambiar(carrito, id, n));
    } else if (b.dataset.sumar) {
      quitado = null;
      agregado = b.dataset.sumar;
      sumar(agregado);
    } else if (b.id === 'dgDeshacerBoton' && quitado && quitado.todo) {
      guardar(quitado.todo);
      quitado = null;
    } else if (b.id === 'dgDeshacerBoton' && quitado) {
      const nuevo = M.quitar(carrito, quitado.id);
      nuevo.splice(quitado.indice, 0, { id: quitado.id, cantidad: 1 });
      guardar(nuevo);
      quitado = null;
    } else if (b.id === 'dgSugerenciaBoton') {
      const s = M.sugerirSet(carrito, tienda);
      if (!s) return;
      quitado = null;
      estado = `Listo. Tu Set de 3 cuesta ${M.dinero(s.precio)}.`;
      guardar(s.carrito);
      medir('AddToCart', [{ id: s.id, cantidad: 1 }]);
    } else {
      return;
    }
    const [atributo, valor] = ['data-mas', 'data-menos']
      .map((a) => [a, b.getAttribute(a)]).find(([, v]) => v) || [];
    pintar();
    if (agregado) {
      const linea = $('dgLineas').querySelector(`[data-linea="${agregado}"]`);
      if (linea) {
        linea.focus({ preventScroll: true });
        linea.scrollIntoView({ block: 'nearest' });
        return;
      }
    }
    // El repintado se lleva el botón tocado: el foco no puede perderse
    const sustituto = atributo && $('dgLineas').querySelector(`[${atributo}="${valor}"]:not(:disabled)`);
    if (sustituto) sustituto.focus({ preventScroll: true });
    else panel.focus();
  });

  $('dgVolver').addEventListener('click', () => irA(1));
  $('dgCopiar').addEventListener('click', copiar);
  $('dgSeguirViendo').addEventListener('click', cerrarAviso);

  /* Intro en un campo no envía el pedido: pasa al siguiente campo de texto o
     cierra el teclado. Solo envía el botón. */
  form.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.target.tagName !== 'INPUT') return;
    e.preventDefault();
    const campos = [...form.querySelectorAll('input, select, textarea')]
      .filter((c) => c.getClientRects().length && !c.disabled);
    const siguiente = campos[campos.indexOf(e.target) + 1];
    if (siguiente && siguiente.matches('input[type="text"], input[type="date"], textarea')) {
      siguiente.focus();
    } else {
      e.target.blur();
    }
  });

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!tienda || paso === 3) return;
    if (paso === 1) {
      if (leer().length) { irA(2); $('dgTitulo').focus(); }
      return;
    }
    enviar();
  });

  form.addEventListener('change', (e) => {
    borrarError(e.target.name);
    if (e.target.name === 'ciudad') {
      ['entrega', 'direccion'].forEach(borrarError);
    }
    if (tienda && paso === 2) pintarEntrega();
  });
  form.addEventListener('input', (e) => borrarError(e.target.name));

  document.addEventListener('keydown', (e) => {
    if (ventana.hidden) {
      if (e.key === 'Escape' && !aviso.hidden) cerrarAviso();
      return;
    }
    if (e.key === 'Escape') { e.preventDefault(); cerrar(); return; }
    if (e.key !== 'Tab') return;
    // El foco no sale de la ventana
    const enfocables = [...panel.querySelectorAll('a[href], button, input, select, textarea, summary')]
      .filter((el) => !el.disabled && el.getClientRects().length);
    const primero = enfocables[0];
    const ultimo = enfocables[enfocables.length - 1];
    const fuera = !panel.contains(document.activeElement) || document.activeElement === panel;
    if (e.shiftKey && (fuera || document.activeElement === primero)) {
      e.preventDefault();
      ultimo.focus();
    } else if (!e.shiftKey && document.activeElement === ultimo) {
      e.preventDefault();
      primero.focus();
    }
  });

  /* Otra pestaña, o volver con "atrás" desde WhatsApp (bfcache). */
  function sincronizar() {
    pintarContador();
    if (!ventana.hidden && paso !== 3) pintar();
  }
  window.addEventListener('storage', (e) => {
    if (e.key === CLAVE || e.key === null) sincronizar();
  });
  window.addEventListener('pageshow', sincronizar);

  /* --- La barra fija de la ficha --------------------------------------------
     Aparece cuando el botón principal ya quedó arriba, fuera de la pantalla.
     En la ficha en el móvil aparece siempre que el botón no se vea entero,
     también al abrir la página. */
  $('dgTelefono').textContent = M.TELEFONO;

  const barra = document.querySelector('.dg-barra');
  const principal = barra && document.querySelector('[data-principal]');
  // Las páginas de los anuncios llevan body.an; las demás con barra son fichas
  const esFicha = !document.body.classList.contains('an');
  const escritorio = window.matchMedia('(min-width: 901px)');
  let falta = false;       // el botón principal no se ve
  let enElPie = false;
  const pintarBarra = () => {
    const si = falta && !enElPie && !(esFicha && escritorio.matches);
    barra.classList.toggle('fuera', !si);
    barra.setAttribute('aria-hidden', String(!si));
    // En los hijos: apagarFondo() ya usa el inert de la barra
    [...barra.children].forEach((hijo) => { hijo.inert = !si; });
    if (si) document.documentElement.style.setProperty('--alto-barra', barra.offsetHeight + 'px');
    else document.documentElement.style.removeProperty('--alto-barra');
  };
  const mostrar = (si) => {
    falta = si;
    pintarBarra();
  };
  if (principal) {
    pintarBarra();
    barra.hidden = false;
    const pie = document.querySelector('.pie');
    if (pie && 'IntersectionObserver' in window) {
      new IntersectionObserver(([entrada]) => {
        enElPie = entrada.isIntersecting;
        pintarBarra();
      }).observe(pie);
    }
  }
  if (principal && esFicha && !escritorio.matches) {
    // El aviso de cookies tapa la parte de abajo: lo que queda detrás no se ve.
    const revisar = () => {
      const caja = principal.getBoundingClientRect();
      const tapado = parseFloat(document.documentElement.style.getPropertyValue('--alto-cookies')) || 0;
      mostrar(caja.top < 0 || caja.bottom > window.innerHeight - tapado);
    };
    window.addEventListener('scroll', revisar, { passive: true });
    window.addEventListener('resize', revisar);
    window.addEventListener('load', revisar);
    // Al cerrar el aviso de cookies queda más pantalla a la vista
    document.addEventListener('click', () => setTimeout(revisar, 0));
    revisar();
  } else if (principal && 'IntersectionObserver' in window) {
    // Con el margen de abajo enorme, "no se cruza" significa solo "quedó arriba".
    // Sin él, saltar de golpe desde abajo hasta arriba del botón no avisaría.
    new IntersectionObserver(([entrada]) => mostrar(!entrada.isIntersecting),
      { rootMargin: '0px 0px 100000px 0px' }).observe(principal);
  }

  // Safari del teléfono solo pinta :active (la respuesta al tocar) si hay quien escuche
  document.addEventListener('touchstart', () => {}, { passive: true });

  window.DGPedidoPantalla = { abrir: abrirWhatsApp };

  pintarContador();
  cargar().catch(() => { /* se avisa al abrir el pedido */ });
})();
