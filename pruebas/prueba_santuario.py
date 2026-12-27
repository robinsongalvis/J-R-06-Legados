"""Las velas compactas y su ceremonia: la plantilla reordenada y sus marcas, la cadena sin el paso 27 igual a la galería, y en Chromium la ceremonia por etapas (clases, foco, inert, sonido a los 300 ms, saltar, cerrar, 429 y 500, doble toque, pestaña oculta, movimiento reducido), la vela propia, las dos filas y las alturas (ESPEC_SANTUARIO.md, 7)."""

import json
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
LLAMA = '<span class="llama arde" aria-hidden="true"><i class="llama-halo"></i><i class="llama-onda"></i><i class="llama-cuerpo"></i><i class="llama-nucleo"></i><i class="llama-base"></i></span>'
# Los textos nuevos, únicos («Así está bien» ya existía en el editor de la placa: 2); los de siempre con su conteo (7.3 y 6).
TEXTOS = {"Una luz que permanece en su memoria": 1, "Así está bien": 2, "Dedicarla con tu nombre": 3, "Dedicarla con tu nombre y un mensaje": 0, "personas han encendido": 2,
          "mantienen viva su luz": 1, "Tu vela ·": 1, "Encender una vela": 4, "Vela encendida": 1, "Con sonido": 1, "Sonido de la vela": 1, "velas iluminan": 0, "este memorial": 1}
ANTES_DEL_PASO = "4ca87b6"      # la galería: con SIN_SANTUARIO=1 la cadena da esa página
_cuenta = [0]


def _ok(que, a, b):
    _cuenta[0] += 1
    assert a == b, (que, a, b)


def _plantilla():
    with open(PLANTILLA, encoding="utf-8") as f:
        return f.read()


def _taller(*partes):
    carpeta = base.REPO
    while carpeta != os.path.dirname(carpeta):
        carpeta = os.path.dirname(carpeta)
        ruta = os.path.join(carpeta, "S", *partes)
        if os.path.exists(ruta):
            return ruta
    return None


def _propiedades(cuadros):
    return set(re.findall(r"(?:^|[{,\s])([a-zA-Z-]+)\s*:", cuadros)) - {"from", "to", "offset", "easing", "delay", "fill"}


