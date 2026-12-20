"""Pure-Python logic of swpy, checked without SOLIDWORKS (`pytest -m "not sw"`).

Only code that decides something before any native call belongs here. Native behaviour (geometry,
feature semantics, COM quirks) is verified live; a fake COM object here would only prove that we call
what we think we call.
"""
import datetime
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))

from swpy import assembly, build, configurations, documents, drawing, geometry, mold, motion, props, sheetmetal, units  # noqa: E402  (no SOLIDWORKS)
from swpy import swconst as c                            # noqa: E402

T = c.swCustomInfoType_e


class _Edge:
    interfaces = ("IEdge",)


class _Segment:
    interfaces = ("ISketchSegment",)


class _SketchPoint:
    interfaces = ("ISketchPoint",)


class _Face:
    interfaces = ("IFace2",)


class _Vertex:
    interfaces = ("IVertex",)


class _Body:
    interfaces = ("IBody2",)


class Untouchable:
    """Model stand-in that fails the test if a function reaches for the document or the application:
    validation must reject bad arguments before any native call."""

    def __getattr__(self, name):
        raise AssertionError(f"native access ({name!r}) before argument validation")


# ------------------------------------------------------------------ units
def test_units_round_trip():
    assert 50 * units.mm == pytest.approx(0.05)
    assert units.to(0.05, units.mm) == pytest.approx(50)
    assert units.to(1, units.inch) == pytest.approx(1 / 0.0254)
    assert units.to(math.pi, units.deg) == pytest.approx(180)
    assert set(units.EQUATION_UNITS) == {"mm", "cm", "m", "in", "ft", "deg", "rad", "um"}


# ------------------------------------------------------------------ props encoding
@pytest.mark.parametrize("value,expected", [
    (4, (T.swCustomInfoNumber, "4")),
    (-7, (T.swCustomInfoNumber, "-7")),
    (5.0, (T.swCustomInfoNumber, "5")),                 # whole floats stay Number
    (3.14159, (T.swCustomInfoDouble, "3.14159")),
    (1e-05, (T.swCustomInfoDouble, "0.00001")),         # never exponent notation
    (1.5e20, (T.swCustomInfoDouble, "150000000000000000000")),
])
def test_number_encoding(value, expected):
    assert props._number(value) == expected


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_number_rejects_non_finite(value):
    with pytest.raises(ValueError):
        props._number(value)


@pytest.mark.parametrize("value,kind,expected", [
    ("P-100", None, (T.swCustomInfoText, "P-100")),
    (True, None, (T.swCustomInfoYesOrNo, "Yes")),
    (False, None, (T.swCustomInfoYesOrNo, "0")),        # literal "No" is rejected for new properties
    ("yes", "yesno", (T.swCustomInfoYesOrNo, "Yes")),
    (datetime.date(2026, 10, 8), None, (T.swCustomInfoDate, "2026-10-08")),
    (datetime.datetime(2026, 1, 2, 3, 4), None, (T.swCustomInfoDate, "2026-01-02")),
    ("2025-12-31", "date", (T.swCustomInfoDate, "2025-12-31")),
    (12, "text", (T.swCustomInfoText, "12")),
    (" 12.50 ", "number", (T.swCustomInfoDouble, "12.5")),
    ("3", "number", (T.swCustomInfoNumber, "3")),
])
def test_encode(value, kind, expected):
    assert props._encode(value, kind) == expected


@pytest.mark.parametrize("value,kind,error", [
    ([1, 2], None, TypeError),
    (None, None, TypeError),
    ("abc", "number", ValueError),
    ("x", "colour", ValueError),
    ("maybe", "yesno", TypeError),
    ("08/10/2026", "date", ValueError),
    (True, "number", TypeError),
])
def test_encode_rejects(value, kind, error):
    with pytest.raises(error):
        props._encode(value, kind)


# ------------------------------------------------------------------ geometry argument checks
def test_unit_vector():
    assert geometry._unit((0, 3, 4)) == pytest.approx((0, .6, .8))
    for bad in [(0, 0, 0), (1, 0), (math.nan, 0, 1)]:
        with pytest.raises(ValueError):
            geometry._unit(bad)


@pytest.fixture
def plain_doubles(monkeypatch):
    """Native SAFEARRAY packing needs pythonnet; the decisions before it are plain Python."""
    monkeypatch.setattr(geometry, "_doubles", lambda values: tuple(float(v) for v in values))


def test_default_knot_vectors(plain_doubles):
    assert geometry._spline_knots(4, 3, None) == (0, 0, 0, 0, 1, 1, 1, 1)
    assert geometry._spline_knots(5, 2, None) == pytest.approx((0, 0, 0, 1 / 3, 2 / 3, 1, 1, 1))


@pytest.mark.parametrize("count,degree,knots", [
    (4, 0, None), (4, 4, None), (4, 3.0, None),           # degree range and type
    (4, 3, (0, 0, 0, 0, 1, 1, 1)),                          # wrong length
    (4, 3, (0, 0, 0, 0, 1, .5, 1, 1)),                      # decreasing
    (4, 3, (0, 0, 0, 0, 1, 1, 1, math.inf)),                # non-finite
])
def test_invalid_knot_vectors(plain_doubles, count, degree, knots):
    with pytest.raises(ValueError):
        geometry._spline_knots(count, degree, knots)


def test_spline_points(plain_doubles):
    assert geometry._spline_points([(0, 0, 0), (1, 2, 3)], None) == (3, (0, 0, 0, 1, 2, 3))
    assert geometry._spline_points([(0, 0, 0), (1, 2, 3)], [1, 2]) == (4, (0, 0, 0, 1, 1, 2, 3, 2))
    for points, weights in [([], None), ([(0, 0)], None), ([(0, 0, math.nan)], None),
                            ([(0, 0, 0)], [1, 2]), ([(0, 0, 0)], [0]), ([(0, 0, 0)], [-1])]:
        with pytest.raises(ValueError):
            geometry._spline_points(points, weights)


# ------------------------------------------------------------------ build argument checks
@pytest.mark.parametrize("args,expected", [
    ((None, None, "center"), (False, 0, 0., 0.)),
    ((.002, None, "one_side"), (True, 0, .002, 0.)),
    ((.002, None, "center"), (True, 2, .002, 0.)),
    ((.002, .001, "two_side"), (True, 3, .002, .001)),
])
def test_thin_wall(args, expected):
    assert build._thin_wall(*args) == expected


@pytest.mark.parametrize("args", [
    (None, .001, "center"), (None, None, "opposite"),   # wall options without thickness
    (0, None, "center"), (-.001, None, "center"),
    (.002, None, "two_side"), (.002, .001, "center"), (.002, 0, "two_side"),
])
def test_thin_wall_rejects(args):
    with pytest.raises(ValueError):
        build._thin_wall(*args)


def test_as_list():
    assert build._as_list(None) == []
    assert build._as_list((1, 2)) == [1, 2]

    class Proxy:
        interfaces = ("IFace2",)
    proxy = Proxy()
    assert build._as_list(proxy) == [proxy]


def _ends(step):
    kind, *data = step
    return (data[0][0], data[0][-1]) if kind == "spline" else (data[0], data[1])


@pytest.mark.parametrize("teeth", [20, 24, 64])
def test_gear_outline_closed_and_sized(teeth):
    m = .001
    steps = build.gear_outline(m, teeth)
    for a, b in zip(steps, steps[1:] + steps[:1]):        # each step starts where the previous ended
        assert _ends(a)[1] == pytest.approx(_ends(b)[0], abs=1e-12)
    radii = [math.hypot(*q) for s in steps for q in _ends(s)]
    assert min(radii) == pytest.approx(m * (teeth / 2 - 1.25))
    assert max(radii) == pytest.approx(m * (teeth / 2 + 1))
    assert [s[0] for s in steps] == ["spline", "arc"] * 2 * teeth


@pytest.mark.parametrize("teeth", [20, 24])
def test_gear_tooth_thickness_at_pitch_circle(teeth):
    # Standard tooth: arc thickness pi*m/2 on the pitch circle, from the flank points themselves.
    m, r = .001, .001 * teeth / 2
    flank = build.gear_outline(m, teeth, points=400)
    flank = next(s[1] for s in flank if s[0] == "spline")      # root -> tip, radial part first
    (r1, a1), (r2, a2) = next(((math.hypot(*p), math.atan2(p[1], p[0])), (math.hypot(*q), math.atan2(q[1], q[0])))
                              for p, q in zip(flank, flank[1:]) if math.hypot(*p) <= r <= math.hypot(*q))
    half = -(a1 + (a2 - a1) * (r - r1) / (r2 - r1))
    assert 2 * half * r == pytest.approx(math.pi * m / 2, rel=1e-5)


