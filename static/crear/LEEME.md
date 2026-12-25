# Lo que comparten las pantallas de crear

Cuatro archivos sin librerías. Cada página los pide en este orden y con su versión, para que nadie se quede con uno viejo:

    <link rel="stylesheet" href="/static/crear/comun.css?v={{ version_estatica('crear/comun.css') }}">
    <script src="/static/crear/fechas.js?v={{ version_estatica('crear/fechas.js') }}"></script>
    <script src="/static/crear/comun.js?v={{ version_estatica('crear/comun.js') }}"></script>
    <script src="/static/crear/foto.js?v={{ version_estatica('crear/foto.js') }}"></script>

`foto.js` necesita `comun.js` antes. `fechas.js` no necesita a nadie. Pensados para Safari 13.4 y Chrome 80 en adelante.

## comun.css
Todo va dentro de `.crear`, así que no toca la portada ni el homenaje. La página nueva usa `<body class="crear">` y `<main class="pagina">`; una ventana dentro del homenaje lleva `crear` en su propia caja.
Clases:
- Botones: `btn` con `btn-gold`, `btn-secondary` o `btn-texto`; `btn-chico` lo baja a 48 px.
- Campos: `campo`, `dia-mes`, `casilla` (y `falta`), `opciones` con `opcion`, `clave`.
- Avisos: `error` (vacío no se ve), `estado`, `p.nota`, `mensaje`.
- Foto: `circulo` (el tamaño va en `--foto`), `encuadre`, `mandos`, `miniaturas` (`li` con `img` y `button`).
- Otros: `lista` y `fila-lista`, `fija` (y `pegada`), `velo` con `panel`, `solo-lectores`, `junto`.

El homenaje tiene cinco colores: allá se cambian `--acento`, `--acento-toque`, `--acento-texto`, `--sobre-acento` y, si hace falta, `--capa`, `--borde`, `--hueco`, `--aviso`, `--aviso-fondo` y `--cierra`.

## fechas.js: `Fechas`
- `arma({nacio:{dia,mes,anio}, fallecio:{dia,mes,anio}})` da el texto que se guarda (59 letras o menos).
- `parte(texto)` lo devuelve en números, o `null` si no lo entiende: ahí se muestra el texto tal cual y no se pisa.
- `revisa({nacio, fallecio})` recibe lo que la persona escribió. Contesta `null` o `{cual, campo, texto, propone}`; la página dibuja los botones.
- `pinta(nodo, texto)` lo escribe sin partir una fecha entre dos renglones.

## comun.js: `Comun`, `Ventana`, `Aparato`
- `await Comun.pide(ruta, {metodo, datos, formulario, encabezados, limite, alLento, corta})` contesta `{codigo, datos, homenaje}`. Si no sale bien, falla con `.codigo` (0 sin señal, -1 si lo cortó la página), `.texto` para mostrar y `.homenaje`. Si el servidor dice cuánto esperar, espera y repite solo. `homenaje` trae la dirección nueva cuando cambió.
- `Comun.nodo('button.btn', {atributos}, hijos)`, `Comun.boton(texto, clases, alTocar)`: todo texto entra como texto, nunca como HTML.
- `Comun.falla(campo, caja, texto, botones)` y `Comun.calla(campo, caja)`: el aviso y su lectura en voz alta.
- `Comun.enviar(mensaje, {publico, titulo})` abre la hoja de compartir o una ventana con «Copiar el mensaje». Sin `publico` no sale «Abrir WhatsApp». Para armar el mensaje: `mensajeHomenaje(nombre, enlace)` y `mensajePrivado(nombre, enlace, clave)`.
- `await Ventana.abre(velo, {foco, alCerrar})` contesta al cerrar, con lo que se le dio a `Ventana.cierra(valor)`, o `null`. Antes de cambiar de página o abrir otra: `await Ventana.cierra()`. Si ya se está cerrando, espera a que termine. También `Ventana.pregunta(titulo, texto, [{texto, valor, clase}])` y `Ventana.muestra(titulo, hijos)`.
- `Aparato.dice('Quedó guardado en este aparato.')` pone celular, tableta o computador, con su género.

## foto.js: `Foto`
    Foto.escoge({varias, camara}, async archivos => {
      const foto = await Foto.lee(archivos[0]);          // enderezada y de 1600 por el lado largo; si no sirve, falla con .texto
      if (!foto.talCual) Foto.pon(circulo, foto, Foto.recorteInicial(foto));
    });
- `talCual` es una foto que el celular no pudo abrir (HEIC en Android, por ejemplo): no hay qué mostrar ni acomodar. Se manda como está y decide el servidor.
- Un JPG o PNG de menos de 4 MB que no abre, o que abre en blanco porque llegó a medias, no entra: falla con «No pudimos abrir esa foto. Prueba con otra.». Prometer que se guardó sería mentira.
- `Foto.leeVarias(archivos, {}, alIr)` contesta `{fotos, fallaron, texto}`. Pasar `fallaron` a la cola para que el conteo final lo diga.
- `Foto.encuadre(caja, foto, {recorte, mandos})` deja acomodarla con dedo, ratón, flechas, `+`, `-` y botones. Contesta `{recorte(), pon(r), quita()}`; llamar `quita()` al cerrar.
- `Foto.recorta(foto, recorte)` da el cuadrado que se guarda. `Foto.arrastre(zona, alSoltar)` recibe fotos en computador. `Foto.suelta(foto)` devuelve la memoria.

