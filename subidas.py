"""Recibir fotos, videos y audios sin llenar la memoria, el disco ni la nube.

No importa main: main.py trae sus cinco rutas de subida y usa lo de aquí. El recorrido de
un archivo es siempre el mismo: turno, leer, achicar, apartar cupo, nube, guardar en la
base y, de último, borrar el archivo que quedó sin uso. Primero la base y después la
nube: si algo falla en el medio sobra un archivo, nunca falta una foto.
"""
import asyncio
import contextlib
import ctypes
import datetime
import hashlib
import io
import logging
import re
import time
import zlib
from urllib.parse import unquote, urlsplit

import cloudinary.api
import cloudinary.uploader
from fastapi import HTTPException
from PIL import (BmpImagePlugin, GifImagePlugin, Image, ImageOps, JpegImagePlugin, PngImagePlugin,
                 TiffImagePlugin, WebPImagePlugin)
from sqlalchemy import func, or_, update
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException

import cuadro
import database
from notificaciones import _entero_env

log = logging.getLogger("legados.subidas")

MB = 1024 * 1024


def _devolver_la_memoria():
    """Que en Linux cada foto devuelva al sistema lo que ocupó, apenas se cierra.

    Pillow pide la memoria en bloques de 16 MB. Al soltar el primero, Linux empieza a guardarse
    los siguientes «por si acaso», y ocho fotos pesadas seguidas llegaban a 482 MB de los 512 que
    hay. Con el límite fijo en 1 MB, todo lo grande se pide aparte y se devuelve de una vez."""
    try:
        ctypes.CDLL(None).mallopt(-3, MB)       # M_MMAP_THRESHOLD
    except (AttributeError, OSError, TypeError):
        pass                                    # Mac, Windows y otros Linux no lo tienen ni lo necesitan


_devolver_la_memoria()


def _megas(clave, de_fabrica):
    return max(1, _entero_env(clave, de_fabrica)) * MB


MB_FOTO = _megas("MB_FOTO", 20)
MB_PORTADAS = _megas("MB_PORTADAS", 45)
MB_AUDIO = _megas("MB_AUDIO", 32)
MB_AUDIO_FAMILIA = _megas("MB_AUDIO_FAMILIA", 10)
MB_FOTOS_ANTES = _megas("MB_FOTOS_ANTES", 300)
LO_DEMAS = 256 * 1024
SIN_ACHICAR = 15 * MB           # lo que puede pesar un HEIC o un AVIF, que van como llegan
PESADO = 5 * MB                 # de aquí para arriba, sin achicar, no se suelta la memoria al subirlo

CABEN_ESPERANDO = 20
ESPERA = 45                     # segundos
CUPO_DE_VIDEO = 20              # preparar un video le gasta a la nube como veinte fotos

NO_ESTA = "No encontramos este homenaje."
NO_ES_FOTO = "Ese archivo no es una foto que podamos abrir."
NO_ES_AUDIO = "Ese archivo no es un audio que podamos abrir."
FOTO_MUY_GRANDE = "Esa foto es demasiado grande para guardarla. Escoge otra, por favor."
AUDIO_MUY_LARGO = "Ese audio es muy largo. Escoge uno más corto."
FALLO_FOTO = "No pudimos guardar la foto. Inténtalo otra vez."
FALLO_AUDIO = "No pudimos guardar el audio. Inténtalo otra vez."
MUCHAS_LLEGANDO = "Hay muchas fotos llegando. Inténtalo en un momento."


# ==========================================
# EL PESO, ANTES DE RECIBIR
# ==========================================
TOPES_DE_PESO = (
    ("/cambiar_foto_perfil/", MB_FOTO),
    ("/api/familiar/foto/", MB_FOTO),
    ("/cambiar_foto_portada/", MB_PORTADAS),
    ("/subir_audio_voz/", MB_AUDIO),
    ("/subir_fotos/", MB_FOTO),         # y si es un memorial de antes, _tope_de_las_fotos
)


def _tope_de_las_fotos(ruta: str) -> int:
    """La galería de un memorial de antes se manda entera en un solo envío; la de familia, de a una."""
    try:
        with database.SessionLocal() as db:
            quien = db.query(database.PerfilDifunto.creado_por).filter(
                database.PerfilDifunto.identificador == ruta[len("/subir_fotos/"):]).first()
    except Exception as e:
        log.warning("No se pudo mirar de quién eran unas fotos (%s)", type(e).__name__)
        return MB_FOTO
    return MB_FOTOS_ANTES if quien and (quien[0] or "admin") != "familia" else MB_FOTO


