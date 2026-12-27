"""Fechas para recordar: las cuentas, los textos, el día de Colombia, los permisos, la flor y la vela (ESPEC_FECHAS.md, 7)."""

import datetime
import json
import os
import re
import shutil
import subprocess

import base
from base import siembra
import peticiones as p
from peticiones import CON_CLAVE, SE_QUITO, EN_REVISION, con_clave, con_llave, dice, en_el_panel, extrano, limpia_frenos
from prueba_guardia import ESTADOS, _esperado, _siembra as _en_estado

import conmemoraciones as cm
from conmemoraciones import _cae, aviso, filas, frases, lee, recuerda

D = datetime.date
EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
EJEMPLO = "25 de abril de 1940 - 25 de diciembre de 2011"
FECHAS_JS = os.path.join(base.REPO, "static", "crear", "fechas.js")
ANTES_DB = os.path.join(os.path.dirname(os.path.dirname(base.REPO)), "S", "rev_rep_fam.antes_formulario.db")
PATCH = ("PATCH", "/api/homenajes/{identificador}")
TRES = {"mensaje_aniversario": "Hoy te recordamos.", "mensaje_cumpleanos": "Feliz día, abuela.", "conmemoraciones": False}
_cuenta = [0]


def _ok(que, a, b):
    _cuenta[0] += 1
    assert a == b, (que, a, b)


def _en_colombia(main, *cuando):
    """El sitio con el reloj de Colombia puesto en ese instante."""
    return base.cambia(main, ahora_colombia=lambda: datetime.datetime(*cuando, tzinfo=main.ZONA_COLOMBIA))


# ==========================================
# 1. LAS CUENTAS, DÍA POR DÍA (el ensayo de conmemora/prueba_conmemoraciones.py)
# ==========================================
A_MANO = [
    ("1954 al 2020", (1954, None, None), (2020, None, None)), ("1950 al 2020 \\", (1950, None, None), (2020, None, None)),
    ("1948-2023", (1948, None, None), (2023, None, None)), ("1948 – 2023", (1948, None, None), (2023, None, None)),
    ("12 de marzo de 1948 - 3 de junio de 2023", (1948, 3, 12), (2023, 6, 3)),
    ("Marzo 12 de 1948 - Junio 3 de 2023", (1948, 3, 12), (2023, 6, 3)), ("marzo 12, 1948 a junio 3, 2023", (1948, 3, 12), (2023, 6, 3)),
    ("12/03/1948 - 03/06/2023", (1948, 3, 12), (2023, 6, 3)), ("12-03-1948 - 03-06-2023", (1948, 3, 12), (2023, 6, 3)),
    ("12-mar-1948 / 3-jun-2023", (1948, 3, 12), (2023, 6, 3)), ("1948-03-12 a 2023-06-03", (1948, 3, 12), (2023, 6, 3)),
    ("Nació el 1° de mayo de 1940, falleció el 25 de diciembre del 2011", (1940, 5, 1), (2011, 12, 25)),
    ("Falleció el 25 de diciembre de 2011", None, (2011, 12, 25)), ("* 12 de marzo de 1948  † 3 de junio de 2023", (1948, 3, 12), (2023, 6, 3)),
    ("septiembre de 1951 – 9 de setiembre de 2024", (1951, 9, None), (2024, 9, 9)),
    ("Primero de enero de 1930 - 29 de febrero de 2012", (1930, 1, 1), (2012, 2, 29)),
    ("Nació el 12 de marzo de 1948 · Falleció en 2023", (1948, 3, 12), (2023, None, None)),
    ("Nació un 12 de marzo · Falleció el 3 de junio de 2023", (None, 3, 12), (2023, 6, 3)),
    # Lo que no se entiende, o se contradice, no se adivina
    ("", None, None), (None, None, None), ("Q.E.P.D.", None, None), ("Siempre en nuestros corazones", None, None),
    ("25 de diciembre de 2011", None, None), ("2020 al 1954", None, None), ("30 de febrero de 1949 - 2020", None, None),
    ("03/25/1948 - 2020", None, None), ("a los 72 años, 1948 - 2020", None, None), ("1948 - 1990 - 2020", None, None),
    ("29 de febrero de 2011 - 2020", None, None),
    # Un cero escrito no es «sin mes» ni «sin día»: no se entiende (y a calendar lo tumbaba)
    ("12/00/1950 - 2020", None, None), ("31/00/1950 - 2020", None, None), ("12-0-1950 - 2020", None, None), ("1950-00-12 a 2020", None, None),
    ("0 de mayo de 1950 - 2020", None, None), ("00/05/1950 - 2020", None, None), ("mayo 0 de 1950 - 2020", None, None),
]


def prueba_1_lee_lo_escrito_a_mano():
    """1. Las formas de hoy en perfiles.fechas: completas, solo años, a medias, con verbo, raras; una sola solo vale en los de familia."""
    for t, a, b in A_MANO:
        _ok(("lee", t), lee(t), (a, b))
    _ok("una sola, de familia", lee("3 de junio de 2023", True), ((2023, 6, 3), (2023, 6, 3)))
    _ok("una sola, de antes", lee("3 de junio de 2023", False), (None, None))
    _ok("mes 00, de familia", lee("1950-00-12", True), (None, None))
    _ok("día 0, de familia", lee("0 de mayo de 1950", True), (None, None))


def prueba_1_las_cuentas_del_ejemplo():
    """1. El ejemplo del encargo: el día, la víspera, el día después, el cumpleaños, solo años, caen juntos, el mismo día, el futuro."""
    r = recuerda(EJEMPLO, D(2026, 12, 25))
    _ok("ejemplo", (r["hoy"], r["fallecimiento"]["cumple"], r["transcurrido"], r["edad_al_fallecer"]), ("aniversario", 15, (15, 0, 0), 71))
    r = recuerda(EJEMPLO, D(2026, 12, 24))
    _ok("víspera", (r["hoy"], r["fallecimiento"]["faltan"], r["transcurrido"], r["fallecimiento"]["cumple"]), (None, 1, (14, 11, 29), 15))
    r = recuerda(EJEMPLO, D(2026, 12, 26))
    _ok("al otro día", (r["hoy"], r["fallecimiento"]["faltan"], r["fallecimiento"]["cumple"], r["transcurrido"]), (None, 364, 16, (15, 0, 1)))
    r = recuerda(EJEMPLO, D(2027, 4, 25))
    _ok("cumpleaños", (r["hoy"], r["nacimiento"]["cumple"]), ("cumpleanos", 87))
    r = recuerda("1954 al 2020", D(2026, 6, 1))
    _ok("solo años", (r["hoy"], r["fallecimiento"]["este_anio"], r["nacimiento"]["este_anio"], r["edad_al_fallecer"], r["transcurrido"]), (None, 6, 72, None, None))
    r = recuerda("3 de junio de 1950 - 3 de junio de 2023", D(2026, 6, 3))
    _ok("caen juntos", (r["hoy"], r["tambien_cumple"]), ("aniversario", True))
    _ok("el mismo día que falleció", recuerda("3 de junio de 1950 - 5 de junio de 2026", D(2026, 6, 5))["hoy"], None)
    r, hoy = recuerda("3 de junio de 1950 - 3 de junio de 2026", D(2026, 6, 3)), D(2026, 6, 3)
    _ok("el mismo día que falleció, aunque sea su cumpleaños", (r["hoy"], _fila(filas(r, hoy), "Su cumpleaños")["detalle"], _fila(filas(r, hoy), "Su vida")["detalle"]), (None, "", "Vivió 76 años"))
    _ok("y al año siguiente sí", recuerda("3 de junio de 1950 - 3 de junio de 2026", D(2027, 6, 3))["hoy"], "aniversario")
    _ok("el 29 de febrero en que partió", recuerda("29 de febrero de 1952 - 29 de febrero de 2020", D(2020, 2, 29))["hoy"], None)
    _ok("un cumpleaños que no cae el día de la partida sí se recuerda", recuerda("2 de junio de 1950 - 3 de junio de 2026", D(2027, 6, 2))["hoy"], "cumpleanos")
    _ok("fecha del futuro", recuerda("1950 - 2030", D(2026, 6, 3)), None)
    _ok("29 feb en año normal", recuerda("1940 - 29 de febrero de 2012", D(2027, 2, 28))["hoy"], "aniversario")
    _ok("29 feb en bisiesto, el 28", recuerda("1940 - 29 de febrero de 2012", D(2028, 2, 28))["hoy"], None)
    _ok("29 feb en bisiesto, el 29", recuerda("1940 - 29 de febrero de 2012", D(2028, 2, 29))["hoy"], "aniversario")


