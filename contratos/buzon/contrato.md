# Contrato: buzón de webhooks de WhatsApp

Programa que recibe los webhooks de Meta, revisa la firma y guarda cada mensaje en disco. Otra app lee los mensajes de la carpeta y los borra cuando los procesa.

## Uso

    WA_SECRET=clave WA_TOKEN=token programa PUERTO CARPETA

## Reglas

1. **Arranque.** Con `PUERTO` escucha solo en 127.0.0.1. Con `:PUERTO` escucha en todas las interfaces. Sale con código 1 si no recibe exactamente dos argumentos, si el puerto no es un número entre 1 y 65535 o está ocupado, si CARPETA no existe, si falta WA_SECRET o WA_TOKEN, si alguna está vacía o si WA_SECRET mide más de 64 bytes. Otras variables de nombre parecido (`XWA_TOKEN`, `WA_TOKEN2`) no cuentan.
2. **Respuestas.** Son HTTP/1.1, llevan `Connection: close` y al terminar cierra la conexión. Las que no tienen cuerpo llevan `Content-Length: 0`.
3. **Métodos.** GET sigue la regla 4 y POST la regla 5. Cualquier otro método responde 405. La ruta da igual.
4. **Verificación (GET).** Los parámetros van después del `?`, separados por `&`. En los valores, `+` es un espacio y `%XX` es un byte. Si `hub.mode` es exactamente `subscribe` y `hub.verify_token` es exactamente igual a WA_TOKEN, responde 200 con `Content-Type: text/plain` y con el valor de `hub.challenge` en el cuerpo, ya decodificado (vacío si no vino, hasta 3.000 bytes). Si no, responde 403. Los parámetros llegan en cualquier orden y puede haber otros en medio. Si uno se repite, vale el primero.
5. **Mensaje (POST).** Revisa en este orden:
   1. Sin cabecera `Content-Length`: 411.
   2. `Content-Length` que no sea un entero sin signo, o que sea 0: 400.
   3. Más de 3.145.728 bytes (el número puede tener hasta 18 cifras): 413.
   4. `X-Hub-Signature-256` tiene que ser exactamente `sha256=` seguido de los 64 dígitos hexadecimales, en minúscula, del HMAC-SHA256 del cuerpo con WA_SECRET como clave. Si falta o no coincide: 401, y no guarda nada.
   5. Guarda el cuerpo (regla 6) y responde 200.
6. **Guardado.** Cada mensaje queda en un archivo propio dentro de CARPETA, con permisos 0600, con un nombre único que termina en `.json` y con los bytes exactos del cuerpo. El orden es: lo escribe en un archivo cuyo nombre empieza por punto, hace `fsync` del archivo, lo renombra al nombre final, hace `fsync` de la carpeta y solo entonces responde 200. Así un 200 significa que el mensaje ya está en disco. Si algún paso falla, responde 500. No deja archivos temporales sueltos.
7. **Cabeceras.** El nombre no distingue mayúsculas de minúsculas, y se ignoran los espacios y tabulaciones que haya antes del valor. Si una cabecera se repite, vale la primera. Acepta hasta 16.000 bytes de cabeceras; con más de 16.384 responde 431.
8. El pedido puede llegar en pedazos, incluso de a un byte. Si el cliente cierra antes de mandar todo el cuerpo, no guarda nada.
9. Atiende 50 conexiones a la vez. Una conexión quieta no frena a las demás. Sigue atendiendo aunque un cliente mande basura o corte a la mitad. No deja procesos zombis.
10. En reposo ocupa menos de 200 KB de RAM. Mide 8.192 bytes o menos. No escribe nada en la salida ni en la salida de errores. Si se apaga y se vuelve a prender enseguida, puede usar el mismo puerto.
