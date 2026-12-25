"""Pruebas 51 a 54, y además: el audio, los videos, los permisos, el freno por conexión y los memoriales de antes."""
import sys
import types

import subidas_base as s
from subidas_base import ENTRA, base, nube
from subidas_fotos import sube


def _estado(perfil_id, estado):
    import database
    with database.SessionLocal() as db:
        db.query(database.PerfilDifunto).filter(database.PerfilDifunto.id == perfil_id).update({"estado": estado})
        db.commit()


def _ya_gasto_la_primera(ids):
    import database
    with database.SessionLocal() as db:
        db.query(database.PerfilDifunto).filter(database.PerfilDifunto.id == ids.id).update({"cupo_gastado": 1})
        db.commit()


NADA = {"crear": 0, "foto": 0, "foto_mes": 0}
TODAS = ("subir_fotos", "cambiar_foto_perfil", "cambiar_foto_portada", "api/familiar/foto", "subir_audio_voz")


def _cuerpo(ruta, semilla=1):
    return s.M4A if ruta == "subir_audio_voz" else s.foto(semilla=semilla)


def prueba_51_se_borra_mientras_sube():
    import database
    c = s.cliente()
    for ruta in TODAS:
        for como in ("borrando", "ya no está"):
            s.limpia()
            ids = s.de_familia(plan="premium")
            if como == "ya no está":
                _ya_gasto_la_primera(ids)       # si no, su «primera» ya no tiene fila a la cual devolverse

            def quitar(*a):
                if como == "borrando":
                    return _estado(ids.id, "borrando")
                with database.SessionLocal() as db:
                    db.query(database.PerfilDifunto).filter(database.PerfilDifunto.id == ids.id).delete()
                    db.commit()
            s.al_subir[0] = quitar
            r = sube(c, ruta, ids, _cuerpo(ruta))
            assert r.status_code == 404 and r.json()["detail"] == "No encontramos este homenaje.", (ruta, como, r.text)
            assert not nube.archivos and s.cupos() == NADA and not s.galeria(ids.id), (ruta, como, nube.archivos, s.cupos())
            assert ("upload" in [p[0] for p in nube.pedidos])


def prueba_52_tres_portadas_y_falla_la_segunda():
    c = s.cliente()
    a, b, d, e = [s.foto(semilla=n) for n in (1, 2, 3, 4)]

    def falla_la_segunda(cual, datos, k):
        if cual == 2:
            raise RuntimeError("se cayó la nube")
    ids = s.de_familia(plan="premium")
    viejas = sube(c, "cambiar_foto_portada", ids, a, b).json()["urls"]
    antes = s.cupos()
    s.llegadas.clear()
    s.al_subir[0] = falla_la_segunda
    r = sube(c, "cambiar_foto_portada", ids, d, e, b)
    assert r.status_code == 500 and r.json()["detail"] == "No pudimos guardar la foto. Inténtalo otra vez.", r.text
    assert base.fila(ids.id).foto_portada == ",".join(viejas) and len(nube.archivos) == 2, nube.archivos
    assert all(s.en_la_nube(u) for u in viejas) and s.cupos() == antes, s.cupos()
    # La primera ya era una de las que estaban: al deshacer no se puede borrar.
    s.llegadas.clear()
    r = sube(c, "cambiar_foto_portada", ids, a, d, e)
    assert r.status_code == 500 and base.fila(ids.id).foto_portada == ",".join(viejas), r.text
    assert all(s.en_la_nube(u) for u in viejas) and len(nube.archivos) == 2 and s.cupos() == antes, nube.archivos
    # Y si la que no sirve es un documento, igual: todas o ninguna.
    s.al_subir[0] = None
    r = sube(c, "cambiar_foto_portada", ids, d, s.PDF)
    assert r.status_code == 415 and len(nube.archivos) == 2 and s.cupos() == antes, (r.text, nube.archivos, s.cupos())


def prueba_52_falla_la_base():
    """La nube recibió y la base no: tampoco queda nada."""
    import creacion
    import subidas
    c, ids = s.cliente(), s.de_familia(plan="premium")

    def tomar(db, quien):
        raise RuntimeError("se cayó la base")
    for ruta in TODAS:
        with base.cambia(subidas, tomar_homenaje=tomar):
            r = sube(c, ruta, ids, _cuerpo(ruta))
        assert r.status_code == 500, (ruta, r.text)
        assert not nube.archivos and s.cupos() == NADA, (ruta, nube.archivos, s.cupos())
    assert creacion.cuanto_va("foto") == 0


