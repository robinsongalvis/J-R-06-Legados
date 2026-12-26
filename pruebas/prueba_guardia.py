"""Quién puede qué: la guardia, los permisos y los frenos (pruebas 1, 2 y 4 a 10 de ESPEC_SERVIDOR.md)."""

import asyncio
import datetime
import hashlib
import time

import base
from base import siembra
import peticiones as p
from peticiones import CON_CLAVE, EN_REVISION, NO_ESTA, PIN, SE_QUITO, SIN_PERMISO, SOLO_CON_LLAVE, limpia_frenos, pide

SOLO_EN_PANEL = "Eso se hace desde el panel."
DE_ANTES = "PIN familiar requerido o incorrecto"
SIN_PLAN = "Esto no viene incluido en este homenaje. Si lo necesitas, escríbenos por WhatsApp."
SIN_VENCER = "Este homenaje no se vence: no hay nada que renovar."
CAMBIO = "Este homenaje cambió hace un momento. Vuelve a abrirlo."
OTRO_SITIO = "Abre el homenaje en su propia página para cambiarlo."
HACE_40 = datetime.date.today() - datetime.timedelta(days=40)

# Lo que se hace mirando o dejando algo, sin ser de la familia.
DE_VISITA = {
    ("POST", "/dejar_mensaje/{identificador}"), ("POST", "/likear_mensaje/{mensaje_id}"),
    ("POST", "/api/encender_vela/{identificador}"), ("POST", "/api/velas_muro/{identificador}"),
    ("POST", "/api/likear_foto/{foto_id}"), ("POST", "/api/comentar_foto/{foto_id}"), ("POST", "/api/reportar/{identificador}"),
}
SOLO_LLAVE = {
    ("PUT", "/api/homenajes/{identificador}/clave"), ("POST", "/api/homenajes/{identificador}/publicar"),
    ("PUT", "/api/homenajes/{identificador}/responsable"), ("POST", "/api/homenajes/{identificador}/guardar"),
    ("POST", "/api/homenajes/{identificador}/mostrar"), ("POST", "/api/homenajes/{identificador}/quitar"),
    ("POST", "/api/homenajes/{identificador}/deshacer"), ("DELETE", "/api/homenajes/{identificador}"),
    ("GET", "/api/homenajes/{identificador}/enlace"), ("POST", "/api/homenajes/{identificador}/enlace"),
}
DEL_PLAN = {("POST", "/subir_audio_voz/{identificador}"), ("PUT", "/api/mapa/{identificador}")}
PUERTA, RECORDAR, RECONOCER = ("/api/verificar_pin/{identificador}", "/api/familia/recordar/{identificador}",
                               "/api/familia/reconocer/{identificador}")
REPORTAR, RETIRAR = "/api/reportar/{identificador}", ("PUT", "/api/admin/estado/{identificador}")
RENOVAR, CODIGO = ("PUT", "/api/admin/renovar/{identificador}"), "/generar_qr/{identificador}"
SUBIDAS = {"/cambiar_foto_perfil/{identificador}", "/cambiar_foto_portada/{identificador}", "/subir_fotos/{identificador}",
           "/subir_audio_voz/{identificador}", "/api/familiar/foto/{identificador}"}
MOMENTO = "/agregar_momento/{identificador}"      # toma el homenaje para que no quede dos veces
DEL_CUADRO = {"/arbol/{identificador}/cuadro", "/api/cuadro/{identificador}/vista", "/api/cuadro/{identificador}/pdf"}
# La placa y su código tienen sus casillas propias en prueba_placa.py (66 y 69).
DEL_QR = {"/q/{codigo}", "/Q/{codigo}", "/api/qr/{identificador}/vista", "/api/qr/{identificador}/imagen",
          "/api/qr/{identificador}/hoja", "/api/qr/{identificador}/placa"}


def _igual(r):
    """Lo que se puede comparar de dos respuestas."""
    return r.status_code, r.content, sorted((k, v) for k, v in r.headers.items() if k != "date")