# ==========================================
# 1. LA PLANTILLA
# ==========================================
def prueba_1_la_seccion_reordenada_y_la_capa():
    """1. Título y contador, la cuadrícula en grid con «otras N», el vacío compacto, el botón único con el altavoz de solo ícono al final, y la capa de la ceremonia después del calor; lo que se fue ya no está (7.1)."""
    t = _plantilla()
    s = t[t.index('<div class="velas-muro-section"'):t.index("ACTO 3 · SU HISTORIA")]
    orden = [s.index(m) for m in ('class="velas-muro-header"', 'id="velasMuroGrid"', 'id="velasMas"', 'id="velasEmpty"', 'class="candle-container"', 'id="btnEncenderVela"', 'id="btnSonidoVela"', 'class="todavia-no"')]
    _ok("el orden: cabecera, cuadrícula, otras, vacío, llamado (botón y altavoz), aviso de la familia", orden, sorted(orden))
    _ok("un solo botón de encender y ninguno de dedicar aparte", (s.count('class="btn-candle"'), s.count("btn-encender-muro")), (1, 0))
    _ok("el botón único toca, y el estado para el lector solo apagado", 'class="btn-candle" aria-pressed="false" onclick="tocarVela()"' in s, True)
    _ok("el altavoz solo ícono, con el texto para lectores", '<i class="fas fa-volume-up" aria-hidden="true"></i><span class="solo-lectores">Con sonido</span></button>' in s, True)
    _ok("el contador habla de personas", 'id="palabrasVelas">{% if velas == 1 %}persona ha encendido{% else %}personas han encendido{% endif %}</span> una vela' in s, True)
    _ok("el vacío sin el glifo grande", 'style="font-size:var(--ico-3); color:var(--accent); opacity:0.4;' in s, False)
    _ok("la capa, después del calor, con su papel y su nombre", '<div id="calorVela" aria-hidden="true"></div>\n    <div id="santuarioVela" class="santuario apagada callada sin-opciones" role="dialog" aria-modal="true" aria-labelledby="santuarioTexto" tabindex="-1">' in t, True)
    _ok("la misma llama en el botón, el aniversario (2) y la ceremonia", t.count(LLAMA), 4)
    for marca in ('Una luz que permanece en su memoria</p>', 'onclick="Santuario.dedicar()"', 'onclick="Santuario.cierra()">Así está bien</button>', 'class="santuario-chispa"></i><i class="santuario-chispa"></i><i class="santuario-chispa"></i><i class="santuario-chispa"></i>',
                  "grid-template-columns: repeat(var(--por-fila), minmax(0, 1fr))", "@media (min-width: 600px) { .velas-muro-grid { --por-fila: 4; } }", ".vela-card.mia { border-color: rgba(var(--acento-rgb), var(--tinte-pleno)); }",
                  ".velas-mas { margin: var(--esp-3) 0 0;", "#btnEncenderVela.lit { cursor: pointer; }", ".btn-sonido-vela { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px;",
                  ".candle-container { margin: var(--esp-3) auto 0; display: flex; flex-direction: row;", ".candle-count-text { margin-top: var(--esp-2); font-size: var(--txt-3); font-weight: 600; color: var(--accent-text); }",
                  ".velas-empty { text-align: center; padding: var(--esp-2) 0;", ".santuario { position: fixed; top: 0; right: 0; bottom: 0; left: 0; z-index: 11800;", "visibility: hidden; opacity: 0; pointer-events: none; transition: opacity var(--mov-base) var(--curva), visibility var(--mov-base) var(--curva); }",
                  "function tocarVela()", "Santuario.enciende(btnVela)", "Santuario.interrumpe();", "Santuario.incorpora(primera.closest('.vela-card'))", "Santuario.recuerdaMia(nombre, duracion); cargarVelasMuro(true);", "Santuario.sobran(data.velas.length - velas.length)",
                  "const velas = Santuario.ordena(data.velas);", "'vela_muro_' + ID_PERFIL", "(v.mia ? 'Tu vela · ' : '')", "btnVela.removeAttribute('aria-pressed')", "'persona ha encendido' : 'personas han encendido'", "window.Santuario = (function () {",
                  "document.addEventListener('visibilitychange', () => { if (abierta && document.hidden) salta(); });", "matchMedia('(min-width: 600px)')"):
        _ok(("trae", marca), marca in t, True)
    for sobra in ("flex: 0 0 calc((100% - 12px", "@media (min-width: 400px) { .velas-muro-grid", 'onclick="encenderVela()"', "btnVela.setAttribute('aria-pressed', 'true')", "vela ilumina{% else %}", "'velas iluminan'", "homenaje{% else %}memorial{% endif %}\n", "backdrop-filter: blur(8px); visibility: hidden; opacity: 0; pointer-events: none; transition: opacity var(--mov-base)"):
        _ok(("ya no trae", sobra), sobra in t, False)


def prueba_1_los_textos_y_solo_transform_y_opacity():
    """1. Los textos nuevos una vez y los de siempre con su conteo; en santuario.js todo element.animate mueve solo transform y opacity, sin fill salvo backwards; en la hoja nueva nada de filter, sombra, will-change ni literales de tiempo."""
    t = _plantilla()
    for texto, veces in TEXTOS.items():
        _ok(("texto", texto), len([l for l in t.split("\n") if texto in l]), veces)
    js = t[t.index("window.Santuario = (function () {"):t.index("</script>", t.index("window.Santuario = (function () {"))]
    llamadas = re.findall(r"A\((?:escena|luz|chispa|texto|opciones|tarjeta), (\[.*?\]), ", js)
    _ok("nueve animate: escena, luz, chispas, texto y opciones (normal y reducido), tarjeta (normal y reducido); la llama nace con nacerLlama", len(llamadas), 9)
    for cuadros in llamadas:
        _ok(("animate", cuadros[:60]), _propiedades(cuadros) <= {"transform", "opacity"}, True)
    _ok("fill solo backwards, donde hay delay", set(re.findall(r"fill: '(\w+)'", js)), {"backwards"})
    css = t[t.index("LA CEREMONIA DE LA VELA Y EL MURO COMPACTO"):t.index("</style>", t.index("LA CEREMONIA DE LA VELA Y EL MURO COMPACTO"))]
    _ok("ningún filter, sombra ni will-change en la hoja nueva", bool(re.search(r"(filter|box-shadow|text-shadow|will-change)", css)), False)
    _ok("ningún literal de tiempo ni curva nueva en la hoja nueva", re.findall(r"(?:transition|animation)\s*:\s*[^;]*?(\d+(?:\.\d+)?m?s)", css), [])
    _ok("nada pide a la red", [p for p in ("http", "fetch(", "url(", "src=") if p in js or p in css], [])
    visible = re.sub(r"<[^>]+>", " ", t[t.index('id="santuarioVela"'):t.index("</div>\n    </div>", t.index('id="santuarioVela"'))])
    _ok("palabras técnicas en la capa", [p for p in ("audio", "animaci", "activar", "desactivar", "mute", "memorial", "perfil") if p in visible.lower()], [])


