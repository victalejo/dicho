"""Lo común a todos los jueces: lanzar el programa, comparar, y armar el informe que lee la IA."""
import errno, json, os, random, re, resource, signal, socket, struct, subprocess, sys, tempfile, threading, time, traceback, weakref

AQUI = os.path.dirname(os.path.abspath(__file__))

class Basta(Exception): pass

# ---------- quedarse sin procesos: saber si los gastó el juez o el programa ----------
LANZADOS = set()
MUCHOS = 1000  # hilos y procesos de una sola copia del programa desde los que la culpa es de ella

class Lanza(subprocess.Popen):
    """Anota lo que prende el juez, para distinguirlo de los procesos que suelta el programa. De cada copia del programa guarda además
    lo que hace falta para saber si se murió sola: las señales que le mandó el juez, si alcanzó a atender y si el juez ya la cerró."""
    atendio = esperada = cerrada = False
    def __init__(self, *a, **k):
        self.senales = set(); super().__init__(*a, **k); LANZADOS.add(self.pid); L = k.get("args", a[0] if a else ""); L = L if isinstance(L, (list, tuple)) else [L]
        if PROGRAMA and any(PROGRAMA in str(x) for x in L) and not any(str(x).endswith("rastro.py") for x in L): COPIAS[self.pid] = weakref.ref(self)
    def wait(self, timeout=None):
        n = super().wait(timeout)
        if sys.exc_info()[1] is None: self.esperada = True  # el juez esperó a que terminara: que termine puede ser lo correcto
        return n
    def cierra(self):
        """El juez terminó con esta copia. Si la cierra por un error que va de salida, lo anota en ese error: para él, la copia seguía en uso."""
        x = sys.exc_info()[1]; self.cerrada = True
        if x is not None: x.en_uso = getattr(x, "en_uso", ()) + (self.pid,)
    def murio_sola(self):
        n = self.returncode
        if n is None: return False
        return -n not in self.senales if n < 0 else not (self.esperada or self.senales - {signal.SIGKILL})  # a quien matan con SIGKILL no alcanza a salir con código
subprocess.Popen = Lanza

HIJOS = set()  # los procesos que hijos() le mostró al juez
prlimit_real = resource.prlimit
def prlimit(pid, recurso, *limites):
    """Un hijo del programa puede terminar entre que el juez lo ve y le cambia el límite. Ya no hay a quién cambiárselo: no es un error de nadie."""
    try: return prlimit_real(pid, recurso, *limites)
    except ProcessLookupError:
        if pid not in HIJOS: raise
        return resource.getrlimit(recurso)
resource.prlimit = prlimit

# ---------- un error del juez: saber si viene de que el programa se murió ----------
PROGRAMA = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""
COPIAS = {}  # pid -> referencia a cada copia del programa que prendió el juez
INOFENSIVAS = {0, signal.SIGSTOP, signal.SIGCONT, signal.SIGCHLD, signal.SIGWINCH, signal.SIGURG}

def anota_senal(evento, args):
    """Python avisa aquí de cada señal que manda el juez, la mande como la mande."""
    if evento in ("os.kill", "os.killpg"):
        try:
            p = COPIAS.get(abs(args[0]), lambda: None)()
            if p is not None and args[1] not in INOFENSIVAS: p.senales.add(int(args[1]))
        except Exception: pass
sys.addaudithook(anota_senal)

def muerte_detras(x):
    """Si el juez tropezó porque el programa se murió solo mientras lo usaba, dice cómo murió. Si no, devuelve "": el error es del juez.
    Un nombre que no existe o un módulo que falta siempre es del juez, aunque el programa también se haya muerto."""
    if isinstance(x, (NameError, ImportError, SyntaxError)): return ""
    en_uso = set(); vistos = []; e = x; tope = time.time() + .3
    while e is not None and e not in vistos: vistos.append(e); en_uso |= set(getattr(e, "en_uso", ())); e = e.__context__
    for p in reversed([r() for r in list(COPIAS.values())]):
        if p is None or p.cerrada and p.pid not in en_uso: continue
        while p.poll() is None and time.time() < tope: time.sleep(.01)
        busca_proceso = isinstance(x, ProcessLookupError) or isinstance(x, OSError) and str(x.filename).startswith(f"/proc/{p.pid}/")
        # Una copia que salió con código sin haber atendido pudo salir como debía, por ejemplo si el puerto estaba ocupado.
        if p.murio_sola() and (busca_proceso or p.atendio or p.returncode < 0): return f"el programa {codigo(p.returncode)}"
    return ""

