"""La foto abierta: acercar con dos dedos, mover e inspeccionar, doble toque y vuelta; a tamaño normal el dedo pasa de foto (ESPEC_GALERIA.md, 9)."""

import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time

import base
from base import siembra

PLANTILLA = os.path.join(base.REPO, "templates", "perfil.html")
ANTES_DEL_PASO = "4317754"      # lo último publicado antes de la galería (las velas): con SIN_GALERIA=1 la cadena da esa página
_cuenta = [0]


def _ok(que, a, b):
    _cuenta[0] += 1
    assert a == b, (que, a, b)


def _cerca(que, a, b, tol):
    _cuenta[0] += 1
    assert abs(a - b) <= tol, (que, a, b, tol)


def _plantilla():
    with open(PLANTILLA, encoding="utf-8") as f:
        return f.read()


def _taller(*partes):
    """Un archivo del taller (la carpeta S junto al repositorio), si este equipo lo tiene."""
    carpeta = base.REPO
    while carpeta != os.path.dirname(carpeta):
        carpeta = os.path.dirname(carpeta)
        ruta = os.path.join(carpeta, "S", *partes)
        if os.path.exists(ruta):
            return ruta
    return None


# ==========================================
# 1. LA PLANTILLA
# ==========================================
def prueba_1_el_visor_trae_el_motor_y_dejo_el_zoom_nativo_solo_dentro():
    """1. El escenario y la foto llevan touch-action: none (el viewport sigue con maximum-scale 5); el motor VisorFoto con Pointer Events, banda 0,55, desaceleración 0,998, resorte con --mov-suave; el doble toque ya no da «me gusta»; el deslizar de antes queda para navegadores sin PointerEvent; sin elementos nuevos en el visor."""
    t = _plantilla()
    for marca in ("overflow: hidden; width: 100%; touch-action: none;", "touch-action: none; -webkit-user-drag: none; user-select: none;\n",
                  "transition: scale var(--mov-base) var(--curva), opacity var(--mov-rapido) var(--curva);",
                  ".lb-content-area.en-gesto .lightbox-img { will-change: transform; }", ".lb-content-area.acercada { cursor: grab; }", ".lb-content-area.moviendo { cursor: grabbing; }",
                  "const VisorFoto = (function () {", "const DESACELERA = 0.998, BANDA = 0.55, TOPE = 4, ASIENTA = 1.15;", "zona.setPointerCapture(e.pointerId)", "'lostpointercapture'", "'gesturestart'",
                  "function resetZoom() {\n            VisorFoto.reposo();\n        }", "if (!window.PointerEvent) {", "VisorFoto.acercada() ? VisorFoto.tecla(e.key) : cambiarImagenLightbox(1)",
                  "getPropertyValue('--mov-suave')", "getPropertyValue('--mov-base')", "getPropertyValue('--curva')", "MOVIMIENTO_REDUCIDO.matches",
                  'content="width=device-width, initial-scale=1.0, maximum-scale=5.0, user-scalable=yes, viewport-fit=cover"'):
        _ok(("trae", marca), marca in t, True)
    for sobra in ("touch-action: pinch-zoom", "lbTouchTime", "transition: transform var(--mov-base) var(--curva-llegada), scale var(--mov-base) var(--curva)", "-webkit-touch-callout"):
        _ok(("ya no trae", sobra), sobra in t, False)
    _ok("will-change permanente en la foto, no (solo con .en-gesto)", re.search(r"^        \.lightbox-img \{[^}]*will-change", t, re.M) is None, True)
    _ok("el deslizar de antes sigue, envuelto", "if (!window.PointerEvent) {\n        let touchstartXLB = 0, touchstartYLB = 0;" in t, True)
    visor = t[t.index('<div id="lightbox"'):t.index('<div class="lb-footer-panel">')]
    _ok("las mismas etiquetas de siempre en el escenario", sorted(re.findall(r"<([a-z]+)", visor)), ["button", "button", "button", "div", "div", "div", "i", "i", "i", "i", "img"])
    motor = t[t.index("const VisorFoto = (function () {"):t.index("</script>", t.index("const VisorFoto = (function () {"))]
    _ok("el motor no pide nada ni mete texto", [p for p in ("fetch(", "http", "innerHTML", "textContent", "innerText", "alert(") if p in motor], [])
    _ok("solo transform (nada de left, top, width ni height escritos)", re.search(r"style\.(left|top|width|height)\s*=", motor) is None, True)
    _ok("el bucle va con requestAnimationFrame y las de una vez con animate", ("requestAnimationFrame(paso)" in motor, "img.animate([{ transform: desde }" in motor), (True, True))
    _ok("ningún tiempo suelto en ms dentro del motor: los toma de la hoja", re.findall(r"duration: (\d+)", motor), [])


