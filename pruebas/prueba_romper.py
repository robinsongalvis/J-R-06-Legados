"""Intentos de romper el sitio: con la llave de otro, con números ajenos, con letras raras y con código dentro.

No están en la tabla de ESPEC_SERVIDOR.md. Salieron de revisar el servidor con ojos nuevos."""
import json
import os
import re
import threading
from html.parser import HTMLParser

import base
import peticiones as p

import creacion
import database
import subidas
from base import siembra
from peticiones import CON_CLAVE, GENERAL, con_llave, dice, empieza, en_el_panel, extrano, limpia_frenos, pide
from prueba_guardia import DE_VISITA, DEL_QR, PUERTA

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
A_NADIE = "nadie-conocido-zzzzzz"
LO_QUE_CUENTA_UNA_VISITA = ("visitas", "ultima_visita", "interacciones_hoy", "dia_interacciones")


def _json(cliente, metodo, direccion, cuerpo):
    """Manda el JSON letra por letra: requests no deja pasar medio emoji y un celular sí."""
    limpia_frenos()
    return cliente.request(metodo, direccion, content=json.dumps(cuerpo).encode(), headers={"content-type": "application/json"})


# ==========================================
# SABER SI EXISTE, O ENTRAR CON LO DE OTRO
# ==========================================
def prueba_1_con_otros_metodos_y_otras_formas():
    """1. Con métodos que nadie usa, con barra al final o en mayúsculas, un borrador contesta igual que uno que no existe."""
    h, c = siembra("borrador", **CON_CLAVE), extrano()

    def dijo(metodo, direccion, cual):
        limpia_frenos()
        r = c.request(metodo, direccion, follow_redirects=False)
        return r.status_code, r.text.replace(cual, "X"), sorted((k, v.replace(cual, "X")) for k, v in r.headers.items() if k != "date")
    vistas = 0
    for ruta in {r.path for r in base.sitio().app.routes if "{identificador}" in r.path}:
        for metodo in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
            def donde(cual):
                return ruta.format(identificador=cual, vela_id=h.vela_id, comentario_id=h.comentario_id)
            assert dijo(metodo, donde(h.identificador), h.identificador) == dijo(metodo, donde(A_NADIE), A_NADIE), (metodo, ruta)
            vistas += 1
    for forma in ("/perfil/{}/", "/perfil/{}%20", "/perfil/%20{}", "//perfil/{}", "/perfil/{}%00", "/perfil/{}?x=1", "/perfil/{}.json",
                  "/crear?h={}", "/familia?h={}", "/?h={}"):
        for como in (str, str.upper):
            uno, otro = como(h.identificador), como(A_NADIE)
            assert dijo("GET", forma.format(uno), uno) == dijo("GET", forma.format(otro), otro), forma
            vistas += 1
    # Una llave que no abre se apaga igual si el número es de un borrador o de nadie.
    for numero in (h.id, 987654):
        r = base.cliente(cookies={f"familia_{numero}": "0" * 32}).get("/")
        assert f"familia_{numero}=" in r.headers.get("set-cookie", "") and h.identificador not in r.text
    print(f"           {vistas} formas")


def _de_otra_familia(otro, victima):
    """Todo lo que alguien con su propio homenaje puede cambiarle a su navegador para parecer de esta familia."""
    m, c = base.sitio(), base.cliente()
    limpia_frenos()
    dice(c.post(f"/api/verificar_pin/{otro.identificador}", json={"pin": p.PIN}), 200)
    dice(c.post(f"/api/familia/recordar/{otro.identificador}", json={"mio": True}), 200)
    pase = c.cookies.get(f"pase_{otro.id}")
    assert pase
    fila = base.fila(victima.id)
    torcida = m._firmar_cookie({"role": "admin"})
    return {
        "con su llave, a nombre de esta": {f"familia_{victima.id}": otro.llave},
        "con su llave y su pase, sin tocar": {f"familia_{otro.id}": otro.llave, f"pase_{otro.id}": pase},
        "con su pase, a nombre de esta": {f"pase_{victima.id}": pase},
        "con la huella en vez de la llave": {f"familia_{victima.id}": fila.llave_hash},
        "con la llave vacía": {f"familia_{victima.id}": ""},
        "con el pase vacío": {f"pase_{victima.id}": ""},
        "con su pase como galleta del panel": {"admin_session": pase},
        "con la galleta del panel de otra clave": {"admin_session": torcida.split(".")[0] + "." + "0" * 64},
        "con la galleta del panel como pase": {f"pase_{victima.id}": torcida},
    }


