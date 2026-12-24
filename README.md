# Dicho: de una frase a un binario

Dices tu idea en una frase. Una IA te hace dos o tres preguntas, escribe el contrato y te muestra en palabras normales qué va a hacer el programa, con el dibujo de la página si tiene. Cuando apruebas arranca el ciclo: una IA escribe el juez, otra escribe los bytes del programa y el juez lo prueba hasta que pasa. Si no están de acuerdo, un árbitro decide leyendo solo el contrato.

> **Es un experimento.** Sirve para programas pequeños de Linux x86-64. Los binarios de este repositorio los escribió una IA y no tienen código fuente: pasar el juez no garantiza que sean seguros. Pruébalos en un contenedor o en una máquina que no te importe, y no los dejes abiertos a internet.

Quien escribe el programa no tiene herramientas: no puede compilar, ensamblar ni ejecutar nada. El ciclo solo acepta bytes en hexadecimal. Rechaza código fuente, scripts disfrazados y binarios que llamen a otro programa.

## Qué necesita

- Linux x86-64 con Python 3 y Docker, y la imagen `python:3.13-slim`.
- Claude Code al día y con sesión iniciada (`claude update` y `claude auth login`).

```bash
git clone https://github.com/victalejo/dicho.git && cd dicho
docker pull python:3.13-slim
python3 ciclo.py contratos/salud --solo-juzgar contratos/salud/programa.bin   # no gasta IA
```

- Tailscale es opcional: sin él, el dibujo de la página solo se abre en el mismo equipo.

## De una frase a un programa

```bash
python3 dicho.py "una lista de compras para la casa"
```

Te responde con preguntas y con el nombre que le puso. De ahí en adelante todo es con ese nombre:

```bash
python3 dicho.py lista-compras "1a, y que se pueda borrar lo comprado"   # responder, o pedir otra cosa
python3 dicho.py lista-compras                                           # volver a ver en qué quedó
python3 dicho.py lista-compras --si                                      # aprobar: arranca el juez y el programa
python3 dicho.py lista-compras --olvida                                  # descartar el borrador
python3 dicho.py                                                         # ver todos los programas
```

Con un programa que ya existe es igual: `python3 dicho.py monitor "que también muestre la temperatura"`. En una terminal, la conversación sigue ahí mismo sin repetir el comando.

- **Antes de `--si` solo se gasta en escribir y revisar el contrato.** El contrato queda como borrador: `contrato.md` no cambia hasta que apruebas.
- **El dibujo sale del contrato.** Es la misma página que el juez va a comparar letra por letra, con datos inventados. Si usas Tailscale, se abre desde cualquier equipo de tu red; si no, solo en ese mismo equipo. Se apaga solo en seis horas.
- **Otra IA lee el contrato antes que tú**, buscando contradicciones, casos con dos lecturas y promesas del resumen que el contrato no cumple. Lo que no se logró corregir sale como «Quedó sin cerrar».

## Un programa nuevo, escribiendo tú el contrato

1. Crea la carpeta `contratos/mi-programa/` con un solo archivo: `contrato.md`. Copia la forma de cualquiera de los que ya hay: qué hace, cómo se usa y una lista numerada bajo `## Reglas`.
2. Corre:

```bash
python3 ciclo.py contratos/mi-programa
```

El programa queda en `contratos/mi-programa/programa.bin`. En `notas-del-juez.txt`, al lado, queda lo que la IA encontró ambiguo en tu contrato: léelo, porque ahí es donde te puede salir algo distinto a lo que querías.

## Cambiar un programa que ya existe

Edita `contrato.md` y corre lo mismo:

```bash
python3 ciclo.py contratos/mi-programa
```

El ciclo compara tu contrato con la copia que guardó la última vez y no empieza de cero:

1. Una IA ajusta el juez que ya existe y otra ajusta los bytes, las dos a la vez y solo en lo que cambió.
2. El juez ajustado se prueba con el programa anterior. Si lo aprueba, no está comprobando el cambio y se devuelve.
3. El programa nuevo pasa por todo el juez, no solo por lo nuevo.

Hasta que el programa nuevo pase, `programa.bin` sigue siendo el anterior. Si no cambiaste nada, el ciclo lo dice y no gasta.

Un cambio no lleva refuerzo, porque el resto del juez ya lo tuvo. Si cambias algo delicado, agrega `--reforzar`.

## Si lo corres desde Claude Code

Con `dicho.py`, Claude Code solo lleva y trae: muestra completas las preguntas, el resumen y el enlace del dibujo, y pasa las respuestas de la persona tal como las dijo. No responde por ella y **no usa `--si` hasta que ella apruebe ese resumen**. Cada paso puede tomar varios minutos; `--si` ya deja el ciclo en segundo plano.

