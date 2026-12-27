import os
import datetime
import ssl
import time
from sqlalchemy import create_engine, inspect, Column, Integer, String, Text, ForeignKey, Date, DateTime, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from dotenv import load_dotenv

# 1. Abrimos la caja fuerte
load_dotenv()

# 2. Leemos la URL de Neon.tech
#
# SIN valor por defecto a propósito. Antes caía a un SQLite local, y en Render ese
# archivo vive en un disco que se borra en cada despliegue: la app arrancaba
# "bien" y los memoriales desaparecían en silencio. Es preferible que no arranque
# a que pierda los recuerdos de una familia.
SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL")
_PERMITIR_SQLITE_LOCAL = os.getenv("ALLOW_INSECURE_DEV_AUTH", "false").lower() == "true"

if not SQLALCHEMY_DATABASE_URL:
    if _PERMITIR_SQLITE_LOCAL:
        SQLALCHEMY_DATABASE_URL = "sqlite:///./memoriales.db"
    else:
        raise ValueError(
            "FATAL: falta la variable de entorno DATABASE_URL. La aplicación no "
            "arranca sin base de datos persistente para no perder los memoriales. "
            "Configúrala en Render (Environment) o, solo para pruebas locales, "
            "define ALLOW_INSECURE_DEV_AUTH=true para usar SQLite."
        )

# 3. EL CORTADOR MÁGICO: Borra cualquier parámetro extra que confunda al sistema
if "?" in SQLALCHEMY_DATABASE_URL and not SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.split("?")[0]

# 4. Corrección para usar el nuevo traductor "pg8000"
if SQLALCHEMY_DATABASE_URL.startswith("postgres://"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace("postgres://", "postgresql+pg8000://", 1)
elif SQLALCHEMY_DATABASE_URL.startswith("postgresql://"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace("postgresql://", "postgresql+pg8000://", 1)

# 5. Conectamos el motor (Con escudo de seguridad SSL nativo para la nube)
if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
else:
    # Creamos el túnel seguro SSL
    ctx = ssl.create_default_context()
    # En producción: verificación SSL completa (default)
    # Para desarrollo local: DB_SSL_REQUIRED=false deshabilita verificación
    if os.getenv("DB_SSL_REQUIRED", "true").lower() == "false":
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    # La base gratuita se duerme tras unos minutos sin uso y corta las conexiones que
    # tenía abiertas. Antes de usar una se comprueba que siga viva, y ninguna se guarda
    # más de cuatro minutos: si no, la primera visita después de un rato recibe un error.
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"ssl_context": ctx},
                           pool_pre_ping=True, pool_recycle=240)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ==========================================
# MODELOS DE TABLAS
# ==========================================

