"""SOLIDWORKS Toolbox standard parts: look up types and sizes, and generate sized copies of the Toolbox
master parts in a folder of your own.

    toolbox.find("GB/T 6170")                        # -> 'Hexagon nuts, style 1--...GB/T 6170-2000'
    toolbox.sizes("GB/T 70.1")                       # ['M1.6', 'M2', ...]
    toolbox.options("GB/T 70.1", "M6")               # {'length': ['8', '10', ...], 'thread_display': [...]}
    p = toolbox.part("GB/T 70.1", "M6", r"C:\\work\\fasteners", length=20)
    asm.add_component(p.path, config=p.config)

SOLIDWORKS has no API for sizing Toolbox parts; the Toolbox add-in does it from its database. That
database (swbrowser.sldedb, SQLite) describes every part type completely: the master part file, the
size table, and for each configuration item the master dimension it drives and the expression giving
its value. This module reads the database read-only and applies it with the ordinary API: copy the
master to your folder, add a configuration, set the dimensions, switch the thread display features.
Nothing is written to the Toolbox folder and no dimension data is kept here.

The database format is undocumented; `DB_MAJOR` is the database version this module understands, and
any other major version raises ToolboxError (SOLIDWORKS raises the major version when programs must
change with the database).
"""
import math
import os
import re
import shutil
import sqlite3
import stat
from collections import namedtuple

from swpy import swconst as _c
from swpy.build import FeatureError

DB_MAJOR = 29
THREAD_DISPLAY = "Cosmetic"          # default for the 'Thread Display' item (Simplified/Cosmetic/Schematic)
_UNIT = {"MILLIMETER": 0.001, "INCH": 0.0254}

Part = namedtuple("Part", "path config values")


class ToolboxError(FeatureError):
    """The Toolbox database is missing, of an unknown version, or describes something not understood."""


# -- database -------------------------------------------------------------------------------------------

def _sw():
    from swpy import _host
    return _host._sw


def data_folder():
    """The Toolbox data folder ('...\\SOLIDWORKS Data'), from the SOLIDWORKS Hole Wizard/Toolbox option."""
    db_dir = _sw().GetUserPreferenceStringValue(_c.swUserPreferenceStringValue_e.swHoleWizardToolBoxFolder)
    root = os.path.dirname(os.path.dirname(os.path.normpath(db_dir))) if db_dir else ""
    if not root or not os.path.isdir(os.path.join(root, "browser")):
        raise ToolboxError(f"no Toolbox data folder (Hole Wizard/Toolbox option: {db_dir!r})")
    return root


def _norm(name):
    return re.sub(r"[^0-9a-z]+", "_", str(name).lower()).strip("_")


def _same(a, b):
    a, b = str(a).strip(), str(b).strip()
    if a.lower() == b.lower():
        return True
    try:
        return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-9)
    except ValueError:
        return False


def _col(row, name):
    name = name.strip().lower()
    for k, v in row.items():
        if k.strip().lower() == name:
            return "" if v is None else v
    raise ToolboxError(f"no column {name!r} (have {', '.join(row)})")


