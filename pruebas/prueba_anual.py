"""Los dos planes se pagan cada año: la fecha, renovar, quedar en pausa, y el código que se entrega con el pago. Por las rutas del sitio."""
import datetime
import os
import types
from urllib.parse import unquote

import base
import peticiones as p

import creacion
import database
import planes
from base import siembra
from peticiones import con_clave, con_llave, dice, en_el_panel, extrano, limpia_frenos

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
CONTACTO = {"contacto_nombre": "Marta Díaz", "contacto_telefono": "300 123 4567", "contacto_email": "", "notas_internas": ""}
AL_PAGAR = "Te lo entregamos cuando se reciba el pago."
TODAVIA_NO = "El código para la placa todavía no está listo."
NO_VIENE = "Esto no viene incluido en este homenaje. Si lo necesitas, escríbenos por WhatsApp."
OTRO_CAMBIO = "Este homenaje cambió hace un momento."
NO_VENCE = "Este homenaje no se vence: no hay nada que renovar."
PLAZO = planes.DIAS_PARA_PAGAR


def _hoy():
    return creacion.dia_colombia()


def _dias(cuantos):
    return _hoy() + datetime.timedelta(days=cuantos)


def _ficha(panel, h):
    todos = dice(panel.get("/api/admin/estadisticas"), 200)["perfiles"]
    return next(f for f in todos if f["identificador"] == base.fila(h.id).identificador)


def _gestion(panel, h, **cambios):
    return dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=dict(CONTACTO, **cambios)), 200)


def _renueva(panel, h, vista):
    return panel.put(f"/api/admin/renovar/{h.identificador}", json={"hasta": vista if isinstance(vista, str) else vista.isoformat()})


def _hasta(h):
    return base.fila(h.id).pagado_hasta


def _pon(h, **columnas):
    with database.engine.begin() as conn:
        conn.execute(database.PerfilDifunto.__table__.update().where(database.PerfilDifunto.id == h.id).values(**columnas))


def _pagado(plan, faltan, **mas):
    """Uno publicado y pagado, al que le faltan esos días para vencerse."""
    return siembra("publicado", plan=plan, estado_pago="pagado", pagado_hasta=_dias(faltan), **mas)


# ==========================================
# HASTA CUÁNDO QUEDA PAGADO
# ==========================================
def prueba_al_pagar_se_pone_la_fecha():
    """A un año, en día de Colombia, en los dos planes. Guardar otra vez no la mueve; Pendiente y Cortesía la vacían."""
    panel, un_anio = en_el_panel(), planes.sumar_meses(_hoy(), 12)
    for plan, precio in (("basico", "$50.000 al año"), ("premium", "$90.000 al año")):
        h = siembra("publicado", plan=plan)
        assert _hasta(h) is None and _ficha(panel, h)["pagado_hasta"] is None
        r = _gestion(panel, h, estado_pago="pagado")
        assert _hasta(h) == un_anio, plan
        assert (r["pagado_hasta"], r["vence_texto"], r["por_renovar"]) == (un_anio.isoformat(), f"Pagado hasta el {planes.fecha_texto(un_anio)}", False)
        assert r["whatsapp_recibido"].startswith("https://wa.me/573001234567?text=")
        f = _ficha(panel, h)
        assert {c: f[c] for c in r if c in f} == {c: r[c] for c in r if c in f}, "la ventana y la lista dicen lo mismo"
        assert (f["precio_largo"], f["renovar_texto"], f["plan"], f["plan_escogido"]) == (precio, "Renovó: un año más", plan, True)

        otra = _dias(100)
        _pon(h, pagado_hasta=otra)
        for cambios in (dict(estado_pago="pagado"), dict(estado_pago="pagado", plan=plan), dict(plan=plan), {}, dict(notas_internas="ok")):
            _gestion(panel, h, **cambios)
            assert _hasta(h) == otra, (plan, cambios)

        for cambios in (dict(estado_pago="pendiente"), dict(estado_pago="cortesia")):
            _gestion(panel, h, estado_pago="pagado")
            assert _hasta(h) is not None, (plan, cambios)
            r = _gestion(panel, h, **cambios)
            assert _hasta(h) is None and (r["pagado_hasta"], r["vence_texto"]) == (None, ""), (plan, cambios)

    sin_escoger = siembra("publicado", plan="")
    _gestion(panel, sin_escoger, estado_pago="pagado")
    assert _hasta(sin_escoger) == un_anio, "sin escoger se cobra como Básico"


