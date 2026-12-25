"""El día del último cambio, y los enlaces de un familiar a otro homenaje (pruebas 64 y 73 de ESPEC_SERVIDOR.md)."""

import os
from datetime import datetime

import base
from base import siembra
import peticiones as p
from peticiones import dice, limpia_frenos, pide
from prueba_guardia import DE_VISITA, SOLO_LLAVE

HACE_MUCHO = datetime(2026, 1, 2, 3, 4, 5)
# No le cambian nada al homenaje: entrar, y guardar la llave en otro aparato.
SOLO_ENTRAR = {"/api/verificar_pin/{identificador}", "/api/familia/recordar/{identificador}", "/api/familia/reconocer/{identificador}"}
CON_CASO = {
    ("POST", "/api/homenajes/{identificador}/publicar"): ("borrador", {}),
    ("DELETE", "/api/homenajes/{identificador}"): ("borrador", {}),
    ("POST", "/api/homenajes/{identificador}/mostrar"): ("guardado", {}),
    ("POST", "/api/homenajes/{identificador}/deshacer"): (
        "guardado", dict(quitado_en=HACE_MUCHO, se_borra_en=datetime(2099, 1, 1), estado_previo="publicado")),
}


def _siembra(metodo="", direccion=""):
    estado, mas = CON_CASO.get((metodo, direccion), ("publicado", {}))
    clave = dict(pin_familia="", pin_hash=base.sitio().hashear_pin(p.PIN)) if estado == "borrador" else p.CON_CLAVE
    return siembra(estado, plan="premium", ultima_edicion=HACE_MUCHO, **clave, **mas)      # sin clave guardada no se publica


def _se_movio(h):
    return base.fila(h.id).ultima_edicion != HACE_MUCHO


def _que_cambian():
    return [(m, d) for m, d in p.con_parametro()
            if m != "GET" and (m, d) not in DE_VISITA and d not in SOLO_ENTRAR and not d.startswith("/api/admin/")]


def prueba_64_lo_que_cambia_la_familia():
    """64. Cada ruta que cambia algo, con llave, con clave y desde el panel: mueve `ultima_edicion`. Si no se pudo, no."""
    rutas, vistas = _que_cambian(), 0
    assert len(rutas) >= 28, rutas
    for metodo, direccion in rutas:
        for papel in ("llave", "clave", "panel"):
            if papel != "llave" and ((metodo, direccion) in SOLO_LLAVE):
                continue
            quien, h = f"{metodo} {direccion} {papel}", _siembra(metodo, direccion)
            limpia_frenos()
            r = pide(p.PAPELES[papel](h), metodo, direccion, p.numeros(h))
            assert r.status_code < 400, (quien, r.status_code, r.text[:200])
            assert _se_movio(h), quien
            vistas += 1
        h = _siembra(metodo, direccion)       # un extraño no la mueve
        limpia_frenos()
        assert pide(base.cliente(), metodo, direccion, p.numeros(h)).status_code in (403, 404), (metodo, direccion)
        assert not _se_movio(h), f"{metodo} {direccion}, un extraño"
    print(f"           {vistas} cambios en {len(rutas)} rutas")


def prueba_64_lo_que_deja_una_visita():
    """64. Una vela, un mensaje, un me gusta o un comentario de un visitante no la mueven. Mirar tampoco."""
    for metodo, direccion in sorted(DE_VISITA & set(p.con_parametro())):
        h = _siembra()
        limpia_frenos()
        r = pide(base.cliente(), metodo, direccion, p.numeros(h))
        assert r.status_code < 400, (direccion, r.status_code, r.text[:200])
        assert not _se_movio(h), direccion
    h = _siembra()
    for direccion in ("/perfil/{identificador}", "/api/homenajes/{identificador}", "/api/homenajes/{identificador}/enlace"):
        assert pide(p.con_llave(h), "GET", direccion, p.numeros(h)).status_code == 200, direccion
        assert not _se_movio(h), direccion
    r = p.con_llave(h).patch(f"/api/homenajes/{h.identificador}", json={"no_existe": 1})
    assert r.status_code == 400 and not _se_movio(h), r.text


