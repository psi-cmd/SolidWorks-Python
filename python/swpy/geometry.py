"""Direct native B-Rep construction (metres), independent of sketch/feature workflows."""
import math
from typing import Literal
from swpy import swconst as _c
from swpy.build import FeatureError, _check


def _modeler(app):
    return app.GetModeler()


def _doubles(values):
    from System import Array, Double
    return Array[Double]([float(v) for v in values])


def _unit(vector):
    values = tuple(vector)
    length = math.sqrt(sum(x*x for x in values))
    if len(values) != 3 or not math.isfinite(length) or not length:
        raise ValueError("nonzero 3D vector required")
    return tuple(x/length for x in values)


def box(app, base_center: tuple[float, float, float],
        size: tuple[float, float, float], *, axis=(0., 0., 1.)) -> "IBody2":
    """Temporary box, width/length/height in metres, extending along axis from base centre."""
    if len(size) != 3 or any(x <= 0 for x in size):
        raise ValueError("box requires positive width, length, height")
    return _check(_modeler(app).CreateBodyFromBox3(_doubles((*base_center, *_unit(axis), *size))), "box")


def cylinder(app, base_center: tuple[float, float, float], radius: float, height: float, *,
             axis=(0., 0., 1.)) -> "IBody2":
    """Temporary cylinder along axis from base centre (SI); zero height creates a sheet."""
    if radius <= 0 or height < 0:
        raise ValueError("positive radius and nonnegative height required")
    return _check(_modeler(app).CreateBodyFromCyl(
        _doubles((*base_center, *_unit(axis), radius, height))), "cylinder")


def cone(app, base_center: tuple[float, float, float], radius: float,
         height: float, *, top_radius: float = 0., axis=(0., 0., 1.)) -> "IBody2":
    """Temporary cone or frustum from base centre along axis (SI)."""
    if radius <= 0 or height <= 0 or top_radius < 0:
        raise ValueError("positive base radius/height and nonnegative top radius required")
    return _check(_modeler(app).CreateBodyFromCone(
        _doubles((*base_center, *_unit(axis), radius, top_radius, height))), "cone")


def line(app, origin: tuple[float, float, float], direction: tuple[float, float, float]):
    """Unbounded native line in model space (m); trim before finite intersection."""
    return _check(_modeler(app).CreateLine(_doubles(origin), _doubles(_unit(direction))), "line")


def arc(app, center, radius: float, start, end, *, axis=(0., 0., 1.)):
    """Trimmed native arc; centre/start/end are model-space points (m), axis orients arc."""
    if tuple(start) == tuple(end):
        raise ValueError("arc requires distinct endpoints")
    curve = _check(_modeler(app).CreateArc(_doubles(center), _doubles(_unit(axis)), radius,
                                          _doubles(start), _doubles(end)), "arc")
    return _check(curve.CreateTrimmedCurve2(*start, *end), "trim arc")


def ellipse(app, center, major_radius: float, minor_radius: float, *,
            major_axis=(1., 0., 0.), minor_axis=(0., 1., 0.)):
    """Native ellipse with radii in metres and two perpendicular axis vectors."""
    return _check(_modeler(app).CreateEllipse(_doubles(center), major_radius, minor_radius,
                                             _doubles(_unit(major_axis)), _doubles(_unit(minor_axis))), "ellipse")


def plane(app, origin, normal=(0., 0., 1.), *, reference=(1., 0., 0.)):
    """Untrimmed plane; reference defines the first parametric direction."""
    return _check(_modeler(app).CreatePlanarSurface2(_doubles(origin), _doubles(_unit(normal)),
                                                     _doubles(_unit(reference))), "plane")


def cylindrical_surface(app, center, radius: float, *, axis=(0., 0., 1.), reference=(1., 0., 0.)):
    """Untrimmed cylindrical surface (SI)."""
    return _check(_modeler(app).CreateCylindricalSurface2(
        _doubles(center), _doubles(_unit(axis)), _doubles(_unit(reference)), radius), "cylindrical surface")


def conical_surface(app, center, radius: float, semi_angle: float, *,
                    axis=(0., 0., 1.), reference=(1., 0., 0.)):
    """Untrimmed conical surface, radius at centre plane (m), semi-angle (rad)."""
    return _check(_modeler(app).CreateConicalSurface2(
        _doubles(center), _doubles(_unit(axis)), _doubles(_unit(reference)), radius, semi_angle), "conical surface")


def spherical_surface(app, center, radius: float, *, axis=(0., 0., 1.), reference=(1., 0., 0.)):
    """Untrimmed spherical surface (SI)."""
    return _check(_modeler(app).CreateSphericalSurface2(
        _doubles(center), _doubles(_unit(axis)), _doubles(_unit(reference)), radius), "spherical surface")


def toroidal_surface(app, center, major_radius: float, minor_radius: float, *,
                    axis=(0., 0., 1.), reference=(1., 0., 0.)):
    """Untrimmed toroidal surface, major/minor radii in metres."""
    return _check(_modeler(app).CreateToroidalSurface(
        _doubles(center), _doubles(_unit(axis)), _doubles(_unit(reference)), major_radius, minor_radius), "toroidal surface")


def interference(app, first, second, *, coincident: bool = False):
    """Native interference query. Returns (hit, first_faces, second_faces, overlap_bodies)."""
    hit, faces1, faces2, overlaps = _modeler(app).CheckInterferenceBetweenTwoBodies(
        first, second, coincident, None, None, None)
    return bool(hit), list(faces1 or []), list(faces2 or []), list(overlaps or [])


