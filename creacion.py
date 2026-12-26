"""Lo que hace falta para que una familia cree, publique y quite su homenaje sola.

Aquí viven las reglas, no las rutas: nada de este archivo recibe una petición ni
importa main. Lo que falla se dice con una excepción, y la ruta la convierte en su
respuesta: NoEsta en 404, Choque en 409, NoAhora en 503 y ValueError en 400.

Un «homenaje de familia» es el que tiene creado_por='familia'. Los memoriales de
antes no pasan por casi nada de esto, y se comportan igual que siempre.
"""

import datetime
import hashlib
import logging
import re
import secrets
import threading
import unicodedata

from sqlalchemy import Date, DateTime, and_, bindparam, case, func, insert, literal, null, or_, select, text, update
from sqlalchemy.exc import IntegrityError

import database
import notificaciones
import planes
from notificaciones import _entero_env

log = logging.getLogger("legados.creacion")

_Perfil = database.PerfilDifunto

UN_ANIO = datetime.timedelta(days=365)       # lo que dura un borrador que nadie toca
UN_MES = datetime.timedelta(days=30)         # lo que hay para arrepentirse después de quitarlo
ENTRE_LIMPIEZAS = 6 * 60 * 60                # segundos
POR_VUELTA = 20
FALLOS_PARA_AVISAR = 5

TOPE_FOTOS_DIA = max(0, _entero_env("TOPE_FOTOS_DIA", 300))
TOPE_FOTOS_MES = max(0, _entero_env("TOPE_FOTOS_MES", 1500))
# Lo que cabe en un día en un homenaje sin pagar: uno premium lleno, y que no se lleve las de todos.
TOPE_FOTOS_HOMENAJE = max(0, _entero_env("TOPE_FOTOS_HOMENAJE", 200))
SIN_TOPE = 2147483647

CAMBIO_HACE_UN_MOMENTO = "Este homenaje cambió hace un momento. Vuelve a abrirlo."
NO_ALCANZO = "No alcanzó a guardarse. Inténtalo otra vez."

# Lo que acepta la persona responsable. Un texto que ya se usó no se corrige ni se borra: se agrega
# el "2" y se cambia la versión. Así siempre se sabe qué leyó cada quien.
VERSION_AUTORIZACION = "1"
AUTORIZACIONES = {
    "1": "Soy responsable de este homenaje. Quien recordamos aquí falleció, y soy de su familia o una persona cercana. "
         "Las personas vivas que aparecen me dieron permiso. Si hay menores de edad, me lo dieron sus padres. "
         "Acepto que Legados Angels guarde y muestre lo que pusimos.",
}


class NoEsta(Exception):
    """No existe, o ya se está borrando. La ruta contesta 404."""


class Choque(Exception):
    """La ruta contesta 409 con el texto de str(error)."""


class NoAhora(Exception):
    """La ruta contesta 503 con el texto de str(error), y con Retry-After solo si trae `esperar`."""

    def __init__(self, texto, esperar=None):
        super().__init__(texto)
        self.esperar = esperar


# ==========================================
# HORA
# ==========================================

def _ahora():
    return datetime.datetime.utcnow()


def dia_colombia(ahora=None) -> datetime.date:
    """El día que se vive en Colombia. `ahora` va en UTC, sin zona."""
    return ((ahora or _ahora()) + planes._COLOMBIA).date()


def _orden(sql):
    """Una orden con sus fechas marcadas como fechas.

    Sin eso, SQLite las guarda escritas distinto a como las guarda el modelo, y
    después no se pueden comparar unas con otras.
    """
    fechas = [n for n in ("ahora", "en_30_dias", "hace_un_anio") if f":{n}" in sql]
    return text(sql).bindparams(*[bindparam(n, type_=DateTime) for n in fechas])


# ==========================================
# LLAVE
# ==========================================

def huella_llave(llave: str) -> str:
    """Lo único que queda en la base: con la huella no se puede volver a la llave."""
    return hashlib.sha256((llave or "").encode("utf-8", "replace")).hexdigest()


def llave_nueva() -> str:
    return secrets.token_hex(16)


def llave_valida(llave: str) -> bool:
    return isinstance(llave, str) and re.fullmatch(r"[0-9a-f]{32}", llave) is not None


# ==========================================
# TEXTOS QUE ESCRIBE LA GENTE
# ==========================================

def texto_limpio(texto: str) -> str:
    """Una sola línea, sin espacios repetidos ni caracteres que no se ven.

    Los que no se ven llegan al copiar de WhatsApp, y algunos la base no los recibe.
    """
    visibles = []
    for c in str(texto or ""):
        tipo = unicodedata.category(c)
        if tipo == "Cc":
            visibles.append(" ")
        elif tipo not in ("Cf", "Cs"):
            visibles.append(c)
    return " ".join("".join(visibles).split())


def _sin_tildes(texto: str) -> str:
    partes = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(c for c in partes if unicodedata.category(c) not in ("Mn", "Cf"))


def sobran(texto: str, caben: int) -> str:
    """El aviso de un texto muy largo, o vacío si cabe."""
    n = len(texto) - caben
    return "" if n <= 0 else "Sobra 1 letra." if n == 1 else f"Sobran {n} letras."


def armar_nombre(nombres: str, apellidos: str) -> str:
    return texto_limpio(f"{nombres or ''} {apellidos or ''}")


def partir_nombre(nombre: str, nombre_corto: str) -> tuple:
    """(nombres, apellidos). Si no se sabe dónde se parte, todo queda en los nombres."""
    nombre, corto = nombre or "", nombre_corto or ""
    if corto and nombre.startswith(corto + " "):
        return corto, nombre[len(corto) + 1:]
    return nombre, ""


def revisar_responsable(nombre: str, telefono: str) -> tuple:
    """Los dos datos limpios, o ValueError con el primer error."""
    nombre = texto_limpio(nombre)
    if not any(unicodedata.category(c).startswith("L") for c in nombre):
        raise ValueError("Falta el nombre de la persona responsable.")
    if sobran(nombre, 120):
        raise ValueError(sobran(nombre, 120))

    # Las rayas largas son las que pone un teléfono al copiar el contacto.
    telefono = "".join("-" if unicodedata.category(c) == "Pd" else c for c in texto_limpio(telefono))
    if not telefono:
        raise ValueError("Falta el teléfono de la persona responsable.")
    cifras = sum(c in "0123456789" for c in telefono)
    if len(telefono) > 30 or not 7 <= cifras <= 15 or not re.fullmatch(r"[0-9 +\-.()]+", telefono):
        raise ValueError("Revisa el teléfono de la persona responsable.")
    return nombre, telefono


