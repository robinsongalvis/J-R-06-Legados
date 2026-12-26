"""Los planes, el plazo para pagar, la dirección del sitio y los enlaces de WhatsApp."""

import datetime
import json
import types
from urllib.parse import unquote

import base

import notificaciones
import planes

LISTO = "import json, planes, notificaciones as n; "
VUELVE = "No se borra nada, y al renovarlo se abre otra vez con el mismo código."
SI_NO = "Si no se renueva, queda en pausa: solo lo ve la familia. " + VUELVE
ES_POR_UN_ANIO = "Es por un año. Si después no se renueva, queda en pausa: solo lo ve la familia. " + VUELVE


def _p(**datos):
    """Un homenaje de familia, publicado el 24 de diciembre a las 23:30 de Colombia, sin pagar."""
    fijo = dict(creado_por="familia", plan="basico", estado="publicado", estado_pago="pendiente", nombre="Rosalba Díaz",
                publicado_en=datetime.datetime(2026, 12, 25, 4, 30), codigo_qr="k7m3xw",
                contacto_nombre="Marta Díaz", contacto_telefono="300 123 4567", pagado_hasta=None)
    return types.SimpleNamespace(**dict(fijo, **datos))


def _hora(texto):
    """Una hora de Colombia, pasada a UTC."""
    return datetime.datetime.fromisoformat(texto) + datetime.timedelta(hours=5)


def prueba_lo_que_trae_cada_plan():
    """Los precios, las fotos y las funciones que decidió el dueño."""
    trae = ["Nota de voz", "Mapa del lugar de descanso", "Los cinco colores del homenaje", "Video en la portada",
            "El árbol para imprimir y enmarcar"]
    assert planes.para_elegir() == [
        {"plan": "basico", "nombre": "Básico", "precio": 50000, "precio_texto": "$50.000", "meses": 12,
         "precio_largo": "$50.000 al año", "al_vencer": ES_POR_UN_ANIO, "fotos": 30, "portadas": 1, "incluye": [], "incluye_claves": [], "incluye_largo": [],
         "no_incluye": trae},
        {"plan": "premium", "nombre": "Premium", "precio": 90000, "precio_texto": "$90.000", "meses": 12,
         "precio_largo": "$90.000 al año", "al_vencer": ES_POR_UN_ANIO, "fotos": 150,
         "portadas": 4, "incluye": trae, "incluye_claves": list(planes.FUNCIONES),
         "incluye_largo": [f"{planes.FUNCIONES[f]}: {planes.PARA_QUE[f]}" for f in planes.FUNCIONES],
         "no_incluye": []}]
    assert set(planes.PARA_QUE) == set(planes.FUNCIONES), "cada cosa dice para qué sirve"
    assert planes.texto_precio() == "Se paga cada año."
    # Los dos dicen lo mismo, y para escoger se dice una sola vez.
    assert planes.texto_vencer() == "Los dos planes son por un año. Si después no se renueva, el homenaje queda en pausa: solo lo ve la familia. " + VUELVE
    assert planes.funciones_de(planes.plan_de(_p())) == dict.fromkeys(planes.FUNCIONES, False)
    assert planes.funciones_de(planes.plan_de(_p(plan="premium"))) == dict.fromkeys(planes.FUNCIONES, True)
    assert planes.plan_de(_p(plan="")) is planes.PLANES["basico"], "un plan vacío o raro cuenta como el inicial"


def prueba_36_un_memorial_de_antes_conserva_todo():
    """36. Uno de antes, pendiente y creado hace un año: sin topes, con todas las funciones y a la vista."""
    for creado_por in ("admin", "", None):
        p = _p(creado_por=creado_por, plan="", publicado_en=None, fecha_creacion=datetime.datetime(2025, 1, 1))
        assert planes.plan_de(p)["fotos"] is None and planes.plan_de(p)["portadas"] == 4
        assert all(planes.puede(p, f) for f in planes.FUNCIONES)
        assert not planes.debe(p) and not planes.falta_pago(p) and planes.plazo_texto(p) == ""


