/* Las preguntas del asistente: qué dice cada una, qué revisa y qué guarda. No sabe nada del historial.
   Cada función recibe `c`, que le da asistente.js, y contesta:
   {titulo, cuerpo: [nodos], foco, acepta(), recoge(), escrito(), clave, tarjeta: {pide, grande, escondida}, alMostrar(), alQuitar(), alEvento(e), alEventoFoto(e)} */
(function (global) {
  'use strict';

  const n = Comun.nodo, boton = Comun.boton;
  const TOPES = () => Object.assign({ nombre: 120, frase: 120, historia: 8000, recuerdo: 1000 }, (global.LEGADOS && LEGADOS.topes) || {});
  const limpio = t => String(t || '').replace(/\s+/g, ' ').trim();
  const largo = t => Array.from(t).length;

  /* ---------- Piezas ---------- */

  let cuenta = 0;
  /* Un campo con su etiqueta. `que` es input, textarea o select. */
  function campo(etiqueta, que, atributos, ayuda) {
    const c = n(que, Object.assign({ id: 'cr-campo-' + (++cuenta) }, atributos));
    if (atributos && 'value' in atributos) c.value = atributos.value;
    const dentro = [n('span', etiqueta), c], caja = n('label.campo', { for: c.id }, dentro);
    if (ayuda) { const a = n('span.nota', { id: c.id + '-a' }, ayuda); c.setAttribute('aria-describedby', a.id); caja.appendChild(a); }
    caja.campo = c;
    return caja;
  }
  const principal = texto => n('button.btn.btn-gold.fija', { type: 'submit' }, texto);
  const segundo = (texto, fn) => boton(texto, 'btn-secondary', fn);
  const tercero = (texto, fn) => boton(texto, 'btn-texto', fn);
  const caja = () => n('div.error', { role: 'alert' });
  const enlace = (texto, fn) => n('button.enlace', { type: 'button', onclick: fn }, texto);
  const afuera = (texto, href, clase) => n('a' + (clase || '.enlace'), { href: href, target: '_blank', rel: 'noopener' }, texto);
  const ayudaGeneral = () => (LEGADOS.ayuda && LEGADOS.ayuda.general) || '';
  const crece = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 3 + 'px'; };

  /* ---------- Nombre ---------- */

  const PEGADAS = ['de', 'del', 'la', 'las', 'los', 'y'];
  const sugiere = t => t.toLocaleLowerCase('es').split(' ').map((p, i) => i && PEGADAS.indexOf(p) >= 0 ? p : p.replace(/(^|[-'’])(\p{L})/gu, (todo, antes, l) => antes + l.toLocaleUpperCase('es'))).join(' ');
  const raro = t => /\p{L}{2}/u.test(t) && (t === t.toLocaleLowerCase('es') || t === t.toLocaleUpperCase('es')) && sugiere(t) !== t;
  const completo = v => [v.nombres, v.apellidos].filter(Boolean).join(' ');

  function nombre(c) {
    const r = c.r, v = r.aMedias.nombre || r.datos, e = caja();
    const cN = campo('Nombres', 'input', { type: 'text', name: 'recordado-nombres', autocomplete: 'off', autocapitalize: 'words', spellcheck: 'false', enterkeyhint: 'next', value: v.nombres || '' });
    const cA = campo('Apellidos (si quieres ponerlos)', 'input', { type: 'text', name: 'recordado-apellidos', autocomplete: 'off', autocapitalize: 'words', spellcheck: 'false', enterkeyhint: 'go', value: v.apellidos || '' });
    const N = cN.campo, A = cA.campo, web = n('input', { type: 'text', name: 'web', autocomplete: 'off', tabindex: '-1' });
    const lee = () => ({ nombres: limpio(N.value), apellidos: limpio(A.value) });
    const sobra = v => Comun.sobran(completo(v), TOPES().nombre);
    const avanza = v => {
      Registro.cambia(c.reg, y => { y.empezado = true; if (web.value) y.web = web.value; });
      Registro.pon(c.reg, 'nombre', v); Registro.aMedias(c.reg, 'nombre', null);
      c.sigue();
    };
    N.addEventListener('keydown', ev => { if (ev.key === 'Enter' && limpio(N.value)) { ev.preventDefault(); A.focus(); } });
    const hayPlanes = (LEGADOS.planes || []).length > 0;
    return {
      titulo: '¿A quién quieres recordar?', foco: N, clave: 'nombre', tarjeta: { pide: 'nombre' },
      cuerpo: [
        n('p', 'Escribe su nombre como quieres que se lea.'), cN, cA, e,
        n('div.trampa', { 'aria-hidden': 'true' }, n('label', ['Página', web])),
        principal(r.empezado ? 'Guardar y seguir' : 'Empezar su homenaje'),
        LEGADOS.textoPrecio || hayPlanes ? n('p', [LEGADOS.textoPrecio || '', ' '].concat(hayPlanes ? enlace('Cuánto cuesta', ev => c.precio(ev.currentTarget)) : [])) : '',
        n('p', 'Un solo nombre está bien. También sirve el nombre con el que todos le decían.'),
        n('p.nota', ['Guardamos lo que escribas para armar el homenaje. Solo lo ves tú, y quien cuida este sitio, hasta que lo publiques. ', afuera('Cómo cuidamos tus datos.', '/privacidad')])
      ],
      escrito: () => ({ nombres: N.value, apellidos: A.value }),
      alEscribir: () => { Comun.calla(N, e); Comun.calla(A, e); c.tarjeta({ nombre: completo(lee()) }); c.pie(!!limpio(N.value)); },
      recoge: () => {
        const v = lee();
        // Antes de «Empezar su homenaje» nada sale del aparato: todavía no ha leído qué se hace con lo que escribe.
        if (!v.nombres || sobra(v) || !Registro.busca(c.reg).empezado) return false;
        Registro.pon(c.reg, 'nombre', v); return true;
      },
      acepta: () => {
        const v = lee(), mucho = sobra(v);
        if (!v.nombres) return c.falla(N, e, 'Escribe al menos un nombre para poder empezar.');
        if (mucho) return c.falla(largo(v.apellidos) > largo(v.nombres) ? A : N, e, mucho);
        if (raro(completo(v)) && r.nombreAsi !== completo(v)) { Registro.aMedias(c.reg, 'nombre', v); return c.abre('nombre-como'); }
        avanza(v);
      },
      error: texto => c.falla(N, e, texto),
      avanza: avanza
    };
  }

  function nombreComo(c) {
    const v = c.r.aMedias.nombre || c.r.datos, escrito = completo(v), bien = sugiere(escrito);
    const cuantas = limpio(v.nombres).split(' ').length, partes = bien.split(' ');
    const con = (x, asi) => { Registro.cambia(c.reg, y => { y.nombreAsi = asi; y.empezado = true; }); Registro.pon(c.reg, 'nombre', x); Registro.aMedias(c.reg, 'nombre', null); c.sigue(); };
    return {
      titulo: '¿Cómo prefieres que se lea?',
      cuerpo: [n('p', 'Lo escribiste así: ' + escrito + '.'), principal(bien), tercero('Dejarlo como lo escribí', () => con({ nombres: v.nombres, apellidos: v.apellidos }, escrito))],
      acepta: () => con({ nombres: partes.slice(0, cuantas).join(' '), apellidos: partes.slice(cuantas).join(' ') }, bien)
    };
  }

  /* ---------- Fechas ---------- */

  const MESES = Fechas.meses.map(m => m.charAt(0).toUpperCase() + m.slice(1));
  const vaciaF = () => ({ dia: '', mes: 0, anio: '' });
  const partesDe = r => {
    const p = r.datos.partes || Fechas.parte(r.datos.fechas) || {};
    return { nacio: Object.assign(vaciaF(), p.nacio), fallecio: Object.assign(vaciaF(), p.fallecio) };
  };
  const sinNada = f => !f.dia && !+f.mes && !f.anio;
  const num = x => (x ? String(x).trim() : '');

  function fecha(cual) {
    return c => {
      const r = c.r, otra = cual === 'nacio' ? 'fallecio' : 'nacio', titulo = (cual === 'nacio' ? '¿Cuándo nació ' : '¿Cuándo falleció ') + c.nombres + '?';
      // Hay homenajes con las fechas escritas a mano, como «abril del 48»: esas no se parten ni se tocan.
      if (r.datos.fechas && !r.datos.partes && !Fechas.parte(r.datos.fechas)) return fechasLibres(c, cual, titulo);
      const v = r.aMedias[cual] || partesDe(r)[cual], e = caja();
      const cD = campo('Día', 'input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', maxlength: '2', enterkeyhint: 'next', value: num(v.dia) });
      const cM = campo('Mes', 'select', { autocomplete: 'off' });
      const cA = campo('Año', 'input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', maxlength: '4', enterkeyhint: 'go', value: num(v.anio) });
      const D = cD.campo, M = cM.campo, A = cA.campo, de = { dia: D, mes: M, anio: A };
      M.appendChild(n('option', { value: '0' }, ''));
      MESES.forEach((m, i) => M.appendChild(n('option', { value: String(i + 1) }, m)));
      M.value = String(+v.mes || 0);
      const escrito = () => ({ dia: D.value.trim(), mes: +M.value, anio: A.value.trim() });
      const ambas = () => { const p = partesDe(Registro.busca(c.reg)); p[cual] = escrito(); return p; };
      const calla = () => [D, M, A].forEach(x => Comun.calla(x, e));
      const pon = p => { const t = Fechas.arma(p); Registro.pon(c.reg, 'fechas', { fechas: t, partes: Fechas.parte(t) }); Registro.aMedias(c.reg, cual, null); };
      const sinFecha = () => { const p = partesDe(Registro.busca(c.reg)); p[cual] = vaciaF(); pon(p); };
      [D, A].forEach((x, i) => x.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !i) { ev.preventDefault(); M.focus(); } }));
      return {
        titulo: titulo, foco: D, clave: cual, tarjeta: { pide: 'fechas' }, escrito: escrito,
        cuerpo: [
          n('p', 'Si solo sabes el año, escribe solo el año.'),
          n('div.fechas-campos', [cD, cM, cA]), e, principal('Guardar y seguir'),
          tercero('No sé la fecha', () => { sinFecha(); c.sigue({ dice: 'Está bien. Puedes ponerla otro día.' }); })
        ],
        alEscribir: () => { calla(); const p = ambas(); if (!Fechas.revisa(p)) c.tarjeta({ fechas: Fechas.arma(p) }); },
        recoge: () => { const p = ambas(); if (sinNada(p[cual]) || Fechas.revisa(p)) return false; pon(p); return true; },
        acepta: () => {
          const p = ambas();
          if (sinNada(p[cual])) { sinFecha(); return c.sigue({ dice: 'Está bien. Puedes ponerla otro día.' }); }
          const mal = Fechas.revisa(p);
          if (!mal) { pon(p); return c.sigue(); }
          if (mal.cual === 'las-dos') return c.falla(A, e, mal.texto, [
            segundo('Corregir cuándo nació', () => corrige('nacio')), tercero('Corregir cuándo falleció', () => corrige('fallecio'))
          ]);
          if (mal.cual !== cual) return c.va(mal.cual);
          c.falla(de[mal.campo] || A, e, mal.texto, mal.propone ? [
            segundo('Sí, ' + mal.propone, () => { A.value = mal.propone; calla(); c.acepta(); }),
            tercero('No, lo corrijo', () => { calla(); A.focus(); A.select(); c.acomoda(); })
          ] : []);
          function corrige(q) {
            if (q === cual) { calla(); A.focus(); A.select(); return c.acomoda(); }
            Registro.aMedias(c.reg, cual, escrito());
            c.va(otra);
          }
        },
        error: texto => c.falla(A, e, texto)
      };
    };
  }

  function fechasLibres(c, cual, titulo) {
    const e = caja(), a = c.r.aMedias.fechas, f = campo('Sus fechas', 'input', { type: 'text', autocomplete: 'off', enterkeyhint: 'go', value: a ? a.fechas : c.r.datos.fechas }, 'Como las recuerdes: 1948 - 2023, o con día y mes.'), F = f.campo;
    const lee = () => limpio(F.value);
    const pon = t => { const p = Fechas.parte(t); Registro.pon(c.reg, 'fechas', { fechas: p ? Fechas.arma(p) : t, partes: p }); Registro.aMedias(c.reg, 'fechas', null); };
    const tope = () => Comun.sobran(lee(), TOPES().fechas || 60);
    return {
      titulo: titulo, foco: F, clave: 'fechas', tarjeta: { pide: 'fechas' }, escrito: () => ({ fechas: F.value }),
      cuerpo: [f, e, principal('Guardar y seguir'), tercero('No sé la fecha', () => { pon(''); c.sigue({ dice: 'Está bien. Puedes ponerla otro día.' }); })],
      alEscribir: () => { Comun.calla(F, e); c.tarjeta({ fechas: lee() }); },
      recoge: () => { if (!lee() || tope()) return false; pon(lee()); return true; },
      acepta: () => { if (tope()) return c.falla(F, e, tope()); pon(lee()); c.sigue(lee() ? {} : { dice: 'Está bien. Puedes ponerla otro día.' }); },
      error: texto => c.falla(F, e, texto)
    };
  }

  /* ---------- Su foto ---------- */

  let porRevisar = null;                 // la que se está mirando y todavía no se acepta: {reg, foto, recorte}
  const puestas = {};                    // la última aceptada de cada homenaje, para verla en la tarjeta mientras viaja

  /* La foto que va en la tarjeta: la de este momento, la que espera en el aparato, o la del servidor. */
  function fotoDe(r) {
    if (puestas[r.reg]) return puestas[r.reg];
    const cola = Foto.cola.lista(r.reg, 'perfil'), ultima = cola[cola.length - 1];
    return { foto: ultima ? ultima.src : r.foto || '', recorte: null };
  }
  const olvidaFoto = reg => { delete puestas[reg]; };

  function escoge(c, e, opciones, zona) {
    Foto.escoge(opciones, archivos => recibe(c, e, archivos, zona));
  }
  async function recibe(c, e, archivos, zona) {
    if (!c.viva) return;
    Comun.calla(null, e);
    if (!archivos.length) return c.falla(null, e, Foto.textos.ninguna());
    const espera = n('p', { role: 'status', tabindex: '-1' }, Foto.textos.preparando());
    zona.hidden = true; zona.parentNode.insertBefore(espera, zona); c.acomoda(); espera.focus({ preventScroll: true });
    let foto = null, mal = null;
    try { foto = await Foto.lee(archivos[0], { topeMb: TOPES().foto_mb }); } catch (x) { mal = x; }
    if (!c.viva) return;
    espera.remove(); zona.hidden = false;
    if (mal) return c.falla(null, e, mal.texto || Foto.textos.noAbre());
    porRevisar = { reg: c.reg, foto: foto, recorte: foto.talCual ? null : Foto.recorteInicial(foto), pequena: foto.pequena };
    c.abre('foto-cara', { junto: c.vista === 'foto-cara' });
  }
  /* Se acepta y se sigue: la foto viaja por detrás y nadie la espera. */
  function aceptaFoto(c) {
    const p = porRevisar, r = c.r;
    porRevisar = null;
    puestas[c.reg] = { foto: p.foto, recorte: p.recorte };
    Registro.cambia(c.reg, y => { y.hayFoto = true; });
    c.mandaFoto(Foto.recorta(p.foto, p.recorte).then(b => Foto.cola.pon(c.reg, 'perfil', b, { identificador: r.identificador })));
    c.sigue({ destino: 'mas-fotos' });
  }

  function foto(c) {
    const r = c.r, ya = fotoDe(r);
    if (r.hayFoto && (ya.foto || r.foto)) return fotoPuesta(c, ya);
    const e = caja(), zona = n('div.pregunta', [
      n('button.btn.btn-gold.fija', { type: 'button', onclick: () => escoge(c, e, {}, zona) }, 'Escoger una foto'),
      Aparato.esTactil ? segundo('La tengo en papel', () => c.abre('foto-papel')) : '',
      tercero('Ahora no tengo una foto', () => c.sigue({ destino: 'frase' }))
    ].filter(Boolean));
    return {
      titulo: 'Agrega una foto de ' + c.nombres,
      cuerpo: [n('p', Aparato.esTactil ? 'Se van a abrir las fotos de ' + Aparato.tu + '. Toca la que más te guste.' : 'Escoge una foto de este computador, o arrástrala hasta aquí.'), e, zona],
      alMostrar: () => arrastre(c, archivos => recibe(c, e, archivos, zona))
    };
  }
  const arrastre = (c, fn) => { if (Aparato.esComputador) c.alQuitar(Foto.arrastre(c.cajon, fn)); };

  function fotoPuesta(c, ya) {
    const e = caja(), zona = n('div.pregunta', [
      n('button.btn.btn-gold.fija', { type: 'submit' }, 'Sí, se ve bien'),
      typeof ya.foto === 'object' && !ya.foto.talCual ? segundo('Acomodar la foto', () => { porRevisar = { reg: c.reg, foto: ya.foto, recorte: ya.recorte }; c.abre('foto-acomodar'); }) : '',
      segundo('Escoger otra', () => escoge(c, e, {}, zona))
    ].filter(Boolean));
    return {
      titulo: '¿Se ve bien su cara?', tarjeta: { grande: true }, cuerpo: [e, zona],
      acepta: () => c.sigue({ destino: 'mas-fotos' }),
      alMostrar: () => arrastre(c, archivos => recibe(c, e, archivos, zona))
    };
  }

  function fotoCara(c) {
    const p = porRevisar && porRevisar.reg === c.reg ? porRevisar : null;
    if (!p) return null;                 // recargó sin haberla aceptado: hay que escogerla otra vez
    const e = caja(), otra = () => escoge(c, e, {}, zona);
    // Si el aparato no la puede mostrar, no se pregunta por una cara que no se ve.
    const zona = n('div.pregunta', p.pequena
      ? [principal('Dejarla así'), segundo('Escoger otra', otra)]
      : p.foto.talCual ? [principal('Seguir'), segundo('Escoger otra', otra)]
        : [principal('Sí, se ve bien'), segundo('Acomodar la foto', () => c.abre('foto-acomodar')), tercero('Escoger otra', otra)]);
    return {
      titulo: p.foto.talCual ? 'Agrega una foto de ' + c.nombres : '¿Se ve bien su cara?', tarjeta: { grande: true, foto: p.foto.talCual ? null : p.foto, recorte: p.recorte },
      cuerpo: [p.pequena ? n('p', Foto.textos.pequena()) : p.foto.talCual ? n('p', Aparato.dice('Este {aparato} no la puede mostrar aquí, pero sí la podemos guardar.')) : '', e, zona],
      acepta: () => aceptaFoto(c),
      alMostrar: () => arrastre(c, archivos => recibe(c, e, archivos, zona))
    };
  }

  function fotoPapel(c) {
    const e = caja(), zona = n('div.pregunta', [
      n('button.btn.btn-gold.fija', { type: 'button', onclick: () => escoge(c, e, { camara: true }, zona) }, 'Abrir la cámara'),
      tercero('Mejor escojo una ' + Aparato.del, () => escoge(c, e, {}, zona))
    ]);
    return {
      titulo: 'Tómale una foto a la de papel',
      cuerpo: [n('p', Aparato.dice('Ponla sobre una mesa, cerca de una ventana y sin flash. Sostén el {aparato} encima y toma la foto.')), e, zona]
    };
  }

  function fotoAcomodar(c) {
    const p = porRevisar && porRevisar.reg === c.reg ? porRevisar : null;
    if (!p) return null;
    const marco = n('div.encuadre'), mandos = n('div.mandos');
    let recorte = p.recorte;
    return {
      titulo: 'Acomoda la foto', tarjeta: { escondida: true, foto: p.foto, recorte: p.recorte }, foco: 'titulo',
      cuerpo: [n('p', Aparato.esComputador ? 'Muévela con el ratón o con estos botones.' : 'Muévela con el dedo o con estos botones.'), marco, mandos, principal('Así está bien')],
      alMostrar: () => { const q = Foto.encuadre(marco, p.foto, { recorte: p.recorte, mandos: mandos, alCambiar: x => { recorte = x; c.tarjeta({ foto: p.foto, recorte: x }); } }); c.alQuitar(() => q.quita()); },
      acepta: () => { porRevisar.recorte = recorte; aceptaFoto(c); }
    };
  }

  /* ---------- Más fotos ---------- */

  /* Las que ya tiene el servidor y las que van en camino desde este aparato. */
  function fotosDe(reg) {
    const vivo = Registro.vivo(reg), cola = Foto.cola.lista(reg, 'galeria'), aqui = {};
    cola.forEach(f => { if (f.fotoId !== null) aqui[f.fotoId] = true; });
    return ((vivo && vivo.galeria) || []).filter(f => !aqui[f.id]).map(f => ({ src: f.url, servidor: f.id })).concat(cola.map(f => ({ src: f.src, cola: f.id })));
  }

  function masFotos(c) {
    const e = caja(), lista = n('ul.miniaturas'), zona = n('div.pregunta'), leyendo = n('p', { role: 'status', hidden: true }, Foto.textos.preparando());
    const bEscoge = n('button.btn.btn-gold', { type: 'button', onclick: () => Foto.escoge({ varias: true }, recibeVarias) }, 'Escoger fotos');
    const bSigue = n('button.btn.btn-secondary', { type: 'submit' }, 'Seguir');
    let firma = null;
    zona.append(bEscoge, bSigue);

    function pinta() {
      const hay = fotosDe(c.reg), nueva = hay.map(f => f.cola || 's' + f.servidor).join();
      if (nueva === firma) return;
      firma = nueva; lista.textContent = '';
      hay.forEach((f, i) => {
        const b = n('button', { type: 'button', 'aria-label': 'Quitar esta foto, la número ' + (i + 1), onclick: () => quita(f, b) }, 'Quitar esta foto');
        lista.appendChild(n('li', [n('img', { src: f.src, alt: 'Foto ' + (i + 1), decoding: 'async' }), b]));
      });
      // Un solo dorado: primero el de escoger, y cuando ya hay fotos, el de seguir.
      bEscoge.className = 'btn ' + (hay.length ? 'btn-secondary' : 'btn-gold'); bSigue.className = 'btn ' + (hay.length ? 'btn-gold fija' : 'btn-secondary');
      c.acomoda();
    }
    async function quita(f, b) {
      if (b.getAttribute('aria-disabled')) return;
      b.setAttribute('aria-disabled', 'true'); Comun.calla(null, e);
      try {
        if (f.cola) await Foto.cola.quita(f.cola);
        else {
          await Comun.pide('/eliminar_foto/' + encodeURIComponent(f.servidor), { metodo: 'DELETE' });
          const vivo = Registro.vivo(c.reg);
          if (vivo) { vivo.galeria = vivo.galeria.filter(g => g.id !== f.servidor); if (vivo.fotos_que_caben !== null && vivo.fotos_que_caben !== undefined) { vivo.fotos_que_caben++; Foto.cola.tope(c.reg, vivo.fotos_que_caben, Registro.topeFotos(vivo)); } }
        }
      } catch (x) { if (c.viva) { b.removeAttribute('aria-disabled'); c.falla(null, e, x.texto || Comun.NO_SE_GUARDO); } return; }
      if (!c.viva) return;
      pinta();
      const queda = lista.querySelector('button') || bEscoge;
      queda.focus({ preventScroll: true });
    }
    function sobran(texto, ayuda) {
      e.textContent = '';
      const vivo = Registro.vivo(c.reg), hay = fotosDe(c.reg).length, tope = (vivo && Registro.topeFotos(vivo)) || TOPES().fotos, lista = Registro.escogePlan(c.reg) ? Ventanas.planes() : [];
      const este = lista.find(p => p.fotos === tope), otro = lista.find(p => p.fotos > tope && p.fotos >= hay);
      // Al escoger el otro, las que están esperando siguen solas: no hay que quitar nada todavía.
      if (este && otro) e.appendChild(n('span', 'En el plan ' + este.nombre + ' caben ' + este.fotos + ' fotos y en el ' + otro.nombre + ', ' + otro.fotos + '. El plan se escoge más adelante: si es el ' + otro.nombre + ', se guardan todas.'));
      else e.appendChild(n('span', texto));
      if (!otro && ayuda && ayudaGeneral()) e.appendChild(n('span', ['¿Necesitas más espacio? ', afuera('Escríbenos por WhatsApp', ayudaGeneral())]));
      c.acomoda();
    }
    async function recibeVarias(archivos) {
      if (!c.viva) return;
      Comun.calla(null, e);
      if (!archivos.length) return;
      zona.hidden = true; leyendo.hidden = false; c.acomoda();
      const leidas = await Foto.leeVarias(archivos, { topeMb: TOPES().foto_mb });
      // Aunque ya esté en otra pregunta: las escogió, así que se guardan.
      if (leidas.fotos.length) await Foto.cola.pon(c.reg, 'galeria', leidas.fotos, { identificador: c.r.identificador, fallaron: leidas.fallaron });
      if (!c.viva) return;
      zona.hidden = false; leyendo.hidden = true;
      if (!leidas.fotos.length) c.falla(null, e, leidas.texto);
      pinta(); c.acomoda();
    }
    return {
      titulo: '¿Quieres poner más fotos?',
      cuerpo: [n('p', 'Se verán en una galería dentro del homenaje. Puedes escoger varias a la vez.'), lista, e, leyendo, zona],
      acepta: () => c.sigue(),
      alMostrar: () => { pinta(); arrastre(c, recibeVarias); if (!Registro.vivo(c.reg) && c.r.identificador) Registro.trae(c.reg).then(() => c.viva && pinta(), () => {}); },
      alEventoFoto: ev => {
        if (ev.clase !== 'galeria') return false;
        pinta();
        if (ev.que === 'sobran') { sobran(ev.texto, ev.ayuda); return true; }
        if (ev.que === 'quitada') Comun.calla(null, e);
        return false;
      }
    };
  }

  /* ---------- La frase ---------- */

  const FRASES = ['Siempre en mi corazón', 'Siempre en nuestros corazones', 'Gracias por tanto amor'];
  function frase(c) {
    const r = c.r, e = caja(), f = campo('Su frase', 'textarea.crece', { rows: '1', autocomplete: 'off', enterkeyhint: 'go', value: r.aMedias.frase ? r.aMedias.frase.frase : r.datos.frase }), F = f.campo;
    F.style.minHeight = '3.375rem';
    const lee = () => limpio(F.value);
    const tocadas = n('div.opciones', { role: 'group', 'aria-label': 'Frases para escoger' }, FRASES.map(t => n('button.opcion', { type: 'button', 'aria-pressed': 'false', onclick: () => { F.value = lee() === t ? '' : t; F.dispatchEvent(new Event('input', { bubbles: true })); } }, t)));
    const marca = () => Array.prototype.forEach.call(tocadas.children, b => b.setAttribute('aria-pressed', String(b.textContent === lee())));
    const pon = t => { Registro.pon(c.reg, 'frase', { frase: t }); Registro.aMedias(c.reg, 'frase', null); };
    const mucho = () => Comun.sobran(lee(), TOPES().frase);
    F.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); c.acepta(); } });
    marca();
    return {
      titulo: '¿Quieres poner una frase?', clave: 'frase', tarjeta: { pide: 'frase' }, escrito: () => ({ frase: F.value }),
      cuerpo: [n('p', 'Va debajo de su nombre. Toca una o escribe la tuya.'), tocadas, f, e, principal('Guardar y seguir'), tercero('Seguir sin frase', () => { pon(''); c.sigue(); })],
      alEscribir: () => { Comun.calla(F, e); marca(); crece(F); c.tarjeta({ frase: lee() }); },
      recoge: () => { if (!lee() || mucho()) return false; pon(lee()); return true; },
      acepta: () => { if (mucho()) return c.falla(F, e, mucho()); pon(lee()); c.sigue(); },
      alMostrar: () => crece(F),
      error: texto => c.falla(F, e, texto)
    };
  }

  /* ---------- La historia ---------- */

  const limpiaHistoria = t => String(t || '').replace(/\r/g, '').replace(/[ \t]+\n/g, '\n').trim();
  function campoHistoria(texto) {
    return campo('Su historia', 'textarea.crece', { rows: Aparato.esTactil && innerWidth < 600 ? '6' : '10', autocomplete: 'off', value: texto });
  }
  const ponHistoria = (c, t) => { Registro.pon(c.reg, 'historia', { historia: t }); ['historia', 'historia-asi', 'historia-preguntas'].forEach(k => Registro.aMedias(c.reg, k, null)); };

  function historia(c) {
    const r = c.r, e = caja(), f = campoHistoria(r.aMedias.historia ? r.aMedias.historia.historia : r.datos.historia), F = f.campo;
    const lee = () => limpiaHistoria(F.value), mucho = () => Comun.sobran(lee(), TOPES().historia);
    const guarda = () => { if (mucho()) return false; Registro.pon(c.reg, 'historia', { historia: lee() }); Registro.aMedias(c.reg, 'historia', null); return true; };
    return {
      titulo: 'Cuéntanos de ' + c.nombres, clave: 'historia', foco: F, escrito: () => ({ historia: F.value }),
      cuerpo: [
        n('p', 'Escribe como si se lo contaras a alguien. Una sola línea está bien.'),
        n('button.btn.btn-texto.junto-al-texto', { type: 'button', onclick: () => { if (mucho()) return c.falla(F, e, mucho()); if (lee()) guarda(); c.abre('historia-preguntas', { k: preguntaDonde(c) }); } }, 'No sé qué escribir'),
        f, e,
        Aparato.esTactil ? n('p.nota', '¿Prefieres hablar? Toca el micrófono del teclado y cuenta.') : '',
        principal('Guardar y seguir'),
        tercero('Escribirla otro día', () => { if (lee()) guarda(); c.sigue({ dice: 'Está bien. La historia puede esperar.' }); }),
        tercero('Agregar un recuerdo', () => { if (lee()) guarda(); c.abre('recuerdo'); })
      ],
      alEscribir: () => { Comun.calla(F, e); crece(F); c.tarjeta({ historia: lee() }); },
      recoge: () => !!lee() && guarda(),
      acepta: () => {
        if (mucho()) return c.falla(F, e, mucho());
        ponHistoria(c, lee());
        c.sigue(lee() ? {} : { dice: 'Está bien. La historia puede esperar.' });
      },
      alMostrar: () => crece(F),
      error: texto => c.falla(F, e, texto)
    };
  }

  /* Años cumplidos, o null si con lo que se sabe no se puede decir. Solo sirve para no hacer preguntas que duelan. */
  function anosDe(r) {
    const p = partesDe(r), a = p.nacio, b = p.fallecio;
    if (!+a.anio || !+b.anio) return null;
    const van = b.anio - a.anio, justo = +a.mes && +b.mes && (+a.mes !== +b.mes || (+a.dia && +b.dia));
    if (!justo) return { menos: van - 1, mas: van };
    const falta = +b.mes < +a.mes || (+b.mes === +a.mes && +b.dia < +a.dia);
    return { menos: van - falta, mas: van - falta };
  }
  function lasPreguntas(c) {
    const anos = anosDe(c.r), N = c.nombres, como = ['¿Cómo era?', N + ' era'], recuerdas = ['¿Qué es lo que más recuerdas?', 'Lo que más recuerdo es'];
    if (anos && anos.mas < 3) return [como, recuerdas, ['¿Qué quieres decirle?', 'Quiero decirte que']];
    return [['¿Dónde vivió?', N + ' vivió en'], anos && anos.menos >= 18 && ['¿A qué se dedicaba?', 'Se dedicaba a'], como,
      ['¿Qué le gustaba?', 'Le gustaba'], ['¿Qué decía siempre?', 'Siempre decía que'], recuerdas].filter(Boolean);
  }
  const respuestasDe = r => (r.aMedias['historia-preguntas'] || {}).respuestas || {};
  const preguntaDonde = c => { const m = c.r.aMedias['historia-preguntas']; return m && m.k ? Math.min(m.k, lasPreguntas(c).length) : 1; };
  /* Tal cual, con punto entre una y otra. El comienzo que nadie terminó no sale. */
  function juntas(c) {
    const resp = respuestasDe(c.r);
    return lasPreguntas(c).map(p => [limpio(resp[p[0]]), p[1]]).filter(x => x[0] && x[0].replace(/[.…\s]+$/, '') !== x[1]).map(x => /[.!?…]$/.test(x[0]) ? x[0] : x[0] + '.').join(' ');
  }

  function historiaPreguntas(c) {
    const todas = lasPreguntas(c), k = Math.min(Math.max(1, c.k || 1), todas.length), esta = todas[k - 1];
    const antes = respuestasDe(c.r)[esta[0]], f = campo(esta[0], 'textarea.crece', { rows: '2', autocomplete: 'off', value: antes === undefined || antes === '' ? esta[1] + ' ' : antes }), F = f.campo;
    f.firstChild.className = 'solo-lectores';
    const anota = (texto, kk) => { const resp = Object.assign({}, respuestasDe(c.r)); resp[esta[0]] = texto; Registro.aMedias(c.reg, 'historia-preguntas', { k: kk || k, respuestas: resp }); };
    const pasa = texto => {
      anota(texto, Math.min(k + 1, todas.length));
      if (k < todas.length) return c.abre('historia-preguntas', { k: k + 1 });
      if (!juntas(c) && !c.r.datos.historia) { Registro.aMedias(c.reg, 'historia-preguntas', null); return c.sigue({ dice: 'Está bien. La historia puede esperar.' }); }
      c.abre('historia-asi');
    };
    return {
      titulo: esta[0], tarjeta: { escondida: true }, foco: F,
      cuerpo: [n('p', 'Termina la frase, o cámbiala.'), f, principal('Siguiente'), tercero('Saltar esta', () => pasa(''))],
      alEscribir: () => { crece(F); anota(F.value); },
      acepta: () => pasa(F.value),
      alMostrar: () => { crece(F); F.setSelectionRange(F.value.length, F.value.length); }
    };
  }

  function historiaAsi(c) {
    const r = c.r, nuevo = juntas(c), junto = [r.datos.historia, nuevo].filter(Boolean).join('\n');
    const m = r.aMedias['historia-asi'], e = caja(), f = campoHistoria(m && m.de === junto ? m.texto : junto), F = f.campo;
    const lee = () => limpiaHistoria(F.value), mucho = () => Comun.sobran(lee(), TOPES().historia);
    return {
      titulo: 'Así quedó, con tus palabras', cuerpo: [n('p', 'Toca el texto si quieres cambiar algo.'), f, e, principal('Guardar y seguir')], foco: 'titulo',
      alEscribir: () => { Comun.calla(F, e); crece(F); c.tarjeta({ historia: lee() }); Registro.aMedias(c.reg, 'historia-asi', { texto: F.value, de: junto }); },
      acepta: () => { if (mucho()) return c.falla(F, e, mucho()); ponHistoria(c, lee()); c.sigue(); },
      alMostrar: () => { crece(F); c.tarjeta({ historia: lee() }); },
      error: texto => c.falla(F, e, texto)
    };
  }

  /* ---------- Un recuerdo ---------- */

  function recuerdo(c) {
    const m = c.r.aMedias.recuerdo || {}, e = caja();
    const cT = campo('¿Qué pasó?', 'input', { type: 'text', autocomplete: 'off', enterkeyhint: 'next', placeholder: 'El viaje a la costa', value: m.titulo || '' });
    const cA = campo('¿Cuándo fue?', 'input', { type: 'text', autocomplete: 'off', enterkeyhint: 'next', value: m.anio || '' }, 'Si solo sabes el año, está bien. Si no lo recuerdas, déjalo en blanco.');
    const cD = campo('Cuéntalo, si quieres', 'textarea.crece', { rows: '3', autocomplete: 'off', value: m.descripcion || '' });
    const T = cT.campo, A = cA.campo, D = cD.campo;
    [[T, A], [A, D]].forEach(p => p[0].addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); p[1].focus(); } }));
    return {
      titulo: '¿Qué recuerdo quieres guardar?', foco: T, clave: 'recuerdo', escrito: () => ({ titulo: T.value, anio: A.value, descripcion: D.value }),
      cuerpo: [cT, cA, cD, e, principal('Guardar este recuerdo'), tercero('Ahora no', () => c.sigue())],
      alEscribir: () => { [T, A, D].forEach(x => Comun.calla(x, e)); crece(D); },
      acepta: () => {
        const v = { titulo: limpio(T.value), anio: limpio(A.value), descripcion: limpiaHistoria(D.value) };
        if (!v.titulo) return c.falla(T, e, 'Escribe un título para este recuerdo.');
        const mal = [[T, v.titulo, 80], [A, v.anio, 40], [D, v.descripcion, TOPES().recuerdo]].map(x => [x[0], Comun.sobran(x[1], x[2])]).find(x => x[1]);
        if (mal) return c.falla(mal[0], e, mal[1]);
        Registro.cambia(c.reg, r => { r.recuerdos.push(Object.assign({ id: 'm' + Date.now().toString(36), enviado: false }, v)); delete r.aMedias.recuerdo; });
        c.manda();
        c.cambia({
          titulo: 'Quedó guardado.', cuerpo: [principal('Seguir'), segundo('Agregar otro', () => c.repite())],
          acepta: () => c.sigue()
        });
      },
      alMostrar: () => crece(D)
    };
  }

  /* ---------- La clave de la familia ---------- */

  function clave(c) {
    let r = c.r;
    const otroDia = () => tercero('Seguir otro día', ev => c.salir(ev.currentTarget));
    if (r.clave && r.claveGuardada) return claveLista(c, r.clave, otroDia);
    if (r.tieneClave && !r.clave && !r.claveNueva) return {
      titulo: 'La clave de la familia',
      cuerpo: [n('p', 'Este homenaje ya tiene su clave. Si no la recuerdas, pon una nueva: la anterior deja de servir.'), principal('Seguir con la que tiene'), segundo('Poner una nueva', () => c.abre('clave-otra'))],
      acepta: () => c.sigue()
    };
    if (!r.clave && !r.claveNueva) r = Registro.cambia(c.reg, y => { y.clave = Palabras.clave(); y.claveHecha = true; y.claveGuardada = false; y.vecesClave = 0; });
    const sinSenal = () => {
      const p = {
        titulo: 'La clave de la familia', alEvento: alEvento,
        cuerpo: [n('p', Aparato.dice('Para guardar la clave necesitamos señal. Lo demás ya está guardado en este {aparato}.')), principal('Intentar otra vez'), otroDia()],
        acepta: () => { esperando(); Registro.sigue(c.reg); }
      };
      c.cambia(p);
    };
    let reloj = 0;
    const esperaP = () => ({ titulo: 'La clave de la familia', cuerpo: [n('p', { role: 'status' }, 'Preparando la clave…'), otroDia()], alEvento: alEvento });
    const esperando = () => { clearTimeout(reloj); reloj = setTimeout(() => { if (c.viva && !Registro.busca(c.reg).claveGuardada) sinSenal(); }, 9000); c.cambia(esperaP()); };
    function alEvento(ev) {
      if (ev.que === 'clave') { clearTimeout(reloj); c.repite(); return false; }
      if (['sin-senal', 'falla', 'cupo', 'cerrada'].indexOf(ev.que) >= 0) { clearTimeout(reloj); if (c.viva) sinSenal(); return false; }
      return false;
    }
    return Object.assign(esperaP(), {
      alMostrar: () => {
        c.alQuitar(() => clearTimeout(reloj));
        reloj = setTimeout(() => { if (c.viva && !Registro.busca(c.reg).claveGuardada) sinSenal(); }, 9000);
        Registro.sigue(c.reg);
      }
    });
  }
  function claveLista(c, laClave, otroDia) {
    const sigue = principal('Ya la escribí'), partes = laClave.split(' ');
    const grande = n('p.clave', { 'aria-hidden': 'true' }, partes.reduce((l, p, i) => l.concat(i ? [' ', n('span.junto', p)] : n('span.junto', p)), []));
    const dicha = n('span.solo-lectores', { role: 'status' });
    const envia = segundo('Enviármela', async () => {
      const que = await c.enviarme(envia, { clave: true });
      if (que && que !== 'cerrado') sigue.textContent = 'Seguir';
    });
    return {
      titulo: 'Esta es la clave de la familia', foco: 'titulo',
      cuerpo: [grande, dicha, n('p', 'Cuando esté publicado, sirve para cambiar el homenaje desde otro celular. Para verlo no se necesita. Escríbela en un papel.'), sigue, envia,
        tercero('Prefiero escribir otra', () => c.abre('clave-otra')), otroDia()],
      acepta: () => c.sigue(),
      alMostrar: () => { setTimeout(() => { dicha.textContent = 'Esta es la clave de la familia: ' + laClave; }, 250); c.preparaEnlace(); }
    };
  }

  function claveOtra(c) {
    const e = caja(), f = campo('La clave de la familia', 'input', { type: 'text', name: 'clave-familia', autocomplete: 'off', autocapitalize: 'none', autocorrect: 'off', spellcheck: 'false', enterkeyhint: 'go' }), F = f.campo;
    const guarda = principal('Guardar esta clave'), deja = tercero('Dejar la que estaba', () => {
      Registro.cambia(c.reg, y => { const viajo = !!y.claveNueva; y.claveNueva = ''; delete y.malo.clave; if (viajo) y.claveGuardada = false; });
      c.manda(); c.vuelve();
    });
    let esperando = false, reloj = 0;
    const suelta = () => { esperando = false; clearTimeout(reloj); guarda.removeAttribute('aria-disabled'); guarda.textContent = 'Guardar esta clave'; };
    const sinSenal = () => {
      if (!esperando) return;
      suelta();
      // Pudo haber llegado sin que nos contestaran: si no sabemos cuál era la de antes, ya no se puede ofrecer volver a ella.
      if (!c.r.clave) deja.hidden = true;
      c.falla(null, e, 'Para guardar la clave necesitamos señal. Lo demás ya está guardado en este {aparato}.', [segundo('Intentar otra vez', () => c.acepta())]);
    };
    return {
      titulo: 'Escoge la clave de la familia', foco: F, clave: '', escrito: null,
      cuerpo: [n('p', 'Necesita 6 o más letras o números. No uses la del banco.'), f, e, guarda, deja],
      alEscribir: () => { Comun.calla(F, e); },
      acepta: () => {
        if (esperando) return;
        const t = limpio(F.value), igual = Comun.clave(t);
        Comun.calla(F, e);
        if (igual.replace(/[^a-z0-9]/g, '').length < 6) return c.falla(F, e, 'A la clave le faltan letras o números. Necesita 6 o más.');
        if (igual.length > 20) return c.falla(F, e, 'La clave quedó muy larga. Caben hasta 20 letras o números.');
        esperando = true; guarda.setAttribute('aria-disabled', 'true'); guarda.textContent = 'Guardando…';
        reloj = setTimeout(sinSenal, 32000);
        Registro.cambia(c.reg, y => { y.claveNueva = t; delete y.malo.clave; });
        Registro.sigue(c.reg);
      },
      alMostrar: () => c.alQuitar(() => clearTimeout(reloj)),
      alEvento: ev => {
        if (ev.que === 'clave' && !c.r.claveNueva) { suelta(); c.vuelve(); return false; }
        if (ev.que === 'error' && ev.grupo === 'clave') { suelta(); Registro.cambia(c.reg, y => { y.claveNueva = ''; delete y.malo.clave; }); c.falla(F, e, ev.texto); return true; }
        if (['sin-senal', 'falla', 'cupo'].indexOf(ev.que) >= 0) sinSenal();
        return false;
      }
    };
  }

  /* ---------- La persona responsable ---------- */

  function responsable(c) {
    const r = c.r, v = r.aMedias.responsable || r.datos, e = caja();
    const cN = campo('Tu nombre', 'input', { type: 'text', name: 'name', autocomplete: 'name', autocapitalize: 'words', enterkeyhint: 'next', value: v.contactoNombre || '' });
    const cT = campo('Tu teléfono', 'input', { type: 'tel', name: 'tel', autocomplete: 'tel', inputmode: 'tel', enterkeyhint: 'go', value: v.contactoTelefono || '' });
    const N = cN.campo, T = cT.campo;
    const lee = () => ({ contactoNombre: limpio(N.value), contactoTelefono: limpio(T.value) });
    const revisa = v => {
      const cifras = v.contactoTelefono.replace(/\D/g, '').length;
      if (!v.contactoNombre) return [N, 'Falta el nombre de la persona responsable.'];
      if (Comun.sobran(v.contactoNombre, TOPES().nombre)) return [N, Comun.sobran(v.contactoNombre, TOPES().nombre)];
      if (!v.contactoTelefono) return [T, 'Falta el teléfono de la persona responsable.'];
      if (cifras < 7 || cifras > 15 || v.contactoTelefono.length > 30 || /[^\d\s+\-.()]/.test(v.contactoTelefono)) return [T, 'Revisa el teléfono de la persona responsable.'];
      return null;
    };
    const pon = v => { Registro.pon(c.reg, 'responsable', v); Registro.aMedias(c.reg, 'responsable', null); };
    N.addEventListener('keydown', ev => { if (ev.key === 'Enter' && limpio(N.value)) { ev.preventDefault(); T.focus(); } });
    return {
      titulo: '¿Quién queda como responsable?', foco: N, clave: 'responsable', escrito: () => ({ contactoNombre: N.value, contactoTelefono: T.value }),
      cuerpo: [n('p', 'Es la persona con quien hablamos si hace falta. Tu nombre y tu teléfono no se ven en el homenaje: los ven quien tenga el enlace privado y Legados Angels.'),
        cN, cT, e, principal('Guardar y seguir'), tercero('Seguir otro día', ev => c.salir(ev.currentTarget))],
      alEscribir: () => { Comun.calla(N, e); Comun.calla(T, e); },
      recoge: () => { const v = lee(); if (revisa(v)) return false; pon(v); return true; },
      acepta: () => { const v = lee(), mal = revisa(v); if (mal) return c.falla(mal[0], e, mal[1]); pon(v); c.sigue(); },
      error: texto => c.falla(/teléfono/.test(texto) ? T : N, e, texto)
    };
  }

  /* ---------- El plan ---------- */

  const siEscribe = texto => /[Ee]scríbenos/.test(texto) && ayudaGeneral() ? afuera('Escríbenos por WhatsApp', ayudaGeneral()) : [];
  function plan(c) {
    const e = caja(), sigue = principal('Seguir'), lista = Ventanas.planes(), dias = LEGADOS.diasParaPagar, id = 'cr-plan-' + (++cuenta) + '-';
    const radios = lista.map(p => n('input', { type: 'radio', name: 'plan', value: p.plan, id: id + p.plan, 'aria-describedby': id + p.plan + '-trae' }));
    const alto = Ventanas.mejor(), escogido = (c.r.aMedias.plan || c.r.datos).plan || '';
    // La luz sale la primera vez, para mostrar lo que trae. A quien ya escogió no se le repite.
    const grupo = n('div.planes.escoger' + (escogido ? '' : '.brilla'), { role: 'radiogroup', 'aria-label': 'Plan' }, lista.map((p, i) => { const m = alto && alto.plan === p.plan; return n('div.plan' + (m ? '.mejor' : ''), [
      m && Ventanas.luz(),
      n('label', { for: id + p.plan }, [radios[i], n('span', [n('b', p.nombre), m && Ventanas.sello(), n('span.valor', p.precio_largo)].filter(Boolean))]),
      n('div.trae', { id: id + p.plan + '-trae' }, Ventanas.detalle(p))
    ].filter(Boolean)); }));
    // La tarjeta es más alta que la pantalla: si el navegador le pone el foco al círculo, la página brinca hasta él.
    grupo.addEventListener('click', ev => {
      const x = ev.target.tagName !== 'INPUT' && radios[Array.from(grupo.children).findIndex(y => y.contains(ev.target))];
      if (!x) return;
      ev.preventDefault();
      if (!x.checked) { x.checked = true; x.dispatchEvent(new Event('input', { bubbles: true })); }
    });
    const cual = () => lista[radios.findIndex(x => x.checked)];
    const calla = () => { Comun.calla(null, e); grupo.classList.remove('falta'); };
    function marca(clave) {
      radios.forEach(x => { if (clave !== undefined) x.checked = x.value === clave; });
      const p = cual();
      sigue.textContent = p ? 'Seguir con ' + p.nombre : 'Seguir';
    }
    const sobran = p => Math.max(0, fotosDe(c.reg).length - p.fotos);
    const pon = p => { Registro.pon(c.reg, 'plan', { plan: p.plan }); Registro.aMedias(c.reg, 'plan', null); };
    marca((c.r.aMedias.plan || c.r.datos).plan || '');
    return {
      titulo: '¿Qué plan prefieres?', tarjeta: { arriba: true }, foco: 'titulo', clave: 'plan',
      // En el celular el segundo queda debajo de la pantalla, y se puede escoger sin bajar: lo que vale cada uno y lo del año van antes.
      cuerpo: [n('p', 'Son dos: ' + lista.map(p => p.nombre + ', ' + p.precio_largo).join(', y ') + '. Mira qué trae cada uno y toca el que prefieras.'), Ventanas.alVencer(), grupo, e, Ventanas.losDos(),
        n('p', 'Se paga por Nequi, después de publicar.' + (dias > 0 ? ' Hay ' + dias + ' días.' : '') + ' Hasta pagar puedes cambiar de plan. El código para la placa te lo entregamos cuando se reciba el pago.'),
        sigue, tercero('Seguir otro día', ev => c.salir(ev.currentTarget))],
      escrito: () => { const p = cual(); return p ? { plan: p.plan } : null; },
      alEscribir: () => { calla(); marca(); },
      // Quien ya había escogido lo cambia solo con el botón: es plata, y salir de aquí no es aceptar.
      recoge: () => { const p = cual(); if (!p || c.r.paso === 'publicar' || sobran(p)) return false; pon(p); return true; },
      acepta: () => {
        const p = cual(), mas = p && sobran(p);
        calla();
        if (!p) { grupo.classList.add('falta'); return c.falla(null, e, 'Escoge uno de los dos planes.'); }
        if (mas) {
          const tiene = lista.find(x => x.plan === c.r.datos.plan && x.fotos > p.fotos), cabe = lista.find(x => !sobran(x));
          if (tiene) { Registro.aMedias(c.reg, 'plan', null); marca(tiene.plan); }
          return c.falla(null, e, 'Este homenaje ya tiene ' + (p.fotos + mas) + ' fotos y en el ' + p.nombre + ' caben ' + p.fotos + '.' + (tiene ? ' Sigue en ' + tiene.nombre + '.' : cabe ? ' En el ' + cabe.nombre + ' caben todas.' : ''),
            [segundo(mas === 1 ? 'Quitar 1 foto' : 'Quitar ' + mas + ' fotos', () => c.va('mas-fotos'))]);
        }
        pon(p); c.sigue();
      },
      error: texto => { marca(c.r.datos.plan || ''); c.falla(null, e, texto, siEscribe(texto)); }
    };
  }

  /* ---------- Publicar ---------- */

  function publicar(c) {
    const e = caja(), eBoton = caja(), marca = n('input', { type: 'checkbox', id: 'cr-autorizo' }), texto = n('span'), pago = n('div.pregunta'), casilla = n('label.casilla', { for: marca.id }, [marca, texto]);
    const quien = n('span'), b = principal('Publicar el homenaje'), otroDia = tercero('Seguir otro día', ev => c.salir(ev.currentTarget));
    const cuerpo = n('div.pregunta'), completo = n('a.btn.btn-texto', { href: '#' }, 'Verlo completo');
    const cargando = n('p', { role: 'status' }, 'Abriendo…');
    let version = null, enviando = false, otroPlan = '';

    /* La casilla sale sin marcar cada vez, y si cambia el texto que se acepta, también. */
    function pinta() {
      const h = Registro.vivo(c.reg), r = c.r;
      if (!h || !h.autorizacion) return false;
      if (h.autorizacion.version !== version) { version = h.autorizacion.version; texto.textContent = h.autorizacion.texto; marca.checked = false; }
      completo.href = h.url + '#como-visita';
      quien.textContent = r.datos.contactoNombre + ', ' + r.datos.contactoTelefono;
      pintaPago();
      if (cargando.parentNode) { cargando.remove(); cuerpo.hidden = false; }
      c.tarjeta({}); c.acomoda();
      return true;
    }
    function pintaPago() {
      const p = Ventanas.planes().find(x => x.plan === c.r.datos.plan), dias = LEGADOS.diasParaPagar, va = texto => enlace(texto, () => c.va('plan'));
      pago.textContent = ''; pago.hidden = !Registro.escogePlan(c.reg);
      if (pago.hidden) return;
      if (!p) return pago.append(n('p', ['Falta escoger el plan. ', va('Escoger')]));
      pago.append(n('p', ['Plan ' + p.nombre + ': ' + p.precio_largo + '. ', va('Cambiar')]),
        n('p', 'Se paga por Nequi. Puedes publicarlo hoy y pagar después.' + (dias > 0 ? ' Hay ' + dias + ' días. Si para entonces no se ha pagado, lo verá solo la familia hasta que se pague.' + (p.al_vencer ? '' : ' No se borra nada.') : '') + ' El código para la placa te lo entregamos cuando se reciba el pago.'));
      if (p.al_vencer) pago.append(n('p', p.al_vencer));
    }
    cuerpo.hidden = true;
    cuerpo.append(
      completo,
      n('p', 'Hasta ahora no estaba publicado. Desde hoy podrá visitarlo quien tenga el enlace, y tú podrás seguir cambiándolo.'),
      n('p', 'Quien lo visite podrá dejar un mensaje y encender una vela.'),
      n('p', ['Queda como responsable ', quien, '. ', enlace('Cambiar', () => c.va('responsable'))]),
      pago,      // antes de la casilla: marcarla es lo único que obliga a bajar hasta aquí
      casilla, e, n('p', afuera('Cómo cuidamos tus datos', '/privacidad')), eBoton, b, otroDia
    );
    marca.addEventListener('change', () => { Comun.calla(marca, e); casilla.classList.remove('falta'); });

    const fallaBoton = (texto, botones) => c.falla(null, eBoton, texto, botones);
    const sinSenal = texto => fallaBoton(texto || 'No hay señal en este momento. No se publicó, pero no se ha perdido nada.', [segundo('Intentar otra vez', () => { Comun.calla(null, eBoton); if (version === null) busca(); else publica(); })]);
    async function busca() {
      try { await Registro.trae(c.reg, { limite: 30000 }); } catch (x) {
        if (!c.viva || c.problema(x)) return;
        if (!pinta()) { cargando.remove(); c.cambia(sinAbrir(x)); }
        return;
      }
      if (c.viva) pinta();
    }
    const sinAbrir = x => ({ titulo: 'Mira cómo quedó', tarjeta: { grande: true }, cuerpo: [n('p', x.codigo === 0 ? 'No hay señal en este momento. No se publicó, pero no se ha perdido nada.' : x.texto), principal('Intentar otra vez'), otroDia], acepta: () => c.repite() });

    function ocupado(si) {
      enviando = si;
      b.textContent = si ? 'Publicando…' : 'Publicar el homenaje';
      if (si) b.setAttribute('aria-disabled', 'true'); else b.removeAttribute('aria-disabled');
      marca.disabled = si; otroDia.hidden = si;
    }
    async function publica(sinFoto) {
      if (enviando) return;
      Comun.calla(null, eBoton);
      const r = c.r;
      if (!r.tieneClave && !r.clave && !r.claveNueva) return c.va('clave', { texto: 'Falta la clave de la familia.' });
      if (!r.datos.contactoNombre || !r.datos.contactoTelefono) return c.va('responsable', { error: r.datos.contactoNombre ? 'Falta el teléfono de la persona responsable.' : 'Falta el nombre de la persona responsable.' });
      if (Registro.escogePlan(c.reg) && !r.datos.plan) return c.va('plan', { texto: 'Falta escoger el plan.' });
      if (!marca.checked) { casilla.classList.add('falta'); return c.falla(marca, e, 'Falta marcar la frase de arriba.'); }
      if (!sinFoto && Foto.cola.faltan(c.reg, 'perfil')) return esperaFoto();
      ocupado(true); otroPlan = '';
      const lento = setTimeout(() => { if (c.viva) { eBoton.textContent = ''; eBoton.appendChild(n('span', 'Está tardando un poco. No cierres esta página.')); c.acomoda(); } }, 8000);
      try {
        // Primero llega todo lo escrito: lo que se publica es lo que la persona está viendo.
        await Promise.race([Registro.sigue(c.reg), Tarjeta.espera(30000)]);
        const listo = c.r;
        if (Registro.falta(listo)) {
          const malo = Object.keys(listo.malo)[0];
          clearTimeout(lento); ocupado(false);
          if (!c.viva) return;
          if (malo) return c.va(c.preguntaDe(malo), { error: listo.malo[malo] });
          return sinSenal();
        }
        // No se pudo dejar el que escogió: antes de publicar tiene que ver con cuál quedó y cuánto vale.
        if (otroPlan) { clearTimeout(lento); ocupado(false); return c.viva && fallaBoton(otroPlan, siEscribe(otroPlan)); }
        const x = await Comun.pide('/api/homenajes/' + encodeURIComponent(listo.identificador) + '/publicar', {
          metodo: 'POST', repite: false, datos: { autorizo: true, version: version, contacto_nombre: listo.datos.contactoNombre, contacto_telefono: listo.datos.contactoTelefono }
        });
        clearTimeout(lento); Comun.calla(null, eBoton);
        return c.publicado(x.datos);
      } catch (x) {
        clearTimeout(lento); ocupado(false);
        if (!('codigo' in x)) throw x;
        if (c.viva) alFallar(x);
      }
    }
    async function alFallar(x) {
      // Ya se había mandado: pudo quedar publicado aunque la respuesta no llegara.
      if (x.codigo === 0) return sinSenal('Se cortó la conexión y no sabemos si alcanzó a publicarse. Toca Intentar otra vez para saberlo.');
      if (x.codigo === 400) {
        if (/marcar la frase/.test(x.texto)) { marca.checked = false; casilla.classList.add('falta'); return c.falla(marca, e, x.texto); }
        if (/responsable/.test(x.texto)) return c.va('responsable', { error: x.texto });
        if (/clave de la familia/.test(x.texto)) { Registro.cambia(c.reg, y => { y.tieneClave = false; y.claveGuardada = false; }); return c.va('clave', { texto: x.texto }); }
        version = null; marca.checked = false;
        await busca();
        if (c.viva) fallaBoton(x.texto);
        return;
      }
      if (x.codigo === 409) {
        await busca();
        const h = Registro.vivo(c.reg);
        if (h && h.estado !== 'borrador') return c.alHomenaje(h.url);
        return c.viva && fallaBoton(x.texto);
      }
      if (c.problema(x)) return;
      fallaBoton(x.codigo >= 500 && x.codigo !== 503 ? 'No pudimos publicarlo todavía. Todo está guardado. Inténtalo en unos minutos.' : x.texto);
    }
    function esperaFoto() {
      preguntaFoto = true;
      fallaBoton('Falta guardar la foto.', [
        segundo('Esperar la foto', () => {
          eBoton.textContent = ''; eBoton.appendChild(n('span', { role: 'status' }, Foto.textos.guardando().split('.')[0] + '.'));
          b.hidden = true; esperandoFoto = true; Foto.cola.intenta(c.reg);
        }),
        tercero('Publicar y que la foto llegue después', () => publica(true))
      ]);
    }
    let esperandoFoto = false, preguntaFoto = false;
    return {
      titulo: 'Mira cómo quedó', tarjeta: { grande: true, todo: true }, foco: 'titulo', cuerpo: [cargando, cuerpo],
      acepta: () => publica(),
      alEvento: ev => {
        const noQuedo = ev.que === 'error' && ev.grupo === 'plan';
        if (noQuedo || ev.que === 'plan' || ev.que === 'traido') { pintaPago(); c.acomoda(); }
        if (noQuedo) { if (enviando) otroPlan = ev.texto; else fallaBoton(ev.texto, siEscribe(ev.texto)); }
        return noQuedo;
      },
      alMostrar: () => { pinta(); busca(); if (Registro.falta(c.r)) Registro.sigue(c.reg); },
      alEventoFoto: ev => {
        if (ev.clase !== 'perfil') return false;
        if (!esperandoFoto) { if (ev.que === 'guardada' && preguntaFoto) { preguntaFoto = false; Comun.calla(null, eBoton); c.acomoda(); } return false; }
        if (ev.que === 'guardada') { esperandoFoto = false; b.hidden = false; Comun.calla(null, eBoton); publica(); return false; }
        if (['sin-senal', 'error', 'cupo', 'fallo'].indexOf(ev.que) >= 0) { esperandoFoto = false; b.hidden = false; fallaBoton(ev.texto, [segundo('Intentar otra vez', esperaDeNuevo), tercero('Publicar y que la foto llegue después', () => publica(true))]); return true; }
        return false;
        function esperaDeNuevo() { esperaFoto(); eBoton.querySelector('button').click(); }
      },
      ocupada: () => enviando
    };
  }

  global.Preguntas = {
    vistas: {
      nombre: nombre, 'nombre-como': nombreComo, nacio: fecha('nacio'), fallecio: fecha('fallecio'), foto: foto, 'foto-papel': fotoPapel, 'foto-cara': fotoCara, 'foto-acomodar': fotoAcomodar,
      'mas-fotos': masFotos, frase: frase, historia: historia, 'historia-preguntas': historiaPreguntas, 'historia-asi': historiaAsi, recuerdo: recuerdo,
      clave: clave, 'clave-otra': claveOtra, responsable: responsable, plan: plan, publicar: publicar
    },
    MADRE: { 'nombre-como': 'nombre', 'foto-papel': 'foto', 'foto-cara': 'foto', 'foto-acomodar': 'foto', 'historia-preguntas': 'historia', 'historia-asi': 'historia', recuerdo: 'historia', 'clave-otra': 'clave' },
    fotoDe: fotoDe, olvidaFoto: olvidaFoto, completo: completo
  };
})(window);