def prueba_2_sin_el_paso_27_es_identica_a_la_galeria():
    """2. La cadena con SIN_SANTUARIO=1 produce byte a byte la página de la galería (commit 4ca87b6; solo donde está el taller con disenio.py); la nueva pesa menos de 16.000 bytes más."""
    disenio = _taller("disenio.py")
    if not disenio or not shutil.which("git") or not shutil.which("python3"):
        raise base.Omitida("aquí no está el taller (S/disenio.py) o falta git")
    de_antes = subprocess.run(["git", "-C", base.REPO, "show", ANTES_DEL_PASO + ":templates/perfil.html"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if de_antes.returncode:
        raise base.Omitida("este repositorio no tiene a mano el commit " + ANTES_DEL_PASO)
    salida = os.path.join(base.CARPETA, "sin_santuario.html")
    hecho = subprocess.run(["python3", disenio], cwd=os.path.dirname(disenio), env=dict(os.environ, SIN_SANTUARIO="1", SALIDA=salida),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
    assert hecho.returncode == 0, hecho.stdout[-800:]
    with open(salida, "rb") as f:
        _ok("SIN_SANTUARIO=1 idéntica a la galería", f.read() == de_antes.stdout, True)
    nueva = open(PLANTILLA, "rb").read()
    _ok("y la del repositorio es distinta (trae la ceremonia)", nueva == de_antes.stdout, False)
    _ok("pesa menos de 16.000 bytes más que la galería", len(nueva) - len(de_antes.stdout) < 16000, True)


# ==========================================
# 2. EN EL NAVEGADOR
# ==========================================
def _servidor(puerto, registro):
    entorno = {"DATABASE_URL": os.environ["DATABASE_URL"], "DB_SSL_REQUIRED": os.environ.get("DB_SSL_REQUIRED", "true"), "HOY_DE_PRUEBA": "2027-06-03"}
    codigo = (f"import sys; sys.path.insert(0, {base.AQUI!r}); import base, uvicorn; main = base.sitio(); "
              f"uvicorn.run(main.app, host='127.0.0.1', port={puerto}, log_level='warning')")
    return subprocess.Popen([sys.executable, "-c", codigo], env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=registro, stderr=registro)


def _en_chromium():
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
            hecho = subprocess.run([node, os.path.join(base.AQUI, "santuario_navegador.js"), lib, f"http://127.0.0.1:{puerto}", f"/perfil/{h.identificador}"],
                                   cwd=os.path.dirname(lib), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=400)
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
    return r


_resultado = []


def _r():
    if not _resultado:
        _resultado.append(_en_chromium())
    return _resultado[0]


def prueba_5_la_ceremonia_por_etapas():
    """5. Con la CPU frenada 4x: a 50 ms la capa abierta, tapada, con el foco y el fondo inerte, el botón ya dice «Dedicarla con tu nombre» y el contador subió; chispa, sonido y vibración a los 300; luz a 600; cuatro partículas; mensaje a 1.100; opciones a 1.700; a 3.000 nada en camino (la última partícula acaba a 2.740 y los relojes frenados llegan tarde); ≥ 45 cuadros por segundo y ningún layout entre los 100 ms y el final; el toque fuera cierra y la llama del botón nace."""
    r = _r()
    c, t = r["ceremonia"], r["ceremonia"]["linea"]
    _ok("sin errores de página", (c["errores"], r["rendimiento"]["errores"]), ([], []))
    a = c["antes"]
    _ok("antes: apagada, no pulsada, «Encender una vela», capa escondida", (a["lit"], a["pressed"], a["textoBoton"], a["show"], a["llamaGrandeOp"]), (False, "false", "Encender una vela", False, "0"))
    m = t["50"]
    _ok("a 50 ms: capa abierta con las tres etapas, foco en ella, fondo inerte, llama grande a 0, una animación (la escena)", (m["show"], m["apagada"], m["callada"], m["sinOpciones"], m["foco"], m["inert"], m["llamaGrandeOp"], m["capa"]), (True, True, True, True, "capa", True, "0", 1))
    _ok("a 50 ms: el botón encendido sin estado pulsado y con «Dedicarla con tu nombre», contador +1, su llama escondida, nada sonó", (m["lit"], m["pressed"], m["textoBoton"], m["contador"], m["llamaBotonOp"], m["toca"], m["vibra"]), (True, None, "Dedicarla con tu nombre", a["contador"] + 1, "0", 0, 0))
    _ok("a 250 ms todavía nada suena", t["250"]["toca"], 0)
    m = t["350"]
    _ok("a 350 ms: la chispa (sin .apagada, la llama grande nace con dos animaciones), un sonido y una vibración", (m["apagada"], m["llamaGrande"] >= 2, m["toca"], m["vibra"]), (False, True, 1, 1))
    _ok("a 700 ms la luz se expande", t["700"]["luz"], 1)
    _ok("a 950 ms las cuatro partículas van en camino", t["950"]["chispas"], 4)
    _ok("a 1.200 ms el mensaje entra", (t["1200"]["callada"], t["1200"]["texto"]), (False, 1))
    _ok("a 1.800 ms las opciones entran y reciben toques", (t["1800"]["sinOpciones"], t["1800"]["opciones"], t["1800"]["opcionesPE"]), (False, 1, "auto"))
    _ok("a 3.000 ms nada se mueve y la capa sigue abierta esperando", (t["3000"]["capa"], t["3000"]["show"], t["3000"]["toca"]), (0, True, 1))
    p = r["rendimiento"]
    _ok("≥ 45 cuadros por segundo con la CPU 4x más lenta", p["fps"] >= 45, True), p
    _ok("layout: ≤ 4 en el toque, 0 durante la ceremonia", (p["layoutToque"] <= 4, p["layoutCeremonia"]), (True, 0)), p
    m = c["cerrando"]
    _ok("al tocar fuera: se va, el foco vuelve al botón, el fondo despierta, la llama del botón nace y el contador hace su gesto", (m["show"], m["foco"], m["inert"], m["llamaBoton"] >= 1, m["llamaBotonOp"], m["contadorAnim"]), (False, "btnEncenderVela", False, True, "", 1))
    m = c["cerrada"]
    _ok("a los 300 ms las tres etapas están de vuelta para la próxima", (m["apagada"], m["callada"], m["sinOpciones"], m["show"]), (True, True, True, False))


def prueba_6_saltar_y_cerrar():
    """6. Un toque en la capa a los 400 ms deja el cuadro final (sin etapas, nada en camino, mensaje y opciones puestos; ya sonó); a los 150 ms no hay chispa (ni sonido ni vibración); Escape salta y, ya lista, cierra."""
    r = _r()["salta"]
    _ok("sin errores", r["errores"], [])
    m = r["saltada"]
    _ok("saltada a 400: sin etapas, nada de una vez, un sonido", (m["apagada"], m["callada"], m["sinOpciones"], m["capa"], m["toca"], m["show"]), (False, False, False, 0, 1, True))
    _ok("y el siguiente toque fuera cierra", (r["cerradaTrasSalto"]["show"], r["cerradaTrasSalto"]["foco"]), (False, "btnEncenderVela"))
    m = r["saltoTemprano"]
    _ok("saltada a 150: ni sonido ni vibración, llama visible", (m["toca"], m["vibra"], m["apagada"], m["llamaGrandeOp"]), (0, 0, False, "1"))
    _ok("Escape a 400 salta igual", (r["escape"]["sinOpciones"], r["escape"]["capa"], r["escape"]["show"]), (False, 0, True))
    _ok("Escape después cierra", (r["escapeCierra"]["show"], r["escapeCierra"]["inert"]), (False, False))


def prueba_7_ya_encendida_abre_la_ventana():
    """7. Con la llave puesta al cargar: botón encendido, «Dedicarla con tu nombre», sin estado pulsado, cursor de mano; el toque abre la ventana del muro y no la capa."""
    r = _r()["yaEncendida"]
    _ok("sin errores", r["errores"], [])
    e = r["encendida"]
    _ok("ya encendida al cargar", (e["lit"], e["textoBoton"], e["pressed"], e["cursor"]), (True, "Dedicarla con tu nombre", None, "pointer"))
    _ok("el toque abre la ventana, no la capa", (r["abierta"]["modal"], r["abierta"]["show"]), (True, False))


def prueba_8_dedicar_la_vela_propia_y_las_dos_filas():
    """8. «Dedicarla con tu nombre» cierra la capa y abre la ventana; al sí del servidor la nueva tarjeta es la propia (.mia, «Tu vela ·», su id en el aparato), entra con transición, su llama nace, calor y sonido; con 7 vigentes la visita ve 6 y «Y otra persona…», con 24 ve 6 y «Y otras 18…»; la familia ve las 24 sin «otras»."""
    r = _r()["dedicar"]
    _ok("sin errores", r["errores"], [])
    _ok("dedicar: la capa se cierra y la ventana abre", (r["trasDedicar"]["show"], r["trasDedicar"]["modal"]), (False, True))
    m = r["mia"]
    _ok("la primera tarjeta es la propia", (m["mia"], m["nombre"], m["tiempo"].startswith("Tu vela · "), m["modal"]), (True, "Prueba Santuario", True, False))
    _ok("su id quedó en el aparato y es el de la más nueva del servidor", (m["llave"], r["muro"]["nombre"]), (r["muro"]["primera"], "Prueba Santuario"))
    _ok("entra con transición, su llama nace, calor y un sonido más", (m["tarjeta"] >= 1, m["llama"] >= 2, m["calor"], m["toca"]), (True, True, "block", m["tocaAntes"] + 1))
    _ok("un solo encendido y una sola dedicatoria", sorted(r["posts"]), ["encender_vela", "velas_muro"])
    s = r["siete"]
    _ok("con 7: 6 tarjetas en 2 filas de 3 y «otra persona»", (s["tarjetas"], s["filas"], s["columnas"], s["mas"]), (6, 2, 3, "Y otra persona mantiene viva su luz."))
    v = r["veinticuatro"]
    _ok("con 24: 6 tarjetas y «otras 18»", (v["tarjetas"], v["filas"], v["mas"]), (6, 2, "Y otras 18 personas mantienen viva su luz."))
    f = r["familia"]
    _ok("la familia ve las 24 en 8 filas, sin «otras»", (f["tarjetas"], f["filas"], f["mas"]), (24, 8, ""))


def prueba_9_el_servidor_dice_que_no():
    """9. 429: en cuanto el botón vuelve (antes de 1,5 s) la capa cerrada, el aviso puesto, el botón de vuelta sin .lit y no pulsado, contador y llave como antes, sin animaciones en su llama, fondo despierto; 500: la ceremonia llega a lista y al caer los reintentos pasa lo mismo."""
    r = _r()["servidorNo"]
    _ok("sin errores", r["errores"], [])
    a, m = r["antes429"], r["tras429"]
    _ok("429: capa cerrada, aviso, botón de vuelta, contador y llave de antes, fondo despierto, nada suena", (m["show"], m["aviso"].startswith("No se pudo encender la vela"), m["lit"], m["pressed"], m["textoBoton"], m["contador"], m["llave"], m["llamaBoton"], m["inert"], m["toca"]),
        (False, True, False, "false", "Encender una vela", a["contador"], None, 0, False, 0))
    _ok("429: el botón volvió antes de 1,5 s (el no cae a ~200 ms y el fundido dura 400)", m["t"] <= 1500, True), m["t"]
    _ok("500: a 1,8 s la ceremonia está lista y espera", (r["lista500"]["show"], r["lista500"]["sinOpciones"], r["lista500"]["toca"]), (True, False, 1))
    _ok("500: al caer los reintentos la capa se va y el botón vuelve", (r["cae500"]["show"], r["cae500"]["aviso"].startswith("No se pudo encender la vela"), r["tras500"]["lit"], r["tras500"]["pressed"], r["tras500"]["contador"], r["tras500"]["inert"]), (False, True, False, "false", r["antes500"]["contador"], False))


def prueba_10_doble_toque_y_pestana_oculta():
    """10. Dos toques a 80 ms: un solo POST, la capa abierta y la ventana cerrada; el segundo toque salta la ceremonia antes de la chispa, así que nada suena (7.6); la pestaña oculta a los 500 ms salta al cuadro final y pausa lo que late."""
    r = _r()["doble"]
    _ok("sin errores", r["errores"], [])
    d = r["doble"]
    _ok("doble toque: 1 POST, capa abierta, ventana cerrada, saltada antes de la chispa: sin sonido", (d["posts"], d["show"], d["modal"], d["toca"], d["sinOpciones"]), (1, True, False, 0, False))
    o = r["oculta"]
    _ok("pestaña oculta: cuadro final, nada en camino, sin-foco", (o["apagada"], o["callada"], o["sinOpciones"], o["capa"], o["sinFoco"], o["show"]), (False, False, False, 0, True, True))


def prueba_11_movimiento_reducido():
    """11. Con movimiento reducido la capa acumula como mucho 3 animaciones (llama, texto, opciones), todas solo de opacidad; sin luz ni partículas; lista a 1,6 s; la tarjeta entra solo con opacidad."""
    r = _r()["reducido"]
    _ok("sin errores", r["errores"], [])
    _ok("≤ 3 animaciones, solo opacidad, sin luz ni partículas, lista a 1,6 s", (r["n"] <= 3, r["props"], r["luz"], r["chispas"], r["lista"]), (True, ["opacity"], 0, 0, True))
    _ok("la tarjeta entra solo con opacidad", r["incorpora"], ["opacity"])


def prueba_4_las_alturas():
    """4. En 390: la sección mide ≤ 575 px con 7 y con 24 velas y ≤ 290 con 0; 3 columnas y 2 filas para la visita; botón de 48 y altavoz de 44 × 44 en la misma fila; vacío ≤ 60. En 1024: 4 columnas, 8 tarjetas y «otras 16»."""
    r = _r()["alturas"]
    _ok("sin errores", (r["errores_390"], r["errores_1024"]), ([], []))
    a = r["390_7"]
    _ok("390 con 7: ≤ 575, 3 columnas, 2 filas, 6 tarjetas, «otra persona»", (a["seccion"]["alto"] <= 575, a["columnas"], a["filas"], a["tarjetas"], a["mas"]), (True, 3, 2, 6, "Y otra persona mantiene viva su luz.")), a["seccion"]
    _ok("390 con 24: ≤ 575 y «otras 18»", (r["390_24"]["seccion"]["alto"] <= 575, r["390_24"]["mas"]), (True, "Y otras 18 personas mantienen viva su luz.")), r["390_24"]["seccion"]
    z = r["390_0"]
    _ok("390 con 0: ≤ 290, el vacío visible y ≤ 60", (z["seccion"]["alto"] <= 290, z["vacioVisible"], z["vacio"]["alto"] <= 60, z["mas"]), (True, True, True, "")), z
    _ok("botón de 48 y altavoz 44 × 44 en la misma fila", (round(a["boton"]["alto"]), round(a["altavoz"]["alto"]), round(a["altavoz"]["ancho"]), abs((a["boton"]["top"] + a["boton"]["alto"] / 2) - (a["altavoz"]["top"] + a["altavoz"]["alto"] / 2)) < 1), (48, 44, 44, True))
    _ok("aires: título → contador 10, contador → cuadrícula 15, «otras» → botón 15", (round(a["contador"]["top"] - a["titulo"]["top"] - a["titulo"]["alto"]), round(a["cuadricula"]["top"] - a["contador"]["top"] - a["contador"]["alto"]), round(a["boton"]["top"] - a["masCaja"]["top"] - a["masCaja"]["alto"])), (10, 15, 15))
    g = r["1024_24"]
    _ok("1024 con 24: 4 columnas, 8 tarjetas, «otras 16»", (g["columnas"], g["tarjetas"], g["filas"], g["mas"]), (4, 8, 2, "Y otras 16 personas mantienen viva su luz."))
