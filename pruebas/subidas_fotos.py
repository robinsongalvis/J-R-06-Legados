"""Pruebas 46, 47, 48 y 56, y lo que cada ruta contesta."""
import io
import os
import sys

import subidas_base as s
from subidas_base import ENTRA, base, nube
from PIL import Image


def sube(c, ruta, ids, *archivos, campo=None, tipo="image/jpeg", **k):
    campo = campo or ("archivos" if ruta in ("subir_fotos", "cambiar_foto_portada") else "archivo")
    return c.post(f"/{ruta}/{ids.identificador}", files=[(campo, (f"f{i}.jpg", a, tipo)) for i, a in enumerate(archivos)],
                  headers=k.get("headers", ENTRA))


def prueba_las_cinco_rutas():
    c, ids = s.cliente(), s.de_familia(plan="premium")
    a = sube(c, "cambiar_foto_perfil", ids, s.foto(semilla=1))
    assert a.status_code == 200 and set(a.json()) == {"mensaje", "url"}, a.text
    b = sube(c, "cambiar_foto_portada", ids, s.foto(semilla=2), s.foto(semilla=3))
    assert b.status_code == 200 and len(b.json()["urls"]) == 2, b.text
    d = sube(c, "subir_fotos", ids, s.foto(semilla=4))
    assert d.status_code == 200 and d.json()["fallaron"] == 0 and set(d.json()["fotos"][0]) == {"id", "url"}, d.text
    e = sube(c, "subir_audio_voz", ids, s.M4A, tipo="audio/mp4")
    assert e.status_code == 200, e.text
    f = sube(c, "api/familiar/foto", ids, s.foto(semilla=5))
    assert f.status_code == 200 and set(f.json()) == {"url"}, f.text
    p = base.fila(ids.id)
    assert p.foto_perfil == a.json()["url"] and p.foto_portada == ",".join(b.json()["urls"]) and p.audio_voz == e.json()["url"]
    assert s.galeria(ids.id) == [d.json()["fotos"][0]["url"]]
    assert all(x[0].startswith(f"memoriales/h{ids.id}/") for x in s.llegadas), s.llegadas[0][0]
    assert {x[0].split("/")[2] for x in s.llegadas} == {"perfiles", "portadas", "galeria", "audio", "familiares"}
    assert s.cupos() == {"crear": 1, "foto": 4, "foto_mes": 4}, s.cupos()


# ==========================================
# 46: TODA CLASE DE FOTOS
# ==========================================
def _ultima():
    return s.llegadas[-1][1]


def _anotaciones(datos):
    return len(Image.open(io.BytesIO(datos)).getexif().get_ifd(0x8825)), b"CelularDeMarta" in datos


def prueba_46_de_celular_12_mp():
    c, ids = s.cliente(), s.de_familia()
    original = s.foto(4000, 3000, exif=s.con_lugar(), comment=b"calle 5 numero 3")
    assert _anotaciones(original) == (2, True)
    r = sube(c, "subir_fotos", ids, original)
    assert r.status_code == 200, r.text
    img = s.imagen(_ultima())
    assert img.format == "JPEG" and img.size == (1600, 1200) and _anotaciones(_ultima()) == (0, False)
    assert b"calle 5" not in _ultima()


def prueba_46_girada():
    """Se achica antes de enderezarla: el resultado tiene que ser el mismo que al revés."""
    c, ids = s.cliente(), s.de_familia()
    for giro, tamano, esquina in ((6, (1200, 1600), (1100, 100)), (8, (1200, 1600), (100, 1500)), (3, (1600, 1200), (1500, 1100))):
        assert sube(c, "subir_fotos", ids, s.foto(4000, 3000, semilla=giro, exif=s.con_lugar(giro=giro))).status_code == 200
        img = s.imagen(_ultima())
        rojo, verde, azul = img.getpixel(esquina)
        assert img.size == tamano and rojo > 170 and azul < 80, (giro, img.size, img.getpixel(esquina))
        assert _anotaciones(_ultima()) == (0, False) and 0x0112 not in img.getexif()


