"""Arranque de las pruebas: una base de usar y tirar, y la nube y los avisos de mentira.

Se importa de primero en cada archivo de pruebas, antes que cualquier otra parte del
sitio. No usa nada del equipo donde corre: ni su DATABASE_URL, ni sus claves, ni internet.

    import base
    from base import siembra

Todas a la vez: `python pruebas/corre.py`.
"""

import atexit
import contextlib
import datetime
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import types
import warnings

warnings.filterwarnings("ignore")
sys.dont_write_bytecode = True

AQUI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(AQUI)
CARPETA = tempfile.mkdtemp(prefix="legados_prueba_")
atexit.register(shutil.rmtree, CARPETA, ignore_errors=True)


class Omitida(Exception):
    """La prueba no se pudo hacer en este equipo. corre.py la muestra aparte: no vale como buena."""


# ==========================================
# EL ENTORNO
# ==========================================
_AJENAS = ("PRECIO_", "MESES_", "ANUAL_DESDE", "FOTOS_", "PORTADAS_", "FUNCIONES_", "TOPE_", "MB_", "MEGAPIXELES", "SMTP_", "WHATSAPP_",
           "CLOUDINARY_", "RESPONSABLE_", "DB_", "DATABASE_", "URL_PUBLICA", "CORREO_DUENO", "CREAR_ABIERTO",
           "PLAN_INICIAL", "DIAS_PARA_PAGAR", "TEXTO_PRECIO", "ADMIN_PASSWORD_HASH", "COOKIE_SECURE", "HOY_")
for _nombre in [n for n in os.environ if n.startswith(_AJENAS)]:
    del os.environ[_nombre]
os.environ.update(
    DATABASE_URL="sqlite:///" + os.path.join(CARPETA, "prueba.db"), ALLOW_INSECURE_DEV_AUTH="true",
    SECRET_KEY="prueba", CLOUDINARY_URL="cloudinary://a:b@c", RENDER_EXTERNAL_URL="", SMTP_HOST="", GEMINI_API_KEY="",
    ANUAL_DESDE="2026-01-01")     # fija: si no, lo que siembran las pruebas cambiaría según el día en que se corran
# Lo que otra prueba quiso cambiar al abrir este proceso (ver en_otro_proceso).
os.environ.update(json.loads(os.environ.pop("PRUEBA_ENTORNO", "{}")))

import dotenv
dotenv.load_dotenv = lambda *a, **k: False       # el .env de quien corre las pruebas no cuenta

os.chdir(REPO)
sys.path.insert(0, AQUI)
sys.path.insert(0, REPO)

# Ninguna prueba sale a internet: lo que no esté de mentira tiene que fallar, no pasar.
_conectar = socket.socket.connect


