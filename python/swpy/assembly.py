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
DATA_MATES = {                      # made with CreateMateData / CreateMate
    "screw": _c.swMateType_e.swMateSCREW,
    "rack_pinion": _c.swMateType_e.swMateRACKPINION,
}
ADVANCED_MATES = {                  # CreateMateData / CreateMate, see _advanced_mate
    "width": _c.swMateType_e.swMateWIDTH,
    "slot": _c.swMateType_e.swMateSLOT,
    "symmetric": _c.swMateType_e.swMateSYMMETRIC,
    "hinge": _c.swMateType_e.swMateHINGE,
    "linear_coupler": _c.swMateType_e.swMateLINEARCOUPLER,
    "universal_joint": _c.swMateType_e.swMateUNIVERSALJOINT,
    "profile_center": _c.swMateType_e.swMatePROFILECENTER,
    "lock": _c.swMateType_e.swMateLOCK,
    "cam": _c.swMateType_e.swMateCAMFOLLOWER,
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
    """Component by its exact name ('bolt-1', or 'sub-1/bolt-1' inside a subassembly), or None.

    The native lookup can answer 'bolt-1' with a nested 'sub-1/bolt-1' (B54); the name is checked."""
    found = _assembly(model).GetComponentByName(name)
    if found is not None and found.Name2 == name:
        return found
    return next((c for c in components(model, False) if c.Name2 == name), None)


_ANCHORS = ("center", "origin")


def add_component(model, path, at=(0.0, 0.0, 0.0), config="", *, anchor="center"):
    """Insert a part or assembly file at a position (SI). The file is opened silently if needed.
    anchor: what goes to `at` - 'center', the centre of the component's bounding box (what SOLIDWORKS
    does), or 'origin', the component's own origin (so model coordinates carry over; the first
    component, fixed by SOLIDWORKS, stays fixed)."""
    if anchor not in _ANCHORS:
        raise ValueError(f"anchor must be one of {_ANCHORS}")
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
            # closing activates another open document; component faces of an inactive assembly lose
            # their assembly context (IFace2.GetComponent is None) and cannot be mated
            sw.ActivateDoc3(model.doc.GetTitle(), False, 0, 0)
    if comp is None:
        raise FeatureError(f"adding {os.path.basename(path)} failed")
    if anchor == "origin":
        _place_origin(model, comp, at)
    return comp


def _place_origin(model, comp, at):
    """Move a newly inserted component (no mates yet) so its origin is at `at`, rotation kept."""
    from System import Array, Double
    from swpy import _host
    data = list(comp.Transform2.ArrayData)
    if max(abs(data[9 + i] - at[i]) for i in range(3)) <= 1e-12:
        return
    native, doc = _assembly(model), model.doc
    fixed = comp.IsFixed()
    if fixed:
        doc.ClearSelection2(True)
        comp.Select4(False, None, False)
        native.UnfixComponent()
        doc.ClearSelection2(True)
    data[9:12] = [float(v) for v in at]
    ok = comp.SetTransformAndSolve2(_host._sw.GetMathUtility().CreateTransform(Array[Double](data)))
    if fixed:
        comp.Select4(False, None, False)
        native.FixComponent()
        doc.ClearSelection2(True)
    got = list(comp.Transform2.ArrayData)[9:12]
    if not ok or max(abs(g - v) for g, v in zip(got, at)) > 1e-9 or comp.IsFixed() != fixed:
        raise FeatureError(f"placing the origin of {comp.Name2} at {tuple(at)} failed")


def _rotation(value):
    """9 numbers (Transform2 order: the component's X, Y and Z axes in assembly coordinates) from
    None, 9 numbers or 3 rows of 3."""
    if value is None:
        return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    flat = [float(v) for row in value for v in (row if hasattr(row, "__len__") else [row])]
    if len(flat) != 9:
        raise ValueError(f"rotation needs 9 numbers or 3 rows of 3, got {value!r}")
    rows = [flat[0:3], flat[3:6], flat[6:9]]
    for i in range(3):
        for j in range(3):
            dot = sum(a * b for a, b in zip(rows[i], rows[j]))
            if abs(dot - (i == j)) > 1e-6:
                raise ValueError(f"rotation is not orthonormal: {value!r}")
    det = (rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
           - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
           + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]))
    if det < 0:
        raise ValueError(f"rotation is a reflection: {value!r}")
    return flat


def _item(item):
    """(path, at, rotation, config) from a (path, at[, rotation]) tuple or a dict with those keys."""
    if isinstance(item, dict):
        unknown = set(item) - {"path", "at", "rotation", "config"}
        if unknown or "path" not in item:
            raise ValueError(f"component dict needs 'path' and takes 'at', 'rotation', 'config': {item!r}")
        return item["path"], item.get("at", (0.0, 0.0, 0.0)), item.get("rotation"), item.get("config") or ""
    if len(item) not in (2, 3):
        raise ValueError(f"expected (path, at) or (path, at, rotation), got {item!r}")
    return item[0], item[1], (item[2] if len(item) == 3 else None), ""


def add_components(model, items, *, fixed=False, anchor="origin"):
    """Insert many components in one native call (IAssemblyDoc.AddComponents3). items: (path, at),
    (path, at, rotation) or dicts {'path', 'at', 'rotation', 'config'}; `at` in SI, `rotation` 9
    numbers or 3 rows - the component's X, Y and Z axes in assembly coordinates (Transform2 order),
    `config` a configuration of the file. anchor: what goes to `at` - 'origin' (the component's
    origin, what AddComponents3 does) or 'center' (its bounding-box centre, like add_component).
    The files need not be open. Returns the components in the order given. Nothing is fixed (unlike
    add_component, where SOLIDWORKS fixes the first one) unless fixed=True fixes them all.
    Raises FileNotFoundError, or FeatureError if a component, its configuration or its placement is
    not as asked."""
    if anchor not in _ANCHORS:
        raise ValueError(f"anchor must be one of {_ANCHORS}")
    paths, transforms, wanted, configs = [], [], [], []
    for item in items:
        path, at, rotation, config = _item(item)
        path = os.path.abspath(path)
        if os.path.splitext(path)[1].lower() not in (".sldprt", ".sldasm"):
            raise ValueError(f"not a part or assembly: {path}")
        at = [float(v) for v in at]
        if len(at) != 3:
            raise ValueError(f"position needs 3 numbers, got {at!r}")
        values = _rotation(rotation) + at
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        paths.append(path)
        transforms.extend(values + [1.0, 0.0, 0.0, 0.0])
        wanted.append(values)
        configs.append(config)
    if not paths:
        return []
    from System import Array, Double, String
    native = _assembly(model)
    added = list(native.AddComponents3(Array[String](paths), Array[Double](transforms),
                                       Array[String]([""] * len(paths))) or [])
    if len(added) != len(paths):
        raise FeatureError(f"AddComponents3 inserted {len(added)} of {len(paths)} components")
    for comp, path, values in zip(added, paths, wanted):
        if os.path.normcase(comp.GetPathName()) != os.path.normcase(path):
            raise FeatureError(f"{comp.Name2} refers to {comp.GetPathName()}, not {path}")
        got = list(comp.Transform2.ArrayData)[:12]
        if max(abs(g - v) for g, v in zip(got, values)) > 1e-9:
            raise FeatureError(f"{comp.Name2} placed at {got}, not {values}")
    if any(configs):
        for comp, config in zip(added, configs):
            if config and comp.ReferencedConfiguration != config:
                source = comp.GetModelDoc2()
                if source is None or source.GetConfigurationByName(config) is None:
                    raise FeatureError(f"configuration {config!r} not found in {comp.GetPathName()}")
                comp.ReferencedConfiguration = config
        model.doc.EditRebuild3()
        wrong = [(c.Name2, c.ReferencedConfiguration) for c, cfg in zip(added, configs)
                 if cfg and c.ReferencedConfiguration != cfg]
        if wrong:
            raise FeatureError(f"configurations not taken: {wrong}")
    if anchor == "center":
        from System import Array as _A, Double as _D
        from swpy import _host
        math_utility = _host._sw.GetMathUtility()
        for comp, values in zip(added, wanted):
            box = list(comp.GetBox(False, False))
            shift = [values[9 + i] - (box[i] + box[i + 3]) / 2 for i in range(3)]
            data = list(comp.Transform2.ArrayData)
            data[9:12] = [data[9 + i] + shift[i] for i in range(3)]
            if not comp.SetTransformAndSolve2(math_utility.CreateTransform(_A[_D](data))):
                raise FeatureError(f"centring {comp.Name2} failed")
    if fixed:
        fix(model, added)
    return added


def _components(model, items):
    """IComponent2 objects from components, names, or a list of either."""
    if isinstance(items, str) or not hasattr(items, "__iter__"):
        items = [items]
    found = []
    for item in items:
        comp = component(model, item) if isinstance(item, str) else item
        if comp is None:
            raise FeatureError(f"no component {item!r}")
        found.append(comp)
    return found


def _config_properties(model, comp, *, solving=None, envelope=None):
    """IAssemblyDoc.CompConfigProperties6 on one component, every other setting kept."""
    doc = model.doc
    doc.ClearSelection2(True)
    if not comp.Select4(False, None, False):
        raise FeatureError(f"cannot select {comp.Name2}")
    try:
        ok = doc.CompConfigProperties6(
            int(comp.GetSuppression2()), int(comp.Solving if solving is None else solving),
            comp.Visible == _c.swComponentVisibilityState_e.swComponentVisible, True,
            comp.ReferencedConfiguration, bool(comp.ExcludeFromBOM),
            bool(comp.IsEnvelope() if envelope is None else envelope), 0)
    finally:
        doc.ClearSelection2(True)
    if not ok:
        raise FeatureError(f"CompConfigProperties6 refused {comp.Name2}")