def prueba_53_la_nube_la_rechaza_por_grande():
    c, ids = s.cliente(), s.de_familia(plan="premium")
    for dice in ("File size too large. Got 11534336. Maximum is 10485760.", "Maximum image size is 25 Megapixels. Requested 48.0 Megapixels"):
        def rechaza(*a):
            raise RuntimeError(dice)
        s.al_subir[0] = rechaza
        for ruta in TODAS:
            r = sube(c, ruta, ids, _cuerpo(ruta))
            espera = (413, "Ese audio es muy largo. Escoge uno más corto.") if ruta == "subir_audio_voz" else (
                415, "Esa foto es demasiado grande para guardarla. Escoge otra, por favor.")
            assert (r.status_code, r.json()["detail"]) == espera, (ruta, r.text)
            assert s.cupos() == NADA and not nube.archivos, s.cupos()


def prueba_54_topes_del_sitio():
    import creacion
    c = s.cliente()
    for mensual, dice in ((False, "Hoy no alcanzamos a guardar más fotos. Lo demás está guardado. Puedes seguir ahora y poner la foto mañana."),
                          (True, "Por ahora no alcanzamos a guardar más fotos. Lo demás está guardado. Escríbenos por WhatsApp y te ayudamos.")):
        s.limpia()
        tope = creacion.TOPE_FOTOS_MES if mensual else creacion.TOPE_FOTOS_DIA
        assert creacion.apartar_cupo("foto", creacion.SIN_TOPE, tope, mensual)
        sin_pagar, pago, cortesia, nuevo = (s.de_familia(), s.de_familia(estado_pago="pagado"),
                                            s.de_familia(estado_pago="cortesia"), s.de_familia("borrador"))
        for ids in (sin_pagar, pago, cortesia):
            _ya_gasto_la_primera(ids)
        for ruta in TODAS[:4]:
            r = sube(c, ruta, sin_pagar, s.foto(semilla=1))
            assert r.status_code == 503 and r.json()["detail"] == dice and not nube.archivos, (ruta, r.text)
        assert s.cupos()["foto_mes" if mensual else "foto"] == tope and s.cupos()["foto" if mensual else "foto_mes"] == 0, s.cupos()
        with base.anota_avisos():
            assert sube(c, "subir_fotos", pago, s.foto(semilla=1)).status_code == 200
            assert sube(c, "subir_fotos", cortesia, s.foto(semilla=1)).status_code == 200
        c.cookies.set(f"familia_{nuevo.id}", nuevo.llave)       # a un borrador se entra con la llave, no con la clave
        assert sube(c, "subir_fotos", nuevo, s.foto(semilla=1)).status_code == 200
        assert sube(c, "subir_fotos", nuevo, s.foto(semilla=2)).status_code == 503
        assert sube(c, "subir_fotos", s.de_antes(), s.foto(semilla=1)).status_code == 200
        assert s.cupos()["crear"] == 1 and s.cupos()["foto_mes" if mensual else "foto"] == tope + 2, s.cupos()


