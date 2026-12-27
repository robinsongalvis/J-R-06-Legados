"""La placa: quién saca qué, y que todo lleve la dirección buena (pruebas 66, 68 y 69 de ESPEC_SERVIDOR.md).

Ninguna prueba de aquí lleva «placa» en su nombre: así `corre.py placa` las corre todas.
"""

import datetime
import io
import re
import threading
import time
import zlib
from urllib.parse import quote

from PIL import Image

import base
from base import siembra
from peticiones import CON_CLAVE, GENERAL, NO_ESTA, PAPELES, SIN_PERMISO, dice, dos_a_la_vez, limpia_frenos
from prueba_anual import AL_PAGAR, TODAVIA_NO, _dias, _pagado
from prueba_guardia import _igual

PARA_TODOS = {"vista": "image/svg+xml", "imagen": "image/png", "hoja": "application/pdf"}
DEL_TALLER = {"placa": "application/pdf", "placa?tipo=pdf": "application/pdf", "placa?tipo=svg": "image/svg+xml",
              "placa?tipo=png": "image/png"}
FRASE = "Gracias por tu vida."
OCUPADO = "No pudimos prepararlo. Inténtalo en unos minutos."
A_LA_VISTA, SIN_CODIGO = ("debe", "pagado", "cortesia", "antes"), ("debe", "vencido", "oculto_debe")
SIN_PUBLICAR = ("borrador", "borrando")


def _todos():
    """Uno en cada estado que cambia lo que se entrega, todos con la misma clave."""
    ahora, dias, pago = datetime.datetime.utcnow(), datetime.timedelta, dict(estado_pago="pagado", pagado_hasta=_dias(100))
    return {
        "borrador": siembra("borrador", **CON_CLAVE), "borrando": siembra("borrando", llave_hash="", **pago, **CON_CLAVE),
        "debe": siembra("publicado", **CON_CLAVE), "pagado": siembra("publicado", **pago, **CON_CLAVE),
        "cortesia": siembra("publicado", estado_pago="cortesia", **CON_CLAVE), "en_pausa": _pagado("basico", -400, **CON_CLAVE),
        "vencido": siembra("publicado", publicado_en=ahora - dias(days=40), **CON_CLAVE),
        "oculto": siembra("guardado", **pago, **CON_CLAVE), "oculto_debe": siembra("guardado", **CON_CLAVE),
        "quitado": siembra("guardado", quitado_en=ahora, se_borra_en=ahora + dias(days=30), estado_previo="publicado", **pago, **CON_CLAVE),
        "retirado": siembra("retirado", estado_previo="publicado", **pago, **CON_CLAVE),
        # A los de antes el código se les pone la primera vez que se necesita.
        "antes": siembra("publicado", familia=False, **CON_CLAVE),
        "antes_retirado": siembra("retirado", familia=False, estado_previo="publicado", **CON_CLAVE),
    }


def _cada_uno(todos):
    for estado, h in todos.items():
        for papel, entra in PAPELES.items():
            if papel != "llave" or h.llave:
                yield estado, papel, h, entra(h)


def _toca(estado, papel, del_taller=False):
    """(código, texto) de cada casilla de la sección 12 de ESPEC_QR.md."""
    if estado in SIN_PUBLICAR or papel == "extrano" and (estado not in A_LA_VISTA or estado in SIN_CODIGO):
        return 404, NO_ESTA
    if estado in SIN_CODIGO and papel != "panel":
        return 403, AL_PAGAR if papel == "llave" else TODAVIA_NO
    return (403, None) if del_taller and papel == "extrano" else (200, None)


def prueba_69_quien_saca_que():
    """69. Cada archivo, como extraño, con la clave, con la llave y desde el panel, en cada estado."""
    m, todos, c = base.sitio(), _todos(), base.cliente()
    vistas, nadie = 0, {}
    for que in (*PARA_TODOS, *DEL_TALLER):
        limpia_frenos()
        nadie[que] = _igual(c.get(f"/api/qr/no-existe-zzzzzz/{que}"))
    # Aquí se mira quién pasa; lo que sale dibujado lo mira la prueba de abajo.
    with base.cambia(m.placa, archivo=lambda que, *a, **k: que.encode()):
        for estado, papel, h, c in _cada_uno(todos):
            for que, tipo in {**PARA_TODOS, **DEL_TALLER}.items():
                quien = estado, papel, que
                limpia_frenos()
                r = c.get(f"/api/qr/{h.identificador}/{que}")
                codigo, texto = _toca(estado, papel, que in DEL_TALLER)
                assert r.status_code == codigo, (quien, r.status_code, r.text[:200])
                vistas += 1
                if codigo == 200:
                    assert r.headers["content-type"].split(";")[0] == tipo, quien
                    assert r.headers["cache-control"] == ("private, no-cache" if estado in A_LA_VISTA else "private, no-store"), quien
                    continue
                assert texto is None or r.json() == {"detail": texto}, (quien, r.text)
                suyo = base.fila(h.id).codigo_qr
                assert "/q/" not in f"{r.text}{r.headers}" and (not suyo or suyo not in f"{r.text}{r.headers}"), quien
                if papel == "extrano" and codigo == 404:
                    assert _igual(r) == nadie[que], (quien, "se nota que existe")
    print(f"           {vistas} casillas")


