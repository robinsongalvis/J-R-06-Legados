// La ceremonia de la vela en Chromium, para prueba_santuario.py (ESPEC_SANTUARIO.md 7.4 a 7.11): la línea de tiempo
// del encendido con la CPU frenada 4x (clases de etapa, foco, inert, animaciones, sonido y vibración), los cuadros
// por segundo y el LayoutCount, saltar y cerrar, el botón ya encendido, dedicar con la vela propia y las dos filas,
// el servidor que dice que no (429 y 500), el doble toque, la pestaña oculta, el movimiento reducido y las alturas
// de la sección con 0, 7 y 24 velas en 390 y 1024. Imprime un JSON.
// uso: node santuario_navegador.js <ruta de S/compat/lib.js> <base> <ruta del homenaje>
const [LIB, BASE, RUTA] = process.argv.slice(2);
const { abrir, W } = require(LIB);
const ID = RUTA.split('/').pop();
const ESPIA = (mas = '') => `
  try { localStorage.clear(); localStorage.setItem('conmemora_' + location.pathname.split('/').pop(), '2027-06-03'); ${mas} } catch (e) {}      // el velo del aniversario no se abre
  window.__audio = { toca: 0 }; window.__vibra = 0;
  try { navigator.vibrate = () => { window.__vibra++; return true; }; } catch (e) {}
  document.addEventListener('DOMContentLoaded', () => { const o = SonidoVela.tocaEn; SonidoVela.tocaEn = (c, t) => { window.__audio.toca++; return o(c, t); }; });
`;
// El estado de la capa y del botón, leído dentro de la página (se instala una vez por carga).
const MIRA = () => {
  window.__mira = () => {
    const c = document.getElementById('santuarioVela'), b = document.getElementById('btnEncenderVela'), lb = b.querySelector('.llama'), lg = c.querySelector('.santuario-vela .llama');
    const una = el => el.getAnimations({ subtree: true }).filter(a => !a.animationName && !a.transitionProperty).length;
    return { t: Math.round(performance.now() - (window.__t0 || 0)), show: c.classList.contains('show'), apagada: c.classList.contains('apagada'), callada: c.classList.contains('callada'), sinOpciones: c.classList.contains('sin-opciones'),
      foco: document.activeElement === c ? 'capa' : (document.activeElement && document.activeElement.id) || document.activeElement.tagName, inert: !!document.querySelector('.container').inert,
      llamaGrandeOp: getComputedStyle(lg).opacity, llamaGrande: una(lg), capa: una(c), capaConTransiciones: c.getAnimations({ subtree: true }).filter(a => !a.animationName).length,
      luz: c.querySelector('.santuario-luz').getAnimations().length, chispas: Array.from(c.querySelectorAll('.santuario-chispa')).filter(x => x.getAnimations().length).length,
      texto: c.querySelector('.santuario-texto').getAnimations().length, opciones: c.querySelector('.santuario-opciones').getAnimations().length, opcionesPE: getComputedStyle(c.querySelector('.santuario-opciones')).pointerEvents,
      lit: b.classList.contains('lit'), pressed: b.getAttribute('aria-pressed'), textoBoton: document.getElementById('textoVela').textContent, contador: parseInt(document.getElementById('contadorVelas').textContent), contadorAnim: document.getElementById('contadorVelas').getAnimations().length,
      llamaBotonOp: lb.style.opacity, llamaBoton: una(lb), llave: localStorage.getItem('vela_' + ID_PERFIL), toca: window.__audio.toca, vibra: window.__vibra, modal: document.getElementById('candleModal').classList.contains('show'), aviso: (document.getElementById('avisoPagina').classList.contains('show') ? document.getElementById('avisoPagina').textContent : ''), sinFoco: document.documentElement.classList.contains('sin-foco') };
  };
};
const salida = {};
async function abre(extra = {}, cpu = 0) {
  const p = await abrir(BASE, RUTA, Object.assign({ init: ESPIA() }, extra));
  p.cdp = await p.context().newCDPSession(p);
  if (cpu) await p.cdp.send('Emulation.setCPUThrottlingRate', { rate: cpu });
  await listo(p);
  return p;
}
async function listo(p) {
  await p.evaluate(() => saltarIntro());
  await p.waitForFunction(() => document.body.classList.contains('intro-finished'), null, { timeout: 15000 }); await W(500);
  await p.evaluate(MIRA);
  await p.evaluate(() => document.getElementById('btnEncenderVela').scrollIntoView({ block: 'center' })); await W(300);
}
const toca = p => p.evaluate(() => { window.__t0 = performance.now(); document.getElementById('btnEncenderVela').click(); });
// Muestras en los instantes pedidos, tomadas con los relojes de la página (así la CPU frenada frena igual a la ceremonia y a la medida).
const linea = (p, instantes) => p.evaluate(ts => new Promise(res => { const m = {}; window.__t0 = performance.now(); document.getElementById('btnEncenderVela').click(); ts.forEach(t => setTimeout(() => { m[t] = window.__mira(); }, t)); setTimeout(() => res(m), Math.max(...ts) + 60); }), instantes);
const velasFalsas = n => Array.from({ length: n }, (_, i) => ({ id: 1000 + i, nombre: ['Robinson', 'María', 'Carlos', 'Johana', 'Andrés', 'Lucía', 'Ana María Rodríguez'][i % 7], mensaje: i % 3 === 0 ? 'Siempre en nuestros corazones, hasta siempre.' : '', horas_restantes: [23, 70, 5, 47][i % 4], duracion_horas: 72 }));
const muroFalso = (p, n) => p.route(/\/api\/velas_muro\//, (r, req) => req.method() === 'GET' ? r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ velas: velasFalsas(n), total: n }) }) : r.continue());
const seccion = p => p.evaluate(() => {
  const r = el => { if (!el) return null; const x = el.getBoundingClientRect(); return { top: Math.round((x.top + scrollY) * 10) / 10, alto: Math.round(x.height * 10) / 10, ancho: Math.round(x.width * 10) / 10 }; };
  const q = s => document.querySelector(s), tarjetas = Array.from(document.querySelectorAll('.vela-card')), mas = document.getElementById('velasMas');
  return { ancho: innerWidth, seccion: r(q('.velas-muro-section')), titulo: r(q('.velas-muro-title')), contador: r(q('.candle-count-text')), cuadricula: r(q('#velasMuroGrid')), boton: r(q('#btnEncenderVela')), altavoz: r(q('#btnSonidoVela')), vacio: r(q('#velasEmpty')), vacioVisible: !!q('#velasEmpty') && getComputedStyle(q('#velasEmpty')).display !== 'none',
    tarjetas: tarjetas.length, filas: new Set(tarjetas.map(t => Math.round(t.getBoundingClientRect().top))).size, tarjeta: r(tarjetas[0]), mas: mas && !mas.hidden ? mas.textContent : '', masCaja: mas && !mas.hidden ? r(mas) : null, columnas: getComputedStyle(q('#velasMuroGrid')).gridTemplateColumns.split(' ').length };
});

(async () => {
  // ── 7.5 La ceremonia con la CPU frenada 4x: la línea de tiempo ──
  let p = await abre({}, 4);
  const antes = await p.evaluate(() => window.__mira());
  // La última partícula acaba a 2.740 ms; con la CPU frenada los relojes de la página llegan hasta 250 ms tarde: se mira a los 3.000.
  const t = await linea(p, [50, 250, 350, 700, 950, 1200, 1800, 3000]);
  await W(200);
  // Toque fuera a 3 s: cierra.
  await p.evaluate(() => { window.__t0 = performance.now(); document.getElementById('santuarioVela').click(); }); await W(60);
  const cerrando = await p.evaluate(() => window.__mira()); await W(260);
  const cerrada = await p.evaluate(() => window.__mira());
  salida.ceremonia = { antes, linea: t, cerrando, cerrada, errores: p.err };
  await p.cerrar();
  // ── 7.5 Cuadros por segundo y LayoutCount, en una carga limpia (sin muestras que fuercen estilos) ──
  p = await abre({}, 4);
  await p.cdp.send('Performance.enable');
  const metrica = async () => { const m = (await p.cdp.send('Performance.getMetrics')).metrics; return Object.fromEntries(m.filter(x => /LayoutCount|RecalcStyleCount/.test(x.name)).map(x => [x.name, x.value])); };
  // La página sigue acomodándose un rato después de desplazarse (fotos que cargan): se espera a que el LayoutCount lleve medio segundo quieto, y lo que se cuenta es la ceremonia.
  for (let quieto = 0, ultimo = -1, espera = 0; quieto < 5 && espera < 8000; espera += 100) { await W(100); const l = (await metrica()).LayoutCount; quieto = l === ultimo ? quieto + 1 : 0; ultimo = l; }
  const m0 = await metrica();
  const fpsP = p.evaluate(() => new Promise(res => { let n = 0; const t0 = performance.now(); const tick = () => { n++; if (performance.now() - t0 < 2800) requestAnimationFrame(tick); else res({ cuadros: n, ms: Math.round(performance.now() - t0) }); }; requestAnimationFrame(tick); document.getElementById('btnEncenderVela').click(); }));
  await W(130); const m1 = await metrica();
  const fps = await fpsP; const m2 = await metrica();
  salida.rendimiento = { fps: Math.round(fps.cuadros / (fps.ms / 1000) * 10) / 10, cuadros: fps.cuadros, ms: fps.ms, layoutToque: m1.LayoutCount - m0.LayoutCount, layoutCeremonia: m2.LayoutCount - m1.LayoutCount, recalcCeremonia: m2.RecalcStyleCount - m1.RecalcStyleCount, errores: p.err };
  await p.cerrar();
  // ── 7.6 Saltar: toque en la capa a 400 ms; toque a 150 ms; Escape a 400; Escape después de lista ──
  p = await abre();
  await toca(p); await W(400); await p.evaluate(() => document.getElementById('santuarioVela').click()); await W(50);
  const saltada = await p.evaluate(() => window.__mira());
  await p.evaluate(() => document.getElementById('santuarioVela').click()); await W(300);
  const cerradaTrasSalto = await p.evaluate(() => window.__mira());
  await p.reload(); await listo(p);
  await toca(p); await W(150); await p.evaluate(() => document.getElementById('santuarioVela').click()); await W(400);
  const saltoTemprano = await p.evaluate(() => window.__mira());
  await p.reload(); await listo(p);
  await toca(p); await W(400); await p.keyboard.press('Escape'); await W(50);
  const escape = await p.evaluate(() => window.__mira());
  await p.keyboard.press('Escape'); await W(300);
  const escapeCierra = await p.evaluate(() => window.__mira());
  salida.salta = { saltada, cerradaTrasSalto, saltoTemprano, escape, escapeCierra, errores: p.err };
  await p.cerrar();
  // ── 7.7 Ya encendida: el botón abre la ventana ──
  // La marca la decide la página (la fecha si hoy es aniversario, 'encendida' si no): se guarda cuando ya existe marcaDeVela y antes de que velas.js lea la llave.
  p = await abre({ init: ESPIA(`document.addEventListener('DOMContentLoaded', () => { try { localStorage.setItem('vela_' + ID_PERFIL, marcaDeVela()); } catch (e) {} });`) });
  const encendida = await p.evaluate(() => Object.assign(window.__mira(), { cursor: getComputedStyle(document.getElementById('btnEncenderVela')).cursor }));
  await toca(p); await W(100);
  const abierta = await p.evaluate(() => window.__mira());
  await p.evaluate(() => cerrarModal('candleModal'));
  salida.yaEncendida = { encendida, abierta, errores: p.err };
  await p.cerrar();
  // ── 7.8 Dedicar desde la ceremonia, con el servidor de verdad; luego 7 y 24 velas (visita) y 24 (familia) ──
  p = await abre();
  const posts = []; p.on('request', r => { if (r.method() === 'POST' && /velas_muro|encender_vela/.test(r.url())) posts.push(r.url().split('/api/')[1].split('/')[0]); });
  await toca(p); await W(2000);
  await p.evaluate(() => document.querySelector('.santuario-dedicar').click()); await W(150);
  const trasDedicar = await p.evaluate(() => window.__mira());
  await p.fill('#vela_nombre', 'Prueba Santuario'); await p.selectOption('#vela_duracion', '24');
  const tocaAntes = await p.evaluate(() => window.__audio.toca);
  await p.evaluate(() => document.getElementById('btnEncenderVelaMuro').click());
  await p.waitForFunction(() => document.querySelector('.vela-card.mia'), null, { timeout: 8000 }).catch(() => {}); await W(120);
  const mia = await p.evaluate(() => { const c = document.querySelector('.vela-card'), una = el => el.getAnimations({ subtree: true }).filter(a => !a.animationName).length; return { mia: c && c.classList.contains('mia'), tiempo: c && c.querySelector('.vela-tiempo').textContent, nombre: c && c.querySelector('.vela-nombre').textContent, llave: localStorage.getItem('vela_muro_' + ID_PERFIL), idPrimera: null, tarjeta: c ? una(c) : -1, llama: c ? una(c.querySelector('.llama')) : -1, calor: getComputedStyle(document.getElementById('calorVela')).display, toca: window.__audio.toca, modal: document.getElementById('candleModal').classList.contains('show') }; });
  mia.tocaAntes = tocaAntes;
  const muro = await p.evaluate(() => fetch(`/api/velas_muro/${ID_PERFIL}`).then(r => r.json()).then(d => ({ n: d.velas.length, primera: d.velas[0] && String(d.velas[0].id), nombre: d.velas[0] && d.velas[0].nombre })));
  await muroFalso(p, 7); await p.evaluate(() => cargarVelasMuro()); await W(600);
  const siete = await seccion(p);
  await p.unroute(/\/api\/velas_muro\//); await muroFalso(p, 24); await p.evaluate(() => cargarVelasMuro()); await W(600);
  const veinticuatro = await seccion(p);
  await p.evaluate(() => { isFamilyAdmin = true; cargarVelasMuro(); }); await W(600);
  const familia = await seccion(p);
  salida.dedicar = { trasDedicar, mia, muro, posts, siete, veinticuatro, familia, errores: p.err };
  await p.cerrar();
  // ── 7.9 El servidor dice que no: 429 de una; 500 con reintentos ──
  p = await abre();
  await p.route(/\/api\/encender_vela\//, r => r.fulfill({ status: 429, contentType: 'application/json', body: '{"detail":"Demasiadas velas"}' }));
  const antes429 = await p.evaluate(() => window.__mira());
  await toca(p);
  // El no llega a ~200 ms (ida y vuelta por el interceptor) y el fundido dura 400: se espera a que el botón vuelva, 2,5 s como mucho, y __mira anota cuándo (t).
  await p.waitForFunction(() => !document.getElementById('btnEncenderVela').classList.contains('lit'), null, { timeout: 2500 }).catch(() => {}); await W(60);
  const tras429 = await p.evaluate(() => window.__mira());
  await p.unroute(/\/api\/encender_vela\//); await p.reload(); await listo(p);
  await p.route(/\/api\/encender_vela\//, r => r.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"caído"}' }));
  const antes500 = await p.evaluate(() => window.__mira());
  await toca(p); await W(1800);
  const lista500 = await p.evaluate(() => window.__mira());
  await p.waitForFunction(() => !document.getElementById('santuarioVela').classList.contains('show'), null, { timeout: 8000 }).catch(() => {});
  const cae500 = await p.evaluate(() => window.__mira()); await W(700);
  const tras500 = await p.evaluate(() => window.__mira());
  salida.servidorNo = { antes429, tras429, antes500, lista500, cae500, tras500, errores: p.err };
  await p.cerrar();
  // ── 7.10 Doble toque y pestaña oculta ──
  p = await abre();
  const pedidos = []; p.on('request', r => { if (r.method() === 'POST' && /encender_vela/.test(r.url())) pedidos.push(1); });
  await toca(p); await W(80); await p.evaluate(() => document.getElementById('btnEncenderVela').click()); await W(400);
  const doble = await p.evaluate(() => window.__mira()); doble.posts = pedidos.length;
  await p.evaluate(() => document.getElementById('santuarioVela').click()); await W(300);
  await p.reload(); await listo(p);
  await toca(p); await W(500);
  await p.evaluate(() => { Object.defineProperty(document, 'hidden', { get: () => true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }); await W(100);
  const oculta = await p.evaluate(() => window.__mira());
  await p.evaluate(() => { Object.defineProperty(document, 'hidden', { get: () => false, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  salida.doble = { doble, oculta, errores: p.err };
  await p.cerrar();
  // ── 7.11 Movimiento reducido ──
  p = await abre({ reducido: true });
  const reducido = await p.evaluate(() => new Promise(res => {
    const c = document.getElementById('santuarioVela'), vistas = new Set(); window.__t0 = performance.now();
    document.getElementById('btnEncenderVela').click();
    const mira = () => c.getAnimations({ subtree: true }).filter(a => !a.animationName && !a.transitionProperty).forEach(a => vistas.add(a));
    const reloj = setInterval(mira, 40);
    setTimeout(() => { clearInterval(reloj); mira(); const props = Array.from(new Set(Array.from(vistas).flatMap(a => a.effect.getKeyframes().flatMap(k => Object.keys(k).filter(z => !['offset', 'computedOffset', 'easing', 'composite'].includes(z))))));
      res({ n: vistas.size, props, luz: c.querySelector('.santuario-luz').getAnimations().length, chispas: Array.from(c.querySelectorAll('.santuario-chispa')).filter(x => x.getAnimations().length).length, lista: !c.classList.contains('sin-opciones'), estado: window.__mira() }); }, 1650);
  }));
  await p.evaluate(() => document.getElementById('santuarioVela').click()); await W(300);
  reducido.incorpora = await p.evaluate(() => { const d = document.createElement('div'); d.className = 'vela-card'; document.getElementById('velasMuroGrid').appendChild(d); Santuario.incorpora(d); const a = d.getAnimations(); return a.flatMap(x => x.effect.getKeyframes().flatMap(k => Object.keys(k).filter(z => !['offset', 'computedOffset', 'easing', 'composite'].includes(z)))).filter((v, i, l) => l.indexOf(v) === i); });
  salida.reducido = reducido; salida.reducido.errores = p.err;
  await p.cerrar();
  // ── 7.4 Alturas: 0, 7 y 24 velas en 390 y en 1024 (visita) ──
  salida.alturas = {};
  for (const ancho of [390, 1024]) {
    p = await abrir(BASE, RUTA, { init: ESPIA(), w: ancho, h: 844, movil: ancho < 768 });
    for (const n of [0, 7, 24]) {
      await p.unroute(/\/api\/velas_muro\//).catch(() => {}); await muroFalso(p, n);
      if (n === 0) { await listo(p); }
      await p.evaluate(() => cargarVelasMuro()); await W(700);
      salida.alturas[`${ancho}_${n}`] = await seccion(p);
    }
    salida.alturas['errores_' + ancho] = p.err;
    await p.cerrar();
  }
  console.log(JSON.stringify(salida));
})().catch(e => { console.log(JSON.stringify({ falla: e.message + ' ' + (e.stack || '').split('\n')[1] })); process.exit(1); });
