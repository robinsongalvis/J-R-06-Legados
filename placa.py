"""La placa con el código QR, dibujada en milímetros reales, para el sitio: solo Python.

compone() reparte la placa y la devuelve en manchas de un color. De esas mismas manchas salen la vista, el PDF y las
imágenes: lo que la familia ve es lo que se fabrica. La mitad de abajo (código, instrucción y dirección) queda igual
tenga el nombre que tenga; lo que se acomoda es el campo de arriba.

El dibujo lo aprobó el dueño y no se cambia. compara_aprobada.py revisa que siga siendo el mismo.
"""
import html
import itertools
import math
import re
import struct
import unicodedata
import zlib
from collections import defaultdict, namedtuple
from functools import lru_cache

import cuadro
import placa_adornos as adornos
import placa_codigo as codigo
import placa_letras as letras

# Las letras. El número es el peso: 0 la regular, 1 la negrilla.
NOMBRE, ANOS, FRASE, SECA = "crimson:0.5", "crimson:0.25", "crimsoni", "interf:0.4"
DORADO = "#8A6A34"              # el dorado viejo de la lámina, un punto más oscuro que el de la foto: es el que se imprime
LARGO_FRASE = 80

# muestra: el color del metal en la pantalla. Al taller, lo que se graba le llega sin fondo.
Aspecto = namedtuple("Aspecto", "titulo material fondo letra adorno filete capsula lamina tamanos muestra", defaults=(None,))
ASPECTOS = {
    "clara": Aspecto("Clara", "Porcelana crema", "#F5EFE4", "#000000", DORADO, DORADO, DORADO, None, ("lapida", "piso")),
    # En la oscura las letras y la lámina son lo mismo: la porcelana clara que el fondo negro deja sin tapar.
    "oscura": Aspecto("Oscura", "Porcelana con fondo negro", "#17191A", "#F5EFE4", "#F5EFE4", None, "#F5EFE4", "#F5EFE4", ("lapida", "piso")),
    "grabar": Aspecto("Grabada", "Acero cepillado", None, "#000000", "#000000", None, "#000000", None, ("lapida", "piso"), "#E3E3DF"),
    # De pie, el celular no alcanza a leer el código de la chica: la del piso se ofrece solo en la grande.
    "piso": Aspecto("Para el piso", "Porcelana blanca", "#F7F6F3", "#000000", DORADO, "#000000", "#000000", None, ("piso",)),
}

# Todo en milímetros. Las alturas de letra son las de la mayúscula (o la cifra). claro_gordo es lo que se le da por
# lado a lo claro sobre negro: el esmalte se corre hacia adentro del trazo, y por debajo de 0,4 mm lo tapa.
Medidas = namedtuple("Medidas", """ancho alto radio filete filete_radio filete_grueso
    codigo codigo_oscura
    nombre anos frase instruccion direccion
    renglon capsula capsula_ancho capsula_grueso capsula_abajo capsula_aire
    ramita raya raya_grueso raya_aire eslabon eslabon_grueso
    techo orilla claro_gordo ramita_gorda""")
TAMANOS = {
    "lapida": Medidas(90, 120, 4, 3.6, 3.6, .4,
                      42, 40,
                      6.2, 3.1, 3.25, 2.7, 2.7,
                      3.95, 6.2, 77.4, .35, 6, 2.9,
                      5.9, 16.2, .35, 2.4, 3.75, .43,
                      7.9, 9, .085, .09),
    "piso": Medidas(110, 150, 5, 4.2, 4.4, .5,
                    54, 51.8,
                    7.6, 3.8, 4.05, 3.4, 3.3,
                    5, 7.5, 94.6, .4, 7, 3.45,
                    7.2, 19.8, .4, 3, 4.6, .52,
                    9.6, 11, .05, .06),
}
# La oscura tiene dos aires de más, los que separan la lámina clara de la frase y de la instrucción. Salen del nombre
# y de lo que sobra arriba, donde no hay filete; el código no se toca.
TAMANOS_OSCURA = {
    "lapida": TAMANOS["lapida"]._replace(nombre=5.5, anos=2.95, frase=3.1, capsula=6, capsula_aire=2.8, ramita=4.9, ramita_gorda=.1, techo=7.1),
    "piso": TAMANOS["piso"]._replace(nombre=6.7, frase=3.85, anos=3.75, capsula=7.4, ramita=6.2, ramita_gorda=.08, techo=8.35),
}
AIRE_LAMINA = {"lapida": 2.8, "piso": 3.4}      # de la lámina clara a la frase, y a la instrucción

INSTRUCCION = "Escanea con la cámara de tu celular", "para conocer su historia."


class Aviso(ValueError):
    """Algo que la familia puede leer tal cual y arreglar. de: «frase» o «nombre»."""

    def __init__(self, texto, de):
        super().__init__(texto)
        self.de = de


# ==========================================
# 1. LOS TEXTOS
# ==========================================
def limpia(texto):
    """En un solo renglón, con las tildes pegadas a su letra y sin los signos que no se ven."""
    texto = unicodedata.normalize("NFC", str(texto or ""))
    return " ".join("".join(c for c in texto if unicodedata.category(c) != "Cf" and not "\ufe00" <= c <= "\ufe0f").split())


_ANO = r"\b(?:1[89]\d\d|20\d\d)\b"
_DUDA = r"\bhacia\b|\bcerca\b|\baprox|\balrededor\b|\bquiz|\bcirca\b|\bc\.|\?"
_MES = r"\b(?:ene|feb|mar|abr|may|jun|jul|ago|sep|set|oct|nov|dic)[a-z]*\b"
NO_SE_ENTIENDEN = "No entendimos las fechas y por eso la placa sale sin años. Corrígelas en el homenaje."


def fechas_cortas(fechas):
    """Los años, «1961 - 2024», y un aviso si no se entendieron. El día de nacimiento no va en un sitio público.

    Nada se inventa: la duda se conserva («hacia 1940 - 2019») y un año suelto se queda con la palabra que
    trae («Falleció en 2021») o sin ninguna.
    """
    fechas = limpia(fechas)
    # La duda que va detrás del año, «1940?» o «1940 (aprox.)», se pasa adelante. Lo demás entre paréntesis sobra.
    fechas = re.sub(r"(%s)\s*\(?\s*(?:\?|aprox\w*\.?|m[aá]s o menos)\s*\)?" % _ANO, r"hacia \1", fechas, flags=re.I)
    fechas = re.sub(r"\([^)]*\)", " ", fechas)
    hallados, desde, antes = [], 0, ""
    for m in re.finditer(_ANO, fechas):
        antes = fechas[desde:m.start()]
        hallados.append((int(m.group()), bool(re.search(_DUDA, antes, re.I)), bool(re.search(r"\bo\b", antes, re.I))))
        desde = m.end()
    if not hallados:
        # Sin año no va nada, ni «no se sabe» ni «en el recuerdo». Si la familia solo puso día y mes, es a propósito.
        return "", "" if not re.search(r"\w", fechas) or re.search(_MES, fechas, re.I) else NO_SE_ENTIENDEN
    anos = [a for a, _, _ in hallados]
    if len(anos) > 2 or anos != sorted(anos) or hallados[-1][2] and len(anos) == 2:
        return "", NO_SE_ENTIENDEN
    escribe = lambda h: ("hacia %d" if h[1] else "%d") % h[0]
    if len(anos) == 2 and (anos[0] != anos[1] or hallados[0][1] != hallados[1][1]):
        texto = " - ".join(map(escribe, hallados))
        return texto[0].upper() + texto[1:], ""
    palabra = ""
    if len(anos) == 1:
        dichas = re.findall(r"\b(naci[óo]|nacid[oa]|nacimiento|falleci[óo]|fallecid[oa]|fallecimiento|muri[óo])\b", antes, re.I)
        palabra = {"nacio": "Nació", "nacimiento": "Nació", "fallecio": "Falleció", "fallecimiento": "Falleció", "murio": "Murió"}.get(
            dichas[-1].lower().replace("ó", "o"), dichas[-1].capitalize()) if dichas else ""
    texto = escribe(hallados[-1])
    return ("%s %s" % (palabra, texto if hallados[-1][1] else "en " + texto) if palabra else texto[0].upper() + texto[1:]), ""


