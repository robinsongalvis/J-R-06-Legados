"""La limpieza: qué borra, qué no borra nunca, y qué pasa si se corta a la mitad."""

import datetime
import os
import threading
import time

import base
from sqlalchemy import event, select, text

import creacion
import database
import subidas

base.nube_para_borrar()       # la limpieza se prueba sin abrir el sitio

P = database.PerfilDifunto
EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
AHORA = datetime.datetime.utcnow()
AYER = AHORA - datetime.timedelta(days=1)

if not EN_POSTGRES:
    # SQLite no cuida los vínculos si no se le pide, y Postgres sí. Con esto fallan igual.
    @event.listens_for(database.engine, "connect")
    def _cuida_los_vinculos(conexion, _):
        conexion.execute("PRAGMA foreign_keys=ON")
    database.engine.dispose()


def _limpia(ahora=None):
    return creacion.limpiar_una_vuelta(ahora or AHORA, base.nube.borrar_archivo)


def _vacia():
    """Cada prueba empieza sin homenajes: así se puede contar todo lo que queda."""
    with database.engine.begin() as conn:
        conn.execute(text("UPDATE familiares_arbol SET padre_id=NULL, pareja_id=NULL, rama_id=NULL"))
        for tabla in reversed(database.Base.metadata.sorted_tables):
            conn.execute(tabla.delete())
    base.nube.vaciar()


def _sueltas():
    """Las filas que nombran un homenaje o una foto que ya no está."""
    faltan = []
    with database.engine.connect() as conn:
        for tabla in database.Base.metadata.sorted_tables:
            if "perfil_id" in tabla.c:
                faltan += [(tabla.name, f) for f in conn.execute(select(tabla.c.perfil_id).where(
                    tabla.c.perfil_id.notin_(select(P.id)))).scalars()]
        faltan += [("comentarios_foto", f) for f in conn.execute(select(database.ComentarioFoto.id).where(
            database.ComentarioFoto.foto_id.notin_(select(database.FotoGaleria.id)))).scalars()]
        if not EN_POSTGRES:
            faltan += [tuple(f) for f in conn.execute(text("PRAGMA foreign_key_check"))]
    return faltan


def _cuantas():
    return {tabla: len(filas) for tabla, filas in base.vuelca().items()}


def _solo_de(todo, sin):
    """Lo que hay en la base que no es de esos homenajes."""
    fotos = {k for k, f in todo["fotos_galeria"].items() if f["perfil_id"] in sin}
    return {tabla: {k: f for k, f in filas.items() if f.get("perfil_id") not in sin
                    and not (tabla == "perfiles" and f["id"] in sin)
                    and not (tabla == "comentarios_foto" and (f["foto_id"],) in fotos)}
            for tabla, filas in todo.items() if tabla != "cupos"}


def prueba_60_que_se_borra_y_que_no():
    """60. Se van el borrador de un año, el quitado hace 30 días y el que estaba en borrando. Lo demás queda idéntico."""
    _vacia()
    todos = base.los_seis()
    hace = lambda dias: AHORA - datetime.timedelta(days=dias)
    todos.update(
        borrador_viejo=base.siembra("borrador", ultima_edicion=hace(366)),
        borrador_casi=base.siembra("borrador", ultima_edicion=hace(364)),
        quitado_cumplido=base.siembra("guardado", quitado_en=AYER, se_borra_en=AYER, estado_previo="publicado"),
        retirado_cumplido=base.siembra("retirado", quitado_en=AYER, se_borra_en=AYER, estado_previo="publicado"),
        publicado_viejo=base.siembra("publicado", ultima_edicion=hace(900), publicado_en=hace(900)),
        # Memoriales de antes con todo lo que en uno de familia llevaría a borrarlo.
        antes_borrando=base.siembra("borrando", familia=False),
        antes_viejo=base.siembra("borrador", familia=False, ultima_edicion=hace(900)),
        antes_quitado=base.siembra("guardado", familia=False, se_borra_en=AYER, quitado_en=AYER),
        sin_autor=base.siembra("guardado", familia=False, creado_por=None, se_borra_en=AYER),
    )
    se_van = {todos[c].id: todos[c] for c in ("borrador_viejo", "quitado_cumplido", "borrando")}
    antes, archivos = base.vuelca(), dict(base.nube.archivos)
    assert _limpia() == {"marcados": 2, "borrados": 3, "fallaron": 0}
    despues = base.vuelca()
    assert {k[0] for k in antes["perfiles"]} - {k[0] for k in despues["perfiles"]} == set(se_van)
    assert _solo_de(antes, se_van) == _solo_de(despues, ()), "tocó algo de otro homenaje"
    assert not _sueltas(), _sueltas()
    carpetas = tuple(h.carpeta + "/" for h in se_van.values())
    assert base.nube.archivos == {k: v for k, v in archivos.items() if not k[1].startswith(carpetas)}
    assert _limpia() == {"marcados": 0, "borrados": 0, "fallaron": 0}, "la segunda vuelta no tiene qué hacer"
    assert base.vuelca() == despues


