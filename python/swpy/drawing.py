"""Drawings and file export. Used through `Model` methods.

    drawing = model.create_drawing()              # standard 3 views of a saved part/assembly
    drawing.export(r"C:\\out\\bracket.pdf")       # all sheets
    model.export(r"C:\\out\\bracket.step")        # format from the extension
"""
import math
import os

from swpy import swconst as _c
from swpy.build import FeatureError

_SAVE_ERRORS = _c.swFileSaveError_e.items()
_SAVE_WARNINGS = {k.replace("swFileSaveWarning_", ""): v for k, v in _c.swFileSaveWarning_e.items().items()}


class SaveWarning(UserWarning):
    """A save or export that worked but SOLIDWORKS warned about (e.g. RebuildError: the model has
    rebuild errors, the file holds the last good geometry)."""


def _warned(what, warnings, on_warning):
    """Report native save warnings: on_warning "warn" (SaveWarning), "raise" (FeatureError) or "ignore".
    Returns the warning names."""
    names = [k for k, v in _SAVE_WARNINGS.items() if warnings & v] or ([str(warnings)] if warnings else [])
    if names and on_warning != "ignore":
        text = f"{what}: SOLIDWORKS warned {', '.join(names)}"
        if on_warning == "raise":
            raise FeatureError(text)
        import warnings as _w
        _w.warn(text, SaveWarning, stacklevel=3)
    return names


_ON_WARNING = ("warn", "raise", "ignore")
_STL_UNITS = {"mm": 0, "cm": 1, "m": 2, "inch": 3}
_STL_QUALITY = {"coarse": 1, "fine": 2}


def _export_preferences(path, options):
    """[(get, set, value)] for the format options of an export; they are SOLIDWORKS application
    settings, set only for the export and restored after it."""
    I, T = _c.swUserPreferenceIntegerValue_e, _c.swUserPreferenceToggle_e
    ext = os.path.splitext(path)[1].lower()

    def sw():
        from swpy import _host
        return _host._sw
    options = dict(options or {})
    prefs = []

    def integer(pref, value):
        prefs.append((lambda: sw().GetUserPreferenceIntegerValue(pref), lambda v: sw().SetUserPreferenceIntegerValue(pref, v), value))

    def toggle(pref, value):
        prefs.append((lambda: sw().GetUserPreferenceToggle(pref), lambda v: sw().SetUserPreferenceToggle(pref, v), bool(value)))

    if ext in (".step", ".stp"):
        if "ap" in options:
            # 242 is accepted by the setting but the file is still written as AP203 (B54)
            if options["ap"] not in (203, 214):
                raise ValueError("STEP ap must be 203 or 214")
            integer(I.swStepAP, options.pop("ap"))
    elif ext == ".stl":
        if "binary" in options:
            toggle(T.swSTLBinaryFormat, options.pop("binary"))
        if "units" in options:
            if options["units"] not in _STL_UNITS:
                raise ValueError(f"STL units must be one of {sorted(_STL_UNITS)}")
            integer(I.swExportStlUnits, _STL_UNITS[options.pop("units")])
        if "quality" in options:
            if options["quality"] not in _STL_QUALITY:
                raise ValueError(f"STL quality must be one of {sorted(_STL_QUALITY)}")
            integer(I.swSTLQuality, _STL_QUALITY[options.pop("quality")])
    if options:
        raise ValueError(f"export options {sorted(options)} are not supported for {ext or 'this format'} "
                         "(STEP: ap; STL: binary, units, quality; images: references, fit)")
    return prefs




def _drawing(model):
    if "IDrawingDoc" not in model.doc.interfaces:
        raise TypeError(f"{model!r} is not a drawing")
    return model.doc.as_("IDrawingDoc")


def _install_dir(sw):
    path = sw.GetExecutablePath()              # the installation folder (older versions: the exe)
    return path if os.path.isdir(path) else os.path.dirname(path)


def drawing_templates():
    """Drawing templates (.drwdot) in the SOLIDWORKS template folders and the installation's standard
    ones: {name: path}, e.g. 'gb', 'iso', 'ansi'."""
    from swpy import _host
    sw = _host._sw
    roots = (sw.GetUserPreferenceStringValue(_c.swUserPreferenceStringValue_e.swFileLocationsDocumentTemplates)
             or "").split(";")
    roots.append(os.path.join(_install_dir(sw), "data", "templates"))
    out = {}
    for root in roots:
        if root and os.path.isdir(root):
            for f in sorted(os.listdir(root)):
                if f.lower().endswith(".drwdot") and not f.startswith("~$"):
                    out.setdefault(f[:-7], os.path.join(root, f))
    return out


def _template(template):
    if os.path.isfile(template):
        return template
    found = {k.lower(): v for k, v in drawing_templates().items()}
    if template.lower() not in found:
        raise ValueError(f"no drawing template {template!r} (see swpy.drawing.drawing_templates())")
    return found[template.lower()]


_UNITS = {"mm": _c.swUnitSystem_e.swUnitSystem_MMGS, "inch": _c.swUnitSystem_e.swUnitSystem_IPS,
          "cm": _c.swUnitSystem_e.swUnitSystem_CGS, "m": _c.swUnitSystem_e.swUnitSystem_MKS}


def create_drawing(model, template=None, views="standard", *, units=None):
    """New drawing of this (saved) part or assembly. template: a .drwdot path or a name from
    `drawing_templates()` ('gb', 'iso' ...: the standard's drafting settings). units: 'mm', 'cm', 'm' or
    'inch' for the drawing's dimensions (default: the template's; the installed standard templates use
    inches). views: 'standard' (front/top/right, third angle),
    'first_angle', a list of named views like ['*Front', '*Isometric'], or None. Returns a Model."""
    from swpy import _host
    from swpy.model import Model
    path = model.doc.GetPathName()
    if not path:
        raise FeatureError("save the model before creating a drawing of it")
    sw = _host._sw
    template = _template(template) if template else sw.GetUserPreferenceStringValue(
        _c.swUserPreferenceStringValue_e.swDefaultTemplateDrawing)
    doc = sw.NewDocument(template, 0, 0, 0)
    if doc is None:
        raise FeatureError(f"cannot create a drawing from template {template!r}")
    drawing = Model(doc)
    if units is not None:
        if units not in _UNITS:
            sw.CloseDoc(doc.GetTitle())
            raise ValueError(f"unknown units {units!r} (use {', '.join(_UNITS)})")
        doc.SetUserPreferenceIntegerValue(_c.swUserPreferenceIntegerValue_e.swUnitSystem, _UNITS[units])
    drw = _drawing(drawing)
    if views == "standard":
        ok = drw.Create3rdAngleViews2(path)
    elif views == "first_angle":
        ok = drw.Create1stAngleViews2(path)
    elif views:
        ok = all(add_view(drawing, path, name, (0.1 + 0.12 * i, 0.15)) for i, name in enumerate(views))
    else:
        ok = True
    if not ok:
        raise FeatureError(f"creating drawing views of {os.path.basename(path)} failed")
    return drawing


def _scale_pair(scale):
    """A view scale as (numerator, denominator): a pair such as (1, 1.5) is kept as given, a number
    becomes its nearest small fraction (2/3 -> (2, 3))."""
    if isinstance(scale, (tuple, list)):
        if len(scale) != 2:
            raise ValueError("a view scale pair is (numerator, denominator)")
        num, den = (float(v) for v in scale)
    else:
        num, den = _ratio(float(scale)) if scale > 0 else (float(scale), 1.0)
    if num <= 0 or den <= 0:
        raise ValueError("view scale must be positive")
    return num, den


def add_view(model, model_path, view="*Front", at=(0.1, 0.1), *, scale=None, config=None):
    """Insert a named model view ('*Front', '*Top', '*Isometric' ...) at a sheet position (m).
    scale: the view's own scale, a number (2/3) or a pair (1, 1.5); the view label shows it as the
    ratio ('1:1.5', '2:3'), not as a decimal. Default: the sheet scale."""
    if scale is not None:
        scale = _scale_pair(scale)
    sheet = _drawing(model).GetCurrentSheet()
    kept = list(sheet.GetProperties2())[2:4]
    v = _drawing(model).CreateDrawViewFromModelView3(model_path, view, at[0], at[1], 0)
    if v is None:
        raise FeatureError(f"inserting view {view!r} failed")
    # With "automatically scale new drawing views" on, the first view rescales the sheet (1:1.5
    # became 1:2); the sheet keeps the scale it was given.
    if list(sheet.GetProperties2())[2:4] != kept:
        if not sheet.SetScale(kept[0], kept[1], True, False):
            raise FeatureError(f"restoring the sheet scale {kept[0]:g}:{kept[1]:g} failed")
        if scale is None:                      # the view had been given the rescaled sheet's scale
            v.UseSheetScale = True
    if config is not None:
        v.ReferencedConfiguration = config
        if v.ReferencedConfiguration != config:
            raise FeatureError(f"view configuration {config!r} unavailable")
    if scale is not None:
        from System import Array, Double
        v.UseSheetScale = False
        v.ScaleRatio = Array[Double](list(scale))
        if [round(x, 9) for x in v.ScaleRatio] != [round(x, 9) for x in scale]:
            raise FeatureError(f"setting view scale {scale[0]:g}:{scale[1]:g} failed")
    return v


def add_sheet(model, name, size, *, scale=(1,1), first_angle=False, template=None):
    """Create a custom-size sheet with an optional sheet format: a .slddrt path or a name from
    `sheet_formats()` such as 'a3 - gb'."""
    drw = _drawing(model)
    if not name or name in sheets(model) or any(v<=0 for v in (*size,*scale)):
        raise ValueError("unique sheet name, positive dimensions and scale required")
    num, den = (float(v) for v in scale)
    if template and not os.path.isfile(template):
        formats = sheet_formats()
        if template not in formats:
            raise ValueError(f"no sheet format {template!r} (see swpy.drawing.sheet_formats())")
        template = formats[template]
    if not drw.NewSheet3(name,12,12 if template else 13,num,den,first_angle,
                         template or "",*size,""):
        raise FeatureError(f"creating sheet {name!r} failed")
    sheet = activate_sheet(model,name)
    # NewSheet3 rounds the scale to whole numbers (1:1.5 became 1:2); SetScale keeps it.
    if list(sheet.GetProperties2())[2:4] != [num, den] and not sheet.SetScale(num, den, False, False):
        raise FeatureError(f"setting the scale {num:g}:{den:g} of sheet {name!r} failed")
    return sheet


