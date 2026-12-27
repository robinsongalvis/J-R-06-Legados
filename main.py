from fastapi import FastAPI, Request, Depends, HTTPException, File, UploadFile, Response, BackgroundTasks
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import set_committed_value
from pydantic import BaseModel, Field, StrictBool, model_validator
import datetime
import os
import socket
from typing import Annotated, List, Optional
import re
import hashlib
import hmac
import secrets
import threading
import json
import base64
import time
import traceback
import ipaddress
import unicodedata
from collections import OrderedDict, defaultdict
from contextlib import contextmanager, nullcontext
from functools import lru_cache, partial
from urllib.parse import urljoin, urlsplit
import httpx
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as ErrorHTTP
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler

# ==========================================
# HORA DE COLOMBIA
# ==========================================
# En la base todo se guarda en UTC, que es lo correcto: una fecha sin zona no
# significa nada cuando el servidor vive en otro continente. Pero la familia lee
# el memorial desde Colombia, así que el día hay que traducirlo al mostrarlo.
#
# Sin esto, un mensaje escrito a las 8 de la noche del 14 de febrero se guardaba
# como 01:00 UTC del 15 y se mostraba con la fecha del día siguiente. Cinco de
# cada veinticuatro horas caían en el día equivocado, y justo en la franja de la
# noche, que es cuando más se visita un memorial.
#
# Offset fijo en vez de zoneinfo a propósito: Colombia no tiene horario de verano
# desde 1993, así que -05:00 vale todo el año, y así no dependemos de que la
# imagen del servidor traiga la base de datos de zonas horarias instalada.
ZONA_COLOMBIA = datetime.timezone(datetime.timedelta(hours=-5))

def a_hora_colombia(fecha):
    """Convierte un datetime UTC sin zona (los que guarda la base) a hora local."""
    if fecha is None:
        return None
    return fecha.replace(tzinfo=datetime.timezone.utc).astimezone(ZONA_COLOMBIA)

def ahora_colombia():
    """El instante actual en Colombia. Úsalo para saber en qué día estamos."""
    return datetime.datetime.now(ZONA_COLOMBIA)

# Solo donde se prueba: ver un aniversario sin esperar al año que viene. En Render no existe ALLOW_INSECURE_DEV_AUTH.
_HOY_FIJO = None
if os.getenv("ALLOW_INSECURE_DEV_AUTH", "false").lower() == "true" and os.getenv("HOY_DE_PRUEBA"):
    _HOY_FIJO = datetime.date.fromisoformat(os.environ["HOY_DE_PRUEBA"])
    print(f"ATENCION: el dia de hoy esta fijado en {_HOY_FIJO} (HOY_DE_PRUEBA)", flush=True)

def dia_de_hoy():
    """El día de Colombia para lo que se recuerda. Se calcula en cada llamada: así una prueba puede cambiar ahora_colombia."""
    return _HOY_FIJO or ahora_colombia().date()

def fecha_colombia_str(fecha, formato="%d/%m/%Y", vacio=""):
    """Formatea una fecha guardada en UTC con el día que le corresponde acá."""
    local = a_hora_colombia(fecha)
    return local.strftime(formato) if local else vacio

def parse_date_for_sorting(date_str):
    if not date_str: return (9999, 12, 31)
    date_str = str(date_str).lower()
    match_year = re.search(r'\b(18|19|20)\d{2}\b', date_str)
    year = int(match_year.group()) if match_year else 9999
    meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
    month = 12
    for i, m in enumerate(meses):
        if m in date_str:
            month = i + 1
            break
    match_day = re.search(r'\b([1-9]|[12]\d|3[01])\b', date_str)
    day = int(match_day.group()) if match_day else 31
    return (year, month, day)

# ==========================================
# EFEMÉRIDES: "UN DÍA COMO HOY, HACE X AÑOS"
# ==========================================
MESES_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

def _dia_valido(anio, mes, dia):
    try:
        datetime.date(anio, mes, dia)
        return True
    except ValueError:
        return False

def partes_fecha_momento(texto):
    """Saca (año, mes, día) del campo libre de un momento. mes y día pueden ser None.

    Devolver None cuando no se sabe es TODA la gracia de esta función.
    parse_date_for_sorting rellena con mes 12 y día 31 cuando no encuentra nada,
    que sirve para ordenar pero es veneno para una efeméride: publicaría
    aniversarios inventados cada 31 de diciembre. Y su regex de día agarra
    cualquier número de dos cifras, así que "Cumplió 15 años en 1985" le saldría
    como día 15.

    Regla firme: nunca se devuelve un día sin mes. Un día suelto no identifica
    ninguna fecha, y el campo lo llena el dueño a mano escribiendo frases.
    """
    if not texto:
        return (None, None, None)
    t = str(texto).strip().lower()

    # El año va aparte: puede estar en cualquier parte de la frase.
    m_anio = re.search(r'\b(?:18|19|20)\d{2}\b', t)
    anio = int(m_anio.group()) if m_anio else None

    # 15/08/1972 · 15-8-1972 (día primero, como se escribe en Colombia)
    m = re.search(r'\b(\d{1,2})[/\-.](\d{1,2})[/\-.](?:18|19|20)(\d{2})\b', t)
    if m and _dia_valido(anio or 2000, int(m.group(2)), int(m.group(1))):
        return (anio, int(m.group(2)), int(m.group(1)))

    # 1972-08-15 (ISO)
    m = re.search(r'\b(?:18|19|20)\d{2}[/\-.](\d{1,2})[/\-.](\d{1,2})\b', t)
    if m and _dia_valido(anio or 2000, int(m.group(1)), int(m.group(2))):
        return (anio, int(m.group(1)), int(m.group(2)))

    nombres = "|".join(MESES_ES)

    # "15 de agosto" · "15 agosto"
    m = re.search(rf'\b(\d{{1,2}})\s+(?:de\s+)?({nombres})\b', t)
    if m and _dia_valido(anio or 2000, MESES_ES[m.group(2)], int(m.group(1))):
        return (anio, MESES_ES[m.group(2)], int(m.group(1)))

    # "agosto de 1972" · "en agosto": mes sí, día no
    m = re.search(rf'\b({nombres})\b', t)
    if m:
        return (anio, MESES_ES[m.group(1)], None)

    return (anio, None, None)

def efemeride_del_dia(momentos, hoy):
    """Elige el momento cuyo aniversario cae hoy, o None si no hay ninguno.

    Tres niveles de precisión, y se prefiere siempre el más exacto:
      dia  -> el texto trae día y mes, y coinciden con hoy
      mes  -> trae el mes, y es el mes en curso
      anio -> todo lo demás: se cumplen años este año, aunque el día ya pasó o
              está por venir. Rota uno por día para no repetir lo mismo siempre.

    El último nivel es un cajón de sastre A PROPÓSITO. Antes solo recibía los
    momentos SIN mes, y eso dejaba fuera a los que tenían fecha completa de otro
    mes: en un memorial con tres momentos bien fechados el bloque salía 91 días
    al año y los otros 274 no aparecía nada, cuando bien podía decir "este año se
    cumplen 61 años de su nacimiento". Un aniversario no deja de serlo porque
    hoy no sea el día.

    `momentos` son los diccionarios que ya arma la vista, con 'anio' como texto.
    """
    exactos, del_mes, del_anio = [], [], []

    for mo in momentos:
        anio, mes, dia = partes_fecha_momento(mo.get("anio"))
        if not anio:
            continue
        cumple = hoy.year - anio
        if cumple < 1:  # todavía no hay aniversario que celebrar
            continue
        candidato = {**mo, "hace_anios": cumple}
        if mes and dia and (mes, dia) == (hoy.month, hoy.day):
            exactos.append(candidato)
        elif mes and mes == hoy.month:
            del_mes.append(candidato)
        else:
            del_anio.append(candidato)

    if exactos:
        return {**max(exactos, key=lambda c: c["hace_anios"]), "precision": "dia"}
    if del_mes:
        return {**max(del_mes, key=lambda c: c["hace_anios"]), "precision": "mes"}
    if del_anio:
        # Rotación por día, igual que el recuerdo de hoy: sin esto el bloque
        # diría lo mismo todo el año y se vuelve parte del decorado.
        elegido = del_anio[hoy.toordinal() % len(del_anio)]
        return {**elegido, "precision": "anio"}
    return None

def obtener_icono_momento(titulo):
    t = str(titulo).lower()
    if any(x in t for x in ["nace", "nacimiento", "bebe", "hijo", "hija", "nieto", "nieta"]): return "fa-baby"
    if any(x in t for x in ["boda", "matrimonio", "esposo", "esposa", "casaron"]): return "fa-ring"
    if any(x in t for x in ["viaje", "conoció", "viajó", "paseo", "vacaciones"]): return "fa-plane"
    if any(x in t for x in ["grado", "graduacion", "estudio", "universidad", "colegio"]): return "fa-graduation-cap"
    if any(x in t for x in ["trabajo", "empresa", "negocio", "fundo"]): return "fa-briefcase"
    if any(x in t for x in ["fallece", "adios", "muerte", "partida", "cielo"]): return "fa-dove"
    return "fa-star"

import cloudinary
import cloudinary.api
import cloudinary.uploader
from PIL import Image
from dotenv import load_dotenv

load_dotenv() 

API_KEY_GEMINI = os.getenv("GEMINI_API_KEY")

cloudinary.config( 
  cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME"), 
  api_key = os.getenv("CLOUDINARY_API_KEY"), 
  api_secret = os.getenv("CLOUDINARY_API_SECRET"),
  secure = True
)

import arbol
import conmemoraciones
import creacion
import cuadro
import database
import notificaciones
import placa
import placa_codigo
import planes
import respaldo
import subidas
from notificaciones import _entero_env, base_publica
from subidas import borrar_de_cloudinary, comprimir_imagen, quitar_lugar

# ==========================================
# LA GUARDIA: QUIÉN LLEGA A CADA HOMENAJE
# ==========================================
# Un homenaje que no está a la vista contesta igual que uno que no existe: si no, cualquiera
# sabría que alguien está preparando el de una persona. Va puesta en todas las rutas a la vez,
# así que una ruta nueva nace protegida y nadie tiene que acordarse de revisarla.
SIN_CLAVE = "sin-clave"            # pin_hash de un homenaje al que la familia aún no le pone clave
NUMERO_MAYOR = 2_147_483_647       # el entero más grande de la base; Postgres falla con uno mayor
PARAMETROS_CON_NUMERO = {"foto_id", "mensaje_id", "momento_id", "familiar_id", "vela_id", "comentario_id"}
PARAMETROS_CONOCIDOS = PARAMETROS_CON_NUMERO | {"identificador", "codigo", "reporte_id"}

RUTA_VERIFICAR_PIN = "/api/verificar_pin/{identificador}"
RUTA_RECORDAR = "/api/familia/recordar/{identificador}"
# Lo único que se puede hacer con un homenaje quitado, además de abrirlo.
RUTAS_DE_QUITADO = {RUTA_VERIFICAR_PIN, RUTA_RECORDAR} | {
    f"/api/homenajes/{{identificador}}/{orden}" for orden in ("mostrar", "deshacer", "quitar", "enlace")}

_COLUMNAS_GUARDIA = tuple(getattr(database.PerfilDifunto, columna) for columna in (
    "id", "identificador", "estado", "se_borra_en", "llave_hash", "pin_hash", "pin_familia",
    "creado_por", "publicado_en", "estado_pago", "plan", "pagado_hasta"))


def _no_esta():
    return HTTPException(status_code=404, detail=subidas.NO_ESTA)


def _es_numero(texto) -> bool:
    return bool(re.fullmatch(r"[0-9]{1,10}", str(texto))) and int(texto) <= NUMERO_MAYOR


def _se_puede_buscar(texto) -> bool:
    """Postgres falla con un carácter nulo o con letras a medias. Eso no es de ningún homenaje."""
    return (isinstance(texto, str) and 0 < len(texto) <= 300 and "\x00" not in texto
            and not any("\ud800" <= letra <= "\udfff" for letra in texto))


def _buscar_homenaje(parametros: dict, es_dueno: bool):
    """La fila del homenaje de una dirección, y cómo se encontró.

    Lo segundo es «vieja» (la dirección de antes de publicar), «final» (las 6 letras con que el
    panel nombra un borrador), «suelta» (una foto sin homenaje) o nada. Suelta la base enseguida:
    revisar una clave tarda, y mientras tanto otra petición puede usar esa conexión."""
    if any(not _es_numero(parametros[n]) for n in PARAMETROS_CON_NUMERO & set(parametros)):
        return None, ""
    P, columnas = database.PerfilDifunto, select(*_COLUMNAS_GUARDIA)
    if "identificador" in parametros:
        cual = parametros["identificador"]
        if not _se_puede_buscar(cual):
            return None, ""
        with database.engine.connect() as conn:
            # Las dos direcciones en una sola consulta. Con dos, la que no existe tardaba más que un
            # borrador, y ese rato de más le decía a un extraño cuáles sí existen.
            filas = conn.execute(columnas.where(
                (P.identificador == cual) | ((P.identificador_anterior != "") & (P.identificador_anterior == cual)))).all()
            if filas:
                fila = next((f for f in filas if f.identificador == cual), filas[0])
                return fila, "" if fila.identificador == cual else "vieja"
            if es_dueno and re.fullmatch(f"[{creacion._LETRAS_FINAL}]{{6}}", cual):
                filas = conn.execute(columnas.where(
                    P.estado == "borrador", P.identificador.like(f"%-{cual}")).limit(2)).all()
                if len(filas) == 1:
                    return filas[0], "final"
        return None, ""
    if "codigo" in parametros:
        codigo = str(parametros["codigo"]).lower()
        if not re.fullmatch(r"[a-z0-9]{6}", codigo):
            return None, ""
        with database.engine.connect() as conn:
            return conn.execute(columnas.where(P.codigo_qr == codigo)).first(), ""
    # Una foto, un mensaje, una vela: se llega por su número y de ahí a su homenaje.
    nombre = next(n for n in parametros if n in PARAMETROS_CON_NUMERO)
    numero, Foto = int(parametros[nombre]), database.FotoGaleria
    if nombre == "comentario_id":
        Fila = database.ComentarioFoto
        camino = columnas.add_columns(Fila.id.label("suya")).select_from(Fila).outerjoin(
            Foto, Foto.id == Fila.foto_id).outerjoin(P, P.id == Foto.perfil_id)
    else:
        Fila = {"foto_id": Foto, "mensaje_id": database.MensajeRecuerdo,
                "momento_id": database.MomentoInolvidable, "familiar_id": database.FamiliarArbol,
                "vela_id": database.VelaEncendida}[nombre]
        camino = columnas.add_columns(Fila.id.label("suya")).select_from(Fila).outerjoin(P, P.id == Fila.perfil_id)
    with database.engine.connect() as conn:
        fila = conn.execute(camino.where(Fila.id == numero)).first()
    return fila, "suelta" if fila is not None and fila.id is None else ""


def _revisar_homenaje(request: Request, parametros: dict) -> dict:
    """Busca el homenaje, decide si esta persona llega a él y lo anota en la petición.

    Consulta la base y puede revisar una clave, que son 100.000 vueltas: siempre en otro hilo."""
    es_dueno = _es_admin(request)
    fila, como = _buscar_homenaje(parametros, es_dueno)
    if como == "suelta":
        return {}          # la ruta contesta como siempre: solo administración
    if fila is None:
        raise _no_esta()
    homenaje = {
        "id": fila.id, "identificador": fila.identificador, "estado": creacion.estado_de(fila),
        "familia": fila.creado_por == "familia", "a_la_vista": creacion.a_la_vista(fila),
        "vieja": como == "vieja",
    }
    request.scope["homenaje"] = homenaje
    try:
        # La dirección de antes de publicar solo le sirve a quien lo creó: los demás no la conocen.
        if como == "vieja" and not (es_dueno or _tiene_llave(request, fila)):
            raise _no_esta()
        if not (es_dueno or homenaje["a_la_vista"]):
            _revisar_cerrado(request, fila, homenaje["estado"])
    except HTTPException as error:
        if error.status_code == 404:
            request.scope.pop("homenaje", None)     # que nada en la respuesta cuente que existe
        raise
    if "identificador" in parametros:
        parametros["identificador"] = fila.identificador
    return homenaje


def _revisar_cerrado(request: Request, fila, estado: str):
    """Uno que las visitas no ven: solo entra la familia, y no para todo."""
    ruta, leer = request.scope["route"].path, request.method in ("GET", "HEAD")
    if estado == "borrando":
        raise _no_esta()
    if estado == "borrador":
        if not _tiene_llave(request, fila):
            raise _no_esta()
        return
    if ruta == RUTA_VERIFICAR_PIN:
        return             # es la puerta de la familia
    try:
        entra = permiso(request, fila)
    except HTTPException:
        entra = ""         # muchos intentos: decirlo sería contar que el homenaje existe
    if not entra:
        raise _no_esta()
    if leer:
        return
    if estado == "retirado" and ruta != RUTA_RECORDAR:
        raise HTTPException(status_code=403, detail="Este homenaje no se está mostrando. Lo estamos revisando. "
                                                    "No se ha borrado nada.")
    if estado == "guardado" and fila.se_borra_en is not None and ruta not in RUTAS_DE_QUITADO:
        raise HTTPException(status_code=409, detail="Este homenaje se quitó. Para cambiarlo, toca primero Deshacer.")


def comprobar_homenaje(request: Request, identificador: str) -> dict:
    """La guardia, para las rutas que traen el identificador en el cuerpo y no en la dirección."""
    return _revisar_homenaje(request, {"identificador": identificador})


def _sitio(direccion: str) -> str:
    """El nombre y el puerto de una dirección, sin el puerto que se sobreentiende."""
    partes = urlsplit(direccion)
    sitio = partes.netloc.lower()
    corriente = {"http": ":80", "https": ":443"}.get(partes.scheme, "")
    return sitio[:-len(corriente)] if corriente and sitio.endswith(corriente) else sitio


def _revisar_origen(request: Request):
    """Que otra página no cambie un homenaje aprovechando la galleta de quien la visita."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origen = request.headers.get("origin")
    if origen is None:
        ajena = request.headers.get("sec-fetch-site", "").lower() == "cross-site"
    else:
        try:
            esquema = urlsplit(origen).scheme
            suyos = {_sitio(f"{esquema}://{request.headers.get('host', '')}"), _sitio(notificaciones.URL_BASE)}
            ajena = esquema not in ("http", "https") or _sitio(origen) not in suyos
        except ValueError:
            ajena = True
    if ajena:
        raise HTTPException(status_code=403, detail="Abre el homenaje en su propia página para cambiarlo.")


async def guardia(request: Request):
    """Pasa antes que cualquier ruta. Lo que no habla de un homenaje no gasta ni un hilo."""
    _revisar_origen(request)
    parametros = request.path_params
    if not parametros:
        return
    ruta = request.scope["route"].path
    raros = set(parametros) - PARAMETROS_CONOCIDOS
    if raros:
        raise RuntimeError(f"La guardia no sabe de qué homenaje habla {ruta}: {sorted(raros)}")
    if ruta.startswith("/api/admin/"):
        verificar_admin(request)       # antes de buscar: si no, el 404 diría cuáles existen
    if set(parametros) == {"reporte_id"}:
        return
    await run_in_threadpool(_revisar_homenaje, request, parametros)


# Las direcciones que nacieron con la creación por la familia: contestan con frases de la página.
RUTAS_NUEVAS = ("/api/homenajes", "/api/familia/", "/api/reportar/", "/api/guia_vista", "/api/admin/estado/",
                "/api/admin/enlace/", "/api/admin/contacto/", "/api/admin/reporte/", "/api/admin/renovar/")
RUTAS_SIN_GUARDAR = ("/api/homenajes", "/api/familia/", "/api/admin/enlace/")
NO_SE_LEYO = "No pudimos leer lo que enviaste. Inténtalo otra vez."


class AnotaEdicion:
    """Lo que toda respuesta de un homenaje lleva, y el día en que la familia lo cambió.

    El año de un borrador se cuenta desde el último cambio. Anotarlo aquí evita que una ruta se
    olvide y se borre un homenaje en el que la familia seguía trabajando."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        camino, metodo, codigo = scope["path"], scope["method"], 0

        async def enviar(mensaje):
            nonlocal codigo
            if mensaje["type"] == "http.response.start":
                codigo = mensaje["status"]
                encabezados, homenaje = MutableHeaders(scope=mensaje), scope.get("homenaje")
                if homenaje and homenaje["vieja"]:
                    encabezados["X-Homenaje"] = homenaje["identificador"]
                if homenaje and codigo < 400 and not homenaje["a_la_vista"]:
                    encabezados["Cache-Control"] = "private, no-store"
                if homenaje and codigo < 400 and (homenaje["familia"] or not homenaje["a_la_vista"]):
                    encabezados["X-Robots-Tag"] = "noindex"
                if camino.startswith(RUTAS_SIN_GUARDAR):
                    encabezados["Cache-Control"] = "no-store"
            await send(mensaje)

        try:
            await self.app(scope, receive, enviar)
        except Exception as e:
            # Lo que nadie esperaba. Si ya empezó a contestar, no hay nada que corregir.
            if codigo or (metodo in ("GET", "HEAD") and not camino.startswith(RUTAS_NUEVAS)):
                raise
            # Solo el tipo y el sitio: el mensaje de la base puede traer lo que escribió la familia.
            print(f"Error en {metodo} {scope['route'].path if 'route' in scope else camino}: {type(e).__name__}\n"
                  + "".join(traceback.format_tb(e.__traceback__)[-6:]), flush=True)
            await JSONResponse({"detail": creacion.NO_ALCANZO}, status_code=500)(scope, receive, enviar)
        homenaje = scope.get("homenaje")
        if (homenaje and homenaje["familia"] and metodo not in ("GET", "HEAD", "OPTIONS")
                and 0 < codigo < 400 and homenaje.get("permiso")):
            try:
                await run_in_threadpool(creacion.anotar_edicion, homenaje["id"])
            except Exception as e:
                print(f"No se anotó la edición: {type(e).__name__}", flush=True)


# Sin /docs ni /openapi.json: le enseñan todas las rutas a cualquiera.
app = FastAPI(title="Memorial Digital QR", dependencies=[Depends(guardia)],
              docs_url=None, redoc_url=None, openapi_url=None)
# La página del homenaje pasa de medio mega; comprimida viaja en una cuarta parte. Solo lo que pesa más de 1 KB.
from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1024)
# La última que se agrega queda por fuera: el peso se mira antes que todo lo demás.
app.add_middleware(AnotaEdicion)
app.add_middleware(subidas.TopeDePeso)

# ==========================================
# 🛡️ SEGURIDAD: AUTENTICACIÓN Y PROTECCIÓN
# ==========================================
SECRET_KEY = os.getenv("SECRET_KEY")
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH")
ALLOW_INSECURE_DEV_AUTH = os.getenv("ALLOW_INSECURE_DEV_AUTH", "false").lower() == "true"
# IMPORTANTE: ALLOW_INSECURE_DEV_AUTH=true JAMAS debe usarse en Render o en cualquier entorno de Produccion.
# Es exclusivamente para pruebas locales donde no se disponga de variables de entorno configuradas.

if not SECRET_KEY:
    if ALLOW_INSECURE_DEV_AUTH:
        SECRET_KEY = "dev-inseguro-cambiar-en-produccion"
    else:
        raise ValueError("FATAL ERROR: SECRET_KEY env var missing. Refusing to start.")

if not ADMIN_PASSWORD_HASH:
    if ALLOW_INSECURE_DEV_AUTH:
        ADMIN_PASSWORD_HASH = hashlib.sha256("admin123".encode()).hexdigest()
    else:
        raise ValueError("FATAL ERROR: ADMIN_PASSWORD_HASH env var missing. Refusing to start.")

# ------------------------------------------------------------------
# PIN FAMILIAR
# Antes se guardaba tal cual en la base de datos. Quien llegara a ella tenía
# el PIN de todas las familias, y el que viniera por defecto ('0000') abría
# cualquier memorial que nadie se hubiera molestado en cambiar.
#
# Ahora se guarda una huella PBKDF2 con sal propia por memorial. Conviene ser
# honestos sobre el alcance: un PIN de cuatro dígitos son diez mil
# combinaciones, y quien tenga la base de datos puede probarlas todas. Las
# 100.000 iteraciones encarecen cada prueba, y la sal impide resolver todos
# los memoriales de una sola pasada. Pero eso solo sirve si el servidor frena
# los intentos: por eso validar_pin_o_admin lleva el mismo bloqueo por IP que
# el inicio de sesión. La protección de verdad es permitir PINes más largos:
# se aceptan hasta 20 caracteres y se marca como débil el que siga siendo
# trivial. El número de iteraciones viaja dentro de la huella, así que puede
# cambiarse sin volver a migrar nada.
# ------------------------------------------------------------------
PIN_ITERACIONES = 100_000
PINES_DEBILES = {"0000", "1111", "1234", "4321", "0123", "9999", "12345", "123456"}


def hashear_pin(pin: str) -> str:
    """Devuelve la huella del PIN, con su sal y sus iteraciones dentro."""
    sal = secrets.token_bytes(16)
    huella = hashlib.pbkdf2_hmac("sha256", str(pin).encode(), sal, PIN_ITERACIONES)
    return f"pbkdf2${PIN_ITERACIONES}${sal.hex()}${huella.hex()}"


def pin_coincide(pin: str, guardado: str) -> bool:
    """Compara un PIN contra su huella. Nunca lanza: un formato raro es un no."""
    if not guardado or not pin:
        return False
    try:
        algoritmo, iteraciones, sal_hex, huella_hex = guardado.split("$")
        if algoritmo != "pbkdf2":
            return False
        calculada = hashlib.pbkdf2_hmac(
            "sha256", str(pin).encode(), bytes.fromhex(sal_hex), int(iteraciones)
        )
        return hmac.compare_digest(calculada.hex(), huella_hex)
    except Exception:
        return False


def pin_es_debil(pin: str) -> bool:
    return str(pin).strip() in PINES_DEBILES


# Aciertos recientes, para no pagar una PBKDF2 (~100-200 ms) en cada acción de la
# familia: la interfaz manda el PIN en cada petición. La clave lleva la huella,
# así que un cambio de PIN invalida la entrada por sí solo. Solo se guardan
# aciertos: un PIN equivocado paga el cálculo completo, y el bloqueo por IP
# corta la racha. Vive en memoria del proceso; se vacía al redesplegar.
_aciertos_pin = {}
ACIERTOS_PIN_TTL = 1800
ACIERTOS_PIN_MAX = 1000


def _pin_coincide_cacheado(pin: str, guardado: str) -> bool:
    # surrogatepass: una letra a medias, que puede llegar en el JSON, es un no y no un error.
    clave = (guardado, hashlib.sha256(str(pin).encode("utf-8", "surrogatepass")).hexdigest())
    ahora = time.time()
    vence = _aciertos_pin.get(clave)
    if vence and vence > ahora:
        return True
    if not pin_coincide(pin, guardado):
        return False
    if len(_aciertos_pin) >= ACIERTOS_PIN_MAX:
        _aciertos_pin.clear()
    _aciertos_pin[clave] = ahora + ACIERTOS_PIN_TTL
    return True


