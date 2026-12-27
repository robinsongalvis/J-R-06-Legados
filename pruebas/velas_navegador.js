// Las velas en Chromium, para prueba_velas.py: toca encender y mira el contador, el sonido (con un espía sobre AudioContext;
// llega después de pintar la llama), el altavoz apagado, el movimiento reducido, la falla del servidor con su fundido y un
// muro de 60 velas donde solo arden las que se ven. Imprime un JSON.
// uso: node velas_navegador.js <ruta de S/compat/lib.js> <base> <ruta del homenaje>
const [LIB, BASE, RUTA] = process.argv.slice(2);
const { abrir, W } = require(LIB);
const ESPIA = (mas = '') => `
  try { localStorage.clear(); localStorage.setItem('conmemora_' + location.pathname.split('/').pop(), '2027-06-03'); ${mas} } catch (e) {}      // el velo del aniversario no se abre
  window.__audio = { construcciones: 0, toca: 0, tocaMs: null };
  const Real = window.AudioContext;
  if (Real) { window.AudioContext = function () { window.__audio.construcciones++; return new Real(); }; window.webkitAudioContext = window.AudioContext; }
  document.addEventListener('DOMContentLoaded', () => { const o = SonidoVela.tocaEn; SonidoVela.tocaEn = (c, t) => { window.__audio.toca++; window.__audio.tocaMs = +(performance.now() - (window.__tClick || 0)).toFixed(0); return o(c, t); }; });
`;
const salida = {};
const toca = p => p.evaluate(() => { window.__tClick = performance.now(); document.getElementById('btnEncenderVela').click(); });
const estado = p => p.evaluate(() => { const b = document.getElementById('btnEncenderVela'), l = b.querySelector('.llama'), c = document.getElementById('santuarioVela'); return { contador: parseInt(document.getElementById('contadorVelas').textContent), lit: b.classList.contains('lit'), pressed: b.getAttribute('aria-pressed'), texto: document.getElementById('textoVela').textContent, llama: getComputedStyle(l).display, opacidad: +(+getComputedStyle(l).opacity).toFixed(2), opacidadInline: l.style.opacity, unaVez: l.getAnimations({ subtree: true }).filter(a => !a.animationName).length, calor: getComputedStyle(document.getElementById('calorVela')).display, capa: !!c && c.classList.contains('show'), audio: Object.assign({}, window.__audio) }; });
// La ceremonia (paso 27) se cierra tocando la capa fuera de sus botones; sin capa no hay nada que cerrar.
const cierraCeremonia = p => p.evaluate(() => { const c = document.getElementById('santuarioVela'); if (c && c.classList.contains('show')) c.click(); });
// El contexto de audio nace solo, en un rato ocioso después de cargar (nunca antes de 1,5 s): se le da tiempo antes de tocar.
const esperaContexto = p => p.waitForFunction(() => window.__audio.construcciones === 1, null, { timeout: 8000 }).catch(() => {});
async function abre(extra = {}) {
  const p = await abrir(BASE, RUTA, Object.assign({ init: ESPIA() }, extra));
  await p.evaluate(() => saltarIntro());
  await p.waitForFunction(() => document.body.classList.contains('intro-finished'), null, { timeout: 15000 }); await W(500);
  await p.evaluate(() => document.getElementById('btnEncenderVela').scrollIntoView({ block: 'center' })); await W(300);
  return p;
}
(async () => {
  // Al tocar sube el contador y abre la ceremonia; la llama del botón espera escondida; el sonido llega a los 300 ms con la llama grande,
  // una sola vez; al cerrar la ceremonia la llama del botón nace; al tocar de nuevo, nada más.
  let p = await abre(); await esperaContexto(p);
  const antes = await estado(p);
  await toca(p); await W(80);
  const al_tocar = await estado(p);
  await W(150); const a250 = await p.evaluate(() => Object.assign({}, window.__audio));
  await p.waitForFunction(() => window.__audio.toca === 1, null, { timeout: 4000 }).catch(() => {});
  const sonido = await p.evaluate(() => Object.assign({ llamaGrande: document.querySelector('#santuarioVela .santuario-vela .llama').getAnimations({ subtree: true }).filter(a => !a.animationName).length }, window.__audio));
  await W(1800);
  await cierraCeremonia(p); await W(80);
  const al_final = await estado(p);
  await W(1300);      // la onda de la llama del botón dura 1,2 s desde el cierre: se deja terminar antes de mirar lo que late
  await toca(p); await W(80);
  const otra_vez = await p.evaluate(() => Object.assign({ capas: Array.from(document.querySelectorAll('#btnEncenderVela .llama > i')).map(i => i.getAnimations().map(a => a.animationName + ':' + a.playState)), envoltorio: document.querySelector('#btnEncenderVela .llama').getAnimations().map(a => a.animationName + ':' + a.playState) }, window.__audio));
  salida.encendido = { antes, al_tocar, a250, sonido, al_final, otra_vez, errores: p.err };
  await p.cerrar();
  // Con el altavoz apagado no suena ni se crea el contexto (se espera más que el temporizador del sonido).
  p = await abre({ init: ESPIA("localStorage.setItem('sonido_vela', 'no');") });
  await toca(p); await W(600);
  salida.apagado = await p.evaluate(() => ({ boton: document.getElementById('btnSonidoVela').textContent.trim(), pressed: document.getElementById('btnSonidoVela').getAttribute('aria-pressed'), audio: Object.assign({}, window.__audio), contador: parseInt(document.getElementById('contadorVelas').textContent) }));
  await p.cerrar();
  // Con movimiento reducido solo cambia la opacidad: la llama grande a los 300 ms, la del botón al cerrar.
  p = await abre({ reducido: true });
  await toca(p); await W(360);
  const PROPS = `a => Array.from(new Set(a.flatMap(x => x.effect.getKeyframes().flatMap(k => Object.keys(k).filter(z => !['offset', 'computedOffset', 'easing', 'composite'].includes(z))))))`;
  const reducido = await p.evaluate(PROPS_ => { const props = eval(PROPS_); const l = document.querySelector('#santuarioVela .santuario-vela .llama'), a = l.getAnimations({ subtree: true }).filter(x => !x.animationName); return { n: a.length, props: props(a), calor: getComputedStyle(document.getElementById('calorVela')).display, contador: document.getElementById('contadorVelas').getAnimations().length }; }, PROPS);
  await W(1400); await cierraCeremonia(p); await W(60);
  reducido.boton = await p.evaluate(PROPS_ => { const props = eval(PROPS_); const a = document.querySelector('#btnEncenderVela .llama').getAnimations({ subtree: true }).filter(x => !x.animationName); return { n: a.length, props: props(a) }; }, PROPS);
  await W(700);
  reducido.despues = await p.evaluate(() => ({ andando: document.querySelector('#btnEncenderVela .llama').getAnimations({ subtree: true }).filter(a => a.playState === 'running').length, transform: getComputedStyle(document.querySelector('#btnEncenderVela .llama-cuerpo')).transform, calor: getComputedStyle(document.getElementById('calorVela')).display }));
  salida.reducido = reducido;
  await p.cerrar();
  // El servidor dice que no (429, sin reintentos): la llama nace igual y se apaga con un fundido; solo al final vuelve el botón.
  p = await abre();
  await p.route(/\/api\/encender_vela\//, r => r.fulfill({ status: 429, contentType: 'application/json', body: '{"detail":"Demasiadas velas"}' }));
  await esperaContexto(p);
  const antesFalla = await estado(p);
  await toca(p);
  await p.waitForFunction(() => document.querySelector('#btnEncenderVela .llama').getAnimations({ subtree: true }).some(a => !a.animationName && a.effect.getKeyframes().slice(-1)[0].opacity === '0'), null, { timeout: 4000 }).catch(() => {});
  const fundido = await estado(p);
  await W(1200);
  const final = await estado(p);
  final.animaciones = await p.evaluate(() => document.querySelector('#btnEncenderVela .llama').getAnimations({ subtree: true }).length);
  salida.servidorNo = { antes: antesFalla, fundido, final, errores: p.err };
  await p.cerrar();
  // Un muro de 60 velas (el servidor manda 24 como mucho: aquí se le contesta con 60): solo arden las que se ven.
  // La visita vería dos filas (paso 27): se mira como la familia, que ve la lista entera.
  p = await abrir(BASE, RUTA, { init: ESPIA() });
  await p.route(/\/api\/velas_muro\//, (r, req) => req.method() === 'GET' ? r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ velas: Array.from({ length: 60 }, (_, i) => ({ id: i + 1, nombre: 'Vela ' + (i + 1), mensaje: 'Hasta siempre', horas_restantes: 48 })), total: 60 }) }) : r.continue());
  await p.evaluate(() => saltarIntro());
  await p.waitForFunction(() => document.body.classList.contains('intro-finished'), null, { timeout: 15000 });
  await p.evaluate(() => { isFamilyAdmin = true; cargarVelasMuro(); });
  await p.waitForFunction(() => document.querySelectorAll('.vela-card').length === 60, null, { timeout: 15000 }); await W(400);
  await p.evaluate(() => scrollTo(0, 0)); await W(400);
  const arriba = await p.evaluate(() => ({ tarjetas: document.querySelectorAll('.vela-card .llama').length, arden: document.querySelectorAll('.vela-card .llama.arde').length, boton: document.querySelectorAll('#btnEncenderVela .llama.arde').length }));
  await p.evaluate(() => document.querySelectorAll('.vela-card')[30].scrollIntoView({ block: 'center' }));
  // El observador avisa en los cuadros siguientes; en un equipo cargado puede tardar: se mira hasta que cuadre, 1,5 s como mucho.
  let enMedio = null;
  for (let i = 0; i < 15; i++) {
    await W(100);
    enMedio = await p.evaluate(() => { const h = innerHeight, l = Array.from(document.querySelectorAll('.vela-card .llama')); const ve = l.map(x => { const r = x.getBoundingClientRect(); return r.bottom > -60 && r.top < h + 60; }); return { arden: l.filter(x => x.classList.contains('arde')).length, enPantalla: ve.filter(Boolean).length, malas: l.filter((x, i) => x.classList.contains('arde') !== ve[i]).length, fases: l.slice(0, 7).map(x => x.style.getPropertyValue('--fase')) }; });
    enMedio.ms = (i + 1) * 100; enMedio.scrollY = await p.evaluate(() => scrollY);
    if (enMedio.malas === 0 && enMedio.enPantalla > 0) break;
  }
  salida.muro60 = { arriba, enMedio, errores: p.err };
  await p.cerrar();
  console.log(JSON.stringify(salida));
})().catch(e => { console.log(JSON.stringify({ falla: e.message })); process.exit(1); });