@pytest.mark.parametrize("args,kw", [
    ((0, 20), {}), ((.001, 5), {}), ((.001, 20.0), {}), ((.001, 20), {"points": 2}),
    ((.001, 20), {"pressure_angle": 0}), ((.001, 20), {"addendum": 3}),   # pointed teeth
    ((.001, 6), {"dedendum": 4}),                                         # root radius <= 0
])
def test_gear_outline_rejects(args, kw):
    with pytest.raises(ValueError):
        build.gear_outline(*args, **kw)


@pytest.mark.parametrize("call", [
    lambda m: build.revolve(m, object(), thickness=.002, wall="two_side"),
    lambda m: build.revolve(m, object(), thickness2=.001),
    lambda m: build.revolve(m, object(), until=object(), end="body"),             # SW revolves the angle
    lambda m: build.revolve(m, object(), math.pi, until=object()),                # angle or until
    lambda m: build.revolve(m, object(), end="vertex"),
    lambda m: build.revolve(m, object(), offset=.001),
    lambda m: build.revolve(m, object(), until=object(), end="vertex", offset=.001),
    lambda m: build.revolve(m, object(), until2=object()),                        # needs both
    lambda m: build.revolve(m, object(), both=True, angle2=1., until2=object()),
    lambda m: build.revolve(m, object(), both=True, until=object(), offset=.001),
    lambda m: build.revolve(m, object(), both=True, end2="vertex"),               # end2 needs until2
    lambda m: build.revolve(m, object(), both=True, offset2=.001),
    lambda m: build.revolve(m, object(), both=True, until2=object(), end2="vertex", offset2=.001),
    lambda m: build.revolve(m, object(), both=True, until2=object(), end2="body"),
    lambda m: build.revolve(m, object(), until=_SketchPoint(), end="vertex"),     # SW creates no feature
    lambda m: build.revolve(m, object(), both=True, until2=_SketchPoint(), end2="vertex"),
    lambda m: build.revolve(m, object(), merge=False, bodies=[object()]),
    lambda m: build.thin_extrude(m, object(), .01),                                # thickness required
    lambda m: build.thin_extrude(m, object(), thickness=.001),                     # depth or until
    lambda m: build.thin_extrude(m, object(), .01, .001, end="through_all"),
    lambda m: build.thin_extrude(m, object(), .01, .001, cap_ends=0.),
    lambda m: build.thin_extrude(m, object(), .01, .001, corner_radius=-.001),
    lambda m: build.thin_extrude(m, object(), .01, .001, depth2=.01),
    lambda m: build.thin_extrude(m, object(), .01, .001, merge=False, bodies=[object()]),
    lambda m: build.surface_extrude(m, object(), until=object(), end="body"),     # SW creates no feature
    lambda m: build.surface_extrude(m, object()),                                 # depth or until
    lambda m: build.surface_extrude(m, object(), .01, delete_face=True),          # face input only
    lambda m: build.surface_extrude(m, _Face(), .01, knit=True),                  # SW deletes the solid
    lambda m: build.thicken(m, [object(), object()], .002),                       # one sheet at a time
    lambda m: build.Sketch(m, None).project([object()], chain=True),             # SW ignores chain
    lambda m: build.Sketch(m, None).offset([object()], 0.),                       # duplicates
    lambda m: build.Sketch(m, None).offset([object()], .001, cap_ends="arc"),     # caps need both
    lambda m: build.Sketch(m, None).offset([object()], .001, both=True, cap_ends="round"),
    lambda m: build.Sketch(m, None).constrain([object()], "sideways"),            # unknown relation
    lambda m: build.Sketch(m, None).constrain([], "fixed"),
    lambda m: build.chamfer(m, [], .001),
    lambda m: build.chamfer(m, [_Edge()], 0.),
    lambda m: build.chamfer(m, [_Edge()], .001, math.pi / 2),                    # SW fails at 90 degrees
    lambda m: build.chamfer(m, [_Edge()], .001, distance3=.001),                  # vertices only
    lambda m: build.chamfer(m, [_Edge(), _Vertex()], .001),
    lambda m: build.chamfer(m, [_Vertex()], .001, math.pi / 6),
    lambda m: build.mirror(m, [], object()),
    lambda m: build.mirror(m, [object()], object(), merge=False),                 # body mirrors only
    lambda m: build.mirror(m, [_Body()], object(), geometry=True),
    lambda m: build.mirror(m, [_Body(), object()], object()),
    lambda m: build.draft_faces(m, [object()], object(), math.pi / 2),
    lambda m: build.draft_faces(m, [object()], object(), .1, propagate="sideways"),
    lambda m: build.reference_plane(m, [(object(), "sideways", 0.)]),
    lambda m: build.reference_plane(m, [(object(), "parallel flip", 0.)]),          # flip: angle/distance/tangent
    lambda m: build.reference_plane(m, [(object(), "angle upside", 0.)]),
    lambda m: build.reference_plane(m, []),
    lambda m: build.knit(m, [object()], tolerance=0.),
    lambda m: build.surface_extrude(m, object(), .01, depth2=.01),
    lambda m: build.surface_extrude(m, object(), .01, end="next"),
    lambda m: build.surface_extrude(m, object(), .01, until2=object()),
    lambda m: build.surface_cut(m, object(), keep_piece=0),                       # SW keeps every piece
    lambda m: build.extrude(m, object(), .01, merge=False, bodies=[object()]),      # scope ignored natively
    lambda m: build.thicken(m, [object()], .001, merge=False, bodies=[object()]),
    lambda m: build.base_flange(m, object(), .002, .003, reverse_thickness=True),   # closed: no effect
    lambda m: build.base_flange(m, object(), .002, .003, symmetric=True, reverse=True),   # closed
    lambda m: build.base_flange(m, object(), .002, .003, depth=.04, symmetric=True, reverse_thickness=True),
    lambda m: build.linear_pattern(m, [object()], object(), 3, 0.),                # copies stacked silently
    lambda m: build.linear_pattern(m, [object()], object(), 1, .01),
    lambda m: build.linear_pattern(m, [object()], object(), 3, .01, skip=[0]),      # the seed: dropped natively
    lambda m: build.linear_pattern(m, [object()], object(), 3, .01, skip=[3]),      # out of range: dropped
    lambda m: build.linear_pattern(m, [object()], object(), 3, .01, skip=[(0, 1)]),  # no second direction
    lambda m: build.linear_pattern(m, [object()], object(), 3, .01, skip=[1, 1]),
    lambda m: build.linear_pattern(m, [object()], object(), 3, .01, direction2=object(), count2=2, spacing2=.01,
                                   seed_only2=True, skip=[1]),
    lambda m: build.circular_pattern(m, [object()], object(), 1),
    lambda m: build.circular_pattern(m, [object()], object(), 3, skip=[3]),          # direction 2 not skippable
    lambda m: build.circular_pattern(m, [object()], object(), 3, symmetric=True, count2=2, angle2=1.),
    lambda m: build.fillet(m, [object()], 0.),
    lambda m: build.cut(m, object(), .01, both=True, end2="surface", until2=object()),  # refused natively
    lambda m: build.cut(m, object(), .01, end2="through_next"),                        # needs both
    lambda m: build.cut(m, object(), both=True, end2="through_next"),                  # needs depth
    lambda m: build.cut(m, object(), .01, both=True, end2="vertex"),                   # needs until2
    lambda m: build.cut(m, object(), .01, both=True, end2="through_next", until2=object()),
    lambda m: build.extrude(m, object(), .01, both=True, end2="next", until2=object()),
    lambda m: build.extrude(m, object(), .01, both=True, end2="vertex"),               # needs until2
    lambda m: build.extrude(m, object(), .01, end2="next"),                            # needs both
    lambda m: build.extrude(m, object(), .01, both=True, end2="next", offset2=.001),
    lambda m: build.extrude(m, object(), .01, both=True, until2=object(), translate2=True),
    lambda m: build.extrude(m, object(), .01, both=True, end2="side"),
    lambda m: build.fill_surface(m, [_Edge()], continuity="curvature"),              # native G2 is unreliable
    lambda m: build.ruled_surface(m, object(), .01, mode="tapered", angle=.5),         # reference needed
    lambda m: build.ruled_surface(m, object(), .01, mode="tapered", reference=object()),  # angle needed
    lambda m: build.ruled_surface(m, object(), .01, mode="tapered", reference=object(), angle=-.5),
    lambda m: build.ruled_surface(m, object(), .01, mode="tapered", reference=object(), angle=.5, reverse=True),
    lambda m: build.ruled_surface(m, object(), .01, mode="perpendicular", reference=object(), angle=.5),
    lambda m: build.ruled_surface(m, object(), .01, mode="normal", reference=object()),
    lambda m: build.fill_surface(m, [_Edge(), _Edge()], continuity=["tangent"]),
    lambda m: build.fill_surface(m, [_Edge()], continuity="g1"),
    lambda m: build.fill_surface(m, [_Edge()], constraints=[_Segment()]),           # ignored natively
    lambda m: build.fillet(m, [object()], .001, distance2=0.),
    lambda m: build.fillet(m, [object()], .001, distance2_face=object()),          # needs distance2
    lambda m: build.fillet(m, [object()], .001, distance2=.002, distance2_face=object()),  # edges only
    lambda m: build.fillet(m, [object()], .001, conic_rho=.99),                    # clamped natively
    lambda m: build.fillet(m, [object()], .001, conic_rho=.5, conic_radius=.001),
    lambda m: build.fillet(m, [object()], .001, conic_radius=-.001),
    lambda m: build.fillet(m, [object()], .001, conic_rho=.5, curvature_continuous=True),
    lambda m: build.fillet(m, [object()], [.001], distance2=.002),                 # arrays drop distance2
    lambda m: build.fillet(m, [object()], [.001], conic_rho=.5),
    lambda m: assembly.mate(m, None, None, "screw"),                                # pitch required
    lambda m: assembly.mate(m, None, None, "rack_pinion", pitch=-.001),
    lambda m: assembly.mate(m, None, None, "coincident", pitch=.001),
    lambda m: assembly.mate(m, None, None, "screw", pitch=.001, ratio=(1, 2)),
    lambda m: assembly.mate(m, None, None, "hinge"),
    lambda m: assembly.mate(m, 1, 2, "width"),                                     # width: pairs
    lambda m: assembly.mate(m, (1, 2), (3, 4), "width", position="side"),
    lambda m: assembly.mate(m, (1, 2), (3, 4), "width", position=("percent", 1.5)),
    lambda m: assembly.mate(m, (1, 2), (3, 4), "width", flip=True),               # flip needs a value
    lambda m: assembly.mate(m, 1, 2, "slot", position=("distance", -1)),
    lambda m: assembly.mate(m, 1, 2, "symmetric"),                                 # plane required
    lambda m: assembly.mate(m, 1, 2, "coincident", plane=3),
    lambda m: assembly.mate(m, 1, 2, "linear_coupler"),                            # ratio required
    lambda m: assembly.mate(m, 1, 2, "linear_coupler", ratio=(0, 1)),
    lambda m: assembly.mate(m, 1, 2, "lock", distance=.01),
    lambda m: assembly.mate(m, 1, 2, "universal_joint", flip=True),
    lambda m: assembly.mate(m, 1, 2, "hinge", limits=(0, 1)),
    lambda m: assembly.mate(m, 1, 2, "cam"),
    lambda m: assembly.mate(m, None, 2, "cam"),
    lambda m: assembly.mate(m, 1, 2, "cam", flip=True),
    lambda m: assembly.mate(m, 1, 2, "cam", ratio=(1,2)),
    lambda m: assembly.component_linear_pattern(m, [1], 2, 1, .01),                  # count >= 2
    lambda m: assembly.component_linear_pattern(m, [1], 2, 3, 0),
    lambda m: assembly.component_linear_pattern(m, [1], 2, 3, .01, count2=2),        # needs direction2
    lambda m: assembly.component_linear_pattern(m, [], 2, 3, .01),
    lambda m: assembly.component_circular_pattern(m, [1], 2, 1),
    lambda m: assembly.component_circular_pattern(m, [1], 2, 3, 7.0),
    lambda m: assembly.component_circular_pattern(m, [1], 2, 3, equal_spacing=False),
    lambda m: assembly.component_circular_pattern(m, [1], 2, 5, math.pi, equal_spacing=False),
    lambda m: assembly.component_feature_pattern(m, [1], None),
    lambda m: assembly.component_sketch_pattern(m, [1], 2, reference="corner"),
    lambda m: assembly.mirror_components(m, [], 2),
    lambda m: assembly.drive(m, object()),                                          # to= or by=
    lambda m: assembly.drive(m, object(), 1., by=1.),
    lambda m: assembly.drive(m, object(), by=.1, step=0),
])
def test_rejected_before_native_call(call):
    with pytest.raises(ValueError):
        call(Untouchable())


