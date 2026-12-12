"""Mold tools: parting line, shut-off surfaces, parting surface and tooling split (core and cavity).

The order is the SOLIDWORKS one: `parting_line` splits the part's faces into core and cavity
surface bodies; `shut_off_surface` closes through-openings; `parting_surface` grows a sheet
outward from the parting line; `tooling_split` cuts a block (a sketch extruded both ways) into
the core and cavity solids. Lengths are metres, angles radians.
"""
import math
from typing import Literal

from swpy.build import FeatureError, _as_list, _check, _marked

_PARTING_STATUS = {1: "redundant edges", 2: "the parting line edges do not close",
                   3: "separable", 4: "the part does not separate into core and cavity"}
_PARTING_MODES = {"tangent": 0, "normal": 1, "perpendicular": 4}


def parting_line(model, edges, pull, *, flip: bool = False):
    """Parting line along `edges` (a closed loop round the part), with the pull direction normal
    to `pull` (a plane or planar face), or opposite with flip=True. SOLIDWORKS sorts the part's
    faces into core and cavity surface bodies. The edges must close (checked here: SOLIDWORKS
    accepts an open chain as separable). Raises FeatureError, removing the feature, when
    SOLIDWORKS reports the part does not separate (faces that would draft both ways)."""
    edges = _as_list(edges)
    if not edges or any(e is None or "IEdge" not in e.interfaces for e in edges):
        raise ValueError("give the parting line edges")
    if pull is None:
        raise ValueError("give the pull direction as a plane or planar face")
    _closed_loop(edges)
    doc = model.doc
    try:
        _marked(doc, pull, 1, False)
        _marked(doc, edges, 4)
        feature = _check(doc.FeatureManager.InsertMoldPartingLine(bool(flip)), "parting line")
    finally:
        doc.ClearSelection2(True)
    status = feature.GetDefinition().Status()
    if status != 3:
        from swpy.build import _delete_feature
        _delete_feature(doc, feature)
        raise FeatureError(f"parting line: {_PARTING_STATUS.get(status, f'status {status}')}",
                           what="parting line")
    return feature


def _closed_loop(edges, tol=1e-9):
    """Raise ValueError unless every end vertex is shared by exactly two of the edges (a closed
    edge, such as a full circle, has none)."""
    ends = []
    for edge in edges:
        for vertex in (edge.GetStartVertex(), edge.GetEndVertex()):
            if vertex is not None:
                ends.append(tuple(vertex.GetPoint()))
    open_ends = [p for p in ends if sum(math.dist(p, q) <= tol for q in ends) != 2]
    if open_ends:
        raise ValueError(f"parting line edges must form a closed loop ({len(open_ends)} loose ends)")


def shut_off_surface(model, edges):
    """Shut-off surface closing the through-openings bounded by `edges` (one edge of each opening's
    loop is enough), so the core and cavity surface bodies are closed. Needs a parting line."""
    edges = _as_list(edges)
    if not edges or any(e is None or "IEdge" not in e.interfaces for e in edges):
        raise ValueError("give an edge of each opening to shut off")
    doc = model.doc
    try:
        _marked(doc, edges, 0, False)
        feature = _check(doc.FeatureManager.InsertMoldShutOffSurface(), "shut-off surface")
    finally:
        doc.ClearSelection2(True)
    return feature


def parting_surface(model, distance: float, *,
                    mode: Literal["perpendicular", "tangent", "normal"] = "perpendicular",
                    angle: float = 0.0, reverse: bool = False, knit: bool = True,
                    smooth: float | None = None):
    """Parting surface grown `distance` outward from the existing parting line. mode:
    'perpendicular' (normal to the pull direction), 'tangent' or 'normal' (to the part's faces at
    the parting line, tilted by `angle`). smooth: blend radius-like distance between adjacent
    edges (None: sharp). knit joins the pieces into one sheet."""
    if mode not in _PARTING_MODES:
        raise ValueError(f"unknown parting surface mode {mode!r} (use {', '.join(_PARTING_MODES)})")
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError("distance must be positive")
    if mode == "perpendicular" and angle:
        raise ValueError("angle applies to the tangent and normal modes")
    if not math.isfinite(angle) or abs(angle) >= math.pi / 2:
        raise ValueError("angle must be below 90 degrees")
    if smooth is not None and (not math.isfinite(smooth) or smooth <= 0):
        raise ValueError("smooth must be a positive distance (or None for sharp)")
    doc = model.doc
    doc.ClearSelection2(True)
    try:
        feature = _check(doc.FeatureManager.InsertMoldPartingSurface(
            _PARTING_MODES[mode], False, bool(reverse), float(distance), float(angle),
            1 if smooth is None else 2, float(smooth or 0.0), bool(knit)), "parting surface",
            "create the parting line first")
    finally:
        doc.ClearSelection2(True)
    return feature