class Database:
    """Read-only view of a Toolbox database. `Database()` opens the one SOLIDWORKS is set up to use;
    `Database(path)` opens a given swbrowser.sldedb (no SOLIDWORKS needed)."""

    def __init__(self, path=None):
        if path is None:
            root = data_folder()
            path = os.path.join(_sw().GetUserPreferenceStringValue(
                _c.swUserPreferenceStringValue_e.swHoleWizardToolBoxFolder), "swbrowser.sldedb")
        else:
            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(path))))
        if not os.path.isfile(path):
            raise ToolboxError(f"no Toolbox database at {path}")
        self.path, self.root = path, root
        self._db = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
        self._tables = {n.lower(): n for (n,) in self._db.execute("select name from sqlite_master where type='table'")}
        self.version = self._db.execute("select * from VERSION").fetchone()[0]
        if int(float(self.version)) != DB_MAJOR:
            raise ToolboxError(f"Toolbox database version {self.version} (this swpy understands {DB_MAJOR}.x)")
        self._cache = {}

    def rows(self, table):
        """Enabled rows of a table as dicts (cached)."""
        key = table.lower()
        if key not in self._cache:
            if key not in self._tables:
                raise ToolboxError(f"no table {table!r} in the Toolbox database")
            cur = self._db.execute(f'select * from "{self._tables[key]}"')
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur]
            self._cache[key] = [r for r in rows if r.get("enabled", 1) not in (0, "0")]
        return self._cache[key]

    def standards(self):
        """{name: row} of the installed Toolbox standards ('GB', 'ISO', 'DIN', 'Ansi Metric' ...)."""
        return {r["Name"]: r for r in self.rows("Standards") if r.get("Installed", 1) and r.get("IsToolbox", 1)}

    def _standard(self, standard):
        stds = self.standards()
        if standard not in stds:
            raise ValueError(f"unknown Toolbox standard {standard!r} (use {', '.join(stds)})")
        return stds[standard]

    def types(self, standard="GB"):
        """{part type name: row} of a standard; the row has Filename, ConfigurationTable, DataTable."""
        std = self._standard(standard)
        out = {}
        groups = self.rows(std["TypeID"])
        for table in sorted({g["CategoryID"] for g in groups}):
            if table.lower() not in self._tables:
                continue
            for r in self.rows(table):
                if r.get("Filename") and r.get("ConfigurationTable") and r.get("DataTable"):
                    out.setdefault(r["Name"].strip(), dict(r, _table=table))
        return out

    def type(self, name, standard="GB"):
        """The part type whose name is `name` or uniquely contains it ('GB/T 6170'; spaces ignored)."""
        types = self.types(standard)
        if name in types:
            return name, types[name]
        squash = lambda text: re.sub(r"\s+", "", text).lower()          # 'GB/T 70.1' finds 'GB/T70.1-2000'
        hits = [n for n in types if squash(name) in squash(n)]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} {standard} Toolbox types match {name!r}"
                             + (f": {'; '.join(hits[:8])}" if hits else ""))
        return hits[0], types[hits[0]]

    def table(self, standard, name):
        """A '+CFG_...' / '+DATA_...' table reference resolved to the standard's table name."""
        return self._standard(standard)["TableNamePrefix"] + name.lstrip("+")


_db = None


def database():
    """The (cached) Database SOLIDWORKS is set up to use."""
    global _db
    if _db is None:
        _db = Database()
    return _db


# -- configuration items --------------------------------------------------------------------------------

_GRID = re.compile(r"<grid(\d+)>", re.I)
_IF = re.compile(r"\$IF\$(.*?)\$ENDIF\$", re.S | re.I)
_CTRL = re.compile(r"Controller@(\w+)", re.I)
_CHOOSABLE = {"string_combo", "numeric_combo", "numeric_edit_combo", "string_edit_combo"}


