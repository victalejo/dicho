# Contrato: puente TCP

Programa que une un puerto local con otro destino, como un cable. Lo que entra por un lado sale por el otro.

## Uso

    programa PUERTO_LOCAL IP PUERTO_DESTINO

Ejemplo: `programa 8080 10.0.0.5 3000`

## Reglas

1. Escucha solo en 127.0.0.1, en PUERTO_LOCAL. Por cada conexión que entra abre otra a IP:PUERTO_DESTINO y copia los bytes en los dos sentidos al mismo tiempo, sin cambiarlos ni perder ninguno.
2. Cuando un lado termina de enviar (cierra solo su mitad de la conexión), hace lo mismo con el otro lado y sigue copiando en el sentido contrario hasta que ese también termine.
3. Atiende 100 conexiones a la vez. Una conexión quieta o lenta no frena a las demás.
4. Si el destino rechaza la conexión, cierra la del cliente y sigue atendiendo a los demás.
5. Si un lado corta de golpe, cierra también el otro lado en menos de 2 segundos. Cuando ya no hay clientes no quedan conexiones abiertas, procesos hijos ni zombis.
6. Sale con código 1, sin escuchar, si no recibe exactamente tres argumentos, si un puerto no es un número entre 1 y 65535, si la IP no son cuatro números de 0 a 255 separados por puntos, o si el puerto local está ocupado.
7. Si se apaga con conexiones recientes y se vuelve a prender enseguida, puede usar el mismo puerto.
8. No escribe nada en la salida ni en la salida de errores.
9. En reposo ocupa menos de 200 KB de RAM. Mide 4.096 bytes o menos.
