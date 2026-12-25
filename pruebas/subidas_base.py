"""Lo que comparten las pruebas de las subidas. Va encima de base.py.

Cada archivo corre solo:  python pruebas/subidas_fotos.py [palabra]
y también con corre.py, que llama a empieza() antes de cada una. Sin esa limpieza fallan casi
todas: unas dependen de que la nube, los cupos y las llegadas empiecen vacíos.

Si main.py todavía no trae las rutas nuevas, aquí se le ponen: se le quitan las viejas y se
ejecuta dentro de él para_pegar_subidas.py. Cuando ya las traiga, se prueba main.py como está.
"""
import io
import os
import sys
import time
import traceback

import base
from base import nube

import cloudinary.uploader

CLAVE = "4821"
RUTAS = ("/cambiar_foto_perfil/{identificador}", "/cambiar_foto_portada/{identificador}", "/subir_fotos/{identificador}",
         "/subir_audio_voz/{identificador}", "/eliminar_foto/{foto_id}", "/api/familiar/foto/{identificador}")
PEGADO = False


def _exigir_funcion(request, perfil, funcion):
    """La de ES 6.3, mientras llega a main.py."""
    import planes
    from fastapi import HTTPException
    if not planes.puede(perfil, funcion):
        raise HTTPException(status_code=403, detail="Esto no viene incluido en este homenaje. "
                                                    "Si lo necesitas, escríbenos por WhatsApp.")


def montar():
    """main con las rutas nuevas y con la pieza del peso por fuera."""
    global PEGADO
    main = base.sitio()
    if hasattr(main, "_quien_sube") or PEGADO:
        return main
    import planes
    import subidas
    from notificaciones import _entero_env
    for nombre in ("quitar_lugar", "comprimir_imagen", "borrar_de_cloudinary"):
        setattr(main, nombre, getattr(subidas, nombre))
    main.planes, main.subidas, main._entero_env = planes, subidas, _entero_env
    if not hasattr(main, "exigir_funcion"):
        main.exigir_funcion = _exigir_funcion
    rutas = main.app.router.routes
    rutas[:] = [r for r in rutas if getattr(r, "path", "") not in RUTAS]
    antes = len(rutas)
    archivo = os.path.join(base.AQUI, "para_pegar_subidas.py")
    with open(archivo, encoding="utf-8") as f:
        exec(compile(f.read(), archivo, "exec"), main.__dict__)
    assert len(rutas) == antes + len(RUTAS)
    main.app.add_middleware(subidas.TopeDePeso)
    PEGADO = True
    return main


def cliente(**opciones):
    montar()
    return base.cliente(**opciones)


def de_familia(estado="publicado", **cambios):
    """Un homenaje de familia con su clave, sin fotos ni nada más."""
    datos = dict(pin_familia=CLAVE, pin_hash="", con_todo=False)
    datos.update(cambios)
    return base.siembra(estado, **datos)


def de_antes(**cambios):
    return de_familia("publicado", familia=False, **cambios)


ENTRA = {"x-family-pin": CLAVE}


def limpia():
    """La nube, los frenos y los cupos, como el primer día."""
    main = montar()
    import database
    nube.vaciar()
    main._rate_store.clear()
    with database.SessionLocal() as db:
        db.query(database.Cupo).delete()
        db.commit()


def cupos():
    """{"crear": n, "foto": n, "foto_mes": n}"""
    import creacion
    return {"crear": creacion.cuanto_va("crear"), "foto": creacion.cuanto_va("foto"),
            "foto_mes": creacion.cuanto_va("foto", mensual=True)}


def galeria(perfil_id):
    import database
    with database.SessionLocal() as db:
        return [f.url_foto for f in db.query(database.FotoGaleria).filter(database.FotoGaleria.perfil_id == perfil_id)
                .order_by(database.FotoGaleria.id)]


def llena(perfil_id, cuantas):
    """Fotos de relleno en la galería, sin pasar por la ruta."""
    import database
    with database.SessionLocal() as db:
        db.add_all([database.FotoGaleria(url_foto=nube.pon(f"memoriales/h{perfil_id}/galeria/relleno{i}"), perfil_id=perfil_id)
                    for i in range(cuantas)])
        db.commit()


def en_la_nube(url, tipo="image"):
    import subidas
    return (tipo, subidas._en_la_nube(url)[0]) in nube.archivos


