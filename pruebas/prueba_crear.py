"""Crear, llenar y publicar por las rutas del sitio (pruebas 11 a 21 de ESPEC_SERVIDOR.md)."""

import json
import os
import re
import socket
import threading
import time

import base
from base import nube, siembra
import peticiones as p
from peticiones import AUTORIZA, GENERAL, NO_ESTA, dice, el_de, empieza, limpia_frenos, publica

FINAL = "bcdfghjkmnpqrstvwxyz23456789"


def _llave():
    return os.urandom(16).hex()


def _cuantos(llave):
    import creacion
    import database
    with database.SessionLocal() as db:
        return db.query(database.PerfilDifunto).filter(database.PerfilDifunto.llave_hash == creacion.huella_llave(llave)).count()


def prueba_11_dos_veces_a_la_vez():
    """11. Dos toques con la misma llave, 60 rondas: un solo homenaje, un 201 y un 200."""
    clientes = [base.cliente(), base.cliente()]
    for ronda in range(60):
        limpia_frenos()
        llave = _llave()
        a, b = p.dos_a_la_vez(*[lambda c=c: empieza(c, llave) for c in clientes])
        assert sorted((a.status_code, b.status_code)) == [200, 201], (ronda, a.text, b.text)
        assert a.json() == b.json() and _cuantos(llave) == 1, (ronda, a.text, b.text)
        assert a.json()["estado"] == "borrador" and a.json()["nombre"] == "Rosalba Díaz"


def prueba_12_como_nace():
    """12. Nace con los valores de la tabla 1.5, sin foto ajena y sin clave que lo abra."""
    m, c, llave = base.sitio(), base.cliente(), _llave()
    import creacion
    limpia_frenos()
    r = empieza(c, llave, "  Ana   María ", "Ñungo Díaz")
    cual = dice(r, 201)["identificador"]
    assert re.fullmatch(f"ana-maria-nungo-diaz-[{FINAL}]{{6}}", cual), cual
    f = el_de(cual)
    vacias = ("pin_familia", "foto_perfil", "foto_portada", "audio_voz", "fechas", "biografia", "en_memoria_de",
              "cancion_favorita", "paso", "contacto_nombre", "contacto_telefono", "contacto_email", "identificador_anterior")
    assert [n for n in vacias if (getattr(f, n) or "") != ""] == []
    assert (f.nombre, f.nombre_corto, f.estado, f.creado_por) == ("Ana María Ñungo Díaz", "Ana María", "borrador", "familia")
    assert (f.pin_hash, f.pin_debil, f.estado_pago, f.plan) == ("sin-clave", 0, "pendiente", ""), "el plan se escoge después"
    assert f.llave_hash == creacion.huella_llave(llave) and re.fullmatch("[23456789cdfhjkmprtvwxy]{6}", f.codigo_qr)
    assert f.fecha_creacion == f.ultima_edicion and abs((base.datetime.datetime.utcnow() - f.ultima_edicion).total_seconds()) < 60
    assert not (f.visitas or 0) and not (f.velas or 0) and f.publicado_en is None and f.se_borra_en is None

    m.migrar_pines_a_huella()
    assert el_de(cual).pin_hash == "sin-clave"
    otro = base.cliente()
    for clave in ("0000", "sin-clave", ""):
        for pide in (lambda: otro.post(f"/api/verificar_pin/{cual}", json={"pin": clave}),
                     lambda: otro.get(f"/api/homenajes/{cual}", headers={"X-Family-Pin": clave}),
                     lambda: otro.patch(f"/api/homenajes/{cual}", json={"fechas": "1948"}, headers={"X-Family-Pin": clave})):
            dice(pide(), 404, NO_ESTA)
    assert m.verificar_pin_familiar("0000", f) is False and m.verificar_pin_familiar("sin-clave", f) is False
    # Sin letras que sirvan para la dirección, empieza por «homenaje».
    assert re.fullmatch(f"homenaje-[{FINAL}]{{6}}", dice(empieza(base.cliente(), None, "李小龙", ""), 201)["identificador"])


