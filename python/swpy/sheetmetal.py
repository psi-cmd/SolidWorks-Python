"""Sheet metal beyond the base flange: edge and miter flanges, hems, sketched and lofted bends,
conversion of a solid, break corners, the flat pattern and its DXF/DWG export. Used through `Model`.

    part.base_flange(sketch, 2*mm, 1*mm)
    part.edge_flange(edge, 15*mm)                  # 90 degrees up, length to the outer virtual sharp
    part.hem(other_edge, "open", length=6*mm, gap=1*mm)
    part.flatten()                                 # unsuppress the Flat-Pattern
    part.export_flat_pattern(r"C:\\work\\plate.dxf")

Lengths in metres, angles in radians.
"""
import math
import os

from swpy import swconst as _c
from swpy.build import FeatureError, _check, _delete_feature, _marked, _as_list

POSITIONS = {"inside": _c.swFlangePositionTypes_e.swFlangePositionTypeMaterialInside,
             "outside": _c.swFlangePositionTypes_e.swFlangePositionTypeMaterialOutside,
             "bend_outside": _c.swFlangePositionTypes_e.swFlangePositionTypeBendOutside}
_BEND_POSITIONS = dict(POSITIONS, centerline=_c.swFlangePositionTypes_e.swFlangePositionTypeBendCenterLine)
LENGTH_FROM = {"outer": _c.swFlangeDimTypes_e.swFlangeDimTypeOuterVirtualSharp,
               "inner": _c.swFlangeDimTypes_e.swFlangeDimTypeInnerVirtualSharp,
               "tangent": _c.swFlangeDimTypes_e.swFlangeDimTypeBendTangentArc}
HEMS = {"open": (_c.swHemTypes_e.swHemTypeOpen, {"length", "gap"}),
        "closed": (_c.swHemTypes_e.swHemTypeClosed, {"length"}),
        "tear_drop": (_c.swHemTypes_e.swHemTypeTearDrop, {"angle", "radius"}),
        "rolled": (_c.swHemTypes_e.swHemTypeRolled, {"angle", "radius"})}
CORNERS = {"fillet": _c.swBreakCornerTypes_e.swBreakCornerTypeFillet,
           "chamfer": _c.swBreakCornerTypes_e.swBreakCornerTypeChamfer}
_RELIEF = _c.swSheetMetalReliefTypes_e.swSheetMetalReliefTear
JOG_DIMENSIONS = {"inside": _c.swJogDimensionPositionType_e.swJogDimensionPositionInsideOffset,
                  "outside": _c.swJogDimensionPositionType_e.swJogDimensionPositionOutsideOffset}
JOG_POSITIONS = {"centerline": _c.swJogPositionType_e.swJogPositionBendCenterline,
                 "inside": _c.swJogPositionType_e.swJogPositionMaterialInside,
                 "outside": _c.swJogPositionType_e.swJogPositionMaterialOutside,
                 "bend_outside": _c.swJogPositionType_e.swJogPositionBendOutside}
CLOSED_CORNERS = {"butt": _c.swClosedCornerTypes_e.swClosedCornerTypeButt,
                  "overlap": _c.swClosedCornerTypes_e.swClosedCornerTypeOverlap,
                  "underlap": _c.swClosedCornerTypes_e.swClosedCornerTypeUnderlap}
GUSSET_BACKS = {"rounded": 0, "flat": 1}            # swSheetMetalRibGussetType_e


def _choice(value, table, what):
    if value not in table:
        raise ValueError(f"unknown {what} {value!r} (use {', '.join(table)})")
    return table[value]


def _positive(**values):
    for name, value in values.items():
        if value is not None and not value > 0:
            raise ValueError(f"{name} must be positive")


def _radius(bend_radius):
    _positive(bend_radius=bend_radius)
    return bend_radius is None, bend_radius or 0.0


def _lines(edges, what):
    edges = _as_list(edges)
    if not edges:
        raise ValueError(f"{what} needs at least one edge")
    for edge in edges:
        if edge is None or "IEdge" not in getattr(edge, "interfaces", ()):
            raise TypeError(f"{what} takes model edges")
    return edges


def _names(model):
    return {f.Name for f in model.features()}