# ==========================================
# FOTOS DE MENTIRA
# ==========================================
def foto(ancho=800, alto=600, formato="JPEG", modo="RGB", semilla=0, **guardar):
    """Una foto con algo dibujado, distinta por cada semilla."""
    from PIL import Image, ImageDraw
    img = Image.linear_gradient("L").resize((ancho, alto))
    if modo in ("RGB", "RGBA", "CMYK", "P"):
        img = Image.merge("RGB", (img, img.transpose(Image.FLIP_TOP_BOTTOM), img)).convert("RGBA" if modo == "RGBA" else "RGB")
    dibujo = ImageDraw.Draw(img)
    color = (200, 30 + semilla * 7 % 200, 40)
    dibujo.rectangle((0, 0, ancho // 4, alto // 4), fill=color if len(img.getbands()) >= 3 else 200)
    dibujo.text((ancho // 2, alto // 2), f"foto {semilla}", fill=0 if len(img.getbands()) == 1 else (0, 0, 0))
    if modo in ("CMYK", "P", "1", "LA", "I;16"):
        if modo == "I;16":
            img = img.convert("I").point(lambda v: v * 257 + 0)
            img = img.convert("I;16")
        else:
            img = img.convert(modo)
    salida = io.BytesIO()
    img.save(salida, format=formato, **guardar)
    return salida.getvalue()


def con_lugar(**k):
    """Las anotaciones de un celular: giro y sitio donde se tomó."""
    from PIL import Image
    ex = Image.Exif()
    ex[0x0112] = k.get("giro", 1)
    ex[0x010F] = "CelularDeMarta"
    ex[0x8825] = {1: "N", 2: (6.0, 26.0, 0.0)}
    return ex.tobytes()


HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"foto del iphone" * 300
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"video" * 500
M4A = b"\x00\x00\x00\x1cftypM4A \x00\x00\x00\x00M4A mp42" + b"nota de voz" * 500
MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"cancion" * 900
WEBM = b"\x1aE\xdf\xa3\x9fB\x86\x81\x01" + b"grabada en el navegador" * 100
PDF = b"%PDF-1.4\n" + b"esto es un documento" * 100


# ==========================================
# LO QUE LLEGÓ A LA NUBE
# ==========================================
llegadas = []           # (public_id, bytes, tipo) de todo lo que se intentó subir
al_subir = [None]       # una función que se llama antes de guardar; puede lanzar
_guardar = nube.upload


def _upload(archivo, **k):
    datos = archivo.read()
    llegadas.append((f"{k.get('folder')}/{k.get('public_id')}", datos, k.get("resource_type")))
    if al_subir[0]:
        al_subir[0](len(llegadas), datos, k)
    return _guardar(datos, **k)


cloudinary.uploader.upload = _upload


def imagen(datos):
    from PIL import Image
    img = Image.open(io.BytesIO(datos))
    img.load()
    return img


# ==========================================
# VARIAS A LA VEZ, EN UN MISMO BUCLE
# ==========================================
def a_la_vez(hacer):
    """hacer(cliente) es async. TestClient abre un bucle por petición y ahí los turnos no se verían."""
    import asyncio
    import httpx
    app = montar().app

    async def todo():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://testserver", timeout=120) as c:
            return await hacer(c)
    return asyncio.run(todo())


# ==========================================
# UNA NUBE QUE VEN VARIOS PROCESOS
# ==========================================
class NubeEnCarpeta:
    """La misma idea que base.Nube, con archivos: cada proceso tiene su memoria, pero la nube es una sola."""

    def __init__(self, carpeta):
        self.carpeta = carpeta
        cloudinary.uploader.upload, cloudinary.uploader.destroy = self.upload, self.destroy

    def _ruta(self, public_id):
        return os.path.join(self.carpeta, public_id.replace("/", "+"))

    def hay(self):
        return sorted(n.replace("+", "/") for n in os.listdir(self.carpeta) if n.startswith("memoriales"))

    def upload(self, archivo, folder="", public_id=None, overwrite=True, resource_type="image", **resto):
        completo, datos = f"{folder}/{public_id}", archivo.read()
        try:
            with open(self._ruta(completo), "xb") as f:
                f.write(datos)
            ya = False
        except FileExistsError:
            ya = True
        respuesta = {"public_id": completo, "secure_url": base.Nube.direccion(completo, resource_type)}
        if ya:
            respuesta["existing"] = True
        return respuesta

    def destroy(self, public_id, **resto):
        try:
            os.unlink(self._ruta(public_id))
            return {"result": "ok"}
        except FileNotFoundError:
            return {"result": "not found"}


def esperen(carpeta, cuantos, nombre="barrera", segundos=20):
    """Los procesos se esperan aquí, para que choquen de verdad."""
    with open(os.path.join(carpeta, f"{nombre}-{os.getpid()}"), "w"):
        pass
    limite = time.time() + segundos
    while len([n for n in os.listdir(carpeta) if n.startswith(nombre + "-")]) < cuantos and time.time() < limite:
        time.sleep(0.005)


# ==========================================
# CORRER
# ==========================================
def empieza():
    """Antes de cada prueba: todo limpio y sin la falla que haya puesto la anterior."""
    limpia()
    llegadas.clear()
    al_subir[0] = None


def corre(modulo):
    """Las funciones prueba_* de ese archivo, una por una y con todo limpio. Contesta cuántas fallaron."""
    palabra = sys.argv[1] if len(sys.argv) > 1 else ""
    bien, mal, omitidas = 0, [], []
    for nombre, prueba in list(vars(modulo).items()):
        if not nombre.startswith("prueba_") or palabra not in nombre:
            continue
        empieza()
        empezo = time.time()
        try:
            nota = prueba() or ""
            bien += 1
            print(f"  bien   {nombre} ({time.time() - empezo:.1f} s) {nota}", flush=True)
        except base.Omitida as e:
            omitidas.append(nombre)
            print(f"  omite  {nombre}: {e}", flush=True)
        except Exception:
            mal.append(nombre)
            print(f"  FALLA  {nombre}\n{traceback.format_exc()}", flush=True)
    print(f"{bien} bien, {len(mal)} con fallas, {len(omitidas)} omitidas  "
          f"[{'rutas de para_pegar_subidas.py' if PEGADO else 'rutas de main.py'}]")
    return len(mal)
