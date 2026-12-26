"""El respaldo: que con él se pueda rehacer el sitio entero."""

import datetime
import hashlib
import json
import os
import shutil

import base
import restaura
from sqlalchemy import func, text

import creacion
import database
import respaldo
from peticiones import dice, empieza, en_el_panel, extrano, foto, limpia_frenos, publica

P = database.PerfilDifunto
CON_OTRO_NUMERO = {"mensajes_recuerdo", "momentos_inolvidables", "velas_encendidas", "comentarios_foto"}


def _copia(main):
    db = database.SessionLocal()
    try:
        return json.loads(json.dumps(respaldo.armar(db, main._datos_familiar), ensure_ascii=False))
    finally:
        db.close()


def prueba_ninguna_columna_se_queda_por_fuera():
    """Toda columna de cada tabla está en la copia, o anotada en NO_VIAJAN. Una columna nueva hace fallar esta prueba."""
    main = base.sitio()
    a = base.siembra("publicado")
    copia = _copia(main)
    p = next(p for p in copia["perfiles"] if p["id"] == a.id)
    lleva = set(p) | set(p["gestion"]) | {"mapa_" + c for c in p["mapa"]}
    faltan = {c.name for c in P.__table__.columns} - lleva - set(respaldo.NO_VIAJAN)
    assert not faltan, f"faltan en el respaldo: {faltan}"
    assert not set(respaldo.NO_VIAJAN) & lleva

    def columnas(modelo, *otro_nombre):
        return {c.name for c in modelo.__table__.columns} - {"perfil_id", "foto_id"} - set(otro_nombre)
    assert columnas(database.FamiliarArbol) <= set(p["familiares"][0])
    assert columnas(database.FotoGaleria, "url_foto") <= set(p["fotos"][0]) and "url" in p["fotos"][0]
    assert columnas(database.MomentoInolvidable, "id") <= set(p["momentos"][0])
    assert columnas(database.MensajeRecuerdo, "id", "fecha_creacion") <= set(p["mensajes"][0])
    assert columnas(database.VelaEncendida, "id", "fecha_encendida") <= set(p["velas_dedicadas"][0])
    assert columnas(database.ComentarioFoto, "id", "fecha_creacion") <= set(p["fotos"][0]["comentarios"][0])
    assert {c.name for c in database.Reporte.__table__.columns} == set(copia["reportes"][0])
    # Las tablas que no van son dos, y se saben cuáles: los dibujos se rehacen solos y los cupos son del día.
    van = {"perfiles", "fotos_galeria", "familiares_arbol", "reportes"} | CON_OTRO_NUMERO
    assert {t.name for t in database.Base.metadata.sorted_tables} == van | {"dibujos_arbol", "cupos"}


def prueba_el_pin_en_claro_no_sale_nunca():
    """Un memorial con el PIN en claro lo pierde en la copia; la huella sí viaja."""
    main = base.sitio()
    a = base.siembra(familia=False, con_todo=False, pin_familia="918273", pin_hash="pbkdf2$huella")
    copia = json.dumps(_copia(main), ensure_ascii=False)
    assert "918273" not in copia and "pbkdf2$huella" in copia and "pin_familia" not in copia
    with database.engine.begin() as conn:
        conn.execute(P.__table__.update().where(P.id == a.id).values(pin_familia="", pin_hash="sin-clave"))


def _comprueba(destino, antes, llaves):
    """La base nueva dice lo mismo que la vieja, con los mismos números."""
    despues = base.vuelca(destino)
    for tabla in antes:
        if tabla in ("dibujos_arbol", "cupos"):
            assert not despues[tabla]
            continue
        if tabla not in CON_OTRO_NUMERO:
            assert set(antes[tabla]) == set(despues[tabla]), f"{tabla}: cambiaron los números"
        quitar = ("id",) if tabla in CON_OTRO_NUMERO else respaldo.NO_VIAJAN

        def lista(filas):
            # Un vacío y un NULL valen lo mismo en todo el sitio, y el respaldo escribe "".
            limpias = [{k: (None if v == "" else v) for k, v in f.items() if k not in quitar} for f in filas.values()]
            return sorted(limpias, key=lambda f: json.dumps(f, sort_keys=True, default=str))
        for vieja, nueva in zip(lista(antes[tabla]), lista(despues[tabla])):
            assert vieja == nueva, (tabla, {k: (v, nueva[k]) for k, v in vieja.items() if v != nueva[k]})
        assert len(antes[tabla]) == len(despues[tabla]), f"{tabla}: no volvieron todas"
    with destino.connect() as conn:
        for perfil_id, llave in llaves.items():
            huella = hashlib.sha256(llave.encode()).hexdigest()
            assert conn.execute(text("SELECT id FROM perfiles WHERE llave_hash=:h"), {"h": huella}).scalar() == perfil_id