# ==========================================
# LA CLAVE DE LA FAMILIA
# ==========================================
# Las que alguien probaría primero, ya igualadas. Las de menos de 6 están porque
# también se le preguntan a un PIN de antes.
CLAVES_FACILES = frozenset("""
0000 1111 1234 4321 0123 9999 12345 54321
123123 321321 112233 332211 121212 212121 101010 123321 456456 789789 147258 159753 147852 258456 142536
1234qwer qwerty qwertyuiop qwerty123 qwerty1234 asdfgh asdfghjkl asdf1234 zxcvbn zxcvbnm 1q2w3e 1q2w3e4r 1qaz2wsx
abcdef abcdefg abcdefgh abc123 abcd1234 a12345 a123456 aa1234 aaa111 123abc 123456a
contrasena contrasena1 contrasena123 password password1 password123 clave1 clave12 clave123 clave1234 miclave laclave claves
admin1 admin123 administrador usuario invitado familia familia1 familia123 familia1234 mifamilia lafamilia
homenaje homenajes homenaje1 homenaje123 memorial memoriales legados legado legados123 legadosangels angels angeles
colombia colombia1 colombia123 bogota medellin teamo1 teamo123 teamomucho tequiero tequiero1 tequieromucho
teextrano teextranamos abuela abuelo abuelita abuelito mamita papito querida querido recuerdo recuerdos
siempre porsiempre parasiempre descansaenpaz enmemoria
""".split())
_EN_FILA = "01234567890123456789"


def igualar_clave(texto: str) -> str:
    """Minúsculas, sin tildes y sin espacios: «Clavel 1948» y «clavel1948» son la misma."""
    return "".join(c for c in _sin_tildes(texto) if not c.isspace())


def clave_facil(clave: str) -> bool:
    """¿Es de las primeras que alguien probaría? Recibe la clave ya igualada."""
    return (clave in CLAVES_FACILES or len(set(clave)) <= 1
            or (len(clave) >= 4 and (clave in _EN_FILA or clave in _EN_FILA[::-1])))


_MESES = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()


def _a_la_vista_de_todos(perfil) -> set:
    """Las palabras y los números que cualquiera lee en el homenaje: el nombre, las fechas y los años."""
    pedazos = set(re.findall(r"[a-z0-9]+", _sin_tildes(getattr(perfil, "nombre", ""))))
    fechas = [_sin_tildes(getattr(perfil, "fechas", ""))]
    fechas += [_sin_tildes(getattr(m, "anio", "")) for m in getattr(perfil, "momentos", None) or []]
    for palabra in re.findall(r"[a-z]+|[0-9]+", " ".join(fechas)):
        if palabra.isdigit():
            numero = str(int(palabra))
            pedazos |= {palabra, numero, numero.zfill(2)}
            if len(palabra) == 4:
                pedazos.add(palabra[2:])          # 1948 también se escribe 48
        else:
            mes = "septiembre" if palabra == "setiembre" else palabra
            if mes in _MESES:
                numero = str(_MESES.index(mes) + 1)
                pedazos |= {palabra, mes, mes[:3], numero, numero.zfill(2)}
    return (pedazos | {"de", "del"}) - {""}


def _se_puede_leer(clave: str, perfil) -> bool:
    """¿La clave está hecha solo de pedazos del homenaje? «Rosalba 1948» sí; «Clavel 1948» no."""
    limpia = re.sub(r"[^a-z0-9]", "", clave)       # 12/03/1948 es la misma fecha
    pedazos = _a_la_vista_de_todos(perfil)
    llega = {0}
    for i in range(len(limpia)):
        if i in llega:
            llega |= {i + len(p) for p in pedazos if limpia.startswith(p, i)}
    return bool(limpia) and len(limpia) in llega


def revisar_clave(clave: str, perfil) -> str:
    """La clave igualada, lista para guardar, o ValueError con el primer error."""
    clave = igualar_clave(clave)
    if len(clave) < 6 or not any(c.isalnum() for c in clave):
        raise ValueError("A la clave le faltan letras o números. Necesita 6 o más.")
    if len(clave) > 20:
        raise ValueError("La clave quedó muy larga. Caben hasta 20 letras o números.")
    if not all("!" <= c <= "~" for c in clave):    # un encabezado no puede llevar otra cosa
        raise ValueError("A la clave le faltan letras o números. Necesita 6 o más.")
    if clave_facil(clave):
        raise ValueError("Esa clave es de las primeras que alguien probaría. Escoge otra, por favor.")
    if _se_puede_leer(clave, perfil):
        raise ValueError("Eso se puede leer en el homenaje y alguien lo adivinaría. Escoge otra, por favor.")
    return clave


# ==========================================
# LA DIRECCIÓN Y EL CÓDIGO DE LA PLACA
# ==========================================
_LETRAS_FINAL = "bcdfghjkmnpqrstvwxyz23456789"
# Sin las que se confunden al copiarlas de una placa, y sin vocales para que no se
# forme ninguna palabra. Son las mismas del dibujo del código.
LETRAS_CODIGO = "23456789cdfhjkmprtvwxy"


def _al_azar(letras: str) -> str:
    return "".join(secrets.choice(letras) for _ in range(6))


def _parte_del_nombre(nombre: str) -> str:
    entera = "-".join(re.findall(r"[a-z0-9]+", _sin_tildes(nombre)))
    if len(entera) > 40:
        # Hasta 40, y sin dejar una palabra por la mitad, salvo que sea una sola.
        entera = entera[:41].rsplit("-", 1)[0][:40] if "-" in entera[:41] else entera[:40]
    return entera or "homenaje"