def prueba_1_doce_anios_dia_por_dia():
    """1. Cuatro fechas difíciles, doce años seguidos: un aniversario al año, ni cero ni dos, y las cuentas cuadran."""
    desde = _cuenta[0]
    for texto, m, d, anio in [("1 de enero de 1940 - 25 de diciembre de 2011", 12, 25, 2011), ("1 de julio de 1940 - 29 de febrero de 2012", 2, 29, 2012),
                              ("1 de julio de 1940 - 31 de diciembre de 2015", 12, 31, 2015), ("1 de julio de 1940 - 1 de enero de 2016", 1, 1, 2016)]:
        vistos, hoy, antes = {}, D(2020, 1, 1), None
        while hoy < D(2032, 1, 1):
            r = recuerda(texto, hoy)
            f, t = r["fallecimiento"], r["transcurrido"]
            if r["hoy"] == "aniversario":
                vistos.setdefault(hoy.year, []).append(hoy)
                _ok(("años justos", texto, hoy), t, (hoy.year - anio, 0, 0))
            _ok(("faltan", texto, hoy), hoy + datetime.timedelta(f["faltan"]), f["proxima"])
            _ok(("rango", texto, hoy), 0 <= t[1] < 12 and 0 <= t[2] <= 30, True)
            if antes:
                _ok(("no retrocede", texto, hoy), t > antes, True)
            antes, hoy = t, hoy + datetime.timedelta(1)
        for a in range(2020, 2032):
            _ok(("uno al año", texto, a), vistos.get(a), [_cae(a, m, d)])
    assert _cuenta[0] - desde > 50000, _cuenta[0] - desde
    print(f"           {_cuenta[0] - desde} comprobaciones", end="")


def prueba_1_lo_que_escribe_el_asistente():
    """1. Las 324 combinaciones que arma static/crear/fechas.js (Fechas.arma) se leen igual, con una_vale_por_dos."""
    node = shutil.which("node")
    if not node:
        raise base.Omitida("aquí no está node")
    g = subprocess.run([node, "-e", """
      const fs=require('fs');const vm=require('vm');const s=fs.readFileSync(process.argv[1],'utf8');
      const w={};w.window=w;w.globalThis=w;w.self=w;const c=vm.createContext(w);vm.runInContext(s+';globalThis.__F=(typeof Fechas!=="undefined"?Fechas:globalThis.Fechas)',c);
      const F=c.__F;const D=[null,1,12,29],M=[null,2,9],An=[null,1948],Af=[null,2024];const o=[];
      for(const a of An)for(const b of M)for(const d of D)for(const e of Af)for(const f of M)for(const h of D){
        if((d&&!b)||(h&&!f))continue; const n={anio:a,mes:b,dia:d},q={anio:e,mes:f,dia:h}; let t; try{t=F.arma({nacio:n,fallecio:q})}catch(x){t='ERR '+x.message} o.push([n,q,t])}
      console.log(JSON.stringify(o))""", FECHAS_JS], capture_output=True, text=True, timeout=60)
    assert g.returncode == 0, g.stderr[:400]
    muestras = json.loads(g.stdout)
    assert len(muestras) == 324, len(muestras)

    def v(parte):
        return (parte["anio"], parte["mes"], parte["dia"]) if any(parte.values()) else None
    for a, b, t in muestras:
        assert isinstance(t, str), (a, t)
        _ok(("fechas.js", t), lee(t, True), (v(a), v(b)))


# ==========================================
# 1. LOS TEXTOS (ESPEC_FECHAS.md 5.1 y 5.2)
# ==========================================
def _fila(lista, titulo):
    return next(f for f in lista if f["titulo"] == titulo)


