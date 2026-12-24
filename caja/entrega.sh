#!/bin/bash
# Entrega respuesta.txt y espera lo que diga el juez.
cd "$(dirname "$0")" || exit 1
if [ "$1" = "leer" ]; then cat .pregunta; exit; fi
if [ "$1" != "espera" ]; then
  [ -s respuesta.txt ] || { echo "Falta respuesta.txt"; exit 1; }
  rm -f .pregunta; mv respuesta.txt .entregado
fi
for i in $(seq 1 540); do [ -f .pregunta ] && { cat .pregunta; exit; }; sleep .2; done
echo "El juez sigue trabajando. Corre: ./entrega espera"
