"""44. Los memoriales de antes contestan igual que con el código de antes, petición por petición.

El mismo recorrido se hace en dos procesos, cada uno con su base recién hecha: uno con el
main.py que había antes de las rutas de la familia y otro con el de hoy. Se comparan el código,
lo que contesta, los encabezados, las galletas y cómo queda la base al final.

El de antes no va con el sitio: se busca en MAIN_DE_ANTES, o en ../copias/main_antes_rutas.py.
Los dos dibujan la página con las plantillas de entonces (../copias/plantillas_antes_rutas): así se
mira lo que entrega el servidor, y no lo que se le haya cambiado después a la página.
"""

import concurrent.futures
import contextlib
import datetime
import importlib.util
import json
import os
import re
import sys

import base

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
VIEJO = os.environ.get("MAIN_DE_ANTES") or os.path.join(os.path.dirname(base.REPO), "copias", "main_antes_rutas.py")
PLANTILLAS = os.path.join(os.path.dirname(VIEJO), "plantillas_antes_rutas")
CLAVES = {"0000": "0000", "letras": "rosa"}        # como quedaron los de antes, y uno de 4 letras
PAPELES = ("visita", "clave", "clave_mala", "panel")
ENCABEZADOS = ("content-type", "content-disposition", "location", "retry-after", "cache-control", "x-robots-tag")
# Lo que da cuando sale bien cambia de nombre en cada subida, y las fechas corren.
_LIMPIA = (
    (re.compile(r"(https://res\.cloudinary\.com/c/\w+/upload/)(?:[^/\s\"']+/)*?(memoriales/[^\s\"',)&]*?)/[0-9a-zA-Z_-]{15,}\.\w+"), r"\1\2/UNA"),
    (re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?"), "FECHA"),
)


def _limpio(texto):
    for que, por in _LIMPIA:
        texto = que.sub(por, texto)
    return texto


# ==========================================
# EL RECORRIDO, EN SU PROPIO PROCESO
# ==========================================
def recorre(cual, clave, salida):
    """Hace todo el recorrido con el main.py de `cual` y deja en `salida` lo que contestó."""
    ficha = importlib.util.spec_from_file_location("main", cual)
    m = importlib.util.module_from_spec(ficha)
    sys.modules["main"] = m
    ficha.loader.exec_module(m)
    import database
    import peticiones as p

    m._hacer_cuadro = lambda pagina: (b"%PDF-1.4", "{}")       # en papel tarda, y el dibujo no es lo que se mira
    if os.path.isdir(PLANTILLAS):
        import jinja2
        m.templates.env.loader = jinja2.FileSystemLoader(PLANTILLAS)
    pasos = []

    def pide(quien, cliente, metodo, direccion, valores, nota="", **mas):
        r = p.pide(cliente, metodo, direccion, valores, **mas)
        galletas = sorted(re.sub(r"=[^;]*", "=…", g, count=1) if "admin_session" in g else g for g in r.headers.get_list("set-cookie"))
        tipo = r.headers.get("content-type", "")
        cuerpo = r.json() if "json" in tipo else (_limpio(r.text) if tipo.startswith("text/") else len(r.content))
        pasos.append({"que": f"{quien} {metodo} {direccion}{' ' + nota if nota else ''}", "codigo": r.status_code,
                      "cuerpo": json.loads(_limpio(json.dumps(cuerpo))),
                      "encabezados": {n: r.headers[n] for n in ENCABEZADOS if n in r.headers},
                      "galletas": [re.sub(r"expires=[^;]*", "expires=…", g) for g in galletas]})
        return r

    orden = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 2, "DELETE": 3}
    ultima = "/api/admin/eliminar_perfil/{identificador}"
    with open(salida + ".rutas", encoding="utf-8") as archivo:
        rutas = [tuple(r) for r in json.load(archivo)]
    rutas.sort(key=lambda r: (r[1] == ultima, orden[r[0]], r[1]))

    def siembra(**mas):
        huella = dict(pin_hash=m.hashear_pin(clave), pin_familia="", pin_debil=1)
        return base.siembra("publicado", familia=False, plan="", codigo_qr="", **dict(huella, **mas))

    papeles = {
        "visita": lambda: base.cliente(), "clave": lambda: base.cliente(headers={"X-Family-Pin": clave}),
        "clave_mala": lambda: base.cliente(headers={"X-Family-Pin": "9876"}),
        "panel": lambda: base.cliente(cookies={"admin_session": m._firmar_cookie({"role": "admin"})}),
    }
    with base.anota_avisos():
        for papel in PAPELES:
            h, c = siembra(), papeles[papel]()
            valores = p.numeros(h)
            for metodo, direccion in rutas:
                p.limpia_frenos()
                mas = {"json": {"pin": clave if papel == "clave" else "9876"}} if "verificar_pin" in direccion else {}
                if "gestion" in direccion:       # como lo manda el panel de hoy, que no habla de planes
                    mas = {"json": {c: v for c, v in p.cuerpo(metodo, direccion)["json"].items() if c != "plan"}}
                pide(papel, c, metodo, direccion, valores, **mas)
            p.limpia_frenos()
            pide(papel, c, "GET", "/perfil/{identificador}", valores, "ya borrado" if papel == "panel" else "al final")

        # La clave todavía sin pasar a huella.
        h = siembra(pin_hash="", pin_familia=clave)
        valores = p.numeros(h)
        for papel in ("clave", "clave_mala"):
            p.limpia_frenos()
            pide("en claro, " + papel, papeles[papel](), "PUT", "/api/tema/{identificador}", valores)
        # Los intentos: con la clave mala, y sin clave, que en los de antes también cuenta.
        for papel in ("clave_mala", "visita"):
            p.limpia_frenos()
            h = siembra()
            for i in range(8):
                pide(papel, papeles[papel](), "PUT", "/api/tema/{identificador}", p.numeros(h), f"intento {i + 1}")
            pide(papel, papeles["clave"](), "PUT", "/api/tema/{identificador}", p.numeros(h), "y la buena")
        # Cosas que de verdad manda la página.
        h, otro = siembra(), siembra()
        valores, familia = p.numeros(h), papeles["clave"]()
        pariente = {"nombre": "Julio Díaz", "relacion": "Hijo", "orden": 0, "foto_url": "", "memorial_id": otro.identificador,
                    "padre_id": None, "pareja_id": None, "rama_id": None, "otra_pareja": False}
        for nota, metodo, direccion, mas in (
                ("enlazado a otro", "POST", "/api/familiar/{identificador}", {"json": pariente}),
                ("hijo de la hija", "POST", "/api/familiar/{identificador}", {"json": dict(pariente, relacion="Nieto", padre_id=h.familiar_id)}),
                ("sin nombre", "POST", "/api/familiar/{identificador}", {"json": dict(pariente, nombre="")}),
                ("el árbol", "GET", "/api/arbol/{identificador}", {}), ("la lista", "GET", "/api/familiares/{identificador}", {}),
                ("sin mirar el tipo", "POST", "/dejar_mensaje/{identificador}", {"json": {"autor": "Ana"}}),
                ("con código", "POST", "/dejar_mensaje/{identificador}", {"json": {"autor": "<b>Ana</b>", "texto": "<script>1</script>"}}),
                ("un tema raro", "PUT", "/api/tema/{identificador}", {"json": {"tema": "nada"}}),
                ("exacto", "PUT", "/api/mapa/{identificador}", {"json": {"lat": "x", "lng": "y"}}),
                ("vela larga", "POST", "/api/velas_muro/{identificador}", {"json": {"nombre": "A" * 300, "mensaje": "B" * 900, "duracion_horas": 5}}),
                ("la página", "GET", "/perfil/{identificador}", {}), ("otra vez", "GET", "/perfil/{identificador}", {})):
            p.limpia_frenos()
            pide("familia", familia, metodo, direccion, valores, nota, **mas)
        for metodo, direccion in (("GET", "/perfil/{identificador}"), ("GET", "/generar_qr/{identificador}"), ("POST", "/dejar_mensaje/{identificador}")):
            p.limpia_frenos()
            pide("no existe", papeles["visita"](), metodo, direccion, p.INVENTADO)
        for direccion in ("/salud", "/api/admin/estadisticas", "/api/admin/moderacion", "/admin/"):
            pide("suelta", papeles["visita"](), "GET", direccion, valores)
        for direccion in ("/api/admin/estadisticas", "/api/admin/moderacion"):
            pide("suelta, panel", papeles["panel"](), "GET", direccion, valores)
        p.limpia_frenos()
        pide("suelta, panel", papeles["panel"](), "POST", "/crear_perfil/", valores)
        pide("recién creado", papeles["visita"](), "GET", "/perfil/{identificador}", {"identificador": "abuelo-jose"})

        # Lo que sí cambia, a propósito: aquí solo se mira el código.
        h = siembra()
        valores, visita, momento = p.numeros(h), papeles["visita"](), {"anio": "1975", "titulo": "Su casa", "descripcion": ""}
        muchas = [("archivos", (f"{i}.jpg", p.foto() + b"x" * i, "image/jpeg")) for i in range(5)]
        ficha = {"identificador": h.identificador, "nombre": "Rosalba", "fechas": "", "biografia": "a" * 40001}
        for nota, quien, metodo, direccion, mas in (
                ("cinco portadas", familia, "POST", "/cambiar_foto_portada/{identificador}", {"files": muchas}),
                ("un PDF como foto", familia, "POST", "/cambiar_foto_perfil/{identificador}", {"files": [("archivo", ("a.jpg", b"%PDF-1.4 nada", "image/jpeg"))]}),
                ("desde otra página", familia, "PUT", "/api/tema/{identificador}", {"headers": {"Origin": "https://otra.example"}}),
                ("momento sin título", familia, "POST", "/agregar_momento/{identificador}", {"json": dict(momento, titulo="")}),
                ("momento sin año", familia, "POST", "/agregar_momento/{identificador}", {"json": {"titulo": "Su casa"}}),
                ("un familiar que lleva a nada", familia, "POST", "/api/familiar/{identificador}", {"json": dict(pariente, memorial_id="no-existe")}),
                ("un libro entero", familia, "PUT", "/editar_perfil/{identificador}", {"json": ficha}),
                ("recuerdo vacío", visita, "POST", "/dejar_mensaje/{identificador}", {"json": {"autor": "", "texto": ""}})):
            p.limpia_frenos()
            pide("distinto:", quien, metodo, direccion, valores, nota, **mas)
        p.limpia_frenos()
        for i in range(11):
            r = p.pide(visita, "POST", "/dejar_mensaje/{identificador}", valores)
        pasos.append({"que": "distinto: 11 mensajes en un minuto", "codigo": r.status_code})
        pasos.append({"que": "distinto: /docs", "codigo": visita.get("/docs").status_code})

    def de_la_base(columna, valor):
        if columna == "pin_hash":
            return next((c for c in (clave, "clavel1948", "1948") if valor and m._pin_coincide_cacheado(c, valor)), valor)
        if isinstance(valor, datetime.datetime):
            return "FECHA"
        return _limpio(valor) if isinstance(valor, str) else valor
    tablas = {tabla: {str(k): {c: de_la_base(c, v) for c, v in f.items()} for k, f in filas.items()}
              for tabla, filas in base.vuelca().items()}
    with open(salida, "w", encoding="utf-8") as archivo:
        json.dump({"pasos": pasos, "base": tablas, "correos": base.correos, "whatsapps": base.whatsapps}, archivo, ensure_ascii=False)
    database.engine.dispose()