def prueba_30_el_plazo_termina_a_medianoche_de_colombia():
    """30. Publicado el 24 de diciembre a las 23:30: se ve todo el 8 de enero y el 9 ya no."""
    import creacion
    p = _p()
    assert planes.dia_limite(p) == datetime.date(2027, 1, 8)
    assert creacion.a_la_vista(p, _hora("2027-01-08T23:59:59"))
    assert not creacion.a_la_vista(p, _hora("2027-01-09T00:00:01"))
    for cambio in (dict(estado_pago="pagado"), dict(estado_pago="cortesia"), dict(creado_por="admin")):
        assert creacion.a_la_vista(_p(**cambio), _hora("2027-06-01T12:00:00")), cambio
    # Marcar el pago lo vuelve a mostrar sin otro paso, y un estado de pago raro no regala nada.
    assert not creacion.a_la_vista(_p(estado_pago="raro"), _hora("2027-01-09T00:00:01"))
    for estado in ("borrador", "guardado", "retirado", "borrando"):
        assert not creacion.a_la_vista(_p(estado=estado), _hora("2026-12-26T12:00:00")), estado


def prueba_plazo_en_el_panel():
    """Lo que dice cada fila del panel según el día."""
    casos = {"2026-12-25T09:00:00": "Le quedan 14 días para pagar", "2027-01-04T09:00:00": "Le quedan 4 días para pagar",
             "2027-01-07T09:00:00": "Le queda 1 día para pagar", "2027-01-08T23:00:00": "Hoy es el último día para pagar",
             "2027-01-09T01:00:00": "Plazo vencido hace 1 día: solo lo ve la familia",
             "2027-01-10T01:00:00": "Plazo vencido hace 2 días: solo lo ve la familia"}
    for cuando, texto in casos.items():
        assert planes.plazo_texto(_p(), _hora(cuando)) == texto, cuando
    assert planes.plazo_texto(_p(estado_pago="pagado")) == planes.plazo_texto(_p(publicado_en=None)) == ""


def prueba_los_datos_del_pago():
    """Lo que ve quien tiene la llave: pendiente, pago en básico, pago en premium y cortesía."""
    d = planes.datos_pago(_p())
    assert (d["estado"], d["valor_texto"], d["hasta"], d["subir"]) == ("pendiente", "$50.000", "2027-01-08", None)
    assert unquote(d["whatsapp"].partition("?text=")[2]) == (
        "Hola, Legados Angels. Quiero pagar el homenaje de Rosalba Díaz. Plan Básico, $50.000 al año. Código k7m3xw.")
    d = planes.datos_pago(_p(estado_pago="pagado"))
    assert (d["hasta"], d["subir"]) == (None, {"plan": "premium", "nombre": "Premium", "diferencia_texto": "$40.000",
                                               "precio_largo": "$90.000 al año"})
    assert unquote(d["whatsapp"].partition("?text=")[2]) == (
        "Hola, Legados Angels. Quiero pasar el homenaje de Rosalba Díaz al plan Premium. La diferencia es $40.000. Código k7m3xw.")
    for p in (_p(estado_pago="pagado", plan="premium"), _p(estado_pago="cortesia")):
        d = planes.datos_pago(p)
        assert (d["hasta"], d["subir"], d["whatsapp"]) == (None, None, ""), d
    d = planes.datos_pago(_p(plan="premium"))
    assert (d["plan_nombre"], d["valor_texto"], d["precio_largo"]) == ("Premium", "$90.000", "$90.000 al año")
    assert "Plan Premium, $90.000 al año. Código" in unquote(d["whatsapp"])


def prueba_a_quien_ya_tiene_premium_se_le_muestra_lo_suyo():
    """La ficha del Premium va solo si ya lo tiene, también si está en pausa: lo sigue teniendo. A los demás se les ofrecen los dos."""
    suyo = planes.para_elegir()[1]
    tienen = {"pagado": _premium(), "cortesía": _premium(estado_pago="cortesia"), "sin fecha": _premium(pagado_hasta=None)}
    for cual, h in tienen.items():
        assert planes.datos_pago(h, _hora("2027-12-25T12:00:00"))["trae"] == suyo, cual
    for cual, h in {"sin pagar": _premium(estado_pago="pendiente"), "básico": _p(estado_pago="pagado"), "sin escoger": _p(plan=""),
                    "de antes": _premium(creado_por="admin")}.items():
        assert planes.datos_pago(h)["trae"] is None, cual
    assert planes.datos_pago(_premium(), _hora("2028-02-10T12:00:00"))["trae"] == suyo, "en pausa no baja a Básico"