class _Corte(MultiPartException):
    """Se deja de recibir. Es de esta clase porque con ella, y no con otra, starlette cierra lo que
    ya había escrito; si no, esos archivos siguen ocupando el disco hasta quién sabe cuándo."""


class TopeDePeso:
    """Pieza ASGI, por fuera de todas las demás.

    FastAPI recibe el archivo entero antes de llamar a la guardia y a la ruta: sin esto,
    cualquiera puede llenar el disco mandando archivos a un homenaje cerrado.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, send)
        ruta = scope["path"]
        tope = next((peso for inicio, peso in TOPES_DE_PESO if ruta.startswith(inicio)), LO_DEMAS)
        falta_mirar = ruta.startswith("/subir_fotos/")
        van, se_paso, contesto, completo = 0, False, False, False

        async def no_cabe(peso):
            # Solo se pregunta de quién son las fotos cuando el envío pasa de lo normal.
            nonlocal tope, falta_mirar
            if peso > tope and falta_mirar:
                falta_mirar = False
                tope = await run_in_threadpool(_tope_de_las_fotos, ruta)
            return peso > tope

        async def contestar_413():
            nonlocal contesto
            contesto = True
            await send({"type": "http.response.start", "status": 413,
                        "headers": [(b"content-type", b"application/json"), (b"connection", b"close")]})
            await send({"type": "http.response.body", "body": '{"detail":"Eso pesa demasiado."}'.encode()})

        async def recibir():
            nonlocal van, se_paso, completo
            mensaje = await receive()
            if mensaje["type"] == "http.disconnect" and not completo:
                raise _Corte("Se cortó la conexión.")
            completo = not mensaje.get("more_body", False)
            van += len(mensaje.get("body", b""))
            if se_paso or await no_cabe(van):
                se_paso = True
                raise _Corte("Eso pesa demasiado.")
            return mensaje

        async def enviar(mensaje):
            # FastAPI convierte el corte en un 400 suyo, «error parsing the body»: aquí se cambia.
            nonlocal contesto
            if not se_paso:
                contesto = True
                await send(mensaje)
            elif not contesto:
                await contestar_413()

        anuncia = dict(scope["headers"]).get(b"content-length", b"")
        if anuncia.isdigit() and await no_cabe(int(anuncia)):
            return await contestar_413()
        try:
            await self.app(scope, recibir, enviar)
        except Exception:
            if not se_paso:
                raise
            if not contesto:
                await contestar_413()


# ==========================================
# LOS TURNOS
# ==========================================
# Uno por bucle y al usarlos, no al importar: en Python 3.9 un Semaphore queda atado al
# bucle en que nace, y con otro falla.
_CUANTOS = {"memoria": 1, "nube": 3}        # una carpeta, 1
_colas = {}


def _cola() -> dict:
    bucle = asyncio.get_running_loop()
    if bucle not in _colas:
        for viejo in [b for b in _colas if b.is_closed()]:
            del _colas[viejo]
        _colas[bucle] = {"turnos": {}, "usan": {}, "esperan": 0}
    return _colas[bucle]


def turno(nombre: str) -> asyncio.Semaphore:
    """"memoria": una sola foto abierta en todo el sitio. "nube": tres. Una carpeta: un envío."""
    turnos = _cola()["turnos"]
    if nombre not in turnos:
        turnos[nombre] = asyncio.Semaphore(_CUANTOS.get(nombre, 1))
    return turnos[nombre]


def _muchas_llegando():
    return HTTPException(status_code=503, detail=MUCHAS_LLEGANDO, headers={"Retry-After": "5"})


async def _tomar(nombre: str, hasta: float) -> None:
    """Espera el turno hasta esa hora. Si no llega, o si ya hay veinte esperando, 503."""
    el_turno, cola = turno(nombre), _cola()
    if not el_turno.locked():
        await el_turno.acquire()
        return
    queda = hasta - time.monotonic()
    if cola["esperan"] >= CABEN_ESPERANDO or queda <= 0:
        raise _muchas_llegando()
    cola["esperan"] += 1
    try:
        await asyncio.wait_for(el_turno.acquire(), queda)
    except asyncio.TimeoutError:
        raise _muchas_llegando()
    finally:
        cola["esperan"] -= 1


@contextlib.asynccontextmanager
async def en_carpeta(carpeta: str):
    """`async with en_carpeta(c) as hasta:` — un solo envío a la vez en esa carpeta.

    Lo pone la ruta, desde antes de leer hasta después de borrar la foto vieja. Así la misma
    foto enviada dos veces a la vez no se sube dos veces, ni la segunda borra la de la primera.
    `hasta` es la hora en que se acaba la espera; va con la primera foto del envío.
    """
    cola = _cola()
    cola["usan"][carpeta] = cola["usan"].get(carpeta, 0) + 1
    try:
        hasta = time.monotonic() + ESPERA
        await _tomar(carpeta, hasta)
        try:
            yield hasta
        finally:
            turno(carpeta).release()
    finally:
        cola["usan"][carpeta] -= 1
        if not cola["usan"][carpeta]:       # nadie lo tiene ni lo espera
            del cola["usan"][carpeta]
            cola["turnos"].pop(carpeta, None)


# ==========================================
# QUÉ ES ESE ARCHIVO
# ==========================================
_MARCAS_DE_FOTO = (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis", b"avif")
_MARCAS_DE_AUDIO = (b"M4A ", b"M4B ", b"M4P ")


def que_es(contenido: bytes) -> str:
    """"heic", "video", "audio" o "". Por los primeros bytes: el tipo que manda el celular
    puede venir vacío, o mentir. "heic" es también AVIF. Lo que abre Pillow queda en ""."""
    inicio = bytes(contenido[:16])
    if inicio[4:8] == b"ftyp":
        marca = inicio[8:12]
        return "heic" if marca in _MARCAS_DE_FOTO else "audio" if marca in _MARCAS_DE_AUDIO else "video"
    if inicio[:4] == b"\x1aE\xdf\xa3":      # WEBM: de video, o la nota de voz grabada en el navegador
        return "video"
    if (inicio[:3] == b"ID3" or inicio[:4] in (b"OggS", b"fLaC", b"caff") or inicio[:5] == b"#!AMR"
            or (inicio[:4] == b"RIFF" and inicio[8:12] == b"WAVE")
            or (len(inicio) > 1 and inicio[0] == 0xFF and inicio[1] >= 0xE0)):
        return "audio"
    return ""


async def es_video(archivo) -> bool:
    """Mira solo el comienzo y lo deja como estaba, para contestar antes de pedir turno."""
    inicio = await archivo.read(16)
    await archivo.seek(0)
    return que_es(inicio) == "video"


# ==========================================
# ACHICAR LA FOTO
# ==========================================
def quitar_lugar(datos, img):
    """La misma foto sin lo que le anota el celular, que incluye el sitio donde la tomaron.

    Es para la que no cabe en la memoria: esos trozos se quitan sin abrirla. De ellos solo
    se conserva hacia qué lado está girada. Lanza si no se puede."""
    giro = Image.Exif()
    giro[0x0112] = img.getexif().get(0x0112, 1)
    giro = giro.tobytes()             # empieza por "Exif" y dos ceros; PNG y WEBP lo llevan sin eso
    if img.format in ("JPEG", "MPO"):
        trozos, i = [b"\xff\xd8\xff\xe1", (len(giro) + 2).to_bytes(2, "big"), giro], 2
        while datos[i + 1] != 0xDA:   # hasta aquí van las anotaciones; de aquí en adelante, la foto
            fin = i + 2 + int.from_bytes(datos[i + 2:i + 4], "big")
            if datos[i + 1] not in (0xE1, 0xED) and datos[i + 4:i + 8] != b"MPF\0":
                trozos.append(datos[i:fin])
            i = fin
        # Lo que venga después del final es otra foto, la vista previa, con sus propias anotaciones.
        limpia = b"".join(trozos) + datos[i:datos.index(b"\xff\xd9", i) + 2]
    elif img.format in ("PNG", "WEBP"):
        es_png = img.format == "PNG"
        trozos, i = [], 8 if es_png else 12
        while i + 8 <= len(datos):
            largo = int.from_bytes(datos[i:i + 4], "big") if es_png else int.from_bytes(datos[i + 4:i + 8], "little")
            clase, fin = datos[i + 4:i + 8] if es_png else datos[i:i + 4], i + (12 + largo if es_png else 8 + largo + largo % 2)
            trozo = datos[i:fin]
            if clase == b"eXIf":
                cuerpo = clase + giro[6:]
                trozo = len(giro[6:]).to_bytes(4, "big") + cuerpo + zlib.crc32(cuerpo).to_bytes(4, "big")
            elif clase == b"EXIF":
                trozo = clase + len(giro[6:]).to_bytes(4, "little") + giro[6:] + bytes(len(giro) % 2)
            elif clase == b"VP8X":
                trozo = trozo[:8] + bytes([trozo[8] & ~4]) + trozo[9:]       # ya no trae XMP
            if clase not in (b"tEXt", b"zTXt", b"iTXt", b"XMP "):
                trozos.append(trozo)
            i = fin
        cuerpo = b"".join(trozos)
        limpia = datos[:8] + cuerpo if es_png else b"RIFF" + (len(cuerpo) + 4).to_bytes(4, "little") + b"WEBP" + cuerpo
    else:
        raise ValueError("no se le pueden quitar las anotaciones a un %s" % img.format)
    if Image.open(io.BytesIO(limpia)).size != img.size:
        raise ValueError("la foto quedó dañada al quitarle las anotaciones")
    return limpia


# Lo que mandan los celulares y los escáneres. Sin la lista, Pillow intentaría también con
# formatos que nadie usa, y alguno llama a un programa de afuera para abrirse.
# MPO, el JPEG con vista previa de varios celulares, lo reconoce el de JPEG. Se nombran por su
# módulo porque Pillow no carga WEBP ni TIFF hasta que hacen falta, y con la lista falla.
_FORMATOS = tuple(modulo.format for modulo in (
    JpegImagePlugin.JpegImageFile, PngImagePlugin.PngImageFile, WebPImagePlugin.WebPImageFile,
    GifImagePlugin.GifImageFile, BmpImagePlugin.BmpImageFile, TiffImagePlugin.TiffImageFile))
_FONDO_CLARO = (250, 248, 243, 255)


def _abrir(contenido):
    """(foto, si es enorme). Todavía no la lee: solo mira de qué tamaño es."""
    img = Image.open(io.BytesIO(contenido), formats=_FORMATOS)
    # Una foto de 50 o 108 megapíxeles abierta entera agota la memoria del servidor y tumba el sitio.
    # La de celular se lee ya reducida. Las que solo se pueden abrir enteras, si son enormes, van sin abrir.
    if img.format in ("JPEG", "MPO") and "progressive" not in img.info:   # MPO: el JPEG con vista previa de varios celulares
        veces = max(img.size) / 2400
        img.draft(None, tuple(max(1, int(lado / veces)) for lado in img.size))
    tope = cuadro.MEGAPIXELES_WEBP if img.format == "WEBP" else cuadro.MEGAPIXELES_ENTERA
    if img.mode == "CMYK" and "progressive" in img.info:
        tope *= 0.75        # la de imprenta trae cuatro tintas en vez de tres colores, y gasta eso de más
    return img, img.width * img.height > tope * 1e6


def _achicar(img) -> bytes:
    """A 1600 píxeles, derecha y sobre fondo claro.

    Primero se achica y después lo demás: poner el fondo o enderezarla con la foto entera
    gasta unos 100 MB más, y el resultado es el mismo."""
    if img.mode in ("P", "1"):          # con paleta no se puede achicar sin que se vea a cuadros
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
    elif img.mode.startswith("I"):      # escaneada en grises de 16 bits: sin esto saldría toda blanca
        img = img.convert("I")
        de_16 = img.getextrema()[1] > 255
        img.thumbnail((1600, 1600))
        if de_16:
            img = img.point(lambda v: v * (1 / 257) + 0)
        img = img.convert("L")
    elif img.format == "WEBP":
        img.load()
        img._decoder = None             # ya leída, Pillow seguía guardando otras dos copias de la foto entera
    img.thumbnail((1600, 1600))
    img = ImageOps.exif_transpose(img)
    if "A" in img.getbands() or "transparency" in img.info:
        img = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, _FONDO_CLARO), img)
    salida = io.BytesIO()
    img.convert("RGB").save(salida, format="JPEG", optimize=True, quality=80, comment=b"")
    return salida.getvalue()


def comprimir_imagen(file_content):
    """La foto lista para la nube. La que no se puede abrir vuelve como llegó."""
    enorme = None
    try:
        img, es_enorme = _abrir(file_content)
        if es_enorme:
            enorme = img
            raise ValueError("demasiado grande para abrirla: %d x %d" % img.size)
        return io.BytesIO(_achicar(img))
    except Exception as e:
        print(f"Aviso en compresión: {e}")
        return io.BytesIO(quitar_lugar(file_content, enorme) if enorme else file_content)


def _preparar(contenido: bytes) -> bytes:
    """Los tres finales de una foto: achicada, sin abrir por enorme, o 415."""
    with cuadro._de_a_una:              # el mismo turno del árbol para imprimir
        try:
            img, es_enorme = _abrir(contenido)
        except Image.DecompressionBombError:
            raise HTTPException(status_code=415, detail=FOTO_MUY_GRANDE)
        except Exception:
            if que_es(contenido) == "heic" and len(contenido) < SIN_ACHICAR:
                return contenido        # la nube sí los abre
            raise HTTPException(status_code=415, detail=NO_ES_FOTO)
        try:
            return quitar_lugar(contenido, img) if es_enorme else _achicar(img)
        except Exception as e:          # empezaba como una foto, pero llegó cortada o dañada
            log.info("Una foto que no se pudo abrir (%s)", type(e).__name__)
            raise HTTPException(status_code=415, detail=NO_ES_FOTO)


# ==========================================
# BORRAR DE LA NUBE
# ==========================================
def _en_la_nube(url: str) -> tuple:
    """(public_id, tipo) de un archivo nuestro. Vacíos si no lo es."""
    # De .../image/upload/v123/memoriales/demo/perfiles/abc.jpg
    # el public_id es memoriales/demo/perfiles/abc (sin extensión).
    try:
        partes = urlsplit((url or "").strip())
    except ValueError:
        return "", ""
    if partes.hostname != "res.cloudinary.com" or "/memoriales/" not in partes.path:
        return "", ""   # Placeholder externo (Unsplash, Pixabay) o vacío: no es nuestro
    camino = unquote(partes.path)
    public_id = camino[camino.index("/memoriales/") + 1:].rsplit(".", 1)[0]
    # El tipo va en la propia URL: audio y video viven bajo /video/upload/.
    return public_id, "video" if "/video/upload/" in camino else "image"


def esta_en(url: str, carpeta: str) -> bool:
    """Si es un archivo nuestro de esa carpeta («memoriales/h7/»).

    Mira el archivo que se borraría y no la dirección como está escrita: la foto de otro homenaje con
    «?/memoriales/h7/» al final parecería propia, y borrar este se la llevaría de la nube."""
    return bool(carpeta) and _en_la_nube(url)[0].startswith(carpeta)


def borrar_archivo(url: str) -> bool:
    """Verdadero si ya no está en la nube. Falso si no es nuestro o si la nube falló."""
    public_id, tipo = _en_la_nube(url)
    if not public_id:
        return False
    try:
        respuesta = cloudinary.uploader.destroy(public_id, resource_type=tipo)
        return (respuesta or {}).get("result") in ("ok", "not found")
    except Exception as e:
        log.warning("No se pudo borrar un archivo de la nube (%s)", type(e).__name__)
        return False


def borrar_carpeta(carpeta: str) -> bool:
    """Todo lo de un homenaje de familia, esté o no anotado en la base. Falso si algo pudo quedar.

    Solo recibe «memoriales/h7/», con la barra: sin ella h7 se llevaría h70, y vacía, toda la nube."""
    if not re.fullmatch(r"memoriales/h[0-9]+/", carpeta):
        return False
    try:
        # La nube borra de a mil por pedido y avisa si faltan: eso queda para la vuelta siguiente.
        return not [tipo for tipo in ("image", "video")
                    if (cloudinary.api.delete_resources_by_prefix(carpeta, resource_type=tipo) or {}).get("partial")]
    except Exception as e:
        log.warning("No se pudo borrar una carpeta de la nube (%s)", type(e).__name__)
        return False


def borrar_de_cloudinary(url: str) -> None:
    """Borra el archivo de una URL nuestra y no se queja: si falla, sobra un archivo, nada más.

    Se llama SIEMPRE después de que lo nuevo quedó guardado en la base. Si el archivo lo
    puede estar usando alguien más, la que sirve es borrar_si_nadie_la_usa.
    """
    borrar_archivo(url)


def _direcciones(db, nombres, perfil_id=None) -> list:
    """Las direcciones guardadas que traen alguno de esos nombres de archivo, en un homenaje o en todo el sitio."""
    Perfil, Foto, Familiar = database.PerfilDifunto, database.FotoGaleria, database.FamiliarArbol
    urls = []
    for modelo, columnas in ((Perfil, (Perfil.foto_perfil, Perfil.foto_portada, Perfil.audio_voz)),
                             (Foto, (Foto.url_foto,)), (Familiar, (Familiar.foto_url,))):
        consulta = db.query(*columnas)
        if perfil_id is not None:
            consulta = consulta.filter((Perfil.id if modelo is Perfil else modelo.perfil_id) == perfil_id)
        consulta = consulta.filter(or_(*[c.contains(n, autoescape=True) for c in columnas for n in nombres]))
        for fila in consulta:
            for valor in fila:
                # Las portadas van juntas, separadas por comas; y una sola dirección puede llevar comas dentro.
                urls += [u.strip() for u in (valor or "").split(",") + [valor or ""] if u.strip()]
    return urls


def es_el_mismo(url: str, public_id: str) -> bool:
    """Se compara el public_id y no la dirección: la misma foto puede venir con otra versión."""
    return _en_la_nube(url)[0] == public_id


def carpeta_de(perfil) -> str:
    """Donde van los archivos de un homenaje en la nube, con la barra del final: así h7 no alcanza a h70."""
    if (perfil.creado_por or "admin") == "familia":
        return f"memoriales/h{perfil.id}/"
    return f"memoriales/{perfil.identificador}/"


def ya_la_tiene(db, perfil_id: int, public_id: str) -> str:
    """La dirección con que ese homenaje ya usa ese archivo, o vacío."""
    nombre = public_id.rsplit("/", 1)[-1]
    return next((u for u in _direcciones(db, [nombre], perfil_id) if es_el_mismo(u, public_id)), "")


def borrar_si_nadie_la_usa(url: str, carpeta: str = "") -> bool:
    """Borra un archivo que se reemplazó o se quitó, si ya ninguna fila del sitio lo usa.

    Va después del commit. Con `carpeta` («memoriales/h7/») solo borra lo de ahí: la foto de un
    familiar la escribe la página, y podría traer la dirección de un archivo de otro homenaje.
    """
    public_id, tipo = _en_la_nube(url)
    if not public_id or not public_id.startswith(carpeta):
        return False
    try:
        with database.SessionLocal() as db:
            # Un nombre con tildes o espacios está escrito en la base como viene en la dirección.
            nombres = [n.rsplit("/", 1)[-1] for n in (public_id, urlsplit(url.strip()).path.rsplit(".", 1)[0])]
            if any(es_el_mismo(u, public_id) for u in _direcciones(db, nombres)):
                return False
    except Exception as e:              # sin saberlo, no se borra
        log.warning("No se pudo mirar si un archivo se usa (%s)", type(e).__name__)
        return False
    return borrar_archivo(url)


# ==========================================
# SUBIR
# ==========================================
def _ya_esta_en_la_base(perfil_id: int, public_id: str) -> str:
    with database.SessionLocal() as db:
        return ya_la_tiene(db, perfil_id, public_id)


def _huella(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()[:24]


async def repetida(archivo, carpeta: str, quien: dict) -> str:
    """La dirección, si ese homenaje ya tiene esa misma foto en esa carpeta. No abre la foto.

    Es para cuando ya no cabe ninguna más: la que se repite por mala señal ya está guardada y
    decirle que no cabe sería mentira. La lee por pedazos, así no necesita turno."""
    suma = hashlib.sha256()
    while True:
        pedazo = await archivo.read(MB)
        if not pedazo:
            break
        suma.update(pedazo)
    await archivo.seek(0)
    return await run_in_threadpool(_ya_esta_en_la_base, quien["id"], f"{carpeta}/{suma.hexdigest()[:24]}")


def _apartar(quien: dict, cuantos: int) -> str:
    """Lugar en la nube, solo para los homenajes de familia. "primera", "foto" o ""."""
    if not quien["familia"]:
        return ""
    import creacion
    try:
        return creacion.apartar_foto(quien["id"], quien["pagado"], cuantos)
    except creacion.NoAhora as lleno:
        raise HTTPException(status_code=503, detail=str(lleno))


def _devolver(quien: dict, guardada: dict) -> None:
    cupo, guardada["cupo"] = guardada["cupo"], ""       # una sola vez, aunque se llame dos
    if not cupo:
        return
    import creacion
    try:
        creacion.devolver_foto(quien["id"], cupo, guardada["cuantos"])
    except Exception as e:
        log.warning("No se pudo devolver un cupo del homenaje %s (%s)", quien["id"], type(e).__name__)


def _deshacer(quien: dict, guardada: dict) -> None:
    _devolver(quien, guardada)
    if guardada["nuevo"]:
        borrar_si_nadie_la_usa(guardada["url"])


async def deshacer(quien: dict, guardada: dict) -> None:
    """La foto no quedó guardada: devuelve su cupo, y borra el archivo solo si lo creó esta
    petición y nadie lo usa. No se queja: quien la llama ya trae su propio error."""
    await run_in_threadpool(_deshacer, quien, guardada)


def _a_la_nube(datos: bytes, carpeta: str, nombre: str, tipo: str) -> dict:
    # overwrite=False: si ya estaba, contesta la que hay y lo dice en `existing`.
    return cloudinary.uploader.upload(io.BytesIO(datos), folder=carpeta, public_id=nombre,
                                      overwrite=False, resource_type=tipo, timeout=40)


def _por_grande(error: Exception) -> bool:
    """Cloudinary lo dice en palabras: «File size too large», «Maximum image size is 25 Megapixels»."""
    dice = str(error).lower()
    return "too large" in dice or "megapixel" in dice


async def _subir(datos, carpeta, nombre, tipo, si_es_grande, si_falla) -> dict:
    async with turno("nube"):
        try:
            respuesta = await run_in_threadpool(_a_la_nube, datos, carpeta, nombre, tipo)
            return {"url": respuesta["secure_url"], "public_id": f"{carpeta}/{nombre}",
                    "nuevo": not respuesta.get("existing"), "cupo": "", "cuantos": 0}
        except Exception as e:
            log.warning("La nube no recibió un archivo de %s (%s)", carpeta, type(e).__name__)
            raise si_es_grande if _por_grande(e) else si_falla


async def guardar_foto(archivo, carpeta: str, quien: dict, *, deja_video: bool, hasta: float = None) -> dict:
    """De la espera hasta la nube. Falta que la ruta la anote en la base, con `asentar`.

    Contesta {"url", "public_id", "nuevo", "cupo", "cuantos"}. `public_id` trae la carpeta.
    `nuevo`: el archivo lo creó esta petición. `cupo` y `cuantos`: lo que se apartó.
    `quien` es {"id", "familia", "pagado"}. Todo lo que sale mal sale como HTTPException.
    """
    await _tomar("memoria", hasta if hasta is not None else time.monotonic() + ESPERA)
    con_memoria = True
    try:
        contenido = await archivo.read()        # ya con el turno: veinte en fila no ocupan memoria
        nombre = await run_in_threadpool(_huella, contenido)
        ya = await run_in_threadpool(_ya_esta_en_la_base, quien["id"], f"{carpeta}/{nombre}")
        if ya:
            return {"url": ya, "public_id": f"{carpeta}/{nombre}", "nuevo": False, "cupo": "", "cuantos": 0}

        # En los memoriales de antes basta con que el celular diga que es un video, como siempre.
        video = deja_video and (que_es(contenido) == "video" or (
            not quien["familia"] and (archivo.content_type or "").startswith("video/")))
        datos = contenido if video else await run_in_threadpool(_preparar, contenido)
        del contenido
        cuantos = CUPO_DE_VIDEO if video else 1
        apartada = {"cupo": await run_in_threadpool(_apartar, quien, cuantos), "cuantos": cuantos}
        try:
            if not video and len(datos) <= PESADO:
                turno("memoria").release()
                con_memoria = False
            guardada = await _subir(datos, carpeta, nombre, "video" if video else "image",
                                    HTTPException(status_code=415, detail=FOTO_MUY_GRANDE),
                                    HTTPException(status_code=500, detail=FALLO_FOTO))
        except Exception:
            await run_in_threadpool(_devolver, quien, apartada)
            raise
        guardada.update(apartada)
        return guardada
    except HTTPException:
        raise
    except Exception as e:
        log.warning("No se guardó una foto del homenaje %s (%s)", quien["id"], type(e).__name__)
        raise HTTPException(status_code=500, detail=FALLO_FOTO)
    finally:
        if con_memoria:
            turno("memoria").release()


async def guardar_audio(archivo, carpeta: str, quien: dict, *, hasta: float = None) -> dict:
    """Como guardar_foto, sin buscar si ya estaba, sin achicar y sin gastar cupo."""
    largo = HTTPException(status_code=413, detail=AUDIO_MUY_LARGO)
    if quien["familia"] and (archivo.size or 0) > MB_AUDIO_FAMILIA:
        raise largo
    await _tomar("memoria", hasta if hasta is not None else time.monotonic() + ESPERA)
    con_memoria = True
    try:
        contenido = await archivo.read()
        if quien["familia"] and len(contenido) > MB_AUDIO_FAMILIA:
            raise largo
        if quien["familia"] and que_es(contenido) not in ("audio", "video"):    # MP4 y WEBM también son de audio
            raise HTTPException(status_code=415, detail=NO_ES_AUDIO)
        nombre = await run_in_threadpool(_huella, contenido)
        if len(contenido) <= PESADO:
            turno("memoria").release()
            con_memoria = False
        # Cloudinary guarda el audio como si fuera video.
        return await _subir(contenido, carpeta, nombre, "video", largo,
                            HTTPException(status_code=500, detail=FALLO_AUDIO))
    except HTTPException:
        raise
    except Exception as e:
        log.warning("No se guardó un audio del homenaje %s (%s)", quien["id"], type(e).__name__)
        raise HTTPException(status_code=500, detail=FALLO_AUDIO)
    finally:
        if con_memoria:
            turno("memoria").release()


# ==========================================
# ANOTARLA EN LA BASE
# ==========================================
def tomar_homenaje(db, quien: dict):
    """El homenaje, con su fila tomada hasta el commit. 404 si ya no está o se está borrando.

    Empieza con un UPDATE y no con un SELECT ... FOR UPDATE: en SQLite ese no hace nada, y dos
    procesos a la vez, como al desplegar, contarían 29 fotos los dos y quedarían 31."""
    Perfil = database.PerfilDifunto
    valores = {"ultima_edicion": datetime.datetime.utcnow()} if quien["familia"] else {"estado": Perfil.estado}
    tocadas = db.execute(update(Perfil).where(Perfil.id == quien["id"], func.coalesce(Perfil.estado, "") != "borrando")
                         .values(valores).execution_options(synchronize_session=False)).rowcount
    if not tocadas:
        raise HTTPException(status_code=404, detail=NO_ESTA)
    return db.get(Perfil, quien["id"])


def _asentar(quien, guardadas, guardar):
    with database.SessionLocal() as db:
        perfil = tomar_homenaje(db, quien)
        # Otro proceso alcanzó a guardar la misma: esta no gasta cupo.
        repetidas = [g for g in guardadas if g["cupo"] and ya_la_tiene(db, perfil.id, g["public_id"])]
        respuesta, viejas = guardar(db, perfil)
        db.commit()
    for guardada in repetidas:
        _devolver(quien, guardada)
    for vieja in viejas:                        # solo cuando lo nuevo ya está a salvo
        borrar_si_nadie_la_usa(vieja)
    return respuesta


async def asentar(quien: dict, guardadas: list, guardar):
    """Anota en la base lo que ya está en la nube, y después borra lo que quedó sin uso.

    `guardar(db, perfil)` asigna y contesta (lo que responde la ruta, direcciones viejas). No
    hace commit. Si algo falla, de `guardadas` no queda ni el cupo ni el archivo.
    """
    try:
        return await run_in_threadpool(_asentar, quien, guardadas, guardar)
    except Exception:
        for guardada in guardadas:
            await deshacer(quien, guardada)
        raise