def prueba_cambiar_de_plan_no_mueve_la_fecha():
    """Paga la diferencia y sigue hasta el mismo día: de Básico a Premium, al revés, al día, en plazo o en pausa."""
    panel = en_el_panel()
    for de, a in (("basico", "premium"), ("premium", "basico")):
        for faltan in (200, 5, -5, -PLAZO - 5):
            h = _pagado(de, faltan, con_todo=False)
            for cambios in (dict(plan=a), dict(plan=de, estado_pago="pagado"), dict(plan=a, estado_pago="pagado")):
                r = _gestion(panel, h, **cambios)
                assert _hasta(h) == _dias(faltan) and r["pagado_hasta"] == _dias(faltan).isoformat(), (de, faltan, cambios)
            assert base.fila(h.id).plan == a and creacion.a_la_vista(base.fila(h.id)) is (faltan >= -PLAZO), (de, faltan)
    # En la misma orden, pagar y escoger el otro plan: un año, una sola vez.
    h = siembra("publicado", plan="basico", con_todo=False)
    _gestion(panel, h, plan="premium", estado_pago="pagado")
    assert _hasta(h) == planes.sumar_meses(_hoy(), 12)
    # Uno que quedó pagado y sin fecha no la gana por guardar.
    for plan in ("basico", "premium"):
        sin_fecha = siembra("publicado", plan=plan, estado_pago="pagado", con_todo=False)
        _gestion(panel, sin_fecha, estado_pago="pagado", plan=plan)
        assert _hasta(sin_fecha) is None and not _ficha(panel, sin_fecha)["por_renovar"], plan


def prueba_al_renovar_puede_escoger_el_otro_plan():
    """El dueño le cambia el plan y lo renueva: la fecha solo la mueve renovar, y se cobra el plan nuevo."""
    panel = en_el_panel()
    for faltan, nueva in ((10, planes.sumar_meses(_dias(10), 12)), (-PLAZO - 1, planes.sumar_meses(_hoy(), 12))):
        h = _pagado("basico", faltan, con_todo=False)
        _gestion(panel, h, plan="premium")
        f = _ficha(panel, h)
        assert f["pagado_hasta"] == _dias(faltan).isoformat() and "Premium son $90.000 al año" in unquote(f["whatsapp_renovar"]), f
        dice(_renueva(panel, h, _dias(faltan)), 200)
        assert (_hasta(h), base.fila(h.id).plan) == (nueva, "premium"), faltan


def prueba_a_quien_no_le_vence():
    """Los que hizo el dueño y los publicados antes de ANUAL_DESDE no reciben fecha nunca. Uno sin publicar, sí."""
    panel = en_el_panel()
    de_antes = siembra("publicado", familia=False)
    _gestion(panel, de_antes, estado_pago="pagado")
    primero = siembra("publicado", plan="premium", publicado_en=datetime.datetime(2026, 1, 1, 4, 59))      # 31 de diciembre en Colombia
    _gestion(panel, primero, estado_pago="pagado")
    assert _hasta(de_antes) is None and _hasta(primero) is None
    assert _ficha(panel, primero)["precio_largo"] == "$90.000, un solo pago"
    primero_basico = siembra("publicado", plan="basico", publicado_en=datetime.datetime(2026, 1, 1, 4, 59))
    _gestion(panel, primero_basico, estado_pago="pagado")
    _gestion(panel, primero_basico, plan="premium")
    assert _hasta(primero_basico) is None, "cambiar de plan tampoco se la pone"
    for h in (de_antes, primero, primero_basico):
        dice(_renueva(panel, h, _hoy()), 409, NO_VENCE)
    limite = siembra("publicado", plan="premium", publicado_en=datetime.datetime(2026, 1, 1, 5, 0))
    for h in (limite, siembra("borrador", plan="premium"), siembra("borrador", plan="basico")):
        _gestion(panel, h, estado_pago="pagado")
        assert _hasta(h) == planes.sumar_meses(_hoy(), 12), h


def prueba_el_29_de_febrero():
    """Pagado un 29 de febrero vence el 28, y al renovar sigue en el 28. El día es el de Colombia, no el de UTC."""
    h = siembra("publicado", plan="premium")
    datos = (h.id, "Marta Díaz", "300 123 4567", "", "")
    creacion.anotar_gestion(*datos, estado_pago="pagado", ahora=datetime.datetime(2028, 3, 1, 4, 30))      # 29 a las 11:30 de la noche
    assert _hasta(h) == datetime.date(2029, 2, 28)
    assert creacion.renovar(h.id, datetime.date(2029, 2, 28), ahora=datetime.datetime(2029, 2, 1)) == datetime.date(2030, 2, 28) == _hasta(h)
    creacion.anotar_gestion(*datos, estado_pago="pendiente")
    creacion.anotar_gestion(*datos, estado_pago="pagado", ahora=datetime.datetime(2028, 3, 1, 5, 0))       # ya es 1 de marzo
    assert _hasta(h) == datetime.date(2029, 3, 1)


