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


def import_file(path, *, interconnect=False):
    """Open a neutral CAD file (STEP, IGES, Parasolid, ACIS, ...) as a new, unsaved SOLIDWORKS
    document; save it with model.save(path). interconnect=False (default) turns 3D Interconnect off
    for the load, so the geometry becomes plain imported bodies (an 'Imported' feature, editable
    with SOLIDWORKS tools); True keeps whatever the user preference does (with 3D Interconnect on,
    a feature linked to the source file). The preference is restored afterwards.
    Raises FileNotFoundError, ValueError for SOLIDWORKS documents (use open_doc), or FeatureError
    with the native load errors."""
    path = os.path.abspath(path)            # LoadFile4 refuses forward slashes
    if os.path.splitext(path)[1].lower() in _TYPES:
        raise ValueError(f"{os.path.basename(path)} is a SOLIDWORKS document: use open_doc")
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    sw = _sw()
    toggle = _c.swUserPreferenceToggle_e.swMultiCAD_Enable3DInterconnect
    before = sw.GetUserPreferenceToggle(toggle)
    try:
        if not interconnect and before:
            sw.SetUserPreferenceToggle(toggle, False)
        doc, errors = sw.LoadFile4(path, "r", None, 0)
    finally:
        if sw.GetUserPreferenceToggle(toggle) != before:
            sw.SetUserPreferenceToggle(toggle, before)
    if doc is None:
        reasons = [k for k, v in _LOAD_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"import {os.path.basename(path)} failed: {', '.join(reasons)}")
    from swpy.model import Model
    return Model(doc)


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