def set_flexible(model, components, flexible=True):
    """Solve subassemblies (objects, names or a list) as flexible - their own mates move with the
    top assembly - or rigid again. SOLIDWORKS 2026 keeps a flexible state as a configuration of the
    subassembly ('Default-_flexible1'). Returns the components."""
    found = _components(model, components)
    want = (_c.swComponentSolvingOption_e.swComponentFlexibleSolving if flexible
            else _c.swComponentSolvingOption_e.swComponentRigidSolving)
    for comp in found:
        if not str(comp.GetPathName()).lower().endswith(".sldasm"):
            raise ValueError(f"{comp.Name2} is a part; only subassemblies can be flexible")
        if comp.Solving != want:
            _config_properties(model, comp, solving=want)
    model.doc.EditRebuild3()
    wrong = [c.Name2 for c in found if c.Solving != want]
    if wrong:
        raise FeatureError(f"making {wrong} {'flexible' if flexible else 'rigid'} failed")
    return found


SPEEDPAK_KINDS = {"geometry": 1, "graphics": 2}


def speedpaks(model):
    """SpeedPak configurations of an assembly: {name: parent configuration}."""
    doc = model.doc
    out = {}
    for name in doc.GetConfigurationNames() or []:
        cfg = doc.GetConfigurationByName(name)
        if cfg is not None and cfg.IsSpeedPak():
            parent = cfg.GetParent()
            out[name] = parent.Name if parent is not None else None
    return out


def add_speedpak(model, kind="geometry", threshold=0.5, *, activate=False):
    """Add a SpeedPak configuration under the active configuration of this assembly: kind
    'geometry' (faces and the bodies the threshold picks: 0 every body, 1 none) or 'graphics'
    (graphics only). The type values are 1 and 2 - 0 crashed SOLIDWORKS 2026. SOLIDWORKS activates
    the new configuration; it is switched back unless activate=True. Returns its name."""
    if kind not in SPEEDPAK_KINDS:
        raise ValueError(f"kind must be one of {sorted(SPEEDPAK_KINDS)}")
    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        raise ValueError(f"threshold must be a number in 0..1, got {threshold!r}") from None
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be in 0..1, got {threshold}")
    _assembly(model)
    doc = model.doc
    parent = doc.GetActiveConfiguration().Name
    if doc.GetConfigurationByName(parent).IsSpeedPak():
        raise ValueError(f"the active configuration {parent!r} is a SpeedPak; activate its parent")
    before = set(speedpaks(model))
    doc.ConfigurationManager.AddSpeedPak2(SPEEDPAK_KINDS[kind], threshold)   # returns None even on success
    doc.ForceRebuild3(False)
    new = [n for n, p in speedpaks(model).items() if n not in before and p == parent]
    if len(new) != 1:
        raise FeatureError(f"no SpeedPak configuration appeared under {parent!r} "
                           f"(SpeedPaks now: {speedpaks(model)})")
    if not activate and doc.GetActiveConfiguration().Name != parent:
        doc.ShowConfiguration2(parent)
        if doc.GetActiveConfiguration().Name != parent:
            raise FeatureError(f"cannot switch back to {parent!r}")
    return new[0]


def use_speedpak(model, components, used=True):
    """Make subassemblies (objects, names or a list) use the SpeedPak of the configuration they
    show (used=False: back to that configuration). Returns the components."""
    found = _components(model, components)
    for comp in found:
        sub = comp.GetModelDoc2()
        if sub is None or not str(comp.GetPathName()).lower().endswith(".sldasm"):
            raise ValueError(f"{comp.Name2} is not a resolved subassembly")
        current = comp.ReferencedConfiguration
        packs = speedpaks(type("Doc", (), {"doc": sub})())
        if used:
            if current in packs:
                continue
            target = next((n for n, p in packs.items() if p == current), None)
            if target is None:
                raise FeatureError(f"{comp.Name2}: configuration {current!r} has no SpeedPak "
                                   f"(add one in the subassembly with add_speedpak)")
        else:
            if current not in packs:
                continue
            target = packs[current]
        comp.ReferencedConfiguration = target
    model.doc.EditRebuild3()
    wrong = [c.Name2 for c in found if bool(c.IsSpeedPak) != bool(used)]
    if wrong:
        raise FeatureError(f"{'using' if used else 'leaving'} SpeedPak failed for {wrong}")
    return found


def envelopes(model):
    """Names of the envelope components (reference geometry, left out of BOMs and mass)."""
    return [c.Name2 for c in components(model, False) if c.IsEnvelope()]


def set_envelope(model, components, envelope=True):
    """Turn components (objects, names or a list) into envelopes, or back. Returns them."""
    found = _components(model, components)
    for comp in found:
        if bool(comp.IsEnvelope()) != bool(envelope):
            _config_properties(model, comp, envelope=envelope)
    model.doc.EditRebuild3()
    wrong = [c.Name2 for c in found if bool(c.IsEnvelope()) != bool(envelope)]
    if wrong:
        raise FeatureError(f"{'making' if envelope else 'unmaking'} envelopes of {wrong} failed")
    return found


def add_envelope(model, path, at=(0.0, 0.0, 0.0), config="", *, anchor="center"):
    """Insert a part or assembly as an envelope (InsertEnvelope). anchor as in add_component: the
    box centre ('center') or the component's origin ('origin') goes to `at` (m) - InsertEnvelope's
    own point lands elsewhere (asked (0.1, 0, 0), the origin went to (0.084, -0.031, -0.030)), so
    the component is moved there afterwards. Returns the component."""
    if anchor not in _ANCHORS:
        raise ValueError(f"anchor must be one of {_ANCHORS}")
    try:
        at = tuple(float(v) for v in at)
        if len(at) != 3:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"at must be (x, y, z) in m, got {at!r}") from None
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    comp = _assembly(model).InsertEnvelope(path, config, *at)
    if comp is None:
        raise FeatureError(f"inserting {os.path.basename(path)} as an envelope failed")
    if not comp.IsEnvelope():
        raise FeatureError(f"{comp.Name2} was inserted but is not an envelope")
    target = at
    if anchor == "center":
        origin = list(comp.Transform2.ArrayData)[9:12]
        centre = _centres([comp])[0]
        target = tuple(a + o - c for a, o, c in zip(at, origin, centre))
    _place_origin(model, comp, target)
    got = list(comp.Transform2.ArrayData)[9:12] if anchor == "origin" else _centres([comp])[0]
    if max(abs(g - a) for g, a in zip(got, at)) > 1e-7:
        raise FeatureError(f"the envelope {comp.Name2} sits at {got}, not {at}")
    return comp


# ---------------------------------------------------------------- mate references (SmartMates)

MATE_REFERENCE_KINDS = {"default": 0, "tangent": 1, "coincident": 2, "concentric": 3, "parallel": 4}
MATE_REFERENCE_ALIGN = {"any": 0, "aligned": 1, "anti_aligned": 2, "closest": 3}
_REFERENCE_KIND = {v: k for k, v in MATE_REFERENCE_KINDS.items()}
_REFERENCE_ALIGN = {v: k for k, v in MATE_REFERENCE_ALIGN.items()}


def _reference_slot(entity, kind, align, label):
    if kind not in MATE_REFERENCE_KINDS:
        raise ValueError(f"{label} kind must be one of {sorted(MATE_REFERENCE_KINDS)}")
    if align not in MATE_REFERENCE_ALIGN:
        raise ValueError(f"{label} align must be one of {sorted(MATE_REFERENCE_ALIGN)}")
    return entity, MATE_REFERENCE_KINDS[kind], MATE_REFERENCE_ALIGN[align]


def mate_references(model):
    """Mate references of a part or assembly document: [{'name', 'feature', 'references':
    [{'kind', 'align', 'entity'}]}] - primary first. They are 'PosGroupFolder' features."""
    from swpy._interop import sldworks
    out = []
    for f in model.doc.FeatureManager.GetFeatures(True) or []:
        if f.GetTypeName2() != "PosGroupFolder":
            continue
        ref = sldworks.IMateReference(f.GetSpecificFeature2())
        out.append({"name": ref.Name, "feature": f.Name, "references": [
            {"kind": _REFERENCE_KIND.get(ref.get_ReferenceType(i), ref.get_ReferenceType(i)),
             "align": _REFERENCE_ALIGN.get(ref.get_ReferenceAlignment(i), ref.get_ReferenceAlignment(i)),
             "entity": ref.get_ReferenceEntity(i)} for i in range(ref.ReferenceEntityCount)]})
    return out


