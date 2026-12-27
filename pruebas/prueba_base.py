"""La base de datos: que quede al día sin tocar lo que ya había. Pruebas 57, 58 y 59."""

import glob
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import base
from sqlalchemy import MetaData, create_engine, insert, select, text

import creacion
import database

# Abrir la aplicación con esa base: migra, pone los códigos y cuenta lo que hizo.
ABRE = "import json, database, creacion; print(json.dumps([database.COLUMNAS_AGREGADAS, creacion.poner_codigos()]))"

NUEVAS = [nombre for nombre, _ in database.COLUMNAS_CREACION]


def _tablas_de_antes():
    """Las tablas como estaban antes de las 21 columnas, sin cupos ni reportes."""
    antes = MetaData()
    for tabla in database.Base.metadata.sorted_tables:
        if tabla.name not in ("cupos", "reportes"):
            tabla.to_metadata(antes)
    perfiles = antes.tables["perfiles"]
    for nombre in NUEVAS:
        perfiles._columns.remove(perfiles.c[nombre])
    return antes


def _llena_de_antes(url):
    """Copia unos memoriales de mentira a una base que todavía no conoce las 21 columnas."""
    antes = _tablas_de_antes()
    for i in range(3):
        base.siembra("publicado", familia=False, contacto_nombre=f"Contacto {i}", visitas=i * 7)
    otra = base.motor(url)
    antes.create_all(otra)
    with database.engine.connect() as de, otra.begin() as a:
        de_antes = [f.id for f in de.execute(select(database.PerfilDifunto.id).where(database.PerfilDifunto.creado_por == "admin"))]
        for tabla in antes.sorted_tables:
            filas = [dict(f) for f in de.execute(select(*tabla.columns).order_by(*tabla.primary_key.columns)).mappings()]
            if "perfil_id" in tabla.columns:
                filas = [f for f in filas if f["perfil_id"] in de_antes]
            if tabla.name == "perfiles":
                filas = [f for f in filas if f["id"] in de_antes]
            if filas:
                a.execute(insert(tabla), filas)
    return otra


def _no_perdio_nada(antes, despues):
    for tabla, filas in antes.items():
        assert set(despues[tabla]) == set(filas), f"cambiaron las filas de {tabla}"
        for clave, fila in filas.items():
            for columna, valor in fila.items():
                assert despues[tabla][clave][columna] == valor, f"cambió {tabla}.{columna}"


def _las_de_antes_siguen_igual(despues):
    codigos = set()
    for fila in despues["perfiles"].values():
        assert (fila["estado"], fila["creado_por"]) == ("publicado", "admin")
        assert len(fila["codigo_qr"]) == 6, fila["codigo_qr"]
        codigos.add(fila["codigo_qr"])
        for nombre in NUEVAS:
            if nombre not in ("estado", "creado_por", "codigo_qr"):
                assert fila[nombre] in ("", None, 0), f"{nombre} quedó en {fila[nombre]!r}"
    assert len(codigos) == len(despues["perfiles"]) > 0


def _faltan(motor):
    """Cuántas de las columnas que agrega migrar() no están todavía en esa base, en cualquier tabla."""
    como_esta = MetaData()
    como_esta.reflect(bind=motor)
    todas = database.COLUMNAS_ANTES + [("perfiles", n, t) for n, t in database.COLUMNAS_CREACION] + database.COLUMNAS_FECHAS
    return len([1 for tabla, nombre, _ in todas if tabla not in como_esta.tables or nombre not in como_esta.tables[tabla].c])


def _migra_dos_veces(url, motor, **entorno):
    antes = base.vuelca(motor)
    faltaban = _faltan(motor)
    motor.dispose()
    for columnas, codigos in ((faltaban, len(antes["perfiles"])), (0, 0)):
        hecho = base.en_otro_proceso(ABRE, DATABASE_URL=url, **entorno)
        assert hecho.returncode == 0, hecho.stderr
        assert json.loads(hecho.stdout.splitlines()[-1]) == [columnas, codigos], hecho.stdout
        assert "Aviso" not in hecho.stdout, hecho.stdout
    despues = base.vuelca(motor)
    motor.dispose()
    _no_perdio_nada(antes, despues)
    _las_de_antes_siguen_igual(despues)
    return faltaban


def prueba_57_migrar_dos_veces():
    """57. Una base de hoy, dos veces: 21 columnas y después 0, y ningún otro dato cambia."""
    ruta = os.path.join(base.CARPETA, "de_antes.db")
    assert _migra_dos_veces("sqlite:///" + ruta, _llena_de_antes("sqlite:///" + ruta)) == 21