def identificador_nuevo(conn, nombre: str, final: str = "") -> str:
    """Una dirección que nadie tiene ni tuvo. Con `final` prueba primero esas 6 letras."""
    parte = _parte_del_nombre(nombre)
    finales = ([final] if final else []) + [_al_azar(_LETRAS_FINAL) for _ in range(3)]
    for ultimas in finales:
        completo = f"{parte}-{ultimas}"
        ocupado = conn.execute(select(_Perfil.id).where(
            or_(_Perfil.identificador == completo, _Perfil.identificador_anterior == completo)).limit(1)).first()
        if ocupado is None:
            return completo
    raise NoAhora(NO_ALCANZO, esperar=2)


def codigo_nuevo() -> str:
    """Al azar y no en orden: con el código de una placa no se saca el de otra."""
    return _al_azar(LETRAS_CODIGO)


_Q1 = _orden("""UPDATE perfiles SET codigo_qr=:codigo WHERE id=:id AND coalesce(codigo_qr,'')=''""")


def codigo_de(perfil_id: int) -> str:
    """El código de la placa. Si todavía no tiene, se lo pone. Una vez puesto no cambia nunca."""
    for _ in range(4):
        with database.engine.connect() as conn:
            fila = conn.execute(select(_Perfil.codigo_qr).where(_Perfil.id == perfil_id)).first()
        if fila is None:
            raise NoEsta()
        if fila[0]:
            return fila[0]
        try:
            with database.engine.begin() as conn:
                conn.execute(_Q1, {"codigo": codigo_nuevo(), "id": perfil_id})
        except IntegrityError:
            pass    # otro homenaje ya tiene ese código: se saca otro
        # Y se vuelve a leer: si dos procesos lo intentan, vale el del primero.
    raise NoAhora(NO_ALCANZO, esperar=2)


def poner_codigos() -> int:
    """Le pone código a todo el que no tenga. Corre en el hilo de arranque; contesta a cuántos les faltaba."""
    with database.engine.connect() as conn:
        faltan = conn.execute(select(_Perfil.id).where(func.coalesce(_Perfil.codigo_qr, "") == "")).scalars().all()
    puestos = 0
    for perfil_id in faltan:
        try:
            codigo_de(perfil_id)
            puestos += 1
        except Exception as e:
            log.warning("El homenaje %s sigue sin código (%s)", perfil_id, type(e).__name__)
    return puestos


def direccion_qr(codigo: str, base: str = "") -> str:
    """Lo que lleva la placa. Sin código no hay dirección: una a medias no se puede grabar."""
    return f"{(base or notificaciones.URL_BASE).rstrip('/')}/q/{codigo}" if codigo else ""


# ==========================================
# CREAR
# ==========================================

def buscar_por_llave(llave: str):
    """El id del homenaje que abre esa llave, o None."""
    if not llave_valida(llave):
        return None
    with database.engine.connect() as conn:
        return conn.execute(select(_Perfil.id).where(_Perfil.llave_hash == huella_llave(llave))).scalar()


def crear_borrador(llave: str, nombres: str, apellidos: str = "") -> tuple:
    """(id, si es nuevo). Dos toques seguidos con la misma llave dan el mismo homenaje.

    Todos los valores van a la vista: con los que trae el modelo, abriría con la
    clave 0000 y saldría con una foto de paisaje ajena.
    """
    if not llave_valida(llave):
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")
    ahora = _ahora()
    for _ in range(3):
        ya = buscar_por_llave(llave)
        if ya is not None:
            return ya, False
        try:
            with database.engine.begin() as conn:
                nombre = armar_nombre(nombres, apellidos)
                hecho = conn.execute(insert(_Perfil).values(
                    identificador=identificador_nuevo(conn, nombre), nombre=nombre,
                    nombre_corto=armar_nombre(nombres, ""),
                    estado="borrador", creado_por="familia",
                    llave_hash=huella_llave(llave), codigo_qr=codigo_nuevo(),
                    pin_familia="", pin_hash="sin-clave", pin_debil=0,
                    foto_perfil="", foto_portada="", audio_voz="",
                    fechas="", biografia="", en_memoria_de="", cancion_favorita="", paso="",
                    estado_pago="pendiente", plan="",      # vacío: todavía nadie lo ha escogido
                    fecha_creacion=ahora, ultima_edicion=ahora))
                return hecho.inserted_primary_key[0], True
        except IntegrityError:
            pass    # la misma llave, dos veces a la vez; o una dirección o un código repetidos
    ya = buscar_por_llave(llave)
    if ya is not None:
        return ya, False
    raise NoAhora(NO_ALCANZO, esperar=2)


def enlace_nuevo(perfil_id: int, llave: str = "") -> str:
    """Una llave nueva. La anterior deja de abrir en ese momento.

    Puede traerla el celular, como al crear: si la respuesta se pierde por la
    señal, él ya la conoce y no se queda sin permiso.
    """
    if llave and not llave_valida(llave):
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")
    llave = llave or llave_nueva()
    try:
        with database.engine.begin() as conn:
            hubo = conn.execute(text("UPDATE perfiles SET llave_hash=:huella WHERE id=:id AND coalesce(estado,'')<>'borrando'"),
                                {"huella": huella_llave(llave), "id": perfil_id}).rowcount
    except IntegrityError:      # esa llave ya abre otro homenaje
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")
    if not hubo:
        raise NoEsta()
    return llave


_R1 = _orden("""UPDATE perfiles SET llave_hash=:huella WHERE id=:id AND coalesce(llave_hash,'')=''""")


def reconocer(perfil_id: int) -> str:
    """La llave para el primer celular que se reconoce en un memorial de antes."""
    llave = llave_nueva()
    with database.engine.begin() as conn:
        fila = conn.execute(select(_Perfil.creado_por).where(_Perfil.id == perfil_id)).first()
        if fila is None:
            raise NoEsta()
        if fila[0] == "familia" or not conn.execute(_R1, {"huella": huella_llave(llave), "id": perfil_id}).rowcount:
            raise Choque("Ya hay un celular reconocido. Pídele el enlace, o escríbenos.")
    return llave


# ==========================================
# ESTADOS
# ==========================================

def estado_de(perfil) -> str:
    """borrador, publicado, guardado, retirado o borrando. Vacío es publicado: así están los de antes."""
    return perfil.estado or "publicado"


