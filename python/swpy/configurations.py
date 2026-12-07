"""Configurations and design tables. Used through `Model`.

Configurations go through the configuration API and need no Excel:

    part.add_configuration("Long", parent="Default")           # derived configuration
    part.set_configuration_params("Long", {"D1@Boss-Extrude1": 25 * mm, "$STATE@Cut-Extrude1": True,
                                           "$DESCRIPTION": "long version"})
    part.configuration_params("Long")    # {"D1@Boss-Extrude1": "25.000000", "$STATE@Cut-Extrude1": "S", ...}
    part.update_configuration("Long", part_number="BR-025")

Parameter names are SOLIDWORKS' design-table headers: `D1@Feature` dimensions, `$STATE@feature`
(S/U) and `$STATE@comp<n>` (R/S), `$CONFIGURATION@comp<n>`, `$DESCRIPTION`, `$PARTNUMBER`,
`$COMMENT`, `$PRP@property`, `$COLOR`, ... Values are text in the table's convention: a number on a
dimension is in the document's units unless the text gives one ("25mm", "30deg"). Python values are
converted: a float on a dimension is SI (m, rad) and written with its unit, a bool on `$STATE` means
suppressed. `component_ref(component)` gives the `comp<n>` part of an assembly header.

Design tables are Excel workbooks embedded in the document, so they need Excel installed, driven
from SOLIDWORKS' thread. A broken Excel add-in that pops up a dialog while the embedded workbook
opens stalls the call; disable it in Excel. Creating a table takes a few seconds.
"""
import math
import time

from swpy.build import FeatureError

_BOM_USER = 8           # swBOMPartNumber_UserSpecified
_BOM_DOCUMENT = 1       # swBOMPartNumber_DocumentName


def _config(model, name):
    cfg = model.doc.GetConfigurationByName(name)
    if cfg is None:
        raise KeyError(name)
    return cfg


def component_ref(component) -> str:
    """'bracket<2>' for component bracket-2, as assembly headers name it ($STATE@bracket<2>)."""
    name = getattr(component, "Name2", component)
    base, _, n = name.rpartition("-")
    if not base or not n.isdigit():
        raise ValueError(f"not a component instance name: {name!r}")
    return f"{base.rpartition('/')[2]}<{n}>"


