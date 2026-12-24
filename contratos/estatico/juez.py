# Escrito por la IA el 2026-12-22 a partir de contrato.md (a3427616a2b1).
import os, sys; sys.path.insert(0, os.environ.get("CAJA", "../../caja"))
from juezlib import *
import hashlib, resource
from concurrent.futures import ThreadPoolExecutor

TIPOS = {"html": "text/html", "css": "text/css", "js": "text/javascript", "mjs": "text/javascript", "json": "application/json", "txt": "text/plain", "md": "text/markdown",
         "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp", "ico": "image/vnd.microsoft.icon",
         "pdf": "application/pdf", "woff2": "font/woff2", "mp4": "video/mp4", "wasm": "application/wasm"}
OTRO = "application/octet-stream"
LETRAS = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
LIBRES = LETRAS + b"-_~+!$&'()*,;=:@."
NAVEGADOR = (b"Host: 127.0.0.1\r\nUser-Agent: Mozilla/5.0 (X11; Linux x86_64)\r\nAccept: text/html,*/*;q=0.8\r\nAccept-Encoding: gzip, deflate\r\n"
             b"Referer: http://127.0.0.1/otra/pagina.css?x=%20&y=../..\r\nConnection: keep-alive\r\n")
PIDE_GRANDE = b"GET /grande.bin HTTP/1.0\r\n\r\n"
TAM = 100_000_000


class Colgado(Exception):
    """El programa ya no responde: seguir solo gastaría el tiempo de la prueba."""


def tipo_de(nombre):
    """Content-Type según la tabla: decide lo que va después del último punto del nombre del archivo."""
    n = nombre.rsplit(b"/", 1)[-1]
    return TIPOS.get(n.rsplit(b".", 1)[1].decode("latin-1"), OTRO) if b"." in n else OTRO


def habla(puerto, partes, pausa=0.0, t=3.0):
    """Manda un pedido (bytes o lista de pedazos) y lee hasta que cierren. Devuelve (bytes, cómo quedó la conexión)."""
    if isinstance(partes, bytes): partes = [partes]
    d = bytearray()
    try: s = socket.create_connection(("127.0.0.1", puerto), 4)
    except OSError as e: return b"", f"rechazada: no se pudo conectar, {e}"
    try:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); s.settimeout(t)
        try:
            for i, x in enumerate(partes):
                if i and pausa: time.sleep(pausa)
                s.sendall(x)
        except OSError: pass
        limite = time.time() + t
        while True:
            q = limite - time.time()
            if q <= 0: return bytes(d), "abierta"
            s.settimeout(q); b = s.recv(1 << 17)
            if not b: return bytes(d), "cerrada"
            d += b
    except TimeoutError: return bytes(d), "abierta"
    except OSError as e: return bytes(d), f"cortada de golpe, {e.strerror}"
    finally: s.close()


def baja(puerto, m, quieto=0.0, mide=None, tope=20):
    """Baja algo grande sin guardarlo. Lee el comienzo, se queda quieto un rato y sigue. Devuelve (cabeceras, bytes, huella, cómo quedó)."""
    c = b""; n = 0; h = hashlib.sha256(); limite = time.time() + tope
    try: s = socket.create_connection(("127.0.0.1", puerto), 4)
    except OSError as e: return c, n, "", f"rechazada: no se pudo conectar, {e}"
    try:
        s.settimeout(4); s.sendall(m)
        while b"\r\n\r\n" not in c and len(c) < 100000:
            b = s.recv(5000)
            if not b: return c, n, "", "cerrada antes de terminar las cabeceras"
            c += b
        c, _, b = c.partition(b"\r\n\r\n"); h.update(b); n = len(b)
        if quieto: time.sleep(quieto)
        if mide: mide()
        while time.time() < limite:
            b = s.recv(1 << 18)
            if not b: return c, n, h.hexdigest(), "cerrada"
            h.update(b); n += len(b)
            if n > TAM * 2: return c, n, "", "abierta y mandando de más"
        return c, n, "", f"abierta y sin terminar a los {tope} segundos"
    except TimeoutError: return c, n, "", "abierta y quieta"
    except OSError as e: return c, n, "", f"cortada de golpe, {e.strerror}"
    finally: s.close()


def golpea(puerto, datos=b"", rst=False, lee=0, pausa=.02):
    """Un cliente que manda algo, a veces lee un poco, y se va sin terminar (rst: corta de golpe)."""
    try:
        s = socket.create_connection(("127.0.0.1", puerto), 2)
        try:
            s.settimeout(1)
            if datos: s.sendall(datos)
            if lee: s.recv(lee)
            elif pausa: time.sleep(pausa)
            if rst: s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        finally: s.close()
        return True
    except OSError: return False


def parte(r):
    """Separa una respuesta en (estado, cabeceras, cuerpo). Si no es HTTP/1.0, el estado lo explica."""
    i = r.find(b"\r\n\r\n")
    if i < 0: return "algo sin la línea vacía que termina las cabeceras", {}, b""
    l = r[:i].split(b"\r\n"); m = re.fullmatch(rb"HTTP/1\.0 ([0-9]{3})(?: [^\r\n]*)?", l[0]); c = {}
    if not m: return "una primera línea que no es de HTTP/1.0", {}, b""
    for x in l[1:]:
        k, _, v = x.decode("latin-1").partition(":"); k = k.strip().lower(); v = v.strip()
        c[k] = c[k] + " y otra vez " + v if k in c else v
    return m[1].decode(), c, r[i + 4:]


def vale(v, n):
    """Dice si una cabecera es el número n."""
    return bool(v and re.fullmatch("[0-9]{1,20}", v)) and int(v) == n


def diferencia(b, cuerpo):
    n = min(len(b), len(cuerpo)); i = 0
    while i < n and b[i:i + 4096] == cuerpo[i:i + 4096]: i += 4096
    while i < n and b[i] == cuerpo[i]: i += 1
    t = f"llegaron {len(b)} bytes de cuerpo en vez de {len(cuerpo)}"
    return t + (f"; el primero distinto es el {i}: {corto(b[i:i + 24])} en vez de {corto(cuerpo[i:i + 24])}" if i < n else "")


