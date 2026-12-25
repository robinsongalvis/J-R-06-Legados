/* Las fechas del homenaje: de día, mes y año a un renglón, y de vuelta.
   No toca la pantalla, salvo Fechas.pinta. Cómo se usa: LEEME.md. */
(function (global) {
  'use strict';

  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const LARGO = 60;                                  // lo que recibe el servidor en «fechas»
  // Con la fecha del celular atrasada nadie podría escribir la de este año: nunca se toma un «hoy» anterior a este.
  const HOY_MINIMO = new Date(2026, 11, 24);

  const vacia = () => ({ dia: 0, mes: 0, anio: 0 });
  const letras = v => (v === null || v === undefined || v === 0) ? '' : String(v).trim();
  const cifras = v => /^\d+$/.test(letras(v)) ? Number(letras(v)) : 0;
  const mayuscula = t => t.charAt(0).toUpperCase() + t.slice(1);

  /* Lo que ya sirve de lo que se va escribiendo: «19» todavía no es un año, y un día sin su mes no dice nada. */
  function limpia(p) {
    const anio = cifras(p && p.anio), mes = cifras(p && p.mes), dia = cifras(p && p.dia);
    const m = mes >= 1 && mes <= 12 ? mes : 0;
    return { dia: m && dia >= 1 && dia <= 31 ? dia : 0, mes: m, anio: anio >= 1000 && anio <= 9999 ? anio : 0 };
  }
  const nada = f => !f.dia && !f.mes && !f.anio;
  const suelta = f => [f.dia, MESES[f.mes - 1], f.anio].filter(Boolean).join(' de ');
  const conVerbo = (verbo, f) => verbo + (f.dia ? (f.anio ? ' el ' : ' un ') : ' en ') + suelta(f);

  function arma(partes) {
    const n = limpia(partes && partes.nacio), f = limpia(partes && partes.fallecio);
    if (nada(n) && nada(f)) return '';
    if (nada(f)) return conVerbo('Nació', n);
    if (nada(n)) return conVerbo('Falleció', f);
    const a = suelta(n), b = suelta(f);
    if (a === b) return a;                           // el mismo día se dice una sola vez
    if (!(n.anio && f.anio)) {
      const t = conVerbo('Nació', n) + ' · ' + conVerbo('Falleció', f);
      if (t.length <= LARGO) return t;
    }
    return a + ' - ' + b;
  }

  /* Una fecha sola. null si no se entiende: quien llama deja el texto como estaba. */
  function lee(texto) {
    const t = texto.toLowerCase();
    const mes = s => MESES.indexOf(s === 'setiembre' ? 'septiembre' : s) + 1;
    let m = t.match(/^(\d{4})$/);
    if (m) return m[1] < '1000' ? null : { dia: 0, mes: 0, anio: Number(m[1]) };
    m = t.match(/^(?:(\d{1,2}) de )?([a-z]+)(?: del? (\d{4}))?$/);
    if (!m || !mes(m[2]) || (m[3] && m[3] < '1000')) return null;
    const dia = Number(m[1] || 0);
    if (m[1] && (dia < 1 || dia > 31)) return null;
    return { dia: dia, mes: mes(m[2]), anio: Number(m[3] || 0) };
  }

  function parte(texto) {
    let t = String(texto === null || texto === undefined ? '' : texto);
    if (t.normalize) t = t.normalize('NFC');
    t = t.replace(/\s+/g, ' ').trim();
    if (!t) return { nacio: vacia(), fallecio: vacia() };
    const verbo = s => { const m = s.match(/^(naci[oó]|falleci[oó])\s/i); return m ? m[1].charAt(0).toLowerCase() : ''; };
    const sinVerbo = s => s.replace(/^(?:naci[oó]|falleci[oó]) (?:el|un|en) /i, '');
    const dos = t.match(/^(\d{4}) ?[-–—] ?(\d{4})$/);
    const trozos = dos ? [dos[1], dos[2]] : t.split(/ [-–—·] /);
    if (trozos.length > 2) return null;
    const leidos = trozos.map(s => lee(sinVerbo(s)));
    if (leidos.some(f => !f)) return null;
    if (trozos.length === 2) {
      if (verbo(trozos[0]) === 'f' || verbo(trozos[1]) === 'n') return null;
      return { nacio: leidos[0], fallecio: leidos[1] };
    }
    const v = verbo(t);
    if (v === 'n') return { nacio: leidos[0], fallecio: vacia() };
    if (v === 'f') return { nacio: vacia(), fallecio: leidos[0] };
    return { nacio: leidos[0], fallecio: Object.assign({}, leidos[0]) };
  }

  /* ---------- Lo que se revisa antes de avanzar ---------- */
  function diasDelMes(mes, anio) { return mes === 2 && !anio ? 29 : new Date(anio || 2001, mes, 0).getDate(); }

  /* -1 si a es antes que b, 1 si es después y 0 si son iguales o no se sabe. */
  function compara(a, b) {
    if (!a.anio || !b.anio) return 0;
    if (a.anio !== b.anio) return a.anio < b.anio ? -1 : 1;
    if (!a.mes || !b.mes || a.mes === b.mes && (!a.dia || !b.dia)) return 0;
    const d = (a.mes - b.mes) * 100 + (a.mes === b.mes ? a.dia - b.dia : 0);
    return d < 0 ? -1 : d > 0 ? 1 : 0;
  }

  function hoyDe(hoy) {
    const d = hoy || new Date(Math.max(Date.now(), HOY_MINIMO.getTime()));
    return { dia: d.getDate(), mes: d.getMonth() + 1, anio: d.getFullYear() };
  }

  /* 48 es 1948 y 05 es 2005: el más reciente que no sea del futuro ni deje la muerte antes del nacimiento. */
  function sigloDe(dos, cual, f, otra, hoy) {
    return [2000, 1900].map(s => s + Number(dos)).filter(anio => {
      const esta = { dia: f.dia, mes: f.mes, anio: anio };
      if (compara(esta, hoy) > 0) return false;
      return compara(cual === 'nacio' ? esta : otra, cual === 'nacio' ? otra : esta) <= 0;
    })[0] || 0;
  }

  function revisaUna(cual, p, otra, hoy) {
    const dia = letras(p && p.dia), mes = cifras(p && p.mes), anio = letras(p && p.anio), f = limpia(p);
    const falla = (campo, texto, propone) => ({ cual: cual, campo: campo, texto: texto, propone: propone || 0 });
    if (anio && !f.anio) {
      const siglo = /^\d{2}$/.test(anio) ? sigloDe(anio, cual, f, otra, hoy) : 0;
      return siglo ? falla('anio', '¿Quisiste escribir ' + siglo + '?', siglo) : falla('anio', 'El año lleva cuatro números. Por ejemplo: 1948.');
    }
    if (dia && !mes) return falla('mes', 'Falta el mes. Escógelo, o borra el día.');
    if (dia && (!f.dia || f.dia > diasDelMes(f.mes, f.anio))) {
      const m = mayuscula(MESES[f.mes - 1]);
      return falla('dia', (f.anio ? m + ' de ' + f.anio + ' no tuvo día ' : m + ' no tiene día ') + dia + '. Revisa el día, o bórralo.');
    }
    if (f.anio > hoy.anio) return falla('anio', 'Ese año todavía no ha llegado. Revísalo, por favor.');
    if (compara(f, hoy) > 0) return falla(f.mes > hoy.mes ? 'mes' : 'dia', 'Esa fecha todavía no ha llegado. Revísala, por favor.');
    return null;
  }

  /* Contesta null si todo está bien, o lo primero que hay que corregir. Los valores van como los escribió la persona. */
  function revisa(partes, fechaDeHoy) {
    const hoy = hoyDe(fechaDeHoy), n = limpia(partes && partes.nacio), f = limpia(partes && partes.fallecio);
    const una = (partes && partes.nacio && revisaUna('nacio', partes.nacio, f, hoy))
      || (partes && partes.fallecio && revisaUna('fallecio', partes.fallecio, n, hoy));
    if (una) return una;
    if (compara(n, f) <= 0) return null;
    const alReves = ' Una de las dos fechas está al revés.';
    return {
      cual: 'las-dos', campo: '', propone: 0,
      texto: (n.anio === f.anio ? 'Pusiste que falleció antes de nacer.' : 'Pusiste que nació en ' + n.anio + ' y falleció en ' + f.anio + '.') + alReves
    };
  }

  /* Escribe las fechas en un renglón de la página. Cada una se queda entera: si no caben, se parte entre las dos. */
  function pinta(nodo, texto) {
    nodo.textContent = '';
    String(texto || '').split(/( [-–—·] )/).reduce((antes, t, i) => {
      if (i % 2) { antes.textContent += '\u00a0' + t[1]; nodo.appendChild(document.createTextNode(' ')); return antes; }
      const s = document.createElement('span');
      s.className = 'junto'; s.textContent = t; nodo.appendChild(s);
      return s;
    }, null);
  }

  global.Fechas = { arma: arma, parte: parte, revisa: revisa, pinta: pinta, meses: MESES.slice(), vacia: vacia };
})(window);
