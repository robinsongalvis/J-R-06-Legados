"""El panel del dueño por sus rutas: retirar, gestion, claves, borrar, estadísticas y ayudar a un borrador."""
import base
import peticiones as p

import datetime
import os
import re

import creacion
import database
from base import siembra
from peticiones import dice, limpia_frenos

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")


def _ficha(panel, h):
    """La fila de ese homenaje en el panel, o None."""
    todos = dice(panel.get("/api/admin/estadisticas"), 200)["perfiles"]
    return next((f for f in todos if f["identificador"] == base.fila(h.id).identificador), None)


def prueba_25_retirar_uno_de_antes():
    """25. Un extraño ve 404 y después la página de siempre. Con el PIN se abre mientras tanto, sin poder cambiarlo."""
    m = base.sitio()
    limpia_frenos()
    h = siembra(familia=False, estado="publicado", pin_hash=m.hashear_pin("clavel1948"))
    panel, url = p.en_el_panel(), f"/perfil/{h.identificador}"
    familia = base.cliente(headers={"X-Family-Pin": "clavel1948"})
    pagina = dice(base.cliente().get(url), 200)
    antes = {n: getattr(base.fila(h.id), n) for n in ("nombre", "biografia", "foto_perfil", "foto_portada", "audio_voz", "pin_hash")}

    r = dice(panel.put(f"/api/admin/estado/{h.identificador}", json={"retirado": True}), 200)
    assert r == {"estado": "retirado", "se_borra_el": None}
    assert base.cliente().get(url).status_code == 404
    dice(familia.get(url), 200)
    dice(familia.put(f"/editar_perfil/{h.identificador}", json={"identificador": h.identificador, "nombre": "Otro nombre", "fechas": "",
                                                               "biografia": "", "en_memoria_de": "", "cancion_favorita": ""}), 403, p.EN_REVISION)
    assert panel.get(url).status_code == 200

    r = dice(panel.put(f"/api/admin/estado/{h.identificador}", json={"retirado": False}), 200)
    assert r == {"estado": "publicado", "se_borra_el": None}
    assert {n: getattr(base.fila(h.id), n) for n in antes} == antes

    def sin_cuentas(html):          # suben con cada visita
        return re.sub(r"Hoy \d+ personas? interactu\w+", "Hoy", html)
    assert "Le gustaba sembrar." in pagina and sin_cuentas(dice(base.cliente().get(url), 200)) == sin_cuentas(pagina)
    # Repetirlo no cambia nada, y un borrador no se retira.
    assert dice(panel.put(f"/api/admin/estado/{h.identificador}", json={"retirado": False}), 200)["estado"] == "publicado"
    dice(panel.put(f"/api/admin/estado/{siembra('borrador').identificador}", json={"retirado": True}), 409)
    dice(base.cliente().put(f"/api/admin/estado/{h.identificador}", json={"retirado": True}), 401)
    assert base.fila(h.id).estado == "publicado"


def prueba_31_marcar_pagado():
    """31. Vuelve a verse en la petición siguiente, no se borró nada y publicado_en no se movió."""
    limpia_frenos()
    h = siembra("publicado", publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40), notas_internas="Llamar el lunes")
    url, panel = f"/perfil/{h.identificador}", p.en_el_panel()
    assert base.cliente().get(url).status_code == 404
    antes = base.vuelca()
    ficha = _ficha(panel, h)
    assert ficha["a_la_vista"] is False and ficha["pagar_hasta"] and ficha["plazo_texto"], ficha
    r = dice(panel.put(f"/api/admin/gestion/{h.identificador}", json={
        "contacto_nombre": "Marta Díaz", "contacto_telefono": "300 123 4567", "contacto_email": "", "estado_pago": "pagado",
        "notas_internas": "Llamar el lunes"}), 200)
    assert r["estado_pago"] == "pagado"
    ahora = base.vuelca()
    assert base.cliente().get(url).status_code == 200
    distintas = {(t, llave, c) for t in antes for llave, f in antes[t].items() for c in f if ahora[t][llave][c] != f[c]}
    assert distintas == {("perfiles", (h.id,), c) for c in ("estado_pago", "pagado_hasta")}, distintas
    assert {t: len(f) for t, f in antes.items()} == {t: len(f) for t, f in ahora.items()}
    ficha = _ficha(panel, h)
    assert ficha["a_la_vista"] is True and ficha["pagar_hasta"] is None and not ficha["plazo_texto"], ficha
    pago = dice(p.con_llave(h).get(f"/api/homenajes/{h.identificador}"), 200)["pago"]
    assert pago["estado"] == "pagado" and pago["hasta"] is None