def prueba_46_enorme_va_sin_abrir():
    c, ids = s.cliente(), s.de_familia()
    original = s.foto(8000, 6000, exif=s.con_lugar(giro=6), progressive=True, quality=40)
    r = sube(c, "subir_fotos", ids, original)
    assert r.status_code == 200, r.text
    img = Image.open(io.BytesIO(_ultima()))
    assert img.size == (8000, 6000) and _anotaciones(_ultima()) == (0, False) and img.getexif()[0x0112] == 6
    normal = sube(c, "subir_fotos", ids, s.foto(8000, 6000, semilla=2, quality=40))
    assert normal.status_code == 200 and s.imagen(_ultima()).size == (1600, 1200)
    # La progresiva de imprenta gasta más: se abre hasta 18 megapíxeles, no hasta 24.
    for lado, queda in (((5990, 4000), (5990, 4000)), ((4000, 3000), (1600, 1200))):
        r = sube(c, "subir_fotos", ids, s.foto(*lado, modo="CMYK", semilla=3, progressive=True, quality=40, exif=s.con_lugar()))
        assert r.status_code == 200 and s.imagen(_ultima()).size == queda and _anotaciones(_ultima()) == (0, False)


def prueba_46_heic():
    c, ids = s.cliente(), s.de_familia()
    r = sube(c, "subir_fotos", ids, s.HEIC, tipo="")
    assert r.status_code == 200 and _ultima() == s.HEIC and s.llegadas[-1][2] == "image", r.text
    pesada = sube(c, "subir_fotos", ids, s.HEIC + bytes(16 * 1024 * 1024))
    assert pesada.status_code == 415 and pesada.json()["detail"] == "Ese archivo no es una foto que podamos abrir."


def prueba_46_transparente_y_otros_modos():
    c, ids, vistos = s.cliente(), s.de_antes(), []
    for n, (modo, formato, extra) in enumerate((
            ("RGBA", "PNG", {}), ("LA", "PNG", {}), ("P", "PNG", {"transparency": 0}), ("P", "GIF", {}), ("L", "PNG", {}),
            ("I;16", "PNG", {}), ("I;16", "TIFF", {}), ("1", "PNG", {}), ("CMYK", "JPEG", {}), ("CMYK", "TIFF", {}),
            ("RGB", "BMP", {}), ("RGB", "WEBP", {}), ("RGBA", "WEBP", {}), ("L", "JPEG", {}), ("RGB", "TIFF", {}))):
        if modo == "RGBA":
            hueca = Image.new("RGBA", (900, 700), (0, 0, 0, 0))
            hueca.paste((180, 20, 20, 255), (300, 200, 600, 500))
            salida = io.BytesIO()
            hueca.save(salida, format=formato, **extra)
            datos = salida.getvalue()
        else:
            datos = s.foto(900, 700, formato, modo, semilla=n, **extra)
        r = sube(c, "subir_fotos", ids, datos)
        assert r.status_code == 200, (modo, formato, r.text)
        img = s.imagen(_ultima())
        assert img.format == "JPEG" and img.mode == "RGB" and img.size == (900, 700), (modo, formato, img.mode, img.size)
        if modo == "RGBA":
            fondo, centro = img.getpixel((20, 20)), img.getpixel((450, 350))
            assert all(abs(a - b) < 6 for a, b in zip(fondo, (250, 248, 243))) and centro[0] > 150 and centro[1] < 60, (fondo, centro)
        if modo in ("L", "I;16", "1", "CMYK", "RGB"):
            claros = [img.getpixel((450, y))[0] for y in (5, 695)]
            assert max(claros) - min(claros) > 100, (modo, formato, "salio pareja", claros)
        vistos.append(f"{modo}/{formato}")
    return ", ".join(vistos)


def prueba_46_sin_tipo():
    c, ids = s.cliente(), s.de_familia()
    cuerpo = b'--xx\r\nContent-Disposition: form-data; name="archivos"; filename="foto"\r\n\r\n' + s.foto() + b"\r\n--xx--\r\n"
    r = c.post(f"/subir_fotos/{ids.identificador}", content=cuerpo,
               headers=dict(ENTRA, **{"content-type": "multipart/form-data; boundary=xx"}))
    assert r.status_code == 200 and s.imagen(_ultima()).size == (800, 600), r.text


