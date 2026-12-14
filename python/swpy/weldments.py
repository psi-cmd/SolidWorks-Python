"""Weldments: structural members from SOLIDWORKS' weldment profile library, trim/extend, end caps,
gussets, cosmetic and solid fillet weld beads, and the cut list. Used through `Model`.

    with frame.sketch(frame.planes.front) as s:
        s.rect((0, 0), 400*mm, 300*mm)
    frame.structural_member(s, "iso", "square tube", "40 x 40 x 4")   # one mitred frame
    frame.cut_list()        # [{"name", "quantity", "length" (m), "description", "properties", ...}]

Profiles are the library feature parts (.sldlfp) in the configured weldment-profile folder, one per
standard and kind, their sizes the part's configurations: `profiles()` and `profile_sizes()` read
them; no dimensions are kept here. Lengths in metres, angles in radians.
"""
import math
import os

from swpy import swconst as _c
from swpy.build import FeatureError, Sketch, _as_list, _check

CORNERS = {"miter": _c.swSolidworksWeldmentEndCondOptions_e.swEndConditionMiter,
           "butt1": _c.swSolidworksWeldmentEndCondOptions_e.swEndConditionButt1,
           "butt2": _c.swSolidworksWeldmentEndCondOptions_e.swEndConditionButt2}
GUSSET_LOCATIONS = {"start": 0, "middle": 1, "end": 2}          # swGussetProfileLocationType_e
GUSSET_SIDES = {"inner": _c.swGussetThicknessType_e.swGussetThicknessInner,
                "both": _c.swGussetThicknessType_e.swGussetThicknessBothSides,
                "outer": _c.swGussetThicknessType_e.swGussetThicknessOuter}
_UNIT = {0: 1e-3, 1: 1e-2, 2: 1.0, 3: 0.0254}                     # swLengthUnit_e


def _sw():
    from swpy import _host
    return _host._sw


def _profile_root():
    root = _sw().GetUserPreferenceStringValue(
        _c.swUserPreferenceStringValue_e.swFileLocationsWeldmentProfiles) or ""
    roots = [r for r in root.split(";") if r and os.path.isdir(r)]
    if not roots:
        raise FeatureError("no weldment profile folder configured")
    return roots


def profiles(standard=None) -> dict:
    """{standard: [kinds]} of the installed weldment profiles ('iso': ['angle iron', 'c channel',
    'pipe', 'rectangular tube', 'sb beam', 'square tube'], ...), or {kind: path} for one standard."""
    out = {}
    for root in _profile_root():
        for std in sorted(os.listdir(root)):
            folder = os.path.join(root, std)
            if not os.path.isdir(folder):
                continue
            kinds = {f[:-7]: os.path.join(folder, f) for f in sorted(os.listdir(folder))
                     if f.lower().endswith(".sldlfp")}
            if kinds:
                out.setdefault(std, {}).update(kinds)
    if standard is None:
        return {std: list(kinds) for std, kinds in out.items()}
    match = {k.lower(): k for k in out}
    if standard.lower() not in match:
        raise ValueError(f"unknown weldment standard {standard!r} (installed: {', '.join(out)})")
    return out[match[standard.lower()]]


def _profile(standard, kind):
    kinds = profiles(standard)
    match = {k.lower(): k for k in kinds}
    if kind.lower() not in match:
        raise ValueError(f"no {kind!r} profile in {standard!r} (use {', '.join(kinds)})")
    return kinds[match[kind.lower()]]


def profile_sizes(standard, kind) -> list:
    """Sizes (configurations of the profile part) of a profile kind: ['20 x 20 x 2', ...]."""
    return list(_sw().GetConfigurationNames(_profile(standard, kind)) or [])


def _segments(items):
    """Sketch segments of a Sketch (its non-construction ones), or given segments."""
    out = []
    for item in _as_list(items):
        if isinstance(item, Sketch):
            if item.feature is None:
                raise ValueError("close the sketch before using it for a structural member")
            out += [s for s in item.feature.GetSpecificFeature2().GetSketchSegments() or []
                    if not s.ConstructionGeometry]
        elif item is None:
            raise ValueError("a segment is missing")
        else:
            out.append(item)
    return out


def _weldment_feature(model):
    if not any(f.GetTypeName2() == "WeldmentFeature" for f in model.features()):
        _check(model.doc.FeatureManager.InsertWeldmentFeature(), "weldment feature")