def prueba_57_con_la_copia_del_taller():
    """57. Lo mismo con una copia de la base de prueba del taller, que trae familias grandes."""
    carpeta = base.REPO
    original = ""
    while not original and carpeta != os.path.dirname(carpeta):
        carpeta = os.path.dirname(carpeta)
        original = (glob.glob(os.path.join(carpeta, "S", "rev_rep_fam.antes_formulario.db")) or [""])[0]
    if not original:
        raise base.Omitida("aquí no está la base de prueba del taller")
    copia = os.path.join(base.CARPETA, "taller.db")
    shutil.copy(original, copia)
    motor = create_engine("sqlite:///" + copia)
    # Esa copia es de antes de las fechas para recordar: a las 21 de la creación se suman las 3 de perfiles y la flor.
    assert _migra_dos_veces("sqlite:///" + copia, motor) == 25
    print(f"           {len(base.vuelca(motor)['perfiles'])} memoriales, los mismos datos")


def prueba_57_en_postgres():
    """57. Lo mismo en Postgres, que es el motor del sitio publicado."""
    with base.postgres() as url:
        assert _migra_dos_veces(url, _llena_de_antes(url), DB_SSL_REQUIRED="false") == 21


def _la_publicada(url, casos, **entorno):
    """La base del sitio publicado el 25 de diciembre: ya tiene las otras 20 y homenajes de familias."""
    antes = MetaData()
    for tabla in database.Base.metadata.sorted_tables:
        tabla.to_metadata(antes)
    perfiles = antes.tables["perfiles"]
    perfiles._columns.remove(perfiles.c["pagado_hasta"])
    motor = base.motor(url)
    antes.create_all(motor)
    with database.engine.connect() as de, motor.begin() as a:
        for h in casos:
            a.execute(insert(perfiles), dict(de.execute(select(*perfiles.columns).where(perfiles.c.id == h.id)).mappings().one()))
    guardado = base.vuelca(motor)
    motor.dispose()
    for faltaban in (1, 0):
        hecho = base.en_otro_proceso(ABRE, DATABASE_URL=url, **entorno)
        assert hecho.returncode == 0 and json.loads(hecho.stdout.splitlines()[-1]) == [faltaban, 0], hecho.stdout + hecho.stderr
    despues = base.vuelca(motor)
    motor.dispose()
    assert {f.pop("pagado_hasta") for f in despues["perfiles"].values()} == {None}, "nadie queda con fecha por migrar"
    assert despues["perfiles"] == guardado["perfiles"] and len(guardado["perfiles"]) == 4


def prueba_la_base_publicada_gana_una_sola_columna():
    """La fecha hasta la que está pagado se agrega vacía y no mueve nada más. En los dos motores."""
    casos = [base.siembra(estado, con_todo=False, **datos) for estado, datos in (
        ("borrador", {}), ("publicado", dict(plan="premium", estado_pago="pagado")), ("publicado", dict(estado_pago="cortesia")),
        ("publicado", dict(familia=False, codigo_qr="zzzzz2")))]
    _la_publicada("sqlite:///" + os.path.join(base.CARPETA, "publicada.db"), casos)
    with base.postgres() as url:
        _la_publicada(url, casos, DB_SSL_REQUIRED="false")


def _dos_a_la_vez(url, **entorno):
    """Dos procesos que esperan la misma señal para migrar. Contesta lo que dijo cada uno."""
    senal = tempfile.mktemp(dir=base.CARPETA)
    codigo = f"import os, time\nprint('listo', flush=True)\nwhile not os.path.exists({senal!r}): time.sleep(0.001)\n{ABRE}"
    entorno = dict({"DATABASE_URL": url}, **entorno)
    procesos = [subprocess.Popen(
        [sys.executable, "-c", f"import sys; sys.path.insert(0, {base.AQUI!r}); import base\n{codigo}"],
        env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True) for _ in range(2)]
    for p in procesos:
        assert p.stdout.readline() == "listo\n"
    open(senal, "w").close()
    salidas = [p.communicate(timeout=100) for p in procesos]
    for p, (salida, error) in zip(procesos, salidas):
        assert p.returncode == 0, error
        assert "Aviso" not in salida, salida
    return [json.loads(salida.splitlines()[-1]) for salida, _ in salidas]


def prueba_58_dos_procesos_a_la_vez():
    """58. Dos procesos migrando a la vez la misma base: los dos arrancan, ocho veces de ocho."""
    ruta = os.path.join(base.CARPETA, "juntos.db")
    motor = _llena_de_antes("sqlite:///" + ruta)
    antes = base.vuelca(motor)
    motor.dispose()
    for i in range(8):
        copia = f"{ruta}.{i}"
        shutil.copy(ruta, copia)
        dichos = _dos_a_la_vez("sqlite:///" + copia)
        assert sum(d[0] for d in dichos) == 21, dichos      # entre los dos, cada columna una sola vez
        despues = base.vuelca(create_engine("sqlite:///" + copia))
        _no_perdio_nada(antes, despues)
        _las_de_antes_siguen_igual(despues)


