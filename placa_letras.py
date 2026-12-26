"""Las letras de la placa, vueltas curvas, para el sitio: solo Python.

Unir los pedazos encimados de una letra pide numpy y mucha cuenta, y el servidor no tiene ninguna de las dos. Eso ya lo
hizo hace_letras.py. En fuentes/letras_placa.json viene cada signo de una sola pieza, lo que avanza, lo que se acerca
a sus vecinos y, según cuánto se engorde, por dónde va el borde que queda: aquí solo se corren los puntos y se corta
donde diga la lista.
"""
import json
import math
from array import array
from bisect import bisect_left, bisect_right
from functools import lru_cache
from pathlib import Path

DATOS = Path(__file__).resolve().with_name("fuentes") / "letras_placa.json"


@lru_cache(maxsize=1)
def _datos():
    """Se lee la primera vez que alguien pide una placa, no al arrancar."""
    return json.loads(DATOS.read_text(encoding="utf-8"))


# ==========================================
# ENGORDAR Y CORTAR LO QUE SE CRUZA
# ==========================================
def _punto(c, t):
    s = 1 - t
    a, b, d, e = s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t
    return a * c[0] + b * c[2] + d * c[4] + e * c[6], a * c[1] + b * c[3] + d * c[5] + e * c[7]


def _rumbo(c, t):
    s = 1 - t
    a, b, d = 3 * s * s, 6 * s * t, 3 * t * t
    return (a * (c[2] - c[0]) + b * (c[4] - c[2]) + d * (c[6] - c[4]),
            a * (c[3] - c[1]) + b * (c[5] - c[3]) + d * (c[7] - c[5]))


def _pedazo(c, a, b):
    """La curva entre dos de sus puntos, otra vez como curva."""
    s = (b - a) / 3
    (x0, y0), (x1, y1), (u0, v0), (u1, v1) = _punto(c, a), _punto(c, b), _rumbo(c, a), _rumbo(c, b)
    return x0, y0, x0 + u0 * s, y0 + v0 * s, x1 - u1 * s, y1 - v1 * s, x1, y1


def _cruce(p, q, t, u):
    """Afina dónde se cruzan dos curvas: (t, u, punto, lo que les falta para tocarse)."""
    for _ in range(12):
        (a, b), (c, d) = _punto(p, t), _punto(q, u)
        x, y = c - a, d - b
        if abs(x) + abs(y) < 1e-9:
            break
        (e, f), (g, h) = _rumbo(p, t), _rumbo(q, u)
        det, una, otra = -e * h + g * f, e * e + f * f, g * g + h * h
        if det * det > 1e-8 * una * otra:
            t, u = min(max(t + (-x * h + g * y) / det, 0), 1), min(max(u + (e * y - f * x) / det, 0), 1)
        else:                                       # van una sobre la otra: cualquier punto de las dos sirve
            antes, u = u, min(max(u - (x * g + y * h) / (otra or 1), 0), 1)
            if u == antes:
                t = min(max(t + (x * e + y * f) / (una or 1), 0), 1)
    (a, b), (c, d) = _punto(p, t), _punto(q, u)
    return t, u, ((a + c) / 2, (b + d) / 2), math.hypot(c - a, d - b)


def _engorda(vueltas, cuanto):
    """Corre cada punto del contorno hacia afuera, en milímetros."""
    area, sale, listas = 0, [], []
    for inicio, tramos in vueltas:
        puntos = [inicio] + [(t[k], t[k + 1]) for t in tramos for k in range(0, len(t), 2)]
        listas.append(puntos)
        area += sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(puntos, puntos[1:] + puntos[:1]))
    lado = cuanto if area > 0 else -cuanto
    for (inicio, tramos), puntos in zip(vueltas, listas):
        n, movidos = len(puntos), []
        for i, (x, y) in enumerate(puntos):
            rumbos = []
            for paso in (-1, 1):                    # hacia atrás y hacia adelante, saltando los puntos repetidos
                k = i
                for _ in range(n):
                    k = (k + paso) % n
                    dx, dy = (puntos[k][0] - x) * paso, (puntos[k][1] - y) * paso
                    largo = math.hypot(dx, dy)
                    if largo > 1e-6:
                        rumbos.append((dx / largo, dy / largo))
                        break
            nx, ny = (rumbos[0][1] + rumbos[1][1], -rumbos[0][0] - rumbos[1][0]) if len(rumbos) == 2 else (0, 0)
            largo = math.hypot(nx, ny)
            if largo < .3:                          # una punta que se devuelve: no hay hacia dónde correrla
                movidos.append((x, y))
                continue
            f = lado * min(2 / largo, 1.6) / largo
            movidos.append((x + nx * f, y + ny * f))
        k, nuevos = 1, []
        for t in tramos:
            m = len(t) // 2
            nuevos.append(tuple(v for p in movidos[k:k + m] for v in p))
            k += m
        sale.append((movidos[0], nuevos))
    return sale


