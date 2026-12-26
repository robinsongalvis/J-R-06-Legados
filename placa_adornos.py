"""Los adornos de la placa en curvas: la ramita, el eslabón, las líneas y los cuadros de esquina redonda.

Cada figura es una lista de contornos (inicio, tramos), igual que las letras. Ninguna se monta sobre
otra: el programa del láser graba dos veces, o deja en blanco, lo que está encimado.
"""
import math

import placa_letras as letras

K = .5522847        # lo que alarga el mando para que una curva cúbica haga un cuarto de círculo


def cuadro(x, y, ancho, alto, radio=0, alreves=False):
    """Un cuadro de esquinas redondas. Al revés sirve de hueco dentro de otro."""
    a, b, r, m = x + ancho, y + alto, radio, radio * (1 - K)
    if not radio:
        puntos = [(x, y), (a, y), (a, b), (x, b)]
        puntos = [puntos[0]] + puntos[:0:-1] if alreves else puntos
        return [(puntos[0], puntos[1:])]
    tramos = [(a - r, y), (a - m, y, a, y + m, a, y + r), (a, b - r), (a, b - m, a - m, b, a - r, b),
              (x + r, b), (x + m, b, x, b - m, x, b - r), (x, y + r), (x, y + m, x + m, y, x + r, y)]
    vuelta = ((x + r, y), tramos)
    return [_voltea(vuelta) if alreves else vuelta]


def _voltea(vuelta):
    """El mismo contorno caminado en el otro sentido."""
    inicio, tramos = vuelta
    puntos = [inicio] + [t[-2:] for t in tramos]
    sale = []
    for n in range(len(tramos) - 1, -1, -1):
        t = tramos[n]
        sale.append((*t[2:4], *t[:2], *puntos[n]) if len(t) == 6 else puntos[n])
    return puntos[-1], sale


def marco(x, y, ancho, alto, radio, grueso):
    """Una línea que cierra: x, y, ancho y alto van por el centro del trazo. Es relleno con hueco, no línea."""
    g = grueso / 2
    return (cuadro(x - g, y - g, ancho + grueso, alto + grueso, radio + g)
            + cuadro(x + g, y + g, ancho - grueso, alto - grueso, radio - g, alreves=True))


# ==========================================
# LA RAMITA
# ==========================================
# Medida sobre la lámina del dueño: el tallo sube en diagonal y lleva seis hojas, tres a cada lado, la
# última en la punta. De cada hoja: dónde nace en el tallo (0 abajo, 1 arriba), la punta, y cuánto
# abre a cada lado de su propio eje. En puntos del dibujo; ramita() la lleva a milímetros.
TALLO = (62, 316), (112, 279), (176, 228), (246, 152)
GRUESO_TALLO = 16, 14.5
HOJAS_ARRIBA = (.33, (141, 106), 26, 21), (.68, (224, 60), 23, 20)
HOJA_PUNTA = (326, 53), 23, 23
HOJAS_ABAJO = (.88, (365, 170), 16, 21), (.63, (314, 241), 17, 20), (.29, (246, 296), 19, 22)
NACE = .034         # medio ancho de la hoja donde se pega al tallo, a lo largo de este
# Al engordarla, las hojas se montan sobre el tallo. Por dónde va el borde que queda ya está resuelto, como en las letras,
# para los tres casos que hay: sin engordar, .08 mm en la de 6,2 y .1 mm en la de 4,9 (engorde en partes del ancho).
CORTES = ((0, "6 207 5 870"),
          (.08 / 6.2, "3 266 5 699,6 531 9 393,10 150 12 873,13 61 15 764,16 132 2 873"),
          (.1 / 4.9, "3 448 5 627,6 685 8 938,10 276 12 674,13 147 15 610,16 210 2 795|8 980 9 27,10 217 10 238"))


def _tallo(t, lado=0):
    a, b, c, d = TALLO
    s = 1 - t
    x, y = (s ** 3 * a[i] + 3 * s * s * t * b[i] + 3 * s * t * t * c[i] + t ** 3 * d[i] for i in (0, 1))
    dx, dy = (3 * (s * s * (b[i] - a[i]) + 2 * s * t * (c[i] - b[i]) + t * t * (d[i] - c[i])) for i in (0, 1))
    largo = math.hypot(dx, dy)
    g = (GRUESO_TALLO[0] + (GRUESO_TALLO[1] - GRUESO_TALLO[0]) * t) / 2 * lado
    return (x + dy / largo * g, y - dx / largo * g), (dx, dy)      # lado 1 es el de arriba


def _por_tallo(desde, hasta, lado):
    """El borde del tallo entre dos puntos, en una sola curva."""
    (x0, y0), (a0, b0) = _tallo(desde, lado)
    (x1, y1), (a1, b1) = _tallo(hasta, lado)
    s = (hasta - desde) / 3
    return x0 + a0 * s, y0 + b0 * s, x1 - a1 * s, y1 - b1 * s, x1, y1


def _hoja(entra, sale, punta, abre_entra, abre_sale):
    """Una hoja: del tallo a la punta por un lado y de vuelta por el otro."""
    bx, by = (entra[0] + sale[0]) / 2, (entra[1] + sale[1]) / 2
    dx, dy = punta[0] - bx, punta[1] - by
    largo = math.hypot(dx, dy)
    nx, ny = dy / largo, -dx / largo
    if (entra[0] - bx) * nx + (entra[1] - by) * ny < 0:
        nx, ny = -nx, -ny
    en = lambda t, h: (bx + dx * t + nx * h, by + dy * t + ny * h)
    p, q = abre_entra / .72, abre_sale / .72
    return [(*en(.24, p), *en(.76, p * .92), *punta), (*en(.76, -q * .92), *en(.24, -q), *sale)]