class PerfilDifunto(Base):
    __tablename__ = "perfiles"

    id = Column(Integer, primary_key=True, index=True)
    identificador = Column(String, unique=True, index=True)
    nombre = Column(String, index=True)
    fechas = Column(String)
    biografia = Column(Text)
    
    foto_perfil = Column(String)
    foto_portada = Column(String, default="https://images.unsplash.com/photo-1444065707204-12decac917e8?q=80&w=1200&auto=format&fit=crop")
    
    en_memoria_de = Column(String, default="")
    esposa = Column(String, default="")
    hijos = Column(String, default="")
    cancion_favorita = Column(String, default="")
    juego_favorito = Column(String, default="")
    
    pin_familia = Column(String, default="0000")
    # El PIN dejó de guardarse en claro. Aquí va su huella PBKDF2 (ver main.py):
    # con la base de datos en la mano ya no se puede leer el PIN de una familia.
    # pin_familia se conserva solo para migrar los que venían de antes, y se
    # vacía en cuanto se convierte.
    pin_hash = Column(String, default="")
    # Si el PIN sigue siendo uno trivial ('0000' y parecidos). Se anota al
    # escribirlo, porque una vez hasheado ya no hay forma de averiguarlo sin
    # probar, y probar en cada listado del panel costaría segundos.
    pin_debil = Column(Integer, default=1)
    
    visitas = Column(Integer, default=0)
    ultima_visita = Column(DateTime, default=datetime.datetime.utcnow)
    
    audio_voz = Column(String, default="")
    
    # 🕯️ CONTADOR DE VELAS VIRTUALES
    velas = Column(Integer, default=0)

    # ❤️ NUEVO: MÉTRICAS DE INTERACCIÓN DIARIA
    interacciones_hoy = Column(Integer, default=0)
    dia_interacciones = Column(String, default="")

    # 🎨 PREMIUM: TEMA VISUAL
    tema_visual = Column(String, default="noche")

    # 🗺️ PREMIUM: MAPA DEL ÚLTIMO DESCANSO
    mapa_lat = Column(String, default="")
    mapa_lng = Column(String, default="")
    mapa_direccion = Column(String, default="")
    mapa_descripcion = Column(String, default="")
    mapa_privacidad = Column(String, default="publico")

    # 📒 GESTIÓN DEL NEGOCIO (solo admin)
    # Datos personales de la familia que compró el memorial. NUNCA se envían a
    # perfil.html: la página pública se arma con un diccionario explícito en
    # main.py, así que estos campos solo salen por los endpoints /api/admin/*.
    fecha_creacion = Column(DateTime, default=datetime.datetime.utcnow)
    contacto_nombre = Column(String, default="")
    contacto_telefono = Column(String, default="")
    contacto_email = Column(String, default="")
    estado_pago = Column(String, default="pendiente")  # pendiente | pagado | cortesia
    notas_internas = Column(Text, default="")

    # Cuándo se le avisó por última vez a la familia de un recuerdo nuevo.
    # Sirve para no mandarles veinte correos la tarde del funeral: ver
    # ESPERA_ENTRE_AVISOS en notificaciones.py.
    ultimo_aviso = Column(DateTime, nullable=True)

    # EL HOMENAJE QUE HACE LA FAMILIA
    # Una fila de antes queda 'publicado' y 'admin', y con lo demás vacío. Quien lea
    # 'estado' trata lo vacío como publicado (ver creacion.estado_de). Los estados son
    # borrador, publicado, guardado, retirado y borrando. Guardado es «Oculto», y si
    # además tiene 'se_borra_en', la familia lo quitó y ese día se borra.
    estado = Column(String, default="publicado")
    llave_hash = Column(String, default="")             # huella de la llave del celular; la llave nunca se guarda
    creado_por = Column(String, default="admin")        # admin | familia
    ultima_edicion = Column(DateTime)
    publicado_en = Column(DateTime)                     # la primera vez; no se vuelve a vaciar
    autorizacion_en = Column(DateTime)                  # cuándo aceptó la persona responsable
    identificador_anterior = Column(String, default="") # la dirección que tenía antes de publicar
    se_borra_en = Column(DateTime)
    estado_previo = Column(String, default="")          # a dónde vuelve al deshacer
    limpieza_en = Column(DateTime)
    limpieza_fallos = Column(Integer, default=0)
    contacto_confirmado = Column(Integer, default=0)    # 1 cuando se comprobó el teléfono
    cupo_gastado = Column(Integer, default=0)           # 1 cuando su primera foto ya contó
    nombre_corto = Column(String, default="")           # lo que escribió en «Nombres», entero
    paso = Column(String, default="")                   # en qué pregunta iba
    quitado_en = Column(DateTime)
    plan = Column(String, default="")                   # basico | premium | vacío: no lo ha escogido, o es de antes
    pagado_hasta = Column(Date)                         # el último día que cubre lo pagado. Vacía: no vence
    # Las 6 letras que lleva la placa. No cambian nunca: lo grabado no se corrige.
    codigo_qr = Column(String, default="")
    autorizacion_por = Column(String, default="")       # nombre y teléfono, como estaban ese día
    autorizacion_version = Column(String, default="")
    # Fechas para recordar: lo que lee la familia el día de la partida y el del cumpleaños, y si lo quiere ver.
    mensaje_aniversario = Column(String, default="")
    mensaje_cumpleanos = Column(String, default="")
    conmemoraciones = Column(Integer, default=1)        # 1 encendida (también en los de antes), 0 apagada por la familia

    # Relaciones con otras tablas
    #
    # order_by explícito: sin ORDER BY, Postgres puede devolver las filas en el
    # orden que le convenga, y ese orden cambia cuando una fila se actualiza (por
    # ejemplo al dar un corazón a una foto). El código las recorre con reversed()
    # dando por hecho que van de la más vieja a la más nueva, así que el orden
    # tiene que pedirse, no suponerse.
    fotos_galeria = relationship("FotoGaleria", back_populates="perfil", order_by="FotoGaleria.id")
    mensajes = relationship("MensajeRecuerdo", back_populates="perfil", order_by="MensajeRecuerdo.id")
    momentos = relationship("MomentoInolvidable", back_populates="perfil")
    velas_list = relationship("VelaEncendida", back_populates="perfil", cascade="all, delete-orphan", order_by="VelaEncendida.id")
    familiares_arbol = relationship("FamiliarArbol", back_populates="perfil", cascade="all, delete-orphan")
    dibujos_arbol = relationship("DibujoArbol", cascade="all, delete-orphan")

