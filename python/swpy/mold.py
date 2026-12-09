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