# ------------------------------------------------------------------ Toolbox database (read-only)

def _toolbox_db():
    """The installed Toolbox database: SWPY_TOOLBOX_DB, else 'Toolbox Data Location' of the newest
    SOLIDWORKS in the registry."""
    path = os.environ.get("SWPY_TOOLBOX_DB")
    if not path and sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SolidWorks") as key:
                versions = sorted(winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0]))
            for v in reversed([v for v in versions if v.upper().startswith("SOLIDWORKS 20")]):
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\SolidWorks\{v}\General") as key:
                    root = winreg.QueryValueEx(key, "Toolbox Data Location")[0]
                path = os.path.join(root, "lang", "english", "swbrowser.sldedb")
                break
        except OSError:
            path = None
    if not path or not os.path.isfile(path):
        pytest.skip("no SOLIDWORKS Toolbox database installed")
    from swpy import toolbox
    return toolbox, toolbox.Database(path)


# Types whose tables name configuration/data tables the vendor database does not contain
# (Toolbox itself cannot size them either): 4 ISO hexalobular screws, 1 MIL type.
_TOOLBOX_BROKEN = {"ISO": 4, "MIL": 1}


@pytest.mark.parametrize("standard", ["GB", "ISO", "DIN", "Ansi Metric", "Ansi Inch", "JIS"])
def test_toolbox_every_type_evaluates(standard):
    """Every part type: first, middle and last size evaluate to numeric dimensions and suppression
    lists. A new database version that changes the syntax fails here, not in a generated part."""
    toolbox, db = _toolbox_db()
    broken = []
    for name in db.types(standard):
        try:
            sizes = toolbox._Evaluator(db, standard, name, None, {}).run().sizes
            assert sizes, name
            for size in {sizes[0], sizes[len(sizes) // 2], sizes[-1]}:
                e = toolbox._Evaluator(db, standard, name, size, {}, lenient=True).run()
                assert e.dimensions(), (name, size)
                e.suppression()
        except toolbox.ToolboxError as err:
            assert "no table" in str(err), (name, str(err))
            broken.append(name)
    assert len(broken) == _TOOLBOX_BROKEN.get(standard, 0), broken


def test_toolbox_values_follow_the_database():
    toolbox, db = _toolbox_db()
    toolbox._db = db
    try:
        assert int(float(db.version)) == toolbox.DB_MAJOR
        assert toolbox.find("GB/T 70.1") == "Hex GB/T70.1-2000"                 # spaces ignored
        with pytest.raises(ValueError, match="types match"):
            toolbox.find("GB/T 6176")                                           # two types: ambiguous
        nut = toolbox.values("GB/T 6170", "M8")
        # the table names the width across flats 'Inside_Diameter'; the database maps it to s@Sketch1
        assert nut["dimensions"] == {"D@ThreadCosmetic1": 8.0, "s@Sketch1": 13.0, "m@BaseNut": 6.8,
                                     "D@Sketch1": 6.647, "D1@EndChamfer": 0.6765}
        assert nut["configuration"] == "GB_FASTENER_NUT_SNAB1 M8-C"
        assert nut["unsuppress"] == ["ThreadCosmetic1"] and nut["suppress"] == ["Cut-Revolve10", "LPattern10"]
        opts = toolbox.options("GB/T 70.1", "M6")
        assert opts["length"][:4] == ["10", "12", "16", "20"] and "Cosmetic" in opts["thread_display"]
        assert toolbox.values("GB/T 70.1", "M6", length=40)["dimensions"]["b@ThreadCosmetic1"] == 24.0  # 2d+12
        assert toolbox.values("GB/T 70.1", "M6", length=20, thread_display="Schematic")["unsuppress"] == \
            ["Cut-Revolve10", "LPattern10"]
        with pytest.raises(ValueError, match="choose length"):
            toolbox.values("GB/T 70.1", "M6")
        with pytest.raises(ValueError, match="length=21 not available"):
            toolbox.values("GB/T 70.1", "M6", length=21)
        with pytest.raises(ValueError, match="no option lenght"):
            toolbox.values("GB/T 70.1", "M6", lenght=20)
        with pytest.raises(ValueError, match="no size 'M7'"):
            toolbox.values("GB/T 6170", "M7")
        assert toolbox.options("GB/T 5782", "M10")["length"][0] == "45"        # shorter: GB/T 5783
    finally:
        toolbox._db = None


# ------------------------------------------------------------------ documents
@pytest.mark.parametrize("call,error", [
    (lambda: documents.new("drawing"), ValueError),
    (lambda: documents.new("part", units="mmgs"), ValueError),
    (lambda: documents.new("part", r"C:\no\such.prtdot"), FileNotFoundError),
    (lambda: documents.open_doc(r"C:\x\bracket.step"), ValueError),
    (lambda: documents.open_doc(r"C:\no\such.SLDPRT"), FileNotFoundError),
    (lambda: documents.close(Untouchable(), save=True, discard=True), ValueError),
    (lambda: documents.set_units(Untouchable(), "mmgs"), ValueError),
    (lambda: build.delete_features(Untouchable(), []), ValueError),
])
def test_document_arguments_rejected(call, error):
    with pytest.raises(error):
        call()


class FakeEdge:
    interfaces = ("IEdge",)

    def __getattr__(self, name):
        raise AssertionError(f"native access ({name!r}) before argument validation")


E = FakeEdge()


# ------------------------------------------------------------------ sheet metal
@pytest.mark.parametrize("call,error", [
    (lambda: sheetmetal.edge_flange(Untouchable(), [], 0.01), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), ["edge"], 0.01), TypeError),
    (lambda: sheetmetal.edge_flange(Untouchable(), E, 0), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), E, 0.01, math.pi), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), E, 0.01, length_from="virtual"), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), E, 0.01, position="center"), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), E, 0.01, bend_radius=0), ValueError),
    (lambda: sheetmetal.edge_flange(Untouchable(), [E, FakeEdge()], 0.01), ValueError),       # not 'inner'
    (lambda: sheetmetal.miter_flange(Untouchable(), None, E, gap=-1e-3), ValueError),
    (lambda: sheetmetal.miter_flange(Untouchable(), None, E, position="bend_sharp"), ValueError),
    (lambda: sheetmetal.hem(Untouchable(), E, "double", length=0.006), ValueError),
    (lambda: sheetmetal.hem(Untouchable(), E, "open", length=0.006), ValueError),             # gap missing
    (lambda: sheetmetal.hem(Untouchable(), E, "closed", length=0.006, gap=0.001), ValueError),
    (lambda: sheetmetal.hem(Untouchable(), E, "rolled", angle=7.0, radius=0.002), ValueError),
    (lambda: sheetmetal.hem(Untouchable(), E, "tear_drop", angle=3.5, radius=-0.002), ValueError),
    (lambda: sheetmetal.sketched_bend(Untouchable(), None, (0, 0)), ValueError),
    (lambda: sheetmetal.sketched_bend(Untouchable(), None, (0, 0, 0), 0), ValueError),
    (lambda: sheetmetal.sketched_bend(Untouchable(), None, (0, 0, 0), position="sharp"), ValueError),
    (lambda: sheetmetal.lofted_bend(Untouchable(), [None], 0.001), ValueError),
    (lambda: sheetmetal.lofted_bend(Untouchable(), [None, None], 0), ValueError),
    (lambda: sheetmetal.lofted_bend(Untouchable(), [None, None], 0.001, formed=False, bends=0), ValueError),
    (lambda: sheetmetal.convert_to_sheet_metal(Untouchable(), None, 0, 0.001), ValueError),
    (lambda: sheetmetal.convert_to_sheet_metal(Untouchable(), None, 0.002, 0.001, gap=-1e-3), ValueError),
    (lambda: sheetmetal.break_corner(Untouchable(), E, 0.005, "round"), ValueError),
    (lambda: sheetmetal.break_corner(Untouchable(), E, 0), ValueError),
    (lambda: sheetmetal.export_flat_pattern(Untouchable(), r"C:\x\plate.step"), ValueError),
])
def test_sheet_metal_arguments_rejected(call, error):
    with pytest.raises(error):
        call()


