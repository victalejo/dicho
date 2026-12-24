#!/usr/bin/env python3
"""El ciclo: tú das un contrato. Una IA escribe el juez, otra escribe los bytes del programa y, si no
están de acuerdo, un árbitro decide leyendo solo el contrato. Todo queda anotado en resultados/."""
import argparse, ast, concurrent.futures as cf, difflib, glob, hashlib, json, os, random, re, shlex, shutil, signal, subprocess, sys, tempfile, threading, time

RAIZ = os.path.dirname(os.path.abspath(__file__))
IMAGEN = "python:3.13-slim"
lee = lambda r: open(r, encoding="utf-8").read()

class Invalido(Exception): pass        # la respuesta de la IA no se puede usar
class JuezRoto(Exception): pass        # el juez falló por un error propio, no del programa
class SinProcesos(JuezRoto): pass      # el juez abrió más hilos y procesos de los que caben en la jaula
class Esfumado(JuezRoto): pass         # el juez buscó un proceso que ya no estaba: pudo ser un hijo del programa que terminó en ese instante
class SinIA(Exception): pass           # la IA no respondió
class Agotado(SinIA): pass              # se acabaron los intentos o el tope de una etapa: con más esfuerzo todavía se puede

# ---------- la jaula: nada recién escrito corre suelto en el servidor ----------
def tipo_de_jaula():
    if shutil.which("docker") and subprocess.run(["docker", "image", "inspect", IMAGEN], capture_output=True).returncode == 0: return "docker"
    if os.geteuid() == 0 and shutil.which("unshare") and shutil.which("setpriv"): return "unshare"
    sys.exit(f"No hay cómo aislar los programas. Corre: docker pull {IMAGEN}")

PROCESOS = 3000   # hilos y procesos que caben en la jaula, contando los del juez y los del programa
AMPLIADOS = set() # contratos cuyo juez necesitó cuatro veces más

def juzga(*a):
    """Prueba un binario. Un examen sin fallas que no alcanzó a terminar no vale: se repite con más tiempo.
    Si el juez se queda sin procesos, lo que dijo del programa tampoco vale: se repite con más espacio.
    Si buscó un proceso que ya no estaba, pudo ser mala suerte: se repite hasta dos veces antes de decir que el error es suyo."""
    holgura = 1; esfumados = 0
    for _ in range(7):
        cabe = PROCESOS * (4 if a[1] in AMPLIADOS else 1)
        try: j = una_prueba(*a, holgura, cabe)
        except ValueError: continue  # el informe llegó cortado: se repite la prueba
        except Esfumado as e:
            esfumados += 1
            if esfumados == 3: raise JuezRoto(f"en tres pruebas seguidas el juez buscó un proceso que ya no estaba. Si era un hijo del programa que terminó bien, el juez tiene que ignorarlo y seguir:\n{e}") from None
            continue
        except SinProcesos as e:
            if cabe > PROCESOS: raise SinProcesos(f"el juez se quedó sin procesos, también con un límite de {cabe}: {e}. No es culpa del programa, así que no se pidió corregirlo") from None
            AMPLIADOS.add(a[1]); continue
        if esfumados: j["datos"] = dict(j.get("datos") or {}, repetida_porque_un_proceso_ya_no_estaba=esfumados)
        if a[4] != "examen" or j["mal"] or "se acabó el tiempo" not in (j.get("motivo") or ""): return j
        if holgura > 1: return dict(j, mal=1, motivo="el examen no alcanzó a terminar ni con cuatro veces más tiempo: el programa responde demasiado lento o el servidor está muy ocupado")
        holgura = 4
    raise JuezRoto("el informe del juez llegó cortado varias veces seguidas")

def una_prueba(jaula, contrato, binario, semilla, modo, limite, holgura=1, cabe=PROCESOS):
    d = tempfile.mkdtemp(prefix="ciclo-"); os.chmod(d, 0o755)
    try:
        shutil.copytree(contrato, d + "/contrato", ignore=shutil.ignore_patterns("contrato.md", "programa.bin", "notas-del-juez.txt", "mapa-del-programa.txt", ".*")); shutil.copytree(RAIZ + "/caja", d + "/caja", ignore=shutil.ignore_patterns("__pycache__", "impostores", "ejemplo")); shutil.copy(binario, d + "/programa"); os.chmod(d + "/programa", 0o755)
        os.mkdir(d + "/tmp"); os.chmod(d + "/tmp", 0o1777); orden = ["python3", "-B", "juez.py", "../programa", str(semilla), modo]; nombre = f"ciclo-{os.getpid()}-{random.randrange(1 << 40):x}"
        if jaula == "docker":
            cmd = ["docker", "run", "--rm", "--name", nombre, "--network", "none", "--read-only", "--tmpfs", "/tmp:rw,size=420m,mode=1777", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", str(cabe),
                   "--memory", "1200m", "--cpus", "2", "--user", "65534:65534", "-e", "CAJA=/x/caja", "-e", "HOME=/tmp", "-e", f"HOLGURA={holgura}", "-e", f"PROCESOS={cabe}", "-v", f"{d}:/x:ro", "-w", "/x/contrato", IMAGEN] + orden
        else:
            dentro = "import socket,fcntl,struct,os,sys\ns=socket.socket()\nr=struct.pack('16sh14x',b'lo',1)\nfcntl.ioctl(s,0x8914,r)\ns.close()\nu=str(20000+int.from_bytes(os.urandom(2),'big')%40000)\nos.execvp('setpriv',['setpriv','--reuid='+u,'--regid='+u,'--clear-groups','--no-new-privs','--inh-caps=-all','--bounding-set=-all','prlimit','--nproc='+os.environ['PROCESOS'],'--fsize=600000000','--as=3000000000','--core=0']+sys.argv[1:])"
            cmd = ["unshare", "--net", "--ipc", "--uts", "--pid", "--fork", "--kill-child", "--mount-proc", "python3", "-c", dentro] + orden
        t = time.time()
        try: r = subprocess.run(cmd, cwd=d + "/contrato", env=dict(os.environ, CAJA=d + "/caja", TMPDIR=d + "/tmp", HOLGURA=str(holgura), PROCESOS=str(cabe)) if jaula != "docker" else None, capture_output=True, text=True, errors="replace", timeout=limite)
        except subprocess.TimeoutExpired:
            if jaula == "docker": subprocess.run(["docker", "kill", nombre], capture_output=True)
            return dict(casos=0, mal=1, grupos={}, reglas=[], bytes=os.path.getsize(binario), motivo=f"la prueba no terminó en {limite} segundos", fallas=[], segundos=limite, colgado=True)
        for l in reversed(r.stdout.split("\n")):
            if l.startswith("{"):
                j = json.loads(l)
                if j.get("agotado"): raise SinProcesos(j["agotado"])
                return j
        todo = r.stderr or r.stdout; cola = todo[-1800:]  # el motivo puede venir mucho antes del final
        if "can't start new thread" in todo or "BlockingIOError: [Errno 11]" in todo and "_fork_exec" in todo: raise SinProcesos("no alcanzó a dar su informe")
        if re.search(r"^ProcessLookupError\b|^\w+Error: .*'/proc/\d+", cola, re.M): raise Esfumado(cola.replace(d, "…"))
        if "Traceback" in cola or "SyntaxError" in cola or "Traceback" in todo and r.returncode == 1: raise JuezRoto(cola.replace(d, "…"))
        return dict(casos=0, mal=1, grupos={}, reglas=[], bytes=os.path.getsize(binario), motivo="el juez murió a mitad de la prueba: el programa mató procesos ajenos o agotó los recursos", fallas=[], segundos=round(time.time() - t, 1))
    finally: shutil.rmtree(d, ignore_errors=True)