def prueba_35_gestion_a_medias():
    """35. Sin estado_pago ni plan, uno pagado sigue igual. Lo que no existe da 400 y no guarda nada."""
    h, panel = siembra("publicado", plan="premium", estado_pago="pagado"), p.en_el_panel()
    datos = {"contacto_nombre": "Luis Díaz", "contacto_telefono": "300 123 4567", "contacto_email": "luis@ejemplo.com", "notas_internas": "ok"}
    dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=datos), 200)
    f = base.fila(h.id)
    assert (f.estado_pago, f.plan, f.contacto_nombre, f.contacto_email, f.notas_internas) == ("pagado", "premium", "Luis Díaz", "luis@ejemplo.com", "ok")
    otros = dict(datos, contacto_nombre="Nadie")
    dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=dict(otros, estado_pago="pagdo")), 400, "Ese estado de pago no existe.")
    dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=dict(otros, plan="oro")), 400, "Ese plan no existe.")
    dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=dict(otros, plan="basico", estado_pago="pagdo")), 400)
    f = base.fila(h.id)
    assert (f.estado_pago, f.plan, f.contacto_nombre) == ("pagado", "premium", "Luis Díaz")
    # El panel sí puede cambiar el plan de uno pagado; en uno de antes, no: conserva todo.
    dice(panel.put(f"/api/admin/gestion/{h.identificador}", json=dict(datos, plan="basico")), 200)
    assert base.fila(h.id).plan == "basico"
    antes = siembra("publicado", familia=False, estado_pago="pagado")
    dice(panel.put(f"/api/admin/gestion/{antes.identificador}", json=dict(datos, plan="premium")), 400,
         "Los homenajes de antes no llevan plan: conservan todo.")
    # En los de antes un estado raro sigue valiendo «pendiente», como siempre.
    dice(panel.put(f"/api/admin/gestion/{antes.identificador}", json=dict(datos, estado_pago="pagdo")), 200)
    assert base.fila(antes.id).estado_pago == "pendiente" and not base.fila(antes.id).plan


def _pon(h, **columnas):
    with database.engine.begin() as conn:
        conn.execute(database.PerfilDifunto.__table__.update().where(database.PerfilDifunto.id == h.id).values(**columnas))