def prueba_cada_archivo_se_abre():
    """Los siete archivos, en cada aspecto y en cada tamaño que tiene, son lo que dicen ser y llevan su nombre."""
    m, h = base.sitio(), siembra("publicado", estado_pago="cortesia", nombre="Rosalba Díaz Pérez")
    c, ruta, hechos = PAPELES["llave"](h), f"/api/qr/{h.identificador}/", 0
    empieza = {"image/svg+xml": b"<svg", "application/pdf": b"%PDF", "image/png": b"\x89PNG"}
    assert set(m.placa.ASPECTOS) == {"clara", "oscura", "grabar", "piso"}
    for aspecto, a in m.placa.ASPECTOS.items():
        limpia_frenos()
        for tamano in m.placa.TAMANOS:
            for que, tipo in {**PARA_TODOS, **DEL_TALLER}.items():
                r = c.get(f"{ruta}{que}{'&' if '?' in que else '?'}aspecto={aspecto}" + (f"&tamano={tamano}" if que != "imagen" else ""))
                quien = aspecto, tamano, que
                if tamano not in a.tamanos and que != "imagen":
                    dice(r, 400, GENERAL)           # la del piso solo existe en la grande: ni otro tamaño ni otro aspecto callado
                    continue
                assert r.status_code == 200 and r.content.startswith(empieza[tipo]), (quien, r.text[:200])
                nombre = re.fullmatch(r'inline; filename="placa-rosalba-diaz-perez-([a-z0-9-]+)\.(svg|png|pdf)"', r.headers["content-disposition"])
                assert nombre and tipo.endswith({"svg": "svg+xml"}.get(nombre[2], nombre[2])), (quien, r.headers["content-disposition"])
                medida = {"lapida": "9x12", "piso": "11x15"}[tamano]
                assert {"vista": True, "imagen": medida not in nombre[1]}.get(que, medida in nombre[1]), (quien, nombre[0])
                hechos += 1
    llano = m.placa.nombre_archivo("placa.pdf", "Łukasz Bjørn", "Đorđe Straße Kjærgård Œuvre", "oscura")
    assert llano == "placa-lukasz-bjorn-dorde-strasse-kjaergard-oeuvre-oscura-9x12-sola.pdf", llano
    # La hoja sale siempre en claro: pedirla en oscuro es la misma y no se vuelve a dibujar.
    assert c.get(ruta + "hoja?aspecto=oscura").headers["etag"] == c.get(ruta + "hoja").headers["etag"]
    print(f"           {hechos} archivos")


def prueba_la_pantalla():
    """La pantalla: qué ve una visita, qué ve la familia, qué se dice cuando está cerrado y la página corta sin pagar."""
    for estado, papel, h, c in _cada_uno(_todos()):
        limpia_frenos()
        r, quien = c.get(f"/generar_qr/{h.identificador}", headers={"Accept": "text/html"}), (estado, papel)
        suyo, a_la_vista = papel != "extrano", estado in A_LA_VISTA
        if estado in SIN_PUBLICAR or not (suyo or a_la_vista):
            assert r.status_code == 404 and h.identificador not in re.sub(r"generar_qr/\S+", "", r.text), quien
            continue
        assert r.status_code == 200, (quien, r.text[:200])
        if estado in SIN_CODIGO and papel != "panel":
            assert r.template.name == "codigo_pendiente.html" and r.headers["cache-control"].endswith("no-store"), quien
            # Con la llave el código sí va, pero solo como referencia del pago en el mensaje de WhatsApp.
            assert "/q/" not in r.text and (papel == "llave" or base.fila(h.id).codigo_qr not in r.text), quien
            continue
        assert r.template.name == "imprimir_qr.html" and r.headers["cache-control"] == ("private, no-cache" if a_la_vista else "private, no-store"), quien
        assert r.context["url_perfil"].endswith(f"/q/{base.fila(h.id).codigo_qr}"), quien
        assert ('data-hace="placa' in r.text) == ('id="frase"' in r.text) == suyo, quien
        assert ("solo lo abre la familia" in r.text) == (not a_la_vista), quien
        assert ("está en pausa" in r.text) == (estado in ("en_pausa", "vencido")) and "suspendid" not in r.text and "vencid" not in r.text, quien
        assert ("dejarle un mensaje: https" in r.text) == a_la_vista, quien
        # El iPhone que no sabe compartir abre otra pestaña con el archivo que ya tiene, nunca con la dirección del servidor.
        assert ("window.open(listo.pestana, '_blank')" in r.text) == ('data-hace="imagen"' in r.text) and "target: '_blank'" not in r.text, quien
        assert "qrserver" not in r.text and "unpkg" not in r.text and "http://" not in r.text.replace("http://www.w3.org", "")


