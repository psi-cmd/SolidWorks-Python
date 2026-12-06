"""Assembly helpers: components, insertion, bill of materials, mates. Used through `Model` methods.

    bolt = model.add_component(r"C:\\parts\\bolt.sldprt", at=(0, 0, 50 * mm))
    model.mate(model.component_planes(bolt).front, model.planes.front)       # coincident
    model.bom()     # [{'path': ..., 'config': 'Default', 'quantity': 4}, ...]
"""
import math
import os
from collections import Counter

from swpy import swconst as _c
from swpy.build import FeatureError, _select

MATES = {
    "coincident": _c.swMateType_e.swMateCOINCIDENT,
    "concentric": _c.swMateType_e.swMateCONCENTRIC,
    "perpendicular": _c.swMateType_e.swMatePERPENDICULAR,
    "parallel": _c.swMateType_e.swMatePARALLEL,
    "tangent": _c.swMateType_e.swMateTANGENT,
    "distance": _c.swMateType_e.swMateDISTANCE,
    "angle": _c.swMateType_e.swMateANGLE,
    "gear": _c.swMateType_e.swMateGEAR,
}
ALIGN = {
    "closest": _c.swMateAlign_e.swMateAlignCLOSEST,
    "aligned": _c.swMateAlign_e.swMateAlignALIGNED,
    "anti_aligned": _c.swMateAlign_e.swMateAlignANTI_ALIGNED,
}
_MATE_ERRORS = {v: k.replace("swAddMateError_", "") for k, v in _c.swAddMateError_e.items().items()}


def _assembly(model):
    if "IAssemblyDoc" not in model.doc.interfaces:
        raise TypeError(f"{model!r} is not an assembly")
    return model.doc.as_("IAssemblyDoc")


def components(model, top_level=True):
    """Components (IComponent2), top level only by default."""
    return list(_assembly(model).GetComponents(top_level) or [])


def component(model, name):
    """Component by name ('bolt-1'), or None."""
    return _assembly(model).GetComponentByName(name)


def add_component(model, path, at=(0.0, 0.0, 0.0), config=""):
    """Insert a part or assembly file at a position (SI). The file is opened silently if needed."""
    from swpy import _host
    sw = _host._sw
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    opened = None
    if sw.GetOpenDocumentByName(path) is None:
        kind = _c.swDocumentTypes_e.swDocASSEMBLY if path.lower().endswith(".sldasm") else _c.swDocumentTypes_e.swDocPART
        opened, errors, _ = sw.OpenDoc6(path, kind, _c.swOpenDocOptions_e.swOpenDocOptions_Silent, config, 0, 0)
        if opened is None:
            raise FeatureError(f"cannot open {path} (error {errors})")
        model.doc.Visible = True
        sw.ActivateDoc3(model.doc.GetTitle(), False, 0, 0)
    try:
        source = sw.GetOpenDocumentByName(path)
        if config and (source is None or source.GetConfigurationByName(config) is None):
            raise FeatureError(f"configuration {config!r} not found in {path}")
        # 0 inserts an existing configuration. 1/2 CREATE configurations.
        comp = _assembly(model).AddComponent5(path, 0, "", bool(config), config, *at)
        if comp is not None and config and comp.ReferencedConfiguration != config:
            comp.ReferencedConfiguration = config
            model.doc.EditRebuild3()
            if comp.ReferencedConfiguration != config:
                raise FeatureError(f"cannot select configuration {config!r}")
    finally:
        if opened is not None and opened != model.doc:
            sw.CloseDoc(opened.GetTitle())
    if comp is None:
        raise FeatureError(f"adding {os.path.basename(path)} failed")
    return comp


def bom(model, top_level=True, *, include_excluded=False):
    """Computed BOM, excluding suppressed and normally BOM-excluded occurrences."""
    counts = Counter()
    for comp in components(model, top_level):
        if comp.IsSuppressed() or (not include_excluded and comp.ExcludeFromBOM):
            continue
        counts[(comp.GetPathName(), comp.ReferencedConfiguration)] += 1
    return [{"path": p, "name": os.path.splitext(os.path.basename(p))[0], "config": cfg, "quantity": n}
            for (p, cfg), n in sorted(counts.items())]