def prueba_un_panel_abierto_desde_antes_no_deshace_nada():
    """Solo cambia lo que viene. Si viene lo que el dueño veía y ya no es eso, 409 y no se guarda nada."""
    panel, cambio = p.en_el_panel(), "Este homenaje cambió hace un momento. Vuelve a abrirlo."
    h = siembra("publicado", plan="basico")
    va = f"/api/admin/gestion/{h.identificador}"
    _pon(h, contacto_nombre="Marta Díaz", contacto_telefono="300 123 4567", contacto_confirmado=1)

    # En otro aparato lo marcaron pagado y la familia corrigió el nombre: guardar una nota no toca nada de eso.
    dice(panel.put(va, json={"estado_pago": "pagado"}), 200)
    _pon(h, contacto_nombre="Marta Pérez")
    fecha = base.fila(h.id).pagado_hasta
    assert dice(panel.put(va, json={"notas_internas": " llamar el lunes "}), 200)["estado_pago"] == "pagado"
    f = base.fila(h.id)
    assert (f.estado_pago, f.plan, f.pagado_hasta, f.contacto_nombre, f.contacto_telefono, f.contacto_confirmado, f.notas_internas) == (
        "pagado", "basico", fecha, "Marta Pérez", "300 123 4567", 1, "llamar el lunes") and fecha
    dice(panel.put(va, json={"contacto_telefono": "300 765 4321"}), 200)
    assert base.fila(h.id).contacto_confirmado == 0 and base.fila(h.id).contacto_nombre == "Marta Pérez"

    # Marca Pagado viendo el Básico, y la familia ya había pasado al Premium.
    h = siembra("publicado", plan="premium")
    va, antes = f"/api/admin/gestion/{h.identificador}", base.vuelca()
    for visto in ({"plan_visto": "basico"}, {"estado_visto": "pagado"}, {"estado_visto": "cortesia", "plan_visto": "premium"}):
        dice(panel.put(va, json=dict({"estado_pago": "pagado", "notas_internas": "x"}, **visto)), 409, cambio)
        assert base.vuelca() == antes, visto
    dice(panel.put(va, json={"estado_pago": "pagado", "estado_visto": "pendiente", "plan_visto": "premium"}), 200)
    assert (base.fila(h.id).estado_pago, base.fila(h.id).plan) == ("pagado", "premium")

    # Los vacíos se comparan como los muestra el panel, y uno que ya no está no «cambió»: no está.
    for vacio in (None, ""):
        otro = siembra("publicado", plan=vacio, estado_pago=vacio)
        dice(panel.put(f"/api/admin/gestion/{otro.identificador}", json={"plan": "premium", "estado_visto": "pendiente", "plan_visto": "basico"}), 200)
        assert base.fila(otro.id).plan == "premium"
    try:
        creacion.anotar_gestion(987654, estado_visto="pendiente")
        raise AssertionError("tenía que decir que no está")
    except creacion.NoEsta:
        pass


def prueba_65_borrar_uno_de_antes():
    """65. Borrar «juan» cuando existe «juan-perez» solo pide la carpeta memoriales/juan/ y no deja filas sueltas."""
    juan = siembra("publicado", familia=False, identificador="juan")
    otro = siembra("publicado", familia=False, identificador="juan-perez")
    with database.engine.begin() as conn:       # uno de antes nunca los tiene: reportarlo da 404 (prueba 72)
        conn.execute(database.Reporte.__table__.delete().where(database.Reporte.perfil_id.in_([juan.id, otro.id])))
    suyas = [t for t in base.vuelca() if t != "perfiles"]
    base.nube.pedidos.clear()
    r = p.en_el_panel().delete("/api/admin/eliminar_perfil/juan")
    assert dice(r, 200) == {"mensaje": "Perfil eliminado."}
    assert {x for q, x in base.nube.pedidos if q in ("prefijo", "destroy", "upload")} == {"memoriales/juan/"}, base.nube.pedidos
    assert ("carpeta", "memoriales/juan") in base.nube.pedidos
    assert not [k for k in base.nube.archivos if k[1].startswith("memoriales/juan/") and k[0] == "image"]
    assert [k for k in base.nube.archivos if k[1].startswith("memoriales/juan-perez/")]
    assert base.fila(juan.id) is None and base.fila(otro.id) is not None
    todo = base.vuelca()
    sueltas = [(t, llave) for t in suyas for llave, f in todo[t].items() if f.get("perfil_id") == juan.id or f.get("foto_id") in juan.fotos]
    assert not sueltas, sueltas
    dice(base.cliente().get(f"/perfil/{otro.identificador}"), 200)