def _packed_ints(*values):
    import struct
    return _doubles(struct.unpack("<"+"d"*(len(values)//2),
                                  struct.pack("<"+"i"*len(values), *values)))


def _spline_knots(count, degree, knots, periodic=False):
    if not isinstance(degree, int) or not 1 <= degree < count:
        raise ValueError("degree must be positive and less than control point count")
    order = degree + 1
    if knots is None:
        if periodic:
            knots = [i/count for i in range(count)] + [1.]*order
        else:
            spans = count-degree
            knots = [0.]*order + [i/spans for i in range(1,spans)] + [1.]*order
    knots = tuple(knots)
    if (len(knots) != count+order or not all(math.isfinite(x) for x in knots)
            or any(a>b for a,b in zip(knots,knots[1:]))
            or (knots[0] >= knots[1] or knots[-order:] != (knots[-1],)*order
                or knots[-order-1] >= knots[-1] if periodic else knots[degree] >= knots[count])):
        raise ValueError("invalid native knot vector")
    return _doubles(knots)


def _spline_points(points, weights):
    points = [tuple(p) for p in points]
    if not points or any(len(p)!=3 or not all(math.isfinite(x) for x in p) for p in points):
        raise ValueError("control points must be finite XYZ triples")
    if weights is None:
        return 3, _doubles(v for p in points for v in p)
    weights = list(weights)
    if len(weights)!=len(points) or any(not math.isfinite(w) or w<=0 for w in weights):
        raise ValueError("one positive weight required per control point")
    return 4, _doubles(v for p,w in zip(points,weights) for v in (*p,w))


def bspline_curve(app, control_points, degree: int, *, knots=None, weights=None, periodic=False) -> "ICurve":
    """B-spline/NURBS curve with XYZ control points (m).

    knots is the full nondecreasing vector (count+degree+1), default clamped
    uniform (periodic uniform if periodic=True). Periodic control points must
    not repeat the seam point; use native knots with first multiplicity 1 and
    excess knots at the end. weights are positive, not preweighted XYZ.
    """
    points = list(control_points)
    if periodic and points and tuple(points[0]) == tuple(points[-1]):
        raise ValueError("periodic spline must not duplicate the seam control point")
    knot_array = _spline_knots(len(points),degree,knots,periodic)
    dim, coords = _spline_points(points, weights)
    return _check(_modeler(app).CreateBsplineCurve(
        _packed_ints(dim,degree+1,len(points),int(periodic)),knot_array,coords), "B-spline curve")


def bspline_surface(app, control_grid, degree_u: int, degree_v: int, *,
                    knots_u=None, knots_v=None, weights=None,
                    periodic_u=False, periodic_v=False) -> "ISurface":
    """Tensor-product B-spline/NURBS surface.

    control_grid[v][u] is an XYZ point (m); weights[v][u] is optional.
    Knots are full native vectors, uniform by default. Periodic directions
    must not repeat seam control points/rows.
    """
    rows = [list(row) for row in control_grid]
    if not rows or not rows[0] or any(len(row)!=len(rows[0]) for row in rows):
        raise ValueError("control_grid must be rectangular and nonempty")
    nv,nu = len(rows),len(rows[0])
    if periodic_u and all(tuple(row[0])==tuple(row[-1]) for row in rows):
        raise ValueError("periodic U must not duplicate seam column")
    if periodic_v and all(tuple(x)==tuple(y) for x,y in zip(rows[0],rows[-1])):
        raise ValueError("periodic V must not duplicate seam row")
    uk = _spline_knots(nu,degree_u,knots_u,periodic_u)
    vk = _spline_knots(nv,degree_v,knots_v,periodic_v)
    if weights is not None:
        weights = [list(row) for row in weights]
        if len(weights)!=nv or any(len(row)!=nu for row in weights):
            raise ValueError("weights must match control_grid")
        weights = [w for row in weights for w in row]
    dim, coords = _spline_points([p for row in rows for p in row],weights)
    return _check(_modeler(app).CreateBsplineSurface(
        _packed_ints(degree_u+1,degree_v+1,nv,nu,int(periodic_u),int(periodic_v),dim,0),uk,vk,coords), "B-spline surface")


def sheet_from_surface(app, surface, u_range: tuple[float,float],
                       v_range: tuple[float,float]) -> "IBody2":
    """Create a temporary rectangular UV-trimmed sheet from an underlying surface.

    Ranges are native surface parameters, not necessarily metres.
    """
    if not u_range[0]<u_range[1] or not v_range[0]<v_range[1]:
        raise ValueError("surface parameter ranges must be increasing")
    return _check(_modeler(app).CreateSheetFromSurface(
        surface,_doubles((*u_range,*v_range))), "sheet from surface")


def offset_surface(app, surface, distance: float) -> "ISurface":
    """Temporary native offset of an underlying surface; signed distance in metres."""
    return _check(_modeler(app).CreateOffsetSurface(surface, distance), "offset surface")


def extruded_body(app, sheet, depth: float, *, direction=(0.,0.,1.)) -> "IBody2":
    """Extrude a temporary sheet copy into a solid along direction, depth in metres."""
    if depth <= 0:
        raise ValueError("depth must be positive")
    vector = app.GetMathUtility().CreateVector(_doubles(_unit(direction)))
    return _check(_modeler(app).CreateExtrudedBody(_check(sheet.Copy(),"copy sheet"),
                                                 vector,depth), "extruded body")


def thickened_body(app, sheet, thickness: float, *, direction: int = 0) -> "IBody2":
    """Thicken a temporary sheet copy; thickness (m), native direction enum.

    Direction 0 is tested; other native modes are not yet verified.
    """
    if thickness <= 0:
        raise ValueError("thickness must be positive")
    return _check(_modeler(app).ThickenSheet(_check(sheet.Copy(),"copy sheet"),
                                           thickness,direction), "thickened body")


def project_curve(app, curve, surface, direction: tuple[float, float, float], *,
                  tolerance: float | None = None, max_depth: int = 12) -> "ICurve":
    """Project a finite curve onto an underlying surface along a model-space vector.

    The native modeler accepts only B-splines; analytic curves are converted
    using MakeBsplineCurve2. This is not a finite-face clipping operation.
    Native curved-surface output can be approximate and select an unintended
    branch. Supply tolerance (m) to use directed point projection and adaptive
    cubic interpolation instead. The latter checks five interior samples per
    span against ray hits; this is a sampled error criterion, not a certified
    global bound. Its parameter is normalized source parameter (0..1), and
    smoothness at span joins is not guaranteed. Missing rays or an exhausted
    subdivision budget raise FeatureError; a ray tangent to the surface counts
    as a miss. A closed source gives a closed result. The native default first
    checks 17 sample rays (missed or grazing rays gave a degenerate or
    off-surface curve) and that its result starts and ends on the surface. For a parametric sketch-on-face curve see
    Model.projected_curve.
    """
    if not curve.IsBcurve() and not curve.IsTrimmedCurve():
        raise ValueError("projection requires a B-spline or a finite trimmed analytic curve")
    if tolerance is not None:
        if not math.isfinite(tolerance) or tolerance <= 0 or not isinstance(max_depth,int) or not 0 <= max_depth <= 16:
            raise ValueError("positive finite tolerance and max_depth between 0 and 16 required")
        return _fit_projected_curve(app,curve,surface,direction,tolerance,max_depth)
    spline = curve if curve.IsBcurve() else _check(curve.MakeBsplineCurve2(), "convert projection curve")
    mu = app.GetMathUtility()
    vector = mu.CreateVector(_doubles(_unit(direction)))
    # Natively, rays that miss or graze the surface give a degenerate or off-surface curve
    # (verified), so every one of 17 sample rays must hit first.
    ok, lo, hi, _, _ = spline.GetEndParams(0., 0., False, False)
    if not ok:
        raise FeatureError("projection requires a finite source parameter interval")
    for i in range(17):
        t = lo + (hi - lo) * i / 16
        if surface.GetProjectedPointOn(mu.CreatePoint(_doubles(curve_point(spline, t))), vector) is None:
            raise FeatureError(f"projection ray misses surface at normalized parameter {i / 16}")
    result = _check(_modeler(app).ProjectCurveOnSurface(spline, surface, vector), "project curve")
    # Rays that miss gave a degenerate curve at the origin instead of a failure (verified).
    ok, lo, hi, _, _ = result.GetEndParams(0., 0., False, False)
    ends = [curve_point(result, t) for t in (lo, hi)] if ok else []
    if (not ends or result.GetLength3(lo, hi) <= 0
            or any(math.dist(p, surface.GetClosestPointOn(*p)[:3]) > 1e-6 for p in ends)):
        raise FeatureError("native projection failed: its result does not start and end on the surface")
    return result


def _fit_projected_curve(app, curve, surface, direction, tolerance, max_depth):
    from functools import lru_cache
    ok,lo,hi,_,_=curve.GetEndParams(0.,0.,False,False)
    if not ok or not math.isfinite(lo) or not math.isfinite(hi) or lo>=hi:
        raise FeatureError("projection requires a finite source parameter interval")
    mu=app.GetMathUtility()
    vector=mu.CreateVector(_doubles(_unit(direction)))

    @lru_cache(maxsize=None)
    def hit(t):
        point=curve_point(curve,lo+(hi-lo)*t)
        result=surface.GetProjectedPointOn(mu.CreatePoint(_doubles(point)),vector)
        if result is None:
            raise FeatureError(f"projection ray misses surface at normalized parameter {t}")
        return tuple(result.ArrayData)

    def fit(a,b,depth):
        p,q,r,s=[hit(a+(b-a)*t) for t in (0.,1/3,2/3,1.)]
        A=[27*q[i]-8*p[i]-s[i] for i in range(3)]
        B=[27*r[i]-p[i]-8*s[i] for i in range(3)]
        c=tuple((2*x-y)/18 for x,y in zip(A,B))
        d=tuple((2*y-x)/18 for x,y in zip(A,B))
        for t in (.125,.25,.5,.75,.875):
            u=1-t
            value=tuple(u**3*p[i]+3*u*u*t*c[i]+3*u*t*t*d[i]+t**3*s[i] for i in range(3))
            if math.dist(value,hit(a+(b-a)*t))>tolerance:
                if depth>=max_depth:
                    raise FeatureError("projected curve fit exceeded subdivision budget")
                mid=(a+b)/2
                yield from fit(a,mid,depth+1)
                yield from fit(mid,b,depth+1)
                return
        yield b,(p,c,d,s)

    controls=[]
    knots=[0.]*4
    for end,points in fit(0.,1.,0):
        controls.extend(points if not controls else points[1:])
        knots.extend([end]*(4 if end==1. else 3))
    return bspline_curve(app,controls,3,knots=knots)


def trimmed_sheet(surface, curves, *, tolerance: float = 1e-6,
                  preserve_analytic=True) -> "IBody2":
    """Trim an underlying surface into a one-face sheet with native curves lying on it.

    curves: one ordered closed loop, or a list of loops (each a list of curves): the first is the
    outer boundary, the others are holes. Every loop runs the same way round as the outer one
    (SOLIDWORKS returns nothing for a hole running the other way, or for a second outer loop).
    Trim lines and arcs first (CreateTrimmedCurve2; `line`/`arc` here do). Tolerance in metres.
    """
    curves = list(curves)
    loops = curves if curves and all(isinstance(c, (list, tuple)) for c in curves) else [curves]
    if not loops or any(not loop for loop in loops) or not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("nonempty closed loops and positive tolerance required")
    flat = []
    for i, loop in enumerate(loops):
        if i:
            flat.append(None)  # native loop separator
        flat.extend(loop)
    from swpy.com import dispatch_array
    return _check(surface.CreateTrimmedSheet5(dispatch_array(flat), preserve_analytic, tolerance),
                  "trimmed sheet", "every loop must run the same way round as the outer one")


def knit_sheets(app, sheets, *, tolerance: float = 1e-6,
                mode: Literal["sheet","solid","either"]="sheet") -> list:
    """Knit copies of temporary sheets into native bodies.

    Sheet mode retains sheets; solid requires closed solids; either permits
    both. Returns all resulting bodies. Nonzero native error is rejected.
    """
    from swpy.com import dispatch_array
    sheets=list(sheets)
    if not sheets or not math.isfinite(tolerance) or tolerance<=0:
        raise ValueError("nonempty sheets and positive tolerance required")
    if any(s.GetType()!=1 for s in sheets):
        raise ValueError("knit_sheets requires sheet bodies")
    result,error=_modeler(app).CreateBodiesFromSheets2(
        dispatch_array([_check(s.Copy(),"copy sheet") for s in sheets]),
        {"sheet":1,"solid":0,"either":2}[mode],tolerance,0)
    if error or not result:
        raise FeatureError(f"knit sheets failed: native error {error}")
    if mode=="solid" and any(q.GetType()!=0 for q in result):
        raise FeatureError("knit sheets did not produce solids")
    return list(result)


def _sketch_features(items, what):
    from swpy.build import Sketch
    out = []
    for item in ([] if items is None else items if isinstance(items, (list, tuple)) else [items]):
        if isinstance(item, Sketch):
            if item.feature is None:
                raise ValueError(f"close the {what} sketch first")
            item = item.feature
        if item is None:
            raise ValueError(f"give the {what} sketches")
        out.append(item)
    return out


def loft_body(model, profiles, *, guides=None, solid: bool = True, closed: bool = False,
              keep_tangency: bool = False) -> "IBody2":
    """Temporary loft body through closed profile sketches in order (solid), or a sheet through
    open or closed ones (solid=False), with optional guide-curve sketches. Nothing is added to the
    part: insert the body with insert_body or use it for booleans and measurements."""
    profiles = _sketch_features(profiles, "profile")
    if len(profiles) < 2:
        raise ValueError("a loft needs at least two profiles")
    guides = _sketch_features(guides, "guide")
    from swpy.com import dispatch_array
    doc = model.doc
    doc.ClearSelection2(True)
    body = _modeler(_app()).CreateLoftBody2(
        doc, dispatch_array(profiles), dispatch_array(guides) if guides else None, None,
        False, 0, 0., 0., False, bool(closed), bool(keep_tangency), False, bool(solid), 1.,
        1., 1., True, True, 0, 0, False)
    return _check(body, "loft body", "solid lofts need closed profiles")


def sweep_body(model, profile, path, *, guides=None, keep_tangency: bool = False) -> "IBody2":
    """Temporary sweep body of a profile sketch along a path (sketch, edge or curve feature):
    solid for a closed profile, a sheet for an open one. Guides are sketches the profile follows.
    Nothing is added to the part."""
    profile = _sketch_features(profile, "profile")
    if len(profile) != 1:
        raise ValueError("give one profile sketch")
    if path is None:
        raise ValueError("give the sweep path")
    if not hasattr(path, "interfaces") or "IFeature" in path.interfaces:
        path = _sketch_features(path, "path")[0]
    guides = _sketch_features(guides, "guide")
    from swpy.build import _marked
    doc = model.doc
    try:
        _marked(doc, profile, 1, False)
        _marked(doc, path, 4)
        if guides:
            _marked(doc, guides, 2)
        body = _modeler(_app()).CreateSweptBody(doc, False, False, 0, bool(keep_tangency), False,
                                                0, 0, False, 0., 0., 0, 0, 0., False)
    finally:
        doc.ClearSelection2(True)
    return _check(body, "sweep body", "is the profile at the start of the path?")


def _app():
    from swpy._host import _sw
    return _sw


def project_point(app, point, surface, direction: tuple[float,float,float]):
    """Project one point along a directed ray onto the underlying surface (m).

    Returns the native hit coordinates, or None if no forward hit exists.
    This does not clip to face boundaries.
    """
    mu = app.GetMathUtility()
    hit = surface.GetProjectedPointOn(mu.CreatePoint(_doubles(point)),
                                      mu.CreateVector(_doubles(_unit(direction))))
    return None if hit is None else tuple(hit.ArrayData)


def _wire_ends(item):
    """(start, end) points of a bounded curve or an edge (m)."""
    if "IEdge" in item.interfaces:
        q = list(item.GetCurveParams2())
        return tuple(q[0:3]), tuple(q[3:6])
    if not item.IsTrimmedCurve() and not item.IsBcurve():
        raise ValueError("wire body requires trimmed curves, finite B-splines or edges")
    ok, lo, hi, _, _ = item.GetEndParams(0., 0., False, False)
    if not ok or not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi:
        raise ValueError("wire body requires finite curve bounds")
    return tuple(item.Evaluate2(lo, 0)[:3]), tuple(item.Evaluate2(hi, 0)[:3])


def _wire_path(ends, tol):
    """Check that curve ends form one open path or one closed loop: every end point shared by at most
    two curves, all curves connected. Returns True for a closed loop."""
    nodes, use = [], []                        # end points, and curve ends at each
    def node(p):
        for i, q in enumerate(nodes):
            if math.dist(p, q) <= tol:
                return i
        nodes.append(p); use.append(0)
        return len(nodes) - 1
    links = []
    for a, b in ends:
        i, j = node(a), node(b)
        use[i] += 1; use[j] += 1
        links.append((i, j))
    if max(use) > 2:
        raise ValueError("wire curves branch (an end point is shared by more than two curves): "
                         "SOLIDWORKS would silently drop a curve")
    seen, todo = {0}, [0]
    while todo:
        n = todo.pop()
        for i, j in links:
            for a, b in ((i, j), (j, i)):
                if a == n and b not in seen:
                    seen.add(b); todo.append(b)
    if len(seen) != len(nodes):
        raise ValueError(f"wire curves are not connected end to end (within {tol:g} m)")
    return min(use) == 2


def wire_body(curves, *, merge=False, tol=1e-8) -> "IBody2":
    """Temporary wire body from a bounded native curve, or from curves and edges that run end to end
    as one open path or one closed loop (any order and direction). merge=True joins curves that meet
    tangentially (and collinear lines) into single edges. Branches and gaps are refused: the native
    call drops a branch's first curve without an error, and returns None for a gap."""
    from swpy._host import _sw
    from swpy.com import dispatch_array
    items = list(curves) if isinstance(curves, (list, tuple)) else [curves]
    if not items:
        raise ValueError("wire body needs at least one curve")
    ends = [_wire_ends(c) for c in items]
    if len(items) == 1:
        if not merge and "IEdge" not in items[0].interfaces:
            return _check(items[0].CreateWireBody(), "wire body")
    else:
        _wire_path(ends, tol)
    opt = _c.swCreateWireBodyOptions_e
    # SAFEARRAY(VT_DISPATCH): a VARIANT array returns a body of type 3 with no edges, without an error.
    body = _check(_sw.GetModeler().CreateWireBody(
        dispatch_array(items), opt.swCreateWireBodyMergeCurves if merge else opt.swCreateWireBodyByDefault),
        "wire body")
    edges = list(body.GetEdges() or [])
    if body.GetType() != _c.swBodyType_e.swWireBody or not edges or (not merge and len(edges) != len(items)):
        raise FeatureError(f"the wire body has {len(edges)} edges from {len(items)} curves")
    return body


def planar_body(model, faces):
    """Temporary solid from a closed shell of outward-oriented planar polygons.

    Each face is an ordered sequence of model-space triples. Shared vertices must coincide.
    Returns a native temporary IBody2, not a document feature.
    """
    from System import Array, Double
    part = model.doc.as_("IPartDoc")
    body = _check(part.CreateNewBody(), "create temporary body")
    for index, polygon in enumerate(faces):
        points = [tuple(p) for p in polygon]
        if len(points) < 3:
            raise ValueError("each face requires at least three vertices")
        # Newell's normal also handles collinear consecutive vertices.
        n = tuple(sum(p[(i+1)%3]*q[(i+2)%3]-p[(i+2)%3]*q[(i+1)%3]
                      for p,q in zip(points, points[1:]+points[:1])) for i in range(3))
        length = math.sqrt(sum(v*v for v in n))
        if not length:
            raise ValueError(f"degenerate polygon {index}")
        normal = [v/length for v in n]
        if not body.CreatePlanarTrimSurfaceDLL(Array[Double]([v for p in points for v in p]),
                                               Array[Double](normal)):
            raise FeatureError(f"planar face {index} failed")
    solid = _check(body.CreateTempBodyFromSurfaces(), "stitch planar shell")
    # swSolidBody = 0
    if solid.GetType() != 0:
        raise FeatureError("planar shell did not form a closed solid")
    return solid


def insert_body(model, body, *, name=None, simplify=True):
    """Insert a temporary native body as a document B-Rep feature."""
    part = model.doc.as_("IPartDoc")
    feature = _check(part.CreateFeatureFromBody3(body, False, int(simplify)), "insert body")
    if name is not None:
        feature.Name = name
    return feature


def polyhedron(model, faces, *, name=None):
    """Create a solid B-Rep feature directly from a closed polygon shell."""
    return insert_body(model, planar_body(model, faces), name=name)


def boolean(target, tool, operation: Literal["add", "intersect", "subtract"] = "subtract") -> list:
    """Boolean on temporary copies; return all resulting bodies, not document features.

    Native errors raise FeatureError; neither original body is modified.
    """
    code = {"add": 15903, "intersect": 15901, "subtract": 15902}[operation]
    left = _check(target.Copy(), "copy target")
    right = _check(tool.Copy(), "copy tool")
    bodies, error = left.Operations2(code, right, 0)
    if error:
        raise FeatureError(f"temporary {operation} failed: body operation error {error}")
    return list(bodies or [])


def transformed(body, transform):
    """Return a transformed temporary copy using a native IMathTransform."""
    result = _check(body.Copy(), "copy body")
    if not result.ApplyTransform(transform):
        raise FeatureError("body transform failed")
    return result


def translated(body, app, vector):
    """Return a temporary copy translated by a model-space vector (metres)."""
    from System import Array, Double
    x, y, z = vector
    transform = app.GetMathUtility().CreateTransform(
        Array[Double]([1., 0., 0., 0., 1., 0., 0., 0., 1., x, y, z, 1., 0., 0., 0.]))
    return transformed(body, transform)


def rotated(body, app, axis, angle, origin=(0., 0., 0.)):
    """Return a temporary copy rotated around an axis through origin (radians)."""
    from System import Array, Double
    mu = app.GetMathUtility()
    transform = mu.CreateTransformRotateAxis(mu.CreatePoint(Array[Double](origin)),
                                              mu.CreateVector(Array[Double](axis)), angle)
    return transformed(body, transform)


def curve_point(curve, parameter):
    """Evaluate a native curve at its native parameter (not normalized)."""
    return tuple(curve.Evaluate2(parameter, 0)[:3])


def curve_tangent(curve, parameter):
    """Unit tangent of a native curve at its native parameter."""
    v = tuple(curve.Evaluate2(parameter, 1)[3:6])
    n = math.sqrt(sum(x*x for x in v))
    if not n:
        raise FeatureError("curve tangent is undefined")
    return tuple(x/n for x in v)


def curve_derivatives(curve, parameter, order=2):
    """Point followed by native parameter derivatives, through the requested order."""
    if order < 0:
        raise ValueError("derivative order must be nonnegative")
    values = curve.Evaluate2(parameter, order)
    # Evaluate2 can return an extra, uninitialized trailing double.
    if len(values) < 3*(order+1):
        raise FeatureError("curve evaluation failed")
    return tuple(tuple(values[3*i:3*i+3]) for i in range(order+1))


def curve_curvature(curve, parameter):
    """Unsigned curvature in inverse metres; zero for straight lines."""
    _, v, a = curve_derivatives(curve, parameter, 2)
    speed2 = sum(x*x for x in v)
    if not speed2:
        raise FeatureError("curve curvature is undefined")
    cross = tuple(v[(i+1)%3]*a[(i+2)%3]-v[(i+2)%3]*a[(i+1)%3] for i in range(3))
    return math.sqrt(sum(x*x for x in cross))/speed2**1.5


def edge_length(edge):
    """Length of a trimmed topological edge (metres)."""
    curve = edge.GetCurve()
    ok, lo, hi, _, _ = curve.GetEndParams(0., 0., False, False)
    if not ok:
        raise FeatureError("edge curve bounds unavailable")
    return curve.GetLength3(lo, hi)


def closest_point(entity, point):
    """Closest point on a native curve, surface, or face; return (x,y,z).

    On a face the point stays within its trimmed boundary (a point behind a half
    cylinder gets the nearest boundary edge point), on a surface it does not.
    """
    point = tuple(point)
    if len(point) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in point):
        raise ValueError("closest_point needs a finite 3D point (m)")
    result = entity.GetClosestPointOn(*map(float, point))
    if result is None:
        raise FeatureError("closest point failed")
    return tuple(result[:3])