def structural_member(model, path, standard, kind, size, *, corner="miter", angle=0.0, mirror=False,
                      groups=None):
    """Structural member along `path`: a closed Sketch (its non-construction segments) or sketch
    segments. Profile `kind` of `standard` in `size` (see profiles / profile_sizes). corner: 'miter',
    'butt1', 'butt2' or None (no corner treatment) where the group's segments meet; angle: profile
    rotation (rad); mirror: mirror the profile. groups: instead of `path`, a list of segment lists
    made in one feature (SOLIDWORKS trims later groups against earlier ones). Returns the feature."""
    if corner is not None and corner not in CORNERS:
        raise ValueError(f"unknown corner treatment {corner!r} (use {', '.join(CORNERS)} or None)")
    if not math.isfinite(angle):
        raise ValueError("angle must be finite")
    sets = [_segments(g) for g in groups] if groups is not None else [_segments(path)]
    if not sets or any(not s for s in sets):
        raise ValueError("give the sketch or segments the member follows")
    profile = _profile(standard, kind)
    sizes = list(_sw().GetConfigurationNames(profile) or [])
    if size not in sizes:
        raise ValueError(f"no size {size!r} of {standard} {kind} (use {', '.join(sizes)})")
    from swpy.com import dispatch_array
    _weldment_feature(model)
    fm = model.doc.FeatureManager
    made = []
    for segs in sets:
        g = fm.CreateStructuralMemberGroup()
        g.Segments = dispatch_array(segs)
        if g.GetSegmentsCount() != len(segs):
            raise FeatureError("SOLIDWORKS did not take every segment of a group")
        g.ApplyCornerTreatment = corner is not None
        if corner is not None:
            g.CornerTreatmentType = CORNERS[corner]
        g.Angle = float(angle)
        g.MirrorProfile = bool(mirror)
        made.append(g)
    before = len(model.bodies())
    model.doc.ClearSelection2(True)
    f = fm.InsertStructuralWeldment5(profile, 1, True, dispatch_array(made), size)
    _check(f, f"structural member {standard} {kind} {size}")
    if len(model.bodies()) <= before:
        raise FeatureError(f"structural member {f.Name} made no body")
    return f


def trim(model, bodies, boundary, *, gap=0.0):
    """Trim (or extend) `bodies` to a boundary: bodies or faces. gap: weld gap (m). Returns the
    feature."""
    bodies, boundary = _as_list(bodies), _as_list(boundary)
    if not bodies or not boundary or any(b is None for b in bodies + boundary):
        raise ValueError("give the bodies to trim and the bodies or faces to trim them to")
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("gap must be >= 0")
    from swpy.com import dispatch_array, identity, unwrap
    if {identity(unwrap(b)) for b in bodies} & {identity(unwrap(b)) for b in boundary}:
        raise ValueError("a body cannot be trimmed against itself")
    model.doc.ClearSelection2(True)
    f = model.doc.FeatureManager.InsertWeldmentTrimFeature2(
        _c.swSolidworksWeldmentEndCondOptions_e.swEndConditionTrim,
        _c.swWeldmentTrimExtendOptionType_e.swWeldmentTrimExtendOption_WeldGap, float(gap),
        dispatch_array(bodies), dispatch_array(boundary))
    return _check(f, "weldment trim")


def end_cap(model, faces, thickness, *, offset=0.0):
    """End caps on the open end faces of structural members, `thickness` outward, inset `offset`
    from the profile's outer edge (0: the full outline). Returns the feature."""
    faces = _as_list(faces)
    if not faces or any(f is None for f in faces):
        raise ValueError("give the end faces to cap")
    if not math.isfinite(thickness) or thickness <= 0:
        raise ValueError("thickness must be positive")
    if not math.isfinite(offset) or offset < 0:
        raise ValueError("offset must be >= 0")
    from swpy.com import dispatch_array
    model.doc.ClearSelection2(True)
    f = model.doc.FeatureManager.InsertEndCapFeature2(float(thickness), True, False, float(offset), 0.5,
                                                      0.0, dispatch_array(faces))
    return _check(f, "end cap")


def gusset(model, face1, face2, thickness, d1, d2, *, location="middle", sides="both"):
    """Triangular gusset between two planar faces of members meeting at an edge: legs d1 along face1
    and d2 along face2 (m), `thickness` placed 'both' sides of the profile plane, 'inner' or
    'outer'; location: 'start', 'middle' or 'end' of the common edge. Returns the feature."""
    if location not in GUSSET_LOCATIONS:
        raise ValueError(f"unknown gusset location {location!r} (use {', '.join(GUSSET_LOCATIONS)})")
    if sides not in GUSSET_SIDES:
        raise ValueError(f"unknown gusset sides {sides!r} (use {', '.join(GUSSET_SIDES)})")
    for v in (thickness, d1, d2):
        if not math.isfinite(v) or v <= 0:
            raise ValueError("thickness and legs must be positive")
    if face1 is None or face2 is None:
        raise ValueError("give the two faces")
    from swpy.com import dispatch_array
    model.doc.ClearSelection2(True)
    f = model.doc.FeatureManager.InsertGussetFeature2(
        float(thickness), GUSSET_SIDES[sides], GUSSET_LOCATIONS[location], False, float(d1), float(d2),
        0.0, 0.0, 0.0, False, 0.0, 0, False, False, False, dispatch_array([face1, face2]))
    return _check(f, "gusset", hint="the faces must be planar and meet at an edge")


