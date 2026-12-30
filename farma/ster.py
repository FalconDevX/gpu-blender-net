#!/usr/bin/env python3
"""Sterowanie farmą z wiersza poleceń, zrobione dla Claude'a. Rozmawia z masterem przez pliki w folderze dane/,
więc działa też z zewnątrz, gdy widać tylko folder (bez sieci). Master musi być włączony.

  ster.py stan [--json]                         komputery, temperatury, zadania
  ster.py presety                               gotowe zadania z folderu zadania/
  ster.py dodaj PRESET|plik.blend [--klatki 1-240] [--W 1920 --H 1080] [--paczka 5] [--probki 64] [--format PNG|EXR]
  ster.py pauza|wznow|gora|usun ZADANIE         ZADANIE: id albo początek nazwy; usun nie kasuje klatek z dysku
  ster.py slave NAZWA [--wlacz|--wylacz] [--gpu auto|OPTIX|CUDA|HIP|ONEAPI|CPU] [--zadanie ZADANIE|wszystkie]
  ster.py lokalny tak|nie                       czy główny komputer też renderuje
  ster.py czekaj ZADANIE [--sekundy 150]        czeka na koniec; kod wyjścia 0 gotowe, 2 jeszcze trwa, 1 błąd
  ster.py bledy                                 pełne komunikaty błędów
"""
import argparse, json, os, sys, time, uuid

DANE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dane")


def stan():
    for i in range(10):                    # master podmienia ten plik co 2 s
        try:
            with open(os.path.join(DANE, "status.json"), encoding="utf-8") as f:
                d = json.load(f)
            break
        except FileNotFoundError:
            sys.exit("Master jeszcze nigdy nie działał. Trzeba uruchomić master.bat na głównym komputerze.")
        except (ValueError, OSError):
            time.sleep(.2)
    else:
        sys.exit("Nie mogę odczytać dane/status.json")
    stare = time.time() - d["czas"]
    if stare > 30:
        sys.exit("Master nie działa (ostatni znak %d min temu). Trzeba uruchomić master.bat na głównym komputerze." % (stare / 60))
    return d


