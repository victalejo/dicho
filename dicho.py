#!/usr/bin/env python3
"""Del dicho al hecho: dices tu idea en una frase, respondes dos o tres preguntas y ves en palabras normales
(y en dibujo, si tiene página) qué se va a construir. Solo cuando apruebas arranca el ciclo."""
import argparse, difflib, hashlib, html, http.server, json, os, re, signal, socket, subprocess, sys, time, unicodedata
import ciclo
from ciclo import RAIZ, Invalido, SinIA, abre, lee, reglas_de

CONTRATOS = RAIZ + "/contratos"
MEDIDO_NUEVO = "construir la lista de compras completa costó US$8,69 a precio de API y tardó 27 minutos"
MEDIDO_CAMBIO = "agregarle categorías a la lista de compras costó US$1,40 a precio de API y tardó 6 minutos"
HORAS_DIBUJO = 6

# ---------- lo que se recuerda entre un paso y otro: contratos/NOMBRE/.dicho/ ----------
def carpeta(nombre): return f"{CONTRATOS}/{nombre}"
def cuaderno(nombre): return f"{carpeta(nombre)}/.dicho"
def recuerda(nombre): f = cuaderno(nombre) + "/estado.json"; return json.loads(lee(f)) if os.path.exists(f) else None

def escribe(ruta, texto):
    with open(ruta + "~", "w", encoding="utf-8") as f: f.write(texto)
    os.replace(ruta + "~", ruta)

def guarda(e): os.makedirs(cuaderno(e["nombre"]), exist_ok=True); escribe(cuaderno(e["nombre"]) + "/estado.json", json.dumps(e, ensure_ascii=False, indent=1))
def huella(t): return hashlib.sha256(t.encode()).hexdigest()[:12]
def contrato_en_disco(nombre): f = carpeta(nombre) + "/contrato.md"; return lee(f) if os.path.exists(f) else None

def nombre_limpio(t):
    t = unicodedata.normalize("NFD", t.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40].strip("-")

def nombre_libre(t):
    base = nombre_limpio(t) or "programa"; n = base; i = 2
    while os.path.exists(carpeta(n)): n = f"{base}-{i}"; i += 1
    return n

# ---------- entender lo que responde la IA ----------
def bloque(texto, etiqueta):
    m = re.findall(rf"<{etiqueta}>[ \t]*\n?(.*?)\s*</{etiqueta}>", texto, re.S)
    return m[-1] if m else None

def saca_preguntas(texto): return [re.sub(r"^[ \t]+", "", p, flags=re.M).strip() for p in re.findall(r"<pregunta>(.*?)</pregunta>", texto, re.S)][:3]
def saca_ejemplos(texto): return [(html.unescape(t), dict(re.findall(r'<marca nombre="«?([^"»]+)»?">(.*?)</marca>', c, re.S))) for t, c in re.findall(r'<ejemplo titulo="([^"]*)">(.*?)</ejemplo>', texto, re.S)]

def paginas_de(contrato): return re.findall(r"^```html[ \t]*\n(.*?\n)```[ \t]*$", contrato, re.S | re.M)
def pinta(pagina, valores): return re.sub(r"«([^«»\n]+)»", lambda m: valores.get(m[1], m[0]), pagina)

def dibuja(contrato, ejemplos):
    """La página sale del propio contrato, no de un dibujo aparte: lo que se aprueba es lo que se construye."""
    P = paginas_de(contrato); D = []
    if not P: return D
    for titulo, valores in ejemplos:
        # con varias páginas en el contrato, cada ejemplo dibuja la que más comparte sus marcas
        marcas = lambda p: set(re.findall(r"«([^«»\n]+)»", p))
        D.append((titulo, pinta(max(P, key=lambda p: len(marcas(p) & set(valores)) - len(marcas(p) - set(valores))), valores)))
    return D

