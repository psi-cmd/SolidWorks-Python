# 12th "Gaojiao Cup" planetary gearbox, part 1: reducer housing (XYJJSQ-01, ABS, 64 g).
# Dimensions from the competition drawing (fig. 1-2: A-A, B-B, front and left views).
# Axis = model Y; a = axial distance from the open end, r = radius (mm).
# Batch style: one revolve for the 2 mm shell, one sketch per repeated feature set, ribs patterned.
# Not modelled: the "R0.5 for all unmarked fillets" requirement and the flange-root step ("3" in A-A).
import math

M = mm  # noqa: F821  (swpy session globals)
R = math.radians
C = swconst.swRefPlaneReferenceConstraints_e

tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
housing = Model(sw.NewDocument(tpl, 0, 0, 0))
housing.doc.Extension.SetUserPreferenceInteger(swconst.swUserPreferenceIntegerValue_e.swUnitSystem, 0,
                                               swconst.swUnitSystem_e.swUnitSystem_MMGS)
log = {}


def polar(r, a, deg, t=0.0):
    """Model point at radius r, axial a, angle deg around Y, tangential offset t (mm)."""
    c, s = math.cos(R(deg)), math.sin(R(deg))
    return ((r * c - t * s) * M, a * M, (r * s + t * c) * M)


def face_at(normal, a):
    return housing.faces.normal(normal).where(lambda f: abs(f.GetBox()[1] - a * M) < 1e-7 and
                                              abs(f.GetBox()[4] - a * M) < 1e-7)


def in_plane(s, *variants):
    """Sketch coordinates of the first point set that lies in the sketch plane."""
    for pts in variants:
        q = [s.to_sketch(p) for p in pts]
        if all(abs(v[2]) < 1e-7 for v in q):
            return [v[:2] for v in q]
    raise ValueError("no point set lies in the sketch plane")


# 1. Shell: body 80, bore 76 x 40 from the flange face to the floor at a=44 (the internal gear sits on
#    it), flange 123 x 2 at a=4, drum 65 with 2 mm walls, hub 24 (22 for the last 10), bore 17 H7 from
#    a tube 21 reaching back to a=46.
profile = [(38, 0), (40, 0), (40, 4), (61.5, 4), (61.5, 6), (40, 6), (40, 46), (32.5, 46), (32.5, 51),
           (12, 51), (12, 70), (11, 70), (11, 80), (8.5, 80), (8.5, 46), (10.5, 46), (10.5, 49),
           (30.5, 49), (30.5, 44), (38, 44)]
with housing.sketch(housing.planes.front) as s:
    s.polyline([(r * M, a * M) for r, a in profile])
    s.centerline((0, 0), (0, 0.1))
housing.revolve(s)
axis = housing.reference_axis([housing.planes.front, housing.planes.right])

# 2. R1.5 at the body/drum shoulder and the drum/end-face corner.
corners = [e for e in housing.edges.circular()
           if any(abs(e.GetCurve().CircleParams[6] - r * M) < 1e-7 and abs(e.GetCurve().CircleParams[1] - a * M) < 1e-7
                  for r, a in [(40, 46), (32.5, 51)])]
housing.fillet(corners, 1.5 * M)

# 3. Screw bosses R10 on PCD 108 at 0/90/180/270 (a = 4..9), clipped to the flange outline,
#    4x dia 6.8 through, counterbore dia 10.5 depth 1.5 on the flange face (datum A).
flange_back = face_at(Y, 6).largest()
with housing.sketch(flange_back) as s:
    for k in range(4):
        s.circle(s.to_sketch(polar(54, 6, 90 * k))[:2], 10 * M)
housing.extrude(s, 3 * M)
with housing.sketch(housing.planes.top) as s:
    s.circle((0, 0), 61.5 * M)
    s.circle((0, 0), 70 * M)
housing.cut(s, 20 * M, both=True)
flange_face = face_at(-Y, 4).largest()
with housing.sketch(flange_face) as s:
    for k in range(4):
        s.circle(s.to_sketch(polar(54, 4, 90 * k))[:2], 5.25 * M)