def _seguidas(vueltas):
    """Todos los tramos en fila, cada uno con su punto de salida y con la recta que cierra: [(curva, es recta)], y dónde va cada contorno."""
    curvas, donde = [], []
    for inicio, tramos in vueltas:
        aqui, desde = inicio, len(curvas)
        for t in [*tramos, inicio]:
            recta = len(t) == 2
            m = [(aqui[i] * (3 - n) + t[i] * n) / 3 for n in (1, 2) for i in (0, 1)] if recta else t[:4]
            curvas.append(((*aqui, *m, *t[-2:]), recta))
            aqui = t[-2:]
        donde += [(desde, len(curvas) - 1)] * (len(curvas) - desde)
    return curvas, donde


def _empieza(arcos, donde):
    """Los arcos de un contorno, contados desde el primer tramo que quedó.

    La recta que cierra no se escribe, y la separación entre vecinas se mide sin ella, como en lo aprobado: si aquí
    cerrara otra, la letra de al lado caería en otra parte.
    """
    sueltos = []
    for i, s, j, r in arcos:
        desde, hasta = donde[i]
        da_la_vuelta = j < i or j == i and s >= r
        sueltos += [(i, s, hasta, 1), (desde, 0, j, r)] if da_la_vuelta else [(i, s, j, r)]
    n = sueltos.index(min(sueltos))
    return sueltos[n:] + sueltos[:n]


def _polvo(inicio, tramos):
    """Un huequito de menos de una centésima de milímetro, de los que aparecen justo antes de que dos trazos se junten."""
    return all(abs(t[-2] - inicio[0]) + abs(t[-1] - inicio[1]) < 8e-4 for t in tramos)


def _corta(vueltas, receta):
    """El borde que queda de unos contornos que se cruzan, y lo más que les faltó a dos tramos para tocarse.

    La receta trae, de cada contorno, sus arcos: del punto s del tramo i al punto r del tramo j. Donde termina un arco
    y empieza el otro se cruzan los dos tramos; la receta dice más o menos por dónde y aquí se afina.
    """
    curvas, donde = _seguidas(vueltas)
    sale, falta = [], 0
    for arcos in receta:
        arcos = _empieza(arcos, donde)
        n = len(arcos)
        entra, termina, puntas = [a[1] for a in arcos], [a[3] for a in arcos], [None] * n
        for k in range(n):
            q = (k + 1) % n
            if (termina[k], entra[q]) != (1, 0):
                termina[k], entra[q], puntas[k], lejos = _cruce(curvas[arcos[k][2]][0], curvas[arcos[q][0]][0], termina[k], entra[q])
                falta = max(falta, lejos)
        inicio, tramos, recta = puntas[-1] or curvas[arcos[0][0]][0][:2], [], False
        for k, (i, _, j, _) in enumerate(arcos):
            desde, hasta = donde[i]
            cuantos = (j - i) % (hasta - desde + 1) or (0 if arcos[k][1] < arcos[k][3] else hasta - desde + 1)
            suyos = []
            for m in range(cuantos + 1):
                curva, recta_ = curvas[desde + (i - desde + m) % (hasta - desde + 1)]
                a, b = entra[k] if m == 0 else 0, termina[k] if m == cuantos else 1
                if (a, b) != (0, 1):
                    curva = _pedazo(curva, a, b)
                if max(abs(curva[0] - v) + abs(curva[1] - w) for v, w in zip(curva[2::2], curva[3::2])) > 4e-5:
                    suyos.append(curva[6:] if recta_ else curva[2:])
                    recta = recta_
            if suyos and puntas[k]:
                suyos[-1] = (*suyos[-1][:-2], *puntas[k])
            tramos += suyos
        if recta and len(tramos) > 1:
            tramos.pop()                            # la recta que cierra ya la pone el PDF
        elif tramos:
            tramos[-1] = (*tramos[-1][:-2], *inicio)
        if not _polvo(inicio, tramos):
            sale.append((inicio, tramos))
    return sale, falta


