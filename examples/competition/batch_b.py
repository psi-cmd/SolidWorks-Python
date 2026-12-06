# 12th "Gaojiao Cup" planetary gearbox, batch B: upper cover, planet carrier, carrier support, pulley
# (drawing pages 3-5). Axis = model Y, a = axial position, r = radius (mm). Parts are saved under parts/.
# Not modelled: unmarked fillets/chamfers, the carrier's sector pockets and 45-degree dia 4 holes,
# the cover's 1.5 mm boss ribs. Table masses of the carrier (111 g) and support (58 g) do not fit
# their drawings at the listed materials; the log shows both.
import math
import os

M = mm  # noqa: F821  (swpy session globals)
OUT = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition\parts"
os.makedirs(OUT, exist_ok=True)
TPL = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
DENSITY = {"ABS": 1.05, "ZL102": 2.65, "PVC": 1.40}   # g/cm3
log = {}


def new_part():
    m = Model(sw.NewDocument(TPL, 0, 0, 0))
    m.doc.Extension.SetUserPreferenceInteger(swconst.swUserPreferenceIntegerValue_e.swUnitSystem, 0,
                                             swconst.swUnitSystem_e.swUnitSystem_MMGS)
    return m


def revolve(m, profile, **kw):
    with m.sketch(m.planes.front) as s:
        s.polyline([(r * M, a * M) for r, a in profile])
        s.centerline((0, 0), (0, 0.1))
    return m.revolve(s, **kw)


def end_face(m, a):
    faces = [f for n in (Y, -Y) for f in m.faces.normal(n)
             if abs(f.GetBox()[1] - a * M) < 1e-7 and abs(f.GetBox()[4] - a * M) < 1e-7]
    return max(faces, key=lambda f: f.GetArea())


def polar(s, r, deg, a):
    """Sketch coordinates of the model point at radius r, angle deg about Y, axial a."""
    c = math.radians(deg)
    return s.to_sketch((r * M * math.cos(c), a * M, r * M * math.sin(c)))[:2]


def toothed(s, n, r_in, r_out, width):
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
    m.save(os.path.join(OUT, name + ".SLDPRT"))          # raises if the file is held open elsewhere
    log[name] = dict(cm3=round(vol, 3), g=round(vol * DENSITY[material], 2), table_g=table_g,
                     bodies=len(m.bodies()), errors=errors, rebuild=ok,
                     bbox=[round(v / M, 2) for v in m.bodies()[0].GetBodyBox()])
    sw.CloseDoc(m.doc.GetTitle())


# --- 2 upper cover (ABS, 68 g): 2 mm shell. Hub dia 30 x 25 with bore 21 J7 x 14 / 17 H7 to a=50,
#     inner tube dia 24, cone to the dia 85 shoulder, flange plate a=48..50, skirt dia 127/123 to a=59.
m = new_part()
revolve(m, [(10.5, 0), (15, 0), (15, 25), (26, 25), (26, 28), (37.5, 41), (42.5, 41), (42.5, 48), (63.5, 48),
            (63.5, 59), (61.5, 59), (61.5, 50), (40.5, 50), (40.5, 42.5), (37.5, 42.5),
            (37.5, 56), (35.5, 56), (35.5, 42.5), (24.5, 29.5), (12, 29.5),
            (12, 50), (8.5, 50), (8.5, 14), (10.5, 14)])
# Four 10 mm wide lugs continue the dia 71/75 rim from a=56 to a=68.
# Their 45-degree positions project inboard in A-A. Sketch the true end view.
with m.sketch(end_face(m, 56)) as s:
    center = s.to_sketch((0, 56 * M, 0))[:2]
    for k in range(4):
        angle = 45 + 90 * k
        arcs = []
        for radius in (35.5, 37.5):
            half_angle = math.degrees(math.asin(5 / radius))
            start = polar(s, radius, angle - half_angle, 56)
            end = polar(s, radius, angle + half_angle, 56)
            clockwise = ((start[0] - center[0]) * (end[1] - center[1])
                         < (start[1] - center[1]) * (end[0] - center[0]))
            s.arc(center, start, end, clockwise=clockwise)
            arcs.append((start, end))
        s.line(arcs[0][0], arcs[1][0])
        s.line(arcs[0][1], arcs[1][1])
m.extrude(s, 12 * M)
# Eight 1 mm radial ribs, their ends at a=49 (A-A: 1 short of the tube end a=50), inside the rim.
with m.sketch(m.planes.front) as s:
    s.polyline([(r * M, a * M) for r, a in [(11.5, 29), (24.5, 29), (36, 42), (36, 49), (11.5, 49)]])