def verificar_pin_familiar(pin: str, perfil) -> bool:
    """Comprueba el PIN de un memorial.

    Si pin_familia tiene valor, es la escritura MÁS RECIENTE y manda: pasa en
    las filas que la migración aún no convirtió y, durante un despliegue, si la
    instancia vieja escribió un PIN nuevo en claro mientras la nueva ya corría.
    La migración lo convierte a huella en cuanto puede. Comparar bytes evita el
    TypeError de compare_digest con caracteres no ASCII.

    En los que hizo la familia, «Clavel 1948» y «clavel1948» son la misma clave.
    """
    if getattr(perfil, "creado_por", "") == "familia":
        pin = creacion.igualar_clave(str(pin or ""))
    antiguo = str(getattr(perfil, "pin_familia", "") or "")
    if antiguo:
        try:
            return hmac.compare_digest(str(pin or "").encode("utf-8"), antiguo.encode("utf-8"))
        except Exception:
            return False
    guardado = (getattr(perfil, "pin_hash", "") or "").strip()
    return bool(guardado) and _pin_coincide_cacheado(pin or "", guardado)


def asignar_pin(perfil, pin: str):
    """Escribe el PIN de un memorial: guarda la huella y borra el texto plano."""
    if perfil.creado_por == "familia":
        pin = creacion.igualar_clave(pin)
    perfil.pin_hash = hashear_pin(pin)
    perfil.pin_debil = 1 if pin_es_debil(pin) else 0
    perfil.pin_familia = ""


def migrar_pines_a_huella():
    """Convierte a huella los PINes que todavía estén en texto plano.

    Corre en un hilo aparte al arrancar (ver _lanzar_migracion_pines), para que
    uvicorn abra el puerto sin esperar a los cálculos: con muchos memoriales,
    hacerlo al importar podía hacer que Render diera el despliegue por fallido.
    Mientras termina, verificar_pin_familiar acepta las filas sin convertir.

    Cada fila se escribe de forma condicional — solo si sigue exactamente como
    se leyó —, así dos procesos arrancando a la vez no se pisan, y un PIN que la
    familia cambie mientras tanto nunca se sobreescribe con la huella del viejo.
    Es idempotente: cuando no queda nada en claro, no hace nada.
    """
    try:
        import database
        from sqlalchemy import or_
        db = database.SessionLocal()
        try:
            Perfil = database.PerfilDifunto
            pendientes = db.query(Perfil.id, Perfil.pin_familia).filter(
                Perfil.pin_familia.isnot(None), Perfil.pin_familia != ""
            ).all()
            convertidos = 0
            for pid, claro in pendientes:
                claro = str(claro)
                n = db.query(Perfil).filter(Perfil.id == pid, Perfil.pin_familia == claro).update(
                    {"pin_hash": hashear_pin(claro), "pin_debil": 1 if pin_es_debil(claro) else 0, "pin_familia": ""},
                    synchronize_session=False,
                )
                convertidos += n
                if convertidos and convertidos % 20 == 0:
                    db.commit()   # que un corte a mitad no tire el avance
            # Filas sin PIN de ningún tipo: quedan con el '0000' que siempre fue
            # el valor por defecto, marcadas como débiles para que el panel avise.
            huerfanas = db.query(Perfil).filter(
                or_(Perfil.pin_hash.is_(None), Perfil.pin_hash == ""),
                or_(Perfil.pin_familia.is_(None), Perfil.pin_familia == ""),
            ).all()
            for perfil in huerfanas:
                asignar_pin(perfil, "0000")
            db.commit()
            if convertidos or huerfanas:
                ids = ", ".join(h.identificador for h in huerfanas) or "ninguno"
                print(f"PIN: {convertidos} memorial(es) pasaron de texto plano a huella; "
                      f"{len(huerfanas)} sin PIN quedaron con 0000 ({ids}).", flush=True)
        finally:
            db.close()
    except Exception as e:
        # Solo el tipo: el mensaje de SQLAlchemy puede traer los valores de las columnas.
        print(f"Aviso: no se pudieron migrar los PINes ({type(e).__name__}). "
              f"Siguen valiendo los antiguos.", flush=True)


def _firmar_cookie(data: dict) -> str:
    """Crea una cookie firmada con HMAC-SHA256"""
    data["t"] = int(time.time())
    payload = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"

def _verificar_cookie(cookie_val: str, max_age: int = 86400):
    """Verifica una cookie firmada. Retorna dict o None."""
    try:
        payload, sig = cookie_val.rsplit(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload))
        if time.time() - data.get("t", 0) > max_age:
            return None
        return data
    except Exception:
        return None

def verificar_admin(request: Request):
    """Dependency: Verifica que el request venga de un admin autenticado via cookie."""
    cookie = request.cookies.get("admin_session")
    if not cookie:
        raise HTTPException(status_code=401, detail="No autorizado")
    data = _verificar_cookie(cookie)
    if not data or data.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Sesión expirada o inválida")
    return True

def _es_admin(request: Request) -> bool:
    """Verifica si el request viene de un admin, sin lanzar excepción."""
    cookie = request.cookies.get("admin_session")
    if not cookie:
        return False
    data = _verificar_cookie(cookie)
    return data is not None and data.get("role") == "admin"

# ------------------------------------------------------------------
# QUIÉN ES: LA LLAVE, EL PANEL O LA CLAVE
#
# La llave es de quien creó el homenaje: 128 bits en una galleta, y en la base solo su huella.
# El pase es lo que queda en el celular después de escribir la clave, para no escribirla otra
# vez; va atado a la clave de ese momento, así que cambiarla los apaga todos.
# ------------------------------------------------------------------
DURA_LLAVE = 400 * 86400           # lo más que aceptan los navegadores
DURA_PASE_CORTO = 86400
TOPE_LLAVES = 100
TOPE_PASES = 20
SIN_PERMISO = "No tienes permiso para cambiar este homenaje."
SOLO_CON_LLAVE = ("Eso se hace desde el celular donde se creó o con el enlace privado. "
                  "¿Ya no los tienes? Escríbenos por WhatsApp.")
SOLO_EN_PANEL = "Eso se hace desde el panel."


def _tiene_llave(request: Request, perfil) -> bool:
    """Sin freno: 128 bits no se adivinan probando."""
    guardada, llave = perfil.llave_hash or "", request.cookies.get(f"familia_{perfil.id}", "")
    return bool(guardada) and creacion.llave_valida(llave) and hmac.compare_digest(
        creacion.huella_llave(llave), guardada)


def _marca_de_clave(perfil) -> str:
    """De qué clave es un pase. Vacío si no hay clave, o si la migración aún no la convirtió."""
    guardada = (perfil.pin_hash or "").strip()
    if guardada in ("", SIN_CLAVE) or perfil.pin_familia:
        return ""
    return hashlib.sha256(guardada.encode()).hexdigest()[:16]


def _abre_el_pase(valor: str, perfil):
    """Lo que dice un pase si todavía sirve para este homenaje, o None."""
    datos, marca = _verificar_cookie(valor, DURA_LLAVE), _marca_de_clave(perfil)
    if not datos or not marca or datos.get("tipo") != "pase" or datos.get("id") != perfil.id or datos.get("p") != marca:
        return None
    if not datos.get("largo") and time.time() - datos["t"] > DURA_PASE_CORTO:
        return None
    return datos


def _pase_vigente(request: Request, perfil):
    valor = request.cookies.get(f"pase_{perfil.id}")
    return _abre_el_pase(valor, perfil) if valor else None


def _calcular_permiso(request: Request, perfil) -> str:
    if _tiene_llave(request, perfil):
        return "llave"
    if _es_admin(request):
        return "dueno"
    if _pase_vigente(request, perfil):
        return "pin"
    clave = request.headers.get("x-family-pin", "")
    if not clave.strip():
        return ""
    alcance = f"pin:{perfil.identificador}"
    verificar_bloqueo(request, alcance)
    acierto = verificar_pin_familiar(clave, perfil)
    # Otra vez después de comparar: la huella tarda ~100 ms y hay unos cuarenta hilos, así que
    # una ráfaga entraba entera antes de que se anotara el primer fallo. Con esto,
    # quien ya agotó los suyos no se entera de si este era el bueno.
    verificar_bloqueo(request, alcance)
    if not acierto:
        registrar_fallo(request, alcance)
        return ""
    limpiar_intentos(request, alcance)
    return "pin"


def permiso(request: Request, perfil) -> str:
    """«llave», «dueno», «pin» o nada. La llave va antes que el panel: quien prueba la creación
    con el panel abierto en el mismo navegador tiene que poder publicar.

    Se calcula una vez por petición: la guardia y la ruta preguntan lo mismo, y dos veces
    serían dos intentos fallidos por cada clave mal escrita."""
    homenaje = request.scope.get("homenaje")
    if not homenaje or homenaje["id"] != perfil.id:
        return _calcular_permiso(request, perfil)
    if "permiso" not in homenaje:
        homenaje["permiso"] = _calcular_permiso(request, perfil)
    return homenaje["permiso"]


def validar_pin_o_admin(request: Request, perfil):
    """Permite cambiar el homenaje con la llave, con el panel, con un pase o con la clave escrita."""
    if permiso(request, perfil):
        return
    if perfil.creado_por == "familia":
        # Llegar sin clave no cuenta como intento: un pase vencido bloquearía el celular en seis toques.
        raise HTTPException(status_code=403, detail=SIN_PERMISO)
    if not request.headers.get("x-family-pin", "").strip():
        alcance = f"pin:{perfil.identificador}"
        verificar_bloqueo(request, alcance)
        registrar_fallo(request, alcance)
    raise HTTPException(status_code=403, detail="PIN familiar requerido o incorrecto")


def _solo_con_llave(quien: str):
    """El texto de cada quien cuando algo se hace solo desde el celular que lo creó."""
    dice = {"dueno": SOLO_EN_PANEL, "pin": SOLO_CON_LLAVE}.get(quien, SIN_PERMISO)
    return HTTPException(status_code=403, detail=dice)


def exigir_llave(request: Request, perfil):
    """Para lo que decide sobre el homenaje entero: la clave que se comparte con los primos no basta."""
    quien = permiso(request, perfil)
    if quien != "llave":
        raise _solo_con_llave(quien)


def exigir_funcion(request: Request, perfil, funcion: str):
    """Lo que el plan no trae se rechaza aquí, y no solo se esconde el botón."""
    if not planes.puede(perfil, funcion) and not _es_admin(request):
        raise HTTPException(status_code=403, detail="Esto no viene incluido en este homenaje. "
                                                    "Si lo necesitas, escríbenos por WhatsApp.")


def exigir_pin_o_admin(request: Request, perfil):
    """Igual que validar_pin_o_admin, pero para elementos sueltos (una foto, un
    mensaje) a los que se llega por su id numérico.

    Antes se escribía `if foto.perfil: validar_pin_o_admin(...)`, así que un
    elemento sin perfil asociado se podía borrar SIN ninguna credencial. Aquí la
    ausencia de perfil deniega en vez de permitir: solo el admin puede tocar
    huérfanos.
    """
    if perfil is None:
        if _es_admin(request):
            return
        raise HTTPException(status_code=403, detail="Elemento sin memorial asociado: solo el administrador puede modificarlo.")
    # Con el panel también se pregunta aquí: así queda anotado que el homenaje cambió.
    validar_pin_o_admin(request, perfil)

# ------------------------------------------------------------------
# LAS GALLETAS DE LA FAMILIA
# ------------------------------------------------------------------
def _poner_galleta(response, request: Request, nombre: str, valor: str, dura=None):
    """Siempre segura, menos en el computador de quien programa, donde no hay https."""
    local = request.url.hostname in ("localhost", "127.0.0.1")
    response.set_cookie(nombre, valor, max_age=dura, httponly=True, samesite="lax", path="/", secure=not local)


def _galletas_familia(request: Request):
    """Las llaves y los pases que trae el celular: dos diccionarios de número a valor."""
    llaves, pases = {}, {}
    for nombre, valor in request.cookies.items():
        partes = re.fullmatch(r"(familia|pase)_([1-9][0-9]{0,9})", nombre)
        if partes and _es_numero(partes[2]):
            (llaves if partes[1] == "familia" else pases)[int(partes[2])] = valor
    return llaves, pases


def _filas_de_galletas(numeros) -> dict:
    P = database.PerfilDifunto
    with database.engine.connect() as conn:
        filas = conn.execute(select(P.id, P.estado, P.llave_hash, P.pin_hash, P.pin_familia)
                             .where(P.id.in_(list(numeros)))).all()
    return {fila.id: fila for fila in filas if creacion.estado_de(fila) != "borrando"}


def _llave_abre(llave: str, fila) -> bool:
    return (fila is not None and bool(fila.llave_hash) and creacion.llave_valida(llave)
            and hmac.compare_digest(creacion.huella_llave(llave), fila.llave_hash))


def poner_llave(response, request: Request, perfil_id: int, llave: str):
    """Reconoce este celular. Con cien guardadas se apagan las que ya no abren; una que sirve, nunca."""
    llaves, _ = _galletas_familia(request)
    llaves.pop(perfil_id, None)
    if len(llaves) >= TOPE_LLAVES:
        filas = _filas_de_galletas(llaves)
        for otro, guardada in llaves.items():
            if not _llave_abre(guardada, filas.get(otro)):
                response.delete_cookie(f"familia_{otro}", path="/")
    _poner_galleta(response, request, f"familia_{perfil_id}", llave, DURA_LLAVE)


def poner_pase(response, request: Request, perfil, largo: bool):
    """Recuerda que en este celular se escribió la clave: 400 días, o hasta cerrar el navegador."""
    marca = _marca_de_clave(perfil)
    if not marca:
        return
    _, pases = _galletas_familia(request)
    pases.pop(perfil.id, None)
    sobran_pases = len(pases) - (TOPE_PASES - 1)
    if sobran_pases > 0:
        filas = _filas_de_galletas(pases)

        def orden(otro):
            datos = _abre_el_pase(pases[otro], filas[otro]) if otro in filas else None
            return (1, datos["t"]) if datos else (0, 0)     # primero las que no sirven, luego la más vieja

        for otro in sorted(pases, key=orden)[:sobran_pases]:
            response.delete_cookie(f"pase_{otro}", path="/")
    valor = _firmar_cookie({"tipo": "pase", "id": perfil.id, "p": marca, "largo": bool(largo)})
    _poner_galleta(response, request, f"pase_{perfil.id}", valor, DURA_LLAVE if largo else None)


def _renovar_galletas(response, request: Request, perfil):
    """Quien vuelve no se queda por fuera a los 400 días. El pase corto no se alarga."""
    if _tiene_llave(request, perfil):
        _poner_galleta(response, request, f"familia_{perfil.id}", request.cookies[f"familia_{perfil.id}"], DURA_LLAVE)
    pase = _pase_vigente(request, perfil)
    if pase and pase.get("largo"):
        poner_pase(response, request, perfil, True)


def apagar_galletas(response, perfil_id: int):
    response.delete_cookie(f"familia_{perfil_id}", path="/")
    response.delete_cookie(f"pase_{perfil_id}", path="/")


def mis_homenajes(request: Request, response) -> list:
    """Los homenajes que este celular puede abrir, el último que cambió primero. Hasta 20.

    Si la base no contesta, la portada sale igual, sin la lista, y no se apaga ninguna galleta."""
    llaves, pases = _galletas_familia(request)
    llaves = dict(list(llaves.items())[:TOPE_LLAVES])
    largos = {}
    for numero, valor in pases.items():
        datos = _verificar_cookie(valor, DURA_LLAVE)
        if datos and datos.get("largo"):
            largos[numero] = valor
    if not llaves and not largos:
        return []
    P = database.PerfilDifunto
    try:
        with database.engine.connect() as conn:
            filas = conn.execute(select(
                *_COLUMNAS_GUARDIA, P.nombre, P.nombre_corto, P.foto_perfil, P.paso, P.ultima_edicion,
            ).where(P.id.in_(set(llaves) | set(largos)))).all()
    except Exception as e:
        print(f"No se pudieron leer los homenajes de este celular: {type(e).__name__}", flush=True)
        return []
    filas = {fila.id: fila for fila in filas if creacion.estado_de(fila) != "borrando"}
    con_llave = {n for n in llaves if n in filas and _tiene_llave(request, filas[n])}
    con_pase = {n for n in largos if n in filas and creacion.estado_de(filas[n]) != "borrador"
                and _abre_el_pase(largos[n], filas[n])}
    mios = sorted((filas[n] for n in con_llave | con_pase), reverse=True,
                  key=lambda f: (f.ultima_edicion is not None, f.ultima_edicion or 0, f.id))[:20]
    # Solo la portada renueva y apaga galletas. /crear y /familia muestran la misma lista sin tocarlas.
    if request.url.path == "/":
        for numero in set(llaves) - con_llave:
            response.delete_cookie(f"familia_{numero}", path="/")
        for numero in set(largos) - con_pase:
            response.delete_cookie(f"pase_{numero}", path="/")
        for fila in mios:
            _renovar_galletas(response, request, fila)
    if mios:
        response.headers["Cache-Control"] = "private, no-store"
    return [{
        "identificador": fila.identificador, "nombre": fila.nombre or "",
        "nombres": creacion.partir_nombre(fila.nombre or "", fila.nombre_corto or "")[0],
        "url": f"/perfil/{fila.identificador}", "estado": creacion.estado_de(fila),
        "foto": miniatura(_foto_propia(fila)) if _foto_propia(fila) else "",
        "paso": fila.paso or "", "permiso": "llave" if fila.id in con_llave else "pin",
        "se_borra_el": _se_borra_el(fila), "a_la_vista": creacion.a_la_vista(fila),
    } for fila in mios]


def _dia(fecha):
    """AAAA-MM-DD en Colombia, o null."""
    return a_hora_colombia(fecha).strftime("%Y-%m-%d") if fecha else None


def _se_borra_el(perfil):
    return _dia(perfil.se_borra_en) if creacion.estado_de(perfil) == "guardado" else None


# ==========================================
# ⏱️ RATE LIMITER IN-MEMORY (MVP)
# Para producción multi-instancia usar Redis.
# ==========================================
_rate_store = defaultdict(list)
_llamadas_al_freno = 0


def _olvidar_lo_viejo():
    """Cada mil llamadas saca las direcciones sin nada en la última hora: si no, la lista
    crece sin parar hasta el próximo despliegue."""
    global _llamadas_al_freno
    _llamadas_al_freno += 1
    if _llamadas_al_freno % 1000:
        return
    ahora = time.time()
    for contador in (_rate_store, _intentos_fallidos):
        for clave, veces in list(contador.items()):
            if not veces or ahora - veces[-1] > 3600:
                contador.pop(clave, None)


def _ip_cliente(request: Request) -> str:
    """La dirección del visitante; sin esto todas las peticiones parecerían venir del
    proxy y compartirían cupo.

    CF-Connecting-IP la pone Cloudflare, que va delante de Render, y el visitante no la
    puede inventar. X-Forwarded-For sí: basta mandarla con un número distinto cada vez
    para saltarse el freno del PIN. Por eso solo se usa si no viene la primera."""
    reenviada = request.headers.get("x-forwarded-for", "").split(",")[0]
    ip = (request.headers.get("cf-connecting-ip") or reenviada).strip()
    if not ip:
        return request.client.host if request.client else "unknown"
    try:
        # En IPv6 cada casa tiene millones de direcciones: se cuenta la casa, no la dirección.
        if ipaddress.ip_address(ip).version == 6:
            return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    except ValueError:
        pass
    return ip


def rate_limit_check(request: Request, endpoint: str, max_calls: int = 10, window: int = 60):
    """Limita las llamadas por IP a un endpoint específico."""
    _olvidar_lo_viejo()
    key = f"{_ip_cliente(request)}:{endpoint}"
    now = time.time()
    _rate_store[key] = [t for t in _rate_store[key] if now - t < window]
    if len(_rate_store[key]) >= max_calls:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes. Intenta más tarde.")
    _rate_store[key].append(now)


def _freno(clave: str, tope: int, ventana: int = 60):
    """El de las rutas nuevas: dice cuánto esperar, y la página espera sola y sigue."""
    _olvidar_lo_viejo()
    ahora = time.time()
    recientes = [t for t in _rate_store[clave] if ahora - t < ventana]
    _rate_store[clave] = recientes
    if len(recientes) >= tope:
        espera = min(60, max(1, int(ventana - (ahora - recientes[0])) + 1))
        raise HTTPException(status_code=429, detail="Vamos muy rápido. Espera un momento.",
                            headers={"Retry-After": str(espera)})
    recientes.append(ahora)


async def freno_familia(request: Request):
    """60 por minuto y por conexión, entre todas las rutas de la familia."""
    _freno(f"{_ip_cliente(request)}:familia", 60)


TOPE_FOTOS_HORA = max(1, _entero_env("TOPE_FOTOS_HORA", 300))


def _conexion_amplia(request: Request) -> str:
    """Como _ip_cliente, pero en IPv6 agrupa por /56: es lo que recibe una casa entera."""
    ip = _ip_cliente(request)
    try:
        red = ipaddress.ip_network(ip, strict=False)
        return str(red.supernet(new_prefix=56)) if red.version == 6 else ip
    except ValueError:
        return ip


def _freno_de_fotos(request: Request, cuantas: int):
    """300 por hora. Se mira antes de sumar: un envío grande que empieza por debajo pasa entero."""
    clave, ahora = f"{_conexion_amplia(request)}:fotos", time.time()
    recientes = [t for t in _rate_store[clave] if ahora - t < 3600]
    _rate_store[clave] = recientes
    if len(recientes) >= TOPE_FOTOS_HORA:
        raise HTTPException(status_code=429, detail="Se han subido muchas fotos desde esta conexión. "
                                                    "Lo demás está guardado. Inténtalo en una hora.")
    recientes.extend([ahora] * cuantas)


# ==========================================
# 🔒 FRENO A LA FUERZA BRUTA (PIN Y ADMIN)
#
# El PIN familiar son 4 dígitos: 10.000 combinaciones. Sin freno, un script las
# prueba todas en minutos y entra a editar o borrar el memorial. Aquí contamos
# los INTENTOS FALLIDOS y bloqueamos temporalmente; los aciertos no gastan cupo.
# El contador es por proceso y se reinicia al desplegar (limitación conocida del
# almacenamiento en memoria), pero convierte un ataque de minutos en uno de días.
# ==========================================
_intentos_fallidos = defaultdict(list)
MAX_INTENTOS = 6
VENTANA_BLOQUEO = 900  # 15 minutos


def _clave_intentos(request: Request, alcance: str) -> str:
    return f"{_ip_cliente(request)}:{alcance}"


def verificar_bloqueo(request: Request, alcance: str):
    """Corta el paso si esta IP ya falló demasiadas veces. Llamar ANTES de comparar."""
    _olvidar_lo_viejo()
    clave = _clave_intentos(request, alcance)
    ahora = time.time()
    _intentos_fallidos[clave] = [t for t in _intentos_fallidos[clave] if ahora - t < VENTANA_BLOQUEO]
    if len(_intentos_fallidos[clave]) >= MAX_INTENTOS:
        espera = int((VENTANA_BLOQUEO - (ahora - _intentos_fallidos[clave][0])) / 60) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Demasiados intentos fallidos. Vuelve a intentarlo en {espera} minutos."
        )


def registrar_fallo(request: Request, alcance: str):
    """Anota un intento fallido para esta IP."""
    _intentos_fallidos[_clave_intentos(request, alcance)].append(time.time())


def limpiar_intentos(request: Request, alcance: str):
    """Borra el historial tras un acceso correcto."""
    _intentos_fallidos.pop(_clave_intentos(request, alcance), None)


os.makedirs("static", exist_ok=True) 
app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")


def pagina_no_encontrada(request: Request):
    """La página amable de un enlace que no lleva a ninguna parte.

    Quien llega aquí casi siempre tiene un enlace cortado al copiarlo, y busca a
    alguien que perdió. Antes veía {"detail":"Not Found"}, y Chrome en el iPhone
    ni siquiera lo mostraba: le ofrecía descargar un archivo "document.json"."""
    ruta = request.url.path
    es_memorial = ruta.startswith(("/perfil", "/generar_qr", "/arbol", "/q/", "/Q/"))
    return templates.TemplateResponse(
        "no_encontrado.html", {"request": request, "es_memorial": es_memorial}, status_code=404)


@app.exception_handler(ErrorHTTP)
async def responder_error_http(request: Request, error: ErrorHTTP):
    """Un 404 abierto en el navegador recibe una página; todo lo demás, JSON.

    La diferencia la hace el encabezado Accept: al abrir un enlace el navegador
    pide text/html, mientras que los fetch() de las plantillas piden */* y
    esperan el JSON de siempre. En /perfil/ siempre es la página: ahí solo se llega
    abriendo un enlace."""
    abre_una_pagina = (request.method == "GET"
                       and ("text/html" in request.headers.get("accept", "")
                            or request.url.path.startswith("/perfil/"))
                       and not request.url.path.startswith(("/api/", "/static/")))
    if error.status_code == 404 and abre_una_pagina:
        return pagina_no_encontrada(request)
    if error.detail == "There was an error parsing the body" and request.url.path.startswith(RUTAS_NUEVAS):
        error = HTTPException(status_code=400, detail=NO_SE_LEYO)
    return await http_exception_handler(request, error)


@app.exception_handler(RequestValidationError)
async def responder_lo_que_no_se_leyo(request: Request, error: RequestValidationError):
    """En las rutas nuevas, una frase que la página muestra tal cual. Las de antes siguen con 422."""
    if request.url.path.startswith(RUTAS_NUEVAS):
        return JSONResponse({"detail": NO_SE_LEYO}, status_code=400)
    return await request_validation_exception_handler(request, error)


@app.exception_handler(creacion.NoEsta)
async def responder_no_esta(request: Request, error: creacion.NoEsta):
    return await responder_error_http(request, _no_esta())


@app.exception_handler(creacion.Choque)
async def responder_choque(request: Request, error: creacion.Choque):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(creacion.NoAhora)
async def responder_no_ahora(request: Request, error: creacion.NoAhora):
    encabezados = {"Retry-After": str(error.esperar)} if error.esperar else None
    return JSONResponse({"detail": str(error)}, status_code=503, headers=encabezados)


def miniatura(url: str, ancho: int = 400) -> str:
    """Devuelve una versión ligera de la imagen para las cuadrículas.

    En Cloudinary inserta transformaciones (formato y calidad automáticos + recorte),
    lo que baja una foto de ~2MB a ~30KB. Con 50 fotos eso es la diferencia entre
    un scroll fluido y uno que se traba en el celular. URLs de otros orígenes se
    devuelven intactas.
    """
    if not url or "/upload/" not in url or "res.cloudinary.com" not in url:
        return url
    return url.replace("/upload/", f"/upload/f_auto,q_auto,w_{ancho},c_fill,g_auto/", 1)


def retrato(url: str, lado: int, para_papel: bool = False) -> str:
    """La cara de alguien del árbol, en cuadrado: la página la recorta en círculo.

    Se le pide a Cloudinary que centre en el rostro, porque casi ninguna de estas
    fotos es un retrato: son recortes de paseos y fiestas. Si es un video se usa su
    primer fotograma. Las fotos de otros sitios van tal cual.

    Para el papel se pide el mismo recorte pero sin agrandarla: si la foto es pequeña
    tiene que llegar pequeña, y así cuadro.py puede avisar que se verá borrosa."""
    url = str(url or "").strip()
    if "/upload/" not in url or "res.cloudinary.com" not in url:
        return url
    cuadro_del_video = ""
    if _es_video(url):
        cuadro_del_video, url = "so_0,", url[:url.rfind(".")] + ".jpg"
    pedido = (f"ar_1:1,c_fill,g_face/c_limit,w_{lado},f_jpg,q_92" if para_papel
              else f"f_auto,q_auto,w_{lado},h_{lado},c_fill,g_face")
    return url.replace("/upload/", f"/upload/{cuadro_del_video}{pedido}/", 1)


