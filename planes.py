"""Qué trae cada plan, cuánto cuesta, cada cuánto se paga y hasta cuándo hay plazo.

Es el único lugar donde se escribe: ninguna ruta, plantilla ni guion lleva un
número de fotos, un precio, un «al año» ni el nombre de un plan puesto a mano.
"""

import calendar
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
# Para qué le sirve a la familia cada una. Solo se ofrece donde el plan la trae.
PARA_QUE = {
    "audio": "su voz, o la de ustedes, dentro del homenaje",
    "mapa": "para que quien quiera visitar sepa cómo llegar",
    "temas": "escoges el que más se parezca a quien recuerdas",
    "video_portada": "un momento en movimiento al abrir el homenaje",
    "arbol_pdf": "toda la familia en una sola hoja",
}


def _funciones(variable, de_fabrica):
    """Lista separada por comas. Vacía: la de fábrica. «ninguna»: ninguna."""
    crudo = (os.getenv(variable) or "").strip().lower()
    elegidas = [f.strip() for f in crudo.split(",")] if crudo else de_fabrica
    return frozenset(f for f in elegidas if f in FUNCIONES)


def _plan(sufijo, nombre, precio, meses, fotos, portadas, funciones):
    return {
        "nombre": nombre,
        "precio": max(0, _entero_env(f"PRECIO_{sufijo}", precio)),
        # Cada cuántos meses se paga. 0: un solo pago.
        "meses": min(120, max(0, _entero_env(f"MESES_{sufijo}", meses))),
        "fotos": max(1, _entero_env(f"FOTOS_{sufijo}", fotos)),
        "portadas": min(4, max(1, _entero_env(f"PORTADAS_{sufijo}", portadas))),
        "funciones": _funciones(f"FUNCIONES_{sufijo}", funciones),
    }


PLANES = {
    "basico": _plan("BASICO", "Básico", 50000, 12, 30, 1, ()),
    "premium": _plan("PREMIUM", "Premium", 90000, 12, 150, 4, FUNCIONES),
}
# Los memoriales de antes conservan todo: sin tope de fotos y con todas las funciones.
DE_ANTES = {"nombre": "", "precio": 0, "meses": 0, "fotos": None, "portadas": 4, "funciones": frozenset(FUNCIONES)}

PLAN_INICIAL = (os.getenv("PLAN_INICIAL") or "").strip().lower()
if PLAN_INICIAL not in PLANES:
    PLAN_INICIAL = "basico"

# Días que un homenaje sigue a la vista de todos sin haberse pagado: desde que se publicó o desde
# que se le venció lo pagado. Después queda en pausa: solo lo ve la familia. 0 apaga las dos reglas.
DIAS_PARA_PAGAR = max(0, _entero_env("DIAS_PARA_PAGAR", 15))
# Con cuántos días de anticipación se le avisa al dueño que uno está por renovar.
DIAS_POR_RENOVAR = 30
# La frase del dueño que acompaña los precios cuando todos los planes son de un solo pago.
TEXTO_PRECIO = (os.getenv("TEXTO_PRECIO") or "").strip() or "Un solo pago, sin mensualidades."
_COLOMBIA = datetime.timedelta(hours=-5)


def _fecha_env(clave, por_defecto):
    try:
        return datetime.date.fromisoformat((os.getenv(clave) or "").strip())
    except ValueError:
        return por_defecto


# Los publicados antes de este día vieron «un solo pago», y así se les queda. Al publicar esta versión
# tiene que decir el día siguiente al que sale: aquí, o en la variable de Render.
ANUAL_DESDE = _fecha_env("ANUAL_DESDE", datetime.date(2026, 12, 27))


# ==========================================
# EL PLAN DE CADA HOMENAJE
# ==========================================
def _de_familia(perfil) -> bool:
    return (perfil.creado_por or "admin") == "familia"


def _dia(momento) -> datetime.date:
    """El día en Colombia de un momento guardado en UTC. Sin momento, hoy."""
    return ((momento or datetime.datetime.utcnow()) + _COLOMBIA).date()