def prueba_1_los_textos_de_la_seccion_y_de_las_experiencias():
    """1. frases y filas, letra por letra, con los casos obligatorios de la especificación (48 o más)."""
    desde, nombre = _cuenta[0], "Rosalba Díaz"
    # El día del aniversario
    d = recuerda(EJEMPLO, D(2026, 12, 25))
    f = frases(d, nombre, {})
    _ok("aniversario", f, {"etiqueta": "Un día como hoy", "titulo": "15 años de su partida", "linea": "Un día como hoy, en 2011, partió Rosalba Díaz.",
                           "extra": "Tenía 71 años.", "mensaje": "Hoy recordamos su vida contigo.", "gestos": ["vela", "flor", "recuerdo"]})
    _ok("mensaje propio", frases(d, nombre, {"aniversario": "  Te seguimos queriendo. "})["mensaje"], "Te seguimos queriendo.")
    lista = filas(d, D(2026, 12, 25))
    _ok("orden", [x["titulo"] for x in lista], ["Su cumpleaños", "Aniversario de su partida", "Su vida"])
    _ok("iconos", [x["icono"] for x in lista], ["fa-sun", "fa-dove", "fa-heart"])
    _ok("cumpleaños", _fila(lista, "Su cumpleaños"), {"icono": "fa-sun", "titulo": "Su cumpleaños", "fecha": "25 de abril", "detalle": "En 121 días cumpliría 87 años", "nota": ""})
    _ok("partida hoy", _fila(lista, "Aniversario de su partida"), {"icono": "fa-dove", "titulo": "Aniversario de su partida", "fecha": "25 de diciembre", "detalle": "Hoy se cumplen 15 años", "nota": ""})
    _ok("vida", _fila(lista, "Su vida"), {"icono": "fa-heart", "titulo": "Su vida", "fecha": "1940 - 2011", "detalle": "Vivió 71 años", "nota": ""})
    # La víspera y el día después
    d = recuerda(EJEMPLO, D(2026, 12, 24))
    _ok("víspera sin experiencia", frases(d, nombre, {}), None)
    fila = _fila(filas(d, D(2026, 12, 24)), "Aniversario de su partida")
    _ok("víspera", (fila["detalle"], fila["nota"]), ("Mañana se cumplen 15 años", "Han pasado 14 años, 11 meses y 29 días."))
    d = recuerda(EJEMPLO, D(2026, 12, 26))
    fila = _fila(filas(d, D(2026, 12, 26)), "Aniversario de su partida")
    _ok("día después", (fila["detalle"], fila["nota"]), ("En 364 días se cumplen 16 años", "Han pasado 15 años y un día."))
    _ok("cumpleaños día después", _fila(filas(d, D(2026, 12, 26)), "Su cumpleaños")["detalle"], "En 120 días cumpliría 87 años")
    # El cumpleaños
    d = recuerda(EJEMPLO, D(2027, 4, 25))
    _ok("cumpleaños", frases(d, nombre, {}), {"etiqueta": "Un día como hoy", "titulo": "Hoy cumpliría 87 años.", "linea": "Un día como hoy, en 1940, nació Rosalba Díaz.",
                                             "extra": "", "mensaje": "Hoy recordamos con cariño el día en que nació.", "gestos": ["flor", "recuerdo"]})
    _ok("mensaje propio de cumpleaños", frases(d, nombre, {"cumpleanos": "Feliz día."})["mensaje"], "Feliz día.")
    lista = filas(d, D(2027, 4, 25))
    _ok("cumpleaños hoy", _fila(lista, "Su cumpleaños")["detalle"], "Hoy cumpliría 87 años")
    _ok("partida en abril", (_fila(lista, "Aniversario de su partida")["detalle"], _fila(lista, "Aniversario de su partida")["nota"]),
        ("En 244 días se cumplen 16 años", "Han pasado 15 años y 4 meses."))
    _ok("mañana cumpliría", _fila(filas(recuerda(EJEMPLO, D(2027, 4, 24)), D(2027, 4, 24)), "Su cumpleaños")["detalle"], "Mañana cumpliría 87 años")
    # Solo años: sin edad, sin día especial
    d = recuerda("1954 al 2020", D(2026, 6, 1))
    _ok("solo años, nada hoy", frases(d, nombre, {}), None)
    _ok("solo años", filas(d, D(2026, 6, 1)), [
        {"icono": "fa-sun", "titulo": "Su nacimiento", "fecha": "1954", "detalle": "En 2026 cumpliría 72 años", "nota": ""},
        {"icono": "fa-dove", "titulo": "Su partida", "fecha": "2020", "detalle": "En 2026 se cumplen 6 años de su partida", "nota": ""}])
    _ok("mes y año", _fila(filas(recuerda("septiembre de 1951 – 9 de setiembre de 2024", D(2026, 6, 1)), D(2026, 6, 1)), "Su nacimiento")["fecha"], "septiembre de 1951")
    _ok("se cumple un año", _fila(filas(recuerda("1954 al 2025", D(2026, 6, 1)), D(2026, 6, 1)), "Su partida")["detalle"], "En 2026 se cumple un año de su partida")
    # Partió este mismo año: pudo cumplir años antes de partir, así que no se dice «cumpliría»; el año anterior sí
    _ok("solo años, partió este año", [(x["titulo"], x["detalle"]) for x in filas(recuerda("1954 al 2026", D(2026, 6, 1)), D(2026, 6, 1))],
        [("Su nacimiento", ""), ("Su partida", "")])
    _ok("solo años, partió el año pasado", _fila(filas(recuerda("1954 al 2025", D(2026, 6, 1)), D(2026, 6, 1)), "Su nacimiento")["detalle"], "En 2026 cumpliría 72 años")
    # Caen juntos: manda la partida y nombra el nacimiento
    d = recuerda("3 de junio de 1950 - 3 de junio de 2023", D(2026, 6, 3))
    f = frases(d, nombre, {})
    _ok("caen juntos", (f["titulo"], f["linea"], f["extra"], f["gestos"]),
        ("3 años de su partida", "Un día como hoy, en 2023, partió Rosalba Díaz.", "Tenía 73 años. Nació también un 3 de junio, en 1950.", ["vela", "flor", "recuerdo"]))
    lista = filas(d, D(2026, 6, 3))
    _ok("caen juntos, filas", [(x["titulo"], x["detalle"]) for x in lista],
        [("Su cumpleaños", "Hoy cumpliría 76 años"), ("Aniversario de su partida", "Hoy se cumplen 3 años"), ("Su vida", "Vivió 73 años")])
    # Un niño que no cumplió el año: ni edad ni «cumpliría», y sin fila de vida
    d = recuerda("3 de junio de 2023", D(2026, 6, 3), True)
    f = frases(d, nombre, {})
    _ok("niño", (f["titulo"], f["extra"]), ("3 años de su partida", "Nació también un 3 de junio, en 2023."))
    _ok("niño, filas", filas(d, D(2026, 6, 3)), [
        {"icono": "fa-sun", "titulo": "Su cumpleaños", "fecha": "3 de junio", "detalle": "", "nota": ""},
        {"icono": "fa-dove", "titulo": "Aniversario de su partida", "fecha": "3 de junio", "detalle": "Hoy se cumplen 3 años", "nota": ""}])
    d = recuerda("3 de junio de 2023", D(2026, 6, 4), True)
    _ok("niño, otro día", [(x["titulo"], x["detalle"], x["nota"]) for x in filas(d, D(2026, 6, 4))],
        [("Su cumpleaños", "", ""), ("Aniversario de su partida", "En 364 días se cumplen 4 años", "Han pasado 3 años y un día.")])
    # 29 de febrero
    t = "1940 - 29 de febrero de 2012"
    f = frases(recuerda(t, D(2027, 2, 28)), nombre, {})
    _ok("29 feb en año normal", (f["titulo"], f["linea"], f["extra"]), ("15 años de su partida", "Un día como hoy, en 2012, partió Rosalba Díaz.", ""))
    _ok("29 feb, fila", _fila(filas(recuerda(t, D(2027, 2, 28)), D(2027, 2, 28)), "Aniversario de su partida"),
        {"icono": "fa-dove", "titulo": "Aniversario de su partida", "fecha": "29 de febrero · en los años sin 29, el 28", "detalle": "Hoy se cumplen 15 años", "nota": ""})
    _ok("29 feb en bisiesto, el 28", frases(recuerda(t, D(2028, 2, 28)), nombre, {}), None)
    _ok("29 feb en bisiesto, el 28, fila", _fila(filas(recuerda(t, D(2028, 2, 28)), D(2028, 2, 28)), "Aniversario de su partida")["detalle"], "Mañana se cumplen 16 años")
    _ok("29 feb en bisiesto, el 29", frases(recuerda(t, D(2028, 2, 29)), nombre, {})["titulo"], "16 años de su partida")
    _ok("sin edad con solo el año de nacimiento", [x["titulo"] for x in filas(recuerda(t, D(2028, 2, 29)), D(2028, 2, 29))], ["Su nacimiento", "Aniversario de su partida"])
    # Solo la partida
    d = recuerda("Falleció el 25 de diciembre de 2011", D(2026, 12, 25))
    f = frases(d, nombre, {})
    _ok("solo partida", (f["titulo"], f["extra"]), ("15 años de su partida", ""))
    _ok("solo partida, filas", filas(d, D(2026, 12, 25)), [{"icono": "fa-dove", "titulo": "Aniversario de su partida", "fecha": "25 de diciembre", "detalle": "Hoy se cumplen 15 años", "nota": ""}])
    # Un año justo: los singulares
    d = recuerda("3 de junio de 1950 - 3 de junio de 2025", D(2026, 6, 3))
    _ok("un año", frases(d, nombre, {})["titulo"], "Un año de su partida")
    _ok("se cumple un año", _fila(filas(d, D(2026, 6, 3)), "Aniversario de su partida")["detalle"], "Hoy se cumple un año")
    _ok("ha pasado un día", _fila(filas(recuerda("3 de junio de 1950 - 3 de junio de 2025", D(2025, 6, 4)), D(2025, 6, 4)), "Aniversario de su partida")["nota"], "Ha pasado un día.")
    _ok("han pasado meses y días", _fila(filas(recuerda("3 de junio de 1950 - 3 de junio de 2025", D(2025, 9, 5)), D(2025, 9, 5)), "Aniversario de su partida")["nota"], "Han pasado 3 meses y 2 días.")
    _ok("ha pasado un mes", _fila(filas(recuerda("3 de junio de 1950 - 3 de junio de 2025", D(2025, 7, 3)), D(2025, 7, 3)), "Aniversario de su partida")["nota"], "Ha pasado un mes.")
    _ok("vivió un año", _fila(filas(recuerda("3 de junio de 1950 - 3 de junio de 1951", D(2026, 1, 1)), D(2026, 1, 1)), "Su vida")["detalle"], "Vivió un año")
    _ok("tenía un año", frases(recuerda("3 de junio de 1950 - 3 de junio de 1951", D(2026, 6, 3)), nombre, {})["extra"], "Tenía un año. Nació también un 3 de junio, en 1950.")
    # A medias: lo que se sabe, sin inventar lo demás
    d = recuerda("Nació el 12 de marzo de 1948 · Falleció en 2023", D(2026, 6, 1))
    _ok("a medias", filas(d, D(2026, 6, 1)), [
        {"icono": "fa-sun", "titulo": "Su cumpleaños", "fecha": "12 de marzo", "detalle": "En 284 días cumpliría 79 años", "nota": ""},
        {"icono": "fa-dove", "titulo": "Su partida", "fecha": "2023", "detalle": "En 2026 se cumplen 3 años de su partida", "nota": ""}])
    d = recuerda("Nació un 12 de marzo · Falleció el 3 de junio de 2023", D(2027, 3, 12))
    _ok("cumpleaños sin año", frases(d, nombre, {}), {"etiqueta": "Un día como hoy", "titulo": "El día en que nació", "linea": "Un día como hoy nació Rosalba Díaz.",
                                                     "extra": "", "mensaje": "Hoy recordamos con cariño el día en que nació.", "gestos": ["flor", "recuerdo"]})
    _ok("cumpleaños sin año, filas", [(x["titulo"], x["fecha"], x["detalle"]) for x in filas(d, D(2027, 3, 12))],
        [("Su cumpleaños", "12 de marzo", ""), ("Aniversario de su partida", "3 de junio", "En 83 días se cumplen 4 años")])
    d = recuerda("septiembre de 1951 – 9 de setiembre de 2024", D(2026, 9, 9))
    _ok("mes y año, el día de la partida", [(x["titulo"], x["fecha"], x["detalle"]) for x in filas(d, D(2026, 9, 9))],
        [("Su nacimiento", "septiembre de 1951", "En 2026 cumpliría 75 años"), ("Aniversario de su partida", "9 de septiembre", "Hoy se cumplen 2 años")])
    _ok("mes y año, la experiencia", (frases(d, nombre, {})["titulo"], frases(d, nombre, {})["extra"]), ("2 años de su partida", ""))
    _ok("la etiqueta", (cm.ETIQUETA, cm.FRASE_ANIVERSARIO, cm.FRASE_CUMPLEANOS),
        ("Un día como hoy", "Hoy recordamos su vida contigo.", "Hoy recordamos con cariño el día en que nació."))
    # Sin nada que recordar
    _ok("sin fechas", (frases(None, nombre, {}), filas(None, D(2026, 6, 3))), (None, []))
    _ok("el día que falleció", (frases(recuerda("3 de junio de 1950 - 5 de junio de 2026", D(2026, 6, 5)), nombre, {}),
                                _fila(filas(recuerda("3 de junio de 1950 - 5 de junio de 2026", D(2026, 6, 5)), D(2026, 6, 5)), "Aniversario de su partida")["nota"]), (None, ""))
    assert _cuenta[0] - desde >= 48, _cuenta[0] - desde
    print(f"           {_cuenta[0] - desde} textos", end="")