def defectos(contrato, resumen, ejemplos):
    """Lo que se puede comprobar sin otra IA."""
    Q = []; R = reglas_de(contrato)
    if not re.match(r"# Contrato: \S", contrato): Q.append("El contrato no empieza por «# Contrato: nombre».")
    if not re.search(r"^## Uso\s*$", contrato, re.M): Q.append("Falta la sección «## Uso».")
    if not R: Q.append("Falta la sección «## Reglas» con una lista numerada.")
    elif R != list(range(1, len(R) + 1)): Q.append(f"Las reglas no van seguidas desde la 1: {R}.")
    m = re.findall(r"[Mm]ide ([\d.]+) bytes o menos", contrato)
    if not m: Q.append("Ninguna regla dice el tamaño con la forma «Mide 8.192 bytes o menos».")
    elif int(m[-1].replace(".", "")) > 16384: Q.append("El tamaño máximo pasa de 16.384 bytes.")
    if not resumen: Q.append("Falta el <resumen>.")
    P = paginas_de(contrato)
    if re.search(r"text/html", contrato) and not P: Q.append("El programa responde text/html, pero la página no está completa en un bloque ```html.")
    if P and not ejemplos: Q.append("Hay página, pero no mandaste ningún <ejemplo> para dibujarla.")
    for p in P:
        if re.search(r"""(?:src|href|action)\s*=\s*["']?(?:https?:)?//|@import|url\(\s*["']?(?:https?:)?//""", p): Q.append("La página pide algo de afuera. Todo tiene que ir adentro.")
        if "viewport" not in p: Q.append("A la página le falta la etiqueta viewport: en el teléfono se vería diminuta.")
        fuera = re.sub(re.escape(p), "", contrato)
        for x in sorted(set(re.findall(r"«([^«»\n]+)»", p))):
            if f"«{x}»" not in fuera: Q.append(f"La marca «{x}» está en la página, pero el contrato no explica qué va ahí.")
    for titulo, d in dibuja(contrato, ejemplos):
        falta = sorted(set(re.findall(r"«([^«»\n]+)»", d)))
        if falta: Q.append(f"Al ejemplo «{titulo}» le falta el valor de: {', '.join(falta)}.")
    return Q

# ---------- las dos IA de esta parte: quien escribe el contrato y quien lo lee con ojos nuevos ----------
def modelos():
    f = lambda n: f"<contrato-de-ejemplo>\n{lee(f'{CONTRATOS}/{n}/contrato.md')}\n</contrato-de-ejemplo>"
    return "Estos dos contratos ya se construyeron y funcionan. Úsalos para ver la forma y el nivel de detalle, no para copiar sus reglas.\n\n" + f("estatico") + "\n\n" + f("monitor")

def lo_dicho(e):
    L = [f"<idea>\n{e['idea']}\n</idea>"]
    if e.get("actual"): L.append(f"<contrato-actual>\n{e['actual']}\n</contrato-actual>\n\nEse programa ya existe y la idea es un cambio sobre él.")
    for r in e["charla"]: L.append(f"<{r['quien']}>\n{r['texto']}\n</{r['quien']}>")
    if e.get("borrador"): L.append(f"<borrador-que-vio>\n{e['borrador']}\n</borrador-que-vio>\n\n<resumen-que-vio>\n{e['resumen']}\n</resumen-que-vio>")
    return "\n\n".join(L)

def lector(a, e, contrato, resumen):
    """Otra IA, que no escribió el contrato, busca dónde no se van a entender el juez y el programa."""
    ia = abre(a, "lector", lee(RAIZ + "/caja/instrucciones-lector.md"))
    pedido = "\n".join([e["idea"]] + [f"{r['quien']}: {r['texto']}" for r in e["charla"]])
    r, _ = ia.pregunta(f"<lo-que-pidió-la-persona>\n{pedido}\n</lo-que-pidió-la-persona>\n\n<resumen>\n{resumen}\n</resumen>\n\n<contrato>\n{contrato}\n</contrato>"); ia.fin("Gracias.")
    D = [(n, d.strip()) for n, d in re.findall(r'<duda(?:\s+regla="?([^">]*)"?)?\s*>(.*?)</duda>', r, re.S)]
    if not D and "<bien/>" not in r: raise SinIA("quien revisa el contrato respondió algo que no se entiende")
    return D