def liviano(url: str, ancho: int = 720) -> str:
    """Sirve una portada o un retrato al tamaño en que se va a ver, no al que se subió.

    Vale para imagen y para video, y en video es donde cambia todo: las portadas y
    los retratos se suben desde el celular sin comprimir, y se estaban sirviendo
    crudos. Medido en el memorial de referencia, con los dos videos que llevan
    autoplay y por lo tanto se descargan solos al abrir:

        portada  16.58 MB -> 1.06 MB   (f_auto,q_auto,w_720)
        retrato   7.75 MB -> 0.60 MB   (f_auto,q_auto,w_320)

    Son 23.5 MB que bajaban antes de que se viera nada. En 3G eso es más de ocho
    minutos mirando una pantalla vacía, de pie frente a una lápida. No se cambia
    el contenido que eligió la familia: el video sigue siendo video, transcodificado.

    A diferencia de miniatura(), no recorta (sin c_fill): la portada y el retrato
    tienen su propio encuadre y recortarlos les cambiaría la composición.
    """
    if not url or "/upload/" not in url or "res.cloudinary.com" not in url:
        return url
    liviana = url.replace("/upload/", f"/upload/f_auto,q_auto,w_{ancho}/", 1)
    # A los .mov hay que pedirles un contenedor que el navegador sepa reproducir;
    # f_auto entrega mp4 o webm según quien pida, pero la extensión debe cambiar.
    if liviana.lower().endswith((".mov", ".m4v")):
        liviana = liviana[:liviana.rfind(".")] + ".mp4"
    return liviana

def audio_web(url: str) -> str:
    """Sirve la nota de voz como audio y no como video.

    Se graba desde el celular y Cloudinary la guarda con extensión de video (.mov,
    .mp4): es un contenedor de video cargando solo audio. Medido en el memorial de
    referencia: 0.51 MB en .mov contra 0.05 MB en mp3, un 89% menos.

    No parece mucho al lado de las portadas, pero es la voz de él: en 3G son diez
    segundos de espera antes de oírlo, contra uno.
    """
    url = str(url or "").strip()
    if not url or "res.cloudinary.com" not in url or "/upload/" not in url:
        return url
    convertida = url.replace("/upload/", "/upload/f_mp3,q_auto/", 1)
    punto = convertida.rfind(".")
    barra = convertida.rfind("/")
    if punto > barra:                     # tiene extensión: se cambia
        convertida = convertida[:punto]
    return convertida + ".mp3"

templates.env.filters["miniatura"] = miniatura
templates.env.filters["liviano"] = liviano
templates.env.filters["audio_web"] = audio_web

_versiones = {}


def version_estatica(nombre: str) -> str:
    """12 letras que cambian cuando cambia el archivo: así nadie se queda con el guion de ayer.

    Vacío si no existe, para que una página no se caiga por un guion que falta."""
    try:
        ruta = os.path.join("static", nombre)
        cuando = os.stat(ruta).st_mtime_ns
        if _versiones.get(nombre, (None,))[0] != cuando:
            with open(ruta, "rb") as archivo:
                _versiones[nombre] = (cuando, hashlib.sha256(archivo.read()).hexdigest()[:12])
        return _versiones[nombre][1]
    except OSError:
        return ""


templates.env.globals["version_estatica"] = version_estatica


# ==========================================
# VISTA PREVIA DEL ENLACE (WhatsApp y redes)
# ==========================================
# 1200x630 es la medida que esperan WhatsApp, Facebook y compañía.
# f_jpg y no f_auto a propósito: f_auto negocia el formato con quien pide (WebP,
# AVIF), y los robots que arman la vista previa no siempre saben leerlos. Un JPG
# lo entiende todo el mundo. g_auto centra en las caras, que es lo que importa acá.
OG_ANCHO, OG_ALTO = 1200, 630
_OG_TRANSFORMACION = f"f_jpg,q_auto,w_{OG_ANCHO},h_{OG_ALTO},c_fill,g_auto"

def _es_video(url) -> bool:
    return str(url or "").lower().endswith((".mp4", ".mov", ".webm", ".m4v"))

def imagen_compartible(url) -> str:
    """Convierte una URL de Cloudinary en una imagen apta para la vista previa.

    Si le entra un video le saca un fotograma; si es imagen, la reencuadra. En
    ambos casos sale un JPG del tamaño correcto. Devuelve "" cuando la URL no
    sirve, para que quien llame siga probando con la siguiente candidata.
    """
    url = str(url or "").strip()
    if not url or "res.cloudinary.com" not in url or "/upload/" not in url:
        return ""
    if _es_video(url):
        # so_0 = el fotograma del segundo cero, y se cambia la extensión a .jpg
        sin_extension = url[:url.rfind(".")]
        return sin_extension.replace("/upload/", f"/upload/so_0,{_OG_TRANSFORMACION}/", 1) + ".jpg"
    return url.replace("/upload/", f"/upload/{_OG_TRANSFORMACION}/", 1)

_RUTA_IMAGEN_DEFECTO = "static/fotos/portada-compartir.jpg"

def _medidas_imagen_defecto():
    """Mide la imagen genérica del sitio una sola vez, al arrancar.

    Hace falta porque og:image:width/height tienen que decir la verdad: si
    declaramos 1200x630 para una imagen que mide otra cosa, algunos lectores de
    vista previa la renderizan mal o la descartan. Las de Cloudinary sí salen
    exactas porque nosotros pedimos el tamaño; esta es un archivo que el dueño
    puede cambiar cuando quiera, así que se pregunta en vez de suponer.
    """
    try:
        with Image.open(_RUTA_IMAGEN_DEFECTO) as img:
            return img.size
    except Exception:
        return (OG_ANCHO, OG_ALTO)

OG_DEFECTO_ANCHO, OG_DEFECTO_ALTO = _medidas_imagen_defecto()

def imagen_para_compartir(perfil, lista_portadas, fotos_feed, url_base) -> dict:
    """La foto que verá quien reciba el enlace del memorial.

    Antes se mandaba la primera portada sin mirar qué era. En los memoriales con
    portada en video eso significaba apuntar el og:image a un .mov de 16 MB:
    WhatsApp lo pedía, se encontraba un QuickTime y mostraba la tarjeta pelada,
    sin la cara de la persona. Justo el enlace que la familia va a repartir.

    Se prueba en orden y la primera que dé una imagen gana: la portada que eligió
    el dueño, la foto del perfil, la primera de la galería, y si nada sirve la
    imagen genérica del sitio. Las URL que no son de Cloudinary (como el avatar
    en blanco por defecto) se saltan solas, que es lo que queremos: mejor la
    imagen del sitio que un muñeco gris.
    """
    candidatas = []
    if lista_portadas:
        candidatas.append(lista_portadas[0].get("url"))
    candidatas.append(getattr(perfil, "foto_perfil", ""))
    if fotos_feed:
        candidatas.append(fotos_feed[0].get("url"))

    for candidata in candidatas:
        lista = imagen_compartible(candidata)
        if lista:
            return {"url": lista, "ancho": OG_ANCHO, "alto": OG_ALTO}
    return {
        "url": url_base.rstrip("/") + "/" + _RUTA_IMAGEN_DEFECTO,
        "ancho": OG_DEFECTO_ANCHO, "alto": OG_DEFECTO_ALTO,
    }

def _resumir_para_vista_previa(texto, limite: int = 190) -> str:
    """Deja un texto listo para una etiqueta de vista previa.

    El epitafio lo escribe la familia a mano: puede traer saltos de línea y
    espacios de más (que en una tarjeta se ven como un renglón roto) y puede ser
    más largo de lo que muestra WhatsApp. Se colapsa el espaciado y, si hay que
    cortar, se corta en una palabra completa y no a la mitad.
    """
    limpio = " ".join(str(texto or "").split())
    if len(limpio) <= limite:
        return limpio
    recortado = limpio[:limite]
    if " " in recortado:
        recortado = recortado[:recortado.rfind(" ")]
    return recortado.rstrip(" ,;:.") + "…"


# ==========================================
# LO QUE RECIBEN LAS PÁGINAS
# ==========================================
# Todo entra a la plantilla con tojson. Ninguno lleva la llave, una huella ni el número interno.
def topes_de(plan: dict, de_antes: bool = False) -> dict:
    """Lo que cabe en un homenaje. La página no escribe ninguno de estos números por su cuenta."""
    topes = {"foto_mb": subidas.MB_FOTO, "nombre": CABEN_FAMILIA["nombre"], "fechas": CABEN_FAMILIA["fechas"],
             "frase": CABEN_FAMILIA["en_memoria_de"], "historia": CABEN_FAMILIA["biografia"],
             "recuerdo": LARGO_RECUERDO, "fotos": plan["fotos"], "portadas": plan["portadas"],
             "audio_mb": subidas.MB_AUDIO_FAMILIA}
    if de_antes:
        topes.update(historia=CABEN_DE_ANTES["biografia"], frase=CABEN_DE_ANTES["en_memoria_de"],
                     audio_mb=subidas.MB_AUDIO)
    return topes


def datos_ayuda(perfil=None) -> dict:
    """Los dos botones de WhatsApp. Con el nombre del homenaje, si la persona está en uno."""
    de_quien = f"del homenaje de {perfil.nombre}" if perfil is not None else "del homenaje de mi familia"
    con_que = f"con el homenaje de {perfil.nombre}" if perfil is not None else "con un homenaje"
    return {"general": notificaciones.enlace_whatsapp(f"Necesito ayuda {con_que}."),
            "clave": notificaciones.enlace_whatsapp(f"No recuerdo la clave {de_quien}. ¿Me pueden ayudar?")}


def datos_legados(request: Request, response, abrir: str = "") -> dict:
    """Para la portada. Con galletas de familia lee la base: se llama en otro hilo."""
    plan = planes.PLANES[planes.PLAN_INICIAL]
    return {
        "misHomenajes": mis_homenajes(request, response),
        "guiaVista": bool(request.cookies.get("guia_vista")),
        "abrir": abrir, "ayuda": datos_ayuda(), "creacionAbierta": CREAR_ABIERTO,
        "textoPrecio": planes.texto_precio(), "textoVencer": planes.texto_vencer(), "diasParaPagar": planes.DIAS_PARA_PAGAR,
        "topes": topes_de(plan), "funciones": planes.funciones_de(plan), "planes": planes.para_elegir(),
    }


def datos_familia(request: Request, response) -> dict:
    return {"misHomenajes": mis_homenajes(request, response), "ayuda": datos_ayuda()}


def datos_responsable() -> dict:
    """Quién responde por el sitio. No es la persona responsable de cada homenaje."""
    n = notificaciones.WA_CONTACTO
    return {
        "nombre": (os.getenv("RESPONSABLE_NOMBRE") or "").strip() or "Legados Angels",
        "contacto": (os.getenv("RESPONSABLE_CONTACTO") or "").strip() or f"WhatsApp +{n[:2]} {n[2:5]} {n[5:8]} {n[8:]}",
        "direccion": (os.getenv("RESPONSABLE_DIRECCION") or "").strip(),
        "whatsapp": notificaciones.enlace_whatsapp("Escribo por mis datos en un homenaje."),
    }


async def _pagina_con_galletas(request: Request, plantilla: str, nombre: str, armar, **mas):
    """Una página que reconoce el celular de la familia. `armar(request, response)` hace sus datos."""
    galletas = Response()          # la plantilla hace su propia respuesta: aquí se juntan las que hay que renovar
    datos = await run_in_threadpool(armar, request, galletas)
    pagina = templates.TemplateResponse(plantilla, {"request": request, nombre: datos, **mas})
    for encabezado, valor in galletas.headers.items():
        if encabezado in ("set-cookie", "cache-control"):
            pagina.headers.append(encabezado, valor)
    return pagina


async def _portada(request: Request, abrir: str):
    return await _pagina_con_galletas(request, "index.html", "legados", partial(datos_legados, abrir=abrir),
                                      whatsapp=notificaciones.WA_CONTACTO, sitio=base_publica(request))


@app.get("/", response_class=HTMLResponse)
async def inicio(request: Request):
    return await _portada(request, "")


@app.get("/crear", response_class=HTMLResponse)
async def pagina_crear(request: Request):
    """La misma portada, con el asistente abierto. Lo que venga en ?h= lo mira la página, no el servidor."""
    return await _portada(request, "crear")


@app.get("/familia", response_class=HTMLResponse)
async def pagina_familia(request: Request):
    return await _pagina_con_galletas(request, "familia.html", "familia", datos_familia)


@app.get("/privacidad", response_class=HTMLResponse)
def pagina_privacidad(request: Request):
    return templates.TemplateResponse("privacidad.html", {"request": request, "responsable": datos_responsable()})


# --- MODELOS DE DATOS ---
# El carácter nulo, y medio emoji: queda al recortar un texto en el celular.
_LA_BASE_NO_LO_RECIBE = re.compile("[\x00\ud800-\udfff]")
Numero = Annotated[int, Field(ge=-NUMERO_MAYOR, le=NUMERO_MAYOR)]


class Escrito(BaseModel):
    """Todo lo que alguien escribe. Se le quita lo que la base no recibe: por una sola letra de esas
    fallaba el recuerdo entero, y repetirlo fallaba igual."""

    @model_validator(mode="before")
    @classmethod
    def _solo_lo_que_se_guarda(cls, datos):
        if not isinstance(datos, dict):
            return datos
        return {k: _LA_BASE_NO_LO_RECIBE.sub("", v) if isinstance(v, str) else v for k, v in datos.items()}


class PerfilDatos(Escrito):
    identificador: str
    nombre: str
    fechas: str
    biografia: str
    en_memoria_de: str = ""
    esposa: str = ""
    hijos: str = ""
    cancion_favorita: str = ""
    juego_favorito: str = ""
    pin_familia: str = "0000"
    # Datos de gestión: los usa /crear_perfil/ (solo admin). editar_perfil/
    # comparte este modelo pero NO los copia, porque ahí entra la familia con
    # su PIN y no debe poder tocar el estado de pago ni las notas internas.
    contacto_nombre: str = ""
    contacto_telefono: str = ""
    contacto_email: str = ""
    estado_pago: str = "pendiente"
    notas_internas: str = ""

class GestionUpdate(Escrito):
    # Lo que no viene, no se toca: un panel abierto desde antes escondería uno ya pago o le bajaría el plan.
    contacto_nombre: Optional[str] = None
    contacto_telefono: Optional[str] = None
    contacto_email: Optional[str] = None
    estado_pago: Optional[str] = None
    plan: Optional[str] = None
    notas_internas: Optional[str] = None
    # Lo que el dueño tenía en pantalla. Si vienen y ya no es eso, no se guarda nada.
    estado_visto: Optional[str] = None
    plan_visto: Optional[str] = None

class RenovarDatos(Escrito):
    hasta: str = ""          # la fecha que el dueño ve en la ventana

class MensajeNuevo(Escrito):
    autor: str
    texto: str
    flor: bool = False           # con flor, el texto puede ir vacío
    una: str = ""                # señal del aparato contra el recuerdo doble cuando se pierde la respuesta

class UnaSenal(Escrito):
    una: str = ""

class MomentoNuevo(Escrito):
    anio: str = ""
    titulo: str = ""             # obligatorio: lo revisa _revisar_momento, con una frase que se entiende
    descripcion: str = ""

class PinRequest(Escrito):
    pin: str

class DatosIA(Escrito):
    identificador: str = ""      # sin él llega una página que quedó abierta desde antes
    datos_clave: str

class DatosHomenaje(Escrito):
    identificador: str = ""
    perfil_nombre: str
    parentezco_o_anecdota: str

class ComentarioNuevo(Escrito):
    texto: str

class AdminLogin(Escrito):
    password: str

class PinUpdate(Escrito):
    nuevo_pin: str

class TemaUpdate(Escrito):
    tema: str

class VelaRequest(Escrito):
    nombre: str = "Visitante Anónimo"
    mensaje: str = ""
    duracion_horas: int = 24

class MapaUpdate(Escrito):
    lat: str
    lng: str
    direccion: str = ""
    descripcion: str = ""
    privacidad: str = "publico"

class FamiliarRequest(Escrito):
    """Alguien del árbol. Al editar, lo que no se manda se queda como estaba."""
    nombre: str
    relacion: str                          # relativa a la persona homenajeada
    foto_url: str = ""
    memorial_id: str = ""
    orden: Numero = 0
    # Por dónde pasa el parentesco. None = no se sabe. Ver database.FamiliarArbol.
    padre_id: Optional[Numero] = None
    pareja_id: Optional[Numero] = None
    rama_id: Optional[Numero] = None
    otra_pareja: Optional[bool] = None
    vive: Optional[bool] = None
    nacimiento: str = ""
    fallecimiento: str = ""
    nota: str = ""
    # La familia confirmó que es otra persona con el mismo nombre y parentesco.
    es_otra: bool = False

class DeLaFamilia(Escrito):
    """Lo que mandan las páginas nuevas. Un campo que nadie conoce se rechaza: guardarlo a medias
    y contestar que quedó sería mentirle a la familia."""
    model_config = {"extra": "forbid"}

class HomenajeNuevo(DeLaFamilia):
    llave: str
    nombres: str
    apellidos: str = ""
    web: str = ""                          # una trampa: una persona no ve esa casilla

class HomenajeCambios(DeLaFamilia):
    """Solo cuenta lo que se mandó (model_fields_set). Vacío borra el texto."""
    nombres: str = ""
    apellidos: str = ""
    fechas: str = ""
    biografia: str = ""
    en_memoria_de: str = ""
    cancion_favorita: str = ""
    paso: str = ""
    contacto_nombre: str = ""
    contacto_telefono: str = ""
    plan: str = ""
    # Fechas para recordar: lo que se lee el día de la partida y el del cumpleaños, y si la sección se muestra.
    mensaje_aniversario: str = ""
    mensaje_cumpleanos: str = ""
    conmemoraciones: StrictBool = True

class ClaveNueva(DeLaFamilia):
    clave: str

class ResponsableDatos(DeLaFamilia):
    autorizo: StrictBool = False
    version: str = ""
    contacto_nombre: str = ""
    contacto_telefono: str = ""

class LlaveEscrita(DeLaFamilia):
    llave: str

class LlaveNueva(DeLaFamilia):
    llave: str = ""

class CualHomenaje(DeLaFamilia):
    identificador: str

class EsMio(DeLaFamilia):
    mio: StrictBool

class PinEscrito(DeLaFamilia):
    pin: str

class AvisoDeProblema(DeLaFamilia):
    motivo: str = ""
    texto: str = ""
    telefono: str = ""

class EstadoDesdeElPanel(DeLaFamilia):
    retirado: StrictBool

class ContactoConfirmado(DeLaFamilia):
    confirmado: StrictBool

class AvisoAtendido(DeLaFamilia):
    atendido: StrictBool

def get_db():
    db = database.SessionLocal()
    try: yield db
    finally: db.close()

def registrar_interaccion(perfil, db):
    """Suma una al día y guarda lo que venga pendiente. Lo que las visitas no ven no suma, pero sí se guarda."""
    if not creacion.a_la_vista(perfil):
        db.commit()
        return
    # El día se corta a la medianoche de Colombia, no a las 7 de la noche, que
    # es cuando cambia la fecha en UTC.
    hoy_str = ahora_colombia().strftime("%Y-%m-%d")
    if perfil.dia_interacciones != hoy_str:
        perfil.interacciones_hoy = 1
        perfil.dia_interacciones = hoy_str
    else:
        perfil.interacciones_hoy = (perfil.interacciones_hoy or 0) + 1
    db.commit()

# ==========================================
# 🔐 AUTENTICACIÓN ADMIN: LOGIN / LOGOUT
# ==========================================
@app.post("/api/admin/login")
def admin_login(datos: AdminLogin, request: Request):
    verificar_bloqueo(request, "admin_login")

    hash_input = hashlib.sha256(datos.password.encode()).hexdigest()
    if not hmac.compare_digest(hash_input, ADMIN_PASSWORD_HASH):
        registrar_fallo(request, "admin_login")
        raise HTTPException(status_code=401, detail="Contraseña incorrecta")

    limpiar_intentos(request, "admin_login")
    token = _firmar_cookie({"role": "admin"})
    response = JSONResponse(content={"mensaje": "Acceso concedido"})
    response.set_cookie(
        key="admin_session", value=token,
        httponly=True, samesite="lax",
        max_age=86400,
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true"
    )
    return response

@app.post("/api/admin/logout")
def admin_logout():
    response = JSONResponse(content={"mensaje": "Sesión cerrada"})
    response.delete_cookie(
        key="admin_session",
        httponly=True,
        samesite="lax",
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true"
    )
    return response

# --- RUTAS DE IA (ASYNC CON HTTPX) ---
# No todas las personas tuvieron pareja o hijos, y la IA tiende a ponérselos.
SOLO_LO_CONTADO = (
    " Usa únicamente lo que está en esos datos. No inventes ni des a entender pareja, hijos, nietos u otros"
    " familiares, ni fechas, lugares, oficios o hechos que no aparezcan ahí. Si no se mencionan pareja o hijos,"
    " no hables de ellos ni digas que no los tuvo."
)

TOPE_IA_DIA = max(0, _entero_env("TOPE_IA_DIA", 200))
TOPE_IA_HOMENAJE = max(0, _entero_env("TOPE_IA_HOMENAJE", 10))
SIN_MAS_AYUDA = "Por hoy no podemos ayudar a escribir más textos. Puedes escribirlo tú, o volver mañana."


def _permiso_para_la_ayuda(request: Request, identificador: str, textos: tuple, de_la_familia: bool) -> list:
    """Para quién se escribe, y los cupos que se apartaron: si después falla, se devuelven."""
    if not identificador.strip():
        raise _mal("Vuelve a abrir el homenaje e inténtalo otra vez.")
    comprobar_homenaje(request, identificador.strip())
    perfil = _su_homenaje(request)
    if de_la_familia:
        validar_pin_o_admin(request, perfil)
    for texto in textos:
        _revisar_largo(texto, 2000)
    cupos = [("ia", TOPE_IA_DIA)]
    if perfil.creado_por == "familia" and perfil.estado_pago not in ("pagado", "cortesia"):
        cupos.insert(0, (f"ia-h{perfil.id}", TOPE_IA_HOMENAJE))
    apartados = []
    for que, tope in cupos:
        if not creacion.apartar_cupo(que, tope):
            _devolver_cupos(apartados)
            raise HTTPException(status_code=503, detail=SIN_MAS_AYUDA)
        apartados.append(que)
    return apartados


def _devolver_cupos(apartados: list):
    for que in apartados:
        try:
            creacion.devolver_cupo(que)
        except Exception as e:
            print(f"No se devolvió el cupo de {que}: {type(e).__name__}", flush=True)


async def _pedir_texto(instruccion: str, apartados: list) -> str:
    listo = False
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            url_modelos = f"https://generativelanguage.googleapis.com/v1beta/models?key={API_KEY_GEMINI}"
            res_modelos = await client.get(url_modelos)
            if res_modelos.status_code != 200: raise HTTPException(status_code=500, detail="Error API Key")
            lista_modelos = res_modelos.json().get("models", [])
            modelo_elegido = next((m.get("name") for m in lista_modelos if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m.get("name", "").lower()), None)
            if not modelo_elegido: raise HTTPException(status_code=500, detail="Sin modelos")
            url_generar = f"https://generativelanguage.googleapis.com/v1beta/{modelo_elegido}:generateContent?key={API_KEY_GEMINI}"
            respuesta = await client.post(url_generar, headers={'Content-Type': 'application/json'}, json={"contents": [{"parts": [{"text": instruccion}]}]})
            if respuesta.status_code != 200: raise HTTPException(status_code=500, detail="Error de Google")
            texto = respuesta.json()['candidates'][0]['content']['parts'][0]['text']
            listo = True
            return texto
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error general de la IA")
    finally:
        if not listo:
            await run_in_threadpool(_devolver_cupos, apartados)


@app.post("/api/generar_biografia")
async def generar_biografia(datos: DatosIA, request: Request):
    rate_limit_check(request, "generar_ia", max_calls=5, window=60)
    apartados = await run_in_threadpool(_permiso_para_la_ayuda, request, datos.identificador, (datos.datos_clave,), True)
    instruccion = f"Actúa como un escritor profesional especializado en homenajes y obituarios. Redacta una biografía breve, respetuosa, poética y muy emotiva para un memorial digital basada en estos datos: '{datos.datos_clave}'. No uses lenguaje robótico ni frases cliché. Hazlo sonar humano, reconfortante y divide el texto en 2 o 3 párrafos cortos. No pongas título." + SOLO_LO_CONTADO
    return {"biografia": await _pedir_texto(instruccion, apartados)}

@app.post("/api/generar_homenaje")
async def generar_homenaje(datos: DatosHomenaje, request: Request):
    rate_limit_check(request, "generar_ia", max_calls=5, window=60)
    apartados = await run_in_threadpool(_permiso_para_la_ayuda, request, datos.identificador,
                                        (datos.perfil_nombre, datos.parentezco_o_anecdota), False)
    instruccion = f"Escribe o redacta un hermoso y breve mensaje de condolencia o recuerdo para la persona fallecida '{datos.perfil_nombre}'. Mi relación o anécdota con él/ella es la siguiente: '{datos.parentezco_o_anecdota}'. Quiero publicarlo en su libro de recuerdos (Guestbook). Que el mensaje sea corto (máximo 40 palabras), poético, profundamente empático y cálido, en primera persona hacia él o ella. Omite saludos o despedidas largas. Entrega sólo el texto final sin comillas ni aclaraciones." + SOLO_LO_CONTADO
    texto_generado = (await _pedir_texto(instruccion, apartados)).strip().replace('"', '')
    return {"homenaje": recortar_en_palabra(texto_generado, LARGO_RECUERDO)}

def _pin_acierta(request: Request, perfil, pin: str) -> bool:
    """Compara la clave escrita, con el freno de siempre. No deja la base tomada mientras tanto."""
    alcance = f"pin:{perfil.identificador}"
    verificar_bloqueo(request, alcance)
    acierto = verificar_pin_familiar(pin, perfil)
    verificar_bloqueo(request, alcance)     # ver _calcular_permiso
    if acierto:
        limpiar_intentos(request, alcance)
    else:
        registrar_fallo(request, alcance)
    return acierto


def _pin_firme(pin: str) -> bool:
    """¿Basta para reconocer un celular? Con uno que se adivina, el primero en llegar se quedaría con el memorial."""
    pin = creacion.igualar_clave(pin)
    return len(pin) >= 6 and not creacion.clave_facil(pin) and not pin_es_debil(pin)


@app.post("/api/verificar_pin/{identificador}")
def verificar_pin(identificador: str, req: PinRequest, request: Request, response: Response):
    perfil = _su_homenaje(request)
    if not _pin_acierta(request, perfil, req.pin):
        raise HTTPException(status_code=401, detail="PIN incorrecto")
    poner_pase(response, request, perfil, largo=False)
    return {"success": True, "puede_reconocer": (
        perfil.creado_por != "familia" and creacion.estado_de(perfil) == "publicado"
        and not perfil.llave_hash and _pin_firme(req.pin))}