Con `ciclo.py`, Claude Code solo lanza el ciclo: el juez y el programa los escribe otra IA, sin herramientas. No le pidas que los escriba ni que los arregle. Como puede tomar más de media hora, déjalo en segundo plano:

```bash
nohup python3 ciclo.py contratos/mi-programa > mi-programa.log 2>&1 &
```

Si el ciclo termina ofreciendo seguir con `max`, Claude Code le muestra ese mensaje completo a la persona y espera. **No corre ese comando hasta que ella lo diga**, porque gasta varias veces más.

Para comprobar que la llamada a la IA funciona, el más corto es `python3 ciclo.py contratos/salud --desde-cero`: ya tiene juez y toma unos 10 minutos.

## Otros usos

```bash
# Solo hacer el juez, para leer sus notas antes de seguir
python3 ciclo.py contratos/mi-programa --solo-juez

# Retocaste el contrato sin cambiar lo que pide (una tilde): solo prueba el programa otra vez
python3 ciclo.py contratos/mi-programa --mismo-juez

# Escribir el programa de cero, aunque ya haya uno aprobado (con --rehacer-juez, también el juez)
python3 ciclo.py contratos/mi-programa --desde-cero

# Reparar un binario que ya existe, sin código fuente
python3 ciclo.py contratos/buzon --desde viejo.bin

# Probar un binario, sin gastar IA
python3 ciclo.py contratos/salud --solo-juzgar contratos/salud/programa.bin

# Medir al juez, sin gastar IA: daña 100 veces un binario bueno y cuenta cuántas notó, cuántas no
# y con cuáles se cayó el juez. Dice qué byte cambió en cada una
python3 ciclo.py contratos/salud --solo-juzgar contratos/salud/programa.bin --medir-juez 100

# Medir a la IA: 5 veces desde cero, 3 a la vez
python3 ciclo.py contratos/puente --veces 5 --a-la-vez 3
```

Opciones: `--modelo` (claude-opus-5-6), `--esfuerzo` (high), `--intentos` (10), `--tope-usd` (8 por etapa, a precio de API: el juez, el refuerzo y el programa se cuentan por separado) y `--sin-refuerzo` (salta la segunda pasada al juez).

## Cuánto tarda

Medido con la llamada real a Claude Code y `claude-opus-5-6`, el 22, 23 y 24 de diciembre de 2026. Los dólares son a precio de API; con un plan, sale del cupo del plan. No incluye escribir el contrato.

| Qué se hizo | `high` | `max` |
|---|---|---|
| Lista de compras, desde cero | US$8,69, 27 min, 1 intento | US$42,09, unos 187 min, 3 intentos |
| Gastos de la casa, desde cero | US$7,55, 1 intento | |
| Agregarle categorías a esa lista | US$1,40, 6 min, 1 intento | US$11,27, 33 min, 1 intento |
| Monitor, desde cero | | US$34,95, 216 min, 1 intento |
| Rediseño de la página del monitor | | US$8,10, 19 min, 1 intento |

Los dos programas de la lista hechos con `high` pasaron completo también el juez hecho con `max`. Por eso `high` es el esfuerzo por defecto desde la versión 10.

Para leer bien esa tabla:

- **Cada número es de una sola corrida.** Todavía no se sabe qué tan seguido `high` pasa al primer intento.
- **No todo el ahorro de la lista desde cero es por `high`.** En la corrida con `max`, el juez se quedó sin procesos por un límite del ciclo que ya se corrigió, y eso influyó en sus intentos de más. En contra de `high`, su contrato era más largo: ya traía las categorías.
- **El juez de `high` comprueba un poco menos.** En el cambio de la lista hizo 4.968 comprobaciones en el examen, y el de `max`, 5.246. No parece que por eso se le escapen más errores: con 100 copias dañadas de la lista, cada juez notó 96.
- **El monitor se midió antes de que el juez y el programa se escribieran a la vez.** Hoy tardaría menos.

## Si `high` no alcanza

Cada etapa tiene un tope de US$8. En la lista desde cero con `high`, la que más gastó llegó a US$4,68. Si una etapa llega al tope o se acaban los intentos, el ciclo para, dice qué faltó y muestra el comando para seguir con `max` sin perder lo que ya está hecho. Por ejemplo:

```bash
python3 ciclo.py contratos/mi-programa --desde resultados/…/v3.bin --esfuerzo max --tope-usd 15
```

Nunca pasa a `max` por su cuenta, porque gasta varias veces más. El tope sube a US$15 porque con `max` solo el refuerzo de un juez llegó a costar US$12.

