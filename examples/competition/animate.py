# Rotation animation of the planetary stage of gearbox.SLDASM (run assembly.py first).
# A temporary angle mate drives the carrier 0..90 degrees in STEP steps; the gear mates turn the sun
# 11/3 as far (330 degrees, 22 sun pitches) and the planets -2.2 (-198 degrees, 11 planet pitches), so
# the last frame matches the first and the GIF loops. Housing, cover, pulley and the input shaft hide
# so the sun, planets, internal gear and carrier are visible along the axis (Top view = from the
# pulley side). Frames are JPG exports; the GIF is assembled outside SOLIDWORKS (see the last lines).
import math
import os

HERE = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition"
FRAMES = os.path.join(HERE, "frames")
STEP = 3
os.makedirs(FRAMES, exist_ok=True)

doc, errors, warnings = sw.OpenDoc6(os.path.join(HERE, "gearbox.SLDASM"), 2, 1, "", 0, 0)
asm = Model(doc)
sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
show = ("11_internal_gear_z64", "09_planet_gear_z20", "10_planet_shaft", "13_sun_gear_z24",
        "03_planet_carrier", "05_output_shaft")
for c in asm.components():
    c.Visible = 1 if c.Name2.rsplit("-", 1)[0] in show else 0
H, K = asm.component("housing-1"), asm.component("03_planet_carrier-1")
driver = asm.mate(asm.component_planes(K).right, asm.component_planes(H).right, "angle", angle=math.radians(0.01))
dim = "D1@" + driver.Name
doc.ShowNamedView2("*Top", 5)
doc.ViewZoomtofit2()
paths = []
for k, a in enumerate(range(0, 90, STEP)):
    asm.dims[dim] = math.radians(max(a, 0.01))
    doc.EditRebuild3()
    doc.GraphicsRedraw2()
    p = os.path.join(FRAMES, f"f{k:03d}.jpg")
    doc.Extension.SaveAs3(p, 0, 1, None, None, 0, 0)
    paths.append(p)
sw.CloseDoc(doc.GetTitle())        # not saved: the driver and hidden components are not kept
len(paths)

# Outside SOLIDWORKS:
#   from PIL import Image; import glob
#   fr = [Image.open(p).convert("RGB").crop((440, 60, 1550, 1150)).resize((520, 510))
#         for p in sorted(glob.glob("frames/f*.jpg"))]
#   fr[0].save("gearbox_rotation.gif", save_all=True, append_images=fr[1:], duration=90, loop=0)
