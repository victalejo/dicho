# Medición del 21 y 22 de diciembre de 2026

## 1. La IA escribe el programa

Cada corrida la hizo un agente nuevo (Claude Opus 5.6) que solo recibió el contrato. No usó compilador, ensamblador, Python ni calculadora: quedó registrado todo lo que ejecutó.

| Corrida | Bytes | Entregas | Minutos de la IA | Tokens (miles) |
|---|---|---|---|---|
| salud-1 | 636 | 1 | 6 | 177 |
| salud-2 | 554 | 1 | 7 | 183 |
| salud-3 | 515 | 1 | 8 | 190 |
| puente-1 | 869 | 1 | 30 (a) | 242 |
| puente-2 | 824 | 1 | 16 | 249 |
| puente-3 | 842 | 1 | 15 | 242 |
| estatico-1 | 1.836 | 1 | 28 (a) | 239 |
| estatico-2 | 1.878 | 1 | 16 | 257 |
| estatico-3 | 1.833 | 1 | 14 | 241 |
| buzon-1 (b) | 2.928 | 2 | 61 (a) | 262 |
| buzon-2 | 3.168 | 1 | 62 | 268 |
| buzon-3 | 3.168 | 1 | 43 | 241 |
| reparar-buzon | 2.406 → 2.824 | 1 | 15 | 255 |

(a) El entorno se reinició a mitad y el agente retomó. Se cuenta desde que retomó.

(b) Esta corrida no quedó bien. La primera entrega falló por un caso mal planteado de mi juez, que ya se corrigió, y las dos versiones pasaron después todas sus pruebas. Más tarde el juez escrito por la IA encontró en ambas un error que mi juez no veía: si falta la cabecera `Content-Length` y el cuerpo empieza por `Content-Length: 5`, el programa la toma de ahí y acepta el mensaje. El contrato pide 411. Los otros tres buzones no tienen ese error.

**Primera corrida con la llamada real a Claude Code.** El 22 de diciembre, en un servidor Linux: `salud` salió al primer intento, con 558 bytes y 843 de 843 comprobaciones en el examen. Tomó 8,4 minutos y US$1,29 a precio de API.

Los tokens de la tabla son los que reporta la herramienta por agente, con la entrada incluida. No equivalen a un costo exacto.

## 2. La IA escribe el juez

Cada juez lo escribió un agente nuevo que solo recibió el contrato, las instrucciones y un ejemplo: el contrato y el juez de otro programa. No vio mis jueces de esos contratos ni los binarios. Los cinco se aceptaron en la primera entrega.

| Juez | Minutos de la IA | Tokens (miles) | Comprobaciones, prueba y examen | Dañados que notó la IA | Dañados que notó el mío |
|---|---|---|---|---|---|
| salud | 29 | 224 | 258 y 843 | 99 de 120 | 99 de 120 |
| puente | 51 | 255 | 374 y 498 | 88 de 100 | 87 de 100 |
| estatico | 29 | 230 | 581 y 728 | 73 de 100 | 73 de 100 |
| buzon | 45 | 230 | 524 y 780 | 69 de 80 | 69 de 80 |
| buzon, con refuerzo | 40 más | 310 más | 905 y 1.606 | 69 de 80 | 69 de 80 |

"Dañados" son copias de un binario bueno con un byte cambiado al azar. Los que notan uno y otro son los mismos, salvo uno del puente que solo nota el de la IA. Casi todos los que se escapan caen en bytes que no cambian nada de lo que pide el contrato.

**No rechaza programas buenos.** 120 corridas con semillas distintas sobre 12 binarios buenos: 120 aprobadas, 86.428 comprobaciones. También se probó en Docker, en un servidor Linux.

**Errores conocidos.** Mi primer `buzon.bin` se apartaba del contrato en seis cosas. El primer juez de la IA encontró cuatro y el reforzado cinco. La sexta la deja pasar: el límite de cabeceras está corrido 4 bytes, y el contrato no dice si la línea vacía del final cuenta.

**Errores que nadie había visto:**

- El de `buzon-1`, descrito arriba. Lo encontró el refuerzo.
- Mi primer `buzon.bin` respondía sin cuerpo y sin `Content-Length: 0`.
- Mi primer `estatico.bin` publicaba como página web un archivo llamado `html`, sin punto.

**Árbitro.** Siete desacuerdos de prueba, siete resueltos como se esperaba.

**Qué tomar con cuidado.** Las instrucciones del juez traen una lista general de dónde se esconden los errores, escrita con lo aprendido esa misma noche. Por eso estos cuatro contratos no son una prueba a ciegas. La prueba de verdad es el primer programa de otro tipo.

