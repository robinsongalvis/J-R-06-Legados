"""Vuelve a cargar una copia de respaldo en una base vacía.

    DATABASE_URL=... python pruebas/restaura.py respaldo-legados-2026-12-24_1015.json

Las tablas las crea database.py al importarse. Conserva los números de cada homenaje, de
cada foto y de cada familiar: la carpeta de la nube es h{id} y la galleta de los celulares
es familia_{id}, así que con otro número no abrirían. No toca una base que ya tenga homenajes.
"""

import datetime
import json
import os
import sys

from sqlalchemy import func, insert, select, text, update

_VINCULOS = ("padre_id", "pareja_id", "rama_id")


def _fecha(valor):
    return datetime.datetime.fromisoformat(valor) if valor else None


def _dia(valor):
    return datetime.date.fromisoformat(valor) if valor else None


def cargar(datos: dict, engine=None) -> int:
    """Contesta cuántos homenajes cargó. Todo entra en una sola transacción: o queda completo o vacío."""
    import database
    engine = engine or database.engine
    if datos.get("version") != 2:
        raise ValueError("Esta copia no trae los números de los homenajes. Hay que descargar una nueva.")
    Perfil = database.PerfilDifunto
    fechas = {c.name for c in Perfil.__table__.columns if str(c.type) in ("DATETIME", "TIMESTAMP")}
    dias = {c.name for c in Perfil.__table__.columns if str(c.type) == "DATE"}

    with engine.begin() as conn:
        if conn.execute(select(func.count(Perfil.id))).scalar():
            raise ValueError("Esta base ya tiene homenajes. Solo se carga en una vacía.")

        for p in datos["perfiles"]:
            valores = {c.name: p[c.name] for c in Perfil.__table__.columns if c.name in p}
            valores.update(p["gestion"])
            valores.update({"mapa_" + campo: valor for campo, valor in p["mapa"].items()})
            valores.update({n: _fecha(valores.get(n)) for n in fechas if n in valores})
            valores.update({n: _dia(valores.get(n)) for n in dias if n in valores})
            valores.update(pin_familia="", pin_debil=int(p["pin_debil"]))
            conn.execute(insert(Perfil).values(valores))

            de_este = {"perfil_id": p["id"]}
            for f in p["fotos"]:
                conn.execute(insert(database.FotoGaleria).values(id=f["id"], url_foto=f["url"], likes=f["likes"], **de_este))
                for c in f["comentarios"]:
                    conn.execute(insert(database.ComentarioFoto).values(
                        texto=c["texto"], fecha_creacion=_fecha(c["fecha"]), foto_id=f["id"]))
            for m in p["mensajes"]:
                # Las copias de antes del 27 de diciembre de 2026 no traen la flor.
                conn.execute(insert(database.MensajeRecuerdo).values(
                    autor=m["autor"], texto=m["texto"], likes=m["likes"], fecha_creacion=_fecha(m["fecha"]),
                    flor=int(bool(m.get("flor", False))), **de_este))
            for m in p["momentos"]:
                conn.execute(insert(database.MomentoInolvidable).values(**m, **de_este))
            for f in p["familiares"]:
                conn.execute(insert(database.FamiliarArbol).values(
                    dict({k: v for k, v in f.items() if k not in _VINCULOS}, **de_este)))
            for v in p["velas_dedicadas"]:
                conn.execute(insert(database.VelaEncendida).values(
                    nombre=v["nombre"], mensaje=v["mensaje"], duracion_horas=v["duracion_horas"],
                    fecha_encendida=_fecha(v["fecha"]), **de_este))
            for cuando in p["velas_anonimas"]:
                conn.execute(insert(database.VelaEncendida).values(
                    mensaje="", duracion_horas=0, fecha_encendida=_fecha(cuando), **de_este))

        # Los vínculos del árbol, cuando ya están todas las personas: si no, Postgres rechaza
        # a quien señala a alguien que todavía no se ha cargado.
        for p in datos["perfiles"]:
            for f in p["familiares"]:
                vinculos = {k: f[k] for k in _VINCULOS if f.get(k) is not None}
                if vinculos:
                    conn.execute(update(database.FamiliarArbol).where(database.FamiliarArbol.id == f["id"]).values(vinculos))

        for r in datos["reportes"]:
            conn.execute(insert(database.Reporte).values(dict(r, creado_en=_fecha(r["creado_en"]))))

        # Postgres cuenta los números aparte. Si no se le dice por dónde va, lo primero que se
        # cree después choca con uno que ya existe.
        if engine.dialect.name == "postgresql":
            for tabla in database.Base.metadata.sorted_tables:
                if "id" in tabla.columns and conn.execute(select(func.max(tabla.c.id))).scalar():
                    conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{tabla.name}', 'id'), (SELECT max(id) FROM {tabla.name}))"))
    return len(datos["perfiles"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as archivo:
        copia = json.load(archivo)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    print(f"Se cargaron {cargar(copia)} homenajes.")