def _solo_este_equipo(self, direccion):
    if isinstance(direccion, tuple) and direccion[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError(f"Una prueba quiso salir a {direccion[0]}")
    return _conectar(self, direccion)


socket.socket.connect = _solo_este_equipo


# ==========================================
# LA NUBE DE MENTIRA
# ==========================================
class Nube:
    """Guarda como Cloudinary: con el public_id que recibe, y sin pisar si overwrite es falso."""

    def __init__(self):
        self.vaciar()

    def vaciar(self):
        self.archivos = {}      # (tipo, public_id) -> bytes que pesa
        self.pedidos = []       # ("upload" | "destroy" | "prefijo" | "carpeta", public_id)
        self.caida = False
        self.lentitud = 0       # segundos que tarda cada pedido

    def _pedido(self, que, cual):
        self.pedidos.append((que, cual))
        if self.lentitud:
            time.sleep(self.lentitud)
        if self.caida:
            raise RuntimeError("La nube de mentira está caída")

    @staticmethod
    def direccion(public_id, tipo="image", version=1):
        return f"https://res.cloudinary.com/c/{tipo}/upload/v{version}/{public_id}.{'mp3' if tipo == 'video' else 'jpg'}"

    def upload(self, archivo, folder="", public_id=None, overwrite=True, resource_type="image", **resto):
        datos = archivo.read() if hasattr(archivo, "read") else archivo
        datos = datos if isinstance(datos, bytes) else str(datos).encode()
        nombre = public_id or hashlib.sha256(datos + os.urandom(8)).hexdigest()[:20]
        completo = f"{folder.rstrip('/')}/{nombre}" if folder else nombre
        self._pedido("upload", completo)
        tipo = "image" if resource_type == "auto" else resource_type
        ya = (tipo, completo) in self.archivos
        if not ya or overwrite:
            self.archivos[(tipo, completo)] = len(datos)
        url = self.direccion(completo, tipo)
        respuesta = {"public_id": completo, "secure_url": url, "url": url, "resource_type": tipo,
                     "bytes": self.archivos[(tipo, completo)], "version": 1}
        if ya and not overwrite:
            respuesta["existing"] = True
        return respuesta

    def destroy(self, public_id, resource_type="image", **resto):
        self._pedido("destroy", public_id)
        habia = self.archivos.pop((resource_type, public_id), None)
        return {"result": "not found" if habia is None else "ok"}

    def por_prefijo(self, prefijo, resource_type="image", **resto):
        self._pedido("prefijo", prefijo)
        for llave in [k for k in self.archivos if k[0] == resource_type and k[1].startswith(prefijo)]:
            del self.archivos[llave]
        return {"deleted": {}}

    def carpeta(self, nombre, **resto):
        self._pedido("carpeta", nombre)
        return {"deleted": [nombre]}

    def pon(self, public_id, tipo="image"):
        """Deja un archivo guardado sin anotar el pedido. Contesta su dirección."""
        self.archivos[(tipo, public_id)] = 1000
        return self.direccion(public_id, tipo)

    def borrar_archivo(self, url):
        """Lo que hace subidas.borrar_archivo, para las pruebas que no la necesitan de verdad."""
        tipo = "video" if "/video/upload/" in url else "image"
        partes = url.split("/")
        public_id = "/".join(partes[partes.index("memoriales"):]).rsplit(".", 1)[0]
        return self.destroy(public_id, resource_type=tipo)["result"] in ("ok", "not found")


nube = Nube()
import cloudinary.uploader
cloudinary.uploader.upload = nube.upload
cloudinary.uploader.destroy = nube.destroy


# ==========================================
# LOS AVISOS DE MENTIRA
# ==========================================
import notificaciones

correos, whatsapps = [], []


def _enviar_correo(destinatario, asunto, cuerpo, *resto):
    correos.append({"para": destinatario, "asunto": asunto, "cuerpo": cuerpo})
    return True


def _enviar_whatsapp(telefono, parametros):
    whatsapps.append({"para": telefono, "parametros": parametros})
    return True


enviar_correo_de_verdad = notificaciones.enviar_correo
notificaciones.enviar_correo = _enviar_correo
notificaciones.enviar_whatsapp = _enviar_whatsapp


@contextlib.contextmanager
def anota_avisos():
    """Junta los avisos al dueño en una lista, sin pasar por el hilo que los manda."""
    avisos, de_antes = [], notificaciones.avisar_dueno
    notificaciones.avisar_dueno = lambda asunto, texto: avisos.append((asunto, texto))
    try:
        yield avisos
    finally:
        notificaciones.avisar_dueno = de_antes


@contextlib.contextmanager
def cambia(objeto, **valores):
    """Cambia variables de un módulo mientras dura una prueba, y las deja como estaban."""
    antes = {n: getattr(objeto, n) for n in valores}
    for n, v in valores.items():
        setattr(objeto, n, v)
    try:
        yield
    finally:
        for n, v in antes.items():
            setattr(objeto, n, v)


# ==========================================
# EL SITIO
# ==========================================

def nube_para_borrar():
    """La mitad de la nube que borra carpetas. Se llama después de cargar la parte del sitio que la usa."""
    api = sys.modules.get("cloudinary.api")
    # Solo si el sitio ya lo importó: si se cargara desde aquí, taparía que en el sitio falta.
    if api is not None:
        api.delete_resources_by_prefix = nube.por_prefijo
        api.delete_folder = nube.carpeta


def sitio():
    """El módulo main, con la nube y los avisos ya cambiados."""
    import main
    nube_para_borrar()
    return main


def cliente(**opciones):
    """Un navegador de mentira. Con https, porque con http no devuelve las galletas Secure."""
    from fastapi.testclient import TestClient
    return TestClient(sitio().app, base_url="https://testserver", **opciones)


def en_otro_proceso(codigo, **entorno):
    """Corre ese código en un proceso nuevo, con la misma base y las variables que se le den.

    El código empieza con `base` ya importado. Contesta el proceso terminado.
    """
    entorno = dict({"DATABASE_URL": os.environ["DATABASE_URL"],
                    "DB_SSL_REQUIRED": os.environ.get("DB_SSL_REQUIRED", "true")}, **entorno)
    return subprocess.run(
        [sys.executable, "-c", f"import sys; sys.path.insert(0, {AQUI!r}); import base\n{codigo}"],
        env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=120)


# ==========================================
# HOMENAJES DE MENTIRA
# ==========================================
_cuenta = [0]


def siembra(estado="borrador", familia=True, con_todo=True, **cambios):
    """Un homenaje con una fila en cada tabla que lo nombra. Contesta sus números y su llave.

    `cambios` son columnas del homenaje. Sin decir nada más, uno de familia queda sin pagar y,
    si no es un borrador, publicado hace una hora.
    """
    import database
    _cuenta[0] += 1
    n = _cuenta[0]
    ahora = datetime.datetime.utcnow()
    llave = hashlib.md5(f"llave {n} {CARPETA}".encode()).hexdigest()
    datos = dict(nombre=f"Rosalba Díaz {n}", nombre_corto="Rosalba", fechas="12 de marzo de 1948 - 3 de junio de 2023",
                 biografia="Le gustaba sembrar.", foto_portada="", pin_familia="", pin_hash="sin-clave", pin_debil=0,
                 identificador=f"rosalba-diaz-{n:06d}".replace("0", "b").replace("1", "c"), estado=estado,
                 estado_pago="pendiente", fecha_creacion=ahora, ultima_edicion=ahora)
    if familia:
        datos.update(creado_por="familia", llave_hash=hashlib.sha256(llave.encode()).hexdigest(), plan="basico",
                     codigo_qr=hashlib.md5(f"codigo {n}".encode()).hexdigest()[:6].translate(str.maketrans("01abe", "ghkmp")))
        if estado != "borrador":
            datos.update(publicado_en=ahora - datetime.timedelta(hours=1), autorizacion_en=ahora - datetime.timedelta(hours=1),
                         contacto_nombre="Marta Díaz", contacto_telefono="300 123 4567",
                         autorizacion_por="Marta Díaz, 300 123 4567", autorizacion_version="1")
    else:
        datos.update(creado_por="admin", nombre_corto="", ultima_edicion=None)
    datos.update(cambios)

    db = database.SessionLocal()
    try:
        p = database.PerfilDifunto(**datos)
        db.add(p)
        db.flush()
        carpeta = f"memoriales/h{p.id}" if familia else f"memoriales/{p.identificador}"
        ids = types.SimpleNamespace(id=p.id, identificador=p.identificador, llave=llave if familia else "", carpeta=carpeta)
        if con_todo:
            p.foto_perfil = p.foto_perfil or nube.pon(f"{carpeta}/perfiles/{n}a")
            p.foto_portada = p.foto_portada or ",".join(nube.pon(f"{carpeta}/portadas/{n}{x}") for x in "bc")
            p.audio_voz = p.audio_voz or nube.pon(f"{carpeta}/audio/{n}d", "video")
            fotos = [database.FotoGaleria(url_foto=nube.pon(f"{carpeta}/galeria/{n}{x}"), likes=i, perfil_id=p.id)
                     for i, x in enumerate("ef")]
            hija = database.FamiliarArbol(nombre="Marta", relacion="Hija", perfil_id=p.id,
                                          foto_url=nube.pon(f"{carpeta}/familiares/{n}g"))
            mensaje = database.MensajeRecuerdo(autor="Luis", texto="Te recordamos.", perfil_id=p.id)
            momento = database.MomentoInolvidable(anio="1975", titulo="Su primera casa", descripcion="", perfil_id=p.id)
            vela = database.VelaEncendida(nombre="Ana", mensaje="Una luz", duracion_horas=24, perfil_id=p.id)
            db.add_all(fotos + [hija, mensaje, momento, vela])
            db.flush()
            comentario = database.ComentarioFoto(texto="Qué bonito.", foto_id=fotos[0].id)
            nieta = database.FamiliarArbol(nombre="Sara", relacion="Nieta", perfil_id=p.id, padre_id=hija.id)
            yerno = database.FamiliarArbol(nombre="Pedro", relacion="Yerno", perfil_id=p.id, pareja_id=hija.id)
            db.add_all([comentario, nieta, yerno, database.VelaEncendida(duracion_horas=0, perfil_id=p.id),
                        database.DibujoArbol(perfil_id=p.id, clave=f"k{n}", contenido="{}"),
                        database.Reporte(perfil_id=p.id, motivo="otro", texto="Una prueba")])
            db.flush()
            ids.fotos, ids.foto_id, ids.mensaje_id = [f.id for f in fotos], fotos[0].id, mensaje.id
            ids.momento_id, ids.vela_id, ids.comentario_id = momento.id, vela.id, comentario.id
            ids.familiar_id, ids.nieta_id, ids.yerno_id = hija.id, nieta.id, yerno.id
        db.commit()
    finally:
        db.close()
    return ids


def los_seis():
    """Un homenaje de familia por cada fila de la tabla de estados, uno con el pago vencido, y dos de antes."""
    ahora = datetime.datetime.utcnow()
    dias = datetime.timedelta
    return {
        "borrador": siembra("borrador"),
        "publicado": siembra("publicado"),
        "oculto": siembra("guardado"),
        "quitado": siembra("guardado", quitado_en=ahora, se_borra_en=ahora + dias(days=30), estado_previo="publicado"),
        "retirado": siembra("retirado", estado_previo="publicado"),
        "borrando": siembra("borrando", llave_hash=""),
        "vencido": siembra("publicado", publicado_en=ahora - dias(days=40)),
        "antes": siembra("publicado", familia=False),
        "antes_retirado": siembra("retirado", familia=False, estado_previo="publicado"),
    }


def fila(perfil_id):
    """El homenaje como está ahora en la base, suelto de cualquier sesión. None si ya no está."""
    import database
    db = database.SessionLocal(expire_on_commit=False)
    try:
        p = db.get(database.PerfilDifunto, perfil_id)
        if p is not None:
            db.expunge(p)
        return p
    finally:
        db.close()


def vuelca(engine=None, sin=()):
    """Todo lo que hay en la base: {tabla: {número de fila: {columna: valor}}}, para comparar."""
    import database
    from sqlalchemy import MetaData, select
    engine = engine or database.engine
    como_esta = MetaData()
    como_esta.reflect(bind=engine)
    todo = {}
    with engine.connect() as conn:
        for tabla in como_esta.sorted_tables:
            columnas = [c for c in tabla.columns if c.name not in sin]
            clave = [c.name for c in tabla.primary_key.columns]
            todo[tabla.name] = {tuple(f[k] for k in clave): dict(f) for f in conn.execute(select(*columnas)).mappings()}
    return todo


# ==========================================
# UN POSTGRES DE PRUEBA
# ==========================================

def motor(url):
    """Un motor para otra base, con la misma dirección que recibe el sitio."""
    from sqlalchemy import create_engine
    if url.startswith("sqlite"):
        return create_engine(url)
    sin_revisar = ssl.create_default_context()
    sin_revisar.check_hostname, sin_revisar.verify_mode = False, ssl.CERT_NONE
    return create_engine(url.replace("postgresql://", "postgresql+pg8000://").partition("?")[0],
                         connect_args={"ssl_context": sin_revisar})


# En las pruebas de Linux (.github/workflows/pruebas.yml) hay un Postgres completo: su dirección, sin
# la base. Ahí también corren las pruebas de dos cosas a la vez, que en el del taller no se pueden.
POSTGRES_COMPLETO = os.getenv("POSTGRES_PRUEBAS", "")


def _base_nueva(orden):
    from sqlalchemy import text
    with motor(POSTGRES_COMPLETO + "/postgres").connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(orden))