# ==========================================
# EL AUDIO
# ==========================================
def prueba_audio():
    c, basico, premium, antes = s.cliente(), s.de_familia(), s.de_familia(plan="premium"), s.de_antes()
    r = sube(c, "subir_audio_voz", basico, s.M4A)
    assert r.status_code == 403 and not s.llegadas, r.text
    primero = sube(c, "subir_audio_voz", premium, s.M4A).json()["url"]
    for datos in (s.MP3, s.WEBM, b"OggS" + bytes(900), b"RIFF\x00\x00\x00\x00WAVE" + bytes(900), b"fLaC" + bytes(90),
                  b"#!AMR\n" + bytes(90), b"caff" + bytes(90), b"\xff\xf1" + bytes(900), s.MP4):
        r = sube(c, "subir_audio_voz", premium, datos)
        assert r.status_code == 200 and s.en_la_nube(r.json()["url"], "video"), (datos[:12], r.text)
    assert not s.en_la_nube(primero, "video") and len(nube.archivos) == 1 and base.fila(premium.id).audio_voz == r.json()["url"]
    ultimo = r.json()["url"]
    igual = sube(c, "subir_audio_voz", premium, s.MP4)
    assert igual.status_code == 200 and igual.json()["url"] == ultimo and s.en_la_nube(ultimo, "video")
    for datos in (s.PDF, s.foto(), b"", b"hola"):
        r = sube(c, "subir_audio_voz", premium, datos)
        assert r.status_code == 415 and r.json()["detail"] == "Ese archivo no es un audio que podamos abrir.", r.text
    r = sube(c, "subir_audio_voz", premium, s.M4A + bytes(11 * 1024 * 1024))
    assert r.status_code == 413 and r.json()["detail"] == "Ese audio es muy largo. Escoge uno más corto.", r.text
    assert base.fila(premium.id).audio_voz == ultimo and s.cupos() == NADA
    r = sube(c, "subir_audio_voz", antes, b"cualquier cosa" + bytes(20 * 1024 * 1024))
    assert r.status_code == 200, r.text


# ==========================================
# LOS VIDEOS
# ==========================================
def prueba_videos():
    c, basico, premium, antes = s.cliente(), s.de_familia(), s.de_familia(plan="premium"), s.de_antes()
    for ids in (basico, premium):
        r = sube(c, "cambiar_foto_perfil", ids, s.MP4, tipo="")
        assert r.status_code == 400 and r.json()["detail"] == "Aquí van fotos. Escoge una foto, por favor.", r.text
    r = sube(c, "cambiar_foto_portada", basico, s.MP4, tipo="image/jpeg")
    assert r.status_code == 400 and r.json()["detail"] == "Aquí van fotos. Escoge una foto, por favor.", r.text
    assert not s.llegadas
    _ya_gasto_la_primera(premium)
    r = sube(c, "cambiar_foto_portada", premium, s.foto(), s.MP4, tipo="")
    assert r.status_code == 200 and "/image/" in r.json()["urls"][0] and "/video/" in r.json()["urls"][1], r.text
    assert s.llegadas[-1][1] == s.MP4 and s.cupos() == {"crear": 0, "foto": 21, "foto_mes": 21}, s.cupos()
    r = sube(c, "cambiar_foto_portada", premium, s.foto())
    assert r.status_code == 200 and len(nube.archivos) == 1, nube.archivos          # el video viejo se borró como video
    for ruta in ("cambiar_foto_perfil", "cambiar_foto_portada"):
        for datos, tipo in ((s.MP4, ""), (b"avi de los viejos" * 50, "video/x-msvideo")):
            r = sube(c, ruta, antes, datos, tipo=tipo)
            assert r.status_code == 200 and "/video/" in r.text and s.llegadas[-1][1] == datos, (ruta, tipo, r.text)


# ==========================================
# PERMISO, FRENO Y MEMORIALES DE ANTES
# ==========================================
def prueba_permiso():
    main = s.montar()
    c, ids = s.cliente(), s.de_familia(plan="premium")
    for ruta in TODAS:
        for headers in ({}, {"x-family-pin": "9999"}):
            r = sube(c, ruta, ids, _cuerpo(ruta), headers=headers)
            assert r.status_code == 403, (ruta, r.status_code)
        r = sube(c, ruta, types.SimpleNamespace(identificador="no-existe"), _cuerpo(ruta))
        assert r.status_code == 404 and r.json()["detail"] == "No encontramos este homenaje.", r.text
        # Los dos fallos cuentan para el freno de la clave: se olvidan para seguir con la otra ruta.
        main.limpiar_intentos(types.SimpleNamespace(headers={}, client=types.SimpleNamespace(host="testclient")), f"pin:{ids.identificador}")
    assert not s.llegadas
    c.cookies.set("admin_session", main._firmar_cookie({"role": "admin"}))
    assert sube(c, "subir_fotos", ids, s.foto(), headers={}).status_code == 200