def sin_recursos(x):
    """El sistema no dejó crear otro hilo o proceso. Un ENOMEM con nombre de archivo es distinto: ese ejecutable pide demasiada memoria."""
    if isinstance(x, RuntimeError): return "new thread" in str(x)
    return isinstance(x, OSError) and any(m.filename.endswith("subprocess.py") for m in traceback.extract_tb(x.__traceback__)) and (x.errno == errno.EAGAIN or x.errno == errno.ENOMEM and x.filename is None)

def negados():
    """Cuántas veces la jaula negó un proceso por el límite. None si aquí no se puede saber."""
    for f in ("/sys/fs/cgroup/pids.events", "/sys/fs/cgroup/pids/pids.events"):
        try: return int(re.search(r"^max (\d+)", open(f).read(), re.M)[1])
        except (OSError, TypeError): pass

def a_todos(senal):
    """Le manda una señal a todo lo que hay en la jaula, menos al juez. Fuera de la jaula alcanzaría a los procesos de la persona: ahí no hace nada."""
    if os.getpid() == 1:
        try: os.kill(-1, senal)
        except OSError: pass

class Censo:
    """Mira cada tanto cuántos hilos y procesos tienen el juez y cada copia del programa. Guarda el máximo de cada cuenta."""
    def __init__(self): self.juez = self.copias = self.mayor = self.total = 0
    def cuenta(self):
        P = {}; yo = os.getpid(); C = {}
        for d in os.listdir("/proc"):
            if not d.isdigit(): continue
            try: s = open(f"/proc/{d}/stat").read()
            except OSError: continue
            c = s[s.rindex(")") + 2:].split(); P[int(d)] = int(c[1]), int(c[17])
        for p, (_, hilos) in P.items():
            if p == yo: continue
            r = p; pasos = 0
            while P.get(r, (yo, 0))[0] != yo and P[r][0] in P and pasos < 99: r = P[r][0]; pasos += 1
            r = r if r in LANZADOS else 0  # 0: los que el programa dejó sueltos
            C[r] = C.get(r, 0) + hilos
        self.juez = max(self.juez, P.get(yo, (0, 0))[1]); self.copias = max(self.copias, len(C)); self.mayor = max([self.mayor, *C.values()]); self.total = max(self.total, sum(h for _, h in P.values()))
    def cierra(self):
        """Ya no caben más procesos: congela a los demás, para que no le quiten el procesador al juez, y los cuenta."""
        a_todos(signal.SIGSTOP); self.cuenta()
    def vigila(self):
        while True:
            t = time.time()
            try: self.cuenta()
            except (OSError, ValueError, IndexError): pass
            time.sleep(max(.25, 10 * (time.time() - t)))

def codigo(n):
    if n is None: return "no terminó a tiempo"
    if n == -99999: return "el sistema no lo pudo ejecutar"
    return f"murió por {signal.Signals(-n).name}" if n < 0 else f"salió con código {n}"

def corto(x, n=300):
    t = ascii(x.decode("latin1")) if isinstance(x, (bytes, bytearray)) else "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(x))
    return t if len(t) <= n else t[:n] + f"… ({len(t)} caracteres)"

def explica_elf(b):
    """Lee la cabecera como la lee el núcleo y señala lo que impide arrancar."""
    if len(b) < 64: return f"El archivo mide {len(b)} bytes y la sola cabecera ELF necesita 64."
    tipo, maq, ver, ent, pho, sho, fl, eh, pe, pn = struct.unpack_from("<HHIQQQIHHH", b, 16); L = [f"tipo={tipo} máquina={maq} entrada=0x{ent:X} tabla de segmentos en 0x{pho:X}, {pn} de {pe} bytes, cabecera de {eh}"]; mal = []; dentro = False
    if tipo not in (2, 3): mal.append("el tipo tiene que ser 2 (ejecutable)")
    if maq != 62: mal.append("la máquina tiene que ser 62 (x86-64)")
    if pe != 56: mal.append("cada entrada de la tabla de segmentos mide 56 bytes")
    if not 0 < pn < 100 or pho + 56 * pn > len(b): return "\n".join(L + mal + ["la tabla de segmentos no cabe en el archivo o está vacía"])
    for i in range(pn):
        t, f, o, v, _, fs, ms, al = struct.unpack_from("<IIQQQQQQ", b, pho + 56 * i); L.append(f"segmento {i}: tipo={t} permisos={f} (1=ejecutar, 2=escribir, 4=leer) posición=0x{o:X} dirección=0x{v:X} en archivo={fs} en memoria={ms} alineación=0x{al:X}")
        if t != 1: continue
        if o % 4096 != v % 4096: mal.append(f"segmento {i}: posición y dirección tienen que coincidir en los últimos 12 bits")
        if fs > ms: mal.append(f"segmento {i}: el tamaño en memoria es menor que en el archivo")
        if o + fs > len(b): mal.append(f"segmento {i}: llega hasta 0x{o + fs:X} y el archivo mide 0x{len(b):X}")
        if ms > fs and not f & 2: mal.append(f"segmento {i}: pide más memoria que archivo sin permiso de escritura")
        if v <= ent < v + fs: dentro = True; mal += [] if f & 1 else [f"segmento {i}: tiene la entrada pero no permiso de ejecutar"]
    if not dentro: mal.append("la entrada no cae dentro de ningún segmento cargable")
    return "\n".join(L + ["Problemas: " + "; ".join(mal) if mal else "No veo problemas en la cabecera."])

