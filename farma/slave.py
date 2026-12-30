"""Slave: pyta mastera o klatki, pobiera pliki, uruchamia Blendera, odsyła wyniki. Uruchamia go slave.bat."""
import collections, json, os, shutil, socket, ssl, subprocess, sys, threading, time, uuid, webbrowser
import http.client as hc
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

URL = urlparse(sys.argv[1])
KLUCZ = URL.path.strip("/")

# Główne certyfikaty Let's Encrypt (ISRG Root X1 i X2). Świeży Windows dogrywa je dopiero przy pierwszym użyciu,
# a Python tego nie robi i kończy z "certificate verify failed".
CERTYFIKATY = """-----BEGIN CERTIFICATE-----
MIIFazCCA1OgAwIBAgIRAIIQz7DSQONZRGPgu2OCiwAwDQYJKoZIhvcNAQELBQAw
TzELMAkGA1UEBhMCVVMxKTAnBgNVBAoTIEludGVybmV0IFNlY3VyaXR5IFJlc2Vh
cmNoIEdyb3VwMRUwEwYDVQQDEwxJU1JHIFJvb3QgWDEwHhcNMTUwNjA0MTEwNDM4
WhcNMzUwNjA0MTEwNDM4WjBPMQswCQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJu
ZXQgU2VjdXJpdHkgUmVzZWFyY2ggR3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBY
MTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAK3oJHP0FDfzm54rVygc
h77ct984kIxuPOZXoHj3dcKi/vVqbvYATyjb3miGbESTtrFj/RQSa78f0uoxmyF+
0TM8ukj13Xnfs7j/EvEhmkvBioZxaUpmZmyPfjxwv60pIgbz5MDmgK7iS4+3mX6U
A5/TR5d8mUgjU+g4rk8Kb4Mu0UlXjIB0ttov0DiNewNwIRt18jA8+o+u3dpjq+sW
T8KOEUt+zwvo/7V3LvSye0rgTBIlDHCNAymg4VMk7BPZ7hm/ELNKjD+Jo2FR3qyH
B5T0Y3HsLuJvW5iB4YlcNHlsdu87kGJ55tukmi8mxdAQ4Q7e2RCOFvu396j3x+UC
B5iPNgiV5+I3lg02dZ77DnKxHZu8A/lJBdiB3QW0KtZB6awBdpUKD9jf1b0SHzUv
KBds0pjBqAlkd25HN7rOrFleaJ1/ctaJxQZBKT5ZPt0m9STJEadao0xAH0ahmbWn
OlFuhjuefXKnEgV4We0+UXgVCwOPjdAvBbI+e0ocS3MFEvzG6uBQE3xDk3SzynTn
jh8BCNAw1FtxNrQHusEwMFxIt4I7mKZ9YIqioymCzLq9gwQbooMDQaHWBfEbwrbw
qHyGO0aoSCqI3Haadr8faqU9GY/rOPNk3sgrDQoo//fb4hVC1CLQJ13hef4Y53CI
rU7m2Ys6xt0nUW7/vGT1M0NPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNV
HRMBAf8EBTADAQH/MB0GA1UdDgQWBBR5tFnme7bl5AFzgAiIyBpY9umbbjANBgkq
hkiG9w0BAQsFAAOCAgEAVR9YqbyyqFDQDLHYGmkgJykIrGF1XIpu+ILlaS/V9lZL
ubhzEFnTIZd+50xx+7LSYK05qAvqFyFWhfFQDlnrzuBZ6brJFe+GnY+EgPbk6ZGQ
3BebYhtF8GaV0nxvwuo77x/Py9auJ/GpsMiu/X1+mvoiBOv/2X/qkSsisRcOj/KK
NFtY2PwByVS5uCbMiogziUwthDyC3+6WVwW6LLv3xLfHTjuCvjHIInNzktHCgKQ5
ORAzI4JMPJ+GslWYHb4phowim57iaztXOoJwTdwJx4nLCgdNbOhdjsnvzqvHu7Ur
TkXWStAmzOVyyghqpZXjFaH3pO3JLF+l+/+sKAIuvtd7u+Nxe5AW0wdeRlN8NwdC
jNPElpzVmbUq4JUagEiuTDkHzsxHpFKVK7q4+63SM1N95R1NbdWhscdCb+ZAJzVc
oyi3B43njTOQ5yOf+1CceWxG1bQVs5ZufpsMljq4Ui0/1lvh+wjChP4kqKOJ2qxq
4RgqsahDYVvTH9w7jXbyLeiNdd8XM2w9U/t7y0Ff/9yi0GE44Za4rF2LN9d11TPA
mRGunUHBcnWEvgJBQl9nJEiU0Zsnvgc/ubhPgXRR4Xq37Z0j4r7g1SgEEzwxA57d
emyPxgcYxn/eR44/KJ4EBs+lVDR3veyJm+kXQ99b21/+jh5Xos1AnX5iItreGCc=
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICGzCCAaGgAwIBAgIQQdKd0XLq7qeAwSxs6S+HUjAKBggqhkjOPQQDAzBPMQsw
CQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJuZXQgU2VjdXJpdHkgUmVzZWFyY2gg
R3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBYMjAeFw0yMDA5MDQwMDAwMDBaFw00
MDA5MTcxNjAwMDBaME8xCzAJBgNVBAYTAlVTMSkwJwYDVQQKEyBJbnRlcm5ldCBT
ZWN1cml0eSBSZXNlYXJjaCBHcm91cDEVMBMGA1UEAxMMSVNSRyBSb290IFgyMHYw
EAYHKoZIzj0CAQYFK4EEACIDYgAEzZvVn4CDCuwJSvMWSj5cz3es3mcFDR0HttwW
+1qLFNvicWDEukWVEYmO6gbf9yoWHKS5xcUy4APgHoIYOIvXRdgKam7mAHf7AlF9
ItgKbppbd9/w+kHsOdx1ymgHDB/qo0IwQDAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0T
AQH/BAUwAwEB/zAdBgNVHQ4EFgQUfEKWrt5LSDv6kviejM9ti6lyN5UwCgYIKoZI
zj0EAwMDaAAwZQIwe3lORlCEwkSHRhtFcP9Ymd70/aTSVaYgLXTWNLxBo1BfASdW
tL4ndQavEi51mI38AjEAi/V3bNTIZargCyzuFJ0nN6T5U6VR5CmD1/iQMVtCnwr1
/q4AaOeMSQ+2b1tbFfLn
-----END CERTIFICATE-----
"""
TLS = None
if URL.scheme == "https":
    TLS = ssl.create_default_context()
    TLS.load_verify_locations(cadata=CERTYFIKATY)