def plan_de(perfil) -> dict:
    """El que la familia escogió y paga. No cambia solo: uno vencido queda en pausa, con todo adentro."""
    if not _de_familia(perfil):
        return DE_ANTES
    return PLANES.get(perfil.plan or "", PLANES[PLAN_INICIAL])


def _meses(perfil, plan) -> int:
    """Cada cuántos meses se le cobra ese plan a este homenaje. 0: un solo pago."""
    publicado = getattr(perfil, "publicado_en", None)
    return 0 if publicado is not None and _dia(publicado) < ANUAL_DESDE else plan["meses"]


def vence_el(perfil):
    """Hasta qué día está pagado. None: no vence."""
    if not _de_familia(perfil) or perfil.estado_pago != "pagado" or not _meses(perfil, plan_de(perfil)):
        return None
    return perfil.pagado_hasta


def puede(perfil, funcion: str) -> bool:
    """Lo que su plan no trae no se ofrece ni se muestra. Si ya lo había puesto, no se borra."""
    return funcion in plan_de(perfil)["funciones"]


def funciones_de(plan: dict) -> dict:
    return {f: f in plan["funciones"] for f in FUNCIONES}


def entrega_codigo(perfil) -> bool:
    """El código para la placa se entrega con el pago. Que se venza el año no lo quita."""
    return not _de_familia(perfil) or perfil.estado_pago in ("pagado", "cortesia") or not para_elegir()


# ==========================================
# LAS FECHAS DE LO QUE SE PAGA CADA TANTO
# ==========================================
_MESES_DEL_ANIO = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()


def sumar_meses(fecha: datetime.date, meses: int) -> datetime.date:
    """El mismo día, meses después. Si ese mes no lo tiene (29 de febrero, 31), el último que tenga."""
    anios, mes = divmod(fecha.month - 1 + meses, 12)
    anio, mes = fecha.year + anios, mes + 1
    return datetime.date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def fecha_texto(fecha: datetime.date) -> str:
    return f"{fecha.day} de {_MESES_DEL_ANIO[fecha.month - 1]} de {fecha.year}"