@contextlib.contextmanager
def postgres():
    """Un Postgres vacío en este mismo equipo: el completo, o el puente del taller. Contesta su DATABASE_URL."""
    if POSTGRES_COMPLETO:
        nombre = "prueba_" + os.urandom(6).hex()
        _base_nueva(f"CREATE DATABASE {nombre}")
        try:
            yield f"{POSTGRES_COMPLETO}/{nombre}?sslmode=require"
        finally:
            _base_nueva(f"DROP DATABASE {nombre} WITH (FORCE)")
        return
    puente, carpeta = os.getenv("PUENTE_PG", ""), REPO
    while not puente and carpeta != os.path.dirname(carpeta):
        carpeta = os.path.dirname(carpeta)
        if os.path.exists(os.path.join(carpeta, "S", "pg", "puente.mjs")):
            puente = os.path.join(carpeta, "S", "pg", "puente.mjs")
    node = shutil.which("node")
    if not node or not puente or not os.path.exists(puente):
        raise Omitida("aquí no está el Postgres de prueba (S/pg/puente.mjs) o no está node")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    datos = tempfile.mkdtemp(prefix="pg_", dir=CARPETA)
    with open(os.path.join(datos, "..", f"puente{puerto}.log"), "w+") as registro:
        proceso = subprocess.Popen([node, puente, str(puerto), datos], stdout=registro, stderr=registro)
        try:
            for _ in range(300):
                try:
                    socket.create_connection(("127.0.0.1", puerto), timeout=1).close()
                    break
                except OSError:
                    if proceso.poll() is not None:
                        registro.seek(0)
                        raise Omitida("el Postgres de prueba no arrancó: " + registro.read()[-300:])
                    time.sleep(0.1)
            else:
                raise Omitida("el Postgres de prueba tardó demasiado en arrancar")
            yield f"postgresql://postgres:x@127.0.0.1:{puerto}/postgres?sslmode=require"
        finally:
            proceso.terminate()
            proceso.wait(timeout=20)


def en_postgres(archivo):
    """Corre ese mismo archivo de pruebas contra Postgres, que es el motor del sitio publicado."""
    with postgres() as url:
        entorno = {"DATABASE_URL": url, "DB_SSL_REQUIRED": "false"}
        hecho = subprocess.run([sys.executable, os.path.join(AQUI, "corre.py"), "--archivo", archivo],
                               env=dict(os.environ, PRUEBA_ENTORNO=json.dumps(entorno)), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True)
    texto, _, resumen = hecho.stdout.rpartition("RESUMEN ")
    assert resumen, hecho.stdout[-3000:]
    cuenta = json.loads(resumen.splitlines()[0])   # un hilo puede escribir algo después, al cerrarse
    assert not cuenta["fallas"] and cuenta["bien"], "\n" + texto
    print(f"           en Postgres: {cuenta['bien']} bien, omitidas: {cuenta['omitidas']}")