def prueba_66_lo_que_abre_el_codigo():
    """66. /q/ lleva al homenaje si se puede ver, aunque falte el pago; si no, contesta igual que un código que nadie tiene."""
    todos, pagina = _todos(), {"headers": {"Accept": "text/html"}, "follow_redirects": False}
    m, nadie = base.sitio(), _igual(base.cliente().get("/q/zzzzz9", **pagina))
    for estado, papel, h, c in _cada_uno(todos):
        codigo = m.creacion.codigo_de(h.id)
        for ruta in (f"/q/{codigo}", f"/q/{codigo.upper()}", f"/Q/{codigo.upper()}"):
            limpia_frenos()
            r, quien = c.get(ruta, **pagina), (estado, papel, ruta)
            if estado not in SIN_PUBLICAR and (papel != "extrano" or estado in A_LA_VISTA):
                assert (r.status_code, r.headers["location"]) == (302, f"/perfil/{h.identificador}"), quien
                assert "no-store" in r.headers["cache-control"], quien
            else:
                assert r.status_code == 404, quien
                assert papel != "extrano" or _igual(r) == nadie, quien
    assert base.fila(todos["pagado"].id).visitas in (None, 0), "abrir el código no cuenta la visita: la cuenta el homenaje"


def prueba_la_frase():
    """La frase la pone la familia. Lo que no cabe, no se puede escribir o no existe se dice con palabras."""
    h = _pagado("basico", 100, **CON_CLAVE)
    visita, familia, ruta = PAPELES["extrano"](h), PAPELES["llave"](h), f"/api/qr/{h.identificador}/"
    dice(visita.get(ruta + "imagen?frase=" + quote(FRASE)), 403, SIN_PERMISO)
    con, sin = familia.get(ruta + "imagen?frase=" + quote(FRASE)), familia.get(ruta + "imagen")
    assert con.status_code == sin.status_code == 200 and con.content != sin.content
    assert visita.get(ruta + "imagen").content == sin.content
    dice(familia.get(ruta + "vista?frase=" + quote("Te queremos 🌹")), 422, "La placa no puede llevar este signo: 🌹 Bórralo para seguir.")
    for signo in ("\0", "\x1b", "\ue000"):       # nombrar uno que no se ve no le dice nada a nadie
        dice(familia.get(ruta + "vista?frase=" + quote(f"Te queremos{signo}")), 422, "La frase trae un signo que no se ve. Bórrala y escríbela de nuevo.")
    dice(familia.get(ruta + "vista?frase=" + "a" * 81), 422, "La frase no cabe en la placa. Hazla un poco más corta.")
    for mala in ("vista?aspecto=dorada", "vista?tamano=grande", "placa?tipo=exe", "hoja?aspecto=dorada", "imagen?aspecto=dorada",
                 "vista?aspecto=piso", "hoja?aspecto=piso", "placa?aspecto=piso"):
        dice(familia.get(ruta + mala), 400, GENERAL)
    assert FRASE not in str(base.vuelca()), "la frase no se guarda"


def prueba_un_nombre_que_no_se_puede():
    """Sin nombre, o con una letra que no está, la pantalla lo dice y no ofrece nada más."""
    for nombre, texto in (("", "todavía no tiene nombre"), ("Rosalba 李", "una letra que todavía no podemos poner")):
        h = siembra("publicado", nombre=nombre, nombre_corto="", estado_pago="cortesia")
        r = PAPELES["llave"](h).get(f"/generar_qr/{h.identificador}")
        assert r.status_code == 200 and texto in r.text and "Compartir la imagen" not in r.text, (nombre, r.text[-1500:])
        assert ("wa.me" in r.text) == bool(nombre)
        assert PAPELES["llave"](h).get(f"/api/qr/{h.identificador}/hoja").status_code == 422