def transform_component(model, component, transform):
    """Absolute native assembly transform; existing mates may constrain the result."""
    _assembly(model)
    if component.IsFixed() or component.IsSuppressed():
        raise FeatureError("cannot transform fixed or suppressed component")
    if not component.SetTransformAndSolve2(transform):
        raise FeatureError("component transform failed")
    return component.Transform2


def interference(model, *, coincident=False):
    """Native interference detection over the whole assembly: one entry per interfering region,
    {"components": (name, name), "volume": m3}, largest first. coincident=True also reports touching
    faces (volume 0); tangent contact (meshing gear flanks) can show as volume 0 either way. A volume-0
    row is not proof of a clean fit: at an exactly symmetric pose the native volume can come back 0
    for a real overlap (a gear collar into the mating teeth read 0, then 30 mm3 after 0.004 degrees),
    so recheck such pairs at a slightly moved position. Hidden bodies are ignored."""
    mgr = _assembly(model).InterferenceDetectionManager
    mgr.TreatCoincidenceAsInterference = bool(coincident)
    mgr.IgnoreHiddenBodies = True
    mgr.TreatSubAssembliesAsComponents = True
    mgr.IncludeMultibodyPartInterferences = False
    mgr.MakeInterferingPartsTransparent = False
    mgr.CreateFastenersFolder = False
    mgr.ShowIgnoredInterferences = False
    mgr.UseTransform = True
    try:
        found = [{"components": tuple(c.Name2 for c in item.Components or []), "volume": item.Volume}
                 for item in mgr.GetInterferences() or []]
    finally:
        mgr.Done()
    return sorted(found, key=lambda row: -row["volume"])


def _component_faces(component):
    r = component.GetBodies3(_c.swBodyType_e.swSolidBody, None)
    bodies = r[0] if isinstance(r, tuple) else r
    return [f for b in bodies or [] for f in b.GetFaces() or []]


def _face_at(component, point, mu):
    """Face of the component nearest to an assembly-space point, described in assembly space.
    Component bodies report part coordinates, so the point goes in and the geometry comes out through
    the component transform."""
    t = component.Transform2
    q = mu.CreatePoint(list(point)).MultiplyTransform(t.Inverse()).ArrayData
    best, best_d = None, math.inf
    for f in _component_faces(component):
        p = f.GetClosestPointOn(*q)
        if p is None:
            continue
        d = math.dist(p[:3], q)
        if d < best_d:
            best, best_d = f, d
    return None if best is None else _describe_face(best, t, mu)


def _assembly_vector(v, t, mu):
    return tuple(round(x, 9) + 0.0 for x in mu.CreateVector(list(v)).MultiplyTransform(t).ArrayData)


def _describe_face(face, t, mu):
    s = face.GetSurface()
    if s.IsPlane():
        return {"type": "plane", "normal": _assembly_vector(face.Normal, t, mu)}
    if s.IsCylinder():
        p = s.CylinderParams
        origin = tuple(round(x, 9) + 0.0 for x in mu.CreatePoint(list(p[:3])).MultiplyTransform(t).ArrayData)
        return {"type": "cylinder", "radius": p[6], "axis": _assembly_vector(p[3:6], t, mu), "origin": origin}
    if s.IsCone():
        return {"type": "cone", "axis": _assembly_vector(s.ConeParams[3:6], t, mu)}
    return {"type": "other"}


def _face_boxes(component, mu, near, within):
    """(face, assembly-space box) for the faces of a component whose box comes within `within` of `near`."""
    t, out = component.Transform2, []
    for f in _component_faces(component):
        b = f.GetBox()
        pts = [mu.CreatePoint([x, y, z]).MultiplyTransform(t).ArrayData
               for x in (b[0], b[3]) for y in (b[1], b[4]) for z in (b[2], b[5])]
        box = [min(p[k] for p in pts) for k in range(3)] + [max(p[k] for p in pts) for k in range(3)]
        if not _apart(box, near, within):
            out.append((f, box))
    return out


