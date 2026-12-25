"""Entrar desde otro aparato y las galletas: pruebas 37 a 43 y 45."""

import hashlib
import re
import time

import base
from base import siembra

import creacion
import peticiones as p
from peticiones import CON_CLAVE, NO_ESTA, PIN, SIN_PERMISO, con_llave, dice, dos_a_la_vez, limpia_frenos, pide
from prueba_guardia import DEL_QR, _igual

DIA, ANO_LARGO = 86400, 400 * 86400
NO_SIRVE = "Este enlace ya no sirve. Puede que la familia haya hecho uno nuevo."
MUCHOS = "Fueron muchos intentos. Espera 15 minutos y prueba otra vez."
YA_HAY = "Ya hay un celular reconocido. Pídele el enlace, o escríbenos."
CLAVE = "Clavel 1948"


def _con_huella(estado="publicado", clave=PIN, **mas):
    """Con la clave ya guardada como huella: mientras está en claro no se dan pases."""
    m = base.sitio()
    if mas.get("familia", True):
        clave = creacion.igualar_clave(clave)
    return siembra(estado, con_todo=False, pin_hash=m.hashear_pin(clave), pin_familia="", **mas)


def _galletas(r):
    """{nombre: (valor, {atributos en minúscula})} de las que pone o apaga la respuesta."""
    salen = {}
    for linea in r.headers.get_list("set-cookie"):
        primero, *resto = [parte.strip() for parte in linea.split(";")]
        nombre, valor = primero.split("=", 1)
        salen[nombre] = (valor, {parte.lower() for parte in resto})
    return salen


def _apagadas(r):
    return {n for n, (valor, atributos) in _galletas(r).items() if "max-age=0" in atributos}


def _en_el_futuro(segundos):
    """Como si hubiera pasado ese tiempo."""
    de_verdad = time.time
    return base.cambia(time, time=lambda: de_verdad() + segundos)


def _entra_con_clave(h, clave=PIN, mio=None):
    """Un celular donde se escribió la clave, y si se dijo, se contestó «¿es tuyo?»."""
    c = base.cliente()
    dice(c.post(f"/api/verificar_pin/{h.identificador}", json={"pin": clave}), 200)
    if mio is not None:
        assert dice(c.post(f"/api/familia/recordar/{h.identificador}", json={"mio": mio}), 200) == {"mio": mio}
    return c


def prueba_37_el_pase():
    """37. Con «No» dura hasta cerrar el navegador y como mucho un día; con «Sí», 400 días."""
    h = _con_huella("guardado")             # oculto: solo se abre con llave, clave o pase
    ver, recordar = f"/api/homenajes/{h.identificador}", f"/api/familia/recordar/{h.identificador}"
    c = base.cliente()
    dice(c.get(ver), 404, NO_ESTA)
    # Sin pase no hay qué recordar, y uno cerrado no cuenta que existe.
    dice(c.post(recordar, json={"mio": True}), 404, NO_ESTA)
    r = c.post(f"/api/verificar_pin/{h.identificador}", json={"pin": PIN})
    assert dice(r, 200) == {"success": True, "puede_reconocer": False}
    nombre = f"pase_{h.id}"
    for corto in (r, c.post(recordar, json={"mio": False})):
        dice(corto, 200)
        assert not any(a.startswith(("max-age", "expires")) for a in _galletas(corto)[nombre][1])
    assert dice(c.get(ver), 200)["permiso"] == "pin"
    with _en_el_futuro(DIA - 60):
        dice(c.get(ver), 200)
    with _en_el_futuro(DIA + 60):
        dice(c.get(ver), 404, NO_ESTA)
        dice(c.post(recordar, json={"mio": True}), 404, NO_ESTA)       # uno vencido no se alarga solo
    r = c.post(recordar, json={"mio": True})
    assert dice(r, 200) == {"mio": True} and f"max-age={ANO_LARGO}" in _galletas(r)[nombre][1]
    with _en_el_futuro(ANO_LARGO - 60):
        dice(c.get(ver), 200)
    with _en_el_futuro(ANO_LARGO + 60):
        dice(base.cliente(cookies={nombre: _galletas(r)[nombre][0]}).get(ver), 404, NO_ESTA)
    # La clave viaja firmada en pedazos de su huella: nunca entera.
    guardada = base.fila(h.id).pin_hash
    import base64
    adentro = base64.urlsafe_b64decode(_galletas(r)[nombre][0].split(".")[0]).decode()
    assert guardada not in adentro and PIN not in adentro and guardada.split("$")[-1] not in adentro
    # Un pase no sirve para otro homenaje, ni cambiándole la vigencia a mano.
    otro = _con_huella("guardado")
    valor = _galletas(r)[nombre][0]
    dice(base.cliente(cookies={f"pase_{otro.id}": valor}).get(f"/api/homenajes/{otro.identificador}"), 404, NO_ESTA)
    dice(base.cliente(cookies={nombre: valor[:-1] + ("0" if valor[-1] != "0" else "1")}).get(ver), 404, NO_ESTA)
    # En uno publicado, sin pase: 403.
    a_la_vista = _con_huella()
    dice(base.cliente().post(f"/api/familia/recordar/{a_la_vista.identificador}", json={"mio": True}), 403, SIN_PERMISO)


