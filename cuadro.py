"""El cuadro familiar para imprimir: del árbol al papel.

compone_pagina reparte el árbol en la hoja y lo devuelve en piezas sueltas, en
milímetros. a_svg (la vista previa) y a_pdf (lo que se imprime) pintan esas mismas
piezas y ninguno decide nada: por eso lo que la familia ve es lo que sale.

El PDF se escribe a mano, sin más dependencias que Pillow para las fotos. Las letras
vienen recortadas y medidas en fuentes/ (ver scripts/prepara_fuentes.py).
"""
import hashlib
import html
import io
import json
import math
import re
import threading
import unicodedata
import zlib
from concurrent.futures import ThreadPoolExecutor, TimeoutError as SeAcaboElPlazo, as_completed
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

import arbol

# ==========================================
# 1. PAPELES, FONDOS Y OPCIONES
# ==========================================
# Milímetros, en vertical.
PAPELES = {
    "carta": (215.9, 279.4), "doble-carta": (279.4, 431.8), "a4": (210, 297), "a3": (297, 420),
    "a2": (420, 594), "50x70": (500, 700), "60x90": (600, 900),
}
NOMBRES_PAPEL = {
    "carta": "Carta", "doble-carta": "Doble carta", "a4": "A4", "a3": "A3", "a2": "A2",
    "50x70": "50 × 70 cm", "60x90": "60 × 90 cm",
}
# Todo texto cumple 4,5:1 contra el fondo y las iniciales 3:1 contra su medallón.
# sec: relación, rótulos y frase. oro: fechas y encabezado. m1 y m2: el medallón, de arriba abajo.
FONDOS = {
    "blanco": dict(nombre="Blanco", fondo="#FFFFFF", texto="#2A2622", sec="#6B645B", linea="#B8902F", aro="#B8902F",
                   oro="#7D6416", m1="#F8F4EB", m2="#EEE6D6", ini="#8F7630", borde="#E3D8BF"),
    "marfil": dict(nombre="Marfil", fondo="#FBF8F3", texto="#2B2620", sec="#6B635A", linea="#B8902F", aro="#B8902F",
                   oro="#7D6416", m1="#F6F0E4", m2="#EDE3D0", ini="#8F7630", borde="#E0D2B3"),
    "arena": dict(nombre="Arena", fondo="#EDE2CD", texto="#2E261B", sec="#5E5342", linea="#A07820", aro="#A07820",
                  oro="#6A5110", m1="#F4EBD9", m2="#E2D3B6", ini="#7A611F", borde="#CDB98F"),
    "piedra": dict(nombre="Piedra", fondo="#E2E0DB", texto="#262725", sec="#55534D", linea="#967528", aro="#967528",
                   oro="#634F13", m1="#EDECE8", m2="#D5D2CA", ini="#6C5C31", borde="#BFB9AB"),
    "verde": dict(nombre="Verde bosque", fondo="#16302A", texto="#F4EFE4", sec="#B7C2B8", linea="#BC983A", aro="#CBA53C",
                  oro="#DCBE68", m1="#25463C", m2="#193830", ini="#D0B46E", borde="#3E5D50"),
    "azul": dict(nombre="Azul noche", fondo="#15233A", texto="#F4F0E7", sec="#B4BCCB", linea="#BC983A", aro="#CBA53C",
                 oro="#DEBF68", m1="#263852", m2="#1B2A43", ini="#D0B46E", borde="#3E506C"),
    "negro": dict(nombre="Negro", fondo="#0D0C0A", texto="#F6F1E8", sec="#B3ACA1", linea="#B8952F", aro="#C9A227",
                  oro="#D8B95A", m1="#2A2620", m2="#1B1814", ini="#C9AE68", borde="#40382A"),
}
LARGO_FRASE = 140
_ELEGIR = {"papel": (tuple(PAPELES), "a3"), "orientacion": (("horizontal", "vertical"), "horizontal"),
           "fondo": (tuple(FONDOS), "marfil"), "fotos": (("color", "calida"), "color")}
_PRENDER = {"titulo": True, "nombre": True, "fechas": True, "cercanos": True, "filete": True, "imprenta": False}


def opciones(datos, memorial):
    """Lo que venga por la URL, limpio y completo. Un valor raro es como si no viniera."""
    op = {}
    for clave, (valores, normal) in _ELEGIR.items():
        valor = str(datos.get(clave) or "").strip().lower()
        op[clave] = valor if valor in valores else normal
    for clave, normal in _PRENDER.items():
        valor = str(datos.get(clave, "")).strip().lower()
        op[clave] = True if valor in ("1", "true", "si", "sí", "on") else False if valor in ("0", "false", "no", "off") else normal
    # Una frase vacía es una decisión: sin frase. Si no viene, la del memorial.
    frase = datos.get("frase")
    op["frase"] = _recorta(_limpio(memorial.get("frase") if frase is None else frase), LARGO_FRASE)
    return op


def medidas_texto(pagina):
    """'42 × 29,7 cm', para mostrar."""
    return " × ".join(("%.1f" % (v / 10)).replace(".0", "").replace(".", ",") for v in (pagina["ancho"], pagina["alto"])) + " cm"


