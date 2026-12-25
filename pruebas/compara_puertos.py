"""44, con los dos sitios enteros: el código que está publicado contra el de esta carpeta.

    python pruebas/compara_puertos.py bases <vieja.db> <nueva.db>    deja dos copias iguales de la base de prueba
    python pruebas/compara_puertos.py http://127.0.0.1:8859 http://127.0.0.1:8860 <vieja.db> <nueva.db>

prueba_de_antes.py compara main.py con las piezas nuevas alrededor. Aquí cada uno corre con todas
las suyas (database.py, arbol.py, notificaciones.py y plantillas), en su propio servidor y sobre su
copia de la misma base, y las peticiones van por la red como las manda la página. Un memorial con
PIN 1234, otro con PIN 0000, y cada petición sin permiso, con el PIN, con uno malo y con el panel.
"""
import base64
import datetime
import difflib
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import sys
import time

import httpx

AQUI = os.path.dirname(os.path.abspath(__file__))
DE_PRUEBA = os.path.normpath(os.path.join(AQUI, "..", "..", "..", "S", "rev_rep_fam.antes_formulario.db"))
PINES = {"replica": "1234", "raro": "0000", "arbol_duarte": "0000"}


def bases(*rutas):
    for ruta in rutas:
        with open(DE_PRUEBA, "rb") as de, open(ruta, "wb") as a:
            a.write(de.read())
        with sqlite3.connect(ruta) as c:
            for cual, pin in PINES.items():      # en claro, como quedaron los de antes: cada sitio los pasa a huella al arrancar
                c.execute("UPDATE perfiles SET pin_familia=?, pin_hash='' WHERE identificador=?", (pin, cual))
            c.execute("UPDATE perfiles SET contacto_nombre='Marta', contacto_telefono='300 123 4567', notas_internas='una nota', "
                      "mapa_privacidad='familia', mapa_direccion='Vereda El Salto' WHERE identificador='replica'")
            c.execute("UPDATE perfiles SET estado_pago='pagado', mapa_lat='6.1', mapa_lng='-73.1' WHERE identificador='raro'")
        c.close()


def galleta_del_panel(secreto="prueba"):
    """La misma que firman los dos (main._firmar_cookie), con la clave de arranca.sh."""
    dentro = base64.urlsafe_b64encode(json.dumps({"role": "admin", "t": int(time.time())}).encode()).decode()
    return f"{dentro}.{hmac.new(secreto.encode(), dentro.encode(), hashlib.sha256).hexdigest()}"


def foto(color=(120, 80, 60), ancho=900, alto=600, formato="JPEG"):
    from PIL import Image
    salida = io.BytesIO()
    Image.new("RGB", (ancho, alto), color).save(salida, formato)
    return salida.getvalue()


