"""Lo que reciben la portada, la página de un homenaje, /familia y /privacidad, y los enlaces que se entregan."""
import datetime
import glob
import html
import io
import json
import os
import re
from urllib.parse import parse_qs, urlsplit

import base
import peticiones as p
from PIL import Image

from base import siembra
from peticiones import con_clave, con_llave, dice, en_el_panel, extrano, limpia_frenos

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
OTRA = "https://recuerdos.example"
EN_PAUSA = datetime.date(2020, 1, 1)
HACE_40_DIAS = datetime.datetime.utcnow() - datetime.timedelta(days=40)
RESPONSABLE = dict(contacto_nombre="Eulalia Quintero", contacto_telefono="311 987 6543",
                   autorizacion_por="Eulalia Quintero, 311 987 6543")
AL_VENCER = ("Es por un año. Si después no se renueva, queda en pausa: solo lo ve la familia. "
             "No se borra nada, y al renovarlo se abre otra vez con el mismo código.")
PLANES = [
    {"plan": "basico", "nombre": "Básico", "precio": 50000, "precio_texto": "$50.000", "meses": 12, "precio_largo": "$50.000 al año",
     "al_vencer": AL_VENCER, "fotos": 30, "portadas": 1, "incluye": [], "incluye_claves": [], "incluye_largo": []},
    {"plan": "premium", "nombre": "Premium", "precio": 90000, "precio_texto": "$90.000", "meses": 12, "precio_largo": "$90.000 al año",
     "al_vencer": AL_VENCER, "fotos": 150, "portadas": 4, "no_incluye": []},
]


def _abre(cliente, url, dato):
    r = cliente.get(url)
    dice(r, 200)
    json.dumps(r.context[dato], ensure_ascii=False)
    return r.context[dato]


def _mensaje(enlace):
    """El mensaje tal como lo va a ver la persona en WhatsApp."""
    partes = urlsplit(enlace)
    assert (partes.scheme, partes.netloc, partes.path, partes.fragment) == ("https", "wa.me", "/573203574674", ""), enlace
    entero = parse_qs(partes.query, strict_parsing=True)
    assert list(entero) == ["text"] and len(entero["text"]) == 1, enlace
    empieza = "Hola, Legados Angels. "
    assert entero["text"][0].startswith(empieza), enlace
    return entero["text"][0][len(empieza):]


# ==========================================
# LO QUE RECIBE CADA PÁGINA
# ==========================================
def prueba_5_la_portada():
    """5.1. La portada y /crear reciben lo mismo; cambia `abrir`. La guía vista y los homenajes del aparato, también."""
    m = base.sitio()
    limpia_frenos()
    c = base.cliente()
    legados = _abre(c, "/", "legados")
    assert legados["misHomenajes"] == [] and legados["guiaVista"] is False and legados["abrir"] == "", legados
    assert legados["creacionAbierta"] is True and legados["diasParaPagar"] == 15
    assert legados["textoPrecio"] == "Se paga cada año."
    assert legados["textoVencer"] == AL_VENCER.replace("Es por un año.", "Los dos planes son por un año.").replace("queda en", "el homenaje queda en")
    # Las cosas que trae cada uno las mira prueba_planes; aquí, que van en el que son.
    assert [{k: v for k, v in x.items() if "incluye" not in k or not v} for x in legados["planes"]] == PLANES, legados["planes"]
    assert legados["planes"][0]["no_incluye"] == legados["planes"][1]["incluye"] != []
    assert (legados["topes"]["fotos"], legados["topes"]["portadas"]) == (30, 1)
    assert _abre(c, "/crear?h=loquesea", "legados") == dict(legados, abrir="crear")

    dice(c.post("/api/guia_vista"), 200)
    assert _abre(c, "/", "legados")["guiaVista"] is True

    cual = dice(p.empieza(c), 201)["identificador"]
    suyo, = _abre(c, "/", "legados")["misHomenajes"]
    assert (suyo["identificador"], suyo["estado"], suyo["permiso"]) == (cual, "borrador", "llave"), suyo
    assert _abre(c, "/familia", "familia")["misHomenajes"] == [suyo]
    assert "no-store" in c.get("/").headers["cache-control"], "lo de una familia no se queda guardado en el camino"
    assert _abre(extrano(), "/", "legados")["misHomenajes"] == []
    with base.cambia(m, CREAR_ABIERTO=False):
        assert _abre(c, "/", "legados")["creacionAbierta"] is False