def prueba_13_con_los_topes_llenos():
    """13. Repetir por mala señal nunca cierra la puerta: el que ya existe abre aunque no se estén recibiendo más."""
    m, c, llave = base.sitio(), base.cliente(), _llave()
    limpia_frenos()
    antes = dice(empieza(c, llave), 201)
    hora = ("Desde esta conexión se han empezado muchos homenajes. Lo que escribiste queda en este aparato. "
            "Inténtalo en una hora.")
    dia = "Hoy no podemos empezar más homenajes. Lo que escribiste queda en este aparato: mañana sigues donde ibas."
    for topes, codigo, texto in ((dict(CREAR_ABIERTO=False), 503, "En este momento no estamos recibiendo homenajes nuevos."),
                                 (dict(TOPE_CREAR_HORA=0), 429, hora), (dict(TOPE_CREAR_DIA=0), 503, dia),
                                 (dict(CREAR_ABIERTO=False, TOPE_CREAR_HORA=0, TOPE_CREAR_DIA=0), 503,
                                  "En este momento no estamos recibiendo homenajes nuevos.")):
        with base.cambia(m, **topes):
            r = empieza(c, llave)
            assert dice(r, 200) == antes and f"familia_{el_de(antes['identificador']).id}=" in r.headers["set-cookie"]
            otra = _llave()
            r = empieza(base.cliente(), otra)
            dice(r, codigo, texto)
            assert "retry-after" not in r.headers and "set-cookie" not in r.headers and _cuantos(otra) == 0
    # La variable se lee al arrancar.
    hecho = base.en_otro_proceso("import peticiones as p\nr = p.empieza(base.cliente())\nprint(r.status_code)", CREAR_ABIERTO="no")
    assert hecho.stdout.strip().endswith("503"), hecho.stdout + hecho.stderr[-800:]


def prueba_13_los_topes_de_verdad():
    """13. Cada tope cuenta lo que nació: ni lo que falló ni lo repetido gastan lugar."""
    m, c = base.sitio(), base.cliente()
    limpia_frenos()
    with base.cambia(m, TOPE_CREAR_HORA=2):
        for _ in range(4):
            dice(empieza(c, nombres="  ", apellidos="Díaz"), 400, "Escribe al menos un nombre para poder empezar.")
            dice(empieza(c, nombres="a" * 121, apellidos=""), 400, "Sobra 1 letra.")
        llave = _llave()
        dice(empieza(c, llave), 201)
        for _ in range(4):
            dice(empieza(c, llave), 200)
        dice(empieza(c), 201)
        assert empieza(c).status_code == 429
        assert empieza(base.cliente(headers={"cf-connecting-ip": "10.1.2.3"})).status_code == 201
    for cuerpo in ({"llave": "corta"}, {"llave": _llave().upper()}, {"llave": _llave(), "web": "http://algo"},
                   {"llave": _llave(), "estado": "publicado"}, {"llave": 5}):
        dice(c.post("/api/homenajes", json=dict({"nombres": "Ana", "apellidos": "", "web": ""}, **cuerpo)), 400, GENERAL)


def prueba_14_sin_la_galleta():
    """14. Sin la galleta no está; con el enlace privado vuelve a abrir."""
    c, llave = base.cliente(), _llave()
    limpia_frenos()
    cual = dice(empieza(c, llave), 201)["identificador"]
    assert dice(c.get(f"/api/homenajes/{cual}"), 200)["permiso"] == "llave"
    c.cookies.clear()
    dice(c.get(f"/api/homenajes/{cual}"), 404, NO_ESTA)
    r = dice(c.post("/api/familia/entrar", json={"llave": llave}), 200)
    assert r == {"identificador": cual, "nombre": "Rosalba Díaz", "estado": "borrador", "url": f"/crear?h={cual}#paso-nacio"}, r
    assert dice(c.get(f"/api/homenajes/{cual}"), 200)["permiso"] == "llave"
    dice(c.patch(f"/api/homenajes/{cual}", json={"paso": "historia"}), 200)
    assert dice(c.post("/api/familia/entrar", json={"llave": llave}), 200)["url"].endswith("#paso-historia")