def delete_sheet(model, name):
    """Delete a sheet of the drawing (not the only one)."""
    names = sheets(model)
    if name not in names:
        raise ValueError(f"no sheet {name!r} (sheets: {names})")
    if len(names) == 1:
        raise ValueError("a drawing keeps at least one sheet")
    model.doc.ClearSelection2(True)
    # EditDelete leaves a selected sheet in place; DeleteSelection2 removes it.
    if not (model.doc.Extension.SelectByID2(name, "SHEET", 0, 0, 0, False, 0, None, 0)
            and model.doc.Extension.DeleteSelection2(0)) or name in sheets(model):
        raise FeatureError(f"deleting sheet {name!r} failed")


def activate_sheet(model,name):
    drw = _drawing(model)
    if not drw.ActivateSheet(name):
        raise FeatureError(f"activating sheet {name!r} failed")
    return drw.GetCurrentSheet()


def sheets(model):
    """Sheet names of a drawing."""
    return list(_drawing(model).GetSheetNames() or [])


def views(model):
    """Drawing views (IView) of the active sheet, without the sheet itself."""
    view = _drawing(model).GetFirstView()          # the sheet
    out = []
    view = view.GetNextView() if view is not None else None
    while view is not None:
        out.append(view)
        view = view.GetNextView()
    return out


_IMAGES = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")


def export(model, path, all_sheets=True, *, sheets=None, options=None, on_warning="warn"):
    """Save a copy in the format given by the extension (.step .x_t .igs .stl .pdf .dxf .dwg .png .jpg
    .3mf .sldprt ...). Drawings export all sheets to PDF by default. Returns the path.

    options (format settings, set for this export only): STEP {"ap": 203 or 214}; STL {"binary":
    bool, "units": "mm"/"cm"/"m"/"inch", "quality": "coarse"/"fine"}. Native warnings (e.g. a model
    with rebuild errors exports its last good geometry) go out as SaveWarning; on_warning="raise"
    makes them a FeatureError, "ignore" drops them. Images (.jpg .png .bmp .tif) are the document's
    window as it is shown: the document is brought to the front and redrawn first (one behind another
    document saved as an empty background), the previously active document comes back afterwards.
    Image options: {"references": False} hides planes, axes, sketches, curves and the like for the image
    (the document's own setting comes back afterwards); {"fit": True} zooms to the solid and surface
    bodies (the components of an assembly) first - zoom to fit counts hidden planes and sketches too and
    left a small part in a corner of the image (competition 13)."""
    if on_warning not in _ON_WARNING:
        raise ValueError(f"on_warning must be one of {_ON_WARNING}")
    path = os.path.abspath(path)
    image = os.path.splitext(path)[1].lower() in _IMAGES
    options = dict(options or {})
    shown = {k: options.pop(k) for k in ("references", "fit") if image and k in options}
    prefs = _export_preferences(path, options)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = None
    if sheets is not None and (not path.lower().endswith(".pdf") or not model.is_drawing):
        raise ValueError("specified sheets require a drawing PDF export")
    if path.lower().endswith(".pdf") and "IDrawingDoc" in model.doc.interfaces:
        from swpy import _host
        data = _host._sw.GetExportFileData(_c.swExportDataFileType_e.swExportPdfData)
        which = _c.swExportDataSheetsToExport_e
        if sheets is not None:
            names = [sheets] if isinstance(sheets,str) else list(sheets)
        else:
            names = model.sheets() if all_sheets else [_drawing(model).GetCurrentSheet().GetName()]
        if not names or any(name not in model.sheets() for name in names):
            raise ValueError("unknown or empty PDF sheet selection")
        # Native all/current modes return False with None despite exporting.
        # Explicit names have an unambiguous success result for every mode.
        if not data.SetSheets(which.swExportData_ExportSpecifiedSheets,names):
            raise FeatureError("PDF sheet selection failed")
    flags = _c.swSaveAsOptions_e.swSaveAsOptions_Silent | _c.swSaveAsOptions_e.swSaveAsOptions_Copy
    previous = [get() for get, _, _ in prefs]
    restore = hide = None
    if image:
        # An image is the document's window: a document behind another one saved as background only
        # (competition 13 batch screenshots). Bring it to the front and draw it first.
        sw = _sw()
        active = sw.ActiveDoc
        if active is None or active.GetTitle() != model.doc.GetTitle():
            restore = active
            model.doc.Visible = True
            sw.ActivateDoc3(model.doc.GetTitle(), False, 0, 0)
        if shown.get("references", True) is False:
            hide = model.doc.GetUserPreferenceToggle(_c.swUserPreferenceToggle_e.swViewDisplayHideAllTypes)
            model.doc.SetUserPreferenceToggle(_c.swUserPreferenceToggle_e.swViewDisplayHideAllTypes, True)
        if shown.get("fit"):
            _zoom_to_bodies(model)
        model.doc.GraphicsRedraw2()
    try:
        for _, set_, value in prefs:
            set_(value)
        ok, errors, warnings = model.doc.Extension.SaveAs(path, _c.swSaveAsVersion_e.swSaveAsCurrentVersion,
                                                          flags, data, 0, 0)
    finally:
        for (_, set_, _), value in zip(prefs, previous):
            set_(value)
        if hide is not None:
            model.doc.SetUserPreferenceToggle(_c.swUserPreferenceToggle_e.swViewDisplayHideAllTypes, hide)
        if restore is not None:
            _sw().ActivateDoc3(restore.GetTitle(), False, 0, 0)
    if not ok:
        reasons = [k for k, v in _SAVE_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"export to {os.path.basename(path)} failed: {', '.join(reasons)}")
    _warned(f"export to {os.path.basename(path)}", warnings, on_warning)
    return path


def _zoom_to_bodies(model):
    """Zoom to the bodies of a part, the shown components of an assembly; anything else to fit."""
    doc = model.doc
    doc.ViewZoomtofit2()
    doc.ClearSelection2(True)
    if "IAssemblyDoc" in doc.interfaces:
        items = [c for c in (doc.as_("IAssemblyDoc").GetComponents(True) or [])
                 if not c.IsSuppressed() and not c.IsHidden(True)]
        picked = [c.Select4(i > 0, None, False) for i, c in enumerate(items)]
    elif "IPartDoc" in doc.interfaces:
        items = list(doc.as_("IPartDoc").GetBodies2(_c.swBodyType_e.swAllBodies, True) or [])
        picked = [b.Select2(i > 0, None) for i, b in enumerate(items)]
    else:
        items = picked = []
    if items and all(picked):
        doc.ViewZoomToSelection()
    doc.ClearSelection2(True)


def save(model, path=None, *, on_warning="warn", references=False):
    """Save the document (to path: save as, the document then refers to that file). Returns the path.
    references=True also saves the changed documents it references (an assembly's parts).
    Native warnings (e.g. RebuildError) are reported as for export()."""
    if on_warning not in _ON_WARNING:
        raise ValueError(f"on_warning must be one of {_ON_WARNING}")
    options = _c.swSaveAsOptions_e.swSaveAsOptions_Silent
    if references:
        options |= _c.swSaveAsOptions_e.swSaveAsOptions_SaveReferenced
    if path:
        path = os.path.abspath(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ok, errors, warnings = model.doc.Extension.SaveAs(path, _c.swSaveAsVersion_e.swSaveAsCurrentVersion, options, None, 0, 0)
    else:
        if not model.doc.GetPathName():
            raise FeatureError("the document was never saved: pass a path")
        ok, errors, warnings = model.doc.Save3(options, 0, 0)
    if not ok:
        reasons = [k for k, v in _SAVE_ERRORS.items() if errors & v] or [str(errors)]
        hint = ("; a referenced document changed (e.g. a renamed component file): save it first or use "
                "save(references=True)") if errors & _c.swFileSaveError_e.swFileSaveRequiresSavingReferences else ""
        raise FeatureError(f"save failed: {', '.join(reasons)}{hint}")
    _warned(f"save of {model.doc.GetTitle()}", warnings, on_warning)
    return model.doc.GetPathName()


# ---------------------------------------------------------------- annotation
# Geometry is given in model terms: points (x, y, z) in the coordinates of the view's model, lengths in m;
# a 2-tuple point is a sheet position (m). `at` is always a sheet position.

def _sw():
    from swpy import _host
    return _host._sw


def _activate(model):
    """Annotations go into the active document."""
    _sw().ActivateDoc3(model.doc.GetTitle(), False, 0, 0)


def to_sheet(view, point, component=None):
    """Sheet position (x, y) in m of a model point (x, y, z) shown in a drawing view; with `component`,
    a point in that component's part space (the geometry of a component's edges and faces is there).
    A 2-tuple is returned unchanged (already a sheet position)."""
    if len(point) == 2:
        return float(point[0]), float(point[1])
    if component is not None:
        from swpy.assembly import component_point
        point = component_point(component, point)
    p = _sw().GetMathUtility().CreatePoint([float(c) for c in point])
    x, y, _ = p.MultiplyTransform(view.ModelToViewTransform).ArrayData
    return x, y


def _outline(view):
    x0, y0, x1, y1 = view.GetOutline()
    return x0, y0, x1, y1


def _view_sketch(view, x, y):
    """Sketch coordinates in an active drawing view of a sheet position: the view sketch is at model
    scale, its origin on the model origin, turned with the view."""
    ox, oy, scale = view.GetXform()[:3]
    dx, dy = (x - ox) / scale, (y - oy) / scale
    a = -(view.Angle or 0.0)
    return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)


def _sketch_in_view(model, view, make):
    _activate(model)
    drw = _drawing(model)
    if not drw.ActivateView(view.Name):
        raise FeatureError(f"cannot activate view {view.Name!r}")
    model.doc.ClearSelection2(True)
    seg = make(model.doc.SketchManager)
    if seg is None or not seg.Select4(False, None):
        raise FeatureError(f"sketching in view {view.Name!r} failed")
    return seg


