"""El paso del tiempo en un homenaje: lee sus fechas y dice qué se recuerda hoy.

Todo se calcula al abrir la página, con el día de Colombia que le pasan. No guarda
nada ni corre nada por detrás: por eso sirve igual para los homenajes de antes y un
aniversario no puede salir dos veces.

La regla de la casa es no inventar: si un texto no se entiende completo, no se lee; y
si falta el día o el mes, no hay día especial.
"""
import calendar
import datetime
import re
import unicodedata

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
_NUM = {m: i for i, m in enumerate(MESES, 1)}
_NUM["setiembre"] = 9
_NUM.update({m[:3]: i for m, i in list(_NUM.items())})
_NUM["sept"] = 9

_M = "(" + "|".join(sorted(_NUM, key=len, reverse=True)) + r")\.?"
_A = r"((?:18|19|20)\d{2})"
_D = r"(\d{1,2}|primero)(?:°|º|ro|er)?"
_DE = r"(?:\s+de\s+|\s+del\s+(?:ano\s+)?|\s*,\s*|\s+|-|/)"

# De la más completa a la más corta: la primera que calza en cada punto del texto gana.
_FORMAS = [
    (re.compile(rf"\b{_A}-(\d{{1,2}})-(\d{{1,2}})\b"), ("a", "m", "d")),
    (re.compile(rf"\b(\d{{1,2}})\s*([/.-])\s*(\d{{1,2}})\s*\2\s*{_A}\b"), ("d", None, "m", "a")),
    (re.compile(rf"\b{_D}{_DE}{_M}{_DE}{_A}\b"), ("d", "m", "a")),
    (re.compile(rf"\b{_M}\s+{_D}{_DE}{_A}\b"), ("m", "d", "a")),
    (re.compile(rf"\b{_M}{_DE}{_A}\b"), ("m", "a")),
    (re.compile(rf"\b{_D}\s+de\s+{_M}(?!\w)"), ("d", "m")),
    (re.compile(rf"\b{_A}\b"), ("a",)),
    (re.compile(r"\b(" + "|".join(m for m in _NUM if len(m) > 4 or m == "mayo") + r")\b"), ("m",)),
]
_NACIO = re.compile(r"\b(nacio|nacimiento|nace)\b|\*")
_FALLECIO = re.compile(r"\b(fallecio|fallecimiento|murio|muerte|partio|partida|fallece|descanso)\b|†|✝|\+")


def _llano(texto):
    """Minúsculas y sin tildes, con las rayas como guion y sin espacios de sobra."""
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub("[–—−]", "-", t)).strip()


def _limite(anio, mes):
    return calendar.monthrange(anio or 2000, mes)[1]


def _arma(nombres, grupos):
    p = {n: g for n, g in zip(nombres, grupos) if n}
    mes = p.get("m")
    mes = (_NUM[mes] if mes in _NUM else int(mes)) if mes else None
    dia = p.get("d")
    dia = (1 if dia == "primero" else int(dia)) if dia else None
    anio = int(p["a"]) if p.get("a") else None
    # Se compara con None y no con «si hay número»: un 0 escrito («12/00/1950») no es un mes
    # desconocido, es algo que no se entiende, y a calendar lo tumba.
    if mes is not None and not 1 <= mes <= 12:
        return None
    if dia is not None and not 1 <= dia <= _limite(anio, mes):
        return None
    return (anio, mes, dia)


def _busca(texto):
    """Las fechas del texto, en orden, y lo que sobró. Un número suelto es algo sin entender."""
    halladas = []
    for patron, nombres in _FORMAS:
        def toma(m):
            halladas.append((m.start(), _arma(nombres, m.groups())))
            return " " * len(m.group(0))
        texto = patron.sub(toma, texto)
    halladas.sort()
    fechas = [f for _, f in halladas]
    if any(f is None for f in fechas) or re.search(r"\d", texto):
        return None
    return fechas


