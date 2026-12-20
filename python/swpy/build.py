"""Build part geometry: sketches and features, in SI units, with clear errors instead of silent failures.

    with model.sketch(model.planes.front) as s:
        s.rect((0, 0), 100 * mm, 60 * mm)
    block = model.extrude(s, 20 * mm)
    with model.sketch(model.faces.normal(Z).largest()) as s:
        s.circle((0, 0), 10 * mm)
    model.cut(s)                                  # through all
    model.fillet(model.edges.parallel(Z), 3 * mm)

Used through `Model` methods; see docs/guide/12-building-models.md.
"""
import functools
import inspect
import math
import re
from typing import Literal
from swpy import swconst as _c


class FeatureError(RuntimeError):
    """SOLIDWORKS refused to create a feature (most API calls fail silently - SwPy raises instead).

    `native` holds SOLIDWORKS' own messages about the failure ('The sketch contains an open contour.'),
    read from the session's message queue; `what` names the operation; `advice` is SwPy's suggestion
    of what to change (kept in the message whatever SOLIDWORKS says)."""

    def __init__(self, *args, what=None, native=(), advice=""):
        super().__init__(*args)
        self.what = what
        self.native = list(native)
        self.advice = advice


# -- failure diagnostics -------------------------------------------------------------------------------

_HEADER = re.compile(r" - Rebuild Errors$")
_PREFIX = re.compile(r"^[^:\r\n]{1,80}?: (?=\S)")
_depth = 0


def native_messages():
    """SOLIDWORKS' messages since the last call (the queue empties on reading), as
    [(text, id, type)]; the per-document '<title> - Rebuild Errors' headers are left out."""
    import sys
    sw = getattr(sys.modules.get("swpy._host"), "_sw", None)       # outside SOLIDWORKS: no host loaded
    if sw is None:
        return []
    count, texts, ids, types = sw.GetErrorMessages()
    if not count:
        return []
    out = []
    for text, mid, kind in zip(texts or [], ids or [], types or []):
        text = " ".join(str(text).split())
        if text and not _HEADER.search(text):
            out.append((text, mid, kind))
    return out


def _reasons(messages):
    """Message texts without the feature-name prefix ('Cut-Extrude1: '), each once, in order."""
    out = []
    for text, _, _ in messages:
        reason = _PREFIX.sub("", text, count=1)
        if reason not in out:
            out.append(reason)
    return out


def diagnosed(fn):
    """Decorator: a FeatureError raised by `fn` carries SOLIDWORKS' own reasons. Stale messages are
    discarded first; nested diagnosed calls report through the outermost one."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        global _depth
        if _depth:
            return fn(*args, **kwargs)
        _depth += 1
        try:
            native_messages()
            return fn(*args, **kwargs)
        except FeatureError as e:
            reasons = _reasons(native_messages())
            if reasons and not e.native:
                e.native = reasons
                text = "; ".join(reasons)
                e.args = ((f"{e.what} failed: {text}" + (f"; {e.advice}" if e.advice else "")) if e.what
                          else f"{e.args[0] if e.args else ''} (SOLIDWORKS: {text})",) + e.args[1:]
            raise
        finally:
            _depth -= 1
    wrapper.__wrapped_diagnosed__ = True
    return wrapper


def _body_count(model):
    return len(model.bodies())


def _merged(model, feature, what, before):
    """A merging boss that left a new body touching another one (zero-thickness contact: an edge, a
    tangent line or a point) is deleted and reported; SOLIDWORKS keeps such a body separate silently.
    A new body clear of the others is a deliberate multibody part and passes."""
    if before is None or feature is None:
        return feature
    bodies = model.bodies()
    if len(bodies) <= before:
        return feature
    new = {f.GetBody().Name for f in (feature.GetFaces() or []) if f.GetBody() is not None}
    for body in bodies:
        if body.Name not in new:
            continue
        for other in bodies:
            if other.Name in new:
                continue
            distance, point, _ = model.doc.ClosestDistance(body, other)
            if distance is not None and distance < 1e-9:
                name, touched = feature.Name, other.Name          # read before the delete invalidates them
                _delete_feature(model.doc, feature)
                at = ", ".join(f"{v * 1000:.3f}" for v in point)
                raise FeatureError(
                    f"{what} failed: the new solid only touches {touched} (at {at} mm) without "
                    f"overlapping it - zero-thickness contact, so SOLIDWORKS kept it as a separate body "
                    f"({name} deleted). Overlap the profile with the part, or keep it clear of it "
                    f"(merge=False for an intended separate body)", what=what)
    return feature


def _delete_feature(doc, feature):
    """Delete a feature, keeping its sketch."""
    doc.ClearSelection2(True)
    if feature.Select2(False, 0):
        doc.Extension.DeleteSelection2(0)
    doc.ClearSelection2(True)


def gear_outline(module, teeth, *, pressure_angle=math.radians(20), addendum=1.0, dedendum=1.25,
                 rotation=0.0, points=8):
    """Closed outline of a standard involute spur gear around the origin, as drawing steps:
    ("spline", [p...]) for flanks (radial below the base circle, no undercut modelled) and
    ("arc", start, end) counter-clockwise about the origin for tips and roots.

    addendum/dedendum are multiples of the module. Tooth 0 is centred on angle `rotation` (rad).
    An internal gear's tooth spaces are the same outline with addendum and dedendum swapped."""
    if module <= 0 or addendum <= 0 or dedendum <= 0:
        raise ValueError("module, addendum and dedendum must be positive")
    if not isinstance(teeth, int) or teeth < 6:
        raise ValueError("teeth must be an integer >= 6")
    if not 0 < pressure_angle < math.pi / 2 or not isinstance(points, int) or points < 3:
        raise ValueError("pressure_angle must be in (0, pi/2) and points an integer >= 3")
    r = module * teeth / 2
    rb, ra, rf = r * math.cos(pressure_angle), r + addendum * module, r - dedendum * module
    if rf <= 0 or ra <= rb:
        raise ValueError("root radius must be positive and the tip above the base circle")

    def inv(a):
        return math.tan(a) - a

    def half(rho):                                   # half angular tooth thickness at radius rho
        return math.pi / (2 * teeth) + inv(pressure_angle) - inv(math.acos(min(1.0, rb / rho)))

    r0, pitch = max(rb, rf), 2 * math.pi / teeth
    if half(ra) <= 0 or pitch / 2 - half(r0) <= 0:
        raise ValueError("pointed teeth or no tooth space: check module, teeth, addendum and dedendum")

    def at(rho, angle):
        return (rho * math.cos(angle), rho * math.sin(angle))

    # Even spacing along the flank (involute arc length grows with t^2): uniform t crowds the points at
    # the base-circle cusp and the interpolating spline overshoots there.
    t0, ta = (r0 / rb) ** 2 - 1, (ra / rb) ** 2 - 1
    radii = [rb * math.sqrt(1 + t0 + (ta - t0) * i / (points - 1)) for i in range(points)]
    # Below the base circle the flank continues radially; it stays in the same spline (the involute
    # leaves the base circle radially) - a separate line there lets the spline loop at the cusp.
    radial = [rf, (rf + rb) / 2] if rf < rb else []
    steps = []
    for k in range(teeth):
        c = rotation + k * pitch
        steps.append(("spline", [at(rho, c - half(r0)) for rho in radial] +
                      [at(rho, c - half(rho)) for rho in radii]))
        steps.append(("arc", at(ra, c - half(ra)), at(ra, c + half(ra))))
        steps.append(("spline", [at(rho, c + half(rho)) for rho in reversed(radii)] +
                      [at(rho, c + half(r0)) for rho in reversed(radial)]))
        steps.append(("arc", at(rf, c + half(r0)), at(rf, c + pitch - half(r0))))
    return steps


def _check(feature, what, hint="", advice=""):
    """Raise for a missing feature or one with a rebuild error. `hint` is a guess used only when
    SOLIDWORKS gives no reason of its own (see `diagnosed`); `advice` is always kept."""
    if feature is None:
        text = "; ".join(x for x in (hint, advice) if x)
        raise FeatureError(f"{what} failed" + (f": {text}" if text else ""), what=what, advice=advice)
    if "IFeature" in getattr(feature, "interfaces", ()):
        error, warning = feature.GetErrorCode2(False)
        if error and not warning:
            name = (_c.swFeatureError_e.name(error) or "").replace("swFeatureError", "")
            raise FeatureError(f"{what} failed: feature error {error}" + (f" ({name})" if name else ""),
                               what=what)
    return feature


def _unique(items):
    """Items in order without repeats (COM proxies compare by identity); Sketch -> its feature."""
    out = []
    for item in items:
        item = item.feature if isinstance(item, Sketch) else item
        if item is not None and item not in out:
            out.append(item)
    return out


def _select(doc, items, append=False, mark=0):
    """Select SOLIDWORKS entities/features/bodies in doc; returns how many landed in doc's selection.

    Native Select calls report success for an entity of another open document (it is selected
    there), and raise for stale ones, so the count comes from doc's own selection manager.
    """
    if not append:
        doc.ClearSelection2(True)
    sm = doc.SelectionManager
    before = sm.GetSelectedObjectCount2(-1)
    count = 0
    for item in _unique(items):
        try:
            if "IFeature" in item.interfaces:
                ok = item.Select2(True, mark)
            elif "IBody2" in item.interfaces:
                ok = item.Select(True, mark)
            elif "IComponent2" in item.interfaces:
                data = sm.CreateSelectData()
                data.Mark = mark
                ok = item.Select4(True, data, False)     # (Append, Data, ShowPopup)
            else:
                data = sm.CreateSelectData()
                data.Mark = mark
                ok = item.Select4(True, data)
        except Exception:
            ok = False
        count += 1 if ok else 0
    return min(count, sm.GetSelectedObjectCount2(-1) - before)


def _as_list(items):
    if items is None:
        return []
    if hasattr(items, "interfaces") or isinstance(items, Sketch):
        return [items]
    return list(items)


# ---------------------------------------------------------------- sketches

_RELATION_ALIASES = {"equal": "samelength", "pierce": "atpierce", "midpoint": "atmiddle",
                     "collinear": "colinear", "merge": "mergepoints", "intersection": "atintersect"}


def _relation_name(kind):
    names = {getattr(_c.swConstraintType_e, n): n[len("swConstraintType_"):].lower()
             for n in dir(_c.swConstraintType_e) if n.startswith("swConstraintType_")}
    inverse = {v: k for k, v in _RELATION_ALIASES.items()}
    name = names.get(kind, str(kind))
    return inverse.get(name, name)