def axis_line(model, view, a, b, *, width=0.00025):
    """Axis (centre line, GB/T 4457.4 thin dash-dot) in `view` from sheet position `a` to `b`, drawn in
    the view's sketch so it moves with the view and can be dimensioned: `dimension(model, view, axis,
    edge)` measures from the axis, at model size. Returns the sketch segment."""
    if math.dist(a, b) < 1e-6:
        raise ValueError("an axis needs two different points")
    p, q = _view_sketch(view, *a), _view_sketch(view, *b)
    seg = _sketch_in_view(model, view, lambda sm: sm.CreateLine(p[0], p[1], 0, q[0], q[1], 0))
    doc = model.doc
    doc.SetLineStyle("CENTER")
    doc.SetLineWidthCustom(float(width))
    doc.SketchAddConstraints("sgFIXED")
    doc.ClearSelection2(True)
    return seg


def _delete(model, view):
    model.doc.ClearSelection2(True)
    if model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        model.doc.EditDelete()
    model.doc.ClearSelection2(True)


def _components_named(view, items):
    """Assembly components of the model shown in `view` for `items`: components, or names - a full
    name ('bolt-2'), or a name without the instance number for every instance ('bolt')."""
    doc = view.ReferencedDocument
    every = list(doc.GetComponents(False) or []) if doc is not None and doc.GetType() == 2 else []
    out = []
    for item in items:
        if not isinstance(item, str):
            out.append(item)
            continue
        found = [c for c in every if c.Name2.rsplit("/", 1)[-1] == item
                 or c.Name2.rsplit("/", 1)[-1].rsplit("-", 1)[0] == item]
        if not found:
            raise ValueError(f"no component {item!r} in the assembly of view {view.Name!r}")
        out += found
    return out


def section_view(model, view, line, at, label="A", *, flip=False, exclude=None, auto_hatch=True):
    """Full section of `view` cut along `line` = (p1, p2), two points the cut passes through (model points
    or sheet positions); the cut is extended across the whole view. Placed at sheet position `at` (lined
    up with the parent, as SOLIDWORKS does); `flip` looks the other way. `exclude`: assembly components
    (or their names, see `_components_named`) shown uncut, as drawing standards want shafts, pins and
    fasteners cut along their axis. Raises FeatureError, leaving no view behind, if the cut misses the
    model (nothing hatched). `auto_hatch` (default on, assemblies): SOLIDWORKS alternates the
    hatch direction between components so adjacent parts are told apart, as drawing standards require
    (the pattern still follows each material; the API cannot set a face hatch's pattern).
    Returns the section IView."""
    excluded = _components_named(view, exclude) if exclude else []
    (ax, ay), (bx, by) = to_sheet(view, line[0]), to_sheet(view, line[1])
    dx, dy = bx - ax, by - ay
    n = (dx * dx + dy * dy) ** 0.5
    if n < 1e-9:
        raise ValueError("the section line needs two different points")
    x0, y0, x1, y1 = _outline(view)
    ux, uy = dx / n, dy / n
    # Where the endless line crosses the view outline, then 5 mm past it each way.
    lo, hi = -math.inf, math.inf
    for a, u, a0, a1 in ((ax, ux, x0, x1), (ay, uy, y0, y1)):
        if abs(u) < 1e-12:
            if not a0 <= a <= a1:
                raise FeatureError(f"the section line misses view {view.Name!r}")
            continue
        t0, t1 = sorted(((a0 - a) / u, (a1 - a) / u))
        lo, hi = max(lo, t0), min(hi, t1)
    if lo >= hi:
        raise FeatureError(f"the section line misses view {view.Name!r}")
    p = _view_sketch(view, ax + (lo - 0.005) * ux, ay + (lo - 0.005) * uy)
    q = _view_sketch(view, ax + (hi + 0.005) * ux, ay + (hi + 0.005) * uy)
    _sketch_in_view(model, view, lambda sm: sm.CreateLine(p[0], p[1], 0, q[0], q[1], 0))
    opts = _c.swCreateSectionViewAtOptions_e.swCreateSectionView_ChangeDirection if flip else 0
    sec = _drawing(model).CreateSectionViewAt5(at[0], at[1], 0, label, opts, None, 0)
    model.doc.ClearSelection2(True)
    if sec is None:
        raise FeatureError(f"section {label}-{label} of {view.Name!r} failed")
    if not sec.GetFaceHatchCount():
        _delete(model, sec)
        raise FeatureError(f"section {label}-{label} of {view.Name!r} cuts nothing: the line misses the model")
    if excluded:
        # CreateSectionViewAt5 ignores its ExcludedComponents argument; the section object takes them.
        from swpy.com import dispatch_array
        section = sec.GetSection()
        if not section.SetExcludedComponents(dispatch_array(excluded)) or \
                len(section.GetExcludedComponents() or []) != len(excluded):
            _delete(model, sec)
            raise FeatureError(f"section {label}-{label}: excluding {len(excluded)} components failed")
        model.doc.ForceRebuild3(False)
    if auto_hatch and view.GetVisibleComponents():
        section = sec.GetSection()
        section.SetAutoHatch(True)
        model.doc.ForceRebuild3(False)
        if not section.GetAutoHatch():
            raise FeatureError(f"section {label}-{label}: auto hatching was not accepted")
    return sec


def detail_view(model, view, center, radius, at, label="B", *, scale=None):
    """Detail of `view` inside a circle around `center` (model point or sheet position) with `radius`
    (m, model size), placed at `at`. scale: absolute view scale (default twice the parent's).
    Returns the detail IView."""
    if radius <= 0:
        raise ValueError("detail radius must be positive")
    scale = 2 * view.ScaleDecimal if scale is None else scale
    if scale <= 0:
        raise ValueError("detail scale must be positive")
    cx, cy = _view_sketch(view, *to_sheet(view, center))
    _sketch_in_view(model, view, lambda sm: sm.CreateCircleByRadius(cx, cy, 0, radius))
    num, den = _ratio(scale)
    det = _drawing(model).CreateDetailViewAt4(at[0], at[1], 0, _c.swDetViewStyle_e.swDetViewSTANDARD,
                                              num, den, label, 0, True, False, False, 5)
    model.doc.ClearSelection2(True)
    if det is None:
        raise FeatureError(f"detail {label} of {view.Name!r} failed")
    return det


def _ratio(scale):
    from fractions import Fraction
    f = Fraction(scale).limit_denominator(1000)
    return float(f.numerator), float(f.denominator)


_DIMENSION = {"smart": "AddDimension2", "horizontal": "AddHorizontalDimension2",
              "vertical": "AddVerticalDimension2", "diameter": "AddDiameterDimension2",
              "radius": "AddRadialDimension2", "angular": "AddDimension2", "chamfer": None}


def entity_component(entity):
    """The assembly component an edge, face or vertex of a drawing view belongs to (None in a part)."""
    try:
        return entity.as_("IEntity").GetComponent()
    except (AttributeError, TypeError):
        return None


def _entity_point(view, entity):
    """Sheet position of an edge's midpoint (circle: its centre), a vertex or a view-sketch line."""
    if "ISketchSegment" in getattr(entity, "interfaces", ()):
        p, q = entity.GetStartPoint2(), entity.GetEndPoint2()
        x, y = (p.X + q.X) / 2, (p.Y + q.Y) / 2
        ox, oy, scale = view.GetXform()[:3]
        a = view.Angle or 0.0
        return (ox + scale * (x * math.cos(a) - y * math.sin(a)),
                oy + scale * (x * math.sin(a) + y * math.cos(a)))
    comp = entity_component(entity)
    if hasattr(entity, "GetPoint"):
        return to_sheet(view, entity.GetPoint(), comp)
    curve = entity.GetCurve()
    if curve.IsCircle():
        return to_sheet(view, curve.CircleParams[:3], comp)
    lo, hi = curve.GetEndParams()[1:3]
    return to_sheet(view, curve.Evaluate2((lo + hi) / 2, 0)[:3], comp)


_GAP = 0.01        # first dimension line off the view outline (m, sheet)
_STEP = 0.008      # between stacked dimension lines


def _dimension_place(view, entities, kind):
    """Default text position: circles get a leader at 45 deg outside the circle; others go outside the
    view on the nearer side, beyond the dimensions already there."""
    x0, y0, x1, y1 = _outline(view)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    e = entities[0]
    if len(entities) == 1 and not hasattr(e, "GetPoint") and "ISketchSegment" not in getattr(e, "interfaces", ())             and e.GetCurve().IsCircle():
        cx, cy = _entity_point(view, e)
        r = e.GetCurve().CircleParams[6] * view.ScaleDecimal + _GAP
        sx, sy = (1 if cx >= mx else -1), (1 if cy >= my else -1)
        return cx + sx * r * 0.7071, cy + sy * r * 0.7071
    pts = [_entity_point(view, e) for e in entities]
    px, py = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    taken = [a.GetPosition()[:2] for a in _annotations(view, _c.swAnnotationType_e.swDisplayDimension)]
    if kind == "vertical" or (kind != "horizontal" and abs(px - mx) * (y1 - y0) > abs(py - my) * (x1 - x0)):
        if px >= mx:
            return max([x1 + _GAP] + [x + _STEP for x, _ in taken if x > x1]), py
        return min([x0 - _GAP] + [x - _STEP for x, _ in taken if x < x0]), py
    if py >= my:
        return px, max([y1 + _GAP] + [y + _STEP for _, y in taken if y > y1])
    return px, min([y0 - _GAP] + [y - _STEP for _, y in taken if y < y0])


def _line_sheet(view, edge):
    """End points of a straight edge on the sheet."""
    c = edge.GetCurve()
    if not c.IsLine():
        raise ValueError("angular and chamfer dimensions need straight edges")
    lo, hi = c.GetEndParams()[1:3]
    comp = entity_component(edge)
    return to_sheet(view, c.Evaluate2(lo, 0)[:3], comp), to_sheet(view, c.Evaluate2(hi, 0)[:3], comp)