Si tu plan llega a su límite de uso a mitad de camino, el ciclo espera hasta seis horas a que se renueve y sigue. Si lo detienes, la IA también se detiene.

## Quién hace qué

1. **Juez.** Una IA lee solo el contrato y escribe las pruebas. Antes de aceptarlo, el ciclo comprueba que no se caiga y que rechace a siete programas impostores.
2. **Refuerzo.** Otra IA ataca ese juez: busca errores que se le escaparían y agrega los casos.
3. **Programa.** Otra IA, que no ve el juez, escribe los bytes.
4. **Prueba y examen.** El programa se prueba apenas hay juez, y otra vez cuando termina el refuerzo. Si pasa antes del refuerzo, queda como `programa-provisional.bin`. Corre en un contenedor sin red, sin permisos y con límites. Si falla, la IA recibe el caso, lo que se esperaba, lo que pasó y la caja negra: cada llamada al sistema, el byte desde donde salió y los registros si murió. Cuando pasa, viene un examen con casos nuevos. Si el servidor está muy cargado, una falla suelta que no se repite en otras dos pruebas iguales no cuenta, pero queda anotada. En el contenedor caben 3.000 hilos y procesos. Si el juez los gasta, esa prueba no vale: se repite con 12.000 y, si tampoco alcanzan, el ciclo para sin pedirle a la IA que corrija el programa. Si los gasta una sola copia del programa, sí es una falla del programa y así se le dice. Si el programa se muere solo y por eso el juez tropieza, también es una falla del programa: la IA recibe cómo murió. Si un proceso hijo del programa termina bien justo cuando el juez lo busca, no es falla de nadie: el juez sigue, o el ciclo repite la prueba hasta dos veces. Si el juez se equivoca con el programa vivo, o usa un nombre que no existe, el ciclo para y dice que el error es del juez.
5. **Árbitro.** Si quien hace el programa cree que el juez pide algo que el contrato no dice, apela. Otra IA lee solo el contrato y el caso, y decide. Si el juez estaba mal, se corrige el juez y no el programa.

El juez es código Python que nadie tiene que leer. No va dentro del binario ni hace falta en producción.

## Qué deja

Junto a cada contrato:

- `programa.bin`, el último que pasó.
- `juez.py` y `notas-del-juez.txt`.
- `mapa-del-programa.txt`: notas que deja la IA que escribió los bytes para la IA que los cambie después. Dice qué hay en cada tramo. No hace falta para correr el programa.
- `.contrato-del-juez.md` y `.contrato-del-programa.md`, copias del contrato que cumple cada uno. No las borres: sin ellas no se sabe qué cambió.

En `resultados/` queda una carpeta por corrida: cada versión, los informes del juez, las apelaciones y `bitacora.jsonl` con tiempo, tokens y costo de cada paso.

## Los programas que ya trae

| Contrato | Bytes | Uso de su `programa.bin` |
|---|---|---|
| `salud` | 515 | `programa.bin PUERTO RUTA` |
| `puente` | 824 | `programa.bin PUERTO_LOCAL IP PUERTO_DESTINO` |
| `estatico` | 1.833 | `programa.bin PUERTO`, publica la carpeta actual |
| `buzon` | 2.824 | `WA_SECRET=… WA_TOKEN=… programa.bin PUERTO CARPETA` |

En `medicion/` están los resultados de las pruebas del 21 al 24 de diciembre de 2026.

## El primer programa de principio a fin

`contratos/monitor/` es el primero que salió solo del contrato, el 22 de diciembre de 2026: 3.805 bytes, al primer intento, con 1.163 comprobaciones y 32 KB de memoria. Los detalles están en `medicion/RESUMEN.md`. Ese mismo día se le cambió el diseño: 5.615 bytes, al primer intento, con 1.985 comprobaciones. Aquí solo está el contrato, sin el juez ni el binario.

## Lo que falta probar

- `dicho.py` con más ideas. Con la IA real se ha usado para una lista de compras y para un cambio en ella: escribir esos contratos costó US$2,19 y US$0,76 a precio de API.
- Quedarse sin procesos con la IA real. El arreglo de la versión 9 se probó con jueces hechos para gastarlos y una IA simulada.
- `high` con más programas.
- Un programa que se muere en medio de la prueba, o un hijo suyo que termina en ese instante, con la IA real. Los arreglos de las versiones 11 y 12 se probaron con jueces hechos para tropezar y una IA simulada.
- Seguir con `max` después de que `high` no alcanza. Solo se probó con una IA simulada.
- Los binarios con tráfico real durante días, detrás de Traefik y en ARM.
- Un esfuerzo menor que `high`.

## Licencia

[MIT](LICENSE).