# ==========================================
# RENOVAR
# ==========================================
def prueba_renovar():
    """Al día o en el plazo, un año desde la fecha que tenía; ya en pausa, desde hoy. Dos toques a la vez suman uno solo. En los dos planes."""
    panel = en_el_panel()
    for plan in ("basico", "premium"):
        for faltan in (30, 10, 0, -3, -PLAZO, -PLAZO - 1, -40, -400):
            en_pausa = faltan < -PLAZO
            h, nueva = _pagado(plan, faltan, con_todo=False), planes.sumar_meses(_hoy() if en_pausa else _dias(faltan), 12)
            assert extrano().get(f"/perfil/{h.identificador}").status_code == (404 if en_pausa else 200), (plan, faltan)
            for r in p.dos_a_la_vez(lambda: _renueva(panel, h, _dias(faltan)), lambda: _renueva(en_el_panel(), h, _dias(faltan))):
                r = dice(r, 200)
                assert (r["mensaje"], r["pagado_hasta"], r["por_renovar"]) == (f"Queda pagado hasta el {planes.fecha_texto(nueva)}", nueva.isoformat(), False)
            dice(_renueva(panel, h, _dias(faltan)), 200)
            assert _hasta(h) == nueva, (plan, faltan)
            limpia_frenos()
            dice(extrano().get(f"/perfil/{h.identificador}"), 200)       # se abre en ese mismo momento
        # Con otra fecha en pantalla no suma: es que algo cambió y hay que mirar otra vez.
        r = _renueva(panel, h, _dias(3))
        dice(r, 409)
        assert r.json()["detail"].startswith(OTRO_CAMBIO) and _hasta(h) == nueva, r.text

    for mala in ("", "mañana", "2027-13-45", "9999-12-31"):
        dice(_renueva(panel, h, mala), 400, "No pudimos leer lo que enviaste. Inténtalo otra vez.")
    for plan in ("basico", "premium"):
        for datos in ({}, dict(estado_pago="cortesia"), dict(estado_pago="pagado"), dict(estado_pago="pendiente", pagado_hasta=_hoy())):
            otro = siembra("publicado", plan=plan, **datos)
            dice(_renueva(panel, otro, _hoy()), 409, NO_VENCE)
            assert _hasta(otro) == datos.get("pagado_hasta"), datos
    dice(panel.put("/api/admin/renovar/no-existe", json={"hasta": "2027-01-01"}), 404, p.NO_ESTA)
    for cliente in (extrano(), con_llave(h)):
        dice(_renueva(cliente, h, _hasta(h)), 401)


def prueba_renovar_no_cambia_nada_mas():
    """Ni al ponerse en pausa ni al renovar se toca otra cosa: solo la fecha."""
    h = _pagado("basico", -PLAZO - 5)
    antes = base.vuelca()
    dice(_renueva(en_el_panel(), h, _dias(-PLAZO - 5)), 200)
    ahora = base.vuelca()
    assert {(t, k, c) for t in antes for k, f in antes[t].items() for c in f if ahora[t][k][c] != f[c]} == {("perfiles", (h.id,), "pagado_hasta")}


def prueba_por_renovar_en_el_panel():
    """El filtro: a 30 días o menos de vencer, o ya vencidos. El que está en pausa lo dice claro y sigue ahí."""
    panel = en_el_panel()
    for plan, precio in (("basico", 50000), ("premium", 90000)):
        for faltan, si, texto in ((31, False, f"Pagado hasta el {planes.fecha_texto(_dias(31))}"), (30, True, "Pagado hasta el "), (0, True, "Pagado hasta el "),
                                  (-5, True, "Quedan 10 días para renovar"), (-PLAZO, True, "Hoy es el último día para renovar"),
                                  (-PLAZO - 1, True, "Se venció hace 16 días: solo lo ve la familia"), (-60, True, "Se venció hace 60 días: solo lo ve la familia")):
            f = _ficha(panel, _pagado(plan, faltan, con_todo=False))
            assert (f["por_renovar"], bool(f["whatsapp_renovar"]), f["renovar_texto"]) == (si, si, "Renovó: un año más"), (faltan, f)
            assert (f["plan"], f["precio"], f["a_la_vista"], f["pagar_hasta"], f["plazo_texto"]) == (plan, precio, faltan >= -PLAZO, None, ""), f
            assert texto in f["vence_texto"], f["vence_texto"]


