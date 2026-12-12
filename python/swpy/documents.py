"""Documents: create, open, activate and close; units; material. Used through `Model`.

    part = Model.new_part(units="mm")
    part.material = "Plain Carbon Steel"      # mass and density follow the material
    other = Model.open(r"C:\\work\\bracket.SLDPRT")
    other.close()                             # refuses unsaved changes (save=True or discard=True)
"""
import difflib as _difflib
import math
import os
import xml.etree.ElementTree as _ET

from swpy import swconst as _c
from swpy.build import FeatureError

UNITS = {"mm": _c.swUnitSystem_e.swUnitSystem_MMGS, "cm": _c.swUnitSystem_e.swUnitSystem_CGS,
         "m": _c.swUnitSystem_e.swUnitSystem_MKS, "inch": _c.swUnitSystem_e.swUnitSystem_IPS}
_UNIT_NAMES = {v: k for k, v in UNITS.items()}
_TYPES = {".sldprt": _c.swDocumentTypes_e.swDocPART, ".sldasm": _c.swDocumentTypes_e.swDocASSEMBLY,
          ".slddrw": _c.swDocumentTypes_e.swDocDRAWING}
_TEMPLATES = {"part": _c.swUserPreferenceStringValue_e.swDefaultTemplatePart,
              "assembly": _c.swUserPreferenceStringValue_e.swDefaultTemplateAssembly}
_LOAD_ERRORS = _c.swFileLoadError_e.items()


def _sw():
    from swpy import _host
    if _host._sw is None:
        raise FeatureError("no SOLIDWORKS session")
    return _host._sw


def _check_units(units):
    if units is not None and units not in UNITS:
        raise ValueError(f"unknown units {units!r} (use {', '.join(UNITS)})")


def new(kind, template=None, *, units=None):
    """New part or assembly from template (a path; default: the SOLIDWORKS default template).
    units: 'mm', 'cm', 'm' or 'inch' (default: the template's)."""
    if kind not in _TEMPLATES:
        raise ValueError(f"unknown document kind {kind!r}")
    _check_units(units)
    if template is not None and not os.path.isfile(template):
        raise FileNotFoundError(template)
    sw = _sw()
    template = template or sw.GetUserPreferenceStringValue(_TEMPLATES[kind])
    doc = sw.NewDocument(template, 0, 0, 0)
    if doc is None:
        raise FeatureError(f"cannot create a {kind} from template {template!r}")
    from swpy.model import Model
    model = Model(doc)
    if units is not None:
        set_units(model, units)
    return model


def open_doc(path, *, configuration=None, read_only=False):
    """Open a part, assembly or drawing silently (an already open document is returned as is).
    Raises FileNotFoundError, or FeatureError with the native load errors."""
    path = os.path.abspath(path)
    kind = _TYPES.get(os.path.splitext(path)[1].lower())
    if kind is None:
        raise ValueError(f"not a SOLIDWORKS document: {path}")
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    options = _c.swOpenDocOptions_e.swOpenDocOptions_Silent
    if read_only:
        options |= _c.swOpenDocOptions_e.swOpenDocOptions_ReadOnly
    doc, errors, _warnings = _sw().OpenDoc6(path, kind, options, configuration or "", 0, 0)
    if doc is None:
        reasons = [k for k, v in _LOAD_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"open {os.path.basename(path)} failed: {', '.join(reasons)}")
    from swpy.model import Model
    model = Model(doc)
    if configuration and model.active_configuration != configuration:
        model.activate_configuration(configuration)
    return model


_STRUCTURES = {"assembly": _c.swImportNeutralAssemblyStructureMapping_e.swImportNeutralAssemblyStructureMapping_MultipleParts,
               "part": _c.swImportNeutralAssemblyStructureMapping_e.swImportNeutralAssemblyStructureMapping_MultibodyPart}
_IMPORT_UNITS = {"file": _c.swImportNeutralUnits_e.swImportNeutralUnits_ImportFileUnits,
                 "template": _c.swImportNeutralUnits_e.swImportNeutralUnits_TemplateUnits}


