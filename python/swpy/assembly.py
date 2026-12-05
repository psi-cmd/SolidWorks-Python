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