def piensa(a, e, di):
    """Un paso de la conversación: deja en el estado preguntas nuevas, un borrador revisado o un «no se puede»."""
    ia = abre(a, "contrato", lee(RAIZ + "/caja/instrucciones-contrato.md")); antes = a.gasto["usd"]; t = time.time(); revisado = 0; dudas = []; bueno = None
    pide = "Responde como dice el primer paso." if not e["charla"] and not e.get("borrador") else "Ya respondió. Escribe el contrato, el resumen y los ejemplos. No hagas más preguntas, salvo que lo último que dijo admita dos resultados muy distintos."
    texto = f"{modelos()}\n\n---\n\n{lo_dicho(e)}\n\n{pide}"
    try:
        for _ in range(6):
            try: r, _dato = ia.pregunta(texto)
            except SinIA:
                if bueno: break   # ya hay un borrador válido: no se pierde por una corrección que no llegó
                raise
            escribe(cuaderno(e["nombre"]) + "/ultima-respuesta.txt", r) if e["nombre"] else None
            c = bloque(r, "contrato"); no = bloque(r, "no-se-puede"); P = saca_preguntas(r)
            if not e["nombre"]:
                e["nombre"] = nombre_libre(bloque(r, "nombre") or " ".join(e["idea"].split()[:3])); os.makedirs(cuaderno(e["nombre"]))
            if not c and not bueno and (no or P):
                e.update(paso="no se puede" if no else "preguntas", no=no, preguntas=P); return
            Q = ["No encontré <contrato>…</contrato>."] if not c else []
            if c:
                c = c.strip() + "\n"; s = bloque(r, "resumen"); ej = saca_ejemplos(r); Q = defectos(c, s, ej)
                if not Q:
                    bueno = (c, s, ej); dudas = []
                    if revisado < 2:
                        di("otra IA lee el contrato buscando lo que no quedó claro" if not revisado else "lo vuelve a leer, ya corregido"); revisado += 1
                        try: dudas = lector(a, e, c, s)
                        except SinIA as x: di(f"la revisión no salió ({x})"); dudas = [("", "Nadie más alcanzó a revisar este contrato.")]; break
                    if not dudas or revisado >= 2: break
                    di(f"encontró {len(dudas)} para corregir" if len(dudas) > 1 else "encontró una para corregir"); Q = [f"Regla {n}: {d}" if n else d for n, d in dudas]
                    texto = "Otra IA leyó tu contrato sin haberte visto trabajar. Encontró esto:\n\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(Q, 1)) + "\n\nCorrige lo que tenga razón, sin agregar funciones, y responde otra vez con <contrato>, <resumen> y <ejemplo> completos. Si algo ya estaba claro, déjalo igual."
                    continue
            texto = "Todavía no sirve:\n\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(Q, 1)) + "\n\nCorrígelo y responde otra vez con <contrato>, <resumen> y <ejemplo> completos."
        if not bueno: raise SinIA("la IA no logró un contrato que se pueda usar")
        c, s, ej = bueno; e.update(paso="por aprobar", borrador=c, resumen=s, ejemplos=ej, dudas=dudas, vista=huella(c), preguntas=[], no=None)
    finally:
        ia.fin("Listo."); e["usd"] = round(e.get("usd", 0) + a.gasto["usd"] - antes, 3); e["segundos"] = round(e.get("segundos", 0) + time.time() - t)
        if e["nombre"]: guarda(e)

# ---------- mostrar ----------
def esta(nombre): return f"python3 dicho.py {nombre}"

def ip_privada():
    """Solo la de Tailscale: el dibujo nunca queda abierto a internet."""
    try: r = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired): return "127.0.0.1"
    m = re.search(r"^100\.\d+\.\d+\.\d+$", r.stdout, re.M); return m[0] if m else "127.0.0.1"