def surface_point(surface, u, v):
    """Evaluate underlying surface at native UV parameters."""
    return tuple(surface.Evaluate(u, v, 0, 0)[:3])


def surface_normal(surface, u, v):
    """Underlying surface unit normal (not necessarily outward face normal)."""
    values = surface.Evaluate(u, v, 0, 0)
    if len(values) < 6:
        raise FeatureError("surface normal evaluation failed")
    normal = tuple(values[3:6])
    norm = math.sqrt(sum(x*x for x in normal))
    if not norm:
        raise FeatureError("surface normal is undefined")
    return tuple(x/norm for x in normal)


def surface_derivatives(surface, u, v, order_u=2, order_v=2):
    """Native partial derivatives as {(du,dv): (x,y,z)}, including (0,0).

    Orders are per parameter, not total order. Parameters are native.
    """
    if any(not isinstance(n,int) or n<0 for n in (order_u,order_v)):
        raise ValueError("derivative orders must be nonnegative integers")
    values=surface.Evaluate(u,v,order_u,order_v)
    count=(order_u+1)*(order_v+1)
    if values is None or len(values)<3*(count+1):
        raise FeatureError("surface derivative evaluation failed")
    return {(i,j):tuple(values[3*(j*(order_u+1)+i):3*(j*(order_u+1)+i+1)])
            for j in range(order_v+1) for i in range(order_u+1)}