def prueba_28_y_29_todo_cambia_con_las_variables():
    """28 y 29. Fotos, funciones, precios, días y frase salen de las variables, aunque vengan mal escritas."""
    def con(codigo, **variables):
        hecho = base.en_otro_proceso(LISTO + f"print(json.dumps({codigo}))", **variables)
        assert hecho.returncode == 0, hecho.stderr
        return json.loads(hecho.stdout.splitlines()[-1])

    basico = "[planes.PLANES['basico']['fotos'], sorted(planes.PLANES['basico']['funciones'])]"
    assert con(basico, FOTOS_BASICO="12", FUNCIONES_BASICO="mapa") == [12, ["mapa"]]
    assert con(basico, FOTOS_BASICO="doce", FUNCIONES_BASICO=" Mapa, AUDIO ,cohete") == [30, ["audio", "mapa"]]
    assert con("sorted(planes.PLANES['premium']['funciones'])", FUNCIONES_PREMIUM="ninguna") == []
    assert con("len(planes.PLANES['premium']['funciones'])", FUNCIONES_PREMIUM="") == 5
    assert con("planes.PLANES['premium']['portadas']", PORTADAS_PREMIUM="9") == 4
    assert con("[planes.para_elegir(), planes.texto_precio()]", PRECIO_BASICO="0") == [[], ""]
    assert con("[planes.PLAN_INICIAL, planes.texto_precio()]", PLAN_INICIAL="premium", TEXTO_PRECIO="Se paga una vez.",
               MESES_BASICO="0", MESES_PREMIUM="0") == ["premium", "Se paga una vez."]
    # La frase del dueño es para cuando todo es de un solo pago: con uno que se renueva mentiría.
    assert con("planes.texto_precio()", TEXTO_PRECIO="Se paga una vez.") == "Se paga cada año."
    assert con("planes.texto_precio()", TEXTO_PRECIO="Se paga una vez.", MESES_BASICO="0") == "Básico: un solo pago. Premium: cada año."
    # Con un precio en 0, o con los días en 0, nadie debe nada: uno con 40 días sin pagar sigue a la vista.
    viejo = ("import datetime, types, creacion; p = types.SimpleNamespace(creado_por='familia', plan='basico', estado='publicado', "
             "estado_pago='pendiente', nombre='A', codigo_qr='k7m3xw', publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40)); ")
    for variables, a_la_vista, valor in (({}, False, "$50.000"), ({"PRECIO_BASICO": "0"}, True, ""), ({"DIAS_PARA_PAGAR": "0"}, True, "$50.000")):
        hecho = base.en_otro_proceso(LISTO + viejo + "d = planes.datos_pago(p); print(json.dumps([creacion.a_la_vista(p), d['valor_texto'], d['hasta'] is None]))", **variables)
        assert json.loads(hecho.stdout.splitlines()[-1]) == [a_la_vista, valor, a_la_vista], (variables, hecho.stdout, hecho.stderr)


# ==========================================
# LO QUE SE PAGA CADA AÑO: LA MISMA REGLA EN LOS DOS PLANES
# ==========================================
def _pagado(plan, **datos):
    """Uno pagado hasta el 24 de diciembre de 2027."""
    return _p(**dict(dict(plan=plan, estado_pago="pagado", pagado_hasta=datetime.date(2027, 12, 24)), **datos))


def _premium(**datos):
    return _pagado("premium", **datos)


LOS_DOS = (("basico", "Básico", "$50.000"), ("premium", "Premium", "$90.000"))