def add_mate_reference(model, name, primary, kind="default", align="any", *, secondary=None,
                       secondary_kind="default", secondary_align="any", tertiary=None,
                       tertiary_kind="default", tertiary_align="any"):
    """Add a mate reference (what SmartMates match by name when a component is dropped in): up to
    three entities (faces, edges, planes, axes, vertices) of this document, each with a mate kind
    ('default', 'concentric', 'coincident', 'tangent', 'parallel') and an alignment ('any',
    'aligned', 'anti_aligned', 'closest'). Returns mate_references()' entry for it."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("a mate reference needs a name")
    slots = [_reference_slot(primary, kind, align, "primary")]
    if tertiary is not None and secondary is None:
        raise ValueError("give secondary= before tertiary=")
    if secondary is not None:
        slots.append(_reference_slot(secondary, secondary_kind, secondary_align, "secondary"))
    if tertiary is not None:
        slots.append(_reference_slot(tertiary, tertiary_kind, tertiary_align, "tertiary"))
    if primary is None:
        raise ValueError("primary entity is required")
    if name in [r["name"] for r in mate_references(model)]:
        raise ValueError(f"a mate reference {name!r} exists")
    while len(slots) < 3:
        slots.append((None, 0, 0))
    (e1, k1, a1), (e2, k2, a2), (e3, k3, a3) = slots
    feature = model.doc.FeatureManager.InsertMateReference2(name, e1, k1, a1, False, e2, k2, a2, False,
                                                            e3, k3, a3)
    if feature is None:
        raise FeatureError(f"InsertMateReference2 refused mate reference {name!r}")
    found = next((r for r in mate_references(model) if r["feature"] == feature.Name), None)
    count = sum(1 for e, _, _ in slots if e is not None)
    if found is None or found["name"] != name or len(found["references"]) != count:
        raise FeatureError(f"mate reference {name!r} reads back as {found}")
    wanted = [(_REFERENCE_KIND[k], _REFERENCE_ALIGN[a]) for e, k, a in slots if e is not None]
    got = [(r["kind"], r["align"]) for r in found["references"]]
    if got != wanted:
        raise FeatureError(f"mate reference {name!r} reads back {got}, not {wanted}")
    return found


def _smart_kind(kind, a, b):
    if kind != "default":
        return kind
    from swpy._interop import sldworks
    faces = []
    for entity in (a, b):
        try:
            surface = sldworks.IFace2(entity).GetSurface()
        except Exception:
            surface = None
        faces.append(surface)
    if all(s is not None and (s.IsCylinder() or s.IsCone()) for s in faces):
        return "concentric"
    return "coincident"


def smart_mate(model, component, others=None):
    """SmartMates by mate reference: each mate reference of `component` is matched by name with
    the same-named reference of another component (all others, or the `others` given), and its
    primary / secondary / tertiary entities are mated pairwise - the reference's kind, or for
    'default' concentric between round faces and coincident otherwise; 'aligned' / 'anti_aligned'
    carry over. (SOLIDWORKS only does this when a component is dragged in; AddComponent does not.)
    Returns [(reference name, mate kind, mate feature name)]."""
    comp = _components(model, component)[0]
    pool = _components(model, others) if others is not None else \
        [c for c in components(model, True) if c.Name2 != comp.Name2]
    own = mate_references(_ComponentDoc(comp))
    if not own:
        raise ValueError(f"{comp.Name2} has no mate references")
    done = []
    for ref in own:
        partner = next(((c, r) for c in pool for r in mate_references(_ComponentDoc(c))
                        if r["name"] == ref["name"]), None)
        if partner is None:
            continue
        other, theirs = partner
        for mine, their in zip(ref["references"], theirs["references"]):
            a = comp.GetCorrespondingEntity(mine["entity"])
            b = other.GetCorrespondingEntity(their["entity"])
            if a is None or b is None:
                raise FeatureError(f"mate reference {ref['name']!r} has no entity in the assembly")
            kind = _smart_kind(mine["kind"] if mine["kind"] != "default" else their["kind"], a, b)
            align = next((x["align"] for x in (mine, their) if x["align"] in ("aligned", "anti_aligned")),
                         "closest")
            made = mate(model, a, b, kind, align)
            done.append((ref["name"], kind, made.Name if hasattr(made, "Name") else
                         getattr(made, "Name2", None)))
    if not done:
        raise FeatureError(f"no other component has a mate reference named like "
                           f"{[r['name'] for r in own]}")
    return done


class _ComponentDoc:
    """Just enough of a Model for mate_references on a component's document."""

    def __init__(self, comp):
        self.doc = comp.GetModelDoc2()
        if self.doc is None:
            raise FeatureError(f"{comp.Name2} is suppressed or lightweight; resolve it first")


def remove_components(model, components):
    """Delete components (objects, names or a list) and the mates that use them. Returns the names
    removed."""
    found = _components(model, components)
    names = [c.Name2 for c in found]
    doc = model.doc
    doc.ClearSelection2(True)
    for comp in found:
        if not comp.Select4(True, None, False):
            doc.ClearSelection2(True)
            raise FeatureError(f"cannot select {comp.Name2}")
    ok = doc.Extension.DeleteSelection2(0)
    doc.ClearSelection2(True)
    left = {c.Name2 for c in _assembly(model).GetComponents(False) or []}
    if not ok or left & set(names):
        raise FeatureError(f"deleting {sorted(left & set(names)) or names} failed")
    return names


def replace_component(model, component, path, *, all_instances=False, config="", reattach_mates=True):
    """Replace a component (object or name) by another file at the same place; all_instances=True
    replaces every instance of the same file. config: a configuration of the new file ('' picks
    the one of the same name, else the default). Mates are reattached unless reattach_mates=False.
    Returns the new components, in assembly order."""
    path = os.path.abspath(path)
    if os.path.splitext(path)[1].lower() not in (".sldprt", ".sldasm"):
        raise ValueError(f"not a part or assembly: {path}")
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    (old,) = _components(model, component)
    old_path = os.path.normcase(old.GetPathName())
    targets = [c for c in components(model, False)
               if (all_instances and os.path.normcase(c.GetPathName()) == old_path) or c.Name2 == old.Name2]
    places = [tuple(round(v, 9) for v in list(c.Transform2.ArrayData)[:12]) for c in targets]
    doc = model.doc
    doc.ClearSelection2(True)
    if not old.Select4(False, None, False):
        raise FeatureError(f"cannot select {old.Name2}")
    choice = (_c.swReplaceComponentsConfiguration_e.swReplaceComponentsConfiguration_ManuallySelect if config
              else _c.swReplaceComponentsConfiguration_e.swReplaceComponentsConfiguration_MatchName)
    ok = _assembly(model).ReplaceComponents2(path, config, bool(all_instances), choice, bool(reattach_mates))
    doc.ClearSelection2(True)
    if not ok:
        raise FeatureError(f"replacing {old.Name2} by {os.path.basename(path)} failed")
    new = [c for c in components(model, False) if os.path.normcase(c.GetPathName()) == os.path.normcase(path)
           and tuple(round(v, 9) for v in list(c.Transform2.ArrayData)[:12]) in places]
    stale = [c.Name2 for c in components(model, False) if os.path.normcase(c.GetPathName()) == old_path
             and tuple(round(v, 9) for v in list(c.Transform2.ArrayData)[:12]) in places]
    if len(new) < len(targets) or stale:
        raise FeatureError(f"{old.Name2}: {len(new)} of {len(targets)} instances replaced")
    if config and any(c.ReferencedConfiguration != config for c in new):
        raise FeatureError(f"configuration {config!r} not taken")
    return new


EXPLODE_AXES = {"x": 0, "y": 1, "z": 2}
# AddExplodeStep2's rotation axis index is ordered differently (seen live: 0 turned about z,
# 1 about x, 2 about y; positive angles right-handed)
_ROTATION_AXES = {"x": 1, "y": 2, "z": 0}


def _axis(text, label):
    """'x', '-y' ... -> (index, reversed)."""
    if not isinstance(text, str) or text.lstrip("+-").lower() not in EXPLODE_AXES or len(text.lstrip("+-")) != 1:
        raise ValueError(f"{label} must be 'x', 'y', 'z' or with '-' ('-z'), got {text!r}")
    return EXPLODE_AXES[text.lstrip("+-").lower()], text.startswith("-")


def _explode_config(model):
    _assembly(model)
    return model.doc.GetActiveConfiguration()


def exploded_views(model):
    """Names of the exploded views of the active configuration."""
    cfg = _explode_config(model)
    return list(model.doc.GetExplodedViewNames2(cfg.Name) or [])


def add_exploded_view(model):
    """Create an exploded view in the active configuration and return its name. SOLIDWORKS starts
    it with an empty step (distance 0, every component), which is removed."""
    before = set(exploded_views(model))
    if not model.doc.CreateExplodedView():
        raise FeatureError("creating an exploded view failed")
    new = [n for n in exploded_views(model) if n not in before]
    if len(new) != 1:
        raise FeatureError(f"no new exploded view (views: {exploded_views(model)})")
    cfg = _explode_config(model)
    for step in [cfg.GetExplodeStep(i) for i in range(cfg.GetNumberOfExplodeSteps())]:
        if step is not None and abs(step.ExplodeDistance) < 1e-12 and abs(step.RotationAngle) < 1e-12:
            cfg.DeleteExplodeStep(step.Name)
    return new[0]


def show_exploded(model, shown=True, name=None):
    """Show (or collapse) an exploded view, default the active configuration's first."""
    views = exploded_views(model)
    if not views:
        raise FeatureError("the active configuration has no exploded view")
    name = name or views[0]
    if name not in views:
        raise ValueError(f"no exploded view {name!r}; views: {views}")
    model.doc.ShowExploded2(bool(shown), name)
    if bool(model.doc.IsExploded()) != bool(shown):
        raise FeatureError(f"{'showing' if shown else 'collapsing'} {name!r} failed")


def _step_info(step):
    index = step.GetExplodeDirection(0)
    index = index[-1] if isinstance(index, tuple) else None
    rot = step.GetRotationAxis(0)
    rot = rot[-1] if isinstance(rot, tuple) else None
    rot = {v: k for k, v in _ROTATION_AXES.items()}.get(rot, rot)
    return {"name": step.Name, "components": [c.Name2 for c in (step.GetComponents() or [])],
            "distance": step.ExplodeDistance, "direction": index, "reverse": bool(step.ReverseTranslationDirection),
            "angle": math.degrees(step.RotationAngle), "axis": rot,
            "type": {0: "translate", 1: "radial", 2: "subassembly"}.get(step.ExplodeStepType, step.ExplodeStepType)}