## 3. El primer programa de principio a fin

El 22 de diciembre, en un servidor Linux, con la llamada real a Claude Code. Solo existía `contratos/monitor/contrato.md`.

| Etapa | Minutos | US$ a precio de API |
|---|---|---|
| Juez | 74 | 11,49 |
| Refuerzo | 71 | 12,03 |
| Programa | 71 | 11,43 |
| Total | 216 | 34,95 |

- El programa salió al primer intento, sin apelaciones: 3.805 bytes, 1.163 de 1.163 comprobaciones y 32 KB de memoria. El contrato pesa 5.496 bytes.
- La respuesta del juez pasó del máximo de tokens y llegó en dos partes. El ciclo la continuó y la unió.
- El refuerzo agregó algo que el contrato no decía: que el programa no se caiga con un disco de tamaño 0.
- Ya prendido con datos reales, se revisó desde otra máquina de la red: 200 pedidos de a 40 a la vez, todos con 200; basura, 400; 9.500 bytes de cabeceras, 431; una conexión quieta se cerró a los 10,9 segundos.
- La página se lee bien en un teléfono y cada dato está junto a su título. Es sencilla: ese contrato no pedía más.

En esta corrida las etapas fueron en fila. Desde la versión 5 el juez y el programa se escriben a la vez.

## 4. Cambiar un programa que ya existe

Desde la versión 6, cuando el contrato cambia, el ciclo ajusta el juez y los bytes que ya hay.

Se probó con una IA simulada, que responde lo que se le indica, y con programas y jueces reales. Fueron 22 situaciones con el contrato de `salud`, y todas terminaron como debían. Entre ellas:

- un cambio normal, y un cambio que no obliga a tocar el programa;
- un juez ajustado que no comprueba el cambio: se devuelve;
- cambios mal escritos: no se aplica ninguno y se piden otra vez;
- un juez que exige de más: apelación, y se corrige sin repetirlo completo;
- un programa que dejó una versión anterior del ciclo: se adopta solo si pasa su juez;
- una etapa que no sale: el programa aprobado sigue siendo el anterior.

También se repitieron las pruebas de las versiones 4 y 5.

El primer cambio con la IA real es el diseño de la página del monitor. La página nueva está escrita en el contrato letra por letra, así que el juez puede compararla completa. Antes de ponerla ahí se dibujó en siete tamaños de pantalla y se contaron las rayas de 1.170 columnas: ninguna quedó a medias.

**Primer cambio de un programa que ya existía.** El 22 de diciembre, en un servidor Linux: al contrato del monitor se le cambió la página completa. El juez tomó 17,9 minutos y US$4,13; el programa, 18,6 minutos y US$3,97, a la vez. Pasó al primer intento con 5.615 bytes y 1.985 comprobaciones. El programa anterior falló 40 comprobaciones del juez nuevo.

## `high` contra `max` (24 de diciembre)

A precio de API, sin contar el contrato. Es una sola corrida de cada una.

**Agregar categorías a la lista de compras**, mismo contrato:

| Etapa | `max` | `high` |
|---|---|---|
| Juez | 17,2 min, US$4,25 | 4,0 min, US$0,59 |
| Programa, a la vez que el juez | 32,9 min, US$7,02 | 5,8 min, US$0,81 |
| Total | 32,9 min, US$11,27 | 5,8 min, US$1,40 |
| Intentos | 1 | 1 |
| Tamaño | 8.137 bytes | 8.184 bytes |
| Examen con el juez de `max` | 5.246 de 5.246 | 5.246 de 5.246 |
| Examen con el juez de `high` | 4.968 de 4.968 | 4.968 de 4.968 |

**La lista completa, desde cero:**

| Etapa | `max`, sin categorías | `high`, con categorías |
|---|---|---|
| Juez | US$21,90 con su refuerzo, 141,7 min | US$1,79 |
| Refuerzo del juez | incluido arriba | US$2,22; 22,8 min con el juez |
| Ampliación del juez | no hubo | US$0,61 |
| Programa | US$20,19, 3 intentos | US$4,07, 1 intento, 18 min |
| Total | US$42,09, unos 187 min | US$8,69, 26,5 min |
| Tamaño | 7.399 bytes | 7.962 bytes |

El programa de `high` pasó también el examen del juez de `max`: 5.246 de 5.246. En la corrida de `max` el juez se quedó sin procesos por el límite de 600 que tenía el ciclo, y eso influyó en sus intentos de más. Contando el contrato, la lista de `max` costó US$44,28.