# ==========================================
# 2. EL NOMBRE Y LA FRASE
# ==========================================
def _palabras(texto):
    """«de», «del», «la» y «y» no se separan de lo que sigue."""
    return re.findall(r"(?:(?:de|del|la|las|los|y|viuda|vda\.?)\s+)*\S+", texto, re.I)


def _cortes(palabras, cuantos):
    if cuantos == 1 or len(palabras) < 2:
        return [[" ".join(palabras)]] if palabras else [[]]
    return [[" ".join(palabras[:n]), " ".join(palabras[n:])] for n in range(1, len(palabras))]


def renglones(nombres, apellidos=""):
    """Las maneras de escribir el nombre: los apellidos debajo de los nombres, como en la lámina."""
    n, a = _palabras(nombres), _palabras(apellidos)
    if not a and len(n) > 1:                # todo junto: con tres palabras o más, las dos últimas son los apellidos
        corte = max(1, len(n) - 2)
        n, a = n[:corte], n[corte:]
    salida = []
    for x, y in ((1, 1), (2, 1), (1, 2), (2, 2)):
        salida += [u + v for u in _cortes(n, x) for v in _cortes(a, y)]
    return [s for k, s in enumerate(salida) if s and s not in salida[:k]]




# Buscar el reparto mide los mismos renglones muchas veces. Con tope, porque el servidor no se apaga.
@lru_cache(maxsize=512)
def _ancho(texto, letra):
    """Lo que ocupa la tinta del renglón, en partes del cuerpo."""
    x0, _, x1, _ = letras.mide(texto, letra)
    return x1 - x0


SALTO = 1.48                    # de un renglón del nombre al siguiente, en alturas de mayúscula. En la lámina, 1,4
# El salto se cuenta por casillas, sesenta por altura de mayúscula, y una vale si la tinta le tapa más de .3. No hace falta
# pintarlas: la cuenta sale del contorno y solo donde dos renglones se pueden tocar. El tamaño de la casilla no se cambia:
# con otro, los renglones se correrían una décima de milímetro de lo aprobado.
CASILLAS, FILAS = 60, 180       # las filas van de dos alturas por encima de la línea de base a una por debajo


@lru_cache(maxsize=256)
def _en_casillas(linea, letra, engorda=0, aire=0, minimo=0):
    """El ancho del renglón en casillas y sus signos: [(contornos, x, casillas por cuerpo, caja)]. engorda y minimo, en casillas."""
    k = CASILLAS / letras.alto(letra)
    signos, (x0, _, x1, _) = letras._reparte(linea, letra, k, aire, engorda, 0, minimo)
    sale = []
    for vueltas, x in signos:
        x += 2 - x0
        a, b, c, d = letras.caja(vueltas)
        sale.append((vueltas, x, k, (a * k + x, b * k, c * k + x, d * k)))
    return math.ceil(x1 - x0) + 4, sale


@lru_cache(maxsize=512)
def _choque(de_arriba, de_abajo, letra, menor, guarda=.1, *trazo):
    """El salto entre dos renglones: el menor, o más si una cola de arriba caería encima de una tilde de abajo.

    guarda es el aire que se deja entre las dos, en alturas de mayúscula.
    """
    (uno, colas), (otro, tildes) = _en_casillas(de_arriba, letra, *trazo), _en_casillas(de_abajo, letra, *trazo)
    ancho = max(uno, otro)
    i, j = (ancho - uno) // 2, (ancho - otro) // 2          # cada renglón va en la mitad de la placa
    lejos = math.ceil(guarda * CASILLAS)                    # se guarda también hacia los lados
    # Para pedir más del menor, una cola y una tilde vecinas tienen que sumar tanto. Con las cajas se descartan casi todas.
    pide = (menor - guarda) * CASILLAS + FILAS - 1
    baja, sube = lambda s: s[3][3] + 2 * CASILLAS, lambda s: CASILLAS - s[3][1]
    parejas = [(a, b) for a in colas for b in tildes if baja(a) + sube(b) + 1 >= pide and any(
        a[3][0] + i - lejos - 2 < b[3][2] + j + da and b[3][0] + j + da < a[3][2] + i + lejos + 2 for da in (0, ancho, -ancho))]
    if not parejas:
        return menor
    altos = _perfil([b for b in tildes if any(b is q for _, q in parejas)], -1, math.floor(pide - 1 - max(baja(a) for a, _ in parejas)))
    bajos = _perfil([a for a in colas if any(a is q for q, _ in parejas)], 1, math.floor(pide - 1 - max(sube(b) for _, b in parejas)))
    for columna, fila in bajos.items():
        for corre in range(-lejos, lejos + 1):              # el renglón da la vuelta: lo que sale por un lado entra por el otro
            pide = max(pide, fila + altos.get((columna + i + corre) % ancho - j, -FILAS))
    return max(menor, (pide - FILAS + 1) / CASILLAS + guarda)


def _perfil(signos, lado, limite):
    """Hasta qué fila llega la tinta en cada columna: hacia abajo con lado 1, hacia arriba con -1. Solo la que pasa del límite.

    Las filas se cuentan siempre hacia afuera: mirando hacia arriba, la 0 es la última de abajo.
    """
    cero, columnas = 2 * CASILLAS if lado > 0 else CASILLAS, defaultdict(list)
    for vueltas, dx, k, _ in signos:
        for (x, y), tramos in vueltas:
            inicio = x, y = x * k + dx, y * k * lado + cero
            for t in [*tramos, None]:
                t = [v * k + dx if n % 2 == 0 else v * k * lado + cero for n, v in enumerate(t)] if t else inicio
                if max(y, *t[1::2]) > limite:
                    puntos = _derechas(x, y, t) if len(t) == 6 else [(x, y), t]
                    for (xa, ya), (xb, yb) in zip(puntos, puntos[1:]):
                        if xa != xb and max(ya, yb) > limite:
                            _por_columnas(columnas, xa, ya, xb, yb)
                x, y = t[-2:]
    sale = {}
    for columna, pedazos in columnas.items():
        fila = min(math.ceil(max(max(p[1:]) for p in pedazos)), FILAS) - 1
        while fila >= limite:
            if abs(sum(_tapa(a - fila, b - fila) * ancho for ancho, a, b in pedazos)) > .3:
                sale[columna] = fila
                break
            fila -= 1
    return sale


def _derechas(x, y, t):
    """Una curva en rectas que no se le apartan ni una décima de casilla."""
    a, b, c, d, e, f = t
    dobla = max(abs(x - 2 * a + c), abs(y - 2 * b + d), abs(a - 2 * c + e), abs(b - 2 * d + f))
    pasos, puntos = math.ceil(math.sqrt(8 * dobla)) or 1, [(x, y)]
    for n in range(1, pasos):
        s = n / pasos
        p, q, u, v = (1 - s) ** 3, 3 * (1 - s) ** 2 * s, 3 * (1 - s) * s * s, s ** 3
        puntos.append((p * x + q * a + u * c + v * e, p * y + q * b + u * d + v * f))
    return puntos + [(e, f)]