ESTADOS_PAGO = ("pendiente", "pagado", "cortesia")

def _estado_pago_valido(valor: str) -> str:
    """Solo deja pasar los tres estados conocidos; cualquier otra cosa es 'pendiente'.

    Así el semáforo del panel nunca queda en un estado que no sabe pintar.
    """
    limpio = (valor or "").strip().lower()
    return limpio if limpio in ESTADOS_PAGO else "pendiente"

# La silueta con la que nace un memorial, y la que se ve si se queda sin foto.
FOTO_PERFIL_DEFECTO = "https://cdn.pixabay.com/photo/2015/10/05/22/37/blank-profile-picture-973460_1280.png"
PORTADA_DEFECTO = "https://images.unsplash.com/photo-1444065707204-12decac917e8?q=80&w=1200&auto=format&fit=crop"


def _foto_propia(perfil) -> str:
    """La que puso la familia, o vacío. La silueta de relleno no es de nadie."""
    return perfil.foto_perfil if perfil.foto_perfil and perfil.foto_perfil != FOTO_PERFIL_DEFECTO else ""


def _portadas_propias(perfil) -> list:
    return [url.strip() for url in (perfil.foto_portada or "").split(",") if url.strip() and url.strip() != PORTADA_DEFECTO]

# --- CRUD PROTEGIDO POR ADMIN ---
@app.post("/crear_perfil/")
def crear_perfil(perfil: PerfilDatos, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    # «h» y un número es la carpeta de fotos de un homenaje de familia: dos no pueden compartirla.
    if (not re.fullmatch(r"[a-z0-9]+([-_][a-z0-9]+)*", perfil.identificador)
            or re.fullmatch(r"h[0-9]+", perfil.identificador)):
        raise HTTPException(status_code=400, detail="Ese identificador no sirve. Usa letras y números, con una sola raya entre palabras y "
                                                    "sin raya al comienzo ni al final. La h seguida solo de números está reservada.")
    existente = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == perfil.identificador).first()
    if existente: raise HTTPException(status_code=400, detail="Ese identificador ya existe.")
    nuevo_difunto = database.PerfilDifunto(identificador=perfil.identificador, nombre=perfil.nombre, fechas=perfil.fechas, biografia=perfil.biografia, foto_perfil=FOTO_PERFIL_DEFECTO, foto_portada=PORTADA_DEFECTO, en_memoria_de=perfil.en_memoria_de, esposa=perfil.esposa, hijos=perfil.hijos, cancion_favorita=perfil.cancion_favorita, juego_favorito=perfil.juego_favorito,
        fecha_creacion=datetime.datetime.utcnow(),
        contacto_nombre=perfil.contacto_nombre.strip(), contacto_telefono=perfil.contacto_telefono.strip(),
        contacto_email=perfil.contacto_email.strip(), estado_pago=_estado_pago_valido(perfil.estado_pago),
        notas_internas=perfil.notas_internas.strip())
    # El PIN entra hasheado desde el primer día: nunca llega a existir en
    # claro dentro de la base de datos.
    pin_inicial = str(perfil.pin_familia or '').strip()
    if len(pin_inicial) < 4 or len(pin_inicial) > 20:
        raise HTTPException(status_code=400, detail="El PIN debe tener entre 4 y 20 caracteres.")
    asignar_pin(nuevo_difunto, pin_inicial)
    db.add(nuevo_difunto)
    db.commit()
    numero = nuevo_difunto.id
    db.close()
    try:
        creacion.codigo_de(numero)          # el de su placa; si falla, se le pone cuando alguien lo pida
    except Exception as e:
        print(f"El memorial quedó sin código por ahora: {type(e).__name__}", flush=True)
    return {"mensaje": f"Perfil creado."}

