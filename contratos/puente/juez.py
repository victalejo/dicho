# Escrito por la IA el 2026-12-22 a partir de contrato.md (2e532e528756).
import os, sys; sys.path.insert(0, os.environ.get("CAJA", "../../caja"))
from juezlib import *
import select
from concurrent.futures import ThreadPoolExecutor

IP = "127.0.0.1"

def cierra(*ss):
    for s in ss:
        if s is not None:
            try: s.close()
            except OSError: pass

def corta(s):
    """Corte de golpe: la conexión termina con RST y no con el cierre normal."""
    try: s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    except OSError: pass
    cierra(s)

class Lado:
    """Una punta de una conexión: qué manda, qué ha recibido y cómo terminó."""
    def __init__(self, s, datos=b"", cierra=True, trozo=65536, pausa=0.0, lee=True):
        s.setblocking(False); self.s = s; self.tx = memoryview(datos); self.n = 0
        self.cierra = cierra; self.trozo = trozo; self.pausa = pausa; self.lee = lee
        self.rx = bytearray(); self.fin = False; self.cerro = False; self.mal_tx = ""; self.mal_rx = ""; self.sig = 0.0
    def pendiente(self): return not self.mal_tx and (self.n < len(self.tx) or (self.cierra and not self.cerro))
    def escribe(self):
        try:
            if self.n < len(self.tx):
                k = self.trozo() if callable(self.trozo) else self.trozo
                self.n += self.s.send(self.tx[self.n:self.n + k])
                if self.pausa: self.sig = time.monotonic() + self.pausa
            if self.n >= len(self.tx) and self.cierra and not self.cerro:
                self.s.shutdown(socket.SHUT_WR); self.cerro = True
        except BlockingIOError: pass
        except OSError as x: self.mal_tx = x.strerror or str(x) or "error"
    def recibe(self):
        try:
            b = self.s.recv(262144)
            if b: self.rx += b
            else: self.fin = True
        except BlockingIOError: pass
        except OSError as x: self.fin = True; self.mal_rx = x.strerror or str(x) or "error"
    def limpio(self): return self.fin and not self.mal_rx
    def final(self):
        if not self.fin: return "la conexión siguió abierta"
        return f"la conexión se cortó ({self.mal_rx})" if self.mal_rx else "recibió el cierre normal"

def mueve(lados, plazo, basta=None):
    """Manda y recibe por todas las puntas a la vez hasta que terminen, hasta que basta() lo diga o hasta el plazo."""
    hasta = time.monotonic() + plazo
    while True:
        ahora = time.monotonic(); po = select.poll(); quien = {}; falta = False
        tope = min(hasta, ahora + .05) if basta else hasta
        for l in lados:
            ev = 0
            if l.lee and not l.fin: ev = select.POLLIN; falta = True
            if l.pendiente():
                falta = True
                if ahora >= l.sig: ev |= select.POLLOUT
                else: tope = min(tope, l.sig)
            if ev: po.register(l.s, ev); quien[l.s.fileno()] = l
        if not falta or (basta and basta()) or ahora >= hasta: return
        for fd, ev in po.poll(int(max(0.0, tope - ahora) * 1000) + 1):
            l = quien[fd]
            if ev & ~select.POLLOUT and l.lee and not l.fin: l.recibe()
            if ev & ~select.POLLIN and l.pendiente() and time.monotonic() >= l.sig: l.escribe()

def llena(lados, quieto=.35, plazo=5):
    """Manda hasta que ya no cabe más porque al otro lado nadie lee."""
    v = [-1, 0.0]
    def basta():
        k = sum(l.n for l in lados); a = time.monotonic()
        if k != v[0]: v[0] = k; v[1] = a
        return a - v[1] > quieto
    mueve(lados, plazo, basta)

def dif(quiere, l):
    """Explica en qué se diferencia lo que recibió la punta l de lo que debía recibir."""
    a, b = quiere, l.rx
    if a == b: return f"llegaron bien los {len(a)} bytes; {l.final()}"
    n = min(len(a), len(b)); i = 0
    while i < n and a[i:i + 4096] == b[i:i + 4096]: i += 4096
    i = min(i, n)
    while i < n and a[i] == b[i]: i += 1
    return f"llegaron {len(b)} de {len(a)} bytes; la primera diferencia está en el byte {i}: se esperaba {corto(bytes(a[i:i + 12]), 60)} y llegó {corto(bytes(b[i:i + 12]), 60)}; {l.final()}"

def pinpon(c, d, guion, t=4.0):
    """Cada paso (quién manda, bytes) debe llegar completo sin que nadie cierre. Devuelve "" o lo que salió mal."""
    for i, (q, m) in enumerate(guion, 1):
        a, b = (c, d) if q == "cliente" else (d, c)
        x = Lado(a, m, False, lee=False); y = Lado(b, cierra=False)
        mueve([x, y], t, lambda: len(y.rx) >= len(m) or bool(x.mal_tx))
        if y.rx != m:
            return f"paso {i} de {len(guion)}: el {q} mandó {len(m)} bytes ({corto(m, 60)}) y al otro lado {dif(m, y)}" + (f"; error al mandar: {x.mal_tx}" if x.mal_tx else "")
    return ""

def conecta(p, t=4.0, buf=None, ip=IP):
    s = socket.socket()
    try:
        s.settimeout(t)
        if buf: s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, buf); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, buf)
        s.connect((ip, p)); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); return s
    except OSError: s.close(); return None