def prueba_15_los_limites():
    """15. Cada campo en su límite pasa; con una letra de más dice cuántas sobran, y no guarda nada."""
    c = base.cliente()
    limpia_frenos()
    cual = dice(empieza(c), 201)["identificador"]
    ruta, m = f"/api/homenajes/{cual}", base.sitio()
    caben = {"nombres": 114, "fechas": 60, "biografia": 8000, "en_memoria_de": 120, "cancion_favorita": 200,
             "contacto_nombre": 120, "contacto_telefono": 30}           # 114 y « Díaz» son 119: ver abajo
    for campo, n in caben.items():
        m._rate_store.clear()
        n += campo == "nombres"                                          # 115 + espacio + 4 = 120
        justo = "ñ" * n
        assert dice(c.patch(ruta, json={campo: justo}), 200) == {"guardado": True}
        guardado = getattr(el_de(cual), {"nombres": "nombre_corto"}.get(campo, campo))
        assert guardado == justo, campo
        dice(c.patch(ruta, json={campo: justo + "x"}), 400, "Sobra 1 letra.")
        dice(c.patch(ruta, json={campo: justo + "x" * 37, "paso": "frase"}), 400, "Sobran 37 letras.")
        assert getattr(el_de(cual), {"nombres": "nombre_corto"}.get(campo, campo)) == justo and el_de(cual).paso == ""
    m._rate_store.clear()
    for raro in ({"esposa": "Ana"}, {"estado": "publicado"}, {"identificador": "otro"}, {"paso": "ninguno"}, {"estado_pago": "pagado"},
                 {"plan": "gratis"}, {"fechas": 1948}, {"fechas": None}):
        dice(c.patch(ruta, json=dict({"biografia": "No se debe guardar"}, **raro)), 400, GENERAL)
    dice(c.patch(ruta, json={"nombres": " ​ "}), 400, "Escribe al menos un nombre.")
    assert el_de(cual).biografia == "ñ" * 8000
    # Vacío borra, lo que no llega no se toca, y los párrafos se conservan.
    dice(c.patch(ruta, json={"nombres": "Rosalba", "fechas": "", "biografia": "  Uno.\r\n\r\nDos.  "}), 200)
    f = el_de(cual)
    assert (f.nombre, f.fechas, f.biografia, f.en_memoria_de) == ("Rosalba Díaz", "", "Uno.\n\nDos.", "ñ" * 120), f.biografia
    for paso in m.PASOS:
        dice(c.patch(ruta, json={"paso": paso}), 200)
        assert el_de(cual).paso == paso
    # Y el tope de 40 por minuto dice cuánto esperar.
    m._rate_store.clear()
    codigos = [c.patch(ruta, json={"paso": "foto"}) for _ in range(41)]
    assert [r.status_code for r in codigos] == [200] * 40 + [429]
    dice(codigos[-1], 429, "Vamos muy rápido. Espera un momento.")
    assert 1 <= int(codigos[-1].headers["retry-after"]) <= 60


def prueba_16_un_nombre_con_codigo():
    """16. Un nombre con etiquetas sale escrito y no corre en ninguna página."""
    malo = "Ana </script><script>alert(1)</script>"
    m, c = base.sitio(), base.cliente()
    limpia_frenos()
    cual = dice(empieza(c, nombres=malo, apellidos=""), 201)["identificador"]
    dice(c.patch(f"/api/homenajes/{cual}", json={"biografia": malo, "en_memoria_de": malo, "cancion_favorita": malo, "fechas": malo[:60]}), 200)
    dice(c.post(f"/dejar_mensaje/{cual}", json={"autor": malo, "texto": malo}), 200)
    dice(c.post(f"/agregar_momento/{cual}", json={"titulo": malo, "anio": "1970", "descripcion": malo}), 200)
    dice(c.post(f"/api/familiar/{cual}", json={"nombre": malo, "relacion": "Hija", "nota": malo}), 200)
    hay = {getattr(r, "path", "") for r in m.app.routes}
    paginas = ["/", f"/perfil/{cual}"] + [d for r, d in (("/familia", "/familia"), ("/crear", f"/crear?h={cual}")) if r in hay]
    for cuando in ("borrador", "publicado"):
        for pagina in paginas:
            r = c.get(pagina)
            texto = dice(r, 200)
            assert not re.search(r"</script>\s*<script>\s*alert", texto, re.I) and "<script>alert(1)" not in texto, (cuando, pagina)
            if "legados" in r.context:
                assert "alert(1)" in r.context["legados"]["misHomenajes"][0]["nombre"], (cuando, pagina)
            if "legados" not in r.context or "LEGADOS = {" in texto:
                assert "alert(1)" in texto, (cuando, pagina)       # sale escrito, no se perdió
        if cuando == "borrador":
            nuevo = dice(publica(c, cual), 200)["identificador"]
            paginas = [x.replace(cual, nuevo) for x in paginas]
            cual = nuevo