def _apart(ba, bb, within):
    return bool(ba and bb) and any(ba[k] - within > bb[k + 3] or bb[k] - within > ba[k + 3] for k in range(3))


def _outward_normal(face, point, t, mu):
    """Unit normal pointing out of the material at an assembly-space point on the face, in assembly
    space. ISurface.EvaluateAtPoint gives the surface normal first; the face's outward normal is its
    reverse when FaceInSurfaceSense() is True (checked against IFace2.Normal on every planar face of a
    33-part assembly; cylinder bores then point to the axis, shaft faces away from it)."""
    q = mu.CreatePoint(list(point)).MultiplyTransform(t.Inverse()).ArrayData
    ev = face.GetSurface().EvaluateAtPoint(*q)
    if ev is None:
        return None
    sign = -1.0 if face.FaceInSurfaceSense() else 1.0
    return mu.CreateVector([sign * v for v in ev[:3]]).MultiplyTransform(t).Normalise().ArrayData


def _normal_near(face, point, t, mu):
    """Outward normal at the point of the face nearest to an assembly-space point (a point in a
    tangent plane lies off a curved face, where ISurface.EvaluateAtPoint answers None)."""
    q = mu.CreatePoint(list(point)).MultiplyTransform(t.Inverse()).ArrayData
    c = face.GetClosestPointOn(*q)
    if c is None:
        return None
    return _outward_normal(face, mu.CreatePoint(list(c[:3])).MultiplyTransform(t).ArrayData, t, mu)


def _outline(f1, t1, f2, t2, mu, tol):
    """Points outlining where two planar faces lie on each other, assembly space: the tessellation
    vertices of each face that lie on the other (the corners of the shared region, except where two
    edges cross)."""
    out = []
    for f, t, g, tg in ((f1, t1, f2, t2), (f2, t2, f1, t1)):
        v = f.GetTessTriangles(True) or []
        for k in range(0, len(v) - 2, 3):
            q = tuple(mu.CreatePoint([v[k], v[k + 1], v[k + 2]]).MultiplyTransform(t).ArrayData)
            if _on_face(g, q, tg, mu, tol) and not any(math.dist(q, x) < 1e-7 for x in out):
                out.append(q)
    return out


def _on_face(face, point, t, mu, tol):
    q = mu.CreatePoint(list(point)).MultiplyTransform(t.Inverse()).ArrayData
    c = face.GetClosestPointOn(*q)
    return c is not None and math.dist(c[:3], q) <= tol


def _inside_both(f1, t1, f2, t2, p, n, mu, step=1e-5, tol=1e-7):
    """Some point at or within `step` of p, in the tangent plane of normal n, lies strictly inside both
    faces (every point step/4 around it is on each face). Faces that only share a boundary line, such as
    two coplanar end faces meeting corner to corner, have no such point."""
    a = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = (n[1] * a[2] - n[2] * a[1], n[2] * a[0] - n[0] * a[2], n[0] * a[1] - n[1] * a[0])
    lu = math.sqrt(sum(x * x for x in u))
    u = tuple(x / lu for x in u)
    v = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])

    def at(c, r, k):
        ang = math.pi * k / 4
        return tuple(c[i] + r * (math.cos(ang) * u[i] + math.sin(ang) * v[i]) for i in range(3))
    curved = not (f1.GetSurface().IsPlane() and f2.GetSurface().IsPlane())
    for c in [tuple(p)] + [at(p, step, k) for k in range(8)]:
        ring = [at(c, step / 4, k) for k in range(0, 8, 2)]
        if all(_on_face(f, q, t, mu, tol) for f, t in ((f1, t1), (f2, t2)) for q in ring):
            # Curved faces touching along a line stay within nanometres of each other a few um off the
            # line (two R5 cylinders: 1.3 nm at 2.5 um), so distance alone cannot tell; their normals
            # part, though: at `step` from the line by step * (sum of curvatures) - 4e-3 rad for the
            # cylinders - while faces lying on each other keep them opposite.
            if curved and any(n1 is None or n2 is None or _dot(n1, n2) > -1 + 5e-9 for n1, n2 in (
                    (_normal_near(f1, q, t1, mu), _normal_near(f2, q, t2, mu))
                    for q in (at(c, step, k) for k in range(0, 8, 2)))):
                continue
            return True
    return False


