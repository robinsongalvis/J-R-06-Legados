/* «Así se hace»: cinco escenas que muestran cómo se arma un homenaje. No sabe nada del historial ni del aparato:
   avisa por `alIr` y `alSalir`, y asistente.js decide. */
(function (global) {
  'use strict';

  const { caja, espera, llena, crece, mueve } = global.Tarjeta;
  const EJEMPLO = { nombre: 'Elena', apellido: 'Rojas', nacio: '1948', fallecio: '2023', frase: 'Siempre en mi corazón', historia: 'Le gustaba cantar.' };
  const DESPUES = [['nombre'], ['nombre', 'fechas'], ['nombre', 'fechas', 'foto'], ['nombre', 'fechas', 'foto', 'palabras', 'historia'], ['nombre', 'fechas', 'foto', 'palabras', 'historia', 'luz']];
  const ANTES = [[]].concat(DESPUES.slice(0, 4));
  const CAMPOS = [['nombre', 'apellido'], ['nacio', 'fallecio'], [], ['historia'], []];

  const $ = n => document.querySelector(`#crear [data-crear="${n}"]`);
  const G = $('guia');
  const marco = $('marco');
  const hoja = Tarjeta.arma($('hojaGuia'), true);
  const mano = $('mano');
  const controles = Array.from(G.querySelectorAll('.control'));
  const textos = Array.from(G.querySelectorAll('.textos article'));
  const m = n => marco.querySelector(`[data-m="${n}"]`);
  const letraDe = c => m(c).firstElementChild;
  const enTarjeta = t => { hoja.querySelector('b').textContent = t; };

  hoja.querySelector('.circulo').append(retrato());
  hoja.querySelector('.r-fechas i').textContent = '1948 - 2023';
  hoja.querySelector('.r-palabras i').textContent = EJEMPLO.frase;

  function retrato() {
    const c = document.createElement('span');
    c.className = 'retrato';
    c.append(m('laFoto').cloneNode(true));
    c.firstChild.removeAttribute('data-m');
    return c;
  }

  let ficha = 0; // sube al cambiar de escena: lo que venía andando se entera y para
  const CORTADA = {};
  const vivo = yo => { if (yo !== ficha) throw CORTADA; };
  const pausa = (yo, ms) => espera(ms).then(() => vivo(yo));

  function sub(i, s) {
    Array.from(controles[i].querySelectorAll('.sub')).forEach(e => {
      const k = +e.dataset.s;
      e.classList.toggle('antes', k < s);
      e.classList.toggle('despues', k > s);
    });
  }
  function manoEn(el, deUna) {
    const a = caja(marco);
    const b = caja(el);
    if (deUna) mano.style.transition = 'opacity 200ms';
    mano.style.transform = `translate(${b.left - a.left + b.width / 2 - 12}px,${b.top - a.top + b.height * 0.55}px)`;
    if (deUna) { caja(mano); mano.style.transition = ''; }
  }
  async function toca(yo, el) {
    mano.style.opacity = 1; manoEn(el); await pausa(yo, 700);
    mano.classList.add('baja'); el.classList.add('tocado'); await pausa(yo, 170);
    mano.classList.remove('baja'); el.classList.remove('tocado'); await pausa(yo, 140);
  }
  function suelta() { mano.style.opacity = 0; mano.classList.remove('baja'); }
  async function escribe(yo, campo, texto, total, alPaso) {
    m(campo).classList.add('escribiendo');
    for (let k = 1; k <= texto.length; k++) {
      letraDe(campo).textContent = texto.slice(0, k);
      if (alPaso) alPaso(texto.slice(0, k));
      await pausa(yo, total / texto.length);
    }
    m(campo).classList.remove('escribiendo');
  }

  const vistas = {}; // lo ya visto no se repite solo: al volver está quieto, con su «Ver otra vez»
  function montaPanel(i) {
    Array.from(controles[i].querySelectorAll('.visto')).forEach(v => v.classList.remove('si'));
    CAMPOS[i].forEach(c => { letraDe(c).textContent = ''; });
    if (i === 3) m('opcion').classList.remove('puesta');
    sub(i, 0);
  }
  function limpia() {
    suelta();
    Array.from(marco.querySelectorAll('.tocado,.escribiendo')).forEach(e => e.classList.remove('tocado', 'escribiendo'));
    Array.from(marco.querySelectorAll('.vuela')).forEach(v => v.remove());
    m('galeria').classList.remove('arriba');
    m('laFoto').classList.remove('elegida');
    enTarjeta('Elena Rojas');
  }
  function monta(i) { limpia(); marco.classList.remove('en-reposo'); montaPanel(i); llena(hoja, ANTES[i]); }
  function reposo(i) { // cómo queda: es lo que se lee con calma
    limpia();
    marco.classList.add('en-reposo');
    CAMPOS[i].forEach(c => { letraDe(c).textContent = EJEMPLO[c]; });
    if (i === 3) m('opcion').classList.add('puesta');
    sub(i, i > 1 ? 1 : 0);
    llena(hoja, DESPUES[i]);
    m('v' + (i + 1)).classList.add('si');
  }

  /* Lo elegido viaja hasta la tarjeta: se ve de dónde salió y a dónde llegó. */
  function vuela(desde, hasta, k, dentro, ms, ancho, alto) {
    const a = caja(marco);
    const v = document.createElement('div');
    v.className = 'vuela';
    if (ancho) { v.style.width = ancho + 'px'; v.style.height = alto + 'px'; }
    v.append(dentro);
    marco.append(v);
    if (v.animate) v.animate([
      { transform: `translate(${desde.left - a.left}px,${desde.top - a.top}px) scale(${k})` },
      { transform: `translate(${hasta.left - a.left}px,${hasta.top - a.top}px)` }
    ], { duration: ms, easing: 'cubic-bezier(0.77,0,0.175,1)', fill: 'forwards' });
    return v;
  }
  function volarFoto() {
    const d = caja(m('laFoto'));
    const h = caja(hoja.querySelector('.circulo'));
    const dibujo = m('laFoto').cloneNode(true);
    dibujo.removeAttribute('data-m');
    dibujo.setAttribute('class', '');
    const v = vuela(d, h, d.width / h.width, dibujo, 560, h.width, h.height);
    setTimeout(() => v.remove(), 980);
  }
  function volarFechas() {
    const f = caja(hoja.querySelector('.r-fechas i'));
    [['nacio', f.left], ['fallecio', f.right]].forEach((par, n) => {
      const d = caja(letraDe(par[0]));
      const v = vuela(d, { left: n ? par[1] - d.width : par[1], top: f.top }, 1, document.createTextNode(EJEMPLO[par[0]]), 520);
      v.classList.add('letra');
      setTimeout(() => v.remove(), 560);
    });
  }

  const demos = [
    async yo => {
      enTarjeta(''); llena(hoja, ['nombre']);
      await escribe(yo, 'nombre', EJEMPLO.nombre, 620, enTarjeta); await pausa(yo, 180);
      await escribe(yo, 'apellido', EJEMPLO.apellido, 620, t => enTarjeta(`${EJEMPLO.nombre} ${t}`));
      await pausa(yo, 320); m('v1').classList.add('si'); await pausa(yo, 600);
    },
    async yo => {
      await escribe(yo, 'nacio', EJEMPLO.nacio, 420); await pausa(yo, 140);
      await escribe(yo, 'fallecio', EJEMPLO.fallecio, 420); await pausa(yo, 260);
      volarFechas(); await pausa(yo, 520);
      llena(hoja, DESPUES[1]); m('v2').classList.add('si'); await pausa(yo, 600);
    },
    async yo => {
      await toca(yo, m('elegir')); mano.style.opacity = 0; m('galeria').classList.add('arriba'); await pausa(yo, 620);
      await toca(yo, m('laFoto')); m('laFoto').classList.add('elegida'); suelta(); await pausa(yo, 260);
      volarFoto(); m('galeria').classList.remove('arriba'); sub(2, 1); await pausa(yo, 560);
      llena(hoja, DESPUES[2]); m('v3').classList.add('si'); await pausa(yo, 260);
    },
    async yo => {
      await toca(yo, m('opcion')); m('opcion').classList.add('puesta'); llena(hoja, ANTES[3].concat('palabras'));
      await pausa(yo, 240); suelta(); await pausa(yo, 260);
      sub(3, 1); await pausa(yo, 320); await escribe(yo, 'historia', EJEMPLO.historia, 900); await pausa(yo, 120);
      llena(hoja, DESPUES[3]); await pausa(yo, 420); m('v4').classList.add('si'); await pausa(yo, 260);
    },
    async yo => {
      await toca(yo, m('publicar')); suelta(); llena(hoja, DESPUES[4]); await pausa(yo, 700);
      sub(4, 1); await pausa(yo, 260); m('v5').classList.add('si'); await pausa(yo, 700);
    }
  ];

  function queda(i) {
    reposo(i);
    vistas[i] = true;
    $('btnOtra').classList.toggle('si', !Tarjeta.menosMovimiento());
    Tarjeta.mideFijas();
  }
  async function reproducir(i) {
    const yo = ++ficha;
    if (Tarjeta.menosMovimiento()) return queda(i);
    $('btnOtra').classList.remove('si');
    monta(i);
    try { manoEn(marco, true); await pausa(yo, 420); await demos[i](yo); queda(i); }
    catch (e) { if (e !== CORTADA) throw e; }
  }

  /* ---------- Avanzar y retroceder: dedo, botones y teclado mueven la misma posición ---------- */
  let abierta = false;
  let escena = 0;
  let x = 0;       // de 0 a 4
  let vel = 0;     // en escenas por segundo
  let cuadro = 0;
  let turno = 0;
  let modo = {};

  function pinta(v) {
    x = v;
    textos.forEach((t, i) => {
      const d = i - v;
      t.style.visibility = Math.abs(d) < 1 ? 'visible' : 'hidden';
      t.style.transform = `translate3d(${d * 100}%,0,0)`;
      t.style.opacity = Math.max(0, 1 - Math.abs(d) * 1.5);
    });
    controles.forEach((c, i) => {
      const d = i - v;
      c.style.visibility = Math.abs(d) < 1 ? 'visible' : 'hidden';
      c.style.transform = `translate3d(${d * 100}%,0,0)`;
    });
  }
  /* Resorte sin rebote, con su fórmula exacta: se puede agarrar en cualquier punto y sigue con la velocidad que traía. */
  function lleva(destino, v0) {
    cancelAnimationFrame(cuadro);
    const w = 2 * Math.PI / 0.36;
    const a = x - destino;
    const b = v0 + w * a;
    const t0 = performance.now();
    const paso = ahora => {
      const t = Math.max(0, ahora - t0) / 1000;
      const e = Math.exp(-w * t);
      const d = (a + b * t) * e;
      vel = (b - w * (a + b * t)) * e;
      if (Math.abs(d) < 0.002 && Math.abs(vel) < 0.02) { vel = 0; pinta(destino); return; }
      pinta(destino + d);
      cuadro = requestAnimationFrame(paso);
    };
    cuadro = requestAnimationFrame(paso);
  }

  function rotulos(anuncia) {
    const titulo = textos[escena].firstElementChild.textContent;
    $('dondeGuia').textContent = `Así se hace, ${escena + 1} de 5`;
    document.title = `${titulo}. ${escena + 1} de 5`;
    Array.from($('puntosGuia').children).forEach((t, i) => { t.classList.toggle('hecho', i <= escena); t.classList.toggle('este', i === escena); });
    $('btnSiguiente').textContent = escena < 4 ? 'Siguiente' : modo.ultimo;
    $('btnSaltar').textContent = modo.saltar || '';
    $('btnSaltar').hidden = !modo.saltar;
    textos.forEach((t, i) => t.setAttribute('aria-hidden', i !== escena));
    if (anuncia) $('anuncioGuia').textContent = `${escena + 1} de 5. ${titulo}. ${textos[escena].lastElementChild.textContent}`;
  }

  /* Mueve la guía a una escena. `v` es la velocidad que traía el dedo; `seco`, sin viaje. */
  async function irA(n, opciones) {
    const o = opciones || {};
    const yo = ++turno;
    if (n !== escena) {
      const sale = escena;
      ficha++;
      escena = n;
      if (!vistas[sale]) setTimeout(() => { if (escena !== sale) montaPanel(sale); }, 400);
      if (vistas[n]) queda(n); else { monta(n); $('btnOtra').classList.remove('si'); }
    }
    rotulos(true);
    if (o.seco || Tarjeta.menosMovimiento()) {
      cancelAnimationFrame(cuadro); vel = 0; pinta(n);
      Tarjeta.funde(textos[n]); Tarjeta.funde(controles[n]);
    } else {
      lleva(n, o.v === undefined ? vel : o.v);
      await espera(300);
    }
    if (yo === turno && abierta && !vistas[n]) reproducir(n);
  }
  /* Primero se mueve la escena y después se anota en el historial: el dedo no espera al navegador. */
  function escenaA(n, opciones) {
    n = Math.max(0, Math.min(4, n));
    const venia = escena;
    irA(n, opciones);
    if (n !== venia && modo.alIr) modo.alIr(n + 1, n < venia);
  }

  $('btnSiguiente').onclick = () => (escena < 4 ? escenaA(escena + 1, { seco: Tarjeta.porTeclado() }) : modo.alSalir('ultimo'));
  $('btnAtras').onclick = () => (escena > 0 ? escenaA(escena - 1, { seco: Tarjeta.porTeclado() }) : modo.alAtras());
  $('btnOtra').onclick = () => reproducir(escena);
  $('btnSaltar').onclick = () => modo.alSalir('saltar');
  addEventListener('keydown', e => {
    if (!abierta || Ventana.hay) return;
    if (e.key === 'ArrowRight' && escena < 4) escenaA(escena + 1, { seco: true });
    if (e.key === 'ArrowLeft' && escena > 0) escenaA(escena - 1, { seco: true });
  });

  /* El dedo manda: la escena va pegada a él desde los 10 px, y al soltar decide a dónde iba, no dónde quedó. */
  let dedo = null;
  G.addEventListener('pointerdown', e => {
    if (dedo || (e.pointerType === 'mouse' && e.button) || e.target.closest('button')) return;
    dedo = { id: e.pointerId, inicio: e.clientX, x0: e.clientX, y0: e.clientY, base: x, eje: null, huella: [[e.timeStamp, e.clientX]], viajaba: Math.abs(x - escena) > 0.004 };
    if (dedo.viajaba) { cancelAnimationFrame(cuadro); turno++; } // apoyar el dedo la detiene en el acto
  });
  G.addEventListener('pointermove', e => {
    if (!dedo || e.pointerId !== dedo.id) return;
    const dx = e.clientX - dedo.x0;
    const dy = e.clientY - dedo.y0;
    if (!dedo.eje) {
      if (Math.sqrt(dx * dx + dy * dy) < 10) return;
      dedo.eje = Math.abs(dx) > Math.abs(dy) ? 'x' : 'y';
      if (dedo.eje === 'x') {
        cancelAnimationFrame(cuadro);
        dedo.base = x; dedo.x0 = e.clientX;
        ficha++; turno++; suelta();
        try { G.setPointerCapture(e.pointerId); } catch (_) { /* el dedo ya se levantó */ }
      }
    }
    if (dedo.eje !== 'x') return;
    dedo.huella.push([e.timeStamp, e.clientX]);
    dedo.huella = dedo.huella.filter(h => e.timeStamp - h[0] < 90);
    if (Tarjeta.menosMovimiento()) return;
    const p = dedo.base - (e.clientX - dedo.x0) / textos[0].offsetWidth;
    const goma = o => (o * 0.55) / (1 + 0.55 * o); // en los extremos cede cada vez menos: se entiende que ahí termina
    pinta(p < 0 ? -goma(-p) : p > 4 ? 4 + goma(p - 4) : p);
  });
  function sueltaDedo(e) {
    if (!dedo || e.pointerId !== dedo.id) return;
    const d = dedo;
    dedo = null;
    if (!d.eje && d.viajaba) return irA(escena, { v: 0 });
    /* Tocar el dibujo nunca se siente muerto: si andaba, muestra el final; si ya acabó, vuelve a empezar. */
    if (!d.eje && e.type === 'pointerup' && marco.contains(e.target)) {
      if (marco.classList.contains('en-reposo')) return reproducir(escena);
      ficha++;
      return queda(escena);
    }
    if (d.eje !== 'x') return;
    const ancho = textos[0].offsetWidth;
    const primero = d.huella[0];
    const ultimo = d.huella[d.huella.length - 1];
    const pxms = e.type === 'pointercancel' || ultimo[0] === primero[0] ? 0 : -(ultimo[1] - primero[1]) / (ultimo[0] - primero[0]);
    const total = -(ultimo[1] - d.inicio) / ancho;
    /* Basta un tercio del ancho o un gesto con intención: hay manos lentas y manos que tiemblan. */
    const lado = e.type === 'pointercancel' ? 0 : Math.abs(pxms) > 0.2 ? Math.sign(pxms) : Math.abs(total) > 0.3 ? Math.sign(total) : 0;
    escenaA(escena + lado, { v: pxms * 1000 / ancho });
  }
  G.addEventListener('pointerup', sueltaDedo);
  G.addEventListener('pointercancel', sueltaDedo);

  /* opciones: {saltar, ultimo, alIr(n, atras), alSalir('saltar'|'ultimo'), alAtras(), desde: caja del origen, volviendo} */
  function abre(n, opciones) {
    modo = opciones;
    if (abierta) { if (n - 1 !== escena) irA(n - 1, { seco: Tarjeta.porTeclado() }); else rotulos(false); return; }
    abierta = true;
    if (!opciones.volviendo) Object.keys(vistas).forEach(k => { delete vistas[k]; });
    escena = n - 1;
    controles.forEach((c, i) => montaPanel(i));
    cancelAnimationFrame(cuadro);
    vel = 0;
    pinta(escena);
    rotulos(false);
    if (vistas[escena] || Tarjeta.menosMovimiento()) return queda(escena);
    monta(escena);
    $('btnOtra').classList.remove('si');
    crece(opciones.desde, marco, 420);
    const yo = turno;
    setTimeout(() => { if (abierta && yo === turno) reproducir(escena); }, opciones.desde ? 380 : 120);
    Tarjeta.mideFijas();
  }
  function cierra() { abierta = false; ficha++; turno++; dedo = null; cancelAnimationFrame(cuadro); suelta(); }

  global.Guia = { abre, cierra, escena: () => escena + 1, titulo: () => textos[escena].firstElementChild, marco };
})(window);
