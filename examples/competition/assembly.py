# 12th "Gaojiao Cup" planetary gearbox: assembly of the 18 parts (drawing page 1, fig. 1-1 and table 1).
# Every part is built about its own Y axis (a = axial position, r = radius, mm), so mate faces are picked
# by drawing dimensions in part coordinates. Housing axial position h is the reference:
#   cover a = h + 49 (cover boss faces a=53, datum A, on the housing flange face, datum A; spigots in its counterbores),
#   internal gear slotted end on the housing floor h=44 (the 8 wall keys through its slots),
#   planet stage placed core-first: the planet teeth (15) are 0.5 longer than the internal teeth (14.5)
#   and the dia 24 collar cannot enter them, so the teeth ends rest on the internal gear's dia 60 / 62
#   shoulder (a=8, h=36; nylon on nylon, greased) with the collar 0.5 above the counterbore floor. That
#   puts the carrier plate at h=15.5..19.5 and its hub end 0.4 mm short of the output circlip (the upward
#   stop, turning with the carrier); the cover tabs (ABS, a=64 -> h=15) are a back-up stop 0.5 clear.
#   Housing and cover touch the turning parts only through the bronze bushings and their circlips.
#   Carrier support on the pin shoulders, planet shafts bottomed in the carrier's blind holes,
#   bushings with their flanges on the hub ends, shafts located by circlips on the bushing flanges,
#   pulley on the input shaft square with washer and nut, oil seal flush in the cover bore,
#   seal ring on the cover hub shoulder, 4 self-tapping screws through the cover into the housing.
# Gear phase: tooth 0 of every outline is on +X. Planets (teeth at 0/90/180/270) and the internal
# gear (spaces there) mesh at angle 0; the sun turns half a pitch (7.5 degrees) with the input shaft.
# These orientations are set once (positioning-only mates); gear mates sun-planet (24:20) and
# planet-internal gear (20:64) then leave one degree of freedom: turning the pulley turns the carrier
# and output shaft 3/11 as far, the same way (fixed internal gear: i = 1 + 64/24 = 11/3).
import math
import os

M = mm  # noqa: F821  (swpy session globals)
HERE = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition"
PARTS = os.path.join(HERE, "parts")
ATPL = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)
asm = Model(sw.NewDocument(ATPL, 0, 0, 0))
asm.doc.Extension.SetUserPreferenceInteger(swconst.swUserPreferenceIntegerValue_e.swUnitSystem, 0,
                                           swconst.swUnitSystem_e.swUnitSystem_MMGS)
TOL = 1e-6


def part(name):
    return os.path.join(PARTS, name + ".SLDPRT")


def faces(c):
    r = c.GetBodies3(0, None)
    return [f for b in (r[0] if isinstance(r, tuple) else r) or [] for f in b.GetFaces()]


def plane(c, a, n, at=None, rmax=None):
    """Planar face of component c at axial a (mm), part normal n*Y; its box containing at=(x, z) if given;
    largest unless rmax (mm) bounds its extent."""
    out = []
    for f in faces(c):
        if not f.GetSurface().IsPlane() or abs(f.Normal[1] - n) > TOL:
            continue
        b = [v / M for v in f.GetBox()]
        if abs(b[1] - a) > 1e-4 or abs(b[4] - a) > 1e-4:
            continue
        if at is not None and not (b[0] <= at[0] <= b[3] and b[2] <= at[1] <= b[5]):
            continue
        if rmax is not None and max(abs(v) for v in (b[0], b[2], b[3], b[5])) > rmax + 1e-4:
            continue
        out.append(f)
    if not out:
        raise LookupError(f"{c.Name2}: no plane at a={a} n={n} at={at}")
    return max(out, key=lambda f: f.GetArea())