class FotoGaleria(Base):
    __tablename__ = "fotos_galeria"
    id = Column(Integer, primary_key=True, index=True)
    url_foto = Column(String)
    perfil_id = Column(Integer, ForeignKey("perfiles.id"))
    perfil = relationship("PerfilDifunto", back_populates="fotos_galeria")
    
    # ❤️ NUEVO: CORAZONES Y COMENTARIOS DE LA GALERÍA
    likes = Column(Integer, default=0)
    comentarios = relationship("ComentarioFoto", back_populates="foto", cascade="all, delete-orphan")

# 💬 NUEVA TABLA: COMENTARIOS CORTOS POR FOTO
class ComentarioFoto(Base):
    __tablename__ = "comentarios_foto"
    id = Column(Integer, primary_key=True, index=True)
    texto = Column(String(120))
    fecha_creacion = Column(DateTime, default=datetime.datetime.utcnow)
    foto_id = Column(Integer, ForeignKey("fotos_galeria.id"))
    foto = relationship("FotoGaleria", back_populates="comentarios")

class MensajeRecuerdo(Base):
    __tablename__ = "mensajes_recuerdo"
    id = Column(Integer, primary_key=True, index=True)
    autor = Column(String)
    texto = Column(Text)
    likes = Column(Integer, default=0)
    fecha_creacion = Column(DateTime, default=datetime.datetime.utcnow)
    flor = Column(Integer, default=0)                   # 1 si se dejó una flor; puede ir sin texto
    perfil_id = Column(Integer, ForeignKey("perfiles.id"))
    perfil = relationship("PerfilDifunto", back_populates="mensajes")

class MomentoInolvidable(Base):
    __tablename__ = "momentos_inolvidables"
    id = Column(Integer, primary_key=True, index=True)
    anio = Column(String)
    titulo = Column(String)
    descripcion = Column(Text)
    perfil_id = Column(Integer, ForeignKey("perfiles.id"))
    perfil = relationship("PerfilDifunto", back_populates="momentos")

class VelaEncendida(Base):
    __tablename__ = "velas_encendidas"
    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, default="Visitante Anónimo")
    mensaje = Column(String(150), default="")
    duracion_horas = Column(Integer, default=24)
    fecha_encendida = Column(DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
    # Indexado: esta tabla es la que más crece (una fila por vela encendida) y se
    # consulta por perfil en cada visita al memorial.
    perfil_id = Column(Integer, ForeignKey("perfiles.id"), index=True)
    perfil = relationship("PerfilDifunto", back_populates="velas_list")

class FamiliarArbol(Base):
    """Una persona del árbol familiar.

    'relacion' es SIEMPRE relativa a la persona homenajeada: su nieta es "Nieta",
    aunque también sea hija de su hija. De ahí sale la generación en que se dibuja.

    Los vínculos dicen por dónde pasa el parentesco, y todos pueden ir vacíos:
      padre_id   de quién es hija esta persona (una nieta, de cuál hija)
      pareja_id  de quién es pareja (un yerno, de cuál hija)
      rama_id    por el lado de quién viene (una abuela, del papá o de la mamá)

    Vacío quiere decir "no se sabe", nunca "cuelga del homenajeado": el árbol une
    con una línea solo lo que la familia anotó y lo demás lo agrupa por generación.
    Qué vínculo cabe entre dos parentescos lo dice arbol.vinculo_permitido.

    La pareja se anota en una sola de las dos personas, y los hijos cuelgan de una
    sola: arbol.py junta a los dos y dibuja la rama debajo. Así ninguna relación
    queda guardada dos veces.
    """
    __tablename__ = "familiares_arbol"
    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String)
    relacion = Column(String)
    foto_url = Column(String, default="")
    memorial_id = Column(String, default="")
    orden = Column(Integer, default=0)
    perfil_id = Column(Integer, ForeignKey("perfiles.id"))
    perfil = relationship("PerfilDifunto", back_populates="familiares_arbol")

    padre_id = Column(Integer, ForeignKey("familiares_arbol.id"), nullable=True, index=True)
    pareja_id = Column(Integer, ForeignKey("familiares_arbol.id"), nullable=True)
    rama_id = Column(Integer, nullable=True)
    otra_pareja = Column(Integer, nullable=True)    # 1 = hijo solo del homenajeado, no de su pareja anotada

    vive = Column(Integer, nullable=True)           # 1 vive, 0 falleció, vacío = no se dijo
    nacimiento = Column(String, default="")         # texto libre: "1951" o "12 de mayo de 1951"
    fallecimiento = Column(String, default="")
    nota = Column(String, default="")               # una frase de la familia sobre esta persona