def prueba_58_en_postgres():
    """58. Lo mismo en Postgres."""
    with base.postgres() as url:
        motor = _llena_de_antes(url)
        antes = base.vuelca(motor)
        motor.dispose()
        dichos = _dos_a_la_vez(url, DB_SSL_REQUIRED="false")
        assert sum(d[0] for d in dichos) == 21, dichos
        despues = base.vuelca(motor)
        motor.dispose()
        _no_perdio_nada(antes, despues)
        _las_de_antes_siguen_igual(despues)


def _sin_indice(nombre, columna):
    """Una base donde ese índice único no se puede crear: ya hay dos homenajes con el mismo dato."""
    ruta = os.path.join(base.CARPETA, nombre + ".db")
    assert base.en_otro_proceso(ABRE, DATABASE_URL="sqlite:///" + ruta).returncode == 0
    with sqlite3.connect(ruta) as conn:
        conn.execute(f"DROP INDEX {nombre}")
        for i in range(2):
            conn.execute(f"INSERT INTO perfiles (nombre, fechas, biografia, identificador, {columna}) VALUES ('A', '', '', 'a{i}', 'repetido')")
    conn.close()
    return base.en_otro_proceso("import main; print('abrió')", DATABASE_URL="sqlite:///" + ruta)


def prueba_dos_procesos_dan_el_mismo_codigo():
    """Dos procesos poniendo códigos a la vez: los dos leen el mismo, y nunca cambia después."""
    ruta = os.path.join(base.CARPETA, "codigos.db")
    _llena_de_antes("sqlite:///" + ruta).dispose()
    codigo = ("import json, database, creacion; ids = [i for (i,) in database.SessionLocal().query(database.PerfilDifunto.id)]; "
              "print(json.dumps([0, {i: creacion.codigo_de(i) for i in ids}]))")
    with base.cambia(sys.modules[__name__], ABRE=codigo):
        uno, otro = _dos_a_la_vez("sqlite:///" + ruta)
        tercero, _ = _dos_a_la_vez("sqlite:///" + ruta)
    assert uno[1] and uno == otro == tercero, (uno, otro, tercero)


def prueba_59_sin_los_indices_unicos_no_abre():
    """59. Si falta ux_perfiles_llave o ux_perfiles_codigo y no se puede crear, no abre y dice cuál."""
    for nombre, columna in (("ux_perfiles_llave", "llave_hash"), ("ux_perfiles_codigo", "codigo_qr")):
        hecho = _sin_indice(nombre, columna)
        assert hecho.returncode != 0 and "abrió" not in hecho.stdout
        assert f"RuntimeError: La base de datos no quedó al día. Falta: {nombre}" in hecho.stderr, hecho.stderr
        assert "repetido" not in hecho.stdout + hecho.stderr, "un dato de la familia salió en el registro"


def prueba_59_si_falta_una_columna_no_abre():
    """59. Una columna que no se pudo agregar también detiene el arranque."""
    codigo = """
import sqlalchemy.engine.base as eb
antes = eb.Connection.execute
def execute(self, orden, *a, **k):
    if "ADD COLUMN codigo_qr" in str(orden):
        from sqlalchemy.exc import OperationalError
        raise OperationalError("x", {}, Exception("la tabla está ocupada"))
    return antes(self, orden, *a, **k)
eb.Connection.execute = execute
import database"""
    ruta = os.path.join(base.CARPETA, "falta.db")
    _llena_de_antes("sqlite:///" + ruta).dispose()
    hecho = base.en_otro_proceso(codigo, DATABASE_URL="sqlite:///" + ruta)
    assert hecho.returncode != 0 and "Falta: perfiles.codigo_qr" in hecho.stderr, hecho.stderr
    # Al abrir otra vez, ya con la tabla libre, termina lo que quedó pendiente.
    hecho = base.en_otro_proceso(ABRE, DATABASE_URL="sqlite:///" + ruta)
    assert hecho.returncode == 0 and json.loads(hecho.stdout.splitlines()[-1])[0] == 1, hecho.stdout + hecho.stderr


def prueba_los_indices_de_la_llave_y_el_codigo_no_dejan_repetir():
    """Dos homenajes no comparten llave ni código, y los vacíos sí se pueden repetir."""
    from sqlalchemy.exc import IntegrityError
    a, b = base.siembra(), base.siembra()
    for columna in ("llave_hash", "codigo_qr"):
        orden = f"UPDATE perfiles SET {columna} = (SELECT {columna} FROM perfiles WHERE id = {a.id}) WHERE id = {b.id}"
        try:
            with database.engine.begin() as conn:
                conn.execute(text(orden))
        except IntegrityError:
            pass
        else:
            raise AssertionError(f"dejó repetir {columna}")
        with database.engine.begin() as conn:
            conn.execute(text(f"UPDATE perfiles SET {columna} = '' WHERE id IN ({a.id}, {b.id})"))