# ------------------------------------------------------------------ motion studies
_STUDY = motion.MotionStudy(Untouchable(), Untouchable(), Untouchable())


@pytest.mark.parametrize("call", [
    lambda: motion.motion_study(Untouchable(), kind="cosmos"),
    lambda: motion.motion_study(Untouchable(), "Model"),
    lambda: motion.motion_study(Untouchable(), ""),
    lambda: _STUDY.motor(None, 1.0),
    lambda: _STUDY.motor(E),                                         # no mode
    lambda: _STUDY.motor(E, 1.0, distance=0.1, duration=1),          # two modes
    lambda: _STUDY.motor(E, distance=0.1),                           # no duration
    lambda: _STUDY.motor(E, distance=0.1, duration=1, start=-1),
    lambda: _STUDY.motor(E, amplitude=0.1),                          # no frequency
    lambda: _STUDY.motor(E, 1.0, duration=1),
    lambda: _STUDY.motor(E, 0.0),
    lambda: _STUDY.motor(E, float("nan")),
    lambda: setattr(_STUDY, "duration", 0),
    lambda: _STUDY.gravity("down"),
    lambda: _STUDY.gravity("-z", 0),
    lambda: _STUDY.force(E, 0),
    lambda: _STUDY.force(None, 1.0),
    lambda: _STUDY.mate_load(None),
    lambda: _STUDY.mate_load(E),                                     # an edge, not a mate
    lambda: _STUDY.spring(E, E, 0, 0.02),
    lambda: _STUDY.spring(E, E, 1.0, 0),
    lambda: _STUDY.spring(E, E, float("inf"), 0.02),
    lambda: _STUDY.spring(None, E, 1.0, 0.02),
    lambda: motion.rotation_about([1, 0, 0, 0, 1, 0, 0, 0, 1], [1, 0, 0, 0, 1, 0, 0, 0, 1], (0, 0, 0)),
])
def test_motion_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize("angle", [0.0, 0.3, -2.0, 3.0])
@pytest.mark.parametrize("axis", ["x", "z"])
def test_rotation_about(angle, axis):
    """Transform2 rows are the images of the component axes: a turn by angle about the axis from
    any start orientation is read back with its sign."""
    c, s = math.cos(angle), math.sin(angle)
    turn = [[1, 0, 0], [0, c, s], [0, -s, c]] if axis == "x" else [[c, s, 0], [-s, c, 0], [0, 0, 1]]
    c0, s0 = math.cos(0.7), math.sin(0.7)
    start = [[c0, s0, 0], [-s0, c0, 0], [0, 0, 1]] if axis == "x" else [[1, 0, 0], [0, c0, s0], [0, -s0, c0]]
    # a component vector v goes to v R0 at the start; turning the world about the axis: v R0 T
    end = [[sum(start[i][k] * turn[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    flat = lambda m: [x for row in m for x in row] + [0.1, 0.2, 0.3, 1, 0, 0, 0]
    vec = (1, 0, 0) if axis == "x" else (0, 0, 1)
    assert motion.rotation_about(flat(start), flat(end), vec) == pytest.approx(angle, abs=1e-12)


def test_document_unit_names():
    assert set(documents.UNITS) == {"mm", "cm", "m", "inch"}
    assert documents.UNITS["mm"] == c.swUnitSystem_e.swUnitSystem_MMGS


# ------------------------------------------------------------------ configurations / design tables
class _Dim:
    def __init__(self, kind):
        self.kind = kind

    def GetType(self):
        return self.kind


class _DimModel:
    """Model stand-in whose document knows one linear (D1@Boss) and one angular (A1@Sketch) dimension."""

    class doc:
        @staticmethod
        def Parameter(name):
            return {"D1@Boss": _Dim(0), "A1@Sketch": _Dim(1)}.get(name)


@pytest.mark.parametrize("header,value,text", [
    ("D1@Boss", 0.025, "0.025m"),
    ("D1@Boss", "25mm", "25mm"),
    ("A1@Sketch", math.pi / 6, f"{math.degrees(math.pi / 6)!r}deg"),
    ("$STATE@Cut-Extrude1", True, "S"),
    ("$STATE@Cut-Extrude1", False, "U"),
    ("$STATE@bracket<2>", False, "R"),
    ("$state@bracket<2>", True, "S"),
    ("$COLOR", 15000804, "15000804"),
    ("$DESCRIPTION", None, ""),
])
def test_configuration_value_text(header, value, text):
    """Python values become design-table text: SI floats on dimensions carry their unit, a bool on
    $STATE means suppressed (U or R otherwise, by feature or component), None clears."""
    assert configurations._text(_DimModel(), header, value) == text


@pytest.mark.parametrize("header,value,error", [
    ("$DESCRIPTION", True, TypeError),
    ("D1@Boss", float("nan"), ValueError),
    ("Missing@Feature", 0.01, KeyError),
    ("D1@Boss", [1], TypeError),
])
def test_configuration_value_rejected(header, value, error):
    with pytest.raises(error):
        configurations._text(_DimModel(), header, value)


@pytest.mark.parametrize("name,ref", [("bracket-2", "bracket<2>"), ("sub-asm-1", "sub-asm<1>"),
                                      ("top-1/bolt-3", "bolt<3>")])
def test_component_ref(name, ref):
    assert configurations.component_ref(name) == ref


def test_component_ref_rejected():
    with pytest.raises(ValueError):
        configurations.component_ref("bracket")


@pytest.mark.parametrize("call", [
    lambda: configurations.create_design_table(Untouchable(), {}),
    lambda: configurations.create_design_table(Untouchable(), {"": {"D1@Boss": 1}}),
    lambda: configurations.create_design_table(Untouchable(), {"A": {"": 1}}),
    lambda: configurations.create_design_table(Untouchable(), {"A": [("D1@Boss", 1)]}),
    lambda: configurations.DesignTable(Untouchable()).update({}),
    lambda: configurations.set_params(Untouchable(), "", {"D1@Boss": 1}),
    lambda: configurations.set_params(Untouchable(), "A", {}),
])
def test_configuration_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


def test_design_table_columns():
    assert [configurations._column(i) for i in (0, 1, 25, 26, 27, 701, 702)] == \
        ["A", "B", "Z", "AA", "AB", "ZZ", "AAA"]


# ------------------------------------------------------------------ drawing annotations
_U = Untouchable()


@pytest.mark.parametrize("call", [
    lambda: drawing.tolerance(_U, "loose"),
    lambda: drawing.tolerance(_U, "bilateral", 0.1),                      # no upper
    lambda: drawing.tolerance(_U, "bilateral", 0.2, 0.1),                 # lower > upper
    lambda: drawing.tolerance(_U, "symmetric"),
    lambda: drawing.tolerance(_U, "symmetric", upper=-1e-4),
    lambda: drawing.tolerance(_U, "fit"),                                 # no fit class
    lambda: drawing.tolerance(_U, "limit", float("nan"), 1e-4),
    lambda: drawing.dimension(_U, _U, E, kind="angular"),                 # one edge
    lambda: drawing.dimension(_U, _U, E, kind="chamfer"),
    lambda: drawing.dimension(_U, _U, E, kind="ordinate"),
    lambda: drawing.surface_finish(_U, _U, E, (0, 0), "Ra 1.6", kind="ground"),
    lambda: drawing.surface_finish(_U, _U, E, (0, 0), ""),
    lambda: drawing.datum(_U, _U, E, "", (0, 0)),
    lambda: drawing.geometric_tolerance(_U, _U, E, "wobble", 1e-5, at=(0, 0)),
    lambda: drawing.geometric_tolerance(_U, _U, E, "flatness", 1e-5, at=(0, 0), material="max"),
    lambda: drawing.geometric_tolerance(_U, _U, E, "position", 1e-5, ["A", "B", "C", "D"], at=(0, 0)),
    lambda: drawing.table(_U, [], (0, 0)),
    lambda: drawing.table(_U, [[]], (0, 0)),
    lambda: drawing.table(_U, [["a", "b"]], (0, 0), widths=[.01]),              # one width for two columns
    lambda: drawing.table(_U, [["a"]], (0, 0), widths=[0.]),
    lambda: drawing.table(_U, [["a"]], (0, 0), row_height=-1.),
    lambda: drawing.balloons(_U, _U, layout="spiral"),
    lambda: drawing.balloons(_U, _U, style="cloud"),
    lambda: drawing.table(_U, [["a", "b"]], (0, 0), merge=[(0, 0, 1, 1)]),         # past the last row
    lambda: drawing.table(_U, [["a"]], (0, 0), border="heavy"),
    lambda: drawing.frame(_U, margin=0.),
    lambda: drawing.view_arrow(_U, (0, 0), "B", direction=(0, 0)),
    lambda: drawing.view_arrow(_U, (0, 0), " "),
    lambda: drawing.axis_line(_U, _U, (.1, .1), (.1, .1)),
    lambda: drawing.export(_U, "x.jpg", options={"zoom": 2}),
    lambda: build.curve_sketch(_U, []),
    lambda: build.curve_sketch(_U, [object()]),
    lambda: drawing.add_view(_U, "x.SLDASM", scale=0),
    lambda: drawing.add_view(_U, "x.SLDASM", scale=(1, 0)),
    lambda: drawing.add_view(_U, "x.SLDASM", scale=(1, 1.5, 2)),
    lambda: __import__("swpy.assembly").assembly.add_component(_U, "x.SLDPRT", anchor="corner"),
    lambda: __import__("swpy.assembly").assembly.add_components(_U, [("x.SLDPRT",)]),
    lambda: __import__("swpy.assembly").assembly.add_components(_U, [("x.step", (0, 0, 0))]),
    lambda: __import__("swpy.assembly").assembly.add_components(_U, [("x.SLDPRT", (0, 0))]),
    lambda: __import__("swpy.assembly").assembly._rotation([1, 0, 0, 0, 1, 0]),
    lambda: __import__("swpy.assembly").assembly._rotation([2, 0, 0, 0, 1, 0, 0, 0, 1]),
    lambda: __import__("swpy.assembly").assembly._rotation([[1, 0, 0], [0, 1, 0], [0, 0, -1]]),   # mirror
    lambda: documents.import_file("x.SLDPRT"),
    lambda: documents.import_file("x.step", structure="flat"),
    lambda: documents.import_file("x.step", units="furlong"),
    lambda: documents.import_file("x.step", heal="yes"),
    lambda: __import__("swpy.assembly").assembly.add_components(_U, [("x.SLDPRT", (0, 0, 0))], anchor="corner"),
    lambda: __import__("swpy.assembly").assembly.add_components(_U, [{"path": "x.SLDPRT", "where": (0, 0, 0)}]),
    lambda: __import__("swpy.assembly").assembly.replace_component(_U, _U, "x.step"),
    lambda: documents._state_names([]),
    lambda: documents._state_names(["ok", ""]),
    lambda: documents.add_display_state(_U, ""),
    lambda: documents.set_color(_U, (1, 0, 0), transparency=2),
    lambda: documents.set_color(_U, (1, 0, 0), display_state=[]),
    lambda: documents.remove_appearance(_U, display_state=5),
    lambda: documents.pack_and_go(_U, "out", prefix="a/b"),
    lambda: documents.save_imported(_U, "x.SLDASM", on_conflict="skip"),
    lambda: __import__("swpy.assembly").assembly.rename_component_file(_U, _U, ""),
    lambda: __import__("swpy.assembly").assembly.rename_component_file(_U, _U, "a:b"),
    lambda: __import__("swpy.simulation").simulation.static_study(_U, ""),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).force(_U),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).force(_U, (1, 0, 0), normal=5),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).force(_U, (0, 0, 0)),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).force(_U, (1, 2)),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).pressure(_U, 0),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).gravity((0, 0, 0)),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).mesh(quality="fine"),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).stress("vm"),
    lambda: __import__("swpy.simulation").simulation.Study(_U, _U).displacement("x"),
    lambda: __import__("swpy.assembly").assembly.explode_step(_U, _U, .01, "w"),
    lambda: __import__("swpy.assembly").assembly.explode_step(_U, _U, .01, "y", axis="xy"),
    lambda: __import__("swpy.assembly").assembly.explode_step(_U, _U, -.01, "y"),
    lambda: __import__("swpy.assembly").assembly.explode_step(_U, _U, 0, "y"),
    lambda: documents.set_decal(_U, "missing.png", _U),
    lambda: documents.set_decal(_U, __file__, _U),
    lambda: __import__("swpy.render").render.add_camera(_U, (0, 0, 0), (0, 0, 0)),
    lambda: __import__("swpy.render").render.add_camera(_U, "far", (0, 0, 0)),
    lambda: __import__("swpy.render").render.set_scene(_U),
    lambda: __import__("swpy.render").render.set_scene(_U, background=(2, 0, 0)),
    lambda: __import__("swpy.render").render.set_scene(_U, background=(1, 0, 0), gradient=((1, 1, 1), (0, 0, 0))),
    lambda: __import__("swpy.render").render.render(_U, "x.png", quality="ultra"),
    lambda: __import__("swpy.assembly").assembly.add_envelope(_U, __file__, at="here"),
    lambda: __import__("swpy.assembly").assembly.add_mate_reference(_U, "", _U),
    lambda: __import__("swpy.assembly").assembly.add_mate_reference(_U, "r", _U, kind="glue"),
    lambda: __import__("swpy.assembly").assembly.add_mate_reference(_U, "r", _U, align="up"),
    lambda: __import__("swpy.assembly").assembly.add_mate_reference(_U, "r", _U, tertiary=_U),
    lambda: __import__("swpy.assembly").assembly.add_speedpak(_U, "mesh"),
    lambda: __import__("swpy.assembly").assembly.add_speedpak(_U, "geometry", 1.5),
    lambda: __import__("swpy.featureworks").featureworks.recognize_features(_U, ["sweep"]),
    lambda: __import__("swpy.featureworks").featureworks.recognize_features(_U, []),
    lambda: build.dome(_U, _U, 0),
    lambda: build.dome(_U, [], .005),
    lambda: drawing.weld_symbol(_U, _U, "GLUE"),
    lambda: drawing.weld_symbol(_U, _U, "FILL", contour="wavy"),
    lambda: drawing.weld_symbol(_U, _U, "FILL", field="sideways"),
    lambda: drawing.weld_symbol(_U, None),
    lambda: drawing.bend_table(_U, _U, (0, 0), start=""),
    lambda: mold.draft_analysis(_U, (0, 0, 0)),
    lambda: mold.draft_analysis(_U, (0, 1, 0), math.radians(95)),
    lambda: mold.undercut_analysis(_U, (0, 1, 0), offset=0),
    lambda: __import__("swpy.render").render.zebra(_U, stripes=0),
    lambda: __import__("swpy.render").render.zebra(_U, ratio=1.5),
    lambda: __import__("swpy.render").render.zebra(_U, colors=((0, 0, 0),)),
    lambda: assembly.collides(_U, {}),
    lambda: assembly.collides(_U, {"a-1": (0, 0)}),
    lambda: assembly.collisions(_U, {}),
    lambda: documents.set_color(_U, (1, 0)),
    lambda: documents.set_color(_U, (1, 0, 2)),
])
def test_drawing_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