def prueba_37_sin_clave_no_hay_pase():
    """37. Con la clave todavía en claro no se da pase: la página sigue con el encabezado, como antes."""
    h = siembra("publicado", familia=False, con_todo=False, **CON_CLAVE)
    r = base.cliente().post(f"/api/verificar_pin/{h.identificador}", json={"pin": PIN})
    assert dice(r, 200)["success"] and _galletas(r) == {}


def prueba_38_cambiar_la_clave():
    """38. Con la clave en dos celulares, el dueño la cambia: los dos pases dejan de servir y la llave sigue."""
    h = _con_huella("guardado", clave=CLAVE)
    ver = f"/api/homenajes/{h.identificador}"
    primo, tia, dueno = _entra_con_clave(h, "clavel1948", mio=True), _entra_con_clave(h, CLAVE, mio=False), con_llave(h)
    for c in (primo, tia):
        assert dice(c.get(ver), 200)["permiso"] == "pin"
    assert dice(dueno.get(ver), 200)["permiso"] == "llave"
    dice(dueno.put(f"{ver}/clave", json={"clave": "Orquídea 77"}), 200)
    for c in (primo, tia):
        dice(c.get(ver), 404, NO_ESTA)
    assert dice(dueno.get(ver), 200)["permiso"] == "llave"
    dice(base.cliente().post(f"/api/verificar_pin/{h.identificador}", json={"pin": CLAVE}), 401, "PIN incorrecto")
    assert dice(_entra_con_clave(h, "orquidea 77").get(ver), 200)["permiso"] == "pin"


def prueba_39_un_enlace_nuevo():
    """39. El enlace anterior deja de abrir en todas partes, el nuevo abre, y los pases siguen."""
    h = _con_huella("guardado")
    ver, enlace = f"/api/homenajes/{h.identificador}", f"/api/homenajes/{h.identificador}/enlace"
    dueno, hermano, tia = con_llave(h), con_llave(h), _entra_con_clave(h, mio=True)
    antes = dice(dueno.get(enlace), 200)["enlace"]
    assert re.fullmatch(r"https?://[^/]+/familia#" + h.llave, antes), antes
    r = dueno.post(enlace)
    nuevo = dice(r, 200)["enlace"]
    llave = nuevo.split("#")[1]
    assert llave != h.llave and _galletas(r)[f"familia_{h.id}"][0] == llave
    # Solo su huella queda en la base.
    assert base.fila(h.id).llave_hash == hashlib.sha256(llave.encode()).hexdigest()
    for que in ("mirar", "entrar"):
        dice(base.cliente().post(f"/api/familia/{que}", json={"llave": h.llave}), 404, NO_SIRVE)
    dice(hermano.get(ver), 404, NO_ESTA)
    assert dice(tia.get(ver), 200)["permiso"] == "pin"
    otro = base.cliente()
    r = otro.post("/api/familia/entrar", json={"llave": llave})
    assert dice(r, 200) == {"identificador": h.identificador, "nombre": base.fila(h.id).nombre, "estado": "guardado",
                            "url": f"/perfil/{h.identificador}"}
    assert dice(otro.get(ver), 200)["permiso"] == "llave" and dice(otro.get(enlace), 200)["enlace"] == nuevo


