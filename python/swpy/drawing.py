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


def add_view(model, model_path, view="*Front", at=(0.1, 0.1), *, scale=None, config=None):
    """Insert a named model view ('*Front', '*Top', '*Isometric' ...) at a sheet position (m)."""
    if scale is not None and scale<=0:
        raise ValueError("view scale must be positive")
    v = _drawing(model).CreateDrawViewFromModelView3(model_path, view, at[0], at[1], 0)
    if v is None:
        raise FeatureError(f"inserting view {view!r} failed")
    if config is not None:
        v.ReferencedConfiguration = config
        if v.ReferencedConfiguration != config:
            raise FeatureError(f"view configuration {config!r} unavailable")
    if scale is not None:
        v.UseSheetScale = False
        v.ScaleDecimal = scale
    return v


def add_sheet(model, name, size, *, scale=(1,1), first_angle=False, template=None):
    """Create a custom-size sheet with an optional sheet format: a .slddrt path or a name from
    `sheet_formats()` such as 'a3 - gb'."""
    drw = _drawing(model)
    if not name or name in sheets(model) or any(v<=0 for v in (*size,*scale)):
        raise ValueError("unique sheet name, positive dimensions and scale required")
    if template and not os.path.isfile(template):
        formats = sheet_formats()
        if template not in formats:
            raise ValueError(f"no sheet format {template!r} (see swpy.drawing.sheet_formats())")
        template = formats[template]
    if not drw.NewSheet3(name,12,12 if template else 13,*scale,first_angle,
                         template or "",*size,""):
        raise FeatureError(f"creating sheet {name!r} failed")
    return activate_sheet(model,name)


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


def export(model, path, all_sheets=True, *, sheets=None):
    """Save a copy in the format given by the extension (.step .x_t .igs .stl .pdf .dxf .dwg .png .jpg
    .3mf .sldprt ...). Drawings export all sheets to PDF by default. Returns the path."""
    from swpy import _host
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = None
    if sheets is not None and (not path.lower().endswith(".pdf") or not model.is_drawing):
        raise ValueError("specified sheets require a drawing PDF export")
    if path.lower().endswith(".pdf") and "IDrawingDoc" in model.doc.interfaces:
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
    options = _c.swSaveAsOptions_e.swSaveAsOptions_Silent | _c.swSaveAsOptions_e.swSaveAsOptions_Copy
    ok, errors, _ = model.doc.Extension.SaveAs(path, _c.swSaveAsVersion_e.swSaveAsCurrentVersion, options, data, 0, 0)
    if not ok:
        reasons = [k for k, v in _SAVE_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"export to {os.path.basename(path)} failed: {', '.join(reasons)}")
    return path


def save(model, path=None):
    """Save the document (to path: save as, the document then refers to that file). Returns the path."""
    options = _c.swSaveAsOptions_e.swSaveAsOptions_Silent
    if path:
        path = os.path.abspath(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ok, errors, _ = model.doc.Extension.SaveAs(path, _c.swSaveAsVersion_e.swSaveAsCurrentVersion, options, None, 0, 0)
    else:
        if not model.doc.GetPathName():
            raise FeatureError("the document was never saved: pass a path")
        ok, errors, _ = model.doc.Save3(options, 0, 0)
    if not ok:
        reasons = [k for k, v in _SAVE_ERRORS.items() if errors & v] or [str(errors)]
        raise FeatureError(f"save failed: {', '.join(reasons)}")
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


def to_sheet(view, point):
    """Sheet position (x, y) in m of a model point (x, y, z) shown in a drawing view. A 2-tuple is
    returned unchanged (already a sheet position)."""
    if len(point) == 2:
        return float(point[0]), float(point[1])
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


def _delete(model, view):
    model.doc.ClearSelection2(True)
    if model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        model.doc.EditDelete()
    model.doc.ClearSelection2(True)


def section_view(model, view, line, at, label="A", *, flip=False):
    """Full section of `view` cut along `line` = (p1, p2), two points the cut passes through (model points
    or sheet positions); the cut is extended across the whole view. Placed at sheet position `at` (lined
    up with the parent, as SOLIDWORKS does); `flip` looks the other way. Raises FeatureError, leaving no
    view behind, if the cut misses the model (nothing hatched). Returns the section IView."""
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
              "radius": "AddRadialDimension2"}


def _entity_point(view, entity):
    """Sheet position of an edge's midpoint (circle: its centre) or a vertex."""
    if hasattr(entity, "GetPoint"):
        return to_sheet(view, entity.GetPoint())
    curve = entity.GetCurve()
    if curve.IsCircle():
        return to_sheet(view, curve.CircleParams[:3])
    lo, hi = curve.GetEndParams()[1:3]
    return to_sheet(view, curve.Evaluate2((lo + hi) / 2, 0)[:3])