SIGUE_VIVO = """
import creacion, database, main
from sqlalchemy import func
P = database.PerfilDifunto
db = database.SessionLocal()
viejo = db.query(P).filter(P.nombre == "Con PIN").first()
assert main.verificar_pin_familiar("romero 41", viejo) and not main.verificar_pin_familiar("romero 42", viejo)
ultimo, foto = db.query(func.max(P.id)).scalar(), db.query(func.max(database.FotoGaleria.id)).scalar()
db.close()  # el Postgres de prueba atiende una conexión a la vez
assert creacion.poner_codigos() == 0, "le puso código a uno que ya tenía"
nuevo, _ = creacion.crear_borrador(creacion.llave_nueva(), "Nueva", "Persona")
f = database.FotoGaleria(url_foto="x", likes=0, perfil_id=ultimo)
db.add_all([f, database.MensajeRecuerdo(autor="a", texto="b", perfil_id=ultimo), database.VelaEncendida(perfil_id=ultimo),
            database.FamiliarArbol(nombre="a", relacion="Hija", perfil_id=ultimo),
            database.MomentoInolvidable(anio="1", titulo="t", descripcion="", perfil_id=ultimo),
            database.Reporte(perfil_id=ultimo, motivo="otro", texto="x")])
db.commit()
assert nuevo > ultimo and f.id > foto, (nuevo, ultimo, f.id, foto)
print("SIGUE VIVO")
"""


def _rehace(url, copia, antes, llaves):
    archivo = os.path.join(base.CARPETA, "copia.json")
    with open(archivo, "w", encoding="utf-8") as f:
        json.dump(copia, f, ensure_ascii=False)
    # Con la orden que correría el dueño: base vacía, database.py arma las tablas y restaura.py carga.
    cargar = (f"import runpy; sys.argv = ['restaura.py', {archivo!r}]\n"
              f"runpy.run_path({os.path.join(base.AQUI, 'restaura.py')!r}, run_name='__main__')")
    hecho = base.en_otro_proceso(cargar, DATABASE_URL=url, DB_SSL_REQUIRED="false")
    assert f"Se cargaron {copia['total_perfiles']} homenajes." in hecho.stdout, hecho.stdout + hecho.stderr[-2500:]
    destino = base.motor(url)
    _comprueba(destino, antes, llaves)
    destino.dispose()
    otra = base.en_otro_proceso(cargar, DATABASE_URL=url, DB_SSL_REQUIRED="false")
    assert "Esta base ya tiene homenajes" in otra.stderr, "cargó encima de una base con datos"


def prueba_63_se_rehace_en_una_base_vacia():
    """63. En SQLite y en Postgres: mismos números, códigos, llaves y árbol, abre un PIN de antes, y se puede seguir creando."""
    main = base.sitio()
    todos = base.los_seis()
    todos["pagado"] = base.siembra("publicado", plan="premium", estado_pago="pagado", pagado_hasta=datetime.date(2027, 12, 24))
    todos["sin escoger"] = base.siembra("borrador", plan="")
    viejo = base.siembra(familia=False, nombre="Con PIN")
    db = database.SessionLocal()
    main.asignar_pin(db.get(P, viejo.id), "romero 41")
    db.commit()
    db.close()
    creacion.poner_codigos()
    antes = base.vuelca()
    copia = _copia(main)
    assert copia["version"] == 2 and copia["total_perfiles"] == len(antes["perfiles"])
    llaves = {h.id: h.llave for caso, h in todos.items() if h.llave and caso != "borrando"}
    hasta = {p["id"]: p["pagado_hasta"] for p in copia["perfiles"]}
    assert hasta[todos["pagado"].id] == "2027-12-24" and hasta[todos["publicado"].id] is None

    def en(url):
        _rehace(url, copia, antes, llaves)
        vivo = base.en_otro_proceso(SIGUE_VIVO, DATABASE_URL=url, DB_SSL_REQUIRED="false")
        assert "SIGUE VIVO" in vivo.stdout, vivo.stdout + vivo.stderr[-2500:]
    en("sqlite:///" + os.path.join(base.CARPETA, "restaurada.db"))
    with base.postgres() as url:
        en(url)