def prueba_el_vencimiento_dia_por_dia():
    """Un día antes, el día, dentro del plazo y después. En los dos planes: el plan no cambia, y pasado el plazo queda en pausa."""
    import creacion
    YA = "No se ha borrado nada, y al renovarlo se abre otra vez con el mismo código."
    luego, vencio = "Después de ese día hay 15 días para renovarlo. " + SI_NO, "Se venció el 24 de diciembre de 2027. "
    casos = (("2027-11-23T12:00:00", True, "Pagado hasta el 24 de diciembre de 2027", luego),          # 31 días antes
             ("2027-11-24T00:00:01", True, "Pagado hasta el 24 de diciembre de 2027", luego),          # 30
             ("2027-12-24T23:59:59", True, "Pagado hasta el 24 de diciembre de 2027", luego),
             ("2027-12-25T00:00:01", True, vencio + "Quedan 14 días para renovar", SI_NO),
             ("2028-01-07T09:00:00", True, vencio + "Queda 1 día para renovar", SI_NO),
             ("2028-01-08T23:59:59", True, vencio + "Hoy es el último día para renovar", SI_NO),
             ("2028-01-09T00:00:01", False, "Se venció hace 16 días: solo lo ve la familia", YA),
             ("2028-12-24T12:00:00", False, "Se venció hace 366 días: solo lo ve la familia", YA))
    for plan, nombre, valor in LOS_DOS:
        for cuando, se_ve, texto, sigue in casos:
            h, ahora, cual = _pagado(plan), _hora(cuando), (plan, cuando)
            assert creacion.a_la_vista(h, ahora) is se_ve and planes.falta_pago(h, ahora) is not se_ve, cual
            assert planes.vence_texto(h, ahora) == texto, (cual, planes.vence_texto(h, ahora))
            # Venza o no, su plan es el que pagó, con todo lo que trae, y conserva su código.
            assert planes.plan_de(h) is planes.PLANES[plan] and planes.puede(h, "audio") is (plan == "premium") and planes.entrega_codigo(h), cual
            assert planes.plazo_texto(h, ahora) == planes.whatsapp_responsable(h, ahora) == "", "esos son del primer pago"
            d = planes.datos_pago(h, ahora)
            assert (d["vencido"], d["pagado_hasta"], d["valor_texto"], d["plan_nombre"], d["hasta"]) == (not se_ve, "2027-12-24", valor, nombre, None), d
            assert (d["pagado_texto"], d["al_vencer"]) == (texto, sigue), (cual, d["al_vencer"])
        renovado = _pagado(plan, pagado_hasta=datetime.date(2028, 12, 24))
        assert creacion.a_la_vista(renovado, _hora("2028-01-09T00:00:01")), plan


def prueba_en_pausa_no_es_otro_estado():
    """Se calcula cada vez. Oculto por la familia o quitado sigue sin verse aunque esté al día, y al que nunca pagó le va igual."""
    import creacion
    al_dia, tarde = _hora("2027-06-01T12:00:00"), _hora("2028-02-01T12:00:00")
    for plan, _, _ in LOS_DOS:
        for estado in ("borrador", "guardado", "retirado", "borrando"):
            assert not creacion.a_la_vista(_pagado(plan, estado=estado), al_dia), estado
        assert not creacion.a_la_vista(_p(plan=plan), al_dia) and not creacion.a_la_vista(_pagado(plan), tarde), plan


def prueba_lo_que_no_vence():
    """Cortesía, uno pagado con la fecha vacía, sin pagar, los de antes y los publicados antes de ANUAL_DESDE. En los dos planes."""
    import creacion
    viejo = datetime.date(2027, 1, 1)
    mucho = _hora("2040-01-01T12:00:00")
    antes = planes.ANUAL_DESDE - datetime.timedelta(days=1)
    for plan, _, _ in LOS_DOS:
        casos = {"cortesía": _pagado(plan, estado_pago="cortesia"), "sin fecha": _pagado(plan, pagado_hasta=None),
                 "sin pagar": _pagado(plan, estado_pago="pendiente"), "de antes": _pagado(plan, creado_por="admin"),
                 "vio un solo pago": _pagado(plan, publicado_en=_hora(f"{antes}T23:59:59"))}
        for cual, h in casos.items():
            h.pagado_hasta = h.pagado_hasta and viejo
            assert planes.vence_el(h) is None and not planes.por_renovar(h, mucho), (plan, cual)
            assert creacion.a_la_vista(h, mucho) is (cual != "sin pagar"), (plan, cual)
            assert planes.vence_texto(h, mucho) == planes.renovar_texto(h) == planes.whatsapp_renovar(h, mucho) == "", (plan, cual)
            d = planes.datos_pago(h, mucho)
            assert (d["renovar"], d["al_vencer"], d["pagado_texto"], d["vencido"]) == ("", "", "", False), (plan, cual)
        el_dia = _pagado(plan, publicado_en=_hora(f"{planes.ANUAL_DESDE}T00:00:00"), pagado_hasta=viejo)
        assert planes.vence_el(el_dia) == viejo and not creacion.a_la_vista(el_dia, mucho), "desde ese día, en Colombia, ya vio que era cada año"
    assert planes.vence_el(_pagado("", pagado_hasta=viejo)) == viejo, "sin escoger se comporta como Básico"
    # A los primeros se les sigue diciendo un solo pago, también al ofrecerles el otro plan, y no se les habla de vencer.
    primero = _p(plan="premium", publicado_en=_hora(f"{antes}T23:59:59"))
    assert [x["precio_largo"] for x in planes.para_elegir(primero)] == ["$50.000, un solo pago", "$90.000, un solo pago"]
    assert [x["al_vencer"] for x in planes.para_elegir(primero)] == ["", ""] and planes.texto_vencer(primero) == ""
    assert planes.texto_precio(primero) == planes.TEXTO_PRECIO and planes.datos_pago(primero)["precio_largo"] == "$90.000, un solo pago"
    assert "Plan Premium, $90.000. Código" in unquote(planes.datos_pago(primero)["whatsapp"])