def falla(r, fin, estado, cuerpo=b"", tipo=None, lugar=None, cabeza=False, largo=None):
    """Lo que está mal en una respuesta, en palabras, o un texto vacío si cumple."""
    if not r: return f"no llegó ningún byte (conexión {fin})"
    e, c, b = parte(r); m = []
    if e != estado: m.append(f"llegó {e}")
    else:
        if not vale(c.get("content-length"), len(cuerpo) if largo is None else largo): m.append(f"Content-Length: {corto(c.get('content-length', 'no vino'), 80)}")
        if tipo and c.get("content-type") != tipo: m.append(f"Content-Type: {corto(c.get('content-type', 'no vino'), 80)}")
        if lugar is not None and c.get("location") != lugar: m.append(f"Location: {corto(c.get('location', 'no vino'), 200)}")
        if cabeza and b: m.append(f"en un HEAD vinieron {len(b)} bytes de cuerpo: {corto(b[:60])}")
        if not cabeza and b != cuerpo: m.append(diferencia(b, cuerpo))
    if fin == "abierta": m.append("la conexión siguió abierta")
    return ("; ".join(m) + ". Respuesta: " + corto(r[:400], 400)) if m else ""


def propia_kb(s):
    """Memoria propia (sin la caché del disco) del programa y sus hijos, en KB."""
    total = 0
    for pid in [s.p.pid] + [x[0] for x in s.hijos()]:
        try:
            with open(f"/proc/{pid}/status") as f: total += sum(int(x) for x in re.findall(r"^(?:RssAnon|RssShmem):\s+(\d+)", f.read(), re.M))
        except OSError: pass
    return total


