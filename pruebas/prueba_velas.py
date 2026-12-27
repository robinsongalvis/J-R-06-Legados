"""Las velas: la llama dibujada en los tres sitios, el encendido (sonido después de pintar, apagado con fundido si el servidor dice que no), el sonido sin archivos y el muro que arde solo donde se ve (ESPEC_VELAS.md, 9)."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import base
from base import siembra
from peticiones import dice

PLANTILLA = os.path.join(base.REPO, "templates", "perfil.html")
with open(os.path.join(base.AQUI, "contrato.json"), encoding="utf-8") as _f:
    RUTAS = {(r["metodo"], r["direccion"]): r for r in json.load(_f)["rutas"]}
LLAMA = '<span class="llama arde" aria-hidden="true"><i class="llama-halo"></i><i class="llama-onda"></i><i class="llama-cuerpo"></i><i class="llama-nucleo"></i><i class="llama-base"></i></span>'
# Los textos de siempre siguen con el mismo conteo que en lo publicado (578592b), más los nuevos; desde el paso 27 (la
# ceremonia) el botón encendido dice «Dedicarla con tu nombre» (capa, al cargar y al tocar) y «Vela encendida» queda solo en el aniversario.
TEXTOS = {"Encender una vela": 4, "Vela encendida": 1, "Dedicarla con tu nombre y un mensaje": 0, "Dedicarla con tu nombre": 3, "Tu vela quedó encendida.": 2,
          "No se pudo encender la vela. Revisa tu conexión e inténtalo de nuevo.": 3, "Con sonido": 1, "Sin sonido": 0, "Sonido de la vela": 1, "Una luz que permanece en su memoria": 1}
_cuenta = [0]


def _ok(que, a, b):
    _cuenta[0] += 1
    assert a == b, (que, a, b)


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


def _propiedades(cuadros):
    """Qué propiedades mueve un bloque de keyframes o una lista de element.animate."""
    return set(re.findall(r"(?:^|[{,\s])([a-zA-Z-]+)\s*:", cuadros)) - {"from", "to", "offset", "easing"}


# ==========================================
# 1. LA PLANTILLA
# ==========================================
def prueba_1_la_llama_esta_en_los_tres_sitios():
    """1. La misma llama de cinco capas en el botón, en los dos botones del aniversario, en la ceremonia y en la plantilla del muro; el glifo con sombra se fue."""
    t = _plantilla()
    _ok("llama en el botón, en el aniversario y en la ceremonia", t.count(LLAMA), 4)
    _ok("en el botón principal, después del glifo", '<i class="fas fa-fire candle-icon" aria-hidden="true"></i>\n                    ' + LLAMA + '\n                    <span id="textoVela">' in t, True)
    _ok("en el aniversario, dentro del botón y con su estado", t.count('aria-pressed="false" onclick="Conmemora.vela(this)"{% if not conm.velas_caben %} disabled{% endif %}><i class="fas fa-fire candle-icon" aria-hidden="true"></i>' + LLAMA), 2)
    _ok("en el muro, con su fase", t.count("""<span class="vela-flame llama" aria-hidden="true" style="--fase:${i % 6 ? '-' + (i % 6) * 0.5 + 's' : '0s'}"><i class="llama-halo"></i>"""), 1)
    for marca in ("--llama-rgb: 233, 168, 63;", ".btn-candle.lit .candle-icon { display: none; }", ".btn-candle.lit .llama, .vela-card .llama { display: inline-block; }",
                  ".vela-flame { font-size: var(--ico-3); line-height: 1; }", "@keyframes llamaRespira", "html.sin-foco .llama.arde > i { animation-play-state: paused; }",
                  'id="btnSonidoVela"', 'id="calorVela" aria-hidden="true"', "function nacerLlama(llama)", "SonidoVela.tocaEn", "new IntersectionObserver(", "navigator.vibrate(12)",
                  'aria-live="polite" aria-atomic="true"', "cargarVelasMuro(true)", "SonidoVela.prepara();", "apagarLlama(l, i === 0 ? vuelve : null)",
                  # vuelta 1: el envoltorio se mece a 5 s y se pausa con la pestaña oculta; el botón no crece; solo arden las que se ven; estado para el lector
                  "@keyframes llamaMece", ".llama.arde { animation: llamaMece 5s ease-in-out infinite; animation-delay: var(--fase); }", "html.sin-foco .llama.arde { animation-play-state: paused; }",
                  ".btn-candle .llama { font-size: var(--ico-2); margin: -0.2em 0; }", "forEach(l => observadorVelas.observe(l))", "observadorVelas.unobserve(l)",
                  'aria-pressed="false" onclick="tocarVela()"', "btnVela.removeAttribute('aria-pressed')", "btnVela.setAttribute('aria-pressed', 'false')", "b.setAttribute('aria-pressed', lit ? 'true' : 'false')",
                  "if (ctx) toca(); else setTimeout(toca, MS_VELA_TRAS_PINTAR);", "SonidoVela.sonar(() => yaEncendida(localStorage.getItem('vela_' + ID_PERFIL)))",
                  # retoques: el cuerpo vacila con paradas desiguales a 2,2 s, sin alternate; el contexto de audio nace en un rato ocioso y el toque solo lo despierta
                  "@keyframes llamaVacila", ".llama.arde .llama-cuerpo { animation: llamaVacila 2.2s ease-in-out infinite; animation-delay: var(--fase); }",
                  "function creaOcioso()", "requestIdleCallback(creaOcioso", "if (ctx) listo(); else setTimeout(listo, MS_VELA_TRAS_PINTAR);"):
        _ok(("trae", marca), marca in t, True)
    for sobra in ("text-shadow: 0 0 10px rgba(233, 168, 63, 0.45)", "drop-shadow(0 0 6px rgba(233, 168, 63, 0.4))", "vibrate([30, 50, 30])", "confeti", "confetti"):
        _ok(("ya no trae", sobra), sobra in t, False)
    _ok("una llama en el muro no es un span de texto para el aniversario", "b.querySelector('span:not(.llama)').textContent" in t, True)


def prueba_1_solo_se_mueven_transform_y_opacity():
    """1. En flicker, flickerVela, llamaRespira, llamaMece, llamaVacila y en todo element.animate del encendido y del apagado solo aparecen transform y opacity; nada de filter ni box-shadow animados."""
    t = _plantilla()
    for nombre in ("flicker", "flickerVela", "llamaRespira", "llamaMece", "llamaVacila"):
        cuadros, = re.findall(r"@keyframes %s \{((?:[^{}]*\{[^{}]*\})+)" % nombre, t)
        _ok(("keyframes", nombre), _propiedades(cuadros) <= {"transform", "opacity"}, True)
    velas = t[t.index("function nacerLlama(llama)"):t.index("window.SonidoVela = (function () {")]
    llamadas = re.findall(r"\.animate\((\[.*?\]), \{", velas)
    _ok("hay seis animate: fundido reducido, nace, onda, apagado con fundido, calor, contador", len(llamadas), 6)
    for cuadros in llamadas:
        _ok(("animate", cuadros[:60]), _propiedades(cuadros) <= {"transform", "opacity"}, True)
    _ok("ninguno deja estado (sin fill)", "fill:" in velas, False)
    hoja = t[t.index("LAS VELAS: LA LLAMA"):t.index("</style>", t.index("LAS VELAS: LA LLAMA"))]
    _ok("ningún filter ni sombra en la hoja nueva", bool(re.search(r"(filter|box-shadow|text-shadow)", hoja)), False)
    _ok("los periodos son los de la atmósfera, el del envoltorio incluido, y ninguno de 3 s", set(re.findall(r"\.llama\.arde[^{]*\{ animation: \w+ ([\d.]+)s", t)), {"5", "2.2", "1.8"})
    _ok("el vaivén del envoltorio no es alternate ni tiene paradas parejas", ("llamaMece 5s ease-in-out infinite;" in t, re.search(r"@keyframes llamaMece \{ 0% [^}]*\} 14% ", t) is not None), (True, True))
    _ok("el cuerpo tampoco: vacila a 2,2 s con paradas desiguales, y flickerVela sigue definido como en main", ("llamaVacila 2.2s ease-in-out infinite;" in t, re.search(r"@keyframes llamaVacila \{ 0% [^}]*\} 18% ", t) is not None, "@keyframes flickerVela { 0%,100% { transform: scale(1) rotate(-2deg); }" in t), (True, True, True))


def prueba_1_los_textos():
    """1. Los textos de siempre siguen iguales; los nuevos son tres y ninguno dice audio, animación, activar, desactivar ni mute."""
    t = _plantilla()
    for texto, veces in TEXTOS.items():
        _ok(("texto", texto), len([l for l in t.split("\n") if texto in l]), veces)
    visible = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", t[t.index('id="btnSonidoVela"') - 200:t.index('id="btnSonidoVela"') + 400], flags=re.S)
    _ok("palabras técnicas", [p for p in ("audio", "animaci", "activar", "desactivar", "mute") if p in visible.lower()], [])


ANTES_DEL_PASO = "578592b"      # el commit anterior a las velas: main ya las trae desde 4317754


def prueba_2_sin_el_paso_25_es_identica_a_la_de_antes():
    """2. La cadena con SIN_VELAS=1 produce byte a byte la página anterior al paso 25 (commit 578592b; solo donde está el taller con disenio.py)."""
    disenio = _taller("disenio.py")
    if not disenio or not shutil.which("git") or not shutil.which("python3"):
        raise base.Omitida("aquí no está el taller (S/disenio.py) o falta git")
    de_antes = subprocess.run(["git", "-C", base.REPO, "show", ANTES_DEL_PASO + ":templates/perfil.html"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if de_antes.returncode:
        raise base.Omitida("este repositorio no tiene a mano el commit " + ANTES_DEL_PASO)
    salida = os.path.join(base.CARPETA, "sin_velas.html")
    hecho = subprocess.run(["python3", disenio], cwd=os.path.dirname(disenio), env=dict(os.environ, SIN_VELAS="1", SALIDA=salida),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
    assert hecho.returncode == 0, hecho.stdout[-800:]
    with open(salida, "rb") as f:
        _ok("SIN_VELAS=1 idéntica a la de antes del paso 25", f.read() == de_antes.stdout, True)
    _ok("y la del repositorio es distinta (trae las velas)", open(PLANTILLA, "rb").read() == de_antes.stdout, False)


def prueba_3_ningun_archivo_de_audio_ni_peticion_de_afuera():
    """3. No hay archivos de sonido en static; lo nuevo no pide nada a ninguna dirección; el sonido se dibuja con Web Audio."""
    sonidos = [os.path.join(r, a) for r, _, archivos in os.walk(os.path.join(base.REPO, "static")) for a in archivos if a.lower().endswith((".mp3", ".ogg", ".wav", ".m4a", ".aac", ".flac"))]
    _ok("archivos de sonido en static", sonidos, [])
    t = _plantilla()
    nuevo = t[t.index("// ──── Las velas: el encendido y el sonido ────"):t.index("</script>", t.index("window.SonidoVela = (function () {"))]
    _ok("lo nuevo no pide nada", [p for p in ("http", "fetch(", "src=", "url(", "new Audio(", "<audio") if p in nuevo], [])
    _ok("Web Audio, dibujado", ("createBufferSource" in nuevo, "createOscillator" in nuevo, "window.AudioContext || window.webkitAudioContext" in nuevo), (True, True, True))
    css = t[t.index("LAS VELAS: LA LLAMA"):t.index("</style>", t.index("LAS VELAS: LA LLAMA"))]
    _ok("el estilo nuevo tampoco", [p for p in ("url(", "http") if p in css], [])
    _ok("la llave del aparato se lee con cuidado", "localStorage.getItem(LLAVE)" in nuevo and "catch (e)" in nuevo, True)


# ==========================================
# 2. LAS RUTAS, COMO ANTES
# ==========================================
def prueba_4_las_rutas_responden_como_dice_el_contrato():
    """4. Encender la vela y dedicar una en el muro contestan lo mismo de siempre: las llaves del contrato, y la señal `una` no suma dos veces."""
    h, c = siembra("publicado", familia=False), base.cliente()
    _ok("el homenaje se ve", c.get(f"/perfil/{h.identificador}").status_code, 200)
    antes = dice(c.post(f"/api/encender_vela/{h.identificador}"), 200)
    _ok("encender: las llaves del contrato", set(antes), set(RUTAS[("POST", "/api/encender_vela/{identificador}")]["respuesta"]))
    r = dice(c.post(f"/api/encender_vela/{h.identificador}", json={"una": "velaprueba0001"}), 200)
    _ok("con señal suma una", r["velas"], antes["velas"] + 1)
    r = dice(c.post(f"/api/encender_vela/{h.identificador}", json={"una": "velaprueba0001"}), 200)
    _ok("la misma señal no suma", r["velas"], antes["velas"] + 1)
    ruta = RUTAS[("POST", "/api/velas_muro/{identificador}")]
    r = dice(c.post(f"/api/velas_muro/{h.identificador}", json=ruta["entrada"]), 200)
    _ok("dedicar: las llaves y el mensaje del contrato", (set(r), r["mensaje"]), (set(ruta["respuesta"]), ruta["respuesta"]["mensaje"]))
    _ok("el total es el del contador", r["velas_total"], antes["velas"] + 2)
    muro = dice(c.get(f"/api/velas_muro/{h.identificador}"), 200)
    _ok("el muro: velas y total", set(muro), {"velas", "total"})
    _ok("la nueva va de primera, con lo que pinta la página", (muro["velas"][0]["nombre"], muro["velas"][0]["mensaje"], {"id", "nombre", "mensaje", "horas_restantes"} <= set(muro["velas"][0])), ("Marta", "Una luz para ti.", True))
    _ok("las anónimas (duración 0) no entran al muro", muro["total"], 2)


# ==========================================
# 3. EN EL NAVEGADOR
# ==========================================
def _servidor(puerto, registro):
    """El sitio de verdad en este puerto, con la misma base de la prueba y el día de un aniversario."""
    entorno = {"DATABASE_URL": os.environ["DATABASE_URL"], "DB_SSL_REQUIRED": os.environ.get("DB_SSL_REQUIRED", "true"), "HOY_DE_PRUEBA": "2027-06-03"}
    codigo = (f"import sys; sys.path.insert(0, {base.AQUI!r}); import base, uvicorn; main = base.sitio(); "
              f"uvicorn.run(main.app, host='127.0.0.1', port={puerto}, log_level='warning')")
    return subprocess.Popen([sys.executable, "-c", codigo], env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=registro, stderr=registro)


def prueba_5_en_chromium():
    """5. Al tocar encender la ceremonia abre y a los 300 ms suena una sola vez con la llama grande; la del botón espera escondida hasta cerrar y nace entonces; con el altavoz apagado no suena; con movimiento reducido solo opacidad; si el servidor dice que no se apaga con un fundido; con 60 velas (la familia las ve todas) arden solo las que se ven."""
    lib, node = _taller("compat", "lib.js"), shutil.which("node")
    if not lib or not node:
        raise base.Omitida("aquí no está el Chromium del taller (S/compat/lib.js) o no está node")
    h = siembra("publicado", familia=False, fechas="12 de marzo de 1948 - 3 de junio de 2023")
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
            hecho = subprocess.run([node, os.path.join(base.AQUI, "velas_navegador.js"), lib, f"http://127.0.0.1:{puerto}", f"/perfil/{h.identificador}"],
                                   cwd=os.path.dirname(lib), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=240)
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
    e = r["encendido"]
    _ok("sin errores de página", (e["errores"], r["servidorNo"]["errores"], r["muro60"]["errores"]), ([], [], []))
    _ok("antes del toque: apagada, no pulsada; el contexto de audio ya nació en un rato ocioso y nada sonó", (e["antes"]["lit"], e["antes"]["pressed"], e["antes"]["audio"]["construcciones"], e["antes"]["audio"]["toca"]), (False, "false", 1, 0))
    _ok("al tocar: contador +1, encendida sin estado pulsado, la capa abierta; la llama del botón se muestra pero espera escondida (opacidad 0, sin nacer); sin calor",
        (e["al_tocar"]["contador"], e["al_tocar"]["lit"], e["al_tocar"]["pressed"], e["al_tocar"]["capa"], e["al_tocar"]["llama"] != "none", e["al_tocar"]["opacidadInline"], e["al_tocar"]["unaVez"], e["al_tocar"]["calor"]), (e["antes"]["contador"] + 1, True, None, True, True, "0", 0, "none"))
    _ok("suena una sola vez, a los 300 ms (0 a los 250), con la llama grande naciendo; el contexto ya existía: sigue siendo 1", (e["sonido"]["construcciones"], e["sonido"]["toca"], e["a250"]["toca"], e["sonido"]["tocaMs"] is not None and 280 <= e["sonido"]["tocaMs"] <= 700, e["sonido"]["llamaGrande"] >= 2), (1, 1, 0, True, True))
    _ok("al cerrar la ceremonia la llama del botón nace (dos animaciones, opacidad propia) y la capa se va", (e["al_final"]["unaVez"], e["al_final"]["opacidadInline"], e["al_final"]["capa"]), (2, "", False))
    _ok("al tocar de nuevo sigue en 1, laten las cuatro capas y el envoltorio se mece", (e["otra_vez"]["construcciones"], e["otra_vez"]["toca"], [c for c in e["otra_vez"]["capas"] if c], e["otra_vez"]["envoltorio"]),
        (1, 1, [["flicker:running"], ["llamaVacila:running"], ["llamaRespira:running"], ["llamaRespira:running"]], ["llamaMece:running"]))
    a = r["apagado"]
    _ok("con el altavoz apagado: «Sin sonido», ni contexto ni tocaEn, pero la vela sí se enciende", (a["boton"], a["pressed"], a["audio"]["construcciones"], a["audio"]["toca"], a["contador"]), ("Sin sonido", "false", 0, 0, e["antes"]["contador"] + 2))
    f = r["servidorNo"]
    _ok("si el servidor dice que no: la llama nació igual y se va con un fundido, todavía encendida mientras se apaga", (f["antes"]["lit"], f["fundido"]["lit"], f["fundido"]["llama"] != "none", f["fundido"]["unaVez"] >= 1), (False, True, True, True))
    _ok("y al final vuelve el botón: sin .lit, no pulsado, el texto y el contador de antes, sin llama ni animaciones",
        (f["final"]["lit"], f["final"]["pressed"], f["final"]["texto"], f["final"]["contador"], f["final"]["llama"], f["final"]["animaciones"]), (False, "false", "Encender una vela", f["antes"]["contador"], "none", 0))
    _ok("el no llegó antes de la chispa (300 ms): nada sonó, ni al apagar", (f["final"]["audio"]["construcciones"], f["fundido"]["audio"]["toca"], f["final"]["audio"]["toca"]), (1, 0, 0))
    m = r["reducido"]
    _ok("con movimiento reducido: la llama grande nace con una sola animación y solo opacity, sin calor, contador quieto", (m["n"], m["props"], m["calor"], m["contador"]), (1, ["opacity"], "none", 0))
    _ok("y al cerrar la del botón igual: una, solo opacity; después nada anda y el cuerpo no se transforma", (m["boton"]["n"], m["boton"]["props"], m["despues"]["andando"], m["despues"]["transform"], m["despues"]["calor"]), (1, ["opacity"], 0, "none", "none"))
    w = r["muro60"]
    _ok("60 velas pintadas y arriba de la página ninguna arde, ni la del botón", (w["arriba"]["tarjetas"], w["arriba"]["arden"], w["arriba"]["boton"]), (60, 0, 0))
    _ok("en medio del muro arden solo las que entran en pantalla (+60 px)", (w["enMedio"]["malas"], w["enMedio"]["arden"] == w["enMedio"]["enPantalla"], 0 < w["enMedio"]["arden"] < 60), (0, True, True))
    _ok("las fases se reparten entre seis", w["enMedio"]["fases"], ["0s", "-0.5s", "-1s", "-1.5s", "-2s", "-2.5s", "0s"])


def prueba_todo_lo_anterior_en_postgres():
    """Las rutas (prueba 4) contra Postgres, que es el motor del sitio publicado."""
    if not os.environ["DATABASE_URL"].startswith("postgres"):
        base.en_postgres("prueba_velas")
