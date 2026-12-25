"""Una petición bien formada para cada ruta del sitio, y los papeles de las tablas de permisos.

Va encima de base.py. Los cuerpos salen de contrato.json; los de las rutas que no están ahí, de PROPIOS.
Una ruta nueva sin cuerpo conocido hace fallar la prueba: así nadie la agrega sin mirarla.
"""
import json
import os
import re

import base

with open(os.path.join(base.AQUI, "contrato.json"), encoding="utf-8") as _archivo:
    CONTRATO = {(r["metodo"], r["direccion"]): r for r in json.load(_archivo)["rutas"]}

PIN = "4821"
NO_ESTA = "No encontramos este homenaje."
SIN_PERMISO = "No tienes permiso para cambiar este homenaje."
SOLO_CON_LLAVE = ("Eso se hace desde el celular donde se creó o con el enlace privado. "
                  "¿Ya no los tienes? Escríbenos por WhatsApp.")
SE_QUITO = "Este homenaje se quitó. Para cambiarlo, toca primero Deshacer."
EN_REVISION = "Este homenaje no se está mostrando. Lo estamos revisando. No se ha borrado nada."

# Las rutas que no están en el contrato, con su cuerpo.
PROPIOS = {
    ("POST", "/api/comentar_foto/{foto_id}"): {"texto": "Qué bonita."},
    ("POST", "/api/likear_foto/{foto_id}"): None,
    ("POST", "/likear_mensaje/{mensaje_id}"): None,
    ("DELETE", "/eliminar_mensaje/{mensaje_id}"): None,
    ("DELETE", "/eliminar_momento/{momento_id}"): None,
    ("GET", "/api/velas_muro/{identificador}"): None,
    ("POST", "/api/admin/probar_aviso/{identificador}"): None,
    ("DELETE", "/api/admin/eliminar_vela/{vela_id}"): None,
    ("DELETE", "/api/admin/eliminar_comentario/{comentario_id}"): None,
    ("GET", "/salud"): None,
    ("GET", "/admin/"): None,
}
M4A = b"\x00\x00\x00\x1cftypM4A \x00\x00\x00\x00M4A mp42" + b"nota de voz" * 500
_foto = []


def foto():
    """Una foto chiquita de verdad. Se dibuja una sola vez."""
    if not _foto:
        import io
        from PIL import Image
        salida = io.BytesIO()
        Image.linear_gradient("L").resize((60, 40)).convert("RGB").save(salida, format="JPEG")
        _foto.append(salida.getvalue())
    return _foto[0]


def con_parametro():
    """Todas las rutas del sitio que hablan de un homenaje: [(método, dirección)]."""
    return [(metodo, ruta.path) for ruta in base.sitio().app.routes if "{" in ruta.path
            for metodo in sorted(ruta.methods - {"HEAD", "OPTIONS"})]


def cuerpo(metodo, direccion):
    """Lo que hay que mandar para que la ruta lo lea sin reclamar."""
    if (metodo, direccion) in PROPIOS:
        entrada, tipo = PROPIOS[(metodo, direccion)], ""
    else:
        ruta = CONTRATO[(metodo, direccion)]
        entrada, tipo = ruta["entrada"], ruta.get("entrada_tipo", "")
    if entrada is None:
        return {}
    if tipo == "multipart/form-data":
        archivo = {"foto.jpg": ("foto.jpg", foto(), "image/jpeg"), "voz.m4a": ("voz.m4a", M4A, "audio/mp4")}
        return {"files": [(campo, archivo[v]) for campo, valor in entrada.items()
                          for v in (valor if isinstance(valor, list) else [valor])]}
    return {"json": dict(entrada)}


def numeros(h):
    """Lo que va en la dirección para ese homenaje sembrado."""
    fila = base.fila(h.id)
    return dict(identificador=h.identificador, foto_id=h.foto_id, mensaje_id=h.mensaje_id, momento_id=h.momento_id,
                familiar_id=h.nieta_id, vela_id=h.vela_id, comentario_id=h.comentario_id,
                codigo=fila.codigo_qr or "nohay9", reporte_id=1)