def _se_escribe(c):
    """Las letras que trae fuentes/ (los mismos rangos de prepara_fuentes.py)."""
    n = ord(c)
    return 0x20 <= n < 0x7F or 0xA0 < n < 0x180 and n != 0xAD or 0x2010 <= n < 0x2028 or 0x2030 <= n < 0x205F


def _limpio(texto):
    """El texto en una sola línea y solo con letras que se pueden imprimir.

    Se hace antes de componer para que un emoji no deje un hueco en el renglón. Lo que
    tenga una letra latina equivalente la usa (ﬁ, ế, letras de ancho completo).
    """
    salida = ""
    for c in unicodedata.normalize("NFC", str(texto or "")):
        if _se_escribe(c):
            salida += c
        elif unicodedata.category(c) not in ("Cf", "Mn", "Me"):
            salida += "".join(d for d in unicodedata.normalize("NFKD", c) if _se_escribe(d)) or " "
    return " ".join(salida.split())


def _recorta(texto, largo):
    if len(texto) <= largo:
        return texto
    corto = texto[:largo - 1]
    return (corto.rsplit(" ", 1)[0] if " " in corto else corto).rstrip(" ,;:.-–—") + "…"


# ==========================================
# 2. DEL ÁRBOL AL PAPEL
# ==========================================
def _mezcla(color, fondo, cuanto):
    pares = [(int(color[i:i + 2], 16), int(fondo[i:i + 2], 16)) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(a * cuanto + b * (1 - cuanto)) for a, b in pares)


def _iniciales(nombre):
    p = [x for x in re.findall(r"\w+", unicodedata.normalize("NFC", nombre)) if x.lower() not in ("de", "del", "la", "las", "los", "y")]
    p = p[:2] if len(p) < 4 else [p[0], p[-2]]
    return "".join(unicodedata.normalize("NFD", x[0])[0].upper() for x in p)


def _foto_util(url):
    """La dirección de la foto; vacía si no sirve o si es la silueta gris que se pone al crear el memorial."""
    url = str(url or "").strip()
    return url if re.match(r"(https?://|/|data:image/)", url) and "blank-profile-picture" not in url else ""


def _hoja(clave, orientacion):
    """Ancho, alto, distancia del filete al borde, margen y tamaño del papel respecto a A3."""
    ancho, alto = PAPELES[clave] if orientacion == "vertical" else PAPELES[clave][::-1]
    papel = math.sqrt(ancho * alto / (297 * 420))
    filete = max(8, 10 * papel)      # el marco de vidrio tapa hasta 5 mm
    return ancho, alto, filete, filete + 10 * papel, papel


def _escala(dibujo, ancho, alto, margen, papel):
    """Milímetros por unidad del motor. Tiene tope: una familia chica lleva aire, no letras de cartel."""
    return min((ancho - 2 * margen) / dibujo["ancho"], (alto - 2 * margen) / dibujo["alto"], TOPE * papel)


TOPE = .42       # en A3: retratos de 35 mm y el de la persona homenajeada de 66