def prueba_64_uno_de_antes_no_la_lleva():
    """64. En los memoriales de antes no hay año que contar: la columna sigue vacía."""
    h = siembra("publicado", familia=False, **p.CON_CLAVE)
    dice(pide(p.con_clave(), "PUT", "/api/tema/{identificador}", p.numeros(h)), 200)
    assert base.fila(h.id).ultima_edicion is None


def prueba_el_mismo_momento_dos_veces():
    """Si la respuesta se pierde, el celular lo manda otra vez: queda uno solo. En los de antes, como hoy."""
    import database
    for familia in (True, False):
        h = siembra("publicado", familia=familia, **p.CON_CLAVE)
        c = p.con_clave()
        for anio in ("1981", "1981", "1982"):
            dice(c.post(f"/agregar_momento/{h.identificador}", json={"titulo": "El viaje", "anio": anio, "descripcion": "En bus."}), 200)
        with database.SessionLocal() as db:
            anios = sorted(m.anio for m in db.query(database.MomentoInolvidable).filter_by(perfil_id=h.id, titulo="El viaje"))
        assert anios == (["1981", "1982"] if familia else ["1981", "1981", "1982"]), anios


def prueba_el_mismo_momento_dos_veces_a_la_vez():
    """Las dos peticiones llegan juntas: la segunda espera a la primera, y también queda uno solo."""
    import threading
    import database
    if os.environ["DATABASE_URL"].startswith("postgres") and not base.POSTGRES_COMPLETO:
        raise base.Omitida("el Postgres de prueba atiende una sola conexión a la vez")
    for ronda in range(8):
        h, juntos, codigos = siembra("publicado", **p.CON_CLAVE), threading.Barrier(2), []

        def manda():
            c = p.con_clave()
            juntos.wait()
            codigos.append(c.post(f"/agregar_momento/{h.identificador}", json={"titulo": "El viaje", "anio": "1981", "descripcion": ""}).status_code)
        hilos = [threading.Thread(target=manda) for _ in range(2)]
        [x.start() for x in hilos]
        [x.join() for x in hilos]
        with database.SessionLocal() as db:
            quedaron = db.query(database.MomentoInolvidable).filter_by(perfil_id=h.id, titulo="El viaje").count()
        assert (quedaron, codigos) == (1, [200, 200]), (ronda, quedaron, codigos)


def prueba_una_foto_de_su_galeria_para_alguien():
    """El formulario de una persona deja escoger una foto de la galería: se guarda, y ni quitar a la persona ni quitar la foto daña lo otro."""
    import database
    h, otro = siembra("publicado"), siembra("publicado")
    c = p.con_llave(h)
    with database.SessionLocal() as db:
        suya, ajena = (db.get(database.FotoGaleria, x.foto_id).url_foto for x in (h, otro))
    esta = lambda url: any(base.nube.direccion(cual, tipo) == url for tipo, cual in base.nube.archivos)
    nuevo = dice(c.post(f"/api/familiar/{h.identificador}", json={"nombre": "Luz", "relacion": "Prima", "foto_url": suya}), 200)["id"]
    dice(c.put(f"/api/familiar/{h.familiar_id}", json={"nombre": "Marta", "relacion": "Hija", "foto_url": suya}), 200)
    dice(c.post(f"/api/familiar/{h.identificador}", json={"nombre": "Eva", "relacion": "Prima", "foto_url": ajena}), 400)
    dice(c.delete(f"/api/familiar/{nuevo}"), 200)
    assert esta(suya), "quitar a la persona se llevó la foto de la galería"


def _pariente(memorial, **mas):
    return dict({"nombre": "Pedro Díaz", "relacion": "Hermano", "memorial_id": memorial}, **mas)


