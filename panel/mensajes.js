/* ==========================================================================
   mensajes.js — la pestaña «Mensajes de voz» del panel.

   Va aparte de panel.js porque no comparte nada con el catálogo: no espera
   a «Guardar cambios» ni a «Publicar al sitio». Subir un audio lo transcribe,
   lo cifra y le hace su QR de una vez, y cada corrección se guarda al pulsar
   su botón. Todo vive en privado/mensajes/, fuera de git.

   Habla con /api/mensajes de servidor.py (ver _api_mensajes allí).
   ========================================================================== */

(() => {
  const q = (sel, raiz = document) => raiz.querySelector(sel);

  const escapar = (texto) => String(texto ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const reloj = (s) => {
    const t = Math.round(s || 0);
    return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
  };

  const fecha = (iso) => {
    if (!iso) return '';
    const d = new Date(iso);
    return d.toLocaleDateString('es-EC', { day: 'numeric', month: 'short' })
      + ' · ' + d.toLocaleTimeString('es-EC', { hour: '2-digit', minute: '2-digit' });
  };

  // Lo mismo que DUDA en scripts/mensajes.py.
  const DUDA = 0.55;

  let mensajes = [];
  const abiertos = new Set();
  let archivo = null;
  // https://192.168.x.x:8443 si el servidor se arrancó con --movil.
  let movil = null;
  // La conexión con la web (Cloudflare KV): { conectado, usado, limite, tope } en bytes.
  let web = { conectado: false, usado: 0, limite: 1e9, tope: 9e8 };

  /* --- La conexión con la web (KV) ----------------------------------------- */

  const megas = (bytes) => (bytes / 1e6).toLocaleString('es-EC', {
    maximumFractionDigits: bytes < 1e7 ? 1 : 0,
  }) + ' MB';

  function pintarWeb() {
    const resumen = q('#mvWebEstado');
    const cerca = web.usado > web.tope * 0.8;
    resumen.className = web.conectado && !cerca ? 'ok' : 'alerta';
    if (!web.conectado) {
      resumen.textContent = '! Sin conectar a la web: los QR de las tarjetas no abrirán hasta que subas sus mensajes. '
        + 'Ábrelo para conectar.';
      return;
    }
    // Lo gratis es 1 GB; el panel no deja pasar de 900 MB, para no rozarlo.
    resumen.textContent = `${cerca ? '!' : '✓'} Conectado a la web · ${megas(web.usado)} de ${megas(web.tope)} usados `
      + `(Cloudflare da 1 GB gratis y el panel se frena antes)${cerca ? '. Queda poco: borra mensajes viejos.' : ''}`;
  }

  q('#mvWebForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const formulario = e.currentTarget;
    const boton = q('#mvWebConectar');
    const progreso = q('#mvWebProgreso');
    const datos = Object.fromEntries(new FormData(formulario));
    boton.disabled = true;
    progreso.classList.remove('error');
    progreso.textContent = 'Probando: escribo y borro una entrada de prueba…';
    try {
      web = await api('/api/mensajes/conexion', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(datos),
      });
      q('#mvWebToken').value = '';
      progreso.textContent = 'Conectado. Ya puedes subir los mensajes a la web.';
      pintarWeb();
      pintar();
    } catch (error) {
      progreso.textContent = error.message;
      progreso.classList.add('error');
    } finally {
      boton.disabled = false;
    }
  });

  async function api(ruta, opciones = {}) {
    const respuesta = await fetch(ruta, opciones);
    const datos = await respuesta.json().catch(() => ({}));
    if (!respuesta.ok) throw new Error(datos.error || `Error ${respuesta.status}`);
    return datos;
  }

  /* --- El estado de Whisper ------------------------------------------------ */

  function pintarMotor(motor) {
    const caja = q('#mvMotor');
    const listo = Boolean(motor?.listo);
    caja.className = 'mv-motor ' + (listo ? 'ok' : 'alerta');
    caja.textContent = (listo ? '✓ ' : '! ') + (motor?.detalle || 'No se pudo saber si Whisper está instalado');
  }

  /* --- La subida ----------------------------------------------------------- */

  function elegir(f) {
    archivo = f || null;
    q('#mvZona').classList.toggle('con-archivo', Boolean(archivo));
    q('#mvZonaTitulo').textContent = archivo ? archivo.name : 'Suelta aquí la nota de voz';
    q('#mvZonaDetalle').textContent = archivo
      ? `${(archivo.size / 1024).toFixed(0)} KB · haz clic para cambiarla`
      : 'o haz clic para elegirla. WhatsApp la guarda como .opus u .ogg';
    actualizarEnviar();
  }

  function actualizarEnviar() {
    q('#mvEnviar').disabled = !archivo;
  }

  q('#mvArchivo').addEventListener('change', (e) => elegir(e.target.files[0]));

  const zona = q('#mvZona');
  ['dragenter', 'dragover'].forEach((tipo) => zona.addEventListener(tipo, (e) => {
    e.preventDefault();
    zona.classList.add('encima');
  }));
  ['dragleave', 'drop'].forEach((tipo) => zona.addEventListener(tipo, () => zona.classList.remove('encima')));
  zona.addEventListener('drop', (e) => {
    e.preventDefault();
    if (e.dataTransfer.files[0]) elegir(e.dataTransfer.files[0]);
  });

  q('#mvSubida').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!archivo) return;
    const boton = q('#mvEnviar');
    const progreso = q('#mvProgreso');
    boton.disabled = true;
    progreso.classList.remove('error');

    // Transcribir tarda más o menos lo que dura el audio. Un reloj que corre
    // dice que el panel sigue trabajando y no se colgó.
    const inicio = Date.now();
    const pintarEspera = () => {
      const s = Math.round((Date.now() - inicio) / 1000);
      progreso.textContent = `Transcribiendo… ${s} s. Tarda más o menos lo que dura el audio.`;
    };
    pintarEspera();
    const temporizador = setInterval(pintarEspera, 1000);

    try {
      const consulta = new URLSearchParams({
        nombre: archivo.name, de: q('#mvDe').value, para: q('#mvPara').value, whatsapp: q('#mvWhatsapp').value,
      });
      const nuevo = await api(`/api/mensajes?${consulta}`, {
        method: 'POST',
        headers: { 'Content-Type': archivo.type || 'application/octet-stream' },
        body: archivo,
      });
      progreso.textContent = `Listo en ${Math.round((Date.now() - inicio) / 1000)} s. Revisa el texto antes de imprimir el QR.`;
      q('#mvSubida').reset();
      elegir(null);
      abiertos.add(nuevo.id);
      await cargar();
      q(`[data-id="${nuevo.id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (error) {
      progreso.textContent = error.message;
      progreso.classList.add('error');
    } finally {
      clearInterval(temporizador);
      actualizarEnviar();
    }
  });

  /* --- La lista ------------------------------------------------------------ */

  function nombre(m) {
    if (m.de && m.para) return `De ${m.de} para ${m.para}`;
    if (m.de) return `De ${m.de}`;
    if (m.para) return `Para ${m.para}`;
    return 'Mensaje sin nombre';
  }

  /* Lo que entendió Whisper, con las palabras dudosas marcadas: es por donde
     empezar a revisar. */
  function whisperResaltado(m) {
    return m.whisper.map((p) => (p[3] < DUDA
      ? `<mark title="Whisper no está seguro de esta palabra (${Math.round(p[3] * 100)}%)">${escapar(p[0])}</mark>`
      : escapar(p[0]))).join(' ');
  }

  /* Subir a la web: lo que hace que el QR impreso abra. Va arriba de la
     tarjeta porque es el paso entre revisar el texto e imprimir. */
  /* El texto para quien regaló, cuando quien lo recibió ya lo escuchó. */
  function textoAviso(m) {
    const saludo = m.de ? `¡Hola, ${m.de}!` : '¡Hola!';
    const quien = m.para || 'Quien recibió tu bonsái';
    return `${saludo} ${quien} ya escuchó tu mensaje de voz 💚 Gracias por regalar con DecoGarden.`;
  }

  function avisoEscuchado(m) {
    if (!m.escuchado) return '';
    const texto = textoAviso(m);
    const accion = m.whatsapp
      ? `<a class="ad-btn ad-btn-solido" href="https://wa.me/${escapar(m.whatsapp)}?text=${encodeURIComponent(texto)}" target="_blank" rel="noopener">Avisarle a ${escapar(m.de || 'quien regaló')} por WhatsApp</a>`
      : `<button type="button" class="ad-btn ad-btn-solido" data-accion="copiar-aviso">Copiar el aviso para quien regaló</button>`;
    return `<p class="mv-web-ok">♪ ${escapar(m.para || 'Quien lo recibió')} lo escuchó el ${escapar(fecha(m.escuchado))}</p>
      ${accion}`;
  }

  function enLaWeb(m) {
    if (!web.conectado) {
      return '<p class="mv-web-aviso">Para que el QR abra, conecta la web (arriba) y sube el mensaje.</p>';
    }
    if (m.subido && m.desactualizado) {
      return `<p class="mv-web-aviso">! La web tiene la versión anterior del texto: no se pudo subir la corrección.</p>
        <button type="button" class="ad-btn ad-btn-solido" data-accion="subir">Subir la corrección</button>`;
    }
    if (m.subido) {
      return `<p class="mv-web-ok">✓ En la web (subido el ${escapar(fecha(m.subido))}): el QR ya abre.</p>
        <button type="button" class="ad-btn ad-btn-fantasma" data-accion="subir">Volver a subir</button>`;
    }
    return `<button type="button" class="ad-btn ad-btn-solido" data-accion="subir">Subir a la web</button>
      <p class="mv-nota">Súbelo cuando el texto esté revisado. Las correcciones de después se suben solas.</p>`;
  }

  function detalle(m) {
    const base = `/api/mensajes/${m.id}`;
    return `<div class="ad-detalle mv-detalle">
      <div class="mv-columnas">
        <div class="mv-texto">
          <audio controls preload="none" src="${base}/audio.m4a"></audio>
          <p class="mv-rotulo">Lo que entendió Whisper${m.dudas ? ` <span class="pista">— en amarillo, las ${m.dudas} palabras de las que no está seguro</span>` : ''}</p>
          <p class="mv-whisper">${whisperResaltado(m) || '<em>No entendió ninguna palabra.</em>'}</p>
          <div class="ad-campos">
            <div class="ad-campo ancho">
              <label for="mvTexto-${m.id}">Texto que se ve en la página <span class="pista">— corrige lo que haga falta: los tiempos de cada palabra se conservan</span></label>
              <textarea id="mvTexto-${m.id}" data-campo="texto" rows="5">${escapar(m.texto)}</textarea>
            </div>
            <div class="ad-campo">
              <label for="mvDe-${m.id}">De</label>
              <input id="mvDe-${m.id}" data-campo="de" maxlength="60" value="${escapar(m.de)}" placeholder="(sin nombre)">
            </div>
            <div class="ad-campo">
              <label for="mvPara-${m.id}">Para</label>
              <input id="mvPara-${m.id}" data-campo="para" maxlength="60" value="${escapar(m.para)}" placeholder="(sin nombre)">
            </div>
            <div class="ad-campo">
              <label for="mvWhatsapp-${m.id}">WhatsApp de quien regala <span class="pista">— solo para avisarle; no va en la web</span></label>
              <input id="mvWhatsapp-${m.id}" data-campo="whatsapp" inputmode="tel" maxlength="20" value="${escapar(m.whatsapp)}" placeholder="593991234567">
            </div>
          </div>
          <div class="ad-pie-detalle">
            <span class="mv-progreso" data-estado role="status" aria-live="polite"></span>
            <button type="button" class="ad-btn ad-btn-solido" data-accion="guardar">Guardar corrección</button>
          </div>
        </div>
        <div class="mv-qr">
          ${avisoEscuchado(m)}
          ${enLaWeb(m)}
          <img src="${base}/tarjeta-qr.png?t=${encodeURIComponent(m.creado)}" alt="Tarjeta con el QR del mensaje" loading="lazy">
          <a class="ad-btn ad-btn-fantasma" href="${base}/tarjeta-qr.png" download="tarjeta-mensaje-${m.id}.png">Descargar la tarjeta</a>
          <a class="ad-btn ad-btn-fantasma" href="${base}/qr.png" download="qr-mensaje-${m.id}.png">Descargar solo el QR</a>
          <a class="ad-btn ad-btn-fantasma" href="${escapar(m.ruta)}" target="_blank" rel="noopener">Ver la página</a>
          <button type="button" class="ad-btn ad-btn-fantasma" data-accion="copiar">Copiar el enlace del QR</button>
          <p class="mv-nota">El QR lleva la llave del mensaje. Imprímelo, pero no lo subas a redes ni lo mandes por chat a quien no sea su destinatario.</p>
          ${movil ? `<div class="mv-movil">
            <p class="mv-rotulo">Probar en tu móvil</p>
            <img src="${base}/qr-movil.png?d=${encodeURIComponent(movil)}" alt="QR de prueba para abrir el mensaje en el móvil">
            <p class="mv-nota">Escanéalo desde la pantalla con el móvil en este mismo wifi. Abre el mensaje en esta computadora (${escapar(movil)}), no en la web: es solo para probar, <strong>no lo imprimas</strong>.</p>
            <p class="mv-nota">La primera vez el teléfono avisa de que la conexión no es privada: es el certificado de prueba de esta computadora. En Android, «Configuración avanzada» → «Continuar»; en iPhone, «Mostrar detalles» → «visitar este sitio web».</p>
          </div>` : ''}
        </div>
      </div>
      <div class="mv-pie">
        <span class="ad-id">privado/mensajes/${escapar(m.id)}/ · sobre cifrado de ${Math.round(m.pesoSobre / 1024)} KB</span>
        <button type="button" class="ad-btn ad-btn-peligro" data-accion="borrar">Borrar mensaje</button>
      </div>
    </div>`;
  }

  function tarjeta(m) {
    const abierto = abiertos.has(m.id);
    const marcas = [
      m.corregido
        ? '<span class="ad-marca-estado ad-marca-ok">Texto revisado</span>'
        : (m.dudas
          ? `<span class="ad-marca-estado ad-marca-alerta">${m.dudas} palabra${m.dudas === 1 ? '' : 's'} para revisar</span>`
          : '<span class="ad-marca-estado ad-marca-neutra">Sin revisar</span>'),
      m.subido
        ? '<span class="ad-marca-estado ad-marca-ok">En la web</span>'
        : '<span class="ad-marca-estado ad-marca-neutra">Solo en esta computadora</span>',
      // Más de 2 minutos: ocupa el doble que uno de 1 y se lee peor en el teléfono.
      m.largo
        ? `<span class="ad-marca-estado ad-marca-alerta" title="Lo ideal es hasta 1 minuto; más de 2 ocupa más en la web y se hace largo de leer">Mensaje largo (${reloj(m.duracion)})</span>`
        : '',
      m.escuchado
        ? `<span class="ad-marca-estado ad-marca-ok mv-escuchado">♪ Lo escuchó el ${escapar(fecha(m.escuchado))}</span>`
        : '',
    ].join('');
    return `<article class="ad-item" data-id="${escapar(m.id)}">
      <div class="ad-item-cabecera">
        <img class="ad-item-mini mv-mini" src="/api/mensajes/${m.id}/qr.png" alt="" loading="lazy">
        <div class="ad-item-texto">
          <span class="ad-item-nombre">${escapar(nombre(m))}</span>
          <div class="ad-item-sub">
            <span class="ad-id">${escapar(fecha(m.creado))} · ${reloj(m.duracion)}</span>
            ${marcas}
          </div>
          <p class="mv-extracto">${escapar(m.texto.length > 110 ? m.texto.slice(0, 110) + '…' : m.texto)}</p>
        </div>
        <button type="button" class="ad-desplegar" data-accion="abrir">${abierto ? 'Cerrar' : 'Revisar'}</button>
      </div>
      ${abierto ? detalle(m) : ''}
    </article>`;
  }

  function pintar() {
    const pendientes = mensajes.filter((m) => !m.corregido && m.dudas).length;
    q('#adCuentaMensajes').textContent = pendientes || '';
    q('#mvLista').innerHTML = mensajes.length
      ? mensajes.map(tarjeta).join('')
      : '<p class="ad-vacio">Todavía no hay mensajes. Sube la primera nota de voz arriba.</p>';
  }

  q('#mvLista').addEventListener('click', async (e) => {
    const boton = e.target.closest('[data-accion]');
    if (!boton) return;
    const caja = boton.closest('[data-id]');
    const id = caja.dataset.id;
    const m = mensajes.find((x) => x.id === id);
    const estado = q('[data-estado]', caja);

    if (boton.dataset.accion === 'abrir') {
      if (abiertos.has(id)) abiertos.delete(id); else abiertos.add(id);
      pintar();
      return;
    }

    if (boton.dataset.accion === 'subir') {
      boton.disabled = true;
      boton.textContent = 'Subiendo…';
      try {
        await api(`/api/mensajes/${id}/subir`, { method: 'POST' });
        await cargar(); // también rehace la cuenta de lo usado en la web
        const otra = q(`[data-id="${id}"] [data-estado]`);
        if (otra) otra.textContent = 'Subido. El QR de la tarjeta ya abre el mensaje.';
      } catch (error) {
        boton.disabled = false;
        boton.textContent = m.subido ? 'Volver a subir' : 'Subir a la web';
        estado.textContent = error.message;
        estado.classList.add('error');
      }
      return;
    }

    if (boton.dataset.accion === 'copiar-aviso') {
      const texto = textoAviso(m);
      await navigator.clipboard.writeText(texto).catch(() => prompt('Copia el aviso:', texto));
      boton.textContent = 'Copiado: pégalo en su chat';
      setTimeout(() => { boton.textContent = 'Copiar el aviso para quien regaló'; }, 2200);
      return;
    }

    if (boton.dataset.accion === 'copiar') {
      await navigator.clipboard.writeText(m.enlace).catch(() => prompt('Copia el enlace:', m.enlace));
      boton.textContent = 'Copiado';
      setTimeout(() => { boton.textContent = 'Copiar el enlace del QR'; }, 1800);
      return;
    }

    if (boton.dataset.accion === 'guardar') {
      const cambios = {};
      caja.querySelectorAll('[data-campo]').forEach((campo) => { cambios[campo.dataset.campo] = campo.value; });
      boton.disabled = true;
      estado.classList.remove('error');
      estado.textContent = 'Guardando…';
      try {
        const nuevo = await api(`/api/mensajes/${id}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(cambios),
        });
        const { aviso, ...datos } = nuevo;
        Object.assign(m, datos);
        pintar();
        const otra = q(`[data-id="${id}"] [data-estado]`);
        if (otra) {
          otra.textContent = aviso
            || (m.subido ? 'Guardado y actualizado en la web. El QR es el mismo: no hace falta reimprimirlo.'
              : 'Guardado. El QR es el mismo: no hace falta reimprimirlo.');
          otra.classList.toggle('error', Boolean(aviso));
        }
      } catch (error) {
        estado.textContent = error.message;
        estado.classList.add('error');
        boton.disabled = false;
      }
      return;
    }

    if (boton.dataset.accion === 'borrar') {
      const ok = confirm(`¿Borrar «${nombre(m)}»?\n\nSe borran ${m.subido ? 'de la web y ' : ''}de esta computadora `
        + 'el audio, el texto, la llave y el QR. No se puede deshacer: si la tarjeta ya está impresa, su QR dejará de funcionar.');
      if (!ok) return;
      try {
        await api(`/api/mensajes/${id}`, { method: 'DELETE' });
        abiertos.delete(id);
        await cargar();
      } catch (error) {
        alert(error.message);
      }
    }
  });

  async function cargar() {
    try {
      const datos = await api('/api/mensajes');
      mensajes = datos.mensajes || [];
      movil = datos.movil || null;
      web = datos.web || { conectado: false, usado: 0, limite: 1e9, tope: 9e8 };
      pintarMotor(datos.motor);
      pintarWeb();
      pintar();
    } catch (error) {
      q('#mvMotor').className = 'mv-motor alerta';
      q('#mvMotor').textContent = '! ' + error.message;
    }
    cargarRespaldo();
  }

  /* --- La copia de seguridad ----------------------------------------------- */

  async function cargarRespaldo() {
    const caja = q('#mvRespaldoEstado');
    try {
      const estado = await api('/api/respaldo');
      const nunca = !estado.fecha;
      const faltan = estado.sinRespaldo;
      caja.className = 'mv-motor ' + (nunca || faltan ? 'alerta' : 'ok');
      if (nunca) {
        caja.textContent = '! Todavía no hay ningún respaldo. Si este disco se daña, se pierden las llaves de los mensajes.';
      } else if (faltan) {
        caja.textContent = `! ${faltan} mensaje${faltan === 1 ? '' : 's'} nuevo${faltan === 1 ? '' : 's'} desde el último respaldo `
          + `(${fecha(estado.fecha)}). Haz uno nuevo.`;
      } else {
        caja.textContent = `✓ Respaldo al día: el último es del ${fecha(estado.fecha)}.`;
      }
    } catch (error) {
      caja.className = 'mv-motor alerta';
      caja.textContent = '! ' + error.message;
    }
  }

  q('#mvRespaldo').addEventListener('submit', async (e) => {
    e.preventDefault();
    const clave = q('#mvRespaldoClave');
    const repetir = q('#mvRespaldoRepetir');
    const progreso = q('#mvRespaldoProgreso');
    const boton = q('#mvRespaldoBoton');
    progreso.classList.remove('error');
    if (clave.value.length < 10) {
      progreso.textContent = 'La contraseña tiene que tener al menos 10 caracteres.';
      progreso.classList.add('error');
      return;
    }
    if (clave.value !== repetir.value) {
      progreso.textContent = 'Las dos contraseñas no son iguales.';
      progreso.classList.add('error');
      return;
    }
    boton.disabled = true;
    progreso.textContent = 'Cifrando…';
    try {
      const respuesta = await fetch('/api/respaldo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ contrasena: clave.value }),
      });
      if (!respuesta.ok) {
        const datos = await respuesta.json().catch(() => ({}));
        throw new Error(datos.error || `Error ${respuesta.status}`);
      }
      // El nombre lo pone el servidor (respaldo-decogarden-AAAA-MM-DD.dgr).
      const nombre = (respuesta.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(await respuesta.blob());
      const enlace = Object.assign(document.createElement('a'), {
        href: url, download: nombre ? nombre[1] : 'respaldo-decogarden.dgr',
      });
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      clave.value = '';
      repetir.value = '';
      progreso.textContent = 'Descargado. Guárdalo fuera de esta computadora y no olvides la contraseña.';
      cargarRespaldo();
    } catch (error) {
      progreso.textContent = error.message;
      progreso.classList.add('error');
    } finally {
      boton.disabled = false;
    }
  });

  cargar();
})();
