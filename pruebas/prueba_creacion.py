"""Las reglas de creacion.py: la llave, la clave, los datos de la persona responsable, los estados y los cupos.

Las mismas pruebas corren además contra Postgres: ver la última.
"""

import datetime
import itertools
import os
import re
import threading
import time
import types

import base
from sqlalchemy import func, select, text, update

import creacion
import database

P = database.PerfilDifunto
EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
RONDAS = 6 if EN_POSTGRES and not base.POSTGRES_COMPLETO else 60        # el Postgres del taller atiende de a uno, y tarda
LUISA = dict(nombre="Luisa Rojas", telefono="310 555 6677", version="1")


def _error(cual, hacer, *a, **k):
    try:
        hacer(*a, **k)
    except cual as e:
        return str(e)
    raise AssertionError(f"debía fallar con {cual.__name__}: {hacer.__name__}{a}{k}")


def _juntos(*tareas):
    """Las corre a la vez, cada una en su hilo. Contesta lo que devolvió cada una, o su excepción."""
    salida, puerta = [None] * len(tareas), threading.Barrier(len(tareas))

    def correr(i, tarea):
        puerta.wait()
        try:
            salida[i] = tarea()
        except Exception as e:
            salida[i] = e
    hilos = [threading.Thread(target=correr, args=t) for t in enumerate(tareas)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    return salida


# ==========================================
# LLAVE, NOMBRE, DIRECCIÓN Y CÓDIGO
# ==========================================

def prueba_la_llave():
    """32 letras o números de 0 a f. Solo su huella queda en la base."""
    llave = creacion.llave_nueva()
    assert creacion.llave_valida(llave) and llave != creacion.llave_nueva()
    assert creacion.huella_llave("a" * 32) == "3ba3f5f43b92602683c19aee62a20342b084dd5971ddd33808d81a328879a547"
    for mala in ("", None, 5, "A" * 32, "a" * 31, "a" * 33, "a" * 32 + "\n", "g" * 32, "ñ" * 32, "٣" * 32):
        assert not creacion.llave_valida(mala), repr(mala)
        assert creacion.buscar_por_llave(mala) is None


def prueba_nombre():
    """Se arma con los espacios en orden, y se parte solo por donde la familia lo partió."""
    assert creacion.armar_nombre(" Ana  María ", " de la  Cruz ") == "Ana María de la Cruz"
    assert creacion.armar_nombre("Ana​‮\x00", None) == "Ana"
    assert creacion.partir_nombre("Ana María de la Cruz", "Ana María") == ("Ana María", "de la Cruz")
    for nombre, corto in (("Ana", "Ana"), ("Ana María", ""), ("Ana María", "Mar"), ("Anabel Díaz", "Ana"), ("", ""), ("Ana", None)):
        assert creacion.partir_nombre(nombre, corto) == (nombre, "")
    assert (creacion.sobran("a" * 80, 80), creacion.sobran("a" * 81, 80), creacion.sobran("a" * 83, 80)) == ("", "Sobra 1 letra.", "Sobran 3 letras.")


def prueba_direccion_de_un_homenaje():
    """El nombre sin tildes, cortado en palabra completa a 40, y 6 letras al azar."""
    casos = {"Rosalba Díaz": "rosalba-diaz", "José Ñáñez O'Higgins": "jose-nanez-o-higgins", "李小龍": "homenaje", "": "homenaje",
             "../../etc/passwd": "etc-passwd", "a" * 60: "a" * 40, "Ana </script>": "ana-script",
             "Rosalba María del Pilar Rodríguez de Sotomayor": "rosalba-maria-del-pilar-rodriguez-de",
             "Rosalba Maria del Pilar Rodriguez Cuatro": "rosalba-maria-del-pilar-rodriguez-cuatro"}
    with database.engine.connect() as conn:
        for nombre, parte in casos.items():
            nuevo = creacion.identificador_nuevo(conn, nombre)
            assert re.fullmatch(re.escape(parte) + "-[bcdfghjkmnpqrstvwxyz23456789]{6}", nuevo), (nombre, nuevo)
            assert len(parte) <= 40


def prueba_una_direccion_no_se_repite_ni_con_las_viejas():
    """Una dirección ocupada, hoy o antes, no se vuelve a dar. A la tercera, 503 para repetir en 2 segundos."""
    a = base.siembra(con_todo=False, nombre="Paz", identificador="paz-bbbbbb", identificador_anterior="paz-cccccc")
    salen = iter(["bbbbbb", "cccccc", "dddddd"])
    with base.cambia(creacion, _al_azar=lambda letras: next(salen)), database.engine.connect() as conn:
        assert creacion.identificador_nuevo(conn, "Paz") == "paz-dddddd"
    with base.cambia(creacion, _al_azar=lambda letras: "bbbbbb"), database.engine.connect() as conn:
        try:
            creacion.identificador_nuevo(conn, "Paz")
        except creacion.NoAhora as e:
            assert (str(e), e.esperar) == ("No alcanzó a guardarse. Inténtalo otra vez.", 2)
        else:
            raise AssertionError("dio una dirección ocupada")
    assert a


def prueba_67_el_codigo_no_cambia_nunca():
    """67. Con publicar, ocultar, mostrar, enlace nuevo y poner_codigos, el código es el mismo. Y sin repetidos."""
    a = base.siembra(con_todo=False, pin_hash="pbkdf2$1$aa$bb")
    codigo = base.fila(a.id).codigo_qr
    creacion.cambiar_estado("publicar", a.id, **LUISA)
    for orden in ("guardar", "mostrar", "quitar", "deshacer", "retirar", "volver_a_mostrar"):
        creacion.cambiar_estado(orden, a.id)
    creacion.enlace_nuevo(a.id)
    creacion.poner_codigos()
    assert creacion.codigo_de(a.id) == base.fila(a.id).codigo_qr == codigo

    # A uno sin código se lo pone, aunque el primero que salga ya sea de otro.
    b = base.siembra(familia=False, con_todo=False)
    salen = iter([codigo, codigo, "k7m3xw"])
    with base.cambia(creacion, codigo_nuevo=lambda: next(salen)):
        assert creacion.codigo_de(b.id) == "k7m3xw" == creacion.codigo_de(b.id)
    _error(creacion.NoEsta, creacion.codigo_de, 999999)
    assert re.fullmatch("[23456789cdfhjkmprtvwxy]{6}", creacion.codigo_nuevo())
    assert creacion.direccion_qr("") == "", "sin código no hay dirección"


# ==========================================
# CREAR
# ==========================================

def prueba_12_como_nace_la_fila():
    """12. Los valores de 1.5, sin foto ajena, y sin ninguna clave que abra."""
    main = base.sitio()
    llave = creacion.llave_nueva()
    id_, nuevo = creacion.crear_borrador(llave, " Rosalba  María ", "Díaz")
    assert nuevo
    main.migrar_pines_a_huella()
    p = base.fila(id_)
    espera = dict(nombre="Rosalba María Díaz", nombre_corto="Rosalba María", estado="borrador", creado_por="familia",
                  llave_hash=creacion.huella_llave(llave), pin_familia="", pin_hash="sin-clave", pin_debil=0, foto_perfil="",
                  foto_portada="", audio_voz="", fechas="", biografia="", en_memoria_de="", cancion_favorita="", paso="",
                  estado_pago="pendiente", plan="basico", publicado_en=None, se_borra_en=None, cupo_gastado=0, visitas=0)
    for campo, valor in espera.items():
        assert getattr(p, campo) == valor, (campo, getattr(p, campo))
    assert p.fecha_creacion == p.ultima_edicion and abs((datetime.datetime.utcnow() - p.fecha_creacion).total_seconds()) < 60
    assert re.fullmatch("rosalba-maria-diaz-[a-z0-9]{6}", p.identificador) and len(p.codigo_qr) == 6
    for clave in ("0000", "sin-clave", "", " "):
        assert not main.verificar_pin_familiar(clave, p), clave


def prueba_11_dos_toques_a_la_vez_un_solo_homenaje():
    """11. La misma llave dos veces a la vez, 60 rondas: una fila por ronda, un nuevo y un repetido."""
    for i in range(RONDAS):
        llave = creacion.llave_nueva()
        uno, otro = _juntos(*[lambda: creacion.crear_borrador(llave, "Ana", str(i))] * 2)
        assert isinstance(uno, tuple) and isinstance(otro, tuple), (uno, otro)
        assert uno[0] == otro[0] and sorted((uno[1], otro[1])) == [False, True], (i, uno, otro)
    with database.engine.connect() as conn:
        assert conn.execute(select(func.count(P.id)).where(P.nombre.like("Ana %"))).scalar() == RONDAS
    assert _error(ValueError, creacion.crear_borrador, "corta", "Ana") == "No pudimos leer lo que enviaste. Inténtalo otra vez."


def prueba_39_y_43_enlace_nuevo_y_reconocer():
    """39 y 43. El enlace nuevo apaga el anterior. Un memorial de antes se reconoce una sola vez, aunque sean dos a la vez."""
    a = base.siembra("publicado", con_todo=False)
    nueva = creacion.enlace_nuevo(a.id)
    assert creacion.buscar_por_llave(nueva) == a.id and creacion.buscar_por_llave(a.llave) is None
    ya = "Ya hay un celular reconocido. Pídele el enlace, o escríbenos."
    assert _error(creacion.Choque, creacion.reconocer, a.id) == ya
    _error(creacion.NoEsta, creacion.reconocer, 999999)
    _error(creacion.NoEsta, creacion.enlace_nuevo, base.siembra("borrando", con_todo=False).id)
    for _ in range(RONDAS):
        b = base.siembra(familia=False, con_todo=False)
        salidas = _juntos(*[lambda: creacion.reconocer(b.id)] * 2)
        llaves = [s for s in salidas if isinstance(s, str)]
        assert len(llaves) == 1 and creacion.buscar_por_llave(llaves[0]) == b.id, salidas
        assert [str(s) for s in salidas if isinstance(s, creacion.Choque)] == [ya], salidas


# ==========================================
# LA CLAVE Y LA PERSONA RESPONSABLE
# ==========================================

def _rosalba(**datos):
    fijo = dict(nombre="Rosalba Díaz", fechas="12 de marzo de 1948 - 3 de junio de 2023",
                momentos=[types.SimpleNamespace(anio="1975")])
    return types.SimpleNamespace(**dict(fijo, **datos))


def prueba_17_la_clave_de_la_familia():
    """17. Se escribe de cualquier forma, y las cinco clases de error contestan su texto."""
    igual = {creacion.igualar_clave(c) for c in ("Clavel 1948", "clavel1948", "CLAVEL 1948", "clável1948", "clável 1948", " clavel\t1948\n")}
    assert igual == {"clavel1948"} and creacion.igualar_clave("Peña Ñu") == "penanu"
    corta = "A la clave le faltan letras o números. Necesita 6 o más."
    facil = "Esa clave es de las primeras que alguien probaría. Escoge otra, por favor."
    se_lee = "Eso se puede leer en el homenaje y alguien lo adivinaría. Escoge otra, por favor."
    casos = {
        corta: ("", "abc", "ab c d e", "......", "clavel\U0001F339", "клавель1", "clave★1948"),
        "La clave quedó muy larga. Caben hasta 20 letras o números.": ("a1" * 11, "la casa de la montana azul"),
        facil: ("123456", "Contraseña", "colombia", "000000", "zzzzzzz", "654321", "TE EXTRAÑO", "familia"),
        se_lee: ("Rosalba", "rosalba1948", "Díaz 1948", "12031948", "12/03/1948", "3 junio 2023", "marzo48", "1948 1975", "rosalba diaz 12 marzo", "diazdiaz"),
    }
    for mensaje, claves in casos.items():
        for clave in claves:
            if len(creacion.igualar_clave(clave)) <= 20 or "larga" in mensaje:
                assert _error(ValueError, creacion.revisar_clave, clave, _rosalba()) == mensaje, clave
    for clave, queda in (("Clavel 1948", "clavel1948"), ("girasol canela 27", "girasolcanela27"), ("Peña#77", "pena#77"), ("a1" * 10, "a1" * 10)):
        assert creacion.revisar_clave(clave, _rosalba()) == queda
    assert creacion.revisar_clave("clavel1948", _rosalba(nombre=None, fechas=None, momentos=None)) == "clavel1948"
    # Un PIN de antes que esté en la lista también se reconoce como fácil.
    assert all(creacion.clave_facil(p) for p in base.sitio().PINES_DEBILES)


def prueba_76_la_persona_responsable():
    """76. Sin nombre, sin teléfono, con 5 cifras o con letras, cada uno con su texto."""
    falta_nombre, falta_tel, revisa = ("Falta el nombre de la persona responsable.", "Falta el teléfono de la persona responsable.",
                                       "Revisa el teléfono de la persona responsable.")
    for nombre, telefono, mensaje in (
            ("", "", falta_nombre), ("  ", "300", falta_nombre), ("123 -", "3001234567", falta_nombre), (None, None, falta_nombre),
            ("Marta", "", falta_tel), ("Marta", " ​", falta_tel), ("Marta", None, falta_tel),
            ("Marta", "12345", revisa), ("Marta", "300 123 45 6x", revisa), ("Marta", "1" * 16, revisa),
            ("Marta", "٣٠٠١٢٣٤٥٦٧", revisa), ("Marta", "3001234567" + " ." * 12, revisa),
            ("a" * 121, "3001234567", "Sobra 1 letra."), ("a" * 125, "3001234567", "Sobran 5 letras.")):
        assert _error(ValueError, creacion.revisar_responsable, nombre, telefono) == mensaje, (nombre, telefono)
    assert creacion.revisar_responsable("  Marta   Díaz\n", " +57 (300) 123‑4567 ") == ("Marta Díaz", "+57 (300) 123-4567")
    assert _error(ValueError, creacion.cambiar_estado, "publicar", 1, nombre="A", telefono="1", version="99") == (
        "No pudimos leer lo que enviaste. Inténtalo otra vez.")


def prueba_76_queda_el_texto_que_leyo():
    """76. Con un texto "2" ya puesto, quien tenía abierta la página con el "1" publica con el "1"."""
    a = base.siembra(con_todo=False, pin_hash="pbkdf2$1$aa$bb")
    textos = dict(creacion.AUTORIZACIONES, **{"2": "Otro texto"})
    with base.cambia(creacion, AUTORIZACIONES=textos, VERSION_AUTORIZACION="2"):
        creacion.cambiar_estado("publicar", a.id, **LUISA)
    assert base.fila(a.id).autorizacion_version == "1"
    assert creacion.VERSION_AUTORIZACION in creacion.AUTORIZACIONES


def prueba_78_cambiar_la_persona_responsable():
    """78. Repetir publicar no cambia quién aceptó. Poner a otra persona, sí, y el teléfono vuelve a quedar sin confirmar."""
    a = base.siembra(con_todo=False, pin_hash="pbkdf2$1$aa$bb")
    primero = creacion.cambiar_estado("publicar", a.id, **LUISA)
    antes = base.fila(a.id)
    assert (antes.contacto_nombre, antes.contacto_telefono, antes.autorizacion_por) == ("Luisa Rojas", "310 555 6677", "Luisa Rojas, 310 555 6677")
    assert antes.publicado_en == antes.autorizacion_en
    assert creacion.cambiar_estado("publicar", a.id, nombre="Otro", telefono="3000000000", version="1") == primero
    despues = base.fila(a.id)
    for campo in ("autorizacion_por", "autorizacion_en", "autorizacion_version", "publicado_en", "contacto_nombre"):
        assert getattr(antes, campo) == getattr(despues, campo), campo

    with database.engine.begin() as conn:
        conn.execute(update(P).where(P.id == a.id).values(contacto_confirmado=1))
    creacion.cambiar_responsable(a.id, "Luisa R. Rojas", "310 555 6677", "1")
    assert (base.fila(a.id).contacto_confirmado, base.fila(a.id).autorizacion_por) == (1, "Luisa R. Rojas, 310 555 6677")
    r = creacion.cambiar_responsable(a.id, "Pedro", "3209998877", "1")
    p = base.fila(a.id)
    assert (p.contacto_confirmado, p.contacto_nombre, p.contacto_telefono, p.autorizacion_por) == (0, "Pedro", "3209998877", "Pedro, 3209998877")
    assert p.autorizacion_en > antes.autorizacion_en and p.publicado_en == antes.publicado_en
    assert r == {"contacto_nombre": "Pedro", "contacto_telefono": "3209998877", "aceptada_el": creacion.dia_colombia().isoformat()}
    _error(creacion.Choque, creacion.cambiar_responsable, base.siembra(con_todo=False).id, "P", "3209998877", "1")
    _error(creacion.NoEsta, creacion.cambiar_responsable, base.siembra("borrando", con_todo=False).id, "P", "3209998877", "1")


# ==========================================
# ESTADOS
# ==========================================
AHORA = datetime.datetime(2026, 12, 24, 15, 0, 0, 123456)
VIEJA = datetime.datetime(2027, 1, 3, 8, 0)          # cuándo se borra el que ya estaba quitado
NUEVA = AHORA + datetime.timedelta(days=30)
CASOS = {
    "borrador": dict(estado="borrador", pin_hash="pbkdf2$1$aa$bb"),
    "sin_clave": dict(estado="borrador", pin_hash="sin-clave"),
    "publicado": dict(estado="publicado"),
    "vacio": dict(estado=""),
    "oculto": dict(estado="guardado"),
    "quitado": dict(estado="guardado", se_borra_en=VIEJA, quitado_en=VIEJA, estado_previo="publicado"),
    "retirado": dict(estado="retirado", estado_previo="guardado"),
    "retirado_quitado": dict(estado="retirado", estado_previo="publicado", se_borra_en=VIEJA, quitado_en=VIEJA),
    "borrando": dict(estado="borrando", llave_hash=""),
    "antes": dict(estado="publicado", familia=False),
    "antes_retirado": dict(estado="retirado", familia=False, estado_previo="publicado"),
}
MAL, NO, YA = "409", "404", "ya se publicó"
# Lo que queda: (estado, cuándo se borra). Las tablas 2.2 y 2.3, casilla por casilla.
OCULTO, VISTO = ("guardado", None), ("publicado", None)
QUITADO, QUEDA_QUITADO = ("guardado", NUEVA), ("guardado", VIEJA)
TABLA = {
    "publicar": dict(borrador=VISTO, sin_clave=MAL, publicado=VISTO, vacio=VISTO, oculto=OCULTO, quitado=QUEDA_QUITADO, retirado=("retirado", None),
                     retirado_quitado=("retirado", VIEJA), borrando=NO, antes=MAL, antes_retirado=MAL),
    "borrar_borrador": dict(borrador=("borrando", None), sin_clave=("borrando", None), publicado=YA, vacio=YA, oculto=YA, quitado=YA, retirado=YA,
                            retirado_quitado=YA, borrando=("borrando", None), antes=MAL, antes_retirado=MAL),
    "guardar": dict(borrador=MAL, sin_clave=MAL, publicado=OCULTO, vacio=OCULTO, oculto=OCULTO, quitado=MAL, retirado=MAL,
                    retirado_quitado=MAL, borrando=NO, antes=MAL, antes_retirado=MAL),
    "mostrar": dict(borrador=MAL, sin_clave=MAL, publicado=VISTO, vacio=VISTO, oculto=VISTO, quitado=VISTO, retirado=MAL,
                    retirado_quitado=MAL, borrando=NO, antes=VISTO, antes_retirado=MAL),
    "quitar": dict(borrador=MAL, sin_clave=MAL, publicado=QUITADO, vacio=QUITADO, oculto=QUITADO, quitado=QUEDA_QUITADO, retirado=MAL,
                   retirado_quitado=MAL, borrando=NO, antes=MAL, antes_retirado=MAL),
    "deshacer": dict(borrador=MAL, sin_clave=MAL, publicado=VISTO, vacio=VISTO, oculto=OCULTO, quitado=VISTO, retirado=MAL,
                     retirado_quitado=MAL, borrando=NO, antes=VISTO, antes_retirado=MAL),
    "retirar": dict(borrador=MAL, sin_clave=MAL, publicado=("retirado", None), vacio=("retirado", None), oculto=("retirado", None),
                    quitado=("retirado", VIEJA), retirado=("retirado", None), retirado_quitado=("retirado", VIEJA), borrando=NO,
                    antes=("retirado", None), antes_retirado=("retirado", None)),
    "volver_a_mostrar": dict(borrador=MAL, sin_clave=MAL, publicado=VISTO, vacio=VISTO, oculto=OCULTO, quitado=QUEDA_QUITADO, retirado=OCULTO,
                             retirado_quitado=QUITADO, borrando=NO, antes=VISTO, antes_retirado=VISTO),
    "borrar_desde_panel": dict({c: ("borrando", None) for c in CASOS}, quitado=("borrando", VIEJA), retirado_quitado=("borrando", VIEJA),
                               antes=MAL, antes_retirado=MAL),
}
TEXTOS = {MAL: "Este homenaje cambió hace un momento. Vuelve a abrirlo.",
          YA: "Ya se publicó una vez. Puedes quitarlo, y se borra a los 30 días."}


def _cambia(orden, perfil_id, ahora=AHORA):
    try:
        r = creacion.cambiar_estado(orden, perfil_id, ahora=ahora, **(LUISA if orden == "publicar" else {}))
        return r["estado"], r["se_borra_en"]
    except creacion.NoEsta:
        return NO
    except creacion.Choque as e:
        return {t: k for k, t in TEXTOS.items()}[str(e)]


def prueba_22_cada_orden_sobre_cada_estado():
    """22. Las 9 órdenes sobre 11 casos: contestan lo de 2.3, y si no tocaba, la fila queda idéntica."""
    assert set(TABLA) == set(creacion._ORDENES) and all(set(f) == set(CASOS) for f in TABLA.values())
    for orden, caso in itertools.product(TABLA, CASOS):
        h = base.siembra(con_todo=False, **CASOS[caso])
        antes = base.fila(h.id)
        creacion.hay_que_limpiar.clear()
        sale, espera = _cambia(orden, h.id), TABLA[orden][caso]
        assert sale == espera, (orden, caso, sale, espera)
        despues = base.fila(h.id)
        iguales = all(getattr(antes, c.name) == getattr(despues, c.name) for c in P.__table__.columns)
        ya_estaba = isinstance(espera, str) or (creacion.estado_de(antes), antes.se_borra_en) == espera
        assert iguales == ya_estaba, (orden, caso, "cambió" if not iguales else "no cambió")
        if not isinstance(espera, str):
            assert (creacion.estado_de(despues), despues.se_borra_en) == espera, (orden, caso)
            assert (despues.quitado_en is None) == (despues.se_borra_en is None) or despues.estado == "borrando", (orden, caso)
            assert (despues.llave_hash == "") == (despues.estado == "borrando" or caso.startswith("antes"))
            assert creacion.hay_que_limpiar.is_set() == (espera[0] == "borrando")
    for orden in TABLA:
        assert _cambia(orden, 999999) == NO, orden


def prueba_18_publicar_cambia_la_direccion():
    """18. Toma el nombre de ese momento y conserva los 6 últimos. Repetirlo contesta la misma. Ocupada, saca otros 6."""
    a = base.siembra(con_todo=False, nombre="Rosalba Díaz", identificador="rosa-bcdfgh", pin_hash="pbkdf2$1$aa$bb")
    assert creacion.cambiar_estado("publicar", a.id, **LUISA)["identificador"] == "rosalba-diaz-bcdfgh"
    p = base.fila(a.id)
    assert (p.identificador, p.identificador_anterior) == ("rosalba-diaz-bcdfgh", "rosa-bcdfgh")
    assert creacion.cambiar_estado("publicar", a.id, **LUISA)["identificador"] == "rosalba-diaz-bcdfgh"
    # Sin cambio de nombre no hay dirección vieja que recordar.
    b = base.siembra(con_todo=False, nombre="Paz Ruiz", identificador="paz-ruiz-jkmnpq", pin_hash="pbkdf2$1$aa$bb")
    creacion.cambiar_estado("publicar", b.id, **LUISA)
    assert (base.fila(b.id).identificador, base.fila(b.id).identificador_anterior) == ("paz-ruiz-jkmnpq", "")
    c = base.siembra(con_todo=False, nombre="Paz Ruiz", identificador="p-jkmnpq", pin_hash="pbkdf2$1$aa$bb")
    nueva = creacion.cambiar_estado("publicar", c.id, **LUISA)["identificador"]
    assert re.fullmatch("paz-ruiz-[a-z0-9]{6}", nueva) and nueva != "paz-ruiz-jkmnpq"


def prueba_18_dos_publican_la_misma_direccion_a_la_vez():
    """18. Si otro ocupó la dirección entre que se miró y se guardó, saca otra y publica igual."""
    a = base.siembra(con_todo=False, nombre="Eva Sol", identificador="e-bcdfgh", pin_hash="pbkdf2$1$aa$bb")
    de_verdad, vueltas = creacion.identificador_nuevo, []

    def se_atraviesa(conn, nombre, final=""):
        libre = de_verdad(conn, nombre, final)
        if not vueltas:
            # Lo de afuera va en otra conexión: en SQLite todavía no se ha escrito nada en esta.
            base.siembra(con_todo=False, nombre="Eva Sol", identificador=libre)
        vueltas.append(libre)
        return libre
    if EN_POSTGRES and not base.POSTGRES_COMPLETO:
        raise base.Omitida("el Postgres de prueba atiende una transacción a la vez: aquí se esperarían las dos")
    with base.cambia(creacion, identificador_nuevo=se_atraviesa):
        sale = creacion.cambiar_estado("publicar", a.id, **LUISA)
    assert len(vueltas) == 2 and sale["identificador"] == vueltas[1] != vueltas[0] == "eva-sol-bcdfgh"


def prueba_24_retirar_no_olvida_a_donde_volvia():
    """24. Publicado, quitar, retirar, volver a mostrar y deshacer: termina publicado, con 30 días nuevos en el medio."""
    a = base.siembra("publicado", con_todo=False)
    luego = AHORA + datetime.timedelta(days=12)
    assert _cambia("quitar", a.id) == ("guardado", NUEVA)
    assert _cambia("retirar", a.id) == ("retirado", NUEVA)
    assert _cambia("volver_a_mostrar", a.id, luego) == ("guardado", luego + datetime.timedelta(days=30))
    assert _cambia("deshacer", a.id) == VISTO
    p = base.fila(a.id)
    assert (p.estado_previo, p.quitado_en) == ("", None)
    # Uno que la familia tenía oculto vuelve a oculto: el dueño no lo publica por ella.
    b = base.siembra("guardado", con_todo=False)
    _cambia("quitar", b.id)
    assert _cambia("deshacer", b.id) == OCULTO
    _cambia("retirar", b.id)
    assert _cambia("volver_a_mostrar", b.id) == OCULTO


def _resumen(perfil_id):
    p = base.fila(perfil_id)
    return creacion.estado_de(p), p.se_borra_en, p.estado_previo, p.quitado_en is None, bool(p.llave_hash)


def prueba_23_dos_ordenes_a_la_vez():
    """23. Cada pareja de órdenes a la vez, 60 rondas: siempre queda como si una hubiera ido después de la otra."""
    casos = ("borrador", "publicado", "oculto", "quitado", "retirado", "retirado_quitado")
    for a, b in itertools.combinations(TABLA, 2):
        posibles = {}
        for caso in casos:
            posibles[caso] = []
            for primera, segunda in ((a, b), (b, a)):
                h = base.siembra(con_todo=False, **CASOS[caso])
                salidas = {primera: _cambia(primera, h.id)}
                salidas[segunda] = _cambia(segunda, h.id)
                posibles[caso].append((salidas[a], salidas[b], _resumen(h.id)))
        for i in range(RONDAS):
            caso = casos[i % len(casos)]
            h = base.siembra(con_todo=False, **CASOS[caso])
            sale = _juntos(lambda: _cambia(a, h.id), lambda: _cambia(b, h.id))
            final = (sale[0], sale[1], _resumen(h.id))
            assert final in posibles[caso], (a, b, caso, final, posibles[caso])
            assert not (final[2][0] == "publicado" and final[2][1]), "publicado con fecha de borrado"


def prueba_23_deshacer_contra_la_limpieza():
    """23. Deshacer en el mismo instante en que se cumple la fecha: si contestó que sí, no se borra."""
    cumplida = VIEJA + datetime.timedelta(seconds=1)
    quedaron = 0
    for i in range(RONDAS):
        h = base.siembra(**CASOS["quitado"])
        # Cada vez un poco más tarde: así unas veces gana la familia y otras la limpieza.
        sale, _ = _juntos(lambda: (time.sleep(i % 12 / 1000), _cambia("deshacer", h.id, cumplida))[1],
                          lambda: creacion.limpiar_una_vuelta(cumplida, base.nube.borrar_archivo))
        p = base.fila(h.id)
        if sale == VISTO:
            quedaron += 1
            assert p is not None and p.estado == "publicado"
            assert sum(k[1].startswith(h.carpeta + "/") for k in base.nube.archivos) == 7, "se borraron sus fotos"
        else:
            assert sale == NO and (p is None or p.estado == "borrando"), sale
    assert EN_POSTGRES or 0 < quedaron < RONDAS, "siempre ganó el mismo: no se probó nada"
    print(f"           {quedaron} de {RONDAS} alcanzaron a deshacerlo")


# ==========================================
# PLAN Y CUPOS
# ==========================================

def prueba_34_cambiar_de_plan():
    """34. Sin pagar se puede; ya pago, no; y a básico solo si cabe lo que ya tiene. Si no, no cambia nada."""
    def cambia(perfil_id, plan):
        with database.engine.begin() as conn:
            creacion.cambiar_plan(conn, perfil_id, plan)
    acordado = "El plan de este homenaje ya quedó acordado. Para cambiarlo, escríbenos."
    no_cabe = "Este homenaje ya tiene cosas que no caben en ese plan. Escríbenos y te ayudamos."
    a = base.siembra(con_todo=False)
    cambia(a.id, "premium")
    assert base.fila(a.id).plan == "premium"
    cambia(a.id, "basico")
    for pago in ("pagado", "cortesia"):
        b = base.siembra("publicado", con_todo=False, estado_pago=pago)
        assert _error(creacion.Choque, cambia, b.id, "premium") == acordado and base.fila(b.id).plan == "basico"
    assert _error(ValueError, cambia, a.id, "oro") == "No pudimos leer lo que enviaste. Inténtalo otra vez."
    assert _error(creacion.Choque, cambia, base.siembra(familia=False, con_todo=False).id, "basico") == acordado

    foto = "https://res.cloudinary.com/c/image/upload/v1/x.jpg"
    for tiene in (dict(audio_voz=foto), dict(tema_visual="jardin"), dict(mapa_lat="6.4"), dict(foto_portada=f"{foto},{foto}"),
                  dict(foto_portada=foto.replace("/image/", "/video/"))):
        c = base.siembra(con_todo=False, plan="premium", **tiene)
        assert _error(creacion.Choque, cambia, c.id, "basico") == no_cabe, tiene
        assert base.fila(c.id).plan == "premium", tiene
    cabe = base.siembra(con_todo=False, plan="premium", foto_portada=foto, tema_visual="noche")
    for fotos, sale in ((30, "basico"), (31, "premium")):
        with database.engine.begin() as conn:
            conn.execute(update(P).where(P.id == cabe.id).values(plan="premium"))
            conn.execute(database.FotoGaleria.__table__.delete().where(database.FotoGaleria.perfil_id == cabe.id))
            conn.execute(database.FotoGaleria.__table__.insert(), [dict(url_foto=foto, likes=0, perfil_id=cabe.id)] * fotos)
        if sale == "premium":
            assert _error(creacion.Choque, cambia, cabe.id, "basico") == no_cabe
        else:
            cambia(cabe.id, "basico")
        assert base.fila(cabe.id).plan == sale
    # Con la sesión de una ruta también sirve.
    db = database.SessionLocal()
    creacion.cambiar_plan(db, a.id, "premium")
    db.commit()
    db.close()
    assert base.fila(a.id).plan == "premium"


def prueba_cupos():
    """Suman y preguntan en una sola orden: dos a la vez no pasan del tope, y lo devuelto se puede volver a usar."""
    assert [creacion.apartar_cupo("ia", 3) for _ in range(4)] == [True, True, True, False]
    creacion.devolver_cupo("ia")
    assert creacion.cuanto_va("ia") == 2 and creacion.apartar_cupo("ia", 3)
    assert not creacion.apartar_cupo("video", 10, 11) and creacion.apartar_cupo("video", 20, 20)
    creacion.devolver_cupo("ia", 50)
    assert creacion.cuanto_va("ia") == 3, "devolver de más no deja el cupo en negativo"
    assert creacion.cuanto_va("ia", mensual=True) == creacion.cuanto_va("nunca") == 0
    assert not creacion.apartar_cupo("cero", 0)

    salidas = _juntos(*[lambda: [creacion.apartar_cupo("juntos", 25) for _ in range(5)]] * 8)
    assert sum(sum(s) for s in salidas) == 25 == creacion.cuanto_va("juntos"), salidas


def prueba_54_las_fotos_de_todo_el_sitio():
    """54. Lleno el día o el mes: 503 en uno sin pagar, y siguen entrando la de uno pago y la primera de uno nuevo."""
    dia = "Hoy no alcanzamos a guardar más fotos. Lo demás está guardado. Puedes seguir ahora y poner la foto mañana."
    mes = "Por ahora no alcanzamos a guardar más fotos. Lo demás está guardado. Escríbenos por WhatsApp y te ayudamos."
    with base.cambia(creacion, TOPE_FOTOS_DIA=4, TOPE_FOTOS_MES=6), base.anota_avisos() as avisos:
        a = base.siembra(con_todo=False)
        assert creacion.apartar_foto(a.id, False) == "primera" and base.fila(a.id).cupo_gastado == 1
        assert (creacion.cuanto_va("crear"), creacion.cuanto_va("foto")) == (1, 0)
        creacion.devolver_foto(a.id, "primera")
        assert (creacion.cuanto_va("crear"), base.fila(a.id).cupo_gastado) == (0, 0)
        assert [creacion.apartar_foto(a.id, False) for _ in range(5)] == ["primera"] + ["foto"] * 4
        assert (creacion.cuanto_va("foto"), creacion.cuanto_va("foto", mensual=True)) == (4, 4)
        assert _error(creacion.NoAhora, creacion.apartar_foto, a.id, False) == dia
        assert creacion.cuanto_va("foto", mensual=True) == 4, "lo que no cupo en el día no se cuenta en el mes"
        assert creacion.apartar_foto(a.id, True) == "foto", "a quien pagó no se le cierra"
        b = base.siembra(con_todo=False)
        assert creacion.apartar_foto(b.id, False) == "primera"
        creacion.devolver_foto(a.id, "foto")
        assert (creacion.cuanto_va("foto"), creacion.cuanto_va("foto", mensual=True)) == (4, 4)
        with base.cambia(creacion, TOPE_FOTOS_DIA=100):
            assert [creacion.apartar_foto(a.id, False) for _ in range(2)] == ["foto"] * 2
            assert _error(creacion.NoAhora, creacion.apartar_foto, a.id, False) == mes
            assert creacion.cuanto_va("foto") == 6, "lo que no cupo en el mes no se cuenta en el día"
        try:
            creacion.apartar_foto(a.id, False)
        except creacion.NoAhora as e:
            assert e.esperar is None, "estos dos van sin Retry-After"
    assert [asunto for asunto, _ in avisos] == ["Hoy ya va la mitad de las fotos del sitio", "Este mes ya va la mitad de las fotos del sitio"], avisos


def prueba_54_uno_solo_no_se_lleva_las_de_todos():
    """54. Un homenaje sin pagar tiene su propio tope al día, y las demás familias siguen. Uno pago no lo tiene."""
    dia = "Hoy no alcanzamos a guardar más fotos. Lo demás está guardado. Puedes seguir ahora y poner la foto mañana."
    a, b = base.siembra(con_todo=False), base.siembra(con_todo=False)
    antes = creacion.cuanto_va("foto")
    with base.cambia(creacion, TOPE_FOTOS_HOMENAJE=3, TOPE_FOTOS_DIA=1000, TOPE_FOTOS_MES=1000), base.anota_avisos():
        assert [creacion.apartar_foto(a.id, False) for _ in range(4)] == ["primera"] + ["foto"] * 3
        assert _error(creacion.NoAhora, creacion.apartar_foto, a.id, False) == dia
        assert creacion.cuanto_va("foto") == antes + 3, "lo que no cupo en el homenaje no se cuenta en el sitio"
        assert [creacion.apartar_foto(b.id, False) for _ in range(2)] == ["primera", "foto"]
        assert creacion.apartar_foto(a.id, True) == "foto", "a quien pagó no se le cierra"
        creacion.devolver_foto(a.id, "foto")
        assert creacion.apartar_foto(a.id, False) == "foto", "lo que no se guardó no gasta"
    assert creacion.TOPE_FOTOS_DIA > creacion.TOPE_FOTOS_HOMENAJE >= 170, "un premium lleno tiene que caber en un día"


def prueba_editar_no_revive_uno_que_se_borra():
    """Anotar una edición mueve la fecha de un borrador y no toca uno en borrando."""
    vieja = datetime.datetime(2025, 1, 1)
    a, b = (base.siembra(e, con_todo=False, ultima_edicion=vieja) for e in ("borrador", "borrando"))
    creacion.anotar_edicion(a.id)
    creacion.anotar_edicion(b.id)
    assert base.fila(a.id).ultima_edicion > vieja and base.fila(b.id).ultima_edicion == vieja


def prueba_las_fechas_quedan_escritas_como_las_del_modelo():
    """En SQLite una fecha escrita distinto no se puede comparar. Aquí se mira la letra, no la hora."""
    a = base.siembra("publicado", con_todo=False)
    creacion.cambiar_estado("quitar", a.id, ahora=AHORA)
    if EN_POSTGRES:
        return
    with database.engine.connect() as conn:
        crudo = conn.execute(text(f"SELECT quitado_en, se_borra_en, typeof(quitado_en) FROM perfiles WHERE id={a.id}")).first()
    assert tuple(crudo) == ("2026-12-24 15:00:00.123456", "2027-01-23 15:00:00.123456", "text"), crudo


def prueba_todo_lo_anterior_en_postgres():
    """Este mismo archivo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_creacion")