def prueba_freno_por_conexion():
    main = s.montar()
    c, ids, antes = s.cliente(), s.de_familia(), s.de_antes()
    casa = lambda n: dict(ENTRA, **{"cf-connecting-ip": f"2800:e2:1:22{n:02x}::{n + 1}"})
    with base.cambia(main, TOPE_FOTOS_HORA=5):
        for n in range(5):          # cinco aparatos de la misma casa, en redes distintas de su /56
            assert sube(c, "subir_fotos", ids, s.foto(semilla=n), headers=casa(n)).status_code == 200, n
        r = sube(c, "subir_fotos", ids, s.foto(semilla=6), headers=casa(9))
        assert r.status_code == 429 and r.json()["detail"] == (
            "Se han subido muchas fotos desde esta conexión. Lo demás está guardado. Inténtalo en una hora."), r.text
        otra = dict(ENTRA, **{"cf-connecting-ip": "2800:e2:1:2300::1"})
        assert sube(c, "subir_fotos", ids, s.foto(semilla=7), headers=otra).status_code == 200
        v4 = dict(ENTRA, **{"cf-connecting-ip": "190.1.2.3"})
        r = sube(c, "subir_fotos", antes, *[s.foto(200, 100, semilla=n) for n in range(8)], headers=v4)
        assert r.status_code == 200 and len(r.json()["fotos"]) == 8, r.text      # el envío que empieza, termina
        for ruta in TODAS:
            assert sube(c, ruta, antes, _cuerpo(ruta), headers=v4).status_code == 429, ruta


def prueba_memoriales_de_antes():
    """Sin tope, sin cupos, en su carpeta de siempre, y con la cuenta de Memoria Viva."""
    c, ids = s.cliente(), s.de_antes()
    s.llena(ids.id, 200)
    antes = base.fila(ids.id)
    r = sube(c, "subir_fotos", ids, *[s.foto(semilla=n) for n in range(6)])
    assert r.status_code == 200 and len(r.json()["fotos"]) == 6 and r.json()["fallaron"] == 0, r.text
    assert all(x[0].startswith(f"memoriales/{ids.identificador}/galeria/") for x in s.llegadas), s.llegadas[0][0]
    despues = base.fila(ids.id)
    assert len(s.galeria(ids.id)) == 206 and (despues.interacciones_hoy or 0) == (antes.interacciones_hoy or 0) + 1
    assert despues.ultima_edicion == antes.ultima_edicion and despues.estado == antes.estado and s.cupos() == NADA
    assert sube(c, "cambiar_foto_portada", ids, *[s.foto(semilla=n) for n in range(4)]).status_code == 200


def prueba_familia_anota_la_edicion():
    import datetime
    hace_un_mes = datetime.datetime.utcnow() - datetime.timedelta(days=30)
    c = s.cliente()
    for ruta in TODAS:
        ids = s.de_familia(plan="premium", ultima_edicion=hace_un_mes)
        assert sube(c, ruta, ids, _cuerpo(ruta)).status_code == 200
        p = base.fila(ids.id)
        assert datetime.datetime.utcnow() - p.ultima_edicion < datetime.timedelta(minutes=1), ruta
        assert not p.interacciones_hoy, ruta


def prueba_se_cae_a_mitad_de_la_galeria():
    c, ids = s.cliente(), s.de_antes()

    def falla(cual, *a):
        if cual >= 3:
            raise RuntimeError("se cayó la nube")
    s.al_subir[0] = falla
    r = sube(c, "subir_fotos", ids, *[s.foto(semilla=n) for n in range(6)])
    assert r.status_code == 200 and len(r.json()["fotos"]) == 2 and r.json()["fallaron"] == 4, r.text
    assert len(s.llegadas) == 3 and len(s.galeria(ids.id)) == 2
    r = sube(c, "subir_fotos", ids, s.foto(semilla=8))
    assert r.status_code == 500 and r.json()["detail"] == "No pudimos guardar la foto. Inténtalo otra vez.", r.text


def prueba_lleno_a_mitad_del_envio():
    c, ids = s.cliente(), s.de_familia()
    s.llena(ids.id, 28)
    r = sube(c, "subir_fotos", ids, *[s.foto(semilla=n) for n in range(4)])
    assert r.status_code == 200 and len(r.json()["fotos"]) == 2 and r.json()["fallaron"] == 2, r.text
    assert len(s.galeria(ids.id)) == 30 and len(nube.archivos) == 30 and s.cupos() == {"crear": 1, "foto": 1, "foto_mes": 1}, s.cupos()


if __name__ == "__main__":
    sys.exit(s.corre(sys.modules[__name__]))