class _Evaluator:
    def __init__(self, db, standard, type_name, size, choices, lenient=False):
        self.db, self.standard, self.lenient = db, standard, lenient
        self.name, self.type = db.type(type_name, standard)
        self.items = sorted(({**r, "Grid_Item_Number": abs(r["Grid_Item_Number"])}   # '-170' is <grid170>
                             for r in db.rows(db.table(standard, self.type["ConfigurationTable"]))),
                            key=lambda r: r["Grid_Item_Number"])
        self.main = db.rows(db.table(standard, self.type["DataTable"]))
        self.numbers = {i["Grid_Item_Number"] for i in self.items}
        self.size, self.choices = size, {_norm(k): v for k, v in choices.items()}
        self.values, self.rows, self.kinds, self.allowed = {}, {}, {}, {}
        self.where = f"{standard} '{self.name}'"

    # text substitution ------------------------------------------------------------------------------
    def _grid(self, text):
        def one(m):
            n = int(m.group(1))
            if n not in self.numbers:
                return ""                        # the vendor data refers to an item that is not there
            if n not in self.values:
                raise KeyError(n)
            return str(self.values[n])
        return _GRID.sub(one, text)

    def _controller(self, text):
        return _CTRL.sub(lambda m: str(_col(self.rows[self.controller], m.group(1))).strip(), text)

    @staticmethod
    def _if(text):
        def one(m):
            for branch in m.group(1).split("|"):
                cond, _, value = branch.partition(":")
                a, _, b = cond.partition("=")
                if _same(a, b):
                    return value
            return ""
        return _IF.sub(one, text)

    def _text(self, text):
        return self._if(self._controller(self._grid(text or "")))

    @staticmethod
    def _fill(text, row):
        text = re.sub(r"\[~[^\]=]+\]", "", text)      # [~COL]: an alternative choice, not the default value
        return re.sub(r"\[([^\]=]+)\]", lambda m: str(_col(row, m.group(1))).strip(), text)

    # evaluation -------------------------------------------------------------------------------------
    def run(self):
        known = {_norm(i["Grid_Item_Name"]) for i in self.items} - {""}
        unknown = set(self.choices) - known
        if unknown:
            raise ValueError(f"{self.where}: no option {', '.join(sorted(unknown))} "
                             f"(items: {', '.join(sorted(known))})")
        ctrl = [i for i in self.items if i["Controller"] not in (0, "0", None, "")]
        if len(ctrl) != 1:
            raise ToolboxError(f"{self.where}: {len(ctrl)} controller items")
        self.controller = ctrl[0]["Grid_Item_Number"]
        template = (ctrl[0]["ValueList"] or "").strip()
        if not re.fullmatch(r"\{[^{}<>$]*\[[^\]]+\][^{}<>$]*\}", template):
            raise ToolboxError(f"{self.where}: controller value {template!r} not understood")
        size_of = lambda r: self._fill(template[1:-1], r).strip()          # '[SIZE]', '[size]x[pitch]' ...
        ordered = self._sorted(self.main, None)
        self.sizes = [size_of(r) for r in ordered]
        if self.size is None:
            return self
        row = next((r for r in ordered if _same(size_of(r), self.size)), None)
        if row is None:
            raise ValueError(f"{self.where} has no size {self.size!r} (use {', '.join(self.sizes)})")
        self.rows[self.controller] = row
        self.values[self.controller] = size_of(row)
        self.kinds[self.controller] = "controller"
        pending = [i for i in self.items if i["Grid_Item_Number"] != self.controller]
        while pending:
            done = []
            for item in pending:
                try:
                    self._item(item)
                    done.append(item)
                except KeyError as e:
                    if not isinstance(e.args[0], int):
                        raise
            if not done:
                waiting = {i["Grid_Item_Number"]: i["Grid_Item_Name"] for i in pending}
                raise ToolboxError(f"{self.where}: items {waiting} depend on each other")
            pending = [i for i in pending if i not in done]
        unused = set(self.choices) - {_norm(i["Grid_Item_Name"]) for i in self.items if self.kinds.get(i["Grid_Item_Number"]) == "choice"}
        if unused:
            raise ValueError(f"{self.where}: no choice {', '.join(sorted(unused))} "
                             f"(options: {', '.join(self.option_names()) or 'none'})")
        return self

    def option_names(self):
        return [_norm(i["Grid_Item_Name"]) for i in self.items if self.kinds.get(i["Grid_Item_Number"]) == "choice"]

    @staticmethod
    def _sorted(rows, order_by):
        def key(r):
            if order_by:
                m = re.fullmatch(r"C(?:DBL|INT)\((\w+)\)", order_by.strip(), re.I)
                v = _col(r, m.group(1) if m else order_by)
                try:
                    return (0, float(v), "")
                except ValueError:
                    return (1, 0.0, str(v))
            for k in ("SORT", "OrderID", "key"):
                try:
                    return (0, float(_col(r, k)), "")
                except (ToolboxError, ValueError, TypeError):
                    continue
            return (0, 0.0, "")
        return sorted(rows, key=key)

    def _item(self, item):
        n = item["Grid_Item_Number"]
        kind = self._text(item["Grid_Item_Type"] or "").strip("{} ").lower()
        source = (item["AltDataSource"] or "").strip()
        values = (item["ValueList"] or "").strip()
        row = self.rows[self.controller]
        if source:
            rows = self.db.rows(self.db.table(self.standard, source))
            filters = re.findall(r"\[([^=\]]+)=([^\]]*)\]", self._text(item["RelationField"]))
            rows = [r for r in rows if all(_same(_col(r, f), v) for f, v in filters)]
            rows = self._sorted(rows, item["OrderBy"])
            inner = self._grid(values)
            options = [self._fill(inner, r).strip("{}").strip() for r in rows]
            choice_key = _norm(item["Grid_Item_Name"])
            if kind in _CHOOSABLE and choice_key:
                self.kinds[n] = "choice"
                self.allowed[n] = options
                wanted = self.choices.get(choice_key)
                if wanted is None and choice_key == "thread_display" and THREAD_DISPLAY in options:
                    wanted = THREAD_DISPLAY
                if wanted is None and not options and self.lenient:
                    self.values[n], self.kinds[n] = "", "missing"
                    return
                if wanted is None:
                    if len(options) != 1 and item["Dimension"] and not self.lenient:
                        raise ValueError(f"{self.where} {self.size}: choose {choice_key}= one of {options}")
                    wanted = options[0] if options else None
                hits = [r for r, o in zip(rows, options) if _same(o, wanted)]
                if not hits:
                    raise ValueError(f"{self.where} {self.size}: {choice_key}={wanted!r} not available "
                                     f"(use {', '.join(options)})")
                row = hits[0]
            elif rows:
                row = rows[0]
            else:
                self.values[n], self.kinds[n] = "", "missing"
                return
            self.rows[n] = row
        value = self._if(self._fill(self._controller(self._grid(values)), row)).strip()
        value = value[1:-1] if value.startswith("{") and value.endswith("}") else value
        choice_key = _norm(item["Grid_Item_Name"])
        if not source and kind in _CHOOSABLE and choice_key and "," in value:
            options = [v.strip() for v in value.split(",")]                 # a literal list of choices
            self.kinds[n], self.allowed[n] = "choice", options
            wanted = self.choices.get(choice_key, options[0])
            hit = next((o for o in options if _same(o, wanted)), None)
            if hit is None:
                raise ValueError(f"{self.where} {self.size}: {choice_key}={wanted!r} not available "
                                 f"(use {', '.join(options)})")
            value = hit
        self.values[n] = value
        self.kinds.setdefault(n, kind)

    # results ----------------------------------------------------------------------------------------
    def dimensions(self):
        """{dimension full name: value in table units} of the items that drive master dimensions."""
        out = {}
        for item in self.items:
            dim, n = (item["Dimension"] or "").strip(), item["Grid_Item_Number"]
            if not dim or dim.upper() == "SUPPRESSION" or self.kinds.get(n) == "missing":
                continue
            text = self.values.get(n, "")
            try:
                out[dim] = (float(text), bool(item["NoUnitConversion"]))
            except ValueError:
                raise ToolboxError(f"{self.where}: {dim} gets non-numeric {text!r}") from None
        return out

    def suppression(self):
        """(features to unsuppress, features to suppress) from the SUPPRESSION items."""
        on, off = [], []
        for item in self.items:
            if (item["Dimension"] or "").strip().upper() != "SUPPRESSION":
                continue
            row = self.rows.get(item["Grid_Item_Number"])
            if row is None:
                continue
            for target, column in ((on, item["OnFeatures"]), (off, item["OffFeatures"])):
                m = re.fullmatch(r"\[(\w+)\]", (column or "").strip())
                text = str(_col(row, m.group(1))) if m else (column or "")
                target.extend(f.strip() for f in text.split(",") if f.strip())
        return on, off

    def named(self):
        """{normalised item name: value} of the named items (size, length, designation ...)."""
        out = {}
        for item in self.items:
            key = _norm(item["Grid_Item_Name"])
            if key and item["Grid_Item_Number"] in self.values:
                out.setdefault(key, self.values[item["Grid_Item_Number"]])
        return out

    def by_number(self, n):
        return self.values.get(n, "")