housing.cut(s, 1.5 * M)
with housing.sketch(flange_face) as s:
    for k in range(4):
        s.circle(s.to_sketch(polar(54, 4, 90 * k))[:2], 3.4 * M)
housing.cut(s, 5 * M)

# 4. Self-tapping screw bosses dia 8 x 8 on PCD 108 at 45 degrees (a = 6..14), 4x dia 2.5 through.
with housing.sketch(face_at(Y, 6).largest()) as s:
    for k in range(4):
        s.circle(s.to_sketch(polar(54, 6, 45 + 90 * k))[:2], 4 * M)
housing.extrude(s, 8 * M)
with housing.sketch(face_at(Y, 14)[0]) as s:
    for k in range(4):
        s.circle(s.to_sketch(polar(54, 14, 45 + 90 * k))[:2], 1.25 * M)
housing.cut(s, 10 * M)

# 5. 8 keys 3 wide (8X3 a11, on dia 69) on the bore wall, standing 3 high on the floor (a = 41..44),
#    r = 33..38: A-A is cut through two of them (the hatched corner is a key, not a step), the 45-degree
#    ones show at r*cos45. They pass through the internal gear's slots, which are open in its outer wall.
#    The plan view draws their inner ends round (R1.5, like the slots' ends, which reach 1 mm further
#    in): a slot from a cap at r=34.5 to one at r=38 inside the wall (2 thick there) merges into it.
with housing.sketch(face_at(-Y, 44).largest()) as s:
    for k in range(8):
        s.slot(s.to_sketch(polar(34.5, 44, 45 * k))[:2], s.to_sketch(polar(38, 44, 45 * k))[:2], 3 * M)
housing.extrude(s, 3 * M)

# 6. Flange ribs 1 thick in pairs at +-11.5 beside each R10 boss (outer faces 24 apart),
#    top edge from r=52 at the boss face down to the body; mirror, pattern x4.
side = housing.offset_plane(housing.planes.front, 11.5 * M)
line = [(53.5, 5.5), (39.7, 44.5)]


def side_points(z):
    return [((r * r - 11.5 * 11.5) ** .5 * M, a * M, z * M) for r, a in line]


with housing.sketch(side) as s:
    s.line(*in_plane(s, side_points(11.5), side_points(-11.5)))
rib_side = housing.rib(s, 1 * M)
rib_side2 = housing.mirror([rib_side], housing.planes.front)
housing.circular_pattern([rib_side, rib_side2], axis, 4)

# 7. Diagonal ribs from the dia 8 bosses to the body, in a plane through the axis at 45 degrees.
diag = housing.reference_plane([(axis, C.swRefPlaneReferenceConstraint_Coincident, 0),
                                (housing.planes.front, C.swRefPlaneReferenceConstraint_Angle, R(45))])
with housing.sketch(diag) as s:
    s.line(*in_plane(s, *[[polar(r, a, d) for r, a in [(51, 13), (39.5, 44)]] for d in (45, -45, 135, -135)]))
rib_diag = housing.rib(s, 1 * M)
housing.circular_pattern([rib_diag], axis, 4)

# 8. Hub ribs: top at r=31 on the end face, reaching the hub 15 further out; pattern x4.
with housing.sketch(housing.planes.front) as s:
    s.line((30 * M, 50.5 * M), (11.5 * M, 66.5 * M))
rib_hub = housing.rib(s, 1 * M)
housing.circular_pattern([rib_hub], axis, 4)

housing.save(r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition\housing.SLDPRT")
mass = housing.mass
log.update(volume_cm3=mass["volume"] / (10 * M) ** 3,
           abs_mass_g=round(mass["volume"] * 1.05e6, 1),          # ABS ~1.05 g/cm3; table 1 says 64 g
           bbox_mm=[round(v / M, 3) for v in housing.bodies()[0].GetBodyBox()],
           bodies=len(housing.bodies()),
           features=[f.GetTypeName2() for f in housing.features()][-22:],
           errors=[(f.Name, f.GetErrorCode2()[0]) for f in housing.features() if f.GetErrorCode2()[0]],
           rebuild=housing.doc.ForceRebuild3(False))
log
