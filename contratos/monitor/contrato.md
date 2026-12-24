# Contrato: monitor de servidor

Programa que muestra en una página web cómo está la máquina: CPU, memoria, disco, carga y tiempo encendida. Solo lee, no cambia nada. Se deja prendido todo el día y se abre desde el teléfono. No pide clave: se usa con una IP privada, como la de Tailscale.

## Uso

    programa IP PUERTO [CARPETA_PROC [CARPETA_DISCO]]

Ejemplo: `programa 100.64.0.5 8080`

Si no se dan, `CARPETA_PROC` es `/proc` y `CARPETA_DISCO` es `/`. Sirven para probarlo con datos inventados.

## Reglas

1. Escucha solo en esa IP (IPv4, cuatro números de 0 a 255 separados por puntos) y en ese puerto. Responde en HTTP/1.1 con `Content-Length` exacto y `Connection: close`, y cierra la conexión al terminar cada respuesta.
2. `GET /datos` responde 200 con `Content-Type: application/json` y un objeto JSON con las nueve claves de la tabla, en ese orden.
3. `GET /` responde 200 con `Content-Type: text/html; charset=utf-8` y la página de la sección Página, letra por letra, con los datos de ese momento.
4. HEAD responde las mismas cabeceras que GET, sin el cuerpo.
5. En la ruta se descarta todo desde el primer `?`. Una ruta distinta de `/` y `/datos` responde 404. Un método distinto de GET y HEAD responde 405 con `Allow: GET, HEAD`. Una primera línea que no tenga la forma `MÉTODO RUTA HTTP/1.x` responde 400. Se revisa en ese orden: primero la forma (400), después el método (405) y al final la ruta (404). Los 400, 404, 405 y 431 llevan `Content-Length: 0`.
6. Memoria, disco, carga, tiempo encendida y nombre del servidor se leen otra vez en cada pedido.
7. La CPU se mide cada segundo, haya visitas o no. Cada segundo lee la línea de `CARPETA_PROC/stat` que empieza por `cpu` y un espacio. El total es la suma de sus primeros ocho números, y lo libre es la suma del cuarto y el quinto. El dato es lo ocupado entre las dos últimas lecturas: `100 × (lo que creció el total − lo que creció lo libre) / lo que creció el total`, siempre entre 0.0 y 100.0. Si el total no creció, conserva el dato anterior. Mientras no haya dos lecturas distintas, el dato es `0.0`.
8. Si un archivo falta, no se puede leer o le falta algo de lo que se necesita, todos los datos que salen de él van como `null` en `/datos` y sin dato en la página, y los demás siguen bien. Lo mismo pasa con los tres datos del disco si `CARPETA_DISCO` no existe. Cuando el archivo vuelve, sus datos vuelven; la CPU puede tardar hasta tres segundos.
9. Atiende 50 conexiones a la vez. Una conexión quieta o lenta no frena a las demás. Si pasan 10 segundos sin completar un pedido, la cierra, a más tardar a los 13.
10. El pedido puede llegar en pedazos, incluso de a un byte. Las cabeceras pueden medir hasta 8.000 bytes en total, contando la primera línea y la línea vacía del final. Con más de 9.000 responde 431.
11. Sigue atendiendo aunque un cliente mande basura o corte a la mitad. Cuando ya no hay clientes, no quedan conexiones abiertas de su lado.
12. No crea archivos ni procesos. Recién prendido y también después de atender clientes, sin conexiones abiertas, ocupa menos de 200 KB de RAM.
13. Sale con código 1, sin escuchar, si recibe menos de dos o más de cuatro argumentos, si la IP o el puerto (1 a 65535) no son válidos, si la IP es `0.0.0.0` o si no puede escuchar ahí. Se rechaza `0.0.0.0` para no publicar la máquina por descuido.
14. Con SIGTERM o SIGINT sale con código 0 en menos de un segundo, también cuando es el proceso 1 de un contenedor. Si se apaga y se vuelve a prender enseguida, puede usar el mismo puerto.
15. No escribe nada en la salida ni en la salida de errores.
16. Mide 8.192 bytes o menos.

## Datos

| Clave | De dónde sale | Forma |
|---|---|---|
| cpu | `stat`, como dice la regla 7 | porcentaje |
| ram | memoria usada sobre el total | porcentaje |
| ram_total | `MemTotal` de `meminfo` | MB |
| ram_usada | `MemTotal` menos `MemAvailable` de `meminfo` | MB |
| disco | usado sobre usado más disponible para un usuario normal, como `df` | porcentaje |
| disco_total | tamaño del disco donde está `CARPETA_DISCO` | MB |
| disco_usado | el tamaño menos todo lo libre, con lo reservado incluido en lo libre | MB |
| carga | los tres primeros números de `loadavg`, tal como vienen | lista de tres números |
| encendido | la parte entera del primer número de `uptime` | segundos |

- Un porcentaje lleva siempre un decimal y punto. Se corta, no se redondea: 45,69 es `45.6`.
- Un MB son 1.048.576 bytes y se escribe entero, cortado y sin separador de miles. En `meminfo`, un kB son 1.024 bytes.
- Los porcentajes se calculan con los valores completos, no con los MB ya cortados.