def prueba_desde_que_dia_es_cada_anio():
    """ANUAL_DESDE vale el 27 de diciembre de 2026 si no se dice otro, o si viene mal escrito."""
    for variable, espera in (("", "2026-12-27"), ("mañana", "2026-12-27"), ("2027-01-15", "2027-01-15")):
        hecho = base.en_otro_proceso(LISTO + "print(planes.ANUAL_DESDE)", ANUAL_DESDE=variable)
        assert hecho.stdout.strip() == espera, (variable, hecho.stdout, hecho.stderr)


def prueba_sumar_meses():
    """El 29 de febrero cae el 28, y vuelve a caer el 28. Un 31 cae en el último día del mes."""
    dia = datetime.date
    for desde, meses, hasta in ((dia(2026, 12, 27), 12, dia(2027, 12, 27)), (dia(2028, 2, 29), 12, dia(2029, 2, 28)),
                                (dia(2028, 2, 29), 48, dia(2032, 2, 29)), (dia(2027, 1, 31), 1, dia(2027, 2, 28)),
                                (dia(2026, 12, 31), 1, dia(2027, 1, 31)), (dia(2027, 8, 31), 6, dia(2028, 2, 29)),
                                (dia(2027, 5, 10), 0, dia(2027, 5, 10))):
        assert planes.sumar_meses(desde, meses) == hasta, (desde, meses)


def prueba_por_renovar():
    """A 30 días o menos, o ya vencidos: el filtro del panel, el mensaje del dueño y el de la familia. Igual en los dos planes."""
    def dice(enlace):
        assert enlace.startswith("https://wa.me/573")
        return unquote(enlace.partition("?text=")[2])
    hola = "Hola, Marta Díaz. Le escribo de Legados Angels por el homenaje de Rosalba Díaz. "
    for plan, nombre, valor in LOS_DOS:
        for cuando, si in (("2027-11-23T23:59:59", False), ("2027-11-24T00:00:01", True), ("2027-12-24T12:00:00", True),
                           ("2028-01-08T12:00:00", True), ("2028-01-09T12:00:00", True), ("2030-06-01T12:00:00", True)):
            h, ahora = _pagado(plan), _hora(cuando)
            d = planes.datos_pago(h, ahora)
            assert planes.por_renovar(h, ahora) is si and bool(planes.whatsapp_renovar(h, ahora)) is si and bool(d["renovar"]) is si, (plan, cuando)
            # Pasar a Premium por la diferencia, solo mientras no haya que renovar: ahí escoge el que quiera.
            assert bool(d["subir"]) is bool(d["whatsapp"]) is (plan == "basico" and not si), (plan, cuando)
        assert planes.renovar_texto(_pagado(plan)) == "Renovó: un año más"
        luego = f" Renovar el plan {nombre} son {valor} al año, por Nequi. Si quiere cambiar de plan, me lo dice por aquí. ¿Le paso los datos?"
        si_no = (" Hay plazo para renovarlo hasta el 8 de enero de 2028. Si para entonces no se ha renovado, queda en pausa y solo lo ve "
                 "la familia. No se borra nada.")
        for cuando, texto in (("2027-12-10T12:00:00", "Está pagado hasta el 24 de diciembre de 2027." + si_no),
                              ("2028-01-08T12:00:00", "El plan se venció el 24 de diciembre de 2027." + si_no),
                              ("2028-01-09T12:00:00", "El plan se venció el 24 de diciembre de 2027. Ahora está en pausa: solo lo ve la familia. "
                                                      "No se ha borrado nada, y al renovarlo se abre otra vez con el mismo código.")):
            assert dice(planes.whatsapp_renovar(_pagado(plan), _hora(cuando))) == hola + texto + luego, (plan, cuando)
        assert dice(planes.datos_pago(_pagado(plan), _hora("2028-02-10T12:00:00"))["renovar"]) == (
            f"Hola, Legados Angels. Quiero renovar el plan {nombre} del homenaje de Rosalba Díaz, {valor} al año. Código k7m3xw.")