def prueba_5_la_vista_previa_del_enlace():
    """5. Lo que muestra WhatsApp al pegar el enlace: nombre, texto y una imagen liviana que mide lo que dice."""
    c = base.cliente()
    for url in ("/", "/crear"):
        texto = dice(c.get(url), 200)
        dichas = dict(re.findall(r'<meta (?:property|name)="((?:og|twitter):[^"]+)" content="([^"]*)">', texto[:8000]))
        assert dichas["og:title"].startswith("Legados Angels") and len(dichas["og:description"]) > 40, dichas
        imagen = dichas["og:image"]
        assert imagen == dichas["og:image:secure_url"] == dichas["twitter:image"] and imagen.startswith("https://"), dichas
        r = c.get(urlsplit(imagen).path)
        assert (r.status_code, r.headers["content-type"], len(r.content) < 200_000) == (200, "image/jpeg", True), len(r.content)
        assert Image.open(io.BytesIO(r.content)).size == (int(dichas["og:image:width"]), int(dichas["og:image:height"])), dichas


def prueba_la_portada_dice_cuando_se_entrega_el_codigo():
    """Con precios, el código se ofrece diciendo cuándo se entrega; sin precios no se habla de pagar ni sale «Cuánto cuesta»."""
    entrega, precio, voces = "Te lo entregamos cuando se reciba el pago.", "Crear.precio(this)", "Viene en el plan Premium."
    m = base.sitio()
    limpia_frenos()
    texto = html.unescape(dice(extrano().get("/"), 200))
    assert texto.count(entrega) == 1 and texto.count(voces) == 1
    assert texto.count(precio) == 2, "en la bienvenida, que tapa la portada, y en la portada"
    with base.cambia(m.planes, para_elegir=lambda *_: []):
        texto = html.unescape(dice(extrano().get("/"), 200))
    assert entrega not in texto and precio not in texto and "Viene en el plan" not in texto
    assert "Se imprime desde el homenaje, cuando ya esté publicado." in texto


def prueba_5_los_datos_no_se_salen_del_guion():
    """5. Un nombre con etiquetas entra con tojson: no puede cerrar el guion ni escribir en la página."""
    m = base.sitio()
    malo = "</script><script>alert('hola')</script><!-- \" & '  "
    h = siembra("publicado", nombre=malo, nombre_corto=malo)
    c = con_llave(h)
    familia = dice(c.get("/familia"), 200)
    legados = _abre(c, "/", "legados")
    pedazo = m.templates.env.get_template("crear.html").render(legados=legados)     # index.html lo incluye
    for texto, nombre in ((familia, "FAMILIA"), (pedazo, "LEGADOS")):
        assert "<script>alert(" not in texto, nombre
        escrito = re.search(r"%s\s*=\s*(\{.*?\});?\s*$" % nombre, texto, re.M)
        leido = json.loads(escrito.group(1))
        assert leido["misHomenajes"][0]["nombre"] == malo, leido["misHomenajes"]
    assert "?v=" in pedazo and "?v='" not in pedazo, "cada archivo con su versión"


def prueba_33_quien_ve_el_pago():
    """33. Con la llave y en el panel, el objeto. Con la clave y sin permiso, null."""
    base.sitio()
    limpia_frenos()
    h = siembra("publicado", codigo_qr="k7m3xw", **p.CON_CLAVE)
    url = f"/perfil/{h.identificador}"
    for quien, permiso in ((con_llave(h), "llave"), (en_el_panel(), "dueno"), (con_clave(), "pin"), (extrano(), "")):
        homenaje = _abre(quien, url, "homenaje")
        assert homenaje["permiso"] == permiso
        if permiso in ("llave", "dueno"):
            assert set(homenaje["pago"]) == {"estado", "plan_nombre", "valor_texto", "precio_largo", "hasta", "pagado_hasta", "pagado_texto",
                                             "vencido", "al_vencer", "subir", "whatsapp", "renovar", "trae"}, homenaje["pago"]
            assert (homenaje["pago"]["estado"], homenaje["pago"]["valor_texto"]) == ("pendiente", "$50.000")
        else:
            assert homenaje["pago"] is None, homenaje["pago"]
        assert bool(homenaje["planes"]) is (permiso == "llave"), "los planes se ofrecen a quien puede escoger"
        if permiso:
            assert dice(quien.get(f"/api/homenajes/{h.identificador}"), 200)["pago"] == homenaje["pago"]
    dice(extrano().get(f"/api/homenajes/{h.identificador}"), 403, p.SIN_PERMISO)


