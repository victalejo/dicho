# Escrito por la IA el 2026-12-22 a partir de contrato.md (515a80b856ee).
import os, sys; sys.path.insert(0, os.environ.get("CAJA", "../../caja"))
from juezlib import *
import hashlib, hmac, resource, stat, string
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

MAX = 3145728
LIBRES = string.ascii_letters + string.digits + "-_.~"
ESCRIBE = ("write", "writev", "send", "sendto", "sendmsg", "sendmmsg", "pwrite64", "pwritev")
CL = "Content-Length"; XS = "X-Hub-Signature-256"; NM = "hub.mode"; NV = "hub.verify_token"; NC = "hub.challenge"

def firma(clave, cuerpo): return "sha256=" + hmac.new(clave.encode(), cuerpo, hashlib.sha256).hexdigest()
def arma(linea, cabeceras=(), cuerpo=b""): return "".join(x + "\r\n" for x in [linea, *cabeceras, ""]).encode("latin-1", "replace") + cuerpo
def junta(partes): return bytes(partes) if isinstance(partes, (bytes, bytearray)) else b"".join(partes)

def conecta(p, ip="127.0.0.1", t=3):
    c = socket.create_connection((ip, p), t); c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); return c

def lee(c, hasta):
    """Lee hasta que cierren o se acabe el tiempo. Devuelve (bytes, cómo quedó la conexión)."""
    d = bytearray()
    while True:
        falta = hasta - time.time()
        if falta <= 0: return bytes(d), "sigue abierta"
        try: c.settimeout(falta); b = c.recv(65536)
        except TimeoutError: return bytes(d), "sigue abierta"
        except OSError: return bytes(d), "cortada"
        if not b: return bytes(d), "cerrada"
        d += b
        if len(d) > 1 << 20: return bytes(d), "sigue abierta y no para de mandar"

def manda(p, partes, pausa=0.0, t=2.5, ip="127.0.0.1", corta=False):
    """Manda el pedido y lee la respuesta. Con corta=True cierra su mitad de la conexión después de mandar todo."""
    partes = [partes] if isinstance(partes, (bytes, bytearray)) else partes
    try: c = conecta(p, ip)
    except OSError as e: return b"", f"rechazada: {e}"
    try:
        try:
            for i, x in enumerate(partes):
                if i and pausa: time.sleep(pausa)
                c.sendall(x)
            if corta: c.shutdown(socket.SHUT_WR)
        except OSError: pass
        return lee(c, time.time() + t)
    finally: c.close()

def val(h, k):
    v = (h or {}).get(k)
    return None if v is None else (v.decode("latin-1") if isinstance(v, (bytes, bytearray)) else str(v)).strip()
def estado(r): return str(http(r[0])[0]) if r[0] else "nada"
def muestra(r): return f"{corto(r[0], 400)} [conexión {r[1]}]" if r[0] else f"no respondió nada [conexión {r[1]}]"

def escuchas(p):
    out = set()
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try: L = open(f).read().splitlines()[1:]
        except OSError: continue
        for l in L:
            c = l.split()
            if len(c) > 3 and c[3] == "0A" and int(c[1].rsplit(":", 1)[1], 16) == p: out.add(c[1].rsplit(":", 1)[0])
    return sorted(out)

def con_tope(n, f):
    """Corre f, que prende el programa, con un tope de n bytes por archivo. Con SIGXFSZ bloqueada, al pasar el tope write escribe solo una parte y después falla con EFBIG."""
    viejo = resource.getrlimit(resource.RLIMIT_FSIZE); mascara = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGXFSZ})
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (n, viejo[1])); return f()
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, viejo); signal.pthread_sigmask(signal.SIG_SETMASK, mascara)

def topado(pid, n):
    """Dice si el programa de verdad quedó con ese tope y sin que la señal lo pueda matar. Si no, el caso no sería justo."""
    try:
        with open(f"/proc/{pid}/status") as f: t = f.read()
        sorda = 0
        for k in ("SigBlk", "SigIgn"): sorda |= int(re.search(k + r":\s*([0-9a-fA-F]+)", t)[1], 16)
        return resource.prlimit(pid, resource.RLIMIT_FSIZE)[0] == n and (sorda >> (int(signal.SIGXFSZ) - 1)) & 1 == 1
    except (OSError, ValueError, TypeError, AttributeError): return False

def fds(s):
    """Lo que tiene abierto el proceso del programa que más archivos y conexiones tiene, o None si no se puede ver."""
    mejor = None
    try: pids = [s.p.pid] + [int(x[0]) for x in s.hijos()]
    except (OSError, ValueError, TypeError): return None
    for pid in pids:
        try: L = [os.readlink(f"/proc/{pid}/fd/{n}") for n in os.listdir(f"/proc/{pid}/fd")]
        except OSError: continue
        if mejor is None or len(L) > len(mejor): mejor = L
    return mejor

def punto(x): return x.startswith(".") and x not in (".", "..")
def orden(texto):
    """'' si guarda en el orden del contrato, el problema si no, o None si la caja negra no alcanza para saberlo."""
    L = []
    for l in texto.splitlines():
        m = re.search(r"([a-z_][a-z_0-9]*)\((.*)\)\s*=\s*(-?(?:0x[0-9a-fA-F]+|\d+))", l)
        if m: L.append((m[1], m[2], int(m[3], 16) if "x" in m[3] else int(m[3])))
    fd = {}; sync = []; escr = []; resp = []; ren = []; socks = set()
    for i, (f, a, r) in enumerate(L):
        n = [os.path.basename(x[1].rstrip("/")) for x in re.findall(r"""(['"])(.*?)\1""", a)]
        d = re.match(r"\s*(\d+)", a); d = int(d[1]) if d else None
        if f in ("open", "openat", "openat2", "creat") and r >= 0: fd[r] = punto(n[0]) if n else None
        elif f in ("accept", "accept4") and r >= 0: socks.add(r); fd.pop(r, None)
        elif f in ("fsync", "fdatasync") and r == 0: sync.append((i, fd.get(d)))
        elif f.startswith("rename") and r == 0 and len(n) > 1 and n[-1].endswith(".json"): ren.append((i, n))
        elif f in ESCRIBE:
            if "HTTP/1.1 200" in a or (d in socks and fd.get(d) is None): resp.append(i)
            elif fd.get(d): escr.append(i)
    if not ren:
        if any(f.startswith("rename") and r == 0 for f, _, r in L) or ".json" not in texto: return None
        return "el archivo .json no aparece por un rename desde un nombre que empieza por punto"
    i, n = ren[0]
    if not punto(n[0]): return f"renombra desde {n[0]!r}, que no empieza por punto"
    ult = max([k for k in escr if k < i], default=-1)
    if not any(ult < k < i and e is not False for k, e in sync): return "no hace fsync del archivo después de escribirlo y antes de renombrarlo"
    fin = resp[0] if resp else len(L)
    if fin < i: return "responde antes de renombrar"
    if not any(i < k < fin and e is not True for k, e in sync): return "no hace fsync de la carpeta después de renombrar y antes de responder 200"
    return ""

