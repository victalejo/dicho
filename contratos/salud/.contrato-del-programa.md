# Contrato: chequeo de salud

Programa que revisa si una app web está viva. Docker lo llama cada pocos segundos.

## Uso

    programa PUERTO RUTA

Ejemplo: `programa 3000 /api/health`

## Reglas

1. Se conecta a 127.0.0.1 en el puerto dado (1 a 65535) y pide la ruta con un GET de HTTP/1.1. Manda las cabeceras `Host` y `Connection: close`, y cierra las cabeceras con una línea vacía. La ruta va tal como llegó y puede medir hasta 3.000 bytes.
2. Sale con código 0 si el estado de la respuesta está entre 200 y 399.
3. Sale con código 1 si el estado es otro, si nadie escucha en el puerto, si cierran la conexión antes de completar los tres dígitos del estado o si la respuesta no empieza por `HTTP/1.`.
4. La respuesta puede llegar en pedazos de cualquier tamaño, incluso de a un byte.
5. Tiene 5 segundos en total. Si a los 5 segundos no conoce el estado, sale con código 1, y nunca tarda más de 6. Una respuesta que llega antes de ese plazo vale, aunque sea a los 3 segundos.
6. Si no recibe exactamente dos argumentos, sale con código 1.
7. No escribe nada en la salida ni en la salida de errores.
8. Mide 4.096 bytes o menos.
