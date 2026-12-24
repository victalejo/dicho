# Escrito por la IA el 2026-12-22 a partir de contrato.md (7b7505c36807).
import os, sys; sys.path.insert(0, os.environ.get("CAJA", "../../caja"))
from juezlib import *
import socket, struct, threading, time
from concurrent.futures import ThreadPoolExecutor

LIM = 6.7        # segundos que se espera al programa antes de matarlo (el contrato le da 6)
TOPE = 6.35      # lo máximo que puede tardar: 6 segundos y un margen por la medida
A_TIEMPO = 4.7   # si la respuesta salió antes de este segundo, tiene que valer
CARRILES = 32    # casos a la vez; casi todo el tiempo están esperando
RST = struct.pack("ii", 1, 0)
FINALES = {"cierra": "cierra la conexión", "corta": "corta la conexión de golpe (RST)", "abierta": "deja la conexión abierta"}


def ver(x, n=170):
    """Vuelve legible un texto o unos bytes, sin caracteres que dañen el informe."""
    if x is None:
        return "nada"
    if isinstance(x, str):
        x = x.encode("utf-8", "backslashreplace")
    t = repr(bytes(x))[2:-1]
    return t if len(t) <= n else f"{t[:n]}... ({len(x)} bytes en total)"


def respuesta(estado, version="1.1", frase="OK", cab=(), cuerpo=b""):
    """Una respuesta HTTP completa."""
    linea = f"HTTP/{version} {estado}" + (f" {frase}" if frase else "")
    return "\r\n".join([linea, *cab, f"Content-Length: {len(cuerpo)}", "", ""]).encode() + cuerpo


def cuenta(guion, final):
    """Dice en palabras lo que la app de mentira le hace al programa."""
    if not guion:
        return "la app recibe el pedido, no contesta nada y " + FINALES[final]
    if len(guion) == 1:
        seg, datos = guion[0]
        cuando = f" a los {seg} segundos" if seg else ""
        return f"la app contesta{cuando} «{ver(datos)}» y {FINALES[final]}"
    partes = ", ".join(f"«{ver(d, 40)}» al segundo {seg:.2f}" for seg, d in guion[:14])
    mas = f" y {len(guion) - 14} pedazos más" if len(guion) > 14 else ""
    return f"la app contesta en {len(guion)} pedazos: {partes}{mas}; después {FINALES[final]}"


def revisa(crudo, ruta):
    """Lo que está mal en el pedido, o un texto vacío si cumple la regla 1."""
    if crudo is None:
        return "el programa no se conectó al puerto"
    llego = f"; llegó «{ver(crudo, 400)}»"
    fin = crudo.find(b"\r\n\r\n")
    if fin < 0:
        return "las cabeceras no terminan con una línea vacía (\\r\\n\\r\\n)" + llego
    primera, *cabeceras = crudo[:fin].split(b"\r\n")
    quiero = b"GET " + ruta + b" HTTP/1.1"
    if primera != quiero:
        n = next((i for i, (a, b) in enumerate(zip(primera, quiero)) if a != b), min(len(primera), len(quiero)))
        a = max(0, n - 12)
        return (f"la primera línea mide {len(primera)} bytes, debía medir {len(quiero)} y es distinta desde el byte {n}: "
                f"llegó «{ver(primera[a:n + 60])}» y debía ser «{ver(quiero[a:n + 60])}»")
    vistas = []
    for linea in cabeceras:
        nombre, dos_puntos, valor = linea.partition(b":")
        if not dos_puntos or not nombre or nombre.strip() != nombre or b"\r" in linea or b"\n" in linea or b"\0" in linea:
            return f"la cabecera «{ver(linea)}» está mal escrita" + llego
        vistas.append((nombre.lower(), valor.strip().lower()))
    hosts = sum(nombre == b"host" for nombre, _ in vistas)
    if hosts != 1:
        return f"la cabecera Host aparece {hosts} veces" + llego
    if (b"connection", b"close") not in vistas:
        return "falta la cabecera Connection: close" + llego
    if len(crudo) > fin + 4:
        return f"mandó {len(crudo) - fin - 4} bytes de más después de la línea vacía; un GET termina ahí" + llego
    return ""