def _added(model, before, kind, what):
    """The feature of type `kind` a void native call created (with it SOLIDWORKS may add Sheet-Metal,
    Flat-Pattern and folders)."""
    asked = [f for f in model.features() if f.Name not in before and f.GetTypeName2() == kind]
    if not asked:
        raise FeatureError(f"{what} failed", what=what)
    return _check(asked[0], what)


def _flat_patterns(model):
    found = [f for f in model.features() if f.GetTypeName2() == "FlatPattern"]
    if not found:
        raise FeatureError("not a sheet-metal part (no Flat-Pattern feature)")
    return found


# ---------------------------------------------------------------- flanges

def edge_flange(model, edges, length, angle=math.pi / 2, *, length_from="outer", position="inside",
                bend_radius=None):
    """Edge flange on straight edges of a sheet-metal face, one profile per edge.
    length: blind length measured from the 'outer' or 'inner' virtual sharp or the bend 'tangent';
    position: 'inside' (the flange's outer face on the edge), 'outside' (its inner face on the edge)
    or 'bend_outside' (the bend starts at the edge). bend_radius: None = the sheet-metal default."""
    edges = _lines(edges, "edge flange")
    _positive(length=length)
    if not 0 < angle < math.pi:
        raise ValueError("angle must be in (0, pi)")
    dim = _choice(length_from, LENGTH_FROM, "length_from")
    pos = _choice(position, POSITIONS, "position")
    default_radius, radius = _radius(bend_radius)
    if len(edges) > 1 and length_from != "inner":
        # SOLIDWORKS sizes every edge after the first from its profile sketch: the inner virtual sharp
        raise ValueError("an edge flange on several edges measures length from the 'inner' virtual sharp "
                         "(pass length_from='inner', or one edge per call)")
    for edge in edges:
        if not edge.GetCurve().IsLine():
            raise ValueError("edge flange takes straight edges")
    from swpy.com import dispatch_array
    doc = model.doc
    sketches = []
    try:
        for edge in edges:
            sketches.append(_flange_profile(doc, edge, angle, length))
        fm = doc.FeatureManager
        data = _check(fm.CreateDefinition(_c.swFeatureNameID_e.swFmEdgeFlange), "edge flange definition")
        data.AddEdges(dispatch_array(edges), dispatch_array([s for s, _ in sketches]))
        data.UseDefaultBendRadius = default_radius
        if not default_radius:
            data.BendRadius = radius
        data.BendAngle = angle
        data.OffsetType = _c.swFlangeOffsetTypes_e.swFlangeOffsetBlind
        data.OffsetDistance = length
        data.OffsetDimType = dim
        data.PositionType = pos
        return _check(fm.CreateFeature(data), "edge flange")
    except Exception:
        for _, feature in sketches:
            _delete_feature(doc, feature)
        raise


def _flange_profile(doc, edge, angle, length):
    """Profile sketch for one edge (the native recipe): a sketch normal to the face through the edge,
    the edge converted into it and a rectangle `length` high on it (sketch y is the flange direction)."""
    feature = doc.InsertSketchForEdgeFlange(edge, angle, False)
    if feature is None:
        raise FeatureError("edge flange failed: no profile plane for the edge (an edge of a sheet-metal "
                           "face is needed)", what="edge flange")
    feature.Select2(False, 0)
    doc.EditSketch()
    sketch = doc.GetActiveSketch2()
    done = False
    try:
        doc.ClearSelection2(True)
        _marked(doc, [edge], 0, False)
        if not doc.SketchManager.SketchUseEdge3(False, False):
            raise FeatureError("edge flange failed: cannot convert the edge into the profile sketch")
        a, b = (lambda s: (s.GetStartPoint2(), s.GetEndPoint2()))(list(sketch.GetSketchSegments())[0])
        sm = doc.SketchManager
        sm.AddToDB = True
        try:
            sm.CreateLine(a.X, a.Y, 0, a.X, a.Y + length, 0)
            sm.CreateLine(a.X, a.Y + length, 0, b.X, b.Y + length, 0)
            sm.CreateLine(b.X, b.Y + length, 0, b.X, b.Y, 0)
        finally:
            sm.AddToDB = False
        done = True
    finally:
        doc.InsertSketch2(True)
        doc.ClearSelection2(True)
        if not done:
            _delete_feature(doc, feature)
    return sketch, feature


