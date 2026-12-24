#!/usr/bin/env python3
"""Prepara las letras del cuadro familiar. Se corre una sola vez, en el equipo de quien desarrolla.

    python3 scripts/prepara_fuentes.py <carpeta con los .ttf originales> fuentes

Busca Cormorant Garamond e Inter (variables o por pesos), saca el peso exacto de
cada una, la recorta a las letras que usamos y anota en fuentes.json lo que el
servidor necesita para escribir el PDF: glifos, anchos y pares de kerning. Así el
servidor no necesita fontTools.

Los originales son los de Google Fonts (ofl/cormorantgaramond y ofl/inter). Su licencia
pide que la acompañen: por eso los OFL-*.txt viajan dentro de fuentes/.

Para ensayar con otras letras, sus familias van al final y se acepta el peso más cercano:

    python3 scripts/prepara_fuentes.py /System/Library/Fonts/Supplemental fuentes_prueba Georgia Arial
"""
import json
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

# clave del motor -> (cuál de las dos familias, peso, itálica)
CLAVES = {
    "cormorant500": (0, 500, False), "cormorant600": (0, 600, False), "cormorant500i": (0, 500, True),
    "inter400": (1, 400, False), "inter500": (1, 500, False), "inter600": (1, 600, False),
}
FAMILIAS = ("Cormorant Garamond", "Inter")
PESOS = {400: "Regular", 500: "Medium", 600: "SemiBold"}
# Latin-1, Latin Extendido A y puntuación general. cuadro.py limpia los textos con estos mismos rangos.
CARACTERES = [*range(0x20, 0x7F), *range(0xA0, 0x180), *range(0x2010, 0x2028), *range(0x2030, 0x205F)]
# Los pares solo entre letras de uso diario: con todas, el archivo pesaría cinco veces más.
CON_PARES = [c for c in CARACTERES if c < 0x100 or c in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026)]


# ==========================================
# 1. ENCONTRAR CADA LETRA
# ==========================================
def fichas(carpeta):
    """Cada .ttf con su familia, su peso (o el rango, si es variable) y si es itálica."""
    for ruta in sorted(Path(carpeta).rglob("*.ttf")):
        try:
            f = TTFont(ruta, lazy=True)
            familias = {f["name"].getDebugName(n) for n in (1, 16)}
            eje = next((e for e in f["fvar"].axes if e.axisTag == "wght"), None) if "fvar" in f else None
            peso = f["OS/2"].usWeightClass
            italica = bool(f["head"].macStyle & 2 or f["OS/2"].fsSelection & 1)
        except Exception as error:
            print("No se pudo leer %s: %s" % (ruta.name, error), file=sys.stderr)
            continue
        if "glyf" in f:
            yield ruta, familias, (eje.minValue, eje.maxValue) if eje else (peso, peso), italica


def busca(lista, familia, peso, italica, exacto):
    lejos = lambda rango: max(rango[0] - peso, peso - rango[1], 0)
    # Los pesos sueltos traen la familia con el peso pegado ("Inter 18pt Medium"); si hay
    # varios, el de menor tamaño óptico: es el que sirve Google Fonts en la página.
    candidatas = [(lejos(rango), rango[0] == rango[1], str(ruta), ruta) for ruta, familias, rango, i in lista
                  if i == italica and any(n and (n == familia or n.startswith(familia + " ") and exacto) for n in familias)]
    if not candidatas or exacto and min(candidatas)[0]:
        sys.exit("Falta %s, peso %d%s" % (familia, peso, " en itálica" if italica else ""))
    return min(candidatas)[3]


def abre(ruta, peso):
    f = TTFont(ruta)
    if "fvar" in f:
        # Los demás ejes quedan en su valor de fábrica, igual que en la página.
        f = instancer.instantiateVariableFont(f, {e.axisTag: peso if e.axisTag == "wght" else e.defaultValue
                                                  for e in f["fvar"].axes}, inplace=True)
    return f


# ==========================================
# 2. LO QUE EL NAVEGADOR HACE SOLO: CIFRAS Y KERNING
# ==========================================
def subtablas(f, tabla, rasgo):
    """Las consultas de un rasgo (lnum, kern) para la escritura latina, en su orden."""
    if tabla not in f or not f[tabla].table.FeatureList:
        return []
    t = f[tabla].table
    escrituras = {e.ScriptTag: e.Script for e in t.ScriptList.ScriptRecord}
    escritura = escrituras.get("latn") or escrituras.get("DFLT")
    if not escritura or not escritura.DefaultLangSys:
        return []
    indices = {i for n in escritura.DefaultLangSys.FeatureIndex
               if t.FeatureList.FeatureRecord[n].FeatureTag == rasgo
               for i in t.FeatureList.FeatureRecord[n].Feature.LookupListIndex}
    # Las de tipo extensión envuelven a la de verdad.
    return [[getattr(s, "ExtSubTable", s) for s in t.LookupList.Lookup[i].SubTable] for i in sorted(indices)]


def cifras_normales(f):
    """Cormorant trae de fábrica cifras de estilo antiguo; la página pide las de altura normal."""
    cambia = {}
    for consulta in subtablas(f, "GSUB", "lnum"):
        for s in consulta:
            cambia.update(getattr(s, "mapping", {}))
    for tabla in f["cmap"].tables:
        if tabla.isUnicode():
            tabla.cmap.update({c: cambia[g] for c, g in tabla.cmap.items() if 0x30 <= c <= 0x39 and g in cambia})