class App:
    """App web de mentira. Cada caso prende la suya, así ninguno estorba a otro.

    guion:  lista de (segundo, bytes); el segundo se cuenta desde que el programa se conecta.
    final:  "cierra" (termina de mandar), "corta" (RST) o "abierta" (no cierra nunca).
    modo:   "normal"; "apurada" cierra apenas se conectan, sin leer; "sorda" escucha y nunca
            recibe; "llena" tiene llena la cola de conexiones y empieza a recibir en el
            segundo `libera` (o nunca); "cerrada" aparta el puerto pero no escucha.
    """
    def __init__(self, guion=(), final="cierra", modo="normal", ip="127.0.0.1", puerto=0, libera=None, sobra=False):
        self.guion, self.final, self.modo, self.libera, self.sobra = list(guion), final, modo, libera, sobra
        self.pedidos, self.hilos, self.otros = [], [], []
        self.conectado = self.ultimo = None
        self.lista, self.fin = True, threading.Event()
        self.s = self.enchufe(ip, puerto)
        self.puerto = self.s.getsockname()[1]
        try:
            if ip != "127.0.0.1":     # aparta el mismo puerto en 127.0.0.1 para que ahí no escuche nadie
                self.otros.append(self.enchufe("127.0.0.1", self.puerto))
            if modo != "cerrada":
                self.s.listen(0 if modo == "llena" else 16)
            if modo == "llena":
                self.lista = self.llena_la_cola()
            self.s.settimeout(0.05)
            if modo in ("normal", "apurada") or libera is not None:
                self.lanza(self.recibe)
        except OSError:
            self.para()
            raise

    @staticmethod
    def enchufe(ip, puerto):
        s = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM)
        try:
            if puerto:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((ip, puerto))
        except OSError:
            s.close()
            raise
        return s

    def lanza(self, f, *a):
        h = threading.Thread(target=f, args=a, daemon=True)
        self.hilos.append(h)
        h.start()

    def llena_la_cola(self):
        """Ocupa la cola hasta que una conexión nueva se quede esperando. Dice si lo logró."""
        for _ in range(12):
            r = socket.socket()
            r.settimeout(0.3)
            try:
                r.connect(("127.0.0.1", self.puerto))
            except TimeoutError:
                r.close()
                return True
            except OSError:
                r.close()
                return False
            self.otros.append(r)
        return False

    def recibe(self):
        propios = {r.getsockname()[1] for r in self.otros}
        if self.libera is not None:
            self.fin.wait(self.libera)
        while not self.fin.is_set():
            try:
                c, quien = self.s.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            if quien[1] in propios:
                self.otros.append(c)
            else:
                self.lanza(self.atiende, c)

    def lee(self, c):
        """El pedido completo y, si hace falta, lo que llegue de más en la décima siguiente."""
        d, tope = bytearray(), time.monotonic() + 1.5
        try:
            while b"\r\n\r\n" not in d and len(d) < 100000:
                c.settimeout(max(0.01, tope - time.monotonic()))
                b = c.recv(65536)
                if not b:
                    break
                d += b
            if self.sobra and b"\r\n\r\n" in d:
                c.settimeout(0.1)
                d += c.recv(65536)
        except OSError:               # también cuando se acaba la espera
            pass
        c.settimeout(20)
        return bytes(d)

    def atiende(self, c):
        t0 = time.monotonic()
        try:
            if self.modo != "apurada":
                if self.conectado is None:
                    self.conectado = t0
                c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.pedidos.append(self.lee(c))
                for seg, datos in self.guion:
                    if self.fin.wait(max(0.0, t0 + seg - time.monotonic())):
                        return
                    c.sendall(datos)
                    self.ultimo = time.monotonic()
            if self.final == "corta":
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, RST)
            elif self.modo != "apurada":
                if self.final == "cierra":
                    c.shutdown(socket.SHUT_WR)
                self.fin.wait(20)
        except OSError:               # el programa ya se fue: es normal
            pass
        finally:
            c.close()

    def para(self):
        self.fin.set()
        i = 0
        while i < len(self.hilos):
            self.hilos[i].join(1)
            i += 1
        for s in [self.s, *self.otros]:
            s.close()