# ==========================================
# LA COMPARACIÓN
# ==========================================
def _los_dos(nombre):
    """Lo que contestó cada uno con esa clave: (el de antes, el de hoy)."""
    if not os.path.exists(VIEJO):
        raise base.Omitida("Falta el main.py de antes: dilo en MAIN_DE_ANTES")
    # Con la página de hoy, el main.py de antes la dibuja a medias y todo sale distinto.
    if not os.path.isdir(PLANTILLAS):
        raise base.Omitida("Faltan las plantillas de antes: van al lado, en plantillas_antes_rutas")
    rutas = [r for r in _rutas_de_antes()]

    def uno(par):
        cual, camino = par
        salida = os.path.join(base.CARPETA, f"antes_{cual}_{nombre}.json")
        with open(salida + ".rutas", "w", encoding="utf-8") as archivo:
            json.dump(rutas, archivo)
        with (base.postgres() if EN_POSTGRES else contextlib.nullcontext("sqlite:///" + salida.replace(".json", ".db"))) as url:
            r = base.en_otro_proceso(f"import prueba_de_antes; prueba_de_antes.recorre({camino!r}, {CLAVES[nombre]!r}, {salida!r})",
                                     DATABASE_URL=url)
        assert r.returncode == 0, (cual, r.stderr[-3000:])
        with open(salida, encoding="utf-8") as archivo:
            return json.load(archivo)
    with concurrent.futures.ThreadPoolExecutor(1 if EN_POSTGRES else 2) as dos:     # dos Postgres a la vez pesan
        return tuple(dos.map(uno, (("viejo", VIEJO), ("nuevo", os.path.join(base.REPO, "main.py")))))