def prueba_1_el_aviso_a_la_familia():
    """1. La línea para quien puede cambiar el homenaje (5.4): sin fechas, no se leen, a medias; nada con una del futuro o completas."""
    hoy = D(2026, 6, 1)
    _ok("vacío", aviso("", hoy), "Si nos cuentas sus fechas, las recordaremos contigo todos los años.")
    _ok("espacios", aviso("   ", hoy), "Si nos cuentas sus fechas, las recordaremos contigo todos los años.")
    _ok("no se lee", aviso("Q.E.P.D.", hoy), "No pudimos leer estas fechas. Si las escribes con día, mes y año, las recordaremos contigo todos los años.")
    _ok("una sola de antes", aviso("25 de diciembre de 2011", hoy), "No pudimos leer estas fechas. Si las escribes con día, mes y año, las recordaremos contigo todos los años.")
    _ok("una sola de familia", aviso("25 de diciembre de 2011", hoy, True), "")
    _ok("a medias", aviso("Nació el 12 de marzo de 1948 · Falleció en 2023", hoy), "Si nos cuentas el día y el mes, lo recordaremos contigo todos los años.")
    _ok("solo años", aviso("1954 al 2020", hoy), "Si nos cuentas el día y el mes, lo recordaremos contigo todos los años.")
    _ok("del futuro", aviso("1950 - 2030", hoy), "")
    _ok("completas", aviso(EJEMPLO, hoy), "")


# ==========================================
# 2. MEDIANOCHE DE COLOMBIA
# ==========================================
EN_OTRA_HORA = """
import datetime, json, time, main
time.tzset()        # base ya puso TZ en el entorno; así el proceso de verdad queda en esa hora
c = base.cliente()
def reloj(*utc):
    return lambda: datetime.datetime(*utc, tzinfo=datetime.timezone.utc).astimezone(main.ZONA_COLOMBIA)
vistos = []
for utc in ((2026, 12, 25, 4, 59, 59), (2026, 12, 25, 5, 0, 0)):
    with base.cambia(main, ahora_colombia=reloj(*utc)):
        r = c.get("/perfil/%s")
        vistos.append((r.status_code, r.context["conmemora"]["hoy_fecha"], r.context["conmemora"]["hoy"], r.context["efemeride"] is None))
print("SALIDA", json.dumps([time.tzname[0], time.timezone, vistos]))
"""


def prueba_2_medianoche_de_colombia():
    """2. A las 23:59:59 del 24 no hay aniversario y a las 00:00:00 del 25 sí, con el proceso en UTC y en Tokio."""
    main = base.sitio()
    h = siembra("publicado", fechas=EJEMPLO)
    c = extrano()
    with _en_colombia(main, 2026, 12, 24, 23, 59, 59):
        r = c.get(f"/perfil/{h.identificador}")
        _ok("víspera", (r.context["conmemora"]["hoy_fecha"], r.context["conmemora"]["hoy"], r.context["efemeride"] is None), ("2026-12-24", None, False))
    with _en_colombia(main, 2026, 12, 25, 0, 0, 0):
        r = c.get(f"/perfil/{h.identificador}")
        _ok("medianoche", (r.context["conmemora"]["hoy_fecha"], r.context["conmemora"]["hoy"], r.context["efemeride"]), ("2026-12-25", "aniversario", None))
        _ok("frases", r.context["conmemora"]["frases"]["titulo"], "15 años de su partida")
    for zona, desfase in (("UTC", 0), ("Asia/Tokyo", -9 * 3600)):
        hecho = base.en_otro_proceso(EN_OTRA_HORA % h.identificador, TZ=zona)
        assert "SALIDA" in hecho.stdout, hecho.stdout[-1500:] + hecho.stderr[-2500:]
        nombre, segundos, vistos = json.loads(hecho.stdout.rpartition("SALIDA ")[2].splitlines()[0])
        assert segundos == desfase, (zona, nombre, segundos)           # el proceso sí quedó en esa hora
        _ok(("en", zona), vistos, [[200, "2026-12-24", None, False], [200, "2026-12-25", "aniversario", True]])


FIJO = """
import main
c = base.cliente()
r = c.get("/perfil/%s")
print("SALIDA", repr(main._HOY_FIJO), main.dia_de_hoy().isoformat(), r.context["conmemora"]["hoy_fecha"], r.context["conmemora"]["hoy"])
"""


def prueba_2_el_hoy_de_prueba_no_se_fija_en_produccion():
    """2. HOY_DE_PRUEBA solo cuenta con ALLOW_INSECURE_DEV_AUTH=true; con false el día es el de verdad."""
    main = base.sitio()
    assert main._HOY_FIJO is None and main.dia_de_hoy() == main.ahora_colombia().date()
    h = siembra("publicado", fechas=EJEMPLO)
    hoy = main.ahora_colombia().date().isoformat()
    sin = base.en_otro_proceso(FIJO % h.identificador, ALLOW_INSECURE_DEV_AUTH="false", HOY_DE_PRUEBA="2026-12-25",
                               SECRET_KEY="prueba", ADMIN_PASSWORD_HASH="x" * 64)
    assert "SALIDA" in sin.stdout, sin.stdout[-800:] + sin.stderr[-2500:]
    _ok("en producción no se fija", sin.stdout.rpartition("SALIDA ")[2].split()[:3], ["None", hoy, hoy])
    con = base.en_otro_proceso(FIJO % h.identificador, ALLOW_INSECURE_DEV_AUTH="true", HOY_DE_PRUEBA="2026-12-25")
    assert "SALIDA" in con.stdout, con.stdout[-800:] + con.stderr[-2500:]
    _ok("en pruebas sí", con.stdout.rpartition("SALIDA ")[2].split(), ["datetime.date(2026,", "12,", "25)", "2026-12-25", "2026-12-25", "aniversario"])
    assert "ATENCION: el dia de hoy esta fijado en 2026-12-25" in con.stdout
    _ok("pagos y visitas siguen con la hora de verdad", "ahora_colombia" in main.dia_de_hoy.__code__.co_names, True)


# ==========================================
# 5. PERMISOS: los diez estados y los cuatro papeles (la tabla de prueba_guardia)
# ==========================================
def prueba_5_los_tres_campos_con_cada_papel():
    """5. PATCH de los tres campos da, en cada estado y papel, lo mismo que «fechas»; y lo que se guarda, se guarda."""
    main = base.sitio()
    vistas = 0
    with base.anota_avisos():
        for estado in ESTADOS:
            for papel, abre in p.PAPELES.items():
                h = _en_estado(estado)
                c, valores = abre(h), p.numeros(h)
                codigo, texto = _esperado(estado, papel, *PATCH)
                limpia_frenos()
                r = p.pide(c, *PATCH, valores, json=dict(TRES))
                _ok((estado, papel, "tres campos"), r.status_code, codigo)
                if texto:
                    _ok((estado, papel, "texto"), r.json(), {"detail": texto})
                limpia_frenos()
                r2 = p.pide(c, *PATCH, valores, json={"fechas": "1948 - 2023"})
                _ok((estado, papel, "igual que fechas"), r2.status_code, r.status_code)
                fila = base.fila(h.id)
                if r.status_code == 200:
                    _ok((estado, papel, "guardado"), (fila.mensaje_aniversario, fila.mensaje_cumpleanos, fila.conmemoraciones), ("Hoy te recordamos.", "Feliz día, abuela.", 0))
                elif fila is not None:
                    _ok((estado, papel, "sin tocar"), (fila.mensaje_aniversario or "", fila.mensaje_cumpleanos or "", fila.conmemoraciones), ("", "", 1))
                vistas += 1
    assert vistas == 40, vistas
    # En pausa la familia sí puede cambiar uno (prueba_anual.prueba_en_pausa_adentro_no_cambia_nada), y el panel también
    h = _en_estado("en_pausa")
    dice(con_llave(h).patch(f"/api/homenajes/{h.identificador}", json={"conmemoraciones": True, "mensaje_cumpleanos": ""}), 200)
    _ok("en pausa", (base.fila(h.id).conmemoraciones, base.fila(h.id).mensaje_cumpleanos), (1, ""))
    # Lo que se rechaza, con la frase del contrato
    h = siembra("publicado", **CON_CLAVE)
    c = con_clave(h)
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"mensaje_aniversario": "a" * 201}), 400, "Sobra 1 letra.")
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"mensaje_cumpleanos": "a" * 205}), 400, "Sobran 5 letras.")
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"conmemoraciones": "si"}), 400, p.GENERAL)
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"conmemoraciones": None}), 400, p.GENERAL)
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"mensaje_aniversario": "a" * 200}), 200)
    dice(c.patch(f"/api/homenajes/{h.identificador}", json={"mensaje_aniversario": " Te ​extrañamos\n mucho "}), 200)
    _ok("una línea limpia", base.fila(h.id).mensaje_aniversario, "Te extrañamos mucho")
    suyo = dice(c.get(f"/api/homenajes/{h.identificador}"), 200)
    _ok("lo lee la familia", {k: suyo[k] for k in ("mensaje_aniversario", "mensaje_cumpleanos", "conmemoraciones")},
        {"mensaje_aniversario": "Te extrañamos mucho", "mensaje_cumpleanos": "", "conmemoraciones": True})
    # Un homenaje de antes, con la clave de siempre
    a = siembra("publicado", familia=False, pin_familia="clavel1948", pin_hash="")
    c = base.cliente(headers={"X-Family-Pin": "clavel1948"})
    dice(c.patch(f"/api/homenajes/{a.identificador}", json=dict(TRES)), 200)
    _ok("de antes", (base.fila(a.id).mensaje_aniversario, base.fila(a.id).conmemoraciones), ("Hoy te recordamos.", 0))
    dice(extrano().patch(f"/api/homenajes/{a.identificador}", json=dict(TRES)), 403, "PIN familiar requerido o incorrecto")
    print(f"           {vistas} casillas", end="")