LINE_ANGLE = math.radians(10.0)  # involute flanks overlapping by a few um3 cross at about 4 degrees


def _dot(u, v):
    return sum(x * y for x, y in zip(u, v))


def _sub(u, v):
    return tuple(x - y for x, y in zip(u, v))


def _facing(d1, n1, p1, d2, n2, p2, d):
    """("gap", m) or ("fit", m) for two faces that face each other across distance d > 0, else None.
    Two planes with opposite outward normals whose closest points lie on their common normal: a gap
    when face 2 is in front of face 1, a fit when it lies inside the material behind it (the faces are
    pushed into each other). A shaft cylinder and a bore on one axis: a gap (radial clearance) when the
    bore is larger, a fit when it is smaller (a press fit, or a thread modelled at nominal diameter)."""
    if d <= 0 or n1 is None or n2 is None or _dot(n1, n2) > -1 + 1e-6:
        return None
    if d1["type"] == d2["type"] == "plane":
        v = _sub(p2, p1)
        along = _dot(v, n1)
        if math.sqrt(max(_dot(v, v) - along * along, 0.0)) >= 1e-7:
            return None
        return ("gap" if along > 0 else "fit"), d
    if d1["type"] == d2["type"] == "cylinder" and abs(abs(_dot(d1["axis"], d2["axis"])) - 1) < 1e-9:
        u, o = d1["axis"], d1["origin"]
        w = _sub(d2["origin"], o)
        if _dot(w, w) - _dot(w, u) ** 2 > 1e-14:            # axes not on one line
            return None
        r1 = _sub(p1, tuple(o[k] + _dot(_sub(p1, o), u) * u[k] for k in range(3)))
        shaft1 = _dot(n1, r1) > 0                            # outward away from the axis: a shaft
        rs, rb = (d1["radius"], d2["radius"]) if shaft1 else (d2["radius"], d1["radius"])
        if abs(abs(rs - rb) - d) >= 1e-7:
            return None
        return ("fit" if rs > rb else "gap"), d
    return None


def _patches(model, a, b, mu, contact, fit_depth=0.0, facing=0.0):
    """Face pairs of two components near each other, as (patches, lines, fits, gaps).
    patches: faces lying on each other - within `contact`, opposite outward normals at the closest
    point, and sharing an interior point. Faces that only meet along an edge line read distance 0 too,
    and flush faces (level, facing the same way) are parallel without touching.
    lines: a curved face touching another face along a line or at a point - within `contact`, outward
    normals opposite to within LINE_ANGLE, no shared interior point (meshing gear flanks, a roller on a
    plane). Two planes are never a line contact (facing planes that meet only at an edge are not).
    fits: faces pushed into each other by up to fit_depth; gaps: faces facing each other across up to
    `facing` (see _facing)."""
    reach = max(contact, fit_depth, facing)
    fa = _face_boxes(a, mu, b.GetBox(False, False), reach)
    fb = _face_boxes(b, mu, a.GetBox(False, False), reach)
    ta, tb = a.Transform2, b.Transform2
    patches, lines, fits, gaps = [], [], [], []
    for f1, b1 in fa:
        e1 = a.GetCorresponding(f1)
        for f2, b2 in fb:
            if _apart(b1, b2, reach):
                continue
            d, p1, p2 = model.doc.ClosestDistance(e1, b.GetCorresponding(f2))
            if d < 0 or d > reach:
                continue
            n1, n2 = _outward_normal(f1, p1, ta, mu), _outward_normal(f2, p2, tb, mu)
            if n1 is None or n2 is None:
                continue
            if d > contact:
                d1, d2 = _describe_face(f1, ta, mu), _describe_face(f2, tb, mu)
                kind = _facing(d1, n1, p1, d2, n2, p2, d)
                if kind and kind[0] == "fit" and d <= fit_depth:
                    fits.append({"faces": (d1, d2), "depth": d, "point": tuple(p1)})
                elif kind and kind[0] == "gap" and d <= facing:
                    gaps.append({"faces": (d1, d2), "distance": d, "point": tuple(p1)})
                continue
            dot = _dot(n1, n2)
            if dot <= -1 + 1e-6 and _inside_both(f1, ta, f2, tb, p1, n1, mu, tol=max(contact, 1e-7)):
                patch = {"faces": (_describe_face(f1, ta, mu), _describe_face(f2, tb, mu)), "point": tuple(p1)}
                if patch["faces"][0]["type"] == patch["faces"][1]["type"] == "plane":
                    patch["outline"] = _outline(f1, ta, f2, tb, mu, max(contact, 1e-7))
                patches.append(patch)
                continue
            if dot <= -math.cos(LINE_ANGLE):
                d1, d2 = _describe_face(f1, ta, mu), _describe_face(f2, tb, mu)
                if not (d1["type"] == d2["type"] == "plane"):
                    lines.append({"faces": (d1, d2), "point": tuple(p1)})
    return patches, lines, fits, gaps


