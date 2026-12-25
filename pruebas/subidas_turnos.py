"""Pruebas 49 y 50: los turnos y el peso, algunas con un servidor de verdad en el 8852."""
import asyncio
import contextlib
import http.client
import json
import socket
import sys
import threading
import time

import subidas_base as s
from subidas_base import ENTRA, base, nube

PUERTO = 8852


@contextlib.contextmanager
def servidor():
    """El sitio en un puerto, dentro de este mismo proceso. Contesta el bucle en que corre."""
    import uvicorn
    app = s.montar().app
    sirve = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PUERTO, log_level="error"))
    bucle = []

    def correr():
        async def todo():
            bucle.append(asyncio.get_running_loop())
            await sirve.serve()
        asyncio.run(todo())
    hilo = threading.Thread(target=correr)
    hilo.start()
    try:
        while not sirve.started:
            assert hilo.is_alive(), f"no arrancó: ¿está ocupado el puerto {PUERTO}?"
            time.sleep(0.05)
        yield bucle[0]
    finally:
        sirve.should_exit = True
        hilo.join(20)


def _formulario(datos, campo="archivos", archivo="f.jpg"):
    cabeza = f'--xx\r\nContent-Disposition: form-data; name="{campo}"; filename="{archivo}"\r\nContent-Type: image/jpeg\r\n\r\n'
    return cabeza.encode() + datos + b"\r\n--xx--\r\n"


FORMULARIO = dict(ENTRA, **{"Content-Type": "multipart/form-data; boundary=xx"})


def _manda(ruta, cuerpo, espera=80):
    c = http.client.HTTPConnection("127.0.0.1", PUERTO, timeout=espera)
    empezo = time.time()
    c.request("POST", ruta, body=cuerpo, headers=FORMULARIO)
    r = c.getresponse()
    texto = r.read().decode()
    c.close()
    return r.status, texto, r.getheader("retry-after"), time.time() - empezo


def _pide(ruta):
    c = http.client.HTTPConnection("127.0.0.1", PUERTO, timeout=10)
    empezo = time.time()
    c.request("GET", ruta)
    r = c.getresponse()
    r.read()
    c.close()
    return r.status, time.time() - empezo


def prueba_49_veintiuna_con_el_turno_tomado():
    """Con los 45 segundos de verdad y por la red."""
    import subidas
    assert subidas.ESPERA == 45 and subidas.CABEN_ESPERANDO == 20
    s.montar()
    los_ids, la_foto, respuestas = [s.de_familia() for _ in range(21)], _formulario(s.foto()), {}
    with servidor() as bucle:
        async def tomar():
            await subidas.turno("memoria").acquire()

        async def soltar():
            subidas.turno("memoria").release()
        asyncio.run_coroutine_threadsafe(tomar(), bucle).result(5)

        def una(n):
            respuestas[n] = _manda(f"/subir_fotos/{los_ids[n].identificador}", la_foto)
        hilos = [threading.Thread(target=una, args=(n,)) for n in range(21)]
        for h in hilos[:20]:
            h.start()
        time.sleep(3)
        assert not respuestas, respuestas
        hilos[20].start()
        hilos[20].join(5)
        estado, texto, despues, tardo = respuestas[20]
        assert estado == 503 and despues == "5" and tardo < 1, respuestas[20]
        assert json.loads(texto)["detail"] == "Hay muchas fotos llegando. Inténtalo en un momento."
        salud, paginas = [], []
        for _ in range(20):
            estado, t = _pide("/salud")
            assert estado == 200
            salud.append(t)
            time.sleep(0.05)
        _pide(f"/perfil/{los_ids[0].identificador}")       # la primera vez arma la plantilla
        _pide(f"/perfil/{los_ids[0].identificador}")        # la primera vez arma la plantilla
        for _ in range(10):         # y una página que sí usa la base: las que esperan no la tienen tomada
            estado, t = _pide(f"/perfil/{los_ids[0].identificador}")
            assert estado == 200, estado
            paginas.append(t)
        for h in hilos[:20]:
            h.join(60)
        for n in range(20):
            estado, texto, despues, tardo = respuestas[n]
            assert estado == 503 and despues == "5" and 44.5 < tardo < 48, (n, respuestas[n])
        asyncio.run_coroutine_threadsafe(soltar(), bucle).result(5)
        estado, texto, _, _ = _manda(f"/subir_fotos/{los_ids[0].identificador}", la_foto)
        assert estado == 200, texto
        assert max(salud) < 0.2, salud
        async def quedo():
            cola = subidas._cola()
            return dict(cola["usan"]), sorted(cola["turnos"]), cola["esperan"]
        assert asyncio.run_coroutine_threadsafe(quedo(), bucle).result(5) == ({}, ["memoria", "nube"], 0)
    assert s.cupos()["crear"] == 1
    return (f"la 21 en {respuestas[20][3]:.2f} s; las otras entre {min(respuestas[n][3] for n in range(20)):.1f} y "
            f"{max(respuestas[n][3] for n in range(20)):.1f} s; /salud a lo más {max(salud) * 1000:.0f} ms; el homenaje {max(paginas) * 1000:.0f} ms")