def a_la_vista(perfil, ahora=None) -> bool:
    """¿Lo ven las visitas? Es la única forma de preguntarlo."""
    return estado_de(perfil) == "publicado" and not planes.falta_pago(perfil, ahora)


# Cada cambio es una sola orden con su condición adentro: nunca se lee, se decide y se
# guarda. Si llegan dos a la vez, gana la primera y la otra no toca ninguna fila.
_ORDENES = {
    "publicar": _orden("""UPDATE perfiles SET estado='publicado', publicado_en=:ahora, autorizacion_en=:ahora,
       autorizacion_por=:quien, autorizacion_version=:version,
       contacto_nombre=:nombre, contacto_telefono=:telefono, contacto_confirmado=0,
       plan=coalesce(nullif(plan,''),:plan),
       identificador=:definitivo, identificador_anterior=:anterior, ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND estado='borrador' AND publicado_en IS NULL
   AND coalesce(pin_hash,'') NOT IN ('', 'sin-clave')"""),
    "borrar_borrador": _orden("""UPDATE perfiles SET estado='borrando', llave_hash='', ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND estado='borrador' AND publicado_en IS NULL"""),
    "guardar": _orden("""UPDATE perfiles SET estado='guardado', se_borra_en=NULL, quitado_en=NULL, estado_previo='', ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND coalesce(nullif(estado,''),'publicado')='publicado'"""),
    "mostrar": _orden("""UPDATE perfiles SET estado='publicado', se_borra_en=NULL, quitado_en=NULL, estado_previo='', ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND estado='guardado'"""),
    "quitar": _orden("""UPDATE perfiles SET estado_previo=coalesce(nullif(estado,''),'publicado'), estado='guardado',
       se_borra_en=:en_30_dias, quitado_en=:ahora, ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia'
   AND (coalesce(nullif(estado,''),'publicado')='publicado' OR (estado='guardado' AND se_borra_en IS NULL))"""),
    "deshacer": _orden("""UPDATE perfiles SET estado=CASE WHEN estado_previo IN ('publicado','guardado') THEN estado_previo ELSE 'guardado' END,
       se_borra_en=NULL, quitado_en=NULL, estado_previo='', ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND estado='guardado' AND se_borra_en IS NOT NULL"""),
    # No pisa a dónde volvía si la familia ya lo había quitado: «Deshacer» lo sigue necesitando.
    "retirar": _orden("""UPDATE perfiles SET estado_previo=CASE WHEN se_borra_en IS NOT NULL THEN estado_previo
                                       ELSE coalesce(nullif(estado,''),'publicado') END,
       estado='retirado'
 WHERE id=:id AND coalesce(nullif(estado,''),'publicado') IN ('publicado','guardado')"""),
    # Da 30 días nuevos a uno quitado: mientras estuvo en revisión nadie pudo deshacerlo.
    "volver_a_mostrar": _orden("""UPDATE perfiles SET estado=CASE WHEN se_borra_en IS NOT NULL THEN 'guardado'
                                WHEN estado_previo IN ('publicado','guardado') THEN estado_previo
                                ELSE 'guardado' END,
       estado_previo=CASE WHEN se_borra_en IS NOT NULL THEN estado_previo ELSE '' END,
       se_borra_en=CASE WHEN se_borra_en IS NOT NULL THEN :en_30_dias ELSE NULL END
 WHERE id=:id AND estado='retirado'"""),
    "borrar_desde_panel": _orden("""UPDATE perfiles SET estado='borrando', llave_hash=''
 WHERE id=:id AND creado_por='familia' AND coalesce(estado,'')<>'borrando'"""),
}

# Qué quiere decir que ya estaba así. Repetir un botón por mala señal no da error.
_YA_ESTABA = {
    "publicar": lambda f: f.publicado_en is not None,
    "borrar_borrador": lambda f: f.estado == "borrando",
    "guardar": lambda f: f.estado == "guardado" and f.se_borra_en is None,
    "mostrar": lambda f: estado_de(f) == "publicado",
    "quitar": lambda f: f.estado == "guardado" and f.se_borra_en is not None,
    "deshacer": lambda f: estado_de(f) == "publicado" or (f.estado == "guardado" and f.se_borra_en is None),
    "retirar": lambda f: f.estado == "retirado",
    "volver_a_mostrar": lambda f: estado_de(f) in ("publicado", "guardado"),
    "borrar_desde_panel": lambda f: f.estado == "borrando",
}
_BORRAN = ("borrar_borrador", "borrar_desde_panel")


def _como_quedo(conn, perfil_id):
    # Con las columnas del modelo: leídas con text(), en SQLite las fechas salen como texto.
    return conn.execute(select(_Perfil.identificador, _Perfil.nombre, _Perfil.estado, _Perfil.publicado_en,
                               _Perfil.se_borra_en, _Perfil.quitado_en).where(_Perfil.id == perfil_id)).first()


def _valores_de_publicar(conn, perfil_id, ahora, valores, final_nuevo):
    fila = _como_quedo(conn, perfil_id)
    if fila is None:
        raise NoEsta()
    # La dirección toma el nombre de hoy y conserva las 6 letras del final.
    final = "" if final_nuevo else (re.findall(rf"-([{_LETRAS_FINAL}]{{6}})$", fila.identificador or "") or [""])[0]
    definitivo = fila.identificador
    if f"{_parte_del_nombre(fila.nombre)}-{final}" != fila.identificador:
        definitivo = identificador_nuevo(conn, fila.nombre, final)
    return {
        "id": perfil_id, "ahora": ahora, "definitivo": definitivo,
        "anterior": fila.identificador if definitivo != fila.identificador else "",
        "nombre": valores["nombre"], "telefono": valores["telefono"], "version": valores["version"],
        "quien": f"{valores['nombre']}, {valores['telefono']}",
        # Quien publica sin haber escogido (una página vieja que quedó abierta) no se frena por eso.
        "plan": planes.PLAN_INICIAL,
    }