def _rutas_de_antes():
    """Las rutas con parámetro que tenía el de antes, sacadas de su texto."""
    with open(VIEJO, encoding="utf-8") as archivo:
        return sorted({(metodo.upper(), direccion) for metodo, direccion in
                       re.findall(r'^@app\.(get|post|put|patch|delete)\("([^"]*\{[^"]*)"', archivo.read(), re.M)})


# De (código de antes, código de hoy). Todo lo demás tiene que ser igual.
DISTINTO = {
    "cinco portadas": (200, 400), "un PDF como foto": (200, 415), "desde otra página": (200, 403),
    "momento sin título": (200, 400), "momento sin año": (422, 200), "un familiar que lleva a nada": (200, 400),
    "un libro entero": (200, 400), "11 mensajes en un minuto": (429, 200), "/docs": (200, 404),
    # Fechas para recordar (27 dic 2026): sin flor, un recuerdo vacío ya no se guarda; la página nunca lo mandaba.
    "recuerdo vacío": (200, 400),
}
NUEVOS = {"/api/verificar_pin/{identificador}": {"puede_reconocer"}, "/subir_fotos/{identificador}": {"fallaron"},
          "/api/comentar_foto/{foto_id}": {"id"},            # para poder quitar lo que se acaba de escribir
          "/api/admin/gestion/{identificador}": {"pagado_hasta", "vence_texto", "por_renovar", "whatsapp_recibido"}}