LOKALNY = "--lokalny" in sys.argv
if LOKALNY:
    BLENDER, ROOT, BAZA = sys.argv[3:6]
else:
    BLENDER, BAZA = sys.argv[2:4]
    ROOT = os.path.join(BAZA, "projekt")
KOD = os.path.dirname(os.path.abspath(__file__))
UKRYJ = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NVSMI = shutil.which("nvidia-smi")

S = {"task": None, "co": "czekam na zadanie", "stop": threading.Event(), "gpu_tryb": "auto", "proc": None, "wolny": False, "nowy": None, "kod": None, "pom": {}, "zad": None, "polaczony": False, "klatek": 0, "okno": 0, "pauza": False, "id": None}
DZIENNIK = collections.deque(maxlen=40)
POBUDKA = threading.Event()


class Przerwane(Exception):
    pass


def mow(t):
    """Wypisuje w konsoli i w oknie."""
    DZIENNIK.append(time.strftime("%H:%M  ") + t[-600:])
    print(time.strftime("%H:%M  ") + t, flush=True)


def pytaj(m, co, body=None, n=None, na=None, timeout=60):
    """Jedno zapytanie do mastera. na=ścieżka: zapisz odpowiedź do pliku."""
    if URL.scheme == "https":              # przez internet: szyfrowane, z certyfikatem sprawdzanym jak w przeglądarce
        c = hc.HTTPSConnection(URL.hostname, URL.port or 443, timeout=timeout, context=TLS)
    else:
        c = hc.HTTPConnection(URL.hostname, URL.port or 80, timeout=timeout)
    try:
        c.request(m, "/%s/%s" % (KLUCZ, co), body=body, headers={"Content-Length": str(n)} if n is not None else {})
        r = c.getresponse()
        if r.status == 410:
            raise Przerwane()
        if r.status != 200:
            raise OSError("master odpowiedział %d: %s" % (r.status, r.read(300).decode("utf-8", "replace")))
        if na is None:
            return r.read()
        ile = 0
        with open(na, "wb") as f:
            while b := r.read(1 << 20):
                if S["stop"].is_set():
                    raise Przerwane()
                f.write(b)
                ile += len(b)
        return ile
    except hc.HTTPException as e:
        raise OSError("połączenie: %r" % e)
    finally:
        c.close()