# ==========================================
# LA PERSONA RESPONSABLE
# ==========================================
def prueba_77_la_persona_responsable_no_sale():
    """77. Su nombre y su teléfono, en todo lo que contesta el sitio a un extraño y a quien entró con la clave."""
    base.sitio()

    def dice_quien_es(texto):
        solo = re.sub(r"[ .\-]|%20|\\u00a0", "", texto)
        return "eulalia" in texto.lower() or "quintero" in texto.lower() or "9876543" in solo

    rutas = p.con_parametro() + [("GET", u) for u in ("/", "/crear", "/familia", "/privacidad")]
    miradas = 0
    for papel in (extrano, con_clave):
        for estado in ("publicado", "guardado", "borrador", "retirado"):
            for metodo, direccion in rutas:
                limpia_frenos()
                h = siembra(estado, plan="premium", **dict(p.CON_CLAVE, **RESPONSABLE))
                r = p.pide(papel(h), metodo, direccion, dict(p.numeros(h)))
                texto = r.content.decode("utf-8", "replace") + str(r.headers)
                assert not dice_quien_es(texto), (papel.__name__, estado, metodo, direccion, r.status_code)
                miradas += 1
    # Con el enlace y con la clave recordada en este celular, que es donde sale la lista de sus homenajes.
    limpia_frenos()
    m = base.sitio()
    h = siembra("publicado", pin_hash=m.hashear_pin("clavel1948"), pin_familia="", **RESPONSABLE)
    r = extrano().post("/api/familia/mirar", json={"llave": h.llave})
    dice(r, 200)
    assert not dice_quien_es(r.text + str(r.headers)), r.text
    c = base.cliente()
    for ruta, cuerpo in ((f"/api/verificar_pin/{h.identificador}", {"pin": "Clavel 1948"}), (f"/api/familia/recordar/{h.identificador}", {"mio": True})):
        r = c.post(ruta, json=cuerpo)
        dice(r, 200)
        assert not dice_quien_es(r.text + str(r.headers)), r.text
    assert c.cookies.get(f"pase_{h.id}")
    for direccion in ("/", "/familia"):
        r = c.get(direccion)
        dice(r, 200)
        suyos = r.context["legados" if direccion == "/" else "familia"]["misHomenajes"]
        assert [x["identificador"] for x in suyos] == [h.identificador], suyos       # sí lo está mostrando
        assert not dice_quien_es(r.text + json.dumps(suyos, ensure_ascii=False)), direccion
    for direccion in (f"/perfil/{h.identificador}", f"/api/homenajes/{h.identificador}"):
        assert not dice_quien_es(c.get(direccion).text), direccion

    suyo = dice(con_llave(h).get(f"/api/homenajes/{h.identificador}"), 200)
    assert (suyo["contacto_nombre"], suyo["contacto_telefono"]) == ("Eulalia Quintero", "311 987 6543")
    ficha, = [f for f in dice(en_el_panel().get("/api/admin/estadisticas"), 200)["perfiles"] if f["identificador"] == h.identificador]
    assert (ficha["contacto_nombre"], ficha["contacto_telefono"], ficha["autorizacion_por"]) == tuple(RESPONSABLE.values())
    assert miradas == 8 * len(rutas) > 400


# ==========================================
# LOS ENLACES
# ==========================================
def _del_sitio(*patrones):
    return [r for patron in patrones for r in glob.glob(os.path.join(base.REPO, patron), recursive=True) if os.path.isfile(r)]


def _donde_dice(que, *patrones):
    """[(archivo, renglón)] donde está escrito."""
    hallados = []
    for ruta in _del_sitio(*patrones):
        with open(ruta, encoding="utf-8", errors="ignore") as f:
            hallados += [(os.path.relpath(ruta, base.REPO), n) for n, renglon in enumerate(f, 1) if que in renglon]
    return hallados


