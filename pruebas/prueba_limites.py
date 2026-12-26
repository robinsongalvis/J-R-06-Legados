"""Lo que cabe en cada plan y el plazo para pagar, por las rutas del sitio."""
import contextlib
import datetime
import os
import types

import base
import peticiones as p

import creacion
import database
import planes
from base import siembra
from peticiones import con_clave, con_llave, dice, en_el_panel, extrano, foto, limpia_frenos

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
NO_VIENE = "Esto no viene incluido en este homenaje. Si lo necesitas, escríbenos por WhatsApp."
MP4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + b"video de prueba" * 300
_van = [0]
MAPA = {"lat": "6.4436", "lng": "-73.3372", "direccion": "Cementerio", "descripcion": "", "privacidad": "publico"}


def _llena(h, cuantas):
    """Fotos ya guardadas, para no subirlas una por una."""
    with database.SessionLocal() as db:
        db.add_all([database.FotoGaleria(perfil_id=h.id, url_foto=base.nube.pon(f"{h.carpeta}/galeria/llena{i}"))
                    for i in range(cuantas)])
        db.commit()


def _galeria(h):
    with database.SessionLocal() as db:
        return [u for u, in db.query(database.FotoGaleria.url_foto).filter(
            database.FotoGaleria.perfil_id == h.id).order_by(database.FotoGaleria.id)]


def _suelta(n):
    """Una foto distinta de las otras: la misma dos veces no cuenta doble."""
    import io
    from PIL import Image
    salida = io.BytesIO()
    Image.new("RGB", (64, 48), (n * 7 % 256, n * 31 % 256, 90)).save(salida, format="JPEG")
    return salida.getvalue()


def _sube(cliente, ruta, h, *archivos, campo="archivos"):
    limpia_frenos()
    return cliente.post(f"/{ruta}/{h.identificador}",
                        files=[(campo, (f"f{i}.jpg", d, "image/jpeg")) for i, d in enumerate(archivos)])


def _homenaje(cliente, h):
    return dice(cliente.get(f"/api/homenajes/{h.identificador}"), 200)


def _de_la_pagina(cliente, h):
    r = cliente.get(f"/perfil/{h.identificador}")
    dice(r, 200)
    return r.context["homenaje"]


# ==========================================
# LO QUE CABE
# ==========================================
def prueba_26_las_fotos_y_las_portadas_que_caben():
    """26. La foto 31 y dos portadas en básico, la 151 y cinco en premium. Las que estaban quedan."""
    base.sitio()
    for plan, fotos, portadas, dice_portadas in (("basico", 30, 1, "Cabe 1 foto. Quita 1 para seguir."),
                                                 ("premium", 150, 4, "Caben 4. Quita 1 para seguir.")):
        h = siembra("publicado", con_todo=False, plan=plan)
        c = con_llave(h)
        _llena(h, fotos - 1)
        assert _homenaje(c, h)["fotos_que_caben"] == 1
        dice(_sube(c, "subir_fotos", h, _suelta(1)), 200)
        estaban = _galeria(h)
        assert len(estaban) == fotos and _homenaje(c, h)["fotos_que_caben"] == 0
        dice(_sube(c, "subir_fotos", h, _suelta(2)), 400,
             f"Este homenaje ya tiene las {fotos} fotos que caben. Puedes borrar una para poner otra.")
        assert _galeria(h) == estaban

        dice(_sube(c, "cambiar_foto_portada", h, *[_suelta(n) for n in range(portadas)]), 200)
        puestas = base.fila(h.id).foto_portada
        assert len(puestas.split(",")) == portadas == _homenaje(c, h)["portadas_que_caben"]
        dice(_sube(c, "cambiar_foto_portada", h, *[_suelta(n) for n in range(10, 11 + portadas)]), 400, dice_portadas)
        assert base.fila(h.id).foto_portada == puestas


