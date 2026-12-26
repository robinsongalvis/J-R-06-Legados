"""El contrato entre el servidor y las páginas. Aquí se revisa el archivo; la prueba 3 lo compara con las respuestas."""

import datetime
import json
import os
import re
import types

import base
import peticiones as p

import creacion
import notificaciones
import planes
import respaldo

with open(os.path.join(base.AQUI, "contrato.json"), encoding="utf-8") as archivo:
    CONTRATO = json.load(archivo)
RUTAS, OBJETOS = CONTRATO["rutas"], CONTRATO["objetos"]
VISIBLES = {"fotos", "portadas"}


def _ruta(metodo, direccion):
    return next(r for r in RUTAS if (r["metodo"], r["direccion"]) == (metodo, direccion))


def _textos(cosa):
    if isinstance(cosa, dict):
        cosa = list(cosa.values())
    if isinstance(cosa, list):
        for otra in cosa:
            yield from _textos(otra)
    elif isinstance(cosa, str):
        yield cosa


def prueba_esta_bien_escrito():
    """Ninguna ruta repetida; cada error dice su código y su texto; los grupos que se nombran existen."""
    cuales = [(r["metodo"], r["direccion"]) for r in RUTAS]
    assert len(set(cuales)) == len(cuales) == 72
    fijas = {"metodo", "direccion", "nueva", "seccion", "quien", "entrada", "codigo", "respuesta", "errores", "errores_comunes"}
    for r in RUTAS:
        quien = f"{r['metodo']} {r['direccion']}"
        assert fijas <= set(r), quien
        assert set(r["errores_comunes"]) <= set(CONTRATO["errores_comunes"]) and "cualquiera" in r["errores_comunes"], quien
        assert (r["respuesta"] is None) == ("respuesta_tipo" in r or r["codigo"] == 302), quien
        # Guardar algo de la familia siempre puede chocar con un homenaje quitado o en revisión.
        if "permiso_para_cambiar" in r["errores_comunes"] and r["metodo"] != "GET":
            assert {"quitado", "retirado"} <= set(r["errores_comunes"]), quien
    for lista in [r["errores"] for r in RUTAS] + list(CONTRATO["errores_comunes"].values()):
        for e in lista:
            assert set(e) <= {"codigo", "detail", "cuando", "retry_after"} and e["detail"] and 400 <= e["codigo"] < 600, e


def prueba_las_rutas_de_hoy_existen():
    """Las que no son nuevas están en main.py con esa misma dirección."""
    main = base.sitio()
    hay = {(m, r.path) for r in main.app.routes for m in getattr(r, "methods", None) or ()}
    faltan = [(r["metodo"], r["direccion"]) for r in RUTAS if not r["nueva"] and (r["metodo"], r["direccion"]) not in hay]
    assert not faltan, faltan


def prueba_los_ejemplos_dicen_lo_que_dicen_los_planes():
    """Precios, topes, funciones y enlaces de los ejemplos salen de planes.py y notificaciones.py."""
    legados = OBJETOS["LEGADOS"]
    inicial = planes.PLANES[planes.PLAN_INICIAL]
    assert legados["planes"] == planes.para_elegir() and legados["textoPrecio"] == planes.texto_precio()
    assert legados["textoVencer"] == planes.texto_vencer()
    assert legados["diasParaPagar"] == planes.DIAS_PARA_PAGAR
    assert OBJETOS["Homenaje"]["pago"]["precio_largo"] == legados["planes"][0]["precio_largo"]
    assert OBJETOS["HOMENAJE"]["pago"]["precio_largo"] == legados["planes"][1]["precio_largo"]
    ejemplos = [(legados, inicial)] + [(OBJETOS[o], planes.PLANES[OBJETOS[o]["plan"]]) for o in ("Homenaje", "HOMENAJE")]
    for ejemplo, plan in ejemplos:
        assert ejemplo["funciones"] == planes.funciones_de(plan)
        if "topes" in ejemplo:
            assert {k: ejemplo["topes"][k] for k in VISIBLES} == {k: plan[k] for k in VISIBLES}
        if "pago" in ejemplo:
            assert ejemplo["pago"]["valor_texto"] == planes.pesos(plan["precio"])
            assert ejemplo["audio_cabe"] == ejemplo["funciones"]["audio"]
    de = f"https://wa.me/{notificaciones.WA_CONTACTO}?"
    enlaces = [t for t in _textos(CONTRATO) if t.startswith("https://wa.me/")]
    assert len(enlaces) > 8 and sum(not t.startswith(de) for t in enlaces) == 3, "los del panel van a la persona responsable"
    assert legados["ayuda"]["general"] == notificaciones.enlace_whatsapp("Necesito ayuda con un homenaje.")