def _angle_place(view, a, b, reach=0.015):
    """Text position for the angle the two segments form: on the bisector from their intersection
    towards both segments."""
    (p1, p2), (q1, q2) = _line_sheet(view, a), _line_sheet(view, b)
    d1 = (p2[0] - p1[0], p2[1] - p1[1])
    d2 = (q2[0] - q1[0], q2[1] - q1[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        raise ValueError("an angular dimension needs two edges that are not parallel")
    t = ((q1[0] - p1[0]) * d2[1] - (q1[1] - p1[1]) * d2[0]) / den
    x, y = p1[0] + t * d1[0], p1[1] + t * d1[1]
    u = []
    for s, e in ((p1, p2), (q1, q2)):
        m = ((s[0] + e[0]) / 2 - x, (s[1] + e[1]) / 2 - y)
        n = math.hypot(*m) or 1.0
        u.append((m[0] / n, m[1] / n))
    bx, by = u[0][0] + u[1][0], u[0][1] + u[1][1]
    n = math.hypot(bx, by) or 1.0
    return x + reach * bx / n, y + reach * by / n


def _chamfer_place(view, chamfer, reach=0.012):
    """Outside the chamfer edge, away from the view's centre."""
    (p1, p2) = _line_sheet(view, chamfer)
    x0, y0, x1, y1 = _outline(view)
    mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
    ox, oy = mx - (x0 + x1) / 2, my - (y0 + y1) / 2
    n = math.hypot(ox, oy) or 1.0
    return mx + reach * ox / n, my + reach * oy / n


def dimension(model, view, *entities, at=None, kind="smart"):
    """Dimension one or two entities shown in `view`: edges, faces or vertices of the view's model (e.g.
    `part.edges.radius(5*mm)`, or `view_edges(view)`). kind: 'smart' (what SOLIDWORKS picks: length,
    distance, radius of an arc), 'horizontal', 'vertical', 'diameter', 'radius', 'angular' (two straight
    edges; the angle they form towards `at`, default the angle between the segments themselves),
    'chamfer' (the chamfer edge, then the edge the angle is measured from: dimension 0 is the angle,
    dimension 1 the chamfer edge's length). at: text position
    on the sheet (default: circles get a 45 deg leader, others go outside the view beyond the
    dimensions already on that side). Returns the IDisplayDimension; `dimension_value(dd)` reads it
    in m or rad."""
    if kind not in _DIMENSION:
        raise ValueError(f"unknown dimension kind {kind!r} (use {', '.join(_DIMENSION)})")
    if kind in ("angular", "chamfer"):
        if len(entities) != 2:
            raise ValueError(f"a {kind} dimension needs two straight edges")
    elif not 1 <= len(entities) <= 2:
        raise ValueError("dimension needs one or two entities")
    _activate(model)
    if at is None:
        at = (_angle_place(view, *entities) if kind == "angular" else
              _chamfer_place(view, entities[0]) if kind == "chamfer" else
              _dimension_place(view, entities, kind))
    drw = _drawing(model)
    drw.ActivateView(view.Name)
    model.doc.ClearSelection2(True)
    for i, e in enumerate(entities):
        sketched = "ISketchSegment" in getattr(e, "interfaces", ())
        if not (e.Select4(i > 0, None) if sketched else view.SelectEntity(e, i > 0)):
            raise FeatureError(f"entity {i + 1} is not shown in view {view.Name!r}")
    if kind == "chamfer":
        dd = model.doc.Extension.AddSpecificDimension(at[0], at[1], 0, _c.swDimensionType_e.swChamferDimension, 0)
        dd = dd[0] if isinstance(dd, tuple) else dd
    else:
        dd = getattr(model.doc, _DIMENSION[kind])(at[0], at[1], 0)
    model.doc.ClearSelection2(True)
    if dd is None:
        raise FeatureError(f"{kind} dimension of the selected entities failed")
    want = {"angular": _c.swDimensionType_e.swAngularDimension,
            "chamfer": _c.swDimensionType_e.swChamferDimension}.get(kind)
    if want is not None and dd.Type2 != want:
        dd.GetAnnotation().Select3(False, None)
        model.doc.EditDelete()
        raise FeatureError(f"the edges gave no {kind} dimension (type {dd.Type2})")
    return dd


_TOLERANCES = {"none": _c.swTolType_e.swTolNONE, "basic": _c.swTolType_e.swTolBASIC,
               "bilateral": _c.swTolType_e.swTolBILAT, "limit": _c.swTolType_e.swTolLIMIT,
               "symmetric": _c.swTolType_e.swTolSYMMETRIC, "min": _c.swTolType_e.swTolMIN,
               "max": _c.swTolType_e.swTolMAX, "fit": _c.swTolType_e.swTolFIT,
               "fit_with_tolerance": _c.swTolType_e.swTolFITWITHTOL,
               "fit_tolerance_only": _c.swTolType_e.swTolFITTOLONLY}


def tolerance(display_dimension, kind="bilateral", lower=None, upper=None, *, hole_fit="", shaft_fit=""):
    """Tolerance of a drawing dimension. kind: 'bilateral' (lower, upper: signed deviations in m or rad,
    e.g. -0.02*mm, +0.05*mm), 'symmetric' (upper: the +- value), 'limit', 'min', 'max', 'basic', 'none',
    'fit' / 'fit_with_tolerance' / 'fit_tolerance_only' (hole_fit='H7' and/or shaft_fit='g6').
    Returns {"kind", "lower", "upper"} as SOLIDWORKS stores them."""
    if kind not in _TOLERANCES:
        raise ValueError(f"unknown tolerance kind {kind!r} (use {', '.join(_TOLERANCES)})")
    if kind == "symmetric":
        if upper is None or upper <= 0:
            raise ValueError("a symmetric tolerance needs upper > 0")
        lower = -upper
    if kind in ("bilateral", "limit", "fit_with_tolerance"):
        if lower is None or upper is None or lower > upper:
            raise ValueError(f"a {kind} tolerance needs lower <= upper")
    if kind.startswith("fit") and not (hole_fit or shaft_fit):
        raise ValueError("a fit tolerance needs hole_fit and/or shaft_fit")
    for v in (lower, upper):
        if v is not None and not math.isfinite(v):
            raise ValueError("tolerance values must be finite")
    t = display_dimension.GetDimension2(0).Tolerance
    t.Type = _TOLERANCES[kind]
    if kind.startswith("fit") and not t.SetFitValues(hole_fit, shaft_fit):
        raise FeatureError(f"SOLIDWORKS refused the fit {hole_fit!r}/{shaft_fit!r}")
    if lower is not None or upper is not None:
        # SetValues2 returns False on drawing dimensions; SetValues applies
        if not t.SetValues(float(lower or 0.0), float(upper or 0.0)):
            raise FeatureError("SOLIDWORKS refused the tolerance values")
    return {"kind": kind, "lower": t.GetMinValue(), "upper": t.GetMaxValue()}


def dimension_value(display_dimension):
    """Value of a drawing dimension in SI units (m, rad), whatever the drawing's units."""
    return display_dimension.GetDimension2(0).SystemValue


def show_exploded(view, shown=True):
    """Show an assembly drawing view exploded (the model configuration's exploded view) or
    collapsed."""
    view.ShowExploded(bool(shown))
    if bool(view.IsExploded()) != bool(shown):
        raise FeatureError(f"the view {view.Name} did not {'explode' if shown else 'collapse'} "
                           "(does its configuration have an exploded view?)")
    return view


def view_edges(view, component=None):
    """Edges visible in a drawing view, as an `Edges` query. In an assembly view: of every visible
    component, or of `component` only (the native call with no component misses most of them); their
    geometry is in part space - map points with `to_sheet(view, p, entity_component(edge))`.
    component: an assembly component or its name ('06-1'). A section view shows its own copies of the
    components ('Draw2-SectionAssembly-1-1/asm-1/06-1'): the assembly's component gave it no edges
    (competition 13), the copy of that name is used."""
    from swpy.model import Edges
    kind = _c.swViewEntityType_e.swViewEntityType_Edge
    shown = list(view.GetVisibleComponents() or [])
    if component is None:
        comps = shown
    else:
        name = component if isinstance(component, str) else component.Name2
        comps = [c for c in shown if c.Name2 == name or c.Name2.endswith("/" + name)]
        if not comps:
            comps = [] if isinstance(component, str) else [component]
        if not comps:
            return Edges([])
    if not comps:
        return Edges(view.GetVisibleEntities2(None, kind) or [])
    return Edges([e for c in comps for e in (view.GetVisibleEntities2(c, kind) or [])])


_MODEL_ITEMS = {"dimensions": _c.swInsertAnnotation_e.swInsertDimensionsMarkedForDrawing,
                "all_dimensions": _c.swInsertAnnotation_e.swInsertDimensions,
                "notes": _c.swInsertAnnotation_e.swInsertNotes,
                "cosmetic_threads": _c.swInsertAnnotation_e.swInsertCThreads,
                "hole_callouts": _c.swInsertAnnotation_e.swInsertholeCallout}


def model_items(model, view=None, kinds=("dimensions",)):
    """Insert the model's annotations into `view` (default: all views): kinds from 'dimensions' (those
    marked for drawings - feature dimensions are), 'all_dimensions', 'notes', 'cosmetic_threads',
    'hole_callouts'. A dimension SOLIDWORKS puts into several views is kept in the first only.
    Returns the inserted annotations (IAnnotation)."""
    bad = [k for k in kinds if k not in _MODEL_ITEMS]
    if bad or not kinds:
        raise ValueError(f"unknown model item kinds {bad} (use {', '.join(_MODEL_ITEMS)})")
    types = 0
    for k in kinds:
        types |= _MODEL_ITEMS[k]
    _activate(model)
    model.doc.ClearSelection2(True)
    if view is not None and not model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        raise FeatureError(f"cannot select view {view.Name!r}")
    items = _drawing(model).InsertModelAnnotations3(_c.swImportModelItemsSource_e.swImportModelItemsFromEntireModel,
                                                    types, view is None, False, False, False)
    model.doc.ClearSelection2(True)
    kept, seen, extra = [], set(), []
    for a in items or []:
        if a.GetType() == _c.swAnnotationType_e.swDisplayDimension:
            name = a.GetSpecificAnnotation().GetDimension2(0).FullName
            if name in seen:
                extra.append(a)
                continue
            seen.add(name)
        kept.append(a)
    if extra:
        for i, a in enumerate(extra):
            a.Select3(i > 0, None)
        model.doc.EditDelete()
        model.doc.ClearSelection2(True)
    return kept


def _sheet_mode(model):
    drw = _drawing(model)
    drw.ActivateSheet(drw.GetCurrentSheet().GetName())   # leaves any active view


def _cjk(text):
    return any("⺀" <= ch <= "鿿" or "豈" <= ch <= "﫿" or "＀" <= ch <= "￯"
               for ch in text)


def note(model, text, at, *, view=None, font=None):
    """A note (lines separated by '\\n') at sheet position `at`, on the sheet or attached to `view`.
    font: typeface name; default the document's, but FangSong for text with Chinese characters (the
    default Century Gothic draws no line that starts with one). Returns the INote."""
    _activate(model)
    if view is not None:
        _drawing(model).ActivateView(view.Name)
    else:
        _sheet_mode(model)
    model.doc.ClearSelection2(True)
    n = model.doc.InsertNote(text)
    if n is None:
        raise FeatureError("inserting the note failed")
    ann = n.GetAnnotation()
    if not ann.SetPosition2(at[0], at[1], 0):
        raise FeatureError("positioning the note failed")
    font = font or ("FangSong" if _cjk(text) else None)
    if font:
        tf = ann.GetTextFormat(0)
        tf.TypeFaceName = font
        if not ann.SetTextFormat(0, False, tf):
            raise FeatureError(f"setting the note font {font!r} failed")
    model.doc.ClearSelection2(True)
    return n


def requirements(model, items, at, title="技术要求", *, font=None):
    """Numbered technical-requirement note: the title, then '1. ...', '2. ...'. Returns the INote."""
    items = [items] if isinstance(items, str) else list(items)
    if not items:
        raise ValueError("no requirements given")
    lines = ([title] if title else []) + [f"{i}. {s}" for i, s in enumerate(items, 1)]
    return note(model, "\n".join(lines), at, font=font)


def _annotations(view, kind):
    return [a for a in (view.GetAnnotations() or []) if a.GetType() == kind]


def center_marks(model, view, *, holes=True, fillets=False, slots=False):
    """Centre marks on the view's holes (and fillet arcs, slots). Marks SOLIDWORKS added on its own when
    the view was made are replaced, so every mark appears once. Returns the centre-mark annotations."""
    kinds = _c.swAutoInsertCenterMarkTypes_e
    types = (kinds.swAutoInsertCenterMarkType_Hole if holes else 0) \
        | (kinds.swAutoInsertCenterMarkType_Fillets if fillets else 0) \
        | (kinds.swAutoInsertCenterMarkType_Slots if slots else 0)
    if not types:
        raise ValueError("choose holes, fillets or slots")
    mark = _c.swAnnotationType_e.swCenterMarkSym
    _activate(model)
    old = _annotations(view, mark)
    if old:
        model.doc.ClearSelection2(True)
        for i, a in enumerate(old):
            a.Select3(i > 0, None)
        model.doc.EditDelete()
    _drawing(model).ActivateView(view.Name)
    if not view.AutoInsertCenterMarks2(types, 0, True, True, True, 0.0025, 0.0, True, False, 0.0):
        raise FeatureError(f"inserting centre marks in {view.Name!r} failed")
    model.doc.ClearSelection2(True)
    return _annotations(view, mark)


def center_line(model, view, a, b=None):
    """Centre line of a cylindrical face `a`, or between two edges `a` and `b`, in `view`.
    Returns the ICenterLine. Dimensions to it measure wrongly on a sheet not at 1:1 (140 mm read
    498.75 on a 1:1.5 sheet): dimension to an `axis_line` instead."""
    _activate(model)
    _drawing(model).ActivateView(view.Name)
    model.doc.ClearSelection2(True)
    for i, e in enumerate(x for x in (a, b) if x is not None):
        if not view.SelectEntity(e, i > 0):
            raise FeatureError(f"entity {i + 1} is not shown in view {view.Name!r}")
    cl = _drawing(model).InsertCenterLine2()
    model.doc.ClearSelection2(True)
    if cl is None:
        raise FeatureError("centre line failed: give a cylindrical face or two edges")
    return cl


_BOM_KINDS = {"parts": _c.swBomType_e.swBomType_PartsOnly, "top": _c.swBomType_e.swBomType_TopLevelOnly,
              "indented": _c.swBomType_e.swBomType_Indented}


def _table_template(name, location):
    """A table template from the configured folder (file location `location`), else the installation's
    lang folder."""
    sw = _sw()
    roots = [p for p in (sw.GetUserPreferenceStringValue(location) or "").split(";") if p]
    root = _install_dir(sw)
    roots.append(os.path.join(root, "lang", sw.GetCurrentLanguage() or "english"))
    roots.append(os.path.join(root, "lang", "english"))
    for root in roots:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            return path
    raise FeatureError(f"no table template {name!r} found: pass template=")


def _bom_template():
    return _table_template("bom-standard.sldbomtbt",
                           _c.swUserPreferenceStringValue_e.swFileLocationsBOMTemplates)


def bom_table(model, view, at, *, kind="top", template=None, config=None):
    """Bill of materials of the assembly shown in `view`, top-left corner at sheet position `at`.
    kind: 'top' (top-level components), 'parts' (parts only), 'indented'. config: the assembly
    configuration (default: the view's). Returns the ITableAnnotation; read it with `table_text`."""
    if kind not in _BOM_KINDS:
        raise ValueError(f"unknown BOM kind {kind!r} (use {', '.join(_BOM_KINDS)})")
    _activate(model)
    config = config or view.ReferencedConfiguration
    table = view.InsertBomTable4(True, at[0], at[1], _c.swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_TopLeft,
                                 _BOM_KINDS[kind], config, template or _bom_template(), False,
                                 _c.swNumberingType_e.swNumberingType_None, False)
    if table is None:
        raise FeatureError(f"inserting the BOM in {view.Name!r} failed (is it an assembly view?)")
    table = table.as_("ITableAnnotation")
    model.doc.ForceRebuild3(False)                   # item numbers settle on the first rebuild
    if table.TotalRowCount < 2:
        raise FeatureError(f"the BOM of {view.Name!r} is empty (configuration {config!r})")
    return table


def table_text(table):
    """Rows of a drawing table (BOM, ...) as lists of the displayed texts, header row first."""
    t = table.as_("ITableAnnotation")
    return [[t.get_DisplayedText2(i, j, True) for j in range(t.ColumnCount)] for i in range(t.TotalRowCount)]


_BALLOON_LAYOUT = {"square": 1, "circle": 2, "top": 3, "bottom": 4, "right": 5, "left": 6}
BALLOON_STYLES = {"circle": _c.swBalloonStyle_e.swBS_Circular, "underline": _c.swBalloonStyle_e.swBS_Underline,
                  "none": _c.swBalloonStyle_e.swBS_None, "box": _c.swBalloonStyle_e.swBS_Box,
                  "triangle": _c.swBalloonStyle_e.swBS_Triangle, "hexagon": _c.swBalloonStyle_e.swBS_Hexagon}


def _short(component):
    return component.Name2.rsplit("/", 1)[-1] if component is not None else None


def balloons(model, view, *, layout="square", style=None, numbers=None, gap=0.015, pitch=0.008):
    """Balloon every component visible in `view` once, laid out by SOLIDWORKS. layout: 'square',
    'circle', 'top', 'bottom', 'right', 'left'; style: a key of `BALLOON_STYLES` (default: the
    document's, 'underline' is the GB form). Without `numbers` the balloons show the BOM item numbers
    (insert the BOM first). `numbers`: {name: text} or a function of the component name (the name
    without the instance number, e.g. 'bolt'), giving the number each component shows - a parts list of
    your own, no BOM needed; a component without a number (None) gets no balloon. SOLIDWORKS keeps BOM
    numbers in its balloons (custom text is accepted and not shown), so these become note balloons
    with the same position and leader end. layout 'sides' (not native) puts the balloons in a column
    left and right of the view, `gap` (m) out, slots at the heights of the leader ends and at least
    `pitch` (m) apart, each balloon in the slot that keeps the leaders from crossing.
    Returns (text, component name) for every balloon."""
    sides = layout == "sides"
    if sides:
        layout = "square"
    if layout not in _BALLOON_LAYOUT:
        raise ValueError(f"unknown balloon layout {layout!r} (use {', '.join(_BALLOON_LAYOUT)})")
    if style is not None and style not in BALLOON_STYLES:
        raise ValueError(f"unknown balloon style {style!r} (use {', '.join(BALLOON_STYLES)})")
    if numbers is not None and not callable(numbers):
        table_ = dict(numbers)
        numbers = table_.get
    _activate(model)
    model.doc.ClearSelection2(True)
    if not model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        raise FeatureError(f"cannot select view {view.Name!r}")
    drw = _drawing(model)
    opts = drw.CreateAutoBalloonOptions()
    opts.Layout = _BALLOON_LAYOUT[layout]
    opts.IgnoreMultiple = True
    if style is not None:
        opts.Style = BALLOON_STYLES[style]
    made = drw.AutoBalloon5(opts)
    model.doc.ClearSelection2(True)
    if not made:
        raise FeatureError(f"no balloons in {view.Name!r} (does it show assembly components?)")
    out, placed = [], []
    for a in _annotations(view, _c.swAnnotationType_e.swNote):
        n = a.GetSpecificAnnotation()
        if not n.IsBomBalloon():
            continue
        entities = list(a.GetAttachedEntities3() or [])
        comp = next((c for c in (e.GetComponent() for e in entities) if c is not None), None)
        name = _short(comp)
        if numbers is None:
            out.append((n.GetText(), name))
            placed.append(a)
            continue
        text = numbers(name.rsplit("-", 1)[0]) if name else None
        position = list(a.GetPosition())[:2]
        model.doc.ClearSelection2(True)
        a.Select3(False, None)
        model.doc.Extension.DeleteSelection2(0)
        if text is None:
            continue
        drw.ActivateView(view.Name)
        model.doc.ClearSelection2(True)
        if not entities or not view.SelectEntity(entities[0], False):
            raise FeatureError(f"cannot attach the balloon of {name!r} in {view.Name!r}")
        note_ = model.doc.InsertNote(str(text))
        if note_ is None:
            raise FeatureError(f"balloon {text!r} of {name!r} failed")
        note_.SetBalloon(BALLOON_STYLES[style] if style else
                         model.doc.GetUserPreferenceIntegerValue(_c.swUserPreferenceIntegerValue_e.swDetailingBalloonStyle),
                         _c.swBalloonFit_e.swBF_Tightest)
        note_.GetAnnotation().SetPosition2(position[0], position[1], 0)
        model.doc.ClearSelection2(True)
        out.append((note_.GetText(), name))
        placed.append(note_.GetAnnotation())
    if sides:
        _balloon_columns(view, placed, gap, pitch)
    return out


def _uncrossed(ends, slots):
    """Assign leader ends (x, y) to balloon slots (x, y), one each, so that no two leaders cross:
    start from the top-to-bottom order and swap pairs while that shortens the leaders; a shortest
    assignment has no crossings (two crossing leaders are always longer than the swapped pair).
    Returns the slot index of every end."""
    def d(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])
    order = sorted(range(len(ends)), key=lambda i: -ends[i][1])
    ranked = sorted(range(len(slots)), key=lambda k: -slots[k][1])
    pick = [0] * len(ends)
    for i, k in zip(order, ranked):
        pick[i] = k
    better = True
    while better:
        better = False
        for i in range(len(ends)):
            for j in range(i + 1, len(ends)):
                a, b = pick[i], pick[j]
                if d(ends[i], slots[b]) + d(ends[j], slots[a]) < d(ends[i], slots[a]) + d(ends[j], slots[b]) - 1e-12:
                    pick[i], pick[j] = b, a
                    better = True
    return pick


def _balloon_columns(view, annotations, gap, pitch):
    """Move balloons into a column each side of the view: a balloon goes to the side of its leader end,
    the slots follow the leader ends' heights, at least `pitch` apart, and the balloons take the slots
    that keep their leaders from crossing."""
    x0, y0, x1, y1 = _outline(view)
    mid = (x0 + x1) / 2
    columns = {-1: [], 1: []}
    for a in annotations:
        lp = list(a.GetLeaderPointsAtIndex(0) or [])
        end = lp[-3:-1] if len(lp) >= 3 else list(a.GetPosition())[:2]
        columns[1 if end[0] >= mid else -1].append((end, a))
    for side, items in columns.items():
        if not items:
            continue
        x = (x1 + gap) if side > 0 else (x0 - gap)
        ys, y = [], None
        for want in sorted((e[1] for e, _ in items), reverse=True):
            y = want if y is None else min(want, y - pitch)
            ys.append(y)
        shift = max(0.0, y0 - ys[-1])          # pushed below the view: move the column back up
        slots = [(x, v + shift) for v in ys]
        for (_, a), k in zip(items, _uncrossed([e for e, _ in items], slots)):
            a.SetPosition2(slots[k][0], slots[k][1], 0)


def sheet_formats():
    """Sheet formats (.slddrt) in the SOLIDWORKS sheet-format folders: {name: path}, e.g. 'a3 - gb'."""
    roots = (_sw().GetUserPreferenceStringValue(_c.swUserPreferenceStringValue_e.swFileLocationsSheetFormat)
             or "").split(";")
    out = {}
    for root in roots:
        if root and os.path.isdir(root):
            for f in sorted(os.listdir(root)):
                if f.lower().endswith(".slddrt") and not f.startswith("~$"):
                    out.setdefault(f[:-7], os.path.join(root, f))
    return out


def title_block(model, **fields):
    """Fill the title block: `fields` become the drawing's custom properties (DrawnBy='Li', Material=...),
    which the sheet format's linked notes show. Returns {property: shown text} for every property-linked
    note of the active sheet's format (empty if the sheet has no format)."""
    import re
    from swpy.props import Props
    props = Props(model)
    for k, v in fields.items():
        props[k] = v
    model.doc.ForceRebuild3(False)
    out = {}
    n = _drawing(model).GetFirstView().GetFirstNote()      # the sheet: its format notes come first
    while n is not None:
        for name in re.findall(r'\$PRP(?:SHEET)?:"([^"]+)"', n.PropertyLinkedText or ""):
            out.setdefault(name, n.GetText())
        n = n.GetNext()
    return out


# ---------------------------------------------------------------- symbols

def _select_in_view(model, view, entity):
    _activate(model)
    _drawing(model).ActivateView(view.Name)
    model.doc.ClearSelection2(True)
    if entity is not None and not view.SelectEntity(entity, False):
        raise FeatureError(f"the entity is not shown in view {view.Name!r}")


_FINISH = {"machined": _c.swSFSymType_e.swSFMachining_Req, "basic": _c.swSFSymType_e.swSFBasic,
           "not_machined": _c.swSFSymType_e.swSFDont_Machine}


def surface_finish(model, view, entity, at, roughness, *, kind="machined", method="", sampling=""):
    """Surface-finish symbol on an edge or face shown in `view`, leader to `at` (sheet position).
    roughness: the text over the symbol ('Ra 1.6'); kind: 'machined' (material removal required),
    'basic', 'not_machined'; method: production method; sampling: sampling length. Returns ISFSymbol."""
    if kind not in _FINISH:
        raise ValueError(f"unknown surface finish kind {kind!r} (use {', '.join(_FINISH)})")
    if not roughness:
        raise ValueError("give the roughness text")
    _select_in_view(model, view, entity)
    sym = model.doc.Extension.InsertSurfaceFinishSymbol3(
        _FINISH[kind], _c.swLeaderStyle_e.swSTRAIGHT, at[0], at[1], 0, 0, 0,
        "", method, sampling, "", str(roughness), "", "")
    model.doc.ClearSelection2(True)
    if sym is None:
        raise FeatureError(f"surface finish symbol in {view.Name!r} failed")
    return sym


def datum(model, view, entity, label, at):
    """Datum feature symbol `label` ('A') on an edge or face shown in `view`, placed at `at`.
    Returns IDatumTag."""
    if not label:
        raise ValueError("give the datum label")
    _select_in_view(model, view, entity)
    tag = model.doc.InsertDatumTag2()
    model.doc.ClearSelection2(True)
    if tag is None:
        raise FeatureError(f"datum {label} in {view.Name!r} failed")
    tag.SetLabel(label)
    tag.GetAnnotation().SetPosition2(at[0], at[1], 0)
    if tag.GetLabel() != label:
        raise FeatureError(f"datum label {label!r} not taken")
    return tag


_G = _c.swGtolGeomCharSymbol_e
GTOL_SYMBOLS = {"straightness": _G.swGcsSTRAIGHT, "flatness": _G.swGcsFLAT, "circularity": _G.swGcsROUND,
                "cylindricity": _G.swGcsCYL, "line_profile": _G.swGcsLINEPROF,
                "surface_profile": _G.swGcsSURFPROF, "angularity": _G.swGcsANG,
                "perpendicularity": _G.swGcsPERP, "parallelism": _G.swGcsPARALLEL,
                "position": _G.swGcsPOSITION, "concentricity": _G.swGcsCONC, "symmetry": _G.swGcsSYMMETRY,
                "circular_runout": _G.swGcsCIRCRUNOUT, "total_runout": _G.swGcsTOTALRUNOUT}
_M = _c.swGtolMatCondition_e
_MATERIAL = {None: _M.swMcNONE, "mmc": _M.swMcMMC, "lmc": _M.swMcLMC, "rfs": _M.swMcRFS}
_UNIT = {0: 1e-3, 1: 1e-2, 2: 1.0, 3: 0.0254}            # swLengthUnit_e: mm, cm, m, inch


def _length_text(model, value):
    """A length in m as text in the drawing's units ('0.02')."""
    if isinstance(value, str):
        return value
    if not math.isfinite(value) or value <= 0:
        raise ValueError("a tolerance value must be positive")
    unit = model.doc.GetUserPreferenceIntegerValue(_c.swUserPreferenceIntegerValue_e.swUnitsLinear)
    return f"{value / _UNIT.get(unit, 1e-3):.6g}"


def geometric_tolerance(model, view, entity, symbol, value, datums=(), *, at, diameter=False, material=None):
    """Feature control frame: `symbol` (see GTOL_SYMBOLS: 'flatness', 'parallelism', 'position', ...),
    tolerance `value` (m, or text as shown), up to three datum labels, attached with a leader to an edge
    or face shown in `view` (entity None: a free frame), placed at `at`. diameter: a diameter zone;
    material: 'mmc', 'lmc', 'rfs'. Returns IGtol."""
    if symbol not in GTOL_SYMBOLS:
        raise ValueError(f"unknown tolerance symbol {symbol!r} (use {', '.join(GTOL_SYMBOLS)})")
    if material not in _MATERIAL:
        raise ValueError("material must be None, 'mmc', 'lmc' or 'rfs'")
    datums = [datums] if isinstance(datums, str) else list(datums)
    if len(datums) > 3 or any(not d for d in datums):
        raise ValueError("up to three nonempty datum labels")
    text = _length_text(model, value)
    _select_in_view(model, view, entity)
    g = model.doc.InsertGtol()
    model.doc.ClearSelection2(True)
    if g is None:
        raise FeatureError(f"geometric tolerance in {view.Name!r} failed")
    g.SetFrameSymbols(1, GTOL_SYMBOLS[symbol], bool(diameter), _MATERIAL[material], False, 0, 0, 0, 0)
    d = (datums + ["", "", ""])[:3]
    if not g.SetFrameValues2(1, text, "", d[0], d[1], d[2]):
        raise FeatureError("SOLIDWORKS refused the tolerance frame values")
    g.GetAnnotation().SetPosition2(at[0], at[1], 0)
    return g


# ---------------------------------------------------------------- tables

_TOP_LEFT, _TOP_RIGHT = 1, 2      # swBOMConfigurationAnchorType_e


_LINE_WEIGHTS = {"thin": _c.swLineWeights_e.swLW_THIN, "normal": _c.swLineWeights_e.swLW_NORMAL,
                 "thick": _c.swLineWeights_e.swLW_THICK}


def table(model, rows, at, *, template="", widths=None, row_height=None, text_height=None, font=None,
          merge=(), border=None):
    """General table with `rows` (lists of texts; the first row is a row like the others), top-left at
    sheet position `at` - or, in a part or assembly, an annotation table at `at` (m). widths: column widths (m), row_height (m), text_height (m); font: typeface
    (default FangSong when a text has Chinese characters, as for `note`); merge: (first row, first
    column, last row, last column) cell ranges shown as one cell with the first cell's text; border:
    'thin', 'normal' or 'thick' outline (a title block's). Returns the ITableAnnotation."""
    rows = [[("" if v is None else str(v)) for v in row] for row in rows]
    if not rows or not max(map(len, rows)):
        raise ValueError("give at least one nonempty row")
    width = max(map(len, rows))
    if widths is not None and (len(widths) != width or any(w <= 0 for w in widths)):
        raise ValueError(f"give {width} positive column widths")
    if (row_height is not None and row_height <= 0) or (text_height is not None and text_height <= 0):
        raise ValueError("row and text heights must be positive")
    merge = [tuple(int(v) for v in m) for m in merge]
    if any(len(m) != 4 or not (0 <= m[0] <= m[2] < len(rows) and 0 <= m[1] <= m[3] < width) for m in merge):
        raise ValueError(f"merge ranges are (row, column, last row, last column) inside {len(rows)} x {width}")
    if border is not None and border not in _LINE_WEIGHTS:
        raise ValueError(f"unknown border weight {border!r} (use {', '.join(_LINE_WEIGHTS)})")
    if model.doc.GetType() == 3:          # swDocDRAWING
        _activate(model)
        _sheet_mode(model)
        t = _drawing(model).InsertTableAnnotation2(False, at[0], at[1], _TOP_LEFT, template or "", len(rows), width)
    else:                                 # a part or assembly: an annotation table in the model
        model.doc.ClearSelection2(True)
        t = model.doc.Extension.InsertGeneralTableAnnotation(False, at[0], at[1], _TOP_LEFT, template or "",
                                                             len(rows), width)
    if t is None:
        raise FeatureError("inserting the table failed")
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            if v:
                t.set_Text(i, j, v)
    font = font or ("FangSong" if any(_cjk(v) for row in rows for v in row) else None)
    if font or text_height:
        tf = t.GetTextFormat()
        if font:
            tf.TypeFaceName = font
        if text_height:
            tf.CharHeight = float(text_height)
        if not t.SetTextFormat(False, tf):
            raise FeatureError("setting the table text format failed")
    for j, w in enumerate(widths or ()):
        t.SetColumnWidth(j, float(w), 0)
    if row_height:
        for i in range(len(rows)):
            t.SetRowHeight(i, float(row_height), 0)
    for r0, c0, r1, c1 in merge:
        if (r0, c0) != (r1, c1) and not t.MergeCells(r0, c0, r1, c1):
            raise FeatureError(f"merging cells {(r0, c0)}-{(r1, c1)} failed")
    if border is not None:
        t.BorderLineWeight = _LINE_WEIGHTS[border]
    return t


WELD_SYMBOLS = ("BUTT", "BUSQ", "BUSV", "BUSB", "BUSVBR", "BUSBR", "BUSU", "BUSJ", "BACK", "FILL",
                "PLUG", "SPOT", "SEAM", "SEAMC", "JSPT", "JSM")
WELD_CONTOURS = {"none": 1, "flat": 2, "convex": 3, "concave": 4}
_FIELD = {None: 1, "up": 2, "down": 3}


def _weld_side(side, label):
    if side is None:
        return None
    if isinstance(side, str):
        side = (side,)
    side = tuple(side) + ("", "", "none")[len(side) - 1:] if len(side) < 4 else tuple(side)
    symbol, left, right, contour = side[:4]
    if symbol not in WELD_SYMBOLS:
        raise ValueError(f"{label} weld symbol must be one of {WELD_SYMBOLS}, got {symbol!r}")
    if contour not in WELD_CONTOURS:
        raise ValueError(f"{label} contour must be one of {sorted(WELD_CONTOURS)}")
    return symbol, str(left), str(right), contour


def weld_symbol(model, entity, symbol="FILL", left="", right="", *, contour="none", other_side=None,
                field=None, all_around=False):
    """ISO weld symbol attached to an edge, face or sketch segment (in a part, an assembly or a
    drawing view): `symbol` from WELD_SYMBOLS (FILL fillet, BUTT square butt, BUSV single-V ...),
    `left` (e.g. the throat '5') and `right` (e.g. the length '100') texts on the arrow side,
    `contour` from WELD_CONTOURS; `other_side`: (symbol, left, right, contour) below the line;
    `field`: None, 'up' or 'down' (site weld flag); `all_around`: the peripheral circle. Every
    piece is read back. Returns the IWeldSymbol."""
    arrow = _weld_side((symbol, left, right, contour), "arrow side")
    other = _weld_side(other_side, "other side")
    if field not in _FIELD:
        raise ValueError("field must be None, 'up' or 'down'")
    if entity is None:
        raise ValueError("give the edge, face or sketch segment the weld symbol points at")
    from swpy._interop import sldworks
    doc = model.doc
    doc.ClearSelection2(True)
    if not entity.Select4(False, None):
        raise FeatureError("cannot select the entity for the weld symbol")
    try:
        found = doc.InsertWeldSymbol3()
    finally:
        doc.ClearSelection2(True)
    if found is None:
        raise FeatureError("InsertWeldSymbol3 returned nothing")
    weld = sldworks.IWeldSymbol(found)
    for top, side in ((True, arrow), (False, other)):
        if side is not None:
            s, l_, r_, c = side
            if not weld.SetText(top, l_, s, r_, "", WELD_CONTOURS[c]):
                raise FeatureError(f"setting the {'arrow' if top else 'other'} side of the weld symbol failed")
    weld.SetFieldWeld(_FIELD[field])
    weld.SetPeripheral(bool(all_around))
    doc.GraphicsRedraw2()
    got = [weld.GetText(i) for i in range(1, 8)]
    want = [arrow[1], arrow[0], arrow[2], ""] + ([other[1], other[0], other[2]] if other else got[4:7])
    if got[:7] != want[:7]:
        raise FeatureError(f"weld symbol texts read back {got[:7]}, not {want[:7]}")
    if weld.GetFieldWeld() != _FIELD[field] or bool(weld.GetPeripheral()) != bool(all_around) or \
            weld.GetContour(True) != WELD_CONTOURS[arrow[3]]:
        raise FeatureError("weld symbol flags did not take")
    return weld


def weld_symbol_text(weld):
    """{'arrow': (symbol, left, right), 'other': (...), 'field', 'all_around'} of an IWeldSymbol."""
    g = [weld.GetText(i) for i in range(1, 9)]
    field = {v: k for k, v in _FIELD.items()}.get(weld.GetFieldWeld())
    return {"arrow": (g[1], g[0], g[2]), "other": (g[5], g[4], g[6]), "field": field,
            "all_around": bool(weld.GetPeripheral())}


def flat_pattern_view(model, part_path, at=(0.15, 0.15), *, config="", bend_lines=True):
    """Flat pattern view of a sheet-metal part at sheet position `at` (m). Returns the IView."""
    part_path = os.path.abspath(part_path)
    if not os.path.isfile(part_path):
        raise FileNotFoundError(part_path)
    _activate(model)
    view = _drawing(model).CreateFlatPatternViewFromModelView3(part_path, config, at[0], at[1], 0,
                                                              not bend_lines, False)
    if view is None or not view.IsFlatPatternView():
        raise FeatureError(f"no flat pattern view of {os.path.basename(part_path)} (is it sheet metal?)")
    return view


def bend_table(model, view, at, *, start="A", template=None):
    """Bend table of a flat pattern view, top-left at sheet position `at` (m); tags start at
    `start` and are placed on the bends. template: a .sldbndtbt file (default SOLIDWORKS'
    bendtable-standard). Returns the rows read back, header first ([['Tag', 'Direction', 'Angle',
    'Inner Radius'], ['A', 'DOWN', '90°', '1'], ...])."""
    if not isinstance(start, str) or not start:
        raise ValueError("start must be a tag such as 'A' or '1'")
    if template is None:
        from swpy import documents
        sw = documents._sw()
        template = os.path.join(os.path.dirname(sw.GetExecutablePath() + os.sep), "lang", "english",
                                "bendtable-standard.sldbndtbt")
    if not os.path.isfile(template):
        raise FileNotFoundError(template)
    if not view.IsFlatPatternView():
        raise ValueError(f"{view.Name} is not a flat pattern view (see flat_pattern_view)")
    from swpy._interop import sldworks
    _activate(model)
    found = view.InsertBendTable(False, at[0], at[1], _TOP_LEFT, start, template)
    if found is None:
        raise FeatureError("InsertBendTable returned nothing (does the part have bends?)")
    t = sldworks.ITableAnnotation(found)
    rows = [[t.get_Text(i, j) for j in range(t.ColumnCount)] for i in range(t.RowCount)]
    if len(rows) < 2 or rows[1][0] != start:
        raise FeatureError(f"the bend table reads {rows}")
    return rows


def frame(model, *, binding=0.025, margin=0.01, thick=0.0005, thin=0.00025):
    """Drawing frame on a sheet without a sheet format: the trimmed edge of the sheet in thin lines and the
    border `margin` (m) inside it, `binding` from the left edge (GB: 25 / 10 mm with a binding edge, or
    binding=margin), in thick lines. Line widths in m. Returns the frame's (x0, y0, x1, y1) on the sheet."""
    if binding <= 0 or margin <= 0 or thick <= 0 or thin <= 0:
        raise ValueError("margins and line widths must be positive")
    _activate(model)
    _sheet_mode(model)
    w, h = _drawing(model).GetCurrentSheet().GetSize(0.0, 0.0)[1:3]
    if binding + margin >= w or 2 * margin >= h:
        raise ValueError("the margins leave no room on the sheet")
    inner = (binding, margin, w - margin, h - margin)
    doc = model.doc
    for (x0, y0, x1, y1), width in (((0.0, 0.0, w, h), thin), (inner, thick)):
        doc.ClearSelection2(True)
        segs = _sheet_lines(model, (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)),
                                    ((x0, y1), (x0, y0))))
        if any(s_ is None for s_ in segs):
            raise FeatureError("drawing the frame failed")
        _fix(doc, segs, width)
    doc.ClearSelection2(True)
    return inner