def _con_otra_url_publica(funcion):
    """La dirección se lee al arrancar: por eso va en otro proceso."""
    base.sitio()
    hecho = base.en_otro_proceso(f"import prueba_paginas as t; base._cuenta[0] = 7000; t.{funcion}(); print('LISTO')",
                                 URL_PUBLICA=OTRA + "/")
    assert hecho.returncode == 0 and "LISTO" in hecho.stdout, hecho.stderr[-3000:]


def prueba_71_todo_enlace_sale_de_la_variable():
    """71. Con otra URL_PUBLICA: compartir, enlace privado, QR, avisos, panel y vista previa llevan esa."""
    _con_otra_url_publica("_con_otra_direccion")


def prueba_71_la_pagina_no_dice_otra_direccion():
    """71. En la página del homenaje no queda escrita la dirección con que se abrió."""
    _con_otra_url_publica("_la_pagina_con_otra_direccion")


def _sin_ajenas(de_donde, texto):
    for ajena in ("onrender", "testserver", "http://recuerdos"):
        assert ajena not in texto, (de_donde, ajena, texto[max(0, texto.find(ajena) - 80):][:160])


def _la_pagina_con_otra_direccion():
    for familia in (True, False):
        h = siembra("publicado", familia=familia)
        _sin_ajenas("perfil", dice(extrano().get(f"/perfil/{h.identificador}"), 200))


def _con_otra_direccion():
    base.sitio()
    limpia_frenos()
    c, panel, entregado = base.cliente(), en_el_panel(), []

    def pide(cliente, metodo, url, codigo=200, **mas):
        r = cliente.request(metodo, url, **mas)
        dice(r, codigo)
        entregado.append((url, r.text + str(r.headers)))
        return r

    with base.anota_avisos() as avisos:
        cual = dice(p.empieza(c), 201)["identificador"]
        listo = dice(p.publica(c, cual), 200)
        cual = listo["identificador"]
        entregado.append(("publicar", json.dumps(listo)))
        pagina = f"{OTRA}/perfil/{cual}"
        codigo = p.el_de(cual).codigo_qr
        assert (listo["enlace_visitas"], listo["direccion_qr"]) == (pagina, ""), "sin pagar no hay código"
        dice(panel.put(f"/api/admin/gestion/{cual}", json=dict(contacto_nombre="Marta Díaz", contacto_telefono="300 123 4567",
                                                               estado_pago="pagado")), 200)
        dice(extrano().post(f"/api/reportar/{cual}", json={"motivo": "burla", "texto": "", "telefono": ""}), 200)
    assert len(avisos) == 2 and all(pagina in texto.split("\n") for _, texto in avisos), avisos
    entregado += avisos

    enlace = pide(c, "GET", f"/api/homenajes/{cual}/enlace").json()["enlace"]
    assert re.fullmatch(re.escape(OTRA) + r"/familia#[0-9a-f]{32}", enlace), enlace
    assert pide(c, "POST", f"/api/homenajes/{cual}/enlace").json()["enlace"].startswith(f"{OTRA}/familia#")
    assert pide(panel, "POST", f"/api/admin/enlace/{cual}").json()["enlace"].startswith(f"{OTRA}/familia#")

    suyo = pide(panel, "GET", f"/api/homenajes/{cual}").json()
    r = extrano().get(f"/perfil/{cual}")
    for datos in (suyo, r.context["homenaje"]):
        assert (datos["enlace_visitas"], datos["direccion_qr"]) == (pagina, f"{OTRA}/q/{codigo}"), datos
    assert r.context["og_url"] == pagina and r.context["og_imagen"].startswith(OTRA + "/static/"), r.context["og_imagen"]
    assert f'content="{pagina}"' in r.text
    for url in ("/api/admin/estadisticas", "/api/admin/reportes", "/api/admin/moderacion", "/admin/"):
        pide(panel, "GET", url)
    for url in ("/familia", "/privacidad", f"/api/arbol/{cual}"):
        pide(extrano(), "GET", url)
    assert extrano().get("/").context["sitio"] == OTRA, "para la vista previa de la portada"
    for de_donde, texto in entregado:
        _sin_ajenas(de_donde, texto)