def surface_curvatures(surface, u, v):
    """Signed principal curvatures (ascending, 1/m) relative to surface normal.

    Uses the first and second fundamental forms; outward sphere has negative
    curvature under this convention. Singular parameterizations raise.
    """
    d=surface_derivatives(surface,u,v,2,2)
    n=surface_normal(surface,u,v)
    dot=lambda a,b:sum(x*y for x,y in zip(a,b))
    su,sv=d[1,0],d[0,1]
    E,F,G=dot(su,su),dot(su,sv),dot(sv,sv)
    det=E*G-F*F
    if det<=0 or min(E,G)<=1e-28 or det<=1e-14*E*G:
        raise FeatureError("singular surface parameterization")
    e,f,h=dot(n,d[2,0]),dot(n,d[1,1]),dot(n,d[0,2])
    mean=(e*G-2*f*F+h*E)/(2*det)
    gaussian=(e*h-f*f)/det
    delta=math.sqrt(max(0.,mean*mean-gaussian))
    return mean-delta,mean+delta


def face_normal(face, point, *, tolerance=1e-8):
    """Oriented face normal at a model-space point on the finite face (m)."""
    if tolerance<0 or not math.isfinite(tolerance):
        raise ValueError("finite nonnegative tolerance required")
    q=face.GetClosestPointOn(*point)
    if q is None or len(q)<5 or math.dist(point,q[:3])>tolerance:
        raise FeatureError("point is not on the finite face")
    n=surface_normal(face.GetSurface(),q[3],q[4])
    return tuple(-x for x in n) if face.FaceInSurfaceSense() else n


