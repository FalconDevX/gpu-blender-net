"""Zwykły plik .blend: render.py -- od do krok wzór_pliku szerokość wysokość próbki (0 = jak w pliku)"""
import sys
import bpy

a, b, k, wzor, W, H, pr = sys.argv[sys.argv.index("--") + 1:]
sc = bpy.context.scene
r = sc.render
if int(W) and int(H):
    r.resolution_x, r.resolution_y, r.resolution_percentage = int(W), int(H), 100
if int(pr):
    if r.engine == "CYCLES":
        sc.cycles.samples = int(pr)
    elif hasattr(sc, "eevee"):
        sc.eevee.taa_render_samples = int(pr)
if hasattr(r.image_settings, "media_type"):
    r.image_settings.media_type = "IMAGE"      # Blender 5: plik mógł być ustawiony na film
if wzor.endswith(".exr"):
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "16"
else:
    r.image_settings.file_format = "PNG"
r.use_file_extension = False
r.use_persistent_data = True
for f in range(int(a), int(b) + 1, int(k)):
    sc.frame_set(f)
    r.filepath = wzor.replace("{f:4}", "%04d" % f)
    bpy.ops.render.render(write_still=True)
    print("KLATKA", f, flush=True)