def prueba_39_el_enlace_nuevo_lo_trae_el_celular():
    """39. Si la respuesta se pierde, el celular ya tiene la llave: entra con ella y no se queda por fuera."""
    h, otro = _con_huella("publicado"), siembra("publicado", con_todo=False)
    enlace, ver = f"/api/homenajes/{h.identificador}/enlace", f"/api/homenajes/{h.identificador}"
    c, suya = con_llave(h), hashlib.md5(h.llave.encode()).hexdigest()
    for mala in ("abc", suya.upper(), suya + "0", otro.llave):      # mal escrita, o la de otro homenaje
        dice(c.post(enlace, json={"llave": mala}), 400)
    assert dice(c.get(enlace), 200)["enlace"].endswith("#" + h.llave), "sigue sirviendo la de antes"
    dice(con_llave(h).post(enlace, json={"llave": suya}), 200)      # contestó, pero a este celular no le llegó
    dice(c.get(ver), 403, SIN_PERMISO)
    dice(c.post("/api/familia/entrar", json={"llave": suya}), 200)
    assert dice(c.get(ver), 200)["permiso"] == "llave" and dice(c.get(enlace), 200)["enlace"].endswith("#" + suya)


def prueba_40_mirar():
    """40. Dice de quién es sin dejar nada en el aparato. Después de 20 enlaces malos no contesta más."""
    limpia_frenos()
    h, c = siembra("publicado", con_todo=False), base.cliente()
    nombre = base.fila(h.id).nombre
    r = c.post("/api/familia/mirar", json={"llave": h.llave})
    assert dice(r, 200) == {"nombre": nombre, "estado": "publicado", "url": f"/perfil/{h.identificador}"} and _galletas(r) == {}
    # «Solo quiero verlo» va a la página, y solo si de verdad abre.
    import datetime
    vencido = siembra("publicado", con_todo=False, publicado_en=datetime.datetime.utcnow() - datetime.timedelta(days=40))
    for otro, estado in ((vencido, "publicado"), (siembra("guardado", con_todo=False), "guardado"), (siembra(con_todo=False), "borrador")):
        assert dice(c.post("/api/familia/mirar", json={"llave": otro.llave}), 200) == {
            "nombre": base.fila(otro.id).nombre, "estado": estado, "url": ""}
    # Un borrador se abre en el asistente, en el paso donde iba.
    for paso, sigue in (("", "nacio"), ("foto", "foto")):
        b = siembra(con_todo=False, paso=paso)
        assert dice(base.cliente().post("/api/familia/entrar", json={"llave": b.llave}), 200)["url"] == f"/crear?h={b.identificador}#paso-{sigue}"
    borrando = siembra("borrando", con_todo=False)
    malas = [borrando.llave, "", "x", "a" * 31, "A" * 32] + [creacion.llave_nueva() for _ in range(15)]
    for i, mala in enumerate(malas):
        dice(c.post(f"/api/familia/{'entrar' if i % 2 else 'mirar'}", json={"llave": mala}), 404, NO_SIRVE)
    for que in ("mirar", "entrar"):
        r = c.post(f"/api/familia/{que}", json={"llave": h.llave})
        dice(r, 429, MUCHOS)
        assert "retry-after" not in r.headers and _galletas(r) == {}
    # La clave y lo demás de esa conexión siguen: son frenos aparte.
    dice(c.get(f"/api/homenajes/{h.identificador}"), 403, SIN_PERMISO)
    with _en_el_futuro(901):
        dice(c.post("/api/familia/mirar", json={"llave": h.llave}), 200)
    limpia_frenos()