_GAP = 0.01        # first dimension line off the view outline (m, sheet)
_STEP = 0.008      # between stacked dimension lines


def _dimension_place(view, entities, kind):
    """Default text position: circles get a leader at 45 deg outside the circle; others go outside the
    view on the nearer side, beyond the dimensions already there."""
    x0, y0, x1, y1 = _outline(view)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    e = entities[0]
    if len(entities) == 1 and not hasattr(e, "GetPoint") and e.GetCurve().IsCircle():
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


def dimension(model, view, *entities, at=None, kind="smart"):
    """Dimension one or two entities shown in `view`: edges, faces or vertices of the view's model (e.g.
    `part.edges.radius(5*mm)`, or `view_edges(view)`). kind: 'smart' (what SOLIDWORKS picks: length,
    distance, radius of an arc), 'horizontal', 'vertical', 'diameter', 'radius'. at: text position on the
    sheet (default: circles get a 45 deg leader, others go outside the view beyond the dimensions already
    on that side). Returns the IDisplayDimension;
    `dimension_value(dd)` reads it in m."""
    if kind not in _DIMENSION:
        raise ValueError(f"unknown dimension kind {kind!r} (use {', '.join(_DIMENSION)})")
    if not 1 <= len(entities) <= 2:
        raise ValueError("dimension needs one or two entities")
    _activate(model)
    if at is None:
        at = _dimension_place(view, entities, kind)
    drw = _drawing(model)
    drw.ActivateView(view.Name)
    model.doc.ClearSelection2(True)
    for i, e in enumerate(entities):
        if not view.SelectEntity(e, i > 0):
            raise FeatureError(f"entity {i + 1} is not shown in view {view.Name!r}")
    dd = getattr(model.doc, _DIMENSION[kind])(at[0], at[1], 0)
    model.doc.ClearSelection2(True)
    if dd is None:
        raise FeatureError(f"{kind} dimension of the selected entities failed")
    return dd


def dimension_value(display_dimension):
    """Value of a drawing dimension in SI units (m, rad), whatever the drawing's units."""
    return display_dimension.GetDimension2(0).SystemValue


def view_edges(view):
    """Edges visible in a drawing view, as an `Edges` query (geometry in the view model's coordinates)."""
    from swpy.model import Edges
    return Edges(view.GetVisibleEntities2(None, _c.swViewEntityType_e.swViewEntityType_Edge) or [])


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
    Returns the ICenterLine."""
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


def _bom_template():
    sw = _sw()
    roots = [p for p in (sw.GetUserPreferenceStringValue(_c.swUserPreferenceStringValue_e.swFileLocationsBOMTemplates)
                         or "").split(";") if p]
    root = _install_dir(sw)
    roots.append(os.path.join(root, "lang", sw.GetCurrentLanguage() or "english"))
    roots.append(os.path.join(root, "lang", "english"))
    for root in roots:
        path = os.path.join(root, "bom-standard.sldbomtbt")
        if os.path.isfile(path):
            return path
    raise FeatureError("no BOM template found: pass template=")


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


def balloons(model, view, *, layout="square"):
    """Balloon every component visible in `view` once (insert the BOM first: the balloons show its item
    numbers). layout: 'square', 'circle', 'top', 'bottom', 'right', 'left'. Returns (item number,
    component name) for every balloon of the view."""
    if layout not in _BALLOON_LAYOUT:
        raise ValueError(f"unknown balloon layout {layout!r} (use {', '.join(_BALLOON_LAYOUT)})")
    _activate(model)
    model.doc.ClearSelection2(True)
    if not model.doc.Extension.SelectByID2(view.Name, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0):
        raise FeatureError(f"cannot select view {view.Name!r}")
    drw = _drawing(model)
    opts = drw.CreateAutoBalloonOptions()
    opts.Layout = _BALLOON_LAYOUT[layout]
    opts.IgnoreMultiple = True
    made = drw.AutoBalloon5(opts)
    model.doc.ClearSelection2(True)
    if not made:
        raise FeatureError(f"no balloons in {view.Name!r} (does it show assembly components?)")
    out = []
    for a in _annotations(view, _c.swAnnotationType_e.swNote):
        n = a.GetSpecificAnnotation()
        if n.IsBomBalloon():
            comps = [e.GetComponent() for e in (a.GetAttachedEntities3() or [])]
            out.append((n.GetText(), next((c.Name2 for c in comps if c is not None), None)))
    return out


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


from swpy.build import _diagnose_module  # noqa: E402

_diagnose_module(globals())