def prueba_17_la_clave():
    """17. En otro aparato abre escrita de cualquier forma, y las cinco clases de error contestan su texto."""
    from starlette.requests import Request
    m, c = base.sitio(), base.cliente()
    limpia_frenos()
    cual = dice(empieza(c), 201)["identificador"]
    ruta = f"/api/homenajes/{cual}/clave"
    dice(c.patch(f"/api/homenajes/{cual}", json={"fechas": "12 de marzo de 1948 - 3 de junio de 2023"}), 200)
    faltan = "A la clave le faltan letras o números. Necesita 6 o más."
    for clave, texto in ((" a1 b2 c", faltan), ("clavel\U0001F339", faltan),
                         ("a1" * 11, "La clave quedó muy larga. Caben hasta 20 letras o números."),
                         ("Contraseña", "Esa clave es de las primeras que alguien probaría. Escoge otra, por favor."),
                         ("Rosalba 1948", "Eso se puede leer en el homenaje y alguien lo adivinaría. Escoge otra, por favor."),
                         ("12 marzo 1948", "Eso se puede leer en el homenaje y alguien lo adivinaría. Escoge otra, por favor.")):
        dice(c.put(ruta, json={"clave": clave}), 400, texto)
        assert el_de(cual).pin_hash == "sin-clave", clave
    cual = dice(publica(c, cual), 200)["identificador"]
    f = el_de(cual)
    assert f.pin_familia == "" and f.pin_debil == 0 and "clavel" not in f.pin_hash
    for clave in ("clavel1948", "CLAVEL 1948", "clável1948", "Clavel 1948"):
        limpia_frenos()
        otro = base.cliente()
        assert dice(otro.post(f"/api/verificar_pin/{cual}", json={"pin": clave}), 200)["success"] is True
        dice(otro.patch(f"/api/homenajes/{cual}", json={"cancion_favorita": clave}), 200)       # con el pase
        # Como la manda un navegador: TestClient reescribe las tildes de los encabezados.
        pedido = Request({"type": "http", "headers": [(b"x-family-pin", clave.encode("latin-1"))], "client": ("10.0.0.9", 1)})
        assert m._calcular_permiso(pedido, el_de(cual)) == "pin", clave
        assert el_de(cual).cancion_favorita == clave
    dice(base.cliente().post(f"/api/verificar_pin/{cual}", json={"pin": "clavel1949"}), 401, "PIN incorrecto")