def explode_steps(model):
    """Steps of the active configuration's exploded view: [{'name', 'components', 'distance' (m),
    'direction' (0 x, 1 y, 2 z), 'reverse', 'angle' (deg), 'axis' ('x', 'y', 'z'), 'type'}]."""
    cfg = _explode_config(model)
    return [_step_info(cfg.GetExplodeStep(i)) for i in range(cfg.GetNumberOfExplodeSteps())]


def delete_explode_step(model, name):
    names = [s["name"] for s in explode_steps(model)]
    if name not in names:
        raise ValueError(f"no explode step {name!r}; steps: {names}")
    if not _explode_config(model).DeleteExplodeStep(name):
        raise FeatureError(f"deleting explode step {name!r} failed")


def _centres(found):
    out = []
    for comp in found:
        b = list(comp.GetBox(False, False))
        out.append([(b[i] + b[i + 3]) / 2 for i in range(3)])
    return out


def explode_step(model, components, distance=0.0, direction="y", *, angle=0.0, axis="z",
                 about_origin=False):
    """Add an explode step moving components (objects, names or a list) `distance` m along an
    assembly axis ('x', 'y', 'z', '-x' ...), and/or turning them `angle` degrees about `axis`
    (about each component's origin with about_origin=True, else about the group's centre).
    Creates an exploded view first when the configuration has none. The view is left shown
    exploded. Returns the step as explode_steps() describes it; a translation is checked by
    measuring the components' box centres before and after."""
    index, reverse = _axis(direction, "direction")
    rot_name = axis.lstrip("+-").lower() if isinstance(axis, str) else axis
    _, rot_reverse = _axis(axis, "axis")
    rot_index = _ROTATION_AXES[rot_name]
    distance, angle = float(distance), float(angle)
    if distance < 0:
        raise ValueError("distance must be >= 0 (reverse with direction='-y')")
    if distance == 0 and angle == 0:
        raise ValueError("an explode step needs a distance or an angle")
    found = _components(model, components)
    if not exploded_views(model):
        add_exploded_view(model)
    show_exploded(model, True)
    before = _centres(found)
    turns = [list(c.Transform2.ArrayData)[:9] for c in found]
    doc = model.doc
    cfg = _explode_config(model)
    count = cfg.GetNumberOfExplodeSteps()
    doc.ClearSelection2(True)
    data = doc.SelectionManager.CreateSelectData()
    data.Mark = 1                                    # mark 0 gave NoComponents
    for i, comp in enumerate(found):
        if not comp.Select4(i > 0, data, False):
            doc.ClearSelection2(True)
            raise FeatureError(f"cannot select {comp.Name2}")
    try:
        got = cfg.AddExplodeStep2(distance, index, reverse, math.radians(angle), rot_index, rot_reverse,
                                  bool(about_origin), False, 0)
    finally:
        doc.ClearSelection2(True)
    step, code = got if isinstance(got, tuple) else (got, 0)
    if step is None or code or cfg.GetNumberOfExplodeSteps() != count + 1:
        raise FeatureError(f"explode step failed ({_c.swCreateExplodeStepError_e.name(code) or code})")
    info = _step_info(step)
    if (abs(info["distance"] - distance) > 1e-9 or abs(info["angle"] - angle) > 1e-6
            or sorted(info["components"]) != sorted(c.Name2 for c in found)):
        raise FeatureError(f"explode step stored {info}")
    doc.EditRebuild3()
    if angle == 0:
        shift = [0.0, 0.0, 0.0]
        shift[index] = -distance if reverse else distance
        moved = [[a - b for a, b in zip(after, start)] for after, start in zip(_centres(found), before)]
        wrong = [m for m in moved if max(abs(a - s) for a, s in zip(m, shift)) > 1e-7]
        if wrong:
            raise FeatureError(f"components moved {wrong}, not {shift}")
    else:      # each component axis (a Transform2 row) turned by the step's rotation
        a = math.radians(-angle if rot_reverse else angle)
        c, s = math.cos(a), math.sin(a)
        i, j = [(1, 2), (2, 0), (0, 1)][EXPLODE_AXES[rot_name]]
        for comp, old in zip(found, turns):
            new = list(comp.Transform2.ArrayData)[:9]
            for row in range(3):
                v = old[3 * row:3 * row + 3]
                want = list(v)
                want[i], want[j] = c * v[i] - s * v[j], s * v[i] + c * v[j]
                if max(abs(x - y) for x, y in zip(new[3 * row:3 * row + 3], want)) > 1e-7:
                    raise FeatureError(f"{comp.Name2} turned to {new}, not {angle} deg about {rot_name}")
    return info


def rename_component_file(model, component, name, *, save=True):
    """Rename the file of a component (object or name) in its own folder, e.g. 'bracket_v2' (an
    extension is kept), and update this assembly's reference. The rename happens when the assembly
    is saved: save=True saves it with its references. Other assemblies and drawings that use the
    old file are not updated. Returns the component."""
    if not isinstance(name, str) or not name.strip() or any(ch in name for ch in '\\/:*?"<>|'):
        raise ValueError(f"name must be a file name without folder, got {name!r}")
    comp = _components(model, component)
    if len(comp) != 1:
        raise ValueError("rename_component_file takes one component")
    comp = comp[0]
    old = comp.GetPathName()
    ext = os.path.splitext(old)[1]
    stem = name[:-len(ext)] if name.lower().endswith(ext.lower()) else name
    new = os.path.join(os.path.dirname(old), stem + ext)
    if os.path.exists(new):
        raise FileExistsError(new)
    doc = model.doc
    doc.ClearSelection2(True)
    if not comp.Select4(False, None, False):
        raise FeatureError(f"cannot select {comp.Name2}")
    try:
        code = doc.Extension.RenameDocument(stem)
    finally:
        doc.ClearSelection2(True)
    if code:
        raise FeatureError(f"renaming {os.path.basename(old)} failed: {_c.swRenameDocumentError_e.name(code)}")
    if os.path.normcase(comp.GetPathName()) != os.path.normcase(new):
        raise FeatureError(f"{comp.Name2} still refers to {comp.GetPathName()}")
    if save:
        from swpy import drawing
        drawing.save(model, references=True)
        if not os.path.isfile(new):
            raise FeatureError(f"{new} was not written")
    return comp


def hide(model, components, hidden=True, *, display_state=None):
    """Hide components (objects, names or a list); hidden=False shows them. display_state: None (the
    active one), a name, a list of names, or 'all'. SetVisibility given display-state names changes
    the active state instead, so each state is activated in turn and the active one restored.
    Returns the components."""
    from swpy import documents
    found = _components(model, components)
    states = documents._each_state(model, display_state)
    state = (_c.swComponentVisibilityState_e.swComponentHidden if hidden
             else _c.swComponentVisibilityState_e.swComponentVisible)
    this = _c.swDisplayStateOpts_e.swThisDisplayState
    with documents._visiting(model) as visit:
        for name in states:
            visit(name)
            for comp in found:
                comp.SetVisibility(state, this, None)
            wrong = [c.Name2 for c in found if bool(c.IsHidden(False)) != bool(hidden)]
            if wrong:
                raise FeatureError(f"{'hiding' if hidden else 'showing'} {wrong} in {name!r} failed")
    return found


def fix(model, components, fixed=True):
    """Fix components in place (fixed=False floats them). components: IComponent2, names, or a list
    of either; already fixed or floating ones are left as they are. Returns the components."""
    found = _components(model, components)
    change = [c for c in found if bool(c.IsFixed()) != bool(fixed)]
    if change:
        doc = model.doc
        doc.ClearSelection2(True)
        for comp in change:
            if not comp.Select4(True, None, False):
                doc.ClearSelection2(True)
                raise FeatureError(f"cannot select {comp.Name2}")
        native = _assembly(model)
        native.FixComponent() if fixed else native.UnfixComponent()
        doc.ClearSelection2(True)
        wrong = [c.Name2 for c in change if bool(c.IsFixed()) != bool(fixed)]
        if wrong:
            raise FeatureError(f"{'fixing' if fixed else 'floating'} {wrong} failed")
    return found


def bom(model, top_level=True, *, include_excluded=False, parts_only=False):
    """Computed BOM, excluding suppressed and normally BOM-excluded occurrences.

    top_level=False counts every nested occurrence (a part in two copies of a subassembly counts
    twice); parts_only=True then leaves out the subassemblies themselves: a flat parts list.
    A virtual component's path is its temporary file (name 'Part1^asm')."""
    counts = Counter()
    for comp in components(model, top_level):
        if comp.IsSuppressed() or (not include_excluded and comp.ExcludeFromBOM):
            continue
        if parts_only and comp.GetPathName().lower().endswith(".sldasm"):
            continue
        counts[(comp.GetPathName(), comp.ReferencedConfiguration)] += 1
    return [{"path": p, "name": os.path.splitext(os.path.basename(p))[0], "config": cfg, "quantity": n}
            for (p, cfg), n in sorted(counts.items())]


_STATES = {"suppressed": 0, "lightweight": 1, "resolved": 2}
_STATE_NAMES = {0: "suppressed", 1: "lightweight", 2: "resolved", 3: "resolved", 4: "lightweight"}


def component_tree(model):
    """Every component, nested ones included, in tree order: a list of dicts with name
    ('sub-1/bolt-2'), parent name (None at the top), depth (0 at the top), path, config,
    state ('resolved', 'lightweight' or 'suppressed'), virtual and fixed."""
    rows = []

    def walk(comp, parent, depth):
        rows.append({"name": comp.Name2, "parent": parent, "depth": depth, "path": comp.GetPathName(),
                     "config": comp.ReferencedConfiguration,
                     "state": _STATE_NAMES.get(comp.GetSuppression2(), "unknown"),
                     "virtual": bool(comp.IsVirtual), "fixed": bool(comp.IsFixed())})
        for child in comp.GetChildren() or []:
            walk(child, comp.Name2, depth + 1)

    for comp in components(model, True):
        walk(comp, None, 0)
    return rows