def prueba_74_las_estadisticas_con_borradores():
    """74. Los borradores no cuentan, y de ellos no va ni el nombre. Los que se están borrando no salen."""
    panel = p.en_el_panel()
    antes = dice(panel.get("/api/admin/estadisticas"), 200)
    hace = datetime.datetime.utcnow() - datetime.timedelta(days=100)
    a = siembra("borrador", nombre="Nombre Secreto", visitas=7, ultima_edicion=hace, contacto_telefono="311 000 1111")
    b = siembra("publicado", visitas=5)
    siembra("borrando", nombre="Se Va", llave_hash="", visitas=9)
    r = panel.get("/api/admin/estadisticas")
    ahora = dice(r, 200)
    assert ahora["total_perfiles"] == antes["total_perfiles"] + 1
    assert ahora["total_visitas"] == antes["total_visitas"] + 5
    assert ahora["total_pendientes"] == antes["total_pendientes"] + 1
    assert len(ahora["borradores"]) == len(antes["borradores"]) + 1
    suyo = next(x for x in ahora["borradores"] if x["final"] == a.identificador[-6:])
    assert set(suyo) == {"final", "fecha_creacion", "dias_restantes", "fotos"}, suyo
    assert suyo["dias_restantes"] == 265 and suyo["fotos"] == 2, suyo
    for secreto in ("Nombre Secreto", a.identificador, "311 000 1111", "Se Va"):
        assert secreto not in r.text, secreto
    ficha = next(f for f in ahora["perfiles"] if f["identificador"] == b.identificador)
    assert ficha["reportes"] == 1 and ficha["creado_por"] == "familia"
    # Lo que dejan las visitas se modera en todos menos en los borradores.
    moderar = panel.get("/api/admin/moderacion").text
    assert "Nombre Secreto" not in moderar and "Se Va" not in moderar and base.fila(b.id).nombre in moderar


def prueba_la_lista_no_salta():
    """Una visita no cambia de puesto a nadie en el panel. En Postgres, sin pedir orden, el último tocado queda al final."""
    panel = p.en_el_panel()
    uno, dos, tres = (siembra("publicado", familia=f, visitas=0) for f in (False, True, False))
    puestos = lambda: [f["identificador"] for f in dice(panel.get("/api/admin/estadisticas"), 200)["perfiles"]]
    antes = puestos()
    assert antes[-3:] == [uno.identificador, dos.identificador, tres.identificador]
    for h in (dos, uno):
        limpia_frenos()
        dice(base.cliente().get(f"/perfil/{h.identificador}"), 200)
        assert base.fila(h.id).visitas == 1
    assert puestos() == antes


def prueba_76_por_la_ruta():
    """76. Publicar sin nombre, sin teléfono, con un teléfono raro o con una versión que no existe: el texto de cada uno."""
    limpia_frenos()
    h = siembra("borrador")
    c, url = p.con_llave(h), f"/api/homenajes/{h.identificador}/publicar"
    dice(c.put(f"/api/homenajes/{h.identificador}/clave", json={"clave": "Clavel 1948"}), 200)
    revisa = "Revisa el teléfono de la persona responsable."
    for cambios, texto in (({"contacto_nombre": " "}, "Falta el nombre de la persona responsable."),
                           ({"contacto_telefono": ""}, "Falta el teléfono de la persona responsable."),
                           ({"contacto_telefono": "31234"}, revisa), ({"contacto_telefono": "300 123 456A"}, revisa),
                           ({"autorizo": False}, "Falta marcar la frase de arriba."), ({"version": "99"}, p.GENERAL)):
        dice(c.post(url, json=dict(p.AUTORIZA, **cambios)), 400, texto)
        assert base.fila(h.id).estado == "borrador"
    # Mientras la página estaba abierta salió el texto "2": queda el que la persona leyó.
    with base.cambia(creacion, AUTORIZACIONES=dict(creacion.AUTORIZACIONES, **{"2": "Otro texto."}), VERSION_AUTORIZACION="2"):
        dice(c.post(url, json=p.AUTORIZA), 200)
    assert base.fila(h.id).autorizacion_version == "1"


