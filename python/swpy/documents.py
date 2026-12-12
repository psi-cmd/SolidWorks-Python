"""Documents: create, open, activate and close; units; material. Used through `Model`.

    part = Model.new_part(units="mm")
    part.material = "Plain Carbon Steel"      # mass and density follow the material
    other = Model.open(r"C:\\work\\bracket.SLDPRT")
    other.close()                             # refuses unsaved changes (save=True or discard=True)
"""
import difflib as _difflib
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


def save_imported(model, path, *, folder=None):
    """Save an imported document. An assembly's components only exist in memory after an import
    (their paths point into the SOLIDWORKS installation), and saving the assembly alone leaves them
    there: each one without a file on disk is saved first into `folder` (default: the assembly's
    folder) under its own name, deepest first, then the assembly as `path`. A part is just saved.
    Returns the paths written, the document's last."""
    path = os.path.abspath(path)
    folder = os.path.abspath(folder) if folder else os.path.dirname(path)
    written = []
    if "IAssemblyDoc" in model.doc.interfaces:
        from swpy import assembly
        from swpy.model import Model
        pending, seen = [], set()
        for comp in assembly.components(model, False):
            doc = comp.GetModelDoc2()
            if doc is None or os.path.isfile(comp.GetPathName()) or doc.GetTitle() in seen:
                continue
            seen.add(doc.GetTitle())
            pending.append((comp.Name2.count("/"), "IAssemblyDoc" in doc.interfaces, comp, doc))
        pending.sort(key=lambda item: (-item[0], item[1]))     # deepest first, parts before assemblies
        os.makedirs(folder, exist_ok=True)
        for _, is_assembly, comp, doc in pending:
            name = os.path.splitext(os.path.basename(comp.GetPathName()) or doc.GetTitle())[0]
            target = os.path.join(folder, name + (".SLDASM" if is_assembly else ".SLDPRT"))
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


def color(model, component=None):
    """(r, g, b) in 0..1 of a part, or of an assembly component's own colour; None if not set."""
    values = list(_color_target(model, component).MaterialPropertyValues or [])
    return tuple(values[:3]) if len(values) >= 3 and min(values[:3]) >= 0 else None


def set_color(model, rgb, *, component=None):
    """Colour a part (the document's colour) or, with component= (IComponent2 or name), one
    component in an assembly without touching its part. rgb: three numbers in 0..1. The lighting
    values already there are kept. SOLIDWORKS truncates each channel to 8 bits: returns the colour read back."""
    rgb = [float(v) for v in rgb]
    if len(rgb) != 3 or not all(0.0 <= v <= 1.0 for v in rgb):
        raise ValueError(f"rgb needs three numbers in 0..1, got {rgb!r}")
    from System import Array, Double
    target = _color_target(model, component)
    values = list(target.MaterialPropertyValues or [])
    lighting = values[3:9] if len(values) >= 9 else list(_LIGHTING)
    target.MaterialPropertyValues = Array[Double](rgb + lighting)
    got = color(model, component)
    if got is None or max(abs(g - v) for g, v in zip(got, rgb)) > 1 / 255 + 1e-9:   # channels are truncated to 8 bits
        raise FeatureError(f"colour {rgb} not taken (read back {got})")
    return got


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


def set_appearance(model, appearance, *, on=None):
    """Apply an appearance: a library name ('polished brass', or 'metal/brass/polished brass' when a
    short name is ambiguous) or a .p2m path. on: None (the whole part), a component or its name (in
    an assembly, the part file is untouched), or a body, face or feature. Returns the .p2m path."""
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
    material = ext.CreateRenderMaterial(file)
    if material is None:
        raise FeatureError(f"SOLIDWORKS cannot read the appearance {file}")
    if not material.AddEntity(on):
        raise FeatureError(f"the appearance cannot go on {on!r}")
    state = _c.swDisplayStateOpts_e.swThisDisplayState
    ok = ext.AddDisplayStateSpecificRenderMaterial(material, state, None)
    if not (ok[0] if isinstance(ok, tuple) else ok):
        raise FeatureError(f"adding the appearance {os.path.basename(file)} failed")
    return file


def appearances(model):
    """Appearances applied in the active display state: [{'file', 'entities'}]."""
    state = _c.swDisplayStateOpts_e.swThisDisplayState
    return [{"file": m.FileName, "entities": m.GetEntitiesCount()}
            for m in model.doc.Extension.GetRenderMaterials2(state, None) or []]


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
