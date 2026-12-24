#!/usr/bin/env python3
"""Caja negra: corre un programa y anota cada llamada al sistema con el byte del archivo
desde donde salió. Si el programa muere, anota dónde, con qué registros y qué bytes había ahí.
Uso: rastro.py ANOTACIONES PROGRAMA [ARGUMENTOS...]"""
import ctypes, os, signal, struct, sys, time

libc = ctypes.CDLL(None, use_errno=True)
libc.ptrace.argtypes = [ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
libc.ptrace.restype = ctypes.c_long
TRACEME, GETREGS, SYSCALL, SETOPTIONS, GETEVENTMSG, GETSIGINFO = 0, 12, 24, 0x4200, 0x4201, 0x4202
OPCIONES = 1 | 2 | 4 | 8 | 16 | 0x100000  # sysgood, fork, vfork, clone, exec, matar al salir
CAMPOS = "r15 r14 r13 r12 rbp rbx r11 r10 r9 r8 rax rcx rdx rsi rdi orig_rax rip cs eflags rsp ss fs_base gs_base ds es fs gs".split()

class Regs(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in CAMPOS]

NOMBRES = dict(p.split(":") for p in """0:read 1:write 2:open 3:close 4:stat 5:fstat 6:lstat 7:poll 8:lseek 9:mmap 10:mprotect 11:munmap
12:brk 13:rt_sigaction 14:rt_sigprocmask 15:rt_sigreturn 16:ioctl 17:pread64 18:pwrite64 19:readv 20:writev 21:access 22:pipe 23:select
32:dup 33:dup2 34:pause 35:nanosleep 37:alarm 38:setitimer 39:getpid 40:sendfile 41:socket 42:connect 43:accept 44:sendto 45:recvfrom
46:sendmsg 47:recvmsg 48:shutdown 49:bind 50:listen 51:getsockname 52:getpeername 53:socketpair 54:setsockopt 55:getsockopt 56:clone
57:fork 58:vfork 59:execve 60:exit 61:wait4 62:kill 72:fcntl 74:fsync 75:fdatasync 77:ftruncate 79:getcwd 80:chdir 82:rename 83:mkdir
84:rmdir 85:creat 87:unlink 89:readlink 96:gettimeofday 110:getppid 201:time 213:epoll_create 217:getdents64 228:clock_gettime
230:clock_nanosleep 231:exit_group 232:epoll_wait 233:epoll_ctl 247:waitid 257:openat 262:newfstatat 263:unlinkat 264:renameat
270:pselect6 271:ppoll 275:splice 281:epoll_pwait 288:accept4 290:eventfd2 291:epoll_create1 292:dup3 293:pipe2 316:renameat2
318:getrandom 322:execveat 332:statx 435:clone3 437:openat2""".split())
ARGS = {"read": 3, "write": 3, "close": 1, "exit": 1, "exit_group": 1, "fork": 0, "getpid": 0, "socket": 3, "connect": 3, "bind": 3,
        "accept": 3, "listen": 2, "alarm": 1, "shutdown": 2, "sendto": 6, "recvfrom": 6, "setsockopt": 5, "open": 3, "openat": 4,
        "rename": 2, "fsync": 1, "fdatasync": 1, "sendfile": 4, "poll": 3, "dup2": 2, "unlink": 1, "chdir": 1, "stat": 2, "lseek": 3}
ERR = {1: "EPERM", 2: "ENOENT", 4: "EINTR", 5: "EIO", 9: "EBADF", 10: "ECHILD", 11: "EAGAIN", 12: "ENOMEM", 13: "EACCES", 14: "EFAULT",
       17: "EEXIST", 18: "EXDEV", 20: "ENOTDIR", 21: "EISDIR", 22: "EINVAL", 24: "EMFILE", 27: "EFBIG", 28: "ENOSPC", 29: "ESPIPE",
       32: "EPIPE", 36: "ENAMETOOLONG", 38: "ENOSYS", 40: "ELOOP", 88: "ENOTSOCK", 90: "EMSGSIZE", 97: "EAFNOSUPPORT", 98: "EADDRINUSE",
       104: "ECONNRESET", 105: "ENOBUFS", 107: "ENOTCONN", 110: "ETIMEDOUT", 111: "ECONNREFUSED", 113: "EHOSTUNREACH", 512: "interrumpida"}

def segmentos(ruta):
    try:
        b = open(ruta, "rb").read(65536)
        off, = struct.unpack_from("<Q", b, 32); n, = struct.unpack_from("<H", b, 56); s = []
        for i in range(n):
            t, _, o, v, _, fs = struct.unpack_from("<IIQQQQ", b, off + 56 * i)
            if t == 1: s.append((v, o, fs))
        return s
    except Exception: return []

class Rastro:
    def __init__(self, anotaciones, programa, args, env=None, cwd=None):
        self.f = open(anotaciones, "w", buffering=1); self.seg = segmentos(programa); self.dentro = {}; self.t0 = time.time()
        self.nombres = {}; self.principal = self.lanza(programa, args, env, cwd)

    def lanza(self, programa, args, env, cwd):
        pid = os.fork()
        if pid == 0:
            try:
                if cwd: os.chdir(cwd)
                libc.ptrace(TRACEME, 0, None, None); os.kill(os.getpid(), signal.SIGSTOP)
                os.execve(programa, [programa] + args, os.environ if env is None else env)
            except OSError as e:
                os.write(2, f"no arranca: {e}\n".encode())
            os._exit(127)
        os.waitpid(pid, 0); libc.ptrace(SETOPTIONS, pid, None, ctypes.c_void_p(OPCIONES)); libc.ptrace(SYSCALL, pid, None, None)
        return pid

    def quien(self, pid):
        if pid not in self.nombres: self.nombres[pid] = "" if not self.nombres else f"[hijo {len(self.nombres)}] "
        return self.nombres[pid]

    def sitio(self, rip):
        for v, o, n in self.seg:
            if v <= rip < v + n: return f"byte 0x{rip - v + o:03X}"
        return f"dirección 0x{rip:X} (fuera del archivo)"

    def lee(self, pid, dir_, n):
        try:
            fd = os.open(f"/proc/{pid}/mem", os.O_RDONLY)
            try: return os.pread(fd, n, dir_)
            finally: os.close(fd)
        except (OSError, OverflowError): return None

    def dato(self, pid, dir_, n, texto=False):
        n = min(n, 1 << 20)
        if n <= 0: return "vacío"
        b = self.lee(pid, dir_, min(n, 48))
        if b is None: return f"0x{dir_:X} (memoria no accesible)"
        if texto: b = b.split(b"\0")[0]; return ascii(b.decode("latin1"))
        return ascii(b.decode("latin1")) + ("…" if n > 48 else "")

    def llamada(self, pid, r):
        n = NOMBRES.get(str(r.orig_rax), f"llamada_{r.orig_rax}"); a = [r.rdi, r.rsi, r.rdx, r.r10, r.r8, r.r9]; k = ARGS.get(n, 4)
        def num(x): x = x - (1 << 64) if x >> 63 else x; return str(x) if -4096 <= x < 1 << 20 else f"0x{x & (1 << 64) - 1:X}"
        p = [num(x) for x in a[:k]]
        if n in ("write", "sendto") and k >= 3: p[1] = self.dato(pid, a[1], a[2])
        if n in ("writev", "sendmsg"):
            try:
                base, cu = (a[1], a[2]) if n == "writev" else struct.unpack("<QQ", self.lee(pid, a[1] + 16, 16)); v = b""
                for i in range(min(cu, 8)): d, l = struct.unpack("<QQ", self.lee(pid, base + 16 * i, 16)); v += self.lee(pid, d, min(l, 64)) or b""
                p[1] = ascii(v[:96].decode("latin1"))
            except Exception: p[1] += " (lista no legible)"
        if n in ("connect", "bind") and k >= 3: b = self.lee(pid, a[1], 16); p[1] = "[" + b.hex(" ") + "]" if b else p[1] + " (memoria no accesible)"
        if n in ("open", "unlink", "chdir", "stat", "mkdir", "execve"): p[0] = self.dato(pid, a[0], 300, True)
        if n in ("openat", "openat2", "unlinkat", "newfstatat"): p[1] = self.dato(pid, a[1], 300, True)
        if n == "rename": p = [self.dato(pid, a[0], 300, True), self.dato(pid, a[1], 300, True)]
        return n, a, f"{n}({', '.join(p)})"

    def escribe(self, pid, linea): self.f.write(f"{(time.time() - self.t0) * 1000:7.0f} ms {self.quien(pid)}{linea}\n")

    def muerte(self, pid, sig):
        r = Regs(); libc.ptrace(GETREGS, pid, None, ctypes.byref(r)); info = (ctypes.c_ulonglong * 16)(); libc.ptrace(GETSIGINFO, pid, None, ctypes.byref(info))
        b = self.lee(pid, r.rip, 16); s = self.lee(pid, r.rsp, 64)
        self.escribe(pid, f"MUERE por {signal.Signals(sig).name} en {self.sitio(r.rip)}; dirección que tocó: 0x{info[2]:X}")
        self.escribe(pid, "  bytes en ese punto: " + (b.hex(" ").upper() if b else "memoria no accesible"))
        self.escribe(pid, "  registros: " + " ".join(f"{c}=0x{getattr(r, c):X}" for c in "rax rbx rcx rdx rsi rdi rbp rsp r8 r9 r10 r11 r12 r13 r14 r15".split()))
        if s: self.escribe(pid, "  pila: " + " ".join(f"0x{x:X}" for x in struct.unpack(f"<{len(s) // 8}Q", s[:len(s) // 8 * 8])))

    def sigue(self):
        fin = None
        while True:
            try: pid, st = os.waitpid(-1, 0x40000000)
            except ChildProcessError: return fin
            if os.WIFEXITED(st) or os.WIFSIGNALED(st):
                d = self.dentro.pop(pid, None)
                if d: self.escribe(pid, f"{d[0]}: {d[1]}")
                if os.WIFEXITED(st): self.escribe(pid, f"termina con código {os.WEXITSTATUS(st)}")
                else: self.escribe(pid, f"termina por la señal {signal.Signals(os.WTERMSIG(st)).name}")
                if pid == self.principal: fin = st
                continue
            if not os.WIFSTOPPED(st): continue
            sig, pasa = os.WSTOPSIG(st), 0
            if sig == signal.SIGTRAP | 0x80:
                r = Regs(); libc.ptrace(GETREGS, pid, None, ctypes.byref(r))
                if pid not in self.dentro:
                    n, a, t = self.llamada(pid, r); self.dentro[pid] = (self.sitio(r.rip - 2), t, n, a)
                    if n in ("exit", "exit_group"): self.escribe(pid, f"{self.dentro.pop(pid)[0]}: {t}")
                    elif n in ("accept", "accept4", "read", "recvfrom", "poll", "wait4", "epoll_wait", "nanosleep", "connect", "pause"): self.escribe(pid, f"{self.dentro[pid][0]}: {t} …")
                else:
                    lugar, t, n, a = self.dentro.pop(pid); v = r.rax - (1 << 64) if r.rax >> 63 else r.rax
                    res = f"error {-v} {ERR.get(-v, '')}" if -4095 <= v < 0 else (str(v) if v < 1 << 20 else f"0x{v:X}")
                    if n in ("read", "recvfrom") and v > 0: res += " → " + self.dato(pid, a[1], v)
                    self.escribe(pid, f"{lugar}: {t} = {res}")
            elif sig == signal.SIGTRAP and st >> 16:
                pass
            elif sig == signal.SIGSTOP and pid not in self.nombres and pid != self.principal: self.quien(pid)
            elif sig == signal.SIGTRAP and pid == self.principal and not self.nombres: self.quien(pid)
            else:
                pasa = sig
                if sig in (signal.SIGSEGV, signal.SIGILL, signal.SIGBUS, signal.SIGFPE, signal.SIGTRAP): self.muerte(pid, sig)
                else: self.escribe(pid, f"recibe la señal {signal.Signals(sig).name}")
            libc.ptrace(SYSCALL, pid, None, ctypes.c_void_p(pasa))

if __name__ == "__main__":
    st = Rastro(sys.argv[1], sys.argv[2], sys.argv[3:]).sigue()
    if st is None: sys.exit(127)
    if os.WIFSIGNALED(st): signal.signal(os.WTERMSIG(st), signal.SIG_DFL) if os.WTERMSIG(st) not in (9, 19) else None; os.kill(os.getpid(), os.WTERMSIG(st)); sys.exit(128 + os.WTERMSIG(st))
    sys.exit(os.WEXITSTATUS(st))