def todo(j, vivos):
    az = j.azar
    blando, duro = resource.getrlimit(resource.RLIMIT_NOFILE)   # 1.024 es lo normal en Linux: así se nota si quedan archivos o conexiones sin cerrar
    if blando == resource.RLIM_INFINITY or blando > 1024: resource.setrlimit(resource.RLIMIT_NOFILE, (1024, duro))
    base = os.path.join(os.path.realpath(j.tmp), "mundo"); sitio = os.path.join(base, "sitio"); B = os.fsencode(sitio); os.makedirs(sitio, exist_ok=True)
    A = {}; cuenta = {}; colgadas = 0; muertes = 0; cajas = 0; P = None

    # ---------------------------------------------------------------- ayudas
    def guarda(ruta, datos):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "wb") as f: f.write(datos)

    def nuevo(nombre, datos=None):
        """Crea un archivo en la carpeta publicada (el nombre va en bytes) y recuerda lo que tiene."""
        A[nombre] = az.randbytes(az.randint(1, 900)) if datos is None else datos
        guarda(B + b"/" + nombre, A[nombre])

    def letras(n): return bytes(az.choice(LETRAS) for _ in range(n))

    def cifra(nombre, cuanto=.3):
        """Escribe un nombre como ruta: lo raro va con %XX y de lo normal también una parte, en mayúsculas o minúsculas."""
        o = ""
        for b in nombre:
            if b == 47 or (b in LIBRES and az.random() >= cuanto): o += chr(b)
            else: o += "%" + "".join(az.choice([x.upper(), x.lower()]) for x in "%02x" % b)
        return o.encode("latin-1")

    def pedido(ruta, metodo=b"GET"):
        v, c = az.choice([(b"HTTP/1.0", b""), (b"HTTP/1.1", b"Host: 127.0.0.1\r\n"), (b"HTTP/1.1", NAVEGADOR)])
        return metodo + b" " + ruta + b" " + v + b"\r\n" + c + b"\r\n"

    def va(nombre, cabeza=False): return dict(estado="200", cuerpo=A[nombre], tipo=tipo_de(nombre), cabeza=cabeza)
    def no(estado="404", lugar=None, cabeza=False): return dict(estado=estado, cuerpo=b"", lugar=lugar, cabeza=cabeza)

    def dicho(e):
        """Lo esperado, en palabras."""
        n = e["largo"] if e.get("largo") is not None else len(e["cuerpo"]); t = f"HTTP/1.0 {e['estado']}, Content-Length: {n}"
        if e.get("tipo"): t += f", Content-Type: {e['tipo']}"
        if e.get("lugar") is not None: t += f", Location: {corto(e['lugar'], 200)}"
        return t + (", sin cuerpo" if e.get("cabeza") or not n else f" y los bytes del archivo ({corto(e['cuerpo'][:40])})") + "; y cerrar la conexión"

    def muestra(m):
        if isinstance(m, bytes): return corto(m, 500)
        return f"{len(m)} pedazos: " + " | ".join(corto(x, 90) for x in m[:5]) + (" | ..." if len(m) > 5 else "")

    def negra(m, pausa=0.0, antes=None):
        """La caja negra de un caso en un programa recién prendido. Solo las primeras, para cuidar el tiempo."""
        def repite():
            nonlocal cajas
            cajas += 1
            if cajas > 4: return "(ya hay cuatro cajas negras arriba; esta se omite)"
            p = puerto_libre()
            def accion():
                for a in antes or []: golpea(p, *a)
                habla(p, m, pausa, 1.5)
            return j.caja_negra([str(p)], accion=accion, cwd=sitio, limite=3, espera_puerto=p)
        return repite

    def enciende():
        p = puerto_libre(); s = j.servidor([str(p)], p, cwd=sitio); vivos.append(s)
        j.mira("arranque", 1, s.escucha, f"programa {p}", f"escuchar en 127.0.0.1:{p}", "escucha" if s.escucha else f"{s.estado()} y no escucha", lambda: j.caja_negra([str(p)], cwd=sitio, limite=1))
        return s

    def revive(nota):
        """El programa se murió: lo anota y prende otro para seguir con las demás reglas."""
        nonlocal P, muertes
        muertes += 1; j.mira("sigue vivo", 11, False, nota, "que el programa siga prendido y atendiendo", P.estado())
        if muertes >= 4: raise Colgado
        P = enciende()
        if not P.escucha: raise Colgado

    def caso(grupo, regla, nota, m, e, pausa=0.0, antes=None):
        """Manda un pedido, compara la respuesta con lo esperado y lo anota. Con 6 fallas en un grupo, el grupo se salta."""
        nonlocal colgadas
        j.sigue()
        if cuenta.get(grupo, 0) >= 6: return False
        r, fin = habla(P.puerto, m, pausa, 3.0 if colgadas < 2 else 1.0); f = falla(r, fin, **e)
        j.mira(grupo, regla, not f, nota + muestra(m), dicho(e), f or "eso mismo", negra(m, pausa, antes))
        if f: cuenta[grupo] = cuenta.get(grupo, 0) + 1
        if not P.vivo(): revive(nota + muestra(m))
        elif not r and fin == "abierta":
            colgadas += 1
            if colgadas >= 8: raise Colgado
        return not f

    def ambos(grupo, regla, u, e, nota=""):
        """El mismo pedido con GET y con HEAD."""
        a = caso(grupo, regla, nota, pedido(u), e); b = caso(grupo, regla, nota, pedido(u, b"HEAD"), dict(e, cabeza=True)); return a and b

    def muchos(grupo, regla, nota, tareas, hilos=40):
        """Varios pedidos al mismo tiempo, cada uno (pedazos, pausa, esperado). Una sola comprobación con el primer error."""
        nonlocal colgadas
        j.sigue(); M = []; mudas = 0; t_max = 3.0 if colgadas < 2 else 1.0
        with ThreadPoolExecutor(hilos) as ex: R = list(ex.map(lambda t: habla(P.puerto, t[0], t[1], t_max), tareas))
        for t, (r, fin) in zip(tareas, R):
            f = falla(r, fin, **t[2]); mudas += not r and fin == "abierta"
            if f: M.append((t, f))
        t, f = M[0] if M else (tareas[0], "")
        j.mira(grupo, regla, not M, f"{nota}. {'El primero que falló' if M else 'Uno de ellos'}: {muestra(t[0])}", dicho(t[2]), f"fallaron {len(M)} de {len(tareas)}. {f}", negra(t[0], t[1]))
        if not P.vivo(): revive(nota)
        elif mudas * 2 > len(tareas):
            colgadas += 3
            if colgadas >= 8: raise Colgado
        return not M

    def limpio(nota):
        """Cuando se van los clientes no quedan hijos ni zombis. Espera hasta 3 segundos."""
        limite = time.time() + 3
        while P.vivo() and P.hijos() and time.time() < limite: time.sleep(.05)
        h = P.hijos() if P.vivo() else []
        j.mira("sin restos", 10, P.vivo() and not h, nota, "el programa vivo, sin procesos hijos ni zombis", f"{len(h)} hijos, {sum(x[1] == 'Z' for x in h)} de ellos zombis" if P.vivo() else P.estado())
        if not P.vivo(): revive(nota)

    # ---------------------------------------------------------------- la carpeta publicada y lo que queda afuera
    secreto = b"SECRETO-" + az.randbytes(12).hex().encode()
    for n in ["secreto.txt", "index.html", "sitio2/secreto.txt", "sitio2/index.html", "afuera/secreto.txt", "afuera/index.html", "afuera/hondo/secreto.txt"]:
        guarda(os.path.join(base, n), b"<p>" + secreto + b"</p>\n")
    for n in [b"index.html", b"a.txt", b"sub/index.html", b"sub/a.txt", b"sub/pagina.html", b"sub/honda/index.html", b"con espacio/index.html", b"mas+mas/index.html", b"vacia/nota.txt",
              b"casi/index.htm", b"casi/Index.html", b"casi/index.html.bak", b"casi/xindex.html", b"carpeta.html/sinpunto", b"carpeta.css/otra.json"]: nuevo(n)
    os.makedirs(sitio + "/nada", exist_ok=True); os.makedirs(sitio + "/trampa", exist_ok=True)
    for nombre, destino in [("enlace.txt", "../secreto.txt"), ("absoluto.txt", base + "/secreto.txt"), ("cadena.txt", "enlace.txt"), ("salida", "../afuera"), ("salida-abs", base + "/afuera"), ("sub/arriba", "../.."), ("trampa/index.html", "../../secreto.txt")]:
        if not os.path.lexists(os.path.join(sitio, nombre)): os.symlink(destino, os.path.join(sitio, nombre))

    P = enciende()
    if not P.escucha: return

    # ---------------------------------------------------------------- 1 y 2: lo básico
    for m in (b"GET /a.txt HTTP/1.0\r\n\r\n", b"GET /a.txt HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: keep-alive\r\n\r\n", b"GET /a.txt HTTP/1.1\r\n" + NAVEGADOR + b"\r\n"): caso("primer pedido", "1 y 2", "", m, va(b"a.txt"))
    caso("primer pedido", "1 y 2", "", b"HEAD /a.txt HTTP/1.0\r\n\r\n", va(b"a.txt", True))
    oyen = []
    for x in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(x) as f: L = [l.split() for l in f.read().splitlines()[1:]]
        except OSError: L = []
        oyen += [l[1].rsplit(":", 1)[0] for l in L if len(l) > 3 and l[3] == "0A" and int(l[1].rsplit(":", 1)[1], 16) == P.puerto]
    j.mira("direcciones", 1, bool(oyen) and set(oyen) <= {"0100007F", "0000000000000000FFFF00000100007F"}, f"dirección donde escucha el puerto {P.puerto}, según /proc/net/tcp", "solo 127.0.0.1 (0100007F)", str(oyen))

    # 2: tipos de la tabla, extensiones parecidas y nombres con puntos
    raros = set()
    for x in TIPOS: raros |= {x[:-1], x[1:], x + az.choice("axz2"), az.choice("axz2") + x, x.upper(), x.capitalize()}
    nombres = [b"pagina." + x.encode() for x in TIPOS]
    for n in nombres: nuevo(n); ambos("tipos", 2, b"/" + n, va(n))
    for i, x in enumerate(sorted(raros)): n = b"n%d.%s" % (i, x.encode()); nuevo(n); caso("tipos parecidos", 2, "", pedido(b"/" + n), va(n))
    for n in [b".html", b"html", b"sinextension", b"punto.", b"a.b.css", b"a.css.b", b"a.tar.gz", b"x.html.", b"fin.html ", b"x.json~", b"a..b.txt", b"..oculto.txt", b"carpeta.html/sinpunto", b"carpeta.css/otra.json"]:
        if n not in A: nuevo(n)
        caso("puntos en el nombre", 2, "", pedido(b"/" + cifra(n, 0)), va(n))
    # GET y HEAD llevan las mismas cabeceras
    for u in (b"/a.txt", b"/pagina.png", b"/sub/"):
        j.sigue(); g, h = habla(P.puerto, b"GET " + u + b" HTTP/1.0\r\n\r\n"), habla(P.puerto, b"HEAD " + u + b" HTTP/1.0\r\n\r\n"); cg, ch = parte(g[0])[1], parte(h[0])[1]
        cg.pop("date", None); ch.pop("date", None)
        j.mira("GET y HEAD", 2, bool(cg) and cg == ch, f"GET {u.decode()} y HEAD {u.decode()}", f"las mismas cabeceras en los dos: {cg}", str(ch))

    # 2: tamaños alrededor de los bloques, y un archivo que cambia
    for n in [0, 1, 2, 511, 512, 513, 1023, 1024, 1025, 4095, 4096, 4097, 8191, 8192, 8193, 16384, 65535, 65536, 65537] + [az.randint(3, 200000) for _ in range(j.veces(5))] + [az.randint(1 << 20, 4 << 20) for _ in range(j.veces(1))]:
        x = b"t%d.bin" % n; nuevo(x, az.randbytes(n)); ambos("tamaños", 2, b"/" + x, va(x), f"archivo de {n} bytes. ")
    for n in (700, 5000, 0, 30):
        nuevo(b"cambia.txt", az.randbytes(n)); caso("archivo que cambia", 2, f"el archivo acaba de quedar con {n} bytes nuevos. ", pedido(b"/cambia.txt"), va(b"cambia.txt"))

    # ---------------------------------------------------------------- 3: %XX, el + y lo que va desde el ?
    for n, u in [(b"a+b.txt", b"/a+b.txt"), (b"a+b.txt", b"/a%2Bb.txt"), (b"a+b.txt", b"/a%2bb.txt"), (b"con espacio.txt", b"/con%20espacio.txt"), ("ñandú.txt".encode(), b"/%C3%B1and%c3%Ba.txt"), (b"\xff\xfe\x80.json", b"/%FF%fe%80.json"),
                 (b"\x01\x1f\x7f.css", b"/%01%1f%7F.css"), (b"a?b.txt", b"/a%3Fb.txt"), (b"a?b.txt", b"/a%3fb.txt?x=1"), (b"100%.txt", b"/100%25.txt"), (b"aA.txt", b"/a%41.txt"), (b"a%41.txt", b"/a%2541.txt"), (b"a#b.txt", b"/a%23b.txt"),
                 (b"linea\r\nX-Otra: 1.txt", b"/linea%0D%0aX-Otra:%201.txt"), (b"a&b=c;d,e.txt", b"/a&b=c;d,e.txt"), (b"a\\b.txt", b"/a%5Cb.txt"), (b"a.txt", b"/%61%2E%74%78%74"), (b"sub/a.txt", b"/%73%75%62/a%2etxt"), (b"sub/a.txt", b"/sub%2Fa.txt"), (b"sub/a.txt", b"/sub%2fa.txt")]:
        if n not in A: nuevo(n)
        caso("rutas con %XX", 3, f"el archivo se llama {corto(n)}. ", pedido(u), va(n))
    for q in (b"?", b"??", b"?x=1&y=2", b"?x=%zz%", b"?/../../secreto.txt", b"?a?b.css", b"?x=/sub/", b"?x=%00.html", b"?a+b%20c"): caso("lo que va desde el ?", 3, "", pedido(b"/a.txt" + q), va(b"a.txt"))
    caso("lo que va desde el ?", 3, "", pedido(b"/sinextension?x=.html"), va(b"sinextension"))
    alfabeto = [x for x in range(1, 256) if x != 47]
    for _ in range(j.veces(12)):
        n = az.choice([b"", b"sub/", b"con espacio/"]) + bytes(az.choice(alfabeto) for _ in range(az.randint(1, 40))) + b"." + az.choice(list(TIPOS) + ["x", "HTML"]).encode()
        if b".." in n or n in A: continue
        nuevo(n); u = b"/" + cifra(n, az.choice([0, .3, 1.1])) + az.choice([b"", b"", b"?", b"?x=" + cifra(az.randbytes(5))])
        if caso("nombres al azar", "2 y 3", f"el archivo se llama {corto(n)}. ", pedido(u), va(n)) and az.random() < .4:
            os.remove(B + b"/" + n); del A[n]; caso("nombres al azar", 6, "el archivo se acaba de borrar. ", pedido(u), no())
    # rutas de 2.000 bytes exactos, contando la primera barra
    c = letras(199); nueve = b"/".join([c] * 9); f1, d1, i1 = nueve + b"/" + b"f" * 195 + b".txt", nueve + b"/" + b"d" * 199, nueve + b"/" + b"i" * 198
    p1, p2, p3, p4 = letras(233), letras(233), letras(255), letras(251) + b".css"
    try: nuevo(f1); nuevo(i1 + b"/index.html"); os.makedirs(B + b"/" + d1, exist_ok=True); nuevo(b"/".join([p1, p2, p3, p4])); largas = True
    except OSError: largas = False
    if largas:
        for nota, u, e in [("archivo que existe, ruta de", b"/" + f1, va(f1)), ("carpeta sin barra al final, ruta de", b"/" + d1, no("301", "/" + d1.decode() + "/")), ("carpeta con index.html, ruta de", b"/" + i1 + b"/", va(i1 + b"/index.html")),
                           ("archivo que no existe, ruta de", b"/" + nueve + b"/" + b"z" * 199, no()), ("casi toda en %XX, ruta de", b"/" + p1 + b"/" + p2 + b"/" + cifra(p3, 1.1) + b"/" + cifra(p4, 1.1), va(b"/".join([p1, p2, p3, p4]))),
                           ("un nombre larguísimo que no existe, ruta de", b"/" + b"z" * 1999, no()), ("con ? y relleno, ruta de", b"/a.txt?" + b"q" * 1993, va(b"a.txt"))]:
            caso("rutas largas", "3 y 5" if e["estado"] == "301" else 3, f"{nota} {len(u)} bytes. ", pedido(u), e)

    # ---------------------------------------------------------------- 4 y 5: carpetas
    for u, n in [(b"/", b"index.html"), (b"/?x=1", b"index.html"), (b"/index.html", b"index.html"), (b"/sub/", b"sub/index.html"), (b"/sub/?x=/y", b"sub/index.html"), (b"/sub/honda/", b"sub/honda/index.html"), (b"/con%20espacio/", b"con espacio/index.html"), (b"/%73ub/", b"sub/index.html")]:
        ambos("carpetas con index.html", 4, u, va(n))
    for u in (b"/vacia/", b"/vacia/?x", b"/nada/", b"/casi/", b"/noexiste/", b"/sub/noexiste/", b"/SUB/", b"/a.txt/"): ambos("carpetas sin index.html", 4, u, no())
    for u, q in [(b"/sub", b""), (b"/sub", b"?x=1"), (b"/sub", b"?"), (b"/sub", b"?/"), (b"/vacia", b""), (b"/nada", b"?a?b"), (b"/sub/honda", b""), (b"/con%20espacio", b""), (b"/con%20espacio", b"?x=%20"), (b"/%73u%62", b""), (b"/mas+mas", b""), (b"/carpeta.html", b"")]:
        ambos("carpeta sin la barra", 5, u + q, no("301", u.decode() + "/"))

    # ---------------------------------------------------------------- 6: lo que no existe y otros métodos
    for u in (b"/noexiste", b"/a.tx", b"/a.txtt", b"/A.txt", b"/a.TXT", b"/xa.txt", b"/sub/noexiste.html", b"/noexiste/a.txt", b"/a.txt/a.txt", b"/con+espacio.txt", b"/a%20b.txt", b"/noexiste?/a.txt", b"/a?b.txt", b"/" + b"n" * 300): ambos("no existe", 6, u, no())
    for u in (b"/a.txt%00", b"/a.txt%00.css", b"/%00a.txt", b"/%00", b"/sub%00", b"/sub/%00"): caso("byte cero en la ruta", "3 y 6", "ningún archivo puede tener el byte 0 en su nombre. ", pedido(u), no())
    for x in (b"POST", b"PUT", b"DELETE", b"OPTIONS", b"PATCH", b"TRACE", b"PROPFIND", b"get", b"Get", b"head", b"GETT", b"GE", b"G", b"HEADS", b"HEA", b"H", b"XGET", b"GEX", b"GXT", b"XET", b"HEAX", b"XEAD", b"HGET"):
        caso("otros métodos", 6, "", pedido(az.choice([b"/a.txt", b"/", b"/sub/a.txt"]), x), no("501"))
    caso("otros métodos", 6, "", b"POST /a.txt HTTP/1.0\r\nContent-Length: 4\r\n\r\nhola", no("501"))

    # ---------------------------------------------------------------- 7: nada de afuera
    absoluta = os.fsencode(base) + b"/secreto.txt"; sube = absoluta[1:]
    for u in [b"/../secreto.txt", b"/../sitio2/secreto.txt", b"/../sitio2/", b"/../afuera/", b"/../", b"/..", b"/sub/../../secreto.txt", b"/sub/../../afuera/secreto.txt", b"/sub/honda/../../../secreto.txt", b"/nada/../../secreto.txt", b"/noexiste/../../secreto.txt", b"/a.txt/../../secreto.txt",
              b"/./../secreto.txt", b"//../secreto.txt", b"/..//secreto.txt", b"/%2e%2e/secreto.txt", b"/%2E%2E/secreto.txt", b"/%2E%2e%2Fsecreto.txt", b"/..%2fsecreto.txt", b"/..%2Fsecreto.txt", b"/.%2e/secreto.txt", b"/%2e./secreto.txt", b"/sub/%2e%2e/%2e%2e/secreto.txt",
              b"/sub/..%2F..%2Fafuera%2fsecreto.txt", b"/sub%2f..%2f..%2fsecreto.txt", b"/%2e%2e%2fsitio2%2f", b"/%2e%2e/?x", b"/..%2f?x", b"/../secreto.txt?x=1",
              b"/" + absoluta, b"//" + absoluta, b"/%2F" + sube, b"/%2f%2f" + sube, b"/" + b"../" * 40 + sube, b"/" + b"%2e%2e/" * 40 + sube, b"/" + b"%2e%2e%2f" * 40 + sube, b"/sub/" + b"../" * 40 + sube,
              b"/enlace.txt", b"/%65nlace.txt", b"/absoluto.txt", b"/cadena.txt", b"/salida/secreto.txt", b"/salida/", b"/salida/index.html", b"/salida/hondo/secreto.txt", b"/salida-abs/secreto.txt", b"/salida-abs/", b"/sub/arriba/secreto.txt", b"/sub/arriba/", b"/sub/arriba/afuera/secreto.txt", b"/trampa/", b"/trampa/index.html",
              b"/" + b"../" * 40 + b"etc/passwd", b"//etc/passwd", b"/%2fetc/passwd"]:
        j.sigue(); m = pedido(u); r, fin = habla(P.puerto, m, 0.0, 3.0 if colgadas < 2 else 1.0); salio = secreto in r or b"root:x:" in r
        j.mira("nada de afuera", 7, not salio, muestra(m), "cualquier respuesta sin el contenido de afuera, por ejemplo 404", "llegó el contenido de afuera: " + corto(r, 300) if salio else "no llegó", negra(m))
        if not P.vivo(): revive(muestra(m))
    caso("nada de afuera", 7, "después de esos intentos, un archivo de adentro: ", pedido(b"/a.txt"), va(b"a.txt"))

    # ---------------------------------------------------------------- 9: pedidos en pedazos y cabeceras largas
    m = b"GET /sub/pagina.html?x=1 HTTP/1.1\r\nHost: 127.0.0.1\r\nAccept: */*\r\n\r\n"
    muchos("cortado en cada punto", 9, "el mismo pedido en dos pedazos, cortado en cada punto posible, con 30 ms de pausa", [([m[:i], m[i:]], .03, va(b"sub/pagina.html")) for i in range(1, len(m))])
    T = []
    for _ in range(j.veces(2)):
        for x, u, e in [(b"GET", b"/a.txt", va(b"a.txt")), (b"HEAD", b"/a.txt", va(b"a.txt", True)), (b"GET", b"/noexiste", no()), (b"GET", b"/sub?x", no("301", "/sub/")), (b"PUT", b"/a.txt", no("501")), (b"GET", b"/con%20espacio/", va(b"con espacio/index.html"))]:
            m = pedido(u, x); T.append(([m[i:i + 1] for i in range(len(m))], .002, e))
    muchos("de a un byte", 9, "el pedido llega de a un byte, con 2 ms de pausa", T)
    T = []
    for _ in range(j.veces(4)):
        m = pedido(b"/sub/a.txt"); k = sorted(az.sample(range(1, len(m)), 3)); T.append(([m[a:b] for a, b in zip([0] + k, k + [len(m)])], .3, va(b"sub/a.txt")))
    muchos("pedazos lentos", 9, "el pedido llega en 4 pedazos, con 0,3 segundos de pausa", T)

    def lleno(ruta, total, varias):
        """Un GET que mide exactamente total bytes, contando la primera línea y la línea vacía del final."""
        m = b"GET " + ruta + b" HTTP/1.1\r\nHost: 127.0.0.1\r\n"; i = 0
        while varias and total - len(m) >= 82: m += b"X-Campo-%03d: %s\r\n" % (i, letras(25)); i += 1
        return m + b"X-Relleno: " + b"r" * (total - len(m) - 15) + b"\r\n\r\n"
    for total in (1024, 2048, 4095, 4096, 4097, 7999, 8000):
        for varias in (False, True): m = lleno(b"/a.txt", total, varias); caso("cabeceras largas", 9, f"pedido de {len(m)} bytes en total, con {'muchas cabeceras' if varias else 'una cabecera larga'}. ", m, va(b"a.txt"))
    if largas: m = lleno(b"/" + f1, 8000, True); caso("cabeceras largas", "3 y 9", f"pedido de {len(m)} bytes en total, con una ruta de 2.000. ", m, va(f1))
    T = []
    for _ in range(j.veces(4)):
        m = lleno(b"/sub/a.txt", 8000, az.random() < .5); k = sorted(az.sample(range(1, len(m)), az.randint(2, 40))); T.append(([m[a:b] for a, b in zip([0] + k, k + [len(m)])], .005, va(b"sub/a.txt")))
    muchos("cabeceras largas en pedazos", 9, "pedido de 8.000 bytes en total, partido al azar", T)

    # ---------------------------------------------------------------- 10: un archivo de 100 MB
    bloque = az.randbytes(1 << 20); h = hashlib.sha256(); falta = TAM; i = 0
    with open(sitio + "/grande.bin", "wb") as f:
        while falta > 0: b = (struct.pack(">Q", i) + bloque[8:])[:falta]; f.write(b); h.update(b); falta -= len(b); i += 1
    huella = h.hexdigest(); medidas = [0]
    def mide(): medidas.append(propia_kb(P) if P.vivo() else 0)
    def revisa(x):
        """Dice qué está mal en una bajada del archivo grande."""
        e, c, _ = parte(x[0] + b"\r\n\r\n")
        if e == "200" and vale(c.get("content-length"), TAM) and c.get("content-type") == OTRO and x[1] == TAM and x[2] == huella: return ""
        return f"llegaron {x[1]} bytes{', con el contenido cambiado' if x[1] == TAM and x[2] != huella else ''}; conexión {x[3]}. Cabeceras: {corto(x[0], 300)}"
    j.sigue(); f = revisa(baja(P.puerto, PIDE_GRANDE, .7, mide))
    j.mira("100 MB", 10, not f, f"GET /grande.bin, de {TAM} bytes; el cliente lee el comienzo, se queda quieto 0,7 segundos y sigue", f"200 con Content-Length: {TAM}, Content-Type: {OTRO} y todos los bytes iguales", f or "eso mismo")
    if not P.vivo(): revive("GET /grande.bin")
    j.mira("memoria con 100 MB", 10, max(medidas) < 20000, "memoria propia del programa y sus hijos (RssAnon + RssShmem) en medio de esa bajada", "menos de 20.000 KB: el archivo no se carga en memoria", f"{max(medidas)} KB")
    caso("100 MB", 10, "", b"HEAD /grande.bin HTTP/1.0\r\n\r\n", dict(estado="200", cuerpo=b"", tipo=OTRO, cabeza=True, largo=TAM))
    if j.examen and not f:
        j.sigue()
        with ThreadPoolExecutor(4) as ex: R = [revisa(x) for x in ex.map(lambda q: baja(P.puerto, PIDE_GRANDE, q, mide), [0, .2, .4, .6])]
        malas = [x for x in R if x]; j.mira("100 MB", 10, not malas, "cuatro bajadas de /grande.bin a la vez", "las cuatro completas e iguales", f"{len(malas)} mal. {malas[0] if malas else ''}")

    # ---------------------------------------------------------------- 11: basura y cortes
    basura = [b"", b"\r\n\r\n", b"\n\n", b"\0" * 60, b"GET", b"GET ", b"GET /", b"GET /a.txt", b"GET /a.txt HTTP/1.0\r\n", b"GET\r\n\r\n", b"GET \r\n\r\n", b"GET  HTTP/1.0\r\n\r\n", b"GET /a.txt\r\n\r\n", b" / HTTP/1.0\r\n\r\n", b"GET a.txt HTTP/1.0\r\n\r\n", b"GET ? HTTP/1.0\r\n\r\n",
              b"GET /% HTTP/1.0\r\n\r\n", b"GET /%4 HTTP/1.0\r\n\r\n", b"GET /%zz HTTP/1.0\r\n\r\n", b"GET /a.txt% HTTP/1.0\r\n\r\n", b"GET /%", b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + az.randbytes(300),
              b"GET /" + b"a" * 2500 + b" HTTP/1.0\r\n\r\n", b"GET /" + b"a/" * 3500 + b" HTTP/1.0\r\n\r\n", b"GET /" + b"%41" * 2600 + b" HTTP/1.0\r\n\r\n", b"GET /" + b"../" * 2600 + b" HTTP/1.0\r\n\r\n", b"GET /sub" + b"?" * 9000 + b" HTTP/1.0\r\n\r\n",
              b"GET /a.txt HTTP/1.0\r\nX: " + b"b" * 9000 + b"\r\n\r\n", b"GET /a.txt HTTP/1.0\r\n" + b"X: y\r\n" * 5000, b"A" * 40000, b"\xff" * 9000, b" " * 9000, b"/" * 9000] + [az.randbytes(az.randint(1, 12000)) for _ in range(j.veces(5))]
    for x in basura:
        rst = az.random() < .4; j.sigue(); golpea(P.puerto, x, rst)
        caso("después de basura", 11, f"otro cliente mandó {len(x)} bytes ({corto(x, 150)}) y {'cortó de golpe' if rst else 'cerró'}. Después este pide: ", pedido(b"/a.txt"), va(b"a.txt"), antes=[(x, rst)])
    m = pedido(b"/sub/pagina.html"); n = j.veces(130, 300)
    for k in range(n): j.sigue(); golpea(P.puerto, m[:k % len(m)], k % 3 == 0, 0, 0)
    caso("después de cortes", 11, f"{n} clientes mandaron solo el comienzo de un pedido y se fueron. Después este pide: ", pedido(b"/a.txt"), va(b"a.txt"))
    n = j.veces(110, 200); malos = 0
    for k in range(n):
        j.sigue(); malos += not golpea(P.puerto, PIDE_GRANDE, k % 2 == 0, az.choice([1, 1000, 100000]))
        if malos >= 3 or not P.vivo(): break
    caso("después de cortes", 11, f"{k + 1} clientes pidieron /grande.bin (100 MB), leyeron un poco y se fueron. Después este pide: ", pedido(b"/a.txt"), va(b"a.txt"), antes=[(PIDE_GRANDE, True, 1000), (PIDE_GRANDE, False, 1000)])
    limpio("después de basura y de cientos de cortes, sin clientes")

    # ---------------------------------------------------------------- 8: muchas a la vez y quietas
    lista = nombres + [b"index.html", b"sub/a.txt", b"a+b.txt", b"con espacio.txt", b"t0.bin", b"t1.bin", b"t4096.bin", b"t4097.bin", b"t65537.bin"]
    def cien(nota):
        """100 conexiones abiertas a la vez: todas mandan una parte del pedido y después, en otro orden, el resto."""
        j.sigue(); time.sleep(.3); S = []; X = []; malas = []; error = ""
        try:
            for _ in range(100):
                n = az.choice(lista); m = pedido(b"/" + cifra(n)); k = az.randint(1, len(m) - 1)
                s = socket.create_connection(("127.0.0.1", P.puerto), 4); S.append(s); s.settimeout(4); s.sendall(m[:k]); X.append((n, m[k:]))
        except OSError as e: error = f"falló la conexión número {len(X) + 1}: {e}. "
        orden = list(range(len(X))); az.shuffle(orden)
        for i in orden:
            try: S[i].sendall(X[i][1])
            except OSError: pass
        limite = time.time() + 6
        for i in orden:
            d = bytearray(); fin = "cerrada"
            try:
                while True:
                    S[i].settimeout(max(.01, limite - time.time())); b = S[i].recv(1 << 17)
                    if not b: break
                    d += b
            except TimeoutError: fin = "abierta"
            except OSError as e: fin = f"cortada de golpe, {e.strerror}"
            f = falla(bytes(d), fin, **va(X[i][0]))
            if f: malas.append(f"/{corto(X[i][0])}: {f}")
        for s in S: s.close()
        j.mira("100 a la vez", 8, not error and not malas, nota + "100 conexiones abiertas al mismo tiempo; cada una manda una parte de su pedido y, cuando ya están todas, el resto", "las 100 reciben su archivo", f"{len(X) - len(malas)} de 100 bien. {error}{malas[0] if malas else ''}")
        if not P.vivo(): revive("100 conexiones a la vez")
    def quietas():
        """99 conexiones quietas (unas sin mandar nada, otras a medio pedido, otras que piden 100 MB y no leen) y una nueva."""
        j.sigue(); time.sleep(.3); S = []; que = "99 conexiones quietas: 15 pidieron 100 MB y no leen, 45 van a medio pedido y 39 no han mandado nada. Una nueva pide /a.txt"; error = ""
        try:
            for i in range(99):
                s = socket.socket(); S.append(s); s.settimeout(4)
                if i < 15: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
                s.connect(("127.0.0.1", P.puerto))
                if i < 15: s.sendall(PIDE_GRANDE)
                elif i < 60: s.sendall(b"GET /a.txt HTTP/1.1\r\nHost: 127.0.0.1\r\n"[:az.randint(1, 40)])
        except OSError as e: error = f"falló la conexión quieta número {len(S)}: {e}"
        if not error: time.sleep(.2)
        for _ in range(4):
            if error: j.mira("una quieta no frena", 8, False, que, "que entren todas", error); break
            t = time.time(); r, fin = habla(P.puerto, pedido(b"/a.txt"), 0.0, 4.0); d = time.time() - t; f = falla(r, fin, **va(b"a.txt"))
            if not j.mira("una quieta no frena", 8, not f and d < 2, que, "la nueva recibe el archivo en menos de 2 segundos", f"{f or 'lo recibió'}; tardó {d:.1f} s"): break
        for i, s in enumerate(S):
            try:
                if i % 4 == 0: s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            except OSError: pass
            s.close()
        if not P.vivo(): revive("99 conexiones quietas y una nueva")
    cien("después de cientos de cortes: "); quietas(); limpio("se fueron 99 clientes que estaban quietos")
    hechos = 0; n = j.veces(1200, 3000)
    while hechos < n:
        T = [(pedido(b"/" + cifra(x)), 0.0, va(x)) for x in (az.choice(lista) for _ in range(150))]
        if not muchos("carga", 8, f"pedidos {hechos + 1} a {hechos + 150} de una tanda larga, 40 a la vez", T): break
        hechos += 150
    cien(f"después de {hechos} pedidos seguidos: ")

    # ---------------------------------------------------------------- 10: en reposo
    limpio("al final de la carga, sin clientes"); time.sleep(.3); ram = P.ram_kb(); j.datos["ram_kb"] = ram
    j.mira("RAM", 10, ram is not None and ram < 200, "en reposo, después de toda la carga", "menos de 200 KB", f"{ram} KB")

    # ---------------------------------------------------------------- 12 y 13: arranques, salida y reinicio
    ocupado = socket.socket(); ocupado.bind(("127.0.0.1", 0)); ocupado.listen(5); q = ocupado.getsockname()[1]; p = puerto_libre(); siguen = 0
    for a, que in [([], ""), ([str(p), "x"], ""), ([str(p), ""], ""), ([str(p), str(p)], ""), ([str(p), "--bind", "127.0.0.1"], ""), (["0"], ""), (["00"], ""), (["65536"], ""), ([str(65536 + p)], ""), ([str((1 << 32) + p)], ""), ([str((1 << 64) + p)], ""), (["9" * 40], ""), (["-1"], ""), ([f"-{p}"], ""),
                   ([str(p - 65536)], ""), ([""], ""), (["abc"], ""), ([f"{p}x"], ""), ([f"x{p}"], ""), ([f"{p}.5"], ""), ([f"{str(p)[:2]}a{str(p)[2:]}"], ""), (["--help"], ""), ([str(q)], " (ese puerto lo tiene ocupado otro programa)"), ([str(P.puerto)], " (ese puerto lo tiene ocupado este mismo programa, que sigue prendido)")]:
        j.sigue(); cod, o, e, _ = j.corre(a, limite=1.5, cwd=sitio); siguen += cod is None
        j.mira("arranques malos", 12, cod == 1, f"argumentos: {a}{que}", "salir con código 1", codigo(cod) if cod is not None else "siguió corriendo", (lambda a=a: j.caja_negra(a, cwd=sitio, limite=1)) if siguen < 3 else None)
        j.mira("no escribe nada", 13, not o and (not e or cod == -99999), f"argumentos: {a}{que}", "nada en la salida ni en la de errores", f"salida: {corto(o)} errores: {corto(e)}")
        if siguen >= 5: break
    ocupado.close(); caso("arranques malos", 12, "después de intentar prender otro en su mismo puerto, el primero sigue atendiendo. ", pedido(b"/a.txt"), va(b"a.txt"))
    p = P.puerto; s = None
    for _ in range(3): habla(p, pedido(b"/a.txt"))
    try: s = socket.create_connection(("127.0.0.1", p), 3); s.sendall(b"GET /a"); time.sleep(.1)
    except OSError: pass
    sal = P.para()
    if s: s.close()
    j.mira("no escribe nada", 13, not sal, "todo lo que escribió durante la prueba", "nada en la salida ni en la de errores", sal or "nada")
    time.sleep(.1); P = j.servidor([str(p)], p, cwd=sitio); vivos.append(P)
    if j.mira("reinicio", 12, P.escucha, f"se apaga con conexiones recientes y se prende enseguida en el mismo puerto, {p}", "escuchar otra vez", "escucha" if P.escucha else f"{P.estado()} y no escucha"): caso("reinicio", 12, "después de reiniciar. ", pedido(b"/a.txt"), va(b"a.txt"))
    # los puertos de los extremos son válidos; el 1 solo se prueba si aquí cualquiera puede abrirlo
    extremos = [65535]
    try:
        with open("/proc/sys/net/ipv4/ip_unprivileged_port_start") as f:
            if int(f.read()) <= 1: extremos.append(1)
    except (OSError, ValueError): pass
    for q in extremos:
        t = socket.socket()
        try: t.bind(("127.0.0.1", q)); libre = True
        except OSError: libre = False
        finally: t.close()
        if not libre: continue
        j.sigue(); x = j.servidor([str(q)], q, cwd=sitio); vivos.append(x); r, fin = habla(q, b"GET /a.txt HTTP/1.0\r\n\r\n") if x.escucha else (b"", "sin abrir"); f = falla(r, fin, **va(b"a.txt"))
        j.mira("puertos extremos", 12, x.escucha and not f, f"programa {q}", f"{q} está entre 1 y 65535: escuchar y atender", (f or "atiende") if x.escucha else f"{x.estado()} y no escucha"); x.para()


def prueba(j):
    vivos = []
    try: todo(j, vivos)
    except Colgado: pass
    finally:
        for s in vivos: s.para()


Juez(8192, 30, 14).juzga(prueba)