class Sketch:
    """A 2D sketch being drawn (inside `with model.sketch(plane_or_face) as s:`).

    Coordinates are sketch coordinates (x, y) in metres; `feature` is the sketch feature once the
    `with` block ends.
    """

    def __init__(self, model, on):
        self.model = model
        self.on = on
        self.feature = None
        self.segments = []

    @property
    def _sm(self):
        return self.model.doc.SketchManager

    def __enter__(self):
        doc = self.model.doc
        if doc.GetActiveSketch2() is not None:
            raise FeatureError("a sketch is already active")
        self._previous_sketch_flags = self._sm.AddToDB, self._sm.DisplayWhenAdded
        if self.on is not None and _select(doc, [self.on]) == 0:
            raise FeatureError("could not select the sketch plane/face")
        self._sm.InsertSketch(True)
        sketch = doc.GetActiveSketch2()
        if sketch is None:
            raise FeatureError("could not start a sketch (select a plane or a planar face)")
        self._sketch = sketch
        self._sm.AddToDB = True                 # exact coordinates: no snapping or inferencing
        self._sm.DisplayWhenAdded = False
        return self

    def __exit__(self, *exc):
        self._sm.AddToDB = False
        self._sm.DisplayWhenAdded = True
        from swpy._interop import sldworks
        self.feature = sldworks.IFeature(self._sketch)
        try:
            self._sm.InsertSketch(True)              # leave the sketch
        finally:
            self._sm.AddToDB, self._sm.DisplayWhenAdded = self._previous_sketch_flags
            self.model.doc.ClearSelection2(True)
        return False

    def __repr__(self):
        return f"<Sketch {self.feature.Name if self.feature else '(open)'}: {len(self.segments)} segments>"

    def _add(self, segment, what):
        if segment is None:
            raise FeatureError(f"sketch {what} failed")
        self.segments.append(segment)
        return segment

    def line(self, start, end):
        """Line from start (x, y) to end (x, y)."""
        return self._add(self._sm.CreateLine(start[0], start[1], 0, end[0], end[1], 0), "line")

    def centerline(self, start, end):
        """Construction centerline (the axis of a revolve)."""
        return self._add(self._sm.CreateCenterLine(start[0], start[1], 0, end[0], end[1], 0), "centerline")

    def circle(self, center, radius):
        """Circle by center and radius."""
        return self._add(self._sm.CreateCircleByRadius(center[0], center[1], 0, radius), "circle")

    def arc(self, center, start, end, clockwise=False):
        """Arc around center from start to end (counter-clockwise unless clockwise=True)."""
        return self._add(self._sm.CreateArc(center[0], center[1], 0, start[0], start[1], 0, end[0], end[1], 0,
                                            -1 if clockwise else 1), "arc")

    def rect(self, center, width, height):
        """Rectangle centred on center."""
        lines = self._sm.CreateCenterRectangle(center[0], center[1], 0,
                                               center[0] + width / 2, center[1] + height / 2, 0)
        if not lines:
            raise FeatureError("sketch rectangle failed")
        self.segments.extend(lines)
        return lines

    def corner_rect(self, corner1, corner2):
        """Rectangle by two opposite corners."""
        lines = self._sm.CreateCornerRectangle(corner1[0], corner1[1], 0, corner2[0], corner2[1], 0)
        if not lines:
            raise FeatureError("sketch rectangle failed")
        self.segments.extend(lines)
        return lines

    def polyline(self, points, close=True):
        """Connected lines through points; closed back to the first point by default."""
        pts = list(points)
        pairs = list(zip(pts, pts[1:] + pts[:1] if close else pts[1:]))
        return [self.line(a, b) for a, b in pairs]

    def point(self, p):
        """Sketch point."""
        return self._add(self._sm.CreatePoint(p[0], p[1], 0), "point")

    def spline(self, points, natural=True):
        """Interpolating spline through 2D sketch coordinates (metres)."""
        from System import Array, Double
        return self._add(self._sm.CreateSpline2(
            Array[Double]([v for x, y in points for v in (x, y, 0.0)]), natural), "spline")

    def equation_curve(self, x, y, lower, upper, *, z=None):
        """Native equation-driven spline; expression coordinates use document units.

        x="" selects explicit y=f(x) in 2D; otherwise x,y are functions of t.
        In 3D supply all three parametric expressions. Bounds are native
        expression strings, not SI distances.
        """
        if self._sketch.Is3D():
            if not x or not y or not z:
                raise ValueError("3D equation curves require x, y, z expressions")
        elif z is not None:
            raise ValueError("z expression requires a 3D sketch")
        if not y or any(not isinstance(v,str) for v in (x,y,lower,upper)) or (z is not None and not isinstance(z,str)):
            raise ValueError("equation expressions and bounds must be strings")
        return self._add(self._sm.CreateEquationSpline2(
            x,y,z or "",lower,upper,False,0.,0.,0.,True,True),"equation curve")

    def ellipse(self, center, major, minor):
        """Ellipse from center and major/minor axis endpoints in sketch coordinates."""
        return self._add(self._sm.CreateEllipse(*center, 0, *major, 0, *minor, 0), "ellipse")

    def conic(self, start, end, control, rho=0.5):
        """Conic from start to end, tangent at both ends to the lines through `control` (the top
        vertex where the end tangents meet). rho (0 < rho < 1) places the shoulder point, which the
        curve passes through, on the line from the chord's midpoint M to control: M + rho*(control - M).
        rho < 0.5 is an ellipse arc, 0.5 a parabola, > 0.5 a hyperbola. Sketch coordinates (m)."""
        import math
        if not (isinstance(rho, (int, float)) and 0 < rho < 1):
            raise ValueError("rho must be between 0 and 1 (exclusive)")
        (x0, y0), (x2, y2), (x1, y1) = start, end, control
        if abs((x2 - x0) * (y1 - y0) - (y2 - y0) * (x1 - x0)) <= 1e-12 * max(
                1e-12, math.hypot(x2 - x0, y2 - y0) * math.hypot(x1 - x0, y1 - y0)):
            raise ValueError("control must not lie on the line through start and end")
        mx, my = (x0 + x2) / 2, (y0 + y2) / 2
        sx, sy = mx + rho * (x1 - mx), my + rho * (y1 - my)
        # native argument names say focus/apex; they are the top vertex and the shoulder point
        return self._add(self._sm.CreateConic(x1, y1, 0, sx, sy, 0, x0, y0, 0, x2, y2, 0), "conic")

    def polygon(self, center, vertex, sides, inscribed=True):
        """Regular polygon around center; `vertex` lies on the defining circle.

        inscribed=True: the corners lie on the circle (vertex is a corner, across-corners = 2r).
        inscribed=False: the circle touches the flats (vertex is an edge midpoint, across-flats = 2r,
        e.g. a hex nut). Native CreatePolygon always treats its point as a corner, so the corner is
        computed here."""
        if not isinstance(sides, int) or sides < 3:
            raise ValueError("sides must be an integer >= 3")
        if not inscribed:
            dx, dy = vertex[0] - center[0], vertex[1] - center[1]
            k, c, s = 1 / math.cos(math.pi / sides), math.cos(math.pi / sides), math.sin(math.pi / sides)
            vertex = (center[0] + k * (dx * c - dy * s), center[1] + k * (dx * s + dy * c))
        segments = self._sm.CreatePolygon(*center, 0, *vertex, 0, sides, inscribed)
        if not segments:
            raise FeatureError("sketch polygon failed")
        self.segments.extend(segments)
        return segments

    def gear(self, center, module, teeth, **options):
        """Closed involute spur gear outline (see gear_outline for options); returns the segments.
        For an internal gear, cut gear(..., addendum=1.25, dedendum=1.0) from a ring."""
        cx, cy = center

        def p(q):
            return (cx + q[0], cy + q[1])
        out = []
        for kind, *data in gear_outline(module, teeth, **options):
            out.append(self.spline([p(q) for q in data[0]]) if kind == "spline"
                       else self.arc(center, p(data[0]), p(data[1])))
        return out

    def to_sketch(self, point):
        """Transform a model-space 3D point to sketch-space 3D coordinates."""
        a = self._sketch.ModelToSketchTransform.ArrayData
        return tuple(a[12] * sum(point[i] * a[3*i+j] for i in range(3)) + a[9+j]
                     for j in range(3))

    def to_model(self, point):
        """Transform a sketch-space point (2D or 3D) into model space."""
        p = tuple(point)
        if len(p) == 2:
            p += (0.0,)
        a = self._sketch.ModelToSketchTransform.Inverse().ArrayData
        return tuple(a[12] * sum(p[i] * a[3*i+j] for i in range(3)) + a[9+j]
                     for j in range(3))

    def _derived(self, items, operation, what):
        doc = self.model.doc
        before = list(self._sketch.GetSketchSegments() or [])
        _marked(doc, items, 0, False)
        old = self._sm.AddToDB
        self._sm.AddToDB = False
        try:
            if not operation():
                raise FeatureError(f"{what} failed")
            new = [x for x in self._sketch.GetSketchSegments() or [] if x not in before]
            if not new:
                raise FeatureError(f"{what} created nothing (is the geometry edge-on to the sketch plane, "
                                   "or a face without inner loops?)")
            self.segments.extend(new)
            return new
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def project(self, items, chain=False, inner_loops=False):
        """Convert/project model edges, faces or sketch entities onto this sketch.

        A face gives its outer loop; inner_loops=True gives only its inner loops (holes) instead -
        project twice for both. chain is not supported: SOLIDWORKS ignores it (only the selected
        entities are converted), so pass every edge, the face or the sketch feature. Geometry edge-on
        to the sketch plane converts to nothing and raises FeatureError.
        """
        if chain:
            raise ValueError("SOLIDWORKS ignores chain for convert entities; pass all edges, the face or the sketch")
        return self._derived(items, lambda: self._sm.SketchUseEdge3(False, inner_loops), "project")

    def constrain(self, items, kind):
        """Add a geometric relation by native enum value or name: 'horizontal', 'vertical',
        'parallel', 'perpendicular', 'tangent', 'coincident', 'concentric', 'equal', 'collinear',
        'midpoint', 'pierce', 'fixed', 'symmetric', ... (any swConstraintType_e name).

        A relation SOLIDWORKS does not allow between these entities (tangent between two lines, a
        parallel with one line) raises FeatureError before anything is added; one that would
        over-define the sketch or leave it without a solution is removed again and raises.
        Returns the native relation.
        """
        if isinstance(kind, str):
            name = _RELATION_ALIASES.get(kind.lower(), kind).upper()
            kind = getattr(_c.swConstraintType_e, "swConstraintType_" + name, None)
            if kind is None:
                raise ValueError(f"unknown sketch relation {name.lower()!r}")
        entities = _as_list(items)
        if not entities:
            raise ValueError("a sketch relation needs at least one entity")
        from swpy.com import dispatch_array
        manager = self._sketch.RelationManager
        array = dispatch_array(entities)
        allowed = manager.GetAllowedRelations(array)
        if allowed is not None and kind not in list(allowed):   # unchecked, a single-line parallel crashed SOLIDWORKS
            raise FeatureError(f"{_relation_name(kind)} is not possible between these entities "
                               f"(allowed: {', '.join(_relation_name(k) for k in sorted(allowed))})")
        bad = (_c.swConstrainedStatus_e.swOverConstrained, _c.swConstrainedStatus_e.swNoSolution,
               _c.swConstrainedStatus_e.swInvalidSolution)
        before, status = manager.GetRelationsCount(0), self._sketch.GetConstrainedStatus()
        relation = manager.AddRelation(array, kind)
        points = [e for e in entities if "ISketchPoint" in getattr(e, "interfaces", ())]
        if kind == _c.swConstraintType_e.swConstraintType_COINCIDENT and len(points) == len(entities) == 2:
            # two coincident sketch points merge into one (the other is deleted): no relation is recorded
            try:
                apart = max(abs(getattr(points[0], c) - getattr(points[1], c)) for c in "XYZ") > 1e-9
            except Exception:       # a merged point is disconnected
                apart = False
            if apart:
                raise FeatureError("the sketch points were not merged")
            return relation
        if relation is None or manager.GetRelationsCount(0) == before:
            raise FeatureError(f"sketch relation {_relation_name(kind)} was not added")
        if self._sketch.GetConstrainedStatus() in bad and status not in bad:
            manager.DeleteRelation(relation)
            raise FeatureError(f"sketch relation {_relation_name(kind)} conflicts with the existing relations "
                               "or dimensions (removed)")
        return relation

    def dimension(self, items, at: tuple[float, float], *,
                  kind: Literal["auto", "horizontal", "vertical", "radius", "diameter"] = "auto",
                  value: float | None = None, driven=False, configurations=None) -> "IDimension":
        """Create a driving or measured reference sketch dimension at a sketch-space label position (m).

        items are selected segments or points; "auto" with two lines is an angle.
        value is SI (m or radians); None retains the measured value. The value
        applies to the active configuration, or to configurations ("all" or
        names; then only to those). On geometry that is already fully defined a
        driving dimension is refused (SOLIDWORKS would make it driven); use
        driven=True for a measured one. Returns the native dimension.
        """
        if driven and value is not None:
            raise ValueError("a driven dimension cannot specify a value")
        if configurations is not None and value is None:
            raise ValueError("configurations scope a value")
        from swpy._host import _sw
        from swpy.model import _configuration_scope
        doc = self.model.doc
        scope = _configuration_scope(self.model, configurations) if configurations is not None else (1, None)
        method = {"auto": "AddDimension2", "horizontal": "AddHorizontalDimension2",
                  "vertical": "AddVerticalDimension2", "radius": "AddRadialDimension2",
                  "diameter": "AddDiameterDimension2"}[kind]
        position = self.to_model(at)
        preference = _c.swUserPreferenceToggle_e.swInputDimValOnCreate
        old_input = _sw.GetUserPreferenceToggle(preference)
        old_db = self._sm.AddToDB
        try:
            _sw.SetUserPreferenceToggle(preference, False)
            self._sm.AddToDB = False
            _marked(doc, items, 0, False)
            display = _check(getattr(doc, method)(*position), "sketch dimension")
            dim = _check(display.GetDimension2(0), "sketch dimension value")
            if driven:
                dim.DrivenState = 1
                if dim.DrivenState != 1:
                    raise FeatureError("could not set driven dimension")
            elif dim.DrivenState == 1:   # over-defining: SOLIDWORKS creates it driven (verified)
                doc.ClearSelection2(True)
                if display.GetAnnotation().Select3(False, None):
                    doc.EditDelete()
                raise FeatureError("the sketch already defines this: a driving dimension would over-define it "
                                   "(use driven=True for a measured one)")
            if value is not None:
                status = dim.SetSystemValue3(value, *scope)
                if status:
                    raise FeatureError(f"set sketch dimension failed: {status}")
            return dim
        finally:
            self._sm.AddToDB = old_db
            _sw.SetUserPreferenceToggle(preference, old_input)
            doc.ClearSelection2(True)

    def fillet(self, items, radius: float, *,
               constrained: Literal["keep", "delete", "stop"] = "keep") -> "ISketchSegment":
        """Round a selected sketch corner (two intersecting segments or a vertex).

        radius is in metres. constrained controls existing corner relations.
        """
        mode = {"keep": 1, "delete": 2, "stop": 3}[constrained]
        return self._corner(items, lambda: self._sm.CreateFillet(radius, mode), "fillet")

    def chamfer(self, items, distance: float, *,
                distance2: float | None = None, angle: float | None = None) -> "ISketchSegment":
        """Chamfer a selected corner, with equal/two distances (m) or distance and angle (rad)."""
        if distance2 is not None and angle is not None:
            raise ValueError("specify distance2 or angle, not both")
        mode, other = ((0, angle) if angle is not None else
                       (1, distance2) if distance2 is not None else (2, distance))
        return self._corner(items, lambda: self._sm.CreateChamfer(mode, distance, other), "chamfer")

    def _corner(self, items, operation, what):
        doc = self.model.doc
        old = self._sm.AddToDB
        try:
            self._sm.AddToDB = False
            _marked(doc, items, 0, False)
            segment = _check(operation(), "sketch " + what)
            self.segments = list(self._sketch.GetSketchSegments() or [])
            return segment
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def trim(self, segment, at: tuple[float, float]) -> list:
        """Trim the picked part of a segment to its nearest intersections.

        at is a sketch-space point on the portion to remove (m); it must pick
        segment (a point off it, or on another segment there, is refused).
        Returns the current segments, since old segment proxies may have been
        replaced.
        """
        doc = self.model.doc
        old = self._sm.AddToDB
        try:
            self._sm.AddToDB = False
            before = sorted(x.GetLength() for x in self._sketch.GetSketchSegments() or [])
            self._pick(segment, at)
            # SketchTrim takes the pick in sketch coordinates (verified on the top and right
            # planes; on the front plane they equal model coordinates).
            ok = self._sm.SketchTrim(0, *self._local(at))
            self.segments = list(self._sketch.GetSketchSegments() or [])
            # The native return can be False even after changing the geometry.
            if not ok and before == sorted(x.GetLength() for x in self.segments):
                raise FeatureError("sketch trim failed")
            return self.segments
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def _local(self, point):
        p = tuple(map(float, point))
        return p if len(p) == 3 else p + (0.,)

    def _pick(self, segment, at):
        """Select the segment under the sketch point at, and require it to be segment."""
        doc = self.model.doc
        doc.ClearSelection2(True)
        if segment is None or not doc.Extension.SelectByID2("", "SKETCHSEGMENT", *self.to_model(at),
                                                           False, 0, None, 0):
            raise FeatureError("nothing to pick there: the point is not on a sketch segment")
        if doc.SelectionManager.GetSelectedObject6(1, -1) != segment:
            doc.ClearSelection2(True)
            raise FeatureError("the point picks another segment (or none): move it onto the segment")

    def trim_picks(self, picks, *, mode: Literal["corner","outside","inside","two_entities","entity_point","entities"]) -> list:
        """Trim by native sketch pick positions (local metres).
        corner takes two picks on the portions to retain; inside/outside
        take two boundary picks then one or more crossing-segment picks.
        two_entities trims the picked side of the first segment at the second.
        entity_point trims one segment at the supplied point; entities power
        trims one or more picked segments at their nearest intersections.
        """
        points = list(picks)
        native_mode = {"corner":1,"two_entities":2,"entity_point":3,"entities":4,"outside":5,"inside":6}[mode]
        if ((native_mode in (1,2) and len(points) != 2)
                or (native_mode == 3 and len(points) != 1)
                or (native_mode == 4 and not points)
                or (native_mode in (5,6) and len(points) < 3)):
            raise ValueError("invalid number of picks for trim mode")
        doc = self.model.doc
        old = self._sm.AddToDB
        try:
            self._sm.AddToDB = False
            doc.ClearSelection2(True)
            for point in points:
                if not doc.Extension.SelectByID2("","SKETCHSEGMENT",*self.to_model(point),True,2 if native_mode == 4 else 0,None,0):
                    raise FeatureError("sketch trim pick failed")
            xyz = self._local(points[0]) if native_mode == 3 else (0.,0.,0.)   # sketch coordinates
            if not self._sm.SketchTrim(native_mode,*xyz):
                raise FeatureError("sketch trim failed")
            self.segments = list(self._sketch.GetSketchSegments() or [])
            return self.segments
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def extend(self, segment, at: tuple[float, float]) -> list:
        """Extend a segment near the given sketch-space point (m) to the next intersection;
        at must pick segment, near the end to extend."""
        doc = self.model.doc
        old = self._sm.AddToDB
        try:
            self._sm.AddToDB = False
            self._pick(segment, at)
            if not self._sm.SketchExtend(*self._local(at)):
                raise FeatureError("sketch extend failed")
            self.segments = list(self._sketch.GetSketchSegments() or [])
            return self.segments
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def split(self, segment, at: tuple[float, float], *,
              second: tuple[float, float] | None = None) -> list:
        """Split an open segment at one point, or a closed segment at two points (sketch SI)."""
        doc = self.model.doc
        old = self._sm.AddToDB
        try:
            self._sm.AddToDB = False
            _marked(doc, segment, 0, False)
            point = self._local(at)   # sketch coordinates (verified on the right plane)
            result = (self._sm.SplitOpenSegment(*point) if second is None else
                      self._sm.SplitClosedSegment(*point, *self._local(second)))
            if not result:
                raise FeatureError("sketch split failed")
            self.segments = list(self._sketch.GetSketchSegments() or [])
            return list(result)
        finally:
            self._sm.AddToDB = old
            doc.ClearSelection2(True)

    def slot(self, start: tuple[float, float], end: tuple[float, float],
             width: float, *, dimension: bool = False,
             mode: Literal["straight","center","center_arc","three_point_arc"] = "straight",
             third: tuple[float,float] | None = None, clockwise: bool = False) -> "ISketchSlot":
        """Slot in sketch coordinates (m).
        straight: two cap centres; center: midpoint and one cap centre;
        center_arc: arc centre, first cap centre, third=second cap centre;
        three_point_arc: two cap centres, third=point on centreline arc.
        clockwise selects the centre-arc direction.
        """
        from swpy._host import _sw
        if width <= 0 or start == end:
            raise ValueError("slot requires positive width and distinct centres")
        kind = {"straight":0,"center":1,"center_arc":2,"three_point_arc":3}[mode]
        if (kind >= 2) != (third is not None):
            raise ValueError("arc slots require third point; straight slots exclude it")
        if clockwise and kind != 2:
            raise ValueError("clockwise applies only to center_arc")
        third = third if third is not None else (0.,0.)
        old = self._sm.AddToDB
        pref = _c.swUserPreferenceToggle_e.swInputDimValOnCreate
        old_input = _sw.GetUserPreferenceToggle(pref)
        try:
            _sw.SetUserPreferenceToggle(pref, False)
            self._sm.AddToDB = False
            result = _check(self._sm.CreateSketchSlot(
                kind, 0, width, *start, 0., *end, 0., *third, 0., -1 if clockwise else 1, dimension), "sketch slot")
            self.segments = list(self._sketch.GetSketchSegments() or [])
            return result
        finally:
            self._sm.AddToDB = old
            _sw.SetUserPreferenceToggle(pref, old_input)

    def fully_define(self, *, datum=None, relations: int = 1023,
                     dimensions: bool = True, items=None,
                     horizontal_datum=None, vertical_datum=None,
                     horizontal_scheme: Literal["chain","baseline","ordinate"]="baseline",
                     vertical_scheme: Literal["chain","baseline","ordinate"]="baseline",
                     horizontal_placement: Literal["above","below"]="below",
                     vertical_placement: Literal["right","left"]="left") -> bool:
        """Automatically constrain the whole sketch or selected items.

        datum defaults to the native origin point. Independent datum arguments
        override it for each direction. Dimension schemes and placements are
        native options. Returns whether the ENTIRE sketch is fully constrained,
        even when only a selected subset was requested.
        """
        from swpy._host import _sw
        doc = self.model.doc
        old = self._sm.AddToDB
        pref = _c.swUserPreferenceToggle_e.swInputDimValOnCreate
        old_input = _sw.GetUserPreferenceToggle(pref)
        try:
            _sw.SetUserPreferenceToggle(pref, False)
            self._sm.AddToDB = False
            doc.ClearSelection2(True)
            if items is not None:
                _marked(doc, items, 1, False)
            if dimensions:
                if datum is None and (horizontal_datum is None or vertical_datum is None):
                    origin = next((f for f in self.model.features()
                                   if f.GetTypeName2()=="OriginProfileFeature"), None)
                    if origin is None:
                        raise FeatureError("origin not found; provide datum explicitly")
                    datum = origin.GetSpecificFeature2().GetSketchPoints2()[0]
                h = datum if horizontal_datum is None else horizontal_datum
                v = datum if vertical_datum is None else vertical_datum
                if h == v:
                    _marked(doc, h, 14)
                else:
                    _marked(doc, h, 6)
                    _marked(doc, v, 8)
            schemes = {"chain":0,"baseline":1,"ordinate":2}
            self._sm.FullyDefineSketch(items is None, bool(relations), relations, dimensions,
                                       schemes[horizontal_scheme], None, schemes[vertical_scheme], None,
                                       {"above":0,"below":1}[horizontal_placement],
                                       {"right":0,"left":1}[vertical_placement])
            return self._sketch.GetConstrainedStatus() == 3
        finally:
            self._sm.AddToDB = old
            _sw.SetUserPreferenceToggle(pref, old_input)
            doc.ClearSelection2(True)

    def offset(self, items, distance, both=False, chain=False, construction=False, dimensions=False, *,
               cap_ends: Literal["arc", "line"] | None = None, base_construction: bool = False):
        """Native sketch offset; returns the new segments.

        The signed distance follows SOLIDWORKS' orientation (a closed profile: positive outward,
        negative inward; a negative distance too large for the profile raises FeatureError). chain
        offsets every segment connected to the selected ones. both offsets to both sides; cap_ends
        then closes the ends of an open chain with arcs or lines. construction=True makes the new
        segments construction geometry, base_construction=True the original ones.
        """
        if not distance:
            raise ValueError("offset distance must be nonzero (zero duplicates the segments)")
        if cap_ends not in (None, "arc", "line"):
            raise ValueError("cap_ends must be None, 'arc' or 'line'")
        if cap_ends is not None and not both:
            raise ValueError("cap_ends closes an offset to both sides (both=True)")
        caps = {None: 0, "arc": 1, "line": 2}[cap_ends]
        make = (2 if construction else 0) | (1 if base_construction else 0)
        return self._derived(items, lambda: self._sm.SketchOffset2(
            distance, both, chain, caps, make, dimensions), "offset")


class Sketch3D(Sketch):
    """A spatial sketch: all points are model-space triples in metres."""

    def __init__(self, model):
        super().__init__(model, None)

    def __enter__(self):
        doc = self.model.doc
        if doc.GetActiveSketch2() is not None:
            raise FeatureError("a sketch is already active")
        self._previous_sketch_flags = self._sm.AddToDB, self._sm.DisplayWhenAdded
        doc.ClearSelection2(True)
        self._sm.Insert3DSketch(True)
        self._sketch = doc.GetActiveSketch2()
        if self._sketch is None or not self._sketch.Is3D():
            raise FeatureError("could not start a 3D sketch")
        self._sm.AddToDB = True
        self._sm.DisplayWhenAdded = False
        return self

    def __exit__(self, *exc):
        self._sm.AddToDB = False
        self._sm.DisplayWhenAdded = True
        from swpy._interop import sldworks
        self.feature = sldworks.IFeature(self._sketch)
        try:
            self._sm.Insert3DSketch(True)
        finally:
            self._sm.AddToDB, self._sm.DisplayWhenAdded = self._previous_sketch_flags
            self.model.doc.ClearSelection2(True)
        return False

    def line(self, start, end):
        return self._add(self._sm.CreateLine(*start, *end), "3D line")

    def centerline(self, start, end):
        return self._add(self._sm.CreateCenterLine(*start, *end), "3D centerline")

    def point(self, p):
        return self._add(self._sm.CreatePoint(*p), "3D point")

    def spline(self, points, natural=True):
        from System import Array, Double
        return self._add(self._sm.CreateSpline2(
            Array[Double]([v for x, y, z in points for v in (x, y, z)]), natural), "3D spline")

    def to_sketch(self, point):
        return tuple(point)

    def to_model(self, point):
        return tuple(point)

    def _planar_only(self, *args, **kwargs):
        raise TypeError("this operation requires a 2D sketch")

    circle = arc = rect = corner_rect = ellipse = polygon = offset = project = _planar_only
    dimension = fillet = chamfer = trim = trim_picks = extend = split = slot = fully_define = _planar_only


# ---------------------------------------------------------------- features

def _sketch_feature(sketch):
    feature = sketch.feature if isinstance(sketch, Sketch) else sketch
    if feature is None:
        raise FeatureError("the sketch is still open - use the feature after the `with` block")
    return feature


def _extrusion_references(doc, sketch, direction, start, start_offset, bodies=None):
    if start is not None and start_offset:
        raise ValueError("start and start_offset are mutually exclusive")
    _marked(doc, _sketch_feature(sketch), 0, False)
    if direction is not None:
        _marked(doc, direction, 16)
    if start is not None:
        _marked(doc, start, 32)
    if bodies is not None:
        _marked(doc, bodies, 8)
    return (1 if start is not None else 3 if start_offset else 0,
            abs(start_offset), start_offset < 0)


def _extrusion_end(doc, until, depth, both, offset, translate, end):
    if end == "vertex":
        if until is None or depth is not None or both or offset or translate:
            raise ValueError("vertex end requires only until=vertex_or_point")
        _marked(doc, until, 1)
        return _c.swEndConditions_e.swEndCondUpToVertex
    if end == "body":
        if until is None or depth is not None or both or offset or translate:
            raise ValueError("body end requires only until=body")
        _marked(doc, until, 1)
        return _c.swEndConditions_e.swEndCondUpToBody
    if end != "surface":
        raise ValueError("end must be 'surface', 'vertex' or 'body'")
    return _surface_end(doc, until, depth, both, offset)


def _extrusion_ends(model, sketch, what, depth, both, draft, draft2, until, offset, translate, depth2, end,
                    until2, direction, start, start_offset, bodies, end2="surface", offset2=0., translate2=False):
    """Check and select the end conditions shared by extrude and thin_extrude (boss or cut). Returns
    (single direction, the 14 native arguments T1..TranslateSurface2, (T0, StartOffset, FlipStartOffset))."""
    if (draft2 is not None or depth2 is not None) and not both:
        raise ValueError("draft2/depth2 require both=True")
    if depth2 is not None and (depth is None or depth <= 0 or depth2 <= 0):
        raise ValueError("independent depths must be positive")
    if end not in ("surface", "vertex", "next", "body", "through_all"):
        raise ValueError("end must be 'surface', 'vertex', 'next', 'body' or 'through_all'")
    if until is None and end in ("vertex", "body"):
        raise ValueError(f"end={end!r} requires until")
    if end in ("next", "through_all") and (until is not None or depth is not None or offset or translate
                                           or depth2 is not None or until2 is not None):
        raise ValueError(f"end={end!r} takes no until, depth, offset or until2")
    if end in ("next", "body") and both:
        raise ValueError(f"end={end!r} is a single-direction end condition")
    if end2 not in ("surface", "vertex", "body", "next"):
        raise ValueError("end2 must be 'surface', 'vertex', 'body' or 'next'")
    second_end = until2 is not None or end2 == "next"
    if second_end and (not both or depth2 is not None or end not in ("surface",)):
        raise ValueError("until2 / end2 require both=True, a blind or up-to-surface first direction, and no depth2")
    if end2 in ("vertex", "body") and until2 is None:
        raise ValueError(f"end2={end2!r} requires until2")
    if end2 == "next" and until2 is not None:
        raise ValueError("end2='next' takes no until2")
    if (offset2 or translate2) and (until2 is None or end2 != "surface"):
        raise ValueError("offset2/translate2 require until2 with end2='surface'")
    if translate2 and not offset2:
        raise ValueError("translate2 requires a nonzero offset2")
    if translate and not offset:
        raise ValueError("translate requires a nonzero offset")
    if until is None and end == "surface" and (depth is None or offset or translate):
        raise ValueError(f"{what} requires depth or until; offset/translate require until")
    doc = model.doc
    starts = _extrusion_references(doc, sketch, direction, start, start_offset, bodies)
    e = _c.swEndConditions_e
    dual = both and (draft2 is not None or depth2 is not None or second_end or end == "through_all")
    second = draft if draft2 is None else draft2
    end_type = e.swEndCondMidPlane if both and not dual else e.swEndCondBlind
    if end in ("next", "through_all"):
        end_type = e.swEndCondUpToNext if end == "next" else e.swEndCondThroughAll
        depth = 0.
    elif until is not None:
        end_type = _extrusion_end(doc, until, depth, both and until2 is None, offset, translate, end)
        depth = abs(offset)
    type2 = e.swEndCondBlind if end_type != e.swEndCondThroughAll or not both else e.swEndCondThroughAll
    if until2 is not None:
        _marked(doc, until2, 2)   # mark 2 serves surfaces, vertices and bodies alike (verified)
    if second_end:
        type2 = {"vertex": e.swEndCondUpToVertex, "body": e.swEndCondUpToBody, "next": e.swEndCondUpToNext,
                 # UpToSurface ignores D2: an offset needs OffsetFromSurface (verified)
                 "surface": e.swEndCondOffsetFromSurface if offset2 else e.swEndCondUpToSurface}[end2]
    d1 = depth if depth2 is not None or second_end or not dual else depth / 2
    d2 = (depth2 if depth2 is not None else abs(offset2) if second_end
          else depth / 2 if dual else 0.)
    return not dual, (end_type, type2, d1, d2, draft != 0, dual and second != 0, draft < 0, dual and second < 0,
                      abs(draft), abs(second) if dual else 0, offset < 0, offset2 < 0, translate, translate2), starts