def import_file(path, *, interconnect=False, structure=None, units=None, heal=None):
    """Open a neutral CAD file (STEP, IGES, Parasolid, ACIS, ...) as a new, unsaved SOLIDWORKS
    document; save a part with model.save(path), an assembly with save_imported. Every option is a
    SOLIDWORKS import preference set for this load only and restored afterwards (None: leave the
    user's preference):
    interconnect: False (default) turns 3D Interconnect off, so the geometry becomes plain imported
      bodies; True keeps the preference (with 3D Interconnect on, a feature linked to the file).
    structure: 'assembly' (a multi-part file becomes an assembly with one part per body) or 'part'
      (one multibody part).
    units: the new document's unit system - 'file' (the file's units), 'template' (the default
      template's), or a unit name from UNITS ('mm', ...) set after the import. The geometry is the
      same either way.
    heal: True/False turns SOLIDWORKS' check and repair on import and the automatic import
      diagnostics on/off.
    Raises FileNotFoundError, ValueError for SOLIDWORKS documents (use open_doc) or bad options, or
    FeatureError with the native load errors."""
    if structure is not None and structure not in _STRUCTURES:
        raise ValueError(f"structure must be one of {tuple(_STRUCTURES)} or None")
    if units is not None and units not in _IMPORT_UNITS and units not in UNITS:
        raise ValueError(f"units must be one of {tuple(_IMPORT_UNITS) + tuple(UNITS)} or None")
    if heal not in (None, True, False):
        raise ValueError("heal must be True, False or None")
    path = os.path.abspath(path)            # LoadFile4 refuses forward slashes
    if os.path.splitext(path)[1].lower() in _TYPES:
        raise ValueError(f"{os.path.basename(path)} is a SOLIDWORKS document: use open_doc")
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    sw = _sw()
    toggles, ints = _c.swUserPreferenceToggle_e, _c.swUserPreferenceIntegerValue_e
    wanted = []                             # (get, set, key, value)
    if not interconnect:
        wanted.append(("toggle", toggles.swMultiCAD_Enable3DInterconnect, False))
    if structure is not None:
        wanted.append(("int", ints.swImportNeutralAssemblyStructureMapping, _STRUCTURES[structure]))
    if units is not None:
        wanted.append(("int", ints.swImportNeutralUnits, _IMPORT_UNITS.get(units, _IMPORT_UNITS["file"])))
    if heal is not None:
        wanted.append(("int", ints.swImportCheckAndRepair, int(heal)))
        wanted.append(("toggle", toggles.swImportAutoRunImportDiagnostics, heal))
    get = {"toggle": sw.GetUserPreferenceToggle, "int": sw.GetUserPreferenceIntegerValue}
    put = {"toggle": sw.SetUserPreferenceToggle, "int": sw.SetUserPreferenceIntegerValue}
    before = [(kind, key, get[kind](key)) for kind, key, _ in wanted]
    try:
        for kind, key, value in wanted:
            put[kind](key, value)
        doc, errors = sw.LoadFile4(path, "r", None, 0)
    finally:
        for kind, key, value in before:
            if get[kind](key) != value:
                put[kind](key, value)
    if doc is None:
        reasons = [k for k, v in _LOAD_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"import {os.path.basename(path)} failed: {', '.join(reasons)}")
    from swpy.model import Model
    model = Model(doc)
    if units in UNITS:
        set_units(model, units)
    return model


def pack_and_go(model, folder, *, prefix="", suffix="", flatten=True, drawings=False, overwrite=False):
    """Pack and Go: copy the document and every file it references into folder, names given prefix
    and suffix, the copies referring to each other. flatten=False keeps the subfolders; drawings
    adds drawings of the files found next to them. The open document keeps its own file. Existing
    files raise FileExistsError unless overwrite=True. SOLIDWORKS leaves referenced files under the
    Windows temp folder out of Pack and Go: that raises FeatureError rather than packing a part of
    the set. Returns the paths written, the document's first."""
    for label, text in (("prefix", prefix), ("suffix", suffix)):
        if not isinstance(text, str) or any(ch in text for ch in '\\/:*?"<>|'):
            raise ValueError(f"{label} must be text usable in a file name, got {text!r}")
    folder = os.path.abspath(folder)
    ext = model.doc.Extension
    pack = ext.GetPackAndGo()
    if pack is None:
        raise FeatureError("Pack and Go is not available for this document (save it first)")
    pack.IncludeDrawings = bool(drawings)
    pack.FlattenToSingleFolder = bool(flatten)
    if not pack.SetSaveToName(True, folder):
        raise FeatureError(f"Pack and Go cannot save to {folder}")
    pack.AddPrefix = prefix
    pack.AddSuffix = suffix
    listed = pack.GetDocumentNames()
    listed = {os.path.normcase(str(n)) for n in (listed[1] if isinstance(listed, tuple) else listed) or []}
    pairs = list(_sw().GetDocumentDependencies2(model.doc.GetPathName(), True, True, False) or [])
    left_out = [str(n) for n in pairs[1::2] if os.path.normcase(str(n)) not in listed]
    if left_out:     # seen live: referenced files under the Windows temp folder are not listed
        raise FeatureError(f"Pack and Go leaves out {left_out} (files under the Windows temp folder are "
                           "skipped): move them elsewhere first")
    got = pack.GetDocumentSaveToNames()
    targets = [str(n) for n in (got[1] if isinstance(got, tuple) else got) if n]
    existing = [n for n in targets if os.path.exists(n)]
    if existing and not overwrite:
        raise FileExistsError(f"{existing}: pass overwrite=True")
    os.makedirs(folder, exist_ok=True)
    status = list(ext.SavePackAndGo(pack) or [])
    failed = {n: _c.swPackAndGoSaveStatus_e.name(s) for n, s in zip(targets, status) if s}
    missing = [n for n in targets if not os.path.isfile(n)]
    if failed or missing:
        raise FeatureError(f"Pack and Go failed: {failed or missing}")
    return targets