def _enlaces(h, quien=None):
    """El enlace de cada familiar, en las dos rutas que lo cuentan."""
    c = quien or base.cliente()
    lista = dice(c.get(f"/api/familiares/{h.identificador}"), 200)
    lista = lista if isinstance(lista, list) else lista["familiares"]
    dibujo = dice(c.get(f"/api/arbol/{h.identificador}"), 200)["familiares"]
    una, otra = ({f["id"]: f["memorial_id"] for f in filas} for filas in (lista, dibujo))
    assert una == otra, (una, otra)
    return una


def _en_la_base(familiar_id):
    import database
    with database.SessionLocal() as db:
        return db.get(database.FamiliarArbol, familiar_id).memorial_id


def prueba_73_enlazar_a_uno_cerrado():
    """73. Un familiar no se enlaza a un borrador ni a ninguno que la gente no pueda abrir: 400, igual que si no existiera."""
    cerrados = {
        "borrador": siembra("borrador").identificador, "oculto": siembra("guardado").identificador,
        "retirado": siembra("retirado").identificador, "borrando": siembra("borrando").identificador,
        "sin pagar": siembra("publicado", publicado_en=HACE_MUCHO).identificador, "inventado": "nadie-conocido-zzzzzz"}
    for familia in (True, False):
        h = siembra("publicado", familia=familia, **p.CON_CLAVE)
        c = p.con_clave()
        for nota, cual in cerrados.items():
            limpia_frenos()
            r = c.post(f"/api/familiar/{h.identificador}", json=_pariente(cual))
            assert dice(r, 400) == {"detail": "No encontramos ese homenaje."}, nota
            r = c.put(f"/api/familiar/{h.familiar_id}", json=_pariente(cual, relacion="Hija"))
            assert dice(r, 400) == {"detail": "No encontramos ese homenaje."}, nota
        assert cerrados["borrador"] not in str(_enlaces(h)), "quedó enlazado"
        assert len(_enlaces(h)) == 3, "se agregó alguien con un 400"


def prueba_73_ocultar_uno_enlazado():
    """73. Si el enlazado se oculta, su dirección sale vacía; al volver a mostrarse, el enlace está donde estaba."""
    otro, h = siembra("publicado"), siembra("publicado", **p.CON_CLAVE)
    c, suyo = p.con_clave(), p.con_llave(otro)
    nuevo = dice(c.post(f"/api/familiar/{h.identificador}", json=_pariente(otro.identificador)), 200)["id"]
    assert _enlaces(h)[nuevo] == otro.identificador

    dice(suyo.post(f"/api/homenajes/{otro.identificador}/guardar"), 200)
    for quien in (None, c, p.con_llave(h), p.en_el_panel()):
        assert _enlaces(h, quien)[nuevo] == ""
    assert otro.identificador not in base.cliente().get(f"/perfil/{h.identificador}").text
    assert _en_la_base(nuevo) == otro.identificador

    # La familia corrige el nombre mientras tanto: el formulario devuelve el enlace en blanco y no se pierde.
    dice(c.put(f"/api/familiar/{nuevo}", json=_pariente("", nombre="Pedro José Díaz")), 200)
    assert _en_la_base(nuevo) == otro.identificador
    dice(suyo.post(f"/api/homenajes/{otro.identificador}/mostrar"), 200)
    assert _enlaces(h)[nuevo] == otro.identificador
    # Con el otro a la vista, dejarlo en blanco sí es quitarlo.
    dice(c.put(f"/api/familiar/{nuevo}", json=_pariente("", nombre="Pedro José Díaz")), 200)
    assert _en_la_base(nuevo) == "" and _enlaces(h)[nuevo] == ""


# ==========================================
# ADENDA 1: LO QUE LA FAMILIA PUEDE QUITAR
# ==========================================
def _en_la_nube(url):
    return any(base.nube.direccion(cual, tipo) == url for tipo, cual in base.nube.archivos)