def _lee(texto, partes):
    """Los contornos como los guarda hace_letras.py: «CLC LLC;números». Las curvas vienen con un solo mando y salen con dos."""
    formas, _, numeros = texto.partition(";")
    n, sale, x, y = iter(map(int, numeros.split())), [], 0, 0
    for forma in formas.split(" "):
        x, y = x + next(n), y + next(n)
        inicio, tramos = (x / partes, y / partes), []
        for t in forma:
            a, b = x, y
            x, y = x + next(n), y + next(n)
            if t == "C":
                c, d = x, y
                x, y = x + next(n), y + next(n)
                tramos.append(((a + 2 * c) / 3 / partes, (b + 2 * d) / 3 / partes, (x + 2 * c) / 3 / partes, (y + 2 * d) / 3 / partes, x / partes, y / partes))
            else:
                tramos.append((x / partes, y / partes))
        sale.append((inicio, tramos))
    return sale


# ==========================================
# CADA SIGNO
# ==========================================
# El engorde cambia con cada nombre y el servidor no se apaga: estas memorias tienen tope para que no crezcan sin fin.
def _letra(letra):
    return _datos()["letras"][letra]


@lru_cache(maxsize=256)
def _mancha(letra, n):
    """Un pedazo suelto sin engordar (la á es una a y una tilde), y desde qué engorde sirve cada receta."""
    texto, *recetas = _letra(letra)["pedazos"][n]
    return (_lee(texto, _datos()["punto"]), *_desde(recetas))


def _desde(recetas):
    recetas = [r.partition(":")[::2] for r in recetas]
    return [int(g) / _datos()["paso"] for g, _ in recetas], [r for _, r in recetas]


def _receta(texto, vueltas):
    """«i s j r,i s j r|i», como la escribe hace_letras.py, en los arcos que pide _corta()."""
    ultimo, n = {}, 0
    for _, tramos in vueltas:
        ultimo[n] = n + len(tramos)
        n += len(tramos) + 1
    sale = []
    for contorno in texto.split("|"):
        numeros = [[int(v) for v in arco.split()] for arco in contorno.split(",")]
        sale.append([(a[0], 0, ultimo[a[0]], 1) if len(a) == 1 else (a[0], a[1] / 1000, a[2], a[3] / 1000) for a in numeros])
    return sale


def _gorda(vueltas, desde, recetas, gordo):
    if gordo < desde[0]:
        return vueltas
    k = bisect_right(desde, gordo) - 1
    prueba = lambda g, q: _corta(_engorda(vueltas, g), _receta(recetas[q], vueltas))
    sale, falta = prueba(gordo, k)
    if falta > 1.5e-3:                              # si ahí no cierra, el engorde vecino que sí: está a un pelo
        vecinos = [prueba(desde[k], k - 1)] if k else []
        vecinos += [prueba(desde[k + 1], k + 1)] if k + 1 < len(desde) else []
        sale, falta = min([(sale, falta)] + vecinos, key=lambda v: v[1])
    return sale


@lru_cache(maxsize=256)
def _signo(letra, signo, gordo, minimo=0):
    """(contornos, avance, caja) del signo en partes del cuerpo, engordado y sin nada encimado."""
    if minimo:
        vueltas, avanza, _ = _signo(letra, signo, gordo)
        vueltas = _alza(vueltas, minimo)
    else:
        datos = _datos()
        avanza, _, _, *donde = _letra(letra)["signos"][signo]
        avanza, partes = avanza / datos["paso"], datos["punto"]
        manchas = [(_mancha(letra, n), x / partes, y / partes) for n, x, y in zip(donde[::3], donde[1::3], donde[2::3])]
        desde, recetas = _desde(_letra(letra)["juntos"].get(signo, ()))
        if desde and gordo >= desde[0]:             # ya tan gorda, la tilde se pega a su letra: van en una sola pieza
            vueltas = _gorda([v for m, x, y in manchas for v in mueve(m[0], x, y)], desde, recetas, gordo)
        else:
            vueltas = [v for m, x, y in manchas for v in mueve(_gorda(*m, gordo), x, y)]
    return vueltas, avanza, caja(vueltas) if vueltas else None