def prueba_63_con_la_copia_de_los_memoriales_de_antes():
    """63. La base del taller, con 15 memoriales de antes: se actualiza, se respalda y se rehace igual, también en Postgres."""
    carpeta = base.REPO
    while carpeta != "/" and not os.path.exists(os.path.join(carpeta, "S", "rev_rep_fam.antes_formulario.db")):
        carpeta = os.path.dirname(carpeta)
    original = os.path.join(carpeta, "S", "rev_rep_fam.antes_formulario.db")
    if not os.path.exists(original):
        raise base.Omitida("aquí no está la base del taller")
    suya, archivo = (os.path.join(base.CARPETA, n) for n in ("taller.db", "copia_taller.json"))
    shutil.copy(original, suya)
    hecho = base.en_otro_proceso(f"""
import json, creacion, database, main, respaldo
creacion.poner_codigos()
json.dump(respaldo.armar(database.SessionLocal(), main._datos_familiar), open({archivo!r}, "w"))
print("LISTO")""", DATABASE_URL="sqlite:///" + suya)
    assert "LISTO" in hecho.stdout, hecho.stderr[-2500:]
    motor = base.motor("sqlite:///" + suya)
    antes = base.vuelca(motor)
    motor.dispose()
    # Hay fotos, mensajes y momentos sin homenaje, de cuando el sitio tenía uno solo. No se ven
    # en ninguna página, y la copia nunca los ha traído: son los únicos que no vuelven.
    for tabla, filas in antes.items():
        antes[tabla] = {n: f for n, f in filas.items() if f.get("perfil_id", 1) is not None}
    comentarios = antes["comentarios_foto"]
    antes["comentarios_foto"] = {n: c for n, c in comentarios.items() if (c["foto_id"],) in antes["fotos_galeria"]}
    with open(archivo, encoding="utf-8") as f:
        copia = json.load(f)
    assert copia["total_perfiles"] == 15 and sum(len(p["familiares"]) for p in copia["perfiles"]) == 193
    assert all(len(p["codigo_qr"]) == 6 for p in copia["perfiles"])
    _rehace("sqlite:///" + os.path.join(base.CARPETA, "taller_rehecha.db"), copia, antes, {})
    with base.postgres() as url:
        _rehace(url, copia, antes, {})


def _sigue_vivo_por_el_sitio(llaves, viejo):
    """Con la base rehecha y el sitio encima: abre la llave de siempre, abre el PIN viejo, y todo se puede seguir usando."""
    base.sitio()

    def numeros():
        with database.SessionLocal() as db:
            return [db.query(func.max(m.id)).scalar() for m in (
                P, database.FotoGaleria, database.MensajeRecuerdo, database.VelaEncendida, database.FamiliarArbol,
                database.MomentoInolvidable)]

    antes = numeros()
    for perfil_id, (identificador, llave, estado) in llaves.items():
        limpia_frenos()
        suyo = dice(base.cliente(cookies={f"familia_{perfil_id}": llave}).get(f"/api/homenajes/{identificador}"), 200)
        assert (suyo["permiso"], suyo["estado"], suyo["nombre"][:7]) == ("llave", estado, "Rosalba"), suyo
        otra = base.cliente(cookies={f"familia_{perfil_id}": "f" * 32})
        dice(otra.get(f"/api/homenajes/{identificador}"), 403 if estado == "publicado" else 404)

    identificador, clave = viejo
    c = base.cliente()
    dice(c.post(f"/api/verificar_pin/{identificador}", json={"pin": "romero 42"}), 401)
    dice(c.post(f"/api/verificar_pin/{identificador}", json={"pin": clave}), 200)
    dice(c.post(f"/agregar_momento/{identificador}", json={"anio": "1970", "titulo": "El viaje", "descripcion": "Al mar."}), 200)
    dice(c.post(f"/subir_fotos/{identificador}", files=[("archivos", ("f.jpg", foto(), "image/jpeg"))]), 200)
    dice(c.post(f"/api/familiar/{identificador}", json={"nombre": "Lucía", "relacion": "Hija"}), 200)

    # Un extraño deja lo suyo, y una familia nueva hace el homenaje entero.
    visita = extrano()
    dice(visita.post(f"/dejar_mensaje/{identificador}", json={"autor": "Ana", "texto": "La recuerdo."}), 200)
    dice(visita.post(f"/api/encender_vela/{identificador}"), 200)
    c = base.cliente()
    cual = dice(empieza(c, nombres="Nueva"), 201)["identificador"]
    dice(publica(c, cual), 200)
    despues = numeros()
    assert all(b > a for a, b in zip(antes, despues)), (antes, despues)