def prueba(a, carpeta, f, semilla, modo, di=lambda s: None, anota=lambda **x: None):
    """Pocas fallas pueden ser del servidor y no del programa: antes de creerlas se repite la misma prueba."""
    x = (a.jaula, carpeta, f, semilla, modo, 400 if modo == "practica" else 900); antes = carpeta in AMPLIADOS; j = r = juzga(*x); s = j["segundos"]
    if carpeta in AMPLIADOS and not antes: di(f"el juez se quedó sin procesos: repetí la prueba con un límite de {4 * PROCESOS}, y de aquí en adelante usa ese"); anota(paso="el juez necesitó más procesos", modo=modo)
    if 0 < j["mal"] <= 3:
        for _ in range(2):
            r = juzga(*x); s += r["segundos"]
            if r["mal"]: break
        else: di(f"{fallas_de(j['mal'])} que no se repitió en otras dos pruebas iguales: parece del servidor y no del programa"); anota(paso="falla que no se repitió", modo=modo, fallas=j["fallas"])
    return dict(r, segundos=round(s, 1))

def pasa_todo(a, carpeta, f, di=lambda s: None):
    """Prueba y examen. Devuelve el último informe."""
    for modo in ("practica", "examen"):
        j = prueba(a, carpeta, f, random.randrange(1 << 30), modo, di)
        if j["mal"]: break
    return j

# ---------- lo que entrega quien escribe el programa: bytes, cambios de bytes o una apelación ----------
def a_bytes(t):
    t = re.sub(r"\s+", "", t)
    if re.search(r"[^0-9A-Fa-f]", t): raise Invalido(f"hay algo que no es hexadecimal: {re.search(r'[^0-9A-Fa-f].{0,20}', t)[0]!r}")
    if len(t) % 2: raise Invalido("la cantidad de dígitos hexadecimales es impar: falta o sobra medio byte")
    return bytes.fromhex(t)

def revisa(x):
    """Un script disfrazado de bytes, o un binario que llama a otro programa, sería un lenguaje escondido."""
    if x[:4] != b"\x7fELF": raise Invalido("el archivo no empieza por la cabecera ELF (7F 45 4C 46)")
    if x[4:7] != b"\x02\x01\x01" or x[18:20] != b"\x3e\x00": raise Invalido("la cabecera no es de un ELF de 64 bits para x86-64")
    n = int.from_bytes(x[56:58], "little"); o = int.from_bytes(x[32:40], "little")
    if any(x[o + 56 * i:o + 56 * i + 4] == b"\x03\x00\x00\x00" for i in range(min(n, 64))): raise Invalido("el programa pide un cargador externo: tiene que ser estático")
    if re.search(rb"/bin/|/usr/|python|busybox", x): raise Invalido("el programa se apoya en otro programa del sistema: tiene que hacerlo todo él")
    return x

def lee_respuesta(texto, actual):
    b = re.findall(r"<bytes>(.*?)</bytes>", texto, re.S); c = re.findall(r"<cambio\s+en=\"?(0x[0-9A-Fa-f]+|\d+)\"?\s+quita=\"?(0x[0-9A-Fa-f]+|\d+)\"?\s*>(.*?)</cambio>", texto, re.S)
    if b:
        if len(b) > 1: raise Invalido("llegó más de un bloque <bytes>")
        x = a_bytes(b[0])
        if not x: raise Invalido("el bloque <bytes> llegó vacío")
        return revisa(x), "completo"
    if not c: raise Invalido("no encontré ni <bytes>…</bytes> ni <cambio en=… quita=…>…</cambio>")
    if actual is None: raise Invalido("todavía no hay un archivo que cambiar: manda el programa completo con <bytes>")
    L = sorted([(int(e, 0), int(q, 0), a_bytes(p)) for e, q, p in c]); fin = -1; r = bytearray(actual)
    for e, q, p in L:
        if e + q > len(actual): raise Invalido(f"el cambio en 0x{e:X} se sale del archivo, que mide {len(actual)} bytes")
        if e < fin: raise Invalido(f"dos cambios se pisan en 0x{e:X}")
        fin = max(e + q, e)
    for e, q, p in reversed(L): r[e:e + q] = p
    return revisa(bytes(r)), f"{len(L)} cambio" + "s" * (len(L) != 1)

def lee_apelos(texto, fallas): return [(int(n), m.strip()) for n, m in re.findall(r"<apelo\s+falla=\"?(\d+)\"?\s*>(.*?)</apelo>", texto, re.S) if 0 < int(n) <= len(fallas)]
def saca_mapa(texto): m = re.search(r"<mapa>\s*(.*?)\s*</mapa>", texto, re.S); return m[1][:15000] if m else None
def volcado(b): return "\n".join(f"{i:04X}: {b[i:i + 16].hex(' ').upper()}" for i in range(0, len(b), 16))
def fallas_de(n): return f"{n} falla" + "s" * (n != 1)
def cuenta_falla(f): return [f"  {t}: {f[k]}" for k, t in (("entrada", "caso"), ("esperado", "esperaba"), ("obtenido", "obtuve")) if f.get(k)]

def informe(titulo, j, binario):
    L = [f"{titulo}: NO PASA. {j['casos'] - j['mal']} de {j['casos']} comprobaciones bien. El archivo mide {len(binario)} bytes.", ""]
    if j.get("motivo"): L += [f"Nota: {j['motivo']}.", ""]
    if j["grupos"]: L += ["Resultado por grupo: " + ", ".join(f"{g} {a - m}/{a}" for g, (a, m) in j["grupos"].items()) + ".", ""]
    for i, f in enumerate(j["fallas"], 1):
        L += [f"FALLA {i} (regla {f['regla']}, {f['grupo']})"] + cuenta_falla(f)
        if f.get("caja_negra"): L += ["  Lo que hizo el programa por dentro, repitiendo ese caso:"] + ["    " + x for x in f["caja_negra"].splitlines()]
        L.append("")
    return "\n".join(L) + f"\nEl archivo actual, con la posición de cada fila en hexadecimal:\n\n{volcado(binario)}\n\nCorrige las causas y responde con <cambio> o con <bytes>. Si una falla pide algo que el contrato no dice, apélala con <apelo>."

# ---------- el juez: lo escribe otra IA, que nunca ve el binario ----------
def saca_juez(texto):
    b = re.findall(r"<juez>\s*(.*?)\s*</juez>", texto, re.S)
    if not b: raise Invalido("no encontré <juez>…</juez>")
    return valida_juez(re.sub(r"^```\w*\n|\n```$", "", max(b, key=len)) + "\n")

def cambia_juez(texto, actual):
    """Aplica sobre el juez que ya existe los cambios que mandó la IA."""
    if "<juez>" in texto: return saca_juez(texto)
    L = re.findall(r"<cambio>\s*<antes>[ \t]*\n?(.*?)\n?[ \t]*</antes>\s*<despues>[ \t]*\n?(.*?)\n?[ \t]*</despues>\s*</cambio>", texto, re.S)
    if not L and "<sin-efecto>" not in texto: raise Invalido("no encontré ni <cambio>…</cambio> ni <juez>…</juez>")
    for i, (x, y) in enumerate(L, 1):
        n = actual.count(x) if x.strip() else 0
        if n != 1: raise Invalido(f"el <antes> del cambio {i} aparece {n} veces en el juez y tiene que aparecer una sola, letra por letra. Empieza así: {x[:200]!r}")
        actual = actual.replace(x, y)
    return valida_juez(actual)

def valida_juez(c):
    try: arbol = ast.parse(c)
    except SyntaxError as e: raise Invalido(f"el juez no es Python válido: línea {e.lineno}: {e.msg}: {(e.text or '').strip()[:160]}")
    if not any(isinstance(n, ast.Attribute) and n.attr == "juzga" for n in ast.walk(arbol)): raise Invalido("el juez no llama a Juez(...).juzga(prueba) al final")
    return c