def prueba_71_la_direccion_esta_en_un_solo_lugar():
    """71. «onrender» está en una sola línea de *.py, templates/ y static/."""
    donde = _donde_dice("onrender", "*.py", "templates/**", "static/**")
    assert [a for a, _ in donde] == ["notificaciones.py"], f"también en {donde}"


# ==========================================
# LA PREGUNTA DEL PLAN
# ==========================================
def prueba_el_cobro_no_se_escribe_a_mano_al_crear():
    """«Un solo pago» y «al año» salen de planes.py: el dueño cambia un número y la portada, la guía y el asistente dicen lo nuevo."""
    for frase in ("solo pago", "al año", "cada año", "mensualidad", "50.000", "90.000"):
        donde = _donde_dice(frase, "static/crear/*.js", "templates/index.html", "templates/crear.html")
        assert donde == [], f"«{frase}» está escrito a mano en {donde}"


def _sin_estilos(archivo):
    """La plantilla sin sus estilos: en un comentario de ellos dice «al año de cada momento» y no es un cobro."""
    with open(os.path.join(base.REPO, "templates", archivo), encoding="utf-8") as f:
        return re.sub(r"<style\b.*?</style>", "", f.read(), flags=re.S)


def prueba_el_cobro_no_se_escribe_a_mano_en_el_homenaje_ni_en_el_panel():
    """Lo mismo en la página del homenaje y en el panel del dueño, que además no arman mensajes de cobro por su cuenta."""
    for archivo in ("perfil.html", "admin.html"):
        texto = _sin_estilos(archivo).replace("recordar el aniversario cada año", "")      # de los momentos, no del cobro
        for frase in ("solo pago", "al año", "cada año", "un año más", "mensualidad", "50.000", "90.000"):
            assert frase not in texto, f"«{frase}» está escrito a mano en {archivo}"
    assert "Nequi" not in texto
    for llave in ("precio_largo", "vence_texto", "por_renovar", "renovar_texto", "whatsapp_responsable", "whatsapp_renovar", "whatsapp_recibido"):
        assert "." + llave in texto, f"el panel no usa {llave}"
    assert re.search(r"renovar: \{ nombre: 'Por renovar', deja: p => !!p\.por_renovar \}", texto)


def prueba_el_libro_impreso_sin_pagar_no_lleva_el_codigo():
    """El código sale al imprimir el libro. En uno de familia, solo cuando ya se entregó; en los de antes, siempre."""
    base.sitio()
    limpia_frenos()
    casos = ((dict(), False), (dict(plan="premium"), False), (dict(estado_pago="pagado"), True), (dict(estado_pago="cortesia"), True),
             (dict(plan="premium", estado_pago="pagado", pagado_hasta=EN_PAUSA), True), (dict(familia=False), True))
    for columnas, lleva in casos:
        h = siembra("publicado", **columnas)
        suyos = (en_el_panel(),) if columnas.get("familia") is False else (con_llave(h), en_el_panel())
        for quien in suyos if "pagado_hasta" in columnas else (extrano(),) + suyos:
            texto = dice(quien.get(f"/perfil/{h.identificador}"), 200)
            texto = texto if isinstance(texto, str) else quien.get(f"/perfil/{h.identificador}").text
            assert ('id="qr-print"' in texto) is lleva, columnas


def prueba_un_extrano_no_lee_nada_del_pago():
    """Ni que falta, ni que se venció, ni que hay un código por entregar: los datos con que la página lo dice le llegan vacíos."""
    base.sitio()
    limpia_frenos()
    for columnas in (dict(), dict(plan="premium"), dict(estado_pago="pagado", pagado_hasta=EN_PAUSA),
                     dict(plan="premium", estado_pago="pagado", pagado_hasta=EN_PAUSA)):
        h = siembra("publicado", **columnas, **p.CON_CLAVE)
        en_pausa = "pagado_hasta" in columnas
        if en_pausa:
            dice(extrano().get(f"/perfil/{h.identificador}"), 404)
        for quien in (con_clave(),) if en_pausa else (extrano(), con_clave()):
            homenaje = _abre(quien, f"/perfil/{h.identificador}", "homenaje")
            assert homenaje["pago"] is None and not homenaje["planes"], (columnas, homenaje["pago"])
            assert (homenaje["textoPrecio"], homenaje["textoVencer"]) == ("", ""), columnas