_CONFLICTS = ("raise", "rename", "overwrite")


def save_imported(model, path, *, folder=None, on_conflict="raise"):
    """Save an imported document. An assembly's components only exist in memory after an import
    (their paths point into the SOLIDWORKS installation), and saving the assembly alone leaves them
    there: each one without a file on disk is saved first into `folder` (default: the assembly's
    folder) under its own name, deepest first, then the assembly as `path`. A part is just saved.
    on_conflict - two components of different files with the same name, or a file already there:
    'raise' (FileExistsError, nothing written), 'rename' (name_2, name_3, ...) or 'overwrite'.
    Returns the paths written, the document's last."""
    if on_conflict not in _CONFLICTS:
        raise ValueError(f"on_conflict must be one of {_CONFLICTS}")
    path = os.path.abspath(path)
    folder = os.path.abspath(folder) if folder else os.path.dirname(path)
    if on_conflict == "raise" and os.path.exists(path):
        raise FileExistsError(path)
    plan = []
    if "IAssemblyDoc" in model.doc.interfaces:
        from swpy import assembly
        pending, seen = [], set()
        for comp in assembly.components(model, False):
            doc = comp.GetModelDoc2()
            if doc is None or os.path.isfile(comp.GetPathName()) or doc.GetTitle() in seen:
                continue
            seen.add(doc.GetTitle())
            pending.append((comp.Name2.count("/"), "IAssemblyDoc" in doc.interfaces, comp, doc))
        pending.sort(key=lambda item: (-item[0], item[1]))     # deepest first, parts before assemblies
        taken = {os.path.normcase(path)}
        for _, is_assembly, comp, doc in pending:
            name = os.path.splitext(os.path.basename(comp.GetPathName()) or doc.GetTitle())[0]
            ext = ".SLDASM" if is_assembly else ".SLDPRT"
            target = os.path.join(folder, name + ext)
            clash = os.path.normcase(target) in taken or os.path.exists(target)
            if clash and on_conflict == "raise":
                raise FileExistsError(f"{target} (another component or an existing file); "
                                      "pass on_conflict='rename' or 'overwrite'")
            if clash and (on_conflict == "rename" or os.path.normcase(target) in taken):
                n = 2
                while (os.path.normcase(os.path.join(folder, f"{name}_{n}{ext}")) in taken
                       or os.path.exists(os.path.join(folder, f"{name}_{n}{ext}"))):
                    n += 1
                target = os.path.join(folder, f"{name}_{n}{ext}")
            taken.add(os.path.normcase(target))
            plan.append((doc, target))
    from swpy.model import Model
    written = []
    if plan:
        os.makedirs(folder, exist_ok=True)
    for doc, target in plan:
        written.append(Model(doc).save(target))
    written.append(model.save(path))
    return written


_LIGHTING = [0.3, 0.8, 0.25, 0.45, 0.0, 0.0]   # ambient, diffuse, specular, shininess, transparency, emission


def _color_target(model, component):
    if component is None:
        if "IPartDoc" not in model.doc.interfaces:
            raise TypeError("a document colour needs a part; pass component= in an assembly")
        return model.doc
    if isinstance(component, str):
        from swpy import assembly
        found = assembly.component(model, component)
        if found is None:
            raise FeatureError(f"no component {component!r}")
        return found
    return component