def reglas_de(contrato):
    m = re.search(r"^## Reglas\s*$(.*?)(?=^## |\Z)", contrato, re.S | re.M); return sorted({int(x) for x in re.findall(r"^(\d+)\. ", m[1] if m else "", re.M)})

def revisa_juez(a, carpeta, di=lambda s: None):
    """Lo que se puede exigir a un juez sin tener todavía un programa bueno: que no se caiga y que rechace a los impostores."""
    hace = {"eco": "repite lo que recibe", "corta": "acepta y cierra sin responder", "cuelga": "no hace nada y nunca termina", "muere": "se cae al arrancar", "sale-0": "termina de una con código 0", "sale-1": "termina de una con código 1", "siempre-200": "siempre responde 200 a todo"}
    def uno(x):
        imp, modo = x
        try: j = juzga(a.jaula, carpeta, f"{RAIZ}/caja/impostores/{imp}", random.randrange(1 << 30), modo, 240)
        except JuezRoto as e: return f"Se cayó con un error propio al probar un programa que {hace[imp]} (modo {modo}). Un programa malo nunca debe tumbar al juez:\n{e}"
        if j.get("colgado"): return f"No terminó en 240 segundos con un programa que {hace[imp]} (modo {modo}). Usa tiempos cortos y llama a j.sigue() en los ciclos."
        return None if j["mal"] else f"Aprobó a un impostor (modo {modo}): un programa que {hace[imp]}."
    P = [(i, "practica") for i in sorted(hace)] + [("siempre-200", "examen"), ("sale-1", "examen")]
    with cf.ThreadPoolExecutor(3) as ex: Q = [q for q in ex.map(uno, P) if q]
    di(f"  impostores rechazados: {len(P) - len(Q)} de {len(P)}"); vistos = set(); return [q for q in Q if not (q.split("\n")[-1] in vistos or vistos.add(q.split("\n")[-1]))][:3]

def ejemplo(a):
    d = a.ejemplo or RAIZ + "/caja/ejemplo"; return f"# Un ejemplo\n\nEste es el contrato de otro programa y un buen juez para él. Úsalo para ver cómo se hace, no para copiar sus casos.\n\n<contrato-de-ejemplo>\n{lee(d + '/contrato.md')}\n</contrato-de-ejemplo>\n\n<juez-de-ejemplo>\n{lee(d + '/juez.py')}</juez-de-ejemplo>"

def escribe_juez(a, d, di, anota, pedido=None, papel="juez", base=None, otra=None):
    """Conversa con la IA hasta tener un juez que no se cae y que rechaza a los impostores. Devuelve el código.
    base: el juez que ya existe, si la IA manda solo cambios. otra: una revisión más, que recibe la carpeta y devuelve quejas."""
    ia = abre(a, papel, lee(RAIZ + "/caja/instrucciones-juez.md")); contrato = a.texto
    texto = pedido or f"{ejemplo(a)}\n\n---\n\nAhora escribe el juez de este contrato y responde con <juez>.\n\n{contrato}"
    for v in range(1, a.intentos + 1):
        r, dato = ia.pregunta(texto); open(f"{d}/{papel}-{v}.respuesta.txt", "w").write(r)
        try: codigo = cambia_juez(r, base) if base else saca_juez(r); quejas = []
        except Invalido as e: codigo = None; quejas = [str(e)]
        if base and codigo: base = codigo
        if codigo:
            t = tempfile.mkdtemp(prefix="juez-nuevo-"); shutil.copytree(a.contrato, t + "/c", ignore=shutil.ignore_patterns("juez.py")); open(t + "/c/juez.py", "w").write(codigo)
            try: quejas = revisa_juez(a, t + "/c", di) or (otra(t + "/c") if otra and "<sin-efecto>" not in r else [])
            finally: shutil.rmtree(t, ignore_errors=True)
        anota(paso=papel, version=v, quejas=quejas, bytes=len(codigo or ""), **dato); di(f"{papel}, versión {v}: {'listo, rechaza a todos los impostores' if not quejas else quejas[0].splitlines()[0][:150]} ({dato['segundos']:.0f} s de la IA)")
        if not quejas:
            notas = re.sub(r"<juez>.*?</juez>|<cambio>.*?</cambio>|</?sin-efecto>", "", r, flags=re.S).strip()
            if notas: open(a.contrato + "/notas-del-juez.txt", "a").write(f"{time.strftime('%Y-%m-%d %H:%M')} ({papel})\n{notas}\n\n"); di(f"notas de la IA sobre el contrato y el juez: {a.contrato}/notas-del-juez.txt")
            ia.fin("El juez quedó aceptado."); return codigo
        texto = "Tu juez todavía no sirve:\n\n" + "\n\n".join(f"{i}. {q}" for i, q in enumerate(quejas, 1)) + "\n\n" + ("Corrige las causas y responde con el juez completo en <juez>." if not base else
                 "Tus cambios anteriores quedaron aplicados. Corrige las causas con más <cambio> sobre esa versión." if codigo else "No apliqué ninguno de tus cambios. Mándalos todos otra vez, corregidos.")
    ia.fin("No se logró un juez usable."); raise Agotado("la IA no logró un juez usable")

def refuerza_juez(a, d, di, anota):
    """Otra IA ataca el juez: busca errores que se le escaparían y agrega los casos."""
    di("otra IA ataca el juez para encontrar lo que se le escapa"); antes = lee(a.contrato + "/juez.py")
    try: guarda_juez(a, escribe_juez(a, d, di, anota, f"{lee(RAIZ + '/caja/pedido-refuerzo.md')}\n\n<contrato>\n{a.texto}\n</contrato>\n\n<juez-actual>\n{antes}</juez-actual>", "refuerzo"))
    except (SinIA, JuezRoto) as e: a.estado.flojo = isinstance(e, Agotado); di(f"el refuerzo no salió ({e}): se queda el juez anterior")

def retoca_juez(a, d, di, anota, pedido, papel="juez", otra=None):
    """Pide cambios sobre el juez que ya existe, en vez de que la IA lo repita completo."""
    actual = re.sub(r"\A# Escrito por la IA el .*\n", "", lee(a.contrato + "/juez.py"))
    guarda_juez(a, escribe_juez(a, d, di, anota, f"{pedido}\n\n<contrato>\n{a.texto}\n</contrato>\n\n<juez-actual>\n{actual}</juez-actual>\n\n{lee(RAIZ + '/caja/formato-cambios-juez.md')}", papel, base=actual, otra=otra))

def ajusta_juez(a, d, di, anota, viejo, programa):
    """El contrato cambió: se ajusta el juez que ya existe. Si el programa anterior pasa el juez nuevo, el cambio no se está comprobando."""
    di("el contrato cambió: la IA ajusta el juez que ya existe")
    def otra(carpeta):
        if not programa: return []
        try: j = pasa_todo(a, carpeta, programa, di)
        except SinProcesos as e: return [f"Tu juez abrió demasiados hilos o procesos y no pudo terminar de probar el programa anterior: {e}. Cierra lo de cada caso antes de empezar el siguiente."]
        if j["mal"]: di(f"  el programa anterior ya no pasa: {fallas_de(j['mal'])}, en las reglas {', '.join(sorted({str(f['regla']) for f in j['fallas']}, key=lambda x: (len(x), x)))}"); return []
        return ["El programa anterior, hecho para el contrato viejo, pasa todas las comprobaciones de este juez. Entonces ninguna nota el cambio. Agrega las que falten. Si de verdad el cambio no obliga al programa a cambiar, explícalo en <sin-efecto>motivo</sin-efecto>."]
    retoca_juez(a, d, di, anota, f"{lee(RAIZ + '/caja/pedido-cambio-juez.md')}\n{lo_que_cambio(viejo, a.texto)}", "cambio", otra)