def prueba_1_no_se_sabe_si_existe():
    """1. Cada ruta con parámetro, como un extraño: un borrador contesta igual que uno que no existe."""
    borrador, c = siembra("borrador", **CON_CLAVE), base.cliente()
    valores, vistas = p.numeros(borrador), 0
    antes = base.vuelca()
    for metodo, direccion in p.con_parametro():
        quien = f"{metodo} {direccion}"
        if "reporte_id" in direccion:
            valores = dict(valores, reporte_id=1)
        limpia_frenos()
        uno, otro = pide(c, metodo, direccion, valores), pide(c, metodo, direccion, p.INVENTADO)
        assert _igual(uno) == _igual(otro), (quien, uno.status_code, uno.text[:200], otro.status_code, otro.text[:200])
        assert uno.status_code == (401 if direccion.startswith("/api/admin/") else 404), (quien, uno.status_code, uno.text[:200])
        if metodo != "GET":
            assert set(uno.json()) == {"detail"}, quien
        vistas += 1
    assert vistas > 50, vistas
    assert base.vuelca() == antes, "algo cambió"


def prueba_1_el_tiempo_tampoco_lo_dice():
    """1. Un cerrado cuesta las mismas consultas que uno que no existe: por la red, una de más se nota en la demora."""
    import database
    from sqlalchemy import event
    c, hechas, vistas = base.cliente(), [], 0

    def anota(conn, cursor, orden, *_):
        hechas.append(orden)

    def cuantas(metodo, direccion, valores):
        limpia_frenos()
        hechas.clear()
        return pide(c, metodo, direccion, valores).status_code, len(hechas)
    event.listen(database.engine, "before_cursor_execute", anota)
    try:
        for estado in ("borrador", "borrando", "guardado", "retirado", "en_pausa"):
            valores = p.numeros(_siembra(estado) if estado == "en_pausa" else siembra(estado, **CON_CLAVE))
            for metodo, direccion in p.con_parametro():
                if direccion.startswith("/api/admin/"):
                    continue
                if direccion == PUERTA and estado in ("guardado", "retirado", "en_pausa"):
                    continue              # ahí sí se dice: es por donde vuelve a entrar la familia
                uno, otro = cuantas(metodo, direccion, valores), cuantas(metodo, direccion, p.INVENTADO)
                assert uno == otro and uno[0] == 404, (estado, metodo, direccion, uno, otro, hechas)
                vistas += 1
    finally:
        event.remove(database.engine, "before_cursor_execute", anota)
    assert vistas > 100, vistas


def prueba_1_un_parametro_desconocido_no_pasa():
    """1. Una ruta nueva con un parámetro que la guardia no conoce se cae en vez de abrirse sola."""
    m = base.sitio()
    conocidos = {n for r in m.app.routes for n in getattr(r, "param_convertors", {})} - {"path"}
    assert conocidos <= m.PARAMETROS_CONOCIDOS, conocidos - m.PARAMETROS_CONOCIDOS

    def ruta_nueva(cosa_id: str):
        return {}
    antes = list(m.app.router.routes)
    m.app.add_api_route("/prueba/{cosa_id}", ruta_nueva)
    try:
        try:
            base.cliente().get("/prueba/1")
        except RuntimeError:
            return
        raise AssertionError("pasó")
    finally:
        m.app.router.routes[:] = antes