def compone_pagina(memorial, familiares, op, componer=arbol.componer):
    """La hoja lista para pintar: medidas, colores, piezas en orden de pintado y avisos."""
    ancho, alto, filete, margen, papel = _hoja(op["papel"], op["orientacion"])
    color, nombre, avisos = FONDOS[op["fondo"]], _limpio(memorial.get("nombre")), []

    gente, ilegibles = [], []
    if op["nombre"] and not nombre and str(memorial.get("nombre") or "").strip():
        ilegibles.append(str(memorial["nombre"]).strip()[:40])
    for f in familiares:
        # Personas cercanas son las que no tienen un parentesco conocido.
        if not op["cercanos"] and arbol.papel(f.get("relacion")) is None:
            continue
        p = dict(f, nombre=_limpio(f.get("nombre")), relacion=_limpio(f.get("relacion")))
        if not op["fechas"]:     # sin años, pero quien ya murió sigue con su aro y su Q.E.P.D.
            p.update(nacimiento="", fallecimiento="", vive=0 if arbol.fallecido(f) else f.get("vive"))
        if not p["nombre"] and str(f.get("nombre") or "").strip():
            ilegibles.append(str(f["nombre"]).strip()[:40])
        gente.append(p)
    if ilegibles:
        avisos.append({"tipo": "letras", "texto": "No podemos imprimir las letras de %s. Escribe el nombre con letras latinas para que salga." %
                       (" y ".join(ilegibles) if len(ilegibles) < 3 else "%s, %s y %d más" % (*ilegibles[:2], len(ilegibles) - 2))})

    dibujo = componer({
        "nombre": nombre if op["nombre"] else "", "fechas": _limpio(memorial.get("fechas")) if op["fechas"] else "",
        "dedicatoria": op["frase"], "encabezado": "Árbol familiar" if op["titulo"] else "",
    }, gente, (ancho - 2 * margen) / (alto - 2 * margen), "cuadro")

    k = _escala(dibujo, ancho, alto, margen, papel)
    x0 = (ancho - dibujo["ancho"] * k) / 2
    # Centro óptico: lo que está en la mitad exacta se ve caído.
    y0 = margen + (alto - 2 * margen - dibujo["alto"] * k) * .46
    piezas = []

    def circulo(cx, cy, r, trazo=None, grosor=0, **relleno):
        piezas.append(dict({"tipo": "circulo", "cx": cx, "cy": cy, "r": r, "relleno": None, "trazo": trazo, "grosor": grosor}, **relleno))

    def texto(l, tono):
        piezas.append({"tipo": "texto", "x": x0 + l["x"] * k, "y": y0 + l["y"] * k, "ancla": l["ancla"], "fuente": l["fuente"],
                       "cuerpo": l["cuerpo"] * k, "aire": l["aire"] * k, "texto": l["texto"], "color": color[tono]})

    if op["filete"]:
        for d, grosor, tono in ((filete, .38, color["linea"]), (filete + 2.2 * papel, .13, _mezcla(color["linea"], color["fondo"], .8))):
            piezas.append({"tipo": "rect", "x": d, "y": d, "w": ancho - 2 * d, "h": alto - 2 * d, "relleno": None, "trazo": tono, "grosor": grosor * papel})
    if dibujo["lineas"]:
        piezas.append({"tipo": "trazo", "tramos": [[(y0 if i % 2 else x0) + v * k for i, v in enumerate(l)] for l in dibujo["lineas"]],
                       "color": color["linea"], "grosor": .4 * papel})
    fuente, cuerpo = arbol.ESTILOS["cuadro"]["rotulo"]
    for r in dibujo["rotulos"]:
        texto(dict(r, ancla="medio", fuente=fuente, cuerpo=cuerpo, aire=0), "sec")

    fotos = {p["id"]: (p["nombre"], p.get("foto_url")) for p in gente}
    fotos[0] = nombre, memorial.get("foto")
    for p in dibujo["personas"]:
        cx, cy, r, (quien, url) = x0 + p["cx"] * k, y0 + p["cy"] * k, p["r"] * k, fotos[p["id"]]
        circulo(cx, cy, r, degradado=[color["m1"], color["m2"]])
        c = .62 * p["r"]
        texto(dict(x=p["cx"], y=p["cy"] + .32 * c, ancla="medio", fuente="cormorant500", cuerpo=c, aire=.04 * c, texto=_iniciales(quien)), "ini")
        if _foto_util(url):
            piezas.append({"tipo": "foto", "cx": cx, "cy": cy, "r": r, "url": _foto_util(url), "id": p["id"], "de": quien,
                           "calida": op["fotos"] == "calida", "fondo": color["m2"]})
        circulo(cx, cy, r, color["borde"], .15 * papel)
        if p["fallecio"]:
            circulo(cx, cy, r + p["aro"] * k, color["aro"], (.35 if p["id"] else .6) * papel)
        for l in p["textos"]:
            texto(l, {"nombre": "texto", "relacion": "sec", "fechas": "oro"}[l["tipo"]])
    for l in dibujo["titulo"]:
        texto(l, {"nombre": "texto", "fechas": "oro", "dedicatoria": "sec", "encabezado": "oro"}[l["tipo"]])
    piezas = [p for p in piezas if p["tipo"] != "texto" or p["texto"]]

    if _escala(dibujo, alto, ancho, margen, papel) > 1.2 * k:
        otra = "horizontal" if op["orientacion"] == "vertical" else "vertical"
        avisos.append({"tipo": "orientacion", "orientacion": otra, "texto": "Con la hoja en %s, esta familia se ve más grande." % otra})
    aviso = _aviso_de_letra(dibujo, op, k)
    return {"ancho": ancho, "alto": alto, "sangria": 3 if op["imprenta"] else 0, "marcas": op["imprenta"], "fondo": color["fondo"],
            "titulo_documento": "Árbol familiar de " + nombre if nombre else "Árbol familiar", "piezas": piezas,
            "avisos": avisos + ([aviso] if aviso else [])}


def _aviso_de_letra(dibujo, op, k):
    """Si la letra más chica no se va a leer, o solo se lee de cerca, dice qué papel la arregla."""
    chica = min([l["cuerpo"] for p in dibujo["personas"] for l in p["textos"]] + [l["cuerpo"] for l in dibujo["titulo"]] + [99])
    if chica * k >= 2:
        return None
    area = lambda clave: PAPELES[clave][0] * PAPELES[clave][1]
    mide = {}
    for clave in sorted(PAPELES, key=area):
        if area(clave) > area(op["papel"]):
            ancho, alto, _, margen, papel = _hoja(clave, op["orientacion"])
            mide[clave] = chica * _escala(dibujo, ancho, alto, margen, papel)
    queda = ("%.1f" % (chica * k)).replace(".", ",")
    if chica * k >= 1.6:
        comodo = next((c for c in mide if mide[c] >= 2), None)
        texto = "La letra más chica queda de %s mm: se lee, pero de cerca." % queda
        return dict({"tipo": "lectura", "texto": texto}, **{"papel": comodo, "texto": texto + " En %s se lee con comodidad." % NOMBRES_PAPEL[comodo]} if comodo else {})
    texto = "Son muchas personas para este papel: la letra más chica queda de %s mm y cuesta leerla." % queda
    if not mide:
        return {"tipo": "letra", "texto": texto + " Puedes quitar las personas cercanas para que las demás crezcan." * op["cercanos"]}
    mejor = next((c for c in mide if mide[c] >= 2), max(mide, key=mide.get))
    return {"tipo": "letra", "papel": mejor, "texto": texto + " En %s se lee %s." % (
        NOMBRES_PAPEL[mejor], "bien" if mide[mejor] >= 2 else "mejor")}


