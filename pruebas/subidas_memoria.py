"""Prueba 55 de ESPEC_SERVIDOR.md: cuánta memoria gasta el sitio con cada tipo de foto.

    python pruebas/subidas_memoria.py [palabra]

Por cada caso se abre el sitio de verdad (uvicorn, puerto 8852) en un proceso aparte, se le mandan
las fotos por la red y se le pregunta cuál fue su máximo. Falla si alguno pasa de 420 MB.

Los números dependen del equipo. Los que valen para publicar son los de Linux, que es donde corre el
sitio: los da el trabajo «memoria» de .github/workflows/pruebas.yml. El 25 dic 2026 (Ubuntu 24.04,
Python 3.11) la que más gastó fue la de ocho de las peores una tras otra: 343 MB, con el sitio solo en
92. Antes de _devolver_la_memoria() de subidas.py eran 482.
"""
import io
import json
import os
import resource
import subprocess
import sys
import tempfile
import threading

TOPE = 420
EN_MAC = sys.platform == "darwin"


def _maximo():
    """(lo que se compara con el tope, lo que dice getrusage), en MB.

    En Linux son lo mismo. En Mac getrusage cuenta también lo que el programa ya soltó y el sistema
    todavía no recogió: con varias fotos seguidas suma de más. Ahí vale la «huella física», que es
    lo ocupado de verdad, con lo que el sistema haya comprimido."""
    residente = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1e6 if EN_MAC else 1e3)
    if not EN_MAC:
        return residente, residente
    import ctypes
    datos = (ctypes.c_uint64 * 64)()        # rusage_info_v4: 16 bytes de uuid y después números de 64 bits
    assert ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 4, ctypes.byref(datos)) == 0
    return datos[2 + 28] / 1e6, residente   # ri_lifetime_max_phys_footprint


# ==========================================
# LAS FOTOS
# ==========================================
def _dibujo(modo, ancho, alto, cada=8, suave=True):
    """Manchas de colores al azar: pesa como una foto y no se comprime a nada."""
    from PIL import Image
    a, b = ancho // cada, alto // cada
    if modo == "I;16":
        gris = Image.frombytes("L", (a, b), os.urandom(a * b)).resize((ancho, alto), Image.NEAREST)
        return gris.convert("I").point(lambda v: v * 257 + 0).convert("I;16")
    canales = {"RGB": 3, "RGBA": 4, "CMYK": 4, "P": 3}[modo]
    img = Image.frombytes("RGB" if modo == "P" else modo, (a, b), os.urandom(a * b * canales))
    if modo == "P":
        return img.quantize(64).resize((ancho, alto), Image.NEAREST)
    return img.resize((ancho, alto), Image.BILINEAR if suave else Image.NEAREST)


def _guardada(modo, ancho, alto, formato, suave=True, cada=8, **k):
    salida = io.BytesIO()
    _dibujo(modo, ancho, alto, cada, suave).save(salida, formato, **k)
    return salida.getvalue()