def _par(letra, uno, otro):
    """Cuánto se acercan dos letras vecinas (la V y la e)."""
    datos = _letra(letra)
    if uno not in datos["signos"] or otro not in datos["signos"]:
        return 0
    return _pares(letra)[datos["signos"][uno][1]][datos["signos"][otro][2]] / _datos()["paso"]


@lru_cache(maxsize=None)
def _pares(letra):
    return [array("h", map(int, fila.split())) for fila in _letra(letra)["pares"]]


def faltan(texto, letra):
    """Los signos que esta letra no trae, una sola vez cada uno."""
    signos = _letra(letra)["signos"]
    return "".join(dict.fromkeys(c for c in texto if c not in signos))


def alto(letra, signo="H"):
    """Lo que mide un signo desde la línea de base, en partes del cuerpo: «H» la mayúscula, «x» la minúscula."""
    return _letra(letra)["alto"][signo]


# ==========================================
# LO QUE QUEDA ENTRE UNO Y OTRO
# ==========================================
_CADA = [((1 - n / 12) ** 3, 3 * (1 - n / 12) ** 2 * n / 12, 3 * (1 - n / 12) * (n / 12) ** 2, (n / 12) ** 3) for n in range(1, 13)]


def _borde(vueltas, eje, lado, limite):
    """Puntos seguidos del borde, doce por tramo, pero solo de lo que pasa del límite: los demás no estorban a nadie.

    eje 0 mira hacia los lados y 1 hacia abajo; lado 1 es lo que pasa de ahí para allá, y -1 de ahí para acá.
    """
    sale = []
    for (x, y), tramos in vueltas:
        for t in tramos:
            a, b = (x, y)[eje], t[eje::2]
            if max(a * lado, *(v * lado for v in b)) > limite * lado:
                c = t if len(t) == 6 else ((2 * x + t[0]) / 3, (2 * y + t[1]) / 3, (x + 2 * t[0]) / 3, (y + 2 * t[1]) / 3, *t)
                for m, n, p, q in _CADA:
                    punto = m * x + n * c[0] + p * c[2] + q * c[4], m * y + n * c[1] + p * c[3] + q * c[5]
                    if punto[eje] * lado > limite * lado:
                        sale.append(punto)
            x, y = t[-2:]
    return sale


def _aparta(unos, otros, eje, minimo, pide):
    """Cuánto hay que correr a «otros» para que queden a «minimo» de «unos». Nunca menos de lo que ya se pide."""
    cruza = 1 - eje
    otros = sorted((p[cruza], p[eje]) for p in otros)
    filas = [p[0] for p in otros]
    for p in unos:
        v, w = p[eje], p[cruza]
        for d, u in otros[bisect_right(filas, w - minimo):bisect_left(filas, w + minimo)]:
            if v - u + minimo > pide:
                pide = max(pide, v - u + math.sqrt(minimo * minimo - (w - d) ** 2))
    return pide


@lru_cache(maxsize=1024)
def _paso(letra, uno, otro, gordo, minimo, paso):
    """Lo que va de una letra a la otra: el paso de siempre, o más si entre las dos quedaría menos de «minimo»."""
    (a, _, suya), (b, _, de_ella) = _signo(letra, uno, gordo, minimo), _signo(letra, otro, gordo, minimo)
    if not a or not b or suya[2] - de_ella[0] + minimo + .002 < paso:       # la caja se mide a saltos: por eso el pelo de más
        return paso
    return _aparta(_borde(a, 0, 1, paso + de_ella[0] - minimo - .002), _borde(b, 0, -1, suya[2] + minimo - paso + .002), 0, minimo, paso)


def _alza(vueltas, minimo):
    """Sube la tilde o el punto que, al engordar, quedó a menos de «minimo» de su letra."""
    if len(vueltas) < 2:
        return vueltas
    cajas, areas = [caja([v]) for v in vueltas], []
    for inicio, tramos in vueltas:
        p = [inicio] + [(t[k], t[k + 1]) for t in tramos for k in range(0, len(t), 2)]
        areas.append(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])))
    llena = max(areas, key=abs) > 0                         # los huecos de la a o la e giran al revés y no se mueven
    sale = list(vueltas)
    for i, v in enumerate(vueltas):
        encima = lambda c: (cajas[i][1] + cajas[i][3]) / 2 < c[1] and cajas[i][3] < (c[1] + c[3]) / 2
        debajo = [n for n, (c, area) in enumerate(zip(cajas, areas)) if (area > 0) == llena and encima(c)]
        if not debajo or (areas[i] > 0) != llena:
            continue
        techo = min(cajas[n][1] for n in debajo)
        if cajas[i][3] + minimo + .002 < techo:
            continue
        sube = _aparta(_borde([v], 1, 1, techo - minimo - .002), _borde([vueltas[n] for n in debajo], 1, -1, cajas[i][3] + minimo + .002), 1, minimo, 0)
        if sube:
            sale[i] = mueve([v], 0, -sube)[0]
    return sale