def prueba_1_con_lo_de_otra_familia():
    """1 y 2. La llave y el pase de otro homenaje, o una galleta torcida, valen lo mismo que nada, y no cambian nada."""
    # Con la clave ya como huella: mientras está en claro no se dan pases.
    otro, vistas = siembra("publicado", pin_familia="", pin_hash=base.sitio().hashear_pin(creacion.igualar_clave(p.PIN))), 0
    rutas = [(a, b) for a, b in p.con_parametro() if b not in DEL_QR and (a, b) not in DE_VISITA and b != PUERTA]
    for estado in ("borrador", "guardado", "publicado"):
        victima = siembra(estado, **CON_CLAVE)
        valores = p.numeros(victima)
        for metodo, direccion in rutas:       # una visita cualquiera ya deja guardado el dibujo del árbol
            limpia_frenos()
            pide(extrano(), metodo, direccion, valores)
        antes = base.vuelca(sin=LO_QUE_CUENTA_UNA_VISITA)
        for nota, galletas in _de_otra_familia(otro, victima).items():
            for metodo, direccion in rutas:
                limpia_frenos()
                r, nadie = pide(base.cliente(cookies=galletas), metodo, direccion, valores), pide(extrano(), metodo, direccion, valores)
                dicho = [x.text.replace(" ", "") for x in (r, nadie)]
                # El panel dice «Sesión expirada» si hay una galleta y «No autorizado» si no: habla de la galleta, no del homenaje.
                da_igual = direccion == "/perfil/{identificador}" or (direccion.startswith("/api/admin/") and r.status_code == 401)
                assert r.status_code == nadie.status_code and (da_igual or dicho[0] == dicho[1]), (
                    estado, nota, metodo, direccion, r.status_code, r.text[:200], nadie.status_code, nadie.text[:200])
                vistas += 1
            hoy = base.vuelca(sin=LO_QUE_CUENTA_UNA_VISITA)
            distinto = [(t, k, {c: (antes[t].get(k, {}).get(c), v) for c, v in fila.items() if antes[t].get(k, {}).get(c) != v})
                        for t in hoy for k, fila in hoy[t].items() if antes[t].get(k) != fila]
            assert not distinto and hoy == antes, (estado, nota, distinto)
    print(f"           {vistas} intentos")


# ==========================================
# NÚMEROS Y ARCHIVOS DE OTRO HOMENAJE
# ==========================================
def prueba_numeros_de_otro_homenaje():
    """Con permiso en el propio, nada de lo que se nombra por un número deja tocar lo de otro: ni en la dirección ni en el cuerpo."""
    mio, otro = siembra("publicado", plan="premium", **CON_CLAVE), siembra("publicado", plan="premium", **CON_CLAVE)
    antes = siembra("publicado", familia=False, **dict(CON_CLAVE, pin_familia="9090"))
    for ajeno in (otro, antes):
        valores, como_estaba = dict(p.numeros(ajeno), identificador=mio.identificador), None
        for quien in (con_llave(mio), p.con_clave()) if ajeno is antes else (con_llave(mio),):
            como_estaba = base.vuelca()
            for metodo, direccion in p.con_parametro():
                if (metodo, direccion) in DE_VISITA or direccion.startswith("/api/admin/") or metodo == "GET":
                    continue
                if set(re.findall(r"\{(\w+)\}", direccion)) <= {"identificador", "codigo"}:
                    continue
                limpia_frenos()
                r = pide(quien, metodo, direccion, valores)
                assert r.status_code in (403, 404), (metodo, direccion, r.status_code, r.text[:200])
            assert base.vuelca() == como_estaba
        k = con_llave(mio)
        for campo, valor in (("padre_id", ajeno.familiar_id), ("rama_id", ajeno.familiar_id), ("pareja_id", ajeno.familiar_id)):
            cuerpo = {"nombre": "Ajena", "relacion": "Nieta" if campo == "padre_id" else "Yerno", campo: valor}
            dice(_json(k, "POST", f"/api/familiar/{mio.identificador}", cuerpo), 400, "Esa persona no está en este árbol.")
            dice(_json(k, "PUT", f"/api/familiar/{mio.nieta_id}", cuerpo), 400, "Esa persona no está en este árbol.")
        assert base.vuelca() == como_estaba