def extrude(model, sketch, depth=None, reverse=False, both=False, merge=True, draft=0.0, draft2=None,
            *, until=None, offset=0.0, translate=False, depth2=None,
            end: Literal["surface", "vertex", "next", "body", "through_all"] = "surface", direction=None,
            start=None, start_offset: float = 0., bodies=None, until2=None,
            end2: Literal["surface", "vertex", "body", "next"] = "surface", offset2: float = 0.,
            translate2: bool = False):
    """Boss-extrude; signed draft in radians (positive narrows, negative widens).

    both=True uses total depth, split equally. draft2 optionally overrides the opposite side.
    until selects a termination face/plane instead of depth; positive offset stops short,
    negative offset extends past the surface. translate=True translates instead of offsetting it.
    end="vertex" (until=a vertex or point), "body" (until=a body: up to body), "next" (up to the next
    face the whole profile meets, no until), "through_all" (through all geometry; both=True both ways).
    until2 ends the second direction (both=True) at a face or plane, offset2 / translate2 as offset /
    translate; end2="vertex" / "body" take until2 = a vertex / body, end2="next" none. The first
    direction then takes depth (blind, full length) or until.
    """
    if bodies is not None and not merge:
        raise ValueError("bodies (feature scope) only applies when merging; merge=False ignores it")
    single, ends, starts = _extrusion_ends(
        model, sketch, "extrude", depth, both, draft, draft2, until, offset, translate, depth2, end, until2,
        direction, start, start_offset, bodies, end2, offset2, translate2)
    before = _body_count(model) if merge else None
    feature = model.doc.FeatureManager.FeatureExtrusion3(
        single, False, reverse, *ends, merge, True, bodies is None, *starts)
    return _merged(model, _check(feature, "extrude", "is the sketch a closed profile?"), "extrude", before)


def _surface_end(doc, until, depth, both, offset):
    if depth is not None or both:
        raise ValueError("until is a single-direction end condition, exclusive with depth and both")
    if _select(doc, [until], append=True, mark=1) != 1:
        raise FeatureError("could not select termination surface")
    e = _c.swEndConditions_e
    return e.swEndCondOffsetFromSurface if offset else e.swEndCondUpToSurface


def cut(model, sketch, depth=None, reverse=None, both=False, draft=0.0, draft2=None,
        *, until=None, offset=0.0, translate=False, flip=False, depth2=None,
        end: Literal["surface", "vertex", "through_next", "body"] = "surface", direction=None,
        start=None, start_offset: float = 0., bodies=None, until2=None,
        end2: Literal["vertex", "through_next"] | None = None):
    """Cut-extrude, through all or by total depth; signed draft controls the removed profile.

    Positive draft narrows, negative widens (radians). draft2 overrides the opposite side.
    until/offset/translate work as in extrude (end="vertex", "body" with until; "through_next"
    without); flip removes material outside the profile.
    reverse=None tries the sketch normal, then the opposite direction when the first one fails (a
    sketch on a plane beside the part, or an until target on the other side); True/False force one.
    With both=True and depth (the first direction, blind), end2="vertex" (until2 = a vertex) or
    "through_next" ends the second direction. "through_next" is also SOLIDWORKS' "up to next" for
    cuts (the same result). Second-direction surface ends are not possible: SOLIDWORKS refuses
    them for cuts ("The end face cannot terminate the extrusion").
    """
    if end2 not in (None, "vertex", "through_next"):
        raise ValueError("end2 must be 'vertex' or 'through_next' (cuts cannot end the second direction at a surface)")
    if end2 is not None and (not both or depth is None or depth2 is not None or until is not None or draft2 is not None):
        raise ValueError("end2 requires both=True and depth (blind first direction), no depth2, until or draft2")
    if (end2 == "vertex") != (until2 is not None):
        raise ValueError("until2 (a vertex) goes with end2='vertex'")
    if (draft2 is not None or depth2 is not None) and not both:
        raise ValueError("draft2/depth2 require both=True")
    if depth2 is not None and (depth is None or depth <= 0 or depth2 <= 0):
        raise ValueError("independent depths must be positive")
    if end == "through_next" and (until is not None or depth is not None or both or offset or translate):
        raise ValueError("through_next requires single direction without depth or until")
    if until is None and end not in ("surface", "through_next"):
        raise ValueError("end requires until")
    if translate and not offset:
        raise ValueError("translate requires a nonzero offset")
    doc = model.doc
    e = _c.swEndConditions_e
    dual = both and (depth is None or draft2 is not None or depth2 is not None or end2 is not None)
    second = draft if draft2 is None else draft2
    if depth is None:
        end_type = e.swEndCondThroughNext if end == "through_next" else e.swEndCondThroughAll
    else:
        end_type = e.swEndCondMidPlane if both and not dual else e.swEndCondBlind
    d1 = (depth or 0.0) / 2 if dual and depth2 is None and end2 is None else depth or 0.0
    d2 = depth2 if depth2 is not None else 0. if end2 is not None else d1 if dual else 0.
    type2 = (e.swEndCondUpToVertex if end2 == "vertex" else e.swEndCondThroughNext if end2 else None)
    if until is None and (offset or translate):
        raise ValueError("offset/translate require until")
    directions = [bool(reverse)] if reverse is not None or both else [False, True]
    for rev in directions:
        t0, start_value, start_flip = _extrusion_references(doc, sketch, direction, start, start_offset, bodies)
        if until is not None:
            end_type = _extrusion_end(doc, until, depth, both, offset, translate, end)
            d1 = abs(offset)
        if until2 is not None:
            _marked(doc, until2, 2)
        feature = doc.FeatureManager.FeatureCut4(
            not dual, flip, rev, end_type, type2 if type2 is not None else end_type if dual else 0,
            d1, d2, draft != 0, dual and second != 0,
            draft < 0, dual and second < 0, abs(draft), abs(second) if dual else 0,
            offset < 0, False, translate, False, False, True, bodies is None, True, True, False, t0, start_value, start_flip, False)
        if feature is not None:
            break
    if feature is None:
        doc.ClearSelection2(True)
    return _check(feature, "cut", "is the sketch closed and does it overlap the part?",
                  "" if len(directions) > 1 else "try the other direction (reverse)")


def _thin_wall(thickness, thickness2, wall):
    mode = {"one_side":0,"opposite":1,"center":2,"two_side":3}[wall]
    if thickness is None:
        if thickness2 is not None or wall != "center":
            raise ValueError("wall options require thickness")
        return False, 0, 0., 0.
    if thickness <= 0 or (wall == "two_side") != (thickness2 is not None) or (thickness2 is not None and thickness2 <= 0):
        raise ValueError("positive thickness required; two_side requires positive thickness2")
    return True, mode, thickness, thickness2 or 0.


def revolve(model, sketch, angle=None, cut=False, merge=True, reverse=False, both=False, angle2=None, *,
            axis=None, thickness=None, thickness2=None, wall="center", until=None,
            end: Literal["surface", "vertex"] = "surface", offset: float = 0., until2=None,
            end2: Literal["surface", "vertex"] = "surface", offset2: float = 0., bodies=None):
    """Revolve a sketch around its centerline (radians, default full turn).
    both=True uses a symmetric total angle, unless angle2 specifies an independent second side.
    until ends the first direction at a face/plane (end="surface"; offset in m, positive stops short)
    or at a model vertex (end="vertex") instead of an angle; with both=True and no angle2/until2 both
    directions end there. until2 ends the second direction (both=True) at a face or plane, offset2
    as offset, or at a model vertex (end2="vertex"). Sketch points are not vertices here (SOLIDWORKS
    creates no feature). bodies limits the feature to these bodies (feature scope).
    Revolve has no up-to-body end (SOLIDWORKS ignores it and revolves the blind angle).
    """
    if end2 not in ("surface", "vertex"):
        raise ValueError("end2 must be 'surface' or 'vertex'")
    if until2 is None and (end2 != "surface" or offset2):
        raise ValueError(f"end2={end2!r} and offset2 require until2")
    if offset2 and end2 != "surface":
        raise ValueError("offset2 applies to an up-to-surface end")
    for target in (until, until2):
        if target is not None and "ISketchPoint" in getattr(target, "interfaces", ()):
            raise ValueError("revolve cannot end at a sketch point (SOLIDWORKS creates no feature); use a model vertex")
    if bodies is not None and not merge:
        raise ValueError("bodies (feature scope) only applies when merging; merge=False ignores it")
    import math
    thin, thin_type, t1, t2 = _thin_wall(thickness, thickness2, wall)
    if end not in ("surface", "vertex"):
        raise ValueError("revolve ends at an angle, a surface or a vertex (end='surface' or 'vertex')")
    if until is None and (end != "surface" or offset):
        raise ValueError(f"end={end!r} and offset require until")
    if until is not None and angle is not None:
        raise ValueError("angle and until are exclusive for the first direction")
    if offset and end != "surface":
        raise ValueError("offset applies to an up-to-surface end")
    if until2 is not None and (not both or angle2 is not None):
        raise ValueError("until2 requires both=True and excludes angle2")
    if angle2 is not None and not both:
        raise ValueError("angle2 requires both=True")
    same = both and until is not None and angle2 is None and until2 is None
    if same and offset:
        raise ValueError("offset is for a single up-to-surface end, not both directions to one target")
    doc = model.doc
    if cut and not merge:
        raise ValueError("merge=False is only meaningful for a boss")
    _marked(doc, _sketch_feature(sketch), 0, False)
    if axis is not None:
        _marked(doc, axis, 4)
    e = _c.swEndConditions_e
    dual = both and (angle2 is not None or until2 is not None or until is not None)
    end1 = e.swEndCondMidPlane if both and not dual else e.swEndCondBlind
    if until is not None:                 # revolve ends take marks 32 / 64 (verified; 1/2 and 16 fail)
        _marked(doc, until, 32)
        end1 = (e.swEndCondUpToVertex if end == "vertex" else
                e.swEndCondOffsetFromSurface if offset else e.swEndCondUpToSurface)
    type2 = end1 if same else e.swEndCondBlind
    if until2 is not None:
        _marked(doc, until2, 64)
        type2 = (e.swEndCondUpToVertex if end2 == "vertex" else   # UpToSurface ignores D2 (verified)
                 e.swEndCondOffsetFromSurface if offset2 else e.swEndCondUpToSurface)
    if bodies is not None:
        _marked(doc, bodies, 1)       # revolve scope takes mark 1 (verified; extrude's 8 is ignored)
    before = _body_count(model) if merge and not cut else None
    feature = doc.FeatureManager.FeatureRevolve2(
        not dual, True, thin, cut, reverse, same, end1, type2,
        angle if angle is not None else 2 * math.pi, angle2 if angle2 is not None else 0,
        offset < 0, offset2 < 0, abs(offset), abs(offset2), thin_type, t1, t2, merge, True, bodies is None)
    return _merged(model, _check(feature, "revolve", "the sketch needs exactly one centerline and a closed profile on one side"),
                   "revolve", before)


def surface_extrude(model, sketch, depth=None, *, reverse=False, both=False,
                    depth2=None, direction=None, start=None, start_offset=0., draft=0.0, draft2=None,
                    until=None, offset=0.0, translate=False,
                    end: Literal["surface", "vertex", "next", "through_all"] = "surface", until2=None,
                    cap_ends: bool = False, delete_face: bool = False, knit: bool | None = None):
    """Extrude open or closed sketch curves, or a model face's outline, as a sheet, without thickness.

    End conditions, draft, direction and start work as in extrude (start_offset is signed: negative
    starts behind the sketch plane); there is no up to body (SOLIDWORKS creates no feature).
    cap_ends closes the far end of a closed profile; extruding both ways with independent sides
    (depth2, until2) caps both ends, which closes the sheet into a solid body.
    With a face, delete_face removes it from its body (a solid becomes an open sheet) and knit
    (default: delete_face) joins the extruded walls to that sheet. Knitting while keeping the face
    is refused: SOLIDWORKS then deletes the whole solid.
    """
    is_face = "IFace2" in getattr(sketch, "interfaces", ())
    if (delete_face or knit) and not is_face:
        raise ValueError("delete_face and knit apply to face input")
    if knit is None:
        knit = delete_face
    if knit and not delete_face:
        raise ValueError("knit requires delete_face=True (SOLIDWORKS deletes the solid otherwise)")
    if end == "body":
        raise ValueError("surface extrude has no up to body (SOLIDWORKS creates no feature)")
    single, ends, (t0, _, _) = _extrusion_ends(
        model, sketch, "surface extrude", depth, both, draft, draft2, until, offset, translate, depth2, end,
        until2, direction, start, start_offset, None)
    doc = model.doc
    before = doc.FeatureByPositionReverse(0)
    doc.FeatureManager.FeatureExtruRefSurface3(
        single, reverse, t0, start_offset, *ends, cap_ends, cap_ends and not single, delete_face,
        knit or not is_face)
    feature = doc.FeatureByPositionReverse(0)
    if feature is None or feature == before or feature.GetTypeName2() != "ExtruRefSurface":
        doc.ClearSelection2(True)
        raise FeatureError("surface extrude failed", what="surface extrude")
    return _check(feature, "surface extrude")


def surface_revolve(model, sketch, angle=None, *, reverse=False, both=False, angle2=None, axis=None):
    """Revolve open or closed sketch curves as a sheet."""
    import math
    if angle2 is not None and not both:
        raise ValueError("angle2 requires both=True")
    dual = both and angle2 is not None
    doc = model.doc
    _marked(doc, sketch, 0, False)
    if axis is not None:
        _marked(doc, axis, 4)
    return _check(doc.FeatureManager.FeatureRevolve2(
        not dual, False, False, False, reverse, False, 6 if both and not dual else 0, 0,
        2*math.pi if angle is None else angle, angle2 if dual else 0., False, False,
        0., 0., 0, 0., 0., False, True, True), "surface revolve")


def thicken(model, surfaces, thickness, *, direction=0, merge=True, cut=False, bodies=None,
            fill_volume: bool = False):
    """Thicken selected sheet bodies/faces; direction is native 0/1/2.
    fill_volume turns a closed (knitted) sheet into the solid it encloses (thickness is then unused),
    or with cut=True removes that volume.
    surfaces is one sheet: a sheet body, its feature, or faces of one sheet. Several sheets are
    refused: SOLIDWORKS thickens only one of them (its FaceIndex picks which) and removes the rest."""
    if cut and not merge:
        raise ValueError("merge=False is only meaningful for a boss")
    if bodies is not None and not cut and not merge:
        raise ValueError("bodies (feature scope) only applies when merging; merge=False ignores it")
    items = _as_list(surfaces)
    if len(items) > 1 and (any("IFace2" not in getattr(f, "interfaces", ()) for f in items)
                           or any(f.GetBody() != items[0].GetBody() for f in items[1:])):
        raise ValueError("thicken takes one sheet (a body, its feature or faces of one sheet); "
                         "SOLIDWORKS thickens only one of several and removes the others - thicken each separately")
    doc = model.doc
    _marked(doc, items, 1, False)
    if bodies is not None:
        _marked(doc, bodies, 8)
    if cut:
        return _check(doc.FeatureManager.FeatureCutThicken(
            thickness, direction, 0, fill_volume, True, bodies is None), "thicken cut")
    return _check(doc.FeatureManager.FeatureBossThicken(
        thickness, direction, 0, fill_volume, merge, True, bodies is None), "thicken")


def _last_feature(doc, before, what):
    feature = doc.FeatureByPositionReverse(0)
    if feature is None or feature == before:
        raise FeatureError(what + " failed")
    return _check(feature, what)


def surface_sweep(model, profile, path, *, guides=None, twist=0.0, keep_normal=False, circular_diameter=None,
                  orientation="path", direction=None):
    """Sweep curves along a path to create a sheet; orientation as for sweep()."""
    if circular_diameter is not None and (orientation != "path" or direction is not None):
        raise ValueError("circular profile sweep takes no orientation options")
    if circular_diameter is None:
        mode, align = _sweep_orientation(orientation, direction, twist, keep_normal, guides)
    doc = model.doc
    if circular_diameter is not None:
        _circular_sweep_selection(doc,profile,path,circular_diameter,guides,twist,keep_normal)
        return _check(doc.FeatureManager.InsertSweepSurface3(
            False,0,False,False,0,0,0,True,True,0.,True,True,circular_diameter,0),"circular surface sweep")
    _marked(doc, profile, 1, False)
    _marked(doc, path, 4)
    if guides is not None:
        _marked(doc, guides, 2)
    feature = _check(doc.FeatureManager.InsertSweepSurface2(
        False, mode, False, False, 0, 0, align, True, True, twist, True), "surface sweep")
    if direction is not None:
        _sweep_direction(model, feature, direction)
    return feature


def surface_loft(model, profiles, *, guides=None, closed=False, start_normal=False, end_normal=False,
                 start_tangency=None, end_tangency=None):
    """Loft ordered curves (sketches or model edges) to create a sheet.

    start_tangency/end_tangency: None, "normal" or "faces" (tangent to the faces next to an
    edge profile). A surface loft has no feature data (GetDefinition is None, B54), so the
    curvature end, tangent weights and guide influence of loft() cannot be set on it."""
    ends = _loft_ends(start_normal, end_normal, start_tangency, end_tangency, None, None)
    if "curvature" in ends:
        raise ValueError("a surface loft cannot be made curvature continuous (no feature data to set it)")
    doc = model.doc
    profiles = _as_list(profiles)
    if len(profiles) < 2:
        raise ValueError("surface loft requires at least two profiles")
    _marked(doc, profiles, 1, False)
    if guides is not None:
        _marked(doc, guides, 2)
    before = doc.FeatureByPositionReverse(0)
    doc.InsertLoftRefSurface2(closed, False, False, 1., *(_LOFT_TANGENCY[k] for k in ends))
    return _last_feature(doc, before, "surface loft")


def _boundary_curves(curves, which):
    """Classify boundary-surface curves: ("whole", sketch feature), ("edge", edge), ("chain", [segments])."""
    if curves is None:
        return []
    if isinstance(curves, (Sketch, str)) or hasattr(curves, "interfaces"):
        curves = [curves]
    out = []
    for c in curves:
        kinds = getattr(c, "interfaces", ())
        if isinstance(c, Sketch):
            out.append(("whole", c))
        elif isinstance(c, (list, tuple)):
            if not c or not all("ISketchSegment" in getattr(x, "interfaces", ()) for x in c):
                raise ValueError(f"{which}: a list inside the curves must hold the sketch segments of one curve")
            out.append(("chain", list(c)))
        elif "ISketchSegment" in kinds:
            out.append(("chain", [c]))
        elif "IEdge" in kinds:
            out.append(("edge", c))
        elif "IFeature" in kinds:
            out.append(("whole", c))
        else:
            raise ValueError(f"{which}: give sketches, model edges or a list of sketch segments, not {c!r}")
    return out