def prueba_60_los_otros_vencen_cuando_toca():
    """60. A los 31 días se va el quitado, y a los 13 meses los borradores. Nunca uno publicado, oculto, retirado o de antes."""
    _vacia()
    todos = base.los_seis()
    _limpia(AHORA + datetime.timedelta(days=31))
    assert {c for c, h in todos.items() if base.fila(h.id)} == set(todos) - {"quitado", "borrando"}
    _limpia(AHORA + datetime.timedelta(days=400))
    assert {c for c, h in todos.items() if base.fila(h.id)} == {"publicado", "oculto", "retirado", "vencido", "antes", "antes_retirado"}
    assert not _sueltas()


def prueba_61_con_la_nube_caida():
    """61. No se borra ninguna fila, y se termina en la vuelta siguiente. Al quinto fallo, un solo aviso."""
    _vacia()
    h = base.siembra("guardado", quitado_en=AYER, se_borra_en=AYER, estado_previo="publicado")
    otro = base.siembra("borrando", llave_hash="")
    antes = _cuantas()
    base.nube.caida = True
    with base.anota_avisos() as avisos:
        for vuelta in range(1, 8):
            assert _limpia() == {"marcados": int(vuelta == 1), "borrados": 0, "fallaron": 2}
            assert _cuantas() == antes, "se fue una fila con los archivos todavía en la nube"
            p = base.fila(h.id)
            assert (p.estado, p.limpieza_fallos, p.llave_hash) == ("borrando", vuelta, "")
            assert len(avisos) == (2 if vuelta >= 5 else 0), "un aviso por homenaje, al quinto"
        assert avisos[0][0] == "Un homenaje no se ha podido borrar" and "Rosalba" not in avisos[0][1]
        base.nube.caida = False
        assert _limpia() == {"marcados": 0, "borrados": 2, "fallaron": 0}
        assert len(avisos) == 2
    assert base.fila(h.id) is None and base.fila(otro.id) is None and not base.nube.archivos and not _sueltas()


def prueba_61_uno_que_falla_no_detiene_a_los_demas():
    """61. Los que fallan pasan al final: con 20 dañados adelante, el que sigue se borra en la vuelta siguiente."""
    _vacia()
    malos = [base.siembra("borrando", llave_hash="") for _ in range(20)]
    bueno = base.siembra("borrando", llave_hash="")

    def borrar(url):
        return f"/{bueno.carpeta}/" in url and base.nube.borrar_archivo(url)
    primera = creacion.limpiar_una_vuelta(AHORA, borrar)
    segunda = creacion.limpiar_una_vuelta(AHORA + datetime.timedelta(hours=6), borrar)
    assert (primera["fallaron"] + segunda["fallaron"], primera["borrados"] + segunda["borrados"]) == (39, 1), (primera, segunda)
    assert base.fila(bueno.id) is None and all(base.fila(m.id) for m in malos)