def marco(D, nombre):
    """Una hoja con cada estado de la página en tamaño de teléfono."""
    f = "".join(f"<figure><figcaption>{html.escape(t)}</figcaption><iframe sandbox src='/{i}' title='{html.escape(t, True)}'></iframe></figure>" for i, (t, _) in enumerate(D, 1))
    return f"<!DOCTYPE html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Dibujo de {nombre}</title><style>:root{{color-scheme:light dark}}body{{margin:20px;font:16px/1.4 system-ui,sans-serif}}main{{display:flex;flex-wrap:wrap;gap:28px}}figure{{margin:0;width:min(390px,100%)}}figcaption{{margin:0 0 8px}}iframe{{width:100%;height:760px;border:1px solid #8888;box-sizing:border-box}}</style><p>Así se vería <b>{nombre}</b>. Es un dibujo: los datos son inventados y los botones no hacen nada.</p><main>{f}</main></html>"

def sirve(nombre, ip, puerto):
    """Publica solo el dibujo, y se apaga solo."""
    d = cuaderno(nombre); signal.signal(signal.SIGALRM, lambda *_: os._exit(0)); signal.alarm(HORAS_DIBUJO * 3600)
    class H(http.server.BaseHTTPRequestHandler):
        timeout = 10
        def do_GET(self):
            m = re.fullmatch(r"/(\d?)(?:\?.*)?", self.path); f = f"{d}/dibujo{'-' + m[1] if m and m[1] else ''}.html"; hay = bool(m) and os.path.exists(f); b = lee(f).encode() if hay else b""
            self.send_response(200 if hay else 404); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; frame-src 'self'; form-action 'none'"); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)
        def log_message(self, *_): pass
    http.server.ThreadingHTTPServer((ip, puerto), H).serve_forever()

def apaga_dibujo(e):
    p = e.pop("dibujo", None)
    if not p: return
    try:
        if f"--sirve\0{e['nombre']}\0" in open(f"/proc/{p['pid']}/cmdline").read(): os.kill(p["pid"], signal.SIGTERM)
    except OSError: pass

def prende_dibujo(e):
    D = dibuja(e["borrador"], e["ejemplos"]); d = cuaderno(e["nombre"]); apaga_dibujo(e)
    for f in os.listdir(d):
        if re.fullmatch(r"dibujo.*\.html", f): os.remove(f"{d}/{f}")
    if not D: guarda(e); return None
    for i, (_, p) in enumerate(D, 1): escribe(f"{d}/dibujo-{i}.html", p)
    escribe(d + "/dibujo.html", marco(D, e["nombre"])); ip = ip_privada()
    with socket.socket() as s:
        try: s.bind((ip, 0)); puerto = s.getsockname()[1]
        except OSError: ip = "127.0.0.1"; s.bind((ip, 0)); puerto = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--sirve", e["nombre"], ip, str(puerto)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    e["dibujo"] = dict(pid=p.pid, enlace=f"http://{ip}:{puerto}"); guarda(e); return e["dibujo"]["enlace"]

def muestra(e, dibujo=True):
    n = e["nombre"]; print()
    if e["paso"] == "no se puede": print(f"Así no se puede: {e['no']}\n\nSi te sirve esa salida, o quieres otra, dilo:\n  {esta(n)} \"tu respuesta\""); return
    if e["paso"] == "preguntas":
        print("Antes de escribirlo necesito saber:\n"); print("\n\n".join(f"{i}. {p}" for i, p in enumerate(e["preguntas"], 1)))
        print(f"\nResponde como quieras, por ejemplo «1a, 2b» o con tus palabras. La a es la que yo escogería.\n  {esta(n)} \"tu respuesta\""); return
    if e["paso"] != "por aprobar": print(f"{n}: {e['paso']}."); return
    print(e["resumen"])
    if e.get("dudas"): print("\n**Quedó sin cerrar:**\n" + "\n".join(f"- {d}" for _, d in e["dudas"]))
    if dibujo and (x := prende_dibujo(e)): print(f"\nDibujo: {x}" + (f" (solo se abre en tu red de Tailscale y se apaga solo en {HORAS_DIBUJO} horas)" if not x.startswith("http://127.") else f" (solo se abre en este servidor; el archivo es {ciclo.ruta(cuaderno(n))}/dibujo.html)"))
    R = len(reglas_de(e["borrador"]))
    if e.get("actual"): L = [l for l in difflib.ndiff(e["actual"].splitlines(), e["borrador"].splitlines()) if l[:2] in ("+ ", "- ")]; print(f"\nEl contrato cambia en {len(L)} líneas y queda con {R} reglas. Para comparar: {MEDIDO_CAMBIO}.")
    else: print(f"\nEl contrato quedó con {R} reglas. Para comparar: {MEDIDO_NUEVO}.")
    print(f"Hasta aquí van US${e.get('usd', 0):.2f}. El juez y el programa no han empezado.\n\nSi está bien, apruébalo y se construye:\n  {esta(n)} --si\nSi no, di qué cambiar:\n  {esta(n)} \"que además…\"")