def prueba_un_archivo_ajeno_no_se_borra():
    """La foto de un familiar la escribe la página. Una dirección armada para que la foto de otro parezca propia no entra;
    y si ya estuviera guardada, borrar el homenaje no se la lleva de la nube."""
    otro, antes = siembra("publicado"), siembra("publicado", familia=False)
    esta = lambda url: any(base.nube.direccion(cual, tipo) == url for tipo, cual in base.nube.archivos)
    for ajeno in (otro, antes):
        suya = base.fila(ajeno.id).foto_perfil
        mio = siembra("publicado")
        propia = f"/memoriales/h{mio.id}/familiares/"
        for torcida in (f"{suya}?{propia}", f"{suya}#{propia}x.jpg", f"https://malo.example{propia}x.jpg", f"javascript:1//{propia}",
                        f"//malo.example{propia}x.jpg", f"https://res.cloudinary.com@malo.example{propia}x.jpg"):
            k = con_llave(mio)
            dice(_json(k, "POST", f"/api/familiar/{mio.identificador}", {"nombre": "Otra", "relacion": "Hija", "foto_url": torcida}), 400, GENERAL)
            dice(_json(k, "PUT", f"/api/familiar/{mio.familiar_id}", {"nombre": "Marta", "relacion": "Hija", "foto_url": torcida}), 400, GENERAL)
            with database.SessionLocal() as db:       # como si hubiera quedado guardada desde antes de este arreglo
                db.get(database.FamiliarArbol, mio.nieta_id).foto_url = torcida
                db.commit()
            assert subidas.borrar_si_nadie_la_usa(torcida, f"memoriales/h{mio.id}/") is False
        with database.SessionLocal() as db:
            db.get(database.FamiliarArbol, mio.nieta_id).foto_url = f"{suya}?{propia}"
            db.query(database.PerfilDifunto).filter_by(id=mio.id).update({"estado": "borrando"})
            db.commit()
        assert esta(suya)
        creacion.limpiar_una_vuelta()
        assert base.fila(mio.id) is None
        assert esta(suya), "se llevó la foto de otro homenaje"
        assert not [cual for _, cual in base.nube.archivos if cual.startswith(f"memoriales/h{mio.id}/")]


# ==========================================
# LETRAS Y NÚMEROS QUE LA BASE NO RECIBE
# ==========================================
def prueba_letras_que_la_base_no_recibe():
    """Un emoji cortado por la mitad (queda al recortar un texto en el celular) o un carácter nulo: se guarda sin eso, no se pierde todo."""
    h = siembra("publicado", plan="premium", **CON_CLAVE)
    antes = siembra("publicado", familia=False, **CON_CLAVE)
    for raro in ("\ud83d", "\x00"):
        t, limpio = f"Una{raro} luz", "Una luz"
        for uno, quien in ((h, con_llave(h)), (antes, p.con_clave())):
            cual = uno.identificador
            for metodo, direccion, cuerpo in (
                    ("POST", f"/dejar_mensaje/{cual}", {"autor": t, "texto": t}),
                    ("POST", f"/api/velas_muro/{cual}", {"nombre": t, "mensaje": t, "duracion_horas": 24}),
                    ("POST", f"/api/comentar_foto/{uno.foto_id}", {"texto": t}),
                    ("POST", f"/agregar_momento/{cual}", {"anio": t, "titulo": t, "descripcion": t}),
                    ("PUT", f"/editar_momento/{uno.momento_id}", {"anio": t, "titulo": t, "descripcion": t}),
                    ("POST", f"/api/familiar/{cual}", {"nombre": t, "relacion": "Hija", "nota": t, "es_otra": True}),
                    ("PUT", f"/api/familiar/{uno.familiar_id}", {"nombre": t, "relacion": "Hija", "nota": t}),
                    ("PUT", f"/editar_perfil/{cual}", {"identificador": cual, "nombre": t, "fechas": t, "biografia": t, "cancion_favorita": t}),
                    ("PUT", f"/api/mapa/{cual}", {"lat": "6.1", "lng": "-73.1", "direccion": t, "descripcion": t})):
                r = _json(quien, metodo, direccion, cuerpo)
                assert r.status_code == 200, (repr(raro), direccion, r.status_code, r.text[:200])
            for motivo in ("otro",) if uno is h else ():
                dice(_json(extrano(), "POST", f"/api/reportar/{cual}", {"motivo": motivo, "texto": t, "telefono": t}), 200)
            fila = base.fila(uno.id)
            assert (fila.nombre, fila.biografia, fila.cancion_favorita, fila.mapa_direccion) == (limpio,) * 4
            with database.SessionLocal() as db:
                assert db.query(database.MensajeRecuerdo).filter_by(perfil_id=uno.id, texto=limpio, autor=limpio).count()
                assert db.query(database.VelaEncendida).filter_by(perfil_id=uno.id, nombre=limpio).count()
                assert db.get(database.MomentoInolvidable, uno.momento_id).titulo == limpio
                assert db.get(database.FamiliarArbol, uno.familiar_id).nota == limpio
        k = con_llave(h)
        dice(_json(k, "PATCH", f"/api/homenajes/{h.identificador}", {"biografia": t, "fechas": t, "nombres": t}), 200)
        assert base.fila(h.id).biografia == limpio
        dice(_json(en_el_panel(), "PUT", f"/api/admin/gestion/{h.identificador}", {"contacto_nombre": t, "notas_internas": t}), 200)
        for direccion in ("/api/familia/mirar", "/api/familia/entrar"):
            assert _json(extrano(), "POST", direccion, {"llave": t}).status_code in (400, 404)
        assert _json(extrano(), "POST", "/api/admin/login", {"password": t}).status_code == 401
        assert _json(extrano(), "POST", f"/api/verificar_pin/{h.identificador}", {"pin": t}).status_code == 401