# ==========================================
# 3. LA VISTA PREVIA (SVG)
# ==========================================
_CSS = {"cormorant500": ("'Cormorant Garamond',serif", 500, ""), "cormorant600": ("'Cormorant Garamond',serif", 600, ""),
        "cormorant500i": ("'Cormorant Garamond',serif", 500, ' font-style="italic"'), "inter400": ("Inter,sans-serif", 400, ""),
        "inter500": ("Inter,sans-serif", 500, ""), "inter600": ("Inter,sans-serif", 600, "")}
_ANCLAS = {"inicio": "start", "medio": "middle", "fin": "end"}
# Gris cálido parejo para fotos de épocas y cámaras distintas.
_CALIDA = (.235, .73, .075, 0, .004), (.228, .712, .072, 0, -.004), (.215, .67, .067, 0, -.012)


def _n(v):
    """Un número corto. La milésima de milímetro sobra para cualquier imprenta."""
    corto = ("%.3f" % v).rstrip("0").rstrip(".")
    return "0" if corto == "-0" else corto


def _pixeles(r):
    """Lado de la foto para imprimirla a 300 puntos por pulgada."""
    return min(1600, math.ceil(2 * r / 25.4 * 300))


def a_svg(pagina, foto=lambda url, px: url):
    """El papel ya cortado, tal como va a quedar. Todo texto y toda dirección van escapados."""
    seguro = lambda t: html.escape(str(t), quote=True)
    ancho, alto, defs, o = _n(pagina["ancho"]), _n(pagina["alto"]), {}, []

    def pinta(p):
        salida = ' fill="%s"' % (p.get("relleno") or "none")
        return salida + (' stroke="%s" stroke-width="%s"' % (p["trazo"], _n(p["grosor"])) if p.get("trazo") else "")

    for n, p in enumerate(pagina["piezas"]):
        if p["tipo"] == "rect":
            o.append('<rect x="%s" y="%s" width="%s" height="%s"%s/>' % (*(_n(p[c]) for c in "xywh"), pinta(p)))
        elif p["tipo"] == "trazo":
            d = "".join(("M%s %sL%s %s" if len(t) == 4 else "M%s %sQ%s %s %s %s") % tuple(map(_n, t)) for t in p["tramos"])
            o.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s"/>' % (d, p["color"], _n(p["grosor"])))
        elif p["tipo"] == "circulo":
            relleno = pinta(p)
            if p.get("degradado"):
                tonos = tuple(p["degradado"])
                m = "cf-m%d" % len(defs)
                m = defs.setdefault(tonos, (m, '<linearGradient id="%s" x1="0" y1="0" x2="0" y2="1"><stop stop-color="%s"/>'
                                               '<stop offset="1" stop-color="%s"/></linearGradient>' % (m, *tonos)))[0]
                relleno = ' fill="url(#%s)"' % m
            o.append('<circle cx="%s" cy="%s" r="%s"%s/>' % (_n(p["cx"]), _n(p["cy"]), _n(p["r"]), relleno))
        elif p["tipo"] == "foto":
            cx, cy, r = _n(p["cx"]), _n(p["cy"]), _n(p["r"])
            defs[n] = 0, '<clipPath id="cf-c%d"><circle cx="%s" cy="%s" r="%s"/></clipPath>' % (n, cx, cy, r)
            if p.get("calida"):
                matriz = " ".join("%g %g %g %g %g" % f for f in _CALIDA) + " 0 0 0 1 0"
                defs["calida"] = 0, ('<filter id="cf-calida" color-interpolation-filters="sRGB" x="0" y="0" width="1" height="1">'
                                     '<feColorMatrix values="%s"/></filter>' % matriz)
            o.append('<g clip-path="url(#cf-c%d)"><image href="%s" x="%s" y="%s" width="%s" height="%s" preserveAspectRatio="xMidYMid slice"%s/></g>' % (
                n, seguro(foto(p["url"], _pixeles(p["r"]))), _n(p["cx"] - p["r"]), _n(p["cy"] - p["r"]), _n(2 * p["r"]), _n(2 * p["r"]),
                ' filter="url(#cf-calida)"' if p.get("calida") else ""))
        else:
            familia, peso, estilo = _CSS[p["fuente"]]
            # El navegador deja aire también después de la última letra: centrado, hay que correrlo medio.
            x = p["x"] + (p["aire"] / 2 if p["ancla"] == "medio" else 0)
            o.append('<text x="%s" y="%s" text-anchor="%s" font-family="%s" font-weight="%d"%s font-size="%s"%s fill="%s">%s</text>' % (
                _n(x), _n(p["y"]), _ANCLAS[p["ancla"]], familia, peso, estilo, _n(p["cuerpo"]),
                ' letter-spacing="%s"' % _n(p["aire"]) if p["aire"] else "", p["color"], seguro(p["texto"])))
    # Sin ligaduras: el PDF escribe letra por letra y los dos tienen que verse iguales.
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %s %s" width="%smm" height="%smm" role="img" aria-label="%s" '
            'style="font-variant-numeric:lining-nums;font-variant-ligatures:none;font-kerning:normal;text-rendering:geometricPrecision">'
            '<defs>%s</defs><rect width="%s" height="%s" fill="%s"/>\n%s</svg>') % (
        ancho, alto, ancho, alto, seguro(pagina["titulo_documento"]), "".join(d for _, d in defs.values()), ancho, alto, pagina["fondo"], "\n".join(o))