def prueba_78_por_las_rutas():
    """78. Repetir publicar y corregir el contacto en el panel no tocan la autorización. Cambiar de responsable, sí."""
    limpia_frenos()
    h = siembra("publicado", con_todo=False, contacto_confirmado=1)
    c, panel = p.con_llave(h), p.en_el_panel()
    columnas = ("autorizacion_en", "autorizacion_por", "autorizacion_version")

    def firma():
        return tuple(getattr(base.fila(h.id), n) for n in columnas)
    antes = firma()
    dice(c.post(f"/api/homenajes/{h.identificador}/publicar", json=dict(p.AUTORIZA, contacto_nombre="Otra Persona")), 200)
    assert firma() == antes and base.fila(h.id).contacto_nombre == "Marta Díaz"

    def corrige(nombre, telefono):
        dice(panel.put(f"/api/admin/gestion/{h.identificador}", json={
            "contacto_nombre": nombre, "contacto_telefono": telefono, "contacto_email": "", "notas_internas": ""}), 200)
        return base.fila(h.id).contacto_confirmado
    assert corrige("Marta Díaz Ruiz", "300 123 4567") == 1, "corregir el nombre no borra que ya se habló con ella"
    assert corrige("Marta Díaz Ruiz", "300 123 4568") == 0, "con ese número todavía no se ha hablado"
    assert firma() == antes
    ficha = _ficha(panel, h)
    assert (ficha["contacto_nombre"], ficha["autorizacion_por"]) == ("Marta Díaz Ruiz", "Marta Díaz, 300 123 4567")

    dice(panel.put(f"/api/admin/contacto/{h.identificador}", json={"confirmado": True}), 200)
    assert _ficha(panel, h)["contacto_confirmado"] is True
    r = dice(c.put(f"/api/homenajes/{h.identificador}/responsable",
                   json=dict(p.AUTORIZA, contacto_nombre="Pedro Ruiz", contacto_telefono="311 222 3344")), 200)
    assert r["contacto_nombre"] == "Pedro Ruiz"
    nueva = firma()
    assert nueva[0] > antes[0] and nueva[1] == "Pedro Ruiz, 311 222 3344" and nueva[2] == "1", nueva
    assert base.fila(h.id).contacto_confirmado == 0


def prueba_81_ayudar_a_un_borrador():
    """81. Con las 6 letras del final, el panel llega a ese borrador. A un extraño no le sirven."""
    limpia_frenos()
    h, otro = siembra("borrador"), siembra("borrador")
    final, panel = h.identificador[-6:], p.en_el_panel()
    dice(base.cliente().post(f"/api/admin/enlace/{final}"), 401)
    dice(base.cliente().delete(f"/api/admin/eliminar_perfil/{final}"), 401)
    assert base.fila(h.id).estado == "borrador"
    enlace = dice(panel.post(f"/api/admin/enlace/{final}"), 200)["enlace"]
    llave = enlace.partition("#")[2]
    familia = base.cliente()
    r = dice(familia.post("/api/familia/entrar", json={"llave": llave}), 200)
    assert r["identificador"] == h.identificador and r["estado"] == "borrador" and r["url"].startswith("/crear?h=")
    assert dice(familia.get(f"/api/homenajes/{h.identificador}"), 200)["permiso"] == "llave"
    dice(p.con_llave(h).get(f"/api/homenajes/{h.identificador}"), 404)          # el enlace de antes dejó de abrir
    dice(panel.post("/api/admin/enlace/zzzzz9"), 404, p.NO_ESTA)

    assert dice(panel.delete(f"/api/admin/eliminar_perfil/{final}"), 200) == {"mensaje": "Perfil eliminado."}
    assert base.fila(h.id).estado == "borrando" and base.fila(otro.id).estado == "borrador"
    dice(familia.get(f"/api/homenajes/{h.identificador}"), 404, p.NO_ESTA)


def prueba_la_clave_desde_el_panel():
    """4.6. En uno de familia valen las reglas de la clave; en uno de antes siguen los 4 caracteres."""
    limpia_frenos()
    panel, familia, antes = p.en_el_panel(), siembra("publicado"), siembra("publicado", familia=False)
    base.nube.pedidos.clear()

    def pone(h, pin):
        return panel.put(f"/api/admin/reset_pin/{h.identificador}", json={"nuevo_pin": pin})
    assert dice(pone(familia, "4821"), 400)["detail"].startswith("A la clave le faltan letras o números.")
    assert dice(pone(familia, "123456"), 400)["detail"].startswith("Esa clave es de las primeras que alguien probaría.")
    assert dice(pone(familia, "Clavel 1948"), 200)["pin_debil"] is False
    dice(base.cliente().post(f"/api/verificar_pin/{familia.identificador}", json={"pin": "clavel1948"}), 200)
    assert dice(pone(antes, "4821"), 200)["mensaje"] == "PIN actualizado correctamente"
    dice(pone(antes, "482"), 400, "El PIN debe tener entre 4 y 20 caracteres.")
    dice(base.cliente().post(f"/api/verificar_pin/{antes.identificador}", json={"pin": "4821"}), 200)