def prueba_49_salud_mientras_se_achican():
    """Doce fotos de 12 MP a la vez, por la red: entran todas y el sitio sigue contestando.

    Lo que frena a /salud aquí no son las fotos sino leer los formularios, que FastAPI hace en
    el mismo hilo de todo lo demás, y ya era así. El tope es ancho: depende de qué más hace el equipo."""
    s.montar()
    los_ids = [s.de_familia() for _ in range(12)]
    fotos = [_formulario(s.foto(4000, 3000, semilla=n)) for n in range(12)]
    respuestas, salud = [None] * 12, []
    with servidor():
        def una(n):
            respuestas[n] = _manda(f"/subir_fotos/{los_ids[n].identificador}", fotos[n])
        hilos = [threading.Thread(target=una, args=(n,)) for n in range(12)]
        for h in hilos:
            h.start()
        while any(h.is_alive() for h in hilos):
            salud.append(_pide("/salud")[1])
            time.sleep(0.02)
    assert [r[0] for r in respuestas] == [200] * 12, respuestas
    assert max(salud) < 3, sorted(salud)[-5:]
    return f"/salud: {len(salud)} pedidos, el del medio {sorted(salud)[len(salud) // 2] * 1000:.0f} ms, el más lento {max(salud) * 1000:.0f} ms; la última foto en {max(r[3] for r in respuestas):.1f} s"


def prueba_49_misma_carpeta():
    """Cuatro envíos a la misma galería: van de a uno, y ninguno se pierde."""
    import subidas
    ids, van = s.de_familia(), [0, 0]
    de_verdad = subidas.guardar_foto

    async def mirar(*a, **k):
        van[0] += 1
        van[1] = max(van)
        try:
            return await de_verdad(*a, **k)
        finally:
            van[0] -= 1

    async def hacer(c):
        return await asyncio.gather(*[c.post(f"/subir_fotos/{ids.identificador}", headers=ENTRA,
                                             files=[("archivos", ("f.jpg", s.foto(semilla=n), "image/jpeg"))]) for n in range(4)])
    with base.cambia(subidas, guardar_foto=mirar):
        rs = s.a_la_vez(hacer)
    assert [r.status_code for r in rs] == [200] * 4 and van == [0, 1] and len(s.galeria(ids.id)) == 4, van


def prueba_49_tres_en_la_nube():
    """La memoria se suelta al mandar la foto: con la nube lenta caben tres a la vez, no una ni diez."""
    lock, van = threading.Lock(), [0, 0]

    def lenta(*a):
        with lock:
            van[0] += 1
            van[1] = max(van)
        time.sleep(0.4)
        with lock:
            van[0] -= 1
    s.montar()
    los_ids, s.al_subir[0] = [s.de_familia() for _ in range(9)], lenta

    async def hacer(c):
        return await asyncio.gather(*[c.post(f"/subir_fotos/{i.identificador}", headers=ENTRA,
                                             files=[("archivos", ("f.jpg", s.foto(), "image/jpeg"))]) for i in los_ids])
    rs = s.a_la_vez(hacer)
    assert [r.status_code for r in rs] == [200] * 9 and van == [0, 3], van