def _sheet_lines(model, pairs):
    """Lines in the sheet sketch between sheet positions (m). The sheet sketch is at sheet scale: a point
    (x, y) is drawn at (x, y) x num/den, so a 1:1.5 sheet drew the frame at two thirds of its size."""
    num, den = list(_drawing(model).GetCurrentSheet().GetProperties2())[2:4]
    k = den / num
    sm = model.doc.SketchManager
    return [sm.CreateLine(a[0] * k, a[1] * k, 0, b[0] * k, b[1] * k, 0) for a, b in pairs]


def _fix(doc, segments, width=None):
    """Fix sheet-sketch segments in place (an unconstrained sketch prints blue) and set their width."""
    doc.ClearSelection2(True)
    for i, s_ in enumerate(segments):
        s_.Select4(i > 0, None)
    if width is not None:
        doc.SetLineWidthCustom(float(width))
    doc.SketchAddConstraints("sgFIXED")
    doc.ClearSelection2(True)


def view_arrow(model, at, label, *, direction=(0, -1), length=0.012, head=(0.0038, 0.0012), width=0.00025):
    """Viewing-direction arrow of a reference view (GB/T 4458.1) on the sheet: the arrow ends at `at`
    (sheet position, m) pointing along `direction`, its letter `label` beside the arrow's tail. head:
    (length, width) of the arrowhead. Returns the label's INote."""
    dx, dy = (float(v) for v in direction)
    n = math.hypot(dx, dy)
    if n < 1e-12 or length <= head[0] or min(head) <= 0 or not str(label).strip():
        raise ValueError("give a direction, a length beyond the head, a head size and a label")
    dx, dy = dx / n, dy / n
    x, y = float(at[0]), float(at[1])
    tail = (x - dx * length, y - dy * length)
    base = (x - dx * head[0], y - dy * head[0])
    side = (-dy * head[1] / 2, dx * head[1] / 2)
    _activate(model)
    _sheet_mode(model)
    pts = [tail, (x, y), (base[0] + side[0], base[1] + side[1]), (base[0] - side[0], base[1] - side[1])]
    segs = _sheet_lines(model, ((pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[3]), (pts[3], pts[1])))
    if any(s_ is None for s_ in segs):
        raise FeatureError("drawing the view arrow failed")
    _fix(model.doc, segs, width)
    return note(model, str(label), (tail[0] + 0.002 * abs(dy) + 0.002, tail[1] + 0.002 * abs(dx)),
                font="FangSong" if _cjk(str(label)) else None)