# ==========================================
# CUANDO SE VENCE
# ==========================================
def _con_todo(faltan, plan="premium"):
    """Uno pagado con voz, mapa, color, video en la portada y 33 fotos."""
    h = _pagado(plan, faltan, mapa_lat="6.4436", mapa_lng="-73.3372", mapa_privacidad="publico", tema_visual="jardin", **p.CON_CLAVE)
    with database.SessionLocal() as db:
        db.add_all([database.FotoGaleria(perfil_id=h.id, url_foto=base.nube.pon(f"{h.carpeta}/galeria/v{i}")) for i in range(31)])
        fila = db.get(database.PerfilDifunto, h.id)
        fila.foto_portada += "," + base.nube.pon(f"{h.carpeta}/portadas/v", "video").rpartition(".")[0] + ".mp4"
        db.commit()
    return h


TODO = (True, "jardin", True, True, [False, False, True], True, True, 33)


def _mira(cliente, h):
    """Lo que se ve en la página de lo que trae el Premium, y cuántas fotos."""
    limpia_frenos()
    r = cliente.get(f"/perfil/{h.identificador}")
    dice(r, 200)
    c, mapa = r.context, dice(cliente.get(f"/api/mapa_coords/{h.identificador}"), 200)
    with database.SessionLocal() as db:
        fotos = [u for u, in db.query(database.FotoGaleria.url_foto).filter_by(perfil_id=h.id)]
    return (bool(c["audio_voz"]), c["tema_visual"], bool(c["tiene_mapa"]), bool(mapa["lat"]), [x["es_video"] for x in c["portadas"]],
            'id="audioVoz"' in r.text, "6.4436" in r.text, len([1 for foto in fotos if foto in r.text]))


def _sin_cambios(antes):
    """No se borró ni se cambió nada: solo corren las cuentas de las visitas."""
    ahora = base.vuelca()
    for tabla in ("perfiles", "fotos_galeria", "familiares_arbol", "mensajes_recuerdo", "velas_encendidas"):
        assert antes[tabla].keys() <= ahora[tabla].keys(), "no se borró nada en " + tabla
        cambio = {x for k, f in antes[tabla].items() for x in f if f[x] != ahora[tabla][k][x]}
        assert cambio <= {"visitas", "ultima_visita", "interacciones_hoy", "dia_interacciones"}, (tabla, cambio)


def prueba_en_pausa_adentro_no_cambia_nada():
    """Pasado el plazo las visitas no entran. La familia lo ve completo y lo puede seguir cambiando. No baja de plan. Al renovar se abre."""
    a_tiempo, vencido = _con_todo(-PLAZO), _con_todo(-PLAZO - 1)
    assert _mira(extrano(), a_tiempo) == TODO, "el último día del plazo todavía no cambia nada"
    guardado = base.vuelca()
    dice(extrano().get(f"/perfil/{vencido.identificador}"), 404)
    for familia in (con_clave(vencido), con_llave(vencido), en_el_panel()):
        assert _mira(familia, vencido) == TODO
    _sin_cambios(guardado)

    c = con_llave(vencido)
    suyo = dice(c.get(f"/api/homenajes/{vencido.identificador}"), 200)
    assert (suyo["plan"], suyo["estado"], suyo["a_la_vista"], suyo["fotos_que_caben"], suyo["audio_cabe"]) == ("premium", "publicado", False, 150 - 33, True)
    assert suyo["direccion_qr"].endswith("/q/" + base.fila(vencido.id).codigo_qr) and all(suyo["funciones"].values())
    pago = suyo["pago"]
    assert (pago["estado"], pago["vencido"], pago["subir"], pago["whatsapp"], pago["hasta"]) == ("pagado", True, None, "", None)
    assert pago["renovar"].startswith("https://wa.me/") and pago["pagado_texto"] == "Se venció hace 16 días: solo lo ve la familia"
    dice(c.put(f"/api/tema/{vencido.identificador}", json={"tema": "noche"}), 200)
    dice(c.put(f"/api/tema/{vencido.identificador}", json={"tema": "jardin"}), 200)

    codigo = base.fila(vencido.id).codigo_qr
    dice(_renueva(en_el_panel(), vencido, _hasta(vencido)), 200)
    assert _mira(extrano(), vencido) == TODO and base.fila(vencido.id).codigo_qr == codigo


