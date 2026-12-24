# Contrato: servidor de archivos

Programa que publica por HTTP los archivos de la carpeta donde se ejecuta. Reemplaza a `python3 -m http.server PUERTO --bind 127.0.0.1`.

## Uso

    programa PUERTO

## Reglas

1. Escucha solo en 127.0.0.1, en ese puerto. Responde en HTTP/1.0 y cierra la conexión al terminar cada respuesta.
2. Un GET de un archivo que existe responde 200 con `Content-Length` (el tamaño exacto), `Content-Type` (según la tabla) y los bytes del archivo sin cambios. HEAD responde las mismas cabeceras sin el cuerpo.
3. En la ruta pedida se descarta todo desde el primer `?`, y cada `%XX` se convierte en su byte (mayúsculas o minúsculas). El `+` se queda igual. La ruta puede medir hasta 2.000 bytes.
4. Si la ruta termina en `/`, entrega el `index.html` de esa carpeta. Si no lo tiene, responde 404.
5. Si la ruta es una carpeta y no termina en `/`, responde 301 con `Location` igual a la ruta pedida (sin lo que va desde el `?`) más `/`.
6. Lo que no existe responde 404. Un método distinto de GET y HEAD responde 501. Los 301, 404 y 501 llevan `Content-Length: 0`.
7. Nunca entrega nada de afuera de la carpeta. Rutas con `..` (escritas así o con `%2e` y `%2f`) y enlaces simbólicos que llevan afuera nunca responden 200 con ese contenido.
8. Atiende 100 conexiones a la vez. Una conexión quieta o lenta no frena a las demás.
9. El pedido puede llegar en pedazos, incluso de a un byte. Las cabeceras pueden medir hasta 8.000 bytes en total.
10. Entrega archivos de 100 MB sin cargarlos en memoria. En reposo ocupa menos de 200 KB de RAM. Cuando ya no hay clientes no quedan procesos hijos ni zombis.
11. Sigue atendiendo aunque un cliente mande basura o corte a la mitad.
12. Sale con código 1 si no recibe exactamente un argumento, si el puerto no es un número entre 1 y 65535 o si está ocupado. Si se apaga y se vuelve a prender enseguida, puede usar el mismo puerto.
13. No escribe nada en la salida ni en la salida de errores.
14. Mide 8.192 bytes o menos.

## Tabla de tipos

La extensión es lo que va después del último punto del nombre. Distingue minúsculas: `.JPG` no es `.jpg`.

| Extensión | Content-Type |
|---|---|
| html | text/html |
| css | text/css |
| js, mjs | text/javascript |
| json | application/json |
| txt | text/plain |
| md | text/markdown |
| png | image/png |
| jpg, jpeg | image/jpeg |
| gif | image/gif |
| svg | image/svg+xml |
| webp | image/webp |
| ico | image/vnd.microsoft.icon |
| pdf | application/pdf |
| woff2 | font/woff2 |
| mp4 | video/mp4 |
| wasm | application/wasm |
| cualquier otra, o sin extensión | application/octet-stream |