def test_rotation_forms():
    """add_components rotations: None is the identity, 3 rows and 9 numbers are the same matrix."""
    rot = __import__("swpy.assembly").assembly._rotation
    assert rot(None) == [1, 0, 0, 0, 1, 0, 0, 0, 1]
    assert rot([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]) == rot([0, 1, 0, -1, 0, 0, 0, 0, 1]) == [0, 1, 0, -1, 0, 0, 0, 0, 1]


def test_missing_component_file():
    with pytest.raises(FileNotFoundError):
        __import__("swpy.assembly").assembly.add_components(_U, [("no/such/part.SLDPRT", (0, 0, 0))])
    with pytest.raises(FileNotFoundError):
        documents.import_file("no/such/part.step")


def test_gtol_symbols_complete():
    assert {"flatness", "parallelism", "perpendicularity", "position", "total_runout"} <= set(drawing.GTOL_SYMBOLS)


# ------------------------------------------------------------------ weldments
from swpy import weldments  # noqa: E402


@pytest.mark.parametrize("call", [
    lambda: weldments.structural_member(_U, E, "iso", "pipe", "x", corner="round"),
    lambda: weldments.structural_member(_U, E, "iso", "pipe", "x", angle=float("nan")),
    lambda: weldments.structural_member(_U, None, "iso", "pipe", "x"),
    lambda: weldments.structural_member(_U, [], "iso", "pipe", "x"),
    lambda: weldments.trim(_U, [], E),
    lambda: weldments.trim(_U, E, E, gap=-1),
    lambda: weldments.end_cap(_U, [], .005),
    lambda: weldments.end_cap(_U, E, 0),
    lambda: weldments.end_cap(_U, E, .005, offset=-.001),
    lambda: weldments.gusset(_U, E, E, .005, .06, .06, location="top"),
    lambda: weldments.gusset(_U, E, E, .005, .06, .06, sides="left"),
    lambda: weldments.gusset(_U, E, E, 0, .06, .06),
    lambda: weldments.gusset(_U, None, E, .005, .06, .06),
    lambda: weldments.cosmetic_weld_bead(_U, [], E, .003),
    lambda: weldments.cosmetic_weld_bead(_U, E, E, 0),
    lambda: weldments.cosmetic_weld_bead(_U, E, E, float("nan")),
    lambda: weldments.fillet_weld_bead(_U, None, E, .003),
    lambda: weldments.fillet_weld_bead(_U, E, E, -1),
])
def test_weldment_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