NO_ESTABA = {"no existe GET /generar_qr/{identificador}": "Perfil no encontrado", "no existe POST /dejar_mensaje/{identificador}": "Not Found"}
# Los enlaces de compartir ya no salen de la dirección con que se abrió, sino de URL_PUBLICA (3.9).
_COMPARTIR = re.compile(r'(<meta (?:property="og:|name="twitter:)[^>]*content=")https://(?:testserver|j-r-legados\.onrender\.com)/')
# El código de la placa llevaba la dirección con que se abrió; ahora lleva la corta de URL_PUBLICA (ESPEC_QR 2).
_DEL_CODIGO = {True: re.compile(r"(?<=data=)https://testserver/perfil/[\w-]+(?=&)"),
               False: re.compile(r"(?<=data=)https://[\w.-]+/q/[a-z0-9]{6}(?=&)")}
_VIVA = re.compile(r"\s*<div class=\"memoria-viva-banner\".*?</div>", re.S)


def _de_la_familia(que):
    return que.startswith(("clave GET /perfil/", "familia GET /perfil/"))


def _sin_lo_acordado(paso, viejo):
    """La respuesta sin lo que se acordó cambiar en los de antes."""
    que, paso = paso["que"], dict(paso)
    if " GET /perfil/" in que and isinstance(paso["cuerpo"], str):
        paso["cuerpo"] = _COMPARTIR.sub(r"\1", paso["cuerpo"])
    if _de_la_familia(que):               # quien ya escribió la clave no cuenta como visita (3.8)
        paso["cuerpo"] = re.sub(r"\s+", " ", _VIVA.sub("", paso["cuerpo"]))
        assert viejo or not any(g.startswith("visita_") for g in paso["galletas"]), que
        paso["galletas"] = [g for g in paso["galletas"] if not g.startswith("visita_")]
    for direccion, campos in NUEVOS.items():
        if que.endswith(direccion) and isinstance(paso["cuerpo"], dict) and not viejo:
            paso["cuerpo"] = {k: v for k, v in paso["cuerpo"].items() if k not in campos}
    if que.endswith("/api/verificar_pin/{identificador}") and paso["codigo"] == 200 and not viejo:
        assert len(paso["galletas"]) == 1 and paso["galletas"][0].startswith("pase_"), paso["galletas"]
        paso["galletas"] = []
    if que == "suelta GET /admin/" and not viejo:           # al dueño le quedó abierta una versión vieja
        paso["encabezados"] = dict(paso["encabezados"])
        assert paso["encabezados"].pop("cache-control") == "no-store"
    if que.endswith(" GET /generar_qr/{identificador}") and paso["codigo"] == 200:
        paso["cuerpo"], veces = _DEL_CODIGO[viejo].subn("LA_DIRECCION", paso["cuerpo"])
        assert veces == 1, (que, paso["cuerpo"][-1500:])
        if not viejo:                                       # cambia al pagar y al corregir el nombre
            paso["encabezados"] = dict(paso["encabezados"])
            assert paso["encabezados"].pop("cache-control") == "private, no-cache"
    if que in NO_ESTABA:
        assert paso["cuerpo"] == {"detail": NO_ESTABA[que] if viejo else "No encontramos este homenaje."}
        paso["cuerpo"] = {}
    if que == "suelta, panel GET /api/admin/estadisticas":
        paso["cuerpo"] = dict(paso["cuerpo"], total_visitas=0, perfiles=[dict(f, visitas=0) for f in paso["cuerpo"]["perfiles"]])
        # El de antes no pedía orden: en Postgres salían según a cuál se tocó de último.
        paso["cuerpo"]["perfiles"].sort(key=lambda f: f["identificador"])
        for fila in paso["cuerpo"]["perfiles"]:
            [fila.pop(c, None) for c in CAMPOS_DEL_PANEL if not viejo]
        assert viejo or paso["cuerpo"].pop("borradores") == []
    return paso