def prueba_41_los_atributos():
    """41. HttpOnly, Lax, para todo el sitio y seguras, menos en el computador de quien programa."""
    from fastapi.testclient import TestClient
    m = base.sitio()
    for sitio, segura in (("https://legados.example", True), ("http://legados.example", True),
                          ("http://localhost:8855", False), ("http://127.0.0.1:8855", False)):
        limpia_frenos()
        h = _con_huella()
        viejo = _con_huella(familia=False, clave=CLAVE)

        def abre(**galletas):
            return TestClient(m.app, base_url=sitio, cookies=galletas)
        r = abre().post(f"/api/verificar_pin/{h.identificador}", json={"pin": PIN})
        corto = _galletas(r)[f"pase_{h.id}"]
        largo = abre(**{f"pase_{h.id}": corto[0]}).post(f"/api/familia/recordar/{h.identificador}", json={"mio": True})
        casos = {
            "crear": p.empieza(abre()), "entrar": abre().post("/api/familia/entrar", json={"llave": h.llave}),
            "enlace": abre(**{f"familia_{h.id}": h.llave}).post(f"/api/homenajes/{h.identificador}/enlace"),
            "reconocer": abre().post(f"/api/familia/reconocer/{viejo.identificador}", json={"pin": CLAVE}), "largo": largo}
        comunes = {"httponly", "samesite=lax", "path=/"} | ({"secure"} if segura else set())
        assert corto[1] == comunes, (sitio, corto)
        for cual, r in casos.items():
            assert r.status_code in (200, 201), (cual, r.text)
            (nombre, (_, atributos)), = _galletas(r).items()
            assert nombre.startswith("pase_" if cual == "largo" else "familia_"), nombre
            assert {a for a in atributos if not a.startswith("expires")} == comunes | {f"max-age={ANO_LARGO}"}, (sitio, cual, atributos)


def prueba_41_donde_se_renuevan():
    """41. La llave y el pase largo se ponen otra vez en tres rutas, y en ninguna otra. El corto, en ninguna."""
    m = base.sitio()
    h = siembra("publicado", pin_hash=m.hashear_pin(PIN), plan="premium", estado_pago="pagado")
    valores = p.numeros(h)
    largo = _entra_con_clave(h, mio=True).cookies[f"pase_{h.id}"]
    corto = _entra_con_clave(h).cookies[f"pase_{h.id}"]
    nombres = {f"familia_{h.id}", f"pase_{h.id}"}
    las_tres = {"/", "/perfil/{identificador}", "/api/homenajes/{identificador}"}
    vistas = 0
    with base.anota_avisos(), base.cambia(m, _hacer_cuadro=lambda pagina: (b"%PDF-1.4", "{}")):
        for ruta in m.app.routes:
            if "GET" not in getattr(ruta, "methods", ()) or ruta.path in DEL_QR or "reporte_id" in ruta.path:
                continue
            limpia_frenos()
            c = base.cliente(cookies={f"familia_{h.id}": h.llave, f"pase_{h.id}": largo})
            r = pide(c, "GET", ruta.path, valores) if "{" in ruta.path else c.get(ruta.path, follow_redirects=False)
            salen = {n: _galletas(r)[n] for n in nombres & set(_galletas(r))}
            assert set(salen) == (nombres if ruta.path in las_tres else set()), (ruta.path, r.status_code, set(salen))
            for nombre, (valor, atributos) in salen.items():
                assert f"max-age={ANO_LARGO}" in atributos and (valor == h.llave) == nombre.startswith("familia")
            c = base.cliente(cookies={f"pase_{h.id}": corto})
            r = pide(c, "GET", ruta.path, valores) if "{" in ruta.path else c.get(ruta.path, follow_redirects=False)
            assert not nombres & set(_galletas(r)), ("corto", ruta.path)
            vistas += 1
        # Al cambiar algo tampoco.
        c = con_llave(h)
        for metodo, direccion in p.con_parametro():
            if metodo != "GET" and direccion.startswith("/api/homenajes/") and "enlace" not in direccion and "quitar" not in direccion:
                limpia_frenos()
                r = pide(c, metodo, direccion, valores)
                assert not nombres & set(_galletas(r)), (metodo, direccion, _galletas(r))
    assert vistas >= 8, vistas
    # El renovado vuelve a contar desde hoy.
    h = _con_huella("guardado")
    c = _entra_con_clave(h, mio=True)
    with _en_el_futuro(300 * DIA):
        dice(c.get(f"/api/homenajes/{h.identificador}"), 200)
    with _en_el_futuro(600 * DIA):
        dice(base.cliente(cookies=dict(c.cookies)).get(f"/api/homenajes/{h.identificador}"), 200)