def prueba_lo_ya_hecho_no_se_dibuja_otra_vez():
    """Lo repetido sale de la memoria, lo que el celular ya tiene no viaja, y un cambio del nombre estrena archivo."""
    m, h = base.sitio(), siembra("publicado", estado_pago="cortesia")
    c, ruta, veces, de_verdad = PAPELES["llave"](h), f"/api/qr/{h.identificador}/imagen", [], m.placa.archivo

    def cuenta(*a, **k):
        veces.append(a[0])
        return de_verdad(*a, **k)
    with base.cambia(m.placa, archivo=cuenta):
        uno, dos = c.get(ruta), c.get(ruta)
        assert uno.content == dos.content and len(veces) == 1
        tiene = c.get(ruta, headers={"If-None-Match": "W/" + uno.headers["etag"]})
        assert (tiene.status_code, tiene.content, len(veces)) == (304, b"", 1)
        import database
        with database.SessionLocal() as db:
            db.query(database.PerfilDifunto).filter_by(id=h.id).update({"nombre": "Rosalba Pinto"})
            db.commit()
        otro = c.get(ruta)
        assert len(veces) == 2 and otro.content != uno.content and "pinto" in otro.headers["content-disposition"]
        for n in range(30):
            limpia_frenos()
            assert c.get(f"/api/qr/{h.identificador}/vista?frase=numero {n}").status_code == 200
    assert len(m._placas_listas) <= m.MAX_PLACAS and sum(len(x[1]) for x in m._placas_listas.values()) <= m.MAX_PESO_PLACAS


def prueba_de_a_uno():
    """Dos archivos pesados no se dibujan a la vez, y el turno se devuelve aunque algo falle."""
    m, h = base.sitio(), siembra("publicado", estado_pago="cortesia")
    dentro, junto, de_verdad = [0], [], m.placa.archivo

    def mira(*a, **k):
        dentro[0] += 1
        junto.append(dentro[0])
        try:
            return de_verdad(*a, **k)
        finally:
            dentro[0] -= 1
    c = PAPELES["llave"](h)
    with base.cambia(m.placa, archivo=mira):
        a, b = dos_a_la_vez(lambda: c.get(f"/api/qr/{h.identificador}/hoja"), lambda: c.get(f"/api/qr/{h.identificador}/placa"))
    assert a.status_code == b.status_code == 200 and max(junto) == 1 and len(junto) == 2, junto
    c.get(f"/api/qr/{h.identificador}/hoja?frase=" + "a" * 81)
    assert m.cuadro._de_a_una.acquire(blocking=False), "el turno quedó tomado"
    m.cuadro._de_a_una.release()


def prueba_lo_mismo_a_la_vez_se_dibuja_una():
    """En un entierro muchos abren la misma imagen al tiempo: la dibuja el primero y los que esperaban salen con esa."""
    m, h, veces = base.sitio(), siembra("publicado", estado_pago="cortesia"), []

    def despacio(que, *a, **k):
        veces.append(que)
        time.sleep(.5)
        return b"la misma"
    pide = lambda: PAPELES["extrano"](h).get(f"/api/qr/{h.identificador}/imagen")
    limpia_frenos()
    with base.cambia(m.placa, archivo=despacio):
        a, b = dos_a_la_vez(pide, pide)
    m._placas_listas.clear()
    assert a.status_code == b.status_code == 200 and a.content == b.content == b"la misma" and len(veces) == 1, veces


def prueba_la_fila_tiene_tope():
    """Con la fila llena se contesta de una vez, sin quedarse esperando. La vista y lo ya hecho siguen saliendo."""
    m, h = base.sitio(), siembra("publicado", estado_pago="cortesia")
    c, ruta, tope = PAPELES["llave"](h), f"/api/qr/{h.identificador}/", m._fila_placas._initial_value
    assert 2 <= tope <= 10, "cada uno que espera ocupa un puesto de los cuarenta del sitio"
    limpia_frenos()
    assert c.get(ruta + "hoja").status_code == 200
    with base.cambia(m.cuadro, _de_a_una=_Tomado()):        # el que se cansa de esperar deja su puesto
        for _ in range(tope + 1):
            dice(c.get(ruta + "imagen"), 503, OCUPADO)
    assert all([m._fila_placas.acquire(blocking=False) for _ in range(tope)]), "quedó un puesto tomado"
    try:
        with base.cambia(m.cuadro, _de_a_una=None):         # ni siquiera pregunta por el turno
            r = c.get(ruta + "imagen")
            dice(r, 503, OCUPADO)
            assert r.headers["retry-after"] == "10"
            assert c.get(ruta + "vista").status_code == c.get(ruta + "hoja").status_code == 200
    finally:
        m._fila_placas.release(tope)
    assert c.get(ruta + "imagen").status_code == 200


class _Tomado:
    """El turno, cuando otro lo tiene y no lo suelta en los quince segundos."""
    def acquire(self, timeout=None):
        assert timeout == 15
        return False

    def release(self):
        raise AssertionError("se devolvió un turno que no se tenía")


