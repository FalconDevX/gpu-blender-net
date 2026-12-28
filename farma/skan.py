"""Zapisuje, jakich plików potrzebuje scena: skan.py -- wynik.json"""
import json, os, re, sys
import bpy

pliki, brak, foldery = set(), [], {}


def rodzenstwo(p):
    """Cała sekwencja, do której należy plik: te same litery, inne cyfry."""
    d, n = os.path.split(p)
    if d not in foldery:
        foldery[d] = os.listdir(d) if os.path.isdir(d) else []
    n = re.sub(r"<UDIM>|<UVTILE>", "1", n)
    m = re.search(r"\d+(?!.*\d)", n)
    if not m:
        return []
    w = re.compile(re.escape(n[:m.start()]) + r"[\du_v]+" + re.escape(n[m.end():]) + "$", re.I)
    return [os.path.join(d, x) for x in foldery[d] if w.match(x)]


sekwencje = [(x.filepath, x.library) for x in bpy.data.volumes if x.is_sequence] + [(x.filepath, x.library) for x in bpy.data.images if x.source in ("SEQUENCE", "TILED") and not x.packed_file]
sekwencje += [(x.filepath, x.library) for x in bpy.data.cache_files if x.is_sequence]
for p, lib in sekwencje:
    pliki.update(rodzenstwo(os.path.normpath(bpy.path.abspath(p, library=lib))))
for p in bpy.utils.blend_paths(absolute=True, packed=False, local=False):
    p = os.path.normpath(p)
    if os.path.isfile(p):
        pliki.add(p)
    elif os.path.isdir(p):
        pliki.update(os.path.join(d, n) for d, _, nn in os.walk(p) for n in nn)
    elif "<" not in p:
        brak.append(p)
blend = os.path.splitext(bpy.data.filepath)[0]
cache = os.path.join(os.path.dirname(blend), "blendcache_" + os.path.basename(blend))      # policzona fizyka
for d, _, nn in os.walk(cache):
    pliki.update(os.path.join(d, n) for n in nn)
wlasne = os.path.normpath(bpy.utils.resource_path("LOCAL")).lower() + os.sep      # pliki samego Blendera slave już ma
pliki = {p for p in pliki if not p.lower().startswith(wlasne)}
sc = bpy.context.scene
with open(sys.argv[sys.argv.index("--") + 1], "w", encoding="utf-8") as f:
    json.dump({"pliki": sorted(pliki), "brak": brak, "od": sc.frame_start, "do": sc.frame_end, "krok": sc.frame_step}, f)