class DibujoArbol(Base):
    """Un árbol ya acomodado: la salida de arbol.componer, tal cual.

    No es información de la familia sino un resultado guardado, y se puede vaciar
    sin perder nada. Existe porque acomodar a una familia grande cuesta varios
    segundos en el servidor gratuito, que además olvida la memoria cada vez que se
    reinicia: así se calcula una vez por cambio y no una vez por visita.
    """
    __tablename__ = "dibujos_arbol"
    id = Column(Integer, primary_key=True)
    # Se va con su memorial aunque lo borre una versión del sitio que no conoce esta tabla.
    perfil_id = Column(Integer, ForeignKey("perfiles.id", ondelete="CASCADE"), index=True)
    clave = Column(String, index=True)              # huella de lo que se dibujó y del motor que lo hizo
    contenido = Column(Text)

class Cupo(Base):
    """Cuántas cosas se han gastado hoy, o este mes, en todo el sitio.

    Es lo que impide que una sola persona llene la nube gratuita. 'dia' es el día en
    Colombia ('2026-12-24') o el mes ('2026-12'); 'que', lo que se cuenta.
    """
    __tablename__ = "cupos"
    dia = Column(String, primary_key=True)
    que = Column(String, primary_key=True)
    cuantos = Column(Integer, nullable=False, default=0, server_default="0")

class Reporte(Base):
    """El aviso de un problema en un homenaje. No guarda ninguna dirección de quien avisa."""
    __tablename__ = "reportes"
    id = Column(Integer, primary_key=True)
    perfil_id = Column(Integer, ForeignKey("perfiles.id", ondelete="CASCADE"), index=True)
    motivo = Column(String, nullable=False)
    texto = Column(String, default="")
    telefono = Column(String, default="")
    creado_en = Column(DateTime, default=datetime.datetime.utcnow)
    atendido = Column(Integer, default=0)

# ==========================================
# LA BASE SE PONE AL DÍA AL ARRANCAR
# ==========================================
# create_all solo crea tablas: a las que ya existen no les agrega nada. Cada
# columna nueva se agrega aparte, y una sola vez: primero se mira si está. Antes
# cada arranque pedía las 28 y se tragaba el error de las 28, así que una que
# faltara de verdad tampoco se notaba.
_columnas_vistas = {}


def _con_tope(hacer):
    """Corre hacer(conexión) en su propia transacción. Tres intentos.

    En Postgres espera un candado 5 segundos como mucho: cambiar una tabla la
    cierra, y si una visita la tiene ocupada es mejor soltar y repetir que dejar
    a todos esperando.
    """
    for intento in range(3):
        try:
            with engine.begin() as conn:
                if engine.dialect.name == "postgresql":
                    conn.execute(text("SET LOCAL lock_timeout = '5s'"))
                return hacer(conn)
        except DBAPIError:
            if intento == 2:
                raise
            time.sleep(1 + intento)


def _columnas_de(tabla, conn=None):
    if conn is not None or tabla not in _columnas_vistas:
        _columnas_vistas[tabla] = {c["name"] for c in inspect(conn or engine).get_columns(tabla)}
    return _columnas_vistas[tabla]


