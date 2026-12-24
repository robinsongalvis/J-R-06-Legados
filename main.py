from fastapi import FastAPI, Request, Depends, HTTPException, File, UploadFile, Response, BackgroundTasks
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import io # <-- LA PIEZA CLAVE PARA QUE CLOUDINARY ACEPTE LOS ARCHIVOS
from sqlalchemy.orm import Session, selectinload
from pydantic import BaseModel
import datetime
import os
import socket
from typing import List, Optional
import re
import hashlib
import hmac
import secrets
import threading
import json
import base64
import time
import ipaddress
import unicodedata
import zlib
from collections import OrderedDict, defaultdict
from functools import lru_cache
from urllib.parse import urljoin, urlsplit
import httpx
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as ErrorHTTP
from fastapi.exception_handlers import http_exception_handler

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
import cloudinary.uploader
from PIL import Image, ImageOps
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
import cuadro
import database
import notificaciones

app = FastAPI(title="Memorial Digital QR")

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
    clave = (guardado, hashlib.sha256(str(pin).encode("utf-8")).hexdigest())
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
    """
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

def validar_pin_o_admin(request: Request, perfil):
    """Permite acceso si es admin autenticado O si tiene el PIN familiar correcto."""
    if _es_admin(request):
        return  # Admin autenticado, acceso permitido
    # Mismo freno por IP que el inicio de sesión (/api/verificar_pin), con el
    # mismo alcance: una IP bloqueada ahí también lo está aquí, y recibe el 429
    # ANTES de que se calcule ninguna huella.
    alcance = f"pin:{perfil.identificador}"
    verificar_bloqueo(request, alcance)
    acierto = verificar_pin_familiar(request.headers.get("x-family-pin", ""), perfil)
    # Comparar tarda: entre tanto pudieron fallar otros intentos lanzados a la vez, y
    # quien ya agotó los suyos no se entera de si este era el bueno.
    verificar_bloqueo(request, alcance)
    if not acierto:
        registrar_fallo(request, alcance)
        raise HTTPException(status_code=403, detail="PIN familiar requerido o incorrecto")
    limpiar_intentos(request, alcance)


def exigir_pin_o_admin(request: Request, perfil):
    """Igual que validar_pin_o_admin, pero para elementos sueltos (una foto, un
    mensaje) a los que se llega por su id numérico.

    Antes se escribía `if foto.perfil: validar_pin_o_admin(...)`, así que un
    elemento sin perfil asociado se podía borrar SIN ninguna credencial. Aquí la
    ausencia de perfil deniega en vez de permitir: solo el admin puede tocar
    huérfanos.
    """
    if _es_admin(request):
        return
    if perfil is None:
        raise HTTPException(status_code=403, detail="Elemento sin memorial asociado: solo el administrador puede modificarlo.")
    validar_pin_o_admin(request, perfil)

# ==========================================
# ⏱️ RATE LIMITER IN-MEMORY (MVP)
# Para producción multi-instancia usar Redis.
# ==========================================
_rate_store = defaultdict(list)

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
    key = f"{_ip_cliente(request)}:{endpoint}"
    now = time.time()
    _rate_store[key] = [t for t in _rate_store[key] if now - t < window]
    if len(_rate_store[key]) >= max_calls:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes. Intenta más tarde.")
    _rate_store[key].append(now)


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
    es_memorial = ruta.startswith(("/perfil", "/generar_qr", "/arbol"))
    return templates.TemplateResponse(
        "no_encontrado.html", {"request": request, "es_memorial": es_memorial}, status_code=404)


@app.exception_handler(ErrorHTTP)
async def responder_error_http(request: Request, error: ErrorHTTP):
    """Un 404 abierto en el navegador recibe una página; todo lo demás, JSON.

    La diferencia la hace el encabezado Accept: al abrir un enlace el navegador
    pide text/html, mientras que los fetch() de las plantillas piden */* y
    esperan el JSON de siempre."""
    abre_una_pagina = (request.method == "GET"
                       and "text/html" in request.headers.get("accept", "")
                       and not request.url.path.startswith(("/api/", "/static/")))
    if error.status_code == 404 and abre_una_pagina:
        return pagina_no_encontrada(request)
    return await http_exception_handler(request, error)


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

def url_publica(request: Request) -> str:
    """La URL de esta página, sin parámetros y en https.

    Render termina el TLS en su proxy, así que la petición puede llegar como http
    y una vista previa con og:url en http sobre una página https se ve sospechosa.
    """
    url = str(request.url).split("?")[0]
    if url.startswith("http://") and not any(h in url for h in ("localhost", "127.0.0.1")):
        url = "https://" + url[len("http://"):]
    return url


@app.get("/", response_class=HTMLResponse)
async def inicio(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})
# --- MODELOS DE DATOS ---
class PerfilDatos(BaseModel):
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

class GestionUpdate(BaseModel):
    contacto_nombre: str = ""
    contacto_telefono: str = ""
    contacto_email: str = ""
    estado_pago: str = "pendiente"
    notas_internas: str = ""

class MensajeNuevo(BaseModel):
    autor: str
    texto: str

class MomentoNuevo(BaseModel):
    anio: str
    titulo: str
    descripcion: str

class PinRequest(BaseModel):
    pin: str

class DatosIA(BaseModel):
    datos_clave: str

class DatosHomenaje(BaseModel):
    perfil_nombre: str
    parentezco_o_anecdota: str

class ComentarioNuevo(BaseModel):
    texto: str

class AdminLogin(BaseModel):
    password: str

class PinUpdate(BaseModel):
    nuevo_pin: str

class TemaUpdate(BaseModel):
    tema: str

class VelaRequest(BaseModel):
    nombre: str = "Visitante Anónimo"
    mensaje: str = ""
    duracion_horas: int = 24

class MapaUpdate(BaseModel):
    lat: str
    lng: str
    direccion: str = ""
    descripcion: str = ""
    privacidad: str = "publico"

class FamiliarRequest(BaseModel):
    """Alguien del árbol. Al editar, lo que no se manda se queda como estaba."""
    nombre: str
    relacion: str                          # relativa a la persona homenajeada
    foto_url: str = ""
    memorial_id: str = ""
    orden: int = 0
    # Por dónde pasa el parentesco. None = no se sabe. Ver database.FamiliarArbol.
    padre_id: Optional[int] = None
    pareja_id: Optional[int] = None
    rama_id: Optional[int] = None
    otra_pareja: Optional[bool] = None
    vive: Optional[bool] = None
    nacimiento: str = ""
    fallecimiento: str = ""
    nota: str = ""
    # La familia confirmó que es otra persona con el mismo nombre y parentesco.
    es_otra: bool = False

def get_db():
    db = database.SessionLocal()
    try: yield db
    finally: db.close()

# --- COMPRESOR MÁGICO REPARADO PARA CLOUDINARY ---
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


def comprimir_imagen(file_content):
    enorme = None
    try:
        img = Image.open(io.BytesIO(file_content))
        # Una foto de 50 o 108 megapíxeles abierta entera agota la memoria del servidor y tumba el sitio.
        # La de celular se lee ya reducida. Las que solo se pueden abrir enteras, si son enormes, van sin abrir.
        if img.format in ("JPEG", "MPO") and "progressive" not in img.info:   # MPO: el JPEG con vista previa de varios celulares
            veces = max(img.size) / 2400
            img.draft(None, tuple(max(1, int(lado / veces)) for lado in img.size))
        if img.width * img.height > (cuadro.MEGAPIXELES_WEBP if img.format == "WEBP" else cuadro.MEGAPIXELES_ENTERA) * 1e6:
            enorme = img
            raise ValueError("demasiado grande para abrirla: %d x %d" % img.size)
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "P"): img = img.convert("RGB")
        img.thumbnail((1600, 1600)) 
        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", optimize=True, quality=80)
        buffer.seek(0)
        return buffer # Empaque perfecto para Cloudinary
    except Exception as e:
        print(f"Aviso en compresión: {e}")
        return io.BytesIO(quitar_lugar(file_content, enorme) if enorme else file_content)

def borrar_de_cloudinary(url: str):
    """Borra de Cloudinary el archivo al que apunta una URL nuestra.

    Existe porque al reemplazar la foto de perfil, las portadas o el audio, el
    archivo anterior quedaba huérfano en la nube para siempre: la cuota gratuita
    se iba llenando de fotos que ya nadie puede ver.

    Se llama SIEMPRE después de que el reemplazo nuevo ya subió y quedó guardado
    en la base de datos — si esta limpieza falla, lo único que pasa es que queda
    un huérfano más (como hasta ahora); jamás puede costarle una foto a una
    familia. Por eso también se traga cualquier error, dejando registro.
    """
    if not url or "res.cloudinary.com" not in url or "/memoriales/" not in url:
        return  # Placeholder externo (Unsplash, Pixabay) o vacío: no es nuestro

    try:
        # De .../image/upload/v123/memoriales/demo/perfiles/abc.jpg
        # el public_id es memoriales/demo/perfiles/abc (sin extensión).
        partes = url.split("/")
        public_id = "/".join(partes[partes.index("memoriales"):]).rsplit(".", 1)[0]
        # El tipo va en la propia URL: audio y video viven bajo /video/upload/.
        tipo = "video" if "/video/upload/" in url else "image"
        cloudinary.uploader.destroy(public_id, resource_type=tipo)
    except Exception as e:
        print(f"Aviso: no se pudo limpiar el archivo anterior de Cloudinary ({url[:80]}): {e}")


def registrar_interaccion(perfil, db):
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

@app.post("/api/generar_biografia")
async def generar_biografia(datos: DatosIA, request: Request):
    rate_limit_check(request, "generar_ia", max_calls=5, window=60)
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            url_modelos = f"https://generativelanguage.googleapis.com/v1beta/models?key={API_KEY_GEMINI}"
            res_modelos = await client.get(url_modelos)
            if res_modelos.status_code != 200: raise HTTPException(status_code=500, detail="Error API Key")
            lista_modelos = res_modelos.json().get("models", [])
            modelo_elegido = next((m.get("name") for m in lista_modelos if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m.get("name", "").lower()), None)
            if not modelo_elegido: raise HTTPException(status_code=500, detail="Sin modelos")
            instruccion = f"Actúa como un escritor profesional especializado en homenajes y obituarios. Redacta una biografía breve, respetuosa, poética y muy emotiva para un memorial digital basada en estos datos: '{datos.datos_clave}'. No uses lenguaje robótico ni frases cliché. Hazlo sonar humano, reconfortante y divide el texto en 2 o 3 párrafos cortos. No pongas título." + SOLO_LO_CONTADO
            url_generar = f"https://generativelanguage.googleapis.com/v1beta/{modelo_elegido}:generateContent?key={API_KEY_GEMINI}"
            respuesta = await client.post(url_generar, headers={'Content-Type': 'application/json'}, json={"contents": [{"parts": [{"text": instruccion}]}]})
            if respuesta.status_code != 200: raise HTTPException(status_code=500, detail="Error de Google")
            return {"biografia": respuesta.json()['candidates'][0]['content']['parts'][0]['text']}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error general de la IA")

@app.post("/api/generar_homenaje")
async def generar_homenaje(datos: DatosHomenaje, request: Request):
    rate_limit_check(request, "generar_ia", max_calls=5, window=60)
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            url_modelos = f"https://generativelanguage.googleapis.com/v1beta/models?key={API_KEY_GEMINI}"
            res_modelos = await client.get(url_modelos)
            if res_modelos.status_code != 200: raise HTTPException(status_code=500, detail="Error API Key")
            lista_modelos = res_modelos.json().get("models", [])
            modelo_elegido = next((m.get("name") for m in lista_modelos if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m.get("name", "").lower()), None)
            if not modelo_elegido: raise HTTPException(status_code=500, detail="Sin modelos")
            instruccion = f"Escribe o redacta un hermoso y breve mensaje de condolencia o recuerdo para la persona fallecida '{datos.perfil_nombre}'. Mi relación o anécdota con él/ella es la siguiente: '{datos.parentezco_o_anecdota}'. Quiero publicarlo en su libro de recuerdos (Guestbook). Que el mensaje sea corto (máximo 40 palabras), poético, profundamente empático y cálido, en primera persona hacia él o ella. Omite saludos o despedidas largas. Entrega sólo el texto final sin comillas ni aclaraciones." + SOLO_LO_CONTADO
            url_generar = f"https://generativelanguage.googleapis.com/v1beta/{modelo_elegido}:generateContent?key={API_KEY_GEMINI}"
            respuesta = await client.post(url_generar, headers={'Content-Type': 'application/json'}, json={"contents": [{"parts": [{"text": instruccion}]}]})
            if respuesta.status_code != 200: raise HTTPException(status_code=500, detail="Error de Google")
            texto_generado = respuesta.json()['candidates'][0]['content']['parts'][0]['text'].strip().replace('"', '')
            return {"homenaje": recortar_en_palabra(texto_generado, LARGO_RECUERDO)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error general de la IA")

@app.post("/api/verificar_pin/{identificador}")
def verificar_pin(identificador: str, req: PinRequest, request: Request, db: Session = Depends(get_db)):
    alcance = f"pin:{identificador}"
    verificar_bloqueo(request, alcance)

    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)

    acierto = verificar_pin_familiar(req.pin, perfil)
    verificar_bloqueo(request, alcance)     # ver validar_pin_o_admin
    if acierto:
        limpiar_intentos(request, alcance)
        return {"success": True}

    registrar_fallo(request, alcance)
    raise HTTPException(status_code=401, detail="PIN incorrecto")

ESTADOS_PAGO = ("pendiente", "pagado", "cortesia")

def _estado_pago_valido(valor: str) -> str:
    """Solo deja pasar los tres estados conocidos; cualquier otra cosa es 'pendiente'.

    Así el semáforo del panel nunca queda en un estado que no sabe pintar.
    """
    limpio = (valor or "").strip().lower()
    return limpio if limpio in ESTADOS_PAGO else "pendiente"

# La silueta con la que nace un memorial, y la que se ve si se queda sin foto.
FOTO_PERFIL_DEFECTO = "https://cdn.pixabay.com/photo/2015/10/05/22/37/blank-profile-picture-973460_1280.png"

# --- CRUD PROTEGIDO POR ADMIN ---
@app.post("/crear_perfil/")
def crear_perfil(perfil: PerfilDatos, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    existente = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == perfil.identificador).first()
    if existente: raise HTTPException(status_code=400, detail="Ese identificador ya existe.")
    nuevo_difunto = database.PerfilDifunto(identificador=perfil.identificador, nombre=perfil.nombre, fechas=perfil.fechas, biografia=perfil.biografia, foto_perfil=FOTO_PERFIL_DEFECTO, foto_portada="https://images.unsplash.com/photo-1444065707204-12decac917e8?q=80&w=1200&auto=format&fit=crop", en_memoria_de=perfil.en_memoria_de, esposa=perfil.esposa, hijos=perfil.hijos, cancion_favorita=perfil.cancion_favorita, juego_favorito=perfil.juego_favorito,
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
    return {"mensaje": f"Perfil creado."}

# --- CRUD PROTEGIDO POR PIN FAMILIAR (o Admin) ---
@app.put("/editar_perfil/{identificador}")
def editar_perfil(identificador: str, datos_nuevos: PerfilDatos, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    perfil.nombre = datos_nuevos.nombre
    perfil.fechas = datos_nuevos.fechas
    perfil.biografia = datos_nuevos.biografia
    perfil.en_memoria_de = datos_nuevos.en_memoria_de
    perfil.cancion_favorita = datos_nuevos.cancion_favorita
    # esposa, hijos y juego_favorito YA NO SE ESCRIBEN (Fase 2).
    #
    # El formulario dejó de pedirlos, así que llegarían siempre vacíos por el
    # valor por defecto del modelo — y esta línea borraría el texto original
    # apenas la familia guardara cualquier otro cambio. Esas columnas son el
    # respaldo de lo que se mudó al Árbol Familiar: se leen, no se pisan.
    db.commit()
    return {"mensaje": "Perfil actualizado"}

# --- SUBIDAS CLOUDINARY 100% REPARADAS (PROTEGIDAS POR PIN) ---
@app.post("/cambiar_foto_perfil/{identificador}")
async def cambiar_foto_perfil(identificador: str, request: Request, archivo: UploadFile = File(...), db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    await run_in_threadpool(validar_pin_o_admin, request, perfil)
    try:
        contenido = await archivo.read()
        es_video = archivo.content_type.startswith('video/')
        if es_video: 
            file_obj = io.BytesIO(contenido)
            respuesta_cloud = cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/perfiles", resource_type="video")
        else: 
            file_obj = comprimir_imagen(contenido)
            respuesta_cloud = cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/perfiles", resource_type="image")
        
        url_anterior = perfil.foto_perfil
        perfil.foto_perfil = respuesta_cloud['secure_url']
        db.commit()
        # Solo cuando el reemplazo ya está a salvo se limpia el anterior
        borrar_de_cloudinary(url_anterior)
        return {"mensaje": "Medio de perfil actualizado", "url": respuesta_cloud['secure_url']}
    except Exception as e:
        print(f"Error en Cloudinary Perfil: {e}")
        raise HTTPException(status_code=500, detail="Fallo la subida a la nube.")

@app.post("/cambiar_foto_portada/{identificador}")
async def cambiar_foto_portada(identificador: str, request: Request, archivos: List[UploadFile] = File(...), db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    await run_in_threadpool(validar_pin_o_admin, request, perfil)
    urls_guardadas = []
    try:
        for archivo in archivos[:4]: 
            contenido = await archivo.read()
            if archivo.content_type.startswith('video/'): 
                file_obj = io.BytesIO(contenido)
                urls_guardadas.append(cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/portadas", resource_type="video")['secure_url'])
            else: 
                file_obj = comprimir_imagen(contenido)
                urls_guardadas.append(cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/portadas", resource_type="image")['secure_url'])
        urls_anteriores = (perfil.foto_portada or "").split(",")
        perfil.foto_portada = ",".join(urls_guardadas)
        db.commit()
        # Solo cuando las nuevas ya están a salvo se limpian las anteriores
        for url_vieja in urls_anteriores:
            if url_vieja.strip() and url_vieja.strip() not in urls_guardadas:
                borrar_de_cloudinary(url_vieja.strip())
        return {"mensaje": "Portadas actualizadas", "urls": urls_guardadas}
    except Exception as e:
        print(f"Error en Cloudinary Portada: {e}")
        raise HTTPException(status_code=500, detail="Fallo la subida a la nube.")

@app.post("/subir_fotos/{identificador}")
async def subir_fotos(identificador: str, request: Request, archivos: List[UploadFile] = File(...), db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    await run_in_threadpool(validar_pin_o_admin, request, perfil)
    fotos_guardadas = []
    try:
        for archivo in archivos:
            contenido = await archivo.read()
            file_obj = comprimir_imagen(contenido)
            respuesta_cloud = cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/galeria", resource_type="image")
            
            nueva_foto = database.FotoGaleria(url_foto=respuesta_cloud['secure_url'], perfil_id=perfil.id)
            db.add(nueva_foto)
            db.commit()
            db.refresh(nueva_foto)
            fotos_guardadas.append({"id": nueva_foto.id, "url": respuesta_cloud['secure_url']})
        
        registrar_interaccion(perfil, db)
    except Exception as e:
        print(f"Error en Cloudinary Galería: {e}")
        db.rollback()
        # Las que alcanzaron a guardarse se cuentan: si esto dijera que falló todo, la familia las repetiría.
        if not fotos_guardadas:
            raise HTTPException(status_code=500, detail="Fallo la subida a la nube.")
    return {"fotos": fotos_guardadas}

@app.post("/subir_audio_voz/{identificador}")
async def subir_audio_voz(identificador: str, request: Request, archivo: UploadFile = File(...), db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    await run_in_threadpool(validar_pin_o_admin, request, perfil)
    try:
        contenido = await archivo.read()
        file_obj = io.BytesIO(contenido)
        respuesta_cloud = cloudinary.uploader.upload(file_obj, folder=f"memoriales/{identificador}/audio", resource_type="video") # Cloudinary procesa audio como video
        url_anterior = getattr(perfil, "audio_voz", "")
        perfil.audio_voz = respuesta_cloud['secure_url']
        db.commit()
        borrar_de_cloudinary(url_anterior)
        return {"mensaje": "Audio subido correctamente", "url": respuesta_cloud['secure_url']}
    except Exception as e:
        print(f"Error en Audio: {e}")
        raise HTTPException(status_code=500, detail="Fallo la subida de audio.")

@app.delete("/eliminar_foto/{foto_id}")
def eliminar_foto(foto_id: int, request: Request, db: Session = Depends(get_db)):
    foto = db.query(database.FotoGaleria).filter(database.FotoGaleria.id == foto_id).first()
    if not foto: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, foto.perfil)
    borrar_de_cloudinary(foto.url_foto)
    db.delete(foto)
    db.commit()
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

@app.post("/dejar_mensaje/{identificador}")
def dejar_mensaje(identificador: str, mensaje: MensajeNuevo, request: Request, tareas: BackgroundTasks, db: Session = Depends(get_db)):
    rate_limit_check(request, "dejar_mensaje", max_calls=10, window=60)
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    nuevo_msj = database.MensajeRecuerdo(autor=mensaje.autor, texto=recortar_en_palabra(mensaje.texto, LARGO_RECUERDO), perfil_id=perfil.id)
    db.add(nuevo_msj)
    registrar_interaccion(perfil, db)
    # El aviso sale despues de responder: si el correo tarda o falla, el visitante
    # ya vio su recuerdo guardado.
    tareas.add_task(notificaciones.avisar_nuevo_recuerdo, perfil.id, "mensaje", mensaje.autor, mensaje.texto)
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

@app.post("/agregar_momento/{identificador}")
def agregar_momento(identificador: str, momento: MomentoNuevo, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
    nuevo_momento = database.MomentoInolvidable(anio=momento.anio, titulo=momento.titulo, descripcion=momento.descripcion, perfil_id=perfil.id)
    db.add(nuevo_momento)
    db.commit()
    return {"mensaje": "Momento agregado"}

@app.put("/editar_momento/{momento_id}")
def editar_momento(momento_id: int, momento: MomentoNuevo, request: Request, db: Session = Depends(get_db)):
    momento_db = db.query(database.MomentoInolvidable).filter(database.MomentoInolvidable.id == momento_id).first()
    if not momento_db: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, momento_db.perfil)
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
def encender_vela(identificador: str, request: Request, db: Session = Depends(get_db)):
    rate_limit_check(request, "vela", max_calls=5, window=60)
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404, detail="Perfil no encontrado")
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
    db.commit()
    if foto.perfil:
        registrar_interaccion(foto.perfil, db)
        tareas.add_task(notificaciones.avisar_nuevo_recuerdo, foto.perfil.id, "comentario", "Alguien", comentario.texto)
    return {"mensaje": "Comentario agregado"}

# --- ADMIN: GESTIÓN DE PERFILES (PROTEGIDO) ---
@app.put("/api/admin/reset_pin/{identificador}")
def reset_pin_perfil(identificador: str, datos: PinUpdate, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    nuevo = str(datos.nuevo_pin or "").strip()
    if len(nuevo) < 4 or len(nuevo) > 20:
        raise HTTPException(status_code=400, detail="El PIN debe tener entre 4 y 20 caracteres.")
    asignar_pin(perfil, nuevo)
    db.commit()
    return {"mensaje": "PIN actualizado correctamente", "pin_debil": bool(perfil.pin_debil)}

@app.delete("/api/admin/eliminar_perfil/{identificador}")
def eliminar_perfil_completo(identificador: str, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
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

def _mapa_context(perfil, request: Request) -> dict:
    """Devuelve las claves de mapa para el template respetando mapa_privacidad."""
    lat = getattr(perfil, 'mapa_lat', '') or ''
    lng = getattr(perfil, 'mapa_lng', '') or ''
    privacidad = getattr(perfil, 'mapa_privacidad', 'publico') or 'publico'
    tiene_mapa = bool(lat and lng)
    puede_ver = privacidad == 'publico' or _es_admin(request)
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
    return {
        "lat": getattr(perfil, 'mapa_lat', '') or '',
        "lng": getattr(perfil, 'mapa_lng', '') or '',
        "direccion": getattr(perfil, 'mapa_direccion', '') or '',
        "descripcion": getattr(perfil, 'mapa_descripcion', '') or '',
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

    hoy_str = ahora_colombia().strftime("%Y-%m-%d")
    if getattr(perfil, 'dia_interacciones', '') != hoy_str:
        perfil.interacciones_hoy = 0
        perfil.dia_interacciones = hoy_str
        db.commit()

    nombre_cookie = f"visita_{identificador}"
    if not request.cookies.get(nombre_cookie):
        perfil.visitas = (perfil.visitas or 0) + 1
        perfil.ultima_visita = datetime.datetime.utcnow()
        registrar_interaccion(perfil, db) 

    fotos_db = list(reversed(perfil.fotos_galeria))
    
    fotos_feed = []
    total_corazones_galeria = 0
    for foto in fotos_db:
        corazones = foto.likes or 0
        total_corazones_galeria += corazones
        comentarios_feed = [{"texto": c.texto or ""} for c in list(foto.comentarios)[-3:]]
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
    mensajes_feed = [{"id": m.id, "autor": m.autor or "", "texto": m.texto or "", "fecha": fecha_colombia_str(m.fecha_creacion), "likes": m.likes or 0} for m in reversed(perfil.mensajes)]
    momentos_feed = [{"id": m.id, "anio": m.anio or "", "titulo": m.titulo or "", "descripcion": m.descripcion or "", "icono": obtener_icono_momento(m.titulo or "")} for m in perfil.momentos]
    momentos_feed.sort(key=lambda x: parse_date_for_sorting(x["anio"])) # ✅ CRONOLOGÍA AUTOMÁTICA

    # Aniversario que cae hoy, si hay alguno. Sale de los momentos que ya tenemos:
    # son el único contenido con fechas de hace décadas, así que es lo único que
    # puede decir "hace 40 años" en una plataforma que lleva meses en pie.
    efemeride = efemeride_del_dia(momentos_feed, ahora_colombia().date())

    foto_perfil = perfil.foto_perfil or FOTO_PERFIL_DEFECTO
    es_video_perfil = foto_perfil.endswith(('.mp4', '.mov', '.webm'))
    
    portadas_raw = perfil.foto_portada.split(',') if perfil.foto_portada else ["https://images.unsplash.com/photo-1444065707204-12decac917e8?q=80&w=1200&auto=format&fit=crop"]
    lista_portadas = [{"url": p.strip(), "es_video": p.endswith(('.mp4', '.mov', '.webm'))} for p in portadas_raw if p.strip()]
    
    # El nombre y las fechas se limpian acá: venían con espacios de sobra del
    # formulario y salían en la vista previa del enlace como "Javier Galvis ."
    nombre_limpio = (perfil.nombre or "").strip()
    fechas_limpias = (perfil.fechas or "").strip()

    # La descripción de la vista previa: si la familia escribió su dedicatoria,
    # esa dice mucho más que cualquier frase que pongamos nosotros.
    compartible = imagen_para_compartir(perfil, lista_portadas, fotos_feed, str(request.base_url))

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
        "og_url": url_publica(request),
        "biografia": perfil.biografia or "", "foto_perfil": foto_perfil,
        "portadas": lista_portadas,
        "es_video_perfil": es_video_perfil, "visitas": perfil.visitas or 0, "ultima_visita": fecha_colombia_str(perfil.ultima_visita),
        "en_memoria_de": perfil.en_memoria_de or "", "esposa": perfil.esposa or "", "hijos": perfil.hijos or "", 
        "cancion_favorita": perfil.cancion_favorita or "", "juego_favorito": perfil.juego_favorito or "", 
        "fotos": fotos_feed, "mensajes": mensajes_feed, "momentos": momentos_feed, "velas": perfil.velas or 0,
        "efemeride": efemeride,
        "interacciones_hoy": perfil.interacciones_hoy or 0,
        "largo_recuerdo": LARGO_RECUERDO,
        "total_corazones_galeria": total_corazones_galeria,
        "foto_aleatoria": foto_aleatoria,
        "foto_mas_recordada": foto_mas_recordada,
        "audio_voz": getattr(perfil, 'audio_voz', ''),
        "tema_visual": getattr(perfil, 'tema_visual', 'noche') or 'noche',
        **_mapa_context(perfil, request),
        "familiares": _familiares_en_orden(perfil),
    }

    pagina_html = templates.TemplateResponse("perfil.html", {"request": request, **datos_diccionario})
    if not request.cookies.get(nombre_cookie): pagina_html.set_cookie(key=nombre_cookie, value="visitado", max_age=86400)
    return pagina_html

@app.get("/generar_qr/{identificador}")
def generar_qr_elegante(identificador: str, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404, detail="Perfil no encontrado")
    return templates.TemplateResponse("imprimir_qr.html", {"request": request, "url_perfil": str(request.base_url) + f"perfil/{identificador}", "nombre": perfil.nombre})

@app.get("/admin/", response_class=HTMLResponse)
def panel_admin(request: Request):
    return templates.TemplateResponse("admin.html", {"request": request})

@app.get("/api/admin/estadisticas")
def estadisticas_admin(request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Alimenta el panel. Incluye los datos de contacto de la familia, que son
    información personal: este endpoint exige sesión de admin y nada de esto
    viaja a la página pública del memorial."""
    perfiles = db.query(database.PerfilDifunto).all()
    return {
        "total_perfiles": len(perfiles), "total_visitas": sum([p.visitas or 0 for p in perfiles]),
        "total_pendientes": sum(1 for p in perfiles if _estado_pago_valido(p.estado_pago) == "pendiente"),
        "perfiles": [{"identificador": p.identificador, "nombre": p.nombre, "visitas": p.visitas or 0, "pin_debil": (bool(getattr(p, "pin_debil", 0)) if (getattr(p, "pin_hash", "") or "") else None), "ultima_visita": fecha_colombia_str(p.ultima_visita, vacio="Nueva"),
                      "fecha_creacion": fecha_colombia_str(p.fecha_creacion),
                      "contacto_nombre": p.contacto_nombre or "", "contacto_telefono": p.contacto_telefono or "",
                      "contacto_email": p.contacto_email or "", "estado_pago": _estado_pago_valido(p.estado_pago),
                      "notas_internas": p.notas_internas or ""} for p in perfiles]
    }

@app.put("/api/admin/gestion/{identificador}")
def actualizar_gestion(identificador: str, datos: GestionUpdate, request: Request, db: Session = Depends(get_db), admin: bool = Depends(verificar_admin)):
    """Actualiza el estado de pago y los datos de contacto de la familia.

    Deliberadamente separado de editar_perfil/: ese endpoint lo puede usar la
    familia con su PIN, y esto es información del negocio que solo ve el dueño.
    """
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404, detail="Memorial no encontrado.")

    perfil.contacto_nombre = datos.contacto_nombre.strip()
    perfil.contacto_telefono = datos.contacto_telefono.strip()
    perfil.contacto_email = datos.contacto_email.strip()
    perfil.estado_pago = _estado_pago_valido(datos.estado_pago)
    perfil.notas_internas = datos.notas_internas.strip()
    db.commit()
    return {"mensaje": "Datos de gestión actualizados", "estado_pago": perfil.estado_pago}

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
            f"{texto}\n\nVer el memorial: {enlace}",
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
    reconstruir los memoriales. Incluye las URL de Cloudinary, así que también
    sirve para saber a qué perfil pertenece cada foto (sin él, las imágenes
    quedan huérfanas en la nube y no hay forma de reasignarlas).

    OJO: el archivo lleva PINes y los datos de contacto de las familias. Es un
    documento privado, hay que guardarlo como tal.
    """
    def cuando(fecha):
        return fecha.isoformat() if fecha else None

    perfiles = db.query(database.PerfilDifunto).all()
    datos = {
        "generado": datetime.datetime.utcnow().isoformat() + "Z",
        "version": 1,
        "total_perfiles": len(perfiles),
        "perfiles": [],
    }

    for p in perfiles:
        datos["perfiles"].append({
            "identificador": p.identificador,
            "nombre": p.nombre,
            "fechas": p.fechas,
            "biografia": p.biografia,
            "en_memoria_de": p.en_memoria_de,
            "esposa": p.esposa,
            "hijos": p.hijos,
            "cancion_favorita": p.cancion_favorita,
            "juego_favorito": p.juego_favorito,
            # El PIN ya no viaja al panel: ni el admin necesita verlo, y antes
            # salía en claro en la respuesta de este listado.
            "pin_debil": bool(getattr(p, "pin_debil", 0)),
            # La huella (no el PIN) viaja en el respaldo para que un restaurado
            # conserve el acceso de la familia sin que nadie vea la clave.
            "pin_hash": getattr(p, "pin_hash", "") or "",
            "foto_perfil": p.foto_perfil,
            "foto_portada": p.foto_portada,
            "audio_voz": getattr(p, "audio_voz", ""),
            "tema_visual": p.tema_visual,
            "visitas": p.visitas,
            "velas": p.velas,
            "ultima_visita": cuando(p.ultima_visita),
            "fecha_creacion": cuando(p.fecha_creacion),
            "gestion": {
                "contacto_nombre": p.contacto_nombre or "",
                "contacto_telefono": p.contacto_telefono or "",
                "contacto_email": p.contacto_email or "",
                "estado_pago": _estado_pago_valido(p.estado_pago),
                "notas_internas": p.notas_internas or "",
            },
            "mapa": {
                "lat": p.mapa_lat, "lng": p.mapa_lng, "direccion": p.mapa_direccion,
                "descripcion": p.mapa_descripcion, "privacidad": p.mapa_privacidad,
            },
            "fotos": [
                {"url": f.url_foto, "likes": f.likes,
                 "comentarios": [{"texto": c.texto, "fecha": cuando(c.fecha_creacion)} for c in f.comentarios]}
                for f in p.fotos_galeria
            ],
            "mensajes": [
                {"autor": m.autor, "texto": m.texto, "likes": m.likes, "fecha": cuando(m.fecha_creacion)}
                for m in p.mensajes
            ],
            "momentos": [
                {"anio": mo.anio, "titulo": mo.titulo, "descripcion": mo.descripcion}
                for mo in p.momentos
            ],
            # Con id y vínculos: sin ellos el respaldo guardaría los nombres pero
            # perdería la forma del árbol, que es justo lo que la familia construyó.
            "familiares": [
                _datos_familiar(fa) for fa in p.familiares_arbol
            ],
            # Las dedicadas (con nombre y mensaje) van enteras. Las anónimas, que
            # son solo "alguien pasó por aquí", van como lista de fechas: guardan
            # el dato que importa sin sepultar las dedicatorias reales bajo miles
            # de objetos con el mensaje vacío.
            "velas_dedicadas": [
                {"nombre": v.nombre, "mensaje": v.mensaje, "duracion_horas": v.duracion_horas,
                 "fecha": cuando(v.fecha_encendida)}
                for v in p.velas_list if v.duracion_horas > 0
            ],
            "velas_anonimas": [
                cuando(v.fecha_encendida) for v in p.velas_list if not v.duracion_horas
            ],
        })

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
        "fotos": [{"id": f.id, "url": f.url_foto, "perfil": f.perfil.nombre} for f in fotos if f.perfil],
        "mensajes": [{"id": m.id, "autor": m.autor, "texto": m.texto, "perfil": m.perfil.nombre} for m in mensajes if m.perfil],
        "velas": [
            {"id": v.id, "nombre": v.nombre, "mensaje": v.mensaje, "perfil": v.perfil.nombre,
             "fecha": v.fecha_encendida.strftime("%d/%m/%Y") if v.fecha_encendida else ""}
            for v in velas if v.perfil
        ],
        "comentarios": [
            {"id": c.id, "texto": c.texto, "foto_url": c.foto.url_foto, "perfil": c.foto.perfil.nombre}
            for c in comentarios if c.foto and c.foto.perfil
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
    rate_limit_check(request, "vela_muro", max_calls=3, window=300)
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    duracion = min(72, max(1, datos.duracion_horas))
    nueva_vela = database.VelaEncendida(
        nombre=datos.nombre[:50] if datos.nombre else "Visitante Anónimo",
        mensaje=recortar_en_palabra(datos.mensaje, 150),
        duracion_horas=duracion,
        perfil_id=perfil.id
    )
    db.add(nueva_vela)
    perfil.velas = (perfil.velas or 0) + 1
    registrar_interaccion(perfil, db)
    tareas.add_task(
        notificaciones.avisar_nuevo_recuerdo, perfil.id, "vela",
        nueva_vela.nombre, nueva_vela.mensaje or "Encendió una vela en su memoria"
    )
    return {"mensaje": "Vela encendida", "velas_total": perfil.velas}

# ==========================================
# 🗺️ PREMIUM: MAPA DEL ÚLTIMO DESCANSO
# ==========================================
@app.put("/api/mapa/{identificador}")
def actualizar_mapa(identificador: str, datos: MapaUpdate, request: Request, db: Session = Depends(get_db)):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    validar_pin_o_admin(request, perfil)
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


def _perfil_o_404(db: Session, identificador: str):
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    return perfil


@app.get("/api/familiares/{identificador}")
def listar_familiares(identificador: str, db: Session = Depends(get_db)):
    return {"familiares": _familiares_en_orden(_perfil_o_404(db, identificador))}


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


def _dibujo_de_pantalla(db: Session, perfil, familiares: list, forma: str) -> dict:
    fechas = _anios_de_una_vida((perfil.fechas or "").strip())
    homenajeado = {"nombre": (perfil.nombre or "").strip(), "fechas": " · ".join(x for x in (fechas, "Q.E.P.D.") if x)}
    # Una familia pequeña se arma más angosta en el celular: así se ve entera, sin moverla.
    proporcion = 0.6 if forma == "alto" and len(familiares) <= 12 else FORMAS_ARBOL[forma]
    return _componer_una_vez(db, perfil.id)(homenajeado, familiares, proporcion)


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
    familiares = _familiares_en_orden(perfil)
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


def _anotar_familiar(db: Session, familiar, datos: FamiliarRequest):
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
        _anotar_familiar(db, nuevo, datos)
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
async def subir_foto_familiar(identificador: str, request: Request, archivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Sube la foto de un familiar y devuelve su URL. NO la mete a la galería.

    La galería es la vida del difunto, no un directorio de parientes: si la foto
    de una nieta apareciera entre sus recuerdos, el memorial dejaría de ser suyo.
    Por eso va a su propia carpeta y solo se devuelve el enlace, que el árbol
    guarda en foto_url.

    Existe porque el selector solo ofrecía fotos ya subidas, y las caras de los
    familiares no están ahí: quien arma el árbol las tiene en el teléfono."""
    perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
    if not perfil: raise HTTPException(status_code=404)
    await run_in_threadpool(validar_pin_o_admin, request, perfil)
    try:
        contenido = await archivo.read()
        respuesta = cloudinary.uploader.upload(
            comprimir_imagen(contenido),
            folder=f"memoriales/{identificador}/familiares",
            resource_type="image",
        )
        return {"url": respuesta["secure_url"]}
    except Exception as e:
        print(f"Error subiendo foto de familiar: {e}")
        raise HTTPException(status_code=500, detail="No se pudo subir la foto.")

@app.put("/api/familiar/{familiar_id}")
def editar_familiar(familiar_id: int, datos: FamiliarRequest, request: Request, db: Session = Depends(get_db)):
    """Corregir un familiar ya agregado, en vez de borrarlo y volver a escribirlo.

    Faltaba: solo se podía listar, agregar y eliminar. Arreglar una foto o un
    nombre mal escrito obligaba a borrar a la persona del árbol y volver a
    crearla, lo cual además le cambia el orden."""
    familiar = db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == familiar_id).first()
    if not familiar: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, familiar.perfil)
    _anotar_familiar(db, familiar, datos)
    db.commit()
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

    db.delete(familiar)
    db.commit()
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
    memorial = _memorial_para_cuadro(perfil)
    quien, yo = (_ip_cliente(request), perfil.id), object()
    if len(_ultima_vista) > 500:
        _ultima_vista.clear()
    _ultima_vista[quien] = yo
    pagina = cuadro.compone_pagina(memorial, _familiares_en_orden(perfil), cuadro.opciones(request.query_params, memorial),
                                   componer=_componer_una_vez(db, perfil.id, lambda: _ultima_vista.get(quien, yo) is yo))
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
        pagina = cuadro.compone_pagina(memorial, familiares, op, componer=_componer_una_vez(db, perfil.id))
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


@app.on_event("startup")
def _lanzar_migracion_pines():
    """Último paso del arranque, en segundo plano: dejar de tener PINes en claro."""
    threading.Thread(target=migrar_pines_a_huella, name="migrar-pines", daemon=True).start()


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