def cyl(c, r, at=(0, 0), a=None):
    """Cylindrical face of radius r (mm) on an axis parallel to Y through (x, z) = at; spanning a if given."""
    out = []
    for f in faces(c):
        s = f.GetSurface()
        if not s.IsCylinder():
            continue
        p = s.CylinderParams
        if abs(p[6] / M - r) > 1e-4 or abs(abs(p[4]) - 1) > TOL:
            continue
        if math.hypot(p[0] / M - at[0], p[2] / M - at[1]) > 1e-3:
            continue
        b = [v / M for v in f.GetBox()]
        if a is not None and not b[1] - 1e-4 <= a <= b[4] + 1e-4:
            continue
        out.append(f)
    if not out:
        raise LookupError(f"{c.Name2}: no cylinder r={r} at={at} a={a}")
    return max(out, key=lambda f: f.GetArea())


def right(c):
    return asm.component_planes(c).right


def add(name, h):
    """Insert near axial housing position h (mm) so the solver starts close to the target."""
    return asm.add_component(part(name), at=(0, (h - 40) * M, 0))


def axial(c, face_c, other, align):
    asm.mate(face_c, other, "coincident", align=align)


log = {}
H = asm.add_component(os.path.join(HERE, "housing.SLDPRT"))            # first component: fixed
AXIS = cyl(H, 8.5)                                                      # hub bore, the common axis

# --- 11 internal gear: slotted end on the floor (h=44), the 8 keys in its slots
G = add("11_internal_gear_z64", 30)
asm.mate(cyl(G, 37), AXIS, "concentric")
asm.mate(plane(G, 0, -1), plane(H, 44, -1), "coincident", align="anti_aligned")
asm.mate(right(G), right(H), "parallel")

# --- 2 upper cover: boss faces (a=53) on the housing flange face (h=4)
C = add("02_upper_cover", -20)
asm.mate(cyl(C, 15), AXIS, "concentric")
asm.mate(plane(C, 53, 1, at=(54, 0)), plane(H, 4, -1), "coincident", align="anti_aligned")
asm.mate(right(C), right(H), "parallel")

# --- 4 bushings: housing inside (flange on the boss h=46), housing outside (hub end h=80),
#     cover inside (tube end a=50), cover outside (flange on the a=14 shoulder in the dia 21 bore)
bush = []
for host, a, n in [(H, 46, -1), (H, 80, 1), (C, 50, 1), (C, 14, -1)]:
    hh = a if host is H else a - 49
    b = add("04_bushing", hh)
    asm.mate(cyl(b, 8.5), AXIS, "concentric")
    asm.mate(plane(b, 11, -1), plane(host, a, n, rmax=12), "coincident", align="anti_aligned")
    bush.append(b)

# --- 3 planet carrier: axially located through the planet collars (see the planet gears below)
K = add("03_planet_carrier", 5)
asm.mate(cyl(K, 10), AXIS, "concentric")
asm.mate(right(K), right(H), "parallel", positioning_only=True)

# --- 12 carrier support on the pin shoulders (carrier a=32)
S = add("12_carrier_support", 40)
asm.mate(cyl(S, 15), AXIS, "concentric")
asm.mate(plane(S, 0, -1), plane(K, 32, 1, at=(22 * math.cos(math.pi / 4), 22 * math.sin(math.pi / 4))),
         "coincident", align="anti_aligned")
asm.mate(right(S), right(K), "parallel")                               # riveted to the carrier

# --- 10 planet shafts bottomed in the carrier's blind dia 5 x 4 holes, 9 planet gears with the collar on the carrier plate
RING = [(22, 0), (0, 22), (-22, 0), (0, -22)]
planets = []
for x, z in RING:
    p = add("10_planet_shaft", 30)
    asm.mate(cyl(p, 2.5), cyl(S, 2.5, at=(x, z)), "concentric")
    asm.mate(plane(p, 0, -1), plane(K, 13, 1, at=(x, z)), "coincident", align="anti_aligned")
    g = add("09_planet_gear_z20", 25)
    asm.mate(cyl(g, 2.5), cyl(p, 2.5), "concentric")
    asm.mate(plane(g, 0, -1), plane(K, 15, 1), "coincident", align="anti_aligned")
    asm.mate(right(g), right(H), "parallel", positioning_only=True)
    planets.append((p, g))
