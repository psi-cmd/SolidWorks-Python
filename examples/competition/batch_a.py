# 12th "Gaojiao Cup" planetary gearbox, batch A: gears, shafts and turned parts (drawing pages 2-5).
# Axis = model Y, a = axial position, r = radius (mm). Each part is saved next to this script under
# parts/ and closed; the log compares volume x density with the mass column of parts table 1.
# Not modelled: "unmarked fillets R0.5 / chamfers 1x45" except where a chamfer is dimensioned,
# cosmetic threads (M8, M6 modelled as plain diameters / tap-drill holes).
import math
import os

M = mm  # noqa: F821  (swpy session globals)
OUT = os.path.join(os.path.dirname(r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition\x"), "parts")
os.makedirs(OUT, exist_ok=True)
# Drawing material -> (nearest SOLIDWORKS library material, density in g/cm3 used for the table
# comparison). The library densities differ slightly; the log shows both masses.
MATERIAL = {
    "nylon": ("Nylon 101", 1.14),
    "steel": ("AISI 1045 Steel, cold drawn", 7.85),
    "bronze": ("Commercial Bronze, UNS C22000 (90-10 Bronze)", 8.8),
    "rubber": ("Silicon Rubber", 1.25),
}
log = {}


def new_part():
    return Model.new_part(units="mm")


def revolve(m, profile):
    with m.sketch(m.planes.front) as s:
        s.polyline([(r * M, a * M) for r, a in profile])
        s.centerline((0, 0), (0, 0.1))
    return m.revolve(s)


def end_face(m, a):
    """Planar face perpendicular to the axis at axial position a (largest if several)."""
    faces = [f for n in (Y, -Y) for f in m.faces.normal(n)
             if abs(f.GetBox()[1] - a * M) < 1e-7 and abs(f.GetBox()[4] - a * M) < 1e-7]
    return max(faces, key=lambda f: f.GetArea())


def toothed(s, n, r_in, r_out, width):
    """Closed straight-sided spline outline (GB/T 1144 style): n teeth of `width` from r_in to r_out."""
    h = width / 2

    def at(r, ang):
        return (r * M * math.cos(ang), r * M * math.sin(ang))
    for k in range(n):
        c = 2 * math.pi * k / n
        fi, fo = math.asin(h / r_in), math.asin(h / r_out)
        s.line(at(r_in, c - fi), at(r_out, c - fo))
        s.arc((0, 0), at(r_out, c - fo), at(r_out, c + fo))
        s.line(at(r_out, c + fo), at(r_in, c + fi))
        s.arc((0, 0), at(r_in, c + fi), at(r_in, c + 2 * math.pi / n - fi))


def finish(m, name, material, table_g):
    vol = m.mass["volume"] / (10 * M) ** 3
    errors = [(f.Name, f.GetErrorCode2()[0]) for f in m.features() if f.GetErrorCode2()[0]]
    ok = m.doc.ForceRebuild3(False)
    m.material = MATERIAL[material][0]
    m.save(os.path.join(OUT, name + ".SLDPRT"))          # raises if the file is held open elsewhere
    log[name] = dict(cm3=round(vol, 3), g=round(vol * MATERIAL[material][1], 2),
                     sw_g=round(m.mass["mass"] * 1000, 2), table_g=table_g,
                     bodies=len(m.bodies()), errors=errors, rebuild=ok,
                     bbox=[round(v / M, 2) for v in m.bodies()[0].GetBodyBox()])
    m.close()


# --- 13 sun gear z=24 m=1 (nylon, 8.556 g): teeth 18, hub dia 21 x 3, 8x2 internal spline 12/10, C1.
m = new_part()
with m.sketch(m.planes.top) as s:
    s.gear((0, 0), 1 * M, 24)
m.extrude(s, 18 * M)
with m.sketch(end_face(m, 18)) as s:
    s.circle((0, 0), 10.5 * M)
m.extrude(s, 3 * M)
with m.sketch(end_face(m, 0)) as s:
    toothed(s, 8, 5, 6, 2)
m.cut(s)
finish(m, "13_sun_gear_z24", "nylon", 8.556)   # C1 on the splined bore entry not modelled

# --- 9 planet gear z=20 (nylon, 5.23 g): collar dia 24 x 1.5, teeth 15, recess dia 14 x 2, bore dia 5.
m = new_part()
with m.sketch(m.planes.top) as s:
    s.circle((0, 0), 12 * M)
m.extrude(s, 1.5 * M)
with m.sketch(end_face(m, 1.5)) as s:
    s.gear((0, 0), 1 * M, 20)
m.extrude(s, 15 * M)
with m.sketch(end_face(m, 0)) as s:
    s.circle((0, 0), 7 * M)
m.cut(s, 2 * M)
with m.sketch(end_face(m, 16.5)) as s:
    s.circle((0, 0), 2.5 * M)
m.cut(s)
finish(m, "09_planet_gear_z20", "nylon", 5.23)

# --- 11 internal gear z=64 (nylon, 24.113 g): outer dia 74 x 25. Bore from the slotted end (a=0):
#     dia 62 x 7, dia 60 x 1, teeth a=8..22.5, dia 71 x 2.5 counterbore (it takes the planet gears'
#     dia 24 collars). Slotted face: annular groove r=32..36 (B-B: dia 64 inside, 1 mm walls) 6 deep;
#     at 8 places a U wall 1 mm thick (R2.5 outside) closes the groove round a slot 3 wide, 4 deep, open
#     through the outer wall, for the housing keys 8 x 3 (A-A is cut through a slot: its "4" is the slot
#     depth). Both arcs are centred on the dia 69 circle (r=34.5), as the housing keys' round ends: the
#     slot ends at r=33 and the R2.5 wall touches the groove's dia 64 inner wall.
m = new_part()
with m.sketch(m.planes.top) as s:
    s.circle((0, 0), 37 * M)
    s.gear((0, 0), 1 * M, 64, addendum=1.25, dedendum=1.0)
m.extrude(s, 25 * M)
revolve(m, [(30, 0), (34, 0), (34, 8), (30, 8)])                            # untoothed a=0..8
with m.sketch(m.planes.front) as s:                                         # dia 62 x 7 bore
    s.polyline([(r * M, a * M) for r, a in [(29, 0), (31, 0), (31, 7), (29, 7)]])
    s.centerline((0, 0), (0, 0.1))
m.revolve(s, cut=True)
with m.sketch(end_face(m, 25)) as s:                                        # dia 71 x 2.5 counterbore
    s.circle((0, 0), 35.5 * M)
m.cut(s, 2.5 * M)
with m.sketch(end_face(m, 0)) as s:                                         # annular groove 6 deep
    s.circle((0, 0), 36 * M)
    s.circle((0, 0), 32 * M)
m.cut(s, 6 * M)


def radial(c):
    u, v = (math.cos(c), math.sin(c)), (-math.sin(c), math.cos(c))
    return lambda r, t: (r * M * u[0] + t * M * v[0], r * M * u[1] + t * M * v[1])


# The R2.5 end only touches the dia 64 wall: a 0.4 mm neck into that wall (inside the R2.5 arc where it
# shows) joins the two, which a tangent line contact cannot.
qx = 34.5 - math.sqrt(2.5 ** 2 - 0.2 ** 2)
with m.sketch(m.planes.top) as s:                                           # U walls back into the groove
    for k in range(8):
        P = radial(math.radians(45 * k))
        s.line(P(34.5, -2.5), P(36.5, -2.5))
        s.line(P(36.5, -2.5), P(36.5, 2.5))
        s.line(P(36.5, 2.5), P(34.5, 2.5))
        s.arc(P(34.5, 0), P(34.5, 2.5), P(qx, 0.2))
        s.polyline([P(qx, 0.2), P(31.9, 0.2), P(31.9, -0.2), P(qx, -0.2)], close=False)
        s.arc(P(34.5, 0), P(qx, -0.2), P(34.5, -2.5))
m.extrude(s, 6 * M)
with m.sketch(end_face(m, 0)) as s:                                         # slots 3 wide x 4 deep
    for k in range(8):
        P = radial(math.radians(45 * k))
        s.line(P(34.5, -1.5), P(38, -1.5))
        s.line(P(38, -1.5), P(38, 1.5))
        s.line(P(38, 1.5), P(34.5, 1.5))
        s.arc(P(34.5, 0), P(34.5, 1.5), P(34.5, -1.5))
m.cut(s, 4 * M)
finish(m, "11_internal_gear_z64", "nylon", 24.113)

# --- 14 input shaft (45 steel, 68 g): 100 long, 8x2 spline 12/10 over 21, circlip grooves dia 11 x 1.2
#     21..22.2 and 60.2..61.4 (inner walls 38 apart: the housing's bushing stack), square 9 (across flats,
#     within dia 12) 19 long, 64..83, then 17 to the end: undercut dia 6.5 x 3, M8 to 100.
m = new_part()
revolve(m, [(0, 0), (5, 0), (6, 1), (6, 21), (5.5, 21), (5.5, 22.2), (6, 22.2), (6, 60.2), (5.5, 60.2),
            (5.5, 61.4), (6, 61.4), (6, 83), (3.25, 83), (3.25, 86), (4, 86), (4, 99.5), (3.5, 100), (0, 100)])
with m.sketch(end_face(m, 0)) as s:
    s.circle((0, 0), 7 * M)
    toothed(s, 8, 5, 6, 2)
m.cut(s, 21 * M)
with m.sketch(end_face(m, 83)) as s:
    s.circle((0, 0), 7 * M)
    s.rect((0, 0), 9 * M, 9 * M)
m.cut(s, 19 * M)
finish(m, "14_input_shaft", "steel", 68)

# --- 5 output shaft (45 steel, 89 g): 116 long, square 9 over 45 with M6 (tap drill 5) x 12,
#     grooves dia 11 x 1.2 whose inner walls are 40 apart (the cover's bushing stack, 36 + 2 x 2 flanges)
#     and 13.2 from the spline end: 61.6..62.8 and 102.8..104, 8x2 spline over the last 12.
m = new_part()
revolve(m, [(0, 0), (5, 0), (6, 1), (6, 61.6), (5.5, 61.6), (5.5, 62.8), (6, 62.8), (6, 102.8), (5.5, 102.8),
            (5.5, 104), (6, 104), (6, 115), (5, 116), (0, 116)])
with m.sketch(end_face(m, 0)) as s:
    s.circle((0, 0), 7 * M)
    s.rect((0, 0), 9 * M, 9 * M)
m.cut(s, 45 * M)
with m.sketch(end_face(m, 0)) as s:
    s.circle((0, 0), 2.5 * M)
m.cut(s, 12 * M)
with m.sketch(end_face(m, 116)) as s:
    s.circle((0, 0), 7 * M)
    toothed(s, 8, 5, 6, 2)
m.cut(s, 12 * M)
finish(m, "05_output_shaft", "steel", 89)

# --- 4 bushing (ZQSn5-5-5, 14 g): dia 17 k6 x 13, flange dia 20 x 2, bore dia 12 H9.
m = new_part()
revolve(m, [(6, 0), (8.5, 0), (8.5, 11), (10, 11), (10, 13), (6, 13)])
finish(m, "04_bushing", "bronze", 14)

# --- 10 planet gear shaft (35 steel, 4 g): dia 5 h9 x 23, C0.3 both ends.
m = new_part()
revolve(m, [(0, 0), (2.2, 0), (2.5, 0.3), (2.5, 22.7), (2.2, 23), (0, 23)])
finish(m, "10_planet_shaft", "steel", 4)

# --- 8 seal ring (oil-resistant rubber, table 1 g): dia 42 / 30 x 8.
m = new_part()
revolve(m, [(15, 0), (21, 0), (21, 8), (15, 8)])
finish(m, "08_seal_ring", "rubber", 1)

log