# Lo que ES 4.6 le suma a cada fila del panel.
CAMPOS_DEL_PANEL = ("estado", "creado_por", "publicado_en", "reportes", "contacto_confirmado", "reconocido", "plan", "precio",
                    "pagar_hasta", "a_la_vista", "codigo", "plazo_texto", "whatsapp_responsable",
                    "autorizacion_por", "autorizacion_en", "autorizacion_version",
                    "plan_escogido", "precio_largo", "pagado_hasta", "vence_texto", "por_renovar", "renovar_texto",
                    "whatsapp_renovar", "whatsapp_recibido", "se_esconde", "sobran_fotos")


def _compara(nombre):
    viejo, nuevo = _los_dos(nombre)
    assert len(viejo["pasos"]) == len(nuevo["pasos"]) > 200
    mal, acordados = [], {}
    for a, b in zip(viejo["pasos"], nuevo["pasos"]):
        assert a["que"] == b["que"]
        if a["que"].startswith("distinto: "):
            nota = next(n for n in DISTINTO if a["que"].endswith(n))
            acordados[nota] = (a["codigo"], b["codigo"])
            continue
        a, b = _sin_lo_acordado(a, True), _sin_lo_acordado(b, False)
        if a != b:
            mal.append((a["que"], [(k, str(a[k])[:300], str(b[k])[:300]) for k in a if a[k] != b[k]]))
    assert not mal, f"{len(mal)} distintas:\n" + "\n".join(map(str, mal[:20]))
    assert acordados == DISTINTO, {n: v for n, v in acordados.items() if DISTINTO[n] != v}
    assert (viejo["correos"], viejo["whatsapps"]) == (nuevo["correos"], nuevo["whatsapps"])
    for tabla, filas in viejo["base"].items():
        # Lo distinto a propósito deja filas distintas en el último homenaje: ese no se mira.
        ultimo = max(int(re.sub(r"\D", "", k)) for k in viejo["base"]["perfiles"])
        for cual, fila in filas.items():
            otra = nuevo["base"][tabla].get(cual)
            if tabla in ("cupos", "avisos") or ultimo in (fila.get("perfil_id"), fila.get("id") if tabla == "perfiles" else None):
                continue
            if tabla == "comentarios_foto" and otra is None:
                continue
            assert otra is not None, (tabla, cual, fila)
            quita = ("visitas", "ultima_visita", "interacciones_hoy", "dia_interacciones", "codigo_qr") if tabla == "perfiles" else ()
            distintas = {c: (v, otra[c]) for c, v in fila.items() if c not in quita and v != otra[c]}
            assert not distintas, (tabla, cual, distintas)
    print(f"           {len(viejo['pasos'])} peticiones con «{CLAVES[nombre]}»")


def prueba_44_con_0000():
    """44. Con el PIN 0000: cada ruta de antes, como visita, con la clave, con otra clave y en el panel."""
    _compara("0000")


def prueba_44_con_cuatro_letras():
    """44. Lo mismo con una clave de cuatro letras."""
    _compara("letras")


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo con los dos sitios en Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_de_antes")