# ==========================================
# 4. LO QUE SE IMPRIME (PDF)
# ==========================================
class FaltanLetras(Exception):
    """No está la carpeta fuentes/ o le falta un archivo."""


CARPETA_FUENTES = Path(__file__).resolve().with_name("fuentes")
MM = 72 / 25.4                 # puntos por milímetro
AFUERA = 10                    # lo que crece la hoja por cada lado para que quepan las marcas de corte
# Lo que el servidor puede abrir sin quedarse sin memoria. Una foto normal de celular se lee ya reducida;
# las progresivas y los demás formatos hay que abrirlos enteros, y por eso les cabe menos. El WEBP gasta
# el doble que los otros: guarda a la vez lo que va descifrando y la imagen ya abierta.
MEGAPIXELES, MEGAPIXELES_ENTERA, MEGAPIXELES_WEBP = 51, 24, 13


@lru_cache(maxsize=2)
def _letras(carpeta):
    """Las letras de fuentes/ listas para incrustar: por cada clave, sus medidas y los trozos de PDF que no cambian."""
    try:
        fichas = json.loads((carpeta / "fuentes.json").read_text(encoding="utf-8"))
        archivos = {clave: (carpeta / fichas[clave]["archivo"]).read_bytes() for clave in _CSS}
    except (OSError, ValueError, KeyError) as error:
        raise FaltanLetras("Faltan las letras del cuadro en %s (%s)" % (carpeta, error)) from error
    for clave, datos in archivos.items():
        f = fichas[clave]
        mil = lambda v: _n(v * 1000 / f["unidades"])
        # El prefijo le dice al lector que es un recorte y no la letra completa.
        nombre = "".join(chr(65 + b % 26) for b in hashlib.md5(datos).digest()[:6]) + "+" + f["nombre"]
        anchos, letra_de = {}, {}
        for c, (glifo, ancho) in f["glifos"].items():
            anchos[glifo] = ancho
            letra_de[glifo] = min(c, letra_de.get(glifo, c))
        filas = ["<%04X> <%04X>" % (g, ord(c)) for g, c in sorted(letra_de.items())]
        f["archivo"], f["largo"] = zlib.compress(datos, 9), len(datos)
        f["descriptor"] = "/Type/FontDescriptor/FontName/%s/Flags %d/FontBBox[%s]/ItalicAngle %s/Ascent %s/Descent %s/CapHeight %s/StemV %d" % (
            nombre, 4 + 2 * clave.startswith("cormorant") + 64 * bool(f["italica"]), " ".join(map(mil, f["caja"])), _n(f["italica"]),
            mil(f["ascendente"]), mil(f["descendente"]), mil(f["mayuscula"]), 50 + (f["peso"] / 65) ** 2)
        f["descendiente"] = ("/Type/Font/Subtype/CIDFontType2/BaseFont/%s/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
                             "/CIDToGIDMap/Identity/W[0[%s]]" % (nombre, " ".join(mil(anchos.get(g, 0)) for g in range(max(anchos) + 1))))
        f["fuente"] = "/Type/Font/Subtype/Type0/BaseFont/%s/Encoding/Identity-H" % nombre
        # Lo que permite copiar y buscar el texto, con sus tildes.
        f["a_texto"] = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def\n"
                        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n" +
                        "".join("%d beginbfchar\n%s\nendbfchar\n" % (len(filas[i:i + 100]), "\n".join(filas[i:i + 100])) for i in range(0, len(filas), 100)) +
                        "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend").encode()
    return fichas


@lru_cache(maxsize=1)
def _srgb():
    """El perfil de color sRGB, sin la fecha ni la firma que Pillow le pone al crearlo: mismos datos, mismo PDF."""
    b = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    b[24:36], b[84:100] = bytes((7, 230, 0, 1, 0, 1)) + bytes(6), bytes(16)
    return bytes(b)


def _perfil(datos):
    """El perfil de color de una foto. None si no trae, si ya es sRGB o si está dañado: el navegador también lo ignora."""
    try:
        perfil = ImageCms.ImageCmsProfile(io.BytesIO(datos))
        # "Display P3 Gamut with sRGB Transfer" es otro: por eso se mira cómo empieza.
        return None if ImageCms.getProfileDescription(perfil).startswith("sRGB") else perfil
    except (OSError, ImageCms.PyCMSError):
        return None