rib = m.extrude(s, 1 * M, both=True)
axis = m.reference_axis([m.planes.front, m.planes.right])
m.circular_pattern([rib], axis, 8)
#     Screw bosses on the flange inside (a=50): dia 15.5 x 3 to a=53 (datum A, on the housing flange face)
#     with dia 10.5 a11 spigot x 1 and dia 6.8 hole on the axes; dia 10 x 3 with dia 4 hole at 45 degrees
#     (PCD 108).
plate = end_face(m, 50)
with m.sketch(plate) as s:
    for k in range(4):
        s.circle(polar(s, 54, 90 * k, 50), 7.75 * M)
        s.circle(polar(s, 54, 45 + 90 * k, 50), 5 * M)
m.extrude(s, 3 * M)
with m.sketch(end_face(m, 53)) as s:
    for k in range(4):
        s.circle(polar(s, 54, 90 * k, 53), 5.25 * M)
m.extrude(s, 1 * M)
with m.sketch(end_face(m, 48)) as s:
    for k in range(4):
        s.circle(polar(s, 54, 90 * k, 48), 3.4 * M)
        s.circle(polar(s, 54, 45 + 90 * k, 48), 2 * M)
m.cut(s, 8.5 * M)
finish(m, "02_upper_cover", "ABS", 68)

# --- 3 planet carrier (ZL102, table 111 g): hub dia 20 x 11, plate dia 60 x 4, 8x2 spline bore,
#     dia 8 x 2 bosses on the axes (PCD 44) with blind dia 5 H8 x 4 planet shaft holes, and four cast rivet
#     pins at 45 degrees: dia 7 -> 5.8 over 17, tip dia 5 x 5 with a dia 3 x 3 rivet hole.
m = new_part()
revolve(m, [(0, 0), (10, 0), (10, 11), (30, 11), (30, 15), (0, 15)])
with m.sketch(end_face(m, 0)) as s:
    toothed(s, 8, 5, 6, 2)
m.cut(s)
with m.sketch(end_face(m, 15)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 45 + 90 * k, 15), 3.5 * M)
m.extrude(s, 17 * M, draft=math.atan(0.6 / 17))      # positive tapers inward (7 -> 5.8)
with m.sketch(end_face(m, 32)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 45 + 90 * k, 32), 2.5 * M)
m.extrude(s, 5 * M)
with m.sketch(end_face(m, 37)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 45 + 90 * k, 37), 1.5 * M)
m.cut(s, 3 * M)
with m.sketch(end_face(m, 15)) as s:                  # dia 8 x 2 bosses round the planet shaft holes
    for k in range(4):
        s.circle(polar(s, 22, 90 * k, 15), 4 * M)
m.extrude(s, 2 * M)
with m.sketch(end_face(m, 17)) as s:                  # planet shaft holes dia 5 H8, blind 4 from the boss top
    for k in range(4):
        s.circle(polar(s, 22, 90 * k, 17), 2.5 * M)
m.cut(s, 4 * M)
finish(m, "03_planet_carrier", "ZL102", 111)

# --- 12 carrier support (PVC, table 58 g): plate dia 58 / 30 x 4 between 1 mm bosses on both faces (A-A:
#     6 over the bosses, the plate 4; B-B rotated). Carrier side (a=0): dia 8 bosses round the planet
#     holes and dia 7 bosses round the rivet holes, one plane - the planet gears' thrust face (0.5 clear of
#     their ends) and the seat on the carrier's rivet pin shoulders. Planet holes dia 5 H8 blind 4.5 from
#     that side (the plan view, from the far side, shows no hole in the dia 8 bosses: 1.5 floor). Far side
#     (a=6): dia 8 bosses over the blind holes; rivet holes dia 5 H9 through with dia 7 x 2 counterbores
#     for the flared pin heads. The carrier side cannot hold the counterbores: their floor on the pin
#     shoulders would put the plate into the planet gears.
m = new_part()
revolve(m, [(15, 1), (29, 1), (29, 5), (15, 5)])
with m.sketch(end_face(m, 1)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 90 * k, 1), 4 * M)
        s.circle(polar(s, 22, 45 + 90 * k, 1), 3.5 * M)