def _bead_faces(faces, other_faces, size):
    """Validate the shared face-set contract before changing selection."""
    if not math.isfinite(size) or size <= 0:
        raise ValueError("weld bead size must be positive and finite")
    from swpy.build import _unique
    sets = []
    for items in (faces, other_faces):
        items = _as_list(items)
        if not items or any("IFace2" not in getattr(f, "interfaces", ()) for f in items):
            raise ValueError("give two nonempty sets of faces")
        sets.append(_unique(items))
    if any(f in sets[1] for f in sets[0]):
        raise ValueError("a face cannot be in both weld bead sets")
    return sets


def cosmetic_weld_bead(model, faces, other_faces, size):
    """Cosmetic weld between two face sets, size in metres. Returns a list of
    weld features (one or more seams); does not add solid material.
    Face mode only. SOLIDWORKS determines the weld path from the faces.
    """
    a, b = _bead_faces(faces, other_faces, size)
    from swpy.build import _marked
    from swpy.com import dispatch_array
    model.activate()
    doc = model.doc
    try:
        _marked(doc, a, 4, False)
        _marked(doc, b, 8, True)
        result = doc.FeatureManager.InsertCosmeticWeldBead2(
            0, dispatch_array(a), dispatch_array(b), float(size))
        if not result:
            raise FeatureError("cosmetic weld bead failed: SOLIDWORKS found no weld path")
        return [_check(f, "cosmetic weld bead") for f in result]
    finally:
        doc.ClearSelection2(True)


def fillet_weld_bead(model, faces, other_faces, size, *, edge_count=1):
    """Solid, full-length, one-sided fillet weld without penetration.
    Two intersecting face sets; edge_count is the number of intersecting
    edges selected for welding (all included). Size in metres.
    SOLIDWORKS may reject the joint geometry even when a cosmetic bead
    succeeds. Returns the feature; other weld types are not wrapped.
    """
    a, b = _bead_faces(faces, other_faces, size)
    if isinstance(edge_count, bool) or not isinstance(edge_count, int) or edge_count < 1:
        raise ValueError("edge_count must be a positive integer")
    from System import Array, Int32
    from swpy.build import _marked
    from swpy.com import dispatch_array
    model.activate()
    doc = model.doc
    try:
        _marked(doc, a, 1, False)
        _marked(doc, b, 2, True)
        size = float(size)
        f = doc.FeatureManager.InsertFilletBeadFeature3(
            0, size, size, 2, size, 2 * size, 0, size, size, 2, size, 0,
            edge_count, Array[Int32]([0] * edge_count), 0, None,
            dispatch_array(a), dispatch_array(b))
        return _check(f, "fillet weld bead",
                      hint="check intersecting faces and edge count; native geometry may be unsuitable")
    finally:
        doc.ClearSelection2(True)


def _number(text, scale):
    try:
        return float(text) * scale
    except (TypeError, ValueError):
        return None


def cut_list(model) -> list:
    """The weldment cut list, updated: one item per group of identical bodies,
    {"name", "quantity", "length" (m, None if not a member; read from the shown property, so at the
    document's display precision), "description", "material", "bodies", "properties" (all cut-list
    properties as shown)}."""
    folders = [f for f in model.features() if f.GetTypeName2() == "SolidBodyFolder"]
    if not folders:
        return []
    folders[0].GetSpecificFeature2().UpdateCutList()
    unit = _UNIT.get(model.doc.GetUserPreferenceIntegerValue(_c.swUserPreferenceIntegerValue_e.swUnitsLinear), 1e-3)
    out = []
    sub = folders[0].GetFirstSubFeature()
    while sub is not None:
        if sub.GetTypeName2() == "CutListFolder":
            folder = sub.GetSpecificFeature2()
            pm = sub.CustomPropertyManager
            props = {}
            for name in pm.GetNames() or []:
                r = pm.Get6(name, False, "", "", False, False)
                props[name] = r[2] if isinstance(r, tuple) else r
            up = {k.upper(): v for k, v in props.items()}
            out.append({"name": sub.Name,
                        "quantity": int(_number(up.get("QUANTITY"), 1) or folder.GetBodyCount()),
                        "length": _number(up.get("LENGTH"), unit),
                        "description": up.get("DESCRIPTION", ""),
                        "material": up.get("MATERIAL", ""),
                        "bodies": list(folder.GetBodies() or []),
                        "properties": props})
        sub = sub.GetNextSubFeature()
    return out