def lo_que_cambio(viejo, nuevo): return "<lo-que-cambió>\nLas líneas con - estaban en el contrato anterior y las que llevan + están en el nuevo.\n\n" + "\n".join(list(difflib.unified_diff(viejo.splitlines(), nuevo.splitlines(), lineterm="", n=1))[2:]) + "\n</lo-que-cambió>"

def huella(a, texto=None): return hashlib.sha256((a.texto if texto is None else texto).encode()).hexdigest()[:12]

def contrato_del_juez(a):
    """El texto del contrato con el que se escribió el juez, si se guardó y coincide con la huella."""
    f = a.contrato + "/.contrato-del-juez.md"; t = lee(f) if os.path.exists(f) else None
    m = re.match(r"# Escrito por la IA el \S+ a partir de contrato\.md \((\w+)\)", lee(a.contrato + "/juez.py")); return t if t is not None and m and huella(a, t) == m[1] else None

def juez_viejo(a):
    """El juez lleva la huella del contrato con el que se escribió: si el contrato cambió después, ya no lo representa."""
    m = re.match(r"# Escrito por la IA el \S+ a partir de contrato\.md \((\w+)\)", lee(a.contrato + "/juez.py")); return bool(m) and m[1] != huella(a)

def guarda_juez(a, codigo):
    marca = f"# Escrito por la IA el {time.strftime('%Y-%m-%d')} a partir de contrato.md ({huella(a)}).\n"
    f = a.contrato + "/juez.py"; open(f + "~", "w").write(marca + re.sub(r"\A# Escrito por la IA el .*\n", "", codigo)); os.replace(f + "~", f); open(a.contrato + "/.contrato-del-juez.md", "w").write(a.texto)

# ---------- el árbitro: decide leyendo solo el contrato y el caso ----------
def arbitra(a, d, n, falla, motivo, di, anota):
    ia = abre(a, "arbitro", lee(RAIZ + "/caja/instrucciones-arbitro.md")); caso = "\n".join(cuenta_falla(falla))
    r, dato = ia.pregunta(f"<contrato>\n{a.texto}\n</contrato>\n\n<caso>\nEl juez dice que prueba la regla {falla['regla']}.\n{caso}\n</caso>\n\n<reclamo>\n{motivo}\n</reclamo>\n\n¿El contrato obliga a lo que esperaba el juez?")
    ia.fin("Gracias."); m = re.search(r"<fallo>\s*(juez|programa)\s*</fallo>", r); mal = bool(m) and m[1] == "juez"; razon = re.sub(r"<fallo>.*?</fallo>", "", r, flags=re.S).strip()[:900]
    open(f"{d}/apelacion-{n}.txt", "w").write(f"Regla {falla['regla']}\n{caso}\n\nReclamo: {motivo}\n\nFallo: {'el juez estaba mal' if mal else 'el programa tiene que corregirse'}\n{razon}\n"); anota(paso="apelación", regla=falla["regla"], caso=falla.get("entrada"), reclamo=motivo, juez_mal=mal, razon=razon, **dato); di(f"apelación sobre la regla {falla['regla']}: {'el juez estaba mal' if mal else 'negada, el programa debe corregirse'}"); return mal, razon

def corrige_juez(a, d, fallos, di, anota):
    lista = "\n\n".join(f"Caso injusto {i}, regla {f['regla']}:\n" + "\n".join(cuenta_falla(f)) + f"\nEl árbitro decidió: {r}" for i, (f, r) in enumerate(fallos, 1))
    retoca_juez(a, d, di, anota, f"Este juez exige cosas que su contrato no dice.\n\n{lista}\n\nCorrige solo esos casos: que comprueben lo que el contrato sí exige, o quítalos. Revisa si otros casos tienen el mismo problema.")

# ---------- quién responde ----------
def entorno():
    """Si el ciclo corre dentro de Claude Code, la IA no hereda nada de esa sesión ni su nivel de esfuerzo."""
    fuera = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_EFFORT", "CLAUDE_CODE_SSE_PORT", "AI_AGENT"}
    e = {k: v for k, v in os.environ.items() if k not in fuera and not (k.startswith("CLAUDE_CODE_") and "SESSION" in k and "TOKEN" not in k)}
    espera = str(6 * 3600 * 1000)  # si el plan llega a su límite de uso, espera hasta seis horas a que se renueve
    return dict(e, CLAUDE_CODE_MAX_OUTPUT_TOKENS="128000", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_RETRY_WATCHDOG="1", CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS=espera, CLAUDE_CODE_RETRY_WATCHDOG_MAX_USAGE_LIMIT_WAIT_MS=espera)

VIVOS = set()
def apaga(*_):
    """Si se detiene el ciclo, se detiene también la IA: nadie sigue gastando."""
    for p in list(VIVOS): p.kill()
    print("ciclo detenido", flush=True); os._exit(130)

def une(a, b):
    """Pega una respuesta que llegó en dos partes. Si la segunda volvió a empezar, vale sola."""
    if not a or re.search(r"<(juez|bytes|contrato)>", b): return b
    b = re.sub(r"^\s*```\w*\n", "", b)
    for n in range(min(len(a), len(b), 4000), 19, -1):
        if a.endswith(b[:n]): return a + b[n:]
    return a + b