def set_component_state(model, component, state):
    """Suppress, lightweight or resolve a component ('suppressed', 'lightweight', 'resolved').

    Lightweight applies to the referenced document, so every occurrence of the same file goes
    lightweight with it, and it does not take while that document is open in a window of its own
    (the state stays resolved: FeatureError). Mass properties work on lightweight components."""
    if state not in _STATES:
        raise ValueError(f"state must be one of {sorted(_STATES)}")
    _assembly(model)
    if isinstance(component, str):
        name = component
        component = _assembly(model).GetComponentByName(name)
        if component is None:
            raise ValueError(f"no component {name!r}")
    status = component.SetSuppression2(_STATES[state])
    if status != _c.swSuppressionError_e.swSuppressionChangeOk:
        raise FeatureError(f"{component.Name2}: state change to {state} refused (native status {status})")
    got = _STATE_NAMES.get(component.GetSuppression2())
    if got != state:
        raise FeatureError(f"{component.Name2} stayed {got}" + (
            " (lightweight does not take while its document is open in its own window)" if state == "lightweight" else ""))
    return component


def make_virtual(model, component):
    """Make a component virtual (saved inside the assembly as 'Copy of name^assembly'); returns the
    new virtual component, which replaces the old one."""
    asm = _assembly(model)
    if component.IsVirtual:
        raise ValueError(f"{component.Name2} is already virtual")
    before = {c.Name2 for c in components(model, True)}
    if not component.MakeVirtual2(True):
        raise FeatureError(f"{component.Name2}: make virtual refused")
    new = [c for c in components(model, True) if c.Name2 not in before and c.IsVirtual]
    if len(new) != 1:
        raise FeatureError("make virtual: the virtual component was not found")
    return new[0]


def add_virtual_part(model):
    """Insert a new, empty virtual part at the assembly origin; returns its component.
    Build it inside `with edit_virtual_part(model, component) as part:` (part space = assembly space)."""
    asm = _assembly(model)
    result = asm.InsertNewVirtualPart(None)
    status, comp = result if isinstance(result, tuple) else (result, None)
    if status != _c.swInsertNewPartErrorCode_e.swInsertNewPartError_NoError or comp is None:
        raise FeatureError(f"new virtual part refused (native status {status})")
    return comp


class edit_virtual_part:
    """Context manager: open a virtual component's part in its own window and yield it as a Model;
    on exit the window closes, the assembly is active again and rebuilt (the part lives inside
    the assembly: saving the assembly saves it). A virtual part cannot be built in place: its
    document is not active, so a sketch cannot start (B54)."""

    def __init__(self, model, component):
        _assembly(model)
        if not component.IsVirtual:
            raise ValueError(f"{component.Name2} is not virtual")
        self.model, self.component = model, component

    def __enter__(self):
        from swpy import _host
        from swpy.model import Model
        sw, doc = _host._sw, self.model.doc
        title = self.component.GetModelDoc2().GetTitle()
        doc.ClearSelection2(True)
        if not self.component.Select4(False, None, False):
            raise FeatureError(f"cannot select {self.component.Name2}")
        doc.OpenCompFile()
        doc.ClearSelection2(True)
        active = sw.ActiveDoc
        if active is None or active.GetTitle() != title:
            sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
            raise FeatureError(f"{self.component.Name2}: its part did not open")
        self._title = title
        return Model(active)

    def __exit__(self, *exc):
        from swpy import _host
        sw, doc = _host._sw, self.model.doc
        sw.CloseDoc(self._title)
        sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
        doc.EditRebuild3()
        return False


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


def collides(model, moves, *, contact=False):
    """Would the assembly collide with components moved to new places? `moves` maps components
    (IComponent2 or names) to a position (x, y, z) in m - the component keeps its rotation - or a
    16-number transform (rotation 3 x 3, translation, scale, 0, 0, 0, as IMathTransform.ArrayData).
    The components do not move: SOLIDWORKS' collision detection checks the placed copies against
    each other and against the rest. contact=True counts touching faces as a collision."""
    def query(cdm):
        found = cdm.IsCollisionPresent(bool(contact))
        if found < 0:
            raise FeatureError("collision detection needs two groups")
        return found == 1
    return _collision_query(model, moves, query)


def collisions(model, moves):
    """Which components would collide (overlap) with components moved to new places, `moves` as
    for `collides`: [{'components': (name, name), 'penetrating': True}, ...]. Touching faces are
    not reported (ICollisionDetectionManager.GetCollisions with contact counted read no collision
    even for an overlap; use collides(contact=True) for touching)."""
    def query(cdm):
        count, found = cdm.GetCollisions(False, None)
        if count < 0:
            raise FeatureError("collision detection needs two groups")
        return [{"components": tuple(x.Name2 for x in (c.GetComponents() or [])),
                 "penetrating": bool(c.IsPenetrating())} for c in list(found or [])[:count]]
    return _collision_query(model, moves, query)


def _collision_query(model, moves, query):
    """Place `moves` in fresh collision groups, run `query(manager)` once and remove the groups.
    A placement answers one query: the first GetCollisions / IsCollisionPresent takes the result,
    later ones read no collision (or a stale one), so every query gets its own groups."""
    if not moves:
        raise ValueError("give at least one component to move")
    placed = []
    for comp, where in dict(moves).items():
        where = [float(x) for x in where]
        if len(where) not in (3, 16) or not all(math.isfinite(x) for x in where):
            raise ValueError("a move is a position (x, y, z) or 16 transform numbers")
        placed.append((comp, where))
    from swpy.com import dispatch_array
    from swpy import documents
    asm = _assembly(model)
    comps = list(asm.GetComponents(False) or [])
    by_name = {c.Name2: c for c in comps}
    resolved = []
    for comp, where in placed:
        c = by_name.get(comp) if isinstance(comp, str) else comp
        if c is None:
            raise ValueError(f"no component {comp!r} in the assembly")
        if len(where) == 3:
            data = list(c.Transform2.ArrayData)
            data[9:12] = where
            where = data
        resolved.append((c, where))
    moved = {c.Name2 for c, _ in resolved}
    rest = [c for c in comps if c.Name2 not in moved and not c.IsSuppressed()]
    sw = documents._sw()
    mu = sw.GetMathUtility()
    cdm = sw.GetCollisionDetectionManager()
    if cdm.SetAssembly(model.doc) != 0:
        raise FeatureError("collision detection is busy with another assembly")
    groups = []
    try:
        for c, where in resolved:
            g = cdm.CreateGroup()
            groups.append(g)
            if g.SetComponents(dispatch_array([c])) != 0:
                raise FeatureError(f"cannot put {c.Name2} in a collision group")
            # IMathTransform objects must go as a VT_DISPATCH array; a VARIANT array reads as a
            # size mismatch.
            if g.ApplyTransforms(dispatch_array([mu.CreateTransform(where)])) != 0:
                raise FeatureError(f"cannot place {c.Name2} for collision detection")
        if rest:
            g = cdm.CreateGroup()
            groups.append(g)
            if g.SetComponents(dispatch_array(rest)) != 0:
                raise FeatureError("cannot group the other components")
        if len(groups) < 2:
            raise ValueError("collision detection needs two groups: move a component of an assembly "
                             "with other components, or move two")
        return query(cdm)
    finally:
        while cdm.GetGroupCount() > 0:      # RemoveGroup takes the group's index
            if not cdm.RemoveGroup(0):
                break
        cdm.SetAssembly(None)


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


def _component_part(component):
    if component is None or "IComponent2" not in getattr(component, "interfaces", ()):
        raise ValueError("give a component")
    part = component.GetModelDoc2()
    if part is None:
        raise FeatureError(f"component {component.Name2} has no loaded model (suppressed or lightweight: "
                           "resolve it first)")
    return part


def component_feature(component, name):
    """The specific object (IRefPlane, IRefAxis, ISketch, ...) of the feature `name` of a component,
    taken from the component's own part document. Its readings are in part space: map them into
    the assembly with component_point / component_direction (or use component_plane /
    component_axis).

    Use this instead of GetSpecificFeature2() on a feature reached through the component
    (component.FirstFeature() / FeatureByName): that object reads the same part-space values (one
    object is shared by every instance and by both sides; verified with translated and rotated
    instances), but one taken from the assembly side leaves SOLIDWORKS to crash when the part is
    closed after the assembly (R4: 5 of 10 runs; taken from the part side 0 of 5, nothing taken 0 of
    3; a garbage collection before closing did not help)."""
    if not isinstance(name, str) or not name:
        raise ValueError("give the feature's name")
    part = _component_part(component)
    feature = part.FeatureByName(name)
    if feature is None:
        raise FeatureError(f"{component.Name2} has no feature {name!r}")
    return feature.GetSpecificFeature2()


def _transform(component):
    t = list(component.Transform2.ArrayData)
    return [t[0:3], t[3:6], t[6:9]], t[9:12], t[12]


def component_point(component, point):
    """A part-space point of the component in assembly space (m): p R s + T, SOLIDWORKS' row-vector
    convention for component.Transform2."""
    r, t, s = _transform(component)
    p = [float(v) for v in point]
    return tuple(s * sum(p[k] * r[k][j] for k in range(3)) + t[j] for j in range(3))


def component_direction(component, direction):
    """A part-space direction of the component in assembly space (rotated, not moved or scaled)."""
    r, _, _ = _transform(component)
    d = [float(v) for v in direction]
    return tuple(sum(d[k] * r[k][j] for k in range(3)) for j in range(3))