def migra_columna(tabla: str, nombre: str, tipo: str) -> bool:
    """Agrega la columna si falta. Contesta True solo si la agregó.

    Dos procesos a la vez: el segundo choca, repite, la encuentra y contesta False.
    """
    if nombre in _columnas_de(tabla):
        return False

    def hacer(conn):
        if nombre in _columnas_de(tabla, conn):
            return False
        conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}"))
        return True

    nueva = _con_tope(hacer)
    _columnas_vistas[tabla].add(nombre)
    return nueva


# Las que se agregaron antes de que las familias pudieran crear su homenaje: tabla, columna, tipo.
COLUMNAS_ANTES = [
    ("perfiles", "velas", "INTEGER DEFAULT 0"),
    ("fotos_galeria", "likes", "INTEGER DEFAULT 0"),
    ("perfiles", "interacciones_hoy", "INTEGER DEFAULT 0"),
    ("perfiles", "dia_interacciones", "VARCHAR DEFAULT ''"),
    ("perfiles", "audio_voz", "VARCHAR DEFAULT ''"),
    ("perfiles", "tema_visual", "VARCHAR DEFAULT 'noche'"),
    ("perfiles", "mapa_lat", "VARCHAR DEFAULT ''"),
    ("perfiles", "mapa_lng", "VARCHAR DEFAULT ''"),
    ("perfiles", "mapa_direccion", "VARCHAR DEFAULT ''"),
    ("perfiles", "mapa_descripcion", "VARCHAR DEFAULT ''"),
    ("perfiles", "mapa_privacidad", "VARCHAR DEFAULT 'publico'"),
    ("perfiles", "fecha_creacion", "TIMESTAMP"),
    ("perfiles", "contacto_nombre", "VARCHAR DEFAULT ''"),
    ("perfiles", "contacto_telefono", "VARCHAR DEFAULT ''"),
    ("perfiles", "contacto_email", "VARCHAR DEFAULT ''"),
    ("perfiles", "estado_pago", "VARCHAR DEFAULT 'pendiente'"),
    ("perfiles", "notas_internas", "TEXT DEFAULT ''"),
    ("perfiles", "ultimo_aviso", "TIMESTAMP"),
    ("perfiles", "pin_hash", "VARCHAR DEFAULT ''"),
    ("perfiles", "pin_debil", "INTEGER DEFAULT 1"),
    ("familiares_arbol", "padre_id", "INTEGER"),
    ("familiares_arbol", "pareja_id", "INTEGER"),
    ("familiares_arbol", "rama_id", "INTEGER"),
    ("familiares_arbol", "otra_pareja", "INTEGER"),
    ("familiares_arbol", "vive", "INTEGER"),
    ("familiares_arbol", "nacimiento", "VARCHAR"),
    ("familiares_arbol", "fallecimiento", "VARCHAR"),
    ("familiares_arbol", "nota", "VARCHAR"),
]

# Lo que necesita un homenaje hecho por la familia. Una fila que ya existía queda
# publicada, creada por 'admin' y con lo demás vacío: se comporta igual que siempre.
COLUMNAS_CREACION = [
    ("estado", "VARCHAR DEFAULT 'publicado'"),
    ("llave_hash", "VARCHAR DEFAULT ''"),
    ("creado_por", "VARCHAR DEFAULT 'admin'"),
    ("ultima_edicion", "TIMESTAMP"),
    ("publicado_en", "TIMESTAMP"),
    ("autorizacion_en", "TIMESTAMP"),
    ("identificador_anterior", "VARCHAR DEFAULT ''"),
    ("se_borra_en", "TIMESTAMP"),
    ("estado_previo", "VARCHAR DEFAULT ''"),
    ("limpieza_en", "TIMESTAMP"),
    ("limpieza_fallos", "INTEGER DEFAULT 0"),
    ("contacto_confirmado", "INTEGER DEFAULT 0"),
    ("cupo_gastado", "INTEGER DEFAULT 0"),
    ("nombre_corto", "VARCHAR DEFAULT ''"),
    ("paso", "VARCHAR DEFAULT ''"),
    ("quitado_en", "TIMESTAMP"),
    ("plan", "VARCHAR DEFAULT ''"),
    ("codigo_qr", "VARCHAR DEFAULT ''"),
    ("autorizacion_por", "VARCHAR DEFAULT ''"),
    ("autorizacion_version", "VARCHAR DEFAULT ''"),
    ("pagado_hasta", "DATE"),
]