def cambiar_estado(orden: str, perfil_id: int, **valores) -> dict:
    """Lanza un cambio de estado y contesta cómo quedó la fila.

    A "publicar" se le pasan nombre, telefono y version, ya revisados. Si no se pudo:
    NoEsta, o Choque con el texto para la persona.
    """
    sql = _ORDENES[orden]
    ahora = valores.pop("ahora", None) or _ahora()
    if orden == "publicar" and valores["version"] not in AUTORIZACIONES:
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")

    for intento in range(3):
        try:
            with database.engine.begin() as conn:
                if orden == "publicar":
                    datos = _valores_de_publicar(conn, perfil_id, ahora, valores, final_nuevo=intento > 0)
                else:
                    datos = {"id": perfil_id}
                    if ":ahora" in sql.text:
                        datos["ahora"] = ahora
                    if ":en_30_dias" in sql.text:
                        datos["en_30_dias"] = ahora + UN_MES
                cambio = conn.execute(sql, datos).rowcount
                fila = _como_quedo(conn, perfil_id)
            break
        except IntegrityError:
            if orden != "publicar":
                raise
    else:
        raise NoAhora(NO_ALCANZO, esperar=2)    # tres direcciones seguidas estaban ocupadas

    if not cambio:
        if fila is None or (fila.estado == "borrando" and orden not in _BORRAN):
            raise NoEsta()
        if not _YA_ESTABA[orden](fila):
            if orden == "borrar_borrador" and fila.publicado_en is not None:
                raise Choque("Ya se publicó una vez. Puedes quitarlo, y se borra a los 30 días.")
            raise Choque(CAMBIO_HACE_UN_MOMENTO)
    if orden in _BORRAN:
        hay_que_limpiar.set()
    return {"estado": estado_de(fila), "se_borra_en": fila.se_borra_en, "quitado_en": fila.quitado_en,
            "identificador": fila.identificador}


_A1 = _orden("""UPDATE perfiles SET contacto_nombre=:nombre, contacto_telefono=:telefono,
       contacto_confirmado=CASE WHEN coalesce(contacto_telefono,'')=:telefono THEN contacto_confirmado ELSE 0 END,
       autorizacion_en=:ahora, autorizacion_por=:quien, autorizacion_version=:version, ultima_edicion=:ahora
 WHERE id=:id AND creado_por='familia' AND publicado_en IS NOT NULL AND coalesce(estado,'')<>'borrando'""")


def cambiar_responsable(perfil_id: int, nombre: str, telefono: str, version: str) -> dict:
    """Otra persona queda como responsable, o la misma corrige sus datos. Los datos van ya revisados."""
    if version not in AUTORIZACIONES:
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")
    ahora = _ahora()
    with database.engine.begin() as conn:
        cambio = conn.execute(_A1, {"id": perfil_id, "nombre": nombre, "telefono": telefono, "version": version,
                                    "quien": f"{nombre}, {telefono}", "ahora": ahora}).rowcount
        fila = _como_quedo(conn, perfil_id)
    if not cambio:
        if fila is None or fila.estado == "borrando":
            raise NoEsta()
        raise Choque(CAMBIO_HACE_UN_MOMENTO)
    return {"contacto_nombre": nombre, "contacto_telefono": telefono, "aceptada_el": dia_colombia(ahora).isoformat()}


_W1 = _orden("""UPDATE perfiles SET plan=:plan
 WHERE id=:id AND creado_por='familia' AND coalesce(nullif(estado_pago,''),'pendiente')='pendiente'
   AND coalesce(estado,'')<>'borrando'""")


def lo_que_usa(perfil) -> list:
    """Las funciones que ya puso en su homenaje: al bajar de plan, las que el nuevo no trae dejan de mostrarse."""
    p = perfil
    usa = {
        "audio": bool(p.audio_voz),
        "mapa": any((p.mapa_lat, p.mapa_lng, p.mapa_direccion, p.mapa_descripcion)),
        "temas": (p.tema_visual or "noche") != "noche",
        "video_portada": "/video/upload/" in (p.foto_portada or ""),
    }
    return [f for f, si in usa.items() if si]


def cambiar_plan(conn, perfil_id: int, plan: str) -> None:
    """La familia escoge otro plan. Va en la transacción de quien la llama.

    `conn` puede ser una conexión o la sesión de la ruta. Si sale Choque hay que deshacerlo
    todo: sin revisar que quepa, se podrían subir 150 fotos y pasar a básico el día de pagar.
    """
    if plan not in planes.PLANES:
        raise ValueError("No pudimos leer lo que enviaste. Inténtalo otra vez.")
    if not conn.execute(_W1, {"plan": plan, "id": perfil_id}).rowcount:
        raise Choque("El plan de este homenaje ya quedó acordado. Para cambiarlo, escríbenos.")
    trae = planes.PLANES[plan]
    p = conn.execute(select(_Perfil.foto_portada, _Perfil.audio_voz, _Perfil.tema_visual, _Perfil.mapa_lat, _Perfil.mapa_lng,
                            _Perfil.mapa_direccion, _Perfil.mapa_descripcion).where(_Perfil.id == perfil_id)).first()
    fotos = conn.execute(select(func.count(database.FotoGaleria.id))
                         .where(database.FotoGaleria.perfil_id == perfil_id)).scalar()
    portadas = [u for u in (p.foto_portada or "").split(",") if u.strip()]
    if fotos > trae["fotos"] or len(portadas) > trae["portadas"] or set(lo_que_usa(p)) - trae["funciones"]:
        raise Choque("Este homenaje ya tiene cosas que no caben en ese plan. Escríbenos y te ayudamos.")


# ==========================================
# EL PAGO, DESDE EL PANEL
# ==========================================
# Se arman con las columnas del modelo y no con text(): SQLite guarda mal un día escrito a mano
# (CAST('2027-12-27' AS DATE) da 2027), y así cada base recibe la fecha a su manera.

# El plan que se le cobra: uno vacío o que ya no existe cuenta como el inicial, igual que en planes.
_PLAN_HOY = case((_Perfil.plan.in_(tuple(planes.PLANES)), _Perfil.plan), else_=planes.PLAN_INICIAL)


def _se_renuevan(desde) -> dict:
    """{plan: hasta qué día quedaría pagado si se paga desde ese día}. Solo los que se pagan cada tanto."""
    return {c: planes.sumar_meses(desde, p["meses"]) for c, p in planes.PLANES.items() if p["meses"]}