def uparcie(f, *a, razy=6, **k):
    for i in range(razy):
        try:
            return f(*a, **k)
        except OSError:
            if i == razy - 1 or S["stop"].is_set():
                raise
            time.sleep(2 * (i + 1))


# ---------- znak życia ----------
def karty():
    try:
        if NVSMI:
            return subprocess.run([NVSMI, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=15, creationflags=UKRYJ).stdout.strip().splitlines()
        if os.name == "nt":
            return subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"], capture_output=True, text=True, timeout=30, creationflags=UKRYJ).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    return []


def liczba(x):
    try:
        v = round(float(x), 1)
        return int(v) if v == int(v) else v
    except ValueError:                     # nvidia-smi pisze [N/A], gdy karta czegoś nie podaje
        return None


def karty_teraz():
    if not NVSMI:
        return []
    try:
        w = subprocess.run([NVSMI, "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, creationflags=UKRYJ).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for x in w:
        c = [y.strip() for y in x.split(",")]
        if len(c) == 6:
            out.append(dict(zip(("nazwa", "obc", "temp", "pam", "pam_max", "moc"), [c[0]] + [liczba(y) for y in c[1:]])))
    return out


def czasy_procesora():
    """(bezczynny, cały) czas od startu systemu"""
    if os.name == "nt":
        import ctypes
        t = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in t])
        return t[0].value, t[1].value + t[2].value      # czas jądra zawiera już bezczynność
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:9]]
    return v[3] + v[4], sum(v)