# ==========================================
# EN PAUSA: QUIÉN ENTRA Y A QUÉ
# ==========================================
def _puertas(h):
    """Por donde una visita puede llegar a algo de un homenaje: {qué: (método, dirección, lo que manda)}."""
    i = h.identificador
    return {
        "la página": ("GET", f"/perfil/{i}", None), "las velas": ("GET", f"/api/velas_muro/{i}", None),
        "una vela": ("POST", f"/api/encender_vela/{i}", None),
        "una vela con nombre": ("POST", f"/api/velas_muro/{i}", {"nombre": "Ana", "mensaje": "Una luz", "duracion": "24"}),
        "un mensaje": ("POST", f"/dejar_mensaje/{i}", {"autor": "Luis", "texto": "Te recordamos."}),
        "un corazón al mensaje": ("POST", f"/likear_mensaje/{h.mensaje_id}", None),
        "un corazón a la foto": ("POST", f"/api/likear_foto/{h.foto_id}", None),
        "un comentario en la foto": ("POST", f"/api/comentar_foto/{h.foto_id}", {"texto": "Qué bonita."}),
        "el árbol": ("GET", f"/api/arbol/{i}", None), "los familiares": ("GET", f"/api/familiares/{i}", None),
        "el árbol en papel": ("GET", f"/arbol/{i}/cuadro", None), "el mapa": ("GET", f"/api/mapa_coords/{i}", None),
        "el código": ("GET", f"/generar_qr/{i}", None), "los datos": ("GET", f"/api/homenajes/{i}", None),
    }


def prueba_en_pausa_quien_entra():
    """Una visita no pasa por ninguna puerta y le contesta igual que uno que no existe. Con la clave, con la llave y desde el panel, todas abren."""
    casos = {"básico": lambda: _pagado("basico", -PLAZO - 3, **p.CON_CLAVE), "premium": lambda: _pagado("premium", -PLAZO - 3, **p.CON_CLAVE),
             "nunca pagó": lambda: siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40), **p.CON_CLAVE)}

    def igual(r):
        return r.status_code, r.content, sorted((k, v) for k, v in r.headers.items() if k != "date")
    nadie = siembra("borrando")
    base_nadie = types.SimpleNamespace(identificador="no-existe-nunca", mensaje_id=987654, foto_id=987654)
    for cual, hace in casos.items():
        h, suyo = hace(), None
        antes = base.vuelca()
        for que, (metodo, direccion, manda) in _puertas(h).items():
            limpia_frenos()
            r = extrano().request(metodo, direccion, json=manda)
            otro = extrano().request(metodo, _puertas(base_nadie)[que][1], json=manda)
            assert r.status_code == 404 and igual(r) == igual(otro), (cual, que, r.status_code, r.text[:200])
        assert base.vuelca() == antes, "de una visita no queda nada, ni la cuenta"
        for papel in ("clave", "llave", "panel"):
            for que, (metodo, direccion, manda) in _puertas(h).items():
                limpia_frenos()
                r = p.PAPELES[papel](h).request(metodo, direccion, json=manda, follow_redirects=False)
                # El árbol en papel lo trae el Premium: en Básico la familia vuelve a su página, como siempre.
                espera = (302,) if que == "el árbol en papel" and cual != "premium" and papel != "panel" else (200, 201)
                assert r.status_code in espera, (cual, papel, que, r.status_code, r.text[:200])
        with database.SessionLocal() as db:
            assert db.query(database.MensajeRecuerdo).filter_by(perfil_id=h.id, autor="Luis").count() > 3, "la familia sí puede dejar mensajes"
    assert base.fila(nadie.id) is not None


def prueba_en_pausa_no_se_muestra_por_otros_lados():
    """Ni la foto del enlace, ni quien lo busca para entrar, ni el árbol de otro homenaje, ni un buscador cuentan que existe."""
    for plan in ("basico", "premium"):
        h = _pagado(plan, -PLAZO - 1, nombre="Nombre Escondido", **p.CON_CLAVE)
        otro = siembra("publicado", con_todo=False)
        with database.SessionLocal() as db:
            db.add(database.FamiliarArbol(nombre="Su mamá", relacion="Madre", perfil_id=otro.id, memorial_id=h.identificador))
            db.commit()

        def enlaces():
            limpia_frenos()
            return [f["memorial_id"] for f in dice(extrano().get(f"/api/familiares/{otro.identificador}"), 200)["familiares"]]
        r = extrano().get(f"/perfil/{h.identificador}", headers={"User-Agent": "WhatsApp/2.23"})
        assert r.status_code == 404 and "Escondido" not in r.text and base.fila(h.id).foto_perfil not in r.text
        assert "og:image" not in r.text or "memoriales/" not in r.text, "la foto del enlace no es la suya"
        assert enlaces() == [""], plan
        limpia_frenos()
        mirar = extrano().post("/api/familia/mirar", json={"llave": h.llave})
        assert dice(mirar, 200)["url"] == "", "la dirección no le abriría a quien solo quiere verlo"
        # Con la clave o la llave, la página es la suya, pero no se le ofrece a los buscadores ni se guarda por el camino.
        r = con_llave(h).get(f"/perfil/{h.identificador}")
        assert r.headers["x-robots-tag"] == "noindex" and r.headers["cache-control"] == "private, no-store"
        dice(_renueva(en_el_panel(), h, _hasta(h)), 200)
        limpia_frenos()
        r = extrano().get(f"/perfil/{h.identificador}")
        assert r.status_code == 200 and "og:image" in r.text and enlaces() == [h.identificador], plan


