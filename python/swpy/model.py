"""Pythonic layer over a SOLIDWORKS document (L3).

    model = Model(doc)
    model.dims["D1@Boss-Extrude1"] = 30 * mm      # rebuilds (unless inside batch)
    model.globals["Width"] = 120 * mm
    with model.batch():                            # many edits, one rebuild
        ...
    model.faces.planar().normal(Z).largest().select()
    model.mass["volume"]
All values are SI (see swpy.units).
"""
import contextlib
import math
import re
from typing import Literal

from swpy.com import Com
from swpy.units import EQUATION_UNITS, mm
from swpy.build import FeatureError, Sketch  # noqa: F401  (Model.sketch annotation; re-exported)
from swpy.props import Props


# ---------------------------------------------------------------- vectors
class Vec(tuple):
    """3D vector with the little arithmetic queries need: -Z, dot, angle."""

    def __new__(cls, x, y=None, z=None):
        if y is None:
            x, y, z = x
        return super().__new__(cls, (float(x), float(y), float(z)))

    def __neg__(self):
        return Vec(-self[0], -self[1], -self[2])

    def dot(self, o):
        return self[0] * o[0] + self[1] * o[1] + self[2] * o[2]

    @property
    def length(self):
        return math.sqrt(self.dot(self))

    def unit(self):
        n = self.length
        return Vec(self[0] / n, self[1] / n, self[2] / n)

    def angle(self, o):
        c = self.unit().dot(Vec(o).unit())
        return math.acos(max(-1.0, min(1.0, c)))

    def __repr__(self):
        return f"Vec({self[0]:g}, {self[1]:g}, {self[2]:g})"


X, Y, Z = Vec(1, 0, 0), Vec(0, 1, 0), Vec(0, 0, 1)


# ---------------------------------------------------------------- queries
class Query(list):
    """A list of faces/edges with chainable filters. Every filter returns a new Query."""

    ITEM = None   # SOLIDWORKS interface of the items (editor completion)

    def where(self, predicate) -> "SELF":
        """Items for which predicate(item) is true (exceptions count as false)."""
        return type(self)(e for e in self if _safe(predicate, e))

    def largest(self) -> "ITEM":
        """Biggest item (area for faces, length for edges), or None if empty."""
        return max(self, key=self._size) if self else None

    def smallest(self) -> "ITEM":
        """Smallest item (area for faces, length for edges), or None if empty."""
        return min(self, key=self._size) if self else None

    def sort(self, key=None, reverse=False) -> "SELF":
        """New query sorted by key (default: size, ascending)."""
        return type(self)(sorted(self, key=key or self._size, reverse=reverse))

    def select(self, append=False):
        """Select all items in the viewport. Returns how many were selected."""
        if not self:
            return 0
        if not append:
            _doc_of(self[0]).ClearSelection2(True)
        return sum(1 for e in self if e.Select4(True, None))

    @staticmethod
    def _size(e):
        return 0.0


def _safe(fn, e):
    try:
        return fn(e)
    except Exception:
        return False


def _doc_of(entity):
    return Model._current_doc


class Faces(Query):
    """Faces of a model (IFace2 proxies). Get one from `model.faces`."""

    ITEM = "IFace2"

    @staticmethod
    def _size(f):
        return f.GetArea()

    def planar(self) -> "Faces":
        """Flat faces."""
        return self.where(lambda f: f.GetSurface().IsPlane())

    def cylindrical(self) -> "Faces":
        """Cylindrical faces (holes, bosses, fillets on straight edges)."""
        return self.where(lambda f: f.GetSurface().IsCylinder())

    def normal(self, direction, tol=1e-6) -> "Faces":
        """Planar faces whose outward normal points along `direction`."""
        d = Vec(direction).unit()
        return self.planar().where(lambda f: Vec(f.Normal).unit().dot(d) > 1 - tol)

    def radius(self, r, tol=1e-9) -> "Faces":
        """Cylindrical faces with radius r (SI)."""
        return self.cylindrical().where(lambda f: abs(f.GetSurface().CylinderParams[6] - r) <= tol)

    def area(self, lo=0.0, hi=float("inf")) -> "Faces":
        """Faces with lo <= area <= hi (m^2)."""
        return self.where(lambda f: lo <= f.GetArea() <= hi)

    @property
    def edges(self) -> "Edges":
        """All edges bounding these faces (each edge once)."""
        seen, out = set(), Edges()
        for f in self:
            for e in f.GetEdges() or []:
                if e not in seen:
                    seen.add(e)
                    out.append(e)
        return out


class Edges(Query):
    """Edges of a model (IEdge proxies). Get one from `model.edges` or `faces.edges`."""

    ITEM = "IEdge"

    @staticmethod
    def _size(e):
        c = e.GetCurve()
        lo, hi = c.GetEndParams()[1:3]
        return c.GetLength3(lo, hi)

    def linear(self) -> "Edges":
        """Straight edges."""
        return self.where(lambda e: e.GetCurve().IsLine())

    def circular(self) -> "Edges":
        """Circular edges (full circles and arcs)."""
        return self.where(lambda e: e.GetCurve().IsCircle())

    def parallel(self, direction, tol=1e-6) -> "Edges":
        """Straight edges parallel (either sense) to `direction`."""
        d = Vec(direction).unit()
        return self.linear().where(lambda e: abs(Vec(e.GetCurve().LineParams[3:6]).unit().dot(d)) > 1 - tol)

    def radius(self, r, tol=1e-9) -> "Edges":
        """Circular edges with radius r (SI)."""
        return self.circular().where(lambda e: abs(e.GetCurve().CircleParams[6] - r) <= tol)

    def length(self, lo=0.0, hi=float("inf")) -> "Edges":
        """Edges with lo <= length <= hi (m)."""
        return self.where(lambda e: lo <= self._size(e) <= hi)


class Planes(tuple):
    """The three default reference planes. SOLIDWORKS keeps them first in the tree and they
    cannot be deleted or reordered, so position is stable while names are template-defined."""

    ITEM = "IFeature"

    def __new__(cls, ref_planes):
        planes = tuple(ref_planes)[:3]
        if len(planes) < 3:
            raise LookupError(f"expected 3 default planes, found {len(planes)}")
        return super().__new__(cls, planes)

    @property
    def front(self) -> "IFeature":
        """Front plane (XY in standard templates)."""
        return self[0]

    @property
    def top(self) -> "IFeature":
        """Top plane (XZ in standard templates)."""
        return self[1]

    @property
    def right(self) -> "IFeature":
        """Right plane (YZ in standard templates)."""
        return self[2]

    def __repr__(self):
        return "<Planes " + ", ".join(p.Name for p in self) + ">"


# ---------------------------------------------------------------- dimensions / globals

def _configuration_scope(model, configurations):
    """Native active/all/named configuration selection, validated before editing."""
    if configurations is None:
        return 1, None
    if configurations == "all":
        return 2, None
    names = [configurations] if isinstance(configurations, str) else list(configurations)
    if not names or any(model.doc.GetConfigurationByName(n) is None for n in names):
        raise ValueError("unknown or empty configuration selection")
    return 3, names


class Dims:
    """model.dims["D1@Boss-Extrude1"] -> SI float; assignment updates and rebuilds."""

    def __init__(self, model):
        self._m = model

    def _dim(self, name):
        d = self._m.doc.Parameter(name)
        if d is None:
            raise KeyError(name)
        return d

    def __getitem__(self, name):
        return self._dim(name).SystemValue

    def __setitem__(self, name, value):
        self._dim(name).SystemValue = float(value)
        self._m._changed()

    def get_values(self, name, configurations=None, *, activate="auto"):
        """Read SI values by configuration, in requested order (dict).

        Values come from the native per-configuration read, without activating anything. That read
        gives a false 0 for a configuration that has not been built since its value was set (a new
        configuration, or after a change to "all" configurations; B54), so with activate="auto"
        a 0 from an inactive configuration is checked by activating it (the original configuration
        is restored; a switch invalidates geometry proxies obtained before it). activate=False never
        activates: such a 0 comes back as None (unknown). activate=True reads every one by activation.
        """
        if activate not in ("auto", True, False):
            raise ValueError('activate must be "auto", True or False')
        option, names = _configuration_scope(self._m, configurations)
        original = self._m.active_configuration
        if option == 1:
            names = [original]
        elif option == 2:
            names = self._m.configurations()
        dim = self._dim(name)
        values = {}
        if activate is not True:
            native = list(dim.GetSystemValue3(3, names) or [])
            if len(native) != len(names):
                raise FeatureError(f"dimension {name}: native per-configuration read failed")
            values = {c: (v if v != 0 or c == original else None) for c, v in zip(names, native)}
        unknown = [c for c in names if values.get(c) is None]
        if activate is False or not unknown:
            return values
        try:
            for cfg in unknown:
                self._m.activate_configuration(cfg)
                values[cfg] = self._dim(name).SystemValue
        finally:
            self._m.activate_configuration(original)
        return values

    def set(self, name, value, *, configurations=None):
        """Set an SI dimension in active, all ('all'), or named configurations."""
        option, names = _configuration_scope(self._m, configurations)
        status = self._dim(name).SetSystemValue3(float(value), option, names)
        if status != 0:
            raise FeatureError(f"dimension set failed: native status {status}")
        self._m._changed()

    def __contains__(self, name):
        return self._m.doc.Parameter(name) is not None

    def names(self):
        """Names of all displayed dimensions, e.g. ['D1@Sketch1', 'D1@Boss-Extrude1']."""
        out = []
        for f in self._m.features():
            dd = f.GetFirstDisplayDimension()
            while dd is not None:
                full = dd.GetDimension2(0).FullName          # D1@Boss-Extrude1@Part1.Part
                out.append(full.rsplit("@", 1)[0] if full.count("@") > 1 else full)
                dd = f.GetNextDisplayDimension(dd)
        return out

    def items(self):
        """{name: SI value} for every dimension."""
        return {n: self[n] for n in self.names()}

    def __repr__(self):
        return f"Dims({ {n: round(v / mm, 6) for n, v in self.items().items()} } mm)"


_GLOBAL = re.compile(r'^\s*"([^"]+)"\s*=\s*(.+?)\s*$')
_VALUE_UNIT = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*([a-z]*)\s*$", re.I)


class Globals:
    """Global variables of the equation manager.

    Read: SI float when the expression is "number + unit", else the evaluated number.
    Write: float -> length in mm (or the variable's existing unit); int -> plain number;
    str -> raw expression (e.g. '"Width" * 2').
    """

    def __init__(self, model):
        self._m = model

    @property
    def _eq(self):
        return self._m.doc.GetEquationMgr()

    def _index(self):
        eq = self._eq
        out = {}
        for i in range(eq.GetCount()):
            if eq.get_GlobalVariable(i):
                mt = _GLOBAL.match(eq.get_Equation(i))
                if mt:
                    out[mt.group(1)] = (i, mt.group(2))
        return out

    def __getitem__(self, name):
        i, expr = self._index()[name]
        mt = _VALUE_UNIT.match(expr)
        if mt and mt.group(2).lower() in EQUATION_UNITS:
            # get_Value uses document units, NOT the unit suffix in Equation.
            return float(mt.group(1)) * EQUATION_UNITS[mt.group(2).lower()]
        return self._eq.get_Value(i)

    def __setitem__(self, name, value):
        self._set(name, value)

    def set(self, name, value, *, configurations=None):
        """Change an existing global in explicit configuration scope.

        For named scope the active configuration must be among the names.
        Create the global first with ordinary assignment; scoped creation
        is not exposed. Complex expressions read in native evaluated units.
        """
        if name not in self:
            raise KeyError(name)
        option, names = _configuration_scope(self._m, configurations)
        if names is not None and self._m.active_configuration not in names:
            raise ValueError("activate a target configuration before editing a global")
        self._set(name, value, scope=(option,names))

    def _set(self, name, value, scope=None):
        idx = self._index()
        if isinstance(value, str):
            expr = value
        elif isinstance(value, int) and not isinstance(value, bool):
            expr = str(value)
        else:
            unit = "mm"
            if name in idx:
                mt = _VALUE_UNIT.match(idx[name][1])
                if mt and mt.group(2).lower() in EQUATION_UNITS:
                    unit = mt.group(2)
            expr = f"{float(value) / EQUATION_UNITS[unit.lower()]:.10g}{unit}"
        text = f'"{name}" = {expr}'
        eq = self._eq
        if scope is not None:
            if eq.SetEquationAndConfigurationOption(idx[name][0],text,*scope) < 0:
                raise FeatureError(f"SOLIDWORKS rejected scoped equation {text!r}")
        elif name in idx:
            eq.set_Equation(idx[name][0], text)
        elif eq.Add2(-1, text, True) < 0:
            raise ValueError(f"SOLIDWORKS rejected equation {text!r}")
        eq.EvaluateAll()
        self._m._changed()

    def __delitem__(self, name):
        self._eq.Delete(self._index()[name][0])
        self._m._changed()

    def __contains__(self, name):
        return name in self._index()

    def names(self):
        """Names of the global variables."""
        return list(self._index())

    def items(self):
        """{name: value} for every global variable."""
        return {n: self[n] for n in self.names()}

    def __repr__(self):
        return f"Globals({self.items()})"


