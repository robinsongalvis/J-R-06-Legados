"""Composición del árbol familiar.

Un solo motor para la pantalla y para el cuadro impreso: decide quién va dónde
y qué trazos se dibujan. Quien pinta (la página, el PDF) no opina de parentescos.

La regla que manda sobre las demás: un trazo es una afirmación. "Este niño es
hijo de ella" solo se dibuja si la familia lo anotó. Cuando solo se sabe el
parentesco con la persona homenajeada, el trazo une GRUPOS (los hijos con los
nietos) o no se dibuja y el grupo lleva su nombre encima.

'relacion' es siempre el parentesco con la persona homenajeada. Los vínculos
(padre_id, pareja_id, rama_id) son opcionales y afinan el dibujo.
"""
import re
import unicodedata

# ==========================================
# 1. PARENTESCOS
# ==========================================
# palabra sin tildes ni mayúsculas -> papel en el árbol
_PAPELES = {
    "bisabuelo": ("bisabuelo", "bisabuela"),
    "abuelo": ("abuelo", "abuela"),
    "padre": ("padre", "madre", "papa", "mama"),
    "padrastro": ("padrastro", "madrastra"),
    "tio": ("tio", "tia"),
    "hermano": ("hermano", "hermana"),
    # Comparte uno solo de los padres: el que diga 'padre_id'.
    "medio": ("medio hermano", "media hermana"),
    "pareja": ("esposo", "esposa", "esposo/a", "companero de vida", "companera de vida",
               "pareja", "novio", "novia",
               # Una unión que terminó también dejó hijos: se dibuja igual, y la tarjeta lo dice.
               "ex esposo", "ex esposa", "ex pareja", "ex companero de vida", "ex companera de vida", "ex novio", "ex novia",
               "ex-esposo", "ex-esposa", "ex-pareja", "ex-novio", "ex-novia",
               "exesposo", "exesposa", "expareja", "exnovio", "exnovia"),
    "primo": ("primo", "prima"),
    # "Su legado" es como quedaron anotados los hijos en la mudanza de julio.
    "hijo": ("hijo", "hija", "su legado"),
    "hijastro": ("hijastro", "hijastra"),
    "sobrino": ("sobrino", "sobrina"),
    "yerno": ("yerno", "nuera"),
    "nieto": ("nieto", "nieta"),
    "bisnieto": ("bisnieto", "bisnieta"),
    "suegro": ("suegro", "suegra"),
    "cunado": ("cunado", "cunada"),
}
_PAPEL_DE = {palabra: papel for papel, palabras in _PAPELES.items() for palabra in palabras}

FILA = {
    "bisabuelo": -3, "abuelo": -2, "padre": -1, "padrastro": -1, "tio": -1,
    "hermano": 0, "medio": 0, "pareja": 0, "primo": 0,
    "hijo": 1, "hijastro": 1, "sobrino": 1, "yerno": 1, "nieto": 2, "bisnieto": 3,
}
POLITICA = ("suegro", "cunado", "yerno")

# De quién puede ser hijo o hija cada quien, sin contradecir su parentesco.
_PADRES_POSIBLES = {
    "abuelo": ("bisabuelo",), "padre": ("abuelo",), "tio": ("abuelo",),
    "medio": ("padre",), "primo": ("tio",), "sobrino": ("hermano", "medio"),
    "hijo": ("pareja",), "hijastro": ("pareja",), "nieto": ("hijo", "hijastro"), "bisnieto": ("nieto",),
}
# Con quién puede formar pareja: el primero es quien trae a la otra persona.
_PAREJAS_POSIBLES = {
    ("bisabuelo", "bisabuelo"), ("abuelo", "abuelo"), ("padre", "padrastro"), ("tio", "tio"),
    ("hermano", "cunado"), ("medio", "cunado"), ("primo", "primo"), ("hijo", "yerno"), ("hijastro", "yerno"),
    ("nieto", "nieto"), ("sobrino", "sobrino"), ("suegro", "suegro"),
}
# Por cuál de los padres llega: el abuelo es padre de, el tío es hermano de.
_RAMAS_POSIBLES = {"abuelo": ("padre",), "tio": ("padre",), "bisabuelo": ("abuelo",)}


def papel(relacion):
    """El papel que ocupa un parentesco escrito, o None si no lo conocemos."""
    texto = unicodedata.normalize("NFD", str(relacion or "").strip().lower())
    return _PAPEL_DE.get("".join(c for c in texto if unicodedata.category(c) != "Mn"))


_FEMENINO = {"bisabuela", "abuela", "madre", "mama", "madrastra", "tia", "hermana", "media hermana",
             "esposa", "companera de vida", "novia", "prima", "hija", "hijastra", "sobrina", "nuera",
             "nieta", "bisnieta", "suegra", "cunada", "ex esposa", "ex companera de vida", "ex novia",
             "ex-esposa", "ex-novia", "exesposa", "exnovia"}