def curve_sketch(model, items):
    """A new 3D sketch holding the given sketch segments or model edges, converted (SketchUseEdge3) so
    they stay linked to their source: one curve as a whole sketch, e.g. for `boundary_surface`, which
    can group only one chain of segments (SOLIDWORKS crashes on a second segment group, R5b). This adds
    a sketch feature to the tree. Returns the sketch (its `.feature`, `.segments`)."""
    items = list(items) if isinstance(items, (list, tuple)) else [items]
    if not items or not all({"ISketchSegment", "IEdge"} & set(getattr(x, "interfaces", ())) for x in items):
        raise ValueError("curve_sketch takes sketch segments or model edges")
    with Sketch3D(model) as s:                 # Sketch3D.project is refused (2D projection); converting
        s._derived(items, lambda: s._sm.SketchUseEdge3(False, False), "curve sketch")   # copies in place
    if len(s.segments) != len(items):
        raise FeatureError(f"curve sketch converted {len(s.segments)} of {len(items)} curves")
    return s


def boundary_surface(model, direction1, direction2=None, *, trim=False):
    """Boundary surface (InsertNetBlend2) through curves in one or two directions.

    A curve is a whole sketch (an open contour), a model edge, or a list of sketch segments forming
    one curve. At most one curve may be given as segments: they are grouped as one selection object
    (SELOBJGROUP), and SOLIDWORKS 2026 crashes when a second group is made in the same selection;
    bare segments given without a group make InsertNetBlend2 recurse in the selection manager until
    SOLIDWORKS dies (R5). Model edges cannot be chained into one curve: SELOBJGROUP refuses edges.
    For more chains, or a chain of edges, make each one a linked sketch first with `curve_sketch`
    (the group crash is a re-entrant selection-owner lookup, R5b; the converted sketches avoid it).
    Any number of curves per direction. trim cuts direction-1 curves that run past the direction-2
    curves (TrimCurves), so the surface ends at the outer direction-2 curves.

    No tangency or closed option: SetNetBlendCurveData's tangency type and length are not applied
    (the definition reads back 0 and the surface is unchanged), SetNetBlendDirectionData's
    BlendClosed leaves the surface open, and ModifyDefinition on a boundary surface fails and leaves
    it without faces even when nothing is changed. A macro recorded in the UI while making a surface with
    "Tangency To Face" (adjacent faces selected at curve mark + 256) builds the untangent surface
    when run, so tangency is out of the API's reach (debug/r5_boundary). The tangency values do reach
    the native command (sldrefgeomu extractCurveParams sees type 3, length 1), but only the UI path
    builds the face contact references (iUpdateContactFromSelectedTangentFaces, moSingleFaceRef_w);
    the API path stores scalars only (debug/sw_crashes/work/C02_TANGENCY_ROOT_CAUSE.md). And the
    direction setter stores its direction index as BlendClosed, ignoring the flag: direction 1 always
    reads closed = 0, direction 2 closed = 1 (no effect seen on open direction-2 curves in the tests).
    InsertNetBlend2 returns None even when it succeeds, so the new feature is taken from the end of
    the tree.
    """
    d1 = _boundary_curves(direction1, "direction1")
    d2 = _boundary_curves(direction2, "direction2")
    if not d1:
        raise ValueError("direction1 needs at least one curve")
    if not d2 and len(d1) < 2:
        raise ValueError("a boundary surface in one direction needs at least two curves")
    if trim and not d2:
        raise ValueError("trim needs direction-2 curves to trim the direction-1 curves at")
    if sum(kind == "chain" for kind, _ in d1 + d2) > 1:
        raise ValueError("at most one curve may be given as sketch segments: SOLIDWORKS crashes when a second "
                         "segment group is made (R5b); give the other curves as whole sketches or edges, "
                         "e.g. linked ones made with curve_sketch(segments)")
    doc = model.doc
    sm = doc.SelectionManager
    entries = [(d, i, kind, x) for d, curves in ((1, d1), (2, d2)) for i, (kind, x) in enumerate(curves)]
    doc.ClearSelection2(True)
    try:
        # the segment group first; mark = curve number * 8192 + direction (InsertNetBlend2 remarks)
        for d, i, kind, x in sorted(entries, key=lambda e: e[2] != "chain"):
            mark = (i + 1) * 8192 + d
            _marked(doc, x, mark)
            if kind == "chain":
                doc.Extension.SelectByID2("Unknown", "SELOBJGROUP", 0, 0, 0, True, mark, None, 0)
                left = [sm.GetSelectedObjectType3(j, -1) for j in range(1, sm.GetSelectedObjectCount2(-1) + 1)
                        if sm.GetSelectedObjectMark(j) == mark]
                if left != [155]:   # the group as GetSelectedObjectType3 reports it (not swSelOBJGROUP 207)
                    # never hand ungrouped segments to InsertNetBlend2: that is the R5 crash
                    raise FeatureError("boundary surface: the sketch segments could not be grouped into one curve")
        fm = doc.FeatureManager
        for d, curves in ((0, d1), (1, d2)):
            for i in range(len(curves)):
                fm.SetNetBlendCurveData(d, i, 0, 0., 1., True)
            if curves:
                fm.SetNetBlendDirectionData(d, 32, int(bool(trim) and d == 0), False, False)
        before = doc.FeatureByPositionReverse(0)
        fm.InsertNetBlend2(2, len(d1), len(d2), False, 1e-4, False, True, True, True, False, -1., -1., False, -1,
                           False, False, -1., False, -1., True, False)
        feature = _last_feature(doc, before, "boundary surface")
        if feature.GetTypeName2() != "NetBlend":
            raise FeatureError("boundary surface failed")
        return feature
    finally:
        doc.ClearSelection2(True)


def surface_offset(model, surfaces, distance, *, reverse=False):
    """Create a normal-offset sheet from selected faces or surface features."""
    doc = model.doc
    _marked(doc, surfaces, 0, False)
    before = doc.FeatureByPositionReverse(0)
    doc.InsertOffsetSurface(distance, reverse)
    return _last_feature(doc, before, "surface offset")


def surface_extend(model, edges, distance=None, *, linear=False, until=None, until_surface=None):
    """Extend a sheet by distance (m), to a point, or to a face/plane."""
    import math
    if sum(x is not None for x in (distance,until,until_surface)) != 1:
        raise ValueError("provide exactly one of distance, until, until_surface")
    if distance is not None and (not math.isfinite(distance) or distance<=0):
        raise ValueError("extension distance must be positive and finite")
    doc = model.doc
    _marked(doc, edges, 0, False)
    try:
        target = until if until_surface is None else until_surface
        if target is not None:
            _marked(doc, target, 1)
        before = doc.FeatureByPositionReverse(0)
        doc.InsertExtendSurface(linear, 2 if until_surface is not None else 1 if until is not None else 0, distance or 0.)
        return _last_feature(doc, before, "surface extend")
    finally:
        doc.ClearSelection2(True)


def planar_surface(model, boundaries):
    """Create a planar sheet from closed coplanar sketch contours/edges."""
    doc = model.doc
    _marked(doc, boundaries, 0, False)
    before = doc.FeatureByPositionReverse(0)
    if not doc.InsertPlanarRefSurface():
        raise FeatureError("planar surface failed")
    return _last_feature(doc, before, "planar surface")


def fill_surface(model, boundaries, *, resolution: int = 2, continuity=None,
                 faces=None, constraints=None, optimize=False, merge=False,
                 solid=False):
    """Create a native filled surface from a closed loop of edges or sketch curves.

    Default uses sketch/edge selection. Explicit options take boundary edges:
    continuity "contact" or "tangent", one value or one per edge in order
    ("curvature" is refused: native G2 is unreliable and may not even satisfy G1). faces are the
    supporting faces (by default the edges' own). constraints are sketches the
    surface must pass through. merge knits the fill into the adjacent surface;
    with solid=True a closed result becomes a solid. Tangency needs a smooth
    boundary: across sharp corners SOLIDWORKS falls back to a plane.
    """
    explicit = (continuity is not None or faces is not None or constraints is not None
                or optimize or merge or solid)
    if explicit:
        edges = _as_list(boundaries)
        if not edges or any("IEdge" not in getattr(e, "interfaces", ()) for e in edges):
            raise ValueError("explicit fill options require boundary edges")
        kinds = {"contact": 0, "tangent": 1}
        values = [continuity or "contact"] * len(edges) if continuity is None or isinstance(continuity, str)             else list(continuity)
        if len(values) != len(edges):
            raise ValueError("one continuity value per boundary edge required")
        if "curvature" in values:   # native solver can downgrade to G1 or return a non-tangent plane
            raise ValueError("Native Fill Surface curvature continuity is unreliable; SOLIDWORKS may downgrade to G1 or return a non-tangent surface")
        if any(v not in kinds for v in values):
            raise ValueError("continuity must be 'contact' or 'tangent'")
        curves = []
        for c in _as_list(constraints):
            if isinstance(c, Sketch):
                c = c.feature
            if c is None or "ISketchSegment" in getattr(c, "interfaces", ()):
                raise ValueError("constraints are sketches (sketch segments are ignored natively)")
            curves.append(c)
        from swpy.com import dispatch_array
        from System import Array, Int32
        doc = model.doc
        doc.ClearSelection2(True)
        options = int(optimize) | (2 if solid else 0) | (4 if merge else 0)
        return _check(doc.FeatureManager.InsertFillSurface2(
            resolution, options, dispatch_array(edges), Array[Int32]([kinds[v] for v in values]),
            dispatch_array(_as_list(faces)) if faces is not None else None,
            dispatch_array(curves) if curves else None), "fill surface")
    doc = model.doc
    _marked(doc, boundaries, 1, False)
    return _check(doc.FeatureManager.InsertFillSurface(resolution), "fill surface")


def surface_cut(model, surface, *, reverse=False, keep_piece=-1, bodies=None):
    """Cut solid material using a selected surface or plane; reverse keeps the other side.
    Every piece on the kept side stays: SOLIDWORKS ignores KeepPieceIndex, so keep_piece accepts only
    -1 (remove unwanted pieces afterwards with delete_bodies)."""
    if keep_piece != -1:
        raise ValueError("SOLIDWORKS ignores keep_piece (every piece is kept); use delete_bodies afterwards")
    doc = model.doc
    _marked(doc, surface, 0, False)
    from swpy.com import dispatch_array
    targets = None if bodies is None else _as_list(bodies)
    if targets is not None and not targets:
        raise ValueError("bodies must not be empty")
    feature, error = doc.FeatureManager.InsertCutSurface(
        reverse, keep_piece, True, targets is None,
        None if targets is None else dispatch_array(targets), 0)
    if error:
        raise FeatureError(f"surface cut failed: {error}")
    return _check(feature, "surface cut")


def surface_trim(model, tool, keep_points: list[tuple[float, float, float]], *,
                 mutual: bool = False, sew: bool = False,
                 view: str | None = "*Isometric", remove: bool = False):
    """Create a parametric surface trim using interior model-space points (m).

    Supply one point strictly inside each region to retain (remove=True: to
    remove). The tool is a trimming sketch or surface; mutual=True accepts a
    sequence of surfaces. sew=True requests knitting. The 3D points pick the
    right sheet also behind another one, but the selection view must not see
    the sheet edge-on, and a point off every region fails (FeatureError, the
    model unchanged). By default switch to isometric and zoom to fit;
    view=None preserves the caller's current view, or use another named view.
    """
    points = [tuple(map(float, point)) for point in keep_points]
    if not points or any(len(point) != 3 for point in points):
        raise ValueError("keep_points must contain one or more 3D interior points")
    doc = model.doc
    fm = doc.FeatureManager
    if view is not None:
        doc.ShowNamedView2(view, 7 if view == "*Isometric" else -1)
        doc.ViewZoomtofit2()
    _marked(doc, tool, 0, False)
    if not fm.PreTrimSurface(mutual, True, False, remove):
        raise FeatureError("surface trim preview failed")
    # Preview picks are consumed by the trim command, even when SelectByID2
    # reports False and the ordinary selection list remains empty (SW 2026 SP4.1).
    # Never fall back to Body.Select/Select2 on a preview region: mixing these
    # selection paths has been observed to dereference NULL in slduiu.dll.
    for point in points:
        doc.Extension.SelectByID2("", "SURFACEBODY", *point, True, 0, None, 0)
    feature = _check(fm.PostTrimSurface(sew), "surface trim")
    error, warning = feature.GetErrorCode2(False)
    if error and not warning:
        raise FeatureError(f"surface trim failed: feature error {error}")
    return feature


def surface_untrim(model, entities, *,
                   face_edges: Literal["all", "internal", "external"] = "internal",
                   edge_mode: Literal["connect", "extend"] = "extend",
                   distance: float = 0.0, merge: bool = True,
                   trim_opposite: bool = False):
    """Restore natural surface boundaries or fill holes using faces or edges.

    face_edges applies to face selections, edge_mode to edge selections.
    distance is the native untrim extension setting (0 uses natural bounds).
    trim_opposite requires a separate result (merge=False).
    Internal-hole restoration is tested; other untrim variants are unverified.
    """
    if trim_opposite and merge:
        raise ValueError("trim_opposite requires merge=False")
    face_type = {"all": 0, "internal": 1, "external": 2}[face_edges]
    edge_type = {"connect": 1, "extend": 2}[edge_mode]
    doc = model.doc
    _marked(doc, entities, 0, False)
    return _check(doc.FeatureManager.InsertUntrimSurface2(
        face_type, edge_type, distance, merge, trim_opposite), "surface untrim")


def ruled_surface(model, edges, length: float, *,
                  mode: Literal["tangent", "normal", "tapered", "perpendicular", "sweep"] = "normal",
                  direction: tuple[float, float, float] | None = None,
                  reverse: bool = False, alternate_face: bool = False,
                  sew: bool = False, reference=None, angle: float | None = None):
    """Create a ruled sheet from edges, length in metres.

    tangent extends along the supporting face; normal extends normal to it;
    sweep uses an explicit model-space direction vector. tapered and
    perpendicular take a reference (plane, edge or axis) giving the vector:
    tapered rulings make angle (0..pi rad) with it, perpendicular rulings are
    at right angles to it. reverse flips normal, perpendicular or sweep.
    alternate_face selects the other adjacent face.
    """
    import math
    kind = {"tangent": 0, "normal": 1, "tapered": 2, "perpendicular": 3, "sweep": 4}[mode]
    if not math.isfinite(length) or length <= 0:
        raise ValueError("length must be positive")
    if mode in ("tapered", "perpendicular"):
        if reference is None:   # a coordinate vector fails natively (error 1, no faces)
            raise ValueError(f"{mode} needs a reference plane, edge or axis")
    elif reference is not None:
        raise ValueError("reference is for tapered or perpendicular")
    if mode == "tapered":
        if angle is None or not 0 <= angle <= math.pi:   # negative angles are not applied
            raise ValueError("tapered needs an angle within 0..pi")
        if reverse:   # FlipDir / FlipPullDir leave the side unchanged (verified)
            raise ValueError("tapered cannot be reversed; the angle runs 0..pi from the reference vector")
    elif angle is not None:
        raise ValueError("angle is for tapered")
    if mode == "sweep":
        if direction is None or len(direction) != 3 or not any(direction):
            raise ValueError("sweep requires a nonzero 3D direction")
        vector = tuple(-v if reverse else v for v in direction)
    else:
        if direction is not None or (reverse and mode == "tangent"):
            raise ValueError("direction is for sweep; reverse is for normal, perpendicular or sweep")
        vector = (0., 0., 0.)
    doc = model.doc
    _marked(doc, edges, 6 if alternate_face else 4, False)
    if reference is not None:
        _marked(doc, reference, 1, True)
    # Native FlipDir controls normal extrusion in SW 2026 SP4.1;
    # FlipPullDir alone leaves its direction unchanged.
    feature = _check(doc.FeatureManager.InsertRuledSurfaceFromEdge2(
        kind, length, False, reverse if mode in ("normal", "perpendicular") else False, sew,
        0., mode == "sweep", *vector, False), "ruled surface")
    error, warning = feature.GetErrorCode2(False)
    if error and not warning:
        raise FeatureError(f"ruled surface failed: feature error {error}")
    if mode == "tapered":   # the creation argument is ignored (always 3 degrees)
        modify_feature(model, feature, lambda d: setattr(d, "Angle", angle))
        if abs(feature.GetDefinition().Angle - angle) > 1e-9:
            raise FeatureError("ruled surface angle was not applied")
    return feature


def knit(model, surfaces, *, solid=False, merge=True, tolerance=1e-5):
    """Knit sheets into one; solid=True turns a closed result into a solid body.

    tolerance (m) is the largest gap closed; a wider gap fails (FeatureError). merge joins coplanar
    or same-surface faces across the seams. solid=True on sheets that do not close raises (the
    feature is removed). Gap filters are always on: without them SOLIDWORKS ignores solid, merge and
    tolerance (verified).
    """
    import math
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("knit tolerance must be positive")
    doc = model.doc
    solids = len(_as_list(model.bodies())) if solid else 0
    _marked(doc, surfaces, 1, False)
    feature = _check(doc.FeatureManager.InsertSewRefSurface(
        True, solid, merge, tolerance, tolerance), "knit", "a gap wider than tolerance?")
    if solid and len(_as_list(model.bodies())) <= solids:
        _delete_feature(doc, feature)
        raise FeatureError("knit did not form a solid: the sheets do not close (or a gap is wider than "
                           "tolerance)", what="knit")
    return feature


def offset_plane(model, reference, distance):
    """Create a parallel plane, signed normal offset (m)."""
    doc = model.doc
    if _select(doc, [reference]) != 1:
        raise FeatureError("offset plane: reference selection failed")
    c = _c.swRefPlaneReferenceConstraints_e
    constraint = c.swRefPlaneReferenceConstraint_Distance
    if distance < 0:
        constraint |= c.swRefPlaneReferenceConstraint_OptionFlip
    return _check(doc.FeatureManager.InsertRefPlane(constraint, abs(distance), 0, 0, 0, 0),
                  "offset plane")


_PLANE_CONSTRAINTS = {"parallel": 1, "perpendicular": 2, "coincident": 4, "distance": 8, "angle": 16,
                      "tangent": 32, "project": 64, "mid": 128}


def _plane_constraint(constraint):
    """A native swRefPlaneReferenceConstraints_e value, or a name with an optional " flip": "angle flip"
    turns the other way (OptionFlip), "distance flip" goes to the other side, "tangent flip" touches
    the other side (OptionReferenceFlip: OptionFlip does nothing for tangent, verified)."""
    if not isinstance(constraint, str):
        return constraint
    words = constraint.lower().split()
    flip = words[1:] == ["flip"]
    if not words or words[0] not in _PLANE_CONSTRAINTS or (len(words) > 1 and not flip):
        raise ValueError(f"unknown plane constraint {constraint!r}: one of {', '.join(_PLANE_CONSTRAINTS)}, "
                         "optionally followed by ' flip'")
    value = _PLANE_CONSTRAINTS[words[0]]
    if flip:
        if words[0] not in ("angle", "distance", "tangent"):
            raise ValueError("flip applies to angle, distance and tangent")
        value |= 8192 if words[0] == "tangent" else 256
    return value


def reference_plane(model, references):
    """Create a plane from one to three (entity, constraint, SI value) tuples.

    constraint is a native swRefPlaneReferenceConstraints_e value or a name: "parallel",
    "perpendicular", "coincident", "distance", "angle", "tangent", "project", "mid", with " flip"
    for the other rotation / side ("angle flip", "distance flip", "tangent flip"). Distances are
    along the reference's normal (outward for a face); an angle rotates about a line or axis
    given as a second, coincident reference.
    """
    refs = [(entity, _plane_constraint(constraint), value) for entity, constraint, value in references]
    if not 1 <= len(refs) <= 3:
        raise ValueError("reference_plane requires one to three references")
    doc = model.doc
    doc.ClearSelection2(True)
    args = []
    for mark, (entity, constraint, value) in enumerate(refs):
        _marked(doc, entity, mark)
        args.extend((constraint, value))
    args.extend([0, 0.0] * (3-len(refs)))
    return _check(doc.FeatureManager.InsertRefPlane(*args), "reference plane")


def reference_axis(model, references, *, auto_size: bool = True):
    """Axis from native references, e.g. two planes, two points or a cylindrical face."""
    doc = model.doc
    _marked(doc, references, 0, False)
    before = doc.FeatureByPositionReverse(0)
    if not doc.InsertAxis2(auto_size):
        raise FeatureError("reference axis failed")
    return _last_feature(doc, before, "reference axis")


def reference_points(model, references, *,
                     kind: Literal["sketch_point", "edge_center", "face_center",
                                   "intersection", "projection", "along_curve"] = "sketch_point",
                     distance: float | None = None, percent: float | None = None,
                     count: int = 1) -> list:
    """Create parametric reference points.

    along_curve uses distance (m), percent (0-100), or evenly distributed
    interior points when neither is supplied. Returns all created features.
    edge_center means the centre of a circular/arc edge, not the midpoint
    of a straight edge (use along_curve with percent=50 for a midpoint).
    Other kinds select the corresponding native geometric references.
    """
    point_type = {"sketch_point": 7, "edge_center": 3, "face_center": 4,
                  "intersection": 6, "projection": 5, "along_curve": 2}[kind]
    if count < 1 or (distance is not None and percent is not None):
        raise ValueError("positive count and at most one of distance/percent required")
    if kind != "along_curve" and (distance is not None or percent is not None or count != 1):
        raise ValueError("distance, percent and multiple points require kind='along_curve'")
    if percent is not None and not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    mode, value = ((0, distance) if distance is not None else
                   (1, percent) if percent is not None else (2, 0.))
    doc = model.doc
    _marked(doc, references, 0, False)
    result = doc.FeatureManager.InsertReferencePoint(point_type, mode, value, count)
    if not result or any(f is None for f in result):
        raise FeatureError("reference points failed")
    return [_check(f, "reference point") for f in result]