# ------------------------------------------------------------------ curve / sketch / table patterns
@pytest.mark.parametrize("call", [
    lambda: build.curve_pattern(_U, E, E, 1),
    lambda: build.curve_pattern(_U, E, E, 2.0),
    lambda: build.curve_pattern(_U, E, E, 3, 0),
    lambda: build.curve_pattern(_U, E, E, 3, float("inf")),
    lambda: build.curve_pattern(_U, E, E, 3, alignment="normal"),
    lambda: build.curve_pattern(_U, E, E, 3, method="project"),
    lambda: build.curve_pattern(_U, [], E, 3),
    lambda: build.fill_pattern(_U, [], E, E, .02),
    lambda: build.fill_pattern(_U, E, None, E, .02),
    lambda: build.fill_pattern(_U, E, E, None, .02),
    lambda: build.fill_pattern(_U, E, E, E, 0),
    lambda: build.fill_pattern(_U, E, E, E, float("inf")),
    lambda: build.fill_pattern(_U, E, E, E, .02, margin=-.001),
    lambda: build.fill_pattern(_U, E, E, E, .02, loop_spacing=0),
    lambda: build.sketch_pattern(_U, [], E),
    lambda: build.sketch_pattern(_U, E, None),
    lambda: build.table_pattern(_U, E, [], E),
    lambda: build.table_pattern(_U, E, [(0, 0)], E),
    lambda: build.table_pattern(_U, E, [(0, 0, float("nan"))], E),
    lambda: build.table_pattern(_U, E, [(0, 0, 0), (0, 0, 0)], E),
    lambda: build.table_pattern(_U, E, [(0, 0, 0)], None),
    lambda: build.table_pattern(_U, None, [(0, 0, 0)], E),
])
def test_driven_pattern_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


# ------------------------------------------------------------------ sheet metal: jog, closed corner, gusset
@pytest.mark.parametrize("call", [
    lambda: sheetmetal.jog(_U, E, (0, 0, 0), 0),
    lambda: sheetmetal.jog(_U, E, (0, 0, 0), .005, math.pi),
    lambda: sheetmetal.jog(_U, E, (0, 0, 0), .005, dimension="overall"),
    lambda: sheetmetal.jog(_U, E, (0, 0, 0), .005, position="middle"),
    lambda: sheetmetal.jog(_U, E, (0, 0), .005),
    lambda: sheetmetal.jog(_U, E, (0, 0, 0), .005, bend_radius=0),
    lambda: sheetmetal.closed_corner(_U, E, E, "mitre"),
    lambda: sheetmetal.closed_corner(_U, E, E, gap=0),
    lambda: sheetmetal.closed_corner(_U, [], E),
    lambda: sheetmetal.closed_corner(_U, E, None),
    lambda: sheetmetal.gusset(_U, E, E, 0, .01, .002, offset=.03),
    lambda: sheetmetal.gusset(_U, E, E, .005, .01, .002, offset=-.001),
    lambda: sheetmetal.gusset(_U, E, E, .005, .01, .002, offset=.03, back="square"),
    lambda: sheetmetal.gusset(_U, None, E, .005, .01, .002, offset=.03),
])
def test_sheet_metal_jog_corner_gusset_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


# ------------------------------------------------------------------ component features (R4)
from swpy import assembly as _assembly  # noqa: E402


@pytest.mark.parametrize("call", [
    lambda: _assembly.component_feature(None, "Front Plane"),
    lambda: _assembly.component_feature(E, "Front Plane"),          # an edge, not a component
    lambda: _assembly.component_plane(None, "Front Plane"),
    lambda: _assembly.component_axis(None, "Axis1"),
])
def test_component_feature_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


class _Xf:
    def __init__(self, a):
        self.ArrayData = a


class _Comp:
    interfaces = ("IComponent2",)

    def __init__(self, a):
        self.Transform2 = _Xf(a)


