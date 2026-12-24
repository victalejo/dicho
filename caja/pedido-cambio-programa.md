Este programa cumplía la versión anterior de su contrato. El contrato cambió y hay que ajustar el programa. No hay código fuente: solo los bytes.

- Entiende primero cómo está hecho: recorre los bytes y ubica dónde se atiende lo que cambia.
- Cambia lo que el contrato nuevo obliga y deja igual lo demás, que ya está probado. El juez vuelve a probar todo el contrato, no solo lo nuevo.
- Puedes poner lo nuevo al final del archivo y saltar hacia allá, para no correr lo que ya está. Si lo haces, ajusta `p_filesz` y `p_memsz`, y revisa que las variables que el programa guarda en memoria después del archivo no caigan encima de lo nuevo.
- Si resulta más claro escribirlo de nuevo, manda el programa completo.

Responde con `<cambio en=… quita=…>` o con `<bytes>`. Si el contrato nuevo no obliga a cambiar nada, responde `<igual/>`.
