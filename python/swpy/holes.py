"""Hole Wizard holes and cosmetic threads, sized from the standards tables SOLIDWORKS ships.
Used through `Model.hole` and `Model.cosmetic_thread`.

    part.hole(top, [(x1, y, z1), (x2, y, z2)], "M6", depth=12*mm)          # tapped, cosmetic thread
    part.hole(top, points, "M6", kind="cbore")                             # counterbore, through all
    part.cosmetic_thread(shaft.edges.radius(3*mm)[0], "M6", depth=15*mm)   # external thread

Diameters come from the native tables (`size_data`): tap drill and thread diameter, screw clearance
(close/normal/loose fit), counterbore and countersink sizes, for 'GB', 'ISO', 'DIN', 'ANSI Metric' ...
"""
import math

from swpy import swconst as _c
from swpy.build import FeatureError

DRILL_ANGLE = math.radians(118)

# kind: (generic Hole Wizard type, how to find the default fastener type by its native name)
KINDS = {
    "tap": (_c.swWzdGeneralHoleTypes_e.swWzdTap, lambda n: n.lower() == "tapped hole"),
    "clearance": (_c.swWzdGeneralHoleTypes_e.swWzdHole, lambda n: n.lower() == "screw clearances"),
    "cbore": (_c.swWzdGeneralHoleTypes_e.swWzdCounterBore,
              lambda n: "socket head" in n.lower() and "lobular" not in n.lower()),
    "csink": (_c.swWzdGeneralHoleTypes_e.swWzdCounterSink,
              lambda n: "socket" in n.lower() and ("countersunk" in n.lower() or "ctsk" in n.lower())
              and "raised" not in n.lower()),
}
FITS = ("close", "normal", "loose")
_FIT_COLUMN = {"close": "CLOSE_FIT", "normal": "NORMAL_FIT", "loose": "LOOSE_FIT"}
_TYPES = _c.swWzdHoleTypes_e


def _sw():
    from swpy import _host
    return _host._sw


def _data(kind):
    if kind not in KINDS:
        raise ValueError(f"unknown hole kind {kind!r} (use {', '.join(KINDS)})")
    hsd = _sw().GetHoleStandardsData(KINDS[kind][0])
    ok, idx, names = hsd.GetHoleStandards(None, None)       # also initialises the object
    if not ok:
        raise FeatureError("SOLIDWORKS returned no hole standards")
    return hsd, dict(zip(names, idx))


def standards():
    """Names of the hole standards SOLIDWORKS knows ('GB', 'ISO', 'DIN', 'ANSI Metric' ...)."""
    return list(_data("tap")[1])


def fastener_types(kind, standard="GB"):
    """{native fastener-type name: id} of a hole kind in a standard."""
    hsd, stds = _data(kind)
    if standard not in stds:
        raise ValueError(f"unknown standard {standard!r} (use {', '.join(stds)})")
    ok, idx, names = hsd.GetFastenerTypes(standard, None, None)
    return dict(zip(names or [], idx or []))


def _fastener(kind, standard, fastener):
    types = fastener_types(kind, standard)
    if fastener is None:
        found = [n for n in types if KINDS[kind][1](n)]
    else:
        found = [n for n in types if fastener.lower() in n.lower()]
    if len(found) != 1:
        raise ValueError(f"{'no' if not found else 'several'} {kind} fastener types match "
                         f"{fastener or 'the default'} in {standard}: {found or list(types)}")
    return found[0], types[found[0]]


def _tables(hsd, standard, fid):
    ok, ids = hsd.GetFastenerTableTypes(standard, fid, None)
    out = []
    for tid in ids or []:
        ok, table = hsd.GetFastenerTable(standard, fid, tid, None)
        if not ok or table is None:
            continue
        ok, cols = table.GetColumnNames(None)
        ok, n = table.GetRowCount(0)
        rows = []
        for i in range(n):
            ok, row = table.GetRowData(i, None)
            if row is not None:
                rows.append(dict(zip((c.upper() for c in cols), row)))   # column case varies by standard
        out.append(rows)
    return out


def _row(tables, column, match):
    for rows in tables:
        if rows and column in rows[0]:
            for row in rows:
                if match(row):
                    return row
    return None