def lee(texto, una_vale_por_dos=False):
    """(nacio, fallecio): cada una (año, mes, día), con None en lo que no se sabe.

    `una_vale_por_dos`: en los que hace la familia, una fecha sola quiere decir que
    nació y falleció ese día. En los de antes, escritos a mano, no se sabe cuál es.
    """
    nada = (None, None)
    t = _llano(texto)
    n, f = _NACIO.search(t), _FALLECIO.search(t)
    if n or f:
        partes = {}
        cortes = sorted([(m.start(), q) for m, q in ((n, "n"), (f, "f")) if m])
        if n and f:
            trozos = [(cortes[0][1], t[:cortes[1][0]]), (cortes[1][1], t[cortes[1][0]:])]
        else:
            trozos = [(cortes[0][1], t)]
        for quien, trozo in trozos:
            hay = _busca(trozo)
            if hay is None:
                return nada
            if len(hay) == 1:
                partes[quien] = hay[0]
            elif len(trozos) == 1 and len(hay) == 2:
                partes["n"], partes["f"] = hay
            elif hay:
                return nada
        nacio, fallecio = partes.get("n"), partes.get("f")
    else:
        hay = _busca(t)
        if not hay or len(hay) > 2:
            return nada
        if len(hay) == 1:
            if not una_vale_por_dos:
                return nada
            hay = hay * 2
        nacio, fallecio = hay
    if nacio and fallecio and not _en_orden(nacio, fallecio):
        return nada
    return nacio, fallecio


def _en_orden(a, b):
    """Falso solo si se sabe que la segunda va antes que la primera."""
    for x, y in zip(a, b):
        if x is None or y is None:
            return True
        if x != y:
            return x < y
    return True


def _cae(anio, mes, dia):
    """El día en que se recuerda ese año. El 29 de febrero, cuando no hay, el 28."""
    return datetime.date(anio, mes, min(dia, _limite(anio, mes)))


def _proxima(mes, dia, hoy):
    este = _cae(hoy.year, mes, dia)
    return este if este >= hoy else _cae(hoy.year + 1, mes, dia)


def transcurrido(desde, hoy):
    """Años, meses y días completos entre dos fechas."""
    meses = (hoy.year - desde.year) * 12 + hoy.month - desde.month
    if _suma_meses(desde, meses) > hoy:
        meses -= 1
    return meses // 12, meses % 12, (hoy - _suma_meses(desde, meses)).days


def _suma_meses(fecha, meses):
    anio, mes = divmod(fecha.year * 12 + fecha.month - 1 + meses, 12)
    return _cae(anio, mes + 1, fecha.day)


def _edad(nacio, fallecio):
    """Años cumplidos al fallecer, o None si con lo que se sabe podrían ser dos edades."""
    if not (nacio and fallecio and nacio[0] and fallecio[0]):
        return None
    años = fallecio[0] - nacio[0]
    (an, mn, dn), (af, mf, df) = nacio, fallecio
    if not (mn and mf):
        return None
    if mn != mf:
        return años - (mf < mn)
    if not (dn and df):
        return None
    return años - (fecha_completa(fallecio) < _cae(af, mn, dn))


def fecha_completa(f):
    return datetime.date(*f) if f and all(f) else None


def _aniversario(f, hoy):
    """Lo que se sabe de una fecha que se repite todos los años, hasta donde la fecha alcance."""
    anio, mes, dia = f
    dato = {"fecha": f, "este_anio": hoy.year - anio if anio and hoy.year > anio else None}
    if mes and dia:
        cae = _proxima(mes, dia, hoy)
        # El mismo día en que pasó no es un aniversario: el primero es al año siguiente.
        if anio and cae.year <= anio:
            cae = _cae(anio + 1, mes, dia)
        dato.update(proxima=cae, faltan=(cae - hoy).days, cumple=cae.year - anio if anio else None)
    return dato


