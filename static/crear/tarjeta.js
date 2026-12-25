/* La tarjeta que acompaña de principio a fin, y lo poco de movimiento que comparten la guía y el asistente.
   Todo lo que escribe la gente entra con textContent. */
(function (global) {
  'use strict';

  const menos = global.matchMedia ? global.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  let teclado = false; // con teclado se cambia de pantalla sin viaje: se usa cien veces, no una
  addEventListener('keydown', () => { teclado = true; }, true);
  addEventListener('pointerdown', () => { teclado = false; }, true);

  const caja = el => el.getBoundingClientRect();
  const espera = ms => new Promise(listo => setTimeout(listo, ms));
  const menosMovimiento = () => menos.matches;
  const sinViaje = () => menos.matches || teclado;

  /* Un cambio de pantalla con «menos movimiento» sigue teniendo un fundido corto: así se nota que algo cambió. */
  function mueve(el, cuadros, ms, curva) {
    if (!el || !el.animate) return null;
    return el.animate(cuadros, { duration: ms, easing: curva || 'cubic-bezier(0.23,1,0.32,1)' });
  }
  function funde(el, ms) { if (menos.matches) mueve(el, [{ opacity: 0 }, { opacity: 1 }], ms || 200, 'linear'); }

  const PARTES = ['nombre', 'fechas', 'foto', 'palabras', 'historia', 'luz'];
  function llena(hoja, partes) { PARTES.forEach(p => hoja.classList.toggle('con-' + p, partes.indexOf(p) >= 0)); }

  /* Los huecos de la tarjeta. `ejemplo` lleva las tres rayitas de la guía; la de verdad, las palabras de la historia. */
  function arma(hoja, ejemplo) {
    const n = Comun.nodo;
    hoja.textContent = '';
    hoja.append(
      n('span.luz', { 'aria-hidden': 'true' }),
      n('span.circulo', { 'aria-hidden': 'true' }),
      n('span.renglon.r-nombre', {}, ejemplo ? [n('b')] : [n('b'), n('span.falta-nombre', 'Su nombre')]),
      n('span.renglon.r-fechas', {}, [n('i')]),
      n('span.renglon.r-palabras', {}, [n('i')]),
      n('span.renglon.r-historia', {}, [ejemplo ? n('span.lineas', {}, [n('u'), n('u'), n('u')]) : n('span.trozo')])
    );
    return hoja;
  }

  /* datos: {nombre, fechas (texto ya armado), frase, historia, foto (objeto de Foto o dirección), recorte} */
  function pinta(hoja, datos) {
    const de = s => hoja.querySelector(s);
    const pon = (s, texto) => { const e = de(s); if (e && texto && e.textContent !== texto) e.textContent = texto; };
    pon('.r-nombre b', datos.nombre);
    if (datos.fechas) { const f = de('.r-fechas i'); if (f.dataset.texto !== datos.fechas) { f.dataset.texto = datos.fechas; Fechas.pinta(f, datos.fechas); } }
    pon('.r-palabras i', datos.frase);
    pon('.trozo', (datos.historia || '').slice(0, 240));
    llena(hoja, [datos.nombre && 'nombre', datos.fechas && 'fechas', datos.foto && 'foto', datos.frase && 'palabras', datos.historia && 'historia', hoja.classList.contains('con-luz') && 'luz'].filter(Boolean));
    ponFoto(de('.circulo'), datos.foto, datos.recorte);
  }

  function ponFoto(circulo, foto, recorte) {
    const clave = !foto ? '' : typeof foto === 'string' ? foto : foto.src;
    const marca = clave + '|' + (recorte ? [recorte.x, recorte.y, recorte.z].join(',') : '');
    if (circulo.dataset.foto === marca) return;
    circulo.dataset.foto = marca;
    circulo.textContent = '';
    circulo.classList.toggle('con-foto', !!foto);
    if (!foto) return;
    if (typeof foto === 'string') {
      const img = Comun.nodo('img.foto-puesta.entera', { alt: '', src: foto });
      img.onerror = () => { circulo.classList.remove('con-foto'); circulo.textContent = ''; };
      circulo.append(img);
    } else Foto.pon(circulo, foto, recorte);
  }

  /* Pasar de una tarjeta a otra: la segunda nace donde estaba la primera. */
  function crece(desde, hasta, ms) {
    if (sinViaje() || !desde || !desde.width) return;
    const b = caja(hasta);
    if (!b.width) return;
    mueve(hasta, [
      { transform: `translate(${desde.left + desde.width / 2 - b.left - b.width / 2}px,${desde.top - b.top}px) scale(${desde.width / b.width})`, transformOrigin: '50% 0' },
      { transform: 'none', transformOrigin: '50% 0' }
    ], ms || 420, 'cubic-bezier(0.77,0,0.175,1)');
  }
  /* Igual, pero calzando los dos retratos: la foto no da ni un brinco al cambiar de pantalla. */
  function calza(desde, hoja, ms, curva) {
    if (sinViaje() || !desde || !desde.width) return;
    const b = caja(hoja.querySelector('.circulo'));
    const c = caja(hoja);
    if (!b.width) return;
    const k = desde.width / b.width;
    // Sin «clip» (Chrome 80 a 89, Safari 13 a 15) lo que se sale mueve la página: si va a crecer, mejor no viaja.
    if (k > 1 && !(global.CSS && CSS.supports('overflow-x', 'clip'))) return;
    if (Math.abs(desde.left - b.left) + Math.abs(desde.top - b.top) + Math.abs(desde.width - b.width) < 1) return;
    mueve(hoja, [
      { transform: `translate(${desde.left - c.left - k * (b.left - c.left)}px,${desde.top - c.top - k * (b.top - c.top)}px) scale(${k})`, transformOrigin: '0 0' },
      { transform: 'none', transformOrigin: '0 0' }
    ], ms, curva);
  }

  /* El botón principal se pega abajo solo si no cabe; entonces lleva detrás un velo para que se lea. */
  let pendiente = 0;
  function mideFijas() {
    cancelAnimationFrame(pendiente);
    pendiente = requestAnimationFrame(() => {
      const tapado = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--teclado')) || 0;
      Array.prototype.forEach.call(document.querySelectorAll('.crear .fija'), f => {
        if (!f.getClientRects().length) return;
        const panel = f.closest('.panel');
        const piso = panel ? Math.min(caja(panel).bottom, innerHeight - tapado) : innerHeight - tapado;
        // En relative y no en static: Safari deja el fondo del botón medido contra la página y lo pinta estirado.
        f.style.position = 'relative'; f.style.bottom = 'auto';
        const abajo = caja(f).bottom;
        f.style.position = f.style.bottom = '';
        f.classList.toggle('pegada', abajo > piso - 10);
      });
    });
  }
  addEventListener('scroll', mideFijas, { passive: true, capture: true });
  addEventListener('resize', mideFijas);
  if (global.visualViewport) global.visualViewport.addEventListener('resize', mideFijas);

  global.Tarjeta = { arma, llena, pinta, crece, calza, mueve, funde, caja, espera, menosMovimiento, sinViaje, porTeclado: () => teclado, mideFijas };
})(window);