class Destino:
    """El servidor al que debe llegar el puente."""
    def __init__(self, ip, puerto, cola=256, buf=None):
        self.s = socket.socket(); self.ip = ip; self.puerto = puerto; self.ultimo = 0
        try:
            self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if buf: self.s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, buf)
            self.s.bind((ip, puerto)); self.s.listen(cola)
        except OSError: self.s.close(); raise
    def acepta(self, t=4.0):
        try:
            self.s.settimeout(t); c, de_ = self.s.accept(); self.ultimo = de_[1]
            c.setblocking(True); c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); return c
        except OSError: return None
    def vacia(self, t=.15):
        for _ in range(3000):
            c = self.acepta(t)
            if c is None: return
            cierra(c)
    def cierra(self): cierra(self.s)

def con(p, de, buf=None):
    """Un cliente conectado al puente y la conexión que el puente abrió hacia el destino."""
    c = conecta(p, 4.0, buf); return c, (de.acepta(4.0) if c is not None else None)

def todo(s, t=3.0):
    s.settimeout(t); r = b""
    while True:
        b = s.recv(65536)
        if not b: return r
        r += b

def termina(a, b):
    """Cierre normal: primero termina a y después b."""
    x = Lado(a, lee=False); y = Lado(b, cierra=False); mueve([x, y], 3)
    x.lee = True; mueve([x, Lado(b, lee=False)], 3); cierra(a, b)

def tabla():
    """Conexiones TCP de la máquina: (ip local en hexadecimal, puerto local, puerto remoto, estado, inodo). Inodo 0: ningún programa la tiene."""
    r = []
    for arch in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(arch) as f: L = f.read().split("\n")[1:]
        except OSError: continue
        for x in L:
            v = x.split()
            if len(v) < 10: continue
            try: ip, lo = v[1].split(":"); r.append((ip.upper(), int(lo, 16), int(v[2].split(":")[1], 16), v[3].upper(), v[9]))
            except (ValueError, IndexError): continue
    return r

def escuchas(p):
    r = []
    for ip, lo, _, est, _ in tabla():
        if lo == p and est == "0A":
            if len(ip) == 8: r.append(socket.inet_ntoa(bytes.fromhex(ip)[::-1]))
            else: r.append(IP if ip == "0000000000000000FFFF00000100007F" else "IPv6 " + ip)
    return r

def abierta(lo, rem):
    """El estado de esa conexión si algún programa todavía la tiene abierta; si no, vacío."""
    return next((est for _, l, r, est, ino in tabla() if l == lo and r == rem and ino != "0" and est != "0A"), "")

def sockets(s):
    n = 0
    try:
        base = f"/proc/{s.p.pid}/fd"
        for f in os.listdir(base):
            try: n += os.readlink(f"{base}/{f}").startswith("socket:")
            except OSError: pass
    except (OSError, AttributeError): return None
    return n

QUE = {"quieta": "con la conexión quieta, el {a} corta de golpe (RST) y el {b} no manda ni cierra nada",
       "mandando": "el {a} corta de golpe (RST) mientras le manda muchos datos al {b}, que los va leyendo",
       "recibiendo": "el {a} corta de golpe (RST) mientras el {b} le manda muchos datos",
       "llena": "el {a} manda hasta que no cabe más porque el {b} no lee, corta de golpe (RST) y medio segundo después el {b} empieza a leer",
       "a medio cerrar": "el {a} cierra su mitad, después corta de golpe (RST) y el {b} le sigue mandando un byte cada 50 ms",
       "se va": "el {a} cierra del todo (close) y el {b} le sigue mandando un byte cada 50 ms, así que del lado del {a} responden con RST"}