def _es_femenino(relacion):
    texto = unicodedata.normalize("NFD", str(relacion or "").strip().lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn") in _FEMENINO


def vinculo_permitido(campo, relacion, relacion_del_otro):
    """¿Tiene sentido este vínculo entre estos dos parentescos?

    La usan el motor, para no dibujar un vínculo contradictorio, y la API, para
    no guardarlo. Un nieto puede ser hijo de un hijo; de una tía, no.
    """
    uno, otro = papel(relacion), papel(relacion_del_otro)
    if campo == "padre_id":
        return otro in _PADRES_POSIBLES.get(uno, ())
    if campo == "rama_id":
        return otro in _RAMAS_POSIBLES.get(uno, ())
    if campo == "pareja_id":
        return (uno, otro) in _PAREJAS_POSIBLES or (otro, uno) in _PAREJAS_POSIBLES
    return False


class _Familia:
    """Las personas con su papel y solo los vínculos que tienen sentido."""

    def __init__(self, homenajeado, familiares):
        self.gente = {0: dict(homenajeado, id=0, relacion="", papel="homenajeado")}
        for f in sorted(familiares, key=lambda f: (f.get("orden") or 0, f["id"])):
            self.gente[f["id"]] = dict(f, papel=papel(f.get("relacion")))
        ids = [i for i in self.gente if i]

        def valido(i, campo):
            otro = self.gente[i].get(campo)
            return otro if (otro and otro != i and otro in self.gente and vinculo_permitido(
                campo, self.gente[i].get("relacion"), self.gente[otro].get("relacion"))) else None

        # Parejas. 'ancla' es quien ya está en el árbol; a su lado va la otra persona.
        # Una persona es ancla o acompañante, nunca las dos: así una cadena o un
        # círculo de datos dañados no puede colgar a alguien de sí mismo.
        self.parejas, self.ancla = {}, {}
        for i in ids:
            otro = valido(i, "pareja_id")
            if not otro or i in self.ancla or otro in self.ancla:
                continue
            a, b = otro, i
            if (self.papel(i), self.papel(otro)) in _PAREJAS_POSIBLES and self.papel(i) != self.papel(otro):
                a, b = i, otro
            elif self.papel(i) == self.papel(otro) and self._en_el_arbol(i, valido) and not self._en_el_arbol(otro, valido):
                a, b = i, otro
            if b in self.parejas or a in self.ancla or b in self.ancla:
                continue
            self.parejas.setdefault(a, []).append(b)
            self.ancla[b] = a

        # Hijos anotados de cada quien.
        self.hijos, self.padre = {}, {}
        for i in ids:
            de = valido(i, "padre_id")
            if de:
                self.hijos.setdefault(de, []).append(i)
                self.padre[i] = de

        # Ascendencia: de quién ES padre cada abuelo, y qué tíos van con cada uno.
        self.ascendientes = {}   # padre o abuelo -> [sus padres]
        self.de_rama = {}        # abuelo o bisabuelo -> de quién es padre
        # Nadie tiene más de dos: si anotaron tres del mismo lado, primero los que son pareja.
        unido = {x for par in self.ancla.items() for x in par
                 if valido(par[0], "rama_id") == valido(par[1], "rama_id")}
        for i in sorted(ids, key=lambda i: i not in unido):
            if self.papel(i) in ("abuelo", "bisabuelo"):
                de = valido(i, "rama_id") or next((h for h in self.hijos.get(i, ())
                                                   if self.papel(h) in ("padre", "abuelo")), None)
                if de and len(self.ascendientes.get(de, ())) < 2:
                    self.ascendientes.setdefault(de, []).append(i)
                    self.de_rama[i] = de
        # La abuela que hace pareja con el abuelo paterno es la abuela paterna.
        for b, a in self.ancla.items():
            de = self.de_rama.get(a)
            if self.papel(a) == self.papel(b) and de and b not in self.de_rama and len(self.ascendientes[de]) < 2:
                self.ascendientes[de].append(b)
                self.de_rama[b] = de
        # Cada uno en su lado del árbol no pueden ir juntos: su línea quedaría en el aire.
        for b, a in list(self.ancla.items()):
            if self.de_rama.get(a) and self.de_rama.get(b) and self.de_rama[a] != self.de_rama[b]:
                del self.ancla[b]
                self.parejas[a].remove(b)
        self.tios_de = {}        # padre o madre -> sus hermanos
        for i in ids:
            if self.papel(i) != "tio" or i in self.ancla:
                continue
            suyo = self.de_rama.get(self.padre.get(i))
            rama = valido(i, "rama_id") or suyo
            # Con una madre anotada que no es de ese lado, baja solo de ella.
            if rama and (i not in self.padre or suyo == rama):
                self.tios_de.setdefault(rama, []).append(i)

    def _en_el_arbol(self, i, valido):
        return bool(valido(i, "padre_id") or valido(i, "rama_id"))

    def papel(self, i):
        return self.gente[i]["papel"]

    def con_papel(self, *papeles):
        return [i for i in self.gente if self.papel(i) in papeles]

    def ella(self, i):
        return _es_femenino(self.gente[i].get("relacion"))


# ==========================================
# 2. LETRA Y TARJETAS
# ==========================================
# Ancho de cada letra en milésimas del cuerpo, medido con las mismas fuentes que usa
# la página, con las cifras de altura normal (lining-nums). Con esto el servidor sabe
# dónde parte cada nombre sin tener las fuentes.
_LETRAS = (' !"#&\'()*+,-./0123456789:;?ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm'
           'nopqrstuvwxyz¡¿ÁÉÍÓÚÜÑÇáéíóúüñçÀÈÌÒÙàèìòùÂÊÎÔÛâêîôûÄËÏÖäëïöÃÕãõ·–—“”‘’…ªº')
_ANCHOS = {
    "cormorant500": (
        234, 252, 289, 526, 703, 143, 309, 309, 448, 398, 222, 323, 200, 344, 501, 391, 446, 435,
        471, 447, 492, 429, 492, 489, 200, 227, 332, 706, 570, 684, 696, 542, 513, 719, 761, 335,
        327, 652, 537, 842, 730, 766, 546, 766, 681, 499, 637, 700, 664, 925, 650, 612, 598, 420,
        512, 415, 512, 411, 305, 447, 502, 270, 259, 491, 261, 768, 520, 482, 511, 492, 369, 338,
        338, 497, 436, 675, 439, 432, 405, 252, 327, 706, 542, 335, 766, 700, 700, 730, 684, 420,
        411, 270, 482, 497, 497, 520, 415, 706, 542, 335, 766, 700, 420, 411, 270, 482, 497, 706,
        542, 335, 766, 700, 420, 411, 270, 482, 497, 706, 542, 335, 766, 420, 411, 270, 482, 706,
        766, 420, 482, 195, 515, 830, 346, 346, 192, 190, 668, 281, 318),
    "cormorant600": (
        234, 257, 295, 526, 709, 147, 309, 309, 448, 398, 222, 323, 204, 348, 501, 391, 445, 435,
        472, 448, 493, 429, 493, 489, 204, 229, 336, 711, 582, 683, 700, 547, 518, 725, 762, 339,
        333, 653, 541, 850, 732, 766, 549, 766, 689, 507, 640, 701, 662, 918, 649, 616, 602, 420,
        514, 420, 511, 414, 305, 449, 505, 266, 261, 491, 265, 772, 523, 486, 512, 497, 374, 337,
        337, 501, 438, 680, 440, 430, 405, 257, 327, 711, 547, 339, 766, 701, 701, 732, 683, 420,
        414, 266, 486, 501, 501, 523, 420, 711, 547, 339, 766, 701, 420, 414, 266, 486, 501, 711,
        547, 339, 766, 701, 420, 414, 266, 486, 501, 711, 547, 339, 766, 420, 414, 266, 486, 711,
        766, 420, 486, 195, 515, 830, 352, 352, 190, 188, 672, 285, 322),
    "cormorant500i": (
        234, 219, 325, 438, 755, 132, 283, 283, 448, 398, 227, 305, 200, 305, 467, 352, 402, 392,
        428, 410, 452, 396, 446, 452, 200, 222, 295, 602, 534, 586, 620, 519, 484, 631, 672, 317,
        292, 604, 499, 735, 652, 652, 512, 652, 620, 465, 553, 619, 595, 826, 579, 531, 550, 437,
        439, 346, 446, 347, 264, 382, 448, 247, 242, 415, 240, 679, 468, 401, 406, 417, 345, 306,
        297, 468, 437, 621, 424, 446, 344, 219, 311, 602, 519, 317, 652, 619, 619, 652, 586, 437,
        347, 247, 401, 468, 468, 468, 346, 602, 519, 317, 652, 619, 437, 347, 247, 401, 468, 602,
        519, 317, 652, 619, 437, 347, 247, 401, 468, 602, 519, 317, 652, 437, 347, 247, 401, 602,
        652, 437, 401, 203, 515, 830, 336, 337, 186, 186, 668, 276, 269),
    "inter400": (
        281, 288, 466, 633, 644, 300, 365, 365, 501, 662, 288, 460, 288, 360, 631, 407, 610, 618,
        646, 593, 620, 566, 619, 620, 288, 302, 511, 690, 654, 730, 722, 601, 590, 746, 743, 269,
        571, 672, 565, 903, 753, 765, 639, 765, 644, 642, 646, 744, 690, 985, 682, 679, 629, 562,
        612, 571, 612, 583, 370, 613, 591, 242, 242, 549, 242, 876, 591, 600, 612, 612, 376, 528,
        327, 591, 562, 818, 546, 562, 552, 288, 511, 690, 601, 269, 765, 744, 744, 753, 730, 562,
        583, 242, 600, 591, 591, 591, 571, 690, 601, 269, 765, 744, 562, 583, 242, 600, 591, 690,
        601, 269, 765, 744, 562, 583, 242, 600, 591, 690, 601, 269, 765, 562, 583, 242, 600, 690,
        765, 562, 600, 288, 500, 1000, 440, 440, 261, 261, 864, 454, 482),
    "inter500": (
        266, 304, 494, 638, 653, 313, 369, 369, 520, 667, 303, 463, 303, 370, 645, 415, 616, 627,
        656, 603, 630, 571, 629, 630, 303, 315, 527, 709, 657, 734, 722, 603, 589, 748, 744, 273,
        575, 688, 565, 913, 756, 767, 642, 769, 648, 646, 653, 740, 709, 1003, 701, 696, 641, 568,
        618, 577, 618, 587, 379, 619, 602, 252, 252, 559, 252, 888, 601, 604, 618, 618, 387, 539,
        340, 602, 575, 829, 557, 575, 559, 304, 527, 709, 603, 273, 767, 740, 740, 756, 734, 568,
        587, 252, 604, 602, 602, 601, 577, 709, 603, 273, 767, 740, 568, 587, 252, 604, 602, 709,
        603, 273, 767, 740, 568, 587, 252, 604, 602, 709, 603, 273, 767, 568, 587, 252, 604, 709,
        767, 568, 604, 303, 500, 1000, 474, 471, 277, 277, 910, 457, 485),
    "inter600": (
        252, 321, 523, 644, 662, 326, 373, 373, 540, 673, 319, 465, 319, 379, 660, 423, 623, 636,
        666, 612, 640, 576, 640, 640, 319, 329, 543, 728, 659, 737, 722, 605, 588, 749, 746, 277,
        580, 703, 565, 922, 759, 769, 645, 773, 652, 650, 660, 736, 728, 1020, 720, 714, 652, 574,
        624, 583, 624, 591, 389, 626, 612, 262, 262, 570, 262, 900, 612, 609, 624, 624, 397, 549,
        353, 612, 587, 839, 569, 589, 566, 321, 543, 728, 605, 277, 769, 736, 736, 759, 737, 574,
        591, 262, 609, 612, 612, 612, 583, 728, 605, 277, 769, 736, 574, 591, 262, 609, 612, 728,
        605, 277, 769, 736, 574, 591, 262, 609, 612, 728, 605, 277, 769, 574, 591, 262, 609, 728,
        769, 574, 609, 319, 500, 1000, 507, 501, 294, 294, 956, 460, 487),
}
_ANCHOS = {f: dict(zip(_LETRAS, a)) for f, a in _ANCHOS.items()}


def ancho_texto(texto, fuente, cuerpo, aire=0):
    """Ancho de un renglón. 'aire' es el espaciado entre letras, en las mismas unidades."""
    tabla = _ANCHOS[fuente]
    return sum(tabla.get(c, 600) for c in texto) * cuerpo / 1000 + aire * len(texto)


def _palabras(texto, ancho, mide, marca=""):
    """Las palabras de un texto. La que sola no cabe se parte: por su propio guion si
    lo trae, y si no, sin dejar una o dos letras solas en el renglón siguiente.
    'marca' señala dónde se partió, por si los pedazos vuelven a quedar juntos."""
    salida = []
    for palabra in str(texto or "").split():
        while len(palabra) > 1 and mide(palabra) > ancho:
            suyos = [n for n in range(1, len(palabra)) if palabra[n - 1] == "-" and mide(palabra[:n]) <= ancho]
            n = max(suyos or [n for n in range(1, len(palabra)) if mide(palabra[:n] + "-") <= ancho] or [1])
            n = n if suyos else max(1, min(n, len(palabra) - 3))
            salida.append(palabra[:n] + marca + ("" if suyos else "-"))
            palabra = palabra[n:]
        salida.append(palabra)
    return salida


def partir(texto, fuente, cuerpo, ancho):
    """Parte un nombre en los renglones justos y lo más parejos posible.

    Ningún nombre se recorta con puntos suspensivos: es la persona.
    """
    palabras = _palabras(texto, ancho, lambda l: ancho_texto(l, fuente, cuerpo))
    if not palabras:
        return []
    mide = lambda i, j: ancho_texto(" ".join(palabras[i:j]), fuente, cuerpo)
    # Primero el mínimo de renglones; entre los repartos posibles, el más parejo.
    mejor = {0: (0, 0, [])}
    for j in range(1, len(palabras) + 1):
        opciones = []
        for i in range(j):
            if i in mejor and mide(i, j) <= ancho:
                n, costo, renglones = mejor[i]
                opciones.append((n + 1, costo + (ancho - mide(i, j)) ** 2, renglones + [" ".join(palabras[i:j])]))
        if opciones:
            mejor[j] = min(opciones, key=lambda o: o[:2])
    return mejor[len(palabras)][2]


# Las medidas de cada presentación. En pantalla la unidad es el píxel; el cuadro
# impreso usa las suyas y el PDF las lleva al tamaño del papel.
# Retratos: radio. Letras: (fuente, cuerpo, interlínea).
# 'pie' es la distancia del retrato al primer renglón del nombre.
# 'holgado' es el lado del dibujo que llena el papel sin pasar del tope de tamaño del cuadro.
ESTILOS = {
    "pantalla": {
        "retrato": {"yo": 64, 1: 37, 2: 37, "mini": 26},
        "nombre": {1: ("inter600", 14, 17), 2: ("inter600", 14, 17), "mini": ("inter600", 14, 17)},
        "relacion": ("inter400", 12, 16), "fechas": ("inter400", 11, 15), "pie": 23,
        "ancho": (84, 118), "ancho_mini": 132, "aro": 3.75, "aro_yo": 5,
        "titulo": ("cormorant500", (42,), .95, -.022), "titulo_fechas": ("inter400", 13),
        "dedicatoria": ("cormorant500i", 23, 27), "sitios": ("bajo",),
        "rotulo": ("cormorant500i", 23), "encabezado": None,
        "entre": 14, "entre_grupos": 34, "pareja": 26, "pareja_yo": 44, "junto": 34, "tras_titulo": 22,
        "hueco": 64, "hueco_renglon": 46, "esquina": 14, "holgado": 0,
    },
    "cuadro": {
        "retrato": {"yo": 78, 1: 41, 2: 41, "mini": 24},
        "nombre": {1: ("cormorant600", 18.3, 18.8), 2: ("cormorant600", 18.3, 18.8), "mini": ("cormorant600", 18.3, 18.8)},
        "relacion": ("inter500", 10.4, 14.6), "fechas": ("inter400", 9.4, 13.6), "pie": 20.5,
        "ancho": (82, 116), "ancho_mini": 126, "aro": 4, "aro_yo": 5.5,
        "titulo": ("cormorant500", (92, 74, 58), .95, -.022), "titulo_fechas": ("inter400", 16),
        "dedicatoria": ("cormorant500i", 26, 30), "sitios": ("lado", "bajo"),
        "rotulo": ("cormorant500i", 21), "encabezado": ("cormorant500i", 28),
        "entre": 14, "entre_grupos": 34, "pareja": 28, "pareja_yo": 58, "junto": 42, "tras_titulo": 26,
        "hueco": 52, "hueco_renglon": 40, "esquina": 14.7, "holgado": 744,
    },
}
# Los de la casa. Van a la misma medida que los demás; el nivel queda por si un estilo quiere distinguirlos.
_DE_LA_CASA = ("padre", "pareja", "hijo", "hijastro")


def _anios(p):
    """Los años de una vida, para la tarjeta. Las fechas completas van en la ficha."""
    def anio(texto):
        hallado = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", str(texto or ""))
        return hallado.group(1) if hallado else ""
    nacio, murio = anio(p.get("nacimiento")), anio(p.get("fallecimiento"))
    return nacio + " – " + murio if nacio and murio else murio


def fallecido(p):
    """Solo lo que la familia anotó: en blanco quiere decir que no se sabe."""
    return p.get("vive") == 0 or bool(str(p.get("fallecimiento") or "").strip())


def _memoria(p):
    """El renglón de quien ya murió. Los demás no llevan nada: no se señala a los vivos."""
    if not fallecido(p):
        return ""
    anios = _anios(p)
    if p.get("qepd") is False:
        return anios
    # Un año solo es el de la muerte: va después, para que no se lea como el de nacimiento.
    return " · ".join(l for l in ((anios, "Q.E.P.D.") if "–" in anios else ("Q.E.P.D.", anios)) if l)


def _baja(texto):
    """¿Tiene alguna letra que baje del renglón? Los números y la jota mayúscula de Cormorant también bajan."""
    return bool(set(texto) & set("gjpqyçJQ,;()0123456789"))


# Los que más se usan como segundo nombre. Quedan fuera los que también son apellidos
# corrientes: Martín, Tomás, Santiago, Rosario.
SEGUNDOS_NOMBRES = frozenset("""
    alberto alejandra alejandro alfonso alfredo alicia amparo ana andrea andrés ángel ángeles antonia antonio armando
    arturo augusto beatriz camila camilo carlos carmen carolina catalina cecilia césar clara concepción consuelo
    cristina daniel daniela david diego edilma eduardo elena elisa elvira emilio enrique ernesto esperanza esteban
    esther eugenia eugenio felipe felisa fernanda fernando francisco gabriel gabriela gloria gustavo helena hernando
    ignacio inés isabel iván jaime javier jesús joaquín jorge josé josefa juan juana julia juliana julián julio
    laura leonor leticia lucía luis luisa luz manuel manuela marcela margarita maría mariela mario marina mauricio
    mercedes miguel milena natalia nicolás octavio ofelia olga orlando pablo paola patricia paula pedro pilar
    rafael ramiro ramón raúl ricardo roberto rocío rodrigo rosa rosalba rubén sebastián sergio sofía stella susana
    teresa victoria virginia yolanda""".split())


_ROTO = "\0"


def _pega(linea):
    """Junta de nuevo los pedazos de una palabra que quedaron en el mismo renglón."""
    return linea.replace(_ROTO + "- ", "").replace(_ROTO + " ", "").replace(_ROTO, "")


def _repartos(palabras, mide):
    """El nombre en uno, dos y tres renglones, sin separar los nombres de los apellidos de cualquier modo:
    "Manuel José / Duarte Rincón". Las partículas van con lo que sigue: "de Jesús", "de la Torre"."""
    trozos = []
    for palabra in palabras:
        if trozos and trozos[-1].split()[-1].lower() in ("de", "del", "la", "las", "los", "el", "y", "e", "da", "do", "dos", "di", "van", "von", "san", "santa"):
            trozos[-1] += " " + palabra
        else:
            trozos.append(palabra)
    total = len(trozos)
    # Dónde empiezan los apellidos. Con tres trozos hay dos lecturas: "Tomás / Ardila Rueda"
    # y "Luis Alberto / Gómez". Lo dice el del medio, según sea o no un nombre de pila.
    apellidos = max(1, total - 2)
    if total == 3 and trozos[1].split()[-1].lower() in SEGUNDOS_NOMBRES:
        apellidos = 2
    mejor = {}
    for cortes in [()] + [(a,) for a in range(1, total)] + [(a, b) for a in range(1, total) for b in range(a + 1, total)]:
        bordes = [0, *cortes, total]
        lineas = [_pega(" ".join(trozos[a:b])) for a, b in zip(bordes, bordes[1:])]
        # Un corte en otra parte solo si deja renglones mucho más parejos.
        ancho = max(map(mide, lineas)) * (1 if not cortes or apellidos in cortes else 1.35)
        if trozos and (len(lineas) not in mejor or ancho < mejor[len(lineas)][0]):
            mejor[len(lineas)] = ancho, lineas
    return {cuantos: lineas for cuantos, (_, lineas) in mejor.items()}


def _titulos(yo, e):
    """Las maneras de escribir el nombre de la persona homenajeada, de la más grande a la más chica."""
    fuente, cuerpos, inter, aire = e["titulo"]
    salida = []
    for paso, cuerpo in enumerate(cuerpos):
        mide = lambda l: ancho_texto(l, fuente, cuerpo, aire * cuerpo)
        repartos = _repartos(_palabras(yo.get("nombre"), cuerpo * 10, mide, _ROTO), mide)
        for cuantos, lineas in (sorted(repartos.items(), key=lambda r: (abs(r[0] - 2), r[0])) or [(0, [])]):
            w = max([mide(l) for l in lineas] + [0])
            y, partes = 0, []
            for n, l in enumerate(lineas):
                # Una tilde en la primera letra sube más; una cola encima pide más aire.
                y += cuerpo * ((.8 if set(l) & set("ÁÉÍÓÚÜÑ") else .63) if n == 0 else inter + .09 * _baja(lineas[n - 1]))
                partes.append(["nombre", l, y, cuerpo])
            fechas, frase = str(yo.get("fechas") or "").strip(), str(yo.get("dedicatoria") or "").strip()
            fd, cd, id_ = e["dedicatoria"]
            ancho_fechas = ancho_texto(fechas, *e["titulo_fechas"])
            w = max(w, ancho_fechas)
            al_lado = bool(fechas and frase and lineas and ancho_fechas + ancho_texto(frase, fd, cd) + cd * 1.4 <= w)
            if fechas and lineas:
                y += max(cuerpo * (.37 if _baja(lineas[-1]) else .27) + e["titulo_fechas"][1] * .72,
                         al_lado * (cuerpo * .28 * _baja(lineas[-1]) + cd * .95))
            elif fechas:
                y += e["titulo_fechas"][1] * .72
            if fechas:
                partes.append(["fechas", fechas, y, e["titulo_fechas"][1]])
            if al_lado:
                partes.append(["frase_al_lado", frase, y, cd])
            elif frase:
                tope = max(w, cd * 11)
                renglones = partir(frase, fd, cd, tope)
                w = max([w] + [ancho_texto(l, fd, cd) for l in renglones])
                y += id_ * .35 if y else 0
                for l in renglones:
                    y += id_
                    partes.append(["frase", l, y, cd])
            salida.append({"w": w, "h": y + (cd * .28 if partes else 0), "partes": partes, "paso": paso, "renglones": cuantos})
    return salida


# ==========================================
# 3. BLOQUES
# ==========================================
# Un bloque es un pedazo del árbol con su silueta. La silueta se guarda por
# niveles: 2·fila para las personas de una fila y 2·fila+1 para los trazos que
# pasan justo debajo. Así dos familias se acercan hasta donde de verdad caben.
class _Bloque:
    def __init__(self):
        self.personas = {}   # id -> [x, fila, renglón]
        self.trazos = []     # (tipo, de, a, [puntos]); punto = [x, dx, referencia vertical]
        self.rotulos = []    # [texto, x, fila, ancho, a quiénes nombra]
        self.abiertos = {}   # id -> camino desde la barra de su camada hasta su retrato
        self.izq, self.der = {}, {}

    def ocupa(self, nivel, x1, x2):
        self.izq[nivel] = min(self.izq.get(nivel, x1), x1)
        self.der[nivel] = max(self.der.get(nivel, x2), x2)

    def mueve(self, dx):
        for p in self.personas.values():
            p[0] += dx
        for r in self.rotulos:
            r[1] += dx
        for linea in [l for t in self.trazos for l in t[3]] + list(self.abiertos.values()):
            for punto in linea:
                punto[0] += dx
        for silueta in (self.izq, self.der):
            for nivel in silueta:
                silueta[nivel] += dx
        return self

    def absorbe(self, otro):
        self.personas.update(otro.personas)
        self.trazos += otro.trazos
        self.rotulos += otro.rotulos
        for nivel in otro.izq:
            self.ocupa(nivel, otro.izq[nivel], otro.der[nivel])
        return self

    def sombra(self, *otros):
        """Solo la silueta de varios bloques juntos, para medir contra ella."""
        s = _Bloque()
        for b in (self,) + otros:
            for n in b.izq:
                s.ocupa(n, b.izq[n], b.der[n])
        return s

    def arrima(self, otro, lado, aire, ideal=None):
        """Pone 'otro' a un lado, tan cerca como dejen las dos siluetas."""
        comunes = [n for n in otro.izq if n in self.izq]
        if lado > 0:
            topes = [self.der[n] + aire - otro.izq[n] for n in comunes]
            dx = max(topes + ([ideal] if ideal is not None else [])) if topes or ideal is not None else 0
        else:
            topes = [self.izq[n] - aire - otro.der[n] for n in comunes]
            dx = min(topes + ([ideal] if ideal is not None else [])) if topes or ideal is not None else 0
        return otro.mueve(dx)

    def extremos(self):
        return min(self.izq.values()), max(self.der.values())


def _limpia(linea):
    """Quita puntos repetidos o en medio de una recta."""
    def parada(a, b):       # misma vertical
        return abs(a[0] - b[0]) < .01 and abs(a[1] - b[1]) < .01

    def acostada(a, b):     # misma altura
        return a[2] == b[2]
    puntos = []
    for p in linea:
        if puntos and parada(puntos[-1], p) and acostada(puntos[-1], p):
            continue
        while len(puntos) > 1 and any(recta(puntos[-2], puntos[-1]) and recta(puntos[-1], p)
                                      for recta in (parada, acostada)):
            puntos.pop()
        puntos.append(p)
    return puntos


class _Compositor:
    def __init__(self, familia, estilo, columnas, por_rama, variante, cartas):
        self.f, self.e = familia, estilo
        # Dónde va el nombre de la persona homenajeada y cómo se reparte su fila.
        self.sitio, self.titulo, self.corrida, self.reparto, self.claro = variante
        # Cuántas personas por renglón: en los grupos grandes y en los hijos de alguien.
        self.columnas, self.por_rama = columnas, por_rama
        self.cartas = cartas
        self.titulo_x = None     # del centro del retrato a los bordes del título
        self.sueltos_hijastros = []

    # ---------- la tarjeta de cada quien ----------
    def carta(self, i):
        """Medidas de la tarjeta y sus renglones, cada uno con su altura bajo el retrato."""
        if i in self.cartas:
            return self.cartas[i]
        e, p = self.e, self.f.gente[i]
        nivel = "yo" if not i else 1 if self.f.papel(i) in _DE_LA_CASA else 2
        r = e["retrato"][nivel]
        if not i:
            self.cartas[0] = {"w": 2 * (r + e["aro_yo"]), "r": r, "ry": r, "aro": e["aro_yo"], "lineas": [],
                              "fallecio": True, "nivel": nivel, "textos": [], "texto": e["aro_yo"]}
            return self.cartas[0]
        # Toda una generación lleva el mismo ancho: así el ritmo es parejo.
        ancho = self.ancho_de(self.f.papel(i), nivel)
        fuente, cuerpo, inter = e["nombre"][nivel]
        lineas = partir(p.get("nombre"), fuente, cuerpo, ancho)
        y, textos = e["pie"] - inter, []
        for l in lineas:
            y += inter
            textos.append(["nombre", l, y])
        for l in partir(p.get("relacion"), *e["relacion"][:2], ancho):
            y += e["relacion"][2]
            textos.append(["relacion", l, y])
        for l in partir(_memoria(p), *e["fechas"][:2], ancho):
            y += e["fechas"][2]
            textos.append(["fechas", l.strip(" ·"), y])
        fallecio = fallecido(p)
        self.cartas[i] = {"w": ancho, "r": r, "ry": r, "aro": e["aro"] if fallecio else 0, "lineas": lineas,
                          "fallecio": fallecio, "nivel": nivel, "textos": textos, "texto": y + e["fechas"][1] * .35}
        return self.cartas[i]

    def borde(self, i):
        """Hasta dónde llega el retrato con su aro: ahí se detienen los trazos."""
        k = self.carta(i)
        return k["r"] + k["aro"]

    def ancho_de(self, papel, nivel):
        clave = ("ancho", papel)
        if clave not in self.cartas:
            e = self.e
            fuente, cuerpo, _ = e["nombre"][nivel]
            fr, cr, _ = e["relacion"]
            minimo, maximo = e["ancho"]
            w = minimo
            for i in self.f.con_papel(papel):
                p = self.f.gente[i]
                nombre = ancho_texto(" ".join(str(p.get("nombre") or "").split()), fuente, cuerpo)
                if nombre > maximo:
                    nombre = max(ancho_texto(l, fuente, cuerpo) for l in partir(p["nombre"], fuente, cuerpo, maximo))
                w = max(w, nombre, ancho_texto(str(p.get("relacion") or ""), fr, cr), ancho_texto(_memoria(p), *e["fechas"][:2]))
            self.cartas[clave] = min(w, maximo)
        return self.cartas[clave]

    def pon(self, b, i, x, fila, renglon=0):
        b.personas[i] = [x, fila, renglon]
        w = self.carta(i)["w"] / 2
        b.ocupa(2 * fila, x - w, x + w)

    def parejas(self, i):
        return self.f.con_papel("pareja") if i == 0 else self.f.parejas.get(i, [])

    # ---------- una persona con su pareja ----------
    def unidad(self, i, fila, lado=1, afuera=False, sin=()):
        b = _Bloque()
        self.pon(b, i, 0, fila)
        e, r, wi = self.e, self.borde(i), self.carta(i)["w"] / 2
        parejas = [q for q in self.parejas(i) if q not in sin]
        aire = e["pareja"]
        if i == 0:
            aire = e["pareja_yo"]
            lado, wi = self.pon_titulo(b, parejas)
        en_fila = len(parejas) < (2 if afuera else 3)
        for n, q in enumerate(parejas if en_fila else ()):
            s = lado if n == 0 else -lado
            x = s * (wi + aire + self.carta(q)["w"] / 2)
            self.pon(b, q, x, fila)
            b.trazos.append(("pareja", [i], [q], [[[0, s * r, ("c", fila, 0)], [x, -s * self.borde(q), ("c", fila, 0)]]]))
        if not en_fila:
            # Tres o más: en columna, con un riel entre ellas y la persona. Si se sabe de cuál
            # es cada hijo, en escalera: así el trazo de cada unión baja sin cruzar a las otras.
            ancho = max(self.carta(q)["w"] for q in parejas)
            con_hijos = [n for n, q in enumerate(parejas) if i == 0 and self.f.hijos.get(q) and n < len(parejas) - 1]
            riel = lado * (wi + aire / 2)
            for n, q in enumerate(parejas):
                x = lado * (wi + aire + ancho / 2 + (ancho + aire) * sum(1 for m in con_hijos if m >= n))
                self.pon(b, q, x, fila, n)
                b.trazos.append(("pareja", [i], [q], [_limpia([
                    [0, lado * r, ("c", fila, 0)], [riel, 0, ("c", fila, 0)],
                    [riel, 0, ("c", fila, n)], [x, -lado * self.borde(q), ("c", fila, n)]])]))
        return b

    def pon_titulo(self, b, parejas):
        """Sitúa el nombre grande. Devuelve de qué lado va la pareja y desde dónde se mide."""
        e, wi, w = self.e, self.carta(0)["w"] / 2, self.titulo["w"]
        if not w:
            return -1 if self.sitio == "lado" else 1, wi
        if self.sitio == "lado":
            self.titulo_x = (wi + e["junto"], wi + e["junto"] + w)
            b.ocupa(0, *self.titulo_x)
            return -1, wi
        if len(parejas) == 1 and w / 2 > wi + e["pareja_yo"] * .3:
            # El nombre arranca donde arranca el retrato y el tronco baja por el otro lado.
            self.titulo_x = (-wi, w - wi)
            lado, desde = -1, wi
        else:
            self.titulo_x = (-w / 2, w / 2)
            lado, desde = 1, max(wi, w / 2)
        b.ocupa(1, *self.titulo_x)
        return lado, desde

    def tronco_pareja(self, b, i, q):
        """El trazo de los hijos baja por el claro entre las dos tarjetas, nunca sobre un nombre."""
        x1, x2 = b.personas[i][0], b.personas[q][0]
        w1, w2 = self.carta(i)["w"] / 2, self.carta(q)["w"] / 2
        if x2 < x1:
            x1, x2, w1, w2 = x2, x1, w2, w1
        if i == 0 and b.personas[0][0] == 0:
            s = 1 if x1 == 0 else -1
            return b.personas[q][0] - s * (self.carta(q)["w"] / 2 + self.e["pareja_yo"] / 2)
        return (x1 + w1 + x2 - w2) / 2

    # ---------- una persona con todo lo que baja de ella ----------
    def descendencia(self, i, fila, lado=1):
        b = self.unidad(i, fila, lado)
        parejas = self.parejas(i)
        troncos = []    # (x, referencia vertical, de, hijos)
        bajo = ("b", i)
        if i == 0:
            hijos = [h for h in self.f.con_papel("hijo") if h not in self.f.ancla]
            hijastros = [h for h in self.f.con_papel("hijastro") if h not in self.f.ancla]
            # Con una sola pareja se sabe de quién son todos, menos los que la familia anotó
            # de otra unión; con más, solo lo que esté anotado.
            de_otra = {h for h in hijos + hijastros if self.f.gente[h].get("otra_pareja")}
            unica = parejas[0] if len(parejas) == 1 else None
            de = {h: self.f.padre.get(h) or (None if h in de_otra else unica) for h in hijos + hijastros}
            for q in parejas:
                x, _, renglon = b.personas[q]
                troncos.append((self.tronco_pareja(b, 0, q), ("c", fila, renglon), [0, q], [h for h in hijos if de[h] == q]))
                troncos.append((x, ("b", q), [q], [h for h in hijastros if de[h] == q]))
            troncos.append((0, bajo, [0], [h for h in hijos if de[h] is None]))
            self.sueltos_hijastros = [h for h in hijastros if de[h] is None]
        else:
            hijos = [h for h in self.f.hijos.get(i, ()) if h not in self.f.ancla and
                     FILA.get(self.f.papel(h)) == fila + 1]
            for q in parejas:
                hijos += [h for h in self.f.hijos.get(q, ()) if h not in self.f.ancla and
                          FILA.get(self.f.papel(h)) == fila + 1]
            if len(parejas) == 1:
                troncos.append((self.tronco_pareja(b, i, parejas[0]), ("c", fila, 0), [i, parejas[0]], hijos))
            else:
                troncos.append((0, bajo, [i], hijos))
        self.cuelga(b, sorted((t for t in troncos if t[3]), key=lambda t: t[0]), fila)
        return b

    def cuelga(self, b, troncos, fila):
        """Cuelga las camadas de sus troncos, sin que un tronco cruce a otro."""
        if not troncos:
            return
        camadas = [self.camada(t[3], fila + 1, columnas=self.columnas if fila == 0 and 0 in t[2] else self.por_rama)
                   for t in troncos]
        # La camada más numerosa queda centrada bajo su tronco; las demás, a los lados.
        k = max(range(len(troncos)), key=lambda n: (len(troncos[n][3]), -n))
        if len(troncos) == 2 and troncos[0][0] * troncos[1][0] < 0:
            k = None
        aire = self.e["entre_grupos"]
        grupo = _Bloque()
        if k is None:
            # Cada una bajo su tronco. Si se estorban, cede primero la que puede correrse sin soltarlo.
            a, c = camadas
            juego = []
            for (x, _, _, _), camada in zip(troncos, camadas):
                camada.mueve(x - self.centro_barra(camada))
                xs = [p[0][0] for p in camada.abiertos.values()]
                juego.append(max(xs) - x if camada is a else x - min(xs))
            falta = max([0] + [a.der[n] + aire - c.izq[n] for n in a.der if n in c.izq])
            sobra = max(0, falta - sum(juego)) / 2
            parte = min(1, falta / sum(juego)) if sum(juego) else 0
            grupo.absorbe(self.derecho(a.mueve(-juego[0] * parte - sobra), troncos[0][0], -1))
            grupo.absorbe(self.derecho(c.mueve(juego[1] * parte + sobra), troncos[1][0], 1))
        else:
            medio = camadas[k]
            x, cruza = troncos[k][0], self.centro_barra(medio)
            if 0 in troncos[k][2] and self.titulo_x and self.corrida:
                # Los hijos se reparten bajo el nombre, sin que la barra suelte su tronco.
                izq = min(c[0][0] for c in medio.abiertos.values()) - cruza
                der = max(c[0][0] for c in medio.abiertos.values()) - cruza
                meta = x + (sum(self.titulo_x) / 2 - x) * self.corrida
                x = max(min(meta, x - izq), x - der)
            medio.mueve(x - cruza)
            # Que su barra no pase por debajo del tronco vecino, si puede apartarse sin soltar el suyo.
            aparta = []
            for s in (s for s in (-1, 1) if 0 <= k + s < len(troncos)):
                punta = max(s * c[0][0] for c in medio.abiertos.values())
                aparta.append(-s * max(0, min(punta - s * troncos[k + s][0] + aire, punta - s * troncos[k][0])))
            if aparta and min(aparta) * max(aparta) >= 0:
                medio.mueve(sum(aparta))
            grupo.absorbe(self.derecho(medio, troncos[k][0]))
            for n in list(range(k - 1, -1, -1)) + list(range(k + 1, len(camadas))):
                # Cada una, tan debajo de su propio tronco como la dejen las otras.
                suyo = troncos[n][0] - self.centro_barra(camadas[n])
                lado = -1 if n < k else 1
                grupo.absorbe(self.derecho(grupo.arrima(camadas[n], lado, aire, suyo), troncos[n][0], lado))
        # Cada unión lleva una sola barra. Todas van a la misma altura, salvo la que alcanza a otra
        # cuando su tronco se corre: esa sube, para que los hijos de uno no parezcan del vecino.
        hijos = [[c[0][0] for c in camada.abiertos.values()] for camada in camadas]
        tramos = [(min(xs + [t[0]]), max(xs + [t[0]])) for t, xs in zip(troncos, hijos)]
        corre = [(min(xs) > t[0] + .01) - (max(xs) < t[0] - .01) for t, xs in zip(troncos, hijos)]
        aparte = [all(m == n or tramos[m][0] - b >= aire or a - tramos[m][1] >= aire for m in range(len(tramos)))
                  for n, (a, b) in enumerate(tramos)]
        carriles = {}
        for s in (1, -1):
            for n in sorted((n for n in range(len(troncos)) if corre[n] == s and not aparte[n]), key=lambda n: s * troncos[n][0]):
                carriles[n] = max([carriles[m] + 1 for m in carriles if corre[m] == s and
                                   max(s * x for x in tramos[m]) + self.e["entre"] > s * troncos[n][0]] + [0])
        for n, ((x, desde, de, _), camada) in enumerate(zip(troncos, camadas)):
            barra = ("bus", fila + 1, 0)
            if n in carriles:
                barra = ("codo", fila + 1, carriles[n])
                for punto in (p for camino in camada.abiertos.values() for p in camino if p[2] == ("bus", fila + 1, 0)):
                    punto[2] = barra
            self.une(b, "descendencia", de, camada, [[x, 0, desde], [x, 0, barra]])
        b.absorbe(grupo)

    def une(self, b, tipo, de, camada, tronco):
        """Un trazo entero por persona, del origen a su retrato: así se puede
        encender el camino de una sola cuando alguien la toca."""
        lineas = []
        for i, camino in camada.abiertos.items():
            lineas.append((i, _limpia([list(p) for p in tronco + camino])))
        b.trazos.append((tipo, list(de), [i for i, _ in lineas], [l for _, l in lineas]))
        fila = next(iter(camada.abiertos.values()))[0][2][1]
        xs = [c[0][0] for c in camada.abiertos.values()] + [tronco[-1][0]]
        b.ocupa(2 * fila - 1, min(xs), max(xs))

    def centro_barra(self, b):
        return self.medio([c[-1][0] for c in b.abiertos.values() if len(c) <= 2] or
                          [c[-1][0] for c in b.abiertos.values()])

    def medio(self, xs):
        """El centro de un grupo; si alguien queda casi en el centro, justo encima de esa persona."""
        centro = (min(xs) + max(xs)) / 2
        cerca = min(xs, key=lambda x: abs(x - centro))
        return cerca if abs(cerca - centro) < 2 * self.e["esquina"] else centro

    def derecho(self, camada, x, lado=0):
        """Que el tronco no se quiebre apenas: o cae derecho sobre alguien o se aparta de verdad.

        'lado' es hacia dónde hay campo para correr la camada; 0, hacia los dos."""
        minimo = 2 * self.e["esquina"]
        d = min((c[0][0] - x for c in camada.abiertos.values()), key=abs)
        if .01 < abs(d) < minimo:
            camada.mueve(lado * minimo - d if d * lado > 0 else -d)
        return camada

    # ---------- los hermanos de una misma camada ----------
    def camada(self, ids, fila, lado=1, columnas=None):
        """Pone a unos hermanos en renglones y deja listo el camino a cada uno."""
        columnas = max(1, columnas or self.columnas)
        piezas = [(i, self.descendencia(i, fila, lado)) for i in ids]
        solos = [p for p in piezas if max(p[1].izq) == 2 * fila]
        cuantos = sum(len(p[1].personas) for p in solos)
        b = _Bloque()
        if cuantos <= columnas or len(solos) == 1:
            for i, pieza in piezas:
                b.absorbe(b.arrima(pieza, 1, self.aire(b, pieza, fila)) if b.personas else pieza)
                x = pieza.personas[i][0]
                b.abiertos[i] = [[x, 0, ("bus", fila, 0)], [x, 0, ("t", i)]]
            self.barra(b, fila)
            return b
        for i, pieza in piezas:
            if (i, pieza) in solos:
                continue
            b.absorbe(b.arrima(pieza, 1, self.aire(b, pieza, fila)) if b.personas else pieza)
            x = pieza.personas[i][0]
            b.abiertos[i] = [[x, 0, ("bus", fila, 0)], [x, 0, ("t", i)]]
        rejilla = self.rejilla(solos, fila, columnas)
        if b.personas:
            abiertos = b.abiertos
            b.absorbe(b.arrima(rejilla, 1, self.e["entre_grupos"]))
            b.abiertos = {**abiertos, **rejilla.abiertos}
        else:
            b = rejilla
        self.barra(b, fila)
        return b

    def aire(self, a, b, fila):
        familia = max(a.izq) > 2 * fila or max(b.izq) > 2 * fila or len(b.personas) > 1
        return self.e["entre_grupos"] if familia else self.e["entre"]

    def barra(self, b, fila):
        xs = [c[0][0] for c in b.abiertos.values()]
        b.ocupa(2 * fila - 1, min(xs), max(xs))

    def rejilla(self, piezas, fila, columnas):
        total = sum(len(p.personas) for _, p in piezas)
        renglones = -(-total // columnas)
        # De a dos, el suelto va de último: así el tronco baja derecho entre las parejas y cae sobre él.
        por_renglon, filas, llevo = columnas if columnas == 2 else total / renglones, [[]], 0
        for pieza in piezas:
            n = len(pieza[1].personas)
            if filas[-1] and (llevo + n / 2 > por_renglon * len(filas) or
                              sum(len(p.personas) for _, p in filas[-1]) + n > columnas):
                filas.append([])
            filas[-1].append(pieza)
            llevo += n
        entre, b, rieles = self.e["entre"], _Bloque(), []
        for n, renglon in enumerate(filas):
            tira, huecos = _Bloque(), []
            for i, pieza in renglon:
                for p in pieza.personas.values():
                    p[2] = n
                for t in pieza.trazos:
                    for linea in t[3]:
                        for punto in linea:
                            if punto[2][0] == "c":
                                punto[2] = ("c", fila, n)
                if tira.personas:
                    tira.arrima(pieza, 1, entre)
                    huecos.append(tira.der[2 * fila] + entre / 2)
                tira.absorbe(pieza)
            if fila == 0 and n:
                # El segundo renglón de hermanos queda a la altura del nombre grande.
                tira.ocupa(1, tira.izq[0], tira.der[0])
            medio = (tira.izq[2 * fila] + tira.der[2 * fila]) / 2
            if n:
                # Si el camino que viene de arriba cae casi encima de alguien, o casi por un claro,
                # el renglón se corre ese poco: un escalón tan corto parece un error de dibujo.
                d = min((x - medio - rieles[-1] for x in [tira.personas[i][0] for i, _ in renglon] + huecos), key=abs)
                medio += d if abs(d) < 2 * self.e["esquina"] else 0
            huecos = [h - medio for h in huecos]
            tira.mueve(-medio)
            for i, _ in renglon:
                x = tira.personas[i][0]
                camino = [[0, 0, ("bus", fila, 0)]] if n == 0 else []
                for m, riel in enumerate(rieles):
                    camino += [[riel, 0, ("bus", fila, m)], [riel, 0, ("bus", fila, m + 1)]]
                camino = [p for p in camino if n] + [[x, 0, ("bus", fila, n)], [x, 0, ("t", i)]]
                b.abiertos[i] = [list(p) for p in camino]
            rieles.append(min(huecos, key=abs) if huecos else tira.der[2 * fila] + entre / 2)
            b.absorbe(tira)
        for riel in rieles[:-1]:
            b.ocupa(2 * fila, riel, riel)
            if fila == 0:
                b.ocupa(1, riel, riel)        # la bajada también pasa junto al nombre grande
        return b

    # ---------- lo que está arriba ----------
    def ordena_padres(self, ids):
        """El papá a la izquierda y la mamá a la derecha; si no, en el orden anotado."""
        return sorted(ids, key=lambda i: self.f.ella(i))[:2] if len(ids) > 1 else list(ids)

    def ascendencia(self, ids, fila):
        """Una pareja de abuelos con sus propios padres encima. Su unión queda en x = 0."""
        ids = self.ordena_padres(ids)
        lados = [0] if len(ids) == 1 else [-1, 1]
        ramas = []
        for i, lado in zip(ids, lados):
            b = self.unidad(i, fila, lado or -1, afuera=True, sin=ids)
            suyos = self.f.ascendientes.get(i)
            if suyos:
                arriba = self.ascendencia(suyos, fila - 1)
                b.abiertos[i] = [[0, 0, ("bus", fila, 0)], [0, 0, ("t", i)]]
                self.une(b, "descendencia", suyos, b, self.tronco_de(arriba, suyos, fila - 1))
                b.abiertos = {}
                b.absorbe(arriba)
            ramas.append(b)
        if len(ramas) == 2:
            minimo = (self.carta(ids[0])["w"] + self.carta(ids[1])["w"]) / 2 + self.e["pareja"]
            d = max([minimo] + [ramas[0].der[n] - ramas[1].izq[n] + self.e["entre_grupos"]
                                for n in ramas[0].der if n in ramas[1].izq and n < 2 * fila]) / 2
            ramas[0].mueve(-d).absorbe(ramas[1].mueve(d))
            ramas[0].ocupa(2 * fila, -d, d)
        return ramas[0]

    def tronco_de(self, b, ids, fila):
        """De dónde baja el trazo: de la unión de los dos, o de la única persona."""
        ids = self.ordena_padres(ids)
        if len(ids) < 2:
            x = b.personas[ids[0]][0]
            return [[x, 0, ("b", ids[0])], [x, 0, ("bus", fila + 1, 0)]]
        x1, x2 = (b.personas[i][0] for i in ids)
        x = (x1 + x2) / 2
        if self.son_pareja(*ids):
            b.trazos.append(("pareja", [ids[0]], [ids[1]], [[
                [x1, self.borde(ids[0]), ("c", fila, 0)], [x2, -self.borde(ids[1]), ("c", fila, 0)]]]))
            return [[x, 0, ("c", fila, 0)], [x, 0, ("bus", fila + 1, 0)]]
        # Dos abuelos o dos abuelas de la misma rama: son de esa rama, no necesariamente pareja.
        corchete = self.corchete(b, ids, fila, True)[1]
        b.trazos.append(("grupo", ids, [], [corchete]))
        return [[x, 0, corchete[1][2]], [x, 0, ("bus", fila + 1, 0)]]

    def son_pareja(self, a, b):
        return self.f.ella(a) != self.f.ella(b) or self.f.ancla.get(a) == b or self.f.ancla.get(b) == a or \
            self.f.papel(a) == "padre"

    def rama(self, p, lado, x, base):
        """El papá o la mamá con sus hermanos hacia afuera y sus propios padres encima."""
        b = self.unidad(p, -1, lado, afuera=True)
        b.mueve(x)
        b.abiertos[p] = [[x, 0, ("bus", -1, 0)], [x, 0, ("t", p)]]
        tios = self.f.tios_de.get(p, [])
        if tios:
            abiertos = b.abiertos
            solos = [t for t in tios if not self.tiene_hijos(t)]
            grupos = ([solos] if solos else []) + [[t] for t in tios if t not in solos]
            for g in grupos:
                pieza = self.camada(g, -1, lado, self.por_rama if len(solos) > 1 else None)
                base.sombra(b).arrima(pieza, lado, self.e["entre_grupos"])
                abiertos = {**abiertos, **pieza.abiertos}
                b.absorbe(pieza)
            b.abiertos = abiertos
        self.barra(b, -1)
        abuelos = self.f.ascendientes.get(p)
        if abuelos:
            arriba = self.ascendencia(abuelos, -2)
            xs = [c[0][0] for c in b.abiertos.values()]
            arriba.mueve(self.medio(xs))
            self.une(b, "descendencia", self.ordena_padres(abuelos), b, self.tronco_de(arriba, abuelos, -2))
            b.absorbe(arriba)
        elif tios:
            self.hermandad(b, p, -1)
        b.abiertos = {}
        return b

    def al_lado(self, base, medios, lado, x):
        """Pone a los medios hermanos junto a los hermanos, bajo el padre o la madre que está en 'x'.
        Devuelve la silueta de todos, para que los primos de ese lado queden más afuera."""
        if not medios:
            return base
        base.arrima(medios, lado, self.e["entre_grupos"], x - self.centro_barra(medios))
        silueta = base.sombra(self.derecho(medios, x, lado))
        silueta.ocupa(-1, x, x)
        return silueta

    def hermandad(self, b, i, fila):
        """Hermanos sin padres anotados: la barra que los une, sin nada que la cuelgue."""
        x = b.abiertos[i][0][0]
        otros = {j: c for j, c in b.abiertos.items() if j != i}
        b.trazos.append(("hermandad", [i], list(otros), [
            _limpia([[x, 0, ("t", i)], [x, 0, ("bus", fila, 0)]] + [list(p) for p in c]) for c in otros.values()]))

    def tiene_hijos(self, i):
        return any(self.f.hijos.get(j) for j in [i] + self.f.parejas.get(i, []))

    # ---------- de un grupo a otro ----------
    def corchete(self, b, ids, fila, abajo):
        """El corchete de un grupo, pegado a sus tarjetas: (centro, trazo)."""
        xs = [b.personas[i][0] for i in ids]
        x1, x2 = min(xs), max(xs)
        renglones = {b.personas[i][2] for i in ids}
        if len(renglones) > 1:
            return (x1 + x2) / 2, self.marco(b, ids, fila, abajo, renglones)
        if x2 - x1 < 1:
            return x1, []
        # Si alguien más está en medio, el corchete también pasa por debajo de su tarjeta.
        todos = tuple(i for i, p in b.personas.items() if p[1] == fila and x1 - .01 <= p[0] <= x2 + .01)
        nivel, punta = ("pie" if abajo else "cabeza", todos), ("puntas_pie" if abajo else "puntas_cabeza", todos)
        return (x1 + x2) / 2, [[x1, 0, punta], [x1, 0, nivel], [x2, 0, nivel], [x2, 0, punta]]

    def marco(self, b, ids, fila, abajo, renglones):
        """El corchete de un grupo en varios renglones: sus costados los abrazan todos.

        Pegado a un solo renglón, los demás parecerían otra generación, y suelta."""
        suyos = {j for i in ids for j in [i] + self.f.parejas.get(i, []) if b.personas.get(j, (0, None))[1] == fila}
        x1, x2 = (orilla(b.personas[i][0] for i in suyos) for orilla in (min, max))
        # De a uno por renglón, el tronco baja por el costado: hay que dejarle campo.
        aire = self.e["entre"] * (.8 if x2 - x1 > 1 else 1.6)
        izq = min(b.personas[i][0] - self.carta(i)["w"] / 2 for i in suyos) - x1 - aire
        der = max(b.personas[i][0] + self.carta(i)["w"] / 2 for i in suyos) - x2 + aire
        nivel = ("pie" if abajo else "cabeza", tuple(sorted(suyos)))
        for l in (l for t in b.trazos for l in t[3]):       # si ya tiene el otro medio marco, con sus mismos costados
            if len(l) == 4 and l[1][1] and l[1][2][1] == nivel[1]:
                (x1, izq), (x2, der) = l[1][:2], l[2][:2]
        # Entre un renglón y otro de la fila 0 cabe el nombre grande, que ocupa el nivel 1.
        for n in {2 * fila, 2 * fila + (1 if abajo else -1), 2 * fila + (not fila)}:
            b.ocupa(n, x1 + izq, x2 + der)
        punta = ("c", fila, min(renglones) if abajo else max(renglones))
        return [[x1, izq, punta], [x1, izq, nivel], [x2, der, nivel], [x2, der, punta]]

    def une_grupos(self, b, de, fila, a, fila_a):
        """Corchete bajo un grupo, corchete sobre el otro y un trazo entre los dos.

        Dice "estos son hijos de alguno de aquellos" sin señalar de quién."""
        x1, arriba = self.corchete(b, de, fila, True)
        x2, abajo = self.corchete(b, a, fila_a, False)
        if abs(x1 - x2) < 2 * self.e["esquina"] and (arriba or abajo):
            x1 = x2 = x2 if arriba else x1
        if arriba and abajo and arriba[1][1] and abajo[1][1]:
            self.empareja(b, arriba, abajo, fila, fila_a)
        inicio = ("pie", arriba[1][2][1]) if arriba else ("puntas_pie", tuple(de))
        final = ("cabeza", abajo[1][2][1]) if abajo else ("puntas_cabeza", tuple(a))
        tallo = [[x1, 0, inicio], [x1, 0, ("medio", fila_a)], [x2, 0, ("medio", fila_a)], [x2, 0, final]]
        b.trazos.append(("grupo", list(de), list(a), [_limpia(l) for l in (arriba, tallo, abajo) if l]))
        xs = [b.personas[i][0] for i in list(de) + list(a)]
        b.ocupa(2 * fila + 1, min(xs), max(xs))

    def empareja(self, b, arriba, abajo, fila, fila_a):
        """Dos marcos seguidos que por poco no miden lo mismo parecen un error: van al ancho del mayor."""
        for n, orilla in ((1, min), (2, max)):
            viejos = [sum(m[n][:2]) for m in (arriba, abajo)]
            if abs(viejos[0] - viejos[1]) >= self.e["entre"]:
                continue
            x, dx = orilla((m[n][:2] for m in (arriba, abajo)), key=sum)
            # El de arriba puede venir ya emparejado con el anterior: se corren todos.
            for l in [arriba, abajo] + [l for t in b.trazos if t[0] == "grupo" for l in t[3]]:
                for q in l:
                    if q[1] and any(abs(sum(q[:2]) - v) < .01 for v in viejos):
                        q[:2] = x, dx
            for nivel in range(2 * fila - 1, 2 * fila_a + 1):
                b.ocupa(nivel, x + dx, x + dx)

    def rotula(self, b, texto, fila):
        ids = [i for i, p in b.personas.items() if p[1] == fila]
        ancho = ancho_texto(texto, *self.e["rotulo"])
        primeros = [i for i in ids if b.personas[i][2] == 0]
        xs = [b.personas[i][0] for i in primeros]
        x = (min(xs) + max(xs)) / 2
        b.rotulos.append([texto, x, fila, ancho, primeros])
        b.ocupa(2 * fila - 1, x - ancho / 2, x + ancho / 2)
        b.ocupa(2 * fila, x - ancho / 2, x + ancho / 2)
        return b

    def grupo(self, ids, fila, texto=None, columnas=None):
        """Una camada suelta, sin barra que la reciba: o lleva rótulo o la une un corchete."""
        b = self.camada(ids, fila, columnas=columnas)
        # Sin barra, los caminos entre renglones no se dibujan.
        b.abiertos = {}
        b.izq.pop(2 * fila - 1), b.der.pop(2 * fila - 1)
        x1, x2 = b.izq[2 * fila], b.der[2 * fila]
        b.mueve(-(x1 + x2) / 2)
        return self.rotula(b, texto, fila) if texto else b

    # ---------- el árbol entero ----------
    def arbol(self):
        f, e = self.f, self.e
        libres = lambda *papeles: [i for i in f.con_papel(*papeles) if i not in f.ancla]
        yo = self.descendencia(0, 0)
        sueltos = []     # bloques que se acomodan al final, donde haya campo

        def baja(papel_de, papel_a, fila, texto):
            """Los nietos sin padre anotado: del grupo de los hijos, o aparte con su nombre."""
            ids = [i for i in libres(papel_a) if i not in f.padre and i not in yo.personas]
            if not ids:
                return
            de = [i for i, p in yo.personas.items() if f.papel(i) in papel_de and p[1] == fila - 1]
            hay = [i for i, p in yo.personas.items() if p[1] == fila]
            # Si falta alguno de los de arriba, el trazo diría que no puede ser hijo suyo; y un
            # nieto no cuelga de los hijastros solos, porque eso nadie lo ha dicho.
            if any(f.papel(i) != "hijastro" for i in de) and not hay and not any(i not in yo.personas for i in libres(*papel_de)):
                g = self.grupo(ids, fila)
                xs = [yo.personas[i][0] for i in de]
                g.mueve((min(xs) + max(xs)) / 2)
                yo.absorbe(g)
                self.une_grupos(yo, de, fila - 1, ids, fila)
            else:
                sueltos.append(self.grupo(ids, fila, texto))
        baja(("hijo", "hijastro"), "nieto", 2, "Nietos")
        baja(("nieto",), "bisnieto", 3, "Bisnietos")
        if self.sueltos_hijastros:
            sueltos.append(self.grupo(self.sueltos_hijastros, 1, "Hijastros"))

        # Los padres que van encima de la persona homenajeada: dos a lo sumo.
        padres = libres("padre")
        principales = self.ordena_padres(padres)
        if len(padres) > 1 and f.ella(principales[0]) == f.ella(principales[1]):
            el, ella = ([p for p in padres if f.ella(p) == s] for s in (False, True))
            principales = [el[0], ella[0]] if el and ella else padres[:2]
        otros = [p for p in padres if p not in principales]
        # Los medios hermanos bajan de uno solo de los dos. Si no hay más que uno anotado,
        # ese mismo trazo es el de todos y van con los hermanos.
        medios = libres("medio")
        de_uno = {p: [m for m in medios if f.padre.get(m) == p] for p in principales}

        # Hermanos, a los dos lados. Con sobrinos sin padre anotado van juntos,
        # para que el corchete pueda salir de todos.
        hermanos = libres("hermano") + (de_uno[principales[0]] if len(principales) == 1 else [])
        sobrinos = [i for i in libres("sobrino") if i not in f.padre]
        base, abiertos = yo, {0: [[0, 0, ("bus", 0, 0)], [0, 0, ("t", 0)]]}
        juntos = sobrinos and hermanos and not medios and not any(self.tiene_hijos(h) for h in hermanos)
        if hermanos:
            # Quien tiene hijos va afuera: así los sobrinos no empujan a nadie.
            hermanos = sorted(hermanos, key=self.tiene_hijos)
            if juntos or self.reparto:
                izq, der = (hermanos, []) if self.reparto <= 0 else ([], hermanos)
            else:
                pesa = [1 + len(f.parejas.get(h, ())) + sum(1 for j in [h] + f.parejas.get(h, []) for _ in f.hijos.get(j, ()))
                        for h in hermanos]
                extra = len(self.parejas(0)) if len(self.parejas(0)) != 2 else 0
                k = min(range(len(hermanos) + 1), key=lambda k: (abs(sum(pesa[:k]) - sum(pesa[k:]) - extra), -k))
                izq, der = hermanos[:k], hermanos[k:]
                if self.titulo_x and self.titulo_x[0] + self.titulo_x[1] > 1:
                    hermanos = hermanos[::-1]
                    k = min(range(len(hermanos) + 1), key=lambda k: (abs(sum(pesa[::-1][:k]) - sum(pesa[::-1][k:]) + extra), k))
                    izq, der = hermanos[:k], hermanos[k:]
            izq = izq[::-1] if any(map(self.tiene_hijos, izq)) else izq
            for ids, lado in ((izq, -1), (der, 1)):
                if not ids:
                    continue
                b = self.camada(ids, 0, lado)
                suyos = b.abiertos
                if juntos:
                    b.abiertos = {}
                    g = self.grupo(sobrinos, 1)
                    xs = [b.personas[i][0] for i in ids]
                    b.absorbe(g.mueve((min(xs) + max(xs)) / 2))
                    self.une_grupos(b, ids, 0, sobrinos, 1)
                    b.abiertos = suyos
                yo.arrima(b, lado, e["entre_grupos"])
                abiertos.update(suyos)
                b.abiertos = {}
                base = base.absorbe(b) if base is not yo else _Bloque().absorbe(yo).absorbe(b)
        if sobrinos and not juntos:
            sueltos.append(self.grupo(sobrinos, 1, "Sobrinos"))
        sin_lado = [m for m in medios if m not in f.padre]
        if sin_lado:
            # Nadie ha dicho por parte de quién: van aparte. De uno solo ya lo dice su tarjeta.
            sueltos.append(self.grupo(sin_lado, 0, "Medios hermanos" if len(sin_lado) > 1 else None))

        # Padres, cada uno con su rama. Se separan lo que pidan los abuelos.
        ramas, camadas = [], {}
        if len(principales) == 2:
            d = (self.carta(principales[0])["w"] + self.carta(principales[1])["w"]) / 4 + e["pareja"] / 2
            camadas = {p: self.camada(de_uno[p], 0, lado) for p, lado in zip(principales, (-1, 1)) if de_uno[p]}
            for _ in range(12):
                ramas = [self.rama(p, lado, lado * d, self.al_lado(base, camadas.get(p), lado, lado * d))
                         for p, lado in zip(principales, (-1, 1))]
                encima = max(ramas[0].der[n] + (self.claro if self.claro and n == -4 else e["entre_grupos"]) - ramas[1].izq[n]
                             for n in ramas[0].der if n in ramas[1].izq and n != -2)
                if encima <= .5:
                    break
                d += encima / 2
        elif principales:
            ramas = [self.rama(principales[0], 1 if f.ella(principales[0]) else -1, 0, base)]
        todo = _Bloque().absorbe(base)
        for r in ramas + list(camadas.values()):
            todo.absorbe(r)
        for p, camada in camadas.items():
            # Su barra va más arriba que la de los hermanos: son dos trazos, no uno.
            tronco = self.tronco_de(todo, [p], -1)
            for punto in (q for camino in [tronco, *camada.abiertos.values()] for q in camino if q[2] == ("bus", 0, 0)):
                punto[2] = ("codo", 0, 0)
            self.une(todo, "descendencia", [p], camada, tronco)
        todo.abiertos = abiertos
        if principales:
            de = principales
            tronco = self.tronco_de(todo, de, -1)
            self.une(todo, "descendencia", de, todo, tronco)
        elif len(abiertos) > 1:
            self.barra(todo, 0)
            self.hermandad(todo, 0, 0)
        todo.abiertos = {}
        if otros:
            sueltos.append(self.grupo(otros, -1, "Padres"))

        # Abuelos sin rama anotada: del grupo de los abuelos al de los padres.
        def sube(papel_de, papel_a, fila, texto):
            ids = [i for i in libres(papel_de) if i not in todo.personas]
            if not ids:
                return
            con_tios = [i for i in ids if self.tiene_hijos(i)]
            hay = [i for i, p in todo.personas.items() if p[1] == fila]
            de = [i for i, p in todo.personas.items() if f.papel(i) == papel_a and p[1] == fila + 1]
            if (de and not hay and not con_tios and not any(map(f.tios_de.get, de))
                    and not any(i not in todo.personas for i in libres(papel_a))):
                g = self.grupo(ids, fila, columnas=max(4, self.columnas))
                xs = [todo.personas[i][0] for i in de]
                g.mueve((min(xs) + max(xs)) / 2)
                todo.absorbe(g)
                self.une_grupos(todo, ids, fila, de, fila + 1)
            else:
                sueltos.append(self.grupo(ids, fila, texto))
        sube("abuelo", "padre", -2, "Abuelos")
        sube("bisabuelo", "abuelo", -3, "Bisabuelos")

        ya = lambda: set(todo.personas) | {i for b in sueltos for i in b.personas}
        tios = [i for i in libres("tio") if i not in ya()]
        primos = [i for i in libres("primo") if i not in f.padre]
        if tios:
            g = self.grupo(tios, -1, "Tíos")
            if primos and not any(self.tiene_hijos(t) for t in f.con_papel("tio")) and not f.tios_de:
                h = self.grupo(primos, 0)
                xs = [g.personas[i][0] for i in tios]
                g.absorbe(h.mueve((min(xs) + max(xs)) / 2))
                self.une_grupos(g, tios, -1, primos, 0)
                primos = []
            sueltos.append(g)
        if primos:
            sueltos.append(self.grupo(primos, 0, "Primos"))
        padrastros = [i for i in libres("padrastro") if i not in ya()]
        if padrastros:
            sueltos.append(self.grupo(padrastros, -1, "Padrastros" if len(padrastros) > 1 else None))

        # Los grupos sueltos, donde dejen el dibujo más parejo.
        for g in sueltos:
            if not any(n in todo.izq for n in g.izq if n % 2 == 0):
                todo.absorbe(g)
                continue
            x1, x2 = todo.extremos()
            opciones = []
            for lado in (-1, 1):
                antes = g.extremos()[0]
                todo.arrima(g, lado, e["entre_grupos"])
                a1, a2 = g.extremos()
                opciones.append((max(x2, a2) - min(x1, a1), lado))
                g.mueve(antes - a1)
            peso = lambda lado: (round(opciones[0 if lado < 0 else 1][0] / 40), (x2 if lado > 0 else -x1))
            todo.absorbe(todo.arrima(g, min((-1, 1), key=peso), e["entre_grupos"]))

        # Todo lo que haya quedado sin sitio por un dato raro va con las personas cercanas.
        politica = [i for i in libres(*POLITICA) if i not in ya()]
        faltan = [i for i in f.gente if i not in ya() and i not in politica
                  and f.ancla.get(i) not in politica]
        return todo, [(t, ids) for t, ids in (("Familia política", politica), ("Personas cercanas", faltan)) if ids]


# ==========================================
# 4. COMPOSICIÓN
# ==========================================
def _alturas(c, bloque, e, fy, fx=1):
    """Convierte filas y renglones en alturas. Devuelve la función que las resuelve."""
    filas = {}
    for i, (x, fila, n) in bloque.personas.items():
        k = c.carta(i)
        arriba, abajo = filas.setdefault(fila, {}).get(n, (0, 0))
        filas[fila][n] = (max(arriba, k["ry"] + k["aro"]), max(abajo, k["ry"] + k["texto"]))
    alto_yo = 0
    if 0 in bloque.personas and c.titulo["partes"]:
        k, h = c.carta(0), c.titulo["h"]
        arriba, abajo = filas[0][0]
        if c.sitio == "lado":
            filas[0][0] = (max(arriba, h / 2), max(abajo, h / 2))
            c.titulo_y = -h / 2
        else:
            # El nombre va bajo el retrato; si pasa por debajo de alguien más, después de su tarjeta.
            c.titulo_y = k["ry"] + k["texto"] + e["tras_titulo"]
            x1, x2 = (bloque.personas[0][0] * fx + x for x in c.titulo_x)
            for i, (x, fila, n) in bloque.personas.items():
                w = c.carta(i)["w"] / 2
                if i and (fila, n) == (0, 0) and x * fx - w < x2 and x * fx + w > x1:
                    c.titulo_y = max(c.titulo_y, c.carta(i)["ry"] + c.carta(i)["texto"] + e["tras_titulo"] * .7)
            alto_yo = c.titulo_y + h
            filas[0][0] = (arriba, max(abajo, alto_yo))
    con_rotulo = {r[2] for r in bloque.rotulos}
    carriles = {}
    for ref in (p[2] for t in bloque.trazos for l in t[3] for p in l if p[2][0] == "codo"):
        carriles[ref[1]] = max(carriles.get(ref[1], 0), ref[2])
    con_barra = {bloque.personas[t[1][0]][1] for t in bloque.trazos if t[0] == "hermandad"}
    hueco, sub = e["hueco"] * fy, e["hueco_renglon"] * (1 + (fy - 1) / 2)
    carril = e["esquina"] * .8
    centro, techo, y = {}, {}, 0
    for k, fila in enumerate(sorted(filas)):
        if k:
            y += hueco + carriles.get(fila, 0) * carril
        else:       # lo que sobresale por encima de la primera fila también ocupa papel
            y = max((fila in con_rotulo) * e["rotulo"][1] * 1.7, (fila in con_barra) * (hueco * .36 + 2))
        techo[fila] = y
        for n in sorted(filas[fila]):
            if n:
                y += sub
            arriba, abajo = filas[fila][n]
            centro[fila, n] = y + arriba
            y += arriba + abajo

    def cabeza(i):
        _, fila, n = bloque.personas[i]
        return centro[fila, n] - c.carta(i)["ry"] - (c.carta(i)["aro"] or 1)

    def pie(i):
        _, fila, n = bloque.personas[i]
        return centro[fila, n] + c.carta(i)["ry"] + c.carta(i)["texto"]

    def altura(ref):
        tipo, quien = ref[0], ref[1]
        if tipo == "c":
            return centro[quien, ref[2]]
        if tipo == "t":
            return cabeza(quien)
        if tipo == "b":
            return (pie(quien) if quien else max(pie(0), centro[0, 0] + alto_yo)) + 8
        if tipo in ("pie", "puntas_pie"):
            return max(map(pie, quien)) + 7 + (hueco * .14 if tipo == "pie" else 0)
        if tipo in ("cabeza", "puntas_cabeza"):
            return min(map(cabeza, quien)) - 6 - (hueco * .14 if tipo == "cabeza" else 0)
        if tipo == "rotulo":        # con o sin aro, a la misma altura que los demás rótulos de la fila
            return min(cabeza(i) + (c.carta(i)["aro"] or 1) for i in quien) - e["aro"]
        if tipo == "bus" and ref[2]:
            return centro[quien, ref[2]] - filas[quien][ref[2]][0] - sub * .42
        if tipo == "codo":
            return techo[quien] - hueco * .6 - carril * ref[2]
        return techo[quien] - hueco * {"bus": .36, "medio": .5}[tipo]
    return altura, centro, y


def _encabezado(familia, e):
    return str(familia.gente[0].get("encabezado") or "").strip() if e["encabezado"] else ""


def _ocupado(personas, rotulos, trazos, titulo, e):
    """Hasta dónde baja lo ya puesto: (desde, hasta, borde de abajo)."""
    salida = [(p["x"] - p["w"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"]) for p in personas]
    salida += [(r["x"] - r["w"] / 2, r["x"] + r["w"] / 2, r["y"]) for r in rotulos]
    for r in titulo:
        x = r["x"] - r["w"] * {"inicio": 0, "medio": .5, "fin": 1}[r["ancla"]]
        salida.append((x, x + r["w"], r["y"] + r["cuerpo"] * .28))
    for t in trazos:
        for l in t["puntos"]:
            salida += [(min(a[0], b[0]), max(a[0], b[0]), max(a[1], b[1])) for a, b in zip(l, l[1:])]
    return salida


def _compone(familia, e, columnas, por_rama, variante, cartas, proporcion=None, meta=1.25):
    c = _Compositor(familia, e, columnas, por_rama, variante, cartas)
    bloque, bandas = c.arbol()

    def pinta(fx, fy):
        altura, centro, alto = _alturas(c, bloque, e, fy, fx)
        x0 = bloque.personas[0][0] * fx
        # El aro puede salirse de una tarjeta angosta, y no puede salirse del papel.
        x1 = min(p[0] * fx - max(c.carta(i)["w"] / 2, c.borde(i)) for i, p in bloque.personas.items())
        x2 = max(p[0] * fx + max(c.carta(i)["w"] / 2, c.borde(i)) for i, p in bloque.personas.items())
        if c.titulo_x:
            x1, x2 = min(x1, x0 + c.titulo_x[0]), max(x2, x0 + c.titulo_x[1])
        for r in bloque.rotulos:
            x1, x2 = min(x1, r[1] * fx - r[3] / 2), max(x2, r[1] * fx + r[3] / 2)
        for t in bloque.trazos:
            for x, dx, _ in (p for l in t[3] for p in l):
                x1, x2 = min(x1, x * fx + dx - 2), max(x2, x * fx + dx + 2)
        personas = [_persona(familia, e, i, c.carta(i), x * fx, centro[fila, n], fila, "arbol")
                    for i, (x, fila, n) in bloque.personas.items()]
        rotulos = [{"texto": t, "x": x * fx, "y": altura(("rotulo", ids)) - e["rotulo"][1] * .7, "w": w}
                   for t, x, _, w, ids in bloque.rotulos]
        trazos = [{"tipo": t[0], "de": t[1], "a": t[2],
                   "puntos": [[[x * fx + dx, altura(ref)] for x, dx, ref in l] for l in t[3]]} for t in bloque.trazos]
        titulo = _pinta_titulo(c, e, x0, centro[0, 0])
        cabeza = _encabezado(familia, e)
        if cabeza:
            # Entre las dos parejas de abuelos si cabe; si no, encima de todo.
            fuente, cuerpo = e["encabezado"]
            w = ancho_texto(cabeza, fuente, cuerpo)
            arriba = min(p["fila"] for p in personas)
            fila = sorted((p["x"], p["w"]) for p in personas if p["fila"] == arriba) if arriba < 0 else []
            claros = [((a[0] + a[1] / 2 + b[0] - b[1] / 2) / 2, b[0] - b[1] / 2 - a[0] - a[1] / 2) for a, b in zip(fila, fila[1:])]
            pasa = lambda x: any(t["tipo"] == "pareja" and min(p[0] for p in l) < x < max(p[0] for p in l) and
                                 l[0][1] < centro[arriba, 0] + 1 for t in trazos for l in t["puntos"])
            x, libre = max([c for c in claros if not pasa(c[0])] or [(0, 0)], key=lambda c: c[1])
            if libre > w * 1.25:
                y = centro[arriba, 0] + cuerpo * .25
            else:
                corre = cuerpo * 2.1
                for p in personas:
                    p["y"] += corre
                    p["cy"] += corre
                for r in rotulos + titulo + [l for p in personas for l in p["textos"]]:
                    r["y"] += corre
                for t in trazos:
                    for l in t["puntos"]:
                        for punto in l:
                            punto[1] += corre
                alto += corre
                # Al centro del papel; si la persona homenajeada está casi ahí, sobre su eje.
                x, y = (x1 + x2) / 2, cuerpo * .82
                x = x0 if abs(x - x0) < (x2 - x1) * .04 else x
            titulo.append({"tipo": "encabezado", "texto": cabeza, "x": x, "y": y, "w": w, "ancla": "medio",
                           "fuente": fuente, "cuerpo": cuerpo, "aire": 0})
        # Familia política y personas cercanas: en una esquina libre o debajo del árbol.
        for texto, ids in bandas:
            pieza = _banda if texto == "Personas cercanas" else _banda_en_tarjetas
            estorba = _ocupado(personas, rotulos, trazos, titulo, e)
            opciones = {}
            # En la familia política cada pareja viene con quien la ancla: se cuentan los dos.
            total = len(ids) if pieza is _banda else sum(1 + len(c.parejas(i)) for i in ids)
            for cuantos in sorted({min(n, total) for n in (1, 2, 3, 4, 6, 8)}):
                tope = max(x2 - x1, e["ancho"][1] * 2.6)
                b = pieza(familia, c, e, texto, ids, cuantos, tope)
                w, h = b[0], b[1]
                for sitio, x in (("medio", (x1 + x2 - w) / 2), ("izq", x1), ("der", x2 - w)):
                    aire = e["entre_grupos"]
                    piso = max([y2 for a1, a2, y2 in estorba if a1 < x + w + aire and a2 > x - aire] + [0])
                    pide = piso + e["hueco"] * .7 + h
                    ancho, fin = max(x2, x + w) - min(x1, x), max(alto, pide)
                    # En una esquina, pegado al borde de abajo; centrado, debajo de todo.
                    peso = max(ancho / meta, fin) + (0 if sitio != "medio" else e["hueco"] * .2) + (cuantos == 1 and total > 2) * e["hueco"]
                    opciones[round(peso, 1), cuantos * -1, sitio] = (b, x, fin - h, fin)
            b, x, y, alto = opciones[min(opciones)]
            x1, x2 = min(x1, x, *(x + p["cx"] - p["r"] - p["aro"] for p in b[2])), max(x2, x + b[0], *(x + p["cx"] + p["r"] + p["aro"] for p in b[2]))
            for p in b[2]:
                p.update(x=p["x"] + x, cx=p["cx"] + x, y=p["y"] + y, cy=p["cy"] + y)
                for l in p["textos"]:
                    l.update(x=l["x"] + x, y=l["y"] + y)
            for r in b[3]:
                r.update(x=r["x"] + x, y=r["y"] + y)
            for t in b[4]:
                t["puntos"] = [[[a + x, d + y] for a, d in l] for l in t["puntos"]]
            personas += b[2]
            rotulos += b[3]
            trazos += b[4]
        return x1, x2, alto, personas, rotulos, trazos, titulo

    fx = fy = 1.0
    salida = pinta(1, 1)
    if proporcion:
        # El dibujo se abre un poco para llenar el papel, sin tocar el tamaño de nadie.
        for _ in range(3):
            falta = proporcion * salida[2] / (salida[1] - salida[0])
            if falta > 1.01:
                fx = min(1.3, fx * falta)
            elif falta < .99:
                fy = min(1.7, fy * (1 + (1 / falta - 1) * 2))
            salida = pinta(fx, fy)
    return salida


def _pinta_titulo(c, e, x0, cy):
    """Nombre, fechas y dedicatoria, ya con su sitio."""
    t, salida = c.titulo, []
    if not t["partes"]:
        return salida
    x1, x2 = (x0 + x for x in c.titulo_x)
    centrado = abs(c.titulo_x[0] + c.titulo_x[1]) < .01
    for tipo, texto, y, cuerpo in t["partes"]:
        fuente = {"nombre": e["titulo"][0], "fechas": e["titulo_fechas"][0]}.get(tipo, e["dedicatoria"][0])
        aire = e["titulo"][3] * cuerpo if tipo == "nombre" else 0
        al_lado = tipo == "frase_al_lado"
        ancla = "fin" if al_lado else "medio" if centrado and not any(p[0] == "frase_al_lado" for p in t["partes"]) or \
            centrado and tipo == "nombre" else "inicio"
        salida.append({"tipo": "dedicatoria" if al_lado or tipo == "frase" else tipo, "texto": texto,
                       "x": {"fin": x2, "medio": (x1 + x2) / 2, "inicio": x1}[ancla], "y": cy + c.titulo_y + y,
                       "w": ancho_texto(texto, fuente, cuerpo, aire), "ancla": ancla, "fuente": fuente, "cuerpo": cuerpo, "aire": aire})
    return salida


def _banda(familia, c, e, texto, ids, cuantos, tope):
    """Las personas cercanas: retrato pequeño con el nombre al lado, en columnas.

    Devuelve ancho, alto, personas, rótulos y trazos, medidos desde su esquina."""
    r = e["retrato"]["mini"]
    fuente, cuerpo, inter = e["nombre"]["mini"]
    separa = r * .55
    pasos = {"nombre": inter, "relacion": e["relacion"][2], "fechas": e["fechas"][2]}
    fichas = []
    for i in ids:
        p = familia.gente[i]
        lineas = partir(p.get("nombre"), fuente, cuerpo, e["ancho_mini"])
        memoria = _memoria(p)
        filas = [("nombre", l) for l in lineas] + [("relacion", l) for l in partir(p.get("relacion"), *e["relacion"][:2], e["ancho_mini"])] + \
            ([("fechas", memoria)] if memoria else [])
        medida = lambda t: e[t][:2] if t != "nombre" else (fuente, cuerpo)
        filas = [(t, l, medida(t)) for t, l in filas]
        fichas.append((i, p, lineas, fallecido(p), filas, 2 * r + separa + max([ancho_texto(l, *m) for _, l, m in filas] + [0])))
    personas, y = [], e["rotulo"][1] * 1.7
    anchos = [max(f[5] for f in fichas[k::cuantos]) for k in range(cuantos)]
    while sum(anchos) + e["entre_grupos"] * (cuantos - 1) > tope and cuantos > 1:
        cuantos -= 1
        anchos = [max(f[5] for f in fichas[k::cuantos]) for k in range(cuantos)]
    for n in range(0, len(fichas), cuantos):
        renglon, x = fichas[n:n + cuantos], 0
        alto = max([2 * (r + e["aro"])] + [sum(pasos[t] for t, _, _ in f[4]) for f in renglon])
        for (i, p, lineas, fallecio, filas, w), columna in zip(renglon, anchos):
            cy = y + alto / 2
            renglon_y, textos = cy - sum(pasos[t] for t, _, _ in filas) / 2 - inter * .27, []
            for tipo, l, (f, tam) in filas:
                renglon_y += pasos[tipo]
                textos.append({"tipo": tipo, "texto": l, "x": x + 2 * r + separa, "y": renglon_y, "ancla": "inicio",
                               "fuente": f, "cuerpo": tam, "aire": 0})
            personas.append({"id": i, "x": x + w / 2, "y": y, "w": w, "h": alto, "r": r, "ry": r, "aro": e["aro"] if fallecio else 0, "cx": x + r, "cy": cy,
                             "lineas": lineas, "relacion": p.get("relacion") or "", "fallecio": fallecio, "fila": None,
                             "grupo": p["papel"] or "cercanos", "nivel": "mini", "textos": textos})
            x += columna + e["entre_grupos"]
        y += alto + e["entre"] * 1.2
    ancho, w = sum(anchos) + e["entre_grupos"] * (len(anchos) - 1), ancho_texto(texto, *e["rotulo"])
    return max(ancho, w), y - e["entre"] * 1.2, personas, [{"texto": texto, "x": w / 2, "y": e["rotulo"][1] * .72, "w": w}], []


def _banda_en_tarjetas(familia, c, e, texto, ids, cuantos, tope):
    """La familia política, que sí puede traer parejas unidas entre sí."""
    paso = max(c.carta(i)["w"] for i in ids) + e["entre"]
    b = c.grupo(ids, 9, texto, columnas=max(1, min(cuantos, int((tope + e["entre"]) // paso))))
    a1, a2 = b.extremos()
    b.mueve(-a1)
    altura, centro, h = _alturas(c, b, e, 1)
    w, x = b.rotulos[0][3], b.rotulos[0][1]
    return (a2 - a1, h, [_persona(familia, e, i, c.carta(i), x, centro[9, n], None, "cercanos") for i, (x, _, n) in b.personas.items()],
            [{"texto": texto, "x": x, "y": e["rotulo"][1] * .72, "w": w}],
            [{"tipo": t[0], "de": t[1], "a": t[2], "puntos": [[[x + dx, altura(ref)] for x, dx, ref in l] for l in t[3]]} for t in b.trazos])


def _persona(familia, e, i, k, x, cy, fila, grupo):
    p = familia.gente[i]
    fuentes = {"nombre": e["nombre"].get(k["nivel"], (None, 0))[:2], "relacion": e["relacion"][:2], "fechas": e["fechas"][:2]}
    return {"id": i, "x": x, "y": cy - k["ry"], "w": k["w"], "h": 2 * k["ry"] + k["texto"],
            "r": k["r"], "ry": k["ry"], "aro": k["aro"], "cx": x, "cy": cy, "lineas": k["lineas"], "relacion": p.get("relacion") or "",
            "fallecio": k["fallecio"], "fila": fila, "grupo": p["papel"] or grupo, "nivel": k["nivel"],
            "textos": [{"tipo": t, "texto": l, "x": x, "y": cy + k["ry"] + y, "ancla": "medio", "fuente": fuentes[t][0],
                        "cuerpo": fuentes[t][1], "aire": 0}
                       for t, l, y in k["textos"]]}


def _lineas(trazos, radio):
    """El dibujo de los trazos, con cada tramo una sola vez.

    Los hijos de una misma unión comparten tronco y barra: pintados uno encima
    de otro se verían más gruesos. Cuatro números son una recta y seis, una
    esquina: principio, vértice y final."""
    rectas, esquinas = {}, {}

    def recta(a, b):
        eje = 0 if abs(a[0] - b[0]) < .02 else 1        # 0: vertical, 1: horizontal
        rectas.setdefault((eje, round(a[eje], 1)), []).append((a[eje], *sorted((a[1 - eje], b[1 - eje]))))

    todos = [l for t in trazos for l in t["puntos"]]
    # Si de una esquina arranca otro trazo, el tramo que le sigue derecho no se redondea.
    llegan = {}
    for l in todos:
        for a, b in ((l[0], l[1]), (l[-1], l[-2])):
            llegan.setdefault(tuple(a), []).append(b)
    enfrente = lambda a, b, d: all(abs((a[k] > b[k] + .02) - (a[k] < b[k] - .02) + (d[k] > b[k] + .02) - (d[k] < b[k] - .02)) == 0 for k in (0, 1))
    for puntos in todos:
        desde = puntos[0]
        for a, b, c in zip(puntos, puntos[1:], puntos[2:]):
            la, lc = (abs(p[0] - b[0]) + abs(p[1] - b[1]) for p in (a, c))
            r = min(radio, la / 2, lc / 2)
            if r < .5:
                recta(desde, b)
                desde = b
                continue
            p, q = ([round(b[k] + (o[k] - b[k]) * r / largo, 2) for k in (0, 1)] for o, largo in ((a, la), (c, lc)))
            recta(desde, p)
            esquinas[tuple(p + list(b) + q)] = None
            for d in llegan.get(tuple(b), ()):
                if enfrente(a, b, d):
                    recta(p, b)
                elif enfrente(c, b, d):
                    recta(b, q)
            desde = q
        recta(desde, puntos[-1])
    salida = []
    for (eje, _), tramos in rectas.items():
        tramos.sort(key=lambda t: t[1:])
        junto = list(tramos[0])
        for fijo, a, b in tramos[1:] + [(None, float("inf"), 0)]:
            if a <= junto[2] + .02:
                junto[2] = max(junto[2], b)
                continue
            if junto[2] - junto[1] > .01:
                f, x, y = junto
                salida.append([f, x, f, y] if eje == 0 else [x, f, y, f])
            junto = [fijo, a, b]
    return salida + [list(q) for q in esquinas]


def componer(homenajeado, familiares, proporcion=None, estilo="pantalla", estirar=True, qepd=True):
    """Compone el árbol. 'proporcion' es ancho/alto del papel; sin ella, algo apaisado.
    Sin 'qepd', quien ya murió lleva solo sus años, si los hay, y su aro.

    Devuelve medidas en las unidades del estilo; quien pinta las escala. De cada
    persona da el retrato (cx, cy, r, ry), la tarjeta (x, y, w, h) y sus renglones.
    """
    e = ESTILOS[estilo] if isinstance(estilo, str) else estilo
    if not qepd:
        familiares = [dict(f, qepd=False) for f in familiares]
    familia = _Familia(homenajeado, familiares)
    meta = proporcion or 1.25
    holgado = e["holgado"] / meta ** .5
    cartas, notas = {}, {}
    titulos = _titulos(familia.gente[0], e)
    parejas = len(familia.con_papel("pareja"))
    a_la_izquierda = parejas or familia.con_papel("hermano", "medio")

    def nota(op):
        if op in notas:
            return notas[op]
        sitio, n, corrida, reparto, columnas, por_rama, claro = op
        if por_rama > columnas:
            return float("inf")
        r = _compone(familia, e, columnas, por_rama, (sitio, titulos[n], corrida, reparto, claro), cartas, meta=meta)
        # Cuánto habría que encogerlo para que quepa: entre menos, más grandes se ven.
        # El otro lado también cuenta un poco: un dibujo recogido deja mejor margen.
        a, b = (r[1] - r[0]) / meta, r[2]
        v = .82 * max(a, b) + .18 * min(a, b)
        # Lo que ya cabe a su tamaño más grande no gana nada con apretarse.
        v = max(v, (v + 5 * holgado) / 6)
        # Una columna de a uno se lee como lista; solo si de verdad hace falta.
        v *= 1 + (.12 if por_rama == 1 else 0) + (.05 if columnas == 2 else 0) + .035 * titulos[n]["paso"] + .1 * (titulos[n]["renglones"] == 3)
        # La persona homenajeada, cerca del centro.
        yo = next(p for p in r[3] if p["id"] == 0)["x"]
        if sitio == "lado":
            yo += c_titulo(titulos[n])
            v *= (1 if a_la_izquierda else 1.3) + .03 * (titulos[n]["renglones"] == 1)
        v *= 1 + .35 * abs(yo - (r[0] + r[1]) / 2) / (r[1] - r[0])
        notas[op] = v
        return v

    c_titulo = lambda t: (t["w"] + e["junto"]) / 2
    cabeza = _encabezado(familia, e)
    claro = ancho_texto(cabeza, *e["encabezado"]) * 1.35 if cabeza and len(set(map(
        lambda p: bool(familia.ascendientes.get(p)), familia.con_papel("padre")[:2])) & {True}) else 0
    mejor = None
    for sitio in e["sitios"]:
        if sitio == "lado" and (parejas == 2 or not titulos[0]["w"]):
            continue
        op = (sitio, 0, 0, -1 if sitio == "lado" else 0, 4, 3, claro)
        for _ in range(3):
            antes = op
            for eje, valores in (((4, 5), [(a, b) for a in (2, 3, 4, 5, 6, 8, 10) for b in (1, 2, 3, 4, 6)]),
                                 ((1,), [(n,) for n in range(len(titulos))]),
                                 ((6,), sorted({(claro,), (0,)}, reverse=True)),
                                 ((2, 3), [(a, b) for a in (0, .5, 1) for b in ((-1,) if sitio == "lado" else (0, -1, 1))])):
                def con(v):
                    nueva = list(op)
                    for donde, valor in zip(eje, v):
                        nueva[donde] = valor
                    return tuple(nueva)
                candidata = min((con(v) for v in valores), key=nota)
                if nota(candidata) < nota(op) - .5:
                    op = candidata
            if op == antes:
                break
        if mejor is None or nota(op) < nota(mejor):
            mejor = op
    sitio, n, corrida, reparto, columnas, por_rama, claro = mejor
    x1, x2, alto, personas, rotulos, trazos, titulo = _compone(
        familia, e, columnas, por_rama, (sitio, titulos[n], corrida, reparto, claro), cartas, proporcion if estirar else None, meta)
    r2 = lambda v: round(v, 2)
    for p in personas:
        p.update(x=r2(p["x"] - x1), cx=r2(p["cx"] - x1), y=r2(p["y"]), cy=r2(p["cy"]), w=r2(p["w"]), h=r2(p["h"]))
        for l in p["textos"]:
            l.update(x=r2(l["x"] - x1), y=r2(l["y"]))
    for r in rotulos + titulo:
        r.update(x=r2(r["x"] - x1), y=r2(r["y"]), w=r2(r["w"]))
    for t in trazos:
        t["puntos"] = [[[r2(x - x1), r2(y)] for x, y in l] for l in t["puntos"]]
    return {"ancho": r2(x2 - x1), "alto": r2(alto), "personas": personas, "rotulos": rotulos, "trazos": trazos,
            "lineas": _lineas(trazos, e["esquina"]), "titulo": titulo, "variante": list(mejor)}