def ramita(x, y, ancho, engorda=0):
    """La ramita con su centro en x, y: un solo contorno que sube por el tallo y baja por el otro lado."""
    abajo, arriba = _tallo(0, 1)[0], _tallo(0, -1)[0]
    tramos, t = [], 0
    for nace, punta, a, b in HOJAS_ARRIBA:
        tramos.append(_por_tallo(t, nace - NACE, 1))
        tramos += _hoja(_tallo(nace - NACE, 1)[0], _tallo(nace + NACE, 1)[0], punta, a, b)
        t = nace + NACE
    tramos.append(_por_tallo(t, 1, 1))
    tramos += _hoja(_tallo(1, 1)[0], _tallo(1, -1)[0], *HOJA_PUNTA)
    t = 1
    for nace, punta, a, b in HOJAS_ABAJO:
        tramos.append(_por_tallo(t, nace + NACE, -1))
        tramos += _hoja(_tallo(nace + NACE, -1)[0], _tallo(nace - NACE, -1)[0], punta, a, b)
        t = nace - NACE
    tramos.append(_por_tallo(t, 0, -1))
    (_, _), (dx, dy) = _tallo(0)
    m = GRUESO_TALLO[0] * .6 / math.hypot(dx, dy)                   # el pie del tallo, redondeado
    tramos.append((arriba[0] - dx * m, arriba[1] - dy * m, abajo[0] - dx * m, abajo[1] - dy * m, *abajo))
    vueltas = _encaja([(abajo, tramos)], 0, 0, 1)
    gordo, cortes = min(CORTES, key=lambda c: abs(c[0] - engorda / ancho))
    if abs(gordo - engorda / ancho) > .002:
        raise ValueError("La ramita no está resuelta para %s mm de engorde en %s mm de ancho" % (engorda, ancho))
    if engorda:
        vueltas = letras._engorda(vueltas, engorda / ancho)
    return letras.mueve(letras._corta(vueltas, letras._receta(cortes, vueltas))[0], x, y, ancho)


def _encaja(vueltas, x, y, ancho):
    x0, y0, x1, y1 = letras.caja(vueltas)
    k = ancho / (x1 - x0)
    return letras.mueve(vueltas, x - (x0 + x1) / 2 * k, y - (y0 + y1) / 2 * k, k)


# ==========================================
# EL ESLABÓN
# ==========================================
def _arco(cx, cy, r, desde, hasta):
    """Los tramos de un arco, en grados. No repite el punto donde empieza."""
    partes = max(1, math.ceil(abs(hasta - desde) / 60))
    paso = math.radians(hasta - desde) / partes
    m, sale = 4 / 3 * math.tan(paso / 4) * r, []
    for n in range(partes):
        a = math.radians(desde) + paso * n
        b = a + paso
        sale.append((cx + r * math.cos(a) - m * math.sin(a), cy + r * math.sin(a) + m * math.cos(a),
                     cx + r * math.cos(b) + m * math.sin(b), cy + r * math.sin(b) - m * math.cos(b),
                     cx + r * math.cos(b), cy + r * math.sin(b)))
    return sale


# En partes del radio del eslabón: el centro de la vuelta de adentro y el de la de afuera, y dónde
# se corta para dejar pasar al otro.
ADENTRO, AFUERA, CORTA, HASTA = .58, 1.44, .9, 172


def eslabon(x, y, ancho, grueso):
    """Dos eslabones trabados, en diagonal. Donde uno pasa por debajo del otro queda un corte limpio."""
    unidad = (ancho - grueso) / (math.sqrt(2) * AFUERA + 2)
    g = grueso / 2 / unidad
    punta = lambda a: (ADENTRO + math.cos(math.radians(a)), math.sin(math.radians(a)))
    # Camina por afuera desde el corte de arriba, da la vuelta, y vuelve por adentro.
    afuera = [(AFUERA, 1 + g)] + _arco(AFUERA, 0, 1 + g, 90, -90) + [(ADENTRO, -1 - g)] + _arco(ADENTRO, 0, 1 + g, -90, HASTA - 360)
    fx, fy = punta(HASTA)
    # Las puntas van redondas: media vuelta de radio g.
    tapa = _arco(fx, fy, g, HASTA - 360, HASTA - 540)
    adentro = _arco(ADENTRO, 0, 1 - g, HASTA - 360, -90) + [(AFUERA, -1 + g)] + _arco(AFUERA, 0, 1 - g, -90, 90) + [(CORTA, 1 - g)]
    otra = _arco(CORTA, 1, g, -90, -270)
    uno = ((CORTA, 1 + g), afuera + tapa + adentro + otra)
    c = math.sqrt(.5)
    gira = lambda t, s: tuple(v for i in range(0, len(t), 2) for v in (s * c * (t[i] + t[i + 1]), -s * c * (t[i] - t[i + 1])))
    vueltas = [(gira(uno[0], s), [gira(t, s) for t in uno[1]]) for s in (1, -1)]
    return _encaja(vueltas, x, y, ancho)