def prueba_en_pausa_con_la_clave_no_se_habla_de_plata():
    """Quien entra con la clave y sin la llave sabe que no se le muestra a las visitas y que no se borró nada. Nada más."""
    for plan in ("basico", "premium"):
        for faltan in (100, 20, -3, -PLAZO - 3):
            h = _pagado(plan, faltan, **p.CON_CLAVE)
            limpia_frenos()
            c = con_clave(h).get(f"/perfil/{h.identificador}").context["homenaje"]
            assert (c["pago"], c["planes"], c["textoPrecio"], c["textoVencer"]) == (None, [], "", ""), (plan, faltan)
            assert c["a_la_vista"] is (faltan >= -PLAZO)
            suyo = con_llave(h).get(f"/perfil/{h.identificador}").context["homenaje"]["pago"]
            assert bool(suyo["renovar"]) is (faltan <= 30), (plan, faltan)


# ==========================================
# BAJAR A BÁSICO
# ==========================================
def prueba_bajar_a_basico():
    """El panel lo dice antes. Deja de verse lo que solo trae el Premium, no se borra, las fotos siguen todas y la fecha no se mueve."""
    panel, h = en_el_panel(), _con_todo(100)
    assert _mira(extrano(), h) == TODO
    f = _ficha(panel, h)
    assert f["se_esconde"] == {"basico": ["Nota de voz", "Mapa del lugar de descanso", "Los cinco colores del homenaje", "Video en la portada"],
                               "premium": []}, f["se_esconde"]
    assert f["sobran_fotos"] == {"basico": "Tiene 33 fotos y en ese plan caben 30: siguen todas, pero la familia no podrá agregar más.",
                                 "premium": ""}, f["sobran_fotos"]
    guardado = base.fila(h.id)
    _gestion(panel, h, plan="basico")
    for quien in (extrano(), con_clave(h), con_llave(h)):
        assert _mira(quien, h) == (False, "noche", False, False, [False, False], False, False, 33)
    ahora = base.fila(h.id)
    for c in ("audio_voz", "mapa_lat", "mapa_lng", "tema_visual", "foto_portada", "pagado_hasta", "codigo_qr"):
        assert getattr(ahora, c) == getattr(guardado, c), c
    c = con_llave(h)
    suyo = dice(c.get(f"/api/homenajes/{h.identificador}"), 200)
    assert (suyo["plan"], suyo["a_la_vista"], suyo["fotos_que_caben"], suyo["audio_cabe"]) == ("basico", True, 0, False)
    dice(c.post(f"/subir_audio_voz/{h.identificador}", files={"archivo": ("voz.m4a", p.M4A, "audio/mp4")}), 403, NO_VIENE)
    dice(c.put(f"/api/tema/{h.identificador}", json={"tema": "jardin"}), 403, NO_VIENE)
    otra = {"archivos": ("a.jpg", p.foto(), "image/jpeg")}
    dice(c.post(f"/subir_fotos/{h.identificador}", files=otra), 400,
         "Tienes 33 fotos y en este plan caben 30. No se borra ninguna, pero no se pueden agregar más.")
    _gestion(panel, h, plan="premium")
    assert _mira(extrano(), h) == TODO, "al volver al Premium está todo donde estaba"
    # El que no puso nada de eso no tiene de qué enterarse, y uno de antes conserva todo.
    simple = siembra("publicado", plan="premium", con_todo=False)
    assert _ficha(panel, simple)["se_esconde"] == {"basico": [], "premium": []}
    assert _ficha(panel, siembra("publicado", familia=False, tema_visual="jardin"))["se_esconde"] == {"basico": [], "premium": []}


def prueba_la_foto_nueva_no_se_lleva_los_videos_escondidos():
    """En un plan sin video se cambian las fotos que se ven. El video sigue guardado y vuelve con el Premium."""
    panel = en_el_panel()
    h = _pagado("premium", 60)
    video, foto = (f"https://res.cloudinary.com/x/{que}/upload/v1/memoriales/h{h.id}/portadas/{cual}"
                   for que, cual in (("video", "v.mp4"), ("image", "vieja.jpg")))
    _pon(h, foto_portada=f"{video},{foto}")
    _gestion(panel, h, plan="basico")
    base.nube.pedidos.clear()
    nuevas = dice(con_llave(h).post(f"/cambiar_foto_portada/{h.identificador}", files={"archivos": ("a.jpg", p.foto(), "image/jpeg")}), 200)["urls"]
    assert base.fila(h.id).foto_portada == f"{nuevas[0]},{video}"
    assert not [x for q, x in base.nube.pedidos if q == "destroy" and x.endswith("/v")], base.nube.pedidos
    assert [x["url"] for x in extrano().get(f"/perfil/{h.identificador}").context["portadas"]] == nuevas
    _gestion(panel, h, plan="premium")
    assert [x["url"] for x in extrano().get(f"/perfil/{h.identificador}").context["portadas"]] == nuevas + [video]
    # En el Premium el video se ve, así que se reemplaza como todo lo demás.
    nuevas = dice(con_llave(h).post(f"/cambiar_foto_portada/{h.identificador}", files={"archivos": ("b.jpg", p.foto(), "image/jpeg")}), 200)["urls"]
    assert base.fila(h.id).foto_portada == nuevas[0]