def prueba_el_ejemplo_del_panel_y_del_respaldo():
    """La fila de un homenaje sin pagar es la que arma planes.py; el respaldo trae las mismas claves que respaldo.py."""
    fila = _ruta("GET", "/api/admin/estadisticas")["respuesta"]["perfiles"][0]
    quien = types.SimpleNamespace(creado_por="familia", codigo_qr=fila["codigo"], publicado_en=datetime.datetime(2026, 12, 24, 15),
                                  **{k: fila[k] for k in ("plan", "estado", "estado_pago", "nombre", "contacto_nombre", "contacto_telefono")})
    assert fila["precio"] == planes.plan_de(quien)["precio"] and fila["precio_largo"] == planes.precio_largo(quien)
    assert fila["pagar_hasta"] == planes.dia_limite(quien).isoformat()
    assert fila["plazo_texto"] == planes.plazo_texto(quien, datetime.datetime(2026, 12, 24, 16))
    assert fila["whatsapp_responsable"] == planes.whatsapp_responsable(quien)

    main = base.sitio()
    a = base.siembra("publicado")
    db = main.database.SessionLocal()
    try:
        copia = respaldo.armar(db, main._datos_familiar)
    finally:
        db.close()
    suyo = next(h for h in copia["perfiles"] if h["id"] == a.id)
    ejemplo = _ruta("GET", "/api/admin/respaldo")["respuesta"]
    assert set(ejemplo) == set(copia)
    uno = ejemplo["perfiles"][0]
    assert set(uno) == set(suyo)
    for lista in ("gestion", "mapa"):
        assert set(uno[lista]) == set(suyo[lista])
    for lista in ("fotos", "mensajes", "momentos", "familiares", "velas_dedicadas"):
        assert set(uno[lista][0]) == set(suyo[lista][0]), lista


def prueba_cada_texto_de_creacion_esta_en_el_contrato():
    """Todo lo que creacion.py le puede decir a una familia está en el contrato, letra por letra."""
    with open(creacion.__file__, encoding="utf-8") as f:
        codigo = f.read()
    dichos = re.findall(r'(?:Choque|NoAhora|ValueError|NoEsta)\(\s*f?"([^"]+)"', codigo)
    assert len(dichos) > 12

    def plano(texto):
        return re.sub(r"\{[^}]*\}", "#", texto)
    hay = {plano(t) for t in _textos(CONTRATO)}
    faltan = [t for t in dichos if plano(t) not in hay]
    assert not faltan, faltan


# ==========================================
# 3. LO QUE CONTESTA CADA RUTA
# ==========================================
DEL_QR = ("/q/", "/api/qr/", "/generar_qr/")          # las hace y las prueba otro equipo (ADENDA 4)
# Lo que en el ejemplo trae algo y puede venir vacío, o al revés.
PUEDE_FALTAR = {"hasta", "subir", "se_borra_el", "quitado_el", "aceptada_el", "pin_debil", "pagar_hasta", "pagado_hasta", "fecha_pago",
                "publicado_en", "se_borra_en", "quitado_en", "autorizacion_en", "ultima_edicion", "dibujo", "trae"}
DEL_DIBUJO = {"nivel", "variante[]"}        # el dibujo del árbol mezcla números y letras en el mismo sitio


def _compara(ejemplo, dado, donde=""):
    """Las diferencias de claves y de tipos entre el ejemplo del contrato y lo que contestó el sitio."""
    if isinstance(ejemplo, dict) and isinstance(dado, dict):
        malas = [f"{donde}: sobra {k}" for k in set(dado) - set(ejemplo)] + [f"{donde}: falta {k}" for k in set(ejemplo) - set(dado)]
        for k in set(ejemplo) & set(dado):
            malas += _compara(ejemplo[k], dado[k], f"{donde}.{k}")
        return malas
    if isinstance(ejemplo, list) and isinstance(dado, list):
        return [m for cosa in dado for m in _compara(ejemplo[0], cosa, donde + "[]")] if ejemplo else []
    campo = donde.rsplit(".", 1)[-1]
    if ejemplo is None or (dado is None and campo in PUEDE_FALTAR) or campo in DEL_DIBUJO:
        return []

    def clase(cosa):
        return "número" if type(cosa) in (int, float) else type(cosa).__name__
    return [] if clase(ejemplo) == clase(dado) else [f"{donde}: {clase(ejemplo)} y llegó {clase(dado)} ({str(dado)[:40]})"]