def prueba_adenda_1_quitar():
    """ADENDA 1. Vela, comentario, voz y lugar se van de verdad, repetir la voz o el lugar no es un error, y lo ajeno da 404."""
    import database
    for familia in (True, False):
        h, otro = (siembra("publicado", familia=familia, velas=5, mapa_lat="6.4", mapa_lng="-73.3", mapa_direccion="Cementerio",
                           mapa_descripcion="Al fondo", mapa_privacidad="familia", **p.CON_CLAVE) for _ in range(2))
        c, camino = p.con_clave(), f"/api/homenajes/{h.identificador}"
        with database.SessionLocal() as db:
            anonima = db.query(database.VelaEncendida).filter_by(perfil_id=h.id, duracion_horas=0).first().id
        antes = base.vuelca()
        for cual in (f"velas/{otro.vela_id}", f"velas/{anonima}", "velas/987654", f"comentarios/{otro.comentario_id}", "comentarios/987654"):
            limpia_frenos()
            dice(c.delete(f"{camino}/{cual}"), 404, p.NO_ESTA)
        for cual in (f"velas/{h.vela_id}", f"comentarios/{h.comentario_id}", "voz", "lugar"):
            r = base.cliente().delete(f"{camino}/{cual}")
            assert r.status_code == 403, (cual, r.text)
        assert base.vuelca() == antes, "cambió algo sin permiso o con un 404"

        limpia_frenos()
        assert dice(c.delete(f"{camino}/velas/{h.vela_id}"), 200) == {"mensaje": "Listo. Esa vela ya no aparece."}
        assert dice(c.delete(f"{camino}/comentarios/{h.comentario_id}"), 200) == {"mensaje": "Listo. Ese comentario ya no aparece."}
        voz = base.fila(h.id).audio_voz
        assert voz and _en_la_nube(voz), voz
        for _ in range(2):
            assert dice(c.delete(f"{camino}/voz"), 200) == {"mensaje": "Listo. Su voz ya no aparece."}
            assert dice(c.delete(f"{camino}/lugar"), 200) == {"mensaje": "Listo. El lugar ya no aparece."}
        fila = base.fila(h.id)
        assert (fila.velas, fila.audio_voz) == (4, "") and not _en_la_nube(voz)
        assert [fila.mapa_lat, fila.mapa_lng, fila.mapa_direccion, fila.mapa_descripcion, fila.mapa_privacidad] == ["", "", "", "", "publico"]
        with database.SessionLocal() as db:
            assert db.get(database.VelaEncendida, h.vela_id) is None and db.get(database.ComentarioFoto, h.comentario_id) is None
            assert db.get(database.VelaEncendida, otro.vela_id) and db.get(database.ComentarioFoto, otro.comentario_id)
        assert _en_la_nube(base.fila(otro.id).audio_voz)


def prueba_el_aviso_no_deja_la_base_tomada():
    """Mientras sale el correo de un recuerdo, su petición ya soltó la base: en un entierro llegan muchos a la vez."""
    import database
    import notificaciones
    h, tomadas = siembra("publicado"), []

    def avisa(*que):
        tomadas.append((que[1], database.engine.pool.checkedout()))
    c = base.cliente()
    limpia_frenos()
    with base.cambia(notificaciones, avisar_nuevo_recuerdo=avisa):
        for direccion in ("/dejar_mensaje/{identificador}", "/api/velas_muro/{identificador}", "/api/comentar_foto/{foto_id}"):
            assert pide(c, "POST", direccion, p.numeros(h)).status_code == 200
    assert tomadas == [("mensaje", 0), ("vela", 0), ("comentario", 0)], tomadas


def prueba_todo_lo_anterior_en_postgres():
    """Este mismo archivo contra Postgres, que es el motor del sitio publicado."""
    if not os.environ["DATABASE_URL"].startswith("postgres"):
        base.en_postgres("prueba_edicion")