def puerto_libre():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

class Juez:
    """Cada comprobación dice a qué regla del contrato pertenece. Guarda las primeras fallas de cada grupo."""
    def __init__(self, maximo_bytes=16384, tiempo=60, regla_tamano="tamaño máximo"):
        self.prog, semilla, self.modo = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "practica"
        self.azar = random.Random(semilla); self.examen = self.modo == "examen"; self.n = 0; self.mal = 0; self.grupos = {}; self.fallas = []; self.datos = {}; self.reglas = set(); self.sin_comprobar = {}
        self.fin_a = time.time() + tiempo * (3 if self.examen else 1) * int(os.environ.get("HOLGURA", "1")); self.cerrojo = threading.Lock(); self.tmp = tempfile.mkdtemp(prefix="juez-"); self.motivo = ""; self.censo = Censo(); self.reventada = ""  # cómo murió la última copia de corre(), si fue por una señal que no mandó el juez
        self.tam = os.path.getsize(self.prog)
        self.mira("tamaño", regla_tamano, self.tam <= maximo_bytes, esperado=f"{maximo_bytes} bytes o menos", obtenido=f"{self.tam} bytes")

    def no_compruebo(self, regla, motivo): self.sin_comprobar[str(regla)] = str(motivo)

    def veces(self, practica, examen=None): return (examen if examen is not None else practica * 5) if self.examen else practica

    def mira(self, grupo, regla, bien, entrada="", esperado="", obtenido="", repite=None):
        with self.cerrojo:
            g = self.grupos.setdefault(grupo, [0, 0]); g[0] += 1; self.n += 1; self.reglas.add(str(regla))
            if bien: return True
            g[1] += 1; self.mal += 1
            if g[1] <= 2: self.fallas.append(dict(grupo=grupo, regla=str(regla), entrada=corto(entrada, 700), esperado=corto(esperado), obtenido=corto(obtenido), repite=repite))
        if self.mal >= 40: self.motivo = "me detuve a las 40 fallas"; raise Basta
        return False

    def sigue(self):
        if time.time() > self.fin_a: self.motivo = "me detuve: se acabó el tiempo de la prueba"; raise Basta

    def corre(self, args, env=None, limite=8, entrada=None, cwd=None):
        t = time.time(); S = {1: b"", 2: b""}
        try: p = subprocess.Popen([self.prog] + [str(a) for a in args], env=env, cwd=cwd, stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as x:
            if sin_recursos(x): self.censo.cierra(); raise
            self.reventada = ""; return -99999, b"", f"el sistema no lo pudo ejecutar: {x.strerror}".encode(), 0
        def toma(n, tubo):  # un programa malo puede escribir sin parar: se corta a los 4 MB
            b = bytearray()
            while len(b) < 4 << 20:
                x = tubo.read1(65536)
                if not x: break
                b += x
            else: p.kill()
            S[n] = bytes(b)
        def da():
            try: p.stdin.write(entrada); p.stdin.close()
            except OSError: pass
        H = [threading.Thread(target=toma, args=(1, p.stdout), daemon=True), threading.Thread(target=toma, args=(2, p.stderr), daemon=True)] + ([threading.Thread(target=da, daemon=True)] if entrada is not None else []); [h.start() for h in H]
        try: cod = p.wait(limite)
        except subprocess.TimeoutExpired: p.kill(); p.wait(); cod = None
        seg = time.time() - t; [h.join(1) for h in H[:2]]; p.cierra(); self.reventada = f"el programa {codigo(cod)}" if cod is not None and cod < 0 and p.murio_sola() else ""; return cod, S[1], S[2], seg

    def caja_negra(self, args, accion=None, env=None, cwd=None, limite=7, espera_puerto=None):
        """Repite un caso con el programa vigilado y devuelve lo que hizo por dentro."""
        f = tempfile.mktemp(dir=self.tmp); p = subprocess.Popen([sys.executable, AQUI + "/rastro.py", f, self.prog] + [str(a) for a in args], env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if espera_puerto: espera(espera_puerto, p, 2)
            if accion:
                try: accion()
                except Exception: pass
                time.sleep(.15)
            else: p.wait(limite)
        except subprocess.TimeoutExpired: pass
        finally: p.kill(); p.wait()
        try: return resume(open(f, errors="replace").read())
        except OSError: return ""

    def servidor(self, args, puerto, env=None, cwd=None): return Servidor(self, args, puerto, env, cwd)

    def juzga(self, prueba):
        t = time.time(); threading.Thread(target=self.censo.vigila, daemon=True).start(); agotado = False
        try:
            cod, _, e, _ = self.corre([], limite=.5)
            if cod == -99999: self.mira("arranque", "ejecutable", False, "ejecutar el archivo", "que el sistema lo cargue", e, lambda: explica_elf(open(self.prog, "rb").read()))
            else: self.reventada = ""; prueba(self)
        except Basta: pass
        except Exception as x:  # el programa se murió o dejó de atender en medio de un caso, o ya no caben más procesos. Cualquier otra cosa es un error del juez
            agotado = sin_recursos(x); muerte = "" if agotado else muerte_detras(x) or ("" if isinstance(x, (NameError, ImportError, SyntaxError)) else self.reventada)
            if not agotado and not muerte and not isinstance(x, (ConnectionError, TimeoutError, MemoryError)): raise
            if agotado: self.censo.cierra()
            q = [m for m in traceback.extract_tb(x.__traceback__) if m.filename.endswith("juez.py")]
            try: self.mira("sigue atendiendo", "funcionamiento", False, f"en medio de la prueba{', al correr: ' + q[-1].line if q else ''}", "que el programa siga corriendo" if muerte else "que el programa acepte la conexión y responda", f"{muerte} sin que el juez lo cerrara (el juez lo notó por {type(x).__name__}: {x})" if muerte else f"{type(x).__name__}: {x}")
            except Basta: pass
        agotado = agotado or bool(self.mal and (negados() or self.censo.total >= .9 * int(os.environ.get("PROCESOS", "1000000")))); c = self.censo
        if agotado and c.mayor >= MUCHOS:
            agotado = False; a_todos(signal.SIGKILL); self.fallas = [f for f in self.fallas if f["grupo"] != "sigue atendiendo"]
            try: self.mira("procesos", "funcionamiento", False, "mientras corría la prueba", "que el programa no llene la máquina de procesos", f"una sola copia del programa llegó a tener {c.mayor} hilos y procesos, y ya no se pudo crear ninguno más")
            except Basta: pass
        negras = 0; vistas = []; elegidas = []
        for f in self.fallas:  # primero una de cada grupo, luego las repetidas
            (vistas if f["grupo"] in [e["grupo"] for e in elegidas] else elegidas).append(f)
        for f in (elegidas + vistas)[:7]:
            r = f.pop("repite", None)
            if r and negras < 2 and not agotado:
                try: x = r()
                except Exception as e: x = f"(no pude repetirlo: {e})"
                if "MUERE" in x and "fuera del archivo" in x and "Cabecera:" not in x: x += "\nCabecera: " + explica_elf(open(self.prog, "rb").read())
                if x: f["caja_negra"] = x; negras += 1
        lista = [{k: v for k, v in f.items() if k != "repite" and v != ""} for f in (elegidas + vistas)[:7]]
        print("\n" + json.dumps(dict(bytes=self.tam, casos=self.n, mal=self.mal, grupos=self.grupos, motivo=self.motivo, segundos=round(time.time() - t, 1), datos=self.datos, reglas=sorted(self.reglas), sin_comprobar=self.sin_comprobar, fallas=lista, agotado=f"{c.juez} hilos del juez y {c.copias} programas prendidos a la vez, el mayor con {c.mayor} hilos y procesos" if agotado else "")))
        sys.stdout.flush(); time.sleep(.3); os._exit(1 if self.mal else 0)

def resume(texto, cabeza=22, cola=26):
    """Quita los avisos de llamadas que sí terminaron y recorta el medio."""
    L = [l for l in texto.splitlines() if "execve(" not in l]; R = []
    for i, l in enumerate(L):
        if l.endswith(" …") and any(m[10:].startswith(l[10:-2]) and " = " in m[len(l) - 3:] for m in L[i + 1:]): continue
        R.append(l[:330])
    return "\n".join(R if len(R) <= cabeza + cola else R[:cabeza] + [f"   ({len(R) - cabeza - cola} líneas más)"] + R[-cola:])

def espera(puerto, p, seg=2):
    t = time.time()
    while time.time() - t < seg:
        if p.poll() is not None: return False
        for l in open("/proc/net/tcp").read().splitlines()[1:] + (open("/proc/net/tcp6").read().splitlines()[1:] if os.path.exists("/proc/net/tcp6") else []):
            c = l.split()
            if c[3] == "0A" and int(c[1].split(":")[1], 16) == puerto: p.atendio = True; return True
        time.sleep(.01)
    return False

class Servidor:
    def __init__(self, j, args, puerto, env, cwd):
        self.j, self.puerto = j, puerto
        try: self.p = subprocess.Popen([j.prog] + [str(a) for a in args], env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT); self.escucha = espera(puerto, self.p); self.error = ""
        except OSError as x:
            if sin_recursos(x): j.censo.cierra(); raise
            self.p = None; self.escucha = False; self.error = f"el sistema no lo pudo ejecutar: {x.strerror}"
    def vivo(self): return self.p is not None and self.p.poll() is None
    def estado(self): return self.error or ("sigue corriendo" if self.vivo() else codigo(self.p.poll()))
    def hijos(self):
        r = []
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    s = open(f"/proc/{d}/stat").read(); c = s[s.rindex(")") + 2:].split()
                    if int(c[1]) == self.p.pid: r.append((int(d), c[0]))
                except OSError: pass
        HIJOS.update(h for h, _ in r); return r
    def ram_kb(self):
        try: return int(re.search(r"^Rss:\s+(\d+)", open(f"/proc/{self.p.pid}/smaps_rollup").read(), re.M)[1])
        except (OSError, TypeError): return None
    def para(self):
        if self.p is None: return b""
        self.p.cierra(); H = self.hijos()
        if self.vivo(): self.p.kill()  # primero él: si ve morir a sus hijos puede salir por su cuenta, y parecería que se murió solo
        for h, _ in H:
            try: os.kill(h, 9)
            except OSError: pass
        try: return self.p.communicate(timeout=2)[0] or b""
        except subprocess.TimeoutExpired: return b""

def pide(puerto, partes, pausa=0.0, t=6, corta=False, maximo=150 << 20):
    """Manda bytes (en uno o varios pedazos) y devuelve todo lo que responde. None = no se pudo conectar."""
    try: s = socket.create_connection(("127.0.0.1", puerto), t)
    except OSError: return None
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); d = bytearray()
    try:
        for i, x in enumerate([partes] if isinstance(partes, (bytes, bytearray)) else partes):
            if i and pausa: time.sleep(pausa)
            s.sendall(x)
        if corta: s.shutdown(socket.SHUT_WR)
    except OSError: pass
    s.settimeout(t)
    try:
        while True:
            b = s.recv(1 << 18)
            if not b: break
            d += b
            if len(d) > maximo: d += b"\n[CORTADA: mando demasiados datos]"; break
    except (TimeoutError, socket.timeout): d += b"\n[SIN CERRAR: la conexion siguio abierta]"
    except OSError: d += b"\n[CORTADA: la conexion se reinicio]" if d else b""
    s.close(); return bytes(d)

def http(r):
    """Separa estado, cabeceras y cuerpo."""
    if r is None: return "sin conexión", {}, b""
    c, _, b = r.partition(b"\r\n\r\n"); L = c.decode("latin1").split("\r\n"); p = L[0].split(" ")
    return (p[1] if len(p) > 1 and p[0].startswith("HTTP/1.") else ("vacía" if not r else "no es HTTP")), {x.split(":", 1)[0].lower(): x.split(":", 1)[1].strip() for x in L[1:] if ":" in x}, b
