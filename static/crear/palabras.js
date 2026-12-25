/* De aquí salen las dos palabras de la clave de la familia: «girasol canela 27».
   Se dictan por teléfono y se escriben en un papel, y las lee gente de luto. Por eso ninguna lleva tilde ni eñe
   (tampoco están las que la llevan y aquí se verían mal escritas), ninguna pasa de 8 letras, y no hay nombres de persona ni nada triste, religioso, político o que se preste a burla. */
(function (global) {
  'use strict';

  const LISTA = ('girasol canela quebrada clavel geranio begonia amapola gardenia petunia bambu cedro roble ceiba nogal laurel '
    + 'olivo almendro naranjo limonero cafetal platanal maizal trigal pradera sendero vereda camino colina valle llanura '
    + 'laguna cascada arroyo ribera playa arena caracol coral marea brisa verano nube cometa planeta paisaje ladera bosque '
    + 'semilla cosecha huerta parcela finca granero establo corral turpial canario gaviota ardilla conejo tortuga mariposa '
    + 'abeja colmena nido pluma naranja curuba pitaya zapote ciruela durazno manzana fresa aguacate tomate calabaza '
    + 'espinaca lechuga arroz avena trigo vainilla cacao panela miel galleta bizcocho merengue torta postre helado '
    + 'jugo limonada guitarra tiple bandola piano flauta tambor maraca marimba trompeta pasillo bambuco cumbia vals ventana '
    + 'terraza patio portal cocina comedor mesa silla mecedora hamaca cobija ruana sombrero bufanda guante canasta taza jarra '
    + 'plato cuchara tetera molino farol linterna reloj espejo cuadro florero tapete cortina escalera costura bordado tejido '
    + 'ovillo aguja dedal telar pincel acuarela dibujo cuaderno libro revista postal carta barco velero canoa remo faro '
    + 'puerto muelle puente tren carreta maleta mapa viaje paseo enero abril mayo agosto octubre trompo yoyo '
    + 'ajedrez parque columpio feria plaza kiosco mercado tienda taller escuela museo teatro cuento poema letra nieve '
    + 'invierno mirador fuente espuma orilla tejado puerta lana seda pantufla collar pulsera anillo moneda tinaja vasija olla '
    + 'tenedor mantel queso leche arequipe cuajada almendra gelatina piragua sembrado surco espiga tabla madera piedra cesto '
    + 'mochila paraguas abrigo camisa botella vaso frasco sopa ajiaco sancocho empanada helecho musgo palma palmera pino '
    + 'sauce acacia cerezo lunes jueves viernes marzo junio semana baile danza ronda coro').split(' ');

  /* Al azar y parejo: con el resto de una división, unas palabras saldrían más que otras. */
  function alAzar(cuantos) {
    const caja = new Uint32Array(1), tope = Math.floor(4294967296 / cuantos) * cuantos;
    do { crypto.getRandomValues(caja); } while (caja[0] >= tope);
    return caja[0] % cuantos;
  }

  function clave() {
    const una = LISTA[alAzar(LISTA.length)];
    let otra = una, cifras = 69;
    while (otra === una) otra = LISTA[alAzar(LISTA.length)];
    while (cifras === 69) cifras = 10 + alAzar(90);
    return una + ' ' + otra + ' ' + cifras;
  }

  /* 32 hexadecimales: la llave con la que se empieza un homenaje. */
  function llave() {
    const b = new Uint8Array(16);
    crypto.getRandomValues(b);
    return Array.from(b).map(n => (n < 16 ? '0' : '') + n.toString(16)).join('');
  }

  global.Palabras = { clave: clave, llave: llave, lista: LISTA };
})(window);