GIRADA = b"Exif\x00\x00II*\x00\x08\x00\x00\x00\x01\x00\x12\x01\x03\x00\x01\x00\x00\x00\x06\x00\x00\x00\x00\x00\x00\x00"
P444 = dict(quality=88, progressive=True, subsampling=0)
# Las que se abren enteras van justo por debajo de su límite (cuadro.MEGAPIXELES_*): es lo más que pueden gastar.
FOTOS = {
    "jpeg 12": lambda: _guardada("RGB", 4000, 3000, "JPEG", quality=90),
    "jpeg 48": lambda: _guardada("RGB", 8000, 6000, "JPEG", quality=85),
    "jpeg 108": lambda: _guardada("RGB", 12000, 9000, "JPEG", quality=80),
    "progresiva 12": lambda: _guardada("RGB", 4000, 3000, "JPEG", quality=88, progressive=True),
    "progresiva 24": lambda: _guardada("RGB", 5990, 4000, "JPEG", quality=88, progressive=True),
    "progresiva 24 color completo, girada": lambda: _guardada("RGB", 5990, 4000, "JPEG", exif=GIRADA, **P444),
    "progresiva 18 de imprenta": lambda: _guardada("CMYK", 4990, 3600, "JPEG", **P444),
    "progresiva 24 de imprenta, sin abrir": lambda: _guardada("CMYK", 5990, 4000, "JPEG", **P444),
    "progresiva 48, sin abrir": lambda: _guardada("RGB", 8000, 6000, "JPEG", quality=80, progressive=True),
    "webp 13": lambda: _guardada("RGB", 4330, 3000, "WEBP", quality=88),
    "webp 13 transparente": lambda: _guardada("RGBA", 4330, 3000, "WEBP", quality=88),
    "webp 13 sin pérdida": lambda: _guardada("RGBA", 4330, 3000, "WEBP", suave=False, lossless=True, method=0),
    "png 24": lambda: _guardada("RGB", 5990, 4000, "PNG", suave=False, compress_level=1),
    "png 24 transparente": lambda: _guardada("RGBA", 5990, 4000, "PNG", suave=False, compress_level=1),
    "png 24 con paleta": lambda: _guardada("P", 5990, 4000, "PNG", compress_level=1, transparency=0),
    "png 24 gris de 16": lambda: _guardada("I;16", 5990, 4000, "PNG", cada=10),
    "gif 24": lambda: _guardada("P", 5990, 4000, "GIF"),
    "bmp 6": lambda: _guardada("RGB", 3000, 2100, "BMP"),
    "tiff 24": lambda: _guardada("RGB", 5990, 4000, "TIFF", suave=False, compression="tiff_lzw"),
    "heic de 14 MB": lambda: b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + os.urandom(14 << 20),
    "video de 44 MB": lambda: b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + os.urandom(44 << 20),
    "audio de 31 MB": lambda: b"ID3\x03\x00\x00\x00\x00\x00\x00" + os.urandom(31 << 20),
}
# (nombre, fotos de cada envío, ruta). Los envíos de un caso salen todos a la vez.
UNA = [(n, [[n]], "subir_audio_voz" if n.startswith("audio") else "cambiar_foto_portada" if n.startswith("video")
        else "subir_fotos") for n in FOTOS]
CASOS = [("el sitio solo", [], "")] + UNA + [
    ("ocho de las peores, una tras otra", [["progresiva 18 de imprenta", "webp 13 transparente", "png 24 gris de 16",
                                           "progresiva 24 color completo, girada"]] * 2, "subir_fotos"),
    ("diez envíos de celular a la vez", [["jpeg 12"]] * 6 + [["jpeg 48"]] * 2 + [["progresiva 12"]] * 2, "subir_fotos"),
    ("celular, iPhone y peores a la vez", [["heic de 14 MB"], ["heic de 14 MB"], ["jpeg 48"], ["png 24 transparente"],
                                          ["progresiva 18 de imprenta"], ["webp 13 transparente"], ["jpeg 12"]], "subir_fotos"),
]


# ==========================================
# EL SITIO, EN SU PROPIO PROCESO
# ==========================================
def _sitio():
    import time
    import cloudinary.uploader
    import subidas_base as s
    import subidas_turnos as t

    def upload(archivo, folder="", public_id="", resource_type="image", **resto):
        # La librería de verdad lee el archivo y arma con él otro cuerpo igual de grande para mandarlo.
        datos = archivo.read()
        cuerpo = b"--limite\r\n" + datos + b"\r\n--limite--"
        time.sleep(0.4)
        assert len(cuerpo) > len(datos)
        return {"public_id": f"{folder}/{public_id}", "secure_url": s.base.Nube.direccion(f"{folder}/{public_id}", resource_type)}
    main = s.montar()
    cloudinary.uploader.upload = upload
    # De antes: sin tope de fotos, con video en la portada y con audios de 32 MB. Es donde más cabe.
    de_antes = s.de_antes()
    main._rate_store.clear()
    with t.servidor():
        t._pide("/salud")
        print(json.dumps({"listo": de_antes.identificador}), flush=True)
        sys.stdin.readline()
        print(json.dumps({"maximo": _maximo()}), flush=True)


