"""La copia de respaldo de todo el sitio, y el orden en que se vuelve a cargar.

Con este archivo se rehace la base completa. Lo que más importa conservar es
codigo_qr (si se pierde, las placas ya grabadas no abren), llave_hash (sin ella no
abre ningún enlace privado) e id: la carpeta de la nube y la galleta de cada celular
llevan ese número. pruebas/restaura.py carga una copia en una base vacía.
"""

import datetime

import database

# Las 21 columnas de los homenajes de familia, con el mismo nombre que en la base.
_NUEVAS = ("estado", "llave_hash", "creado_por", "ultima_edicion", "publicado_en", "autorizacion_en",
           "identificador_anterior", "se_borra_en", "estado_previo", "limpieza_en", "limpieza_fallos",
           "contacto_confirmado", "cupo_gastado", "nombre_corto", "paso", "quitado_en", "plan",
           "codigo_qr", "autorizacion_por", "autorizacion_version", "pagado_hasta")
# Fechas para recordar: los dos mensajes de la familia y si la sección está encendida.
_FECHAS = ("mensaje_aniversario", "mensaje_cumpleanos", "conmemoraciones")

# Lo único de un homenaje que no viaja. El PIN en claro no debe salir nunca, y lo demás
# son cuentas de un día.
NO_VIAJAN = ("pin_familia", "interacciones_hoy", "dia_interacciones", "ultimo_aviso")


def _cuando(valor):
    return valor.isoformat() if isinstance(valor, datetime.date) else valor     # datetime también es date


def _homenaje(p, datos_familiar) -> dict:
    datos = {campo: _cuando(getattr(p, campo)) for campo in (
        "id", "identificador", "nombre", "fechas", "biografia", "en_memoria_de", "esposa", "hijos",
        "cancion_favorita", "juego_favorito")}
    datos["pin_debil"] = bool(p.pin_debil)
    # La huella (no el PIN) viaja para que un restaurado conserve el acceso de la
    # familia sin que nadie vea la clave.
    datos["pin_hash"] = p.pin_hash or ""
    datos.update({campo: _cuando(getattr(p, campo)) for campo in (
        "foto_perfil", "foto_portada", "audio_voz", "tema_visual", "visitas", "velas",
        "ultima_visita", "fecha_creacion") + _NUEVAS + _FECHAS})
    datos["gestion"] = {
        "contacto_nombre": p.contacto_nombre or "", "contacto_telefono": p.contacto_telefono or "",
        "contacto_email": p.contacto_email or "", "estado_pago": p.estado_pago if p.estado_pago in ("pagado", "cortesia") else "pendiente",
        "notas_internas": p.notas_internas or "",
    }
    datos["mapa"] = {"lat": p.mapa_lat, "lng": p.mapa_lng, "direccion": p.mapa_direccion,
                     "descripcion": p.mapa_descripcion, "privacidad": p.mapa_privacidad}
    datos["fotos"] = [
        {"id": f.id, "url": f.url_foto, "likes": f.likes,
         "comentarios": [{"texto": c.texto, "fecha": _cuando(c.fecha_creacion)}
                         for c in sorted(f.comentarios, key=lambda c: c.id)]}
        for f in p.fotos_galeria
    ]
    datos["mensajes"] = [{"autor": m.autor, "texto": m.texto, "likes": m.likes, "fecha": _cuando(m.fecha_creacion),
                          "flor": bool(m.flor)} for m in p.mensajes]
    datos["momentos"] = [{"anio": m.anio, "titulo": m.titulo, "descripcion": m.descripcion}
                         for m in sorted(p.momentos, key=lambda m: m.id)]
    # Con id y vínculos: sin ellos se guardarían los nombres pero no la forma del árbol,
    # que es justo lo que la familia construyó.
    datos["familiares"] = [datos_familiar(f) for f in sorted(p.familiares_arbol, key=lambda f: f.id)]
    # Las dedicadas (con nombre y mensaje) van enteras. Las anónimas, que son solo
    # "alguien pasó por aquí", van como lista de fechas: guardan el dato que importa sin
    # sepultar las dedicatorias reales bajo miles de objetos con el mensaje vacío.
    datos["velas_dedicadas"] = [
        {"nombre": v.nombre, "mensaje": v.mensaje, "duracion_horas": v.duracion_horas, "fecha": _cuando(v.fecha_encendida)}
        for v in p.velas_list if v.duracion_horas
    ]
    datos["velas_anonimas"] = [_cuando(v.fecha_encendida) for v in p.velas_list if not v.duracion_horas]
    return datos


def armar(db, datos_familiar) -> dict:
    """Todos los homenajes, en cualquier estado, y los avisos de problema.

    `datos_familiar` es la función de main que arma a alguien del árbol: así la lista de
    sus campos sigue siendo una sola. Lleva teléfonos de familias: es un documento privado.

    Una foto o un mensaje sin homenaje (los hay de antes, de cuando el sitio tenía uno solo)
    no viene: no se ve en ninguna página, y tampoco venía en la versión 1.
    """
    perfiles = db.query(database.PerfilDifunto).order_by(database.PerfilDifunto.id).all()
    return {
        "generado": datetime.datetime.utcnow().isoformat() + "Z",
        "version": 2,
        "total_perfiles": len(perfiles),
        "perfiles": [_homenaje(p, datos_familiar) for p in perfiles],
        "reportes": [
            {campo: _cuando(getattr(r, campo)) for campo in
             ("id", "perfil_id", "motivo", "texto", "telefono", "creado_en", "atendido")}
            for r in db.query(database.Reporte).order_by(database.Reporte.id)
        ],
    }