def _values(target):
    """Colour values of a part document or a component in the active display state."""
    if "IComponent2" in target.interfaces:
        return list(target.GetMaterialPropertyValues2(_c.swDisplayStateOpts_e.swThisDisplayState, None) or [])
    return list(target.MaterialPropertyValues or [])


def color(model, component=None):
    """(r, g, b) in 0..1 of a part, or of an assembly component's own colour, in the active display
    state; None if a component has none of its own."""
    values = _values(_color_target(model, component))
    return tuple(values[:3]) if len(values) >= 3 and min(values[:3]) >= 0 else None


def transparency(model, component=None):
    """Transparency in 0..1 of a part or a component (active display state); None if not set."""
    values = _values(_color_target(model, component))
    return values[7] if len(values) >= 9 and values[7] >= 0 else None


def set_color(model, rgb, *, component=None, transparency=None, display_state=None):
    """Colour a part (the document's colour) or, with component= (IComponent2 or name), one
    component in an assembly without touching its part. rgb: three numbers in 0..1; transparency
    0..1 (None keeps it). display_state: None (active), a name, a list or 'all'. SOLIDWORKS keeps a
    colour as a 'color' appearance: the latest of set_color and set_appearance on the same entity
    shows, and remove_appearance takes either off. The lighting values already there are kept.
    Channels are truncated to 8 bits: returns the colour read back (in the active display state)."""
    rgb = [float(v) for v in rgb]
    if len(rgb) != 3 or not all(0.0 <= v <= 1.0 for v in rgb):
        raise ValueError(f"rgb needs three numbers in 0..1, got {rgb!r}")
    if transparency is not None and not 0.0 <= float(transparency) <= 1.0:
        raise ValueError(f"transparency must be in 0..1, got {transparency!r}")
    _state_names(display_state)
    from System import Array, Double
    target = _color_target(model, component)
    is_component = "IComponent2" in target.interfaces
    this = _c.swDisplayStateOpts_e.swThisDisplayState
    with _visiting(model) as visit:
        for name in _each_state(model, display_state):
            visit(name)
            values = _values(target)
            lighting = values[3:9] if len(values) >= 9 and min(values[3:9]) >= 0 else list(_LIGHTING)
            if transparency is not None:
                lighting[4] = float(transparency)
            data = Array[Double](rgb + lighting)
            if is_component:
                target.SetMaterialPropertyValues2(data, this, None)
            else:
                target.MaterialPropertyValues = data
            got = _values(target)
            if (len(got) < 9 or max(abs(g - v) for g, v in zip(got[:3], rgb)) > 1 / 255 + 1e-9   # 8-bit channels
                    or (transparency is not None and abs(got[7] - float(transparency)) > 1 / 255 + 1e-9)):
                raise FeatureError(f"colour {rgb} not taken in {name!r} (read back {got[:3]})")
    return color(model, component)


def remove_appearance(model, *, on=None, display_state=None):
    """Take the appearances and colour off the part (on=None), a component (object or name), a body,
    face or feature, in the active display state, a named one, a list or 'all'. Appearances of
    other entities stay (a part's face keeps its own)."""
    _state_names(display_state)
    doc = model.doc
    if on is None:
        if "IPartDoc" not in doc.interfaces:
            raise TypeError("an assembly needs on= (a component or its name)")
        remove = lambda: doc.Extension.RemoveMaterialProperty(_c.swDisplayStateOpts_e.swThisDisplayState, None)
    else:
        target = _color_target(model, on) if isinstance(on, str) else on
        method = getattr(target, "RemoveMaterialProperty2", None) if "IBody2" not in target.interfaces else None
        method = method or target.RemoveMaterialProperty
        remove = lambda: method(_c.swDisplayStateOpts_e.swThisDisplayState, None)
    with _visiting(model) as visit:
        for name in _each_state(model, display_state):
            visit(name)
            if not remove():
                raise FeatureError(f"removing the appearance in {name!r} failed")


def _appearance_root():
    from swpy.drawing import _install_dir
    return os.path.join(_install_dir(_sw()), "data", "graphics", "Materials")


