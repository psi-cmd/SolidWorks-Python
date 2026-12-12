"""SOLIDWORKS Simulation: linear static studies on parts and assemblies.

    study = model.static_study("Bracket")          # loads the Simulation add-in if needed
    study.material("Alloy Steel")                   # every solid body (or the part's own material)
    study.fix(face)                                 # fixed geometry
    study.force(end_face, (0, -100, 0))             # N, in model coordinates; or normal=100
    study.pressure(top_face, 2e6)                   # Pa, normal to the faces
    study.gravity()                                 # (0, -9.81, 0) m/s2 by default
    study.mesh()                                    # default element size, or size= in m
    result = study.run()                            # {'stress', 'displacement', 'safety_factor', ...}

Everything is SI (m, N, Pa). The add-in's own calls report success for loads they do not apply
(seen: AddForce3 stores no force components), so every fixture and load is read back, and run()
refuses a study without a fixture or with a zero load - the solver otherwise asks about it in a
dialog and can sit there.
"""

import os

from swpy import swconst as _c
from swpy.build import FeatureError

__all__ = ["simulation", "Study", "static_study", "studies", "delete_study", "STRESS", "DISPLACEMENT"]

STRESS = {"sx": 0, "sy": 1, "sz": 2, "txy": 3, "txz": 4, "tyz": 5, "p1": 6, "p2": 7, "p3": 8,
          "von_mises": 9, "intensity": 10}
DISPLACEMENT = {"ux": 0, "uy": 1, "uz": 2, "resultant": 3}

_ADDIN = "SldWorks.Simulation"
_METERS = 2              # swsLinearUnitMeters
_PASCAL = 0              # swsStrengthUnitPascal
_NEWTON = 0              # swsForceUnitNOrNm


def _sw():
    from swpy import documents
    return documents._sw()


def simulation():
    """The Simulation API object (ICosmosWorks), loading the add-in when it is not loaded.
    LoadAddIn on an add-in that is already loaded returned -1 and unloaded it, so it is only
    called when GetAddInObject has nothing."""
    sw = _sw()
    addin = sw.GetAddInObject(_ADDIN)
    if addin is None:
        from swpy import drawing
        dll = os.path.join(drawing._install_dir(), "Simulation", "cosworks.dll")
        if not os.path.isfile(dll):
            raise FeatureError(f"SOLIDWORKS Simulation is not installed ({dll} missing)")
        code = sw.LoadAddIn(dll)
        addin = sw.GetAddInObject(_ADDIN)
        if addin is None:
            raise FeatureError(f"loading SOLIDWORKS Simulation failed "
                               f"({_c.swLoadAddinError_e.name(code) or code}; is it licensed?)")
    api = addin.CosmosWorks
    if api is None:
        raise FeatureError("the Simulation add-in gave no API object")
    return api


def _cw_doc(model):
    from swpy import documents
    if model.doc.GetPathName() == "":
        raise FeatureError("save the document before a Simulation study (studies are stored with the file)")
    documents.activate(model)          # the Simulation API works on the active document
    doc = simulation().ActiveDoc
    if doc is None:
        raise FeatureError("Simulation has no active document")
    return doc


def _out(value):
    """(result, error code) from a call with an out parameter, or the bare result."""
    return value if isinstance(value, tuple) else (value, 0)


def studies(model):
    """Names of the Simulation studies of the document."""
    manager = _cw_doc(model).StudyManager
    return [manager.GetStudy(i).Name for i in range(manager.StudyCount)]


def delete_study(model, name):
    if name not in studies(model):
        raise ValueError(f"no study {name!r}; studies: {studies(model)}")
    _cw_doc(model).StudyManager.DeleteStudy(name)
    if name in studies(model):
        raise FeatureError(f"deleting study {name!r} failed")