def prueba_los_frenos():
    """Con el turno tomado se dice cuánto esperar y la vista sigue saliendo. Cada minuto, 40 archivos y aparte 80 vistas."""
    m, h = base.sitio(), siembra("publicado", estado_pago="cortesia")
    c, ruta = PAPELES["llave"](h), f"/api/qr/{h.identificador}/"
    limpia_frenos()
    with base.cambia(m.cuadro, _de_a_una=_Tomado()):
        r = c.get(ruta + "imagen")
        dice(r, 503, OCUPADO)
        assert r.headers["retry-after"] == "10"
        assert c.get(ruta + "vista").status_code == 200
    limpia_frenos()
    with base.cambia(m.placa, archivo=lambda *a, **k: b"<svg/>"):
        for que, tope in (("vista", 80), ("imagen", 40)):       # gastar las vistas escribiendo no deja a nadie sin su imagen
            dadas = [c.get(f"{ruta}{que}?frase=otra {n}") for n in range(tope + 1)]
            assert [r.status_code for r in dadas] == [200] * tope + [429] and int(dadas[-1].headers["retry-after"]) >= 1, que
            assert c.get(f"{ruta}{que}?frase=otra {tope - 1}").status_code == 200, "lo que ya está hecho no cuenta"
    limpia_frenos()
    m._placas_listas.clear()            # lo dibujado de mentira no se le deja a nadie


def prueba_68_la_direccion_es_la_del_sitio():
    """68. Todo lleva la dirección de URL_PUBLICA, aunque la petición diga otro sitio."""
    m, h, debe = base.sitio(), siembra("publicado", estado_pago="cortesia"), siembra("publicado")
    codigo, vistas, de_verdad = base.fila(h.id).codigo_qr, [], m.placa_codigo.matriz

    def anota(direccion):
        vistas.append(direccion)
        return de_verdad(direccion)
    c, otro = PAPELES["llave"](h), {"Host": "otro.example"}
    with base.cambia(m.placa_codigo, matriz=anota):
        for que in ("vista", "imagen", "hoja", "placa", "placa?tipo=svg"):
            assert c.get(f"/api/qr/{h.identificador}/{que}", headers=otro).status_code == 200
        m.codigo_para_papel.cache_clear()
        pagina = c.get(f"/perfil/{h.identificador}", headers=otro)
        # En el computador de quien programa va la dirección con que se abrió, aunque la escriban en mayúsculas o con usuario.
        # Con el esquema de la petición: el cliente de base.py habla https.
        suyas, esquema = vistas[:], c.base_url.scheme
        for host, local in (("LOCALHOST:8000", f"{esquema}://localhost:8000"), ("alguien@127.0.0.1", f"{esquema}://127.0.0.1")):
            assert c.get(f"/api/qr/{h.identificador}/vista", headers={"Host": host}).status_code == 200, host
            assert vistas.pop() == f"{local}/q/{codigo}", host
        assert vistas == suyas
    buena = f"{m.notificaciones.URL_BASE}/q/{codigo}"
    assert len(vistas) == 6 and set(vistas) == {buena}, vistas
    # Lo que recibe la página del homenaje para la última hoja del libro. Sin entregar, nada.
    assert pagina.context["direccion_qr"] == buena and pagina.context["codigo_qr"].startswith("data:image/svg+xml;base64,")
    for cual in (debe, siembra("borrador")):
        pagina = PAPELES["llave"](cual).get(f"/perfil/{cual.identificador}")
        assert pagina.context["direccion_qr"] == pagina.context["codigo_qr"] == "" and 'id="qr-print"' not in pagina.text
        assert "/q/" not in pagina.text


# ==========================================
# LO QUE DE VERDAD SE GRABA
# ==========================================
def _borde(vueltas):
    """Puntos seguidos del borde de las letras, para medir de un renglón a otro."""
    for (x, y), tramos in vueltas:
        for t in tramos:
            a, b, c, d, e, f = t if len(t) == 6 else (x, y, *t, *t)
            for n in range(1, 17):
                s = n / 16
                p, q, u, v = (1 - s) ** 3, 3 * (1 - s) ** 2 * s, 3 * (1 - s) * s * s, s ** 3
                yield p * x + q * a + u * c + v * e, p * y + q * b + u * d + v * f
            x, y = t[-2:]


def _entre_renglones(vueltas_arriba, vueltas_abajo):
    arriba, abajo = list(_borde(vueltas_arriba)), list(_borde(vueltas_abajo))
    techo, piso = min(y for _, y in abajo) - .5, max(y for _, y in arriba) + .5
    abajo = [p for p in abajo if p[1] < piso]
    return min([9] + [((x - a) ** 2 + (y - b) ** 2) ** .5 for x, y in arriba if y > techo for a, b in abajo if abs(x - a) < 1])


