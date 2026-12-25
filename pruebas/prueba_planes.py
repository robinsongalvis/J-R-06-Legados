"""Los planes, el plazo para pagar, la dirección del sitio y los enlaces de WhatsApp."""

import datetime
import json
import types
from urllib.parse import unquote

import base

import notificaciones
import planes

LISTO = "import json, planes, notificaciones as n; "


def _p(**datos):
    """Un homenaje de familia, publicado el 24 de diciembre a las 23:30 de Colombia, sin pagar."""
    fijo = dict(creado_por="familia", plan="basico", estado="publicado", estado_pago="pendiente", nombre="Rosalba Díaz",
                publicado_en=datetime.datetime(2026, 12, 25, 4, 30), codigo_qr="k7m3xw",
                contacto_nombre="Marta Díaz", contacto_telefono="300 123 4567")
    return types.SimpleNamespace(**dict(fijo, **datos))


def _hora(texto):
    """Una hora de Colombia, pasada a UTC."""
    return datetime.datetime.fromisoformat(texto) + datetime.timedelta(hours=5)


def prueba_lo_que_trae_cada_plan():
    """Los precios, las fotos y las funciones que decidió el dueño."""
    assert planes.para_elegir() == [
        {"plan": "basico", "nombre": "Básico", "precio": 50000, "precio_texto": "$50.000", "fotos": 30, "portadas": 1, "incluye": []},
        {"plan": "premium", "nombre": "Premium", "precio": 90000, "precio_texto": "$90.000", "fotos": 150, "portadas": 4,
         "incluye": ["Nota de voz", "Mapa del lugar de descanso", "Los cinco colores del homenaje", "Video en la portada",
                     "El árbol para imprimir y enmarcar"]}]
    assert planes.texto_precio() == "Un solo pago, sin mensualidades."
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
        "Hola, Legados Angels. Quiero pagar el homenaje de Rosalba Díaz. Plan Básico, $50.000. Código k7m3xw.")
    d = planes.datos_pago(_p(estado_pago="pagado"))
    assert (d["hasta"], d["subir"]) == (None, {"plan": "premium", "nombre": "Premium", "diferencia_texto": "$40.000"})
    assert unquote(d["whatsapp"].partition("?text=")[2]) == (
        "Hola, Legados Angels. Quiero pasar el homenaje de Rosalba Díaz al plan Premium. La diferencia es $40.000. Código k7m3xw.")
    for p in (_p(estado_pago="pagado", plan="premium"), _p(estado_pago="cortesia")):
        d = planes.datos_pago(p)
        assert (d["hasta"], d["subir"], d["whatsapp"]) == (None, None, ""), d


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
    assert con("[planes.PLAN_INICIAL, planes.texto_precio()]", PLAN_INICIAL="premium", TEXTO_PRECIO="Se paga una vez.") == ["premium", "Se paga una vez."]
    # Con un precio en 0, o con los días en 0, nadie debe nada: uno con 40 días sin pagar sigue a la vista.
    viejo = ("import datetime, types, creacion; p = types.SimpleNamespace(creado_por='familia', plan='basico', estado='publicado', "
             "estado_pago='pendiente', nombre='A', codigo_qr='k7m3xw', publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40)); ")
    for variables, a_la_vista, valor in (({}, False, "$50.000"), ({"PRECIO_BASICO": "0"}, True, ""), ({"DIAS_PARA_PAGAR": "0"}, True, "$50.000")):
        hecho = base.en_otro_proceso(LISTO + viejo + "d = planes.datos_pago(p); print(json.dumps([creacion.a_la_vista(p), d['valor_texto'], d['hasta'] is None]))", **variables)
        assert json.loads(hecho.stdout.splitlines()[-1]) == [a_la_vista, valor, a_la_vista], (variables, hecho.stdout, hecho.stderr)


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
    enlace = planes.whatsapp_responsable(_p())
    assert enlace.startswith("https://wa.me/573001234567?text=")
    assert unquote(enlace.partition("?text=")[2]) == (
        "Hola, Marta Díaz. Le escribo de Legados Angels por el homenaje de Rosalba Díaz. "
        "Falta el pago, son $50.000, y se hace por Nequi. ¿Le paso los datos por aquí?")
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