def _reducida(im, px):
    """La imagen a pocas veces el tamaño que se va a imprimir. Lo que sigue (color, transparencia) ya no pesa."""
    if im.mode.startswith("I"):       # un gris de 16 bits, como lo dejan algunos escáneres
        im = im.convert("I").point(lambda v: v * (1 / 256) + 0).convert("L")
    elif im.mode in ("1", "P", "PA"):
        im = im.convert("RGBA" if "transparency" in im.info or im.mode == "PA" else "RGB")
    veces = min(im.size) // (2 * px)
    return im.reduce(veces) if veces > 1 else im


def _foto_lista(datos, px, calida, fondo):
    """(JPEG, ancho, alto) listo para incrustar. Lanza si la imagen está dañada o es una trampa."""
    im = Image.open(io.BytesIO(datos), formats=("JPEG", "PNG", "WEBP", "GIF"))
    de_celular = im.format in ("JPEG", "MPO")     # MPO: el JPEG con vista previa de varios celulares
    entera = not de_celular or "progressive" in im.info
    tope = MEGAPIXELES_WEBP if im.format == "WEBP" else MEGAPIXELES_ENTERA if entera else MEGAPIXELES
    if im.width * im.height > tope * 1e6:
        raise ValueError("Imagen demasiado grande: %d × %d" % im.size)
    exif, perfil = im.getexif(), _perfil(im.info.get("icc_profile") or b"")
    # La que ya sirve va tal cual, sin perder calidad. Pero nunca con el lugar donde la tomaron.
    tal_cual = (im.format == "JPEG" and im.mode == "RGB" and not calida and not perfil and min(im.size) <= 1.5 * px
                and max(im.size) <= 4 * px and len(datos) < min(2e6, 1.5 * im.width * im.height)
                and exif.get(0x0112, 1) == 1 and 0x8825 not in exif and b"GPSLatitude" not in datos)
    if de_celular and not tal_cual:
        im.draft(None, (px, px))      # se lee ya reducida, sin gastar memoria
    im.load()                         # aquí falla la que llegó cortada
    if tal_cual:
        return datos, im.width, im.height
    im = ImageOps.exif_transpose(_reducida(im, px))
    if perfil and im.mode in ("RGB", "CMYK", "L"):
        try:
            im = ImageCms.profileToProfile(im, perfil, ImageCms.createProfile("sRGB"), outputMode="RGB")
        except ImageCms.PyCMSError:
            pass                      # un perfil que no es para fotos: la foto vale más que su perfil
    if "A" in im.getbands() or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, fondo), im)
    lado = min(px, *im.size)
    im = ImageOps.fit(im.convert("RGB"), (lado, lado))
    if calida:
        im = im.convert("RGB", tuple(v * 255 if n == 4 else v for f in _CALIDA for n, v in enumerate(f) if n != 3))
    salida = io.BytesIO()
    im.save(salida, "JPEG", quality=92, subsampling=0)
    return salida.getvalue(), lado, lado


def _pedida(p):
    """Lo que distingue a una foto de otra: la misma imagen en dos tamaños son dos."""
    return p["url"], _pixeles(p["r"]), p["calida"], p["fondo"]


_de_a_una = threading.Lock()          # abrir una foto gasta memoria: nunca dos a la vez, aunque se hagan dos cuadros


def reune_fotos(pagina, traer_foto, plazo=30, a_la_vez=4):
    """(fotos, faltan, chicas): las imágenes listas para a_pdf y los nombres de quienes
    se quedaron sin foto o la tienen muy pequeña para este papel.

    traer_foto(url, px) devuelve los bytes de la imagen o None. Se piden varias a la vez y la
    que no llegue dentro del plazo, en segundos, se deja: nadie se queda sin su cuadro por una foto.
    """
    de_quien = {}
    for p in pagina["piezas"]:
        if p["tipo"] == "foto":
            de_quien.setdefault(_pedida(p), []).append(p["de"])

    def una(url, px, calida, fondo):
        datos = traer_foto(url, px)
        if not datos:
            return None
        with _de_a_una:
            return _foto_lista(datos, px, calida, fondo)

    fotos, cuadrilla = {}, ThreadPoolExecutor(a_la_vez)
    try:
        pedidos = {cuadrilla.submit(una, *clave): clave for clave in de_quien}
        for hecho in as_completed(pedidos, timeout=plazo):
            try:
                if hecho.result():
                    fotos[pedidos[hecho]] = hecho.result()
            except Exception as error:
                print("[!] Foto del cuadro que no se pudo usar: %s" % error)
    except SeAcaboElPlazo:
        print("[!] Se acabó el plazo con %d de %d fotos del cuadro" % (len(fotos), len(de_quien)))
    finally:
        cuadrilla.shutdown(wait=False, cancel_futures=True)
    faltan = [n for clave, nombres in de_quien.items() if clave not in fotos for n in nombres]
    # Con menos de la mitad de los puntos pedidos (150 por pulgada) la cara ya se ve borrosa.
    chicas = [n for clave, nombres in de_quien.items() if clave in fotos and min(fotos[clave][1:]) < clave[1] / 2 for n in nombres]
    return fotos, faltan, chicas