def prueba_numeros_que_no_caben():
    """Un número más grande de lo que la base guarda contesta que no existe o que está mal, y nunca un error del sitio."""
    h = siembra("publicado", plan="premium", **CON_CLAVE)
    k, dueno, vistas = con_llave(h), en_el_panel(), 0
    for ruta in base.sitio().app.routes:
        for parte in re.findall(r"\{(\w+_id)\}", getattr(ruta, "path", "")):
            for n in ("0", "-1", "2147483647", "2147483648", "99999999999", "9223372036854775808", "9" * 40, "1e3", "%00", "１"):
                for metodo in ruta.methods - {"HEAD"}:
                    limpia_frenos()
                    direccion = ruta.path.replace("{identificador}", h.identificador).replace("{" + parte + "}", n)
                    r = (dueno if "/admin/" in ruta.path else k).request(metodo, direccion, json=p.cuerpo(metodo, ruta.path).get("json"))
                    assert 400 <= r.status_code < 500, (metodo, direccion, r.status_code, r.text[:200])
                    vistas += 1
    for n in (-1, 2147483648, 9223372036854775807, 10 ** 30):
        for metodo, direccion, cuerpo in (
                ("POST", f"/api/familiar/{h.identificador}", {"nombre": "Eva", "relacion": "Nieta", "orden": n, "es_otra": True}),
                ("POST", f"/api/familiar/{h.identificador}", {"nombre": "Eva", "relacion": "Nieta", "padre_id": n, "es_otra": True}),
                ("PUT", f"/api/familiar/{h.nieta_id}", {"nombre": "Eva", "relacion": "Nieta", "orden": n}),
                ("PUT", f"/api/familiar/{h.nieta_id}", {"nombre": "Eva", "relacion": "Yerno", "pareja_id": n}),
                ("POST", f"/api/velas_muro/{h.identificador}", {"nombre": "Eva", "mensaje": "", "duracion_horas": n})):
            r = _json(k, metodo, direccion, cuerpo)
            assert r.status_code < 500, (metodo, direccion, cuerpo, r.status_code, r.text[:200])
            vistas += 1
        for direccion in ("/api/arbol/", "/api/familiares/", "/api/velas_muro/", "/perfil/"):
            assert k.get(direccion + h.identificador).status_code == 200, (direccion, n)
    print(f"           {vistas} números")