def _vio_un_solo_pago():
    """Los publicados antes de ANUAL_DESDE, que en Colombia empieza a las 5 de la mañana UTC."""
    empieza = datetime.datetime.combine(planes.ANUAL_DESDE, datetime.time()) - planes._COLOMBIA
    return func.coalesce(_Perfil.publicado_en < literal(empieza, DateTime), False)


def anotar_gestion(perfil_id: int, contacto_nombre: str = None, contacto_telefono: str = None, contacto_email: str = None,
                   notas_internas: str = None, estado_pago: str = None, plan: str = None, ahora=None,
                   estado_visto: str = None, plan_visto: str = None) -> None:
    """Lo que el dueño guarda en la ventana «Pago». Los datos van ya revisados; None deja lo que había.

    `estado_visto` y `plan_visto` son los que tenía en pantalla: si ya cambiaron, Choque y no se guarda nada.

    La fecha hasta la que queda pagado se pone en la misma orden, al pasar a pagado. Guardar otra vez
    lo mismo no la mueve, y cambiar de plan tampoco: paga la diferencia y sigue hasta el mismo día.
    """
    P = _Perfil
    pagara = literal(estado_pago) if estado_pago is not None else func.coalesce(P.estado_pago, "")
    tendra = literal(plan) if plan is not None else _PLAN_HOY
    nuevas = _se_renuevan(dia_colombia(ahora))
    tiene_fecha = and_(_PLAN_HOY.in_(tuple(nuevas)), P.pagado_hasta.is_not(None))
    hasta = case(
        (or_(func.coalesce(P.creado_por, "") != "familia", pagara != "pagado"), null()),
        (and_(P.estado_pago == "pagado", or_(_PLAN_HOY == tendra, tiene_fecha)), P.pagado_hasta),
        (_vio_un_solo_pago(), null()),
        *[(tendra == c, literal(fecha, Date)) for c, fecha in nuevas.items()],
        else_=null())
    vinieron = {"contacto_nombre": contacto_nombre, "contacto_telefono": contacto_telefono, "contacto_email": contacto_email,
                "notas_internas": notas_internas, "estado_pago": estado_pago, "plan": plan}
    valores = {"pagado_hasta": hasta, **{campo: v for campo, v in vinieron.items() if v is not None}}
    if contacto_telefono is not None:       # con un número nuevo todavía no se ha hablado
        valores["contacto_confirmado"] = case((func.coalesce(P.contacto_telefono, "") == contacto_telefono, P.contacto_confirmado), else_=0)
    esta = [P.id == perfil_id, func.coalesce(P.estado, "") != "borrando"]
    donde = list(esta)
    if estado_visto is not None:            # comparados como los muestra el panel
        donde.append(case((P.estado_pago.in_(("pagado", "cortesia")), P.estado_pago), else_="pendiente") == estado_visto)
    if plan_visto is not None:
        donde.append(_PLAN_HOY == plan_visto)
    with database.engine.begin() as conn:
        if not conn.execute(update(P).where(*donde).values(valores)).rowcount:
            if conn.execute(select(P.id).where(*esta)).first():
                raise Choque(CAMBIO_HACE_UN_MOMENTO)
            raise NoEsta()


def renovar(perfil_id: int, vista: datetime.date, ahora=None) -> datetime.date:
    """Un periodo más. Dentro del plazo cuenta desde el día que tenía; después, desde hoy: el tiempo en pausa no se cobra.

    `vista` es la fecha que el dueño tenía en pantalla: por ella, dos toques suman una sola vez.
    """
    hoy = dia_colombia(ahora)
    P, nuevas = _Perfil, _se_renuevan(vista if hoy <= vista + datetime.timedelta(days=planes.DIAS_PARA_PAGAR) else hoy)
    with database.engine.begin() as conn:
        if nuevas:
            conn.execute(update(P).where(
                P.id == perfil_id, P.creado_por == "familia", P.estado_pago == "pagado", P.pagado_hasta == vista,
                func.coalesce(P.estado, "") != "borrando", _PLAN_HOY.in_(tuple(nuevas)), ~_vio_un_solo_pago()
            ).values(pagado_hasta=case(*[(_PLAN_HOY == c, literal(f, Date)) for c, f in nuevas.items()], else_=P.pagado_hasta)))
        fila = conn.execute(select(P.estado, P.creado_por, P.estado_pago, P.plan, P.publicado_en, P.pagado_hasta)
                            .where(P.id == perfil_id)).first()
    if fila is None or fila.estado == "borrando":
        raise NoEsta()
    if planes.vence_el(fila) is None:
        raise Choque("Este homenaje no se vence: no hay nada que renovar.")
    if fila.pagado_hasta not in nuevas.values():
        raise Choque(CAMBIO_HACE_UN_MOMENTO)
    return fila.pagado_hasta


_L8 = _orden("""UPDATE perfiles SET ultima_edicion=:ahora WHERE id=:id AND coalesce(estado,'')<>'borrando'""")


def anotar_edicion(perfil_id: int) -> None:
    """La familia cambió algo: el año de un borrador vuelve a empezar."""
    with database.engine.begin() as conn:
        conn.execute(_L8, {"id": perfil_id, "ahora": _ahora()})


# ==========================================
# CUPOS
# ==========================================
# En la base y no en la memoria: así aguantan un reinicio y dos procesos a la vez.
_C1 = _orden("""INSERT INTO cupos (dia, que, cuantos) VALUES (:dia, :que, 0) ON CONFLICT (dia, que) DO NOTHING""")
_C2 = _orden("""UPDATE cupos SET cuantos = cuantos + :n WHERE dia=:dia AND que=:que AND cuantos + :n <= :tope""")
_C3 = _orden("""UPDATE cupos SET cuantos = cuantos - :n WHERE dia=:dia AND que=:que AND cuantos >= :n""")
_C4 = _orden("""UPDATE perfiles SET cupo_gastado=1 WHERE id=:id AND coalesce(cupo_gastado,0)=0""")
_C5 = _orden("""UPDATE perfiles SET cupo_gastado=0 WHERE id=:id AND cupo_gastado=1""")


def _periodo(mensual: bool) -> str:
    dia = dia_colombia().isoformat()
    return dia[:7] if mensual else dia