def _evaluate(type_name, size, standard, choices, db=None):
    return _Evaluator(db or database(), standard, type_name, size, choices).run()


# -- public lookups -------------------------------------------------------------------------------------

def standards():
    """Installed Toolbox standards ('GB', 'ISO', 'DIN', 'Ansi Metric' ...)."""
    return list(database().standards())


def types(standard="GB", contains=""):
    """Names of the Toolbox part types of a standard, optionally filtered by a substring."""
    squash = lambda text: re.sub(r"\s+", "", text).lower()
    return [n for n in database().types(standard) if squash(contains) in squash(n)]


def find(name, standard="GB"):
    """The full type name that is `name` or uniquely contains it ('GB/T 6170' -> 'Hexagon nuts ...')."""
    return database().type(name, standard)[0]


def master(name, standard="GB"):
    """Path of the Toolbox master part of a type (read it, never write to it)."""
    db = database()
    t = db.type(name, standard)[1]
    return os.path.join(db.root, "browser", t["Filename"])


def sizes(name, standard="GB"):
    """Sizes of a part type, in table order ('M1.6', 'M2', ...)."""
    return _evaluate(name, None, standard, {}).sizes


def options(name, size, standard="GB", **choices):
    """{option: allowed values} of a size (e.g. length, thread_display, production_grade); `choices`
    narrows options that depend on others."""
    e = _Evaluator(database(), standard, name, size, choices, lenient=True).run()
    return {_norm(i["Grid_Item_Name"]): e.allowed[i["Grid_Item_Number"]] for i in e.items
            if i["Grid_Item_Number"] in e.allowed}