def pamiec():
    """(zajęta, cała) pamięć RAM w GB"""
    if os.name == "nt":
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("dl", ctypes.c_ulong), ("proc", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("cala", "wolna", "a", "b", "c", "d", "e")]
        m = M()
        m.dl = ctypes.sizeof(M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return round((m.cala - m.wolna) / 2 ** 30, 1), round(m.cala / 2 ** 30, 1)
    with open("/proc/meminfo") as f:
        d = {x.split(":")[0]: int(x.split()[1]) for x in f}
    return round((d["MemTotal"] - d["MemAvailable"]) / 2 ** 20, 1), round(d["MemTotal"] / 2 ** 20, 1)


def mierz():
    """Co 2 s sprawdza kartę, procesor i pamięć."""
    stary = czasy_procesora()
    while True:
        time.sleep(2)
        try:
            nowy = czasy_procesora()
            cpu = 100 * (1 - (nowy[0] - stary[0]) / max(nowy[1] - stary[1], 1))
            stary = nowy
            ram = pamiec()
            S["pom"] = {"karty": karty_teraz(), "cpu": round(min(max(cpu, 0), 100)), "ram": ram[0], "ram_max": ram[1]}
        except Exception as e:             # pomiar nie może zatrzymać renderowania
            S["pom"] = {"blad": str(e)}


# ---------- okno na tym komputerze ----------
class Okno(BaseHTTPRequestHandler):
    """Tylko podgląd i tylko dla tego komputera."""
    timeout = 20

    def log_message(self, *_):
        pass

    def swoj(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_POST(self):
        co = self.path if self.swoj() and self.headers.get("X-Farma") == "1" else ""      # obca strona nie doda tego nagłówka
        if co == "/pauza":
            S["pauza"] = True
            przerwij()
            mow("Wstrzymany na tym komputerze")
        elif co == "/wznow":
            S["pauza"] = False
            mow("Master znów może używać tego komputera")
        elif co == "/wyjdz":
            S["pauza"] = True
            przerwij()
            mow("Zamykam")
            threading.Thread(target=wyjdz, daemon=True).start()
        self.send_response(200 if co in ("/pauza", "/wznow", "/wyjdz") else 403)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        dobry = self.swoj()
        if dobry and self.path == "/":
            with open(os.path.join(KOD, "okno.html"), "rb") as f:
                t, typ = f.read(), "text/html; charset=utf-8"
        elif dobry and self.path == "/stan":
            S["okno"] = time.time()
            t, typ = json.dumps({"nazwa": socket.gethostname(), "karty": S.get("karty", []), "co": S["co"], "pauza": S["pauza"], "polaczony": S["polaczony"], "master": URL.netloc, "zad": S["zad"], "teraz": time.time(), "klatek": S["klatek"], "pom": S["pom"], "dziennik": list(DZIENNIK)}, ensure_ascii=False).encode(), "application/json"
        else:
            t, typ = b"", None
        self.send_response(200 if typ else 404)
        self.send_header("Content-Type", typ or "text/plain")
        self.send_header("Content-Length", str(len(t)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(t)


def wyjdz():
    try:                                   # master od razu oddaje klatki innym, nie czeka minuty
        pytaj("POST", "stan", json.dumps({"id": S["id"], "wychodze": True}).encode(), timeout=3)
    except (OSError, Przerwane):
        pass
    p = S["proc"]
    if p:
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            pass
    os._exit(9)                            # 9: slave.bat kończy pracę


class SerwerOkna(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"


def pokaz_okno(port):
    time.sleep(4)
    if time.time() - S["okno"] < 4:        # okno zostało otwarte sprzed ponownego startu
        return
    url = "http://127.0.0.1:%d/" % port
    for z in ("ProgramFiles(x86)", "ProgramFiles"):
        e = os.path.join(os.environ.get(z, ""), "Microsoft", "Edge", "Application", "msedge.exe")
        if os.path.exists(e):
            subprocess.Popen([e, "--app=" + url, "--window-size=560,760"])
            return
    webbrowser.open(url)


def identyfikator():
    p = os.path.join(BAZA, "id_lokalny.txt" if LOKALNY else "id.txt")
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(uuid.uuid4().hex)
    with open(p) as f:
        return f.read().strip()


def puls():
    ja = {"id": identyfikator(), "nazwa": socket.gethostname(), "karty": karty(), "lokalny": LOKALNY}
    S["karty"], S["id"] = ja["karty"], ja["id"]
    jest = None
    while True:
        wolny, task, pauza = S["wolny"], S["task"], S["pauza"]
        try:
            o = json.loads(pytaj("POST", "stan", json.dumps({**ja, "pom": S["pom"], "co": S["co"], "task": task, "wolny": wolny, "pauza": pauza}).encode(), timeout=20))
            if jest is not True:
                mow("Połączono z masterem.")
                jest = S["polaczony"] = True
            S["gpu_tryb"] = o["gpu"]
            S["kod"] = S["kod"] or o["kod"]
            if o["stop"] and task == S["task"]:
                przerwij()
            if wolny:
                if o["kod"] != S["kod"]:   # master ma nowszy program: slave.bat pobierze go i ruszy od nowa
                    os._exit(0)
                S["co"] = "wstrzymany na tym komputerze" if pauza else "czekam na zadanie" if o["wl"] else "wyłączony przez mastera"
                if o["task"]:
                    S.update(task=o["task"]["id"], wolny=False, nowy=o["task"])
                    S["stop"].clear()
                    if S["pauza"]:         # ktoś kliknął w tej samej chwili
                        S["stop"].set()
                    POBUDKA.set()
        except (OSError, Przerwane) as e:
            if jest is not False:
                mow("Nie widzę mastera, próbuję dalej... (%s)" % e)
                jest = S["polaczony"] = False
        time.sleep(3)


def przerwij():
    S["stop"].set()
    p = S["proc"]
    if p and p.poll() is None:
        p.kill()


# ---------- praca ----------
def pobierz(t):
    lista = json.loads(uparcie(pytaj, "GET", "pliki?task=" + t["id"]))
    brak = []
    for i, (r, roz, cz) in enumerate(lista):
        p = os.path.normpath(os.path.join(ROOT, r))
        if not p.startswith(os.path.normpath(ROOT) + os.sep):
            raise RuntimeError("zła ścieżka: " + r)
        try:
            st = os.stat(p)
            if st.st_size == roz and int(st.st_mtime) == cz:
                continue
        except OSError:
            pass
        brak.append((i, p, roz, cz))
    ile = sum(x[2] for x in brak)
    if ile + (2 << 30) > shutil.disk_usage(ROOT).free:
        raise RuntimeError("za mało miejsca na dysku: potrzeba %.1f GB" % (ile / 1e9 + 2))
    zrobione, lock = [0], threading.Lock()

    def jeden(x):
        i, p, roz, cz = x
        os.makedirs(os.path.dirname(p), exist_ok=True)
        n = uparcie(pytaj, "GET", "plik?task=%s&n=%d" % (t["id"], i), na=p + ".tmp")
        if n != roz:
            raise RuntimeError("plik zmienił się w trakcie pobierania: " + os.path.basename(p))
        os.utime(p + ".tmp", (cz, cz))
        os.replace(p + ".tmp", p)
        with lock:
            zrobione[0] += roz
            S["co"] = "pobieram pliki: %.1f z %.1f GB" % (zrobione[0] / 1e9, ile / 1e9)
    if brak:
        mow("Pobieram %d plików, %.2f GB" % (len(brak), ile / 1e9))
        S["co"] = "pobieram pliki: 0 z %.1f GB" % (ile / 1e9)
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(jeden, brak))


def renderuj(t):
    wyn = [os.path.join(ROOT, *w.split("/")) for w in t["wyniki"]]
    for p in wyn:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not LOKALNY and os.path.exists(p):      # stara kopia z pamięci slave
            os.remove(p)
    cmd = [BLENDER] + [x.replace("<ROOT>", ROOT).replace("<KOD>", KOD) for x in t["cmd"]]
    env = {**os.environ, **{k: str(v) for k, v in t["env"].items()}, "FARMA_GPU": S["gpu_tryb"], "FARMA_STARY": t["root"], "FARMA_NOWY": os.path.abspath(ROOT), "PYTHONIOENCODING": "utf-8"}
    ogon = collections.deque(maxlen=60)
    S["co"] = "uruchamiam Blendera"
    p = S["proc"] = subprocess.Popen(cmd, cwd=os.path.join(ROOT, t["folder"]), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=UKRYJ)
    zamknij_razem(p)
    if S["stop"].is_set():
        p.kill()

    def czytaj():
        for l in p.stdout:
            l = l.decode("utf-8", "replace").strip()
            if l:
                ogon.append(l[:400])
    cz = threading.Thread(target=czytaj, daemon=True)
    cz.start()
    wyslane, rozmiar = set(), {}

    def wyslij(n):
        if not LOKALNY:
            with open(wyn[n], "rb") as f:
                roz = os.fstat(f.fileno()).st_size
            def raz():
                with open(wyn[n], "rb") as f:
                    pytaj("PUT", "wynik?task=%s&n=%d" % (t["id"], n), body=f, n=roz, timeout=300)
            uparcie(raz)
        wyslane.add(n)

    def przejrzyj(koniec):
        for n, q in enumerate(wyn):
            if n in wyslane or not os.path.isfile(q):
                continue
            r = os.path.getsize(q)
            if r and (koniec or (rozmiar.get(n) == r and time.time() - os.path.getmtime(q) > 3)):
                wyslij(n)
            rozmiar[n] = r
        S["co"] = "%s, klatki %d-%d, gotowe %d z %d" % (t["nazwa"], t["klatki"][0], t["klatki"][-1], len(wyslane), len(wyn))
        S["zad"] = {**S["zad"], "gotowe": len(wyslane) * len(t["klatki"]) // len(wyn)}
    try:
        while p.poll() is None:
            time.sleep(1.5)
            przejrzyj(False)
        cz.join(10)
        if p.returncode == 0:
            przejrzyj(True)
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        S["proc"] = None
        for n, q in enumerate(wyn):        # urwany zapis nie może udawać gotowej klatki
            if n not in wyslane and os.path.exists(q):
                os.remove(q)
    if S["stop"].is_set():
        raise Przerwane()
    if len(wyslane) < len(wyn):
        raise RuntimeError("Blender skończył z kodem %s i brakuje %d plików.\n%s" % (p.returncode, len(wyn) - len(wyslane), "\n".join(ogon)))


def zamknij_razem(p):
    """Windows: zamknięcie czarnego okna ma zabić też Blendera, inaczej dalej zajmowałby kartę."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes as w

    class Limity(ctypes.Structure):        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flagi", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD),
                    ("io", ctypes.c_uint64 * 6), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t), ("k", ctypes.c_size_t), ("l", ctypes.c_size_t)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    if "grupa" not in S:                   # uchwyt żyje tak długo jak ten program
        S["grupa"] = k.CreateJobObjectW(None, None)
        l = Limity(flagi=0x2000)           # KILL_ON_JOB_CLOSE
        k.SetInformationJobObject(S["grupa"], 9, ctypes.byref(l), ctypes.sizeof(l))
    k.AssignProcessToJobObject(S["grupa"], int(p._handle))


def nie_usypiaj():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # tylko dopóki ten program działa


def main():
    port = 8767 if LOKALNY else 8766
    try:
        okno = SerwerOkna(("127.0.0.1", port), Okno)      # zajęty port znaczy, że slave już tu działa
    except OSError:
        print("Slave już działa w innym oknie.")
        time.sleep(5)
        sys.exit(9)
    threading.Thread(target=okno.serve_forever, daemon=True).start()
    threading.Thread(target=mierz, daemon=True).start()
    if not LOKALNY and "--bez-okna" not in sys.argv:
        threading.Thread(target=pokaz_okno, args=(port,), daemon=True).start()
    os.makedirs(ROOT, exist_ok=True)
    nie_usypiaj()
    S["wolny"] = True
    threading.Thread(target=puls, daemon=True).start()
    while True:
        while not POBUDKA.wait(1):         # krótko, żeby Ctrl+C działało
            pass
        POBUDKA.clear()
        t, log = S["nowy"], ""
        mow("%s, klatki %d-%d" % (t["nazwa"], t["klatki"][0], t["klatki"][-1]))
        t0 = time.time()
        S["zad"] = {"nazwa": t["nazwa"], "od": t["klatki"][0], "do": t["klatki"][-1], "gotowe": 0, "razem": len(t["klatki"]), "start": t0}
        try:
            if not LOKALNY:
                pobierz(t)
            if S["stop"].is_set():
                raise Przerwane()
            renderuj(t)
            S["klatek"] += len(t["klatki"])
            mow("Gotowe w %.0f s" % (time.time() - t0))
        except Przerwane:
            mow("Przerwane, klatki przejmie inny komputer")
        except Exception as e:
            log = str(e)
            mow("BŁĄD: " + log[-1500:])
        if not S["stop"].is_set():
            try:
                uparcie(pytaj, "POST", "koniec", json.dumps({"task": t["id"], "log": log}).encode())
            except (OSError, Przerwane):
                pass
        S.update(task=None, zad=None, co="wstrzymany na tym komputerze" if S["pauza"] else "czekam na zadanie")
        S["wolny"] = True


if __name__ == "__main__":
    main()
