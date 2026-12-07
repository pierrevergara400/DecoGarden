/* ==========================================================================
   mensaje.js — abre y reproduce un mensaje de voz (/m/<id>#<llave>).

   1. Lee el id de la ruta y la llave del fragmento (lo que va tras el #, que
      el navegador no le manda nunca a ningún servidor).
   2. Recoge /sobres/<id>, que mensaje.html ya pidió en el <head>: un bloque
      cifrado con AES-GCM. Lo abre aquí mismo.
   3. Dentro vienen el audio, el texto con el tiempo de cada palabra, los
      nombres y la forma del sonido. Con eso arma el reproductor y la letra,
      que se va llenando de tinta palabra por palabra.
   4. «Compartir» dibuja una imagen con la frase, sin el audio ni el enlace.

   El formato del sobre lo escribe scripts/mensajes.py. Si cambias uno,
   cambia el otro:

     MAGIA "DGV1" (4) | IV (12) | AES-GCM( largo JSON (4) | JSON | audio )
     dato adicional autenticado: "DGV1" + id
   ========================================================================== */

(function () {
  'use strict';

  var MAGIA = 'DGV1';

  // Un pelín por delante del audio: el ojo espera ver la palabra cuando
  // empieza a sonar, no cuando ya sonó.
  var ADELANTO = 0.06;

  var $ = function (id) { return document.getElementById(id); };
  var nada = function () {};

  var reducido = !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

  var AVISOS = {
    sinLlave: ['Este mensaje se abre con tu tarjeta',
      'Escanea el código QR de la tarjeta que llegó con tu bonsái, con la cámara de tu teléfono.'],
    noExiste: ['No encontramos este mensaje',
      'Puede que el enlace esté incompleto. Vuelve a escanear el código QR de tu tarjeta.'],
    llaveMala: ['Este enlace no está completo',
      'Vuelve a escanear el código QR de tu tarjeta: el enlace tiene que abrirse entero, tal como lo abre la cámara.'],
    red: ['No pudimos abrir tu mensaje',
      'Revisa tu conexión a internet y vuelve a intentarlo.'],
    viejo: ['Tu navegador no puede abrir este mensaje',
      'Ábrelo con Chrome o Safari actualizados: escanea otra vez el QR con la cámara de tu teléfono.'],
  };


  /* ======================================================================
     UTILIDADES
     ====================================================================== */

  function deB64url(texto) {
    var b64 = texto.replace(/-/g, '+').replace(/_/g, '/');
    while (b64.length % 4) b64 += '=';
    var crudo = atob(b64);
    var bytes = new Uint8Array(crudo.length);
    for (var i = 0; i < crudo.length; i++) bytes[i] = crudo.charCodeAt(i);
    return bytes;
  }

  function reloj(segundos, redondear) {
    var s = Math.max(0, (redondear ? Math.round : Math.floor)(segundos || 0));
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }

  /* «13 segundos», «1 minuto y 20 segundos»: así se dice en voz alta. */
  function duracionLarga(segundos) {
    var s = Math.max(1, Math.round(segundos || 0));
    if (s < 60) return s + (s === 1 ? ' segundo' : ' segundos');
    var m = Math.floor(s / 60);
    var resto = s % 60;
    var texto = m + (m === 1 ? ' minuto' : ' minutos');
    return resto ? texto + ' y ' + resto + ' segundos' : texto;
  }

  /* «2026-11-30» -> «30 de noviembre de 2026». Se arma con la fecha local
     para que no se corra un día según el huso horario. */
  function fechaLarga(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    if (!m) return '';
    try {
      return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString('es', { day: 'numeric', month: 'long', year: 'numeric' });
    } catch (e) {
      return '';
    }
  }

  function esperar(ms) {
    return new Promise(function (ok) { setTimeout(ok, ms); });
  }

  function avisar(texto) {
    var caja = $('flotante');
    caja.textContent = texto;
    caja.classList.add('visible');
    clearTimeout(avisar.t);
    avisar.t = setTimeout(function () { caja.classList.remove('visible'); }, 4200);
  }

  /* Un color de tokens.css, para que la imagen de compartir use la paleta
     de la marca sin copiarla aquí. */
  function token(nombre, porDefecto) {
    var valor = getComputedStyle(document.documentElement).getPropertyValue(nombre).trim();
    return valor || porDefecto;
  }


  /* ======================================================================
     ABRIR EL SOBRE
     ====================================================================== */

  function datosDelEnlace() {
    var ruta = location.pathname.match(/^\/m\/([A-Za-z0-9_-]{16})\/?$/);
    var llave = location.hash.replace(/^#/, '').replace(/^k=/, '');
    return {
      id: ruta ? ruta[1] : null,
      llave: /^[A-Za-z0-9_-]{22}$/.test(llave) ? llave : null,
    };
  }

  function mostrarAviso(clave) {
    var textos = AVISOS[clave];
    document.body.classList.remove('cargando');
    $('aviso').hidden = false;
    $('avisoTitulo').textContent = textos[0];
    $('avisoTexto').textContent = textos[1];
    $('reintentar').hidden = clave !== 'red';
    $('avisoAyuda').hidden = clave === 'red';
  }

  function fallo(clave) {
    var e = new Error(clave);
    e.clave = clave;
    return e;
  }

  /* El sobre ya salió a pedirse desde el <head> de la página, a la vez que
     la CSS y este mismo archivo. Si se reintenta, se pide de nuevo.
     no-cache: el teléfono puede guardar el sobre (va cifrado) y, al volver
     a abrirlo, solo pregunta si cambió en vez de bajarlo entero. */
  function pedirSobre(id) {
    var pedido = window.__sobre || fetch('/sobres/' + id, {
      cache: 'no-cache', credentials: 'omit', referrerPolicy: 'no-referrer',
    });
    window.__sobre = null;
    return pedido
      .catch(function () { throw fallo('red'); })
      .then(function (respuesta) {
        if (respuesta.status === 404) throw fallo('noExiste');
        if (!respuesta.ok) throw fallo('red');
        return respuesta.arrayBuffer();
      });
  }

  function abrirSobre(id, llave) {
    // La llave se prepara mientras el sobre todavía viene en camino.
    var clave = Promise.resolve().then(function () {
      return crypto.subtle.importKey('raw', deB64url(llave), 'AES-GCM', false, ['decrypt']);
    }).catch(function () { throw fallo('llaveMala'); });

    return Promise.all([clave, pedirSobre(id)])
      .then(function (listo) {
        var bytes = new Uint8Array(listo[1]);
        var magia = String.fromCharCode.apply(null, bytes.subarray(0, 4));
        if (magia !== MAGIA || bytes.length < 40) throw fallo('noExiste');
        // AES-GCM autentica lo que abre: con una llave equivocada o un sobre
        // alterado esto falla, en vez de devolver ruido.
        return crypto.subtle.decrypt(
          { name: 'AES-GCM', iv: bytes.subarray(4, 16), additionalData: new TextEncoder().encode(MAGIA + id) },
          listo[0],
          bytes.subarray(16)
        ).catch(function () { throw fallo('llaveMala'); });
      })
      .then(function (claro) {
        var largo = new DataView(claro).getUint32(0);
        var datos = JSON.parse(new TextDecoder().decode(new Uint8Array(claro, 4, largo)));
        datos.audio = new Blob([new Uint8Array(claro, 4 + largo)], { type: datos.tipo || 'audio/mp4' });
        return datos;
      });
  }

  /* Las fuentes no bloquean la página (ver mensaje.html). Antes de enseñar
     el título se espera por ellas un momento, para que no cambie de letra
     a media animación; si tardan, se sigue sin ellas. */
  function fuentesListas(maximo) {
    if (!document.fonts || !document.fonts.load) return Promise.resolve();
    var hoja = $('fuentes');
    var cargada = new Promise(function (ok) {
      if (!hoja || hoja.media === 'all') return ok();
      hoja.addEventListener('load', function () { ok(); });
      hoja.addEventListener('error', function () { ok(); });
    }).then(function () {
      return Promise.all([
        document.fonts.load('300 1em "Cormorant Garamond"'),
        document.fonts.load('400 1em "Cormorant Garamond"'),
        document.fonts.load('600 1em "Karla"'),
      ]);
    }).catch(nada);
    return Promise.race([cargada, esperar(maximo)]);
  }

  function empezar() {
    var enlace = datosDelEnlace();
    if (!enlace.id || !enlace.llave) return mostrarAviso('sinLlave');
    if (!window.crypto || !crypto.subtle || !window.TextDecoder) return mostrarAviso('viejo');

    document.body.classList.add('cargando');
    $('avisoTitulo').textContent = 'Abriendo tu mensaje…';
    $('avisoTexto').textContent = '';
    $('reintentar').hidden = true;
    $('avisoAyuda').hidden = true;

    abrirSobre(enlace.id, enlace.llave)
      .then(function (d) {
        prepararAvisoDeEscucha(enlace.id, enlace.llave);
        return fuentesListas(700).then(function () { prepararSobre(d); });
      })
      .catch(function (e) {
        mostrarAviso(e && e.clave ? e.clave : 'llaveMala');
      });
  }

  $('reintentar').addEventListener('click', empezar);

  // Si alguien pega otro enlace en la misma pestaña, solo cambia lo de
  // después del #, y el navegador no vuelve a cargar la página.
  window.addEventListener('hashchange', function () { location.reload(); });


  /* ======================================================================
     EL SOBRE CERRADO
     ====================================================================== */

  var audio = new Audio();
  audio.preload = 'auto';
  var datos = null;
  var urlAudio = null;

  function prepararSobre(d) {
    datos = d;
    urlAudio = URL.createObjectURL(d.audio);
    audio.src = urlAudio;

    var de = (d.de || '').trim();
    var para = (d.para || '').trim();
    $('sobreOjo').textContent = para ? 'Para ' + para : 'Un mensaje para ti';
    $('sobreTitulo').textContent = de ? de + ' te mandó un mensaje' : 'Alguien que te quiere te mandó un mensaje';
    $('sobreDur').textContent = reloj(d.duracion, true);
    $('abrir').setAttribute('aria-label', 'Escuchar el mensaje, ' + duracionLarga(d.duracion));
    $('escenarioOjo').textContent = de && para ? 'De ' + de + ' · para ' + para
      : de ? 'Mensaje de voz de ' + de
        : para ? 'Para ' + para : 'Tu mensaje de voz';
    if (de) document.title = 'Un mensaje de ' + de + ' · DecoGarden';
    var fecha = fechaLarga(d.fecha);
    $('fecha').textContent = fecha;
    $('fecha').hidden = !fecha;
    $('gracias').firstChild.textContent = de ? 'Darle las gracias a ' + de + ' ' : 'Dar las gracias ';
    $('cierre').setAttribute('aria-hidden', 'true');

    picos = d.picos || [];
    armarLetra(d.palabras || [], d.texto || '');
    pintarAvance(0);
    $('guardar').href = urlAudio;
    $('guardar').download = 'mensaje-de-voz' + (de ? '-de-' + de.toLowerCase().normalize('NFD')
      .replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') : '') + '.m4a';

    prepararControlesDelSistema(de);

    document.body.classList.remove('cargando');
    $('aviso').hidden = true;
    $('sobre').hidden = false;
  }

  $('abrir').addEventListener('click', function () {
    var sobre = $('sobre');
    if (sobre.classList.contains('sale')) return;
    // play() tiene que salir de este mismo toque: el iPhone no deja que un
    // audio arranque después, desde un temporizador.
    var promesa = audio.play();
    if (promesa && promesa.catch) promesa.catch(function () { actualizarBoton(); });
    sobre.classList.add('sale');
    setTimeout(function () {
      sobre.hidden = true;
      $('escenario').hidden = false;
      dibujarOnda();
      $('play').focus({ preventScroll: true });
    }, reducido ? 0 : 240);
  });


  /* ======================================================================
     EL REPRODUCTOR
     ====================================================================== */

  var onda = $('onda');
  var forma = $('ondaForma');
  var crece = $('crece');
  var play = $('play');
  var picos = [];
  var empezo = false;
  var escuchado = false; // ya sonó entero una vez

  function duracion() {
    return isFinite(audio.duration) && audio.duration > 0 ? audio.duration : (datos ? datos.duracion : 0);
  }

  /* La forma del sonido: un SVG de barras redondeadas, del ancho que tenga
     la caja, usado como máscara. Una barra cada ~5 px: en un teléfono salen
     unas 45, en una pantalla grande hasta las 64 que trae el sobre. */
  var anchoDibujado = 0;

  function remuestrear(valores, n) {
    if (valores.length <= n) return valores;
    var salida = [];
    var paso = valores.length / n;
    for (var i = 0; i < n; i++) {
      var desde = Math.floor(i * paso);
      var hasta = Math.max(desde + 1, Math.floor((i + 1) * paso));
      var alto = 0;
      for (var j = desde; j < hasta; j++) alto = Math.max(alto, valores[j]);
      salida.push(alto);
    }
    return salida;
  }

  function dibujarOnda() {
    var ancho = forma.clientWidth;
    var alto = forma.clientHeight;
    if (!ancho || !alto || Math.abs(ancho - anchoDibujado) < 2) return;
    anchoDibujado = ancho;

    var n = Math.max(16, Math.min(picos.length || 48, Math.round(ancho / 5)));
    var barras = picos.length ? remuestrear(picos, n) : new Array(n).fill(0.35);
    n = barras.length;
    // Cada barra ocupa 10 unidades de ancho (5 de barra y 5 de aire) y el
    // SVG se estira a la caja: los radios se corrigen para que las puntas
    // queden redondas y no ovaladas.
    var escalaX = ancho / (n * 10);
    var escalaY = alto / 100;
    var ry = (2.5 * escalaX / escalaY).toFixed(2);
    var rects = barras.map(function (h, i) {
      var altura = Math.max(0.1, Math.min(1, h)) * 100;
      return '<rect x="' + (i * 10 + 2.5) + '" y="' + ((100 - altura) / 2).toFixed(1) + '" width="5" height="'
        + altura.toFixed(1) + '" rx="2.5" ry="' + ry + '"/>';
    }).join('');
    var svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + n * 10 + ' 100" preserveAspectRatio="none">'
      + rects + '</svg>';
    var url = 'url("data:image/svg+xml,' + encodeURIComponent(svg) + '")';
    forma.style.webkitMaskImage = url;
    forma.style.maskImage = url;
  }

  if (window.ResizeObserver) {
    var pendiente = 0;
    new ResizeObserver(function () {
      cancelAnimationFrame(pendiente);
      pendiente = requestAnimationFrame(dibujarOnda);
    }).observe(forma);
  } else {
    window.addEventListener('resize', dibujarOnda);
  }

  function actualizarBoton() {
    var pausado = audio.paused;
    var icono = !pausado ? 'pausa' : (audio.ended ? 'otra' : 'play');
    play.dataset.icono = icono;
    play.setAttribute('aria-label', !pausado ? 'Pausar' : (icono === 'otra' ? 'Escuchar otra vez' : 'Reproducir'));
  }

  play.addEventListener('click', function () {
    if (audio.paused) {
      if (audio.ended) audio.currentTime = 0;
      var promesa = audio.play();
      if (promesa && promesa.catch) promesa.catch(nada);
    } else {
      audio.pause();
    }
  });

  function irA(segundos) {
    var d = duracion();
    audio.currentTime = Math.min(Math.max(0, segundos), Math.max(0, d - 0.05));
    empezo = true;
    pintar(audio.currentTime);
  }

  /* Arrastrar sobre la onda mueve el audio. Con el dedo, con el ratón o
     con las flechas del teclado. */
  var arrastrando = false;

  function irAlPunto(evento) {
    var caja = forma.getBoundingClientRect();
    var fraccion = Math.min(1, Math.max(0, (evento.clientX - caja.left) / caja.width));
    irA(fraccion * duracion());
  }

  onda.addEventListener('pointerdown', function (e) {
    arrastrando = true;
    onda.setPointerCapture(e.pointerId);
    irAlPunto(e);
  });
  onda.addEventListener('pointermove', function (e) { if (arrastrando) irAlPunto(e); });
  onda.addEventListener('pointerup', function () { arrastrando = false; });
  onda.addEventListener('pointercancel', function () { arrastrando = false; });
  onda.addEventListener('keydown', function (e) {
    var saltos = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5 };
    if (e.key in saltos) irA(audio.currentTime + saltos[e.key]);
    else if (e.key === 'Home') irA(0);
    else if (e.key === 'End') irA(duracion());
    else if (e.key === ' ' || e.key === 'Enter') play.click();
    else return;
    e.preventDefault();
  });

  // La barra espaciadora pausa y sigue, como en cualquier reproductor.
  document.addEventListener('keydown', function (e) {
    if (e.key !== ' ' || $('escenario').hidden || e.defaultPrevented) return;
    if (e.target.closest && e.target.closest('button, a, input, textarea, [role="slider"], dialog')) return;
    e.preventDefault();
    play.click();
  });

  var tiempo = $('tiempo');
  var segundoPintado = -1;
  var ultimaP = -1;

  function pintarAvance(t) {
    var d = duracion();
    var p = d ? Math.min(1, t / d) : 0;
    if (Math.abs(p - ultimaP) > 0.0005) {
      forma.style.setProperty('--p', p.toFixed(4));
      // El bonsái crece con la voz, pero no se «poda» si se vuelve atrás
      // después de haberlo oído entero.
      crece.style.setProperty('--p', (escuchado ? 1 : p).toFixed(4));
      ultimaP = p;
    }
    // Antes de empezar y al terminar se ve lo que dura; mientras suena,
    // por dónde va. Como en las notas de voz del chat.
    var etiqueta = !empezo || audio.ended ? reloj(d, true) : reloj(t);
    var s = Math.floor(t);
    if (s !== segundoPintado || tiempo.textContent !== etiqueta) {
      segundoPintado = s;
      tiempo.textContent = etiqueta;
      onda.setAttribute('aria-valuemax', String(Math.round(d)));
      onda.setAttribute('aria-valuenow', String(s));
      onda.setAttribute('aria-valuetext', reloj(t) + ' de ' + reloj(d, true));
    }
  }


  /* ======================================================================
     LA LETRA, PALABRA POR PALABRA
     ====================================================================== */

  var letra = $('letra');
  var spans = [];
  var inicios = [];
  var fines = [];
  var actual = -1; // la palabra que suena
  var dichas = 0; // cuántas palabras, desde el principio, ya sonaron
  var ultimaF = -1;

  function armarLetra(palabras, texto) {
    spans = [];
    inicios = [];
    fines = [];
    if (!palabras.length && texto) palabras = [[texto, 0, 0]];
    var trozo = document.createDocumentFragment();
    palabras.forEach(function (p, i) {
      if (i) trozo.appendChild(document.createTextNode(' '));
      var span = document.createElement('span');
      span.className = 'p';
      span.textContent = p[0];
      span.dataset.i = String(i);
      trozo.appendChild(span);
      spans.push(span);
      inicios.push(+p[1] || 0);
      fines.push(+p[2] || 0);
    });
    letra.textContent = '';
    letra.appendChild(trozo);
    // Sin tiempos (un mensaje viejo o raro) el texto se enseña entero.
    letra.classList.toggle('sin-tiempos', !fines.some(function (f) { return f > 0; }));
  }

  /* La última palabra que ya empezó. Búsqueda binaria: un mensaje largo
     tiene cientos de palabras y esto corre en cada fotograma. */
  function palabraEn(t) {
    var bajo = 0, alto = inicios.length - 1, r = -1;
    while (bajo <= alto) {
      var medio = (bajo + alto) >> 1;
      if (inicios[medio] <= t) { r = medio; bajo = medio + 1; } else alto = medio - 1;
    }
    return r;
  }

  function pintarLetra(t) {
    if (!spans.length) return;
    var k = audio.ended ? spans.length : palabraEn(t + ADELANTO);

    // Solo se tocan las palabras que cambian de estado, no el párrafo entero.
    var nuevas = Math.max(0, k);
    if (nuevas !== dichas) {
      var encender = nuevas > dichas;
      for (var j = Math.min(nuevas, dichas); j < Math.max(nuevas, dichas); j++) {
        spans[j].classList.toggle('dicha', encender);
      }
      dichas = nuevas;
    }

    if (k !== actual) {
      if (spans[actual]) {
        spans[actual].classList.remove('ahora');
        spans[actual].style.removeProperty('--f');
      }
      actual = k;
      ultimaF = -1;
      if (spans[k]) {
        spans[k].classList.add('ahora');
        seguir(spans[k]);
      }
    }

    // Cuánto de la palabra que suena ya se dijo: la tinta avanza con la voz.
    if (spans[actual]) {
      var largo = Math.max(0.12, fines[actual] - inicios[actual]);
      var f = Math.min(1, Math.max(0, (t + ADELANTO - inicios[actual]) / largo));
      if (Math.abs(f - ultimaF) > 0.004) {
        spans[actual].style.setProperty('--f', f.toFixed(3));
        ultimaF = f;
      }
    }
  }

  function pintar(t) {
    pintarAvance(t);
    pintarLetra(t);
  }

  /* Si el mensaje es largo, la palabra que suena no se sale de la pantalla.
     Pero si la persona está moviendo la página, se le deja en paz. */
  var ultimoGesto = 0;
  ['wheel', 'touchmove', 'keydown'].forEach(function (tipo) {
    window.addEventListener(tipo, function () { ultimoGesto = Date.now(); }, { passive: true });
  });

  function seguir(palabra) {
    if (audio.paused || Date.now() - ultimoGesto < 3500) return;
    var caja = palabra.getBoundingClientRect();
    var alto = window.innerHeight;
    var techo = $('reproductor').getBoundingClientRect().bottom + 24;
    if (caja.bottom > alto * 0.78 || caja.top < techo) {
      window.scrollBy({ top: caja.top - Math.max(techo, alto * 0.36), behavior: reducido ? 'auto' : 'smooth' });
    }
  }

  letra.addEventListener('click', function (e) {
    var span = e.target.closest('.p');
    if (!span || letra.classList.contains('sin-tiempos')) return;
    irA(inicios[+span.dataset.i]);
    if (audio.paused) audio.play().catch(nada);
  });

  var cuadro = 0;
  function bucle() {
    pintar(audio.currentTime);
    if (!audio.paused) cuadro = requestAnimationFrame(bucle);
  }

  audio.addEventListener('play', function () {
    empezo = true;
    avisarEscucha();
    actualizarBoton();
    $('escenario').classList.remove('termino');
    cancelAnimationFrame(cuadro);
    cuadro = requestAnimationFrame(bucle);
  });
  audio.addEventListener('pause', function () { actualizarBoton(); pintar(audio.currentTime); });
  audio.addEventListener('seeked', function () { actualizarBoton(); pintar(audio.currentTime); });
  audio.addEventListener('loadedmetadata', function () { pintarAvance(audio.currentTime); });
  audio.addEventListener('ended', function () {
    actualizarBoton();
    pintar(duracion());
    $('escenario').classList.add('termino');
    if (!escuchado) {
      escuchado = true;
      crece.style.setProperty('--p', '1');
      $('escenario').classList.add('escuchado');
      $('cierre').removeAttribute('aria-hidden');
      $('gracias').removeAttribute('tabindex');
    }
  });

  /* Dar las gracias: el texto ya escrito, y la persona elige a quién
     mandárselo. La página no sabe quién mandó el mensaje ni su número, y
     está bien que no lo sepa. */
  $('gracias').addEventListener('click', function () {
    var de = (datos && datos.de || '').trim();
    var texto = (de ? de + ', e' : 'E') + 'scuché tu mensaje de voz. ¡Gracias por el bonsái!';
    if (navigator.share) {
      navigator.share({ text: texto }).catch(nada);
    } else {
      window.open('https://wa.me/?text=' + encodeURIComponent(texto), '_blank', 'noopener');
    }
  });

  /* «Lo escuché»: la primera vez que suena, la página se lo cuenta a
     Cloudflare, que anota solo la fecha (ver onRequestPost en
     functions/sobres/[id].js). Así la tienda puede decirle a quien regaló
     «ya lo escuchó». Va con un comprobante que sale de la llave del QR, para
     que nadie sin la tarjeta pueda marcarlo. Una vez por teléfono. */
  var aviso = { id: null, comprobante: null, enviado: false };

  function aB64url(bytes) {
    var crudo = '';
    for (var i = 0; i < bytes.length; i++) crudo += String.fromCharCode(bytes[i]);
    return btoa(crudo).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  // Lo mismo que comprobante() en scripts/mensajes.py: si cambias uno,
  // cambia el otro.
  function prepararAvisoDeEscucha(id, llave) {
    var prefijo = new TextEncoder().encode('DGV1-escuchado:' + id + ':');
    var bytesLlave = deB64url(llave);
    var junto = new Uint8Array(prefijo.length + bytesLlave.length);
    junto.set(prefijo);
    junto.set(bytesLlave, prefijo.length);
    crypto.subtle.digest('SHA-256', junto).then(function (h) {
      aviso.id = id;
      aviso.comprobante = aB64url(new Uint8Array(h)).slice(0, 22);
    }).catch(nada);
  }

  function avisarEscucha() {
    if (aviso.enviado || !aviso.comprobante) return;
    aviso.enviado = true;
    var marca = 'dg-escuchado-' + aviso.id;
    try { if (localStorage.getItem(marca)) return; } catch (e) { /* sin almacenamiento: se manda igual */ }
    fetch('/sobres/' + aviso.id, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comprobante: aviso.comprobante }),
      keepalive: true, credentials: 'omit', referrerPolicy: 'no-referrer',
    }).then(function (r) {
      if (r.ok) { try { localStorage.setItem(marca, '1'); } catch (e) { /* nada */ } }
    }).catch(nada);
  }

  /* La pantalla bloqueada y los auriculares: título, play, pausa y saltos. */
  function prepararControlesDelSistema(de) {
    if (!('mediaSession' in navigator)) return;
    if (window.MediaMetadata) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: de ? 'Mensaje de ' + de : 'Tu mensaje de voz',
        artist: 'DecoGarden',
        artwork: [{ src: '/Icons/icon-512.png', sizes: '512x512', type: 'image/png' }],
      });
    }
    var acciones = {
      play: function () { audio.play().catch(nada); },
      pause: function () { audio.pause(); },
      seekto: function (e) { irA(e.seekTime); },
      seekbackward: function (e) { irA(audio.currentTime - (e.seekOffset || 5)); },
      seekforward: function (e) { irA(audio.currentTime + (e.seekOffset || 5)); },
    };
    Object.keys(acciones).forEach(function (accion) {
      try { navigator.mediaSession.setActionHandler(accion, acciones[accion]); } catch (e) { /* no la tiene */ }
    });
  }


  /* ======================================================================
     COMPARTIR
     La imagen se dibuja al abrir la hoja, así el botón del teléfono se
     abre con ella ya hecha: un navegador solo deja compartir en respuesta
     directa a un toque, y esperar a dibujarla haría perder ese toque.
     ====================================================================== */

  var hoja = $('hoja');
  var imagen = null; // promesa del Blob
  var archivo = null; // el File ya listo

  /* La frase de la imagen: el mensaje entero si es corto; si no, las
     primeras frases que quepan, cortadas por un punto y no a media palabra. */
  function extracto(texto, maximo) {
    texto = (texto || '').replace(/\s+/g, ' ').trim();
    if (texto.length <= maximo) return texto;
    var frases = texto.match(/[^.!?…]+[.!?…]+[»”"]?\s*/g) || [];
    var salida = '';
    for (var i = 0; i < frases.length; i++) {
      if ((salida + frases[i]).trim().length > maximo) break;
      salida += frases[i];
    }
    salida = salida.trim();
    if (salida.length < maximo * 0.4) {
      salida = texto.slice(0, maximo);
      salida = salida.slice(0, salida.lastIndexOf(' ')).replace(/[,;:\s]+$/, '') + '…';
    }
    return salida;
  }

  function partirEnLineas(ctx, texto, ancho) {
    var palabras = texto.split(' ');
    var lineas = [];
    var linea = '';
    palabras.forEach(function (p) {
      var prueba = linea ? linea + ' ' + p : p;
      if (ctx.measureText(prueba).width > ancho && linea) {
        lineas.push(linea);
        linea = p;
      } else {
        linea = prueba;
      }
    });
    if (linea) lineas.push(linea);
    return lineas;
  }

  /* Un SVG del logo, pintado de un color. */
  function svgTenido(url, proporcion, ancho, color) {
    return new Promise(function (ok, mal) {
      var img = new Image();
      img.onload = function () {
        var alto = Math.round(ancho * proporcion);
        var c = document.createElement('canvas');
        c.width = ancho;
        c.height = alto;
        var x = c.getContext('2d');
        x.drawImage(img, 0, 0, ancho, alto);
        x.globalCompositeOperation = 'source-in';
        x.fillStyle = color;
        x.fillRect(0, 0, ancho, alto);
        ok(c);
      };
      img.onerror = mal;
      img.src = url;
    });
  }

  /* Barras redondeadas con la forma del sonido, centradas en x. Devuelve
     dónde terminan, para seguir dibujando debajo. */
  function dibujarFirma(ctx, valores, centro, arriba, ancho, alto, color) {
    var barras = remuestrear(valores, 48);
    var paso = ancho / barras.length;
    var grueso = paso * 0.5;
    var izquierda = centro - ancho / 2;
    ctx.fillStyle = color;
    barras.forEach(function (h, i) {
      var altura = Math.max(0.1, Math.min(1, h)) * alto;
      var bx = izquierda + i * paso + (paso - grueso) / 2;
      var by = arriba + (alto - altura) / 2;
      var r = grueso / 2;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(bx, by, grueso, altura, r);
      else ctx.rect(bx, by, grueso, altura);
      ctx.fill();
    });
    return arriba + alto;
  }

  /* La imagen: una hoja de papel como la página, con la frase en cursiva,
     el nombre de quien la mandó y la marca abajo, pequeña. */
  function dibujarImagen() {
    var W = 1080, H = 1920;
    var papel = token('--paper', '#F8F4E7');
    var tinta = token('--ink', '#1C2620');
    var pino = token('--pine', '#19532B');
    var gris = token('--muted', '#6B6A5C');
    var salvia = token('--sage', '#A9C79A');

    var fuentes = document.fonts && document.fonts.load
      ? Promise.all([
        document.fonts.load('italic 400 80px "Cormorant Garamond"'),
        document.fonts.load('400 200px "Cormorant Garamond"'),
        document.fonts.load('600 26px "Karla"'),
        document.fonts.load('500 36px "Karla"'),
      ]).catch(nada)
      : Promise.resolve();

    return fuentes.then(function () {
      return Promise.all([
        svgTenido('/Media/Decogarden%203.svg', 654.97 / 824.15, 150, pino).catch(function () { return null; }),
        svgTenido('/Media/Decogarden%202.svg', 138.87 / 819.21, 280, pino).catch(function () { return null; }),
      ]);
    }).then(function (logos) {
      var c = document.createElement('canvas');
      c.width = W;
      c.height = H;
      var x = c.getContext('2d');

      x.fillStyle = papel;
      x.fillRect(0, 0, W, H);
      x.textAlign = 'center';
      x.textBaseline = 'alphabetic';

      if (logos[0]) x.drawImage(logos[0], (W - logos[0].width) / 2, 250);

      // El rótulo, en versalita espaciada
      x.font = '600 29px "Karla", sans-serif';
      if ('letterSpacing' in x) x.letterSpacing = '6px';
      x.fillStyle = gris;
      x.fillText('UN MENSAJE QUE LLEGÓ CON MI BONSÁI', W / 2 + 3, 520);
      if ('letterSpacing' in x) x.letterSpacing = '0px';

      // El bloque del medio: comillas, la frase, la forma de su voz como
      // firma y el nombre. Se mide entero y se centra entero, así un
      // mensaje de una línea no queda colgando lejos de su firma.
      var de = (datos.de || '').trim();
      var picosFirma = datos.picos || [];
      var COMILLAS = 150, FIRMA = 72;
      var region = { arriba: 590, abajo: 1590, ancho: W - 220 };
      var extra = (picosFirma.length ? 56 + FIRMA : 0) + (de ? 80 : 0);
      var frase = extracto(datos.texto, 210);
      var tam = 84, lineas, interlinea;
      do {
        x.font = 'italic 400 ' + tam + 'px "Cormorant Garamond", Georgia, serif';
        lineas = partirEnLineas(x, frase, region.ancho);
        interlinea = tam * 1.24;
        if (COMILLAS + lineas.length * interlinea + extra <= region.abajo - region.arriba) break;
        tam -= 4;
      } while (tam > 46);

      var bloque = COMILLAS + lineas.length * interlinea + extra;
      var y = region.arriba + Math.max(0, (region.abajo - region.arriba - bloque) / 2);

      // Las comillas, discretas
      x.font = '400 180px "Cormorant Garamond", Georgia, serif';
      x.fillStyle = salvia;
      x.fillText('“', W / 2, y + 130);
      y += COMILLAS;

      x.font = 'italic 400 ' + tam + 'px "Cormorant Garamond", Georgia, serif';
      x.fillStyle = tinta;
      lineas.forEach(function (linea, i) {
        x.fillText(linea, W / 2, y + tam + i * interlinea);
      });
      y += lineas.length * interlinea;

      // La forma de su voz: la misma de la página, distinta en cada mensaje.
      if (picosFirma.length) y = dibujarFirma(x, picosFirma, W / 2, y + 56, 520, FIRMA, salvia);

      if (de) {
        x.font = '500 36px "Karla", sans-serif';
        x.fillStyle = gris;
        x.fillText('— ' + de, W / 2, y + 70);
      }

      if (logos[1]) x.drawImage(logos[1], (W - logos[1].width) / 2, H - 250);
      x.font = '500 26px "Karla", sans-serif';
      x.fillStyle = gris;
      x.fillText('decogarden.pages.dev', W / 2, H - 160);

      return new Promise(function (ok, mal) {
        c.toBlob(function (blob) { return blob ? ok(blob) : mal(new Error('toBlob')); }, 'image/png');
      });
    });
  }

  function prepararImagen() {
    if (!imagen) {
      imagen = dibujarImagen().then(function (blob) {
        archivo = new File([blob], 'mensaje-decogarden.png', { type: 'image/png' });
        var url = URL.createObjectURL(blob);
        var img = $('hojaImagen');
        img.onload = function () { $('hojaMarco').classList.add('lista'); };
        img.src = url;
        $('hojaDescargar').href = url;
        $('hojaDescargar').removeAttribute('aria-disabled');
        var puede = !!(navigator.canShare && navigator.canShare({ files: [archivo] }));
        $('hojaCompartir').hidden = !puede;
        $('hojaCompartir').disabled = !puede;
        return blob;
      }).catch(function () {
        imagen = null; // que lo intente otra vez la próxima vez que se abra
        $('hojaMarco').classList.add('lista');
        avisar('No pudimos preparar la imagen. Inténtalo de nuevo.');
      });
    }
    return imagen;
  }

  function abrirHoja() {
    if (hoja.open) return;
    hoja.classList.remove('cerrando');
    if (hoja.showModal) hoja.showModal(); else hoja.setAttribute('open', '');
    // Dos fotogramas: el primero pinta la hoja abajo, el segundo la sube.
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { hoja.classList.add('abierta'); });
    });
    prepararImagen();
  }

  function cerrarHoja() {
    if (!hoja.open || hoja.classList.contains('cerrando')) return;
    hoja.classList.remove('abierta');
    hoja.classList.add('cerrando');
    var hecho = false;
    var terminar = function () {
      if (hecho) return;
      hecho = true;
      hoja.classList.remove('cerrando');
      if (hoja.close) hoja.close(); else hoja.removeAttribute('open');
    };
    if (reducido) return terminar();
    hoja.addEventListener('transitionend', function fin(e) {
      if (e.target !== hoja || e.propertyName !== 'transform') return;
      hoja.removeEventListener('transitionend', fin);
      terminar();
    });
    setTimeout(terminar, 500);
  }

  $('compartir').addEventListener('click', abrirHoja);
  $('hojaCerrar').addEventListener('click', cerrarHoja);

  // Esc y el gesto de «atrás» de Android: que se vaya animada también.
  hoja.addEventListener('cancel', function (e) {
    e.preventDefault();
    cerrarHoja();
  });
  hoja.addEventListener('close', function () {
    hoja.classList.remove('abierta', 'cerrando');
  });

  // Un toque en el velo, fuera de la hoja, la cierra.
  hoja.addEventListener('click', function (e) {
    if (e.target !== hoja) return;
    var caja = hoja.getBoundingClientRect();
    var fuera = e.clientX < caja.left || e.clientX > caja.right || e.clientY < caja.top || e.clientY > caja.bottom;
    if (fuera) cerrarHoja();
  });

  $('hojaCompartir').addEventListener('click', function () {
    if (!archivo) return;
    navigator.share({ files: [archivo] }).catch(nada); // si la cierra, nada que hacer
  });

  $('copiar').addEventListener('click', function () {
    var aviso = 'Enlace copiado. Quien lo tenga podrá escuchar el mensaje.';
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(location.href).then(
        function () { avisar(aviso); },
        function () { window.prompt('Copia este enlace:', location.href); }
      );
    } else {
      window.prompt('Copia este enlace:', location.href);
    }
  });

  empezar();
})();