def _por_columnas(columnas, xa, ya, xb, yb):
    """Parte una recta del borde por columnas y le deja a cada una (lo que avanza, con su signo, de qué altura y a cuál)."""
    sentido = 1 if xb > xa else -1
    if sentido < 0:
        xa, ya, xb, yb = xb, yb, xa, ya
    sube, x, y = (yb - ya) / (xb - xa), xa, ya
    while x < xb:
        columna = math.floor(x)
        sigue = min(columna + 1, xb)
        z = ya + (sigue - xa) * sube
        columnas[columna].append(((sigue - x) * sentido, y, z))
        x, y = sigue, z


def _tapa(a, b):
    """Cuánto de una casilla queda antes de una recta que la cruza de la altura a a la b. La casilla va de 0 a 1."""
    if abs(a - b) < 1e-9 or min(a, b) >= 1 or max(a, b) <= 0:
        return min(max(a, 0), 1)
    llega = lambda v: 0 if v <= 0 else v * v / 2 if v < 1 else v - .5
    return (llega(b) - llega(a)) / (b - a)


def _salto(lineas, letra, menor):
    """Cuánto bajar de un renglón a otro para que la cola de la g no toque la tilde de abajo, en alturas de mayúscula."""
    return max([menor] + [_choque(a, b, letra, menor) for a, b in zip(lineas, lineas[1:])])


def _salto_escrito(lineas, letra, menor, alto, separa, engorda=0, aire=0):
    """El mismo salto, o más si con el engorde y el aire de verdad quedarían a menos de separa milímetros.

    _salto() mide la letra sin engordar, como el dibujo aprobado; en la oscura las letras crecen y una cola llegaba a la
    tilde de abajo. Aquí solo se abren esos renglones: los demás no se mueven.
    """
    casilla = alto / CASILLAS
    # Casilla y media de más: es lo que puede faltarle a la cuenta, que va de casilla en casilla.
    trazo = separa / alto + 1.5 / CASILLAS, engorda / casilla, aire, separa / casilla
    return max([menor] + [_choque(a, b, letra, menor, *trazo) for a, b in zip(lineas, lineas[1:])])


def _nombre(p, m, cabe):
    """El reparto del nombre que lo deja más grande. cabe(renglones, salto) dice qué tan alta puede ir la mayúscula."""
    mejor = None
    for lineas in renglones(p["nombres"], p["apellidos"]):
        anchos = [_ancho(l, NOMBRE) for l in lineas]
        tope = min(m.nombre * (1.15 if len(lineas) == 1 else 1), (m.ancho - 2 * m.orilla) / max(anchos) * letras.alto(NOMBRE))
        # Entre dos repartos parecidos gana el de menos renglones, y el que no deja uno cortico colgado.
        nota = lambda alto: alto * (1 - .06 * max(0, len(lineas) - 2)) * (.9 + .1 * min(anchos) / max(anchos))
        menor = SALTO if len(lineas) < 3 else 1.32
        holgado = cabe(len(lineas), menor)
        if mejor and holgado > 0 and nota(min(tope, holgado)) <= mejor[0] + 1e-9:
            continue                            # ni con los renglones bien juntos ganaría: no hace falta contar su salto
        salto = _salto(lineas, NOMBRE, menor)
        alto = min(tope, cabe(len(lineas), salto))
        if mejor is None or nota(alto) > mejor[0] + 1e-9:
            mejor = nota(alto), lineas, alto, salto
    return mejor[1:]


def _frase(frase, m, clara=False):
    """La frase en uno o dos renglones y su mayúscula. clara: va clara sobre negro, y ahí cada letra crece un poco."""
    if not frase:
        return [], 0
    h, medida = letras.alto(FRASE), m.ancho - 2 * m.orilla + (3 if clara else 0)        # sin filete hay algo más de campo
    cabe = lambda r: (medida - (1.6 * (m.claro_gordo + .03) * len(r) if clara else 0)) / _ancho(r, FRASE) * h
    entera = cabe(frase)
    if entera >= m.frase * .92:
        return [frase], min(entera, m.frase)
    p = frase.split(" ")
    partes = [[" ".join(p[:n]), " ".join(p[n:])] for n in range(1, len(p))]
    alto, dos = max([(min(cabe(r) for r in c), c) for c in partes] or [(0, [])])
    alto = min(m.frase, alto)
    if alto < m.frase * .72:
        raise Aviso("La frase no cabe en la placa. Hazla un poco más corta.", "frase")
    return dos, alto


def _anos(anos, m):
    """La altura de los años. «Hacia 1936 – hacia 1940» es lo más largo que da fechas_cortas(), y cabe al tamaño de siempre."""
    if not anos:
        return 0
    x0, _, x1, _ = letras.mide(anos, ANOS, espacio=.08, aire=.02)
    return min(m.anos, (m.ancho - 2 * m.orilla) / (x1 - x0) * letras.alto(ANOS))


# ==========================================
# 3. EL REPARTO
# ==========================================
def _revisa(nombres, apellidos, frase):
    """Lo que no se puede dibujar se dice antes de repartir nada."""
    if not nombres + apellidos:
        raise Aviso("Este homenaje todavía no tiene nombre.", "nombre")
    malos = letras.faltan(nombres + apellidos, NOMBRE)
    if malos:
        raise Aviso("Este nombre lleva una letra que todavía no podemos poner en la placa: %s" % malos, "nombre")
    malos = letras.faltan(frase, FRASE)
    if malos and any(unicodedata.category(c)[0] == "C" for c in malos):
        raise Aviso("La frase trae un signo que no se ve. Bórrala y escríbela de nuevo.", "frase")
    if malos:
        raise Aviso("La placa no puede llevar este signo: %s Bórralo para seguir." % malos, "frase")
    if len(frase) > LARGO_FRASE:
        raise Aviso("La frase no cabe en la placa. Hazla un poco más corta.", "frase")