La cola manda de a una y sobrevive a cerrar la página:

    Foto.cola.alCambiar(e => { if (e.texto) estado.textContent = e.texto; });
    await Foto.cola.pon(registro, 'galeria', leidas.fotos, {identificador, fallaron: leidas.fallaron});
    Foto.cola.reanuda(registro, identificador);           // al abrir la página

- `registro` es el nombre que la página le da a ese homenaje en el celular; no cambia aunque cambie la dirección.
- Clases: `perfil`, `portada`, `familiar`, `galeria`.
- `e.que`: `enviando`, `guardada`, `sin-senal`, `fallo` (esa foto no sirve; ya salió de la cola), `error` y `cupo` (botón en `e.boton`; al tocarlo, `Foto.cola.intenta(registro)`), `sobran`, `sin-permiso`, `quitada`, `direccion` (llegó la nueva en `e.identificador`: corregir el registro), `termino`.
- Antes de reanudar la galería: `Foto.cola.tope(registro, cuantasCaben, tope)`.
- En homenajes con clave: `Foto.cola.encabezados = identificador => ({'X-Family-Pin': clave})`.
- Al borrar el homenaje: `Foto.cola.olvida(registro)`. `Foto.cola.guarda()` es `false` si el navegador no deja guardar; ahí la cola dura lo que dure la página abierta.

# La guía y el asistente
`templates/crear.html` es un pedazo: `index.html` lo incluye de último, como hijo directo de `body`. Él mismo pide todo lo de esta carpeta con su versión, así que la portada no vuelve a pedir `comun.js` ni los demás. Necesita `window.LEGADOS` y el botón con el que se entra.

## Lo que debe hacer la portada
- Los botones de crear son enlaces: `<a href="/crear" onclick="Crear.empieza(this);return false">`. Con red lenta se pueden tocar antes de que `Crear` exista; así el navegador va solo a `/crear`.
- `data-crear-tarjeta` en el elemento de donde crece la guía. Sin él, la guía entra con un fundido.
- Los enlaces hacia el homenaje llevan `#como-visita`, `#cambiar` o `#permiso`: el homenaje abre ahí lo que toca.

## `window.Crear`
- `empieza(origen)`: guía la primera vez, o la pregunta «Ya empezaste…» si hay uno a medias. Con varios a medias avisa `{que:'lista'}` y la portada lleva a su lista.
- `guia(origen, volverA)`: `volverA` es vacío, `'seguir'`, `'lista'` o el identificador del homenaje desde donde se abrió.
- `asistente(origen, paso, identificador)`: abre en esa pregunta; sin `paso`, en la que iba. `precio(origen)` y `quitar(origen, identificador)` abren sus ventanas.
- `lista()`: los de este aparato, con `nombre`, `foto`, `url`, `paso`, `estado`, `guardado` (`'todo'`, `'falta'` o `'solo-aqui'`) y `renglon`, el texto que se pinta. `hayLocal()` dice si hay alguno.
- `alCambiar(fn)`: `cerrado`, `lista`, `quitado` y `borrado` (con `identificador` y `texto`), y los avisos de `Registro` y de la cola de fotos (`foto: true`).
- `listo`: ya llegaron los archivos. Antes de eso, tocar un botón dice «Abriendo…»; a los 8 segundos explica la demora; a los 30 sin que llegue nada, ofrece intentar otra vez. Un archivo que falló se pide con `&r=1`: Chrome guarda el fracaso y lo repetiría.

## Quién hace qué
- `registro.js`, `Registro`: lo escrito, en `legados_borradores_v2`, y la cola hacia el servidor. `reg` es el nombre del homenaje en el aparato y no cambia; el identificador sí puede cambiar. `cambia(reg, fn)` guarda en el aparato, `pon(reg, grupo, valores)` guarda y manda, `aMedias(reg, cual, valores)` guarda sin mandar, `trae(reg)` pide lo del servidor sin pisar lo que falta por enviar. `alCambiar` avisa: `guardando`, `guardado`, `lenta`, `sin-senal`, `error`, `falla`, `cupo`, `cerrada`, `sin-galleta`, `sin-permiso`, `no-existe`, `quitado`, `cambio`, `direccion`, `traido`.
- `asistente.js`: qué se ve, la dirección, el botón atrás y la línea de estado. `preguntas.js`, `Preguntas.vistas`: cada pregunta es una función que devuelve título, cuerpo y qué hacer al aceptar.
- `guia.js`, `Guia`: las cinco escenas. `ventanas.js`, `Ventanas`: precio, ayuda, enviar, quitar y los avisos. `palabras.js`, `Palabras.clave()`: claves fáciles de copiar a mano.
- `tarjeta.js`, `Tarjeta`: la tarjeta que se va llenando. `pinta(hoja, {nombre, fechas, frase, historia, foto, recorte})`, `crece`, `calza` y `mideFijas()`.

## Cosas que no se notan leyendo
- `fija` puede ser el mismo botón o una caja que lo envuelve. `mideFijas()` la mide en `relative`: en `static`, Safari pinta el fondo estirado hasta el borde.
- `.crear` usa `overflow-x: clip`. Donde no existe (Chrome 80 a 89, Safari 13 a 15), la tarjeta aparece en su sitio en vez de viajar.
- `foto-puesta entera` es la foto sin recortar movida con `transform`; sin `entera`, la que ya viene recortada del servidor.