# --- CRUD PROTEGIDO POR PIN FAMILIAR (o Admin) ---
@app.put("/editar_perfil/{identificador}")
def editar_perfil(identificador: str, datos_nuevos: PerfilDatos, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    familia = perfil.creado_por == "familia"
    if familia and not _se_lee(datos_nuevos.nombre):
        raise _mal("Escribe al menos un nombre.")
    for campo in CABEN_FAMILIA:
        texto = getattr(datos_nuevos, campo)
        if familia:
            texto = creacion.texto_limpio(texto) if campo in ("nombre", "fechas") else _parrafos(texto)
        _revisar_largo(texto, CABEN_FAMILIA[campo] if familia else 40000)
        setattr(perfil, campo, texto)
    # esposa, hijos y juego_favorito YA NO SE ESCRIBEN (Fase 2).
    #
    # El formulario dejó de pedirlos, así que llegarían siempre vacíos por el
    # valor por defecto del modelo — y esta línea borraría el texto original
    # apenas la familia guardara cualquier otro cambio. Esas columnas son el
    # respaldo de lo que se mudó al Árbol Familiar: se leen, no se pisan.
    db.commit()
    return {"mensaje": "Perfil actualizado"}

# ==========================================
# LA FAMILIA CREA, LLENA Y PUBLICA
#
# Ninguna de estas rutas busca por la dirección: la guardia ya encontró el homenaje y dejó su
# número en la petición. Los cambios de estado son de creacion, cada uno en una sola orden.
# ==========================================
# Si algo sale mal, lo primero es CREAR_ABIERTO=no: nadie crea más y todo lo hecho sigue igual. Volver a la
# versión 15dc8ea deja a la vista de todos los borradores, los que la familia guardó, los retirados y los que
# no se han pagado, porque esa versión no mira el estado. Si toca volver, su ver_perfil tiene que contestar
# pagina_no_encontrada cuando la columna estado tenga algo distinto de «publicado» (los sin pagar se verían).
CREAR_ABIERTO = (os.getenv("CREAR_ABIERTO") or "si").strip().lower() == "si"
TOPE_CREAR_DIA = max(0, _entero_env("TOPE_CREAR_DIA", 100))
TOPE_CREAR_HORA = max(1, _entero_env("TOPE_CREAR_HORA", 20))
TOPE_GUARDAR_MINUTO = max(1, _entero_env("TOPE_GUARDAR_MINUTO", 40))
PASOS = ("nombre", "nacio", "fallecio", "foto", "mas-fotos", "frase", "historia", "clave", "responsable", "plan", "publicar", "")
# Letras que caben en cada texto. En los de antes hay historias largas que nadie va a recortar.
CABEN_FAMILIA = {"nombre": 120, "fechas": 60, "biografia": 8000, "en_memoria_de": 120, "cancion_favorita": 200}
CABEN_DE_ANTES = {"nombre": 120, "fechas": 60, "biografia": 40000, "en_memoria_de": 40000, "cancion_favorita": 40000}
CABE_MENSAJE_FECHA = 200        # lo que la familia escribe para el día de la partida y el del cumpleaños, en los dos tipos; con 300 el velo no cabía en 390x844
DE_LA_FAMILIA = [Depends(freno_familia)]


def _mal(texto: str):
    return HTTPException(status_code=400, detail=texto)


def _revisar_largo(texto: str, caben: int):
    if creacion.sobran(texto, caben):
        raise _mal(creacion.sobran(texto, caben))


def _parrafos(texto: str) -> str:
    """El texto con sus renglones, sin los caracteres que no se ven y que la base no recibe."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in texto if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs")).strip()


def _su_homenaje(request: Request, con_momentos: bool = False):
    """El homenaje que encontró la guardia, leído otra vez y ya suelto de la base.

    Se busca por su número, porque la dirección cambia al publicar. Suelto, porque lo que sigue
    revisa claves, que tarda, o llama a creacion, que abre su propia conexión."""
    P = database.PerfilDifunto
    with database.SessionLocal() as db:
        buscar = db.query(P).options(selectinload(P.momentos)) if con_momentos else db.query(P)
        perfil = buscar.filter(P.id == request.scope["homenaje"]["id"],
                               # Uno que se está borrando ya solo lo abre el dueño del sitio, y sin cambiarle nada.
                               (func.coalesce(P.estado, "") != "borrando") | (request.method == "GET")).first()
    if perfil is None:
        raise _no_esta()
    return perfil


def _con_codigo(perfil, db=None):
    """Con el código de su placa. Solo les puede faltar a los de antes, recién actualizado el sitio."""
    if not perfil.codigo_qr:
        numero = perfil.id
        if db is not None:
            db.commit()       # suelta su conexión: el código usa otra, y dos por visita agotan las que hay
        set_committed_value(perfil, "codigo_qr", creacion.codigo_de(numero))
    return perfil


def _tiene_clave(perfil) -> bool:
    return bool(perfil.pin_familia) or (perfil.pin_hash or "").strip() not in ("", SIN_CLAVE)


def _direccion_del_codigo(perfil, base: str) -> str:
    """Vacía mientras no se haya entregado: el código para la placa llega con el pago."""
    return creacion.direccion_qr(perfil.codigo_qr or "", base) if planes.entrega_codigo(perfil) else ""


def _lo_del_homenaje(request: Request, perfil, quien: str, fotos: int) -> dict:
    """Lo que dicen igual la página y la respuesta de los formularios: estado, enlaces, plan y pago."""
    estado, familia, plan = creacion.estado_de(perfil), perfil.creado_por == "familia", planes.plan_de(perfil)
    funciones, base, borrador = planes.funciones_de(plan), base_publica(request), estado == "borrador"
    return {
        "identificador": perfil.identificador,
        "enlace_visitas": "" if borrador else f"{base}/perfil/{perfil.identificador}",
        "direccion_qr": "" if borrador else _direccion_del_codigo(perfil, base),
        "estado": estado, "creado_por": "familia" if familia else "admin", "permiso": quien,
        "tiene_clave": _tiene_clave(perfil),
        "se_borra_el": _se_borra_el(perfil), "quitado_el": _dia(perfil.quitado_en),
        "plan": (perfil.plan or planes.PLAN_INICIAL) if familia else "", "plan_escogido": familia and bool(perfil.plan),
        "funciones": funciones,
        "fotos_que_caben": None if plan["fotos"] is None else max(0, plan["fotos"] - fotos),
        "portadas_que_caben": plan["portadas"],
        "audio_cabe": funciones["audio"] and estado != "retirado",
        "a_la_vista": creacion.a_la_vista(perfil),
        "pago": planes.datos_pago(perfil) if familia and quien in ("llave", "dueno") else None,
    }


def datos_homenaje(request: Request, perfil, db) -> dict:
    """Lo que ve quien puede cambiarlo. Nunca la llave, ni una huella, ni el número interno.

    `db` solo se usa para la galería: el homenaje puede venir suelto."""
    quien, Foto = permiso(request, perfil), database.FotoGaleria
    fotos = db.query(Foto.id, Foto.url_foto).filter(Foto.perfil_id == perfil.id).order_by(Foto.id.desc()).all()
    nombres, apellidos = creacion.partir_nombre(perfil.nombre, perfil.nombre_corto)
    datos = {
        **_lo_del_homenaje(request, perfil, quien, len(fotos)), "url": f"/perfil/{perfil.identificador}",
        "nombre": perfil.nombre or "", "nombres": nombres, "apellidos": apellidos,
        "fechas": perfil.fechas or "", "biografia": perfil.biografia or "",
        "en_memoria_de": perfil.en_memoria_de or "", "cancion_favorita": perfil.cancion_favorita or "",
        "paso": perfil.paso or "",
        "mensaje_aniversario": perfil.mensaje_aniversario or "", "mensaje_cumpleanos": perfil.mensaje_cumpleanos or "",
        "conmemoraciones": _conmemora_activa(perfil),
        "foto_perfil": _foto_propia(perfil), "portadas": _portadas_propias(perfil),
        "galeria": [{"id": foto.id, "url": foto.url_foto} for foto in fotos],
        "audio_voz": perfil.audio_voz or "", "autorizacion": None,
    }
    if perfil.creado_por == "familia" and quien in ("llave", "dueno"):
        borrador = datos["estado"] == "borrador"
        datos["contacto_nombre"] = perfil.contacto_nombre or ""
        datos["contacto_telefono"] = perfil.contacto_telefono or ""
        datos["autorizacion"] = {
            "version": creacion.VERSION_AUTORIZACION,
            "texto": creacion.AUTORIZACIONES[creacion.VERSION_AUTORIZACION],
            "aceptada_el": None if borrador else _dia(perfil.autorizacion_en),
            "aceptada_por": "" if borrador else (perfil.autorizacion_por or "").rpartition(",")[0].strip(),
        }
    return datos


def datos_pagina(request: Request, perfil, db) -> dict:
    """Lo mismo, para quien abre la página: a un visitante no se le dice nada del plan ni del pago."""
    try:
        _con_codigo(perfil, db)
    except Exception as e:                # sin código la página sale igual, sin la dirección del QR
        print(f"No se pudo poner el código de un homenaje: {type(e).__name__}", flush=True)
    quien = _quien_mira(request, perfil)
    datos = _lo_del_homenaje(request, perfil, quien, len(perfil.fotos_galeria))   # la página ya las trajo
    if not quien:
        datos.update(se_borra_el=None, quitado_el=None, plan="", plan_escogido=False)
    pago = datos["pago"]
    # Mientras no se haya pagado se puede escoger; con el básico pagado, se ofrece pasar al otro.
    ofrece = quien == "llave" and pago is not None and (pago["estado"] == "pendiente" or pago["subir"] is not None)
    return {**datos, "planes": planes.para_elegir(perfil) if ofrece else [], "textoPrecio": planes.texto_precio(perfil) if ofrece else "",
            "textoVencer": planes.texto_vencer(perfil) if ofrece else "", "diasParaPagar": planes.DIAS_PARA_PAGAR if ofrece else None,
            "ayuda": datos_ayuda(perfil), "topes": topes_de(planes.plan_de(perfil), perfil.creado_por != "familia")}


@app.post("/api/homenajes", dependencies=DE_LA_FAMILIA)
def crear_homenaje(datos: HomenajeNuevo, request: Request, response: Response):
    if datos.web.strip() or not creacion.llave_valida(datos.llave):
        raise _mal(NO_SE_LEYO)
    # Antes de cualquier tope: reintentar por mala señal nunca puede cerrar la puerta.
    numero, nuevo = creacion.buscar_por_llave(datos.llave), False
    if numero is None:
        numero, nuevo = _empezar_homenaje(request, datos)
    P = database.PerfilDifunto
    with database.engine.connect() as conn:
        fila = conn.execute(select(P.identificador, P.estado, P.nombre).where(P.id == numero)).first()
    if fila is None:
        raise _no_esta()
    poner_llave(response, request, numero, datos.llave)
    response.status_code = 201 if nuevo else 200
    return {"identificador": fila.identificador, "estado": creacion.estado_de(fila), "nombre": fila.nombre or ""}


def _empezar_homenaje(request: Request, datos: HomenajeNuevo) -> tuple:
    """(número, si es nuevo). Ninguno de los topes dice cuánto esperar: no es cosa de segundos."""
    if not CREAR_ABIERTO:
        raise HTTPException(status_code=503, detail="En este momento no estamos recibiendo homenajes nuevos.")
    nombre = creacion.armar_nombre(datos.nombres, datos.apellidos)
    if not _se_lee(creacion.texto_limpio(datos.nombres)):
        raise _mal("Escribe al menos un nombre para poder empezar.")
    _revisar_largo(nombre, CABEN_FAMILIA["nombre"])
    van_hoy = creacion.cuanto_va("crear")
    clave, ahora = f"{_conexion_amplia(request)}:crear", time.time()
    # La marca se pone antes de crear y se quita si no nació ninguno: con dos a la vez en el
    # último lugar, contar después dejaba pasar a los dos.
    recientes = _rate_store[clave] = [t for t in _rate_store[clave] if ahora - t < 3600]
    if len(recientes) >= TOPE_CREAR_HORA:
        raise HTTPException(status_code=429, detail="Desde esta conexión se han empezado muchos homenajes. "
                                                    "Lo que escribiste queda en este aparato. Inténtalo en una hora.")
    if van_hoy >= TOPE_CREAR_DIA:
        raise HTTPException(status_code=503, detail="Hoy no podemos empezar más homenajes. Lo que escribiste "
                                                    "queda en este aparato: mañana sigues donde ibas.")
    recientes.append(ahora)
    nuevo = False
    try:
        numero, nuevo = creacion.crear_borrador(datos.llave, datos.nombres, datos.apellidos)
    except ValueError as error:
        raise _mal(str(error))
    finally:
        # En la lista como esté ahora: otra petición de esta conexión pudo cambiarla por una nueva.
        if not nuevo and ahora in _rate_store[clave]:
            _rate_store[clave].remove(ahora)
    return numero, nuevo


@app.get("/api/homenajes/{identificador}", dependencies=DE_LA_FAMILIA)
def leer_homenaje(request: Request, response: Response):
    perfil = _con_codigo(_su_homenaje(request))
    if not permiso(request, perfil):
        raise HTTPException(status_code=403, detail=SIN_PERMISO)
    _renovar_galletas(response, request, perfil)
    with database.SessionLocal() as db:
        return datos_homenaje(request, perfil, db)


def _textos_nuevos(perfil, datos: HomenajeCambios, vino: set) -> dict:
    """Las columnas que cambian, con lo que se escribió ya limpio y medido."""
    caben, valores = CABEN_FAMILIA if perfil.creado_por == "familia" else CABEN_DE_ANTES, {}
    if vino & {"nombres", "apellidos"}:
        # Si llegó solo una mitad, la otra sale de lo guardado.
        nombres, apellidos = creacion.partir_nombre(perfil.nombre, perfil.nombre_corto)
        nombres = datos.nombres if "nombres" in vino else nombres
        apellidos = datos.apellidos if "apellidos" in vino else apellidos
        if not _se_lee(creacion.texto_limpio(nombres)):
            raise _mal("Escribe al menos un nombre.")
        valores["nombre"] = creacion.armar_nombre(nombres, apellidos)
        valores["nombre_corto"] = creacion.armar_nombre(nombres, "")
    if "fechas" in vino:
        valores["fechas"] = creacion.texto_limpio(datos.fechas)
    for campo in ("biografia", "en_memoria_de", "cancion_favorita"):
        if campo in vino:
            valores[campo] = _parrafos(getattr(datos, campo))
    for campo in ("mensaje_aniversario", "mensaje_cumpleanos"):
        if campo in vino:
            valores[campo] = creacion.texto_limpio(getattr(datos, campo))
            _revisar_largo(valores[campo], CABE_MENSAJE_FECHA)
    for campo in caben:
        _revisar_largo(valores.get(campo, ""), caben[campo])
    return valores


@app.patch("/api/homenajes/{identificador}", dependencies=DE_LA_FAMILIA)
def cambiar_homenaje(datos: HomenajeCambios, request: Request):
    """Guarda solo lo que llegó. Así dos celulares pueden llenar cosas distintas sin pisarse."""
    perfil, vino = _su_homenaje(request), datos.model_fields_set
    validar_pin_o_admin(request, perfil)
    _freno(f"guardar:{perfil.id}", TOPE_GUARDAR_MINUTO)
    contacto, familia = vino & {"contacto_nombre", "contacto_telefono"}, perfil.creado_por == "familia"
    if not familia and (contacto or vino & {"paso", "plan"}):
        raise _mal(NO_SE_LEYO)
    if contacto or "plan" in vino:
        exigir_llave(request, perfil)
    valores = _textos_nuevos(perfil, datos, vino)
    if "paso" in vino:
        if datos.paso not in PASOS:
            raise _mal(NO_SE_LEYO)
        valores["paso"] = datos.paso
    if "conmemoraciones" in vino:
        valores["conmemoraciones"] = 1 if datos.conmemoraciones else 0
    if "plan" in vino and (datos.plan not in planes.PLANES or not planes.para_elegir()):
        raise _mal(NO_SE_LEYO)
    for campo, caben in (("contacto_nombre", 120), ("contacto_telefono", 30)):
        if campo in contacto:
            valores[campo] = creacion.texto_limpio(getattr(datos, campo))
            _revisar_largo(valores[campo], caben)

    P = database.PerfilDifunto
    donde = [P.id == perfil.id, func.coalesce(P.estado, "") != "borrando"]
    if contacto:
        # Dentro de la orden: publicar puede llegar en medio, y ahí ya hay alguien que aceptó.
        donde.append(P.estado == "borrador")
    with database.engine.begin() as conn:
        if valores and not conn.execute(update(P).where(*donde).values(**valores)).rowcount:
            estado = conn.execute(select(P.estado).where(P.id == perfil.id)).scalar_one_or_none()
            if not contacto or estado in (None, "borrando"):
                raise _no_esta()
            raise creacion.Choque("Para cambiar a la persona responsable hay que marcar otra vez la casilla.")
        if "plan" in vino:
            creacion.cambiar_plan(conn, perfil.id, datos.plan)     # si no cabe, se deshace todo
    return {"guardado": True}


@app.put("/api/homenajes/{identificador}/clave", dependencies=DE_LA_FAMILIA)
def poner_clave(datos: ClaveNueva, request: Request):
    perfil = _su_homenaje(request, con_momentos=True)
    exigir_llave(request, perfil)
    try:
        clave = creacion.revisar_clave(datos.clave, perfil)
    except ValueError as error:
        raise _mal(str(error))
    # En los de antes el PIN se compara tal como se escribe: igualarlo aquí lo dejaría sin abrir.
    nuevo = database.PerfilDifunto(creado_por=perfil.creado_por)
    asignar_pin(nuevo, clave if perfil.creado_por == "familia" else datos.clave.strip())
    P = database.PerfilDifunto
    with database.engine.begin() as conn:
        hubo = conn.execute(update(P).where(P.id == perfil.id, func.coalesce(P.estado, "") != "borrando").values(
            pin_hash=nuevo.pin_hash, pin_debil=nuevo.pin_debil, pin_familia="")).rowcount
    if not hubo:
        raise _no_esta()
    return {"tiene_clave": True}


def _revisar_autorizacion(datos: ResponsableDatos) -> tuple:
    """El nombre y el teléfono de quien responde, ya limpios, si además marcó la frase."""
    try:
        nombre, telefono = creacion.revisar_responsable(datos.contacto_nombre, datos.contacto_telefono)
    except ValueError as error:
        raise _mal(str(error))
    if not datos.autorizo:
        raise _mal("Falta marcar la frase de arriba.")
    if datos.version not in creacion.AUTORIZACIONES:
        raise _mal(NO_SE_LEYO)
    return nombre, telefono


def _avisar_que_se_publico(perfil, telefono: str):
    """Al dueño: el pago llega por WhatsApp con ese código, y así sabe cuál homenaje es."""
    plan, limite = planes.plan_de(perfil), planes.pagar_hasta(perfil)
    renglones = [
        f"{perfil.nombre}", f"{notificaciones.URL_BASE}/perfil/{perfil.identificador}",
        f"Código: {perfil.codigo_qr}", f"Plan: {plan['nombre']}" + (f", {planes.precio_dicho(perfil)}" if plan["precio"] else ""),
    ]
    if limite:
        renglones.append(f"Último día para pagar: {limite.strftime('%d/%m/%Y')}")
    renglones.append(f"Responsable: {perfil.contacto_nombre}, {telefono}")
    notificaciones.avisar_dueno(f"Homenaje nuevo: {perfil.nombre}", "\n".join(renglones))


@app.post("/api/homenajes/{identificador}/publicar", dependencies=DE_LA_FAMILIA)
def publicar_homenaje(datos: ResponsableDatos, request: Request):
    perfil = _su_homenaje(request)
    exigir_llave(request, perfil)
    if perfil.creado_por != "familia":
        raise creacion.Choque(creacion.CAMBIO_HACE_UN_MOMENTO)
    if perfil.publicado_en is None:
        nombre, telefono = _revisar_autorizacion(datos)
        if not _tiene_clave(perfil):
            raise _mal("Falta la clave de la familia.")
        ahora = datetime.datetime.utcnow()
        creacion.cambiar_estado("publicar", perfil.id, ahora=ahora, nombre=nombre, telefono=telefono, version=datos.version)
        perfil = _con_codigo(_su_homenaje(request))
        if perfil.publicado_en == ahora:       # con dos toques a la vez, avisa solo el que publicó
            _avisar_que_se_publico(perfil, telefono)
    perfil = _con_codigo(perfil)
    url, base = f"/perfil/{perfil.identificador}", notificaciones.base_publica(request)
    return {"identificador": perfil.identificador, "url": url, "estado": creacion.estado_de(perfil),
            "enlace_visitas": base + url, "direccion_qr": _direccion_del_codigo(perfil, base),
            "plan": perfil.plan or planes.PLAN_INICIAL, "pago": planes.datos_pago(perfil)}


@app.put("/api/homenajes/{identificador}/responsable", dependencies=DE_LA_FAMILIA)
def cambiar_responsable(datos: ResponsableDatos, request: Request):
    perfil = _su_homenaje(request)
    exigir_llave(request, perfil)
    _freno(f"guardar:{perfil.id}", TOPE_GUARDAR_MINUTO)
    if perfil.creado_por != "familia" or perfil.publicado_en is None:
        raise creacion.Choque(creacion.CAMBIO_HACE_UN_MOMENTO)
    nombre, telefono = _revisar_autorizacion(datos)
    return creacion.cambiar_responsable(perfil.id, nombre, telefono, datos.version)


def _cambiar_su_estado(request: Request, orden: str) -> dict:
    perfil = _su_homenaje(request)
    exigir_llave(request, perfil)
    if perfil.creado_por != "familia":
        raise creacion.Choque("Para ocultar este homenaje, escríbenos.")
    creacion.cambiar_estado(orden, perfil.id)
    if orden == "borrar_borrador":
        return {"borrado": True}
    perfil = _su_homenaje(request)
    return {"estado": creacion.estado_de(perfil), "se_borra_el": _se_borra_el(perfil),
            "quitado_el": _dia(perfil.quitado_en), "a_la_vista": creacion.a_la_vista(perfil)}


@app.post("/api/homenajes/{identificador}/guardar", dependencies=DE_LA_FAMILIA)
def guardar_homenaje(request: Request):
    return _cambiar_su_estado(request, "guardar")


@app.post("/api/homenajes/{identificador}/mostrar", dependencies=DE_LA_FAMILIA)
def mostrar_homenaje(request: Request):
    return _cambiar_su_estado(request, "mostrar")


@app.post("/api/homenajes/{identificador}/quitar", dependencies=DE_LA_FAMILIA)
def quitar_homenaje(request: Request):
    return _cambiar_su_estado(request, "quitar")


@app.post("/api/homenajes/{identificador}/deshacer", dependencies=DE_LA_FAMILIA)
def deshacer_quitado(request: Request):
    return _cambiar_su_estado(request, "deshacer")


@app.delete("/api/homenajes/{identificador}", dependencies=DE_LA_FAMILIA)
def borrar_homenaje(request: Request, response: Response):
    """Solo un borrador. Las filas y los archivos los quita la limpieza, que se despierta enseguida."""
    listo = _cambiar_su_estado(request, "borrar_borrador")
    apagar_galletas(response, request.scope["homenaje"]["id"])
    return listo


def _enlace_privado(request: Request, llave: str) -> dict:
    # Después del numeral: el navegador no lo manda y no queda escrito en ningún registro.
    return {"enlace": f"{notificaciones.base_publica(request)}/familia#{llave}"}


@app.get("/api/homenajes/{identificador}/enlace", dependencies=DE_LA_FAMILIA)
def ver_enlace(request: Request):
    perfil = _su_homenaje(request)
    exigir_llave(request, perfil)
    return _enlace_privado(request, request.cookies[f"familia_{perfil.id}"])


@app.post("/api/homenajes/{identificador}/enlace", dependencies=DE_LA_FAMILIA)
def cambiar_enlace(request: Request, response: Response, datos: Optional[LlaveNueva] = None):
    perfil = _su_homenaje(request)
    exigir_llave(request, perfil)
    try:
        llave = creacion.enlace_nuevo(perfil.id, datos.llave if datos else "")
    except ValueError as error:
        raise _mal(str(error))
    poner_llave(response, request, perfil.id, llave)
    return _enlace_privado(request, llave)


# --- LO QUE LA FAMILIA PUEDE QUITAR DE SU PÁGINA ---
def _quitar_suyo(request: Request, que):
    """Con el mismo permiso con que se borra un mensaje. `que` recibe la base y el homenaje, tomado hasta el commit."""
    perfil = _su_homenaje(request)
    validar_pin_o_admin(request, perfil)
    with database.SessionLocal() as db:
        lo_que_habia = que(db, subidas.tomar_homenaje(db, request.scope["homenaje"]))
        db.commit()
    return perfil, lo_que_habia


@app.delete("/api/homenajes/{identificador}/velas/{vela_id}", dependencies=DE_LA_FAMILIA)
def quitar_vela(vela_id: int, request: Request):
    def quitar(db, perfil):
        vela = db.query(database.VelaEncendida).filter(
            database.VelaEncendida.id == vela_id, database.VelaEncendida.perfil_id == perfil.id).first()
        # Las anónimas son un número que suma, no una tarjeta que se vea: para la página no están.
        if vela is None or vela.duracion_horas == 0:
            raise _no_esta()
        db.delete(vela)
        if (perfil.velas or 0) > 0:
            perfil.velas -= 1
    _quitar_suyo(request, quitar)
    return {"mensaje": "Listo. Esa vela ya no aparece."}


@app.delete("/api/homenajes/{identificador}/comentarios/{comentario_id}", dependencies=DE_LA_FAMILIA)
def quitar_comentario(comentario_id: int, request: Request):
    def quitar(db, perfil):
        Comentario, Foto = database.ComentarioFoto, database.FotoGaleria
        comentario = db.query(Comentario).join(Foto, Foto.id == Comentario.foto_id).filter(
            Comentario.id == comentario_id, Foto.perfil_id == perfil.id).first()
        if comentario is None:
            raise _no_esta()
        db.delete(comentario)
    _quitar_suyo(request, quitar)
    return {"mensaje": "Listo. Ese comentario ya no aparece."}


@app.delete("/api/homenajes/{identificador}/voz", dependencies=DE_LA_FAMILIA)
def quitar_voz(request: Request):
    def quitar(db, perfil):
        habia, perfil.audio_voz = perfil.audio_voz, ""
        return habia
    perfil, voz = _quitar_suyo(request, quitar)
    if voz:
        # Después de la base: si la nube falla, sobra un archivo y no falta una voz.
        subidas.borrar_si_nadie_la_usa(voz, subidas.carpeta_de(perfil))
    return {"mensaje": "Listo. Su voz ya no aparece."}


@app.delete("/api/homenajes/{identificador}/lugar", dependencies=DE_LA_FAMILIA)
def quitar_el_lugar(request: Request):
    def quitar(db, perfil):
        perfil.mapa_lat = perfil.mapa_lng = perfil.mapa_direccion = perfil.mapa_descripcion = ""
        perfil.mapa_privacidad = "publico"
    _quitar_suyo(request, quitar)
    return {"mensaje": "Listo. El lugar ya no aparece."}


# --- ENTRAR DESDE OTRO APARATO ---
TOPE_ENLACES_MALOS = 20
ENLACE_QUE_NO_SIRVE = "Este enlace ya no sirve. Puede que la familia haya hecho uno nuevo."


def _homenaje_del_enlace(request: Request, llave: str):
    """El homenaje que abre un enlace privado. Después de 20 malos en 15 minutos no contesta más:
    128 bits no se adivinan, pero nadie tiene por qué quedarse probando."""
    _olvidar_lo_viejo()
    clave, ahora = _clave_intentos(request, "enlace"), time.time()
    fallos = _intentos_fallidos[clave] = [t for t in _intentos_fallidos[clave] if ahora - t < VENTANA_BLOQUEO]
    if len(fallos) >= TOPE_ENLACES_MALOS:
        raise HTTPException(status_code=429, detail="Fueron muchos intentos. Espera 15 minutos y prueba otra vez.")
    numero, perfil = creacion.buscar_por_llave(llave), None
    if numero is not None:
        with database.SessionLocal() as db:
            perfil = db.get(database.PerfilDifunto, numero)
    if perfil is None or creacion.estado_de(perfil) == "borrando":
        _intentos_fallidos[clave].append(ahora)      # en la de ahora: con varios a la vez, la de arriba ya no es la misma
        raise HTTPException(status_code=404, detail=ENLACE_QUE_NO_SIRVE)
    return perfil


@app.post("/api/familia/mirar", dependencies=DE_LA_FAMILIA)
def mirar_enlace(datos: LlaveEscrita, request: Request):
    """De quién es, sin entrar ni dejar nada en el aparato."""
    perfil = _homenaje_del_enlace(request, datos.llave)
    # Con el pago vencido la dirección no le abriría a quien solo quiere verlo.
    return {"nombre": perfil.nombre or "", "estado": creacion.estado_de(perfil),
            "url": f"/perfil/{perfil.identificador}" if creacion.a_la_vista(perfil) else ""}


@app.post("/api/familia/entrar", dependencies=DE_LA_FAMILIA)
def entrar_con_enlace(datos: LlaveEscrita, request: Request, response: Response):
    perfil = _homenaje_del_enlace(request, datos.llave)
    poner_llave(response, request, perfil.id, datos.llave)
    estado, url = creacion.estado_de(perfil), f"/perfil/{perfil.identificador}"
    if estado == "borrador":
        url = f"/crear?h={perfil.identificador}#paso-{perfil.paso or 'nacio'}"
    return {"identificador": perfil.identificador, "nombre": perfil.nombre or "", "estado": estado, "url": url}


@app.post("/api/familia/salir", dependencies=DE_LA_FAMILIA)
def salir_del_homenaje(datos: CualHomenaje, request: Request, response: Response):
    """Contesta igual exista o no: si no, serviría para averiguar direcciones."""
    P, cual = database.PerfilDifunto, datos.identificador.strip()
    if _se_puede_buscar(cual):
        with database.engine.connect() as conn:
            numeros = conn.execute(select(P.id).where((P.identificador == cual) | (P.identificador_anterior == cual))).scalars().all()
        for numero in numeros:
            # Solo las que este aparato trae: apagar otra contaría que esa dirección existe.
            for galleta in (f"familia_{numero}", f"pase_{numero}"):
                if galleta in request.cookies:
                    response.delete_cookie(galleta, path="/")
    return {"cerrado": True}


@app.post(RUTA_RECORDAR, dependencies=DE_LA_FAMILIA)
def recordar_aparato(datos: EsMio, request: Request, response: Response):
    perfil = _su_homenaje(request)
    if not _pase_vigente(request, perfil):
        raise HTTPException(status_code=403, detail=SIN_PERMISO)
    poner_pase(response, request, perfil, largo=datos.mio)
    return {"mio": datos.mio}


@app.post("/api/familia/reconocer/{identificador}", dependencies=DE_LA_FAMILIA)
def reconocer_celular(datos: PinEscrito, request: Request, response: Response):
    """El primer celular de un memorial de antes. El pase no basta: hay que saberse la clave ahora."""
    perfil = _su_homenaje(request)
    if not _pin_acierta(request, perfil, datos.pin):
        raise HTTPException(status_code=401, detail="Esa clave no es.")
    if perfil.creado_por != "familia" and not perfil.llave_hash and not _pin_firme(datos.pin):
        raise creacion.Choque("Escríbenos y te damos el enlace.")
    poner_llave(response, request, perfil.id, creacion.reconocer(perfil.id))
    return {"reconocido": True}


# --- SUBIDAS A CLOUDINARY (PROTEGIDAS POR PIN) ---
AQUI_VAN_FOTOS = "Aquí van fotos. Escoge una foto, por favor."


def _quien_sube(request: Request, identificador: str, funcion: str = "") -> dict:
    """Comprueba el permiso y anota lo que hace falta para subir. En otro hilo.

    Cierra la base al terminar: nada de lo que sigue la tiene abierta mientras espera turno."""
    with database.SessionLocal() as db:
        perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
        if not perfil: raise HTTPException(status_code=404, detail=subidas.NO_ESTA)
        validar_pin_o_admin(request, perfil)
        if funcion:
            exigir_funcion(request, perfil, funcion)
        familia, plan = (perfil.creado_por or "admin") == "familia", planes.plan_de(perfil)
        return {
            "id": perfil.id, "familia": familia, "pagado": perfil.estado_pago in ("pagado", "cortesia"),
            "carpeta": subidas.carpeta_de(perfil).rstrip("/"),
            "plan": plan, "lleno": _no_cabe_otra(db, perfil),
        }


def _no_cabe_otra(db, perfil) -> str:
    """El texto de lleno, o vacío si todavía cabe. Los memoriales de antes no tienen tope."""
    caben = planes.plan_de(perfil)["fotos"]
    tiene = db.query(database.FotoGaleria).filter(database.FotoGaleria.perfil_id == perfil.id).count()
    if caben is None or tiene < caben:
        return ""
    if tiene > caben:         # lo bajaron de plan: borrar una no abre lugar
        return f"Tienes {tiene} fotos y en este plan caben {caben}. No se borra ninguna, pero no se pueden agregar más."
    return f"Este homenaje ya tiene las {caben} fotos que caben. Puedes borrar una para poner otra."


def _portadas_de_mas(cuantas: int, caben: int):
    if cuantas > caben:
        dice = "Cabe 1 foto." if caben == 1 else f"Caben {caben}."
        raise HTTPException(status_code=400, detail=f"{dice} Quita {cuantas - caben} para seguir.")


@app.post("/cambiar_foto_perfil/{identificador}")
async def cambiar_foto_perfil(identificador: str, request: Request, archivo: UploadFile = File(...)):
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _freno_de_fotos(request, 1)
    if quien["familia"] and await subidas.es_video(archivo):
        raise HTTPException(status_code=400, detail=AQUI_VAN_FOTOS)
    carpeta = quien["carpeta"] + "/perfiles"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=not quien["familia"], hasta=hasta)

            def anotar(db, perfil):
                vieja, perfil.foto_perfil = perfil.foto_perfil, guardada["url"]
                return {"mensaje": "Medio de perfil actualizado", "url": guardada["url"]}, [vieja]

            return await subidas.asentar(quien, [guardada], anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la foto de perfil: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


@app.post("/cambiar_foto_portada/{identificador}")
async def cambiar_foto_portada(identificador: str, request: Request, archivos: List[UploadFile] = File(...)):
    """Reemplaza todas las portadas. Todas o ninguna: si una falla, quedan las que estaban."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _portadas_de_mas(len(archivos), quien["plan"]["portadas"])
    _freno_de_fotos(request, len(archivos))
    deja_video = "video_portada" in quien["plan"]["funciones"]
    if not deja_video:
        for archivo in archivos:
            if await subidas.es_video(archivo):
                raise HTTPException(status_code=400, detail=AQUI_VAN_FOTOS)
    carpeta, guardadas = quien["carpeta"] + "/portadas", []
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            try:
                for n, archivo in enumerate(archivos):
                    guardada = await subidas.guardar_foto(
                        archivo, carpeta, quien, deja_video=deja_video, hasta=None if n else hasta)
                    if guardada["public_id"] in [g["public_id"] for g in guardadas]:
                        await subidas.deshacer(quien, guardada)     # la misma, dos veces en este envío
                    else:
                        guardadas.append(guardada)
            except Exception:
                for guardada in guardadas:
                    await subidas.deshacer(quien, guardada)
                raise

            def anotar(db, perfil):
                urls = [g["url"] for g in guardadas]
                _portadas_de_mas(len(urls), planes.plan_de(perfil)["portadas"])
                viejas = (perfil.foto_portada or "").split(",")
                # Un video que este plan no muestra no se cambia por lo nuevo: vuelve a verse si vuelven al plan que lo trae.
                escondidas = [] if planes.puede(perfil, "video_portada") else [u for u in viejas if "/video/upload/" in u]
                perfil.foto_portada = ",".join(urls + escondidas)
                return {"mensaje": "Portadas actualizadas", "urls": urls}, viejas

            return await subidas.asentar(quien, guardadas, anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en las portadas: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


@app.post("/subir_fotos/{identificador}")
async def subir_fotos(identificador: str, request: Request, archivos: List[UploadFile] = File(...)):
    """Agrega a la galería. Lo que alcanzó a guardarse se queda, aunque falle otra."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    carpeta = quien["carpeta"] + "/galeria"
    if quien["lleno"]:
        # La que ya está guardada y se repite por mala señal no necesita lugar.
        for archivo in archivos:
            if not await subidas.repetida(archivo, carpeta, quien):
                raise HTTPException(status_code=400, detail=quien["lleno"])
    _freno_de_fotos(request, len(archivos))
    fotos, fallaron, fallo = [], 0, None

    def anotar(guardada):
        def en_la_galeria(db, perfil):
            Foto = database.FotoGaleria
            foto = next((f for f in db.query(Foto).filter(Foto.perfil_id == perfil.id)
                         if subidas.es_el_mismo(f.url_foto, guardada["public_id"])), None)
            if foto is None:
                lleno = _no_cabe_otra(db, perfil)       # con el plan y las fotos de este momento
                if lleno:
                    raise HTTPException(status_code=400, detail=lleno)
                foto = Foto(url_foto=guardada["url"], perfil_id=perfil.id)
                db.add(foto)
                db.flush()
            return {"id": foto.id, "url": foto.url_foto}, []
        return en_la_galeria

    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            for n, archivo in enumerate(archivos):
                try:
                    guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=False, hasta=None if n else hasta)
                    foto = await subidas.asentar(quien, [guardada], anotar(guardada))
                    if foto not in fotos:
                        fotos.append(foto)
                except Exception as e:
                    fallo = e
                    if isinstance(e, HTTPException) and e.status_code == 415:
                        fallaron += 1                   # esa no sirve; las otras sí pueden servir
                        continue
                    fallaron += len(archivos) - n       # la nube, la base o los turnos: seguir daría lo mismo
                    break
        if not fotos:
            raise fallo
        if not quien["familia"]:
            await run_in_threadpool(_hubo_visita, quien["id"])
        return {"fotos": fotos, "fallaron": fallaron}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la galería: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


def _hubo_visita(perfil_id: int):
    """La cuenta de Memoria Viva, solo en los memoriales de antes. Las fotos ya están guardadas: no las hace fallar."""
    try:
        with database.SessionLocal() as db:
            registrar_interaccion(db.get(database.PerfilDifunto, perfil_id), db)
    except Exception as e:
        print(f"No se pudo anotar la visita: {type(e).__name__}")


@app.post("/subir_audio_voz/{identificador}")
async def subir_audio_voz(identificador: str, request: Request, archivo: UploadFile = File(...)):
    quien = await run_in_threadpool(_quien_sube, request, identificador, "audio")
    _freno_de_fotos(request, 1)
    carpeta = quien["carpeta"] + "/audio"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardado = await subidas.guardar_audio(archivo, carpeta, quien, hasta=hasta)

            def anotar(db, perfil):
                viejo, perfil.audio_voz = perfil.audio_voz, guardado["url"]
                return {"mensaje": "Audio subido correctamente", "url": guardado["url"]}, [viejo]

            return await subidas.asentar(quien, [guardado], anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en el audio: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_AUDIO)


@app.delete("/eliminar_foto/{foto_id}")
def eliminar_foto(foto_id: int, request: Request, db: Session = Depends(get_db)):
    foto = db.query(database.FotoGaleria).filter(database.FotoGaleria.id == foto_id).first()
    if not foto: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, foto.perfil)
    url = foto.url_foto
    db.delete(foto)
    db.commit()
    # Después de la base, y solo si nadie más la usa: el árbol deja escoger fotos de la galería.
    subidas.borrar_si_nadie_la_usa(url)
    return {"mensaje": "Foto eliminada"}

# --- RUTAS DE RECUERDOS Y MOMENTOS ---
# Eran 150 caracteres y cortaban a media palabra: hubo recuerdos que se publicaron
# sin su final. Lo que alguien escribe aquí merece caber entero; el tope solo existe
# para que nadie pegue un libro. El formulario usa este mismo número, para que nunca
# prometa más de lo que se guarda.
LARGO_RECUERDO = 1000

def recortar_en_palabra(texto: str, limite: int) -> str:
    """Recorta sin partir palabras y deja puntos suspensivos si faltó algo."""
    texto = (texto or "").strip()
    if len(texto) <= limite:
        return texto
    corto = texto[:limite - 1]
    entero = corto.rsplit(None, 1)[0] if re.search(r"\s", corto) else corto
    return entero.rstrip(" ,;:.") + "…"

TOPE_MENSAJES_CONEXION = max(1, _entero_env("TOPE_MENSAJES_CONEXION", 30))
TOPE_MENSAJES_HOMENAJE = max(1, _entero_env("TOPE_MENSAJES_HOMENAJE", 60))
TOPE_MENSAJES_DIA = max(1, _entero_env("TOPE_MENSAJES_DIA", 500))


# Contra la flor o la vela doble cuando se pierde la respuesta: la página manda una señal suya
# (`una`) y, si la misma vuelve en menos de 10 minutos, se contesta igual sin guardar otra vez.
_SENAL = re.compile(r"[a-z0-9]{8,32}")
_senales = {}                   # (qué, homenaje, señal) -> cuándo se guardó
_senales_candado = threading.Lock()


def _ya_llego(que: str, perfil_id: int, una: str) -> bool:
    """Si esa misma señal del aparato ya se guardó. Una señal mal formada no cuenta."""
    if not _SENAL.fullmatch(una or ""):
        return False
    ahora = time.time()
    with _senales_candado:
        for clave in [c for c, t in _senales.items() if ahora - t > 600]:
            del _senales[clave]
        return (que, perfil_id, una) in _senales


def _anotar_senal(que: str, perfil_id: int, una: str):
    if _SENAL.fullmatch(una or ""):
        with _senales_candado:
            _senales[(que, perfil_id, una)] = time.time()


def _freno_de_visitas(request: Request, que: str, perfil_id: int):
    """En un entierro todos comparten la señal: por conexión caben muchos, y el homenaje tiene su propio tope."""
    rate_limit_check(request, que, max_calls=TOPE_MENSAJES_CONEXION, window=60)
    clave, ahora = f"h{perfil_id}:{que}", time.time()
    _rate_store[clave] = [t for t in _rate_store[clave] if ahora - t < 60]
    if len(_rate_store[clave]) >= TOPE_MENSAJES_HOMENAJE:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes. Intenta más tarde.")
    _rate_store[clave].append(ahora)


@app.post("/dejar_mensaje/{identificador}")
def dejar_mensaje(identificador: str, mensaje: MensajeNuevo, request: Request, tareas: BackgroundTasks, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    texto = recortar_en_palabra(mensaje.texto, LARGO_RECUERDO)
    # Con una flor el texto puede ir vacío. Sin ella, la misma frase que ya dice la página.
    # Se mira con _se_lee: solo espacios o caracteres invisibles (como los que se cuelan al pegar) es vacío.
    if not _se_lee(texto) and not mensaje.flor:
        raise _mal("Escribe un mensaje, aunque sea corto.")
    if _ya_llego("flor", perfil.id, mensaje.una):
        return {"mensaje": "Recuerdo guardado"}
    _freno_de_visitas(request, "dejar_mensaje", perfil.id)
    # Por minuto no basta: en un día alguien alcanzaría a poner miles, y la familia los borra de uno en uno.
    ayer, Mensaje = datetime.datetime.utcnow() - datetime.timedelta(days=1), database.MensajeRecuerdo
    if db.query(Mensaje).filter(Mensaje.perfil_id == perfil.id, Mensaje.fecha_creacion > ayer).count() >= TOPE_MENSAJES_DIA:
        raise HTTPException(status_code=429, detail="Hoy ya llegaron muchos mensajes a este homenaje. Inténtalo mañana.")
    nuevo_msj = database.MensajeRecuerdo(autor=mensaje.autor[:80], texto=texto, flor=1 if mensaje.flor else 0, perfil_id=perfil.id)
    db.add(nuevo_msj)
    # El aviso sale despues de responder: si el correo tarda o falla, el visitante
    # ya vio su recuerdo guardado. Se anota antes de guardar: leer el homenaje después
    # volvería a tomar la base, y no la soltaría hasta que saliera el correo.
    numero = perfil.id
    tareas.add_task(notificaciones.avisar_nuevo_recuerdo, numero, "flor" if mensaje.flor else "mensaje", mensaje.autor, texto)
    registrar_interaccion(perfil, db)
    _anotar_senal("flor", numero, mensaje.una)      # con el número ya leído: pedírselo al homenaje volvería a tomar la base
    return {"mensaje": "Recuerdo guardado"}

@app.post("/likear_mensaje/{mensaje_id}")
def likear_mensaje(mensaje_id: int, request: Request, db: Session = Depends(get_db)):
    rate_limit_check(request, "likear", max_calls=30, window=60)
    mensaje = db.query(database.MensajeRecuerdo).filter(database.MensajeRecuerdo.id == mensaje_id).first()
    if not mensaje: raise HTTPException(status_code=404)
    mensaje.likes = (mensaje.likes or 0) + 1
    if mensaje.perfil: registrar_interaccion(mensaje.perfil, db)
    return {"likes": mensaje.likes}

@app.delete("/eliminar_mensaje/{mensaje_id}")
def eliminar_mensaje(mensaje_id: int, request: Request, db: Session = Depends(get_db)):
    mensaje = db.query(database.MensajeRecuerdo).filter(database.MensajeRecuerdo.id == mensaje_id).first()
    if not mensaje: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, mensaje.perfil)
    db.delete(mensaje)
    db.commit()
    return {"mensaje": "Mensaje eliminado"}

def _revisar_momento(momento: MomentoNuevo, perfil):
    if not _se_lee(momento.titulo):
        raise _mal("Escribe un título para este recuerdo.")
    if perfil is not None and perfil.creado_por == "familia":
        _revisar_largo(momento.titulo, 80)
        _revisar_largo(momento.descripcion, 1000)


@app.post("/agregar_momento/{identificador}")
def agregar_momento(identificador: str, momento: MomentoNuevo, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    _revisar_momento(momento, perfil)
    # Si la respuesta se perdió, el mismo momento llega otra vez: queda uno solo. Los de antes siguen como estaban.
    # Se toma la fila antes de mirar: si los dos llegan juntos, el segundo espera y ya encuentra al primero.
    if perfil.creado_por == "familia":
        subidas.tomar_homenaje(db, {"id": perfil.id, "familia": True})
        if db.query(database.MomentoInolvidable).filter_by(perfil_id=perfil.id, anio=momento.anio, titulo=momento.titulo, descripcion=momento.descripcion).first():
            return {"mensaje": "Momento agregado"}
    nuevo_momento = database.MomentoInolvidable(anio=momento.anio, titulo=momento.titulo, descripcion=momento.descripcion, perfil_id=perfil.id)
    db.add(nuevo_momento)
    db.commit()
    return {"mensaje": "Momento agregado"}

@app.put("/editar_momento/{momento_id}")
def editar_momento(momento_id: int, momento: MomentoNuevo, request: Request, db: Session = Depends(get_db)):
    momento_db = db.query(database.MomentoInolvidable).filter(database.MomentoInolvidable.id == momento_id).first()
    if not momento_db: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, momento_db.perfil)
    _revisar_momento(momento, momento_db.perfil)
    momento_db.anio = momento.anio; momento_db.titulo = momento.titulo; momento_db.descripcion = momento.descripcion
    db.commit()
    return {"mensaje": "Momento actualizado"}

@app.delete("/eliminar_momento/{momento_id}")
def eliminar_momento(momento_id: int, request: Request, db: Session = Depends(get_db)):
    momento = db.query(database.MomentoInolvidable).filter(database.MomentoInolvidable.id == momento_id).first()
    if not momento: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, momento.perfil)
    db.delete(momento)
    db.commit()
    return {"mensaje": "Momento eliminado"}

@app.post("/api/encender_vela/{identificador}")
def encender_vela(identificador: str, request: Request, datos: Optional[UnaSenal] = None, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404, detail="Perfil no encontrado")
    # El cuerpo es opcional: la página de siempre no manda ninguno.
    una = datos.una if datos else ""
    if _ya_llego("vela", perfil.id, una):
        return {"velas": perfil.velas or 0}
    _freno_de_visitas(request, "vela", perfil.id)
    if perfil.velas is None: perfil.velas = 0
    perfil.velas += 1

    # Además del contador, dejamos rastro de CUÁNDO se encendió. Antes esta vela
    # solo sumaba un número: quedaba constancia de que alguien pasó, pero no del
    # día, así que ese recuerdo no se podía devolver nunca.
    #
    # duracion_horas=0 la mantiene fuera del muro de dedicatorias (el muro filtra
    # por horas restantes, y con 0 nunca entra). El muro es para velas con nombre
    # y mensaje; esta es anónima y llenaría ese espacio de tarjetas vacías.
    db.add(database.VelaEncendida(
        nombre="Visitante Anónimo",
        mensaje="",
        duracion_horas=0,
        perfil_id=perfil.id
    ))

    registrar_interaccion(perfil, db)
    _anotar_senal("vela", perfil.id, una)
    return {"velas": perfil.velas}

@app.post("/api/likear_foto/{foto_id}")
def likear_foto(foto_id: int, request: Request, db: Session = Depends(get_db)):
    rate_limit_check(request, "likear", max_calls=30, window=60)
    foto = db.query(database.FotoGaleria).filter(database.FotoGaleria.id == foto_id).first()
    if not foto: raise HTTPException(status_code=404)
    if foto.likes is None: foto.likes = 0
    foto.likes += 1
    db.commit() 
    if foto.perfil: registrar_interaccion(foto.perfil, db)
    return {"likes": foto.likes}

@app.post("/api/comentar_foto/{foto_id}")
def comentar_foto(foto_id: int, comentario: ComentarioNuevo, request: Request, tareas: BackgroundTasks, db: Session = Depends(get_db)):
    rate_limit_check(request, "comentar", max_calls=10, window=60)
    foto = db.query(database.FotoGaleria).filter(database.FotoGaleria.id == foto_id).first()
    if not foto: raise HTTPException(status_code=404)
    nuevo_comentario = database.ComentarioFoto(texto=comentario.texto[:120], foto_id=foto.id)
    db.add(nuevo_comentario)
    db.flush()
    numero = nuevo_comentario.id
    db.commit()
    if foto.perfil:
        # Antes de guardar, por lo mismo que en dejar_mensaje.
        tareas.add_task(notificaciones.avisar_nuevo_recuerdo, foto.perfil.id, "comentario", "Alguien", comentario.texto)
        registrar_interaccion(foto.perfil, db)
    # Con el número, la familia puede quitar uno que acaba de escribir sin volver a abrir la página.
    return {"mensaje": "Comentario agregado", "id": numero}

# ==========================================
# LA GUÍA Y LOS AVISOS DE UN PROBLEMA
# ==========================================
@app.post("/api/guia_vista", dependencies=DE_LA_FAMILIA)
def guia_vista(request: Request, response: Response):
    _poner_galleta(response, request, "guia_vista", "1", DURA_LLAVE)
    return {"visto": True}


MOTIVOS_DE_AVISO = {
    "viva": "La persona está viva",
    "burla": "Es una burla",
    "datos": "Muestra datos míos",
    "aparezco": "Aparezco aquí y quiero que me quiten",
    "otro": "Otra cosa",
}
CUENTA_LO_QUE_PASA = {
    "aparezco": "Cuéntanos en qué foto o en qué parte apareces, por favor.",
    "otro": "Cuéntanos qué pasa, por favor.",
}
AVISOS_POR_HOMENAJE, AVISOS_POR_CONEXION, AVISOS_DEL_SITIO = 3, 10, 100
# Aparte de _rate_store, que olvida a la hora: estos topes son del día. La conexión no se escribe en la base.
_avisos_de_hoy = defaultdict(int)
_candado_avisos = threading.Lock()


def _apartar_aviso(request: Request, perfil_id: int):
    """Un aviso más en el día, o el texto de por qué no."""
    hoy, conexion = creacion.dia_colombia(), _conexion_amplia(request)
    del_homenaje, de_todos = (hoy, conexion, perfil_id), (hoy, conexion, 0)
    with _candado_avisos:
        for vieja in [clave for clave in _avisos_de_hoy if clave[0] != hoy]:
            del _avisos_de_hoy[vieja]
        if (_avisos_de_hoy.get(del_homenaje, 0) >= AVISOS_POR_HOMENAJE
                or _avisos_de_hoy.get(de_todos, 0) >= AVISOS_POR_CONEXION):
            raise HTTPException(status_code=429, detail="Ya recibimos tus avisos de hoy. Los vamos a revisar.")
        if not creacion.apartar_cupo("aviso", AVISOS_DEL_SITIO):
            raise HTTPException(status_code=503, detail="No alcanzó a salir. Inténtalo mañana, o escríbenos por WhatsApp.")
        _avisos_de_hoy[del_homenaje] += 1
        _avisos_de_hoy[de_todos] += 1


@app.post("/api/reportar/{identificador}", dependencies=DE_LA_FAMILIA)
def reportar_homenaje(datos: AvisoDeProblema, request: Request):
    """Alguien avisa de un problema. No oculta nada: lo decide una persona."""
    perfil = _su_homenaje(request)
    if perfil.creado_por != "familia":
        raise _no_esta()
    motivo, texto, telefono = datos.motivo.strip(), _parrafos(datos.texto), creacion.texto_limpio(datos.telefono)
    if motivo not in MOTIVOS_DE_AVISO:
        raise _mal("Escoge una de las opciones.")
    if motivo in CUENTA_LO_QUE_PASA and not _se_lee(texto):
        raise _mal(CUENTA_LO_QUE_PASA[motivo])
    _revisar_largo(texto, 500)
    _revisar_largo(telefono, 30)
    _apartar_aviso(request, perfil.id)
    with database.SessionLocal() as db:
        db.add(database.Reporte(perfil_id=perfil.id, motivo=motivo, texto=texto, telefono=telefono))
        db.commit()
    renglones = [f"{perfil.nombre}", f"{notificaciones.URL_BASE}/perfil/{perfil.identificador}", MOTIVOS_DE_AVISO[motivo]]
    if texto:
        renglones.append(texto)
    if telefono:
        renglones.append(f"Teléfono de quien avisa: {telefono}")
    notificaciones.avisar_dueno(f"Aviso sobre el homenaje de {perfil.nombre}", "\n".join(renglones))
    return {"recibido": True}


# --- ADMIN: LOS HOMENAJES DE LAS FAMILIAS (PROTEGIDO) ---
@app.put("/api/admin/estado/{identificador}")
def estado_desde_el_panel(datos: EstadoDesdeElPanel, request: Request, admin: bool = Depends(verificar_admin)):
    """Dejar de mostrar uno mientras se revisa, o volver a mostrarlo. También los de antes."""
    listo = creacion.cambiar_estado("retirar" if datos.retirado else "volver_a_mostrar", _su_homenaje(request).id)
    return {"estado": listo["estado"], "se_borra_el": _dia(listo["se_borra_en"]) if listo["estado"] == "guardado" else None}


@app.post("/api/admin/enlace/{identificador}")
def enlace_desde_el_panel(request: Request, admin: bool = Depends(verificar_admin)):
    """Un enlace privado nuevo para la familia. El de antes deja de abrir en ese momento."""
    return _enlace_privado(request, creacion.enlace_nuevo(_su_homenaje(request).id))


@app.put("/api/admin/contacto/{identificador}")
def confirmar_contacto(datos: ContactoConfirmado, request: Request, admin: bool = Depends(verificar_admin)):
    """El dueño ya habló con esa persona por ese teléfono."""
    P, numero = database.PerfilDifunto, _su_homenaje(request).id
    with database.engine.begin() as conn:
        hubo = conn.execute(update(P).where(P.id == numero, func.coalesce(P.estado, "") != "borrando")
                            .values(contacto_confirmado=int(datos.confirmado))).rowcount
    if not hubo:
        raise _no_esta()
    return {"confirmado": datos.confirmado}


@app.get("/api/admin/reportes")
def ver_reportes(request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Los avisos de un problema: primero los que nadie ha atendido, y de ellos el último que llegó."""
    P, R = database.PerfilDifunto, database.Reporte
    filas = (db.query(R, P.identificador, P.nombre, P.estado).join(P, P.id == R.perfil_id)
             .filter(func.coalesce(P.estado, "") != "borrando")
             .order_by(func.coalesce(R.atendido, 0), R.id.desc()).all())
    return {
        "pendientes": sum(1 for aviso, *_ in filas if not aviso.atendido),
        "reportes": [{
            "id": aviso.id, "identificador": identificador, "nombre": nombre or "", "estado": estado or "publicado",
            "motivo": aviso.motivo, "texto": aviso.texto or "", "telefono": aviso.telefono or "",
            "creado_en": fecha_colombia_str(aviso.creado_en, "%d/%m/%Y %H:%M"), "atendido": bool(aviso.atendido),
        } for aviso, identificador, nombre, estado in filas],
    }


@app.put("/api/admin/reporte/{reporte_id}")
def atender_reporte(reporte_id: str, datos: AvisoAtendido, request: Request, admin: bool = Depends(verificar_admin)):
    R, hubo = database.Reporte, 0
    if _es_numero(reporte_id):
        with database.engine.begin() as conn:
            hubo = conn.execute(update(R).where(R.id == int(reporte_id)).values(atendido=int(datos.atendido))).rowcount
    if not hubo:
        raise HTTPException(status_code=404, detail="No encontramos ese aviso.")
    return {"atendido": datos.atendido}


# --- ADMIN: GESTIÓN DE PERFILES (PROTEGIDO) ---
@app.put("/api/admin/reset_pin/{identificador}")
def reset_pin_perfil(identificador: str, datos: PinUpdate, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    nuevo = str(datos.nuevo_pin or "").strip()
    if perfil.creado_por == "familia":          # las mismas reglas que cuando la pone la familia
        if creacion.estado_de(perfil) == "borrando":
            raise _no_esta()
        try:
            nuevo = creacion.revisar_clave(nuevo, perfil)
        except ValueError as error:
            raise _mal(str(error))
    elif len(nuevo) < 4 or len(nuevo) > 20:
        raise HTTPException(status_code=400, detail="El PIN debe tener entre 4 y 20 caracteres.")
    asignar_pin(perfil, nuevo)
    db.commit()
    return {"mensaje": "PIN actualizado correctamente", "pin_debil": bool(perfil.pin_debil)}

@app.delete("/api/admin/eliminar_perfil/{identificador}")
def eliminar_perfil_completo(identificador: str, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    if perfil.creado_por == "familia":
        # Deja de verse ya. La limpieza borra las fotos y después las filas, y si la nube falla lo repite.
        numero = perfil.id
        db.close()                            # el cambio usa otra conexión: así no se ocupan dos
        creacion.cambiar_estado("borrar_desde_panel", numero)
        return {"mensaje": "Perfil eliminado."}
    try: cloudinary.api.delete_resources_by_prefix(f"memoriales/{identificador}/"); cloudinary.api.delete_folder(f"memoriales/{identificador}")
    except: pass
    for foto in perfil.fotos_galeria: db.delete(foto)
    for msj in perfil.mensajes: db.delete(msj)
    for mom in perfil.momentos: db.delete(mom)
    # sueltos primero: la base no deja borrar a alguien mientras otro lo señale
    for f in perfil.familiares_arbol: f.padre_id = f.pareja_id = f.rama_id = None
    db.flush()
    db.delete(perfil)
    db.commit()
    return {"mensaje": "Perfil eliminado."}

def _quien_mira(request: Request, perfil) -> str:
    """Como permiso(), para una página: quien agotó sus intentos la ve igual que cualquier visita."""
    try:
        return permiso(request, perfil)
    except HTTPException:
        return ""


def _mapa_context(perfil, request: Request) -> dict:
    """Devuelve las claves de mapa para el template respetando mapa_privacidad."""
    lat = getattr(perfil, 'mapa_lat', '') or ''
    lng = getattr(perfil, 'mapa_lng', '') or ''
    privacidad = getattr(perfil, 'mapa_privacidad', 'publico') or 'publico'
    lo_trae = planes.puede(perfil, "mapa")
    tiene_mapa = bool(lat and lng) and lo_trae
    puede_ver = (privacidad == 'publico' or bool(_quien_mira(request, perfil))) and lo_trae
    return {
        "mapa_lat": lat if puede_ver else '',
        "mapa_lng": lng if puede_ver else '',
        "mapa_direccion": (getattr(perfil, 'mapa_direccion', '') or '') if puede_ver else '',
        "mapa_descripcion": (getattr(perfil, 'mapa_descripcion', '') or '') if puede_ver else '',
        "mapa_privacidad": privacidad,
        "tiene_mapa": tiene_mapa,
    }

# 🗺️ API: COORDENADAS AUTORIZADAS (para familia con PIN)
@app.get("/api/mapa_coords/{identificador}")
def obtener_mapa_coords(identificador: str, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    privacidad = getattr(perfil, 'mapa_privacidad', 'publico') or 'publico'
    if privacidad in ('privado', 'invitados'):
        validar_pin_o_admin(request, perfil)   # mismo freno de intentos que el resto
    if not planes.puede(perfil, "mapa"):
        return {"lat": "", "lng": "", "direccion": "", "descripcion": ""}
    return {
        "lat": getattr(perfil, 'mapa_lat', '') or '',
        "lng": getattr(perfil, 'mapa_lng', '') or '',
        "direccion": getattr(perfil, 'mapa_direccion', '') or '',
        "descripcion": getattr(perfil, 'mapa_descripcion', '') or '',
    }

def _conmemora_activa(perfil) -> bool:
    """La sección de fechas se muestra salvo que la familia la apague. Los de antes la tienen encendida."""
    return perfil.conmemoraciones is None or perfil.conmemoraciones != 0


def _conmemora(perfil, nombre: str, hoy: datetime.date, quien: str) -> dict:
    """Lo que la página recibe sobre las fechas para recordar: siempre un diccionario, nunca None.

    Se calcula al abrir, con el día de Colombia: no se guarda nada, así sirve igual para los
    homenajes de antes y un aniversario no puede salir dos veces. El aviso a la familia solo
    va a quien puede cambiar el homenaje.
    """
    de_familia, activa = perfil.creado_por == "familia", _conmemora_activa(perfil)
    # En los que hace la familia, una sola fecha quiere decir que nació y partió ese día. En los de antes no se adivina.
    # Red de seguridad: las fechas son texto libre; lo que no se entiende no se lee y la página queda
    # como hoy. Nunca un 500, porque entonces la familia no podría ni entrar a corregirlas.
    try:
        dato = conmemoraciones.recuerda(perfil.fechas, hoy, una_vale_por_dos=de_familia)
        aviso_familia = conmemoraciones.aviso(perfil.fechas, hoy, de_familia) if quien else ""
    except Exception:
        dato, aviso_familia = None, (conmemoraciones.AVISOS["no_se_leen"] if quien else "")
    que_hoy = dato["hoy"] if (dato and activa) else None
    mensajes = {"aniversario": perfil.mensaje_aniversario or "", "cumpleanos": perfil.mensaje_cumpleanos or ""}
    return {
        "activa": activa, "hoy_fecha": hoy.isoformat(), "hay_fechas": dato is not None, "hoy": que_hoy,
        "tambien_cumple": bool(dato and dato.get("tambien_cumple")),
        "frases": conmemoraciones.frases(dato, nombre, mensajes) if que_hoy else None,
        "filas": conmemoraciones.filas(dato, hoy),
        "aviso_familia": aviso_familia,
        "mensaje_aniversario": mensajes["aniversario"], "mensaje_cumpleanos": mensajes["cumpleanos"],
        # En uno de antes retirado toda escritura contesta 403: los gestos del día van apagados, como en los de familia.
        "velas_caben": creacion.a_la_vista(perfil) or (not de_familia and creacion.estado_de(perfil) != "retirado"),
    }


# 🎬 CONSTRUCCIÓN DE LA VISTA PRINCIPAL 🎬
@app.get("/perfil/{identificador}", response_class=HTMLResponse)
def ver_perfil(request: Request, identificador: str, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).options(
        selectinload(database.PerfilDifunto.fotos_galeria).selectinload(database.FotoGaleria.comentarios),
        selectinload(database.PerfilDifunto.mensajes),
        selectinload(database.PerfilDifunto.momentos),
        selectinload(database.PerfilDifunto.familiares_arbol)
    ).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: return pagina_no_encontrada(request)
    if request.scope["homenaje"]["vieja"]:
        return RedirectResponse(f"/perfil/{perfil.identificador}", status_code=302)

    hoy_str = ahora_colombia().strftime("%Y-%m-%d")
    if getattr(perfil, 'dia_interacciones', '') != hoy_str:
        perfil.interacciones_hoy = 0
        perfil.dia_interacciones = hoy_str
        db.commit()

    # La familia entra muchas veces mientras lo arregla: esas no son visitas, y sin publicar no hay ninguna.
    nombre_cookie = f"visita_{identificador}"
    es_visita = creacion.a_la_vista(perfil) and _quien_mira(request, perfil) not in ("llave", "pin")
    if es_visita and not request.cookies.get(nombre_cookie):
        perfil.visitas = (perfil.visitas or 0) + 1
        perfil.ultima_visita = datetime.datetime.utcnow()
        registrar_interaccion(perfil, db) 

    fotos_db = list(reversed(perfil.fotos_galeria))
    
    fotos_feed = []
    total_corazones_galeria = 0
    for foto in fotos_db:
        corazones = foto.likes or 0
        total_corazones_galeria += corazones
        comentarios_feed = [{"id": c.id, "texto": c.texto or ""} for c in list(foto.comentarios)[-3:]]
        fotos_feed.append({"id": foto.id, "url": foto.url_foto, "likes": corazones, "comentarios": comentarios_feed})

    # El bloque se llama "Recuerdo de hoy", así que tiene que ser el de hoy: antes
    # era un random.choice sin semilla y sacaba una foto distinta en cada recarga.
    #
    # Rotación y no azar sembrado: con azar salían tres días seguidos con la misma
    # foto, que parece que estuviera fallando. Así avanza una foto por día y pasa
    # por todas antes de repetir. El desplazamiento por identificador evita que
    # todos los memoriales muestren la misma posición el mismo día.
    if fotos_feed:
        dia_absoluto = ahora_colombia().date().toordinal()
        desplazamiento = int(hashlib.sha256(identificador.encode()).hexdigest()[:8], 16)
        foto_aleatoria = fotos_feed[(dia_absoluto + desplazamiento) % len(fotos_feed)]
    else:
        foto_aleatoria = None
    foto_mas_recordada = max(fotos_feed, key=lambda f: f["likes"]) if fotos_feed and total_corazones_galeria > 0 else None

    # Un campo nulo en la base salía escrito como "None", o tumbaba la página.
    mensajes_feed = [{"id": m.id, "autor": m.autor or "", "texto": m.texto or "", "fecha": fecha_colombia_str(m.fecha_creacion), "likes": m.likes or 0,
                      "flor": bool(m.flor)} for m in reversed(perfil.mensajes)]
    momentos_feed = [{"id": m.id, "anio": m.anio or "", "titulo": m.titulo or "", "descripcion": m.descripcion or "", "icono": obtener_icono_momento(m.titulo or "")} for m in perfil.momentos]
    momentos_feed.sort(key=lambda x: parse_date_for_sorting(x["anio"])) # ✅ CRONOLOGÍA AUTOMÁTICA

    # En los de familia no se pone un retrato gris ni un paisaje ajeno: la página pinta las iniciales.
    familia = perfil.creado_por == "familia"
    foto_perfil = _foto_propia(perfil) if familia else perfil.foto_perfil or FOTO_PERFIL_DEFECTO
    es_video_perfil = foto_perfil.endswith(('.mp4', '.mov', '.webm'))
    
    if familia:
        portadas_raw = _portadas_propias(perfil)
    else:
        portadas_raw = perfil.foto_portada.split(',') if perfil.foto_portada else [PORTADA_DEFECTO]
    lista_portadas = [{"url": p.strip(), "es_video": p.endswith(('.mp4', '.mov', '.webm'))} for p in portadas_raw if p.strip()]
    # Si el dueño lo bajó de plan, lo que el nuevo no trae sigue guardado y no se muestra. Las fotos no se esconden.
    if not planes.puede(perfil, "video_portada"):
        lista_portadas = [p for p in lista_portadas if not p["es_video"]]
    
    # El nombre y las fechas se limpian acá: venían con espacios de sobra del
    # formulario y salían en la vista previa del enlace como "Javier Galvis ."
    nombre_limpio = (perfil.nombre or "").strip()
    fechas_limpias = (perfil.fechas or "").strip()

    # Lo que se recuerda hoy sale de las fechas de nacimiento y de partida, nunca de cuándo se creó.
    hoy = dia_de_hoy()
    conmemora = _conmemora(perfil, nombre_limpio, hoy, _quien_mira(request, perfil))
    # Aniversario que cae hoy, si hay alguno. Sale de los momentos que ya tenemos:
    # son el único contenido con fechas de hace décadas, así que es lo único que
    # puede decir "hace 40 años" en una plataforma que lleva meses en pie.
    # El día del aniversario o del cumpleaños se calla: diría «Un día como hoy» dos veces en la misma pantalla.
    efemeride = None if (conmemora["activa"] and conmemora["hoy"]) else efemeride_del_dia(momentos_feed, hoy)

    # La descripción de la vista previa: si la familia escribió su dedicatoria,
    # esa dice mucho más que cualquier frase que pongamos nosotros.
    compartible = imagen_para_compartir(perfil, lista_portadas, fotos_feed, base_publica(request))

    epitafio = (perfil.en_memoria_de or "").strip()
    og_descripcion = _resumir_para_vista_previa(epitafio) or (
        f"Un espacio para recordar a {nombre_limpio}: sus fotos, su historia y "
        "los mensajes de sus seres queridos."
    )

    datos_diccionario = {
        "identificador": perfil.identificador, "nombre": nombre_limpio, "fechas": fechas_limpias,
        "og_titulo": f"En memoria de {nombre_limpio}" + (f" ({fechas_limpias})" if fechas_limpias else ""),
        "og_descripcion": og_descripcion,
        "og_imagen": compartible["url"],
        "og_ancho": compartible["ancho"], "og_alto": compartible["alto"],
        "og_url": f"{base_publica(request)}/perfil/{perfil.identificador}",
        "biografia": perfil.biografia or "", "foto_perfil": foto_perfil,
        "portadas": lista_portadas,
        "es_video_perfil": es_video_perfil, "visitas": perfil.visitas or 0, "ultima_visita": fecha_colombia_str(perfil.ultima_visita),
        "en_memoria_de": perfil.en_memoria_de or "", "esposa": perfil.esposa or "", "hijos": perfil.hijos or "", 
        "cancion_favorita": perfil.cancion_favorita or "", "juego_favorito": perfil.juego_favorito or "", 
        "fotos": fotos_feed, "mensajes": mensajes_feed, "momentos": momentos_feed, "velas": perfil.velas or 0,
        "efemeride": efemeride, "conmemora": conmemora,
        "interacciones_hoy": perfil.interacciones_hoy or 0,
        "largo_recuerdo": LARGO_RECUERDO,
        "total_corazones_galeria": total_corazones_galeria,
        "foto_aleatoria": foto_aleatoria,
        "foto_mas_recordada": foto_mas_recordada,
        "audio_voz": getattr(perfil, 'audio_voz', '') if planes.puede(perfil, "audio") else "",
        "tema_visual": (planes.puede(perfil, "temas") and getattr(perfil, 'tema_visual', '')) or 'noche',
        **_mapa_context(perfil, request),
        "familiares": _sin_enlaces_cerrados(db, _familiares_en_orden(perfil)),
        "homenaje": datos_pagina(request, perfil, db),
    }
    # La misma dirección que ve la familia en la página: vacía mientras el código no se entregue.
    direccion_placa = datos_diccionario["homenaje"]["direccion_qr"]
    datos_diccionario.update(direccion_qr=direccion_placa, codigo_qr=codigo_para_papel(direccion_placa))

    pagina_html = templates.TemplateResponse("perfil.html", {"request": request, **datos_diccionario})
    if es_visita and not request.cookies.get(nombre_cookie): pagina_html.set_cookie(key=nombre_cookie, value="visitado", max_age=86400)
    _renovar_galletas(pagina_html, request, perfil)
    return pagina_html

# ==========================================
# LA PLACA Y SU CÓDIGO
# ==========================================
EJEMPLOS_FRASE = "Siempre en nuestra memoria.", "Gracias por tu vida.", "Mi historia no termina aquí."
DEL_TALLER = {"taller": "taller.pdf", "pdf": "placa.pdf", "svg": "placa.svg", "png": "placa.png"}
_placas_listas, _turno_placas = OrderedDict(), threading.Lock()
MAX_PLACAS, MAX_PESO_PLACAS, VIDA_PLACA = 24, 6 * 1024 * 1024, 600
# Quien espera el turno ocupa uno de los cuarenta puestos con que se atiende todo el sitio. Sin este tope, en un rato de
# muchas placas a la vez no abría ninguna otra página.
_fila_placas = threading.BoundedSemaphore(6)


def _placa_lista(clave: str):
    with _turno_placas:
        cuando, hecho = _placas_listas.get(clave, (0, None))
    return hecho if time.time() - cuando < VIDA_PLACA else None


@contextmanager
def _turno_de_placa():
    """Lo pesado va de a uno, con las fotos y el árbol para imprimir. Si la fila está llena se dice de una vez."""
    ocupado = HTTPException(status_code=503, headers={"Retry-After": "10"}, detail="No pudimos prepararlo. Inténtalo en unos minutos.")
    if not _fila_placas.acquire(blocking=False):
        raise ocupado
    try:
        if not cuadro._de_a_una.acquire(timeout=15):
            raise ocupado
        try:
            yield
        finally:
            cuadro._de_a_una.release()
    finally:
        _fila_placas.release()


def _huella_del_dibujo() -> str:
    """Un cambio en el dibujo o en las letras estrena archivos solo, sin que nadie borre los de antes."""
    huella = hashlib.sha256()
    for camino in (*(m.__file__ for m in (placa, placa_codigo, placa.adornos, placa.letras)), placa.letras.DATOS):
        with open(camino, "rb") as archivo:
            huella.update(archivo.read())
    return huella.hexdigest()


_version_placa = _huella_del_dibujo()


@app.get("/q/{codigo}")
@app.get("/Q/{codigo}")
def abrir_placa(codigo: str, request: Request):
    """Lo que abre el código. 302 y no 301: el teléfono recordaría para siempre una dirección que puede cambiar."""
    homenaje = request.scope["homenaje"]
    if homenaje["estado"] in ("borrador", "borrando"):
        raise _no_esta()
    return RedirectResponse(f"/perfil/{homenaje['identificador']}", status_code=302, headers={"Cache-Control": "no-store"})


def _con_placa(request: Request, db: Session, identificador: str):
    """El homenaje, si ya puede tener placa. La guardia deja entrar a su familia y al panel a uno que todavía no."""
    if request.scope["homenaje"]["estado"] in ("borrador", "borrando"):
        raise _no_esta()
    return _perfil_o_404(db, identificador)


def _para_la_placa(request: Request, db: Session, perfil) -> tuple:
    """(el nombre con que se le habla, lo que va escrito). Todo sale de la base, nunca de la petición."""
    nombres, apellidos = creacion.partir_nombre(perfil.nombre, perfil.nombre_corto)
    return placa.limpia(nombres), {
        "nombres": nombres, "apellidos": apellidos, "fechas": perfil.fechas or "",
        # No es _direccion_del_codigo: el panel también la saca antes del pago, y quien llega aquí ya pasó por esa regla.
        "direccion": creacion.direccion_qr(_con_codigo(perfil, db).codigo_qr, base_publica(request))}


@app.get("/generar_qr/{identificador}", response_class=HTMLResponse)
def ver_placa(identificador: str, request: Request, db: Session = Depends(get_db)):
    perfil = _con_placa(request, db, identificador)
    quien = _quien_mira(request, perfil)
    if not planes.entrega_codigo(perfil) and not _es_admin(request):
        # A quien no es de la familia no se le dice ni de quién es ni cómo va el pago.
        pagina = templates.TemplateResponse("codigo_pendiente.html", {
            "request": request, "nombre": perfil.nombre if quien else "",
            "pago": planes.datos_pago(perfil) if quien == "llave" else None,
            "enlace": f"/perfil/{perfil.identificador}" if quien else ""})
        pagina.headers["Cache-Control"] = "no-store"        # al pagar tiene que salir el código, no esta
        return pagina

    saludo, datos = _para_la_placa(request, db, perfil)
    completo, avisos, problema = placa.limpia(perfil.nombre or ""), [], ""
    a_la_vista, estado = request.scope["homenaje"]["a_la_vista"], request.scope["homenaje"]["estado"]
    try:
        avisos = [placa.fechas_cortas(datos["fechas"])[1]] + placa.compone(**datos)["avisos"]
    except placa.Aviso as x:
        problema = str(x)
    return templates.TemplateResponse("imprimir_qr.html", {
        "request": request, "nombre": saludo, "completo": completo, "volver": f"/perfil/{perfil.identificador}",
        "url_perfil": datos["direccion"], "familia": bool(quien), "problema": problema,
        "cerrado": not a_la_vista, "en_pausa": not a_la_vista and estado == "publicado",
        "ayuda": notificaciones.enlace_whatsapp(f"Necesito ayuda con la placa de {completo}.") if problema and completo else "",
        "avisos": [a for a in avisos if a] if quien else [],         # son para quien puede corregirlo
        "aspectos": placa.ASPECTOS, "ejemplos": EJEMPLOS_FRASE, "largo_frase": placa.LARGO_FRASE,
        "para_js": {"id": perfil.identificador, "base": f"/api/qr/{perfil.identificador}/", "mensaje":
                    f"Este es el homenaje a {completo}. Puedes ver sus fotos y dejarle un mensaje: {datos['direccion']}" if a_la_vista else ""},
    }, headers={"Cache-Control": "private, no-cache"})


def _entrega_placa(request, db, identificador, que, aspecto, tamano, frase):
    """Un archivo de la placa. que vacío: pidieron uno que no existe. tamano en None: el que le toque a ese aspecto."""
    perfil = _con_placa(request, db, identificador)
    if not planes.entrega_codigo(perfil) and not _es_admin(request):
        quien = _quien_mira(request, perfil)
        if not quien:
            request.scope.pop("homenaje", None)      # igual a uno que no existe: a una visita no se le cuenta que falta un pago
            raise _no_esta()
        raise HTTPException(status_code=403, detail="Te lo entregamos cuando se reciba el pago." if quien == "llave" else
                            "El código para la placa todavía no está listo.")
    if que not in placa.PARA_TODOS:
        validar_pin_o_admin(request, perfil)
    elif frase and not permiso(request, perfil):
        raise HTTPException(status_code=403, detail=SIN_PERMISO)     # que nadie arme una placa ajena con lo que quiera
    tamanos = placa.ASPECTOS[aspecto].tamanos if aspecto in placa.ASPECTOS else ()
    if tamano is None and tamanos:
        tamano = tamanos[0]
    if que == "hoja.pdf" and tamanos:                # para probar en papel sale siempre en claro, que es lo que imprime bien en casa
        aspecto = "clara"
    if not que or tamano not in tamanos:
        raise HTTPException(status_code=400, detail=NO_SE_LEYO)      # nunca otro tamaño callado: se manda a fabricar
    saludo, datos = _para_la_placa(request, db, perfil)
    datos["frase"] = placa.limpia(frase)
    clave = hashlib.sha256(json.dumps([_version_placa, que, aspecto, tamano, saludo, datos], sort_keys=True).encode()).hexdigest()
    nombre = placa.nombre_archivo(que, datos["nombres"], datos["apellidos"], aspecto, tamano)
    encabezados = {"ETag": f'"{clave[:32]}"', "Cache-Control": "private, no-cache", "Content-Disposition": f'inline; filename="{nombre}"'}
    if clave[:32] in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=encabezados)

    hecho = _placa_lista(clave)
    if hecho is None:
        # La vista casi no gasta memoria y no hace fila. Tiene su propio tope, más alto: quien escribe la frase despacio
        # pide una por pausa, y no puede quedarse por eso sin su imagen.
        vista = que == "vista.svg"
        _freno(f"{_ip_cliente(request)}:{'vista_placa' if vista else 'placa'}", 80 if vista else 40)
        db.close()                     # lo que sigue tarda y ya no necesita la base de datos
        with nullcontext() if vista else _turno_de_placa():
            hecho = _placa_lista(clave)          # mientras esperaba, otro pudo pedir lo mismo
            if hecho is None:
                try:
                    hecho = placa.archivo(que, saludo, aspecto, tamano, **datos)
                except placa.Aviso as x:
                    raise HTTPException(status_code=422, detail=str(x))
                with _turno_placas:
                    _placas_listas[clave] = time.time(), hecho
                    _placas_listas.move_to_end(clave)
                    while len(_placas_listas) > MAX_PLACAS or sum(len(h) for _, h in _placas_listas.values()) > MAX_PESO_PLACAS:
                        _placas_listas.popitem(last=False)
    return Response(hecho, media_type=placa.TIPOS[que.rsplit(".", 1)[1]], headers=encabezados)


@app.get("/api/qr/{identificador}/vista")
def vista_de_la_placa(identificador: str, request: Request, aspecto: str = "clara", tamano: str = "lapida", frase: str = "",
                      db: Session = Depends(get_db)):
    return _entrega_placa(request, db, identificador, "vista.svg", aspecto, tamano, frase)


@app.get("/api/qr/{identificador}/imagen")
def imagen_de_la_placa(identificador: str, request: Request, aspecto: str = "clara", frase: str = "", db: Session = Depends(get_db)):
    return _entrega_placa(request, db, identificador, "imagen.png", aspecto, None, frase)


@app.get("/api/qr/{identificador}/hoja")
def hoja_de_la_placa(identificador: str, request: Request, aspecto: str = "clara", tamano: str = "lapida", frase: str = "",
                     db: Session = Depends(get_db)):
    return _entrega_placa(request, db, identificador, "hoja.pdf", aspecto, tamano, frase)


@app.get("/api/qr/{identificador}/placa")
def archivo_de_la_placa(identificador: str, request: Request, tipo: str = "taller", aspecto: str = "clara", tamano: str = "lapida",
                        frase: str = "", db: Session = Depends(get_db)):
    return _entrega_placa(request, db, identificador, DEL_TALLER.get(tipo, ""), aspecto, tamano, frase)


@lru_cache(maxsize=64)
def codigo_para_papel(direccion: str) -> str:
    """El código solo, para la última hoja del libro del homenaje. Vacío mientras no se entregue: el libro sale sin esa hoja."""
    if not direccion:
        return ""
    try:
        return "data:image/svg+xml;base64," + base64.b64encode(placa_codigo.a_svg(direccion).encode()).decode()
    except RuntimeError as x:
        print(x, flush=True)           # una URL_PUBLICA mal puesta no puede tumbar la página del homenaje
        return ""


@app.get("/admin/", response_class=HTMLResponse)
def panel_admin(request: Request):
    # Sin guardar: al dueño le quedó abierta una versión vieja del panel.
    return templates.TemplateResponse("admin.html", {"request": request}, headers={"Cache-Control": "no-store"})

@app.get("/api/admin/estadisticas")
def estadisticas_admin(request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Alimenta el panel. Incluye los datos de contacto de la familia, que son
    información personal: este endpoint exige sesión de admin y nada de esto
    viaja a la página pública del memorial."""
    P, Foto, R = database.PerfilDifunto, database.FotoGaleria, database.Reporte
    # Con orden: sin pedirlo, en Postgres el último visitado pasa al final y la lista del panel salta.
    todos = db.query(P).filter(func.coalesce(P.estado, "") != "borrando").order_by(P.id).all()
    # Un borrador no es de nadie más que de su familia: aquí solo va lo que hace falta para ayudarla.
    borradores = [p for p in todos if creacion.estado_de(p) == "borrador"]
    perfiles = [p for p in todos if creacion.estado_de(p) != "borrador"]
    avisos = dict(db.query(R.perfil_id, func.count(R.id)).filter(func.coalesce(R.atendido, 0) == 0).group_by(R.perfil_id).all())
    fotos = dict(db.query(Foto.perfil_id, func.count(Foto.id)).group_by(Foto.perfil_id).all())
    db.close()                            # ya está todo leído: si a alguno le falta el código, ponerlo usa otra conexión
    return {
        "total_perfiles": len(perfiles), "total_visitas": sum([p.visitas or 0 for p in perfiles]),
        "total_pendientes": sum(1 for p in perfiles if _estado_pago_valido(p.estado_pago) == "pendiente"),
        "perfiles": [{**_fila_del_panel(p, fotos.get(p.id, 0)), "reportes": avisos.get(p.id, 0)} for p in perfiles],
        "borradores": [{"final": p.identificador[-6:], "fecha_creacion": fecha_colombia_str(p.fecha_creacion),
                        "dias_restantes": _dias_del_borrador(p), "fotos": fotos.get(p.id, 0)} for p in borradores],
    }


def _dias_del_borrador(perfil) -> int:
    """Cuántos le quedan si nadie lo vuelve a tocar. El día que corre cuenta entero."""
    desde = perfil.ultima_edicion or perfil.fecha_creacion or datetime.datetime.utcnow()
    quedan = desde + creacion.UN_ANIO - datetime.datetime.utcnow()
    return max(0, -(-quedan // datetime.timedelta(days=1)))


def _fila_del_panel(p, fotos: int) -> dict:
    try:
        codigo = p.codigo_qr or creacion.codigo_de(p.id)
    except Exception as e:                # el panel abre igual; el código se le pone después
        print(f"No se pudo poner el código de un homenaje: {type(e).__name__}", flush=True)
        codigo = ""
    limite, vence = planes.pagar_hasta(p), planes.vence_el(p)
    return {
        "identificador": p.identificador, "nombre": p.nombre, "visitas": p.visitas or 0,
        "pin_debil": (bool(getattr(p, "pin_debil", 0)) if (getattr(p, "pin_hash", "") or "") else None),
        "ultima_visita": fecha_colombia_str(p.ultima_visita, vacio="Nueva"),
        "fecha_creacion": fecha_colombia_str(p.fecha_creacion),
        "contacto_nombre": p.contacto_nombre or "", "contacto_telefono": p.contacto_telefono or "",
        "contacto_email": p.contacto_email or "", "estado_pago": _estado_pago_valido(p.estado_pago),
        "notas_internas": p.notas_internas or "",
        "estado": creacion.estado_de(p), "creado_por": "familia" if p.creado_por == "familia" else "admin",
        "publicado_en": fecha_colombia_str(p.publicado_en), "a_la_vista": creacion.a_la_vista(p), "codigo": codigo,
        "contacto_confirmado": bool(p.contacto_confirmado), "reconocido": bool(p.llave_hash),
        "plan": (p.plan or planes.PLAN_INICIAL) if p.creado_por == "familia" else "",
        "plan_escogido": p.creado_por == "familia" and bool(p.plan),
        "precio": planes.plan_de(p)["precio"], "precio_largo": planes.precio_largo(p),
        # Lo que dejaría de mostrarse en cada plan: el panel lo dice antes de guardar el cambio.
        "se_esconde": {c: [planes.FUNCIONES[f] for f in creacion.lo_que_usa(p) if p.creado_por == "familia" and f not in plan["funciones"]]
                       for c, plan in planes.PLANES.items()},
        "sobran_fotos": {c: f"Tiene {fotos} fotos y en ese plan caben {plan['fotos']}: siguen todas, pero la familia no podrá agregar más."
                         if p.creado_por == "familia" and fotos > plan["fotos"] else "" for c, plan in planes.PLANES.items()},
        "pagar_hasta": limite.isoformat() if limite else None, "plazo_texto": planes.plazo_texto(p),
        "pagado_hasta": vence.isoformat() if vence else None, "vence_texto": planes.vence_texto(p),
        "por_renovar": planes.por_renovar(p), "renovar_texto": planes.renovar_texto(p),
        "whatsapp_responsable": planes.whatsapp_responsable(p), "whatsapp_renovar": planes.whatsapp_renovar(p),
        "whatsapp_recibido": planes.whatsapp_recibido(p, f"{notificaciones.URL_BASE}/perfil/{p.identificador}"),
        "autorizacion_por": p.autorizacion_por or "", "autorizacion_en": fecha_colombia_str(p.autorizacion_en),
        "autorizacion_version": p.autorizacion_version or "",
    }

@app.put("/api/admin/gestion/{identificador}")
def actualizar_gestion(identificador: str, datos: GestionUpdate, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Actualiza el estado de pago y los datos de contacto de la familia.

    Deliberadamente separado de editar_perfil/: ese endpoint lo puede usar la
    familia con su PIN, y esto es información del negocio que solo ve el dueño.
    """
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil or creacion.estado_de(perfil) == "borrando":
        raise HTTPException(status_code=404, detail="Memorial no encontrado.")
    familia = perfil.creado_por == "familia"
    if datos.plan is not None:
        if not familia:
            raise _mal("Los homenajes de antes no llevan plan: conservan todo.")
        if datos.plan not in planes.PLANES:
            raise _mal("Ese plan no existe.")
    # Aquí un error de escritura no puede volverse «pendiente»: escondería uno ya pago.
    if datos.estado_pago is not None and familia and datos.estado_pago.strip().lower() not in ESTADOS_PAGO:
        raise _mal("Ese estado de pago no existe.")
    numero = perfil.id
    db.rollback()             # suelta su conexión: la orden usa otra
    textos = {c: None if getattr(datos, c) is None else getattr(datos, c).strip()
              for c in ("contacto_nombre", "contacto_telefono", "contacto_email", "notas_internas")}
    creacion.anotar_gestion(
        numero, **textos, plan=datos.plan, estado_visto=datos.estado_visto, plan_visto=datos.plan_visto,
        estado_pago=None if datos.estado_pago is None else _estado_pago_valido(datos.estado_pago))
    db.refresh(perfil)
    return {"mensaje": "Datos de gestión actualizados", "estado_pago": _estado_pago_valido(perfil.estado_pago),
            **_como_va_el_pago(perfil, f"{notificaciones.URL_BASE}/perfil/{perfil.identificador}")}


def _como_va_el_pago(perfil, enlace: str = "") -> dict:
    """Lo que la ventana «Pago» muestra al guardar, sin volver a pedir todo el panel."""
    vence = planes.vence_el(perfil)
    return {"pagado_hasta": vence.isoformat() if vence else None, "vence_texto": planes.vence_texto(perfil),
            "por_renovar": planes.por_renovar(perfil), "whatsapp_recibido": planes.whatsapp_recibido(perfil, enlace)}


@app.put("/api/admin/renovar/{identificador}")
def renovar_homenaje(identificador: str, datos: RenovarDatos, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """La familia pagó otro periodo. Recibe la fecha que el dueño veía: dos toques suman uno solo."""
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil or creacion.estado_de(perfil) == "borrando":
        raise _no_esta()
    try:
        vista = datetime.date.fromisoformat(datos.hasta.strip())
    except ValueError:
        raise _mal(NO_SE_LEYO)
    if vista.year > 2200:
        raise _mal(NO_SE_LEYO)
    numero = perfil.id
    db.rollback()             # suelta su conexión: la orden usa otra
    nueva = creacion.renovar(numero, vista)
    db.refresh(perfil)
    return {"mensaje": f"Queda pagado hasta el {planes.fecha_texto(nueva)}", **_como_va_el_pago(perfil)}


@app.get("/api/admin/estado_avisos")
def estado_avisos(request: Request, admin: bool = Depends(verificar_admin)):
    """Dice qué canales de aviso están configurados, sin revelar credenciales."""
    return {
        "correo": notificaciones.correo_configurado(),
        "whatsapp": notificaciones.whatsapp_configurado(),
        "remitente": notificaciones.SMTP_REMITENTE if notificaciones.correo_configurado() else "",
        "espera_minutos": notificaciones.ESPERA_ENTRE_AVISOS,
    }


@app.post("/api/admin/probar_aviso/{identificador}")
def probar_aviso(identificador: str, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Manda un aviso de prueba al contacto de ese memorial.

    Sin esto habría que configurar las credenciales a ciegas y esperar a que un
    visitante real deje un recuerdo para saber si funcionan. Va en primer plano
    (no en segundo) justamente para poder devolver el error si algo falla.
    """
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404, detail="Memorial no encontrado.")

    if not (notificaciones.correo_configurado() or notificaciones.whatsapp_configurado()):
        raise HTTPException(status_code=400, detail="No hay ningún canal de avisos configurado en el servidor.")

    destino_correo = (perfil.contacto_email or "").strip()
    destino_wa = (perfil.contacto_telefono or "").strip()
    if not destino_correo and not destino_wa:
        raise HTTPException(status_code=400, detail=f"{perfil.nombre} no tiene datos de contacto guardados.")

    enlace = f"{notificaciones.URL_BASE}/perfil/{perfil.identificador}"
    texto = "Este es un aviso de prueba. Si lo recibiste, los avisos ya funcionan."
    resultados = []

    if destino_correo:
        ok = notificaciones.enviar_correo(
            destino_correo,
            f"Prueba de avisos · {perfil.nombre}",
            notificaciones._cuerpo_correo(perfil.nombre, "un recuerdo", "Legados Angels", texto, enlace),
            f"{texto}\n\nVer el homenaje: {enlace}",
        )
        resultados.append(("correo", destino_correo, ok))

    if destino_wa:
        ok = notificaciones.enviar_whatsapp(destino_wa, ["Legados Angels", perfil.nombre, texto, enlace])
        resultados.append(("WhatsApp", destino_wa, ok))

    enviados = [f"{canal} a {destino}" for canal, destino, ok in resultados if ok]
    fallidos = [canal for canal, _, ok in resultados if not ok]

    if not enviados:
        raise HTTPException(status_code=502, detail=f"No se pudo enviar por {' ni '.join(fallidos)}. Revisa las credenciales en Render.")

    aviso = "Enviado por " + " y ".join(enviados)
    if fallidos:
        aviso += f". Falló por {' y '.join(fallidos)}."
    return {"mensaje": aviso}


@app.get("/api/admin/respaldo")
def descargar_respaldo(request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Exporta TODA la plataforma a un archivo JSON descargable.

    Es la red de seguridad: si se pierde la base de datos, este archivo permite
    reconstruir los memoriales, con pruebas/restaura.py. Incluye las URL de
    Cloudinary, así que también sirve para saber a qué perfil pertenece cada foto
    (sin él, las imágenes quedan huérfanas en la nube y no hay forma de reasignarlas).

    OJO: el archivo lleva las huellas de las claves y los datos de contacto de las
    familias. Es un documento privado, hay que guardarlo como tal.
    """
    datos = respaldo.armar(db, _datos_familiar)
    # Hora de Colombia: el nombre del archivo lo lee el dueño, y tiene que decir
    # el día en que lo descargó. El "generado" de adentro sí queda en UTC con su Z.
    marca = ahora_colombia().strftime("%Y-%m-%d_%H%M")
    return Response(
        content=json.dumps(datos, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="respaldo-legados-{marca}.json"'},
    )


@app.get("/api/admin/moderacion")
def datos_moderacion(request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Todo el contenido que dejan los visitantes, para poder vigilarlo y borrarlo.

    Cubre los CUATRO tipos de contenido ajeno: fotos, mensajes de recuerdo,
    velas dedicadas y comentarios de fotos. Antes solo traía los dos primeros:
    un mensaje cruel en una vela no se podía borrar desde ninguna parte.
    """
    def se_modera(perfil):          # de un borrador, el panel no muestra nada: la familia no lo ha publicado
        return perfil is not None and creacion.estado_de(perfil) not in ("borrador", "borrando")

    fotos = db.query(database.FotoGaleria).all()
    mensajes = db.query(database.MensajeRecuerdo).all()
    # Solo las velas del muro (dedicadas, con nombre y mensaje). Los clics de
    # /api/encender_vela crean filas anónimas con duracion_horas=0 SOLO para
    # dejar constancia de la fecha; no llevan texto moderable y su volumen es
    # órdenes de magnitud mayor. Traerlas al panel esconde las dedicatorias
    # reales bajo cientos de tarjetas '(sin mensaje)'.
    velas = (
        db.query(database.VelaEncendida)
        .filter(database.VelaEncendida.duracion_horas > 0)
        .order_by(database.VelaEncendida.id.desc())
        .all()
    )
    comentarios = db.query(database.ComentarioFoto).order_by(database.ComentarioFoto.id.desc()).all()
    return {
        "fotos": [{"id": f.id, "url": f.url_foto, "perfil": f.perfil.nombre} for f in fotos if se_modera(f.perfil)],
        "mensajes": [{"id": m.id, "autor": m.autor, "texto": m.texto, "perfil": m.perfil.nombre} for m in mensajes if se_modera(m.perfil)],
        "velas": [
            {"id": v.id, "nombre": v.nombre, "mensaje": v.mensaje, "perfil": v.perfil.nombre,
             "fecha": v.fecha_encendida.strftime("%d/%m/%Y") if v.fecha_encendida else ""}
            for v in velas if se_modera(v.perfil)
        ],
        "comentarios": [
            {"id": c.id, "texto": c.texto, "foto_url": c.foto.url_foto, "perfil": c.foto.perfil.nombre}
            for c in comentarios if c.foto and se_modera(c.foto.perfil)
        ],
    }


@app.delete("/api/admin/eliminar_vela/{vela_id}")
def eliminar_vela(vela_id: int, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Borra una vela DEDICADA (con nombre y mensaje). No toca los clics anónimos.

    Solo se puede eliminar contenido con autor y texto — que es lo que se
    modera. Un clic anónimo de encender vela no lleva contenido, así que no
    tiene sentido "borrarlo": haría bajar el contador público '344 velas' →
    '343' sin ninguna razón visible para la familia, y ese daño no se repara.

    Cuando borramos una dedicatoria, el contador SÍ baja: la dedicatoria
    contaba como vela, y si no merecía estar tampoco merece seguir sumando.
    """
    vela = db.query(database.VelaEncendida).filter(database.VelaEncendida.id == vela_id).first()
    if not vela: raise HTTPException(status_code=404)
    if vela.duracion_horas == 0:
        raise HTTPException(status_code=400, detail="Los clics anónimos de encender vela no se moderan; solo las dedicatorias con nombre y mensaje.")
    if vela.perfil and (vela.perfil.velas or 0) > 0:
        vela.perfil.velas -= 1
    db.delete(vela)
    db.commit()
    return {"mensaje": "Vela eliminada"}


@app.delete("/api/admin/eliminar_comentario/{comentario_id}")
def eliminar_comentario(comentario_id: int, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Borra un comentario de foto desde el panel de moderación."""
    comentario = db.query(database.ComentarioFoto).filter(database.ComentarioFoto.id == comentario_id).first()
    if not comentario: raise HTTPException(status_code=404)
    db.delete(comentario)
    db.commit()
    return {"mensaje": "Comentario eliminado"}

# ==========================================
# 🎨 PREMIUM: TEMA VISUAL
# ==========================================
@app.put("/api/tema/{identificador}")
def actualizar_tema(identificador: str, datos: TemaUpdate, request: Request, db: Session = Depends(get_db)):
    temas_validos = {"noche", "atardecer", "bosque", "marmol", "jardin"}
    if datos.tema not in temas_validos:
        raise HTTPException(status_code=400, detail="Tema no válido")
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    if datos.tema != "noche":        # el de siempre lo tienen todos
        exigir_funcion(request, perfil, "temas")
    perfil.tema_visual = datos.tema
    db.commit()
    return {"mensaje": "Tema actualizado", "tema": datos.tema}

# ==========================================
# 🕯️ PREMIUM: MURO DE VELAS
# ==========================================
@app.get("/api/velas_muro/{identificador}")
def listar_velas_muro(identificador: str, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    velas_activas = []

    # Filtramos en SQL y no en Python. Este endpoint se llama en cada visita al
    # memorial, y desde que la vela simple también deja fila, recorrer la relación
    # entera significaba leer todo el historial del memorial para devolver, casi
    # siempre, un puñado de velas vigentes.
    #
    # El corte de 72 horas es seguro porque encender_vela_muro limita la duración
    # a ese máximo: ninguna vela puede seguir encendida más allá. Y duracion_horas
    # > 0 deja fuera las anónimas, que nunca se muestran acá.
    candidatas = (
        db.query(database.VelaEncendida)
          .filter(
              database.VelaEncendida.perfil_id == perfil.id,
              database.VelaEncendida.duracion_horas > 0,
              database.VelaEncendida.fecha_encendida > ahora - datetime.timedelta(hours=72),
          )
          .order_by(database.VelaEncendida.id.desc())
    )

    for v in candidatas:
        horas_transcurridas = (ahora - v.fecha_encendida).total_seconds() / 3600
        if horas_transcurridas < v.duracion_horas:
            horas_restantes = max(0, v.duracion_horas - int(horas_transcurridas))
            velas_activas.append({
                "id": v.id, "nombre": v.nombre, "mensaje": v.mensaje,
                "horas_restantes": horas_restantes,
                "duracion_horas": v.duracion_horas,
                "fecha": fecha_colombia_str(v.fecha_encendida)
            })
        if len(velas_activas) >= 24:
            break
    return {"velas": velas_activas, "total": len(velas_activas)}

@app.post("/api/velas_muro/{identificador}")
def encender_vela_muro(identificador: str, datos: VelaRequest, request: Request, tareas: BackgroundTasks, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    _freno_de_visitas(request, "vela_muro", perfil.id)
    duracion = min(72, max(1, datos.duracion_horas))
    nueva_vela = database.VelaEncendida(
        nombre=datos.nombre[:50] if datos.nombre else "Visitante Anónimo",
        mensaje=recortar_en_palabra(datos.mensaje, 150),
        duracion_horas=duracion,
        perfil_id=perfil.id
    )
    db.add(nueva_vela)
    total = perfil.velas = (perfil.velas or 0) + 1
    # Antes de guardar, por lo mismo que en dejar_mensaje.
    tareas.add_task(
        notificaciones.avisar_nuevo_recuerdo, perfil.id, "vela",
        nueva_vela.nombre, nueva_vela.mensaje or "Encendió una vela en su memoria"
    )
    registrar_interaccion(perfil, db)
    return {"mensaje": "Vela encendida", "velas_total": total}

# ==========================================
# 🗺️ PREMIUM: MAPA DEL ÚLTIMO DESCANSO
# ==========================================
@app.put("/api/mapa/{identificador}")
def actualizar_mapa(identificador: str, datos: MapaUpdate, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    exigir_funcion(request, perfil, "mapa")
    try:
        # Escrito así también rechaza "nan" e "inf", que float() acepta.
        if not (abs(float(datos.lat)) <= 90 and abs(float(datos.lng)) <= 180): raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Coordenadas inválidas")
    perfil.mapa_lat = datos.lat
    perfil.mapa_lng = datos.lng
    perfil.mapa_direccion = datos.direccion[:300] if datos.direccion else ""
    perfil.mapa_descripcion = datos.descripcion[:500] if datos.descripcion else ""
    perfil.mapa_privacidad = datos.privacidad if datos.privacidad in ("publico", "invitados", "privado") else "publico"
    db.commit()
    return {"mensaje": "Mapa actualizado"}

# ==========================================
# 🌳 PREMIUM: ÁRBOL FAMILIAR
# ==========================================
def _datos_familiar(f) -> dict:
    """Alguien del árbol, con todo lo que la familia anotó. Es la única lista de sus
    campos: la usan la página, la API, el dibujo, el cuadro impreso y el respaldo."""
    return {
        "id": f.id, "nombre": f.nombre, "relacion": f.relacion, "orden": f.orden or 0,
        "foto_url": f.foto_url or "", "memorial_id": f.memorial_id or "",
        "padre_id": f.padre_id, "pareja_id": f.pareja_id, "rama_id": f.rama_id, "otra_pareja": f.otra_pareja,
        "vive": f.vive, "nacimiento": f.nacimiento or "", "fallecimiento": f.fallecimiento or "", "nota": f.nota or "",
    }


def _familiares_en_orden(perfil) -> list:
    return [_datos_familiar(f) for f in sorted(perfil.familiares_arbol, key=lambda f: (f.orden or 0, f.id))]


_ENLACE_A_MEMORIAL = re.compile(r"(?:\S*/perfil/)?([a-zA-Z0-9_-]{1,100})/?(?:[?#]\S*)?")   # como lo lee la página


def _abiertos(db: Session, enlaces) -> set:
    """De esos enlaces, los que llevan a un homenaje que las visitas pueden ver."""
    cuales = {e: hallado.group(1) for e in set(enlaces) if e for hallado in [_ENLACE_A_MEMORIAL.fullmatch(e.strip())] if hallado}
    if not cuales:
        return set()
    filas = db.query(*_COLUMNAS_GUARDIA).filter(database.PerfilDifunto.identificador.in_(set(cuales.values()))).all()
    se_ven = {fila.identificador for fila in filas if creacion.a_la_vista(fila)}
    return {e for e, cual in cuales.items() if cual in se_ven}


def _sin_enlaces_cerrados(db: Session, familiares: list) -> list:
    """Para no llevar a nadie a una página cerrada. En la base el enlace sigue, por si vuelve a mostrarse."""
    abiertos = _abiertos(db, [f["memorial_id"] for f in familiares])
    return [f if f["memorial_id"] in abiertos else dict(f, memorial_id="") for f in familiares]


def _perfil_o_404(db: Session, identificador: str):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    return perfil


@app.get("/api/familiares/{identificador}")
def listar_familiares(identificador: str, db: Session = Depends(get_db)):
    return {"familiares": _sin_enlaces_cerrados(db, _familiares_en_orden(_perfil_o_404(db, identificador)))}


# Dónde va cada persona lo decide arbol.py, que prueba muchos acomodos y se queda
# con el mejor. La clave es el contenido y no el memorial: un cambio de la familia,
# o del propio motor, estrena dibujo solo, sin que nadie deba borrar el anterior.
_turno_dibujo = threading.Lock()
_version_motor = hashlib.sha256(open(arbol.__file__, "rb").read()).hexdigest()
MAX_DIBUJOS = 16   # por memorial y por uso: los de pantalla y los del cuadro no se desalojan entre sí
FORMAS_ARBOL = {"alto": 0.8, "ancho": 1.5}   # para el celular y para una pantalla ancha


def _componer_una_vez(db: Session, perfil_id: int, sigue_vigente=lambda: True):
    """arbol.componer para este memorial, pero lo que ya se acomodó se trae de la base.

    'sigue_vigente' dice, cuando por fin llega el turno, si alguien espera todavía el
    dibujo: quien cambia de papel tres veces seguidas solo quiere ver el último."""
    def guardado(clave):
        fila = db.query(database.DibujoArbol).filter_by(perfil_id=perfil_id, clave=clave).first()
        return json.loads(fila.contenido) if fila else None

    def componer(homenajeado, familiares, *forma, **opciones):
        # la foto, la nota y el enlace no mueven a nadie de su sitio
        familiares = [{k: v for k, v in f.items() if k not in ("foto_url", "memorial_id", "nota")} for f in familiares]
        pedido = json.dumps([_version_motor, homenajeado, familiares, forma, opciones], sort_keys=True)
        grupo = "lamina-" if len(forma) > 1 else "pantalla-"
        clave = grupo + hashlib.sha256(pedido.encode()).hexdigest()
        dibujo = guardado(clave)
        if dibujo is None:
            db.close()                 # esperar el turno y dibujar tarda: la conexión se devuelve
            with _turno_dibujo:        # de a uno: dos visitas a la vez no lo calculan dos veces
                dibujo = guardado(clave)
                if dibujo is None:
                    if not sigue_vigente():
                        raise HTTPException(status_code=503, headers={"Retry-After": "2"},
                                            detail="Ya se pidió otra vista más nueva. Toca otra vez si no aparece.")
                    db.close()
                    contenido = json.dumps(arbol.componer(homenajeado, familiares, *forma, **opciones), ensure_ascii=False)
                    dibujo = json.loads(contenido)
                    db.add(database.DibujoArbol(perfil_id=perfil_id, clave=clave, contenido=contenido))
                    viejos = (db.query(database.DibujoArbol).filter_by(perfil_id=perfil_id)
                                .filter(database.DibujoArbol.clave.startswith(grupo))
                                .order_by(database.DibujoArbol.id.desc()).offset(MAX_DIBUJOS - 1).all())
                    for viejo in viejos:
                        db.delete(viejo)
                    db.commit()
        return dibujo
    return componer


def _anios_de_una_vida(fechas: str) -> str:
    """"12 de marzo de 1948 - 3 de junio de 2023" pasa a "1948 – 2023"; si no hay dos años, queda igual."""
    anios = re.findall(r"(?<!\d)(?:1[5-9]|20)\d\d(?!\d)", fechas)
    return f"{anios[0]} – {anios[-1]}" if len(anios) > 1 else fechas


def _segun_quien_lo_hizo(perfil) -> dict:
    """Los de familia no llevan «Q.E.P.D.». Va como opción del dibujo, así ninguno guardado se repite en el otro."""
    return {"qepd": False} if perfil.creado_por == "familia" else {}


def _dibujo_de_pantalla(db: Session, perfil, familiares: list, forma: str) -> dict:
    fechas, opciones = _anios_de_una_vida((perfil.fechas or "").strip()), _segun_quien_lo_hizo(perfil)
    homenajeado = {"nombre": (perfil.nombre or "").strip(),
                   "fechas": " · ".join(x for x in (fechas, "" if opciones else "Q.E.P.D.") if x)}
    # Una familia pequeña se arma más angosta en el celular: así se ve entera, sin moverla.
    proporcion = 0.6 if forma == "alto" and len(familiares) <= 12 else FORMAS_ARBOL[forma]
    return _componer_una_vez(db, perfil.id)(homenajeado, familiares, proporcion, **opciones)


def _adelantar_dibujo(identificador: str, forma: str):
    """Deja listo el dibujo de la otra pantalla, ya con la respuesta entregada."""
    with database.SessionLocal() as db:
        perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
        if perfil:
            _dibujo_de_pantalla(db, perfil, _familiares_en_orden(perfil), forma)


@app.get("/api/arbol/{identificador}")
def dibujar_arbol(identificador: str, tareas: BackgroundTasks, response: Response, forma: str = "alto", db: Session = Depends(get_db)):
    """El árbol ya acomodado: dónde va cada retrato, cada texto y cada línea."""
    perfil = _perfil_o_404(db, identificador)
    familiares = _sin_enlaces_cerrados(db, _familiares_en_orden(perfil))
    foto = retrato(perfil.foto_perfil, 400)
    if familiares:
        forma = forma if forma in FORMAS_ARBOL else "alto"
        dibujo = _dibujo_de_pantalla(db, perfil, familiares, forma)
        tareas.add_task(_adelantar_dibujo, identificador, "ancho" if forma == "alto" else "alto")
        db.close()                     # si no, la conexión sigue ocupada mientras se adelanta el otro
    else:
        dibujo = None
    for f in familiares:
        f["retrato"] = retrato(f["foto_url"], 240)
    response.headers["Cache-Control"] = "no-store"
    return {"dibujo": dibujo, "familiares": familiares, "retrato": foto}


def _pareja_anotada(db: Session, familiar):
    """La otra mitad de la pareja, esté anotada en esta persona o en la otra."""
    if familiar.pareja_id:
        return db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == familiar.pareja_id).first()
    return (db.query(database.FamiliarArbol).filter(database.FamiliarArbol.pareja_id == familiar.id)
              .order_by(database.FamiliarArbol.orden, database.FamiliarArbol.id).first() if familiar.id else None)


def _se_lee(texto: str) -> bool:
    """Falso si solo trae espacios o caracteres que no se ven, como los que se cuelan al pegar."""
    return any(unicodedata.category(c)[0] in "LNPS" for c in texto)


def _mismo_nombre(texto: str) -> str:
    """El nombre sin tildes, mayúsculas ni espacios de más, para saber si dos son el mismo."""
    plano = unicodedata.normalize("NFD", texto or "").casefold()
    return " ".join("".join(c for c in plano if unicodedata.category(c) not in ("Mn", "Cf")).split())


def _revisar_enlace(db: Session, guardado: str, nuevo: str) -> str:
    """El enlace a otro homenaje que queda anotado. Uno nuevo tiene que llevar a donde la gente pueda entrar."""
    if nuevo == guardado:
        return guardado
    if not nuevo:
        # Si el otro está cerrado, al formulario le llegó en blanco: nadie pidió quitarlo.
        return guardado if guardado and not _abiertos(db, [guardado]) else ""
    if not _abiertos(db, [nuevo]):
        raise _mal("No encontramos ese homenaje.")
    return nuevo


def _anotar_familiar(db: Session, familiar, datos: FamiliarRequest, perfil):
    """Pasa a la fila lo que mandó la familia, y solo eso.

    Un formulario viejo abierto en otro celular no conoce los vínculos ni las
    fechas: si lo que falta se tomara como vacío, corregir una tilde desde ahí
    desarmaría el árbol."""
    mandados = datos.model_fields_set
    nombre = datos.nombre.strip()
    # Un nombre que ya venía más largo se deja quieto: corregir otra cosa no lo recorta.
    if nombre != (familiar.nombre or "").strip():
        if len(nombre) > 80:
            raise HTTPException(status_code=400, detail="El nombre es muy largo: caben 80 letras.")
        familiar.nombre = nombre
    familiar.relacion = datos.relacion.strip()[:60]
    if not _se_lee(familiar.nombre or "") or not _se_lee(familiar.relacion):
        raise HTTPException(status_code=400, detail="Escribe el nombre y elige la relación.")
    for campo, largo in (("foto_url", 500), ("memorial_id", 100), ("nacimiento", 40), ("fallecimiento", 40), ("nota", 280)):
        if campo in mandados:
            valor = getattr(datos, campo).strip()
            # Una dirección cortada no abre nada, y la familia creería que la foto quedó puesta.
            if campo in ("foto_url", "memorial_id") and len(valor) > largo:
                raise HTTPException(status_code=400, detail="El enlace de la foto es demasiado largo. Súbela con el botón de la cámara." if campo == "foto_url"
                                    else "El identificador del memorial es demasiado largo.")
            if campo == "memorial_id":
                valor = _revisar_enlace(db, familiar.memorial_id or "", valor)
            # En los de familia, solo una foto que ella subió, para esa persona o a su galería: con otra dirección cualquiera, cada visita la pediría a un sitio ajeno.
            if (campo == "foto_url" and valor and valor != familiar.foto_url and perfil is not None
                    and perfil.creado_por == "familia" and not subidas.esta_en(valor, subidas.carpeta_de(perfil))):
                raise _mal(NO_SE_LEYO)
            setattr(familiar, campo, valor[:largo])
    if "orden" in mandados:
        familiar.orden = datos.orden
    for campo in ("vive", "otra_pareja"):
        if campo in mandados:
            valor = getattr(datos, campo)
            setattr(familiar, campo, None if valor is None else int(valor))
    for campo in ("padre_id", "rama_id"):
        if campo in mandados:
            setattr(familiar, campo, _vinculo_valido(db, familiar, campo, getattr(datos, campo)))
    if "pareja_id" in mandados:
        nueva, antes = _vinculo_valido(db, familiar, "pareja_id", datos.pareja_id), _pareja_anotada(db, familiar)
        if (antes.id if antes else None) != nueva:
            if antes and antes.pareja_id == familiar.id:
                antes.pareja_id = None       # estaba anotada al otro lado: se corrige donde está
            familiar.pareja_id = nueva


# De a uno: con dos peticiones a la vez, ninguna ve todavía a quien está guardando la otra.
_turno_agregar = threading.Lock()
MAX_FAMILIARES = 200


@app.post("/api/familiar/{identificador}")
def agregar_familiar(identificador: str, datos: FamiliarRequest, request: Request, db: Session = Depends(get_db)):
    perfil = _perfil_o_404(db, identificador)
    validar_pin_o_admin(request, perfil)
    with _turno_agregar:
        familia = db.query(database.FamiliarArbol).filter(database.FamiliarArbol.perfil_id == perfil.id).all()
        # Un doble toque, una respuesta que no llegó o dos teléfonos a la vez no pueden
        # repetir a nadie. Si de verdad son dos con el mismo nombre, la familia lo confirma.
        if not datos.es_otra:
            clave = (_mismo_nombre(datos.nombre), _mismo_nombre(datos.relacion))
            for ya in familia:
                if (_mismo_nombre(ya.nombre), _mismo_nombre(ya.relacion)) == clave:
                    raise HTTPException(status_code=409, detail=f"{ya.nombre} ya está en el árbol con ese parentesco.")
        if len(familia) >= MAX_FAMILIARES:
            raise HTTPException(status_code=400, detail=f"Este árbol ya tiene {MAX_FAMILIARES} personas, que es el máximo.")
        nuevo = database.FamiliarArbol(perfil_id=perfil.id, orden=0, foto_url="", memorial_id="",
                                       nacimiento="", fallecimiento="", nota="")
        _anotar_familiar(db, nuevo, datos, perfil)
        db.add(nuevo)
        db.commit()
    db.refresh(nuevo)
    return {"id": nuevo.id, "mensaje": "Familiar agregado"}


def _vinculo_valido(db: Session, familiar, campo: str, vinculo_id) -> Optional[int]:
    """Comprueba que un vínculo se pueda guardar, o responde 400.

    OTRO MEMORIAL. Sin esta comprobación, alguien con el PIN de su memorial podría
    colgar a una persona del árbol de otra familia, y como el árbol es público, ese
    nombre y esa foto aparecerían en una página ajena.

    PARENTESCO. Una nieta puede ser hija de una hija, no de una tía. Esto también
    impide los círculos: cada quien solo cuelga de la generación de arriba.
    """
    if not vinculo_id:
        return None
    otro = db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == vinculo_id).first()
    if not otro or otro.perfil_id != familiar.perfil_id:
        raise HTTPException(status_code=400, detail="Esa persona no está en este árbol.")
    if otro.id == familiar.id or not arbol.vinculo_permitido(campo, familiar.relacion, otro.relacion):
        raise HTTPException(status_code=400, detail=f"Ese vínculo con {otro.nombre} no corresponde al parentesco.")
    return otro.id


@app.post("/api/familiar/foto/{identificador}")
async def subir_foto_familiar(identificador: str, request: Request, archivo: UploadFile = File(...)):
    """Sube la foto de un familiar y devuelve su URL. NO la mete a la galería.

    La galería es la vida del difunto, no un directorio de parientes: si la foto
    de una nieta apareciera entre sus recuerdos, el memorial dejaría de ser suyo.
    Por eso va a su propia carpeta y solo se devuelve el enlace, que el árbol
    guarda en foto_url.

    Existe porque el selector solo ofrecía fotos ya subidas, y las caras de los
    familiares no están ahí: quien arma el árbol las tiene en el teléfono."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _freno_de_fotos(request, 1)
    carpeta = quien["carpeta"] + "/familiares"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=False, hasta=hasta)
            # Todavía no es de nadie: aquí solo se comprueba que el homenaje siga.
            respuesta = await subidas.asentar(quien, [guardada], lambda db, perfil: ({"url": guardada["url"]}, []))
            if not guardada["nuevo"]:
                await subidas.deshacer(quien, guardada)     # ya se había subido: no gasta otro cupo
            return respuesta
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la foto de un familiar: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


@app.put("/api/familiar/{familiar_id}")
def editar_familiar(familiar_id: int, datos: FamiliarRequest, request: Request, db: Session = Depends(get_db)):
    """Corregir un familiar ya agregado, en vez de borrarlo y volver a escribirlo.

    Faltaba: solo se podía listar, agregar y eliminar. Arreglar una foto o un
    nombre mal escrito obligaba a borrar a la persona del árbol y volver a
    crearla, lo cual además le cambia el orden."""
    familiar = db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == familiar_id).first()
    if not familiar: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, familiar.perfil)
    # Una fila sin homenaje solo la toca el panel, y no se sabe en qué carpeta está su foto.
    vieja, carpeta = familiar.foto_url, subidas.carpeta_de(familiar.perfil) if familiar.perfil else ""
    _anotar_familiar(db, familiar, datos, familiar.perfil)
    db.commit()
    if carpeta:
        subidas.borrar_si_nadie_la_usa(vieja, carpeta)     # si no cambió, todavía la usa y no se borra
    return {"mensaje": "Familiar actualizado"}

@app.delete("/api/familiar/{familiar_id}")
def eliminar_familiar(familiar_id: int, request: Request, db: Session = Depends(get_db)):
    familiar = db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == familiar_id).first()
    if not familiar: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, familiar.perfil)

    # Quienes estaban unidos a esta persona siguen en el árbol: solo se suelta el
    # vínculo. Si no, apuntarían a alguien que ya no existe.
    sueltos = 0
    for campo in ("padre_id", "pareja_id", "rama_id"):
        columna = getattr(database.FamiliarArbol, campo)
        for otro in db.query(database.FamiliarArbol).filter(columna == familiar.id).all():
            setattr(otro, campo, None)
            sueltos += 1

    vieja, carpeta = familiar.foto_url, subidas.carpeta_de(familiar.perfil) if familiar.perfil else ""
    db.delete(familiar)
    db.commit()
    if carpeta:
        subidas.borrar_si_nadie_la_usa(vieja, carpeta)
    return {"mensaje": "Familiar eliminado", "vinculos_sueltos": sueltos}


# ==========================================
# 🖼️ EL ÁRBOL COMO CUADRO PARA IMPRIMIR
# arbol.py acomoda a la familia, cuadro.py la pone en el papel, y aquí se juntan
# con los datos del memorial y las fotos.
# ==========================================
def _memorial_para_cuadro(perfil) -> dict:
    return {
        "identificador": perfil.identificador, "nombre": (perfil.nombre or "").strip(),
        "fechas": (perfil.fechas or "").strip(), "frase": (perfil.en_memoria_de or "").strip(),
        "foto": perfil.foto_perfil or "",
    }


@app.get("/arbol/{identificador}/cuadro", response_class=HTMLResponse)
def ver_cuadro(identificador: str, request: Request, db: Session = Depends(get_db)):
    perfil = _perfil_o_404(db, identificador)
    if not planes.puede(perfil, "arbol_pdf") and not _es_admin(request):
        return RedirectResponse(f"/perfil/{perfil.identificador}", status_code=302)
    memorial = _memorial_para_cuadro(perfil)
    return templates.TemplateResponse("cuadro.html", {
        "request": request, "identificador": perfil.identificador, "nombre": memorial["nombre"], "frase": memorial["frase"],
        "papeles": cuadro.PAPELES, "fondos": cuadro.FONDOS, "op": cuadro.opciones(request.query_params, memorial),
        "hay_personas": bool(perfil.familiares_arbol),
    })


_ultima_vista = {}   # (visitante, memorial) -> su petición más reciente


@app.get("/api/cuadro/{identificador}/vista")
def vista_del_cuadro(identificador: str, request: Request, db: Session = Depends(get_db)):
    rate_limit_check(request, "cuadro_vista", max_calls=60)
    perfil = _perfil_o_404(db, identificador)
    exigir_funcion(request, perfil, "arbol_pdf")
    memorial = _memorial_para_cuadro(perfil)
    quien, yo = (_ip_cliente(request), perfil.id), object()
    if len(_ultima_vista) > 500:
        _ultima_vista.clear()
    _ultima_vista[quien] = yo
    pagina = cuadro.compone_pagina(memorial, _familiares_en_orden(perfil), cuadro.opciones(request.query_params, memorial),
                                   componer=partial(_componer_una_vez(db, perfil.id, lambda: _ultima_vista.get(quien, yo) is yo),
                                                    **_segun_quien_lo_hizo(perfil)))
    medida = lambda mm: f"{mm / 10:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return JSONResponse({
        "svg": cuadro.a_svg(pagina, foto=lambda url, px: retrato(url, 480)), "avisos": pagina["avisos"],
        "medidas_texto": f"{medida(pagina['ancho'])} × {medida(pagina['alto'])} cm",
    }, headers={"Cache-Control": "no-store"})


MAX_PESO_FOTO = 10 * 1024 * 1024
PLAZO_FOTO = 12     # segundos para una
PLAZO_FOTOS = 30    # y para todas las de un cuadro


def _es_sitio_publico(url: str) -> bool:
    """La dirección de una foto la escribe la familia: que no sirva para que el
    servidor visite por ella su propia red."""
    partes = urlsplit(url)
    if partes.scheme != "https" or not partes.hostname or partes.port not in (None, 443):
        return False
    try:
        return all(ipaddress.ip_address(d[4][0].split("%")[0]).is_global
                   for d in socket.getaddrinfo(partes.hostname, 443, proto=socket.IPPROTO_TCP))
    except (OSError, ValueError):
        return False


@lru_cache(maxsize=1)
def _tls():
    """Los certificados se leen una sola vez: leerlos para cada foto gastaba el plazo de las familias grandes."""
    return httpx.create_ssl_context()


def _traer_foto(url: str, px: int) -> Optional[bytes]:
    """La foto en tamaño de impresión, o None: en ese caso el cuadro deja las iniciales."""
    direccion = re.sub(r"^http://", "https://", retrato(url, px, para_papel=True))
    limite = time.monotonic() + PLAZO_FOTO
    try:
        with httpx.Client(verify=_tls(), timeout=6.0, follow_redirects=False) as cliente:
            for _ in range(3):
                if not _es_sitio_publico(direccion):
                    return None
                # Sin comprimir: una respuesta pequeña podría inflarse hasta llenar la memoria.
                with cliente.stream("GET", direccion, headers={"Accept-Encoding": "identity"}) as r:
                    if r.is_redirect:
                        direccion = urljoin(direccion, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200 or r.headers.get("content-encoding", "identity") != "identity":
                        return None
                    contenido = bytearray()
                    for pedazo in r.iter_raw():
                        contenido += pedazo
                        if len(contenido) > MAX_PESO_FOTO or time.monotonic() > limite:
                            return None
                    return bytes(contenido)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        print(f"Foto del cuadro sin bajar: {type(e).__name__}")
    return None


# La página pide el PDF, espera a que esté y después abre el mismo enlace: por eso
# se guarda un rato. Caben pocos porque cada uno pesa varios megas.
_cuadros_listos = OrderedDict()
MAX_CUADROS = 6
MAX_PESO_CUADROS = 60 * 1024 * 1024
VIDA_CUADRO = 600   # segundos
# Las fotos de una familia pueden tardar: mientras llegan, otras dos pueden hacer el suyo.
# Escribir el PDF es rápido y gasta memoria, y eso sí va de a uno.
_puestos_cuadro = threading.BoundedSemaphore(3)
_turno_cuadro = threading.Lock()


def _hacer_cuadro(pagina: dict) -> tuple:
    """(PDF, lo que la familia debe saber de sus fotos antes de imprimirlo)."""
    fotos, faltan, chicas = cuadro.reune_fotos(pagina, _traer_foto, PLAZO_FOTOS)
    resumen = lambda nombres: {"nombres": [n[:40] for n in nombres[:3]], "total": len(nombres)}
    with _turno_cuadro:
        return cuadro.a_pdf(pagina, fotos), json.dumps({"faltan": resumen(faltan), "chicas": resumen(chicas)})


@app.get("/api/cuadro/{identificador}/pdf")
def descargar_cuadro(identificador: str, request: Request, db: Session = Depends(get_db)):
    perfil = _perfil_o_404(db, identificador)
    exigir_funcion(request, perfil, "arbol_pdf")
    memorial, familiares = _memorial_para_cuadro(perfil), _familiares_en_orden(perfil)
    op = cuadro.opciones(request.query_params, memorial)
    # Con otro "intento" se vuelven a buscar las fotos que no llegaron.
    intento = request.query_params.get("intento", "")[:20]
    clave = hashlib.sha256(json.dumps([memorial, familiares, op, intento], sort_keys=True).encode()).hexdigest()

    def guardado():
        hecho = _cuadros_listos.get(clave)
        return hecho[1:] if hecho and time.time() - hecho[0] < VIDA_CUADRO else None

    hecho = guardado()
    if hecho is None:
        rate_limit_check(request, "cuadro_pdf", max_calls=12, window=600)
        pagina = cuadro.compone_pagina(memorial, familiares, op, componer=partial(
            _componer_una_vez(db, perfil.id), **_segun_quien_lo_hizo(perfil)))
        db.close()                     # lo que sigue tarda y ya no necesita la base de datos
        if not _puestos_cuadro.acquire(timeout=15):
            raise HTTPException(status_code=503, headers={"Retry-After": "30"},
                                detail="Se están preparando varios cuadros a la vez. Espera medio minuto y toca otra vez.")
        try:
            hecho = guardado() or _hacer_cuadro(pagina)
        except cuadro.FaltanLetras:
            raise HTTPException(status_code=503, detail="El cuadro todavía no se puede descargar. Inténtalo más tarde.")
        finally:
            _puestos_cuadro.release()
        with _turno_cuadro:
            _cuadros_listos[clave] = (time.time(), *hecho)
            while len(_cuadros_listos) > 1 and (len(_cuadros_listos) > MAX_CUADROS
                                                or sum(len(c[1]) for c in _cuadros_listos.values()) > MAX_PESO_CUADROS):
                _cuadros_listos.popitem(last=False)
    pdf, sobre_las_fotos = hecho
    llano = unicodedata.normalize("NFKD", memorial["nombre"]).encode("ascii", "ignore").decode().lower()
    archivo = "-".join(["arbol-familiar"] + re.findall(r"[a-z0-9]+", llano))[:90]
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{archivo}.pdf"', "Cache-Control": "private, max-age=600",
        "X-Fotos": sobre_las_fotos})


# ------------------------------------------------------------------
# LATIDO PARA EL DESPERTADOR
# Render apaga el servicio gratuito tras 15 minutos sin visitas. Para que no lo
# apague, el servicio se visita a sí mismo aquí (ver _mantenerse_despierto). No
# toca la base de datos ni cuenta como visita de ningún memorial: solo confirma
# que el proceso está vivo y respondiendo.
# ------------------------------------------------------------------
@app.get("/salud", include_in_schema=False)
@app.head("/salud", include_in_schema=False)
async def salud():
    return {"ok": True}


def _poner_al_dia():
    """Lo que les falta a los memoriales de antes: su PIN en huella y el código de su placa."""
    migrar_pines_a_huella()
    try:
        creacion.poner_codigos()
    except Exception as e:
        print(f"Aviso: no se pusieron los códigos de las placas ({type(e).__name__}).", flush=True)


@app.on_event("startup")
def _lanzar_migracion_pines():
    """Último paso del arranque, en segundo plano: dejar de tener PINes en claro."""
    threading.Thread(target=_poner_al_dia, name="migrar-pines", daemon=True).start()


@app.on_event("startup")
def _lanzar_limpieza():
    """Borra lo que ya cumplió su fecha. Se lanza aquí y no al importar, para que una prueba no la despierte."""
    threading.Thread(target=creacion.limpiar_siempre, name="limpieza", daemon=True).start()


ENTRE_VISITAS = 600        # segundos; Render apaga a los 900
SI_NO_RESPONDE = 60


def _mantenerse_despierto(direccion: str):
    """Visita /salud por la dirección pública, para que Render vea tráfico.

    Tiene que ser la pública: una petición a localhost no pasa por Render y no
    cuenta. Solo evita que se duerma; si ya está dormido no hay quien visite, y
    ahí lo despiertan .github/workflows/mantener-despierto.yml o quien entre.
    """
    espera = ENTRE_VISITAS
    while True:
        time.sleep(espera)
        try:
            httpx.get(f"{direccion}/salud", timeout=30).raise_for_status()
            espera = ENTRE_VISITAS
        except Exception as error:
            print(f"  Despertador: la visita propia no llegó ({type(error).__name__}). Se repite en un minuto.")
            espera = SI_NO_RESPONDE


@app.on_event("startup")
def _lanzar_visita_propia():
    direccion = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")    # la pone Render; en otro equipo no existe
    if direccion:
        threading.Thread(target=_mantenerse_despierto, args=(direccion,), name="despertador", daemon=True).start()