def ray_intersections(model, bodies, origins, directions, *, tolerance=1e-9, topology=False):
    """Finite-body forward ray hits using native document RayIntersections.

    origins and directions are equal-length lists of XYZ triples in model
    space. Returns one dict per native hit: body_index, ray_index, flags,
    point, normal, distance (m), and optionally entity. Flags are native
    swRayPtsResults_e bits. Edge/vertex hits may be duplicated and have
    zero normals; no automatic deduplication is performed.
    """
    from swpy.com import dispatch_array
    from swpy.build import _as_list
    bodies=_as_list(bodies)
    origins=[tuple(p) for p in origins]
    directions=[_unit(v) for v in directions]
    if not bodies or not origins or len(origins)!=len(directions):
        raise ValueError("bodies and matching nonempty rays required")
    if any(len(p)!=3 or not all(math.isfinite(x) for x in p) for p in origins):
        raise ValueError("finite XYZ origins required")
    if tolerance<=0 or not math.isfinite(tolerance):
        raise ValueError("positive finite ray tolerance required")
    doc=model.doc
    count=doc.Extension.RayIntersections(dispatch_array(bodies),
        _doubles(x for p in origins for x in p),_doubles(x for v in directions for x in v),
        7 if topology else 5,tolerance,0.,True)
    if count<0:
        raise FeatureError("ray intersection failed")
    if count==0:
        return []
    values=doc.GetRayIntersectionsPoints()
    entities=doc.GetRayIntersectionsTopology() if topology else None
    if values is None or len(values)!=9*count or (topology and (entities is None or len(entities)!=count)):
        raise FeatureError("inconsistent native ray intersection result")
    result=[]
    for i in range(count):
        bi,ri,flags=map(int,values[9*i:9*i+3])
        if not (0<=bi<len(bodies) and 0<=ri<len(origins)):
            raise FeatureError("invalid ray or body index")
        point=tuple(values[9*i+3:9*i+6])
        normal=tuple(values[9*i+6:9*i+9])
        distance=sum((x-y)*v for x,y,v in zip(point,origins[ri],directions[ri]))
        hit=dict(body_index=bi,ray_index=ri,flags=flags,point=point,normal=normal,distance=distance)
        if topology:
            hit["entity"]=entities[i]
        result.append(hit)
    return result