class Claude:
    """Claude Code sin ninguna herramienta: no puede compilar, ensamblar ni ejecutar nada. Solo responde."""
    def __init__(self, a, papel, sistema): self.a = a; self.sistema = sistema; self.sesion = None; self.costo = 0.0; self.agotado = False; self.dir = RAIZ + "/.ia"; os.makedirs(self.dir, exist_ok=True)  # carpeta vacía: no ve nada más
    def llama(self, texto, esfuerzo):
        """Una llamada. Devuelve el resultado y lo que alcanzó a escribir, aunque se haya cortado."""
        cmd = ["claude", "-p", "--safe-mode", "--restricted", "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--no-chrome", "--system-prompt", self.sistema, "--model", self.a.modelo, "--effort", esfuerzo, "--output-format", "stream-json", "--verbose", "--max-budget-usd", str(self.a.tope_usd)] + (["--resume", self.sesion] if self.sesion else [])
        ent = tempfile.TemporaryFile(); ent.write(texto.encode()); ent.seek(0); err = tempfile.TemporaryFile(); T = {}; fin = None; ruido = b""; avisado = None
        p = subprocess.Popen(cmd, cwd=self.dir, env=entorno(), stdin=ent, stdout=subprocess.PIPE, stderr=err)
        VIVOS.add(p)
        for l in p.stdout:
            try: x = json.loads(l)
            except ValueError: ruido = (ruido + l)[-600:]; continue
            if not isinstance(x, dict): continue
            if x.get("type") == "result": fin = x
            elif x.get("type") == "assistant" and not x.get("error") and not x.get("parent_tool_use_id"):
                c = (x.get("message") or {}).get("content") or []; c = c if isinstance(c, str) else "".join(b.get("text") or "" for b in c if isinstance(b, dict) and b.get("type") == "text")
                for u in x.get("supersedes") or []: T.pop(u, None)
                if c and not c.startswith("API Error"): T[x.get("uuid") or len(T)] = c
            elif x.get("subtype") == "api_retry" and (x.get("usage_limit") or {}).get("resets_at", avisado) != avisado:
                avisado = x["usage_limit"]["resets_at"]; print(f"  tu plan llegó al límite de uso: espero hasta las {time.strftime('%H:%M', time.localtime(avisado))} y sigo", flush=True)
        p.wait(); VIVOS.discard(p)
        if fin is None: err.seek(0); raise SinIA(f"la IA no respondió: {(err.read().decode(errors='replace').strip() or ruido.decode(errors='replace').strip())[-300:]}")
        return fin, "".join(T.values())
    def pregunta(self, texto):
        tope = f"esta etapa llegó al tope de US${self.a.tope_usd:g}. Para subirlo usa --tope-usd"
        if self.agotado: raise Agotado(tope)
        t = time.time(); junto = parte = ""; esfuerzo = self.a.esfuerzo; dato = dict(segundos=0, costo_usd=0.0, tokens_salida=0, tokens_entrada=0, modelo="", partes=0)
        for _ in range(6):
            d, parte = self.llama(texto, esfuerzo); c = d.get("total_cost_usd") or 0; uso = d.get("usage") or {}; gasto = max(c - self.costo, 0) if self.sesion else c
            self.costo = max(c, self.costo); self.sesion = d.get("session_id") or self.sesion; sal = uso.get("output_tokens") or 0; ent = sum(uso.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            dato.update(segundos=round(time.time() - t, 1), costo_usd=round(dato["costo_usd"] + gasto, 4), tokens_salida=dato["tokens_salida"] + sal, tokens_entrada=dato["tokens_entrada"] + ent, modelo=",".join(d.get("modelUsage") or {}), partes=dato["partes"] + 1)
            self.a.gasto["usd"] += gasto; self.a.gasto["sal"] += sal; self.a.gasto["ent"] += ent
            if not (d.get("is_error") and "output token maximum" in str(d.get("result"))): break
            if parte.strip():  # se cortó escribiendo: que siga desde la última línea
                junto = une(junto, parte); i = junto.rfind("\n") + 1; corta = len(junto) - i < 400; ultima = junto[i:] if corta else ""; junto = junto[:i] if corta else junto
                texto = ("Tu respuesta llegó al máximo de tokens y se cortó. Continúala hasta el final, sin repetir lo anterior, sin abrir otra vez la etiqueta y sin agregar comentarios ni ```. Lo último que llegó fue:\n\n" + (junto + ultima)[-700:]
                         + ("\n\nEsa última línea quedó incompleta: escríbela otra vez desde su comienzo, con la misma sangría, y sigue." if ultima else "\n\nSigue en la línea que viene." if corta else "\n\nSigue en el carácter que viene."))
            else: esfuerzo = {"max": "high", "xhigh": "high", "high": "medium"}.get(esfuerzo, "low"); texto = "Llegaste al máximo de tokens mientras pensabas y la respuesta no alcanzó a salir. Vuelve a hacer lo último que te pedí, pero piensa menos: decide rápido y escribe la respuesta completa."
        if d.get("subtype") == "error_max_budget_usd":  # si la respuesta alcanzó a llegar completa, vale; lo que no hay es otra pregunta
            if not re.search(r"</(juez|bytes|cambio|apelo|fallo|sin-efecto|resumen|pregunta|no-se-puede|duda)>|<igual/>|<bien/>", parte): raise Agotado(tope)
            self.agotado = True; return une(junto, parte), dato
        if d.get("is_error") and not d.get("result"): d["result"] = "; ".join(map(str, d.get("errors") or [])) or d.get("subtype")
        if d.get("is_error"): raise SinIA(f"la IA falló: {str(d.get('result'))[:300]}" + (". Inicia sesión con: claude auth login" if "authenticat" in str(d.get("result")).lower() or "/login" in str(d.get("result")) else ""))
        return une(junto, parte or d.get("result") or ""), dato
    def fin(self, texto): pass

class Mesa:
    """Quien responde es un agente aparte: las preguntas y respuestas pasan por una carpeta."""
    cuenta = {}
    def __init__(self, a, papel, sistema):
        n = Mesa.cuenta[papel] = Mesa.cuenta.get(papel, 0) + 1; self.d = f"{a.mesa}/{papel}" + (f"-{n}" if n > 1 else ""); self.sistema = sistema; self.n = 0; os.makedirs(self.d, exist_ok=True); shutil.copy(RAIZ + "/caja/entrega.sh", self.d + "/entrega"); os.chmod(self.d + "/entrega", 0o755)
    def pone(self, texto): f = f"{self.d}/.pregunta"; open(f + "~", "w").write(texto); os.rename(f + "~", f)
    def pregunta(self, texto):
        t = time.time(); self.n += 1; self.pone((self.sistema + "\n\n---\n\n" if self.n == 1 else "") + texto); g = self.d + "/.entregado"
        while not os.path.exists(g):
            time.sleep(.2)
            if time.time() - t > 7200: raise SinIA("nadie respondió en 2 horas")
        r = open(g, errors="replace").read(); os.remove(g); return r, dict(segundos=round(time.time() - t, 1), costo_usd=0, tokens_salida=0, tokens_entrada=0, modelo="agente")
    def fin(self, texto): self.pone("TERMINADO. " + texto)

def abre(a, papel, sistema): return (Mesa if a.ia == "mesa" else Claude)(a, papel, sistema)

# ---------- el ciclo: el juez y el programa se escriben a la vez, porque quien escribe el programa nunca ve el juez ----------
def ruta(p): r = os.path.relpath(p); return p if r.startswith("..") else r

def guarda_programa(a, f, texto=None, mapa=None):
    """El programa aprobado queda junto a su contrato, con la copia del contrato que cumple: así se sabe qué ajustar cuando cambie."""
    g = a.contrato + "/programa.bin"; shutil.copy(f, g + "~"); os.chmod(g + "~", 0o755); os.replace(g + "~", g); open(a.contrato + "/.contrato-del-programa.md", "w").write(a.texto if texto is None else texto)
    if mapa: open(a.contrato + "/mapa-del-programa.txt", "w").write(f"Mapa de programa.bin ({sello(open(g, 'rb').read())}): lo escribió la IA para la IA que lo cambie después.\n\n{mapa}\n")

def sello(b): return hashlib.sha256(b).hexdigest()[:12]

def mapa_de(a, b):
    """Las notas que dejó la IA que escribió estos bytes, si son de estos mismos bytes."""
    f = a.contrato + "/mapa-del-programa.txt"; t = lee(f) if os.path.exists(f) else ""
    return f"\n\nEstas son las notas de quien lo escribió. Si algo no coincide con los bytes, mandan los bytes.\n\n<mapa>\n{t.split(chr(10), 2)[2].strip()}\n</mapa>" if t.startswith(f"Mapa de programa.bin ({sello(b)})") else ""

def programa_actual(a, viejo):
    """El programa que ya existe para este contrato y el contrato que cumple ("?" si no se sabe). Si lo dejó una versión anterior del ciclo, está en los resultados: se adopta si pasa su juez."""
    g = a.contrato + "/programa.bin"; m = a.contrato + "/.contrato-del-programa.md"
    if os.path.exists(g): return g, lee(m) if os.path.exists(m) else "?"
    L = sorted(glob.glob(f"{glob.escape(a.salida)}/{glob.escape(os.path.basename(a.contrato))}-[0-9]*/programa.bin"), key=os.path.getmtime)
    if not L or not viejo: return None, None
    print(f"Punto de partida: {ruta(L[-1])}, el último programa aprobado. Lo pruebo con su juez antes de seguir.", flush=True); j = pasa_todo(a, a.contrato, L[-1], print)
    if j["mal"]: print(f"Ese programa no pasa el juez que hay ahora: {fallas_de(j['mal'])} de {j['casos']}.", flush=True); return L[-1], "?"
    guarda_programa(a, L[-1], viejo); return g, viejo

class Estado:
    """En qué va el juez. hay: ya se puede usar. fin: ya nadie lo va a cambiar, porque terminó el refuerzo."""
    def __init__(self): self.hay = threading.Event(); self.fin = threading.Event(); self.error = None; self.agotado = self.flojo = False; self.candado = threading.Lock()

def etapa_juez(a, falta, hay, viejo=None, programa=None):
    nombre = os.path.basename(a.contrato); d = f"{a.salida}/{nombre}-juez-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"; os.makedirs(d); bit = open(d + "/bitacora.jsonl", "w"); t = time.time()
    di = lambda s: print(f"[{nombre}] {s}", flush=True); anota = lambda **x: (bit.write(json.dumps(dict(hora=time.strftime("%Y-%m-%d %H:%M:%S"), **x), ensure_ascii=False) + "\n"), bit.flush())
    try:
        if hay: shutil.copy(a.contrato + "/juez.py", d + "/juez-anterior.py")
        if falta and viejo: ajusta_juez(a, d, di, anota, viejo, programa)
        elif falta: guarda_juez(a, escribe_juez(a, d, di, anota))
        reforzar = a.reforzar or not (a.sin_refuerzo or viejo)  # un cambio lleva una sola pasada: el resto del juez ya estaba reforzado
        if not reforzar: a.estado.fin.set()
        a.estado.hay.set()
        if reforzar: refuerza_juez(a, d, di, anota)
        shutil.copy(a.contrato + "/juez.py", d); di(f"juez listo en {(time.time() - t) / 60:.1f} min" + (f", US${a.gasto['usd']:.2f} a precio de API" if a.gasto["usd"] else ""))
    except BaseException as e:
        a.estado.error = str(e) or repr(e); a.estado.agotado = isinstance(e, Agotado); di(f"el juez no salió: {a.estado.error}")
        if not isinstance(e, (SinIA, JuezRoto)): raise
    finally: a.estado.hay.set(); a.estado.fin.set()

def corrida(a, k):
    nombre = os.path.basename(a.contrato); d = f"{a.salida}/{nombre}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{k}"; os.makedirs(d); contrato = a.texto; a = argparse.Namespace(**vars(a)); a.gasto = dict(usd=0.0, sal=0, ent=0)
    bit = open(d + "/bitacora.jsonl", "w"); anota = lambda **x: (bit.write(json.dumps(dict(hora=time.strftime("%Y-%m-%d %H:%M:%S"), **x), ensure_ascii=False) + "\n"), bit.flush())
    di = lambda s: print(f"[{nombre} {k}] {s}", flush=True); az = random.Random(a.semilla * 1000 + k if a.semilla else None); actual = None; v = apelos = 0; T = dict(ia=0.0, juez=0.0); fallas = []; ampliado = agotado = False; fin = "se acabaron los intentos"; t0 = time.time(); f = mapa = None
    def espera(cual, aviso):
        if not cual.is_set(): di(aviso); cual.wait()
        if a.estado.error: raise (Agotado if a.estado.agotado else JuezRoto)("no hay juez con qué probarlo")
    def examina(f, modo): j = prueba(a, a.contrato, f, az.randrange(1 << 30), modo, di, anota); T["juez"] += j["segundos"]; return j
    try:
        ia = abre(a, "programa", lee(RAIZ + "/caja/instrucciones.md"))
        if a.desde and a.cambia:
            actual = open(a.desde, "rb").read(); f = d + "/v0.bin"; shutil.copy(a.desde, f); di(f"el contrato cambió: la IA ajusta el programa que ya existe, de {len(actual)} bytes")
            texto = f"{lee(RAIZ + '/caja/pedido-cambio-programa.md')}\n\n" + (lo_que_cambio(a.cambia, contrato) + "\n\n" if a.cambia != "?" else "") + f"<contrato-nuevo>\n{contrato}\n</contrato-nuevo>{mapa_de(a, actual)}\n\nEl archivo actual mide {len(actual)} bytes. Va con la posición de cada fila en hexadecimal:\n\n{volcado(actual)}"
        elif a.desde:
            espera(a.estado.fin, "espera al juez para ver qué falla"); actual = open(a.desde, "rb").read(); modo = "prueba"; j = examina(a.desde, "practica")
            if not j["mal"]: modo = "examen"; j = examina(a.desde, "examen")
            fallas = j["fallas"]; anota(paso="punto de partida", etapa=modo, bytes=len(actual), sha256=hashlib.sha256(actual).hexdigest(), casos=j["casos"], mal=j["mal"], grupos=j["grupos"]); di(f"punto de partida: {len(actual)} bytes, {modo}: {fallas_de(j['mal'])} de {j['casos']}")
            if not j["mal"]:
                if a.veces == 1: guarda_programa(a, a.desde)
                di("ya pasa: no hay nada que cambiar"); return dict(contrato=nombre, corrida=k, pasa=True, intentos=0, bytes=len(actual), carpeta=d, primera=True, minutos=0, costo_usd=0, tokens_salida=0)
            texto = f"Este programa ya existe, pero no cumple todo su contrato. Lo escribió otra persona y no hay código fuente: solo los bytes.\n\n{contrato}{mapa_de(a, actual)}\n\n---\n\n" + informe("Punto de partida", j, actual); f = d + "/v0.bin"; shutil.copy(a.desde, f)
        else: texto = f"Escribe el programa que cumple este contrato y responde con <bytes>.\n\n{contrato}"; f = None
        while v < a.intentos:
            v += 1; r, dato = ia.pregunta(texto); T["ia"] += dato["segundos"]; open(f"{d}/v{v}.respuesta.txt", "w").write(r); notas = []; como = "sin cambios"
            pide_apelar = lee_apelos(r, fallas)[:max(0, 6 - apelos)] if actual else []; injustos = []
            for n, m in pide_apelar:
                apelos += 1; mal, razon = arbitra(a, d, apelos, fallas[n - 1], m, di, anota); notas.append(f"Falla {n}: el árbitro {'te dio la razón y el juez se corrigió' if mal else 'negó tu apelación'}. {razon}")
                if mal: injustos.append((fallas[n - 1], razon))
            if injustos:
                espera(a.estado.fin, "el juez estaba mal en algo; espera a que termine el refuerzo para corregirlo")
                with a.estado.candado: corrige_juez(a, d, injustos, di, anota)
            if "<igual/>" in r and f and not pide_apelar: espera(a.estado.hay, "la IA dice que el programa no tiene que cambiar; espera al juez")
            elif "<bytes>" in r or "<cambio" in r or not pide_apelar:
                try: actual, como = lee_respuesta(r, actual)
                except Invalido as e: anota(paso="intento", version=v, valido=False, error=str(e), **dato); di(f"versión {v}: respuesta inválida, {e}"); texto = "\n".join(notas + [f"Versión {v}: no la pude leer. {e}. Responde de nuevo con <bytes>" + (" o <cambio>." if actual else ".")]); continue
                mapa = saca_mapa(r); f = f"{d}/v{v}.bin"; open(f, "wb").write(actual); os.chmod(f, 0o755)
                espera(a.estado.hay, f"versión {v}: {len(actual)} bytes, escrita en {dato['segundos'] / 60:.1f} min; espera al juez")
            elif not injustos: anota(paso="intento", version=v, valido=True, entrega="solo apelaciones, todas negadas", **dato); texto = "\n\n".join(notas) + "\n\nCorrige el programa y responde con <cambio> o con <bytes>."; continue
            while True:
                definitivo = a.estado.fin.is_set(); modo = "practica"; j = examina(f, modo)
                if not j["mal"]: modo = "examen"; j = examina(f, modo)
                if not j["mal"] and not definitivo:
                    shutil.copy(f, d + "/programa-provisional.bin"); di(f"versión {v}: {len(actual)} bytes, ya pasa las {j['casos']} comprobaciones del juez sin refuerzo; quedó en {ruta(d)}/programa-provisional.bin")
                    anota(paso="pasa sin refuerzo", version=v, bytes=len(actual), casos=j["casos"], **dato); espera(a.estado.fin, "espera el refuerzo para el examen final"); continue
                falta = [x for x in reglas_de(contrato) if x not in {int(y) for z in j["reglas"] for y in re.findall(r"(\d+)(?:\.\d+)?", z)} and str(x) not in j.get("sin_comprobar", {})] if not j["mal"] else []
                if not falta or ampliado or a.sin_ampliar: break
                ampliado = True; di(f"el juez no comprobó las reglas {falta}: se le pide ampliarlo")
                with a.estado.candado: retoca_juez(a, d, di, anota, f"Un programa pasó todas las comprobaciones de este juez, pero ninguna tocó las reglas {', '.join(map(str, falta))} del contrato. Agrega casos para esas reglas o, si de verdad no se pueden comprobar desde afuera, decláralo con j.no_compruebo(regla, motivo).")
            fallas = j["fallas"]; anota(paso="intento", version=v, valido=True, entrega=como, bytes=len(actual), sha256=hashlib.sha256(actual).hexdigest(), etapa=modo, casos=j["casos"], mal=j["mal"], grupos=j["grupos"], reglas=j["reglas"], datos=j.get("datos"), motivo=j.get("motivo"), **dato)
            di(f"versión {v}: {len(actual)} bytes, {como}, {'examen' if modo == 'examen' else 'prueba'}: {'PASA' if not j['mal'] else fallas_de(j['mal'])} de {j['casos']} ({dato['segundos']:.0f} s de la IA" + (f", US${dato['costo_usd']:.2f})" if dato["costo_usd"] else ")"))
            if not j["mal"]:
                shutil.copy(f, d + "/programa.bin"); fin = "pasa"
                if a.veces == 1: guarda_programa(a, f, mapa=mapa); di(f"el programa quedó en {ruta(a.contrato)}/programa.bin")
                break
            texto = "\n\n".join(notas + [informe(f"Versión {v}, {'examen final' if modo == 'examen' else 'prueba'}", j, actual)]); open(f"{d}/v{v}.informe.txt", "w").write(texto)
            if a.gasto["usd"] >= a.tope_usd: fin = f"llegó al tope de US${a.tope_usd:g}"; agotado = True; break
        else: agotado = True
    except (SinIA, JuezRoto) as e: fin = str(e); agotado = isinstance(e, Agotado); anota(paso="error", error=fin); di(fin)
    pasa = fin == "pasa"; R = dict(contrato=nombre, corrida=k, pasa=pasa, final=fin, intentos=v, primera=pasa and v == 1, apelaciones=apelos, bytes=len(actual) if actual else 0, minutos=round((time.time() - t0) / 60, 1), minutos_ia=round(T["ia"] / 60, 1), segundos_juez=round(T["juez"], 1), costo_usd=round(a.gasto["usd"], 3), tokens_salida=a.gasto["sal"], tokens_entrada=a.gasto["ent"], carpeta=d, sube=agotado and a.esfuerzo != "max" and a.veces == 1, ultima=f if v and f and os.path.basename(f) != "v0.bin" else None)
    if not pasa and not R["sube"] and f and os.path.basename(f).startswith("v"): di(f"la última versión no se pierde. Para seguir desde ahí: python3 ciclo.py {ruta(a.contrato)} --desde {ruta(f)}")
    anota(paso="final", **R); ia.fin(f"El programa pasó la prueba y el examen final: {len(actual)} bytes en {v} intentos." if pasa else f"No se logró: {fin}."); di(f"{'LISTO' if pasa else 'NO SE LOGRÓ'}: {fin}, {v} intentos, {R['minutos']} min"); return R

# ---------- cuando no alcanza: seguir con más esfuerzo lo decide la persona ----------
TOPE_MAX = 15  # con max, solo el refuerzo de un juez llegó a costar US$12

def comando(a, *extra, sube=True):
    L = ["python3", "ciclo.py", ruta(a.contrato), *extra] + (["--modelo", a.modelo] if a.modelo != MODELO else []) + (["--esfuerzo", "max", "--tope-usd", f"{max(TOPE_MAX, a.tope_usd):g}"] if sube else [])
    return " ".join(map(shlex.quote, L))

def ofrece_max(a, r=None):
    """El ciclo nunca pasa solo a max: gasta varias veces más. Dice qué faltó y con qué comando seguir."""
    e = a.estado; ultima = r and r.get("ultima"); juez = (["--rehacer-juez"] if a.rehacer_juez else []) + (["--sin-refuerzo"] if a.sin_refuerzo else []) if e.error else []; sigue = None
    if a.esfuerzo == "max": return
    if e.error and e.agotado and (a.solo_juez or ultima):  # lo que faltó fue el juez: el programa que ya se escribió se prueba después, sin volver a pagarlo
        para = "hacer el juez con max" + (" y probar después con él el programa que ya está escrito" if ultima else ""); sigue = comando(a, "--solo-juez", *juez) + (" && " + comando(a, "--desde", ruta(ultima), sube=False) if ultima else "")
    elif r and r.get("sube"):
        desde = ultima or a.dada; para = "seguir con max desde la última versión" if ultima else "intentarlo con max"
        sigue = comando(a, *(["--desde", ruta(desde)] if desde else (["--desde-cero"] if a.desde_cero else []) + (["--mismo-juez"] if a.mismo_juez else [])), *juez)
    if sigue: print(f"\nCon esfuerzo {a.esfuerzo} no alcanzó. No pasé a max por mi cuenta, porque gasta más y eso lo decides tú: en las mediciones, max costó de 5 a 8 veces lo que costó high.\nPara {para}:\n  {sigue}", flush=True)
    if e.flojo: print(f"\nEl refuerzo del juez no alcanzó a salir con esfuerzo {a.esfuerzo}, así que el programa se probó con el juez sin reforzar.\nPara reforzarlo con max:\n  {comando(a, '--reforzar')}", flush=True)

# ---------- medir al juez: dañar un programa bueno y ver si lo nota ----------
def danados(binario, n, semilla=7):
    b = open(binario, "rb").read(); az = random.Random(semilla); S = []
    for _ in range(n): p = az.randrange(0x78, len(b)); S.append((p, az.choice([x for x in range(256) if x != b[p]])))
    return b, S

def mide_juez(a, binario, n, par=4):
    """De cada copia dañada dice si el juez la notó (True), si no (False), o el error con el que se cayó el juez (texto)."""
    b, S = danados(binario, n); T = tempfile.mkdtemp()
    def uno(i):
        p, v = S[i]; f = f"{T}/{i}"; m = bytearray(b); m[p] = v; open(f, "wb").write(m)
        try: return bool(juzga(a.jaula, a.contrato, f, 1000 + i, "practica", 400)["mal"])
        except JuezRoto as e: return re.sub(r"/proc/\d+", "/proc/…", next((l.strip() for l in reversed(str(e).splitlines()) if l.strip()), "sin explicación"))  # con una copia no se pierde toda la medición
        finally: os.remove(f)
    with cf.ThreadPoolExecutor(par) as ex: R = list(ex.map(uno, range(n)))
    shutil.rmtree(T); return R, S, b

def cuenta_medida(R, S, b):
    byte = lambda i: f"0x{S[i][0]:X} ({b[S[i][0]]:02X}→{S[i][1]:02X})"; orden = sorted(range(len(R)), key=lambda i: S[i]); no = [i for i in orden if R[i] is False]; cayo = {}
    for i in orden:
        if isinstance(R[i], str): cayo.setdefault(R[i], []).append(i)
    n = sum(map(len, cayo.values())); L = [f"De {len(R)} versiones con un byte cambiado:", f"  el juez lo notó: {sum(r is True for r in R)}", f"  no lo notó: {len(no)}", f"  el juez se cayó: {n}"]
    if no: L.append("No notó los cambios en: " + ", ".join(map(byte, no)))
    if cayo: L += ["El juez se cayó por un error propio con estos cambios, así que de ellos no se sabe si los nota:"] + [f"  {e[:300]}\n    en {', '.join(map(byte, I))}" for e, I in cayo.items()]
    return "\n".join(L)

MODELO = "claude-opus-5-6"

def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("contrato", help="carpeta con contrato.md; si no trae juez.py, lo escribe la IA"); p.add_argument("--solo-juez", action="store_true", help="escribe el juez y para"); p.add_argument("--rehacer-juez", action="store_true", help="escribe el juez otra vez, aunque ya exista"); p.add_argument("--mismo-juez", action="store_true", help="conserva el juez aunque el contrato haya cambiado"); p.add_argument("--sin-refuerzo", action="store_true", help="no pide la segunda pasada al juez"); p.add_argument("--reforzar", action="store_true", help="le da otra pasada al juez que ya existe"); p.add_argument("--desde", help="repara este binario en vez de empezar de cero"); p.add_argument("--desde-cero", action="store_true", help="escribe el programa de cero, aunque ya haya uno aprobado"); p.add_argument("--intentos", type=int, default=10)
    p.add_argument("--veces", type=int, default=1, help="cuántas veces repetirlo desde cero, para medir"); p.add_argument("--a-la-vez", type=int, default=3); p.add_argument("--modelo", default=MODELO); p.add_argument("--esfuerzo", default="high", choices=["low", "medium", "high", "xhigh", "max"], help="cuánto piensa la IA: high por defecto; max gasta varias veces más y es para cuando high no alcanza"); p.add_argument("--tope-usd", type=float, default=8, help="tope por etapa, a precio de API: 8 por defecto")
    p.add_argument("--ia", default="claude", choices=["claude", "mesa"]); p.add_argument("--mesa"); p.add_argument("--semilla", type=int, default=0); p.add_argument("--salida", default=RAIZ + "/resultados"); p.add_argument("--ejemplo", help="carpeta con el juez que se le muestra de ejemplo a la IA"); p.add_argument("--sin-ampliar", action="store_true"); p.add_argument("--solo-juzgar", metavar="BINARIO", help="no llama a la IA: solo prueba este binario"); p.add_argument("--medir-juez", type=int, metavar="N", help="daña N veces el binario de --solo-juzgar y cuenta cuántas nota el juez, cuántas no y con cuáles se cae")
    a = p.parse_args(); a.contrato = os.path.abspath(a.contrato); a.dada = a.desde; a.jaula = tipo_de_jaula(); a.gasto = dict(usd=0.0, sal=0, ent=0)
    if not os.path.exists(a.contrato + "/contrato.md"): sys.exit(f"No encontré {a.contrato}/contrato.md")
    a.texto = lee(a.contrato + "/contrato.md")
    if a.solo_juzgar and not os.path.exists(a.contrato + "/juez.py"): sys.exit("Este contrato todavía no tiene juez. Primero corre: python3 ciclo.py " + a.contrato + " --solo-juez")
    if a.solo_juzgar and a.medir_juez: print(cuenta_medida(*mide_juez(a, a.solo_juzgar, a.medir_juez))); return
    if a.solo_juzgar:
        mal = 0
        if juez_viejo(a): print("Ojo: el contrato cambió después de que se escribió este juez.")
        for modo in ("practica", "examen"):
            j = juzga(a.jaula, a.contrato, a.solo_juzgar, a.semilla or random.randrange(1 << 30), modo, 900); mal += j["mal"]; print(f"{'prueba' if modo == 'practica' else 'examen'}: {j['casos'] - j['mal']} de {j['casos']} bien, {j['bytes']} bytes, {j['segundos']} s {j.get('datos') or ''} {j.get('motivo', '')}"); [print(f"  regla {f['regla']}, {f['grupo']}: {f.get('entrada', '')} | esperaba {f.get('esperado')} | obtuve {f.get('obtenido')}"[:330]) for f in j["fallas"]]
        sys.exit(1 if mal else 0)
    os.makedirs(a.salida, exist_ok=True)
    hay = os.path.exists(a.contrato + "/juez.py"); cambio = hay and juez_viejo(a); a.cambia = None
    if cambio and a.mismo_juez: guarda_juez(a, lee(a.contrato + "/juez.py")); cambio = False  # tú dices que el cambio no afecta al juez
    viejo = contrato_del_juez(a) if hay else None
    if hay and not cambio and not viejo: viejo = a.texto
    if cambio and not viejo and not a.rehacer_juez: sys.exit("El contrato cambió, pero no está la copia del contrato con el que se escribió el juez, así que no lo puedo ajustar. Para escribirlo otra vez completo usa --rehacer-juez. Para conservarlo, --mismo-juez.")
    aprobado, cumple = programa_actual(a, viejo) if a.veces == 1 else (None, None); control = aprobado if cambio and cumple == viejo else None
    if not (a.desde or a.desde_cero or a.solo_juez or not aprobado):  # si ya hay un programa, se ajusta en vez de empezar de cero
        if hay and cumple == a.texto and not (cambio or a.rehacer_juez or a.reforzar): print(f"Este contrato ya tiene su programa aprobado: {ruta(aprobado)}, {os.path.getsize(aprobado)} bytes. Cambia el contrato para ajustarlo, o usa --desde-cero para hacer el programa otra vez."); return
        a.desde = aprobado; a.cambia = None if a.mismo_juez or cumple == a.texto else cumple if cumple != "?" else viejo if cambio else None
    elif a.desde and cambio: a.cambia = viejo or "?"
    falta = a.rehacer_juez or not hay or cambio; ajuste = viejo if cambio and not a.rehacer_juez else None
    signal.signal(signal.SIGTERM, apaga); signal.signal(signal.SIGINT, apaga); a.estado = Estado(); h = None
    if falta or a.reforzar:
        if not falta: a.estado.hay.set()
        h = threading.Thread(target=etapa_juez, args=(a, falta, hay, ajuste, control), daemon=True); h.start()
        if a.solo_juez: h.join(); ofrece_max(a); sys.exit(1 if a.estado.error else 0)
    else: a.estado.hay.set(); a.estado.fin.set()
    if a.solo_juez: return
    with cf.ThreadPoolExecutor(a.a_la_vez) as ex: R = list(ex.map(lambda k: corrida(a, k), range(1, a.veces + 1)))
    if lee(a.contrato + "/contrato.md") != a.texto: print("Ojo: cambiaste el contrato mientras el ciclo corría. Esto cumple la versión con la que empezó; corre el ciclo otra vez para ajustarlo.")
    if h: h.join()  # si el programa no se logró, el refuerzo igual termina: el juez sirve para la próxima vez
    if a.veces == 1: ofrece_max(a, R[0])
    if a.veces > 1:
        ok = [r for r in R if r["pasa"]]; print(f"\n{R[0]['contrato']}: {len(ok)} de {len(R)} lo lograron; {sum(r['primera'] for r in R)} al primer intento")
        if ok: m = lambda c: sum(r[c] for r in ok) / len(ok); print(f"promedio de los que lo lograron: {m('intentos'):.1f} intentos, {m('bytes'):.0f} bytes, {m('minutos'):.1f} min, {m('tokens_salida') / 1000:.0f} mil tokens escritos, US${m('costo_usd'):.2f} a precio de API")
    sys.exit(0 if all(r["pasa"] for r in R) else 1)

if __name__ == "__main__":
    try: main()
    except JuezRoto as e: sys.exit(f"No se pudo probar: {e}")