def coordinate_system(model, origin: tuple[float, float, float] = (0., 0., 0.), *,
                      rotation: tuple[float, float, float] = (0., 0., 0.),
                      origin_ref=None, x_axis=None, y_axis=None, z_axis=None):
    """Numeric coordinate system (m/rad), or associative origin and axis references.

    Reference axes accept a native entity or ordered entity list. Supply an
    origin_ref and sufficient independent axes; remaining axes are derived
    by the native feature. Numeric and reference modes are exclusive.
    """
    doc = model.doc
    doc.ClearSelection2(True)
    if any(v is not None for v in (origin_ref,x_axis,y_axis,z_axis)):
        from swpy.com import dispatch_array
        if origin_ref is None or all(v is None for v in (x_axis,y_axis,z_axis)):
            raise ValueError("associative coordinate system requires origin_ref and axis references")
        if any(origin) or any(rotation):
            raise ValueError("numeric origin/rotation cannot be combined with references")
        axes = [None if v is None else dispatch_array(_as_list(v)) for v in (x_axis,y_axis,z_axis)]
        return _check(doc.FeatureManager.CreateCoordinateSystem(origin_ref,*axes), "coordinate system")
    return _check(doc.FeatureManager.CreateCoordinateSystemUsingNumericalValues(
        True, *origin, True, *rotation), "coordinate system")


def _select_bodies(doc, bodies, mark):
    try:
        _marked(doc, bodies, mark, append=False)
    except FeatureError as e:
        raise FeatureError("body selection failed: " + str(e).split(": ", 1)[1]) from None


def move_copy_body(model, bodies, translation: tuple[float, float, float] = (0., 0., 0.), *,
                   rotation: tuple[float, float, float] = (0., 0., 0.),
                   origin: tuple[float, float, float] = (0., 0., 0.), copies: int = 0):
    """Native Move/Copy Body feature; XYZ translation (m), rotation (rad), origin (m).

    copies=0 moves; positive copies preserves originals and creates copies.
    Rotation applies model Z, Y, X in that order about origin.
    Native feature accepts translation OR rotation; use separate features to combine.
    """
    if copies < 0:
        raise ValueError("copies must be nonnegative")
    if any(translation) and any(rotation):
        raise ValueError("move/copy body requires translation or rotation, not both")
    doc = model.doc
    _select_bodies(doc, bodies, 1)
    return _check(doc.FeatureManager.InsertMoveCopyBody2(
        *translation, 0., *origin, *reversed(rotation), bool(copies), copies), "move/copy body")


def delete_bodies(model, bodies, *, keep: bool = False):
    """Delete selected bodies; keep=True deletes all other bodies instead."""
    doc = model.doc
    _select_bodies(doc, bodies, 0)
    return _check(doc.FeatureManager.InsertDeleteBody2(keep), "delete/keep bodies")


def scale(model, factor: float | tuple[float, float, float], *,
          about: Literal["origin", "centroid", "coordinate_system"] = "origin", coordinate_system=None):
    """Scale the part about its origin, centroid or selected coordinate system."""
    values = (factor,)*3 if isinstance(factor, (float, int)) else tuple(factor)
    if len(values) != 3 or any(v <= 0 for v in values):
        raise ValueError("scale factors must be positive")
    doc = model.doc
    doc.ClearSelection2(True)
    if (about == "coordinate_system") != (coordinate_system is not None):
        raise ValueError("coordinate_system requires about='coordinate_system'")
    if coordinate_system is not None:
        _marked(doc, coordinate_system, 0, False)
    return _check(doc.FeatureManager.InsertScale(
        {"centroid": 0, "origin": 1, "coordinate_system":2}[about], len(set(values)) == 1, *values), "scale")


def offset_faces(model, faces, distance: float):
    """Offset selected solid faces by signed normal distance (m), as a Move Face feature."""
    doc = model.doc
    _marked(doc, faces, 1, False)
    return _check(doc.FeatureManager.InsertMoveFace3(
        0, distance < 0, 0., abs(distance), None, None, 0, 0.), "offset faces")


def move_faces(model, faces, *, translation=None, rotation=None, origin=(0.,0.,0.)):
    """Move selected faces by XYZ translation (m) or triad rotation (rad).

    Rotation takes a model-space origin (m), then the native XYZ angles.
    Exactly one of translation and rotation is required.
    """
    from System import Array, Double
    if (translation is None) == (rotation is None):
        raise ValueError("specify exactly one of translation and rotation")
    values = tuple(translation if translation is not None else rotation)
    if len(values)!=3 or not any(values):
        raise ValueError("nonzero three-component move required")
    if translation is not None and any(origin):
        raise ValueError("origin only applies to rotation")
    if len(origin)!=3:
        raise ValueError("origin requires three coordinates")
    doc = model.doc
    _marked(doc,faces,1,False)
    return _check(doc.FeatureManager.InsertMoveFace3(
        1 if translation is not None else 2, False, 0., 0.,
        Array[Double](values) if translation is not None else None,
        Array[Double]([*origin,*values]) if rotation is not None else None,
        0,0.), "move faces")


def projected_curve(model, sketch, faces, *, reverse=False, view="*Isometric"):
    """Native parametric sketch-on-face projected reference curve.

    reverse selects the opposite sketch-normal direction. Face selection
    precedes sketch selection. A visible, unambiguous view is required by
    the native operation; view=None preserves the current view.
    """
    doc = model.doc
    if view is not None:
        doc.ShowNamedView2(view,7 if view=="*Isometric" else -1)
        doc.ViewZoomtofit2()
    _marked(doc,faces,0,False)
    _marked(doc,sketch,2)
    feature = _check(doc.InsertProjectedSketch2(int(reverse)), "projected curve")
    curve_edges(model, feature)                # record persistent seeds while native access works
    return feature


# Persistent IDs of a reference curve's edges, by (document title, feature name). SOLIDWORKS caches the
# IReferenceCurve wrapper on the feature with the wire of its first read: after a rebuild that changes
# the curve, GetSegments returns None and GetSegmentCount the old count (C03 / E3).
_CURVE_SEEDS = {}


def curve_edges(model, feature):
    """Current edges of a reference curve feature (projected curve), also after rebuilds where the native
    IReferenceCurve.GetSegments returns None. Uses the native segments when they come back, otherwise
    the persistent IDs recorded at the last successful read; either way every edge of the seeds' wire
    bodies, so a curve that split into branches or gained segments is read whole. Raises FeatureError
    when neither works (every recorded edge was replaced, or the feature was never read in this
    session: save and reopen the document to read it)."""
    from swpy.compat import PersistentReference
    doc = model.doc
    key = (doc.GetTitle(), feature.Name)
    seeds = list(feature.GetSpecificFeature2().GetSegments() or [])
    if not seeds:
        for data in _CURVE_SEEDS.get(key, ()):
            try:
                seeds.append(PersistentReference.from_bytes(doc, data).resolve())
            except RuntimeError:               # that edge was deleted or replaced
                pass
    edges, seen = [], set()
    for seed in seeds:                         # two seeds of one wire body give its edges twice, under
        body = seed.GetBody()                  # different persistent IDs and not IsSame: tell them apart
        for e in (list(body.GetEdges() or []) if body is not None else []) or [seed]:
            sig = _edge_signature(e)           # by shape (a curve has no coincident edges)
            if sig not in seen:
                seen.add(sig)
                edges.append(e)
    if not edges:
        raise FeatureError(f"the edges of reference curve {feature.Name!r} cannot be read in this session "
                           "(SOLIDWORKS returns no segments and no recorded edge survives)")
    _CURVE_SEEDS[key] = [PersistentReference(doc, e).bytes for e in edges]
    return edges


def _edge_signature(edge, digits=8):
    """An edge's ends and middle point, rounded (m), the ends in sorted order."""
    c = edge.GetCurve()
    lo, hi = list(c.GetEndParams())[1:3]
    pts = [tuple(round(v, digits) + 0.0 for v in c.Evaluate2(t, 0)[:3]) for t in (lo, (lo + hi) / 2, hi)]
    return (*sorted((pts[0], pts[2])), pts[1])


def split_line(model, sketch, faces, *, both=False, reverse=False):
    """Project a sketch onto selected faces to split their topology.

    Single direction defaults to the negative sketch normal. both=True
    projects in both directions. No material is removed.
    """
    if both and reverse:
        raise ValueError("reverse is only meaningful for single-direction projection")
    doc=model.doc
    try:
        _marked(doc,sketch,4,False)
        _marked(doc,faces,1)
        before=doc.FeatureByPositionReverse(0)
        doc.InsertSplitLineProject(not both,reverse)
        feature=_last_feature(doc,before,"projection split line")
        if feature.GetTypeName2()!="PLine":
            raise FeatureError("projection did not create a split line")
        return feature
    finally:
        doc.ClearSelection2(True)


def delete_faces(model, faces, *, mode: Literal["delete","patch","fill"]="delete"):
    """Delete faces, optionally patch adjacent faces or fill the opening."""
    doc = model.doc
    _marked(doc, faces, 0, False)
    before = doc.FeatureByPositionReverse(0)
    if not doc.InsertDeleteFace2({"delete":0,"patch":1,"fill":2}[mode]):
        raise FeatureError("delete faces failed")
    return _last_feature(doc, before, "delete faces")


def draft_faces(model, faces, neutral_plane, angle: float, *, reverse: bool = False,
                propagate: Literal["tangent", "all", "inner", "outer"] | None = None):
    """Neutral-plane draft of faces (angle in radians, below 90 degrees). The neutral plane (a planar
    face or reference plane) keeps its section; by default the drafted faces widen away from it
    (the part grows), reverse=True narrows them. propagate adds faces: "tangent" (tangent to the
    selection), "outer" / "inner" / "all" (the outer loop, inner loops or every loop of side faces
    bordering the neutral face)."""
    import math
    if not 0 < angle < math.pi / 2:
        raise ValueError("draft angle must be between 0 and 90 degrees (exclusive)")
    props = {None: 0, "tangent": 1, "all": 2, "inner": 3, "outer": 4}
    if propagate not in props:
        raise ValueError("propagate must be None, 'tangent', 'all', 'inner' or 'outer'")
    doc = model.doc
    _marked(doc, neutral_plane, 1, False)
    _marked(doc, faces, 2)
    return _check(doc.FeatureManager.InsertMultiFaceDraft(
        angle, reverse, False, props[propagate], False, False), "draft faces")


def replace_face(model, faces, surface):
    """Replace faces of a solid with a surface body (Replace Face): the faces adjacent to them are
    extended or trimmed to the new surface, which must span them. `surface` is a sheet body (or
    a surface feature's body); it stays in the part as a separate sheet."""
    faces = _as_list(faces)
    if not faces or any(f is None or "IFace2" not in f.interfaces for f in faces):
        raise ValueError("give the faces to replace")
    if surface is not None and "IFeature" in surface.interfaces:
        bodies = [b for b in (model.bodies(False) or []) if any(
            x.Name == surface.Name for x in (b.GetFeatures() or []))]
        surface = bodies[0] if bodies else None
    if surface is None or "IBody2" not in surface.interfaces or surface.GetType() != 1:
        raise ValueError("give the replacement surface as a sheet body")
    doc = model.doc
    before = _feature_count(doc)
    try:
        _marked(doc, faces, 1, False)
        _marked(doc, surface, 2)
        doc.InsertFeatureReplaceFace()
    finally:
        doc.ClearSelection2(True)
    return _new_feature(doc, before, "ReplaceFace", "replace face",
                        "the surface must cross every face next to the replaced ones")


def freeform(model, face, height: float | None = None, *, points=None):
    """Deform a four-sided planar face into a smooth surface (Freeform) whose edges stay put.

    `height` alone moves the face's centre that many metres along its outward normal (negative:
    inward). `points` instead is a list of (point, height) pairs: each point lies on the face and
    the new surface passes through point + height * normal. Native Freeform interpolates: the
    surface passes through every requested point exactly, but its highest point need not be one of
    them (one off-centre point gives a symmetric-looking bump through it; points add polynomial
    degree and can overshoot between them). Add points of height 0 to hold regions down.

    SOLIDWORKS places Freeform curves in its own (s, t) frame of the face: its surface UV when the
    edges are UV iso-lines, otherwise from the first edge's start vertex along that edge. The
    points are mapped into that frame and written as direction-0 curves only (several
    direction-1 curves, or direction-1 curves next to direction-0 ones, are dropped natively).
    The result is checked: a surface that misses a point by more than 10 um is deleted and
    FeatureError is raised."""
    if (height is None) == (points is None):
        raise ValueError("give either height or points")
    if height is not None and (not isinstance(height, (int, float)) or isinstance(height, bool)
                               or not math.isfinite(height) or height == 0):
        raise ValueError("height must be a nonzero distance")
    if points is not None:
        points = list(points)
        if not points:
            raise ValueError("points needs at least one (point, height) pair")
        for item in points:
            try:
                p, h = item
                p = [float(c) for c in p]
            except (TypeError, ValueError):
                raise ValueError("points must be (point, height) pairs") from None
            if (len(p) != 3 or not all(map(math.isfinite, p)) or not isinstance(h, (int, float))
                    or isinstance(h, bool) or not math.isfinite(h)):
                raise ValueError("points must be (finite xyz point, finite height) pairs")
        if all(h == 0 for _, h in points):
            raise ValueError("at least one point height must be nonzero")
    if face is None or "IFace2" not in face.interfaces or not face.GetSurface().IsPlane():
        raise ValueError("freeform needs a planar face")
    edges = face.GetEdges() or []
    if len(edges) != 4:
        raise ValueError("freeform needs a face with four edges")
    n = [float(c) for c in face.Normal]
    P00, P10, P01, P11 = _freeform_frame(face, edges)
    if points is None:
        targets = [(0.5, 0.5, float(height))]
    else:
        targets = []
        for p, h in points:
            p = [float(c) for c in p]
            if abs(sum((p[i] - P00[i]) * n[i] for i in range(3))) > 1e-7:
                raise ValueError(f"point {p} is not on the face's plane")
            s, t = _bilinear_inverse(P00, P10, P01, P11, p)
            if not (1e-6 < s < 1 - 1e-6 and 1e-6 < t < 1 - 1e-6):
                raise ValueError(f"point {p} is not inside the face")
            targets.append((s, t, float(h)))
        keys = {(round(s, 9), round(t, 9)) for s, t, _ in targets}
        if len(keys) != len(targets):
            raise ValueError("points must be distinct")
    curves = {}
    for s, t, h in targets:
        curves.setdefault(round(s, 9), []).append((t, h))
    doc = model.doc
    fm = doc.FeatureManager
    before = _feature_count(doc)
    try:
        _marked(doc, face, 1, False)
        for s in sorted(curves):
            fm.SetFreeformCurveData(0, s, 0, 0, 0, 0, 0, 0)
            for t, h in sorted(curves[s]):
                fm.SetFreeformPointData(0, s, t, n[0] * h, n[1] * h, n[2] * h)
        fm.InsertFreeform(0, 0, 0, 0, False, False)
    finally:
        doc.ClearSelection2(True)
    feature = _new_feature(doc, before, "PPGordonFeature", "freeform")
    goals = []
    for s, t, h in targets:
        q = _bilinear(P00, P10, P01, P11, s, t)
        goals.append([q[i] + n[i] * h for i in range(3)])
    miss = _freeform_miss(model, n, goals)
    if miss > 1e-5:
        _delete_feature(doc, feature)
        doc.ForceRebuild3(False)
        raise FeatureError(f"freeform surface misses a requested point by {miss * 1e3:.3f} mm "
                           "(face frame not recognised)")
    return feature


def _freeform_frame(face, edges):
    """Corners P00, P10, P01, P11 of the native Freeform (s, t) frame of a four-sided planar face."""
    su = face.GetSurface()
    u0, u1, v0, v1 = face.GetUVBounds()
    box = [list(su.Evaluate(u, v, 0, 0)[:3]) for u, v in ((u0, v0), (u1, v0), (u0, v1), (u1, v1))]
    corners = [list(v.GetPoint()[:3]) for e in edges for v in (e.GetStartVertex(), e.GetEndVertex())]
    if all(min(math.dist(b, c) for c in corners) < 1e-8 for b in box):
        return box
    a = list(edges[0].GetStartVertex().GetPoint()[:3])
    b = list(edges[0].GetEndVertex().GetPoint()[:3])
    c = None
    for e in edges[1:]:
        p, q = list(e.GetStartVertex().GetPoint()[:3]), list(e.GetEndVertex().GetPoint()[:3])
        if math.dist(p, a) < 1e-8 and math.dist(q, b) > 1e-8:
            c = q
        elif math.dist(q, a) < 1e-8 and math.dist(p, b) > 1e-8:
            c = p
    if c is None:
        raise ValueError("freeform needs a face bounded by one loop of four edges")
    d = max(corners, key=lambda x: min(math.dist(x, a), math.dist(x, b), math.dist(x, c)))
    return a, b, c, d


def _bilinear(P00, P10, P01, P11, s, t):
    return [(1 - s) * (1 - t) * P00[i] + s * (1 - t) * P10[i] + (1 - s) * t * P01[i] + s * t * P11[i]
            for i in range(3)]


def _bilinear_inverse(P00, P10, P01, P11, q, iterations=30):
    """(s, t) of point q in the bilinear patch (Gauss-Newton; q is on the patch's plane)."""
    s = t = 0.5
    for _ in range(iterations):
        r = [a - b for a, b in zip(_bilinear(P00, P10, P01, P11, s, t), q)]
        ds = [(1 - t) * (P10[i] - P00[i]) + t * (P11[i] - P01[i]) for i in range(3)]
        dt = [(1 - s) * (P01[i] - P00[i]) + s * (P11[i] - P10[i]) for i in range(3)]
        a11 = sum(x * x for x in ds)
        a12 = sum(x * y for x, y in zip(ds, dt))
        a22 = sum(y * y for y in dt)
        b1 = sum(x * y for x, y in zip(ds, r))
        b2 = sum(x * y for x, y in zip(dt, r))
        det = a11 * a22 - a12 * a12
        if det <= 0:
            break
        s -= (a22 * b1 - a12 * b2) / det
        t -= (a11 * b2 - a12 * b1) / det
        if math.hypot(*r) < 1e-12:
            break
    return s, t


def _freeform_miss(model, n, goals):
    """Largest distance from a goal point to the model's surface along the face normal."""
    from swpy import geometry as geo
    bodies = model.bodies()
    rays = [[g[i] + n[i] * 1.0 for i in range(3)] for g in goals]
    hits = geo.ray_intersections(model, bodies, rays, [[-c for c in n]] * len(goals))
    best = [math.inf] * len(goals)
    for h in hits:
        i = h["ray_index"]
        best[i] = min(best[i], math.dist(h["point"], goals[i]))
    return max(best)


def _feature_count(doc):
    return doc.FeatureManager.GetFeatureCount(True)


def _new_feature(doc, before, type_name, what, hint=""):
    """The feature a call without a usable return value added at the end of the tree."""
    if doc.FeatureManager.GetFeatureCount(True) > before:
        feature = doc.FeatureByPositionReverse(0)
        if feature is not None and feature.GetTypeName2() == type_name:
            return feature
    raise FeatureError(f"{what} failed" + (f": {hint}" if hint else ""))