def prueba(j):
    az = j.azar; ini = time.time(); abiertos = []; cajas = [0]; visto = set(); nd = [0]; fondo = ThreadPoolExecutor(3)
    CLAVE = "clave" + "".join(az.choices(LIBRES, k=az.randint(5, 30)))
    TOKEN = "Tok" + "".join(az.choices(string.ascii_letters + string.digits, k=az.randint(8, 24)))
    CAMINO = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    def amb(clave=None, token=None): return {**CAMINO, "WA_SECRET": clave or CLAVE, "WA_TOKEN": token or TOKEN}
    def carpeta(nombre="b"):
        nd[0] += 1; d = os.path.join(os.path.abspath(j.tmp), f"{nombre}{nd[0]}"); os.makedirs(d); return d
    def limitada(f):
        def g():
            if cajas[0] >= 5 or time.time() - ini > (75 if j.examen else 20): return "(sin caja negra: este informe ya trae otras)"
            cajas[0] += 1; return f()
        return g
    def negra(pedido, pausa=0.0, env=None):
        def f():
            d = carpeta("n"); p = puerto_libre()
            return j.caja_negra([str(p), d], accion=lambda: manda(p, pedido, pausa, 1.5), env=env or amb(), limite=3, espera_puerto=p)
        return limitada(f)
    def prende(dir, puerto=None, env=None, cwd=None, todas=False, que="", rgl=1, real=None):
        p = puerto or puerto_libre(); a = [(":" if todas else "") + str(p), dir]; env = env or amb()
        s = j.servidor(a, p, env=env, cwd=cwd); abiertos.append(s); s.puerto = p; s.dir = real or dir
        s.fd0 = fds(s) if s.escucha and s.vivo() else None; s.hijos0 = len(s.hijos()) if s.escucha and s.vivo() else 0
        j.mira("arranque", rgl, s.escucha, f"programa {a[0]} {dir} {que}", f"escuchar en el puerto {p}", s.estado() + " y no escucha", limitada(lambda: j.caja_negra(a, env=env, cwd=cwd, limite=1)))
        return s
    def lista(d):
        try: return set(os.listdir(d))
        except OSError: return set()
    def borra(d, antes):
        for n in lista(d) - antes:
            try: os.unlink(os.path.join(d, n))
            except OSError: pass
    def limpio(d, antes, seg=1.2):
        t = time.time()
        while True:
            n = sorted(lista(d) - antes)
            if not n: return ""
            if time.time() - t > seg: return f"quedaron {len(n)} archivos: " + ", ".join(n[:5])
            time.sleep(.03)
    def ficha(d, n):
        try:
            st = os.lstat(os.path.join(d, n)); m = stat.S_IMODE(st.st_mode)
            if n.startswith(".") or not n.endswith(".json"): return f"hay un archivo nuevo llamado {n!r}", b""
            if not stat.S_ISREG(st.st_mode): return f"{n} no es un archivo normal", b""
            if m != 0o600: return f"{n} tiene permisos {m:04o}", b""
            with open(os.path.join(d, n), "rb") as f: return "", f.read()
        except OSError as e: return f"no se pudo leer {n}: {e}", b""
    def guardado(d, antes, cuerpos):
        nuevos = sorted(lista(d) - antes); F = [ficha(d, n) for n in nuevos]; malos = [x for x, _ in F if x]
        if malos: return malos[0]
        tiene, debe = Counter(b for _, b in F), Counter(cuerpos)
        if tiene == debe: return ""
        if len(F) == 1 and len(cuerpos) == 1: return f"el archivo {nuevos[0]} tiene {len(F[0][1])} bytes y el cuerpo {len(cuerpos[0])}: {corto(F[0][1][:300], 200)}"
        return f"{len(F)} archivos nuevos para {len(cuerpos)} mensajes; faltan {sum((debe - tiene).values())} y sobran {sum((tiene - debe).values())}"
    def forma(r, q):
        d, fin = r
        if not d: return
        e, h, b = http(d); b = b or b""; x = ""; largo = val(h, "content-length"); cab, sep, _ = d.partition(b"\r\n\r\n")
        largos = sorted({y.strip() for y in re.findall(rb"(?im)^content-length:([^\r\n]*)", cab)})
        if not d.startswith(b"HTTP/1.1 "): x = "no empieza por HTTP/1.1"
        elif not sep or not re.fullmatch(rb"HTTP/1\.1 \d{3}(?: [^\r\n]*)?(?:\r\n[!-9;-~]+:[^\r\n]*)*", cab): x = "las cabeceras están mal armadas: cada línea es 'Nombre: valor' y termina en \\r\\n, y al final va una línea vacía"
        elif (val(h, "connection") or "").lower() != "close": x = f"Connection vale {val(h, 'connection')!r}"
        elif fin.startswith("sigue"): x = "respondió pero la conexión siguió abierta"
        elif len(largos) > 1: x = f"trae varios Content-Length distintos: {largos}"
        elif not b and largo != "0": x = f"no tiene cuerpo y Content-Length vale {largo!r}"
        elif b and largo is not None and largo != str(len(b)): x = f"el cuerpo mide {len(b)} bytes y Content-Length dice {largo}"
        if (str(e), x) in visto: return
        visto.add((str(e), x)); j.mira("forma de la respuesta", 2, not x, corto(q[:2000], 500), "HTTP/1.1, Connection: close, cerrar al terminar y Content-Length: 0 si no hay cuerpo", f"{x}. Respuesta: {muestra(r)}")
    def ruta(): return az.choice(["/", "/webhook", "/a/b/c.php", "/whatsapp/" + "".join(az.choices(string.ascii_lowercase, k=6))])
    def codifica(b, modo):
        s = ""
        for x in b:
            if x == 32 and modo != 1 and az.random() < .5: s += "+"
            elif chr(x) in LIBRES and (modo == 0 or modo == 2 and az.random() < .6): s += chr(x)
            else: s += "%" + "".join(az.choice([y, y.upper()]) for y in "%02x" % x)
        return s
    def casi(n):
        """El mismo nombre con una sola letra distinta, una vez por cada posición."""
        return [n[:i] + az.choice([x for x in string.ascii_lowercase + string.digits + "_" if x != n[i].lower()]) + n[i + 1:] for i in range(len(n))]
    def trozos(q, n):
        k = sorted(az.sample(range(1, len(q)), min(n - 1, len(q) - 1))); return [q[a:b] for a, b in zip([0] + k, k + [len(q)])]
    def get(que, params, quiere="200", reto=b"", camino=None, pausa=0.0, srv=None, env=None, regla=4, mas=(), cuerpo=b"", corta=False):
        j.sigue(); s = srv or S; q = arma(f"GET {camino or ruta() + '?'}{'&'.join(params)} HTTP/1.1", ["Host: buzon", *mas], cuerpo); p = trozos(q, len(q)) if pausa else q
        r = manda(s.puerto, p, pausa, corta=corta); e, h, b = http(r[0]) if r[0] else ("nada", {}, b""); tipo = (val(h, "content-type") or "").split(";")[0].strip().lower()
        ok = j.mira("verificación" if regla == 4 else "GET", regla, str(e) == quiere and (quiere != "200" or ((b or b"") == reto and tipo == "text/plain")), f"{que}. Pedido ({len(q)} bytes): {corto(q, 600)}",
                    "responder 403" if quiere == "403" else f"responder 200 con Content-Type: text/plain y {len(reto)} bytes de cuerpo: {corto(reto, 200)}", muestra(r), negra(p, pausa, env))
        forma(r, q); return ok
    def p_post(cuerpo, sello=None, largo=None, antes=(), medio=(), despues=(), camino=None):
        c = ["Host: buzon", "User-Agent: facebookexternalua", "Content-Type: application/json", *antes]
        if largo is not False: c.append(f"Content-Length: {len(cuerpo) if largo is None else largo}")
        c += list(medio)
        if sello is not False: c.append("X-Hub-Signature-256: " + (firma(CLAVE, cuerpo) if sello is None else sello))
        return arma(f"POST {camino or ruta()} HTTP/1.1", c + list(despues), cuerpo)
    def con(cab, cuerpo): return arma("POST /w HTTP/1.1", ["Host: buzon", *cab], cuerpo)
    def post(grupo, regla, que, pedido, quiere="200", cuerpo=None, pausa=0.0, t=2.5, srv=None, env=None, corta=False, repetir=True):
        j.sigue(); s = srv or S; antes = lista(s.dir); r = manda(s.puerto, pedido, pausa, t, corta=corta); e = estado(r); q = junta(pedido); Q = quiere.split()
        txt = f"{que}. Pedido ({len(q)} bytes): {corto(q[:2500], 700)}"; rep = negra(pedido, pausa, env) if repetir else None
        ok = j.mira(grupo, regla, e in Q, txt, "responder " + " o ".join(Q), muestra(r), rep); forma(r, q)
        if ok and e == "200": x = guardado(s.dir, antes, [cuerpo]); ok = j.mira(grupo, 6, not x, txt, "un solo archivo nuevo terminado en .json, con permisos 0600 y los bytes exactos del cuerpo, ya en la carpeta al llegar el 200", x, rep)
        elif ok: x = limpio(s.dir, antes); ok = j.mira(grupo, "5.4" if e == "401" else regla, not x, txt, f"responder {e} sin dejar nada nuevo en la carpeta", x, rep)
        borra(s.dir, antes); return ok
    def lote(grupo, regla, que, pares, hilos, pausa=0.0, seg=6.0):
        j.sigue(); d = S.dir; p = S.puerto; antes = lista(d); hasta = time.time() + seg
        def una(x): return manda(p, x[0], pausa, max(.1, min(4, hasta - time.time())))
        with ThreadPoolExecutor(hilos) as ex: R = list(ex.map(una, pares))
        malos = [i for i, r in enumerate(R) if estado(r) != "200"]; i = malos[0] if malos else 0; q = pares[i][0]
        cual = f"en pedazos de {[len(x) for x in q][:12]} bytes" if not isinstance(q, bytes) else "de una vez"
        ok = j.mira(grupo, regla, not malos, f"{que}. Pedido {i + 1} de {len(pares)}, {cual}: {corto(junta(q)[:2000], 500)}", "200 en todos", f"{len(malos)} sin 200; el primero: {muestra(R[i])}", negra(q, pausa))
        if ok: x = guardado(d, antes, [c for _, c in pares]); ok = j.mira(grupo, 6, not x, que, "cada mensaje en su propio archivo .json, completo y con permisos 0600", x)
        limpio(d, antes, 0); borra(d, antes); return ok
    def vivo(que):
        nonlocal S
        if S.vivo(): return j.mira("sigue vivo", 9, True, que, "", "")
        j.mira("sigue vivo", 9, False, f"después de {que}", "que el programa siga atendiendo", S.estado()); S = prende(carpeta()); return False

    S = None
    try:
        d0 = carpeta(); fijos = {n: az.randbytes(20) for n in ("0.json", "1.json")}
        for n, b in fijos.items(): open(os.path.join(d0, n), "wb").write(b)
        S = prende(d0)
        if not S.escucha: return
        x = escuchas(S.puerto); j.mira("direcciones", 1, x == ["0100007F"], f"programa {S.puerto} CARPETA: direcciones donde escucha (en hexadecimal, de /proc/net/tcp)", "solo 0100007F, que es 127.0.0.1", str(x))

        # 8: clientes lentos, contra otra copia y en otros hilos mientras sigue lo demás; se revisan más abajo
        LE = prende(carpeta(), que="(para los clientes lentos)"); lentos = []
        if LE.escucha:
            for que, k in [("espera 3 segundos antes de mandar el primer byte", 0), ("se detiene 3 segundos en la mitad de las cabeceras", 40), ("se detiene 3 segundos en la mitad del cuerpo", -30)]:
                b = az.randbytes(60); q = p_post(b); lentos.append((que, b, fondo.submit(manda, LE.puerto, [q[:k], q[k:]], 3.0)))

        # 4: verificación
        R = str(az.randint(10**8, 10**10)); rb = R.encode(); M = "hub.mode=subscribe"; V = "hub.verify_token="; T = V + TOKEN; C = "hub.challenge=" + R
        get("verificación normal de Meta", [M, C, T], reto=rb); get("sin hub.challenge", [M, T]); get("hub.challenge vacío", [T, "hub.challenge=", M])
        get("hub.challenge con todos los bytes posibles", [M, T, "hub.challenge=" + codifica(bytes(range(256)), 2)], reto=bytes(range(256)))
        get("hub.challenge con espacios, tildes, %00 y %FF", [M, "hub.challenge=a+b%20c%2Bd%00%ff%FF%c3%B1%26%3d%25", T], reto=b"a b c+d\x00\xff\xff\xc3\xb1&=%")
        for n in [1, 2999, 3000]: m = "".join(az.choices(LIBRES, k=n)); get(f"hub.challenge de {n} bytes", [M, T, "hub.challenge=" + m], reto=m.encode())
        m = az.randbytes(3000); get("hub.challenge de 3000 bytes, todos escritos como %XX", ["hub.challenge=" + codifica(m, 1), T, M], reto=m)
        get("valores escritos con %XX", ["hub.mode=%73ubscrib%65", V + codifica(TOKEN.encode(), 1), C], reto=rb)
        get("hub.challenge repetido: vale el primero", [M, C, T, "hub.challenge=otro"], reto=rb); get("hub.challenge repetido y el primero vacío", [M, "hub.challenge=", T, "hub.challenge=otro"])
        get("hub.mode repetido: vale el primero", [M, "hub.mode=otro", C, T], reto=rb); get("hub.verify_token repetido: vale el primero", [T, V + "otro", M, C], reto=rb)
        otros = ["hub.modes=no", "xhub.mode=no", "hub.mode2=no", "hub.mod=no", "a=1", "hub.verify_token2=no", "hub.verify_toke=no", "xhub.verify_token=no", "hub.challenge2=no", "hub.challeng=no", "xhub.challenge=no", "z=", "mode=no", "challenge=no", "suelto", ""]
        for _ in range(j.veces(8)):
            m = az.randbytes(az.randint(0, 80)); L = ["hub.mode=" + codifica(b"subscribe", az.choice([0, 2])), V + codifica(TOKEN.encode(), az.choice([0, 2])), "hub.challenge=" + codifica(m, az.choice([0, 1, 2]))] + az.sample(otros, az.randint(0, 7)); az.shuffle(L)
            get("parámetros en otro orden y con otros en medio", L + az.choice([[], ["hub.mode=no", V + "no", "hub.challenge=no"]]), reto=m)
        i = az.randrange(len(TOKEN)); otra = az.choice([x for x in string.ascii_letters if x != TOKEN[i]])
        for que, L in [("sin hub.mode", [T, C]), ("sin hub.verify_token", [M, C]), ("solo hub.challenge", [C]), ("hub.mode vacío", ["hub.mode=", T, C]), ("hub.verify_token vacío", [M, V, C])] + [(f"hub.mode que decodificado no es exactamente subscribe", ["hub.mode=" + x, T, C]) for x in ["Subscribe", "SUBSCRIBE", "subscrib", "subscribes", "ubscribe", "subscribe+", "+subscribe", "subscribe%00", "unsubscribe"]] + \
                [("hub.verify_token que no es exactamente WA_TOKEN", [M, V + x, C]) for x in [TOKEN[:-1], TOKEN[1:], TOKEN + "x", TOKEN.swapcase(), TOKEN + "%00", TOKEN + "+", "+" + TOKEN, TOKEN[0], TOKEN[:i] + otra + TOKEN[i + 1:]]] + \
                [("hub.mode repetido y el primero está mal", ["hub.mode=otro", M, T, C]), ("hub.mode repetido y el primero vacío", ["hub.mode=", M, T, C]), ("hub.verify_token repetido y el primero está mal", [M, V + "otro", T, C]), ("nombres parecidos a hub.mode", ["xhub.mode=subscribe", "hub.mode2=subscribe", "hub_mode=subscribe", T, C]), ("nombres parecidos a hub.verify_token", [M, "xhub.verify_token=" + TOKEN, "hub.verify_token2=" + TOKEN, "hub.verify-token=" + TOKEN, C])]:
            get(que, L, "403")
        get("sin ?", [], "403", camino="/webhook"); get("? sin parámetros", [], "403"); get("los parámetros están en la ruta y no hay ?", [M, T, C], "403", camino="/a&")
        get("los parámetros están en otra cabecera", [], "403", camino="/webhook", mas=[f"Referer: http://x/?{M}&{T}&{C}"])

        # 4: una sola letra distinta en cada posición de los nombres y de los valores, y valores larguísimos
        cerca = [x + "=no" for n in (NM, NV, NC) for x in casi(n)]; az.shuffle(cerca)
        get("antes de los correctos van nombres con una sola letra distinta", cerca + [M, T, C], reto=rb)
        get("hub.mode solo aparece con una letra distinta en el nombre", [x + "=subscribe" for x in casi(NM)] + [T, C], "403")
        get("hub.verify_token solo aparece con una letra distinta en el nombre", [M, C] + [f"{x}={TOKEN}" for x in casi(NV)], "403")
        get("hub.challenge solo aparece con una letra distinta en el nombre", [M, T] + [x + "=no" for x in casi(NC)])
        for x in casi("subscribe") + ["subscribe" + "e" * 256, "subscribe" + "e" * 5000]: get("hub.mode que no es exactamente subscribe", ["hub.mode=" + x, T, C], "403")
        for i in (range(len(TOKEN)) if j.examen else sorted({0, 7, 8, len(TOKEN) - 1})): get(f"hub.verify_token con la letra {i + 1} distinta", [M, V + TOKEN[:i] + ("a" if TOKEN[i] != "a" else "b") + TOKEN[i + 1:], C], "403")
        for x in [TOKEN * 2, TOKEN + "x" * 256, TOKEN + "x" * 5000]: get("hub.verify_token empieza por WA_TOKEN pero es más largo", [M, V + x, C], "403")
        get("hub.mode y hub.verify_token, los dos mal", ["hub.mode=otro", V + "otro", C], "403"); get("hub.verify_token repetido y el primero vacío", [V, T, M, C], "403")

        # 4: dónde empiezan y dónde terminan los parámetros
        get("parámetros sin = y separadores de más", ["", "abc", M, "", "def", T, "", C, ""], reto=rb)
        x = "a=b?c/d:e;f,g@h!i$j'k(l)m*n~o=="; get("hub.challenge con signos sin codificar", [M, "hub.challenge=" + x, T], reto=x.encode())
        get("antes del ? hay algo parecido a los parámetros", [M, T, C], reto=rb, camino="/hub.mode=no&hub.verify_token=no&hub.challenge=no&?"); get("los parámetros están antes del ? y no después", ["x=1"], "403", camino=f"/a&{M}&{T}&{C}&?")
        get("la ruta es una dirección completa", [M, T, C], reto=rb, camino="http://buzon:80/a//b?"); get("ruta de 10000 bytes", [M, T, C], reto=rb, camino="/" + "r" * 10000 + "?")
        get("otro parámetro de 9000 bytes en medio", [M, "otro=" + "%41" * 3000, T, C], reto=rb); get("otro parámetro con un nombre de 5000 bytes", [M, "n" * 5000 + "=1", T, C], reto=rb)
        get("hub.challenge no vino, pero otra cabecera trae uno", [M, T], mas=["X-Q: a&hub.challenge=no&x=1"]); get("hub.verify_token no vino, pero otra cabecera lo trae", [M, C], "403", mas=[f"X-Q: a&{T}&x=1"]); get("hub.mode no vino, pero otra cabecera lo trae", [T, C], "403", mas=[f"X-Q: a&{M}&x=1"])
        x = f"?{M}&{T}&{C}".encode(); get("los parámetros están en el cuerpo y no en la ruta", [], "403", camino="/webhook", mas=[f"{CL}: {len(x)}"], cuerpo=x)
        get("verificación que además trae un cuerpo", [M, T, C], reto=rb, mas=[f"{CL}: 5"], cuerpo=b"hola\n"); get("verificación con un Content-Length que no es un número: esa revisión es solo de POST", [M, T, C], reto=rb, mas=[f"{CL}: abc"])
        get("el cliente manda la verificación y cierra su mitad de la conexión", [M, T, C], reto=rb, regla=8, corta=True)
        for _ in range(j.veces(15)):
            L = []; ve = {}
            for n, v in ((NM, b"subscribe"), (NV, TOKEN.encode()), (NC, az.randbytes(az.randint(1, 30)))):
                for _ in range(az.choice([0, 1, 1, 1, 1, 2, 2])): w = v if az.random() < .8 else az.choice([v + b"x", v[:-1], b"", v.swapcase(), b"\x00" + v]); L.append((n, w, n + "=" + codifica(w, az.choice([0, 1, 2]))))
            L += [("", b"", x) for x in az.sample(otros, az.randint(0, 5))]; az.shuffle(L)
            for n, w, _ in L: ve.setdefault(n, w)
            si = ve.get(NM) == b"subscribe" and ve.get(NV) == TOKEN.encode()
            get("parámetros al azar: en desorden, repetidos (vale el primero), que faltan o que no son iguales", [x for _, _, x in L], "200" if si else "403", ve.get(NC, b"") if si else b"")
        vivo("las verificaciones")

        # 3: métodos
        for m in ["PUT", "DELETE", "HEAD", "OPTIONS", "PATCH", "GETS", "GE", "get", "post", "POSTS", "POS", "Get", "Post", "G", "P", "XGET", "XPOST", "X" + "".join(az.choices(string.ascii_uppercase, k=az.randint(2, 12)))]:
            b = az.randbytes(30); post("otros métodos", 3, f"método {m} con una verificación correcta", arma(f"{m} /webhook?{M}&{T}&{C} HTTP/1.1", ["Host: buzon"]), "405")
            if m in ("PUT", "PATCH", "POSTS", "post"): post("otros métodos", 3, f"método {m} con un mensaje bien firmado", con([f"Content-Length: {len(b)}", "X-Hub-Signature-256: " + firma(CLAVE, b)], b).replace(b"POST", m.encode(), 1), "405")
        for m, n, b in [("PUT", "abc", b""), ("PATCH", "0", b""), ("DELETE", "20000", az.randbytes(20000))]: post("otros métodos", 3, f"método {m} con Content-Length: {n}", arma(f"{m} /w HTTP/1.1", ["Host: buzon", f"{CL}: {n}"], b), "405")

        # 5 y 6: mensajes buenos de muchos tamaños
        js = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": str(az.randint(1, 10**12)), "text": "¡Señor, qué más! 😀"}]}, ensure_ascii=False).encode()
        bueno = post("mensajes", "5.5", "mensaje normal de Meta", p_post(js), cuerpo=js)
        for b in [b"\x00" * 70, b"\xff" * 64, b"\r\n\r\n" + az.randbytes(9), b"0", b"a\r\n\r\nContent-Length: 3\r\n\r\n", bytes(range(256))]: post("mensajes", "5.5", "cuerpo con bytes especiales", p_post(b), cuerpo=b)
        for n in [1, 2, 54, 55, 56, 57, 63, 64, 65, 119, 120, 127, 128, 129, 4095, 4096, 4097, 16384, 65535, 65536, 65537] + [az.randint(1, 400) for _ in range(j.veces(6))] + [az.randint(400, 200000) for _ in range(j.veces(3))]: m = az.randbytes(n); post("tamaños", "5.5", f"cuerpo de {n} bytes", p_post(m), cuerpo=m)
        m = az.randbytes(MAX); post("tamaño máximo", "5.3", f"cuerpo de {MAX} bytes, el máximo", p_post(m), cuerpo=m, t=5)
        B = [az.randbytes(n + 64 * az.randint(0, 5)) for n in range(64)]; lote("tamaños", "5.5", "cuerpos con todos los restos posibles al dividir su tamaño por 64", [(p_post(b), b) for b in B if b], 8)
        def entero(total):
            """Un mensaje bueno que con cabeceras y cuerpo mide exactamente total bytes."""
            for n in range(total - 1, 0, -1):
                if len(con([f"{CL}: {n}", f"{XS}: {'x' * 71}"], b"")) + n == total: b = az.randbytes(n); return con([f"{CL}: {n}", f"{XS}: {firma(CLAVE, b)}"], b), b
            return p_post(b"x"), b"x"
        for total in [k + x for k in (4096, 8192, 16384, 32768, 65536) for x in (-1, 0, 1)]: q, b = entero(total); post("tamaños", "5.5", f"pedido que con cabeceras y cuerpo mide {total} bytes", q, cuerpo=b)
        b = az.randbytes(az.randint(20, 300))
        for que, x in [("un salto de línea", b"\r\n"), ("un byte", b"x"), ("otro mensaje completo", p_post(js)), ("5000 bytes", az.randbytes(5000))]: post("mensajes", "5.5", f"después del cuerpo llega de más {que}; el cuerpo es solo lo que dice Content-Length ({len(b)} bytes)", p_post(b) + x, cuerpo=b)
        for x in (f"/?{M}&{T}&{C}", "http://buzon:80/a//b", "/" + "r" * 9000): b = az.randbytes(60); post("mensajes", 3, f"la ruta da igual: {corto(x, 80)}", p_post(b, camino=x), cuerpo=b)
        b = az.randbytes(90); post("mensajes", 8, "el cliente manda todo el mensaje y cierra su mitad de la conexión antes de leer la respuesta", p_post(b), cuerpo=b, corta=True)

        # 6: nombres que no se repiten aunque la otra app borre archivos o lleguen cientos seguidos
        d = S.dir; antes = lista(d); A = [az.randbytes(40) for _ in range(8)]; rr = []
        for i, b in enumerate(A):
            j.sigue(); rr.append(estado(manda(S.puerto, p_post(b))))
            if rr[-1] != "200": break
            if i == 3:
                for n in lista(d) - antes:
                    if ficha(d, n)[1] in A[:2]:
                        try: os.unlink(os.path.join(d, n))
                        except OSError: pass
        x = guardado(d, antes, A[2:]) if rr == ["200"] * 8 else f"respondió {rr}"
        j.mira("nombres únicos", 6, not x, "llegan 4 mensajes, la otra app borra los 2 primeros y llegan 4 más", "6 archivos: los 2 que no se borraron y los 4 nuevos", x); borra(d, antes)
        A = []; x = ""
        while len(A) < 300 and not x:
            j.sigue(); B = [az.randbytes(az.randint(8, 40)) for _ in range(60)]; Q = [p_post(b) for b in B]; A += B
            with ThreadPoolExecutor(20) as ex: RR = list(ex.map(lambda q: manda(S.puerto, q, 0.0, 2), Q))
            malos = [r for r in RR if estado(r) != "200"]; x = f"{len(malos)} sin 200; el primero: {muestra(malos[0])}" if malos else ""
        x = x or guardado(d, antes, A); j.mira("nombres únicos", 6, not x, "300 mensajes seguidos sin borrar ninguno", "300 archivos distintos, cada uno con su mensaje", x); borra(d, antes)

        # 5.4: firmas
        m = az.randbytes(az.randint(20, 200)); F = firma(CLAVE, m); h = F[7:]
        def cambia(i): return "sha256=" + h[:i] + az.choice([x for x in "0123456789abcdef" if x != h[i]]) + h[i + 1:]
        for que, f in [("sin X-Hub-Signature-256", False), ("firma vacía", ""), ("solo sha256=", "sha256="), ("primer dígito cambiado", cambia(0)), ("último dígito cambiado", cambia(63)), ("63 dígitos", F[:-1]), ("65 dígitos", F + "0"), ("128 dígitos", F + h), ("dígitos en mayúscula", "sha256=" + h.upper()), ("prefijo SHA256=", "SHA256=" + h), ("sin prefijo", h), ("prefijo sha1=", "sha1=" + h), ("prefijo sha256:", "sha256:" + h),
                       ("firma con otra clave", firma(CLAVE + "x", m)), ("firma con clave vacía", firma("", m)), ("firma de otro cuerpo", firma(CLAVE, m + b"x")), ("SHA-256 sin clave", "sha256=" + hashlib.sha256(m).hexdigest()), ("firma de ceros", "sha256=" + "0" * 64)] + [(f"dígito {i + 1} de la firma cambiado", cambia(i)) for i in [az.randrange(64) for _ in range(j.veces(4))]]:
            post("firmas", "5.4", que, p_post(m, sello=f), "401")
        for _ in range(j.veces(4)):
            b = bytearray(m); i = az.randrange(len(b)); b[i] ^= 1 << az.randrange(8); post("firmas", "5.4", f"un solo bit cambiado en el byte {i} del cuerpo, con la firma del original", p_post(bytes(b), sello=F), "401")
        post("firmas", "5.4", "solo cabeceras parecidas a la de la firma", p_post(m, sello=False, medio=["X-Hub-Signature: " + F, "X-Hub-Signature-25: " + F, "X-Hub-Signature-2567: " + F, "XX-Hub-Signature-256: " + F]), "401")
        for i in (range(64) if j.examen else [8 * k + az.randrange(8) for k in range(8)]): post("firmas", "5.4", f"dígito {i + 1} de la firma cambiado", p_post(m, sello=cambia(i)), "401")
        letras = [i for i, x in enumerate(h) if x > "9"]; cifras = [i for i, x in enumerate(h) if x <= "9"]
        for k in (4, 5, 6, 7):
            for lugar in (letras, cifras):
                if lugar: i = az.choice(lugar); post("firmas", "5.4", f"al dígito {i + 1} de la firma ({h[i]!r}) le cambia un solo bit, el {k}, y ya no es un dígito hexadecimal en minúscula", p_post(m, sello=F[:7 + i] + chr(ord(h[i]) ^ (1 << k)) + h[i + 1:]), "401")
        for i in range(7): post("firmas", "5.4", f"el carácter {i + 1} del prefijo sha256= es otro", p_post(m, sello=F[:i] + chr(ord(F[i]) ^ 1) + F[i + 1:]), "401")
        for que, f in [("firma entre comillas", f'"{F}"'), ("una letra después de la firma", F + "x"), ("un espacio después de sha256=", "sha256= " + h), ("sha256= dos veces", "sha256=" + F), ("firma de 9000 dígitos", F + "0" * 8936)]: post("firmas", "5.4", que, p_post(m, sello=f), "401")

        # 5.1 a 5.3: largo, y el orden de las revisiones
        b5 = az.randbytes(5)
        for que, q in [("sin Content-Length", p_post(b5, largo=False)), ("sin Content-Length ni firma", p_post(b"", largo=False, sello=False)), ("sin Content-Length y con Transfer-Encoding", p_post(b"5\r\nabcde\r\n0\r\n\r\n", largo=False, antes=["Transfer-Encoding: chunked"])), ("solo cabeceras parecidas a Content-Length", p_post(b5, largo=False, antes=["Content-Lengt: 5", "Content-Length2: 5", "XContent-Length: 5", "X-Content-Length: 5", "X-Nota: Content-Length: 5"])),
                       ("Content-Length no está en las cabeceras sino en el cuerpo", p_post(b"\r\nContent-Length: 5\r\n\r\nabcde", largo=False)), ("Content-Length no está en las cabeceras y el cuerpo empieza por Content-Length", p_post(b"Content-Length: 5\r\n\r\nabcde", largo=False))]: post("largo", "5.1", que, q, "411")
        for n in ["0", "00", "abc", "", "-5", "+5", "5x", "x5", "0x5", "5.0", "5 5", "5,5", "5e0", "-0", "--5", "5/", "5:", "5;", "/5", ":5", "5\x00", "5\xff", "-", "0" * 18, f"{MAX + 1}x", f"{2**32 + 5}x", "9" * 17 + "x", f"-{MAX + 1}"]: post("largo", "5.2", f"Content-Length: {n!r} con 5 bytes bien firmados", p_post(b5, largo=n), "400")
        for n in ["05", "0" * 17 + "5"]: post("largo", "5.2", f"Content-Length: {n!r}, que es el número 5 y no pasa de 18 cifras", p_post(b5, largo=n), cuerpo=b5)
        post("largo", "5.2", "Content-Length: abc y sin firma", p_post(b"", largo="abc", sello=False), "400"); post("largo", "5.2", "Content-Length: 0 y sin firma", p_post(b"", sello=False), "400")
        for n in [MAX + 1, MAX + az.randint(2, 10**6), 2**31, 2**32 - 1, 2**32, 2**32 + 5, 2**32 * az.randint(2, 10**8) + 5, 10**17, 10**18 - 1]: post("largo", "5.3", f"Content-Length de {n}, más que el máximo; se mandan solo las cabeceras y 5 bytes", p_post(b5, largo=n), "413")
        post("largo", "5.3", "Content-Length demasiado grande y sin firma", p_post(b"", largo=MAX + 1, sello=False), "413")
        for n in [str(2**64 + 5), str(10**40 + 5), "9" * 9000]: post("largo", "5.3", f"Content-Length de {corto(n, 60)}, con más de 18 cifras", p_post(b5, largo=n), "400 413")

        # 7: cabeceras
        def caja(s): return "".join(az.choice([x.lower(), x.upper()]) for x in s)
        m = az.randbytes(az.randint(20, 300)); N = len(m); F = firma(CLAVE, m)
        cerca = [f"{x}: 1" for x in casi(CL)] + [f"{x}: x" for x in casi(XS)]; az.shuffle(cerca)
        for que, cab in [("nombres en minúscula", [f"{CL.lower()}: {N}", f"{XS.lower()}: {F}"]), ("nombres en mayúscula", [f"{CL.upper()}: {N}", f"{XS.upper()}: {F}"]), ("sin espacio después de los dos puntos", [f"{CL}:{N}", f"{XS}:{F}"]), ("espacios y tabulaciones antes del valor", [f"{CL}: \t  \t{N}", f"{XS}:\t\t   {F}"]), ("la firma antes del largo", [f"{XS}: {F}", f"{CL}: {N}"]),
                         ("cabeceras repetidas: vale la primera", [f"{CL}: {N}", f"{XS}: {F}", f"{CL}: 1", f"{XS}: {cambia(5)}", f"{CL}: abc"]), ("cabeceras parecidas antes de las correctas", ["Content-Lengt: 1", "X-Content-Length: 2", "Content-Length-X: 3", "X-Hub-Signature: sha1=00", "X-Hub-Signature-25: x", "X-Hub-Signature-2567: x", "X-X-Hub-Signature-256: x", "X-Nota: Content-Length: 4", f"{CL}: {N}", f"{XS}: {F}"]),
                         ("cabeceras repetidas con otra caja: vale la primera", [f"{CL.lower()}: {N}", f"{XS.upper()}: {F}", f"{CL.upper()}: 1", f"{XS.lower()}: {cambia(5)}"]), ("antes de las correctas van nombres con una sola letra distinta", [*cerca, f"{CL}: {N}", f"{XS}: {F}"]), ("2000 espacios y tabulaciones antes de cada valor", [f"{CL}:" + " \t" * 1000 + str(N), f"{XS}:" + "\t " * 1000 + F])] + [("nombres con mayúsculas y minúsculas mezcladas", [f"{caja(CL)}: {N}", f"{caja(XS)}: {F}"]) for _ in range(j.veces(3))]:
            post("cabeceras", 7, que, con(cab, m), cuerpo=m)
        for que, cab, e in [("firma repetida y la primera está mal", [f"{CL}: {N}", f"{XS}: sha256={'0' * 64}", f"{XS}: {F}"], "401"), ("largo repetido y el primero no es un número", [f"{CL}: abc", f"{CL}: {N}", f"{XS}: {F}"], "400"), ("largo repetido y el primero es 0", [f"{CL}: 0", f"{CL}: {N}", f"{XS}: {F}"], "400"), ("largo repetido y el primero pasa del máximo", [f"{CL}: {MAX + 1}", f"{CL}: {N}", f"{XS}: {F}"], "413"), ("largo repetido y el primero es más corto que el cuerpo firmado", [f"{CL}: 3", f"{CL}: {N}", f"{XS}: {F}"], "401"),
                            ("firma repetida y la primera está vacía", [f"{CL}: {N}", f"{XS}: ", f"{XS}: {F}"], "401"), ("largo repetido y el primero está vacío", [f"{CL}:", f"{CL}: {N}", f"{XS}: {F}"], "400"), ("Content-Length solo aparece con una letra distinta en el nombre", [f"{x}: {N}" for x in casi(CL)] + [f"{XS}: {F}"], "411"), ("X-Hub-Signature-256 solo aparece con una letra distinta en el nombre", [f"{CL}: {N}"] + [f"{x}: {F}" for x in casi(XS)], "401")]: post("cabeceras", 7, que, con(cab, m), e)
        def gordo(total, cuerpo, varias, solo):
            def f(k): return ["Host: buzon", "X-R: " + "a" * k, *[f"X-{i:03d}: " + "b" * 40 for i in range(150 if varias else 0)], f"{CL}: {len(cuerpo)}", f"{XS}: {firma(CLAVE, cuerpo)}"]
            base = sum(len(x) + 2 for x in f(0)) + (0 if solo else len("POST /w HTTP/1.1") + 4); return arma("POST /w HTTP/1.1", f(total - base), cuerpo)
        for total, varias in [(16000, False), (16000, True), (az.randint(9000, 15999), True)]: b = az.randbytes(az.choice([10, 3000])); post("cabeceras grandes", 7, f"{total} bytes desde el inicio del pedido hasta la línea vacía", gordo(total, b, varias, False), cuerpo=b)
        k = 16000 - len(arma(f"GET /?{M}&{T}&{C} HTTP/1.1", ["Host: buzon", "X-R: "])); get("16000 bytes de cabeceras", [M, T, C], reto=rb, camino="/?", mas=["X-R: " + "a" * k], regla=7)
        for total, varias in [(16400, False), (16400, True), (20000, True), (70000, False)]: post("cabeceras grandes", 7, f"{total} bytes solo en líneas de cabecera", gordo(total, b"hola", varias, True), "431")
        post("cabeceras grandes", 7, "GET con 17000 bytes en una cabecera", arma(f"GET /?{M}&{T}&{C} HTTP/1.1", ["Host: buzon", "X-R: " + "a" * 17000]), "431")
        cab = [f"{CL}: {N}", f"{XS}: {F}"]; post("cabeceras grandes", 7, "miles de cabeceras muy cortas antes de las correctas, 16000 bytes en total", con(["a:1"] * ((16000 - len(con(cab, b""))) // 5) + cab, m), cuerpo=m)
        b = az.randbytes(3000); post("cabeceras grandes", 7, "16000 bytes de cabeceras y 3000 de cuerpo, en 40 pedazos", trozos(gordo(16000, b, True, False), 40), cuerpo=b, pausa=.002)
        b = az.randbytes(MAX); post("cabeceras grandes", 7, f"16000 bytes de cabeceras y {MAX} de cuerpo, los dos máximos juntos", gordo(16000, b, True, False), cuerpo=b, t=5)
        post("cabeceras grandes", 7, "20000 bytes en líneas de cabecera, en 20 pedazos", trozos(gordo(20000, b"hola", True, True), 20), "431", pausa=.002)
        post("cabeceras grandes", 7, "ya van más de 20000 bytes de cabeceras y todavía no llega la línea vacía", b"POST /w HTTP/1.1\r\nHost: buzon\r\nX-R: " + b"a" * 20000, "431"); vivo("las cabeceras")

        # 5 y 7: todo junto y al azar
        parecidas = ["Content-Lengt", "X-Content-Length", "Content-Length-X", "Content_Length", "X-Hub-Signature", "X-Hub-Signature-25", "X-Hub-Signature-2567", "X-Hub-Signature_256", "Accept", "X-Nota"]
        for _ in range(j.veces(30)):
            b = az.randbytes(az.choice([1, az.randint(2, 200), az.randint(2, 200), az.randint(201, 20000)])); n = len(b); f = firma(CLAVE, b); i = az.randrange(7, 71)
            L = [(CL, az.choice([str(n)] * 8 + ["0" * az.randint(1, 5) + str(n), "0", "", "abc", f"{n}x", f"-{n}", str(MAX + 1), str(10**17), f"{MAX + 1}x"])) for _ in range(az.choice([0, 1, 1, 1, 1, 1, 2, 3]))]
            L += [(XS, az.choice([f] * 6 + ["", f.upper(), f[:-1], f + "0", f[:i] + ("0" if f[i] != "0" else "1") + f[i + 1:], firma(CLAVE + "x", b)])) for _ in range(az.choice([0, 1, 1, 1, 1, 1, 2, 3]))]
            L += [(x, az.choice(["1", f, str(n)])) for x in az.sample(parecidas, az.randint(0, 5))]; az.shuffle(L); ve = {}
            for k, v in L: ve.setdefault(k, v)
            l1 = ve.get(CL); e = "411" if l1 is None else "400" if not re.fullmatch("[0-9]+", l1) or int(l1) == 0 else "413" if int(l1) > MAX else "401" if ve.get(XS) != f else "200"
            q = con([caja(k) + ":" + az.choice(["", " ", "\t", " \t  "]) + v for k, v in L], b); pz = trozos(q, az.randint(2, 6)) if az.random() < .5 else q
            post("al azar", {"411": "5.1", "400": "5.2", "413": "5.3", "401": "5.4", "200": "5.5"}[e], "cabeceras al azar: en desorden, repetidas (vale la primera), que faltan, parecidas y con mayúsculas mezcladas", pz, e, cuerpo=b, pausa=.002)

        # 8: pedazos y clientes que se van
        m = az.randbytes(40); q = p_post(m); cab = len(q) - 40
        post("pedazos", 8, "mensaje mandado de a un byte", trozos(q, len(q)), cuerpo=m, pausa=.001); get("verificación mandada de a un byte", [M, C, T], reto=rb, pausa=.001, regla=8)
        pos = sorted(set(range(cab - 5, cab + 3)) | set(az.sample(range(1, len(q)), min(len(q) - 1, 200 if j.examen else 60)))); lote("pedazos", 8, "mensaje cortado en dos pedazos, con 20 ms entre ellos", [([q[:k], q[k:]], m) for k in pos], 8, .02, 12)
        for _ in range(j.veces(2)): b = az.randbytes(az.randint(50000, 400000)); post("pedazos", 8, "mensaje grande en 30 pedazos", trozos(p_post(b), 30), cuerpo=b, pausa=.004)
        for que, x, e in [("un método que no es GET ni POST", arma("PUT /w HTTP/1.1", ["Host: b"]), "405"), ("una verificación con otro token", arma(f"GET /?{M}&{V}x HTTP/1.1", ["Host: b"]), "403"), ("un mensaje sin Content-Length", arma("POST /w HTTP/1.1", ["Host: b"]), "411"), ("un mensaje con Content-Length: 5x", arma("POST /w HTTP/1.1", ["Content-Length: 5x"]), "400")]: post("pedazos", 8, f"mandado de a un byte: {que}", trozos(x, len(x)), e, pausa=.0005)
        idas = [(a, b, 3000) for a in ("nada", "un byte", "la mitad", "todo menos un byte") for b in ("close", "shutdown", "RST")] + [("la mitad", "close", 2000000), ("todo menos un byte", "shutdown", 2000000), ("todo menos un byte", "RST", 2000000)]
        for cuanto, modo, tope in idas * (3 if j.examen else 1):
            j.sigue(); b = az.randbytes(az.randint(tope // 100, tope)); n = {"nada": 0, "un byte": 1, "la mitad": len(b) // 2, "todo menos un byte": len(b) - 1}[cuanto]; parcial = az.random() < .5
            q = p_post(b, sello=firma(CLAVE, b[:n] if parcial else b)); q = q[:len(q) - len(b) + n]; antes = lista(S.dir)
            try:
                c = conecta(S.puerto)
                try:
                    c.sendall(q); time.sleep(.03)
                    if modo == "shutdown": c.shutdown(socket.SHUT_WR); lee(c, time.time() + .8)
                    elif modo == "RST": c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                finally: c.close()
            except OSError: pass
            time.sleep(.12); x = limpio(S.dir, antes); j.mira("cliente que se va", 8, not x, f"Content-Length: {len(b)}, pero el cliente manda {cuanto} del cuerpo ({n} bytes) y cierra ({modo}); la firma es la {'de lo que alcanzó a mandar' if parcial else 'del cuerpo completo'}", "no guardar nada ni dejar temporales", x); borra(S.dir, antes)
        vivo("clientes que cierran a la mitad")

        # 6: orden del guardado, visto con la caja negra, y fallas del disco
        if bueno:
            vistas = 0; tardo = 0.0
            for que, n, partes in [("un mensaje bueno", 60, 1), ("un mensaje bueno de 150000 bytes que llega en 5 pedazos", 150000, 5)]:
                if tardo > 3 and not j.examen: break
                j.sigue(); tardo = time.time(); raiz = carpeta("r"); os.mkdir(os.path.join(raiz, "b")); p = puerto_libre(); b = "".join(az.choices(string.ascii_letters, k=n)).encode(); q = p_post(b); pz = trozos(q, partes) if partes > 1 else q; dio = {}
                def accion(): dio["r"] = manda(p, pz, .01, 4)
                txt = j.caja_negra([str(p), "b"], accion=accion, env=amb(), cwd=raiz, limite=5, espera_puerto=p); txt = txt if isinstance(txt, str) else str(txt); tardo = time.time() - tardo
                x = orden(txt) if estado(dio.get("r", (b"", ""))) == "200" else None
                if x is not None: vistas += 1; j.mira("orden del guardado", 6, not x, f"llamadas al sistema durante {que}: {corto(q, 400)}", "escribir en un archivo con punto, fsync del archivo, rename al .json, fsync de la carpeta y después responder 200", x, lambda txt=txt: txt)
            if not vistas: j.no_compruebo(6, "la caja negra no mostró las llamadas necesarias para saber el orden de fsync, rename y respuesta")
        d = carpeta(); K = prende(d)
        if K.escucha:
            os.rmdir(d); b = az.randbytes(50); post("disco que falla", 6, "la carpeta se borró después de prender, así que no se puede guardar", p_post(b), "500", srv=K); get("verificación después de un guardado que falló", [M, C, T], reto=rb, srv=K, regla=9)
        d = carpeta(); K = prende(d); os.chmod(d, 0o500)
        try:
            if K.escucha and not os.access(d, os.W_OK): b = az.randbytes(50); post("disco que falla", 6, "la carpeta quedó sin permiso de escritura", p_post(b), "500", srv=K); os.chmod(d, 0o700); post("disco que falla", 6, "la carpeta recuperó el permiso de escritura", p_post(b), cuerpo=b, srv=K)
        finally: os.chmod(d, 0o700)

        # 6: falla la escritura del archivo
        j.sigue(); tope = 1 << 20
        try: K = con_tope(tope, lambda: prende(carpeta(), que=f"(con un tope de {tope} bytes por archivo)"))
        except (OSError, ValueError): K = None
        if K is not None and K.escucha and topado(K.p.pid, tope):
            b = az.randbytes(az.randint(tope + 1, MAX)); post("disco que falla", 6, f"el sistema no deja que un archivo pase de {tope} bytes (RLIMIT_FSIZE, con SIGXFSZ bloqueada), como un disco lleno: write escribe solo una parte y después falla con EFBIG", p_post(b), "500", t=4, srv=K, repetir=False)
            b = az.randbytes(80); post("disco que falla", 6, "un mensaje pequeño después de un guardado que falló porque el archivo no cabía", p_post(b), cuerpo=b, srv=K, repetir=False)
        else: j.no_compruebo(6, "el 500 cuando write escribe solo una parte: aquí no se pudo poner un tope al tamaño de los archivos")

        # 6: falla el rename, porque otro proceso borra el temporal
        d = carpeta(); K = prende(d, que="(otro proceso va a borrar los temporales)")
        if K.escucha:
            alto = threading.Event(); quitados = [0]; malo = ""
            def quita(d=d):
                while not alto.is_set():
                    for n in lista(d):
                        if n.startswith("."):
                            try: os.unlink(os.path.join(d, n)); quitados[0] += 1
                            except OSError: pass
            hilo = threading.Thread(target=quita, daemon=True); hilo.start()
            try:
                for _ in range(j.veces(5, 25)):
                    j.sigue(); b = az.randbytes(az.randint(1 << 20, MAX)); r = manda(K.puerto, p_post(b), t=3); e = estado(r); hay = [ficha(d, n) for n in lista(d) if not n.startswith(".")]
                    if e == "200" and hay != [("", b)]: malo = "respondió 200 y el mensaje no quedó en la carpeta" if not hay else f"respondió 200 y en la carpeta quedó: {[y or f'un archivo de {len(z)} bytes' for y, z in hay][:3]}; el mensaje medía {len(b)}"
                    elif e not in ("200", "500"): malo = muestra(r)
                    borra(d, set())
                    if malo: break
            finally: alto.set(); hilo.join(5)
            j.mira("disco que falla", 6, not malo, f"mensajes de 1 a 3 MB bien firmados, mientras otro proceso borra el archivo que empieza por punto apenas lo ve ({quitados[0]} borrados): así el rename puede fallar", "500 si el rename falló, y 200 solo si el mensaje quedó completo en su .json", malo)
            b = az.randbytes(80); post("disco que falla", 6, "ya nadie borra los temporales", p_post(b), cuerpo=b, srv=K)

        # 6: falla el fsync de la carpeta, porque no se puede abrir
        d = carpeta(); os.chmod(d, 0o300)
        try:
            if not os.access(d, os.R_OK):
                j.sigue(); p = puerto_libre(); K = j.servidor([str(p), d], p, env=amb()); abiertos.append(K)
                if K.escucha:
                    b = az.randbytes(60); q = p_post(b); r = manda(p, q); os.chmod(d, 0o700); x = sorted(n for n in lista(d) if n.startswith("."))
                    j.mira("disco que falla", 6, estado(r) == "500", f"CARPETA tiene permisos 0300 desde antes de prender: deja crear y renombrar archivos, pero no deja abrirla, así que no se le puede hacer fsync. Pedido: {corto(q, 500)}", "responder 500, porque falló el fsync de la carpeta", muestra(r))
                    j.mira("sin temporales", 6, not x, "un mensaje que no se pudo guardar porque CARPETA tiene permisos 0300", "ningún archivo que empiece por punto", ", ".join(x[:5]))
        finally: os.chmod(d, 0o700)
        j.no_compruebo(6, "el 500 cuando falla justo el fsync del archivo: desde afuera solo se logra que fallen la creación, la escritura, el rename y abrir la carpeta para su fsync")

        # 1: arranques malos
        d = carpeta(); oc = socket.socket(); oc.bind(("127.0.0.1", 0)); oc.listen(5); po = oc.getsockname()[1]; p = puerto_libre(); P = str(p); bien = amb()
        malos = [("sin argumentos", [], bien), ("un argumento", [P], bien), ("tres argumentos", [P, d, "x"], bien), ("tres argumentos, el último vacío", [P, d, ""], bien), ("carpeta que no existe", [P, d + "-no"], bien), ("carpeta dentro de otra que no existe", [P, d + "/no/existe"], bien), ("CARPETA es un texto vacío", [P, ""], bien), ("puerto ocupado por otro programa", [str(po), d], bien), ("puerto ocupado por otro programa", [f":{po}", d], bien), ("puerto ocupado por otra copia del mismo programa", [str(S.puerto), d], bien)]
        malos += [("puerto que no es un número entre 1 y 65535", [x, d], bien) for x in ["0", "65536", str(p + 65536), str(p + 2**32), str(p + 2**64), "-" + P, "", "abc", P + "x", "x" + P, P + ":", ":", ":0", ":65536", f":{p + 65536}", ":abc", f"::{P}", f":{P}x", f":-{P}", f"127.0.0.1:{P}"] + [P[:3] + x for x in "/:;.-x"] + [f":{P[:3]}/", f":{P[:3]}:"]]
        def sin(k, **mas): e = {**mas, **bien}; e.pop(k); return e
        malos += [("falta WA_SECRET", [P, d], sin("WA_SECRET")), ("falta WA_TOKEN", [P, d], sin("WA_TOKEN")), ("faltan las dos", [P, d], dict(CAMINO)), ("WA_SECRET vacía", [P, d], {**bien, "WA_SECRET": ""}), ("WA_TOKEN vacía", [P, d], {**bien, "WA_TOKEN": ""}), ("WA_SECRET de 65 bytes", [P, d], {**bien, "WA_SECRET": "k" * 65}), ("WA_SECRET de 300 bytes", [P, d], {**bien, "WA_SECRET": "k" * 300}), ("WA_SECRET de 33 letras ñ, que son 66 bytes", [P, d], {**bien, "WA_SECRET": "ñ" * 33}),
                  ("solo nombres parecidos a WA_SECRET", [P, d], sin("WA_SECRET", XWA_SECRET="a", WA_SECRET2="b", WA_SECRE="c", wa_secret="d", OTRA="WA_SECRET=e")), ("solo nombres parecidos a WA_TOKEN", [P, d], sin("WA_TOKEN", XWA_TOKEN="a", WA_TOKEN2="b", WA_TOKE="c", wa_token="d", OTRA="WA_TOKEN=e"))]
        try:
            for k in range(0, len(malos), 6):
                j.sigue(); grupo = malos[k:k + 6]
                with ThreadPoolExecutor(6) as ex: RR = list(ex.map(lambda x: j.corre(x[1], env=x[2], limite=2), grupo))
                for (que, a, env), (cod, o, e, _) in zip(grupo, RR):
                    txt = f"{que}: programa {a} con las variables { {x: y for x, y in env.items() if x != 'PATH'} }"
                    j.mira("arranques malos", 1, cod == 1, txt, "salir con código 1", codigo(cod) if cod is not None else "siguió corriendo", limitada(lambda a=a, env=env: j.caja_negra(a, env=env, limite=1)))
                    if cod != -99999: j.mira("salida", 10, not o and not e, txt, "no escribir nada en la salida ni en la de errores", f"{corto(o)} {corto(e)}")
        finally: oc.close()

        # 1: arranques buenos distintos
        j.sigue(); W = prende(carpeta(), todas=True)
        if W.escucha:
            x = escuchas(W.puerto); j.mira("direcciones", 1, any(set(y) == {"0"} for y in x), f"programa :{W.puerto} CARPETA: direcciones donde escucha", "todas las interfaces (solo ceros)", str(x))
            r = manda(W.puerto, arma(f"GET /?{M}&{T}&{C} HTTP/1.1", ["Host: buzon"]), ip="127.0.0.2"); j.mira("direcciones", 1, estado(r) == "200", f"programa :{W.puerto} CARPETA y una verificación por 127.0.0.2", "responder 200", muestra(r))
        for n in (1, az.randint(1024, 9999), 65535):
            try:
                with socket.socket() as c: c.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); c.bind(("0.0.0.0", n))
            except OSError: continue
            j.sigue(); K = prende(carpeta(), puerto=n, que="(un puerto libre entre 1 y 65535)")
            if K.escucha: get(f"el programa se prendió en el puerto {n}", [M, C, T], reto=rb, srv=K, regla=1)
        for clave in ["".join(az.choices(LIBRES, k=64)), "k", "ñ" * 32, "a=b c%41"]:
            e = amb(clave=clave); K = prende(carpeta(), env=e, que=f"con WA_SECRET={clave!r}, de {len(clave.encode())} bytes")
            if K.escucha: b = az.randbytes(80); post("claves", "5.4", f"WA_SECRET={clave!r}", p_post(b, sello=firma(clave, b)), cuerpo=b, srv=K, env=e); post("claves", "5.4", f"WA_SECRET={clave!r} y la firma usa la clave sin la última letra", p_post(b, sello=firma(clave[:-1], b)), "401", srv=K, env=e)
        tk = "p%41 q+ñ&=/?#" + "".join(az.choices(LIBRES, k=100)); e = amb(token=tk); K = prende(carpeta(), env=e, que=f"con WA_TOKEN={tk!r}")
        if K.escucha:
            for modo in (1, 2): get(f"WA_TOKEN={tk!r}, escrito con %XX", [M, V + codifica(tk.encode(), modo), C], reto=rb, srv=K, env=e)
            get(f"WA_TOKEN={tk!r}, pero el + va sin codificar y por eso es un espacio", [M, V + codifica(tk.encode(), 1).replace("%2B", "+").replace("%2b", "+"), C], "403", srv=K, env=e)
            get(f"WA_TOKEN={tk!r}, pero el %41 va sin codificar y por eso es una A", [M, V + "%41".join(codifica(x.encode(), 1) for x in tk.split("%41")), C], "403", srv=K, env=e)
        tk = "".join(az.choices(LIBRES, k=500)); e = amb(token=tk); K = prende(carpeta(), env=e, que="con WA_TOKEN de 500 bytes")
        if K.escucha:
            get("WA_TOKEN mide 500 bytes", [M, V + tk, C], reto=rb, srv=K, env=e); get("WA_TOKEN mide 500 bytes y llega con la última letra distinta", [M, V + tk[:-1] + ("a" if tk[-1] != "a" else "b"), C], "403", srv=K, env=e)
        e = {**CAMINO, "XWA_SECRET": "no", "XWA_TOKEN": "no", "WA_SECRET2": "no", "WA_TOKEN2": "no", "WA_SECRE": "no", "WA_TOKE": "no", "OTRA": "WA_SECRET=no", "wa_token": "no", "WA_TOKEN": TOKEN, "WA_SECRET": CLAVE, "WA_TOKEN_": "no", "WA_SECRET_": "no"}; K = prende(carpeta(), env=e, que="con otras variables de nombre parecido antes y después")
        if K.escucha: get("hay otras variables de nombre parecido", [M, C, T], reto=rb, srv=K, env=e, regla=1); b = az.randbytes(30); post("variables", 1, "hay otras variables de nombre parecido", p_post(b), cuerpo=b, srv=K, env=e)
        raiz = carpeta("r"); nom = "buzón con espacios " + "x" * 100; os.mkdir(os.path.join(raiz, nom)); K = prende(nom, cwd=raiz, real=os.path.join(raiz, nom), que="(ruta relativa)")
        if K.escucha: b = az.randbytes(30); post("carpetas", 6, f"CARPETA es la ruta relativa {nom!r}", p_post(b), cuerpo=b, srv=K)
        d1 = carpeta(); d2 = carpeta(); larga = os.path.join(carpeta("r"), *[str(i) + "c" * 180 for i in range(5)]); os.makedirs(larga)
        for que, a, donde, cw in [("CARPETA termina en /", d1 + "/", d1, None), ("CARPETA es un punto", ".", d2, d2), (f"CARPETA es una ruta de {len(larga)} bytes", larga, larga, None)]:
            j.sigue(); vieja = os.umask(0)
            try: K = prende(a, cwd=cw, real=donde, que=f"({que}; el programa hereda umask 0)")
            finally: os.umask(vieja)
            if K.escucha: b = az.randbytes(30); post("carpetas", 6, f"{que} y el programa hereda umask 0", p_post(b), cuerpo=b, srv=K)

        # 8: lo que pasó con los clientes lentos
        if lentos:
            j.sigue(); RL = [(que, b, f.result()) for que, b, f in lentos]
            for que, b, r in RL: j.mira("clientes lentos", 8, estado(r) == "200", f"un mensaje bueno de {len(b)} bytes, pero el cliente {que}", "responder 200", muestra(r))
            if all(estado(r) == "200" for _, _, r in RL): x = guardado(LE.dir, set(), [b for _, b, _ in RL]); j.mira("clientes lentos", 6, not x, "los 3 mensajes de los clientes lentos", "cada uno en su archivo, completo", x)

        # 9: muchas a la vez y conexiones quietas
        vivo("los arranques"); j.sigue(); cs = []; d = S.dir; antes = lista(d); Ms = [az.randbytes(az.randint(2, 1500)) for _ in range(49)]; x = ""
        try:
            try:
                for i, b in enumerate(Ms): q = p_post(b); cab = len(q) - len(b); k = [0, az.randint(1, 30), cab, cab + len(b) // 2][i % 4]; c = conecta(S.puerto); cs.append((c, q[k:])); c.sendall(q[:k])
            except OSError as e: x = f"falló la conexión {len(cs) + 1}: {e}"
            j.mira("50 a la vez", 9, not x, "49 conexiones abiertas a la vez: unas sin mandar nada, otras con el pedido a la mitad", "aceptarlas todas", x)
            get("hay 49 conexiones quietas y llega una más", [M, C, T], reto=rb, regla=9); b = az.randbytes(99); post("50 a la vez", 9, "hay 49 conexiones quietas y llega un mensaje más", p_post(b), cuerpo=b)
            az.shuffle(cs)
            for c, resto in cs:
                try: c.settimeout(1); c.sendall(resto)
                except OSError: pass
            hasta = time.time() + 5; R9 = [lee(c, hasta) for c, _ in cs]; ma = [r for r in R9 if estado(r) != "200"]
            if j.mira("50 a la vez", 9, not ma, "las 49 conexiones quietas mandan lo que les faltaba, en otro orden", "200 en todas", f"{len(ma)} sin 200; la primera: {muestra(ma[0]) if ma else ''}"): x = guardado(d, antes, Ms); j.mira("50 a la vez", 6, not x, "los 49 mensajes que estaban a medias", "cada uno en su archivo, completo", x)
        finally: [c.close() for c, _ in cs]
        time.sleep(.1); borra(d, antes); b = az.randbytes(70); q = p_post(b); lote("iguales a la vez", 6, "50 mensajes idénticos mandados al mismo tiempo", [(q, b)] * 50, 50)
        for _ in range(j.veces(1)): B = [az.randbytes(az.randint(1, 9000)) for _ in range(100)]; lote("carga", 9, "100 mensajes distintos, 50 a la vez", [(p_post(b), b) for b in B], 50)
        B = [az.randbytes(az.randint(500000, 1500000)) for _ in range(6)]; lote("carga", 9, "6 mensajes de cerca de 1 MB a la vez", [(p_post(b), b) for b in B], 6)
        B = [az.randbytes(az.randint(200000, 400000)) for _ in range(50)]; lote("carga", 9, "50 mensajes de cerca de 300 KB a la vez", [(p_post(b), b) for b in B], 50)

        # 9: más conexiones de las 50 prometidas; cuando se cierran, el programa tiene que seguir
        j.sigue(); K = prende(carpeta(), que="(para 150 conexiones quietas)")
        if K.escucha:
            cs = []
            try:
                for i in range(150): c = socket.socket(); cs.append(c); c.setblocking(False); c.connect_ex(("127.0.0.1", K.puerto))
                time.sleep(.3)
                for i, c in enumerate(cs):
                    try: c.send([b"GET /", b"POST /w HTTP/1.1\r\nContent-Length: 9\r\n\r\nabc", b"\r\n"][i % 3])
                    except OSError: pass
                time.sleep(.1)
            except OSError: pass
            finally: [c.close() for c in cs]
            time.sleep(.2)
            if j.mira("sigue vivo", 9, K.vivo(), "150 conexiones quietas a la vez, que después se cierran todas", "que el programa siga atendiendo", K.estado()): get("hubo 150 conexiones quietas a la vez y ya se cerraron", [M, C, T], reto=rb, srv=K, regla=9)

        # 6 y 10: se apaga de golpe en plena carga y se vuelve a prender
        for _ in range(3 if j.examen else 1):
            j.sigue(); d = carpeta(); K = prende(d, que="(para apagarlo en plena carga)")
            if not K.escucha: break
            B = [az.randbytes(az.randint(50000, 900000)) for _ in range(16)]; Q = [p_post(b) for b in B]; p = K.puerto
            with ThreadPoolExecutor(8) as ex:
                fs = [ex.submit(manda, p, q, 0.0, 1.5) for q in Q]; time.sleep(az.uniform(.005, .06)); K.para(); RR = [f.result() for f in fs]
            FF = [ficha(d, n) for n in sorted(lista(d)) if not n.startswith(".")]; hay = {b for _, b in FF}
            malo = [x for x, _ in FF if x] + [f"hay un .json de {len(b)} bytes que no es igual a ningún mensaje enviado" for x, b in FF if not x and b not in B] + [f"el mensaje {i + 1} recibió 200 y no está en la carpeta" for i, (r, b) in enumerate(zip(RR, B)) if estado(r) == "200" and b not in hay]
            j.mira("apagón", 6, not malo, "16 mensajes, 8 a la vez, y el programa se apaga de golpe en la mitad", "cada .json está completo y todo mensaje que recibió 200 está en la carpeta", "; ".join(malo[:3])); time.sleep(.1)
            K = prende(d, puerto=p, que="(se apagó en plena carga y se volvió a prender enseguida con el mismo puerto y la misma carpeta)", rgl=10)
            if K.escucha: b = az.randbytes(90); post("apagón", 6, "primer mensaje después de un apagón en plena carga", p_post(b), cuerpo=b, srv=K)

        # 9: basura y cortes de golpe
        q = p_post(az.randbytes(70)); reta = lambda s: f"GET /?{M}&{T}&hub.challenge=".encode() + s + b" HTTP/1.1\r\nHost: b\r\n\r\n"
        antes = lista(S.dir); basura = [b"", b"\r\n\r\n", b"\x00" * 100 + b"\r\n\r\n", az.randbytes(500) + b"\r\n\r\n", b"\xff" * 20000, b"GET", b"GET\r\n\r\n", b"POST\r\n\r\n", b"GET /?hub.mode=%", b"GET /?hub.challenge=%&hub.mode=%2 HTTP/1.1\r\n\r\n", b"GET /?" + b"&" * 3000 + b" HTTP/1.1\r\n\r\n", b"POST / HTTP/1.1\r\n:\r\n: 5\r\n\r\n", b"POST / HTTP/1.1\r\nContent-Length", b"POST / HTTP/1.1\r\nContent-Length:\r\n\r\n", b" " * 300 + b"\r\n\r\n", b"A" * 30000] + [az.randbytes(az.randint(1, 3000)) for _ in range(j.veces(4))] + [q[:az.randint(1, len(q) - 1)] for _ in range(j.veces(4))]
        basura += [reta(b"a" * n) for n in (3001, 3008, 4097, 8000, 15000)] + [reta(b"%41" * n) for n in (3001, 5000)] + [b"GET / HTTP/1.1\r\nX: ".ljust(n, b"a") for n in (16383, 16384, 16385)] + [b"POST / HTTP/1.1\r\nX: ".ljust(n - 4, b"a") + b"\r\n\r\n" for n in (16383, 16384)]
        basura += [b"POST /" + b"a" * 16400, b"\r\n" * 3000, b":" * 5000 + b"\r\n\r\n", b"GET /?" + b"%" * 5000 + b" HTTP/1.1\r\n\r\n", b"GET /?hub.verify_token=" + b"%4" * 3000 + b" HTTP/1.1\r\n\r\n", b"GET /?" + b"hub.challenge" * 900 + b" HTTP/1.1\r\n\r\n", b"GET /?hub.mode=subscribe&hub.verify_token=" + b"%", b"POST / HTTP/1.1\r\n" + b"X-Hub-Signature-256" * 500 + b"\r\n\r\n"]
        for i, g in enumerate(basura):
            j.sigue()
            try:
                c = conecta(S.puerto)
                try:
                    c.sendall(g); lee(c, time.time() + .05)
                    if i % 2: c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                finally: c.close()
            except OSError: pass
            if i % 4 == 3 or i == len(basura) - 1:
                vivo(f"recibir basura como {corto(g[:200], 200)}"); get(f"verificación después de basura como {corto(g[:80], 80)}", [M, C, T], reto=rb, regla=9)
        for _ in range(20):
            try: c = conecta(S.puerto); c.sendall(arma(f"GET /?{M}&{T}&hub.challenge={'a' * 2500} HTTP/1.1", ["Host: b"])); c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)); c.close()
            except OSError: pass
        for i in range(60):
            try: c = conecta(S.puerto); c.sendall(q[:-30] if i % 2 else q[:60]); time.sleep(.001); c.close()
            except OSError: break
        vivo("20 clientes que piden y cortan de golpe sin leer la respuesta, y 60 que cortan a la mitad del pedido"); get("verificación después de esos cortes", [M, C, T], reto=rb, regla=9); x = limpio(S.dir, antes); j.mira("basura", 8, not x, "pedidos incompletos y basura", "no guardar nada ni dejar temporales", x); borra(S.dir, antes)

        # 9 y 10: lo que queda en reposo
        def zombis(): return [z for z in (S.hijos() if S.vivo() else []) if str(z[1]).startswith("Z")]
        def sobran(): return S.vivo() and S.fd0 is not None and len(fds(S) or []) - len(S.fd0) > 20 or S.vivo() and len(S.hijos()) - S.hijos0 > 20
        t0 = time.time(); time.sleep(.4)
        while (zombis() or sobran()) and time.time() - t0 < 2.5: time.sleep(.1)
        z = zombis(); j.mira("zombis", 9, not z, "ya no hay clientes", "ningún proceso zombi", f"{len(z)} zombis")
        if S.vivo():
            f1 = fds(S); h1 = len(S.hijos())
            if f1 is not None and S.fd0 is not None: j.mira("fugas", 9, len(f1) - len(S.fd0) <= 20, "archivos y conexiones que el programa tiene abiertos cuando ya no hay clientes", f"cerca de {len(S.fd0)}, como al prender. Si no los cierra, llega al límite del sistema y deja de atender", f"{len(f1)} abiertos: {Counter(re.sub('[0-9]+', '#', y) for y in f1).most_common(4)}")
            j.mira("fugas", 9, h1 - S.hijos0 <= 20, "procesos hijos que quedan cuando ya no hay clientes", f"cerca de {S.hijos0}, como al prender", f"{h1}")
        if S.vivo(): ram = S.ram_kb(); j.datos["ram_kb"] = ram; j.mira("RAM", 10, ram is not None and ram < 200, "en reposo, después de la carga", "menos de 200 KB", f"{ram} KB")
        x = [n for n in lista(S.dir) if n.startswith(".")]; j.mira("sin temporales", 6, not x, "archivos en la carpeta cuando ya no hay pedidos", "ninguno que empiece por punto", ", ".join(x[:5]))

        # 10 y 6: apagar y prender en el mismo puerto; los nombres no se repiten
        j.sigue(); d = S.dir; p = S.puerto; antes = lista(d); A = [az.randbytes(50) for _ in range(6)]; r1 = [estado(manda(p, p_post(b))) for b in A]; c = None
        try: c = conecta(p); c.sendall(b"POST /w HTTP/1.1\r\nHost: b"); time.sleep(.05)
        except OSError: pass
        sal = S.para()
        if c: c.close()
        j.mira("salida", 10, not sal, "durante toda la prueba", "no escribir nada en la salida ni en la de errores", corto(sal) if sal else ""); time.sleep(.1)
        S = prende(d, puerto=p, que="(se apagó con conexiones recientes y se volvió a prender enseguida en el mismo puerto)", rgl=10)
        if S.escucha:
            B = [az.randbytes(50) for _ in range(6)]; r2 = [estado(manda(p, p_post(b))) for b in B]
            if j.mira("reinicio", 9, r1 + r2 == ["200"] * 12, "6 mensajes, se apaga, se prende y otros 6", "200 en todos", str(r1 + r2)): x = guardado(d, antes, A + B); j.mira("nombres únicos", 6, not x, "6 mensajes, se apaga, se prende y otros 6, sin borrar ninguno", "12 archivos: ninguno reemplaza a otro", x)
        for n, b in fijos.items():
            try: x = "" if open(os.path.join(d0, n), "rb").read() == b else "cambió su contenido"
            except OSError as e: x = str(e)
            j.mira("nombres únicos", 6, not x, f"{n} ya estaba en la carpeta antes de prender", "que siga igual", x)
    finally:
        fondo.shutdown(wait=False, cancel_futures=True); [s.para() for s in abiertos]

Juez(8192, 32, 10).juzga(prueba)
