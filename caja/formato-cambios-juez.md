Esta vez no repitas el juez completo. Manda solo los cambios, uno o varios, así:

<cambio>
<antes>
líneas exactas del juez actual
</antes>
<despues>
líneas que van en su lugar
</despues>
</cambio>

- Lo que va en `<antes>` tiene que estar en el juez una sola vez, letra por letra y con su sangría. Si se repite, incluye las líneas de alrededor.
- Para agregar algo, repite en `<despues>` las líneas de `<antes>` y pon lo nuevo junto a ellas.
- Se aplican en orden, cada uno sobre el resultado del anterior.
- Si cambia casi todo, manda el juez completo en `<juez>`.