# ==========================================
# LO QUE SE COMPARA DE UNA RESPUESTA
# ==========================================
ENCABEZADOS = ("content-type", "content-disposition", "location", "retry-after", "cache-control", "x-robots-tag", "allow")
CORRE = (
    (re.compile(r"/f\d{10,}_\d+\b"), "/UNA"),
    (re.compile(r"\d{4}-\d\d-\d\d_\d{4}\b"), "FECHA"),
    (re.compile(r"pbkdf2\$\d+\$\w+\$\w+"), "HUELLA"),
    (re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?"), "FECHA"),
    (re.compile(r"127\.0\.0\.1:\d+"), "AQUI"),
)


def _limpio(texto):
    for que, por in CORRE:
        texto = que.sub(por, texto)
    return texto


def lo_que_dijo(r):
    tipo = r.headers.get("content-type", "")
    if not r.content:       # HEAD
        cuerpo = ""
    elif "json" in tipo:
        cuerpo = json.loads(_limpio(json.dumps(r.json(), ensure_ascii=False)))
    elif tipo.startswith("text/"):
        cuerpo = _limpio(r.text)
    else:
        cuerpo = r.content[:4].hex()
    galletas = sorted(re.sub(r"^([^=]+)=[^;]*", r"\1=…", re.sub(r"expires=[^;]*", "expires=…", g)) for g in r.headers.get_list("set-cookie"))
    return {"codigo": r.status_code, "cuerpo": cuerpo, "galletas": galletas,
            "encabezados": {n: _limpio(r.headers[n]) for n in ENCABEZADOS if n in r.headers}}


# ==========================================
# EL RECORRIDO
# ==========================================
def recorrido(cual, numeros):
    """(nota, método, dirección, lo que se manda), en el orden en que lo haría una familia."""
    n, otro = numeros[cual], numeros["replica" if cual != "replica" else "raro"]
    texto = {"nombre": "Marta Díaz", "relacion": "Hija"}
    pasos = [
        ("la portada", "GET", "/", {}), ("la página", "GET", f"/perfil/{cual}", {}), ("otra vez", "GET", f"/perfil/{cual}", {}),
        ("con barra", "GET", f"/perfil/{cual}/", {}), ("en mayúsculas", "GET", f"/perfil/{cual.upper()}", {}),
        ("cabecera", "HEAD", f"/perfil/{cual}", {}), ("al revés", "POST", f"/perfil/{cual}", {}),
        ("el PIN en vacío", "POST", f"/api/verificar_pin/{cual}", {"json": {"pin": ""}}),
        ("sin PIN", "POST", f"/api/verificar_pin/{cual}", {"json": {}}),
        ("el código", "GET", f"/generar_qr/{cual}", {}),
        ("el árbol", "GET", f"/api/arbol/{cual}", {}), ("los familiares", "GET", f"/api/familiares/{cual}", {}),
        ("el cuadro", "GET", f"/arbol/{cual}/cuadro", {}), ("cómo queda", "GET", f"/api/cuadro/{cual}/vista", {}),
        ("dónde queda", "GET", f"/api/mapa_coords/{cual}", {}), ("las velas", "GET", f"/api/velas_muro/{cual}", {}),
        ("un recuerdo", "POST", f"/dejar_mensaje/{cual}", {"json": {"autor": "Ana <b>R</b>", "texto": "Con cariño & \"siempre\"\n\notra línea"}}),
        ("recuerdo largo", "POST", f"/dejar_mensaje/{cual}", {"json": {"autor": "A" * 70, "texto": "palabra " * 400}}),
        ("recuerdo sin texto", "POST", f"/dejar_mensaje/{cual}", {"json": {"autor": "Ana"}}),
        ("una vela", "POST", f"/api/encender_vela/{cual}", {}),
        ("vela con nombre", "POST", f"/api/velas_muro/{cual}", {"json": {"nombre": "Luis", "mensaje": "Una luz", "duracion_horas": 24}}),
        ("vela rara", "POST", f"/api/velas_muro/{cual}", {"json": {"nombre": "", "mensaje": "", "duracion_horas": -3}}),
        ("un recuerdo de vida", "POST", f"/agregar_momento/{cual}", {"json": {"anio": "1975", "titulo": "La casa", "descripcion": "Con patio"}}),
        ("un familiar", "POST", f"/api/familiar/{cual}", {"json": dict(texto, orden=0, foto_url="", memorial_id=n["otro"])}),
        ("un familiar a medias", "POST", f"/api/familiar/{cual}", {"json": {"nombre": "Solo"}}),
        ("familiar hijo de otro homenaje", "POST", f"/api/familiar/{cual}", {"json": dict(texto, nombre="Ajeno", padre_id=otro["familiar"])}),
        ("los textos", "PUT", f"/editar_perfil/{cual}", {"json": {
            "identificador": cual, "nombre": "Manuel José Duarte", "fechas": "1954 al 2020", "biografia": "Dos\n\npárrafos.", "esposa": "Rosa",
            "hijos": "Ana, Luis", "cancion_favorita": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "juego_favorito": "Tejo", "en_memoria_de": "Todos"}}),
        ("textos a medias", "PUT", f"/editar_perfil/{cual}", {"json": {"identificador": cual, "nombre": "Manuel José Duarte", "fechas": "", "biografia": ""}}),
        ("sin nombre", "PUT", f"/editar_perfil/{cual}", {"json": {"identificador": cual}}),
        ("un color", "PUT", f"/api/tema/{cual}", {"json": {"tema": "bosque"}}), ("un color raro", "PUT", f"/api/tema/{cual}", {"json": {"tema": "x"}}),
        ("el lugar", "PUT", f"/api/mapa/{cual}", {"json": {"lat": "6.44", "lng": "-73.33", "direccion": "Vereda", "descripcion": "Al fondo", "privacidad": "familia"}}),
        ("lugar raro", "PUT", f"/api/mapa/{cual}", {"json": {"lat": "norte", "lng": "sur"}}),
        ("dónde queda, ya puesto", "GET", f"/api/mapa_coords/{cual}", {}),
        ("la foto principal", "POST", f"/cambiar_foto_perfil/{cual}", {"files": [("archivo", ("a.jpg", foto(), "image/jpeg"))]}),
        ("la foto principal, en PNG", "POST", f"/cambiar_foto_perfil/{cual}", {"files": [("archivo", ("a.png", foto(formato="PNG"), "image/png"))]}),
        ("un video de foto principal", "POST", f"/cambiar_foto_perfil/{cual}", {"files": [("archivo", ("a.mp4", b"\0\0\0\x18ftypisom\0\0\2\0isomiso2" + b"v" * 5000, "video/mp4"))]}),
        ("las portadas", "POST", f"/cambiar_foto_portada/{cual}", {"files": [("archivos", (f"{i}.jpg", foto((i * 40, 90, 90)), "image/jpeg")) for i in range(4)]}),
        ("un video de portada", "POST", f"/cambiar_foto_portada/{cual}", {"files": [("archivos", ("a.mp4", b"\0\0\0\x18ftypisom\0\0\2\0isomiso2" + b"v" * 6000, "video/mp4"))]}),
        ("dos fotos", "POST", f"/subir_fotos/{cual}", {"files": [("archivos", (f"{i}.jpg", foto((90, i * 50, 30)), "image/jpeg")) for i in range(2)]}),
        ("sin fotos", "POST", f"/subir_fotos/{cual}", {}),
        ("la voz", "POST", f"/subir_audio_voz/{cual}", {"files": [("archivo", ("v.mp3", b"ID3\3\0\0\0\0\0\0" + b"a" * 9000, "audio/mpeg"))]}),
        ("la foto de un familiar", "POST", f"/api/familiar/foto/{cual}", {"files": [("archivo", ("a.jpg", foto((9, 9, 200)), "image/jpeg"))]}),
        ("me gusta una foto", "POST", f"/api/likear_foto/{n['foto']}", {}), ("otra vez me gusta", "POST", f"/api/likear_foto/{n['foto']}", {}),
        ("un comentario", "POST", f"/api/comentar_foto/{n['foto']}", {"json": {"texto": "Qué bonita. " * 20}}),
        ("comentario vacío", "POST", f"/api/comentar_foto/{n['foto']}", {"json": {"texto": ""}}),
        ("me gusta un recuerdo", "POST", f"/likear_mensaje/{n['mensaje']}", {}),
        ("cambiar un recuerdo de vida", "PUT", f"/editar_momento/{n['momento']}", {"json": {"anio": "12 de mayo de 1980", "titulo": "Otra", "descripcion": ""}}),
        ("cambiar un familiar", "PUT", f"/api/familiar/{n['familiar']}", {"json": dict(texto, nombre="Corregida", nota="Vive lejos")}),
        ("biografía", "POST", "/api/generar_biografia", {"json": {"identificador": cual, "datos_clave": "Sembraba café"}}),
        ("mensaje", "POST", "/api/generar_homenaje", {"json": {"identificador": cual, "perfil_nombre": "Manuel", "parentezco_o_anecdota": "Mi tío"}}),
        ("del panel: estadísticas", "GET", "/api/admin/estadisticas", {}), ("del panel: moderación", "GET", "/api/admin/moderacion", {}),
        ("del panel: respaldo", "GET", "/api/admin/respaldo", {}), ("del panel: avisos", "GET", "/api/admin/estado_avisos", {}),
        ("del panel: gestión", "PUT", f"/api/admin/gestion/{cual}", {"json": {"contacto_nombre": "Marta", "contacto_telefono": "300", "contacto_email": "",
                                                                             "estado_pago": "pagado", "notas_internas": "ya"}}),
        ("del panel: un aviso", "POST", f"/api/admin/probar_aviso/{cual}", {}),
        ("del panel: vela", "DELETE", f"/api/admin/eliminar_vela/{n['vela']}", {}), ("del panel: comentario", "DELETE", f"/api/admin/eliminar_comentario/{n['comentario']}", {}),
        ("quitar una foto", "DELETE", f"/eliminar_foto/{n['foto']}", {}), ("quitarla otra vez", "DELETE", f"/eliminar_foto/{n['foto']}", {}),
        ("quitar un recuerdo", "DELETE", f"/eliminar_mensaje/{n['mensaje']}", {}), ("quitar uno de vida", "DELETE", f"/eliminar_momento/{n['momento']}", {}),
        ("quitar un familiar", "DELETE", f"/api/familiar/{n['familiar']}", {}),
        ("el árbol, al final", "GET", f"/api/arbol/{cual}", {}), ("la página, al final", "GET", f"/perfil/{cual}", {}),
        ("el PIN de antes", "POST", f"/api/verificar_pin/{cual}", {"json": {"pin": PINES.get(cual, "0000")}}),
        ("otro PIN", "POST", f"/api/verificar_pin/{cual}", {"json": {"pin": "9999"}}),
    ]
    return pasos


SUELTOS = [("no existe: página", "GET", "/perfil/nadie", {}), ("no existe: el árbol", "GET", "/api/arbol/nadie", {}),
           ("no existe: recuerdo", "POST", "/dejar_mensaje/nadie", {"json": {"autor": "A", "texto": "B"}}),
           ("no existe: PIN", "POST", "/api/verificar_pin/nadie", {"json": {"pin": "1234"}}),
           ("no existe: foto", "DELETE", "/eliminar_foto/987654", {}), ("una dirección cualquiera", "GET", "/cualquiera", {}),
           ("salud", "GET", "/salud", {}), ("panel", "GET", "/admin/", {}), ("los robots", "GET", "/robots.txt", {}),
           ("documentos", "GET", "/docs", {}), ("documentos 2", "GET", "/redoc", {}), ("documentos 3", "GET", "/openapi.json", {}),
           ("entrar al panel mal", "POST", "/api/admin/login", {"json": {"password": "no es"}}),
           ("entrar al panel", "POST", "/api/admin/login", {"json": {"password": "admin123"}}), ("salir", "POST", "/api/admin/logout", {})]


def numeros_de(ruta):
    """Los números internos que usa cada quien, los mismos en las dos bases. Cada papel gasta los suyos."""
    with sqlite3.connect(ruta) as c:
        fichas = {}
        for cual in list(PINES):
            pid = c.execute("SELECT id FROM perfiles WHERE identificador=?", (cual,)).fetchone()[0]
            fichas[cual] = {t: [r[0] for r in c.execute(f"SELECT id FROM {tabla} WHERE perfil_id=? ORDER BY id", (pid,))] for t, tabla in (
                ("foto", "fotos_galeria"), ("mensaje", "mensajes_recuerdo"), ("momento", "momentos_inolvidables"), ("familiar", "familiares_arbol"), ("vela", "velas_encendidas"))}
            fichas[cual]["comentario"] = [r[0] for r in c.execute("SELECT c.id FROM comentarios_foto c JOIN fotos_galeria f ON f.id=c.foto_id WHERE f.perfil_id=?", (pid,))]
            fichas[cual]["otro"] = "replica" if cual != "replica" else "raro"
    c.close()
    return fichas


def siembra_filas(ruta):
    """A cada memorial que se recorre, de sobra de todo: cada papel borra algo."""
    ahora = datetime.datetime(2026, 12, 1, 15, 0).isoformat(" ")
    with sqlite3.connect(ruta) as c:
        for cual in PINES:
            pid = c.execute("SELECT id FROM perfiles WHERE identificador=?", (cual,)).fetchone()[0]
            for i in range(6):
                foto_id = c.execute("INSERT INTO fotos_galeria (url_foto, perfil_id, likes) VALUES (?,?,0)",
                                    (f"https://res.cloudinary.com/x/image/upload/v1/memoriales/{cual}/galeria/s{i}.jpg", pid)).lastrowid
                c.execute("INSERT INTO comentarios_foto (texto, fecha_creacion, foto_id) VALUES ('Bonita',?,?)", (ahora, foto_id))
                c.execute("INSERT INTO mensajes_recuerdo (autor, texto, likes, fecha_creacion, perfil_id) VALUES ('Luis','Te recordamos',0,?,?)", (ahora, pid))
                c.execute("INSERT INTO momentos_inolvidables (anio, titulo, descripcion, perfil_id) VALUES ('1975','Su casa','',?)", (pid,))
                c.execute("INSERT INTO velas_encendidas (nombre, mensaje, duracion_horas, fecha_encendida, perfil_id) VALUES ('Ana','Luz',24,?,?)", (ahora, pid))
                c.execute("INSERT INTO familiares_arbol (nombre, relacion, foto_url, memorial_id, orden, perfil_id) VALUES (?,'Hijo','','',?,?)", (f"Hijo {i}", i, pid))
    c.close()


PAPELES = ("visita", "con el PIN", "PIN malo", "panel")


def recorre(direccion, fichas):
    dichos, turno = [], [0]
    galleta = galleta_del_panel()
    for cual, pin in PINES.items():
        for i, papel in enumerate(PAPELES):
            mios = {c: {k: (v if isinstance(v, str) else (v[i % len(v)] if v else 987654)) for k, v in f.items()} for c, f in fichas.items()}
            cliente = httpx.Client(base_url=direccion, timeout=60, follow_redirects=False,
                                   headers={"X-Family-Pin": pin if papel == "con el PIN" else "7777"} if "PIN" in papel else {},
                                   cookies={"admin_session": galleta} if papel == "panel" else {})
            for nota, metodo, camino, mas in recorrido(cual, mios) + (SUELTOS if cual == "replica" else []):
                turno[0] += 1        # cada petición desde otra casa: los frenos se miran aparte
                ip = f"10.{turno[0] // 60000}.{turno[0] // 250 % 250}.{turno[0] % 250 + 1}"
                r = cliente.request(metodo, camino, headers={"CF-Connecting-IP": ip}, **mas)
                dichos.append(dict(lo_que_dijo(r), que=f"{cual}, {papel}: {nota} ({metodo} {re.sub(r'[0-9]{2,}$', 'N', camino)})"))
            cliente.close()
    # Los frenos: PIN malo ocho veces y la buena después; 12 y 35 recuerdos seguidos; cinco velas.
    with httpx.Client(base_url=direccion, timeout=60) as c:
        for i in range(8):
            dichos.append(dict(lo_que_dijo(c.put("/api/tema/raro", json={"tema": "noche"}, headers={"X-Family-Pin": "5555", "CF-Connecting-IP": "11.0.0.1"})), que=f"freno del PIN, intento {i + 1}"))
        dichos.append(dict(lo_que_dijo(c.put("/api/tema/raro", json={"tema": "noche"}, headers={"X-Family-Pin": "0000", "CF-Connecting-IP": "11.0.0.1"})), que="freno del PIN, la buena"))
        dichos.append(dict(lo_que_dijo(c.put("/api/tema/raro", json={"tema": "noche"}, headers={"X-Family-Pin": "0000", "CF-Connecting-IP": "11.0.0.2"})), que="freno del PIN, desde otra casa"))
        for i in range(12):
            r = c.post("/dejar_mensaje/raro", json={"autor": "A", "texto": "B"}, headers={"CF-Connecting-IP": "11.0.0.3"})
        dichos.append(dict(lo_que_dijo(r), que="freno: 12 recuerdos en un minuto"))
        for i in range(7):
            r = c.post("/api/encender_vela/raro", headers={"CF-Connecting-IP": "11.0.0.4"})
        dichos.append(dict(lo_que_dijo(r), que="freno: 7 velas en un minuto"))
        dichos.append(dict(lo_que_dijo(c.put("/api/tema/raro", json={"tema": "noche"}, headers={"X-Family-Pin": "0000", "Origin": "https://otra.example", "CF-Connecting-IP": "11.0.0.5"})), que="cambio pedido desde otra página"))
    return dichos


def la_base(ruta):
    tablas = {}
    with sqlite3.connect(ruta) as c:
        c.row_factory = sqlite3.Row
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'").fetchall():
            llaves = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
            if "id" in llaves:
                tablas[t] = {r["id"]: {k: (_limpio(r[k]) if isinstance(r[k], str) else r[k]) for k in llaves} for r in c.execute(f"SELECT * FROM {t}")}
    c.close()
    return tablas


def diferencias(uno, dos, donde=""):
    """Todas, no solo la primera: [(dónde, antes, hoy)]. Las listas de filas iguales en todo salvo un campo dan una sola."""
    if uno == dos:
        return []
    if isinstance(uno, dict) and isinstance(dos, dict):
        return [d for k in list(uno) + [k for k in dos if k not in uno] for d in (
            diferencias(uno[k], dos[k], f"{donde}.{k}") if k in uno and k in dos else [(f"{donde}.{k}", uno.get(k, "(no venía)"), dos.get(k, "(ya no viene)"))])]
    if isinstance(uno, list) and isinstance(dos, list) and len(uno) == len(dos):
        return [d for a, b in zip(uno, dos) for d in diferencias(a, b, f"{donde}[]")]
    if isinstance(uno, str) and isinstance(dos, str) and uno.count("\n") > 5:
        cambios = [r for r in difflib.unified_diff(uno.splitlines(), dos.splitlines(), lineterm="", n=0) if not r.startswith(("---", "+++", "@@"))]
        return [(f"{donde}, renglones", "", r.strip()) for r in cambios if r[1:].strip()]
    return [(donde, uno, dos)]


def main(vieja, nueva, base_vieja, base_nueva):
    fichas = numeros_de(base_vieja)
    assert fichas == numeros_de(base_nueva), "las dos bases no empiezan iguales"
    a, b = recorre(vieja, fichas), recorre(nueva, fichas)
    grupos = {}
    for x, y in zip(a, b):
        for k in ("codigo", "cuerpo", "galletas", "encabezados"):
            if x[k] != y[k]:
                nota = re.sub(r"^[^:]*: ", "", x["que"])
                nota = re.sub("|".join(PINES), "X", nota, flags=re.I)
                for donde, uno, dos in diferencias(x[k], y[k], k):
                    clave = (nota, donde, re.sub("|".join(PINES), "X", str(uno))[:160], re.sub("|".join(PINES), "X", str(dos))[:160])
                    grupos.setdefault(clave, []).append(x["que"].split(":")[0])
    print(f"{len(a)} peticiones a cada uno. Distintas en algo: {len(grupos)} clases")
    for (nota, k, uno, dos), quienes in grupos.items():
        print(f"- {nota} [{k}] {len(quienes)} veces: {sorted(set(quienes))[:5]}\n    antes: {uno}\n    hoy:   {dos}")
    t1, t2 = la_base(base_vieja), la_base(base_nueva)
    print("LA BASE")
    for t in sorted(t1):
        faltan, sobran = set(t1[t]) - set(t2.get(t, {})), set(t2.get(t, {})) - set(t1[t])
        columnas = {}
        for i in set(t1[t]) & set(t2.get(t, {})):
            for c, v in t1[t][i].items():
                if t2[t][i].get(c) != v:
                    columnas.setdefault(c, []).append((i, str(v)[:60], str(t2[t][i].get(c))[:60]))
        print(f"  {t}: {len(t1[t])} y {len(t2.get(t, {}))}; solo en la de antes {sorted(faltan)[:8]}, solo en la de hoy {sorted(sobran)[:8]}")
        for c, casos in columnas.items():
            print(f"     {c}: {len(casos)} distintas, por ejemplo {casos[:2]}")
    print("  tablas nuevas:", sorted(set(t2) - set(t1)))


if __name__ == "__main__":
    if sys.argv[1] == "bases":
        bases(*sys.argv[2:])
        [siembra_filas(r) for r in sys.argv[2:]]
    else:
        main(*sys.argv[1:])