def neighbours(model, within=2e-3, *, contact=1e-6, patches=False, fit_depth=1e-3, facing=1e-3):
    """Every pair of visible top-level components whose bodies come within `within` (m) of each other,
    with the native closest distance: {"components": (a, b), "kind": "overlap" | "contact" | "gap",
    "distance": m, "volume": m3 (interference volume, overlaps only), "points": (pa, pb),
    "faces": (face_a, face_b)}, nearest first. A face is described in assembly space at its closest
    point: {"type": "plane", "normal"}, {"type": "cylinder", "radius", "axis", "origin"}, {"type": "cone", "axis"}
    or {"type": "other"}; plane-plane pairs are axial stops, cylinder-cylinder pairs radial fits.
    Overlaps come from interference detection (the closest distance of overlapping bodies is 0);
    "contact" is a distance of at most `contact` (m). One closest point pair per component pair: a
    second contact between the same two components is not in "faces"; patches=True adds to every
    contact and overlap row "patches": [{"faces": (face_a, face_b), "point"}], one per pair of faces
    lying on each other (within `contact`, opposite outward normals), e.g. a shaft in a bushing reads
    the bore cylinder and the flange face separately (plane pairs also give "outline", points around
    the shared region: which side of an axis the contact reaches); "lines": [{"faces", "point"}], a curved face on
    another along a line or at a point (meshing gear flanks, see _patches); and on overlap rows
    "fits": [{"faces", "depth", "point"}], faces pushed into each other by up to `fit_depth` (m) without
    cutting: a shaft cylinder in a smaller coaxial bore (a press fit, or a thread modelled at its
    nominal diameter) with the radius difference, or two facing planes with their distance (a
    squeezed seal). Modelled overlaps that are neither (cut faces, misplaced parts) have no fits.
    patches=True also adds to every row "gaps": [{"faces", "distance", "point"}], faces facing each
    other across up to `facing` (m) - planes on a common normal (end play, also beside a contact, such
    as a circlip's play in its groove) and coaxial shaft/bore clearances."""
    from swpy import _host
    _assembly(model)
    mu = _host._sw.GetMathUtility()
    comps = [c for c in components(model) if not c.IsSuppressed() and c.Visible and _component_faces(c)]
    boxes = {c.Name2: c.GetBox(False, False) for c in comps}
    volumes = {}
    for row in interference(model):
        key = frozenset(row["components"])
        volumes[key] = volumes.get(key, 0.0) + row["volume"]
    out = []
    for i, a in enumerate(comps):
        ba = boxes[a.Name2]
        for b in comps[i + 1:]:
            bb = boxes[b.Name2]
            if _apart(ba, bb, within):
                continue
            d, pa, pb = model.doc.ClosestDistance(a, b)
            if d < 0 or d > within:
                continue
            volume = volumes.get(frozenset((a.Name2, b.Name2)), 0.0)
            kind = "overlap" if volume > 0 else "contact" if d <= contact else "gap"
            pa, pb = tuple(pa), tuple(pb)
            row = {"components": (a.Name2, b.Name2), "kind": kind, "distance": d, "volume": volume,
                   "points": (pa, pb), "faces": (_face_at(a, pa, mu), _face_at(b, pb, mu))}
            if patches:
                found = _patches(model, a, b, mu, contact, fit_depth if kind == "overlap" else 0.0, facing)
                if kind != "gap":
                    row["patches"], row["lines"] = found[0], found[1]
                if kind == "overlap":
                    row["fits"] = found[2]
                row["gaps"] = found[3]
            out.append(row)
    return sorted(out, key=lambda row: (row["distance"], -row["volume"]))