def prueba_crear_uno_desde_el_panel():
    """4.6. El identificador no puede dañar la dirección ni compartir carpeta con uno de familia. Nace con su código."""
    limpia_frenos()
    panel = p.en_el_panel()
    datos = p.cuerpo("POST", "/crear_perfil/")["json"]
    for malo in ("Abuelo", "abuelo jose", "abuelo/jose", "-jose", "jose-", "abuelo__jose", "h12", "", "josé", "../x"):
        dice(panel.post("/crear_perfil/", json=dict(datos, identificador=malo)), 400,
             "Ese identificador no sirve. Usa letras y números, con una sola raya entre palabras y "
             "sin raya al comienzo ni al final. La h seguida solo de números está reservada.")
    dice(panel.post("/crear_perfil/", json=dict(datos, identificador="abuela-ana")), 200)
    dice(panel.post("/crear_perfil/", json=dict(datos, identificador="abuela-ana")), 400, "Ese identificador ya existe.")
    dice(panel.post("/crear_perfil/", json=dict(datos, identificador="abuela-eva", pin_familia="12")), 400,
         "El PIN debe tener entre 4 y 20 caracteres.")
    f = p.el_de("abuela-ana")
    assert f.creado_por != "familia" and not f.plan and f.estado in ("publicado", "", None) and len(f.codigo_qr) == 6
    dice(base.cliente().get("/perfil/abuela-ana"), 200)
    dice(base.cliente().post("/crear_perfil/", json=dict(datos, identificador="abuela-x")), 401)


def prueba_los_avisos_en_el_panel():
    """4.6. Primero los que nadie ha atendido. Al marcarlos bajan de la cuenta."""
    panel, h = p.en_el_panel(), siembra("publicado")
    antes = dice(panel.get("/api/admin/reportes"), 200)
    mio = next(a for a in antes["reportes"] if a["identificador"] == h.identificador)
    assert mio["motivo"] == "otro" and mio["texto"] == "Una prueba" and mio["atendido"] is False
    assert dice(panel.put(f"/api/admin/reporte/{mio['id']}", json={"atendido": True}), 200) == {"atendido": True}
    ahora = dice(panel.get("/api/admin/reportes"), 200)
    assert ahora["pendientes"] == antes["pendientes"] - 1 and len(ahora["reportes"]) == len(antes["reportes"])
    atendidos = [a["atendido"] for a in ahora["reportes"]]
    assert atendidos == sorted(atendidos) and _ficha(panel, h)["reportes"] == 0
    dice(panel.put("/api/admin/reporte/987654", json={"atendido": True}), 404, "No encontramos ese aviso.")
    dice(panel.put("/api/admin/reporte/99999999999999999999", json={"atendido": True}), 404)
    dice(base.cliente().get("/api/admin/reportes"), 401)


