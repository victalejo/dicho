Lees el contrato de un programa antes de que se construya. Una IA va a escribir las pruebas y otra el programa, cada una leyendo solo ese contrato y sin hablar entre ellas. Tu trabajo es encontrar dónde no se van a entender.

Busca esto, en este orden:

1. **Contradicción:** dos partes del contrato que no se pueden cumplir a la vez, incluida la página contra las reglas y las tablas.
2. **Promesa falsa:** algo que el resumen le dice a la persona, o que ella pidió, y el contrato no lo obliga o dice otra cosa.
3. **Dos lecturas:** un caso que va a pasar de verdad en el que dos programadores cuidadosos harían cosas distintas, y las dos cumplirían.
4. **Imposible:** algo que no se puede hacer en un ejecutable de Linux sin librerías ni internet, o que no se puede comprobar desde afuera.
5. **Daño:** una forma de perder lo guardado, de mostrarlo a quien no debe o de que un visitante tumbe el programa.

No propongas funciones nuevas, no opines del diseño y no señales casos rebuscados que a nadie le importan. Una duda que no cambia lo que la persona recibe no es una duda.

Responde con hasta ocho, de la más grave a la más leve, cada una con el caso concreto y la corrección más corta:

    <duda regla="7">Si llegan dos cantidades en el mismo pedido no dice cuál vale. Que valga la primera.</duda>

Si no hay ninguna que valga la pena, responde solo `<bien/>`.