def compone(nombres, apellidos="", fechas="", frase="", direccion="", aspecto="clara", tamano="lapida"):
    """La placa en milímetros: {"ancho", "alto", "radio", "piezas": [{"papel", "color", "vueltas"}], "codigo", "cotas", "avisos"...}.

    direccion es la completa, la que se graba: https://.../q/k7m3xw. Lo que no se puede dibujar sale como Aviso. En
    «avisos» va lo que sí se dibuja, pero la familia debe leer antes de mandarlo a hacer.
    """
    p = {"nombres": limpia(nombres), "apellidos": limpia(apellidos), "frase": limpia(frase), "anos": fechas_cortas(fechas)[0].replace(" - ", " – ")}
    _revisa(p["nombres"], p["apellidos"], p["frase"])
    c = codigo.matriz(direccion)
    p["direccion"] = direccion.split("://")[1]
    a = ASPECTOS[aspecto]
    m = (TAMANOS_OSCURA if a.lamina else TAMANOS)[tamano]
    medio, piezas, cotas, avisos = m.ancho / 2, [], {}, []
    separa = .32 if a.lamina else .21           # lo menos que queda entre dos letras: con menos, el esmalte las junta
    pon = lambda papel, vueltas, color: piezas.append({"papel": papel, "vueltas": vueltas, "color": color})

    def escribe(papel, texto, letra, mayuscula, base, color, x=None, engorda=0, aire=0):
        if color == a.lamina and papel != "nombre":
            engorda += m.claro_gordo
        v, (x0, y0, x1, y1) = letras.renglon(texto, letra, mayuscula / letras.alto(letra), aire, engorda, .08 if papel == "anos" else 0, separa)
        dx = (medio - (x0 + x1) / 2) if x is None else x - x0
        pon(papel, letras.mueve(v, dx, base), color)
        cotas[papel if papel not in cotas else papel + " %d" % (1 + sum(q.startswith(papel) for q in cotas))] = dict(base=base, mayuscula=mayuscula, x0=x0 + dx, x1=x1 + dx, arriba=base + y0, abajo=base + y1)

    # Entre letras se abre lo mismo que se engordan, para que no se cierren.
    abre = lambda mayuscula, letra=SECA: 1.2 * m.claro_gordo / (mayuscula / letras.alto(letra)) if a.lamina else 0
    fino = lambda grueso: max(grueso, .4) if a.lamina else grueso
    # Un nombre o una frase largos se achican, y su trazo con ellos: esto es lo que les falta por lado para llegar al
    # mínimo. parte es el trazo más fino de la letra, en alturas de mayúscula.
    falta_trazo = lambda mayuscula, parte: max(0, ((.41 if a.lamina else .26) - parte * mayuscula) / 2)
    gordo_claro = m.claro_gordo if a.lamina else 0
    def trazo_n(alto):
        gana = falta_trazo(alto, .061)
        return dict(engorda=gana, aire=1.2 * gana / (alto / letras.alto(NOMBRE)))

    e = m.ancho / 90
    lado = m.codigo_oscura if a.lamina else m.codigo
    claro = codigo.margen(c, lado)
    # Las esquinas de la lámina son redondas como las de la placa. La lámina crece lo que la curva se come, para que los
    # cuatro cuadritos de margen queden limpios también en la punta.
    curva = 2 * e
    borde_l = claro + (.2929 * curva if a.lamina else 0)
    # De la lámina a las letras de afuera va el mismo aire arriba y abajo: pegada a la frase parecía una calcomanía.
    aire = AIRE_LAMINA[tamano] if a.lamina else 0
    aire_abajo = aire + borde_l - claro + m.claro_gordo if a.lamina else 0
    techo = m.techo

    # De abajo hacia arriba, lo que nunca cambia.
    capsula = m.alto - m.capsula_abajo - m.capsula
    base2 = capsula - m.capsula_aire
    base1 = base2 - m.renglon
    sube = -letras.mide(INSTRUCCION[0], SECA, m.instruccion / letras.alto(SECA))[1]
    y = base1 - sube - aire_abajo - claro - lado
    x = medio - lado / 2

    # El campo de la persona: del techo al borde del margen claro.
    lineas_f, alto_f = _frase(p["frase"], m, bool(a.lamina))
    if lineas_f and alto_f * letras.alto(FRASE, "x") / letras.alto(FRASE) < 2.2 * e:
        avisos.append("La frase sale en letra muy chica. Con una más corta se lee mejor.")
    engorda = .009 * alto_f / letras.alto(FRASE)
    baja = letras.mide(lineas_f[-1], FRASE, alto_f / letras.alto(FRASE), 0, engorda)[3] if lineas_f else 0
    piso = y - borde_l - aire - baja - (m.claro_gordo if a.lamina else 0)
    gana = max(0, falta_trazo(alto_f, .0866) - gordo_claro) if lineas_f else 0
    trazo_f = dict(engorda=engorda + gana, aire=.012 + 1.6 * (abre(alto_f, FRASE) + gana / (alto_f / letras.alto(FRASE)))) if lineas_f else {}    # la r cursiva casi toca a la que sigue
    salto_f = alto_f * _salto(lineas_f, FRASE, 1.5)
    # Los aires de la lámina, llevados a esta placa, que es más bajita: del nombre a los años, al separador, a la frase.
    aires = dict(anos=4.5, raya=4.7, frase=5.25) if p["anos"] else dict(raya=6.8, frase=5.1)
    if not lineas_f:
        aires.pop("frase")
        aires["piso"] = 3.4
    alto_a = _anos(p["anos"], m)
    fijo = alto_a + (alto_f + salto_f * (len(lineas_f) - 1) if lineas_f else 0)
    libre = lambda k: piso - techo - fijo - sum(aires.values()) * e * k
    # Un nombre muy largo primero se come parte del aire. Por debajo del menor ya no se distingue de la frase.
    menor, pocos = 1.2 * m.frase, (.9, .75, .6)
    for poco in pocos:
        cabe = lambda n, salto: libre(poco) / (1 + salto * (n - 1))
        lineas, alto_n, salto = _nombre(p, m, cabe)
        # La tilde de «Ángel» también guarda su distancia del borde y del filete.
        sale = -letras.mide(lineas[0], NOMBRE, 1 / letras.alto(NOMBRE))[1] - 1
        techo = max(m.techo, m.capsula_abajo + sale * alto_n)
        lineas, alto_n, salto = _nombre(p, m, cabe)
        if alto_n >= menor:
            break
    if alto_n < 2:                              # más chico, ni engordado llega su trazo a lo que el horno aguanta
        raise Aviso("Este nombre es muy largo y no cabe en la placa.", "nombre")
    if alto_n < menor:
        avisos.append("El nombre es muy largo y sale en letra chica. Se lee mejor " + ("en la de 11 x 15 cm, o " if tamano == "lapida" else "") + "con un solo nombre y un solo apellido.")
    # Hasta aquí, el reparto aprobado: los renglones, el techo y el aviso ya están decididos. Solo ahora se abren los
    # renglones que el esmalte juntaría. Si por abrirlos el nombre cae debajo del menor, se le come más aire, con la misma
    # regla de arriba; y si ni así cabe, se achica. Nunca crece ni cambia cómo se parte, que es lo que pasaba cuando se
    # abrían antes de escoger: la vuelta siguiente volvía a repartir con más campo.
    if len(lineas_f) > 1:
        salto_f = alto_f * _salto_escrito(lineas_f, FRASE, salto_f / alto_f, alto_f, separa, trazo_f["engorda"] + gordo_claro, trazo_f["aire"])
        fijo = alto_a + alto_f + salto_f * (len(lineas_f) - 1)
    junto, aprobado = salto, alto_n
    for poco in pocos[pocos.index(poco):]:
        alto_n = aprobado
        for _ in range(2):                      # si por abrirlos se achica, cambia su trazo y se vuelve a contar
            salto = _salto_escrito(lineas, NOMBRE, junto, alto_n, separa, **trazo_n(alto_n))
            alto_n = min(alto_n, cabe(len(lineas), salto))
        if alto_n >= menor:
            break
    usa = alto_n * (1 + salto * (len(lineas) - 1))
    sobra = piso - techo - fijo - usa
    k = min(sobra / (sum(aires.values()) * e), 1.3)
    base = techo + (sobra - k * e * sum(aires.values())) * .5 + alto_n        # si aún sobra, el conjunto se centra
    for l in lineas:
        escribe("nombre", l, NOMBRE, alto_n, base, a.letra, **trazo_n(alto_n))
        base += alto_n * salto
    base -= alto_n * salto
    if p["anos"]:
        base += aires["anos"] * e * k + alto_a
        escribe("anos", p["anos"], ANOS, alto_a, base, a.letra, engorda=.006 * alto_a, aire=.02 + abre(alto_a, ANOS))
    centro = base + aires["raya"] * e * k
    cotas["separador"] = dict(centro=centro)
    media = m.ramita / 2 + m.raya_aire
    g = fino(m.raya_grueso)
    for x0 in (medio - media - m.raya, medio + media):
        pon("raya", adornos.cuadro(x0, centro - g / 2, m.raya, g), a.adorno)
    pon("ramita", adornos.ramita(medio, centro, m.ramita, m.ramita_gorda if a.lamina else 0), a.adorno)
    base = piso - salto_f * (len(lineas_f) - 1)
    for l in lineas_f:
        escribe("frase", l, FRASE, alto_f, base, a.letra, **trazo_f)
        base += salto_f

    if a.lamina:
        piezas.insert(0, {"papel": "lamina", "vueltas": adornos.cuadro(x - borde_l, y - borde_l, lado + 2 * borde_l, lado + 2 * borde_l, curva), "color": a.lamina})
    pon("codigo", codigo.contornos(c, x, y, lado), "#000000")
    cotas["codigo"] = dict(x=x, y=y, lado=lado, cuadrito=lado / c.lado, margen=claro)

    for texto, base in zip(INSTRUCCION, (base1, base2)):
        escribe("instruccion", texto, SECA, m.instruccion, base, a.letra, aire=abre(m.instruccion))
    x0 = medio - m.capsula_ancho / 2
    g = fino(m.capsula_grueso)
    pon("capsula", adornos.marco(x0 + g / 2, capsula + g / 2, m.capsula_ancho - g, m.capsula - g, (m.capsula - g) / 2, g), a.capsula)
    # El eslabón y la dirección van juntos en la mitad de la cápsula. La dirección nunca se parte: si no cabe, se achica.
    entre = 1.5 * e
    util = m.capsula_ancho - 2 * m.capsula * .42 - m.eslabon - entre
    gordo_d = m.claro_gordo if a.lamina else 0
    alto_d = min(m.direccion, util / _ancho(p["direccion"], SECA) * letras.alto(SECA))
    for _ in range(8):                          # con lo que se abren las letras también tiene que caber
        aire_d = abre(alto_d) * .7
        x0_d, _, x1_d, _ = letras.mide(p["direccion"], SECA, alto_d / letras.alto(SECA), aire=aire_d, engorda=gordo_d, minimo=separa)
        ancho_d = x1_d - x0_d
        if ancho_d <= util:
            break
        alto_d *= .999 * util / ancho_d
    if alto_d * letras.alto(SECA, "x") / letras.alto(SECA) + 2 * gordo_d < 2 * e - .02:
        avisos.append("La dirección sale en letra muy chica.")
    desde = medio - (m.eslabon + entre + ancho_d) / 2
    pon("eslabon", adornos.eslabon(desde + m.eslabon / 2, capsula + m.capsula / 2, m.eslabon, m.eslabon_grueso), a.letra)
    escribe("direccion", p["direccion"], SECA, alto_d, capsula + m.capsula / 2 + alto_d * .46, a.letra, x=desde + m.eslabon + entre, aire=aire_d)
    cotas["capsula"] = dict(x0=x0, x1=x0 + m.capsula_ancho, y0=capsula, y1=capsula + m.capsula)
    if a.filete:
        f = m.filete
        pon("filete", adornos.marco(f, f, m.ancho - 2 * f, m.alto - 2 * f, m.filete_radio, m.filete_grueso), a.filete)
    return {"ancho": m.ancho, "alto": m.alto, "radio": m.radio, "piezas": piezas, "codigo": c, "cotas": cotas,
            "aspecto": aspecto, "tamano": tamano, "persona": p, "medidas": m, "avisos": avisos}