Ejemplo de `/datos`:

    {"cpu":12.3,"ram":45.6,"ram_total":24041,"ram_usada":10970,"disco":32.6,"disco_total":442000,"disco_usado":137000,"carga":[0.87,0.36,0.23],"encendido":4694400}

## Página

La página es exactamente este texto. Cada línea termina en un salto de línea (`\n`), también la última, y no lleva nada más. Lo que está entre « y » es una marca: en su lugar va lo que dice la tabla, sin las comillas.

```html
<!DOCTYPE html>
<html lang="es">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="5">
<title>«NOMBRE»</title>
<style>
:root{--t:#1b2417;--f:#c4cfb2;color:var(--t);background:var(--f);font:700 17px/1.3 "DIN Alternate",Bahnschrift,"Roboto Condensed",sans-serif}
@media(prefers-color-scheme:dark){:root{--t:#c4cfb2;--f:#1b2417}}
body{box-sizing:border-box;max-width:600px;height:100vh;height:100svh;min-height:540px;margin:auto;padding:24px 20px;display:flex;flex-direction:column}
h1{font-size:44px;line-height:1;margin:4px 0 6px}
h1,h2{align-self:flex-start}
h2{font-size:19px;margin:10px 0 0 -6px;padding:1px 6px}
p{margin:0}
main{flex:1;display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:26px 0 14px}
section{display:flex;flex-direction:column}
div{flex:1;position:relative;mask:repeating-linear-gradient(0deg,#0000 0 .6%,#000 0 4.4%,#0000 0 5%)}
div:before{content:"";position:absolute;inset:0;background:var(--t);opacity:.1}
i{position:absolute;inset:auto 0 0;background:var(--t)}
b{font-size:32px;line-height:1.15;white-space:nowrap}
section p{min-height:44px}
.a{background:var(--t);color:var(--f)}
h1.a{margin-left:-12px;padding:8px 12px 6px}
</style>
<p>«NOMBRE»</p>
<h1«AVISO»>«TITULO»</h1>
<p>«ENCENDIDO»</p>
<main>
<section><div><i style="height:«CPU_RAYAS»%"></i></div><h2>CPU</h2><b>«CPU»</b><p>«CPU_NOTA»</p></section>
<section><div><i style="height:«RAM_RAYAS»%"></i></div><h2«RAM_AVISO»>Memoria</h2><b>«RAM»</b><p>«RAM_NOTA»</p></section>
<section><div><i style="height:«DISCO_RAYAS»%"></i></div><h2«DISCO_AVISO»>Disco</h2><b>«DISCO»</b><p>«DISCO_NOTA»</p></section>
</main>
<h2>Carga en 1, 5 y 15 min</h2>
<p>«CARGA»</p>
</html>
```

| Marca | Qué va | Sin dato |
|---|---|---|
| «NOMBRE» | el nombre del servidor: la primera línea de `CARPETA_PROC/sys/kernel/hostname`, si tiene de 1 a 64 caracteres y todos son letras sin tilde, números, `.`, `-` o `_` | `Monitor` |
| «TITULO» | la primera de estas que se cumpla: `Poca memoria y poco disco` si el porcentaje de memoria y el de disco son 90.0 o más; `Poca memoria` si solo lo es el de memoria; `Poco disco` si solo lo es el de disco; `Faltan datos` si algo va como `null` en `/datos`; `Todo en orden` en los demás casos | |
| «AVISO» | nada si el título es `Todo en orden`; con cualquier otro, un espacio y `class="a"` | |
| «ENCENDIDO» | `Encendido hace 54 d 8 h 0 min`, siempre con los tres números | `Encendido: sin dato` |
| «CPU», «RAM», «DISCO» | la parte entera del porcentaje, un espacio y `%`: 61.6 es `61 %` | `--` |
| «CPU_RAYAS», «RAM_RAYAS», «DISCO_RAYAS» | el porcentaje subido al siguiente múltiplo de 5, si no lo es ya: 60.0 es `60`, 60.1 es `65`, 0.0 es `0` | `0` |
| «RAM_AVISO», «DISCO_AVISO» | un espacio y `class="a"` si ese porcentaje es 90.0 o más; si no, nada | nada |
| «CPU_NOTA» | nada | `sin dato` |
| «RAM_NOTA», «DISCO_NOTA» | lo usado y el total en GB: `10,7 de<br>23,4 GB` | `sin dato` |
| «CARGA» | los tres números de la carga, con coma en vez de punto: `0,87 / 0,36 / 0,23` | `sin dato` |

- Los porcentajes son los mismos de `/datos`, ya cortados a un decimal.
- Los GB salen de los MB de `/datos`: MB ÷ 1.024, con un decimal, cortado, con coma y sin separador de miles. 10970 MB son `10,7` y 24041 MB son `23,4`.
- Cada columna tiene veinte rayas de cinco puntos. Una raya empezada se prende entera.
- La CPU no cambia el título ni lleva aviso: estar al 100 % un momento no es un problema.
- El nombre no es un dato de `/datos`: si no hay nombre, el título no cambia.