def appearance_library(search=None):
    """Appearances (.p2m) installed with SOLIDWORKS: [{'name': 'metal/brass/polished brass',
    'path'}], filtered by a case-insensitive part of the name."""
    root = _appearance_root()
    out = []
    for folder, _dirs, files in os.walk(root):
        for file in files:
            if file.lower().endswith(".p2m"):
                full = os.path.join(folder, file)
                name = os.path.splitext(os.path.relpath(full, root))[0].replace(os.sep, "/")
                if search is None or search.lower() in name.lower():
                    out.append({"name": name, "path": full})
    return sorted(out, key=lambda item: item["name"].lower())


def _appearance_file(appearance):
    if appearance.lower().endswith(".p2m"):
        if not os.path.isfile(appearance):
            raise FileNotFoundError(appearance)
        return os.path.abspath(appearance)
    library = appearance_library()
    key = appearance.lower().replace("\\", "/")
    exact = [a for a in library if a["name"].lower() == key]
    if not exact:
        exact = [a for a in library if a["name"].lower().rsplit("/", 1)[-1] == key]
    if len(exact) == 1:
        return exact[0]["path"]
    if exact:
        raise ValueError(f"appearance {appearance!r} is ambiguous: {[a['name'] for a in exact]}")
    close = _difflib.get_close_matches(key, [a["name"].lower().rsplit("/", 1)[-1] for a in library], 5)
    raise ValueError(f"unknown appearance {appearance!r}" + (f"; similar: {close}" if close else ""))


def set_appearance(model, appearance, *, on=None, display_state=None):
    """Apply an appearance: a library name ('polished brass', or 'metal/brass/polished brass' when a
    short name is ambiguous) or a .p2m path. on: None (the whole part), a component or its name (in
    an assembly, the part file is untouched), or a body, face or feature. display_state: None
    (active), a name, a list or 'all'. The latest of set_color and set_appearance on an entity
    shows. Returns the .p2m path."""
    _state_names(display_state)
    file = _appearance_file(appearance)
    doc = model.doc
    if on is None:
        if "IPartDoc" not in doc.interfaces:
            raise TypeError("an assembly appearance needs on= (a component or its name)")
        on = doc
    elif isinstance(on, str):
        from swpy import assembly
        found = assembly.component(model, on)
        if found is None:
            raise FeatureError(f"no component {on!r}")
        on = found
    ext = doc.Extension
    state = _c.swDisplayStateOpts_e.swThisDisplayState
    with _visiting(model) as visit:
        for name in _each_state(model, display_state):
            visit(name)
            material = ext.CreateRenderMaterial(file)
            if material is None:
                raise FeatureError(f"SOLIDWORKS cannot read the appearance {file}")
            if not material.AddEntity(on):
                raise FeatureError(f"the appearance cannot go on {on!r}")
            ok = ext.AddDisplayStateSpecificRenderMaterial(material, state, None)
            if not (ok[0] if isinstance(ok, tuple) else ok):
                raise FeatureError(f"adding the appearance {os.path.basename(file)} in {name!r} failed")
    return file


def appearances(model):
    """Appearances applied in the active display state: [{'file', 'entities'}]."""
    state = _c.swDisplayStateOpts_e.swThisDisplayState
    return [{"file": m.FileName, "entities": m.GetEntitiesCount()}
            for m in model.doc.Extension.GetRenderMaterials2(state, None) or []]


# ---------------------------------------------------------------- decals

_IMAGES = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif")


def _decal_info(decal):
    from swpy._interop import sldworks
    material = sldworks.IRenderMaterial(decal)
    return {"id": decal.DecalID, "image": material.TextureFilename, "width": material.Width,
            "height": material.Height, "position": (material.XPosition, material.YPosition),
            "angle": math.degrees(material.RotationAngle), "hidden": bool(decal.Hidden),
            "entities": material.GetEntitiesCount()}


def decals(model):
    """Decals of the document: [{'id', 'image', 'width', 'height' (m), 'position' (x, y m),
    'angle' (deg), 'hidden', 'entities'}]."""
    return [_decal_info(d) for d in (model.doc.Extension.GetDecals() or [])]