def prueba_2_sin_el_paso_26_es_identica_a_la_de_antes():
    """2. La cadena con SIN_GALERIA=1 produce byte a byte la página anterior al paso 26 (commit 4317754; solo donde está el taller con disenio.py)."""
    disenio = _taller("disenio.py")
    if not disenio or not shutil.which("git") or not shutil.which("python3"):
        raise base.Omitida("aquí no está el taller (S/disenio.py) o falta git")
    de_antes = subprocess.run(["git", "-C", base.REPO, "show", ANTES_DEL_PASO + ":templates/perfil.html"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if de_antes.returncode:
        raise base.Omitida("este repositorio no tiene a mano el commit " + ANTES_DEL_PASO)
    salida = os.path.join(base.CARPETA, "sin_galeria.html")
    hecho = subprocess.run(["python3", disenio], cwd=os.path.dirname(disenio), env=dict(os.environ, SIN_GALERIA="1", SALIDA=salida),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
    assert hecho.returncode == 0, hecho.stdout[-800:]
    with open(salida, "rb") as f:
        _ok("SIN_GALERIA=1 idéntica a la de antes del paso 26", f.read() == de_antes.stdout, True)
    _ok("y la del repositorio es distinta (trae el visor nuevo)", open(PLANTILLA, "rb").read() == de_antes.stdout, False)


# ==========================================
# 2. EN EL NAVEGADOR
# ==========================================
def _servidor(puerto, registro):
    """El sitio de verdad en este puerto, con la misma base de la prueba."""
    entorno = {"DATABASE_URL": os.environ["DATABASE_URL"], "DB_SSL_REQUIRED": os.environ.get("DB_SSL_REQUIRED", "true")}
    codigo = (f"import sys; sys.path.insert(0, {base.AQUI!r}); import base, uvicorn; main = base.sitio(); "
              f"uvicorn.run(main.app, host='127.0.0.1', port={puerto}, log_level='warning')")
    return subprocess.Popen([sys.executable, "-c", codigo], env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=registro, stderr=registro)


def _foto():
    """Una foto de 1600 x 1200 (la caja en el visor queda en 390 x 293), sin bajar nada."""
    from PIL import Image, ImageDraw
    ruta = os.path.join(base.CARPETA, "foto_grande.jpg")
    im = Image.new("RGB", (1600, 1200), (184, 150, 46))
    d = ImageDraw.Draw(im)
    for i in range(0, 1600, 200):
        d.rectangle([i, 0, i + 100, 1200], fill=(248, 247, 245))
    im.save(ruta, "JPEG", quality=70)
    return ruta


def prueba_3_en_chromium():
    """3. Dos dedos acercan alrededor del punto entre ellos y la página entera sigue a escala 1; acercada, un dedo la mueve 1:1 y en el borde resiste y vuelve; al soltar con velocidad sigue y se frena sin bucle al final; doble toque a 2,5 hacia el punto y otro doble toque a 1, sin «me gusta»; a tamaño normal deslizar pasa de foto y acercada no; flechas, cambio de foto y Escape vuelven a 1; rueda, Ctrl+rueda, doble clic y arrastre con ratón; con movimiento reducido ni impulso ni animación; LayoutCount +0 durante el gesto. Soltar el pellizco casi en 1 se asienta en 1 y deslizar pasa; el dedo que queda tras el pellizco sigue enseguida (mueve, o pasa de foto); doble toque con 350 ms; la foto que tarda vuelve a 1 al llegar; rueda hacia atrás se asienta."""
    lib, node = _taller("compat", "lib.js"), shutil.which("node")
    if not lib or not node:
        raise base.Omitida("aquí no está el Chromium del taller (S/compat/lib.js) o no está node")
    h = siembra("publicado", familia=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    with open(os.path.join(base.CARPETA, f"servidor{puerto}.log"), "w+") as registro:
        proceso = _servidor(puerto, registro)
        try:
            for _ in range(300):
                try:
                    socket.create_connection(("127.0.0.1", puerto), timeout=1).close()
                    break
                except OSError:
                    if proceso.poll() is not None:
                        registro.seek(0)
                        raise AssertionError("el servidor no arrancó: " + registro.read()[-500:])
                    time.sleep(0.1)
            hecho = subprocess.run([node, os.path.join(base.AQUI, "galeria_navegador.js"), lib, f"http://127.0.0.1:{puerto}", f"/perfil/{h.identificador}", _foto()],
                                   cwd=os.path.dirname(lib), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300)
        finally:
            proceso.terminate()
            proceso.wait(timeout=20)
    try:
        r = json.loads(hecho.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise AssertionError(hecho.stdout[-800:] + hecho.stderr[-800:])
    if "falla" in r and "Executable doesn't exist" in r["falla"]:
        raise base.Omitida("Chromium sin instalar: " + r["falla"][:120])
    assert "falla" not in r, r
    g = r["geometria"]
    _ok("sin errores de página en las tres vueltas", (r["errores"], r["computador"]["errores"], r["reducido"]["errores"]), ([], [], []))
    _ok("dos fotos, la caja de la foto 390 x 293 y el escenario a lo ancho", (g["fotos"], g["w"], g["h"], g["W"], g["alt"]), (2, 390, 293, 390, "Foto 1 de 2"))
    pz = r["pellizco"]
    _ok("el pellizco no acerca la página entera (visualViewport.scale 1) y al soltar queda quieta sin will-change", (pz["vv"], pz["modo"], pz["enGesto"], pz["willAntes"], pz["willDespues"]), (1, "quieto", False, "auto", "auto"))
    _cerca("pellizco 40→140: s = 3,5", pz["T"]["s"], 3.5, 0.02)
    _cerca("y el punto entre los dedos no se movió (tx)", pz["T"]["tx"], pz["esperado"]["tx"], 1)
    _cerca("y el punto entre los dedos no se movió (ty)", pz["T"]["ty"], pz["esperado"]["ty"], 1)
    mv = r["mover"]
    _ok("acercada, un dedo la mueve 1:1 desde el primer movimiento (error ≤ 1 px en 20 movimientos), con will-change solo mientras el dedo está abajo", (mv["peor"] <= 1, mv["willConDedo"], mv["despues"]["will"], mv["despues"]["enGesto"]), (True, "transform", "auto", False))
    _ok("sin disposición por cuadro: LayoutCount +0 entre el tercer movimiento y el último", mv["layoutCount"], 0)
    b = r["banda"]
    _cerca("en el borde resiste: con el dedo tx = límite + banda", b["conDedo"], b["esperadoConDedo"], 1)
    _cerca("y al soltar vuelve al límite", b["tras600ms"], b["limite"], 1)
    _ok("sin rebote: nunca pasa el límite y es decreciente", (b["minimo"] >= b["limite"] - 0.5, b["decreciente"]), (True, True))
    im = r["impulso"]
    _ok("al soltar con velocidad sigue sola (a 100 ms ≥ 40 px más) y se frena en el límite sin pasarse más de 48 px, sin bucle al final", (im["a100ms"] <= im["txSoltar"] - 40, im["minimo"] >= im["limite"] - 48, im["bucle"], im["enGesto"]), (True, True, False, False))
    _cerca("y queda en el límite", im["final"], im["limite"], 1)
    d = r["dobleToque"]
    _ok("doble toque: a 120 ms se ve entre 1,05 y 2,45 con una animación; al final 0 animaciones; otro doble toque vuelve a scale(1); sin «me gusta»", (1.05 < d["a120ms"]["sVisto"] < 2.45, d["a120ms"]["anims"], d["anims"], d["vuelta"], d["like"]), (True, 1, 0, "scale(1)", {"liked": False, "corazones": 0}))
    _cerca("acerca a 2,5", d["T"]["s"], 2.5, 0.02)
    _cerca("hacia el punto tocado (tx)", d["T"]["tx"], d["esperado"]["tx"], 1)
    _cerca("hacia el punto tocado (ty)", d["T"]["ty"], d["esperado"]["ty"], 1)
    ps = r["pasar"]
    _ok("a tamaño normal deslizar pasa a la foto 2 con el fundido (scale(1)); acercada no pasa y la foto se mueve; ArrowRight acercada la mueve 40 px; cambiar de foto vuelve a 1; ArrowRight a tamaño normal pasa; Escape acercada cierra a 1",
        (ps["normal"], ps["acercada"]["indice"], round(ps["acercada"]["tx"]), ps["flechaAcercada"]["indice"], round(ps["flechaAcercada"]["tx"] - ps["acercada"]["tx"]), ps["cambio"], ps["flechaNormal"]["indice"], ps["escape"]),
        ({"indice": 1, "T": "scale(1)"}, 0, -180, 0, -40, {"indice": 1, "T": "scale(1)"}, 0, {"show": False, "T": "scale(1)"}))
    c = r["computador"]
    # Lo que pide p.mouse.wheel no es lo que llega (este Chromium entrega la mitad): la escala se compara con el deltaY que llegó.
    llego = c["rueda"]["llego"]
    _ok("una sola rueda llegó, en el puntero", (len(llego), llego[0][1], llego[0][2]), (1, 700, 400))
    _cerca("rueda: s = exp(0,0025·|deltaY|), recortado a 1,4", c["rueda"]["s"], min(1.4, max(0.7, math.exp(-0.0025 * llego[0][0]))), 0.005)
    _cerca("hacia el puntero: en y el punto de la foto bajo él no se mueve", c["rueda"]["uAntes"]["y"], c["rueda"]["uDespues"]["y"], 0.5)
    _ok("en x también, salvo que la foto todavía quepa a lo ancho (entonces tx = 0 por los límites)", abs(c["rueda"]["uAntes"]["x"] - c["rueda"]["uDespues"]["x"]) <= 0.5 or (c["rueda"]["lx"] == 0 and c["rueda"]["tx"] == 0), True)
    _ok("Ctrl+rueda queda prevenida (la página no se acerca) y acerca con el factor recortado a 1,4 por evento", (c["ctrl"]["prevenido"], round(c["ctrl"]["s"], 2)), (True, round(c["rueda"]["s"] * 1.4, 2)))
    _ok("y con la foto ya más ancha que el escenario el punto bajo el puntero no se mueve", (c["ctrl"]["lx"] > 0, abs(c["ctrl"]["uAntes"]["x"] - c["ctrl"]["uDespues"]["x"]) <= 0.5, abs(c["ctrl"]["uAntes"]["y"] - c["ctrl"]["uDespues"]["y"]) <= 0.5), (True, True, True))
    _cerca("doble clic: 2,5", c["dobleClic"]["s"], 2.5, 0.02)
    _cerca("hacia el punto", c["dobleClic"]["tx"], c["dobleClic"]["esperadoTx"], 1)
    _ok("arrastre con ratón 1:1, sin arrastre nativo de la imagen, y el botón «Foto siguiente» acercada pasa y vuelve a 1", (max(abs(e) for e in c["arrastre"]) <= 1, c["userDrag"], c["siguiente"]), (True, "none", {"indice": 1, "T": "scale(1)"}))
    a = r["asienta"]
    _ok("casi normal: soltar el pellizco en 1,08 se asienta en scale(1) y deslizar pasa a la foto 2", (a["tras108"], a["indice"]), ("scale(1)", 1))
    _cerca("y en 1,3 se queda en 1,3", a["tras130"], 1.3, 0.01)
    rl = r["relevo"]
    _ok("queda un dedo tras pasar de 4: ya mueve (modo mover) y la escala vuelve a 4", (rl["conDedo"]["modo"], rl["final"]["s"]), ("mover", 4))
    _cerca("y la foto llega adonde ese dedo la llevó, 120 px a la derecha (tx)", rl["final"]["tx"], rl["esperado"]["tx"], 1)
    _cerca("(ty)", rl["final"]["ty"], rl["esperado"]["ty"], 1)
    _ok("pellizco para cerrar y, sin levantar el dedo que queda, deslizar pasa de foto", rl["cerrarYPasar"], {"indice": 1, "T": "scale(1)"})
    _cerca("doble toque con 350 ms entre toques acerca a 2,5", r["dobleLento"], 2.5, 0.02)
    td = r["tarde"]
    _ok("foto que tarda: el pellizco sobre la anterior (3,5) se deshace al llegar la nueva", (round(td["conLaVieja"], 2), td["alLlegar"], td["modo"], td["indice"]), (3.5, "scale(1)", "quieto", 1))
    _ok("rueda hacia atrás: 1,8 → 1,4 → casi normal se asienta en scale(1)", (round(c["ruedaAtras"]["primera"], 2), c["ruedaAtras"]["segunda"]), (1.4, "scale(1)"))
    rd = r["reducido"]
    _ok("movimiento reducido: el doble toque es un salto (2,5 exacto, 0 animaciones) y al soltar no hay impulso ni bucle", (rd["dobleToque"], rd["flick"]["a100ms"] == rd["flick"]["txSoltar"], rd["flick"]["bucle"]), ({"s": 2.5, "sVisto": 2.5, "anims": 0}, True, False))