def prueba_27_lo_que_no_trae_el_basico():
    """27. Audio, mapa, tema, video de portada y el árbol para imprimir. En premium y en uno de antes, todo pasa."""
    base.sitio()

    def todo(cliente, h):
        limpia_frenos()
        cual = h.identificador
        return [
            cliente.post(f"/subir_audio_voz/{cual}", files={"archivo": ("voz.m4a", p.M4A, "audio/mp4")}),
            cliente.put(f"/api/mapa/{cual}", json=MAPA),
            cliente.put(f"/api/tema/{cual}", json={"tema": "jardin"}),
            _sube(cliente, "cambiar_foto_portada", h, MP4),
            extrano().get(f"/arbol/{cual}/cuadro", follow_redirects=False),
            extrano().get(f"/api/cuadro/{cual}/vista"),
            extrano().get(f"/api/cuadro/{cual}/pdf"),
        ]

    basico = siembra("publicado")
    antes = base.fila(basico.id)
    contesta = todo(con_llave(basico), basico)
    assert [r.status_code for r in contesta] == [403, 403, 403, 400, 302, 403, 403], [r.text[:90] for r in contesta]
    for i in (0, 1, 2, 5, 6):
        dice(contesta[i], 403, NO_VIENE)
    dice(contesta[3], 400, "Aquí van fotos. Escoge una foto, por favor.")
    assert contesta[4].headers["location"] == f"/perfil/{basico.identificador}"
    ahora = base.fila(basico.id)
    assert [getattr(ahora, x) for x in ("audio_voz", "mapa_lat", "tema_visual", "foto_portada")] == \
        [getattr(antes, x) for x in ("audio_voz", "mapa_lat", "tema_visual", "foto_portada")]
    dice(con_llave(basico).put(f"/api/tema/{basico.identificador}", json={"tema": "noche"}), 200)     # el de siempre, sí

    premium = siembra("publicado", plan="premium")
    viejo = siembra("publicado", familia=False, **p.CON_CLAVE)
    for h, cliente in ((premium, con_llave(premium)), (viejo, con_clave(viejo))):
        contesta = todo(cliente, h)
        assert [r.status_code for r in contesta] == [200] * 7, [(r.status_code, r.text[:120]) for r in contesta]
        assert contesta[6].content.startswith(b"%PDF")
        fila = base.fila(h.id)
        assert fila.audio_voz and fila.mapa_lat == "6.4436" and fila.tema_visual == "jardin"
        assert "/video/upload/" in fila.foto_portada


def _en_otro(funcion, **variables):
    """Corre una función de este archivo como si el sitio se hubiera reiniciado con esas variables."""
    _van[0] += 1000                 # la base es la misma: que no siembre dos homenajes con el mismo código
    hecho = base.en_otro_proceso(f"import prueba_limites as t; base._cuenta[0] = {_van[0]}; t.{funcion}(); print('LISTO')",
                                 **variables)
    assert hecho.returncode == 0 and "LISTO" in hecho.stdout, hecho.stderr[-3000:]


def prueba_28_otros_numeros_sin_tocar_plantillas():
    """28. Se reinicia con FOTOS_BASICO=12 y FUNCIONES_BASICO=mapa, y todo lo dice y lo cumple."""
    base.sitio()
    _en_otro("_con_doce_fotos", FOTOS_BASICO="12", FUNCIONES_BASICO="mapa")


def _con_doce_fotos():
    base.sitio()
    h = siembra("publicado", con_todo=False)
    c = con_llave(h)
    _llena(h, 11)
    dice(_sube(c, "subir_fotos", h, _suelta(1)), 200)
    dice(_sube(c, "subir_fotos", h, _suelta(2)), 400,
         "Este homenaje ya tiene las 12 fotos que caben. Puedes borrar una para poner otra.")
    dice(c.put(f"/api/mapa/{h.identificador}", json=MAPA), 200)
    dice(c.put(f"/api/tema/{h.identificador}", json={"tema": "jardin"}), 403, NO_VIENE)

    solo_mapa = {f: f == "mapa" for f in planes.FUNCIONES}
    r = extrano().get("/crear")
    dice(r, 200)
    legados = r.context["legados"]
    assert legados["topes"]["fotos"] == 12 and legados["funciones"] == solo_mapa, legados
    assert legados["planes"][0]["fotos"] == 12 and legados["planes"][0]["incluye"] == [planes.FUNCIONES["mapa"]]
    for homenaje in (_de_la_pagina(c, h), _homenaje(c, h)):
        assert homenaje["funciones"] == solo_mapa and homenaje["fotos_que_caben"] == 0, homenaje
    assert _de_la_pagina(c, h)["topes"]["fotos"] == 12
    assert _de_la_pagina(c, h)["planes"][0]["fotos"] == 12


def prueba_29_sin_precio():
    """29. Con PRECIO_BASICO=0 no se ofrecen planes ni se cobra, y nadie se deja de ver por no pagar."""
    base.sitio()
    h = siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40))
    dice(extrano().get(f"/perfil/{h.identificador}"), 404)
    _en_otro("_sin_precio", PRECIO_BASICO="0")
    dice(extrano().get(f"/perfil/{h.identificador}"), 404)