# ---------------------------------------------------------------- model
class Model:
    """Pythonic wrapper around an IModelDoc2. In scripts, `model` is the active document."""

    doc: "IModelDoc2"   # the wrapped document (auto-typed Com proxy)
    _current_doc = None

    def __init__(self, doc):
        self.doc = doc if type(doc).__name__ == "Com" else Com(doc)
        self._batch_depth = 0
        self._dirty = False
        Model._current_doc = self.doc

    # -- info ---------------------------------------------------------------
    @property
    def title(self) -> str:
        """Document title as shown in the window ('Part1', 'bracket.SLDPRT')."""
        return self.doc.GetTitle()

    @property
    def dims(self) -> "Dims":
        """Dimensions by full name: model.dims["D1@Boss-Extrude1"] = 30 * mm."""
        return Dims(self)

    @property
    def globals(self) -> "Globals":
        """Global variables: model.globals["Width"] = 120 * mm."""
        return Globals(self)

    @property
    def props(self) -> "Props":
        """Custom properties: model.props["PartNo"] = "P-100"; model.props.config("Default") for
        configuration-specific ones."""
        return Props(self)

    @property
    def mass(self) -> dict:
        """Mass properties in SI: {'mass', 'volume', 'area', 'center', 'density'}."""
        mp = self.doc.Extension.CreateMassProperty()
        return {"mass": mp.Mass, "volume": mp.Volume, "area": mp.SurfaceArea,
                "center": Vec(mp.CenterOfMass), "density": mp.Density}

    def mass_properties(self, items=None, *, include_hidden=True, coordinate_system=None,
                        accuracy: Literal["lower","medium","higher"]="medium") -> dict:
        """Explicit SI mass properties from IMassProperty2.

        items restricts the calculation to native bodies/components. A coordinate
        system feature or IMathTransform changes the reported centre coordinates.
        Clear the selection first; native selection interaction has caused
        process exits on SW 2026 SP4.1. Explicit items temporarily populate the
        native selection list; it is cleared on exit.
        """
        from swpy.com import dispatch_array
        from swpy.build import _as_list
        if items is not None:
            items = _as_list(items)
            if not items:
                raise ValueError("items must not be empty")
        if self.doc.SelectionManager.GetSelectedObjectCount2(-1):
            raise FeatureError("clear selection before calculating explicit mass properties")
        level = {"lower":0,"medium":1,"higher":2}[accuracy]
        mp = self.doc.Extension.CreateMassProperty2()
        if mp is None:
            raise FeatureError("cannot create mass properties")
        mp.UseSystemUnits = True
        mp.IncludeHiddenBodiesOrComponents = include_hidden
        mp.AccuracyLevel = level
        try:
            if items is not None:
                mp.SelectedItems = dispatch_array(items)
            if coordinate_system is not None:
                transform = coordinate_system.GetDefinition().Transform if "IFeature" in coordinate_system.interfaces else coordinate_system
                if not mp.SetCoordinateSystem(transform):
                    raise FeatureError("mass property coordinate system failed")
            if not mp.Recalculate():
                raise FeatureError("mass property calculation failed")
            return {"mass":mp.Mass,"volume":mp.Volume,"area":mp.SurfaceArea,
                    "center":Vec(mp.CenterOfMass),"density":mp.Density}
        finally:
            if items is not None:
                self.doc.ClearSelection2(True)

    def bodies(self, solid=True, *, include_hidden=False) -> list:
        """Solid (or surface, solid=False) bodies, as IBody2 proxies. For assemblies: the bodies of all
        components, in assembly context (their faces and edges can be selected and mated).
        include_hidden applies to part body enumeration only."""
        kind = 0 if solid else 1
        if self.is_assembly:
            out = []
            for comp in self.doc.as_("IAssemblyDoc").GetComponents(False) or []:
                if comp.IsSuppressed():
                    continue
                result = comp.GetBodies3(kind, None)
                bodies = result[0] if isinstance(result, tuple) else result
                out.extend(bodies or [])
            return out
        part = self.doc.as_("IPartDoc")
        return list(part.GetBodies2(kind, not include_hidden) or [])

    @property
    def is_part(self) -> bool:
        """True for part documents."""
        return "IPartDoc" in self.doc.interfaces

    @property
    def is_assembly(self) -> bool:
        """True for assembly documents."""
        return "IAssemblyDoc" in self.doc.interfaces

    @property
    def is_drawing(self) -> bool:
        """True for drawing documents."""
        return "IDrawingDoc" in self.doc.interfaces

    @property
    def path(self) -> str:
        """Full file path ('' until the document is saved)."""
        return self.doc.GetPathName()

    @property
    def faces(self) -> "Faces":
        """All faces of all solid bodies, as a chainable Faces query."""
        return Faces(f for b in self.bodies() for f in (b.GetFaces() or []))

    @property
    def edges(self) -> "Edges":
        """All edges of all solid bodies, as a chainable Edges query."""
        return Edges(e for b in self.bodies() for e in (b.GetEdges() or []))

    def features(self) -> list:
        """All features in tree order (IFeature proxies), including hidden system features."""
        return list(self.doc.FeatureManager.GetFeatures(True) or [])

    def feature(self, name) -> "IFeature":
        """Feature by name ('Boss-Extrude1'), or None."""
        return self.doc.FeatureByName(name)

    @property
    def planes(self) -> "Planes":
        """Default Front/Top/Right planes (also `[0]`, `[1]`, `[2]`), found by position so
        templates that rename them (e.g. "XY PLANE") still work."""
        return Planes(f for f in self.features() if f.GetTypeName2() == "RefPlane")

    # -- rebuild control ------------------------------------------------------
    def problems(self, rebuild=True) -> list:
        """Features with rebuild errors or warnings (What's Wrong), with SOLIDWORKS' messages:
        [{"feature", "type", "code", "error", "warning", "messages"}]; [] for a clean model."""
        from swpy import build
        return build.problems(self, rebuild)

    def rebuild(self, force=False):
        """Rebuild changed features (force=True: rebuild everything)."""
        return self.doc.ForceRebuild3(False) if force else self.doc.EditRebuild3()

    def configurations(self):
        """Names of document configurations."""
        return list(self.doc.GetConfigurationNames() or [])

    @property
    def active_configuration(self):
        return self.doc.ConfigurationManager.ActiveConfiguration.Name

    def add_configuration(self, name, *, activate=True, comment="", description="", parent=None):
        """Create a configuration (derived from `parent` if given); does not delete others."""
        from swpy import configurations
        return configurations.add(self, name, activate=activate, comment=comment,
                                  description=description, parent=parent)

    def configuration_info(self, name=None) -> dict:
        """{"name", "description", "comment", "part_number" (BOM, None = document name), "parent",
        "children", "derived", "active"} of a configuration (default the active one)."""
        from swpy import configurations
        return configurations.info(self, name)

    def rename_configuration(self, old, new):
        """Rename a configuration (the active one too)."""
        from swpy import configurations
        configurations.rename(self, old, new)

    def update_configuration(self, name, **changes) -> dict:
        """Set description=, comment= and part_number= (BOM part number; None: the document name)."""
        from swpy import configurations
        return configurations.update(self, name, **changes)

    def configuration_params(self, name=None) -> dict:
        """The configuration's parameters as design-table text: {"D1@Boss-Extrude1": "25.000000",
        "$STATE@Cut-Extrude1": "S", "$DESCRIPTION": ...}. See swpy.configurations."""
        from swpy import configurations
        return configurations.params(self, name)

    def set_configuration_params(self, name, values: dict) -> dict:
        """Set design-table parameters of a configuration, creating it if missing, without Excel:
        floats on dimensions are SI, bools on $STATE mean suppressed, text passes as is ("25mm").
        Returns configuration_params(name). See swpy.configurations."""
        from swpy import configurations
        return configurations.set_params(self, name, values)

    def design_table(self) -> "swpy.configurations.DesignTable | None":
        """The document's design table (rows(), headers(), update(), export(), delete()) or None."""
        from swpy import configurations
        return configurations.design_table(self)

    def create_design_table(self, rows: dict) -> "swpy.configurations.DesignTable":
        """Insert a design table {configuration: {header: value}}; needs Excel. Values as in
        set_configuration_params. See swpy.configurations."""
        from swpy import configurations
        return configurations.create_design_table(self, rows)

    def activate_configuration(self, name):
        """Activate a configuration. Reacquire features and topology afterwards."""
        if self.doc.GetConfigurationByName(name) is None:
            raise KeyError(name)
        if name != self.active_configuration and not self.doc.ShowConfiguration2(name):
            raise FeatureError(f"cannot activate configuration {name!r}")
        return self.doc.ConfigurationManager.ActiveConfiguration

    def delete_configuration(self, name):
        """Delete an inactive configuration; never switch or delete the active one."""
        if name == self.active_configuration:
            raise ValueError("cannot delete active configuration")
        if self.doc.GetConfigurationByName(name) is None:
            raise KeyError(name)
        if not self.doc.DeleteConfiguration2(name):
            raise FeatureError(f"cannot delete configuration {name!r}")

    # -- documents ----------------------------------------------------------
    @classmethod
    def new_part(cls, template=None, *, units=None) -> "Model":
        """New part from template (a path; default: the SOLIDWORKS default part template);
        units: 'mm', 'cm', 'm' or 'inch' (default: the template's)."""
        from swpy import documents
        return documents.new("part", template, units=units)

    @classmethod
    def new_assembly(cls, template=None, *, units=None) -> "Model":
        """New assembly from template (default: the SOLIDWORKS default assembly template)."""
        from swpy import documents
        return documents.new("assembly", template, units=units)

    @classmethod
    def open(cls, path, *, configuration=None, read_only=False) -> "Model":
        """Open a part, assembly or drawing silently; an already open document is returned.
        Raises FileNotFoundError, or FeatureError with the native load errors."""
        from swpy import documents
        return documents.open_doc(path, configuration=configuration, read_only=read_only)

    @classmethod
    def import_file(cls, path, *, interconnect=False, structure=None, units=None, heal=None) -> "Model":
        """Open a STEP/IGES/Parasolid/... file as a new unsaved document: plain imported bodies
        (3D Interconnect off), structure 'assembly'/'part', units 'file'/'template'/'mm'..., heal
        True/False; each a preference set for this load only."""
        from swpy import documents
        return documents.import_file(path, interconnect=interconnect, structure=structure, units=units,
                                     heal=heal)

    def save_imported(self, path, *, folder=None, on_conflict="raise") -> list:
        """Save an imported assembly with the components that only exist in memory (into folder,
        default the assembly's), or an imported part; name clashes and existing files 'raise',
        'rename' (name_2, ...) or 'overwrite'. Returns the paths written."""
        from swpy import documents
        return documents.save_imported(self, path, folder=folder, on_conflict=on_conflict)

    def activate(self) -> "Model":
        """Make this document the active window."""
        from swpy import documents
        return documents.activate(self)

    def close(self, *, save=False, discard=False):
        """Close the document. Unsaved changes raise FeatureError unless save=True or
        discard=True (changes are lost)."""
        from swpy import documents
        documents.close(self, save=save, discard=discard)

    @property
    def units(self) -> str:
        """Document unit system: 'mm', 'cm', 'm', 'inch' or 'custom'; set with model.units = 'mm'.
        Only the user interface and equations change: the API keeps SI."""
        from swpy import documents
        return documents.units(self)

    @units.setter
    def units(self, value):
        from swpy import documents
        documents.set_units(self, value)

    @property
    def material(self):
        """Part material name in the active configuration, or None; model.material = 'AISI 304'
        assigns it (see set_material). Mass properties follow the material's density."""
        from swpy import documents
        found = documents.material(self)
        return found[0] if found else None

    @material.setter
    def material(self, name):
        self.set_material(name)

    def set_material(self, name, *, database=None, configuration=None):
        """Assign a part material (None removes it) in the active configuration, a named one, a
        list or 'all'; database e.g. 'SOLIDWORKS Materials' (default: any). Unknown names raise
        ValueError with the material unchanged."""
        from swpy import documents
        documents.set_material(self, name, database=database, configuration=configuration)

    def color(self, component=None):
        """(r, g, b) in 0..1 of the part, or of an assembly component; None if not set."""
        from swpy import documents
        return documents.color(self, component)

    def set_color(self, rgb, *, component=None, transparency=None, display_state=None):
        """Colour the part, or one assembly component (IComponent2 or name); rgb and transparency in
        0..1, in the active display state, a named one, a list or 'all'. Returns the stored colour
        (8-bit channels)."""
        from swpy import documents
        return documents.set_color(self, rgb, component=component, transparency=transparency,
                                   display_state=display_state)

    def transparency(self, component=None):
        """Transparency (0..1) of the part or a component; None if not set."""
        from swpy import documents
        return documents.transparency(self, component)

    def remove_appearance(self, *, on=None, display_state=None):
        """Take appearances and colour off the part, a component (name), body, face or feature."""
        from swpy import documents
        documents.remove_appearance(self, on=on, display_state=display_state)

    def set_appearance(self, appearance, *, on=None, display_state=None) -> str:
        """Apply a SOLIDWORKS appearance (library name such as 'polished brass', or a .p2m path) to
        the part, or on= a component (name), body, face or feature, in the active display state, a
        named one, a list or 'all'. Returns the .p2m path."""
        from swpy import documents
        return documents.set_appearance(self, appearance, on=on, display_state=display_state)

    def appearances(self) -> list:
        """Applied appearances: [{'file', 'entities'}]."""
        from swpy import documents
        return documents.appearances(self)

    @staticmethod
    def appearance_library(search=None) -> list:
        """Installed appearances: [{'name': 'metal/brass/polished brass', 'path'}]."""
        from swpy import documents
        return documents.appearance_library(search)

    def check_bodies(self) -> list:
        """Body geometry check (e.g. after an import): [{'body', 'fault', 'entity'}], empty if valid."""
        from swpy import documents
        return documents.check_bodies(self)

    def display_states(self) -> list:
        """Display states of the active configuration, the active one first."""
        from swpy import documents
        return documents.display_states(self)

    @property
    def display_state(self):
        """The active display state; model.display_state = name activates another."""
        from swpy import documents
        return documents.active_display_state(self)

    @display_state.setter
    def display_state(self, name):
        from swpy import documents
        documents.activate_display_state(self, name)

    def add_display_state(self, name, *, activate=True) -> str:
        """New display state, a copy of the active one (activated unless activate=False)."""
        from swpy import documents
        return documents.add_display_state(self, name, activate=activate)

    def rename_display_state(self, old, new) -> str:
        """Rename a display state."""
        from swpy import documents
        return documents.rename_display_state(self, old, new)

    def delete_display_state(self, name):
        """Delete a display state (not the only one)."""
        from swpy import documents
        documents.delete_display_state(self, name)

    @staticmethod
    def materials(database=None) -> list:
        """Installed materials: [{'name', 'database', 'category', 'density'}] (kg/m3)."""
        from swpy import documents
        return documents.materials(database)

    def delete_features(self, features, *, children=False, absorbed=False) -> list:
        """Delete features (IFeature, names or Sketch objects); dependents raise unless
        children=True deletes them too; absorbed=True deletes consumed sketches. Returns the
        deleted names."""
        from swpy import build
        return build.delete_features(self, features, children=children, absorbed=absorbed)

    def _changed(self):
        if self._batch_depth:
            self._dirty = True
        else:
            self.rebuild()

    @contextlib.contextmanager
    def batch(self, rebuild=True):
        """Group edits: no graphics/tree updates and a single rebuild at the end."""
        view = self.doc.ActiveView
        fm = self.doc.FeatureManager
        self._batch_depth += 1
        outer = self._batch_depth == 1
        if outer:
            old_tree = fm.EnableFeatureTree
            old_graphics = view.EnableGraphicsUpdate if view is not None else None
            if view is not None:
                view.EnableGraphicsUpdate = False
            fm.EnableFeatureTree = False
        try:
            yield self
        finally:
            self._batch_depth -= 1
            if outer:
                fm.EnableFeatureTree = old_tree
                if view is not None:
                    view.EnableGraphicsUpdate = old_graphics
                if rebuild and self._dirty:
                    self.rebuild()
                self._dirty = False
                self.doc.GraphicsRedraw2()

    def __repr__(self):
        return f"<Model {self.title!r}>"

    # -- building parts (swpy.build) -------------------------------------------
    def sketch(self, on) -> "Sketch":
        """`with model.sketch(plane_or_face) as s:` - draw with s.line / s.rect / s.circle / s.arc /
        s.polyline / s.centerline (sketch coordinates, SI). The sketch closes at the end of the block."""
        from swpy.build import Sketch
        return Sketch(self, on)

    def sketch3d(self) -> "Sketch3D":
        """Spatial sketch with model-space (x,y,z) coordinates in metres."""
        from swpy.build import Sketch3D
        return Sketch3D(self)

    def curve_sketch(self, items) -> "Sketch3D":
        """3D sketch of sketch segments or edges converted from (and linked to) their source: one curve."""
        from swpy import build
        return build.curve_sketch(self, items)

    def extrude(self, sketch, depth=None, reverse=False, both=False, merge=True, draft=0.0, draft2=None,
                *, until=None, offset=0.0, translate=False, depth2=None,
                end: Literal["surface", "vertex", "next", "body", "through_all"] = "surface", direction=None,
                start=None, start_offset: float = 0., bodies=None, until2=None,
                end2: Literal["surface", "vertex", "body", "next"] = "surface", offset2: float = 0.,
                translate2: bool = False) -> "IFeature":
        """Boss-extrude by total depth; signed draft (radians): positive narrows, negative widens.
        both=True splits depth equally; draft2 optionally overrides the opposite-side draft.
        until=face_or_plane replaces depth; positive offset stops short, negative extends past.
        end="vertex" accepts a point as until, end="body" a body; end="next" (up to next) and
        "through_all" take no until. until2 ends the second direction (both=True) at a face or plane,
        with offset2/translate2, or (end2) at a vertex or body; end2="next" up to the next face.
        With both=True and depth2 supplied,
        depth/depth2 are independent depths (m), not total depth. direction is a
        linear reference, start a face/plane, start_offset a signed offset (m).
        bodies restricts feature scope; None uses automatic selection."""
        from swpy import build
        return build.extrude(self, sketch, depth, reverse, both, merge, draft, draft2,
                             until=until, offset=offset, translate=translate, depth2=depth2,
                             end=end, direction=direction, start=start, start_offset=start_offset, bodies=bodies,
                             until2=until2, end2=end2, offset2=offset2, translate2=translate2)

    def cut(self, sketch, depth=None, reverse=None, both=False, draft=0.0, draft2=None,
            *, until=None, offset=0.0, translate=False, flip=False, depth2=None,
            end: Literal["surface", "vertex", "through_next", "body"] = "surface", direction=None,
            start=None, start_offset: float = 0., bodies=None, until2=None,
            end2: Literal["vertex", "through_next"] | None = None) -> "IFeature":
        """Cut-extrude through all or by total depth; positive draft narrows the removed profile.
        Angles are radians; both=True enables an optional opposite-side draft2.
        until/offset select a surface end condition; flip cuts outside the profile.
        end="through_next" stops at the next boundary, end="body" at until=body. reverse=None (single direction, no until)
        retries the opposite direction when the sketch normal removes nothing; True/False force it.
        depth2, end, direction, start, start_offset and bodies follow extrude semantics.
        With both=True and depth, end2="vertex" (until2) or "through_next" ends the second direction."""
        from swpy import build
        return build.cut(self, sketch, depth, reverse, both, draft, draft2,
                         until=until, offset=offset, translate=translate, flip=flip, depth2=depth2,
                         end=end, direction=direction, start=start, start_offset=start_offset, bodies=bodies,
                         until2=until2, end2=end2)

    def revolve(self, sketch, angle=None, cut=False, merge=True, reverse=False, both=False, angle2=None, *,
                axis=None, thickness=None, thickness2=None, wall="center", until=None,
                end: Literal["surface", "vertex"] = "surface", offset: float = 0., until2=None,
                end2: Literal["surface", "vertex"] = "surface", offset2: float = 0., bodies=None) -> "IFeature":
        """Revolve around the centerline (radians, full turn by default).
        both=True is symmetric unless angle2 specifies an independent second angle.
        axis overrides the sketch centerline. thickness enables thin-wall revolve (m);
        wall="one_side"/"opposite" put the wall on one side, "two_side" adds thickness2.
        until ends at a face/plane (offset m, positive stops short) or a vertex (end="vertex");
        both=True with until alone ends both directions there; until2 ends the second direction
        (end2 / offset2 as end / offset). bodies limits the feature to these bodies (feature scope)."""
        from swpy import build
        return build.revolve(self, sketch, angle, cut, merge, reverse, both, angle2, axis=axis, thickness=thickness,
                             thickness2=thickness2, wall=wall, until=until, end=end, offset=offset, until2=until2,
                             end2=end2, offset2=offset2, bodies=bodies)

    def fillet(self, edges, radius, *, propagate=True, distance2=None, distance2_face=None,
               conic_rho=None, conic_radius=None, curvature_continuous=False) -> "IFeature":
        """Constant radius or a sequence of constant radii (one per selected edge, m).

        distance2 (distance2_face) makes it asymmetric; conic_rho, conic_radius or
        curvature_continuous change the profile (one radius only)."""
        from swpy import build
        return build.fillet(self, edges, radius, propagate=propagate, distance2=distance2,
                            distance2_face=distance2_face, conic_rho=conic_rho,
                            conic_radius=conic_radius, curvature_continuous=curvature_continuous)

    def face_fillet(self, first, second, radius=None, *, center=None, propagate=True) -> "IFeature":
        """Face-set fillet (radius in m); center selects a full-round middle face set."""
        from swpy import build
        return build.face_fillet(self, first, second, radius, center=center, propagate=propagate)

    def offset_plane(self, reference, distance) -> "IFeature":
        """Create a signed offset reference plane."""
        from swpy import build
        return build.offset_plane(self, reference, distance)

    def reference_plane(self, references) -> "IFeature":
        """Plane from one to three (entity, constraint, SI value) references; constraint is native or a
        name ("parallel", "perpendicular", "coincident", "distance", "angle", "tangent", "project",
        "mid"), with " flip" for the other rotation or side."""
        from swpy import build
        return build.reference_plane(self, references)

    def reference_axis(self, references, *, auto_size: bool = True) -> "IFeature":
        """Create a reference axis, e.g. from two planes, points or a cylindrical face."""
        from swpy import build
        return build.reference_axis(self, references, auto_size=auto_size)

    def reference_points(self, references, *,
                         kind: Literal["sketch_point", "edge_center", "face_center",
                                       "intersection", "projection", "along_curve"] = "sketch_point",
                         distance: float | None = None, percent: float | None = None,
                         count: int = 1) -> list:
        """Create reference point features; along_curve accepts distance (m), percent
        (0-100), or count evenly distributed interior points.
        edge_center is the centre of a circular edge, not a straight-edge midpoint."""
        from swpy import build
        return build.reference_points(self, references, kind=kind, distance=distance,
                                      percent=percent, count=count)

    def coordinate_system(self, origin: tuple[float, float, float] = (0., 0., 0.), *,
                          rotation: tuple[float, float, float] = (0., 0., 0.),
                          origin_ref=None, x_axis=None, y_axis=None, z_axis=None) -> "IFeature":
        """Numeric (m/rad) or associative coordinate system with origin and axis references."""
        from swpy import build
        return build.coordinate_system(self, origin, rotation=rotation, origin_ref=origin_ref,
                                       x_axis=x_axis,y_axis=y_axis,z_axis=z_axis)

    def polyhedron(self, faces, *, name=None) -> "IFeature":
        """Create a solid from closed, outward-oriented planar polygon loops (SI)."""
        from swpy.geometry import polyhedron
        return polyhedron(self, faces, name=name)

    def move_copy_body(self, bodies, translation: tuple[float, float, float] = (0., 0., 0.), *,
                       rotation: tuple[float, float, float] = (0., 0., 0.),
                       origin: tuple[float, float, float] = (0., 0., 0.),
                       copies: int = 0) -> "IFeature":
        """Native Move/Copy Body; translation and origin in metres, rotation radians.
        copies=0 moves, positive copies retains originals."""
        from swpy import build
        return build.move_copy_body(self, bodies, translation, rotation=rotation, origin=origin, copies=copies)

    def delete_bodies(self, bodies, *, keep: bool = False) -> "IFeature":
        """Delete selected bodies, or keep only them when keep=True."""
        from swpy import build
        return build.delete_bodies(self, bodies, keep=keep)

    def scale(self, factor: float | tuple[float, float, float], *,
              about: Literal["origin", "centroid", "coordinate_system"] = "origin",
              coordinate_system=None) -> "IFeature":
        """Uniform or XYZ scale about origin, centroid or a coordinate system."""
        from swpy import build
        return build.scale(self, factor, about=about, coordinate_system=coordinate_system)

    def offset_faces(self, faces, distance: float) -> "IFeature":
        """Native Move Face offset, signed normal distance in metres."""
        from swpy import build
        return build.offset_faces(self, faces, distance)

    def move_faces(self, faces, *, translation=None, rotation=None, origin=(0.,0.,0.)) -> "IFeature":
        """Move faces by XYZ translation (m) or rotation (rad) about origin (m)."""
        from swpy import build
        return build.move_faces(self, faces, translation=translation,rotation=rotation,origin=origin)

    def projected_curve(self, sketch, faces, *, reverse=False, view="*Isometric") -> "IFeature":
        """Parametric sketch-on-face reference curve along the sketch normal."""
        from swpy import build
        return build.projected_curve(self, sketch, faces, reverse=reverse,view=view)

    def curve_edges(self, feature) -> list:
        """Current edges of a reference curve feature, also after rebuilds (native GetSegments None)."""
        from swpy import build
        return build.curve_edges(self, feature)

    def split_line(self, sketch, faces, *, both=False, reverse=False) -> "IFeature":
        """Project a sketch onto faces and split their topology."""
        from swpy import build
        return build.split_line(self,sketch,faces,both=both,reverse=reverse)

    def delete_faces(self, faces, *, mode: Literal["delete","patch","fill"]="delete") -> "IFeature":
        """Delete faces, optionally patch adjacent faces or fill the opening."""
        from swpy import build
        return build.delete_faces(self, faces, mode=mode)

    def draft_faces(self, faces, neutral_plane, angle: float, *, reverse: bool = False,
                    propagate: Literal["tangent", "all", "inner", "outer"] | None = None) -> "IFeature":
        """Neutral-plane draft (radians): faces widen away from the neutral plane, reverse narrows;
        propagate adds tangent faces or the outer / inner / all loops."""
        from swpy import build
        return build.draft_faces(self, faces, neutral_plane, angle, reverse=reverse, propagate=propagate)

    def thin_extrude(self, sketch, depth: float | None = None, thickness: float | None = None, *,
                     cut: bool = False, reverse: bool = False, merge: bool = True,
                     wall: Literal["center", "one_side", "opposite", "two_side"] = "center",
                     thickness2: float | None = None, both: bool = False, depth2: float | None = None,
                     draft: float = 0.0, draft2: float | None = None, until=None, offset: float = 0.0,
                     translate: bool = False,
                     end: Literal["surface", "vertex", "next", "body", "through_all"] = "surface",
                     until2=None, direction=None, start=None, start_offset: float = 0., bodies=None,
                     cap_ends: float | None = None, corner_radius: float | None = None,
                     end2: Literal["surface", "vertex", "body", "next"] = "surface", offset2: float = 0.,
                     translate2: bool = False) -> "IFeature":
        """Thin-wall extrusion/cut; depth and total wall thickness (m), thickness required.
        center is symmetric; two_side uses separate thickness/thickness2 on each side.
        End conditions (also end2 / offset2 / translate2), draft, start and scope work as in extrude; a thin cut goes against the
        sketch normal unless reverse. cap_ends closes a closed profile's ends with that thickness;
        corner_radius rounds an open profile's corners. merge=False is boss-only."""
        from swpy import build
        return build.thin_extrude(self, sketch, depth, thickness, cut=cut, reverse=reverse, merge=merge,
                                  wall=wall, thickness2=thickness2, both=both, depth2=depth2, draft=draft,
                                  draft2=draft2, until=until, offset=offset, translate=translate, end=end,
                                  until2=until2, direction=direction, start=start, start_offset=start_offset,
                                  bodies=bodies, cap_ends=cap_ends, corner_radius=corner_radius,
                                  end2=end2, offset2=offset2, translate2=translate2)

    def base_flange(self, sketch, thickness: float, bend_radius: float, *,
                    k_factor: float = 0.5, symmetric: bool = False, reverse: bool = False,
                    depth: float | None = None, bend_allowance: float | None = None,
                    bend_deduction: float | None = None, reverse_thickness: bool = False) -> "IFeature":
        """Sheet-metal base flange; thickness/radius/depth in metres.
        K-factor is dimensionless; symmetric centres thickness about the sketch.
        Open profiles require depth; reverse flips the extension direction and
        reverse_thickness the side of the sketch the material lies on.
        For closed profiles reverse flips thickness. Explicit bend allowance
        or deduction replaces K-factor calculation (m)."""
        from swpy import build
        return build.base_flange(self, sketch, thickness, bend_radius,
                                 k_factor=k_factor, symmetric=symmetric, reverse=reverse,
                                 depth=depth, bend_allowance=bend_allowance, bend_deduction=bend_deduction,
                                 reverse_thickness=reverse_thickness)

    # -- sheet metal (swpy.sheetmetal) ---------------------------------------
    def edge_flange(self, edges, length: float, angle: float = math.pi / 2, *, length_from: str = "outer",
                    position: str = "inside", bend_radius: float | None = None) -> "IFeature":
        """Edge flange on straight sheet-metal edges (one profile each). length (m) from the 'outer'
        or 'inner' virtual sharp or the bend 'tangent'; position 'inside', 'outside' or
        'bend_outside'; bend_radius None = the sheet-metal default."""
        from swpy import sheetmetal
        return sheetmetal.edge_flange(self, edges, length, angle, length_from=length_from,
                                      position=position, bend_radius=bend_radius)

    def miter_flange(self, sketch, edges, *, position: str = "inside", bend_radius: float | None = None,
                     gap: float = 0.1e-3) -> "IFeature":
        """Miter flange: an open profile on a plane normal to the first edge at its end, run along
        the edges; gap is the rip gap where flanges meet."""
        from swpy import sheetmetal
        return sheetmetal.miter_flange(self, sketch, edges, position=position, bend_radius=bend_radius, gap=gap)

    def hem(self, edges, kind: str = "open", *, length: float | None = None, gap: float | None = None,
            angle: float | None = None, radius: float | None = None, outside: bool = False) -> "IFeature":
        """Hem: 'open' (length, gap), 'closed' (length), 'tear_drop' or 'rolled' (angle, radius)."""
        from swpy import sheetmetal
        return sheetmetal.hem(self, edges, kind, length=length, gap=gap, angle=angle, radius=radius,
                              outside=outside)

    def sketched_bend(self, sketch, fixed, angle: float = math.pi / 2, *, position: str = "inside",
                      reverse: bool = False, bend_radius: float | None = None) -> "IFeature":
        """Bend along sketch lines on a sheet-metal face; fixed is a point (x, y, z) on the side
        that stays put."""
        from swpy import sheetmetal
        return sheetmetal.sketched_bend(self, sketch, fixed, angle, position=position, reverse=reverse,
                                        bend_radius=bend_radius)

    def lofted_bend(self, profiles, thickness: float, *, formed: bool = True, bends: int = 4) -> "IFeature":
        """Lofted bend between two open profiles on parallel planes (formed, or bent with `bends`
        bend lines per transition segment)."""
        from swpy import sheetmetal
        return sheetmetal.lofted_bend(self, profiles, thickness, formed=formed, bends=bends)

    def convert_to_sheet_metal(self, fixed_face, thickness: float, bend_radius: float, *, bend_edges=(),
                               gap: float = 0.1e-3, keep_body: bool = False) -> "IFeature":
        """Turn a solid into sheet metal from a fixed face; faces at bend_edges become flanges."""
        from swpy import sheetmetal
        return sheetmetal.convert_to_sheet_metal(self, fixed_face, thickness, bend_radius,
                                                 bend_edges=bend_edges, gap=gap, keep_body=keep_body)

    def break_corner(self, edges, distance: float, kind: str = "fillet") -> "IFeature":
        """Fillet or chamfer sheet-metal corner edges (through the thickness)."""
        from swpy import sheetmetal
        return sheetmetal.break_corner(self, edges, distance, kind)

    def jog(self, sketch, fixed, offset: float, angle: float = math.pi / 2, *, dimension: str = "inside",
            position: str = "inside", flip: bool = False, fix_projected_length: bool = False,
            bend_radius=None) -> "IFeature":
        """Jog along a one-line sketch on a sheet-metal face: the side away from the point `fixed`
        moves `offset` ('inside': its faces shift by offset; 'outside': offset clear between the
        parts) through two bends of `angle`."""
        from swpy import sheetmetal
        return sheetmetal.jog(self, sketch, fixed, offset, angle, dimension=dimension, position=position,
                              flip=flip, fix_projected_length=fix_projected_length, bend_radius=bend_radius)

    def closed_corner(self, extend, match, kind: str = "butt", gap: float = 0.1e-3) -> "IFeature":
        """Close a flange corner: end faces `extend` of one flange against end faces `match` of the
        other; kind 'butt', 'overlap' or 'underlap', `gap` between them."""
        from swpy import sheetmetal
        return sheetmetal.closed_corner(self, extend, match, kind, gap)

    def sheet_metal_gusset(self, face1, face2, depth: float, width: float, thickness: float, *,
                           offset: float, back: str = "rounded") -> "IFeature":
        """Formed gusset across a bend (between its two flat faces): `depth` into the bend's inside
        corner, `width` across, centre `offset` from the bend's end; back 'rounded' or 'flat'."""
        from swpy import sheetmetal
        return sheetmetal.gusset(self, face1, face2, depth, width, thickness, offset=offset, back=back)

    @property
    def flattened(self) -> bool:
        """True when the sheet-metal part shows its flat pattern."""
        from swpy import sheetmetal
        return sheetmetal.flattened(self)

    def flatten(self, flat: bool = True) -> None:
        """Show the flat pattern, or fold the part back with flat=False."""
        from swpy import sheetmetal
        sheetmetal.flatten(self, flat)

    def export_flat_pattern(self, path, *, bend_lines: bool = True) -> str:
        """Write the flat pattern to .dxf/.dwg (the part must be saved); returns the path."""
        from swpy import sheetmetal
        return sheetmetal.export_flat_pattern(self, path, bend_lines=bend_lines)

    def helix(self, sketch, pitch: float | None = None, revolutions: float | None = None, *,
              clockwise: bool = True, reverse: bool = False,
              start_angle: float = 0.0, taper: float = 0.0, outward: bool = False,
              height: float | None = None, spiral: bool = False) -> "IFeature":
        """Helix or spiral; two of pitch/height (m) and revolutions; angles radians."""
        from swpy import build
        return build.helix(self, sketch, pitch, revolutions, clockwise=clockwise, reverse=reverse,
                           start_angle=start_angle, taper=taper, outward=outward, height=height, spiral=spiral)

    def variable_helix(self, sketch, first_pitch: float, first_diameter: float, regions, *,
                       clockwise: bool=True, reverse: bool=False, start_angle: float=0.0) -> "IFeature":
        """Variable-pitch helix. Regions are cumulative (height, diameter, revolutions); metres."""
        from swpy import build
        return build.variable_helix(self, sketch, first_pitch, first_diameter, regions,
                                    clockwise=clockwise, reverse=reverse, start_angle=start_angle)

    def suppress(self, features, *, suppressed: bool = True, configurations=None, dependents=False):
        """Set suppression in active, all ('all'), or named configurations."""
        from swpy import build
        return build.suppress(self, features, suppressed=suppressed,
                              configurations=configurations, dependents=dependents)

    def modify_feature(self, feature, edit, *, component=None) -> "IFeature":
        """Apply edit(native_feature_data) then commit; do not rebuild inside callback.
        In an assembly pass the component that owns the part feature."""
        from swpy import build
        return build.modify_feature(self, feature, edit, component=component)

    def surface_extrude(self, sketch, depth=None, *, reverse=False, both=False,
                        depth2=None, direction=None, start=None, start_offset=0., draft=0.0, draft2=None,
                        until=None, offset=0.0, translate=False,
                        end: Literal["surface", "vertex", "next", "through_all"] = "surface", until2=None,
                        cap_ends: bool = False, delete_face: bool = False, knit: bool | None = None) -> "IFeature":
        """Extrude open or closed sketch curves (or a face's outline) into a sheet; depth in metres.
        reverse flips direction; both splits total depth equally unless depth2 is supplied.
        End conditions, draft, direction and start follow extrude (no up to body; start_offset is
        signed). cap_ends closes the far end of a closed profile; both ways with depth2/until2 it
        caps both ends and the result is a solid body. For a face, delete_face removes it from its body
        and knit (default delete_face) joins the walls to the remaining sheet."""
        from swpy import build
        return build.surface_extrude(self, sketch, depth, reverse=reverse, both=both, depth2=depth2,
                                     direction=direction, start=start, start_offset=start_offset, draft=draft,
                                     draft2=draft2, until=until, offset=offset, translate=translate, end=end,
                                     until2=until2, cap_ends=cap_ends, delete_face=delete_face, knit=knit)

    def surface_revolve(self, sketch, angle=None, *, reverse=False, both=False, angle2=None, axis=None) -> "IFeature":
        """Revolve sketch curves around a centerline; radians, full turn if angle=None.
        both=True uses a symmetric total angle unless angle2 is supplied; axis selects an external axis."""
        from swpy import build
        return build.surface_revolve(self, sketch, angle, reverse=reverse, both=both, angle2=angle2, axis=axis)

    def thicken(self, surfaces, thickness, *, direction=0, merge=True, cut=False, bodies=None,
                fill_volume: bool = False) -> "IFeature":
        """Thicken sheet bodies/faces; thickness in metres.
        direction: 0=side 1, 1=side 2, 2=both sides.
        cut=True removes material; bodies selects explicit feature scope.
        fill_volume makes the solid a closed (knitted) sheet encloses (cut: removes it)."""
        from swpy import build
        return build.thicken(self, surfaces, thickness, direction=direction, merge=merge, cut=cut, bodies=bodies,
                             fill_volume=fill_volume)

    def surface_sweep(self, profile, path, *, guides=None, twist=0.0, keep_normal=False,circular_diameter=None,
                      orientation="path", direction=None) -> "IFeature":
        """Sweep open/closed profile curves along a sketch or edge path.
        guides are optional curves; twist is in radians. keep_normal retains profile orientation.
        orientation/direction as for sweep()."""
        from swpy import build
        return build.surface_sweep(self, profile, path, guides=guides, twist=twist, keep_normal=keep_normal,circular_diameter=circular_diameter,
                                   orientation=orientation, direction=direction)

    def surface_loft(self, profiles, *, guides=None, closed=False, start_normal=False, end_normal=False,
                     start_tangency=None, end_tangency=None) -> "IFeature":
        """Loft ordered curves (sketches or model edges) into a sheet. start/end_tangency: None,
        "normal" or "faces" (no curvature, weights or guide influence: a surface loft has no feature data)."""
        from swpy import build
        return build.surface_loft(self, profiles, guides=guides, closed=closed, start_normal=start_normal, end_normal=end_normal,
                                  start_tangency=start_tangency, end_tangency=end_tangency)

    def boundary_surface(self, direction1, direction2=None, *, trim=False) -> "IFeature":
        """Boundary surface through curves in one or two directions: whole sketches, model edges, and at
        most one curve given as a list of sketch segments; trim cuts direction-1 curves at the outer
        direction-2 curves (see swpy.build.boundary_surface)."""
        from swpy import build
        return build.boundary_surface(self, direction1, direction2, trim=trim)

    def surface_offset(self, surfaces, distance, *, reverse=False) -> "IFeature":
        """Offset faces/surface features by distance in metres; reverse flips the side."""
        from swpy import build
        return build.surface_offset(self, surfaces, distance, reverse=reverse)

    def surface_extend(self, edges, distance=None, *, linear=False, until=None, until_surface=None) -> "IFeature":
        """Extend selected surface boundaries by distance (m), point or surface."""
        from swpy import build
        return build.surface_extend(self, edges, distance, linear=linear, until=until,until_surface=until_surface)

    def planar_surface(self, boundaries) -> "IFeature":
        """Planar sheet bounded by closed planar contours."""
        from swpy import build
        return build.planar_surface(self, boundaries)

    def fill_surface(self, boundaries, *, resolution: int = 2, continuity=None,
                     faces=None, constraints=None, optimize=False, merge=False,
                     solid=False) -> "IFeature":
        """Fill a closed edge/sketch loop with a sheet. continuity "contact"/"tangent" per edge,
        constraints are sketches to pass through, merge/solid knit into the adjacent surface."""
        from swpy import build
        return build.fill_surface(self, boundaries, resolution=resolution, continuity=continuity,
                                  faces=faces, constraints=constraints, optimize=optimize,
                                  merge=merge, solid=solid)

    def surface_cut(self, surface, *, reverse=False, keep_piece=-1, bodies=None) -> "IFeature":
        """Cut solids with a surface or plane; reverse flips the retained side.
        Every piece on the retained side stays: SOLIDWORKS ignores a piece index, so keep_piece accepts
        only -1 (use delete_bodies afterwards). bodies restricts affected solids."""
        from swpy import build
        return build.surface_cut(self, surface, reverse=reverse, keep_piece=keep_piece, bodies=bodies)

    def surface_trim(self, tool, keep_points: list[tuple[float, float, float]], *,
                     mutual: bool = False, sew: bool = False,
                     view: str | None = "*Isometric", remove: bool = False) -> "IFeature":
        """Parametric trim; one interior model-space XYZ point (m) per retained region
        (remove=True: per removed region). tool is a sketch or surface, or multiple surfaces
        when mutual=True. sew=True requests knitting. The view must not see the sheet edge-on;
        defaults to isometric and zoom-to-fit; view=None uses the current view."""
        from swpy import build
        return build.surface_trim(self, tool, keep_points, mutual=mutual, sew=sew, view=view, remove=remove)

    def surface_untrim(self, entities, *,
                       face_edges: Literal["all", "internal", "external"] = "internal",
                       edge_mode: Literal["connect", "extend"] = "extend",
                       distance: float = 0.0, merge: bool = True,
                       trim_opposite: bool = False) -> "IFeature":
        """Restore surface boundaries or fill holes; face_edges for faces, edge_mode for edges.
        distance is the native extension setting; zero uses natural bounds.
        trim_opposite requires merge=False. Internal-hole restoration tested."""
        from swpy import build
        return build.surface_untrim(self, entities, face_edges=face_edges, edge_mode=edge_mode,
                                    distance=distance, merge=merge, trim_opposite=trim_opposite)

    def ruled_surface(self, edges, length: float, *,
                      mode: Literal["tangent", "normal", "tapered", "perpendicular", "sweep"] = "normal",
                      direction: tuple[float, float, float] | None = None,
                      reverse: bool = False, alternate_face: bool = False,
                      sew: bool = False, reference=None, angle: float | None = None) -> "IFeature":
        """Create a ruled sheet from edges, length in metres.
        Sweep requires a model-space vector; tapered (angle 0..pi rad) and perpendicular take a
        reference plane, edge or axis; reverse flips normal, perpendicular or sweep.
        alternate_face selects the other adjacent face; sew requests knitting."""
        from swpy import build
        return build.ruled_surface(self, edges, length, mode=mode, direction=direction,
                                   reverse=reverse, alternate_face=alternate_face, sew=sew,
                                   reference=reference, angle=angle)

    def knit(self, surfaces, *, solid=False, merge=True, tolerance=1e-5) -> "IFeature":
        """Knit sheets; solid=True makes a closed result a solid (raises when the sheets do not close).
        tolerance (m) is the largest gap closed; merge joins coplanar faces across the seams."""
        from swpy import build
        return build.knit(self, surfaces, solid=solid, merge=merge, tolerance=tolerance)

    def sweep(self, profile, path, *, cut=False, merge=True, guides=None, twist=0.0, thickness=None, thickness2=None, wall="center", keep_normal=False,circular_diameter=None,
              orientation="path", direction=None, align_end_faces=False) -> "IFeature":
        """Sweep a closed profile along a sketch/edge path; twist in radians.
        guides are optional guide curves; cut=True removes material. thickness enables thin-wall sweep (m).
        keep_normal retains profile orientation rather than following the path tangent.
        orientation: "path", "guide", "guides", "min_twist" or "direction" (with direction=);
        align_end_faces carries the sweep through the faces the path starts and ends on."""
        from swpy import build
        return build.sweep(self, profile, path, cut=cut, merge=merge, guides=guides, twist=twist, thickness=thickness, thickness2=thickness2, wall=wall, keep_normal=keep_normal,circular_diameter=circular_diameter,
                           orientation=orientation, direction=direction, align_end_faces=align_end_faces)

    def loft(self, profiles, *, cut=False, merge=True, guides=None, closed=False, start_normal=False, end_normal=False, start_weight=None, end_weight=None,
             start_tangency=None, end_tangency=None, guide_influence="next_guide") -> "IFeature":
        """Loft ordered profiles (sketches or model faces). start/end_tangency: None, "normal",
        "faces" or "curvature" (to the faces around a face profile); weights are positive native
        tangent lengths for boss lofts; guide_influence: "next_guide", "next_sharp", "next_edge", "global"."""
        from swpy import build
        return build.loft(self, profiles, cut=cut, merge=merge, guides=guides, closed=closed, start_normal=start_normal, end_normal=end_normal,
                          start_weight=start_weight, end_weight=end_weight, start_tangency=start_tangency,
                          end_tangency=end_tangency, guide_influence=guide_influence)

    def rib(self, sketch, thickness, *, both=True, reverse=False, reverse_material=None, normal=False,
            draft=None, draft_outward=False, draft_from_wall=False) -> "IFeature":
        """Create a native rib from an open sketch. reverse_material=None picks the material side that
        meets the body (native side first); True/False force one side. draft (radians) tapers the rib
        from the sketch plane (draft_from_wall: from where it meets the body)."""
        from swpy import build
        return build.rib(self, sketch, thickness, both=both, reverse=reverse,
                         reverse_material=reverse_material, normal=normal, draft=draft,
                         draft_outward=draft_outward, draft_from_wall=draft_from_wall)

    def combine(self, bodies, operation="add", main=None) -> "IFeature":
        """Native Boolean feature (add/intersect/subtract).
        Subtract: bodies are tools and main is the retained target.
        Add/intersect: pass all input bodies and leave main=None."""
        from swpy import build
        return build.combine(self, bodies, operation, main)

    def mirror(self, features, plane, merge=True, geometry=False, *, knit=False) -> "IFeature":
        """Mirror features (geometry=True: faces only) or bodies (merge joins a copy touching the
        plane to its original, knit joins mirrored sheets) about a plane or planar face."""
        from swpy import build
        return build.mirror(self, features, plane, merge, geometry, knit=knit)

    def linear_pattern(self, features, direction, count, spacing, reverse=False, geometry=False,
                       *, direction2=None, count2=1, spacing2=0., reverse2=False, seed_only2=False, skip=None) -> "IFeature":
        """One/two direction pattern; counts include seed, spacings in metres.
        seed_only2 patterns only the original seed along direction2. skip leaves instances out:
        (i, j) pairs ((0, 0) is the seed) or native indices i * count2 + j."""
        from swpy import build
        return build.linear_pattern(self, features, direction, count, spacing, reverse, geometry,
                                     direction2=direction2, count2=count2, spacing2=spacing2,
                                     reverse2=reverse2, seed_only2=seed_only2, skip=skip)

    def circular_pattern(self, features, axis, count, angle=None, reverse=False, geometry=False,
                         *, equal_spacing=True, count2=None, angle2=None, equal_spacing2=True, symmetric=False,
                         skip=None) -> "IFeature":
        """Pattern about axis; angle is total span (rad), or increment if equal_spacing=False; counts
        include the seed. count2/angle2 define the opposite direction, symmetric=True mirrors the
        first instead. skip lists first-direction instances (1..count-1)."""
        from swpy import build
        return build.circular_pattern(self, features, axis, count, angle, reverse, geometry, equal_spacing=equal_spacing,
                                      count2=count2, angle2=angle2, equal_spacing2=equal_spacing2,
                                      symmetric=symmetric, skip=skip)

    def curve_pattern(self, features, curve, count, spacing=None, *, reverse=False, geometry=False,
                      alignment="tangent", method="transform") -> "IFeature":
        """Pattern along an edge, sketch segment or sketch; count includes the seed; spacing (m)
        between copies, or None for equal spacing from the seed to the curve's end (round a closed one). alignment 'tangent'/'seed',
        method 'transform'/'offset'."""
        from swpy import build
        return build.curve_pattern(self, features, curve, count, spacing, reverse=reverse, geometry=geometry,
                                   alignment=alignment, method=method)

    def fill_pattern(self, features, boundary, direction, spacing, *, margin=0.,
                     loop_spacing=None, geometry=False,
                     layout: Literal["square", "circular", "polygon", "perforated"] = "square",
                     sides: int = 6, stagger: float | None = None, count: int | None = None,
                     seed_cut: tuple | None = None, seed_rotation: float = 0.) -> "IFeature":
        """Fill pattern of existing features (or of a seed cut) on a planar face, oriented by a
        straight edge. layout: square rows, circular or regular-polygon (`sides`) rings round the
        seed, or perforated (staggered rows, `stagger` radians, default 60 degrees). Distances
        (spacing, margin and loop_spacing) are metres. count: instances per loop instead of the
        target spacing (not perforated). seed_cut: ('circle', diameter), ('square', side),
        ('diamond', diagonal) or ('polygon', corner radius) with features=None, cut at the face's
        centre; seed_rotation in radians."""
        from swpy import build
        return build.fill_pattern(self, features, boundary, direction, spacing, margin=margin,
                                  loop_spacing=loop_spacing, geometry=geometry, layout=layout,
                                  sides=sides, stagger=stagger, count=count, seed_cut=seed_cut,
                                  seed_rotation=seed_rotation)

    def sketch_pattern(self, features, sketch, *, centroid=True, geometry=False) -> "IFeature":
        """Pattern to the points of a sketch (the seed's centroid lands on each)."""
        from swpy import build
        return build.sketch_pattern(self, features, sketch, centroid=centroid, geometry=geometry)

    def table_pattern(self, features, points, coordinate_system, *, centroid=True,
                      geometry=False) -> "IFeature":
        """Pattern to a table of (x, y, z) points (m) in a coordinate system's axes; the seed is not
        listed."""
        from swpy import build
        return build.table_pattern(self, features, points, coordinate_system, centroid=centroid,
                                   geometry=geometry)

    def chamfer(self, edges, distance, angle=None, *, distance2=None, distance3=None, distance_face=None,
                propagate=True) -> "IFeature":
        """Chamfer edges (distance-angle, 45 degrees default, or two distances in metres; distance_face
        takes distance) or vertices (distance, distance2, distance3 along vertex.GetEdges())."""
        from swpy import build
        return build.chamfer(self, edges, distance, angle, distance2=distance2, distance3=distance3,
                             distance_face=distance_face, propagate=propagate)

    def variable_fillet(self, edge, start_radius, end_radius, *, middle_radius, view="*Isometric") -> "IFeature":
        """Variable-radius fillet on one straight edge, with midpoint control."""
        from swpy import build
        return build.variable_fillet(self,edge,start_radius,end_radius,middle_radius=middle_radius,view=view)

    def dome(self, faces, height, *, reverse=False, elliptical=False) -> "IFeature":
        """Dome (or, reverse=True, a dent) of `height` m on faces; elliptical for round faces."""
        from swpy import build
        return build.dome(self, faces, height, reverse=reverse, elliptical=elliptical)

    def shell(self, faces, thickness, outward=False, *, alternate=None) -> "IFeature":
        """Hollow the part with wall thickness, removing faces (a face, a list or a Faces query)."""
        from swpy import build
        return build.shell(self, faces, thickness, outward, alternate=alternate)

    def edit_shell(self, feature, *, thickness=None, alternate=None) -> "IFeature":
        """Change a shell's wall thickness and/or its other-thickness faces' thicknesses (in the order
        given at creation); faces cannot be added or removed."""
        from swpy import build
        return build.edit_shell(self, feature, thickness=thickness, alternate=alternate)

    def replace_face(self, faces, surface) -> "IFeature":
        """Replace faces with a sheet body (or surface feature); neighbouring faces extend or trim
        to it."""
        from swpy import build
        return build.replace_face(self, faces, surface)

    def freeform(self, face, height: float | None = None, *, points=None) -> "IFeature":
        """Deform a four-sided planar face into a smooth surface with its edges fixed: `height`
        pushes (> 0) or pulls its centre along the outward normal; `points`, a list of
        (point on the face, height) pairs, makes the surface pass through each point + height *
        normal (interpolating, so it may overshoot between points)."""
        from swpy import build
        return build.freeform(self, face, height, points=points)

    def parting_line(self, edges, pull, *, flip: bool = False) -> "IFeature":
        """Mold parting line along a closed loop of edges, pull direction normal to `pull`."""
        from swpy import mold
        return mold.parting_line(self, edges, pull, flip=flip)

    def shut_off_surface(self, edges) -> "IFeature":
        """Mold shut-off surface closing the through-openings bounded by `edges`."""
        from swpy import mold
        return mold.shut_off_surface(self, edges)

    def parting_surface(self, distance: float, *,
                        mode: Literal["perpendicular", "tangent", "normal"] = "perpendicular",
                        angle: float = 0.0, reverse: bool = False, knit: bool = True,
                        smooth: float | None = None) -> "IFeature":
        """Mold parting surface grown `distance` metres outward from the parting line."""
        from swpy import mold
        return mold.parting_surface(self, distance, mode=mode, angle=angle, reverse=reverse,
                                    knit=knit, smooth=smooth)

    def tooling_split(self, sketch, cavity_depth: float, core_depth: float, *,
                      interlock: float | None = None) -> "IFeature":
        """Cut the block outlined by `sketch` into cavity (along the pull) and core solids."""
        from swpy import mold
        return mold.tooling_split(self, sketch, cavity_depth, core_depth, interlock=interlock)

    def mold_surface_bodies(self) -> dict:
        """The core, cavity and parting surface bodies of the mold folders."""
        from swpy import mold
        return mold.mold_surface_bodies(self)

    def split_body(self, tools) -> "IFeature":
        """Split bodies by cutting references, retaining results in this part."""
        from swpy import build
        return build.split_body(self,tools)

    def simple_hole(self, face, point, diameter, depth=None) -> "IFeature":
        """Native simple hole on a planar face; model-space location, SI lengths."""
        from swpy import build
        return build.simple_hole(self,face,point,diameter,depth)

    def hole(self, face, points, size, *, kind="tap", standard="GB", depth=None, drill_depth=None,
             fit="normal", fastener=None) -> "IFeature":
        """Hole Wizard holes (tap/clearance/cbore/csink) sized from the native standard tables."""
        from swpy import holes
        return holes.hole(self, face, points, size, kind=kind, standard=standard, depth=depth,
                          drill_depth=drill_depth, fit=fit, fastener=fastener)

    def cosmetic_thread(self, edge, size, *, depth=None, standard="GB") -> "IFeature":
        """Cosmetic machine thread from a circular edge (shaft or hole)."""
        from swpy import holes
        return holes.cosmetic_thread(self, edge, size, depth=depth, standard=standard)

    # -- assemblies (swpy.assembly) ----------------------------------------------
    def components(self, top_level=True) -> list:
        """Components of an assembly (IComponent2)."""
        from swpy import assembly
        return assembly.components(self, top_level)

    def component(self, name) -> "IComponent2":
        """Component by name ('bracket-1'), or None."""
        from swpy import assembly
        return assembly.component(self, name)

    def add_component(self, path, at=(0.0, 0.0, 0.0), config="", *, anchor="center") -> "IComponent2":
        """Insert a part/assembly file at a position (SI); opens it silently if needed. anchor:
        'center' puts the bounding-box centre at `at` (native), 'origin' the component's origin."""
        from swpy import assembly
        return assembly.add_component(self, path, at, config, anchor=anchor)

    def component_planes(self, component) -> "Planes":
        """Front/Top/Right planes of a component, for mates."""
        from swpy import assembly
        return assembly.component_planes(component)

    def component_feature(self, component, name):
        """The specific object (IRefPlane, IRefAxis, ...) of a component's feature, taken from the
        component's part document (part-space readings). Use it instead of GetSpecificFeature2() on
        a feature reached through the component, after which closing the part can crash SOLIDWORKS."""
        from swpy import assembly
        return assembly.component_feature(component, name)

    def component_plane(self, component, name) -> dict:
        """A component's reference plane in assembly space: {"origin", "normal"}."""
        from swpy import assembly
        return assembly.component_plane(component, name)

    def component_axis(self, component, name) -> dict:
        """A component's reference axis in assembly space: {"origin", "direction"}."""
        from swpy import assembly
        return assembly.component_axis(component, name)

    def mate(self, a, b, kind="coincident", align="closest", flip=False, distance=0.0, angle=0.0, *,
             limits=None, positioning_only=False, lock_rotation=False, ratio=None, pitch=None, plane=None,
             position="center") -> "IMate2 | None":
        """Mate two entities: coincident, concentric, parallel, perpendicular, tangent, distance, angle,
        gear (ratio=(teeth_a, teeth_b)), screw and rack_pinion (pitch=travel per revolution); width
        and slot (position=), symmetric (plane=), hinge, linear_coupler (ratio=), universal_joint,
        profile_center, lock and cam (multi-face tangent contour). See swpy.assembly.mate."""
        from swpy import assembly
        return assembly.mate(self, a, b, kind, align, flip, distance, angle, limits=limits,
                             positioning_only=positioning_only, lock_rotation=lock_rotation, ratio=ratio,
                             pitch=pitch, plane=plane, position=position)

    def drive(self, driver, to=None, *, by=None, step=None, track=()) -> dict:
        """Move a mechanism by stepping a distance or angle mate (or a temporary one between a pair of
        planes) to `to` or `by`; stops at the first step the mate solver cannot meet. See
        swpy.assembly.drive."""
        from swpy import assembly
        return assembly.drive(self, driver, to, by=by, step=step, track=track)

    def motion_study(self, name=None, *, kind: str = "basic") -> "swpy.motion.MotionStudy":
        """Assembly: the motion study called name, or a new one, activated ('basic' Basic Motion,
        'animation', 'analysis' - Motion Analysis, SOLIDWORKS Motion add-in). Add motors, gravity,
        forces, springs; set duration, calculate(), read poses() / end_state() / mate_load() / history(). See swpy.motion."""
        from swpy import motion
        return motion.motion_study(self, name, kind=kind)

    def structural_member(self, path, standard, kind, size, *, corner="miter", angle=0.0, mirror=False,
                          groups=None) -> "IFeature":
        """Weldment structural member along a sketch or segments, from SOLIDWORKS' profile library
        (swpy.weldments.profiles / profile_sizes): corner 'miter'/'butt1'/'butt2'/None."""
        from swpy import weldments
        return weldments.structural_member(self, path, standard, kind, size, corner=corner, angle=angle,
                                           mirror=mirror, groups=groups)

    def weldment_trim(self, bodies, boundary, *, gap=0.0) -> "IFeature":
        """Weldment: trim/extend bodies to bodies or faces."""
        from swpy import weldments
        return weldments.trim(self, bodies, boundary, gap=gap)

    def end_cap(self, faces, thickness, *, offset=0.0) -> "IFeature":
        """Weldment: end caps on open member ends (outward, inset by offset)."""
        from swpy import weldments
        return weldments.end_cap(self, faces, thickness, offset=offset)

    def gusset(self, face1, face2, thickness, d1, d2, *, location="middle", sides="both") -> "IFeature":
        """Weldment: triangular gusset between two planar member faces (legs d1, d2)."""
        from swpy import weldments
        return weldments.gusset(self, face1, face2, thickness, d1, d2, location=location, sides=sides)

    def cosmetic_weld_bead(self, faces, other_faces, size) -> list:
        """Weldment: cosmetic seams between two face sets, size in metres; no solid material."""
        from swpy import weldments
        return weldments.cosmetic_weld_bead(self, faces, other_faces, size)

    def fillet_weld_bead(self, faces, other_faces, size, *, edge_count=1) -> "IFeature":
        """Weldment: full-length, one-sided solid fillet weld, without penetration."""
        from swpy import weldments
        return weldments.fillet_weld_bead(self, faces, other_faces, size, edge_count=edge_count)

    def cut_list(self) -> list:
        """Weldment cut list: [{"name", "quantity", "length", "description", "material", "bodies",
        "properties"}]."""
        from swpy import weldments
        return weldments.cut_list(self)

    def motion_studies(self) -> list:
        """Assembly: names of the motion studies."""
        from swpy import motion
        return motion.motion_studies(self)

    def component_linear_pattern(self, components, direction, count, spacing, *, reverse=False,
                                 direction2=None, count2=1, spacing2=0.0, reverse2=False) -> "IFeature":
        """Assembly: linear pattern of components along an edge or axis (counts include the seed)."""
        from swpy import assembly
        return assembly.component_linear_pattern(self, components, direction, count, spacing, reverse=reverse,
                                                 direction2=direction2, count2=count2, spacing2=spacing2,
                                                 reverse2=reverse2)

    def component_circular_pattern(self, components, axis, count, angle=None, *, equal_spacing=True,
                                   reverse=False) -> "IFeature":
        """Assembly: circular pattern of components (angle: total, default the full circle; or the
        step with equal_spacing=False)."""
        from swpy import assembly
        return assembly.component_circular_pattern(self, components, axis, count, angle,
                                                   equal_spacing=equal_spacing, reverse=reverse)

    def component_feature_pattern(self, components, pattern) -> "IFeature":
        """Assembly: pattern components like a part's pattern feature (pattern-driven)."""
        from swpy import assembly
        return assembly.component_feature_pattern(self, components, pattern)

    def component_sketch_pattern(self, components, sketch, *, reference="center") -> "IFeature":
        """Assembly: a copy of the components at every point of an assembly sketch."""
        from swpy import assembly
        return assembly.component_sketch_pattern(self, components, sketch, reference=reference)

    def mirror_components(self, components, plane) -> "IFeature":
        """Assembly: mirrored copies of components about a plane."""
        from swpy import assembly
        return assembly.mirror_components(self, components, plane)

    def mates(self) -> list:
        """Mate features of an assembly (IFeature; GetTypeName2() is 'MateCoincident', ...)."""
        from swpy import assembly
        return assembly.mates(self)

    def add_components(self, items, *, fixed=False, anchor="origin") -> list:
        """Insert many components at once: items (path, at), (path, at, rotation) or dicts with
        'path', 'at', 'rotation', 'config'; anchor 'origin' or 'center' goes to `at` (rotation: 9
        numbers or 3 rows, the component's axes in assembly coordinates). Returns them in order;
        nothing is fixed unless fixed=True."""
        from swpy import assembly
        return assembly.add_components(self, items, fixed=fixed, anchor=anchor)

    def remove_components(self, components) -> list:
        """Delete components (objects, names or a list) with their mates; returns the names."""
        from swpy import assembly
        return assembly.remove_components(self, components)

    def replace_component(self, component, path, *, all_instances=False, config="",
                          reattach_mates=True) -> list:
        """Replace a component (or every instance of its file) by another file in place; mates are
        reattached. Returns the new components."""
        from swpy import assembly
        return assembly.replace_component(self, component, path, all_instances=all_instances, config=config,
                                          reattach_mates=reattach_mates)

    def hide(self, components, hidden=True, *, display_state=None) -> list:
        """Hide components (objects, names or a list), or show them with hidden=False, in the active
        display state, a named one, a list or 'all'."""
        from swpy import assembly
        return assembly.hide(self, components, hidden, display_state=display_state)

    def show(self, components, *, display_state=None) -> list:
        """Show hidden components (see hide)."""
        from swpy import assembly
        return assembly.hide(self, components, False, display_state=display_state)

    def fix(self, components, fixed=True) -> list:
        """Fix components (IComponent2, names or a list); fixed=False floats them."""
        from swpy import assembly
        return assembly.fix(self, components, fixed)

    def bom(self, top_level=True, *, include_excluded=False, parts_only=False) -> list:
        """Bill of materials: [{'path', 'name', 'config', 'quantity'}]. top_level=False counts nested
        occurrences; parts_only=True leaves the subassemblies out."""
        from swpy import assembly
        return assembly.bom(self, top_level, include_excluded=include_excluded, parts_only=parts_only)

    def component_tree(self) -> list:
        """Every component, nested ones included: [{'name', 'parent', 'depth', 'path', 'config',
        'state', 'virtual', 'fixed'}] in tree order."""
        from swpy import assembly
        return assembly.component_tree(self)

    def set_component_state(self, component, state) -> "IComponent2":
        """'suppressed', 'lightweight' or 'resolved' (lightweight goes with the referenced file)."""
        from swpy import assembly
        return assembly.set_component_state(self, component, state)

    def make_virtual(self, component) -> "IComponent2":
        """Make a component virtual; returns the virtual component that replaces it."""
        from swpy import assembly
        return assembly.make_virtual(self, component)

    def add_virtual_part(self) -> "IComponent2":
        """Insert a new empty virtual part; build it inside `with asm.edit_virtual_part(component) as part:`."""
        from swpy import assembly
        return assembly.add_virtual_part(self)

    def edit_virtual_part(self, component):
        """Context manager yielding a virtual component's part as a Model; closes it and rebuilds the
        assembly on exit."""
        from swpy import assembly
        return assembly.edit_virtual_part(self, component)

    def interference(self, *, coincident=False) -> list:
        """Assembly interference detection: [{'components': (name, name), 'volume': m3}], largest first."""
        from swpy import assembly
        return assembly.interference(self, coincident=coincident)

    def neighbours(self, within=2e-3, *, contact=1e-6, patches=False, fit_depth=1e-3, facing=1e-3) -> list:
        """Component pairs within `within` (m): kind overlap/contact/gap, closest distance, points and
        the face types there (plane normal / cylinder axis, assembly space), nearest first.
        patches=True lists, for touching pairs, every pair of faces lying on each other ("patches"),
        curved faces touching along a line ("lines"), and on overlaps the faces pushed into each other
        by up to fit_depth ("fits": press fits, modelled threads, squeezed seals); on every row the faces
        facing each other across up to `facing` ("gaps": end play, shaft/bore clearance)."""
        from swpy import assembly
        return assembly.neighbours(self, within, contact=contact, patches=patches, fit_depth=fit_depth,
                                   facing=facing)

    def transform_component(self, component, transform):
        """Apply an absolute assembly-space native IMathTransform and solve mates."""
        from swpy import assembly
        return assembly.transform_component(self, component, transform)

    # -- drawings, saving, export (swpy.drawing) ------------------------------------
    def create_drawing(self, template=None, views="standard", *, units=None) -> "Model":
        """New drawing of this saved part/assembly with standard views (or a list like ['*Front']);
        template: path or name ('gb', 'iso' ...), units: 'mm', 'inch' ..."""
        from swpy import drawing
        return drawing.create_drawing(self, template, views, units=units)

    def add_view(self, model_path, view="*Front", at=(0.1, 0.1), *, scale=None, config=None) -> "IView":
        """Drawing: insert a named model view at a sheet position (m); scale: a number or a pair
        (1, 1.5), shown as a ratio in the view label."""
        from swpy import drawing
        return drawing.add_view(self, model_path, view, at, scale=scale, config=config)

    def add_sheet(self, name, size, *, scale=(1,1), first_angle=False, template=None):
        """Add and activate a custom-size drawing sheet (width, height in m)."""
        from swpy import drawing
        return drawing.add_sheet(self,name,size,scale=scale,first_angle=first_angle,template=template)

    def delete_sheet(self, name):
        """Delete a drawing sheet (not the only one)."""
        from swpy import drawing
        return drawing.delete_sheet(self, name)

    def activate_sheet(self, name):
        """Activate the named drawing sheet."""
        from swpy import drawing
        return drawing.activate_sheet(self,name)

    def sheets(self) -> list:
        """Drawing: sheet names."""
        from swpy import drawing
        return drawing.sheets(self)

    def views(self) -> list:
        """Drawing: views (IView) of the active sheet."""
        from swpy import drawing
        return drawing.views(self)

    def section_view(self, view, line, at, label="A", *, flip=False, exclude=None,
                     auto_hatch=True) -> "IView":
        """Drawing: full section of `view` along line=(p1, p2) (model points or sheet positions), at `at`;
        `exclude` components (or names) are shown uncut; `auto_hatch` alternates the hatch direction
        between components."""
        from swpy import drawing
        return drawing.section_view(self, view, line, at, label, flip=flip, exclude=exclude,
                                    auto_hatch=auto_hatch)

    def detail_view(self, view, center, radius, at, label="B", *, scale=None) -> "IView":
        """Drawing: detail of `view` in a circle (centre: model point or sheet position, radius: model m)."""
        from swpy import drawing
        return drawing.detail_view(self, view, center, radius, at, label, scale=scale)

    def dimension(self, view, *entities, at=None, kind="smart") -> "IDisplayDimension":
        """Drawing: dimension one or two edges/faces/vertices shown in `view` (kind smart/horizontal/
        vertical/diameter/radius/angular/chamfer)."""
        from swpy import drawing
        return drawing.dimension(self, view, *entities, at=at, kind=kind)

    def model_items(self, view=None, kinds=("dimensions",)) -> list:
        """Drawing: insert the model's dimensions (notes, cosmetic threads, hole callouts) into views."""
        from swpy import drawing
        return drawing.model_items(self, view, kinds)

    def note(self, text, at, *, view=None, font=None) -> "INote":
        """Drawing: a note at sheet position `at` (on the sheet, or attached to `view`)."""
        from swpy import drawing
        return drawing.note(self, text, at, view=view, font=font)

    def requirements(self, items, at, title="技术要求", *, font=None) -> "INote":
        """Drawing: numbered technical-requirement note."""
        from swpy import drawing
        return drawing.requirements(self, items, at, title, font=font)

    def center_marks(self, view, *, holes=True, fillets=False, slots=False) -> list:
        """Drawing: centre marks on the view's holes (fillets, slots), each once."""
        from swpy import drawing
        return drawing.center_marks(self, view, holes=holes, fillets=fillets, slots=slots)

    def center_line(self, view, a, b=None) -> "ICenterLine":
        """Drawing: centre line of a cylindrical face, or between two edges."""
        from swpy import drawing
        return drawing.center_line(self, view, a, b)

    def axis_line(self, view, a, b, *, width=0.00025) -> "ISketchSegment":
        """Drawing: axis (thin dash-dot) in a view between sheet positions; dimensionable."""
        from swpy import drawing
        return drawing.axis_line(self, view, a, b, width=width)

    def bom_table(self, view, at, *, kind="top", template=None, config=None) -> "ITableAnnotation":
        """Drawing: bill-of-materials table of the assembly in `view`, top-left at `at`."""
        from swpy import drawing
        return drawing.bom_table(self, view, at, kind=kind, template=template, config=config)

    def balloons(self, view, *, layout="square", style=None, numbers=None, gap=0.015, pitch=0.008) -> list:
        """Drawing: balloon each component in `view` once, with BOM item numbers (after `bom_table`) or
        your own `numbers` ({name: text} or a function). Returns (text, component)."""
        from swpy import drawing
        return drawing.balloons(self, view, layout=layout, style=style, numbers=numbers, gap=gap, pitch=pitch)

    def tolerance(self, display_dimension, kind="bilateral", lower=None, upper=None, *, hole_fit="",
                  shaft_fit="") -> dict:
        """Drawing: tolerance of a dimension (bilateral/symmetric/limit/min/max/basic/none/fit...; SI)."""
        from swpy import drawing
        return drawing.tolerance(display_dimension, kind, lower, upper, hole_fit=hole_fit, shaft_fit=shaft_fit)

    def surface_finish(self, view, entity, at, roughness, *, kind="machined", method="", sampling="") -> "ISFSymbol":
        """Drawing: surface-finish symbol on an edge/face in `view`, leader to `at` ('Ra 1.6')."""
        from swpy import drawing
        return drawing.surface_finish(self, view, entity, at, roughness, kind=kind, method=method, sampling=sampling)

    def datum(self, view, entity, label, at) -> "IDatumTag":
        """Drawing: datum feature symbol on an edge/face in `view`."""
        from swpy import drawing
        return drawing.datum(self, view, entity, label, at)

    def geometric_tolerance(self, view, entity, symbol, value, datums=(), *, at, diameter=False,
                            material=None) -> "IGtol":
        """Drawing: feature control frame (symbol from swpy.drawing.GTOL_SYMBOLS, value in m, datums)."""
        from swpy import drawing
        return drawing.geometric_tolerance(self, view, entity, symbol, value, datums, at=at,
                                           diameter=diameter, material=material)

    def table(self, rows, at, *, template="", widths=None, row_height=None, text_height=None,
              font=None, merge=(), border=None) -> "ITableAnnotation":
        """General table of text rows, top-left at `at` (a drawing sheet, or an annotation table in a
        part or assembly); column widths, row and text heights in m; merged cell ranges; outline."""
        from swpy import drawing
        return drawing.table(self, rows, at, template=template, widths=widths, row_height=row_height,
                             text_height=text_height, font=font, merge=merge, border=border)

    def draft_analysis(self, pull=(0.0, 1.0, 0.0), angle=math.radians(1.0), *, samples=48) -> list:
        """Part: per face draft kind and min / max draft against the pull direction."""
        from swpy import mold
        return mold.draft_analysis(self, pull, angle, samples=samples)

    def undercut_analysis(self, pull=(0.0, 1.0, 0.0), *, samples=24, offset=1e-6) -> list:
        """Part: per face, whether a mold pulling along +-pull releases it ('undercut' if not)."""
        from swpy import mold
        return mold.undercut_analysis(self, pull, samples=samples, offset=offset)

    def zebra(self, on=True, *, stripes=None, ratio=None, colors=None) -> dict:
        """Zebra stripes on / off with stripe count, ratio and colours; read back."""
        from swpy import render
        return render.zebra(self, on, stripes=stripes, ratio=ratio, colors=colors)

    def collides(self, moves, *, contact=False) -> bool:
        """Assembly: collision detection with components placed elsewhere (they do not move)."""
        from swpy import assembly
        return assembly.collides(self, moves, contact=contact)

    def collisions(self, moves) -> list:
        """Assembly: the component pairs that would overlap with components placed elsewhere."""
        from swpy import assembly
        return assembly.collisions(self, moves)

    def weld_symbol(self, entity, symbol="FILL", left="", right="", *, contour="none", other_side=None,
                    field=None, all_around=False) -> "IWeldSymbol":
        """ISO weld symbol on an edge / face / sketch segment (part, assembly or drawing view)."""
        from swpy import drawing
        return drawing.weld_symbol(self, entity, symbol, left, right, contour=contour,
                                   other_side=other_side, field=field, all_around=all_around)

    def flat_pattern_view(self, part_path, at=(0.15, 0.15), *, config="", bend_lines=True) -> "IView":
        """Drawing: flat pattern view of a sheet-metal part."""
        from swpy import drawing
        return drawing.flat_pattern_view(self, part_path, at, config=config, bend_lines=bend_lines)

    def bend_table(self, view, at, *, start="A", template=None) -> list:
        """Drawing: bend table of a flat pattern view; returns its rows."""
        from swpy import drawing
        return drawing.bend_table(self, view, at, start=start, template=template)

    def frame(self, *, binding=0.025, margin=0.01, thick=0.0005, thin=0.00025) -> tuple:
        """Drawing: sheet edge and border frame (GB margins), for a sheet without a sheet format."""
        from swpy import drawing
        return drawing.frame(self, binding=binding, margin=margin, thick=thick, thin=thin)

    def view_arrow(self, at, label, *, direction=(0, -1), length=0.012, head=(0.0038, 0.0012),
                   width=0.00025) -> "INote":
        """Drawing: viewing-direction arrow with its letter on the sheet (reference views, GB/T 4458.1)."""
        from swpy import drawing
        return drawing.view_arrow(self, at, label, direction=direction, length=length, head=head, width=width)

    def place_view(self, view, at) -> "IView":
        """Drawing: move a view (breaking its alignment) to sheet position `at`."""
        from swpy import drawing
        return drawing.place_view(self, view, at)

    def revision(self, description, *, revision=None, approved="", at=None, template=None) -> list:
        """Drawing: add a revision row (the revision table is made if missing); returns its rows."""
        from swpy import drawing
        return drawing.revision(self, description, revision=revision, approved=approved, at=at, template=template)

    def hole_table(self, view, at, *, origin=None, holes=None, start="A", template=None) -> "ITableAnnotation":
        """Drawing: hole table of the holes in `view`, measured from a vertex (default lower-left)."""
        from swpy import drawing
        return drawing.hole_table(self, view, at, origin=origin, holes=holes, start=start, template=template)

    def projected_view(self, view, at) -> "IView":
        """Drawing: view projected from `view` towards sheet position `at`."""
        from swpy import drawing
        return drawing.projected_view(self, view, at)

    def auxiliary_view(self, view, edge, at, label="C", *, flip=False) -> "IView":
        """Drawing: auxiliary view square onto a straight edge of `view`."""
        from swpy import drawing
        return drawing.auxiliary_view(self, view, edge, at, label, flip=flip)

    def break_view(self, view, start, end, *, axis="x", style="straight") -> "IView":
        """Drawing: leave out the stretch of `view` between two model points / sheet positions."""
        from swpy import drawing
        return drawing.break_view(self, view, start, end, axis=axis, style=style)

    def crop_view(self, view, center, radius) -> "IView":
        """Drawing: crop `view` to a circle (centre: model point or sheet position, radius: model m)."""
        from swpy import drawing
        return drawing.crop_view(self, view, center, radius)

    def broken_out_section(self, view, center, radius, depth) -> "IView":
        """Drawing: broken-out section in a circle of `view`, `depth` (model m) deep."""
        from swpy import drawing
        return drawing.broken_out_section(self, view, center, radius, depth)

    def title_block(self, **fields) -> dict:
        """Drawing: set title-block properties; returns {property: shown text} of the sheet format."""
        from swpy import drawing
        return drawing.title_block(self, **fields)

    def export(self, path, all_sheets=True, *, sheets=None, options=None, on_warning="warn") -> str:
        """Save a copy as .step/.x_t/.igs/.stl/.pdf/.dxf/.dwg/.png ... (format from the extension).
        options: STEP {"ap": 203/214}, STL {"binary", "units", "quality"}; native warnings go out as
        swpy.drawing.SaveWarning (on_warning="raise": FeatureError, "ignore")."""
        from swpy import drawing
        return drawing.export(self, path, all_sheets, sheets=sheets, options=options, on_warning=on_warning)

    def save(self, path=None, *, on_warning="warn", references=False) -> str:
        """Save (or save as path); references=True also saves changed referenced documents. Raises
        FeatureError with the reasons on failure; native warnings go out as swpy.drawing.SaveWarning
        (on_warning="raise": FeatureError, "ignore")."""
        from swpy import drawing
        return drawing.save(self, path, on_warning=on_warning, references=references)

    def set_decal(self, image, on, *, width=None, height=None, position=(0.0, 0.0), angle=0.0) -> dict:
        """Put an image on faces, a body, feature or component; width/height m, position (x, y) m,
        angle deg. Returns {'id', 'image', 'width', 'height', ...}."""
        from swpy import documents
        return documents.set_decal(self, image, on, width=width, height=height, position=position, angle=angle)

    def decals(self) -> list:
        from swpy import documents
        return documents.decals(self)

    def hide_decal(self, decal, hidden=True):
        from swpy import documents
        documents.hide_decal(self, decal, hidden)

    def remove_decal(self, decal=None):
        """Delete one decal (id or dict) or all of them."""
        from swpy import documents
        documents.remove_decal(self, decal)

    def set_flexible(self, components, flexible=True) -> list:
        """Subassemblies solved flexible (their mates move in this assembly) or rigid."""
        from swpy import assembly
        return assembly.set_flexible(self, components, flexible)

    def add_speedpak(self, kind="geometry", threshold=0.5, *, activate=False) -> str:
        """SpeedPak configuration under the active one ('geometry' or 'graphics'); returns its name."""
        from swpy import assembly
        return assembly.add_speedpak(self, kind, threshold, activate=activate)

    def speedpaks(self) -> dict:
        """{SpeedPak configuration: parent configuration}."""
        from swpy import assembly
        return assembly.speedpaks(self)

    def use_speedpak(self, components, used=True) -> list:
        """Subassembly components show their SpeedPak (or, used=False, the full configuration)."""
        from swpy import assembly
        return assembly.use_speedpak(self, components, used)

    def add_envelope(self, path, at=(0.0, 0.0, 0.0), config="", *, anchor="center") -> "IComponent2":
        """Insert a file as an envelope component (box centre, or origin with anchor="origin", at `at`, m)."""
        from swpy import assembly
        return assembly.add_envelope(self, path, at, config, anchor=anchor)

    def set_envelope(self, components, envelope=True) -> list:
        from swpy import assembly
        return assembly.set_envelope(self, components, envelope)

    def envelopes(self) -> list:
        from swpy import assembly
        return assembly.envelopes(self)

    def add_mate_reference(self, name, primary, kind="default", align="any", *, secondary=None,
                           secondary_kind="default", secondary_align="any", tertiary=None,
                           tertiary_kind="default", tertiary_align="any") -> dict:
        """Mate reference (for SmartMates): up to three entities with kinds and alignments."""
        from swpy import assembly
        return assembly.add_mate_reference(self, name, primary, kind, align, secondary=secondary,
                                           secondary_kind=secondary_kind, secondary_align=secondary_align,
                                           tertiary=tertiary, tertiary_kind=tertiary_kind,
                                           tertiary_align=tertiary_align)

    def mate_references(self) -> list:
        from swpy import assembly
        return assembly.mate_references(self)

    def smart_mate(self, component, others=None) -> list:
        """Mate a component to others by same-named mate references (SmartMates)."""
        from swpy import assembly
        return assembly.smart_mate(self, component, others)

    def add_exploded_view(self) -> str:
        """Create an exploded view in the active configuration (assembly); returns its name."""
        from swpy import assembly
        return assembly.add_exploded_view(self)

    def exploded_views(self) -> list:
        from swpy import assembly
        return assembly.exploded_views(self)

    def explode_step(self, components, distance=0.0, direction="y", *, angle=0.0, axis="z",
                     about_origin=False) -> dict:
        """Move components `distance` m along 'x'/'y'/'z' ('-y' reverses) and/or turn them `angle`
        degrees about `axis`; makes an exploded view first if there is none. Returns the step."""
        from swpy import assembly
        return assembly.explode_step(self, components, distance, direction, angle=angle, axis=axis,
                                     about_origin=about_origin)

    def explode_steps(self) -> list:
        from swpy import assembly
        return assembly.explode_steps(self)

    def delete_explode_step(self, name):
        from swpy import assembly
        assembly.delete_explode_step(self, name)

    def show_exploded(self, shown=True, name=None, *, view=None):
        """Show the assembly exploded (or collapsed), or in a drawing the drawing view `view`."""
        if view is not None:
            from swpy import drawing
            return drawing.show_exploded(view, shown)
        from swpy import assembly
        assembly.show_exploded(self, shown, name)

    def design_check(self, standard="gb", *, report=None) -> dict:
        """SOLIDWORKS Design Checker against a shipped standard (gb, iso ...) or a .swstd file:
        failure counts per criticality and per check."""
        from swpy import designcheck
        return designcheck.design_check(self, standard, report=report)

    def geometry_check(self, *, short_edge=1e-4, small_face=1e-4, sliver=1e-4,
                       knife_angle=math.radians(5)) -> dict:
        """SOLIDWORKS Utilities geometry check: counts of short edges, small / sliver faces, knife
        edges and vertices, discontinuous edges and faces."""
        from swpy import utilities
        return utilities.geometry_check(self, short_edge=short_edge, small_face=small_face, sliver=sliver,
                                        knife_angle=knife_angle)

    def compare_geometry(self, modified, *, config="", modified_config="", report=None) -> dict:
        """SOLIDWORKS Utilities geometry comparison of this (saved) part with `modified` (a Model
        or a path): unique / modified faces, added / removed volume regions, areas, volumes."""
        from swpy import utilities
        return utilities.compare_geometry(self, modified, reference_config=config,
                                          modified_config=modified_config, report=report)

    def recognize_features(self, kinds=("extrude", "revolve", "holes", "fillets"), *, fix_sketches=False,
                           allow_errors=False) -> list:
        """FeatureWorks: rebuild an imported body as features; returns the new feature names."""
        from swpy import featureworks
        return featureworks.recognize_features(self, kinds, fix_sketches=fix_sketches,
                                               allow_errors=allow_errors)

    def static_study(self, name="Static 1"):
        """A new SOLIDWORKS Simulation linear static study (swpy.simulation.Study): material, fix,
        force, pressure, gravity, mesh, run. The document must be saved."""
        from swpy import simulation
        return simulation.static_study(self, name)

    def studies(self) -> list:
        """Names of the document's Simulation studies."""
        from swpy import simulation
        return simulation.studies(self)

    def delete_study(self, name):
        from swpy import simulation
        simulation.delete_study(self, name)

    def add_camera(self, position, target=(0.0, 0.0, 0.0), *, name=None) -> str:
        """A camera at position aimed at target (m); the view looks through it. Returns its name."""
        from swpy import render
        return render.add_camera(self, position, target, name=name)

    def cameras(self) -> list:
        from swpy import render
        return render.cameras(self)

    def view_camera(self, name) -> dict:
        """Look through a camera; returns {'position', 'direction'}."""
        from swpy import render
        return render.view_camera(self, name)

    def scene(self) -> dict:
        from swpy import render
        return render.scene(self)

    def set_scene(self, file=None, *, background=None, gradient=None, floor_shadows=None) -> dict:
        """Scene file (.p2s path or shipped name) and/or plain background / gradient colours."""
        from swpy import render
        return render.set_scene(self, file, background=background, gradient=gradient,
                                floor_shadows=floor_shadows)

    def reset_scene(self) -> dict:
        from swpy import render
        return render.reset_scene(self)

    def lights(self) -> list:
        from swpy import render
        return render.lights(self)

    def render(self, path, *, width=1920, height=1080, quality="good") -> str:
        """PhotoView 360 render of the view (raises where SOLIDWORKS has no PhotoView 360)."""
        from swpy import render
        return render.render(self, path, width=width, height=height, quality=quality)

    def pack_and_go(self, folder, *, prefix="", suffix="", flatten=True, drawings=False,
                    overwrite=False) -> list:
        """Copy the document and every file it references into folder (Pack and Go), names with
        prefix/suffix, references between the copies updated. The open document keeps its file.
        Returns the paths written, the document's first."""
        from swpy import documents
        return documents.pack_and_go(self, folder, prefix=prefix, suffix=suffix, flatten=flatten,
                                     drawings=drawings, overwrite=overwrite)

    def rename_component_file(self, component, name, *, save=True):
        """Rename a component's file (in its folder) and update this assembly's reference; saved
        with the assembly unless save=False. Returns the component."""
        from swpy import assembly
        return assembly.rename_component_file(self, component, name, save=save)