def set_decal(model, image, on, *, width=None, height=None, position=(0.0, 0.0), angle=0.0):
    """Put an image (png, jpg, bmp, tif) on faces, a body, feature, the part (on=None is not
    allowed: name the faces) or a component. width/height in m (one of them keeps the image's
    aspect ratio; neither: SOLIDWORKS' 1 m, usually the whole face), position shifts it in the
    projection plane, angle turns it (deg). Returns the decal as decals() describes it."""
    image = os.path.abspath(image)
    if not os.path.isfile(image) or not image.lower().endswith(_IMAGES):
        raise ValueError(f"decal image must be an existing {'/'.join(_IMAGES)} file: {image}")
    for label, value in (("width", width), ("height", height)):
        if value is not None and float(value) <= 0:
            raise ValueError(f"{label} must be > 0")
    try:
        x, y = (float(v) for v in position)
    except (TypeError, ValueError):
        raise ValueError(f"position must be (x, y) in m, got {position!r}") from None
    if on is None:
        raise ValueError("on= the faces, body, feature or component that gets the decal")
    from swpy._interop import sldworks
    ext = model.doc.Extension
    count = ext.GetDecalsCount()
    decal = ext.CreateDecal()
    if decal is None:
        raise FeatureError("CreateDecal returned nothing")
    material = sldworks.IRenderMaterial(decal)
    material.TextureFilename = image
    targets = on if isinstance(on, (list, tuple)) else [on]
    for target in targets:
        if not material.AddEntity(target):
            raise FeatureError(f"the decal cannot go on {target!r}")
    material.FixedAspectRatio = not (width is not None and height is not None)
    if width is not None:
        material.Width = float(width)
    if height is not None:
        material.Height = float(height)
    material.XPosition, material.YPosition = x, y
    material.RotationAngle = math.radians(float(angle))
    got = ext.AddDecal(decal, 0)
    ok, ident = got if isinstance(got, tuple) else (got, None)
    if not ok or ext.GetDecalsCount() != count + 1:
        raise FeatureError(f"adding the decal {os.path.basename(image)} failed")
    info = _decal_info(ext.GetDecal(ident, "") if ident is not None else decal)
    for label, want in (("width", width), ("height", height)):
        if want is not None and abs(info[label] - float(want)) > 1e-9:
            raise FeatureError(f"decal {label} reads {info[label]}, not {want}")
    if os.path.normcase(info["image"]) != os.path.normcase(image):
        raise FeatureError(f"decal image reads {info['image']}")
    return info


def _decal_id(model, decal):
    ident = decal["id"] if isinstance(decal, dict) else decal
    if ident not in [d["id"] for d in decals(model)]:
        raise ValueError(f"no decal {ident!r}; decals: {[d['id'] for d in decals(model)]}")
    return ident


def hide_decal(model, decal, hidden=True):
    """Hide (or show) a decal given by id or by the dict set_decal returned."""
    ident = _decal_id(model, decal)
    if not model.doc.Extension.HideDecal(ident, bool(hidden)):
        raise FeatureError(f"hiding decal {ident} failed")


def remove_decal(model, decal=None):
    """Delete a decal (id or dict), or every decal with decal=None."""
    ext = model.doc.Extension
    if decal is None:
        if ext.GetDecalsCount() and not ext.DeleteAllDecals():
            raise FeatureError("deleting the decals failed")
        return
    ident = _decal_id(model, decal)
    if not ext.DeleteDecal(ident, False) or ident in [d["id"] for d in decals(model)]:
        raise FeatureError(f"deleting decal {ident} failed")


_FAULTS = {v: k[2:] for k, v in _c.swFaultEntityErrorCode_e.items().items()}


def check_bodies(model):
    """Geometry check of the part's bodies (IBody2.Check3), e.g. after an import: a list of faults
    [{'body', 'fault', 'entity'}], empty when every body is valid."""
    faults = []
    for body in model.bodies():
        found = body.Check3
        for i in range(found.Count if found is not None else 0):
            code = found.ErrorCode(i)
            entity = found.Entity(i)
            kind = next((k for k in ("IFace2", "IEdge", "IVertex", "IBody2") if entity is not None
                         and k in entity.interfaces), None)
            faults.append({"body": body.Name, "fault": _FAULTS.get(code, str(code)), "entity": kind})
    return faults


# ---------------------------------------------------------------- display states

def _configuration(model):
    config = model.doc.GetActiveConfiguration()
    if config is None:
        raise FeatureError(f"{model.doc.GetTitle()} has no active configuration")
    return config


def display_states(model):
    """Display states of the active configuration, the active one first."""
    return list(_configuration(model).GetDisplayStates() or [])


def active_display_state(model):
    """Name of the active display state."""
    states = display_states(model)
    return states[0] if states else None