# ==========================================
# 4. LAS HOJAS
# ==========================================
CARTA = 215.9, 279.4            # milímetros: el papel de las impresoras de casa en Colombia
TINTA, GRIS, SUAVE = "#16120E", "#3A362F", "#8E887C"
NEGRILLA = .022                 # lo que engorda cada lado de la letra seca, en partes del cuerpo: no trae negrilla


def _raya(x, y, w, h, color):
    return {"papel": "raya", "color": color, "vueltas": adornos.cuadro(x, y, w, h)}


def _escrito(texto, letra, cuerpo, x, base, color, engorda=0):
    return {"papel": "texto", "color": color, "vueltas": letras.mueve(letras.renglon(texto, letra, cuerpo, engorda=engorda * cuerpo)[0], x, base)}


def _parrafo(texto, cuerpo, x, y, ancho, color=GRIS, salto=1.42):
    """El texto en los renglones que haga falta. Lo que va entre asteriscos sale en negrilla. Devuelve las piezas y dónde sigue."""
    # Un número y su medida («1,5 mm», «90 x 120») no se separan de renglón.
    palabras = [(p, n % 2) for n, trozo in enumerate(texto.split("*")) for p in re.split(r"(?<! x) (?!(?:mm|cm|x)\b|%)", trozo.strip()) if p]
    # A la negrilla se le abre lo que engorda, para que no se cierre.
    largo = lambda t, fuerte: (letras.avance(t, SECA) + fuerte * NEGRILLA * len(t)) * cuerpo
    for cabe in (ancho, ancho * .94, ancho * .88, ancho):       # más angosto si el último renglón queda con una sola palabra
        filas, usado = [[]], 0
        for p, fuerte in palabras:
            if filas[-1] and usado + largo(p, fuerte) > cabe:
                filas.append([])
                usado = 0
            filas[-1].append((p, fuerte))
            usado += largo(p + " ", fuerte)
        if len(filas) == 1 or len(filas[-1]) > 1:
            break
    piezas = []
    for fila in filas:
        aqui = x
        for fuerte, grupo in itertools.groupby(fila, key=lambda p: p[1]):
            tramo = " ".join(p for p, _ in grupo) + " "
            v = letras.renglon(tramo, SECA, cuerpo, fuerte * NEGRILLA, fuerte * NEGRILLA * cuerpo)[0]
            piezas.append({"papel": "texto", "color": color, "vueltas": letras.mueve(v, aqui, y)})
            aqui += largo(tramo, fuerte)
        y += salto * cuerpo
    return piezas, y


def _coma(v, partes=1):
    return ("%.*f" % (partes, v)).rstrip("0").rstrip(".").replace(".", ",") if partes else "%d" % v


def _regla(x, y, otra_vez):
    """Cinco centímetros para comprobar que la impresora no encogió la hoja."""
    piezas = [_raya(x, y, 50, .3, GRIS)] + [_raya(x + 10 * n - .15, y - (2.6 if n in (0, 5) else 1.5), .3, 2.6 if n in (0, 5) else 1.5, GRIS) for n in range(6)]
    return piezas + _parrafo("*Esta regla mide 5 cm.* Si no coincide con una de verdad, %s otra vez en tamaño real (100 %%)." % otra_vez,
                             3.6, x + 57, y - 1.7, CARTA[0] - 2 * x - 57)[0]


def _corrida(piezas, dx, dy):
    return [dict(p, vueltas=letras.mueve(p["vueltas"], dx, dy)) for p in piezas]


def _con_fondo(h, color):
    """La placa con su material detrás, de esquinas redondas."""
    return dict(h, piezas=[{"papel": "placa", "color": color, "vueltas": adornos.cuadro(0, 0, h["ancho"], h["alto"], h["radio"])}] + h["piezas"])


def titulo(h):
    p = h["persona"]
    return "Placa de " + (p["nombres"] + " " + p["apellidos"]).strip()


