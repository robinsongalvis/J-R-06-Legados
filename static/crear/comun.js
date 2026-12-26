/* Lo pequeño que comparten la portada, el asistente, «Ya tengo un homenaje» y el homenaje.
   Va antes de foto.js. Cómo se usa cada cosa: LEEME.md. */
(function (global) {
  'use strict';

  const raiz = document.documentElement;
  const mide = consulta => !!(global.matchMedia && global.matchMedia(consulta).matches);
  const espera = ms => new Promise(listo => setTimeout(listo, ms));

  /* ---------- La palabra {aparato} ---------- */

  const Aparato = {
    get esComputador() { return mide('(pointer: fine)'); },
    get esTactil() { return !Aparato.esComputador; },
    get esTableta() { return Aparato.esTactil && Math.min(screen.width, screen.height) >= 600; },
    get palabra() { return Aparato.esComputador ? 'computador' : Aparato.esTableta ? 'tableta' : 'celular'; },
    get este() { return Aparato.segun('este ', 'esta ') + Aparato.palabra; },
    get tu() { return 'tu ' + Aparato.palabra; },
    get el() { return Aparato.segun('el ', 'la ') + Aparato.palabra; },
    get del() { return Aparato.segun('del ', 'de la ') + Aparato.palabra; },
    /* Aparato.segun('mío', 'mía'): las palabras de al lado cambian con «tableta». */
    segun: (elCual, laCual) => Aparato.esTableta ? laCual : elCual,
    /* Arregla un texto de la lista o del servidor: «este {aparato}» y «este aparato» quedan con la palabra que es. */
    dice: texto => String(texto || '')
      .replace(/\b(este|del|el|tu) (?:\{aparato\}|aparato\b)/gi, (todo, junto) => {
        const forma = Aparato[junto.toLowerCase()];
        return junto.charAt(0) === junto.charAt(0).toUpperCase() ? forma.charAt(0).toUpperCase() + forma.slice(1) : forma;
      })
      .replace(/\{aparato\}/g, () => Aparato.palabra)
  };

  /* ---------- Pedirle algo al servidor ---------- */

  const NO_SE_GUARDO = 'No alcanzó a guardarse. Inténtalo otra vez.';
  const SIN_SENAL = 'No hay señal. Inténtalo en un momento: no se borró lo que escribiste.';
  const ESPERA_MAYOR = 120000;                       // si pide esperar más que esto, se dice; no se deja a nadie mirando

  function errorDe(codigo, texto, extra) {
    return Object.assign(new Error(texto), { codigo: codigo, texto: texto }, extra);
  }

  /* Milisegundos que pide el servidor. -1 si no pide nada. */
  function pausaDe(respuesta) {
    const v = respuesta.headers.get('Retry-After');
    if (v === null || v === '') return -1;
    const ms = /^\d+$/.test(v.trim()) ? Number(v) * 1000 : Date.parse(v) - Date.now();
    return isNaN(ms) ? -1 : Math.max(500, ms);
  }

  /* Un solo intento. Si no hubo respuesta, el código es 0. */
  async function intenta(ruta, op) {
    const control = global.AbortController ? new AbortController() : null;
    const corta = () => control && control.abort();
    const reloj = setTimeout(corta, op.limite || 30000);
    const lenta = op.alLento ? setTimeout(op.alLento, 8000) : 0;
    if (op.corta) { if (op.corta.aborted) corta(); else op.corta.addEventListener('abort', corta); }
    const pide = { method: op.metodo || 'GET', credentials: 'same-origin', cache: 'no-store', headers: Object.assign({ Accept: 'application/json' }, op.encabezados) };
    if (control) pide.signal = control.signal;
    if (op.formulario) pide.body = op.formulario;
    else if (op.datos !== undefined) { pide.body = JSON.stringify(op.datos); pide.headers['Content-Type'] = 'application/json'; }
    try {
      const r = await fetch(ruta, pide);
      const crudo = await r.text();
      let datos = null;
      try { datos = JSON.parse(crudo); } catch (e) { datos = null; }
      return { codigo: r.status, bien: r.ok && datos !== null, datos: datos, homenaje: r.headers.get('X-Homenaje') || '', pausa: r.ok ? -1 : pausaDe(r) };
    } catch (e) {
      if (op.corta && op.corta.aborted) throw errorDe(-1, '', { cortada: true });
      throw errorDe(0, SIN_SENAL);
    } finally {
      clearTimeout(reloj); clearTimeout(lenta);
      if (op.corta) op.corta.removeEventListener('abort', corta);
    }
  }

  /* Contesta {codigo, datos, homenaje}, o falla con un error que trae .codigo (0 = sin señal), .texto y .homenaje.
     Mientras el servidor pida esperar (Retry-After), espera y repite en silencio. */
  async function pide(ruta, opciones) {
    const op = opciones || {};
    let yaAviso = false;
    const una = Object.assign({}, op, { alLento: op.alLento && (() => { if (!yaAviso) { yaAviso = true; op.alLento(); } }) });
    for (let vez = 1; ; vez++) {
      const r = await intenta(ruta, una);
      if (r.bien) return { codigo: r.codigo, datos: r.datos, homenaje: r.homenaje };
      if (op.repite !== false && r.pausa >= 0 && r.pausa <= ESPERA_MAYOR && vez < 12) { await espera(r.pausa); continue; }
      const detalle = r.datos && typeof r.datos.detail === 'string' ? r.datos.detail : '';
      throw errorDe(r.codigo, Aparato.dice(detalle || NO_SE_GUARDO), { homenaje: r.homenaje, pausa: r.pausa, datos: r.datos });
    }
  }

  /* La clave de la familia se iguala antes de mandarla: «Rosa Blanca 48» y «rosablanca48» son la misma.
     En los memoriales de antes NO se usa: ahí va tal como la escribieron. */
  const clave = texto => String(texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, '');

  /* ---------- Armar pedazos de página, siempre con textContent ---------- */

  /* nodo('p.nota', 'texto') · nodo('button.btn', {type: 'button', onclick: fn}, [hijo, 'texto']) */
  function nodo(que, atributos, dentro) {
    if (typeof atributos === 'string' || Array.isArray(atributos) || atributos instanceof Node) { dentro = atributos; atributos = null; }
    const partes = que.split('.'), n = document.createElement(partes[0]);
    if (partes.length > 1) n.className = partes.slice(1).join(' ');
    Object.keys(atributos || {}).forEach(k => {
      if (k.slice(0, 2) === 'on') n.addEventListener(k.slice(2), atributos[k]);
      else if (atributos[k] === true) n.setAttribute(k, '');
      else if (atributos[k] !== false && atributos[k] !== null && atributos[k] !== undefined) n.setAttribute(k, atributos[k]);
    });
    [].concat(dentro === undefined || dentro === null ? [] : dentro).forEach(h => n.appendChild(h instanceof Node ? h : document.createTextNode(String(h))));
    return n;
  }
  const boton = (texto, clases, alTocar) => nodo('button.btn' + (clases ? '.' + clases.split(' ').join('.') : ''), { type: 'button', onclick: alTocar || null }, texto);

  function equis() {
    const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
    p.setAttribute('d', 'M6 6l12 12M18 6 6 18'); p.setAttribute('fill', 'none'); p.setAttribute('stroke', 'currentColor');
    p.setAttribute('stroke-width', '1.8'); p.setAttribute('stroke-linecap', 'round');
    s.appendChild(p);
    return s;
  }

  /* ---------- Ventanas ---------- */

  const abiertas = [];
  let cerrando = null, yaVolvio = null;              // mientras el navegador da el paso atrás
  const ENFOCABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type="hidden"]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
  const seVe = n => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden';
  const enfoca = n => { if (n && n.focus) { try { n.focus({ preventScroll: true }); } catch (e) { n.focus(); } } };

  function quita(v) {
    const i = abiertas.indexOf(v);
    if (i < 0) return;
    abiertas.splice(i, 1);
    v.velo.classList.remove('abierto');
    v.velo.removeAttribute('data-abierta');
    if (!abiertas.length) { raiz.classList.remove('con-ventana'); document.body.style.paddingRight = v.relleno; }
    if (v.desechable) setTimeout(() => v.velo.parentNode && v.velo.parentNode.remove(), 400);
    // Vuelve al botón que la abrió. Si ya no está, quien la abrió decide en alCerrar.
    if (v.antes && document.contains(v.antes)) enfoca(v.antes);
    if (v.alCerrar) v.alCerrar(v.valor);
    v.listo(v.valor);
  }

  const Ventana = {
    /* velo: el <div class="velo"> con su .panel dentro. Queda en el historial, para que el botón de atrás la cierre.
       Contesta al cerrarse, con lo que se le pase a Ventana.cierra(valor), o null. */
    abre: async function (velo, opciones) {
      if (cerrando) await cerrando;
      const op = opciones || {}, panel = velo.querySelector('.panel') || velo.firstElementChild;
      const ya = abiertas.find(x => x.velo === velo);
      if (ya) return ya.cerrada;
      const titulo = velo.querySelector('h1,h2,h3');
      const v = { velo: velo, panel: panel, antes: op.antes || document.activeElement, alCerrar: op.alCerrar, desechable: op.desechable, valor: null, relleno: document.body.style.paddingRight };
      v.cerrada = new Promise(listo => { v.listo = listo; });
      panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'true');
      if (titulo) {
        if (!titulo.id) titulo.id = 'v-' + Math.random().toString(36).slice(2, 8);
        panel.setAttribute('aria-labelledby', titulo.id); titulo.tabIndex = -1;
      }
      if (!abiertas.length) {
        const barra = global.innerWidth - raiz.clientWidth;      // en computador, la barra que desaparece correría la página
        if (barra > 0) document.body.style.paddingRight = barra + 'px';
        raiz.classList.add('con-ventana');
      }
      abiertas.push(v);
      velo.setAttribute('data-abierta', '');
      panel.scrollTop = 0;
      velo.getBoundingClientRect();                  // sin esto, la que se acaba de crear aparece sin entrar
      velo.classList.add('abierto');
      try { history.pushState(Object.assign({}, history.state, { ventana: abiertas.length }), ''); v.enHistorial = true; } catch (e) { v.enHistorial = false; }
      enfoca(op.foco || titulo || panel);
      return v.cerrada;
    },

    /* Cierra la de encima. Contesta cuando ya se puede cambiar de página o abrir otra. */
    cierra: function (valor) {
      const v = abiertas[abiertas.length - 1];
      if (!v) return cerrando || Promise.resolve();  // la ventana ya no se ve, pero al navegador le puede faltar dar el paso atrás
      if (cerrando) return cerrando;
      v.valor = valor === undefined ? null : valor;
      if (!v.enHistorial) { quita(v); return Promise.resolve(); }
      // Se quita ya, sin esperar al navegador: a veces el paso atrás tarda. El historial se pone al día por su cuenta.
      cerrando = new Promise(listo => {
        const reloj = setTimeout(() => yaVolvio(), 700);
        yaVolvio = () => { clearTimeout(reloj); cerrando = null; listo(); };
        history.back();
      });
      quita(v);
      return cerrando;
    },

    get hay() { return abiertas.length > 0; },

    /* Una ventana hecha al momento. hijos: nodos o textos. Contesta lo que se le pase a Ventana.cierra(valor). */
    muestra: function (titulo, hijos, opciones) {
      const op = opciones || {};
      const panel = nodo('div.panel' + (op.clase ? '.' + op.clase.split(' ').join('.') : ''), [
        nodo('div.cierra-caja', nodo('button.cierra', { type: 'button', 'aria-label': 'Cerrar', onclick: () => Ventana.cierra() }, equis())),
        nodo('h2', titulo)
      ].concat(hijos || []));
      const velo = nodo('div.velo', panel);
      document.body.appendChild(nodo('div.crear.solo-ventana', velo));
      return Ventana.abre(velo, Object.assign({ desechable: true }, op));
    },

    /* pregunta('¿Quitar esta foto?', 'No se puede recuperar.', [{texto: 'No, dejarla', valor: false, clase: 'btn-gold'}, {texto: 'Sí, quitarla', valor: true, clase: 'btn-texto'}])
       Contesta el valor del botón, o null si la cerraron sin escoger. */
    pregunta: function (titulo, texto, botones, opciones) {
      const hijos = texto ? [nodo('p', texto)] : [];
      (botones || []).forEach(b => hijos.push(boton(b.texto, b.clase || 'btn-secondary', () => Ventana.cierra(b.valor))));
      return Ventana.muestra(titulo, hijos, opciones);
    }
  };

  // Va en la captura y de primero, para que el asistente no crea que ese «atrás» era para cambiar de pregunta.
  global.addEventListener('popstate', e => {
    if (cerrando) { e.stopImmediatePropagation(); yaVolvio(); return; }
    if (!abiertas.length) return;
    e.stopImmediatePropagation();
    quita(abiertas[abiertas.length - 1]);
  }, true);

  document.addEventListener('keydown', e => {
    const v = abiertas[abiertas.length - 1];
    if (!v) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); Ventana.cierra(); return; }
    if (e.key !== 'Tab') return;
    const lista = [].filter.call(v.panel.querySelectorAll(ENFOCABLE), seVe);
    if (!lista.length) { e.preventDefault(); return; }
    const aqui = lista.indexOf(document.activeElement), ultimo = lista.length - 1;
    if (e.shiftKey ? aqui <= 0 : aqui === ultimo || !v.panel.contains(document.activeElement)) { e.preventDefault(); lista[e.shiftKey ? ultimo : 0].focus(); }
  }, true);

  // Con la ventana ya deslizada, la X necesita fondo: si no, tapa lo que pasa por debajo.
  document.addEventListener('scroll', e => {
    const p = e.target, titulo = p.classList && p.classList.contains('panel') && p.querySelector('h2');
    if (titulo) p.classList.toggle('bajada', p.scrollTop > Math.max(8, titulo.offsetHeight - 30));      // un título de dos renglones se alcanza a leer
  }, { capture: true, passive: true });

  // Solo cierra si el dedo bajó y subió afuera: señalar texto y soltar por fuera no la cierra.
  let bajoAfuera = null;
  document.addEventListener('pointerdown', e => { bajoAfuera = e.target; }, true);
  document.addEventListener('click', e => {
    const v = abiertas[abiertas.length - 1];
    if (v && e.target === v.velo && bajoAfuera === v.velo) Ventana.cierra();
  });

  /* ---------- Enviar y copiar ---------- */

  function senala(n) {
    try {
      if (n.select) { n.focus(); n.select(); n.setSelectionRange(0, n.value.length); return; }
      const s = global.getSelection(), r = document.createRange();
      r.selectNodeContents(n); s.removeAllRanges(); s.addRange(r);
    } catch (e) { /* sin señalar también se puede copiar a mano */ }
  }

  async function copia(texto) {
    try { await navigator.clipboard.writeText(texto); return true; } catch (e) { /* Safari viejo, o una página sin https */ }
    const antes = document.activeElement, t = nodo('textarea', { readonly: true, 'aria-hidden': 'true', tabindex: '-1', style: 'position:fixed;left:0;top:0;opacity:0;font-size:16px' });
    // Dentro de la ventana, porque fuera de ella el foco no puede ir.
    const sitio = abiertas.length ? abiertas[abiertas.length - 1].panel : document.body;
    t.value = texto; sitio.appendChild(t); senala(t);
    let salio = false;
    try { salio = document.execCommand('copy'); } catch (e) { salio = false; }
    t.remove(); enfoca(antes);
    return salio;
  }

  /* Copia y contesta el texto que hay que mostrar. Si el navegador no deja, señala «aLaVista» para copiarlo a mano. */
  async function copiaYDice(texto, aLaVista, esEnlace) {
    if (await copia(texto)) return esEnlace ? 'Enlace copiado. Ya puedes pegarlo en un mensaje.' : 'Mensaje copiado. Ya puedes pegarlo.';
    if (aLaVista) senala(aLaVista);
    return Aparato.esComputador ? 'El texto ya está señalado. Cópialo con el teclado.' : 'Mantén el dedo sobre el texto y escoge Copiar.';
  }

  const mensajeHomenaje = (nombreCompleto, enlace) => 'Este es el homenaje a ' + nombreCompleto + '. Puedes ver sus fotos y dejarle un mensaje: ' + enlace;
  const mensajePrivado = (nombre, enlace, suClave) => ['PRIVADO. Quien abra esto puede cambiar el homenaje de ' + nombre + '. No lo reenvíes.']
    .concat(suClave ? ['Clave de la familia: ' + suClave] : [], enlace).join('\n');

  /* Abre la hoja de compartir del aparato; si no hay, una ventana con el mensaje a la vista.
     «publico» es solo para el enlace que puede ver todo el mundo: lo privado nunca va dentro de la dirección de otro sitio.
     Contesta 'enviado', 'cerrado' (no se dice nada) o 'ventana'. */
  async function enviar(mensaje, opciones) {
    const op = opciones || {};
    if (navigator.share) {
      try { await navigator.share({ text: mensaje }); return 'enviado'; } catch (e) { if (e && e.name === 'AbortError') return 'cerrado'; }
    }
    const texto = nodo('p.mensaje', mensaje), estado = nodo('p.estado', { role: 'status' });
    const hijos = [texto, boton('Copiar el mensaje', 'btn-gold', async () => { estado.textContent = await copiaYDice(mensaje, texto); }), estado];
    if (op.publico) hijos.splice(2, 0, nodo('a.btn.btn-secondary', { href: 'https://wa.me/?text=' + encodeURIComponent(mensaje), target: '_blank', rel: 'noopener' }, 'Abrir WhatsApp'));
    else hijos.push(nodo('p.nota', 'Este mensaje es solo para quien va a cambiarlo.'));
    await Ventana.muestra(op.titulo || (document.activeElement && document.activeElement.textContent.trim()) || 'Enviar', hijos, op);
    return 'ventana';
  }

  /* ---------- Errores junto a su campo ---------- */

  const describe = (campo, id, poner) => {
    const ids = (campo.getAttribute('aria-describedby') || '').split(/\s+/).filter(x => x && x !== id);
    if (poner) ids.push(id);
    if (ids.length) campo.setAttribute('aria-describedby', ids.join(' ')); else campo.removeAttribute('aria-describedby');
  };

  /* caja: el <div class="error" role="alert"> de ese campo. botones: nodos que van debajo del texto («Sí, 1948»). */
  function falla(campo, caja, texto, botones) {
    if (!texto) return calla(campo, caja);
    if (!caja.id) caja.id = 'e-' + Math.random().toString(36).slice(2, 8);
    caja.setAttribute('role', 'alert');
    caja.textContent = '';
    caja.appendChild(nodo('span', Aparato.dice(texto)));
    [].concat(botones || []).forEach(b => caja.appendChild(b));
    if (campo) { campo.setAttribute('aria-invalid', 'true'); describe(campo, caja.id, true); campo.focus(); }
  }
  function calla(campo, caja) {
    if (caja) caja.textContent = '';
    if (campo) { campo.removeAttribute('aria-invalid'); if (caja && caja.id) describe(campo, caja.id, false); }
  }

  /* «Sobran 3 letras.», o vacío si cabe. */
  const sobran = (texto, tope) => {
    const n = Array.from(String(texto || '')).length - tope;
    return !tope || n <= 0 ? '' : n === 1 ? 'Sobra 1 letra.' : 'Sobran ' + n + ' letras.';
  };

  /* ---------- Letra grande y teclado ---------- */

  // Con la letra al doble, dos botones no caben uno al lado del otro: comun.css los pone uno debajo del otro.
  function mideLetra() {
    const rem = parseFloat(getComputedStyle(raiz).fontSize) || 16;
    raiz.classList.toggle('letra-grande', raiz.clientWidth / rem < 17.5);
  }
  // Lo que tapa el teclado del celular, en --teclado: con eso el botón pegado abajo (.fija) queda encima de él.
  function mideTeclado() {
    const v = global.visualViewport;
    if (v) raiz.style.setProperty('--teclado', (v.scale > 1.05 ? 0 : Math.max(0, Math.round(global.innerHeight - v.height - v.offsetTop))) + 'px');
  }
  mideLetra();
  global.addEventListener('resize', mideLetra);
  if (global.visualViewport) ['resize', 'scroll'].forEach(q => global.visualViewport.addEventListener(q, mideTeclado));

  global.Aparato = Aparato;
  global.Ventana = Ventana;
  global.Comun = {
    pide: pide, clave: clave, nodo: nodo, boton: boton, enviar: enviar, copia: copia, copiaYDice: copiaYDice, senala: senala,
    mensajeHomenaje: mensajeHomenaje, mensajePrivado: mensajePrivado, falla: falla, calla: calla, sobran: sobran, mideLetra: mideLetra,
    SIN_SENAL: SIN_SENAL, NO_SE_GUARDO: NO_SE_GUARDO
  };
})(window);