def _text(model, header, value):
    """Python value -> table text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    h = header.upper()
    if isinstance(value, bool):
        if not h.startswith("$STATE@"):
            raise TypeError(f"a bool only fits a $STATE header, not {header!r}")
        return "S" if value else ("R" if header.endswith(">") else "U")
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError(f"{header}: value must be finite")
        if h.startswith("$"):
            return str(int(value)) if float(value).is_integer() else repr(float(value))
        dim = model.doc.Parameter(header)
        if dim is None:
            raise KeyError(header)
        kind = dim.GetType()
        if kind == 0:                                     # linear: SI metres
            return f"{float(value)!r}m"
        if kind == 1:                                     # angular: SI radians
            return f"{math.degrees(value)!r}deg"
        return str(value)
    raise TypeError(f"{header}: unsupported value {value!r}")


# ---------------------------------------------------------------- configurations

def add(model, name, *, activate=True, comment="", description="", parent=None):
    if not name or model.doc.GetConfigurationByName(name) is not None:
        raise ValueError("configuration name must be nonempty and unique")
    if parent is not None:
        _config(model, parent)
    cfg = model.doc.ConfigurationManager.AddConfiguration2(
        name, comment, "", 0 if activate else 128, parent or "", description, True)
    if cfg is None:
        raise FeatureError(f"cannot create configuration {name!r}")
    return cfg


def info(model, name=None) -> dict:
    cfg = _config(model, name or model.active_configuration)
    parent = cfg.GetParent()
    return {
        "name": cfg.Name,
        "description": cfg.Description,
        "comment": cfg.Comment,
        "part_number": cfg.AlternateName if cfg.UseAlternateNameInBOM else None,
        "parent": None if parent is None else parent.Name,
        "children": [c.Name for c in (cfg.GetChildren() or [])],
        "derived": bool(cfg.IsDerived()),
        "active": cfg.Name == model.active_configuration,
    }


def rename(model, old, new):
    cfg = _config(model, old)
    if not new or (new != old and model.doc.GetConfigurationByName(new) is not None):
        raise ValueError("configuration name must be nonempty and unique")
    cfg.Name = new
    if cfg.Name != new:
        raise FeatureError(f"cannot rename configuration {old!r} to {new!r}")


_KEEP = object()


def update(model, name, *, description=_KEEP, comment=_KEEP, part_number=_KEEP):
    cfg = _config(model, name)
    if description is not _KEEP:
        cfg.Description = description or ""
    if comment is not _KEEP:
        cfg.Comment = comment or ""
    if part_number is not _KEEP:
        if part_number:
            cfg.AlternateName = part_number
            cfg.UseAlternateNameInBOM = True
        else:
            cfg.UseAlternateNameInBOM = False
            cfg.BOMPartNoSource = _BOM_DOCUMENT
    model.doc.SetSaveFlag()
    return info(model, name)


def params(model, name=None) -> dict:
    name = name or model.active_configuration
    _config(model, name)
    r = model.doc.ConfigurationManager.GetConfigurationParams(name)
    ok, names, values = r if isinstance(r, tuple) else (r, None, None)
    if not ok:
        raise FeatureError(f"cannot read parameters of configuration {name!r}")
    return dict(zip(names or [], values or []))


def set_params(model, name, values: dict):
    if not name:
        raise ValueError("configuration name must be nonempty")
    if not values:
        raise ValueError("give parameters to set")
    names = list(values)
    texts = [_text(model, h, values[h]) for h in names]
    if model.doc.GetConfigurationByName(name) is None:
        # SetConfigurationParams would create it as a design-table configuration, which a later
        # design-table update offers to delete in a modal prompt
        add(model, name, activate=False)
    cm = model.doc.ConfigurationManager
    r = cm.SetConfigurationParams(name, names, texts)
    if not (r[0] if isinstance(r, tuple) else r):
        bad = [h for h, t in zip(names, texts)
               if not _first(cm.SetConfigurationParams(name, [h], [t]))]
        raise FeatureError(f"configuration {name!r}: SOLIDWORKS refused {bad or names}")
    model._changed()
    return params(model, name)


def _first(r):
    return r[0] if isinstance(r, tuple) else r


# ---------------------------------------------------------------- design tables

def _pump(n=25):
    """Let the embedded Excel and SOLIDWORKS exchange OLE messages."""
    import clr
    clr.AddReference("System.Windows.Forms")
    from System.Windows.Forms import Application
    for _ in range(n):
        Application.DoEvents()
        time.sleep(0.02)


def _column(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


class DesignTable:
    """The document's design table (`Model.design_table()`). Rows are
    {configuration: {header: text}}; cells read back as SOLIDWORKS stores them."""

    def __init__(self, model):
        self._m = model

    @property
    def _dt(self):
        dt = self._m.doc.GetDesignTable()
        if dt is None or not self._m.doc.Extension.HasDesignTable():
            raise FeatureError("the document has no design table")
        return dt

    def _grid(self, dt):
        """[[header row], [name, cells...], ...] from the worksheet (the table's own row and column
        counts are not refreshed after rows are added); stops at the first empty header or name."""
        values = _sheet_values(dt)
        heads = values[1] if len(values) > 1 else [""]
        width = next((i for i, h in enumerate(heads) if i and not h), len(heads))
        grid = [[""] + heads[1:width]]
        for row in values[2:]:
            if not row or not row[0]:
                break
            grid.append((row + [""] * width)[:width])
        return grid

    def _read(self):
        dt = self._dt
        dt.Attach()
        _pump()
        try:
            return self._grid(dt)
        finally:
            dt.Detach()
            _pump()

    def headers(self) -> list:
        return self._read()[0][1:]

    def rows(self) -> dict:
        grid = self._read()
        heads = grid[0][1:]
        return {row[0]: dict(zip(heads, row[1:])) for row in grid[1:] if row and row[0]}

    def update(self, rows: dict):
        """Merge rows into the table: new headers and configurations are appended, None clears a
        cell. SOLIDWORKS creates the configurations and applies the table."""
        _check_rows(rows)
        dt = self._dt
        dt.Attach()
        _pump()
        try:
            grid = self._grid(dt)
            heads = [h for h in grid[0][1:]]
            names = [r[0] for r in grid[1:]]
            cells = []
            for cfg, values in rows.items():
                if cfg not in names:
                    names.append(cfg)
                    cells.append((f"A{len(names) + 2}", cfg))
                r = names.index(cfg) + 3
                for h, v in values.items():
                    if h not in heads:
                        heads.append(h)
                        cells.append((f"{_column(len(heads))}2", h))
                    cells.append((f"{_column(heads.index(h) + 1)}{r}", _text(self._m, h, v)))
            _write(dt, cells)
        finally:
            dt.Detach()
            _pump()
        self._m.doc.SetSaveFlag()
        return self.rows()

    def export(self, path):
        """Save the table as an Excel file (.xlsx or .xls)."""
        import os
        path = os.path.abspath(path)
        if not path.lower().endswith((".xlsx", ".xls")):
            raise ValueError("export path must end in .xlsx or .xls")
        if not self._dt.SaveAsExcelFile(path) or not os.path.exists(path):
            raise FeatureError(f"cannot export the design table to {path}")
        return path

    def delete(self):
        """Delete the table; the configurations it made stay."""
        self._dt
        self._m.doc.DeleteDesignTable()
        if self._m.doc.Extension.HasDesignTable():
            raise FeatureError("cannot delete the design table")

    def __repr__(self):
        return f"<DesignTable {self.headers()}>"


def _check_rows(rows):
    if not rows or not isinstance(rows, dict):
        raise ValueError("rows must be a nonempty {configuration: {header: value}} dict")
    for cfg, values in rows.items():
        if not cfg or not isinstance(cfg, str) or not isinstance(values, dict):
            raise ValueError("rows must be a nonempty {configuration: {header: value}} dict")
        if any(not h or not isinstance(h, str) for h in values):
            raise ValueError(f"row {cfg!r}: headers must be nonempty strings")


def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    return str(v)


def _sheet_values(dt):
    """The used range of the attached table's worksheet as rows of text (row 1 is the title)."""
    from System.Reflection import BindingFlags
    from System.Runtime.InteropServices import Marshal
    from swpy.com import unwrap
    raw = dt.Worksheet
    if raw is None:
        raise FeatureError("the design table's worksheet is not available (is Excel installed?)")
    ws = unwrap(raw)
    get = BindingFlags.GetProperty
    try:
        used = ws.GetType().InvokeMember("UsedRange", get, None, ws, None)
        top = used.GetType().InvokeMember("Row", get, None, used, None)
        left = used.GetType().InvokeMember("Column", get, None, used, None)
        data = used.GetType().InvokeMember("Value2", get, None, used, None)
        Marshal.ReleaseComObject(used)
    finally:
        Marshal.ReleaseComObject(ws)
    if data is None or not hasattr(data, "GetLength"):
        return [[_cell_text(data)]] if top == 1 and left == 1 else []
    n, m = data.GetLength(0), data.GetLength(1)
    lo0, lo1 = data.GetLowerBound(0), data.GetLowerBound(1)
    rows = [[""] * (left - 1 + m) for _ in range(top - 1 + n)]
    for i in range(n):
        for j in range(m):
            rows[top - 1 + i][left - 1 + j] = _cell_text(data.GetValue(lo0 + i, lo1 + j))
    return rows