def hoja_casa(saludo, tamano="lapida", **datos):
    """Una hoja carta con la placa a tamaño real, para la familia. Va siempre sobre blanco: gasta poca tinta y se lee mejor."""
    placa = compone(aspecto="clara", tamano=tamano, **datos)
    grande = tamano == "piso"
    w, h, x, y = placa["ancho"], placa["alto"], (CARTA[0] - placa["ancho"]) / 2, 21 if grande else 32
    piezas = []
    for largo, pone in ((w, lambda v, l: [_raya(x + v, y + b - .1, l, .2, SUAVE) for b in (0, h)]),
                        (h, lambda v, l: [_raya(x + b - .1, y + v, .2, l, SUAVE) for b in (0, w)])):
        pasos = round(largo / 3)                # los puntos de corte van suaves, para que no se queden en la placa
        for n in range(pasos):
            piezas += pone((n + .3) * largo / pasos, .4 * largo / pasos)
    piezas += _corrida(placa["piezas"], x, y)
    margen, sigue = 28, y + h + (15 if grande else 18)
    quien = limpia(saludo).replace("*", "")     # la letra de la hoja trae menos signos que la del nombre
    abre = "debe abrir la página de %s." % quien if quien and not letras.faltan(quien, SECA) else "debe abrir su página."
    piezas.append(_escrito("Qué hacer con esta hoja", NOMBRE, 8, margen, sigue, TINTA))
    sigue += 10
    for n, texto in enumerate((
            "*Recorta por la línea de puntos* y prueba el código: al apuntarle con la cámara de dos celulares " + abre,
            "*Este papel sirve para probar* o para usar bajo techo. Al sol y a la lluvia se daña.",
            "*La placa de la tumba la hace un taller* que tú escojas, en porcelana o en acero. Antes pregunta en el cementerio qué dejan poner.")):
        piezas.append(_escrito(str(n + 1), SECA, 4.4, margen, sigue, TINTA, NEGRILLA))
        nuevas, sigue = _parrafo(texto, 4.4, margen + 8, sigue, CARTA[0] - 2 * margen - 8)
        piezas += nuevas
        sigue += 1.6 if grande else 2.8
    piezas += _regla(margen, min(CARTA[1] - 17, sigue + 17), "imprime")
    return dict(ancho=CARTA[0], alto=CARTA[1], piezas=piezas, titulo=titulo(placa) + ", hoja para imprimir")


# Lo que el taller necesita saber de cada una. Sale de MEDIDAS.md: si allá cambia, cambia aquí.
FICHA = {
    "clara": ("*Material:* porcelana crema horneada, de 3 a 5 mm de grueso. Que la crema devuelva el 70 % de la luz o más.",
              "*Dos colores cerámicos horneados:* negro para las letras y el código; dorado viejo %s para el filete, la ramita, las rayas y el borde de la cápsula." % DORADO,
              "*El fondo crema* es la porcelana misma: no lo imprima.",
              "*Para pegarla:* cinta de espuma acrílica para exterior, o epóxico."),
    "oscura": ("*Material:* porcelana clara horneada, de 3 a 5 mm de grueso, con el fondo negro impreso. No es granito.",
               "*Una sola tinta:* negro cerámico horneado. Las letras, la ramita y el cuadro del código son la porcelana sin tapar.",
               "*En el archivo para imprimir* el negro sigue 2,5 mm por fuera del corte. Pida el canto esmaltado en negro.",
               "*Para pegarla:* cinta de espuma acrílica para exterior, o epóxico."),
    "grabar": ("*Material:* acero inoxidable 316 cepillado mate, de 1,5 mm de grueso.",
               "*Láser que oscurece el metal:* un solo negro, sin pintura ni relleno. Que el negro devuelva el 5 % de la luz o menos.",
               "*El archivo para grabar* no trae el contorno, para que no se grabe. El corte es el de esta hoja.",
               "*Para pegarla:* cinta de espuma acrílica para exterior."),
    "piso": ("*Material:* porcelana blanca horneada y sin brillo, de 8 a 10 mm de grueso. Si no la tiene, acero de 2 mm, o porcelana metida en la piedra con apoyo parejo en toda la base.",
             "*Dos colores cerámicos horneados:* negro para las letras, el código, el filete y la cápsula; dorado viejo %s para la ramita y las rayas." % DORADO,
             "*El fondo blanco* es la porcelana misma: no lo imprima.",
             "*Va al ras de la piedra* o 1 a 2 mm por encima, nunca hundida, y lejos de donde se pisa.",
             "*Para pegarla:* epóxico para exterior en toda la base, o en un rebaje."),
}


def hoja_taller(aspecto="clara", tamano="lapida", **datos):
    """Una hoja carta para quien fabrica la placa: cómo queda, a tamaño real y con sus marcas de corte, y qué debe cuidar."""
    a, placa = ASPECTOS[aspecto], compone(aspecto=aspecto, tamano=tamano, **datos)
    w, h, x, q, margen = placa["ancho"], placa["alto"], (CARTA[0] - placa["ancho"]) / 2, placa["cotas"]["codigo"], 18
    # Con la placa grande todo va más recogido: si no, lo que hay que cuidar no cabe en la misma hoja.
    encabeza, y, abajo = (14, 30.5, 195) if h > 120 else (16, 36, 173)
    piezas = []
    completo = titulo(placa)
    piezas.append(_escrito(completo, NOMBRE, min(7.4, (CARTA[0] - 2 * margen) / letras.avance(completo, NOMBRE)), margen, encabeza, TINTA))
    piezas += _parrafo("*%s.* %s. Tamaño real: %s x %s cm." % (a.titulo, a.material, _coma(w / 10), _coma(h / 10)), 3.6, margen, encabeza + 6, CARTA[0] - 2 * margen)[0]
    for px, py, dx, dy in ((x, y, -1, -1), (x + w, y, 1, -1), (x, y + h, -1, 1), (x + w, y + h, 1, 1)):
        piezas.append(_raya(min(px + 4 * dx, px + 9 * dx), py - .05, 5, .1, "#000000"))
        piezas.append(_raya(px - .05, min(py + 4 * dy, py + 9 * dy), .1, 5, "#000000"))
    if a.fondo:
        piezas += _corrida(_con_fondo(placa, a.fondo)["piezas"], x, y)
    else:                                       # el corte: el centro de la línea es la medida exacta
        piezas += [{"papel": "corte", "color": GRIS, "vueltas": adornos.marco(x, y, w, h, placa["radio"], .1)}]
        piezas += _corrida(placa["piezas"], x, y)
    cuida = ["*Medida:* %d x %d mm, con esquinas de %d mm de radio. Todo está en curvas y a tamaño real: no lo agrande, no lo estire y no cambie las letras." % (w, h, placa["radio"]),
             "*El código* mide %s mm de lado. Deje libres los %s mm claros que lo rodean, y siempre oscuro sobre claro." % (_coma(q["lado"]), _coma(q["margen"])),
             "*Centre el dibujo* sobre la pieza ya medida" + (": con 1 mm de error, el filete lo delata." if a.filete else "."),
             "*Sin tornillos a la vista.* Pregunte antes en el cementerio si dejan pegar.",
             "*Primero haga una de prueba* y léala con dos celulares, al sol y a la sombra. Debe abrir %s" % placa["codigo"].direccion]
    ficha = list(FICHA[aspecto])
    if aspecto == "grabar" and tamano == "lapida":
        ficha.append("*Si puede escoger,* hágala de 11 x 15 cm: en el metal, el código de 9 x 12 es el más delicado.")
    columna = (CARTA[0] - 2 * margen - 9) / 2
    for n, (encima, textos) in enumerate((("Cómo se hace", ficha), ("Qué debe cuidar", cuida))):
        cx, sigue = margen + n * (columna + 9), abajo
        piezas.append(_escrito(encima, NOMBRE, 6, cx, sigue, TINTA))
        sigue += 6.4
        for texto in textos:
            nuevas, sigue = _parrafo(texto, 3.2, cx, sigue, columna)
            piezas += nuevas
            sigue += 1.5
    piezas += _regla(margen, CARTA[1] - 12, "imprima")
    return dict(ancho=CARTA[0], alto=CARTA[1], piezas=piezas, titulo=completo + ", para el taller")


# ==========================================
# 5. LO QUE SALE: SVG, PDF E IMAGEN
# ==========================================
SANGRE = 2.5                    # lo que el fondo negro sigue por fuera del corte, para que el filo no salga blanco


def _gira(vueltas, positivo):
    """Las mismas manchas caminadas para el lado que se pide: así un hueco sale hueco en cualquier programa."""
    area = 0
    for inicio, tramos in vueltas:
        puntos = [inicio] + [t[-2:] for t in tramos]
        area += sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(puntos, puntos[1:] + puntos[:1]))
    return vueltas if (area > 0) == positivo else [adornos._voltea(v) for v in vueltas]


