/* ==========================================================================
   La ficha de un bonsái (/bonsais/<slug>): la galería y la pasarela del pedido.

   Antes iba escrito dentro de cada ficha; aquí el navegador lo guarda una vez
   para todas. Lo propio de cada ficha (la pieza, los plazos, las oficinas) va
   en la página, en <script type="application/json" id="ficha-datos">, que
   escribe generar_productos.py.
   ========================================================================== */
(function () {
  // Los datos de esta ficha los escribe generar_productos.py en la página,
  // en <script type="application/json" id="ficha-datos">.
  const DATOS = JSON.parse(document.getElementById('ficha-datos').textContent);
  const PRODUCTO = DATOS.producto;
  const PIEZA = DATOS.pieza;              // el bonsái de esta página
  const SUMABLES = DATOS.sumables;        // el resto del catálogo disponible
  const OFICINAS = DATOS.oficinas;        // ciudad -> puntos de retiro del transportista
  const CON_DOMICILIO = DATOS.domicilio;  // ciudades donde entregamos en la puerta
  const {
    transportista: TRANSPORTISTA, plazoDomicilio: PLAZO_DOMICILIO, plazoOficina: PLAZO_OFICINA,
    diasDespacho: DIAS_DESPACHO, horaCorte: HORA_CORTE,
  } = DATOS.entrega;

  // Todo lo que se pinta con innerHTML pasa por aquí. Las oficinas, sobre
  // todo, no las escribimos nosotros: salen de la web de Urbano
  // (scripts/actualizar_oficinas.py), y un < en su texto no puede acabar
  // siendo HTML en esta página.
  function esc(texto) {
    return String(texto == null ? '' : texto)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  // --- Galería: cambiar entre fotos y videos ---
  const galeria = document.getElementById('galeria');
  if (galeria) {
    const medios = [...galeria.querySelectorAll('.gallery-media')];
    const miniaturas = [...galeria.querySelectorAll('.gallery-thumb')];
    const contador = galeria.querySelector('.counter-actual');
    const zoom = galeria.querySelector('.gallery-zoom');

    const visor = galeria.querySelector('.main-shot');
    let actual = 0;

    const mostrar = (i) => {
      // Da la vuelta en los extremos: así ninguna flecha queda muerta
      actual = (i + medios.length) % medios.length;
      medios.forEach((medio, idx) => {
        const activo = idx === actual;
        medio.hidden = !activo;
        medio.classList.toggle('is-active', activo);
        // Pausar cualquier video que se deje de ver
        if (!activo && medio.tagName === 'VIDEO') medio.pause();
      });
      miniaturas.forEach((mini, idx) => mini.classList.toggle('active', idx === actual));
      if (contador) contador.textContent = actual + 1;
      // El zoom solo aplica a fotos, no a videos
      if (zoom) zoom.hidden = medios[actual].tagName === 'VIDEO';
    };

    miniaturas.forEach((mini, i) => mini.addEventListener('click', () => mostrar(i)));

    const anterior = galeria.querySelector('.gallery-nav.prev');
    const siguiente = galeria.querySelector('.gallery-nav.next');
    if (anterior) anterior.addEventListener('click', () => mostrar(actual - 1));
    if (siguiente) siguiente.addEventListener('click', () => mostrar(actual + 1));

    if (medios.length > 1) {
      // Deslizar con el dedo. Los listeners son pasivos y no llamamos a
      // preventDefault: el scroll vertical de la página tiene que seguir intacto.
      let x0 = null, y0 = null;
      visor.addEventListener('touchstart', (e) => {
        if (e.touches.length !== 1) return;
        x0 = e.touches[0].clientX;
        y0 = e.touches[0].clientY;
      }, { passive: true });

      visor.addEventListener('touchend', (e) => {
        if (x0 === null) return;
        const dx = e.changedTouches[0].clientX - x0;
        const dy = e.changedTouches[0].clientY - y0;
        x0 = null;
        // Solo cuenta si el gesto es claramente horizontal, para no confundir
        // un scroll en diagonal con un cambio de foto
        if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.5) {
          mostrar(actual + (dx < 0 ? 1 : -1));
        }
      }, { passive: true });

      // Flechas del teclado cuando el foco está dentro de la galería. Si el foco
      // está en el video, las dejamos pasar: ahí sirven para adelantar el video.
      galeria.addEventListener('keydown', (e) => {
        if (e.target.tagName === 'VIDEO') return;
        if (e.key === 'ArrowLeft') { e.preventDefault(); mostrar(actual - 1); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); mostrar(actual + 1); }
      });
    }
  }

  // --- Pasarela de pedido -------------------------------------------
  // El pedido vive aquí, en memoria de la página. La pieza de esta página
  // siempre va primero y no se puede quitar; lo demás se suma o se saca.
  const WHATSAPP = 'https://wa.me/593963136655';
  const VISIBLES = 3; // sumables a la vista antes de desplegar el resto

  const overlay = document.getElementById('checkoutOverlay');
  const panel = overlay.querySelector('.checkout-panel');
  const form = document.getElementById('checkoutForm');
  const cuerpo = document.getElementById('checkoutBody');
  const secciones = [...form.querySelectorAll('.checkout-step')];
  const marcas = [...document.querySelectorAll('#checkoutStepper li')];
  const listaPedido = document.getElementById('orderList');
  const listaSumables = document.getElementById('addonList');
  const sumablesSub = document.getElementById('addonsSub');
  const sumablesVacio = document.getElementById('addonsEmpty');
  const sumablesMas = document.getElementById('addonsMore');
  const recap = document.getElementById('checkoutRecap');
  const campoDireccion = document.getElementById('campoDireccion');
  const campoOficina = document.getElementById('campoOficina');
  const bloqueModo = document.getElementById('bloqueModo');
  const selCiudad = document.getElementById('selCiudad');
  const selOficina = document.getElementById('selOficina');
  const datosOficina = document.getElementById('datosOficina');
  const notaEntrega = document.getElementById('notaEntrega');
  const bankField = document.getElementById('checkoutBankField');
  const bankSelect = bankField.querySelector('select');
  const btnPrincipal = document.getElementById('checkoutPrimary');
  const btnVolver = document.getElementById('checkoutBack');
  const fallback = document.getElementById('checkoutFallback');

  const ICONO_MAS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke-linecap="round"/></svg>';
  const ICONO_QUITAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  let paso = 1;
  let verTodos = false;
  let recienSumado = null;    // id de la pieza que acaba de entrar al pedido
  const pedido = [PIEZA];

  // Como se escriben los precios en el catálogo: "$30,99", y "$70" si es
  // redondo. El envío ya va dentro de cada precio, así que el total es la
  // suma de los árboles y no hay más cuentas que hacer.
  const dinero = (n) => {
    const r = Math.round(n * 100) / 100;
    return '$' + (Number.isInteger(r) ? String(r) : r.toFixed(2).replace('.', ','));
  };
  const subtotal = () => pedido.reduce((t, p) => t + p.precio, 0);
  const total = subtotal;
  const enPedido = (id) => pedido.some(p => p.id === id);

  // Lo que todavía se puede sumar, de menor a mayor precio.
  function sumablesOrdenados() {
    return SUMABLES
      .filter(p => !enPedido(p.id))
      .slice()
      .sort((a, b) => a.precio - b.precio);
  }

  function pintarPedido() {
    listaPedido.innerHTML = pedido.map((p, i) => `
      <li class="order-line${p.id === recienSumado ? ' es-nueva' : ''}">
        <img src="${esc(p.imagen)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">
        <div class="order-line-text">
          <strong>${esc(p.nombre)}</strong>
          <span>${esc(p.nota)}</span>
        </div>
        <span class="order-line-price">${dinero(p.precio)}</span>
        ${i === 0 ? '' : `<button type="button" class="order-line-drop" data-quitar="${esc(p.id)}" aria-label="Quitar ${esc(p.nombre)} del pedido">${ICONO_QUITAR}</button>`}
      </li>`).join('');
  }

  function pintarSumables() {
    const lista = sumablesOrdenados();

    sumablesVacio.hidden = lista.length > 0;
    sumablesSub.textContent =
      'Viajan juntos, en la misma caja. Cada precio ya incluye el envío: lo que ves es lo que pagas.';

    const visibles = verTodos ? lista : lista.slice(0, VISIBLES);
    listaSumables.innerHTML = visibles.map(p => {
      return `
      <li class="addon-row">
        <img src="${esc(p.imagen)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">
        <div class="addon-text">
          <strong>${esc(p.nombre)}</strong>
          <span>${esc(p.nota)}</span>
        </div>
        <button type="button" class="addon-add" data-sumar="${esc(p.id)}" aria-label="Añadir ${esc(p.nombre)} por ${dinero(p.precio)}">
          ${ICONO_MAS}${dinero(p.precio)}
        </button>
      </li>`;
    }).join('');

    const restantes = lista.length - VISIBLES;
    sumablesMas.hidden = restantes <= 0;
    if (!sumablesMas.hidden) {
      sumablesMas.textContent = verTodos
        ? 'Ver menos'
        : `Ver los ${restantes} bonsáis restantes`;
    }
  }

  // Qué modalidad de entrega está elegida, o null si todavía ninguna.
  function modoEntrega() {
    const elegido = form.querySelector('input[name="entrega"]:checked');
    return elegido ? elegido.value : null;
  }

  // Qué se puede hacer en la ciudad elegida. Donde hay domicilio caben las
  // dos formas y hay que preguntar; donde no, el retiro es la única y no
  // tiene sentido presentarlo como una elección.
  function hayDomicilio() {
    return CON_DOMICILIO.includes(selCiudad.value);
  }

  // El modo efectivo: lo que eligió, o el único que existe en su ciudad.
  function modoEfectivo() {
    if (!selCiudad.value) return null;
    return hayDomicilio() ? modoEntrega() : 'oficina';
  }

  function aplicarEntrega() {
    const ciudad = selCiudad.value;
    const conDomicilio = hayDomicilio();
    const modo = modoEfectivo();

    bloqueModo.hidden = !ciudad || !conDomicilio;
    // Los radios solo son obligatorios cuando de verdad se muestran: si no,
    // el formulario se negaría a avanzar por un campo que nadie ve.
    form.querySelectorAll('input[name="entrega"]').forEach(r => {
      r.required = !!ciudad && conDomicilio;
      if (!conDomicilio) r.checked = false;
    });

    campoDireccion.hidden = modo !== 'domicilio';
    campoDireccion.querySelector('input').required = modo === 'domicilio';

    const enOficina = modo === 'oficina';
    campoOficina.hidden = !enOficina;
    selOficina.required = enOficina;
    if (enOficina) pintarOficinas(); else pintarDatosOficina();

    if (!ciudad) {
      notaEntrega.textContent = 'Elige tu ciudad y te digo cómo llega.';
    } else if (modo === 'domicilio') {
      notaEntrega.textContent = `Te lo llevamos hasta la puerta en ${ciudad}: llega ${PLAZO_DOMICILIO} después `
        + `del despacho. Despachamos ${DIAS_DESPACHO} desde San Antonio de Ibarra; si confirmas antes de las `
        + `${HORA_CORTE}, sale ese mismo día. Te avisamos por WhatsApp.`;
    } else if (enOficina) {
      // Donde también hay domicilio el paquete llega igual de rápido a la oficina
      const plazo = conDomicilio ? PLAZO_DOMICILIO : PLAZO_OFICINA;
      notaEntrega.textContent = `Lo despachamos con ${TRANSPORTISTA} a ${ciudad}: tarda ${plazo} desde el `
        + `despacho y te pasamos la guía por WhatsApp para que lo retires. Despachamos ${DIAS_DESPACHO}; si `
        + `confirmas antes de las ${HORA_CORTE}, sale ese mismo día.`;
    } else {
      notaEntrega.textContent = `En ${ciudad} puedes recibirlo en tu casa o pasar a retirarlo. Elige arriba.`;
    }
    pintarTotales();
  }

  // Al elegir ciudad se cargan sus puntos de retiro. Si solo hay uno, queda
  // elegido: no tiene sentido obligar a abrir un desplegable de una opción.
  function pintarOficinas() {
    const lista = OFICINAS[selCiudad.value] || [];
    selOficina.innerHTML = lista.length > 1
      ? '<option value="">Elige dónde…</option>' + lista.map((o, i) =>
          `<option value="${i}">${esc(o.nombre)}</option>`).join('')
      : lista.map((o, i) => `<option value="${i}">${esc(o.nombre)}</option>`).join('');
    pintarDatosOficina();
  }

  function oficinaElegida() {
    const lista = OFICINAS[selCiudad.value] || [];
    return selOficina.value === '' ? null : lista[Number(selOficina.value)] || null;
  }

  function pintarDatosOficina() {
    const o = modoEfectivo() === 'oficina' ? oficinaElegida() : null;
    datosOficina.hidden = !o;
    // Vaciarlo, y no solo esconderlo: si no, al cambiar de ciudad queda
    // dentro la dirección de la anterior esperando a volver a asomar.
    datosOficina.innerHTML = o
      ? `<strong>${esc(o.direccion)}</strong>` + (o.horario ? `<span>${esc(o.horario)}</span>` : '')
      : '';
  }

  function pintarTotales() {
    document.getElementById('dgSubtotalLabel').textContent =
      pedido.length === 1 ? 'Subtotal (1 bonsái)' : `Subtotal (${pedido.length} bonsáis)`;
    document.getElementById('dgSubtotal').textContent = dinero(subtotal());
    const modo = modoEfectivo();
    const ciudad = selCiudad.value;
    document.getElementById('dgEnvioLabel').textContent =
      modo === 'domicilio' ? `Envío a domicilio en ${ciudad}`
        : modo === 'oficina' ? `Envío a ${TRANSPORTISTA} de ${ciudad}`
          : 'Envío a todo el Ecuador';
    document.getElementById('dgTotal').textContent = dinero(total());
  }

  function pintarRecap() {
    recap.innerHTML = pedido
      .map(p => `<li><span>${esc(p.nombre)}</span><b>${dinero(p.precio)}</b></li>`)
      .join('') +
      '<li><span>Envío</span><b>Incluido</b></li>';
  }

  function refrescar() {
    pintarPedido();
    pintarSumables();
    pintarTotales();
    if (paso === 3) pintarRecap();
    recienSumado = null; // la fila ya se pintó: el próximo repintado no la resalta
  }

  function irA(n) {
    paso = n;
    secciones.forEach(s => { s.hidden = Number(s.dataset.step) !== paso; });
    marcas.forEach((li, i) => {
      li.classList.toggle('is-active', i + 1 === paso);
      li.classList.toggle('is-done', i + 1 < paso);
    });
    btnVolver.hidden = paso === 1;
    btnPrincipal.textContent = paso === 3 ? 'Confirmar por WhatsApp' : 'Continuar';
    if (paso === 3) pintarRecap();
    cuerpo.scrollTop = 0;
  }

  let finCierre;

  function abrirCheckout() {
    clearTimeout(finCierre);
    overlay.classList.remove('closing');
    dgTrack('InitiateCheckout', {
      content_ids: pedido.map(p => p.id),
      content_name: PRODUCTO,
      content_type: 'product',
      num_items: pedido.length,
      value: total(),
      currency: 'USD'
    });
    overlay.hidden = false;
    document.body.style.overflow = 'hidden';
    form.hidden = false;
    fallback.hidden = true;
    irA(1);
    aplicarEntrega();
    refrescar();
    panel.focus();
  }

  // Cierra en dos tiempos: primero la animación de salida y, cuando
  // termina, se oculta de verdad y se deja el modal listo para la próxima.
  function cerrarCheckout() {
    if (overlay.hidden || overlay.classList.contains('closing')) return;
    overlay.classList.add('closing');
    document.body.style.overflow = '';

    const terminar = () => {
      clearTimeout(finCierre);
      overlay.removeEventListener('animationend', alTerminarAnimacion);
      overlay.classList.remove('closing');
      overlay.hidden = true;
      // Si quedó mostrando el plan B, volvemos al formulario
      form.hidden = false;
      fallback.hidden = true;
    };
    // Solo la salida del propio modal cuenta. Las animaciones de los pasos
    // también burbujean hasta aquí, y una que terminara a destiempo
    // recortaría el cierre a la mitad.
    const alTerminarAnimacion = (e) => {
      if (e.target === overlay || e.target === panel) terminar();
    };
    // Respaldo por si la animación no llega a correr: el modal no se queda
    // atascado en pantalla.
    finCierre = setTimeout(terminar, 260);
    overlay.addEventListener('animationend', alTerminarAnimacion);
  }

  // Cambiar de ciudad rehace el paso entero: puede aparecer o desaparecer
  // la pregunta del domicilio y cambia por completo la lista de retiro.
  selCiudad.addEventListener('change', aplicarEntrega);
  selOficina.addEventListener('change', () => { pintarDatosOficina(); pintarTotales(); });

  document.querySelectorAll('[data-open-checkout]').forEach(btn => {
    btn.addEventListener('click', abrirCheckout);
  });

  document.getElementById('checkoutClose').addEventListener('click', cerrarCheckout);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !overlay.hidden) cerrarCheckout();
  });

  listaSumables.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-sumar]');
    if (!btn) return;
    const pieza = SUMABLES.find(p => p.id === btn.dataset.sumar);
    if (!pieza || enPedido(pieza.id)) return;
    pedido.push(pieza);
    recienSumado = pieza.id;
    dgTrack('AddToCart', {
      content_ids: [pieza.id],
      content_name: pieza.nombre,
      content_type: 'product',
      value: pieza.precio,
      currency: 'USD'
    });
    refrescar();
  });

  listaPedido.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-quitar]');
    if (!btn) return;
    const i = pedido.findIndex(p => p.id === btn.dataset.quitar);
    if (i > 0) pedido.splice(i, 1); // el 0 es la pieza de esta página
    refrescar();
  });

  sumablesMas.addEventListener('click', () => {
    verTodos = !verTodos;
    pintarSumables();
  });

  btnVolver.addEventListener('click', () => irA(paso - 1));

  form.querySelectorAll('input[name="entrega"]').forEach(radio => {
    radio.addEventListener('change', aplicarEntrega);
  });

  form.querySelectorAll('input[name="pago"]').forEach(radio => {
    radio.addEventListener('change', () => {
      dgTrack('AddPaymentInfo', {
        content_ids: pedido.map(p => p.id),
        value: total(),
        currency: 'USD'
      });
      bankField.hidden = radio.value !== 'Transferencia bancaria';
    });
  });

  function validarDatos() {
    if (!selCiudad.value) return selCiudad.reportValidity();
    if (!modoEfectivo()) {
      return form.querySelector('input[name="entrega"]').reportValidity();
    }
    if (modoEfectivo() === 'oficina' && !oficinaElegida()) {
      return selOficina.reportValidity();
    }
    // Los campos del modo que no se eligió están ocultos: pedirlos sería
    // exigir un dato que ni siquiera se ve en pantalla.
    const campos = [...secciones[1].querySelectorAll('input:not([type="radio"])')]
      .filter(campo => !campo.closest('label').hidden);
    return campos.every(campo => campo.reportValidity());
  }

  function enviarPedido() {
    const datos = new FormData(form);
    const pago = datos.get('pago');
    const banco = datos.get('banco');

    let msg = 'Hola DecoGarden, quiero hacer este pedido:\n';
    msg += pedido.map(p => `• ${p.nombre} — ${dinero(p.precio)}`).join('\n') + '\n';
    msg += `Subtotal: ${dinero(subtotal())}\n`;
    msg += 'Envío: incluido en el precio\n';
    msg += `Total: ${dinero(total())}\n`;
    msg += `Nombre: ${datos.get('nombre')}\n`;
    msg += `WhatsApp: ${datos.get('telefono')}\n`;
    if (modoEfectivo() === 'domicilio') {
      msg += `Entrega: a domicilio en ${selCiudad.value}\nDirección: ${datos.get('direccion')}\n`;
    } else {
      const o = oficinaElegida();
      msg += `Entrega: retiro en ${TRANSPORTISTA}, ${selCiudad.value}\n`;
      if (o) msg += `Punto: ${o.nombre} — ${o.direccion}\n`;
    }
    msg += `Método de pago: ${pago}`;
    if (pago === 'Transferencia bancaria' && banco) msg += ` (${banco})`;
    msg += dgOrigen();

    // La venta se cierra en WhatsApp: aquí termina lo que el píxel puede ver
    dgTrack('Lead', {
      content_ids: pedido.map(p => p.id),
      content_name: PRODUCTO,
      content_type: 'product',
      num_items: pedido.length,
      value: total(),
      currency: 'USD'
    });

    const url = `${WHATSAPP}?text=${encodeURIComponent(msg)}`;
    const ventana = window.open(url, '_blank', 'noopener');

    if (!ventana) {
      // Bloqueada por el navegador: en vez de no hacer nada visible,
      // dejamos el enlace a un toque de distancia.
      document.getElementById('checkoutFallbackLink').href = url;
      form.hidden = true;
      fallback.hidden = false;
      return;
    }

    cerrarCheckout();
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    if (paso === 1) { irA(2); return; }
    if (paso === 2) {
      if (validarDatos()) irA(3);
      return;
    }
    const elegido = form.querySelector('input[name="pago"]:checked');
    if (!elegido) {
      form.querySelector('input[name="pago"]').reportValidity();
      return;
    }
    if (!bankField.hidden && !bankSelect.value) {
      bankSelect.setCustomValidity('Elige tu banco para pasarte los datos correctos.');
      bankSelect.reportValidity();
      bankSelect.addEventListener('change', () => bankSelect.setCustomValidity(''), { once: true });
      return;
    }
    enviarPedido();
  });

  // Primer pintado: los totales del pie ya vienen del servidor, pero el
  // pedido y las listas necesitan existir antes de que alguien abra el modal.
  refrescar();
})();
