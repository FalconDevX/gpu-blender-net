"""Master: rozdaje klatki, wysyła pliki, zbiera wyniki. Uruchamia go master.bat. Tylko biblioteka standardowa."""
import glob, hashlib, json, os, re, secrets, shutil, socket, subprocess, sys, tempfile, threading, time, webbrowser, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

KOD = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(KOD)
DANE = os.path.join(REPO, "dane")          # stan i paczka z Blenderem, poza gitem
CISZA = 60                                 # po tylu sekundach bez znaku życia klatki wracają do kolejki
PROBY = 4                                  # tyle razy próbujemy policzyć klatkę
WYSYLANE = ("slave.py", "start.py", "render.py", "okno.html")
WIN = os.name == "nt"

LOCK = threading.RLock()
SLAVE, TASKI, CZASY = {}, {}, {}           # żyją tylko w pamięci; CZASY: (slave, zadanie) -> sekundy na klatkę
CFG, STAN = {}, {}


# ---------- pomocnicze ----------
def wczytaj_json(p, domyslnie=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return domyslnie


def zapisz_json(p, d):
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    for i in range(20):
        try:
            return os.replace(p + ".tmp", p)
        except PermissionError:            # Windows: ktoś właśnie czyta ten plik
            if i == 19:
                raise
            time.sleep(.05)


def zapisz_stan():
    with LOCK:
        zapisz_json(os.path.join(DANE, "stan.json"), STAN)


def wstaw(wzor, **k):
    """{f} klatka, {f:4} klatka z zerami, {f-240} przesunięcie; {a} {b} {s} zakres; {W} {H} rozmiar"""
    def z(m):
        v = k[m[1]]
        if m[2]:
            v += int(m[2])
        return str(v).zfill(int(m[3] or 0))
    return re.sub(r"\{([a-zA-Z])([+-]\d+)?(?::(\d+))?\}", z, wzor)


def klatki_z_tekstu(t):
    wynik = set()
    for cz in t.replace(" ", "").split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+)(?::(\d+))?)?", cz)
        if not m:
            raise ValueError("Klatki wpisz tak: 1-740 albo 1-740:2 albo 5,8,12")
        a, b, s = int(m[1]), int(m[2] or m[1]), int(m[3] or 1)
        if s < 1 or b < a or b - a > 200000:
            raise ValueError("Zły zakres klatek: " + cz)
        wynik.update(range(a, b + 1, s))
    return sorted(wynik)


def w_projekcie(rel):
    """Ścieżka w projekcie. Odrzuca wszystko, co wychodzi poza folder."""
    root = os.path.realpath(CFG["projekt"])
    p = os.path.realpath(os.path.join(root, rel))
    if p != root and not p.startswith(root + os.sep):
        raise ValueError("Plik poza folderem projektu: " + rel)
    return p


def rel(p):
    return os.path.relpath(p, os.path.realpath(CFG["projekt"])).replace("\\", "/")


def adresy():
    ip = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))        # nic nie wysyła, tylko wybiera kartę sieciową
        ip.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        ip += [x for x in socket.gethostbyname_ex(socket.gethostname())[2] if x not in ip]
    except OSError:
        pass
    ip = [x for x in ip if not x.startswith(("127.", "169.254."))]
    return sorted(ip, key=lambda x: not x.startswith("192.168."))      # domowa sieć przed adresem z VPN