def _corre(nombre, envios, ruta, archivos):
    import http.client
    sitio = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--sitio"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, universal_newlines=True, env=dict(os.environ, TOPE_FOTOS_HORA="1000"))
    lineas = iter(sitio.stdout.readline, "")
    abierto = next((json.loads(x) for x in lineas if x.startswith('{"listo"')), None)
    assert abierto, "el sitio no abrió"
    contestaron = []

    def manda(envio):
        campo = "archivo" if ruta == "subir_audio_voz" else "archivos"
        cuerpo = b""
        for i, foto in enumerate(envio):
            with open(archivos[foto], "rb") as f:
                # Los mismos píxeles con otra cola: si no, la segunda sería una foto repetida y no se abriría.
                datos = f.read() + os.urandom(16)
            tipo = "video/mp4" if foto.startswith("video") else "audio/mpeg" if foto.startswith("audio") else "image/jpeg"
            cuerpo += (f'--xx\r\nContent-Disposition: form-data; name="{campo}"; filename="f{i}"\r\n'
                       f'Content-Type: {tipo}\r\n\r\n').encode() + datos + b"\r\n"
        c = http.client.HTTPConnection("127.0.0.1", 8852, timeout=300)
        c.request("POST", f"/{ruta}/{abierto['listo']}", body=cuerpo + b"--xx--\r\n", headers={
            "x-family-pin": "4821", "Content-Type": "multipart/form-data; boundary=xx"})
        r = c.getresponse()
        contestaron.append((r.status, r.read().decode()[:200]))
        c.close()
    hilos = [threading.Thread(target=manda, args=(e,)) for e in envios]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    sitio.stdin.write("ya\n")
    sitio.stdin.flush()
    maximo = next((json.loads(x)["maximo"] for x in lineas if x.startswith('{"maximo"')), None)
    sitio.wait(60)
    assert maximo, "el sitio se cayó"
    return maximo, contestaron


def main():
    palabra = sys.argv[1] if len(sys.argv) > 1 else ""
    casos = [c for c in CASOS if palabra in c[0]]
    print(f"{sys.platform}, Python {sys.version.split()[0]}. MB en el punto más alto; no debe pasar de {TOPE}. "
          "Entre paréntesis, lo que dice getrusage.", flush=True)
    pasadas = []
    with tempfile.TemporaryDirectory() as carpeta:
        archivos = {}
        for i, foto in enumerate(FOTOS):
            if any(foto in envio for _, envios, _ in casos for envio in envios):
                archivos[foto] = os.path.join(carpeta, str(i))
                # En otro proceso: dibujarlas gasta mucha más memoria que abrirlas.
                subprocess.run([sys.executable, os.path.abspath(__file__), "--dibuja", foto, archivos[foto]], check=True)
        for nombre, envios, ruta in casos:
            (maximo, residente), contestaron = _corre(nombre, envios, ruta, archivos)
            malas = [c for c in contestaron if c[0] != 200]
            pesa = sum(os.path.getsize(archivos[f]) for e in envios for f in e) / 1e6
            print(f"  {maximo:5.0f} ({residente:.0f})  {nombre:<40} ({pesa:.1f} MB de archivo){'  ' + str(malas) if malas else ''}", flush=True)
            if maximo > TOPE or malas:
                pasadas.append(nombre)
    print("todas por debajo" if not pasadas else "FALLAN: " + ", ".join(pasadas))
    return 1 if pasadas else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--sitio"]:
        _sitio()
    elif sys.argv[1:2] == ["--dibuja"]:
        with open(sys.argv[3], "wb") as salida:
            salida.write(FOTOS[sys.argv[2]]())
    else:
        sys.exit(main())