def _sin_precio():
    base.sitio()
    r = extrano().get("/")
    dice(r, 200)
    assert (r.context["legados"]["planes"], r.context["legados"]["textoPrecio"]) == ([], "")
    h = siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40))
    dice(extrano().get(f"/perfil/{h.identificador}"), 200)
    for homenaje in (_de_la_pagina(con_llave(h), h), _homenaje(con_llave(h), h)):
        assert homenaje["a_la_vista"] is True and homenaje.get("planes", []) == []
        assert homenaje["pago"] == {"estado": "pendiente", "plan_nombre": "Básico", "valor_texto": "", "precio_largo": "", "hasta": None,
                                    "pagado_hasta": None, "pagado_texto": "", "vencido": False, "al_vencer": "", "subir": None, "whatsapp": "",
                                    "renovar": "", "trae": None}
        assert "/q/" in homenaje["direccion_qr"], "sin nada que cobrar, el código se entrega al publicar"
    ficha, = [f for f in dice(en_el_panel().get("/api/admin/estadisticas"), 200)["perfiles"]
              if f["identificador"] == h.identificador]
    assert ficha["a_la_vista"] is True and ficha["pagar_hasta"] is None and ficha["plazo_texto"] == ""


def prueba_los_mensajes_que_caben_en_un_dia():
    """Un homenaje recibe hasta cierto número de mensajes al día, vengan de donde vengan. Los de ayer y los de otro no cuentan."""
    main = base.sitio()
    h, otro = siembra("publicado", con_todo=False), siembra("publicado", con_todo=False)
    with database.SessionLocal() as db:
        db.add(database.MensajeRecuerdo(autor="Ana", texto="De ayer", perfil_id=h.id,
                                        fecha_creacion=datetime.datetime.utcnow() - datetime.timedelta(days=2)))
        db.commit()

    def deja(cual):
        limpia_frenos()             # el de por minuto es otro
        return extrano().post(f"/dejar_mensaje/{cual.identificador}", json={"autor": "Luis", "texto": "Aquí estamos"})
    with base.cambia(main, TOPE_MENSAJES_DIA=3):
        for _ in range(3):
            dice(deja(h), 200)
        dice(deja(h), 429, "Hoy ya llegaron muchos mensajes a este homenaje. Inténtalo mañana.")
        dice(deja(otro), 200)
    with database.SessionLocal() as db:
        assert db.query(database.MensajeRecuerdo).filter_by(perfil_id=h.id).count() == 4


# ==========================================
# EL PLAZO
# ==========================================
@contextlib.contextmanager
def _reloj(*momento):
    """El sitio cree que en Colombia es esa hora."""
    fija = datetime.datetime(*momento) + datetime.timedelta(hours=5)

    class Reloj(datetime.datetime):
        @classmethod
        def utcnow(cls):
            return cls(*fija.timetuple()[:6])

        @classmethod
        def now(cls, tz=None):
            return cls.utcnow() if tz is None else cls.utcnow().replace(tzinfo=datetime.timezone.utc).astimezone(tz)

    otro = types.SimpleNamespace(**{n: getattr(datetime, n) for n in ("timedelta", "date", "time", "timezone", "tzinfo")})
    otro.datetime = Reloj
    with base.cambia(base.sitio(), datetime=otro), base.cambia(planes, datetime=otro), base.cambia(creacion, datetime=otro):
        yield


def prueba_30_quince_dias_de_plazo():
    """30. Publicado el 24 de diciembre a las 23:30: a la vista hasta el 8 de enero a las 23:59, y el 9 ya no."""
    base.sitio()
    limpia_frenos()
    suyo = base.cliente()
    with _reloj(2026, 12, 24, 23, 30):
        cual = dice(p.empieza(suyo), 201)["identificador"]
        listo = dice(p.publica(suyo, cual), 200)
        assert listo["pago"]["hasta"] == "2027-01-08", listo["pago"]
    cual = listo["identificador"]
    pagina, abre = f"/perfil/{cual}", {"X-Family-Pin": "Clavel 1948"}

    def se_puede_cambiar(cliente, texto):
        limpia_frenos()
        dice(cliente.get(pagina), 200)
        dice(cliente.patch(f"/api/homenajes/{cual}", json={"biografia": texto}), 200)
        assert p.el_de(cual).biografia == texto

    with _reloj(2027, 1, 8, 23, 59):
        dice(extrano().get(pagina), 200)
    with _reloj(2027, 1, 9, 0, 1):
        r = extrano().get(pagina)
        dice(r, 404)
        assert "Rosalba" not in r.text, "ni siquiera dice de quién es"
        dice(extrano().post(f"/dejar_mensaje/{cual}", json={"autor": "Luis", "texto": "Hola"}), 404, p.NO_ESTA)
        se_puede_cambiar(suyo, "Con el enlace privado.")
        se_puede_cambiar(base.cliente(headers=abre), "Con la clave.")
        assert dice(suyo.get(f"/api/homenajes/{cual}"), 200)["a_la_vista"] is False
        assert p.el_de(cual).estado == "publicado", "no se guardó nada: se calcula cada vez"