def _esperado(estado, papel, metodo, direccion):
    """(código, texto) de la casilla, según 3.2, 3.3 y el paso 11 de la guardia. El texto en None no se mira."""
    familia, antes = not estado.startswith("antes"), estado.startswith("antes")
    lee, ruta = metodo == "GET", (metodo, direccion)
    if direccion.startswith("/api/admin/"):
        if papel != "panel":
            return 401, None
        if estado == "borrando" and "/eliminar_" not in direccion and "probar_aviso" not in direccion:
            return 404, "Memorial no encontrado." if "gestion" in direccion else NO_ESTA
        if ruta == RETIRAR and estado == "borrador":
            return 409, CAMBIO                # nadie lo está viendo: no hay qué retirar (2.2)
        if ruta == RENOVAR:
            return (200, None) if estado == "en_pausa" else (409, SIN_VENCER)      # es el único pagado; las fechas están en prueba_anual
        # Aquí no hay correo ni WhatsApp configurado, y el botón de probarlos lo dice.
        return 400 if "probar_aviso" in direccion else 200, None

    # La guardia
    if papel != "panel":
        abre = {"borrador": papel == "llave", "publicado": True, "antes": True, "borrando": False}.get(estado, papel != "extrano")
        if not abre and not (direccion == PUERTA and estado not in ("borrador", "borrando")):
            return 404, NO_ESTA
        if direccion == PUERTA:
            return 200, None
        if estado == "quitado" and not lee and direccion != RECORDAR and not direccion.endswith(("/enlace", "/deshacer", "/quitar", "/mostrar")):
            return 409, SE_QUITO
        if estado.endswith("retirado") and not lee and direccion != RECORDAR:
            return 403, EN_REVISION
    if direccion == REPORTAR and (antes or estado == "borrando"):
        return 404, NO_ESTA                  # en los de antes se pide por WhatsApp (4.5)

    if direccion == CODIGO and estado in ("borrador", "borrando"):
        return 404, NO_ESTA                  # sin publicar no hay código, ni para quien lo está haciendo

    # Mientras se borra no se le puede guardar nada más, ni desde el panel.
    if estado == "borrando" and not lee and (direccion.startswith(("/api/homenajes/", "/api/familia/")) or direccion in SUBIDAS | {PUERTA, MOMENTO}):
        return 404, NO_ESTA

    # La ruta
    negado = SIN_PERMISO if familia else DE_ANTES
    if ruta in SOLO_LLAVE:
        if papel != "llave":
            return 403, {"extrano": None, "clave": SOLO_CON_LLAVE, "panel": SOLO_EN_PANEL}[papel]
        return "suya", None                  # lo que contesta cada orden en cada estado es la prueba 22
    if direccion == RECORDAR:
        return 403, None                     # aquí nadie trae un pase: es la prueba 37
    if direccion == RECONOCER:
        return 409, "Ya hay un celular reconocido. Pídele el enlace, o escríbenos."
    if ruta == ("GET", "/api/homenajes/{identificador}"):
        return (403, SIN_PERMISO) if papel == "extrano" else (200, None)
    if direccion in DEL_CUADRO:
        if antes or papel == "panel":
            return 200, None
        return (302, None) if direccion.startswith("/arbol/") else (403, SIN_PLAN)
    if lee or ruta in DE_VISITA or direccion == PUERTA:
        return 200, None
    if papel == "extrano":
        return 403, negado
    if ruta in DEL_PLAN and familia and papel != "panel":
        return 403, SIN_PLAN
    return 200, None


def _siembra(estado):
    """Uno en ese estado, con clave; los de antes, con un celular ya reconocido."""
    ahora, dias = datetime.datetime.utcnow(), datetime.timedelta
    if estado.startswith("antes"):
        llave = hashlib.md5(f"{time.time()}".encode()).hexdigest()
        h = siembra("retirado" if estado == "antes_retirado" else "publicado", familia=False, estado_previo="",
                    llave_hash=hashlib.sha256(llave.encode()).hexdigest(), **CON_CLAVE)
        h.llave = llave
        return h
    return {
        "borrador": lambda: siembra("borrador", **CON_CLAVE),
        "publicado": lambda: siembra("publicado", **CON_CLAVE),
        "oculto": lambda: siembra("guardado", **CON_CLAVE),
        "quitado": lambda: siembra("guardado", quitado_en=ahora, se_borra_en=ahora + dias(days=30), estado_previo="publicado", **CON_CLAVE),
        "retirado": lambda: siembra("retirado", estado_previo="publicado", **CON_CLAVE),
        "borrando": lambda: siembra("borrando", llave_hash="", **CON_CLAVE),
        "vencido": lambda: siembra("publicado", publicado_en=ahora - dias(days=40), **CON_CLAVE),
        "en_pausa": lambda: siembra("publicado", estado_pago="pagado", pagado_hasta=HACE_40, **CON_CLAVE),
    }[estado]()