def classify_point(model, body, point, *, tolerance=1e-8):
    """Classify a point relative to a solid: 'inside', 'outside', 'boundary'.

    Uses finite face closest points for the boundary, then native ray
    entry/exit classification along three non-axis-aligned directions.
    Ambiguous or conflicting classifications raise rather than guessing.
    """
    if body.GetType()!=0:
        raise ValueError("point classification requires a solid body")
    if tolerance<=0 or not math.isfinite(tolerance):
        raise ValueError("positive finite tolerance required")
    point=tuple(point)
    if len(point)!=3 or not all(math.isfinite(x) for x in point):
        raise ValueError("finite XYZ point required")
    if any(contains_point(f,point,tolerance=tolerance) for f in body.GetFaces()):
        return "boundary"
    directions=[(1.,.371,.619),(-.537,1.,.283),(.193,-.719,1.)]
    hits=ray_intersections(model,body,[point]*3,directions,tolerance=tolerance)
    answers=[]
    for i in range(3):
        ray=sorted((h for h in hits if h["ray_index"]==i),key=lambda h:h["distance"])
        if not ray:
            answers.append("outside")
            continue
        # A unique face entry/exit is sufficient. Tangencies or multiple
        # coincident edge hits are not used to decide this ray.
        for h in ray:
            flag=h["flags"]&48
            if h["distance"]<=tolerance or flag not in (16,32) or h["flags"]&14:
                break
            if abs(sum(x*y for x,y in zip(h["normal"],_unit(directions[i]))))<=1e-10:
                break
            answers.append("outside" if flag==16 else "inside")
            break
    if not answers or len(set(answers))!=1:
        raise FeatureError("ambiguous solid point classification")
    return answers[0]