def _mira(c, h):
    r = c.get(f"/perfil/{h.identificador}")
    if r.status_code != 200:
        return r.status_code
    k = r.context["conmemora"]
    return (k["activa"], k["hoy"], k["frases"] is not None, len(k["filas"]), r.context["efemeride"] is None, k["velas_caben"], k["aviso_familia"])


def prueba_5_quien_ve_el_aniversario():
    """5. El día del aniversario: la visita lo ve solo en publicado y en los de antes; la familia en todos los que puede abrir."""
    main = base.sitio()
    vistas = 0
    with _en_colombia(main, 2026, 6, 3, 10, 0, 0), base.anota_avisos():          # siembra: 3 de junio de 2023
        for estado in ESTADOS:
            for papel, abre in p.PAPELES.items():
                h = _en_estado(estado)
                codigo, _ = _esperado(estado, papel, "GET", "/perfil/{identificador}")
                visto = _mira(abre(h), h)
                vistas += 1
                if codigo == 404:
                    _ok((estado, papel), visto, 404)
                    continue
                caben = estado in ("publicado", "antes")       # en los retirados, también los de antes, toda escritura da 403
                _ok((estado, papel), visto[:6], (True, "aniversario", True, 3, True, caben))
                _ok((estado, papel, "aviso"), visto[6], "")       # las fechas de siembra están completas: nada que pedir
        # Apagada por la familia: la visita no ve ni el día ni la sección y sí la efeméride; la familia ve las filas
        h = siembra("publicado", conmemoraciones=0, **CON_CLAVE)
        _ok("apagada, visita", _mira(extrano(), h), (False, None, False, 3, False, True, ""))
        _ok("apagada, familia", _mira(con_clave(h), h), (False, None, False, 3, False, True, ""))
        # Sin fechas que se entiendan: nada hoy, ninguna fila, y a la familia se le dice
        h = siembra("publicado", fechas="Q.E.P.D.", **CON_CLAVE)
        _ok("raras, visita", _mira(extrano(), h), (True, None, False, 0, False, True, ""))
        _ok("raras, familia", _mira(con_clave(h), h)[6], "No pudimos leer estas fechas. Si las escribes con día, mes y año, las recordaremos contigo todos los años.")
        h = siembra("publicado", fechas="", **CON_CLAVE)
        _ok("vacías, familia", _mira(con_llave(h), h)[6], "Si nos cuentas sus fechas, las recordaremos contigo todos los años.")
        h = siembra("publicado", fechas="Nació el 12 de marzo de 1948 · Falleció en 2023", **CON_CLAVE)
        _ok("a medias, panel", _mira(en_el_panel(), h), (True, None, False, 2, False, True, "Si nos cuentas el día y el mes, lo recordaremos contigo todos los años."))
        # Un borrador sin publicar: la familia lo ve, los gestos van apagados
        h = siembra("borrador", **CON_CLAVE)
        _ok("borrador, llave", _mira(con_llave(h), h), (True, "aniversario", True, 3, True, False, ""))
    # Otro día cualquiera: la efeméride de los momentos sigue como siempre
    h = siembra("publicado")
    with _en_colombia(main, 2026, 6, 4, 10, 0, 0):
        _ok("otro día", _mira(extrano(), h), (True, None, False, 3, False, True, ""))
    # El cumpleaños, con el ejemplo del encargo: para el informe
    h = siembra("publicado", fechas=EJEMPLO)
    with _en_colombia(main, 2027, 4, 25, 10, 0, 0):
        r = extrano().get(f"/perfil/{h.identificador}")
        k = r.context["conmemora"]
        _ok("cumpleaños", (k["hoy"], k["frases"]["titulo"], k["frases"]["gestos"], r.context["efemeride"]), ("cumpleanos", "Hoy cumpliría 87 años.", ["flor", "recuerdo"], None))
    with _en_colombia(main, 2026, 12, 25, 10, 0, 0):
        r = extrano().get(f"/perfil/{h.identificador}")
        print("\n           ejemplo:", json.dumps({k: r.context["conmemora"][k] for k in ("hoy_fecha", "hoy", "frases", "filas")}, ensure_ascii=False), end="")
    print(f"\n           {vistas} casillas", end="")


def prueba_5_un_cero_en_lo_escrito_no_tumba_la_pagina():
    """5. Un mes o un día en cero («12/00/1950») no se lee: la página abre en 200 sin sección y a la familia se le dice; y si leer fallara, igual."""
    main = base.sitio()
    sin_efemeride = lambda visto: visto[:4] + visto[5:]      # la efeméride de los momentos no es lo que se mira aquí
    with base.anota_avisos(), _en_colombia(main, 2026, 6, 1, 10, 0, 0):
        h = siembra("publicado", **CON_CLAVE)
        c = con_clave(h)
        for raro in ("12/00/1950 - 2020", "1950-00-12 al 2020", "0 de mayo de 1950 - 2020"):
            dice(c.patch(f"/api/homenajes/{h.identificador}", json={"fechas": raro}), 200)
            _ok((raro, "visita"), sin_efemeride(_mira(extrano(), h)), (True, None, False, 0, True, ""))
            _ok((raro, "familia"), sin_efemeride(_mira(c, h)), (True, None, False, 0, True, cm.AVISOS["no_se_leen"]))
            _ok((raro, "sin sección ni bloque"), (SECCION in _pagina(extrano(), h), HOY in _pagina(c, h), 'id="btnCompletarFechas"' in _seccion(_pagina(c, h))), (False, False, True))
        # Uno de antes, por /editar_perfil con la clave de siempre
        a = siembra("publicado", familia=False, pin_familia="clavel1948", pin_hash="")
        ca = base.cliente(headers={"X-Family-Pin": "clavel1948"})
        dice(ca.put(f"/editar_perfil/{a.identificador}", json={"identificador": a.identificador, "nombre": "Pedro Pérez", "fechas": "12-0-1950 - 2020",
                                                               "en_memoria_de": "", "cancion_favorita": "", "biografia": ""}), 200)
        _ok("de antes, visita", sin_efemeride(_mira(extrano(), a)), (True, None, False, 0, True, ""))
        _ok("de antes, con la clave", _mira(ca, a)[6], cm.AVISOS["no_se_leen"])
        # La red de seguridad de main._conmemora: si leer fallara por lo que fuera, la página queda como hoy
        h = siembra("publicado", **CON_CLAVE)

        def se_cae(*a, **k):
            raise ValueError("de mentira")
        with base.cambia(cm, recuerda=se_cae):
            _ok("si leer falla, visita", sin_efemeride(_mira(extrano(), h)), (True, None, False, 0, True, ""))
            _ok("si leer falla, familia", _mira(con_clave(h), h)[6], cm.AVISOS["no_se_leen"])
        _ok("y sin la falla vuelve todo", _mira(extrano(), h)[3], 3)