def prueba(j):
    az = j.azar; t0 = time.monotonic(); limite_malo = 85 if j.examen else 23
    fallas = [0]; cajas = [0]; usados = set()
    G1 = az.randbytes(12 << 20); G2 = az.randbytes(12 << 20)

    def tarde(): return fallas[0] > 0 and time.monotonic() - t0 > limite_malo

    def libre():
        """Un puerto libre por debajo de los que el sistema reparte solo: así ninguna conexión saliente lo toma."""
        for _ in range(3000):
            p = az.randint(10000, 32000)
            if p in usados: continue
            s = socket.socket()
            try: s.bind(("0.0.0.0", p)); usados.add(p); return p
            except OSError: pass
            finally: s.close()
        return puerto_libre()

    def destino(ip=IP, cola=256, buf=None):
        for _ in range(10):
            try: return Destino(ip, libre(), cola, buf)
            except OSError: pass
        return Destino(IP, libre(), cola, buf)

    def datos(n):
        k = az.randrange(6)
        if k == 0: return bytes(n)
        if k == 1: return b"\xff" * n
        if k == 2: return (b"GET / HTTP/1.1\r\nHost: x\r\n\r\n\x00\n" * (n // 20 + 1))[:n]
        return az.randbytes(n)

    def charla(n, tam=3000): return [(az.choice(("cliente", "destino")), datos(az.randint(1, tam))) for _ in range(n)]

    def mira(g, r, ok, e, q, o, rep=None):
        if not ok: fallas[0] += 1
        return j.mira(g, r, bool(ok), e, q, o, rep)

    def limitada(f):
        """La caja negra de un caso, sin gastarse el tiempo de la prueba cuando fallan muchos."""
        def g():
            if cajas[0] >= 3 or time.monotonic() - t0 > (60 if j.examen else 14): return "(sin caja negra: ya hay otras en este informe o queda poco tiempo)"
            cajas[0] += 1
            return f()
        return g

    def negra(f):
        def g():
            de = destino(); p = libre()
            def accion(*_):
                try: f(p, de)
                except OSError: pass
            try: return j.caja_negra([str(p), de.ip, str(de.puerto)], accion, limite=5, espera_puerto=p)
            finally: de.cierra()
        return limitada(g)

    def callado(sal, e): mira("no escribe nada", 8, not sal, e, "que no escriba nada en la salida ni en la salida de errores", sal or "nada")

    def caso(p, de, f):
        """Corre un caso y anota lo que vio. f(p, de) devuelve (grupo, regla, bien, entrada, esperado, obtenido)."""
        j.sigue(); bien = True
        try: R = f(p, de)
        except OSError as x: R = [("conexión", 1, False, "una conexión a través del puente", "que funcione sin errores", f"error en la conexión: {x}")]
        for g, r, ok, e, q, o in R:
            if not mira(g, r, ok, e, q, o, None if ok else negra(f)): bien = False
        return bien

    def serie(p, de, C, cuantas=2):
        mal = 0
        for f in C:
            if not caso(p, de, f): mal += 1
            if mal >= cuantas or tarde(): break
        return mal == 0

    def queda(grupo, s, p, pd, base):
        """Rule 5: ya no hay clientes. Espera un rato y mira si el puente todavía tiene algo."""
        fin = time.monotonic() + 3.5
        while True:
            r = []; h = s.hijos() or []; n = sockets(s)
            v = [(lo, rem, est) for _, lo, rem, est, ino in tabla() if (lo == p or rem == pd) and est != "0A" and ino != "0"]
            if h: r.append(f"{len(h)} procesos hijos (Z es zombi): {h[:5]}")
            if v: r.append(f"{len(v)} conexiones abiertas (puerto local, remoto, estado): {v[:5]}")
            if n is not None and base is not None and n > base + 2: r.append(f"{n - base} conexiones que el programa nunca cerró (sockets en /proc/PID/fd)")
            if not r or time.monotonic() > fin: break
            time.sleep(.05)
        mira("no queda nada", 5, not r, f"terminaron las pruebas de {grupo!r}, ya no hay clientes y pasaron 3 segundos", "que no queden conexiones abiertas, procesos hijos ni zombis", "; ".join(r) or "no quedó nada")
        if not s.vivo(): mira("sigue prendido", 3, False, f"terminaron las pruebas de {grupo!r}", "que el puente siga atendiendo", s.estado())

    def puente(grupo, f, ip=IP, cola=256, buf=None):
        """Prende un puente con su destino, corre f(s, p, de) y revisa lo que queda. Falso si no escucha."""
        de = destino(ip, cola, buf); p = libre(); a = [str(p), de.ip, str(de.puerto)]; s = j.servidor(a, p); sal = b""
        try:
            if not s.escucha:
                mira(grupo, 1, False, f"argumentos: {a}", f"que escuche en {IP}:{p}", s.estado(), limitada(lambda: j.caja_negra(a, limite=3)))
                return False
            de.vacia(); base = sockets(s); f(s, p, de)
            if not tarde(): queda(grupo, s, p, de.puerto, base)
        finally: sal = s.para(); de.cierra()
        callado(sal, f"un puente prendido durante las pruebas de {grupo!r}")
        return True

    # ---- casos de una sola conexión ----
    def con_par(g, que, f, buf=None):
        def h(p, de):
            c, d = con(p, de, buf)
            try:
                if d is None: return [(g, 1, False, que, "que el puente reciba al cliente y abra su conexión hacia el destino", "el puente no recibió al cliente" if c is None else "al destino no le llegó ninguna conexión en 4 segundos")]
                return f(c, d)
            finally: cierra(c, d)
        return h

    def cruce(A, B, ta=65536, tb=65536, pa=0.0, pb=0.0, nota=""):
        e = f"el cliente manda {len(A)} bytes ({corto(A, 60)}) y a la vez el destino manda {len(B)} ({corto(B, 60)}){nota}; cada uno cierra su mitad al terminar"
        def f(c, d):
            x = Lado(c, A, True, ta, pa); y = Lado(d, B, True, tb, pb); mueve([x, y], 5)
            R = [("bytes intactos", 1, y.rx == A, e, "que al destino le llegue exactamente lo que mandó el cliente", dif(A, y)),
                 ("bytes intactos", 1, x.rx == B, e, "que al cliente le llegue exactamente lo que mandó el destino", dif(B, x))]
            if y.rx == A and x.rx == B: R.append(("medio cierre", 2, x.limpio() and y.limpio(), e, "que cada lado reciba el cierre normal después del último byte", f"destino: {y.final()}; cliente: {x.final()}"))
            return R
        return con_par("bytes intactos", e, f)

    def adios(A):
        e = f"el cliente manda {len(A)} bytes ({corto(A, 60)}) y cierra del todo (close)"
        def f(c, d):
            x = Lado(c, A, False, lee=False); y = Lado(d, cierra=False)
            mueve([x, y], 5, lambda: x.n >= len(A) or bool(x.mal_tx)); cierra(c); mueve([y], 4)
            R = [("bytes intactos", 1, y.rx == A, e, "que al destino le llegue todo lo que mandó el cliente", dif(A, y))]
            if y.rx == A: R.append(("medio cierre", 2, y.limpio(), e, "que el destino reciba el cierre después del último byte", y.final()))
            return R
        return con_par("bytes intactos", e, f)

    def conversa(g, nota=""):
        e = f"una conversación de {len(g)} mensajes sin cerrar nada{nota}: " + ", ".join(f"{q} {len(m)} bytes" for q, m in g[:7]) + ("..." if len(g) > 7 else "")
        def f(c, d):
            m = pinpon(c, d, g)
            return [("ida y vuelta", 1, not m, e, "que cada mensaje llegue completo al otro lado sin esperar nada más", m or "todo llegó")]
        return con_par("ida y vuelta", e, f)

    def medio(quien, A, B, pausa):
        otro = "destino" if quien == "cliente" else "cliente"
        e = f"el {quien} manda {len(A)} bytes y cierra solo su mitad; {pausa} segundos después el {otro} manda {len(B)} bytes y cierra la suya"
        def f(c, d):
            a, b = (c, d) if quien == "cliente" else (d, c)
            x = Lado(a, A, lee=False); y = Lado(b, cierra=False); mueve([x, y], 5)
            if not (y.rx == A and y.limpio()): return [("medio cierre", 2, False, e, f"que al {otro} le lleguen esos bytes y enseguida el cierre", dif(A, y))]
            x.lee = True; mueve([x], pausa)
            if x.fin or x.rx: return [("medio cierre", 2, False, e, f"que el sentido contrario siga abierto hasta que el {otro} termine", f"el {otro} no había mandado nada y en el {quien} {x.final()}, con {len(x.rx)} bytes recibidos")]
            z = Lado(b, B, lee=False); mueve([x, z], 5)
            return [("medio cierre", 2, x.rx == B and x.limpio(), e, f"que al {quien} le llegue completo lo del {otro} y después el cierre", dif(B, x) + (f"; el {otro} no pudo mandar: {z.mal_tx}" if z.mal_tx else ""))]
        return con_par("medio cierre", e, f)

    def tapada(A, B):
        e = f"los dos lados mandan a la vez ({len(A)} bytes el cliente y {len(B)} el destino) y nadie lee hasta que no cabe más; luego lee solo el destino y al final lee el cliente"
        def f(c, d):
            d.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
            x = Lado(c, A, lee=False); y = Lado(d, B, lee=False); llena([x, y]); y.lee = True; mueve([x, y], 7, lambda: y.fin)
            R = [("quien recibe tarda", 1, y.rx == A and y.limpio(), e, "que lo del cliente llegue completo aunque el otro sentido esté lleno", dif(A, y))]
            if R[0][2]:
                x.lee = True; mueve([x, y], 7)
                R.append(("quien recibe tarda", 1, x.rx == B and x.limpio(), e, "que lo del destino llegue completo cuando el cliente por fin lee", dif(B, x)))
            return R
        return con_par("quien recibe tarda", e, f, 65536)

    def corte(quien, modo, antes):
        otro = "destino" if quien == "cliente" else "cliente"; e = QUE[modo].format(a=quien, b=otro)
        def f(c, d):
            m = pinpon(c, d, antes)
            if m: return [("ida y vuelta", 1, False, "una conversación corta antes de un corte", "que cada mensaje llegue completo", m)]
            a, b = (c, d) if quien == "cliente" else (d, c); lo, rem = b.getpeername()[1], b.getsockname()[1]; y = None
            if modo == "mandando":
                x = Lado(a, G1, False, lee=False); y = Lado(b, cierra=False); mueve([x, y], 4, lambda: len(y.rx) > 1000000)
            elif modo == "recibiendo":
                x = Lado(a, cierra=False); y = Lado(b, G1, False); mueve([x, y], 4, lambda: len(x.rx) > 1000000)
            elif modo == "llena": llena([Lado(a, G1, False, lee=False)])
            elif modo == "a medio cerrar":
                y = Lado(b, cierra=False); mueve([Lado(a, b"lo ultimo", lee=False), y], 4)
                if not y.fin: return [("medio cierre", 2, False, f"el {quien} manda 9 bytes y cierra su mitad", f"que al {otro} le llegue ese cierre", y.final())]
            t = time.monotonic()
            if modo == "se va": cierra(a)
            else: corta(a)
            if modo == "llena": time.sleep(.5)
            if modo in ("a medio cerrar", "se va"): y = Lado(b, b"." * 400, False, 1, .05, lee=False)
            elif y is None: y = Lado(b, cierra=False)
            mueve([y], 3.2, lambda: y.fin or bool(y.mal_tx)); seg = time.monotonic() - t; ok = y.fin or bool(y.mal_tx)
            o = f"se cerró a los {seg:.1f} segundos" if ok else f"{seg:.1f} segundos después seguía abierta"
            if ok and modo == "quieta":
                est = abierta(lo, rem)
                while est and time.monotonic() - t < 2.3: time.sleep(.04); est = abierta(lo, rem)
                if est: ok = False; o = f"al {otro} le llegó el cierre, pero más de 2 segundos después el puente todavía tiene abierta esa conexión (estado {est} en /proc/net/tcp): trató el corte como si fuera un medio cierre"
            R = [("corte de golpe", 5, ok and seg < 2.3, e, f"que el puente cierre también la conexión del {otro} en menos de 2 segundos", o)]
            if modo in ("mandando", "llena"): R.append(("bytes intactos", 1, G1[:len(y.rx)] == y.rx, e, "que lo que alcanzó a llegar sea igual a lo que se mandó", dif(G1, y)))
            return R
        return con_par("corte de golpe", e, f, 65536)

    # ---- casos de varias conexiones ----
    def lentas(A, n):
        e = f"{n} conexiones llenas (un lado manda {len(A)} bytes y el otro no lee), una quieta y una nueva que conversa"
        def f(p, de):
            ab = []; T = []; R = []
            try:
                for i in range(n + 1):
                    c, d = con(p, de, 65536); ab += [c, d]
                    if d is None: return [("no se frenan", 3, False, e, "que el puente reciba todas las conexiones", f"la número {i + 1} no llegó al destino en 4 segundos")]
                    if i:
                        a, b = (c, d) if i % 2 else (d, c); a.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536); T.append((Lado(a, A, lee=False), b))
                llena([x for x, _ in T])
                c, d = con(p, de); ab += [c, d]
                m = "la conexión nueva no llegó al destino en 4 segundos" if d is None else pinpon(c, d, charla(8))
                R.append(("no se frenan", 3, not m, e, "que la conexión nueva funcione normal", m or "funcionó"))
                if m: return R
                m = pinpon(ab[0], ab[1], charla(4)); R.append(("no se frenan", 3, not m, e, "que la que estaba quieta siga funcionando", m or "funcionó"))
                L = [(x, Lado(b, cierra=False)) for x, b in T]; mueve([l for q in L for l in q], 9)
                for _, y in L: R.append(("quien recibe tarda", 1, y.rx == A and y.limpio(), e + "; al final los que no leían leen todo", "que no se pierda ni un byte y llegue el cierre", dif(A, y)))
                return R
            finally: cierra(*ab)
        return f

    def cien(n, M):
        e = f"{n} clientes conectados al mismo tiempo"
        def f(p, de):
            cs = []; ds = []
            try:
                for _ in range(n): c = socket.socket(); cs.append(c); c.setblocking(False); c.connect_ex((IP, p))
                fin = time.monotonic() + 9
                while len(ds) < n and time.monotonic() < fin:
                    d = de.acepta(max(.05, min(4.0, fin - time.monotonic())))
                    if d is None: break
                    ds.append(d)
                if len(ds) < n: return [("cien a la vez", 3, False, e, f"que el puente abra {n} conexiones hacia el destino", f"al destino le llegaron {len(ds)}")]
                num = [struct.pack(">I", i) for i in range(n)]
                X = [Lado(c, num[i], False, lee=False) for i, c in enumerate(cs)]; Y = [Lado(d, cierra=False) for d in ds]
                mueve(X + Y, 6, lambda: all(len(y.rx) >= 4 for y in Y)); quien = {bytes(y.rx): y.s for y in Y}
                if set(quien) != set(num): return [("cien a la vez", 3, False, e + "; cada uno manda su número en 4 bytes", "que cada número llegue por su propia conexión", f"llegaron bien {len(set(quien) & set(num))} de {n}")]
                P = [(i, Lado(cs[i], M[i][0]), Lado(quien[num[i]], M[i][1])) for i in range(n) if i % 5]
                mueve([l for _, x, y in P for l in (x, y)], 10)
                mal = [(i, x, y) for i, x, y in P if y.rx != M[i][0] or x.rx != M[i][1] or not x.limpio() or not y.limpio()]
                o = "todas bien"
                if mal: i, x, y = mal[0]; o = f"fallaron {len(mal)} de {len(P)}. La primera, del cliente al destino: {dif(M[i][0], y)}. Del destino al cliente: {dif(M[i][1], x)}"
                R = [("cien a la vez", 3, not mal, e + "; cuatro de cada cinco mandan y reciben a la vez hasta 60.000 bytes y las demás se quedan quietas", "que cada una reciba exactamente lo suyo y el cierre", o)]
                if mal: return R
                m = ""
                for i in range(0, n, 5):
                    m = pinpon(cs[i], quien[num[i]], [("cliente", b"sigo aqui " + num[i]), ("destino", num[i] + b" yo tambien")])
                    if m: break
                R.append(("cien a la vez", 3, not m, e + "; cuando las demás terminan, las que estaban quietas conversan", "que sigan funcionando", m or "funcionaron"))
                return R
            finally: cierra(*cs, *ds)
        return f

    # ---- grupos ----
    def g_basico():
        v = {}
        def f(s, p, de):
            kb = s.ram_kb()
            if kb is not None: j.datos["ram_kb"] = kb
            mira("memoria", 9, kb is None or kb < 200, "el puente recién prendido y sin clientes", "menos de 200 KB de RAM", f"{kb} KB")
            donde = escuchas(p); x = conecta(p, 2, ip="127.0.0.2"); cierra(x)
            mira("dónde escucha", 1, x is None and all(i == IP for i in donde), f"puerto local {p}: se leen las direcciones donde escucha y se intenta entrar por 127.0.0.2", "que escuche solo en 127.0.0.1", f"escucha en {donde}" + ("; aceptó una conexión a 127.0.0.2" if x is not None else ""))
            if x is not None: de.vacia(.2)
            c, d = con(p, de); cierra(c, d); v["ok"] = d is not None; hola = cruce(b"hola\n", b"chao\n")
            if d is None: mira("conexión", 1, False, "un cliente se conecta al puente", "que el puente abra otra conexión hacia el destino", "el puente no recibió al cliente" if c is None else "al destino no le llegó ninguna conexión en 4 segundos", negra(hola))
            else: caso(p, de, hola)
        return puente("básico", f) and v.get("ok", False)

    def g_argumentos():
        dp = str(libre()); C = []
        for n in (0, 1, 2, 4, 5): p = libre(); C.append((f"{n} argumentos en vez de 3", [str(p), IP, dp, "1", "x"][:n], p))
        p = libre(); C.append(("un cuarto argumento, vacío", [str(p), IP, dp, ""], p))
        def malos(n):
            b = str(n); i = az.randrange(len(b))
            return ["0", "65536", "99999", "-1", "-" + b, "", "abc", b + "x", "x" + b, b + ":", b + "/", str(65536 + n), str(2 ** 32 + n), str(2 ** 64 + n), "9" * 40, str(az.randint(65537, 999999)), b[:i] + az.choice("abxyz_,;") + b[i + 1:]]
        n = libre()
        for m in malos(n): C.append((f"puerto local {m!r}", [m, IP, dp], n))
        for m in malos(int(dp)): p = libre(); C.append((f"puerto destino {m!r}", [str(p), IP, m], p))
        o = [str(az.randint(1, 254)) for _ in range(4)]; k = az.randrange(4)
        for m in ["256.0.0.1", "127.256.0.1", "127.0.256.1", "127.0.0.256", "127.0.0.257", "127.0.0.1000", "127.0.0", "127", "127.0.0.1.1", "127.0.0.", ".127.0.0.1", "127..0.1", "127.0.0.1.", "", "...", "localhost", "127.0.0.1x", "x127.0.0.1", "127.0.0.a", "127.0.x.1", "127.0.0.-1", "127,0,0,1", "127.0.0:1", "127.0.0/1", "127.0.0.1/", "127.0.0.1:" + dp, "2130706433", "::1", "127.0.0.4294967297", "4294967423.0.0.1", "127.0.0.18446744073709551617",
                  ".".join(o[:3]), ".".join(o + ["1"]), ".".join(o[:k] + [str(az.randint(256, 999))] + o[k + 1:]), ".".join(o[:k] + [""] + o[k + 1:])]:
            p = libre(); C.append((f"IP {m!r}", [str(p), m, dp], p))
        def una(que, a, p):
            j.sigue(); cod, sa, er, _ = j.corre(a, limite=3); q = escuchas(p) if p else []
            mira("argumentos", 6, cod == 1 and not q, f"{que}; argumentos: {a}", "salir con código 1, sin escuchar", codigo(cod) + (f"; quedó algo escuchando en el puerto {p}" if q else "") + (f" {corto(er)}" if cod == -99999 else ""), limitada(lambda: j.caja_negra(a, limite=3)))
            if cod != -99999: mira("no escribe nada", 8, not sa and not er, f"argumentos: {a}", "que no escriba nada en la salida ni en la salida de errores", (sa or er) or "nada")
        orden = list(C); az.shuffle(orden); ex = ThreadPoolExecutor(12)
        try:
            for r in [ex.submit(una, *x) for x in orden]: r.result()
        finally: ex.shutdown(wait=True, cancel_futures=True)
        for ip in (IP, "0.0.0.0"):
            p = libre(); o = socket.socket()
            try: o.bind((ip, p)); o.listen(5)
            except OSError: cierra(o); continue
            try: una(f"otro programa ya escucha en {ip}:{p}", [str(p), IP, dp], None)
            finally: cierra(o)
        p = libre(); a = [str(p), IP, dp]; s = j.servidor(a, p)
        try:
            if s.escucha: una("otro puente igual ya escucha en ese puerto", a, None)
        finally: s.para()
        if not fallas[0]:
            for que, a, p in az.sample(C[2:6] + C[23:], 3):
                t = str(j.caja_negra(a, limite=3)); v = re.search(r"\blisten\([^\n]*= 0\b", t)
                mira("argumentos", 6, not v, f"{que}; argumentos: {a}", "salir con código 1 sin haber escuchado", f"escuchó antes de salir: {v.group(0)}" if v else "no escuchó")

    def g_limites():
        dp = libre(); mal = 0
        for que, lo, ip, pd in (("el puerto local más alto", 65535, IP, dp), ("el puerto destino más bajo", 0, IP, 1), ("el puerto destino más alto", 0, IP, 65535), ("la IP más baja", 0, "0.0.0.0", dp), ("la IP más alta", 0, "255.255.255.255", dp), ("una IP con 0 y 255 en el medio", 0, "10.0.255.1", dp)):
            j.sigue(); p = lo or libre()
            if lo:
                x = socket.socket()
                try: x.bind(("0.0.0.0", lo))
                except OSError: continue
                finally: x.close()
            a = [str(p), ip, str(pd)]; s = j.servidor(a, p); ok = s.escucha; est = s.estado(); sal = s.para()
            if not mira("argumentos en el borde", 6, ok, f"{que}; argumentos: {a}", f"son válidos, así que debe escuchar en {IP}:{p}", est, limitada(lambda: j.caja_negra(a, limite=3))): mal += 1
            callado(sal, f"argumentos: {a}")
            if mal >= 2: break

    BORDES = [0, 1, 2, 511, 512, 1023, 1024, 1025, 1460, 2048, 4095, 4096, 4097, 8191, 8192, 8193, 16383, 16384, 16385, 32768, 65535, 65536, 65537, 131072, 262145]
    def g_bytes():
        def f(s, p, de):
            otros = list(BORDES); az.shuffle(otros); C = [cruce(datos(a), datos(b)) for a, b in zip(BORDES, otros)]
            C += [cruce(bytes(range(256)) * 3, bytes(range(255, -1, -1)) * 5), cruce(datos(2000000), b""), cruce(b"", datos(2000000))]
            C += [adios(datos(n)) for n in (1, 4096, az.randint(100000, 3000000))]
            C += [cruce(datos(az.randint(1, 3000000)), datos(az.randint(1, 3000000))) for _ in range(j.veces(2))]
            serie(p, de, C)
        puente("bytes intactos", f, f"127.{az.randint(1, 254)}.{az.randint(1, 254)}.{az.randint(2, 254)}")

    def g_ritmo():
        t = lambda: az.randint(1, 1500)
        def f(s, p, de):
            C = [conversa([("destino", datos(40))] + charla(6), "; el destino habla primero"), conversa([("cliente", datos(40))] + charla(6)), conversa(charla(40, 1)), conversa(charla(6, 200000)),
                 cruce(datos(250), datos(250), 1, 1, .001, .001, " de a un byte"), cruce(datos(40000), datos(30000), t, t, .001, .001, " en pedazos de 1 a 1500 bytes"),
                 cruce(datos(5000), datos(9000), 1000, 3000, .2, .3, " con pausas de 0,2 y 0,3 segundos entre pedazos")]
            for _ in range(j.veces(2)): C.append(az.choice((lambda: conversa(charla(az.randint(5, 25), az.choice((1, 100, 5000, 70000)))), lambda: cruce(datos(az.randint(1, 60000)), datos(az.randint(1, 60000)), t, t, .001, .002, " en pedazos de 1 a 1500 bytes")))())
            serie(p, de, C)
        puente("en pedazos", f)

    def g_medio():
        def f(s, p, de):
            C = [medio(q, datos(a), datos(b), t) for q in ("cliente", "destino") for a, b, t in ((20, 3000, .3), (0, 1, .1), (300000, 700000, .2), (5, 0, .2))]
            C += [medio(az.choice(("cliente", "destino")), datos(100), datos(100), 1.8)]
            C += [medio(az.choice(("cliente", "destino")), datos(az.choice((0, 1, 4096, az.randint(1, 500000)))), datos(az.choice((0, 1, 4096, az.randint(1, 500000)))), az.choice((0, .05, .3))) for _ in range(j.veces(3))]
            serie(p, de, C)
        puente("medio cierre", f)

    def g_presion():
        puente("quien recibe tarda", lambda s, p, de: serie(p, de, [tapada(G1, G2)] + [tapada(G2[:az.randint(1, 12000000)], G1[:az.randint(1, 12000000)]) for _ in range(j.veces(1, 3))], 1), buf=65536)

    def g_rechazo():
        pd = libre(); p = libre(); a = [str(p), IP, str(pd)]; s = j.servidor(a, p); ab = []; de = [None]; sal = b""; G = "destino rechaza"
        def neg():
            q = libre()
            def accion(*_):
                c = conecta(q, 2)
                if c is not None: mueve([Lado(c, b"hola", False)], 3); cierra(c)
            return j.caja_negra([str(q), IP, str(libre())], accion, limite=4, espera_puerto=q)
        def rechazada(m, n=1):
            j.sigue(); C = [conecta(p, 3) for _ in range(n)]; e = f"nadie escucha en el puerto destino; clientes que entran a la vez: {n}, cada uno manda {len(m)} bytes ({corto(m, 40)})"
            try:
                if any(c is None for c in C): return mira(G, 4, False, e, "que el puente siga recibiendo clientes", "no recibió a uno de ellos; " + s.estado(), limitada(neg))
                L = [Lado(c, m, False) for c in C]; mueve(L, 4); quedan = sum(not l.fin for l in L); raro = next((l for l in L if l.rx), None)
                return mira(G, 4, not quedan and raro is None, e, "que el puente cierre la conexión de cada cliente", f"{quedan} siguieron abiertas 4 segundos después" if quedan else f"a un cliente le llegaron bytes que nadie mandó: {corto(bytes(raro.rx), 80)}" if raro else "las cerró", limitada(neg))
            finally: cierra(*C)
        def atiende(e):
            de[0] = None
            for _ in range(20):
                try: de[0] = Destino(IP, pd); break
                except OSError: time.sleep(.05)
            if de[0] is None: return True
            c, d = con(p, de[0]); ab.extend([c, d]); m = "la conexión no llegó al destino; " + s.estado() if d is None else pinpon(c, d, charla(4))
            return mira(G, 4, not m, e, "que lo atienda normal", m or "funcionó")
        try:
            if not s.escucha: mira(G, 1, False, f"argumentos: {a}; todavía nadie escucha en el destino", f"que escuche en {IP}:{p}", s.estado()); return
            base = sockets(s)
            for m in (b"", b"hola", datos(100000)):
                if not rechazada(m): return
            if not atiende("el destino rechazó varias conexiones y ahora sí escucha; entra otro cliente") or de[0] is None: return
            de[0].cierra()
            if not rechazada(b"x") or not rechazada(datos(200), j.veces(20, 90)): return
            m = pinpon(ab[0], ab[1], charla(4)); mira(G, 4, not m, "el destino rechaza conexiones nuevas, pero hay una que ya estaba abierta y vuelve a conversar", "que siga funcionando", m or "funcionó")
            atiende("el destino volvió a escuchar después de rechazar muchas conexiones; entra otro cliente")
            cierra(*ab); queda(G, s, p, pd, base)
        finally:
            cierra(*ab)
            if de[0] is not None: de[0].cierra()
            sal = s.para()
        callado(sal, "un puente al que el destino le rechazó conexiones")

    def g_cortes():
        def f(s, p, de):
            t = con(p, de); C = [corte(q, m, charla(az.choice((0, 3)))) for _ in range(j.veces(1, 3)) for q in ("cliente", "destino") for m in QUE]; az.shuffle(C)
            try:
                serie(p, de, C, 3)
                if tarde(): return
                n = j.veces(20, 100)
                for _ in range(n):
                    c = conecta(p, 3)
                    if c is not None: corta(c)
                time.sleep(.3); de.vacia(.2); e = f"después de {len(C)} cortes y de {n} clientes que cortan de golpe apenas se conectan, una conexión que estaba quieta desde el principio vuelve a conversar"
                m = "esa conexión nunca llegó al destino" if t[1] is None else pinpon(t[0], t[1], charla(4)); mira("corte de golpe", 3, not m, e, "que siga funcionando", m or "funcionó")
            finally: cierra(*t)
            caso(p, de, cruce(datos(3000), datos(5000), nota=", después de muchos cortes de golpe"))
        puente("cortes de golpe", f, buf=65536)

    def g_cien():
        def f(s, p, de):
            for _ in range(j.veces(2, 5)):
                if not caso(p, de, cien(100, [(datos(az.randint(1, 60000)), datos(az.randint(1, 60000))) for _ in range(100)])) or tarde(): break
        puente("cien a la vez", f)

    def g_lentas():
        puente("lentas y quietas", lambda s, p, de: serie(p, de, [lentas(G1, n) for n in ((2,) if not j.examen else (2, 4, 6))], 1), buf=65536)

    def g_fila():
        """El destino tarda en recibir una conexión nueva (su fila de espera está llena). Las que ya estaban no se frenan."""
        def f(s, p, de):
            t = con(p, de); ab = [*t]; e = "el destino tarda en recibir una conexión nueva porque su fila de espera está llena; mientras tanto conversa otra que ya estaba abierta"
            try:
                if t[1] is None: mira("no se frenan", 1, False, "un cliente se conecta", "que llegue al destino", "no llegó"); return
                r = [conecta(de.puerto, 2), conecta(de.puerto, 2)]; ab += r; x = conecta(de.puerto, .4); ab.append(x)
                if x is not None or r[0] is None or r[1] is None: return    # aquí la fila no se llena así: no se puede probar
                mios = {q.getsockname()[1] for q in r}; c = conecta(p, 3); ab.append(c); m = datos(500)
                if c is None: mira("no se frenan", 3, False, e, "que el puente reciba al cliente nuevo", "no lo recibió"); return
                mueve([Lado(c, m, lee=False)], 1); time.sleep(.3); g = pinpon(t[0], t[1], charla(6), 1.5)
                mira("no se frenan", 3, not g, e, "que la que ya estaba abierta siga conversando", g or "funcionó"); d = None; fin = time.monotonic() + 8
                while time.monotonic() < fin:
                    d = de.acepta(max(.05, fin - time.monotonic())); ab.append(d)
                    if d is None or de.ultimo not in mios: break
                if d is None: mira("no se frenan", 1, False, e + "; después el destino recibe a todos", "que la conexión nueva llegue al destino", "no llegó en 8 segundos"); return
                y = Lado(d, cierra=False); mueve([y], 4)
                mira("bytes intactos", 1, y.rx == m, f"el cliente mandó {len(m)} bytes ({corto(m, 60)}) y cerró su mitad antes de que el destino recibiera la conexión", "que lleguen todos", dif(m, y))
            finally: cierra(*ab)
        for _ in range(j.veces(1, 2)): puente("destino lento en recibir", f, cola=1)

    def g_reinicio():
        de = destino(); p = libre(); a = [str(p), IP, str(de.puerto)]; ab = []
        try:
            for v in range(j.veces(3, 8)):
                j.sigue(); s = j.servidor(a, p); sal = b""; g = 7 if v else 1
                e = f"arranque {v + 1} en el mismo puerto {p}, enseguida de apagarlo con conexiones recientes: unas que terminó el destino, otras el cliente y otras todavía abiertas" if v else f"primer arranque en el puerto {p}"
                try:
                    if not mira("reinicio", g, s.escucha, e, f"que escuche en {IP}:{p}", s.estado()): return
                    de.vacia(.1); P = []
                    for i in range(6):
                        c, d = con(p, de); ab += [c, d]; m = "la conexión no llegó al destino" if d is None else pinpon(c, d, charla(2))
                        if m: mira("reinicio", g, False, e, "que atienda normal", m); return
                        P.append((c, d))
                    for i, (c, d) in enumerate(P):
                        if i % 3 == 0: termina(d, c)
                        elif i % 3 == 1: termina(c, d)
                finally: sal = s.para()
                callado(sal, e)
        finally: cierra(*ab); de.cierra()

    def g_seguidas():
        n = j.veces(360, 1800)
        def f(s, p, de):
            ram = []; mal = ""
            for i in range(n):
                if i % 40 == 0: j.sigue()
                m = az.randbytes(az.randint(1, 900)); c = conecta(p, 3); d = de.acepta(3) if c is not None else None
                try:
                    if d is None: mal = "el puente no recibió al cliente" if c is None else "no llegó al destino"
                    else:
                        c.sendall(m); c.shutdown(socket.SHUT_WR); r = todo(d); d.sendall(m[::-1]); d.close(); b = todo(c)
                        if r != m or b != m[::-1]: mal = f"se mandaron {len(m)} bytes ({corto(m, 60)}); al destino llegaron {len(r)} ({corto(r, 60)}) y de los {len(m)} de vuelta llegaron {len(b)}"
                except OSError as x: mal = f"error en la conexión: {x}"
                finally: cierra(c, d)
                if mal: mal = f"conexión {i + 1}: {mal}; {s.estado()}"; break
                if (i + 1) % (n // 3) == 0: time.sleep(.3); ram.append(s.ram_kb() or 0)
            mira("muchas seguidas", 1, not mal, f"{n} conexiones cortas, una detrás de otra: el cliente manda, cierra su mitad y el destino contesta y cierra", "que todas funcionen", mal or "funcionaron")
            if len(ram) == 3:
                j.datos["ram_kb_despues"] = ram[2]; crece = min(ram[1] - ram[0], ram[2] - ram[1])
                mira("memoria", 9, ram[2] < 200 or crece < 2 * (n // 3), f"tres tandas de {n // 3} conexiones cortas; se mide la RAM sin clientes después de cada una", "que en reposo no pase de 200 KB ni crezca con cada tanda", f"{ram[0]}, {ram[1]} y {ram[2]} KB")
        puente("muchas seguidas", f)

    if not g_basico(): g_argumentos(); return
    for g in (g_argumentos, g_limites, g_bytes, g_ritmo, g_medio, g_presion, g_rechazo, g_cortes, g_cien, g_lentas, g_fila, g_reinicio, g_seguidas):
        if tarde(): return
        j.sigue()
        try: g()
        except OSError as x: mira("conexión", 1, False, f"pruebas de {g.__name__[2:]}", "que las conexiones a través del puente funcionen", f"error: {x}")

Juez(4096, 38, 9).juzga(prueba)