# ---------- aprobar ----------
def corriendo(n):
    """Si ya hay un ciclo sobre este mismo contrato."""
    for p in filter(str.isdigit, os.listdir("/proc")):
        try: c = open(f"/proc/{p}/cmdline").read().split("\0")
        except OSError: continue
        if any(x.endswith("ciclo.py") for x in c) and any(os.path.basename(x.rstrip("/")) == n for x in c): return True
    return False

def aprueba(e, extra):
    n = e["nombre"]
    if e["paso"] != "por aprobar": sys.exit(f"{n} todavía no tiene nada por aprobar. Mira en qué va con: {esta(n)}")
    if huella(e["borrador"]) != e["vista"]: sys.exit(f"El borrador cambió después de que lo viste. Míralo otra vez con: {esta(n)}")
    if contrato_en_disco(n) != e.get("actual"): sys.exit(f"Alguien cambió contratos/{n}/contrato.md después de que se escribió este borrador. No lo piso. Pide el cambio otra vez con: {esta(n)} --olvida, y luego {esta(n)} \"lo que quieres\"")
    if corriendo(n): sys.exit(f"El ciclo todavía está construyendo {n}. Espera a que termine y vuelve a aprobar.")
    ciclo.tipo_de_jaula(); escribe(carpeta(n) + "/contrato.md", e["borrador"]); apaga_dibujo(e); os.makedirs(RAIZ + "/resultados", exist_ok=True); log = f"{RAIZ}/resultados/{n}.log"
    cmd = [sys.executable, "-u", RAIZ + "/ciclo.py", carpeta(n)] + extra
    with open(log, "w") as f: p = subprocess.Popen(cmd, cwd=RAIZ, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
    e.update(paso="aprobado", aprobado=time.strftime("%Y-%m-%d %H:%M"), pid=p.pid); guarda(e)
    time.sleep(3)
    if p.poll(): sys.exit(f"El ciclo no arrancó:\n{lee(log)[-1500:]}")
    print(f"Aprobado. El juez y el programa ya se están escribiendo.\nPara ver cómo va: tail -f {ciclo.ruta(log)}\nCuando termine, el programa queda en {ciclo.ruta(carpeta(n))}/programa.bin")

def lista():
    for n in sorted(os.listdir(CONTRATOS)):
        if not os.path.isdir(carpeta(n)): continue
        e = recuerda(n); b = carpeta(n) + "/programa.bin"; cumple = carpeta(n) + "/.contrato-del-programa.md"
        aldia = os.path.exists(b) and os.path.exists(cumple) and lee(cumple) == contrato_en_disco(n)
        que = f"listo, {os.path.getsize(b)} bytes" if aldia else "tiene programa, pero el contrato cambió" if os.path.exists(b) else "sin programa"
        if e and e["paso"] in ("preguntas", "por aprobar", "no se puede"): que += {"preguntas": "; espera tus respuestas", "por aprobar": "; espera tu aprobación", "no se puede": "; hay que cambiar la idea"}[e["paso"]]
        print(f"{n}: {que}")

# ---------- la conversación ----------
def arranca(nombre, dicho):
    return dict(nombre=nombre, idea=dicho, actual=contrato_en_disco(nombre) if nombre else None, charla=[], paso="nuevo", usd=0)

def sigue(e, dicho):
    if e["preguntas"]: e["charla"].append(dict(quien="preguntas", texto="\n\n".join(f"{i}. {p}" for i, p in enumerate(e["preguntas"], 1))))
    if e.get("no"): e["charla"].append(dict(quien="no-se-puede", texto=e["no"]))
    e["charla"].append(dict(quien="la-persona-responde", texto=dicho)); return e

def main():
    if sys.argv[1:2] == ["--sirve"]: return sirve(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    p = argparse.ArgumentParser(description=__doc__, epilog='Ejemplos: dicho.py "una lista de compras para la casa" · dicho.py lista-compras "1a, 2b" · dicho.py lista-compras --si')
    p.add_argument("dicho", nargs="*", help="tu idea entre comillas, o el nombre de un programa y lo que quieres decirle"); p.add_argument("--si", action="store_true", help="aprueba lo que viste y arranca el ciclo"); p.add_argument("--olvida", action="store_true", help="descarta el borrador; el programa que ya existe no se toca")
    p.add_argument("--modelo", help=f"por defecto, {ciclo.MODELO}"); p.add_argument("--esfuerzo", choices=["low", "medium", "high", "xhigh", "max"], help="para escribir el contrato: high; con --si se le pasa al ciclo, que también usa high"); p.add_argument("--tope-usd", type=float, help="tope de cada IA, a precio de API: 5 para el contrato; con --si se le pasa al ciclo, que usa 8 por etapa")
    p.add_argument("--ia", default="claude", choices=["claude", "mesa"], help=argparse.SUPPRESS); p.add_argument("--mesa", help=argparse.SUPPRESS)
    a, extra = p.parse_known_args(); a.gasto = dict(usd=0.0, sal=0, ent=0)
    dados = [x for k, v in (("--modelo", a.modelo), ("--esfuerzo", a.esfuerzo), ("--tope-usd", a.tope_usd)) if v for x in (k, str(v))]
    a.modelo = a.modelo or ciclo.MODELO; a.esfuerzo = a.esfuerzo or "high"; a.tope_usd = a.tope_usd or 5
    if extra and not a.si: p.error(f"no conozco {' '.join(extra)}")
    signal.signal(signal.SIGTERM, ciclo.apaga); signal.signal(signal.SIGINT, ciclo.apaga)
    if not a.dicho: return lista()
    conocido = bool(re.fullmatch(r"[a-z0-9-]+", a.dicho[0])) and os.path.isdir(carpeta(a.dicho[0])); nombre = a.dicho[0] if conocido else None; dicho = " ".join(a.dicho[1:] if conocido else a.dicho).strip()
    e = recuerda(nombre) if nombre else None
    if not conocido and (a.si or a.olvida): sys.exit(f"No hay ningún programa llamado {a.dicho[0]}.")
    if a.si and dicho: sys.exit("O apruebas o pides un cambio, pero no las dos cosas a la vez.")
    if a.olvida:
        if e: apaga_dibujo(e); e.update(paso="olvidado", borrador=None); guarda(e)
        print(f"Descarté el borrador de {nombre}."); return
    if a.si: return aprueba(e, extra + dados) if e else sys.exit(f"{nombre} no tiene ningún borrador por aprobar.")
    if nombre and not dicho:
        if e and e["paso"] in ("preguntas", "por aprobar", "no se puede"): muestra(e)
        else: print(f"{nombre} no tiene nada pendiente. Para cambiarlo: {esta(nombre)} \"lo que quieres\"")
        return
    abierta = e and e["paso"] in ("preguntas", "por aprobar", "no se puede")
    e = sigue(e, dicho) if abierta else arranca(nombre, dicho); hablando = sys.stdin.isatty() and sys.stdout.isatty()
    di = lambda s: print(f"  {s}", flush=True)
    while True:
        di("la IA piensa tu idea" if not e["charla"] else "la IA escribe el contrato")
        try: piensa(a, e, di)
        except SinIA as x: sys.exit(f"No salió: {x}")
        muestra(e)
        if not hablando: return
        try: r = input("\n> ").strip()
        except EOFError: return
        if not r: return
        if r.lower().strip(".! ") in ("si", "sí", "--si", "dale") and e["paso"] == "por aprobar": return aprueba(e, [])
        e = sigue(e, r)

if __name__ == "__main__": main()
