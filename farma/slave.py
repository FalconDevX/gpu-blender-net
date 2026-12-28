"""Slave: pyta mastera o klatki, pobiera pliki, uruchamia Blendera, odsyła wyniki. Uruchamia go slave.bat."""
import collections, json, os, shutil, socket, subprocess, sys, threading, time, uuid
import http.client as hc
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

URL = urlparse(sys.argv[1])
KLUCZ = URL.path.strip("/")
LOKALNY = "--lokalny" in sys.argv
if LOKALNY:
    BLENDER, ROOT, BAZA = sys.argv[3:6]
else:
    BLENDER, BAZA = sys.argv[2:4]
    ROOT = os.path.join(BAZA, "projekt")
KOD = os.path.dirname(os.path.abspath(__file__))
UKRYJ = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NVSMI = shutil.which("nvidia-smi")

S = {"task": None, "co": "czekam na zadanie", "stop": threading.Event(), "gpu_tryb": "auto", "proc": None, "wolny": False, "nowy": None, "kod": None}
POBUDKA = threading.Event()


class Przerwane(Exception):
    pass


def pytaj(m, co, body=None, n=None, na=None, timeout=60):
    """Jedno zapytanie do mastera. na=ścieżka: zapisz odpowiedź do pliku."""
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


def obciazenie():
    if not NVSMI:
        return ""
    try:
        w = subprocess.run([NVSMI, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, creationflags=UKRYJ).stdout.strip().splitlines()
        return " | ".join("GPU %s%%, pamięć %.1f/%.0f GB, %s°C" % (a, int(b) / 1024, int(c) / 1024, t) for a, b, c, t in (x.split(", ") for x in w))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def identyfikator():
    p = os.path.join(BAZA, "id_lokalny.txt" if LOKALNY else "id.txt")
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(uuid.uuid4().hex)
    with open(p) as f:
        return f.read().strip()


def puls():
    ja = {"id": identyfikator(), "nazwa": socket.gethostname(), "karty": karty(), "lokalny": LOKALNY}
    jest = None
    while True:
        wolny, task = S["wolny"], S["task"]
        try:
            o = json.loads(pytaj("POST", "stan", json.dumps({**ja, "gpu": obciazenie(), "co": S["co"], "task": task, "wolny": wolny}).encode(), timeout=20))
            if jest is not True:
                print("Połączono z masterem. Czekam na zadania.", flush=True)
                jest = True
            S["gpu_tryb"] = o["gpu"]
            S["kod"] = S["kod"] or o["kod"]
            if o["stop"] and task == S["task"]:
                przerwij()
            if wolny:
                if o["kod"] != S["kod"]:   # master ma nowszy program: slave.bat pobierze go i ruszy od nowa
                    os._exit(0)
                S["co"] = "czekam na zadanie" if o["wl"] else "wyłączony przez mastera"
                if o["task"]:
                    S.update(task=o["task"]["id"], wolny=False, nowy=o["task"])
                    S["stop"].clear()
                    POBUDKA.set()
        except (OSError, Przerwane) as e:
            if jest is not False:
                print("Nie widzę mastera, próbuję dalej... (%s)" % e, flush=True)
                jest = False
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
        print("Pobieram %d plików, %.2f GB" % (len(brak), ile / 1e9), flush=True)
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


def nie_usypiaj():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # tylko dopóki ten program działa


def main():
    zamek = socket.socket()                # jeden slave na komputer
    try:
        zamek.bind(("127.0.0.1", 8767 if LOKALNY else 8766))
    except OSError:
        print("Slave już działa w innym oknie.")
        time.sleep(5)
        sys.exit(9)
    os.makedirs(ROOT, exist_ok=True)
    nie_usypiaj()
    S["wolny"] = True
    threading.Thread(target=puls, daemon=True).start()
    while True:
        while not POBUDKA.wait(1):         # krótko, żeby Ctrl+C działało
            pass
        POBUDKA.clear()
        t, log = S["nowy"], ""
        print("%s  %s, klatki %d-%d" % (time.strftime("%H:%M"), t["nazwa"], t["klatki"][0], t["klatki"][-1]), flush=True)
        t0 = time.time()
        try:
            if not LOKALNY:
                pobierz(t)
            if S["stop"].is_set():
                raise Przerwane()
            renderuj(t)
            print("       gotowe w %.0f s" % (time.time() - t0), flush=True)
        except Przerwane:
            print("       przerwane przez mastera", flush=True)
        except Exception as e:
            log = str(e)
            print("       BŁĄD: " + log[-1500:], flush=True)
        if not S["stop"].is_set():
            try:
                uparcie(pytaj, "POST", "koniec", json.dumps({"task": t["id"], "log": log}).encode())
            except (OSError, Przerwane):
                pass
        S.update(task=None, co="czekam na zadanie")
        S["wolny"] = True


if __name__ == "__main__":
    main()