class Caso:
    """Una corrida del programa: contra qué app, con qué argumentos y qué código debe dar."""
    def __init__(self, grupo, regla, espera, que=None, ruta=b"/api/health", args=None, pedido=False, tarda=2, vale=None, mide=None, **app):
        self.grupo, self.regla, self.espera, self.ruta = grupo, regla, espera, ruta
        self.que = que or cuenta(app.get("guion", ()), app.get("final", "cierra"))
        self.args = args or (lambda p: [p, os.fsdecode(ruta)])
        self.pedido, self.tarda, self.vale, self.mide = pedido, tarda, vale, mide
        app.setdefault("sobra", pedido)
        self.app = app

    def orden(self, puerto):
        return [str(a) for a in self.args(puerto)]


def prueba(j):
    az, T0, parar = j.azar, time.monotonic(), threading.Event()
    total = 105 if j.examen else 35
    negras = {"quedan": 3, "grupos": set()}
    sucias, dichas, cuentas = {}, set(), {"sin_correr": 0}
    j.no_compruebo(1, "Solo una parte: el contrato no dice qué pasa con un puerto fuera de 1 a 65535, con una ruta vacía o de más de 3.000 bytes, ni qué valor lleva Host. Esos casos no se prueban; de Host se mira que venga.")

    def reloj():
        return time.monotonic() - T0

    def corre(c, hasta):
        """Prende la app del caso y ejecuta el programa contra ella. None si el caso no se pudo armar."""
        if parar.is_set() or reloj() > hasta:
            return None
        try:
            app = App(**c.app)
        except OSError:               # puerto ocupado o sin permiso, o no hay IPv6
            return None
        try:
            if not app.lista:
                return None
            t = time.monotonic()
            cod, o, e, seg = j.corre(c.orden(app.puerto), limite=LIM)
        finally:
            app.para()
        return cod, o, e, seg, app, t

    def caja(c):
        """La caja negra del caso: solo en la primera falla de cada grupo y si queda tiempo."""
        if negras["quedan"] <= 0 or c.grupo in negras["grupos"] or reloj() + c.tarda > total - 12:
            return None
        try:
            " ".join(c.orden(1)).encode("utf-8")
        except UnicodeEncodeError:    # argumentos que no son texto: el informe no los puede mostrar
            return None
        negras["quedan"] -= 1
        negras["grupos"].add(c.grupo)

        def repite():
            try:
                app = App(**c.app)
            except OSError:
                return "no se pudo repetir: el puerto quedó ocupado"
            try:
                return j.caja_negra(c.orden(app.puerto), limite=c.tarda)
            finally:
                app.para()
        return repite

    def anota(c, r):
        if r is None or (c.vale and not c.vale(r[4], r[5])):
            cuentas["sin_correr"] += 1
            return
        cod, o, e, seg, app, _ = r
        orden = "programa " + " ".join(ver(os.fsencode(a), 90) or "''" for a in c.orden(app.puerto))
        entrada = f"{orden} | {c.que}"
        tarde = cod is None or seg > TOPE
        bien = cod == c.espera and not tarde
        paso = f"no terminó en {LIM} segundos y hubo que matarlo" if cod is None else f"{codigo(cod)}, a los {seg:.2f} segundos"
        j.mira(c.grupo, 5 if tarde else c.regla, bien, entrada, f"salir con código {c.espera} en menos de 6 segundos", paso, None if bien else caja(c))
        if c.pedido:
            falla = revisa(app.pedidos[0] if app.pedidos else None, c.ruta)
            j.mira("pedido", 1, not falla, entrada, f"recibir «GET {ver(c.ruta, 80)} HTTP/1.1» con las cabeceras Host y Connection: close y una línea vacía al final", falla or "llegó bien", caja(c) if falla else None)
        if c.mide and cod is not None:
            j.datos[c.mide] = round(seg, 2)
        if (o or e) and cod != -99999 and c.grupo not in sucias:
            sucias[c.grupo] = (entrada, o, e)

    def tanda(casos, hasta):
        """Corre los casos a la vez. Los anota uno de cada grupo por vuelta, para que el informe muestre fallas variadas."""
        vez, fila = {}, []
        for c in casos:
            vez[c.grupo] = vez.get(c.grupo, 0) + 1
            fila.append((vez[c.grupo], len(fila), c))
        fila = [c for _, _, c in sorted(fila, key=lambda x: x[:2])]
        ex, todo = ThreadPoolExecutor(CARRILES), []
        try:
            for c, f in [(c, ex.submit(corre, c, hasta)) for c in fila]:
                j.sigue()
                r = f.result()
                todo.append(r)
                anota(c, r)
        finally:
            parar.set()
            ex.shutdown(wait=True, cancel_futures=True)
            parar.clear()
        return todo

    def salida(cuales):
        """Regla 7: se mira en todas las corridas y se cuenta una falla por grupo."""
        nuevas = [s for g, s in sucias.items() if g not in dichas][:3]
        dichas.update(sucias)
        for entrada, o, e in nuevas:
            j.mira("salida", 7, False, entrada, "no escribir nada en la salida ni en la salida de errores", f"salida: {ver(o) or 'nada'}; errores: {ver(e) or 'nada'}")
        if not sucias:
            j.mira("salida", 7, True, cuales, "no escribir nada en la salida ni en la salida de errores", "no escribió nada")

    casos = []

    def pon(grupo, regla, espera, que=None, **k):
        casos.append(Caso(grupo, regla, espera, que, **k))

    def buena():
        return str(az.randint(200, 399))

    def mala():
        return f"{az.choice([az.randint(0, 199), az.randint(400, 999)]):03d}"

    R200 = respuesta("200", cuerpo=b"ok")
    base = b"HTTP/1.1 200 OK"

    # ---- Lo básico. Si el programa se cuelga en todo, no hay nada más que mirar.
    pon("lo básico", 2, 0, pedido=True, guion=[(0, R200)])
    pon("lo básico", 3, 1, guion=[(0, respuesta("503", frase="Service Unavailable"))])
    pon("lo básico", 3, 1, "nadie escucha en ese puerto", modo="cerrada")
    pon("lo básico", 6, 1, "sin argumentos", args=lambda p: [], guion=[(0, R200)])
    r = tanda(casos, 10)
    salida("las corridas básicas")
    if all(x is not None and x[0] in (None, -99999) for x in r):
        return
    casos.clear()

    # ---- Reglas 2 y 3: el estado, con los bordes y con números que confunden en la frase y en el cuerpo
    def estado(e, espera):
        trampa = b"HTTP/1.1 500 Error\r\n\r\n" if espera == 0 else b"HTTP/1.1 200 OK\r\n\r\n"
        cuerpo = b"" if e[0] == "1" else az.choice([b"", b"ok", trampa])     # tras un 1xx puede venir otra respuesta: no se prueba
        frase = az.choice(["OK", "", "Not Found", "200 OK", "500 Error", "Todo bien"])
        pon("estados", 3 if espera else 2, espera, guion=[(0, respuesta(e, az.choice(["1.1", "1.1", "1.0"]), frase, cuerpo=cuerpo))])

    for e in ["200", "399", "201", "204", "299", "300", "301", "302", "304", "308"]:
        estado(e, 0)
    for e in ["199", "400", "404", "500", "503", "100", "101", "401", "499", "599", "600", "999", "000", "020", "099"]:
        estado(e, 1)
    for _ in range(j.veces(8, 120)):
        estado(buena(), 0)
        estado(mala(), 1)

    # ---- Regla 3: la respuesta tiene que empezar por HTTP/1.
    cola = b"\r\nContent-Length: 2\r\n\r\nok"
    for p in [b"HTTP/2.0 200 OK", b"HTTP/2 200 OK", b"HTTP/0.9 200 OK", b"http/1.1 200 OK", b"HTTP/1 200 OK", b"HTTP/11 200 OK",
              b" HTTP/1.1 200 OK", b"\r\nHTTP/1.1 200 OK", b"XHTTP/1.1 200 OK", b"HTTP 200 OK", b"HTTPS/1.1 200 OK", b"200 OK",
              b"ICY 200 OK", b"SSH-2.0-OpenSSH_9.6", b"\0\0\0\0\0\0\0\0\0" + b"200 OK"]:
        pon("comienzo", 3, 1, guion=[(0, p + cola)])
    for i in [*range(7), *(az.randrange(7) for _ in range(j.veces(2, 40)))]:
        p = bytearray(b"HTTP/1.")
        p[i] ^= 1 << az.randrange(8)      # un solo bit cambiado
        pon("comienzo", 3, 1, guion=[(0, bytes(p) + b"1 200 OK" + cola)])

    # ---- Regla 3: cierran sin haber completado los tres dígitos
    for e in ["2x0", "20", "20:", "2/0", "3.9", "abc", "2 00", "-20"]:
        pon("tres dígitos", 3, 1, guion=[(0, b"HTTP/1.1 " + e.encode() + b" OK" + cola)])
    for k in range(12):
        pon("cierres", 3, 1, guion=[(0, base[:k])] if k else [])
    for _ in range(j.veces(3, 30)):
        k = az.randrange(12)
        pon("cierres", 3, 1, guion=[(0, base[:k])] if k else [], final="corta")
    for e, espera in [("200", 0), ("399", 0), (buena(), 0), ("404", 1), (mala(), 1)]:      # los tres dígitos completos y nada más
        pon("cierres", 3 if espera else 2, espera, guion=[(0, b"HTTP/1.1 " + e.encode())])
    for i in range(j.veces(4, 20)):
        larga = b"/" + b"a" * (2999 if i % 2 else 9)
        for final in ["cierra", "corta"]:
            pon("cierres", 3, 1, f"la app {FINALES[final]} apenas el programa se conecta, sin leer el pedido", ruta=larga, modo="apurada", final=final)

    # ---- Regla 4: la respuesta en pedazos
    for k in range(1, 15):
        r = respuesta(buena())
        pon("pedazos", 4, 0, guion=[(0, r[:k]), (az.uniform(0.02, 0.05), r[k:])])
    for espera in [0, 1]:
        r = respuesta(mala() if espera else buena())
        pon("pedazos", 4, espera, guion=[(i * 0.006, r[i:i + 1]) for i in range(len(r))])
    for _ in range(j.veces(8, 80)):
        espera = az.choice([0, 0, 1])
        r = respuesta(mala() if espera else buena(), az.choice(["1.0", "1.1"]))
        cortes = sorted(az.sample(range(1, 20), az.randint(2, 8)))
        trozos = [r[a:b] for a, b in zip([0] + cortes, cortes + [len(r)])]
        pon("pedazos", 4, espera, guion=[(i * 0.02, t) for i, t in enumerate(trozos)])
    for e, espera in [("200", 0), ("500", 1)]:
        muchas = [f"X-Relleno-{i}: " + "a" * 1000 for i in range(60)]
        pon("respuestas grandes", 3 if espera else 2, espera, f"la app contesta {e} con 60 KB de cabeceras y cierra", guion=[(0, respuesta(e, cab=muchas))])
        pon("respuestas grandes", 3 if espera else 2, espera, f"la app contesta {e} con un cuerpo de 3 MB y cierra", guion=[(0, respuesta(e, cuerpo=bytes(3 << 20)))])

    # ---- Regla 1: el pedido, la ruta tal como llegó y los puertos
    letras = b"abcXYZ0189-_.~!$&'()*+,;=:@/?%#\"<>[]\\^`{|} " + bytes(range(128, 256))

    def al_azar(n):
        return b"/" + bytes(az.choices(letras, k=n - 1))

    rutas = [b"/", b"/api/health", b"/salud?x=1&y=a%20b&z=", b"/%00/%ff/%zz/%", b"/a b", "/ñandú/estado".encode(), b"/\xff\xfe\x80",
             b"//a//../b/.", b"/%s%n%d%x%p", b"salud", b"/a#b;c=d", b"/\"'\\`$HOME*?[]{}|<>^~", b"/" + b"a" * 2999]
    rutas += [al_azar(n) for n in [2, 3, 127, 255, 256, 1000, 1024, 2047, 2048, 2999, 3000]]
    rutas += [al_azar(az.randint(2, 3000)) for _ in range(j.veces(5, 60))]
    for x in rutas:
        pon("rutas", 1, 0, f"ruta de {len(x)} bytes; la app contesta 200", ruta=x, pedido=True, guion=[(0, R200)])
    for p in [65535, 65534, 1024, 1025, 8080, 9999, 10000, 256, 255, 80, 9, 1] + [az.randint(1026, 32000) for _ in range(j.veces(3, 20))]:
        pon("puertos", 1, 0, f"una app escucha en 127.0.0.1:{p} y contesta 200", puerto=p, pedido=True, guion=[(0, R200)])
    for _ in range(j.veces(2, 8)):
        pon("nadie escucha", 3, 1, "nadie escucha en ese puerto", modo="cerrada")
    for ip in ["127.0.0.2", "::1"]:
        pon("nadie escucha", "1 y 3", 1, f"en 127.0.0.1 nadie escucha en ese puerto; en {ip} hay otra app que contesta 200", ip=ip, guion=[(0, R200)])

    # ---- Regla 6: cantidad de argumentos, con una app sana en ese puerto
    for nombre, f in [("ninguno", lambda p: []), ("solo el puerto", lambda p: [p]), ("solo la ruta", lambda p: ["/"]),
                      ("tres", lambda p: [p, "/", "x"]), ("tres, el último vacío", lambda p: [p, "/", ""]),
                      ("cuatro", lambda p: [p, "/", p, "/"]), ("doce", lambda p: [p, "/"] * 6)]:
        pon("argumentos", 6, 1, f"argumentos: {nombre}; en el puerto {'hay' if nombre != 'ninguno' else 'habría'} una app que contesta 200", args=f, guion=[(0, R200)])

    tanda(casos, 55 if j.examen else 15)
    salida("las corridas rápidas")
    casos.clear()

    # ---- Regla 5: el plazo de 5 segundos. Todos a la vez, cuando ya no hay más carga.
    def lento(grupo, regla, espera, que=None, **k):
        pon(grupo, regla, espera, que, tarda=6.5, **k)

    def llego(app, t):      # si la máquina del juez iba lenta y la respuesta salió tarde, el caso no vale
        return app.ultimo is None or app.ultimo - t < A_TIEMPO

    for _ in range(j.veces(1, 3)):
        for s in [3, round(az.uniform(3.2, 4.0), 2), 4.4]:
            lento("a tiempo", 5, 0, guion=[(s, respuesta(buena()))], vale=llego)
        r, k = respuesta(buena()), az.randint(1, 11)
        lento("a tiempo", "4 y 5", 0, guion=[(2.2, r[:k]), (4.3, r[k:])], vale=llego)
        lento("a tiempo", "4 y 5", 0, guion=[(i * 0.33, r[i:i + 1]) for i in range(13)], final="abierta", vale=llego)

        lento("plazo", 5, 1, final="abierta", mide="segundos_sin_respuesta")
        lento("plazo", 5, 1, "la app escucha pero nunca recibe la conexión ni contesta", modo="sorda")
        lento("plazo", 5, 1, guion=[(5.5, respuesta("200"))])
        lento("plazo", 5, 1, guion=[(i * 0.9, base[i:i + 1]) for i in range(8)], final="abierta")
        lento("plazo", 5, 1, guion=[(0, b"HTTP/1.1 20")], final="abierta")
        lento("plazo", 5, 1, guion=[(3, base[:az.randint(1, 11)])], final="abierta")
        lento("plazo", 5, 1, "la app manda una letra x cada 0,2 segundos, sin parar", guion=[(i * 0.2, b"x") for i in range(38)], final="abierta")

        lento("conexión abierta", "2 y 5", 0, guion=[(0, respuesta(buena()))], final="abierta")
        lento("conexión abierta", "2 y 5", 0, guion=[(0, b"HTTP/1.1 " + buena().encode())], final="abierta")
        lento("conexión abierta", "2 y 5", 0, "la app contesta 200 y sigue mandando cuerpo cada 0,1 segundos, sin terminar",
              guion=[(0, b"HTTP/1.1 200 OK\r\n\r\n")] + [(i * 0.1, b"x" * 100) for i in range(1, 75)], final="abierta")
        lento("conexión abierta", "3 y 5", 1, guion=[(0, respuesta(az.choice(["404", "500", "503"])))], final="abierta")
        lento("conexión abierta", "3 y 5", 1, guion=[(0, b"SSH-2.0-OpenSSH_9.6\r\n")], final="abierta")
        lento("conexión abierta", "3 y 5", 1, guion=[(0, b"HTTP/2.0 200 OK\r\n\r\n")], final="abierta")

        lleno = "la cola de conexiones de la app está llena y conectarse se queda esperando"
        lento("cola llena", 5, 1, lleno, modo="llena")
        lento("cola llena", 5, 1, lleno + " hasta después del segundo 1,4; entonces la app recibe la conexión y no contesta", modo="llena", libera=1.4, final="abierta")
        lento("cola llena", 5, 0, lleno + " hasta después del segundo 1,4; entonces la app contesta 200 de una vez", modo="llena", libera=1.4, guion=[(0, R200)],
              vale=lambda app, t: app.conectado is not None and llego(app, t))
    tanda(casos, 90 if j.examen else 24)
    salida("las corridas lentas")
    j.datos["casos_sin_correr"] = cuentas["sin_correr"]


Juez(4096, 35, 8).juzga(prueba)