def prueba_el_panel_lleva_sus_estilos_adentro():
    """El aspecto del panel ya no depende del CDN de Tailwind: va en /static/admin.css, con el cache de los demas estaticos."""
    pagina = dice(p.en_el_panel().get("/admin/"), 200)
    assert "cdn.tailwindcss.com" not in pagina and "tailwind.config" not in pagina
    assert re.search(r'<link rel="stylesheet" href="/static/admin\.css\?v=[0-9a-f]{12}">', pagina), "el panel no enlaza /static/admin.css con su version"
    # El CDN dejaba su <style> de ultimo en el <head>; el enlace va en ese mismo lugar o cambia quien gana entre reglas iguales.
    assert pagina.rindex("</style>") < pagina.index("/static/admin.css") < pagina.index("</head>"), "admin.css tiene que ir despues del ultimo </style>"
    assert pagina.index("font-awesome/6.0.0/css/all.min.css") < pagina.index("/static/admin.css") and "fonts.googleapis.com" in pagina   # esos se quedan como estaban, antes
    css = base.cliente().get("/static/admin.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css") and len(css.content) < 300 * 1024, len(css.content)
    comun = base.cliente().get("/static/crear/comun.css")
    for r in (css, comun):      # los estaticos salen con ETag y sin cache-control: el ?v= del enlace es lo que renueva
        assert re.fullmatch(r'"?[0-9a-f]{8,}"?', r.headers.get("etag", "")) and "cache-control" not in r.headers, dict(r.headers)
    assert "tailwindcss v3.4.17" in css.text and "*, ::before, ::after{" in css.text and "box-sizing:border-box" in css.text     # el preflight
    for regla in (".hidden{display:none}", ".md\\:flex{display:flex}", ".md\\:text-sm{", "@media (min-width: 768px)", "@media (hover: hover)", ".sm\\:inline{"):
        assert regla in css.text, regla
    # Las clases de la plantilla se arman solo con texto fijo: el CSS generado las cubre todas.
    with open(os.path.join(base.REPO, "templates", "admin.html"), encoding="utf-8") as f:
        plantilla = f.read()
    armadas = re.findall(r'class="[^"]*\$\{[^"]*"', plantilla)
    assert all(re.match(r'class="(fas|badge-pago|insignias|acciones|accion)\b', a) for a in armadas), armadas


def prueba_el_fondo_del_panel_espera_mientras_pide_la_contrasena():
    """Al cargar, el velo de la contrasena ya esta encima: el guion deja inerte el fondo desde el principio, no solo al volver a pedirla."""
    with open(os.path.join(base.REPO, "templates", "admin.html"), encoding="utf-8") as f:
        guion = f.read()
    definicion = guion.index("function soloLaDeArriba()")
    # La llamada suelta (8 espacios, fuera de toda funcion) va justo despues de la definicion y antes de window.onload.
    suelta = re.search(r"\n {8}soloLaDeArriba\(\);", guion)
    assert suelta and definicion < suelta.start() < guion.index("window.onload"), "falta llamar soloLaDeArriba() al cargar"
    assert "f.inert = conClave || abiertas.length > 0" in guion


def prueba_la_puerta_del_panel_se_cierra_tras_seis_fallos():
    """Seis contrasenas malas, 401 cada una; la septima, 429 con cuanto esperar. El panel muestra ese texto y no «Contraseña incorrecta»."""
    limpia_frenos()
    cliente = base.cliente()
    for _ in range(6):
        dice(cliente.post("/api/admin/login", json={"password": "no-es"}), 401, "Contraseña incorrecta")
    r = dice(cliente.post("/api/admin/login", json={"password": "no-es"}), 429)
    assert re.fullmatch(r"Demasiados intentos fallidos\. Vuelve a intentarlo en \d+ minutos\.", r["detail"]), r
    dice(cliente.post("/api/admin/login", json={"password": "admin123"}), 429)       # ni la buena entra mientras dure
    limpia_frenos()
    dice(cliente.post("/api/admin/login", json={"password": "admin123"}), 200)
    # El JavaScript del panel pone el detail del 429 en el mismo aviso de siempre, sin ventanas emergentes.
    with open(os.path.join(base.REPO, "templates", "admin.html"), encoding="utf-8") as f:
        plantilla = f.read()
    funcion = plantilla[plantilla.index("function verificarPassword()"):plantilla.index("function cerrarSesion()")]
    assert "res.status === 429" in funcion and "detalle: d.detail" in funcion and "alert(" not in funcion
    assert "getElementById('errorTexto').textContent = (e && e.detalle) || 'Contraseña incorrecta.'" in funcion
    assert '<span id="errorTexto">Contraseña incorrecta.</span>' in plantilla


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_panel")