# ==========================================
# 47: LO QUE NO ES UNA FOTO
# ==========================================
def prueba_47_no_son_fotos():
    c, ids = s.cliente(), s.de_familia()
    entera = s.foto(3000, 2000, quality=90)
    casos = {"pdf": s.PDF, "texto": b"hola", "vacio": b"", "video": s.MP4, "webm": s.WEBM, "cortada": entera[:len(entera) // 3],
             "png cortado": s.foto(formato="PNG")[:900], "eps": b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n"}
    for ruta in ("subir_fotos", "api/familiar/foto", "cambiar_foto_perfil", "cambiar_foto_portada"):
        for que, datos in casos.items():
            r = sube(c, ruta, ids, datos)
            espera = 400 if que in ("video", "webm") and ruta.startswith("cambiar") else 415
            texto = "Aquí van fotos. Escoge una foto, por favor." if espera == 400 else "Ese archivo no es una foto que podamos abrir."
            assert r.status_code == espera and r.json()["detail"] == texto, (ruta, que, r.status_code, r.text)
    assert not s.llegadas and not nube.archivos and s.cupos() == {"crear": 0, "foto": 0, "foto_mes": 0}
    p = base.fila(ids.id)
    assert not p.foto_perfil and not p.foto_portada and not s.galeria(ids.id) and not p.cupo_gastado


def prueba_47_una_mala_entre_buenas():
    c, ids = s.cliente(), s.de_antes()
    r = sube(c, "subir_fotos", ids, s.foto(semilla=1), s.PDF, s.foto(semilla=2))
    assert r.status_code == 200 and len(r.json()["fotos"]) == 2 and r.json()["fallaron"] == 1, r.text


def prueba_bomba():
    """Un archivo pequeño que dice medir 20.000 por 20.000."""
    c, ids = s.cliente(), s.de_familia()
    import struct
    import zlib
    cabeza = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
    bomba = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + cabeza + struct.pack(">I", zlib.crc32(b"IHDR" + cabeza))
    bomba += struct.pack(">I", 4) + b"IDAT" + b"abcd" + struct.pack(">I", zlib.crc32(b"IDATabcd"))
    r = sube(c, "subir_fotos", ids, bomba)
    assert r.status_code == 415 and r.json()["detail"] == "Esa foto es demasiado grande para guardarla. Escoge otra, por favor.", r.text
    assert not s.llegadas


def prueba_46_con_vista_previa():
    """MPO: el JPEG de varios celulares, con otra foto pequeña detrás."""
    c, ids = s.cliente(), s.de_familia()
    grande, chica = s.imagen(s.foto(4000, 3000)), s.imagen(s.foto(400, 300, semilla=9))
    salida = io.BytesIO()
    grande.save(salida, format="MPO", save_all=True, append_images=[chica], exif=s.con_lugar())
    assert Image.open(io.BytesIO(salida.getvalue())).format == "MPO"
    r = sube(c, "subir_fotos", ids, salida.getvalue())
    assert r.status_code == 200 and s.imagen(_ultima()).size == (1600, 1200) and _anotaciones(_ultima()) == (0, False), r.text


# ==========================================
# 48: LA MISMA FOTO DOS VECES
# ==========================================
def prueba_48_seguidas():
    c, ids, la_foto = s.cliente(), s.de_familia(), s.foto()
    for ruta, veces in (("subir_fotos", 3), ("cambiar_foto_perfil", 3), ("cambiar_foto_portada", 3), ("api/familiar/foto", 3)):
        antes, respuestas = s.cupos(), []
        for _ in range(veces):
            r = sube(c, ruta, ids, la_foto)
            assert r.status_code == 200, (ruta, r.text)
            respuestas.append(r.json())
        assert respuestas[0] == respuestas[-1], (ruta, respuestas)
        subio = {k: v - antes[k] for k, v in s.cupos().items()}
        assert subio == ({"crear": 1, "foto": 0, "foto_mes": 0} if ruta == "subir_fotos" else {"crear": 0, "foto": 1, "foto_mes": 1}), (ruta, subio)
    p = base.fila(ids.id)
    assert len(s.galeria(ids.id)) == 1 and len(nube.archivos) == 4
    for url in (s.galeria(ids.id)[0], p.foto_perfil, p.foto_portada, respuestas[0]["url"]):
        assert s.en_la_nube(url), url


def _a_la_vez(ruta, ids, fotos):
    import asyncio

    async def hacer(c):
        campo = "archivos" if ruta in ("subir_fotos", "cambiar_foto_portada") else "archivo"
        return await asyncio.gather(*[c.post(f"/{ruta}/{ids.identificador}", files=[(campo, ("f.jpg", f, "image/jpeg"))], headers=ENTRA)
                                      for f in fotos])
    return s.a_la_vez(hacer)


def prueba_48_a_la_vez():
    for ruta in ("subir_fotos", "cambiar_foto_perfil", "cambiar_foto_portada", "api/familiar/foto"):
        s.limpia()
        ids = s.de_familia()
        rs = _a_la_vez(ruta, ids, [s.foto()] * 4)
        assert [r.status_code for r in rs] == [200] * 4 and len({r.text for r in rs}) == 1, (ruta, [r.text for r in rs])
        assert s.cupos() == {"crear": 1, "foto": 0, "foto_mes": 0} and len(nube.archivos) == 1, (ruta, s.cupos())
        if ruta == "subir_fotos":
            assert len(s.galeria(ids.id)) == 1


def prueba_48_con_29_de_30():
    ids, la_foto = s.de_familia(), s.foto()
    s.llena(ids.id, 29)
    rs = _a_la_vez("subir_fotos", ids, [la_foto] * 2)
    assert [r.status_code for r in rs] == [200, 200], [r.text for r in rs]
    assert len(s.galeria(ids.id)) == 30 and s.cupos()["crear"] == 1 and s.en_la_nube(s.galeria(ids.id)[-1])
    # Ya con 30: la repetida sigue contestando 200, y una nueva no cabe.
    c = s.cliente()
    otra_vez = sube(c, "subir_fotos", ids, la_foto)
    assert otra_vez.status_code == 200 and otra_vez.json()["fotos"][0]["url"] == s.galeria(ids.id)[-1], otra_vez.text
    nueva = sube(c, "subir_fotos", ids, s.foto(semilla=8))
    assert nueva.status_code == 400 and nueva.json()["detail"] == (
        "Este homenaje ya tiene las 30 fotos que caben. Puedes borrar una para poner otra."), nueva.text
    assert len(nube.archivos) == 30 and s.cupos() == {"crear": 1, "foto": 0, "foto_mes": 0}


def prueba_48_dos_distintas_con_29_de_30():
    ids = s.de_familia()
    s.llena(ids.id, 29)
    rs = _a_la_vez("subir_fotos", ids, [s.foto(semilla=1), s.foto(semilla=2)])
    assert sorted(r.status_code for r in rs) == [200, 400], [r.text for r in rs]
    assert len(s.galeria(ids.id)) == 30 and len(nube.archivos) == 30 and s.cupos() == {"crear": 1, "foto": 0, "foto_mes": 0}, s.cupos()


EN_OTRO = """
import json, time
import subidas_base as s, subidas
from subidas_base import ENTRA
carpeta, identificador, semilla, cuantos = {carpeta!r}, {identificador!r}, {semilla}, {cuantos}
la_nube = s.NubeEnCarpeta(carpeta)
c = s.cliente()
de_verdad = subidas.asentar
async def asentar(*a):
    s.esperen(carpeta, cuantos, "listos")         # los dos ya subieron y ninguno ha escrito en la base
    return await de_verdad(*a)
subidas.asentar = asentar
tomar = subidas.tomar_homenaje
def despacio(*a):
    perfil = tomar(*a)
    time.sleep(0.6)         # el que llega de segundo tiene que esperar aquí, sin contar todavía
    return perfil
subidas.tomar_homenaje = despacio
r = c.post("/{ruta}/" + identificador, files=[({campo!r}, ("f.jpg", s.foto(semilla=semilla), "image/jpeg"))], headers=ENTRA)
print("RESULTADO " + json.dumps([r.status_code, r.json()]))
"""


def _procesos(ids, semillas, ruta="subir_fotos", campo="archivos"):
    import json
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    carpeta = tempfile.mkdtemp(dir=base.CARPETA)

    def uno(semilla):
        hecho = base.en_otro_proceso(EN_OTRO.format(carpeta=carpeta, identificador=ids.identificador, semilla=semilla,
                                                    cuantos=len(semillas), ruta=ruta, campo=campo))
        assert "RESULTADO " in hecho.stdout, hecho.stdout[-1500:] + hecho.stderr[-3000:]
        return json.loads(hecho.stdout.rpartition("RESULTADO ")[2])
    s.montar()
    with ThreadPoolExecutor(len(semillas)) as varios:
        respuestas = list(varios.map(uno, semillas))
    return respuestas, sorted(n for n in os.listdir(carpeta) if n.startswith("memoriales"))


def prueba_48_dos_procesos():
    for llenas in (0, 29):
        s.limpia()
        ids = s.de_familia()
        s.llena(ids.id, llenas)
        rs, hay = _procesos(ids, [1, 1])
        assert [r[0] for r in rs] == [200, 200] and rs[0] == rs[1], (llenas, rs)
        assert len(s.galeria(ids.id)) == llenas + 1 and len(hay) == 1, (llenas, hay)
        assert sum(s.cupos()[k] for k in ("crear", "foto")) == 1, (llenas, s.cupos())


def prueba_48_dos_procesos_distintas_con_29():
    ids = s.de_familia()
    s.llena(ids.id, 29)
    rs, hay = _procesos(ids, [1, 2])
    assert sorted(r[0] for r in rs) == [200, 400], rs
    assert len(s.galeria(ids.id)) == 30 and len(hay) == 1 and sum(s.cupos()[k] for k in ("crear", "foto")) == 1, (hay, s.cupos())


# ==========================================
# 56: REEMPLAZAR
# ==========================================
def prueba_56_foto_que_usa_un_familiar():
    import database
    c, ids = s.cliente(), s.de_familia()
    primera = sube(c, "cambiar_foto_perfil", ids, s.foto(semilla=1)).json()["url"]
    de_galeria = sube(c, "subir_fotos", ids, s.foto(semilla=5)).json()["fotos"][0]
    with database.SessionLocal() as db:
        db.add_all([database.FamiliarArbol(nombre="Marta", relacion="Hija", perfil_id=ids.id, foto_url=primera),
                    # la misma, con otra versión en la dirección
                    database.FamiliarArbol(nombre="Ana", relacion="Hija", perfil_id=ids.id, foto_url=de_galeria["url"].replace("/v1/", "/v7/"))])
        db.commit()
    segunda = sube(c, "cambiar_foto_perfil", ids, s.foto(semilla=2)).json()["url"]
    assert s.en_la_nube(primera) and s.en_la_nube(segunda)
    tercera = sube(c, "cambiar_foto_perfil", ids, s.foto(semilla=3)).json()["url"]
    assert not s.en_la_nube(segunda) and s.en_la_nube(tercera) and s.en_la_nube(primera)
    assert c.delete(f"/eliminar_foto/{de_galeria['id']}", headers=ENTRA).status_code == 200
    assert not s.galeria(ids.id) and s.en_la_nube(de_galeria["url"])
    suelta = sube(c, "subir_fotos", ids, s.foto(semilla=6)).json()["fotos"][0]
    assert c.delete(f"/eliminar_foto/{suelta['id']}").status_code == 403 and s.en_la_nube(suelta["url"])
    assert c.delete(f"/eliminar_foto/{suelta['id']}", headers=ENTRA).status_code == 200 and not s.en_la_nube(suelta["url"])


def _con_el_bloque_d():
    """Las dos rutas de familiares con los cambios del bloque D, si main.py todavía no los trae."""
    import inspect
    import re
    main = s.montar()
    if "borrar_si_nadie_la_usa" in inspect.getsource(main.eliminar_familiar):
        return
    anota = "    vieja, carpeta = familiar.foto_url, subidas.carpeta_de(familiar.perfil)\n"
    borra = "\\g<0>    subidas.borrar_si_nadie_la_usa(vieja, carpeta)\n"
    for funcion, antes_de in ((main.editar_familiar, "    _anotar_familiar(db"), (main.eliminar_familiar, "    db.delete(familiar)")):
        texto = inspect.getsource(funcion)
        assert texto.count(antes_de) == 1 and texto.count("    db.commit()\n") == 1
        texto = re.sub("    db.commit\\(\\)\n", borra, texto.replace(antes_de, anota + antes_de))
        main.app.router.routes[:] = [r for r in main.app.router.routes if getattr(r, "endpoint", None) is not funcion]
        exec(compile(texto, "bloque D", "exec"), main.__dict__)


def prueba_56_foto_que_deja_un_familiar():
    _con_el_bloque_d()
    c, ids, otro = s.cliente(), s.de_familia(), s.de_familia()
    fotos = [sube(c, "api/familiar/foto", ids, s.foto(semilla=i), campo="archivo").json()["url"] for i in range(3)]
    ajena = sube(c, "api/familiar/foto", otro, s.foto(semilla=9), campo="archivo").json()["url"]

    def pone(nombre, url):
        r = c.post(f"/api/familiar/{ids.identificador}", json={"nombre": nombre, "relacion": "Hija", "foto_url": url}, headers=ENTRA)
        assert r.status_code == 200, r.text
        return [f["id"] for f in c.get(f"/api/familiares/{ids.identificador}").json()["familiares"] if f["nombre"] == nombre][0]

    def cambia(quien, **k):
        r = c.put(f"/api/familiar/{quien}", json=dict({"nombre": "Marta", "relacion": "Hija"}, **k), headers=ENTRA)
        assert r.status_code == 200, r.text
    marta, ana = pone("Marta", fotos[0]), pone("Ana", fotos[0])
    cambia(marta, nota="La mayor")                          # no manda la foto: sigue
    cambia(marta, foto_url=fotos[0])                        # la misma: sigue
    cambia(marta, foto_url=fotos[1])                        # la de antes la usa Ana: sigue
    assert all(map(s.en_la_nube, fotos))
    cambia(marta, foto_url=fotos[2])                        # la de antes no la usa nadie
    assert [s.en_la_nube(u) for u in fotos] == [True, False, True]
    assert c.delete(f"/api/familiar/{ana}", headers=ENTRA).status_code == 200
    assert [s.en_la_nube(u) for u in fotos] == [False, False, True]
    r = c.put(f"/api/familiar/{marta}", json={"nombre": "Marta", "relacion": "Hija", "foto_url": ajena}, headers=ENTRA)
    assert r.status_code == 400, r.text                     # la de otro homenaje no se puede poner
    cambia(marta, foto_url="")
    import database
    with database.SessionLocal() as db:                     # si una fila la trae de otro modo, tampoco se borra desde aquí
        db.query(database.FamiliarArbol).filter(database.FamiliarArbol.id == marta).update({"foto_url": ajena})
        db.commit()
    cambia(marta, foto_url="")
    assert s.en_la_nube(ajena) and not s.en_la_nube(fotos[2])


def prueba_56_portadas():
    for ids in (s.de_familia(plan="premium"), s.de_antes()):
        c, (a, b, d) = s.cliente(), [s.foto(semilla=n) for n in (1, 2, 3)]
        ab = sube(c, "cambiar_foto_portada", ids, a, b).json()["urls"]
        ad = sube(c, "cambiar_foto_portada", ids, a, d).json()["urls"]
        assert ab[0] == ad[0] and base.fila(ids.id).foto_portada == ",".join(ad)
        assert s.en_la_nube(ab[0]) and s.en_la_nube(ad[1]) and not s.en_la_nube(ab[1])
        repetida = sube(c, "cambiar_foto_portada", ids, b, b, a)
        assert repetida.status_code == 200 and len(repetida.json()["urls"]) == 2 and s.en_la_nube(ab[0]), repetida.text
        assert len(nube.archivos) == 2, nube.archivos
        nube.vaciar()


def prueba_portadas_de_mas():
    import re
    c, (a, b) = s.cliente(), [s.foto(semilla=n) for n in (1, 2)]
    basico, premium = s.de_familia(), s.de_familia(plan="premium")
    r = sube(c, "cambiar_foto_portada", basico, a, b)
    assert r.status_code == 400 and r.json()["detail"] == "Cabe 1 foto. Quita 1 para seguir.", r.text
    r = sube(c, "cambiar_foto_portada", premium, a, b, a, b, a, b)
    assert r.status_code == 400 and r.json()["detail"] == "Caben 4. Quita 2 para seguir.", r.text
    assert not s.llegadas


def prueba_borrar_no_toca_lo_ajeno():
    """Un familiar puede traer escrita la dirección de otro homenaje: esa no se borra."""
    import subidas
    s.montar()
    uno, otro = s.de_familia(), s.de_familia()
    ajena = nube.pon(f"memoriales/h{otro.id}/galeria/ajena")
    assert not subidas.borrar_si_nadie_la_usa(ajena, f"memoriales/h{uno.id}/") and s.en_la_nube(ajena)
    con_tildes = nube.pon("memoriales/doña rosa/galeria/mamá y papá").replace("ñ", "%C3%B1").replace(" ", "%20").replace("á", "%C3%A1")
    import database
    with database.SessionLocal() as db:
        db.add(database.FotoGaleria(url_foto=con_tildes, perfil_id=uno.id))
        db.commit()
    assert not subidas.borrar_si_nadie_la_usa(con_tildes) and len(nube.archivos) == 2
    for url in ("", None, "https://images.unsplash.com/photo-1", "https://res.cloudinary.com.malo.com/x/image/upload/v1/memoriales/h1/a.jpg", "http://[malo"):
        assert not subidas.borrar_si_nadie_la_usa(url)
    assert not [p for p in nube.pedidos if p[0] == "destroy"]
    assert subidas.borrar_si_nadie_la_usa(ajena) and not s.en_la_nube(ajena)


if __name__ == "__main__":
    sys.exit(s.corre(sys.modules[__name__]))
