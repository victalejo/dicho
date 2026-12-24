import os, sys; sys.path.insert(0, os.environ.get("CAJA", "../../caja"))
from juezlib import *
import hashlib, struct
from concurrent.futures import ThreadPoolExecutor

def lee_todo(c, t=8):
    c.settimeout(t); d = bytearray()
    while True:
        b = c.recv(1 << 18)
        if not b: return bytes(d)
        d += b
        if len(d) > 60 << 20: raise OSError(0, "llegaron demasiados datos")

class Destino:
    """Los distintos servidores que quedan al otro lado del puente."""
    def __init__(self, ip, modo, datos=b""):
        self.s = socket.socket(); self.s.setsockopt(1, 2, 1); modo == "resumen lento" and self.s.setsockopt(1, socket.SO_RCVBUF, 8192); self.s.bind((ip, 0)); self.s.listen(256); self.puerto = self.s.getsockname()[1]; self.modo = modo; self.datos = datos; self.recibido = []; self.abiertas = 0; self.fin = []
        threading.Thread(target=self.atiende, daemon=True).start()
    def atiende(self):
        while True:
            try: c, _ = self.s.accept()
            except OSError: return
            threading.Thread(target=self.una, args=(c,), daemon=True).start()
    def una(self, c):
        self.abiertas += 1
        try:
            if self.modo == "eco":
                c.settimeout(20)
                while True:
                    b = c.recv(1 << 17)
                    if not b: break
                    c.sendall(b)
            elif self.modo == "resumen":
                d = lee_todo(c, 20); c.sendall(f"{len(d)} {hashlib.sha256(d).hexdigest()}".encode())
            elif self.modo == "resumen lento":
                time.sleep(.7); d = lee_todo(c, 25); c.sendall(f"{len(d)} {hashlib.sha256(d).hexdigest()}".encode())
            elif self.modo == "habla primero":
                c.sendall(self.datos); c.shutdown(socket.SHUT_WR); self.recibido.append(lee_todo(c, 20))
            elif self.modo == "los dos a la vez":
                h = threading.Thread(target=lambda: (c.sendall(self.datos), c.shutdown(socket.SHUT_WR)), daemon=True); h.start(); self.recibido.append(lee_todo(c, 20)); h.join(20)
            elif self.modo == "corta":
                c.recv(1); c.setsockopt(1, socket.SO_LINGER, struct.pack("ii", 1, 0))
            elif self.modo == "anota":
                t = time.time()
                try: d = lee_todo(c, 6); self.fin.append((time.time(), "cierre"))
                except (TimeoutError, socket.timeout): self.fin.append((time.time(), "seguía abierta"))
                except OSError: self.fin.append((time.time(), "corte"))
        except OSError: pass
        finally: c.close(); self.abiertas -= 1

def conecta(p, t=8): s = socket.create_connection(("127.0.0.1", p), t); s.setsockopt(6, 1, 1); s.settimeout(t); return s