def prueba_abrir_los_renglones_no_cambia_el_reparto():
    """Abrir los renglones que el esmalte juntaría va después del reparto aprobado: los mismos renglones, la frase y los
    años del mismo tamaño, los mismos avisos, y el nombre nunca más grande. Si cae debajo del menor se come aire antes de
    achicarse, así que no baja del menor mientras el aire alcance; en estas personas queda por encima del 90 %."""
    m, visto, abiertas, chico = base.sitio(), [], 0, 1
    de_verdad = m.placa._nombre

    def anota(*a, **k):
        r = de_verdad(*a, **k)
        visto.append(r[0])
        return r
    sin_abrir = lambda lineas, letra, menor, *a, **k: menor         # el salto aprobado, que no sabe del engorde

    def compone(abre, *persona):
        del visto[:]
        with base.cambia(m.placa, _nombre=anota, **({} if abre else {"_salto_escrito": sin_abrir})):
            h = m.placa.compone(*persona)
        return visto[-1], h["cotas"], h["avisos"]
    personas = (("José Luis", "Pérez Jaimes", "Siempre en nuestro corazón, papá, y en cada rincón de la casa"),
                ("Dora Inés", "Duarte Güiza", "Descansa en paz, que aquí te seguimos queriendo igual"),
                ("Tomás", "Villamizar Villamizar Villamizar", "Fue bueno, fue alegre, fue nuestro y lo será toda la vida; aquí lo esperamos."),
                ("Blanca Cecilia de las Mercedes", "Quiñónez Bohórquez viuda de Argüello", "Madre, abuela y bisabuela: gracias por tanto amor"),
                ("Ángela Ágata", "Ángulo Ágreda", "Ángel que vuelas alto, cuídanos siempre desde el cielo"),
                ("Luis Eduardo", "Aute Jiménez de la Espriella", "Trabajó la tierra y la tierra le respondió"),
                ("Nohora", "Páez", "Con el amor de tus hijos Jorge, Gloria y Jhon Fredy"),
                ("Concepción", "Echeverri de Echavarría", "Lo que hicimos juntos nadie nos lo quita, viejo querido"))
    for aspecto in ("oscura", "clara"):
        for tamano in m.placa.ASPECTOS[aspecto].tamanos:
            for nombres, apellidos, frase in personas:
                persona = nombres, apellidos, "1940 - 2020", frase, "https://j-r-legados.onrender.com/q/rbvc27", aspecto, tamano
                (lineas, cotas, avisos), (aprobadas, de_antes, avisaba) = compone(True, *persona), compone(False, *persona)
                quien = aspecto, tamano, nombres, apellidos
                assert lineas == aprobadas and avisos == avisaba, (quien, lineas, aprobadas, avisos, avisaba)
                for papel, c in de_antes.items():
                    if "mayuscula" in c:
                        queda = cotas[papel]["mayuscula"] / c["mayuscula"]
                        assert (.9 - 1e-9 <= queda <= 1 + 1e-9) if papel.startswith("nombre") else abs(queda - 1) < 1e-9, (quien, papel, queda)
                        chico = min(chico, queda)
                abiertas += any(abs(cotas[p]["base"] - c["base"]) > 1e-6 for p, c in de_antes.items() if "base" in c)
    assert abiertas >= 8, abiertas
    print(f"           {abiertas} placas abiertas de {4 * len(personas)}; el nombre queda como poco al {100 * chico:.1f} %")


def prueba_un_renglon_no_toca_al_de_abajo():
    """La cola de una g o de una j queda lejos de la tilde de abajo: 0,3 mm en la oscura y 0,2 en las demás. Con menos, el
    horno las junta."""
    m, medidos = base.sitio(), 0
    personas = (("José Luis", "Pérez Jaimes", "Siempre en nuestro corazón, papá, y en cada rincón de la casa"),
                ("Dora Inés", "Duarte Güiza", "Descansa en paz, que aquí te seguimos queriendo igual"),
                ("JOSÉ LUIS", "DÍAZ SUÁREZ", "SIEMPRE EN NUESTRO CORAZÓN, PAPÁ, Y EN CADA RINCÓN DE LA CASA"),
                ("Carlos Julio", "Ortiz Ávila", "Descansa en paz, que aquí te seguimos queriendo igual"))
    for aspecto, a in m.placa.ASPECTOS.items():
        for tamano in a.tamanos:
            for nombres, apellidos, frase in personas:
                h = m.placa.compone(nombres, apellidos, "1940 - 2020", frase, "https://j-r-legados.onrender.com/q/rbvc27", aspecto, tamano)
                for papel in ("nombre", "frase"):
                    renglones = [p["vueltas"] for p in h["piezas"] if p["papel"] == papel]
                    for uno, otro in zip(renglones, renglones[1:]):
                        queda = _entre_renglones(uno, otro)
                        assert queda >= (.3 if a.lamina else .2), (aspecto, tamano, papel, nombres, round(queda, 3))
                        medidos += 1
    assert medidos > 40
    print(f"           {medidos} pares de renglones")