def pares(f, letras):
    """El kerning entre cada par, como lo calcula el navegador: en cada consulta manda la primera subtabla que conoce el par."""
    consultas, salida = subtablas(f, "GPOS", "kern"), {}
    if not consultas and "kern" in f:
        viejos = f["kern"].kernTables[0].kernTable
        return {a + b: viejos[ga, gb] for a, ga in letras.items() for b, gb in letras.items() if viejos.get((ga, gb))}

    def valor(s, a, b):
        """El ajuste de una subtabla, o None si ella no opina de este par."""
        if s.LookupType != 2 or a not in s._cubre:
            return None
        if s.Format == 1:
            return s._pares[a].get(b)
        v = s.Class1Record[s.ClassDef1.classDefs.get(a, 0)].Class2Record[s.ClassDef2.classDefs.get(b, 0)].Value1
        return getattr(v, "XAdvance", 0) or 0
    for s in (s for c in consultas for s in c if s.LookupType == 2):
        s._cubre = set(s.Coverage.glyphs)
        if s.Format == 1:
            s._pares = {a: {r.SecondGlyph: getattr(r.Value1, "XAdvance", 0) or 0 for r in p.PairValueRecord}
                        for a, p in zip(s.Coverage.glyphs, s.PairSet)}
    for a, ga in letras.items():
        for b, gb in letras.items():
            suma = sum(next((v for v in (valor(s, ga, gb) for s in c) if v is not None), 0) for c in consultas)
            if suma:
                salida[a + b] = suma
    return salida


# ==========================================
# 3. RECORTAR Y ANOTAR
# ==========================================
def prepara(ruta, familia, peso, italica, destino):
    f = abre(ruta, peso)
    cifras_normales(f)
    letras = {chr(c): g for c, g in f.getBestCmap().items() if c in CON_PARES}
    kerning = pares(f, letras)

    recorte = subset.Subsetter(subset.Options(hinting=False, layout_features=[], notdef_outline=True, name_IDs=[0, 1, 2, 4, 6, 13, 14],
                                              drop_tables=["GSUB", "GPOS", "GDEF", "kern", "DSIG", "STAT", "MVAR", "meta", "morx", "kerx", "feat", "prop", "BASE", "JSTF", "PCLT", "VDMX", "hdmx", "LTSH", "gasp", "trak", "avar", "HVAR"]))
    recorte.populate(unicodes=CARACTERES)
    recorte.subset(f)
    f.recalcTimestamp = False     # mismas letras de entrada, mismos bytes de salida
    f.save(destino)

    f = TTFont(destino)
    cabeza, os2, orden = f["head"], f["OS/2"], f.getReverseGlyphMap()
    return {
        "archivo": destino.name, "nombre": familia.replace(" ", "").strip(".") + "-" + PESOS[peso] + "Italic" * italica, "peso": peso, "unidades": cabeza.unitsPerEm,
        "ascendente": f["hhea"].ascent, "descendente": f["hhea"].descent,
        "caja": [cabeza.xMin, cabeza.yMin, cabeza.xMax, cabeza.yMax], "italica": f["post"].italicAngle if italica else 0,
        "mayuscula": getattr(os2, "sCapHeight", 0) or f["glyf"]["H"].yMax,
        "glifos": {chr(c): [orden[g], f["hmtx"][g][0]] for c, g in sorted(f.getBestCmap().items())},
        "pares": kerning,
    }


def compara_con_el_motor(salida):
    """arbol.py parte los nombres con anchos anotados a mano. Si estas letras miden otra
    cosa (otra versión, otro peso), en el papel un nombre se montaría sobre el de al lado."""
    sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]
    from arbol import _ANCHOS
    for clave, d in salida.items():
        lejos = {c: (ancho, round(d["glifos"][c][1] * 1000 / d["unidades"])) for c, ancho in _ANCHOS[clave].items()
                 if c not in d["glifos"] or abs(d["glifos"][c][1] * 1000 / d["unidades"] - ancho) > 6}
        if lejos:
            sys.exit("%s no mide lo que arbol.py calcula: %s" % (clave, dict(list(lejos.items())[:8])))
    print("Los anchos son los mismos que usa arbol.py")


def main():
    if len(sys.argv) not in (3, 5):
        sys.exit(__doc__)
    origen, destino, familias = Path(sys.argv[1]), Path(sys.argv[2]), tuple(sys.argv[3:]) or FAMILIAS
    destino.mkdir(parents=True, exist_ok=True)
    lista, salida = list(fichas(origen)), {}
    for clave, (cual, peso, italica) in CLAVES.items():
        ruta = busca(lista, familias[cual], peso, italica, familias == FAMILIAS)
        salida[clave] = d = prepara(ruta, familias[cual], peso, italica, destino / (clave + ".ttf"))
        print("%-14s de %-40s %3d glifos, %5d pares, %3d KB" % (
            clave, ruta.name, len(d["glifos"]), len(d["pares"]), (destino / d["archivo"]).stat().st_size / 1024))
    if familias == FAMILIAS:
        compara_con_el_motor(salida)
    texto = json.dumps(salida, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    (destino / "fuentes.json").write_text(texto, encoding="utf-8")
    print("fuentes.json: %d KB" % (len(texto.encode()) / 1024))


if __name__ == "__main__":
    main()