def place_view(model, view, at):
    """Move a view's centre to sheet position `at`, breaking its alignment with its parent first (a
    section or projected view otherwise stays lined up). Under GB/T 4458.1 a view moved out of its
    projection place is a reference view: label it, and mark the viewing direction on the view it is
    seen from. Returns the view."""
    view.RemoveAlignment()
    view.Position = [float(at[0]), float(at[1])]
    got = list(view.Position)
    if abs(got[0] - at[0]) > 1e-6 or abs(got[1] - at[1]) > 1e-6:
        raise FeatureError(f"moving view {view.Name!r} failed (it is at {got})")
    return view


def _column(texts, *names):
    for i, h in enumerate(texts):
        if h.strip().upper() in names:
            return i
    return None


def revision(model, description, *, revision=None, approved="", at=None, template=None):
    """Add a revision row to the sheet's revision table (made first if missing: top-right at `at`,
    default the sheet's top-right corner, from the standard template). revision: the label (default:
    SOLIDWORKS' next). Returns the table's rows (`table_text`)."""
    _activate(model)
    _sheet_mode(model)
    sheet = _drawing(model).GetCurrentSheet()
    rt = sheet.RevisionTable
    if rt is None:
        if at is None:
            w, h = sheet.GetSize()[1:3]
            at = (w - 0.01, h - 0.01)
        tpl = template or _table_template("standard revision block.sldrevtbt",
                                          _c.swUserPreferenceStringValue_e.swFileLocationsRevisionTableTemplates)
        sheet.InsertRevisionTable2(False, at[0], at[1], _TOP_RIGHT, tpl,
                                   _c.swRevisionTableSymbolShape_e.swRevisionTable_CircleSymbol, True)
        rt = sheet.RevisionTable                   # the insert can return None and still make it
        if rt is None:
            raise FeatureError("inserting the revision table failed")
    rid = rt.AddRevision(revision or "")
    if not rid:
        raise FeatureError(f"adding revision {revision!r} failed")
    t = rt.as_("ITableAnnotation")
    row = rt.GetRowNumberForId(rid)
    head = next((r for r in table_text(t) if _column(r, "DESCRIPTION", "描述", "说明") is not None), None)
    if head is None:
        raise FeatureError("the revision table has no DESCRIPTION column")
    t.set_Text(row, _column(head, "DESCRIPTION", "描述", "说明"), description)
    col = _column(head, "APPROVED", "批准")
    if approved and col is not None:
        t.set_Text(row, col, approved)
    return table_text(t)