def prueba_61_un_corte_a_la_mitad():
    """61. El proceso muere entre los archivos o entre las filas: queda en borrando y la vuelta siguiente lo termina."""
    if EN_POSTGRES and not base.POSTGRES_COMPLETO:
        raise base.Omitida("el Postgres de prueba atiende una sola conexión, y el proceso cortado la deja ocupada")
    entre_archivos = """
import os, creacion
veces = []
def borrar(url):
    veces.append(url)
    if len(veces) == 3: os._exit(9)
    return True
creacion.limpiar_una_vuelta(None, borrar)"""
    entre_filas = """
import os, creacion, database, subidas
from sqlalchemy import event
base.nube_para_borrar()
@event.listens_for(database.engine, "after_cursor_execute")
def _(conn, cursor, orden, *resto):
    if "FROM velas_encendidas" in orden: os._exit(9)
creacion.limpiar_una_vuelta(None, lambda url: True)"""
    for codigo in (entre_archivos, entre_filas):
        _vacia()
        h = base.siembra("borrando", llave_hash="")
        antes = _cuantas()
        corte = base.en_otro_proceso(codigo)
        assert corte.returncode == 9, corte.stderr[-1500:]
        assert _cuantas() == antes, "el corte dejó el homenaje a medias"
        assert _limpia()["borrados"] == 1
        assert base.fila(h.id) is None and not base.nube.archivos and not _sueltas()