def prueba_el_mensaje_de_que_llego_el_pago():
    """Dice hasta cuándo queda pagado si vence, y que ya puede entrar por el código solo si ya está publicado."""
    def dice(h, enlace="https://ejemplo.com/perfil/rosalba"):
        return unquote(planes.whatsapp_recibido(h, enlace).partition("?text=")[2])
    hola = "Hola, Marta Díaz. Le escribo de Legados Angels por el homenaje de Rosalba Díaz. Recibimos su pago, muchas gracias."
    codigo = (" Ya puede abrir el código para la placa: entre al homenaje con la clave de la familia y toque «El código para la placa». "
              "https://ejemplo.com/perfil/rosalba")
    hasta = (" Queda pagado hasta el 24 de diciembre de 2027. Si después no se renueva, queda en pausa y solo lo ve la familia. "
             "No se borra nada, y el código para la placa sigue siendo el mismo.")
    assert dice(_p(estado_pago="pagado")) == hola + codigo, "sin fecha no se habla de vencer"
    for plan, _, _ in LOS_DOS:
        assert dice(_pagado(plan)) == hola + hasta + codigo and dice(_pagado(plan), "") == hola + hasta, plan
    assert dice(_p(estado_pago="pagado", publicado_en=None)) == hola, "sin publicar todavía no hay código para mostrar"
    for h in (_p(), _p(estado_pago="cortesia"), _p(estado_pago="pagado", creado_por="admin"), _p(estado_pago="pagado", contacto_telefono="601 234 5678")):
        assert planes.whatsapp_recibido(h, "https://ejemplo.com") == "", h


def prueba_cuando_se_entrega_el_codigo():
    """Con el pago o la cortesía. Los de antes, siempre. Que se venza el año no lo quita."""
    assert not planes.entrega_codigo(_p()) and not planes.entrega_codigo(_p(plan="premium")) and not planes.entrega_codigo(_p(estado_pago=None))
    for h in (_p(estado_pago="pagado"), _p(estado_pago="cortesia"), _p(creado_por="admin"), _p(creado_por=None),
              _premium(pagado_hasta=datetime.date(2020, 1, 1)), _pagado("basico", pagado_hasta=datetime.date(2020, 1, 1))):
        assert planes.entrega_codigo(h), h
    hecho = base.en_otro_proceso(LISTO + "import types; print(planes.entrega_codigo(types.SimpleNamespace(creado_por='familia', "
                                         "plan='', estado_pago='pendiente')))", PRECIO_PREMIUM="0")
    assert hecho.stdout.strip() == "True", "sin precios no hay nada que cobrar: " + hecho.stderr


def prueba_con_meses_en_cero_todo_queda_como_antes():
    """Con 0 en los dos: un solo pago en todos los textos, nada vence, y uno que ya tenía fecha la ignora. Con 0 en uno, solo ese."""
    codigo = ("import datetime, types, creacion; from urllib.parse import unquote; lejos = datetime.datetime(2040, 1, 1)\n"
              "def mira(plan):\n"
              "    h = types.SimpleNamespace(creado_por='familia', plan=plan, estado='publicado', estado_pago='pagado', nombre='A', codigo_qr='k7m3xw', "
              "contacto_nombre='B', contacto_telefono='300 123 4567', publicado_en=datetime.datetime(2027, 1, 1), pagado_hasta=datetime.date(2028, 1, 1))\n"
              "    d = planes.datos_pago(h, lejos)\n"
              "    return [planes.vence_el(h) is None, creacion.a_la_vista(h, lejos), planes.vence_texto(h, lejos), planes.por_renovar(h, lejos), "
              "planes.renovar_texto(h), planes.whatsapp_renovar(h, lejos), d['pagado_hasta'], d['vencido'], d['al_vencer'], d['renovar'], d['precio_largo'], "
              "unquote(planes.whatsapp_recibido(h)).count('hasta')]\n"
              "print(json.dumps([planes.texto_precio(), planes.texto_vencer(), [x['precio_largo'] for x in planes.para_elegir()], "
              "[x['al_vencer'] for x in planes.para_elegir()], mira('basico'), mira('premium')]))")

    def con(**variables):
        hecho = base.en_otro_proceso(LISTO + codigo, **variables)
        assert hecho.returncode == 0, hecho.stderr
        return json.loads(hecho.stdout.splitlines()[-1])

    def quieto(precio):
        return [True, True, "", False, "", "", None, False, "", "", precio + ", un solo pago", 0]
    assert con(MESES_BASICO="0", MESES_PREMIUM="0") == [
        "Un solo pago, sin mensualidades.", "", ["$50.000, un solo pago", "$90.000, un solo pago"], ["", ""], quieto("$50.000"), quieto("$90.000")]
    solo = " Si después no se renueva, el homenaje queda en pausa: solo lo ve la familia. " + VUELVE
    for variable, precio, uno, otro, nombre in (("MESES_BASICO", "Básico: un solo pago. Premium: cada año.", 4, 5, "Premium"),
                                                ("MESES_PREMIUM", "Básico: cada año. Premium: un solo pago.", 5, 4, "Básico")):
        d = con(**{variable: "0"})
        assert d[:2] == [precio, f"El plan {nombre} es por un año." + solo], d
        assert d[uno] == quieto("$50.000" if uno == 4 else "$90.000") and d[otro][:2] == [False, False], d