ESTADOS = ("borrador", "publicado", "oculto", "quitado", "retirado", "borrando", "vencido", "en_pausa", "antes", "antes_retirado")


def _recorre(estados):
    m = base.sitio()
    # Dibujar el árbol en papel tarda segundos, y aquí solo se mira si dejan pasar.
    rutas = [(a, b) for a, b in p.con_parametro() if b not in DEL_QR and "reporte_id" not in b]
    mal, vistas = [], 0
    with base.anota_avisos(), base.cambia(m, _hacer_cuadro=lambda pagina: (b"%PDF-1.4", "{}")):
        for estado in estados:
            for papel, abre in p.PAPELES.items():
                h = None
                for metodo, direccion in rutas:
                    if h is None:
                        h = _siembra(estado)
                        c, valores = abre(h), p.numeros(h)
                    limpia_frenos()
                    mas = {"json": {"pin": PIN}} if direccion in (PUERTA, RECONOCER) else {}
                    if metodo == "PATCH":
                        mas = {"json": {"fechas": "1948 - 2023"}}      # «paso» no es de los de antes
                    if "gestion" in direccion and estado.startswith("antes"):
                        mas = {"json": {c: v for c, v in p.cuerpo(metodo, direccion)["json"].items() if c != "plan"}}
                    if (metodo, direccion) == RENOVAR and estado == "en_pausa":
                        mas = {"json": {"hasta": str(HACE_40)}}        # la fecha que se está viendo en el panel
                    r = pide(c, metodo, direccion, valores, **mas)
                    codigo, texto = _esperado(estado, papel, metodo, direccion)
                    vistas += 1
                    if codigo == "suya":
                        bien = r.status_code in (200, 409) and r.json().get("detail") not in (SE_QUITO, EN_REVISION)
                    else:
                        bien = r.status_code == codigo or (codigo == 200 and r.status_code == 201)
                        # Al abrir la página, el 404 es otra página. Que sea la misma de siempre lo mira la prueba 1.
                        if texto and not r.headers.get("content-type", "").startswith("text/html"):
                            bien = bien and r.json() == {"detail": texto}
                    if not bien:
                        mal.append((estado, papel, metodo, direccion, "da", r.status_code, r.text[:120], "y debía", codigo, texto))
                    if metodo != "GET" and r.status_code < 400:
                        h = None         # algo cambió: el siguiente empieza con uno nuevo
    assert not mal, f"{len(mal)} de {vistas}:\n" + "\n".join(map(str, mal[:40]))
    print(f"           {vistas} casillas")


def prueba_2_familia_abiertos():
    """2. Cada ruta con cada papel: borrador, publicado, oculto y con el pago vencido."""
    _recorre(("borrador", "publicado", "oculto", "vencido"))


def prueba_2_familia_en_pausa():
    """2. Lo mismo en uno que se venció y no se renovó."""
    _recorre(("en_pausa",))


def prueba_2_familia_cerrados():
    """2. Lo mismo en uno quitado, uno retirado y uno que se está borrando."""
    _recorre(("quitado", "retirado", "borrando"))


def prueba_2_de_antes():
    """2. Lo mismo en un memorial de antes, publicado y retirado (3.3)."""
    _recorre(("antes", "antes_retirado"))


