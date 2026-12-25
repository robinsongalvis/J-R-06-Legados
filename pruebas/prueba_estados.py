"""Los cambios de estado, pedidos como los pide la página: pruebas 22 a 24.

Las reglas, orden por orden, se prueban en prueba_creacion.py. Aquí se mira que las rutas
contesten lo que dice la tabla, con la guardia por delante."""

import datetime
import hashlib
import itertools
import time

import base

import creacion
from peticiones import AUTORIZA, EN_REVISION, NO_ESTA, SE_QUITO, con_llave, dice, dos_a_la_vez, el_de, limpia_frenos
from prueba_creacion import CASOS, TABLA, TEXTOS, YA

CAMBIO = "Este homenaje cambió hace un momento. Vuelve a abrirlo."
ESCRIBENOS = "Para ocultar este homenaje, escríbenos."
RUTAS = {"publicar": ("POST", "/publicar"), "borrar_borrador": ("DELETE", ""), "guardar": ("POST", "/guardar"),
         "mostrar": ("POST", "/mostrar"), "quitar": ("POST", "/quitar"), "deshacer": ("POST", "/deshacer")}
DEL_PANEL = ("retirar", "volver_a_mostrar", "borrar_desde_panel")


def _siembra(caso):
    """Uno en ese caso, con una llave que sirve también en los de antes."""
    mas = dict(CASOS[caso])
    if not mas.get("familia", True):
        llave = hashlib.md5(f"{caso}{time.time()}".encode()).hexdigest()
        h = base.siembra(con_todo=False, llave_hash=hashlib.sha256(llave.encode()).hexdigest(), **mas)
        h.llave = llave
        return h
    return base.siembra(con_todo=False, **mas)


def _pide(cliente, orden, cual):
    metodo, sigue = RUTAS[orden]
    return cliente.request(metodo, f"/api/homenajes/{cual}{sigue}", **({"json": AUTORIZA} if orden == "publicar" else {}))


def _lo_que_toca(orden, caso):
    """(código, texto) si no se puede, o el estado en que queda. La guardia contesta antes que la tabla."""
    if caso == "borrando":
        return 404, NO_ESTA
    if caso in ("retirado", "retirado_quitado", "antes_retirado"):
        return 403, EN_REVISION
    if caso == "quitado" and orden not in ("mostrar", "quitar", "deshacer"):
        return 409, SE_QUITO
    if caso == "antes":
        return 409, CAMBIO if orden == "publicar" else ESCRIBENOS
    if orden == "publicar" and caso == "sin_clave":
        return 400, "Falta la clave de la familia."
    toca = TABLA[orden][caso]
    return (409, TEXTOS[toca]) if isinstance(toca, str) else toca[0]


def prueba_22_cada_orden_por_su_ruta():
    """22. Las 6 rutas sobre los 11 casos: lo de la tabla, y si no tocaba, la fila queda como estaba."""
    hoy = creacion.dia_colombia()
    for orden, caso in itertools.product(RUTAS, CASOS):
        limpia_frenos()
        h = _siembra(caso)
        antes = base.fila(h.id)
        r, toca = _pide(con_llave(h), orden, h.identificador), _lo_que_toca(orden, caso)
        despues, donde = base.fila(h.id), (orden, caso)
        if isinstance(toca, tuple):
            dice(r, *toca)
            assert all(getattr(antes, c.name) == getattr(despues, c.name) for c in antes.__table__.columns), donde
            continue
        sale = dice(r, 200)
        assert creacion.estado_de(despues) == toca, donde
        if orden == "borrar_borrador":
            assert sale == {"borrado": True} and despues.llave_hash == "", donde
        elif orden != "publicar":
            espera = {"estado": toca, "se_borra_el": None, "quitado_el": None, "a_la_vista": toca == "publicado"}
            if orden == "quitar" and caso == "quitado":       # repetirlo no le da más días
                espera.update(se_borra_el="2027-01-03", quitado_el="2027-01-03")
            elif orden == "quitar":
                espera.update(se_borra_el=(hoy + datetime.timedelta(days=30)).isoformat(), quitado_el=hoy.isoformat())
            assert sale == espera, (donde, sale)