def _esta_en_el_contrato(r, ruta):
    """El error que contestó, con su código, su texto y su Retry-After, está escrito para esa ruta."""
    posibles = ruta["errores"] + [e for grupo in ruta["errores_comunes"] for e in CONTRATO["errores_comunes"][grupo]]
    dicho = r.json()
    if r.status_code == 422 and "lectura" not in ruta["errores_comunes"]:
        return True         # las rutas de antes siguen con su 422 (ES 4.1)
    assert set(dicho) == {"detail"} and isinstance(dicho["detail"], str), r.text[:200]
    for e in posibles:
        molde = ".+".join(re.escape(t) for t in re.split(r"\{\w+\}", e["detail"]))
        if e["codigo"] == r.status_code and re.fullmatch(molde, dicho["detail"], re.S):
            if bool(e.get("retry_after")) == ("retry-after" in r.headers):
                return True
    return False


def _caso(ruta):
    """El homenaje, el papel y los cambios con que esa ruta contesta bien. (homenaje, cliente, lo que cambia del cuerpo)"""
    metodo, direccion, entrada = ruta["metodo"], ruta["direccion"], ruta["entrada"]
    estado = {"mostrar": "guardado", "deshacer": "quitado", "publicar": "borrador"}.get(direccion.rsplit("/", 1)[-1], "publicado")
    if (metodo, direccion) == ("DELETE", "/api/homenajes/{identificador}"):
        estado = "borrador"
    columnas = dict(plan="premium", estado_pago="pagado", mapa_lat="6.4", mapa_lng="-73.3", **p.CON_CLAVE)
    if "/renovar/" in direccion:
        columnas["pagado_hasta"] = datetime.date.fromisoformat(entrada["hasta"])
    familia = "reconocer" not in direccion
    if estado == "quitado":
        ahora = datetime.datetime.utcnow()
        columnas.update(quitado_en=ahora, se_borra_en=ahora + datetime.timedelta(days=30), estado_previo="publicado")
    if direccion.endswith("/publicar"):
        columnas.update(pin_familia="", pin_hash="sin-clave")
    elif "/recordar/" in direccion:         # sin huella no hay pase
        columnas.update(pin_familia="", pin_hash=base.sitio().hashear_pin(p.PIN))
    h = base.siembra("guardado" if estado == "quitado" else estado, familia=familia,
                     **(columnas if familia else dict(pin_familia="clavel1948", pin_hash="")))
    cambios = {}
    if "llave" in (entrada or {}):
        cambios["llave"] = os.urandom(16).hex() if direccion == "/api/homenajes" else h.llave
    if "pin" in (entrada or {}):
        cambios["pin"] = p.PIN if familia else "clavel1948"
    if "identificador" in (entrada or {}):
        cambios["identificador"] = "abuelo-jose-3" if direccion == "/crear_perfil/" else h.identificador
    cliente = p.en_el_panel() if ruta["quien"] == "administración" else p.con_llave(h) if familia else base.cliente()
    if estado == "borrador" and direccion.endswith("/publicar"):
        p.dice(cliente.put(f"/api/homenajes/{h.identificador}/clave", json={"clave": "Clavel 1948"}), 200)
    if direccion.startswith("/api/familia/recordar/"):
        p.dice(cliente.post(f"/api/verificar_pin/{h.identificador}", json={"pin": p.PIN}), 200)
    return h, cliente, cambios


def _las_que_reviso():
    return [r for r in RUTAS if not r["direccion"].startswith(DEL_QR)]


def prueba_3_cada_ruta_contesta_lo_del_contrato():
    """3. Cada ruta de la sección 4 contesta con el código, las claves y los tipos de su ejemplo."""
    main = base.sitio()

    async def escribe(instruccion, apartados):
        return "Un texto."
    malas, vistas = [], 0
    with base.cambia(main, _pedir_texto=escribe):
        for ruta in _las_que_reviso():
            quien = f"{ruta['metodo']} {ruta['direccion']}"
            p.limpia_frenos()
            h, cliente, cambios = _caso(ruta)
            mas = p.cuerpo(ruta["metodo"], ruta["direccion"])
            if cambios:
                mas["json"].update(cambios)
            valores = dict(p.numeros(h), reporte_id=_un_reporte(h))
            if (ruta["metodo"], ruta["direccion"]) == ("GET", "/api/mapa_coords/{identificador}"):
                assert cliente.put(f"/api/mapa/{h.identificador}", json={"lat": "6.4432", "lng": "-73.3372"}).status_code == 200
            r = p.pide(cliente, ruta["metodo"], ruta["direccion"], valores, **mas)
            vistas += 1
            if r.status_code != ruta["codigo"]:
                malas.append(f"{quien}: {r.status_code} {r.text[:160]}")
                continue
            tipo = r.headers.get("content-type", "")
            if ruta["respuesta"] is None:
                if not tipo.startswith(ruta["respuesta_tipo"]):
                    malas.append(f"{quien}: {tipo}")
                continue
            malas += [f"{quien} {m}" for m in _compara(ruta["respuesta"], r.json())]
    assert not malas, "\n".join(malas)
    print(f"      {vistas} rutas", end="")