def component_plane(component, name):
    """Reference plane `name` of a component in assembly space: {"origin", "normal"} (Vec)."""
    plane = component_feature(component, name)
    if "IRefPlane" not in getattr(plane, "interfaces", ()):
        raise ValueError(f"{name!r} is not a reference plane")
    t = list(plane.Transform.ArrayData)
    normal = [t[6], t[7], t[8]]                      # image of +z under the plane's own transform
    from swpy.model import Vec
    return {"origin": Vec(component_point(component, t[9:12])),
            "normal": Vec(component_direction(component, normal))}


def component_axis(component, name):
    """Reference axis `name` of a component in assembly space: {"origin", "direction"} (Vec; origin
    is the axis' start point, direction a unit vector)."""
    axis = component_feature(component, name)
    if "IRefAxis" not in getattr(axis, "interfaces", ()):
        raise ValueError(f"{name!r} is not a reference axis")
    q = list(axis.GetRefAxisParams())
    d = [q[3] - q[0], q[4] - q[1], q[5] - q[2]]
    n = math.sqrt(sum(x * x for x in d))
    from swpy.model import Vec
    return {"origin": Vec(component_point(component, q[:3])),
            "direction": Vec(component_direction(component, [x / n for x in d]))}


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
         limits=None, positioning_only=False, lock_rotation=False, ratio=None, pitch=None, plane=None,
         position="center"):
    """Mate two entities (faces, edges, planes ...): coincident, concentric, parallel, perpendicular,
    tangent, distance (distance=...), angle (angle=...), gear (ratio=(teeth_a, teeth_b) on cylindrical
    faces or circular edges of the two gears: b turns teeth_a/teeth_b times as far as a, in the
    opposite sense about the selected axes, flip=True for the same sense; a component mounted the
    other way round has its axis reversed). Gear rotations count relative to the line joining the two
    axes, so a planet whose axis is carried round by a carrier meshes correctly.
    screw (pitch=travel per revolution, m): a and b cylindrical faces or axes, made concentric; one
    turn moves them `pitch` apart along the axis, flip=True for the other direction.
    rack_pinion (pitch=rack travel per pinion revolution, pi x pitch diameter): a the rack (a linear
    edge along its travel), b the pinion (cylindrical face or circular edge); flip reverses the travel.
    limits=(lower, upper) on a distance or angle mate and lock_rotation on a concentric mate are held
    by the mate solver: a driving mate that asks for more fails (see drive).
    Advanced mates (see _advanced_mate for the native details):
    width: a = the two tab faces of the moving part, b = the two width (groove) faces; slot: a = a face
    of the slot, b = the pin's cylindrical face or axis. For both, position = 'center', 'free',
    ('distance', m) or ('percent', fraction 0..1) along the width / slot.
    symmetric: a and b mirror each other about plane=. hinge: a = (cylinder, face) and b = (cylinder,
    face), concentric and coincident in one mate. linear_coupler: a and b linear edges (or axes):
    b moves ratio=(a_travel, b_travel) as far as a (no flip: the native Reverse changes nothing). universal_joint: a and b
    the two shafts' cylindrical faces or axes. profile_center: a and b planar faces (or circular /
    rectangular edges) centred on each other, distance= apart (flip=True: overlapping), lock_rotation. lock: a and b
    components, fixed to each other. cam: a is a face of a multi-face tangent cam contour,
    b is a planar follower face or vertex; full periodic cylinder cams must
    be split first (native crash). Path mate data is unavailable."""
    if kind in ADVANCED_MATES:
        return _advanced_mate(model, a, b, kind, flip=flip, distance=distance, ratio=ratio, plane=plane,
                              position=position, lock_rotation=lock_rotation, align=align,
                              rest=dict(angle=angle, limits=limits, positioning_only=positioning_only,
                                        pitch=pitch))
    if plane is not None or position != "center":
        raise ValueError("plane and position are for symmetric, width and slot mates")
    if kind in DATA_MATES:
        if pitch is None or not isinstance(pitch, (int, float)) or not math.isfinite(pitch) or pitch <= 0:
            raise ValueError(f"{kind} mate needs pitch > 0 (travel per revolution, m)")
        if limits is not None or positioning_only or lock_rotation or ratio is not None:
            raise ValueError(f"{kind} mate takes only pitch and flip")
        return _data_mate(model, _assembly(model), a, b, kind, flip, float(pitch))
    if pitch is not None:
        raise ValueError(f"pitch is for {' and '.join(DATA_MATES)} mates only")
    if kind not in MATES:
        raise ValueError(f"unknown mate {kind!r}; one of {', '.join(list(MATES) + list(DATA_MATES) + list(ADVANCED_MATES))}")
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
    asm = _assembly(model)
    try:
        if _select(model.doc, [a, b]) != 2:
            raise FeatureError("mate: could not select both entities")
        result = asm.AddMate5(MATES[kind], ALIGN[align], flip, distance, dhi, dlo, float(num), float(den),
                              angle, ahi, alo, positioning_only, lock_rotation, 0, 0)
        mate_feature, error = result if isinstance(result, tuple) else (result, 1)
    finally:
        model.doc.ClearSelection2(True)
    if error != _c.swAddMateError_e.swAddMateError_NoError or (mate_feature is None and not positioning_only):
        if mate_feature is not None:          # an over-defining mate is added anyway, in error
            _delete(model, mate_feature)
        raise FeatureError(f"{kind} mate failed: {_MATE_ERRORS.get(error, error)}")
    model.doc.EditRebuild3()
    return mate_feature


def _data_mate(model, asm, a, b, kind, flip, pitch):
    """Screw / rack-pinion mate through CreateMateData. The screw's RevolutionVal stays at SOLIDWORKS'
    default of 1 mm (ModifyDefinition resets it to that too), so the value goes on the mate's dimension
    D1 afterwards; the rack-pinion's D1 is the pinion's pitch diameter (pitch / pi). A rack-pinion
    made with Reverse=x reads back (and behaves) as not x, and ModifyDefinition does not change it: it
    is created with the inverse. Both are read back. The rack-pinion's indexed EntitiesToMate takes one
    entity, not an array."""
    from swpy.com import dispatch_array
    if a is None or b is None:
        raise ValueError(f"{kind} mate needs two entities")
    data = asm.CreateMateData(DATA_MATES[kind])
    if kind == "screw":
        value = pitch
        data.EntitiesToMate = dispatch_array([a, b])
        data.RevolutionType = _c.swScrewMateDistanceOptions_e.swDistancePerRevolution
        data.RevolutionVal = value
    else:
        value = pitch / math.pi
        role = _c.swRackPinionMateEntityType_e
        data.set_EntitiesToMate(role.swRackPinionMateEntityType_Rack, a)
        data.set_EntitiesToMate(role.swRackPinionMateEntityType_Pinion, b)
        data.DiameterType = _c.swRackPinionMateDistanceOptions_e.swPinionPitchDiameter
        data.DiameterVal = value
    data.Reverse = bool(flip) if kind == "screw" else not flip
    feature = asm.CreateMate(data)
    if feature is None:
        raise FeatureError(f"{kind} mate failed: {_MATE_ERRORS.get(data.ErrorStatus, data.ErrorStatus)}")
    try:
        definition = feature.GetDefinition()
        if definition.Reverse != bool(flip):
            definition.Reverse = bool(flip)
            if not feature.ModifyDefinition(definition, model.doc, None):
                raise FeatureError(f"{kind} mate: cannot set its direction")
        model.doc.Parameter("D1@" + feature.Name).SystemValue = value
        model.doc.EditRebuild3()
        definition = feature.GetDefinition()
        got = definition.RevolutionVal if kind == "screw" else definition.DiameterVal
        if abs(got - value) > 1e-9 * max(1.0, value) or definition.Reverse != bool(flip):
            raise FeatureError(f"{kind} mate kept {got} / reverse {definition.Reverse}, "
                               f"not {value} / {bool(flip)}")
        code, warning = feature.GetErrorCode2()
        if code and not warning:
            raise FeatureError(f"{kind} mate failed: {_c.swFeatureError_e.name(code)}")
    except BaseException:
        _delete(model, feature)
        raise
    return feature


_PAIRS = {"width", "hinge"}            # a and b are pairs of entities


def _position(position, options):
    """(constraint, value) for width / slot: 'center', 'free', ('distance', m), ('percent', 0..1)."""
    center, free, dist, percent = options
    if position == "center":
        return center, None
    if position == "free":
        return free, None
    if isinstance(position, tuple) and len(position) == 2 and position[0] in ("distance", "percent"):
        value = position[1]
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("position value must be a finite number")
        if position[0] == "percent" and not 0 <= value <= 1:
            raise ValueError("percent position must be a fraction 0..1")
        if position[0] == "distance" and value < 0:
            raise ValueError("distance position must be >= 0 (flip=True measures from the other end)")
        return (dist if position[0] == "distance" else percent), float(value)
    raise ValueError("position must be 'center', 'free', ('distance', m) or ('percent', fraction)")