def recuerda(texto, hoy, una_vale_por_dos=False):
    """Todo lo que la página necesita ese día, o None si no hay fechas que se entiendan."""
    nacio, fallecio = lee(texto, una_vale_por_dos)
    for f in (nacio, fallecio):
        if f and f[0] and datetime.date(f[0], f[1] or 1, f[2] or 1) > hoy:
            return None
    if not (nacio or fallecio):
        return None
    d_f = fecha_completa(fallecio)
    dato = {
        "nacimiento": _aniversario(nacio, hoy) if nacio else None,
        "fallecimiento": _aniversario(fallecio, hoy) if fallecio else None,
        "edad_al_fallecer": _edad(nacio, fallecio),
        "transcurrido": transcurrido(d_f, hoy) if d_f else None,
        "hoy": None,
    }
    es_aniversario = bool(fallecio) and dato["fallecimiento"].get("faltan") == 0
    # El día mismo de la partida no se recuerda nada: ese día «cumpliría» no es cierto, los cumplió.
    es_cumple = bool(nacio) and dato["nacimiento"].get("faltan") == 0 and d_f != hoy
    # Un solo recuerdo al día: si caen juntos manda la partida, y nombra el nacimiento.
    if es_aniversario:
        dato["hoy"] = "aniversario"
        dato["tambien_cumple"] = es_cumple
    elif es_cumple:
        dato["hoy"] = "cumpleanos"
    return dato


# ==========================================
# LOS TEXTOS: la sección «Fechas para recordar» y las dos experiencias
# ==========================================
# Funciones puras sobre lo que devuelve recuerda(): así los textos se prueban sin plantilla.
ETIQUETA = "Un día como hoy"
FRASE_ANIVERSARIO = "Hoy recordamos su vida contigo."
FRASE_CUMPLEANOS = "Hoy recordamos con cariño el día en que nació."
AVISOS = {
    "sin_fechas": "Si nos cuentas sus fechas, las recordaremos contigo todos los años.",
    "no_se_leen": "No pudimos leer estas fechas. Si las escribes con día, mes y año, las recordaremos contigo todos los años.",
    "a_medias": "Si nos cuentas el día y el mes, lo recordaremos contigo todos los años.",
}


def _anios(n):
    return "un año" if n == 1 else f"{n} años"


def _se_cumplen(n):
    return "se cumple un año" if n == 1 else f"se cumplen {n} años"


def _cuando(faltan):
    return "Hoy" if faltan == 0 else "Mañana" if faltan == 1 else f"En {faltan} días"


def _dia_mes(mes, dia):
    """«25 de diciembre». El 29 de febrero dice cuándo se recuerda en los años sin 29."""
    texto = f"{dia} de {MESES[mes - 1]}"
    return texto + " · en los años sin 29, el 28" if (mes, dia) == (2, 29) else texto


def _mes_anio(anio, mes):
    if mes and anio:
        return f"{MESES[mes - 1]} de {anio}"
    return MESES[mes - 1] if mes else str(anio)


def _han_pasado(transcurrido):
    """«Han pasado 15 años y 3 días.», sin las partes en cero. Vacío el mismo día."""
    partes = []
    for n, uno, varios in zip(transcurrido, ("un año", "un mes", "un día"), ("años", "meses", "días")):
        if n:
            partes.append(uno if n == 1 else f"{n} {varios}")
    if not partes:
        return ""
    verbo = "Ha pasado" if len(partes) == 1 and partes[0].startswith("un ") else "Han pasado"
    junto = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]
    return f"{verbo} {junto}."


def _fila(icono, titulo, fecha, detalle="", nota=""):
    return {"icono": icono, "titulo": titulo, "fecha": fecha, "detalle": detalle, "nota": nota}


