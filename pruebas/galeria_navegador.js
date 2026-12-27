// La foto abierta en Chromium, para prueba_galeria.py: pellizco de dos dedos por CDP (acerca alrededor del punto entre los
// dedos y la página entera no se acerca), mover 1:1 acercada, banda y vuelta en el borde, impulso al soltar, doble toque
// y vuelta, pasar de foto solo a tamaño normal, cambio de foto y cierre a 1, teclado, rueda y doble clic en computador,
// movimiento reducido sin impulso, y LayoutCount quieto durante el gesto; soltar casi en 1 se asienta, el dedo que queda
// tras el pellizco sigue enseguida, doble toque lento, la foto que tarda vuelve a 1 al llegar. Imprime un JSON.
// uso: node galeria_navegador.js <ruta de S/compat/lib.js> <base> <ruta del homenaje> <foto jpg para contestar las imágenes>
const [LIB, BASE, RUTA, FOTO] = process.argv.slice(2);
const { abrir, W } = require(LIB);
const salida = {};
const pts = (a, b) => [{ x: a[0], y: a[1], id: 0 }, { x: b[0], y: b[1], id: 1 }];
const toque = (cdp, type, touchPoints) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints });
const T = p => p.evaluate(() => { const t = document.getElementById('lightbox-img').style.transform, m = /translate\(([-\d.e]+)px, ([-\d.e]+)px\) scale\(([-\d.e]+)\)/.exec(t); return m ? { tx: +m[1], ty: +m[2], s: +m[3], raw: t } : { tx: 0, ty: 0, s: t === 'scale(1)' ? 1 : NaN, raw: t }; });
const est = p => p.evaluate(() => Object.assign(VisorFoto.estado(), { vv: +window.visualViewport.scale.toFixed(3), indice: indexImagenActual, enGesto: document.getElementById('lb-content-area').classList.contains('en-gesto'), will: getComputedStyle(document.getElementById('lightbox-img')).willChange, anims: document.getElementById('lightbox-img').getAnimations().length, show: document.getElementById('lightbox').classList.contains('show'), sVisto: new DOMMatrix(getComputedStyle(document.getElementById('lightbox-img')).transform).a }));
const geo = p => p.evaluate(() => { const z = document.getElementById('lb-content-area'), i = document.getElementById('lightbox-img'), r = z.getBoundingClientRect(); return { W: z.clientWidth, H: z.clientHeight, x: r.x, y: r.y, w: i.offsetWidth, h: i.offsetHeight }; });
const lim = (g, k) => ({ x: Math.max(0, (k * g.w - g.W) / 2), y: Math.max(0, (k * g.h - g.H) / 2) });
const banda1 = (d, k) => d * 0.55 * k / (k + 0.55 * Math.abs(d));
const muestrea = p => p.evaluate(() => { window.__m = []; const f = () => { const e = VisorFoto.estado(); window.__m.push([performance.now(), e.tx, e.ty, e.s]); if (window.__m.length < 300) requestAnimationFrame(f); }; requestAnimationFrame(f); });
async function abre(p, i = 0) { await p.evaluate(i => abrirLightboxPorId(galeriaDB[i].id), i); await W(900); }
async function pellizco(cdp, cx, cy, d0, d1, pasos = 8) {
  await toque(cdp, 'touchStart', pts([cx - d0, cy], [cx + d0, cy]));
  for (let i = 1; i <= pasos; i++) { const d = d0 + (d1 - d0) * i / pasos; await toque(cdp, 'touchMove', pts([cx - d, cy], [cx + d, cy])); await W(16); }
  await toque(cdp, 'touchEnd', []);
}
async function arrastra(cdp, x0, y0, dx, dy, pasos, quieto = 0, cada = null) {
  await toque(cdp, 'touchStart', [{ x: x0, y: y0, id: 0 }]);
  for (let i = 1; i <= pasos; i++) { await toque(cdp, 'touchMove', [{ x: x0 + dx * i, y: y0 + dy * i, id: 0 }]); if (cada) await cada(i); else await W(16); }
  if (quieto) await W(quieto);
  await toque(cdp, 'touchEnd', []);
}
async function abrePagina(extra = {}) {
  const p = await abrir(BASE, RUTA, extra);
  await p.route(/res\.cloudinary\.com|images\.unsplash\.com/, r => r.fulfill({ path: FOTO, contentType: 'image/jpeg' }));
  await p.reload({ waitUntil: 'domcontentloaded' }); await W(1200);
  await p.evaluate(() => saltarIntro());
  await p.waitForFunction(() => document.body.classList.contains('intro-finished'), null, { timeout: 15000 }); await W(500);
  return p;
}
(async () => {
  // ── Teléfono 390x844 ──
  let p = await abrePagina();
  const cdp = await p.context().newCDPSession(p); await cdp.send('Performance.enable');
  await abre(p, 0);
  const g = await geo(p), Cc = { x: g.W / 2, y: g.H / 2 }, cy = Math.round(g.y + g.H / 2 + 20), cx = 195;
  salida.geometria = Object.assign({ fotos: await p.evaluate(() => galeriaDB.length), alt: await p.evaluate(() => document.getElementById('lightbox-img').alt) }, g);
  // pellizco con ancla: el punto entre los dedos (cx, cy) no se mueve; la página entera sigue a escala 1
  const antes = await est(p);
  await pellizco(cdp, cx, cy, 40, 140); await W(300);
  const f = { x: cx - g.x, y: cy - g.y }, esp = { tx: (f.x - Cc.x) * (1 - 3.5), ty: (f.y - Cc.y) * (1 - 3.5) }, t1 = await T(p), e1 = await est(p);
  salida.pellizco = { T: t1, esperado: esp, vv: e1.vv, willAntes: antes.will, willDespues: e1.will, enGesto: e1.enGesto, modo: e1.modo };
  // 1:1 con un dedo, y LayoutCount quieto desde el tercer movimiento
  const err = []; let m3 = null;
  await toque(cdp, 'touchStart', [{ x: cx, y: cy, id: 0 }]); await W(30);
  const will = await p.evaluate(() => getComputedStyle(document.getElementById('lightbox-img')).willChange);
  for (let i = 1; i <= 20; i++) { if (i === 3) m3 = await cdp.send('Performance.getMetrics'); await toque(cdp, 'touchMove', [{ x: cx + 8 * i, y: cy + 4 * i, id: 0 }]); await W(16); const ti = await T(p); err.push([+(ti.tx - t1.tx - 8 * i).toFixed(2), +(ti.ty - t1.ty - 4 * i).toFixed(2)]); }
  const m20 = await cdp.send('Performance.getMetrics'); await toque(cdp, 'touchEnd', []); await W(700);
  const layout = v => v.metrics.find(x => x.name === 'LayoutCount').value;
  salida.mover = { errores: err, peor: Math.max(...err.map(e => Math.max(Math.abs(e[0]), Math.abs(e[1])))), layoutCount: layout(m20) - layout(m3), willConDedo: will, despues: await est(p) };
  // banda en el borde y vuelta
  await abre(p, 0); await pellizco(cdp, cx, cy, 40, 140); await W(300); const t2 = await T(p), l = lim(g, 3.5);
  await toque(cdp, 'touchStart', [{ x: 10, y: cy, id: 0 }]);
  for (let i = 1; i <= 30; i++) { await toque(cdp, 'touchMove', [{ x: 10 + 20 * i, y: cy, id: 0 }]); await W(16); }
  await W(200); const conDedo = await T(p); await muestrea(p); await toque(cdp, 'touchEnd', []); await W(600); const t3 = await T(p);
  const m = await p.evaluate(() => window.__m), txs = m.map(x => x[1]);
  salida.banda = { limite: l.x, esperadoConDedo: l.x + banda1(t2.tx + 600 - l.x, g.W), conDedo: conDedo.tx, tras600ms: t3.tx, minimo: Math.min(...txs), decreciente: txs.every((v, i) => !i || v <= txs[i - 1] + 0.01) };
  // impulso: sigue sola y frena en el límite, sin pasarse más de 48 px
  await abre(p, 0); await pellizco(cdp, cx, cy, 40, 140); await W(300);
  await toque(cdp, 'touchStart', [{ x: 300, y: cy, id: 0 }]);
  for (let i = 1; i <= 10; i++) { await toque(cdp, 'touchMove', [{ x: 300 - 30 * i, y: cy, id: 0 }]); await W(16); }
  const tSoltar = await T(p); await muestrea(p); await toque(cdp, 'touchEnd', []); await W(100); const t4 = await T(p); await W(1400); const t5 = await T(p), e5 = await est(p);
  const m2 = await p.evaluate(() => window.__m), txs2 = m2.map(x => x[1]);
  salida.impulso = { txSoltar: tSoltar.tx, a100ms: t4.tx, minimo: Math.min(...txs2), final: t5.tx, limite: -l.x, bucle: e5.bucle, enGesto: e5.enGesto, velocidad: await p.evaluate(() => VisorFoto.ultimaVelocidad()) };
  // doble toque hacia el punto y vuelta; sin «me gusta»
  await abre(p, 0); await p.evaluate(() => localStorage.removeItem('liked_foto_' + galeriaDB[indexImagenActual].id));
  await p.touchscreen.tap(300, cy); await W(120); await p.touchscreen.tap(300, cy); await W(120); const e6 = await est(p); await W(300); const t6 = await T(p), e6b = await est(p);
  const esp6 = { tx: (300 - g.x - Cc.x) * (1 - 2.5), ty: (cy - g.y - Cc.y) * (1 - 2.5) };
  await p.touchscreen.tap(100, 300); await W(120); await p.touchscreen.tap(100, 300); await W(400); const t7 = await T(p);
  salida.dobleToque = { a120ms: { sVisto: e6.sVisto, anims: e6.anims }, T: t6, esperado: esp6, anims: e6b.anims, vuelta: t7.raw, like: await p.evaluate(() => ({ liked: !!localStorage.getItem('liked_foto_' + galeriaDB[indexImagenActual].id), corazones: document.querySelectorAll('.doble-tap-corazon').length })) };
  // pasar de foto: a tamaño normal sí, acercada no; cambiar y cerrar vuelven a 1
  await abre(p, 0); await arrastra(cdp, 300, cy, -22.5, 0, 8); await W(600); const e8 = await est(p), t8 = await T(p);
  await abre(p, 0); await pellizco(cdp, cx, cy, 40, 140); await W(300); await arrastra(cdp, 300, cy, -22.5, 0, 8, 200); await W(500); const e9 = await est(p), t9 = await T(p);
  await p.keyboard.press('ArrowRight'); await W(100); const t10 = await T(p), e10 = await est(p);
  await p.click('.lightbox-prev', { force: true }).catch(() => null); await p.evaluate(() => cambiarImagenLightbox(1)); await W(600); const t11 = await T(p), e11 = await est(p);
  await p.keyboard.press('ArrowRight'); await W(600); const e12 = await est(p);
  await pellizco(cdp, cx, cy, 40, 140); await W(300); await p.keyboard.press('Escape'); await W(400); const t13 = await T(p), e13 = await est(p);
  salida.pasar = { normal: { indice: e8.indice, T: t8.raw }, acercada: { indice: e9.indice, tx: t9.tx, modo: e9.modo }, flechaAcercada: { indice: e10.indice, tx: t10.tx }, cambio: { indice: e11.indice, T: t11.raw }, flechaNormal: { indice: e12.indice }, escape: { show: e13.show, T: t13.raw } };
  // casi normal: 100 → 108 (1,08) se asienta en 1 y deslizar pasa de foto; 100 → 130 (1,3) se queda
  await abre(p, 0); await pellizco(cdp, cx, cy, 100, 108, 6); await W(500); const t14 = await T(p);
  await arrastra(cdp, 300, cy, -22.5, 0, 8); await W(600); const e14 = await est(p);
  await abre(p, 0); await pellizco(cdp, cx, cy, 100, 130, 6); await W(500); const t15 = await T(p);
  salida.asienta = { tras108: t14.raw, indice: e14.indice, tras130: t15.s };
  // queda un dedo tras el pellizco: más allá de 4 (40 → 190, nominal 4,75) sigue moviendo enseguida (la foto llega adonde la llevó:
  // 120 px desde el ancla). En CDP, touchEnd con una lista suelta los puntos LISTADOS: para que quede el dedo 0 se lista el 1.
  await abre(p, 0); await toque(cdp, 'touchStart', pts([cx - 40, cy], [cx + 40, cy]));
  for (let i = 1; i <= 10; i++) { const d = 40 + 15 * i; await toque(cdp, 'touchMove', pts([cx - d, cy], [cx + d, cy])); await W(16); }
  await toque(cdp, 'touchEnd', [{ x: cx + 190, y: cy, id: 1 }]); await W(30); const e16 = await est(p), t16 = await T(p);      // se levanta el dedo 1, queda el 0
  for (let i = 1; i <= 10; i++) { await toque(cdp, 'touchMove', [{ x: cx - 190 + 12 * i, y: cy, id: 0 }]); await W(25); }
  await W(700); const t17 = await T(p); await toque(cdp, 'touchEnd', []); await W(300);
  salida.relevo = { conDedo: { s: t16.s, modo: e16.modo }, final: t17, esperado: { tx: 120, ty: (f.y - Cc.y) * (1 - 4) } };
  // pellizco para cerrar (3,5 → 0,75), se levanta un dedo y el otro, sin esperar, desliza 180 px: pasa de foto
  await abre(p, 0); await pellizco(cdp, cx, cy, 40, 140); await W(300);
  await toque(cdp, 'touchStart', pts([cx - 140, cy], [cx + 140, cy]));
  for (let i = 1; i <= 8; i++) { const d = 140 - 110 * i / 8; await toque(cdp, 'touchMove', pts([cx - d, cy], [cx + d, cy])); await W(16); }
  await toque(cdp, 'touchEnd', [{ x: cx - 30, y: cy, id: 0 }]); await W(30);      // se levanta el dedo 0 (el listado), queda el 1
  for (let i = 1; i <= 10; i++) { await toque(cdp, 'touchMove', [{ x: cx + 30 - 18 * i, y: cy, id: 1 }]); await W(25); }
  await toque(cdp, 'touchEnd', []); await W(800); const e18 = await est(p), t18 = await T(p);
  salida.relevo.cerrarYPasar = { indice: e18.indice, T: t18.raw };
  // doble toque con calma: 350 ms entre toques
  await abre(p, 0); await p.touchscreen.tap(300, cy); await W(350); await p.touchscreen.tap(300, cy); await W(500); salida.dobleLento = (await T(p)).s;
  // la foto que tarda: pasar a ella y pellizcar la anterior mientras carga; al llegar vuelve a 1
  await p.route(/tarde=1/, async r => { await W(1500); await r.fulfill({ path: FOTO, contentType: 'image/jpeg' }); });
  await abre(p, 0); await p.evaluate(() => { galeriaDB[1].url += (galeriaDB[1].url.includes('?') ? '&' : '?') + 'tarde=1'; cambiarImagenLightbox(1); }); await W(300);
  await pellizco(cdp, cx, cy, 40, 140); await W(200); const t20 = await T(p); await W(1800); const t21 = await T(p), e21 = await est(p);
  await p.unroute(/tarde=1/);
  salida.tarde = { conLaVieja: t20.s, alLlegar: t21.raw, modo: e21.modo, indice: e21.indice };
  salida.errores = p.err; await p.cerrar();
  // ── Computador 1200x800: rueda hacia el puntero y doble clic ──
  p = await abrePagina({ w: 1200, h: 800, movil: false });
  await abre(p, 0); const gd = await geo(p);
  const q = { x: 700, y: 400 }, u = t => ({ x: (q.x - gd.x - gd.W / 2 - t.tx) / t.s, y: (q.y - gd.y - gd.H / 2 - t.ty) / t.s }), td0 = await T(p);
  await p.evaluate(() => { window.__w = []; document.getElementById('lb-content-area').addEventListener('wheel', e => window.__w.push([e.deltaY, e.clientX, e.clientY]), true); });
  await p.mouse.move(q.x, q.y); await p.mouse.wheel(0, -200); await W(100); const td1 = await T(p), llego = await p.evaluate(() => window.__w);
  const ctrl = await p.evaluate(q => { const e = new WheelEvent('wheel', { deltaY: -50, ctrlKey: true, clientX: q.x, clientY: q.y, bubbles: true, cancelable: true }); document.getElementById('lb-content-area').dispatchEvent(e); return e.defaultPrevented; }, q); await W(100); const td2 = await T(p);
  // rueda hacia atrás (deltaY +100 dos veces): 1,798 → 1,4 → 1,09 se asienta en 1
  const atras = async () => { await p.evaluate(q => document.getElementById('lb-content-area').dispatchEvent(new WheelEvent('wheel', { deltaY: 100, clientX: q.x, clientY: q.y, bubbles: true, cancelable: true })), q); await W(60); return T(p); };
  const td2b = await atras(), td2c = await atras();
  await abre(p, 0); await p.mouse.dblclick(600, 400); await W(400); const td3 = await T(p);
  await p.mouse.move(600, 400); await p.mouse.down(); const errM = [];
  for (let i = 1; i <= 10; i++) { await p.mouse.move(600 + 8 * i, 400); await W(16); const ti = await T(p); errM.push(+(ti.tx - td3.tx - 8 * i).toFixed(2)); }
  await p.mouse.up(); await W(300);
  await p.click('.lightbox-next'); await W(600); const ed = await est(p), td4 = await T(p);
  salida.computador = { rueda: { llego, s: td1.s, tx: td1.tx, lx: lim(gd, td1.s).x, uAntes: u(td0), uDespues: u(td1) }, ctrl: { prevenido: ctrl, s: td2.s, lx: lim(gd, td2.s).x, uAntes: u(td1), uDespues: u(td2) }, ruedaAtras: { desde: td2.s, primera: td2b.s, segunda: td2c.raw }, dobleClic: { s: td3.s, esperadoTx: (600 - gd.x - gd.W / 2) * (1 - 2.5), tx: td3.tx }, arrastre: errM, siguiente: { indice: ed.indice, T: td4.raw }, userDrag: await p.evaluate(() => getComputedStyle(document.getElementById('lightbox-img')).webkitUserDrag), errores: p.err };
  await p.cerrar();
  // ── Movimiento reducido: sin impulso, doble toque de un salto ──
  p = await abrePagina({ reducido: true });
  const cdp2 = await p.context().newCDPSession(p);
  await abre(p, 0); await p.touchscreen.tap(300, cy); await W(120); await p.touchscreen.tap(300, cy); await W(20); const er = await est(p);
  await abre(p, 0); await pellizco(cdp2, cx, cy, 40, 140); await W(200);
  await toque(cdp2, 'touchStart', [{ x: 300, y: cy, id: 0 }]);
  for (let i = 1; i <= 10; i++) { await toque(cdp2, 'touchMove', [{ x: 300 - 30 * i, y: cy, id: 0 }]); await W(16); }
  const trSoltar = await T(p); await toque(cdp2, 'touchEnd', []); await W(100); const tr = await T(p), er2 = await est(p);
  salida.reducido = { dobleToque: { s: er.s, sVisto: er.sVisto, anims: er.anims }, flick: { txSoltar: trSoltar.tx, a100ms: tr.tx, bucle: er2.bucle }, errores: p.err };
  await p.cerrar();
  console.log(JSON.stringify(salida));
})().catch(e => { console.log(JSON.stringify({ falla: e.stack })); process.exit(0); });