def prueba_49_se_cansa_y_se_libera():
    """El que se cansó de esperar no deja el turno tomado, ni en la carpeta ni en la memoria."""
    import subidas
    ids = s.de_familia()

    async def hacer(c):
        archivo = lambda n: [("archivos", ("f.jpg", s.foto(semilla=n), "image/jpeg"))]
        async with subidas.en_carpeta(f"memoriales/h{ids.id}/galeria"):
            uno = await c.post(f"/subir_fotos/{ids.identificador}", headers=ENTRA, files=archivo(1))
        await subidas.turno("memoria").acquire()
        dos = await c.post(f"/subir_fotos/{ids.identificador}", headers=ENTRA, files=archivo(2))
        subidas.turno("memoria").release()
        tres = await c.post(f"/subir_fotos/{ids.identificador}", headers=ENTRA, files=archivo(3))
        assert not subidas._cola()["usan"] and not subidas.turno("memoria").locked() and not subidas._cola()["esperan"]
        return uno, dos, tres
    with base.cambia(subidas, ESPERA=0.4):
        uno, dos, tres = s.a_la_vez(hacer)
    assert (uno.status_code, dos.status_code, tres.status_code) == (503, 503, 200), (uno.text, dos.text, tres.text)
    assert uno.headers["retry-after"] == dos.headers["retry-after"] == "5" and len(s.galeria(ids.id)) == 1


# ==========================================
# 50: EL PESO
# ==========================================
class _EnDisco:
    """Cuenta lo que starlette alcanza a escribir de cada archivo que recibe."""

    def __enter__(self):
        import starlette.formparsers as f
        self.modulo, self.antes, self.escrito, yo = f, f.SpooledTemporaryFile, 0, self

        class Cuenta(self.antes):
            def write(self, datos):
                yo.escrito += len(datos)
                return super().write(datos)
        f.SpooledTemporaryFile = Cuenta
        return self

    def __exit__(self, *a):
        self.modulo.SpooledTemporaryFile = self.antes


def _por_socket(ruta, peso, con_largo):
    """Manda `peso` bytes de a poco y se detiene cuando el servidor contesta. (estado, respuesta, mandados)"""
    cabeza = _formulario(b"", campo="archivo" if "fotos" not in ruta and "portada" not in ruta else "archivos").split(b"\r\n--xx--")[0]
    final = b"\r\n--xx--\r\n"
    total = len(cabeza) + peso + len(final)
    pide = [f"POST {ruta} HTTP/1.1", "Host: localhost", "Content-Type: multipart/form-data; boundary=xx", f"x-family-pin: {s.CLAVE}"]
    pide.append(f"Content-Length: {total}" if con_largo else "Transfer-Encoding: chunked")
    trozo = lambda d: d if con_largo else f"{len(d):x}\r\n".encode() + d + b"\r\n"
    con = socket.create_connection(("127.0.0.1", PUERTO), timeout=30)
    mandados, relleno = 0, b"\xff\xd8" + bytes(65534)
    try:
        con.sendall(("\r\n".join(pide) + "\r\n\r\n").encode() + trozo(cabeza))
        while mandados < peso:
            con.setblocking(False)
            try:
                if con.recv(1, socket.MSG_PEEK):
                    break
            except BlockingIOError:
                pass
            finally:
                con.settimeout(30)
            parte = relleno[:min(65536, peso - mandados)]
            con.sendall(trozo(parte))
            mandados += len(parte)
        else:
            con.sendall(trozo(final) + (b"" if con_largo else b"0\r\n\r\n"))
    except (BrokenPipeError, ConnectionResetError):
        pass
    datos = b""
    try:
        while b"\r\n\r\n" not in datos or not datos.partition(b"\r\n\r\n")[2]:
            mas = con.recv(65536)
            if not mas:
                break
            datos += mas
    except ConnectionResetError:
        pass
    con.close()
    return int(datos.split(b" ")[1]) if datos else 0, datos, mandados