def _write(dt, cells):
    from System.Reflection import BindingFlags
    from System.Runtime.InteropServices import Marshal
    from swpy.com import unwrap
    raw = dt.Worksheet
    if raw is None:
        raise FeatureError("the design table's worksheet is not available (is Excel installed?)")
    ws = unwrap(raw)
    try:
        t = ws.GetType()
        for ref, value in cells:
            rng = t.InvokeMember("Range", BindingFlags.GetProperty, None, ws, [ref])
            rng.GetType().InvokeMember("Value2", BindingFlags.SetProperty, None, rng, [value])
            Marshal.ReleaseComObject(rng)
    finally:
        Marshal.ReleaseComObject(ws)
    if not dt.UpdateModel():
        raise FeatureError("SOLIDWORKS did not apply the design table")
    _pump()


def design_table(model):
    return DesignTable(model) if model.doc.Extension.HasDesignTable() else None


def create_design_table(model, rows: dict) -> DesignTable:
    _check_rows(rows)
    if model.doc.Extension.HasDesignTable():
        raise ValueError("the document already has a design table")
    texts = {cfg: {h: _text(model, h, v) for h, v in values.items()} for cfg, values in rows.items()}
    model.doc.InsertFamilyTableNew()
    _pump()
    dt = model.doc.GetDesignTable()
    if dt is None or not model.doc.Extension.HasDesignTable():
        raise FeatureError("cannot insert a design table (is Excel installed?)")
    if dt.IsActive():
        dt.UpdateTable(2, True)                         # swDesignTableUpdateOptions: close the edit
        _pump()
    heads = []
    for values in texts.values():
        heads += [h for h in values if h not in heads]
    cells = [(f"{_column(i + 1)}2", h) for i, h in enumerate(heads)]
    for r, (cfg, values) in enumerate(texts.items()):
        cells.append((f"A{r + 3}", cfg))
        cells += [(f"{_column(heads.index(h) + 1)}{r + 3}", t) for h, t in values.items()]
    dt.Attach()
    _pump()
    try:
        _write(dt, cells)
    except Exception:
        dt.Detach()
        _pump()
        model.doc.DeleteDesignTable()
        raise
    dt.Detach()
    _pump()
    model.doc.SetSaveFlag()
    return DesignTable(model)