# one planet's teeth end (a=16.5) on the internal gear's dia 60 shoulder (a=8) carries the stage
asm.mate(plane(planets[0][1], 16.5, 1), plane(G, 8, 1), "coincident", align="anti_aligned")

# --- 14 input shaft: axially located by its circlips (below), turned half a sun pitch;
#     13 sun gear on its spline, flush with the shaft end
I = add("14_input_shaft", 70)
asm.mate(cyl(I, 6, a=40), AXIS, "concentric")
N = add("13_sun_gear_z24", 30)
asm.mate(cyl(N, 10.5), AXIS, "concentric")
asm.mate(plane(N, 0, -1), plane(I, 0, -1), "coincident", align="aligned")
asm.mate(right(N), right(I), "parallel")
# half a sun pitch, set once shaft and sun turn together (before, the solver may satisfy the parallel
# mate by turning the shaft back); +-7.5 degrees are the same phase, so the solved sense does not matter
asm.mate(right(I), right(H), "angle", angle=math.radians(7.5), positioning_only=True)
for p, g in planets:                                     # mesh: external sun-planet, internal planet-ring
    asm.mate(cyl(N, 10.5), cyl(g, 2.5), "gear", ratio=(24, 20))
    asm.mate(cyl(g, 2.5), cyl(G, 37), "gear", ratio=(20, 64))   # the ring is mounted reversed: no flip

# --- 5 output shaft: axially located by its circlips (below), spline in the carrier hub
O = add("05_output_shaft", -40)
asm.mate(cyl(O, 6, a=80), AXIS, "concentric")
asm.mate(right(O), right(K), "parallel")

# --- 7 circlips (built on the front plane: axis Z, faces at z=0 and 1.1; groove 1.2 wide): each sits
#     on the groove wall that takes its load - the wall away from the bushing it bears on - so a shaft
#     has 0.1 of axial play per groove. The shafts hang as the reducer is mounted (output shaft up,
#     gravity +Y): the input shaft on circlip 1 on the inner housing bushing (circlip 1 also on the sun
#     gear's end, a=21), the output shaft on circlip 4 on the outer cover bushing. Each shaft's groove
#     inner walls are as far apart as its bushing stack (input 38, output 40), so the other circlip
#     stands 0.2 clear.
clips = []
for shaft, (a, n) in [(I, (21, 1)), (I, (61.4, -1)), (O, (104, -1)), (O, (61.6, 1))]:
    cl = asm.add_component(part("07_circlip_12"), at=(0.1, 0, 0))
    hole = [f for f in faces(cl) if f.GetSurface().IsCylinder() and abs(f.GetSurface().CylinderParams[6] / M - 5.5) < 1e-4][0]
    asm.mate(hole, cyl(shaft, 5.5, a=a + 0.6 * (1 if n > 0 else -1)), "concentric")
    flat = [f for f in faces(cl) if f.GetSurface().IsPlane() and abs(f.Normal[2] - 1) < TOL][0]
    asm.mate(flat, plane(shaft, a, n, rmax=6.01), "coincident", align="anti_aligned")
    clips.append(cl)
for cl, b in [(clips[0], bush[0]), (clips[3], bush[3])]:   # the bearing face (z=0) on the bushing flange
    back = [f for f in faces(cl) if f.GetSurface().IsPlane() and abs(f.Normal[2] + 1) < TOL][0]
    asm.mate(back, plane(b, 13, 1), "coincident", align="anti_aligned")