def miter_flange(model, sketch, edges, *, position="inside", bend_radius=None, gap=0.1e-3):
    """Miter flange: an open profile sketched on a plane normal to the first edge at its end, run
    along the edges (mitred where they meet). gap: rip gap between neighbouring flanges."""
    edges = _lines(edges, "miter flange")
    pos = _choice(position, POSITIONS, "position")
    default_radius, radius = _radius(bend_radius)
    if gap < 0:
        raise ValueError("gap must be nonnegative")
    doc = model.doc
    _marked(doc, sketch, 0, False)
    _marked(doc, edges, 0)
    return _check(doc.FeatureManager.InsertSheetMetalMiterFlange(
        default_radius, radius, gap, True, True, 0.5, 0.0, 0.0, _RELIEF, False, pos, 0.0, 0.0, None),
        "miter flange", hint="the profile must start on the first edge, in a plane normal to it")


def hem(model, edges, kind="open", *, length=None, gap=None, angle=None, radius=None, outside=False):
    """Hem along edges: 'open' (length, gap), 'closed' (length), 'tear_drop' or 'rolled' (angle,
    radius). outside=True puts the hem outside the face instead of inside it."""
    edges = _lines(edges, "hem")
    code, needs = _choice(kind, HEMS, "hem kind")
    given = {k for k, v in dict(length=length, gap=gap, angle=angle, radius=radius).items() if v is not None}
    if given != needs:
        raise ValueError(f"a {kind} hem takes {', '.join(sorted(needs))}"
                         + (f" (not {', '.join(sorted(given - needs))})" if given - needs else ""))
    _positive(length=length, gap=gap, radius=radius)
    if angle is not None and not 0 < angle < 2 * math.pi:
        raise ValueError("angle must be in (0, 2 pi)")
    doc = model.doc
    _marked(doc, edges, 0, False)
    return _check(doc.FeatureManager.InsertSheetMetalHem2(
        code, int(bool(outside)), False, length or 0.0, gap or 0.0, angle or 0.0, radius or 0.0, 0.0, None,
        True, _RELIEF, 1, True, 0.5, 0.0, 0.0), f"{kind} hem")


# ---------------------------------------------------------------- bends

def sketched_bend(model, sketch, fixed, angle=math.pi / 2, *, position="inside", reverse=False,
                  bend_radius=None):
    """Bend a sheet-metal face along the lines of a sketch on it. fixed: a point (x, y, z) on the face
    on the side that stays put; the other side turns by angle. position: where the bend sits about the
    line ('inside', 'outside', 'bend_outside', 'centerline'); reverse bends the other way."""
    pos = _choice(position, _BEND_POSITIONS, "position")
    default_radius, radius = _radius(bend_radius)
    if not 0 < angle < math.pi:
        raise ValueError("angle must be in (0, pi)")
    if len(fixed) != 3:
        raise ValueError("fixed is a point (x, y, z) on the face that stays")
    doc = model.doc
    fm = doc.FeatureManager
    data = _check(fm.CreateDefinition(_c.swFeatureNameID_e.swFmSketchBend), "sketched bend definition")
    data.BendAngle = angle
    data.UseDefaultBendRadius = default_radius
    if not default_radius:
        data.BendRadius = radius
    data.PositionType = pos
    data.ReverseDirection = bool(reverse)
    _marked(doc, sketch, 0, False)
    # the fixed side is where the face is picked (SetFixedFace is ignored)
    _pick_fixed(doc, fixed, "sketched bend")
    return _check(fm.CreateFeature(data), "sketched bend")


def _pick_fixed(doc, fixed, what):
    """Add the face at point `fixed` to the selection: the side of a bend line that stays put."""
    x, y, z = map(float, fixed)
    sm = doc.SelectionManager
    picked = doc.Extension.SelectByID2("", "FACE", x, y, z, True, 0, None, 0)
    face = sm.GetSelectedObject6(sm.GetSelectedObjectCount2(-1), -1) if picked else None
    on = face is not None and math.dist(face.GetClosestPointOn(x, y, z)[:3], (x, y, z)) < 1e-7
    if not on:      # SelectByID2 picks the face a ray through the point hits, also off the face
        doc.ClearSelection2(True)
        raise FeatureError(f"{what} failed: the fixed point {tuple(fixed)} is not on a face")