def wersja_kodu():
    h = hashlib.sha256()
    for n in WYSYLANE:
        with open(os.path.join(KOD, n), "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:12]


# ---------- Blender: kopia przenośna dla slave ----------
def przygotuj_blendera():
    exe = os.path.join(CFG["blender"], "blender.exe" if WIN else "blender")
    if not os.path.exists(exe):
        sys.exit("Nie widzę Blendera: %s\nPopraw \"blender\" w pliku ustawienia.json." % exe)
    st = os.stat(exe)
    ver = re.sub(r"[^\w.-]+", "-", os.path.basename(CFG["blender"])) + "-" + hashlib.sha256(("%d %d" % (st.st_size, int(st.st_mtime))).encode()).hexdigest()[:6]
    CFG.update(exe=exe, wersja=ver, zip=os.path.join(DANE, ver + ".zip"), zip_gotowy=False)

    def pakuj():
        if not os.path.exists(CFG["zip"]):
            print("Pakuję Blendera dla innych komputerów (tylko za pierwszym razem)...", flush=True)
            tmp = CFG["zip"] + ".tmp"
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                for d, _, pl in os.walk(CFG["blender"]):
                    for n in pl:
                        p = os.path.join(d, n)
                        z.write(p, "blender/" + os.path.relpath(p, CFG["blender"]).replace("\\", "/"))
            os.replace(tmp, CFG["zip"])
        CFG["zip_gotowy"] = True
        print("Blender dla innych komputerów gotowy.", flush=True)
    threading.Thread(target=pakuj, daemon=True).start()


# ---------- zadania ----------
def presety():
    out = {}
    for p in sorted(glob.glob(os.path.join(REPO, "zadania", "*.json"))):
        try:
            out[os.path.basename(p)[:-5]] = wczytaj_json(p)
        except ValueError as e:
            print("Zły plik zadania %s: %s" % (p, e), flush=True)
    return out


def nowe_zadanie(d):
    j = {"id": secrets.token_hex(4), "stan": "aktywne", "blad": "", "proby": {}, "dodano": time.time()}
    if d.get("preset"):
        p = presety()[d["preset"]]
        j.update({k: p.get(k) for k in ("nazwa", "blend", "skrypt")})
        j.update(folder=p.get("folder", ""), argumenty=p.get("argumenty", []), env=p.get("env", {}), pliki=p.get("pliki", []),
                 pliki_klatki=p.get("pliki_klatki", []), wyniki=p["wyniki"], W=int(d.get("W") or p.get("W", 1920)), H=int(d.get("H") or p.get("H", 1080)),
                 paczka=int(d.get("paczka") or p.get("paczka", 5)), klatki=klatki_z_tekstu(d.get("klatki") or p["klatki"]))
    else:
        b = w_projekcie(d["blend"].strip().strip('"'))
        if not (b.endswith(".blend") and os.path.isfile(b)):
            raise ValueError("Nie ma takiego pliku .blend: " + b)
        ext = "exr" if d.get("format") == "EXR" else "png"
        n = os.path.basename(b)[:-6]
        j.update(nazwa=n, folder=rel(os.path.dirname(b)), blend=os.path.basename(b), skrypt=None, env={}, pliki=[], pliki_klatki=[],
                 wyniki=["farma_wyniki/%s_%s/{f:4}.%s" % (n, time.strftime("%m%d_%H%M%S"), ext)], W=int(d.get("W") or 0), H=int(d.get("H") or 0),
                 probki=int(d.get("probki") or 0), paczka=int(d.get("paczka") or 5), klatki=klatki_z_tekstu(d["klatki"]) if d.get("klatki") else [], stan="sprawdzam")
        threading.Thread(target=skanuj, args=(j,), daemon=True).start()
    if j["paczka"] < 1 or j["W"] < 0 or j["H"] < 0:
        raise ValueError("Zły rozmiar albo paczka")
    with LOCK:
        STAN["zadania"].append(j)
        zapisz_stan()
    return {"id": j["id"]}


def skanuj(j):
    """Pyta Blendera, jakich plików potrzebuje scena i ile ma klatek."""
    fd, wy = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        b = w_projekcie(os.path.join(j["folder"], j["blend"]))
        r = subprocess.run([CFG["exe"], "-b", b, "--python-exit-code", "1", "-P", os.path.join(KOD, "skan.py"), "--", wy], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
        if r.returncode:
            raise RuntimeError(r.stdout.decode("utf-8", "replace")[-800:])
        s = wczytaj_json(wy)
        root, ok, poza = os.path.realpath(CFG["projekt"]), [], []
        for p in s["pliki"]:
            q = os.path.realpath(p)
            (ok if q.startswith(root + os.sep) else poza).append(q)
        with LOCK:
            j["pliki_stale"] = [rel(p) for p in ok]
            j["klatki"] = j["klatki"] or list(range(s["od"], s["do"] + 1, s["krok"]))
            if s["brak"]:
                j["uwaga"] = "Brakuje na dysku: " + ", ".join(s["brak"][:3])
            if poza:
                j.update(stan="blad", blad="Scena używa plików spoza folderu projektu. Przenieś je albo spakuj do .blend (File > External Data > Pack Resources): " + ", ".join(poza[:3]))
            else:
                j["stan"] = "aktywne"
    except Exception as e:
        with LOCK:
            j.update(stan="blad", blad="Nie udało się sprawdzić pliku: %s" % e)
    finally:
        os.remove(wy)
        zapisz_stan()


def wyniki_klatki(j, f):
    return [os.path.normpath(os.path.join(j["folder"], wstaw(w, f=f))).replace("\\", "/") for w in j["wyniki"]]


GOTOWE = {}                                # id zadania -> zbiór gotowych klatek


def gotowa(j, f):
    for r in wyniki_klatki(j, f):
        p = w_projekcie(r)
        if not (os.path.isfile(p) and os.path.getsize(p) > 0):
            return False
    return True


def gotowe(j):
    if j["id"] not in GOTOWE:
        GOTOWE[j["id"]] = {f for f in j["klatki"] if gotowa(j, f)}
    return GOTOWE[j["id"]]


def bledne(j):
    return {int(f) for f, n in j["proby"].items() if n >= PROBY} - gotowe(j)


def ma_dane(j, f):
    """Wzory z ! na początku są konieczne: bez tych plików klatka czeka, zamiast wyjść z brakami."""
    return all(os.path.isfile(w_projekcie(os.path.join(j["folder"], wstaw(w[1:], f=f)))) for w in j["pliki_klatki"] if w[0] == "!")


def przydziel(s):
    """Następna paczka klatek dla komputera s albo None."""
    for j in STAN["zadania"]:
        if j["stan"] != "aktywne" or s["ust"]["zadanie"] not in ("", j["id"]):
            continue
        zajete = {f for t in TASKI.values() if t["zad"] == j["id"] for f in t["klatki"]}
        wolne = [f for f in j["klatki"] if f not in gotowe(j) and f not in zajete and j["proby"].get(str(f), 0) < PROBY and ma_dane(j, f)]
        if not wolne:
            continue
        pk, krok = wolne[:1], None
        for f in wolne[1:j["paczka"]]:     # zakres a-b:krok musi być równy
            if krok is None:
                krok = f - pk[0]
            if f - pk[-1] != krok:
                break
            pk.append(f)
        t = {"id": secrets.token_hex(6), "zad": j["id"], "slave": s["id"], "klatki": pk, "krok": krok or 1, "start": time.time()}
        t["pliki"] = lista_plikow(j, pk)
        t["wyniki"] = [r for f in pk for r in wyniki_klatki(j, f)]
        TASKI[t["id"]] = t
        return t
    return None


def lista_plikow(j, kl):
    wz = [w for w in j["pliki"]] + [wstaw(w.lstrip("!"), f=f) for w in j["pliki_klatki"] for f in kl]
    r = {rel(q) for w in wz for q in glob.glob(w_projekcie(os.path.join(j["folder"], w)))} | set(j.get("pliki_stale", []))
    if j["blend"]:
        r.add(rel(w_projekcie(os.path.join(j["folder"], j["blend"]))))
    out = []
    for x in sorted(r):
        p = w_projekcie(x)
        if os.path.isfile(p):
            st = os.stat(p)
            out.append([x, st.st_size, int(st.st_mtime)])
    return out


def opis_taska(t):
    """To dostaje slave. <ROOT> i <KOD> zamienia na swoje foldery."""
    j = zadanie(t["zad"])
    k = dict(a=t["klatki"][0], b=t["klatki"][-1], s=t["krok"], f=t["klatki"][0], W=j["W"], H=j["H"])
    fol = "<ROOT>/" + j["folder"]
    cmd = ["-b"] + ([fol + "/" + j["blend"]] if j["blend"] else ["--factory-startup"]) + ["--python-exit-code", "1", "-P", "<KOD>/start.py"]
    if j["skrypt"]:
        cmd += ["-P", fol + "/" + j["skrypt"], "--"] + [wstaw(x, **k) for x in j["argumenty"]]
    else:
        cmd += ["-P", "<KOD>/render.py", "--", str(k["a"]), str(k["b"]), str(k["s"]), fol + "/" + j["wyniki"][0], str(j["W"]), str(j["H"]), str(j.get("probki", 0))]
    return {"id": t["id"], "nazwa": j["nazwa"], "klatki": t["klatki"], "cmd": cmd, "env": j["env"], "folder": j["folder"], "wyniki": t["wyniki"], "root": os.path.realpath(CFG["projekt"])}


def zadanie(i):
    return next((j for j in STAN["zadania"] if j["id"] == i), None)


def zwolnij(t, liczyc):
    """Kończy paczkę; liczyc=True dolicza nieudaną próbę klatkom, których nie ma."""
    TASKI.pop(t["id"], None)
    j = zadanie(t["zad"])
    if not j:
        return []
    brak = []
    for f in t["klatki"]:
        if gotowa(j, f):
            gotowe(j).add(f)
        else:
            brak.append(f)
            if liczyc:
                j["proby"][str(f)] = j["proby"].get(str(f), 0) + 1
    if j["stan"] == "aktywne" and len(gotowe(j)) == len(j["klatki"]):
        j["stan"] = "gotowe"
        print("GOTOWE: " + j["nazwa"], flush=True)
    zapisz_stan()
    return brak


def straznik():
    while True:
        time.sleep(5)
        with LOCK:
            for s in SLAVE.values():
                if time.time() - s["znak"] > CISZA:
                    for t in [t for t in TASKI.values() if t["slave"] == s["id"]]:
                        print("%s zamilkł, klatki wracają do kolejki" % s["nazwa"], flush=True)
                        zwolnij(t, False)


# ---------- API dla slave ----------
def czyste_pomiary(d):
    """Z tego, co przysłał slave, bierzemy tylko znane pola i liczby."""
    li = lambda x: x if isinstance(x, (int, float)) else None
    d = d if isinstance(d, dict) else {}
    k = [{"nazwa": str(x.get("nazwa", ""))[:80], **{n: li(x.get(n)) for n in ("obc", "temp", "pam", "pam_max", "moc")}} for x in d.get("karty", [])[:8]]
    return {"karty": k, **{n: li(d.get(n)) for n in ("cpu", "ram", "ram_max")}}


def api_stan(d):
    i = str(d["id"])[:40]
    if d.get("wychodze"):                  # ktoś kliknął Zakończ w oknie slave
        for t in [t for t in TASKI.values() if t["slave"] == i]:
            zwolnij(t, False)
        SLAVE.pop(i, None)
        return {}
    s = SLAVE.setdefault(i, {"id": i, "zle": 0, "powod": "", "klatek": 0})
    s["ust"] = STAN["slave"].setdefault(i, {"wl": True, "gpu": "auto", "zadanie": ""})
    s["ust"]["nazwa"] = s["nazwa"] = str(d.get("nazwa", i))[:60]
    s.update(znak=time.time(), karty=[str(x)[:80] for x in d.get("karty", [])][:8], pom=czyste_pomiary(d.get("pom")), co=str(d.get("co", ""))[:300], lokalny=bool(d.get("lokalny")))
    moj = d.get("task")
    s["pauza"] = bool(d.get("pauza"))
    if not s["ust"]["wl"] or s["pauza"]:   # wyłączony tu albo wstrzymany na miejscu: slave przerywa, klatki wracają
        for t in [t for t in TASKI.values() if t["slave"] == i]:
            zwolnij(t, False)
    odp = {"wl": s["ust"]["wl"], "gpu": s["ust"]["gpu"], "kod": CFG["kod"], "stop": bool(moj) and moj not in TASKI, "task": None}
    if s["ust"]["wl"] and not s["pauza"] and not moj and d.get("wolny"):
        for t in [t for t in TASKI.values() if t["slave"] == i]:      # slave uruchomiony od nowa
            zwolnij(t, False)
        t = przydziel(s)
        if t:
            odp["task"] = opis_taska(t)
    return odp


def api_koniec(d):
    t = TASKI.get(d["task"])
    if not t:
        return {}
    s, j = SLAVE.get(t["slave"]), zadanie(t["zad"])
    brak = zwolnij(t, True)
    if not brak:
        CZASY[t["slave"], t["zad"]] = (time.time() - t["start"]) / len(t["klatki"])
    if s:
        s["klatek"] += len(t["klatki"]) - len(brak)
        s["zle"] = s["zle"] + 1 if brak else 0
        if brak:
            s["powod"] = str(d.get("log", ""))[-3000:]
            if j:
                j["blad"] = "%s, klatki %s: %s" % (s["nazwa"], brak[:5], s["powod"][-600:])
            if j:
                j["zle_na"] = sorted(set(j.get("zle_na", [])) | {s["id"]})
            if s["zle"] >= 2:              # nie marnujmy dalej klatek: winne jest zadanie albo ten komputer
                s["zle"] = 0
                if j and (s["klatek"] or len(j["zle_na"]) > 1):
                    if j["stan"] == "aktywne":
                        j["stan"] = "blad"
                else:
                    s["ust"]["wl"] = False
                    s["powod"] = "Wyłączony po 2 błędach z rzędu. " + s["powod"]
        elif j:
            j["zle_na"] = []
            zapisz_stan()
    return {}


# ---------- internet: tunel SSH do VPS ----------
TUNEL = {"stan": "", "p": None}


def linki():
    a = ["http://%s:%d" % (x, CFG["port"]) for x in adresy()]
    return ["%s/%s" % (x, STAN["klucz"]) for x in ([CFG["publiczny"]] if CFG["publiczny"] else []) + a]


def tunel():
    """Legion sam łączy się z VPS, więc nie trzeba otwierać portów w routerze ani w zaporze."""
    port = "127.0.0.1:%d:127.0.0.1:%d" % (CFG["port_vps"], CFG["port"])
    cmd = ["ssh", "-N", "-T", "-R", port, "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "-o", "ConnectTimeout=15"]
    if CFG["klucz_ssh"]:
        cmd += ["-i", CFG["klucz_ssh"], "-o", "IdentitiesOnly=yes"]
    while True:
        TUNEL["stan"] = "łączę z VPS"
        try:
            p = TUNEL["p"] = subprocess.Popen(cmd + [CFG["tunel"]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                p.wait(8)                  # zły klucz albo adres kończy się szybko
            except subprocess.TimeoutExpired:
                TUNEL["stan"] = "połączony"
                print("Tunel do VPS działa: " + CFG["publiczny"], flush=True)
            blad = p.stderr.read().decode("utf-8", "replace").strip()[-300:]
            p.wait()
        except OSError as e:
            blad = str(e)
        TUNEL["stan"] = "rozłączony: " + (blad or "bez komunikatu")
        print("Tunel do VPS " + TUNEL["stan"], flush=True)
        time.sleep(15)


# ---------- API panelu ----------
def zostalo(j):
    """Szacowane sekundy do końca, z tempa komputerów, które to zadanie już liczyły."""
    if j["stan"] != "aktywne":
        return None
    tempo = sum(1 / c for (i, z), c in CZASY.items() if z == j["id"] and c > 0 and i in SLAVE and SLAVE[i]["ust"]["wl"] and not SLAVE[i]["pauza"] and SLAVE[i]["ust"]["zadanie"] in ("", z) and time.time() - SLAVE[i]["znak"] < 20)
    return round((len(j["klatki"]) - len(gotowe(j))) / tempo) if tempo else None


LOKALNY = {"p": None}


def lokalny(wl):
    p = LOKALNY["p"]
    if wl and (not p or p.poll() is not None):
        LOKALNY["p"] = subprocess.Popen([sys.executable, os.path.join(KOD, "slave.py"), "http://127.0.0.1:%d/%s" % (CFG["port"], STAN["klucz"]), "--lokalny", CFG["exe"], CFG["projekt"], DANE])
    STAN["lokalny"] = wl
    zapisz_stan()


def api_panel():
    teraz = time.time()
    zad = []
    for j in STAN["zadania"]:
        g = len(gotowe(j)) if j["klatki"] else 0
        czeka = sum(not ma_dane(j, f) for f in j["klatki"] if f not in gotowe(j)) if any(w[0] == "!" for w in j["pliki_klatki"]) else 0
        zad.append({"czeka": czeka, "zostalo": zostalo(j), "id": j["id"], "nazwa": j["nazwa"], "stan": j["stan"], "blad": j["blad"], "uwaga": j.get("uwaga", ""), "gotowe": g, "razem": len(j["klatki"]), "bledne": len(bledne(j)) if j["klatki"] else 0,
                    "teraz": sum(len(t["klatki"]) for t in TASKI.values() if t["zad"] == j["id"]), "gdzie": os.path.dirname(os.path.join(CFG["projekt"], j["folder"], j["wyniki"][0])).replace("/", os.sep)})
    sl = [{**{k: s[k] for k in ("id", "nazwa", "karty", "pom", "co", "klatek", "powod", "lokalny", "pauza", "ust")}, "zyje": teraz - s["znak"] < 20, "sek_na_klatke": next((round(c, 1) for (i, _), c in reversed(CZASY.items()) if i == s["id"]), None)} for s in SLAVE.values()]
    pr = {k: {x: p.get(x) for x in ("nazwa", "klatki", "W", "H", "paczka")} for k, p in presety().items()}
    return {"internet": TUNEL["stan"], "publiczny": CFG["publiczny"], "haslo": STAN.get("haslo", "") if CFG["publiczny"] else "", "adresy": linki(), "blender": CFG["wersja"], "zip": CFG["zip_gotowy"], "zadania": zad, "slave": sl, "presety": pr, "lokalny": bool(STAN.get("lokalny")), "projekt": CFG["projekt"]}


def api_akcja(d):
    a = d["akcja"]
    if a == "dodaj":
        return nowe_zadanie(d)
    elif a == "lokalny":
        lokalny(bool(d["wl"]))
        for i, u in STAN["slave"].items():
            if SLAVE.get(i, {}).get("lokalny"):
                u["wl"] = bool(d["wl"])
    elif a == "slave":
        u = STAN["slave"][d["id"]]
        if "wl" in d:
            u["wl"] = bool(d["wl"])
            if d["id"] in SLAVE:
                SLAVE[d["id"]]["powod"] = ""
        if d.get("gpu") in ("auto", "OPTIX", "CUDA", "HIP", "ONEAPI", "CPU"):
            u["gpu"] = d["gpu"]
        if "zadanie" in d:
            u["zadanie"] = str(d["zadanie"])
    else:
        j = zadanie(d["id"])
        if not j:
            raise ValueError("Nie ma już tego zadania")
        if a in ("pauza", "usun"):
            for t in [t for t in TASKI.values() if t["zad"] == j["id"]]:
                zwolnij(t, False)
        if a == "pauza":
            j["stan"] = "pauza"
        elif a == "wznow":
            if j["stan"] == "blad" and not j["skrypt"]:
                j["stan"] = "sprawdzam"
                threading.Thread(target=skanuj, args=(j,), daemon=True).start()
            else:
                j["stan"] = "aktywne"
            j.update(proby={}, blad="", zle_na=[])
            GOTOWE.pop(j["id"], None)
        elif a == "usun":                  # znika tylko z listy, klatki na dysku zostają
            STAN["zadania"].remove(j)
            for u in STAN["slave"].values():
                if u["zadanie"] == j["id"]:
                    u["zadanie"] = ""
        elif a == "gora":
            STAN["zadania"].remove(j)
            STAN["zadania"].insert(0, j)
    zapisz_stan()
    return {}


# ---------- polecenia z plików: tak steruje Claude (farma/ster.py) ----------
def polecenia():
    we, wy, st = os.path.join(DANE, "polecenia"), os.path.join(DANE, "odpowiedzi"), os.path.join(DANE, "status.json")
    os.makedirs(we, exist_ok=True)
    os.makedirs(wy, exist_ok=True)
    ost = 0
    while True:
        time.sleep(.5)
        try:
            for p in sorted(glob.glob(os.path.join(we, "*.json"))):
                n = os.path.basename(p)
                swieze = time.time() - os.path.getmtime(p) < 120      # stare polecenie nie może ruszyć po dniach
                try:
                    d = wczytaj_json(p)
                    if not swieze:
                        o = {"blad": "Polecenie było za stare"}
                    else:
                        with LOCK:
                            o = {"ok": api_akcja(d)}
                except Exception as e:
                    o = {"blad": "%s: %s" % (type(e).__name__, e)}
                os.remove(p)
                zapisz_json(os.path.join(wy, n), o)
                ost = 0
            if time.time() - ost > 2:
                with LOCK:
                    d = api_panel()
                zapisz_json(st, {"czas": time.time(), **d})
                for p in glob.glob(os.path.join(wy, "*.json")):
                    if time.time() - os.path.getmtime(p) > 3600:
                        os.remove(p)
                ost = time.time()
        except OSError:                    # plik chwilowo zajęty, na przykład przez antywirusa
            pass


# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_message(self, *_):
        pass

    def odp(self, kod, tresc=b"", typ="text/plain; charset=utf-8", **nag):
        if isinstance(tresc, (dict, list)):
            tresc, typ = json.dumps(tresc, ensure_ascii=False).encode(), "application/json"
        elif isinstance(tresc, str):
            tresc = tresc.encode()
        self.send_response(kod)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(tresc)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in nag.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(tresc)

    def plik(self, p, nazwa=None):
        with open(p, "rb") as f:
            n = os.fstat(f.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(n))
            self.end_headers()
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def json_we(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1 << 20:
            raise ValueError("Za duże")
        return json.loads(self.rfile.read(n) or b"{}")

    def obsluz(self):
        u = urlparse(self.path)
        cz = u.path.strip("/").split("/")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        host = self.headers.get("Host", "")
        m = self.command
        zdalny = bool(self.headers.get("X-Forwarded-For") or self.headers.get("X-Forwarded-Proto"))      # przyszło przez VPS
        if zdalny and not CFG["publiczny"]:
            return self.zamknij(403, "Połączenia przez internet są wyłączone")
        if zdalny and cz == [""] and m == "GET":
            return self.odp(200, STRONA_HASLA.replace("@BLAD@", ""), "text/html; charset=utf-8", X_Frame_Options="DENY")
        if zdalny and cz == ["wejdz"] and m == "POST":
            return self.haslo()
        # panel: tylko z tego komputera
        if cz[0] in ("", "panel"):
            if zdalny or self.client_address[0] != "127.0.0.1" or host.split(":")[0] not in ("localhost", "127.0.0.1"):
                time.sleep(.5)
                return self.zamknij(403, "Panel działa tylko na głównym komputerze. Tutaj wpisz cały link z panelu.")
            if cz == [""] and m == "GET":
                with open(os.path.join(KOD, "panel.html"), "rb") as f:
                    return self.odp(200, f.read(), "text/html; charset=utf-8", X_Frame_Options="DENY")
            if self.headers.get("X-Farma") != "1":      # obca strona w przeglądarce nie doda tego nagłówka
                return self.zamknij(403, "Brak zgody")
            if cz == ["panel", "stan"] and m == "GET":
                with LOCK:
                    return self.odp(200, api_panel())
            if cz == ["panel", "akcja"] and m == "POST":
                d = self.json_we()
                try:
                    with LOCK:
                        return self.odp(200, api_akcja(d))
                except (ValueError, KeyError, OSError) as e:
                    return self.odp(400, {"blad": str(e)})
            return self.zamknij(404, "Nie ma")
        # slave: tylko ze znajomością klucza
        if not secrets.compare_digest(cz[0].encode(), STAN["klucz"].encode()):
            time.sleep(1)
            return self.zamknij(403, "Zły link. Przepisz go jeszcze raz z panelu.")
        co = cz[1:]
        if m == "GET":
            if not co:
                return self.odp(200, STRONA, "text/html; charset=utf-8")
            if co == ["slave.bat"]:
                if not re.fullmatch(r"[A-Za-z0-9.-]+(:\d{1,5})?", host):
                    return self.odp(400, "Zły adres")
                adres = CFG["publiczny"] if zdalny else "http://" + host
                with open(os.path.join(KOD, "slave.bat.txt"), encoding="utf-8") as f:
                    t = f.read()
                nazwa = re.sub(r"[^A-Za-z0-9-]", "", socket.gethostname()) or "localhost"
                for a, b in (("@ADRES@", adres), ("@ADRES2@", adres if zdalny else "http://%s:%d" % (nazwa, CFG["port"])), ("@KLUCZ@", STAN["klucz"])):
                    t = t.replace(a, b)
                return self.odp(200, t.replace("\r\n", "\n").replace("\n", "\r\n"), "application/octet-stream", Content_Disposition='attachment; filename="slave.bat"')
            if co == ["wersja"]:
                return self.odp(200, CFG["wersja"]) if CFG["zip_gotowy"] else self.odp(503, "Blender jeszcze się pakuje")
            if co == ["blender.zip"]:
                return self.plik(CFG["zip"]) if CFG["zip_gotowy"] else self.odp(503, "Blender jeszcze się pakuje")
            if len(co) == 2 and co[0] == "kod" and co[1] in WYSYLANE:
                return self.plik(os.path.join(KOD, co[1]))
            if co in (["pliki"], ["plik"]):
                with LOCK:
                    t = TASKI.get(q.get("task"))
                if not t:
                    return self.odp(410, "Paczka odwołana")
                return self.odp(200, t["pliki"]) if co == ["pliki"] else self.plik(w_projekcie(t["pliki"][int(q["n"])][0]))
        if m == "POST" and co in (["stan"], ["koniec"]):
            d = self.json_we()
            with LOCK:
                return self.odp(200, api_stan(d) if co == ["stan"] else api_koniec(d))
        if m == "PUT" and co == ["wynik"]:
            return self.wynik(q)
        return self.zamknij(404, "Nie ma")

    def haslo(self):
        """Jedna próba na sekundę dla całego świata, więc hasła nie da się odgadnąć próbowaniem."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 500:
            return self.zamknij(413, "Za duże")
        h = parse_qs(self.rfile.read(n).decode("utf-8", "replace")).get("haslo", [""])[0]
        if not WEJSCIE.acquire(timeout=10):
            return self.zamknij(429, "Za dużo prób, poczekaj chwilę.")
        try:
            time.sleep(1)
        finally:
            WEJSCIE.release()
        czyste = lambda x: re.sub(r"[^a-z0-9]", "", x.lower()).encode()
        if secrets.compare_digest(czyste(h), czyste(STAN["haslo"])):
            return self.odp(303, Location="/" + STAN["klucz"])
        return self.odp(403, STRONA_HASLA.replace("@BLAD@", "Złe hasło. Spróbuj jeszcze raz."), "text/html; charset=utf-8")

    def wynik(self, q):
        with LOCK:
            t = TASKI.get(q.get("task"))
        if not t:
            return self.zamknij(410, "Paczka odwołana")
        r = t["wyniki"][int(q["n"])]       # slave podaje tylko numer, nazwę pliku zna master
        n = int(self.headers["Content-Length"])
        p = w_projekcie(r)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + "." + t["id"] + ".tmp"
        try:
            with open(tmp, "wb") as f:
                zost = n
                while zost:
                    b = self.rfile.read(min(zost, 1 << 20))
                    if not b:
                        raise ConnectionError("urwane")
                    f.write(b)
                    zost -= len(b)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        with LOCK:
            j = zadanie(t["zad"])
            if j:
                gotowe(j).update(f for f in t["klatki"] if r in wyniki_klatki(j, f) and gotowa(j, f))
        self.odp(200, "ok")

    def zamknij(self, kod, t):             # nie czytamy treści, więc połączenie trzeba zamknąć
        self.close_connection = True
        self.odp(kod, t, Connection="close")

    def do_GET(self):
        try:
            self.obsluz()
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            self.close_connection = True
            print("Błąd: %r" % e, flush=True)
            try:
                self.odp(500, "Błąd: %s" % e)
            except OSError:
                pass

    do_POST = do_PUT = do_GET


WEJSCIE = threading.Lock()


class Serwer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not WIN          # na Windows pozwalałoby to uruchomić dwa mastery naraz
    request_queue_size = 64


STRONA = """<!doctype html><html lang=pl><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Podłącz ten komputer</title>
<style>body{font:18px/1.5 system-ui;max-width:34rem;margin:12vh auto;padding:0 1rem;background:#17140f;color:#f3e9d8}a{display:inline-block;background:#e8862e;color:#17140f;font-weight:700;padding:.8rem 1.4rem;border-radius:.5rem;text-decoration:none}</style>
<h1>Podłącz ten komputer</h1><p><a href="slave.bat" id=a>Pobierz slave.bat</a><p>Kliknij pobrany plik dwa razy. Jeśli Windows ostrzeże, wybierz <b>Więcej informacji</b>, potem <b>Uruchom mimo to</b>.<p>Reszta dzieje się sama. Zostaw czarne okno otwarte.
<script>document.getElementById('a').href=location.pathname.replace(/\\/$/,'')+'/slave.bat'</script></html>"""


STRONA_HASLA = """<!doctype html><html lang=pl><meta charset=utf-8><meta name=robots content=noindex><meta name=viewport content="width=device-width"><title>Farma Blender</title>
<style>body{font:18px/1.5 system-ui;max-width:24rem;margin:16vh auto;padding:0 1rem;background:#17140f;color:#f3e9d8}input,button{font:inherit;width:100%;box-sizing:border-box;padding:.7rem 1rem;border-radius:.5rem;border:1px solid #3a3226;margin-top:.6rem}input{background:#221d16;color:#f3e9d8}button{background:#e8862e;color:#17140f;font-weight:700;cursor:pointer}p{color:#ef7b62}</style>
<h1>Farma Blender</h1><form method=post action="/wejdz"><label>Hasło z panelu mastera<input name=haslo type=password autofocus required autocomplete=current-password></label><button>Wejdź</button></form><p role=alert>@BLAD@</p></html>"""


def main():
    os.makedirs(DANE, exist_ok=True)
    c = wczytaj_json(os.path.join(REPO, "ustawienia.json"))
    CFG.update(projekt=os.path.expandvars(c["projekt"]), blender=os.path.expandvars(c["blender"]), port=int(c.get("port", 8765)), kod=wersja_kodu(),
               publiczny=c.get("publiczny", "").rstrip("/"), tunel=c.get("tunel", ""), klucz_ssh=os.path.expandvars(c.get("klucz_ssh", "")), port_vps=int(c.get("port_vps", 8765)))
    if CFG["publiczny"] and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?", CFG["publiczny"]):
        sys.exit("\"publiczny\" w ustawienia.json musi wyglądać tak: https://adres")
    if CFG["tunel"].startswith("-"):
        sys.exit("\"tunel\" w ustawienia.json musi wyglądać tak: użytkownik@adres")
    if not os.path.isdir(CFG["projekt"]):
        sys.exit("Nie widzę folderu projektu: %s\nPopraw \"projekt\" w pliku ustawienia.json." % CFG["projekt"])
    STAN.update(wczytaj_json(os.path.join(DANE, "stan.json")) or {})
    STAN.setdefault("klucz", "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8)))
    if CFG["publiczny"] and len(STAN["klucz"]) < 24:      # w internecie klucz musi być nie do zgadnięcia
        STAN["klucz"] = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(24))
    if CFG["publiczny"] and not STAN.get("haslo"):
        h = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))
        STAN["haslo"] = h[:5] + "-" + h[5:]
    STAN.setdefault("zadania", [])
    STAN.setdefault("slave", {})
    for j in STAN["zadania"]:
        if j["stan"] == "sprawdzam":
            j.update(stan="blad", blad="Master zamknął się w trakcie sprawdzania. Kliknij Wznów.")
    try:
        srv = Serwer(("0.0.0.0", CFG["port"]), H)
    except OSError:
        sys.exit("Port %d jest zajęty. Master pewnie już działa: http://localhost:%d" % (CFG["port"], CFG["port"]))
    zapisz_stan()
    przygotuj_blendera()
    threading.Thread(target=straznik, daemon=True).start()
    threading.Thread(target=polecenia, daemon=True).start()
    if CFG["tunel"]:
        threading.Thread(target=tunel, daemon=True).start()
    if STAN.get("lokalny"):
        lokalny(True)
    panel = "http://localhost:%d" % CFG["port"]
    print("\nPanel:  %s\n\nLink dla innych komputerów:" % panel)
    if CFG["publiczny"]:
        print("  %s   hasło: %s" % (CFG["publiczny"], STAN["haslo"]))
    for a in linki()[1 if CFG["publiczny"] else 0:]:
        print("  " + a)
    print("\nNie zamykaj tego okna w trakcie renderowania.\n", flush=True)
    if "--bez-przegladarki" not in sys.argv:
        webbrowser.open(panel)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for p in (LOKALNY["p"], TUNEL["p"]):
            if p:
                p.terminate()


if __name__ == "__main__":
    main()