def prueba_18_publicar():
    """18. Dice lo que falta en su orden, publica una sola vez y conserva los 6 últimos de la dirección."""
    c = base.cliente()
    limpia_frenos()
    cual = dice(empieza(c), 201)["identificador"]
    dice(c.patch(f"/api/homenajes/{cual}", json={"nombres": "Rosa Alba", "apellidos": "Díaz Peña"}), 200)
    codigo = el_de(cual).codigo_qr

    def va(**cambios):
        return c.post(f"/api/homenajes/{cual}/publicar", json=dict(AUTORIZA, **cambios))
    with base.anota_avisos() as avisos:
        dice(va(contacto_nombre="", autorizo=False), 400, "Falta el nombre de la persona responsable.")
        dice(va(contacto_telefono="", autorizo=False), 400, "Falta el teléfono de la persona responsable.")
        dice(va(contacto_telefono="12345"), 400, "Revisa el teléfono de la persona responsable.")
        dice(va(autorizo=False), 400, "Falta marcar la frase de arriba.")
        dice(va(version="99"), 400, GENERAL)
        dice(va(), 400, "Falta la clave de la familia.")
        f = el_de(cual)
        assert f.estado == "borrador" and f.publicado_en is None and f.autorizacion_en is None and avisos == []
        dice(c.put(f"/api/homenajes/{cual}/clave", json={"clave": "Clavel 1948"}), 200)
        uno = dice(va(), 200)
        assert set(uno) == {"identificador", "url", "estado", "enlace_visitas", "direccion_qr", "plan", "pago"}
        assert uno["identificador"] == "rosa-alba-diaz-pena-" + cual[-6:] and uno["url"] == "/perfil/" + uno["identificador"]
        assert uno["estado"] == "publicado" and uno["enlace_visitas"].endswith(uno["url"])
        assert uno["direccion_qr"] == "" and uno["pago"]["estado"] == "pendiente", "el código se entrega con el pago"
        f = el_de(uno["identificador"])
        assert f.identificador_anterior == cual and f.codigo_qr == codigo and f.autorizacion_version == "1"
        assert f.autorizacion_por == "Marta Díaz, 300 123 4567" and f.autorizacion_en == f.publicado_en
        # Otra vez, por la dirección vieja y sin mandar nada bien: ya está, y es la misma.
        assert dice(va(contacto_nombre="", autorizo=False), 200) == uno
        assert el_de(uno["identificador"]).contacto_nombre == "Marta Díaz" and len(avisos) == 1, avisos
        assert codigo in avisos[0][1] and uno["identificador"] in avisos[0][1] and "300 123 4567" in avisos[0][1]
    # Corregir el nombre después no cambia la dirección: ese enlace ya puede estar en muchos chats.
    dice(c.patch(uno["url"].replace("/perfil/", "/api/homenajes/"), json={"nombres": "Rosalba"}), 200)
    assert el_de(uno["identificador"]).nombre == "Rosalba Díaz Peña"
    dice(base.cliente().get(uno["url"]), 200)


def prueba_18_dos_toques_a_la_vez():
    """18. Dos toques a la vez en Publicar: los dos contestan lo mismo y sale un solo aviso."""
    for ronda in range(10):
        limpia_frenos()
        c, llave = base.cliente(), _llave()
        cual = dice(empieza(c, llave), 201)["identificador"]
        dice(c.put(f"/api/homenajes/{cual}/clave", json={"clave": "Clavel 1948"}), 200)
        otro = base.cliente(cookies={n: v for n, v in c.cookies.items()})
        with base.anota_avisos() as avisos:
            a, b = p.dos_a_la_vez(*[lambda x=x: x.post(f"/api/homenajes/{cual}/publicar", json=AUTORIZA) for x in (c, otro)])
        assert dice(a, 200) == dice(b, 200) and len(avisos) == 1, (ronda, a.text, b.text, avisos)


def prueba_67_el_codigo_es_el_mismo_siempre():
    """67. Publicar, guardar, mostrar, cambiar la clave, pedir enlace nuevo, quitar, deshacer y cambiar de plan, por sus rutas."""
    limpia_frenos()
    c, llave = base.cliente(), _llave()
    cual = dice(empieza(c, llave), 201)["identificador"]
    fila = el_de(cual)
    codigo, hash_de_antes = fila.codigo_qr, fila.llave_hash
    assert re.fullmatch("[23456789cdfhjkmprtvwxy]{6}", codigo)
    dice(c.patch(f"/api/homenajes/{cual}", json={"fechas": "12 de marzo de 1948 - 3 de junio de 2023"}), 200)
    cual = dice(publica(c, cual), 200)["identificador"]
    estados = []
    for metodo, orden, cuerpo in (("POST", "guardar", {}), ("PUT", "clave", {"clave": "Girasol 2023"}), ("POST", "mostrar", {}), ("POST", "enlace", {}),
                                  ("POST", "quitar", {}), ("POST", "deshacer", {}), ("PATCH", "", {"plan": "premium", "nombres": "Rosa"})):
        limpia_frenos()
        r = c.request(metodo, f"/api/homenajes/{cual}/{orden}".rstrip("/"), json=cuerpo)
        dice(r, 200)
        fila = el_de(cual)
        assert fila.codigo_qr == codigo, (orden, fila.codigo_qr, codigo)
        estados.append(fila.estado)
    assert estados == ["guardado", "guardado", "publicado", "publicado", "guardado", "publicado", "publicado"], estados
    assert fila.llave_hash != hash_de_antes and fila.plan == "premium" and fila.nombre.startswith("Rosa ")      # sí cambió lo demás


