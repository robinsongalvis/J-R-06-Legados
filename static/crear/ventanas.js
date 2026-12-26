/* Las ventanas de la guía y el asistente: ayuda, guardar y salir, cuánto cuesta, quitar de este aparato y los avisos.
   Ninguna navega: contestan lo que la persona escogió y asistente.js decide. */
(function (global) {
  'use strict';

  const n = Comun.nodo, boton = Comun.boton;
  const NO_HAY = 'No hay señal. Inténtalo en un momento: no se borró lo que escribiste.';
  const general = () => (global.LEGADOS && LEGADOS.ayuda && LEGADOS.ayuda.general) || '';
  const afuera = (texto, href, clase) => n('a.btn' + (clase || '.btn-secondary'), { href: href, target: '_blank', rel: 'noopener' }, texto);
  const cierra = valor => Ventana.cierra(valor);

  /* Una ventana a la que se le puede cambiar lo de adentro sin cerrarla. */
  function abre(titulo, hijos, op) {
    const marca = n('span', { hidden: true });
    const v = { cerrada: Ventana.muestra(titulo, [marca].concat(hijos || []), op) };
    const panel = marca.parentNode, h2 = panel.querySelector('h2');
    v.viva = true;
    v.cerrada.then(() => { v.viva = false; });
    v.panel = panel;
    v.pinta = (otros, otroTitulo) => {
      if (!v.viva) return;
      if (otroTitulo) h2.textContent = otroTitulo;
      const teniaFoco = panel.contains(document.activeElement);
      while (h2.nextSibling) h2.nextSibling.remove();
      otros.filter(Boolean).forEach(x => panel.appendChild(typeof x === 'string' ? n('p', x) : x));
      if (!teniaFoco || document.activeElement === document.body) h2.focus({ preventScroll: true });
    };
    return v;
  }

  /* ---------- El enlace privado ---------- */

  const enlaces = {};                    // por identificador: el enlace, o la promesa mientras llega
  function pideEnlace(reg) {
    const r = Registro.busca(reg), id = r && r.identificador;
    if (!id) return Promise.resolve('');
    if (!enlaces[id]) {
      enlaces[id] = Comun.pide('/api/homenajes/' + encodeURIComponent(id) + '/enlace', { limite: 15000 }).then(x => (enlaces[id] = (x.datos && x.datos.enlace) || ''), () => { delete enlaces[id]; return ''; });
    }
    return Promise.resolve(enlaces[id]);
  }
  const mensajeDe = (reg, enlace, conClave) => {
    const r = Registro.busca(reg);
    return Comun.mensajePrivado(Registro.nombre(r), enlace, conClave && r.clave && r.claveGuardada ? r.clave : '');
  };
  /* La hoja de compartir solo se abre si el toque está reciente: por eso el enlace se pide desde antes.
     Contesta lo de Comun.enviar, o 'sin-senal' si el enlace no llegó. */
  async function envia(b, reg, conClave) {
    if (b.getAttribute('aria-disabled')) return 'cerrado';
    const r = Registro.busca(reg), dice = b.textContent;
    let enlace = enlaces[r.identificador];
    if (typeof enlace !== 'string') {
      b.textContent = 'Abriendo…'; b.setAttribute('aria-disabled', 'true');
      enlace = await pideEnlace(reg);
      b.textContent = dice; b.removeAttribute('aria-disabled');
    }
    if (!enlace) return 'sin-senal';
    return Comun.enviar(mensajeDe(reg, enlace, conClave), { titulo: dice, antes: b });
  }
  function copiaEnlace(dame, estado) {
    return async ev => {
      const b = ev.currentTarget, enlace = await dame();
      if (!enlace) { estado.textContent = NO_HAY; return; }
      const vista = n('p.mensaje', enlace);
      if (estado.nextSibling && estado.nextSibling.className === 'mensaje') estado.nextSibling.remove();
      const antes = await Comun.copia(enlace);
      if (!antes) estado.insertAdjacentElement('afterend', vista);
      estado.textContent = antes ? 'Enlace copiado. Ya puedes pegarlo en un mensaje.' : await Comun.copiaYDice(enlace, vista, true);
      b.blur();
    };
  }

  /* ---------- Guardar y salir ---------- */

  const enEste = () => Aparato.esTableta ? 'en esta tableta o en otro aparato' : Aparato.esComputador ? 'en este computador o en otro' : 'en este celular o en otro';
  const faltaFoto = reg => { const k = Foto.cola.faltan(reg); return !k ? '' : k === 1 ? 'Falta guardar la foto.' : 'Faltan ' + k + ' fotos por guardar.'; };
  const sinLlegar = () => Aparato.dice('Quedó guardado en este {aparato}. Falta que nos llegue: vuelve a abrir esta página cuando tengas señal.');
  /* Qué falta por mandar de lo escrito, en una frase, o '' si ya llegó todo. */
  function loQueFalta(reg) {
    const r = Registro.busca(reg);
    if (!r.identificador) return sinLlegar();
    return Registro.falta(r) ? 'Falta guardar lo último que escribiste.' : faltaFoto(reg);
  }

  /* Contesta true si se va a la portada, null si se queda. */
  async function guardarYSalir(origen, reg) {
    const v = abre('Guardar y salir', [n('p', { role: 'status' }, 'Guardando…')], { antes: origen });
    // Se le da un momento a la red, pero nadie se queda mirando una ventana quieta.
    await Promise.race([Registro.sigue(reg).then(() => pideEnlace(reg)), Tarjeta.espera(8000)]);
    if (!v.viva) return v.cerrada;
    const r = Registro.busca(reg), enlace = r.identificador ? enlaces[r.identificador] : '';
    if (typeof enlace !== 'string' || !enlace) {
      v.pinta([Registro.guarda ? sinLlegar() : Comun.SIN_SENAL, boton('Entendido', 'btn-gold', () => cierra(true))], 'Guardar y salir');
      return v.cerrada;
    }
    const falta = loQueFalta(reg);
    const manda = boton('Enviarme el enlace para seguir', 'btn-gold', async () => {
      const que = await envia(manda, reg, true);
      if (que !== 'cerrado' && que !== 'sin-senal') cierra(true);
    });
    v.pinta([
      falta && n('p', falta),
      'Para seguir otro día, lo más seguro es enviarte este enlace. Ábrelo cuando quieras, ' + enEste() + '.',
      'Puedes volver cuando quieras. Lo guardamos durante un año.',
      manda, boton('Ahora no', 'btn-texto', () => cierra(true))
    ], falta ? 'Guardar y salir' : 'Quedó guardado');
    return v.cerrada;
  }

  /* ---------- Ayuda ---------- */

  /* Contesta 'guia' o null. */
  function ayuda(origen, reg) {
    const r = Registro.busca(reg), conNombre = r.empezado && r.datos.nombres;
    const estado = n('p.estado', { role: 'status' }), hijos = [];
    if (conNombre) hijos.push(n('p', loQueFalta(reg) || 'Lo que llevas está guardado. Las visitas no lo ven hasta que tú lo publiques.'));
    hijos.push(boton('Volver a donde iba', 'btn-gold', () => cierra()), boton('Ver cómo se hace, paso a paso', 'btn-secondary', () => cierra('guia')));
    const sitio = n('span', { hidden: true });
    hijos.push(sitio);
    if (general()) hijos.push(afuera('Escribirle a una persona por WhatsApp', general()));
    const v = abre('¿En qué te ayudamos?', hijos, { antes: origen });
    if (conNombre && r.identificador) pideEnlace(reg).then(enlace => {
      if (!enlace || !v.viva) return;
      const manda = boton('Enviar el permiso', 'btn-gold', () => envia(manda, reg, true));
      const mas = n('div.pregunta', { hidden: true }, [n('p', 'Cuando termines, envíale este enlace a esa persona. Con él podrá cambiar el homenaje desde su celular.'), manda, estado]);
      const abreMas = n('button.btn.btn-secondary', { type: 'button', 'aria-expanded': 'false', onclick: () => { mas.hidden = !mas.hidden; abreMas.setAttribute('aria-expanded', String(!mas.hidden)); if (!mas.hidden) mas.scrollIntoView({ block: 'nearest' }); } }, 'Estoy ayudando a alguien');
      sitio.replaceWith(abreMas, mas);
    });
    return v.cerrada;
  }

  /* ---------- Los planes: se arman aquí, para que la pregunta y «Cuánto cuesta» digan lo mismo ---------- */

  const minuscula = t => t.charAt(0).toLocaleLowerCase('es') + t.slice(1);
  const ninguna = l => (l.length > 1 ? l.slice(0, -1).join(', ') + ' ni ' : '') + l[l.length - 1];
  /* El de más precio va primero. */
  const planes = () => (LEGADOS.planes || []).slice().sort((a, b) => b.precio - a.precio);

  /* Uno trae todo lo del otro y algo más: ese se muestra con su luz y su lista; el otro, en dos renglones. */
  const mejor = () => { const l = planes(); return l.length === 2 && !(l[0].no_incluye || []).length && (l[1].no_incluye || []).length ? l[0] : null; };
  const RAYAS = {
    fotos: 'M4 6.5h13v11H4zM7 3.5h13v11M4 15l3.6-3.6 3 3L13 12l4 4',
    portadas: 'M3.5 5h17v14h-17zM3.5 15l5-4.6 4 3.6 3-2.6 5 4.4M16 9.2h.01',
    audio: 'M12 3.5a2.6 2.6 0 0 1 2.6 2.6v5a2.6 2.6 0 0 1-5.2 0v-5A2.6 2.6 0 0 1 12 3.5zM6.4 11a5.6 5.6 0 0 0 11.2 0M12 16.6v3.9M9 20.5h6',
    mapa: 'M12 20.8s6.4-6 6.4-10.7a6.4 6.4 0 0 0-12.8 0c0 4.7 6.4 10.7 6.4 10.7zM12 7.9a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6z',
    temas: 'M12 3.6s5.9 6.3 5.9 10.6a5.9 5.9 0 0 1-11.8 0C6.1 9.9 12 3.6 12 3.6zM9.3 14.6a2.8 2.8 0 0 0 2.7 2.7',
    video_portada: 'M3.5 5.5h17v13h-17zM10.3 9.2v5.6l4.6-2.8z',
    arbol_pdf: 'M9 3.5h6v4.5H9zM3 16h6v4.5H3zM15 16h6v4.5h-6zM12 8v4M6 16v-4h12v4'
  };
  const dibujo = k => { const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), t = document.createElementNS(NS, 'path'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true'); t.setAttribute('d', RAYAS[k] || 'M5 12.5l4.5 4.5L19 7.5'); s.appendChild(t); return s; };
  const renglon = (k, t) => { const i = t.indexOf(': '); return n('li', [dibujo(k), n('span', i < 0 ? t : [n('b', t.slice(0, i)), n('span', t.slice(i + 2))])]); };

  /* Lo que trae y lo que no trae uno. */
  function detalle(p) {
    const alto = mejor(), otro = planes().find(x => x !== p && x.plan !== p.plan), no = (p.no_incluye || []).map(minuscula);
    if (alto && alto.plan === p.plan) return [
      n('p.ademas', 'Todo lo del ' + otro.nombre + ', y además:'),
      n('ul.lujo', [renglon('fotos', 'Hasta ' + p.fotos + ' fotos: en el ' + otro.nombre + ' caben ' + otro.fotos), renglon('portadas', p.portadas + ' fotos arriba: van pasando al abrir el homenaje')]
        .concat((p.incluye_largo || []).map((t, i) => renglon((p.incluye_claves || [])[i], t))))
    ];
    return [
      n('p', 'Lo esencial, con hasta ' + p.fotos + ' fotos y ' + (p.portadas === 1 ? 'una foto' : p.portadas + ' fotos') + ' arriba.'),
      no.length ? n('p.no-trae', 'No trae ' + ninguna(no) + '.') : ''
    ].filter(Boolean);
  }
  /* La luz da la vuelta al borde. Va en su propio nodo, detrás de todo, y el lector de pantalla no la ve. */
  const luz = () => n('i.vuelta', { 'aria-hidden': 'true' }, n('i'));
  const sello = () => n('span.sello', 'El más completo');
  const losDos = () => n('p', 'Los dos traen: foto principal, historia, frase, mensajes, velas, árbol familiar en la pantalla, el código para la placa, el enlace para compartir, y cambiar todo cuando quieras.');
  /* Qué pasa al cumplirse el año: es igual en los dos, y se dice una sola vez. */
  const alVencer = () => LEGADOS.textoVencer ? n('p', LEGADOS.textoVencer) : '';

  function precio(origen) {
    const lista = planes(), dias = LEGADOS.diasParaPagar;
    if (!lista.length) return Promise.resolve(null);
    const v = abre('Cuánto cuesta', [], { antes: origen, clase: 'ancha' });
    v.pinta([
      n('p', 'Se paga por Nequi. Primero creas el homenaje, al final escoges el plan, y pagas después de publicarlo.' + (dias > 0 ? ' Desde que lo publicas hay ' + dias + ' días. Si para entonces no se ha pagado, lo verá solo la familia hasta que se pague.' + (LEGADOS.textoVencer ? '' : ' No se borra nada.') : '')),
      n('div.planes.brilla' + (mejor() ? '.desigual' : ''), lista.map(p => { const m = mejor() && mejor().plan === p.plan; return n('section.plan' + (m ? '.mejor' : ''), [m && luz(), n('h3', p.nombre), m && sello(), n('p.valor', p.precio_largo)].filter(Boolean).concat(detalle(p))); })),
      losDos(), alVencer(),
      n('p', 'El código te lo entregamos cuando se reciba el pago.'),
      boton('Entendido', 'btn-gold fija', () => cierra(null))
    ]);
    Tarjeta.mideFijas(); setTimeout(Tarjeta.mideFijas, 320);   // cuando la ventana termina de subir
    return v.cerrada;
  }

  /* ---------- Avisos ---------- */

  const yaEmpezaste = (origen, nombre) => Ventana.pregunta('Ya empezaste el homenaje de ' + nombre + '.', '', [{ texto: 'Seguir con ese', valor: 'seguir', clase: 'btn-gold' }, { texto: 'Empezar otro', valor: 'otro', clase: 'btn-secondary' }], { antes: origen });

  /* Lo mismo en ventana o en la página: por eso contesta los nodos. */
  function cerrada(alInicio) {
    return [boton('Volver al inicio', 'btn-gold', alInicio)].concat(general() ? afuera('Escríbenos por WhatsApp', general()) : []);
  }
  const CERRADA = 'En este momento no estamos recibiendo homenajes nuevos.';
  const estaCerrada = origen => Ventana.muestra(CERRADA, cerrada(() => cierra('inicio')), { antes: origen });
  const cupo = texto => Ventana.pregunta(texto, '', [{ texto: 'Seguir escribiendo', valor: null, clase: 'btn-gold' }, { texto: 'Volver al inicio', valor: 'inicio', clase: 'btn-secondary' }]);

  /* El navegador no guardó el permiso: sin el enlace, lo escrito se perdería al cerrar. */
  function sinGalleta(reg) {
    const r = Registro.busca(reg), enlace = r && r.llave ? location.origin + '/familia#' + r.llave : '', estado = n('p.estado', { role: 'status' });
    return Ventana.muestra('Este navegador no nos deja guardar', ['Copia la dirección y ábrela en otro.', boton('Copiar mi enlace', 'btn-gold', copiaEnlace(() => Promise.resolve(enlace), estado)), estado].map(x => typeof x === 'string' ? n('p', x) : x));
  }

  /* El navegador que traen WhatsApp, Facebook o Instagram adentro: lo que se guarda ahí no aparece después en el de siempre. */
  const deOtraApp = /FBAN|FBAV|FB_IAB|Instagram|WhatsApp|; wv\)|\bLine\//.test(navigator.userAgent);
  function navegador(reg) {
    const r = reg && Registro.busca(reg), estado = n('p.estado', { role: 'status' });
    const suyo = r && r.identificador && !r.llave;
    const copia = boton(suyo ? 'Copiar mi enlace' : 'Copiar la dirección', 'btn-secondary', copiaEnlace(() => suyo ? pideEnlace(reg) : Promise.resolve(location.origin + '/crear'), estado));
    if (!Registro.guarda) return Ventana.muestra('Antes de empezar', [n('p', 'Este navegador no guarda nada al cerrarlo. Con señal, lo que escribas sí nos llega. Envíate el enlace antes de salir.'), boton('Seguir', 'btn-gold', () => cierra())].concat(suyo ? [copia, estado] : []));
    if (!deOtraApp) return null;
    try { if (localStorage.getItem('legados_navegador')) return null; localStorage.setItem('legados_navegador', '1'); } catch (e) { return null; }
    return Ventana.muestra('Antes de empezar', [n('p', Aparato.dice('Para que encuentres este homenaje otro día, ábrelo en el navegador de tu {aparato}.')), boton('Seguir aquí', 'btn-gold', () => cierra()), copia, estado]);
  }

  /* ---------- Quitar de este aparato ---------- */

  const MISMO = 'Para volver a cambiarlo desde aquí vas a necesitar la clave.';
  /* `item` es uno de los de Crear.lista(). Contesta 'quitado', 'borrado' o null. */
  function quitar(origen, item) {
    const reg = item.reg, soloAqui = !item.identificador, borrador = item.estado === 'borrador', conLlave = borrador || (!!item.se_borra_el && item.permiso === 'llave');
    const estado = n('p.estado', { role: 'status' }), nombre = n('p', item.nombre);
    const v = abre(Aparato.dice('Quitar de este {aparato}'), [], { antes: origen });
    let ocupado = false;

    function olvida() {
      if (reg) { Foto.cola.olvida(reg); Registro.borra(reg); }
      if (item.identificador) LEGADOS.misHomenajes = (LEGADOS.misHomenajes || []).filter(h => h.identificador !== item.identificador);
    }
    const final = (texto, valor) => { v.pinta([n('p', { role: 'status' }, texto), boton('Entendido', 'btn-gold', () => cierra(valor))]); Crear._avisa({ que: valor, identificador: item.identificador, reg: reg, texto: texto }); };
    async function hace(que, fn) {
      if (ocupado) return;
      ocupado = true; estado.textContent = que;
      try { await fn(); } catch (x) {
        if (!('codigo' in x)) throw x;
        if (x.codigo === 409 && item.url) { await cierra(); location.assign(item.url); return; }
        v.pinta([nombre, n('p', { role: 'alert' }, x.codigo === 0 ? NO_HAY : x.texto), boton('Intentar otra vez', 'btn-gold', () => { ocupado = false; v.pinta([nombre, estado]); hace(que, fn); }), boton('No', 'btn-texto', () => cierra())]);
      }
      ocupado = false;
    }
    const quita = () => hace('Quitando…', async () => {
      await Comun.pide('/api/familia/salir', { metodo: 'POST', datos: { identificador: item.identificador } });
      olvida(); final('El homenaje sigue guardado.', 'quitado');
    });
    const borra = () => hace('Borrando…', async () => {
      if (!soloAqui) await Comun.pide('/api/homenajes/' + encodeURIComponent(item.identificador), { metodo: 'DELETE' }).catch(x => { if (x.codigo !== 404) throw x; });
      olvida(); final('Listo. Se borró.', 'borrado');
    });
    const preguntaBorrar = () => v.pinta([nombre, 'Se borran el nombre, las fotos y lo que escribiste. No se puede recuperar.', boton('Borrarlo', 'btn-gold', borra), boton('No borrar', 'btn-secondary', () => cierra()), estado], 'Borrar lo que llevo');

    if (soloAqui) v.pinta([nombre, Aparato.dice('Este homenaje solo está en este {aparato}.'), boton('No', 'btn-gold', () => cierra()), boton('Borrar lo que llevo', 'btn-texto', preguntaBorrar)]);
    else if (conLlave) {
      const manda = boton('Enviármelo', 'btn-gold', async () => {
        // Puede no haber registro en este aparato: el enlace se pide igual, con el identificador.
        const falso = reg ? null : Registro.cambia(Registro.nuevo().reg, r => { r.identificador = item.identificador; r.datos.nombres = item.nombre; r.llave = ''; });
        const que = await envia(manda, reg || falso.reg, false);
        if (falso) Registro.borra(falso.reg);
        if (que === 'sin-senal') estado.textContent = NO_HAY;
      });
      v.pinta([nombre, 'Para volver a entrar necesitas el enlace privado. ¿Ya te lo enviaste?', manda, boton('Sí, quitarlo de aquí', 'btn-secondary', quita), boton('No', 'btn-texto', () => cierra()), estado,
        borrador && boton('Borrar lo que llevo', 'btn-texto', preguntaBorrar)]);
    } else v.pinta([nombre, MISMO, boton('Quitarlo de aquí', 'btn-gold', quita), boton('No', 'btn-secondary', () => cierra()), estado]);
    return v.cerrada;
  }

  global.Ventanas = {
    pideEnlace: pideEnlace, envia: envia, guardarYSalir: guardarYSalir, ayuda: ayuda, precio: precio, yaEmpezaste: yaEmpezaste, cerrada: cerrada, CERRADA: CERRADA,
    estaCerrada: estaCerrada, cupo: cupo, sinGalleta: sinGalleta, navegador: navegador, quitar: quitar, NO_HAY: NO_HAY,
    planes: planes, mejor: mejor, luz: luz, sello: sello, detalle: detalle, losDos: losDos, alVencer: alVencer
  };
})(window);