def test_component_point_row_vector_convention():
    """p' = s p R + T with R's rows as stored (the convention IMathUtility applies; the rotated
    instance in debug/r4_geometry maps +z to the third row)."""
    c = _Comp([0, 1, 0, -1, 0, 0, 0, 0, 1, .1, .2, .3, 2.0, 0, 0, 0])     # +x -> +y, +y -> -x, scale 2
    assert _assembly.component_point(c, (1, 0, 0)) == pytest.approx((.1, 2.2, .3))
    assert _assembly.component_point(c, (0, 1, 0)) == pytest.approx((-1.9, .2, .3))
    assert _assembly.component_direction(c, (0, 0, 1)) == pytest.approx((0, 0, 1))
    assert _assembly.component_direction(c, (1, 0, 0)) == pytest.approx((0, 1, 0))

class _Seg:
    interfaces = ("ISketchSegment",)


class _Edge:
    interfaces = ("IEdge",)


class _Feat:
    interfaces = ("IFeature",)


@pytest.mark.parametrize("d1,d2", [
    ([], None),                                     # no curves
    ([_Feat()], None),                              # one direction needs two curves
    ([[_Seg()], [_Seg(), _Seg()]], [_Feat()]),      # two segment groups: the R5 crash
    ([_Seg(), _Seg()], None),                       # two bare segments = two groups
    ([_Feat(), [_Seg()]], [[_Seg()]]),              # groups in both directions
    ([[_Seg(), _Edge()]], [_Feat()]),               # a segment list may hold only segments
    ([[]], [_Feat()]),                              # empty segment list
    (["Sketch1", _Feat()], None),                   # names are not curves
    ([_Body(), _Feat()], None),                     # bodies are not curves
])
def test_boundary_surface_arguments_rejected(d1, d2):
    with pytest.raises(ValueError):
        build.boundary_surface(Untouchable(), d1, d2)


def test_boundary_surface_trim_needs_direction2():
    with pytest.raises(ValueError):
        build.boundary_surface(Untouchable(), [_Feat(), _Feat()], trim=True)



# ------------------------------------------------------------------ B54 argument checks
@pytest.mark.parametrize("kw", [
    dict(orientation="spiral"),
    dict(orientation="direction"),                               # direction= missing
    dict(direction=_Feat()),                                     # direction= without orientation="direction"
    dict(orientation="guide"),                                   # no guide curve
    dict(orientation="guides", guides=[_Feat()]),                # needs two
    dict(orientation="min_twist", twist=.5),                     # twist only with "path"
    dict(orientation="guide", guides=[_Feat()], keep_normal=True),
    dict(twist=.5, guides=[_Feat()]),                            # SOLIDWORKS drops the guides
    dict(circular_diameter=.01, profile=None, orientation="min_twist"),
    dict(circular_diameter=.01, profile=None, align_end_faces=True),
])
def test_sweep_orientation_rejected(kw):
    profile = kw.pop("profile", _Feat())
    with pytest.raises(ValueError):
        build.sweep(Untouchable(), profile, _Feat(), **kw)
    if "align_end_faces" not in kw:
        with pytest.raises(ValueError):
            build.surface_sweep(Untouchable(), profile, _Feat(), **kw)


def test_sweep_orientation_codes():
    o = build._sweep_orientation
    assert o("path", None, 0., False, None) == (0, 0)
    assert o("guide", None, 0., False, [_Feat()]) == (2, 0)
    assert o("guides", None, 0., False, [_Feat(), _Feat()]) == (3, 0)
    assert o("min_twist", None, 0., False, None) == (0, 10)
    assert o("direction", _Feat(), 0., False, None) == (0, 0)       # set afterwards on the feature data
    assert o("path", None, .5, False, None) == (8, 0)
    assert o("path", None, .5, True, None) == (9, 0)


@pytest.mark.parametrize("kw", [
    dict(start_normal=True, start_tangency="faces"),
    dict(end_tangency="tangent"),
    dict(start_weight=1.),                                       # weight needs a tangency at that end
    dict(end_tangency="faces", end_weight=-1.),
    dict(start_tangency="normal", start_weight=math.nan),
    dict(guide_influence="everywhere"),
    dict(cut=True, guide_influence="global"),
    dict(cut=True, start_normal=True, start_weight=2.),
])
def test_loft_ends_rejected(kw):
    with pytest.raises(ValueError):
        build.loft(Untouchable(), [_Feat(), _Feat()], **kw)


def test_surface_loft_has_no_curvature_end():
    with pytest.raises(ValueError, match="curvature"):
        build.surface_loft(Untouchable(), [_Feat(), _Feat()], end_tangency="curvature")
    with pytest.raises(TypeError):
        build.surface_loft(Untouchable(), [_Feat(), _Feat()], start_weight=2.)


@pytest.mark.parametrize("kw", [dict(draft=0.), dict(draft=math.pi / 2), dict(draft=math.nan),
                                dict(draft_outward=True), dict(draft_from_wall=True)])
def test_rib_draft_rejected(kw):
    with pytest.raises(ValueError):
        build.rib(Untouchable(), _Feat(), .002, **kw)


class _ShellFeature:
    def __init__(self, count):
        self.count = count

    def GetTypeName2(self):
        return "Shell"

    def GetDefinition(self):
        feature = self

        class Data:
            def GetMultipleThicknessFacesCount(self):
                return feature.count
        return Data()


@pytest.mark.parametrize("kw", [dict(), dict(thickness=0.), dict(alternate=[.003, -1.]), dict(alternate=[.003])])
def test_edit_shell_rejected(kw):
    with pytest.raises(ValueError):
        build.edit_shell(Untouchable(), _ShellFeature(2), **kw)


def test_component_state_checked_first():
    with pytest.raises(ValueError):
        assembly.set_component_state(Untouchable(), object(), "hidden")


@pytest.mark.parametrize("path,options", [
    ("a.step", {"ap": 242}), ("a.step", {"binary": True}), ("a.stl", {"units": "furlong"}),
    ("a.stl", {"quality": "draft"}), ("a.x_t", {"ap": 214}),
])
def test_export_options_rejected(path, options):
    with pytest.raises(ValueError):
        drawing.export(Untouchable(), path, options=options)


def test_export_on_warning_checked():
    with pytest.raises(ValueError):
        drawing.export(Untouchable(), "a.step", on_warning="shout")
    with pytest.raises(ValueError):
        drawing.save(Untouchable(), "a.sldprt", on_warning="shout")


def test_save_warning_names():
    with pytest.warns(drawing.SaveWarning, match="RebuildError"):
        assert drawing._warned("x", 1, "warn") == ["RebuildError"]
    assert drawing._warned("x", 0, "raise") == []
    with pytest.raises(build.FeatureError, match="ViewsNeedUpdate"):
        drawing._warned("x", 4, "raise")
    assert drawing._warned("x", 1 | 4, "ignore") == ["RebuildError", "ViewsNeedUpdate"]


# ------------------------------------------------------------------ B55 argument checks
@pytest.mark.parametrize("args", [
    ((0, 0), (.04, 0), (.02, 0), .5),            # control on the chord line
    ((0, 0), (.04, 0), (.06, 0), .5),            # ... beyond it
    ((0, 0), (.04, 0), (.02, .02), 0.),          # rho outside (0, 1)
    ((0, 0), (.04, 0), (.02, .02), 1.),
    ((0, 0), (.04, 0), (.02, .02), math.nan),
])
def test_conic_rejected(args):
    with pytest.raises(ValueError):
        build.Sketch.conic(Untouchable(), *args)


@pytest.mark.parametrize("kw", [
    dict(layout="hexagonal"), dict(layout="polygon", sides=2), dict(layout="polygon", sides=4.0),
    dict(stagger=.5), dict(layout="perforated", stagger=0.), dict(layout="perforated", stagger=math.pi),
    dict(spacing=0.), dict(margin=-.001), dict(loop_spacing=math.inf),
    dict(count=0), dict(count=2.0), dict(count=True), dict(count=3, layout="perforated"),
    dict(seed_cut=("circle", .004)),                       # seed cut with features
    dict(features=None), dict(features=None, seed_cut=("hexagon", .004)),
    dict(features=None, seed_cut=("circle", 0.)), dict(features=None, seed_cut=("circle", math.nan)),
    dict(features=None, seed_cut="circle"), dict(features=None, seed_cut=("polygon", .004), sides=2),
    dict(features=None, seed_cut=("circle", .004), seed_rotation=.5), dict(seed_rotation=.5),
    dict(features=None, seed_cut=("square", .004), seed_rotation=math.inf),
])
def test_fill_pattern_layout_rejected(kw):
    spacing = kw.pop("spacing", .02)
    features = kw.pop("features", [_Feat()])
    with pytest.raises(ValueError):
        build.fill_pattern(Untouchable(), features, _Face(), _Edge(), spacing, **kw)