def values(name, size, standard="GB", **choices):
    """The evaluated configuration of a size: {'configuration', 'dimensions' (name: value in mm or inch),
    'unsuppress', 'suppress', 'designation', and every named item}."""
    e = _evaluate(name, size, standard, choices)
    on, off = e.suppression()
    out = dict(e.named())
    out.update(configuration=e.by_number(999) or f"{e.name} {size}", unsuppress=on, suppress=off,
               dimensions={k: v for k, (v, _) in e.dimensions().items()},
               designation=e.by_number(1001) or e.by_number(910) or e.by_number(900) or size)
    return out


# -- generating parts -----------------------------------------------------------------------------------

def _units(db, standard, t):
    units = (t.get("DataTableUnits") or t.get("PartUnits") or db.standards()[standard]["DefaultUnits"] or "").upper()
    if units not in _UNIT:
        raise ToolboxError(f"{standard} '{t['Name']}': unknown table units {units!r}")
    return _UNIT[units]


def _set_dimension(doc, name, value, raw, scale):
    dim = doc.Parameter(name)
    if dim is None:
        raise ToolboxError(f"the master part has no dimension {name!r}")
    kind = dim.GetType()
    if raw or kind == _c.swDimensionParamType_e.swDimensionParamTypeInteger:
        target = value
        ok = dim.SetValue3(value, _c.swSetValueInConfiguration_e.swSetValue_InThisConfiguration, None)
        got = dim.GetValue3(_c.swInConfigurationOpts_e.swThisConfiguration, None)[0]
    else:
        target = math.radians(value) if kind == _c.swDimensionParamType_e.swDimensionParamTypeDoubleAngular \
            else value * scale
        ok = dim.SetSystemValue3(target, _c.swSetValueInConfiguration_e.swSetValue_InThisConfiguration, None)
        got = dim.GetSystemValue3(_c.swInConfigurationOpts_e.swThisConfiguration, None)[0]
    if ok != _c.swSetValueReturnStatus_e.swSetValue_Successful or not math.isclose(got, target, abs_tol=1e-9):
        raise ToolboxError(f"setting {name} to {value} failed (status {ok}, reads {got})")


def _suppress(doc, names, suppressed):
    state = _c.swFeatureSuppressionAction_e
    for name in names:
        f = doc.FeatureByName(name)
        if f is None:
            raise ToolboxError(f"the master part has no feature {name!r}")
        f.SetSuppression2(state.swSuppressFeature if suppressed else state.swUnSuppressFeature,
                          _c.swInConfigurationOpts_e.swThisConfiguration, None)
        if f.IsSuppressed2(_c.swInConfigurationOpts_e.swThisConfiguration, None)[0] != suppressed:
            raise ToolboxError(f"{'suppressing' if suppressed else 'unsuppressing'} {name} failed")


