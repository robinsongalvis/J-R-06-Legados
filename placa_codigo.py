"""El código QR de la placa, dibujado en casa: de la dirección a una sola mancha de contornos.

De esos mismos contornos salen el SVG, el PDF y la imagen: lo que se ve en pantalla es lo que se
imprime y lo que se graba. Ningún servicio de afuera se entera de qué homenaje se está mirando.
"""
import re
from collections import namedtuple

import qrcode

SILENCIO = 4            # módulos claros que pide la norma alrededor; nada puede pisarlos
# Corrección Q: 33 módulos. Con M serían 29, pero sucio y mal alumbrado Q se lee el doble o más. Medido en BASE.md
NIVEL = qrcode.ERROR_CORRECT_Q
_BUENA = re.compile(r"(?:https://[a-z0-9.-]+|http://(?:127\.0\.0\.1|localhost))(?::\d+)?/q/[a-z0-9]{4,12}")

Codigo = namedtuple("Codigo", "direccion matriz lado")


def matriz(direccion):
    """La cuadrícula de la dirección, sin el margen claro.

    Una dirección a medias no se completa ni se corrige: lo que se graba en piedra no se arregla después.
    """
    if not _BUENA.fullmatch(direccion or ""):
        raise RuntimeError("Esta dirección no puede ir en una placa: %r. Revisar URL_PUBLICA." % (direccion,))
    q = qrcode.QRCode(error_correction=NIVEL, border=0)
    q.add_data(direccion, optimize=0)
    q.make(fit=True)
    return Codigo(direccion, tuple(tuple(map(bool, f)) for f in q.modules), len(q.modules))


def contornos(codigo, x=0, y=0, lado=None):
    """La mancha del código sin su margen, con la esquina en x, y: una lista de (inicio, tramos).

    Se camina solo por el borde entre oscuro y claro, con lo oscuro a la derecha. Así dos cuadros
    vecinos son una misma mancha y no queda entre ellos la rayita clara que dejan los cuadros
    sueltos. Los huecos salen en sentido contrario, que es lo que esperan el SVG y el PDF.
    """
    modulo = (lado or codigo.lado) / codigo.lado
    oscuros = {(i, j) for j, fila in enumerate(codigo.matriz) for i, o in enumerate(fila) if o}
    lados = set()
    for i, j in oscuros:
        lados.update({(i, j, 1, 0)} if (i, j - 1) not in oscuros else ())
        lados.update({(i + 1, j, 0, 1)} if (i + 1, j) not in oscuros else ())
        lados.update({(i + 1, j + 1, -1, 0)} if (i, j + 1) not in oscuros else ())
        lados.update({(i, j + 1, 0, -1)} if (i - 1, j) not in oscuros else ())
    vueltas = []
    for inicio in sorted(lados, key=lambda l: (l[1], l[0], l[2:])):
        if inicio not in lados:
            continue
        esquinas, (i, j, dx, dy) = [], inicio
        while (i, j, dx, dy) in lados:
            lados.remove((i, j, dx, dy))
            i, j = i + dx, j + dy
            # Primero a la derecha: donde dos cuadros solo se tocan por la punta, quedan separados.
            for giro in ((-dy, dx), (dx, dy), (dy, -dx)):
                if (i, j, *giro) in lados or (i, j, *giro) == inicio:
                    break
            if giro != (dx, dy):
                esquinas.append((x + i * modulo, y + j * modulo))
            dx, dy = giro
        vueltas.append((esquinas[0], esquinas[1:]))
    return vueltas


def margen(codigo, lado):
    """El margen claro, en las mismas unidades de lado."""
    return SILENCIO * lado / codigo.lado


def _n(v):
    corto = ("%.3f" % v).rstrip("0").rstrip(".")
    return "0" if corto == "-0" else corto


def trazo_svg(vueltas):
    """El atributo d de un solo <path>. Un tramo de 2 números es una recta; uno de 6, una curva cúbica."""
    return "".join("M%s %s" % tuple(map(_n, inicio)) + "".join(
        ("L" if len(t) == 2 else "C") + " ".join(map(_n, t)) for t in tramos) + "Z" for inicio, tramos in vueltas)


def trazo_corto(vueltas):
    """Lo mismo en centésimas y contando desde el punto anterior: pesa menos de la mitad. Solo para mirar en pantalla."""
    c, salida = lambda v: round(v * 100), []
    junta = lambda numeros: re.sub(" -", "-", " ".join(map(str, numeros)))
    x = y = 0
    for inicio, tramos in vueltas:
        ax, ay = map(c, inicio)
        salida.append("m" + junta((ax - x, ay - y)))
        x, y = ax, ay
        for t in tramos:
            r = [c(v) - (y if n % 2 else x) for n, v in enumerate(t)]
            salida.append("v%d" % r[1] if len(r) == 2 and not r[0] else "h%d" % r[0] if len(r) == 2 and not r[1] else
                          ("l" if len(r) == 2 else "c") + junta(r))
            x, y = x + r[-2], y + r[-1]
        salida.append("z")
        x, y = ax, ay
    return "".join(salida)


def trazo_pdf(vueltas):
    """Lo mismo con las órdenes del PDF, sin la de pintar."""
    return " ".join("%s %s m " % tuple(map(_n, inicio)) + "".join(
        " ".join(map(_n, t)) + (" l " if len(t) == 2 else " c ") for t in tramos) + "h" for inicio, tramos in vueltas)


def a_svg(direccion):
    """Solo el código con su margen, negro sobre blanco. Es el que va en la última hoja del libro del homenaje."""
    c = matriz(direccion)
    total = c.lado + 2 * SILENCIO
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" role="img" aria-label="Código QR del homenaje">'
            '<path fill="#FFFFFF" d="M0 0H%dV%dH0Z"/><path d="%s"/></svg>') % (
        total, total, total, total, trazo_svg(contornos(c, SILENCIO, SILENCIO)))