def hole_table(model, view, at, *, origin=None, holes=None, start="A", template=None):
    """Hole table of the holes shown in `view` (holes: their circular edges, default every circular edge
    shown), positions measured from `origin` (a vertex shown in the view; default the lower-left one),
    top-left at sheet position `at`, tags from `start`. Returns the ITableAnnotation."""
    from swpy.model import Edges
    _activate(model)
    _drawing(model).ActivateView(view.Name)
    if origin is None:
        verts = view.GetVisibleEntities2(None, _c.swViewEntityType_e.swViewEntityType_Vertex) or []
        if not verts:
            raise FeatureError(f"no vertex in view {view.Name!r} for the origin: pass origin=")
        origin = min(verts, key=lambda v: (round(to_sheet(view, v.GetPoint())[0], 6), to_sheet(view, v.GetPoint())[1]))
    holes = list(holes) if holes is not None else [e for e in view_edges(view) if e.GetCurve().IsCircle()]
    if not holes:
        raise FeatureError(f"no holes in view {view.Name!r}")
    model.doc.ClearSelection2(True)
    sm = model.doc.SelectionManager
    data = sm.CreateSelectData()
    data.Mark = 1
    data.View = view
    if not origin.Select4(False, data):
        raise FeatureError("cannot select the origin vertex")
    for e in holes:
        data = sm.CreateSelectData()
        data.Mark = 2
        data.View = view
        if not e.Select4(True, data):
            raise FeatureError("cannot select a hole edge")
    tpl = template or _table_template("standard hole table--letters.sldholtbt",
                                      _c.swUserPreferenceStringValue_e.swFileLocationsHoleTableTemplates)
    t = view.InsertHoleTable2(False, at[0], at[1], _TOP_LEFT, start, tpl)
    model.doc.ClearSelection2(True)
    if t is None:
        raise FeatureError(f"inserting the hole table in {view.Name!r} failed")
    return t.as_("ITableAnnotation")