class _Escritor:
    """Un archivo PDF: objetos numerados y, al final, la tabla que dice dónde quedó cada uno."""

    def __init__(self):
        self.b, self.sitios = io.BytesIO(), []
        self.b.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")

    def aparta(self):
        self.sitios.append(None)
        return len(self.sitios)

    def pon(self, cuerpo, datos=None, comprime=True, numero=None):
        """Escribe un objeto (con sus datos, si los lleva) y devuelve su número."""
        numero = numero or self.aparta()
        self.sitios[numero - 1] = self.b.tell()
        if datos is not None:
            if comprime:
                cuerpo, datos = cuerpo + "/Filter/FlateDecode", zlib.compress(datos, 9)
            cuerpo += "/Length %d" % len(datos)
        self.b.write(("%d 0 obj\n<<%s>>\n" % (numero, cuerpo)).encode("ascii"))
        if datos is not None:
            self.b.write(b"stream\n" + datos + b"\nendstream\n")
        self.b.write(b"endobj\n")
        return numero

    def termina(self, raiz, info):
        firma, inicio = hashlib.md5(self.b.getvalue()).hexdigest(), self.b.tell()
        tabla = "".join("%010d 00000 n \n" % s for s in self.sitios)
        self.b.write(("xref\n0 %d\n0000000000 65535 f \n%strailer\n<</Size %d/Root %d 0 R/Info %d 0 R/ID[<%s><%s>]>>\nstartxref\n%d\n%%%%EOF\n" % (
            len(self.sitios) + 1, tabla, len(self.sitios) + 1, raiz, info, firma, firma, inicio)).encode("ascii"))
        return self.b.getvalue()


def _tinta(color, orden):
    return " ".join(_n(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5)) + " " + orden


def _redondel(cx, cy, r):
    """Un círculo con cuatro curvas; se aparta del exacto menos de tres diezmilésimas del radio."""
    c = r * .5522847498
    curvas = ((r, c, c, r, 0, r), (-c, r, -r, c, -r, 0), (-r, -c, -c, -r, 0, -r), (c, -r, r, -c, r, 0))
    return "%s %s m " % (_n(cx + r), _n(cy)) + " ".join(
        " ".join(_n(v + (cy if i % 2 else cx)) for i, v in enumerate(q)) + " c" for q in curvas) + " h"


def _renglon(p, f):
    """El texto en su sitio, con el mismo kerning y el mismo aire que pone el navegador. Una letra que no exista se omite."""
    letras = [c for c in p["texto"] if c in f["glifos"]]
    mil, grupos, ancho = 1000 / f["unidades"], ["<"], 0
    for n, c in enumerate(letras):
        glifo, avance = f["glifos"][c]
        junta = f["pares"].get(c + letras[n + 1], 0) if n + 1 < len(letras) else 0
        grupos.append("%04X" % glifo + (">%s<" % _n(-junta * mil) if junta else ""))
        ancho += (avance + junta) / f["unidades"] * p["cuerpo"] + p["aire"]
    x = p["x"] - {"inicio": 0, "medio": (ancho - p["aire"]) / 2, "fin": ancho}[p["ancla"]]
    return "BT %s /%s %s Tf %s Tc 1 0 0 -1 %s %s Tm [%s>]TJ ET" % (
        _tinta(p["color"], "rg"), p["fuente"], _n(p["cuerpo"]), _n(p["aire"]), _n(x), _n(p["y"]), "".join(grupos))