def size_data(kind, size, standard="GB", fastener=None):
    """Sizes of `size` (e.g. 'M6') from the native table, in m and rad: tap -> pitch, tap_drill,
    thread_diameter; clearance -> close, normal, loose; cbore -> close/normal/loose, cbore_diameter,
    cbore_depth; csink -> close/normal/loose, csink_diameter, csink_angle. Also 'fastener' (native name)."""
    hsd, stds = _data(kind)
    name, fid = _fastener(kind, standard, fastener)
    unit = 0.0254 if "inch" in standard.lower() else 0.001
    tables = _tables(hsd, standard, fid)
    same = lambda row: row.get("SIZE", "").strip().lower() == size.lower()
    out = {"fastener": name}
    if kind == "tap":
        base = _row(tables, "PITCH", same)
        if base is None:
            raise ValueError(f"no tapped size {size!r} in {standard}")
        pitch = float(base["PITCH"])
        thread = _row(tables, "TAP_DRILL", lambda row: same(row) and abs(float(row["ADVANCE"]) - pitch) < 1e-9)
        if thread is None:
            raise ValueError(f"no tap drill for {size} x {pitch:g} in {standard}")
        out.update(pitch=pitch * unit, tap_drill=float(thread["TAP_DRILL"]) * unit,
                   thread_diameter=float(thread["THD_DIA"]) * unit)
        return out
    clear = _row(tables, "NORMAL_FIT", same)
    if clear is not None:
        out.update({fit: float(clear[_FIT_COLUMN[fit]]) * unit for fit in FITS})
    elif kind != "clearance":                      # some head types carry no clearance table
        out.update({fit: v for fit, v in size_data("clearance", size, standard).items() if fit in FITS})
    else:
        raise ValueError(f"no clearance hole for {size!r} in {standard} ({name})")
    if kind == "cbore":
        row = _row(tables, "CBORE_DIA", same)
        if row is None:
            raise ValueError(f"no counterbore for {size!r} in {standard} ({name})")
        out.update(cbore_diameter=float(row["CBORE_DIA"]) * unit, cbore_depth=float(row["CBORE_DEPTH"]) * unit)
    elif kind == "csink":
        row = _row(tables, "HEAD_DIA", same)
        if row is None:
            raise ValueError(f"no countersink for {size!r} in {standard} ({name})")
        out.update(csink_diameter=float(row["HEAD_DIA"]) * unit, csink_angle=math.radians(float(row["HEAD_ANG"])))
    return out


def _on_axis(face, point, tol=1e-7, cone=False):
    p = face.GetSurface().ConeParams if cone else face.GetSurface().CylinderParams
    o, a = p[:3], p[3:6]
    d = [point[i] - o[i] for i in range(3)]
    t = sum(d[i] * a[i] for i in range(3))
    return math.sqrt(max(0.0, sum(x * x for x in d) - t * t)) < tol