def filas(dato, hoy):
    """La sección «Fechas para recordar»: nacimiento, partida y vida, cada una hasta donde se sabe."""
    if not dato:
        return []
    n, f, edad = dato["nacimiento"], dato["fallecimiento"], dato["edad_al_fallecer"]
    partio_hoy = bool(f) and fecha_completa(f["fecha"]) == hoy
    lista = []
    if n:
        anio, mes, dia = n["fecha"]
        # Con un niño que no cumplió el año (edad 0) no se dice «cumpliría»; el día mismo de la partida tampoco.
        if mes and dia:
            detalle = f"{_cuando(n['faltan'])} cumpliría {_anios(n['cumple'])}" if edad != 0 and n.get("cumple") is not None and not partio_hoy else ""
            lista.append(_fila("fa-sun", "Su cumpleaños", _dia_mes(mes, dia), detalle))
        else:
            # Si partió este mismo año pudo haber cumplido antes de partir: no se inventa un «cumpliría».
            partio_este_anio = bool(f) and f["fecha"][0] == hoy.year
            detalle = f"En {hoy.year} cumpliría {_anios(n['este_anio'])}" if edad != 0 and n["este_anio"] is not None and not partio_este_anio else ""
            lista.append(_fila("fa-sun", "Su nacimiento", _mes_anio(anio, mes), detalle))
    if f:
        anio, mes, dia = f["fecha"]
        if mes and dia:
            detalle = f"{_cuando(f['faltan'])} {_se_cumplen(f['cumple'])}" if f.get("cumple") is not None else ""
            # El tiempo transcurrido es una línea discreta, nunca un contador: y el día del aniversario sobra.
            nota = _han_pasado(dato["transcurrido"]) if f["faltan"] and dato["transcurrido"] else ""
            lista.append(_fila("fa-dove", "Aniversario de su partida", _dia_mes(mes, dia), detalle, nota))
        else:
            detalle = f"En {hoy.year} {_se_cumplen(f['este_anio'])} de su partida" if f["este_anio"] is not None else ""
            lista.append(_fila("fa-dove", "Su partida", _mes_anio(anio, mes), detalle))
    if n and f and n["fecha"][0] and f["fecha"][0] and edad:
        lista.append(_fila("fa-heart", "Su vida", f"{n['fecha'][0]} - {f['fecha'][0]}", f"Vivió {_anios(edad)}"))
    return lista


def frases(dato, nombre, mensajes=None):
    """Los textos de la experiencia de hoy, o None si hoy no se recuerda nada.

    `mensajes`: {"aniversario": ..., "cumpleanos": ...} escritos por la familia; vacíos, va el de fábrica.
    """
    if not dato or not dato.get("hoy"):
        return None
    mensajes, edad = mensajes or {}, dato["edad_al_fallecer"]
    if dato["hoy"] == "aniversario":
        f = dato["fallecimiento"]
        anio, cumple = f["fecha"][0], f.get("cumple")
        extra = f"Tenía {_anios(edad)}." if edad else ""
        if dato.get("tambien_cumple"):
            an, mn, dn = dato["nacimiento"]["fecha"]
            extra = f"{extra} Nació también un {dn} de {MESES[mn - 1]}" + (f", en {an}." if an else ".")
        return {
            "etiqueta": ETIQUETA,
            "titulo": f"{_anios(cumple).capitalize()} de su partida" if cumple else "El día de su partida",
            "linea": f"Un día como hoy, en {anio}, partió {nombre}." if anio else f"Un día como hoy partió {nombre}.",
            "extra": extra.strip(),
            "mensaje": (mensajes.get("aniversario") or "").strip() or FRASE_ANIVERSARIO,
            "gestos": ["vela", "flor", "recuerdo"],
        }
    n = dato["nacimiento"]
    anio, cumple = n["fecha"][0], n.get("cumple")
    return {
        "etiqueta": ETIQUETA,
        "titulo": f"Hoy cumpliría {_anios(cumple)}." if cumple and edad != 0 else "El día en que nació",
        "linea": f"Un día como hoy, en {anio}, nació {nombre}." if anio else f"Un día como hoy nació {nombre}.",
        "extra": "",
        "mensaje": (mensajes.get("cumpleanos") or "").strip() or FRASE_CUMPLEANOS,
        "gestos": ["flor", "recuerdo"],
    }


def aviso(texto, hoy, una_vale_por_dos=False):
    """Una línea para quien puede cambiar el homenaje cuando sus fechas no alcanzan, o vacío.

    Una fecha del futuro no se regaña: la familia la ve en sus propias fechas.
    """
    if not str(texto or "").strip():
        return AVISOS["sin_fechas"]
    nacio, fallecio = lee(texto, una_vale_por_dos)
    if not (nacio or fallecio):
        return AVISOS["no_se_leen"]
    if recuerda(texto, hoy, una_vale_por_dos) is None:
        return ""
    if any(f and not (f[1] and f[2]) for f in (nacio, fallecio)):
        return AVISOS["a_medias"]
    return ""
