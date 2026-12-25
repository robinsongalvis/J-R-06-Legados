"""Qué trae cada plan, cuánto cuesta y hasta cuándo hay plazo para pagarlo.

Es el único lugar donde se escribe: ninguna ruta, plantilla ni guion lleva un
número de fotos, un precio ni el nombre de un plan puesto a mano.
"""

import datetime
import os

from notificaciones import _entero_env, enlace_whatsapp, enlace_whatsapp_a

# Lo que un plan puede traer o no, y cómo se le dice a la familia.
FUNCIONES = {
    "audio": "Nota de voz",
    "mapa": "Mapa del lugar de descanso",
    "temas": "Los cinco colores del homenaje",
    "video_portada": "Video en la portada",
    "arbol_pdf": "El árbol para imprimir y enmarcar",
}


def _funciones(variable, de_fabrica):
    """Lista separada por comas. Vacía: la de fábrica. «ninguna»: ninguna."""
    crudo = (os.getenv(variable) or "").strip().lower()
    elegidas = [f.strip() for f in crudo.split(",")] if crudo else de_fabrica
    return frozenset(f for f in elegidas if f in FUNCIONES)


def _plan(sufijo, nombre, precio, fotos, portadas, funciones):
    return {
        "nombre": nombre,
        "precio": max(0, _entero_env(f"PRECIO_{sufijo}", precio)),
        "fotos": max(1, _entero_env(f"FOTOS_{sufijo}", fotos)),
        "portadas": min(4, max(1, _entero_env(f"PORTADAS_{sufijo}", portadas))),
        "funciones": _funciones(f"FUNCIONES_{sufijo}", funciones),
    }


PLANES = {
    "basico": _plan("BASICO", "Básico", 50000, 30, 1, ()),
    "premium": _plan("PREMIUM", "Premium", 90000, 150, 4, FUNCIONES),
}
# Los memoriales de antes conservan todo: sin tope de fotos y con todas las funciones.
DE_ANTES = {"nombre": "", "precio": 0, "fotos": None, "portadas": 4, "funciones": frozenset(FUNCIONES)}

PLAN_INICIAL = (os.getenv("PLAN_INICIAL") or "").strip().lower()
if PLAN_INICIAL not in PLANES:
    PLAN_INICIAL = "basico"

# Días que un homenaje publicado sigue a la vista de todos sin haberse pagado. 0 apaga la regla.
DIAS_PARA_PAGAR = max(0, _entero_env("DIAS_PARA_PAGAR", 15))
# La frase del dueño que acompaña los precios.
TEXTO_PRECIO = (os.getenv("TEXTO_PRECIO") or "").strip() or "Un solo pago, sin mensualidades."
_COLOMBIA = datetime.timedelta(hours=-5)


def plan_de(perfil) -> dict:
    if (perfil.creado_por or "admin") != "familia":
        return DE_ANTES
    return PLANES.get(perfil.plan or "", PLANES[PLAN_INICIAL])


def puede(perfil, funcion: str) -> bool:
    return funcion in plan_de(perfil)["funciones"]


def funciones_de(plan: dict) -> dict:
    return {f: f in plan["funciones"] for f in FUNCIONES}


def pesos(valor: int) -> str:
    return "$" + f"{valor:,}".replace(",", ".")


def para_elegir() -> list:
    """Los planes para mostrar en pantalla. Vacía si alguno está sin precio."""
    if not all(p["precio"] for p in PLANES.values()):
        return []
    return [
        {"plan": clave, "nombre": p["nombre"], "precio": p["precio"],
         "precio_texto": pesos(p["precio"]),
         "fotos": p["fotos"], "portadas": p["portadas"],
         "incluye": [FUNCIONES[f] for f in FUNCIONES if f in p["funciones"]]}
        for clave, p in PLANES.items()
    ]


def texto_precio() -> str:
    """Vacía si no hay precios para mostrar: sola no querría decir nada."""
    return TEXTO_PRECIO if para_elegir() else ""


def debe(perfil) -> bool:
    """¿Es un homenaje de familia, ya publicado, que falta pagar?"""
    return ((perfil.creado_por or "admin") == "familia"
            and (perfil.estado_pago or "pendiente") not in ("pagado", "cortesia")
            and perfil.publicado_en is not None
            and DIAS_PARA_PAGAR > 0 and bool(para_elegir()))


def dia_limite(perfil):
    """Último día, en Colombia, en que lo ven todos sin haberse pagado. None: no aplica."""
    if not debe(perfil):
        return None
    return (perfil.publicado_en + _COLOMBIA).date() + datetime.timedelta(days=DIAS_PARA_PAGAR)


def falta_pago(perfil, ahora=None) -> bool:
    """Verdadero desde el día siguiente al límite. `ahora` va en UTC, sin zona."""
    limite = dia_limite(perfil)
    hoy = ((ahora or datetime.datetime.utcnow()) + _COLOMBIA).date()
    return limite is not None and hoy > limite


def datos_pago(perfil) -> dict:
    """Lo que la página muestra sobre el pago a quien tiene la llave y al dueño."""
    estado = perfil.estado_pago if perfil.estado_pago in ("pagado", "cortesia") else "pendiente"
    hay_precios, limite = bool(para_elegir()), dia_limite(perfil)
    actual, premium = plan_de(perfil), PLANES["premium"]
    diferencia = premium["precio"] - actual["precio"]
    sube = hay_precios and estado == "pagado" and actual is PLANES["basico"] and diferencia > 0
    pedido = ""
    if sube:
        pedido = f"Quiero pasar el homenaje de {perfil.nombre} al plan {premium['nombre']}. La diferencia es {pesos(diferencia)}."
    elif hay_precios and estado == "pendiente":
        pedido = f"Quiero pagar el homenaje de {perfil.nombre}. Plan {actual['nombre']}, {pesos(actual['precio'])}."
    return {
        "estado": estado,
        "valor_texto": pesos(actual["precio"]) if hay_precios else "",
        "hasta": limite.isoformat() if limite else None,
        "subir": {"plan": "premium", "nombre": premium["nombre"], "diferencia_texto": pesos(diferencia)} if sube else None,
        "whatsapp": enlace_whatsapp(f"{pedido} Código {perfil.codigo_qr}.") if pedido else "",
    }


def plazo_texto(perfil, ahora=None) -> str:
    """Para el panel: cuánto le queda, o hace cuánto se le venció. Vacío si no debe nada."""
    limite = dia_limite(perfil)
    if limite is None:
        return ""
    dias = (limite - ((ahora or datetime.datetime.utcnow()) + _COLOMBIA).date()).days
    if dias < 0:
        return f"Plazo vencido hace {-dias} día{'s' if dias < -1 else ''}: solo lo ve la familia"
    if dias == 0:
        return "Hoy es el último día para pagar"
    return "Le queda 1 día para pagar" if dias == 1 else f"Le quedan {dias} días para pagar"


def whatsapp_responsable(perfil) -> str:
    """El botón del panel para recordarle el pago a la persona responsable. Lo manda el dueño, si quiere."""
    if not debe(perfil):
        return ""
    nombre = " ".join((perfil.contacto_nombre or "").split())
    return enlace_whatsapp_a(
        perfil.contacto_telefono,
        f"{'Hola, ' + nombre if nombre else 'Hola'}. Le escribo de Legados Angels por el homenaje de {perfil.nombre}. "
        f"Falta el pago, son {pesos(plan_de(perfil)['precio'])}, y se hace por Nequi. ¿Le paso los datos por aquí?")
