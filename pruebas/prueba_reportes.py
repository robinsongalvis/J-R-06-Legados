"""Avisar de un problema: no oculta nada, y al dueño le llega."""
import os

import base
import peticiones as p

import creacion
import database
import notificaciones
from base import siembra
from peticiones import dice, limpia_frenos

EN_POSTGRES = os.environ["DATABASE_URL"].startswith("postgres")
BIEN = {"motivo": "burla", "texto": "", "telefono": ""}


def _avisa(cliente, h, **cambios):
    return cliente.post(f"/api/reportar/{h.identificador}", json=dict(BIEN, **cambios))


def _guardados(h):
    with database.SessionLocal() as db:
        return [(a.motivo, a.texto, a.telefono) for a in db.query(database.Reporte).filter(
            database.Reporte.perfil_id == h.id).order_by(database.Reporte.id)]


def prueba_72_avisar_de_un_problema():
    """72. Cada motivo, sin contar qué pasa, cuatro veces el mismo y uno de antes. El homenaje sigue a la vista."""
    m = base.sitio()
    with base.anota_avisos() as avisos:
        for motivo, dice_al_dueno in m.MOTIVOS_DE_AVISO.items():
            limpia_frenos()
            h = siembra("publicado", con_todo=False)
            r = _avisa(base.cliente(), h, motivo=motivo, texto="  Es la foto\nde mi tía. ", telefono=" 311 555 0000 ")
            assert dice(r, 200) == {"recibido": True}
            assert _guardados(h) == [(motivo, "Es la foto\nde mi tía.", "311 555 0000")], _guardados(h)
            (asunto, texto), = avisos
            nombre = base.fila(h.id).nombre
            assert asunto == f"Aviso sobre el homenaje de {nombre}"
            assert texto.split("\n") == [nombre, f"{notificaciones.URL_BASE}/perfil/{h.identificador}", dice_al_dueno,
                                         "Es la foto", "de mi tía.", "Teléfono de quien avisa: 311 555 0000"], texto
            avisos.clear()
            assert base.fila(h.id).estado == "publicado"
            dice(base.cliente().get(f"/perfil/{h.identificador}"), 200)

        limpia_frenos()
        h = siembra("publicado", con_todo=False)
        for texto in ("", " \n ", "\u200b"):
            dice(_avisa(base.cliente(), h, motivo="otro", texto=texto), 400, "Cuéntanos qué pasa, por favor.")
            dice(_avisa(base.cliente(), h, motivo="aparezco", texto=texto), 400,
                 "Cuéntanos en qué foto o en qué parte apareces, por favor.")
        dice(_avisa(base.cliente(), h, motivo="inventado"), 400, "Escoge una de las opciones.")
        dice(_avisa(base.cliente(), h, motivo="otro", texto="a" * 501), 400, "Sobra 1 letra.")
        dice(_avisa(base.cliente(), h, telefono="3" * 35), 400, "Sobran 5 letras.")
        dice(_avisa(base.cliente(), h, sobra="x"), 400, p.GENERAL)
        assert not _guardados(h) and not avisos, "lo que no se recibió no gasta ninguno de los tres"
        for _ in range(3):
            dice(_avisa(base.cliente(), h), 200)
        r = _avisa(base.cliente(), h)
        dice(r, 429, "Ya recibimos tus avisos de hoy. Los vamos a revisar.")
        assert "retry-after" not in r.headers, "la página no lo repite sola"
        assert len(_guardados(h)) == len(avisos) == 3
        dice(_avisa(base.cliente(), siembra("publicado", con_todo=False)), 200)      # otro homenaje sí

        dice(_avisa(base.cliente(), siembra("publicado", familia=False, con_todo=False)), 404, p.NO_ESTA)
        borrador = siembra("borrador", con_todo=False)
        dice(_avisa(base.cliente(), borrador), 404, p.NO_ESTA)
        assert not _guardados(borrador)


def prueba_72_los_topes_del_dia():
    """72. Diez por conexión y cien en todo el sitio. Los del sitio quedan en la base: un reinicio no los olvida."""
    m = base.sitio()
    limpia_frenos()

    def casa(n):
        return {"X-Forwarded-For": f"190.24.{n}.5"}         # cada una, otra conexión
    varios = [siembra("publicado", con_todo=False) for _ in range(4)]
    with base.anota_avisos():
        for i in range(10):
            dice(base.cliente(headers=casa(1)).post(f"/api/reportar/{varios[i % 4].identificador}", json=BIEN), 200)
        dice(base.cliente(headers=casa(1)).post(f"/api/reportar/{varios[3].identificador}", json=BIEN), 429)
        dice(base.cliente(headers=casa(2)).post(f"/api/reportar/{varios[3].identificador}", json=BIEN), 200)

        llevan = creacion.cuanto_va("aviso")
        with base.cambia(m, AVISOS_DEL_SITIO=llevan + 1):
            limpia_frenos()             # como si el sitio se hubiera reiniciado
            dice(base.cliente(headers=casa(3)).post(f"/api/reportar/{varios[0].identificador}", json=BIEN), 200)
            r = base.cliente(headers=casa(4)).post(f"/api/reportar/{varios[0].identificador}", json=BIEN)
            dice(r, 503, "No alcanzó a salir. Inténtalo mañana, o escríbenos por WhatsApp.")
            assert "retry-after" not in r.headers
        assert creacion.cuanto_va("aviso") == llevan + 1
    assert all(base.fila(h.id).estado == "publicado" for h in varios)


def prueba_todo_lo_anterior_en_postgres():
    """Lo mismo contra Postgres, que es el motor del sitio publicado."""
    if not EN_POSTGRES:
        base.en_postgres("prueba_reportes")