def _apartar(conn, que, tope, cuantos, mensual) -> bool:
    renglon = {"dia": _periodo(mensual), "que": que}
    conn.execute(_C1, renglon)
    return conn.execute(_C2, dict(renglon, n=cuantos, tope=tope)).rowcount == 1


def apartar_cupo(que: str, tope: int, cuantos: int = 1, mensual: bool = False) -> bool:
    """Verdadero si todavía cabía. Suma y pregunta en una sola orden: dos a la vez no se cuelan."""
    with database.engine.begin() as conn:
        return _apartar(conn, que, tope, cuantos, mensual)


def devolver_cupo(que: str, cuantos: int = 1, mensual: bool = False) -> None:
    with database.engine.begin() as conn:
        conn.execute(_C3, {"dia": _periodo(mensual), "que": que, "n": cuantos})


def cuanto_va(que: str, mensual: bool = False) -> int:
    """Solo mira, no gasta."""
    with database.engine.connect() as conn:
        return conn.execute(select(database.Cupo.cuantos).where(
            database.Cupo.dia == _periodo(mensual), database.Cupo.que == que)).scalar() or 0


def _paso_la_mitad(conn, tope, cuantos, mensual) -> bool:
    """Verdadero una sola vez por periodo, aunque se devuelva un cupo y se vuelva a pasar."""
    va = conn.execute(select(database.Cupo.cuantos).where(
        database.Cupo.dia == _periodo(mensual), database.Cupo.que == "foto")).scalar() or 0
    mitad = (tope + 1) // 2
    return va - cuantos < mitad <= va and _apartar(conn, "aviso-foto", 1, 1, mensual)


def apartar_foto(perfil_id: int, pagado: bool, cuantos: int = 1) -> str:
    """Aparta lugar en la nube para una foto de un homenaje de familia.

    Contesta "primera" o "foto", que es lo que hay que pasarle a devolver_foto si al final
    no se guardó. Si no hay lugar, NoAhora con el texto. La primera de cada homenaje entra
    siempre, y a los pagos se les cuenta pero nunca se les cierra.
    """
    avisos = []
    with database.engine.begin() as conn:
        if conn.execute(_C4, {"id": perfil_id}).rowcount:
            _apartar(conn, "crear", SIN_TOPE, 1, False)
            return "primera"
        hoy_no = "Hoy no alcanzamos a guardar más fotos. Lo demás está guardado. Puedes seguir ahora y poner la foto mañana."
        if not pagado and not _apartar(conn, f"foto-h{perfil_id}", TOPE_FOTOS_HOMENAJE, cuantos, False):
            raise NoAhora(hoy_no)
        for tope, mensual, lleno in (
            (TOPE_FOTOS_DIA, False, hoy_no),
            (TOPE_FOTOS_MES, True, "Por ahora no alcanzamos a guardar más fotos. Lo demás está guardado. Escríbenos por WhatsApp y te ayudamos."),
        ):
            if not _apartar(conn, "foto", SIN_TOPE if pagado else tope, cuantos, mensual):
                raise NoAhora(lleno)    # deshace también lo del día
            if _paso_la_mitad(conn, tope, cuantos, mensual):
                avisos.append(("Este mes" if mensual else "Hoy", tope))
    for cuando, tope in avisos:
        notificaciones.avisar_dueno(
            f"{cuando} ya va la mitad de las fotos del sitio",
            f"{cuando} ya se guardó la mitad de las {tope} fotos que caben en todo el sitio.\n"
            "Conviene mirar cuánto queda en Cloudinary. Al llegar al tope, los homenajes sin pagar "
            "no reciben más fotos y todo lo demás sigue.")
    return "foto"


def devolver_foto(perfil_id: int, cupo: str, cuantos: int = 1) -> None:
    """Deshace lo de apartar_foto. `cupo` es lo que ella contestó."""
    if cupo == "primera":
        with database.engine.begin() as conn:
            if conn.execute(_C5, {"id": perfil_id}).rowcount:
                conn.execute(_C3, {"dia": _periodo(False), "que": "crear", "n": 1})
    elif cupo == "foto":
        devolver_cupo("foto", cuantos)
        devolver_cupo("foto", cuantos, mensual=True)
        devolver_cupo(f"foto-h{perfil_id}", cuantos)


# ==========================================
# LIMPIEZA
# ==========================================
# Borra solo lo que la familia quitó hace 30 días, lo que mandó borrar y los borradores
# de hace un año. Un memorial de antes, uno publicado y uno en revisión no entran nunca,
# y la falta de pago no lleva a borrar.
hay_que_limpiar = threading.Event()

# Son las dos únicas órdenes que escogen qué borrar. Vuelven a comprobarlo todo: si la
# familia tocó «Deshacer» un instante antes, no tocan nada.
_L1 = _orden("""UPDATE perfiles SET estado='borrando', llave_hash=''
 WHERE id=:id AND creado_por='familia' AND estado='borrador' AND publicado_en IS NULL AND ultima_edicion < :hace_un_anio""")
_L2 = _orden("""UPDATE perfiles SET estado='borrando', llave_hash=''
 WHERE id=:id AND creado_por='familia' AND estado='guardado' AND se_borra_en < :ahora""")
_L3 = _orden("""SELECT id FROM perfiles WHERE estado='borrando' AND creado_por='familia'
 ORDER BY CASE WHEN limpieza_en IS NULL THEN 0 ELSE 1 END, limpieza_en LIMIT 20""")
_L4 = _orden("""UPDATE perfiles SET limpieza_en=:ahora WHERE id=:id AND estado='borrando'""")
_L5 = _orden("""UPDATE perfiles SET limpieza_fallos=coalesce(limpieza_fallos,0)+1 WHERE id=:id AND estado='borrando'""")
# En este orden, porque unas filas señalan a otras. Una tabla nueva con perfil_id va aquí.
FILAS_DE_UN_HOMENAJE = [
    "DELETE FROM comentarios_foto WHERE foto_id IN (SELECT id FROM fotos_galeria WHERE perfil_id=:id)",
    "UPDATE familiares_arbol SET padre_id=NULL, pareja_id=NULL, rama_id=NULL WHERE perfil_id=:id",
    "DELETE FROM fotos_galeria WHERE perfil_id=:id",
    "DELETE FROM mensajes_recuerdo WHERE perfil_id=:id",
    "DELETE FROM momentos_inolvidables WHERE perfil_id=:id",
    "DELETE FROM velas_encendidas WHERE perfil_id=:id",
    "DELETE FROM familiares_arbol WHERE perfil_id=:id",
    "DELETE FROM dibujos_arbol WHERE perfil_id=:id",
    "DELETE FROM reportes WHERE perfil_id=:id",
    "DELETE FROM perfiles WHERE id=:id AND estado='borrando' AND creado_por='familia'",
]
_L7 = _orden("""DELETE FROM cupos WHERE dia < :hace_62_dias""")