# ---------------------------------------------------------------- views

def projected_view(model, view, at):
    """View projected from `view` towards sheet position `at` (left, right, above, below or diagonal,
    as SOLIDWORKS picks from the direction). Returns the IView."""
    _activate(model)
    model.doc.ClearSelection2(True)
    if not model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        raise FeatureError(f"cannot select view {view.Name!r}")
    v = _drawing(model).CreateUnfoldedViewAt3(at[0], at[1], 0, False)
    model.doc.ClearSelection2(True)
    if v is None:
        raise FeatureError(f"projected view of {view.Name!r} failed")
    return v


def auxiliary_view(model, view, edge, at, label="C", *, flip=False):
    """Auxiliary view looking square onto a straight edge shown in `view`, placed towards `at`.
    Returns the IView."""
    _select_in_view(model, view, edge)
    v = _drawing(model).CreateAuxiliaryViewAt2(at[0], at[1], 0, False, label, True, bool(flip))
    model.doc.ClearSelection2(True)
    if v is None:
        raise FeatureError(f"auxiliary view of {view.Name!r} failed (give a straight edge)")
    return v


_BREAK_STYLES = {"straight": 1, "zigzag": 2, "curve": 3, "small_zigzag": 4, "jagged": 5}


def break_view(model, view, start, end, *, axis="x", style="straight"):
    """Broken view: leave out the stretch of `view` between `start` and `end` (model points or sheet
    positions) along the sheet's x (axis="x": vertical break lines) or y (axis="y"). The view
    shortens by the stretch less the break gap (view.BreakLineGap, sheet m). Sheet positions read
    later with to_sheet() do not know the break: past it they are off by the shortening. Returns
    the IView."""
    if axis not in ("x", "y"):
        raise ValueError('axis must be "x" or "y"')
    if style not in _BREAK_STYLES:
        raise ValueError(f"style must be one of {sorted(_BREAK_STYLES)}")
    i = 0 if axis == "x" else 1
    origin = to_sheet(view, (0., 0., 0.))[i]
    # break-line positions are sheet distances from where the view shows the model origin (B54)
    a, b = sorted(to_sheet(view, p)[i] - origin for p in (start, end))
    if b - a <= view.BreakLineGap:
        raise ValueError("the stretch to leave out must be longer than the break gap")
    _activate(model)
    model.doc.ClearSelection2(True)
    before = _outline(view)
    if view.InsertBreak3(2 if axis == "x" else 1, a, b, _BREAK_STYLES[style], 3, False) is None:
        raise FeatureError(f"break lines in view {view.Name!r} refused")
    model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0)
    _drawing(model).BreakView()
    model.doc.ClearSelection2(True)
    model.doc.ForceRebuild3(False)        # the shortened outline shows only after a forced rebuild
    after = _outline(view)
    if not view.IsBroken() or (after[i + 2] - after[i]) >= (before[i + 2] - before[i]) - 1e-6:
        raise FeatureError(f"view {view.Name!r} did not break (is the stretch inside the view?)")
    return view


def crop_view(model, view, center, radius):
    """Crop `view` to a circle around `center` (model point or sheet position), `radius` in model m.
    Returns the IView."""
    if radius <= 0:
        raise ValueError("crop radius must be positive")
    cx, cy = _view_sketch(view, *to_sheet(view, center))
    _sketch_in_view(model, view, lambda sm: sm.CreateCircleByRadius(cx, cy, 0, radius))
    status = view.Crop2(False, False, 3)
    model.doc.ClearSelection2(True)
    if status != _c.swCropViewErrors_e.swCropViewErrors_NoError or not view.IsCropped():
        raise FeatureError(f"crop of view {view.Name!r} refused (native status {status}; "
                           "detail and broken views cannot be cropped)")
    return view


def broken_out_section(model, view, center, radius, depth):
    """Broken-out section in `view`: cut away a circle around `center` (model point or sheet
    position; radius in model m) to `depth` (model m) from the front of the view. Raises
    FeatureError if nothing is cut (no hatch). Returns the IView."""
    if radius <= 0 or depth <= 0:
        raise ValueError("broken-out section radius and depth must be positive")
    count = view.GetBreakOutSectionCount()
    cx, cy = _view_sketch(view, *to_sheet(view, center))
    _sketch_in_view(model, view, lambda sm: sm.CreateCircleByRadius(cx, cy, 0, radius))
    ok = _drawing(model).CreateBreakOutSection(depth)
    model.doc.ClearSelection2(True)
    if not ok or view.GetBreakOutSectionCount() != count + 1:
        raise FeatureError(f"broken-out section in view {view.Name!r} failed")
    if not view.GetFaceHatchCount():
        raise FeatureError(f"broken-out section in view {view.Name!r} cuts nothing (deeper, or over the model?)")
    return view


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