def thin_extrude(model, sketch, depth: float | None = None, thickness: float | None = None, *,
                 cut: bool = False, reverse: bool = False, merge: bool = True,
                 wall: Literal["center", "one_side", "opposite", "two_side"] = "center",
                 thickness2: float | None = None, both: bool = False, depth2: float | None = None,
                 draft: float = 0.0, draft2: float | None = None, until=None, offset: float = 0.0,
                 translate: bool = False,
                 end: Literal["surface", "vertex", "next", "body", "through_all"] = "surface",
                 until2=None, direction=None, start=None, start_offset: float = 0., bodies=None,
                 cap_ends: float | None = None, corner_radius: float | None = None,
                 end2: Literal["surface", "vertex", "body", "next"] = "surface", offset2: float = 0.,
                 translate2: bool = False):
    """Thin-wall extrusion or cut; depth and total wall thickness (m).

    center is symmetric about the sketch contour; one_side/opposite put the whole wall on one side
    (the native orientations); two_side takes thickness on one side and thickness2 on the other.
    End conditions work as in extrude: depth (both=True splits it, depth2 sets the second side),
    until (end "surface", "vertex", "body") with offset/translate, end "next" or "through_all", until2
    with end2/offset2/translate2, a signed draft (radians, positive narrows: the whole thin outline tapers), direction, start or
    start_offset, and bodies (feature scope). reverse flips the direction; like cut, a thin cut goes
    against the sketch normal by default (into a part the sketch lies on).
    cap_ends closes both ends of a closed profile with that thickness (inside the depth);
    corner_radius rounds the corners of an open profile (the radius on the sketch line).
    """
    if thickness is None or thickness <= 0 or (depth is not None and depth <= 0):
        raise ValueError("positive thickness (and depth, when given) required")
    if cut and not merge:
        raise ValueError("merge=False is only meaningful for a boss")
    if bodies is not None and not cut and not merge:
        raise ValueError("bodies (feature scope) only applies when merging; merge=False ignores it")
    if (wall == "two_side") != (thickness2 is not None) or (thickness2 is not None and thickness2 <= 0):
        raise ValueError("two_side requires positive thickness2; other wall modes exclude it")
    if cap_ends is not None and cap_ends <= 0 or corner_radius is not None and corner_radius <= 0:
        raise ValueError("cap_ends and corner_radius must be positive")
    mode = {"one_side":0,"opposite":1,"center":2,"two_side":3}[wall]
    what = "thin cut" if cut else "thin extrusion"
    single, ends, starts = _extrusion_ends(
        model, sketch, what, depth, both, draft, draft2, until, offset, translate, depth2, end, until2,
        direction, start, start_offset, bodies, end2, offset2, translate2)
    thin = (thickness, thickness2 or 0., cap_ends or 0., mode, int(cap_ends is not None),
            corner_radius is not None, corner_radius or 0., True, bodies is None, *starts)
    fm = model.doc.FeatureManager
    before = _body_count(model) if merge and not cut else None
    feature = (fm.FeatureCutThin2(single, False, reverse, *ends, *thin) if cut else
               fm.FeatureExtrusionThin2(single, False, reverse, *ends, merge, *thin))
    return _merged(model, _check(feature, what, "is the wall on the part (cut direction, reverse)?" if cut else ""),
                   "thin extrusion", before)


def base_flange(model, sketch, thickness: float, bend_radius: float, *,
                k_factor: float = 0.5, symmetric: bool = False, reverse: bool = False,
                depth: float | None = None, bend_allowance: float | None = None,
                bend_deduction: float | None = None, reverse_thickness: bool = False):
    """Create a sheet-metal base flange (SI).

    Closed profiles: reverse puts the thickness on the other side of the sketch plane.
    Open profiles require depth (extension length); reverse flips the extension direction
    (also with symmetric) and reverse_thickness puts the material on the other side of the
    open sketch. Explicit bend allowance/deduction (m) replaces K-factor calculation; the
    flat pattern is the flat lengths plus the allowance (minus the deduction from the outer
    lengths), verified on the unsuppressed Flat-Pattern.

    K-factor is dimensionless; symmetric centres thickness about the sketch.
    Uses the native BaseFlangeFeatureData creation API (SOLIDWORKS 2022+).
    """
    if thickness <= 0 or bend_radius <= 0 or not 0 <= k_factor <= 1:
        raise ValueError("positive thickness/radius and K-factor in [0,1] required")
    if symmetric and reverse and depth is None:   # open profiles: reverse flips the extension (verified)
        raise ValueError("reverse of a closed profile is the thickness side: not with symmetric")
    if reverse_thickness and (depth is None or symmetric):
        # closed profiles ignore native ReverseThickness (verified SW 2026 SP4.1); use reverse
        raise ValueError("reverse_thickness applies to open profiles (depth) with one-sided thickness")
    if depth is not None and depth <= 0:
        raise ValueError("depth must be positive")
    if bend_allowance is not None and bend_deduction is not None:
        raise ValueError("specify bend_allowance or bend_deduction, not both")
    if any(v is not None and v < 0 for v in (bend_allowance,bend_deduction)):
        raise ValueError("bend allowance/deduction must be nonnegative")
    doc = model.doc
    fm = doc.FeatureManager
    _marked(doc, sketch, 0, False)
    allowance = _check(fm.CreateCustomBendAllowance(), "bend allowance")
    if bend_allowance is not None:
        allowance.Type = 3
        allowance.BendAllowance = bend_allowance
    elif bend_deduction is not None:
        allowance.Type = 4
        allowance.BendDeduction = bend_deduction
    else:
        allowance.Type = 2
        allowance.KFactor = k_factor
    data = _check(fm.CreateDefinition(_c.swFeatureNameID_e.swFmBaseFlange), "base flange definition")
    data.Initialize(False, True, allowance, False, 1, True, .5, .001, .001)
    data.OverrideDefaultSheetMetalParameters = True
    data.Thickness = thickness
    data.BendRadius = bend_radius
    data.SymmetricThickness = symmetric
    # Closed profiles: ReverseDirection flips the thickness side; ReverseThickness has no effect.
    # Open profiles: ReverseDirection flips the extension, ReverseThickness the material side.
    data.ReverseDirection = reverse
    if reverse_thickness:
        data.ReverseThickness = not data.ReverseThickness   # relative to the native default
    if depth is not None:
        data.D1EndConditionType = 0
        data.D1EndConditionDistance = depth
    return _check(fm.CreateFeature(data), "base flange")


def helix(model, sketch, pitch: float | None = None, revolutions: float | None = None, *,
          clockwise: bool = True, reverse: bool = False,
          start_angle: float = 0.0, taper: float = 0.0, outward: bool = False,
          height: float | None = None, spiral: bool = False):
    """Constant-pitch helix or planar spiral. Supply two of pitch/height/revolutions."""
    if sum(v is not None for v in (pitch, revolutions, height)) != 2 or any(v is not None and v <= 0 for v in (pitch,revolutions,height)):
        raise ValueError("provide exactly two positive values of pitch, revolutions, height")
    if spiral and (height is not None or taper):
        raise ValueError("spiral uses pitch and revolutions without taper")
    mode = 3 if spiral else 0 if height is None else 1 if pitch is None else 2
    if height is None:
        height = pitch * revolutions
    elif pitch is None:
        pitch = height / revolutions
    else:
        revolutions = height / pitch
    doc = model.doc
    _marked(doc, sketch, 0, False)
    before = doc.FeatureByPositionReverse(0)
    doc.InsertHelix(reverse, clockwise, bool(taper), outward, mode,
                    height, pitch, revolutions, taper, start_angle)
    return _last_feature(doc, before, "helix")


def variable_helix(model, sketch, first_pitch: float, first_diameter: float, regions, *,
                   clockwise: bool=True, reverse: bool=False, start_angle: float=0.0):
    """Variable-pitch helix, defined by cumulative (height, diameter, revolutions).

    Lengths in metres, starting angle in radians. The initial region is at
    height=0 and revolutions=0, with first_pitch and first_diameter.
    Subsequent heights and revolutions must strictly increase.
    """
    rows = [tuple(row) for row in regions]
    if first_pitch <= 0 or first_diameter <= 0 or not rows:
        raise ValueError("positive first pitch/diameter and at least one region required")
    h0 = r0 = 0.
    for h,d,r in rows:
        if h <= h0 or d <= 0 or r <= r0:
            raise ValueError("regions require increasing height/revolutions and positive diameter")
        h0,r0 = h,r
    doc = model.doc
    fm = doc.FeatureManager
    _marked(doc, sketch, 0, False)
    if not fm.InsertVariablePitchHelix(reverse,clockwise,1,start_angle):
        raise FeatureError("start variable-pitch helix failed")
    if not fm.AddVariablePitchHelixFirstPitchAndDiameter(first_pitch,first_diameter):
        raise FeatureError("initial helix region failed")
    for h,d,r in rows:
        if not fm.AddVariablePitchHelixSegment(h,d,r):
            raise FeatureError("variable-pitch helix region failed")
    return _check(fm.EndVariablePitchHelix(),"variable-pitch helix")


def suppress(model, features, *, suppressed: bool = True, configurations=None, dependents=False):
    """Set suppression in active (None), all ('all'), or named configurations.

    dependents=True unsuppresses dependent features as well.
    """
    if suppressed and dependents:
        raise ValueError("dependents applies only when unsuppressing")
    if configurations is None:
        option,names = 1,None
    elif configurations == "all":
        option,names = 2,None
    else:
        names = [configurations] if isinstance(configurations,str) else list(configurations)
        if not names:
            raise ValueError("configuration names must not be empty")
        option = 3
    action = 0 if suppressed else 2 if dependents else 1
    for feature in _as_list(features):
        if not feature.SetSuppression2(action, option, names):
            raise FeatureError(f"feature suppression failed: {feature.Name}")


def delete_features(model, features, *, children=False, absorbed=False):
    """Delete features (IFeature, names or closed Sketch objects; in an assembly also mates).
    Features that depend on them
    raise FeatureError unless children=True deletes them too (native deletion would leave them
    failing); absorbed=True also deletes the sketches a feature consumed. Built-in features
    (folders, default planes, origin) are refused before anything changes. Returns the names of
    every deleted feature in tree order."""
    features = [features] if isinstance(features, str) else _as_list(features)
    if not features:
        raise ValueError("no features to delete")
    doc = model.doc
    items = []
    for f in features:
        if isinstance(f, str):
            name, f = f, doc.FeatureByName(f)
            if f is None:
                raise KeyError(name)
        elif isinstance(f, Sketch):
            if f.feature is None:
                raise ValueError("close the sketch before deleting it")
            f = f.feature
        items.append(f)
    # Subfeatures too: mates live under the Mates folder, not at the top level.
    every = lambda: list(doc.FeatureManager.GetFeatures(False) or [])
    tree = list(dict.fromkeys(f.Name for f in every()))
    origin = next((tree.index(f.Name) for f in every() if f.GetTypeName2() == "OriginProfileFeature"), -1)
    builtin = [f.Name for f in items if f.Name not in tree or tree.index(f.Name) <= origin]
    if builtin:
        raise FeatureError(f"built-in features cannot be deleted: {', '.join(builtin)}")
    names = {f.Name for f in items}
    dependents, todo = set(), list(items)
    while todo:
        for c in todo.pop().GetChildren() or []:
            if c.Name not in names and c.Name not in dependents:
                dependents.add(c.Name)
                todo.append(c)
    if dependents and not children:
        raise FeatureError(f"{', '.join(sorted(names))}: features {', '.join(sorted(dependents))} depend on "
                           "it; pass children=True to delete them too")
    option = _c.swDeleteSelectionOptions_e.swDelete_Absorbed if absorbed else 0
    # One at a time, last in the tree first (dependents before what they depend on): a multiple
    # selection deletes only part of it, and the children option refuses consumed sketches.
    for name in sorted(names | dependents, key=tree.index, reverse=True):
        f = doc.FeatureByName(name)
        if f is None:
            continue                       # already gone with an absorbing feature
        doc.ClearSelection2(True)
        try:
            ok = f.Select2(False, 0) and doc.Extension.DeleteSelection2(option)
        finally:
            doc.ClearSelection2(True)
        if not ok or doc.FeatureByName(name) is not None:
            raise FeatureError(f"SOLIDWORKS did not delete {name}")
    after = {f.Name for f in every()}
    return [n for n in tree if n not in after]


def modify_feature(model, feature, edit, *, component=None):
    """Edit a native FeatureData object via callback, then commit ModifyDefinition.

    For data types with AccessSelections, opens selection access and releases it
    on an unsuccessful edit. edit(data) mutates the data; it must not rebuild
    or change the document independently. In an assembly, pass the component
    whose part feature is edited (feature may be its name); the edit changes
    the part. A refused commit (ModifyDefinition False, e.g. a zero depth or a
    fillet too large) raises FeatureError after a rebuild restores the model.
    FeatureData edits apply to every configuration.
    """
    doc = model.doc
    if isinstance(feature,str):
        owner = doc if component is None else component
        feature = _check(owner.FeatureByName(feature),"feature by name")
    data = _check(feature.GetDefinition(), "feature definition")
    accessed = False
    committed = False
    try:
        if hasattr(data, "AccessSelections"):
            if not data.AccessSelections(doc, component):
                raise FeatureError("feature definition selection access failed")
            accessed = True
        edit(data)
        if not feature.ModifyDefinition(data, doc, component):
            if accessed:
                data.ReleaseSelectionAccess()
                accessed = False
            doc.ForceRebuild3(False)   # a refused commit can leave the feature unbuilt until a rebuild
            raise FeatureError("modify feature definition failed (SOLIDWORKS refused the values)")
        committed = True
        return feature
    finally:
        if accessed and not committed:
            data.ReleaseSelectionAccess()


def _marked(doc, items, mark, append=True):
    """Select all items with mark or raise, leaving nothing selected: never a partial feature."""
    items = _as_list(items)
    wanted = _unique(items)
    if not wanted or any(i is None for i in items) or _select(doc, wanted, append=append, mark=mark) != len(wanted):
        doc.ClearSelection2(True)
        raise FeatureError(f"feature selection failed (mark {mark}): "
                           "an item is missing, deleted or belongs to another document")


def _circular_sweep_selection(doc,profile,path,diameter,guides,twist,keep_normal):
    import math
    if not math.isfinite(diameter) or diameter<=0:
        raise ValueError("circular diameter must be positive and finite")
    if profile is not None or guides is not None or twist or keep_normal:
        raise ValueError("circular profile sweep requires profile=None and no guide/twist/orientation options")
    _marked(doc,path,4,False)


_SWEEP_ORIENTATIONS = {"path": 0, "guide": 2, "guides": 3, "min_twist": 0, "direction": 0}


def _sweep_orientation(orientation, direction, twist, keep_normal, guides):
    """Native (TwistCtrlOption, PathAlign) for a sweep orientation; checks the combination first.

    Probed (B54): with a twist the guide curves are ignored outright (the profile is neither
    rotated nor scaled), so twist and guides are refused together. A direction vector given
    at creation is not taken (the call builds something else), so it is set afterwards."""
    if orientation not in _SWEEP_ORIENTATIONS:
        raise ValueError(f"orientation must be one of {sorted(_SWEEP_ORIENTATIONS)}")
    if (direction is None) != (orientation != "direction"):
        raise ValueError('direction= is required with orientation="direction" and only with it')
    if orientation != "path" and (twist or keep_normal):
        raise ValueError("twist and keep_normal only combine with the default orientation")
    if twist and guides is not None:
        raise ValueError("a twisted sweep ignores guide curves (SOLIDWORKS drops them); give one or the other")
    need = {"guide": 1, "guides": 2}.get(orientation, 0)
    if need and len(_as_list(guides)) < need:
        raise ValueError(f'orientation="{orientation}" needs at least {need} guide curve(s)')
    if keep_normal:
        return (9 if twist else 1), 0
    if twist:
        return 8, 0
    return _SWEEP_ORIENTATIONS[orientation], 10 if orientation == "min_twist" else 0


def _sweep_direction(model, feature, direction):
    """Set a sweep's path-alignment direction vector (plane, planar face, edge or axis)."""
    def edit(d):
        d.TwistControlType = 0
        d.PathAlignmentType = 2
        d.SetPathAlignmentDirectionVector(direction)
    try:
        modify_feature(model, feature, edit)
    except FeatureError:
        doc = model.doc
        doc.ClearSelection2(True)
        feature.Select2(False, 0)
        doc.Extension.DeleteSelection2(0)
        doc.ClearSelection2(True)
        raise FeatureError("sweep direction vector refused (use a plane, planar face, edge or axis); "
                           "the sweep was removed") from None
    return feature


def sweep(model, profile, path, *, cut=False, merge=True, guides=None, twist=0.0, thickness=None, thickness2=None, wall="center", keep_normal=False,circular_diameter=None,
          orientation="path", direction=None, align_end_faces=False):
    """Sweep a closed profile along a sketch/edge; optional guide curves.

    orientation: "path" (follow the path; the default), "guide" (follow the path and the first
    guide curve), "guides" (the first two guide curves), "min_twist" (3D paths) or "direction"
    (keep the profile aligned with direction=, a plane, planar face, edge or axis). twist and
    keep_normal combine with "path" only; twist and guides are refused together.
    align_end_faces=True carries the sweep through the faces the path starts and ends on
    (a cut ends on a slanted face instead of square to the path)."""
    if cut and not merge:
        raise ValueError("merge=False is only meaningful for a boss")
    if circular_diameter is not None and (orientation != "path" or direction is not None or align_end_faces):
        raise ValueError("circular profile sweep takes no orientation options")
    if circular_diameter is None:
        mode, align = _sweep_orientation(orientation, direction, twist, keep_normal, guides)
        thin, thin_type, t1, t2 = _thin_wall(thickness, thickness2, wall)
    doc = model.doc
    if circular_diameter is not None:
        if thickness is not None or thickness2 is not None or wall!="center":
            raise ValueError("thin-wall options are not supported for circular profile sweep")
        _circular_sweep_selection(doc,profile,path,circular_diameter,guides,twist,keep_normal)
        fm=doc.FeatureManager
        common=(False,True,0,False,False,0,0,False,0.,0.,0,0)
        if cut:
            feature=fm.InsertCutSwept5(*common,True,True,0.,True,True,True,False,True,circular_diameter,0)
        else:
            feature=fm.InsertProtrusionSwept4(*common,merge,True,True,0.,True,True,circular_diameter,0)
        return _check(feature,"circular sweep")
    _marked(doc, profile, 1, False)
    _marked(doc, path, 4)
    if guides is not None:
        _marked(doc, guides, 2)
    fm = doc.FeatureManager
    common = (False, bool(align_end_faces), mode, False, False, 0, 0, thin, t1, t2, thin_type, align)
    before = _body_count(model) if merge and not cut else None
    if cut:
        feature = fm.InsertCutSwept5(*common, True, True, twist, True,
                                    False, True, False, False, 0.0, 0)
    else:
        feature = fm.InsertProtrusionSwept4(*common, merge, True, True, twist, True, False, 0.0, 0)
    feature = _check(feature, "sweep")
    if direction is not None:
        _sweep_direction(model, feature, direction)
    return _merged(model, feature, "sweep", before)


_LOFT_TANGENCY = {None: 0, "normal": 1, "faces": 3, "curvature": 3}
_GUIDE_INFLUENCE = {"next_guide": 0, "next_sharp": 1, "next_edge": 2, "global": 3}


def _loft_ends(start_normal, end_normal, start_tangency, end_tangency, start_weight, end_weight):
    """Resolve the end conditions of a loft: (start, end) names, checked with their weights.

    "faces" (tangent to the faces next to a profile that is a model face or edge loop) and
    "curvature" (curvature continuous to them) need that profile at the end. Curvature is not
    taken at creation (documented "not available"); it is set afterwards through the feature data,
    where it holds (B54: axial curvature at the joint 0.12 /m against 29 /m when only tangent)."""
    import math
    ends = []
    for which, flag, kind, weight in (("start", start_normal, start_tangency, start_weight),
                                      ("end", end_normal, end_tangency, end_weight)):
        if flag and kind not in (None, "normal"):
            raise ValueError(f"{which}_normal=True conflicts with {which}_tangency={kind!r}")
        kind = "normal" if flag else kind
        if kind not in _LOFT_TANGENCY:
            raise ValueError(f"{which}_tangency must be None, 'normal', 'faces' or 'curvature'")
        if weight is not None and (kind is None or not math.isfinite(weight) or weight <= 0):
            raise ValueError(f"{which}_weight must be positive and needs a {which} tangency")
        ends.append(kind)
    return ends


def _loft_curvature(model, feature, ends):
    """Curvature-continuous loft ends, which the creation call does not take, set on the feature data."""
    start, end = ends
    if "curvature" in ends:
        def edit(d):
            if start == "curvature":
                d.StartTangencyType = 4
            if end == "curvature":
                d.EndTangencyType = 4
        modify_feature(model, feature, edit)
    return feature


