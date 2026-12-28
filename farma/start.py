"""Działa w Blenderze przed właściwym skryptem: poprawia ścieżki z mastera i wybiera kartę graficzną."""
import os
import bpy
from bpy.app.handlers import persistent

STARY, NOWY = os.environ["FARMA_STARY"], os.environ["FARMA_NOWY"]
TRYB = os.environ.get("FARMA_GPU", "auto")


def norm(p):
    return p.replace("\\", "/").rstrip("/")


if norm(STARY).lower() != norm(NOWY).lower():
    s = norm(STARY).lower() + "/"
    for zbior in ("libraries", "images", "volumes", "cache_files", "movieclips", "sounds", "fonts"):
        for x in getattr(bpy.data, zbior):
            p = norm(x.filepath)
            if p.lower().startswith(s) and not getattr(x, "packed_file", None):
                x.filepath = os.path.join(NOWY, *p[len(s):].split("/"))
                if zbior == "libraries":
                    x.reload()


def wybierz():
    """Zwraca nazwę użytego trybu albo None, gdy nie ma karty."""
    pr = bpy.context.preferences.addons["cycles"].preferences
    for t in ("OPTIX", "CUDA", "HIP", "ONEAPI") if TRYB == "auto" else (TRYB,):
        try:
            pr.compute_device_type = t
        except TypeError:                  # ta wersja Blendera nie zna tego trybu
            continue
        pr.get_devices()
        karty = [d for d in pr.devices if d.type == t]
        if karty:
            for d in pr.devices:
                d.use = d.type == t
            return t
    return None


@persistent
def przed_renderem(sc, *_):
    """Tuż przed renderem, więc wygrywa z tym, co ustawił skrypt sceny."""
    if sc.render.engine != "CYCLES":
        return
    if TRYB == "CPU":
        sc.cycles.device = "CPU"
        return
    t = wybierz()
    if t is None:                          # lepiej zgłosić błąd niż po cichu liczyć godzinami na procesorze
        print("BRAK KARTY dla trybu %s. Zaktualizuj sterownik albo zmień tryb w panelu." % TRYB, flush=True)
        os._exit(3)
    sc.cycles.device = "GPU"


bpy.app.handlers.render_init.append(przed_renderem)
