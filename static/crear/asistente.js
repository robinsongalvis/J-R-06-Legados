/* El motor: abre y cierra la guía y el asistente, lleva el historial, monta cada pregunta y dice en qué va lo guardado.
   Las preguntas están en preguntas.js y las ventanas en ventanas.js. Va de último: al cargar, Crear queda listo. */
(function (global) {
  'use strict';

  const n = Comun.nodo, boton = Comun.boton, raiz = document.documentElement, caja = Tarjeta.caja;
  const crear = document.getElementById('crear'), $ = q => crear.querySelector('[data-crear="' + q + '"]');
  const hoja = $('hojaMia'), cajon = $('cajon'), preguntas = $('preguntas'), lineaEstado = $('estado'), publi = $('publicado'), una = $('unaCosa'), asis = $('asistente');
  const FASES = ['guia', 'asistente', 'publicado', 'unaCosa'];
  const CURVA_PANEL = 'cubic-bezier(0.32,0.72,0,1)', CURVA_MUEVE = 'cubic-bezier(0.77,0,0.175,1)';
  const TRAMO = { nombre: 1, nacio: 2, fallecio: 2, foto: 3, 'mas-fotos': 3, frase: 4, historia: 4, clave: 5, responsable: 5, plan: 5, publicar: 5 };
  const NO_ABRIO = 'No alcanzó a abrir. Revisa la señal y toca otra vez.';
  const DE_GRUPO = { nombre: 'nombre', fechas: 'nacio', frase: 'frase', historia: 'historia', recuerdo: 'historia', responsable: 'responsable', plan: 'plan', clave: 'clave' };
  const computador = () => innerWidth >= 900 && innerHeight >= 560;
  const conFoto = r => !!(r.hayFoto || r.foto);

  /* ---------- Abrir y cerrar ---------- */

  let fase = '', origen = null, tituloDePagina = document.title, alturaDePagina = 0;

  function abreFase(cual) {
    if (!fase) {
      tituloDePagina = document.title; alturaDePagina = global.scrollY;
      raiz.classList.add('con-crear'); crear.hidden = false;
      try { if (typeof detenerParticulas === 'function') detenerParticulas(); } catch (e) { /* la portada puede no tenerlas */ }
    }
    if (cual !== 'guia') Guia.cierra();
    FASES.forEach(f => { $(f).hidden = f !== cual; });
    if (cual !== 'unaCosa') una.textContent = '';
    crear.classList.toggle('en-guia', cual === 'guia'); crear.classList.toggle('en-publicado', cual === 'publicado');
    fase = cual;
    scrollTo(0, 0);
  }
  /* Deja la portada como estaba, con el foco en el botón que se tocó. */
  function cierraCrear() {
    if (!fase) return;
    sueltaPantalla(); Guia.cierra();
    fase = ''; reg = ''; vigentes = [];
    crear.hidden = true; raiz.classList.remove('con-crear');
    FASES.forEach(f => { $(f).hidden = true; }); una.textContent = ''; preguntas.textContent = '';
    document.title = tituloDePagina;
    scrollTo(0, alturaDePagina);
    try { if (typeof arrancarParticulas === 'function') arrancarParticulas(); } catch (e) { /* igual que arriba */ }
    if (origen && origen.isConnected) origen.focus({ preventScroll: true });
    Crear._avisa({ que: 'cerrado' });
  }

  /* ---------- El historial ----------
     Cada pantalla es una entrada: {crear, n, que, reg, antes, inicio, vista, k, vuelve, base, volverA}.
     `n` crece de a uno: así se sabe si la persona va para atrás o para adelante. `inicio` es la n de la portada, si se abrió desde ella. */

  let donde = (history.state && history.state.n) || 0, yendo = 0, traga = null;
  const ahora = () => (history.state && history.state.crear ? history.state : null);
  const direccion = e => '/crear' + (idDe(e.reg) ? '?h=' + encodeURIComponent(idDe(e.reg)) : '') + (e.que ? '#' + e.que : '');
  const idDe = x => { const r = x && Registro.busca(x); return r ? r.identificador : ''; };

  function pon(e) {
    if (!ahora() && typeof (history.state || {}).n !== 'number') history.replaceState(Object.assign({}, history.state, { n: donde }), '');
    const limpia = Object.assign({}, e, { crear: true, n: donde + 1 });
    delete limpia.ventana;
    history.pushState(limpia, '', direccion(limpia));
    donde = limpia.n;
  }
  function reemplaza(e) {
    const limpia = Object.assign({}, e, { crear: true, n: donde });
    delete limpia.ventana;
    history.replaceState(limpia, '', direccion(limpia));
  }
  /* Ir a otra entrada tarda un momento: mientras tanto un segundo toque no hace nada. */
  function anda(cuantas) {
    if (yendo || !cuantas) return;
    yendo = setTimeout(() => { yendo = 0; }, 700);
    history.go(cuantas);
  }
  /* Lo mismo, pero sin pintar nada al llegar. */
  const andaCallado = cuantas => new Promise(listo => {
    const reloj = setTimeout(() => { traga = null; listo(); }, 700);
    traga = () => { clearTimeout(reloj); traga = null; listo(); };
    history.go(cuantas);
  });
  const quieta = async () => { do { await Ventana.cierra(); } while (Ventana.hay); };

  global.addEventListener('popstate', ev => {
    const s = ev.state, va = (s && s.n) || 0, sentido = va - donde;
    clearTimeout(yendo); yendo = 0;
    donde = va;
    if (traga) return traga();
    if (s && s.crear) {
      // Quedó de una ventana que ya se cerró: no hay nada que mostrar ahí.
      if (s.ventana && sentido > 0) return history.back();
      return aplica(s, sentido);
    }
    if (location.pathname === '/crear') return entra();
    cierraCrear();
  });

  function aplica(s, sentido) {
    const escena = /^guia-([1-5])$/.exec(s.que);
    guardaMedias();
    if (pantalla && fase === 'asistente') recoge();
    if (escena) return ponGuia(+escena[1], { volviendo: true });
    const r = Registro.busca(s.reg);
    if (!r) return entra();
    if (r.estado !== 'borrador' && r.url) return location.replace(r.url);
    let paso = s.que.replace('paso-', ''), v = s.vista || '';
    if (v && vigentes.indexOf(v + (s.k || '')) < 0) v = '';
    // Atrás puede caer en la misma pantalla que ya se ve: se sigue de largo, para que el botón siempre haga algo.
    if (fase === 'asistente' && reg === s.reg && pasoDe === paso && c && c.vista === (v || paso) && (c.k || '') === (v ? s.k || '' : '') && sentido) return history.go(sentido < 0 ? -1 : 1);
    const llega = alLlegar; alLlegar = null;
    muestra(paso, Object.assign({ reg: s.reg, vista: v, k: s.k, lado: sentido < 0 ? -1 : 1 }, llega));
  }

  /* ---------- Una pregunta ---------- */

  let reg = '', pasoDe = '', pantalla = null, c = null, formulario = null, limpiezas = [], vigentes = [], alLlegar = null, parcial = {}, sucia = false, relojMedias = 0, tocoAlgo = false;
  const registro = () => Registro.busca(reg);

  function atrasDe(paso, r) {
    if (paso === 'frase') return conFoto(r) ? 'mas-fotos' : 'foto';
    const l = susPasos(), i = l.indexOf(paso);
    return i > 0 ? l[i - 1] : 'inicio';
  }
  /* Sin precios puestos no hay plan que escoger: esa pregunta no sale. */
  const susPasos = () => Registro.PASOS.filter(p => p !== 'plan' || Registro.escogePlan(reg));
  const adelanteDe = paso => { const l = susPasos(); return l[l.indexOf(paso) + 1]; };

  function sueltaPantalla() {
    if (c) c.viva = false;
    guardaMedias();
    limpiezas.forEach(fn => fn()); limpiezas = [];
    pantalla = null; c = null;
  }

  /* Lo que se va escribiendo queda en el aparato, aunque no se haya tocado «Guardar». */
  function guardaMedias() {
    clearTimeout(relojMedias);
    if (!sucia || !pantalla || !registro()) return;
    sucia = false;
    const v = pantalla.clave && pantalla.escrito && pantalla.escrito();
    if (v) Registro.aMedias(reg, pantalla.clave, v);
  }
  /* Lo que ya sirve se guarda al salir de la pregunta por cualquier lado. Solo si la persona tocó algo. */
  function recoge() {
    guardaMedias();
    if (!tocoAlgo || !pantalla || !pantalla.recoge) return;
    if (!pantalla.recoge()) return;
    tocoAlgo = false;
    Registro.manda(reg);
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) recoge(); });
  global.addEventListener('pagehide', () => recoge());
  // El navegador puede traer la página de la memoria: si entre tanto se publicó, aquí ya no hay nada que preguntar.
  global.addEventListener('pageshow', ev => { const r = ev.persisted && fase === 'asistente' && registro(); if (r && r.estado !== 'borrador' && r.url) location.replace(r.url); });

  function contexto(vista, k) {
    const mio = {
      reg: reg, vista: vista, k: k, viva: true, cajon: cajon,
      get r() { return Registro.busca(mio.reg); },
      get nombres() { return mio.r.datos.nombres || (mio.r.aMedias.nombre || {}).nombres || ''; },
      sigue: op => { if (mio.viva) sigue(op || {}); },
      abre: (v, op) => {
        if (!mio.viva) return;
        const o = op || {}, e = Object.assign({}, ahora(), { vista: v, k: o.k });
        if (vigentes.indexOf(v + (o.k || '')) < 0) vigentes.push(v + (o.k || ''));
        if (o.junto) reemplaza(e); else pon(e);
        muestra(pasoDe, { reg: reg, vista: v, k: o.k, lado: 1 });
      },
      vuelve: () => { if (mio.viva) anda(-1); },
      va: (paso, op) => { if (mio.viva) va(paso, op || {}); },
      falla: (campo, e, texto, botones) => { Comun.falla(campo, e, texto, botones); acomoda(); requestAnimationFrame(() => aLaVista(e.lastElementChild || e)); },
      tarjeta: p => { if (mio.viva) { Object.assign(parcial, p); pintaTarjeta(); } },
      pie: hay => { $('btnSalir').textContent = hay ? 'Guardar y salir' : 'Salir'; },
      precio: async o => { await Ventanas.precio(o); await quieta(); },
      acomoda: () => { if (mio.viva) acomoda(); },
      acepta: () => { if (mio.viva) acepta(); },
      alQuitar: fn => { limpiezas.push(fn); },
      mandaFoto: p => p.catch(x => { dice((x && x.texto) || Foto.textos.noAbre(), { malo: true }); Preguntas.olvidaFoto(mio.reg); if (!registroDe(mio.reg).foto) Registro.cambia(mio.reg, y => { y.hayFoto = false; }); pintaTarjeta(); }),
      manda: () => Registro.manda(mio.reg),
      cambia: p => { if (mio.viva) montaPantalla(p, {}); },
      repite: () => { if (mio.viva) muestra(pasoDe, { reg: reg, vista: vista === pasoDe ? '' : vista, k: k, lado: 0 }); },
      salir: o => salir(o),
      preparaEnlace: () => Ventanas.pideEnlace(mio.reg),
      enviarme: async (b, op) => { const que = await Ventanas.envia(b, mio.reg, !!(op && op.clave)); if (que !== 'sin-senal') return que; dice(Ventanas.NO_HAY, { malo: true }); return null; },
      problema: x => problema(x),
      publicado: d => publicado(d, mio.reg),
      preguntaDe: grupo => DE_GRUPO[grupo] || 'nombre',
      alHomenaje: url => location.assign(url)
    };
    return mio;
  }
  const registroDe = x => Registro.busca(x) || {};

  function sigue(op) {
    if (yendo) return;
    const s = ahora() || {}, texto = op.dice ? { texto: op.dice } : {};
    if (s.vuelve !== undefined) { Registro.manda(reg); alLlegar = texto; return anda(s.vuelve - donde); }
    const destino = op.destino || adelanteDe(pasoDe);
    vigentes = [];
    pon({ que: 'paso-' + destino, reg: reg, antes: 'paso-' + pasoDe, inicio: s.inicio });
    muestra(destino, Object.assign({ reg: reg, lado: 1 }, texto));
  }
  /* A corregir algo de otra pregunta; al aceptarla se vuelve a donde iba. */
  function va(paso, op) {
    if (yendo) return;
    const s = ahora() || {}, v = op.vista || '';
    recoge();
    if (paso === pasoDe && !v) return muestra(paso, { reg: reg, lado: 0, texto: op.texto, error: op.error });
    vigentes = v ? [v] : [];
    pon({ que: 'paso-' + paso, reg: reg, antes: s.que, inicio: s.inicio, vuelve: donde, vista: v || undefined });
    muestra(paso, { reg: reg, vista: v, lado: -1, texto: op.texto, error: op.error });
  }

  /* op: {reg, vista, k, lado: 1 adelante, -1 atrás, 0 en el mismo sitio, texto, error, telon} */
  function muestra(paso, op) {
    const primera = fase !== 'asistente', otro = reg !== op.reg;
    if (paso === 'plan' && !Registro.escogePlan(op.reg)) { paso = 'publicar'; reemplaza(Object.assign({}, ahora(), { que: 'paso-publicar' })); }
    sueltaPantalla();
    reg = op.reg; pasoDe = paso; parcial = {}; tocoAlgo = false; sucia = false;
    if (otro) { hoja.classList.remove('con-luz'); lineaFoto = null; }
    Registro.vista(reg, paso);
    const vista = op.vista || paso;
    c = contexto(vista, op.k);
    let p = Preguntas.vistas[vista](c);
    if (!p) { const s = Object.assign({}, ahora()); delete s.vista; delete s.k; reemplaza(s); c = contexto(paso); p = Preguntas.vistas[paso](c); }
    if (primera || otro) { lineaEstado.textContent = ''; linea = {}; }
    if (primera) { abreFase('asistente'); asis.classList.remove('quieto'); preguntas.textContent = ''; }
    const N = TRAMO[paso];
    $('dondePaso').textContent = 'Paso ' + N + ' de 5';
    Array.prototype.forEach.call($('tramos').children, (i, j) => i.classList.toggle('hecho', j < N));
    c.pie(registro().empezado || !!((registro().aMedias.nombre || {}).nombres || '').trim());
    if (op.texto) dice(op.texto, { firme: true });
    else if (linea.firme || linea.vuelta || porAceptar()) dice('');
    montaPantalla(p, Object.assign({ primera: primera }, op));
    if (registro().empezado) Registro.manda(reg);
  }

  /* Con la mano temblorosa o la señal lenta se toca dos veces: el segundo toque no puede contestar una pregunta que no se ha leído. */
  let quietoHasta = 0;
  asis.addEventListener('click', ev => { if (Date.now() < quietoHasta) { ev.preventDefault(); ev.stopPropagation(); } }, true);

  function montaPantalla(p, op) {
    if (op.lado) quietoHasta = Date.now() + 600;
    /* Corre lo que mide la orilla y no más: si se sale de la pantalla, el celular cree que cambió de tamaño. */
    const corre = Math.min(28, (parseFloat(getComputedStyle(cajon).paddingLeft) || 20) + (computador() ? 8 : 0)) * (op.lado || 0);
    const viaja = !op.primera && op.lado && !Tarjeta.sinViaje(), viejas = Array.from(preguntas.children);
    const cambiaCuerpo = op.lado !== undefined;
    if (cambiaCuerpo) scrollTo(0, 0);
    const cajonAntes = caja(cajon), circuloAntes = op.primera ? null : caja(hoja.querySelector('.circulo'));
    viejas.forEach(v => {
      if (!viaja || v.classList.contains('sale')) return v.remove();
      v.classList.add('sale'); v.setAttribute('aria-hidden', 'true');
      v.animate([{ opacity: 1 }, { opacity: 0, transform: 'translateX(' + -corre + 'px)' }], { duration: 220, easing: 'cubic-bezier(0.23,1,0.32,1)', fill: 'forwards' });
      setTimeout(() => v.remove(), 230);
    });
    pantalla = p;
    const h2 = n('h2', { tabindex: '-1' }, p.titulo), f = n('form.pregunta', { novalidate: true, autocomplete: 'on' }, [h2].concat((p.cuerpo || []).filter(Boolean)));
    formulario = f;
    f.addEventListener('submit', ev => { ev.preventDefault(); acepta(); });
    const escribio = () => {
      sucia = true; tocoAlgo = true;
      if (linea.suave) dice('');                         // «Guardado» ya no es cierto para lo que acaba de escribir
      if (p.alEscribir) p.alEscribir();
      clearTimeout(relojMedias); relojMedias = setTimeout(guardaMedias, 250);
    };
    f.addEventListener('input', ev => { if (ev.target.type !== 'checkbox') escribio(); });
    f.addEventListener('focusout', ev => {
      if (f.contains(ev.relatedTarget)) return;
      // En Safari los botones no reciben el foco: se espera a ver si lo que tocó fue uno de esta misma pregunta.
      setTimeout(() => { if (pantalla === p && !f.contains(document.activeElement)) recoge(); }, 250);
    });
    preguntas.appendChild(f);
    pintaTarjeta(); acomoda();
    if (p.alMostrar) p.alMostrar();
    document.title = p.titulo + (/[.?!]$/.test(p.titulo) ? '' : '.') + ' Paso ' + TRAMO[pasoDe] + ' de 5';
    if (op.telon) entraConTelon(op.telon);
    else if (viaja) {
      Tarjeta.mueve(f, [{ opacity: 0, transform: 'translateX(' + corre + 'px)' }, { opacity: 1, transform: 'none' }], 300);
      const ahoraCajon = caja(cajon), dy = cajonAntes.top - ahoraCajon.top;
      if (Math.abs(dy) > 1 && !computador()) Tarjeta.mueve(cajon, [{ transform: 'translateY(' + dy + 'px)' }, { transform: 'none' }], 300);
      Tarjeta.calza(circuloAntes, hoja, 300, 'cubic-bezier(0.23,1,0.32,1)');
    } else if (!Tarjeta.porTeclado()) Tarjeta.funde(op.primera ? asis : f, 200);
    if (op.error && p.error) return p.error(op.error);
    if (!cambiaCuerpo && !op.primera && f.contains(document.activeElement)) return;
    const campo = p.foco && p.foco !== 'titulo' && Aparato.esComputador ? p.foco : h2;
    campo.focus({ preventScroll: true });
    if (campo !== h2 && campo.setSelectionRange && campo.value) try { campo.setSelectionRange(campo.value.length, campo.value.length); } catch (e) { /* hay campos que no lo dejan */ }
  }
  function acepta() {
    if (yendo || !pantalla || !pantalla.acepta || (pantalla.ocupada && pantalla.ocupada())) return;
    guardaMedias();
    pantalla.acepta();
  }

  /* La tarjeta de la guía es la misma del asistente: el marco crece hasta ser la pantalla y el retrato no brinca. */
  function entraConTelon(de) {
    if (Tarjeta.sinViaje()) return Tarjeta.funde(asis, 200);
    const t = n('div.telon', { 'aria-hidden': 'true' });
    asis.insertBefore(t, asis.firstChild);
    const b = caja(t);
    Tarjeta.mueve(t, [{ transform: 'translate(' + (de.marco.left - b.left) + 'px,' + (de.marco.top - b.top) + 'px) scale(' + de.marco.width / b.width + ',' + de.marco.height / b.height + ')' }, { transform: 'none' }], 480, CURVA_PANEL);
    asis.classList.add('entrando');
    Tarjeta.calza(de.circulo, hoja, 480, CURVA_PANEL);
    Tarjeta.mueve(cajon, [{ opacity: 0, transform: 'translateY(64px)' }, { opacity: 1, transform: 'none' }], 480, CURVA_PANEL);
    setTimeout(() => { t.remove(); asis.classList.remove('entrando'); }, 490);
  }

  /* ---------- La tarjeta viva ---------- */

  function pintaTarjeta() {
    const r = registro();
    if (!r || !pantalla) return;
    const t = pantalla.tarjeta || {}, f = Preguntas.fotoDe(r);
    ['nombre', 'fechas', 'frase'].forEach(q => hoja.classList.toggle('pide-' + q, t.pide === q));
    hoja.classList.toggle('grande', !!t.grande); hoja.classList.toggle('escondida', !!t.escondida); hoja.classList.toggle('todo', !!t.todo); hoja.classList.toggle('arriba', !!t.arriba);
    Tarjeta.pinta(hoja, Object.assign({
      nombre: Registro.nombre(r), fechas: r.datos.fechas, frase: r.datos.frase, historia: r.datos.historia,
      foto: t.foto || f.foto, recorte: t.foto ? t.recorte : f.recorte
    }, parcial));
  }

  /* Se encoge la tarjeta, nunca el texto: primero sin la historia, después acostada. En computador siempre cabe. */
  function acomoda() {
    if (fase !== 'asistente' || !pantalla) return;
    const clases = i => { hoja.classList.toggle('fila', i > 1); hoja.classList.toggle('sin-historia', i === 1 || i === 3); };
    if (computador() || (pantalla.tarjeta || {}).todo) clases(0);
    else {
      const v = global.visualViewport, a = document.activeElement, tapa = v && v.scale < 1.05 && a && /^(INPUT|TEXTAREA)$/.test(a.tagName) ? innerHeight - v.height : 0;
      for (let i = tapa > 90 ? 2 : 0; i < 4; i++) {
        clases(i);
        if (cajon.offsetTop + cajon.offsetHeight <= innerHeight + 1) break;
        if (i === 3 && !raiz.classList.contains('letra-grande')) clases(2);
      }
    }
    Tarjeta.mideFijas();
  }
  /* Que ni el teclado ni el botón pegado abajo tapen lo que se está haciendo. */
  function aLaVista(e) {
    if (!e || !e.isConnected) return;
    const v = global.visualViewport, alto = v ? v.height + v.offsetTop : innerHeight, r = caja(e), f = formulario && formulario.querySelector('.fija:not([hidden])');
    const libre = alto - (f && !f.contains(e) ? f.offsetHeight + 28 : 12), arriba = $('dondePaso').closest('.cabeza').offsetHeight + 8;
    if (r.bottom > libre) scrollBy(0, Math.max(0, Math.min(r.bottom - libre, r.top - arriba)));
    else if (r.top < arriba) scrollBy(0, r.top - arriba);
  }
  let cuadro = 0;
  const alMedir = () => { cancelAnimationFrame(cuadro); cuadro = requestAnimationFrame(() => { acomoda(); const a = document.activeElement; if (fase === 'asistente' && formulario && formulario.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) aLaVista(a); }); };
  global.addEventListener('resize', alMedir);
  if (global.visualViewport) global.visualViewport.addEventListener('resize', alMedir);
  preguntas.addEventListener('focusin', ev => { if (Aparato.esTactil && /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName)) alMedir(); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(alMedir);

  /* ---------- En qué va lo guardado ---------- */

  let linea = {}, luego = null, relojFirme = 0, lineaFoto = null;
  /* op: {botones, malo, suave: lo puede tapar cualquiera, firme: se queda un momento, vuelta: se va al cambiar de pregunta} */
  function dice(texto, op) {
    op = op || {};
    clearTimeout(relojFirme);
    if (op.suave && linea.firme) { luego = [texto, op]; relojFirme = setTimeout(sueltaFirme, Math.max(0, linea.firme - Date.now())); if (linea.firme > Date.now()) return; }
    const dicho = Aparato.dice(texto || '');
    linea = Object.assign({ texto: dicho }, op, { firme: op.firme ? Date.now() + 4000 : 0 });
    if (lineaEstado.textContent !== dicho || op.botones) {
      lineaEstado.textContent = '';
      if (dicho) lineaEstado.appendChild(n('span', dicho));
      [].concat(op.botones || []).filter(Boolean).forEach(b => { lineaEstado.append(' '); lineaEstado.appendChild(b); });
      acomoda();
    }
    if (op.firme) relojFirme = setTimeout(sueltaFirme, 4000);
  }
  function sueltaFirme() { const l = luego; luego = null; linea.firme = 0; if (l) dice(l[0], l[1]); }
  const enlace = (texto, fn) => n('button.enlace', { type: 'button', onclick: fn }, texto);
  const otraVez = fn => enlace('Intentar otra vez', fn);
  const porWhatsApp = () => { const a = (LEGADOS.ayuda || {}).general; return a ? n('a.enlace', { href: a, target: '_blank', rel: 'noopener' }, 'Escríbenos por WhatsApp') : null; };

  const alAbrir = r => { if (r.url) location.replace(r.url); else location.replace('/'); };

  Registro.alCambiar(e => {
    Crear._avisa(e);
    if (e.que === 'otra-pestana') { if (fase === 'asistente' && registro()) pintaTarjeta(); return; }
    if (!e.reg || e.reg !== reg || !fase) return;
    if (e.que === 'direccion') return cambiaDireccion();
    if (fase === 'publicado' || !pantalla) return;
    if (pantalla.alEvento && pantalla.alEvento(e)) return;
    alEvento(e);
  });

  function cambiaDireccion() {
    // Con una ventana abierta la entrada es de la ventana: se espera a que la cierren.
    if (Ventana.hay) { setTimeout(cambiaDireccion, 400); return; }
    const s = ahora();
    if (s && s.reg === reg) reemplaza(s);
  }

  /* Lo que se está escribiendo, o la foto que todavía no se ha aceptado: decir «Guardado» ahí no sería verdad. */
  const porAceptar = () => tocoAlgo || (!!c && (c.vista === 'foto-cara' || c.vista === 'foto-acomodar'));
  function alEvento(e) {
    const r = registro(), foto = Foto.cola.faltan(reg);
    if (!r) return;
    if (e.que === 'guardando') { if (!linea.malo || linea.reintenta) dice('Guardando…', { suave: true, esperaRed: true }); }
    else if (e.que === 'guardado') {
      if (linea.malo && linea.vuelta === 'plan') return;   // «Guardado» encima taparía por qué no quedó el que escogió
      if (porAceptar()) { if (linea.suave) dice(''); }
      else if (foto && lineaFoto) dice(lineaFoto[0], lineaFoto[1]);
      else dice(Foto.cola.faltan(reg, 'perfil') ? Foto.textos.guardando() : 'Guardado', { suave: true });
    }
    else if (e.que === 'lenta') { if (Registro.guarda) dice('La señal está lenta. Quedó guardado en este {aparato}.', { suave: true }); }
    else if (e.que === 'sin-senal') dice(Registro.guarda ? 'Sin señal. Quedó guardado en este {aparato}.' : Comun.SIN_SENAL, { suave: true, malo: true, reintenta: true });
    else if (e.que === 'falla') dice(e.texto, { malo: true, botones: otraVez(() => Registro.sigue(reg)) });
    else if (e.que === 'error') {
      if (DE_GRUPO[e.grupo] === pasoDe && e.grupo !== 'recuerdo' && c.vista === pasoDe && pantalla.error) return pantalla.error(e.texto);
      if (e.grupo === 'fechas' && pasoDe === 'fallecio' && pantalla.error) return pantalla.error(e.texto);
      dice(e.texto, { malo: true, vuelta: DE_GRUPO[e.grupo], botones: enlace('Volver a esa pregunta', () => corrige(e)) });
    }
    else if (e.que === 'cupo') {
      if (e.grupo !== 'nombre') return dice(e.texto, { malo: true, botones: otraVez(() => Registro.sigue(reg)) });
      dice(e.texto, { malo: true, botones: otraVez(() => Registro.sigue(reg)) });
      if (!Ventana.hay) Ventanas.cupo(e.texto).then(aInicioSi);
    }
    else if (e.que === 'cerrada') { dice(e.texto, { malo: true }); if (!Ventana.hay) Ventanas.estaCerrada().then(aInicioSi); }
    else if (e.que === 'cambio') {
      Registro.trae(reg).then(() => { Registro.sigue(reg); if (c && c.viva && !tocoAlgo) c.repite(); else pintaTarjeta(); dice(e.texto, { malo: true, firme: true }); }, () => dice(e.texto, { malo: true, botones: otraVez(() => Registro.sigue(reg)) }));
    }
    else if (e.que === 'quitado') { dice(e.texto, { malo: true }); setTimeout(() => alAbrir(registro() || {}), 2500); }
    else if (e.que === 'no-existe') noEsta();
    else if (e.que === 'sin-permiso') dice(e.texto, { malo: true, botones: /incluido/.test(e.texto) ? porWhatsApp() : n('a.enlace', { href: '/familia' }, 'Ya tengo un homenaje') });
    else if (e.que === 'sin-galleta') { if (!Ventana.hay) Ventanas.sinGalleta(reg); }
    else if (e.que === 'traido') { if (!tocoAlgo && llegoDistinto()) c.repite(); else pintaTarjeta(); }
  }
  const aInicioSi = async que => { if (que === 'inicio') { await quieta(); alInicio(); } };

  /* Al abrir un homenaje viejo se muestra lo del aparato. Si el servidor tenía algo más nuevo, se vuelve a pintar. */
  let huella = '';
  const huellaDe = r => JSON.stringify([r.datos, r.foto, r.tieneClave]);
  function llegoDistinto() { const antes = huella; huella = huellaDe(registro()); return !!antes && antes !== huella && !!c && c.viva && c.vista === pasoDe && ['nombre', 'nacio', 'fallecio', 'foto', 'frase', 'historia', 'responsable', 'plan'].indexOf(pasoDe) >= 0; }

  /* El recuerdo que el servidor no aceptó vuelve a sus campos, tal como estaba. */
  function corrige(e) {
    if (e.grupo === 'recuerdo') {
      Registro.cambia(reg, y => { const m = y.recuerdos.find(x => x.id === e.id); if (!m) return; y.aMedias.recuerdo = { titulo: m.titulo, anio: m.anio, descripcion: m.descripcion }; y.recuerdos = y.recuerdos.filter(x => x.id !== e.id); });
      return va('historia', { vista: 'recuerdo' });
    }
    va(DE_GRUPO[e.grupo] || 'nombre', { error: e.texto });
  }

  function problema(x) {
    if (x.codigo === 404) { noEsta(); return true; }
    if (x.codigo === 409 && /se quit/.test(x.texto)) { alEvento({ que: 'quitado', texto: x.texto }); return true; }
    if (x.codigo === 403 && !/incluido/.test(x.texto)) { noEsta(); return true; }
    return false;
  }

  Foto.cola.alCambiar(e => {
    Crear._avisa(Object.assign({ foto: true }, e, { reg: e.registro }));
    if (e.que === 'direccion') Registro.sigueA(e.registro, e.identificador);
    if (e.que === 'guardada' && e.clase === 'perfil' && Registro.busca(e.registro)) Registro.cambia(e.registro, y => { y.foto = e.url; y.hayFoto = true; });
    if (e.que === 'fallo' && e.clase === 'perfil') { Preguntas.olvidaFoto(e.registro); const r = Registro.busca(e.registro); if (r && !r.foto) Registro.cambia(e.registro, y => { y.hayFoto = false; }); }
    if (e.registro !== reg || !fase) return;
    if (fase === 'publicado') return fotoEnPublicado(e);
    if (!pantalla) return;
    if (pantalla.alEventoFoto && pantalla.alEventoFoto(e)) return;
    if (e.que === 'sin-permiso') return e.codigo === 403 && /incluido/.test(e.texto) ? dice(e.texto, { malo: true, botones: porWhatsApp() }) : void problema(e);
    if (e.que === 'quitada' || e.que === 'direccion') { if (e.que === 'quitada') lineaFoto = null; return pintaTarjeta(); }
    if (e.que === 'fallo') pintaTarjeta();
    if (!e.texto) return;
    const bien = e.que === 'enviando' || e.que === 'guardada' || e.que === 'termino';
    const op = { deFoto: true, suave: bien || e.que === 'sin-senal', malo: !bien, botones: [
      e.boton === 'Escoger otra' ? enlace(e.boton, () => va('foto', {})) : e.boton ? enlace(e.boton, () => Foto.cola.intenta(reg)) : null, e.ayuda ? porWhatsApp() : null
    ].filter(Boolean) };
    lineaFoto = e.que === 'guardada' || e.que === 'termino' ? null : [e.texto, op];
    // Lo que todavía está mal con lo escrito importa más que una foto que sí llegó.
    if (bien && linea.malo && !linea.deFoto) return;
    // «Se guardó la foto» no puede tapar que falta guardar un texto.
    if (e.que === 'guardada' && Registro.falta(registro())) return;
    dice(e.texto, op);
  });

  /* ---------- Los botones de siempre ---------- */

  function alInicio() {
    const s = ahora();
    if (s && s.inicio !== undefined && s.inicio !== null && donde > s.inicio) return anda(s.inicio - donde);
    history.replaceState({ n: donde }, '', '/');
    cierraCrear();
  }
  const ocupada = () => !!(pantalla && pantalla.ocupada && pantalla.ocupada());

  $('btnVolver').onclick = () => {
    if (yendo || !pantalla || ocupada()) return;
    recoge();
    const s = ahora() || {}, destino = atrasDe(pasoDe, registro());
    if (s.vista || s.vuelve !== undefined) return anda(-1);
    if (destino === 'inicio') return alInicio();
    if (s.antes === 'paso-' + destino) return anda(-1);
    reemplaza(Object.assign({}, s, { que: 'paso-' + destino }));
    vigentes = [];
    muestra(destino, { reg: reg, lado: -1 });
  };
  $('btnAyuda').onclick = async ev => {
    if (yendo || !pantalla || ocupada()) return;
    recoge();
    const que = await Ventanas.ayuda(ev.currentTarget || $('btnAyuda'), reg);
    await quieta();
    if (que === 'guia') abreGuia({ volverA: 'seguir' });
  };
  $('btnSalir').onclick = () => salir($('btnSalir'));
  async function salir(desde) {
    if (yendo || !pantalla || ocupada()) return;
    recoge();
    const r = registro();
    if (!r.empezado) {
      const algo = ((r.aMedias.nombre || {}).nombres || '').trim();
      if (!algo && r.aMedias.nombre) Registro.aMedias(reg, 'nombre', null);
      return alInicio();
    }
    const que = await Ventanas.guardarYSalir(desde, reg);
    await quieta();
    if (que) alInicio();
  }

  /* ---------- Una cosa a la vez ---------- */

  function unaCosa(titulo, hijos) {
    sueltaPantalla();
    abreFase('unaCosa');
    const h = n('h1', { tabindex: '-1' }, titulo);
    una.textContent = '';                               // ahí pudo quedar «Abriendo…»
    una.append(h);
    (hijos || []).filter(Boolean).forEach(x => una.append(typeof x === 'string' ? n('p', x) : x));
    document.title = titulo;
    Tarjeta.funde(una, 200);
    h.focus({ preventScroll: true });
  }
  function noEsta() {
    unaCosa('No encontramos este homenaje', ['¿Es un homenaje de tu familia?', n('a.btn.btn-gold', { href: '/familia' }, 'Entrar con la clave o el enlace privado'), boton('Ir al inicio', 'btn-texto', alInicio)]);
  }
  function abriendo() { sueltaPantalla(); abreFase('unaCosa'); una.textContent = ''; una.append(n('p', { role: 'status' }, 'Abriendo…')); }
  function noAbrio(otra) { unaCosa(NO_ABRIO, [boton('Intentar otra vez', 'btn-gold', otra), boton('Ir al inicio', 'btn-texto', alInicio)]); }
  const estaCerrada = () => unaCosa(Ventanas.CERRADA, Ventanas.cerrada(alInicio));

  /* ---------- Entrar al asistente ---------- */

  const sinNuevos = () => LEGADOS.creacionAbierta === false;
  const donQueda = (r, paso) => TRAMO[paso] ? paso : TRAMO[r.aqui] ? r.aqui : TRAMO[r.paso] ? r.paso : 'nacio';

  /* `como`: pon (entrada nueva) o reemplaza (la que ya hay). */
  function abreRegistro(r, paso, como, op) {
    const s = ahora() || {}, o = op || {};
    if (r.estado !== 'borrador' && r.url) return location.assign(r.url);
    const p = r.empezado ? donQueda(r, paso) : 'nombre', antes = como === reemplaza ? s.antes || '' : s.que || 'inicio';
    vigentes = [];
    como({ que: 'paso-' + p, reg: r.reg, antes: antes, inicio: como === reemplaza || s.crear ? s.inicio : donde });
    huella = huellaDe(r);
    muestra(p, Object.assign({ reg: r.reg, lado: 1 }, o));
    if (r.identificador) Registro.trae(r.reg).catch(x => { if (reg === r.reg && 'codigo' in x && x.codigo > 0) problema(x); });
    Ventanas.navegador(r.reg);
  }
  /* Uno que este aparato no tiene guardado: primero se trae. */
  async function abreAjeno(id, paso) {
    abriendo();
    const nuevo = Registro.nuevo();
    Registro.cambia(nuevo.reg, y => { y.identificador = id; y.empezado = true; y.llave = ''; y.aqui = ''; });
    try { await Registro.trae(nuevo.reg); } catch (x) {
      Registro.borra(nuevo.reg);
      if (!('codigo' in x)) throw x;
      if (fase !== 'unaCosa') return;
      return x.codigo === 404 || x.codigo === 403 ? noEsta() : noAbrio(() => abreAjeno(id, paso));
    }
    if (fase !== 'unaCosa') return;
    const r = Registro.busca(nuevo.reg);
    if (r.estado !== 'borrador') { Registro.borra(nuevo.reg); return location.replace(r.url); }
    abreRegistro(r, paso, reemplaza);
  }
  /* Si había un nombre a medio escribir en este aparato se sigue con ese: así no se pierde una letra. */
  function abreNuevo(como, op) {
    if (sinNuevos()) return estaCerrada();
    abreRegistro(Registro.sinEmpezar() || Registro.nuevo(), 'nombre', como, op);
  }

  const esNodo = o => (o && o.nodeType === 1 ? o : null);

  function asistente(desde, paso, identificador) {
    if (yendo) return;
    origen = esNodo(desde) || origen;
    if (!identificador) return sinNuevos() ? Ventanas.estaCerrada(origen) : abreNuevo(pon);
    const r = Registro.busca(identificador);
    // La lista del servidor puede ir atrasada: manda este aparato, salvo que en otro celular se haya llegado más lejos.
    if (r) return abreRegistro(r, Registro.PASOS.indexOf(r.paso) >= Registro.PASOS.indexOf(paso) ? '' : paso, pon);
    const h = (LEGADOS.misHomenajes || []).find(x => x.identificador === identificador);
    if (h && h.estado !== 'borrador') return location.assign(h.url);
    pon({ que: 'paso-' + (TRAMO[paso] ? paso : 'nacio'), reg: '', antes: 'inicio', inicio: donde });
    history.replaceState(history.state, '', '/crear?h=' + encodeURIComponent(identificador) + location.hash);
    abreAjeno(identificador, paso);
  }
  const porTerminar = () => Crear.lista().filter(x => x.estado === 'borrador');
  const abreItem = (x, como) => { const r = x.reg && Registro.busca(x.reg); if (r) return abreRegistro(r, '', como); if (como === pon) return asistente(origen, '', x.identificador); abreAjeno(x.identificador, ''); };

  /* La regla de entrada: el que ya empezó sigue con el suyo; el que no ha visto la guía, la ve. */
  async function empieza(desde) {
    if (yendo) return;
    origen = esNodo(desde);
    const l = porTerminar();
    if (!l.length) return sinNuevos() ? aInicioCerrada() : Registro.guiaVista() ? asistente(desde) : guia(desde, '');
    if (l.length > 1) return Crear._avisa({ que: 'lista' });
    const que = await Ventanas.yaEmpezaste(origen, l[0].nombre);
    await quieta();
    if (que === 'seguir') abreItem(l[0], pon);
    else if (que === 'otro') asistente(desde);
  }
  const aInicioCerrada = () => Ventanas.estaCerrada(origen);

  /* Al abrir /crear directo, al recargar, o al escribir la dirección. */
  async function entra() {
    const s = ahora(), h = new URLSearchParams(location.search).get('h') || '', que = location.hash.slice(1);
    const escena = /^guia-([1-5])$/.exec(que), paso = /^paso-/.test(que) ? que.slice(5) : '';
    const r = (s && s.reg && Registro.busca(s.reg)) || (h && Registro.busca(h)) || null;
    donde = (history.state && history.state.n) || 0;
    // «¿Cómo funciona?» desde un homenaje: al cerrar la guía se vuelve a él.
    if (!s) reemplazaDirecto({ que: que, reg: r ? r.reg : '', antes: '', volverA: escena && h ? '/perfil/' + encodeURIComponent(h) : '' });
    if (escena) return ponGuia(+escena[1], {});
    if (que === 'publicado' || (r && r.estado !== 'borrador')) return alPublicado(r, h);
    if (paso && !TRAMO[paso]) return portada();
    if (r) {
      if (s && s.vista && 'paso-' + paso === s.que) {      // recargó en una pantalla de adentro
        vigentes = [s.vista + (s.k || '')]; huella = huellaDe(r);
        muestra(paso, { reg: r.reg, vista: s.vista, k: s.k, lado: 0 });
        return;
      }
      if (s && 'paso-' + paso === s.que) { huella = huellaDe(r); muestra(paso, { reg: r.reg, lado: 0 }); if (r.identificador) Registro.trae(r.reg).catch(x => { if (reg === r.reg && 'codigo' in x && x.codigo > 0) problema(x); }); return; }
      return abreRegistro(r, paso, reemplaza);
    }
    if (h) return abreAjeno(h, paso);
    const l = porTerminar();
    if (paso && paso !== 'nombre' && l.length) return abreItem(l[0], reemplaza);
    if (paso) return abreNuevo(reemplaza);
    if (!l.length) return sinNuevos() ? estaCerrada() : Registro.guiaVista() || Registro.sinEmpezar() ? abreNuevo(reemplaza) : (reemplaza({ que: 'guia-1', reg: '', antes: '' }), ponGuia(1, {}));
    if (l.length > 1) { portada(); return Crear._avisa({ que: 'lista' }); }
    sueltaPantalla(); abreFase('unaCosa');
    const cual = await Ventanas.yaEmpezaste(null, l[0].nombre);
    await quieta();
    if (cual === 'seguir') abreItem(l[0], reemplaza); else if (cual === 'otro') abreNuevo(reemplaza); else portada();
  }
  /* Deja la dirección como vino: el identificador que trae puede no estar en este aparato. */
  function reemplazaDirecto(e) { history.replaceState(Object.assign({}, e, { crear: true, n: donde }), ''); }
  function portada() { history.replaceState({ n: donde }, '', '/'); if (!fase) { fase = 'unaCosa'; tituloDePagina = LEGADOS.titulo || tituloDePagina; } cierraCrear(); }
  async function alPublicado(r, h) {
    if (r && r.url) return location.replace(r.url);
    const mio = (LEGADOS.misHomenajes || []).find(x => x.identificador === h);
    if (mio && mio.url) return location.replace(mio.url);
    if (!h) return portada();
    abreAjeno(h, '');
  }

  /* ---------- La guía ---------- */

  let guiaQuiere = 0, ajustando = false;
  const escenaDe = s => +((/^guia-([1-5])$/.exec((s || {}).que) || [])[1] || 0);

  /* volverA: '' (empezar), 'seguir' o 'lista' (tiene algo empezado), o la dirección de un homenaje. */
  function guia(desde, volverA) {
    if (yendo) return;
    origen = esNodo(desde) || origen;
    const de = document.querySelector('[data-crear-tarjeta]'), b = de && de.getClientRects().length ? caja(de) : null;
    abreGuia({ volverA: volverA || '', desde: b && b.bottom > 0 && b.top < innerHeight ? b : null });
  }
  function abreGuia(op) {
    const s = ahora() || {};
    pon({ que: 'guia-1', reg: s.reg || '', antes: s.que || 'inicio', inicio: s.crear ? s.inicio : donde, base: donde, volverA: op.volverA });
    ponGuia(1, op);
  }
  function ponGuia(cual, op) {
    if (fase !== 'guia') sueltaPantalla();
    if (fase !== 'guia') abreFase('guia');
    guiaQuiere = cual;
    const s = ahora() || {}, a = s.volverA || '', hay = porTerminar().length, homenaje = a && a !== 'seguir' && a !== 'lista';
    const volver = homenaje ? 'Volver al homenaje' : a || hay ? 'Volver a donde iba' : '';
    const cerrada = !volver && sinNuevos();
    Guia.abre(cual, {
      saltar: volver || (cerrada ? '' : 'Saltar y empezar'), ultimo: volver || (cerrada ? 'Volver al inicio' : 'Empezar'),
      desde: op.desde || null, volviendo: !!op.volviendo,
      alIr: nn => { guiaQuiere = nn; if (nn === 5) Registro.marcaGuia(); ajustaGuia(); },
      alAtras: () => { const e = ahora() || {}; if (e.base !== undefined && donde > e.base) return anda(e.base - donde); if (homenaje) return location.assign(direccionDe(a)); alInicio(); },
      alSalir: () => saleDeGuia(a, volver, cerrada)
    });
    if (cual === 5) Registro.marcaGuia();
    document.title = Guia.titulo().textContent + '. Así se hace, ' + cual + ' de 5';
    if (!op.volviendo) Guia.titulo().focus({ preventScroll: true });
  }
  const direccionDe = a => { if (/^\//.test(a)) return a; const h = Crear.lista().find(x => x.identificador === a); return (h && h.url) || '/homenaje/' + encodeURIComponent(a); };
  async function saleDeGuia(a, volver, cerrada) {
    if (yendo || ajustando) return;
    Registro.marcaGuia();
    const s = ahora() || {};
    if (cerrada) return alInicio();
    if (volver && a && a !== 'seguir' && a !== 'lista') return location.assign(direccionDe(a));
    // Vino de «Ayuda»: la pregunta donde iba está unas entradas atrás.
    if (volver && s.reg && s.base !== undefined && donde > s.base) return anda(s.base - donde);
    const telon = { marco: caja(Guia.marco), circulo: caja($('hojaGuia').querySelector('.circulo')) };
    if (!volver) return abreNuevo(pon, { telon: telon });
    const l = porTerminar();
    if (l.length === 1) return abreItem(l[0], pon);
    alInicio();
    Crear._avisa({ que: 'lista' });
  }
  /* Con el dedo se puede ir rápido: el historial se pone al día de a una escena, sin que la guía lo espere. */
  async function ajustaGuia() {
    if (ajustando) return;
    ajustando = true;
    while (fase === 'guia' && escenaDe(ahora()) && guiaQuiere !== escenaDe(ahora())) {
      const s = ahora(), hoy = escenaDe(s);
      if (guiaQuiere > hoy) pon(Object.assign({}, s, { que: 'guia-' + (hoy + 1), antes: s.que }));
      else if (s.antes === 'guia-' + (hoy - 1)) await andaCallado(-1);
      else reemplaza(Object.assign({}, s, { que: 'guia-' + guiaQuiere }));
    }
    ajustando = false;
  }

  /* ---------- Ya se puede visitar ---------- */

  let estadoFoto = null;
  async function publicado(d, cual) {
    const s = ahora() || {}, viejo = idDe(cual);
    sueltaPantalla();
    Registro.sigueA(cual, d.identificador);
    const r = Registro.cambia(cual, y => { y.estado = 'publicado'; y.url = d.url; y.clave = ''; y.claveNueva = ''; y.claveHecha = false; y.claveGuardada = true; y.tieneClave = true; y.paso = ''; y.pasoEnviado = ''; y.aqui = ''; });
    reemplaza({ que: 'publicado', reg: cual, antes: s.antes, inicio: s.inicio });
    Comun.pide('/api/homenajes/' + encodeURIComponent(d.identificador), { metodo: 'PATCH', datos: { paso: '' } }).catch(() => { /* publicar ya lo dejó en blanco; esto solo lo asegura */ });
    LEGADOS.misHomenajes = (LEGADOS.misHomenajes || []).filter(h => h.identificador !== viejo);

    const copiado = n('p.estado', { role: 'status' }), suelto = n('p.mensaje', { hidden: true }, d.enlace_visitas), nombre = Registro.nombre(r);
    const quieto = Tarjeta.sinViaje(), suya = Tarjeta.arma(n('div.hoja')), h1 = n('h1.tarda', { tabindex: '-1' }, 'El homenaje de ' + (r.datos.nombres.length < 17 ? r.datos.nombres.replace(/ /g, '\u00a0') : r.datos.nombres) + ' ya se puede visitar.');
    const envia = boton('Enviar el homenaje', 'btn-gold', () => Comun.enviar(Comun.mensajeHomenaje(nombre, d.enlace_visitas), { publico: true, titulo: 'Enviar el homenaje', antes: envia }));
    estadoFoto = n('div.estado', { role: 'status' });
    const pago = d.pago || {}, porPagar = pago.estado === 'pendiente' && pago.valor_texto && pago.whatsapp;
    const hasta = pago.hasta && pago.hasta.split('-'), dia = hasta && new Date(+hasta[0], hasta[1] - 1, +hasta[2]).toLocaleDateString('es-CO', { day: 'numeric', month: 'long' });
    const acciones = n('div.acciones.tarda', [
      envia, n('a.btn.btn-secondary', { href: d.url }, 'Ver el homenaje'),
      boton('Copiar el enlace', 'btn-secondary', async () => { suelto.hidden = false; copiado.textContent = await Comun.copiaYDice(d.enlace_visitas, suelto, true); if (/copiado/.test(copiado.textContent)) suelto.hidden = true; }),
      n('a.btn.btn-secondary', { href: d.url + '#cambiar' }, 'Cambiar algo'), suelto, copiado, estadoFoto,
      porPagar && n('p.entera', 'Falta el pago: ' + pago.valor_texto + ' por Nequi.' + (dia ? ' Tienes hasta el ' + dia + '.' : '')),
      porPagar && n('a.btn.btn-texto.entera', { href: pago.whatsapp, target: '_blank', rel: 'noopener' }, 'Escribirnos por WhatsApp'),
      n('a.btn.btn-texto.entera', { href: d.url + '#permiso' }, 'Guardar el enlace privado para otro celular')
    ].filter(Boolean));
    const f = Preguntas.fotoDe(r);
    Tarjeta.pinta(suya, { nombre: nombre, fechas: r.datos.fechas, frase: r.datos.frase, historia: '', foto: f.foto, recorte: f.recorte });
    publi.textContent = ''; publi.append(suya, h1, acciones);
    if (Foto.cola.faltan(cual, 'perfil')) { estadoFoto.textContent = 'La foto llega en un momento. No cierres esta página.'; Foto.cola.intenta(cual); }

    let desde = null;
    if (!quieto) { asis.classList.add('quieto'); await Tarjeta.espera(260); desde = caja(hoja.querySelector('.circulo')); }
    if (reg !== cual) return;
    abreFase('publicado');
    document.title = h1.textContent;
    h1.focus({ preventScroll: true });
    const luz = () => suya.classList.add('con-luz'), texto = () => h1.classList.add('si'), abajo = () => acciones.classList.add('si');
    if (quieto) { luz(); texto(); abajo(); return Tarjeta.funde(publi, 200); }
    Tarjeta.calza(desde, suya, 700, CURVA_MUEVE);
    setTimeout(luz, 760); setTimeout(texto, 1660); setTimeout(abajo, 2110);
  }
  function fotoEnPublicado(e) {
    if (e.clase !== 'perfil' || !estadoFoto) return;
    if (e.que === 'enviando') estadoFoto.textContent = 'La foto llega en un momento. No cierres esta página.';
    if (e.que === 'guardada') estadoFoto.textContent = Foto.textos.guardada();
    if (['sin-senal', 'error', 'cupo', 'fallo', 'sin-permiso'].indexOf(e.que) < 0) return;
    estadoFoto.textContent = '';
    estadoFoto.append(n('span', 'La foto no alcanzó a llegar.'), ' ', otraVez(() => Foto.cola.intenta(reg)));
  }

  /* ---------- Listo ---------- */

  const aparato = $('aparato');
  if (aparato) aparato.textContent = Aparato.palabra;
  Tarjeta.arma(hoja);

  const local = { guia: guia, asistente: asistente, empieza: empieza,
    precio: desde => Ventanas.precio(esNodo(desde)),
    quitar: (desde, cual) => { const x = Crear.lista().find(h => (h.identificador && h.identificador === cual) || (h.reg && h.reg === cual)); return x ? Ventanas.quitar(esNodo(desde), x) : Promise.resolve(null); } };
  Object.assign(global.Crear, local, { listo: true });

  // Lo que quedó de otra visita sigue su camino, y se dice de quién era la foto que faltaba.
  Registro.reanuda().then(() => {
    const r = fase === 'asistente' && registro();
    if (r && pantalla) { pintaTarjeta(); if (pantalla.alEventoFoto) pantalla.alEventoFoto({ que: 'leidas', clase: 'galeria', registro: reg }); }
    if (r && Foto.cola.faltan(reg, 'perfil') && registro().datos.nombres) { const t = Foto.textos.faltaba(r.datos.nombres); lineaFoto = [t, { suave: true }]; dice(t, { firme: true }); }
  }, () => { /* sin almacén de fotos no hay ninguna esperando */ });

  if (!Crear._arranca() && (location.pathname === '/crear' || LEGADOS.abrir === 'crear')) entra();
})(window);