def prueba(j):
    az = j.azar; abiertos = []
    def puente(d, ip="127.0.0.1", puerto=None):
        p = puerto or puerto_libre(); s = j.servidor([p, ip, d.puerto if isinstance(d, Destino) else d], p); abiertos.append(s); s.orden = f"programa {p} {ip} {d.puerto if isinstance(d, Destino) else d}"
        j.mira("arranque", 1, s.escucha, s.orden, f"escuchar en 127.0.0.1:{p}", s.estado() + " y no escucha", lambda: j.caja_negra([p, ip, s.orden.split()[-1]], limite=1))
        return s
    def negra(d, accion, ip="127.0.0.1"):
        p = puerto_libre(); return j.caja_negra([p, ip, d.puerto if isinstance(d, Destino) else d], accion=lambda: accion(p), espera_puerto=p)
    def ida(p, datos, pedazos=1, medio=True):
        try: s = conecta(p)
        except OSError as e: return f"no aceptó la conexión ({e.strerror})"
        try:
            c = sorted(az.sample(range(1, len(datos)), min(pedazos - 1, len(datos) - 1))) if pedazos > 1 and len(datos) > 1 else []
            for a, b in zip([0] + c, c + [len(datos)]): s.sendall(datos[a:b]); pedazos > 1 and time.sleep(.003)
            if medio: s.shutdown(socket.SHUT_WR)
            return lee_todo(s)
        except (TimeoutError, socket.timeout): return "la conexión siguió abierta sin responder"
        except OSError as e: return f"conexión cortada ({e.strerror})"
        finally: s.close()
    def dice(x): return x if isinstance(x, str) else f"{len(x)} bytes: {corto(x[:60])}"
    try:
        # 1 y 2: ida y vuelta, media conexión, distintos tamaños
        res = Destino("127.0.0.1", "resumen"); P = puente(res)
        if not P.escucha: return
        for n in [0, 1, 2, 5, 4095, 4096, 4097, 65535, 65536, 65537] + [az.randint(6, 300000) for _ in range(j.veces(5))] + [az.randint(1 << 20, 5 << 20) for _ in range(j.veces(1))]:
            j.sigue(); m = az.randbytes(n); esp = f"{n} {hashlib.sha256(m).hexdigest()}".encode(); k = az.choice([1, 1, 3]); r = ida(P.puerto, m, k)
            j.mira("ida y cierre de medio lado", "1 y 2", r == esp, f"el cliente manda {n} bytes en {k} envíos y cierra su mitad; el destino responde con el tamaño y la huella de lo que recibió", esp, dice(r), lambda m=m: negra(res, lambda p: ida(p, m[:3000])))
        eco = Destino("127.0.0.1", "eco"); E = puente(eco)
        def charla(p, rondas):
            s = conecta(p)
            try:
                for m in rondas:
                    s.sendall(m); r = b""
                    while len(r) < len(m):
                        b = s.recv(1 << 17)
                        if not b: return "el puente cerró antes de tiempo"
                        r += b
                    if r != m: return f"llegaron cambiados: {corto(r[:50])}"
                s.shutdown(socket.SHUT_WR); return "bien" if s.recv(10) == b"" else "sobraron bytes al final"
            except (TimeoutError, socket.timeout): return "la conexión siguió abierta sin responder"
            except OSError as e: return f"conexión cortada ({e.strerror})"
            finally: s.close()
        for _ in range(j.veces(4)):
            R = [az.randbytes(az.choice([1, 7, 500, 9000])) for _ in range(az.randint(2, 6))]; r = charla(E.puerto, R)
            j.mira("conversación", 1, r == "bien", f"{len(R)} mensajes de {[len(x) for x in R]} bytes contra un destino que repite todo", "cada mensaje vuelve igual y al final se cierra", r, lambda R=R: negra(eco, lambda p: charla(p, R[:2])))
        # el destino habla y cierra primero; el cliente sigue mandando
        for modo, n in [("habla primero", 5000), ("habla primero", az.randint(1, 200000)), ("los dos a la vez", az.randint(1 << 20, 3 << 20))]:
            m1, m2 = az.randbytes(n), az.randbytes(n + 77); d = Destino("127.0.0.1", modo, m1); Q = puente(d)
            def cruce(p, d=d, m1=m1, m2=m2, modo=modo):
                s = conecta(p); out = {}
                try:
                    if modo == "habla primero": out["r"] = lee_todo(s); time.sleep(.05); s.sendall(m2); s.shutdown(socket.SHUT_WR)
                    else:
                        h = threading.Thread(target=lambda: (s.sendall(m2), s.shutdown(socket.SHUT_WR)), daemon=True); h.start(); out["r"] = lee_todo(s); h.join(10)
                    t = time.time()
                    while not d.recibido and time.time() - t < 5: time.sleep(.01)
                    out["d"] = d.recibido[-1] if d.recibido else b""
                    return "bien" if out["r"] == m1 and out["d"] == m2 else f"al cliente le llegaron {len(out['r'])} de {len(m1)} bytes y al destino {len(out['d'])} de {len(m2)}"
                except (TimeoutError, socket.timeout): return "la conexión siguió abierta sin avanzar"
                except OSError as e: return f"conexión cortada ({e.strerror})"
                finally: s.close()
            r = cruce(Q.puerto); j.mira("los dos sentidos", "1 y 2", r == "bien", f"destino que {'manda ' + str(n) + ' bytes y cierra su mitad; luego el cliente manda lo suyo' if modo == 'habla primero' else 'manda ' + str(n) + ' bytes mientras el cliente manda otros tantos'}", "los dos reciben todo", r, lambda d=d, c=cruce: negra(d, c))
        # quien recibe tarda en leer: se llenan los búferes y el puente tiene que esperar sin perder nada
        n = az.randint(9 << 20, 12 << 20); m = az.randbytes(n); d = Destino("127.0.0.1", "resumen lento"); Q = puente(d); r = ida(Q.puerto, m); j.mira("lector lento", "1 y 3", r == f"{n} {hashlib.sha256(m).hexdigest()}".encode(), f"el cliente manda {n} bytes y el destino empieza a leer 0,7 segundos después, con un búfer pequeño", "que lleguen todos", dice(r))
        d = Destino("127.0.0.1", "habla primero", m); Q = puente(d); s = socket.socket(); s.setsockopt(1, socket.SO_RCVBUF, 8192); s.settimeout(15); s.connect(("127.0.0.1", Q.puerto)); time.sleep(.7)
        try: r = lee_todo(s, 25)
        except (OSError, TimeoutError) as e: r = f"conexión cortada o detenida ({e})"
        finally: s.close()
        j.mira("lector lento", "1 y 3", r == m, f"el destino manda {n} bytes y el cliente empieza a leer 0,7 segundos después, con un búfer pequeño", "que lleguen todos", dice(r))
        # IP distinta de 127.0.0.1
        for ip in ["127.1.2.3", f"127.{az.randint(0, 255)}.{az.randint(0, 255)}.{az.randint(1, 254)}"]:
            d = Destino(ip, "resumen"); Q = puente(d, ip); r = ida(Q.puerto, b"hola"); j.mira("direcciones", 1, r == f"4 {hashlib.sha256(b'hola').hexdigest()}".encode(), f"destino en {ip}", "llegar a esa dirección", dice(r), lambda d=d, ip=ip: negra(d, lambda p: ida(p, b"hola"), ip))
        loc = [l.split()[1].split(":")[0] for l in open("/proc/net/tcp").read().splitlines()[1:] if l.split()[3] == "0A" and int(l.split()[1].split(":")[1], 16) == P.puerto]; j.mira("direcciones", 1, loc == ["0100007F"], "dirección donde escucha", "solo 127.0.0.1", loc)
        # 3: muchas a la vez y quietas
        quietas = [conecta(E.puerto) for _ in range(20)]; t = time.time(); r = charla(E.puerto, [b"rapido"]); j.mira("una quieta no frena", 3, r == "bien" and time.time() - t < 1, "20 conexiones quietas y una nueva", "la nueva responde en menos de 1 segundo", f"{r}, {time.time() - t:.1f} s")
        cien = [conecta(E.puerto) for _ in range(80)]; bien = 0
        for i, s in enumerate(cien):
            try: s.sendall(b"%05d" % i); bien += s.recv(5) == b"%05d" % i
            except OSError: pass
        j.mira("100 a la vez", 3, bien == 80, "100 conexiones abiertas a la vez, cada una con su mensaje", "las 80 activas reciben lo suyo", f"{bien} de 80"); [s.close() for s in quietas + cien]
        N = j.veces(150); M = [az.randbytes(az.randint(1, 4000)) for _ in range(N)]
        with ThreadPoolExecutor(40) as ex: R = list(ex.map(lambda m: ida(P.puerto, m) == f"{len(m)} {hashlib.sha256(m).hexdigest()}".encode(), M))
        j.mira("carga", 3, all(R), f"{N} conexiones, 40 a la vez", "todas correctas", f"{sum(R)} de {N}")
        # 4: destino que rechaza
        cerrado = puerto_libre(); Z = puente(cerrado)
        def rechazo(p):
            s = conecta(p, 4)
            try: s.sendall(b"hola"); return "cerrada" if s.recv(10) == b"" else "llegaron datos"
            except (TimeoutError, socket.timeout): return "la conexión siguió abierta"
            except OSError: return "cerrada"
            finally: s.close()
        for i in range(3): r = rechazo(Z.puerto) if Z.vivo() else Z.estado(); j.mira("destino caído", 4, r == "cerrada", f"nadie escucha en el destino, conexión {i + 1}", "cerrar la conexión del cliente y seguir vivo", r, lambda: negra(cerrado, rechazo))
        # 5: cortes
        for _ in range(j.veces(2)):
            a = Destino("127.0.0.1", "anota"); Q = puente(a); s = conecta(Q.puerto); s.sendall(b"x" * az.randint(1, 5000)); time.sleep(.1); s.setsockopt(1, socket.SO_LINGER, struct.pack("ii", 1, 0)); t = time.time(); s.close()
            while not a.fin and time.time() - t < 3: time.sleep(.02)
            j.mira("cortes", 5, bool(a.fin) and a.fin[0][0] - t < 2, "el cliente corta de golpe (RST)", "el destino ve el cierre en menos de 2 segundos", f"{a.fin[0][1]} a los {a.fin[0][0] - t:.1f} s" if a.fin else "a los 3 segundos la conexión con el destino seguía abierta")
            c = Destino("127.0.0.1", "corta"); Q = puente(c); r = rechazo(Q.puerto); j.mira("cortes", 5, r == "cerrada", "el destino corta de golpe (RST)", "cerrar la conexión del cliente", r, lambda c=c: negra(c, rechazo))
        time.sleep(1.2)
        for s in abiertos:
            if s.escucha:
                h = s.hijos() if s.vivo() else []; j.mira("sin restos", 5, s.vivo() and not h, f"{s.orden}, cuando ya no hay clientes", "el programa sigue vivo y sin procesos hijos", s.estado() if not s.vivo() else f"{len(h)} hijos, {sum(z == 'Z' for _, z in h)} zombis")
        est = [l.split() for l in open("/proc/net/tcp").read().splitlines()[1:]]; vivas = [e for e in est if e[3] in ("01", "08") and (int(e[1].split(":")[1], 16) in (P.puerto, E.puerto) or int(e[2].split(":")[1], 16) in (res.puerto, eco.puerto))]
        j.mira("sin restos", 5, not vivas, "conexiones cuando ya no hay clientes", "ninguna abierta", f"{len(vivas)} abiertas")
        ram = P.ram_kb(); j.datos["ram_kb"] = ram; j.mira("RAM", 9, ram is not None and ram < 200, "en reposo, después de la carga", "menos de 200 KB", f"{ram} KB")
        # 6 y 7: arranque
        for a in [[], ["8080"], ["8080", "127.0.0.1"], ["8080", "127.0.0.1", "80", "x"], ["0", "127.0.0.1", "80"], ["65536", "127.0.0.1", "80"], ["abc", "127.0.0.1", "80"], ["80a80", "127.0.0.1", "80"], ["", "127.0.0.1", "80"], ["8080", "127.0.0.1", "0"], ["8080", "127.0.0.1", "70000"], ["8080", "127.0.0.1", "-5"], ["8080", "127.0.0.1", "4294967376"],
                  ["8080", "300.1.1.1", "80"], ["8080", "127.0.1", "80"], ["8080", "127.0.0.1.5", "80"], ["8080", "a.b.c.d", "80"], ["8080", "127..0.1", "80"], ["8080", "", "80"], ["8080", "127.0.0.", "80"], ["8080", "127.0.0.256", "80"], ["8080", "127.0.0.1x", "80"], [str(P.puerto), "127.0.0.1", "80"]]:
            cod, o, e, _ = j.corre(a, limite=1.5); que = "el puerto local ya está ocupado" if a and a[0] == str(P.puerto) else f"argumentos: {a}"
            j.mira("arranques malos", 6, cod == 1, que, "salir con código 1", codigo(cod) if cod is not None else "siguió corriendo", lambda a=a: j.caja_negra(a, limite=1)); j.mira("salida", 8, not o and (not e or cod == -99999), que, "no escribir nada", o + e)
        s = conecta(P.puerto); s.sendall(b"x"); time.sleep(.1); sal = P.para(); s.close(); j.mira("salida", 8, not sal, "durante toda la prueba", "no escribir nada", sal); time.sleep(.1); r = puente(res, puerto=P.puerto); j.mira("reinicio", 7, r.escucha, "se apaga con una conexión reciente y se prende en el mismo puerto", "escuchar otra vez", r.estado())
    finally: [s.para() for s in abiertos]

Juez(4096, 60, 9).juzga(prueba)
