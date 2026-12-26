"""PARA PEGAR EN main.py: las cinco rutas de subida, con lo que necesitan. No se importa.

Las pruebas subidas_*.py lo ejecutan dentro de main, así que lo que se probó es este texto.

1. ARRIBA, junto a los otros import (después de `import cuadro`):

       import planes
       import subidas
       from notificaciones import _entero_env
       from subidas import borrar_de_cloudinary, comprimir_imagen, quitar_lugar

2. SE BORRAN de main.py, porque ya viven en subidas.py: `quitar_lugar` (línea 863),
   `comprimir_imagen` (906) y `borrar_de_cloudinary` (929), con su título de la línea 862.
   Después de eso sobran allá `import zlib`, `from PIL import Image, ImageOps` y, si nadie más
   lo usa, `import io`: comprobarlo con grep antes de quitarlos.

3. LAS PIEZAS ASGI, en este orden. La última que se agrega queda por fuera de todas:

       app.add_middleware(AnotaEdicion)
       app.add_middleware(subidas.TopeDePeso)

4. EL BLOQUE A va después de `rate_limit_check` (línea 489) y de `ahora_colombia`.
5. EL BLOQUE B reemplaza desde `# --- SUBIDAS CLOUDINARY` (línea 1122) hasta el final de
   `eliminar_foto` (1228): son cuatro rutas de subida y `eliminar_foto`.
6. EL BLOQUE C reemplaza `subir_foto_familiar` (línea 2119 a 2143).
7. EL BLOQUE D son dos cambios de una línea en `editar_familiar` y `eliminar_familiar`; van
   escritos como comentario, al final.

Usa de main.py: app, database, HTTPException, Request, File, UploadFile, List, Session, Depends,
get_db, run_in_threadpool, ipaddress, time, _rate_store, _ip_cliente,
validar_pin_o_admin, exigir_pin_o_admin, exigir_funcion y registrar_interaccion.
"""

# ======================================================================
# BLOQUE A — después de rate_limit_check
# ======================================================================
TOPE_FOTOS_HORA = max(1, _entero_env("TOPE_FOTOS_HORA", 300))


def _conexion_amplia(request: Request) -> str:
    """Como _ip_cliente, pero en IPv6 agrupa por /56: es lo que recibe una casa entera."""
    ip = _ip_cliente(request)
    try:
        red = ipaddress.ip_network(ip, strict=False)
        return str(red.supernet(new_prefix=56)) if red.version == 6 else ip
    except ValueError:
        return ip


def _freno_de_fotos(request: Request, cuantas: int):
    """300 por hora. Se mira antes de sumar: un envío grande que empieza por debajo pasa entero."""
    clave, ahora = f"{_conexion_amplia(request)}:fotos", time.time()
    recientes = [t for t in _rate_store[clave] if ahora - t < 3600]
    _rate_store[clave] = recientes
    if len(recientes) >= TOPE_FOTOS_HORA:
        raise HTTPException(status_code=429, detail="Se han subido muchas fotos desde esta conexión. "
                                                    "Lo demás está guardado. Inténtalo en una hora.")
    recientes.extend([ahora] * cuantas)


# ======================================================================
# BLOQUE B — reemplaza las cuatro rutas de subida y eliminar_foto
# ======================================================================
# --- SUBIDAS A CLOUDINARY (PROTEGIDAS POR PIN) ---
AQUI_VAN_FOTOS = "Aquí van fotos. Escoge una foto, por favor."


def _quien_sube(request: Request, identificador: str, funcion: str = "") -> dict:
    """Comprueba el permiso y anota lo que hace falta para subir. En otro hilo.

    Cierra la base al terminar: nada de lo que sigue la tiene abierta mientras espera turno."""
    with database.SessionLocal() as db:
        perfil = db.query(database.PerfilDifunto).filter(database.PerfilDifunto.identificador == identificador).first()
        if not perfil: raise HTTPException(status_code=404, detail=subidas.NO_ESTA)
        validar_pin_o_admin(request, perfil)
        if funcion:
            exigir_funcion(request, perfil, funcion)
        familia, plan = (perfil.creado_por or "admin") == "familia", planes.plan_de(perfil)
        return {
            "id": perfil.id, "familia": familia, "pagado": perfil.estado_pago in ("pagado", "cortesia"),
            "carpeta": subidas.carpeta_de(perfil).rstrip("/"),
            "plan": plan, "lleno": _no_cabe_otra(db, perfil),
        }


def _no_cabe_otra(db, perfil) -> str:
    """El texto de lleno, o vacío si todavía cabe. Los memoriales de antes no tienen tope."""
    caben = planes.plan_de(perfil)["fotos"]
    tiene = db.query(database.FotoGaleria).filter(database.FotoGaleria.perfil_id == perfil.id).count()
    if caben is None or tiene < caben:
        return ""
    if tiene > caben:         # lo bajaron de plan: borrar una no abre lugar
        return f"Tienes {tiene} fotos y en este plan caben {caben}. No se borra ninguna, pero no se pueden agregar más."
    return f"Este homenaje ya tiene las {caben} fotos que caben. Puedes borrar una para poner otra."