def test_replace_face_and_freeform_rejected():
    with pytest.raises(ValueError):
        build.replace_face(Untouchable(), [], _Body())
    with pytest.raises(ValueError):
        build.replace_face(Untouchable(), [_Face()], None)
    with pytest.raises(ValueError):
        build.freeform(Untouchable(), None, .005)


@pytest.mark.parametrize("kw", [
    {},                                                # neither height nor points
    {"height": .005, "points": [((0, 0, 0), .001)]},  # both
    {"height": 0},
    {"height": float("nan")},
    {"height": True},
    {"points": []},
    {"points": [((0, 0), .001)]},
    {"points": [((0, 0, float("inf")), .001)]},
    {"points": [((0, 0, 0), float("nan"))]},
    {"points": [((0, 0, 0), "1")]},
    {"points": [(0, 0, 0)]},
    {"points": [((0, 0, 0), 0), ((.001, 0, 0), 0)]},  # nothing moves
])
def test_freeform_arguments_rejected(kw):
    with pytest.raises(ValueError):
        build.freeform(Untouchable(), _Face(), **kw)


def test_freeform_bilinear_inverse():
    quad = [(-.02, -.012, 0), (.025, -.012, 0), (-.008, .014, 0), (.012, .014, 0)]
    for s, t in [(.3, .2), (.8, .5), (.05, .95)]:
        q = build._bilinear(*quad, s, t)
        assert build._bilinear_inverse(*quad, q) == pytest.approx((s, t), abs=1e-12)


@pytest.mark.parametrize("call", [
    lambda: mold.parting_line(Untouchable(), [], _Feat()),
    lambda: mold.parting_line(Untouchable(), [_Face()], _Feat()),
    lambda: mold.parting_line(Untouchable(), [_Edge()], None),
    lambda: mold.shut_off_surface(Untouchable(), [_Face()]),
    lambda: mold.parting_surface(Untouchable(), 0.),
    lambda: mold.parting_surface(Untouchable(), .01, mode="radial"),
    lambda: mold.parting_surface(Untouchable(), .01, angle=.1),          # perpendicular has no angle
    lambda: mold.parting_surface(Untouchable(), .01, mode="tangent", angle=math.pi / 2),
    lambda: mold.parting_surface(Untouchable(), .01, smooth=0.),
    lambda: mold.tooling_split(Untouchable(), _Feat(), 0., .01),
    lambda: mold.tooling_split(Untouchable(), _Feat(), .01, -1.),
    lambda: mold.tooling_split(Untouchable(), _Feat(), .01, .01, interlock=0.),
    lambda: mold.tooling_split(Untouchable(), None, .01, .01),
])
def test_mold_arguments_rejected(call):
    with pytest.raises(ValueError):
        call()


def test_modeler_bodies_rejected():
    with pytest.raises(ValueError):
        geometry.trimmed_sheet(Untouchable(), [[_Edge()], []])
    with pytest.raises(ValueError):
        geometry.trimmed_sheet(Untouchable(), [_Edge()], tolerance=0.)
    with pytest.raises(ValueError):
        geometry.loft_body(Untouchable(), [_Feat()])
    with pytest.raises(ValueError):
        geometry.loft_body(Untouchable(), [_Feat(), None])
    with pytest.raises(ValueError):
        geometry.sweep_body(Untouchable(), [_Feat(), _Feat()], _Feat())
    with pytest.raises(ValueError):
        geometry.sweep_body(Untouchable(), _Feat(), None)


def test_view_scale_pairs():
    assert drawing._scale_pair(2 / 3) == (2.0, 3.0)
    assert drawing._scale_pair((1, 1.5)) == (1.0, 1.5)
    assert drawing._scale_pair(2) == (2.0, 1.0)


def _crossing(p, q, r, s):
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return o(p, q, r) * o(p, q, s) < 0 and o(r, s, p) * o(r, s, q) < 0


def test_balloon_leaders_uncrossed():
    """Leader ends bunched at different depths (the A-A case of the indexing head): the height order
    alone crosses leaders; the assignment leaves none crossing and uses every slot once."""
    import random
    rnd = random.Random(7)
    plain = 0
    for _ in range(300):
        n = rnd.randint(2, 12)
        ends = [(rnd.uniform(.05, .12), rnd.uniform(.10, .13)) for _ in range(n)]
        slots = [(0.0, .13 - i * .006) for i in range(n)]
        pick = drawing._uncrossed(ends, slots)
        assert sorted(pick) == list(range(n))
        assert not any(_crossing(ends[i], slots[pick[i]], ends[j], slots[pick[j]])
                       for i in range(n) for j in range(i + 1, n))
        order = sorted(range(n), key=lambda i: -ends[i][1])
        plain += any(_crossing(ends[a], slots[ia], ends[b], slots[ib])
                     for ia, a in enumerate(order) for ib, b in enumerate(order) if ia < ib)
    assert plain > 0                       # the old height-order layout did cross


def test_wire_path_topology():
    """wire_body's pre-check: one open path or one closed loop, any order and direction."""
    p = geometry._wire_path
    assert p([((0, 0, 0), (1, 0, 0)), ((1, 0, 1), (1, 0, 0))], 1e-8) is False          # reversed second
    assert p([((0, 0, 0), (1, 0, 0)), ((1, 1, 0), (0, 0, 0)), ((1, 0, 0), (1, 1, 0))], 1e-8) is True
    assert p([((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (2, 0, 0))], 1e-8) is False
    with pytest.raises(ValueError, match="branch"):
        p([((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (2, 0, 0)), ((1, 0, 0), (1, 1, 0))], 1e-8)
    with pytest.raises(ValueError, match="not connected"):
        p([((0, 0, 0), (1, 0, 0)), ((1 + 1e-5, 0, 0), (2, 0, 0))], 1e-8)
    with pytest.raises(ValueError, match="not connected"):                              # two loops
        p([((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (0, 0, 0)), ((5, 0, 0), (6, 0, 0)), ((6, 0, 0), (5, 0, 0))], 1e-8)


def test_utilities_compare_report_parsing():
    from swpy import utilities
    text = ("Compare Geometry Report Results Face Comparison Reference Part Modified Part Unique Face(s) 2 2 "
            "Modified Face(s) 4 4 Volume Comparison Volume Type Number of Regions Material Removed 0 "
            "Material Added 2 Common Volume(s) 1 Mass Properties Parameter Reference Part Modified Part "
            "Surface Area 5600mm^2 5640mm^2 Volume 5800mm^3 6000mm^3 Center of Gravity (-0mm, 2.03mm, -0mm) "
            "Modified Face(s) Pair 1 Property Face 43 Face 47 Surface Area 2300mm^2 2280mm^2")
    got = utilities._parse_compare(text)
    assert got["faces"] == {"unique": (2, 2), "modified": (4, 4)}
    assert got["volumes"] == {"removed": 0, "added": 2, "common": 1}
    assert got["area"] == pytest.approx((5600e-6, 5640e-6))
    assert got["volume"] == pytest.approx((5800e-9, 6000e-9))
    with pytest.raises(ValueError):
        utilities.geometry_check(None, short_edge=0)
    with pytest.raises(ValueError):
        utilities.geometry_check(None, knife_angle=4.0)


def test_designcheck_summary_and_report_parsing(tmp_path):
    from swpy import designcheck
    assert designcheck._counts("0@14@0@0") == [{"critical": 0, "high": 14, "medium": 0, "low": 0}]
    assert len(designcheck._counts("1@2@3@4@0@1@0@0")) == 2
    with pytest.raises(Exception):
        designcheck._counts("1@2")
    xml = tmp_path / "SWDCReport.xml"
    xml.write_text('<?xml version="1.0"?><Standard><Check Type="101" Name="Dim std" Criticality="1">'
                   '<Result><Summary FailureCnt="1"/></Result></Check>'
                   '<Check Type="102" Name="Arrows" Criticality="0"><Result><Summary FailureCnt="0"/>'
                   '</Result></Check></Standard>', encoding="utf8")
    got = designcheck._parse_report(str(xml))
    assert got == [{"name": "Dim std", "type": 101, "criticality": "high", "failures": 1, "passed": False},
                   {"name": "Arrows", "type": 102, "criticality": "critical", "failures": 0, "passed": True}]

