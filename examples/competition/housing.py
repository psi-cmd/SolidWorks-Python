# 12th "Gaojiao Cup" planetary gearbox - reducer housing (approximate reconstruction).
# Dimensions read from the video recording where visible; values marked "est." are estimated.
# Built as batches: one revolve for the whole axisymmetric core, one sketch per repeated feature set.
import math

R = math.radians
M = mm  # noqa: F821  (swpy session globals)

tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
housing = Model(sw.NewDocument(tpl, 0, 0, 0))
housing.doc.Extension.SetUserPreferenceInteger(swconst.swUserPreferenceIntegerValue_e.swUnitSystem, 0,
                                               swconst.swUnitSystem_e.swUnitSystem_MMGS)
log = {}

# 1. Axisymmetric core: flange r54 x3, body r40 to y48, disc r32.5 x5, boss r12 / r11 (total 34 above body),
#    bore r38 x41 (spoken: dia 76 depth 41), upper chamber r30 (est.), shaft hole r6 (est.).
profile = [(6, 82), (11, 82), (11, 72), (12, 72), (12, 53), (32.5, 53), (32.5, 48), (40, 48), (40, 3),
           (54, 3), (54, 0), (38, 0), (38, 41), (30, 41), (30, 46), (6, 46)]
with housing.sketch(housing.planes.front) as s:
    s.polyline([(x * M, y * M) for x, y in profile])
    s.centerline((0, 0), (0, 0.1))
core = housing.revolve(s)
log["core_volume_mm3"] = housing.mass["volume"] / M**3

# 2. Bosses for the four flange screws on the 45-degree diagonals (dia 13 est., r47 est., 4 high est.).
top = housing.faces.normal(Y).where(lambda f: abs(f.GetBox()[1] - 3 * M) < 1e-6).largest()
diag = [(47 * M * math.cos(R(45 + 90 * k)), 47 * M * math.sin(R(45 + 90 * k))) for k in range(4)]
with housing.sketch(top) as s:
    pts = [s.to_sketch((x, 3 * M, z)) for x, z in diag]
    for p in pts:
        s.circle(p, 6.5 * M)
housing.extrude(s, 4 * M)

# 3. Counterbored screw holes in one sketch each (spoken: dia 6.8 through, dia 10.5 depth 1.5).
boss_top = housing.faces.normal(Y).where(lambda f: abs(f.GetBox()[1] - 7 * M) < 1e-6)
with housing.sketch(boss_top[0]) as s:
    for x, z in diag:
        s.circle(s.to_sketch((x, 7 * M, z)), 5.25 * M)
housing.cut(s, 1.5 * M)
with housing.sketch(housing.faces.normal(-Y).largest()) as s:
    for x, z in diag:
        s.circle(s.to_sketch((x, 0, z)), 3.4 * M)
housing.cut(s, 7 * M)

# 4. Flange notches on the axes, open through the rim (R6 at r52, est.), one sketch, through the flange.
with housing.sketch(housing.faces.normal(-Y).largest()) as s:
    for k in range(4):
        a = R(90 * k)
        s.circle(s.to_sketch((52 * M * math.cos(a), 0, 52 * M * math.sin(a))), 6 * M)
housing.cut(s, 3 * M)

# 5. Ribs as in the video: offset plane, rib (1 mm), mirror, circular pattern x4.
plane1 = housing.offset_plane(housing.planes.front, 8 * M)
with housing.sketch(plane1) as s:
    s.line((38.5 * M, 40 * M), (51 * M, 3 * M))
rib1 = housing.rib(s, 1 * M)
mirror1 = housing.mirror([rib1], housing.planes.front)
body = max(housing.faces.cylindrical(), key=lambda f: f.GetArea())
axis = housing.reference_axis([body])
housing.circular_pattern([rib1, mirror1], axis, 4)

# 6. Triangular rib on the top disc (front plane), patterned x4.
with housing.sketch(housing.planes.front) as s:
    s.line((11.5 * M, 66 * M), (28 * M, 52.5 * M))
rib3 = housing.rib(s, 1 * M)
housing.circular_pattern([rib3], axis, 4)

# 7. Fillets from the technical requirements (1.5 at the body/disc shoulder, est. edge choice).
shoulder = [e for e in housing.edges.circular()
            if abs(e.GetCurve().CircleParams[6] - 32.5 * M) < 1e-6 and abs(e.GetCurve().CircleParams[1] - 53 * M) < 1e-6]
if shoulder:
    housing.fillet(shoulder, 1.5 * M)

log.update(volume_mm3=housing.mass["volume"] / M**3,
           bbox_mm=[round(v / M, 3) for v in housing.bodies()[0].GetBodyBox()],
           features=[f.GetTypeName2() for f in housing.features()][-14:],
           errors=[(f.Name, f.GetErrorCode2()[0]) for f in housing.features() if f.GetErrorCode2()[0]],
           rebuild=housing.doc.ForceRebuild3(False))
log