def prueba_61_dos_procesos_limpian_a_la_vez():
    """61. En un despliegue hay dos procesos a la vez: los dos limpian, y queda bien."""
    if EN_POSTGRES and not base.POSTGRES_COMPLETO:
        raise base.Omitida("el Postgres de prueba atiende una sola conexión a la vez")
    _vacia()
    todos = [base.siembra("borrando", llave_hash="") for _ in range(12)]
    queda = base.siembra("publicado")
    salidas = []
    hilos = [threading.Thread(target=lambda: salidas.append(base.en_otro_proceso(
        "import creacion, subidas; base.nube_para_borrar(); print(creacion.limpiar_una_vuelta(None, lambda url: True))"))) for _ in range(2)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    for s in salidas:
        assert s.returncode == 0 and "'fallaron': 0" in s.stdout, (s.stdout, s.stderr[-1500:])
    assert not [h for h in todos if base.fila(h.id)] and base.fila(queda.id) and not _sueltas()


def prueba_60_tambien_lo_que_la_base_no_conoce():
    """60. Una foto que se probó para alguien del árbol y se cambió no está en la base: también se va, y sin llevarse la carpeta del vecino."""
    base.sitio()
    _vacia()
    h = base.siembra("borrador", con_todo=False)
    base.nube.pon(f"{h.carpeta}/familiares/probada")
    base.nube.pon(f"{h.carpeta}/voz/probada", "video")
    vecina = base.nube.pon(f"{h.carpeta}0/familiares/suya")
    r = base.cliente(cookies={f"familia_{h.id}": h.llave}).delete(f"/api/homenajes/{h.identificador}")
    assert r.status_code == 200, r.text
    assert _limpia()["borrados"] == 1
    assert base.fila(h.id) is None and list(base.nube.archivos) == [("image", f"{h.carpeta}0/familiares/suya")], (vecina, base.nube.archivos)


def prueba_61_si_la_carpeta_no_se_puede_borrar():
    """61. Si la nube falla con la carpeta, o avisa que faltan archivos, las filas esperan a la vuelta siguiente."""
    import cloudinary.api
    base.sitio()
    _vacia()
    h = base.siembra("borrando", llave_hash="", con_todo=False)
    base.nube.pon(f"{h.carpeta}/familiares/probada")

    def cae(*a, **k):
        raise RuntimeError("La nube de mentira está caída")
    for falla in (cae, lambda *a, **k: {"deleted": {}, "partial": True}):
        with base.cambia(cloudinary.api, delete_resources_by_prefix=falla):
            assert _limpia()["fallaron"] == 1
        assert base.fila(h.id).estado == "borrando"
    assert _limpia()["borrados"] == 1 and base.fila(h.id) is None and not base.nube.archivos


def prueba_61_la_carpeta_que_usa_uno_de_antes():
    """61. El panel dejaba crear uno llamado «h7». Al borrar el homenaje 7, las fotos de ese otro quedan."""
    import subidas
    base.sitio()
    _vacia()
    h = base.siembra("borrando", llave_hash="")
    antes = base.siembra("publicado", familia=False, identificador=f"h{h.id}", con_todo=False)
    ajena = base.nube.pon(f"memoriales/h{h.id}/galeria/de-antes")
    assert _limpia()["borrados"] == 1 and base.fila(h.id) is None and base.fila(antes.id)
    assert list(base.nube.archivos) == [("image", f"memoriales/h{h.id}/galeria/de-antes")], (ajena, base.nube.archivos)
    # Y nunca una carpeta que no sea la de un homenaje de familia: vacía sería toda la nube.
    base.nube.pedidos.clear()
    for mala in ("", "/", "memoriales/", "memoriales/h7", "memoriales/ana/", "memoriales/h7/../"):
        assert subidas.borrar_carpeta(mala) is False, mala
    assert not base.nube.pedidos


def prueba_solo_sus_archivos():
    """Una dirección que no es de su carpeta no se borra: puede ser la foto de otro homenaje."""
    base.sitio()
    _vacia()
    ajeno = base.siembra("publicado")
    foto_ajena = base.fila(ajeno.id).foto_perfil
    h = base.siembra("borrando", llave_hash="", con_todo=False, foto_perfil=foto_ajena,
                     foto_portada=f"{foto_ajena},,https://otra.example/x.jpg, ", audio_voz="/static/x.mp3")
    suya = base.nube.pon(f"memoriales/h{h.id}/galeria/uno")
    db = database.SessionLocal()
    db.add_all([database.FotoGaleria(url_foto=u, likes=0, perfil_id=h.id)
                for u in (suya, foto_ajena, f"https://x.example/memoriales/h{h.id}1/y.jpg")])
    db.commit()
    db.close()
    base.nube.pedidos.clear()
    assert _limpia()["borrados"] == 1
    assert base.nube.pedidos == [("destroy", f"memoriales/h{h.id}/galeria/uno")] + [("prefijo", f"memoriales/h{h.id}/")] * 2, base.nube.pedidos
    assert base.fila(ajeno.id).foto_perfil == foto_ajena


def prueba_con_la_funcion_del_sitio():
    """Como la llama el hilo de fondo: borra con subidas.borrar_archivo, y si la nube falla, espera."""
    _vacia()
    h = base.siembra("borrando", llave_hash="")
    suyos = [k for k in base.nube.archivos if k[1].startswith(h.carpeta + "/")]
    assert {tipo for tipo, _ in suyos} == {"image", "video"}
    base.nube.caida = True
    try:
        assert creacion.limpiar_una_vuelta(AHORA) == {"marcados": 0, "borrados": 0, "fallaron": 1}
    finally:
        base.nube.caida = False
    assert base.fila(h.id) and all(k in base.nube.archivos for k in suyos)
    assert creacion.limpiar_una_vuelta(AHORA + datetime.timedelta(hours=6)) == {"marcados": 0, "borrados": 1, "fallaron": 0}
    assert base.fila(h.id) is None and not [k for k in suyos if k in base.nube.archivos]


def prueba_62_ninguna_tabla_se_queda_por_fuera():
    """62. Toda tabla que nombre un homenaje, o algo de un homenaje, está en la lista de lo que se borra, y en buen orden."""
    puesto = {}
    for i, orden in enumerate(creacion.FILAS_DE_UN_HOMENAJE):
        palabras = orden.split()
        if palabras[0] == "DELETE":
            puesto[palabras[2]] = i
    for tabla in database.Base.metadata.sorted_tables:
        otras = {llave.column.table.name for llave in tabla.foreign_keys}
        if "perfil_id" in tabla.c or otras:
            assert tabla.name in puesto, f"falta {tabla.name} en FILAS_DE_UN_HOMENAJE"
        for otra in otras - {tabla.name}:
            assert puesto[tabla.name] < puesto[otra], f"{tabla.name} señala a {otra}: se borra primero"


def prueba_los_cupos_viejos_se_van():
    """Las cuentas de hace más de 62 días se borran. Las de hoy y de este mes, no."""
    _vacia()
    hoy = creacion.dia_colombia(AHORA).isoformat()
    with database.engine.begin() as conn:
        for dia in ("2025-01-01", "2025-01", hoy, hoy[:7]):
            conn.execute(database.Cupo.__table__.insert().values(dia=dia, que="foto", cuantos=1))
    _limpia()
    assert len(base.vuelca()["cupos"]) == 2


def prueba_60_al_arrancar_el_sitio():
    """60 y 61. El sitio al arrancar lanza el hilo: borra lo que ya cumplió, y lo que alguien elimina en ese momento, sin esperar."""
    _vacia()
    base.sitio()
    cumplido = base.siembra("guardado", quitado_en=AYER, se_borra_en=AYER, estado_previo="publicado")
    borrador, queda = base.siembra("borrador"), [base.siembra("publicado"), base.siembra("publicado", familia=False)]
    creacion.poner_codigos()        # también los pone el arranque, y aquí se compara todo
    antes = base.vuelca()

    def espera(h):
        for _ in range(100):
            if base.fila(h.id) is None:
                break
            time.sleep(0.1)
        assert base.fila(h.id) is None, "siguen ahí después de 10 segundos"
        assert not [k for k in base.nube.archivos if k[1].startswith(h.carpeta + "/")], "quedaron archivos en la nube"

    creacion.hay_que_limpiar.clear()
    with base.cliente(cookies={f"familia_{borrador.id}": borrador.llave}) as c:
        assert [h for h in threading.enumerate() if h.name == "limpieza" and h.daemon]
        espera(cumplido)
        assert base.fila(borrador.id), "borró un borrador reciente"
        r = c.delete(f"/api/homenajes/{borrador.identificador}")
        assert r.status_code == 200, r.text
        espera(borrador)
        assert c.get(f"/perfil/{queda[0].identificador}").status_code == 200
    despues = base.vuelca()
    for h in queda:
        fila, era = despues["perfiles"][(h.id,)], antes["perfiles"][(h.id,)]
        cambio = {k: (era[k], fila[k]) for k in era if fila[k] != era[k]}
        # Los contadores son de la visita de aquí arriba.
        assert set(cambio) <= {"visitas", "ultima_visita", "interacciones_hoy", "dia_interacciones"}, cambio
    for tabla in ("fotos_galeria", "familiares_arbol", "mensajes_recuerdo", "velas_encendidas", "momentos_inolvidables"):
        assert _solo_de(antes, {cumplido.id, borrador.id})[tabla] == despues[tabla], tabla


def prueba_el_hilo_despierta_cuando_hay_que_limpiar():
    """El hilo hace una vuelta al arrancar y otra apenas alguien manda borrar, sin esperar 6 horas. Si una falla, sigue."""
    paso = threading.Semaphore(0)

    def vuelta():
        paso.release()
        raise RuntimeError("una vuelta que falla")
    creacion.hay_que_limpiar.clear()
    with base.cambia(creacion, limpiar_una_vuelta=vuelta):
        threading.Thread(target=creacion.limpiar_siempre, daemon=True).start()
        assert paso.acquire(timeout=5)
        assert not paso.acquire(timeout=0.3), "no espera"
        creacion.hay_que_limpiar.set()
        assert paso.acquire(timeout=5)
        # Queda dormido 6 horas: es daemon y se va con el proceso.
        assert creacion.ENTRE_LIMPIEZAS == 6 * 3600


def prueba_todo_lo_anterior_en_postgres():
    """Este mismo archivo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_limpieza")