def una_tinta(h):
    """La oscura como se imprime de verdad: una sola tinta negra sobre porcelana clara. Lo claro es lo que no lleva tinta."""
    negro = adornos.cuadro(-SANGRE, -SANGRE, h["ancho"] + 2 * SANGRE, h["alto"] + 2 * SANGRE)
    for p in h["piezas"]:
        negro += _gira(p["vueltas"], p["papel"] == "codigo")
    return dict(h, piezas=[{"papel": "tinta_negra", "color": "#000000", "vueltas": negro}], sangre=SANGRE)


def sola(h):
    """La placa sola, como la necesita quien la fabrica: con sangre en la oscura y sin fondo en la de grabar."""
    a = ASPECTOS[h["aspecto"]]
    h = dict(h, titulo="%s, %s, %d x %d mm" % (titulo(h), a.titulo.lower(), h["ancho"], h["alto"]))
    return una_tinta(h) if a.lamina else _con_fondo(h, a.fondo) if a.fondo else h


def a_svg(h):
    """El SVG en milímetros. Cada cosa en su grupo y con nombre, para que el taller la encuentre."""
    s, grupos = h.get("sangre", 0), []
    for papel in dict.fromkeys(p["papel"] for p in h["piezas"]):
        de = [p for p in h["piezas"] if p["papel"] == papel]
        grupos.append('<path id="%s" fill="%s" d="%s"/>' % (papel, de[0]["color"], "".join(codigo.trazo_svg(p["vueltas"]) for p in de)))
    ancho, alto = h["ancho"] + 2 * s, h["alto"] + 2 * s
    return '<svg xmlns="http://www.w3.org/2000/svg" width="%gmm" height="%gmm" viewBox="%g %g %g %g"><title>%s</title>\n%s\n</svg>\n' % (
        ancho, alto, -s, -s, ancho, alto, html.escape(h["titulo"]), "\n".join(grupos))


def a_vista(h):
    """Para mirar en el celular con mala señal: en centésimas y sin nombres, pesa menos de la mitad."""
    a = ASPECTOS[h["aspecto"]]
    piezas = "".join('<path fill="%s" d="%s"/>' % (p["color"], codigo.trazo_corto(p["vueltas"])) for p in _con_fondo(h, a.fondo or a.muestra)["piezas"])
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%dmm" height="%dmm" role="img" aria-label="%s"><g transform="scale(.01)">%s</g></svg>' % (
        h["ancho"], h["alto"], h["ancho"], h["alto"], html.escape(titulo(h), quote=True), piezas)


def a_pdf(h):
    """Una página del tamaño exacto, toda en curvas, con el escritor de PDF del cuadro familiar. Si hay sangre, la página
    crece y el corte queda marcado. El negro puro va con una sola tinta."""
    pdf, MM, s = cuadro._Escritor(), cuadro.MM, h.get("sangre", 0)
    tinta = lambda color: "0 g" if color == "#000000" else cuadro._tinta(color, "rg")
    o = ["%.7f 0 0 -%.7f %.5f %.5f cm" % (MM, MM, s * MM, (h["alto"] + s) * MM)]        # en milímetros y hacia abajo
    o += ["%s %s f" % (tinta(p["color"]), codigo.trazo_pdf(p["vueltas"])) for p in h["piezas"]]
    contenido = pdf.pon("", "\n".join(o).encode("ascii"))
    colores = "/ColorSpace<</DefaultRGB[/ICCBased %d 0 R]>>" % pdf.pon("/N 3/Alternate/DeviceRGB", cuadro._srgb()) if any(p["color"] != "#000000" for p in h["piezas"]) else ""
    caja = lambda aire: "[%s]" % " ".join("%.4f" % (v * MM) for v in (s - aire, s - aire, s + h["ancho"] + aire, s + h["alto"] + aire))
    paginas = pdf.aparta()
    pagina = pdf.pon("/Type/Page/Parent %d 0 R/MediaBox%s/BleedBox%s/TrimBox%s/Contents %d 0 R/Resources<<%s>>" % (
        paginas, caja(s), caja(s), caja(0), contenido, colores))
    pdf.pon("/Type/Pages/Count 1/Kids[%d 0 R]" % pagina, numero=paginas)
    # Al imprimir no se encoge ni se agranda: el papel ya es del tamaño que debe ser.
    raiz = pdf.pon("/Type/Catalog/Pages %d 0 R/Lang(es-CO)/ViewerPreferences<</DisplayDocTitle true/PrintScaling/None>>" % paginas)
    return pdf.termina(raiz, pdf.pon("/Title<FEFF%s>" % h["titulo"].encode("utf-16-be").hex().upper()))


def _lados(vueltas):
    """Los bordes, de arriba abajo: (dónde empieza, dónde termina, x, cuánto corre x por renglón, sentido). Todo en puntos."""
    lados = []
    for (x, y), tramos in vueltas:
        puntos = [(x, y)]
        for t in tramos:
            if len(t) == 6:                     # las curvas, vueltas rectas tan cortas que no se notan
                a, b, c, d = (x, y), t[:2], t[2:4], t[4:]
                dobla = max(abs(a[i] - 2 * b[i] + c[i]) + abs(b[i] - 2 * c[i] + d[i]) for i in (0, 1))
                pasos = math.ceil(math.sqrt(4 * dobla)) or 1
                for n in range(1, pasos):
                    s = n / pasos
                    r = 1 - s
                    p, q, u, v = r ** 3, 3 * r * r * s, 3 * r * s * s, s ** 3
                    puntos.append((p * a[0] + q * b[0] + u * c[0] + v * d[0], p * a[1] + q * b[1] + u * c[1] + v * d[1]))
            x, y = t[-2:]
            puntos.append((x, y))
        for (xa, ya), (xb, yb) in zip(puntos, puntos[1:] + puntos[:1]):
            if ya < yb:
                lados.append((ya, yb, xa, (xb - xa) / (yb - ya), 1))
            elif ya > yb:
                lados.append((yb, ya, xb, (xa - xb) / (ya - yb), -1))
    return sorted(lados)


def _tramos(vivos, y, ancho):
    """Lo que cubre la pieza en el renglón y: (desde, hasta, qué tanto). La parte exacta de cada punto, sin suavizados."""
    suma, sigue = defaultdict(float), y + 1
    for ya, yb, x, corre, sentido in vivos:
        a, b = ya if ya > y else y, yb if yb < sigue else sigue         # max y min, pero sin llamarlas: aquí se va el tiempo
        x0, x1 = x + (a - ya) * corre, x + (b - ya) * corre
        if x0 > x1:
            x0, x1 = x1, x0
        toca = (b - a) * sentido
        i = int(x0)
        if x1 <= i + 1:
            fuera = toca * ((x0 + x1) / 2 - i)
            suma[i] += toca - fuera
            suma[i + 1] += fuera
            continue
        toca /= x1 - x0
        while x0 < x1:
            i = int(x0)
            fin = i + 1 if i + 1 < x1 else x1
            parte = toca * (fin - x0)
            fuera = parte * ((x0 + fin) / 2 - i)
            suma[i] += parte - fuera
            suma[i + 1] += fuera
            x0 = fin
    cubre, desde, salida = 0, 0, []
    for i in sorted(suma):
        if abs(cubre) > .002:
            salida.append((desde, min(i, ancho), min(abs(cubre), 1)))
        cubre, desde = cubre + suma[i], i
    return salida