# Fechas para recordar (27 dic 2026). Un homenaje que ya existía queda con la sección
# encendida y sin mensajes propios: se le leen las fechas que ya tenía.
COLUMNAS_FECHAS = [
    ("perfiles", "mensaje_aniversario", "VARCHAR DEFAULT ''"),
    ("perfiles", "mensaje_cumpleanos", "VARCHAR DEFAULT ''"),
    ("perfiles", "conmemoraciones", "INTEGER DEFAULT 1"),
    ("mensajes_recuerdo", "flor", "INTEGER DEFAULT 0"),
]

# El de la llave impide que dos toques seguidos creen dos homenajes, y el del
# código que dos homenajes compartan una placa. Sin esos dos no se arranca.
INDICES = [
    ("ix_familiares_arbol_padre_id", "CREATE INDEX IF NOT EXISTS ix_familiares_arbol_padre_id ON familiares_arbol (padre_id)"),
    ("ix_velas_encendidas_perfil_id", "CREATE INDEX IF NOT EXISTS ix_velas_encendidas_perfil_id ON velas_encendidas (perfil_id)"),
    ("ux_perfiles_llave", "CREATE UNIQUE INDEX IF NOT EXISTS ux_perfiles_llave ON perfiles (llave_hash) WHERE llave_hash <> ''"),
    ("ix_perfiles_anterior", "CREATE INDEX IF NOT EXISTS ix_perfiles_anterior ON perfiles (identificador_anterior) WHERE identificador_anterior <> ''"),
    ("ix_perfiles_limpieza", "CREATE INDEX IF NOT EXISTS ix_perfiles_limpieza ON perfiles (estado, ultima_edicion) WHERE estado <> 'publicado'"),
    ("ux_perfiles_codigo", "CREATE UNIQUE INDEX IF NOT EXISTS ux_perfiles_codigo ON perfiles (codigo_qr) WHERE codigo_qr <> ''"),
]
INDICES_OBLIGATORIOS = ("ux_perfiles_llave", "ux_perfiles_codigo")


def migrar() -> int:
    """Tablas, columnas, índices y revisión, en ese orden. Contesta cuántas columnas agregó.

    Si al final falta algo sin lo que no se puede trabajar, no deja abrir la
    aplicación: Render sigue entonces con la versión anterior, que sí funciona.
    """
    _con_tope(lambda conn: Base.metadata.create_all(bind=conn))

    _columnas_vistas.clear()
    todas = COLUMNAS_ANTES + [("perfiles", nombre, tipo) for nombre, tipo in COLUMNAS_CREACION] + COLUMNAS_FECHAS
    agregadas = 0
    for tabla, nombre, tipo in todas:
        try:
            agregadas += migra_columna(tabla, nombre, tipo)
        except DBAPIError as e:
            # Solo el tipo: el mensaje de la base puede traer datos de una familia.
            print(f"Aviso: no se pudo agregar {tabla}.{nombre} ({type(e).__name__}).", flush=True)

    for nombre, orden in INDICES:
        try:
            _con_tope(lambda conn: conn.execute(text(orden)))
        except DBAPIError as e:
            print(f"Aviso: no se pudo crear el índice {nombre} ({type(e).__name__}).", flush=True)

    # Se vuelve a preguntar a la base: lo que se cree tener no cuenta.
    _columnas_vistas.clear()
    faltan = [f"{tabla}.{nombre}" for tabla, nombre, _ in todas if nombre not in _columnas_de(tabla)]
    unicos = {i["name"] for i in inspect(engine).get_indexes("perfiles") if i.get("unique")}
    faltan += [nombre for nombre in INDICES_OBLIGATORIOS if nombre not in unicos]
    if faltan:
        raise RuntimeError("La base de datos no quedó al día. Falta: " + ", ".join(faltan))
    return agregadas


COLUMNAS_AGREGADAS = migrar()

# ==========================================
# 🌳 FASE 2 · La familia deja de vivir en dos lugares
# ==========================================
# 'esposa' e 'hijos' eran texto suelto y pasaron al Árbol Familiar. Esa mudanza
# corría en cada arranque desde el 30 de julio de 2026 y ya terminó. Se quitó
# porque deshacía lo que la familia corrige: al arreglar una tilde o quitar a
# alguien, el nombre viejo volvía a aparecer en el siguiente arranque.
#
# Las columnas viejas NO se borran: quedan como respaldo del texto original.