def _marcar_vencidos(ahora) -> int:
    condiciones = (
        (_L1, {"hace_un_anio": ahora - UN_ANIO},
         [_Perfil.estado == "borrador", _Perfil.publicado_en.is_(None), _Perfil.ultima_edicion < ahora - UN_ANIO]),
        (_L2, {"ahora": ahora}, [_Perfil.estado == "guardado", _Perfil.se_borra_en < ahora]),
    )
    marcados = 0
    for orden, fechas, cuales in condiciones:
        with database.engine.connect() as conn:
            ids = conn.execute(select(_Perfil.id).where(_Perfil.creado_por == "familia", *cuales)
                               .order_by(_Perfil.id).limit(POR_VUELTA)).scalars().all()
        for perfil_id in ids:
            with database.engine.begin() as conn:
                marcados += conn.execute(orden, dict(fechas, id=perfil_id)).rowcount
    return marcados


def _archivos_de(conn, perfil_id) -> list:
    """Sus archivos en la nube. Solo los de su propia carpeta: los demás son de otro homenaje."""
    p = conn.execute(select(_Perfil.foto_perfil, _Perfil.foto_portada, _Perfil.audio_voz).where(_Perfil.id == perfil_id)).first()
    urls = [p.foto_perfil, p.audio_voz] + (p.foto_portada or "").split(",") if p else []
    for modelo, columna in ((database.FotoGaleria, database.FotoGaleria.url_foto),
                            (database.FamiliarArbol, database.FamiliarArbol.foto_url)):
        urls += conn.execute(select(columna).where(modelo.perfil_id == perfil_id)).scalars().all()
    from subidas import esta_en
    return list(dict.fromkeys(u.strip() for u in urls if u and esta_en(u, f"memoriales/h{perfil_id}/")))


class _Cambio(Exception):
    """Dejó de estar en 'borrando': se deshace todo lo de esa transacción."""


def _terminar(perfil_id, ahora, borrar_archivo) -> bool:
    """Archivos primero y filas después. Falso si la nube falló y queda para otra vuelta."""
    from subidas import borrar_carpeta
    with database.engine.begin() as conn:
        if not conn.execute(_L4, {"id": perfil_id, "ahora": ahora}).rowcount:
            return True     # otro proceso ya lo terminó
        por_borrar = [(borrar_archivo, url) for url in _archivos_de(conn, perfil_id)]
        # Y la carpeta entera: una foto que se probó y se cambió ya no está escrita en la base. Uno de
        # antes pudo llamarse «h7» y guardar ahí las suyas: en ese caso solo se borra lo conocido.
        if not conn.execute(select(_Perfil.id).where(_Perfil.identificador == f"h{perfil_id}", _Perfil.id != perfil_id)).first():
            por_borrar.append((borrar_carpeta, f"memoriales/h{perfil_id}/"))
    for borrar, cual in por_borrar:
        try:
            borrado = borrar(cual)
        except Exception as e:
            log.warning("La nube falló al borrar un archivo del homenaje %s (%s)", perfil_id, type(e).__name__)
            borrado = False
        if not borrado:
            with database.engine.begin() as conn:
                conn.execute(_L5, {"id": perfil_id})
                fallos = conn.execute(select(_Perfil.limpieza_fallos).where(_Perfil.id == perfil_id)).scalar()
            if fallos == FALLOS_PARA_AVISAR:
                notificaciones.avisar_dueno(
                    "Un homenaje no se ha podido borrar",
                    f"El homenaje número {perfil_id} ya no se ve, pero la nube no ha dejado borrar sus archivos en "
                    f"{fallos} intentos. Se sigue intentando solo. Conviene mirar si Cloudinary está funcionando.")
            return False
    try:
        with database.engine.begin() as conn:
            for orden in FILAS_DE_UN_HOMENAJE:
                tocadas = conn.execute(text(orden), {"id": perfil_id}).rowcount
            if not tocadas:
                raise _Cambio()
    except _Cambio:
        pass
    return True


def limpiar_una_vuelta(ahora=None, borrar_archivo=None) -> dict:
    """Marca lo vencido y termina de borrar lo marcado. {"marcados", "borrados", "fallaron"}

    `borrar_archivo(url) -> bool` es la de subidas.py; las pruebas pasan la suya.
    """
    if borrar_archivo is None:
        from subidas import borrar_archivo
    ahora = ahora or _ahora()
    cuenta = {"marcados": _marcar_vencidos(ahora), "borrados": 0, "fallaron": 0}
    with database.engine.connect() as conn:
        ids = conn.execute(_L3).scalars().all()
    for perfil_id in ids:
        try:
            cuenta["borrados" if _terminar(perfil_id, ahora, borrar_archivo) else "fallaron"] += 1
        except Exception as e:      # uno que falla no detiene a los demás
            log.warning("No se terminó de borrar el homenaje %s (%s)", perfil_id, type(e).__name__)
            cuenta["fallaron"] += 1
    with database.engine.begin() as conn:
        conn.execute(_L7, {"hace_62_dias": (dia_colombia(ahora) - datetime.timedelta(days=62)).isoformat()})
    return cuenta


def limpiar_siempre():
    """El hilo de fondo: al arrancar, cada 6 horas, y cuando alguien manda borrar un homenaje."""
    while True:
        try:
            limpiar_una_vuelta()
        except Exception as e:
            log.warning("La limpieza no pudo correr (%s)", type(e).__name__)
        hay_que_limpiar.wait(ENTRE_LIMPIEZAS)
        hay_que_limpiar.clear()