def prueba_bajado_con_solo_videos_en_la_portada():
    """Queda como uno que no ha puesto portada, que la página ya sabe mostrar."""
    h = _pagado("basico", 60, foto_portada="https://res.cloudinary.com/x/video/upload/v1/memoriales/h1/portadas/a.mp4")
    r = extrano().get(f"/perfil/{h.identificador}")
    dice(r, 200)
    assert r.context["portadas"] == [] and "slider-container sin-portada" in r.text
    assert base.fila(h.id).foto_portada.endswith("a.mp4")


def prueba_los_de_antes_no_se_vencen():
    """Aunque alguien les escribiera una fecha: conservan todo."""
    h = siembra("publicado", familia=False, estado_pago="pagado", pagado_hasta=_dias(-400), mapa_lat="6.4436", mapa_lng="-73.3372", tema_visual="jardin")
    r = extrano().get(f"/perfil/{h.identificador}")
    dice(r, 200)
    assert r.context["audio_voz"] and r.context["tema_visual"] == "jardin" and r.context["tiene_mapa"]
    f = _ficha(en_el_panel(), h)
    assert (f["pagado_hasta"], f["vence_texto"], f["por_renovar"], f["precio_largo"], f["whatsapp_recibido"], f["plan_escogido"]) == (None, "", False, "", "", False)


# ==========================================
# EL CÓDIGO, DESPUÉS DEL PAGO
# ==========================================
def prueba_generar_qr_segun_quien_abre():
    """Borrador: 404. Sin pagar: la página corta, y solo a la familia le dice de quién es. El dueño y los pagados: el código."""
    def abre(papel, h):
        limpia_frenos()
        return p.PAPELES[papel](h).get(f"/generar_qr/{h.identificador}")

    def es_el_codigo(r):
        return r.status_code == 200 and "url_perfil" in r.context and AL_PAGAR not in r.text and TODAVIA_NO not in r.text
    borrador, debe = siembra("borrador", **p.CON_CLAVE), siembra("publicado", plan="premium", **p.CON_CLAVE)
    nombre = base.fila(debe.id).nombre
    for papel in p.PAPELES:
        dice(abre(papel, borrador), 404, p.NO_ESTA)
    for papel in ("extrano", "clave", "llave"):
        r = abre(papel, debe)
        dice(r, 200)
        assert "url_perfil" not in r.context and r.headers["cache-control"] == "no-store", papel
        assert ((AL_PAGAR in r.text), (TODAVIA_NO in r.text)) == (papel == "llave", papel != "llave"), papel
        familia = papel != "extrano"
        assert (nombre in r.text) is familia and (f"/perfil/{debe.identificador}" in r.text) is familia, papel
        # Que falta el pago solo lo sabe quien tiene la llave.
        assert papel == "llave" or " pag" not in r.text.partition("<main>")[2], papel
        assert ("Escríbenos por WhatsApp para pagar" in r.text) is (papel == "llave") and ("90.000" in r.text) is (papel == "llave"), papel
    assert es_el_codigo(abre("panel", debe))
    vencido = siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40), **p.CON_CLAVE)
    dice(abre("extrano", vencido), 404, p.NO_ESTA)        # ya no está a la vista: a una visita no se le cuenta que existe
    assert TODAVIA_NO in abre("clave", vencido).text and es_el_codigo(abre("panel", vencido))

    # Que se venza el año no quita el código. A una visita no se le cuenta ni que existe, como al que nunca pagó.
    for plan in ("basico", "premium"):
        h = _pagado(plan, -400, **p.CON_CLAVE)
        dice(abre("extrano", h), 404, p.NO_ESTA)
        assert all(es_el_codigo(abre(papel, h)) for papel in ("clave", "llave", "panel")), plan

    for datos in (dict(estado_pago="pagado"), dict(estado_pago="cortesia"), dict(plan="premium", estado_pago="pagado", pagado_hasta=_dias(-PLAZO)),
                  dict(familia=False)):
        h = siembra("publicado", **datos)
        for papel in ("extrano", "llave", "panel"):
            assert es_el_codigo(abre(papel, h)), (papel, datos)