def a_pdf(pagina, fotos=None, fuentes=None):
    """El PDF de una sola página, del tamaño exacto del papel. Mismas piezas, mismos bytes.

    fotos es lo que devuelve reune_fotos. Donde falte una se ven las iniciales que ya van debajo.
    """
    letras, pdf = _letras(Path(fuentes or CARPETA_FUENTES)), _Escritor()
    ancho, alto, sangria = pagina["ancho"], pagina["alto"], pagina["sangria"]
    afuera = AFUERA if pagina["marcas"] else 0
    # Todo se sigue escribiendo en milímetros y hacia abajo, igual que en la vista previa.
    o = ["%.7f 0 0 -%.7f %.5f %.5f cm" % (MM, MM, afuera * MM, (alto + afuera) * MM)]
    # Sin sangría se pinta un poco de más: la hoja recorta y no asoma una línea blanca en el borde.
    borde = sangria or 1
    o.append("%s %s %s %s %s re f" % (_tinta(pagina["fondo"], "rg"), *map(_n, (-borde, -borde, ancho + 2 * borde, alto + 2 * borde))))
    imagenes, degradados, usadas = {}, {}, set()

    def pinta(p):
        """Relleno y borde del trazado que se acaba de escribir."""
        antes = (_tinta(p["relleno"], "rg") + " " if p.get("relleno") else "") + (
            "%s %s w " % (_tinta(p["trazo"], "RG"), _n(p["grosor"])) if p.get("trazo") else "")
        return antes, " B" if p.get("relleno") and p.get("trazo") else " f" if p.get("relleno") else " S" if p.get("trazo") else " n"

    for p in pagina["piezas"]:
        if p["tipo"] == "rect":
            antes, orden = pinta(p)
            o.append("%s%s %s %s %s re%s" % (antes, *(_n(p[c]) for c in "xywh"), orden))
        elif p["tipo"] == "trazo":
            curvas = ["%s %s w" % (_tinta(p["color"], "RG"), _n(p["grosor"]))]
            for t in p["tramos"]:
                if len(t) == 6:       # el PDF solo tiene curvas cúbicas: esta es la misma cuadrática
                    x1, y1, vx, vy, x2, y2 = t
                    t = x1, y1, (x1 + 2 * vx) / 3, (y1 + 2 * vy) / 3, (x2 + 2 * vx) / 3, (y2 + 2 * vy) / 3, x2, y2
                curvas.append(("%s %s m %s %s l" if len(t) == 4 else "%s %s m %s %s %s %s %s %s c") % tuple(map(_n, t)))
            o.append(" ".join(curvas) + " S")
        elif p["tipo"] == "circulo":
            if p.get("degradado"):
                g = degradados.setdefault(tuple(p["degradado"]), "G%d" % len(degradados))
                o.append("q %s W n %s 0 0 %s %s %s cm /%s sh Q" % (
                    _redondel(p["cx"], p["cy"], p["r"]), *map(_n, (2 * p["r"], 2 * p["r"], p["cx"] - p["r"], p["cy"] - p["r"])), g))
            else:
                antes, orden = pinta(p)
                o.append(antes + _redondel(p["cx"], p["cy"], p["r"]) + orden)
        elif p["tipo"] == "foto":
            clave = _pedida(p)
            if clave not in imagenes and clave in (fotos or {}):
                datos, w, h = fotos[clave]
                imagenes[clave] = w, h, "I%d" % len(imagenes), pdf.pon(
                    "/Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8/Interpolate true/Filter/DCTDecode" % (w, h),
                    datos, comprime=False)
            if clave in imagenes:
                w, h, nombre, _ = imagenes[clave]
                mm = 2 * p["r"] / min(w, h)      # el lado corto llena el círculo; lo que sobra queda fuera
                o.append("q %s W n %s 0 0 %s %s %s cm /%s Do Q" % (
                    _redondel(p["cx"], p["cy"], p["r"]), *map(_n, (w * mm, -h * mm, p["cx"] - w * mm / 2, p["cy"] + h * mm / 2)), nombre))
        else:
            usadas.add(p["fuente"])
            o.append(_renglon(p, letras[p["fuente"]]))
    if pagina["marcas"]:
        o.append("0 0 0 RG .09 w " + " ".join("%s %s m %s %s l" % tuple(map(_n, t)) for x, y, dx, dy in (
            (0, 0, -1, -1), (ancho, 0, 1, -1), (0, alto, -1, 1), (ancho, alto, 1, 1))
            for t in ((x + 4 * dx, y, x + 9 * dx, y), (x, y + 4 * dy, x, y + 9 * dy))) + " S")

    contenido = pdf.pon("", "\n".join(o).encode("ascii"))
    perfil = pdf.pon("/N 3/Alternate/DeviceRGB", _srgb())
    fuentes_pdf = []
    for clave in sorted(usadas):
        f = letras[clave]
        archivo = pdf.pon("/Filter/FlateDecode/Length1 %d" % f["largo"], f["archivo"], comprime=False)
        descriptor = pdf.pon(f["descriptor"] + "/FontFile2 %d 0 R" % archivo)
        descendiente = pdf.pon(f["descendiente"] + "/FontDescriptor %d 0 R" % descriptor)
        a_texto = pdf.pon("", f["a_texto"])
        fuentes_pdf.append("/%s %d 0 R" % (clave, pdf.pon(f["fuente"] + "/DescendantFonts[%d 0 R]/ToUnicode %d 0 R" % (descendiente, a_texto))))
    tonos = "".join("/%s<</ShadingType 2/ColorSpace/DeviceRGB/Coords[0 0 0 1]/Extend[true true]/Function"
                    "<</FunctionType 2/Domain[0 1]/N 1/C0[%s]/C1[%s]>>>>" % (g, _tinta(a, ""), _tinta(b, "")) for (a, b), g in degradados.items())
    caja = lambda aire: "[%s]" % " ".join("%.4f" % (v * MM) for v in (afuera - aire, afuera - aire, afuera + ancho + aire, afuera + alto + aire))
    paginas = pdf.aparta()
    hoja = pdf.pon("/Type/Page/Parent %d 0 R/MediaBox%s/BleedBox%s/TrimBox%s/Contents %d 0 R/Resources<</ColorSpace<</DefaultRGB[/ICCBased %d 0 R]>>"
                   "/Font<<%s>>/XObject<<%s>>/Shading<<%s>>>>" % (
                       paginas, caja(afuera), caja(sangria), caja(0), contenido, perfil, "".join(fuentes_pdf),
                       "".join("/%s %d 0 R" % i[2:] for i in imagenes.values()), tonos))
    pdf.pon("/Type/Pages/Count 1/Kids[%d 0 R]" % hoja, numero=paginas)
    # Al imprimir en casa no se encoge ni se agranda: el papel ya es del tamaño elegido.
    raiz = pdf.pon("/Type/Catalog/Pages %d 0 R/Lang(es-CO)/ViewerPreferences<</DisplayDocTitle true/PrintScaling/None>>" % paginas)
    info = pdf.pon("/Title<%s>" % ("﻿" + pagina["titulo_documento"]).encode("utf-16-be").hex().upper())
    return pdf.termina(raiz, info)