def mold_surface_bodies(model) -> dict:
    """The sheets in SOLIDWORKS' mold folders: {'core': [...], 'cavity': [...], 'parting': [...]}."""
    names = {"Core Surface Bodies": "core", "Cavity Surface Bodies": "cavity",
             "Parting Surface Bodies": "parting"}
    found = {"core": [], "cavity": [], "parting": []}
    feature = model.doc.FirstFeature()
    while feature is not None:
        if feature.GetTypeName2() == "SurfaceBodyFolder":
            sub = feature.GetFirstSubFeature()
            while sub is not None:
                if sub.GetTypeName2() == "MoldSrfBodyFolder" and sub.Name in names:
                    found[names[sub.Name]] = list(sub.GetSpecificFeature2().GetBodies() or [])
                sub = sub.GetNextSubFeature()
        feature = feature.GetNextFeature()
    return found


def tooling_split(model, sketch, cavity_depth: float, core_depth: float, *,
                  interlock: float | None = None):
    """Tooling split: the closed `sketch` (a block outline, normally a rectangle round the part,
    on a plane normal to the pull direction) is extruded `cavity_depth` along the pull direction
    and `core_depth` against it and cut by the parting surface into the cavity and core solids.

    The block must enclose the core, cavity and parting surfaces SOLIDWORKS made (taken from its
    mold folders). Without an interlock the parting surface must reach past the outline. With
    interlock=angle (radians) the parting surface stays inside the outline and the sketch plane
    must lie off it (above or below): ruled interlock faces at that draft join them. SOLIDWORKS
    then leaves a small void at the parting surface's corners (core + cavity + part fell short of
    a 60 x 50 x 35 mm block by 0.79 mm3 at 5 degrees, 4.0 mm3 at 10; exact without interlock).
    Returns the feature; raises FeatureError, removing it, when no core and cavity were made.
    """
    from swpy.build import Sketch, _delete_feature
    for v, n in ((cavity_depth, "cavity_depth"), (core_depth, "core_depth")):
        if not math.isfinite(v) or v <= 0:
            raise ValueError(f"{n} must be positive")
    if interlock is not None and not 0 < interlock < math.pi / 2:
        raise ValueError("interlock draft must be between 0 and 90 degrees (radians)")
    if isinstance(sketch, Sketch):
        if sketch.feature is None:
            raise ValueError("close the sketch first")
        sketch = sketch.feature
    if sketch is None:
        raise ValueError("give the block outline sketch")
    surfaces = mold_surface_bodies(model)
    missing = [k for k, v in surfaces.items() if not v]
    if missing:
        raise FeatureError(f"tooling split needs {', '.join(missing)} surface bodies "
                           "(parting line, shut-off and parting surface first)", what="tooling split")
    doc = model.doc
    solids = len(model.bodies())
    try:
        _marked(doc, sketch, 0, False)
        _marked(doc, surfaces["core"], 1)
        _marked(doc, surfaces["cavity"], 2)
        _marked(doc, surfaces["parting"], 4)
        feature = _check(doc.FeatureManager.InsertMoldCoreCavitySolids(
            float(cavity_depth), float(core_depth), interlock is not None, float(interlock or 0.0)),
            "tooling split")
    finally:
        doc.ClearSelection2(True)
    if len(model.bodies()) < solids + 2:
        _delete_feature(doc, feature)
        raise FeatureError("tooling split made no core and cavity (does the block enclose the part"
                           " and, without interlock, does the parting surface reach past it?)",
                           what="tooling split")
    return feature


# ------------------------------------------------------------------ draft and undercut analysis
# SOLIDWORKS' Draft Analysis and Undercut Analysis tools have no working API (the legacy
# IModelDoc2.MoldDraftAnalysis / IFeatureManager.MoldUndercutDetect2 return without colouring
# anything), so both are computed here from the faces: oriented normals at tessellation samples,
# and native ray casts along the pull direction.

def _pull(direction):
    d = tuple(float(x) for x in direction)
    n = math.sqrt(sum(x * x for x in d))
    if len(d) != 3 or not n or not all(math.isfinite(x) for x in d):
        raise ValueError("the pull direction must be a nonzero XYZ vector")
    return tuple(x / n for x in d)