def add_display_state(model, name, *, activate=True):
    """Create a display state (a copy of the active one) in the active configuration; activate=False
    goes back to the one active before. Returns the name."""
    if not name or not isinstance(name, str):
        raise ValueError("a display state needs a name")
    if name in display_states(model):
        raise ValueError(f"display state {name!r} exists")
    before = active_display_state(model)
    if not _configuration(model).CreateDisplayState(name) or name not in display_states(model):
        raise FeatureError(f"creating display state {name!r} failed")
    if not activate:
        activate_display_state(model, before)
    return name


def activate_display_state(model, name):
    """Make a display state of the active configuration the active one."""
    _known_state(model, name)
    if active_display_state(model) != name:
        _configuration(model).ApplyDisplayState(name)
        if active_display_state(model) != name:
            raise FeatureError(f"activating display state {name!r} failed")
    return name


def rename_display_state(model, old, new):
    """Rename a display state."""
    _known_state(model, old)
    if new in display_states(model):
        raise ValueError(f"display state {new!r} exists")
    if not _configuration(model).RenameDisplayState(old, new) or new not in display_states(model):
        raise FeatureError(f"renaming display state {old!r} failed")
    return new


def delete_display_state(model, name):
    """Delete a display state; the last one cannot go."""
    _known_state(model, name)
    if len(display_states(model)) == 1:
        raise FeatureError("the only display state cannot be deleted")
    if not _configuration(model).DeleteDisplayState(name) or name in display_states(model):
        raise FeatureError(f"deleting display state {name!r} failed")


class _visiting:
    """Context manager: visit(name) activates a display state; the active one is restored on exit."""

    def __init__(self, model):
        self.model = model

    def __enter__(self):
        self.start = active_display_state(self.model)
        return lambda name: activate_display_state(self.model, name)

    def __exit__(self, *exc):
        if active_display_state(self.model) != self.start:
            activate_display_state(self.model, self.start)
        return False


def _known_state(model, name):
    if name not in display_states(model):
        raise ValueError(f"no display state {name!r}; there are {display_states(model)}")


def _state_names(display_state):
    """Validate the display_state argument offline: None, 'all', a name or a list of names."""
    if display_state is None or display_state == "all":
        return display_state
    if not isinstance(display_state, (str, list, tuple)):
        raise ValueError(f"display_state must be None, 'all', a name or a list of names: {display_state!r}")
    names = [display_state] if isinstance(display_state, str) else list(display_state)
    if not names or not all(isinstance(n, str) and n for n in names):
        raise ValueError(f"display_state must be None, 'all', a name or a list of names: {display_state!r}")
    return names


def _display_state_arg(model, display_state):
    """(swDisplayStateOpts_e, names array or None) for the native display-state arguments."""
    names = _state_names(display_state)
    opts = _c.swDisplayStateOpts_e
    if names is None:
        return opts.swThisDisplayState, None
    if names == "all":
        return opts.swAllDisplayState, None
    for name in names:
        _known_state(model, name)
    from System import Array, String
    return opts.swSpecifyDisplayState, Array[String](names)


def _each_state(model, display_state):
    """The display states to visit one by one (activated in turn by the caller): the active one,
    all, or the names given."""
    names = _state_names(display_state)
    if names is None:
        return [active_display_state(model)]
    if names == "all":
        return display_states(model)
    for name in names:
        _known_state(model, name)
    return names


def activate(model):
    """Make the document the active window. Returns the model."""
    doc = _sw().ActivateDoc3(model.doc.GetTitle(), False,
                             _c.swRebuildOnActivation_e.swDontRebuildActiveDoc, 0)
    if doc is None:
        raise FeatureError(f"cannot activate {model.doc.GetTitle()}")
    return model


def close(model, *, save=False, discard=False):
    """Close the document. Unsaved changes raise FeatureError unless save=True (saved first; a
    never-saved document needs model.save(path)) or discard=True (changes are lost)."""
    if save and discard:
        raise ValueError("save and discard exclude each other")
    doc = model.doc
    if doc.GetSaveFlag():
        if save:
            model.save()
        elif not discard:
            raise FeatureError(f"{doc.GetTitle()} has unsaved changes: pass save=True or discard=True")
    title = doc.GetTitle()
    _sw().CloseDoc(title)
    if any(d.GetTitle() == title for d in _open_docs()):
        raise FeatureError(f"{title} did not close")


def _open_docs():
    d = _sw().GetFirstDocument()
    while d is not None:
        yield d
        d = d.GetNext()


# ---------------------------------------------------------------- units