def prueba_32_volver_a_mostrar_uno_vencido():
    """32. Se puede ocultar y volver a mostrar, pero sigue sin verse hasta que se pague."""
    base.sitio()
    limpia_frenos()
    h = siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40))
    c = con_llave(h)
    for orden, estado in (("guardar", "guardado"), ("mostrar", "publicado")):
        listo = dice(c.post(f"/api/homenajes/{h.identificador}/{orden}"), 200)
        assert (listo["estado"], listo["a_la_vista"]) == (estado, False), listo
        dice(extrano().get(f"/perfil/{h.identificador}"), 404)


def prueba_34_cambiar_de_plan():
    """34. Sin pagar se puede; ya pago, no; y tampoco a uno donde no caben sus 31 fotos."""
    base.sitio()

    def pide(h, plan):
        limpia_frenos()
        return con_llave(h).patch(f"/api/homenajes/{h.identificador}", json={"plan": plan, "biografia": "Otra historia."})

    h = siembra("publicado", con_todo=False)
    dice(pide(h, "premium"), 200)
    assert (base.fila(h.id).plan, base.fila(h.id).biografia) == ("premium", "Otra historia.")
    dice(pide(h, "basico"), 200)

    pago = siembra("publicado", con_todo=False, estado_pago="pagado")
    lleno = siembra("publicado", con_todo=False, plan="premium")
    _llena(lleno, 31)
    for h, texto in ((pago, "El plan de este homenaje ya quedó acordado. Para cambiarlo, escríbenos."),
                     (lleno, "Este homenaje ya tiene cosas que no caben en ese plan. Escríbenos y te ayudamos.")):
        antes, otro = vars(base.fila(h.id)).copy(), "premium" if h is pago else "basico"
        dice(pide(h, otro), 409, texto)
        ahora = vars(base.fila(h.id))
        assert {k: v for k, v in ahora.items() if k[0] != "_"} == {k: v for k, v in antes.items() if k[0] != "_"}
    assert len(_galeria(lleno)) == 31
    sin_llave = siembra("publicado", con_todo=False, **p.CON_CLAVE)
    dice(con_clave().patch(f"/api/homenajes/{sin_llave.identificador}", json={"plan": "premium"}), 403)


def prueba_36_uno_de_antes_sin_pagar():
    """36. Un memorial de antes, pendiente y de hace un año: a la vista, sin límites y sin una palabra de pago."""
    base.sitio()
    hace_un_ano = datetime.datetime.utcnow() - datetime.timedelta(days=366)
    h = siembra("", familia=False, fecha_creacion=hace_un_ano, **p.CON_CLAVE)
    _llena(h, 160)
    c = con_clave()
    dice(extrano().get(f"/perfil/{h.identificador}"), 200)
    dice(_sube(c, "subir_fotos", h, _suelta(5)), 200)
    dice(_sube(c, "cambiar_foto_portada", h, *[_suelta(n) for n in range(4)]), 200)
    assert len(_galeria(h)) == 163 and len(base.fila(h.id).foto_portada.split(",")) == 4
    for homenaje in (_de_la_pagina(c, h), _homenaje(c, h), _de_la_pagina(en_el_panel(), h)):
        assert homenaje["a_la_vista"] is True and homenaje["fotos_que_caben"] is None and homenaje["pago"] is None
        assert homenaje["portadas_que_caben"] == 4 and homenaje["plan"] == "" and all(homenaje["funciones"].values()), homenaje
    ficha, = [f for f in dice(en_el_panel().get("/api/admin/estadisticas"), 200)["perfiles"]
              if f["identificador"] == h.identificador]
    assert ficha["estado_pago"] == "pendiente" and ficha["a_la_vista"] is True and ficha["pagar_hasta"] is None


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_limites")