def prueba_42_cien_llaves():
    """42. Con cien guardadas se apagan las que ya no abren. Una que sirve, nunca."""
    m = base.sitio()
    todos = [siembra(con_todo=False) for _ in range(101)]
    llaves = {f"familia_{h.id}": h.llave for h in todos}
    viejas = {f"familia_{todos[i].id}" for i in (3, 60)}
    con_viejas = dict(llaves, **{n: creacion.llave_nueva() for n in viejas})
    # La portada mira hasta cien y muestra veinte.
    r = base.cliente(cookies=con_viejas).get("/")
    assert _apagadas(r) == viejas and len(set(_galletas(r)) - viejas) == 20
    r = base.cliente(cookies=llaves).get("/")
    assert _apagadas(r) == set() and len(_galletas(r)) == 20
    # Al entrar a otro más, lo mismo: y la nueva se pone aunque las cien sirvan.
    otro = siembra(con_todo=False)
    r = base.cliente(cookies=con_viejas).post("/api/familia/entrar", json={"llave": otro.llave})
    dice(r, 200)
    assert _apagadas(r) == viejas and set(_galletas(r)) == viejas | {f"familia_{otro.id}"}
    r = base.cliente(cookies=llaves).post("/api/familia/entrar", json={"llave": otro.llave})
    assert _apagadas(r) == set() and set(_galletas(r)) == {f"familia_{otro.id}"}
    # Uno que se está borrando cuenta como que ya no abre.
    borrando = siembra("borrando", con_todo=False)
    r = base.cliente(cookies={f"familia_{borrando.id}": borrando.llave}).get("/")
    assert _apagadas(r) == {f"familia_{borrando.id}"}
    # Pases, hasta veinte: sale el que no sirve, y si todos sirven, el más viejo.
    con_pase = [_con_huella() for _ in range(21)]
    de_verdad, valor = time.time, {}
    for i, h in enumerate(con_pase[:20]):
        with base.cambia(time, time=lambda: de_verdad() - 5000 + i):
            valor[f"pase_{h.id}"] = m._firmar_cookie({"tipo": "pase", "id": h.id, "p": m._marca_de_clave(base.fila(h.id)), "largo": True})
    ultimo = con_pase[20]
    for galletas, sale in ((valor, f"pase_{con_pase[0].id}"), (dict(valor, **{f"pase_{con_pase[9].id}": "nada.nada"}), f"pase_{con_pase[9].id}")):
        r = base.cliente(cookies=galletas).post(f"/api/verificar_pin/{ultimo.identificador}", json={"pin": PIN})
        dice(r, 200)
        assert _apagadas(r) == {sale} and set(_galletas(r)) == {sale, f"pase_{ultimo.id}"}