def prueba_otros_periodos():
    """Con otro número de meses los textos siguen bien escritos."""
    def con(**variables):
        hecho = base.en_otro_proceso(LISTO + "print(json.dumps([planes.texto_precio(), [x['precio_largo'] for x in planes.para_elegir()], "
                                             "[x['al_vencer'].partition('.')[0] for x in planes.para_elegir()], planes.texto_vencer().partition(' Si ')[0]]))", **variables)
        assert hecho.returncode == 0, hecho.stderr
        return json.loads(hecho.stdout.splitlines()[-1])
    assert con(MESES_BASICO="1", MESES_PREMIUM="6") == [
        "Básico: cada mes. Premium: cada 6 meses.", ["$50.000 al mes", "$90.000 cada 6 meses"], ["Es por un mes", "Es por 6 meses"],
        "El plan Básico es por un mes. El plan Premium es por 6 meses."]
    assert con() == ["Se paga cada año.", ["$50.000 al año", "$90.000 al año"], ["Es por un año"] * 2, "Los dos planes son por un año."]
    assert con(MESES_BASICO="0", MESES_PREMIUM="24")[1:] == [
        ["$50.000, un solo pago", "$90.000 cada 2 años"], ["", "Es por 2 años"], "El plan Premium es por 2 años."]
    assert con(MESES_PREMIUM="doce")[1][1] == "$90.000 al año", "mal escrito vale lo de siempre"
    # Con los días en 0 nadie pierde nada por no pagar, tampoco por no renovar: no se promete lo contrario.
    assert con(DIAS_PARA_PAGAR="0")[2:] == [["", ""], ""]


def prueba_con_los_dias_en_cero_nada_queda_en_pausa():
    """DIAS_PARA_PAGAR=0: se sabe que se venció y se puede renovar, pero sigue a la vista y no se amenaza con nada."""
    codigo = ("import datetime, types, creacion; from urllib.parse import unquote; lejos = datetime.datetime(2028, 3, 1); "
              "h = types.SimpleNamespace(creado_por='familia', plan='basico', estado='publicado', estado_pago='pagado', nombre='A', codigo_qr='k7m3xw', "
              "contacto_nombre='B', contacto_telefono='300 123 4567', publicado_en=datetime.datetime(2027, 1, 1), pagado_hasta=datetime.date(2028, 1, 1)); "
              "d = planes.datos_pago(h, lejos); print(json.dumps([creacion.a_la_vista(h, lejos), d['vencido'], d['al_vencer'], d['pagado_texto'], "
              "bool(d['renovar']), any('pausa' in unquote(m) for m in (planes.whatsapp_renovar(h, lejos), planes.whatsapp_recibido(h)))]))")
    hecho = base.en_otro_proceso(LISTO + codigo, DIAS_PARA_PAGAR="0")
    assert hecho.returncode == 0, hecho.stderr
    assert json.loads(hecho.stdout.splitlines()[-1]) == [True, False, "", "Se venció el 1 de enero de 2028", True, False]


