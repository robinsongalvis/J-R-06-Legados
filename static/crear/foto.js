/* Las fotos: escogerlas, abrirlas, enderezarlas, achicarlas, acomodarlas en el círculo y mandarlas de a una.
   Necesita comun.js. Cómo se usa: LEEME.md. */
(function (global) {
  'use strict';

  const Comun = global.Comun, Aparato = global.Aparato;
  const LADO = 1600;                                 // lo mismo a lo que las baja el servidor: mandar más es esperar por nada
  const CALIDAD = 0.88;
  const PEQUENA = 600;
  const ZMAX = 4;

  const T = {
    preparando: () => 'Preparando la foto…',
    pequena: () => 'Esta foto es pequeña y se puede ver borrosa.',
    ninguna: () => 'No escogiste ninguna foto. Puedes intentarlo otra vez o seguir sin foto.',
    noAbre: () => 'No pudimos abrir esa foto. Prueba con otra.',
    noSeDeja: () => Aparato.dice('Esa foto no se deja preparar en este {aparato}. Prueba con otra.'),
    esVideo: () => 'Aquí van fotos. Escoge una foto, por favor.',
    guardando: () => 'Guardando la foto. Puedes seguir mientras tanto.',
    guardada: () => 'La foto quedó guardada.',
    cuenta: (van, total) => total > 1 ? 'Guardando ' + van + ' de ' + total + ' fotos' : T.guardando(),
    sinSenal: () => Aparato.dice('Se fue la señal. La foto sigue en este {aparato} y se guardará cuando vuelva.'),
    sinSenalVarias: () => Aparato.dice('Sin señal. Quedó guardado en este {aparato}.'),
    todaviaNo: () => Aparato.dice('Todavía no pudimos guardar la foto. Sigue en este {aparato}.'),
    faltaba: nombre => 'Faltaba guardar la foto de ' + nombre + '. La estamos guardando ahora.',
    noSeGuardo: () => 'No pudimos guardar la foto. Inténtalo otra vez.',
    /* fallaron: las que no se pudieron abrir; buenas: las que sí quedaron. */
    fallaron: (fallaron, buenas) => !fallaron ? ''
      : !buenas ? (fallaron === 1 ? T.noAbre() : 'No pudimos abrir esas fotos. Prueba con otras.')
        : 'No pudimos abrir ' + (fallaron === 1 ? '1 foto' : fallaron + ' fotos') + '. Las demás quedaron guardadas.',
    /* escogidas y las que caben ahora; tope: las que trae el plan. Vacío si caben todas. */
    sobran: (escogidas, caben, tope) => {
      if (caben === null || caben === undefined || escogidas <= caben) return '';
      // Quien pasó de un plan más grande a uno más chico: borrar una no le abre campo.
      if (caben < 0) return 'Tienes ' + (tope - caben) + ' fotos y en este plan caben ' + tope + '. No se borra ninguna, pero no se pueden agregar más.';
      if (caben <= 0) return 'Este homenaje ya tiene las ' + tope + ' fotos que caben. Puedes borrar una para poner otra.';
      return (caben === 1 ? 'Cabe 1 foto.' : 'Caben ' + caben + '.') + ' Quita ' + (escogidas - caben) + ' para seguir.';
    }
  };

  const errorDe = (texto, codigo) => Object.assign(new Error(texto), { texto: texto, codigo: codigo || 0 });

  /* ---------- Escoger ---------- */

  let campo = null, alEscogerAhora = null;
  function elCampo() {
    if (campo && document.contains(campo)) return campo;
    // Uno solo y siempre puesto en la página: Safari no avisa de lo escogido en un campo que no está en ella.
    campo = Comun.nodo('input', { type: 'file', tabindex: '-1', 'aria-hidden': 'true', style: 'position:fixed;left:0;bottom:0;width:1px;height:1px;opacity:0;pointer-events:none' });
    const contesta = archivos => { const fn = alEscogerAhora; alEscogerAhora = null; if (fn) fn(archivos); };
    campo.addEventListener('change', () => contesta([].slice.call(campo.files)));
    campo.addEventListener('cancel', () => contesta([]));       // los navegadores que no avisan se quedan callados
    document.body.appendChild(campo);
    return campo;
  }

  /* Se llama dentro del toque de la persona, sin esperar nada antes. alEscoger recibe [] si cerró sin escoger. */
  function escoge(opciones, alEscoger) {
    const op = opciones || {}, c = elCampo();
    c.accept = op.video ? 'image/*,video/*' : 'image/*';
    c.multiple = !!op.varias;
    if (op.camara) c.setAttribute('capture', 'environment'); else c.removeAttribute('capture');
    c.value = '';                                    // para poder escoger dos veces la misma
    alEscogerAhora = alEscoger;
    c.click();
  }

  /* En computador: la zona recibe fotos arrastradas y lleva la clase «recibe» mientras tanto. Contesta cómo quitarlo. */
  function arrastre(zona, alSoltar) {
    let dentro = 0;
    const trae = e => !!e.dataTransfer && [].indexOf.call(e.dataTransfer.types || [], 'Files') >= 0;
    const marca = () => zona.classList.toggle('recibe', dentro > 0);
    const oye = {
      dragenter: e => { if (!trae(e)) return; e.preventDefault(); dentro++; marca(); },
      dragleave: e => { if (!trae(e)) return; dentro = Math.max(0, dentro - 1); marca(); },
      dragover: e => { if (!trae(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; },
      drop: e => { if (!trae(e)) return; e.preventDefault(); dentro = 0; marca(); alSoltar([].slice.call(e.dataTransfer.files)); }
    };
    // Si la suelta por fuera, el navegador se iría de la página a mostrar la foto.
    const afuera = e => { if (trae(e)) { e.preventDefault(); if (e.type === 'drop') { dentro = 0; marca(); } } };
    Object.keys(oye).forEach(q => zona.addEventListener(q, oye[q]));
    ['dragover', 'drop'].forEach(q => global.addEventListener(q, afuera));
    return () => {
      Object.keys(oye).forEach(q => zona.removeEventListener(q, oye[q]));
      ['dragover', 'drop'].forEach(q => global.removeEventListener(q, afuera));
      dentro = 0; marca();
    };
  }

  /* ---------- Abrir, enderezar y achicar ---------- */

  const bytesDe = b => b.arrayBuffer ? b.arrayBuffer() : new Promise((si, no) => {
    const l = new FileReader(); l.onload = () => si(l.result); l.onerror = () => no(l.error); l.readAsArrayBuffer(b);
  });

  /* Qué es por dentro, sin creerle al nombre: 'foto', 'iphone' (HEIC o AVIF), 'video', 'otro' o '' si no se sabe. */
  async function queEs(archivo) {
    let b;
    try { b = new Uint8Array(await bytesDe(archivo.slice(0, 16))); } catch (e) { return ''; }
    const letras = String.fromCharCode.apply(null, b);
    if (b[0] === 0xFF && b[1] === 0xD8) return 'foto';
    if (letras.slice(1, 4) === 'PNG' || letras.slice(0, 4) === 'GIF8' || (letras.slice(0, 4) === 'RIFF' && letras.slice(8, 12) === 'WEBP')) return 'foto';
    if (letras.slice(4, 8) === 'ftyp') return /^(heic|heix|hevc|hevx|mif1|msf1|heim|heis|avif)$/.test(letras.slice(8, 12)) ? 'iphone' : 'video';
    if (b[0] === 0x1A && b[1] === 0x45 && b[2] === 0xDF && b[3] === 0xA3) return 'video';
    if (letras.slice(0, 4) === '%PDF' || letras.slice(0, 2) === 'PK') return 'otro';
    return '';
  }

  function carga(src) {
    return new Promise((si, no) => {
      const i = new Image();
      i.onload = () => {
        if (!i.naturalWidth) { no(new Error('vacía')); return; }
        // decode() evita el tirón al dibujar; con fotos muy grandes a veces falla aunque la foto sí sirva.
        const sigue = () => si(i);
        if (i.decode) i.decode().then(sigue, sigue); else sigue();
      };
      i.onerror = () => no(new Error('no abre'));
      i.src = src;
    });
  }

  async function conImagen(archivo, hace) {
    const src = URL.createObjectURL(archivo);
    let i = null;
    try { i = await carga(src); return await hace(i); } finally { if (i) i.src = ''; URL.revokeObjectURL(src); }
  }

  /* Dibuja ese pedazo de la imagen y contesta un JPEG. El navegador ya la endereza al abrirla.
     Falla si el aparato se quedó sin memoria y el lienzo salió vacío: así no se guarda una foto en blanco. */
  function aJpeg(img, x, y, ancho, alto, salidaAncho, salidaAlto, debeLlenar) {
    const lienzo = document.createElement('canvas'), c = (lienzo.width = salidaAncho, lienzo.height = salidaAlto, lienzo.getContext('2d'));
    if (!c) return Promise.reject(new Error('sin lienzo'));
    c.imageSmoothingEnabled = true; c.imageSmoothingQuality = 'high';
    c.drawImage(img, x, y, ancho, alto, 0, 0, salidaAncho, salidaAlto);
    if (debeLlenar && !c.getImageData(salidaAncho >> 1, salidaAlto >> 1, 1, 1).data[3]) return Promise.reject(new Error('vacía'));
    c.globalCompositeOperation = 'destination-over'; c.fillStyle = '#fff'; c.fillRect(0, 0, salidaAncho, salidaAlto);
    return new Promise((si, no) => lienzo.toBlob(b => { lienzo.width = lienzo.height = 0; if (b) si(b); else no(new Error('sin foto')); }, 'image/jpeg', CALIDAD));
  }

  /* Contesta la foto lista para mostrar, acomodar y mandar:
       {blob, src, ancho, alto, pequena, talCual, video, original}
     talCual: el aparato no la pudo abrir (HEIC en Android, por ejemplo). No hay qué mostrar ni acomodar; se manda y decide el servidor.
     Si no sirve, falla con un error que trae .texto. */
  async function lee(archivo, opciones) {
    const op = opciones || {}, tope = (op.topeMb || 20) * 1048576, tipo = archivo.type || '';
    const es = await queEs(archivo);
    if (es === 'video' || (!es && /^video\//.test(tipo))) {
      if (!op.video) throw Object.assign(errorDe(T.esVideo()), { video: true });
      if (archivo.size > tope) throw errorDe(T.noSeDeja());
      return { blob: archivo, src: URL.createObjectURL(archivo), ancho: 0, alto: 0, pequena: false, talCual: true, video: true, original: archivo };
    }
    if (es === 'otro' || (!es && tipo && !/^image\//.test(tipo)) || !archivo.size) throw errorDe(T.noAbre());
    let puntos = 0;
    try {
      return await conImagen(archivo, async img => {
        const w = img.naturalWidth, h = img.naturalHeight, baja = Math.min(1, LADO / Math.max(w, h));
        const ancho = Math.max(1, Math.round(w * baja)), alto = Math.max(1, Math.round(h * baja));
        puntos = w * h;
        const blob = await aJpeg(img, 0, 0, w, h, ancho, alto, tipo === 'image/jpeg');
        return { blob: blob, src: URL.createObjectURL(blob), ancho: ancho, alto: alto, pequena: Math.min(w, h) < PEQUENA, talCual: false, video: false, original: archivo };
      });
    } catch (e) {
      // El servidor abre más clases de foto que un celular. Pero si ni siquiera parece una foto, no se hace esperar a nadie.
      if (!es && !/^image\//.test(tipo)) throw errorDe(T.noAbre());
      // Una foto común y liviana que no abre, o que sale en blanco, está dañada: no es falta de memoria, y al servidor le pasaría lo mismo.
      const danada = e.message === 'no abre' || (e.message === 'vacía' && puntos < 13e6);
      if (es === 'foto' && danada && /^image\/(jpeg|png)$/.test(tipo) && archivo.size < 4 * 1048576) throw errorDe(T.noAbre());
      if (archivo.size > tope) throw errorDe(T.noSeDeja());
      return { blob: archivo, src: '', ancho: 0, alto: 0, pequena: false, talCual: true, video: false, original: archivo };
    }
  }

  /* Varias, de a una para no llenar la memoria. alIr(van, total, foto) en cada una.
     Contesta {fotos, fallaron, texto}; el texto es lo que hay que decir ya mismo, o vacío. */
  async function leeVarias(archivos, opciones, alIr) {
    const fotos = [];
    let fallaron = 0, videos = 0, otro = '';
    for (let i = 0; i < archivos.length; i++) {
      let foto = null;
      try { foto = await lee(archivos[i], opciones); fotos.push(foto); } catch (e) { if (e.video) videos++; else { fallaron++; otro = e.texto || ''; } }
      if (alIr) alIr(i + 1, archivos.length, foto);
    }
    const texto = videos ? T.esVideo() : fotos.length || !fallaron ? '' : fallaron === 1 && otro ? otro : T.fallaron(fallaron, 0);
    return { fotos: fotos, fallaron: fallaron, texto: texto };
  }

  /* Cuando ya no se va a mostrar más: devuelve la memoria. */
  const suelta = foto => { if (foto && foto.src && foto.src.slice(0, 5) === 'blob:') URL.revokeObjectURL(foto.src); };

  /* ---------- Acomodar ----------
     El recorte es {x, y, z}: cuánto se corrió el centro de la foto, en partes del ancho del círculo, y cuánto se acercó. */

  const medidas = f => ({ w: Math.max(1, f.ancho / f.alto) || 1, h: Math.max(1, f.alto / f.ancho) || 1 });
  const orilla = (lado, z) => Math.max(0, (lado * z - 1) / 2);
  const entre = (v, a, b) => Math.min(b, Math.max(a, v));

  // En una foto de pie la cara casi nunca está en la mitad, sino más arriba.
  const recorteInicial = foto => ({ x: 0, y: foto.alto > foto.ancho ? 0.4 * orilla(medidas(foto).h, 1) : 0, z: 1 });

  /* Nunca queda un borde negro. Si se pide pasar de la orilla, la foto se acerca lo justo; con el dedo, un poco y con resistencia. */
  function cabe(f, r, conDedo) {
    const m = medidas(f);
    let z = entre(r.z, 1, ZMAX);
    const pasa = Math.max(Math.abs(r.x) - orilla(m.w, z), Math.abs(r.y) - orilla(m.h, z));
    if (pasa > 0.0005) z = conDedo ? z + pasa * 0.9 / (1 + pasa * 1.6) : Math.max(z, (2 * Math.abs(r.x) + 1) / m.w, (2 * Math.abs(r.y) + 1) / m.h);
    z = entre(z, 1, ZMAX);
    return { x: entre(r.x, -orilla(m.w, z), orilla(m.w, z)), y: entre(r.y, -orilla(m.h, z), orilla(m.h, z)), z: z };
  }

  function coloca(img, foto, r) {
    const m = medidas(foto), parte = n => (n * 100).toFixed(3) + '%';
    img.style.width = parte(m.w); img.style.height = parte(m.h);
    img.style.transform = 'translate(-50%,-50%) translate(' + parte(r.x / m.w) + ',' + parte(r.y / m.h) + ') scale(' + r.z.toFixed(4) + ')';
  }

  /* Pone la foto en una caja redonda, con su recorte. Contesta la imagen. */
  function pon(caja, foto, recorte) {
    let img = caja.querySelector('.foto-puesta');
    if (!img) { img = Comun.nodo('img.foto-puesta', { alt: '', draggable: 'false' }); caja.appendChild(img); }
    if (img.getAttribute('src') !== foto.src) img.src = foto.src;
    caja.classList.add('con-foto');                  // el círculo deja de mostrar el dibujo de «sin foto»
    coloca(img, foto, cabe(foto, recorte || recorteInicial(foto)));
    return img;
  }

  const MANDOS = ['Acercar', 'Alejar', 'Subir', 'Bajar', 'Izquierda', 'Derecha'];
  const PASO = 0.08, ACERCA = 1.15;

  /* Deja mover la foto con el dedo, con dos, con el ratón, con las flechas y + y -, y con los botones que dibuja en «mandos».
     Contesta {recorte(), pon(recorte), quita()}. */
  function encuadre(caja, foto, opciones) {
    const op = opciones || {}, img = pon(caja, foto, op.recorte), dedos = new Map();
    let r = cabe(foto, op.recorte || recorteInicial(foto)), base = null;

    const pinta = (nuevo, conDedo) => { r = cabe(foto, nuevo, conDedo); coloca(img, foto, r); if (op.alCambiar) op.alCambiar({ x: r.x, y: r.y, z: r.z }); };
    const suave = si => img.classList.toggle('suave', si);
    // Acercar deja quieto el punto (px, py), que se mide desde el centro del círculo.
    const acerca = (veces, px, py, conDedo) => {
      const z = entre(r.z * veces, 1, ZMAX), k = z / r.z, x = px || 0, y = py || 0;
      const n = { x: x - (x - r.x) * k, y: y - (y - r.y) * k, z: z }, m = medidas(foto);
      // Al alejar, la orilla vuelve con la foto: aquí no se acerca para obedecer.
      n.x = entre(n.x, -orilla(m.w, z), orilla(m.w, z)); n.y = entre(n.y, -orilla(m.h, z), orilla(m.h, z));
      pinta(n, conDedo);
    };

    function toma() {
      const c = caja.getBoundingClientRect(), p = Array.from(dedos.values()).slice(0, 2);
      const lee = () => {
        const q = Array.from(dedos.values()).slice(0, 2), b = q[1] || q[0];
        return { x: ((q[0].x + b.x) / 2 - c.left - c.width / 2) / c.width, y: ((q[0].y + b.y) / 2 - c.top - c.height / 2) / c.width, lejos: Math.hypot(q[0].x - b.x, q[0].y - b.y) };
      };
      base = p.length ? { r: r, de: lee(), lee: lee } : null;
    }
    // Todo se cuenta desde donde empezó el dedo: si se devuelve, la foto también.
    function mueve() {
      const a = base.lee(), k = base.de.lejos > 1 && a.lejos > 1 ? entre(base.r.z * a.lejos / base.de.lejos, 1, ZMAX) / base.r.z : 1;
      const z = base.r.z * k;
      pinta({ x: a.x - (base.de.x - base.r.x) * k, y: a.y - (base.de.y - base.r.y) * k, z: z }, true);
    }

    const oye = {
      pointerdown: e => {
        if (e.pointerType === 'mouse' && e.button) return;
        if (dedos.size >= 2) return;
        try { caja.setPointerCapture(e.pointerId); } catch (x) { /* sin captura sigue mientras no se salga */ }
        suave(false); caja.classList.add('moviendo');
        dedos.set(e.pointerId, { x: e.clientX, y: e.clientY }); toma();
      },
      pointermove: e => {
        const d = dedos.get(e.pointerId);
        if (!d) return;
        d.x = e.clientX; d.y = e.clientY; mueve();
      },
      pointerup: suelto, pointercancel: suelto, lostpointercapture: suelto,
      wheel: e => {
        const antes = r.z, c = caja.getBoundingClientRect(), pixeles = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
        suave(false);
        acerca(Math.exp(-pixeles * (e.ctrlKey ? 0.01 : 0.002)), (e.clientX - c.left - c.width / 2) / c.width, (e.clientY - c.top - c.height / 2) / c.width);
        if (r.z !== antes) e.preventDefault();       // si ya no se puede alejar más, la rueda vuelve a mover la página
      },
      keydown: e => {
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        const que = { ArrowUp: 'Subir', ArrowDown: 'Bajar', ArrowLeft: 'Izquierda', ArrowRight: 'Derecha', '+': 'Acercar', '=': 'Acercar', '-': 'Alejar' }[e.key];
        if (que) { e.preventDefault(); suave(false); manda(que); }
      }
    };
    function suelto(e) {
      if (!dedos.delete(e.pointerId)) return;
      toma();
      if (!dedos.size) caja.classList.remove('moviendo');
    }
    function manda(que) {
      if (que === 'Acercar') return acerca(ACERCA);
      if (que === 'Alejar') return acerca(1 / ACERCA);
      const d = { Subir: [0, -PASO], Bajar: [0, PASO], Izquierda: [-PASO, 0], Derecha: [PASO, 0] }[que];
      pinta({ x: r.x + d[0], y: r.y + d[1], z: r.z });
    }

    Object.keys(oye).forEach(q => caja.addEventListener(q, oye[q], q === 'wheel' ? { passive: false } : false));
    caja.tabIndex = 0; caja.setAttribute('role', 'group');
    if (!caja.hasAttribute('aria-label') && !caja.hasAttribute('aria-labelledby')) caja.setAttribute('aria-label', 'Acomoda la foto');
    if (op.mandos) {
      op.mandos.textContent = '';
      MANDOS.forEach(q => op.mandos.appendChild(Comun.boton(q, 'btn-secondary', () => { suave(true); manda(q); })));
    }
    return {
      recorte: () => ({ x: r.x, y: r.y, z: r.z }),
      pon: nuevo => { suave(false); pinta(nuevo); },
      quita: () => {
        Object.keys(oye).forEach(q => caja.removeEventListener(q, oye[q], q === 'wheel' ? { passive: false } : false));
        caja.removeAttribute('tabindex'); caja.removeAttribute('role'); caja.classList.remove('moviendo'); dedos.clear();
        if (op.mandos) op.mandos.textContent = '';
      }
    };
  }

  /* El cuadrado que se ve en el círculo, sacado de la foto original para no perder detalle. Contesta un JPEG de 1600 o menos. */
  async function recorta(foto, recorte) {
    if (foto.talCual) return foto.blob;
    const r = cabe(foto, recorte || recorteInicial(foto));
    const saca = img => {
      const w = img.naturalWidth, h = img.naturalHeight, lado = Math.min(w, h) / r.z, sale = Math.max(1, Math.round(Math.min(LADO, lado)));
      const x = entre(w / 2 - r.x * lado - lado / 2, 0, w - lado), y = entre(h / 2 - r.y * lado - lado / 2, 0, h - lado);
      return aJpeg(img, x, y, lado, lado, sale, sale, foto.original.type === 'image/jpeg');
    };
    try { return await conImagen(foto.original, saca); } catch (e) { return conImagen(foto.blob, saca); }
  }

  /* ---------- Lo que está en espera, en el aparato ----------
     Se guardan los bytes y no el archivo: varios Safari pierden los archivos guardados al cerrar. */

  const Base = {
    abierta: null,
    abre: function () {
      if (!Base.abierta) Base.abierta = new Promise(listo => {
        let p;
        const nada = () => listo(null);
        try { p = indexedDB.open('legados_fotos', 1); } catch (e) { nada(); return; }
        p.onupgradeneeded = () => p.result.createObjectStore('espera', { keyPath: 'id' });
        p.onsuccess = () => { p.result.onversionchange = () => p.result.close(); listo(p.result); };
        p.onerror = nada; p.onblocked = nada;
        setTimeout(nada, 4000);                      // hay navegadores que ni contestan
      });
      return Base.abierta;
    },
    hace: async function (modo, pide) {
      const b = await Base.abre();
      if (!b) return undefined;
      return new Promise(listo => {
        try {
          const t = b.transaction('espera', modo), p = pide(t.objectStore('espera'));
          t.oncomplete = () => listo(modo === 'readonly' ? p.result : true);
          t.onerror = t.onabort = () => listo(undefined);
        } catch (e) { listo(undefined); }
      });
    },
    guarda: item => Base.hace('readwrite', s => s.put(item)),
    quita: id => Base.hace('readwrite', s => s.delete(id)),
    todas: () => Base.hace('readonly', s => s.getAll()),
    /* false solo si se sabe que ya no está: otra pestaña la mandó. */
    esta: async id => (await Base.hace('readonly', s => s.count(id))) !== 0
  };

  /* ---------- Mandar de a una ---------- */

  const CLASES = {
    perfil: { ruta: h => '/cambiar_foto_perfil/' + h, campo: 'archivo', sola: true },
    portada: { ruta: h => '/cambiar_foto_portada/' + h, campo: 'archivos', sola: true },
    familiar: { ruta: h => '/api/familiar/foto/' + h, campo: 'archivo' },
    galeria: { ruta: h => '/subir_fotos/' + h, campo: 'archivos' }
  };
  const TURNO = ['perfil', 'portada', 'familiar', 'galeria'];       // la de la cara primero: es la que más se nota si falta

  const items = [], oyentes = [], lotes = {}, topes = {}, destinos = {}, pausas = {};
  let leidas = null, trabajando = false, otraVuelta = false, reloj = 0, cuenta = 0;

  const par = (registro, clase) => registro + '|' + clase;
  const enEspera = i => i.estado !== 'guardada';
  const deEste = (registro, clase) => items.filter(i => i.registro === registro && (!clase || i.clase === clase));
  const nuevoId = () => Date.now().toString(36) + '-' + (++cuenta).toString(36) + Math.random().toString(36).slice(2, 6);
  const loteDe = i => lotes[par(i.registro, i.clase)] || (lotes[par(i.registro, i.clase)] = { total: 0, guardadas: 0, fallaron: 0 });
  const archivosDe = i => i.archivos.map(a => new Blob([a.bytes], { type: a.tipo }));

  function avisa(que, i, mas) {
    const l = loteDe(i), e = Object.assign({
      que: que, registro: i.registro, identificador: i.identificador || destinos[i.registro] || '', clase: i.clase, id: i.id || '',
      texto: '', boton: '', ayuda: false, url: '', fotoId: null, van: Math.min(l.total, l.guardadas + l.fallaron + (que === 'enviando' ? 1 : 0)), total: l.total, guardadas: l.guardadas, fallaron: l.fallaron
    }, mas);
    oyentes.slice().forEach(fn => { try { fn(e); } catch (x) { setTimeout(() => { throw x; }); } });
  }

  /* Lo que quedó de otra visita. */
  function trae() {
    if (!leidas) leidas = Base.todas().then(todas => {
      (todas || []).sort((a, b) => a.orden - b.orden).forEach(g => {
        if (items.some(i => i.id === g.id)) return;
        items.push(Object.assign({}, g, { estado: 'espera', deAntes: true, enBase: true }));
        loteDe(g).total++;
      });
    });
    return leidas;
  }

  const anota = i => Base.guarda({ id: i.id, registro: i.registro, identificador: i.identificador, clase: i.clase, archivos: i.archivos, orden: i.orden, intentos: i.intentos })
    .then(si => { i.enBase = !!si; });               // sin sitio en el aparato sigue en la memoria, mientras la página esté abierta

  function saca(i) {
    const n = items.indexOf(i);
    if (n >= 0) items.splice(n, 1);
    if (i.src) { URL.revokeObjectURL(i.src); i.src = ''; }
    return Base.quita(i.id);
  }

  /* Escogió más de las que caben: no sale ninguna hasta que quite las que sobran, para no guardar unas sí y otras no sin que lo decida. */
  function sobranEn(registro) {
    const t = topes[registro];
    return t ? T.sobran(deEste(registro, 'galeria').filter(enEspera).length, t.caben, t.tope) : '';
  }
  function siguiente() {
    return items.filter(i => i.estado === 'espera' && (i.identificador || destinos[i.registro]) && !pausas[i.registro] && !pausas[par(i.registro, i.clase)]
      && !(i.clase === 'galeria' && sobranEn(i.registro)))
      .sort((a, b) => TURNO.indexOf(a.clase) - TURNO.indexOf(b.clase) || a.orden - b.orden)[0];
  }

  function corrige(viejo, nuevo) {
    if (!nuevo || nuevo === viejo) return;
    items.forEach(i => { if (i.identificador === viejo) { i.identificador = nuevo; if (enEspera(i)) anota(i); } });
    Object.keys(destinos).forEach(r => { if (destinos[r] === viejo) destinos[r] = nuevo; });
  }

  /* Al acabar un grupo se dice cuántas no se pudieron, y se empieza a contar de nuevo. */
  function siAcabo(i) {
    if (i.clase !== 'galeria' || items.some(o => o.registro === i.registro && o.clase === i.clase && enEspera(o))) return;
    const l = loteDe(i);
    if (l.guardadas + l.fallaron) avisa('termino', i, { texto: T.fallaron(l.fallaron, l.guardadas) || (l.guardadas === 1 ? T.guardada() : 'Guardado') });
    delete lotes[par(i.registro, i.clase)];
  }

  async function manda(i) {
    const h = i.identificador = i.identificador || destinos[i.registro], c = CLASES[i.clase], l = loteDe(i), galeria = i.clase === 'galeria';
    if (i.enBase && !await Base.esta(i.id)) { await saca(i); l.total--; siAcabo(i); return true; }
    i.estado = 'enviando';
    avisa('enviando', i, { texto: galeria ? T.cuenta(l.guardadas + l.fallaron + 1, l.total) : T.guardando() });
    const f = new FormData(), blobs = archivosDe(i), peso = blobs.reduce((s, b) => s + b.size, 0);
    blobs.forEach(b => f.append(c.campo, b, 'foto' + (/heic|heif/.test(b.type) ? '.heic' : /avif/.test(b.type) ? '.avif' : /^video/.test(b.type) ? '.mp4' : '.jpg')));
    let r = null, e = null;
    // Con mala señal una foto tarda más de 30 s y no por eso está perdida: se le da un segundo más por cada 5 KB.
    try { r = await Comun.pide(c.ruta(encodeURIComponent(h)), { metodo: 'POST', formulario: f, limite: 30000 + peso / 5, encabezados: Cola.encabezados(h) || {} }); } catch (x) { e = x; }
    const nuevo = (r || e).homenaje;
    if (nuevo && nuevo !== h) { corrige(h, nuevo); avisa('direccion', i, { identificador: nuevo }); }

    if (r) {
      const d = r.datos || {}, foto = galeria ? (d.fotos || [])[0] : null;
      if (galeria && !foto) { l.fallaron++; await saca(i); avisa('fallo', i, { texto: T.fallaron(1, 0) }); siAcabo(i); return true; }
      l.guardadas++; i.estado = 'guardada'; i.intentos = 0;
      i.url = foto ? foto.url : d.url || (d.urls || [])[0] || ''; i.fotoId = foto ? foto.id : null;
      if (galeria && topes[i.registro] && topes[i.registro].caben !== null) topes[i.registro].caben--;
      i.src = i.src || URL.createObjectURL(archivosDe(i)[0]); i.archivos = [];
      await Base.quita(i.id);
      if (i.quitar) { await borraGuardada(i).then(i.quitar.si, i.quitar.no); } else avisa('guardada', i, { texto: galeria ? '' : T.guardada(), url: i.url, urls: d.urls || [i.url], fotoId: i.fotoId });
      if (!galeria) delete lotes[par(i.registro, i.clase)];
      siAcabo(i);
      return true;
    }

    if (i.quitar) { await saca(i); l.total--; i.quitar.si(); avisa('quitada', i); siAcabo(i); return true; }
    i.estado = 'espera';
    const texto = e.texto || '', ayuda = /WhatsApp/.test(texto);
    if (e.codigo === 0 || (e.pausa >= 0 && e.pausa <= 120000 && e.codigo !== 500)) {
      if (navigator.onLine !== false) i.intentos = (i.intentos || 0) + 1;
      anota(i);
      const ya = i.intentos >= 3;
      avisa('sin-senal', i, { texto: ya ? T.todaviaNo() : galeria ? T.sinSenalVarias() : T.sinSenal(), boton: ya ? 'Intentar otra vez' : '' });
      return false;
    }
    if (e.codigo === 400 && /^(Este homenaje ya tiene|Caben? )/.test(texto)) {       // se llenó desde otro aparato: la foto no tiene la culpa
      pausas[par(i.registro, i.clase)] = true;
      avisa('sobran', i, { texto: texto, ayuda: true });
      return true;
    }
    if (e.codigo === 400 || e.codigo === 413 || e.codigo === 415) {
      const dice = e.codigo === 413 ? T.noSeDeja() : e.codigo === 415 && !/demasiado grande/.test(texto) ? T.noAbre() : texto;
      l.fallaron++;
      await saca(i);
      avisa('fallo', i, { texto: dice, boton: 'Escoger otra' });
      if (!galeria) delete lotes[par(i.registro, i.clase)];
      siAcabo(i);
      return true;
    }
    if (e.codigo === 403 || e.codigo === 404 || e.codigo === 409) { pausas[i.registro] = true; avisa('sin-permiso', i, { texto: texto, ayuda: ayuda, codigo: e.codigo }); return true; }
    pausas[par(i.registro, i.clase)] = true;
    if (e.codigo === 429 || e.codigo === 503) avisa('cupo', i, { texto: texto, boton: 'Seguir', ayuda: ayuda });
    else avisa('error', i, { texto: T.noSeGuardo(), boton: 'Intentar otra vez' });
    return true;
  }

  // Con dos pestañas abiertas manda una sola.
  const conTurno = hace => navigator.locks && navigator.locks.request ? navigator.locks.request('legados-fotos', hace) : hace();

  async function trabaja() {
    clearTimeout(reloj);
    if (trabajando) { otraVuelta = true; return; }
    trabajando = true;
    try {
      await trae();
      if (siguiente()) await conTurno(async () => { for (let i = siguiente(); i; i = siguiente()) if (!await manda(i)) break; });
    } finally {
      trabajando = false;
      if (siguiente()) reloj = setTimeout(trabaja, otraVuelta ? 0 : 30000);
      otraVuelta = false;
    }
  }
  global.addEventListener('online', trabaja);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && items.some(i => i.estado === 'espera')) trabaja(); });

  async function borraGuardada(i) {
    const ident = i.identificador;
    if (i.fotoId !== null && i.fotoId !== undefined) await Comun.pide('/eliminar_foto/' + encodeURIComponent(i.fotoId), { metodo: 'DELETE', encabezados: Cola.encabezados(ident) || {} });
    if (i.clase === 'galeria' && topes[i.registro] && topes[i.registro].caben !== null) topes[i.registro].caben++;
    await saca(i);
    avisa('quitada', i, { fotoId: i.fotoId });
  }

  const quitaPausas = registro => Object.keys(pausas).forEach(k => { if (!registro || k === registro || k.indexOf(registro + '|') === 0) delete pausas[k]; });

  const Cola = {
    /* La página lo cambia en los memoriales de antes: identificador => ({'X-Family-Pin': …}). La clave no se guarda aquí. */
    encabezados: () => ({}),

    /* registro: la llave del registro del aparato, o el identificador si ya existe. clase: perfil, galeria, portada o familiar.
       fotos: lo que contestó Foto.lee, o un Blob ya recortado; una o varias. «portada» va toda en un envío.
       opciones: {identificador, fallaron}. Contesta las filas que quedaron en espera. */
    pon: async function (registro, clase, fotos, opciones) {
      const op = opciones || {}, lista = [].concat(fotos || []).map(f => f instanceof Blob ? f : f.blob);
      await trae();
      if (op.identificador) destinos[registro] = op.identificador;
      delete pausas[par(registro, clase)];
      // La nueva reemplaza a la que esperaba: solo hay una foto principal.
      if (CLASES[clase].sola) for (const v of deEste(registro, clase)) if (v.estado !== 'enviando') await saca(v);
      if (CLASES[clase].sola) delete lotes[par(registro, clase)];
      const grupos = clase === 'portada' ? [lista] : lista.map(b => [b]), puestas = [];
      const l = lotes[par(registro, clase)] || (lotes[par(registro, clase)] = { total: 0, guardadas: 0, fallaron: 0 });
      l.fallaron += op.fallaron || 0; l.total += op.fallaron || 0;
      for (const g of grupos) {
        const i = { id: nuevoId(), registro: registro, identificador: destinos[registro] || '', clase: clase, orden: Date.now() + (++cuenta) / 1000, intentos: 0, estado: 'espera', archivos: [] };
        for (const b of g) i.archivos.push({ bytes: await bytesDe(b), tipo: b.type || 'image/jpeg' });
        items.push(i); puestas.push(i.id); l.total++;
        await anota(i);
      }
      const sobra = clase === 'galeria' ? sobranEn(registro) : '';
      if (sobra) avisa('sobran', { registro: registro, clase: clase }, { texto: sobra, ayuda: topes[registro].caben <= 0 });
      trabaja();
      return Cola.lista(registro, clase).filter(f => puestas.indexOf(f.id) >= 0);
    },

    /* Las de este registro, las que esperan y las que se guardaron desde que se abrió la página: {id, clase, estado, src, url, fotoId}. */
    lista: (registro, clase) => deEste(registro, clase).map(i => {
      if (!i.src) i.src = URL.createObjectURL(archivosDe(i)[0]);
      return { id: i.id, clase: i.clase, estado: i.estado, src: i.src, url: i.url || '', fotoId: i.fotoId === undefined ? null : i.fotoId };
    }),

    /* Si espera, sale de la cola. Si ya se guardó, se borra en el servidor. Si va en camino, se espera a que llegue y se borra. */
    quita: async function (id) {
      const i = items.find(x => x.id === id);
      if (!i) return;
      if (i.estado === 'enviando') return new Promise((si, no) => { i.quitar = { si: si, no: no }; });
      if (i.estado === 'guardada') { await borraGuardada(i); siAcabo(i); return; }
      loteDe(i).total--;
      await saca(i);
      delete pausas[par(i.registro, i.clase)];
      const sobra = i.clase === 'galeria' ? sobranEn(i.registro) : '';
      avisa('quitada', i);
      if (sobra) avisa('sobran', i, { texto: sobra, ayuda: topes[i.registro].caben <= 0 });
      siAcabo(i);
      trabaja();
    },

    /* Lo que dice el servidor: fotos_que_caben y topes.fotos. Con null no hay tope. Va antes de reanuda. */
    tope: (registro, caben, tope) => { topes[registro] = { caben: caben === undefined ? null : caben, tope: tope }; },

    /* Ya se sabe a qué homenaje van las de este registro (empezó sin señal, o cambió de dirección al publicar). */
    destino: function (registro, identificador) {
      destinos[registro] = identificador;
      deEste(registro).forEach(i => { if (i.identificador !== identificador) { i.identificador = identificador; if (enEspera(i)) anota(i); } });
      return trabaja();
    },

    /* Al abrir la página. Contesta cuántas esperaban de antes: si hay, «Faltaba guardar la foto de {Nombre}…». Sin registro, todas. */
    reanuda: async function (registro, identificador) {
      await trae();
      quitaPausas(registro);
      if (registro && identificador) Cola.destino(registro, identificador); else trabaja();
      return items.filter(i => i.deAntes && enEspera(i) && (!registro || i.registro === registro)).length;
    },

    /* El botón «Intentar otra vez». */
    intenta: function (registro) { quitaPausas(registro); return trabaja(); },

    /* Cuántas faltan por guardar. */
    faltan: (registro, clase) => deEste(registro, clase).filter(enEspera).length,

    /* Al quitar el homenaje de este aparato o borrar lo empezado. */
    olvida: async function (registro) {
      await trae();
      for (const i of deEste(registro)) await saca(i);
      [topes, destinos, pausas, lotes].forEach(o => Object.keys(o).forEach(k => { if (k === registro || k.indexOf(registro + '|') === 0) delete o[k]; }));
    },

    /* false: este navegador no guarda nada; las fotos viven mientras la página esté abierta. */
    guarda: async () => !!await Base.abre(),

    /* fn recibe {que, registro, identificador, clase, id, texto, boton, ayuda, url, fotoId, van, total, guardadas, fallaron}. Contesta cómo dejar de oír. */
    alCambiar: fn => { oyentes.push(fn); return () => { const n = oyentes.indexOf(fn); if (n >= 0) oyentes.splice(n, 1); }; }
  };

  /* Cambia la imagen solo cuando la nueva ya cargó: mientras tanto se sigue viendo la de antes. */
  const cambia = (img, url) => carga(url).then(() => { img.src = url; return true; }, () => false);

  global.Foto = {
    escoge: escoge, arrastre: arrastre, lee: lee, leeVarias: leeVarias, suelta: suelta,
    pon: pon, encuadre: encuadre, recorteInicial: recorteInicial, recorta: recorta, cambia: cambia, cola: Cola, textos: T
  };
})(window);