m.extrude(s, 1 * M)
with m.sketch(end_face(m, 5)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 90 * k, 5), 4 * M)
m.extrude(s, 1 * M)
with m.sketch(end_face(m, 0)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 90 * k, 0), 2.5 * M)
m.cut(s, 4.5 * M)
with m.sketch(end_face(m, 0)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 45 + 90 * k, 0), 2.5 * M)
m.cut(s)
with m.sketch(end_face(m, 5)) as s:
    for k in range(4):
        s.circle(polar(s, 22, 45 + 90 * k, 5), 3.5 * M)
m.cut(s, 2 * M)
finish(m, "12_carrier_support", "PVC", 58)

# --- 15 pulley (PVC, 73 g): hub dia 18 x 10 + dia 22 to a=20, bore square 9 within dia 12; four conical
#     spokes 14 wide (2 mm plate, 1.5 mm side walls and 1 mm centre rib, 5 mm high) on a ~50 degree cone;
#     rim dia 150 / 124 x 13 (a=59.3..72) with a 38 degree V groove, dia 146 reference width 9.9, depth 10.7.
m = new_part()
slope = (63.7 - 11) / (59.3 - 14.9)                      # dr/da of the spoke's outer surface
n = (-1 / math.hypot(1, slope), slope / math.hypot(1, slope))   # unit normal into the cone, (r, a)


def on_cone(r, off):
    """Point (r', a') at offset `off` (mm) inside the outer spoke surface, starting from radius r on it."""
    a = 14.9 + (r - 11) / slope
    return (r + off * n[0], a + off * n[1])


def quadrants(s, half_width, r_in=11.5, r_out=61.5):
    """Regions between bands of +-half_width around 0/90/180/270 degrees, within r_in..r_out."""
    for k in range(4):
        c0, c1 = math.radians(90 * k), math.radians(90 * (k + 1))
        i0, o0 = math.asin(half_width / r_in), math.asin(half_width / r_out)

        def at(r, ang):
            return (r * M * math.cos(ang), r * M * math.sin(ang))
        s.line(at(r_in, c0 + i0), at(r_out, c0 + o0))
        s.arc((0, 0), at(r_out, c0 + o0), at(r_out, c1 - o0))
        s.line(at(r_out, c1 - o0), at(r_in, c1 - i0))
        s.arc((0, 0), at(r_in, c1 - i0), at(r_in, c0 + i0), clockwise=True)


#     1) stiffening layer (offset 2..5 from the outer surface), cut down to walls and centre ribs
layer = [on_cone(14.6, 2), on_cone(63.5, 2), on_cone(63.5, 5), on_cone(14.6, 5)]
revolve(m, layer)
with m.sketch(m.planes.top) as s:
    quadrants(s, 7)
    for k in range(4):
        c = math.radians(90 * k)
        u, v = (math.cos(c), math.sin(c)), (-math.sin(c), math.cos(c))
        for t0, t1 in [(0.5, 5.5), (-5.5, -0.5)]:
            s.polyline([((r * u[0] + t * v[0]) * M, (r * u[1] + t * v[1]) * M)
                        for r, t in [(8, t0), (66, t0), (66, t1), (8, t1)]])
m.cut(s, 200 * M, both=True)
#     2) hub, 2 mm spoke plate (full cone) and grooved rim in one revolve, merged with the walls
ac, top, bottom = 65.65, 5.64, 1.95
rim_hit = on_cone(62 - 2 * n[0], 2)                                     # inner plate surface at r=62
hub_hit = on_cone(11 + (20 - 14.9 - 2 * n[1]) * slope, 2)               # inner plate surface at a=20
revolve(m, [(0, 0), (9, 0), (9, 10), (11, 10), (11, 14.9), (63.7, 59.3), (75, 59.3), (75, ac - top),
            (64.3, ac - bottom), (64.3, ac + bottom), (75, ac + top), (75, 72), (62, 72), rim_hit,
            hub_hit, (0, 20)])
#     3) cut the cone plate between the four spokes
with m.sketch(m.planes.top) as s:
    quadrants(s, 7)
m.cut(s, 200 * M, both=True)
#     4) bore: square 9 clipped by dia 12
with m.sketch(end_face(m, 0)) as s:
    h, c = 4.5, math.sqrt(36 - 4.5 ** 2)
    for k in range(4):
        ang = math.radians(90 * k)

        def rot(x, y):
            return ((x * math.cos(ang) - y * math.sin(ang)) * M, (x * math.sin(ang) + y * math.cos(ang)) * M)
        s.line(rot(h, -c), rot(h, c))
        s.arc((0, 0), rot(h, c), rot(c, h))
m.cut(s, 20 * M)
finish(m, "15_pulley", "PVC", 73)

log