def _default_radius(model):
    sheet = [f for f in model.features() if f.GetTypeName2() == "SheetMetal"]
    if not sheet:
        raise FeatureError("not a sheet-metal part (no Sheet-Metal feature)")
    return sheet[0].GetDefinition().BendRadius


def jog(model, sketch, fixed, offset, angle=math.pi / 2, *, dimension="inside", position="inside",
        flip=False, fix_projected_length=False, bend_radius=None):
    """Jog: two bends along the one line of a sketch on a sheet-metal face, the side away from the
    point `fixed` (x, y, z, on the face) moved `offset` off the face. dimension: 'inside' (the moved
    part's faces shift by offset) or 'outside' (offset is the clear distance between the two parts,
    so they shift offset + thickness). angle: of the jog's web; position: where the first bend sits
    about the line ('inside', 'outside', 'bend_outside', 'centerline'); flip jogs the other way;
    fix_projected_length keeps the moved part's projected length (else the material is kept).
    bend_radius: None = the sheet-metal default."""
    _positive(offset=offset, bend_radius=bend_radius)
    if not 0 < angle < math.pi:
        raise ValueError("angle must be in (0, pi)")
    dim = _choice(dimension, JOG_DIMENSIONS, "jog dimension")
    pos = _choice(position, JOG_POSITIONS, "jog position")
    if len(fixed) != 3:
        raise ValueError("fixed is a point (x, y, z) on the face that stays")
    radius = _default_radius(model) if bend_radius is None else bend_radius
    doc = model.doc
    _marked(doc, sketch, 0, False)
    _pick_fixed(doc, fixed, "jog")
    before = _names(model)
    # this call takes the angle in degrees (1.57 made nothing, 90 a right-angle jog; verified)
    doc.InsertSheetMetalJog(math.degrees(angle), float(radius), float(offset), bool(flip),
                            bool(fix_projected_length), dim, pos)
    doc.ClearSelection2(True)
    return _added(model, before, "Jog", "jog")


def lofted_bend(model, profiles, thickness, *, formed=True, bends=4):
    """Lofted bend between two open profiles on parallel planes, the material inside them.
    formed=True makes a smooth (formed) transition; formed=False a bent one with `bends` bend
    lines per transition segment."""
    profiles = _as_list(profiles)
    if len(profiles) != 2:
        raise ValueError("lofted bend takes two profiles")
    _positive(thickness=thickness)
    if not formed and (not isinstance(bends, int) or bends < 1):
        raise ValueError("bends must be a positive integer")
    doc = model.doc
    _marked(doc, profiles, 1, False)
    return _check(doc.FeatureManager.InsertSheetMetalLoftedBend2(
        0, thickness, bool(formed), 0.001, False, _c.swLoftedBendFacetOptions_e.swBendsPerTransitionSegment,
        0.0005, bends, 0.0, 0.0), "lofted bend", hint="two open profiles on parallel planes are needed")


def convert_to_sheet_metal(model, fixed_face, thickness, bend_radius, *, bend_edges=(), gap=0.1e-3,
                           keep_body=False):
    """Turn a solid into sheet metal: fixed_face becomes the base (thickness taken into the solid),
    the faces meeting it at bend_edges become flanges, ripped apart at their shared edges (gap).
    keep_body keeps the original solid as well."""
    _positive(thickness=thickness, bend_radius=bend_radius)
    if gap < 0:
        raise ValueError("gap must be nonnegative")
    edges = _as_list(bend_edges)
    doc = model.doc
    _marked(doc, fixed_face, 0, False)
    if edges:
        _marked(doc, edges, 1)
    before = _names(model)
    doc.FeatureManager.InsertConvertToSheetMetal2(thickness, False, False, bend_radius, gap, _RELIEF, 0.5,
                                                  1, 0.5, bool(keep_body))
    return _added(model, before, "SolidToSheetMetal", "convert to sheet metal")


def break_corner(model, edges, distance, kind="fillet"):
    """Fillet or chamfer the corner edges through the sheet's thickness (flat corners of flanges)."""
    edges = _lines(edges, "break corner")
    code = _choice(kind, CORNERS, "break corner kind")
    _positive(distance=distance)
    doc = model.doc
    _marked(doc, edges, 0, False)
    before = _names(model)
    doc.InsertSheetMetalBreakCorner(code, distance)
    return _added(model, before, "BreakCorner", f"break corner ({kind})")


