# 12th "Gaojiao Cup" planetary gearbox, batch C: oil seal, circlip, self-tapping screw, washer, nut
# (drawing page 3). Values follow the drawing where it differs from the standard (washer 15/9 x 1.5,
# nut 12 across flats x 6). Threads are not modelled: screw at major diameter, nut bore at the M8
# minor diameter 6.647. Not modelled: the seal's garter spring and metal insert.
import math
import os

M = mm  # noqa: F821  (swpy session globals)
OUT = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition\parts"
os.makedirs(OUT, exist_ok=True)
# Drawing material -> (nearest SOLIDWORKS library material, density in g/cm3 used for the table
# comparison). The library densities differ slightly; the log shows both masses.  # 65Mn, 35, Q235 all ~7.85
MATERIAL = {
    "rubber": ("Silicon Rubber", 1.25),
    "steel": ("AISI 1045 Steel, cold drawn", 7.85),
}
log = {}


def new_part():
    return Model.new_part(units="mm")


def revolve(m, profile):
    with m.sketch(m.planes.front) as s:
        s.polyline([(r * M, a * M) for r, a in profile])
        s.centerline((0, 0), (0, 0.1))
    return m.revolve(s)


def finish(m, name, material, table_g):
    vol = m.mass["volume"] / (10 * M) ** 3
    errors = [(f.Name, f.GetErrorCode2()[0]) for f in m.features() if f.GetErrorCode2()[0]]
    ok = m.doc.ForceRebuild3(False)
    m.material = MATERIAL[material][0]
    m.save(os.path.join(OUT, name + ".SLDPRT"))          # raises if the file is held open elsewhere
    log[name] = dict(mm3=round(vol * 1000, 2), g=round(vol * MATERIAL[material][1], 3),
                     sw_g=round(m.mass["mass"] * 1000, 3), table_g=table_g,
                     bodies=len(m.bodies()), errors=errors, rebuild=ok,
                     bbox=[round(v / M, 3) for v in m.bodies()[0].GetBodyBox()])
    m.close()


# --- 6 oil seal (oil-resistant rubber, table 1 g): dia 21 k6 / 12 x 7, U groove r=7.2..9.3 open on one face.
m = new_part()
revolve(m, [(6, 0), (10.5, 0), (10.5, 7), (9.3, 7), (9.3, 1.5), (7.2, 1.5), (7.2, 7), (6, 7)])
finish(m, "06_oil_seal", "rubber", 1)

# --- 7 shaft circlip 12 (65Mn, 0.52 g): 1.1 thick, inner dia 11, outer dia 13.6 shifted 0.4 away from
#     the gap, lugs out to R8.8 with 2x dia 1.5 holes 6 apart, gap 2 (sketch plane: front, gap at -y).
m = new_part()
with m.sketch(m.planes.front) as s:
    s.circle((0, 0.4 * M), 6.8 * M)
    s.circle((0, 0), 5.5 * M)
m.extrude(s, 1.1 * M)
with m.sketch(m.planes.front) as s:
    for sx in (1, -1):
        pts = [(1, -5.9), (1, -math.sqrt(8.8 ** 2 - 1)), (5, -math.sqrt(8.8 ** 2 - 25)), (6.2, -2.39), (4, -4.3)]
        pts = [(sx * x * M, y * M) for x, y in pts]
        s.line(pts[0], pts[1])
        if sx > 0:
            s.arc((0, 0), pts[1], pts[2])
        else:
            s.arc((0, 0), pts[2], pts[1])
        s.polyline(pts[2:] + [pts[0]], close=False)
m.extrude(s, 1.1 * M)
with m.sketch(m.planes.front) as s:
    s.corner_rect((-1 * M, -10 * M), (1 * M, -4 * M))
    for sx in (1, -1):
        s.circle((sx * 3 * M, -7 * M), 0.75 * M)
m.cut(s, 5 * M, both=True)
finish(m, "07_circlip_12", "steel", 0.52)

# --- 18 self-tapping screw ST3.5 x 12 (35 steel, 1.19 g): pan head dia 7, R6 dome, 2.6 high; shank dia 3.5,
#     12 under the head, 3.2 tip cone to dia 0.5; cross recess 4 x 0.8, 1.9 deep.
m = new_part()
dome = [(r, 3.4 - math.sqrt(36 - r * r)) for r in (0.0, 1.0, 2.0, 3.0, 3.5)]   # sphere R6, apex at a=-2.6
revolve(m, dome + [(3.5, 0), (1.75, 0), (1.75, 8.8), (0.25, 12), (0, 12)])
with m.sketch(m.offset_plane(m.planes.top, -2.6 * M)) as s:
    a, b = 2, 0.4                                                     # one closed cross outline
    s.polyline([(x * M, y * M) for x, y in [(a, b), (b, b), (b, a), (-b, a), (-b, b), (-a, b),
                                            (-a, -b), (-b, -b), (-b, -a), (b, -a), (b, -b), (a, -b)]])
m.cut(s, 1.9 * M)
finish(m, "18_screw_ST3_5x12", "steel", 1.19)

# --- 16 washer 8 (Q235, 1 g): dia 15 / 9 x 1.5.
m = new_part()
revolve(m, [(4.5, 0), (7.5, 0), (7.5, 1.5), (4.5, 1.5)])
finish(m, "16_washer_8", "steel", 1)

# --- 17 nut M8 (steel, 4 g): 12 across flats, 6 thick, bore at the minor diameter.
m = new_part()
with m.sketch(m.planes.top) as s:
    s.polygon((0, 0), (6 * M, 0), 6, inscribed=False)   # flats on the r=6 circle
    s.circle((0, 0), 6.647 / 2 * M)
m.extrude(s, 6 * M)
finish(m, "17_nut_M8", "steel", 4)

log