def units(model):
    """'mm', 'cm', 'm', 'inch', or 'custom' (another unit system)."""
    value = model.doc.Extension.GetUserPreferenceInteger(_c.swUserPreferenceIntegerValue_e.swUnitSystem, 0)
    return _UNIT_NAMES.get(value, "custom")


def set_units(model, value):
    """Document unit system: 'mm' (MMGS), 'cm' (CGS), 'm' (MKS) or 'inch' (IPS). The API keeps SI."""
    if value not in UNITS:
        raise ValueError(f"unknown units {value!r} (use {', '.join(UNITS)})")
    ok = model.doc.Extension.SetUserPreferenceInteger(
        _c.swUserPreferenceIntegerValue_e.swUnitSystem, 0, UNITS[value])
    if not ok or units(model) != value:
        raise FeatureError(f"cannot set units {value!r}")


# ---------------------------------------------------------------- material

def materials(database=None):
    """Materials in the installed databases (read-only): [{'name', 'database', 'category',
    'density' (kg/m3 or None)}]. database: a database name such as 'SOLIDWORKS Materials'."""
    out = []
    for path in _sw().GetMaterialDatabases() or []:
        name = _database_name(path)
        if database is not None and name.lower() != database.lower():
            continue
        try:
            root = _ET.parse(path).getroot()
        except (OSError, _ET.ParseError):
            continue
        for category in root:
            if not category.tag.endswith("classification"):
                continue
            for mat in category:
                if not mat.tag.endswith("material"):
                    continue
                dens = next((p.get("value") for props in mat if props.tag.endswith("physicalproperties")
                             for p in props if p.tag.endswith("DENS")), None)
                out.append({"name": mat.get("name"), "database": name, "category": category.get("name"),
                            "density": float(dens) if dens else None})
    return out


def _database_name(path):
    """Database name with the file's own letter case (GetMaterialDatabases returns lower case)."""
    folder, file = os.path.split(path)
    try:
        file = next(f for f in os.listdir(folder) if f.lower() == file.lower())
    except (OSError, StopIteration):
        pass
    return os.path.splitext(file)[0]


def _configs(model, configuration):
    if configuration is None:
        return [model.active_configuration]
    if configuration == "all":
        return model.configurations()
    names = [configuration] if isinstance(configuration, str) else list(configuration)
    for name in names:
        if model.doc.GetConfigurationByName(name) is None:
            raise KeyError(name)
    return names


def _part(model):
    if not model.is_part:
        raise TypeError("material applies to a part document")


def material(model, configuration=None):
    """(name, database) of the part's material in a configuration (active by default), or None."""
    _part(model)
    name, database = model.doc.GetMaterialPropertyName2(configuration or model.active_configuration)
    return (name, database) if name else None


def set_material(model, name, *, database=None, configuration=None):
    """Assign a material by name (None removes it) in the active configuration, a named one, a list,
    or 'all'. database: e.g. 'SOLIDWORKS Materials' (default: the database that has the name, if only
    one does; otherwise the native search, which leaves out some databases). SOLIDWORKS
    ignores unknown names silently: the result is read back and an unknown name raises ValueError
    with every configuration's material restored."""
    _part(model)
    configs = _configs(model, configuration)
    target = database
    if name is not None and database is None:
        # An empty database name searches only some databases: names from 'SolidWorks DIN Materials'
        # such as '1.0503 (C45)' were refused. A name in exactly one database goes with that database.
        found = {m["database"] for m in materials() if m["name"] == name}
        if len(found) == 1:
            target = found.pop()
    before = {config: model.doc.GetMaterialPropertyName2(config) for config in configs}
    for config in configs:
        model.doc.SetMaterialPropertyName2(config, "" if name is None else target or "", name or "")
        got = model.doc.GetMaterialPropertyName2(config)
        if name is None:
            ok = not got[0]
        else:
            ok = got[0] == name and (target is None or got[1].lower() == target.lower())
        if not ok:
            for c, (old_name, old_db) in before.items():
                model.doc.SetMaterialPropertyName2(c, old_db, old_name)
            known = {m["name"].lower(): m["name"] for m in materials(database)}
            close_names = [known[k] for k in _difflib.get_close_matches((name or "").lower(), known, 5, 0.6)]
            hint = f" (similar: {', '.join(close_names)})" if close_names else " (see Model.materials())"
            raise ValueError(f"unknown material {name!r}{' in ' + database if database else ''}{hint}")
    model.rebuild()