# ==========================================
# LAS MARCAS DE LOS FRENOS, CON OTRA PETICIÓN EN MEDIO
# ==========================================
def prueba_13_lo_que_no_nacio_no_gasta_lugar():
    """13. Dos toques a la vez dejan un homenaje y una marca, aunque el que perdió haya empezado primero."""
    m, c = base.sitio(), base.cliente()
    de_verdad, llave = creacion.crear_borrador, os.urandom(16).hex()

    def con_otro_en_medio(*lo_mio):
        with base.cambia(creacion, crear_borrador=de_verdad):
            hilo = threading.Thread(target=lambda: dice(empieza(base.cliente(), llave), 201))
            hilo.start()
            hilo.join()
        return de_verdad(*lo_mio)
    limpia_frenos()
    with base.cambia(m, TOPE_CREAR_HORA=2):
        with base.cambia(creacion, crear_borrador=con_otro_en_medio):
            dice(empieza(c, llave), 200)
        dice(empieza(c), 201)
        assert empieza(c).status_code == 429


def prueba_42_enlaces_malos_a_la_vez():
    """Veinte enlaces malos cuentan veinte aunque lleguen todos juntos."""
    m = base.sitio()
    limpia_frenos()
    juntos, de_verdad = threading.Barrier(5, timeout=20), creacion.buscar_por_llave

    def con_los_demas(llave):
        juntos.wait()                   # los cinco ya pasaron el freno, y ninguno ha anotado su fallo
        return de_verdad(llave)
    with base.cambia(creacion, buscar_por_llave=con_los_demas):
        for _ in range(m.TOPE_ENLACES_MALOS // 5):
            dichos = []
            hilos = [threading.Thread(target=lambda: dichos.append(base.cliente().post("/api/familia/mirar", json={"llave": os.urandom(16).hex()}).status_code))
                     for _ in range(5)]
            [h.start() for h in hilos]
            [h.join() for h in hilos]
            assert dichos == [404] * 5, dichos
    assert base.cliente().post("/api/familia/mirar", json={"llave": os.urandom(16).hex()}).status_code == 429


# ==========================================
# UN NOMBRE CON CÓDIGO DENTRO
# ==========================================
class _Etiquetas(HTMLParser):
    """Lo que el navegador vería como etiqueta o como orden, no lo que está escrito."""

    def __init__(self, texto):
        super().__init__(convert_charrefs=True)
        self.malas, self.guion, self.guiones = [], False, []
        self.feed(texto)
        self.close()

    def handle_starttag(self, etiqueta, atributos):
        self.guion = etiqueta == "script"
        for nombre, valor in atributos:
            # Entre comillas es un texto que la página le pasa a una función: ahí no corre.
            corre = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", valor or "")
            if nombre == "zz" or "zz9()" in corre and (nombre.startswith("on") or corre.strip().lower().startswith("javascript:")):
                self.malas.append((etiqueta, nombre, (valor or "")[:80]))
        if etiqueta == "zz":
            self.malas.append((etiqueta, "", ""))

    def handle_endtag(self, etiqueta):
        self.guion = False

    def handle_data(self, datos):
        if self.guion:
            self.guiones.append(datos)


def _los_correos(antes):
    """Los dos correos que manda el sitio, armados de verdad y sin salir: a la familia y al dueño."""
    import notificaciones as n
    cartas = []

    class Cartero:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): pass
        def login(self, *a): pass
        def send_message(self, carta): cartas.append(carta)

    class YaMismo:
        def __init__(self, target, **k): self.start = target

    with base.cambia(n, SMTP_HOST="x", SMTP_USUARIO="x@example.com", SMTP_REMITENTE="x@example.com", SMTP_CLAVE="x", SMTP_PUERTO=587,
                     CORREO_DUENO="d@example.com", enviar_correo=base.enviar_correo_de_verdad), \
            base.cambia(n.smtplib, SMTP=Cartero), base.cambia(n.threading, Thread=YaMismo):
        n.avisar_nuevo_recuerdo(antes.id, "mensaje", MALO, MALO)
        n.avisar_dueno(f"Homenaje nuevo: {MALO}", MALO)
    assert len(cartas) == 2, "un nombre raro dejó a alguien sin su aviso"
    return cartas


MALO = "Ana</script><zz zz=1>\"' zz=2 onload=\"zz9()\" {{7*7}}<!--\r\nX-Malo: si"