def static_study(model, name="Static 1"):
    """Create a linear static study (solid mesh). An existing study of that name raises."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("a study needs a name")
    if name in studies(model):
        raise ValueError(f"study {name!r} exists (delete_study first)")
    study, code = _out(_cw_doc(model).StudyManager.CreateNewStudy3(
        name, 0, 0, 0))               # swsAnalysisStudyTypeStatic, solid mesh
    if study is None or code:
        raise FeatureError(f"creating static study {name!r} failed (error {code})")
    return Study(model, study)


def _plane(model):
    return model.planes.top


def _plane_components(model, vector):
    """Model-axis vector -> components along the Top Plane reference (in-plane 1, in-plane 2,
    normal). Seen live: component 2 of the Top Plane points along -Z, its normal along +Y."""
    x, y, z = (float(v) for v in vector)
    return x, -z, y


def _vector(value, label):
    try:
        v = [float(c) for c in value]
    except TypeError:
        raise ValueError(f"{label} must be three numbers, got {value!r}") from None
    if len(v) != 3:
        raise ValueError(f"{label} must be three numbers, got {value!r}")
    return v


def _faces(items):
    items = list(items) if isinstance(items, (list, tuple)) else [items]
    if not items:
        raise ValueError("no faces given")
    return items


class Study:
    """One Simulation study; methods add to it and return it, run() solves."""

    def __init__(self, model, study):
        self.model = model
        self.study = study
        self.fixtures = []
        self.loads = []
        self.meshed = False      # Mesh.NodeCount of a new study reported another study's mesh

    @property
    def name(self):
        return self.study.Name

    def __repr__(self):
        return f"<Study {self.name!r}: {len(self.fixtures)} fixtures, {len(self.loads)} loads>"

    # -- bodies and materials
    def _bodies(self):
        solid = self.study.SolidManager
        out = []
        for i in range(solid.ComponentCount):
            comp, _ = _out(solid.GetComponentAt(i, 0))
            for j in range(comp.SolidBodyCount):
                body, _ = _out(comp.GetSolidBodyAt(j, 0))
                out.append(body)
        return out

    def materials(self):
        """[(material name, E Pa, yield Pa)] of the study's solid bodies (None for none)."""
        out = []
        for body in self._bodies():
            m = body.GetSolidBodyMaterial()
            if m is None:
                out.append(None)
                continue
            e, _ = _out(m.GetPropertyByName(0, "EX", 0))
            y, _ = _out(m.GetPropertyByName(0, "SIGYLD", 0))
            out.append((m.MaterialName, e, y))
        return out

    def material(self, name, database=None):
        """Give every solid body a library material ('Alloy Steel'); database: a .sldmat path,
        default the one of the installation's that lists the name. Without a call the bodies keep
        the part's own material."""
        path = database or _material_database(name)
        for body in self._bodies():
            if not body.SetLibraryMaterial2(path, name):
                raise FeatureError(f"material {name!r} from {os.path.basename(path)} not taken")
        got = [m[0] if m else None for m in self.materials()]
        if any(g != name for g in got):
            raise FeatureError(f"material {name!r} not taken (bodies read {got})")
        return self

    # -- fixtures and loads
    def fix(self, faces):
        """Fixed geometry on faces (edges, vertices)."""
        lbc = self.study.LoadsAndRestraintsManager
        restraint, code = _out(lbc.AddRestraint(0, _faces(faces), None, 0))   # swsRestraintTypeFixed
        if restraint is None or code:
            raise FeatureError(f"fixing {len(_faces(faces))} entities failed (error {code})")
        self.fixtures.append(restraint)
        return self

    def force(self, faces, vector=None, *, normal=None):
        """A total force in N on faces: vector (fx, fy, fz) in model coordinates, or normal= along
        the faces' normals (positive pushes into the body). Read back after it is set."""
        if (vector is None) == (normal is None):
            raise ValueError("give a vector or normal=")
        if vector is not None:
            v = _vector(vector, "force")
            if not any(v):
                raise ValueError("a zero force")
        elif not float(normal):
            raise ValueError("a zero force")
        lbc = self.study.LoadsAndRestraintsManager
        faces = _faces(faces)
        empty = [0.0] * 6
        if normal is not None:
            force, code = _out(lbc.AddForce3(1, 0, 0, 0, 0, 0, [0.0], [float(normal)] + empty[1:], False, False,
                                             0, 0, _NEWTON, 0.0, [0] * 6, False, False, faces, None, False, 0))
            if force is None or code:
                raise FeatureError(f"normal force failed (error {code})")
            if abs(force.NormalForceOrTorqueValue - float(normal)) > 1e-9 * max(1.0, abs(normal)):
                force.ForceBeginEdit()
                force.NormalForceOrTorqueValue = float(normal)
                force.ForceEndEdit()
            if abs(force.NormalForceOrTorqueValue - float(normal)) > 1e-9 * max(1.0, abs(normal)):
                raise FeatureError(f"normal force reads {force.NormalForceOrTorqueValue}, not {normal}")
        else:
            plane = _plane(self.model)
            force, code = _out(lbc.AddForce3(0, 0, 0, 0, 0, 0, [0.0], empty, False, False, 0, 0, _NEWTON,
                                             0.0, [0] * 6, False, False, faces, plane, False, 0))
            if force is None or code:
                raise FeatureError(f"force failed (error {code})")
            c = _plane_components(self.model, v)
            force.ForceBeginEdit()                # AddForce3 stores no components: set them here
            force.SetReferenceGeometry(plane)
            force.SetForceComponentValues2(c[0] != 0, c[1] != 0, c[2] != 0, c[0], c[1], c[2])
            code = force.ForceEndEdit()
            got = force.GetForceComponentValues2(False, False, False, 0.0, 0.0, 0.0)
            values = [got[3 + i] if got[i] else 0.0 for i in range(3)]
            if code or max(abs(a - b) for a, b in zip(values, c)) > 1e-9 * max(1.0, max(map(abs, c))):
                raise FeatureError(f"force {v} not stored (read {values}, error {code})")
        self.loads.append(force)
        return self

    def pressure(self, faces, value):
        """Pressure in Pa normal to the faces (positive pushes into the body)."""
        value = float(value)
        if value == 0:
            raise ValueError("a zero pressure")
        lbc = self.study.LoadsAndRestraintsManager
        pressure, code = _out(lbc.AddPressure(0, _faces(faces), None, 0))    # swsPressureTypeNormal
        if pressure is None or code:
            raise FeatureError(f"pressure failed (error {code})")
        pressure.PressureBeginEdit()
        pressure.Unit = 0                      # N/m2
        pressure.Value = value
        code = pressure.PressureEndEdit()
        if code or abs(pressure.Value - value) > 1e-9 * abs(value):
            raise FeatureError(f"pressure {value} Pa not stored (read {pressure.Value}, error {code})")
        self.loads.append(pressure)
        return self

    def gravity(self, acceleration=(0.0, -9.81, 0.0)):
        """Gravity on the whole model, m/s2 in model coordinates."""
        a = _vector(acceleration, "acceleration")
        if not any(a):
            raise ValueError("a zero acceleration")
        lbc = self.study.LoadsAndRestraintsManager
        plane = _plane(self.model)
        gravity, code = _out(lbc.AddGravity(plane, 0))
        if gravity is None or code:
            raise FeatureError(f"gravity failed (error {code})")
        c = _plane_components(self.model, a)
        gravity.GravityBeginEdit()
        gravity.SetGravitationalAcclerationValues(*c)
        code = gravity.GravityEndEdit()
        got = list(gravity.GetGravitationalAcclerationValues(0.0, 0.0, 0.0))[-3:]
        if code or max(abs(g - v) for g, v in zip(got, c)) > 1e-9 * max(map(abs, c)):
            raise FeatureError(f"gravity {a} not stored (read {got}, error {code})")
        self.loads.append(gravity)
        return self

    # -- mesh and solve
    def mesh(self, size=None, tolerance=None, *, quality="high"):
        """Mesh the study: size and tolerance in m (default: SOLIDWORKS' own for the model).
        Returns (nodes, elements)."""
        if quality not in ("high", "draft"):
            raise ValueError("quality is 'high' or 'draft'")
        mesh = self.study.Mesh
        mesh.Quality = 1 if quality == "high" else 0
        got = mesh.GetDefaultElementSizeAndTolerance(_METERS, 0.0, 0.0)
        default_size, default_tol = (got[-2], got[-1]) if isinstance(got, tuple) else (None, None)
        size = float(size) if size is not None else default_size
        tolerance = float(tolerance) if tolerance is not None else (default_tol if size == default_size
                                                                    else size * 0.05)
        if not size or size <= 0 or tolerance <= 0 or tolerance >= size:
            raise ValueError(f"mesh size {size} and tolerance {tolerance} m: need 0 < tolerance < size")
        code = self.study.CreateMesh(_METERS, size, tolerance)
        mesh = self.study.Mesh
        if code or not mesh.NodeCount:
            raise FeatureError(f"meshing failed (error {code}, {mesh.NodeCount} nodes)")
        self.meshed = True
        return mesh.NodeCount, mesh.ElementCount

    def run(self):
        """Solve and return {'stress': max von Mises Pa, 'displacement': max resultant m,
        'safety_factor': lowest yield / max von Mises over the bodies, 'reaction': (fx, fy, fz) N,
        'nodes', 'elements'}. Meshes first if needed."""
        if not self.fixtures:
            raise FeatureError("the study has no fixture: the solver would ask about rigid body motion")
        if not self.loads:
            raise FeatureError("the study has no load")
        missing = [i for i, m in enumerate(self.materials()) if not m or not m[0] or not m[1]]
        if missing:
            raise FeatureError(f"solid bodies {missing} have no material: call material() or give the part one")
        if not self.meshed:
            self.mesh()
        code = self.study.RunAnalysis()
        if code:
            from swpy._interop import libraries
            name = libraries["cosworks"].swsRunAnalysisError_e.name(code)
            raise FeatureError(f"the analysis failed ({name or code})")
        stress = self.stress()[1]
        yields = [m[2] for m in self.materials() if m and m[2]]
        return {"stress": stress, "displacement": self.displacement()[1],
                "safety_factor": (min(yields) / stress) if yields and stress else None,
                "reaction": self.reactions(), "nodes": self.study.Mesh.NodeCount,
                "elements": self.study.Mesh.ElementCount}

    # -- results
    def _results(self):
        results = self.study.Results
        if results is None:
            raise FeatureError("the study has no results: run() first")
        return results

    def stress(self, component="von_mises"):
        """(min, max) stress in Pa over the nodes; component: one of STRESS."""
        if component not in STRESS:
            raise ValueError(f"component must be one of {sorted(STRESS)}")
        got, code = _out(self._results().GetMinMaxStress(STRESS[component], 0, 1, None, _PASCAL, 0))
        if code or got is None:
            raise FeatureError(f"reading {component} stress failed (error {code})")
        got = list(got)
        return got[1], got[3]

    def displacement(self, component="resultant"):
        """(min, max) displacement in m over the nodes; component: one of DISPLACEMENT."""
        if component not in DISPLACEMENT:
            raise ValueError(f"component must be one of {sorted(DISPLACEMENT)}")
        got, code = _out(self._results().GetMinMaxDisplacement(DISPLACEMENT[component], 1, None, _METERS, 0))
        if code or got is None:
            raise FeatureError(f"reading {component} displacement failed (error {code})")
        got = list(got)
        return got[1], got[3]

    def reactions(self):
        """Total reaction force (fx, fy, fz) in N at the fixtures (the sum over their nodes)."""
        got, code = _out(self._results().GetReactionForcesAndMoments(1, None, _NEWTON, 0))
        if code or got is None:
            raise FeatureError(f"reading reactions failed (error {code})")
        got = list(got)          # per node: node, fx, fy, fz, resultant, mx, my, mz, resultant moment
        return tuple(sum(got[i::9]) for i in (1, 2, 3))


def _material_database(name):
    """Path of the installed .sldmat that lists `name` (the first, as set_material does)."""
    from swpy import documents
    found = [m["database"] for m in documents.materials() if m["name"] == name]
    if not found:
        raise ValueError(f"no installed material database lists {name!r}")
    for path in documents._sw().GetMaterialDatabases() or []:
        if documents._database_name(path) == found[0]:
            return path
    raise ValueError(f"database {found[0]!r} of {name!r} not found")