def prueba_70_y_71_la_direccion_del_sitio():
    """70 y 71. Sin URL_PUBLICA, con ella vacía y con otra. Y nunca se le cree al Host de la visita."""
    for variables, espera in (({}, "https://j-r-legados.onrender.com"), ({"URL_PUBLICA": " "}, "https://j-r-legados.onrender.com"),
                              ({"URL_PUBLICA": "https://otro.example/"}, "https://otro.example")):
        hecho = base.en_otro_proceso(LISTO + "import creacion; print(n.URL_BASE, creacion.direccion_qr('k7m3xw'))", **variables)
        assert hecho.stdout.split() == [espera, espera + "/q/k7m3xw"], hecho.stdout + hecho.stderr

    from starlette.requests import Request
    for host, espera in ((b"localhost:8851", "http://localhost:8851"), (b"127.0.0.1:8851", "http://127.0.0.1:8851"),
                         (b"malo.example", notificaciones.URL_BASE), (b"localhost.malo.example", notificaciones.URL_BASE),
                         (b"[", notificaciones.URL_BASE)):
        pedido = Request({"type": "http", "scheme": "http", "method": "GET", "path": "/", "query_string": b"",
                          "server": ("10.0.0.1", 80), "headers": [(b"host", host)]})
        assert notificaciones.base_publica(pedido) == espera, host


def prueba_79_los_mensajes_de_whatsapp_llegan_enteros():
    """79. Un nombre con tildes, & y # no corta el mensaje, y el número sale de una variable."""
    enlace = planes.datos_pago(_p(nombre="Ana & José #1 +50% ñ"))["whatsapp"]
    assert enlace.startswith("https://wa.me/573203574674?text=") and enlace.count("&") == enlace.count("#") == 0
    assert "Ana & José #1 +50% ñ" in unquote(enlace.partition("?text=")[2])
    hecho = base.en_otro_proceso(LISTO + "print(n.enlace_whatsapp('x'))", WHATSAPP_CONTACTO="300 111 22 33")
    assert hecho.stdout.strip() == "https://wa.me/573001112233?text=Hola%2C%20Legados%20Angels.%20x"


def prueba_el_whatsapp_para_la_persona_responsable():
    """ADENDA 3. El botón del panel lleva un mensaje amable, y no sale si el número puede ser de otra persona."""
    for cuando, sigue in (("2027-01-08T23:00:00", "Hay plazo hasta el 8 de enero de 2027. Si para entonces no se ha pagado, queda en pausa y solo lo ve la familia."),
                          ("2027-01-09T00:00:01", "Por ahora el homenaje está en pausa: solo lo ve la familia. Al pagarlo se abre otra vez.")):
        enlace = planes.whatsapp_responsable(_p(), _hora(cuando))
        assert enlace.startswith("https://wa.me/573001234567?text=")
        assert unquote(enlace.partition("?text=")[2]) == (
            "Hola, Marta Díaz. Le escribo de Legados Angels por el homenaje de Rosalba Díaz. "
            f"Falta el pago, son $50.000 al año, y se hace por Nequi. {sigue} No se borra nada. ¿Le paso los datos por aquí?")
    for telefono, numero in (("+57 300 123 4567", "573001234567"), ("+34 612 345 678", "34612345678"), ("0034 612 345 678", "34612345678"),
                             ("601 234 5678", ""), ("7242424", ""), ("612 345 678", ""), ("", "")):
        enlace = planes.whatsapp_responsable(_p(contacto_telefono=telefono))
        assert enlace.startswith(f"https://wa.me/{numero}?") if numero else enlace == "", (telefono, enlace)
    assert planes.whatsapp_responsable(_p(estado_pago="pagado")) == planes.whatsapp_responsable(_p(creado_por="admin")) == ""


def prueba_avisar_al_dueno_nunca_dana_nada():
    """Con correo puesto lo manda aparte y sin saltos en el asunto; sin correo solo queda en el registro."""
    import threading
    base.correos.clear()
    notificaciones.avisar_dueno("Hola", "texto")
    assert base.correos == []
    listo = threading.Event()

    def enviar(para, asunto, cuerpo, texto):
        base.correos.append((para, asunto, cuerpo))
        listo.set()

    with base.cambia(notificaciones, CORREO_DUENO="d@example.com", correo_configurado=lambda: True, enviar_correo=enviar):
        notificaciones.avisar_dueno("Uno\nBcc: otro@example.com", "a <b>\nc")
        assert listo.wait(5)
    para, asunto, cuerpo = base.correos[0]
    assert (para, asunto) == ("d@example.com", "Uno Bcc: otro@example.com") and "a &lt;b&gt;<br>c" in cuerpo
    base.correos.clear()