def prueba_el_codigo_llega_con_el_pago():
    """Va vacío en la página, en publicar y en los formularios. Al marcarlo pagado aparece en la petición siguiente."""
    base.sitio()
    limpia_frenos()
    c, panel = base.cliente(), en_el_panel()
    cual = dice(p.empieza(c), 201)["identificador"]
    listo = dice(p.publica(c, cual), 200)
    cual, codigo = listo["identificador"], p.el_de(listo["identificador"]).codigo_qr
    assert codigo and listo["direccion_qr"] == ""

    def lo_que_dicen():
        limpia_frenos()
        return {dice(c.get(f"/api/homenajes/{cual}"), 200)["direccion_qr"]} | {
            q.get(f"/perfil/{cual}").context["homenaje"]["direccion_qr"] for q in (c, panel, extrano())}
    assert lo_que_dicen() == {""} and f"/q/{codigo}" not in extrano().get(f"/perfil/{cual}").text
    for estado, espera in (("pagado", codigo), ("pendiente", ""), ("cortesia", codigo)):
        dice(panel.put(f"/api/admin/gestion/{cual}", json=dict(CONTACTO, estado_pago=estado)), 200)
        assert {d.rpartition("/")[2] for d in lo_que_dicen()} == {espera}, estado


# ==========================================
# ESCOGER EL PLAN
# ==========================================
def prueba_escoger_el_plan():
    """Nace sin escoger y se comporta como Básico. El paso «plan» se puede guardar. Los demás no saben si ya escogió."""
    base.sitio()
    limpia_frenos()
    c = base.cliente()
    cual = dice(p.empieza(c), 201)["identificador"]
    url = f"/api/homenajes/{cual}"
    h = dice(c.get(url), 200)
    assert (p.el_de(cual).plan, h["plan"], h["plan_escogido"], h["fotos_que_caben"], h["portadas_que_caben"]) == ("", "basico", False, 30, 1)
    assert not any(h["funciones"].values()) and h["pago"]["plan_nombre"] == "Básico"
    dice(c.put(f"/api/tema/{cual}", json={"tema": "jardin"}), 403, NO_VIENE)
    dice(c.patch(url, json={"paso": "plan"}), 200)
    for malo in ("", "oro"):
        dice(c.patch(url, json={"plan": malo}), 400)
    for plan in ("premium", "basico"):
        dice(c.patch(url, json={"plan": plan}), 200)
        h = dice(c.get(url), 200)
        assert (h["plan"], h["plan_escogido"], h["paso"]) == (plan, True, "plan"), h
        assert c.get(f"/perfil/{cual}").context["homenaje"]["plan_escogido"] is True
    dice(c.patch(url, json={"plan": "premium"}), 200)
    listo = dice(p.publica(c, cual), 200)
    assert (listo["plan"], listo["pago"]["valor_texto"], listo["pago"]["precio_largo"]) == ("premium", "$90.000", "$90.000 al año")
    visita = extrano().get(f"/perfil/{listo['identificador']}").context["homenaje"]
    assert (visita["plan"], visita["plan_escogido"], visita["pago"], visita["planes"], visita["textoPrecio"]) == ("", False, None, [], "")
    suya = c.get(f"/perfil/{listo['identificador']}").context["homenaje"]
    assert [x["plan"] for x in suya["planes"]] == ["basico", "premium"] and suya["textoPrecio"] == planes.texto_precio()


def prueba_publicar_sin_haber_escogido():
    """Una página vieja que quedó abierta no se frena: queda Básico, escrito en la misma orden."""
    base.sitio()
    limpia_frenos()
    c = base.cliente()
    cual = dice(p.empieza(c), 201)["identificador"]
    with base.anota_avisos() as avisos:
        listo = dice(p.publica(c, cual), 200)
    fila = p.el_de(listo["identificador"])
    assert (fila.plan, fila.estado, listo["plan"]) == ("basico", "publicado", "basico")
    assert "Plan: Básico, $50.000 al año" in avisos[0][1], avisos


def prueba_el_aviso_dice_cada_cuanto_se_paga():
    base.sitio()
    limpia_frenos()
    c = base.cliente()
    cual = dice(p.empieza(c), 201)["identificador"]
    dice(c.patch(f"/api/homenajes/{cual}", json={"plan": "premium"}), 200)
    with base.anota_avisos() as avisos:
        dice(p.publica(c, cual), 200)
    assert "Plan: Premium, $90.000 al año" in avisos[0][1], avisos


def prueba_el_panel_no_se_guarda():
    """Al dueño le quedó abierta una versión vieja del panel."""
    for cliente in (extrano(), en_el_panel()):
        assert cliente.get("/admin/").headers["cache-control"] == "no-store"


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_anual")