def wyslij(**d):
    stan()
    n = uuid.uuid4().hex + ".json"
    p, o = os.path.join(DANE, "polecenia", n), os.path.join(DANE, "odpowiedzi", n)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.rename(p + ".tmp", p)
    kon = time.time() + 20
    while time.time() < kon:
        time.sleep(.3)
        try:
            with open(o, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        if "blad" in r:
            sys.exit("Master odmówił: " + r["blad"])
        return r["ok"]
    sys.exit("Master nie odpowiedział w 20 s. Sprawdź stan, zanim powtórzysz polecenie.")


def znajdz(lista, co, rodzaj):
    t = co.lower()
    for test in (lambda x: x["id"] == co, lambda x: x["nazwa"].lower() == t, lambda x: x["id"].startswith(co) or x["nazwa"].lower().startswith(t)):
        w = [x for x in lista if test(x)]
        if len(w) == 1:
            return w[0]
        if w:
            sys.exit("Pasuje kilka (%s), podaj id: %s" % (rodzaj, ", ".join(x["id"] + " " + x["nazwa"] for x in w)))
    sys.exit("Nie ma takiego (%s): %s. Jest: %s" % (rodzaj, co, ", ".join(x["id"] + " " + x["nazwa"] for x in lista) or "nic"))


def linia_zadania(z):
    r = "%s  %s: %s, %d/%d klatek" % (z["id"], z["nazwa"], z["stan"], z["gotowe"], z["razem"])
    for k, t in (("teraz", "liczy się %s"), ("czeka", "%s czeka na dane"), ("bledne", "%s nieudanych")):
        if z[k]:
            r += ", " + t % z[k]
    if z["zostalo"] is not None:
        r += ", zostało ok. %d min" % round(z["zostalo"] / 60)
    return r


def pokaz(d):
    if d["publiczny"]:
        print("Slave przez internet: %s   hasło: %s" % (d["publiczny"], d["haslo"]))
    dom = d["adresy"][1 if d["publiczny"] else 0:]
    print("Link w domowej sieci: " + (dom[0] if dom else "brak"))
    if d["internet"]:
        print("Internet (VPS): " + d["internet"])
    print("Główny komputer renderuje: " + ("tak" if d["lokalny"] else "nie"))
    print("\nKOMPUTERY" if d["slave"] else "\nKOMPUTERY: żaden się nie podłączył od startu mastera")
    for s in d["slave"]:
        print("%s  %s%s: %s%s" % (s["id"][:6], s["nazwa"], " (główny)" if s["lokalny"] else "", s["co"] if s["zyje"] else "NIE ODPOWIADA", "" if s["ust"]["wl"] else " [wyłączony]"))
        p = s["pom"]
        for k in p["karty"]:
            print("        %s: obciążenie %s%%, %s°C, pamięć %s/%s MB, %s W" % (k["nazwa"], k["obc"], k["temp"], k["pam"], k["pam_max"], k["moc"]))
        if not p["karty"]:
            print("        karta: %s (bez odczytów)" % (", ".join(s["karty"]) or "nie znaleziono"))
        print("        procesor %s%%, RAM %s/%s GB, policzone klatki %d, %s s/klatkę, karta: %s, zadanie: %s" % (p["cpu"], p["ram"], p["ram_max"], s["klatek"], s["sek_na_klatke"], s["ust"]["gpu"], s["ust"]["zadanie"] or "wszystkie"))
        if s["powod"]:
            print("        PROBLEM: " + s["powod"][:300])
    print("\nZADANIA" if d["zadania"] else "\nZADANIA: brak")
    for z in d["zadania"]:
        print(linia_zadania(z) + "\n        wyniki: " + z["gdzie"])
        for t in (z["uwaga"], z["blad"] if z["stan"] != "gotowe" else ""):
            if t:
                print("        PROBLEM: " + t[:300])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="c", required=True)
    s.add_parser("stan").add_argument("--json", action="store_true")
    s.add_parser("presety")
    s.add_parser("bledy")
    q = s.add_parser("dodaj")
    q.add_argument("co")
    for o in ("klatki", "W", "H", "paczka", "probki"):
        q.add_argument("--" + o)
    q.add_argument("--format", choices=("PNG", "EXR"))
    for c in ("pauza", "wznow", "gora", "usun", "czekaj"):
        q = s.add_parser(c)
        q.add_argument("zadanie")
        if c == "czekaj":
            q.add_argument("--sekundy", type=int, default=150)
    q = s.add_parser("slave")
    q.add_argument("nazwa")
    g = q.add_mutually_exclusive_group()
    g.add_argument("--wlacz", action="store_true")
    g.add_argument("--wylacz", action="store_true")
    q.add_argument("--gpu", choices=("auto", "OPTIX", "CUDA", "HIP", "ONEAPI", "CPU"))
    q.add_argument("--zadanie")
    s.add_parser("lokalny").add_argument("wl", choices=("tak", "nie"))
    a = p.parse_args()

    d = stan()
    if a.c == "stan":
        print(json.dumps(d, ensure_ascii=False, indent=1)) if a.json else pokaz(d)
    elif a.c == "presety":
        for k, x in d["presety"].items():
            print("%s: %s, klatki %s, %sx%s, paczka %s" % (k, x["nazwa"], x["klatki"], x["W"], x["H"], x["paczka"]))
    elif a.c == "bledy":
        for x in d["slave"]:
            if x["powod"]:
                print("== %s\n%s\n" % (x["nazwa"], x["powod"]))
        for z in d["zadania"]:
            if z["blad"]:
                print("== zadanie %s (%s)\n%s\n" % (z["nazwa"], z["stan"], z["blad"]))
    elif a.c == "dodaj":
        b = {k: v for k in ("klatki", "W", "H", "paczka", "probki", "format") if (v := getattr(a, k))}
        if a.co not in d["presety"] and not a.co.lower().endswith(".blend"):
            sys.exit("Nie ma presetu %s. Są: %s. Albo podaj plik .blend względem folderu projektu." % (a.co, ", ".join(d["presety"])))
        b["preset" if a.co in d["presety"] else "blend"] = a.co if a.co in d["presety"] else a.co.replace("\\", "/")
        print("Dodane, id zadania: " + wyslij(akcja="dodaj", **b)["id"])
    elif a.c in ("pauza", "wznow", "gora", "usun"):
        z = znajdz(d["zadania"], a.zadanie, "zadanie")
        wyslij(akcja=a.c, id=z["id"])
        print("OK: %s %s" % (a.c, z["nazwa"]))
    elif a.c == "slave":
        x = znajdz(d["slave"], a.nazwa, "komputer")
        b = {}
        if a.wlacz or a.wylacz:
            b["wl"] = a.wlacz
        if a.gpu:
            b["gpu"] = a.gpu
        if a.zadanie:
            b["zadanie"] = "" if a.zadanie == "wszystkie" else znajdz(d["zadania"], a.zadanie, "zadanie")["id"]
        if not b:
            sys.exit("Podaj, co zmienić: --wlacz, --wylacz, --gpu albo --zadanie")
        wyslij(akcja="slave", id=x["id"], **b)
        print("OK: " + x["nazwa"])
    elif a.c == "lokalny":
        wyslij(akcja="lokalny", wl=a.wl == "tak")
        print("OK")
    elif a.c == "czekaj":
        i, kon = znajdz(d["zadania"], a.zadanie, "zadanie")["id"], time.time() + a.sekundy
        while True:
            z = next((z for z in stan()["zadania"] if z["id"] == i), None)
            if not z:
                sys.exit("Zadanie zniknęło z listy")
            if z["stan"] in ("gotowe", "blad", "pauza") or z["bledne"] + z["gotowe"] >= z["razem"] > 0 or time.time() > kon:
                print(linia_zadania(z))
                sys.exit(0 if z["stan"] == "gotowe" else 1 if z["stan"] in ("blad", "pauza") or z["bledne"] else 2)
            time.sleep(3)


if __name__ == "__main__":
    main()