def prueba_43_reconocer():
    """43. El primer celular de un memorial de antes: con una clave que no se adivine, y uno solo."""
    def pide_ser(h, pin, c=None):
        limpia_frenos()
        return (c or base.cliente()).post(f"/api/familia/reconocer/{h.identificador}", json={"pin": pin})

    for corta in ("4821", "0000", "12345", "123456", "111111"):
        h = _con_huella(familia=False, clave=corta)
        r = base.cliente().post(f"/api/verificar_pin/{h.identificador}", json={"pin": corta})
        assert dice(r, 200) == {"success": True, "puede_reconocer": False}, corta
        dice(pide_ser(h, corta), 409, "Escríbenos y te damos el enlace.")
        dice(pide_ser(h, "otra cosa"), 401, "Esa clave no es.")
        assert not base.fila(h.id).llave_hash

    h = _con_huella(familia=False, clave=CLAVE)
    c = base.cliente()
    assert dice(c.post(f"/api/verificar_pin/{h.identificador}", json={"pin": CLAVE}), 200)["puede_reconocer"] is True
    r = pide_ser(h, CLAVE, c)
    assert dice(r, 200) == {"reconocido": True}
    llave = _galletas(r)[f"familia_{h.id}"][0]
    assert base.fila(h.id).llave_hash == creacion.huella_llave(llave)
    # Queda con lo del dueño del aparato: ver su enlace. Ocultarlo, no.
    assert dice(c.get(f"/api/homenajes/{h.identificador}/enlace"), 200)["enlace"].endswith(f"/familia#{llave}")
    dice(c.post(f"/api/homenajes/{h.identificador}/guardar"), 409, "Para ocultar este homenaje, escríbenos.")
    segundo = base.cliente()
    assert dice(segundo.post(f"/api/verificar_pin/{h.identificador}", json={"pin": CLAVE}), 200)["puede_reconocer"] is False
    r = pide_ser(h, CLAVE, segundo)
    dice(r, 409, YA_HAY)
    assert _galletas(r) == {} and base.fila(h.id).llave_hash == creacion.huella_llave(llave)
    # El pase solo no basta: hay que saberse la clave en ese momento.
    otro = _con_huella(familia=False, clave=CLAVE)
    dice(pide_ser(otro, "", _entra_con_clave(otro, CLAVE, mio=True)), 401, "Esa clave no es.")
    dice(pide_ser(_con_huella(clave=CLAVE), CLAVE), 409, YA_HAY)          # en uno de familia
    # Seis malas y se cierra, como siempre con la clave.
    limpia_frenos()
    c = base.cliente()
    for _ in range(6):
        dice(c.post(f"/api/familia/reconocer/{otro.identificador}", json={"pin": "nada"}), 401)
    dice(c.post(f"/api/familia/reconocer/{otro.identificador}", json={"pin": CLAVE}), 429)
    assert not base.fila(otro.id).llave_hash

    for _ in range(10):
        h = _con_huella(familia=False, clave=CLAVE)
        limpia_frenos()
        salen = dos_a_la_vez(*[lambda: base.cliente().post(f"/api/familia/reconocer/{h.identificador}", json={"pin": CLAVE})] * 2)
        assert sorted(r.status_code for r in salen) == [200, 409], [r.text for r in salen]
        gano = next(r for r in salen if r.status_code == 200)
        assert base.fila(h.id).llave_hash == creacion.huella_llave(_galletas(gano)[f"familia_{h.id}"][0])


def prueba_45_salir():
    """45. Contesta igual con algo que existe y algo que no. Apaga lo de ese homenaje en este aparato y nada más."""
    h, otro = _con_huella("guardado"), _con_huella()
    salir = "/api/familia/salir"
    borrador = siembra(con_todo=False)
    vistas = [_igual(base.cliente().post(salir, json={"identificador": cual}))
              for cual in (h.identificador, borrador.identificador, otro.identificador, "no-existe-abcdef", "", "x" * 300, "../..", "ñandú")]
    assert vistas[0][0] == 200 and all(v == vistas[0] for v in vistas), vistas
    c = _entra_con_clave(h, mio=True)
    dice(c.post("/api/familia/entrar", json={"llave": h.llave}), 200)
    dice(c.post("/api/familia/entrar", json={"llave": otro.llave}), 200)
    assert dice(c.get(f"/api/homenajes/{h.identificador}"), 200)["permiso"] == "llave"
    r = c.post(salir, json={"identificador": h.identificador})
    assert dice(r, 200) == {"cerrado": True} and _apagadas(r) == {f"familia_{h.id}", f"pase_{h.id}"}
    dice(c.get(f"/api/homenajes/{h.identificador}"), 404, NO_ESTA)
    assert dice(c.get(f"/api/homenajes/{otro.identificador}"), 200)["permiso"] == "llave"
    # Solo se olvida aquí: el enlace sigue abriendo.
    dice(c.post("/api/familia/entrar", json={"llave": h.llave}), 200)