def prueba_lo_que_ve_una_visita_es_igual_en_todos_los_casos():
    """En pausa, sin pagar, oculto, quitado, en borrador o que no existe: la misma página, sin decir el porqué ni nada de plata."""
    base.sitio()
    limpia_frenos()
    casos = {"no existe": "nadie-con-ese-nombre-aaaa11"}
    for cual, h in {
        "pausa básico": siembra("publicado", estado_pago="pagado", pagado_hasta=EN_PAUSA, **p.CON_CLAVE),
        "pausa premium": siembra("publicado", plan="premium", estado_pago="pagado", pagado_hasta=EN_PAUSA, **p.CON_CLAVE),
        "nunca pagó": siembra("publicado", publicado_en=HACE_40_DIAS, **p.CON_CLAVE), "oculto": siembra("oculto", **p.CON_CLAVE),
        "quitado": siembra("quitado", **p.CON_CLAVE), "borrador": siembra("borrador", **p.CON_CLAVE)}.items():
        casos[cual] = h.identificador
    vistas = {}
    for cual, identificador in casos.items():
        r = extrano().get(f"/perfil/{identificador}")
        dice(r, 404)
        assert identificador not in r.text, cual
        vistas[cual] = (r.text, sorted((k, v) for k, v in r.headers.items() if k != "content-length"))
    assert len({str(v) for v in vistas.values()}) == 1, {k: hash(str(v)) for k, v in vistas.items()}
    texto, _ = vistas["pausa básico"]
    assert "<h1>Este homenaje no se puede ver en este momento</h1>" in texto and "<title>Este homenaje no se puede ver en este momento" in texto
    visto = re.sub(r"<style.*?</style>", "", texto, flags=re.S).lower()
    for palabra in ("pag", "pausa", "venc", "renov", "plan", "$", "suspend"):
        assert palabra not in visto.replace("página", ""), palabra


def prueba_la_pagina_y_el_servidor_van_por_las_mismas_preguntas():
    """Un paso que el servidor no conoce no se guarda, y al otro día se abriría en otra pregunta."""
    with open(os.path.join(base.REPO, "static/crear/registro.js"), encoding="utf-8") as f:
        suyos = re.search(r"const PASOS = \[(.*?)\];", f.read()).group(1)
    suyos = tuple(re.findall(r"'([^']+)'", suyos))
    assert suyos + ("",) == base.sitio().PASOS, suyos
    assert suyos[-3:] == ("responsable", "plan", "publicar"), "se escoge después de decir quién responde y antes de publicar"


def _lee(archivo):
    with open(os.path.join(base.REPO, archivo), encoding="utf-8") as f:
        return f.read()


def prueba_lo_que_cuesta_se_dice_antes_de_escoger_y_de_aceptar():
    """En un celular solo se baja si hace falta: la regla del año va antes de las tarjetas, y el pago antes de la casilla que se marca."""
    guion = _lee("static/crear/preguntas.js")
    plan = guion[guion.index("  function plan(c) {"):guion.index("  function publicar(c) {")]
    assert re.search(r"cuerpo: \[n\('p', 'Son dos: .*Ventanas\.alVencer\(\), grupo, ", plan), "la regla va antes de las tarjetas"
    publicar = guion[guion.index("  function publicar(c) {"):]
    assert re.search(r"cuerpo\.append\([^;]*\n +pago, [^;]*\n +casilla, ", publicar), "el pago va antes de la casilla"
    pagina = _sin_estilos("perfil.html")
    assert 0 < pagina.index("['Falta escoger el plan de este homenaje.'") < pagina.index("['Falta el pago: '"), "sin plan escogido no se cobra"


def prueba_el_titulo_no_tapa_la_equis():
    """La X queda fija arriba en toda ventana. El título ocupa todo el ancho: si se le da altura, no deja cerrar."""
    reglas = re.findall(r"\.panel > h2 \{([^}]*)\}", _lee("static/crear/comun.css"))
    assert reglas and not [r for r in reglas if "z-index" in r], reglas


def prueba_las_palabras_de_la_portada_y_del_arbol():
    """A la familia se le dice homenaje, y no se le ofrece algo eterno por lo que se paga cada año."""
    assert "memorial" not in _sin_estilos("cuadro.html").lower()
    portada = _sin_estilos("index.html").lower()
    assert [x for x in ("eterno", "eterna", "para siempre") if x in portada] == []