def _portadas_de_mas(cuantas: int, caben: int):
    if cuantas > caben:
        dice = "Cabe 1 foto." if caben == 1 else f"Caben {caben}."
        raise HTTPException(status_code=400, detail=f"{dice} Quita {cuantas - caben} para seguir.")


@app.post("/cambiar_foto_perfil/{identificador}")
async def cambiar_foto_perfil(identificador: str, request: Request, archivo: UploadFile = File(...)):
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _freno_de_fotos(request, 1)
    if quien["familia"] and await subidas.es_video(archivo):
        raise HTTPException(status_code=400, detail=AQUI_VAN_FOTOS)
    carpeta = quien["carpeta"] + "/perfiles"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=not quien["familia"], hasta=hasta)

            def anotar(db, perfil):
                vieja, perfil.foto_perfil = perfil.foto_perfil, guardada["url"]
                return {"mensaje": "Medio de perfil actualizado", "url": guardada["url"]}, [vieja]

            return await subidas.asentar(quien, [guardada], anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la foto de perfil: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


@app.post("/cambiar_foto_portada/{identificador}")
async def cambiar_foto_portada(identificador: str, request: Request, archivos: List[UploadFile] = File(...)):
    """Reemplaza todas las portadas. Todas o ninguna: si una falla, quedan las que estaban."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _portadas_de_mas(len(archivos), quien["plan"]["portadas"])
    _freno_de_fotos(request, len(archivos))
    deja_video = "video_portada" in quien["plan"]["funciones"]
    if not deja_video:
        for archivo in archivos:
            if await subidas.es_video(archivo):
                raise HTTPException(status_code=400, detail=AQUI_VAN_FOTOS)
    carpeta, guardadas = quien["carpeta"] + "/portadas", []
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            try:
                for n, archivo in enumerate(archivos):
                    guardada = await subidas.guardar_foto(
                        archivo, carpeta, quien, deja_video=deja_video, hasta=None if n else hasta)
                    if guardada["public_id"] in [g["public_id"] for g in guardadas]:
                        await subidas.deshacer(quien, guardada)     # la misma, dos veces en este envío
                    else:
                        guardadas.append(guardada)
            except Exception:
                for guardada in guardadas:
                    await subidas.deshacer(quien, guardada)
                raise

            def anotar(db, perfil):
                urls = [g["url"] for g in guardadas]
                _portadas_de_mas(len(urls), planes.plan_de(perfil)["portadas"])
                viejas, perfil.foto_portada = (perfil.foto_portada or "").split(","), ",".join(urls)
                return {"mensaje": "Portadas actualizadas", "urls": urls}, viejas

            return await subidas.asentar(quien, guardadas, anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en las portadas: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


@app.post("/subir_fotos/{identificador}")
async def subir_fotos(identificador: str, request: Request, archivos: List[UploadFile] = File(...)):
    """Agrega a la galería. Lo que alcanzó a guardarse se queda, aunque falle otra."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    carpeta = quien["carpeta"] + "/galeria"
    if quien["lleno"]:
        # La que ya está guardada y se repite por mala señal no necesita lugar.
        for archivo in archivos:
            if not await subidas.repetida(archivo, carpeta, quien):
                raise HTTPException(status_code=400, detail=quien["lleno"])
    _freno_de_fotos(request, len(archivos))
    fotos, fallaron, fallo = [], 0, None

    def anotar(guardada):
        def en_la_galeria(db, perfil):
            Foto = database.FotoGaleria
            foto = next((f for f in db.query(Foto).filter(Foto.perfil_id == perfil.id)
                         if subidas.es_el_mismo(f.url_foto, guardada["public_id"])), None)
            if foto is None:
                lleno = _no_cabe_otra(db, perfil)       # con el plan y las fotos de este momento
                if lleno:
                    raise HTTPException(status_code=400, detail=lleno)
                foto = Foto(url_foto=guardada["url"], perfil_id=perfil.id)
                db.add(foto)
                db.flush()
            return {"id": foto.id, "url": foto.url_foto}, []
        return en_la_galeria

    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            for n, archivo in enumerate(archivos):
                try:
                    guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=False, hasta=None if n else hasta)
                    foto = await subidas.asentar(quien, [guardada], anotar(guardada))
                    if foto not in fotos:
                        fotos.append(foto)
                except Exception as e:
                    fallo = e
                    if isinstance(e, HTTPException) and e.status_code == 415:
                        fallaron += 1                   # esa no sirve; las otras sí pueden servir
                        continue
                    fallaron += len(archivos) - n       # la nube, la base o los turnos: seguir daría lo mismo
                    break
        if not fotos:
            raise fallo
        if not quien["familia"]:
            await run_in_threadpool(_hubo_visita, quien["id"])
        return {"fotos": fotos, "fallaron": fallaron}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la galería: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


