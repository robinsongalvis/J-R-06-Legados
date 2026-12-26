/* Lo que la persona ha escrito: en el aparato (localStorage, un registro por homenaje) y de camino al servidor.
   Regla de siempre: primero queda en el aparato, después se manda, y «Guardado» solo se dice cuando el servidor contestó.
   Cómo se usa: LEEME.md. */
(function (global) {
  'use strict';

  const CAJON = 'legados_borradores_v2', GUIA = 'legados_guia_vista';
  const PASOS = ['nombre', 'nacio', 'fallecio', 'foto', 'mas-fotos', 'frase', 'historia', 'clave', 'responsable', 'plan', 'publicar'];

  /* Lo que viaja junto. Cada grupo va en su propio envío, para que un error en uno no devuelva los demás. */
  const GRUPOS = {
    nombre: d => ({ nombres: d.nombres, apellidos: d.apellidos }),
    fechas: d => ({ fechas: d.fechas }),
    frase: d => ({ en_memoria_de: d.frase }),
    historia: d => ({ biografia: d.historia }),
    responsable: d => ({ contacto_nombre: d.contactoNombre, contacto_telefono: d.contactoTelefono }),
    plan: d => ({ plan: d.plan })
  };

  /* ---------- El aparato ---------- */

  let enMemoria = null;                              // cuando el navegador no deja guardar, todo vive mientras la página esté abierta

  function lee() {
    if (enMemoria) return enMemoria;
    let c = null;
    try { c = JSON.parse(localStorage.getItem(CAJON) || 'null'); } catch (e) { if (!c) c = null; }
    return c && Array.isArray(c.lista) ? c : { v: 2, lista: [] };
  }
  function escribe(caja) {
    if (enMemoria) { enMemoria = caja; return false; }
    try { localStorage.setItem(CAJON, JSON.stringify(caja)); return true; } catch (e) { enMemoria = caja; return false; }
  }
  const deja = (() => {
    try { localStorage.setItem('legados_prueba', '1'); localStorage.removeItem('legados_prueba'); return true; } catch (e) { return false; }
  })();
  if (!deja) enMemoria = { v: 2, lista: [] };

  const copia = x => JSON.parse(JSON.stringify(x));
  const todos = () => copia(lee().lista);
  const busca = cual => { const r = cual && lee().lista.find(x => x.reg === cual || x.identificador === cual); return r ? copia(r) : null; };

  /* Lee otra vez antes de escribir y toca solo el suyo: puede haber otra pestaña con otro homenaje. */
  function cambia(reg, hace) {
    const caja = copia(lee()), r = caja.lista.find(x => x.reg === reg);
    if (!r) return null;
    hace(r); r.tocado = Date.now();
    escribe(caja);
    return copia(r);
  }

  function nuevo() {
    const caja = copia(lee());
    const r = {
      reg: 'r' + Palabras.llave().slice(0, 15), llave: Palabras.llave(), identificador: '', empezado: false,
      datos: { nombres: '', apellidos: '', fechas: '', partes: null, frase: '', historia: '', contactoNombre: '', contactoTelefono: '', plan: '' },
      aMedias: {}, falta: {}, malo: {}, cuenta: 0, clave: '', claveGuardada: false, claveHecha: false, claveNueva: '', tieneClave: false,
      paso: '', pasoEnviado: '', aqui: 'nombre', foto: '', hayFoto: false, recuerdos: [], estado: 'borrador', url: '', creado: Date.now(), tocado: Date.now()
    };
    caja.lista.push(r);
    escribe(caja);
    return copia(r);
  }

  /* El que quedó con algo escrito en el nombre pero sin tocar «Empezar su homenaje»: se sigue con ese. No sale del aparato. */
  const sinEmpezar = () => { const r = lee().lista.find(x => !x.empezado && !x.identificador); return r ? copia(r) : null; };

  function borra(reg) {
    const caja = copia(lee());
    caja.lista = caja.lista.filter(x => x.reg !== reg);
    escribe(caja);
    delete vivos[reg]; delete pausas[reg];
    avisa({ que: 'quitado-de-aqui', reg: reg });
    return Foto.cola.olvida(reg);
  }

  /* ---------- Lo que se sabe del servidor ---------- */

  const vivos = {};                                  // el homenaje tal como lo contestó el servidor la última vez
  const indice = p => PASOS.indexOf(p);
  const planes = () => (global.LEGADOS && LEGADOS.planes) || [];
  /* Las fotos que trae su plan: LEGADOS.topes habla del inicial. */
  const topeFotos = h => (planes().find(p => p.plan === h.plan) || (global.LEGADOS && LEGADOS.topes) || {}).fotos;
  const acordado = h => !!(h && h.pago && h.pago.estado !== 'pendiente');      // pagado o de cortesía: ya no hay qué escoger
  const escogePlan = reg => planes().length > 0 && !acordado(vivos[reg]);
  /* Los de antes nacían en Básico sin que nadie lo escogiera: si no han llegado a esa pregunta, se les hace como a los demás. */
  const planEscogido = h => (acordado(h) || (h.plan_escogido && (h.plan !== 'basico' || indice(h.paso) >= indice('plan'))) ? h.plan : '');
  const nombreDe = r => [r.datos.nombres, r.datos.apellidos].filter(Boolean).join(' ');

  /* Llena el registro con lo del servidor, menos lo que aquí todavía no se ha mandado. */
  function aplica(reg, h) {
    vivos[reg] = h;
    return cambia(reg, r => {
      const d = r.datos;
      r.identificador = h.identificador; r.empezado = true; r.estado = h.estado; r.url = h.url;
      if (!r.falta.nombre) { d.nombres = h.nombres || ''; d.apellidos = h.apellidos || ''; }
      if (!r.falta.fechas) { d.fechas = h.fechas || ''; d.partes = Fechas.parte(d.fechas); }
      if (!r.falta.frase) d.frase = h.en_memoria_de || '';
      if (!r.falta.historia) d.historia = h.biografia || '';
      if (!r.falta.responsable) { d.contactoNombre = h.contacto_nombre || ''; d.contactoTelefono = h.contacto_telefono || ''; }
      if (!escogePlan(reg)) { delete r.falta.plan; delete r.malo.plan; }      // si no, esperaría para siempre
      if (!r.falta.plan) d.plan = planEscogido(h);
      if (indice(h.paso) > indice(r.paso)) { r.paso = h.paso; }
      r.pasoEnviado = h.paso || '';
      r.foto = h.foto_perfil || ''; r.hayFoto = r.hayFoto || !!h.foto_perfil; r.tieneClave = !!h.tiene_clave;
      if (!h.tiene_clave) r.claveGuardada = false;
    });
  }

  function sigueA(reg, identificador) {
    if (!identificador) return;
    const antes = busca(reg);
    if (!antes || antes.identificador === identificador) return;
    cambia(reg, r => { r.identificador = identificador; });
    Foto.cola.destino(reg, identificador);
    avisa({ que: 'direccion', reg: reg, identificador: identificador });
  }

  const ruta = r => '/api/homenajes/' + encodeURIComponent(r.identificador);

  /* Trae el homenaje. Falla con el error de Comun.pide. `que` es lo que se avisa al llegar. */
  async function trae(reg, opciones, que) {
    const x = await Comun.pide(ruta(busca(reg)), opciones);
    sigueA(reg, x.homenaje);
    const r = aplica(reg, x.datos);
    Foto.cola.tope(reg, x.datos.fotos_que_caben, topeFotos(x.datos));
    avisa({ que: que || 'traido', reg: reg });
    return r;
  }

  /* ---------- Avisar a la página ---------- */

  const oyentes = [];
  const avisa = e => oyentes.slice().forEach(fn => { try { fn(e); } catch (x) { setTimeout(() => { throw x; }); } });
  global.addEventListener('storage', e => { if (e.key === CAJON) avisa({ que: 'otra-pestana', reg: '' }); });

  /* ---------- Cambiar algo ---------- */

  /* Lo aceptado de un grupo: queda en el aparato y en la cola. */
  function pon(reg, grupo, valores) {
    return cambia(reg, r => {
      const cambio = Object.keys(valores).some(k => JSON.stringify(r.datos[k]) !== JSON.stringify(valores[k]));
      Object.assign(r.datos, valores);
      // Sin tocar no se manda: volver a pasar por una pregunta no es cambiarla.
      if (cambio || r.malo[grupo]) { r.falta[grupo] = ++r.cuenta; delete r.malo[grupo]; delete pausas[reg]; }
    });
  }
  /* Lo que está en los campos y todavía no se ha aceptado, tal como está escrito. No sale del aparato. */
  const aMedias = (reg, cual, valores) => cambia(reg, r => { if (valores) r.aMedias[cual] = valores; else delete r.aMedias[cual]; });

  /* «paso» es la pregunta más adelantada a la que ha llegado, y no se devuelve: desde otro aparato se sigue ahí.
     «aqui» es la última que vio en este aparato. */
  const vista = (reg, paso) => cambia(reg, r => {
    r.aqui = paso;
    if (indice(paso) > indice(r.paso)) r.paso = paso;
  });

  /* ---------- La cola de textos: una cosa a la vez por homenaje ---------- */

  const pausas = {}, andando = {}, otraVuelta = {}, esperan = {}, anunciado = {};
  let reloj = 0;

  const faltaPaso = r => r.empezado && r.identificador && r.estado === 'borrador' && r.paso !== 'nacio' && indice(r.paso) > indice(r.pasoEnviado);   // sin paso, el servidor ya manda a «nacio»
  const grupoQueFalta = r => Object.keys(GRUPOS).find(g => r.falta[g] && !r.malo[g]);
  const recuerdoQueFalta = r => r.recuerdos.find(m => !m.enviado && !m.malo);

  /* Lo escrito que el servidor todavía no tiene. El paso no cuenta: no lo escribió nadie. */
  const falta = r => !!(r.empezado && (!r.identificador || r.llave || Object.keys(r.falta).length || r.claveNueva || (r.clave && !r.claveGuardada) || r.recuerdos.some(m => !m.enviado)));
  const hayTrabajo = r => !!(r.empezado && r.datos.nombres && ((!r.identificador && !r.malo.nombre) || (r.identificador && (r.llave || grupoQueFalta(r) || (r.claveNueva && !r.malo.clave) || (r.clave && !r.claveGuardada) || recuerdoQueFalta(r) || faltaPaso(r)))));

  async function crea(r) {
    const n = r.falta.nombre, manda = { llave: r.llave, nombres: r.datos.nombres, apellidos: r.datos.apellidos, web: r.web || '' };
    const x = await Comun.pide('/api/homenajes', { metodo: 'POST', datos: manda, alLento: () => avisa({ que: 'lenta', reg: r.reg }) });
    cambia(r.reg, y => {
      y.identificador = x.datos.identificador; y.estado = x.datos.estado || 'borrador';
      // Si ya existía con otro nombre (la primera respuesta no llegó y después lo cambió), falta mandar el de ahora.
      if (x.datos.nombre === nombreDe(r).replace(/\s+/g, ' ').trim() && y.falta.nombre === n) delete y.falta.nombre;
      else if (!y.falta.nombre) y.falta.nombre = ++y.cuenta;
    });
    Foto.cola.destino(r.reg, x.datos.identificador);
    avisa({ que: 'direccion', reg: r.reg, identificador: x.datos.identificador });
  }

  /* La llave se suelta solo cuando se ve que el permiso quedó en este navegador. */
  async function comprueba(r) {
    try { await trae(r.reg); } catch (e) {
      if (e.codigo !== 404 && e.codigo !== 403) throw e;
      await Comun.pide('/api/familia/entrar', { metodo: 'POST', datos: { llave: r.llave } });
      try { await trae(r.reg); } catch (e2) {
        if (e2.codigo === 404 || e2.codigo === 403) e2.que = 'sin-galleta';
        throw e2;
      }
    }
    cambia(r.reg, y => { y.llave = ''; });
  }

  async function mandaGrupo(r, grupo) {
    const n = grupo && r.falta[grupo], datos = grupo ? GRUPOS[grupo](r.datos) : {};
    if (faltaPaso(r)) datos.paso = r.paso;
    const x = await Comun.pide(ruta(r), { metodo: 'PATCH', datos: datos, alLento: () => avisa({ que: 'lenta', reg: r.reg }) });
    sigueA(r.reg, x.homenaje);
    cambia(r.reg, y => {
      if (grupo && y.falta[grupo] === n) delete y.falta[grupo];
      if (datos.paso !== undefined) y.pasoEnviado = datos.paso;
    });
    // Con otro plan caben otras fotos: las que esperaban por eso siguen su camino.
    if (grupo === 'plan') await trae(r.reg, {}, 'plan').then(() => Foto.cola.intenta(r.reg), () => { /* se sabrá la próxima vez */ });
  }

  async function mandaClave(r) {
    const nueva = r.claveNueva && !r.malo.clave, clave = nueva ? r.claveNueva : r.clave;
    const x = await Comun.pide(ruta(r) + '/clave', { metodo: 'PUT', datos: { clave: clave }, alLento: () => avisa({ que: 'lenta', reg: r.reg }) });
    sigueA(r.reg, x.homenaje);
    cambia(r.reg, y => {
      if (nueva ? y.claveNueva !== clave : y.clave !== clave) return;     // la cambió mientras viajaba: se manda la de ahora
      y.tieneClave = true;
      if (nueva) { y.clave = clave; y.claveNueva = ''; y.claveHecha = false; y.claveGuardada = true; }
      else y.claveGuardada = !y.claveNueva;
    });
    avisa({ que: 'clave', reg: r.reg });
  }

  async function mandaRecuerdo(r, m) {
    const x = await Comun.pide('/agregar_momento/' + encodeURIComponent(r.identificador), { metodo: 'POST', datos: { titulo: m.titulo, anio: m.anio, descripcion: m.descripcion }, alLento: () => avisa({ que: 'lenta', reg: r.reg }) });
    sigueA(r.reg, x.homenaje);
    cambia(r.reg, y => { y.recuerdos.forEach(z => { if (z.id === m.id) { z.enviado = true; delete z.descripcion; } }); });
    avisa({ que: 'recuerdo', reg: r.reg, id: m.id });
  }

  /* Hace lo que sigue. Contesta falso cuando no queda nada. */
  async function unPaso(reg) {
    const r = busca(reg);
    if (!r || pausas[reg] || !hayTrabajo(r)) return false;
    let que = 'general', id = '';
    try {
      if (falta(r)) { anunciado[reg] = true; avisa({ que: 'guardando', reg: reg }); }
      if (!r.identificador) { que = 'nombre'; await crea(r); return true; }
      if (r.llave) { await comprueba(r); return true; }
      const grupo = grupoQueFalta(r), m = recuerdoQueFalta(r);
      if (grupo) { que = grupo; await mandaGrupo(r, grupo); }
      else if ((r.claveNueva && !r.malo.clave) || (r.clave && !r.claveGuardada)) { que = 'clave'; await mandaClave(r); }
      else if (m) { que = 'recuerdo'; id = m.id; await mandaRecuerdo(r, m); }
      else { que = 'paso'; await mandaGrupo(r, ''); }
      return true;
    } catch (e) { if (!('codigo' in e)) throw e; return falla(reg, que, id, e); }
  }

  /* Contesta si se puede seguir con lo demás. */
  function falla(reg, que, id, e) {
    if (e.homenaje) sigueA(reg, e.homenaje);
    const r = busca(reg), dice = (tipo, mas) => avisa(Object.assign({ que: tipo, reg: reg, grupo: que, texto: e.texto }, mas));
    if (!r) return false;
    if (e.que === 'sin-galleta') { pausas[reg] = 'sin-galleta'; dice('sin-galleta'); return false; }
    if (e.codigo === 0) { dice('sin-senal'); return false; }
    if (e.codigo === 400 || (e.codigo === 413 && que !== 'general')) {
      if (que === 'paso') { cambia(reg, y => { y.pasoEnviado = y.paso; }); return true; }
      if (que === 'clave' && !(r.claveNueva && !r.malo.clave)) {
        // La que se hizo sola no gustó: se hace otra sin decir nada, hasta tres veces.
        if (r.claveHecha && (r.vecesClave || 0) < 3) { cambia(reg, y => { y.clave = Palabras.clave(); y.vecesClave = (y.vecesClave || 0) + 1; }); return true; }
        cambia(reg, y => { y.clave = ''; y.claveHecha = false; });
      } else if (que === 'recuerdo') cambia(reg, y => { y.recuerdos.forEach(z => { if (z.id === id) z.malo = e.texto; }); });
      else cambia(reg, y => { y.malo[que] = e.texto; });
      dice('error', { id: id });
      return true;
    }
    if (e.codigo === 409) {
      if (/se quit/.test(e.texto)) { pausas[reg] = 'quitado'; dice('quitado'); return false; }
      if (que === 'recuerdo') { cambia(reg, y => { y.recuerdos.forEach(z => { if (z.id === id) z.malo = e.texto; }); }); dice('error', { id: id }); return true; }
      if (que === 'plan' && !/hace un momento/.test(e.texto)) return planNoCabe(reg, e.texto);
      pausas[reg] = 'cambio'; dice('cambio');
      return false;
    }
    const tipo = e.codigo === 404 ? 'no-existe' : e.codigo === 403 ? 'sin-permiso' : (e.codigo === 429 || e.codigo === 503) ? (/no estamos recibiendo/.test(e.texto) ? 'cerrada' : 'cupo') : 'falla';
    pausas[reg] = tipo;
    dice(tipo);
    return false;
  }

  /* Se queda en el que tenía: primero se pregunta cuál es, para no anunciar uno que no es. */
  async function planNoCabe(reg, texto) {
    const deja = plan => cambia(reg, y => { y.datos.plan = plan; delete y.falta.plan; delete y.aMedias.plan; });
    deja(vivos[reg] ? planEscogido(vivos[reg]) : '');
    await trae(reg, {}, 'plan').catch(() => { /* queda el último que se supo */ });
    const p = planes().find(x => x.plan === busca(reg).datos.plan);
    avisa({ que: 'error', reg: reg, grupo: 'plan', texto: texto + (p ? ' Sigue en ' + p.nombre + '.' : '') });
    return true;
  }

  const conTurno = (reg, hace) => navigator.locks && navigator.locks.request ? navigator.locks.request('legados-textos-' + reg, hace) : hace();

  /* Manda todo lo que se pueda de este homenaje. Contesta cuando terminó o ya no pudo más. */
  function manda(reg) {
    if (andando[reg]) { otraVuelta[reg] = true; return andando[reg]; }
    const r = busca(reg);
    if (!r || !hayTrabajo(r) || pausas[reg]) return Promise.resolve();
    andando[reg] = conTurno(reg, async () => {
      do { otraVuelta[reg] = false; while (await unPaso(reg)); } while (otraVuelta[reg] && navigator.onLine !== false);
    }).then(() => {
      delete andando[reg];
      const y = busca(reg);
      // A quien se le dijo «Guardando…» se le dice que ya quedó, aunque lo escrito haya llegado a mitad de camino.
      if (y && anunciado[reg] && !falta(y)) { delete anunciado[reg]; avisa({ que: 'guardado', reg: reg }); }
      if (y && hayTrabajo(y) && !pausas[reg]) programa();
    }, e => { delete andando[reg]; programa(); throw e; });
    return andando[reg];
  }

  function programa() { clearTimeout(reloj); reloj = setTimeout(mandaTodo, 30000); }
  /* Uno que falla no detiene a los otros. */
  function mandaTodo() { clearTimeout(reloj); lee().lista.forEach(r => { manda(r.reg); }); }

  global.addEventListener('online', mandaTodo);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) mandaTodo(); });

  /* Al abrir cualquier página del sitio: lo que quedó de otra visita sigue su camino. */
  function reanuda() {
    limpia();
    mandaTodo();
    lee().lista.forEach(r => { if (r.identificador) Foto.cola.destino(r.reg, r.identificador); });
    return Foto.cola.reanuda();
  }

  /* Los ya publicados a los que no les falta nada sobran aquí: el servidor los pone en la lista. */
  function limpia() {
    const caja = copia(lee()), dia = Date.now() - 86400000;
    const quedan = caja.lista.filter(r => r.estado === 'borrador' || falta(r) || r.tocado > dia || Foto.cola.faltan(r.reg));
    if (quedan.length !== caja.lista.length) { caja.lista = quedan; escribe(caja); }
  }

  /* ---------- La guía vista ---------- */

  const guiaVista = () => { if (global.LEGADOS && LEGADOS.guiaVista) return true; try { return !!localStorage.getItem(GUIA); } catch (e) { return guiaEnMemoria; } };
  let guiaEnMemoria = false;
  function marcaGuia() {
    guiaEnMemoria = true;
    try { if (localStorage.getItem(GUIA) === '2') return; localStorage.setItem(GUIA, '1'); } catch (e) { /* queda en la memoria */ }
    if (global.LEGADOS && LEGADOS.guiaVista) return;
    Comun.pide('/api/guia_vista', { metodo: 'POST', datos: {} }).then(() => { try { localStorage.setItem(GUIA, '2'); } catch (e) { /* igual llegó */ } }, () => { /* se manda la próxima vez */ });
  }
  try { if (localStorage.getItem(GUIA) === '1') marcaGuia(); } catch (e) { /* sin marca no hay nada que mandar */ }

  global.Registro = {
    PASOS: PASOS, todos: todos, busca: busca, nuevo: nuevo, sinEmpezar: sinEmpezar, cambia: cambia, borra: borra, pon: pon, aMedias: aMedias, vista: vista,
    trae: trae, aplica: aplica, vivo: reg => vivos[reg] || null, topeFotos: topeFotos, escogePlan: escogePlan, sigueA: sigueA, nombre: nombreDe,
    falta: falta, hayTrabajo: hayTrabajo, manda: manda, mandaTodo: mandaTodo, reanuda: reanuda, pausa: reg => pausas[reg] || '',
    sigue: reg => { delete pausas[reg]; return manda(reg); },
    alCambiar: fn => { oyentes.push(fn); return () => { const n = oyentes.indexOf(fn); if (n >= 0) oyentes.splice(n, 1); }; },
    get guarda() { return !enMemoria; },
    guiaVista: guiaVista, marcaGuia: marcaGuia
  };
})(window);