def _advanced_mate(model, a, b, kind, *, flip, distance, ratio, plane, position, lock_rotation, align, rest):
    """Width, slot, symmetric, hinge, linear coupler, universal joint, profile center and lock mates
    through CreateMateData / CreateMate. Native details: width and hinge take entity arrays per role
    (WidthSelection / TabSelection; EntitiesToMate indexed by swHingeMateEntityType_e); the linear
    coupler takes one entity per MateEntity1/2 and measures relative to the assembly when no
    reference component is given; ErrorStatus 1 is no error. A mate that leaves an error is removed."""
    T = ADVANCED_MATES
    if rest["angle"] or rest["limits"] is not None or rest["positioning_only"] or rest["pitch"] is not None:
        raise ValueError(f"{kind} mate does not take angle, limits, positioning_only or pitch")
    if (plane is not None) != (kind == "symmetric"):
        raise ValueError("plane= is required for, and only for, a symmetric mate")
    if position != "center" and kind not in ("width", "slot"):
        raise ValueError("position is for width and slot mates")
    if (ratio is not None) != (kind == "linear_coupler"):
        raise ValueError("ratio=(a_travel, b_travel) is required for, and only for, a linear_coupler mate")
    if ratio is not None and (len(ratio) != 2 or not all(
            isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in ratio)):
        raise ValueError("ratio must be two positive numbers")
    if distance and kind != "profile_center":
        raise ValueError(f"{kind} mate does not take distance")
    if lock_rotation and kind != "profile_center":
        raise ValueError("lock_rotation is for concentric and profile_center mates")
    if flip and kind == "linear_coupler":
        raise ValueError("linear_coupler: the native Reverse is stored but does not change the direction; "
                         "pick the other edge direction instead")
    if flip and kind not in ("profile_center", "width", "slot"):
        raise ValueError(f"{kind} mate does not take flip")
    if kind in _PAIRS:
        if not (isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)) and len(a) == 2 and len(b) == 2):
            raise ValueError(f"{kind} mate: a and b must each be two entities")
    elif a is None or b is None or isinstance(a, (tuple, list)) or isinstance(b, (tuple, list)):
        raise ValueError(f"{kind} mate needs two single entities")
    if kind in ("width", "slot"):
        options = ((_c.swMateWidthOptions_e.swMateWidth_Centered, _c.swMateWidthOptions_e.swMateWidth_Free,
                    _c.swMateWidthOptions_e.swMateWidth_Dimension, _c.swMateWidthOptions_e.swMateWidth_Percent)
                   if kind == "width" else
                   (_c.swSlotMateConstraintOptions_e.swSlotMateConstraintOption_Centered,
                    _c.swSlotMateConstraintOptions_e.swSlotMateConstraintOption_Free,
                    _c.swSlotMateConstraintOptions_e.swSlotMateConstraintOption_Distance,
                    _c.swSlotMateConstraintOptions_e.swSlotMateConstraintOption_Percent))
        constraint, value = _position(position, options)
        if flip and value is None:
            raise ValueError("flip applies to a distance or percent position")
    if kind == "cam":
        return _cam_mate(model, a, b, align)
    from swpy.com import dispatch_array
    asm = _assembly(model)
    data = asm.CreateMateData(T[kind])
    if data is None:
        raise FeatureError(f"{kind} mate: no native mate data")
    if kind == "width":
        data.TabSelection = dispatch_array(list(a))
        data.WidthSelection = dispatch_array(list(b))
        data.ConstraintType = constraint
        if constraint == options[2]:
            data.DistanceFromEnd = value
        elif constraint == options[3]:
            data.PercentDistanceFromEnd = value * 100
        data.FlipDimension = bool(flip)
    elif kind == "slot":
        data.EntitiesToMate = dispatch_array([a, b])
        data.Constraint = constraint
        if constraint == options[2]:
            data.Distance = value
        elif constraint == options[3]:
            data.Percent = value * 100
        data.FlipDirection = bool(flip)
    elif kind == "symmetric":
        data.EntitiesToMate = dispatch_array([a, b])
        data.SymmetryPlane = plane
    elif kind == "hinge":
        role = _c.swHingeMateEntityType_e
        data.set_EntitiesToMate(role.swHingeMateEntityType_Concentric, dispatch_array([a[0], b[0]]))
        data.set_EntitiesToMate(role.swHingeMateEntityType_Coincident, dispatch_array([a[1], b[1]]))
    elif kind == "linear_coupler":
        data.MateEntity1, data.MateEntity2 = a, b
        data.CouplerRatioNumerator, data.CouplerRatioDenominator = float(ratio[0]), float(ratio[1])
    elif kind == "profile_center":
        data.EntitiesToMate = dispatch_array([a, b])
        data.OffsetDistance = float(distance)
        data.FlipDimension = not flip       # native FlipDimension=False offsets into the other part
        data.LockRotation = bool(lock_rotation)
    else:                                   # universal_joint, lock
        data.EntitiesToMate = dispatch_array([a, b])
    if hasattr(data, "MateAlignment") and kind in ("slot", "symmetric", "hinge", "profile_center"):
        data.MateAlignment = ALIGN[align]
    feature = asm.CreateMate(data)
    if feature is None:
        raise FeatureError(f"{kind} mate failed: {_MATE_ERRORS.get(data.ErrorStatus, data.ErrorStatus)}")
    model.doc.EditRebuild3()
    code, warning = feature.GetErrorCode2()
    if code and not warning:
        _delete(model, feature)
        raise FeatureError(f"{kind} mate failed: {_c.swFeatureError_e.name(code) or code}")
    return feature


def _cam_mate(model, cam, follower, align):
    """R3: use native marked selections, not indexed EntitiesToMate setters."""
    if "IFace2" not in getattr(cam, "interfaces", ()):
        raise ValueError("cam mate needs a cam face")
    alignment = ALIGN[align]
    # A full 360-degree cylindrical face triggers invalid native geometry references
    # in SW 2026 SP4.1. Partial cylindrical faces of a tangent chain are supported.
    if cam.GetSurface().IsCylinder():
        u0, u1, v0, v1 = cam.GetUVBounds()
        if abs(u1 - u0) >= 2 * math.pi - 1e-8:
            raise ValueError("cam mate: full periodic cylindrical face crashes SOLIDWORKS; "
                             "split the cam face with Split Line before creating the mate")
    if "IFace2" in getattr(follower, "interfaces", ()):
        surface = follower.GetSurface()
        if not surface.IsPlane():
            raise ValueError("cam follower face must be planar (roller followers not yet verified)")
    elif "IVertex" not in getattr(follower, "interfaces", ()):
        raise ValueError("cam follower must be a planar face or vertex")
    asm = _assembly(model)
    doc = model.doc
    try:
        doc.ClearSelection2(True)
        data = asm.CreateMateData(ADVANCED_MATES["cam"])
        if data is None:
            raise FeatureError("cam mate: no native mate data")
        if _select(doc, [cam], False, 1) != 1 or _select(doc, [follower], True, 8) != 1:
            raise FeatureError("cam mate: could not select cam and follower")
        data.MateAlignment = alignment
        feature = asm.CreateMate(data)
        if feature is None:
            status = data.ErrorStatus
            raise FeatureError(f"cam mate failed: {_MATE_ERRORS.get(status, status)}")
    finally:
        doc.ClearSelection2(True)
    doc.EditRebuild3()
    code, warning = feature.GetErrorCode2()
    if code and not warning:
        _delete(model, feature)
        raise FeatureError(f"cam mate failed: {_c.swFeatureError_e.name(code) or code}")
    return feature


# ------------------------------------------------------------------------------ component patterns

def _seeds(components):
    if hasattr(components, "interfaces"):
        components = [components]
    components = list(components or [])
    if not components:
        raise ValueError("no components to pattern")
    return components


def _component_feature(model, kind, selections, setup, what):
    """Select (entity, mark) pairs, then CreateDefinition / CreateFeature: the local pattern data
    take their references from the selection (marks as in the API help examples: seed components 1,
    direction / axis / pattern feature 2, second direction 4, sketch 16); assigning them on the data
    (D1Axis, SeedComponentArray) is ignored and CreateFeature returns None."""
    from swpy.build import _select
    _assembly(model)
    doc = model.doc
    doc.ClearSelection2(True)
    try:
        for i, (items, mark) in enumerate(selections):
            items = list(items)
            if _select(doc, items, append=i > 0, mark=mark) != len(items):
                raise FeatureError(f"{what}: selection failed")
        fm = doc.FeatureManager
        data = fm.CreateDefinition(kind)
        setup(data)
        feature = fm.CreateFeature(data)
    finally:
        doc.ClearSelection2(True)
    if feature is None:
        raise FeatureError(f"{what} failed")
    doc.EditRebuild3()
    return feature


def component_linear_pattern(model, components, direction, count, spacing, *, reverse=False,
                             direction2=None, count2=1, spacing2=0.0, reverse2=False):
    """Linear pattern of components along an edge or axis (counts include the seed), optionally in
    a second direction."""
    if not isinstance(count, int) or count < (1 if direction2 is not None else 2) or not spacing > 0:
        raise ValueError("component pattern needs count >= 2 (1 with direction2) and positive spacing")
    if direction2 is None and (count2 != 1 or spacing2 or reverse2):
        raise ValueError("second direction options require direction2")
    if direction2 is not None and (not isinstance(count2, int) or count2 < 2 or not spacing2 > 0):
        raise ValueError("second direction requires count2 >= 2 and positive spacing2")
    seeds = _seeds(components)
    selections = [([direction], 2)] + ([([direction2], 4)] if direction2 is not None else []) + [(seeds, 1)]

    def setup(d):
        d.D1Spacing, d.D1TotalInstances, d.D1ReverseDirection = float(spacing), count, bool(reverse)
        d.D2Spacing = float(spacing2) if direction2 is not None else 0.01
        d.D2TotalInstances, d.D2ReverseDirection = count2, bool(reverse2)
    return _component_feature(model, _c.swFeatureNameID_e.swFmLocalLPattern, selections, setup,
                              "component linear pattern")