MUESTRA = "rosalba", "k7m3xw", "muestra", "pinto", "1961"         # lo que llevan las láminas con que se escogió el dibujo


def _de_carmen(cual):
    return siembra("publicado", nombre="Carmen Julia Torres Peña", nombre_corto="Carmen Julia", fechas="4 de mayo de 1939 - 8 de julio de 2019",
                   identificador=f"carmen-julia-torres-{cual}", estado_pago="cortesia")


def _adentro(archivo):
    """Lo que un archivo dice por dentro, con lo comprimido abierto."""
    abierto = [archivo]
    for trozo in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", archivo, re.S):
        try:
            abierto.append(zlib.decompress(trozo))
        except zlib.error:
            pass
    titulos = [bytes.fromhex(t.decode()).decode("utf-16-be") for t in re.findall(rb"/Title<FEFF([0-9A-F]+)>", archivo)]
    return b"\n".join(abierto).decode("latin-1").lower() + " ".join(titulos).lower()


def prueba_nada_de_la_muestra_sale():
    """El nombre, los años, el código y la palabra de las muestras no salen en ningún archivo ni en la pantalla de otro."""
    m, h = base.sitio(), _de_carmen("2kx9wd")
    c, ruta = PAPELES["llave"](h), f"/api/qr/{h.identificador}/"
    suya, escritos, codigos = f"/q/{base.fila(h.id).codigo_qr}", [], []
    renglon, matriz = m.placa.letras.renglon, m.placa_codigo.matriz

    def anota(texto, *a, **k):              # las letras salen en curvas: lo escrito solo se sabe al dibujarlo
        escritos.append(texto)
        return renglon(texto, *a, **k)

    def anota_codigo(direccion):
        codigos.append(direccion)
        return matriz(direccion)
    pedidos = 0
    with base.cambia(m.placa.letras, renglon=anota), base.cambia(m.placa_codigo, matriz=anota_codigo):
        for aspecto, a in m.placa.ASPECTOS.items():
            limpia_frenos()
            for tamano in a.tamanos:
                for que in (*PARA_TODOS, *DEL_TALLER):
                    escritos.clear()
                    m._placas_listas.clear()
                    r = c.get(f"{ruta}{que}{'&' if '?' in que else '?'}aspecto={aspecto}" + (f"&tamano={tamano}" if que != "imagen" else ""))
                    assert r.status_code == 200, r.text[:200]
                    todo, quien = " ".join(escritos).lower(), (aspecto, tamano, que)
                    assert "carmen" in todo and "torres" in todo and "1939" in todo and "2019" in todo and suya in todo, (quien, escritos)
                    dicho = todo + _adentro(r.content) + r.headers["content-disposition"]
                    assert not [x for x in MUESTRA if x in dicho], (quien, [x for x in MUESTRA if x in dicho])
                    assert set(re.findall(r"/q/[a-z0-9]+", dicho)) == {suya}, quien
                    pedidos += 1
    assert set(codigos) == {m.notificaciones.URL_BASE + suya}, set(codigos)
    pantalla = c.get(f"/generar_qr/{h.identificador}").text
    visto = re.sub(r"<style.*?</style>|<!--.*?-->|\{\{.*?\}\}", "", pantalla, flags=re.S).lower()
    assert "carmen julia" in visto and not [x for x in MUESTRA if x in visto], [x for x in MUESTRA if x in visto]
    print(f"           {pedidos} archivos")


def _ojos(imagen):
    """Los centros de las tres esquinas de un código, buscando oscuro y claro en 1, 1, 3, 1, 1; y lo que mide un cuadro."""
    ancho, alto = imagen.size
    puntos, hallados = imagen.tobytes(), []

    def pasa(linea):
        tramos = [(t.start(), t.end()) for t in re.finditer(rb"\xff+|\x00+", linea)]
        for k in range(len(tramos) - 4):
            largos = [b - a for a, b in tramos[k:k + 5]]
            cuadro = sum(largos) / 7
            if linea[tramos[k][0]] and cuadro > 3 and all(abs(v - cuadro * n) < .5 * cuadro for v, n in zip(largos, (1, 1, 3, 1, 1))):
                yield sum(tramos[k + 2]) / 2, cuadro
    for y in range(alto):
        for x, cuadro in pasa(puntos[y * ancho:(y + 1) * ancho]):
            for yy, otro in pasa(puntos[int(x)::ancho]):
                if abs(yy - y) < 1 and abs(cuadro - otro) < .2 * cuadro and not any(abs(x - a) + abs(yy - b) < 4 * cuadro for a, b, _ in hallados):
                    hallados.append((x, yy, cuadro))
    return hallados