def _png(ancho, alto, papel, piezas, puntos_mm):
    """Las piezas, [(color, vueltas en puntos)], sobre un papel de un color, renglón por renglón. Nunca hay en memoria más que
    un renglón: el servidor tiene 512 MB para todo. Los colores van en bytes: gris, gris y transparencia, RGB, o RGB y transparencia."""
    n = len(papel)
    limpio, igual, comprime = papel * ancho, b"\2" + bytes(n * ancho), zlib.compressobj(6)
    piezas = [[color, _lados(vueltas)[::-1], [], []] for color, vueltas in piezas]
    datos = []
    for y in range(alto):
        cambio = y == 0
        for p in piezas:
            _, faltan, vivos, _ = p
            entran = []
            while faltan and faltan[-1][0] < y + 1:
                entran.append(faltan.pop())
            if not vivos and not entran:
                if p[3]:
                    p[3], cambio = [], True
                continue
            quedan = [l for l in vivos if l[1] > y]
            # En casi todo el código los bordes bajan derechos: ese renglón es igual al de encima.
            if not entran and len(quedan) == len(vivos) and p[3] and all(not l[3] and l[0] <= y - 1 and l[1] >= y + 1 for l in quedan):
                continue
            p[2], cambio = quedan + entran, True
            p[3] = _tramos(p[2], y, ancho)
        if not cambio:
            datos.append(comprime.compress(igual))      # el PNG sabe decir «igual al de encima»
            continue
        fila = bytearray(limpio)
        for color, _, _, tramos in piezas:
            for a, b, cubre in tramos:
                if cubre > .997:
                    fila[n * a:n * b] = color * (b - a)
                    continue
                parte = round(cubre * 256)      # en enteros, que esto se repite cientos de miles de veces
                i = n * a
                for c in color * (b - a):
                    va = fila[i]
                    if va != c:
                        fila[i] = va + ((c - va) * parte + 128 >> 8)
                    i += 1
        datos.append(comprime.compress(b"\0" + bytes(fila)))
    datos.append(comprime.flush())
    trozo = lambda tipo, cuerpo: struct.pack(">I", len(cuerpo)) + tipo + cuerpo + struct.pack(">I", zlib.crc32(tipo + cuerpo))
    por_metro = round(puntos_mm * 1000)
    return b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, (0, 4, 2, 6)[n - 1], 0, 0, 0)) + trozo(
        b"pHYs", struct.pack(">IIB", por_metro, por_metro, 1)) + trozo(b"IDAT", b"".join(datos)) + trozo(b"IEND", b"")


def _en_puntos(h, k, dx, dy):
    """Las piezas en puntos de la imagen. Del código se redondea cada borde: ninguno sale gris, y a 600 por pulgada es 0,02 mm."""
    entero = lambda t: tuple(map(round, t))
    for p in h["piezas"]:
        v = letras.mueve(p["vueltas"], dx, dy, k)
        yield p["color"], [(entero(a), [entero(t) for t in tramos]) for a, tramos in v] if p["papel"] == "codigo" else v


_rgb = lambda color: bytes.fromhex(color[1:])
IMAGEN = 1200, 1600             # la que se comparte
MESA = "#DAD3C7"                # lo que se ve alrededor de la placa


def a_imagen(h):
    """La que se comparte: la placa entera con sus esquinas, puesta sobre un fondo claro."""
    a, q = ASPECTOS[h["aspecto"]], h["cotas"]["codigo"]
    cabe = min((IMAGEN[0] - 40) / h["ancho"], (IMAGEN[1] - 40) / h["alto"])
    k = int(cabe * q["cuadrito"]) / q["cuadrito"]              # cada cuadrito del código, puntos enteros
    # Centrada, y corrida lo que haga falta (medio punto, si acaso) para que el código empiece en un punto entero.
    dx, dy = (round((todo - h[lado] * k) / 2 + q[eje] * k) - q[eje] * k for todo, lado, eje in zip(IMAGEN, ("ancho", "alto"), "xy"))
    return _png(*IMAGEN, _rgb(MESA), [(_rgb(c), v) for c, v in _en_puntos(_con_fondo(h, a.fondo or a.muestra), k, dx, dy)], k)


def a_png(h, k=600 / 25.4):
    """La placa sola a 600 puntos por pulgada, para el taller. Lo de dos colores, transparente por fuera de las esquinas; lo que
    se graba, solo el negro sobre transparente; la oscura, su única tinta sobre blanco y con la sangre."""
    a = ASPECTOS[h["aspecto"]]
    s = SANGRE if a.lamina else 0
    if a.lamina:
        papel, color = b"\0", lambda c: b"\xff" if c == a.lamina else b"\0"
    elif a.fondo:
        papel, color, h = _rgb(a.fondo) + b"\0", lambda c: _rgb(c) + b"\xff", _con_fondo(h, a.fondo)
    else:
        papel, color = b"\0\0", lambda c: b"\0\xff"
    return _png(round((h["ancho"] + 2 * s) * k), round((h["alto"] + 2 * s) * k), papel, [(color(c), v) for c, v in _en_puntos(h, k, s * k, s * k)], k)


# ==========================================
# 6. LO QUE SE ENTREGA
# ==========================================
TIPOS = {"svg": "image/svg+xml", "pdf": "application/pdf", "png": "image/png"}
# Lo que puede bajar quien ve el homenaje, y lo que es solo de la familia.
PARA_TODOS = "vista.svg", "imagen.png", "hoja.pdf"
PARA_EL_TALLER = "taller.pdf", "placa.pdf", "placa.svg", "placa.png"


def archivo(que, saludo, aspecto="clara", tamano="lapida", **datos):
    """Cualquiera de los archivos, en bytes. Es lo único que el servidor necesita llamar.

    datos: nombres, apellidos, fechas, frase y direccion. saludo es el nombre con el que se habla de la
    persona en la hoja para imprimir («debe abrir la página de Rosalba»).
    """
    if que not in PARA_TODOS + PARA_EL_TALLER:
        raise KeyError(que)
    if que == "hoja.pdf":
        return a_pdf(hoja_casa(saludo, tamano, **datos))
    if que == "taller.pdf":
        return a_pdf(hoja_taller(aspecto, tamano, **datos))
    if que == "imagen.png" and tamano not in ASPECTOS[aspecto].tamanos:
        tamano = ASPECTOS[aspecto].tamanos[0]                  # la imagen se pide sin tamaño, y la del piso solo existe en la grande
    h = compone(aspecto=aspecto, tamano=tamano, **datos)
    if que == "vista.svg":
        return a_vista(h).encode()
    if que == "imagen.png":
        return a_imagen(h)
    if que == "placa.png":
        return a_png(h)
    return a_svg(sola(h)).encode() if que == "placa.svg" else a_pdf(sola(h))


LLANAS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe"})     # las que no son una letra con tilde


def nombre_archivo(que, nombres, apellidos="", aspecto="clara", tamano="lapida"):
    """placa-rosalba-pinto-vega-oscura-11x15-taller.pdf: que se sepa cuál es cuál en las descargas del celular."""
    llano = limpia("%s %s" % (nombres, apellidos)).lower().translate(LLANAS)
    llano = unicodedata.normalize("NFKD", llano).encode("ascii", "ignore").decode()
    quien = "-".join(["placa"] + re.findall(r"[a-z0-9]+", llano)[:8])
    medida = "%dx%d" % (TAMANOS[tamano].ancho / 10, TAMANOS[tamano].alto / 10)
    clase, tipo = que.split(".")
    aspecto = {"grabar": "grabada"}.get(aspecto, aspecto)
    partes = {"imagen": [aspecto], "hoja": [medida, "para-imprimir"], "taller": [aspecto, medida, "taller"], "vista": [aspecto],
              "placa": [aspecto, medida, "sola"]}[clase]
    return "-".join([quien] + partes) + "." + tipo