def part(name, size, folder, *, standard="GB", toolbox_flag="copied", **choices):
    """Generate (or reuse) size `size` of a Toolbox part type in `folder`: the master is copied there
    once, and each size becomes a configuration named as Toolbox names it. `choices` are the type's
    options (`options()`), e.g. length=20 or thread_display='Schematic'. Configuration custom
    properties: Designation, Description, Size, Material (as the database words them).
    toolbox_flag: 'copied' (default: a copy SOLIDWORKS still knows came from Toolbox), 'standard' (a
    Toolbox part) or 'none' (an ordinary part). Returns Part(path, config, values)."""
    from swpy.model import Model
    flags = {"none": _c.swToolBoxPartType_e.swNotAToolboxPart,
             "standard": _c.swToolBoxPartType_e.swToolboxStandardPart,
             "copied": _c.swToolBoxPartType_e.swToolboxCopiedPart}
    if toolbox_flag not in flags:
        raise ValueError(f"toolbox_flag must be one of {', '.join(flags)}")
    db = database()
    full, t = db.type(name, standard)
    e = _evaluate(full, size, standard, choices, db)
    vals = values(full, size, standard, **choices)
    config, scale = vals["configuration"], _units(db, standard, t)
    src = os.path.join(db.root, "browser", t["Filename"])
    folder = os.path.abspath(folder)
    if os.path.normcase(folder).startswith(os.path.normcase(os.path.join(db.root, "browser"))):
        raise ValueError("generate parts outside the Toolbox folder (its master parts must stay unchanged)")
    if not os.path.isfile(src):
        raise ToolboxError(f"Toolbox master part missing: {src}")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, os.path.basename(src))
    if not os.path.exists(path):
        shutil.copyfile(src, path)
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    sw = _sw()
    doc = sw.GetOpenDocumentByName(path)
    opened = doc is None
    if opened:
        doc, err, _ = sw.OpenDoc6(path, _c.swDocumentTypes_e.swDocPART, _c.swOpenDocOptions_e.swOpenDocOptions_Silent,
                                  "", 0, 0)
        if doc is None:
            raise ToolboxError(f"cannot open {path} (error {err})")
    try:
        if doc.IsOpenedReadOnly():
            raise ToolboxError(f"{path} is open read-only")
        dims = e.dimensions()
        if doc.GetConfigurationByName(config) is None:
            if doc.GetConfigurationByName("Default") is not None:
                doc.ShowConfiguration2("Default")
            if doc.ConfigurationManager.AddConfiguration2(config, "", "", 0, "", "", True) is None:
                raise ToolboxError(f"adding configuration {config!r} failed")
        else:
            doc.ShowConfiguration2(config)               # False when it is already the active one
            if doc.ConfigurationManager.ActiveConfiguration.Name != config:
                raise ToolboxError(f"cannot activate configuration {config!r}")
        for dim, (value, raw) in dims.items():
            _set_dimension(doc, dim, value, raw, scale)
        _suppress(doc, vals["unsuppress"], False)
        _suppress(doc, vals["suppress"], True)
        model = Model(doc)
        props = model.props.config(config)
        for key, text in (("Designation", vals["designation"]), ("Description", e.by_number(920)),
                          ("Size", e.by_number(900) or size), ("Material", e.by_number(930))):
            if text:
                props[key] = text
        doc.Extension.ToolboxPartType = flags[toolbox_flag]
        if not doc.ForceRebuild3(False):
            raise ToolboxError(f"{os.path.basename(path)} [{config}] does not rebuild")
        bad = [(f.Name, f.GetErrorCode2()[0]) for f in model.features() if f.GetErrorCode2()[0]
               and not f.IsSuppressed2(_c.swInConfigurationOpts_e.swThisConfiguration, None)[0]]
        if bad:
            raise ToolboxError(f"{os.path.basename(path)} [{config}] rebuild errors: {bad}")
        model.save()
    finally:
        if opened:
            sw.CloseDoc(doc.GetTitle())
    return Part(path, config, vals)