def component_planes(component):
    """Front/Top/Right planes of a component (by position, in assembly context) - for mates."""
    from swpy.model import Planes
    planes, feature = [], component.FirstFeature()
    while feature is not None and len(planes) < 3:
        if feature.GetTypeName2() == "RefPlane":
            planes.append(feature)
        feature = feature.GetNextFeature()
    return Planes(planes)


def mates(model):
    """Mate features of the assembly (inside its Mates folder), in tree order."""
    _assembly(model)
    out = []
    for feature in model.features():
        if feature.GetTypeName2() == "MateGroup":
            sub = feature.GetFirstSubFeature()
            while sub is not None:
                out.append(sub)
                sub = sub.GetNextSubFeature()
    return out


def mate(model, a, b, kind="coincident", align="closest", flip=False, distance=0.0, angle=0.0, *,
         limits=None, positioning_only=False, lock_rotation=False, ratio=None):
    """Mate two entities (faces, edges, planes ...): coincident, concentric, parallel, perpendicular,
    tangent, distance (distance=...), angle (angle=...), gear (ratio=(teeth_a, teeth_b) on cylindrical
    faces or circular edges of the two gears: b turns teeth_a/teeth_b times as far as a, in the
    opposite sense about the selected axes, flip=True for the same sense; a component mounted the
    other way round has its axis reversed). Gear rotations count relative to the line joining the two
    axes, so a planet whose axis is carried round by a carrier meshes correctly."""
    asm = _assembly(model)
    if kind not in MATES:
        raise ValueError(f"unknown mate {kind!r}; one of {', '.join(MATES)}")
    if (kind == "gear") != (ratio is not None):
        raise ValueError("ratio=(teeth_a, teeth_b) is required for, and only for, a gear mate")
    if ratio is not None:
        if len(ratio) != 2 or not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in ratio):
            raise ValueError("ratio must be two positive numbers")
    num, den = ratio if ratio is not None else (1, 1)
    if lock_rotation and kind != "concentric":
        raise ValueError("lock_rotation requires concentric mate")
    if limits is not None:
        if kind not in ("distance","angle") or positioning_only:
            raise ValueError("limits require a persistent distance or angle mate")
        lo,hi=limits
        value=distance if kind=="distance" else angle
        if not 0 <= lo <= value <= hi or lo==hi:
            raise ValueError("limits require 0 <= lower <= value <= upper and distinct limits")
    dlo,dhi=limits if limits is not None and kind=="distance" else (distance,distance)
    alo,ahi=limits if limits is not None and kind=="angle" else (angle,angle)
    try:
        if _select(model.doc, [a, b]) != 2:
            raise FeatureError("mate: could not select both entities")
        result = asm.AddMate5(MATES[kind], ALIGN[align], flip, distance, dhi, dlo, float(num), float(den),
                              angle, ahi, alo, positioning_only, lock_rotation, 0, 0)
        mate_feature, error = result if isinstance(result, tuple) else (result, 1)
    finally:
        model.doc.ClearSelection2(True)
    if error != _c.swAddMateError_e.swAddMateError_NoError or (mate_feature is None and not positioning_only):
        raise FeatureError(f"{kind} mate failed: {_MATE_ERRORS.get(error, error)}")
    model.doc.EditRebuild3()
    return mate_feature


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