# ==========================================
# EL RENGLÓN
# ==========================================
def _reparte(texto, letra, cuerpo, aire, engorda, espacio, minimo):
    """Dónde va cada signo, [(contornos, x)], y la caja de la tinta."""
    falta = faltan(texto, letra)
    if falta:
        raise ValueError("Esta letra no trae estos signos: " + falta)
    x, sale, cajas = 0, [], []
    # Más allá de «hasta» no hay receta y el signo saldría roto: ahí ya son nombres que van con el aviso de letra muy chica.
    gordo, minimo = min(round(engorda / cuerpo, 6), _datos()["hasta"][letra]), round(minimo / cuerpo, 6)
    for c, sigue in zip(texto, texto[1:] + " "):
        vueltas, avanza, suya = _signo(letra, c, gordo, minimo)
        if vueltas:
            sale.append((vueltas, x))
            cajas.append((suya[0] * cuerpo + x, suya[1] * cuerpo, suya[2] * cuerpo + x, suya[3] * cuerpo))
        paso = avanza + _par(letra, c, sigue) + aire + (espacio if c == " " else 0)
        if minimo and c != " " and sigue != " ":
            paso = _paso(letra, c, sigue, gordo, minimo, round(paso, 9))
        x += paso * cuerpo
    if not cajas:
        raise ValueError("El renglón no trae ninguna letra")
    a, b, c, d = zip(*cajas)
    return sale, (min(a), min(b), max(c), max(d))


def renglon(texto, letra, cuerpo, aire=0, engorda=0, espacio=0, minimo=0):
    """Los contornos del texto con la línea de base en 0,0, y la caja de su tinta (x0, y0, x1, y1).

    aire es lo que se abre entre letras y espacio lo que se abre entre palabras, en partes del cuerpo. engorda, los
    milímetros por lado que se le dan de más a una letra que no trae negrilla. minimo, los milímetros que quedan por lo
    menos entre dos letras vecinas: solo se corre la pareja que no los tenga.
    """
    signos, tinta = _reparte(texto, letra, cuerpo, aire, engorda, espacio, minimo)
    return [v for dibujo, x in signos for v in mueve(dibujo, x, 0, cuerpo)], tinta


def mide(texto, letra, cuerpo=1, aire=0, engorda=0, espacio=0, minimo=0):
    """Solo la caja del renglón. Buscar el reparto del nombre mide cientos de veces, y así no arma los contornos."""
    return _reparte(texto, letra, cuerpo, aire, engorda, espacio, minimo)[1]


def avance(texto, letra):
    """Lo que ocupa el texto contando sus espacios, en partes del cuerpo: dónde empieza lo que sigue en el mismo renglón."""
    datos = _datos()
    return sum(_letra(letra)["signos"][c][0] / datos["paso"] + _par(letra, c, sigue) for c, sigue in zip(texto, texto[1:] + " "))


def caja(vueltas):
    xs, ys = [], []
    for (x, y), tramos in vueltas:
        xs.append(x)
        ys.append(y)
        for t in tramos:
            if len(t) == 6:
                a, b, c, d, e, f = t
                xs += (.421875 * (x + a) + .140625 * c + .015625 * e, .125 * (x + e) + .375 * (a + c), .421875 * (c + e) + .140625 * a + .015625 * x)
                ys += (.421875 * (y + b) + .140625 * d + .015625 * f, .125 * (y + f) + .375 * (b + d), .421875 * (d + f) + .140625 * b + .015625 * y)
            x, y = t[-2:]
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def mueve(vueltas, dx, dy, k=1):
    corre = lambda t: ((t[0] * k + dx, t[1] * k + dy) if len(t) == 2 else
                       (t[0] * k + dx, t[1] * k + dy, t[2] * k + dx, t[3] * k + dy, t[4] * k + dx, t[5] * k + dy))
    return [(corre(a), [corre(t) for t in tramos]) for a, tramos in vueltas]
