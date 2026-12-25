"""Corre todas las pruebas, sin instalar nada.

    python pruebas/corre.py              todas
    python pruebas/corre.py estados      solo los archivos o las pruebas que lleven esa palabra
    python pruebas/corre.py --lista      las muestra sin correrlas

Cada archivo prueba_*.py corre en su propio proceso, con su propia base, y al final los de las
subidas (subidas_memoria.py y subidas_postgres.py van aparte: tardan mucho). Una prueba es una
función que empieza por prueba_ y falla con cualquier excepción. Al final sale con 1 si algo falló.
"""

import glob
import json
import os
import subprocess
import sys
import time
import traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
SUBIDAS = ("subidas_fotos", "subidas_fallas", "subidas_turnos")


def _las_de(modulo, archivo, palabra):
    todas = [(n, f) for n, f in vars(modulo).items() if n.startswith("prueba_") and callable(f)]
    return [(n, f) for n, f in todas if palabra in n] or (todas if palabra in archivo else [])


def corre_un_archivo(archivo, palabra, solo_lista):
    """Ya en el proceso de ese archivo."""
    sys.path.insert(0, AQUI)
    import base
    cuenta = {"bien": 0, "fallas": [], "omitidas": []}
    modulo = __import__(archivo)
    empieza = sys.modules["subidas_base"].empieza if archivo in SUBIDAS else (lambda: None)
    for nombre, prueba in _las_de(modulo, archivo, palabra):
        titulo = " ".join((prueba.__doc__ or nombre).split())
        if solo_lista:
            print(f"  {nombre}  {titulo[:110]}")
            continue
        empezo = time.time()
        try:
            empieza()
            prueba()
        except base.Omitida as e:
            cuenta["omitidas"].append(f"{archivo}.{nombre}: {e}")
            print(f"  omitida  {nombre}: {e}")
        except Exception:
            cuenta["fallas"].append(f"{archivo}.{nombre}")
            print(f"  FALLA    {nombre}\n           {titulo}")
            print("           " + traceback.format_exc().strip().replace("\n", "\n           "))
        else:
            cuenta["bien"] += 1
            print(f"  bien     {nombre} ({time.time() - empezo:.1f} s)")
        sys.stdout.flush()
    print("RESUMEN " + json.dumps(cuenta))


def main():
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    palabra, solo_lista = (argumentos or [""])[0], "--lista" in sys.argv
    if "--archivo" in sys.argv:
        return corre_un_archivo(argumentos[0], (argumentos + [""])[1], solo_lista)

    bien, fallas, omitidas, empezo = 0, [], [], time.time()
    archivos = [os.path.basename(r)[:-3] for r in sorted(glob.glob(os.path.join(AQUI, "prueba_*.py")))]
    for archivo in archivos + list(SUBIDAS):
        ruta = os.path.join(AQUI, archivo + ".py")
        with open(ruta, encoding="utf-8") as f:
            if palabra not in archivo and palabra not in f.read():
                continue
        orden = [sys.executable, "-u", os.path.abspath(__file__), "--archivo", archivo, palabra] + ["--lista"] * solo_lista
        hecho = subprocess.run(orden, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        texto, _, resumen = hecho.stdout.rpartition("RESUMEN ")
        try:
            cuenta = json.loads(resumen.splitlines()[0])
        except (ValueError, IndexError):      # el archivo ni siquiera abrió, o el proceso se cayó
            texto, cuenta = hecho.stdout, {"bien": 0, "fallas": [f"{archivo} (no terminó)"], "omitidas": []}
        if texto.strip():
            print(f"{archivo}\n{texto.rstrip()}\n", flush=True)
        bien += cuenta["bien"]
        fallas += cuenta["fallas"]
        omitidas += cuenta["omitidas"]
    if solo_lista:
        return 0
    print(f"{bien} bien, {len(fallas)} con fallas, {len(omitidas)} omitidas, en {time.time() - empezo:.0f} s")
    for titulo, lista in (("Con fallas", fallas), ("Omitidas", omitidas)):
        for cual in lista:
            print(f"  {titulo}: {cual}")
    return 1 if fallas or not bien else 0


if __name__ == "__main__":
    sys.exit(main())