def loft(model, profiles, *, cut=False, merge=True, guides=None, closed=False, start_normal=False, end_normal=False, start_weight=None, end_weight=None,
         start_tangency=None, end_tangency=None, guide_influence="next_guide"):
    """Loft through ordered closed profiles (sketches, or model faces), optionally with guide curves.

    start_tangency/end_tangency: None, "normal" (= start_normal/end_normal), "faces" (tangent to
    the faces next to an end profile that is a model face) or "curvature" (curvature continuous
    to them). start_weight/end_weight (tangent length, boss only) need that end's tangency; either
    end may be constrained alone. guide_influence: "next_guide" (default), "next_sharp",
    "next_edge" or "global" - how far a guide curve pulls the faces around it."""
    if cut and not merge:
        raise ValueError("merge=False is only meaningful for a boss")
    ends = _loft_ends(start_normal, end_normal, start_tangency, end_tangency, start_weight, end_weight)
    if cut and (start_weight is not None or end_weight is not None):
        raise ValueError("tangent weights are only supported for boss lofts")
    if guide_influence not in _GUIDE_INFLUENCE:
        raise ValueError(f"guide_influence must be one of {sorted(_GUIDE_INFLUENCE)}")
    if cut and guide_influence != "next_guide":
        raise ValueError("guide_influence is only supported for boss lofts")
    doc = model.doc
    profiles = _as_list(profiles)
    if len(profiles) < 2:
        raise ValueError("loft requires at least two profiles")
    _marked(doc, profiles, 1, False)
    if guides is not None:
        _marked(doc, guides, 2)
    fm = doc.FeatureManager
    before = _body_count(model) if merge and not cut else None
    s, e = (_LOFT_TANGENCY[k] for k in ends)
    if cut:
        feature = fm.InsertCutBlend(closed, False, False, 1.0, s, e,
                                   False, 0.0, 0.0, 0, True, True)
    else:
        feature = fm.InsertProtrusionBlend2(closed, False, False, 1.0, s, e,
                                           start_weight or (1. if s else 0.),
                                           end_weight or (1. if e else 0.),
                                           True, True, False, 0.0, 0.0,
                                           0, merge, True, True, _GUIDE_INFLUENCE[guide_influence])
    feature = _loft_curvature(model, _check(feature, "loft"), ends)
    return _merged(model, feature, "loft", before)


def rib(model, sketch, thickness, *, both=True, reverse=False, reverse_material=None,
        normal=False, draft=None, draft_outward=False, draft_from_wall=False):
    """Create a native rib from an open sketch; thickness in metres.

    The native material side follows the sketch line direction, so a rib drawn the "wrong" way
    fails. reverse_material=None tries the native side, then the flipped one; True/False force it.
    draft (radians) tapers each face of the rib: thickness holds at the sketch plane and narrows
    away from it (draft_outward=True: widens). draft_from_wall=True holds it where the rib meets
    the body instead, widening away from the body (B54: measured to tan(draft) per side)."""
    import math
    if thickness <= 0:
        raise ValueError("rib thickness must be positive")
    if draft is not None and not (math.isfinite(draft) and 0 < draft < math.pi / 2):
        raise ValueError("rib draft must be an angle between 0 and pi/2 radians")
    if draft is None and (draft_outward or draft_from_wall):
        raise ValueError("draft_outward/draft_from_wall need draft=")
    doc = model.doc
    before = doc.FeatureByPositionReverse(0)
    for flip in ([False, True] if reverse_material is None else [bool(reverse_material)]):
        _marked(doc, sketch, 0, False)
        doc.FeatureManager.InsertRib(both, reverse, thickness, 0, flip, draft is not None,
                                     bool(draft_outward), draft or 0.0, normal, bool(draft_from_wall))
        feature = doc.FeatureByPositionReverse(0)
        if feature is not None and feature != before and feature.GetTypeName2() == "Rib":
            return _check(feature, "rib")
    doc.ClearSelection2(True)
    raise FeatureError("rib failed: no material side of the sketch reaches the body")


def combine(model, bodies, operation="add", main=None):
    """Native multibody Boolean feature: add, intersect, or subtract tools from main."""
    from swpy.com import dispatch_array
    code = {"add": 15903, "intersect": 15901, "subtract": 15902}[operation]
    bodies = _as_list(bodies)
    if operation == "subtract":
        if main is None or not bodies:
            raise ValueError("subtract requires main and tool bodies")
    elif main is not None or len(bodies) < 2:
        raise ValueError("add/intersect requires at least two bodies and no main")
    model.doc.ClearSelection2(True)
    return _check(model.doc.FeatureManager.InsertCombineFeature(code, main, dispatch_array(bodies)),
                  "combine " + operation)


def mirror(model, features, plane, merge=True, geometry=False, *, knit=False):
    """Mirror features, or bodies, about a reference plane or planar face.

    Features: geometry=True copies the faces only (geometry pattern). A mirror that produces nothing
    (the copies have nothing to attach to) is removed and raises FeatureError.
    Bodies (solid or sheet): merge=True joins each copy to its original, which needs the body to
    touch the plane; merge=False keeps it separate. knit=True knits mirrored sheets to theirs.
    """
    items = _as_list(features)
    if not items:
        raise ValueError("mirror needs features or bodies")
    bodies = ["IBody2" in getattr(x, "interfaces", ()) for x in items]
    if any(bodies) and not all(bodies):
        raise ValueError("mirror features and bodies separately")
    body = all(bodies)
    if not body and (not merge or knit):
        raise ValueError("merge and knit apply to body mirrors")
    if body and geometry:
        raise ValueError("geometry applies to feature mirrors")
    doc = model.doc
    mark = 256 if body else 1          # bodies take mark 256 (verified; 0 and 1 fail)
    if _select(doc, [plane], mark=2) != 1 or _select(doc, items, append=True, mark=mark) != len(items):
        raise FeatureError("mirror: selection failed")
    feature = _check(doc.FeatureManager.InsertMirrorFeature2(body, geometry, merge, knit, 0), "mirror",
                     "a merged body mirror needs the body to touch the plane" if body and merge else "")
    if not feature.GetFaceCount():
        _delete_feature(doc, feature)
        raise FeatureError("mirror produced no geometry (do the mirrored features have a body to attach to?)",
                           what="mirror")
    return feature


def _skip_indices(skip, count, count2=1):
    """Native SkippedItemArray indices: 0-based, the seed is 0, instance (i, j) of a two-direction
    pattern is i * count2 + j (verified). Accepts ints or (i, j) pairs; SOLIDWORKS drops the seed and
    out-of-range indices silently, so they are refused here."""
    if skip is None:
        return None
    out = []
    for item in _as_list(skip) if not isinstance(skip, tuple) else [skip]:
        if isinstance(item, tuple):
            if len(item) != 2 or not all(isinstance(v, int) for v in item) or not (
                    0 <= item[0] < count and 0 <= item[1] < count2):
                raise ValueError(f"skip pair {item!r} is outside the {count} x {count2} pattern")
            item = item[0] * count2 + item[1]
        if not isinstance(item, int) or not 0 < item < count * count2:
            raise ValueError(f"skip index {item!r} must be 1..{count * count2 - 1} (0 is the seed)")
        out.append(item)
    if not out or len(set(out)) != len(out):
        raise ValueError("skip needs distinct instances")
    return sorted(out)


def _skip_pattern(model, feature, skip):
    if skip is not None:
        from System import Array, Int32
        feature = _check(feature, "pattern")
        modify_feature(model, feature, lambda data: setattr(data, "SkippedItemArray", Array[Int32](skip)))
        stored = sorted(feature.GetDefinition().SkippedItemArray or [])
        if stored != skip:
            raise FeatureError(f"pattern kept skipped instances {stored}, not {skip}", what="pattern skip")
    return _check(feature, "pattern")


def linear_pattern(model, features, direction, count, spacing, reverse=False, geometry=False,
                   *, direction2=None, count2=1, spacing2=0., reverse2=False, seed_only2=False, skip=None):
    """One or two direction feature pattern; counts include the seed.
    reverse/reverse2 flip each direction (direction 2 follows its edge's direction, often the
    opposite of what one expects). skip lists instances to leave out: (i, j) pairs (i along
    direction 1, j along direction 2, (0, 0) the seed) or native indices i * count2 + j."""
    if not isinstance(count, int) or count < (1 if direction2 is not None else 2) or not (spacing > 0):
        raise ValueError("linear pattern needs count >= 2 (1 with direction2) and positive spacing (a zero spacing stacks the "
                         "copies on the seed, which SOLIDWORKS accepts silently)")
    if direction2 is None and (count2 != 1 or spacing2 or reverse2 or seed_only2):
        raise ValueError("second direction options require direction2")
    if direction2 is not None and (not isinstance(count2, int) or count2 < 2 or spacing2 <= 0):
        raise ValueError("second direction requires count2 >= 2 and positive spacing2")
    if skip is not None and seed_only2:
        raise ValueError("skip with seed_only2 is not supported (its instance numbering is not verified)")
    skip = _skip_indices(skip, count, count2)
    doc = model.doc
    features = _as_list(features)
    _marked(doc, direction, 1, False)
    if direction2 is not None:
        _marked(doc, direction2, 2)
    _marked(doc, features, 4)
    feature = _check(doc.FeatureManager.FeatureLinearPattern5(
        count, spacing, count2, spacing2, reverse, reverse2, "", "", geometry, False,
        False, False, True, True, False, False, False, False, 0, 0, seed_only2, False),
        "linear pattern")
    return _skip_pattern(model, feature, skip)


def circular_pattern(model, features, axis, count, angle=None, reverse=False, geometry=False, *, equal_spacing=True,
                     count2=None, angle2=None, equal_spacing2=True, symmetric=False, skip=None):
    """Pattern over total angle, or incremental angle if equal_spacing=False; counts include the seed.
    count2/angle2 add a second direction (the opposite way round; angle2 total, or incremental with
    equal_spacing2=False). symmetric=True mirrors the first direction instead (SOLIDWORKS copies its
    count and spacing). skip lists first-direction instances (1..count-1; direction 2 instances
    cannot be skipped natively)."""
    import math
    if not isinstance(count, int) or count < 2:
        raise ValueError("circular pattern needs count >= 2")
    if not equal_spacing and angle is None:
        raise ValueError("incremental spacing requires an explicit angle")
    if symmetric and (count2 is not None or angle2 is not None or not equal_spacing2):
        raise ValueError("symmetric mirrors the first direction; it takes no count2/angle2/equal_spacing2")
    if (count2 is None) != (angle2 is None) or (count2 is not None and (not isinstance(count2, int) or count2 < 2 or angle2 <= 0)):
        raise ValueError("second direction requires count2 >= 2 and positive angle2")
    if count2 is None and not equal_spacing2:
        raise ValueError("equal_spacing2 requires second direction")
    skip = _skip_indices(skip, count)
    doc = model.doc
    features = _as_list(features)
    if not features or _select(doc, [axis], mark=1) != 1 or _select(doc, features, append=True, mark=4) != len(features):
        doc.ClearSelection2(True)
        raise FeatureError("circular pattern: selection failed")
    second = count2 is not None or symmetric
    total = 2 * math.pi if angle is None else angle
    if symmetric:      # a full mirror only when direction 2 repeats direction 1's settings (verified)
        number2, angle2, equal_spacing2 = count, total, equal_spacing
    else:              # natively an incremental second direction counts instances beside the seed
        number2 = 0 if count2 is None else count2 if equal_spacing2 else count2 - 1
    feature = _check(doc.FeatureManager.FeatureCircularPattern5(
        count, total, reverse, "", geometry,
        equal_spacing, False, False, second, symmetric,
        number2, angle2 or 0., "", equal_spacing2 if second else False), "circular pattern")
    return _skip_pattern(model, feature, skip)


CURVE_ALIGNMENTS = {"tangent": _c.swCurveDrivenPatternAlignment_e.swCurvePatternTangentToCurve,
                    "seed": _c.swCurveDrivenPatternAlignment_e.swCurvePatternAlignToSeed}
CURVE_METHODS = {"transform": _c.swCurveDrivenPatternCurveMethod_e.swCurvePatternTransformCurve,
                 "offset": _c.swCurveDrivenPatternCurveMethod_e.swCurvePatternOffsetCurve}


def _pattern_made(model, feature, what, seeds=None, copies=None):
    """The pattern feature. SOLIDWORKS keeps a pattern whose copies fell off the body (or past the
    curve's end) silently: one with no geometry, or with fewer faces than `copies` copies of the
    `seeds` features would have, is removed and raises FeatureError."""
    feature = _check(feature, what)
    faces = feature.GetFaceCount()
    per = sum(f.GetFaceCount() for f in seeds) if seeds and copies else 0
    if not faces or (per and faces < per * copies):
        _delete_feature(model.doc, feature)
        made = f"about {faces // per} of {copies}" if faces else "no"
        raise FeatureError(f"{what} made {made} copies (do they all land on the body"
                           f"{' and the curve' if what == 'curve pattern' else ''}?)", what=what)
    return feature


def curve_pattern(model, features, curve, count, spacing=None, *, reverse=False, geometry=False,
                  alignment="tangent", method="transform"):
    """Pattern features along a curve: an edge, a sketch segment or a sketch (one chain). count
    includes the seed; spacing: distance between instances (m), or None to space `count` instances
    equally from the seed to the curve's end (round a closed curve). reverse runs the other way along the curve. alignment: 'tangent'
    (each copy turns with the curve) or 'seed' (copies keep the seed's orientation); method:
    'transform' (copies follow the curve moved to the seed) or 'offset' (they keep the seed's
    distance from the curve)."""
    if not isinstance(count, int) or count < 2:
        raise ValueError("curve pattern needs count >= 2")
    if spacing is not None and (not math.isfinite(spacing) or spacing <= 0):
        raise ValueError("spacing must be positive (or None for equal spacing over the curve)")
    if alignment not in CURVE_ALIGNMENTS:
        raise ValueError(f"unknown alignment {alignment!r} (use {', '.join(CURVE_ALIGNMENTS)})")
    if method not in CURVE_METHODS:
        raise ValueError(f"unknown curve method {method!r} (use {', '.join(CURVE_METHODS)})")
    features = _as_list(features)
    if not features or any(f is None for f in features):
        raise ValueError("give the features to pattern")
    doc = model.doc
    _marked(doc, features, 4, False)
    _marked(doc, curve, 1)
    fm = doc.FeatureManager
    data = fm.CreateDefinition(_c.swFeatureNameID_e.swFmCurvePattern)
    data.D1InstanceCount = count
    data.D1IsEqualSpaced = spacing is None
    if spacing is not None:
        data.D1Spacing = float(spacing)
    data.D1ReverseDirection = bool(reverse)
    data.D1AlignmentMethod = CURVE_ALIGNMENTS[alignment]
    data.D1CurveMethod = CURVE_METHODS[method]
    data.GeometryPattern = bool(geometry)
    feature = fm.CreateFeature(data)
    doc.ClearSelection2(True)
    return _pattern_made(model, feature, "curve pattern", features, count - 1)


FILL_LAYOUTS = {"circular": 0, "square": 1, "polygon": 2, "perforated": 3}
# seed-cut shape -> (CreateSeedCutType, FillPatternFeatureData property of its size). All four set
# one stored size, the shape's circumradius: circle diameter, square side, diamond diagonal,
# polygon outer (corner) radius.
FILL_SEED_CUTS = {"circle": (1, "Diameter"), "square": (2, "Dimension"), "diamond": (3, "Diagonal"),
                  "polygon": (4, "OuterRadius")}


def fill_pattern(model, features, boundary, direction, spacing, *, margin=0., loop_spacing=None,
                 geometry=False, layout: Literal["square", "circular", "polygon", "perforated"] = "square",
                 sides: int = 6, stagger: float | None = None, count: int | None = None,
                 seed_cut: tuple | None = None, seed_rotation: float = 0.):
    """Fill pattern of existing features (or of a seed cut) inside a planar face, oriented by a
    linear edge.

    layout: 'square' (rows `loop_spacing` apart, copies `spacing` apart along each row),
    'circular' (rings `loop_spacing` apart round the seed, copies about `spacing` apart on each
    ring), 'polygon' (rings shaped as regular `sides`-gons round the seed) or 'perforated'
    (staggered rows: each copy's neighbours in the next row are `spacing` away at +-`stagger`
    radians from the direction, default 60 degrees, so copies in a row are
    2 spacing cos(stagger) apart). All distances are metres; loop_spacing
    defaults to spacing. The seed is retained; SOLIDWORKS determines the instance count from the
    boundary, seed position, spacing and margin (copies within `margin` of the boundary are left
    out).

    count: instances per loop instead of the target spacing (circular, square and polygon
    layouts; the innermost loop round the seed gets `count` copies, outer loops are spaced to
    match). seed_cut: (shape, size) cuts a new seed through the boundary's body instead of copying
    features (features=None), placed by SOLIDWORKS at the boundary face's centre: ('circle',
    diameter), ('square', side), ('diamond', diagonal) or ('polygon', corner radius) with `sides`
    sides (the polygon layout's own `sides`, one native setting); seed_rotation turns the shape
    (radians). SOLIDWORKS's FeatureFillPattern and CreateFeature drop the spacing type and every
    seed size, and its spacing-type flag is the inverse of swPatternLayoutSpacingType_e (0 is
    instances per loop), so these are applied to the made feature through ModifyDefinition.
    """
    features = [] if features is None else _as_list(features)
    if seed_cut is None and (not features or any(f is None for f in features)):
        raise ValueError("give the features to pattern (or a seed_cut)")
    if seed_cut is not None:
        if features:
            raise ValueError("a seed cut replaces the features: give features=None")
        if (not isinstance(seed_cut, tuple) or len(seed_cut) != 2 or seed_cut[0] not in FILL_SEED_CUTS
                or not isinstance(seed_cut[1], (int, float)) or not math.isfinite(seed_cut[1])
                or seed_cut[1] <= 0):
            raise ValueError(f"seed_cut is (shape, size > 0) with shape one of {', '.join(FILL_SEED_CUTS)}")
        if seed_cut[0] == "polygon" and (not isinstance(sides, int) or sides < 3):
            raise ValueError("a polygon seed cut needs sides >= 3")
    if not math.isfinite(seed_rotation):
        raise ValueError("seed_rotation must be finite")
    if seed_rotation and (seed_cut is None or seed_cut[0] == "circle"):
        raise ValueError("seed_rotation turns a square, diamond or polygon seed cut")
    if count is not None:
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("count (instances per loop) must be an int >= 1")
        if layout == "perforated":
            raise ValueError("the perforated layout has no instance count (SOLIDWORKS ignores it)")
    if boundary is None or direction is None:
        raise ValueError("give a planar boundary face and a direction edge")
    if layout not in FILL_LAYOUTS:
        raise ValueError(f"unknown fill layout {layout!r} (use {', '.join(FILL_LAYOUTS)})")
    if not math.isfinite(spacing) or spacing <= 0:
        raise ValueError("spacing must be positive")
    if not math.isfinite(margin) or margin < 0:
        raise ValueError("margin must be nonnegative")
    loop_spacing = spacing if loop_spacing is None else loop_spacing
    if not math.isfinite(loop_spacing) or loop_spacing <= 0:
        raise ValueError("loop_spacing must be positive")
    if layout == "polygon" and (not isinstance(sides, int) or sides < 3):
        raise ValueError("a polygon layout needs sides >= 3")
    if stagger is not None and (layout != "perforated" or not 0 < stagger < math.pi):
        raise ValueError("stagger is for the perforated layout, between 0 and 180 degrees (radians)")
    if "IFace2" not in boundary.interfaces or not boundary.GetSurface().IsPlane():
        raise ValueError("fill pattern boundary must be a planar face")
    if "IEdge" not in direction.interfaces or not direction.GetCurve().IsLine():
        raise ValueError("fill pattern direction must be a straight edge")
    doc = model.doc
    seed_type = FILL_SEED_CUTS[seed_cut[0]][0] if seed_cut else 0
    try:
        if features:
            _marked(doc, features, 4, False)
            _marked(doc, boundary, 16384)
        else:
            _marked(doc, boundary, 16384, False)
        _marked(doc, direction, 1)
        # FeatureFillPattern rather than CreateFeature(FillPatternFeatureData): the feature data
        # drops PatternLayoutPolygonSides (B55). The seed-cut type is honoured, its size is not.
        feature = doc.FeatureManager.FeatureFillPattern(
            FILL_LAYOUTS[layout], 0, float(spacing), float(math.radians(60) if stagger is None else stagger),
            float(margin), float(loop_spacing), 0, int(sides), 1 if seed_type else 0, seed_type,
            0., 0., 0., 0., 0, 0., 0., False, bool(geometry))
    finally:
        doc.ClearSelection2(True)
    feature = _pattern_made(model, feature, "fill pattern")
    if count is None and seed_cut is None:
        return feature

    # Not modify_feature: AccessSelections returns False for fill patterns, and the commit needs no
    # selection access.
    try:
        data = _check(feature.GetDefinition(), "fill pattern definition")
        if count is not None:
            data.LayoutSpacingType = 0   # native 0 = instances per loop (the enum's TargetSpacing)
            data.NoOfInstances = count
        if seed_cut is not None:
            setattr(data, FILL_SEED_CUTS[seed_cut[0]][1], float(seed_cut[1]))
            if seed_rotation:
                data.Rotation = float(seed_rotation)
        if not feature.ModifyDefinition(data, doc, None):
            raise FeatureError("fill pattern: SOLIDWORKS refused the count or seed size", what="fill pattern")
    except Exception:
        _delete_feature(doc, feature)
        doc.ForceRebuild3(False)
        raise
    return _pattern_made(model, feature, "fill pattern")