def component_circular_pattern(model, components, axis, count, angle=None, *, equal_spacing=True,
                               reverse=False):
    """Circular pattern of components about an axis, cylindrical face or circular edge. angle: the
    total angle over which count instances (seed included) are spaced equally (default: the full
    circle), or with equal_spacing=False the angle between neighbours. The native EqualSpacing
    always spreads over 360 degrees whatever Spacing says, so a partial total is set as its
    increment angle / (count - 1)."""
    if not isinstance(count, int) or count < 2:
        raise ValueError("component circular pattern needs count >= 2")
    if angle is not None and not (isinstance(angle, (int, float)) and 0 < angle <= 2 * math.pi):
        raise ValueError("angle must be in (0, 2 pi]")
    if not equal_spacing and angle is None:
        raise ValueError("incremental spacing needs an explicit angle")
    if not equal_spacing and angle * (count - 1) > 2 * math.pi + 1e-12:
        raise ValueError("instances would overlap after a full turn")
    full = equal_spacing and (angle is None or abs(angle - 2 * math.pi) < 1e-12)

    def setup(d):
        d.TotalInstances, d.ReverseDirection = count, bool(reverse)
        d.EqualSpacing = full
        d.Spacing = 2 * math.pi if full else (angle / (count - 1) if equal_spacing else float(angle))
    return _component_feature(model, _c.swFeatureNameID_e.swFmLocalCirPattern,
                              [([axis], 2), (_seeds(components), 1)], setup, "component circular pattern")


def component_feature_pattern(model, components, pattern):
    """Pattern components the way a part's feature pattern repeats its seed (pattern-driven): pattern
    is the pattern feature as seen through its component (component.FeatureByName('LPattern1'))."""
    if pattern is None:
        raise ValueError("pattern feature required")
    return _component_feature(model, _c.swFeatureNameID_e.swFmDerivedLPattern,
                              [(_seeds(components), 1), ([pattern], 2)], lambda d: None,
                              "component feature pattern")


_SKETCH_REFERENCE = {"center": _c.swLocalSketchPatternReferencePoint_e.swLocalSketchPatternBoundingBoxCenter,
                     "origin": _c.swLocalSketchPatternReferencePoint_e.swLocalSketchPatternComponentOrigin}


def component_sketch_pattern(model, components, sketch, *, reference="center"):
    """One copy of the components at every point of an assembly sketch; reference 'center' (the
    seed's bounding box centre) or 'origin' (its origin) goes onto the points."""
    if reference not in _SKETCH_REFERENCE:
        raise ValueError(f"reference must be one of {', '.join(_SKETCH_REFERENCE)}")
    feature = getattr(sketch, "feature", sketch)
    if feature is None:
        raise ValueError("close the sketch first")

    def setup(d):
        d.ReferencePoint = _SKETCH_REFERENCE[reference]
    return _component_feature(model, _c.swFeatureNameID_e.swFmLocalSketchPattern,
                              [(_seeds(components), 1), ([feature], 16)], setup, "component sketch pattern")


def mirror_components(model, components, plane):
    """Mirror copies of components about a plane (same parts, mirrored positions; no opposite-hand
    versions, which would write new files)."""
    seeds = _seeds(components)
    if plane is None:
        raise ValueError("mirror plane required")
    from swpy.com import dispatch_array
    _assembly(model)
    fm = model.doc.FeatureManager
    data = fm.CreateDefinition(_c.swFeatureNameID_e.swFmMirrorComponent)
    data.MirrorPlane = plane
    data.ComponentsToInstanceAlignToComponentOrigin = dispatch_array(seeds)
    feature = fm.CreateFeature(data)
    if feature is None:
        raise FeatureError("mirror components failed")
    model.doc.EditRebuild3()
    return feature


def _delete(model, feature):
    model.doc.ClearSelection2(True)
    feature.Select2(False, 0)
    model.doc.Extension.DeleteSelection2(0)
    model.doc.EditRebuild3()


# ---------------------------------------------------------------------------------------- driving

_DRIVEN = {"MateDistanceDim": "distance", "MatePlanarAngleDim": "angle"}


def _mate_errors(model):
    """{mate name: (code, warning)} of the mates with an error or warning."""
    out = {}
    for m in mates(model):
        code, warning = m.GetErrorCode2()
        if code:
            out[m.Name] = (code, bool(warning))
    return out


def _measure(model, a, b):
    doc = model.doc
    measure = doc.Extension.CreateMeasure()
    doc.ClearSelection2(True)
    try:
        if _select(doc, [a, b]) != 2 or not measure.Calculate(None):
            raise FeatureError("drive: cannot measure between the two entities")
        return measure.IsParallel, measure.Distance, measure.Angle
    finally:
        doc.ClearSelection2(True)


def _restore(model, comps, before):
    """Put components back at recorded transforms (after a temporary mate moved them)."""
    from System import Array, Double
    from swpy import _host
    mu = _host._sw.GetMathUtility()
    for c in comps:
        if c.Name2 in before and not c.IsFixed() and not c.IsSuppressed():
            c.SetTransformAndSolve2(mu.CreateTransform(Array[Double](before[c.Name2])))
    model.doc.EditRebuild3()


def drive(model, driver, to=None, *, by=None, step=None, track=()):
    """Move a mechanism by stepping a distance or angle mate - the way motion passes through gear,
    screw, rack-pinion and limit mates (moving a component directly does not). `driver` is a distance
    or angle mate of the assembly, or a pair (a, b) of planes or planar faces: a temporary mate at their
    measured distance (parallel) or angle is added and deleted afterwards (for an angle past 90 deg,
    which IMeasure folds back, the supplement is used: whichever leaves every part in place). Give the target value `to`
    (m or rad, the mate's own value) or the change `by`. Steps of `step` (default 1 mm / 5 deg).
    At the first step the mate solver cannot meet (a limit, a locked rotation, a jammed gear chain:
    a mate gets an error) the mate goes back to the last good value and driving stops; the mechanism is
    left where it got to.
    Returns {"kind", "start", "value" (reached), "target", "complete", "stopped": None or {"at",
    "errors": [{"mate", "error", "warning"}], "recovered": errors gone at the last good value},
    "path": [{"value", "transforms": {name: Transform2
    ArrayData}}]} with the start and every good step, for the `track`ed components (names or
    components)."""
    if (to is None) == (by is None):
        raise ValueError("give the target value to= or the change by=")
    if step is not None and not (isinstance(step, (int, float)) and math.isfinite(step) and step != 0):
        raise ValueError("step must be a non-zero number")
    _assembly(model)
    temp = None
    if isinstance(driver, (tuple, list)):
        a, b = driver
        parallel, distance, angle = _measure(model, a, b)
        kind = "distance" if parallel else "angle"
        # IMeasure folds angles into 0..90 deg, and the angle mate is unsigned: at the measured value
        # a pair turned past 90 deg (a gear train with a phase angle) jumps to the mirrored pose. Of the
        # measured angle and its supplement exactly one keeps every part where it is.
        values = [max(distance, 0.0)] if parallel else [angle] + ([math.pi - angle] if angle > 1e-9 else [])
        comps = components(model, top_level=False)
        before = {c.Name2: list(c.Transform2.ArrayData) for c in comps}
        moved = []
        for value in values:
            temp = mate(model, a, b, kind, distance=value, angle=value)
            # IMeasure gives angles to 8 decimals: the mate at that value turns the part by up to ~5e-9
            moved = [c.Name2 for c in comps if c.Name2 in before
                     and max(abs(p - q) for p, q in zip(before[c.Name2], c.Transform2.ArrayData)) > 1e-7]
            if not moved:
                break
            _delete(model, temp)
            temp = None
            _restore(model, comps, before)
        if moved:
            raise FeatureError(f"drive: the driving mate moved {', '.join(moved)}; mate the pair yourself")
        driver = temp
    try:
        kind = _DRIVEN.get(driver.GetTypeName2())
        if kind is None:
            raise ValueError(f"drive needs a distance or angle mate, not {driver.GetTypeName2()} "
                             "(limit mates bound motion; drive another mate)")
        name = "D1@" + driver.Name
        dim = model.doc.Parameter(name)
        start = dim.SystemValue
        target = start + by if to is None else float(to)
        if not math.isfinite(target) or target < 0 or (kind == "angle" and target > math.pi):
            raise ValueError(f"{kind} mate value must be within 0..{'pi' if kind == 'angle' else 'inf'}, not {target}")
        step = abs(step) if step else (math.radians(5) if kind == "angle" else 1e-3)
        wanted = [component(model, t) if isinstance(t, str) else t for t in track]
        if any(t is None for t in wanted):
            raise ValueError(f"no component among {list(track)}")

        def snap(v):
            return {"value": v, "transforms": {c.Name2: list(c.Transform2.ArrayData) for c in wanted}}
        base = _mate_errors(model)
        path, value, stopped = [snap(start)], start, None
        while abs(target - value) > 1e-12 and stopped is None:
            nxt = value + max(-step, min(step, target - value))
            dim.SystemValue = nxt
            model.doc.EditRebuild3()
            new = {n: e for n, e in _mate_errors(model).items() if not e[1] and base.get(n) != e}
            if new:
                stopped = {"at": nxt, "errors": [{"mate": n, "error": _c.swFeatureError_e.name(c).replace("swFeatureError", ""),
                                                  "warning": w} for n, (c, w) in new.items()]}
                dim.SystemValue = value
                model.doc.EditRebuild3()
                stopped["recovered"] = not any(not e[1] and base.get(n) != e for n, e in _mate_errors(model).items())
            else:
                value = nxt
                path.append(snap(value))
    finally:
        if temp is not None:
            _delete(model, temp)
    return {"kind": kind, "start": start, "value": value, "target": target, "complete": stopped is None,
            "stopped": stopped, "path": path}


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