PRESIONAN = ("más vendido", "recomendado", "oferta", "descuento", "última oportunidad", "no te pierdas")


def prueba_la_comparacion_de_los_planes_no_presiona():
    """Se convence por claridad: ni ofertas ni afanes, ni palabras que la familia no usa."""
    for archivo in ("ventanas.js", "preguntas.js"):
        with open(os.path.join(base.REPO, "static/crear", archivo), encoding="utf-8") as f:
            guion = f.read()
        for frase in PRESIONAN + ("para siempre", "memorial"):
            assert frase not in guion.lower(), (archivo, frase)
    for archivo in ("perfil.html", "admin.html"):
        for frase in PRESIONAN:
            assert frase not in _sin_estilos(archivo).lower(), (archivo, frase)


def prueba_la_luz_del_premium_es_tranquila():
    """En el asistente y en la página del homenaje: se mueven solo la posición y la transparencia, nunca sin fin, y quieto si así lo pide el teléfono."""
    for archivo, nombre in (("static/crear/asistente.css", "crear"), ("templates/perfil.html", "plan")):
        with open(os.path.join(base.REPO, archivo), encoding="utf-8") as f:
            estilos = f.read()
        for cual in ("aparece", "sale", "vuelta"):
            pasos, = re.findall(r"@keyframes %s-%s \{((?:[^{}]*\{[^{}]*\})+)" % (nombre, cual), estilos)
            assert set(re.findall(r"([a-z-]+):", pasos)) <= {"opacity", "transform"}, (archivo, cual, pasos)
        reglas = re.findall(r"^.*\.brilla .*$", estilos, re.M)
        assert len(reglas) > 8 and not [r for r in reglas if "infinite" in r], (archivo, reglas)
        assert re.search(r"-vuelta 5200ms [^;}]* 2;", estilos), f"{archivo}: son dos vueltas y se acabó"
        assert re.search(r"\.brilla [^{}]*\.vuelta i[^{}]*\{ animation: none; \}", estilos), archivo


# ==========================================
# WHATSAPP
# ==========================================
def prueba_79_los_mensajes_llegan_enteros():
    """79. Cada botón de 1.10, con un nombre que lleva tildes, & y #."""
    base.sitio()
    limpia_frenos()
    nombre = "José Ñáñez & Peña #2 + 1"
    pagar = "Quiero pagar el homenaje de " + nombre + ". Plan {}, {}. Código k7m3x{}."
    casos = (
        (dict(codigo_qr="k7m3x2"), pagar.format("Básico", "$50.000 al año", 2)),
        (dict(codigo_qr="k7m3x3", plan="premium"), pagar.format("Premium", "$90.000 al año", 3)),
        (dict(codigo_qr="k7m3x4", estado_pago="pagado"),
         f"Quiero pasar el homenaje de {nombre} al plan Premium. La diferencia es $40.000. Código k7m3x4."),
        (dict(codigo_qr="k7m3x5", plan="premium", estado_pago="pagado"), None),
        (dict(codigo_qr="k7m3x6", estado_pago="cortesia"), None),
    )
    for columnas, espera in casos:
        h = siembra("publicado", nombre=nombre, nombre_corto="José", **columnas)
        homenaje = _abre(con_llave(h), f"/perfil/{h.identificador}", "homenaje")
        assert (_mensaje(homenaje["pago"]["whatsapp"]) if espera else homenaje["pago"]["whatsapp"] or None) == espera, homenaje
        assert dice(con_llave(h).get(f"/api/homenajes/{h.identificador}"), 200)["pago"] == homenaje["pago"]
    de_antes = siembra("publicado", familia=False, nombre=nombre)
    for cual in (h, de_antes):
        ayuda = _abre(extrano(), f"/perfil/{cual.identificador}", "homenaje")["ayuda"]
        assert _mensaje(ayuda["clave"]) == f"No recuerdo la clave del homenaje de {nombre}. ¿Me pueden ayudar?"
        assert _mensaje(ayuda["general"]) == f"Necesito ayuda con el homenaje de {nombre}."
    for ayuda in (_abre(extrano(), "/familia", "familia")["ayuda"], _abre(extrano(), "/", "legados")["ayuda"]):
        assert _mensaje(ayuda["clave"]) == "No recuerdo la clave del homenaje de mi familia. ¿Me pueden ayudar?"
        assert _mensaje(ayuda["general"]) == "Necesito ayuda con un homenaje."

    r = extrano().get("/privacidad")
    assert _mensaje(r.context["responsable"]["whatsapp"]) == "Escribo por mis datos en un homenaje."
    assert r.context["responsable"]["whatsapp"] in html.unescape(r.text), "el botón la lleva entera"