def closed_corner(model, extend, match, kind="butt", gap=0.1e-3):
    """Close the corner between two flanges: the end face(s) `extend` of one flange and the end
    face(s) `match` of the other (the faces across the corner gap). kind: 'overlap' (the extended
    flange runs over the other's end to its outer face, the other stops `gap` short), 'underlap'
    (the other way round) or 'butt' (both end `gap` apart across the corner's diagonal)."""
    code = _choice(kind, CLOSED_CORNERS, "closed corner kind")
    _positive(gap=gap)
    extend, match = _as_list(extend), _as_list(match)
    if not extend or not match or any(f is None for f in extend + match):
        raise ValueError("give the end faces to extend and the end faces to match")
    from swpy.build import modify_feature
    doc = model.doc
    _marked(doc, extend, 1, False)
    _marked(doc, match, 1073741824)     # the mark the API example gives the faces to match
    before = _names(model)
    doc.InsertSheetMetalClosedCorner()
    doc.ClearSelection2(True)
    feature = _added(model, before, "CornerFeat", "closed corner")

    def settle(data):
        data.CornerType = code
        data.GapDistance = float(gap)
    try:
        modify_feature(model, feature, settle)
    except FeatureError:
        _delete_feature(doc, feature)
        raise
    return feature


def gusset(model, face1, face2, depth, width, thickness, *, offset, back="rounded"):
    """Sheet-metal gusset (a formed rib across a bend) between the two flat faces of the bend:
    `depth` pressed into the bend's inside corner, `width` across, `thickness` of the formed sheet,
    its centre `offset` from the end of the bend. back: 'rounded' or 'flat'."""
    _positive(depth=depth, width=width, thickness=thickness)
    if not offset >= 0:
        raise ValueError("offset must be >= 0")
    code = _choice(back, GUSSET_BACKS, "gusset back")
    if face1 is None or face2 is None:
        raise ValueError("give the two flat faces of the bend")
    doc = model.doc
    _marked(doc, [face1, face2], 0, False)
    f = doc.FeatureManager.InsertSheetMetalGussetFeature3(
        True, float(offset), False, _c.swSheetMetalGussetProfileDimType_e.swSheetMetalGussetProfileDimType_IndentDepth,
        float(depth), 0.0, False, 0.0, 0.0, False, float(width), float(thickness), False, 0.0, False, 0.0,
        False, 0.0, code, False, 0.0, False, False, False)
    doc.ClearSelection2(True)
    return _check(f, "sheet-metal gusset", hint="select the two flat faces either side of one bend")


# ---------------------------------------------------------------- flat pattern

def flattened(model):
    """True when the part shows its flat pattern."""
    return not _flat_patterns(model)[0].IsSuppressed()


def flatten(model, flat=True):
    """Show the flat pattern (unsuppress the Flat-Pattern feature) or fold the part back (flat=False)."""
    action = (_c.swFeatureSuppressionAction_e.swUnSuppressFeature if flat
              else _c.swFeatureSuppressionAction_e.swSuppressFeature)
    for feature in _flat_patterns(model):
        feature.SetSuppression2(action, _c.swInConfigurationOpts_e.swThisConfiguration, None)
    if flattened(model) != bool(flat):
        raise FeatureError(f"cannot {'flatten' if flat else 'fold'} the part")


def export_flat_pattern(model, path, *, bend_lines=True):
    """Write the flat pattern to a .dxf or .dwg file (the part must be saved). bend_lines adds the
    bend lines. Returns the path."""
    path = os.path.abspath(path)
    if os.path.splitext(path)[1].lower() not in (".dxf", ".dwg"):
        raise ValueError("flat pattern export writes .dxf or .dwg")
    doc = model.doc
    source = doc.GetPathName()
    if not source:
        raise FeatureError("save the part before exporting its flat pattern")
    _flat_patterns(model)
    options = 1 | (4 if bend_lines else 0)        # geometry | bend lines
    if os.path.exists(path):
        os.remove(path)
    ok = doc.ExportToDWG2(path, source, _c.swExportToDWG_e.swExportToDWG_ExportSheetMetal, True, None,
                          False, False, options, None)
    if not ok or not os.path.isfile(path):
        raise FeatureError(f"flat pattern export to {path} failed")
    return path


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