def prueba_22_repetir_el_boton():
    """22. Tocar dos veces por mala señal contesta igual las dos, y no mueve la fecha."""
    for caso, orden in (("publicado", "guardar"), ("oculto", "mostrar"), ("publicado", "quitar"), ("quitado", "deshacer")):
        h = _siembra(caso)
        cliente = con_llave(h)
        una, otra = (dice(_pide(cliente, orden, h.identificador), 200) for _ in range(2))
        assert una == otra, orden
    # Un borrador borrado ya no abre: la página toma ese 404 como «ya está borrado».
    h = _siembra("borrador")
    r = _pide(con_llave(h), "borrar_borrador", h.identificador)
    assert dice(r, 200) == {"borrado": True} and f'familia_{h.id}=""; ' in str(r.headers.get_list("set-cookie"))
    dice(_pide(con_llave(h), "borrar_borrador", h.identificador), 404, NO_ESTA)


def _pasa(orden, h):
    """La orden de la familia por su ruta; la del dueño, como la lanza el panel. Contesta el código."""
    if orden in RUTAS:
        return _pide(con_llave(h), orden, h.identificador).status_code
    try:
        creacion.cambiar_estado(orden, h.id)
        return 200
    except creacion.NoEsta:
        return 404
    except creacion.Choque:
        return 409


def _quedo(h):
    p = base.fila(h.id)
    return creacion.estado_de(p), p.se_borra_en is None, p.quitado_en is None, p.estado_previo, bool(p.llave_hash)


def prueba_23_dos_rutas_a_la_vez():
    """23. Cada pareja a la vez, 60 rondas: queda como si una hubiera ido después de la otra."""
    casos = ("borrador", "publicado", "oculto", "quitado", "retirado")
    parejas = [p for p in itertools.combinations(list(RUTAS) + list(DEL_PANEL), 2) if p[0] in RUTAS]
    for a, b in parejas:
        posibles = {}
        for caso in casos:
            posibles[caso] = set()
            for primera, segunda in ((a, b), (b, a)):
                limpia_frenos()
                h = _siembra(caso)
                _pasa(primera, h), _pasa(segunda, h)
                posibles[caso].add(_quedo(h))
        for i in range(60):
            caso = casos[i % len(casos)]
            limpia_frenos()
            h = _siembra(caso)
            codigos = dos_a_la_vez(lambda: _pasa(a, h), lambda: _pasa(b, h))
            quedo = _quedo(h)
            assert set(codigos) <= {200, 403, 404, 409}, (a, b, caso, codigos)
            assert quedo in posibles[caso], (a, b, caso, codigos, quedo, posibles[caso])
            assert quedo[0] != "publicado" or quedo[1], "publicado con fecha de borrado"
    print(f"           {len(parejas)} parejas")


def prueba_24_retirado_en_medio():
    """24. Publicar, quitar, que el dueño lo retire y lo vuelva a mostrar, y deshacer: publicado, con 30 días nuevos."""
    h = _siembra("borrador")
    cliente = con_llave(h)
    dice(_pide(cliente, "publicar", h.identificador), 200)
    cual = base.fila(h.id).identificador
    dice(_pide(cliente, "quitar", cual), 200)
    # Lo quitó hace 12 días.
    import database
    P, hace = database.PerfilDifunto, datetime.timedelta(days=12)
    with database.SessionLocal() as db:
        p = db.get(P, h.id)
        p.se_borra_en, p.quitado_en = p.se_borra_en - hace, p.quitado_en - hace
        db.commit()
    vieja = base.fila(h.id).se_borra_en
    creacion.cambiar_estado("retirar", h.id)
    for orden in ("deshacer", "mostrar", "quitar"):
        dice(_pide(cliente, orden, cual), 403, EN_REVISION)
    datos = dice(cliente.get(f"/api/homenajes/{cual}"), 200)
    assert (datos["estado"], datos["se_borra_el"]) == ("retirado", None)
    creacion.cambiar_estado("volver_a_mostrar", h.id)
    assert datetime.timedelta(days=11, hours=23) < base.fila(h.id).se_borra_en - vieja < datetime.timedelta(days=12, hours=1)
    datos = dice(cliente.get(f"/api/homenajes/{cual}"), 200)
    assert datos["se_borra_el"] == (creacion.dia_colombia() + datetime.timedelta(days=30)).isoformat()
    assert dice(_pide(cliente, "deshacer", cual), 200) == {
        "estado": "publicado", "se_borra_el": None, "quitado_el": None, "a_la_vista": True}
    assert base.cliente().get(f"/perfil/{cual}").status_code == 200 and el_de(cual).estado_previo == ""