def prueba_16_un_nombre_con_codigo_en_todo_el_sitio():
    """16. Con código en cada texto que alguien puede escribir, ninguna página, correo, encabezado ni dibujo lo toma por código."""
    m = base.sitio()
    todo = dict(nombre=MALO[:120], nombre_corto=MALO[:60], fechas=MALO, biografia=MALO, en_memoria_de=MALO, esposa=MALO, hijos=MALO, cancion_favorita=MALO,
                juego_favorito=MALO, contacto_nombre=MALO, contacto_telefono=MALO, notas_internas=MALO, mapa_lat="6.1", mapa_lng="-73.1",
                mapa_direccion=MALO, mapa_descripcion=MALO, plan="premium", estado_pago="pagado")
    paginas = 0
    with base.anota_avisos() as avisos:
        for familia in (True, False):
            for estado in ("publicado", "borrador") if familia else ("publicado",):
                h = siembra(estado, familia=familia, **dict(CON_CLAVE, **todo))
                with database.SessionLocal() as db:
                    for modelo, columnas in ((database.MensajeRecuerdo, ("autor", "texto")), (database.MomentoInolvidable, ("anio", "titulo", "descripcion")),
                                             (database.VelaEncendida, ("nombre", "mensaje")), (database.FamiliarArbol, ("nota", "nacimiento", "fallecimiento"))):
                        db.query(modelo).filter_by(perfil_id=h.id).update({c: MALO for c in columnas})
                    db.query(database.FamiliarArbol).filter_by(id=h.nieta_id).update({"nombre": MALO[:80]})
                    db.query(database.ComentarioFoto).filter_by(foto_id=h.foto_id).update({"texto": MALO})
                    db.commit()
                for papel, abre in p.PAPELES.items():
                    if papel == "llave" and not familia:
                        continue
                    c = abre(h)
                    for direccion in ("/", "/crear", "/familia", "/admin/", f"/perfil/{h.identificador}", f"/arbol/{h.identificador}/cuadro",
                                      f"/api/cuadro/{h.identificador}/vista", f"/api/homenajes/{h.identificador}", f"/api/arbol/{h.identificador}",
                                      f"/api/familiares/{h.identificador}", f"/api/velas_muro/{h.identificador}", f"/api/cuadro/{h.identificador}/pdf",
                                      "/api/admin/estadisticas", "/api/admin/moderacion", "/api/admin/respaldo"):
                        limpia_frenos()
                        r = c.get(direccion, follow_redirects=False)
                        assert r.status_code < 500, (papel, direccion, r.status_code)
                        assert "x-malo" not in r.headers and not [v for v in r.headers.values() if "\n" in v or "\r" in v], (papel, direccion)
                        tipo = r.headers.get("content-type", "")
                        if tipo.startswith("text/html"):
                            visto = _Etiquetas(r.text)
                            assert not visto.malas, (papel, direccion, visto.malas[:3])
                            assert "Ana49" not in r.text and "}}49" not in r.text
                            for guion in visto.guiones:
                                assert "<zz" not in guion, (papel, direccion, guion[max(0, guion.index("<zz") - 100):][:200])
                            paginas += 1
                        elif "svg" in tipo or "<svg" in r.text[:300]:
                            assert "<zz" not in r.text, (papel, direccion)
                if estado == "publicado" and familia:
                    dice(_json(extrano(), "POST", f"/dejar_mensaje/{h.identificador}", {"autor": MALO, "texto": MALO}), 200)
                    dice(_json(extrano(), "POST", f"/api/reportar/{h.identificador}", {"motivo": "otro", "texto": MALO, "telefono": "300"}), 200)
    assert paginas > 20, paginas
    assert len(avisos) == 1 and MALO.split("\r")[0] in avisos[0][1], avisos       # al dueño le llega escrito, y avisar_dueno lo escapa
    cartas = _los_correos(antes=siembra("publicado", familia=False, contacto_email="marta@example.com", **todo))
    for carta in cartas:
        assert "\n" not in str(carta["Subject"]) and carta["X-Malo"] is None and "Ana" in str(carta["Subject"])
        visto = _Etiquetas(carta.get_body(("html",)).get_content())
        assert not visto.malas and not visto.guiones, visto.malas[:3]
    print(f"           {paginas} páginas y {len(cartas)} correos")


def prueba_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el que no recibe caracteres nulos ni números de más."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_romper")