# ==========================================
# 6. LA FLOR Y LA VELA CON SEÑAL MALA
# ==========================================
def _mensajes(h):
    import database
    with database.SessionLocal() as db:
        return [(m.texto, m.flor, m.autor) for m in db.query(database.MensajeRecuerdo).filter_by(perfil_id=h.id).order_by(database.MensajeRecuerdo.id)]


def prueba_6_flor_y_vela_con_senal_mala():
    """6. La misma `una` dos veces deja una flor y suma una vela; distinta, dos; mal formada se ignora; sin texto y sin flor, 400."""
    h = siembra("publicado", con_todo=False)
    c = extrano()
    una = "a1b2c3d4e5f60718"
    for _ in range(2):
        dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "", "texto": "", "flor": True, "una": una}), 200)
    _ok("una flor", _mensajes(h), [("", 1, "")])
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "", "texto": "", "flor": True, "una": "f60718a1b2c3d4e5"}), 200)
    _ok("otra señal, otra flor", len(_mensajes(h)), 2)
    for mala in ("abc", "A1B2C3D4E5F60718", "x" * 33, ""):
        dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Luis", "texto": "Con cariño.", "flor": False, "una": mala}), 200)
    _ok("señal mal formada no frena", len(_mensajes(h)), 6)
    _ok("el recuerdo con texto", _mensajes(h)[-1], ("Con cariño.", 0, "Luis"))
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Luis", "texto": "   "}), 400, "Escribe un mensaje, aunque sea corto.")
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "", "texto": ""}), 400, "Escribe un mensaje, aunque sea corto.")
    for invisible in ("\u200b ", "\u200b\u200b", " \u200d\ufeff "):      # lo que se cuela al pegar desde el celular
        dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "", "texto": invisible}), 400, "Escribe un mensaje, aunque sea corto.")
    _ok("ninguna tarjeta con comillas vacías", len(_mensajes(h)), 6)
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Ana", "texto": "Una flor con palabras.", "flor": True}), 200)
    _ok("flor con texto", _mensajes(h)[-1], ("Una flor con palabras.", 1, "Ana"))
    _ok("sin flor ni una, como siempre", dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Luis", "texto": "Hola"}), 200), {"mensaje": "Recuerdo guardado"})
    # La vela
    velas = dice(c.post(f"/api/encender_vela/{h.identificador}"), 200)["velas"]
    _ok("vela sin cuerpo, como siempre", velas, 1)
    for _ in range(2):
        r = dice(c.post(f"/api/encender_vela/{h.identificador}", json={"una": "vela0001abcd"}), 200)
    _ok("una vela por señal", (r, base.fila(h.id).velas), ({"velas": 2}, 2))
    dice(c.post(f"/api/encender_vela/{h.identificador}", json={"una": "vela0002abcd"}), 200)
    dice(c.post(f"/api/encender_vela/{h.identificador}", json={"una": "NO"}), 200)
    _ok("otra señal y una mala suman", base.fila(h.id).velas, 4)
    # La flor sale en la página y la familia la quita como un recuerdo
    r = c.get(f"/perfil/{h.identificador}")
    flores = [m for m in r.context["mensajes"] if m["flor"]]
    _ok("flores en la página", (len(flores), sorted((m["texto"], m["autor"]) for m in flores)), (3, [("", ""), ("", ""), ("Una flor con palabras.", "Ana")]))
    _ok("los demás sin flor", all(not m["flor"] for m in r.context["mensajes"] if m["texto"] in ("Con cariño.", "Hola")), True)
    dice(en_el_panel().delete(f"/eliminar_mensaje/{flores[0]['id']}"), 200)
    _ok("se quita", len([m for m in _mensajes(h) if m[1]]), 2)
    # El aviso a la familia dice «flor»
    import notificaciones
    _ok("etiqueta", notificaciones.ETIQUETAS["flor"], ("una flor", "Dejaron una flor para"))


# ==========================================
# 4. LOS DE ANTES QUEDAN IGUAL
# ==========================================
EN_LA_BASE_DE_ANTES = """
import main, database
from sqlalchemy import text
with database.engine.connect() as conn:
    filas = conn.execute(text("SELECT identificador, conmemoraciones, mensaje_aniversario, mensaje_cumpleanos FROM perfiles ORDER BY id")).fetchall()
    flores = conn.execute(text("SELECT count(*), coalesce(sum(flor), 0) FROM mensajes_recuerdo")).fetchone()
c = base.cliente()
paginas = []
for identificador, *resto in filas:
    r = c.get("/perfil/" + identificador)
    k = r.context["conmemora"] if r.status_code == 200 else None
    paginas.append([identificador, r.status_code, list(resto), k and k["activa"], k and len(k["filas"]), k and k["hoy"]])
import json; print("SALIDA", json.dumps([list(flores), paginas]))
"""


def prueba_4_los_de_antes_quedan_igual():
    """4. Una base de antes de hoy se migra sola: la sección queda encendida, sin mensajes, ninguna flor, y cada homenaje abre."""
    if EN_POSTGRES:
        raise base.Omitida("la base de antes es un archivo SQLite")
    if not os.path.exists(ANTES_DB):
        raise base.Omitida("falta S/rev_rep_fam.antes_formulario.db")
    copia = os.path.join(base.CARPETA, "de_antes.db")
    shutil.copy(ANTES_DB, copia)
    hecho = base.en_otro_proceso(EN_LA_BASE_DE_ANTES, DATABASE_URL="sqlite:///" + copia)
    assert "SALIDA" in hecho.stdout, hecho.stdout[-1500:] + hecho.stderr[-2500:]
    flores, paginas = json.loads(hecho.stdout.rpartition("SALIDA ")[2].splitlines()[0])
    assert len(paginas) >= 3 and flores[0] >= 1, (paginas, flores)
    _ok("ninguna flor en los recuerdos de antes", flores[1], 0)
    for identificador, codigo, valores, activa, cuantas, hoy in paginas:
        _ok((identificador, "columnas de fábrica"), valores, [1, "", ""])
        _ok((identificador, "abre"), (codigo, activa), (200, True))
        _ok((identificador, "sin día especial hoy"), hoy, None)
    print(f"           {len(paginas)} homenajes de antes", end="")


def prueba_4_lo_de_antes_por_las_rutas():
    """4. Un homenaje de antes contesta lo de siempre y, además, los tres campos de fábrica; la página trae `conmemora` y `flor`."""
    main = base.sitio()
    a = siembra("publicado", familia=False, pin_familia="clavel1948", pin_hash="")
    suyo = dice(base.cliente(headers={"X-Family-Pin": "clavel1948"}).get(f"/api/homenajes/{a.identificador}"), 200)
    _ok("de fábrica", (suyo["mensaje_aniversario"], suyo["mensaje_cumpleanos"], suyo["conmemoraciones"]), ("", "", True))
    r = extrano().get(f"/perfil/{a.identificador}")
    dice(r, 200)
    _ok("la página", (r.context["conmemora"]["activa"], r.context["conmemora"]["velas_caben"], r.context["mensajes"][0]["flor"]), (True, True, False))
    _ok("las claves de conmemora", sorted(r.context["conmemora"]),
        sorted(["activa", "hoy_fecha", "hay_fechas", "hoy", "tambien_cumple", "frases", "filas", "aviso_familia", "mensaje_aniversario", "mensaje_cumpleanos", "velas_caben"]))
    # Una fila escrita sin las columnas nuevas (como las de antes) se lee igual
    import database
    from sqlalchemy import text
    with database.engine.begin() as conn:
        conn.execute(text("INSERT INTO perfiles (identificador, nombre, fechas, creado_por, estado) VALUES ('viejo-sin-columnas', 'Pedro Pérez', '1948 - 2023', 'admin', 'publicado')"))
        viejo = conn.execute(text("SELECT id FROM perfiles WHERE identificador = 'viejo-sin-columnas'")).scalar_one()
        conn.execute(text(f"INSERT INTO mensajes_recuerdo (autor, texto, perfil_id) VALUES ('Luis', 'Te recordamos.', {viejo})"))
    r = extrano().get("/perfil/viejo-sin-columnas")
    dice(r, 200)
    _ok("fila vieja", (r.context["conmemora"]["activa"], [f["titulo"] for f in r.context["conmemora"]["filas"]], r.context["mensajes"][0]["flor"]),
        (True, ["Su nacimiento", "Su partida"], False))
    fila = base.fila(viejo)
    _ok("fila vieja en la base", (fila.conmemoraciones in (None, 1), fila.mensaje_aniversario or "", fila.mensaje_cumpleanos or ""), (True, "", ""))
    # El respaldo lleva las columnas nuevas y la flor, y se vuelve a cargar con ellas
    import respaldo
    import restaura
    dice(extrano().post(f"/dejar_mensaje/{a.identificador}", json={"autor": "", "texto": "", "flor": True}), 200)
    with database.SessionLocal() as db:
        copia = json.loads(json.dumps(respaldo.armar(db, main._datos_familiar), ensure_ascii=False))
    suyo = next(h for h in copia["perfiles"] if h["id"] == a.id)
    _ok("viajan", {k: suyo[k] for k in ("mensaje_aniversario", "mensaje_cumpleanos", "conmemoraciones")}, {"mensaje_aniversario": "", "mensaje_cumpleanos": "", "conmemoraciones": 1})
    _ok("la flor viaja", sorted(m["flor"] for m in suyo["mensajes"]), [False, True])
    destino = base.motor("sqlite:///" + os.path.join(base.CARPETA, "con_flor.db"))
    database.Base.metadata.create_all(destino)
    assert restaura.cargar(copia, destino) == copia["total_perfiles"]
    vuelta = base.vuelca(destino)
    destino.dispose()
    _ok("se restaura", sorted(m["flor"] for m in vuelta["mensajes_recuerdo"].values() if m["perfil_id"] == a.id), [0, 1])
    _ok("se restaura el homenaje", {k: vuelta["perfiles"][(a.id,)][k] for k in ("mensaje_aniversario", "mensaje_cumpleanos", "conmemoraciones")},
        {"mensaje_aniversario": "", "mensaje_cumpleanos": "", "conmemoraciones": 1})
    # Una copia de antes de hoy, sin flor, se carga igual
    for h in copia["perfiles"]:
        for m in h["mensajes"]:
            del m["flor"]
    destino = base.motor("sqlite:///" + os.path.join(base.CARPETA, "sin_flor.db"))
    database.Base.metadata.create_all(destino)
    assert restaura.cargar(copia, destino) == copia["total_perfiles"]
    _ok("copia de antes", {m["flor"] for m in base.vuelca(destino)["mensajes_recuerdo"].values()}, {0})
    destino.dispose()


# ==========================================
# 3. LA PÁGINA: lo que dibuja la plantilla (ESPEC_FECHAS.md 5.1 a 5.4)
# ==========================================
PLANTILLA = os.path.join(base.REPO, "templates", "perfil.html")
SECCION, HOY, VELO = 'id="fechasSection"', 'id="conmemoraHoy"', 'id="conmemoraVelo"'


def _pagina(cliente, h):
    r = cliente.get(f"/perfil/{h.identificador}")
    dice(r, 200)
    return r.text


def _trozo(texto, desde, hasta):
    """Lo que hay entre dos marcas, o '' si la primera no está."""
    if desde not in texto or hasta not in texto[texto.index(desde):]:
        return ""
    i = texto.index(desde)
    return texto[i:texto.index(hasta, i)]


def _seccion(texto):
    return _trozo(texto, '<div class="fechas-section', 'class="gallery-header')


def _filas(texto):
    seccion = _seccion(texto)
    return re.findall(r'<span class="fecha-titulo">([^<]*)</span>', seccion), re.findall(r'<i class="fas (fa-[a-z-]+)" aria-hidden="true"></i></div>\s*<div class="fecha-texto">', seccion)


def _hoy(texto):
    return _trozo(texto, '<div id="conmemoraHoy"', '<!-- EFEMÉRIDE')


def _velo(texto):
    return _trozo(texto, '<div id="conmemoraVelo"', '<div id="welcome-screen"') or _trozo(texto, '<div id="conmemoraVelo"', '<div class="container')


def _gestos(trozo):
    """(clase del gesto, si va como segundo, si va apagado), en el orden en que salen."""
    return [(m.group(1), "segundo" in m.group(2), "disabled" in m.group(3))
            for m in re.finditer(r'class="(?:btn-candle|btn-elegant) (conmemora-(?:vela|flor|recuerdo))([^"]*)"([^>]*)>', trozo)]


def prueba_3_la_seccion_completa_a_medias_rara_y_vacia():
    """3. La sección sale con sus filas e iconos; a medias y raras la familia ve el aviso con «Completar las fechas»; la visita no ve nada sin fechas."""
    main = base.sitio()
    desde = _cuenta[0]
    with _en_colombia(main, 2026, 6, 1, 10, 0, 0):
        # Completas (la siembra: 12 de marzo de 1948 - 3 de junio de 2023)
        h = siembra("publicado", **CON_CLAVE)
        t = _pagina(extrano(), h)
        _ok("completas, filas", _filas(t), (["Su cumpleaños", "Aniversario de su partida", "Su vida"], ["fa-sun", "fa-dove", "fa-heart"]))
        s = _seccion(t)
        _ok("completas, título", '<h2 class="section-title">Fechas para recordar</h2>' in s, True)
        _ok("completas, lo que dice", all(x in s for x in ("12 de marzo", "3 de junio", "1948 - 2011".replace("2011", "2023"), "Vivió 75 años", "En 2 días se cumplen 3 años", "Han pasado 2 años, 11 meses y 29 días.")), True)
        _ok("completas, visita sin controles", ('id="fechasEstado"' in s, 'btnFechasCambiar' in s, 'btnCompletarFechas' in s), (False, False, False))
        _ok("completas, va entre los momentos y la galería", t.index('id="timelineSection"') < t.index(SECCION) < t.index('class="gallery-header'), True)
        f = _pagina(con_clave(h), h)
        _ok("completas, familia", ("Las visitas ven estas fechas todos los años." in _seccion(f), 'id="btnFechasCambiar"' in _seccion(f), 'btnCompletarFechas' in _seccion(f)), (True, True, False))
        # A medias: dos filas, y a la familia se le pide el día y el mes
        h = siembra("publicado", fechas="Nació el 12 de marzo de 1948 · Falleció en 2023", **CON_CLAVE)
        t = _pagina(extrano(), h)
        _ok("a medias, filas", _filas(t)[0], ["Su cumpleaños", "Su partida"])
        _ok("a medias, la visita no ve el aviso", "Si nos cuentas el día y el mes" in t, False)
        s = _seccion(_pagina(con_clave(h), h))
        _ok("a medias, familia", ("Si nos cuentas el día y el mes, lo recordaremos contigo todos los años." in s, 'id="btnCompletarFechas"' in s, 'id="fechasEstado"' in s), (True, True, True))
        # Raras: nada para la visita; la familia ve el aviso y ninguna fila
        h = siembra("publicado", fechas="Q.E.P.D.", **CON_CLAVE)
        _ok("raras, visita", SECCION in _pagina(extrano(), h), False)
        s = _seccion(_pagina(con_clave(h), h))
        _ok("raras, familia", ("No pudimos leer estas fechas." in s, "fecha-fila" in s, 'id="fechasEstado"' in s, 'id="btnCompletarFechas"' in s), (True, False, False, True))
        # Sin fechas
        h = siembra("publicado", fechas="", **CON_CLAVE)
        _ok("sin fechas, visita", SECCION in _pagina(extrano(), h), False)
        _ok("sin fechas, familia", "Si nos cuentas sus fechas, las recordaremos contigo todos los años." in _seccion(_pagina(con_llave(h), h)), True)
        # Uno de antes, solo con años: dos filas y sin «Su vida»
        a = siembra("publicado", familia=False, fechas="1954 al 2020", pin_familia="clavel1948", pin_hash="")
        t = _pagina(extrano(), a)
        _ok("de antes, filas", _filas(t), (["Su nacimiento", "Su partida"], ["fa-sun", "fa-dove"]))
        _ok("de antes, lo que dice", ("En 2026 cumpliría 72 años" in t, "En 2026 se cumplen 6 años de su partida" in t, "Su vida" in _seccion(t)), (True, True, False))
        _ok("de antes, con la clave", 'id="btnFechasCambiar"' in _seccion(_pagina(base.cliente(headers={"X-Family-Pin": "clavel1948"}), a)), True)
    print(f"           {_cuenta[0] - desde} comprobaciones", end="")


def prueba_3_un_dia_normal_el_aniversario_y_el_cumpleanos():
    """3. Un día normal no hay bloque ni velo; el aniversario trae los dos con vela, flor y recuerdo; el cumpleaños con luz de mañana y sin vela."""
    main = base.sitio()
    h = siembra("publicado", fechas=EJEMPLO, nombre="Rosalba Díaz", **CON_CLAVE)     # el nombre del ejemplo de ESPEC 5.2
    with _en_colombia(main, 2026, 6, 1, 10, 0, 0):
        t = _pagina(extrano(), h)
        _ok("día normal", (HOY in t, VELO in t, SECCION in t, "window.Conmemora = " in t, t.count('class="efemeride-card" data-aos')), (False, False, True, True, 1))
    with _en_colombia(main, 2026, 12, 25, 10, 0, 0):
        t = _pagina(extrano(), h)
        hoy, velo = _hoy(t), _velo(t)
        _ok("aniversario, el bloque", ('data-hoy="aniversario"' in hoy, 'data-fecha="2026-12-25"' in hoy, 'class="fas fa-dove"' in hoy), (True, True, True))
        for texto in ("Un día como hoy", "15 años de su partida", "Un día como hoy, en 2011, partió Rosalba Díaz.", "Tenía 71 años.", "Hoy recordamos su vida contigo."):
            _ok(("aniversario dice", texto), (texto in hoy, texto in velo), (True, True))
        _ok("aniversario, gestos del bloque", _gestos(hoy), [("conmemora-vela", False, False), ("conmemora-flor", True, False), ("conmemora-recuerdo", True, False)])
        _ok("aniversario, gestos del velo", _gestos(velo), _gestos(hoy))
        _ok("aniversario, el velo", ('role="dialog"' in velo, 'aria-modal="true"' in velo, 'aria-labelledby="conmemoraTitulo"' in velo, 'id="conmemoraTitulo"' in velo,
                                    'id="btnConmemoraEntrar"' in velo, "Entrar al homenaje" in velo, "de-cumpleanos" in velo, 'class="profile-pic conmemora-retrato"' in velo), (True, True, True, True, True, True, False, True))
        _ok("aniversario, volver a verlo escondido sin JavaScript", 'id="btnConmemoraVolver" hidden' in hoy, True)
        _ok("aniversario, la efeméride de los momentos se calla", t.count('class="efemeride-card" data-aos'), 0)
        _ok("aniversario, el velo va fuera del contenedor", t.index(VELO) < t.index('<div class="container'), True)
    with _en_colombia(main, 2027, 4, 25, 10, 0, 0):
        t = _pagina(extrano(), h)
        hoy, velo = _hoy(t), _velo(t)
        _ok("cumpleaños, el bloque", ('data-hoy="cumpleanos"' in hoy, 'class="fas fa-sun"' in hoy, "Hoy cumpliría 87 años." in hoy, "Hoy recordamos con cariño el día en que nació." in velo), (True, True, True, True))
        _ok("cumpleaños, sin vela y la flor primero", _gestos(velo), [("conmemora-flor", False, False), ("conmemora-recuerdo", True, False)])
        _ok("cumpleaños, luz de mañana", "conmemora-velo de-cumpleanos" in velo, True)


def prueba_3_apagada_por_la_familia_no_sale_nada():
    """3. Con la sección apagada, la visita no ve sección, bloque ni velo; la familia ve las filas, «Apagada» y nada de hoy."""
    main = base.sitio()
    h = siembra("publicado", conmemoraciones=0, **CON_CLAVE)
    with _en_colombia(main, 2026, 6, 3, 10, 0, 0):          # el aniversario de la siembra
        t = _pagina(extrano(), h)
        _ok("apagada, visita", (SECCION in t, HOY in t, VELO in t, t.count('class="efemeride-card" data-aos')), (False, False, False, 1))
        f = _pagina(con_clave(h), h)
        s = _seccion(f)
        _ok("apagada, familia", ('class="fechas-section admin-only"' in s, "Apagada: las visitas no ven estas fechas." in s, _filas(f)[0], HOY in f, VELO in f),
            (True, True, ["Su cumpleaños", "Aniversario de su partida", "Su vida"], False, False))
        _ok("apagada, lo que arranca la ventana", "puesto = { conmemoraciones: false," in f, True)


def prueba_3_visitante_y_familia():
    """3. La visita no recibe controles ni código de la familia; la familia sí, con sus mensajes; sin publicar, los gestos van apagados."""
    main = base.sitio()
    h = siembra("publicado", fechas=EJEMPLO, mensaje_aniversario="Te seguimos queriendo.", mensaje_cumpleanos="Feliz día, abuela.", **CON_CLAVE)
    with _en_colombia(main, 2026, 12, 25, 10, 0, 0):
        t = _pagina(extrano(), h)
        _ok("visita", ('id="fechasEstado"' in t, "F.parte('fechas_recordar'" in t, "Hoy recordamos su vida contigo." in t, t.count('<p class="conmemora-mensaje">Te seguimos queriendo.</p>')), (False, False, False, 2))
        f = _pagina(con_clave(h), h)
        _ok("familia", ("F.parte('fechas_recordar'" in f, 'id="btnFechasCambiar"' in f, "Las visitas ven estas fechas todos los años." in f,
                        'puesto = { conmemoraciones: true, mensaje_aniversario: "Te seguimos queriendo.", mensaje_cumpleanos: "Feliz d\\u00eda, abuela." }' in f), (True, True, True, True))
        _ok("las frases de fábrica de la ventana son las del servidor", (f"aniversario: '{cm.FRASE_ANIVERSARIO}'" in f, f"cumpleanos: '{cm.FRASE_CUMPLEANOS}'" in f), (True, True))
        _ok("el trazo de la fila", "fechas: 'M4 6.500h16v13H4z" in f, True)
        # Un borrador: la familia lo ve, con los gestos apagados; publicado, encendidos
        b = siembra("borrador", fechas=EJEMPLO, **CON_CLAVE)
        hoy = _hoy(_pagina(con_llave(b), b))
        _ok("borrador, gestos apagados", [apagado for _, _, apagado in _gestos(hoy)], [True, True, True])
        _ok("publicado, gestos encendidos", [apagado for _, _, apagado in _gestos(_hoy(f))], [False, False, False])


def prueba_3_recuerdos_con_flor():
    """3. Una flor sin palabras dice «Dejó una flor.» y «— Alguien»; con palabras y nombre, los suyos; un recuerdo vacío de antes sigue igual."""
    main = base.sitio()
    h = siembra("publicado", con_todo=False)
    c = extrano()
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "", "texto": "", "flor": True}), 200)
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Ana", "texto": "Con cariño.", "flor": True}), 200)
    dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Luis", "texto": "Te recordamos."}), 200)
    import database
    with database.SessionLocal() as db:
        db.add(database.MensajeRecuerdo(autor="", texto="", perfil_id=h.id))      # uno de antes, vacío y sin flor
        db.commit()
    t = _pagina(c, h)
    tarjetas = re.findall(r'<div class="message-card([^"]*)">(.*?)<div class="message-footer">', t, re.S)
    limpio = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()
    _ok("cuatro recuerdos", [(clase, limpio(cuerpo)) for clase, cuerpo in tarjetas],
        [("", "“”"), ("", "“Te recordamos.” — Luis"), (" con-flor", "“Con cariño.” — Ana"), (" con-flor", "Dejó una flor. — Alguien")])
    _ok("la flor lleva su icono", t.count('<div class="message-text"><i class="fas fa-spa" aria-hidden="true"></i>'), 2)
    _ok("un mensaje sin flor no lleva icono", 'class="message-text">“Te recordamos.”' in t, True)
    _ok("la página sabe contar flores", "if (c.classList.contains('con-flor') !== !!m.flor) return false;" in t, True)