def prueba_50_mas_de_lo_que_cabe():
    import subidas
    MB = subidas.MB
    familia, antes, notas = s.de_familia(plan="premium"), s.de_antes(), []
    assert (subidas.MB_FOTO, subidas.MB_PORTADAS, subidas.MB_AUDIO, subidas.MB_FOTOS_ANTES) == (20 * MB, 45 * MB, 32 * MB, 300 * MB)
    casos = (("/subir_fotos/", familia, 20), ("/cambiar_foto_perfil/", familia, 20), ("/api/familiar/foto/", familia, 20),
             ("/cambiar_foto_portada/", familia, 45), ("/subir_audio_voz/", familia, 32), ("/subir_fotos/", antes, 300),
             ("/api/verificar_pin/", familia, 0.25))
    with servidor():
        for ruta, ids, tope in casos:
            for con_largo in (True, False):
                with _EnDisco() as disco:
                    estado, respuesta, mandados = _por_socket(ruta + ids.identificador, int((tope + 3) * MB), con_largo)
                    time.sleep(0.2)
                assert estado == 413 and b'{"detail":"Eso pesa demasiado."}' in respuesta, (ruta, con_largo, estado, respuesta[:300])
                assert b"connection: close" in respuesta.lower(), respuesta[:300]
                assert disco.escrito == 0 if con_largo else disco.escrito <= tope * MB, (ruta, con_largo, disco.escrito)
                notas.append(f"{ruta} {tope} MB {'con' if con_largo else 'sin'} largo: recibió {mandados / MB:.1f}, escribió {disco.escrito / MB:.1f}")
        assert not nube.archivos and _pide("/salud")[0] == 200
        # Justo por debajo, la revisan la guardia y la ruta como siempre.
        estado, respuesta, _ = _por_socket("/subir_fotos/" + familia.identificador, int(19.9 * MB), False)
        assert estado == 415, respuesta[:300]
        estado, respuesta, _ = _por_socket("/subir_fotos/" + antes.identificador, 60 * MB, True)
        assert estado == 415, respuesta[:300]
    return "\n         " + "\n         ".join(notas)


def _temporales():
    """Megas de archivos temporales que este proceso tiene abiertos: no se ven en ninguna carpeta."""
    import os
    suma = 0
    for n in os.listdir("/dev/fd"):
        try:
            mira = os.fstat(int(n))
        except OSError:
            continue
        suma += mira.st_size if not mira.st_nlink else 0
    return suma / 1024 / 1024


def prueba_50_no_queda_ocupando_el_disco():
    """Ni lo que se cortó por pesado, ni lo que se cortó por mala señal a mitad de camino."""
    ids, MB = s.de_familia(), 1024 * 1024
    with servidor():
        for _ in range(3):
            estado, _, _ = _por_socket("/subir_fotos/" + ids.identificador, 24 * MB, False)
            time.sleep(0.3)
            assert estado == 413 and _temporales() < 1, _temporales()
        for _ in range(3):
            con = socket.create_connection(("127.0.0.1", PUERTO))
            con.sendall((f"POST /subir_fotos/{ids.identificador} HTTP/1.1\r\nHost: x\r\nx-family-pin: {s.CLAVE}\r\nContent-Type: "
                         f"multipart/form-data; boundary=xx\r\nContent-Length: {15 * MB}\r\n\r\n").encode()
                        + _formulario(b"").split(b"\r\n--xx--")[0] + bytes(8 * MB))
            limite = time.time() + 20
            while _temporales() < 7 and time.time() < limite:
                time.sleep(0.05)
            assert _temporales() > 7
            con.close()
            while _temporales() > 1 and time.time() < limite:
                time.sleep(0.05)
            assert _temporales() < 1, _temporales()
        estado, _ = _pide("/salud")
        assert estado == 200


def prueba_50_lo_que_no_se_toca():
    """GET no se mira, un POST pequeño pasa igual, y un homenaje que no existe no recibe 300 MB."""
    c = s.cliente()
    assert c.get("/salud").status_code == 200
    with servidor():
        estado, _, _ = _por_socket("/subir_fotos/no-existe", 21 * 1024 * 1024, True)
        assert estado == 413
        estado, respuesta, _ = _por_socket("/subir_fotos/no-existe", 1024, True)
        assert estado == 404 and "No encontramos este homenaje.".encode() in respuesta, respuesta


if __name__ == "__main__":
    sys.exit(s.corre(sys.modules[__name__]))