def _hubo_visita(perfil_id: int):
    """La cuenta de Memoria Viva, solo en los memoriales de antes. Las fotos ya están guardadas: no las hace fallar."""
    try:
        with database.SessionLocal() as db:
            registrar_interaccion(db.get(database.PerfilDifunto, perfil_id), db)
    except Exception as e:
        print(f"No se pudo anotar la visita: {type(e).__name__}")


@app.post("/subir_audio_voz/{identificador}")
async def subir_audio_voz(identificador: str, request: Request, archivo: UploadFile = File(...)):
    quien = await run_in_threadpool(_quien_sube, request, identificador, "audio")
    _freno_de_fotos(request, 1)
    carpeta = quien["carpeta"] + "/audio"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardado = await subidas.guardar_audio(archivo, carpeta, quien, hasta=hasta)

            def anotar(db, perfil):
                viejo, perfil.audio_voz = perfil.audio_voz, guardado["url"]
                return {"mensaje": "Audio subido correctamente", "url": guardado["url"]}, [viejo]

            return await subidas.asentar(quien, [guardado], anotar)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en el audio: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_AUDIO)


@app.delete("/eliminar_foto/{foto_id}")
def eliminar_foto(foto_id: int, request: Request, db: Session = Depends(get_db)):
    foto = db.query(database.FotoGaleria).filter(database.FotoGaleria.id == foto_id).first()
    if not foto: raise HTTPException(status_code=404)
    exigir_pin_o_admin(request, foto.perfil)
    url = foto.url_foto
    db.delete(foto)
    db.commit()
    # Después de la base, y solo si nadie más la usa: el árbol deja escoger fotos de la galería.
    subidas.borrar_si_nadie_la_usa(url)
    return {"mensaje": "Foto eliminada"}


# ======================================================================
# BLOQUE C — reemplaza subir_foto_familiar
# ======================================================================
@app.post("/api/familiar/foto/{identificador}")
async def subir_foto_familiar(identificador: str, request: Request, archivo: UploadFile = File(...)):
    """Sube la foto de un familiar y devuelve su URL. NO la mete a la galería.

    La galería es la vida del difunto, no un directorio de parientes: si la foto
    de una nieta apareciera entre sus recuerdos, el memorial dejaría de ser suyo.
    Por eso va a su propia carpeta y solo se devuelve el enlace, que el árbol
    guarda en foto_url.

    Existe porque el selector solo ofrecía fotos ya subidas, y las caras de los
    familiares no están ahí: quien arma el árbol las tiene en el teléfono."""
    quien = await run_in_threadpool(_quien_sube, request, identificador)
    _freno_de_fotos(request, 1)
    carpeta = quien["carpeta"] + "/familiares"
    try:
        async with subidas.en_carpeta(carpeta) as hasta:
            guardada = await subidas.guardar_foto(archivo, carpeta, quien, deja_video=False, hasta=hasta)
            # Todavía no es de nadie: aquí solo se comprueba que el homenaje siga.
            respuesta = await subidas.asentar(quien, [guardada], lambda db, perfil: ({"url": guardada["url"]}, []))
            if not guardada["nuevo"]:
                await subidas.deshacer(quien, guardada)     # ya se había subido: no gasta otro cupo
            return respuesta
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error en la foto de un familiar: {type(e).__name__}")
        raise HTTPException(status_code=500, detail=subidas.FALLO_FOTO)


# ======================================================================
# BLOQUE D — la foto que deja un familiar (ES 7.4). Se escribe a mano en las dos rutas
# ======================================================================
# Probado en subidas_fotos.py (prueba_56_foto_que_deja_un_familiar), menos el de la voz: esa ruta no existe todavía.
#
# En editar_familiar, alrededor del commit:
#
#     vieja, carpeta = familiar.foto_url, subidas.carpeta_de(familiar.perfil)
#     _anotar_familiar(db, familiar, datos)
#     db.commit()
#     subidas.borrar_si_nadie_la_usa(vieja, carpeta)     # si no cambió, todavía la usa él y no se borra
#
# En eliminar_familiar, igual: anotar `vieja` y `carpeta` ANTES de db.delete(familiar), y llamar
# a subidas.borrar_si_nadie_la_usa(vieja, carpeta) después de su db.commit().
#
# En DELETE /api/homenajes/{identificador}/voz, después del commit:
#
#     subidas.borrar_si_nadie_la_usa(voz_vieja, subidas.carpeta_de(perfil))