def surface_intersections(first, second):
    """Intersection curves of two underlying surfaces, with native bounds.

    Not trimmed to topological faces. Returns (curves, bounds); bounds is the
    flat native list [start, end, start, end, ...], one pair per curve. Several
    branches come back as several curves (two crossing cylinders: two closed
    loops; a sphere and a cylinder through its centre: two circles; a plane
    tangent to a cylinder: the contact line). Empty lists mean successful native
    query without discrete intersection curves (including parallel or
    coincident surfaces). Native failure raises.
    """
    ok, curves, bounds = first.IntersectSurface(second, None, None)
    if not ok:
        raise FeatureError("surface-surface intersection failed")
    return list(curves or []), list(bounds or [])


def curve_surface_intersections(surface, curve, *,
                                bounds: tuple[tuple[float, float, float], tuple[float, float, float]] | None = None
                                ) -> list[tuple[tuple[float, float, float], float, tuple[float, float]]]:
    """Intersect a bounded curve with an underlying surface, not a trimmed face.

    Return [(point_xyz, curve_parameter, surface_uv), ...].
    Explicit bounds are a pair of model-space endpoints; the input curve is
    trimmed to them first. Without bounds, curve must be trimmed or a
    B-spline with a finite native parameter domain.
    Parameters refer to the curve actually intersected (possibly the trimmed copy).
    A successful intersection with no points returns []; native failure raises,
    and so does a curve that lies on the surface (natively its end points).
    """
    from System import Array, Double
    if bounds is not None:
        start, end = map(tuple, bounds)
        if len(start) != 3 or len(end) != 3 or start == end:
            raise ValueError("bounds require two distinct 3D endpoints")
        curve = _check(curve.CreateTrimmedCurve2(*start, *end), "trim intersection curve")
    elif not curve.IsTrimmedCurve() and not curve.IsBcurve():
        raise ValueError("untrimmed analytic curve requires explicit bounds")
    ok, lo, hi, _, _ = curve.GetEndParams(0., 0., False, False)
    if not ok or not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi:
        raise FeatureError("could not obtain curve bounds")
    start, end = curve_point(curve, lo), curve_point(curve, hi)
    ok, points, ts, uvs = surface.IntersectCurve2(
        curve, Array[Double](start + end), None, None, None)
    if not ok:
        raise FeatureError("curve-surface intersection failed")
    points, ts, uvs = points or [], ts or [], uvs or []
    if len(points) != 3*len(ts) or len(uvs) != 2*len(ts):
        raise FeatureError("inconsistent curve-surface intersection result")
    hits = [(tuple(points[3*i:3*i+3]), t, tuple(uvs[2*i:2*i+2])) for i, t in enumerate(ts)]
    # A curve lying on the surface comes back as its end points with UV (-1, -1) (verified).
    for (p, t, uv), (q, t2, uv2) in zip(hits, hits[1:]):
        if uv == (-1., -1.) or uv2 == (-1., -1.):
            mid = curve_point(curve, (t + t2) / 2)
            if math.dist(mid, surface.GetClosestPointOn(*mid)[:3]) <= 1e-9:
                raise FeatureError("the curve lies on the surface between parameters "
                                   f"{t} and {t2} (coincident overlap, no discrete intersections)")
    return hits