def _lee(png):
    """Lo que dice el código de una imagen, sacado de sus puntos y sin preguntarle nada al servidor.

    Lee la versión 4 con corrección Q, de 33 cuadros, la única que se usa. No corrige errores a propósito:
    en un archivo recién hecho no puede haber ni uno.
    """
    imagen = Image.open(io.BytesIO(png)).convert("RGBA")
    fondo = Image.new("RGBA", imagen.size, "white")         # lo que se graba viaja sin fondo: lo claro es el metal
    imagen = Image.alpha_composite(fondo, imagen).convert("L").point(lambda v: 255 if v < 110 else 0)
    ojos = _ojos(imagen)
    assert len(ojos) == 3, ojos
    x0, y0 = min(o[0] for o in ojos), min(o[1] for o in ojos)
    paso, lado = (max(o[0] for o in ojos) - x0) / 26, sum(o[2] for o in ojos) / 3
    assert abs(paso / lado - 1) < .02, ("no son 33 cuadros", paso, lado)
    m = [[int(imagen.getpixel((round(x0 + (c - 3) * paso), round(y0 + (f - 3) * paso))) > 0) for c in range(33)] for f in range(33)]
    formato = int("".join(str(m[f][c]) for f, c in [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(f, 8) for f in (7, 5, 4, 3, 2, 1, 0)]), 2) ^ 0x5412
    assert formato >> 13 == 3, "no es corrección Q"
    tapa = (lambda f, c: (f + c) % 2, lambda f, c: f % 2, lambda f, c: c % 3, lambda f, c: (f + c) % 3, lambda f, c: (f // 2 + c // 3) % 2,
            lambda f, c: f * c % 2 + f * c % 3, lambda f, c: (f * c % 2 + f * c % 3) % 2, lambda f, c: ((f + c) % 2 + f * c % 3) % 2)[formato >> 10 & 7]
    bits, columna, sube = "", 32, True
    while columna > 0:
        columna -= columna == 6
        for f in range(32, -1, -1) if sube else range(33):
            for c in (columna, columna - 1):
                fijo = f == 6 or c == 6 or f < 9 and (c < 9 or c > 24) or f > 24 and c < 9 or 24 <= f <= 28 and 24 <= c <= 28
                if not fijo:
                    bits += str(m[f][c] ^ (tapa(f, c) == 0))
        columna, sube = columna - 2, not sube
    bytes_ = [bits[n * 8:n * 8 + 8] for n in range(48)]         # dos grupos de 24, repartidos uno y uno
    datos = "".join(bytes_[0::2] + bytes_[1::2])
    assert datos[:4] == "0100", "no va en letras de corrido"
    return bytes(int(datos[12 + 8 * n:20 + 8 * n], 2) for n in range(int(datos[4:12], 2))).decode("ascii")


def prueba_el_codigo_leido_es_el_suyo():
    """Se lee el código de los puntos de la imagen y del archivo del taller: /q/ más el código de ese homenaje, y lo abre."""
    m, leidos = base.sitio(), {}
    for n, h in enumerate((_de_carmen("7hm4tz"), _pagado("premium", 100), siembra("publicado", familia=False))):
        c = PAPELES["panel"](h)
        for aspecto, a in m.placa.ASPECTOS.items():
            limpia_frenos()
            # El del taller va a 600 puntos por pulgada y tarda más: se lee entero en uno.
            for que in ["imagen?"] + ([] if n else [f"placa?tipo=png&tamano={t}&" for t in a.tamanos]):
                r = c.get(f"/api/qr/{h.identificador}/{que}aspecto={aspecto}")
                assert r.status_code == 200, r.text[:200]
                leidos.setdefault(h.id, set()).add(_lee(r.content))
        suyo = base.fila(h.id).codigo_qr
        assert suyo and leidos[h.id] == {f"{m.notificaciones.URL_BASE}/q/{suyo}"}, (leidos[h.id], suyo)
        abre = base.cliente().get(leidos[h.id].copy().pop()[len(m.notificaciones.URL_BASE):], follow_redirects=False)
        assert (abre.status_code, abre.headers["location"]) == (302, f"/perfil/{h.identificador}")
        assert base.fila(h.id).nombre in base.cliente().get(abre.headers["location"]).text
    assert len(set.union(*leidos.values())) == 3, "dos homenajes con el mismo código"