# --- 15 pulley: its square bore (20 long) stops at the dia 12 shoulder where the shaft square (19 long)
#     starts (a=64), so it stands 1 beyond the square and the washer and nut (16, 17) clamp it
Pu = add("15_pulley", 80)
asm.mate(cyl(Pu, 9), AXIS, "concentric")
asm.mate(plane(Pu, 20, 1), plane(I, 64, 1), "coincident", align="anti_aligned")
asm.mate(right(Pu), right(I), "parallel")
W = add("16_washer_8", 110)
asm.mate(cyl(W, 4.5), cyl(I, 4), "concentric")
asm.mate(plane(W, 0, -1), plane(Pu, 0, -1), "coincident", align="anti_aligned")
Nt = add("17_nut_M8", 115)
asm.mate(cyl(Nt, 6.647 / 2), cyl(I, 4), "concentric")
asm.mate(plane(Nt, 0, -1), plane(W, 1.5, 1), "coincident", align="anti_aligned")
asm.mate(right(Nt), right(I), "parallel")

# --- 6 oil seal flush with the cover end (a=0) in the dia 21 bore; 8 seal ring on the hub shoulder
OS = add("06_oil_seal", -45)
asm.mate(cyl(OS, 10.5), cyl(C, 10.5), "concentric")
asm.mate(plane(OS, 0, -1), plane(C, 0, -1), "coincident", align="aligned")
SR = add("08_seal_ring", -30)
asm.mate(cyl(SR, 15), cyl(C, 15), "concentric")
asm.mate(plane(SR, 8, 1), plane(C, 25, -1, rmax=26.01), "coincident", align="anti_aligned")

# --- 18 self-tapping screws through the cover's dia 4 holes (45 degrees, PCD 108) into the housing
screws = []
for k in range(4):
    c45 = math.radians(45 + 90 * k)
    x, z = 54 * math.cos(c45), 54 * math.sin(c45)
    sc = add("18_screw_ST3_5x12", 0)
    asm.mate(cyl(sc, 1.75), cyl(C, 2, at=(x, z)), "concentric")
    asm.mate(plane(sc, 0, 1), plane(C, 48, -1), "coincident", align="anti_aligned")
    screws.append(sc)

def turn(c):
    d = c.Transform2.ArrayData
    return math.degrees(math.atan2(d[2], d[0]))


# Kinematic check: drive the carrier 30 degrees with a temporary angle mate, in 5 degree steps (a set
# position is not propagated through gear mates, and one large step can leave the solve unconverged),
# compare every moved angle with theory, then step back and remove the driver.
moved = [I, N, Pu, O, S, planets[0][1], G]
driver = asm.mate(right(K), right(H), "angle", angle=math.radians(0.01))
before = [turn(c) for c in moved + [K]]
dim = "D1@" + driver.Name
for a in list(range(5, 35, 5)):
    asm.dims[dim] = math.radians(a)
    asm.doc.EditRebuild3()
after = [turn(c) for c in moved + [K]]
dk = after[-1] - before[-1]
kinematics = {c.Name2: round((a - b) / dk, 4) for c, a, b in zip(moved, after, before)}
drive_errors = [m.Name for m in asm.mates() if m.GetErrorCode2()[0]]
for a in list(range(25, 0, -5)) + [0.01]:
    asm.dims[dim] = math.radians(a)
    asm.doc.EditRebuild3()
asm.doc.ClearSelection2(True)
driver.Select2(False, 0)
asm.doc.Extension.DeleteSelection2(0)
back = round(turn(K), 4)

ok = asm.doc.ForceRebuild3(False)
asm.save(os.path.join(HERE, "gearbox.SLDASM"))
log = dict(rebuild=ok, components=len(asm.components()), mates=len(asm.mates()),
           mate_errors=[(m.Name, m.GetErrorCode2()[0]) for m in asm.mates() if m.GetErrorCode2()[0]],
           bom=[(r["name"], r["quantity"]) for r in asm.bom()], carrier_turn=round(dk, 4), per_carrier_turn=kinematics,
           drive_errors=drive_errors, carrier_back=back, input_back=round(turn(I), 4),
           interference=[(sorted(x["components"]), round(x["volume"] / M ** 3, 3)) for x in asm.interference()])
log