def prueba_3_la_plantilla_trae_lo_nuevo():
    """3. templates/perfil.html es la que arma la cadena: trae la sección, el bloque, el velo, la vela de cada aniversario y la parte de la familia."""
    with open(PLANTILLA, encoding="utf-8") as f:
        t = f.read()
    for marca in ('id="fechasSection"', 'id="conmemoraHoy"', 'id="conmemoraVelo"', "window.Conmemora = (function () {", "F.parte('fechas_recordar'",
                  "function yaEncendida(v)", "localStorage.setItem('vela_' + ID_PERFIL, marcaDeVela());", "window.unaSolaVez = async (autor, texto, manda, flor) =>",
                  ".conmemora-velo { position: fixed;", "@media (prefers-reduced-motion: reduce) {\n            .conmemora-retrato, .conmemora-velo.abierto { opacity: 1; }",
                  "transition: opacity 2s ease-in-out;", "No se pudo dejar la flor. Revisa tu conexión e inténtalo de nuevo.", "Tu flor quedó puesta."):
        _ok(("la plantilla trae", marca), marca in t, True)
    _ok("sin fiesta", any(x in t.lower() for x in ("confeti", "confetti", "globo", "torta")), False)
    _ok("las frases de fábrica", (cm.FRASE_ANIVERSARIO in t, cm.FRASE_CUMPLEANOS in t), (True, True))


def prueba_todo_lo_anterior_en_postgres():
    """Este mismo archivo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_fechas")
