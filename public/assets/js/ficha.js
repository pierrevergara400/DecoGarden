/* ==========================================================================
   La ficha de un bonsái (/bonsais/<slug>): las fotos. En el teléfono se pasan
   con el dedo (CSS, sin JS); aquí van el contador, la pausa del video al salir
   y el teclado para ampliar. El pedido vive en pedido.js.
   ========================================================================== */
(function () {
  const galeria = document.querySelector('.galeria');
  if (!galeria) return;

  // Ampliar con teclado: el clic lo atiende app.js
  galeria.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.gallery-shot')) {
      e.preventDefault();
      e.target.click();
    }
  });

  if (!('IntersectionObserver' in window)) return;
  const fotos = [...galeria.children];
  const contador = document.querySelector('.contador span');
  const vista = new IntersectionObserver((entradas) => {
    entradas.forEach(({ target, intersectionRatio }) => {
      if (intersectionRatio >= .6) {
        if (contador) contador.textContent = fotos.indexOf(target) + 1;
      } else if (intersectionRatio < .01) {
        // Fuera del todo (en el carrusel, la de al lado "toca" el borde con 0)
        const video = target.querySelector('video');
        if (video) video.pause();
      }
    });
  }, { threshold: [0, .01, .6] });
  fotos.forEach((foto) => vista.observe(foto));
})();