def _tiempo(meses: int) -> str:
    cuantos, que = (meses // 12, "año") if meses % 12 == 0 else (meses, "mes")
    if cuantos == 1:
        return "un " + que
    return f"{cuantos} {que}{'s' if que == 'año' else 'es'}"


def renovar_texto(perfil) -> str:
    """Lo que dice el botón del panel. Vacío si no hay nada que renovar."""
    return f"Renovó: {_tiempo(_meses(perfil, plan_de(perfil)))} más" if vence_el(perfil) else ""


def _cada(meses: int) -> str:
    """Lo que va después del precio."""
    if not meses:
        return ", un solo pago"
    return {12: " al año", 1: " al mes"}.get(meses) or " cada " + _tiempo(meses)


_VUELVE = "No se borra nada, y al renovarlo se abre otra vez con el mismo código."


def texto_vencer(perfil=None) -> str:
    """Qué pasa al cumplirse lo pagado. Se dice una vez para los dos planes, antes de escoger."""
    lista = [p for p in para_elegir(perfil) if p["meses"]]
    if not lista or not DIAS_PARA_PAGAR:
        return ""
    if len(lista) < len(PLANES):
        cuales = f"El plan {lista[0]['nombre']} es por {_tiempo(lista[0]['meses'])}."
    elif len({p["meses"] for p in lista}) == 1:
        cuales = f"Los dos planes son por {_tiempo(lista[0]['meses'])}."
    else:
        cuales = " ".join(f"El plan {p['nombre']} es por {_tiempo(p['meses'])}." for p in lista)
    return f"{cuales} Si después no se renueva, el homenaje queda en pausa: solo lo ve la familia. {_VUELVE}"


def _al_vencer(meses: int) -> str:
    """Lo mismo, cuando ya escogió uno."""
    if not meses or not DIAS_PARA_PAGAR:
        return ""
    return f"Es por {_tiempo(meses)}. Si después no se renueva, queda en pausa: solo lo ve la familia. {_VUELVE}"


def _que_sigue(perfil, ahora=None) -> str:
    """Al que ya pagó, junto a su fecha: qué pasa desde hoy si no lo renueva."""
    vence = vence_el(perfil)
    if vence is None or dia_limite(perfil) is None:
        return ""
    if falta_pago(perfil, ahora):
        return "No se ha borrado nada, y al renovarlo se abre otra vez con el mismo código."
    plazo = f"Después de ese día hay {_dias(DIAS_PARA_PAGAR)} para renovarlo. " if _dia(ahora) <= vence else ""
    return f"{plazo}Si no se renueva, queda en pausa: solo lo ve la familia. {_VUELVE}"


def _dias(cuantos: int) -> str:
    return "1 día" if cuantos == 1 else f"{cuantos} días"


# ==========================================
# LOS PRECIOS Y LO QUE TRAE CADA UNO
# ==========================================
def pesos(valor: int) -> str:
    return "$" + f"{valor:,}".replace(",", ".")


def para_elegir(perfil=None) -> list:
    """Los planes para mostrar en pantalla. Vacía si alguno está sin precio.

    Con un homenaje, dice cada cuánto se le cobra a ese: los primeros quedaron de un solo pago.
    """
    if not all(p["precio"] for p in PLANES.values()):
        return []
    alguno = frozenset().union(*(p["funciones"] for p in PLANES.values()))
    lista = []
    for clave, p in PLANES.items():
        meses = _meses(perfil, p)
        lista.append({
            "plan": clave, "nombre": p["nombre"], "precio": p["precio"], "precio_texto": pesos(p["precio"]),
            "meses": meses, "precio_largo": pesos(p["precio"]) + _cada(meses), "al_vencer": _al_vencer(meses),
            "fotos": p["fotos"], "portadas": p["portadas"],
            "incluye": [FUNCIONES[f] for f in FUNCIONES if f in p["funciones"]],
            "incluye_largo": [f"{FUNCIONES[f]}: {PARA_QUE[f]}" for f in FUNCIONES if f in p["funciones"]],
            "incluye_claves": [f for f in FUNCIONES if f in p["funciones"]],
            "no_incluye": [FUNCIONES[f] for f in FUNCIONES if f in alguno - p["funciones"]]})
    return lista


def texto_precio(perfil=None) -> str:
    """Vacía si no hay precios para mostrar: sola no querría decir nada."""
    lista = para_elegir(perfil)
    if not any(p["meses"] for p in lista):
        return TEXTO_PRECIO if lista else ""
    # La frase del dueño habla de un solo pago: con uno que se renueva ya no sería cierta.
    if len({p["meses"] for p in lista}) == 1:
        return f"Se paga {_frecuencia(lista[0]['meses'])}."
    return " ".join(f"{p['nombre']}: {_frecuencia(p['meses'])}." for p in lista)


def _frecuencia(meses: int) -> str:
    return "cada " + _tiempo(meses).replace("un ", "") if meses else "un solo pago"


def precio_largo(perfil) -> str:
    """El precio del plan contratado y cada cuánto se paga."""
    plan = plan_de(perfil)
    return pesos(plan["precio"]) + _cada(_meses(perfil, plan)) if plan["precio"] else ""


def precio_dicho(perfil) -> str:
    """Como precio_largo(), para dentro de una frase: de un solo pago va el número y ya."""
    plan = plan_de(perfil)
    meses = _meses(perfil, plan)
    return pesos(plan["precio"]) + (_cada(meses) if meses else "")


# ==========================================
# EL PAGO
# ==========================================
def debe(perfil) -> bool:
    """¿Es un homenaje de familia, ya publicado, que falta pagar?"""
    return (_de_familia(perfil)
            and (perfil.estado_pago or "pendiente") not in ("pagado", "cortesia")
            and perfil.publicado_en is not None
            and DIAS_PARA_PAGAR > 0 and bool(para_elegir()))


def pagar_hasta(perfil):
    """Último día para el primer pago. None si no lo debe."""
    return dia_limite(perfil) if debe(perfil) else None


def dia_limite(perfil):
    """Último día, en Colombia, en que lo ven todos sin otro pago: el primero o el de renovar. None: no aplica."""
    if not DIAS_PARA_PAGAR or not para_elegir():
        return None
    desde = _dia(perfil.publicado_en) if debe(perfil) else vence_el(perfil)
    return desde and desde + datetime.timedelta(days=DIAS_PARA_PAGAR)


def falta_pago(perfil, ahora=None) -> bool:
    """Desde el día siguiente al límite queda en pausa. `ahora` va en UTC, sin zona."""
    limite = dia_limite(perfil)
    return limite is not None and _dia(ahora) > limite


def por_renovar(perfil, ahora=None) -> bool:
    """Le faltan pocos días para vencerse, o ya se venció."""
    vence = vence_el(perfil)
    return vence is not None and (vence - _dia(ahora)).days <= DIAS_POR_RENOVAR


def datos_pago(perfil, ahora=None) -> dict:
    """Lo que la página muestra sobre el pago a quien tiene la llave y al dueño."""
    estado = perfil.estado_pago if perfil.estado_pago in ("pagado", "cortesia") else "pendiente"
    hay_precios, limite, vence = bool(para_elegir()), pagar_hasta(perfil), vence_el(perfil)
    actual, premium, renueva = plan_de(perfil), PLANES["premium"], por_renovar(perfil, ahora)
    diferencia = premium["precio"] - actual["precio"]
    # Al que está por renovar no se le ofrece pagar la diferencia: al renovar escoge el que quiera.
    sube = hay_precios and estado == "pagado" and not renueva and actual is PLANES["basico"] and diferencia > 0
    pedido = ""
    if sube:
        pedido = f"Quiero pasar el homenaje de {perfil.nombre} al plan {premium['nombre']}. La diferencia es {pesos(diferencia)}."
    elif hay_precios and estado == "pendiente":
        pedido = f"Quiero pagar el homenaje de {perfil.nombre}. Plan {actual['nombre']}, {precio_dicho(perfil)}."
    # Al que ya pagó el que trae más no se le ofrece nada: se le muestra lo que tiene.
    trae = next((p for p in para_elegir(perfil) if estado != "pendiente" and actual["funciones"] and PLANES[p["plan"]] is actual), None)
    renovar = ""
    if hay_precios and renueva:
        renovar = enlace_whatsapp(f"Quiero renovar el plan {actual['nombre']} del homenaje de {perfil.nombre}, "
                                  f"{precio_dicho(perfil)}. Código {perfil.codigo_qr}.")
    return {
        "estado": estado, "plan_nombre": actual["nombre"],
        "valor_texto": pesos(actual["precio"]) if hay_precios else "",
        "precio_largo": precio_largo(perfil) if hay_precios else "",
        "hasta": limite.isoformat() if limite else None,
        "pagado_hasta": vence.isoformat() if vence else None,
        "pagado_texto": vence_texto(perfil, ahora),
        "vencido": vence is not None and falta_pago(perfil, ahora),       # en pausa: solo lo ve la familia
        "al_vencer": _que_sigue(perfil, ahora),
        "subir": {"plan": "premium", "nombre": premium["nombre"], "diferencia_texto": pesos(diferencia),
                  "precio_largo": pesos(premium["precio"]) + _cada(_meses(perfil, premium))} if sube else None,
        "whatsapp": enlace_whatsapp(f"{pedido} Código {perfil.codigo_qr}.") if pedido else "",
        "renovar": renovar, "trae": trae,
    }


def plazo_texto(perfil, ahora=None) -> str:
    """Para el panel: cuánto le queda, o hace cuánto se le venció. Vacío si no debe nada."""
    limite = pagar_hasta(perfil)
    if limite is None:
        return ""
    dias = (limite - _dia(ahora)).days
    if dias < 0:
        return f"Plazo vencido hace {_dias(-dias)}: solo lo ve la familia"
    if dias == 0:
        return "Hoy es el último día para pagar"
    return "Le queda 1 día para pagar" if dias == 1 else f"Le quedan {dias} días para pagar"


def vence_texto(perfil, ahora=None) -> str:
    """Hasta cuándo está pagado, o qué pasó si ya se venció. Vacío si no vence."""
    vence = vence_el(perfil)
    if vence is None:
        return ""
    dias = (vence - _dia(ahora)).days
    if dias >= 0:
        return f"Pagado hasta el {fecha_texto(vence)}"
    if falta_pago(perfil, ahora):
        return f"Se venció hace {_dias(-dias)}: solo lo ve la familia"
    paso, limite = f"Se venció el {fecha_texto(vence)}", dia_limite(perfil)
    if limite is None:
        return paso
    quedan = (limite - _dia(ahora)).days
    if quedan == 0:
        return paso + ". Hoy es el último día para renovar"
    return f"{paso}. Queda{'' if quedan == 1 else 'n'} {_dias(quedan)} para renovar"


# ==========================================
# LOS MENSAJES DEL PANEL. Los manda el dueño, si quiere: ninguno sale solo.
# ==========================================
def _saludo(perfil) -> str:
    nombre = " ".join((perfil.contacto_nombre or "").split())
    return f"{'Hola, ' + nombre if nombre else 'Hola'}. Le escribo de Legados Angels por el homenaje de {perfil.nombre}. "


def whatsapp_responsable(perfil, ahora=None) -> str:
    """Para recordarle el pago a la persona responsable."""
    if not debe(perfil):
        return ""
    if falta_pago(perfil, ahora):
        sigue = "Por ahora el homenaje está en pausa: solo lo ve la familia. Al pagarlo se abre otra vez"
    else:
        sigue = (f"Hay plazo hasta el {fecha_texto(dia_limite(perfil))}. Si para entonces no se ha pagado, "
                 "queda en pausa y solo lo ve la familia")
    return enlace_whatsapp_a(
        perfil.contacto_telefono,
        f"{_saludo(perfil)}Falta el pago, son {precio_dicho(perfil)}, y se hace por Nequi. {sigue}. No se borra nada. "
        "¿Le paso los datos por aquí?")


def whatsapp_recibido(perfil, enlace: str = "") -> str:
    """Para avisarle que el pago llegó. Con el enlace le dice además que ya puede entrar por su código."""
    if not _de_familia(perfil) or perfil.estado_pago != "pagado":
        return ""
    texto = f"{_saludo(perfil)}Recibimos su pago, muchas gracias."
    vence = vence_el(perfil)
    if vence is not None:
        texto += f" Queda pagado hasta el {fecha_texto(vence)}."
        if dia_limite(perfil) is not None:
            texto += (" Si después no se renueva, queda en pausa y solo lo ve la familia. "
                      "No se borra nada, y el código para la placa sigue siendo el mismo.")
    if enlace and perfil.publicado_en is not None:      # antes de publicarlo todavía no hay código para mostrar
        texto += (" Ya puede abrir el código para la placa: entre al homenaje con la clave de la familia y toque "
                  f"«El código para la placa». {enlace}")
    return enlace_whatsapp_a(perfil.contacto_telefono, texto)


def whatsapp_renovar(perfil, ahora=None) -> str:
    """Para recordarle que se le vence, o que ya se le venció."""
    if not por_renovar(perfil, ahora) or not para_elegir():
        return ""
    vence, limite = vence_el(perfil), dia_limite(perfil)
    if vence >= _dia(ahora):
        texto = f"Está pagado hasta el {fecha_texto(vence)}."
    else:
        texto = f"El plan se venció el {fecha_texto(vence)}."
    if falta_pago(perfil, ahora):
        texto += " Ahora está en pausa: solo lo ve la familia. No se ha borrado nada, y al renovarlo se abre otra vez con el mismo código."
    elif limite is not None:
        texto += (f" Hay plazo para renovarlo hasta el {fecha_texto(limite)}. Si para entonces no se ha renovado, "
                  "queda en pausa y solo lo ve la familia. No se borra nada.")
    return enlace_whatsapp_a(
        perfil.contacto_telefono,
        f"{_saludo(perfil)}{texto} Renovar el plan {plan_de(perfil)['nombre']} son {precio_dicho(perfil)}, por Nequi. "
        "Si quiere cambiar de plan, me lo dice por aquí. ¿Le paso los datos?")