INVENTADO = dict(identificador="rosalba-diaz-zzzzzz", codigo="zzzzz9",
                 **{n: 987654 for n in ("foto_id", "mensaje_id", "momento_id", "familiar_id", "vela_id", "comentario_id",
                                        "reporte_id")})


def pide(cliente, metodo, direccion, valores, **mas):
    """La petición completa. `mas` son encabezados o lo que haya que cambiarle."""
    todo = dict(cuerpo(metodo, direccion), follow_redirects=False)
    todo.update(mas)
    return cliente.request(metodo, re.sub(r"\{(\w+)\}", lambda p: str(valores[p.group(1)]), direccion), **todo)


# ==========================================
# LOS PAPELES
# ==========================================
CON_CLAVE = dict(pin_familia=PIN, pin_hash="")      # para siembra(): que la clave sea PIN


def limpia_frenos():
    m = base.sitio()
    m._rate_store.clear()
    m._intentos_fallidos.clear()
    getattr(m, "_avisos_de_hoy", {}).clear()       # el main.py de antes no lo tiene


def extrano(h=None):
    return base.cliente()


def con_llave(h):
    """El aparato que lo creó, o el celular reconocido de un memorial de antes."""
    return base.cliente(cookies={f"familia_{h.id}": h.llave})


def con_clave(h=None):
    """Quien escribió la clave de la familia. El homenaje se siembra con CON_CLAVE."""
    return base.cliente(headers={"X-Family-Pin": PIN})


def en_el_panel(h=None):
    """El dueño del sitio, con el panel abierto."""
    return base.cliente(cookies={"admin_session": base.sitio()._firmar_cookie({"role": "admin"})})


PAPELES = {"extrano": extrano, "clave": con_clave, "llave": con_llave, "panel": en_el_panel}


# ==========================================
# UN HOMENAJE HECHO POR LAS RUTAS
# ==========================================
AUTORIZA = {"autorizo": True, "version": "1", "contacto_nombre": "Marta Díaz", "contacto_telefono": "300 123 4567"}
GENERAL = "No pudimos leer lo que enviaste. Inténtalo otra vez."


def dice(r, codigo, texto=None):
    """Que haya contestado eso. Devuelve lo que contestó."""
    assert r.status_code == codigo, (r.request.method, r.request.url.path, r.status_code, r.text[:300])
    if texto is not None:
        assert r.json() == {"detail": texto}, r.text
    return r.json() if "json" in r.headers.get("content-type", "") else r.text


def empieza(cliente, llave=None, nombres="Rosalba", apellidos="Díaz"):
    """El primer paso de /crear. Contesta la respuesta."""
    return cliente.post("/api/homenajes", json={"llave": llave or os.urandom(16).hex(), "nombres": nombres,
                                               "apellidos": apellidos, "web": ""})


def publica(cliente, cual, clave="Clavel 1948", **cambios):
    """Pone la clave y publica. Contesta la respuesta de publicar."""
    dice(cliente.put(f"/api/homenajes/{cual}/clave", json={"clave": clave}), 200)
    return cliente.post(f"/api/homenajes/{cual}/publicar", json=dict(AUTORIZA, **cambios))


def el_de(identificador):
    """Su fila, buscada por la dirección de hoy."""
    import database
    with database.SessionLocal(expire_on_commit=False) as db:
        return db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()


def dos_a_la_vez(una, otra):
    """Las dos funciones en dos hilos que salen juntos. Contesta lo que devolvió cada una."""
    import threading
    salida, listas, sale = [None, None], [], threading.Barrier(2)

    def corre(i, hacer):
        sale.wait()
        try:
            salida[i] = hacer()
        except BaseException as e:      # un hilo que falla callado haría pasar la prueba
            salida[i] = e
    listas = [threading.Thread(target=corre, args=(i, f)) for i, f in enumerate((una, otra))]
    for h in listas:
        h.start()
    for h in listas:
        h.join()
    for s in salida:
        if isinstance(s, BaseException):
            raise s
    return salida