def prueba_79_el_numero_esta_en_un_solo_lugar():
    """79. El WhatsApp del sitio está en una sola línea de *.py, templates/ y static/."""
    donde = _donde_dice("573203574674", "*.py", "templates/**", "static/**")
    assert [a for a, _ in donde] == ["notificaciones.py"], f"también en {donde}"


def prueba_79_ningun_numero_de_nequi():
    """79. Donde dice Nequi no hay un número al lado: el dueño lo da en la conversación."""
    celular = re.compile(r"(?<![\d.])(?:\+?57[ .\-]?)?3\d{2}[ .\-]?\d{3}[ .\-]?\d{4}(?![\d.])")
    hallados = set()
    for ruta in _del_sitio("*.py", "templates/**", "static/**/*.js", "static/**/*.css", "static/**/*.md"):
        with open(ruta, encoding="utf-8", errors="ignore") as f:
            for n, renglon in enumerate(f, 1):
                hallados |= {(re.sub(r"\D", "", x)[-10:], os.path.relpath(ruta, base.REPO), n) for x in celular.findall(renglon)}
                if "nequi" in renglon.lower():
                    assert not celular.search(renglon), (ruta, n)
    otros = {x for x in hallados if x[0] != "3203574674"}
    assert not otros, f"celulares que no son el de la portada: {otros}"


def prueba_la_privacidad_dice_que_pasa_en_pausa():
    base.sitio()
    texto = html.unescape(dice(extrano().get("/privacidad"), 200))
    assert "Un homenaje en pausa no se borra: se guarda, y solo lo ve la familia." in texto


def prueba_80_quien_responde_por_el_sitio():
    """80. Sin variables: «Legados Angels», el WhatsApp de la portada y sin renglón de dirección. Con ellas, lo puesto."""
    base.sitio()
    nombres = ("RESPONSABLE_NOMBRE", "RESPONSABLE_CONTACTO", "RESPONSABLE_DIRECCION")
    antes = {n: os.environ.pop(n, None) for n in nombres}
    try:
        texto = dice(extrano().get("/privacidad"), 200)
        assert "<p>Legados Angels responde por este sitio y por los datos que guarda.</p>" in texto
        assert "WhatsApp +57 320 357 4674." in texto and "Dirección:" not in texto
        os.environ.update(zip(nombres, ("Ana & Hijos", "ana@ejemplo.example", "Calle 3 # 4-05, Simacota")))
        texto = html.unescape(dice(extrano().get("/privacidad"), 200))
        assert "Ana & Hijos responde por este sitio" in texto and "ana@ejemplo.example." in texto
        assert "Dirección: Calle 3 # 4-05, Simacota." in texto and "Legados Angels responde" not in texto
        assert "WhatsApp +57" not in texto
    finally:
        for n, v in antes.items():
            os.environ.pop(n, None)
            if v is not None:
                os.environ[n] = v


if EN_POSTGRES:     # estas solo miran lo escrito en los archivos: allá dirían lo mismo
    del prueba_71_la_direccion_esta_en_un_solo_lugar, prueba_71_la_pagina_no_dice_otra_direccion
    del prueba_79_el_numero_esta_en_un_solo_lugar, prueba_79_ningun_numero_de_nequi
    del prueba_el_cobro_no_se_escribe_a_mano_al_crear, prueba_la_comparacion_de_los_planes_no_presiona
    del prueba_la_pagina_y_el_servidor_van_por_las_mismas_preguntas
    del prueba_el_cobro_no_se_escribe_a_mano_en_el_homenaje_ni_en_el_panel
    del prueba_lo_que_cuesta_se_dice_antes_de_escoger_y_de_aceptar, prueba_el_titulo_no_tapa_la_equis
    del prueba_las_palabras_de_la_portada_y_del_arbol


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_paginas")