def contains_point(face, point: tuple[float, float, float], *, tolerance: float = 1e-8) -> bool:
    """True if point lies on the finite trimmed face, including its boundary (m).

    Uses the native closest point on the face, so holes are excluded.
    """
    if tolerance < 0:
        raise ValueError("tolerance must be nonnegative")
    return math.dist(point, closest_point(face, point)) <= tolerance


def edge_face_intersections(edge, face, *, tolerance: float = 1e-8):
    """Discrete (point_xyz, curve_parameter, surface_uv) hits on finite edge and face.

    Underlying curve/surface must be live; coincident overlap is not represented.
    Tolerance is in metres; a hit outside a hole or outer boundary is excluded.
    """
    # Edge.GetCurveParams3 can use an orientation different from GetCurve().
    # Use the curve's own domain, then filter against the finite edge.
    curve = edge.GetCurve()
    hits = curve_surface_intersections(face.GetSurface(), curve)
    return [hit for hit in hits if contains_point(face, hit[0], tolerance=tolerance)
            and math.dist(hit[0], closest_point(edge, hit[0])) <= tolerance]


def face_face_intersections(first, second) -> list:
    """Return independent finite intersection curves between two trimmed faces.

    Operates on temporary sheet copies, leaving the document unchanged.
    Curves are copied before releasing their temporary topology. Coincident
    overlapping areas and isolated point contacts are not represented.
    """
    target = _check(first.CreateSheetBody(), "copy first face as sheet")
    tool = _check(second.CreateSheetBody(), "copy second face as sheet")
    edges = target.GetIntersectionEdges2(tool, False) or []
    # The native API returns matching edges on both input sheets.
    return [_check(edge.GetCurve().Copy(), "copy intersection curve")
            for edge in edges if edge.GetBody() == target]


class Tracker:
    """Explicit native topology labels; no object cache or automatic tagging.

    Named tracking definitions are shared within a SolidWorks process.
    Copy/Boolean propagation is performed by the kernel, not this wrapper.
    """

    def __init__(self, app=None, name="SwPy"):
        if app is None:
            from swpy._host import _sw
            app = _sw
        self.cookie = int(app.RegisterTrackingDefinition(name))
        if self.cookie < 0:
            raise FeatureError("could not register tracking definition")

    def set(self, entity, id):
        """Set (replace) the label for this entity in this tracking definition."""
        status = entity.SetTrackingID(self.cookie, id)
        if status != 0:
            raise FeatureError(f"set tracking ID failed: {status}")

    def ids(self, entity):
        """Return all inherited labels, or [] for an unlabelled entity."""
        status, ids = entity.GetTrackingIDs(self.cookie, None)
        # SW 2026 returns UnknownError (1) with no array on unlabelled objects.
        if status == 5 or (status == 1 and not ids and entity.GetTrackingIDsCount(self.cookie) == 0):
            return []
        if status != 0:
            raise FeatureError(f"get tracking IDs failed: {status}")
        return list(ids or [])

    def find(self, bodies, id: int, kind: Literal["body", "face", "edge", "vertex"] = "face") -> list:
        """Find every matching successor body/face/edge/vertex in supplied bodies."""
        access = {"body": None, "face": "GetFaces", "edge": "GetEdges", "vertex": "GetVertices"}[kind]
        if hasattr(bodies, "GetBodyBox"):
            bodies = [bodies]
        result = []
        for body in bodies:
            entities = [body] if access is None else (getattr(body, access)() or [])
            result.extend(entity for entity in entities if id in self.ids(entity))
        return result

    def remove(self, entity):
        """Remove all labels in this tracking definition from the entity."""
        status = entity.RemoveTrackingID(self.cookie)
        if status != 0 and status != 5:
            raise FeatureError(f"remove tracking IDs failed: {status}")