def prueba_19_la_direccion_vieja():
    """19. Publicar mientras una foto va en camino: la foto y el cambio quedan, y la respuesta dice la dirección nueva."""
    c = base.cliente()
    limpia_frenos()
    nube.vaciar()
    cual = dice(empieza(c), 201)["identificador"]
    dice(c.patch(f"/api/homenajes/{cual}", json={"nombres": "Rosa"}), 200)
    dice(c.put(f"/api/homenajes/{cual}/clave", json={"clave": "Clavel 1948"}), 200)
    otro = base.cliente(cookies={n: v for n, v in c.cookies.items()})
    nube.lentitud = 1.0

    def publicar():
        limite = time.time() + 20
        while not nube.pedidos and time.time() < limite:       # la foto ya va hacia la nube
            time.sleep(0.01)
        return otro.post(f"/api/homenajes/{cual}/publicar", json=AUTORIZA)
    try:
        foto, listo = p.dos_a_la_vez(lambda: p.pide(c, "POST", "/subir_fotos/{identificador}", {"identificador": cual}), publicar)
    finally:
        nube.lentitud = 0
    nuevo = dice(listo, 200)["identificador"]
    assert nuevo == "rosa-diaz-" + cual[-6:] and len(dice(foto, 200)["fotos"]) == 1
    # Lo que sigue llegando a la vieja, como lo mandaría la página que no se ha enterado.
    for r in (c.patch(f"/api/homenajes/{cual}", json={"fechas": "1948 - 2023"}), c.get(f"/api/homenajes/{cual}"),
              p.pide(c, "POST", "/cambiar_foto_perfil/{identificador}", {"identificador": cual}),
              c.post(f"/agregar_momento/{cual}", json={"titulo": "Su casa", "anio": "1975", "descripcion": ""})):
        dice(r, 200)
        assert r.headers["x-homenaje"] == nuevo, r.headers
    f = el_de(nuevo)
    datos = dice(c.get(f"/api/homenajes/{nuevo}"), 200)
    assert f.fechas == "1948 - 2023" and f.foto_perfil and len(datos["galeria"]) == 1, datos
    assert all(f"/memoriales/h{f.id}/" in u for u in (f.foto_perfil, datos["galeria"][0]["url"]))
    assert "x-homenaje" not in c.get(f"/api/homenajes/{nuevo}").headers
    r = c.get(f"/perfil/{cual}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == f"/perfil/{nuevo}", r.headers
    extrano = base.cliente()
    for r in (extrano.get(f"/api/homenajes/{cual}"), extrano.patch(f"/api/homenajes/{cual}", json={"fechas": "x"})):
        dice(r, 404, NO_ESTA)
        assert "x-homenaje" not in r.headers
    r = extrano.get(f"/perfil/{cual}", follow_redirects=False)
    assert r.status_code == 404 and nuevo not in r.text and "x-homenaje" not in r.headers


# ==========================================
# CON MALA SEÑAL
# ==========================================
TARDA = float(os.environ.get("PRUEBA_TARDA", "0.4"))       # segundos antes de cada respuesta; la prueba 20 pide 2
POR_SEGUNDO = 50 * 1024


def _servidor():
    """El sitio de verdad en un puerto, contestando tarde. Contesta (puerto, cerrar)."""
    import asyncio
    import uvicorn
    app = base.sitio().app

    async def con_demora(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)

        async def enviar(mensaje):
            if mensaje["type"] == "http.response.start":
                await asyncio.sleep(TARDA)
            await send(mensaje)
        await app(scope, receive, enviar)
    enchufe = socket.socket()
    enchufe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    enchufe.bind(("127.0.0.1", int(os.environ.get("PRUEBA_PUERTO", "0"))))
    servidor = uvicorn.Server(uvicorn.Config(con_demora, log_level="error", lifespan="off"))
    hilo = threading.Thread(target=servidor.run, kwargs={"sockets": [enchufe]}, daemon=True)
    hilo.start()
    while not servidor.started:
        time.sleep(0.02)

    def cerrar():
        servidor.should_exit = True
        hilo.join(10)
        enchufe.close()
    return enchufe.getsockname()[1], cerrar


class Celular:
    """Un navegador con mala señal: 50 KB por segundo, y cada petición se le corta antes de llegarle bien."""

    def __init__(self, puerto):
        self.puerto, self.galletas, self.hechas = puerto, {}, 0

    def _manda(self, metodo, ruta, tipo, cuerpo, corte=None):
        """`corte`: "mitad" se cae mandando; "respuesta" llega todo y se cae esperando."""
        cabeza = (f"{metodo} {ruta} HTTP/1.1\r\nHost: localhost:{self.puerto}\r\nConnection: close\r\nContent-Type: {tipo}\r\n"
                  f"Content-Length: {len(cuerpo)}\r\nCookie: {'; '.join(f'{k}={v}' for k, v in self.galletas.items())}\r\n\r\n").encode()
        todo = cabeza + cuerpo
        if corte == "mitad":
            todo = todo[:len(cabeza) + len(cuerpo) // 2]
        with socket.create_connection(("127.0.0.1", self.puerto), timeout=60) as s:
            for i in range(0, len(todo), 5120):
                s.sendall(todo[i:i + 5120])
                time.sleep(len(todo[i:i + 5120]) / POR_SEGUNDO)
            if corte:
                time.sleep(TARDA / 2 if corte == "respuesta" else 0)
                return None
            llego = b""
            while True:
                trozo = s.recv(65536)
                if not trozo:
                    break
                llego += trozo
        cabeza, _, texto = llego.partition(b"\r\n\r\n")
        renglones = cabeza.decode("latin-1").split("\r\n")
        for r in renglones[1:]:
            nombre, _, valor = r.partition(": ")
            if nombre.lower() == "set-cookie":
                k, _, v = valor.split(";")[0].partition("=")
                self.galletas[k] = v
        self.hechas += 1
        return int(renglones[0].split()[1]), json.loads(texto)

    def pide(self, metodo, ruta, cuerpo=None, archivo=None):
        """Se corta mandando, se corta esperando la respuesta, y a la tercera llega; después la repite otra vez."""
        if archivo is None:
            tipo, cuerpo = "application/json", json.dumps(cuerpo or {}).encode()
        else:
            campo, datos = archivo
            tipo = "multipart/form-data; boundary=corte"
            cuerpo = (f'--corte\r\nContent-Disposition: form-data; name="{campo}"; filename="f.jpg"\r\n'
                      "Content-Type: image/jpeg\r\n\r\n").encode() + datos + b"\r\n--corte--\r\n"
        self._manda(metodo, ruta, tipo, cuerpo, "mitad")
        self._manda(metodo, ruta, tipo, cuerpo, "respuesta")
        primera = self._manda(metodo, ruta, tipo, cuerpo)
        segunda = self._manda(metodo, ruta, tipo, cuerpo)
        assert primera[0] < 300 and segunda[0] < 300, (metodo, ruta, primera, segunda)
        assert {k: v for k, v in primera[1].items() if k != "pago"} == {k: v for k, v in segunda[1].items() if k != "pago"}
        return segunda


def _foto(semilla):
    import io
    from PIL import Image, ImageDraw
    salida, img = io.BytesIO(), Image.effect_noise((420, 320), 40 + semilla).convert("RGB")
    ImageDraw.Draw(img).rectangle((0, 0, 60 + semilla * 20, 60), fill=(200, 40 * semilla, 30))
    img.save(salida, format="JPEG", quality=80)
    return salida.getvalue()


def prueba_20_con_mala_senal():
    """20. Toda la creación con respuestas lentas, cortando y repitiendo cada petición: un homenaje, sin fotos repetidas."""
    import database
    limpia_frenos()
    nube.vaciar()
    with database.SessionLocal() as db:
        habia = db.query(database.PerfilDifunto).count()
    puerto, cerrar = _servidor()
    llave = _llave()
    # Va por http y sin localhost de por medio: el servidor le quita Secure solo a localhost.
    try:
        c = Celular(puerto)
        with base.anota_avisos() as avisos:
            codigo, r = c.pide("POST", "/api/homenajes", {"llave": llave, "nombres": "Rosalba", "apellidos": "Díaz", "web": ""})
            cual = r["identificador"]
            assert codigo == 200 and list(c.galletas), c.galletas
            c.pide("PATCH", f"/api/homenajes/{cual}", {"fechas": "1948 - 2023", "paso": "foto"})
            c.pide("POST", f"/cambiar_foto_perfil/{cual}", archivo=("archivo", _foto(1)))
            for i in (2, 3, 4):
                c.pide("POST", f"/subir_fotos/{cual}", archivo=("archivos", _foto(i)))
            c.pide("PATCH", f"/api/homenajes/{cual}", {"en_memoria_de": "Siempre con nosotros", "biografia": "Uno.\n\nDos.", "paso": "clave"})
            c.pide("PUT", f"/api/homenajes/{cual}/clave", {"clave": "Clavel 1948"})
            codigo, listo = c.pide("POST", f"/api/homenajes/{cual}/publicar", AUTORIZA)
    finally:
        cerrar()
    with database.SessionLocal() as db:
        assert db.query(database.PerfilDifunto).count() == habia + 1
    f, datos = el_de(listo["identificador"]), dice(base.cliente(cookies=c.galletas).get(f"/api/homenajes/{listo['identificador']}"), 200)
    assert f.estado == "publicado" and _cuantos(llave) == 1 and f.nombre == "Rosalba Díaz" and f.biografia == "Uno.\n\nDos."
    assert len(datos["galeria"]) == 3 and len({x["url"] for x in datos["galeria"]}) == 3, datos["galeria"]
    assert len(nube.archivos) == 4, nube.archivos       # tres de la galería y la principal: ningún sobrante
    assert len(avisos) == 1, avisos
    import creacion
    assert f.cupo_gastado and creacion.cuanto_va("foto") >= 3


def prueba_21_antes_de_publicar():
    """21. Lo que la familia prueba en su borrador no avisa a nadie, no suma visitas y no lo guarda ningún buscador."""
    import notificaciones
    from base import correos, whatsapps
    limpia_frenos()
    avisa = dict(contacto_nombre="Marta", contacto_telefono="3001234567", contacto_email="marta@ejemplo.co", contacto_confirmado=1)
    for estado in ("borrador", "publicado"):
        h = siembra(estado, **avisa)
        c = p.con_llave(h) if estado == "borrador" else base.cliente()
        correos.clear()
        whatsapps.clear()
        with base.anota_avisos() as avisos, base.cambia(notificaciones, correo_configurado=lambda: True, whatsapp_configurado=lambda: True):
            for _ in range(2):
                pagina = c.get(f"/perfil/{h.identificador}")
                dice(pagina, 200)
            dice(c.post(f"/dejar_mensaje/{h.identificador}", json={"autor": "Luis", "texto": "Aquí estamos"}), 200)
            dice(c.post(f"/api/velas_muro/{h.identificador}", json={"nombre": "Ana", "mensaje": "Una luz", "duracion_horas": 24}), 200)
            dice(c.post(f"/api/encender_vela/{h.identificador}"), 200)
            dice(c.post(f"/api/comentar_foto/{h.foto_id}", json={"texto": "Qué bonita"}), 200)
        assert pagina.headers["x-robots-tag"] == "noindex"
        if estado == "borrador":
            assert "no-store" in pagina.headers["cache-control"] and "no-store" in c.get(f"/api/homenajes/{h.identificador}").headers["cache-control"]
            assert not correos and not whatsapps and not avisos and not (base.fila(h.id).visitas or 0), (correos, whatsapps, avisos)
        else:
            assert correos or whatsapps, "La misma cuenta, publicada, sí avisa: si no, esta prueba no prueba nada"
            assert base.fila(h.id).visitas == 1       # dos veces el mismo celular es una sola visita