def _part_bodies(model):
    if model.doc.GetType() != 1:          # swDocPART
        raise ValueError("draft and undercut analysis work on a part")
    bodies = list(model.doc.GetBodies2(0, True) or [])       # visible solid bodies
    if not bodies:
        raise FeatureError("the part has no solid body")
    return bodies


def _samples(face, limit):
    """(point, outward unit normal) at up to `limit` points on the face: the tessellation triangle
    centroids pulled onto the face, with the exact normal there."""
    from swpy.geometry import face_normal
    v = list(face.GetTessTriangles(True) or [])
    tris = [v[k:k + 9] for k in range(0, len(v) - 8, 9)]
    if len(tris) > limit:
        tris = [tris[round(i * (len(tris) - 1) / (limit - 1))] for i in range(limit)]
    out = []
    for tri in tris:
        c = [(tri[i] + tri[i + 3] + tri[i + 6]) / 3 for i in range(3)]
        q = face.GetClosestPointOn(*c)
        if q is None:
            continue
        p = tuple(q[:3])
        try:
            out.append((p, face_normal(face, p, tolerance=1e-7)))
        except FeatureError:
            continue
    if not out:
        raise FeatureError("could not sample a face of the part")
    return out


DRAFT_KINDS = ("positive", "negative", "requires draft", "straddle")


def draft_analysis(model, pull=(0.0, 1.0, 0.0), angle=math.radians(1.0), *, samples=48):
    """Draft of every face of a part against the `pull` direction (model space), at least `angle`
    (rad) counting as drafted. One dict per face: face, kind ('positive' - the face leans toward
    the pull, 'negative', 'requires draft' - within +-angle of parallel to the pull somewhere,
    'straddle' - both positive and negative beyond the angle), min and max draft (rad; the draft at
    a point is 90 deg minus the angle between the outward normal and the pull)."""
    d = _pull(pull)
    if not (0 <= angle < math.pi / 2):
        raise ValueError("the draft angle must be in [0, 90 deg)")
    if samples < 1:
        raise ValueError("samples must be at least 1")
    rows = []
    for body in _part_bodies(model):
        for face in body.GetFaces() or []:
            drafts = [math.asin(max(-1.0, min(1.0, sum(a * b for a, b in zip(n, d)))))
                      for _, n in _samples(face, samples)]
            lo, hi = min(drafts), max(drafts)
            if hi > angle and lo < -angle:
                kind = "straddle"
            elif lo >= angle:
                kind = "positive"
            elif hi <= -angle:
                kind = "negative"
            else:
                kind = "requires draft"
            rows.append({"face": face, "kind": kind, "min": lo, "max": hi})
    return rows


def undercut_analysis(model, pull=(0.0, 1.0, 0.0), *, samples=24, offset=1e-6):
    """Which faces of a part a mold pulling along +-`pull` cannot release. From each face sample
    (moved `offset` m off the face) a ray goes along +pull and one along -pull; a face is seen from
    that side when none of its rays hits the part. One dict per face: face, up and down (the share
    of the face's samples seen from +pull and from -pull), kind ('up' / 'down': seen whole from that
    side only, 'both', or 'undercut': seen whole from neither side - it needs a side action)."""
    from swpy.geometry import ray_intersections
    d = _pull(pull)
    if samples < 1 or offset <= 0:
        raise ValueError("samples must be at least 1 and offset positive")
    bodies = _part_bodies(model)
    faces, starts = [], []
    for body in bodies:
        for face in body.GetFaces() or []:
            pts = [tuple(p[i] + n[i] * offset for i in range(3)) for p, n in _samples(face, samples)]
            faces.append((face, len(starts), len(starts) + len(pts)))
            starts += pts
    seen = {}
    for sign in (1, -1):
        v = tuple(sign * x for x in d)
        hits = ray_intersections(model, bodies, starts, [v] * len(starts))
        blocked = {h["ray_index"] for h in hits if h["distance"] > 0}
        seen[sign] = [i not in blocked for i in range(len(starts))]
    rows = []
    for face, a, b in faces:
        up = sum(seen[1][a:b]) / (b - a)
        down = sum(seen[-1][a:b]) / (b - a)
        kind = ("both" if up == 1 and down == 1 else "up" if up == 1 else "down" if down == 1
                else "undercut")
        rows.append({"face": face, "up": up, "down": down, "kind": kind})
    return rows