def sketch_pattern(model, features, sketch, *, centroid=True, geometry=False):
    """Pattern features to the sketch points of a sketch: each copy's reference point lands on one. Reference point: the seed's centroid (centroid=True) or the
    seed sketch's selected point (False). A sketch point on the seed's own reference makes no extra
    copy."""
    features = _as_list(features)
    if not features or any(f is None for f in features):
        raise ValueError("give the features to pattern")
    if isinstance(sketch, Sketch):
        if sketch.feature is None:
            raise ValueError("close the sketch before patterning to it")
        sketch = sketch.feature
    if sketch is None:
        raise ValueError("give the sketch whose points the copies go to")
    doc = model.doc
    _marked(doc, features, 4, False)
    _marked(doc, sketch, 64)
    feature = doc.FeatureManager.FeatureSketchDrivenPattern(bool(centroid), bool(geometry))
    doc.ClearSelection2(True)
    return _pattern_made(model, feature, "sketch pattern")


def table_pattern(model, features, points, coordinate_system, *, centroid=True, geometry=False):
    """Pattern features to a table of points: (x, y, z) in metres in `coordinate_system`'s axes, the
    positions of each copy's reference point (the seed's centroid with centroid=True). The seed
    stays where it is and is not listed."""
    pts = [tuple(p) for p in _as_list(points)] if not isinstance(points, tuple) else [points]
    if not pts:
        raise ValueError("give the points of the copies")
    for p in pts:
        if len(p) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in p):
            raise ValueError(f"table point {p!r} must be (x, y, z) in metres")
    if len(set(pts)) != len(pts):
        raise ValueError("table points must be distinct")
    if coordinate_system is None:
        raise ValueError("give the coordinate system the points are in")
    features = _as_list(features)
    if not features or any(f is None for f in features):
        raise ValueError("give the features to pattern")
    doc = model.doc
    _marked(doc, features, 4, False)
    _marked(doc, coordinate_system, 16)
    fm = doc.FeatureManager
    data = fm.CreateDefinition(_c.swFeatureNameID_e.swFmTablePattern)
    data.GeometryPattern = bool(geometry)
    data.UseCentroid = bool(centroid)
    data.PointArray = [float(v) for p in pts for v in p]
    feature = fm.CreateFeature(data)
    doc.ClearSelection2(True)
    return _pattern_made(model, feature, "table pattern", features, len(pts))


def face_fillet(model, first, second, radius=None, *, center=None, propagate=True):
    """Face fillet between two face sets, or full-round with a center face set.

    Full-round derives radius from the geometry and excludes radius.
    """
    from swpy.com import dispatch_array
    if center is None and (radius is None or radius <= 0):
        raise ValueError("face fillet requires positive radius")
    if center is not None and radius is not None:
        raise ValueError("full round determines its own radius")
    groups = [_as_list(first), _as_list(second)] if center is None else [
        _as_list(first), _as_list(center), _as_list(second)]
    if any(not group or any("IFace2" not in getattr(f,"interfaces",()) for f in group) for group in groups):
        raise ValueError("face fillet requires nonempty face sets")
    doc = model.doc
    doc.ClearSelection2(True)
    fm = doc.FeatureManager
    data = _check(fm.CreateDefinition(_c.swFeatureNameID_e.swFmFillet), "face fillet definition")
    data.Initialize(2 if center is None else 3)
    for i, group in enumerate(groups, 1):
        data.SetFaces(i,dispatch_array(group))
    if center is None:
        data.DefaultRadius = radius
    data.PropagateToTangentFaces = propagate
    return _check(fm.CreateFeature(data), "face fillet")


def variable_fillet(model, edge, start_radius, end_radius, *, middle_radius, view="*Isometric"):
    """Variable-radius fillet on one straight edge with a midpoint control.

    End radii correspond to GetStartVertex/GetEndVertex order; all radii
    are metres. Native POINTREF selection needs an unambiguous view.
    """
    import math
    from System import Array, Double
    if any(not math.isfinite(r) or r<=0 for r in (start_radius,end_radius,middle_radius)):
        raise ValueError("positive finite fillet radii required")
    if "IEdge" not in getattr(edge,"interfaces",()) or not edge.GetCurve().IsLine():
        raise ValueError("variable_fillet currently requires one straight edge")
    p,q=edge.GetStartVertex(),edge.GetEndVertex()
    if p is None or q is None:
        raise ValueError("variable fillet requires two endpoints")
    mid=tuple((x+y)/2 for x,y in zip(p.GetPoint(),q.GetPoint()))
    doc=model.doc
    try:
        if view is not None:
            doc.ShowNamedView2(view,7 if view=="*Isometric" else -1)
            doc.ViewZoomtofit2()
        _marked(doc,edge,1,False)
        if not doc.Extension.SelectByID2("Unknown","POINTREF",*mid,True,256,None,0):
            raise FeatureError("variable fillet midpoint selection failed")
        sm=doc.SelectionManager
        if (sm.GetSelectedObjectCount2(1)!=1 or sm.GetSelectedObject6(1,1)!=edge
                or sm.GetSelectedObjectCount2(256)!=1 or sm.GetSelectedObjectType3(1,256)!=41
                or math.dist(sm.GetSelectionPoint2(1,256),mid)>1e-8):
            raise FeatureError("variable fillet midpoint selection mismatch")
        return _check(doc.FeatureManager.FeatureFillet3(
            7,0.,0.,0.,1,0,0,Array[Double]([start_radius,end_radius]),
            None,None,None,Array[Double]([middle_radius]),None,None),"variable fillet")
    finally:
        doc.ClearSelection2(True)


def fillet(model, items, radius, *, propagate=True, distance2=None, distance2_face=None,
           conic_rho=None, conic_radius=None, curvature_continuous=False):
    """Constant radius, or one constant radius per selected edge (metres).

    distance2 makes an asymmetric fillet: radius is measured on one face of each edge,
    distance2 on the other. SOLIDWORKS puts distance2 on GetTwoAdjacentFaces2()[0];
    distance2_face names the face that gets it (every edge must border it). The profile is
    circular (elliptical when asymmetric), a conic with conic_rho (0.05..0.95, 0.5 is a
    parabola) or conic_radius (curvature radius at the shoulder), or curvature continuous.
    The profile options need one radius for every edge.
    """
    import math
    o = _c.swFeatureFilletOptions_e
    items = _as_list(items)
    uniform = isinstance(radius, (int, float))
    if uniform:
        if not math.isfinite(radius) or radius <= 0:
            raise ValueError("radius must be positive")
    else:
        values = list(radius)
        if len(values) != len(items) or not values or any(not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("one positive radius per selected edge required")
        if any("IEdge" not in getattr(e, "interfaces", ()) for e in items):
            raise ValueError("multiple radii require edge selections")
    profile = [n for n, v in (("distance2", distance2), ("conic_rho", conic_rho),
                              ("conic_radius", conic_radius)) if v is not None]
    if curvature_continuous:
        profile.append("curvature_continuous")
    if profile and not uniform:   # per-edge arrays drop the second distance and the conic (verified)
        raise ValueError(f"{', '.join(profile)} need one radius for all edges")
    if distance2 is not None and (not math.isfinite(distance2) or distance2 <= 0):
        raise ValueError("distance2 must be positive")
    if distance2_face is not None and distance2 is None:
        raise ValueError("distance2_face needs distance2")
    if conic_rho is not None and conic_radius is not None:
        raise ValueError("give conic_rho or conic_radius, not both")
    if conic_rho is not None and not .05 <= conic_rho <= .95:   # SOLIDWORKS clamps silently
        raise ValueError("conic_rho must be within 0.05..0.95")
    if conic_radius is not None and (not math.isfinite(conic_radius) or conic_radius <= 0):
        raise ValueError("conic_radius must be positive")
    if curvature_continuous and (conic_rho is not None or conic_radius is not None):
        raise ValueError("curvature_continuous is a profile of its own: no conic")
    r1, r2 = (radius, distance2 or 0.) if uniform else (values[0], 0.)
    if distance2_face is not None:
        if any("IEdge" not in getattr(e, "interfaces", ()) for e in items):
            raise ValueError("distance2_face needs edge selections")
        sides = {_face_index(e, distance2_face) for e in items}
        if None in sides:
            raise ValueError("distance2_face must border every selected edge")
        if len(sides) > 1:
            raise ValueError("distance2_face is the first face of some edges and the second of others; "
                             "fillet them separately")
        if sides == {1}:
            r1, r2 = r2, r1
    doc = model.doc
    _marked(doc, items, 0, False)
    if uniform:
        options, radii = o.swFeatureFilletUniformRadius, None
    else:
        from System import Array, Double
        options, radii = 0, Array[Double](values)
    options |= ((o.swFeatureFilletPropagate if propagate else 0)
                | (o.swFeatureFilletAsymmetric if distance2 is not None else 0)
                | (o.swFeatureFilletCurvatureContinuous if curvature_continuous else 0))
    t = _c.swFeatureFilletProfileType_e
    conic, rho = ((t.swFeatureFilletConicRho, conic_rho) if conic_rho is not None else
                  (t.swFeatureFilletConicRadius, conic_radius) if conic_radius is not None else
                  (t.swFeatureFilletCircular, 0.))
    feature = doc.FeatureManager.FeatureFillet3(
        options, r1, r2, float(rho), _c.swFeatureFilletType_e.swFeatureFilletType_Simple, 0, conic,
        radii, None, None, None, None, None, None)
    return _check(feature, "fillet", "radius too large for the selected edges?")


def _face_index(edge, face):
    """0 or 1: the position of face in edge.GetTwoAdjacentFaces2(), None if it is not there."""
    faces = list(edge.GetTwoAdjacentFaces2() or ())
    for i, f in enumerate(faces):
        if f is not None and f == face:
            return i
    return None


def chamfer(model, items, distance, angle=None, *, distance2=None, distance3=None, distance_face=None,
            propagate=True):
    """Chamfer edges (angle-distance, 45 degrees by default, or two distances) or vertices (SI).

    Edges: distance is measured on one face of each edge and the other leg follows from angle
    (distance * tan(angle)), or is distance2 with distance2=. distance_face picks the face that takes
    distance (it must border every edge on the same side); by default it is the second face of
    edge.GetTwoAdjacentFaces2(). propagate continues along tangent edges.
    Vertices: distance, distance2 and distance3 go along the vertex's edges in
    vertex.GetEdges() order (distance2/distance3 default to distance).
    A chamfer larger than the faces is not refused: SOLIDWORKS cuts the plane through the body.
    """
    import math
    items = _as_list(items)
    if not items:
        raise ValueError("chamfer needs edges or vertices")
    vertices = ["IVertex" in getattr(x, "interfaces", ()) for x in items]
    if any(vertices) and not all(vertices):
        raise ValueError("chamfer edges and vertices separately")
    if not math.isfinite(distance) or distance <= 0 or any(
            d is not None and (not math.isfinite(d) or d <= 0) for d in (distance2, distance3)):
        raise ValueError("chamfer distances must be positive")
    if all(vertices):
        if angle is not None or distance_face is not None:
            raise ValueError("a vertex chamfer takes distances only (no angle or distance_face)")
    else:
        if distance3 is not None:
            raise ValueError("distance3 is for vertex chamfers")
        if angle is not None and distance2 is not None:
            raise ValueError("specify angle or distance2, not both")
        if angle is not None and not 0 < angle < math.pi / 2:
            raise ValueError("chamfer angle must be between 0 and 90 degrees (exclusive)")
    flip = False
    d1, d2 = distance, distance2
    if distance_face is not None:
        sides = {_face_index(e, distance_face) for e in items}
        if None in sides:
            raise ValueError("distance_face must border every selected edge")
        if len(sides) > 1:
            raise ValueError("distance_face is the first face of some edges and the second of others; "
                             "chamfer them separately")
        if sides == {0}:      # distance goes on the second face by default (verified)
            if d2 is None:
                flip = True   # angle-distance: FlipDirection moves the distance (verified)
            else:
                d1, d2 = d2, d1   # FlipDirection has no effect on distance-distance (verified)
    O, T = _c.swFeatureChamferOption_e, _c.swChamferType_e
    options = (O.swFeatureChamferTangentPropagation if propagate else 0) | (O.swFeatureChamferFlipDirection if flip else 0)
    doc = model.doc
    _marked(doc, items, 0, False)
    if all(vertices):
        feature = doc.FeatureManager.InsertFeatureChamfer(
            options, T.swChamferVertex, 0., 0., 0., distance,
            distance2 if distance2 is not None else distance, distance3 if distance3 is not None else distance)
    else:
        feature = doc.FeatureManager.InsertFeatureChamfer(
            options, T.swChamferDistanceDistance if d2 is not None else T.swChamferAngleDistance,
            d1, 0. if d2 is not None else angle if angle is not None else math.pi / 4, d2 or 0., 0, 0, 0)
    return _check(feature, "chamfer", "distance too large for the selected edges?")


def dome(model, faces, height, *, reverse=False, elliptical=False):
    """Dome on planar or curved faces: `height` m (the distance of the top above the face; for a
    circular face and elliptical=False the dome is a spherical cap), reverse=True makes it a
    dent, elliptical=True an elliptical surface (on circular / elliptical faces). The volume must
    grow (or shrink when reversed). Returns the Dome feature."""
    import math
    if not math.isfinite(height) or height <= 0:
        raise ValueError("dome height must be positive")
    items = _as_list(faces)
    if not items or any("IFace2" not in getattr(f, "interfaces", ()) for f in items):
        raise ValueError("dome requires face references")
    doc = model.doc
    before = doc.FeatureByPositionReverse(0)
    doc.ClearSelection2(True)
    volume = model.mass_properties()["volume"]
    try:
        if _select(doc, items, mark=1) != len(items):
            raise FeatureError("dome: face selection failed")
        doc.InsertDome(float(height), bool(reverse), bool(elliptical))
    finally:
        doc.ClearSelection2(True)
    feature = doc.FeatureByPositionReverse(0)
    if feature is None or feature == before or feature.GetTypeName2() != "Dome":
        raise FeatureError("dome failed: the faces need a boundary SOLIDWORKS can dome over", what="dome")
    _check(feature, "dome")
    from swpy._interop import sldworks
    data = sldworks.IDomeFeatureData2(feature.GetDefinition())
    if abs(data.Height - height) > 1e-9 or bool(data.Elliptical) != bool(elliptical):
        raise FeatureError(f"dome reads back height {data.Height}, elliptical {data.Elliptical}")
    change = model.mass_properties()["volume"] - volume
    if (change <= 0) != bool(reverse):
        raise FeatureError(f"dome changed the volume by {change} m^3 "
                           f"({'expected a loss' if reverse else 'expected a gain'})")
    return feature


def shell(model, faces, thickness, outward=False, *, alternate=None):
    """Shell with optional ordered (face, thickness) pairs; lengths in metres."""
    import math
    if not math.isfinite(thickness) or thickness <= 0:
        raise ValueError("shell thickness must be positive")
    doc = model.doc
    before = doc.FeatureByPositionReverse(0)
    items = _as_list(faces)
    pairs = [] if alternate is None else list(alternate)
    extra = [f for f,t in pairs]
    if any(not math.isfinite(t) or t<=0 for f,t in pairs):
        raise ValueError("alternate thicknesses must be positive and finite")
    if any("IFace2" not in getattr(f,"interfaces",()) for f in items+extra):
        raise ValueError("shell requires face references")
    if any(f==q for i,f in enumerate(items+extra) for q in (items+extra)[:i]):
        raise ValueError("shell faces must be distinct")
    try:
        if _select(doc,items,mark=1 if pairs else 0)!=len(items):
            raise FeatureError("shell: face selection failed")
        if pairs:
            _marked(doc,extra,2)
            for f,t in pairs:
                doc.InsertFeatureShellAddThickness(t)
        doc.InsertFeatureShell(thickness, outward)
        feature = doc.FeatureByPositionReverse(0)
        if feature is None or feature == before or feature.GetTypeName2() != "Shell":
            raise FeatureError("shell failed: thickness too large for the part?", what="shell")
        return _check(feature, "shell")
    finally:
        doc.ClearSelection2(True)


def edit_shell(model, feature, *, thickness=None, alternate=None):
    """Change an existing shell's wall thickness and/or its other-thickness faces' thicknesses.

    alternate: the new thicknesses, one per other-thickness face, in the order the faces were
    given to shell(alternate=...). Faces cannot be added or removed here (B54: an added face
    gets thickness 0 and no index sets it; clearing the faces crashes SOLIDWORKS): recreate the
    shell instead."""
    import math
    if isinstance(feature, str):
        feature = _check(model.doc.FeatureByName(feature), "feature by name")
    if feature.GetTypeName2() != "Shell":
        raise ValueError("edit_shell needs a Shell feature")
    values = ([] if thickness is None else [thickness]) + list(alternate or [])
    if not values:
        raise ValueError("nothing to change: give thickness and/or alternate")
    if any(not math.isfinite(t) or t <= 0 for t in values):
        raise ValueError("shell thicknesses must be positive and finite")
    count = feature.GetDefinition().GetMultipleThicknessFacesCount()
    if alternate is not None and len(alternate) != count:
        raise ValueError(f"the shell has {count} other-thickness face(s); give that many thicknesses")
    def edit(d):
        if thickness is not None:
            d.Thickness = thickness
        for i, t in enumerate(alternate or []):
            d.SetMultipleThicknessAtIndex(i, t)
    return modify_feature(model, feature, edit)


def split_body(model, tools):
    """Native parametric Split, retaining every resulting body in this part.

    Accepts cutting references (e.g. a plane). No external part files are
    created or consumed. Preview bodies are transient native objects.
    """
    from System import Array, Double, String
    from swpy.com import dispatch_array
    from swpy._host import _sw
    doc=model.doc
    fm=doc.FeatureManager
    try:
        _marked(doc,tools,0,False)
        bodies=fm.PreSplitBody2()
        if not bodies:
            raise FeatureError("split body produced no preview bodies")
        mu=_sw.GetMathUtility()
        origins=dispatch_array([mu.CreatePoint(Array[Double]([0.,0.,0.])) for q in bodies])
        return _check(fm.PostSplitBody2(dispatch_array(bodies),False,origins,
                                      Array[String]([""]*len(bodies)),""),"split body")
    finally:
        doc.ClearSelection2(True)


def simple_hole(model, face, point, diameter, depth=None):
    """Native SketchHole on a planar face, at an exact model-space point.

    All lengths are metres. depth=None cuts through all, otherwise blind.
    The hole cuts inward from the selected face. Not a Hole Wizard hole.
    """
    import math
    from swpy.geometry import contains_point
    point = tuple(point)
    if len(point) != 3 or not all(math.isfinite(x) for x in point):
        raise ValueError("hole location must be finite XYZ")
    if not math.isfinite(diameter) or diameter <= 0 or (
            depth is not None and (not math.isfinite(depth) or depth <= 0)):
        raise ValueError("positive finite hole diameter and depth required")
    if "IFace2" not in getattr(face,"interfaces",()) or not face.GetSurface().IsPlane():
        raise ValueError("simple hole requires a planar face")
    if not contains_point(face,point):
        raise ValueError("hole location must lie on the selected finite face")
    doc=model.doc
    doc.ClearSelection2(True)
    try:
        data=doc.SelectionManager.CreateSelectData()
        data.X,data.Y,data.Z=point
        if not face.Select4(False,data):
            raise FeatureError("simple hole face selection failed")
        feature=doc.FeatureManager.SimpleHole2(
            diameter,True,False,False,1 if depth is None else 0,0,
            depth or 0.,0.,False,False,False,False,0.,0.,
            False,False,False,False,True,True,False,True,False)
        return _check(feature,"simple hole")
    finally:
        doc.ClearSelection2(True)


def problems(model, rebuild=True):
    """Features with rebuild errors or warnings, as SOLIDWORKS' What's Wrong list:
    [{"feature", "type", "code", "error", "warning", "messages"}]. rebuild=True rebuilds everything
    first (the messages are those of that rebuild); an empty list means a clean model."""
    doc = model.doc
    native_messages()
    if rebuild:
        doc.ForceRebuild3(False)
    texts = native_messages()
    ok, features, codes, warnings = doc.Extension.GetWhatsWrong()
    out = []
    for feature, code, warning in zip(features or [], codes or [], warnings or []):
        name = feature.Name
        mine = _reasons([t for t in texts if t[0].startswith(name + ":")])
        out.append({"feature": name, "type": feature.GetTypeName2(), "code": code,
                    "error": (_c.swFeatureError_e.name(code) or "").replace("swFeatureError", ""),
                    "warning": bool(warning),
                    "messages": [re.sub(r"^Warning: ", "", m) for m in mine]})
    return out


def _diagnose_module(namespace):
    for name, fn in list(namespace.items()):
        if (inspect.isfunction(fn) and not name.startswith("_") and fn.__module__ == namespace["__name__"]
                and not getattr(fn, "__wrapped_diagnosed__", False)
                and next(iter(inspect.signature(fn).parameters), None) == "model"):
            namespace[name] = diagnosed(fn)


_diagnose_module(globals())
