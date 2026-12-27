// La cabecera, en todas las páginas: se esconde al bajar, vuelve al subir, y
// el menú del teléfono.
const cab = document.querySelector('.cab');
const navToggle = document.getElementById('navToggle');
const mainNav = document.getElementById('mainNav');

if (cab && navToggle && mainNav) {
  const cerrarMenu = () => {
    mainNav.classList.remove('open');
    navToggle.setAttribute('aria-expanded', 'false');
  };
  navToggle.addEventListener('click', () => {
    navToggle.setAttribute('aria-expanded', String(mainNav.classList.toggle('open')));
  });
  mainNav.querySelectorAll('a').forEach((enlace) => enlace.addEventListener('click', cerrarMenu));
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !mainNav.classList.contains('open')) return;
    cerrarMenu();
    navToggle.focus();
  });
  document.addEventListener('click', (e) => {
    if (!mainNav.contains(e.target) && !navToggle.contains(e.target)) cerrarMenu();
  });

  let anterior = 0;
  window.addEventListener('scroll', () => {
    const y = window.scrollY;
    const paso = y - anterior;
    if (!mainNav.classList.contains('open')) {
      if (y <= 80 || paso < -8) cab.classList.remove('cab-oculta');
      else if (paso > 8) cab.classList.add('cab-oculta');
    }
    anterior = y;
  }, { passive: true });
}

// En la portada la cabecera va sobre la foto, transparente. Con JS queda fija y,
// al bajar de 80 px, con fondo crema. Sin JS se queda arriba, sobre la foto.
if (cab && document.body.classList.contains('inicio')) {
  cab.classList.add('cab-fija');
  const pintarCab = () => cab.classList.toggle('cab-solida', window.scrollY > 80);
  window.addEventListener('scroll', pintarCab, { passive: true });
  pintarCab();
}