def hole(model, face, points, size, *, kind="tap", standard="GB", depth=None, drill_depth=None, fit="normal",
         fastener=None):
    """Hole Wizard holes at model `points` on the planar `face`, cutting into the face.

    kind: 'tap' (tap drill with a cosmetic thread), 'clearance' (screw clearance hole), 'cbore'
    (counterbore for a socket head cap screw), 'csink' (countersink for a countersunk socket screw).
    depth: None = through all; for 'tap' the thread depth, the drill going `drill_depth` deep (default
    depth + 3 pitches); otherwise the hole depth. fit: 'close', 'normal' or 'loose' clearance.
    fastener: part of a native fastener-type name to use another table (see `fastener_types`).
    Every hole's diameter is checked on the model afterwards. Returns the IFeature."""
    from swpy.geometry import contains_point
    if fit not in FITS:
        raise ValueError(f"unknown fit {fit!r} (use {', '.join(FITS)})")
    points = [tuple(float(c) for c in p) for p in points]
    if not points or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in points):
        raise ValueError("hole points must be finite (x, y, z) model points")
    for d in (depth, drill_depth):
        if d is not None and not (math.isfinite(d) and d > 0):
            raise ValueError("depths must be positive")
    if drill_depth is not None and (kind != "tap" or depth is None or drill_depth <= depth):
        raise ValueError("drill_depth is for blind tapped holes and must exceed the thread depth")
    if "IFace2" not in getattr(face, "interfaces", ()) or not face.GetSurface().IsPlane():
        raise ValueError("Hole Wizard holes need a planar face")
    off = [p for p in points if not contains_point(face, p)]
    if off:
        raise ValueError(f"hole points not on the face: {off}")
    data = size_data(kind, size, standard, fastener)
    gtype = KINDS[kind][0]
    std = _data(kind)[1][standard]
    fid = fastener_types(kind, standard)[data["fastener"]]
    blind = depth is not None
    end = _c.swEndConditions_e.swEndCondBlind if blind else _c.swEndConditions_e.swEndCondThroughAll
    v = [0.0] * 12
    if kind == "tap":
        diameter = data["tap_drill"]
        hole_depth = (drill_depth or depth + 3 * data["pitch"]) if blind else 0.0
        v[0] = depth or 0.0
        v[5] = DRILL_ANGLE
    else:
        diameter = data[fit]
        hole_depth = depth or 0.0
        if kind == "clearance":
            v[1] = DRILL_ANGLE
        elif kind == "cbore":
            v[0], v[1], v[4] = data["cbore_diameter"], data["cbore_depth"], DRILL_ANGLE
        else:
            v[0], v[1], v[4] = data["csink_diameter"], data["csink_angle"], DRILL_ANGLE
    doc = model.doc
    with model.sketch(face) as s:
        for p in points:
            s.point(s.to_sketch(p)[:2])
    sketch = s.feature
    marks = list(sketch.GetSpecificFeature2().GetSketchPoints2() or [])
    doc.ClearSelection2(True)
    try:
        if len(marks) != len(points) or not all(m.Select4(True, None) for m in marks):
            raise FeatureError("selecting the hole positions failed")
        feature = doc.FeatureManager.HoleWizard5(gtype, std, fid, size, end, diameter, hole_depth, 0.0, *v,
                                                 "", False, True, True, True, True, False)
    finally:
        doc.ClearSelection2(True)
    if feature is None:
        _delete(doc, sketch)
        raise FeatureError(f"Hole Wizard refused {kind} {size} ({standard}, {data['fastener']})")
    try:
        fd = feature.GetDefinition()
        if fd.FastenerSize != size:
            raise FeatureError(f"SOLIDWORKS made {fd.FastenerSize!r} instead of {size!r}")
        if kind == "tap":                       # the default subtype cuts the thread at the major diameter
            fd.AccessSelections(doc, None)
            fd.Type = _TYPES.swTapBlindCosmeticThread if blind else _TYPES.swTapThruCosmeticThread
            fd.CosmeticThreadType = _c.swWzdHoleCosmeticThreadTypes_e.swCosmeticThreadWithCallout
            fd.DrillAngle = DRILL_ANGLE          # changing Type leaves the thread diameter in it
            if not feature.ModifyDefinition(fd, doc, None):
                raise FeatureError("switching the tapped hole to a cosmetic thread failed")
        holes = model.faces.radius(diameter / 2, tol=1e-7)
        missing = [p for p in points if not any(_on_axis(f, p) for f in holes)]
        if missing:
            raise FeatureError(f"no dia {diameter * 1000:g} mm hole at {missing}")
        if blind:
            tips = [f for f in model.faces if f.GetSurface().IsCone()
                    and abs(f.GetSurface().ConeParams[7] - DRILL_ANGLE / 2) < 1e-6]
            bad = [p for p in points if not any(_on_axis(f, p, cone=True) for f in tips)]
            if bad:
                raise FeatureError(f"no 118 deg drill point under the holes at {bad}")
        if kind == "tap" and len(_threads(feature)) != len(points):
            raise FeatureError(f"{len(_threads(feature))} cosmetic threads for {len(points)} holes")
    except FeatureError:
        _delete(doc, feature)
        raise
    return feature


def _threads(feature):
    out, sub = [], feature.GetFirstSubFeature()
    while sub is not None:
        if sub.GetTypeName2() == "CosmeticThread":
            out.append(sub)
        sub = sub.GetNextSubFeature()
    return out


def _delete(doc, feature):
    doc.ClearSelection2(True)
    if feature.Select2(False, 0):
        doc.Extension.DeleteSelection2(_c.swDeleteSelectionOptions_e.swDelete_Absorbed)
    doc.ClearSelection2(True)


def cosmetic_thread(model, edge, size, *, depth=None, standard="GB"):
    """Cosmetic thread `size` ('M6') on the cylinder ending in the circular `edge` (shaft or hole),
    `depth` long from that edge (None: up to the next feature). Returns the IFeature."""
    if not edge.GetCurve().IsCircle():
        raise ValueError("a cosmetic thread starts at a circular edge")
    if depth is not None and not (math.isfinite(depth) and depth > 0):
        raise ValueError("thread depth must be positive")
    stds = _data("tap")[1]
    if standard not in stds:
        raise ValueError(f"unknown standard {standard!r} (use {', '.join(stds)})")
    doc = model.doc
    doc.ClearSelection2(True)
    try:
        if not edge.Select4(False, None):
            raise FeatureError("selecting the thread edge failed")
        end = _c.swCosmeticThreadType_e
        feature = doc.FeatureManager.InsertCosmeticThread3(
            stds[standard], "Machine Threads", size, 0.0,
            end.swApplyCosmeticThread_Blind if depth else end.swApplyCosmeticThread_UpToNext, depth or 0.0, "")
    finally:
        doc.ClearSelection2(True)
    if feature is None:
        raise FeatureError(f"cosmetic thread {size} failed")
    got = feature.GetDefinition().Size
    if got != size:                             # an unknown size is silently replaced by another
        _delete(doc, feature)
        raise FeatureError(f"no {size!r} machine thread in {standard} (SOLIDWORKS picked {got!r})")
    return feature


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