def prueba_63_por_el_sitio():
    """63. La copia que baja el dueño del panel rehace el sitio: abren las mismas llaves y los mismos PIN, y se sigue creando."""
    main = base.sitio()
    limpia_frenos()
    todos = base.los_seis()
    viejo = base.siembra("publicado", familia=False, nombre="Con PIN")
    db = database.SessionLocal()
    main.asignar_pin(db.get(P, viejo.id), "romero 41")
    db.commit()
    db.close()
    dice(extrano().get("/api/admin/respaldo"), 401)
    r = en_el_panel().get("/api/admin/respaldo")
    dice(r, 200)
    assert "attachment" in r.headers["content-disposition"], r.headers
    archivo = os.path.join(base.CARPETA, "bajada.json")
    with open(archivo, "wb") as f:
        f.write(r.content)
    llaves = {h.id: (h.identificador, h.llave, {"oculto": "guardado"}.get(caso, caso)) for caso, h in todos.items() if caso in ("borrador", "publicado", "oculto")}
    cargar = (f"import runpy; sys.argv = ['restaura.py', {archivo!r}]\n"
              f"runpy.run_path({os.path.join(base.AQUI, 'restaura.py')!r}, run_name='__main__')")
    usar = f"import prueba_respaldo as t; t._sigue_vivo_por_el_sitio({llaves!r}, {(viejo.identificador, 'romero 41')!r}); print('SIGUE VIVO')"

    def en(url):
        for codigo, espera in ((cargar, "Se cargaron"), (usar, "SIGUE VIVO")):
            hecho = base.en_otro_proceso(codigo, DATABASE_URL=url, DB_SSL_REQUIRED="false")
            assert espera in hecho.stdout, hecho.stdout[-500:] + hecho.stderr[-2500:]
    en("sqlite:///" + os.path.join(base.CARPETA, "bajada.db"))
    with base.postgres() as url:
        en(url)


def prueba_las_copias_de_antes_de_la_fecha_se_cargan():
    """Las que se bajaron antes de existir `pagado_hasta` no la traen: se cargan igual, sin fecha."""
    main = base.sitio()
    h = base.siembra("publicado", plan="premium", estado_pago="pagado")
    copia = _copia(main)
    for p in copia["perfiles"]:
        del p["pagado_hasta"]
    destino = base.motor("sqlite:///" + os.path.join(base.CARPETA, "sin_fecha.db"))
    database.Base.metadata.create_all(destino)
    assert restaura.cargar(copia, destino) == copia["total_perfiles"]
    suyo = base.vuelca(destino)["perfiles"][(h.id,)]
    destino.dispose()
    assert (suyo["plan"], suyo["estado_pago"], suyo["pagado_hasta"]) == ("premium", "pagado", None)


def prueba_una_copia_de_la_version_1_no_se_carga():
    """Una copia vieja no trae los números de los homenajes: se dice, y no se toca nada."""
    try:
        restaura.cargar({"perfiles": []})
    except ValueError as e:
        assert "descargar una nueva" in str(e)
    else:
        raise AssertionError("aceptó una copia sin números")