def prueba_4_pedido_desde_otra_pagina():
    """4. Con la llave puesta, un cambio pedido desde otra página da 403 y no cambia nada. Sin encabezados, pasa."""
    m = base.sitio()
    h = siembra("publicado", **CON_CLAVE)
    c, valores = p.con_llave(h), p.numeros(h)
    cambian = [(metodo, r.path) for r in m.app.routes for metodo in sorted(getattr(r, "methods", None) or ())
               if metodo not in ("GET", "HEAD", "OPTIONS")]
    assert len(cambian) > 50
    antes = base.vuelca()
    for metodo, direccion in cambian:
        entrada = p.cuerpo(metodo, direccion) if (metodo, direccion) in p.CONTRATO or (metodo, direccion) in p.PROPIOS else {"json": {"password": "x"}}
        for encabezados in ({"Origin": "https://otro.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
            limpia_frenos()
            r = pide(c, metodo, direccion, valores, headers=encabezados, **{k: v for k, v in entrada.items()}) \
                if "{" in direccion else c.request(metodo, direccion, headers=encabezados, **entrada)
            assert (r.status_code, r.json()) == (403, {"detail": OTRO_SITIO}), (metodo, direccion, encabezados, r.status_code, r.text[:200])
    assert base.vuelca() == antes
    for encabezados in ({}, {"Origin": "https://testserver"}, {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}):
        limpia_frenos()
        r = c.patch(f"/api/homenajes/{h.identificador}", json={"fechas": "1948 - 2023"}, headers=encabezados)
        assert r.status_code == 200, (encabezados, r.text)
    # Mirar desde un enlace de otra página se puede.
    assert c.get(f"/perfil/{h.identificador}", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def prueba_5_la_guardia_no_detiene_el_sitio():
    """5. 45 peticiones lentas en curso y GET /salud contesta en menos de 0,2 s."""
    import httpx
    m = base.sitio()
    h = siembra("guardado", pin_hash=m.hashear_pin("clavel1948"))
    buscar = m._buscar_homenaje

    def despacio(*a, **k):
        time.sleep(1.5)
        return buscar(*a, **k)

    async def todo():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app), base_url="https://testserver", timeout=60) as c:
            lentas = [asyncio.ensure_future(c.get(f"/api/homenajes/{h.identificador}")) for _ in range(45)]
            await asyncio.sleep(0.4)
            tiempos = []
            for _ in range(3):
                empezo = time.time()
                assert (await c.get("/salud")).status_code == 200
                tiempos.append(time.time() - empezo)
            assert not all(t.done() for t in lentas), "las lentas ya habían acabado: no se midió nada"
            assert {r.status_code for r in await asyncio.gather(*lentas)} == {404}
            return min(tiempos), max(tiempos)
    with base.cambia(m, _buscar_homenaje=despacio):
        menor, mayor = asyncio.run(todo())
    print(f"           /salud entre {menor * 1000:.0f} y {mayor * 1000:.0f} ms")
    assert mayor < 0.2, mayor


def prueba_6_clave_mala_en_uno_oculto():
    """6. Seis claves malas: siempre 404, nunca 429. Con la buena después sigue el freno, hasta que pase el tiempo."""
    m = base.sitio()
    limpia_frenos()
    h, c = siembra("guardado", **CON_CLAVE), base.cliente()
    url = f"/api/homenajes/{h.identificador}"
    cerrado = c.get("/api/homenajes/" + p.INVENTADO["identificador"])
    for _ in range(m.MAX_INTENTOS):
        r = c.get(url, headers={"X-Family-Pin": "9999"})
        assert _igual(r) == _igual(cerrado), r.text
    for _ in range(3):
        assert _igual(c.get(url, headers={"X-Family-Pin": PIN})) == _igual(cerrado)
    with base.cambia(m, VENTANA_BLOQUEO=0):
        time.sleep(0.01)
        assert c.get(url, headers={"X-Family-Pin": PIN}).status_code == 200


def prueba_7_sin_clave_no_gasta_intentos():
    """7. Seis cambios sin encabezado en uno publicado: 403 cada vez, y la clave buena sigue abriendo."""
    limpia_frenos()
    h, c = siembra("publicado", **CON_CLAVE), base.cliente()
    for _ in range(8):
        r = c.delete(f"/eliminar_mensaje/{h.mensaje_id}")
        assert (r.status_code, r.json()["detail"]) == (403, SIN_PERMISO)
    assert c.post(f"/api/verificar_pin/{h.identificador}", json={"pin": PIN}).status_code == 200
    assert c.delete(f"/eliminar_mensaje/{h.mensaje_id}", headers={"X-Family-Pin": PIN}).status_code == 200


def prueba_8_el_dueno_crea_con_el_panel_abierto():
    """8. En el mismo navegador del panel crea un homenaje: es la llave quien manda, pone clave y publica."""
    limpia_frenos()
    c = p.en_el_panel()
    r = c.post("/api/homenajes", json={"llave": "8" * 31 + "a", "nombres": "Rosalba", "apellidos": "Díaz", "web": ""})
    assert r.status_code == 201, r.text
    url = "/api/homenajes/" + r.json()["identificador"]
    assert c.get(url).json()["permiso"] == "llave"
    assert c.put(url + "/clave", json={"clave": "clavel1948"}).json() == {"tiene_clave": True}
    with base.anota_avisos():
        r = c.post(url + "/publicar", json=p.CONTRATO[("POST", "/api/homenajes/{identificador}/publicar")]["entrada"])
    assert r.status_code == 200 and r.json()["estado"] == "publicado", r.text
    # En uno ajeno, el panel es el panel.
    assert c.get("/api/homenajes/" + siembra("borrador").identificador).json()["permiso"] == "dueno"


def prueba_9_ayuda_para_escribir_en_uno_ajeno():
    """9. Las dos rutas de ayuda con el identificador de un borrador ajeno: 404, igual que uno inventado, y sin gastar cupo."""
    import creacion
    m = base.sitio()
    pedidos = []

    async def escribe(instruccion, apartados):
        pedidos.append(instruccion)
        return "Un texto."
    h, c = siembra("borrador"), base.cliente()
    gastado = creacion.cuanto_va("ia")
    with base.cambia(m, _pedir_texto=escribe):
        for url, entrada in (("/api/generar_biografia", {"datos_clave": "Le gustaba cantar."}),
                             ("/api/generar_homenaje", {"perfil_nombre": "Rosalba", "parentezco_o_anecdota": "Fue mi vecina."})):
            respuestas = []
            for cual in (h.identificador, p.INVENTADO["identificador"]):
                limpia_frenos()
                respuestas.append(c.post(url, json=dict(entrada, identificador=cual)))
            assert _igual(respuestas[0]) == _igual(respuestas[1])
            assert (respuestas[0].status_code, respuestas[0].json()) == (404, {"detail": NO_ESTA}), respuestas[0].text
        assert not pedidos and creacion.cuanto_va("ia") == gastado
        limpia_frenos()
        r = p.con_llave(h).post("/api/generar_biografia", json={"identificador": h.identificador, "datos_clave": "Le gustaba cantar."})
        assert r.status_code == 200 and len(pedidos) == 1, r.text
        # En uno publicado, la visita puede pedir ayuda para su mensaje y no para la biografía.
        abierto = siembra("publicado")
        assert c.post("/api/generar_biografia", json={"identificador": abierto.identificador, "datos_clave": "x"}).status_code == 403
        r = c.post("/api/generar_homenaje", json={"identificador": abierto.identificador, "perfil_nombre": "Rosalba",
                                                 "parentezco_o_anecdota": "Fue mi vecina."})
        assert r.status_code == 200 and len(pedidos) == 2, r.text


def prueba_10_sin_lista_de_rutas():
    """10. Las páginas que enseñan todas las rutas del sitio no están."""
    c = base.cliente()
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(url).status_code == 404, url