def _un_reporte(h):
    import database
    with database.SessionLocal() as db:
        return db.query(database.Reporte).filter(database.Reporte.perfil_id == h.id).first().id


def _dicho(r):
    """Lo que dice una respuesta, en un renglón corto: de una página, su texto sin etiquetas."""
    return " ".join(re.sub(r"<style.*?</style>|<[^>]+>", " ", r.text, flags=re.S).split())[:160]


def prueba_3_cada_error_es_uno_del_contrato():
    """3. Todo error es {"detail": texto}, y ese texto está escrito para esa ruta en el contrato."""
    ahora = datetime.datetime.utcnow()
    casas = {"borrador": {}, "publicado": {}, "retirado": dict(estado_previo="publicado"), "antes": dict(familia=False),
             "quitado": dict(quitado_en=ahora, se_borra_en=ahora + datetime.timedelta(days=30), estado_previo="publicado")}
    malas, errores = set(), 0
    for ruta in _las_que_reviso():
        metodo, direccion = ruta["metodo"], ruta["direccion"]
        for como in list(casas) + ["ninguno"]:
            # Uno nuevo para cada ruta: las del panel y las de borrar cambian el que tocan. El panel va de último.
            h = None if como == "ninguno" else base.siembra(
                {"antes": "publicado", "quitado": "guardado"}.get(como, como), **dict(casas[como], **p.CON_CLAVE))
            for papel in ("extrano", "clave", "llave", "panel"):
                if (h is None or not h.llave) and papel == "llave":
                    continue
                for roto in (False, True):
                    if roto and (ruta["entrada"] is None or ruta.get("entrada_tipo")):
                        continue
                    p.limpia_frenos()
                    mas = {"content": b"{", "headers": {"Content-Type": "application/json"}, "json": None} if roto else {}
                    valores = p.INVENTADO if h is None else p.numeros(h)
                    r = p.pide(p.PAPELES[papel](h), metodo, direccion, valores, **mas)
                    if r.status_code < 400:
                        continue
                    errores += 1
                    if ruta.get("respuesta_tipo") == "text/html" and r.headers["content-type"].startswith("text/html"):
                        bien = any(e["codigo"] == r.status_code and e["detail"].rstrip(".") in r.text for e in ruta["errores"])
                    else:
                        bien = _esta_en_el_contrato(r, ruta)
                    if not bien:
                        malas.add(f"{metodo} {direccion} ({como}, {papel}{', roto' if roto else ''}): {r.status_code} {_dicho(r)}")
    assert not malas, f"{len(malas)} de {errores}\n" + "\n".join(sorted(malas)[:60])
    print(f"      {errores} errores", end="")


def prueba_3_lo_que_reciben_las_paginas():
    """5. LEGADOS, HOMENAJE, FAMILIA y los datos de /privacidad: las claves y los tipos del contrato."""
    p.limpia_frenos()
    h = base.siembra("publicado", codigo_qr="k7m3xw")
    c, malas = p.con_llave(h), []
    for url, dato, objeto in (("/", "legados", "LEGADOS"), ("/crear", "legados", "LEGADOS"), ("/familia", "familia", "FAMILIA"),
                              (f"/perfil/{h.identificador}", "homenaje", "HOMENAJE"), ("/privacidad", "responsable", "responsable")):
        r = c.get(url)
        assert r.status_code == 200, (url, r.text[:200])
        malas += [f"{url} {m}" for m in _compara(OBJETOS[objeto], r.context[dato])]
        json.dumps(r.context[dato], ensure_ascii=False)       # tojson lo tiene que poder escribir
    malas += [f"GET {m}" for m in _compara(OBJETOS["Homenaje"], c.get(f"/api/homenajes/{h.identificador}").json())]
    assert not malas, "\n".join(malas)
