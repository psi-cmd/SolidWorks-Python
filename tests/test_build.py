"""Building models: sketches, features, save/export, assemblies (components, mates, BOM), drawings."""
import math
import os

import pytest

SESSION = "build"

NEW_PART = """
tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
new_doc = sw.NewDocument(tpl, 0, 0, 0)
assert new_doc is not None and "IModelDoc2" in new_doc.interfaces, "NewDocument did not return a model document"
{name} = Model(new_doc)
"""


@pytest.fixture(scope="module")
def build_chain(swpy, tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    session = SESSION + "-chain"
    swpy.ok(f"import swpy._host as _h\n_h.reset({session!r})", "build-admin")
    swpy.ok(f"import os, math\nout = {str(out)!r}\nopened = []", session)
    yield out
    swpy.ok("for d in reversed(opened):\n    sw.CloseDoc(d.title)", session)
    swpy.ok(f"_h.reset({session!r})", "build-admin")


# Session-side helpers for tests marked `shared_doc`: every case of the test function runs in one
# session, and `base(name, code)` builds the group's base model once (code must create `name`,
# usually through NEW_PART, and append it to `opened`). After each case the fixture deletes every
# feature the case added and checks the base is back to its feature count, body count and volume;
# a base that does not come back is closed (the teardown reports an error) and rebuilt by the next case.
SHARED_DOC = """
_bases = {}
def _state(m):
    bodies = m.bodies()
    return len(m.features()), len(bodies), m.mass['volume'] if bodies else 0.
def _same(a, b):
    return a[:2] == b[:2] and abs(a[2] - b[2]) <= 1e-15
def shared_base(name, code, key=None):
    # The names the code binds (the model, its planes, face finders) are saved with the base and
    # bound again on reuse, so two bases with the same names do not see each other's objects.
    m, state, names = _bases.get(key or name, (None, None, None))
    if m is None:
        before = dict(globals())
        exec(code, globals())
        names = {k: v for k, v in globals().items() if k not in before or before[k] is not v}
        m = names[name]
        _bases[key or name] = (m, _state(m), names)
    else:
        sw.ActivateDoc3(m.doc.GetTitle(), False, 0, 0)
        globals().update(names)
    return m
def _restore(m, state):
    if m.doc.SketchManager.ActiveSketch is not None:
        m.doc.SketchManager.InsertSketch(True)
    # Last feature first, one at a time: deleting a whole selection at once can leave an absorbed
    # sketch behind when its parent (a plane, a sheet-metal flange) goes in the same pass. A feature
    # that cannot go alone (a sheet-metal flat pattern) goes with an earlier one's children.
    options = (swconst.swDeleteSelectionOptions_e.swDelete_Absorbed
               | swconst.swDeleteSelectionOptions_e.swDelete_Children)
    count = len(m.features())
    while count > state[0]:
        for f in reversed(m.features()[state[0]:]):
            m.doc.ClearSelection2(True)
            f.Select2(False, 0)
            m.doc.Extension.DeleteSelection2(options)
            m.doc.ClearSelection2(True)
            if len(m.features()) < count:
                break
        count, before = len(m.features()), count
        if count >= before:
            break
    return _same(_state(m), state)
def restore_bases():
    lost = []
    for name, (m, state, _) in list(_bases.items()):
        try:
            ok = _restore(m, state)
        except Exception as e:
            ok = False
        if not ok:
            lost.append(name)
            del _bases[name]
            opened.remove(m)
            sw.CloseDoc(m.doc.GetTitle())
    return lost
"""


@pytest.fixture(scope="module")
def shared_group(swpy):
    """The session of the `shared_doc` test function whose cases are running (one at a time)."""
    state = {"session": None}

    def close():
        session, state["session"] = state["session"], None
        if session:
            try:
                swpy.ok("for d in reversed(opened):\n    sw.CloseDoc(d.title)", session)
            finally:
                swpy.ok(f"_h.reset({session!r})", "build-admin")

    state["close"] = close
    yield state
    close()


@pytest.fixture
def r(swpy, build_chain, shared_group, request):
    # Only the original plate -> pin/assembly/drawing workflow is stateful.
    # All other cases must release documents and Python COM proxies promptly:
    # hundreds of open docs exhaust the native USER/GDI object quota.
    # Cases of a `shared_doc` test share one session and its base documents (see SHARED_DOC):
    # creating a document is most of a small test's time.
    shared = request.function.__name__ in {
        "test_sketch_and_extrude", "test_cut_through_all_on_a_face",
        "test_fillet_and_chamfer", "test_feature_errors_are_raised",
        "test_shell", "test_save_and_export", "test_revolve",
        "test_assembly_components_and_bom", "test_assembly_faces_and_mates",
        "test_drawing_views_and_pdf", "test_type_checks",
    }
    grouped = request.node.get_closest_marker("shared_doc") is not None
    group = f"{SESSION}-{request.function.__name__}" if grouped else None
    if shared_group["session"] != group:
        shared_group["close"]()
    session = SESSION + "-chain" if shared else group or SESSION
    if grouped and shared_group["session"] is None:
        swpy.ok(f"_h.reset({session!r})", "build-admin")
        swpy.ok(f"import os, math\nout = {str(build_chain)!r}\nopened = []\n" + SHARED_DOC, session)
        shared_group["session"] = session
    elif not shared and not grouped:
        swpy.ok(f"_h.reset({session!r})", "build-admin")
        swpy.ok(f"import os, math\nout = {str(build_chain)!r}\nopened = []", session)

    def run(code):
        res = swpy.run(code, session)
        assert res["ok"], res["error"]
        return res.get("value", res["result"])

    yield run
    if grouped:
        lost = run("restore_bases()")
        assert not lost, f"base documents not restored after the case (closed, rebuilt next case): {lost}"
    elif not shared:
        try:
            swpy.ok("for d in reversed(opened):\n    sw.CloseDoc(d.title)", session)
        finally:
            swpy.ok(f"_h.reset({session!r})", "build-admin")


def based(name, code, key=None):
    """Session code binding `name` to the shared base model built by `code` (see SHARED_DOC)."""
    return f"{name} = shared_base({name!r}, {code!r}, {key!r})\n"


def volume_mm3(r, name):
    return r(f"round(to({name}.mass['volume'], mm**3))")


def test_sketch_and_extrude(r):
    r(NEW_PART.format(name="plate") + "opened.append(plate)\n"
      "with plate.sketch(plate.planes.front) as s:\n    s.rect((0, 0), 100 * mm, 60 * mm)\n"
      "block = plate.extrude(s, 20 * mm)")
    assert r("(s.feature.GetTypeName2(), len(s.segments) >= 4, block.GetTypeName2())") == ["ProfileFeature", True, "Extrusion"]
    assert volume_mm3(r, "plate") == 120000


def test_cut_through_all_on_a_face(r):
    r("with plate.sketch(plate.faces.normal(Z).largest()) as h:\n    h.circle((0, 0), 10 * mm)\nplate.cut(h)")
    assert volume_mm3(r, "plate") == round(120000 - math.pi * 10 ** 2 * 20)
    assert r("len(plate.faces.cylindrical())") == 1


def test_fillet_and_chamfer(r):
    assert r("plate.fillet(plate.edges.parallel(Z), 5 * mm).GetTypeName2()") == "Fillet"
    assert r("plate.chamfer(plate.faces.normal(Z).edges.circular(), 1 * mm).GetTypeName2()") == "Chamfer"


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("depth", [None, 5])
@pytest.mark.shared_doc
def test_cut_direction(r, reverse, depth):
    r(based("cut_part", NEW_PART.format(name="cut_part") + "opened.append(cut_part)\n"
            "with cut_part.sketch(cut_part.planes.top) as sk:\n    sk.rect((0, 0), 40 * mm, 30 * mm)\n"
            "cut_part.extrude(sk, 10 * mm)\n")
      + ("plane = cut_part.planes.top\n" if reverse else
         "plane = cut_part.faces.normal(Y).largest()\n")
      + "with cut_part.sketch(plane) as h:\n    h.circle((0, 0), 3 * mm)\n"
      + f"cut_part.cut(h, depth={None if depth is None else depth * 0.001!r}, reverse={reverse!r})")
    assert volume_mm3(r, "cut_part") == round(12000 - math.pi * 3 ** 2 * (10 if depth is None else depth))
    assert r("len(cut_part.bodies())") == 1


@pytest.mark.parametrize("reverse,both,zmin,zmax", [
    (False, False, 0, 10),
    (True, False, -10, 0),
    (False, True, -5, 5),
    (True, True, -5, 5),
])
@pytest.mark.shared_doc
def test_extrude_direction(r, reverse, both, zmin, zmax):
    r(based("direction_part", NEW_PART.format(name="direction_part") + "opened.append(direction_part)\n") +
      "with direction_part.sketch(direction_part.planes.front) as sk:\n    sk.rect((0, 0), 40 * mm, 30 * mm)\n"
      f"direction_part.extrude(sk, 10 * mm, reverse={reverse!r}, both={both!r})")
    assert volume_mm3(r, "direction_part") == 12000
    bounds = r("[round(v / mm, 6) for v in direction_part.bodies()[0].GetBodyBox()]")
    assert bounds == [-20, -15, zmin, 20, 15, zmax]


@pytest.mark.parametrize("depth", [None, 6])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.shared_doc
def test_cut_both_directions(r, depth, reverse):
    r(based("mid_part", NEW_PART.format(name="mid_part") + "opened.append(mid_part)\n"
            "with mid_part.sketch(mid_part.planes.front) as sk:\n    sk.rect((0, 0), 40 * mm, 30 * mm)\n"
            "mid_part.extrude(sk, 10 * mm, both=True)\n") +
      "with mid_part.sketch(mid_part.planes.front) as h:\n    h.circle((0, 0), 3 * mm)\n"
      f"mid_part.cut(h, depth={None if depth is None else depth * 0.001!r}, both=True, reverse={reverse!r})")
    assert volume_mm3(r, "mid_part") == round(12000 - math.pi * 3 ** 2 * (10 if depth is None else depth))


def _draft_volume(radius, length, angle):
    end_radius = radius - length * math.tan(angle)
    return math.pi * length * (radius**2 + radius * end_radius + end_radius**2) / 3


@pytest.mark.parametrize("draft,both,draft2,reverse", [
    (0.1, False, None, False), (-0.1, False, None, True),
    (0.1, True, None, False), (-0.1, True, None, False),
    (0.1, True, -0.15, False), (0.1, True, -0.15, True),
    (0.0, True, -0.15, False),
])
@pytest.mark.shared_doc
def test_extrude_draft(r, draft, both, draft2, reverse):
    r(based("draft_part", NEW_PART.format(name="draft_part") + "opened.append(draft_part)\n") +
      "with draft_part.sketch(draft_part.planes.front) as s:\n    s.circle((0, 0), 5 * mm)\n"
      f"draft_part.extrude(s, 10 * mm, draft={draft!r}, both={both!r}, draft2={draft2!r}, reverse={reverse!r})")
    length = 5 if both else 10
    expected = _draft_volume(5, length, draft)
    if both:
        expected += _draft_volume(5, length, draft if draft2 is None else draft2)
    assert volume_mm3(r, "draft_part") == round(expected)
    z = -length if reverse else length
    cap = r(f"sum(f.GetArea() / mm**2 for f in draft_part.faces if f.GetSurface().IsPlane() and abs(f.GetBox()[2]/mm-{z!r})<1e-6 and abs(f.GetBox()[5]/mm-{z!r})<1e-6)")
    assert cap == pytest.approx(math.pi * (5 - length * math.tan(draft))**2, abs=1e-5)


@pytest.mark.parametrize("draft,both,draft2,depth,reverse", [
    (0.1, False, None, 8, False), (-0.1, False, None, 8, True),
    (0.1, False, None, None, True),
    (0.1, True, None, 10, False), (-0.1, True, None, 10, False),
    (0.1, True, -0.15, 10, False), (0.1, True, -0.15, 10, True),
    (0.1, True, None, None, False), (0.1, True, -0.15, None, True),
    (0.1, True, 0.0, None, False),
])
@pytest.mark.shared_doc
def test_cut_draft(r, draft, both, draft2, depth, reverse):
    r(based("draft_cut", NEW_PART.format(name="draft_cut") + "opened.append(draft_cut)\n"
            "with draft_cut.sketch(draft_cut.planes.front) as s:\n    s.rect((0, 0), 50 * mm, 50 * mm)\n"
            "draft_cut.extrude(s, 20 * mm, both=True)\n") +
      "with draft_cut.sketch(draft_cut.planes.front) as h:\n    h.circle((0, 0), 5 * mm)\n"
      f"draft_cut.cut(h, depth={None if depth is None else depth * .001!r}, draft={draft!r}, both={both!r}, draft2={draft2!r}, reverse={reverse!r})")
    length = 10 if depth is None else depth / (2 if both else 1)
    removed = _draft_volume(5, length, draft)
    if both:
        removed += _draft_volume(5, length, draft if draft2 is None else draft2)
    assert volume_mm3(r, "draft_cut") == round(50000 - removed)


@pytest.mark.parametrize("reverse,both,angle2,expected,zmin,zmax", [
    (False, False, None, 2250*math.pi, -20, 0),
    (True, False, None, 2250*math.pi, 0, 20),
    (False, True, None, 2250*math.pi, -10*math.sqrt(2), 10*math.sqrt(2)),
    (False, True, math.pi/4, 3375*math.pi, -20, 10*math.sqrt(2)),
])
@pytest.mark.shared_doc
def test_revolve_directions(r, reverse, both, angle2, expected, zmin, zmax):
    r(based("rot", NEW_PART.format(name="rot") + "opened.append(rot)\n") +
      "with rot.sketch(rot.planes.front) as s:\n    s.centerline((0,0),(0,40*mm))\n    s.corner_rect((10*mm,0),(20*mm,30*mm))\n"
      f"rot.revolve(s, math.pi/2, reverse={reverse!r}, both={both!r}, angle2={angle2!r})")
    assert volume_mm3(r, "rot") == round(expected)
    box = r("[v/mm for v in rot.bodies()[0].GetBodyBox()]")
    assert [box[2], box[5]] == pytest.approx([zmin, zmax], abs=1e-5)


@pytest.mark.parametrize("offset", [0, 5, -5])
def test_extrude_until_plane(r, offset):
    r(NEW_PART.format(name="endpart") + "opened.append(endpart)\n"
      "plane = endpart.offset_plane(endpart.planes.front,20*mm)\n"
      "with endpart.sketch(endpart.planes.front) as s:\n    s.circle((0,0),3*mm)\n"
      f"endpart.extrude(s,until=plane,offset={offset}*mm)")
    assert volume_mm3(r, "endpart") == round(math.pi*9*(20-offset))


@pytest.mark.parametrize("offset", [0, 5, -5])
def test_cut_until_face(r, offset):
    r(NEW_PART.format(name="endcut") + "opened.append(endcut)\n"
      "with endcut.sketch(endcut.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      "endcut.extrude(s,20*mm)\n"
      "face=endcut.faces.normal(Z).largest()\n"
      "with endcut.sketch(endcut.planes.front) as s:\n    s.circle((0,0),3*mm)\n"
      f"endcut.cut(s,reverse=True,until=face,offset={offset}*mm)")
    assert volume_mm3(r, "endcut") == round(24000-math.pi*9*(20-max(offset,0)))


def test_cut_flip(r):
    r(NEW_PART.format(name="flipped") + "opened.append(flipped)\n"
      "with flipped.sketch(flipped.planes.front) as s:\n    s.rect((0,0),60*mm,40*mm)\n"
      "flipped.extrude(s,10*mm)\n"
      "with flipped.sketch(flipped.planes.front) as s:\n    s.circle((0,0),5*mm)\n"
      "flipped.cut(s,reverse=True,flip=True)")
    assert volume_mm3(r, "flipped") == round(math.pi*250)


def test_sketch_derived_curves(r):
    r(NEW_PART.format(name="curves") + "opened.append(curves)\n"
      "with curves.sketch(curves.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "curves.extrude(s,10*mm)\n"
      "edge=curves.faces.normal(Z).largest().GetEdges()[0]\n"
      "with curves.sketch(curves.planes.front) as s:\n"
      "    projected=s.project(edge)\n    shifted=s.offset(projected,2*mm,construction=True)\n"
      "    spline=s.spline([(20*mm,0),(25*mm,5*mm),(30*mm,0)])\n"
      "    point=s.to_model(s.to_sketch((.01,.02,.03)))")
    assert r("(len(projected),len(shifted),spline is not None)") == [1,1,True]
    assert r("list(point)") == pytest.approx([.01,.02,.03])
    assert r("[seg.as_('ISketchArc').GetRadius()/mm for seg in (projected[0],shifted[0])]") == pytest.approx([10,12])
    assert r("[seg.ConstructionGeometry for seg in (projected[0],shifted[0])]") == [False,True]


@pytest.mark.parametrize("op,expected", [("add",6000),("intersect",2000),("subtract",2000)])
def test_combine(r, op, expected):
    r(NEW_PART.format(name="boolean") + "opened.append(boolean)\n"
      "for x in (0,10*mm):\n"
      "    with boolean.sketch(boolean.planes.front) as s:\n        s.corner_rect((x,0),(x+20*mm,20*mm))\n"
      "    boolean.extrude(s,10*mm,merge=False)\n"
      "bodies=boolean.bodies()\n"
      + ("boolean.combine(bodies[1:],operation='subtract',main=bodies[0])" if op=="subtract"
         else f"boolean.combine(bodies,operation={op!r})"))
    assert volume_mm3(r, "boolean") == expected
    assert r("len(boolean.bodies())") == 1


@pytest.mark.parametrize("kind,count", [("mirror",2),("linear",3),("circular",5)])
def test_patterns(r, kind, count):
    code = NEW_PART.format(name="pattern") + "opened.append(pattern)\n"
    code += "with pattern.sketch(pattern.planes.front) as s:\n    s.rect((0,0),60*mm,40*mm)\n"
    code += "pattern.extrude(s,10*mm)\n"
    code += "with pattern.sketch(pattern.faces.normal(Z).largest()) as s:\n    s.circle((10*mm,0),2*mm)\n"
    code += "seed=pattern.cut(s)\n"
    if kind == "mirror":
        code += "pattern.mirror(seed,pattern.planes.right)"
    elif kind == "linear":
        code += "pattern.linear_pattern(seed,pattern.edges.parallel(X).largest(),3,5*mm)"
    else:
        code += ("with pattern.sketch(pattern.planes.front) as s:\n    s.circle((0,0),1*mm)\n"
                 "pattern.cut(s,reverse=True)\n"
                 "pattern.circular_pattern(seed,pattern.faces.cylindrical().smallest(),4)")
    r(code)
    assert r("len(pattern.faces.cylindrical())") == count
    removed = math.pi*10*(4*(count if kind!="circular" else 4)+(1 if kind=="circular" else 0))
    assert volume_mm3(r, "pattern") == round(24000-removed)


def test_spatial_sketch(r):
    r(NEW_PART.format(name="spatial") + "opened.append(spatial)\n"
      "with spatial.sketch3d() as s:\n"
      "    line=s.line((0,0,0),(.01,.02,.03))\n"
      "    spline=s.spline([(.01,.02,.03),(.02,.03,.05),(.04,.01,.06)])\n"
      "    point=s.point((.1,.2,.3))\n"
      "end=line.as_('ISketchLine').GetEndPoint2()")
    assert r("s.feature.GetTypeName2()") == "3DProfileFeature"
    assert r("[end.X,end.Y,end.Z]") == pytest.approx([.01,.02,.03])
    assert r("[point.X,point.Y,point.Z]") == pytest.approx([.1,.2,.3])


@pytest.mark.parametrize("cut", [False, True])
def test_sweep(r, cut):
    code = NEW_PART.format(name="swept") + "opened.append(swept)\n"
    if cut:
        code += "with swept.sketch(swept.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\nswept.extrude(s,30*mm)\n"
    code += ("with swept.sketch(swept.planes.front) as s:\n    s.circle((0,0),3*mm)\n"
             "with swept.sketch3d() as path:\n    path.line((0,0,0),(0,0,30*mm))\n"
             f"f=swept.sweep(s,path,cut={cut!r})")
    r(code)
    expected = math.pi*9*30
    assert r("swept.mass['volume']/mm**3") == pytest.approx(48000-expected if cut else expected, abs=.01)
    assert r("f.GetTypeName2()") == ("SweepCut" if cut else "Sweep")


@pytest.mark.parametrize("cut", [False, True])
def test_loft(r, cut):
    code = NEW_PART.format(name="lofted") + "opened.append(lofted)\n"
    if cut:
        code += "with lofted.sketch(lofted.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\nlofted.extrude(s,30*mm)\n"
    code += ("plane=lofted.offset_plane(lofted.planes.front,30*mm)\n"
             "with lofted.sketch(lofted.planes.front) as s:\n    s.circle((0,0),3*mm)\n"
             "with lofted.sketch(plane) as t:\n    t.circle((0,0),6*mm)\n"
             f"f=lofted.loft([s,t],cut={cut!r})")
    r(code)
    expected = 630*math.pi
    assert r("lofted.mass['volume']/mm**3") == pytest.approx(48000-expected if cut else expected, abs=.5)
    assert r("f.GetTypeName2()") == ("BlendCut" if cut else "Blend")


def test_polyhedron(r):
    r(NEW_PART.format(name="poly") + "opened.append(poly)\n"
      "a,b,c,d=(0,0,0),(.02,0,0),(0,.02,0),(0,0,.02)\n"
      "f=poly.polyhedron([(a,c,b),(a,b,d),(a,d,c),(b,c,d)],name='Tetra')")
    assert r("poly.mass['volume']/mm**3") == pytest.approx(8000/6)
    assert r("(len(poly.bodies()),len(poly.faces),f.Name)") == [1,4,"Tetra"]


def test_reference_midplane(r):
    r(NEW_PART.format(name="midplane") + "opened.append(midplane)\n"
      "other=midplane.offset_plane(midplane.planes.front,20*mm)\n"
      "c=swconst.swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_MidPlane\n"
      "plane=midplane.reference_plane([(midplane.planes.front,c,0),(other,c,0)])\n"
      "with midplane.sketch(plane) as s:\n    s.circle((0,0),3*mm)\n"
      "midplane.extrude(s,1*mm)")
    assert r("[v/mm for v in midplane.bodies()[0].GetBodyBox()]") == pytest.approx([-3,-3,10,3,3,11])


@pytest.mark.parametrize("kind,expected", [("ellipse",500*math.pi),("polygon",1500*math.sqrt(3))])
def test_sketch_shapes(r, kind, expected):
    code = NEW_PART.format(name="shape") + "opened.append(shape)\n"
    code += "with shape.sketch(shape.planes.front) as s:\n"
    code += ("    s.ellipse((0,0),(10*mm,0),(0,5*mm))\n" if kind=="ellipse"
             else "    s.polygon((0,0),(10*mm,0),6)\n")
    r(code+"shape.extrude(s,10*mm)")
    assert r("shape.mass['volume']/mm**3") == pytest.approx(expected,abs=1)


@pytest.mark.parametrize("inscribed,area,box", [
    (True, 1.5 * math.sqrt(3) * 36, [6, 6 * math.sqrt(3) / 2]),     # corners on r=6: across corners 12
    (False, 2 * math.sqrt(3) * 36, [6, 12 / math.sqrt(3)]),        # flats on r=6: across flats 12 (nut)
])
def test_polygon_inscribed_and_circumscribed(r, inscribed, area, box):
    # Point (6, 0) on the front plane: a corner when inscribed, the middle of a flat otherwise.
    r(NEW_PART.format(name="hexpart") + "opened.append(hexpart)\n"
      f"with hexpart.sketch(hexpart.planes.front) as s:\n    s.polygon((0,0),(6*mm,0),6,inscribed={inscribed})\n"
      "hexpart.extrude(s,1*mm)")
    assert r("hexpart.mass['volume']/mm**3") == pytest.approx(area, rel=1e-9)
    assert r("[v/mm for v in hexpart.bodies()[0].GetBodyBox()][3:5]") == pytest.approx(box, rel=1e-9)


def test_rib(r):
    r(NEW_PART.format(name="ribpart") + "opened.append(ribpart)\n"
      "with ribpart.sketch(ribpart.planes.top) as s:\n    s.rect((0,0),100*mm,50*mm)\n"
      "ribpart.extrude(s,12*mm)\n"
      "with ribpart.sketch(ribpart.faces.normal(Y).largest()) as s:\n    s.circle((0,0),15*mm)\n"
      "ribpart.extrude(s,33*mm)\n"
      "before=ribpart.mass['volume']\n"
      "with ribpart.sketch(ribpart.planes.front) as s:\n    s.line((-50*mm,12*mm),(-15*mm,32*mm))\n"
      "f=ribpart.rib(s,8*mm)")
    assert r("(f.GetTypeName2(),len(ribpart.bodies()))") == ["Rib",1]
    assert r("(ribpart.mass['volume']-before)/mm**3") == pytest.approx(2828.8887286,abs=.05)


def test_cut_direction_found_from_a_plane_beside_the_part(r):
    # Sketch on a plane 5 mm above a 10 mm block, blind cut 8 mm: only one direction reaches the
    # block (3 mm of it). Explicit directions are honoured; the default finds the working one.
    r(NEW_PART.format(name="cutside") + "opened.append(cutside)\n"
      "from swpy.build import FeatureError\n"
      "with cutside.sketch(cutside.planes.top) as s:\n    s.rect((0,0),20*mm,20*mm)\n"
      "cutside.extrude(s,10*mm)\n"
      "above=cutside.offset_plane(cutside.planes.top,15*mm)\n"
      "results={}\n"
      "for rev in (False, True):\n"
      "    with cutside.sketch(above) as s:\n        s.circle((0,0),3*mm)\n"
      "    n=len(cutside.features()); v=cutside.mass['volume']\n"
      "    try:\n        cutside.cut(s,8*mm,reverse=rev); results[rev]=round((v-cutside.mass['volume'])/mm**3,3)\n"
      "        cutside.doc.EditUndo2(1)\n"
      "    except FeatureError as e:\n"
      "        results[rev]=[str(e), len(cutside.features())-n, cutside.doc.SelectionManager.GetSelectedObjectCount2(-1)]\n"
      "with cutside.sketch(above) as s:\n    s.circle((0,0),3*mm)\n"
      "v=cutside.mass['volume']; n=len(cutside.features())\n"
      "f=cutside.cut(s,8*mm)\n"
      "auto=[round((v-cutside.mass['volume'])/mm**3,3), len(cutside.features())-n, f.GetTypeName2()]")
    results = r("[results[False], results[True]]")
    failed = [x for x in results if isinstance(x, list)]
    assert len(failed) == 1 and "other direction" in failed[0][0] and failed[0][1:] == [0, 0]
    assert [x for x in results if not isinstance(x, list)] == [pytest.approx(84.823, abs=1e-3)]
    assert r("auto") == [pytest.approx(84.823, abs=1e-3), 1, "ICE"]


GEAR_AREA = (
    "import math\nfrom swpy.build import gear_outline\n"
    "def gear_area(m, z, **kw):\n"
    "    pts = []\n"
    "    for kind, *d in gear_outline(m, z, points=400, **kw):\n"
    "        if kind == 'arc':\n"
    "            r = math.hypot(*d[0]); a0 = math.atan2(d[0][1], d[0][0]); a1 = math.atan2(d[1][1], d[1][0])\n"
    "            a1 += 2 * math.pi if a1 < a0 else 0\n"
    "            pts += [(r * math.cos(a0 + (a1 - a0) * i / 400), r * math.sin(a0 + (a1 - a0) * i / 400)) for i in range(400)]\n"
    "        else:\n"
    "            pts += list(d[0] if kind == 'spline' else d)[:-1]\n"
    "    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2\n")


def test_gear_external_and_internal(r):
    # Volumes against a dense polygon of the same outline: flanks, tip/root arcs and closure as drawn.
    r(NEW_PART.format(name="gearpart") + "opened.append(gearpart)\n" + GEAR_AREA +
      "with gearpart.sketch(gearpart.planes.top) as s:\n    s.gear((0, 0), 1 * mm, 24)\n"
      "gearpart.extrude(s, 10 * mm)\n"
      "ext = (gearpart.mass['volume'], gear_area(1 * mm, 24) * 10 * mm, len(s.segments))\n"
      "with gearpart.sketch(gearpart.planes.front) as s:\n    s.circle((0, 0), 37 * mm)\n"
      "    s.gear((0, 0), 1 * mm, 64, addendum=1.25, dedendum=1.0, rotation=math.pi / 64)\n"
      "gearpart.extrude(s, 5 * mm, merge=False)\n"
      "ring = gearpart.mass['volume'] - ext[0]\n"
      "inner = (ring, (math.pi * (37 * mm) ** 2 - gear_area(1 * mm, 64, addendum=1.25, dedendum=1.0)) * 5 * mm)")
    vol, expected, segments = r("ext")
    assert segments == 24 * 4                       # two flank splines, tip and root arcs per tooth
    assert vol == pytest.approx(expected, rel=1e-4)   # 8-point splines vs exact involute: ~3e-5
    ring, expected = r("inner")
    assert ring == pytest.approx(expected, rel=1e-4)
    assert r("[f.GetErrorCode2()[0] for f in gearpart.features()[-4:]]") == [0, 0, 0, 0]


def test_rib_material_side_follows_line_direction(r):
    # The same rib drawn end-to-start: the native side misses the body; the default (None) flips it,
    # an explicit side is honoured and fails cleanly without leaving a feature behind.
    r(NEW_PART.format(name="ribside") + "opened.append(ribside)\n"
      "from swpy.build import FeatureError\n"
      "with ribside.sketch(ribside.planes.top) as s:\n    s.rect((0,0),100*mm,50*mm)\n"
      "ribside.extrude(s,12*mm)\n"
      "with ribside.sketch(ribside.faces.normal(Y).largest()) as s:\n    s.circle((0,0),15*mm)\n"
      "ribside.extrude(s,33*mm)\n"
      "before=ribside.mass['volume']\n"
      "with ribside.sketch(ribside.planes.front) as s:\n    s.line((-15*mm,32*mm),(-50*mm,12*mm))\n"
      "n=len(ribside.features())\n"
      "try:\n    ribside.rib(s,8*mm,reverse_material=False)\n    forced='built'\n"
      "except FeatureError as e:\n    forced=str(e)\n"
      "state=[len(ribside.features())-n, ribside.doc.SelectionManager.GetSelectedObjectCount2(-1)]\n"
      "f=ribside.rib(s,8*mm)")
    assert "no material side" in r("forced")
    assert r("state") == [0, 0]
    assert r("(f.GetTypeName2(),len(ribside.features())-n,len(ribside.bodies()))") == ["Rib", 1, 1]
    assert r("(ribside.mass['volume']-before)/mm**3") == pytest.approx(2828.8887286, abs=.05)


def test_temporary_geometry(r):
    r(NEW_PART.format(name="tempgeom") + "opened.append(tempgeom)\n"
      "from swpy import geometry as geo\n"
      "with tempgeom.sketch(tempgeom.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\n"
      "tempgeom.extrude(s,20*mm)\n"
      "original=tempgeom.bodies()[0]\n"
      "moved=geo.translated(original,sw,(10*mm,0,0))\n"
      "rotated=geo.rotated(moved,sw,(0,0,1),math.pi/2)")
    assert r("[v/mm for v in original.GetBodyBox()]") == pytest.approx([-10,-10,0,10,10,20])
    assert r("[v/mm for v in moved.GetBodyBox()]") == pytest.approx([0,-10,0,20,10,20])
    assert r("[v/mm for v in rotated.GetBodyBox()]") == pytest.approx([-10,0,0,10,20,20])
    for op, volume in [("add",12000),("intersect",4000),("subtract",4000)]:
        assert r(f"[x.GetMassProperties(1)[3]/mm**3 for x in geo.boolean(original,moved,{op!r})]") == pytest.approx([volume])
    assert r("len(tempgeom.bodies())") == 1
    assert volume_mm3(r,"tempgeom") == 8000
    r("face=tempgeom.faces.normal(Z).largest()\n"
      "other=tempgeom.faces.normal(X).largest()\n"
      "edge=tempgeom.edges.parallel(X).largest()\n"
      "cv=edge.GetCurve()\ncp=edge.GetCurveParams3()\n"
      "t=(cp.UMinValue+cp.UMaxValue)/2")
    assert r("geo.edge_length(edge)/mm") == pytest.approx(20)
    assert r("abs(geo.curve_tangent(cv,t)[0])") == pytest.approx(1)
    assert r("list(geo.closest_point(face,(.001,.002,.03)))") == pytest.approx([.001,.002,.02])
    assert r("geo.surface_point(face.GetSurface(),0,0)[2]") == pytest.approx(.02)
    assert r("len(geo.surface_intersections(face.GetSurface(),other.GetSurface())[0])") == 1


@pytest.mark.parametrize("both", [False,True])
def test_surface_extrude(r,both):
    r(NEW_PART.format(name="sheetpart") + "opened.append(sheetpart)\n"
      "with sheetpart.sketch(sheetpart.planes.front) as s:\n    s.line((0,0),(20*mm,0))\n"
      f"f=sheetpart.surface_extrude(s,30*mm,both={both!r})")
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(600)
    assert r("[v/mm for v in sheetpart.bodies(False)[0].GetBodyBox()]") == pytest.approx(
        [0,0,-15,20,0,15] if both else [0,0,0,20,0,30])


def test_surface_revolve(r):
    r(NEW_PART.format(name="rsurf") + "opened.append(rsurf)\n"
      "with rsurf.sketch(rsurf.planes.front) as s:\n"
      "    s.centerline((0,0),(0,30*mm))\n    s.line((10*mm,0),(10*mm,30*mm))\n"
      "f=rsurf.surface_revolve(s)")
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(600*math.pi)


def test_surface_knit(r):
    r(NEW_PART.format(name="knitted") + "opened.append(knitted)\n"
      "fs=[]\nfor a,b in [((0,0),(.02,0)),((.02,0),(.02,.02))]:\n"
      "    with knitted.sketch(knitted.planes.front) as s:\n        s.line(a,b)\n"
      "    fs.append(knitted.surface_extrude(s,30*mm))\n"
      "k=knitted.knit(fs)")
    assert r("len(knitted.bodies(False))") == 1
    assert r("sum(x.GetArea()/mm**2 for x in k.GetFaces())") == pytest.approx(1200)


def test_surface_thicken(r):
    r(NEW_PART.format(name="thickened") + "opened.append(thickened)\n"
      "with thickened.sketch(thickened.planes.front) as s:\n    s.line((0,0),(20*mm,0))\n"
      "f=thickened.surface_extrude(s,30*mm)\nthickened.thicken(f,2*mm)")
    assert volume_mm3(r,"thickened") == 1200


@pytest.mark.parametrize("kind", ["sweep","loft","planar"])
def test_more_surface_construction(r,kind):
    code = NEW_PART.format(name="newsheet") + "opened.append(newsheet)\n"
    if kind == "planar":
        code += ("with newsheet.sketch(newsheet.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
                 "f=newsheet.planar_surface(s)")
    else:
        code += "with newsheet.sketch(newsheet.planes.front) as s:\n    s.line((-10*mm,0),(10*mm,0))\n"
        if kind == "sweep":
            code += ("with newsheet.sketch3d() as path:\n    path.line((0,0,0),(0,0,30*mm))\n"
                     "f=newsheet.surface_sweep(s,path)")
        else:
            code += ("pl=newsheet.offset_plane(newsheet.planes.front,30*mm)\n"
                     "with newsheet.sketch(pl) as t:\n    t.line((-10*mm,0),(10*mm,0))\n"
                     "f=newsheet.surface_loft([s,t])")
    r(code)
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(600)
    assert r("len(newsheet.bodies(False))") == 1


@pytest.mark.parametrize("reverse",[False,True])
def test_surface_offset(r,reverse):
    r(NEW_PART.format(name="offsheet") + "opened.append(offsheet)\n"
      "with offsheet.sketch(offsheet.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=offsheet.planar_surface(s)\n"
      f"o=offsheet.surface_offset(f.GetFaces()[0],5*mm,reverse={reverse!r})")
    assert r("sum(x.GetArea()/mm**2 for x in o.GetFaces())") == pytest.approx(600)
    z=-5 if reverse else 5
    assert r("[o.GetFaces()[0].GetBox()[i]/mm for i in (2,5)]") == pytest.approx([z,z])


def test_surface_extend(r):
    r(NEW_PART.format(name="extsheet") + "opened.append(extsheet)\n"
      "from swpy import geometry as geo\n"
      "with extsheet.sketch(extsheet.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=extsheet.planar_surface(s)\n"
      "e=max(f.GetFaces()[0].GetEdges(),key=geo.edge_length)\n"
      "x=extsheet.surface_extend(e,5*mm)")
    assert r("sum(f.GetArea()/mm**2 for f in x.GetFaces())") == pytest.approx(750)


@pytest.mark.parametrize("reverse,volume,zmin,zmax",[(False,9000,5,20),(True,3000,0,5)])
def test_surface_cut(r,reverse,volume,zmin,zmax):
    r(NEW_PART.format(name="cutplane") + "opened.append(cutplane)\n"
      "with cutplane.sketch(cutplane.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "cutplane.extrude(s,20*mm)\n"
      "pl=cutplane.offset_plane(cutplane.planes.front,5*mm)\n"
      f"cutplane.surface_cut(pl,reverse={reverse!r})")
    assert volume_mm3(r,"cutplane") == volume
    assert r("[cutplane.bodies()[0].GetBodyBox()[i]/mm for i in (2,5)]") == pytest.approx([zmin,zmax])


def test_sketch_constraint(r):
    r(NEW_PART.format(name="constraintpart") + "opened.append(constraintpart)\n"
      "with constraintpart.sketch(constraintpart.planes.front) as s:\n"
      "    line=s.line((0,0),(20*mm,0))\n"
      "    rel=s.constrain(line,'horizontal')")
    assert r("rel is not None") is True
    assert r("s._sketch.RelationManager.GetRelationsCount(0)") == 1


def test_geometry_differential(r):
    r(NEW_PART.format(name="differential") + "opened.append(differential)\n"
      "from swpy import geometry as geo\n"
      "with differential.sketch(differential.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "differential.extrude(s,20*mm)\n"
      "cap=differential.faces.normal(Z).largest()\n"
      "edge=cap.GetEdges()[0]\ncv=edge.GetCurve()\ncp=edge.GetCurveParams3()\n"
      "t=(cp.UMinValue+cp.UMaxValue)/2")
    assert r("geo.curve_curvature(cv,t)") == pytest.approx(100)
    assert r("len(geo.curve_derivatives(cv,t,2))") == 3
    assert r("list(geo.surface_normal(cap.GetSurface(),0,0))") == pytest.approx([0,0,1])


def test_tracking_ids(r):
    r(NEW_PART.format(name="tracked") + "opened.append(tracked)\n"
      "from swpy import geometry as geo\n"
      "with tracked.sketch(tracked.planes.front) as s:\n    s.rect((0,0),40*mm,20*mm)\n"
      "tracked.extrude(s,10*mm,merge=False)\n"
      "with tracked.sketch(tracked.planes.front) as s:\n    s.rect((0,0),10*mm,40*mm)\n"
      "tracked.extrude(s,20*mm,merge=False)\n"
      "target=next(b for b in tracked.bodies() if b.GetBodyBox()[3]-b.GetBodyBox()[0]>.039)\n"
      "tool=next(b for b in tracked.bodies() if b!=target)\n"
      "t=target.Copy()\nq=tool.Copy()\n"
      "tracker=geo.Tracker(sw,'SwPy.tests.tracking')\n"
      "top=next(f for f in t.GetFaces() if abs(f.GetBox()[2]-.01)<1e-8 and abs(f.GetBox()[5]-.01)<1e-8)\n"
      "edge=next(e for e in top.GetEdges() if abs(geo.edge_length(e)-.04)<1e-8)\n"
      "vertex=t.GetVertices()[0]\n"
      "assert tracker.ids(top)==[]\n"
      "tracker.set(t,101)\ntracker.set(q,102)\ntracker.set(top,200)\ntracker.set(top,201)\n"
      "tracker.set(edge,301)\ntracker.set(vertex,401)\n"
      "assert tracker.ids(top)==[201]\n"
      "assert tracker.find(t,401,'vertex')==[vertex]\n"
      "split=geo.boolean(t,q,'subtract')\nmerged=geo.boolean(t,q,'add')")
    assert r("len(tracker.find(split,101,'body'))") == 2
    assert r("sorted(f.GetArea()/mm**2 for f in tracker.find(split,201))") == pytest.approx([300,300])
    assert r("sorted(geo.edge_length(e)/mm for e in tracker.find(split,301,'edge'))") == pytest.approx([15,15])
    assert r("sorted(tracker.ids(merged[0]))") == [101,102]
    assert r("tracker.ids(top)") == [201]
    r("tracker.remove(top)")
    assert r("tracker.ids(top)") == []


def test_curve_surface_intersections(r):
    r("from swpy import geometry as geo\n"
      "m=sw.GetModeler()\n"
      "plane=m.CreatePlanarSurface2([0.,0.,.01],[0.,0.,1.],[1.,0.,0.])\n"
      "line=m.CreateLine([0.,0.,0.],[0.,0.,1.])\n"
      "hits=geo.curve_surface_intersections(plane,line,bounds=((0,0,0),(0,0,.02)))")
    assert r("len(hits)") == 1
    assert r("hits[0][0]") == pytest.approx([0,0,.01])
    assert r("hits[0][1]") == pytest.approx(.01)
    assert r("hits[0][2]") == pytest.approx([0,0])
    assert r("geo.curve_surface_intersections(plane,line,bounds=((0,0,.02),(0,0,.03)))") == []
    r("try:\n    geo.curve_surface_intersections(plane,line)\n"
      "except ValueError:\n    pass\nelse:\n    raise AssertionError('unbounded curve accepted')")


def test_curve_intersection_after_rebuild(r):
    r(NEW_PART.format(name="refpart") + "opened.append(refpart)\n"
      "from swpy import geometry as geo\nfrom swpy.compat import PersistentReference,safe_entity\n"
      "with refpart.sketch(refpart.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "refpart.extrude(s,20*mm)\n"
      "edge=refpart.edges.parallel(Z).largest()\n"
      "ref=PersistentReference(refpart.doc,edge)\nsafe=safe_entity(edge)\nsnapshot=edge.GetCurve().Copy()\n"
      "pl=refpart.offset_plane(refpart.planes.front,10*mm)\n"
      "with refpart.sketch(pl) as s:\n    s.rect((0,0),60*mm,60*mm)\n"
      "sheet=refpart.planar_surface(s)\nsurface=sheet.GetFaces()[0].GetSurface()\n"
      "curves=[safe.GetCurve(),ref.resolve().GetCurve(),snapshot]\n"
      "hits=[geo.curve_surface_intersections(surface,c) for c in curves]")
    assert r("[len(h) for h in hits]") == [1,1,1]
    for point in r("[h[0][0] for h in hits]"):
        assert point == pytest.approx([.01,.015,.01])


def test_trimmed_face_intersections(r):
    r(NEW_PART.format(name="trimmed") + "opened.append(trimmed)\n"
      "from swpy import geometry as geo\n"
      "with trimmed.sketch(trimmed.planes.front) as s:\n"
      "    s.rect((0,0),40*mm,40*mm)\n    s.circle((0,0),5*mm)\n"
      "f=trimmed.planar_surface(s)\n"
      "with trimmed.sketch(trimmed.planes.right) as s:\n    s.rect((0,0),60*mm,60*mm)\n"
      "h=trimmed.planar_surface(s)\n"
      "face=f.GetFaces()[0]\nother=h.GetFaces()[0]\n"
      "curves=geo.face_face_intersections(face,other)\n"
      "def curve_length(c):\n    ok,lo,hi,_,_=c.GetEndParams(0.,0.,False,False)\n    assert ok\n    return c.GetLength3(lo,hi)/mm\n"
      "hits=[hit[0] for e in face.GetEdges() for hit in geo.edge_face_intersections(e,other)]")
    assert r("[geo.contains_point(face,p) for p in [(0,0,0),(.01,0,0),(.03,0,0),(.01,0,.005),(.005,0,0)]]") == [False,True,False,False,True]
    assert r("sorted(curve_length(c) for c in curves)") == pytest.approx([15,15])
    assert r("sorted(p[1]/mm for p in hits)") == pytest.approx([-20,-5,5,20])


def test_fill_surface(r):
    r(NEW_PART.format(name="filled") + "opened.append(filled)\n"
      "with filled.sketch(filled.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=filled.fill_surface(s)")
    assert r("f.GetTypeName2()") == "FillRefSurface"
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(600)


@pytest.mark.parametrize("inside,sew", [(True, False), (False, False), (True, True)])
def test_surface_trim(r, inside, sew):
    r(NEW_PART.format(name="trimpart") + "opened.append(trimpart)\n"
      "with trimpart.sketch(trimpart.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\n"
      "base=trimpart.planar_surface(s)\n"
      "with trimpart.sketch(trimpart.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "tool_name=s.feature.Name\n"
      f"f=trimpart.surface_trim(s,[{(.002,.002,0) if inside else (.015,.015,0)!r}],sew={sew!r})")
    expected = math.pi*100 if inside else 1600-math.pi*100
    assert r("f.GetTypeName2()") == "TrimRefSurface"
    assert r("sum(x.GetArea()/mm**2 for b in trimpart.bodies(False) for x in b.GetFaces())") == pytest.approx(expected)
    assert r("tool_name in [x.Name for x in f.GetParents()]")
    r("sk=trimpart.doc.FeatureByName(tool_name)\n"
      "sk.Select2(False,0)\ntrimpart.doc.EditSketch()\n"
      "assert sk.GetSpecificFeature2().GetSketchSegments()[0].as_('ISketchArc').SetRadius(12*mm)\n"
      "trimpart.doc.SketchManager.InsertSketch(True)\n"
      "assert trimpart.doc.ForceRebuild3(False)")
    expected = math.pi*144 if inside else 1600-math.pi*144
    assert r("sum(x.GetArea()/mm**2 for b in trimpart.bodies(False) for x in b.GetFaces())") == pytest.approx(expected)


def test_surface_trim_multiple_regions(r):
    r(NEW_PART.format(name="multipieces") + "opened.append(multipieces)\n"
      "with multipieces.sketch(multipieces.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\n"
      "multipieces.planar_surface(s)\n"
      "with multipieces.sketch(multipieces.planes.front) as s:\n"
      "    s.circle((-10*mm,0),5*mm)\n    s.circle((10*mm,0),5*mm)\n"
      "f=multipieces.surface_trim(s,[(-10*mm,0,0),(10*mm,0,0)])")
    assert r("f.GetTypeName2()") == "TrimRefSurface"
    assert r("sorted(sum(x.GetArea()/mm**2 for x in b.GetFaces()) for b in multipieces.bodies(False))") == pytest.approx([math.pi*25]*2)
    assert r("multipieces.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mutual,sew", [(False, False), (True, False), (True, True)])
def test_surface_trim_by_surface(r, mutual, sew):
    r(NEW_PART.format(name="surfaces") + "opened.append(surfaces)\n"
      "with surfaces.sketch(surfaces.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\n"
      "base=surfaces.planar_surface(s)\n"
      "with surfaces.sketch(surfaces.planes.right) as s:\n    s.rect((0,0),60*mm,60*mm)\n"
      "tool=surfaces.planar_surface(s)\n"
      "surfaces.doc.ShowNamedView2('*Front',1)\n"
      f"f=surfaces.surface_trim({'[base,tool]' if mutual else 'tool'},"
      f"{[(.01,.005,0),(0,.005,.01)] if mutual else [(.01,.005,0)]!r},mutual={mutual!r},sew={sew!r})")
    assert r("f.GetTypeName2()") == "TrimRefSurface"
    assert r("sorted(sum(x.GetArea()/mm**2 for x in b.GetFaces()) for b in surfaces.bodies(False))") == pytest.approx([2600] if mutual else [800,3600])
    assert r("surfaces.doc.ForceRebuild3(False)") is True


def test_surface_untrim(r):
    r(NEW_PART.format(name="untrimmed") + "opened.append(untrimmed)\n"
      "with untrimmed.sketch(untrimmed.planes.front) as s:\n"
      "    s.rect((0,0),40*mm,40*mm)\n    s.circle((0,0),5*mm)\n"
      "base=untrimmed.planar_surface(s)\n"
      "f=untrimmed.surface_untrim(base.GetFaces()[0])")
    assert r("f.GetTypeName2()") == "UnTrimRefSurf"
    assert r("sum(x.GetArea()/mm**2 for b in untrimmed.bodies(False) for x in b.GetFaces())") == pytest.approx(1600)
    assert r("untrimmed.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mode,reverse", [("tangent",False),("normal",False),("sweep",False),("normal",True),("sweep",True)])
@pytest.mark.shared_doc
def test_ruled_surface(r, mode, reverse):
    r(based("ruled", NEW_PART.format(name="ruled") + "opened.append(ruled)\n") +
      "from swpy import geometry as geo\n"
      "with ruled.sketch(ruled.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "base=ruled.planar_surface(s)\n"
      "edge=max(base.GetFaces()[0].GetEdges(),key=geo.edge_length)\n"
      f"f=ruled.ruled_surface(edge,10*mm,mode={mode!r},direction={(0,0,1) if mode=='sweep' else None!r},reverse={reverse!r})")
    assert r("f.GetTypeName2()") == "RuledSrfFromEdge"
    assert r("sorted(sum(x.GetArea()/mm**2 for x in b.GetFaces()) for b in ruled.bodies(False))") == pytest.approx([300,600])
    if mode != "tangent":
        assert r("[min(b.GetBodyBox()[2] for b in ruled.bodies(False))/mm,max(b.GetBodyBox()[5] for b in ruled.bodies(False))/mm]") == pytest.approx([-10,0] if reverse else [0,10])


@pytest.mark.parametrize("kind", ["horizontal","vertical","radius","diameter"])
@pytest.mark.shared_doc
def test_sketch_dimension(r, kind):
    r(based("dimpart", NEW_PART.format(name="dimpart") + "opened.append(dimpart)\n") +
      "old_pref=sw.GetUserPreferenceToggle(10)\n"
      "with dimpart.sketch(dimpart.planes.top) as s:\n"
      + ("    seg=s.line((0,0),(20*mm,0))\n" if kind=="horizontal" else
         "    seg=s.line((0,0),(0,20*mm))\n" if kind=="vertical" else
         "    seg=s.circle((0,0),5*mm)\n")
      + f"    dim=s.dimension(seg,(15*mm,15*mm),kind={kind!r},value=16*mm)\n"
      "    actual=seg.GetLength() if dim is not None and seg.GetType()==0 else seg.as_('ISketchArc').GetRadius()\n")
    assert r("dim.SystemValue/mm") == pytest.approx(16)
    assert r("actual/mm") == pytest.approx(8 if kind=="diameter" else 16)
    assert r("sw.GetUserPreferenceToggle(10)==old_pref") is True
    assert r("dimpart.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("corner", ["fillet","chamfer"])
def test_sketch_corner(r, corner):
    r(NEW_PART.format(name="cornerpart") + "opened.append(cornerpart)\n"
      "with cornerpart.sketch(cornerpart.planes.front) as s:\n"
      "    l1=s.line((0,0),(20*mm,0))\n"
      "    l2=s.line((20*mm,0),(20*mm,20*mm))\n"
      f"    seg=s.{corner}([l1,l2],3*mm)\n"
      + ("    actual=seg.as_('ISketchArc').GetRadius()\n" if corner=="fillet" else
         "    actual=seg.GetLength()\n"))
    assert r("actual/mm") == pytest.approx(3 if corner=="fillet" else 3*math.sqrt(2))
    assert r("cornerpart.doc.ForceRebuild3(False)") is True


def test_reference_axis_and_coordinate_system(r):
    r(NEW_PART.format(name="datumpart") + "opened.append(datumpart)\n"
      "axis=datumpart.reference_axis([datumpart.planes.front,datumpart.planes.right])\n"
      "cs=datumpart.coordinate_system((10*mm,20*mm,30*mm),rotation=(0,0,math.pi/2))\n"
      "matrix=cs.GetDefinition().Transform.ArrayData")
    assert r("axis.GetTypeName2()") == "RefAxis"
    assert r("cs.GetTypeName2()") == "CoordSys"
    assert r("matrix[:12]") == pytest.approx([0,1,0,-1,0,0,0,0,1,.01,.02,.03],abs=1e-9)
    assert r("datumpart.doc.ForceRebuild3(False)") is True


def test_reference_points(r):
    r(NEW_PART.format(name="pointpart") + "opened.append(pointpart)\n"
      "with pointpart.sketch3d() as s:\n"
      "    s.point((10*mm,20*mm,30*mm))\n"
      "    s.line((0,0,0),(40*mm,0,0))\n"
      "pt=s.feature.GetSpecificFeature2().GetSketchPoints2()\n"
      "pt=next(x for x in pt if abs(x.Z-30*mm)<1e-8)\n"
      "points=pointpart.reference_points(pt)\n"
      "curve=s.feature.GetSpecificFeature2().GetSketchSegments()[0]\n"
      "points+=pointpart.reference_points(curve,kind='along_curve',distance=10*mm)\n"
      "points+=pointpart.reference_points(curve,kind='along_curve',percent=50)\n"
      "points+=pointpart.reference_points(curve,kind='along_curve',count=3)\n"
      "coords=[f.GetSpecificFeature2().GetRefPoint().ArrayData for f in points]")
    coords = r("coords")
    assert len(coords) == 6
    for xyz, expected in zip(coords, [[.01,.02,.03],[.01,0,0],[.02,0,0],[.01,0,0],[.02,0,0],[.03,0,0]]):
        assert xyz == pytest.approx(expected)
    assert r("pointpart.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mode", ["trim", "extend", "split", "closed_split"])
@pytest.mark.shared_doc
def test_sketch_segment_edit(r, mode):
    r(based("edited", NEW_PART.format(name="edited") + "opened.append(edited)\n") +
      "with edited.sketch(edited.planes.top) as s:\n"
      + {
          "trim": "    l=s.line((0,0),(40*mm,0))\n    s.line((15*mm,-10*mm),(15*mm,10*mm))\n    s.trim(l,(30*mm,0))\n",
          "extend": "    l=s.line((0,0),(20*mm,0))\n    s.line((40*mm,-10*mm),(40*mm,10*mm))\n    s.extend(l,(19*mm,0))\n",
          "split": "    l=s.line((0,0),(40*mm,0))\n    s.split(l,(15*mm,0))\n",
          "closed_split": "    l=s.circle((0,0),10*mm)\n    s.split(l,(10*mm,0),second=(-10*mm,0))\n",
        }[mode] + "    lengths=sorted(x.GetLength()/mm for x in s.segments)\n")
    expected = {"trim":[15,20],"extend":[20,40],"split":[15,25],"closed_split":[10*math.pi]*2}[mode]
    assert r("lengths") == pytest.approx(expected)


def test_sketch_slot(r):
    r(NEW_PART.format(name="slotpart") + "opened.append(slotpart)\n"
      "with slotpart.sketch(slotpart.planes.front) as s:\n"
      "    s.slot((0,0),(30*mm,0),10*mm)\n"
      "slotpart.extrude(s,10*mm)")
    assert r("slotpart.mass['volume']/mm**3") == pytest.approx((300+25*math.pi)*10)


def test_sketch_fully_define(r):
    r(NEW_PART.format(name="defined") + "opened.append(defined)\n"
      "old=sw.GetUserPreferenceToggle(10)\n"
      "with defined.sketch(defined.planes.front) as s:\n"
      "    s.rect((20*mm,30*mm),20*mm,30*mm)\n"
      "    result=s.fully_define()\n    status=s._sketch.GetConstrainedStatus()")
    assert r("result and status==3 and sw.GetUserPreferenceToggle(10)==old") is True


def test_temporary_primitives(r):
    r("from swpy import geometry as geo\n"
      "box=geo.box(sw,(0,0,0),(.02,.03,.04))\n"
      "cylinder=geo.cylinder(sw,(0,0,0),.01,.03)\n"
      "cone=geo.cone(sw,(0,0,0),.01,.03)\n"
      "frustum=geo.cone(sw,(0,0,0),.01,.03,top_radius=.005)")
    assert r("[b.GetMassProperties(1)[3]/mm**3 for b in (box,cylinder,cone,frustum)]") == pytest.approx([24000,3000*math.pi,1000*math.pi,1750*math.pi])
    assert r("list(box.GetBodyBox())") == pytest.approx([-.01,-.015,0,.01,.015,.04])


def test_analytic_geometry(r):
    r("from swpy import geometry as geo\n"
      "line=geo.line(sw,(0,0,0),(0,0,1))\n"
      "arc=geo.arc(sw,(0,0,0),.01,(.01,0,0),(0,.01,0))\n"
      "ellipse=geo.ellipse(sw,(0,0,0),.02,.01)\n"
      "surfaces=[geo.plane(sw,(0,0,.01)),geo.cylindrical_surface(sw,(0,0,0),.01),"
      "geo.conical_surface(sw,(0,0,0),.01,.2),geo.spherical_surface(sw,(0,0,0),.01),"
      "geo.toroidal_surface(sw,(0,0,0),.02,.005)]\n"
      "ok,lo,hi,_,_=arc.GetEndParams(0.,0.,False,False)")
    assert r("[line.Identity(),arc.Identity(),ellipse.Identity()]") == [3001,3002,3003]
    assert r("arc.IsTrimmedCurve()") is True
    assert r("arc.GetLength3(lo,hi)/mm") == pytest.approx(5*math.pi)
    assert r("[s.Identity() for s in surfaces]") == [4001,4002,4003,4004,4005]
    assert r("geo.curve_surface_intersections(surfaces[0],line,bounds=((0,0,0),(0,0,.02)))[0][0]") == pytest.approx([0,0,.01])


def test_body_interference(r):
    r("from swpy import geometry as geo\n"
      "a=geo.box(sw,(0,0,0),(.02,.02,.02))\n"
      "b=geo.box(sw,(.01,0,0),(.02,.02,.02))\n"
      "hit,fa,fb,overlap=geo.interference(sw,a,b)")
    assert r("hit") is True
    assert r("sum(b.GetMassProperties(1)[3]/mm**3 for b in overlap)") == pytest.approx(4000)


def test_direct_body_edit(r):
    r(NEW_PART.format(name="direct") + "opened.append(direct)\n"
      "with direct.sketch(direct.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "direct.extrude(s,10*mm)\n"
      "f=direct.move_copy_body(direct.bodies(),(30*mm,0,0),copies=1)")
    assert r("f.GetTypeName2()") == "MoveCopyBody"
    assert r("len(direct.bodies())") == 2
    assert r("sorted(b.GetBodyBox()[0]/mm for b in direct.bodies())") == pytest.approx([-10,20])
    assert r("direct.delete_bodies(max(direct.bodies(),key=lambda b:b.GetBodyBox()[0])).GetTypeName2()") == "DeleteBody"
    assert r("len(direct.bodies())") == 1
    assert r("direct.scale((2.,1.,1.)).GetTypeName2()") == "Scale"
    assert r("direct.mass['volume']/mm**3") == pytest.approx(12000)


@pytest.mark.parametrize("distance", [5,-5])
def test_offset_faces(r, distance):
    r(NEW_PART.format(name="moved") + "opened.append(moved)\n"
      "with moved.sketch(moved.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "moved.extrude(s,10*mm)\n"
      f"f=moved.offset_faces(moved.faces.normal(Z).largest(),{distance}*mm)")
    assert r("f.GetTypeName2()") == "MoveFace"
    assert r("moved.mass['volume']/mm**3") == pytest.approx(600*(10+distance))


def test_feature_edit_and_suppress(r):
    r(NEW_PART.format(name="modified") + "opened.append(modified)\n"
      "with modified.sketch(modified.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=modified.extrude(s,10*mm)\n"
      "modified.modify_feature(f,lambda data:data.SetDepth(True,20*mm))")
    assert r("modified.mass['volume']/mm**3") == pytest.approx(12000)
    r("modified.suppress(f)")
    assert r("len(modified.bodies())") == 0
    r("modified.suppress(f,suppressed=False)")
    assert r("modified.mass['volume']/mm**3") == pytest.approx(12000)


def test_helix(r):
    r(NEW_PART.format(name="helical") + "opened.append(helical)\n"
      "with helical.sketch(helical.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "f=helical.helix(s,10*mm,3)\n"
      "data=f.GetDefinition()")
    assert r("f.GetTypeName2()") == "Helix"
    assert r("[data.Pitch/mm,data.Height/mm,data.Revolution]") == pytest.approx([10,30,3])


def test_nurbs_geometry(r):
    r("from swpy import geometry as geo\n"
      "w=math.sqrt(.5)\n"
      "c=geo.bspline_curve(sw,[(0,0,0),(.01,.02,0),(.02,0,0)],2)\n"
      "arc=geo.bspline_curve(sw,[(.01,0,0),(.01,.01,0),(0,.01,0)],2,weights=[1,w,1])\n"
      "surf=geo.bspline_surface(sw,[[(0,0,0),(.02,0,0)],[(0,.03,0),(.02,.03,.01)]],1,1)\n"
      "rational=geo.bspline_surface(sw,[[(.01,0,0),(.01,.01,0),(0,.01,0)],"
      "[(.01,0,.03),(.01,.01,.03),(0,.01,.03)]],2,1,weights=[[1,w,1],[1,w,1]])\n"
      "sheet=geo.sheet_from_surface(sw,rational,(0,1),(0,1))")
    assert r("geo.curve_point(c,.5)") == pytest.approx([.01,.01,0])
    assert r("geo.curve_point(arc,.5)") == pytest.approx([.01*math.sqrt(.5)]*2+[0])
    assert r("geo.surface_point(surf,.5,.5)") == pytest.approx([.01,.015,.0025])
    assert r("geo.surface_point(rational,.5,.5)") == pytest.approx([.01*math.sqrt(.5)]*2+[.015])
    assert r("sum(f.GetArea()/mm**2 for f in sheet.GetFaces())") == pytest.approx(150*math.pi,rel=1e-4)


def test_native_sheet_operations(r):
    r("from swpy import geometry as geo\n"
      "surface=geo.plane(sw,(0,0,0))\n"
      "sheet=geo.sheet_from_surface(sw,surface,(0,.02),(0,.03))\n"
      "solid=geo.extruded_body(sw,sheet,.01)\n"
      "thick=geo.thickened_body(sw,sheet,.002)\n"
      "offset=geo.offset_surface(sw,surface,.005)\n"
      "arc=geo.arc(sw,(0,0,0),.01,(.01,0,0),(0,.01,0))\nwire=geo.wire_body(arc)")
    assert r("[solid.GetMassProperties(1)[3]/mm**3,thick.GetMassProperties(1)[3]/mm**3]") == pytest.approx([6000,1200])
    assert r("geo.surface_point(offset,0,0)") == pytest.approx([0,0,.005])
    assert r("wire.GetType()") == 2
    assert r("sheet.GetType()") == 1


@pytest.mark.parametrize("cut", [False,True])
def test_thin_extrude(r, cut):
    r(NEW_PART.format(name="thinpart") + "opened.append(thinpart)\n"
      + ("with thinpart.sketch(thinpart.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\nthinpart.extrude(s,20*mm)\n" if cut else "")
      + "with thinpart.sketch(thinpart.planes.front) as s:\n    s.line((-15*mm,0),(15*mm,0))\n"
      + f"f=thinpart.thin_extrude(s,{10 if cut else 20}*mm,4*mm,cut={cut!r},reverse={cut!r})")
    assert r("f.GetTypeName2()") == ("CutThin" if cut else "ExtruThin")
    assert r("thinpart.mass['volume']/mm**3") == pytest.approx(11200 if cut else 2400)


def test_delete_faces(r):
    r(NEW_PART.format(name="deleted") + "opened.append(deleted)\n"
      "with deleted.sketch(deleted.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "deleted.extrude(s,20*mm)\n"
      "f=deleted.delete_faces(deleted.faces.normal(Z).largest())")
    assert r("f.GetTypeName2()") == "DelFace"
    assert r("[(b.GetType(),len(b.GetFaces())) for b in deleted.bodies(False)]") == [[1,5]]


def test_draft_faces(r):
    r(NEW_PART.format(name="drafted") + "opened.append(drafted)\n"
      "with drafted.sketch(drafted.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "drafted.extrude(s,20*mm)\n"
      "f=drafted.draft_faces([f for f in drafted.faces if abs(f.Normal[2])<1e-6],drafted.faces.normal(-Z).largest(),.1)")
    assert r("f.GetTypeName2()") == "Draft"
    t=math.tan(.1)
    assert r("drafted.mass['volume']/mm**3") == pytest.approx(12000+50*t*20**2+4*t*t*20**3/3)


def test_double_distance_chamfer(r):
    r(NEW_PART.format(name="beveled") + "opened.append(beveled)\n"
      "with beveled.sketch(beveled.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "beveled.extrude(s,20*mm)\n"
      "f=beveled.chamfer(beveled.edges.parallel(Z).largest(),2*mm,distance2=3*mm)")
    assert r("f.GetTypeName2()") == "Chamfer"
    assert r("beveled.mass['volume']/mm**3") == pytest.approx(11940)


def test_project_curve_geometry(r):
    r("from swpy import geometry as geo\n"
      "surf=geo.plane(sw,(0,0,0))\n"
      "line=geo.line(sw,(.005,.002,.01),(1,0,0)).CreateTrimmedCurve2(.005,.002,.01,.015,.002,.01)\n"
      "arc=geo.arc(sw,(0,0,.01),.01,(.01,0,.01),(0,.01,.01))\n"
      "spline=geo.bspline_curve(sw,[(.005,.002,.01),(.01,.005,.012),(.015,.002,.01)],2)\n"
      "projected=[geo.project_curve(sw,q,surf,(0,0,-1)) for q in (line,arc,spline)]\n"
      "def midpoint(q):\n    ok,lo,hi,_,_=q.GetEndParams(0.,0.,False,False)\n    return geo.curve_point(q,(lo+hi)/2)")
    assert r("midpoint(projected[0])") == pytest.approx([.01,.002,0])
    assert r("midpoint(projected[1])") == pytest.approx([.01*math.sqrt(.5),.01*math.sqrt(.5),0])
    assert r("midpoint(projected[2])") == pytest.approx([.01,.0035,0])


@pytest.mark.parametrize("symmetric", [False,True])
def test_base_flange(r, symmetric):
    r(NEW_PART.format(name="sheetpart") + "opened.append(sheetpart)\n"
      "with sheetpart.sketch(sheetpart.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      f"f=sheetpart.base_flange(s,2*mm,3*mm,k_factor=.4,symmetric={symmetric!r})")
    assert r("f.GetTypeName2()") == "SMBaseFlange"
    assert r("sheetpart.mass['volume']/mm**3") == pytest.approx(2400)
    assert r("list(sheetpart.bodies()[0].GetBodyBox())") == pytest.approx([-.02,-.015,-.001 if symmetric else -.002,.02,.015,.001 if symmetric else 0])
    assert r("sheetpart.doc.ForceRebuild3(False)") is True


def ends_part(hole):
    """Block A z 0..10, block B z 30..40 (a separate body; with a dia 4 hole on the axis if hole)."""
    return (NEW_PART.format(name="ends") + "opened.append(ends)\n"
            "with ends.sketch(ends.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\n"
            "ends.extrude(s,10*mm)\n"
            "p30=ends.offset_plane(ends.planes.front,30*mm)\np20=ends.offset_plane(ends.planes.front,20*mm)\n"
            "with ends.sketch(p30) as s:\n    s.rect((0,0),20*mm,20*mm)\n" + ("    s.circle((0,0),2*mm)\n" if hole else "") +
            "ends.extrude(s,10*mm,merge=False)\nv0=ends.mass['volume']\n"
            "top=lambda: [f for f in ends.faces if abs(f.Normal[2]-1)<1e-9 and abs(f.GetBox()[5]-10*mm)<1e-9][0]\n"
            "bottom_b=lambda: [f for f in ends.faces if abs(f.Normal[2]+1)<1e-9 and abs(f.GetBox()[5]-30*mm)<1e-9][0]\n"
            "body_b=lambda: [b for b in ends.bodies() if b.GetBodyBox()[2]>25*mm][0]\n")


ENDS = ends_part(False)


@pytest.mark.parametrize("mode,added", [
    ("next", 180), ("body", 180), ("through_all", 220), ("through_all_both", 220),
    ("until_until2", 180), ("depth_until2", 135), ("cut_body", -90)])
@pytest.mark.shared_doc
def test_extrude_end_conditions(r, mode, added):
    """Up to next / up to body / through all (one way, both ways), a second direction ending at a
    surface, and a cut up to a body; a dia 6 cylinder, volumes in pi mm3. For through all, B has a
    dia 4 hole on the axis, which through all fills (up to next / body need the whole profile to end
    on the target, so their B has none)."""
    sketch = "ends.planes.front" if mode == "cut_body" else "p20" if mode in ("through_all_both", "until_until2", "depth_until2") else "top()"
    call = {"next": "ends.extrude(s,end='next')",
            "body": "ends.extrude(s,until=body_b(),end='body')",
            "through_all": "ends.extrude(s,end='through_all')",
            "through_all_both": "ends.extrude(s,both=True,end='through_all')",
            "until_until2": "ends.extrude(s,both=True,until=bottom_b(),until2=top())",
            "depth_until2": "ends.extrude(s,5*mm,both=True,until2=top())",
            "cut_body": "ends.cut(s,until=body_b(),end='body')"}[mode]
    hole = mode.startswith("through_all")
    r(based("ends", ends_part(hole), key=f"ends{hole}") + "v0=ends.mass['volume']\n"
      f"with ends.sketch({sketch}) as s:\n    s.circle((0,0),3*mm)\nf={call}")
    assert r("(ends.mass['volume']-v0)/mm**3/math.pi") == pytest.approx(added, abs=1e-6)
    assert r("len(ends.bodies())") == (2 if mode in ("cut_body", "depth_until2") else 1)   # a boss reaching B joins it
    assert r("f.GetTypeName2()") in (("Cut", "ICE") if mode == "cut_body" else ("Extrusion", "ICE"))
    assert r("ends.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("call", [
    "ends.extrude(s,10*mm,end='next')", "ends.extrude(s,end='next',both=True)",
    "ends.extrude(s,end='body')", "ends.extrude(s,until=body_b(),end='body',offset=mm)",
    "ends.extrude(s,10*mm,until2=top())", "ends.extrude(s,10*mm,both=True,depth2=mm,until2=top())",
    "ends.extrude(s,end='through_all',until2=top(),both=True)", "ends.extrude(s,end='sideways')"])
@pytest.mark.shared_doc
def test_extrude_end_conditions_rejected(r, call):
    r(based("ends", ENDS) + "with ends.sketch(top()) as s:\n    s.circle((0,0),3*mm)\nn=len(ends.features())\n"
      f"try:\n    {call}\nexcept ValueError as e:\n    err=str(e)\nelse:\n    err=None\n")
    assert r("err") is not None
    assert r("len(ends.features())") == r("n")


@pytest.mark.parametrize("mode", ["dual","start_offset","start_plane","vertex","direction","negative_start"])
@pytest.mark.shared_doc
def test_extended_extrude(r, mode):
    code = based("extended", NEW_PART.format(name="extended") + "opened.append(extended)\n")
    if mode == "start_plane":
        code += "pl=extended.offset_plane(extended.planes.front,5*mm)\n"
    elif mode in ("vertex","direction"):
        code += "with extended.sketch3d() as t:\n"
        code += ("    t.point((0,0,13*mm))\npt=t.feature.GetSpecificFeature2().GetSketchPoints2()[0]\n" if mode=="vertex" else
                 "    t.line((0,0,0),(10*mm,0,10*mm))\ndir=t.feature.GetSpecificFeature2().GetSketchSegments()[0]\n")
    code += "with extended.sketch(extended.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
    args = {"dual":"10*mm,both=True,depth2=4*mm",
            "start_offset":"10*mm,start_offset=5*mm",
            "negative_start":"10*mm,start_offset=-5*mm",
            "start_plane":"10*mm,start=pl",
            "vertex":"until=pt,end='vertex'",
            "direction":"10*mm,direction=dir"}[mode]
    r(code+f"f=extended.extrude(s,{args})")
    assert r("f.GetTypeName2()") == "Extrusion"
    expected = {"dual":[-4,10],"start_offset":[5,15],"negative_start":[-5,5],"start_plane":[5,15],"vertex":[0,13],
                "direction":[0,10/math.sqrt(2)]}[mode]
    assert r("[extended.bodies()[0].GetBodyBox()[i]/mm for i in (2,5)]") == pytest.approx(expected)
    assert r("extended.mass['volume']/mm**3") == pytest.approx(600*(expected[1]-expected[0]))
    assert r("extended.doc.ForceRebuild3(False)") is True


def test_extended_cut_scope(r):
    r(NEW_PART.format(name="scoped") + "opened.append(scoped)\n"
      "with scoped.sketch(scoped.planes.front) as s:\n"
      "    s.rect((-20*mm,0),20*mm,20*mm)\n    s.rect((20*mm,0),20*mm,20*mm)\n"
      "scoped.extrude(s,10*mm)\n"
      "with scoped.sketch(scoped.planes.front) as s:\n    s.rect((0,0),70*mm,10*mm)\n"
      "target=min(scoped.bodies(),key=lambda b:b.GetBodyBox()[0])\n"
      "scoped.cut(s,reverse=True,bodies=[target])")
    assert r("sorted(b.GetMassProperties(1)[3]/mm**3 for b in scoped.bodies())") == pytest.approx([1000,1000,4000])


def test_extended_surface_extrude(r):
    r(NEW_PART.format(name="dual_sheet") + "opened.append(dual_sheet)\n"
      "with dual_sheet.sketch(dual_sheet.planes.front) as s:\n    s.line((0,0),(20*mm,0))\n"
      "f=dual_sheet.surface_extrude(s,10*mm,both=True,depth2=4*mm,start_offset=5*mm)")
    assert r("[dual_sheet.bodies(False)[0].GetBodyBox()[i]/mm for i in (2,5)]") == pytest.approx([1,15])
    assert r("sum(f.GetArea()/mm**2 for f in dual_sheet.bodies(False)[0].GetFaces())") == pytest.approx(280)


def test_external_revolve_axis(r):
    r(NEW_PART.format(name="revolved_axis") + "opened.append(revolved_axis)\n"
      "axis=revolved_axis.reference_axis([revolved_axis.planes.front,revolved_axis.planes.right])\n"
      "with revolved_axis.sketch(revolved_axis.planes.front) as s:\n    s.rect((15*mm,10*mm),10*mm,20*mm)\n"
      "f=revolved_axis.revolve(s,math.pi,axis=axis)")
    assert r("f.GetTypeName2()") == "Revolution"
    assert r("revolved_axis.mass['volume']/mm**3") == pytest.approx(3000*math.pi)


def test_two_side_thin_wall(r):
    r(NEW_PART.format(name="twowall") + "opened.append(twowall)\n"
      "with twowall.sketch(twowall.planes.front) as s:\n    s.line((0,0),(30*mm,0))\n"
      "f=twowall.thin_extrude(s,20*mm,2*mm,wall='two_side',thickness2=4*mm)")
    assert r("twowall.mass['volume']/mm**3") == pytest.approx(3600)
    assert r("list(twowall.bodies()[0].GetBodyBox())") == pytest.approx([0,-.002,0,.03,.004,.02])


def test_base_flange_reverse(r):
    r(NEW_PART.format(name="reverse_flange") + "opened.append(reverse_flange)\n"
      "with reverse_flange.sketch(reverse_flange.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      "f=reverse_flange.base_flange(s,2*mm,3*mm,reverse=True)")
    assert r("list(reverse_flange.bodies()[0].GetBodyBox())") == pytest.approx([-.02,-.015,0,.02,.015,.002])
    assert r("reverse_flange.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("seed_only", [False,True])
def test_two_direction_pattern(r, seed_only):
    r(NEW_PART.format(name="gridpart") + "opened.append(gridpart)\n"
      "with gridpart.sketch(gridpart.planes.front) as s:\n    s.rect((0,0),100*mm,100*mm)\n"
      "gridpart.extrude(s,5*mm)\n"
      "with gridpart.sketch(gridpart.faces.normal(Z).largest()) as s:\n    s.circle((-25*mm,-25*mm),2*mm)\n"
      "seed=gridpart.cut(s)\n"
      f"f=gridpart.linear_pattern(seed,gridpart.edges.parallel(X).largest(),3,10*mm,direction2=gridpart.edges.parallel(Y).largest(),count2=2,spacing2=10*mm,seed_only2={seed_only!r})")
    assert r("f.GetTypeName2()") == "LPattern"
    assert r("len(gridpart.faces.cylindrical())") == (4 if seed_only else 6)


def test_incremental_circular_pattern(r):
    r(NEW_PART.format(name="radial") + "opened.append(radial)\n"
      "with radial.sketch(radial.planes.front) as s:\n    s.circle((0,0),50*mm)\n"
      "radial.extrude(s,5*mm)\naxis=radial.reference_axis([radial.planes.right,radial.planes.top])\n"
      "with radial.sketch(radial.faces.normal(Z).largest()) as s:\n    s.circle((30*mm,0),2*mm)\n"
      "seed=radial.cut(s)\nf=radial.circular_pattern(seed,axis,3,math.pi/4,equal_spacing=False)")
    assert r("len(radial.faces.cylindrical())") == 4
    assert r("sorted(round(abs((f.GetBox()[0]+f.GetBox()[3])/2)/mm,5) for f in radial.faces.cylindrical().radius(2*mm))") == pytest.approx([0,30/math.sqrt(2),30],abs=1e-5)


def test_partial_selection_and_ignored_options(r):
    r(NEW_PART.format(name="selection_part") + "opened.append(selection_part)\n"
      "from swpy.build import FeatureError\n"
      "with selection_part.sketch(selection_part.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=selection_part.extrude(s,10*mm)\n"
      "edge=selection_part.edges.parallel(Z).largest()\n"
      "before=len(selection_part.features())\n"
      "try:\n    selection_part.fillet([edge,None],1*mm)\nexcept FeatureError:\n    rejected=True\nelse:\n    rejected=False")
    assert r("rejected and len(selection_part.features())==before") is True
    r("try:\n    selection_part.thin_extrude(s,10*mm,2*mm,cut=True,merge=False)\nexcept ValueError:\n    rejected=True\nelse:\n    rejected=False")
    assert r("rejected") is True


@pytest.mark.parametrize("direction,zmin,zmax", [(0,0,2),(1,-2,0),(2,-2,2)])
def test_thicken_directions(r,direction,zmin,zmax):
    r(NEW_PART.format(name="thickdir") + "opened.append(thickdir)\n"
      "with thickdir.sketch(thickdir.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "sheet=thickdir.planar_surface(s)\n"
      f"f=thickdir.thicken(sheet,2*mm,direction={direction})")
    assert r("[thickdir.bodies()[0].GetBodyBox()[i]/mm for i in (2,5)]") == pytest.approx([zmin,zmax])
    assert r("thickdir.mass['volume']/mm**3") == pytest.approx(600*(zmax-zmin))


@pytest.mark.parametrize("continuity", ["contact","tangent"])
def test_fill_surface_continuity(r,continuity):
    r(NEW_PART.format(name="filled") + "opened.append(filled)\n"
      "with filled.sketch(filled.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\n    s.circle((0,0),10*mm)\n"
      "base=filled.planar_surface(s)\n"
      "edge=next(e for e in base.GetFaces()[0].GetEdges() if e.GetCurve().IsCircle())\n"
      f"f=filled.fill_surface(edge,continuity={continuity!r})")
    assert r("f.GetTypeName2()") == "FillRefSurface"
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(100*math.pi)
    assert r("filled.doc.ForceRebuild3(False)") is True


def test_multi_radius_fillet(r):
    r(NEW_PART.format(name="multi_radius") + "opened.append(multi_radius)\n"
      "with multi_radius.sketch(multi_radius.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "multi_radius.extrude(s,20*mm)\n"
      "f=multi_radius.fillet(multi_radius.edges.parallel(Z)[:2],[1*mm,2*mm],propagate=False)")
    assert r("f.GetTypeName2()") == "Fillet"
    assert r("sorted(x.GetSurface().CylinderParams[-1]/mm for x in multi_radius.faces.cylindrical())") == pytest.approx([1,2])


def test_cut_negative_start_offset(r):
    """A cut starting 5 mm behind the sketch plane (outside the block) with depth 10 removes 5 mm."""
    r(NEW_PART.format(name="negcut") + "opened.append(negcut)\n"
      "with negcut.sketch(negcut.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "negcut.extrude(s,20*mm)\n"
      "with negcut.sketch(negcut.planes.front) as s:\n    s.circle((0,0),4*mm)\n"
      "f=negcut.cut(s,10*mm,start_offset=-5*mm)")
    assert r("negcut.mass['volume']/mm**3") == pytest.approx(12000 - 16 * math.pi * 5)
    assert r("f.GetTypeName2()") in ("Cut", "ICE")


def test_cut_through_next(r):
    r(NEW_PART.format(name="nextpart") + "opened.append(nextpart)\n"
      "with nextpart.sketch(nextpart.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "nextpart.extrude(s,20*mm)\n"
      "with nextpart.sketch(nextpart.faces.normal(Z).largest()) as s:\n    s.circle((0,0),4*mm)\n"
      "f=nextpart.cut(s,end='through_next')")
    assert r("nextpart.mass['volume']/mm**3") == pytest.approx(12000-320*math.pi)


def test_thin_revolve(r):
    r(NEW_PART.format(name="thinrev") + "opened.append(thinrev)\n"
      "with thinrev.sketch(thinrev.planes.front) as s:\n"
      "    s.centerline((0,0),(0,30*mm))\n    s.line((10*mm,0),(10*mm,20*mm))\n"
      "f=thinrev.revolve(s,thickness=2*mm)")
    assert r("f.GetTypeName2()") == "RevolutionThin"
    assert r("thinrev.mass['volume']/mm**3") == pytest.approx(800*math.pi)


def test_dual_surface_revolve(r):
    r(NEW_PART.format(name="sheetrev") + "opened.append(sheetrev)\n"
      "ax=sheetrev.reference_axis([sheetrev.planes.front,sheetrev.planes.right])\n"
      "with sheetrev.sketch(sheetrev.planes.front) as s:\n    s.line((10*mm,0),(10*mm,20*mm))\n"
      "f=sheetrev.surface_revolve(s,math.pi/2,both=True,angle2=math.pi/4,axis=ax)")
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(150*math.pi)


def test_thicken_cut_feature(r):
    r(NEW_PART.format(name="thickcut") + "opened.append(thickcut)\n"
      "with thickcut.sketch(thickcut.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "thickcut.extrude(s,20*mm)\npl=thickcut.offset_plane(thickcut.planes.front,5*mm)\n"
      "with thickcut.sketch(pl) as s:\n    s.circle((0,0),4*mm)\n"
      "sheet=thickcut.planar_surface(s)\nf=thickcut.thicken(sheet,3*mm,cut=True)")
    assert r("f.GetTypeName2()") == "ThickenCut"
    assert r("thickcut.mass['volume']/mm**3") == pytest.approx(12000-48*math.pi)


def test_surface_cut_scope(r):
    r(NEW_PART.format(name="scopecut") + "opened.append(scopecut)\n"
      "with scopecut.sketch(scopecut.planes.front) as s:\n"
      "    s.rect((-20*mm,0),20*mm,20*mm)\n    s.rect((20*mm,0),20*mm,20*mm)\n"
      "scopecut.extrude(s,10*mm)\npl=scopecut.offset_plane(scopecut.planes.front,5*mm)\n"
      "target=min(scopecut.bodies(),key=lambda b:b.GetBodyBox()[0])\n"
      "f=scopecut.surface_cut(pl,bodies=[target])")
    assert r("sorted(b.GetMassProperties(1)[3]/mm**3 for b in scopecut.bodies())") == pytest.approx([2000,4000])


def test_surface_extend_point(r):
    r(NEW_PART.format(name="extpoint") + "opened.append(extpoint)\n"
      "with extpoint.sketch(extpoint.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "sheet=extpoint.planar_surface(s)\n"
      "with extpoint.sketch3d() as t:\n    t.point((20*mm,0,0))\n"
      "pt=t.feature.GetSpecificFeature2().GetSketchPoints2()[0]\n"
      "edge=max(sheet.GetFaces()[0].GetEdges(),key=lambda e:sum(v.GetPoint()[0] for v in (e.GetStartVertex(),e.GetEndVertex())))\n"
      "f=extpoint.surface_extend(edge,until=pt,linear=True)")
    assert r("f.GetTypeName2()") == "ExtendRefSurface"
    assert r("sum(f.GetArea()/mm**2 for b in extpoint.bodies(False) for f in b.GetFaces())") == pytest.approx(900,rel=1e-5)


def test_thin_sweep(r):
    r(NEW_PART.format(name="sweptthin") + "opened.append(sweptthin)\n"
      "with sweptthin.sketch(sweptthin.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "with sweptthin.sketch3d() as t:\n    t.line((0,0,0),(0,0,30*mm))\n"
      "f=sweptthin.sweep(s,t,thickness=2*mm)")
    assert r("sweptthin.mass['volume']/mm**3") == pytest.approx(1200*math.pi)


def test_loft_normal_ends(r):
    r(NEW_PART.format(name="normal_loft") + "opened.append(normal_loft)\n"
      "pl=normal_loft.offset_plane(normal_loft.planes.front,20*mm)\n"
      "with normal_loft.sketch(normal_loft.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "with normal_loft.sketch(pl) as t:\n    t.circle((0,0),6*mm)\n"
      "f=normal_loft.loft([s,t],start_normal=True,end_normal=True)\n"
      "data=f.GetDefinition()")
    assert r("[data.StartTangencyType,data.EndTangencyType]") == [1,1]
    assert r("len(normal_loft.bodies())") == 1
    assert r("normal_loft.mass['volume']/mm**3") == pytest.approx(4144.073631876,rel=1e-5)
    assert r("normal_loft.doc.ForceRebuild3(False)") is True


def test_surface_loft_normal_ends(r):
    r(NEW_PART.format(name="normal_sheet") + "opened.append(normal_sheet)\n"
      "pl=normal_sheet.offset_plane(normal_sheet.planes.front,20*mm)\n"
      "with normal_sheet.sketch(normal_sheet.planes.front) as s:\n    s.line((-10*mm,0),(10*mm,0))\n"
      "with normal_sheet.sketch(pl) as t:\n    t.line((-6*mm,5*mm),(6*mm,5*mm))\n"
      "f=normal_sheet.surface_loft([s,t],start_normal=True,end_normal=True)")
    assert r("f.GetTypeName2()") == "BlendRefSurface"
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(331.8717170419,rel=1e-5)


def test_pattern_skip(r):
    r(NEW_PART.format(name="skipped") + "opened.append(skipped)\n"
      "with skipped.sketch(skipped.planes.front) as s:\n    s.rect((0,0),100*mm,100*mm)\n"
      "skipped.extrude(s,5*mm)\n"
      "with skipped.sketch(skipped.faces.normal(Z).largest()) as s:\n    s.circle((-25*mm,-25*mm),2*mm)\n"
      "seed=skipped.cut(s)\nf=skipped.linear_pattern(seed,skipped.edges.parallel(X).largest(),4,10*mm,skip=[2])")
    assert r("len(skipped.faces.cylindrical())") == 3
    assert r("list(f.GetDefinition().SkippedItemArray)") == [2]


def test_circular_second_direction(r):
    r(NEW_PART.format(name="circtwo") + "opened.append(circtwo)\n"
      "with circtwo.sketch(circtwo.planes.front) as s:\n    s.circle((0,0),50*mm)\n"
      "circtwo.extrude(s,5*mm)\nax=circtwo.reference_axis([circtwo.planes.right,circtwo.planes.top])\n"
      "with circtwo.sketch(circtwo.faces.normal(Z).largest()) as s:\n    s.circle((30*mm,0),2*mm)\n"
      "seed=circtwo.cut(s)\n"
      "f=circtwo.circular_pattern(seed,ax,3,math.pi/4,equal_spacing=False,count2=3,angle2=math.pi/3,equal_spacing2=False)")   # count2 includes the seed
    assert r("len(circtwo.faces.cylindrical().radius(2*mm))") == 5
    assert r("circtwo.mass['volume']/mm**3") == pytest.approx((2500-5*4)*5*math.pi)


def test_bounded_spline_and_closed_curve_intersection(r):
    r("from swpy import geometry as geo\n"
      "plane=geo.plane(sw,(0,0,0))\n"
      "curve=geo.bspline_curve(sw,[(0,0,-10*mm),(10*mm,0,0),(20*mm,0,10*mm)],2)\n"
      "hits=geo.curve_surface_intersections(plane,curve)")
    assert r("curve.IsTrimmedCurve()") is False
    assert r("hits[0][0]") == pytest.approx([.01,0,0])
    assert r("hits[0][1]") == pytest.approx(.5)
    r(NEW_PART.format(name="circlehit") + "opened.append(circlehit)\n"
      "with circlehit.sketch(circlehit.planes.front) as s:\n    s.circle((0,0),10*mm)\n"
      "sheet=circlehit.planar_surface(s)\n"
      "curve=sheet.GetFaces()[0].GetEdges()[0].GetCurve()\n"
      "plane=geo.plane(sw,(0,0,0),(1,0,0),reference=(0,1,0))\n"
      "hits=geo.curve_surface_intersections(plane,curve)")
    assert r("sorted(p[1]/mm for p,t,uv in hits)") == pytest.approx([-10,10])


def test_surface_intersections_empty(r):
    r("from swpy import geometry as geo\n"
      "a=geo.plane(sw,(0,0,0))\nb=geo.plane(sw,(0,0,10*mm))")
    assert r("geo.surface_intersections(a,b)") == [[],[]]
    assert r("geo.surface_intersections(a,a)") == [[],[]]


def test_feature_edit_abort(r):
    r(NEW_PART.format(name="aborted") + "opened.append(aborted)\n"
      "with aborted.sketch(aborted.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=aborted.extrude(s,10*mm)\n"
      "def fail(data):\n    data.SetDepth(True,20*mm)\n    raise RuntimeError('intentional abort')\n"
      "try:\n    aborted.modify_feature(f,fail)\nexcept RuntimeError as e:\n    caught=str(e)\nelse:\n    caught=None")
    assert r("caught") == "intentional abort"
    assert r("aborted.mass['volume']/mm**3") == pytest.approx(6000)
    assert r("aborted.doc.ForceRebuild3(False)") is True
    r("aborted.modify_feature(f,lambda data:data.SetDepth(True,15*mm))")
    assert r("aborted.mass['volume']/mm**3") == pytest.approx(9000)


@pytest.mark.parametrize("full", [False,True])
def test_face_set_fillet(r, full):
    r(NEW_PART.format(name="facefil") + "opened.append(facefil)\n"
      "with facefil.sketch(facefil.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "facefil.extrude(s,20*mm)\n"
      + ("f=facefil.face_fillet(facefil.faces.normal(X).largest(),facefil.faces.normal(-X).largest(),center=facefil.faces.normal(Z).largest())" if full else
         "f=facefil.face_fillet(facefil.faces.normal(X).largest(),facefil.faces.normal(Z).largest(),2*mm)"))
    assert r("f.GetTypeName2()") == "Fillet"
    assert r("facefil.mass['volume']/mm**3") == pytest.approx(12000-(200-50*math.pi)*30/2 if full else 12000-(4-math.pi)*30)
    assert r("facefil.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mode", ["center","center_arc","three_point_arc","clockwise"])
@pytest.mark.shared_doc
def test_additional_slot_modes(r,mode):
    args = {
        "center":"(0,0),(15*mm,0),4*mm,mode='center'",
        "center_arc":"(0,0),(20*mm,0),4*mm,mode='center_arc',third=(0,20*mm)",
        "three_point_arc":"(20*mm,0),(0,20*mm),4*mm,mode='three_point_arc',third=(20*mm/math.sqrt(2),20*mm/math.sqrt(2))",
        "clockwise":"(0,0),(20*mm,0),4*mm,mode='center_arc',third=(0,20*mm),clockwise=True",
    }[mode]
    r(based("newslot", NEW_PART.format(name="newslot") + "opened.append(newslot)\n") +
      "with newslot.sketch(newslot.planes.front) as s:\n"
      f"    s.slot({args})\n"
      "newslot.extrude(s,10*mm)")
    length = 30 if mode=="center" else 30*math.pi if mode=="clockwise" else 10*math.pi
    assert r("newslot.mass['volume']/mm**3") == pytest.approx((4*length+4*math.pi)*10)


def test_open_base_flange(r):
    r(NEW_PART.format(name="openflange") + "opened.append(openflange)\n"
      "with openflange.sketch(openflange.planes.front) as s:\n"
      "    s.line((0,0),(20*mm,0))\n    s.line((20*mm,0),(20*mm,30*mm))\n"
      "f=openflange.base_flange(s,2*mm,3*mm,depth=40*mm,k_factor=.4)")
    assert r("f.GetTypeName2()") == "SMBaseFlange"
    assert r("list(openflange.bodies()[0].GetBodyBox())") == pytest.approx([0,0,0,.02,.03,.04])
    assert r("openflange.mass['volume']/mm**3") == pytest.approx(3702.654824574366)
    assert r("openflange.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("kind", ["bend_allowance","bend_deduction"])
def test_base_flange_allowance(r,kind):
    v=6 if kind=="bend_allowance" else 3
    r(NEW_PART.format(name="allowflange") + "opened.append(allowflange)\n"
      "with allowflange.sketch(allowflange.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      f"f=allowflange.base_flange(s,2*mm,3*mm,{kind}={v}*mm)\n"
      "allow=f.GetDefinition().GetCustomBendAllowance()")
    assert r("allow.Type") == (3 if kind=="bend_allowance" else 4)
    assert r("allow."+("BendAllowance" if kind=="bend_allowance" else "BendDeduction")+"/mm") == pytest.approx(v)
    assert r("f.GetDefinition().Thickness/mm") == pytest.approx(2)
    assert r("list(allowflange.bodies()[0].GetBodyBox())") == pytest.approx([-.02,-.015,-.002,.02,.015,0])
    assert r("allowflange.bodies()[0].GetMassProperties(1)[3]/mm**3") == pytest.approx(2400)
    assert r("allowflange.mass['volume']/mm**3") == pytest.approx(2400)


@pytest.mark.parametrize("mode", ["patch","fill"])
def test_delete_face_heal(r,mode):
    r(NEW_PART.format(name="healed") + "opened.append(healed)\n"
      "with healed.sketch(healed.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "healed.extrude(s,20*mm)\n"
      + ("with healed.sketch(healed.faces.normal(Z).largest()) as s:\n    s.circle((0,0),4*mm)\nhealed.cut(s)\n" if mode=="patch" else "")
      + f"f=healed.delete_faces({'healed.faces.cylindrical().largest()' if mode=='patch' else 'healed.faces.normal(Z).largest()'},mode={mode!r})")
    assert r("f.GetTypeName2()") == "DelFace"
    assert r("[(b.GetType(),len(b.GetFaces())) for b in healed.bodies()]") == [[0,6]]
    assert r("healed.mass['volume']/mm**3") == pytest.approx(12000)


def test_sweep_keep_normal(r):
    r(NEW_PART.format(name="normal_sweep") + "opened.append(normal_sweep)\n"
      "with normal_sweep.sketch(normal_sweep.planes.front) as s:\n    s.rect((0,0),10*mm,8*mm)\n"
      "with normal_sweep.sketch3d() as t:\n    t.line((0,0,0),(10*mm,0,30*mm))\n"
      "f=normal_sweep.sweep(s,t,keep_normal=True)")
    assert r("f.GetDefinition().TwistControlType") == 1
    assert r("normal_sweep.mass['volume']/mm**3") == pytest.approx(2400)
    assert r("list(normal_sweep.bodies()[0].GetBodyBox())") == pytest.approx([-.005,-.004,0,.015,.004,.03])


@pytest.mark.parametrize("mode,expected", [("corner",[20,30]),("outside",[20,20,20]),("inside",[10,10,20,20])])
def test_trim_picks_modes(r,mode,expected):
    code=NEW_PART.format(name="trimmedpicks")+"opened.append(trimmedpicks)\nwith trimmedpicks.sketch(trimmedpicks.planes.front) as s:\n"
    code+="    s.line((0,0),(.04,0))\n"
    if mode=="corner":
        code+="    s.line((.02,-.01),(.02,.03))\n    picks=[(.01,0),(.02,.02)]\n"
    else:
        code+="    s.line((.01,-.01),(.01,.01))\n    s.line((.03,-.01),(.03,.01))\n    picks=[(.01,.005),(.03,.005),(.02,0)]\n"
    r(code+f"    s.trim_picks(picks,mode={mode!r})\n    lengths=sorted(x.GetLength()/mm for x in s.segments)")
    assert r("lengths") == pytest.approx(expected)


def test_driven_dimension(r):
    r(NEW_PART.format(name="drivenpart")+"opened.append(drivenpart)\n"
      "with drivenpart.sketch(drivenpart.planes.front) as s:\n"
      "    l=s.line((0,0),(.02,0))\n"
      "    d=s.dimension(l,(.01,.01),kind='horizontal',driven=True)\n"
      "    result=(d.DrivenState,d.SystemValue)")
    assert r("result") == pytest.approx([1,.02])


@pytest.mark.parametrize("spatial",[False,True])
def test_sketch_context_restore(r,spatial):
    r(NEW_PART.format(name="sketchctx")+"opened.append(sketchctx)\n"
      "sm=sketchctx.doc.SketchManager\nold=(sm.AddToDB,sm.DisplayWhenAdded)\n"
      "try:\n"
      f"    with {'sketchctx.sketch3d()' if spatial else 'sketchctx.sketch(sketchctx.planes.front)'} as s:\n"
      "        try:\n            with sketchctx.sketch(sketchctx.planes.front): pass\n"
      "        except Exception as e:\n            nested=str(e)\n"
      "        raise RuntimeError('abort')\n"
      "except RuntimeError: pass\n"
      "restored=(sm.AddToDB,sm.DisplayWhenAdded)==old and sketchctx.doc.GetActiveSketch2() is None")
    assert r("restored") is True
    assert r("nested") == "a sketch is already active"


@pytest.mark.parametrize("rational",[False,True])
def test_periodic_bspline(r,rational):
    r("from swpy import geometry as geo\npts=[(.01,0,0),(0,.01,0),(-.01,0,0),(0,-.01,0)]\n"
      f"weights={'[1,.8,1,.8]' if rational else 'None'}\n"
      "cv=geo.bspline_curve(sw,pts,2,weights=weights,periodic=True)\n"
      "ok,lo,hi,closed,periodic=cv.GetEndParams(0.,0.,False,False)\n"
      "seam0=geo.curve_derivatives(cv,lo,1)\nseam1=geo.curve_derivatives(cv,hi,1)")
    assert r("ok and closed and periodic") is True
    assert r("seam0[0]") == pytest.approx(r("seam1[0]"))
    assert r("seam0[1]") == pytest.approx(r("seam1[1]"))
    assert r("geo.curve_point(cv,.5)[0]") < 0


@pytest.mark.parametrize("direction",["u","v"])
def test_periodic_surface(r,direction):
    r("from swpy import geometry as geo\npts=[(.01,0,0),(0,.01,0),(-.01,0,0),(0,-.01,0)]\n"
      "rows=[pts,[(x,y,.02) for x,y,z in pts]]\n"
      + ("sf=geo.bspline_surface(sw,rows,2,1,periodic_u=True)\n"
         "a=sf.Evaluate(0.,.5,1,1)\nbb=sf.Evaluate(1.,.5,1,1)" if direction=="u" else
         "sf=geo.bspline_surface(sw,list(zip(*rows)),1,2,periodic_v=True)\n"
         "a=sf.Evaluate(.5,0.,1,1)\nbb=sf.Evaluate(.5,1.,1,1)"))
    assert r("a[:9]") == pytest.approx(r("bb[:9]"))
    assert r("a[:3]") == pytest.approx([.005,.005,.01])


def test_coordinate_scale(r):
    r(NEW_PART.format(name="scaledcs")+"opened.append(scaledcs)\n"
      "with scaledcs.sketch(scaledcs.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "scaledcs.extrude(s,.02)\ncs=scaledcs.coordinate_system((.01,0,0))\n"
      "f=scaledcs.scale(2,about='coordinate_system',coordinate_system=cs)")
    assert r("f.GetTypeName2()") == "Scale"
    assert r("list(scaledcs.bodies()[0].GetBodyBox())") == pytest.approx([-.03,-.03,0,.01,.03,.04])
    assert r("scaledcs.mass['volume']/mm**3") == pytest.approx(96000)


@pytest.mark.parametrize("mode",["height_revolutions","height_pitch","spiral"])
def test_helix_definition_modes(r,mode):
    args={"height_revolutions":"height=.03,revolutions=3","height_pitch":"height=.03,pitch=.01","spiral":"pitch=.01,revolutions=3,spiral=True"}[mode]
    r(NEW_PART.format(name="helixmode")+"opened.append(helixmode)\n"
      "with helixmode.sketch(helixmode.planes.front) as s:\n    s.circle((0,0),.01)\n"
      f"f=helixmode.helix(s,{args})\nfd=f.GetDefinition()")
    assert r("f.GetTypeName2()") == "Helix"
    assert r("[fd.Height,fd.Pitch,fd.Revolution]") == pytest.approx([0 if mode=="spiral" else .03,.01,3])


def test_fill_surface_curved_support(r):
    r(NEW_PART.format(name="curvedfill")+"opened.append(curvedfill)\n"
      "from swpy import geometry as geo\n"
      "with curvedfill.sketch(curvedfill.planes.front) as s:\n    s.circle((0,0),.02)\n"
      "cyl=curvedfill.surface_extrude(s,.02)\nface=cyl.GetFaces()[0]\n"
      "def zpos(e):\n    c=e.GetCurve(); ok,lo,hi,_,_=c.GetEndParams(0.,0.,False,False)\n    return geo.curve_point(c,(lo+hi)/2)[2]\n"
      "e=max([e for e in face.GetEdges() if e.GetCurve().IsCircle()],key=zpos)\n"
      "f=curvedfill.fill_surface(e,continuity='tangent',faces=[face])\n"
      "sf=f.GetFaces()[0].GetSurface()\n"
      "samples=[]\n"
      "for ang in (0.,math.pi/2,math.pi,3*math.pi/2):\n"
      "    x,y=math.cos(ang),math.sin(ang)\n"
      "    pt=(.02*x,.02*y,.02)\n    q=sf.GetClosestPointOn(*pt)\n"
      "    n=geo.surface_normal(sf,q[3],q[4])\n"
      "    samples.append((math.dist(pt,q[:3]),abs(n[0]*x+n[1]*y)))")
    assert r("sf.Identity()") == 4006
    assert r("max(v[0] for v in samples)") < 1e-6
    assert r("min(v[1] for v in samples)") > .9999
    assert r("curvedfill.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mode,picks,expected", [
    ("two_entities",[(.03,0),(.02,.02)],[20,40]),
    ("entity_point",[(.03,0)],[30,40]),
    ("entities",[(.03,0),(.02,-.005)],[20,30]),
])
def test_power_trim_modes(r,mode,picks,expected):
    r(NEW_PART.format(name="powertrim")+"opened.append(powertrim)\n"
      "with powertrim.sketch(powertrim.planes.front) as s:\n"
      "    s.line((0,0),(.04,0))\n    s.line((.02,-.01),(.02,.03))\n"
      f"    s.trim_picks({picks!r},mode={mode!r})\n"
      "    lengths=sorted(x.GetLength()/mm for x in s.segments)")
    assert r("lengths") == pytest.approx(expected)


@pytest.mark.parametrize("scheme",["chain","baseline","ordinate"])
def test_fully_define_schemes(r,scheme):
    r(NEW_PART.format(name="schemed")+"opened.append(schemed)\n"
      "with schemed.sketch(schemed.planes.front) as s:\n"
      "    s.rect((.02,.02),.02,.01)\n"
      f"    defined=s.fully_define(horizontal_scheme={scheme!r},vertical_scheme={scheme!r},horizontal_placement='above',vertical_placement='right')\n"
      "    status=s._sketch.GetConstrainedStatus()")
    assert r("defined and status==3") is True


def test_fully_define_subset(r):
    r(NEW_PART.format(name="subset")+"opened.append(subset)\n"
      "with subset.sketch(subset.planes.front) as s:\n"
      "    ls=s.rect((.02,.02),.02,.01)\n"
      "    other=s.line((.05,.04),(.06,.045))\n"
      "    defined=s.fully_define(items=ls)\n"
      "    counts=[x.GetRelationsCount() for x in ls]\n"
      "    unchanged=(other.GetRelationsCount(),other.GetLength())")
    assert r("defined") is False
    assert r("min(counts[:4])") >= 2
    assert r("unchanged") == pytest.approx([0,math.hypot(.01,.005)])


def test_fully_define_separate_datums(r):
    r(NEW_PART.format(name="datumdim")+"opened.append(datumdim)\n"
      "with datumdim.sketch3d() as t:\n"
      "    h=t.point((0,.005,0))\n    v=t.point((.005,0,0))\n"
      "with datumdim.sketch(datumdim.planes.front) as s:\n"
      "    s.corner_rect((.01,.01),(.03,.02))\n"
      "    defined=s.fully_define(horizontal_datum=h,vertical_datum=v)")
    assert r("defined") is True


def test_variable_helix(r):
    r(NEW_PART.format(name="variablehelix")+"opened.append(variablehelix)\n"
      "with variablehelix.sketch(variablehelix.planes.front) as s:\n    s.circle((0,0),.01)\n"
      "f=variablehelix.variable_helix(s,.005,.02,[(.01,.02,2),(.025,.03,4)])\n"
      "fd=f.GetDefinition()\n"
      "rows=[[fd.GetRegionParameterAtIndex(i,j) for j in range(4)] for i in range(1,fd.PitchCount+1)]")
    assert r("f.GetTypeName2()") == "Helix"
    assert r("fd.VariablePitch") is True
    assert r("fd.PitchCount") == 3
    for actual,expected in zip(r("rows"),[[0,.005,0,.02],[2,.005,.01,.02],[4,.01,.025,.03]]):
        assert actual == pytest.approx(expected)
    assert r("variablehelix.doc.ForceRebuild3(False)") is True


def test_suppression_configurations(r):
    r(NEW_PART.format(name="cfgpart")+"opened.append(cfgpart)\n"
      "with cfgpart.sketch(cfgpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=cfgpart.extrude(s,.02)\n"
      "d=cfgpart.doc\norig=d.ConfigurationManager.ActiveConfiguration.Name\n"
      "d.ConfigurationManager.AddConfiguration2('Alt','','',0,'','',True)\n"
      "cfgpart.suppress(f,configurations=['Alt'])\n"
      "states=[]\nfor name in (orig,'Alt'):\n"
      "    d.ShowConfiguration2(name)\n"
      "    states.append((f.IsSuppressed2(1,None)[0],len(cfgpart.bodies())))")
    assert r("states") == [[False,1],[True,0]]
    r("cfgpart.suppress(f,suppressed=False,configurations='all')\n"
      "volumes=[]\nfor name in (orig,'Alt'):\n"
      "    d.ShowConfiguration2(name)\n    volumes.append(cfgpart.mass['volume']/mm**3)")
    assert r("volumes") == pytest.approx([12000,12000])


def test_unsuppress_dependents(r):
    r(NEW_PART.format(name="dependentpart")+"opened.append(dependentpart)\n"
      "with dependentpart.sketch(dependentpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=dependentpart.extrude(s,.02)\n"
      "with dependentpart.sketch(dependentpart.faces.normal(Z).largest()) as s:\n    s.circle((0,0),.004)\n"
      "cut=dependentpart.cut(s)\ndependentpart.suppress(f)\n"
      "before=[f.IsSuppressed2(1,None)[0],cut.IsSuppressed2(1,None)[0]]\n"
      "dependentpart.suppress(f,suppressed=False,dependents=True)")
    assert r("before") == [True,True]
    assert r("[f.IsSuppressed2(1,None)[0],cut.IsSuppressed2(1,None)[0]]") == [False,False]
    assert r("dependentpart.mass['volume']/mm**3") == pytest.approx(12000-320*math.pi)


def test_thicken_cut_scope(r):
    r(NEW_PART.format(name="thickscope")+"opened.append(thickscope)\n"
      "with thickscope.sketch(thickscope.planes.front) as s:\n"
      "    s.rect((-.02,0),.02,.02)\n    s.rect((.02,0),.02,.02)\n"
      "thickscope.extrude(s,.01)\npl=thickscope.offset_plane(thickscope.planes.front,.003)\n"
      "with thickscope.sketch(pl) as s:\n    s.circle((-.02,0),.004)\n    s.circle((.02,0),.004)\n"
      "sheet=thickscope.planar_surface(s)\n"
      "target=min(thickscope.bodies(),key=lambda q:q.GetBodyBox()[0])\n"
      "f=thickscope.thicken(sheet,.003,cut=True,bodies=[target])")
    assert r("sorted(q.GetMassProperties(1)[3]/mm**3 for q in thickscope.bodies())") == pytest.approx([4000-48*math.pi,4000])


def test_circular_skip_instances(r):
    r(NEW_PART.format(name="circskip")+"opened.append(circskip)\n"
      "with circskip.sketch(circskip.planes.front) as s:\n    s.circle((0,0),.05)\n"
      "circskip.extrude(s,.005)\nax=circskip.reference_axis([circskip.planes.right,circskip.planes.top])\n"
      "with circskip.sketch(circskip.faces.normal(Z).largest()) as s:\n    s.circle((.03,0),.002)\n"
      "seed=circskip.cut(s)\nf=circskip.circular_pattern(seed,ax,4,skip=[2])")
    assert r("len(circskip.faces.cylindrical().radius(.002))") == 3
    assert r("list(f.GetDefinition().SkippedItemArray)") == [2]
    assert r("circskip.mass['volume']/mm**3") == pytest.approx((2500-3*4)*5*math.pi)


def test_surface_sweep_keep_normal(r):
    r(NEW_PART.format(name="surfnormal")+"opened.append(surfnormal)\n"
      "with surfnormal.sketch(surfnormal.planes.front) as s:\n    s.line((-.005,0),(.005,0))\n"
      "with surfnormal.sketch3d() as t:\n    t.line((0,0,0),(.01,0,.03))\n"
      "f=surfnormal.surface_sweep(s,t,keep_normal=True)")
    assert r("f.GetDefinition().TwistControlType") == 1
    assert r("sum(x.GetArea()/mm**2 for x in f.GetFaces())") == pytest.approx(300)
    assert r("list(surfnormal.bodies(False)[0].GetBodyBox())") == pytest.approx([-.005,0,0,.015,0,.03])


@pytest.mark.parametrize("kind", ["face_center","edge_center","projection","intersection","invalid_edge"])
@pytest.mark.shared_doc
def test_reference_point_variants(r,kind):
    code=based("refvariant", NEW_PART.format(name="refvariant")+"opened.append(refvariant)\n"
               "with refvariant.sketch(refvariant.planes.front) as s:\n    s.rect((0,0),.02,.03)\nrefvariant.extrude(s,.02)\n")
    if kind=="face_center":
        code+="refs=refvariant.faces.normal(Z).largest()\n"
    elif kind=="edge_center":
        code+="with refvariant.sketch(refvariant.faces.normal(Z).largest()) as s:\n    s.circle((0,0),.004)\nrefvariant.cut(s)\nrefs=next(e for e in refvariant.edges if e.GetCurve().IsCircle())\n"
    elif kind=="projection":
        code+="with refvariant.sketch3d() as s:\n    pt=s.point((.003,.004,.04))\nrefs=[refvariant.faces.normal(Z).largest(),pt]\n"
    elif kind=="intersection":
        code+="with refvariant.sketch3d() as s:\n    ln=s.line((0,0,-.01),(0,0,.04))\nrefs=[refvariant.planes.front,ln]\n"
    else:
        code+="refs=refvariant.edges.parallel(Z).largest()\n"
    if kind=="invalid_edge":
        r(code+"from swpy.build import FeatureError\ntry:\n    refvariant.reference_points(refs,kind='edge_center')\nexcept FeatureError:\n    rejected=True\nelse:\n    rejected=False")
        assert r("rejected") is True
    else:
        r(code+f"f=refvariant.reference_points(refs,kind={kind!r})[0]\nxyz=f.GetSpecificFeature2().GetRefPoint().ArrayData")
        expected={"face_center":[0,0,.02],"edge_center":[0,0,0],"projection":[.003,.004,.02],"intersection":[0,0,0]}[kind]
        assert r("xyz") == pytest.approx(expected,abs=1e-9)
        assert r("refvariant.doc.ForceRebuild3(False)") is True


def test_associative_coordinate_system(r):
    r(NEW_PART.format(name="assoccs")+"opened.append(assoccs)\n"
      "with assoccs.sketch3d() as s:\n"
      "    pt=s.point((.01,.02,.03))\n    x=s.line((.01,.02,.03),(.02,.02,.03))\n    y=s.line((.01,.02,.03),(.01,.03,.03))\n"
      "f=assoccs.coordinate_system(origin_ref=pt,x_axis=x,y_axis=y)")
    assert r("f.GetTypeName2()") == "CoordSys"
    assert r("f.GetDefinition().Transform.ArrayData[:12]") == pytest.approx([1,0,0,0,1,0,0,0,1,.01,.02,.03])
    assert r("assoccs.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("mode",["translate","rotate"])
def test_move_faces_triad(r,mode):
    r(NEW_PART.format(name="triadpart")+"opened.append(triadpart)\n"
      "with triadpart.sketch(triadpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\ntriadpart.extrude(s,.02)\n"
      + ("f=triadpart.move_faces(triadpart.faces.normal(Z).largest(),translation=(0,0,.005))" if mode=="translate" else
         "f=triadpart.move_faces(triadpart.faces.normal(Z).largest(),rotation=(.1,0,0),origin=(0,0,.02))"))
    assert r("f.GetTypeName2()") == "MoveFace"
    assert r("triadpart.mass['volume']/mm**3") == pytest.approx(15000 if mode=="translate" else 12000)
    assert r("triadpart.bodies()[0].GetBodyBox()[5]") == pytest.approx(.025 if mode=="translate" else .02+.015*math.tan(.1))
    assert r("triadpart.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("curved",[False,True])
def test_parametric_projected_curve(r,curved):
    code=NEW_PART.format(name="projpart")+"opened.append(projpart)\nfrom swpy import geometry as geo\n"
    if curved:
        code+="with projpart.sketch(projpart.planes.front) as s:\n    s.circle((0,0),.02)\nboss=projpart.extrude(s,.04)\npl=projpart.offset_plane(projpart.planes.right,.03)\nwith projpart.sketch(pl) as s:\n    s.line((-.005,.01),(.005,.03))\ntarget=projpart.faces.cylindrical().largest()\n"
    else:
        code+="with projpart.sketch(projpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\nboss=projpart.extrude(s,.02)\npl=projpart.offset_plane(projpart.planes.front,.03)\nwith projpart.sketch(pl) as s:\n    s.line((-.005,0),(.005,0))\ntarget=projpart.faces.normal(Z).largest()\n"
    r(code+"f=projpart.projected_curve(s,target,reverse=True)\n"
      "def points():\n    cv=f.GetSpecificFeature2().GetSegments()[0].GetCurve()\n    ok,lo,hi,_,_=cv.GetEndParams(0.,0.,False,False)\n    return [geo.curve_point(cv,lo+(hi-lo)*i/8) for i in range(9)]\n"
      "pts=points()")
    assert r("f.GetTypeName2()") == "RefCurve"
    assert r("boss.Name in [x.Name for x in f.GetParents()] and s.feature.Name in [x.Name for x in f.GetParents()]") is True
    if curved:
        assert [math.hypot(x,y) for x,y,z in r("pts")] == pytest.approx([.02]*9,abs=1e-7)
    else:
        assert [p[2] for p in r("pts")] == pytest.approx([.02]*9)
        r("projpart.modify_feature(boss,lambda fd:fd.SetDepth(True,.025))")
    assert r("projpart.doc.ForceRebuild3(False)") is True
    # SW 2026 SP4.1 intermittently reports segment count=1 but returns
    # no segments after rebuild. Save/reopen a disposable document to
    # independently verify persisted geometry and the associative update.
    r("name=f.Name\npath=os.path.join(out,'projected-%s.SLDPRT' % str("+str(curved)+"))\n"
      "ok,err,warn=projpart.doc.Extension.SaveAs(path,0,1,None,0,0)\n"
      "assert ok and not err\nopened.remove(projpart)\nsw.CloseDoc(projpart.title)\n"
      "d,err,warn=sw.OpenDoc6(path,1,1,'',0,0)\nassert d is not None and not err\n"
      "projpart=Model(d)\nopened.append(projpart)\nf=d.FeatureByName(name)\npts=points()")
    if curved:
        assert [math.hypot(x,y) for x,y,z in r("pts")] == pytest.approx([.02]*9,abs=1e-7)
    else:
        assert [p[2] for p in r("pts")] == pytest.approx([.025]*9)


def test_projected_curve_edges_after_rebuild(r):
    """C03 / E3: after a rebuild that moves or splits a projected curve, the native GetSegments returns
    None (SOLIDWORKS keeps the first wrapper); curve_edges reads the current edges in the same session.
    Planar: three segments follow the parent depth. Cylinder: radius 18 -> 23 -> 25 mm splits the curve
    into two branches, every sample on the new cylinder (matches a reopened control in the probe)."""
    code = NEW_PART.format(name="cepart") + "opened.append(cepart)\nfrom swpy import geometry as geo\n" + '''
def pts(e):
    cv = e.GetCurve(); ok, lo, hi, _, _ = cv.GetEndParams(0., 0., False, False)
    return [geo.curve_point(cv, lo + (hi - lo) * i / 8) for i in range(9)]
with cepart.sketch(cepart.planes.front) as s:
    s.rect((0, 0), .04, .04)
boss = cepart.extrude(s, .02)
pl = cepart.offset_plane(cepart.planes.front, .03)
with cepart.sketch(pl) as s:
    s.line((-.01, -.01), (0, .005)); s.line((0, .005), (.01, -.005)); s.line((.01, -.005), (.012, .01))
f = cepart.projected_curve(s, cepart.faces.normal(Z).largest(), reverse=True)
planar = []
for d in (.025, .028, .022):
    cepart.modify_feature(boss, lambda fd: fd.SetDepth(True, d))
    assert cepart.doc.ForceRebuild3(False)
    es = cepart.curve_edges(f)
    planar.append([f.GetSpecificFeature2().GetSegments() is None, len(es), sorted({round(q[2], 7) for e in es for q in pts(e)})])
sw.CloseDoc(cepart.title); opened.remove(cepart)
''' + NEW_PART.format(name="cepart") + "opened.append(cepart)\n" + '''
with cepart.sketch(cepart.planes.front) as s:
    c = s.circle((0, 0), .02)
    dia = s.dimension([c], (.025, .025), kind="diameter")
cepart.extrude(s, .04)
pl = cepart.offset_plane(cepart.planes.right, .03)
with cepart.sketch(pl) as s2:
    s2.line((-.005, .01), (.005, .03))
f = cepart.projected_curve(s2, cepart.faces.cylindrical().largest(), reverse=True)
cyl = []
for rr in (.018, .023, .025):
    dia.SetSystemValue3(2 * rr, 1, None)
    assert cepart.doc.ForceRebuild3(False)
    es = cepart.curve_edges(f)
    cyl.append([len(es), max(abs(math.hypot(q[0], q[1]) - rr) for e in es for q in pts(e)),
                sorted(round(abs(q[0]), 6) for e in es for q in (pts(e)[0], pts(e)[-1]) if abs(q[2] - .005) < 1e-6)])
'''
    r(code)
    planar = r("planar")
    assert [p[1] for p in planar] == [3, 3, 3] and [p[2] for p in planar] == [[.025], [.028], [.022]]
    assert any(p[0] for p in planar)                    # the native read did fail at least once
    cyl = r("cyl")
    assert [c[0] for c in cyl] == [1, 2, 2] and max(c[1] for c in cyl) < 1e-7
    # the branch ends on the sketch line's lower end (z = 5 mm, y = 10 mm): x = +-sqrt(r^2 - 0.01^2)
    for (n, _, xs), rr in zip(cyl, (.018, .023, .025)):
        assert xs == pytest.approx([math.sqrt(rr**2 - .01**2)] * 2, abs=1e-6)


def test_project_point_direction(r):
    r("from swpy import geometry as geo\nsf=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
      "hit=geo.project_point(sw,(.03,.005,.01),sf,(-1,0,0))\n"
      "miss=geo.project_point(sw,(.03,.005,.01),sf,(1,0,0))")
    assert r("hit") == pytest.approx([math.sqrt(.02**2-.005**2),.005,.01])
    assert r("miss is None") is True


@pytest.mark.parametrize("tol",[1e-6,1e-8])
def test_directed_curve_projection(r,tol):
    r("from swpy import geometry as geo\n"
      "sf=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
      "cv=geo.bspline_curve(sw,[(.03,-.005,.005),(.03,0,.01),(.03,.005,.015)],2)\n"
      f"pr=geo.project_curve(sw,cv,sf,(-1,0,0),tolerance={tol!r})\n"
      "errors=[]\nradial=[]\nfor i in range(201):\n"
      "    t=i/200\n    a=geo.curve_point(cv,t)\n    p=geo.curve_point(pr,t)\n"
      "    expected=(math.sqrt(.02**2-a[1]**2),a[1],a[2])\n"
      "    errors.append(math.dist(p,expected))\n    radial.append(abs(math.hypot(*p[:2])-.02))")
    assert r("max(errors)") <= tol
    assert r("max(radial)") <= tol
    assert r("geo.curve_point(cv,.5)") == pytest.approx([.03,0,.01])


def test_directed_projection_rejects_miss_and_budget(r):
    r("from swpy import geometry as geo\nfrom swpy.build import FeatureError\n"
      "sf=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
      "cv=geo.bspline_curve(sw,[(.03,-.005,.005),(.03,0,.01),(.03,.005,.015)],2)\n"
      "errors=[]\nfor vec,tol in [((1,0,0),1e-6),((-1,0,0),1e-12)]:\n"
      "    try:\n        geo.project_curve(sw,cv,sf,vec,tolerance=tol,max_depth=0)\n"
      "    except FeatureError as e:\n        errors.append(str(e))")
    assert "misses" in r("errors[0]")
    assert "budget" in r("errors[1]")


@pytest.mark.parametrize("curved",[False,True])
def test_temporary_trimmed_sheet(r,curved):
    r("from swpy import geometry as geo\n"
      "def seg(p,q):\n    return geo.line(sw,p,tuple(y-x for x,y in zip(p,q))).CreateTrimmedCurve2(*p,*q)\n"
      + ("sf=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
         "p0=(.02,0,0);p1=(0,.02,0);p2=(0,.02,.03);p3=(.02,0,.03)\n"
         "cs=[geo.arc(sw,(0,0,0),.02,p0,p1),seg(p1,p2),geo.arc(sw,(0,0,.03),.02,p2,p3,axis=(0,0,-1)),seg(p3,p0)]\n" if curved else
         "sf=geo.plane(sw,(0,0,0))\npts=[(-.01,-.015,0),(.01,-.015,0),(.01,.015,0),(-.01,.015,0)]\n"
         "cs=[seg(p,q) for p,q in zip(pts,pts[1:]+pts[:1])]\n")
      +"sh=geo.trimmed_sheet(sf,cs)")
    assert r("sh.GetType()") == 1
    assert r("len(sh.GetFaces())") == 1
    assert r("sh.GetFaces()[0].GetArea()/mm**2") == pytest.approx(300*math.pi if curved else 600)


def test_temporary_knit_sheets(r):
    r("from swpy import geometry as geo\n"
      "s1=geo.sheet_from_surface(sw,geo.plane(sw,(0,0,0)),(0,.02),(0,.03))\n"
      "s2=geo.sheet_from_surface(sw,geo.plane(sw,(.02,0,0)),(0,.02),(0,.03))\n"
      "bodies=geo.knit_sheets(sw,[s1,s2])")
    assert r("[(b.GetType(),len(b.GetFaces())) for b in bodies]") == [[1,2]]
    assert r("sum(f.GetArea()/mm**2 for f in bodies[0].GetFaces())") == pytest.approx(1200)
    assert r("[len(s.GetFaces()) for s in (s1,s2)]") == [1,1]


@pytest.mark.parametrize("direction,zmin,zmax",[(0,0,.002),(1,-.002,0),(2,-.002,.002)])
def test_temporary_thickening_sides(r,direction,zmin,zmax):
    r("from swpy import geometry as geo\n"
      "sh=geo.sheet_from_surface(sw,geo.plane(sw,(0,0,0)),(0,.02),(0,.03))\n"
      f"q=geo.thickened_body(sw,sh,.002,direction={direction})")
    assert r("q.GetType()") == 0
    assert r("q.GetBodyBox()") == pytest.approx([0,0,zmin,.02,.03,zmax])
    assert r("q.GetMassProperties(1)[3]") == pytest.approx(.02*.03*(zmax-zmin))
    assert r("sh.GetType()") == 1


def test_temporary_knit_closed_shell(r):
    r("from swpy import geometry as geo\n"
      "bb=geo.box(sw,(0,0,0),(.02,.03,.04))\n"
      "sheets=[f.CreateSheetBody() for f in bb.GetFaces()]\n"
      "res=geo.knit_sheets(sw,sheets)")
    assert r("[(q.GetType(),len(q.GetFaces())) for q in res]") == [[1,6]]
    assert r("sum(f.GetArea() for f in res[0].GetFaces())") == pytest.approx(.0052)
    assert r("[len(q.GetFaces()) for q in sheets]") == [1]*6


@pytest.mark.parametrize("kind",["box","cylinder","cone"])
def test_temporary_primitive_x_axis(r,kind):
    args={"box":"(.02,.03,.04)","cylinder":".01,.04","cone":".01,.04,top_radius=.02"}[kind]
    r("from swpy import geometry as geo\n"
      f"q=geo.{kind}(sw,(.01,.02,.03),{args},axis=(1,0,0))")
    bounds={"box":[.01,.005,.02,.05,.035,.04],
            "cylinder":[.01,.01,.02,.05,.03,.04],
            "cone":[.01,0,.01,.05,.04,.05]}[kind]
    volume={"box":.02*.03*.04,"cylinder":math.pi*.01**2*.04,
            "cone":math.pi*.04*(.01**2+.01*.02+.02**2)/3}[kind]
    assert r("q.GetBodyBox()") == pytest.approx(bounds)
    assert r("q.GetMassProperties(1)[3]") == pytest.approx(volume)


@pytest.mark.parametrize("mode",["solid","either"])
def test_knit_solid_modes(r,mode):
    r("from swpy import geometry as geo\n"
      "bb=geo.box(sw,(0,0,0),(.02,.03,.04))\n"
      "sheets=[f.CreateSheetBody() for f in bb.GetFaces()]\n"
      f"res=geo.knit_sheets(sw,sheets,mode={mode!r})")
    assert r("[(q.GetType(),len(q.GetFaces())) for q in res]") == [[0,6]]
    assert r("res[0].GetMassProperties(1)[3]") == pytest.approx(.02*.03*.04)
    assert r("[q.GetType() for q in sheets]") == [1]*6


def test_knit_open_shell_modes(r):
    r("from swpy import geometry as geo\nfrom swpy.build import FeatureError\n"
      "sh=geo.sheet_from_surface(sw,geo.plane(sw,(0,0,0)),(0,.02),(0,.03))\n"
      "try:\n    geo.knit_sheets(sw,[sh],mode='solid')\nexcept FeatureError:\n    rejected=True\nelse:\n    rejected=False\n"
      "res=geo.knit_sheets(sw,[sh],mode='either')")
    assert r("rejected") is True
    assert r("[(q.GetType(),len(q.GetFaces())) for q in res]") == [[1,1]]
    assert r("res[0].GetFaces()[0].GetArea()") == pytest.approx(.0006)


@pytest.mark.parametrize("label,x,volumes,hit", [
    ("disjoint",.03,[[],[8000],[8000,8000]],False),
    ("touch",.02,[[],[8000],[16000]],False),
    ("identical",0.,[[8000],[],[8000]],True),
])
def test_boolean_degenerate_cases(r,label,x,volumes,hit):
    r("from swpy import geometry as geo\n"
      "aa=geo.box(sw,(0,0,0),(.02,.02,.02))\n"
      f"bb=geo.box(sw,({x},0,0),(.02,.02,.02))\n"
      "vols=[sorted(q.GetMassProperties(1)[3]/mm**3 for q in geo.boolean(aa,bb,op)) for op in ('intersect','subtract','add')]\n"
      "inter=[geo.interference(sw,aa,bb,coincident=co)[0] for co in (False,True)]")
    for actual,expected in zip(r("vols"),volumes):
        assert actual == pytest.approx(expected)
    assert r("inter") == [hit,hit]
    assert r("[q.GetMassProperties(1)[3]/mm**3 for q in (aa,bb)]") == pytest.approx([8000,8000])


def test_bounded_spline_wire(r):
    r("from swpy import geometry as geo\n"
      "cv=geo.bspline_curve(sw,[(0,0,0),(.01,.01,0),(.02,0,0)],2)\n"
      "wire=geo.wire_body(cv)")
    assert r("wire.GetType()") == 2
    assert r("len(wire.GetEdges())") == 1
    assert r("geo.edge_length(wire.GetEdges()[0])") == pytest.approx(.01*(math.sqrt(2)+math.asinh(1)))


def test_multi_curve_wire(r):
    """E1: CreateWireBody takes a SAFEARRAY(VT_DISPATCH) of curves or edges (a VARIANT array gives a
    type-3 body with no edges, no error). Paths in any order and direction, closed loops, edges, and
    merging collinear / tangent curves; branches and gaps refused before the native call (it drops
    the first curve of a T without an error)."""
    r('''from swpy import geometry as geo
def seg(a, b):
    a = [v * mm for v in a]; b = [v * mm for v in b]
    return geo.line(sw, a, [b[i] - a[i] for i in range(3)]).CreateTrimmedCurve2(*a, *b)
def info(body):
    es = list(body.GetEdges())
    return [body.GetType(), len(es), len(list(body.GetVertices())), sum(geo.edge_length(e) for e in es) / mm]
path = info(geo.wire_body([seg((10,20,5),(10,0,0)), seg((0,0,0),(10,0,0)), seg((10,20,5),(0,20,9))]))
rect = info(geo.wire_body([seg((0,0,0),(10,0,0)), seg((10,0,0),(10,20,0)), seg((10,20,0),(0,20,0)), seg((0,20,0),(0,0,0))]))
lines = [seg((0,0,0),(10,0,0)), seg((10,0,0),(30,0,0))]
apart, joined = info(geo.wire_body(lines)), info(geo.wire_body(lines, merge=True))
arc = geo.arc(sw, (10*mm, 10*mm, 0), 10*mm, (10*mm, 0, 0), (20*mm, 10*mm, 0))
tangent = info(geo.wire_body([seg((0,0,0),(10,0,0)), arc], merge=True))
bx = geo.box(sw, (0,0,0), (.01,.02,.03))
face = info(geo.wire_body(list(max(bx.GetFaces(), key=lambda f: f.GetArea()).GetEdges())))
errors = []
for bad in ([seg((0,0,0),(10,0,0)), seg((10,0,0),(20,0,0)), seg((10,0,0),(10,10,0))],
            [seg((0,0,0),(10,0,0)), seg((10.01,0,0),(20,0,0))]):
    try:
        geo.wire_body(bad)
    except ValueError as e:
        errors.append(str(e)[:20])
''')
    assert r("path") == pytest.approx([2, 3, 4, 10 + math.sqrt(425) + math.sqrt(116)])
    assert r("rect") == pytest.approx([2, 4, 4, 60])
    assert r("apart") == pytest.approx([2, 2, 3, 30]) and r("joined") == pytest.approx([2, 1, 2, 30])
    assert r("tangent") == pytest.approx([2, 1, 2, 10 + 5 * math.pi])
    assert r("face") == pytest.approx([2, 4, 4, 100])
    assert r("errors") == ["wire curves branch (", "wire curves are not "]


def test_batch_restores_prior_flags(r):
    r(NEW_PART.format(name="batchflags")+"opened.append(batchflags)\n"
      "fm=batchflags.doc.FeatureManager\nview=batchflags.doc.ActiveView\n"
      "prev=(fm.EnableFeatureTree,view.EnableGraphicsUpdate)\n"
      "try:\n    fm.EnableFeatureTree=False\n    view.EnableGraphicsUpdate=False\n"
      "    try:\n        with batchflags.batch():\n            with batchflags.batch():\n                raise RuntimeError('abort')\n"
      "    except RuntimeError: pass\n"
      "    state=(fm.EnableFeatureTree,view.EnableGraphicsUpdate,batchflags._batch_depth)\n"
      "finally:\n    fm.EnableFeatureTree,view.EnableGraphicsUpdate=prev")
    assert r("state") == [False,False,0]


@pytest.mark.parametrize("source_open",[True,False])
def test_component_existing_configuration(r,source_open):
    r(NEW_PART.format(name="cfgsource")+"opened.append(cfgsource)\n"
      "with cfgsource.sketch(cfgsource.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=cfgsource.extrude(s,.01)\nd=cfgsource.doc\norig=d.ConfigurationManager.ActiveConfiguration.Name\n"
      "d.ConfigurationManager.AddConfiguration2('Alt','','',0,'','',True)\n"
      "cfgsource.suppress(f,configurations=['Alt'])\nd.ShowConfiguration2(orig)\n"
      f"path=cfgsource.save(os.path.join(out,'config-source-{source_open}.SLDPRT'))\n"
      + ("" if source_open else "opened.remove(cfgsource)\nsw.CloseDoc(cfgsource.title)\n")
      +
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "cfgasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(cfgasm)\n"
      "a1=cfgasm.add_component(path,config=orig)\n"
      "a2=cfgasm.add_component(path,at=(.1,0,0),config='Alt')\n"
      "result=[(q.ReferencedConfiguration,len(q.GetBodies3(0,None)[0] or [])) for q in (a1,a2)]")
    assert r("result") == [[r("orig"),1],["Alt",0]]
    assert r("sorted(a1.GetModelDoc2().GetConfigurationNames())") == sorted([r("orig"),"Alt"])
    r("before=len(cfgasm.components())\n"
      "try:\n    cfgasm.add_component(path,config='NoSuchConfig')\nexcept FeatureError:\n    rejected=True\nelse:\n    rejected=False")
    assert r("rejected and len(cfgasm.components())==before") is True


def test_mass_properties_scope(r):
    r(NEW_PART.format(name="massscope")+"opened.append(massscope)\n"
      "with massscope.sketch(massscope.planes.front) as s:\n"
      "    s.rect((-.02,0),.02,.03)\n    s.rect((.02,0),.01,.02)\n"
      "massscope.extrude(s,.02)\n"
      "cs=massscope.coordinate_system((.01,0,0))\n"
      "massscope.faces.normal(Z).largest().Select4(False,None)\n"
      "before=massscope.doc.SelectionManager.GetSelectedObjectCount2(-1)\n"
      "try:\n    massscope.mass_properties()\nexcept FeatureError:\n    rejected=True\nelse:\n    rejected=False\n"
      "after=massscope.doc.SelectionManager.GetSelectedObjectCount2(-1)\n"
      "massscope.doc.ClearSelection2(True)\n"
      "q=min(massscope.bodies(),key=lambda q:q.GetBodyBox()[0])\n"
      "total=massscope.mass_properties()\n"
      "scoped=massscope.mass_properties(q,coordinate_system=cs,accuracy='higher')\n"
      "after_scoped=massscope.doc.SelectionManager.GetSelectedObjectCount2(-1)\n"
      "total_again=massscope.mass_properties()\n"
      "try:\n    massscope.mass_properties(q,coordinate_system=object())\nexcept AttributeError:\n    scope_failed=True\nelse:\n    scope_failed=False\n"
      "after_failed_scope=massscope.doc.SelectionManager.GetSelectedObjectCount2(-1)")
    assert r("after_scoped==after_failed_scope==0 and scope_failed") is True
    assert r("total_again['volume']") == pytest.approx(.000016)
    assert r("rejected and before==after==1") is True
    assert r("total['volume']") == pytest.approx(.000016)
    assert r("scoped['volume']") == pytest.approx(.000012)
    assert r("scoped['area']") == pytest.approx(.0032)
    assert r("scoped['center']") == pytest.approx([-.03,0,.01],abs=1e-10)
    assert r("scoped['mass']/scoped['volume']") == pytest.approx(r("scoped['density']"))
    # Independent document for visibility; never hide a stale body obtained
    # before feature creation or retained from the mass-property selection.
    r(NEW_PART.format(name="masshidden")+"opened.append(masshidden)\n"
      "with masshidden.sketch(masshidden.planes.front) as s:\n"
      "    s.rect((-.02,0),.02,.03)\n    s.rect((.02,0),.01,.02)\n"
      "masshidden.extrude(s,.02)\nmasshidden.doc.ClearSelection2(True)\n"
      "min(masshidden.bodies(),key=lambda q:q.GetBodyBox()[0]).HideBody(True)\n"
      "counts=[len(masshidden.bodies()),len(masshidden.bodies(include_hidden=True))]\n"
      "visible=masshidden.mass_properties(include_hidden=False)")
    assert r("visible['volume']") == pytest.approx(.000004)
    assert r("masshidden.mass_properties()['volume']") == pytest.approx(.000016)
    assert r("counts") == [1,2]


def test_component_transform_and_bom_exclusion(r):
    r(NEW_PART.format(name="transformpart")+"opened.append(transformpart)\n"
      "with transformpart.sketch(transformpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "transformpart.extrude(s,.04)\npath=transformpart.save(os.path.join(out,'transformpart.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "transformasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(transformasm)\n"
      "a=transformasm.add_component(path)\nb=transformasm.add_component(path,at=(.1,0,0))\n"
      "from System import Array,Double\n"
      "tf=sw.GetMathUtility().CreateTransform(Array[Double]([0.,1.,0.,-1.,0.,0.,0.,0.,1.,.1,.02,.03,1.,0.,0.,0.]))\n"
      "actual=transformasm.transform_component(b,tf)\n"
      "b.ExcludeFromBOM=True\ntransformasm.doc.ClearSelection2(True)")
    assert r("actual.ArrayData") == pytest.approx(r("tf.ArrayData"))
    assert r("transformasm.bom()[0]['quantity']") == 1
    assert r("transformasm.bom(include_excluded=True)[0]['quantity']") == 2
    assert r("transformasm.mass_properties()['volume']") == pytest.approx(.000048)
    assert r("transformasm.doc.ForceRebuild3(False)") is True
    assert r("b.Transform2.ArrayData") == pytest.approx(r("tf.ArrayData"))


def test_assembly_interference_overlap_and_touch(r):
    r(NEW_PART.format(name="clashpart")+"opened.append(clashpart)\n"
      "with clashpart.sketch(clashpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "clashpart.extrude(s,.04)\npath=clashpart.save(os.path.join(out,'clashpart.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "clashasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(clashasm)\n"
      "a=clashasm.add_component(path)\nb=clashasm.add_component(path,at=(.1,0,0))\n"
      "from System import Array,Double\n"
      "def shift(dx):\n"
      "    d=list(a.Transform2.ArrayData)\n    d[9]+=dx\n"
      "    clashasm.transform_component(b,sw.GetMathUtility().CreateTransform(Array[Double](d)))\n"
      "shift(.01)\noverlap=clashasm.interference()\n"
      "shift(.02)\napart=clashasm.interference()\ntouch=clashasm.interference(coincident=True)")
    assert r("[(sorted(x['components']),round(x['volume']/mm**3,3)) for x in overlap]") == \
        [[["clashpart-1","clashpart-2"],12000.0]]
    assert r("apart") == []
    assert r("[(sorted(x['components']),x['volume']) for x in touch]") == [[["clashpart-1","clashpart-2"],0.0]]


def test_assembly_neighbours_gap_contact_overlap(r):
    r(NEW_PART.format(name="nbpart")+"opened.append(nbpart)\n"
      "with nbpart.sketch(nbpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "nbpart.extrude(s,.04)\npath=nbpart.save(os.path.join(out,'nbpart.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "nbasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(nbasm)\n"
      "a=nbasm.add_component(path)\nb=nbasm.add_component(path,at=(.1,0,0))\n"
      "from System import Array,Double\n"
      "def shift(dx,dy=0):\n"
      "    d=list(a.Transform2.ArrayData)\n    d[9]+=dx\n    d[10]+=dy\n"
      "    nbasm.transform_component(b,sw.GetMathUtility().CreateTransform(Array[Double](d)))\n"
      "def rows():\n"
      "    return [(sorted(x['components']),x['kind'],round(x['distance']/mm,4),round(x['volume']/mm**3,3),\n"
      "             {n:(f['type'],f.get('normal')) for n,f in zip(x['components'],x['faces'])}) for x in nbasm.neighbours(2*mm)]\n"
      "def patches():\n"
      "    return [[{n:(f['type'],f.get('normal')) for n,f in zip(x['components'],p['faces'])} for p in x['patches']]\n"
      "            for x in nbasm.neighbours(2*mm,patches=True)]\n"
      "shift(.0205)\ngap=rows()\nshift(.02)\ntouch=rows()\ntouch_patches=patches()\n"
      "touch_outline=sorted(tuple(round(v/mm,6) for v in q) for q in nbasm.neighbours(2*mm,patches=True)[0]['patches'][0]['outline'])\n"
      "shift(.02,.03)\nedge=rows()\nedge_patches=patches()\n"
      "shift(.01)\noverlap=rows()\nshift(.03)\nfar=rows()")
    names = ["nbpart-1", "nbpart-2"]
    # a's +X face looks at b's -X face across the 0.5 mm gap
    assert r("gap") == [[names, "gap", 0.5, 0.0, {"nbpart-1": ["plane", [1.0, 0.0, 0.0]],
                                                 "nbpart-2": ["plane", [-1.0, 0.0, 0.0]]}]]
    assert r("[x[:4] for x in touch]") == [[names, "contact", 0.0, 0.0]]
    # the faces lying on each other: a's +X on b's -X, nothing else
    assert r("touch_patches") == [[{"nbpart-1": ["plane", [1.0, 0.0, 0.0]], "nbpart-2": ["plane", [-1.0, 0.0, 0.0]]}]]
    # the shared region of the two equal 30 x 40 end faces (x = 10) is outlined by their four corners
    assert sorted(tuple(round(v, 3) for v in q) for q in r("touch_outline")) == [
        (10.0, -15.0, -20.0), (10.0, -15.0, 20.0), (10.0, 15.0, -20.0), (10.0, 15.0, 20.0)]
    # corner to corner the blocks touch along one edge only: distance 0, no face pair lies on another
    # (the +X face meets the -Y face, and level faces facing the same way are flush, not in contact)
    assert r("[x[:3] for x in edge]") == [[names, "contact", 0.0]]
    assert r("edge_patches") == [[]]
    assert r("[x[:4] for x in overlap]") == [[names, "overlap", 0.0, 12000.0]]
    assert r("far") == []


def test_assembly_neighbours_lines_fits_gaps(r):
    """A pin through a ring 0.1 mm undersize is a fit (not a stray overlap), two parallel pins side by
    side touch along a line (no face patch), a pin in a ring 0.2 mm oversize faces it across a radial
    clearance."""
    r(NEW_PART.format(name="fpin")+"opened.append(fpin)\n"
      "with fpin.sketch(fpin.planes.top) as s:\n    s.circle((0,0),.005)\n"
      "fpin.extrude(s,.02)\npinpath=fpin.save(os.path.join(out,'fpin.SLDPRT'))\n"
      "ringpaths={}\n"
      "for tag,ri in [('tight',.0049),('loose',.0052)]:\n"
      +"\n".join("    " + line for line in NEW_PART.format(name="fring").strip().splitlines())+"\n"
      "    opened.append(fring)\n"
      "    with fring.sketch(fring.planes.top) as s:\n        s.circle((0,0),.015)\n        s.circle((0,0),ri)\n"
      "    fring.extrude(s,.005)\n    ringpaths[tag]=fring.save(os.path.join(out,'fring_'+tag+'.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "fasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(fasm)\n"
      "fasm.add_component(pinpath)\nfasm.add_component(ringpaths['tight'],at=(0,.005,0))\n"
      "fasm.add_component(pinpath,at=(.1,0,0))\nfasm.add_component(pinpath,at=(.11,0,0))\n"
      "fasm.add_component(pinpath,at=(.2,0,0))\nfasm.add_component(ringpaths['loose'],at=(.2,.005,0))\n"
      "rows={tuple(sorted(x['components'])):x for x in fasm.neighbours(2*mm,patches=True)}")
    assert r("sorted(rows)") == [["fpin-1", "fring_tight-1"], ["fpin-2", "fpin-3"], ["fpin-4", "fring_loose-1"]]
    fit = r("[(x['faces'][0]['type'],x['faces'][1]['type'],round(x['depth']/mm,6)) for x in rows[('fpin-1','fring_tight-1')]['fits']]")
    assert r("rows[('fpin-1','fring_tight-1')]['kind']") == "overlap"
    assert fit and all(f == ["cylinder", "cylinder", 0.1] for f in fit)
    line = r("rows[('fpin-2','fpin-3')]")
    assert line["kind"] == "contact" and line["patches"] == [] and line["lines"]
    assert all([f["type"] for f in x["faces"]] == ["cylinder", "cylinder"] for x in line["lines"])
    gap = r("[(x['faces'][0]['type'],round(x['distance']/mm,6)) for x in rows[('fpin-4','fring_loose-1')]['gaps']]")
    assert r("rows[('fpin-4','fring_loose-1')]['kind']") == "gap"
    assert gap and all(g == ["cylinder", 0.2] for g in gap)


def test_motion_check_rigid_groups_and_spin(r):
    """Drive a shaft turning in a fixed ring: a collar locked to it moves with it, a ring mated only on
    the axis and a face stays behind - a finding unless it is declared free to spin."""
    r(NEW_PART.format(name="mpin")+"opened.append(mpin)\n"
      "with mpin.sketch(mpin.planes.top) as s:\n    s.circle((0,0),.005)\n"
      "mpin.extrude(s,.03)\npinpath=mpin.save(os.path.join(out,'mshaft.SLDPRT'))\n"
      +NEW_PART.format(name="mring")+"opened.append(mring)\n"
      "with mring.sketch(mring.planes.top) as s:\n    s.circle((0,0),.015)\n    s.circle((0,0),.005)\n"
      "mring.extrude(s,.005)\nringpath=mring.save(os.path.join(out,'mring.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "masm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(masm)\n"
      "base=masm.add_component(ringpath)\nshaft=masm.add_component(pinpath,at=(0,.05,0))\n"
      "collar=masm.add_component(ringpath,at=(0,.1,0))\nloose=masm.add_component(ringpath,at=(0,.15,0))\n"
      "def bore(c):\n"
      "    return [f for f in masm.faces.radius(.005) if f.GetComponent()==c][0]\n"
      "P=masm.component_planes\n"
      "for c in (shaft,collar,loose):\n"
      "    masm.mate(bore(c),bore(base),'concentric')\n    masm.mate(P(c).top,P(base).top,'coincident')\n"
      "masm.mate(P(collar).right,P(shaft).right,'parallel')\n"
      "masm.mate(P(shaft).right,P(base).right,'angle',angle=math.radians(40),positioning_only=True)\n"
      "from swpy import analysis\n"
      "Y=((0,0,0),(0,1,0))\n"
      "groups={'frame':{'parts':['mring-1'],'fixed':True,'axis':Y},\n"
      "        'shaft':{'parts':['mshaft-1','mring-2','mring-3'],'axis':Y,'anchor':['mshaft-1']}}\n"
      "mates_before=len(masm.mates())\n"
      "plain=analysis.motion_check(masm,groups,'shaft')\n"
      "spun=analysis.motion_check(masm,groups,'shaft',spin=['mring-3'])\n"
      "mates_after=len(masm.mates())")
    assert r("base.IsFixed()") is True
    assert r("plain['findings']") == ["group shaft does not move as one body: mring-3 move against mshaft-1"]
    assert r("spun['findings']") == []
    assert abs(r("spun['turned']")) == pytest.approx(math.radians(2), abs=1e-9)
    assert r("spun['groups']['shaft']['ratio']") == pytest.approx(1.0, abs=1e-9)
    assert r("spun['groups']['frame']['moved']") < 1e-9
    assert r("spun['restored']") < 1e-6
    assert r("spun['driven_by']") == ["mshaft-1", "mring-1"]
    assert r("mates_after") == r("mates_before")


def test_clearance_manager_cast_and_component_array(r):
    """IClearanceVerificationMgr is newer than the generated Cast table, and SetComponentsOrFacesToCheck
    only registers a dispatch array."""
    r(NEW_PART.format(name="clrpart")+"opened.append(clrpart)\n"
      "with clrpart.sketch(clrpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "clrpart.extrude(s,.04)\npath=clrpart.save(os.path.join(out,'clrpart.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "clrasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(clrasm)\n"
      "a=clrasm.add_component(path)\nb=clrasm.add_component(path,at=(.1,0,0))\n"
      "mgr=clrasm.doc.as_('IAssemblyDoc').ClearanceVerificationManager\n"
      "mgr.IgnoreClearanceEqualToSpecifiedValue=True\nset_ok=mgr.SetComponentsOrFacesToCheck([a,b],None)\n"
      "got=mgr.GetComponentsOrFacesToCheck()")
    assert r("mgr.interfaces") == ["IClearanceVerificationMgr"]
    assert r("mgr.IgnoreClearanceEqualToSpecifiedValue") is True
    assert r("set_ok") == [True, 0]
    assert r("sorted(c.Name2 for c in got)") == ["clrpart-1", "clrpart-2"]


@pytest.mark.parametrize("flip", [False, True])
def test_gear_mate_ratio_and_sense(r, flip):
    tag = "same" if flip else "opposite"
    r(NEW_PART.format(name="gearbase")+"opened.append(gearbase)\n"
      "with gearbase.sketch(gearbase.planes.top) as s:\n    s.circle((0,0),.01)\n    s.circle((.03,0),.01)\n"
      "gearbase.extrude(s,.01)\n"
      f"basepath=gearbase.save(os.path.join(out,'gearbase-{tag}.SLDPRT'))\n"
      +NEW_PART.format(name="gearring")+"opened.append(gearring)\n"
      "with gearring.sketch(gearring.planes.top) as s:\n    s.circle((0,0),.02)\n    s.circle((0,0),.01)\n"
      "gearring.extrude(s,.005)\n"
      f"ringpath=gearring.save(os.path.join(out,'gearring-{tag}.SLDPRT'))\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "gasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(gasm)\n"
      "base=gasm.add_component(basepath)\ng1=gasm.add_component(ringpath,at=(0,.05,0))\ng2=gasm.add_component(ringpath,at=(.03,.05,0))\n"
      "def face(c,x=None):\n"
      "    return [f for f in gasm.faces.radius(.01) if f.GetComponent()==c and (x is None or abs(f.GetSurface().CylinderParams[0]-x)<1e-9)][0]\n"
      "gasm.mate(face(g1),face(base,0.),'concentric')\ngasm.mate(face(g2),face(base,.03),'concentric')\n"
      "def turn(c):\n    d=c.Transform2.ArrayData\n    return math.degrees(math.atan2(d[2],d[0]))\n"
      "start=turn(g2)\n"
      f"gm=gasm.mate(face(g1),face(g2),'gear',ratio=(2,3),flip={flip})\n"
      "gasm.mate(gasm.component_planes(g1).right,gasm.component_planes(base).right,'angle',angle=math.radians(30))\n"
      "a1,a2=turn(g1),turn(g2)-start\n"
      "errors=[m.Name for m in gasm.mates() if m.GetErrorCode2()[0]]")
    assert r("gm.GetTypeName2()") == "MateGearDim"
    assert r("errors") == []
    assert abs(r("a1")) == pytest.approx(30, abs=1e-6)
    assert r("a2") == pytest.approx((1 if flip else -1) * r("a1") * 2 / 3, abs=1e-6)


def test_gear_mate_rejects_bad_ratio(r):
    r("tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "badasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(badasm)\nmessages=[]\n"
      "for kw in [dict(kind='gear'),dict(kind='coincident',ratio=(1,2)),dict(kind='gear',ratio=(0,1)),dict(kind='gear',ratio=(1,))]:\n"
      "    try:\n        badasm.mate(None,None,**kw)\n    except ValueError as e:\n        messages.append(str(e)[:20])\n"
      "    else:\n        messages.append(None)")
    assert None not in r("messages") and len(r("messages")) == 4


# -- Batch 59: interface problems found by competition 13 (indexing head)

OFFSET_BLOCK = (NEW_PART.format(name="offb") + "opened.append(offb)\n"
                "with offb.sketch(offb.planes.front) as s:\n    s.rect((.02, .01), .02, .02)\n"
                "offb.extrude(s, .01)\n")


def test_material_found_in_its_database(r):
    """'1.0503 (C45)' is only in 'SOLIDWORKS DIN Materials': with no database the native search
    refused it ('unknown material', similar: '1.0503 (C45)'). The name now goes with the one database
    that has it; the density read back from the mass properties is the library's 7800 kg/m3, EN-GJL-150
    7250. A name in no database still raises."""
    r(OFFSET_BLOCK + "got = {}\n"
      "for nm in ('1.0503 (C45)', '0.6015 (EN-GJL-150)', 'Tin Bearing Bronze'):\n"
      "    offb.set_material(nm)\n"
      "    m = offb.mass\n"
      "    got[nm] = [*offb.doc.GetMaterialPropertyName2(''), m['mass'] / m['volume']]\n"
      "try:\n    offb.set_material('No such steel 123')\n    bad = None\nexcept ValueError as e:\n    bad = str(e)\n")
    got = r("got")
    assert got["1.0503 (C45)"][1].lower() == "solidworks din materials" and got["1.0503 (C45)"][2] == pytest.approx(7800)
    assert got["0.6015 (EN-GJL-150)"][1].lower() == "solidworks din materials" and got["0.6015 (EN-GJL-150)"][2] == pytest.approx(7250)
    assert got["Tin Bearing Bronze"][1].lower() == "solidworks materials" and got["Tin Bearing Bronze"][2] == pytest.approx(8300)
    assert r("bad") and "unknown material" in r("bad")


def test_image_export_of_a_document_behind_another(r):
    """A part behind a newer document saved as an empty background (lightest pixel 212 of 255, no
    part). export now brings it forward and redraws it: the 20 x 20 mm block shows (pixels darker than
    the blank background), and the other document is active again afterwards."""
    r(OFFSET_BLOCK + "offb.doc.ShowNamedView2('*Isometric', 7)\noffb.doc.ViewZoomtofit2()\n"
      + NEW_PART.format(name="front_doc") + "opened.append(front_doc)\n"
      "img = offb.export(os.path.join(out, 'behind.jpg'))\n"
      "still_front = sw.ActiveDoc.GetTitle() == front_doc.doc.GetTitle()\n"
      "import clr\nclr.AddReference('System.Drawing')\nfrom System.Drawing import Bitmap\n"
      "bmp = Bitmap(img)\n"
      "lum = [bmp.GetPixel(x, y).GetBrightness() for x in range(0, bmp.Width, 16) for y in range(0, bmp.Height, 16)]\n"
      "bmp.Dispose()\ndark = sum(v < .75 for v in lum) / len(lum)\n")
    assert r("still_front") is True
    assert r("dark") > .05


def test_image_export_without_references_fitted(r):
    """The 20 mm block with a sketch line 0.5 m away, sketches shown: zoom to fit takes in the line, so
    the block is a speck (competition 13: hidden planes did the same to small parts). references=False
    hides the line for the image and fit=True zooms after hiding: the block fills far more of the
    image, and the document's hide-all-types setting is back afterwards."""
    r(OFFSET_BLOCK + "offr = offb\nsk = offr.doc.SketchManager\n"
      "offr.planes.top.Select2(False, 0)\nsk.InsertSketch(True)\nsk.CreateLine(.5, .5, 0, .6, .5, 0)\n"
      "sk.InsertSketch(True)\noffr.doc.ClearSelection2(True)\n"
      "offr.doc.SetUserPreferenceToggle(swconst.swUserPreferenceToggle_e.swDisplaySketches, True)\n"
      "offr.doc.ShowNamedView2('*Isometric', 7)\noffr.doc.ViewZoomtofit2()\n"
      "import clr\nclr.AddReference('System.Drawing')\nfrom System.Drawing import Bitmap\n"
      "def dark_share(p):\n"
      "    b = Bitmap(p)\n"
      "    v = [b.GetPixel(x, y).GetBrightness() for x in range(0, b.Width, 8) for y in range(0, b.Height, 8)]\n"
      "    b.Dispose()\n"
      "    return sum(x < .75 for x in v) / len(v)\n"
      "plain = dark_share(offr.export(os.path.join(out, 'refs.jpg')))\n"
      "clean = dark_share(offr.export(os.path.join(out, 'clean.jpg'), options={'references': False, 'fit': True}))\n"
      "hidden_after = offr.doc.GetUserPreferenceToggle(swconst.swUserPreferenceToggle_e.swViewDisplayHideAllTypes)\n")
    assert r("clean") > 5 * r("plain")
    assert r("hidden_after") is False


def test_add_component_origin_anchor(r):
    """A block whose origin is a corner (centre at 20, 10, 5 mm): SOLIDWORKS puts the box centre at the
    insertion point (origin at -20, -10, -5 mm); anchor='origin' puts the origin there, also for the
    first component, which stays fixed."""
    r(OFFSET_BLOCK + "bpath = offb.save(os.path.join(out, 'offb.SLDPRT'))\n"
      "tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "oa = Model(sw.NewDocument(tpl, 0, 0, 0))\nopened.append(oa)\n"
      "c1 = oa.add_component(bpath, anchor='origin')\n"
      "c2 = oa.add_component(bpath, at=(.1, .02, 0), anchor='origin')\n"
      "c3 = oa.add_component(bpath, at=(.1, .02, 0))\n"
      "t = [list(c.Transform2.ArrayData)[9:12] for c in (c1, c2, c3)]\n"
      "fixed = [c1.IsFixed(), c2.IsFixed()]\n")
    t = r("t")
    assert t[0] == pytest.approx([0, 0, 0], abs=1e-12) and t[1] == pytest.approx([.1, .02, 0], abs=1e-12)
    assert t[2] == pytest.approx([.08, .01, -.005], abs=1e-12)
    assert r("fixed") == [True, False]


@pytest.mark.parametrize("phase", [100, 250])
def test_drive_gear_pair_past_ninety_degrees(r, phase):
    """Gears 2:3 with the driving gear turned 100 / 250 deg from the base plane before the gear mate.
    IMeasure folds the angle into 0..90 deg (100 reads 80), and a temporary angle mate at that value
    flipped both gears to the mirrored pose: drive raised and left them there. It now takes the
    supplement when the measured value moves parts (putting them back first): a 10 deg drive completes,
    the driven gear turns -2/3 as far, and only the original three mates remain."""
    r(f"""
tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
def gpart(name, circles, h):
    p = Model(sw.NewDocument(tpl, 0, 0, 0))
    with p.sketch(p.planes.top) as s:
        for c, rad in circles:
            s.circle(c, rad)
    p.extrude(s, h)
    path = p.save(os.path.join(out, name + '.SLDPRT'))
    sw.CloseDoc(p.doc.GetTitle())
    return path
bp = gpart('phbase{phase}', [((0, 0), .01), ((.03, 0), .01)], .01)
rp = gpart('phring{phase}', [((0, 0), .02), ((0, 0), .01)], .005)
pa = Model(sw.NewDocument(sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly), 0, 0, 0))
opened.append(pa)
base = pa.add_component(bp)
g1 = pa.add_component(rp, at=(0, .05, 0))
g2 = pa.add_component(rp, at=(.03, .05, 0))
def face(c, x=None):
    return [f for f in pa.faces.radius(.01) if f.GetComponent() == c and (x is None or abs(f.GetSurface().CylinderParams[0] - x) < 1e-9)][0]
pa.mate(face(g1), face(base, 0.), 'concentric')
pa.mate(face(g2), face(base, .03), 'concentric')
from System import Array, Double
t = math.radians({phase})
d = list(g1.Transform2.ArrayData)
pa.transform_component(g1, sw.GetMathUtility().CreateTransform(Array[Double]([math.cos(t), 0, -math.sin(t), 0, 1, 0, math.sin(t), 0, math.cos(t)] + d[9:12] + [1, 0, 0, 0])))
pa.mate(face(g1), face(g2), 'gear', ratio=(2, 3))
def turn(c):
    d = c.Transform2.ArrayData
    return math.degrees(math.atan2(d[2], d[0]))
t1, t2 = turn(g1), turn(g2)
res = pa.drive((pa.component_planes(g1).right, pa.component_planes(base).right), by=math.radians(10), step=math.radians(5))
d1 = (turn(g1) - t1 + 540) % 360 - 180
d2 = (turn(g2) - t2 + 540) % 360 - 180
mates = [m.GetTypeName2() for m in pa.mates()]
""")
    assert r("res['complete']") is True
    assert abs(r("d1")) == pytest.approx(10, abs=1e-6)
    assert r("d2") / r("d1") == pytest.approx(-2 / 3, abs=1e-9)
    assert r("mates") == ["MateConcentric", "MateConcentric", "MateGearDim"]


def test_multisheet_drawing_and_pdf(r):
    r(NEW_PART.format(name="drawpart")+"opened.append(drawpart)\n"
      "with drawpart.sketch(drawpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "drawpart.extrude(s,.04)\npath=drawpart.save(os.path.join(out,'drawpart.SLDPRT'))\n"
      "multi=drawpart.create_drawing(views=['*Front'])\nopened.append(multi)\n"
      "first=multi.sheets()[0]\n"
      "sheet=multi.add_sheet('Second',(.3,.2),scale=(1,2),first_angle=True)\n"
      "v=multi.add_view(path,'*Front',(.15,.1),scale=2.)\n"
      "bounds=v.GetOutline()")
    assert r("multi.sheets()") == [r("first"),"Second"]
    assert r("sheet.GetSize(0.,0.)")[1:] == pytest.approx([.3,.2])
    assert r("len(multi.views())") == 1
    assert r("bounds[2]-bounds[0]") == pytest.approx(.048)
    assert r("bounds[3]-bounds[1]") == pytest.approx(.068)
    r("multi.activate_sheet(first)")
    assert r("len(multi.views())") == 1
    r("import re\n"
      "pdfs=[multi.export(os.path.join(out,'multi-all.pdf')),multi.export(os.path.join(out,'multi-current.pdf'),all_sheets=False),multi.export(os.path.join(out,'multi-second.pdf'),sheets=['Second'])]\n"
      "pages=[len(re.findall(rb'/Type\\s*/Page\\b',open(path,'rb').read())) for path in pdfs]")
    assert r("pages") == [2,1,1]


def test_configuration_dimensions_and_lifecycle(r):
    r(NEW_PART.format(name="dimcfg")+"opened.append(dimcfg)\n"
      "with dimcfg.sketch(dimcfg.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=dimcfg.extrude(s,.01)\nfname=f.Name\nn='D1@'+fname\n"
      "orig=dimcfg.active_configuration\n"
      "dimcfg.add_configuration('Alt',activate=False)\n"
      "initial=dimcfg.active_configuration\n"
      "dimcfg.dims.set(n,.02,configurations=['Alt'])\n"
      "values=dimcfg.dims.get_values(n,configurations='all')\n"
      "volumes=[]\nfor cfg in (orig,'Alt'):\n"
      "    dimcfg.activate_configuration(cfg)\n    dimcfg.rebuild(force=True)\n    volumes.append(dimcfg.mass['volume'])")
    assert r("initial==orig") is True
    assert r("values") == pytest.approx({r("orig"):.01,"Alt":.02})
    assert r("volumes") == pytest.approx([.000006,.000012])
    r("dimcfg.dims.set(n,.03,configurations='all')\n"
      "values=dimcfg.dims.get_values(n,configurations='all')\n"
      "active_after_read=dimcfg.active_configuration\n"
      "dimcfg.modify_feature(fname,lambda fd:fd.SetDepth(True,.025))")
    assert r("values") == pytest.approx({r("orig"):.03,"Alt":.03})
    assert r("active_after_read") == "Alt"
    assert r("dimcfg.mass['volume']") == pytest.approx(.000015)
    r("try:\n    dimcfg.delete_configuration('Alt')\nexcept ValueError:\n    rejected=True\nelse:\n    rejected=False\n"
      "dimcfg.activate_configuration(orig)\ndimcfg.delete_configuration('Alt')")
    assert r("rejected") is True
    assert r("dimcfg.configurations()") == [r("orig")]


def test_configuration_global_values(r):
    r(NEW_PART.format(name="globalcfg")+"opened.append(globalcfg)\n"
      "with globalcfg.sketch(globalcfg.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=globalcfg.extrude(s,.01)\nn='D1@'+f.Name\n"
      "orig=globalcfg.active_configuration\n"
      "globalcfg.globals['Depth']=.02\n"
      "globalcfg.globals['LengthInches']='1in'\n"
      "globalcfg.globals['Count']=3\n"
      "units=[globalcfg.globals[k] for k in ('Depth','LengthInches','Count')]\n"
      "globalcfg.add_configuration('Alt')\n"
      "globalcfg.globals.set('Depth',.03,configurations=['Alt'])\n"
      "values=[]\nfor cfg in (orig,'Alt'):\n"
      "    globalcfg.activate_configuration(cfg)\n    values.append(globalcfg.globals['Depth'])")
    assert r("units") == pytest.approx([.02,.0254,3])
    assert r("values") == pytest.approx([.02,.03])
    r("globalcfg.globals.set('Depth',.04,configurations='all')\n"
      "values=[]\nfor cfg in (orig,'Alt'):\n"
      "    globalcfg.activate_configuration(cfg)\n    values.append(globalcfg.globals['Depth'])")
    assert r("values") == pytest.approx([.04,.04])


def test_drawing_view_configuration(r):
    r(NEW_PART.format(name="viewcfg")+"opened.append(viewcfg)\n"
      "with viewcfg.sketch(viewcfg.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "f=viewcfg.extrude(s,.01)\nn='D1@'+f.Name\norig=viewcfg.active_configuration\n"
      "viewcfg.add_configuration('Alt')\nviewcfg.dims.set(n,.04,configurations=['Alt'])\n"
      "viewcfg.activate_configuration(orig)\nviewcfg.rebuild(force=True)\n"
      "path=viewcfg.save(os.path.join(out,'viewcfg.SLDPRT'))\n"
      "dr=viewcfg.create_drawing(views=None)\nopened.append(dr)\n"
      "v1=dr.add_view(path,'*Right',(.08,.1),scale=1.,config=orig)\n"
      "v2=dr.add_view(path,'*Right',(.18,.1),scale=1.,config='Alt')\n"
      "dr.rebuild(force=True)\n"
      "outlines=[v.GetOutline() for v in (v1,v2)]")
    assert r("[v1.ReferencedConfiguration,v2.ReferencedConfiguration]") == [r("orig"),"Alt"]
    widths=[v[2]-v[0] for v in r("outlines")]
    assert widths[1]-widths[0] == pytest.approx(.03)


# -- Batch 28: drawing annotation (sections, details, dimensions, notes, BOM, balloons, title block)

DRAWN_BLOCK = (NEW_PART.format(name="dblk") + "opened.append(dblk)\n"
               "with dblk.sketch(dblk.planes.front) as s:\n    s.rect((0, 0), .04, .03)\n"
               "dblk.extrude(s, .02)\n"
               "with dblk.sketch(dblk.planes.front) as s:\n    s.circle((0, 0), .005)\n"
               "dblk.cut(s)\ndpath = dblk.save(os.path.join(out, 'dblk.SLDPRT'))\n")


def test_drawing_section_detail_dimensions(r):
    r(DRAWN_BLOCK + "from swpy import drawing as D\n"
      "dd = dblk.create_drawing('gb', units='mm')\nopened.append(dd)\n"
      "front = dd.views()[0]\nnviews = len(dd.views())")
    assert r("dd.doc.GetUserPreferenceIntegerValue(swconst.swUserPreferenceIntegerValue_e.swUnitSystem)") == 5
    # section through the hole: two hatched faces either side of it
    r("sec = dd.section_view(front, ((0, 0, 0), (.01, 0, 0)), (.0629, .03))")
    assert r("sec.Type, sec.GetFaceHatchCount()") == [2, 2]
    msg = r("try:\n    dd.section_view(front, ((0, .05, 0), (.01, .05, 0)), (.2, .03), 'Z')\n    m = 'no error'\n"
            "except FeatureError as e:\n    m = str(e)\nm")
    assert "misses" in msg
    assert r("len(dd.views())") == r("nviews") + 1          # the failed section left nothing behind
    r("det = dd.detail_view(front, (.005, 0, 0), .006, (.22, .17))")
    assert r("det.Type, det.ScaleDecimal / front.ScaleDecimal") == [3, 2]
    r("e = D.view_edges(front)\n"
      "d1 = dd.dimension(front, e.circular()[0], kind='diameter')\n"
      "d2 = dd.dimension(front, e.parallel(X).sort(key=lambda x: x.GetCurve().LineParams[1])[-1])\n"
      "d3 = dd.dimension(front, *e.parallel(Y), kind='horizontal')\n"
      "side = [x for x in dblk.edges.parallel(Y) if abs(x.GetCurve().LineParams[2] - .02) < 1e-9][0]\n"
      "d4 = dd.dimension(front, side)\n"                                  # an edge taken from the part itself
      "dims = [d1, d2, d3, d4]\nbox = front.GetOutline()")
    assert r("[D.dimension_value(d) for d in dims]") == pytest.approx([.01, .04, .04, .03])
    assert r("d1.Type2") == swconst_value(r, "swDimensionType_e.swDiameterDimension")
    pos = r("[list(d.GetAnnotation().GetPosition())[:2] for d in dims]")
    box = r("list(box)")
    assert len({(round(x, 4), round(y, 4)) for x, y in pos}) == 4            # no two texts on top of each other
    assert pos[1][1] > box[3] and pos[2][1] > pos[1][1]                       # stacked above the view
    assert pos[3][0] < box[0] or pos[3][0] > box[2]                           # beside it
    msg = r("try:\n    dd.dimension(front, e[0], kind='ordinate')\n    m = 'no error'\nexcept ValueError as e:\n    m = str(e)\nm")
    assert "unknown dimension kind" in msg


CHAMFERED_BLOCK = (DRAWN_BLOCK.replace("dpath = dblk.save(os.path.join(out, 'dblk.SLDPRT'))\n", "") +
                   "corner = [x for x in dblk.edges.parallel(Z) if x.GetCurve().LineParams[0] > .019"
                   " and x.GetCurve().LineParams[1] > .014]\ndblk.chamfer(corner, .004)\n"
                   "dpath = dblk.save(os.path.join(out, 'dblk_ch.SLDPRT'))\n")


def test_drawing_tolerances_angles_symbols(r):
    """A 40 x 30 block with a 10 mm hole and a 4 mm chamfer on one corner: the hole diameter takes a
    bilateral -0.02/+0.05, then an H7 fit; a length a symmetric +-0.1. The angle between the chamfer and
    the top edge is the 135 deg the segments form; the chamfer dimension gives 45 deg and the chamfer
    edge's 4 sqrt2 mm; parallel edges are refused for an angle. A surface finish, datum A and a
    parallelism frame 0.02 to A (from a length in m, shown in mm) attach to the top edge; a position
    frame with a diameter zone at MMC to A and B."""
    r(CHAMFERED_BLOCK + "from swpy import drawing as D\n"
      "dt = dblk.create_drawing('gb', units='mm')\nopened.append(dt)\nfront = dt.views()[0]\n"
      "e = D.view_edges(front)\nlines = [x for x in e if x.GetCurve().IsLine()]\n"
      "ch = [x for x in lines if abs(abs(x.GetCurve().LineParams[3]) - abs(x.GetCurve().LineParams[4])) < 1e-6"
      " and abs(x.GetCurve().LineParams[3]) > .1][0]\n"
      "top = [x for x in lines if abs(x.GetCurve().LineParams[4]) < 1e-9 and x.GetCurve().LineParams[1] > .014][0]\n"
      "bottom = [x for x in lines if abs(x.GetCurve().LineParams[4]) < 1e-9 and x.GetCurve().LineParams[1] < -.014][0]\n"
      "dia = dt.dimension(front, e.circular()[0], kind='diameter')\n"
      "t1 = dt.tolerance(dia, 'bilateral', -.02 * mm, .05 * mm)\n"
      "t2 = dt.tolerance(dia, 'fit', hole_fit='H7')\nfit = dia.GetDimension2(0).Tolerance.Type\n"
      "ln = dt.dimension(front, top)\nt3 = dt.tolerance(ln, 'symmetric', upper=.1 * mm)\n"
      "ang = dt.dimension(front, ch, top, kind='angular')\n"
      "cha = dt.dimension(front, ch, top, kind='chamfer')\n"
      "try:\n    dt.dimension(front, top, bottom, kind='angular')\n    perr = None\nexcept ValueError as x:\n    perr = str(x)\n"
      "sf = dt.surface_finish(front, top, (.12, .2), 'Ra 1.6')\n"
      "dat = dt.datum(front, bottom, 'A', (.1, .12))\n"
      "par = dt.geometric_tolerance(front, top, 'parallelism', .02 * mm, 'A', at=(.13, .21))\n"
      "pos = dt.geometric_tolerance(front, None, 'position', '0.05', ['A', 'B'], at=(.13, .23), diameter=True, material='mmc')\n"
      "got = [t1, t2['kind'], fit, t3, D.dimension_value(ang), cha.GetDimension2(0).SystemValue,"
      " cha.GetDimension2(1).SystemValue, perr,"
      " sf.GetText(swconst.swSurfaceFinishSymbolText_e.swSFSymbolMaximumRoughness), sf.GetSymbol(),"
      " len(sf.GetAnnotation().GetAttachedEntities3() or []), dat.GetLabel(),"
      " list(par.GetFrameValues(1)), list(par.GetFrameSymbols(1))[:2], len(par.GetAnnotation().GetAttachedEntities3() or []),"
      " list(pos.GetFrameValues(1)), list(pos.GetFrameSymbols(1))[:3]]")
    (t1, t2, fit, t3, ang, cha_angle, cha_len, perr, ra, sym, sf_att, label, par_v, par_s, par_att,
     pos_v, pos_s) = r("got")
    assert t1 == {"kind": "bilateral", "lower": pytest.approx(-2e-5), "upper": pytest.approx(5e-5)}
    assert t2 == "fit" and fit == swconst_value(r, "swTolType_e.swTolFIT")
    assert t3["lower"] == pytest.approx(-1e-4) and t3["upper"] == pytest.approx(1e-4)
    assert ang == pytest.approx(3 * math.pi / 4)
    assert cha_angle == pytest.approx(math.pi / 4) and cha_len == pytest.approx(.004 * math.sqrt(2))
    assert "not parallel" in perr
    assert ra == "Ra 1.6" and sym == swconst_value(r, "swSFSymType_e.swSFMachining_Req") and sf_att == 1
    assert label == "A"
    assert par_v[:3] == ["0.02", "", "A"] and par_s == [swconst_value(r, "swGtolGeomCharSymbol_e.swGcsPARALLEL"), 0]
    assert par_att == 1
    assert pos_v[:4] == ["0.05", "", "A", "B"]
    assert pos_s == [swconst_value(r, "swGtolGeomCharSymbol_e.swGcsPOSITION"), 1,
                     swconst_value(r, "swGtolMatCondition_e.swMcMMC")]


def test_drawing_tables_and_views(r):
    """Hole table of the block's hole from the lower-left corner: A1 at X 20, Y 15, 10 mm thru. A
    general table keeps its texts. Two revisions go into one revision table (made on the first),
    with descriptions. A view projected to the right of the front view is beside it; an auxiliary view
    of the chamfer edge is a new auxiliary view."""
    r(CHAMFERED_BLOCK + "from swpy import drawing as D\n"
      "dv = dblk.create_drawing('gb', units='mm')\nopened.append(dv)\nfront = dv.views()[0]\n"
      "e = D.view_edges(front)\n"
      "ch = [x for x in e if x.GetCurve().IsLine() and abs(abs(x.GetCurve().LineParams[3]) - abs(x.GetCurve().LineParams[4])) < 1e-6"
      " and abs(x.GetCurve().LineParams[3]) > .1][0]\n"
      "holes = D.table_text(dv.hole_table(front, (.25, .1)))\n"
      "gen = D.table_text(dv.table([['Part', 'Qty'], ['blk', 1]], (.05, .08)))\n"
      "rev1 = dv.revision('first issue', approved='LB')\nrev2 = dv.revision('hole 10 mm')\n"
      "n = len(dv.views())\nbox = front.GetOutline()\n"
      "proj = dv.projected_view(front, (box[2] + .08, (box[1] + box[3]) / 2))\n"
      "aux = dv.auxiliary_view(front, ch, (.3, .05))\n"
      "got = [holes, gen, rev1, rev2, len(dv.views()) - n, list(box), list(proj.GetOutline()), proj.Type, aux.Type]")
    holes, gen, rev1, rev2, added, box, pbox, ptype, atype = r("got")
    assert holes[0][:4] == ["TAG", "X LOC", "Y LOC", "SIZE"]
    assert holes[1][:3] == ["A1", "20", "15"] and "10" in holes[1][3] and "THRU" in holes[1][3]
    assert gen == [["Part", "Qty"], ["blk", "1"]]
    head = next(row for row in rev2 if "DESCRIPTION" in row)
    col = head.index("DESCRIPTION")
    body = rev2[rev2.index(head) + 1:]
    assert [row[col] for row in body] == ["first issue", "hole 10 mm"]
    assert len(rev1) == len(rev2) - 1 and body[0][head.index("APPROVED")] == "LB"
    assert added == 2 and pbox[0] > box[2]                                     # to the right
    assert ptype == swconst_value(r, "swDrawingViewTypes_e.swDrawingProjectedView")
    assert atype == swconst_value(r, "swDrawingViewTypes_e.swDrawingAuxiliaryView")


def test_drawing_model_items_marks_notes_title(r):
    r(DRAWN_BLOCK + "from swpy import drawing as D\n"
      "dn = dblk.create_drawing('gb', units='mm')\nopened.append(dn)\nfront = dn.views()[0]\n"
      "items = dn.model_items()\n"
      "shown = [round(a.GetSpecificAnnotation().GetDimension2(0).SystemValue, 6) for v in dn.views()"
      " for a in (v.GetAnnotations() or []) if a.GetType() == 4]")
    assert r("shown") == [.02]                         # the extrude depth, once although two views show it
    assert r("len([a for a in items if a.GetType() == 4])") == 1
    assert r("len(dn.center_marks(front)), len(dn.center_marks(front))") == [1, 1]
    r("sec = dn.section_view(front, ((0, 0, 0), (.01, 0, 0)), (.0629, .03))\n"
      "hole = [f for f in sec.GetVisibleEntities2(None, 3) if f.GetSurface().IsCylinder()][0]\n"
      "cl = dn.center_line(sec, hole)")
    assert r("sec.GetCenterLineCount()") == 1
    r("n = dn.note('NOTE 1', (.02, .02))\n"
      "rq = dn.requirements(['未注倒角 C0.5', '去毛刺'], (.2, .06))")
    assert r("[list(n.GetAnnotation().GetPosition())[:2], n.GetText()]") == [pytest.approx([.02, .02]), "NOTE 1"]
    in_views = r("[a.GetSpecificAnnotation().GetText() for v in dn.views() for a in (v.GetAnnotations() or [])"
                 " if a.GetType() == 6]")
    assert not [t for t in in_views if t.startswith(("NOTE", "技术"))]       # on the sheet, not in a view
    assert r("rq.GetText()") == "技术要求\r\n1. 未注倒角 C0.5\r\n2. 去毛刺"
    assert r("rq.GetAnnotation().GetTextFormat(0).TypeFaceName, n.GetAnnotation().GetTextFormat(0).TypeFaceName") \
        == ["FangSong", "Century Gothic"]
    assert "a3 - gb" in r("list(D.sheet_formats())")
    r("dn.add_sheet('GB', (.42, .297), template='a3 - gb')\n"
      "tb = dn.title_block(DrawnBy='Li', Material='ABS')")
    tb = r("tb")
    assert tb["DrawnBy"] == "Li" and tb["Material"] == "ABS" and tb["SW-Sheet Name"] == "GB"
    assert r("dn.props['DrawnBy']") == "Li"
    msg = r("try:\n    dn.add_sheet('X', (.42, .297), template='no such format')\n    m = 'no error'\n"
            "except ValueError as e:\n    m = str(e)\nm")
    assert "no sheet format" in msg


def test_drawing_bom_table_and_balloons(r):
    r(DRAWN_BLOCK + NEW_PART.format(name="dpin") + "opened.append(dpin)\n"
      "with dpin.sketch(dpin.planes.top) as s:\n    s.circle((0, 0), .004)\n"
      "dpin.extrude(s, .03)\npinpath = dpin.save(os.path.join(out, 'dpin.SLDPRT'))\n"
      "atpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "dasm = Model(sw.NewDocument(atpl, 0, 0, 0))\nopened.append(dasm)\n"
      "dasm.add_component(dpath)\ndasm.add_component(pinpath, at=(.06, 0, 0))\ndasm.add_component(pinpath, at=(.08, 0, 0))\n"
      "dasm.save(os.path.join(out, 'dasm.SLDASM'))\n"
      "from swpy import drawing as D\n"
      "ad = dasm.create_drawing('gb', views=['*Isometric'], units='mm')\nopened.append(ad)\nav = ad.views()[0]\n"
      "bt = ad.bom_table(av, (.15, .2))\nballs = ad.balloons(av)\nrows = D.table_text(bt)")
    rows = r("rows")
    assert rows[0] == ["ITEM NO.", "PART NUMBER", "DESCRIPTION", "QTY."]
    assert sorted([row[1], row[3]] for row in rows[1:]) == [["dblk", "1"], ["dpin", "2"]]
    part_of = {row[0]: row[1] for row in rows[1:]}
    balls = r("balls")
    assert sorted(b[0] for b in balls) == ["1", "2"]
    assert all(comp.rsplit("-", 1)[0] == part_of[num] for num, comp in balls)   # balloon number = BOM row
    assert r("D.table_text(bt) == rows")                                          # numbering settled
    msg = r("try:\n    ad.bom_table(av, (.15, .2), kind='flat')\n    m = 'no error'\nexcept ValueError as e:\n    m = str(e)\nm")
    assert "unknown BOM kind" in msg



def test_drawing_assembly_section_balloons_sheet(r):
    """Assembly drawing parts (gearbox drawing, B56): a 40 x 30 x 20 block and two 8 mm pins standing
    30 mm tall at x 60 / 80. A sheet at 1:1.5 keeps that scale after its first view (automatic view
    scaling had made it 1:2); the first sheet is deleted. view_edges of the front view covers all three
    components, and pin points mapped through their components lie 20 mm x 2/3 apart. A section at
    y = 10 hatches the block and both pins; with the pins excluded, two hatches fewer. Two blocks
    side by side, cut: auto hatching gives the touching pair two directions, without it one (pins
    standing apart keep the block's direction: only adjacent components alternate). View scales 1/3 and (1, 1.5)
    are stored as ratios (the label shows 1:3, 1:1.5, not 0.333333:1). Balloons with
    own numbers are notes, not BOM balloons, one per part, in columns beside the view. A general
    table takes column widths, row height and FangSong for Chinese text; a title-block table merged
    cells and a thick border. The GB frame is 25 / 10 mm in, and as wide as the sheet at 1:1.5 (the
    sheet sketch scales its coordinates: drawn unscaled, the frame came out two thirds of the sheet); a section view moves off its parent's
    line; a view arrow carries its letter. view_edges finds the block in the section view by name or by
    the assembly's component (the section holds its own copies, which gave nothing); axes drawn
    through the pins (sketch lines in the view) dimension to 20 mm apart, at model size."""
    r(DRAWN_BLOCK + NEW_PART.format(name="spin") + """opened.append(spin)
with spin.sketch(spin.planes.top) as s:
    s.circle((0, 0), .004)
spin.extrude(s, .03)
spinpath = spin.save(os.path.join(out, 'spin.SLDPRT'))
atpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)
sasm = Model(sw.NewDocument(atpl, 0, 0, 0))
opened.append(sasm)
sasm.add_component(dpath)
sasm.add_component(spinpath, at=(.06, 0, 0))
sasm.add_component(spinpath, at=(.08, 0, 0))
apath = sasm.save(os.path.join(out, 'sasm.SLDASM'))
from swpy import drawing as D
sd = sasm.create_drawing('gb', views=None, units='mm')
opened.append(sd)
first = sd.sheets()[0]
sh = sd.add_sheet('S', (.42, .297), scale=(1, 1.5))
sd.delete_sheet(first)
front = sd.add_view(apath, '*Front', (.12, .1))
sheet_scale = list(sh.GetProperties2())[2:4]
edges = D.view_edges(front)
names = sorted({D.entity_component(e).Name2 for e in edges})
def top_centre(name):
    e = next(e for e in D.view_edges(front) if D.entity_component(e).Name2 == name
             and e.GetCurve().IsCircle() and e.GetCurve().CircleParams[1] > .029)
    return D.to_sheet(front, e.GetCurve().CircleParams[:3], D.entity_component(e))
c1, c2 = top_centre('spin-1'), top_centre('spin-2')
s1 = sd.section_view(front, ((-.1, .01, 0), (.2, .01, 0)), (.12, .25), 'A')
s2 = sd.section_view(front, ((-.1, .01, 0), (.2, .01, 0)), (.3, .25), 'B', exclude=['spin'], auto_hatch=False)
hatches = [s1.GetFaceHatchCount(), s2.GetFaceHatchCount()]
auto = [s1.GetSection().GetAutoHatch(), s2.GetSection().GetAutoHatch()]
pair = Model(sw.NewDocument(atpl, 0, 0, 0))
opened.append(pair)
pair.add_component(dpath)
pair.add_component(dpath, at=(.04, 0, 0))
ppath = pair.save(os.path.join(out, 'pair.SLDASM'))
pd = pair.create_drawing('gb', views=None, units='mm')
opened.append(pd)
pf = pd.add_view(ppath, '*Front', (.15, .1), scale=(1, 2))
angles = [sorted({round(h.Angle, 6) for h in pd.section_view(pf, ((-.1, .01, 0), (.2, .01, 0)), at, k,
                                                             auto_hatch=k == 'A').GetFaceHatches()})
          for at, k in (((.15, .2), 'A'), ((.3, .2), 'B'))]
third = sd.add_view(apath, '*Top', (.35, .16), scale=1 / 3)
ratios = [list(third.ScaleRatio), list(sd.add_view(apath, '*Right', (.38, .16), scale=(1, 1.5)).ScaleRatio)]
excluded = sorted(c.Name2 for c in s2.GetSection().GetExcludedComponents())
balls = sd.balloons(front, layout='sides', style='underline', numbers={'dblk': '1', 'spin': '2'})
box = list(front.GetOutline())
notes = [a for a in front.GetAnnotations() if a.GetType() == 6]
kinds = [a.GetSpecificAnnotation().IsBomBalloon() for a in notes]
xs = [a.GetPosition()[0] for a in notes]
t = sd.table([['序号', '名称'], ['1', 'dblk']], (.3, .1), widths=[.01, .03], row_height=.007, text_height=.0035)
tab = [[t.GetColumnWidth(0), t.GetColumnWidth(1)], t.GetTextFormat().TypeFaceName, round(t.GetTextFormat().CharHeight, 6)]
inner = sd.frame()
segs = list(D._drawing(sd).GetFirstView().GetSketch().GetSketchSegments() or [])
xs = [v for g in segs if g.GetType() == 0 for p in (g.GetStartPoint2(), g.GetEndPoint2()) for v in [p.X]]
frame_span = (max(xs) - min(xs)) * sheet_scale[0] / sheet_scale[1]
tb = sd.table([['名称', '', '比例'], ['', '', '1:1']], (.25, .06), widths=[.02, .02, .02], row_height=.01,
              merge=[(0, 0, 1, 1)], border='thick')
merged = [tb.IsCellMerged(1, 1) if hasattr(tb, 'IsCellMerged') else None, tb.BorderLineWeight]
moved = list(sd.place_view(s2, (.33, .08)).Position)
arrow = sd.view_arrow((.3, .2), 'B').GetText()
in_section = [len(D.view_edges(s1, 'dblk-1')), len(D.view_edges(s1, sasm.component('dblk-1'))),
              len(D.view_edges(s1, 'nothing-1'))]
copies = sorted({D.entity_component(e).Name2.rsplit('/', 1)[-1] for e in D.view_edges(s1, 'dblk-1')})
pin_axis = sd.axis_line(front, (c1[0], c1[1] - .02), (c1[0], c1[1] + .005))
pin_axis2 = sd.axis_line(front, (c2[0], c2[1] - .02), (c2[0], c2[1] + .005))
pitch = D.dimension_value(sd.dimension(front, pin_axis, pin_axis2))
""")
    assert r("sheet_scale") == [1.0, 1.5] and r("sd.sheets()") == ["S"]
    assert r("front.ScaleDecimal") == pytest.approx(2 / 3)
    assert r("names") == ["dblk-1", "spin-1", "spin-2"]
    c1, c2 = r("c1"), r("c2")
    assert abs(c2[0] - c1[0]) == pytest.approx(.02 * 2 / 3) and c1[1] == pytest.approx(c2[1])
    h1, h2 = r("hatches")
    assert h1 - h2 == 2 and r("excluded") == ["spin-1", "spin-2"]
    assert r("auto") == [True, False]
    a1, a2 = r("angles")
    assert len(a1) == 2 and len(a2) == 1       # touching blocks: two directions with auto hatching, one without
    assert r("ratios") == [[1.0, 3.0], [1.0, 1.5]]
    assert sorted(r("balls")) == [["1", "dblk-1"], ["2", "spin-1"]] or sorted(r("balls")) == [["1", "dblk-1"], ["2", "spin-2"]]
    box = r("box")
    assert r("kinds") == [False, False] and all(x < box[0] or x > box[2] for x in r("xs"))
    widths, face, height = r("tab")
    assert widths == pytest.approx([.01, .03]) and face == "FangSong" and height == pytest.approx(.0035)
    assert r("inner") == pytest.approx([.025, .01, .41, .287])
    assert r("frame_span") == pytest.approx(.42)       # the sheet sketch is at sheet scale (B60)
    assert r("merged")[1] == swconst_value(r, "swLineWeights_e.swLW_THICK") and r("merged")[0][0] is True   # (merged, first row, first column)
    assert r("moved") == pytest.approx([.33, .08]) and r("arrow") == "B"
    # a section view shows its own copies of the components: by name or by the assembly's component
    sec, by_comp, none = r("in_section")
    assert sec > 0 and by_comp == sec and none == 0 and r("copies") == ["dblk-1"]
    assert r("pitch") == pytest.approx(.02, abs=1e-9)   # axis to axis at model size on the 1:1.5 sheet


# -- Batch 29: Hole Wizard holes and cosmetic threads from the native standard tables

def _cone(r, half=math.radians(59)):
    return math.pi * r * r * (r / math.tan(half)) / 3


def test_hole_wizard_kinds_match_the_tables(r):
    r(NEW_PART.format(name="hw") + "opened.append(hw)\n"
      "with hw.sketch(hw.planes.top) as s:\n    s.rect((0, 0), .08, .04)\n"
      "hw.extrude(s, .02)\nfrom swpy import holes\n"
      "top = lambda: hw.faces.normal(Y).largest()\nremoved = {}\n"
      "def make(name, pts, **kw):\n"
      "    v = hw.mass['volume']\n    f = hw.hole(top(), pts, 'M6', **kw)\n"
      "    removed[name] = (v - hw.mass['volume']) / mm**3\n    return f\n"
      "tap = make('tap', [(-.03, .02, -.01), (-.03, .02, .01)], depth=.012)\n"
      "make('tap_thru', [(.03, .02, .01)])\n"
      "make('clear', [(-.01, .02, -.01)], kind='clearance')\n"
      "make('clear_blind', [(-.01, .02, .01)], kind='clearance', depth=.01, fit='close')\n"
      "make('cbore', [(.01, .02, -.01)], kind='cbore')\n"
      "make('csink', [(.03, .02, -.01)], kind='csink')\n"
      "fd = tap.GetDefinition()")
    # GB table values (GB/T 70.1 counterbore 11 x 6.8, GB/T 2673 countersink 12.8 x 90 deg)
    assert r("holes.size_data('tap', 'M6')") == {"fastener": "Tapped hole", "pitch": pytest.approx(.001),
                                                 "tap_drill": pytest.approx(.005), "thread_diameter": pytest.approx(.006)}
    cb = r("holes.size_data('cbore', 'M6')")
    assert (cb["normal"], cb["close"], cb["cbore_diameter"], cb["cbore_depth"]) == pytest.approx((.0066, .0064, .011, .0068))
    v = r("removed")
    pi = math.pi
    assert v["tap"] == pytest.approx(2 * (pi * 2.5 ** 2 * 15 + _cone(2.5)), rel=1e-6)      # tap drill 5, 12 + 3 pitches
    assert v["tap_thru"] == pytest.approx(pi * 2.5 ** 2 * 20, rel=1e-6)
    assert v["clear"] == pytest.approx(pi * 3.3 ** 2 * 20, rel=1e-6)
    assert v["clear_blind"] == pytest.approx(pi * 3.2 ** 2 * 10 + _cone(3.2), rel=1e-6)
    assert v["cbore"] == pytest.approx(pi * 5.5 ** 2 * 6.8 + pi * 3.3 ** 2 * 13.2, rel=1e-6)
    h = 6.4 - 3.3                                                                          # 90 deg countersink
    assert v["csink"] == pytest.approx(pi * h / 3 * (6.4 ** 2 + 6.4 * 3.3 + 3.3 ** 2) + pi * 3.3 ** 2 * (20 - h), rel=1e-6)
    assert r("fd.Type, fd.ThreadDepth, fd.TapDrillDepth, fd.DrillAngle") == \
        [r("swconst.swWzdHoleTypes_e.swTapBlindCosmeticThread"), pytest.approx(.012), pytest.approx(.015),
         pytest.approx(math.radians(118))]
    assert r("len(holes._threads(tap))") == 2
    assert r("[t.GetDefinition().BlindDepth for t in holes._threads(tap)]") == pytest.approx([.012, .012])
    r("n = hw.doc.GetFeatureCount()\nerrs = []\n"
      "for args, kw in [((top(), [(0, .02, 0)], 'M7'), {}), ((top(), [(0, .05, 0)], 'M6'), {}),\n"
      "                 ((top(), [(0, .02, 0)], 'M6'), dict(kind='slot')), ((top(), [(0, .02, 0)], 'M6'), dict(fit='snug')),\n"
      "                 ((top(), [(0, .02, 0)], 'M6'), dict(kind='clearance', drill_depth=.02))]:\n"
      "    try:\n        hw.hole(*args, **kw)\n        errs.append(None)\n    except (ValueError, FeatureError) as e:\n"
      "        errs.append(str(e)[:40])")
    assert None not in r("errs")
    assert r("hw.doc.GetFeatureCount() == n")                                           # nothing left behind


def test_hole_standards_and_cosmetic_thread(r):
    r(NEW_PART.format(name="ct") + "opened.append(ct)\n"
      "with ct.sketch(ct.planes.top) as s:\n    s.circle((0, 0), .003)\n"
      "ct.extrude(s, .02)\nfrom swpy import holes\n"
      "edge = ct.edges.circular()[0]\nthread = ct.cosmetic_thread(edge, 'M6', depth=.012)\nfd = thread.GetDefinition()")
    assert {"GB", "ISO", "DIN"} <= set(r("holes.standards()"))
    assert r("fd.Size, fd.BlindDepth, fd.Standard") == ["M6", pytest.approx(.012), r("swconst.swWzdHoleStandards_e.swStandardGB")]
    assert r("fd.Diameter") == pytest.approx(.004917, abs=1e-6)              # minor diameter on a shaft
    r("n = ct.doc.GetFeatureCount()\n"
      "try:\n    ct.cosmetic_thread(ct.edges.circular()[0], 'M6x1.0')\n    m = 'no error'\nexcept FeatureError as e:\n    m = str(e)")
    assert "no 'M6x1.0' machine thread" in r("m")                          # SOLIDWORKS would have made an M8
    assert r("ct.doc.GetFeatureCount() == n")
    iso = r("holes.size_data('csink', 'M6', 'ISO')")
    assert iso["fastener"] == "Hex Socket CTSK Head ISO 10642" and iso["csink_diameter"] == pytest.approx(.01344)
    assert iso["normal"] == pytest.approx(.0066)                            # from the ISO screw clearances
    assert "Hex Socket Head ISO 4762" in r("list(holes.fastener_types('cbore', 'ISO'))")


def test_toolbox_part_sizes_a_copy_of_the_master(r):
    r("from swpy import toolbox\nimport os\ntb = os.path.join(out, 'toolbox')\n"
      "masters = {n: os.path.getmtime(toolbox.master(n)) for n in ('GB/T 6170', 'GB/T 70.1')}\n"
      "nut = toolbox.part('GB/T 6170', 'M8', tb)\n"
      "s20 = toolbox.part('GB/T 70.1', 'M6', tb, length=20)\n"
      "s40 = toolbox.part('GB/T 70.1', 'M6', tb, length=40)\n"
      "def look(p):\n"
      "    doc = sw.OpenDoc6(p.path, 1, 1, p.config, 0, 0)[0]\n"
      "    doc.ShowConfiguration2(p.config)\n"
      "    m = Model(doc)\n"
      "    th = doc.FeatureByName('ThreadCosmetic1')\n"
      "    got = dict(box=list(m.bodies()[0].GetBodyBox()), flag=doc.Extension.ToolboxPartType,\n"
      "               props=dict(m.props.config(p.config).items()), cfgs=sorted(doc.GetConfigurationNames()),\n"
      "               thread=(th.IsSuppressed2(1, None)[0], th.GetDefinition().BlindDepth))\n"
      "    sw.CloseDoc(doc.GetTitle())\n"
      "    return got\n"
      "n, a, b = look(nut), look(s20), look(s40)")
    n, a, b = r("n"), r("a"), r("b")
    assert r("os.path.dirname(nut.path) == tb and nut.config") == "GB_FASTENER_NUT_SNAB1 M8-C"
    assert n["box"] == pytest.approx([-.0075056, -.0065, -.0068, .0075056, .0065, 0], abs=1e-6)  # s 13, m 6.8
    assert n["thread"] == [False, pytest.approx(.0068)]                     # cosmetic thread through the nut
    assert n["flag"] == r("swconst.swToolBoxPartType_e.swToolboxCopiedPart")
    assert n["props"]["Designation"] == "Hexagon nut style 1 GB-T 6170-2000 - M8-C" and n["props"]["Size"] == "M8"
    assert a["box"][3] - a["box"][0] == pytest.approx(.026) and b["box"][3] - b["box"][0] == pytest.approx(.046)
    assert a["box"][4] - a["box"][1] == pytest.approx(.010)                 # head dk 10
    assert a["thread"][1] == pytest.approx(.020) and b["thread"][1] == pytest.approx(.024)   # b = 2d + 12
    assert r("s20.path == s40.path")                                        # one file, a configuration per size
    r("again = toolbox.part('GB/T 70.1', 'M6', tb, length=20)\n"
      "doc = sw.OpenDoc6(again.path, 1, 1, '', 0, 0)[0]\ncfgs = sorted(doc.GetConfigurationNames())\n"
      "sw.CloseDoc(doc.GetTitle())")
    assert r("cfgs") == a["cfgs"] and len(a["cfgs"]) == 4                  # reused, not added again
    assert r("all(os.path.getmtime(toolbox.master(n)) == t for n, t in masters.items())")
    r("try:\n    toolbox.part('GB/T 6170', 'M8', os.path.join(toolbox.database().root, 'browser', 'x'))\n"
      "    m = 'no error'\nexcept ValueError as e:\n    m = str(e)")
    assert "outside the Toolbox folder" in r("m")


DIAG_BLOCK = (NEW_PART + "opened.append({name})\n"
              "with {name}.sketch({name}.planes.top) as s:\n    s.corner_rect((0, 0), (.02, .02))\n"
              "{name}.extrude(s, .01)\n")


def _failure(r, name, code, shared=False):
    r((based(name, DIAG_BLOCK.format(name=name)) if shared else DIAG_BLOCK.format(name=name)) +
      "try:\n" + "".join("    " + line + "\n" for line in code.splitlines()) +
      "    err = None\nexcept FeatureError as e:\n    err = dict(text=str(e), native=e.native, what=e.what)")
    return r("err")


@pytest.mark.parametrize("code,what,reason", [
    ("with {n}.sketch({n}.planes.front) as k:\n    k.line((0, 0), (.03, .02))\n{n}.extrude(k, .01)",
     "extrude", "open contour"),
    ("with {n}.sketch({n}.planes.front) as k:\n    k.polyline([(0, .01), (.03, .03), (.03, .01), (0, .03)])\n"
     "{n}.extrude(k, .01)", "extrude", "self-intersecting contour"),
    ("with {n}.sketch({n}.planes.top) as k:\n    k.circle((.05, .05), .003)\n{n}.cut(k)",
     "cut", "does not intersect the model"),
    ("with {n}.sketch({n}.planes.front) as k:\n    k.corner_rect((.03, 0), (.04, .01))\n{n}.revolve(k)",
     "revolve", "axis is not valid"),
    ("{n}.shell(list({n}.faces), .001)", "shell", "cannot remove all the faces"),
])
@pytest.mark.shared_doc
def test_feature_errors_carry_native_reasons(r, code, what, reason):
    err = _failure(r, "diag", code.format(n="diag"), shared=True)
    assert err["what"] == what and any(reason in t for t in err["native"])
    assert err["text"].startswith(f"{what} failed: ") and reason in err["text"]
    assert "?" not in err["text"].split(":", 1)[1].split(".")[0]          # no guessed hint before the reason


def test_boss_that_only_touches_the_part_is_not_left_unmerged(r):
    for name, profile in (("edge", "k.corner_rect((.02, .02), (.03, .03))"),     # shares one edge
                          ("tangent", "k.circle((.025, .01), .005)")):           # tangent along a line
        err = _failure(r, f"touch_{name}", f"n = touch_{name}.doc.GetFeatureCount()\n"
                       f"with touch_{name}.sketch(touch_{name}.planes.top) as k:\n    {profile}\n"
                       f"touch_{name}.extrude(k, .01)")
        assert "only touches Boss-Extrude1" in err["text"] and "zero-thickness" in err["text"], name
        assert r(f"len(touch_{name}.bodies()), touch_{name}.doc.GetFeatureCount() - n") == [1, 1]  # sketch kept
    r(DIAG_BLOCK.format(name="clear") +
      "with clear.sketch(clear.planes.top) as k:\n    k.corner_rect((.05, 0), (.06, .01))\nclear.extrude(k, .01)\n"
      "with clear.sketch(clear.planes.top) as k:\n    k.corner_rect((.015, 0), (.03, .01))\nclear.extrude(k, .01)\n"
      "with clear.sketch(clear.planes.top) as k:\n    k.corner_rect((-.01, .02), (0, .03))\n"
      "clear.extrude(k, .01, merge=False)")
    # a separate body clear of the part, an overlapping one (merged) and an intended touching one
    assert r("len(clear.bodies())") == 3 and r("clear.mass['volume']") == pytest.approx(7e-6)


def test_problems_lists_rebuild_errors(r):
    r(DIAG_BLOCK.format(name="prob") +
      "with prob.sketch(prob.planes.top) as k:\n    k.circle((.01, .01), .004)\n"
      "prob.cut(k, .005)\nfil = prob.fillet(prob.edges.radius(.004), .001)\nclean = prob.problems()\n"
      "prob.dims[f'D1@{fil.Name}'] = .01\ntoo_big = prob.problems()\n"
      "prob.dims[f'D1@{fil.Name}'] = .001\nprob.dims['D1@Boss-Extrude1'] = .002\ngone = prob.problems()")
    assert r("clean") == []
    (p,) = r("too_big")                                     # radius 10 on the r4 hole edge: an error
    assert p["feature"] == r("fil.Name") and p["type"] == "Fillet" and p["code"] == 19
    assert p["error"] == "FilletRadiusTooBig2" and p["warning"] is False
    assert p["messages"][0].startswith("The radius of the fillet is too large to fit the surrounding geometry.")
    (p,) = r("gone")                                        # 2 mm block: the blind cut goes through
    assert (p["code"], p["error"], p["warning"]) == (13, "FilletNoEdge", True)
    assert p["messages"] == ["Edge for fillet/chamfer does not exist."]


MECH = """
def mech_part(name, rings, plane='front', depth=.02, rect=None):
    p = Model(sw.NewDocument(sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart), 0, 0, 0))
    with p.sketch(getattr(p.planes, plane)) as s:
        if rect:
            s.rect((0, 0), *rect)
        for radius in rings:
            s.circle((0, 0), radius)
    p.extrude(s, depth)
    path = p.save(os.path.join(out, name + '.SLDPRT'))
    sw.CloseDoc(p.doc.GetTitle())
    return path
def mech_asm():
    a = Model(sw.NewDocument(sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly), 0, 0, 0))
    opened.append(a)
    return a
def cyl(asm, comp, radius):
    return [f for f in asm.faces.radius(radius) if f.GetComponent() == comp][0]
def moved(res, comp, i):
    return res['path'][-1]['transforms'][comp.Name2][i] - res['path'][0]['transforms'][comp.Name2][i]
def turned(res, comp):
    t0, t1 = res['path'][0]['transforms'][comp.Name2], res['path'][-1]['transforms'][comp.Name2]
    return math.degrees(math.acos(max(-1, min(1, sum(t0[i] * t1[i] for i in (0, 1, 2))))))
"""


def test_add_component_leaves_the_assembly_active(r):
    """Closing the part opened for insertion activated another open document, and the faces of an
    inactive assembly come without their component (IFace2.GetComponent is None): nothing to mate."""
    r(MECH + "pp=mech_part('actpart',[.01])\n" + NEW_PART.format(name="other") + "opened.append(other)\n"
      "act=mech_asm()\nc1=act.add_component(pp)\n"
      "active=sw.ActiveDoc.GetTitle()==act.doc.GetTitle()\nowners=[f.GetComponent() is not None for f in act.faces]")
    assert r("active") is True
    assert r("len(owners)") == 3 and all(r("owners"))


@pytest.mark.parametrize("kind", ["distance", "angle"])
def test_drive_stops_at_mate_limits(r, kind):
    """A limit mate holds when the mechanism is driven through another mate (it did not stop a direct
    transform or a drag, batch 11): the step past the limit fails and drive stops at the limit."""
    lim = ("la.mate(P(a).front,P(b).front,'distance',distance=.03,limits=(.02,.04))" if kind == "distance" else
           "la.mate(P(a).right,P(b).right,'angle',angle=math.pi/3,limits=(math.pi/6,math.pi/2))")
    pair = "(P(a).front,P(b).front)" if kind == "distance" else "(P(a).right,P(b).right)"
    up, down, step = (.02, -.03, .002) if kind == "distance" else (math.radians(60), math.radians(-70), math.radians(5))
    r(MECH + f"pp=mech_part('lim{kind}',[.01])\nla=mech_asm()\na=la.add_component(pp)\nb=la.add_component(pp,at=(0,0,.05))\n"
      "P=la.component_planes\nla.mate(cyl(la,a,.01),cyl(la,b,.01),'concentric')\n"
      f"lm={lim}\nn_mates=len(la.mates())\n"
      f"res_up=la.drive({pair},by={up},step={step},track=[b])\n"
      f"res_down=la.drive({pair},by={down},step={step},track=[b.Name2])\n"
      "n_after=len(la.mates())\n"
      "try:\n    la.drive(lm,by=.001)\nexcept ValueError as e:\n    limit_driver=str(e)\n")
    lo, hi = (.02, .04) if kind == "distance" else (math.pi / 6, math.pi / 2)
    res = r("res_up")
    assert res["kind"] == kind and res["start"] == pytest.approx((lo + hi) / 2, abs=1e-8)   # IMeasure: 8 decimals
    assert res["complete"] is False and res["value"] == pytest.approx(hi, abs=1e-8)
    assert res["stopped"]["at"] == pytest.approx(hi + abs(step), abs=1e-8) and res["stopped"]["recovered"] is True
    assert "MateIlldefined" in [e["error"] for e in res["stopped"]["errors"]]
    if kind == "distance":
        assert r("moved(res_up,b,11)") == pytest.approx(.01, abs=1e-9)
    else:
        assert r("turned(res_up,b)") == pytest.approx(30, abs=1e-6)
    down = r("res_down")
    assert down["complete"] is False and down["value"] == pytest.approx(lo, abs=1e-8)
    assert r("n_after") == r("n_mates")                     # the temporary driving mates are gone
    assert "limit mates bound motion" in r("limit_driver")


@pytest.mark.parametrize("locked", [False, True])
def test_lock_rotation_holds_under_drive(r, locked):
    """lock_rotation=True: the concentric mate's rotation cannot be driven (the driving angle mate
    over-defines the assembly); without the lock the same drive turns the part."""
    r(MECH + f"pp=mech_part('lock{locked}',[.01])\nka=mech_asm()\na=ka.add_component(pp)\nb=ka.add_component(pp,at=(0,0,.05))\n"
      f"P=ka.component_planes\nka.mate(cyl(ka,a,.01),cyl(ka,b,.01),'concentric',lock_rotation={locked})\nn_mates=len(ka.mates())\n"
      "try:\n    res=ka.drive((P(a).right,P(b).top),by=-math.radians(30),track=[b])\n    failure=None\n"
      "except FeatureError as e:\n    res,failure=None,str(e)\n"
      "n_after=len(ka.mates())")
    if locked:
        assert "OverDefinedAssembly" in r("failure")
    else:
        assert r("res['complete']") is True and r("res['kind']") == "angle"
        assert r("turned(res,b)") == pytest.approx(30, abs=1e-6)
    assert r("n_after") == r("n_mates")


@pytest.mark.parametrize("flip", [False, True])
def test_screw_mate_pitch_and_direction(r, flip):
    """CreateMate keeps SOLIDWORKS' 1 mm default for the screw's pitch; mate() sets the dimension.
    A 60 degree turn moves the nut a sixth of the pitch, the other way with flip."""
    r(MECH + f"sp=mech_part('scshaft{flip}',[.01],'top',.03)\nnp=mech_part('scnut{flip}',[.02,.01],'top',.01)\n"
      "sa=mech_asm()\ns=sa.add_component(sp)\nn=sa.add_component(np,at=(0,.05,0))\nP=sa.component_planes\n"
      f"sm=sa.mate(cyl(sa,n,.01),cyl(sa,s,.01),'screw',pitch=.004,flip={flip})\n"
      "res=sa.drive((P(n).right,P(s).front),by=-math.radians(60),step=math.radians(10),track=[n])")
    assert r("sm.GetTypeName2()") == "MateScrew"
    assert r("[sm.GetDefinition().RevolutionVal, sm.GetDefinition().Reverse]") == [pytest.approx(.004), flip]
    assert r("res['complete']") is True
    assert r("turned(res,n)") == pytest.approx(60, abs=1e-6)
    assert abs(r("moved(res,n,10)")) == pytest.approx(.004 / 6, abs=1e-9)


def test_screw_mate_flip_reverses_travel(r):
    r(MECH + "sp=mech_part('scshaftx',[.01],'top',.03)\nnp=mech_part('scnutx',[.02,.01],'top',.01)\n"
      "out_travel={}\n"
      "for flip in (False, True):\n"
      "    sa=mech_asm()\n    s=sa.add_component(sp)\n    n=sa.add_component(np,at=(0,.05,0))\n    P=sa.component_planes\n"
      "    sa.mate(cyl(sa,n,.01),cyl(sa,s,.01),'screw',pitch=.004,flip=flip)\n"
      "    res=sa.drive((P(n).right,P(s).front),by=-math.radians(60),track=[n])\n"
      "    out_travel[flip]=moved(res,n,10)\n    sw.CloseDoc(sa.doc.GetTitle())\n    opened.remove(sa)")
    plain, flipped = r("[out_travel[False], out_travel[True]]")
    assert plain == pytest.approx(-flipped, abs=1e-9) and abs(plain) == pytest.approx(.004 / 6, abs=1e-9)


def test_rack_pinion_mate_travel(r):
    """Rack travel per pinion revolution = pi x pitch diameter, driven through an existing angle mate;
    flip moves the rack the other way (a rack-pinion created with Reverse=x reads back not x)."""
    r(MECH + "bp=mech_part('rpshaft',[.01],'top',.03)\npp=mech_part('rpring',[.02,.01],'top',.01)\n"
      "kp=mech_part('rprack',[],'front',.01,rect=(.1,.01))\nrows={}\n"
      "for flip in (False, True):\n"
      "    ra=mech_asm()\n    base=ra.add_component(bp)\n    pin=ra.add_component(pp,at=(0,.01,0))\n    rk=ra.add_component(kp,at=(0,.01,.05))\n"
      "    P=ra.component_planes\n    ra.mate(cyl(ra,pin,.01),cyl(ra,base,.01),'concentric')\n"
      "    ra.mate(P(pin).top,P(base).top,'distance',distance=.01)\n"
      "    ra.mate(P(rk).front,P(base).front,'distance',distance=.03)\n    ra.mate(P(rk).top,P(base).top,'distance',distance=.01)\n"
      "    edge=[e for e in ra.edges if e.GetComponent()==rk and e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[3])-1)<1e-9][0]\n"
      "    rp=ra.mate(edge,cyl(ra,pin,.02),'rack_pinion',pitch=math.pi*.04,flip=flip)\n"
      "    drv=ra.mate(P(pin).right,P(base).front,'angle',angle=math.pi/2)\n"
      "    res=ra.drive(drv,math.pi/4,track=[rk,pin])\n"
      "    rows[flip]=dict(type=rp.GetTypeName2(),diameter=rp.GetDefinition().DiameterVal,reverse=rp.GetDefinition().Reverse,\n"
      "                    complete=res['complete'],value=res['value'],turned=turned(res,pin),travel=moved(res,rk,9),steps=len(res['path']))\n"
      "    sw.CloseDoc(ra.doc.GetTitle())\n    opened.remove(ra)\n"
      "rows=[rows[False],rows[True]]")
    plain, flipped = r("rows")
    for row, flip in ((plain, False), (flipped, True)):
        assert row["type"] == "MateRackPinionDim" and row["reverse"] is flip
        assert row["diameter"] == pytest.approx(.04)                          # D1 is the pitch diameter
        assert row["complete"] is True and row["value"] == pytest.approx(math.pi / 4)
        assert row["turned"] == pytest.approx(45, abs=1e-6)
        assert abs(row["travel"]) == pytest.approx(math.pi * .04 / 8, abs=1e-9)
        assert row["steps"] == 10                                             # start + 9 steps of 5 degrees
    assert plain["travel"] == pytest.approx(-flipped["travel"], abs=1e-9)



ADV = MECH + """
def adv_part(name, build):
    path = os.path.join(out, 'adv_' + name + '.SLDPRT')
    if not os.path.exists(path):
        p = Model.new_part(units='mm')
        build(p)
        p.save(path)
        p.close()
    return path
def _blk(p):
    with p.sketch(p.planes.front) as s: s.rect((0,0), 20*mm, 10*mm)
    p.extrude(s, 10*mm)
def _grv(p):
    with p.sketch(p.planes.front) as s: s.rect((0,0), 60*mm, 40*mm)
    p.extrude(s, 10*mm)
    with p.sketch(p.planes.front) as s: s.corner_rect((-15*mm,-5*mm),(15*mm,25*mm))
    p.cut(s)
def _pin(p):
    with p.sketch(p.planes.front) as s: s.circle((0,0), 5*mm)
    p.extrude(s, 20*mm)
def _slotp(p):
    with p.sketch(p.planes.front) as s: s.rect((0,0), 80*mm, 30*mm)
    p.extrude(s, 5*mm)
    with p.sketch(p.planes.front) as s: s.slot((-20*mm,0),(20*mm,0), 10*mm)
    p.cut(s)
def _ring(p):
    with p.sketch(p.planes.front) as s: s.circle((0,0), 20*mm); s.circle((0,0), 5*mm)
    p.extrude(s, 5*mm)
def _holep(p):
    with p.sketch(p.planes.front) as s: s.corner_rect((-60*mm,-10*mm),(60*mm,10*mm))
    p.extrude(s, 5*mm)
    with p.sketch(p.planes.front) as s: s.circle((0,0), 5*mm)
    h = p.cut(s)
    xe = [e for e in p.edges if e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[3])-1)<1e-9][0]
    p.linear_pattern([h], xe, 3, 25*mm)
PARTS = {n: adv_part(n, f) for n, f in dict(blk=_blk, grv=_grv, pin=_pin, slotp=_slotp, ring=_ring, holep=_holep).items()}
def own(a, comp, pred):
    return [f for f in a.faces if f.GetComponent() == comp and pred(f)]
def bbox(c):
    return [round(x / mm, 6) for x in c.GetBox(False, False)]
"""


@pytest.mark.parametrize("position,flip,x_range", [
    ("center", False, [-10, 10]), ("free", False, [-7, 13]), (("distance", .002), False, [-13, 7]),
    (("distance", .002), True, [-7, 13]), (("percent", .25), False, [-12.5, 7.5])])
def test_width_mate(r, position, flip, x_range):
    """A 20 mm block between the 30 mm groove of a U part (inner faces x = +-15), inserted 3 mm off
    centre: centred; free keeps it where it is inside the groove; 2 mm from one end (flip: the other);
    25 % of the 10 mm travel from the -x end."""
    r(ADV + "a=mech_asm()\ng=a.add_component(PARTS['grv'])\nb=a.add_component(PARTS['blk'],(0.003,0.03,0.02))\n"
      "side=lambda f: f.GetSurface().IsPlane() and abs(abs(f.Normal[0])-1)<1e-9\n"
      "tab=own(a,b,side)\nwid=own(a,g,lambda f: side(f) and f.GetArea()<4e-4)\n"
      f"m=a.mate(tab,wid,'width',position={position!r},flip={flip})\n"
      "got=[m.GetTypeName2(),bbox(b)[0],bbox(b)[3],len(tab),len(wid)]")
    assert r("got") == ["MateWidth", pytest.approx(x_range[0], abs=1e-6), pytest.approx(x_range[1], abs=1e-6), 2, 2]


@pytest.mark.parametrize("position,flip,x", [
    ("center", False, 0), ("free", False, 10), (("distance", .005), False, 15), (("distance", .005), True, -15),
    (("percent", .25), False, 10)])
def test_slot_mate(r, position, flip, x):
    """A R5 pin in a 40 mm straight slot (arc centres x = +-20) of a plate, inserted at x = 10: slot
    centre; free leaves it at 10; 5 mm from the +x end (flip: the -x end); 25 % from the +x end."""
    r(ADV + "a=mech_asm()\nsp=a.add_component(PARTS['slotp'])\np=a.add_component(PARTS['pin'],(0.01,0.02,0.01))\n"
      "cyl_=lambda c: own(a,c,lambda f: f.GetSurface().IsCylinder())[0]\n"
      f"m=a.mate(cyl_(sp),cyl_(p),'slot',position={position!r},flip={flip})\n"
      "b=bbox(p)\ngot=[m.GetTypeName2(),(b[0]+b[3])/2,(b[1]+b[4])/2]")
    assert r("got") == ["MateSlot", pytest.approx(x, abs=1e-6), pytest.approx(0, abs=1e-6)]


def test_symmetric_hinge_lock_mates(r):
    """symmetric: the -x face of one block and the +x face of another mirror about the right plane
    (x = +-20); hinge: a ring's bore on a pin's axis with their -z faces coincident; lock: a locked
    block does not move, and a distance mate asking it to move over-defines the assembly."""
    r(ADV + "a=mech_asm()\nb1=a.add_component(PARTS['blk'],(0.03,0,0))\nb2=a.add_component(PARTS['blk'],(-0.05,0.01,0))\n"
      "m=a.mate(own(a,b1,lambda f: abs(f.Normal[0]+1)<1e-9)[0],own(a,b2,lambda f: abs(f.Normal[0]-1)<1e-9)[0],"
      "'symmetric',plane=a.planes.right)\nsym=[m.GetTypeName2(),bbox(b1)[0],bbox(b2)[3]]\n"
      "h=mech_asm()\np=h.add_component(PARTS['pin'])\nrg=h.add_component(PARTS['ring'],(0.03,0.01,0.03))\n"
      "bore=own(h,rg,lambda f: f.GetSurface().IsCylinder() and abs(f.GetSurface().CylinderParams[6]-.005)<1e-9)[0]\n"
      "m=h.mate((own(h,p,lambda f: f.GetSurface().IsCylinder())[0],own(h,p,lambda f: abs(f.Normal[2]+1)<1e-9)[0]),"
      "(bore,own(h,rg,lambda f: abs(f.Normal[2]+1)<1e-9)[0]),'hinge')\n"
      "hinge=[m.GetTypeName2(),bbox(p),bbox(rg)]\n"
      "k=mech_asm()\nk1=k.add_component(PARTS['blk'])\nk2=k.add_component(PARTS['blk'],(0.004,0.003,0.05))\n"
      "m=k.mate(k1,k2,'lock')\nbefore=bbox(k2)\n"
      "try:\n    k.mate(k.component_planes(k2).front,k.planes.front,'distance',distance=0.2)\n    err=None\n"
      "except FeatureError as e:\n    err=str(e)\nlock=[m.GetTypeName2(),bbox(k2)==before,err]")
    assert r("sym") == ["MateSymmetric", pytest.approx(20, abs=1e-6), pytest.approx(-20, abs=1e-6)]
    kind, pin, ring = r("hinge")
    assert kind == "MateHinge" and ring[2] == pytest.approx(pin[2], abs=1e-6)
    assert (ring[0] + ring[3]) / 2 == pytest.approx((pin[0] + pin[3]) / 2, abs=1e-6)
    assert (ring[1] + ring[4]) / 2 == pytest.approx((pin[1] + pin[4]) / 2, abs=1e-6)
    kind, same, err = r("lock")
    assert kind == "MateLock" and same is True and "OverDefinedAssembly" in err


@pytest.mark.parametrize("distance,flip,z", [(0, False, [5, 15]), (.003, False, [8, 18]), (.003, True, [2, 12])])
def test_profile_center_mate(r, distance, flip, z):
    """The bottom face of a 20 x 10 block centred on the top face (z 5) of another: touching, 3 mm
    apart, or with flip 3 mm overlapping (native FlipDimension is the other way round)."""
    r(ADV + "a=mech_asm()\nb1=a.add_component(PARTS['blk'])\nb2=a.add_component(PARTS['blk'],(0.004,0.003,0.05))\n"
      f"m=a.mate(own(a,b1,lambda f: abs(f.Normal[2]-1)<1e-9)[0],own(a,b2,lambda f: abs(f.Normal[2]+1)<1e-9)[0],"
      f"'profile_center',distance={distance},flip={flip})\ngot=[m.GetTypeName2(),bbox(b1),bbox(b2)]")
    kind, below, above = r("got")
    assert kind == "MateProfileCenter" and below[5] == pytest.approx(5, abs=1e-6)
    assert above == pytest.approx([below[0], below[1], z[0], below[3], below[4], z[1]], abs=1e-6)


@pytest.mark.parametrize("ratio,moves", [((1, 2), 2), ((2, 1), .5)])
def test_linear_coupler_mate(r, ratio, moves):
    """Two blocks sliding along x (top plane at a distance, front planes coincident) coupled through
    their x edges: driving the first 10 mm moves the second ratio[1] / ratio[0] as far."""
    r(ADV + "a=mech_asm()\ng=a.add_component(PARTS['grv'])\ns1=a.add_component(PARTS['blk'],(0,0.05,0))\n"
      "s2=a.add_component(PARTS['blk'],(0,0.08,0))\nC=a.component_planes\n"
      "for s_,d in ((s1,.05),(s2,.08)):\n    a.mate(C(s_).top,a.planes.top,'distance',distance=d)\n"
      "    a.mate(C(s_).front,a.planes.front,'coincident')\n"
      "edge=lambda c: [x for x in a.edges if x.GetComponent()==c and x.GetCurve().IsLine() and abs(abs(x.GetCurve().LineParams[3])-1)<1e-9][0]\n"
      f"m=a.mate(edge(s1),edge(s2),'linear_coupler',ratio={ratio})\n"
      "res=a.drive((C(s1).right,a.planes.right),by=0.01,track=[s1,s2])\n"
      "got=[m.GetTypeName2(),res['complete'],moved(res,s1,9),moved(res,s2,9)]")
    kind, complete, m1, m2 = r("got")
    assert kind == "MateLinearCoupler" and complete is True
    assert abs(m1) == pytest.approx(.01, abs=1e-9) and m2 == pytest.approx(moves * m1, abs=1e-9)


def test_cam_mate_motion(r):
    """R3: a split eccentric cylinder retains geometry and drives a guided follower."""
    r(MECH + """
p = Model.new_part(units='mm')
with p.sketch(p.planes.front) as s: s.circle((.005,0),.02)
p.extrude(s,.01)
before=p.mass['volume']
whole=p.faces.cylindrical()[0]
uv=list(whole.GetUVBounds())
# Reject the dangerous input without entering native mate creation, even before an assembly exists.
from swpy.assembly import mate as make_mate
try:
    make_mate(p,whole,whole,'cam')
except ValueError as e:
    rejected=str(e)
else:
    raise AssertionError('full cylinder accepted')
with p.sketch(p.planes.top) as k: k.line((.005,-.05),(.005,.05))
p.split_line(k,p.faces.cylindrical(),both=True)
split_count=len(p.faces.cylindrical())
after=p.mass['volume']
with p.sketch(p.planes.front) as b: b.circle((0,0),.005)
p.cut(b)
cp=p.save(os.path.join(out,'cam_split.SLDPRT'))
del whole,s,k,b
p.close()
shaft_path=mech_part('cam_shaft',[.005],depth=.01)
follower_path=mech_part('cam_follower',[],depth=.01,rect=(.02,.01))
a=mech_asm()
shaft=a.add_component(shaft_path)
c=a.add_component(cp)
f=a.add_component(follower_path,at=(.035,0,0))
C=a.component_planes
a.mate(cyl(a,c,.005),cyl(a,shaft,.005),'concentric')
a.mate(C(c).front,a.planes.front,'coincident')
a.mate(C(f).front,a.planes.front,'coincident')
a.mate(C(f).top,a.planes.top,'coincident')
cam=cyl(a,c,.02)
follower=min([face for face in a.faces if face.GetComponent()==f and face.GetSurface().IsPlane() and abs(face.Normal[0])>.99],key=lambda face:face.GetBox()[0])
m=a.mate(cam,follower,'cam')
rebuilt=a.doc.ForceRebuild3(False)
driver=a.mate(C(c).right,a.planes.top,'angle',angle=math.pi/2)
res=a.drive(driver,by=-math.pi/2,step=math.pi/12,track=[c,f])
got=dict(type=m.GetTypeName2(),before=before,after=after,split_count=split_count,rejected=rejected,uv=uv,rebuilt=rebuilt,complete=res['complete'],path=[row['transforms'][f.Name2][9:12] for row in res['path']],errors=[v.GetErrorCode2()[0] for v in a.mates()])
""")
    got=r("got")
    assert "Split Line" in got["rejected"]
    assert got["split_count"] == 2
    assert got["after"] == pytest.approx(got["before"], abs=1e-14)
    assert got["type"] == "MateCamTangent"
    assert got["rebuilt"] and got["complete"] and not any(got["errors"])
    assert len(got["path"]) == 7
    for i, xyz in enumerate(got["path"]):
        assert xyz == pytest.approx([.030+.005*math.cos(i*math.pi/12),0,0], abs=1e-9)



def test_universal_joint_mate(r):
    """Two pins turning in two locked rings, joined by a universal joint: turning the first 30
    degrees turns the second 30 degrees, no mate errors."""
    r(ADV + "a=mech_asm()\nr1=a.add_component(PARTS['ring'])\nr2=a.add_component(PARTS['ring'],(0,0,0.06))\n"
      "p1=a.add_component(PARTS['pin'],(0,0,0.02))\np2=a.add_component(PARTS['pin'],(0,0,0.03))\nC=a.component_planes\n"
      "a.mate(r1,r2,'lock')\n"
      "bore=lambda c: own(a,c,lambda f: f.GetSurface().IsCylinder() and abs(f.GetSurface().CylinderParams[6]-.005)<1e-9)[0]\n"
      "shaft=lambda c: own(a,c,lambda f: f.GetSurface().IsCylinder())[0]\n"
      "for p_,r_ in ((p1,r1),(p2,r2)):\n    a.mate(shaft(p_),bore(r_),'concentric')\n"
      "a.mate(C(p1).front,C(r1).front,'coincident')\n"
      "m=a.mate(shaft(p1),shaft(p2),'universal_joint')\n"
      "res=a.drive((C(p1).right,C(r1).top),by=-math.radians(30),track=[p1,p2])\n"
      "got=[m.GetTypeName2(),res['complete'],turned(res,p1),turned(res,p2),[x.Name for x in a.mates() if x.GetErrorCode2()[0]]]")
    kind, complete, t1, t2, errors = r("got")
    assert kind == "MateUniversalJoint" and complete is True and errors == []
    assert t1 == pytest.approx(30, abs=1e-6) and t2 == pytest.approx(30, abs=1e-6)


@pytest.mark.parametrize("second", [False, True])
def test_component_linear_pattern(r, second):
    """A 20 x 10 x 10 block above a U part, patterned 3 x 25 mm along the U's x edge; with a second
    direction (its z edge) 2 x 3 x 30 mm. The copies are the same part, offset by the spacings."""
    call = ("'lin',3,.025" if not second else "'lin',2,.025,direction2=line(2),count2=2,spacing2=.03")
    r(ADV + "a=mech_asm()\ng=a.add_component(PARTS['grv'])\nb=a.add_component(PARTS['blk'],(0,0.03,0.02))\n"
      "line=lambda i: [e for e in a.edges if e.GetComponent()==g and e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[3+i])-1)<1e-9][0]\n"
      f"f=a.component_linear_pattern(b,line(0),{call.split(',',1)[1]})\n"
      "boxes=sorted(bbox(c)[0:3:2] for c in a.components() if c.Name2.startswith('adv_blk'))\n"
      "got=[f.GetTypeName2(),boxes,len(a.bom())]")
    kind, boxes, rows = r("got")
    expected = [[-10, 15], [15, 15], [40, 15]] if not second else [[-10, 15], [-10, 45], [15, 15], [15, 45]]
    assert kind == "LocalLPattern" and rows == 2
    assert sum(boxes, []) == pytest.approx(sum(expected, []), abs=1e-6)


@pytest.mark.parametrize("angle,equal,expected", [
    (None, True, [-90, 0, 90, 180]), (math.pi, True, [-180, -120, -60, 0]),
    (math.radians(30), False, [-90, -60, -30, 0])])
def test_component_circular_pattern(r, angle, equal, expected):
    """A block at x = 30 patterned 4 times about a ring's bore (it turns clockwise seen from +z):
    over the full circle (90 degrees apart); over 180 degrees (60 apart; the native EqualSpacing
    ignores a partial total); 30 degrees apart. Angles of the block centres about z."""
    r(ADV + "a=mech_asm()\nrg=a.add_component(PARTS['ring'])\nb=a.add_component(PARTS['blk'],(0.03,0,0.02))\n"
      "bore=own(a,rg,lambda f: f.GetSurface().IsCylinder() and abs(f.GetSurface().CylinderParams[6]-.005)<1e-9)[0]\n"
      f"f=a.component_circular_pattern(b,bore,4,{angle},equal_spacing={equal})\n"
      "def ang(c):\n    bb=c.GetBox(False,False)\n    return math.degrees(math.atan2((bb[1]+bb[4])/2,(bb[0]+bb[3])/2))\n"
      "got=[f.GetTypeName2(),sorted(ang(c) for c in a.components() if c.Name2.startswith('adv_blk'))]")
    kind, angles = r("got")
    assert kind == "LocalCirPattern"
    unit = lambda xs: sorted((round(math.cos(math.radians(x)), 6), round(math.sin(math.radians(x)), 6)) for x in xs)
    assert unit(angles) == unit(expected)


def test_component_feature_sketch_mirror(r):
    """Pattern-driven: a pin concentric with the first of three patterned holes is copied into the
    other two (pin axes on the hole axes). Sketch-driven: a block's box centre goes onto two sketch
    points. Mirror: a block at x 20..40 is copied to x -40..-20 about the right plane."""
    r(ADV + "a=mech_asm()\nh=a.add_component(PARTS['holep'])\np=a.add_component(PARTS['pin'],(0,0,0.02))\n"
      "holes=own(a,h,lambda f: f.GetSurface().IsCylinder())\n"
      "a.mate(own(a,p,lambda f: f.GetSurface().IsCylinder())[0],holes[0],'concentric')\n"
      "f=a.component_feature_pattern(p,h.FeatureByName('LPattern1'))\n"
      "axes=lambda fs: sorted(round(x.GetSurface().CylinderParams[0]/mm,6) for x in fs)\n"
      "pins=[c for c in a.components() if c.Name2.startswith('adv_pin')]\n"
      "derived=[f.GetTypeName2(),axes(holes),sorted(round((c.GetBox(False,False)[0]+c.GetBox(False,False)[3])/2/mm,6) for c in pins)]\n"
      "k=mech_asm()\ng=k.add_component(PARTS['grv'])\nb=k.add_component(PARTS['blk'],(0,0.03,0.02))\n"
      "with k.sketch(k.planes.front) as s:\n    s.point((0.02,0.01))\n    s.point((0.05,0.01))\n"
      "f=k.component_sketch_pattern(b,s)\n"
      "centre=lambda c: [round((c.GetBox(False,False)[i]+c.GetBox(False,False)[i+3])/2/mm,6) for i in (0,1)]\n"
      "sketch=[f.GetTypeName2(),sorted(centre(c) for c in k.components() if c.Name2.startswith('adv_blk') and c.Name2!=b.Name2)]\n"
      "m=mech_asm()\ng=m.add_component(PARTS['grv'])\nb=m.add_component(PARTS['blk'],(0.03,0.01,0.02))\n"
      "f=m.mirror_components(b,m.planes.right)\n"
      "mirror=[f.GetTypeName2(),sorted(bbox(c) for c in m.components() if c.Name2.startswith('adv_blk'))]")
    kind, holes, pins = r("derived")
    assert kind == "DerivedLPattern" and len(holes) == 3 and pins == pytest.approx(holes, abs=1e-6)
    kind, centres = r("sketch")
    assert kind == "LocalSketchPattern" and sum(centres, []) == pytest.approx([20, 10, 50, 10], abs=1e-6)
    kind, boxes = r("mirror")
    assert kind == "MirrorCompFeat"
    assert sum(boxes, []) == pytest.approx([-40, 5, 15, -20, 15, 25, 20, 5, 15, 40, 15, 25], abs=1e-6)

def swconst_value(r, name):
    return r(f"swconst.{name}")


@pytest.mark.parametrize("axis,bounds",[
    (0,[.01,-.04,-.015,.03,0,.015]),
    (1,[0,-.015,-.03,.04,.015,-.01]),
    (2,[-.015,.01,0,.015,.03,.04]),
])
def test_move_copy_body_rotation_axes(r,axis,bounds):
    rot=tuple(math.pi/2 if k==axis else 0. for k in range(3))
    r(NEW_PART.format(name="rotbody")+"opened.append(rotbody)\n"
      "with rotbody.sketch(rotbody.planes.front) as s:\n    s.rect((.02,0),.02,.03)\n"
      "rotbody.extrude(s,.04)\n"
      f"f=rotbody.move_copy_body(rotbody.bodies(),rotation={rot!r})")
    assert r("rotbody.bodies()[0].GetBodyBox()") == pytest.approx(bounds,abs=1e-10)
    assert r("rotbody.mass['volume']") == pytest.approx(.000024)
    assert r("rotbody.doc.ForceRebuild3(False)") is True


def test_move_copy_body_rotation_composite(r):
    r(NEW_PART.format(name="rotcopy")+"opened.append(rotcopy)\n"
      "with rotcopy.sketch(rotcopy.planes.front) as s:\n    s.rect((.02,0),.02,.03)\n"
      "rotcopy.extrude(s,.04)\n"
      "f=rotcopy.move_copy_body(rotcopy.bodies(),rotation=(.1,.2,.3),origin=(.01,.02,.03),copies=1)\n"
      "pts=[tuple(v.GetPoint()) for q in rotcopy.bodies() for v in q.GetVertices()]")
    import itertools
    origin=(.01,.02,.03)
    def rotate(v):
        x,y,z=(a-b for a,b in zip(v,origin))
        c,s=math.cos(.3),math.sin(.3)
        x,y=x*c-y*s,x*s+y*c
        c,s=math.cos(.2),math.sin(.2)
        x,z=x*c+z*s,-x*s+z*c
        c,s=math.cos(.1),math.sin(.1)
        y,z=y*c-z*s,y*s+z*c
        return tuple(a+b for a,b in zip((x,y,z),origin))
    corners=list(itertools.product((.01,.03),(-.015,.015),(0,.04)))
    expected=corners+[rotate(v) for v in corners]
    actual=r("pts")
    assert len(actual)==16
    assert max(min(math.dist(v,w) for w in actual) for v in expected)<1e-9
    assert r("rotcopy.mass['volume']") == pytest.approx(.000048)
    r("try:\n    rotcopy.move_copy_body(rotcopy.bodies(),translation=(.1,0,0),rotation=(.1,0,0))\nexcept ValueError:\n    rejected=True\nelse:\n    rejected=False")
    assert r("rejected") is True


def test_keep_body_and_centroid_scale(r):
    r(NEW_PART.format(name="keepbody")+"opened.append(keepbody)\n"
      "with keepbody.sketch(keepbody.planes.front) as s:\n    s.rect((-.02,0),.02,.03)\n    s.rect((.02,0),.01,.02)\n"
      "keepbody.extrude(s,.02)\n"
      "keepbody.delete_bodies(min(keepbody.bodies(),key=lambda q:q.GetBodyBox()[0]),keep=True)")
    assert r("len(keepbody.bodies())") == 1
    assert r("keepbody.mass['volume']") == pytest.approx(.000012)
    r("keepbody.scale((2,3,4),about='centroid')")
    assert r("keepbody.bodies()[0].GetBodyBox()") == pytest.approx([-.04,-.045,-.03,0,.045,.05],abs=1e-10)
    assert r("keepbody.mass['volume']") == pytest.approx(.000288)


@pytest.mark.parametrize("kind",["distance","angle","parallel","perpendicular","positioning","limit_distance","limit_angle","locked_concentric"])
def test_assembly_mate_variants(r,kind):
    code=NEW_PART.format(name="matepart")+"opened.append(matepart)\n"
    code+="with matepart.sketch(matepart.planes.front) as s:\n"
    code+="    s.circle((0,0),.01)\n" if kind=="locked_concentric" else "    s.rect((.02,0),.02,.03)\n"
    code+="matepart.extrude(s,.04)\npath=matepart.save(os.path.join(out,'mate-"+kind+".SLDPRT'))\n"
    code+="tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\nma=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(ma)\na=ma.add_component(path)\nb=ma.add_component(path,at=(.1,0,.05))\n"
    if kind=="locked_concentric":
        code+="e1,e2=[next(f for f in ma.faces.cylindrical() if f.GetComponent()==cp) for cp in (a,b)]\nmt=ma.mate(e1,e2,kind='concentric',lock_rotation=True)\n"
    else:
        code+="e1=ma.component_planes(a).front\ne2=ma.component_planes(b).front\n"
        args={"positioning":"kind='distance',distance=.03,positioning_only=True",
              "limit_distance":"kind='distance',distance=.03,limits=(.02,.04)",
              "limit_angle":"kind='angle',angle=math.pi/3,limits=(math.pi/6,math.pi/2)"}.get(kind,f"kind={kind!r},distance=.03,angle=math.pi/3")
        code+=f"mt=ma.mate(e1,e2,{args})\n"
    r(code+"aa=a.Transform2.ArrayData\nbb=b.Transform2.ArrayData")
    if kind in ("distance","positioning","limit_distance"):
        assert abs(r("bb[11]-aa[11]")) == pytest.approx(.03)
    if kind in ("angle","parallel","perpendicular","limit_angle"):
        dot=r("sum(aa[i]*bb[i] for i in (6,7,8))")
        assert abs(dot) == pytest.approx(.5 if "angle" in kind else 1 if kind=="parallel" else 0,abs=1e-8)
    if kind=="positioning":
        assert r("mt is None and not ma.mates()") is True
    elif kind=="limit_distance":
        assert r("mt.GetTypeName2()")=="MateLimitDistanceDim"
        assert r("[mt.GetDefinition().MinimumDistance,mt.GetDefinition().MaximumDistance]")==pytest.approx([.02,.04])
    elif kind=="limit_angle":
        assert r("mt.GetTypeName2()")=="MateLimitPlanarAngleDim"
        assert r("[mt.GetDefinition().MinimumAngle,mt.GetDefinition().MaximumAngle]")==pytest.approx([math.pi/6,math.pi/2])
    elif kind=="locked_concentric":
        assert r("mt.GetDefinition().LockRotation") is True
        assert r("bb[9:11]")==pytest.approx(r("aa[9:11]"),abs=1e-9)
        # LockRotation does not stop SetTransformAndSolve2 or Drag (SW 2026 SP4.1), but the mate
        # solver holds it: test_lock_rotation_holds_under_drive.
        assert r("sum(aa[i]*bb[i] for i in (6,7,8))")==pytest.approx(1.,abs=1e-8)
    else:
        assert r("len(ma.mates())") == 1
    assert r("ma.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("kind",["plane","cylinder","sphere"])
def test_surface_differential_geometry(r,kind):
    expr={"plane":"geo.plane(sw,(0,0,0))",
          "cylinder":"geo.cylindrical_surface(sw,(0,0,0),.02)",
          "sphere":"geo.spherical_surface(sw,(0,0,0),.02)"}[kind]
    r("from swpy import geometry as geo\n"
      f"sf={expr}\nu=.3;v=.5\n"
      "d=geo.surface_derivatives(sf,u,v)\n"
      "ks=geo.surface_curvatures(sf,u,v)\n"
      "normal=geo.surface_normal(sf,u,v)")
    assert r("ks")==pytest.approx({"plane":[0,0],"cylinder":[-50,0],"sphere":[-50,-50]}[kind],abs=1e-6)
    if kind=="sphere":
        assert r("d[1,1]")==pytest.approx([.02*math.sin(.3)*math.sin(.5),-.02*math.cos(.3)*math.sin(.5),0],abs=1e-10)
        assert r("normal")==pytest.approx([math.cos(.3)*math.cos(.5),math.sin(.3)*math.cos(.5),math.sin(.5)])
        r("try:\n    geo.surface_curvatures(sf,0,math.pi/2)\nexcept FeatureError:\n    singular=True\nelse:\n    singular=False")
        assert r("singular") is True
        assert r("geo.surface_normal(sf,0,math.pi/2)")==pytest.approx([0,0,1],abs=1e-10)
    elif kind=="cylinder":
        assert r("d[2,0]")==pytest.approx([-.02*math.cos(.3),-.02*math.sin(.3),0])
        assert r("d[0,1]")==pytest.approx([0,0,1])
    else:
        assert r("d[2,0]")==pytest.approx([0,0,0])


def test_curve_higher_derivatives_and_cusp(r):
    r("from swpy import geometry as geo\n"
      "cv=geo.bspline_curve(sw,[(0,0,0),(.01,.01,0),(.02,0,0)],2)\n"
      "dd=geo.curve_derivatives(cv,.3,3)\nk=geo.curve_curvature(cv,.3)\n"
      "cv0=geo.bspline_curve(sw,[(0,0,0),(0,0,0),(.02,0,0)],2)\n"
      "rejected=[]\nfor fn in (geo.curve_tangent,geo.curve_curvature):\n"
      "    try:\n        fn(cv0,0.)\n    except FeatureError:\n        rejected.append(True)")
    for actual,expected in zip(r("dd"),[[.006,.0042,0],[.02,.008,0],[0,-.04,0],[0,0,0]]):
        assert actual==pytest.approx(expected,abs=1e-10)
    assert r("k")==pytest.approx(.0008/(.02**2+.008**2)**1.5)
    assert r("rejected")==[True,True]


@pytest.mark.parametrize("y,expected",[(0.,[-.02,.02]),(.02,[0.]),(.021,[])])
def test_curve_cylinder_intersection_variants(r,y,expected):
    r("from swpy import geometry as geo\n"
      "sf=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
      f"y={y!r}\ncv=geo.line(sw,(-.04,y,.01),(1,0,0)).CreateTrimmedCurve2(-.04,y,.01,.04,y,.01)\n"
      "hits=geo.curve_surface_intersections(sf,cv)\n"
      "err=max([math.dist(pt,geo.curve_point(cv,t)) for pt,t,uv in hits] or [0.])\n"
      "serr=max([math.dist(pt,geo.surface_point(sf,*uv)) for pt,t,uv in hits] or [0.])")
    assert sorted(r("[p[0] for p,t,uv in hits]"))==pytest.approx(expected,abs=1e-9)
    assert r("max(err,serr)")<1e-9


def test_periodic_curve_surface_intersections(r):
    r("from swpy import geometry as geo\n"
      "sf=geo.plane(sw,(0,0,0))\n"
      "cv=geo.bspline_curve(sw,[(.01,0,-.01),(0,.01,.01),(-.01,0,-.01),(0,-.01,.01)],2,periodic=True)\n"
      "hits=geo.curve_surface_intersections(sf,cv)")
    assert r("[t for pt,t,uv in hits]")==pytest.approx([0,.25,.5,.75])
    assert r("max(abs(pt[2]) for pt,t,uv in hits)")==pytest.approx(0.,abs=1e-10)
    assert r("max(math.dist(pt,geo.curve_point(cv,t)) for pt,t,uv in hits)")<1e-9


def test_finite_ray_intersections(r):
    r(NEW_PART.format(name="raypart")+"opened.append(raypart)\n"
      "from swpy import geometry as geo\n"
      "bb=geo.box(sw,(0,0,0),(.02,.03,.04))\n"
      "hits=geo.ray_intersections(raypart,bb,[(-.05,0,.02),(0,0,.02),(.05,0,.02)],[(2,0,0)]*3,topology=True)\n"
      "result=[(h['body_index'],h['ray_index'],h['flags'],h['point'],h['normal'],h['distance']) for h in hits]\n"
      "areas=[h['entity'].GetArea() for h in hits]")
    assert r("[v[:3] for v in result]")==[[0,0,17],[0,0,33],[0,1,33]]
    assert r("[v[5] for v in result]")==pytest.approx([.04,.06,.01])
    assert r("[v[3][0] for v in result]")==pytest.approx([-.01,.01,.01])
    assert r("[v[4][0] for v in result]")==pytest.approx([-1,1,1])
    assert r("areas")==pytest.approx([.0012]*3)


def test_solid_classification_and_oriented_normals(r):
    r(NEW_PART.format(name="classpart")+"opened.append(classpart)\n"
      "from swpy import geometry as geo\n"
      "with classpart.sketch(classpart.planes.front) as s:\n    s.circle((0,0),.02)\n    s.circle((0,0),.01)\n"
      "classpart.extrude(s,.04)\nbb=classpart.bodies()[0]\n"
      "pts=[(0,0,.02),(.015,0,.02),(.03,0,.02),(.01,0,.02),(.02,0,.02),(.015,0,.04),(.0200001,0,.02)]\n"
      "classes=[geo.classify_point(classpart,bb,p) for p in pts]\n"
      "fs=sorted(classpart.faces.cylindrical(),key=lambda f:f.GetSurface().CylinderParams[-1])\n"
      "normals=[geo.face_normal(f,(rad,0,.02)) for f,rad in zip(fs,(.01,.02))]")
    assert r("classes")==["outside","inside","outside","boundary","boundary","boundary","outside"]
    assert r("normals[0]")==pytest.approx([-1,0,0],abs=1e-10)
    assert r("normals[1]")==pytest.approx([1,0,0],abs=1e-10)


def test_box_classification_boundary(r):
    r(NEW_PART.format(name="boxclass")+"opened.append(boxclass)\n"
      "from swpy import geometry as geo\n"
      "bb=geo.box(sw,(0,0,0),(.02,.03,.04))\n"
      "classes=[geo.classify_point(boxclass,bb,p) for p in [(0,0,.02),(.03,0,.02),(.01,.015,.04),(0,.015,.02),(.010000001,0,.02),(.0100001,0,.02)]]")
    assert r("classes")==["inside","outside","boundary","boundary","boundary","outside"]


def test_multi_body_ray_indices(r):
    r(NEW_PART.format(name="multiray")+"opened.append(multiray)\n"
      "from swpy import geometry as geo\n"
      "bs=[geo.box(sw,(x,0,0),(.02,.03,.04)) for x in (0,.04)]\n"
      "hits=geo.ray_intersections(multiray,bs,[(-.05,0,.02),(.04,0,.02)],[(1,0,0),(-1,0,0)],topology=True)\n"
      "records=sorted((h['ray_index'],h['body_index'],h['flags'],h['distance']) for h in hits)\n"
      "ownership=all(h['entity'].GetBody()==bs[h['body_index']] for h in hits)")
    expected=[(0,0,17,.04),(0,0,33,.06),(0,1,17,.08),(0,1,33,.1),
              (1,0,17,.03),(1,0,33,.05),(1,1,33,.01)]
    actual=r("records")
    assert len(actual)==len(expected)
    for a,b in zip(actual,expected):
        assert a==pytest.approx(b)
    assert r("ownership") is True


@pytest.mark.parametrize("depth",[None,.01])
def test_simple_hole_exact_position(r,depth):
    r(NEW_PART.format(name="simplehole")+"opened.append(simplehole)\n"
      "with simplehole.sketch(simplehole.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "simplehole.extrude(s,.02)\n"
      "face=simplehole.faces.normal(Z).largest()\n"
      "try:\n    simplehole.simple_hole(face,(.03,.004,.02),.006)\nexcept ValueError:\n    rejected=True\nelse:\n    rejected=False\n"
      f"f=simplehole.simple_hole(face,(.003,.004,.02),.006,depth={depth!r})\n"
      "cyl=simplehole.faces.cylindrical().largest().GetSurface().CylinderParams")
    assert r("rejected") is True
    assert r("f.GetTypeName2()")=="SketchHole"
    assert r("cyl[:2]")==pytest.approx([.003,.004],abs=1e-10)
    assert r("cyl[-1]")==pytest.approx(.003)
    assert r("simplehole.mass['volume']")==pytest.approx(.000012-math.pi*.003**2*(depth or .02))
    assert r("simplehole.doc.ForceRebuild3(False)") is True
    assert r("simplehole.faces.cylindrical().largest().GetSurface().CylinderParams[:2]")==pytest.approx([.003,.004],abs=1e-10)


@pytest.mark.parametrize("outward,closed,volume,bounds",[
    (True,False,5952,[-.012,-.017,-.002,.012,.017,.02]),
    (False,True,5344,[-.01,-.015,0,.01,.015,.02]),
    (True,True,7584,[-.012,-.017,-.002,.012,.017,.022]),
])
def test_shell_direction_and_closed(r,outward,closed,volume,bounds):
    r(NEW_PART.format(name="shellmode")+"opened.append(shellmode)\n"
      "with shellmode.sketch(shellmode.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "shellmode.extrude(s,.02)\n"
      f"f=shellmode.shell({'[]' if closed else 'shellmode.faces.normal(Z).largest()'},.002,outward={outward!r})")
    assert r("shellmode.mass['volume']/mm**3")==pytest.approx(volume)
    assert r("shellmode.bodies()[0].GetBodyBox()")==pytest.approx(bounds,abs=1e-9)
    assert r("shellmode.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("reverse",[False,True])
def test_thin_cut_direction(r,reverse):
    r(NEW_PART.format(name="thincut")+"opened.append(thincut)\n"
      "with thincut.sketch(thincut.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "thincut.extrude(s,.02)\n"
      + ("ref=thincut.planes.front\n" if reverse else "ref=thincut.faces.normal(Z).largest()\n")
      + "with thincut.sketch(ref) as s:\n    s.line((-.005,0),(.005,0))\n"
      + f"f=thincut.thin_extrude(s,.01,.002,cut=True,reverse={reverse!r})")
    assert r("thincut.mass['volume']")==pytest.approx(.0000118)
    assert r("thincut.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("two",[False,True])
def test_multithickness_shell(r,two):
    r(NEW_PART.format(name="multishell")+"opened.append(multishell)\n"
      "with multishell.sketch(multishell.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "multishell.extrude(s,.02)\n"
      "top=multishell.faces.normal(Z).largest()\nside=multishell.faces.normal(X).largest()\n"
      "alt=[(side,.003)]\n"
      + ("alt.append((multishell.faces.normal(Y).largest(),.004))\n" if two else "")
      +"f=multishell.shell(top,.002,alternate=alt)")
    assert r("multishell.mass['volume']/mm**3")==pytest.approx(5520 if two else 4980)
    assert r("f.GetDefinition().GetMultipleThicknessFacesCount()")==1+int(two)
    assert r("multishell.doc.ForceRebuild3(False)") is True
    assert r("multishell.mass['volume']/mm**3")==pytest.approx(5520 if two else 4980)


def test_parametric_split_body(r):
    r(NEW_PART.format(name="splitpart")+"opened.append(splitpart)\n"
      "with splitpart.sketch(splitpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "splitpart.extrude(s,.02)\npl=splitpart.offset_plane(splitpart.planes.front,.007)\n"
      "name=pl.Name\nf=splitpart.split_body(pl)\n"
      "vols=sorted(q.GetMassProperties(1)[3]/mm**3 for q in splitpart.bodies())")
    assert r("f.GetTypeName2()")=="Split"
    assert r("vols")==pytest.approx([4200,7800])
    r("splitpart.dims['D1@'+name]=.009")
    assert r("splitpart.doc.ForceRebuild3(False)") is True
    assert r("sorted(q.GetMassProperties(1)[3]/mm**3 for q in splitpart.bodies())")==pytest.approx([5400,6600])


@pytest.mark.parametrize("wall,ymin,ymax",[("one_side",-.002,0),("opposite",0,.002),("two_side",-.002,.004)])
@pytest.mark.parametrize("cut",[False,True])
@pytest.mark.shared_doc
def test_thin_wall_modes(r,wall,ymin,ymax,cut):
    r(based("wallpart", NEW_PART.format(name="wallpart")+"opened.append(wallpart)\n"
            + ("with wallpart.sketch(wallpart.planes.front) as s:\n    s.rect((0,0),.02,.03)\nwallpart.extrude(s,.02)\n" if cut else ""), key=f"wallpart{cut}")
      + ("ref=wallpart.faces.normal(Z).largest()\n" if cut else "ref=wallpart.planes.front\n")
      + "with wallpart.sketch(ref) as s:\n    s.line((-.005,0),(.005,0))\n"
      + f"f=wallpart.thin_extrude(s,.01,.002,cut={cut!r},wall={wall!r},thickness2={.004 if wall=='two_side' else None!r})")
    removed=.01*.01*(ymax-ymin)
    assert r("wallpart.mass['volume']")==pytest.approx(.000012-removed if cut else removed)
    if not cut:
        assert r("wallpart.bodies()[0].GetBodyBox()")==pytest.approx([-.005,ymin,0,.005,ymax,.01])
    assert r("wallpart.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("middle",[.002,.004])
def test_variable_fillet_midpoint(r,middle):
    r(NEW_PART.format(name="varround")+"opened.append(varround)\n"
      "from swpy import geometry as geo\n"
      "with varround.sketch(varround.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "varround.extrude(s,.02)\n"
      "edge=varround.edges.parallel(Z).largest()\n"
      "start=tuple(edge.GetStartVertex().GetPoint());end=tuple(edge.GetEndVertex().GetPoint())\n"
      f"f=varround.variable_fillet(edge,.001,.003,middle_radius={middle!r})\n"
      "def measure():\n"
      "    areas=[varround.faces.normal(Z).largest().GetArea(),varround.faces.normal(-Z).largest().GetArea()]\n"
      "    x,y,z=start\n    sx=1 if x>0 else -1;sy=1 if y>0 else -1\n"
      "    hits=geo.ray_intersections(varround,varround.bodies(),[(x+sx*.02,y+sy*.02,.01)],[(-sx,-sy,0)])\n"
      "    hit=min(hits,key=lambda h:h['distance'])['point']\n"
      "    return areas,abs(x-hit[0])\n"
      "before=measure()\nrebuilt=varround.doc.ForceRebuild3(False)\nafter=measure()")
    assert r("f.GetTypeName2()")=="VarFillet"
    assert r("rebuilt") is True
    radii=(.001,.003) if r("start[2]>end[2]") else (.003,.001)
    for key in ("before","after"):
        areas,delta=r(key)
        assert areas==pytest.approx([.0006-(1-math.pi/4)*rad**2 for rad in radii],abs=1e-9)
        assert delta==pytest.approx(middle*(1-1/math.sqrt(2)),abs=1e-6)


@pytest.mark.parametrize("mode",["negative","positive","both"])
def test_projection_split_line(r,mode):
    r(NEW_PART.format(name="splitlinepart")+"opened.append(splitlinepart)\n"
      "with splitlinepart.sketch(splitlinepart.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
      "splitlinepart.extrude(s,.02)\n"
      "faces=[splitlinepart.faces.normal(Z).largest()]\n"
      + ("faces.append(splitlinepart.faces.normal(-Z).largest())\n" if mode=="both" else "")
      +f"pl=splitlinepart.offset_plane(splitlinepart.planes.front,{.03 if mode=='negative' else .01!r})\n"
      +"with splitlinepart.sketch(pl) as s:\n    s.circle((0,0),.005)\n"
      +f"f=splitlinepart.split_line(s,faces,both={mode=='both'!r},reverse={mode=='positive'!r})\n"
      +"def measure():\n    return [sorted(f.GetArea()/mm**2 for f in splitlinepart.faces.normal(n)) for n in (Z,-Z)]\n"
      "before=measure()\nrebuilt=splitlinepart.doc.ForceRebuild3(False)\nafter=measure()")
    assert r("f.GetTypeName2()")=="PLine"
    assert r("rebuilt") is True
    expected=[25*math.pi,600-25*math.pi]
    for key in ("before","after"):
        top,bottom=r(key)
        assert top==pytest.approx(expected)
        assert bottom==pytest.approx(expected if mode=="both" else [600])
    assert r("splitlinepart.mass['volume']")==pytest.approx(.000012)


@pytest.mark.parametrize("curved",[False,True])
def test_surface_extend_to_plane(r,curved):
    r(NEW_PART.format(name="extplane")+"opened.append(extplane)\n"
      + ("with extplane.sketch(extplane.planes.front) as s:\n    s.circle((0,0),.02)\n"
         "sheet=extplane.surface_extrude(s,.02)\n"
         "e=max(sheet.GetFaces()[0].GetEdges(),key=lambda e:e.GetCurve().GetClosestPointOn(.02,0,.02)[2])\n"
         "pl=extplane.offset_plane(extplane.planes.front,.03)\n" if curved else
         "with extplane.sketch(extplane.planes.front) as s:\n    s.rect((0,0),.02,.03)\n"
         "sheet=extplane.planar_surface(s)\n"
         "e=max(sheet.GetFaces()[0].GetEdges(),key=lambda e:sum(v.GetPoint()[0] for v in (e.GetStartVertex(),e.GetEndVertex())))\n"
         "pl=extplane.offset_plane(extplane.planes.right,.02)\n")
      + f"f=extplane.surface_extend(e,until_surface=pl,linear={not curved!r})\n"
      "rebuilt=extplane.doc.ForceRebuild3(False)\n"
      "areas=[x.GetArea()/mm**2 for q in extplane.bodies(False) for x in q.GetFaces()]\n"
      "bounds=extplane.bodies(False)[0].GetBodyBox()")
    assert r("f.GetTypeName2()")=="ExtendRefSurface"
    assert r("rebuilt") is True
    assert sum(r("areas"))==pytest.approx(1200*math.pi if curved else 900)
    assert r("bounds")==pytest.approx([-.02,-.02,0,.02,.02,.03] if curved else [-.01,-.015,0,.02,.015,0])


@pytest.mark.parametrize("kind",["boss","cut","sheet"])
def test_circular_profile_sweep(r,kind):
    r(NEW_PART.format(name="circularsweep")+"opened.append(circularsweep)\n"
      + ("with circularsweep.sketch(circularsweep.planes.front) as s:\n    s.rect((0,0),.02,.03)\ncircularsweep.extrude(s,.04)\n" if kind=="cut" else "")
      + "with circularsweep.sketch3d() as path:\n    path.line((0,0,0),(0,0,.03))\n"
      + ("f=circularsweep.surface_sweep(None,path,circular_diameter=.006)\n" if kind=="sheet" else
         f"f=circularsweep.sweep(None,path,circular_diameter=.006,cut={kind=='cut'!r})\n")
      + "rebuilt=circularsweep.doc.ForceRebuild3(False)")
    assert r("rebuilt") is True
    if kind=="sheet":
        assert r("sum(f.GetArea() for q in circularsweep.bodies(False) for f in q.GetFaces())")==pytest.approx(math.pi*.006*.03)
        assert r("circularsweep.bodies(False)[0].GetBodyBox()")==pytest.approx([-.003,-.003,0,.003,.003,.03])
    else:
        assert r("circularsweep.mass['volume']")==pytest.approx(.000024-math.pi*.003**2*.03 if kind=="cut" else math.pi*.003**2*.03)
        assert r("circularsweep.faces.cylindrical().largest().GetSurface().CylinderParams[-1]")==pytest.approx(.003)


@pytest.mark.parametrize("kind",["explicit","parametric","3d"])
def test_equation_driven_curve(r,kind):
    r(NEW_PART.format(name="equationcurve")+"opened.append(equationcurve)\n"
      "from swpy import geometry as geo\n"
      "equationcurve.doc.SetUnits(3,1,8,2,False)\n"
      + ("with equationcurve.sketch3d() as s:\n    q=s.equation_curve('t','t*t','0','1',z='2*t')\n" if kind=="3d" else
         "with equationcurve.sketch(equationcurve.planes.front) as s:\n    q=s.equation_curve("+repr("" if kind=="explicit" else "t")+","+repr("x*x" if kind=="explicit" else "t*t")+",'0','1')\n")
      + "rebuilt=equationcurve.doc.ForceRebuild3(False)\n"
      "q=equationcurve.doc.FeatureByName(s.feature.Name).GetSpecificFeature2().GetSketchSegments()[0]\n"
      "cv=q.GetCurve()\nok,lo,hi,_,_=cv.GetEndParams(0.,0.,False,False)\n"
      "pts=[geo.curve_point(cv,lo+(hi-lo)*i/20) for i in range(21)]\n"
      "unit=equationcurve.doc.GetUnits()[0]")
    assert r("rebuilt") is True
    # Current template is IPS. Equations use document length units, not SI.
    assert r("unit")==3
    assert r("pts[0]")==pytest.approx([0,0,0],abs=1e-8)
    assert r("pts[-1]")==pytest.approx([.0254,.0254,.0508 if kind=="3d" else 0],abs=1e-8)
    for x,y,z in r("pts"):
        assert y==pytest.approx(x*x/.0254,abs=2e-6)
        assert z==pytest.approx(2*x if kind=="3d" else 0,abs=2e-6)


def test_equation_curve_mm_document(r):
    r(NEW_PART.format(name="eqmm")+"opened.append(eqmm)\n"
      "from swpy import geometry as geo\neqmm.doc.SetUnits(0,1,8,2,False)\n"
      "with eqmm.sketch(eqmm.planes.front) as s:\n    q=s.equation_curve('20*t','10*t*t','0','1')\n"
      "rebuilt=eqmm.doc.ForceRebuild3(False)\n"
      "cv=eqmm.doc.FeatureByName(s.feature.Name).GetSpecificFeature2().GetSketchSegments()[0].GetCurve()\n"
      "ok,lo,hi,_,_=cv.GetEndParams(0.,0.,False,False)\n"
      "pts=[geo.curve_point(cv,lo+(hi-lo)*i/20) for i in range(21)]")
    assert r("rebuilt") is True
    assert r("pts[-1]")==pytest.approx([.02,.01,0],abs=1e-8)
    for x,y,z in r("pts"):
        assert y==pytest.approx(x*x/.04,abs=2e-6)


@pytest.mark.parametrize("sheet",[False,True])
def test_circular_profile_sweep_arc(r,sheet):
    r(NEW_PART.format(name="arcsweep")+"opened.append(arcsweep)\n"
      "with arcsweep.sketch(arcsweep.planes.front) as path:\n    path.arc((0,0),(.02,0),(0,.02))\n"
      + ("f=arcsweep.surface_sweep(None,path,circular_diameter=.006)\n" if sheet else
         "f=arcsweep.sweep(None,path,circular_diameter=.006)\n")
      + "rebuilt=arcsweep.doc.ForceRebuild3(False)\n"
      + f"q=arcsweep.bodies({not sheet!r})[0]\n"
      "area=sum(f.GetArea() for f in q.GetFaces())\n")
    assert r("rebuilt") is True
    length=.02*math.pi/2
    assert r("area")==pytest.approx(math.pi*.006*length+(0 if sheet else 2*math.pi*.003**2))
    if not sheet:
        assert r("q.GetMassProperties(1)[3]")==pytest.approx(math.pi*.003**2*length)


@pytest.mark.parametrize("weight,volume",[(.5,4.12467281260713e-6),(2.,4.183284030956097e-6)])
def test_loft_nondefault_weights(r,weight,volume):
    r(NEW_PART.format(name="weightloft")+"opened.append(weightloft)\n"
      "with weightloft.sketch(weightloft.planes.front) as s:\n    s.circle((0,0),.01)\n"
      "pl=weightloft.offset_plane(weightloft.planes.front,.02)\n"
      "with weightloft.sketch(pl) as t:\n    t.circle((0,0),.006)\n"
      f"f=weightloft.loft([s,t],start_normal=True,end_normal=True,start_weight={weight!r},end_weight={weight!r})\n"
      "rebuilt=weightloft.doc.ForceRebuild3(False)")
    assert r("rebuilt") is True
    assert r("weightloft.mass['volume']")==pytest.approx(volume,rel=1e-5)
    assert r("weightloft.faces.normal(-Z).largest().GetClosestPointOn(0.,0.,0.)[:3]")==pytest.approx([0,0,0],abs=1e-8)
    assert r("weightloft.faces.normal(Z).largest().GetClosestPointOn(0.,0.,.02)[:3]")==pytest.approx([0,0,.02],abs=1e-8)
    # Native loft approximates circular profiles (top area error 0.033%).
    assert r("weightloft.faces.normal(Z).largest().GetArea()")==pytest.approx(math.pi*.006**2,rel=5e-4)
    assert r("weightloft.faces.normal(-Z).largest().GetArea()")==pytest.approx(math.pi*.01**2,rel=5e-4)
    r("from swpy import geometry as geo\n"
      "hits=geo.ray_intersections(weightloft,weightloft.bodies(),[(.02,0,.005)],[(-1,0,0)])\n"
      "radius=min(hits,key=lambda h:h['distance'])['point'][0]")
    assert r("radius") == pytest.approx(.0092 if weight==.5 else .00974,abs=.00008)


def test_feature_errors_are_raised(r):
    msg = r("try:\n    plate.fillet(plate.edges.parallel(Z), 500 * mm)\n    m = 'no error'\n"
            "except FeatureError as e:\n    m = str(e)\nm")
    assert msg.startswith("fillet failed")
    msg = r("try:\n    plate.fillet([], 1 * mm)\n    m = 'no error'\nexcept FeatureError as e:\n    m = str(e)\nm")
    assert msg != "no error"
    assert "nothing to fillet" in msg or "feature selection failed" in msg


def test_shell(r):
    before = volume_mm3(r, "plate")
    assert r("plate.shell(plate.faces.normal(-Z), 2 * mm).GetTypeName2()") == "Shell"
    assert volume_mm3(r, "plate") < before / 2


def test_save_and_export(r, tmp_path_factory):
    path = r("plate.save(os.path.join(out, 'plate.SLDPRT'))")
    assert path.endswith("plate.SLDPRT") and r("plate.path") == path
    names = r("[os.path.basename(plate.export(os.path.join(out, 'plate' + e))) for e in ('.step', '.x_t', '.stl')]")
    assert names == ["plate.step", "plate.x_t", "plate.stl"]
    assert all(os.path.getsize(os.path.join(os.path.dirname(path), n)) > 0 for n in names)
    msg = r("try:\n    plate.export(os.path.join(out, 'plate.nope'))\n    m = 'no error'\n"
            "except FeatureError as e:\n    m = str(e)\nm")
    assert msg.startswith("export to plate.nope failed")


def test_revolve(r):
    r(NEW_PART.format(name="pin") + "opened.append(pin)\n"
      "with pin.sketch(pin.planes.front) as p:\n    p.centerline((0, -0.05), (0, 0.05))\n"
      "    p.polyline([(0, -0.04), (0.01, -0.04), (0.01, 0.04), (0, 0.04)])\npin.revolve(p)\n"
      "pin.save(os.path.join(out, 'pin.SLDPRT'))")
    assert volume_mm3(r, "pin") == round(math.pi * 10 ** 2 * 80)


def test_assembly_components_and_bom(r):
    r("atpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "asm = Model(sw.NewDocument(atpl, 0, 0, 0))\nopened.append(asm)\n"
      "c1 = asm.add_component(plate.path)\nc2 = asm.add_component(pin.path, at=(0.2, 0, 0))\n"
      "c3 = asm.add_component(pin.path, at=(0.3, 0, 0))")
    assert r("asm.is_assembly, sorted(c.Name2 for c in asm.components())") == [True, ["pin-1", "pin-2", "plate-1"]]
    assert r("[(row['name'], row['quantity']) for row in asm.bom()]") == [["pin", 2], ["plate", 1]]
    assert r("asm.component('plate-1') == c1")


def test_assembly_faces_and_mates(r):
    assert r("len(asm.faces) > 20 and len(asm.faces.cylindrical()) >= 3")
    r("asm.mate(asm.component_planes(c2).right, asm.component_planes(c1).right)\n"
      "asm.mate(asm.component_planes(c2).top, asm.component_planes(c1).top)")
    # faces of an assembly know their component: mate the free pin into the plate's hole
    r("pin_face = [f for f in asm.faces.radius(10 * mm) if f.GetComponent() == c3][0]\n"   # c3: still free
      "hole_face = [f for f in asm.faces.radius(10 * mm) if f.GetComponent() == c1][0]\n"
      "asm.mate(pin_face, hole_face, 'concentric')")
    kinds = r("[m.GetTypeName2() for m in asm.mates()]")
    assert kinds.count("MateCoincident") == 2 and kinds.count("MateConcentric") == 1
    msg = r("try:\n    asm.mate(c1, c2, 'spiral')\n    m = 'no error'\nexcept ValueError as e:\n    m = str(e)\nm")
    assert "unknown mate 'spiral'" in msg


def test_drawing_views_and_pdf(r):
    r("drw = plate.create_drawing()\nopened.append(drw)")
    assert r("drw.is_drawing, drw.sheets(), len(drw.views()) >= 3") == [True, ["Sheet1"], True]
    pdf = r("drw.export(os.path.join(out, 'plate.pdf'))")
    assert os.path.getsize(pdf) > 1000
    assert r("os.path.basename(drw.export(os.path.join(out, 'plate.dxf')))") == "plate.dxf"


def test_drawing_requires_saved_model(r):
    r(NEW_PART.format(name="unsaved") + "opened.append(unsaved)")
    msg = r("try:\n    unsaved.create_drawing()\n    m = 'no error'\nexcept FeatureError as e:\n    m = str(e)\nm")
    assert "save the model" in msg


def test_type_checks(r):
    assert r("plate.is_part, plate.is_assembly, plate.is_drawing") == [True, False, False]
    msg = r("try:\n    plate.components()\n    m = 'no error'\nexcept TypeError as e:\n    m = str(e)\nm")
    assert "is not an assembly" in msg


# -- Batch 18: C01 open-profile flange sides, C04 edge length domains, C05 foreign/partial selection

@pytest.mark.parametrize("reverse,reverse_thickness,box,volume", [
    (False, False, [0, 0, 0, 20, 30, 40], 3702.654824574366),
    (False, True, [0, -2, 0, 22, 30, 40], 4022.654824574366),
    (True, False, [0, 0, -40, 20, 30, 0], 3702.654824574366),
    (True, True, [0, -2, -40, 22, 30, 0], 4022.654824574366),
])
@pytest.mark.shared_doc
def test_open_base_flange_sides(r, reverse, reverse_thickness, box, volume):
    r(based("openside", NEW_PART.format(name="openside") + "opened.append(openside)\n") +
      "with openside.sketch(openside.planes.front) as s:\n"
      "    s.line((0,0),(20*mm,0))\n    s.line((20*mm,0),(20*mm,30*mm))\n"
      f"f=openside.base_flange(s,2*mm,3*mm,depth=40*mm,reverse={reverse!r},reverse_thickness={reverse_thickness!r})")
    assert r("f.GetTypeName2()") == "SMBaseFlange"
    assert r("[v/mm for v in openside.bodies()[0].GetBodyBox()]") == pytest.approx(box, abs=1e-6)
    assert r("openside.mass['volume']/mm**3") == pytest.approx(volume, rel=1e-6)
    assert r("openside.doc.ForceRebuild3(False)") is True
    assert r("[v/mm for v in openside.bodies()[0].GetBodyBox()]") == pytest.approx(box, abs=1e-6)


def test_edge_length_curve_domains(r):
    # edge.GetCurve() is already trimmed and reparameterised; GetCurveParams3 is in the base curve's
    # domain (may exceed 2*pi across the seam). Lengths must come from the curve's own end params.
    a0, a1, rad = math.radians(-60), math.radians(60), .01
    p0 = (rad * math.cos(a0), rad * math.sin(a0))
    p1 = (rad * math.cos(a1), rad * math.sin(a1))
    r(NEW_PART.format(name="edgedom") + "opened.append(edgedom)\n"
      "from swpy import geometry as geo\n"
      "with edgedom.sketch(edgedom.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      "edgedom.extrude(s,20*mm)\n"
      "edgedom.fillet(edgedom.edges.parallel(Z),5*mm)\n"
      "arcs=[e for e in edgedom.edges if e.GetCurve().IsCircle()]\n"
      "senses=sorted({e.GetCurveParams3().Sense for e in arcs})\n"
      "quarter=sorted({round(geo.edge_length(e)/mm,6) for e in arcs})\n"
      "sizes=sorted({round(edgedom.edges._size(e)/mm,6) for e in arcs})")
    assert r("senses") == [False, True]
    assert r("quarter") == pytest.approx([math.pi * 5 / 2])
    assert r("sizes") == pytest.approx([math.pi * 5 / 2])
    r(NEW_PART.format(name="seamarc") + "opened.append(seamarc)\n"
      f"with seamarc.sketch(seamarc.planes.front) as s:\n    s.arc((0,0),{p0!r},{p1!r})\n    s.line({p1!r},{p0!r})\n"
      "seamarc.extrude(s,5*mm)\n"
      "seam=[e for e in seamarc.edges if e.GetCurve().IsCircle()]\n"
      "seam_params=[max(e.GetCurveParams3().UMinValue,e.GetCurveParams3().UMaxValue) for e in seam]\n"
      "seam_len=[geo.edge_length(e) for e in seam]")
    assert max(r("seam_params")) > 2 * math.pi
    assert r("seam_len") == pytest.approx([rad * (a1 - a0)] * 2)
    pts = [(0, 0), (.01, .006), (.02, -.004), (.035, .003)]
    r(NEW_PART.format(name="splitspl") + "opened.append(splitspl)\n"
      f"with splitspl.sketch(splitspl.planes.front) as s:\n    spl=s.spline({pts!r})\n"
      f"    s.line({pts[-1]!r},(.035,-.02))\n    s.line((.035,-.02),(0,-.02))\n    s.line((0,-.02),{pts[0]!r})\n"
      "sketch_len=spl.GetLength()\n"
      "splitspl.extrude(s,10*mm)\n"
      "whole=sorted(geo.edge_length(e) for e in splitspl.edges if not e.GetCurve().IsLine())\n"
      "with splitspl.sketch(splitspl.planes.top) as k:\n    k.line((.0175,-.05),(.0175,.05))\n"
      "splitspl.split_line(k,splitspl.faces.where(lambda f: not f.GetSurface().IsPlane()),both=True)\n"
      "parts=sorted(geo.edge_length(e) for e in splitspl.edges if not e.GetCurve().IsLine())")
    total = r("sketch_len")
    whole = r("whole")
    assert whole == pytest.approx([total] * 2, rel=1e-7)     # sketch vs body curve: ~3e-9 apart
    parts = r("parts")
    assert len(parts) == 4 and parts[0] + parts[2] == pytest.approx(whole[0], rel=1e-7)
    assert parts[1] + parts[3] == pytest.approx(whole[0], rel=1e-7)   # split curves re-approximated


def test_selection_rejects_foreign_and_partial(r):
    r(NEW_PART.format(name="own") + "opened.append(own)\n"
      "with own.sketch(own.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\nown.extrude(s,10*mm)\n"
      + NEW_PART.format(name="other") + "opened.append(other)\n"
      "with other.sketch(other.planes.front) as so:\n    so.rect((0,0),20*mm,20*mm)\nother.extrude(so,10*mm)\n"
      "mine=own.edges.parallel(Z)[0]; theirs=other.edges.parallel(Z)[0]\n"
      "sw.ActivateDoc3(own.title,False,0,0)\n"
      "def state(m):\n    return (len(m.features()), m.doc.SelectionManager.GetSelectedObjectCount2(-1))\n"
      "def attempt(call):\n    try:\n        call()\n    except FeatureError as e:\n        return str(e)\n    return 'no error'\n"
      "before=state(own)")
    for call in ["own.fillet([mine,theirs],2*mm)", "own.fillet([theirs,mine],2*mm)",
                 "own.chamfer([mine,None],1*mm)", "own.fillet([mine,mine,theirs],2*mm)"]:
        msg = r(f"attempt(lambda: {call})")
        assert msg.startswith("feature selection failed"), (call, msg)
        assert r("state(own)") == [r("before")[0], 0], call   # no partial feature, nothing left selected
    r("with own.sketch(own.planes.top) as t:\n    t.rect((0,5*mm),4*mm,4*mm)\nafter_sketch=state(own)")
    msg = r("attempt(lambda: own.extrude(t,5*mm,bodies=other.bodies()))")
    assert msg.startswith("feature selection failed"), msg
    assert r("state(own)") == [r("after_sketch")[0], 0]
    assert r("own.fillet([mine,mine],2*mm).GetTypeName2()") == "Fillet"   # repeats are one selection


# --- revolve end conditions and thin walls (F03), thin extrude end conditions (F10) -----------------

REVOLVE_BASE = (NEW_PART.format(name="rv") + "opened.append(rv)\n"
                "with rv.sketch(rv.planes.top) as s0:\n    s0.corner_rect((-30*mm,-40*mm),(-25*mm,40*mm))\n"
                "rv.extrude(s0,30*mm,merge=False)\nv0=rv.mass['volume']\n"
                "corner=lambda: next(v for e in rv.edges for v in (e.GetStartVertex(),e.GetEndVertex()) if v is not None\n"
                "                    and max(abs(a-b) for a,b in zip(v.GetPoint(),(-.025,.03,.04)))<1e-9)\n")


def _swept_to_plane(c):
    """Degrees of a full turn of the R10..20 x 30 ring swept from the front plane to the plane x = c:
    each radius r stops at acos(c/r) (Simpson)."""
    n, a, b = 2000, 10., 20.
    f = lambda r: r * math.acos(c / r)
    h = (b - a) / n
    s = f(a) + f(b) + sum((4 if i % 2 else 2) * f(a + i * h) for i in range(1, n))
    return s * h / 3 / (math.pi * (b * b - a * a)) * 360


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,degrees", [
    ("surface", 90), ("offset", None), ("offset_beyond", None), ("vertex", 180 + math.degrees(math.atan2(40, 25))),
    ("until2", 120), ("both_same", 180), ("vertex2", 30 + 180 - math.degrees(math.atan2(40, 25))),
    ("offset2", None), ("offset2_beyond", None), ("surface_vertex2", 270 - math.degrees(math.atan2(40, 25)))])
def test_revolve_end_conditions(r, mode, degrees):
    """A R10..20 x 30 ring profile revolved about Y from the front plane: up to the right plane (90
    degrees either way), stopping 5 mm short of it or 5 mm past it (offset), up to a block corner at
    (-25, 30, 40) mm (end="vertex"), 30 degrees plus a second direction up to the right plane, and both
    directions up to it. Second direction after 30 degrees: up to the corner (vertex2), up to the right
    plane stopping 5 mm short or past it (offset2); up to the right plane then the corner the other way.
    The block is a separate body the ring never reaches."""
    call = {"surface": "until=rv.planes.right", "offset": "until=rv.planes.right,offset=5*mm",
            "offset_beyond": "until=rv.planes.right,offset=-5*mm", "vertex": "until=corner(),end='vertex'",
            "until2": "math.pi/6,both=True,until2=rv.planes.right", "both_same": "both=True,until=rv.planes.right",
            "vertex2": "math.pi/6,both=True,until2=corner(),end2='vertex'",
            "offset2": "math.pi/6,both=True,until2=rv.planes.right,offset2=5*mm",
            "offset2_beyond": "math.pi/6,both=True,until2=rv.planes.right,offset2=-5*mm",
            "surface_vertex2": "both=True,until=rv.planes.right,until2=corner(),end2='vertex'"}[mode]
    r(based("rv", REVOLVE_BASE) +
      "with rv.sketch(rv.planes.front) as s:\n    s.centerline((0,0),(0,40*mm))\n    s.corner_rect((10*mm,0),(20*mm,30*mm))\n"
      f"f=rv.revolve(s,{call})\ndeg=(rv.mass['volume']-v0)/(math.pi*300*30*mm**3)*360")
    expected = {"offset": _swept_to_plane(5), "offset_beyond": _swept_to_plane(-5),
                "offset2": 30 + _swept_to_plane(5), "offset2_beyond": 30 + _swept_to_plane(-5)}.get(mode, degrees)
    assert r("deg") == pytest.approx(expected, abs=1e-4)
    assert r("(f.GetTypeName2(), len(rv.bodies()))") == ["Revolution", 2]
    assert r("rv.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
@pytest.mark.parametrize("cut,volumes", [(False, [1200, 9424.778 + 600]), (True, [300, 300, 1200])])
def test_revolve_feature_scope(r, cut, volumes):
    """Two separate 6 x 10 x 20 blocks at x 12..18 and -18..-12 mm, both inside a R10..20 ring at
    y 5..15 revolved a full turn with bodies=[block at +x]: the boss joins only that block (the other
    keeps 1200 mm3 and overlaps the ring), the cut splits only that block in two 300 mm3 pieces."""
    r(based("rs", NEW_PART.format(name="rs") + "opened.append(rs)\n"
            "for x in (12, -18):\n    with rs.sketch(rs.planes.top) as s0:\n"
            "        s0.corner_rect((x*mm,-5*mm),((x+6)*mm,5*mm))\n    rs.extrude(s0,20*mm,merge=False)\n")
      + "a=[b for b in rs.bodies() if b.GetBodyBox()[0]>0][0]\n"
      "with rs.sketch(rs.planes.front) as s:\n    s.centerline((0,0),(0,40*mm))\n    s.corner_rect((10*mm,5*mm),(20*mm,15*mm))\n"
      f"f=rs.revolve(s,cut={cut!r},bodies=[a])\n"
      "vols=sorted(b.GetMassProperties(1)[3]/mm**3 for b in rs.bodies())")
    assert r("vols") == pytest.approx(sorted(volumes), abs=1e-3)
    assert r("rs.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
@pytest.mark.parametrize("wall,ring,xmax", [("one_side", 64, 17), ("opposite", 56, 15), ("center", 60, 16),
                                            ("two_side", 168, 17)])
@pytest.mark.parametrize("cut", [False, True])
def test_thin_revolve_walls(r, wall, ring, xmax, cut):
    """Open line at R15, wall 2 mm (two_side: 2 mm outside, 4 mm inside), full turn, as a boss and as a
    cut from a R25 cylinder: ring area in mm2 = removed or added volume / (30 pi)."""
    r(based("tw", NEW_PART.format(name="tw") + "opened.append(tw)\n"
            + ("with tw.sketch(tw.planes.front) as s0:\n    s0.centerline((0,0),(0,40*mm))\n"
               "    s0.corner_rect((0,0),(25*mm,30*mm))\ntw.revolve(s0)\n" if cut else ""), key=f"tw{cut}")
      + "v0=tw.mass['volume'] if tw.bodies() else 0.\n"
      "with tw.sketch(tw.planes.front) as s:\n    s.centerline((0,0),(0,40*mm))\n    s.line((15*mm,0),(15*mm,30*mm))\n"
      f"f=tw.revolve(s,cut={cut!r},thickness=2*mm,wall={wall!r},thickness2={'4*mm' if wall == 'two_side' else None})\n"
      "ring=abs(tw.mass['volume']-v0)/(30*math.pi*mm**3)")
    assert r("ring") == pytest.approx(ring, abs=1e-6)
    if not cut:
        assert r("tw.bodies()[0].GetBodyBox()[3]/mm") == pytest.approx(xmax, abs=1e-6)
    assert r("tw.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,removed", [("angle", 562.5 * math.pi), ("until", 562.5 * math.pi),
                                          ("thin", 112.5 * math.pi)])
def test_revolve_cut_external_axis(r, mode, removed):
    """Cuts about a reference axis (Y) from a 40 x 30 x 20 block on the front plane: a R5..10 profile
    revolved +-90 degrees (both=True) removes the quarter ring inside the block, whether by angle or both
    directions up to the right plane; a 1 mm thin wall on R7.5 removes the R7..8 quarter ring. The
    ring runs the block's full height, so the corner inside it becomes a second body."""
    profile = ("    s.line((7.5*mm,0),(7.5*mm,30*mm))\n" if mode == "thin" else
               "    s.corner_rect((5*mm,0),(10*mm,30*mm))\n")
    call = {"angle": "math.pi,both=True", "until": "both=True,until=rc.planes.right",
            "thin": "math.pi,both=True,thickness=1*mm"}[mode]
    r(based("rc", NEW_PART.format(name="rc") + "opened.append(rc)\n"
            "with rc.sketch(rc.planes.front) as s0:\n    s0.corner_rect((0,0),(40*mm,30*mm))\n"
            "rc.extrude(s0,20*mm)\nv0=rc.mass['volume']\n"
            "ax=rc.reference_axis([rc.planes.front,rc.planes.right])\n")
      + "with rc.sketch(rc.planes.front) as s:\n" + profile + f"f=rc.revolve(s,{call},cut=True,axis=ax)")
    assert r("(v0-rc.mass['volume'])/mm**3") == pytest.approx(removed, abs=1e-6)
    assert r("len(rc.bodies())") == 2      # the ring runs the full height: the corner inside it comes off
    assert r("rc.doc.ForceRebuild3(False)") is True


def _thin_draft_volume(t=math.tan(math.radians(5))):
    # a 10 x 2 mm wall outline, 10 mm long, every side drafted inward: integral of (2-2ht)(10-2ht)
    return 200 - 1200 * t + 4000 / 3 * t * t


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,added,bodies", [
    ("surface", 400, 1), ("body", 400, 1), ("next", 400, 1), ("offset", 300, 2),
    ("draft", None, 2), ("both_depth2", 160, 3), ("until2", 400, 1), ("start_offset", 200, 3),
    ("cap_ends", 928, 2), ("corner_radius", 280 + 40 * math.pi, 2),
    ("cut_through_all", -400, 2), ("cut_next", -200, 2), ("cut_body", -200, 2),
    ("translate", 300, 2), ("scope", 400, 2), ("offset2", 260, 3), ("vertex2", 300, 2),
    ("two_contours", 800 + 80 * math.pi, 2)])
def test_thin_extrude_end_conditions(r, mode, added, bodies):
    """Block A z 0..10 and a separate block B z 30..40 (ends_part). A 10 mm line with a 2 mm centred
    wall: from A's top up to B's bottom face / body / the next face (20 mm, joining B), 5 mm short of B,
    10 mm with a 5 degree draft, from z 20 5 mm up and 3 mm down (a separate body), from z 20 up to B
    and down to A, 10 mm starting 5 mm above A; a 10 mm square with 1 mm end caps; an L with the wall
    outside and R3 corners; thin cuts from the front plane through all (A and B), through the next
    body (A) and up to B (A). 5 mm short of B as a translated surface; from z 20 up to B and down to A
    scoped to A (B stays separate); from z 20 5 mm up and down to 2 mm above A (offset2) or to A's
    corner (vertex2); a 10 mm square with a R2 circle inside, both outlines walled."""
    sketch = {"both_depth2": "p20", "until2": "p20", "scope": "p20", "offset2": "p20", "vertex2": "p20"}.get(mode, "ends.planes.front" if mode.startswith("cut") else "top()")
    profile = {"cap_ends": "    s.rect((0,0),10*mm,10*mm)\n",
               "two_contours": "    s.rect((0,0),10*mm,10*mm)\n    s.circle((0,0),2*mm)\n",
               "corner_radius": "    s.line((-5*mm,-5*mm),(5*mm,-5*mm))\n    s.line((5*mm,-5*mm),(5*mm,5*mm))\n"
               }.get(mode, "    s.line((-5*mm,0),(5*mm,0))\n")
    call = {"surface": "until=bottom_b()", "body": "until=body_b(),end='body'", "next": "end='next'",
            "offset": "until=bottom_b(),offset=5*mm", "draft": "10*mm,draft=math.radians(5)",
            "both_depth2": "5*mm,both=True,depth2=3*mm", "until2": "both=True,until=bottom_b(),until2=top()",
            "start_offset": "10*mm,start_offset=5*mm", "cap_ends": "10*mm,cap_ends=1*mm",
            "corner_radius": "10*mm,wall='one_side',corner_radius=3*mm",
            "cut_through_all": "cut=True,reverse=True,end='through_all'", "cut_next": "cut=True,reverse=True,end='next'",
            "cut_body": "cut=True,reverse=True,until=body_b(),end='body'",
            "translate": "until=bottom_b(),offset=5*mm,translate=True",
            "scope": "both=True,until=bottom_b(),until2=top(),bodies=[[b for b in ends.bodies() if b.GetBodyBox()[5]<15*mm][0]]",
            "offset2": "5*mm,both=True,until2=top(),offset2=2*mm",
            "vertex2": "5*mm,both=True,until2=next(v for e in top().GetEdges() for v in (e.GetStartVertex(),) if v is not None),end2='vertex'",
            "two_contours": "10*mm"}[mode]
    r(based("ends", ENDS) + f"with ends.sketch({sketch}) as s:\n" + profile +
      f"f=ends.thin_extrude(s,{call},thickness=2*mm)")
    assert r("(ends.mass['volume']-v0)/mm**3") == pytest.approx(_thin_draft_volume() if added is None else added, abs=1e-6)
    assert r("len(ends.bodies())") == bodies
    assert r("f.GetTypeName2()") in (("CutThin", "ICE") if mode.startswith("cut") else ("BossThin", "ExtruThin", "ICE"))
    if mode in ("both_depth2", "start_offset", "cap_ends"):
        box = {"both_depth2": [17, 25], "start_offset": [15, 25], "cap_ends": [0, 20]}[mode]
        low = 0 if mode == "cap_ends" else 1   # the new body (cap_ends: block A with the tube on it), not B
        assert r(f"[[b.GetBodyBox()[2]/mm, b.GetBodyBox()[5]/mm] for b in ends.bodies()"
                 f" if {low}*mm-1e-9 <= b.GetBodyBox()[2] and b.GetBodyBox()[5] < 29*mm]") == [pytest.approx(box, abs=1e-6)]
    assert r("ends.doc.ForceRebuild3(False)") is True


# --- surface extrude end conditions (U01), thicken options (U13), curved surface cut (U14) ---------

SURFACE_ENDS = (NEW_PART.format(name="se") + "opened.append(se)\n"
                "p10=se.offset_plane(se.planes.front,10*mm)\np40=se.offset_plane(se.planes.front,40*mm)\n"
                "p20=se.offset_plane(se.planes.front,20*mm)\n"
                "with se.sketch(p20) as s0:\n    s0.rect((0,0),60*mm,60*mm)\nse.extrude(s0,10*mm)\nv0=se.mass['volume']\n"
                "corner=lambda: next(v for e in se.edges for v in (e.GetStartVertex(),e.GetEndVertex()) if v is not None\n"
                "                    and max(abs(a-b) for a,b in zip(v.GetPoint(),(.03,.03,.03)))<1e-9)\n"
                "def sheets():\n    bs=se.bodies(False)\n"
                "    return [len(bs), sum(f.GetArea() for b in bs for f in b.GetFaces())/mm**2,\n"
                "            min(b.GetBodyBox()[2] for b in bs)/mm if bs else None, max(b.GetBodyBox()[5] for b in bs)/mm if bs else None]\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,area,z", [
    ("surface", 800, [0, 40]), ("offset", 700, [0, 35]), ("vertex", 600, [0, 30]), ("next", 400, [0, 20]),
    ("through_all", 600, [0, 30]), ("until2", 800, [0, 40]), ("negative_start", 200, [-5, 5]),
    ("draft", None, [0, 10]), ("cap_ends", 800, [0, 10]), ("cap_both", None, None),
    ("direction", 200 / math.sqrt(2), [0, 10 / math.sqrt(2)])])
def test_surface_extrude_end_conditions(r, mode, area, z):
    """A block z 20..30 (60 x 60) and planes at z 10 and 40. A 20 mm line on the front plane as a sheet:
    up to the z 40 plane, 5 mm short of it, up to the block's top corner (vertex), up to the next face
    (the block's bottom), through all (the block's top); from z 10 up to z 40 and down to the front
    plane (until2); 10 mm starting 5 mm behind the sketch. A 20 x 10 rectangle: 10 mm with a 10 degree
    draft (four trapezoids), with the far end capped (five faces), and 5 mm each way with both ends
    capped, which closes it into a 2000 mm3 solid. 10 mm along a 45 degree 3D sketch line in XZ: a
    parallelogram 7.071 mm high."""
    profile = "    s.rect((0,0),20*mm,10*mm)\n" if mode in ("draft", "cap_ends", "cap_both") else "    s.line((-10*mm,0),(10*mm,0))\n"
    call = {"surface": "until=p40", "offset": "until=p40,offset=5*mm", "vertex": "until=corner(),end='vertex'",
            "next": "end='next'", "through_all": "end='through_all'", "until2": "both=True,until=p40,until2=se.planes.front",
            "negative_start": "10*mm,start_offset=-5*mm", "draft": "10*mm,draft=math.radians(10)",
            "cap_ends": "10*mm,cap_ends=True", "cap_both": "5*mm,both=True,depth2=5*mm,cap_ends=True",
            "direction": "10*mm,direction=dl"}[mode]
    pre = ("with se.sketch3d() as t:\n    t.line((0,0,0),(10*mm,0,10*mm))\n"
           "dl=t.feature.GetSpecificFeature2().GetSketchSegments()[0]\n" if mode == "direction" else "")
    r(based("se", SURFACE_ENDS) + pre + f"with se.sketch({'p10' if mode == 'until2' else 'se.planes.front'}) as s:\n" + profile +
      f"f=se.surface_extrude(s,{call})")
    assert r("f.GetTypeName2()") == "ExtruRefSurface"
    if mode == "cap_both":
        assert r("sheets()[0]") == 0
        assert r("[len(se.bodies()), (se.mass['volume']-v0)/mm**3]") == pytest.approx([2, 2000])
    else:
        t = math.tan(math.radians(10))
        expected = (60 + 60 - 8 * 10 * t) / 2 * 10 / math.cos(math.radians(10)) if area is None else area
        assert r("sheets()") == pytest.approx([1, expected] + z, abs=1e-4)
        if mode == "cap_ends":
            assert r("len(se.bodies(False)[0].GetFaces())") == 5
    assert r("se.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("delete,knit,bodies", [
    (False, None, [[0, 6, 1600, 0, 10], [1, 4, 400, 10, 15]]),
    (True, None, [[1, 5, 1600, 0, 15]]),
    (True, False, [[1, 4, 400, 10, 15], [1, 5, 1200, 0, 10]])])
def test_surface_extrude_face(r, delete, knit, bodies):
    """The top face of a 20 x 20 x 10 block extruded 5 mm as a sheet: its outline gives four walls
    (400 mm2). Kept, the block stays a solid; deleted and knitted (the default with delete_face), the
    block becomes one open sheet up to z 15; deleted without knitting, two sheets. Rows: body type
    (0 solid, 1 sheet), faces, area mm2, z range."""
    r(NEW_PART.format(name="sf") + "opened.append(sf)\n"
      "with sf.sketch(sf.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\nsf.extrude(s,10*mm)\n"
      "top=[f for f in sf.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
      f"f=sf.surface_extrude(top,5*mm,delete_face={delete!r},knit={knit!r})\n"
      "rows=sorted([b.GetType(), b.GetFaceCount(), sum(x.GetArea() for x in b.GetFaces())/mm**2,\n"
      "             b.GetBodyBox()[2]/mm, b.GetBodyBox()[5]/mm] for b in sf.doc.GetBodies2(-1, False))")
    assert r("f.GetTypeName2()") == "ExtruRefSurface"
    assert r("[round(v, 6) for row in rows for v in row]") == pytest.approx([v for row in sorted(bodies) for v in row])
    assert r("sf.doc.ForceRebuild3(False)") is True


def test_thicken_one_sheet(r):
    """Two separate 20 x 10 sheets (y 0 and y 20) and an L sheet: thickening both separate sheets at
    once is refused with nothing changed (SOLIDWORKS would thicken one and remove the other); both
    faces of the L sheet thicken it as one 2 mm wall (x to 22, y to -2)."""
    r(NEW_PART.format(name="t1") + "opened.append(t1)\n"
      "with t1.sketch(t1.planes.front) as s:\n    s.line((0,0),(20*mm,0))\nt1.surface_extrude(s,10*mm)\n"
      "with t1.sketch(t1.planes.front) as s:\n    s.line((0,20*mm),(20*mm,20*mm))\nt1.surface_extrude(s,10*mm)\n"
      "n=len(t1.features())\ntry:\n    t1.thicken(t1.bodies(False),2*mm)\n    refused=None\n"
      "except ValueError as e:\n    refused=str(e)\n"
      "after=[len(t1.features())-n, len(t1.bodies(False)), len(t1.bodies())]\n"
      "with t1.sketch(t1.planes.front) as s:\n    s.line((40*mm,0),(60*mm,0))\n    s.line((60*mm,0),(60*mm,10*mm))\n"
      "l=t1.surface_extrude(s,10*mm)\nlb=[b for b in t1.bodies(False) if b.GetBodyBox()[0]>.03][0]\n"
      "t1.thicken(lb.GetFaces(),2*mm)\nbox=[v/mm for v in t1.bodies()[0].GetBodyBox()]")
    assert "one sheet" in r("refused")
    assert r("after") == [0, 2, 0]
    assert r("box") == pytest.approx([40, -2, 0, 62, 10, 10], abs=1e-6)
    assert r("[len(t1.bodies()), len(t1.bodies(False))]") == [1, 2]


THICKEN_BASES = {
    # a closed sheet: a 20 x 10 x 10 tube capped at the top, a planar bottom, knitted (not a solid)
    "closed": ("with tk.sketch(tk.planes.front) as s0:\n    s0.rect((0,0),20*mm,10*mm)\ntk.surface_extrude(s0,10*mm,cap_ends=True)\n"
               "with tk.sketch(tk.planes.front) as s1:\n    s1.rect((0,0),20*mm,10*mm)\ntk.planar_surface(s1)\n"
               "tk.knit(tk.bodies(False))\n"),
    # the same closed sheet inside a 30 x 20 x 20 block (z -5..15)
    "enclosed": ("pm5=tk.offset_plane(tk.planes.front,-5*mm)\nwith tk.sketch(pm5) as b0:\n    b0.rect((0,0),30*mm,20*mm)\n"
                 "tk.extrude(b0,20*mm)\n"
                 "with tk.sketch(tk.planes.front) as s0:\n    s0.rect((0,0),20*mm,10*mm)\ntk.surface_extrude(s0,10*mm,cap_ends=True)\n"
                 "with tk.sketch(tk.planes.front) as s1:\n    s1.rect((0,0),20*mm,10*mm)\ntk.planar_surface(s1)\n"
                 "tk.knit(tk.bodies(False))\n"),
    # a half cylinder sheet R10, 20 long
    "half": "with tk.sketch(tk.planes.front) as s0:\n    s0.arc((0,0),(10*mm,0),(-10*mm,0))\ntk.surface_extrude(s0,20*mm)\n",
    # blocks A x -20..-5 and B x 5..20 (y -10..10, z 0..10), a 30 x 10 sheet on their tops at z 10
    "two": ("with tk.sketch(tk.planes.front) as b0:\n    b0.corner_rect((-20*mm,-10*mm),(-5*mm,10*mm))\n"
            "    b0.corner_rect((5*mm,-10*mm),(20*mm,10*mm))\ntk.extrude(b0,10*mm)\n"
            "p10=tk.offset_plane(tk.planes.front,10*mm)\nwith tk.sketch(p10) as s1:\n    s1.rect((0,0),30*mm,10*mm)\n"
            "tk.planar_surface(s1)\n"),
}


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,base,expected", [
    ("fill", "closed", 2000), ("shell", "closed", 2016), ("fill_cut", "enclosed", -2000),
    ("curved_0", "half", 440 * math.pi), ("curved_1", "half", 360 * math.pi), ("curved_2", "half", 800 * math.pi),
    ("scoped", "two", None), ("unscoped", "two", None)])
def test_thicken_options(r, mode, base, expected):
    """fill_volume turns a closed knitted sheet into the 2000 mm3 solid it encloses (without it, a
    1 mm wall on each side, direction=2: 22 x 12 x 12 - 18 x 8 x 8; which side directions 0 and 1 take
    follows the knitted sheet's normals), and as a cut removes that volume from a block around it. A R10 half-cylinder sheet thickened 2 mm out (R10..12), in (R8..10) and both ways (R8..12).
    A sheet on two blocks merges with both, or only with block A when bodies=[A]."""
    call = {"fill": "1*mm,fill_volume=True", "shell": "1*mm,direction=2", "fill_cut": "1*mm,cut=True,fill_volume=True",
            "curved_0": "2*mm,direction=0", "curved_1": "2*mm,direction=1", "curved_2": "2*mm,direction=2",
            "scoped": "2*mm,bodies=[block_a()]", "unscoped": "2*mm"}[mode]
    r(based("tk", NEW_PART.format(name="tk") + "opened.append(tk)\n" + THICKEN_BASES[base], key=f"tk_{base}")
      + "v0=tk.mass['volume'] if tk.bodies() else 0.\n"
      "block_a=lambda: [b for b in tk.bodies() if b.GetBodyBox()[3] < 0][0]\n"
      f"f=tk.thicken(tk.bodies(False)[0],{call})\nadded=(tk.mass['volume']-v0)/mm**3")
    if expected is not None:
        assert r("added") == pytest.approx(expected, abs=1e-4)
    if mode == "fill":
        assert r("[v/mm for v in tk.bodies()[0].GetBodyBox()]") == pytest.approx([-10, -5, 0, 10, 5, 10], abs=1e-6)
    if base == "two":
        # scoped: A grows over the gap to x 15 and B stays a separate 15 x 20 x 10 block
        boxes = r("sorted([round(b.GetBodyBox()[0]/mm,6), round(b.GetBodyBox()[3]/mm,6), round(b.GetMassProperties(1)[3]/mm**3,4)] for b in tk.bodies())")
        if mode == "scoped":
            assert [b[:2] for b in boxes] == [[-20, 15], [5, 20]] and boxes[1][2] == pytest.approx(3000)
        else:
            assert len(boxes) == 1 and boxes[0][:2] == [-20, 20]
    assert r("tk.doc.ForceRebuild3(False)") is True


def _inside_r12_block_mm3():
    # cylinder R12 (axis Z) inside the 40 x 20 x 20 block: the circle clipped to |y| <= 10, 20 high
    cap = 144 * math.acos(10 / 12) - 10 * math.sqrt(44)
    return 20 * (144 * math.pi - 2 * cap)


@pytest.mark.shared_doc
@pytest.mark.parametrize("flip", [False, True])
def test_surface_cut_curved(r, flip):
    """A R12 cylindrical sheet (axis Z, beyond the block both ways) cuts a 40 x 20 x 20 block: by
    default the outside stays, as two separate pieces; reversed, the inside stays as one piece."""
    r(based("sc", NEW_PART.format(name="sc") + "opened.append(sc)\n"
            "with sc.sketch(sc.planes.front) as s0:\n    s0.rect((0,0),40*mm,20*mm)\nsc.extrude(s0,20*mm)\n"
            "pm5=sc.offset_plane(sc.planes.front,-5*mm)\nv0=sc.mass['volume']\n")
      + "with sc.sketch(pm5) as s:\n    s.circle((0,0),12*mm)\ntool=sc.surface_extrude(s,30*mm)\n"
      f"f=sc.surface_cut(tool,reverse={flip!r})")
    inside = _inside_r12_block_mm3()
    assert r("sc.mass['volume']/mm**3") == pytest.approx(inside if flip else 16000 - inside, abs=1e-4)
    assert r("len(sc.bodies())") == (1 if flip else 2)
    assert r("sc.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
@pytest.mark.parametrize("flip,pieces", [(False, [4000, 4000]), (True, [2000, 2000, 4000])])
def test_surface_cut_square_wave(r, flip, pieces):
    """A square-wave sheet (x -15, -5, 5, 15 mm, beyond the block in y and z) cuts the 40 x 20 x 20
    block into five strips that alternate sides: one side keeps the 5, 10 and 5 mm strips (2000, 4000,
    2000 mm3), the other - kept by default - the two 10 mm strips (4000 each); reverse swaps them."""
    r(based("sc", NEW_PART.format(name="sc") + "opened.append(sc)\n"
            "with sc.sketch(sc.planes.front) as s0:\n    s0.rect((0,0),40*mm,20*mm)\nsc.extrude(s0,20*mm)\n"
            "pm5=sc.offset_plane(sc.planes.front,-5*mm)\nv0=sc.mass['volume']\n")
      + "with sc.sketch(pm5) as s:\n"
      "    pts=[(-15,-15),(-15,15),(-5,15),(-5,-15),(5,-15),(5,15),(15,15),(15,-15)]\n"
      "    for (x0,y0),(x1,y1) in zip(pts,pts[1:]):\n        s.line((x0*mm,y0*mm),(x1*mm,y1*mm))\n"
      "tool=sc.surface_extrude(s,30*mm)\n"
      f"f=sc.surface_cut(tool,reverse={flip!r})\n"
      "vols=sorted(b.GetMassProperties(1)[3]/mm**3 for b in sc.bodies())")
    assert r("vols") == pytest.approx(pieces, abs=1e-6)
    assert r("sc.doc.ForceRebuild3(False)") is True


# --- linear and circular pattern directions, skips, symmetric (F15, F16) -----------------------------

PATTERN_PLATE = (NEW_PART.format(name="pp") + "opened.append(pp)\n"
                 "with pp.sketch(pp.planes.front) as s0:\n    s0.rect((0,0),100*mm,100*mm)\npp.extrude(s0,5*mm)\n"
                 "with pp.sketch(pp.faces.normal(Z).largest()) as s1:\n    s1.circle((0,0),3*mm)\npp.cut(s1)\n"
                 "with pp.sketch(pp.faces.normal(Z).largest()) as s2:\n    s2.circle((20*mm,0),2*mm)\nseed_name=pp.cut(s2).Name\n"
                 "with pp.sketch(pp.faces.normal(Z).largest()) as s3:\n    s3.circle((-5*mm,10*mm),2*mm)\nlin_name=pp.cut(s3).Name\n"
                 "seed=lambda: pp.feature(seed_name)\nlin_seed=lambda: pp.feature(lin_name)\n"
                 "axis=lambda: pp.faces.cylindrical().radius(3*mm)[0]\n"
                 "def along(i):\n"
                 "    return next(e for e in pp.edges if e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[3+i])-1)<1e-9\n"
                 "                and abs(e.GetCurve().LineParams[2])<1e-9)\n"
                 "def holes(r=2*mm):\n"
                 "    return sorted({(round(f.GetSurface().CylinderParams[0]/mm,3), round(f.GetSurface().CylinderParams[1]/mm,3))\n"
                 "                   for f in pp.faces.cylindrical().radius(r)})\n"
                 "def angles():\n"
                 "    return sorted(round(math.degrees(math.atan2(y,x)),3) for x,y in holes() if abs(math.hypot(x,y)-20)<1e-3)\n"
                 "def grid():   # linear instances relative to their seed at (-5, 10)\n"
                 "    return [(round(x+5,3),round(y-10,3)) for x,y in holes() if (x,y)!=(20.0,0.0)]\n"
                 "def drop(f):\n"
                 "    pp.doc.ClearSelection2(True); f.Select2(False,0); pp.doc.Extension.DeleteSelection2(0)\n")


@pytest.mark.shared_doc
def test_linear_pattern_directions(r):
    """A 3 x 2 grid (20 mm along X, 30 mm along Y) of the R2 hole at (-5, 10): reverse flips the X
    offsets, reverse2 the Y offsets, independently."""
    r(based("pp", PATTERN_PLATE) + "grids={}\n"
      "for rv in (False,True):\n    for rv2 in (False,True):\n"
      "        f=pp.linear_pattern(lin_seed(),along(0),3,20*mm,reverse=rv,direction2=along(1),count2=2,spacing2=30*mm,reverse2=rv2)\n"
      "        grids[(rv,rv2)]=grid()\n        drop(f)\n"
      "grids=[grids[k] for k in sorted(grids)]")
    grids = r("grids")
    base = sorted(map(tuple, grids[0]))
    xs, ys = sorted({x for x, _ in base}), sorted({y for _, y in base})
    sx, sy = (1 if xs[-1] > 0 else -1), (1 if ys[-1] > 0 else -1)
    assert base == sorted((sx * 20 * i, sy * 30 * j) for i in range(3) for j in range(2))
    for (rv, rv2), grid in zip([(False, True), (True, False), (True, True)], grids[1:]):
        fx, fy = (-sx if rv else sx), (-sy if rv2 else sy)
        assert sorted(map(tuple, grid)) == sorted((fx * 20 * i, fy * 30 * j) for i in range(3) for j in range(2)), (rv, rv2)


@pytest.mark.shared_doc
@pytest.mark.parametrize("skip,missing", [([(1, 0)], [(1, 0)]), ([(2, 1)], [(2, 1)]), ([(0, 1)], [(0, 1)]),
                                          ([3], [(1, 1)]), ([(1, 0), (2, 1)], [(1, 0), (2, 1)])])
def test_linear_pattern_skip_pairs(r, skip, missing):
    """Skipped instances of the 3 x 2 grid by (i, j) pair or native index i * 2 + j: exactly those
    holes are missing, compared with the full grid; the native array reads back the indices."""
    r(based("pp", PATTERN_PLATE) +
      "f=pp.linear_pattern(lin_seed(),along(0),3,20*mm,direction2=along(1),count2=2,spacing2=30*mm)\nfull=grid()\ndrop(f)\n"
      f"f=pp.linear_pattern(lin_seed(),along(0),3,20*mm,direction2=along(1),count2=2,spacing2=30*mm,skip={skip!r})\n"
      "kept=grid()\nstored=sorted(f.GetDefinition().SkippedItemArray)")
    full = [tuple(p) for p in r("full")]
    kept = [tuple(p) for p in r("kept")]
    sx = 1 if max(x for x, _ in full) > 0 else -1
    sy = 1 if max(y for _, y in full) > 0 else -1
    gone = sorted(set(full) - set(kept))
    assert gone == sorted((sx * 20 * i, sy * 30 * j) for i, j in missing)
    assert r("stored") == sorted(i * 2 + j for i, j in missing)


@pytest.mark.shared_doc
@pytest.mark.parametrize("mode,expected", [
    ("plain", [0, 60, 120]), ("reverse", [-120, -60, 0]),
    ("dir2_equal", [-90, -45, 0, 60, 120]), ("dir2_incremental", [-60, -30, 0, 60, 120]),
    ("symmetric", [-120, -60, 0, 60, 120]), ("skip", [0, 60]), ("dir2_skip", [-90, -45, 0, 120])])
def test_circular_pattern_directions(r, mode, expected):
    """3 instances 60 degrees apart (incremental) of the R2 hole at R20 about the centre hole; hole
    angles in degrees. A second direction of 3 instances with the seed over 90 degrees (equal) or
    30 degrees apart (incremental: the count includes the seed here too), a symmetric mirror of the
    first direction, and skipped first-direction instances."""
    call = {"plain": "", "reverse": ",reverse=True", "dir2_equal": ",count2=3,angle2=math.pi/2",
            "dir2_incremental": ",count2=3,angle2=math.pi/6,equal_spacing2=False", "symmetric": ",symmetric=True",
            "skip": ",skip=[2]", "dir2_skip": ",count2=3,angle2=math.pi/2,skip=[1]"}[mode]
    r(based("pp", PATTERN_PLATE) +
      f"f=pp.circular_pattern(seed(),axis(),3,math.pi/3,equal_spacing=False{call})\nang=angles()")
    assert r("ang") == pytest.approx(expected, abs=1e-2)
    assert r("pp.doc.ForceRebuild3(False)") is True


# --- fillet profiles: asymmetric, conic, curvature continuous (F07) ---------------------------------

FILLET_BLOCK = (NEW_PART.format(name="fb") + "opened.append(fb)\n"
                "with fb.sketch(fb.planes.front) as s0:\n    s0.rect((0,0),20*mm,30*mm)\nfb.extrude(s0,20*mm)\n"
                "corner=lambda: next(e for e in fb.edges.parallel(Z)\n"
                "                    if e.GetCurve().LineParams[0]>9*mm and e.GetCurve().LineParams[1]>14*mm)\n"
                "side=lambda n: fb.faces.normal(n).largest()\n"
                "def ends(f):   # where the fillet meets the side faces, at z = 0 (mm)\n"
                "    return sorted({(round(v.GetPoint()[0]/mm,4),round(v.GetPoint()[1]/mm,4)) for x in f.GetFaces()\n"
                "                   for e in x.GetEdges() for v in (e.GetStartVertex(),e.GetEndVertex())\n"
                "                   if v is not None and abs(v.GetPoint()[2])<1e-9})\n"
                "def curvature(f, p):   # largest principal curvature of the fillet face nearest p (1/m)\n"
                "    s=f.GetFaces()[0].GetSurface(); q=s.GetClosestPointOn(*p); ev=s.EvaluateAtPoint(q[0],q[1],q[2])\n"
                "    return max(abs(ev[9]),abs(ev[10]))\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("call,removed,rel,ends", [
    ("3*mm", (1 - math.pi / 4) * 9, 1e-6, [(7, 15), (10, 12)]),
    ("3*mm,distance2=5*mm,distance2_face=side(Y)", (1 - math.pi / 4) * 15, 1e-3, [(5, 15), (10, 12)]),
    ("3*mm,distance2=5*mm,distance2_face=side(X)", (1 - math.pi / 4) * 15, 1e-3, [(7, 15), (10, 10)]),
    ("3*mm,conic_rho=.5", 1.5, 1e-2, [(7, 15), (10, 12)]),
    ("3*mm,distance2=5*mm,distance2_face=side(Y),conic_rho=.5", 2.5, 1e-3, [(5, 15), (10, 12)]),
    ("3*mm,conic_radius=2*mm", 1.4299, 1e-2, [(7, 15), (10, 12)]),
])
def test_fillet_profiles(r, call, removed, rel, ends):
    """Fillet of the 20 mm vertical corner edge at (10, 15) of a 20 x 30 x 20 block: the section
    area removed (mm2) and where the fillet meets the side faces. Circular r: (1 - pi/4) r^2;
    asymmetric (elliptical) 3 / 5 mm: (1 - pi/4) 3 * 5, the 5 mm on distance2_face; a conic
    with rho 0.5 is a parabola, a third of the corner triangle; a conic radius of 2 mm at the
    shoulder is the rational quadratic of weight 1.0607 (rho 0.515), 1.4299 mm2 by integration.
    SOLIDWORKS approximates the symmetric conics within 0.5 %."""
    r(based("fb", FILLET_BLOCK) + f"v0=fb.mass['volume']\nf=fb.fillet(corner(),{call})\n"
      "removed=(v0-fb.mass['volume'])/mm**3/20\nat=ends(f)\nd=f.GetDefinition()\n"
      "data=[d.AsymmetricFillet,d.DefaultDistance/mm,d.ConicTypeForCrossSectionProfile,d.DefaultConicRhoOrRadius]")
    assert r("removed") == pytest.approx(removed, rel=rel)
    assert [tuple(p) for p in r("at")] == [tuple(map(float, p)) for p in ends]
    asym, dist, conic, rho = r("data")
    assert asym == ("distance2" in call)
    assert conic == (1 if "conic_rho" in call else 2 if "conic_radius" in call else 0)
    assert rho == pytest.approx(.5 if "conic_rho" in call else .002 if "conic_radius" in call else 0)
    assert r("fb.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
def test_fillet_curvature_continuous(r):
    """Curvature continuous meets the side faces where the circular fillet does (3 mm from the
    corner) but with zero curvature there; the circular one has 1/3 mm all over."""
    r(based("fb", FILLET_BLOCK) +
      "out={}\nfor cc in (False,True):\n"
      "    f=fb.fillet(corner(),3*mm,curvature_continuous=cc)\n"
      "    out[cc]=(ends(f),curvature(f,(10*mm,12*mm,10*mm)),f.GetDefinition().CurvatureContinuous)\n"
      "    fb.doc.ClearSelection2(True); f.Select2(False,0); fb.doc.Extension.DeleteSelection2(0)\n"
      "out=[out[False],out[True]]")
    (circ_at, circ_k, circ_flag), (cc_at, cc_k, cc_flag) = r("out")
    assert circ_at == cc_at == [[7.0, 15.0], [10.0, 12.0]]
    assert circ_k == pytest.approx(1 / .003, rel=1e-6)
    assert cc_k < 1 and (circ_flag, cc_flag) == (False, True)


@pytest.mark.shared_doc
def test_fillet_distance2_face_mixed(r):
    """distance2_face must border every edge on the same side: the +Y face is the first face of
    the edge at (10, 15) and the second of the one at (-10, 15) - refused; native per-edge
    arrays would drop distance2."""
    r(based("fb", FILLET_BLOCK) +
      "other=next(e for e in fb.edges.parallel(Z) if e.GetCurve().LineParams[0]<-9*mm and e.GetCurve().LineParams[1]>14*mm)\n"
      "order=[[round(c,3) for c in x.Normal] for e in (corner(),other) for x in e.GetTwoAdjacentFaces2()]\n"
      "try:\n    fb.fillet([corner(),other],3*mm,distance2=5*mm,distance2_face=side(Y))\n    msg=None\n"
      "except ValueError as e:\n    msg=str(e)\n"
      "n=len(fb.features())")
    order = r("order")
    assert [tuple(o) for o in order] == [(0, 1, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0)]
    assert "separately" in r("msg")
    assert r("n") == r("len(fb.features())")


# --- fill surface: per-edge continuity, constraint curves, merge into a solid (U05) ------------------

FILL_STADIUM = (NEW_PART.format(name="fs") + "opened.append(fs)\n"
                "from swpy import geometry as geo\n"
                "with fs.sketch(fs.planes.front) as s0:\n"
                "    s0.arc((10*mm,0),(10*mm,-10*mm),(10*mm,10*mm))\n    s0.line((10*mm,10*mm),(-10*mm,10*mm))\n"
                "    s0.arc((-10*mm,0),(-10*mm,10*mm),(-10*mm,-10*mm))\n    s0.line((-10*mm,-10*mm),(10*mm,-10*mm))\n"
                "fs.surface_extrude(s0,20*mm)\n"
                "MIDS=[(20*mm,0,20*mm,1,0),(0,10*mm,20*mm,0,1),(-20*mm,0,20*mm,-1,0),(0,-10*mm,20*mm,0,-1)]\n"
                "def rim():   # +X arc, +Y line, -X arc, -Y line\n"
                "    def angle(e):\n"
                "        c=e.GetCurve(); ok,lo,hi,_,_=c.GetEndParams(0.,0.,False,False); p=geo.curve_point(c,(lo+hi)/2)\n"
                "        return math.atan2(p[1],p[0])%(2*math.pi)\n"
                "    return sorted((e for e in fs.bodies(False)[0].GetEdges()\n"
                "                   if all(abs(v.GetPoint()[2]-20*mm)<1e-9 for v in (e.GetStartVertex(),e.GetEndVertex()))),key=angle)\n"
                "def meets(f):   # |fill normal . wall normal| at the four edge midpoints, 1 = tangent\n"
                "    sf=f.GetFaces()[0].GetSurface(); out=[]\n"
                "    for x,y,z,nx,ny in MIDS:\n"
                "        q=sf.GetClosestPointOn(x,y,z); n=geo.surface_normal(sf,q[3],q[4])\n"
                "        out.append((math.dist((x,y,z),q[:3]),abs(n[0]*nx+n[1]*ny)))\n"
                "    return out\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("continuity,tangent", [
    ("'contact'", []), ("'tangent'", [0, 1, 2, 3]),
    ("['tangent','contact','contact','contact']", [0]), ("['contact','tangent','contact','contact']", [1])])
def test_fill_surface_per_edge_continuity(r, continuity, tangent):
    """Fill of the open top of a stadium-shaped wall (two R10 arcs, two 20 mm lines, 20 mm high):
    the fill meets the walls tangentially (normals parallel) exactly on the edges given
    'tangent', in rim order; a contact fill is the flat 714 mm2 stadium."""
    r(based("fs", FILL_STADIUM) + f"f=fs.fill_surface(rim(),continuity={continuity})\nm=meets(f)\n"
      "area=sum(x.GetArea() for x in f.GetFaces())/mm**2\ntop=f.GetFaces()[0].GetSurface().GetClosestPointOn(0,0,1)[2]/mm")
    meets = r("m")
    assert max(d for d, _ in meets) < 1e-6
    for i, (_, dot) in enumerate(meets):
        if i in tangent:
            assert dot > .9999, i
        elif len(tangent) == 1 and i == (tangent[0] + 2) % 4:
            assert dot < .7, i     # the opposite contact edge; its neighbours are pulled along
        elif not tangent:
            assert dot == pytest.approx(0, abs=1e-9)
    if not tangent:
        assert r("area") == pytest.approx(400 + 100 * math.pi) and r("top") == pytest.approx(20)
    else:
        assert r("top") > 23


@pytest.mark.shared_doc
def test_fill_surface_constraint_curve(r):
    """A contact fill constrained by a 10 mm sketch line 5 mm above the rim passes through it."""
    r(based("fs", FILL_STADIUM) + "pl=fs.offset_plane(fs.planes.front,25*mm)\n"
      "with fs.sketch(pl) as c:\n    c.line((-5*mm,0),(5*mm,0))\n"
      "f=fs.fill_surface(rim(),constraints=[c])\nsf=f.GetFaces()[0].GetSurface()\n"
      "gap=max(math.dist(p,sf.GetClosestPointOn(*p)[:3]) for p in ((-5*mm,0,25*mm),(0,0,25*mm),(5*mm,0,25*mm)))\n"
      "edge_gap=max(d for d,_ in meets(f))")
    assert r("gap") < 1e-6 and r("edge_gap") < 1e-6


@pytest.mark.shared_doc
@pytest.mark.parametrize("solid", [False, True])
def test_fill_surface_merge_solid(r, solid):
    """Fill the open top of a closed-bottom 20 x 30 x 20 box shell: merge knits it into the shell
    (one sheet body, 6 faces); with solid=True the closed shell becomes the 12000 mm3 block."""
    r(based("fb", NEW_PART.format(name="fb") + "opened.append(fb)\n"
            "with fb.sketch(fb.planes.front) as s0:\n    s0.rect((0,0),20*mm,30*mm)\nfb.surface_extrude(s0,20*mm)\n"
            "with fb.sketch(fb.planes.front) as s1:\n    s1.rect((0,0),20*mm,30*mm)\nfb.planar_surface(s1)\n"
            "fb.knit(fb.bodies(False))\n", key="fill_box") +
      "top=[e for e in fb.bodies(False)[0].GetEdges()\n"
      "     if all(abs(v.GetPoint()[2]-20*mm)<1e-9 for v in (e.GetStartVertex(),e.GetEndVertex()))]\n"
      f"f=fb.fill_surface(top,merge=True,solid={solid})\n"
      "sheets=[len(b.GetFaces()) for b in fb.bodies(False)]\nsolids=[len(b.GetFaces()) for b in fb.bodies()]\n"
      "vol=fb.mass['volume']/mm**3 if solids else 0")
    if solid:
        assert r("sheets") == [] and r("solids") == [6] and r("vol") == pytest.approx(12000)
    else:
        assert r("sheets") == [6] and r("solids") == []


# --- ruled surface tapered / perpendicular to a reference vector (U11) ------------------------------

RULED_BLOCK = (NEW_PART.format(name="rs") + "opened.append(rs)\n"
               "with rs.sketch(rs.planes.front) as s0:\n    s0.rect((0,0),20*mm,30*mm)\nrs.extrude(s0,20*mm)\n"
               "def line(axis, y=None, x=None):\n"
               "    return next(e for e in rs.bodies()[0].GetEdges() if e.GetCurve().IsLine()\n"
               "                and abs(abs(e.GetCurve().LineParams[3+axis])-1)<1e-9 and abs(e.GetCurve().LineParams[2]-20*mm)<1e-9\n"
               "                and (y is None or abs(e.GetCurve().LineParams[1]-y)<1e-9) and (x is None or abs(e.GetCurve().LineParams[0]-x)<1e-9))\n"
               "top_edge=lambda: line(0,y=15*mm)\nside_edge=lambda: line(1,x=10*mm)\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("args,box", [
    ("mode='tapered',reference=rs.planes.top,angle=0.", [15, 25, 20, 20]),
    ("mode='tapered',reference=rs.planes.top,angle=math.radians(30)", [15, 15 + 10 * math.cos(math.radians(30)), 15, 20]),
    ("mode='tapered',reference=rs.planes.top,angle=math.pi/2", [15, 15, 10, 20]),
    ("mode='tapered',reference=rs.planes.top,angle=math.radians(150)", [15 - 10 * math.cos(math.radians(30)), 15, 15, 20]),
    ("mode='tapered',reference=side_edge(),angle=math.radians(30)", [15, 15 + 10 * math.cos(math.radians(30)), 15, 20]),
    ("mode='tapered',reference=rs.planes.front,angle=math.radians(30)", [15, 20, 20, 20 + 10 * math.cos(math.radians(30))]),
    ("mode='perpendicular',reference=rs.planes.top", [15, 15, 20, 30]),
    ("mode='perpendicular',reference=rs.planes.top,reverse=True", [15, 15, 10, 20]),
    ("mode='perpendicular',reference=rs.planes.front", [5, 15, 20, 20]),
])
def test_ruled_surface_reference_vector(r, args, box):
    """10 mm ruled sheet from the 20 mm top edge (y = 15, z = 20) of a 20 x 30 x 20 block; Y/Z extent
    of the sheet (mm). Tapered rulings make the angle with the reference vector (top plane / side edge:
    +Y, front plane: +Z), turning towards -Z resp. +Y; perpendicular rulings are normal to it."""
    r(based("rs", RULED_BLOCK) + f"f=rs.ruled_surface(top_edge(),10*mm,{args})\n"
      "b=rs.bodies(False)[0].GetBodyBox()\nyz=[b[1]/mm,b[4]/mm,b[2]/mm,b[5]/mm]\n"
      "area=sum(x.GetArea() for x in f.GetFaces())/mm**2\nangle=f.GetDefinition().Angle")
    assert r("yz") == pytest.approx(box, abs=1e-6)
    assert r("area") == pytest.approx(200)
    if "tapered" in args:
        assert r("angle") == pytest.approx(eval(args.split("angle=")[1], {"math": math}))


# --- base flange: flat-pattern lengths from K-factor, allowance, deduction; open symmetric reverse (D10)

@pytest.mark.parametrize("args,flat_y,box", [
    ("k_factor=0.", 15 + 25 + math.pi / 2 * 3, [0, 0, 0, 20, 30, 40]),
    ("k_factor=.4", 15 + 25 + math.pi / 2 * (3 + .4 * 2), [0, 0, 0, 20, 30, 40]),
    ("k_factor=1.", 15 + 25 + math.pi / 2 * 5, [0, 0, 0, 20, 30, 40]),
    ("bend_allowance=6*mm", 15 + 25 + 6, [0, 0, 0, 20, 30, 40]),
    ("bend_deduction=3*mm", 20 + 30 - 3, [0, 0, 0, 20, 30, 40]),
    ("k_factor=0.,reverse_thickness=True", 17 + 27 + math.pi / 2 * 3, [0, -2, 0, 22, 30, 40]),
    ("k_factor=.5,symmetric=True", 16 + 26 + math.pi / 2 * 4, [0, -1, 0, 21, 30, 40]),
    ("k_factor=.5,symmetric=True,reverse=True", 16 + 26 + math.pi / 2 * 4, [0, -1, -40, 21, 30, 0]),
])
@pytest.mark.shared_doc
def test_open_base_flange_flat_pattern(r, args, flat_y, box):
    """Open L (20 mm along X, then 30 mm along Y), 2 mm thick, R3 inner bend, 40 mm deep. Folded
    box, and the length of the unsuppressed Flat-Pattern along Y: the two flat legs (outer
    lengths minus R + T = 5 mm when the sketch is the outer mould line; minus R with
    reverse_thickness, where it is the inner one; minus R + T/2 symmetric) plus the bend allowance
    pi/2 (R + K T) or the given allowance; with a deduction the outer lengths minus it."""
    r(based("ofl", NEW_PART.format(name="ofl") + "opened.append(ofl)\n") +
      "with ofl.sketch(ofl.planes.front) as s:\n    s.line((0,0),(20*mm,0))\n    s.line((20*mm,0),(20*mm,30*mm))\n"
      f"f=ofl.base_flange(s,2*mm,3*mm,depth=40*mm,{args})\n"
      "folded=[x/mm for x in ofl.bodies()[0].GetBodyBox()]\n"
      "fp=next(x for x in ofl.features() if x.GetTypeName2()=='FlatPattern')\n"
      "fp.SetSuppression2(1,2,None)\nofl.doc.ForceRebuild3(False)\n"
      "b=ofl.bodies()[0].GetBodyBox()\nflat=(b[4]-b[1])/mm\n"
      "fp.SetSuppression2(0,2,None)\nofl.doc.ForceRebuild3(False)")
    assert r("folded") == pytest.approx(box, abs=1e-6)
    assert r("flat") == pytest.approx(flat_y, abs=1e-6)


# --- modify_feature: refused commits, other feature data, configurations, assembly context (D12) ----

MODIFY_BLOCK = (NEW_PART.format(name="mf") + "opened.append(mf)\n"
                "with mf.sketch(mf.planes.front) as s0:\n    s0.rect((0,0),20*mm,30*mm)\next_name=mf.extrude(s0,10*mm).Name\n"
                "fil_name=mf.fillet(mf.edges.parallel(Z),2*mm).Name\n"
                "vol=lambda: mf.mass['volume']/mm**3\n")
CORNERS = lambda r, h: (1 - math.pi / 4) * r * r * h * 4


@pytest.mark.shared_doc
@pytest.mark.parametrize("edit", ["ext:SetDepth(True,0.)", "ext:SetDepth(True,-5*mm)", "fil:DefaultRadius=50*mm"])
def test_modify_feature_refused(r, edit):
    """SOLIDWORKS refuses a zero or negative depth and a fillet larger than the block
    (ModifyDefinition False); a refused fillet left the model without it until a rebuild.
    modify_feature raises, the model keeps its geometry, and the next edit works."""
    which, change = edit.split(":")
    call = f"lambda d: d.{change}" if "(" in change else f"lambda d: setattr(d,{change.split('=')[0]!r},{change.split('=')[1]})"
    r(based("mf", MODIFY_BLOCK) +
      f"try:\n    mf.modify_feature({which}_name,{call})\n    msg=None\nexcept FeatureError as e:\n    msg=str(e)\n"
      "after=vol()\nerr=mf.feature(fil_name).GetErrorCode2(False)[0]\n"
      "mf.modify_feature(fil_name,lambda d: setattr(d,'DefaultRadius',3*mm))\nr3=vol()\n"
      "mf.modify_feature(ext_name,lambda d: d.SetDepth(True,20*mm))\nd20=vol()\n"
      "mf.modify_feature(fil_name,lambda d: setattr(d,'DefaultRadius',2*mm))\n"
      "mf.modify_feature(ext_name,lambda d: d.SetDepth(True,10*mm))")
    assert "refused" in r("msg")
    assert r("after") == pytest.approx(6000 - CORNERS(2, 10)) and r("err") == 0
    assert r("r3") == pytest.approx(6000 - CORNERS(3, 10))
    assert r("d20") == pytest.approx(12000 - CORNERS(3, 20))


@pytest.mark.shared_doc
def test_modify_feature_data_types(r):
    """Shell thickness (open top of a 20 x 30 x 20 block: 12000 - (20-2t)(30-2t)(20-t)) and linear
    pattern count (R2 holes through 10 mm) changed through their feature data."""
    r(based("mt", NEW_PART.format(name="mt") + "opened.append(mt)\n"
            "with mt.sketch(mt.planes.front) as s0:\n    s0.rect((0,0),20*mm,30*mm)\nmt.extrude(s0,20*mm)\n") +
      "sh=mt.shell(mt.faces.normal(Z).largest(),1*mm)\nv1=mt.mass['volume']/mm**3\n"
      "mt.modify_feature(sh,lambda d: setattr(d,'Thickness',2*mm))\nv2=mt.mass['volume']/mm**3\n"
      "mt.doc.ClearSelection2(True); sh.Select2(False,0); mt.doc.Extension.DeleteSelection2(0)\n"
      "with mt.sketch(mt.faces.normal(Z).largest()) as s1:\n    s1.circle((-5*mm,0),2*mm)\nhole=mt.cut(s1,10*mm)\n"
      "edge=next(e for e in mt.edges if e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[4])-1)<1e-9)\n"
      "pat=mt.linear_pattern(hole,edge,2,6*mm)\nh2=mt.mass['volume']/mm**3\n"
      "mt.modify_feature(pat,lambda d: setattr(d,'D1TotalInstances',3))\nh3=mt.mass['volume']/mm**3\n"
      "n=len(mt.faces.cylindrical().radius(2*mm))")
    assert r("v1") == pytest.approx(12000 - 18 * 28 * 19)
    assert r("v2") == pytest.approx(12000 - 16 * 26 * 18)
    hole = math.pi * 4 * 10
    assert r("h2") == pytest.approx(12000 - 2 * hole) and r("h3") == pytest.approx(12000 - 3 * hole)
    assert r("n") == 3


def test_modify_feature_all_configurations(r):
    """A feature-data edit made in one configuration changes every configuration (native scope);
    per-configuration values go through dims.set(configurations=...)."""
    r(NEW_PART.format(name="cfgmod") + "opened.append(cfgmod)\n"
      "with cfgmod.sketch(cfgmod.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "f=cfgmod.extrude(s,10*mm)\nfname=f.Name\norig=cfgmod.active_configuration\n"
      "cfgmod.add_configuration('Alt',activate=False)\n"
      "cfgmod.modify_feature(fname,lambda d: d.SetDepth(True,20*mm))\nvolumes=[]\n"
      "for cfg in (orig,'Alt',orig):\n"
      "    cfgmod.activate_configuration(cfg)\n    cfgmod.rebuild(force=True)\n    volumes.append(cfgmod.mass['volume']/mm**3)")
    assert r("volumes") == pytest.approx([12000, 12000, 12000])


def test_modify_feature_component(r):
    """In an assembly the part feature is edited through its component (selection access in the
    component's context); the component body and the part change."""
    r(NEW_PART.format(name="modpart") + "opened.append(modpart)\n"
      "with modpart.sketch(modpart.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "fname=modpart.extrude(s,10*mm).Name\npath=modpart.save(os.path.join(out,'modpart.SLDPRT'))\n"
      "opened.remove(modpart)\nsw.CloseDoc(modpart.title)\n"
      "tpl=sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)\n"
      "modasm=Model(sw.NewDocument(tpl,0,0,0))\nopened.append(modasm)\ncomp=modasm.add_component(path)\n"
      "def body_volume():\n    b=comp.GetBodies3(0,None)\n    b=b[0] if isinstance(b,tuple) else b\n"
      "    return sum(x.GetMassProperties(1)[3] for x in b)/mm**3\n"
      "v0=body_volume()\nmodasm.modify_feature(fname,lambda d: d.SetDepth(True,30*mm),component=comp)\n"
      "modasm.doc.EditRebuild3()\nv1=body_volume()\n"
      "part_depth=comp.GetModelDoc2().FeatureByName(fname).GetDefinition().GetDepth(True)/mm")
    assert r("v0") == pytest.approx(6000)
    assert r("v1") == pytest.approx(18000)
    assert r("part_depth") == pytest.approx(30)


# --- sketch dimensions: angular, over-defining, configurations (S08); trims on any plane (S11) -------

@pytest.mark.shared_doc
def test_sketch_dimension_angle_and_overdefined(r):
    """An auto dimension between two lines is an angle (45 degrees drives the second line); a
    driving dimension on a line already dimensioned is refused and removed (SOLIDWORKS would add
    it driven), driven=True measures it."""
    r(based("sd", NEW_PART.format(name="sd") + "opened.append(sd)\n") +
      "def angle(a,b):\n"
      "    def d(seg):\n        l=seg.as_('ISketchLine'); p,q=l.GetStartPoint2(),l.GetEndPoint2(); return (q.X-p.X,q.Y-p.Y)\n"
      "    u,v=d(a),d(b)\n    return math.degrees(math.acos(abs(u[0]*v[0]+u[1]*v[1])/math.hypot(*u)/math.hypot(*v)))\n"
      "with sd.sketch(sd.planes.top) as s:\n"
      "    l1=s.line((0,0),(20*mm,0))\n    l2=s.line((0,0),(20*mm,10*mm))\n"
      "    a=s.dimension([l1,l2],(15*mm,3*mm),value=math.radians(45))\n"
      "    measured=angle(l1,l2)\n    a_type=a.GetType()\n"
      "    d1=s.dimension(l1,(10*mm,-5*mm),kind='horizontal',value=25*mm)\n"
      "    try:\n        s.dimension(l1,(10*mm,-10*mm),kind='horizontal',value=30*mm)\n        msg=None\n"
      "    except FeatureError as e:\n        msg=str(e)\n"
      "    ln=l1.as_('ISketchLine'); length=abs(ln.GetEndPoint2().X-ln.GetStartPoint2().X)/mm\n"
      "    d3=s.dimension(l1,(10*mm,-15*mm),kind='horizontal',driven=True)\n"
      "    driven=(d3.DrivenState,d3.SystemValue/mm)\n"
      "sk=sd.features()[-1]\nvalues=[]\nd=sk.GetFirstDisplayDimension()\n"
      "while d is not None:\n    values.append(d.GetDimension2(0).DrivenState)\n    d=sk.GetNextDisplayDimension(d)")
    assert r("measured") == pytest.approx(45) and r("a_type") == 1
    assert "over-define" in r("msg") and r("length") == pytest.approx(25)   # horizontal extent kept
    assert r("driven") == pytest.approx([1, 25])
    assert sorted(r("values")) == [1, 2, 2]        # angle and length driving, one driven: nothing left behind


@pytest.mark.shared_doc
@pytest.mark.parametrize("scope,expected", [(None, [25, 10, 10]), ("'all'", [25, 25, 25]), ("['Alt']", [10, 25, 10])])
def test_sketch_dimension_configurations(r, scope, expected):
    """A 10 mm line dimensioned to 25 mm: the value goes to the active configuration, every
    configuration, or only the named ones (the others keep the drawn 10 mm)."""
    r(based("sc", NEW_PART.format(name="sc") + "opened.append(sc)\norig=sc.active_configuration\n"
            "sc.add_configuration('Alt',activate=False)\nsc.add_configuration('Alt2',activate=False)\n") +
      f"with sc.sketch(sc.planes.right) as s:\n    l=s.line((0,0),(10*mm,0))\n"
      f"    d=s.dimension(l,(5*mm,5*mm),kind='horizontal',value=25*mm,configurations={scope})\n    name=d.FullName\n"
      "v=sc.dims.get_values(name,configurations='all')\nvalues=[v[orig]/mm,v['Alt']/mm,v['Alt2']/mm]")
    assert r("values") == pytest.approx(expected)


@pytest.mark.shared_doc
@pytest.mark.parametrize("plane", ["front", "top", "right"])
def test_sketch_trim_on_planes(r, plane):
    """R10 circle crossed by a 40 mm line: trimming the upper half of the circle leaves a
    semicircle (10 pi), trimming the line outside it leaves 30 mm; extend and split at sketch
    points. The same on every plane (SketchTrim, SketchExtend and SplitOpenSegment take sketch
    coordinates). A point off any segment, or on another segment, is refused unchanged."""
    r(based("tp", NEW_PART.format(name="tp") + "opened.append(tp)\n") +
      "segs=lambda s: sorted((x.GetType(),round(x.GetLength()/mm,6)) for x in s.segments)\nmsgs=[]\n"
      f"with tp.sketch(tp.planes.{plane}) as s:\n"
      "    c=s.circle((0,0),10*mm)\n    l=s.line((-20*mm,0),(20*mm,0))\n"
      "    s.trim(c,(0,10*mm))\n    after_circle=segs(s)\n"
      "    s.trim(next(x for x in s.segments if x.GetType()==0),(15*mm,0))\n    after_line=segs(s)\n"
      "    for seg,at in ((next(x for x in s.segments if x.GetType()==1),(30*mm,30*mm)),\n"
      "                   (next(x for x in s.segments if x.GetType()==0),(0,-10*mm))):\n"
      "        try:\n            s.trim(seg,at)\n        except FeatureError as e:\n            msgs.append(str(e))\n"
      "    unchanged=segs(s)\n"
      f"with tp.sketch(tp.planes.{plane}) as s:\n"
      "    a=s.line((0,0),(10*mm,0))\n    s.line((20*mm,-5*mm),(20*mm,5*mm))\n    s.extend(a,(8*mm,0))\n    extended=segs(s)\n"
      f"with tp.sketch(tp.planes.{plane}) as s:\n"
      "    a=s.line((0,0),(30*mm,0))\n    s.split(a,(10*mm,0))\n    split=segs(s)")
    semi = round(10 * math.pi, 6)
    assert r("after_circle") == [[0, 40], [1, semi]]
    assert r("after_line") == [[0, 30], [1, semi]]
    assert len(r("msgs")) == 2 and r("unchanged") == [[0, 30], [1, semi]]
    assert r("extended") == [[0, 10], [0, 20]]
    assert r("split") == [[0, 10], [0, 20]]


# --- sketch transforms on planes and faces, curved extend / split (S04, S12) -------------------------

SKETCH_TARGETS = (NEW_PART.format(name="st") + "opened.append(st)\n"
                  "with st.sketch(st.planes.front) as s0:\n    s0.corner_rect((-40*mm,-40*mm),(40*mm,40*mm))\n"
                  "st.extrude(s0,20*mm)\n"
                  "C=swconst.swRefPlaneReferenceConstraints_e\n"
                  "ax=st.reference_axis([st.planes.front,st.planes.right])\n"
                  "incl30=st.reference_plane([(st.planes.front,C.swRefPlaneReferenceConstraint_Angle,math.radians(30)),\n"
                  "                           (ax,C.swRefPlaneReferenceConstraint_Coincident,0.)])\n"
                  "top15=st.offset_plane(st.planes.top,15*mm)\n"
                  "face_z20=lambda: [f for f in st.faces if abs(f.Normal[2]-1)<1e-9 and abs(f.GetBox()[5]-20*mm)<1e-9][0]\n"
                  "face_x40=lambda: [f for f in st.faces if abs(f.Normal[0]-1)<1e-9 and abs(f.GetBox()[0]-40*mm)<1e-9][0]\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("target,expected", [
    ("st.planes.front", [7, 3, 0]), ("st.planes.top", [7, 0, -3]), ("st.planes.right", [0, 3, -7]),
    ("incl30", [3 * math.cos(math.radians(30)), -7, 1.5]), ("top15", [7, 15, -3]),
    ("face_z20()", [7, 3, 20]), ("face_x40()", [40, 3, -7])])
def test_sketch_transforms(r, target, expected):
    """A R1 circle at sketch (7, 3) mm on the standard planes, a plane at 30 degrees about Y, a plane
    15 mm above the top plane and two faces of a block, extruded 1 mm: to_model((7, 3)) lies on the
    cylinder's axis and matches the expected model point; to_sketch is its inverse, and a point 2 mm
    along the sketch normal maps to sketch z 2 mm."""
    r(based("st", SKETCH_TARGETS) + f"with st.sketch({target}) as s:\n    s.circle((7*mm,3*mm),1*mm)\n"
      "    P=s.to_model((7*mm,3*mm))\n    O=s.to_model((0,0))\n"
      "    X=[a-b for a,b in zip(s.to_model((1,0)),O)]\n    Y=[a-b for a,b in zip(s.to_model((0,1)),O)]\n"
      "    n=[X[1]*Y[2]-X[2]*Y[1],X[2]*Y[0]-X[0]*Y[2],X[0]*Y[1]-X[1]*Y[0]]\n"
      "    back=s.to_sketch(P)\n    above=s.to_sketch(tuple(P[i]+2*mm*n[i] for i in range(3)))\n"
      "f=st.extrude(s,1*mm,merge=False)\n"
      "q=[x for x in f.GetFaces() if x.GetSurface().IsCylinder()][0].GetSurface().CylinderParams\n"
      "v=[P[i]-q[i] for i in range(3)]\nd=q[3:6]\n"
      "axis_dist=math.dist((0,0,0),(v[1]*d[2]-v[2]*d[1],v[2]*d[0]-v[0]*d[2],v[0]*d[1]-v[1]*d[0]))\n"
      "st.doc.ClearSelection2(True)\nf.Select2(False,0)\nst.doc.Extension.DeleteSelection2(0)")
    assert r("[x/mm for x in P]") == pytest.approx(expected, abs=1e-9)
    assert r("axis_dist") == pytest.approx(0, abs=1e-12)
    assert r("[x/mm for x in back]") == pytest.approx([7, 3, 0], abs=1e-9)
    assert r("[x/mm for x in above]") == pytest.approx([7, 3, 2], abs=1e-9)


@pytest.mark.shared_doc
@pytest.mark.parametrize("plane", ["front", "top", "right"])
def test_sketch_curved_extend_split(r, plane):
    """A quarter arc R10 (0 to 90 degrees) extended from its 90 degree end to the line x = -6 mm
    (126.87 degrees, 22.143 mm), then from its 0 degree end round to the same line (253.74 degrees);
    a half arc split at 60 degrees (10 pi / 3 + 20 pi / 3, the pieces coradial); a circle split at 0
    and 90 degrees (5 pi + 15 pi); a horizontal 20 mm line split at 5 mm (5 + 15, horizontal plus
    collinear). A split point 5 mm off the line, one beyond its end, and extending a lone line are
    refused with the sketch unchanged."""
    r(based("ce", NEW_PART.format(name="ce") + "opened.append(ce)\n") +
      "lens=lambda s,t=None: sorted(round(x.GetLength()/mm,4) for x in s._sketch.GetSketchSegments() if t is None or x.GetType()==t)\n"
      "rels=lambda s: sorted(x.GetRelationType() for x in s._sketch.RelationManager.GetRelations(0))\nmsgs=[]\n"
      f"with ce.sketch(ce.planes.{plane}) as s:\n"
      "    a=s.arc((0,0),(10*mm,0),(0,10*mm))\n    s.line((-6*mm,-20*mm),(-6*mm,20*mm))\n"
      "    s.extend(a,(0,10*mm))\n    once=lens(s,1)\n    s.extend(a,(10*mm,0))\n    twice=lens(s,1)\n"
      f"with ce.sketch(ce.planes.{plane}) as s:\n"
      "    a=s.arc((0,0),(10*mm,0),(-10*mm,0))\n    s.split(a,(5*mm,math.sqrt(75)*mm))\n    arc_split=[lens(s),rels(s)]\n"
      f"with ce.sketch(ce.planes.{plane}) as s:\n"
      "    c=s.circle((0,0),10*mm)\n    s.split(c,(10*mm,0),second=(0,10*mm))\n    circle_split=lens(s)\n"
      f"with ce.sketch(ce.planes.{plane}) as s:\n"
      "    l=s.line((0,0),(20*mm,0))\n    s.constrain([l],'horizontal')\n    s.split(l,(5*mm,0))\n    line_split=[lens(s),rels(s)]\n"
      f"with ce.sketch(ce.planes.{plane}) as s:\n"
      "    l=s.line((0,0),(20*mm,0))\n"
      "    for call in (lambda: s.split(l,(10*mm,5*mm)), lambda: s.split(l,(30*mm,0)), lambda: s.extend(l,(18*mm,0))):\n"
      "        try:\n            call()\n        except FeatureError as e:\n            msgs.append(str(e))\n"
      "    unchanged=lens(s)")
    t = math.degrees(math.atan2(8, 6))
    assert r("once") == pytest.approx([round(10 * math.radians(180 - t), 4)])
    assert r("twice") == pytest.approx([round(10 * math.radians(360 - 2 * t), 4)])
    assert r("arc_split") == [pytest.approx([round(10 * math.pi / 3, 4), round(20 * math.pi / 3, 4)]), [28]]
    assert r("circle_split") == pytest.approx([round(5 * math.pi, 4), round(15 * math.pi, 4)])
    assert r("line_split") == [[5, 15], [4, 27]]
    assert len(r("msgs")) == 3 and r("unchanged") == [20]


PROJECT_BASE = (NEW_PART.format(name="pj") + "opened.append(pj)\n"
                "with pj.sketch(pj.planes.front) as s0:\n    s0.corner_rect((-20*mm,-20*mm),(20*mm,20*mm))\npj.extrude(s0,20*mm)\n"
                "top=lambda: [f for f in pj.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
                "with pj.sketch(top()) as s1:\n    s1.circle((0,0),5*mm)\npj.cut(s1)\n"
                "pj.fillet([e for e in pj.edges if e.GetCurve().IsLine() and abs(e.GetCurve().LineParams[5])>.99\n"
                "           and e.GetStartVertex().GetPoint()[0]>0 and e.GetStartVertex().GetPoint()[1]>0],4*mm)\n"
                "p30=pj.offset_plane(pj.planes.front,30*mm)\n"
                "C=swconst.swRefPlaneReferenceConstraints_e\nax=pj.reference_axis([pj.planes.front,pj.planes.right])\n"
                "incl30=pj.reference_plane([(pj.planes.front,C.swRefPlaneReferenceConstraint_Angle,math.radians(30)),\n"
                "                           (ax,C.swRefPlaneReferenceConstraint_Coincident,0.)])\n"
                "edge36=lambda: next(e for e in top().GetEdges() if e.GetCurve().IsLine()\n"
                "                    and abs(math.dist(e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint())-36*mm)<1e-9)\n"
                "lens=lambda segs: sorted([x.GetType(),round(x.GetLength()/mm,4)] for x in segs)\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("plane,call,expected", [
    ("p30", "top()", [[0, 36], [0, 36], [0, 40], [0, 40], [1, 6.2832]]),
    ("p30", "top(),inner_loops=True", [[1, 31.4159]]),
    ("p30", "edge36()", [[0, 36]]),
    ("p30", "[e for e in top().GetEdges() if e.GetCurve().IsLine()]", [[0, 36], [0, 36], [0, 40], [0, 40]]),
    ("incl30", "top()", [[0, 31.1769], [0, 34.641], [0, 36], [0, 40], [2, 5.8698]]),
    ("pj.planes.top", "top()", None)])
def test_sketch_project(r, plane, call, expected):
    """The top face of a 40 x 40 x 20 block with a R5 hole and one R4 vertical edge fillet, converted
    onto a plane 10 mm above it: the outer loop (36, 36, 40, 40 and the quarter arc); inner_loops=True
    only the hole; one edge; the four line edges. Onto a plane at 30 degrees about Y: X edges shrink by
    cos 30 and the arc becomes an ellipse. Onto the top plane (edge-on) nothing converts: FeatureError,
    the sketch stays empty."""
    r(based("pj", PROJECT_BASE) + f"err=None\nwith pj.sketch({plane}) as s:\n"
      f"    try:\n        new=lens(s.project({call}))\n    except FeatureError as e:\n        err=str(e)\n"
      "    left=lens(s._sketch.GetSketchSegments() or [])")
    if expected is None:
        assert "created nothing" in r("err") and r("left") == []
    else:
        flat = lambda rows: [v for row in rows for v in row]
        assert flat(r("new")) == pytest.approx(flat(expected)) and flat(r("left")) == pytest.approx(flat(expected))


@pytest.mark.shared_doc
@pytest.mark.parametrize("plane", ["front", "right"])
@pytest.mark.parametrize("mode,new,construction", [
    ("out", [24, 24, 14, 14], None), ("in", [16, 16, 6, 6], None), ("both", [24, 24, 14, 14, 16, 16, 6, 6], None),
    ("one", [20], None), ("cap_arc", [8, 8, 10, 10, 12, 12, "a", "a"], None), ("cap_line", [4, 4, 8, 8, 10, 10, 12, 12], None),
    ("construction", [24, 24, 14, 14], "new"), ("base", [24, 24, 14, 14], "base"), ("dims", [24, 24, 14, 14], None),
    ("too_far", None, None)])
def test_sketch_offset(r, plane, mode, new, construction):
    """A 20 x 10 rectangle offset from one picked side (chain): 2 mm out (24 x 14), in (16 x 6), both;
    without chain only that side. An open three-line chain (10, 10, 10, a step) offset 2 mm both ways
    with arc caps (two R2 semicircles) or line caps (4 mm). construction / base_construction make the
    new / original segments construction geometry; dimensions=True adds the 2 mm offset dimension. 6 mm inward does not fit: FeatureError, unchanged."""
    shape = ("    segs=[s.line((0,0),(10*mm,0)),s.line((10*mm,0),(10*mm,10*mm)),s.line((10*mm,10*mm),(20*mm,10*mm))]\n"
             if mode.startswith("cap") else "    segs=s.corner_rect((0,0),(20*mm,10*mm))\n")
    call = {"out": "2*mm,chain=True", "in": "-2*mm,chain=True", "both": "2*mm,both=True,chain=True",
            "one": "2*mm", "cap_arc": "2*mm,both=True,chain=True,cap_ends='arc'",
            "cap_line": "2*mm,both=True,chain=True,cap_ends='line'",
            "construction": "2*mm,chain=True,construction=True", "base": "2*mm,chain=True,base_construction=True", "dims": "2*mm,chain=True,dimensions=True",
            "too_far": "-6*mm,chain=True"}[mode]
    r(based("os", NEW_PART.format(name="os") + "opened.append(os)\n") + f"err=None\nwith os.sketch(os.planes.{plane}) as s:\n" + shape +
      "    old=list(s._sketch.GetSketchSegments())\n"
      f"    try:\n        out=s.offset(segs[:1],{call})\n    except FeatureError as e:\n        err=str(e)\n        out=[]\n"
      "    allsegs=list(s._sketch.GetSketchSegments())\n"
      "    fresh=sorted(round(x.GetLength()/mm,4) for x in out if x.GetType()==0)+['a' for x in out if x.GetType()==1]\n"
      "    flags=[sorted({bool(x.ConstructionGeometry) for x in out}), sorted({bool(x.ConstructionGeometry) for x in old})]\n"
      "    same=len(allsegs)==len(old)+len(out)\n"
      "d=s.feature.GetFirstDisplayDimension()\ndims=[]\nwhile d is not None:\n"
      "    dims.append(round(d.GetDimension2(0).SystemValue/mm,6))\n    d=s.feature.GetNextDisplayDimension(d)")
    assert r("dims") == ([2] if mode == "dims" else [])
    if new is None:
        assert r("err") is not None and r("len(allsegs)") == 4
        return
    numbers = sorted(v for v in new if v != "a") + [v for v in new if v == "a"]
    fresh, arcs = r("fresh"), new.count("a")
    assert len(fresh) == len(new) and fresh[len(new) - arcs:] == ["a"] * arcs
    assert fresh[:len(new) - arcs] == pytest.approx(sorted(v for v in new if v != "a"))
    assert r("same") is True
    assert r("flags") == {None: [[False], [False]], "new": [[True], [False]], "base": [[False], [True]]}[construction]


RELATION_CASES = {
    # setup, constrain call, measured result
    "parallel": ("a=s.line((0,0),(20*mm,0))\nb=s.line((0,10*mm),(20*mm,16*mm))", "[a,b],'parallel'",
                 "b.GetEndPoint2().Y-b.GetStartPoint2().Y"),
    "perpendicular": ("a=s.line((0,0),(20*mm,0))\nb=s.line((5*mm,2*mm),(12*mm,15*mm))", "[a,b],'perpendicular'",
                      "b.GetEndPoint2().X-b.GetStartPoint2().X"),
    "tangent": ("c=s.circle((0,0),10*mm)\nl=s.line((-20*mm,13*mm),(20*mm,13*mm))", "[c,l],'tangent'",
                "abs(l.GetStartPoint2().Y-c.GetCenterPoint2().Y)-c.GetRadius()"),
    "coincident": ("l=s.line((0,0),(20*mm,0))\np=s.point((5*mm,3*mm))", "[p,l],'coincident'", "p.Y"),
    "merge": ("a=s.line((0,0),(10*mm,0))\nb=s.line((12*mm,1*mm),(20*mm,10*mm))", "[a.GetEndPoint2(),b.GetStartPoint2()],'coincident'",
              "math.dist((a.GetEndPoint2().X,a.GetEndPoint2().Y),(b.GetStartPoint2().X,b.GetStartPoint2().Y))"),
    "concentric": ("c=s.circle((0,0),10*mm)\nd=s.circle((3*mm,2*mm),4*mm)", "[c,d],'concentric'",
                   "math.dist((c.GetCenterPoint2().X,c.GetCenterPoint2().Y),(d.GetCenterPoint2().X,d.GetCenterPoint2().Y))"),
    "equal": ("a=s.line((0,0),(20*mm,0))\nb=s.line((0,10*mm),(8*mm,10*mm))", "[a,b],'equal'", "a.GetLength()-b.GetLength()"),
    "equal_circles": ("c=s.circle((0,0),10*mm)\nd=s.circle((30*mm,0),4*mm)", "[c,d],'equal'", "c.GetRadius()-d.GetRadius()"),
    "midpoint": ("l=s.line((0,0),(20*mm,0))\np=s.point((4*mm,3*mm))", "[p,l],'midpoint'", "math.dist((p.X,p.Y),(10*mm,0))"),
    "collinear": ("a=s.line((0,0),(20*mm,0))\nb=s.line((25*mm,3*mm),(40*mm,8*mm))", "[a,b],'collinear'",
                  "abs(b.GetStartPoint2().Y)+abs(b.GetEndPoint2().Y)"),
    "fixed": ("a=s.line((0,0),(20*mm,0))\nb=s.line((20*mm,0),(25*mm,10*mm))\ns.constrain([a],'fixed')", "[a,b],'perpendicular'",
              "math.dist((a.GetStartPoint2().X,a.GetStartPoint2().Y,a.GetEndPoint2().X,a.GetEndPoint2().Y),(0,0,20*mm,0))"
              "+abs(b.GetEndPoint2().X-b.GetStartPoint2().X)"),
}


@pytest.mark.shared_doc
@pytest.mark.parametrize("plane", ["front", "right"])
@pytest.mark.parametrize("case", list(RELATION_CASES))
def test_sketch_relations(r, case, plane):
    """Each relation on geometry that does not satisfy it: the solver moves the entities until the
    measured residual is 0 (a parallel second line horizontal, a perpendicular one vertical, a line
    tangent at distance R from the centre, a point on a line or at its midpoint, merged end points,
    concentric centres, equal lengths and radii, collinear lines; a fixed line does not move when
    the next one is made perpendicular). 'equal', 'midpoint' and 'collinear' map to SAMELENGTH,
    ATMIDDLE and COLINEAR."""
    setup, call, measure = RELATION_CASES[case]
    r(based("rel", NEW_PART.format(name="rel") + "opened.append(rel)\n") + f"with rel.sketch(rel.planes.{plane}) as s:\n"
      + "".join("    " + line + "\n" for line in setup.split("\n"))
      + f"    rel_=s.constrain({call})\n    residual=({measure})/mm\n    kind=rel_.GetRelationType()")
    assert r("residual") == pytest.approx(0, abs=1e-9)
    assert r("kind") == {"equal": 14, "equal_circles": 14, "midpoint": 12, "collinear": 27, "merge": 9, "fixed": 8}.get(
        case, {"parallel": 7, "perpendicular": 8, "tangent": 6, "coincident": 9, "concentric": 10}.get(case))


@pytest.mark.shared_doc
@pytest.mark.parametrize("case,setup,call,message", [
    ("tangent_lines", "a=s.line((0,0),(20*mm,0))\n    b=s.line((0,10*mm),(20*mm,16*mm))", "[a,b],'tangent'", "not possible"),
    ("parallel_one_line", "a=s.line((0,0),(20*mm,0))\n    b=s.line((0,10*mm),(20*mm,16*mm))", "[a],'parallel'", "not possible"),
    ("concentric_lines", "a=s.line((0,0),(20*mm,0))\n    b=s.line((0,10*mm),(20*mm,16*mm))", "[a,b],'concentric'", "not possible"),
    ("conflict", "a=s.line((0,0),(20*mm,0))\n    b=s.line((0,10*mm),(20*mm,16*mm))\n    s.constrain([a],'horizontal')",
     "[a],'vertical'", "conflicts")])
def test_sketch_relation_refused(r, case, setup, call, message):
    """Relations SOLIDWORKS does not allow are refused before AddRelation (it records a tangent
    between two lines that changes nothing, returns a stale relation for concentric lines, and a
    parallel with one line crashed it); a vertical relation on a horizontal line over-defines the
    sketch: removed again. Relations and geometry stay as they were."""
    r(based("rr", NEW_PART.format(name="rr") + "opened.append(rr)\n") + "err=None\nwith rr.sketch(rr.planes.front) as s:\n"
      f"    {setup}\n    n=s._sketch.RelationManager.GetRelationsCount(0)\n"
      f"    try:\n        s.constrain({call})\n    except FeatureError as e:\n        err=str(e)\n"
      "    after=[s._sketch.RelationManager.GetRelationsCount(0)-n, s._sketch.GetConstrainedStatus(),\n"
      "           [round(v/mm,6) for v in (a.GetEndPoint2().X,a.GetEndPoint2().Y,b.GetEndPoint2().X,b.GetEndPoint2().Y)]]")
    assert message in r("err")
    assert r("after") == [0, 2, [20, 0, 20, 16]]


def test_sketch_relations_pierce_and_3d(r):
    """A 2D sketch point pierces a 3D sketch line crossing the front plane at (10, 5) mm; in a 3D
    sketch a second line made parallel to the first takes its direction (1, 1, 1)/sqrt 3."""
    r(NEW_PART.format(name="pz") + "opened.append(pz)\n"
      "with pz.sketch3d() as t:\n    l3=t.line((10*mm,5*mm,-10*mm),(10*mm,5*mm,10*mm))\n"
      "seg=t.feature.GetSpecificFeature2().GetSketchSegments()[0]\n"
      "with pz.sketch(pz.planes.front) as s:\n    p=s.point((0,0))\n    s.constrain([p,seg],'pierce')\n    pierced=[p.X/mm,p.Y/mm]\n"
      "with pz.sketch3d() as t:\n    a=t.line((0,0,0),(10*mm,10*mm,10*mm))\n    b=t.line((20*mm,0,0),(30*mm,2*mm,0))\n"
      "    t.constrain([a,b],'parallel')\n"
      "    e,f=b.GetEndPoint2(),b.GetStartPoint2()\n    d=[e.X-f.X,e.Y-f.Y,e.Z-f.Z]\n    n=math.sqrt(sum(x*x for x in d))\n"
      "    direction=[abs(x)/n for x in d]")
    assert r("pierced") == pytest.approx([10, 5], abs=1e-9)
    assert r("direction") == pytest.approx([1 / math.sqrt(3)] * 3, abs=1e-9)


# --- chamfer sides, vertex chamfer, propagation; feature and body mirrors (F08, F14) -----------------

CHAMFER_BLOCK = (NEW_PART.format(name="cb8") + "opened.append(cb8)\n"
                 "with cb8.sketch(cb8.planes.front) as s0:\n    s0.corner_rect((-20*mm,-15*mm),(20*mm,15*mm))\ncb8.extrude(s0,20*mm)\n"
                 "v0=cb8.mass['volume']\n"
                 "top=lambda: [f for f in cb8.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
                 "front=lambda: [f for f in cb8.faces if abs(f.Normal[1]+1)<1e-9][0]\n"
                 "def top_front():\n"
                 "    for e in cb8.edges:\n"
                 "        a,b=e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint()\n"
                 "        if all(abs(p[1]+.015)<1e-9 and abs(p[2]-.02)<1e-9 for p in (a,b)):\n"
                 "            return e\n"
                 "corner=lambda: next(v for e in cb8.edges for v in (e.GetStartVertex(),e.GetEndVertex())\n"
                 "                    if max(abs(a-b) for a,b in zip(v.GetPoint(),(.02,-.015,.02)))<1e-9)\n"
                 "legs=lambda: [(top().GetBox()[1]+.015)/mm,(.02-front().GetBox()[5])/mm]\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("call,legs", [
    ("4*mm,math.radians(30)", [4 * math.tan(math.radians(30)), 4]),
    ("4*mm,math.radians(30),distance_face=top()", [4, 4 * math.tan(math.radians(30))]),
    ("4*mm,math.radians(30),distance_face=front()", [4 * math.tan(math.radians(30)), 4]),
    ("2*mm,distance2=5*mm", [5, 2]), ("2*mm,distance2=5*mm,distance_face=top()", [2, 5]),
    ("10*mm", [10, 10])])
def test_chamfer_sides(r, call, legs):
    """The top front edge of a 40 x 30 x 20 block: distance on the front face by default (the second
    adjacent face), the other leg distance * tan(angle) on the top; distance_face=top moves it (native
    flip for angle-distance, swapped distances for two distances, where the flip does nothing).
    Removed volume = 40 x legs / 2."""
    r(based("cb8", CHAMFER_BLOCK) + f"f=cb8.chamfer(top_front(),{call})\nremoved=(v0-cb8.mass['volume'])/mm**3\n"
      "got=legs()\ncb8.doc.ClearSelection2(True)\nf.Select2(False,0)\ncb8.doc.Extension.DeleteSelection2(0)")
    assert r("got") == pytest.approx(legs, abs=1e-9)
    assert r("removed") == pytest.approx(20 * legs[0] * legs[1], abs=1e-6)


@pytest.mark.shared_doc
@pytest.mark.parametrize("call,removed", [("2*mm,distance2=3*mm,distance3=4*mm", 4), ("3*mm", 4.5)])
def test_chamfer_vertex(r, call, removed):
    """Vertex chamfer at the block corner (20, -15, 20) mm: a corner tetrahedron d1 d2 d3 / 6, each
    distance along the vertex's edges in vertex.GetEdges() order."""
    r(based("cb8", CHAMFER_BLOCK) + "v=corner()\n"
      "dirs=[]\nfor e in v.GetEdges():\n"
      "    a,b=e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint()\n"
      "    o=b if max(abs(x-y) for x,y in zip(a,v.GetPoint()))<1e-9 else a\n"
      "    n=math.dist(a,b)\n    dirs.append([(o[i]-v.GetPoint()[i])/n for i in range(3)])\n"
      f"f=cb8.chamfer(v,{call})\nremoved=(v0-cb8.mass['volume'])/mm**3\n"
      "tri=[x for x in cb8.faces if not any(abs(abs(c)-1)<1e-9 for c in x.Normal)][0]\n"
      "pts=[e.GetStartVertex().GetPoint() for e in tri.GetEdges()]\n"
      "along=[max(sum((p[i]-.02*(1,-.75,1)[i])*d[i] for i in range(3)) for p in pts)/mm for d in dirs]\n"
      "cb8.doc.ClearSelection2(True)\nf.Select2(False,0)\ncb8.doc.Extension.DeleteSelection2(0)")
    assert r("removed") == pytest.approx(removed, abs=1e-6)
    assert r("along") == pytest.approx([2, 3, 4] if "distance3" in call else [3, 3, 3], abs=1e-9)


@pytest.mark.parametrize("propagate", [True, False])
def test_chamfer_propagation(r, propagate):
    """A 40 x 30 x 20 block with a R5 vertical edge fillet: a 1 mm chamfer on the 35 mm top front edge
    runs on round the tangent fillet arc and the right edge with propagate (0.5 x (35 + 25) plus the
    arc by Pappus), or stops near the tangent point without it (a little over 0.5 x 35: the end is
    not a flat cap)."""
    r(NEW_PART.format(name="cp") + "opened.append(cp)\n"
      "with cp.sketch(cp.planes.front) as s0:\n    s0.corner_rect((-20*mm,-15*mm),(20*mm,15*mm))\ncp.extrude(s0,20*mm)\n"
      "cp.fillet([e for e in cp.edges if all(abs(p[0]-.02)<1e-9 and abs(p[1]+.015)<1e-9\n"
      "           for p in (e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint()))],5*mm)\n"
      "v0=cp.mass['volume']\n"
      "e=next(e for e in cp.edges if e.GetCurve().IsLine() and all(abs(p[1]+.015)<1e-9 and abs(p[2]-.02)<1e-9\n"
      "       for p in (e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint())))\n"
      f"cp.chamfer(e,1*mm,propagate={propagate!r})\nremoved=(v0-cp.mass['volume'])/mm**3")
    chain = 0.5 * (35 + 25) + 0.5 * math.pi / 2 * (5 - 1 / 3)     # prisms plus Pappus on the arc
    if propagate:
        assert r("removed") == pytest.approx(chain, abs=1e-6)
    else:
        assert 17.5 < r("removed") < chain - 10


MIRROR_BASE = (NEW_PART.format(name="mi") + "opened.append(mi)\n"
               "with mi.sketch(mi.planes.front) as s0:\n    s0.corner_rect((10*mm,-10*mm),(30*mm,10*mm))\nmi.extrude(s0,10*mm)\n"
               "top=[f for f in mi.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
               "with mi.sketch(top) as s1:\n    s1.circle((20*mm,0),3*mm)\nboss=mi.extrude(s1,5*mm)\n"
               "pm=mi.offset_plane(mi.planes.right,16.75*mm)\nv0=mi.mass['volume']\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("geometry", [False, True])
def test_mirror_feature(r, geometry):
    """A dia 6 x 5 boss on a 20 x 20 x 10 block (x 10..30) mirrored about x = 16.75 lands on the block at
    x = 13.5 (adds 45 pi mm3, geometry pattern or not); mirrored about the right plane it would float at
    x = -20: FeatureError with SOLIDWORKS' reason (instances are disjoint), nothing left behind."""
    r(based("mi", MIRROR_BASE) + f"f=mi.mirror(boss,pm,geometry={geometry!r})\nadded=(mi.mass['volume']-v0)/mm**3\n"
      "n=len(mi.features())\ntry:\n    mi.mirror(boss,mi.planes.right)\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "after=[len(mi.features())-n,(mi.mass['volume']-v0)/mm**3]\n"
      "mi.doc.ClearSelection2(True)\nf.Select2(False,0)\nmi.doc.Extension.DeleteSelection2(0)")
    assert r("added") == pytest.approx(45 * math.pi, abs=1e-6)
    assert "disjoint" in r("err")      # SOLIDWORKS' reason ("no geometry" when it gives none)
    assert r("after") == pytest.approx([0, 45 * math.pi], abs=1e-6)


@pytest.mark.parametrize("touch,merge,bodies", [(True, True, [12282.743]), (True, False, [6141.372, 6141.372]),
                                               (False, False, [4141.372, 4141.372]), (False, True, None)])
def test_mirror_body(r, touch, merge, bodies):
    """The block (with its boss) mirrored as a body about the right plane: touching the plane (x 0..30)
    merged into one body or kept as two; apart (x 10..30) kept as two, while merging fails (FeatureError)."""
    x0 = 0 if touch else 10
    r(NEW_PART.format(name="mb") + "opened.append(mb)\n"
      f"with mb.sketch(mb.planes.front) as s0:\n    s0.corner_rect(({x0}*mm,-10*mm),(30*mm,10*mm))\nmb.extrude(s0,10*mm)\n"
      "top=[f for f in mb.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
      "with mb.sketch(top) as s1:\n    s1.circle((20*mm,0),3*mm)\nmb.extrude(s1,5*mm)\n"
      f"try:\n    f=mb.mirror(mb.bodies(),mb.planes.right,merge={merge!r})\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "vols=sorted(round(b.GetMassProperties(1)[3]/mm**3,3) for b in mb.bodies())")
    if bodies is None:
        assert "Failed to merge" in r("err") and len(r("vols")) == 1
    else:
        assert r("err") is None and r("vols") == pytest.approx(bodies, abs=1e-3)
        assert r("f.GetTypeName2()") == "MirrorSolid"


@pytest.mark.parametrize("knit,sheets", [(True, 1), (False, 2)])
def test_mirror_sheet_knit(r, knit, sheets):
    """A 20 x 20 planar sheet touching the right plane (x 0..20) mirrored as a body: knit=True joins
    the copy into one 800 mm2 sheet, knit=False leaves two."""
    r(NEW_PART.format(name="mk") + "opened.append(mk)\n"
      "with mk.sketch(mk.planes.front) as s0:\n    s0.corner_rect((0,-10*mm),(20*mm,10*mm))\nmk.planar_surface(s0)\n"
      f"mk.mirror(mk.bodies(False),mk.planes.right,merge=False,knit={knit!r})\n"
      "area=sum(f.GetArea() for b in mk.bodies(False) for f in b.GetFaces())/mm**2")
    assert r("len(mk.bodies(False))") == sheets
    assert r("area") == pytest.approx(800, abs=1e-6)


_T = math.tan(.1)


@pytest.mark.shared_doc
@pytest.mark.parametrize("shape,faces,neutral,extra,volume", [
    ("box", "sides()", "bottom()", "", 12000 + 50 * _T * 400 + 4 * _T * _T * 8000 / 3),
    ("box", "sides()", "bottom()", ",reverse=True", 12000 - 50 * _T * 400 + 4 * _T * _T * 8000 / 3),
    ("box", "sides()", "mid", "", 12000 + 4 * _T * _T * 2000 / 3),
    ("box", "xplus()", "bottom()", "", 12000 + 0.5 * 20 * 20 * _T * 30),
    ("box", "xplus()", "bottom()", ",propagate='outer'", 12000 + 50 * _T * 400 + 4 * _T * _T * 8000 / 3),
    ("cyl", "cyls()", "bottom()", "", math.pi / 3 * 20 * (100 + 10 * (10 + 20 * _T) + (10 + 20 * _T) ** 2)),
    ("cyl", "cyls()", "bottom()", ",reverse=True", math.pi / 3 * 20 * (100 + 10 * (10 - 20 * _T) + (10 - 20 * _T) ** 2)),
    ("hole", "xplus()", "bottom()", ",propagate='inner'",
     12000 - 320 * math.pi + 0.5 * 20 * 20 * _T * 30 + 320 * math.pi - math.pi / 3 * 20 * (16 + 4 * (4 - 20 * _T) + (4 - 20 * _T) ** 2))])
def test_draft_faces_modes(r, shape, faces, neutral, extra, volume):
    """0.1 rad drafts on a 20 x 30 x 20 block, a R10 x 20 cylinder and the block with a R4 hole, the
    volumes integrated exactly: all sides from the bottom face widen (reverse narrows), from the
    mid-height plane they widen above and narrow below; one side; one side with the outer loop
    propagated (= all sides); the cylinder as a frustum out or in; one side with the inner loops
    propagated also drafts the hole (narrowing upwards)."""
    profile = {"box": "    s.rect((0,0),20*mm,30*mm)\n", "cyl": "    s.circle((0,0),10*mm)\n",
               "hole": "    s.rect((0,0),20*mm,30*mm)\n    s.circle((0,0),4*mm)\n"}[shape]
    r(based("df", NEW_PART.format(name="df") + "opened.append(df)\n" + "with df.sketch(df.planes.front) as s:\n" + profile +
            "df.extrude(s,20*mm)\nmid=df.offset_plane(df.planes.front,10*mm)\n"
            "bottom=lambda: [f for f in df.faces if abs(f.Normal[2]+1)<1e-9][0]\n"
            "sides=lambda: [f for f in df.faces if abs(f.Normal[2])<1e-6 and not f.GetSurface().IsCylinder()]\n"
            "xplus=lambda: [f for f in df.faces if abs(f.Normal[0]-1)<1e-9]\n"
            "cyls=lambda: [f for f in df.faces if f.GetSurface().IsCylinder()]\n", key=f"df{shape}")
      + f"f=df.draft_faces({faces},{neutral},.1{extra})\nvol=df.mass['volume']/mm**3\n"
      "df.doc.ClearSelection2(True)\nf.Select2(False,0)\ndf.doc.Extension.DeleteSelection2(0)")
    assert r("vol") == pytest.approx(volume, abs=1e-4)


PLANE_BASE = (NEW_PART.format(name="rp") + "opened.append(rp)\n"
              "with rp.sketch(rp.planes.front) as s0:\n    s0.corner_rect((-20*mm,-15*mm),(20*mm,15*mm))\nrp.extrude(s0,20*mm)\n"
              "with rp.sketch(rp.planes.front) as s1:\n    s1.circle((40*mm,0),5*mm)\nrp.extrude(s1,20*mm,merge=False)\n"
              "top=lambda: [f for f in rp.faces if abs(f.Normal[2]-1)<1e-9 and f.GetBox()[0]<0][0]\n"
              "bottom=lambda: [f for f in rp.faces if abs(f.Normal[2]+1)<1e-9 and f.GetBox()[0]<0][0]\n"
              "xface=lambda: [f for f in rp.faces if abs(f.Normal[0]-1)<1e-9][0]\n"
              "cyl=lambda: [f for f in rp.faces if f.GetSurface().IsCylinder()][0]\n"
              "vtx=lambda p: next(v for e in rp.edges for v in (e.GetStartVertex(),e.GetEndVertex())\n"
              "                   if v is not None and max(abs(a-b) for a,b in zip(v.GetPoint(),p))<1e-9)\n"
              "zedge=lambda: next(e for e in rp.edges if e.GetCurve().IsLine() and all(abs(p[0]-.02)<1e-9 and abs(p[1]-.015)<1e-9\n"
              "                   for p in (e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint())))\n"
              "ax=rp.reference_axis([rp.planes.front,rp.planes.right])\n"
              "def plane(f):\n    a=f.GetSpecificFeature2().Transform.ArrayData\n"
              "    n=[a[6+i] for i in range(3)]\n    return n+[sum(a[9+i]*n[i] for i in range(3))/mm]\n")


@pytest.mark.shared_doc
@pytest.mark.parametrize("call,plane", [
    ("rp.offset_plane(rp.planes.front,5*mm)", [0, 0, 1, 5]), ("rp.offset_plane(rp.planes.front,-5*mm)", [0, 0, 1, -5]),
    ("rp.offset_plane(top(),5*mm)", [0, 0, 1, 25]), ("rp.offset_plane(top(),-5*mm)", [0, 0, 1, 15]),
    ("rp.offset_plane(bottom(),5*mm)", [0, 0, -1, 5]),
    ("rp.reference_plane([(xface(),'distance',10*mm)])", [1, 0, 0, 30]),
    ("rp.reference_plane([(xface(),'distance flip',10*mm)])", [1, 0, 0, 10]),
    ("rp.reference_plane([(rp.planes.front,'angle',math.radians(30)),(ax,'coincident',0.)])", [-0.5, 0, math.sqrt(.75), 0]),
    ("rp.reference_plane([(rp.planes.front,'angle flip',math.radians(30)),(ax,'coincident',0.)])", [0.5, 0, math.sqrt(.75), 0]),
    ("rp.reference_plane([(vtx((.02,.015,.02)),'coincident',0.),(vtx((-.02,.015,.02)),'coincident',0.),(vtx((.02,-.015,0.)),'coincident',0.)])",
     [0, -2 / math.sqrt(13), 3 / math.sqrt(13), 30 / math.sqrt(13)]),
    ("rp.reference_plane([(rp.planes.front,'parallel',0.),(vtx((.02,.015,.02)),'coincident',0.)])", [0, 0, 1, 20]),
    ("rp.reference_plane([(zedge(),'perpendicular',0.),(vtx((.02,.015,.02)),'coincident',0.)])", [0, 0, -1, -20]),
    ("rp.reference_plane([(top(),'mid',0.),(bottom(),'mid',0.)])", [0, 0, 1, 10]),
    ("rp.reference_plane([(cyl(),'tangent',0.),(rp.planes.right,'parallel',0.)])", [-1, 0, 0, -35]),
    ("rp.reference_plane([(cyl(),'tangent flip',0.),(rp.planes.right,'parallel',0.)])", [1, 0, 0, 45])])
def test_reference_planes(r, call, plane):
    """Planes on a 40 x 30 x 20 block and a separate R5 cylinder at x = 40, read back as normal and
    signed distance (n . x = d, mm): offsets go along the reference's normal (outward for faces, so
    5 mm from the bottom face lies at z = -5); distance flip goes inward; 30 degrees about the Y axis
    turns one way or, flipped, the other; three vertices; parallel through a vertex; perpendicular to
    a Z edge at its top vertex; mid-plane of top and bottom; tangent to the cylinder parallel to the
    right plane at x = 35, or x = 45 with 'tangent flip' (OptionReferenceFlip)."""
    r(based("rp", PLANE_BASE) + f"f={call}\ngot=plane(f)\n"
      "rp.doc.ClearSelection2(True)\nf.Select2(False,0)\nrp.doc.Extension.DeleteSelection2(0)")
    assert r("got") == pytest.approx(plane, abs=1e-9)


def _knit_box(open_top=False, gap="0"):
    return (NEW_PART.format(name="kn") + "opened.append(kn)\n"
            "with kn.sketch(kn.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\nkn.surface_extrude(s,20*mm)\n"
            "with kn.sketch(kn.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\nkn.planar_surface(s)\n"
            + ("" if open_top else f"p=kn.offset_plane(kn.planes.front,20*mm+{gap})\n"
               "with kn.sketch(p) as s:\n    s.rect((0,0),20*mm,20*mm)\nkn.planar_surface(s)\n"))


@pytest.mark.parametrize("case", ["solid", "sheet", "open_solid", "gap_too_small", "gap_closed"])
def test_knit_modes(r, case):
    """A 20 mm cube of sheets (four walls, bottom, top): solid=True gives the 8000 mm3 solid (it used to
    stay a six-face sheet: without gap filters SOLIDWORKS ignores solid, merge and tolerance),
    solid=False one six-face sheet; without the top, solid=True raises and leaves the sheets alone.
    The top 0.05 mm too high: tolerance 1e-5 fails, 1e-4 closes it into a solid."""
    build = _knit_box(case == "open_solid", ".05*mm" if case.startswith("gap") else "0")
    call = {"solid": "solid=True", "sheet": "", "open_solid": "solid=True", "gap_too_small": "solid=True",
            "gap_closed": "solid=True,tolerance=1e-4"}[case]
    r(build + "n=len(kn.features())\nerr=None\n"
      f"try:\n    kn.knit(kn.bodies(False),{call})\nexcept FeatureError as e:\n    err=str(e)\n"
      "state=[[b.GetMassProperties(1)[3]/mm**3 for b in kn.bodies()], sorted(b.GetFaceCount() for b in kn.bodies(False)),\n"
      "       len(kn.features())-n]")
    solids, sheets, added = r("state")
    if case == "solid":
        assert solids == pytest.approx([8000], abs=1e-6) and sheets == [] and added == 1
    elif case == "sheet":
        assert solids == [] and sheets == [6] and added == 1
    elif case == "open_solid":
        assert "did not form a solid" in r("err") and solids == [] and sheets == [1, 4] and added == 0
    elif case == "gap_too_small":
        assert r("err") is not None and solids == [] and added == 0
    else:
        assert len(solids) == 1 and 8000 < solids[0] < 8020 and sheets == []


@pytest.mark.parametrize("merge,faces", [(True, 1), (False, 2)])
def test_knit_merge(r, merge, faces):
    """Two adjacent coplanar 10 mm squares knitted: merge=True joins them into one face."""
    r(NEW_PART.format(name="km") + "opened.append(km)\n"
      "with km.sketch(km.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,10*mm))\nkm.planar_surface(s)\n"
      "with km.sketch(km.planes.front) as s:\n    s.corner_rect((10*mm,0),(20*mm,10*mm))\nkm.planar_surface(s)\n"
      f"km.knit(km.bodies(False),merge={merge!r})")
    assert r("[b.GetFaceCount() for b in km.bodies(False)]") == [faces]


# --- geometry: closed and missing projections, branches, overlap, closest point on faces (G10, G12, G14)

def test_projection_closed_and_missing(r):
    """A closed periodic spline around (30, 0, 10) mm in a plane x = 30 projected along -X onto the
    R20 cylinder: the fitted result is closed and within the tolerance of the analytic projection
    (sqrt(R^2 - y^2), y, z) at 201 samples. A source reaching past the silhouette (|y| > 20) or
    touching it (rays tangent at |y| = 20) raises in both modes; natively it was a degenerate curve
    at the origin, or (tangent) a curve from (0, -20) through (-10, 0) - off the surface."""
    r("from swpy import geometry as geo\nR=.02\ncyl=geo.cylindrical_surface(sw,(0,0,0),R)\n"
      "ctrl=[(.03,.005*math.cos(2*math.pi*i/8),.01+.005*math.sin(2*math.pi*i/8)) for i in range(8)]\n"
      "src=geo.bspline_curve(sw,ctrl,3,periodic=True)\nok,lo,hi,_,_=src.GetEndParams(0.,0.,False,False)\n"
      "pr=geo.project_curve(sw,src,cyl,(-1,0,0),tolerance=1e-7)\nok,plo,phi,_,_=pr.GetEndParams(0.,0.,False,False)\n"
      "closed=math.dist(geo.curve_point(pr,plo),geo.curve_point(pr,phi))\nerrs=[]\n"
      "for i in range(201):\n"
      "    a=geo.curve_point(src,lo+(hi-lo)*i/200); p=geo.curve_point(pr,plo+(phi-plo)*i/200)\n"
      "    errs.append(math.dist(p,(math.sqrt(R*R-a[1]**2),a[1],a[2])))\n"
      "msgs=[]\n"
      "for y in (.025,.02):\n"
      "    wide=geo.bspline_curve(sw,[(.03,-y,.01),(.03,0,.01),(.03,y,.01)],2)\n"
      "    for tol in (1e-6,None):\n"
      "        try:\n            geo.project_curve(sw,wide,cyl,(-1,0,0),tolerance=tol)\n            msgs.append(None)\n"
      "        except FeatureError as e:\n            msgs.append(str(e))")
    assert r("closed") < 1e-12
    assert r("max(errs)") < 1e-7
    msgs = r("msgs")
    assert all(m is not None for m in msgs)
    assert all("misses" in m for m in msgs)


def test_surface_intersection_branches(r):
    """Two crossing cylinders (R20 about Z, R10 about X) meet in two closed loops, one on each
    side; a sphere R30 and the R20 cylinder in two circles at z = +-sqrt(500); a plane tangent to
    the cylinder in its contact line."""
    r("from swpy import geometry as geo\ncyl=geo.cylindrical_surface(sw,(0,0,0),.02)\n"
      "cylx=geo.cylindrical_surface(sw,(0,0,.01),.01,axis=(1,0,0),reference=(0,1,0))\n"
      "on=lambda sf,p: math.dist(p,sf.GetClosestPointOn(*p)[:3])\n"
      "curves,bounds=geo.surface_intersections(cyl,cylx)\nloops=[]\n"
      "for i,c in enumerate(curves):\n"
      "    lo,hi=bounds[2*i],bounds[2*i+1]\n    pts=[geo.curve_point(c,lo+(hi-lo)*k/20) for k in range(21)]\n"
      "    loops.append((math.dist(pts[0],pts[-1]),max(max(on(cyl,p),on(cylx,p)) for p in pts),\n"
      "                  sorted({math.copysign(1,round(p[0],9)) for p in pts})))\n"
      "sph=geo.spherical_surface(sw,(0,0,0),.03)\ncircles,_=geo.surface_intersections(sph,cyl)\n"
      "zs=sorted(c.CircleParams[2] for c in circles if c.IsCircle())\n"
      "tangent,_=geo.surface_intersections(cyl,geo.plane(sw,(.02,0,0),(1,0,0),reference=(0,1,0)))\n"
      "contact=[list(c.LineParams) for c in tangent if c.IsLine()]")
    loops = r("loops")
    assert len(loops) == 2
    assert all(closed < 1e-12 and err < 1e-12 for closed, err, _ in loops)
    assert sorted(tuple(side) for _, _, side in loops) == [(-1.0,), (1.0,)]
    assert r("zs") == pytest.approx([-math.sqrt(5e-4), math.sqrt(5e-4)])
    assert r("len(tangent)") == 1
    contact = r("contact")[0]
    assert contact[:3] == pytest.approx([.02, 0, 0], abs=1e-12) and abs(contact[5]) == pytest.approx(1)


def test_curve_on_surface_is_refused(r):
    """A line lying in a plane, or along a cylinder generator, comes back natively as its two end
    points with UV (-1, -1); curve_surface_intersections raises instead of reporting crossings.
    A line crossing the plane still gives its single hit."""
    r("from swpy import geometry as geo\nmsgs=[]\n"
      "for sf,ln,b in ((geo.plane(sw,(0,0,0),(0,0,1)),geo.line(sw,(0,0,0),(1,0,0)),((-.01,0,0),(.01,0,0))),\n"
      "                (geo.cylindrical_surface(sw,(0,0,0),.02),geo.line(sw,(.02,0,0),(0,0,1)),((.02,0,-.01),(.02,0,.01)))):\n"
      "    try:\n        geo.curve_surface_intersections(sf,ln,bounds=b)\n        msgs.append(None)\n"
      "    except FeatureError as e:\n        msgs.append(str(e))\n"
      "hit=geo.curve_surface_intersections(geo.plane(sw,(0,0,0),(0,0,1)),geo.line(sw,(0,0,-.01),(0,0,1)),bounds=((0,0,-.01),(0,0,.01)))")
    assert all(m and "lies on the surface" in m for m in r("msgs"))
    hit = r("hit")
    assert len(hit) == 1 and hit[0][0] == pytest.approx([0, 0, 0], abs=1e-12)


@pytest.mark.shared_doc
def test_closest_point_on_trimmed_face(r):
    """Right half of an R20 cylinder, 20 mm high: from outside, face and surface agree; from behind
    (x < 0) the face gives its boundary line at (0, 20), the surface the far side; above the top,
    the face's top edge. Non-finite or 2D points are refused before the native call."""
    r(based("cpf", NEW_PART.format(name="cpf") + "opened.append(cpf)\n"
            "with cpf.sketch(cpf.planes.front) as s0:\n    s0.arc((0,0),(0,-20*mm),(0,20*mm))\n    s0.line((0,20*mm),(0,-20*mm))\n"
            "cpf.extrude(s0,20*mm)\n") +
      "from swpy import geometry as geo\nface=cpf.faces.cylindrical()[0]\nsurf=face.GetSurface()\nout={}\n"
      "for k,p in {'outside':(30*mm,5*mm,10*mm),'behind':(-30*mm,5*mm,10*mm),'above':(10*mm,10*mm,50*mm)}.items():\n"
      "    out[k]=([x/mm for x in geo.closest_point(face,p)],[x/mm for x in geo.closest_point(surf,p)])\n"
      "bad=[]\nfor p in ((float('nan'),0,0),(0,0),(float('inf'),0,0)):\n"
      "    try:\n        geo.closest_point(face,p)\n    except ValueError:\n        bad.append(True)")
    out = r("out")
    s = 20 / math.hypot(30, 5)
    assert out["outside"][0] == pytest.approx([30 * s, 5 * s, 10]) and out["outside"][1] == pytest.approx(out["outside"][0])
    assert out["behind"][0] == pytest.approx([0, 20, 10], abs=1e-6) and out["behind"][1] == pytest.approx([-30 * s, 5 * s, 10])
    assert out["above"][0] == pytest.approx([20 / math.sqrt(2), 20 / math.sqrt(2), 20]) and out["above"][1][2] == pytest.approx(50)
    assert r("bad") == [True, True, True]


# --- surface trim: views, occlusion, failed picks, removing the picked region, repeated trims (U09) -

@pytest.mark.shared_doc
@pytest.mark.parametrize("args,areas", [
    ("[(2*mm,2*mm,0)]", [100 * math.pi, 3600]),
    ("[(2*mm,2*mm,0)],view='*Front'", [100 * math.pi, 3600]),
    ("[(2*mm,2*mm,0)],view='*Back'", [100 * math.pi, 3600]),
    ("[(2*mm,2*mm,0)],remove=True", [1600 - 100 * math.pi, 3600]),
    ("[(15*mm,15*mm,0)],remove=True", [100 * math.pi, 3600]),
    ("[(2*mm,2*mm,0)],view='*Top'", None),
    ("[(100*mm,100*mm,0)]", None),
])
def test_surface_trim_views_and_picks(r, args, areas):
    """A 40 x 40 sheet on the front plane, trimmed by an R10 circle sketch, with a 60 x 60 sheet
    10 mm in front of it (it hides the target in the front view): the 3D pick still trims only the
    target; remove=True removes the picked region. Edge-on (top view) or off-sheet picks fail with
    the model unchanged."""
    r(based("st", NEW_PART.format(name="st") + "opened.append(st)\n"
            "with st.sketch(st.planes.front) as s0:\n    s0.rect((0,0),40*mm,40*mm)\nst.planar_surface(s0)\n"
            "with st.sketch(st.offset_plane(st.planes.front,10*mm)) as s1:\n    s1.rect((0,0),60*mm,60*mm)\nst.planar_surface(s1)\n") +
      "with st.sketch(st.planes.front) as c:\n    c.circle((0,0),10*mm)\n"
      f"try:\n    st.surface_trim(c,{args})\n    msg=None\nexcept FeatureError as e:\n    msg=str(e)\n"
      "areas=sorted(sum(x.GetArea() for x in b.GetFaces())/mm**2 for b in st.bodies(False))")
    if areas is None:
        assert "surface trim failed" in r("msg")
        assert r("areas") == pytest.approx([1600, 3600])
    else:
        assert r("msg") is None
        assert r("areas") == pytest.approx(sorted(areas))


@pytest.mark.shared_doc
def test_surface_trim_repeated(r):
    """Two trims in a row on one sheet: keep the inside of an R15 circle, then remove an R5 circle
    at its centre - an R15 disc with an R5 hole; both rebuild."""
    r(based("st2", NEW_PART.format(name="st2") + "opened.append(st2)\n"
            "with st2.sketch(st2.planes.front) as s0:\n    s0.rect((0,0),40*mm,40*mm)\nst2.planar_surface(s0)\n") +
      "with st2.sketch(st2.planes.front) as c1:\n    c1.circle((0,0),15*mm)\nst2.surface_trim(c1,[(0,0,0)])\n"
      "with st2.sketch(st2.planes.front) as c2:\n    c2.circle((0,0),5*mm)\nst2.surface_trim(c2,[(0,0,0)],remove=True)\n"
      "area=sum(x.GetArea() for b in st2.bodies(False) for x in b.GetFaces())/mm**2\nok=st2.doc.ForceRebuild3(False)")
    assert r("area") == pytest.approx(225 * math.pi - 25 * math.pi)
    assert r("ok") is True


# --- extrude second direction: offset, translate, vertex, body, next (F01) ---------------------------

@pytest.mark.shared_doc
@pytest.mark.parametrize("args,z", [
    ("until2=top(),offset2=2*mm", [12, 25]), ("until2=top(),offset2=-2*mm", [8, 25]),
    ("until2=top(),offset2=2*mm,translate2=True", [12, 25]),
    ("until2=top_vertex(),end2='vertex'", [10, 25]), ("until2=body_a(),end2='body'", [10, 25]),
    ("end2='next'", [10, 25])])
def test_extrude_second_direction_ends(r, args, z):
    """R3 cylinder from the plane z = 20, 5 mm up (to 25) and down to block A's top (z = 10) as a
    separate body: offset2 stops short (+) or runs past (-) - natively only with
    OffsetFromSurface, UpToSurface ignores the distance -, and the down end at A's top vertex,
    body or the next face."""
    r(based("ends", ENDS, key="endsFalse") +
      "top_vertex=lambda: next(v for e in top().GetEdges() for v in (e.GetStartVertex(),) if v is not None)\n"
      "body_a=lambda: [b for b in ends.bodies() if b.GetBodyBox()[5]<15*mm][0]\n"
      f"with ends.sketch(p20) as s:\n    s.circle((0,0),3*mm)\nf=ends.extrude(s,5*mm,both=True,merge=False,{args})\n"
      "new=[b for b in ends.bodies() if abs(b.GetBodyBox()[5]-25*mm)<1e-9][0]\nz=[new.GetBodyBox()[2]/mm,new.GetBodyBox()[5]/mm]")
    assert r("z") == pytest.approx(z, abs=1e-9)
    assert r("ends.doc.ForceRebuild3(False)") is True


@pytest.mark.shared_doc
@pytest.mark.parametrize("args,removed", [
    ("10*mm,both=True,end2='through_next'", 30), ("10*mm,both=True,end2='vertex',until2=bottom_vertex()", 30),
    ("10*mm,both=True,depth2=5*mm", 15), ("10*mm,both=True", 10)])
def test_cut_second_direction_ends(r, args, removed):
    """R3 cut from the plane z = 20 inside a 40 mm block: 10 mm one way and through the next face
    (z = 0) or to a bottom vertex the other way (30 mm in all), against blind 10 + 5 and a
    symmetric 10 (cylinder length in mm; volume / 9 pi)."""
    r(based("cb", NEW_PART.format(name="cb") + "opened.append(cb)\n"
            "with cb.sketch(cb.planes.front) as s0:\n    s0.rect((0,0),20*mm,20*mm)\ncb.extrude(s0,40*mm)\n"
            "p20=cb.offset_plane(cb.planes.front,20*mm)\n"
            "bottom_vertex=lambda: next(v for e in cb.faces.normal(-Z).largest().GetEdges() for v in (e.GetStartVertex(),) if v is not None)\n") +
      f"v0=cb.mass['volume']\nwith cb.sketch(p20) as s:\n    s.circle((0,0),3*mm)\ncb.cut(s,{args})\n"
      "removed=(v0-cb.mass['volume'])/mm**3/(9*math.pi)")
    assert r("removed") == pytest.approx(removed)


# --- documents: new, open, activate, close; units; material; deleting features ---------------------

@pytest.mark.parametrize("units", ["mm", "cm", "m", "inch"])
def test_new_part_units(r, units):
    """A new part in each unit system (the default template uses inches): the unit system reads
    back, a 10 mm cube is 1000 mm3 whatever the units (the API stays SI), and changing the units
    later reads back too."""
    r(f"p=Model.new_part(units={units!r})\nopened.append(p)\n"
      "with p.sketch(p.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,10*mm))\np.extrude(s,10*mm)\n"
      "got=[p.units,round(p.mass['volume']/mm**3,6)]\np.units='mm'\ngot.append(p.units)\n"
      "a=Model.new_assembly(units='mm')\nopened.append(a)\ngot+=[a.is_assembly,a.units]")
    assert r("got") == [units, 1000, "mm", True, "mm"]


def test_open_activate_close(r):
    """A part saved and closed is gone from the open documents; Model.open brings it back with the
    same volume, a second open returns the same document, activate makes it active. Unsaved
    changes refuse close() until save=True or discard=True; a missing file raises."""
    r("p=Model.new_part(units='mm')\n"
      "with p.sketch(p.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,20*mm))\np.extrude(s,5*mm)\n"
      "path=p.save(os.path.join(out,'doc_roundtrip.SLDPRT'))\ntitle=p.title\np.close()\n"
      "titles=lambda: [d.GetTitle() for d in documents._open_docs()]\n"
      "from swpy import documents\ngone=title not in titles()\n"
      "q=Model.open(path)\nopened.append(q)\nagain=Model.open(path).title==q.title\n"
      "other=Model.new_part()\nopened.append(other)\nq.activate()\nactive=sw.ActiveDoc.GetTitle()==q.title\n"
      "q.globals['W']=3*mm\nerrs=[]\n"
      "for call in (lambda: q.close(), lambda: Model.open(os.path.join(out,'missing.SLDPRT'))):\n"
      "    try:\n        call()\n    except (FeatureError, FileNotFoundError) as e:\n        errs.append(type(e).__name__)\n"
      "still=q.title in titles()\nq.close(save=True)\nopened.remove(q)\n"
      "q2=Model.open(path)\nopened.append(q2)\nkept=round(q2.globals['W']/mm,9)\n"
      "q2.globals['W']=4*mm\nq2.close(discard=True)\nopened.remove(q2)\n"
      "q3=Model.open(path)\nopened.append(q3)\n"
      "got=[gone,round(q3.mass['volume']/mm**3,6),again,active,errs,still,kept,round(q3.globals['W']/mm,9)]")
    assert r("got") == [True, 1000, True, True, ["FeatureError", "FileNotFoundError"], True, 3, 3]


def test_material(r):
    """Plain Carbon Steel on a 10 mm cube: density 7800 kg/m3, mass 7.8 g; an unknown name or a
    material from another database raises with the steel kept; None removes it (default density
    1000); 'all' sets every configuration. materials() reads the installed databases."""
    r("p=Model.new_part(units='mm')\nopened.append(p)\n"
      "with p.sketch(p.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,10*mm))\np.extrude(s,10*mm)\n"
      "got=[p.material]\np.material='Plain Carbon Steel'\n"
      "got+=[p.material,round(p.mass['density'],6),round(p.mass['mass']*1000,9)]\nerrs=[]\n"
      "for name,db in (('Plain Carbon Stel',None),('Plain Carbon Steel','Custom Materials')):\n"
      "    try:\n        p.set_material(name,database=db)\n    except ValueError as e:\n        errs.append(str(e))\n"
      "got+=[p.material,round(p.mass['density'],6)]\n"
      "p.material=None\ngot+=[p.material,round(p.mass['density'],6)]\n"
      "p.add_configuration('Second')\np.set_material('Copper',configuration='all')\n"
      "got+=[sorted(p.doc.GetMaterialPropertyName2(c)[0] for c in p.configurations())]\n"
      "mats=Model.materials('SOLIDWORKS Materials')\n"
      "steel=[x for x in mats if x['name']=='Plain Carbon Steel'][0]\n"
      "got+=[len(mats)>100,steel['density'],steel['category']]")
    got = r("got")
    assert got == [None, "Plain Carbon Steel", 7800, 7.8, "Plain Carbon Steel", 7800, None, 1000,
                   ["Copper", "Copper"], True, 7800, "Steel"]
    errs = r("errs")
    assert len(errs) == 2 and "Plain Carbon Steel" in errs[0] and "Custom Materials" in errs[1]


@pytest.mark.parametrize("mode,deleted", [
    ("refused", None),
    ("children", ["Boss-Extrude1", "Sketch2", "Cut-Extrude1"]),
    ("absorbed", ["Sketch1", "Boss-Extrude1", "Sketch2", "Cut-Extrude1"]),
    ("leaf", ["Cut-Extrude1"]), ("leaf_absorbed", ["Sketch2", "Cut-Extrude1"]),
    ("sketch", ["Sketch2", "Cut-Extrude1"]), ("plane", None)])
def test_delete_features(r, mode, deleted):
    """A block with a hole cut from a sketch on its top face. Deleting the block extrusion alone is
    refused (the sketch on its face and the cut depend on it), nothing changes; children=True takes
    them too, absorbed=True its own sketch as well. The cut is a leaf (by name, or with its sketch);
    a Sketch object goes with the cut that uses it. The front plane is built in: refused."""
    call = {"refused": "f", "children": "f,children=True", "absorbed": "[f],children=True,absorbed=True",
            "leaf": "'Cut-Extrude1'", "leaf_absorbed": "c,absorbed=True", "sketch": "s2,children=True",
            "plane": "p.planes.front,children=True"}[mode]
    r("p=Model.new_part(units='mm')\nopened.append(p)\n"
      "with p.sketch(p.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,10*mm))\nf=p.extrude(s,10*mm)\n"
      "top=[x for x in p.faces if abs(x.Normal[2]-1)<1e-9][0]\n"
      "with p.sketch(top) as s2:\n    s2.circle((5*mm,5*mm),2*mm)\nc=p.cut(s2)\n"
      "n=len(p.features())\nerr=None\n"
      f"try:\n    gone=p.delete_features({call})\nexcept FeatureError as e:\n    err=str(e)\n    gone=None\n"
      "got=[gone,len(p.features())-n,len(p.problems())]")
    got = r("got")
    if deleted is None:
        assert got == [None, 0, 0]
        assert ("depend" if mode == "refused" else "built-in") in r("err")
    else:
        assert got == [deleted, -len(deleted), 0]


def test_delete_mate(r):
    """A mate is a subfeature of the Mates folder: delete_features removes it (it was refused as
    built-in when only top-level features were looked at)."""
    r("p=Model.new_part(units='mm')\n"
      "with p.sketch(p.planes.front) as s:\n    s.corner_rect((0,0),(10*mm,10*mm))\np.extrude(s,10*mm)\n"
      "path=p.save(os.path.join(out,'mate_block.SLDPRT'))\np.close()\n"
      "a=Model.new_assembly(units='mm')\nopened.append(a)\n"
      "c1=a.add_component(path)\nc2=a.add_component(path,(0.05,0,0))\n"
      "mt=a.mate(a.component_planes(c1).right,a.component_planes(c2).right,'coincident')\n"
      "name=mt.Name\nn=len(a.mates())\ngot=[a.delete_features(mt)==[name],n-len(a.mates())]")
    assert r("got") == [True, 1]


# --- sheet metal: edge and miter flanges, hems, bends, convert, break corner, flat pattern (B44) ----

SM_PLATE = ("p=Model.new_part(units='mm')\nopened.append(p)\n"
            "with p.sketch(p.planes.front) as s0:\n    s0.corner_rect((0,0),(60*mm,40*mm))\n"
            "p.base_flange(s0,2*mm,1*mm)\nv0=p.mass['volume']\n"
            "box=lambda: [round(x/mm,4) for x in p.bodies()[0].GetBodyBox()]\n"
            "grew=lambda: round((p.mass['volume']-v0)/mm**3,3)\n"
            "def top_edge():\n"
            "    return next(e for e in p.edges if e.GetCurve().IsLine() and all(abs(q[1]-.04)<1e-9 and abs(q[2])<1e-9\n"
            "                for q in (e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint())))\n"
            "def right_edge():\n"
            "    return next(e for e in p.edges if e.GetCurve().IsLine() and all(abs(q[0]-.06)<1e-9 and abs(q[2])<1e-9\n"
            "                for q in (e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint())))\n"
            "corner_edges=lambda: [e for e in p.edges if e.GetCurve().IsLine() and abs(abs(e.GetCurve().LineParams[5])-1)<1e-9]\n")


@pytest.mark.parametrize("call,top,y,added", [
    ("15*mm", 13, 40, 1456.991), ("15*mm,length_from='inner'", 15, 40, 1696.991),
    ("15*mm,length_from='tangent'", 13, 40, 1456.991),
    ("15*mm,position='outside'", 13, 42, 1696.991), ("15*mm,position='bend_outside'", 13, 43, 1816.991),
    ("15*mm,bend_radius=3*mm", 13, 40, 1353.982), ("15*mm,math.radians(60),length_from='inner'", 12.9904, 46.9226, None)])
def test_edge_flange(r, call, top, y, added):
    """A 90 degree flange on the 60 mm top edge of a 60 x 40 x 2 plate (top face z = 0, R1): length 15
    from the outer virtual sharp ends 13 above the top face (15 from the bottom), from the inner one 15
    (the tangent at 90 degrees is the outer sharp). Material inside: the bend (centre y 37, z 1, R1..R3)
    replaces 3 mm of plate, added = 60 (2 (top-1) + 2 pi - 6); with R3 (centre y 35, z 3) 60 (2 (top-3)
    + 4 pi - 10). outside / bend_outside move the flange out by t / t + r. At 60 degrees the inner
    length 15 rises 15 sin 60."""
    r(SM_PLATE + f"f=p.edge_flange(top_edge(),{call})\ngot=[f.GetTypeName2(),grew(),box()]")
    kind, grown, bx = r("got")
    assert kind == "EdgeFlange" and bx == pytest.approx([0, 0, -2, 60, y, top], abs=1e-4)
    if added is not None:
        assert grown == pytest.approx(added, abs=1e-3)
    if "radius" not in call and "position" not in call and added is not None:
        assert grown == pytest.approx(60 * (2 * (top - 1) + 2 * math.pi - 6), abs=1e-3)
    if "bend_radius" in call:
        assert grown == pytest.approx(60 * (2 * (top - 3) + 4 * math.pi - 10), abs=1e-3)


@pytest.mark.parametrize("position,box", [("inside", [0, 0, -2, 60, 40, 15]), ("outside", [0, 0, -2, 62, 42, 15])])
def test_edge_flange_two_edges(r, position, box):
    """One edge flange on the top and right edges (inner length 15): both rise 15, outside moves both
    out by t. Other length references are refused before anything is made (SOLIDWORKS sizes the
    second edge from its profile, i.e. the inner sharp)."""
    r(SM_PLATE + "es=[top_edge(),right_edge()]\n"
      f"f=p.edge_flange(es,15*mm,length_from='inner',position={position!r})\n"
      "got=[f.GetTypeName2(),box()]\nn=len(p.features())\n"
      "try:\n    p.edge_flange(es,15*mm)\n    err=None\nexcept ValueError as e:\n    err=str(e)\n"
      "after=len(p.features())-n")
    assert r("got") == ["EdgeFlange", box]
    assert "inner" in r("err") and r("after") == 0


@pytest.mark.parametrize("edges", ["top_edge()", "[top_edge(),right_edge()]"])
def test_miter_flange(r, edges):
    """A 15 mm open profile on the right plane (normal to the top edge at its start x = 0) run along
    the top edge: the same flange as an inner-length edge flange (rises 15, adds 1696.991 mm3); along
    the top and right edges a second flange is mitred in at the corner."""
    r(SM_PLATE + "with p.sketch(p.planes.right) as s:\n    s.line((0,40*mm),(-15*mm,40*mm))\n"
      f"f=p.miter_flange(s,{edges})\ngot=[f.GetTypeName2(),grew(),box()]")
    kind, grown, bx = r("got")
    assert kind == "SMMiteredFlange" and bx == pytest.approx([0, 0, -2, 60, 40, 15], abs=1e-4)
    if edges == "top_edge()":
        assert grown == pytest.approx(1696.991, abs=1e-3)
    else:
        assert 1696.991 + 30 * 2 * 15 < grown < 1696.991 + 40 * 2 * 15


@pytest.mark.parametrize("call,top,y,added", [
    ("'open',length=6*mm,gap=1*mm", 3, 40, 685.487), ("'closed',length=6*mm", 2.1, 40, 623.841),
    ("'tear_drop',angle=math.radians(200),radius=2*mm", 6, 40, 2113.745),
    ("'rolled',angle=math.radians(200),radius=3*mm", 8, 40, 1075.516),
    ("'open',length=6*mm,gap=1*mm,outside=True", 3, 42.5, 985.487)])
def test_hem(r, call, top, y, added):
    """Hems on the top edge of the plate (t 2): an open hem folds back over the top face gap + t = 3
    high, a closed one t + 0.1; a tear drop or rolled hem of radius r stands 2 r + t high (6, 8);
    outside=True moves the hem out of the face."""
    r(SM_PLATE + f"f=p.hem(top_edge(),{call})\ngot=[f.GetTypeName2(),grew(),box()]")
    kind, grown, bx = r("got")
    assert kind == "Hem" and bx == pytest.approx([0, 0, -2, 60, y, top], abs=1e-4)
    assert grown == pytest.approx(added, abs=1e-3)


@pytest.mark.parametrize("fixed,call,box", [
    ("(50*mm,20*mm,0)", "", [30, 0, -2, 60, 40, 30.8584]), ("(10*mm,20*mm,0)", "", [0, 0, -2, 30, 40, 30.8584]),
    ("(10*mm,20*mm,0)", ",math.pi/4", [0, 0, -2, 51.8598, 40, 21.2741]),
    ("(10*mm,20*mm,0)", ",reverse=True", [0, 0, -32.8584, 30, 40, 0]),
    ("(10*mm,20*mm,0)", ",position='centerline'", [0, 0, -2, 31.4292, 40, 29.4292]),
    ("(10*mm,20*mm,9*mm)", "", None)])
def test_sketched_bend(r, fixed, call, box):
    """A line across the plate at x = 30 on its top face: the half with the fixed point stays, the
    other turns up 90 degrees (or 45, or down with reverse), the volume unchanged; centerline puts the
    bend's middle on the line. A fixed point off the faces (9 mm above) is refused: no feature."""
    r(SM_PLATE + "top=[f for f in p.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
      "with p.sketch(top) as s:\n    s.line((30*mm,-5*mm),(30*mm,45*mm))\nn=len(p.features())\n"
      f"try:\n    f=p.sketched_bend(s,{fixed}{call})\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "got=[len(p.features())-n,grew(),box()]")
    if box is None:
        assert "not on a face" in r("err") and r("got") == [0, 0, [0, 0, -2, 60, 40, 0]]
    else:
        assert r("err") is None and r("f.GetTypeName2()") == "SM3dBend"
        n, grown, bx = r("got")
        assert grown == pytest.approx(0, abs=1e-3) and bx == pytest.approx(box, abs=1e-4)


@pytest.mark.parametrize("edges,volume,flat", [
    (4, 11185.555, [-17.1416, -17.1416, 0, 77.1416, 57.1416, 2]), (2, None, [-17.1416, 0, 0, 60, 57.1416, 2]),
    (0, 4800, [0, 0, 0, 60, 40, 2])])
def test_convert_to_sheet_metal(r, edges, volume, flat):
    """A 60 x 40 x 20 block converted from its bottom face (t 2, R1): the bottom becomes the base and
    the walls at the chosen bottom edges become flanges (four: an open box ripped at the corners).
    Flattened, each wall (17 flat + bend allowance pi/2 (1 + 0.5 x 2), less the 3 mm the bend takes
    off the base) lies 17.1416 beyond the block's edge; with no bend edges only the 60 x 40 x 2 base
    is left."""
    r("p=Model.new_part(units='mm')\nopened.append(p)\n"
      "with p.sketch(p.planes.front) as s0:\n    s0.corner_rect((0,0),(60*mm,40*mm))\np.extrude(s0,20*mm)\n"
      "bottom=[f for f in p.faces if abs(f.Normal[2]+1)<1e-9][0]\n"
      f"es=sorted(bottom.GetEdges(),key=lambda e: e.GetStartVertex().GetPoint()[0]+e.GetEndVertex().GetPoint()[0])[:{edges}]\n"
      "f=p.convert_to_sheet_metal(bottom,2*mm,1*mm,bend_edges=es)\n"
      "vol=round(p.mass['volume']/mm**3,3)\np.flatten()\n"
      "flat=[round(x/mm,4) for x in p.bodies()[0].GetBodyBox()]\np.flatten(False)\ngot=[f.GetTypeName2(),p.flattened]")
    assert r("got") == ["SolidToSheetMetal", False]
    if volume is not None:
        assert r("vol") == pytest.approx(volume, abs=1e-3)
    if edges == 2:
        flat = [-17.1416, 0, 0, 60, 57.1416, 2] if r("flat")[1] == 0 else [0, -17.1416, 0, 77.1416, 40, 2]
    assert r("flat") == pytest.approx(flat, abs=1e-4)


@pytest.mark.parametrize("formed", [True, False])
def test_lofted_bend(r, formed):
    """Lofted bend between 350 degree arcs R20 (top plane) and R10 (30 mm above), t 1 inside: formed, a
    conical shell, volume t x slant x angle x mean mid-surface radius (the radii shrink by t h / slant);
    bent, flat facets a little smaller."""
    r("p=Model.new_part(units='mm')\nopened.append(p)\npl=p.offset_plane(p.planes.top,30*mm)\na=math.radians(5)\n"
      "with p.sketch(p.planes.top) as s1:\n    s1.arc((0,0),(20*mm*math.cos(a),20*mm*math.sin(a)),(20*mm*math.cos(-a),20*mm*math.sin(-a)))\n"
      "with p.sketch(pl) as s2:\n    s2.arc((0,0),(10*mm*math.cos(a),10*mm*math.sin(a)),(10*mm*math.cos(-a),10*mm*math.sin(-a)))\n"
      f"f=p.lofted_bend([s1,s2],1*mm,formed={formed!r})\nvol=p.mass['volume']/mm**3")
    slant = math.sqrt(30 ** 2 + 10 ** 2)
    exact = slant * math.radians(350) * (15 - 30 / slant / 2)
    assert r("f.GetTypeName2()") == "LoftedBend"
    if formed:
        assert r("vol") == pytest.approx(exact, abs=1e-2)
    else:
        assert 0.85 * exact < r("vol") < exact


@pytest.mark.parametrize("kind,removed", [("fillet", 2 * (25 - 25 * math.pi / 4)), ("chamfer", 2 * 12.5)])
def test_break_corner(r, kind, removed):
    """A 5 mm break corner on one corner edge of the plate removes a 5 x 5 square less a quarter circle
    (fillet) or a right triangle (chamfer) through the 2 mm thickness."""
    r(SM_PLATE + f"f=p.break_corner(corner_edges()[0],5*mm,{kind!r})\ngot=[f.GetTypeName2(),grew()]")
    kind_, grown = r("got")
    assert kind_ == "BreakCorner" and grown == pytest.approx(-removed, abs=1e-3)


def _dxf_lines(path):
    lines = [x.strip() for x in open(path, errors="ignore").read().split("\n")]
    i, out = lines.index("ENTITIES"), []
    while i < len(lines) - 1:
        if lines[i] == "0" and lines[i + 1] == "ENDSEC":
            break
        if lines[i] == "0" and lines[i + 1] == "LINE":
            j, d = i + 2, {}
            while lines[j] != "0":
                d.setdefault(lines[j], lines[j + 1])
                j += 2
            out.append(tuple(round(float(d[k]), 4) for k in ("10", "20", "11", "21")))
            i = j
        else:
            i += 1
    return out


def test_flat_pattern_export(r):
    """The plate with a 15 mm (outer) edge flange folded and flat: flat it is 60 x (37 + 12 + pi/2 x
    (1 + 0.5 x 2)) = 60 x 52.1416. Export needs a saved part; the DXF holds that outline, plus with
    bend_lines the bend line across the middle of the bend, 37 + pi/2 from the base's free edge."""
    r(SM_PLATE + "p.edge_flange(top_edge(),15*mm)\ngot=[p.flattened]\np.flatten()\ngot+=[p.flattened,box()]\n"
      "p.flatten(False)\ngot+=[p.flattened,box()]\n"
      "try:\n    p.export_flat_pattern(os.path.join(out,'sm_flat.dxf'))\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "p.save(os.path.join(out,'sm_flat.SLDPRT'))\n"
      "paths=[p.export_flat_pattern(os.path.join(out,'sm_flat.dxf')),\n"
      "       p.export_flat_pattern(os.path.join(out,'sm_flat_plain.dxf'),bend_lines=False)]")
    assert r("got") == [False, True, [0, 0, -2, 60, 52.1416, 0], False, [0, 0, -2, 60, 40, 13]]
    assert "save the part" in r("err")
    with_bends, plain = (_dxf_lines(x) for x in r("paths"))
    w = 52.1416
    outline = {(0, -w, 60, -w), (0, 0, 60, 0), (60, -w, 60, 0), (0, 0, 0, -w)}
    assert set(plain) == outline
    (bend,) = set(with_bends) - outline
    assert sorted(bend[0::2]) == [0, 60] and bend[1] == bend[3] and abs(bend[1]) == pytest.approx(37 + math.pi / 2, abs=1e-4)


# --- motion studies: motors, calculation, poses over time (B45) ---------------------------------------

MOTION_ASM = ("from swpy import motion\n"
              "pp=Model.new_part(units='mm')\nopened.append(pp)\n"
              "with pp.sketch(pp.planes.front) as s0:\n    s0.circle((0,0),10*mm)\npp.extrude(s0,10*mm)\n"
              "pin=pp.save(os.path.join(out,'motion_pin.SLDPRT'))\npp.close()\nopened.remove(pp)\n"
              "a=Model.new_assembly(units='mm')\nopened.append(a)\n"
              "c1=a.add_component(pin,(0,0,0))\nc2=a.add_component(pin,(0.05,0.02,0.03))\n"
              "cyl=lambda c: [f for f in a.faces.radius(10*mm) if f.GetComponent()==c][0]\n"
              "top=lambda c: max((f for f in a.faces if f.GetComponent()==c and f.GetSurface().IsPlane()),key=lambda f: f.GetBox()[5])\n"
              "a.mate(cyl(c1),cyl(c2),'concentric')\nstart=list(c2.Transform2.ArrayData)\n")


@pytest.mark.parametrize("call,angles", [
    ("10.0", {0.25: -2.5, 0.5: 2 * math.pi - 5, 1.0: 4 * math.pi - 10}),
    ("1.0,reverse=True", {0.5: 0.5, 1.0: 1.0, 2.0: 2.0}),
    ("distance=1.0,start=0.5,duration=1.0", {0.25: 0.0, 0.5: 0.0, 2.0: -1.0}),
    ("amplitude=0.5,frequency=1.0", {0.5: None, 1.0: 0.0, 2.0: 0.0})])
def test_motion_rotary_motor(r, call, angles):
    """A pin concentric with a fixed pin, driven by a rotary motor on its cylinder face in a Basic
    Motion study (2 s): 10 rad/s turns it -2.5 rad by 0.25 s (the native sense about +Z is negative;
    reverse turns it positive); a distance motor waits until 0.5 s and ends 1 rad on; an oscillating
    motor is back near 0 (0.01) after each 1 s period, between 0 and -0.5 in it. In-between positions
    of the last two vary between calculations (Basic Motion's own profile, 16 frames/s): only end
    points are checked. Angles from the component transforms (the native results object reads 0 in Basic Motion).
    Closing the study puts the pin back."""
    r(MOTION_ASM + "st=a.motion_study('Spin')\n"
      f"m=st.motor(cyl(c2),{call})\nst.duration=2.0\nst.calculate()\n"
      f"P=st.poses({sorted(angles)!r},[c2])\n"
      "got=[m.GetTypeName2(),[motion.rotation_about(start,x['transforms'][c2.Name2],(0,0,1)) for x in P],\n"
      "     [x['transforms'][c2.Name2][9:12] for x in P]]\n"
      "st.close()\nback=max(abs(x-y) for x,y in zip(start,c2.Transform2.ArrayData))")
    kind, got, origins = r("got")
    assert kind == "AEMRotationalMotor"
    for t, value in zip(sorted(angles), got):
        if angles[t] is None:
            assert -0.5 - 1e-3 < value < -0.1
        else:
            tolerance = 0.02 if "amplitude" in call else 1e-4
            assert value == pytest.approx(math.remainder(angles[t], 2 * math.pi), abs=tolerance)
    assert all(o == pytest.approx([0, 0, 0.025], abs=1e-6) for o in origins)
    assert r("back") < 1e-9


def test_motion_linear_motor(r):
    """A linear motor on the top face of the concentric pin moves it along the shared axis (the face
    normal, +Z) at 10 mm/s: 5, 10, 20 mm after 0.5, 1, 2 s (the integrator keeps it within 2 um); the
    pin does not turn."""
    r(MOTION_ASM + "st=a.motion_study()\nm=st.motor(top(c2),0.01,linear=True)\nst.duration=2.0\nst.calculate()\n"
      "P=st.poses([0,0.5,1.0,2.0],['motion_pin-2'])\n"
      "got=[m.GetTypeName2(),[(x['transforms']['motion_pin-2'][11]-start[11])/mm for x in P],\n"
      "     [motion.rotation_about(start,x['transforms']['motion_pin-2'],(0,0,1)) for x in P]]")
    kind, rise, turn = r("got")
    assert kind == "AEMLinearMotor"
    assert rise == pytest.approx([0, 5, 10, 20], abs=2e-3)
    assert turn == pytest.approx([0] * 4, abs=1e-9)


def test_motion_study_management(r):
    """Studies are named and found again with their motors and duration; a new study starts from the
    model positions (not another study's time); a study's later motor is returned although the native
    CreateFeature gives None or an earlier motor for it; delete removes a study; end-of-study results
    of a Basic Motion study (zeros natively), times outside the duration and parts are refused."""
    r(MOTION_ASM + "st=a.motion_study('Spin')\nst.motor(cyl(c2),10.0)\nst.duration=1.0\nst.calculate()\nst.poses([0.5])\n"
      "st2=a.motion_study('Two')\nst2.motor(cyl(c2),1.0)\nm2=st2.motor(top(c2),0.01,linear=True)\n"
      "got=[a.motion_studies(),list(c2.Transform2.ArrayData)==start,len(st2.motors()),m2.GetTypeName2()]\n"
      "st2.delete()\nagain=a.motion_study('Spin')\ngot+=[a.motion_studies(),len(again.motors()),again.duration]\n"
      "errs=[]\n"
      "for call in (lambda: again.end_state(c2),lambda: again.poses([1.5]),lambda: pp.motion_study()):\n"
      "    try:\n        call()\n        errs.append(None)\n    except Exception as e:\n        errs.append(type(e).__name__)\n"
      "got+=[a.motion_studies(),errs]")
    got = r("got")
    assert got[:4] == [["Motion Study 1", "Spin", "Two"], True, 2, "AEMLinearMotor"]
    assert got[4:] == [["Motion Study 1", "Spin"], 1, 1.0, ["Motion Study 1", "Spin"],
                       ["FeatureError", "ValueError", "TypeError"]]



ANALYSIS = ("try:\n    st=a.motion_study(kind='analysis')\n    skip=None\nexcept FeatureError as e:\n    skip=str(e)\n"
            "m=math.pi*0.01**2*0.01*1000\n"                  # the pin: R10 x 10, density 1000 kg/m3 (no material)
            "dz=lambda P: [(x['transforms'][c2.Name2][11]-start[11]) for x in P]\n")


def _analysis(r, code):
    r(MOTION_ASM + ANALYSIS + "if skip is None:\n" + "".join("    " + line + "\n" for line in code.split("\n")))
    if r("skip") is not None:
        pytest.skip(r("skip"))


@pytest.mark.parametrize("direction,sign", [("-z", -1), ("z", 1)])
def test_motion_analysis_gravity(r, direction, sign):
    """Motion Analysis (SOLIDWORKS Motion add-in): the concentric pin slides freely along Z and falls
    (or rises) g t2 / 2 under gravity - 196.133 mm after 0.2 s, 784.532 after 0.4. Poses snap down to
    the 25 frames/s output (0.3 s gives the 0.28 s frame). end_state: velocity g x 0.4 and acceleration
    g at the end, centre of mass 5 mm above the pin origin."""
    _analysis(r, f"st.gravity({direction!r})\nst.duration=0.4\nst.calculate()\n"
              "P=st.poses([0,0.2,0.3,0.4],[c2])\nend=st.end_state(c2)\n"
              "got=[st.kind,st.frame_rate,[x['time'] for x in P],dz(P),end]")
    kind, fps, times, fall, end = r("got")
    g = 9.80665
    assert kind == "analysis" and fps == 25 and times == pytest.approx([0, 0.2, 0.28, 0.4], abs=1e-12)
    assert fall == pytest.approx([sign * g * t * t / 2 for t in times], abs=1e-6)
    assert end["velocity"] == pytest.approx([0, 0, sign * g * 0.4], abs=1e-6)
    assert end["acceleration"] == pytest.approx([0, 0, sign * g], abs=1e-6)
    assert end["position"] == pytest.approx([0, 0, 0.025 + 0.005 + sign * g * 0.08], abs=1e-6)


@pytest.mark.parametrize("torque", [False, True])
def test_motion_analysis_force(r, torque):
    """A constant 0.1 N force on the pin's top face (along its normal) moves it F t2 / 2 m: 636.62 mm
    in 0.2 s for the 3.1416 g pin; a 1e-6 N m torque about its axis turns it T t2 / 2 I (I = m R2 / 2):
    0.1273 rad, ending at T t / I rad/s (end_state, converted from the native degrees)."""
    call = "st.force(cyl(c2),1e-6,torque=True)" if torque else "st.force(top(c2),0.1)"
    _analysis(r, f"f={call}\nst.duration=0.2\nst.calculate()\nP=st.poses([0,0.2],[c2])\nend=st.end_state(c2)\n"
              "got=[f.GetTypeName2(),dz(P)[-1],motion.rotation_about(start,P[-1]['transforms'][c2.Name2],(0,0,1)),\n"
              "     end['angular_velocity'],m]")
    kind, rise, turn, w, m = r("got")
    if torque:
        inertia = m * 0.01 ** 2 / 2
        assert kind == "AEMTorque" and abs(rise) < 1e-9
        assert abs(turn) == pytest.approx(1e-6 * 0.04 / (2 * inertia), rel=1e-6)
        assert abs(w[2]) == pytest.approx(1e-6 * 0.2 / inertia, rel=1e-6) and w[2] * turn > 0
    else:
        assert kind == "AEMLinearForce" and rise == pytest.approx(0.1 * 0.04 / (2 * m), rel=1e-6)
        assert turn == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("kind", ["analysis", "basic"])
def test_motion_spring(r, kind):
    """A 0.1 N/m spring from the fixed pin's top face to the free pin's bottom face, 20 mm apart,
    with a free length of 30 mm pushes the free pin up 10 (1 - cos w t) mm, w = sqrt(k / m) (no
    damping): Motion Analysis follows it to ~10 um at the 0.12, 0.28 and 0.56 s frames; Basic Motion
    (its own spring type) rises the same way but only roughly, and differently from run to run."""
    code = ("bottom=lambda c: min((f for f in a.faces if f.GetComponent()==c and f.GetSurface().IsPlane()),key=lambda f: f.GetBox()[2])\n"
            "sp=st.spring(top(c1),bottom(c2),0.1,0.03)\nst.duration=0.6\nst.calculate()\n"
            "P=st.poses([0,0.12,0.28,0.56],[c2])\ngot=[sp.GetTypeName2(),[x['time'] for x in P],dz(P),m]")
    if kind == "analysis":
        _analysis(r, code)
    else:
        r(MOTION_ASM + ANALYSIS.replace("kind='analysis'", "kind='basic'") + code)
    spring, times, rise, m = r("got")
    assert spring == "AEMLinearSpring"
    w = math.sqrt(0.1 / m)
    expected = [0.01 * (1 - math.cos(w * t)) for t in times]
    if kind == "analysis":
        assert rise == pytest.approx(expected, abs=2e-5)
    else:
        assert rise[0] == 0 and rise[1] < rise[2] < rise[3]
        assert 0.5 * expected[3] < rise[3] < 1.1 * expected[3]   # 13.4 to 17.9 mm seen for 20


def test_motion_analysis_history(r):
    """history() records every solver step (~1.6 ms) of a Motion Analysis study, where the native
    results give only the end after the calculation: a 0.1 N force pushes the pin along its axis F t2 /
    2 m with speed F t / m at each step, while its mate carries its weight (gravity -Y) with a torque
    about the origin that grows with the pin's height. The last step agrees with end_state; history
    needs something to record."""
    _analysis(r, "st.gravity('-y')\nst.force(top(c2),0.1)\nst.duration=0.2\nmate=a.mates()[0]\n"
              "H=st.history([c2],[mate])\nend=st.end_state(c2)\n"
              "try:\n    st.history()\n    err=None\nexcept ValueError as e:\n    err=str(e)\n"
              "got=[[(h['time'],h['components'][c2.Name2]['position'][2],h['components'][c2.Name2]['velocity'][2],\n"
              "       h['mates'][mate.Name]['force'],h['mates'][mate.Name]['torque']) for h in H],end['position'][2],m,err]")
    rows, end_z, m, err = r("got")
    weight, f = m * 9.80665, 0.1
    times = [row[0] for row in rows]
    assert len(rows) > 100 and times == sorted(times) and times[-1] == pytest.approx(0.2)
    for t, z, v, force, torque in rows:
        z_cm = 0.03 + f * t * t / (2 * m)
        assert z == pytest.approx(z_cm, abs=1e-6) and v == pytest.approx(f * t / m, abs=1e-6)
        assert [abs(x) for x in force] == pytest.approx([0, weight, 0], abs=1e-9)
        assert [abs(x) for x in torque] == pytest.approx([weight * z_cm, 0, 0], rel=1e-4, abs=1e-9)
    assert rows[-1][1] == pytest.approx(end_z, abs=1e-12)
    assert "record" in err


def test_motion_analysis_mate_load_and_motor(r):
    """Gravity along -Y on the pin held by its concentric mate: the mate carries its weight m g =
    0.030808 N along Y, with the torque of that force at the centre of mass (z 30 mm) about the
    assembly origin. A 10 rad/s motor in Motion Analysis: the 0.25 s pose is the 0.24 s frame (-2.4
    rad) and end_state gives -10 rad/s about Z. mate_load needs a mate."""
    _analysis(r, "st.gravity('-y')\nst.motor(cyl(c2),10.0)\nst.duration=0.4\nst.calculate()\n"
              "load=st.mate_load(a.mates()[0])\nP=st.poses([0,0.25],[c2])\nend=st.end_state('motion_pin-2')\n"
              "try:\n    st.mate_load(c2)\n    err=None\nexcept ValueError as e:\n    err=str(e)\n"
              "got=[load,P[-1]['time'],motion.rotation_about(start,P[-1]['transforms'][c2.Name2],(0,0,1)),\n"
              "     end['angular_velocity'],m,err]")
    load, t, turn, w, m, err = r("got")
    weight = m * 9.80665
    assert [abs(v) for v in load["force"]] == pytest.approx([0, weight, 0], abs=1e-9)
    assert [abs(v) for v in load["torque"]] == pytest.approx([weight * 0.03, 0, 0], abs=1e-9)
    assert t == pytest.approx(0.24) and turn == pytest.approx(-2.4, abs=1e-6)
    assert w == pytest.approx([0, 0, -10], abs=1e-5)
    assert "mate" in err


# ------------------------------------------------------------------ configurations / design tables
_CFG_PART = ("with {n}.sketch({n}.planes.front) as s:\n    s.rect((0,0),.04,.02)\n"
             "{n}.extrude(s,.01)\nwith {n}.sketch({n}.planes.front) as s2:\n    s2.circle((0,0),.005)\n"
             "cut={n}.cut(s2).Name\n"
             "def state(m):\n    out={{}}\n    orig=m.active_configuration\n"
             "    for c in m.configurations():\n        m.activate_configuration(c)\n"
             "        f=[x for x in m.features() if x.Name==cut][0]\n"
             "        out[c]=[round(m.dims['D1@Boss-Extrude1'],9),bool(f.IsSuppressed())]\n"
             "    m.activate_configuration(orig)\n    return out\n")


def _excel_installed():
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Excel.Application\CLSID"))
        return True
    except OSError:
        return False


needs_excel = pytest.mark.skipif(not _excel_installed(), reason="design tables need Excel")


def test_configuration_management(r):
    """Without Excel: a derived configuration knows its parent and the parent its child; rename,
    description/comment/BOM part number round-trip; set_configuration_params creates a configuration
    with an SI dimension, a suppressed cut and a description, read back as design-table text; a
    header SOLIDWORKS does not know is named in the error."""
    r(NEW_PART.format(name="cfgm") + "opened.append(cfgm)\n" + _CFG_PART.format(n="cfgm") +
      "orig=cfgm.active_configuration\n"
      "cfgm.add_configuration('Kid',parent=orig,activate=False,description='d')\n"
      "kid=cfgm.configuration_info('Kid')\nroot=cfgm.configuration_info()\n"
      "cfgm.rename_configuration('Kid','Child')\n"
      "upd=cfgm.update_configuration('Child',part_number='PN-1',comment='c')\n"
      "cleared=cfgm.update_configuration('Child',part_number=None)['part_number']\n"
      "params=cfgm.set_configuration_params('Long',{'D1@Boss-Extrude1':.025,'$STATE@'+cut:True,'$DESCRIPTION':'long'})\n"
      "st=state(cfgm)\n"
      "try:\n    cfgm.set_configuration_params('Long',{'Nope@X':'5'})\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "got=[kid,root,upd,cleared,params,st,err,cfgm.configurations(),cfgm.configuration_info('Long')['description']]")
    kid, root, upd, cleared, params, st, err, names, desc = r("got")
    orig = root["name"]
    assert kid["parent"] == orig and kid["derived"] is True and kid["active"] is False
    assert kid["description"] == "d" and "Kid" in root["children"] and root["derived"] is False
    assert upd["name"] == "Child" and upd["comment"] == "c" and upd["part_number"] == "PN-1"
    assert cleared is None
    unit = {"mm": .001, "cm": .01, "m": 1, "inch": .0254}[r("cfgm.units")]   # text in document units
    assert float(params["D1@Boss-Extrude1"]) * unit == pytest.approx(.025)
    assert params["$STATE@" + r("cut")] == "S" and params["$DESCRIPTION"] == "long"
    assert st == {orig: [0.01, False], "Child": [0.01, False], "Long": [0.025, True]}
    assert "Nope@X" in err and names == [orig, "Child", "Long"] and desc == "long"


@needs_excel
def test_design_table_part(r):
    """A design table made from rows: SI and unit-text dimensions, $STATE bools and a description
    drive new configurations; update() edits a cell and appends a row that rows() reads back; the
    table exports to .xlsx and deletion keeps its configurations. A configuration made by
    set_configuration_params beforehand is not offered for deletion (that modal prompt would stall
    the update)."""
    r(NEW_PART.format(name="dtp") + "opened.append(dtp)\n" + _CFG_PART.format(n="dtp") +
      "dtp.set_configuration_params('Pre',{'D1@Boss-Extrude1':.02})\n"
      "dt=dtp.create_design_table({'T1':{'D1@Boss-Extrude1':.015,'$STATE@'+cut:False,'$DESCRIPTION':'short'},\n"
      "                            'T2':{'D1@Boss-Extrude1':'25mm','$STATE@'+cut:True}})\n"
      "rows1=dt.rows()\nst1=state(dtp)\n"
      "rows2=dt.update({'T2':{'$DESCRIPTION':'long'},'T3':{'D1@Boss-Extrude1':.035}})\nst2=state(dtp)\n"
      "x=os.path.join(out,'dtp.xlsx')\nif os.path.exists(x):\n    os.remove(x)\n"
      "exported=os.path.getsize(dt.export(x))>0\n"
      "try:\n    dtp.create_design_table({'T9':{'D1@Boss-Extrude1':.01}})\n    twice=None\nexcept ValueError as e:\n    twice=str(e)\n"
      "dt.delete()\n"
      "got=[rows1,st1,rows2,st2,exported,twice,dtp.design_table(),dtp.configurations()]")
    rows1, st1, rows2, st2, exported, twice, after, names = r("got")
    cut = "$STATE@" + r("cut")
    assert rows1 == {"T1": {"D1@Boss-Extrude1": "0.015m", cut: "U", "$DESCRIPTION": "short"},
                     "T2": {"D1@Boss-Extrude1": "25mm", cut: "S", "$DESCRIPTION": ""}}
    assert st1["T1"] == [0.015, False] and st1["T2"] == [0.025, True] and st1["Pre"] == [0.02, False]
    assert rows2["T2"]["$DESCRIPTION"] == "long" and rows2["T3"]["D1@Boss-Extrude1"] == "0.035m"
    assert st2["T3"] == [0.035, False] and set(st2) == set(st1) | {"T3"}
    assert exported is True and "already" in twice
    assert after is None and {"Pre", "T1", "T2", "T3"} <= set(names)


@needs_excel
def test_design_table_assembly(r):
    """Assembly headers name components with component_ref: $CONFIGURATION picks the part's
    configuration and a $STATE bool suppresses, through set_configuration_params and a design table."""
    r(NEW_PART.format(name="dtc") + "opened.append(dtc)\n"
      "with dtc.sketch(dtc.planes.front) as s:\n    s.rect((0,0),.04,.02)\ndtc.extrude(s,.01)\n"
      "dtc.set_configuration_params('Long',{'D1@Boss-Extrude1':.03})\n"
      "p=os.path.join(out,'dt_component.SLDPRT')\ndtc.save(p)\n"
      "from swpy.configurations import component_ref\n"
      "a=Model.new_assembly(units='mm')\nopened.append(a)\n"
      "c1=a.add_component(p,(0,0,0))\nc2=a.add_component(p,(.06,0,0))\nr1,r2=component_ref(c1),component_ref(c2)\n"
      "a.set_configuration_params('P',{'$CONFIGURATION@'+r1:'Long','$STATE@'+r2:True})\n"
      "a.create_design_table({'A1':{'$CONFIGURATION@'+r1:'Long','$STATE@'+r2:False},\n"
      "                       'A2':{'$CONFIGURATION@'+r1:'Default','$STATE@'+r2:True}})\n"
      "res={}\nfor c in a.configurations():\n    a.activate_configuration(c)\n"
      "    res[c]=sorted((x.Name2,x.ReferencedConfiguration,bool(x.IsSuppressed())) for x in a.doc.GetComponents(True))\n"
      "got=[r1,r2,res]")
    r1, r2, res = r("got")
    assert r1.endswith("<1>") and r2.endswith("<2>")
    n1, n2 = r("[c1.Name2,c2.Name2]")
    assert res["P"] == sorted([[n1, "Long", False], [n2, "Default", True]])
    assert res["A1"] == sorted([[n1, "Long", False], [n2, "Default", False]])
    assert res["A2"] == sorted([[n1, "Default", False], [n2, "Default", True]])


# ------------------------------------------------------------------ weldments
def test_weldment_frame_and_cut_list(r):
    """A 400 x 300 mitred frame of ISO square tube 40 x 40 x 4 from SOLIDWORKS' profile library: its
    volume is the tube's section area (a straight 200 mm member's volume / 0.2) times the 1.4 m centre
    line, as mitres keep it (to 1.8e-5: 13 mm3 more on 749 cm3); the cut list has two lengths, 440 and 340 mm, two of each. An unknown
    size is refused with the sizes listed. (Lengths are read at the document's display precision: the part
    is in mm.)"""
    r(NEW_PART.format(name="wbar") + "opened.append(wbar)\nfrom swpy import weldments as W\n"
      "with wbar.sketch(wbar.planes.front) as s:\n    s.line((0, 0), (.2, 0))\n"
      "wbar.structural_member(s, 'iso', 'square tube', '40 x 40 x 4')\narea = wbar.mass['volume'] / .2\n" +
      "wfr = Model.new_part(units='mm')\nopened.append(wfr)\n"
      "with wfr.sketch(wfr.planes.front) as s:\n    s.rect((0, 0), .4, .3)\n"
      "f = wfr.structural_member(s, 'iso', 'square tube', '40 x 40 x 4')\n"
      "cl = sorted(((i['length'], i['quantity'], i['description']) for i in wfr.cut_list()), reverse=True)\n"
      "try:\n    wfr.structural_member(s, 'iso', 'square tube', '41 x 41')\n    err = None\nexcept ValueError as e:\n    err = str(e)\n"
      "got = [area, wfr.mass['volume'], len(wfr.bodies()), f.GetTypeName2(), cl, err, W.profile_sizes('iso', 'square tube')]")
    area, vol, nb, kind, cl, err, sizes = r("got")
    assert 500e-6 < area < 576e-6                                          # 40^2 - 32^2 less the corner radii
    assert vol == pytest.approx(area * 1.4, rel=1e-4) and nb == 4 and kind == "WeldMemberFeat"   # 1.8e-5 seen
    assert [(round(l, 9), q) for l, q, _ in cl] == [(.44, 2), (.34, 2)]
    assert all("40.00 X 40.00 X 4.00" in d for _, _, d in cl)
    assert "40 x 40 x 4" in sizes and "41 x 41" in err and "40 x 40 x 4" in err


def test_weldment_trim_caps_gusset(r):
    """A T of two members made separately (so they overlap): trimming the upright to the crossbar
    removes exactly its 20 mm inside it; end caps on the three open ends (2 mm inset, 5 mm thick) add
    3 x 36 x 36 x 5 mm3; a 60 x 60 triangular gusset 5 mm thick between the crossbar's top and the
    upright's side adds 9000 mm3; the cut list then has the caps and the gusset as items too. A body
    in both lists is refused."""
    r(NEW_PART.format(name="wt") + "opened.append(wt)\n"
      "with wt.sketch(wt.planes.front) as s:\n    s.line((-.1, 0), (.1, 0))\n    s.line((0, 0), (0, .2))\n"
      "segs = [x for x in s.feature.GetSpecificFeature2().GetSketchSegments() if not x.ConstructionGeometry]\n"
      "for g in segs:\n    wt.structural_member([g], 'iso', 'square tube', '40 x 40 x 4')\n"
      "v0 = wt.mass['volume']\narea = v0 / .4\n"
      "bar = [b for b in wt.bodies() if b.GetBodyBox()[3] - b.GetBodyBox()[0] > .15][0]\n"
      "up = [b for b in wt.bodies() if b.GetBodyBox()[4] - b.GetBodyBox()[1] > .15][0]\n"
      "try:\n    wt.weldment_trim(bar, wt.bodies())\n    self_err = None\nexcept ValueError as e:\n    self_err = str(e)\n"
      "wt.weldment_trim(up, bar)\nv1 = wt.mass['volume']\n"
      "ends = [f for f in wt.faces.planar() if abs(f.GetArea() - area) < 1e-9 and max(map(abs, f.GetBox())) > .09]\n"
      "wt.end_cap(ends, .005, offset=.002)\nv2 = wt.mass['volume']\n"
      "top = [f for f in wt.faces.planar() if f.Normal[1] > .99 and abs(f.GetBox()[1] - .02) < 1e-6"
      " and f.GetBox()[3] - f.GetBox()[0] > .15][0]\n"
      "side = [f for f in wt.faces.planar() if f.Normal[0] > .99 and abs(f.GetBox()[0] - .02) < 1e-6"
      " and f.GetBox()[4] > .15][0]\n"
      "wt.gusset(top, side, .005, .06, .06)\nv3 = wt.mass['volume']\n"
      "items = wt.cut_list()\n"
      "got = [area, v0, v1, v2, v3, len(ends), sum(i['quantity'] for i in items), len(wt.bodies()), self_err]")
    area, v0, v1, v2, v3, nends, qty, nb, self_err = r("got")
    assert "itself" in self_err
    assert v1 - v0 == pytest.approx(-area * .02, rel=1e-9)
    assert nends == 3 and v2 - v1 == pytest.approx(3 * .036 * .036 * .005, rel=1e-9)
    assert v3 - v2 == pytest.approx(.06 * .06 / 2 * .005, rel=1e-9)
    assert qty == nb == 6                                                  # 2 members, 3 caps, 1 gusset


def test_cosmetic_weld_bead(r):
    """Native 24 mm seam, unchanged volume, rebuild/reopen and rejected solid joint."""
    r(
      "wt=Model.new_part(units='mm')\n"
      'opened.append(wt)\n'
      'with wt.sketch(wt.planes.front) as s:\n'
      '    s.line((-.1,0),(.1,0))\n'
      '    s.line((0,0),(0,.2))\n'
      'segs=[x for x in s.feature.GetSpecificFeature2().GetSketchSegments() if not x.ConstructionGeometry]\n'
      'for seg in segs:\n'
      "    wt.structural_member([seg],'iso','square tube','40 x 40 x 4')\n"
      'bar=next(b for b in wt.bodies() if b.GetBodyBox()[3]-b.GetBodyBox()[0]>.15)\n'
      'up=next(b for b in wt.bodies() if b.GetBodyBox()[4]-b.GetBodyBox()[1]>.15)\n'
      'wt.weldment_trim(up,bar)\n'
      'top=next(f for f in wt.faces.planar() if f.Normal[1]>.99 and abs(f.GetBox()[1]-.02)<1e-6 and f.GetBox()[3]-f.GetBox()[0]>.15)\n'
      'side=next(f for f in wt.faces.planar() if f.Normal[0]>.99 and abs(f.GetBox()[0]-.02)<1e-6 and f.GetBox()[4]>.15)\n'
      'edge_candidates=[e for e in side.GetEdges() if abs(e.GetStartVertex().GetPoint()[1]-.02)<1e-8 and abs(e.GetEndVertex().GetPoint()[1]-.02)<1e-8]\n'
      'from swpy.build import FeatureError\n'
      "before=wt.mass['volume']\n"
      'bead=wt.cosmetic_weld_bead(top,side,.003)[0]\n'
      'name=bead.Name\n'
      'def cosmetic_check():\n'
      '    d=wt.feature(name).GetDefinition()\n'
      '    refs=d.GetReferenceEdges()\n'
      "    return dict(size=d.BeadSize,edges=[(e.GetStartVertex().GetPoint(),e.GetEndVertex().GetPoint()) for e in refs],volume=wt.mass['volume'],bodies=len(wt.bodies()))\n"
      'a=cosmetic_check()\n'
      'assert wt.doc.SelectionManager.GetSelectedObjectCount2(-1)==0\n'
      "assert abs(a['volume']-before)<1e-12 and a['bodies']==2\n"
      "assert a['size']==.003 and len(a['edges'])==1\n"
      "assert abs(math.dist(*a['edges'][0])-.024)<1e-9\n"
      'assert wt.doc.ForceRebuild3(False)\n'
      'b=cosmetic_check()\n'
      "assert abs(b['volume']-before)<1e-12 and b['size']==.003\n"
      'top=next(f for f in wt.faces.planar() if f.Normal[1]>.99 and abs(f.GetBox()[1]-.02)<1e-6 and f.GetBox()[3]-f.GetBox()[0]>.15)\n'
      'side=next(f for f in wt.faces.planar() if f.Normal[0]>.99 and abs(f.GetBox()[0]-.02)<1e-6 and f.GetBox()[4]>.15)\n'
      'try:\n'
      '    wt.fillet_weld_bead(top,side,.003)\n'
      'except FeatureError as e:\n'
      '    refusal=str(e)\n'
      'else:\n'
      '    raise AssertionError("expected native geometric refusal")\n'
      'assert wt.doc.SelectionManager.GetSelectedObjectCount2(-1)==0\n'
      "assert abs(wt.mass['volume']-before)<1e-12\n"
      "path=wt.save(os.path.join(out,'cosmetic-weld.SLDPRT'))\n"
      'bead=top=side=bar=up=s=segs=seg=edge_candidates=None\n'
      'opened.remove(wt)\n'
      'wt.close(discard=True)\n'
      'wt=Model.open(path)\n'
      'opened.append(wt)\n'
      'c=cosmetic_check()\n'
      "assert c['size']==.003 and c['bodies']==2\n"
      "assert abs(c['volume']-before)<1e-12\n"
      "assert abs(math.dist(*c['edges'][0])-.024)<1e-9\n"
    )


def test_fillet_weld_bead(r):
    """One-sided solid weld on the installed vendor example, including rebuild/reopen."""
    r(
      'import glob, shutil\n'
      "samples=glob.glob(os.path.join(os.environ.get('PUBLIC',r'C:\\Users\\Public'),'Documents','SOLIDWORKS','SOLIDWORKS *','samples','tutorial','weldments','weldment_box2.sldprt'))\n"
    )
    if not r("bool(samples)"):
        pytest.skip("installed weldment_box2.sldprt sample unavailable")
    r(
      "path=os.path.join(out,'solid-weld.SLDPRT')\n"
      'shutil.copyfile(sorted(samples)[-1],path)\n'
      'box=Model.open(path)\n'
      'opened.append(box)\n'
      'doc=box.doc\n'
      'doc.ClearSelection2(True)\n'
      'points=[(.0412896304482,.02548020566445,0),(.09804264728081,.015,8.069730266129e-4),(.01364526875011,.08738481720087,.01330055827532)]\n'
      'marks=[1,2,4]\n'
      "assert all(doc.Extension.SelectByID2('','FACE',*p,True,m,None,0) for p,m in zip(points,marks))\n"
      'faces=[doc.SelectionManager.GetSelectedObject6(1,m) for m in marks]\n'
      "pre=box.mass['volume']\n"
      'fb=box.fillet_weld_bead(faces[0],faces[1:],.003)\n'
      'fn=fb.Name\n'
      "assert fb.GetTypeName2()=='WeldBeadFeat'\n"
      'assert doc.SelectionManager.GetSelectedObjectCount2(-1)==0\n'
      "v=box.mass['volume']\n"
      'assert abs(v-pre-2.204973639620758e-7)<1e-10\n'
      'assert doc.ForceRebuild3(False)\n'
      "assert abs(box.mass['volume']-v)<1e-12\n"
      'assert box.feature(fn).GetErrorCode2(False)[0]==0\n'
      'box.save()\n'
      'fb=faces=doc=None\n'
      'opened.remove(box)\n'
      'box.close(discard=True)\n'
      'box=Model.open(path)\n'
      'opened.append(box)\n'
      "assert abs(box.mass['volume']-v)<1e-12\n"
      'assert box.feature(fn).GetErrorCode2(False)[0]==0\n'
      'assert len(box.bodies())==32\n'
    )


# ------------------------------------------------------------------ curve / sketch / table patterns
DRIVEN_PLATE = (
    "def plate(seed=(-.035, -.025)):\n"
    "    p = Model.new_part(units='mm')\n    opened.append(p)\n"
    "    with p.sketch(p.planes.front) as s:\n        s.rect((0, 0), .1, .08)\n"
    "    p.extrude(s, .005)\n"
    "    with p.sketch(p.planes.front) as s2:\n        s2.circle(seed, .003)\n"
    "    return p, p.cut(s2)\n"
    "def centres(p):\n"
    "    return sorted((round((c.GetBox()[0] + c.GetBox()[3]) / 2, 6), round((c.GetBox()[1] + c.GetBox()[4]) / 2, 6))"
    " for c in p.faces.cylindrical())\n"
    "def bottom(p):\n"
    "    return min(p.edges.parallel((1, 0, 0)), key=lambda e: e.GetCurve().LineParams[1] + e.GetCurve().LineParams[2])\n"
    "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__ + ': ' + str(e)\n")


def test_curve_pattern(r):
    """A 6 mm hole 15 mm in from the bottom-left of a 100 x 80 plate, patterned along the bottom edge
    (x from -50 to 50 mm): 4 at 20 mm lands at x -35, -15, 5, 25; equal spacing of 5 spreads them from
    the seed to the edge's end (21.25 mm apart; the last hole, at the plate's edge, is cut in half);
    round a 20 mm circle 6 are 60 degrees apart. Copies past the curve's end, or a reversed run off
    the plate, raise and leave no feature."""
    r(DRIVEN_PLATE +
      "p1, h1 = plate()\np1.curve_pattern(h1, bottom(p1), 4, .02)\n"
      "p2, h2 = plate()\np2.curve_pattern(h2, bottom(p2), 5)\n"
      "p3, h3 = plate((.02, 0))\n"
      "with p3.sketch(p3.planes.front) as c:\n    c.circle((0, 0), .02)\n"
      "p3.curve_pattern(h3, c, 6)\n"
      "p4, h4 = plate()\nn4 = len(p4.features())\n"
      "e_far = err(lambda: p4.curve_pattern(h4, bottom(p4), 4, .04))\n"
      "e_rev = err(lambda: p4.curve_pattern(h4, bottom(p4), 4, .02, reverse=True))\n"
      "got = [centres(p1), centres(p2), centres(p3), e_far, e_rev, len(p4.features()) - n4]")
    c1, c2, c3, e_far, e_rev, extra = r("got")
    assert c1 == [[x, -.025] for x in (-.035, -.015, .005, .025)]
    assert [x for x, _ in c2] == pytest.approx([-.035, -.01375, .0075, .02875, .0485])  # last: half a hole
    s = math.sqrt(3) / 2 * .02
    want = sorted([(.02, 0), (-.02, 0), (.01, s), (.01, -s), (-.01, s), (-.01, -s)])
    assert [v for c in c3 for v in c] == pytest.approx([v for c in want for v in c], abs=1e-6)
    assert e_far.startswith("FeatureError") and "of 3 copies" in e_far
    assert e_rev.startswith("FeatureError") and "no copies" in e_rev
    assert extra == 0


def test_fill_pattern(r):
    """R2 regression: ordinary Com setters on fresh FeatureData must not invoke getters."""
    r(DRIVEN_PLATE +
      "p, h = plate()\n"
      "face = max(p.faces.planar(), key=lambda f: f.GetBox()[2] if abs(f.Normal[2]) > .99 else -1)\n"
      "direction = bottom(p)\n"
      "before = p.mass['volume']\n"
      "f = p.fill_pattern(h, face, direction, .02, margin=.004)\n"
      "got = [f.GetTypeName2(), centres(p), p.mass['volume'], p.rebuild(force=True), centres(p), p.mass['volume']]")
    kind, points, volume, rebuilt, after, rebuilt_volume = r("got")
    expected = [[x, y] for x in (-.035, -.015, .005, .025) for y in (-.025, -.005, .015)]
    assert kind == "APattern"
    assert points == after == expected
    assert volume == pytest.approx(.1 * .08 * .005 - 12 * math.pi * .003**2 * .005, abs=1e-14)
    assert rebuilt is True and rebuilt_volume == pytest.approx(volume, abs=1e-14)


def test_sketch_and_table_patterns(r):
    """Sketch-driven: the hole's centre lands on each of three sketch points. Table-driven: points
    (0, 0, 0) and (20, 10, 0) mm in a coordinate system at (10, 5) mm put holes at (10, 5) and
    (30, 15); a point off the plate is refused by SOLIDWORKS; bad points are refused here."""
    r(DRIVEN_PLATE +
      "p1, h1 = plate()\n"
      "with p1.sketch(p1.planes.front) as s:\n"
      "    for pt in ((0, 0), (.03, .02), (.035, -.025)):\n        s.point(pt)\n"
      "f1 = p1.sketch_pattern(h1, s)\n"
      "p2, h2 = plate()\ncs = p2.coordinate_system((.01, .005, 0))\n"
      "f2 = p2.table_pattern(h2, [(0, 0, 0), (.02, .01, 0)], cs)\n"
      "e_off = err(lambda: p2.table_pattern(h2, [(.5, 0, 0)], cs))\n"
      "e_dup = err(lambda: p2.table_pattern(h2, [(0, 0, 0), (0, 0, 0)], cs))\n"
      "e_2d = err(lambda: p2.table_pattern(h2, [(0, 0)], cs))\n"
      "got = [centres(p1), centres(p2), f1.GetTypeName2(), f2.GetTypeName2(), e_off, e_dup, e_2d]")
    c1, c2, k1, k2, e_off, e_dup, e_2d = r("got")
    assert c1 == [[-.035, -.025], [0, 0], [.03, .02], [.035, -.025]]
    assert c2 == [[-.035, -.025], [.01, .005], [.03, .015]]
    assert (k1, k2) == ("SketchPattern", "TablePattern")
    assert e_off.startswith("FeatureError") and "disjoint" in e_off
    assert e_dup.startswith("ValueError") and e_2d.startswith("ValueError")


# ------------------------------------------------------------------ sheet metal: jog, closed corner, gusset (B52)
@pytest.mark.parametrize("dimension,angle,zs,ymax", [
    ("inside", 90, [-7, -5, -2, 0], 36.7168), ("outside", 90, [-9, -7, -2, 0], 34.7168),
    ("inside", 45, [-7, -5, -2, 0], 38.101)])
def test_jog(r, dimension, angle, zs, ymax):
    """A 5 mm jog along the line y = 20 across the 60 x 40 x 2 plate (top face z = 0, R1), the side at
    y < 20 fixed: 'inside' shifts the far part's faces down 5 (top to -5, bottom to -7), 'outside'
    leaves 5 clear between the parts (shift 7). The material is kept: same volume, and the flat
    pattern is the 60 x 40 plate again; a 45 degree web takes less length than 90 degrees."""
    r(SM_PLATE + "top=[f for f in p.faces if abs(f.Normal[2]-1)<1e-9][0]\n"
      "with p.sketch(top) as s:\n    s.line((-5*mm,20*mm),(65*mm,20*mm))\n"
      f"f=p.jog(s,(30*mm,10*mm,0),5*mm,math.radians({angle}),dimension={dimension!r})\n"
      "zs=sorted({round(x.GetBox()[2]/mm,4) for x in p.faces.planar() if abs(abs(x.Normal[2])-1)<1e-9})\n"
      "bx=box()\np.flatten()\nflat=box()\np.flatten(False)\n"
      "got=[f.GetTypeName2(),grew(),zs,bx,flat]")
    kind, grown, got_zs, bx, flat = r("got")
    assert kind == "Jog" and grown == pytest.approx(0, abs=1e-3) and got_zs == zs
    assert bx == pytest.approx([0, 0, zs[0], 60, ymax, 0], abs=1e-4)
    assert flat == pytest.approx([0, 0, -2, 60, 40, 0], abs=1e-4)


@pytest.mark.parametrize("kind,top_end,right_end", [
    ("underlap", 57.5, 40), ("overlap", 60, 37.5), ("butt", 58 - .5 / math.sqrt(2), 38 - .5 / math.sqrt(2))])
def test_closed_corner(r, kind, top_end, right_end):
    """Edge flanges 15 high on the top and right edges leave a 2 x 2 mm gap at the corner (top flange
    y 38..40 ending at x 58, right flange x 58..60 ending at y 38). Closing it with the top flange's
    end face extended against the right flange's end face and a 0.5 mm gap: underlap runs the right
    flange to y 40 and stops the top one 0.5 short of it; overlap the other way round; butt ends both
    0.5 apart across the diagonal. An overlap with a gap too small to fold is refused by SOLIDWORKS
    and leaves no feature."""
    r(SM_PLATE + "p.edge_flange([top_edge(),right_edge()],15*mm,length_from='inner')\n"
      "ends=lambda: ([x for x in p.faces.planar() if abs(x.Normal[0]-1)<1e-9 and x.GetBox()[4]>.0399 and x.GetBox()[5]>.01],\n"
      "              [x for x in p.faces.planar() if abs(x.Normal[1]-1)<1e-9 and x.GetBox()[3]>.0599 and x.GetBox()[5]>.01])\n"
      "a,b=ends()\na=[x for x in a if x.GetArea()<30e-6]\nb=[x for x in b if x.GetArea()<30e-6]\n"
      "n=len(p.features())\n"
      "try:\n    p.closed_corner(a,b,'overlap',.05*mm)\n    err=None\nexcept FeatureError as e:\n    err=str(e)\n"
      "kept=len(p.features())-n\na,b=ends()\na=[x for x in a if x.GetArea()<30e-6]\nb=[x for x in b if x.GetArea()<30e-6]\n"
      f"f=p.closed_corner(a,b,{kind!r},.5*mm)\n"
      "a,b=ends()\n"
      "got=[f.GetTypeName2(),f.GetDefinition().CornerType,err is not None,kept,"
      " round(min(x.GetBox()[0] for x in a)/mm,4) if a else None, round(min(x.GetBox()[1] for x in b)/mm,4) if b else None]")
    name, code, refused, kept, *_ = r("got")
    assert name == "CornerFeat" and refused and kept == 0
    # the end faces after closing: the top flange's (normal +x) and the right flange's (normal +y)
    r("tops=[x for x in p.faces.planar() if abs(x.Normal[0]-1)<1e-9 and x.GetBox()[4]>.0399 and x.GetBox()[2]>.0005]\n"
      "rights=[x for x in p.faces.planar() if abs(x.Normal[1]-1)<1e-9 and x.GetBox()[3]>.0599 and x.GetBox()[2]>.0005]\n"
      "ends2=[sorted(round((x.GetBox()[0]+x.GetBox()[3])/2/mm,3) for x in tops), sorted(round((x.GetBox()[1]+x.GetBox()[4])/2/mm,3) for x in rights)]")
    tops, rights = r("ends2")
    assert top_end == pytest.approx(min(tops), abs=1e-3) and right_end == pytest.approx(min(rights), abs=1e-3)


@pytest.mark.parametrize("back,offset", [("flat", 30), ("flat", 15), ("rounded", 30)])
def test_sheet_metal_gusset(r, back, offset):
    """A gusset across the bend of a 15 mm edge flange on the top edge (bend inside corner at y 38,
    z 0, inner arc R1 about (37, 1)), 10 wide, depth 5, t 2: centred `offset` from the bend's x = 60
    end (a flat back exactly 10 wide); its back is the 45 degree line z = y - c whose distance from the
    inner arc's midpoint is the depth. The flat pattern keeps its size."""
    r(SM_PLATE + "p.edge_flange(top_edge(),15*mm)\np.flatten()\nflat0=box()\np.flatten(False)\n"
      "top=[x for x in p.faces.planar() if abs(x.Normal[2]-1)<1e-9 and abs(x.GetBox()[2])<1e-9][0]\n"
      "inner=[x for x in p.faces.planar() if abs(x.Normal[1]+1)<1e-9 and x.GetBox()[5]>.005][0]\n"
      f"g=p.sheet_metal_gusset(top,inner,5*mm,10*mm,2*mm,offset={offset}*mm,back={back!r})\n"
      "bx=[x.GetBox() for x in g.GetFaces()]\n"
      "ext=[min(b[i] for b in bx)/mm for i in range(3)]+[max(b[i] for b in bx)/mm for i in range(3,6)]\n"
      "p.flatten()\nflat1=box()\np.flatten(False)\n"
      "got=[g.GetTypeName2(),grew(),ext,flat0,flat1]")
    kind, grown, ext, flat0, flat1 = r("got")
    assert kind == "SMGusset" and grown > 0 and flat1 == flat0
    centre = (ext[0] + ext[3]) / 2
    assert centre == pytest.approx(60 - offset, abs=1e-3)
    if back == "flat":
        assert ext[3] - ext[0] == pytest.approx(10, abs=1e-3)
    c = ext[1]                                   # the back meets the top face (z 0) at y = c
    assert ext[5] == pytest.approx(38 - c, abs=1e-3)     # and the flange's inner face (y 38) at z = 38 - c
    mid = (37 + math.sqrt(.5), 1 - math.sqrt(.5))
    assert abs(mid[1] - mid[0] + c) / math.sqrt(2) == pytest.approx(5, abs=1e-3)


# ------------------------------------------------------------------ component features from the part side (R4)
def test_component_plane_and_axis(r):
    """One part (40 x 30 x 10 block from the front plane, Axis1 = Top x Right = the part's z axis,
    Plane1 15 mm off Front Plane) in three instances: moved, moved again, and turned 30 deg about z and
    45 deg about x. component_plane / component_axis read the feature from the part side and map it:
    checked against the instance's own faces and edges (their vertices, which SOLIDWORKS reports in
    part space, mapped by IMathUtility with the component transform) - each instance's back face (part z = 0) lies in its Front Plane, its top face (z = 10) 5 mm
    short of Plane1, and its four edges along z are parallel to Axis1 at their part-space distances."""
    r("cp = Model.new_part(units='mm')\nopened.append(cp)\n"
      "with cp.sketch(cp.planes.front) as s:\n    s.rect((.01, .02), .04, .03)\n"
      "cp.extrude(s, .01)\ncp.reference_axis([cp.planes.top, cp.planes.right])\n"
      "cp.offset_plane(cp.planes.front, .015)\n"
      "cpath = cp.save(os.path.join(out, 'cfeat.SLDPRT'))\n"
      "ca = Model.new_assembly(units='mm')\nopened.append(ca)\n"
      "cc = [ca.add_component(cpath), ca.add_component(cpath, (.1, .05, .02)), ca.add_component(cpath, (-.05, .08, .03))]\n"
      "th, ph = math.radians(30), math.radians(45)\n"
      "Rz = [[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1]]\n"
      "Rx = [[1, 0, 0], [0, math.cos(ph), -math.sin(ph)], [0, math.sin(ph), math.cos(ph)]]\n"
      "R = [[sum(Rz[i][k] * Rx[k][j] for k in range(3)) for j in range(3)] for i in range(3)]\n"
      "cc[2].Transform2 = sw.GetMathUtility().CreateTransform([float(v) for v in sum(R, [])] + [-.05, .08, .03, 1., 0., 0., 0.])\n"
      "ca.doc.EditRebuild3()\n"
      "def dot(a, b): return sum(x * y for x, y in zip(a, b))\n"
      "def cfaces(c): return [f for f in ca.faces.planar() if f.GetComponent() == c]\n"
      "mu = sw.GetMathUtility()\n"
      "def asm(c, q): return list(mu.CreatePoint([float(v) for v in q[:3]]).MultiplyTransform(c.Transform2).ArrayData)\n"
      "def verts(f): return [asm(f.GetComponent(), v.GetPoint()) for e in f.GetEdges() for v in (e.GetStartVertex(), e.GetEndVertex())]\n"
      "rows = []\n"
      "for c in cc:\n"
      "    fp, p1, ax = ca.component_plane(c, 'Front Plane'), ca.component_plane(c, 'Plane1'), ca.component_axis(c, 'Axis1')\n"
      "    back = [f for f in cfaces(c) if all(abs(dot([q[i] - fp['origin'][i] for i in range(3)], fp['normal'])) < 1e-9 for q in verts(f))]\n"
      "    top = [f for f in cfaces(c) if all(abs(dot([q[i] - p1['origin'][i] for i in range(3)], p1['normal']) + .005) < 1e-9 for q in verts(f))]\n"
      "    zedges = []\n"
      "    for e in {x for f in cfaces(c) for x in f.GetEdges()}:\n"
      "        a_, b_ = asm(c, e.GetStartVertex().GetPoint()), asm(c, e.GetEndVertex().GetPoint())\n"
      "        d = [b_[i] - a_[i] for i in range(3)]\n"
      "        n = math.sqrt(dot(d, d))\n"
      "        if abs(abs(dot(d, ax['direction'])) / n - 1) < 1e-9:\n"
      "            w = [a_[i] - ax['origin'][i] for i in range(3)]\n"
      "            t = dot(w, ax['direction'])\n"
      "            zedges.append(round(math.dist(w, [t * x for x in ax['direction']]), 9))\n"
      "    rows.append([len(back), len(top), abs(dot(fp['normal'], p1['normal'])), sorted(set(zedges)), len(zedges)])\n"
      "got = rows")
    rows = r("got")
    # part-space distances of the z edges from the z axis: corners (-10|30, 5|35) mm
    want = sorted({round(math.hypot(x, y), 9) for x in (-.01, .03) for y in (.005, .035)})
    for back, top, par, dists, n in rows:
        assert back == 1 and top == 1 and par == pytest.approx(1, abs=1e-12), rows
        assert n == 4 and dists == pytest.approx(want, abs=1e-9)


def _bilinear_area(a, b, c, d):
    """Area of the bilinear patch with corners a b (v = 0) and c d (v = 1), by 60-point Gauss-Legendre."""
    import numpy as np
    a, b, c, d = (np.array(x, float) for x in (a, b, c, d))
    x, w = np.polynomial.legendre.leggauss(60)
    u, w = (x + 1) / 2, w / 2
    U, V = np.meshgrid(u, u)
    pu = (b - a)[:, None, None] * (1 - V) + (d - c)[:, None, None] * V
    pv = (c - a)[:, None, None] * (1 - U) + (d - b)[:, None, None] * U
    return float((np.linalg.norm(np.cross(pu, pv, axis=0), axis=0) * np.outer(w, w)).sum())


def test_boundary_surface(r):
    """Four straight curves A-B, C-D (direction 1) and A-C, B-D (direction 2), D lifted 10 mm, so the
    surface is the bilinear patch over the four corners: its area is integrated independently here.
    Made from whole 3D sketches, from the first surface's own edges, in one direction from A-B and C-D
    only (a ruled surface: the same patch), and with A-B given as two sketch segments A-M-B (one segment
    group): there the free edges must be the five straight pieces, and the patch splits at M and at
    the middle of C-D. All four keep their areas after a forced rebuild and a save and reopen."""
    A, B, C, D, M = (0, 0, 0), (.04, 0, 0), (0, .03, 0), (.04, .03, .01), (.02, -.005, .004)
    r(f"A, B, C, D, M = {A}, {B}, {C}, {D}, {M}\n"
      "bp = Model.new_part(units='mm')\nopened.append(bp)\n"
      "def sk(*pairs):\n"
      "    with bp.sketch3d() as s:\n"
      "        segs = [s.line(a_, b_) for a_, b_ in pairs]\n"
      "    return s, segs\n"
      "ab, cd, ac, bd = (sk(pq)[0] for pq in ((A, B), (C, D), (A, C), (B, D)))\n"
      "chain = sk((A, M), (M, B))[1]\n"
      "f1 = bp.boundary_surface([ab, cd], [ac, bd])\n"
      "def rp(p): return tuple(round(x, 6) for x in p[:3])\n"
      "ed = {frozenset((rp(e.GetStartVertex().GetPoint()), rp(e.GetEndVertex().GetPoint()))): e for e in f1.GetFaces()[0].GetEdges()}\n"
      "E = lambda p, q: ed[frozenset((rp(p), rp(q)))]\n"
      "f2 = bp.boundary_surface([E(A, B), E(C, D)], [E(A, C), E(B, D)])\n"
      "f3 = bp.boundary_surface([ab, cd])\n"
      "f4 = bp.boundary_surface([chain, cd], [ac, bd])\n"
      "names = [f.Name for f in (f1, f2, f3, f4)]\n"
      "def info(f):\n"
      "    faces = f.GetFaces()\n"
      "    edges = [e for fc in faces for e in fc.GetEdges()]\n"
      "    free = [e for e in edges if sum(x == e for x in edges) == 1]\n"
      "    pts = sorted({tuple(round(x, 9) for x in v.GetPoint()[:3]) for e in edges for v in (e.GetStartVertex(), e.GetEndVertex())})\n"
      "    return [f.GetTypeName2(), len(faces), sum(fc.GetArea() for fc in faces), pts,\n"
      "            sum(math.dist(e.GetStartVertex().GetPoint()[:3], e.GetEndVertex().GetPoint()[:3]) for e in free), len(free)]\n"
      "rows = [info(f) for f in (f1, f2, f3, f4)]\n"
      "bp.doc.ForceRebuild3(False)\n"
      "rebuilt = [info(bp.doc.FeatureByName(n)) for n in names]\n"
      "path = bp.save(os.path.join(out, 'boundary.SLDPRT'))\n"
      "opened.remove(bp)\nbp.close()\n"
      "bq = Model.open(path)\nopened.append(bq)\n"
      "reopened = [info(bq.doc.FeatureByName(n)) for n in names]")
    area = _bilinear_area(A, B, C, D)
    corners = sorted(tuple(map(float, p)) for p in (A, B, C, D))
    side = math.dist(A, C) + math.dist(B, D)
    mid_cd = tuple((p + q) / 2 for p, q in zip(C, D))
    for rows in (r("rows"), r("rebuilt"), r("reopened")):
        for kind, nfaces, got, pts, free, nfree in rows[:3]:
            assert (kind, nfaces, nfree) == ("NetBlend", 1, 4), rows
            assert got == pytest.approx(area, rel=1e-6)
            assert sum(pts, []) == pytest.approx(sum(map(list, corners), []), abs=1e-9)
            assert free == pytest.approx(math.dist(A, B) + math.dist(C, D) + side, abs=1e-9)
        kind, nfaces, got, pts, free, nfree = rows[3]
        assert (kind, nfaces, nfree) == ("NetBlend", 2, 6), rows
        assert sum(pts, []) == pytest.approx(sum(map(list, sorted(corners + [M, mid_cd])), []), abs=1e-9)
        assert free == pytest.approx(math.dist(A, M) + math.dist(M, B) + math.dist(C, D) + side, abs=1e-9)
    assert [row[2] for row in r("rows")] == pytest.approx([row[2] for row in r("reopened")], rel=1e-12)


def test_boundary_surface_curve_sketches(r):
    """R5b: SOLIDWORKS dies on a second segment group, so chains become linked 3D sketches first
    (curve_sketch, SketchUseEdge3). Four lines of one source sketch, each in its own curve sketch:
    the surface is the bilinear patch (area integrated here); moving the shared corner D in the source
    from z 10 to 15 mm rebuilds it to the new patch. Two curves of two segments each (two chains,
    beyond one group): every source line lies on the surface and the corners are the chain ends."""
    r('''A, B, C, D = (0, 0, 0), (.04, 0, 0), (0, .03, 0), (.04, .03, .01)
Mab, Ncd = (.02, -.005, .004), (.02, .035, .006)
bp = Model.new_part(units='mm')
opened.append(bp)
def area(f): return sum(fc.GetArea() for fc in f.GetFaces())
def on(f, q): return min(math.dist(fc.GetClosestPointOn(*q)[:3], q) for fc in f.GetFaces())
def corners(f):
    edges = [e for fc in f.GetFaces() for e in fc.GetEdges()]
    free = [e for e in edges if sum(x == e for x in edges) == 1]
    return sorted({tuple(round(x, 9) for x in v.GetPoint()[:3]) for e in free for v in (e.GetStartVertex(), e.GetEndVertex())})
with bp.sketch3d() as src:
    ab, cd, ac, bd = src.line(A, B), src.line(C, D), src.line(A, C), src.line(B, D)
cs = [bp.curve_sketch(x) for x in (ab, cd, ac, bd)]
parents = [[p.Name for p in c.feature.GetParents()] for c in cs]
f = bp.boundary_surface(cs[:2], cs[2:])
name = f.Name
first = [area(f), corners(f)]
doc = bp.doc
doc.ClearSelection2(True)
assert doc.Extension.SelectByID2(src.feature.Name, "SKETCH", 0, 0, 0, False, 0, None, 0)
doc.EditSketch()
moved = 0
for p in doc.GetActiveSketch2().GetSketchPoints2():
    if math.dist((p.X, p.Y, p.Z), D) < 1e-9:
        p.SetCoords(.04, .03, .015); moved += 1
doc.SketchManager.Insert3DSketch(True)
assert doc.ForceRebuild3(False)
f = doc.FeatureByName(name)
edited = [area(f), corners(f), f.GetErrorCode2(False)[0], moved]
with bp.sketch3d() as src2:
    segs = [src2.line(a_, b_) for a_, b_ in ((A, Mab), (Mab, B), (C, Ncd), (Ncd, D), (A, C), (B, D))]
cs2 = [bp.curve_sketch(x) for x in (segs[0:2], segs[2:4], segs[4], segs[5])]
g = bp.boundary_surface(cs2[:2], cs2[2:])
lines = [(A, Mab), (Mab, B), (C, Ncd), (Ncd, D), (A, C), (B, D)]
chains = [g.GetTypeName2(), max(on(g, tuple(p + (q - p) * t / 8 for p, q in zip(a_, b_))) for a_, b_ in lines for t in range(9)),
          corners(g), len(cs2[0].segments)]
''')
    assert r("parents") == [["Front Plane", r("src.feature.Name")]] * 4
    a10, c10 = r("first")
    assert a10 == pytest.approx(_bilinear_area((0, 0, 0), (.04, 0, 0), (0, .03, 0), (.04, .03, .01)), rel=1e-6)
    assert sum(c10, []) == pytest.approx([0, 0, 0, 0, .03, 0, .04, 0, 0, .04, .03, .01], abs=1e-9)
    a15, c15, err, moved = r("edited")
    assert moved == 1 and err == 0
    assert a15 == pytest.approx(_bilinear_area((0, 0, 0), (.04, 0, 0), (0, .03, 0), (.04, .03, .015)), rel=1e-6)
    assert sum(c15, []) == pytest.approx([0, 0, 0, 0, .03, 0, .04, 0, 0, .04, .03, .015], abs=1e-9)
    kind, gap, pts, nseg = r("chains")
    assert kind == "NetBlend" and gap < 1e-8 and nseg == 2
    assert sum(pts, []) == pytest.approx(sum(map(list, sorted([(0, 0, 0), (0, .03, 0), (.02, -.005, .004),
                                                               (.02, .035, .006), (.04, 0, 0), (.04, .03, .01)])), []), abs=1e-9)


def test_boundary_surface_curves_trim_rebuild(r):
    """Three straight curves in direction 1 (the middle one lifted 5 mm) between two splines through
    their ends: every curve lies on the surface. Direction-1 lines running 10 mm past both
    direction-2 lines: untrimmed, the surface reaches the line ends; with trim it is exactly the
    bilinear patch over A B C D. A ruled surface between a line on Front Plane and one 20 mm over on
    Plane1 (30 mm off): moving Plane1 to 40 mm rebuilds it to the new plane strip, 40 x hypot(20, 40)."""
    r("bp = Model.new_part(units='mm')\nopened.append(bp)\n"
      "def sk(a_, b_):\n"
      "    with bp.sketch3d() as s:\n"
      "        s.line(a_, b_)\n"
      "    return s\n"
      "def spline(pts):\n"
      "    with bp.sketch3d() as s:\n"
      "        s.spline(pts)\n"
      "    return s\n"
      "def on(f, q): return min(math.dist(fc.GetClosestPointOn(*q)[:3], q) for fc in f.GetFaces())\n"
      "def free(f):\n"
      "    edges = [e for fc in f.GetFaces() for e in fc.GetEdges()]\n"
      "    fr = [e for e in edges if sum(x == e for x in edges) == 1]\n"
      "    return sorted({tuple(round(x, 9) for x in v.GetPoint()[:3]) for e in fr for v in (e.GetStartVertex(), e.GetEndVertex())})\n"
      "def area(f): return sum(fc.GetArea() for fc in f.GetFaces())\n"
      "lines = [sk((0, y, z), (.04, y, z)) for y, z in ((0, 0), (.015, .005), (.03, 0))]\n"
      "sides = [spline([(x, 0, 0), (x, .015, .005), (x, .03, 0)]) for x in (0., .04)]\n"
      "f3 = bp.boundary_surface(lines, sides)\n"
      "three = [f3.GetTypeName2(), max(on(f3, (x, y, z)) for x in (.005, .02, .035) for y, z in ((0, 0), (.015, .005), (.03, 0))), free(f3)]\n"
      "long = [sk((-.01, 0, 0), (.05, 0, 0)), sk((-.01, .03, -.0025), (.05, .03, .0125))]\n"
      "ends = [sk((0, 0, 0), (0, .03, 0)), sk((.04, 0, 0), (.04, .03, .01))]\n"
      "fu = bp.boundary_surface(long, ends)\nft = bp.boundary_surface(long, ends, trim=True)\n"
      "trims = [[f.GetTypeName2(), area(f), free(f)] for f in (fu, ft)]\n"
      "pl = bp.offset_plane(bp.planes.front, .03)\n"
      "with bp.sketch(bp.planes.front) as s1:\n    s1.line((0, 0), (.04, 0))\n"
      "with bp.sketch(pl) as s2:\n    s2.line((0, .02), (.04, .02))\n"
      "fr = bp.boundary_surface([s1, s2])\nname = fr.Name\nedit = [area(fr), free(fr)]\n"
      "bp.doc.Parameter('D1@' + pl.Name).SystemValue = .04\nassert bp.doc.ForceRebuild3(False)\n"
      "fr = bp.doc.FeatureByName(name)\nedit += [area(fr), free(fr), fr.GetErrorCode2(False)[0]]")
    kind, gap, pts = r("three")
    assert kind == "NetBlend" and gap < 1e-9
    assert sum(pts, []) == pytest.approx([0, 0, 0, 0, .03, 0, .04, 0, 0, .04, .03, 0], abs=1e-9)
    (ku, au, pu), (kt, at, pt) = r("trims")
    assert ku == kt == "NetBlend"
    assert sum(pu, []) == pytest.approx([-.01, 0, 0, -.01, .03, -.0025, .05, 0, 0, .05, .03, .0125], abs=1e-9)
    assert sum(pt, []) == pytest.approx([0, 0, 0, 0, .03, 0, .04, 0, 0, .04, .03, .01], abs=1e-9)
    assert at == pytest.approx(_bilinear_area((0, 0, 0), (.04, 0, 0), (0, .03, 0), (.04, .03, .01)), rel=1e-6)
    assert au > at
    a30, p30, a40, p40, err = r("edit")
    assert a30 == pytest.approx(.04 * math.hypot(.02, .03), rel=1e-9)
    assert a40 == pytest.approx(.04 * math.hypot(.02, .04), rel=1e-9) and err == 0
    assert sum(p30, []) == pytest.approx([0, 0, 0, 0, .02, .03, .04, 0, 0, .04, .02, .03], abs=1e-9)
    assert sum(p40, []) == pytest.approx([0, 0, 0, 0, .02, .04, .04, 0, 0, .04, .02, .04], abs=1e-9)


SWEEP_FIXTURE = (
    "import math\n"
    "with {n}.sketch({n}.planes.front) as s:\n    s.rect((0,0),10*mm,4*mm)\n"
    "with {n}.sketch3d() as path:\n{path}"
    "r0=math.hypot(5,2)*mm; a0=math.atan2(2,5); guides=[]\n"
    "for off in (0,math.pi)[:{nguides}]:\n"
    "    with {n}.sketch3d() as g:\n"
    "        g.spline([(r0*math.cos(a0+off+k*math.pi/8),r0*math.sin(a0+off+k*math.pi/8),k*7.5*mm) for k in range(5)])\n"
    "    guides.append(g)\n"
    "def top_vertices(body,zmin):\n"
    "    vs=set()\n"
    "    for fc in body.GetFaces():\n"
    "        for e in fc.GetEdges():\n"
    "            for v in (e.GetStartVertex(),e.GetEndVertex()):\n"
    "                p=v.GetPoint()\n"
    "                if p[2]>zmin: vs.add(tuple(round(x/mm,3) for x in p[:3]))\n"
    "    return sorted(vs)\n")
STRAIGHT = "    path.line((0,0,0),(0,0,30*mm))\n"
HELIX = ("    path.spline([(20*mm*math.cos(k*math.pi/6)-20*mm,20*mm*math.sin(k*math.pi/6),k*8*mm) for k in range(7)])\n")


@pytest.mark.parametrize("orientation,nguides", [("guide", 1), ("guides", 2)])
def test_sweep_follows_guide_curves(r, orientation, nguides):
    # Guide helices start at the rectangle's corners and turn a quarter turn about the path:
    # following them turns the 10 x 4 profile by 90 degrees at the far end.
    r(NEW_PART.format(name="guidesweep") + "opened.append(guidesweep)\n"
      + SWEEP_FIXTURE.format(n="guidesweep", path=STRAIGHT, nguides=nguides)
      + f"f=guidesweep.sweep(s,path,guides=guides,orientation={orientation!r})")
    assert r("f.GetDefinition().TwistControlType") == (2 if nguides == 1 else 3)
    assert sum(r("top_vertices(guidesweep.bodies()[0],29.9*mm)"), []) == pytest.approx(
        [-2, -5, 30, -2, 5, 30, 2, -5, 30, 2, 5, 30], abs=1e-3)
    # the cross-section stays 10 x 4 (the guides are spline approximations of the helix)
    assert r("guidesweep.mass['volume']/mm**3") == pytest.approx(1200, rel=5e-3)
    assert r("guidesweep.doc.ForceRebuild3(False)") is True


def test_sweep_min_twist_and_direction(r):
    r(NEW_PART.format(name="orientsweep") + "opened.append(orientsweep)\n"
      + SWEEP_FIXTURE.format(n="orientsweep", path=HELIX, nguides=0)
      + "ends={}\n"
      "for o in ('path','min_twist','direction'):\n"
      "    f=orientsweep.sweep(s,path,orientation=o,merge=False,direction=orientsweep.planes.right if o=='direction' else None)\n"
      "    d=f.GetDefinition()\n"
      "    body=f.GetFaces()[0].GetBody()\n"
      "    ends[o]=(d.PathAlignmentType,top_vertices(body,40*mm),body.GetMassProperties(1)[3]/mm**3)\n"
      "    orientsweep.doc.ClearSelection2(True); f.Select2(False,0); orientsweep.doc.Extension.DeleteSelection2(0)\n")
    ends = r("ends")
    assert [ends[o][0] for o in ("path", "min_twist", "direction")] == [0, 10, 2]
    # the 3D helix twists a path-following profile; minimum twist ends elsewhere
    assert max(abs(a - b) for a, b in zip(sum(ends["path"][1], []), sum(ends["min_twist"][1], []))) > 1
    # aligned with the right plane's normal (X), the 10 mm edges stay parallel to X
    xs = sorted(v[0] for v in ends["direction"][1])
    assert xs[-1] - xs[0] == pytest.approx(10, abs=1e-3)
    assert sorted({v[0] for v in ends["direction"][1]}) == pytest.approx([xs[0], xs[0] + 10], abs=1e-3)


@pytest.mark.parametrize("align,removed", [(False, math.pi * 9 * 20 - 4.5), (True, math.pi * 9 * 20)])
def test_sweep_cut_align_end_faces(r, align, removed):
    # Wedge whose top face y = 20 + x/4 crosses the end of a 20 mm path: square to the path the
    # cut misses r^3/6 = 4.5 mm3 above y = 20 (x > 0) and overshoots as much below it (x < 0, outside
    # the body); aligned with the end face it ends on the slanted face, a whole 20 mm cylinder.
    r(NEW_PART.format(name="alignsweep") + "opened.append(alignsweep)\n"
      "with alignsweep.sketch(alignsweep.planes.front) as w:\n"
      "    w.line((-20*mm,0),(20*mm,0)); w.line((20*mm,0),(20*mm,25*mm))\n"
      "    w.line((20*mm,25*mm),(-20*mm,15*mm)); w.line((-20*mm,15*mm),(-20*mm,0))\n"
      "alignsweep.extrude(w,20*mm)\n"
      "with alignsweep.sketch(alignsweep.planes.top) as s:\n    s.circle((0,-10*mm),3*mm)\n"
      "with alignsweep.sketch3d() as path:\n    path.line((0,0,10*mm),(0,20*mm,10*mm))\n"
      f"f=alignsweep.sweep(s,path,cut=True,align_end_faces={align!r})")
    assert r("f.GetDefinition().AlignWithEndFaces") is align
    assert r("16000-alignsweep.mass['volume']/mm**3") == pytest.approx(removed, rel=2e-4)
    assert r("alignsweep.doc.ForceRebuild3(False)") is True


LOFT_ON_CYLINDER = (
    "with {n}.sketch({n}.planes.front) as c:\n    c.circle((0,0),10*mm)\n"
    "{n}.extrude(c,20*mm)\n"
    "top={n}.faces.normal(Z).largest()\n"
    "pl={n}.offset_plane({n}.planes.front,40*mm)\n"
    "with {n}.sketch(pl) as t:\n    t.circle((0,0),6*mm)\n"
    "def joint(model,z):\n"
    "    for fc in model.bodies()[0].GetFaces():\n"
    "        s=fc.GetSurface()\n"
    "        if s.IsPlane() or s.IsCylinder(): continue\n"
    "        p=fc.GetClosestPointOn(.05,0.,z)\n"
    "        ev=s.EvaluateAtPoint(p[0],p[1],p[2])\n"
    "        return list(p[:3]),list(ev[:3]),sorted([ev[9],ev[10]])\n")


@pytest.mark.parametrize("tangency", [None, "faces", "curvature"])
def test_loft_from_face_tangency(r, tangency):
    # Loft from the top face of a dia 20 cylinder to a dia 12 circle 20 mm higher. Free, the side
    # is a cone (normal tilted by atan(4/20)); tangent to the faces it leaves the cylinder vertically
    # but bends at once (axial curvature ~29 /m); curvature continuous it starts straight (~0 /m)
    # like the cylinder's own generators.
    r(NEW_PART.format(name="faceloft") + "opened.append(faceloft)\n"
      + LOFT_ON_CYLINDER.format(n="faceloft")
      + f"f=faceloft.loft([top,t],start_tangency={tangency!r})\n"
      "j=joint(faceloft,20.01*mm)")
    assert r("f.GetDefinition().StartTangencyType") == {None: 0, "faces": 3, "curvature": 4}[tangency]
    point, normal, k = r("j")
    assert point[2] == pytest.approx(.02, abs=2e-5) and point[0] == pytest.approx(.01, abs=1e-6)
    if tangency is None:
        assert normal[2] > .1        # leaves the cylinder at an angle
    else:
        assert normal == pytest.approx([1, 0, 0], abs=2e-4)
        assert k[1] == pytest.approx(1 / .0102, rel=.01)   # circumferential, ~1/r at the joint
        assert (k[0] > 20) if tangency == "faces" else (abs(k[0]) < 1)
    assert r("len(faceloft.bodies())") == 1
    assert r("faceloft.doc.ForceRebuild3(False)") is True
    assert r("joint(faceloft,20.01*mm)[2]") == pytest.approx(k, abs=.05)


@pytest.mark.parametrize("weight,volume", [(2., 9481.0397), (.5, 7620.0363)])
def test_loft_one_end_weight(r, weight, volume):
    # 20 x 20 square to 10 x 10 square 30 mm up, only the start normal to its profile: the side
    # leaves the base vertically, the longer tangent the fuller; the end is free.
    r(NEW_PART.format(name="oneend") + "opened.append(oneend)\n"
      "with oneend.sketch(oneend.planes.front) as a:\n    a.rect((0,0),20*mm,20*mm)\n"
      "pl=oneend.offset_plane(oneend.planes.front,30*mm)\n"
      "with oneend.sketch(pl) as b:\n    b.rect((0,0),10*mm,10*mm)\n"
      f"f=oneend.loft([a,b],start_normal=True,start_weight={weight!r})\n"
      "d=f.GetDefinition()\n"
      "side=min(oneend.bodies()[0].GetFaces(),key=lambda fc:math.dist(fc.GetClosestPointOn(.05,0.,.0001)[:3],(.05,0.,.0001)))\n"
      "ev=side.GetSurface().EvaluateAtPoint(*side.GetClosestPointOn(.05,0.,.0001)[:3])")
    assert r("[d.StartTangencyType,d.EndTangencyType,d.StartTangentLength]") == [1, 0, weight]
    assert r("oneend.mass['volume']/mm**3") == pytest.approx(volume, rel=1e-5)
    assert r("abs(ev[2])") < 2e-3          # vertical at the base
    assert r("oneend.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("influence", ["next_guide", "global", "next_sharp", "next_edge"])
def test_loft_guide_influence(r, influence):
    # One guide bulging out from the middle of the +X side. Next guide/global: the whole +X side
    # follows it (the side 5 mm off the guide bulges as far); next sharp/next edge: the bulge stays
    # around the guide.
    r(NEW_PART.format(name="influence") + "opened.append(influence)\n"
      "with influence.sketch(influence.planes.front) as a:\n    a.rect((0,0),20*mm,20*mm)\n"
      "pl=influence.offset_plane(influence.planes.front,30*mm)\n"
      "with influence.sketch(pl) as b:\n    b.rect((0,0),10*mm,10*mm)\n"
      "with influence.sketch3d() as g:\n    g.spline([(10*mm,0,0),(16*mm,0,15*mm),(5*mm,0,30*mm)])\n"
      f"f=influence.loft([a,b],guides=g,guide_influence={influence!r})\n"
      "def reach(y):\n"
      "    best=None\n"
      "    for fc in influence.bodies()[0].GetFaces():\n"
      "        p=fc.GetClosestPointOn(.05,y,.011)\n"
      "        d=math.dist(p[:3],(.05,y,.011))\n"
      "        if best is None or d<best[0]: best=(d,list(p[:3]))\n"
      "    return best[1]\n"
      "far=reach(5*mm)")
    assert r("f.GetDefinition().GuideCurveInfluence") == {"next_guide": 0, "next_sharp": 1, "next_edge": 2, "global": 3}[influence]
    peak = r("reach(0.)")
    assert peak[0] == pytest.approx(.016, abs=1e-3)   # the guide's bulge either way
    if influence in ("next_guide", "global"):
        far = r("far")
        assert far[0] == pytest.approx(peak[0], abs=1e-5) and far[1] == pytest.approx(.005, abs=1e-6)
    else:
        assert r("far[1]") < .001       # nearest bulge is back at the guide
    assert r("influence.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("tangency", [None, "faces"])
def test_surface_loft_from_edge_tangent(r, tangency):
    # Surface loft from the cylinder's top edge: tangent to its side it leaves vertically.
    r(NEW_PART.format(name="sloft") + "opened.append(sloft)\n"
      + LOFT_ON_CYLINDER.format(n="sloft")
      + f"f=sloft.surface_loft([list(top.GetEdges())[0],t],start_tangency={tangency!r})\n"
      "face=f.GetFaces()[0]\n"
      "p=face.GetClosestPointOn(.05,0.,.02001)\n"
      "ev=face.GetSurface().EvaluateAtPoint(p[0],p[1],p[2])\n"
      "n=list(ev[:3])")
    assert r("f.GetTypeName2()") == "BlendRefSurface"
    assert r("[p[0],p[2]]") == pytest.approx([.01, .02], abs=1e-5)
    if tangency:
        assert r("n") == pytest.approx([1, 0, 0], abs=2e-4)
    else:
        assert r("n[2]") > .1
    msg = r("try:\n    sloft.surface_loft([list(top.GetEdges())[0],t],start_tangency='curvature')\n    m='none'\n"
            "except ValueError as e:\n    m=str(e)\nm")
    assert "curvature" in msg


@pytest.mark.parametrize("outward,from_wall,added,half", [
    (False, False, 36 * (36 - 324 * math.tan(math.radians(1))), {3: 1 - 17 * math.tan(math.radians(1)), 19: 1 - math.tan(math.radians(1))}),
    (True, False, 36 * (36 + 324 * math.tan(math.radians(1))), {3: 1 + 17 * math.tan(math.radians(1)), 19: 1 + math.tan(math.radians(1))}),
    (False, True, 36 * (36 + 324 * math.tan(math.radians(1))), {3: 1 + math.tan(math.radians(1)), 19: 1 + 17 * math.tan(math.radians(1))}),
])
def test_rib_draft(r, outward, from_wall, added, half):
    # Open 40 x 40 x 20 box, 2 mm walls; a 2 mm rib across it from its rim (z 20) down to the floor
    # (z 2): 36 mm long, 18 mm high. Drafted 1 deg per face, the half-thickness changes by tan(1 deg)
    # per mm away from where the thickness holds (the sketch plane, or the floor from the wall).
    r(NEW_PART.format(name="ribdraft") + "opened.append(ribdraft)\n"
      "from swpy import geometry as geo\n"
      "with ribdraft.sketch(ribdraft.planes.front) as s:\n    s.rect((0,0),40*mm,40*mm)\n"
      "ribdraft.extrude(s,20*mm)\nribdraft.shell(ribdraft.faces.normal(Z).largest(),2*mm)\n"
      "v0=ribdraft.mass['volume']\npl=ribdraft.offset_plane(ribdraft.planes.front,20*mm)\n"
      "with ribdraft.sketch(pl) as s:\n    s.line((-20*mm,0),(20*mm,0))\n"
      f"f=ribdraft.rib(s,2*mm,normal=True,draft=math.radians(1),draft_outward={outward!r},draft_from_wall={from_wall!r})\n"
      "d=f.GetDefinition()\n"
      "half={}\n"
      "for z in (3,19):\n"
      "    hits=geo.ray_intersections(ribdraft,ribdraft.bodies(),[(5*mm,-10*mm,z*mm)],[(0,1,0)])\n"
      "    half[z]=max(-h['point'][1] for h in hits)/mm\n")
    assert r("[d.EnableDraft,d.DraftOutward,d.DraftFromWall]") == [True, outward, from_wall]
    assert r("d.DraftAngle") == pytest.approx(math.radians(1))
    assert r("(ribdraft.mass['volume']-v0)/mm**3") == pytest.approx(added, rel=1e-6)
    got = r("half")
    assert [got["3"] if "3" in got else got[3], got["19"] if "19" in got else got[19]] == pytest.approx([half[3], half[19]], abs=1e-4)
    assert r("ribdraft.doc.ForceRebuild3(False)") is True


def test_edit_shell_thicknesses(r):
    # 20 x 30 x 20 block, top open, 2 mm walls, +X 3 mm and +Y 4 mm: cavity 15 x 24 x 18.
    r(NEW_PART.format(name="editshell") + "opened.append(editshell)\n"
      "with editshell.sketch(editshell.planes.front) as s:\n    s.rect((0,0),20*mm,30*mm)\n"
      "editshell.extrude(s,20*mm)\n"
      "f=editshell.shell(editshell.faces.normal(Z).largest(),2*mm,alternate=[(editshell.faces.normal(X).largest(),3*mm),"
      "(editshell.faces.normal(Y).largest(),4*mm)])\n"
      "vols=[editshell.mass['volume']/mm**3]\n"
      "editshell.edit_shell(f,alternate=[5*mm,4*mm]); vols.append(editshell.mass['volume']/mm**3)\n"
      "editshell.edit_shell(f,alternate=[3*mm,6*mm]); vols.append(editshell.mass['volume']/mm**3)\n"
      "editshell.edit_shell(f,thickness=1*mm); vols.append(editshell.mass['volume']/mm**3)\n"
      "d=f.GetDefinition()\n"
      "try:\n    editshell.edit_shell(f,alternate=[3*mm]); err=None\nexcept ValueError as e:\n    err=str(e)\n")
    cavity = lambda wall, tx, ty: (20 - wall - tx) * (30 - wall - ty) * (20 - wall)
    assert r("vols") == pytest.approx([12000 - cavity(2, 3, 4), 12000 - cavity(2, 5, 4),
                                       12000 - cavity(2, 3, 6), 12000 - cavity(1, 3, 6)])
    assert r("[d.Thickness,d.GetMultipleThicknessAtIndex(0),d.GetMultipleThicknessAtIndex(1)]") == pytest.approx([.001, .003, .006])
    assert "2 other-thickness" in r("err")
    assert r("editshell.doc.ForceRebuild3(False)") is True
    assert r("editshell.mass['volume']/mm**3") == pytest.approx(12000 - cavity(1, 3, 6))


def test_dims_inactive_configurations_without_activation(r):
    # Values set per configuration are read natively, no activation. A configuration not built since
    # a change to "all" reads a false 0 natively: "auto" checks it by activation, False reports None.
    r(NEW_PART.format(name="cfgread") + "opened.append(cfgread)\n"
      "with cfgread.sketch(cfgread.planes.front) as s:\n    s.rect((0,0),20*mm,20*mm)\n"
      "f=cfgread.extrude(s,10*mm)\nname='D1@'+f.Name\nbase=cfgread.active_configuration\n"
      "cfgread.add_configuration('B',activate=False)\ncfgread.add_configuration('C',activate=False)\n"
      "cfgread.dims.set(name,25*mm,configurations=['B'])\ncfgread.dims.set(name,35*mm,configurations=['C'])\n"
      "switches=[]\norig_activate=cfgread.activate_configuration\n"
      "cfgread.activate_configuration=lambda c:(switches.append(c),orig_activate(c))[1]\n"
      "face=cfgread.faces.normal(Z).largest()\n"
      "first=cfgread.dims.get_values(name,configurations='all')\nn_first=len(switches)\n"
      "area=face.GetArea()\n"
      "cfgread.dims.set(name,12*mm,configurations='all')\n"
      "raw=cfgread.dims.get_values(name,configurations='all',activate=False)\n"
      "checked=cfgread.dims.get_values(name,configurations='all')\n"
      "del cfgread.activate_configuration\n")
    assert r("first") == {r("base"): pytest.approx(.01), "B": pytest.approx(.025), "C": pytest.approx(.035)}
    assert r("n_first") == 0                       # nothing activated, the face proxy still answers
    assert r("area") == pytest.approx(.0004)
    assert r("raw") == {r("base"): pytest.approx(.012), "B": None, "C": None}
    assert r("checked") == {r("base"): pytest.approx(.012), "B": pytest.approx(.012), "C": pytest.approx(.012)}
    assert r("switches") == ["B", "C", r("base")]
    assert r("cfgread.active_configuration") == r("base")


NESTED_ASM = (
    "nb = Model.new_part(units='mm')\n"
    "with nb.sketch(nb.planes.front) as s:\n    s.rect((0, 0), 20 * mm, 10 * mm)\n"
    "nb.extrude(s, 5 * mm)\nnbpath = nb.save(os.path.join(out, 'nblk.SLDPRT'))\n"
    "ns = Model.new_assembly(units='mm')\nns.add_component(nbpath)\nns.add_component(nbpath, (.05, 0, 0))\n"
    "nspath = ns.save(os.path.join(out, 'nsub.SLDASM'))\n"
    "nt = Model.new_assembly(units='mm')\n"
    "nt.add_component(nspath)\nnt.add_component(nspath, (0, .1, 0))\nnt.add_component(nbpath, (0, .2, 0))\n"
    "ntpath = nt.save(os.path.join(out, 'ntop.SLDASM'))\n"
    "for d in (nt, ns, nb):\n    d.close()\n"
    "nt = Model.open(ntpath)\nopened.append(nt)\n")


def test_nested_component_tree_and_bom(r):
    r(NEW_PART.format(name="unused") + "opened.append(unused)\n" + NESTED_ASM
      + "tree = nt.component_tree()\n"
      "rows = [(t['name'], t['parent'], t['depth'], os.path.basename(t['path']), t['state'], t['virtual']) for t in tree]\n"
      "flat = [(b['name'], b['quantity']) for b in nt.bom(top_level=False, parts_only=True)]\n"
      "nested = [(b['name'], b['quantity']) for b in nt.bom(top_level=False)]\n")
    rows = r("rows")
    assert len(rows) == 7
    assert sorted(x[:4] for x in rows) == [
        ["nblk-1", None, 0, "nblk.SLDPRT"],
        ["nsub-1", None, 0, "nsub.SLDASM"], ["nsub-1/nblk-1", "nsub-1", 1, "nblk.SLDPRT"], ["nsub-1/nblk-2", "nsub-1", 1, "nblk.SLDPRT"],
        ["nsub-2", None, 0, "nsub.SLDASM"], ["nsub-2/nblk-1", "nsub-2", 1, "nblk.SLDPRT"], ["nsub-2/nblk-2", "nsub-2", 1, "nblk.SLDPRT"]]
    names = [x[0] for x in rows]          # tree order: children straight after their parent
    for sub in ("nsub-1", "nsub-2"):
        i = names.index(sub)
        assert sorted(names[i + 1:i + 3]) == [sub + "/nblk-1", sub + "/nblk-2"]
    assert {x[4] for x in rows} == {"resolved"} and not any(x[5] for x in rows)
    assert r("flat") == [["nblk", 5]]
    assert r("nested") == [["nblk", 5], ["nsub", 2]]
    assert r("nt.mass['volume'] / mm**3") == pytest.approx(5 * 1000)


def test_lightweight_and_virtual_components(r):
    # an assembly still open from the test before keeps nsub loaded, and lightweight does not take
    r("for d in list(sw.GetDocuments() or []):\n"
      "    if d.GetTitle().lower().startswith(('ntop', 'nsub', 'nblk')):\n        sw.CloseDoc(d.GetTitle())\n")
    r(NEW_PART.format(name="unused2") + "opened.append(unused2)\n" + NESTED_ASM
      + "nt.set_component_state('nsub-1', 'lightweight')\n"
      "states = {t['name']: t['state'] for t in nt.component_tree()}\n"
      "lw_mass = nt.mass['volume'] / mm**3\n"
      "nt.set_component_state('nsub-1', 'resolved')\n"
      "resolved = {t['name']: t['state'] for t in nt.component_tree()}\n"
      "v = nt.make_virtual(nt.component('nblk-1'))\n"
      "vrow = [(t['name'], t['virtual']) for t in nt.component_tree() if t['depth'] == 0]\n"
      "vp = nt.add_virtual_part()\n"
      "with nt.edit_virtual_part(vp) as vm:\n"
      "    with vm.sketch(vm.planes.front) as s:\n        s.rect((0, -.05), 10 * mm, 10 * mm)\n"
      "    vm.extrude(s, 10 * mm)\n"
      "active = sw.ActiveDoc.GetTitle() == nt.doc.GetTitle()\n"
      "after = [(b['name'], b['quantity']) for b in nt.bom()]\n"
      "total = nt.mass['volume'] / mm**3\n")
    states = r("states")
    # lightweight goes with the referenced file: both copies of nsub go together, the parts in them
    # (another file) and the loose part stay resolved
    assert states == {"nsub-1": "lightweight", "nsub-2": "lightweight", "nblk-1": "resolved",
                      **{f"nsub-{i}/nblk-{j}": "resolved" for i in (1, 2) for j in (1, 2)}}
    assert r("lw_mass") == pytest.approx(5000)
    assert set(r("resolved").values()) == {"resolved"}
    assert r("[nt.component('nsub-1/nblk-1').Name2, nt.component('nblk-9')]") == ["nsub-1/nblk-1", None]
    assert r("v.IsVirtual") is True and r("v.Name2").startswith("Copy of nblk^ntop")
    assert sorted(r("vrow")) == sorted([[r("v.Name2"), True], ["nsub-1", False], ["nsub-2", False]])
    assert r("vp.IsVirtual") is True and r("active") is True
    assert r("total") == pytest.approx(5000 + 1000)       # the new virtual part's 10 mm cube counts
    names = sorted(x[0] for x in r("after"))
    assert len(names) == 3 and "nsub" in names and any(n.startswith("Copy of nblk^ntop") for n in names)
    assert any(n.startswith("Part") and n.endswith("^ntop") for n in names)


BAR_PART = (
    "bar = Model.new_part(units='mm')\nopened.append(bar)\n"
    "with bar.sketch(bar.planes.front) as s:\n    s.rect((0, 0), 100 * mm, 20 * mm)\n"
    "bar.extrude(s, 10 * mm)\n"
    "with bar.sketch(bar.faces.normal(Z).largest()) as s:\n    s.circle((30 * mm, 0), 4 * mm)\n"
    "bar.cut(s, None)\nbar.save(os.path.join(out, 'gbar.SLDPRT'))\n"
    "def axes(v):\n"
    "    t = list(v.ModelToViewTransform.ArrayData)\n"
    "    return [[round(t[3 * i + j], 6) for j in range(3)] for i in range(3)]\n")


@pytest.mark.parametrize("mode", ["standard", "first_angle"])
def test_drawing_projection_angle(r, mode):
    # Rows: where model x, y, z go in the view (sheet x right, y up, z out of the sheet). The top view
    # (model +y towards the viewer) is above the front in third angle, below it in first angle; the
    # side view to the right of the front shows the right side (+x towards the viewer) in third
    # angle, the left side (+x away) in first angle.
    r(BAR_PART + f"pd = bar.create_drawing('gb', views={mode!r}, units='mm')\nopened.append(pd)\n"
      "vs = pd.views()\ngot = [(list(v.Position), axes(v)) for v in vs]")
    (front_at, front), (top_at, top), (side_at, side) = r("got")
    assert front == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    assert top[1] == [0, 0, 1] and top[2] == [0, -1, 0]
    assert top_at[0] == pytest.approx(front_at[0]) and side_at[1] == pytest.approx(front_at[1])
    if mode == "standard":
        assert top_at[1] > front_at[1] and side_at[0] > front_at[0] and side[0] == [0, 0, 1]
    else:
        assert top_at[1] < front_at[1] and side_at[0] > front_at[0] and side[0] == [0, 0, -1]


def test_drawing_break_crop_broken_out(r):
    r(BAR_PART + "pd = bar.create_drawing('gb', views='first_angle', units='mm')\nopened.append(pd)\n"
      "front, top, side = pd.views()\n"
      "scale, gap = front.ScaleDecimal, front.BreakLineGap\n"
      "b0 = list(front.GetOutline())\npd.break_view(front, (-40 * mm, 0, 0), (0, 0, 0))\nb1 = list(front.GetOutline())\n"
      "c0 = list(top.GetOutline())\npd.crop_view(top, (30 * mm, 0, 5 * mm), 12 * mm)\nc1 = list(top.GetOutline())\n"
      "hatch0 = side.GetFaceHatchCount()\n"
      "pd.broken_out_section(side, (30 * mm, 0, 5 * mm), 8 * mm, 40 * mm)\n"
      "got = [side.GetBreakOutSectionCount(), side.GetFaceHatchCount(), top.IsCropped(), front.IsBroken()]\n"
      "try:\n    pd.crop_view(front, (0, 0, 0), 5 * mm); err = None\nexcept FeatureError as e:\n    err = str(e)\n")
    scale, gap = r("[scale, gap]")
    b0, b1 = r("b0"), r("b1")
    # 40 mm of model at the view scale, less the gap the break lines keep
    assert (b0[2] - b0[0]) - (b1[2] - b1[0]) == pytest.approx(.04 * scale - gap, abs=1e-6)
    assert b1[1] == pytest.approx(b0[1]) and b1[3] == pytest.approx(b0[3])
    c0, c1 = r("c0"), r("c1")
    assert c1[2] - c1[0] < (c0[2] - c0[0]) / 2 and c0[0] < c1[0] < c1[2] < c0[2]
    assert r("hatch0") == 0 and r("got") == [1, r("side.GetFaceHatchCount()"), True, True]
    assert r("side.GetFaceHatchCount()") > 0
    assert "cannot be cropped" in r("err")      # a broken view


def test_export_options_restore_settings(r):
    # 20 x 30 x 10 block with a dia 10 hole. STEP schema per AP; STL binary (84 + 50 n bytes) or
    # ASCII, in mm or m (20 mm wide: 20 or 0.02), coarse fewer triangles than fine. The application
    # settings the options use are back as they were afterwards.
    r(NEW_PART.format(name="expo") + "opened.append(expo)\n"
      "import struct\nfrom swpy import swconst as C\n"
      "I, T = C.swUserPreferenceIntegerValue_e, C.swUserPreferenceToggle_e\n"
      "def prefs():\n"
      "    return [sw.GetUserPreferenceIntegerValue(I.swStepAP), sw.GetUserPreferenceIntegerValue(I.swExportStlUnits),"
      " sw.GetUserPreferenceIntegerValue(I.swSTLQuality), sw.GetUserPreferenceToggle(T.swSTLBinaryFormat)]\n"
      "with expo.sketch(expo.planes.front) as s:\n    s.rect((0, 0), 20 * mm, 30 * mm)\n    s.circle((0, 0), 5 * mm)\n"
      "expo.extrude(s, 10 * mm)\nbefore = prefs()\n"
      "def schema(ap):\n"
      "    txt = open(expo.export(os.path.join(out, f'e{ap}.step'), options={'ap': ap}), encoding='latin-1').read()\n"
      "    return txt[txt.index('FILE_SCHEMA'):].split(\"'\")[1]\n"
      "schemas = [schema(203), schema(214)]\n"
      "def stl(name, **o):\n"
      "    data = open(expo.export(os.path.join(out, name), options=o), 'rb').read()\n"
      "    if data[:5] == b'solid':\n"
      "        xs = [float(l.split()[1]) for l in data.decode().splitlines() if l.strip().startswith('vertex')]\n"
      "        return ['ascii', len(xs) // 3, round(max(xs) - min(xs), 6)]\n"
      "    n = struct.unpack('<I', data[80:84])[0]\n"
      "    xs = [struct.unpack('<f', data[84 + 50 * k + 12 + 12 * j:88 + 50 * k + 12 + 12 * j])[0] for k in range(n) for j in range(3)]\n"
      "    return ['binary', n, len(data) == 84 + 50 * n, round(max(xs) - min(xs), 6)]\n"
      "stls = [stl('a.stl', binary=True, units='mm', quality='fine'), stl('b.stl', binary=False, units='m', quality='fine'),"
      " stl('c.stl', binary=True, units='mm', quality='coarse')]\n"
      "after = prefs()\n"
      "errs = []\n"
      "for bad in ({'ap': 242}, {'binary': True}):\n"
      "    try:\n        expo.export(os.path.join(out, 'x.step'), options=bad)\n"
      "    except ValueError as e:\n        errs.append(str(e))\n")
    assert r("schemas") == ["CONFIG_CONTROL_DESIGN", "AUTOMOTIVE_DESIGN"]
    fine, ascii_m, coarse = r("stls")
    assert fine[0] == "binary" and fine[2] is True and fine[3] == pytest.approx(20, abs=1e-4)
    assert ascii_m[0] == "ascii" and ascii_m[1] == fine[1] and ascii_m[2] == pytest.approx(.02, abs=1e-7)
    assert coarse[0] == "binary" and coarse[1] < fine[1]
    assert r("after") == r("before")
    errs = r("errs")
    assert "203 or 214" in errs[0] and "not supported for .step" in errs[1]


def test_save_and_export_warnings(r):
    # A fillet made too big fails on rebuild: saving and exporting still work (last good geometry)
    # but SOLIDWORKS warns RebuildError.
    r(NEW_PART.format(name="warned") + "opened.append(warned)\n"
      "import warnings\nfrom swpy.drawing import SaveWarning\n"
      "with warned.sketch(warned.planes.front) as s:\n    s.rect((0, 0), 20 * mm, 30 * mm)\n"
      "warned.extrude(s, 10 * mm)\nfl = warned.fillet(warned.edges.parallel(Z), 4 * mm)\n"
      "clean = []\n"
      "with warnings.catch_warnings(record=True) as w:\n"
      "    warnings.simplefilter('always')\n"
      "    warned.export(os.path.join(out, 'clean.step'))\n"
      "    clean = [str(x.message) for x in w]\n"
      "warned.doc.Parameter('D1@' + fl.Name).SystemValue = 40 * mm\nwarned.doc.EditRebuild3()\n"
      "with warnings.catch_warnings(record=True) as w:\n"
      "    warnings.simplefilter('always')\n"
      "    p1 = warned.export(os.path.join(out, 'warned.step'))\n"
      "    p2 = warned.save(os.path.join(out, 'warned.SLDPRT'))\n"
      "    got = [(x.category.__name__, str(x.message)) for x in w]\n"
      "try:\n    warned.export(os.path.join(out, 'warned2.step'), on_warning='raise'); err = None\n"
      "except FeatureError as e:\n    err = str(e)\n"
      "with warnings.catch_warnings(record=True) as w:\n"
      "    warnings.simplefilter('always')\n"
      "    warned.export(os.path.join(out, 'warned3.step'), on_warning='ignore')\n"
      "    ignored = len(w)\n")
    assert r("clean") == []
    got = r("got")
    assert [g[0] for g in got] == ["SaveWarning", "SaveWarning"]
    assert all("RebuildError" in g[1] for g in got)
    assert r("os.path.exists(p1) and os.path.exists(p2)") is True
    assert "RebuildError" in r("err") and r("ignored") == 0


def test_surface_sweep_follows_guide_curves(r):
    # The rectangle's diagonal swept up the 30 mm path between the two corner helices: following
    # both guides, the far edge is the diagonal turned by 90 degrees.
    r(NEW_PART.format(name="sguide") + "opened.append(sguide)\n"
      + SWEEP_FIXTURE.format(n="sguide", path=STRAIGHT, nguides=2).replace(
          "    s.rect((0,0),10*mm,4*mm)\n", "    s.line((-5*mm,-2*mm),(5*mm,2*mm))\n")
      + "f=sguide.surface_sweep(s,path,guides=guides,orientation='guides')\n"
      "face=f.GetFaces()[0]\n")
    assert r("f.GetDefinition().TwistControlType") == 3
    assert sum(r("top_vertices(face.GetBody(),29.9*mm)"), []) == pytest.approx([-2, 5, 30, 2, -5, 30], abs=1e-3)
    # a helicoid strip: half-width a, turning k = (pi/2)/30 mm per mm of height
    a, k = math.hypot(5, 2), (math.pi / 2) / 30
    helicoid = 2 * 30 * (a / 2 * math.sqrt(1 + (k * a) ** 2) + math.asinh(k * a) / (2 * k))
    assert r("face.GetArea()/mm**2") == pytest.approx(helicoid, rel=5e-3)


# ------------------------------------------------------------------ B55: conics, replace face, freeform, fill layouts, mold tools, modeler bodies
def _conic_area(rho):
    """Area between the chord (0,0)-(40,0) mm and the conic through control (20,20) mm."""
    w = rho / (1 - rho)
    pts = []
    for i in range(4001):
        t = i / 4000
        b0, b1, b2 = (1 - t) ** 2, 2 * w * t * (1 - t), t * t
        d = b0 + b1 + b2
        pts.append(((b1 * 20 + b2 * 40) / d, (b1 * 20) / d))
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


@pytest.mark.parametrize("rho", [0.3, 0.5, 0.7])
def test_sketch_conic(r, rho):
    # Conic from (0,0) to (40,0) mm, end tangents through (20,20) mm: the rational quadratic Bezier
    # with middle weight rho/(1-rho). Every sample of it lies on SOLIDWORKS' curve (to 1e-9 m), and the
    # closed profile (conic + chord) extruded 10 mm has the integrated area x 10 mm, to the accuracy
    # of SOLIDWORKS' mass properties on this face (they and the face area stray by up to 4e-4).
    r(NEW_PART.format(name="conic") + "opened.append(conic)\n"
      "from swpy import geometry as geo\n"
      f"w={rho}/(1-{rho})\n"
      "def B(t):\n    b0,b1,b2=(1-t)**2,2*w*t*(1-t),t*t\n    d=b0+b1+b2\n"
      "    return ((b1*20+b2*40)*mm/d,(b1*20)*mm/d,0.)\n"
      "with conic.sketch(conic.planes.front) as s:\n"
      f"    seg=s.conic((0,0),(40*mm,0),(20*mm,20*mm),{rho})\n"
      "    s.line((40*mm,0),(0,0))\n"
      "    kind=seg.GetType()\n    cv=seg.GetCurve()\n"
      "    dev=max(math.dist(geo.closest_point(cv,B(i/20)),B(i/20)) for i in range(21))\n"
      "conic.extrude(s,10*mm)\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "with conic.sketch(conic.planes.top) as s2:\n"
      "    e_line=err(lambda: s2.conic((0,0),(40*mm,0),(20*mm,0)))\n"
      "    e_rho=err(lambda: s2.conic((0,0),(40*mm,0),(20*mm,20*mm),1.0))\n"
      "    s2.point((0,0))\n")
    assert r("kind") == 5
    assert r("dev") < 1e-9
    assert r("conic.mass['volume']/mm**3") == pytest.approx(_conic_area(rho) * 10, rel=5e-4)
    if rho == 0.5:
        assert _conic_area(rho) == pytest.approx(800 / 3, rel=1e-6)  # Archimedes: 2/3 of the control triangle
    assert r("[e_line,e_rho]") == ["ValueError", "ValueError"]


@pytest.mark.parametrize("curved", [False, True])
def test_replace_face(r, curved):
    # 40 x 30 x 10 block; its top face is replaced by a sheet extruded 40 mm across it: the plane
    # z = 15 (volume 40 x 30 x 15), or the arc through (+-25, 12) and (0, 16) mm (radius 80.125,
    # volume 30 x the area under the arc over |x| <= 20).
    R = (25 ** 2 + 4 ** 2) / 8
    c = 16 - R
    F = lambda x: (x * math.sqrt(R * R - x * x) + R * R * math.asin(x / R)) / 2
    expected = 30 * (c * 40 + F(20) - F(-20)) if curved else 18000
    r(NEW_PART.format(name="rface") + "opened.append(rface)\n"
      "with rface.sketch(rface.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      "rface.extrude(s,10*mm)\n"
      "with rface.sketch(rface.planes.top) as s:\n"
      + ("    s.segments.append(rface.doc.SketchManager.Create3PointArc(-25*mm,-12*mm,0,25*mm,-12*mm,0,0,-16*mm,0))\n"
         if curved else "    s.line((-25*mm,-15*mm),(25*mm,-15*mm))\n") +
      "sf=rface.surface_extrude(s,40*mm,both=True)\n"
      "f=rface.replace_face(rface.faces.normal(Z).largest(),sf)\n"
      "d=f.GetDefinition()\nd.AccessSelections(rface.doc,None)\n"
      "counts=[d.GetFacesForReplacementCount(),d.GetReplacementSurfacesCount()]\nd.ReleaseSelectionAccess()\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_solid=err(lambda: rface.replace_face(rface.faces.normal(X).largest(),rface.bodies()[0]))\n")
    assert r("f.GetTypeName2()") == "ReplaceFace"
    assert r("counts") == [1, 1]
    assert r("rface.mass['volume']/mm**3") == pytest.approx(expected, rel=1e-9)
    assert r("rface.bodies()[0].GetBodyBox()[5]/mm") == pytest.approx(16 if curved else 15, abs=1e-6)
    assert r("e_solid") == "ValueError"
    assert r("rface.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("height", [5, -3])
def test_freeform_centre(r, height):
    # 40 x 30 x 10 block: the top face's centre moves `height` mm along +Z, its edges stay at z = 10.
    r(NEW_PART.format(name="ffm") + "opened.append(ffm)\n"
      "from swpy import geometry as geo\n"
      "with ffm.sketch(ffm.planes.front) as s:\n    s.rect((0,0),40*mm,30*mm)\n"
      "ffm.extrude(s,10*mm)\n"
      f"f=ffm.freeform(ffm.faces.normal(Z).largest(),{height}*mm)\n"
      "def top(x,y):\n"
      "    return max(h['point'][2] for h in geo.ray_intersections(ffm,ffm.bodies(),[(x*mm,y*mm,50*mm)],[(0,0,-1)]))/mm\n"
      "zs=[top(0,0),top(19.999,0),top(0,14.999),top(19.999,14.999)]\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_zero=err(lambda: ffm.freeform(ffm.faces.normal(X).largest(),0))\n")
    assert r("f.GetTypeName2()") == "PPGordonFeature"
    zs = r("zs")
    assert zs[0] == pytest.approx(10 + height, abs=1e-3)
    assert zs[1:] == pytest.approx([10, 10, 10], abs=2e-2)
    v = r("ffm.mass['volume']/mm**3")
    assert (v - 12000) * height > 0
    assert r("e_zero") == "ValueError"


@pytest.mark.parametrize("outline,face,points", [
    # 40 x 24 rectangle turned 30 deg (Freeform frame from the first edge), top face
    ("rot", "top", [((-4, -6), 4), ((6, 8), -2), ((12, -2), 3)]),
    # trapezoid, top face
    ("trap", "top", [((-6, -5), 3.5), ((8, 6), 2), ((0, 8), -1.5)]),
    # axis-aligned 40 x 30 block, side face x = 20 (frame = the plane's UV)
    ("rect", "side", [((20, -8, 3), 4), ((20, 6, 7), 2.5)]),
])
def test_freeform_points(r, outline, face, points):
    # The deformed face passes through every point + height * outward normal; the boundary stays.
    import math
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    rot = [(5 + c * x - s_ * y, 3 + s_ * x + c * y) for x, y in ((-20, -12), (20, -12), (20, 12), (-20, 12))]
    corners = {"rot": rot, "trap": [(-20, -12), (25, -12), (12, 14), (-8, 14)],
               "rect": [(-20, -15), (20, -15), (20, 15), (-20, 15)]}[outline]
    pts = [((p[0], p[1], 10) if len(p) == 2 else p, h) for p, h in points]
    normal = (0, 0, 1) if face == "top" else (1, 0, 0)
    r(NEW_PART.format(name="ffp") + "opened.append(ffp)\n"
      "from swpy import geometry as geo\n"
      "with ffp.sketch(ffp.planes.front) as s:\n"
      f"    s.polyline([(x*mm,y*mm) for x,y in {corners!r}])\n"
      "ffp.extrude(s,10*mm)\n"
      f"face=ffp.faces.normal({normal}).largest()\n"
      f"pts=[([c*mm for c in p],h*mm) for p,h in {pts!r}]\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_off=err(lambda: ffp.freeform(face,points=[([c+.001*n for c,n in zip(pts[0][0],face.Normal)],.002)]))\n"
      "e_out=err(lambda: ffp.freeform(face,points=[([c+.05*abs(n-1) for c,n in zip(pts[0][0],face.Normal)],.002)]))\n"
      "v0=ffp.mass['volume']\n"
      "f=ffp.freeform(face,points=pts)\n"
      f"n={normal}\n"
      "def reach(p):\n"
      "    hs=geo.ray_intersections(ffp,ffp.bodies(),[[p[i]+n[i]*.05 for i in range(3)]],[[-x for x in n]])\n"
      "    return max(sum(h['point'][i]*n[i] for i in range(3)) for h in hs)/mm\n"
      "got=[reach(p) for p,h in pts]\n"
      "want=[(sum(p[i]*n[i] for i in range(3))+h)/mm for p,h in pts]\n"
      f"corners=[(x*mm,y*mm,10*mm) for x,y in {corners!r}]\n"
      "cen=[sum(p[i] for p in corners)/4 for i in range(3)]\n"
      "mids=[[(a[i]+b[i])/2 for i in range(3)] for a,b in zip(corners,corners[1:]+corners[:1])]\n"
      "edge_z=[reach([m[i]+(cen[i]-m[i])*.0002 for i in range(3)]) for m in mids] if n==(0,0,1) else []\n")
    assert r("f.GetTypeName2()") == "PPGordonFeature"
    assert r("got") == pytest.approx(r("want"), abs=5e-3)  # native fit: trapezoid within 2.3 um
    assert r("edge_z") == pytest.approx([10] * len(r("edge_z")), abs=2e-2)
    assert r("e_off") == "ValueError"
    assert r("e_out") == "ValueError"
    assert r("ffp.doc.ForceRebuild3(False)") is True


@pytest.mark.parametrize("layout,options,rings", [
    # seed at the plate centre; ring radius (mm) -> angles (deg) of the copies on it
    ("circular", "", {20: [0, 60, 120, 180, 240, 300]}),
    ("polygon", ",sides=6", {20: [0, 60, 120, 180, 240, 300], 34.64: [30, 150, 210, 330]}),
    ("polygon", ",sides=4", {14.14: [45, 135, 225, 315], 20: [0, 90, 180, 270]}),
])
def test_fill_pattern_layouts(r, layout, options, rings):
    # 100 x 80 plate, 6 mm hole at its centre; rings 20 mm apart, copies 20 mm apart, 4 mm margin.
    # Circular: the first ring (r 20) holds 6 copies; the second (r 40) copies are 360/14 deg apart.
    # A regular polygon ring has its corners on the circle (hexagon: corners r 20 and 40, the
    # second ring's edge midpoints at 40 cos 30 = 34.64; square: corners r 20, midpoints 14.14).
    r(DRIVEN_PLATE +
      "p, h = plate((0, 0))\n"
      "face = max(p.faces.planar(), key=lambda f: f.GetBox()[2] if abs(f.Normal[2]) > .99 else -1)\n"
      f"f = p.fill_pattern(h, face, bottom(p), .02, margin=.004, layout={layout!r}{options})\n"
      "pol = {}\n"
      "for x, y in centres(p):\n"
      "    pol.setdefault(round(math.hypot(x, y) * 1000, 2), []).append(round(math.degrees(math.atan2(y, x)) % 360, 2))\n"
      "pol = {k: sorted(v) for k, v in pol.items()}\n")
    pol = {float(k): v for k, v in r("pol").items()}
    assert pol[0.0] == [0.0]
    for radius, angles in rings.items():
        assert pol[radius] == pytest.approx(angles, abs=1e-2)
    if layout == "circular":
        assert set(pol) == {0.0, 20.0, 40.0}
        assert all(abs(a / (360 / 14) - round(a / (360 / 14))) < 1e-3 for a in pol[40.0])
    assert r("p.rebuild(force=True)") is True


def test_fill_pattern_count_and_seed_cut(r):
    # Instances per loop: circular, seed at the plate centre, 3 copies on the first ring (r 20 mm)
    # 120 degrees apart. Seed cuts (no seed feature) at the face centre on a square layout, 20 mm
    # apart with a 4 mm margin: 15 cuts in a 5 x 3 grid; the size is the requested one (SOLIDWORKS's
    # own calls leave r 4 / side 5.66 / ...), the square turned by seed_rotation.
    r(DRIVEN_PLATE +
      "p, h = plate((0, 0))\n"
      "top = lambda p: max(p.faces.planar(), key=lambda f: f.GetBox()[2] if abs(f.Normal[2]) > .99 else -1)\n"
      "p.fill_pattern(h, top(p), bottom(p), .02, margin=.004, layout='circular', count=3)\n"
      "ring = sorted(round(math.degrees(math.atan2(y, x)) % 360, 3) for x, y in centres(p)"
      " if abs(math.hypot(x, y) - .02) < 1e-6)\n"
      "cuts = {}\n"
      "for shape, size, rot in (('circle', .01, 0.), ('square', .006, math.radians(30)),"
      " ('diamond', .01, 0.), ('polygon', .005, 0.)):\n"
      "    q = Model.new_part(units='mm')\n    opened.append(q)\n"
      "    with q.sketch(q.planes.front) as s:\n        s.rect((0, 0), .1, .08)\n"
      "    q.extrude(s, .005)\n"
      "    v0 = q.mass['volume']\n"
      "    q.fill_pattern(None, top(q), bottom(q), .02, margin=.004, seed_cut=(shape, size), seed_rotation=rot,"
      " sides=5)\n"
      "    holes = [l for l in top(q).GetLoops() if not l.IsOuter()]\n"
      "    walls = [f for f in q.faces.planar() if abs(f.Normal[2]) < 1e-9 and max(abs(c) for c in f.GetBox()[:2]) < .01]\n"
      "    cuts[shape] = [len(holes), (v0 - q.mass['volume']) / 15 / .005,"
      " sorted(round(math.degrees(math.atan2(f.Normal[1], f.Normal[0])) % 90, 3) for f in walls),"
      " [round(c.GetSurface().CylinderParams[6], 9) for c in q.faces.cylindrical()][:1]]\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_perf = err(lambda: p.fill_pattern(h, top(p), bottom(p), .02, layout='perforated', count=3))\n")
    ring = r("ring")
    assert len(ring) == 3
    assert [(b - a) for a, b in zip(ring, ring[1:])] == pytest.approx([120, 120], abs=1e-2)   # centres to 1 um
    cuts = r("cuts")
    assert cuts["circle"][0] == 15 and cuts["circle"][1] == pytest.approx(math.pi * .005 ** 2, rel=1e-9)
    assert cuts["circle"][3] == [pytest.approx(.005, abs=1e-9)]
    assert cuts["square"][0] == 15 and cuts["square"][1] == pytest.approx(.006 ** 2, rel=1e-9)
    assert len(cuts["square"][2]) == 4 and cuts["square"][2] == pytest.approx([30] * 4, abs=1e-3)
    assert cuts["diamond"][0] == 15 and cuts["diamond"][1] == pytest.approx(.01 ** 2 / 2, rel=1e-9)
    assert cuts["polygon"][0] == 15
    assert cuts["polygon"][1] == pytest.approx(2.5 * .005 ** 2 * math.sin(math.radians(72)), rel=1e-9)
    assert r("e_perf") == "ValueError"


def test_fill_pattern_perforated(r):
    # Seed 15 mm in from the bottom-left corner; staggered rows: each copy's neighbours in the next row
    # are 20 mm away at +-`stagger` from x, so a row's copies are 2 x 20 cos(stagger) apart, the next
    # row 20 sin(stagger) higher and shifted 20 cos(stagger).
    r(DRIVEN_PLATE +
      "out = {}\n"
      "for st in (60, 45):\n"
      "    p, h = plate()\n"
      "    face = max(p.faces.planar(), key=lambda f: f.GetBox()[2] if abs(f.Normal[2]) > .99 else -1)\n"
      "    p.fill_pattern(h, face, bottom(p), .02, margin=.004, layout='perforated', stagger=math.radians(st))\n"
      "    out[st] = centres(p)\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_st = err(lambda: p.fill_pattern(h, face, bottom(p), .02, stagger=.5))\n"
      "e_sides = err(lambda: p.fill_pattern(h, face, bottom(p), .02, layout='polygon', sides=2))\n")
    for st in (60, 45):
        c = [tuple(v * 1000 for v in q) for q in r(f"out[{st}]")]
        assert (-35, -25) in [tuple(round(v, 6) for v in q) for q in c]
        rows = sorted(set(round(y, 3) for _, y in c))
        dy = 20 * math.sin(math.radians(st))
        assert [b - a for a, b in zip(rows, rows[1:])] == pytest.approx([dy] * (len(rows) - 1), abs=1e-3)
        first = sorted(x for x, y in c if abs(y - rows[0]) < 1e-3)
        second = sorted(x for x, y in c if abs(y - rows[1]) < 1e-3)
        step = 40 * math.cos(math.radians(st))
        assert [b - a for a, b in zip(first, first[1:])] == pytest.approx([step] * (len(first) - 1), abs=1e-3)
        assert (second[0] - first[0]) % step == pytest.approx(20 * math.cos(math.radians(st)), abs=1e-3)
    assert r("[e_st, e_sides]") == ["ValueError", "ValueError"]


MOLD_PART = (
    "from swpy import mold\n"
    "def molded(name, hole, dist=20, sketch_z=0):\n"
    "    p = Model.new_part(units='mm')\n    opened.append(p)\n"
    "    with p.sketch(p.planes.front) as s:\n        s.rect((0, 0), 40*mm, 30*mm)\n"
    "    p.extrude(s, 10*mm, draft=math.radians(5))\n"
    "    if hole:\n"
    "        with p.sketch(p.faces.normal(Z).largest()) as s2:\n            s2.circle((0, 0), 4*mm)\n"
    "        p.cut(s2)\n"
    "    bottom = p.faces.normal((0, 0, -1)).largest()\n"
    "    pl = p.parting_line([e for e in bottom.GetEdges() if e.GetCurve().IsLine()], p.planes.front)\n"
    "    if hole:\n"
    "        top = p.faces.normal(Z).largest()\n"
    "        p.shut_off_surface([e for e in top.GetEdges() if not e.GetCurve().IsLine()])\n"
    "    p.parting_surface(dist*mm)\n"
    "    plane = p.planes.front if sketch_z == 0 else p.offset_plane(p.planes.front, sketch_z*mm)\n"
    "    with p.sketch(plane) as s3:\n        s3.rect((0, 0), 60*mm, 50*mm)\n"
    "    return p, pl, s3\n"
    "def vols(p):\n"
    "    return sorted([round(b.GetBodyBox()[2]/mm, 6), round(b.GetBodyBox()[5]/mm, 6), b.GetMassProperties(0)[3]/mm**3]"
    " for b in p.bodies())\n")


def _drafted_box():
    a = 10 * math.tan(math.radians(5))
    return 10 / 6 * (1200 + 4 * (40 - a) * (30 - a) + (40 - 2 * a) * (30 - 2 * a))


@pytest.mark.parametrize("hole", [False, True])
def test_mold_tooling_split(r, hole):
    # Part: 40 x 30 rectangle extruded 10 mm with 5 deg draft (a frustum), optionally a 4 mm radius
    # hole through it. Parting line round the bottom, pull +Z; perpendicular parting surface 20 mm;
    # block 60 x 50 on the parting plane, cavity 20 mm up, core 15 mm down. Cavity = block above
    # minus the part's envelope; core = block below, plus the hole's pin (the shut-off closes it at
    # the top, so the hole belongs to the core).
    pin = math.pi * 16 * 10 if hole else 0
    part = _drafted_box() - pin
    r(MOLD_PART + f"p, pl, sk = molded('m', {hole!r})\n"
      "surf = {k: [b.Name for b in v] for k, v in p.mold_surface_bodies().items()}\n"
      "ts = p.tooling_split(sk, 20*mm, 15*mm)\n")
    assert r("pl.GetTypeName2()") == "MoldPartingLine"
    assert r("ts.GetTypeName2()") is not None
    assert all(len(v) == 1 for v in r("surf").values())
    got = r("vols(p)")
    assert got == [[-15, 10 if hole else 0, pytest.approx(45000 + pin, rel=1e-9)],
                   [0, 10, pytest.approx(part, rel=1e-9)],
                   [0, 20, pytest.approx(60 * 50 * 20 - _drafted_box(), rel=1e-9)]]
    assert r("p.doc.ForceRebuild3(False)") is True


def test_mold_interlock_and_errors(r):
    # Interlock: parting surface 5 mm (inside the 60 x 50 block), block sketch 3 mm below it; the
    # ruled interlock faces run from the parting surface down to the sketch plane. Core, cavity and
    # part fill the block (60 x 50 x 35) but for a void SOLIDWORKS leaves at the parting surface's
    # notched corners: 0.79 mm3 at 5 deg, 4.0 mm3 at 10 deg (without interlock they fill it
    # exactly). A larger draft also moves material between core and cavity.
    r(MOLD_PART +
      "res = {}\n"
      "for deg in (5, 10):\n"
      "    p, pl, sk = molded('i', False, dist=5, sketch_z=-3)\n"
      "    p.tooling_split(sk, 20*mm, 15*mm, interlock=math.radians(deg))\n"
      "    res[deg] = vols(p)\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__ + ': ' + str(e)\n"
      "q = Model.new_part(units='mm')\nopened.append(q)\n"
      "with q.sketch(q.planes.front) as s:\n    s.rect((0, 0), 40*mm, 30*mm)\n"
      "q.extrude(s, 10*mm, draft=math.radians(5))\n"
      "with q.sketch(q.planes.front) as s4:\n    s4.rect((0, 0), 60*mm, 50*mm)\n"
      "e_split = err(lambda: q.tooling_split(s4, 20*mm, 15*mm))\n"
      "b = q.faces.normal((0, 0, -1)).largest()\n"
      "e_open = err(lambda: q.parting_line([e for e in b.GetEdges()][:3], q.planes.front))\n"
      "n_after = len([f for f in q.features() if f.GetTypeName2() == 'MoldPartingLine'])\n"
      "e_mode = err(lambda: q.parting_surface(5*mm, angle=.1))\n")
    a, b = r("res[5]"), r("res[10]")
    gaps = [60 * 50 * 35 - sum(v[2] for v in got) for got in (a, b)]
    assert gaps == pytest.approx([0.786, 4.000], abs=5e-3)
    for got in (a, b):
        assert sorted([v[0], v[1]] for v in got) == [[-18, 0], [-3, 17], [0, 10]]
    assert abs(a[0][2] - b[0][2]) > 10      # the draft changes the split
    assert r("e_split").startswith("FeatureError") and "surface bodies" in r("e_split")
    assert r("e_open").startswith("ValueError") and "closed loop" in r("e_open") and r("n_after") == 0
    assert r("e_mode").startswith("ValueError")


def test_trimmed_sheet_with_hole(r):
    # 20 x 30 mm rectangle with a 4 mm radius hole: one face, 600 - 16 pi mm2. A hole running the
    # other way round, or a second outer loop, is refused by SOLIDWORKS.
    r("from swpy import geometry as geo\nfrom swpy.build import FeatureError\n"
      "def seg(p,q):\n    return geo.line(sw,p,tuple(y-x for x,y in zip(p,q))).CreateTrimmedCurve2(*p,*q)\n"
      "def loop(pts):\n    return [seg(p,q) for p,q in zip(pts,pts[1:]+pts[:1])]\n"
      "def circ(r,axis):\n    return [geo.arc(sw,(0,0,0),r,(r,0,0),(-r,0,0),axis=axis),geo.arc(sw,(0,0,0),r,(-r,0,0),(r,0,0),axis=axis)]\n"
      "sf=geo.plane(sw,(0,0,0))\nouter=loop([(-.01,-.015,0),(.01,-.015,0),(.01,.015,0),(-.01,.015,0)])\n"
      "sh=geo.trimmed_sheet(sf,[outer,circ(.004,(0,0,1))])\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_cw=err(lambda: geo.trimmed_sheet(sf,[outer,circ(.004,(0,0,-1))]))\n"
      "e_two=err(lambda: geo.trimmed_sheet(sf,[outer,loop([(.02,-.005,0),(.03,-.005,0),(.03,.005,0),(.02,.005,0)])]))\n"
      "e_empty=err(lambda: geo.trimmed_sheet(sf,[outer,[]]))\n")
    assert r("[sh.GetType(),len(sh.GetFaces())]") == [1, 1]
    assert r("sh.GetFaces()[0].GetArea()/mm**2") == pytest.approx(600 - 16 * math.pi, rel=1e-9)
    assert r("len(sh.GetFaces()[0].GetLoops())") == 2
    assert r("[e_cw,e_two,e_empty]") == ["FeatureError", "FeatureError", "ValueError"]


def test_modeler_loft_and_sweep_bodies(r):
    # Temporary bodies, nothing added to the part: a loft between a 20 mm square and a 10 mm square
    # 30 mm above it (frustum 30/3 (400 + 100 + 200) = 7000 mm3; as a sheet its four trapezoids,
    # 4 x 15 x sqrt(30^2 + 5^2)); a 3 mm radius circle swept 40 mm along a line (pi 9 40).
    r(NEW_PART.format(name="mbody") + "opened.append(mbody)\n"
      "from swpy import geometry as geo\n"
      "with mbody.sketch(mbody.planes.front) as s1:\n    s1.rect((0,0),20*mm,20*mm)\n"
      "pl=mbody.offset_plane(mbody.planes.front,30*mm)\n"
      "with mbody.sketch(pl) as s2:\n    s2.rect((0,0),10*mm,10*mm)\n"
      "with mbody.sketch(mbody.planes.top) as s3:\n    s3.circle((50*mm,0),3*mm)\n"
      "with mbody.sketch(mbody.planes.front) as s4:\n    s4.line((50*mm,0),(50*mm,40*mm))\n"
      "n0=len(mbody.features())\n"
      "solid=geo.loft_body(mbody,[s1,s2])\nsheet=geo.loft_body(mbody,[s1,s2],solid=False)\n"
      "swept=geo.sweep_body(mbody,s3,s4)\n"
      "def err(f):\n    try:\n        f()\n    except Exception as e:\n        return type(e).__name__\n"
      "e_one=err(lambda: geo.loft_body(mbody,[s1]))\n")
    assert r("[solid.IsTemporaryBody(),solid.GetType(),sheet.GetType(),swept.IsTemporaryBody(),swept.GetType()]") == [True, 0, 1, True, 0]
    assert r("solid.GetMassProperties(0)[3]/mm**3") == pytest.approx(7000, rel=1e-9)
    assert r("sum(f.GetArea() for f in sheet.GetFaces())/mm**2") == pytest.approx(4 * 15 * math.hypot(30, 5), rel=1e-9)
    assert r("swept.GetMassProperties(0)[3]/mm**3") == pytest.approx(math.pi * 9 * 40, rel=1e-9)
    assert r("[len(mbody.features())-n0,len(mbody.bodies())]") == [0, 0]
    assert r("e_one") == "ValueError"


# -- Batch 62: import, batch insertion, fixing and colour (milling fixture deliver.py)

def test_import_step_as_plain_bodies(r):
    """A corner-origin block exported to STEP comes back through import_file as one imported body
    (feature 'BaseBody', not a 3D Interconnect link) with the same volume and no path; the
    3D Interconnect preference is the same afterwards. set_color stores 8-bit channels."""
    r(OFFSET_BLOCK + "stp = offb.export(os.path.join(out, 'offb_imp.step'))\n"
      "P = swconst.swUserPreferenceToggle_e.swMultiCAD_Enable3DInterconnect\n"
      "ic_before = sw.GetUserPreferenceToggle(P)\n"
      "imp = Model.import_file(stp)\nopened.append(imp)\n"
      "ic_after = sw.GetUserPreferenceToggle(P)\n"
      "f = imp.doc.FirstFeature(); kinds = []\n"
      "while f is not None:\n    kinds.append(f.GetTypeName2()); f = f.GetNextFeature()\n"
      "got_color = imp.set_color((.9, .1, .1))\n")
    assert r("ic_before == ic_after")
    assert r("(len(imp.bodies()), imp.doc.GetPathName())") == [1, ""]
    assert r("imp.mass['volume']") == pytest.approx(r("offb.mass['volume']"), rel=1e-6)
    assert "BaseBody" in r("kinds") and "MBimport" not in r("kinds")
    assert r("got_color") == pytest.approx([229 / 255, 25 / 255, 25 / 255], abs=1e-9)
    assert r("imp.color()") == r("got_color")


def test_add_components_by_origin_with_rotation(r):
    """Three components in one call: placed by their origins (the block's corner origin, not its box
    centre), the second turned so its X axis lies along assembly Y - its box in the assembly is then
    x -20..0, y 10..30 mm around the insertion point - and none fixed. fix() takes names and objects,
    fixed=False floats them again; a component colour leaves the part's colour alone."""
    r(OFFSET_BLOCK + "bpath = offb.save(os.path.join(out, 'offb_many.SLDPRT'))\n"
      "ma = Model.new_assembly()\nopened.append(ma)\n"
      "cs = ma.add_components([(bpath, (0, 0, 0)),\n"
      "                        (bpath, (.1, .02, .03), [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]),\n"
      "                        (bpath, (0, .2, 0))])\n"
      "names = [c.Name2 for c in cs]\n"
      "box = list(cs[1].GetBox(False, False))\n"
      "fixed0 = [c.IsFixed() for c in cs]\n"
      "ma.fix([names[0], cs[2]])\nfixed1 = [c.IsFixed() for c in cs]\n"
      "ma.fix(cs[0], fixed=False)\nfixed2 = [c.IsFixed() for c in cs]\n"
      "part_color = offb.color()\n"
      "comp_color = ma.set_color((.1, .9, .1), component=names[1])\n")
    assert r("names") == ["offb_many-1", "offb_many-2", "offb_many-3"]
    assert r("[v for c in cs for v in list(c.Transform2.ArrayData)[9:12]]") == pytest.approx(
        [0, 0, 0, .1, .02, .03, 0, .2, 0], abs=1e-12)
    assert r("box") == pytest.approx([.08, .03, .03, .1, .05, .04], abs=1e-9)
    assert r("fixed0") == [False, False, False]
    assert r("fixed1") == [True, False, True]
    assert r("fixed2") == [False, False, True]
    assert r("comp_color") == pytest.approx([25 / 255, 229 / 255, 25 / 255], abs=1e-9)
    assert r("offb.color() == part_color")


def test_add_components_fixed_and_rejected(r):
    """fixed=True fixes every inserted component; an assembly that is not one raises TypeError."""
    r(OFFSET_BLOCK + "bpath = offb.save(os.path.join(out, 'offb_fixed.SLDPRT'))\n"
      "fa = Model.new_assembly()\nopened.append(fa)\n"
      "fcs = fa.add_components([(bpath, (0, 0, 0)), (bpath, (.05, 0, 0))], fixed=True)\n"
      "try:\n    offb.add_components([(bpath, (0, 0, 0))]); err = None\n"
      "except TypeError as e:\n    err = str(e)\n")
    assert r("[c.IsFixed() for c in fcs]") == [True, True]
    assert "not an assembly" in r("err")


TWO_PART_STEP = """
def ipart(name, w):
    p = Model.new_part(units="mm")
    with p.sketch(p.planes.front) as s:
        s.rect((0, 0), w, w)
    p.extrude(s, .01)
    path = p.save(os.path.join(out, name + ".SLDPRT")); p.close()
    return path
ia = Model.new_assembly(units="mm")
ia.add_components([(ipart("ipa", .02), (0, 0, 0)), (ipart("ipb", .03), (.1, 0, 0))])
ia.save(os.path.join(out, "ipab.SLDASM"))
two_step = ia.export(os.path.join(out, "ipab.step")); ia.close()
I = swconst.swUserPreferenceIntegerValue_e; T = swconst.swUserPreferenceToggle_e
def prefs():
    return [sw.GetUserPreferenceIntegerValue(k) for k in (I.swImportNeutralAssemblyStructureMapping,
            I.swImportNeutralUnits, I.swImportCheckAndRepair)] + [
            sw.GetUserPreferenceToggle(k) for k in (T.swImportAutoRunImportDiagnostics,
            T.swMultiCAD_Enable3DInterconnect)]
"""


def test_import_structure_and_save_imported(r):
    """A two-part STEP: structure='assembly' gives an assembly whose components exist only in memory
    (paths inside the SOLIDWORKS installation); save_imported writes them next to the assembly, which
    reopens with them. structure='part' gives one part with two bodies. Preferences are unchanged."""
    r(TWO_PART_STEP + "p0 = prefs()\n"
      "ias = Model.import_file(two_step, structure='assembly')\nopened.append(ias)\n"
      "tmp_paths = [c.GetPathName() for c in ias.components()]\n"
      "dest = os.path.join(out, 'imported'); os.makedirs(dest, exist_ok=True)\n"
      "written = ias.save_imported(os.path.join(dest, 'ipab_imp.SLDASM'), on_conflict='overwrite')\n"
      "ias.close(); opened.remove(ias)\n"
      "back = Model.open(os.path.join(dest, 'ipab_imp.SLDASM'))\nopened.append(back)\n"
      "back_paths = sorted(os.path.basename(c.GetPathName()) for c in back.components())\n"
      "back_dirs = {os.path.dirname(c.GetPathName()) for c in back.components()}\n"
      "imp = Model.import_file(two_step, structure='part')\nopened.append(imp)\n"
      "p1 = prefs()\n")
    assert r("any(not os.path.isfile(p) for p in tmp_paths)")
    assert r("[os.path.basename(p) for p in written]") == ["ipa.SLDPRT", "ipb.SLDPRT", "ipab_imp.SLDASM"] \
        or r("[os.path.basename(p) for p in written]") == ["ipb.SLDPRT", "ipa.SLDPRT", "ipab_imp.SLDASM"]
    assert r("back_paths") == ["ipa.SLDPRT", "ipb.SLDPRT"]
    assert r("back_dirs == {dest}")
    assert r("('IPartDoc' in imp.doc.interfaces, len(imp.bodies()))") == [True, 2]
    assert r("p0 == p1")


def test_import_units_heal_and_body_check(r):
    """units='file' keeps the STEP's millimetres, 'template' takes the default template's units, a
    unit name sets that system; the volume is the same each time. heal=False imports with check and
    repair off for the load only. check_bodies finds no fault on the imported block."""
    r(TWO_PART_STEP + "p0 = prefs()\n"
      "tpl_units = Model.new_part().units\n"
      "got = {}\n"
      "for u in ('file', 'template', 'cm'):\n"
      "    m = Model.import_file(two_step, structure='part', units=u)\n"
      "    got[u] = (m.units, round(m.mass['volume'] * 1e9, 6)); m.close(discard=True)\n"
      "hm = Model.import_file(two_step, structure='part', heal=False)\nopened.append(hm)\n"
      "faults = hm.check_bodies()\n"
      "p1 = prefs()\n")
    got = r("got")
    assert got["file"][0] == "mm" and got["cm"][0] == "cm" and got["template"][0] == r("tpl_units")
    assert got["file"][1] == got["template"][1] == got["cm"][1] == pytest.approx(13000.0)
    assert r("faults") == []
    assert r("p0 == p1")


def test_appearance_from_library(r):
    """'polished brass' resolves in the installed library; on a part it is the one applied appearance
    and survives saving and reopening; on a component it leaves the part file without one. An
    unknown name raises ValueError with similar names."""
    r(OFFSET_BLOCK + "lib = Model.appearance_library('brass')\n"
      "file = offb.set_appearance('polished brass')\n"
      "applied = offb.appearances()\n"
      "apath = offb.save(os.path.join(out, 'offb_app.SLDPRT')); offb.close(); opened.remove(offb)\n"
      "again = Model.open(apath)\nopened.append(again)\n"
      "reopened = again.appearances()\n"
      "bare = Model.new_part()\nopened.append(bare)\n"
      "with bare.sketch(bare.planes.front) as s:\n    s.rect((0, 0), .02, .02)\n"
      "bare.extrude(s, .01)\nbpath = bare.save(os.path.join(out, 'offb_bare.SLDPRT'))\n"
      "aa = Model.new_assembly()\nopened.append(aa)\n"
      "(comp,) = aa.add_components([(bpath, (0, 0, 0))])\n"
      "aa.set_appearance('metal/brass/polished brass', on=comp.Name2)\n"
      "asm_apps = aa.appearances(); part_apps = bare.appearances()\n"
      "try:\n    offb_err = None; aa.set_appearance('polished brasss', on=comp)\n"
      "except ValueError as e:\n    offb_err = str(e)\n")
    assert any(a["name"] == "metal/brass/polished brass" for a in r("lib"))
    assert r("file").lower().endswith("polished brass.p2m")
    assert [os.path.basename(a["file"]).lower() for a in r("applied")] == ["polished brass.p2m"]
    assert [os.path.basename(a["file"]).lower() for a in r("reopened")] == ["polished brass.p2m"]
    assert [os.path.basename(a["file"]).lower() for a in r("asm_apps")] == ["polished brass.p2m"]
    assert r("part_apps") == []
    assert "unknown appearance" in r("offb_err") and "polished brass" in r("offb_err")


# -- Batch 64: component lifecycle and display states

LIFE_PARTS = (OFFSET_BLOCK + "offb.add_configuration('Alt')\noffb.activate_configuration('Default')\n"
              "lb = offb.save(os.path.join(out, 'life_a.SLDPRT'))\n"
              "lp = Model.new_part()\nopened.append(lp)\n"
              "with lp.sketch(lp.planes.front) as s:\n    s.rect((0, 0), .01, .01)\n"
              "lp.extrude(s, .03)\nlc = lp.save(os.path.join(out, 'life_b.SLDPRT'))\n"
              "la = Model.new_assembly()\nopened.append(la)\n")


def test_add_components_config_and_centre(r):
    """Dict items take a configuration; anchor='center' puts the bounding-box centre at `at` (the
    corner-origin block's origin then sits at at - (20, 10, 5) mm)."""
    r(LIFE_PARTS + "cc = la.add_components([{'path': lb, 'at': (.1, 0, 0), 'config': 'Alt'},\n"
      "                          (lb, (0, .1, 0))], anchor='center')\n"
      "cfgs = [c.ReferencedConfiguration for c in cc]\n"
      "centres = [[(b[i] + b[i + 3]) / 2 for i in range(3)] for b in (list(c.GetBox(False, False)) for c in cc)]\n")
    assert r("cfgs") == ["Alt", "Default"]
    assert r("[v for c in centres for v in c]") == pytest.approx([.1, 0, 0, 0, .1, 0], abs=1e-9)
    assert r("[v for c in cc for v in list(c.Transform2.ArrayData)[9:12]]") == pytest.approx(
        [.08, -.01, -.005, -.02, .09, -.005], abs=1e-9)


def test_remove_replace_hide_components(r):
    """remove_components deletes a component and its mate; replace_component swaps one instance in
    place (mate kept) or every instance of the file; hide/show in the active state."""
    r(LIFE_PARTS + "a1, a2, a3 = la.add_components([(lb, (0, 0, 0)), (lb, (.1, 0, 0)), (lb, (.2, 0, 0))])\n"
      "la.mate(la.component_planes(a1).front, la.component_planes(a2).front, 'coincident')\n"
      "la.mate(la.component_planes(a2).top, la.component_planes(a3).top, 'coincident')\n"
      "m0 = len(la.mates())\n"
      "gone = la.remove_components('life_a-1')\nm1 = len(la.mates())\n"
      "new = la.replace_component(a2, lc)\nm2 = len(la.mates())\n"
      "after_one = sorted((c.Name2.rsplit('-', 1)[0], os.path.basename(c.GetPathName())) for c in la.components())\n"
      "where = list(new[0].Transform2.ArrayData)[9:12]\n"
      "la.hide(new)\nhid = new[0].IsHidden(False)\nla.show(new[0].Name2)\nshown = not new[0].IsHidden(False)\n"
      "allnew = la.replace_component(new[0], lb, all_instances=True)\n"
      "after_all = sorted(os.path.basename(c.GetPathName()) for c in la.components())\n")
    assert r("(m0, gone, m1)") == [2, ["life_a-1"], 1]
    assert r("m2") == 1
    assert r("after_one") == [["life_a", "life_a.SLDPRT"], ["life_b", "life_b.SLDPRT"]]
    assert r("where") == pytest.approx([.1, 0, 0], abs=1e-9)
    assert r("(hid, shown)") == [True, True]
    assert r("after_all") == ["life_a.SLDPRT", "life_a.SLDPRT"]


def test_display_states_and_hiding_in_one(r):
    """A new display state is a copy of the active one and becomes active; hiding a component in a
    named state leaves the active one alone; rename and delete; the last state cannot go."""
    r(LIFE_PARTS + "d1, d2 = la.add_components([(lb, (0, 0, 0)), (lc, (.1, 0, 0))])\n"
      "first = la.display_state\n"
      "la.add_display_state('Alt')\nnow = la.display_state\n"
      "la.display_state = first\n"
      "la.hide(d2, display_state='Alt')\nhid_here = d2.IsHidden(False)\n"
      "la.display_state = 'Alt'\nhid_alt = d2.IsHidden(False)\n"
      "la.rename_display_state('Alt', 'Explode view')\nstates = la.display_states()\n"
      "la.display_state = first\nla.delete_display_state('Explode view')\nleft = la.display_states()\n"
      "try:\n    la.delete_display_state(first); last_err = None\n"
      "except Exception as e:\n    last_err = str(e)\n")
    assert r("now") == "Alt"
    assert r("(hid_here, hid_alt)") == [False, True]
    assert r("states") == ["Explode view", r("first")]
    assert r("left") == [r("first")]
    assert "only display state" in r("last_err")


# -- Batch 65: colours and appearances together

PIXELS = ("import clr\nclr.AddReference('System.Drawing')\nfrom System.Drawing import Bitmap\n"
          "def mean_rgb(m, name):\n"
          "    p = m.export(os.path.join(out, name), options={'references': False, 'fit': True})\n"
          "    b = Bitmap(p); px = []\n"
          "    for x in range(b.Width // 3, 2 * b.Width // 3, 6):\n"
          "        for y in range(b.Height // 3, 2 * b.Height // 3, 6):\n"
          "            c = b.GetPixel(x, y); px.append((c.R, c.G, c.B))\n"
          "    b.Dispose()\n"
          "    return [sum(v[i] for v in px) / len(px) for i in range(3)]\n")


def test_color_and_appearance_latest_wins(r):
    """The latest call shows: blue then polished brass shows brass (the image's centre turns from
    blue to yellow, color() reads brass), blue again shows blue - by recolouring the part's brass
    appearance, which stays listed. Transparency is stored. remove_appearance on a face takes only
    the face's appearance off; on the part, the rest."""
    r(OFFSET_BLOCK + PIXELS +
      "offb.set_color((0, 0, 1), transparency=.25)\nblue = mean_rgb(offb, 'c_blue.png')\ntr = offb.transparency()\n"
      "offb.set_appearance('polished brass')\nbrass = mean_rgb(offb, 'c_brass.png')\nbrass_color = offb.color()\n"
      "offb.set_color((0, 0, 1))\nblue2 = mean_rgb(offb, 'c_blue2.png')\n"
      "face = offb.faces[0]\noffb.set_appearance('polished brass', on=face)\n"
      "before = sorted((os.path.basename(a['file']), a['entities']) for a in offb.appearances())\n"
      "offb.remove_appearance(on=face)\n"
      "after_face = sorted((os.path.basename(a['file']), a['entities']) for a in offb.appearances())\n"
      "offb.remove_appearance()\nafter_part = offb.appearances()\n")
    blue, brass, blue2 = r("blue"), r("brass"), r("blue2")
    assert blue[2] > blue[0] + 60 and blue2[2] > blue2[0] + 60
    assert brass[0] > brass[2] + 40
    assert r("tr") == pytest.approx(.25, abs=1 / 255)
    assert r("brass_color")[0] > r("brass_color")[2]
    # the part's brass appearance was recoloured blue by the second set_color, the face has its own
    assert r("before") == [["polished brass.p2m", 1], ["polished brass.p2m", 1]]
    assert r("after_face") == [["polished brass.p2m", 1]]
    assert r("after_part") == []


def test_component_colour_and_appearance_per_display_state(r):
    """In an assembly a component colour or appearance set for a named display state shows only
    there; removing it there leaves the component without one."""
    r(LIFE_PARTS + "e1, e2 = la.add_components([(lb, (0, 0, 0)), (lc, (.1, 0, 0))])\n"
      "first = la.display_state\nla.add_display_state('Alt', activate=False)\n"
      "la.set_color((1, 0, 0), component=e1, display_state='Alt')\n"
      "la.set_appearance('polished brass', on=e2.Name2, display_state='Alt')\n"
      "here = (la.color(e1), len(la.appearances()))\n"
      "la.display_state = 'Alt'\nthere = (la.color(e1), sorted(os.path.basename(a['file']) for a in la.appearances()))\n"
      "la.display_state = first\n"
      "la.remove_appearance(on=e1, display_state='Alt')\n"
      "la.display_state = 'Alt'\nafter = la.color(e1)\nla.display_state = first\n")
    assert r("here") == [None, 0]
    assert r("there")[0] == pytest.approx([1, 0, 0], abs=1e-9)
    assert sorted(r("there")[1]) == ["color.p2m", "polished brass.p2m"]
    assert r("after") is None


# -- Batch 66: delivering files

def test_pack_and_go_and_rename_component_file(r):
    """pack_and_go copies the assembly and its parts with a prefix, the copy referring to the copied
    parts and the open assembly keeping its file; rename_component_file renames a part file and
    the saved assembly refers to the new name (checked by reopening). SOLIDWORKS leaves files under
    the Windows temp folder (pytest's tmp_path) out of Pack and Go: that raises, so the files are
    copied to a folder under the home folder, removed afterwards."""
    r(LIFE_PARTS + "la.add_components([(lb, (0, 0, 0)), (lc, (.1, 0, 0))])\n"
      "lap = la.save(os.path.join(out, 'life_ab.SLDASM'))\n"
      "try:\n    la.pack_and_go(os.path.join(out, 'packed')); temp_err = None\n"
      "except Exception as e:\n    temp_err = str(e)\n"
      "import shutil, tempfile\n"
      "for m in reversed(list(opened)):\n    m.close(discard=True); opened.remove(m)\n"
      "home =tempfile.mkdtemp(prefix='swpy_pack_', dir=os.path.expanduser('~'))\n"
      "for n in ('life_a.SLDPRT', 'life_b.SLDPRT', 'life_ab.SLDASM'):\n"
      "    shutil.copy(os.path.join(out, n), home)\n"
      "la = Model.open(os.path.join(home, 'life_ab.SLDASM'))\nopened.append(la)\n"
      "packed = la.pack_and_go(os.path.join(home, 'packed'), prefix='P_')\n"
      "names = sorted(os.path.basename(n) for n in packed)\nstill = os.path.basename(la.doc.GetPathName())\n"
      "try:\n    la.pack_and_go(os.path.join(home, 'packed'), prefix='P_'); again = None\n"
      "except FileExistsError as e:\n    again = 'exists'\n"
      "la.close()\nopened.remove(la)\n"
      "pk = Model.open(packed[0])\nopened.append(pk)\n"
      "pk_refs = sorted(os.path.relpath(c.GetPathName(), home) for c in pk.components())\n"
      "pk.close()\nopened.remove(pk)\n"
      "la = Model.open(os.path.join(home, 'life_ab.SLDASM'))\nopened.append(la)\n"
      "comp = la.rename_component_file('life_b-1', 'life_b_renamed')\n"
      "renamed = os.path.basename(comp.GetPathName())\n"
      "on_disk = os.path.isfile(os.path.join(home, 'life_b_renamed.SLDPRT'))\n"
      "la.close()\nopened.remove(la)\n"
      "la = Model.open(os.path.join(home, 'life_ab.SLDASM'))\nopened.append(la)\n"
      "refs = sorted(os.path.basename(c.GetPathName()) for c in la.components())\n"
      "for m in reversed(list(opened)):\n    m.close(discard=True); opened.remove(m)\n"
      "shutil.rmtree(home, ignore_errors=True)\n")
    assert "temp folder" in r("temp_err")
    assert r("names") == ["P_life_a.SLDPRT", "P_life_ab.SLDASM", "P_life_b.SLDPRT"]
    assert r("still") == "life_ab.SLDASM"
    assert r("again") == "exists"
    assert r("pk_refs") == [os.path.join("packed", "P_life_a.SLDPRT"), os.path.join("packed", "P_life_b.SLDPRT")]
    assert r("(renamed, on_disk)") == ["life_b_renamed.SLDPRT", True]
    assert r("refs") == ["life_a.SLDPRT", "life_b_renamed.SLDPRT"]


def test_save_imported_name_conflicts(r):
    """Saving an imported assembly whose part files already exist raises by default (nothing
    written), and with on_conflict='rename' writes name_2 files."""
    r(TWO_PART_STEP + "ia = Model.import_file(two_step, structure='assembly')\nopened.append(ia)\n"
      "dest = os.path.join(out, 'conflict')\nos.makedirs(dest, exist_ok=True)\n"
      "first = ia.save_imported(os.path.join(dest, 'one.SLDASM'))\n"
      "ia.close()\nopened.remove(ia)\n"
      "ib = Model.import_file(two_step, structure='assembly')\nopened.append(ib)\n"
      "before = sorted(os.listdir(dest))\n"
      "try:\n    ib.save_imported(os.path.join(dest, 'two.SLDASM')); err = None\n"
      "except FileExistsError as e:\n    err = 'exists'\n"
      "unchanged = sorted(os.listdir(dest)) == before\n"
      "second = ib.save_imported(os.path.join(dest, 'two.SLDASM'), on_conflict='rename')\n"
      "second_names = sorted(os.path.basename(p) for p in second)\n"
      "refs = sorted(os.path.basename(c.GetPathName()) for c in ib.components())\n")
    assert r("(err, unchanged)") == ["exists", True]
    names = r("second_names")
    assert "two.SLDASM" in names and all(n == "two.SLDASM" or "_2." in n for n in names)
    assert sorted(r("refs")) == sorted(n for n in names if n != "two.SLDASM")


# -- Batch 67: Simulation (linear static)

BEAM = ("beam = Model.new_part(units='mm')\nopened.append(beam)\n"
        "with beam.sketch(beam.planes.front) as s:\n    s.corner_rect((0, 0), (.1, .01))\n"
        "beam.extrude(s, .01)\nbeam.save(os.path.join(out, 'sim_beam.SLDPRT'))\n"
        "def at(n):\n    return next(f for f in beam.faces if all(abs(a - b) < 1e-6 for a, b in zip(f.Normal, n)))\n"
        "root, tip, top = at((-1, 0, 0)), at((1, 0, 0)), at((0, 1, 0))\n")


def test_static_study_cantilever(r):
    """A 100 x 10 x 10 mm Alloy Steel cantilever (E 210 GPa, I = 833.3 mm4) with 100 N down at
    the tip deflects FL3/3EI = 0.1905 mm; the reactions balance the load. A (30, 0, 40) N load
    bends it 40 N worth along +Z (0.0762 mm), the reaction is (-30, 0, -40). The safety factor is
    the yield strength over the largest von Mises stress."""
    r(BEAM + "st = beam.static_study('down')\n"
      "st.material('Alloy Steel').fix(root).force(tip, (0, -100, 0))\n"
      "nodes = st.mesh(.002)\ndown = st.run()\nuy = st.displacement('uy')\n"
      "mat = st.materials()[0]\n"
      "st2 = beam.static_study('xz').material('Alloy Steel').fix(root).force(tip, (30, 0, 40))\n"
      "xz = st2.run()\nuz = st2.displacement('uz')\nstudies = beam.studies()\n"
      "beam.delete_study('xz')\nafter = beam.studies()\n")
    assert r("mat")[:2] == ["Alloy Steel", pytest.approx(2.1e11, rel=1e-6)]
    assert r("uy")[0] == pytest.approx(-100 * .1 ** 3 / (3 * 2.1e11 * .01 ** 4 / 12), rel=.02)
    assert r("down['reaction']") == pytest.approx([0, 100, 0], abs=.5)
    assert r("down['safety_factor']") == pytest.approx(r("mat")[2] / r("down['stress']"), rel=1e-9)
    assert 60e6 < r("down['stress']") < 80e6
    assert r("uz")[1] == pytest.approx(40 * .1 ** 3 / (3 * 2.1e11 * .01 ** 4 / 12), rel=.02)
    assert r("xz['reaction']") == pytest.approx([-30, 0, -40], abs=.5)
    assert r("(studies, after)") == [["down", "xz"], ["down"]]


def test_static_study_pressure_gravity_normal_and_refusals(r):
    """1 MPa on the 100 x 10 mm top face is 1000 N down; gravity's reaction is the weight
    (mass x 9.81); a normal force of 100 N on the tip pushes along -X. A study without fixture,
    load or material is refused before the solver runs (it would otherwise ask in a dialog)."""
    r(BEAM + "beam.set_material('Alloy Steel')\nmass = beam.mass['mass']\n"
      "p = beam.static_study('p').fix(root).pressure(top, 1e6).run()['reaction']\n"
      "g = beam.static_study('g').fix(root).gravity().run()['reaction']\n"
      "n = beam.static_study('n').fix(root).force(tip, normal=100).run()['reaction']\n"
      "errs = []\n"
      "for build in (lambda s: s.force(tip, (0, -1, 0)), lambda s: s.fix(root)):\n"
      "    try:\n        build(beam.static_study('bad%d' % len(errs))).run(); errs.append(None)\n"
      "    except Exception as e:\n        errs.append(str(e))\n")
    assert r("p") == pytest.approx([0, 1000, 0], abs=2)
    assert r("g") == pytest.approx([0, r("mass") * 9.81, 0], rel=.01, abs=1e-3)
    assert r("n") == pytest.approx([100, 0, 0], abs=.5)
    errs = r("errs")
    assert "no fixture" in errs[0] and "no load" in errs[1]


# -- Batch 68: exploded views

def test_explode_steps_views_and_drawing(r):
    """explode_step moves components along an assembly axis (checked inside by box centres) or
    turns them: the 10 x 10 x 30 mm block turned 90 deg about x lies along y. Steps are listed and
    deleted; collapsing puts components back; a drawing view of the assembly shows exploded."""
    r(LIFE_PARTS + "e1, e2 = la.add_components([(lb, (0, 0, 0)), (lc, (.1, 0, 0))])\n"
      "home = [list(c.GetBox(False, False)) for c in (e1, e2)]\n"
      "s1 = la.explode_step(e2, .05, 'y')\n"
      "s2 = la.explode_step(e1.Name2, .03, '-x')\n"
      "s3 = la.explode_step(e2, angle=90, axis='x')\n"
      "b = list(e2.GetBox(False, False))\nturned = [round((b[i + 3] - b[i]) * 1000, 3) for i in range(3)]\n"
      "views = la.exploded_views()\nsteps = la.explode_steps()\n"
      "la.delete_explode_step(s3['name'])\nleft = [s['name'] for s in la.explode_steps()]\n"
      "la.show_exploded(False)\nback = [list(c.GetBox(False, False)) for c in (e1, e2)]\n"
      "la.save(os.path.join(out, 'exploded.SLDASM'))\n"
      "dr = la.create_drawing(views=None)\nopened.append(dr)\n"
      "v = dr.add_view(la.doc.GetPathName(), '*Isometric', (.15, .1))\n"
      "dr.show_exploded(view=v)\nview_exploded = v.IsExploded()\n"
      "dr.show_exploded(False, view=v)\nview_back = v.IsExploded()\n")
    assert r("[s1['distance'], s1['direction'], s1['reverse']]") == [pytest.approx(.05), 1, False]
    assert r("[s2['distance'], s2['direction'], s2['reverse']]") == [pytest.approx(.03), 0, True]
    assert r("[s3['angle'], s3['axis']]") == [pytest.approx(90), 'x']
    assert r("turned") == [10, 30, 10]
    assert len(r("views")) == 1 and len(r("steps")) == 3
    assert r("left") == [r("s1['name']"), r("s2['name']")]
    assert r("[v for b in back for v in b]") == pytest.approx([v for b in r("home") for v in b], abs=1e-9)
    assert r("(view_exploded, view_back)") == [True, False]


# -- Batch 69: decals

def test_decal_on_face_shows_hides_and_goes(r):
    """A red decal on a plate's top face: seen from the top the face is red; hidden or removed it
    is not; width, image and position read back. This session draws decals as their mean colour
    (a red/blue image shows purple everywhere, decal display on or off), so their size and
    position are checked by readback only."""
    r("import clr\nclr.AddReference('System.Drawing')\nfrom System.Drawing import Bitmap, Color\n"
      "img = os.path.join(out, 'red.png')\nbm = Bitmap(32, 32)\n"
      "for x in range(32):\n    for y in range(32):\n        bm.SetPixel(x, y, Color.FromArgb(255, 220, 20, 20))\n"
      "bm.Save(img)\nbm.Dispose()\n"
      "plate = Model.new_part(units='mm')\nopened.append(plate)\n"
      "with plate.sketch(plate.planes.top) as s:\n    s.rect((0, 0), .05, .05)\n"
      "plate.extrude(s, .005)\nplate.save(os.path.join(out, 'decal_plate.SLDPRT'))\n"
      "top = next(f for f in plate.faces if abs(f.Normal[1] - 1) < 1e-6)\n"
      "plate.doc.ShowNamedView2('*Top', 5)\n"
      "def centre(name):\n"
      "    pic = plate.export(os.path.join(out, name), options={'references': False, 'fit': True})\n"
      "    b = Bitmap(pic); c = b.GetPixel(b.Width // 2, b.Height // 2); b.Dispose()\n"
      "    return (c.R, c.G, c.B)\n"
      "d = plate.set_decal(img, top, width=.02, position=(.005, -.004), angle=30)\n"
      "shown = centre('decal_on.png')\nlisted = plate.decals()\n"
      "plate.hide_decal(d)\nhidden = plate.decals()[0]['hidden']\nhidden_px = centre('decal_hidden.png')\n"
      "plate.remove_decal(d)\nleft = plate.decals()\ngone_px = centre('decal_gone.png')\n")
    assert r("[d['width'], d['angle']]") == [pytest.approx(.02), pytest.approx(30)]
    assert r("d['position']") == pytest.approx([.005, -.004])
    assert r("os.path.basename(d['image'])") == "red.png"
    red = lambda c: c[0] > 150 and c[1] < 90 and c[2] < 90
    assert red(r("shown")) and not red(r("hidden_px")) and not red(r("gone_px"))
    assert len(r("listed")) == 1 and r("hidden") is True and r("left") == []



# -- Batch 70: cameras, scenes, lights

def test_cameras_scenes_and_lights(r):
    """Cameras looked through give the asked position and direction; a plain and a gradient scene
    background show in an exported image; a shipped scene loads by name; reset goes back."""
    r("import clr\nclr.AddReference('System.Drawing')\nfrom System.Drawing import Bitmap\n"
      "blk = Model.new_part(units='mm')\nopened.append(blk)\n"
      "with blk.sketch(blk.planes.top) as s:\n    s.rect((0, 0), .05, .03)\n"
      "blk.extrude(s, .01)\nblk.save(os.path.join(out, 'camera_block.SLDPRT'))\n"
      "front = blk.add_camera((0, .005, .3), (0, .005, 0), name='Front cam')\n"
      "high = blk.add_camera((.2, .2, .2))\n"
      "seen_front = blk.view_camera('Front cam')\nseen_high = blk.view_camera(high)\n"
      "def corner(name):\n"
      "    pic = blk.export(os.path.join(out, name), options={'references': False})\n"
      "    b = Bitmap(pic); c = b.GetPixel(3, 3); d = b.GetPixel(3, b.Height - 4); b.Dispose()\n"
      "    return [c.R, c.G, c.B], [d.R, d.G, d.B]\n"
      "default_file = blk.scene()['file']\n"
      "plain = blk.set_scene(background=(1, 0, 0))\nplain_px = corner('scene_plain.png')\n"
      "grad = blk.set_scene(gradient=((0, 0, 1), (0, 1, 0)))\ngrad_px = corner('scene_grad.png')\n"
      "white = blk.set_scene('Plain White')\n"
      "back = blk.reset_scene()\nlit = blk.lights()\n")
    assert r("front") == "Front cam" and r("blk.cameras()") == ["Front cam", r("high")]
    assert r("seen_front['position']") == pytest.approx([0, .005, .3], abs=1e-6)
    assert r("seen_front['direction']") == pytest.approx([0, 0, -1], abs=1e-3)
    k = -1 / 3 ** .5
    assert r("seen_high['direction']") == pytest.approx([k, k, k], abs=1e-3)
    assert r("plain['background']") == "plain" and r("plain['top']") == pytest.approx([1, 0, 0])
    assert r("plain_px[0]") == [255, 0, 0]
    top, bottom = r("grad_px")
    assert top[2] > 200 and top[0] < 40 and bottom[1] > 200 and bottom[0] < 40
    assert r("os.path.basename(white['file'])") == "Plain White.p2s"
    assert r("back['file']") == r("default_file")
    assert any("Ambient" in l["name"] for l in r("lit"))


# -- Batch 71: flexible subassemblies, envelopes

def test_flexible_subassembly_and_envelopes(r):
    """A subassembly is solved rigid, flexible (SOLIDWORKS keeps a flexible configuration of it)
    and rigid again; an envelope inserted at a point sits there, is out of the BOM and listed, and
    is turned back into a normal component."""
    r("def blk(name, w):\n"
      "    m = Model.new_part(units='mm')\n"
      "    with m.sketch(m.planes.top) as s:\n        s.rect((0, 0), w, w)\n"
      "    m.extrude(s, w)\n    p = m.save(os.path.join(out, name + '.SLDPRT'))\n    m.close()\n    return p\n"
      "fa, fb = blk('flex_a', .02), blk('flex_b', .01)\n"
      "sub = Model.new_assembly()\nopened.append(sub)\n"
      "sub.add_component(fa)\nsub.add_component(fb, at=(.05, 0, 0))\n"
      "subp = sub.save(os.path.join(out, 'flex_sub.SLDASM'))\nsub.close()\nopened.remove(sub)\n"
      "top = Model.new_assembly()\nopened.append(top)\n"
      "cs = top.add_component(subp)\n"
      "topp = top.save(os.path.join(out, 'flex_top.SLDASM'))\n"
      "def kid(n):\n    return next(k for k in cs.GetChildren() if k.Name2.startswith(n))\n"
      "rigid = cs.Solving\n"
      "top.set_flexible(cs)\nflexible = cs.Solving\n"
      "configs = list(sw.GetConfigurationNames(subp))\n"
      "top.set_flexible(cs, False)\nrigid_again = cs.Solving\n"
      "env = top.add_envelope(fa, at=(.1, 0, 0))\n"
      "env_box = env.GetBox(False, False)\n"
      "env2 = top.add_envelope(fb, at=(0, .05, 0), anchor='origin')\n"
      "env_state = [env.IsEnvelope(), env.ExcludeFromBOM]\nlisted = top.envelopes()\n"
      "top.set_envelope(env, False)\nunmade = [env.IsEnvelope(), top.envelopes()]\n")
    assert r("rigid") == 0 and r("flexible") == 1 and r("rigid_again") == 0
    assert any("flexible" in c for c in r("configs"))
    box = r("list(env_box)")
    assert [(box[i] + box[i + 3]) / 2 for i in range(3)] == pytest.approx([.1, 0, 0], abs=1e-7)
    assert r("list(env2.Transform2.ArrayData)[9:12]") == pytest.approx([0, .05, 0], abs=1e-7)
    assert r("env_state") == [True, True] and r("listed") == [r("env.Name2"), r("env2.Name2")]
    assert r("unmade") == [False, [r("env2.Name2")]]


# -- Batch 72: mate references, SmartMates

def test_mate_references_and_smart_mate(r):
    """A plate's hole and a pin's side both carry a mate reference 'pin' (default kind), with the
    plate's top face and the pin's end as secondary coincident references. Read back; inserted
    apart, smart_mate makes a concentric and a coincident mate and the pin's axis then sits on the
    hole's axis with its end on the plate's top."""
    r("plate = Model.new_part(units='mm')\nopened.append(plate)\n"
      "with plate.sketch(plate.planes.top) as s:\n    s.rect((0, 0), .05, .05)\n"
      "plate.extrude(s, .01)\n"
      "with plate.sketch(plate.planes.top) as s:\n    s.circle((.01, .005), .005)\n"
      "plate.cut(s, .01, reverse=True)\n"
      "hole = next(f for f in plate.faces if f.GetSurface().IsCylinder())\n"
      "ptop = next(f for f in plate.faces if abs(f.Normal[1] - 1) < 1e-9)\n"
      "pref = plate.add_mate_reference('pin', hole, secondary=ptop, secondary_kind='coincident')\n"
      "plate_refs = [(m['name'], [(x['kind'], x['align']) for x in m['references']]) for m in plate.mate_references()]\n"
      "pp = plate.save(os.path.join(out, 'smart_plate.SLDPRT'))\n"
      "pin = Model.new_part(units='mm')\nopened.append(pin)\n"
      "with pin.sketch(pin.planes.top) as s:\n    s.circle((0, 0), .005)\n"
      "pin.extrude(s, .03)\n"
      "side = next(f for f in pin.faces if f.GetSurface().IsCylinder())\n"
      "end = next(f for f in pin.faces if abs(f.Normal[1] + 1) < 1e-9)\n"
      "pin.add_mate_reference('pin', side, secondary=end, secondary_kind='coincident', secondary_align='anti_aligned')\n"
      "pinp = pin.save(os.path.join(out, 'smart_pin.SLDPRT'))\n"
      "asm = Model.new_assembly()\nopened.append(asm)\n"
      "asm.add_component(pp)\nc = asm.add_component(pinp, at=(.1, .05, .02))\n"
      "asm.save(os.path.join(out, 'smart_asm.SLDASM'))\n"
      "before = len(asm.mates())\n"
      "made = asm.smart_mate(c)\n"
      "after = len(asm.mates())\n"
      "box = list(c.GetBox(False, False))\n"
      "pc = next(k for k in asm.doc.GetComponents(True) if k.Name2.startswith('smart_plate'))\n"
      "hole_box = list(pc.GetCorrespondingEntity(hole).GetBox())\n"
      "top_y = list(pc.GetCorrespondingEntity(ptop).GetBox())[1]\n")
    assert r("plate_refs") == [["pin", [["default", "any"], ["coincident", "any"]]]]
    assert [m[:2] for m in r("made")] == [["pin", "concentric"], ["pin", "coincident"]]
    assert r("after") - r("before") == 2
    box, hole = r("box"), r("hole_box")    # face boxes come in part coordinates: add the plate's shift
    shift = r("list(pc.Transform2.ArrayData)[9:12]")
    assert r("list(pc.Transform2.ArrayData)[:9]") == pytest.approx([1, 0, 0, 0, 1, 0, 0, 0, 1])
    for i in (0, 2):                       # pin axis on the hole axis
        assert (box[i] + box[i + 3]) / 2 == pytest.approx((hole[i] + hole[i + 3]) / 2 + shift[i], abs=1e-6)
    assert box[1] == pytest.approx(r("top_y") + shift[1], abs=1e-6)    # pin end on the plate's top


def test_speedpak_configurations(r):
    """A geometry SpeedPak and a graphics one under two configurations of a subassembly, listed
    with their parents, the active configuration kept; in a top assembly the subassembly switches
    to its SpeedPak and back."""
    r("def blk(name, w):\n"
      "    m = Model.new_part(units='mm')\n"
      "    with m.sketch(m.planes.top) as s:\n        s.rect((0, 0), w, w)\n"
      "    m.extrude(s, w)\n    p = m.save(os.path.join(out, name + '.SLDPRT'))\n    m.close()\n    return p\n"
      "pa, pb = blk('sp_a', .02), blk('sp_b', .01)\n"
      "sub = Model.new_assembly()\nopened.append(sub)\n"
      "sub.add_component(pa)\nsub.add_component(pb, at=(.05, 0, 0))\n"
      "subp = sub.save(os.path.join(out, 'sp_sub.SLDASM'))\n"
      "geo = sub.add_speedpak('geometry', .5)\n"
      "kept = sub.doc.GetActiveConfiguration().Name\n"
      "sub.doc.ConfigurationManager.AddConfiguration2('Alt', '', '', 0, '', '', True)\n"
      "gfx = sub.add_speedpak('graphics')\n"
      "listed = sub.speedpaks()\n"
      "sub.doc.ShowConfiguration2('Default')\nsub.save()\nsub.close()\nopened.remove(sub)\n"
      "top = Model.new_assembly()\nopened.append(top)\n"
      "cs = top.add_component(subp)\ntop.save(os.path.join(out, 'sp_top.SLDASM'))\n"
      "start = [cs.ReferencedConfiguration, cs.IsSpeedPak]\n"
      "top.use_speedpak(cs)\non = [cs.ReferencedConfiguration, cs.IsSpeedPak]\n"
      "top.use_speedpak(cs, False)\noff = [cs.ReferencedConfiguration, cs.IsSpeedPak]\n")
    assert r("geo") == "Default_speedpak" and r("kept") == "Default"
    assert r("listed") == {"Default_speedpak": "Default", r("gfx"): "Alt"}
    assert r("start") == ["Default", False]
    assert r("on") == ["Default_speedpak", True] and r("off") == ["Default", False]


# -- Batch 74: FeatureWorks

def test_featureworks_rebuilds_imported_bodies(r):
    """A plate with a hole and a revolved ring go out as STEP and come back as dumb bodies;
    FeatureWorks turns them into an extrusion and a revolve of the same volume, the imported body
    feature gone."""
    r("plate = Model.new_part(units='mm')\nopened.append(plate)\n"
      "with plate.sketch(plate.planes.top) as s:\n    s.rect((0, 0), .05, .03)\n"
      "plate.extrude(s, .01)\n"
      "with plate.sketch(plate.planes.top) as s:\n    s.circle((.01, 0), .004)\n"
      "plate.cut(s, .01, reverse=True)\n"
      "plate.save(os.path.join(out, 'fw_plate.SLDPRT'))\n"
      "plate_step = plate.export(os.path.join(out, 'fw_plate.step'))\n"
      "ring = Model.new_part(units='mm')\nopened.append(ring)\n"
      "yaxis = ring.reference_axis([ring.planes.front, ring.planes.right])\n"
      "with ring.sketch(ring.planes.front) as s:\n"
      "    s.rect((.015, .005), .01, .01)\n"
      "ring.revolve(s, axis=yaxis)\n"
      "ring.save(os.path.join(out, 'fw_ring.SLDPRT'))\n"
      "ring_step = ring.export(os.path.join(out, 'fw_ring.step'))\n"
      "ip = Model.import_file(plate_step)\nopened.append(ip)\nip.save(os.path.join(out, 'fw_plate_imp.SLDPRT'))\n"
      "made_plate = ip.recognize_features(['extrude', 'holes'])\n"
      "types_plate = [ip.doc.FeatureByName(n).GetTypeName2() for n in made_plate]\n"
      "ir = Model.import_file(ring_step)\nopened.append(ir)\nir.save(os.path.join(out, 'fw_ring_imp.SLDPRT'))\n"
      "made_ring = ir.recognize_features('revolve')\n"
      "types_ring = [ir.doc.FeatureByName(n).GetTypeName2() for n in made_ring]\n"
      "left = [f.GetTypeName2() for f in ip.doc.FeatureManager.GetFeatures(False)] + "
      "[f.GetTypeName2() for f in ir.doc.FeatureManager.GetFeatures(False)]\n")
    assert "Extrusion" in r("types_plate")
    assert "Revolution" in r("types_ring") or "RevCut" in r("types_ring")
    assert "BaseBody" not in r("left")


# -- Batch 75: dome

def test_dome_spherical_cap_dent_and_box(r):
    """A 5 mm dome on a 40 mm cylinder's top adds a spherical cap (pi h (3a^2 + h^2) / 6); a
    reversed one on the bottom takes the same away; an elliptical dome on a block top reaches
    5 mm above it."""
    r("cyl = Model.new_part(units='mm')\nopened.append(cyl)\n"
      "with cyl.sketch(cyl.planes.top) as s:\n    s.circle((0, 0), .02)\n"
      "cyl.extrude(s, .01)\ncyl.save(os.path.join(out, 'dome_cyl.SLDPRT'))\n"
      "cyl.doc.ClearSelection2(True)\nv0 = cyl.mass_properties()['volume']\n"
      "top = next(f for f in cyl.faces if abs(f.Normal[1] - 1) < 1e-9)\n"
      "d1 = cyl.dome(top, .005)\nv1 = cyl.mass_properties()['volume']\n"
      "bottom = next(f for f in cyl.faces if abs(f.Normal[1] + 1) < 1e-9)\n"
      "d2 = cyl.dome(bottom, .005, reverse=True)\nv2 = cyl.mass_properties()['volume']\n"
      "blk = Model.new_part(units='mm')\nopened.append(blk)\n"
      "with blk.sketch(blk.planes.top) as s:\n    s.rect((0, 0), .04, .03)\n"
      "blk.extrude(s, .01)\nblk.save(os.path.join(out, 'dome_blk.SLDPRT'))\n"
      "btop = next(f for f in blk.faces if abs(f.Normal[1] - 1) < 1e-9)\n"
      "d3 = blk.dome(btop, .005)\n"
      "ytop = blk.doc.GetBodies2(0, True)[0].GetExtremePoint(0, 1, 0, 0, 0, 0)[2]\n")
    cap = math.pi * .005 * (3 * .02 ** 2 + .005 ** 2) / 6
    assert r("v1 - v0") == pytest.approx(cap, rel=1e-4)
    assert r("v1 - v2") == pytest.approx(cap, rel=1e-4)
    assert r("[d1.GetTypeName2(), d2.GetTypeName2(), d3.GetTypeName2()]") == ["Dome"] * 3
    assert r("ytop") == pytest.approx(.015, abs=1e-6)


# -- Batch 76: weld symbols, model general tables, bend tables

def test_weld_symbol_and_general_table_in_a_part(r):
    """A fillet weld symbol (5 / 100, convex) with a butt weld on the other side, site weld flag
    up and all around, on a block edge; read back. A 2 x 3 general table in the part holds its
    texts."""
    r("wb = Model.new_part(units='mm')\nopened.append(wb)\n"
      "with wb.sketch(wb.planes.top) as s:\n    s.rect((0, 0), .05, .03)\n"
      "wb.extrude(s, .01)\nwb.save(os.path.join(out, 'weld_block.SLDPRT'))\n"
      "edge = wb.edges[0]\n"
      "w = wb.weld_symbol(edge, 'FILL', '5', '100', contour='convex', other_side=('BUTT', '3', ''),\n"
      "                   field='up', all_around=True)\n"
      "from swpy import drawing as D\nread = D.weld_symbol_text(w)\n"
      "kinds = [a.GetType() for a in wb.doc.Extension.GetAnnotations()]\n"
      "gt = wb.table([['Weld', 'Size'], ['W1', '5']], (0, 0))\n"
      "cells = [[gt.get_Text(i, j) for j in range(gt.ColumnCount)] for i in range(gt.RowCount)]\n")
    assert r("read") == {"arrow": ["FILL", "5", "100"], "other": ["BUTT", "3", ""], "field": "up",
                         "all_around": True}
    assert 8 in r("kinds")                  # swWeldSymbol annotation
    assert r("cells") == [["Weld", "Size"], ["W1", "5"]]


def test_bend_table_on_flat_pattern_view(r):
    """A 2 mm plate with a 15 mm and a 10 mm edge flange: its flat pattern view gets a bend table
    with two 90 degree bends of 1 mm inner radius, tagged A and B."""
    r(SM_PLATE + "p.edge_flange(top_edge(), 15*mm)\n"
      "bottom = next(e for e in p.edges if e.GetCurve().IsLine() and all(abs(q[1])<1e-9 and abs(q[2])<1e-9\n"
      "              for q in (e.GetStartVertex().GetPoint(), e.GetEndVertex().GetPoint())))\n"
      "p.edge_flange(bottom, 10*mm)\n"
      "bpath = p.save(os.path.join(out, 'bend_table_plate.SLDPRT'))\n"
      "bd = p.create_drawing('gb', views=None, units='mm')\nopened.append(bd)\n"
      "fv = bd.flat_pattern_view(bpath, (.15, .15))\n"
      "rows = bd.bend_table(fv, (.25, .25))\n")
    rows = r("rows")
    assert rows[0][0] == "Tag" and [row[0] for row in rows[1:]] == ["A", "B"]
    assert all(row[2].startswith("90") and row[3] == "1" for row in rows[1:])


# -- Batch 77: draft / undercut analysis, zebra stripes, collision detection

def test_draft_undercut_and_zebra(r):
    """A 40 x 20 x 20 block (pull +Y) with a 4 mm groove 5 mm deep across one side: faces facing up
    have positive draft, down negative, vertical ones need draft; the groove's three faces are the
    undercuts, the top is released upward, the bottom downward, the sides both ways. A cylinder
    lying across the pull straddles. Zebra stripes switch on with 24 stripes, read back."""
    r("dp = Model.new_part(units='mm')\nopened.append(dp)\n"
      "with dp.sketch(dp.planes.top) as s:\n    s.rect((0, 0), .04, .02)\n"
      "dp.extrude(s, .02)\n"
      "with dp.sketch(dp.planes.right) as s:\n    s.rect((.01, .01), .01, .004)\n"
      "dp.cut(s, .05, both=True)\ndp.save(os.path.join(out, 'draft_groove.SLDPRT'))\n"
      "def key(f):\n"
      "    b = f.GetBox(); n = list(f.Normal)\n"
      "    return [round(x, 3) for x in n], [round(b[1], 4), round(b[4], 4)]\n"
      "drafts = [(key(row['face']), row['kind']) for row in dp.draft_analysis((0, 1, 0))]\n"
      "under = [(key(row['face']), row['kind']) for row in dp.undercut_analysis((0, 1, 0))]\n"
      "zb = dp.zebra(stripes=24, ratio=.5, colors=((0, 0, 0), (1, 1, 1)))\n"
      "zoff = dp.zebra(False)\n"
      "cy = Model.new_part(units='mm')\nopened.append(cy)\n"
      "with cy.sketch(cy.planes.right) as s:\n    s.circle((0, 0), .01)\n"
      "cy.extrude(s, .03)\ncy.save(os.path.join(out, 'draft_cylinder.SLDPRT'))\n"
      "cyl = sorted(row['kind'] for row in cy.draft_analysis((0, 1, 0)))\n")
    drafts, under = r("drafts"), r("under")
    assert len(drafts) == len(under) == 10
    for ((n, _), kind) in drafts:
        assert kind == ("positive" if n[1] > .5 else "negative" if n[1] < -.5 else "requires draft"), (n, kind)
    groove = [k for (_, (y0, y1)), k in under if y0 >= .008 - 1e-6 and y1 <= .012 + 1e-6]
    assert groove == ["undercut"] * 3
    others = {(tuple(n), k) for (n, (y0, y1)), k in under if not (y0 >= .008 - 1e-6 and y1 <= .012 + 1e-6)}
    assert all(k == ("up" if n[1] > .5 else "down" if n[1] < -.5 else "both") for n, k in others)
    zb = r("zb")
    assert zb["on"] and zb["stripes"] == 24 and zb["ratio"] == .5
    assert zb["colors"] == [[0, 0, 0], [1, 1, 1]] or zb["colors"] == ((0, 0, 0), (1, 1, 1))
    assert r("zoff")["on"] is False
    assert r("cyl") == ["requires draft", "requires draft", "straddle"]


def test_collision_detection_with_placed_copies(r):
    """Two 20 mm cubes 50 mm apart: placed 20 mm apart they touch (a collision only when contact
    counts), 10 mm apart they overlap; the cube itself stays where it was."""
    r("cb = Model.new_part(units='mm')\nopened.append(cb)\n"
      "with cb.sketch(cb.planes.top) as s:\n    s.rect((0, 0), .02, .02)\n"
      "cb.extrude(s, .02)\ncpath = cb.save(os.path.join(out, 'collide_cube.SLDPRT'))\n"
      "ca = Model.new_assembly()\nopened.append(ca)\n"
      "c1 = ca.add_component(cpath)\nc2 = ca.add_component(cpath, at=(.05, 0, 0))\n"
      "ca.save(os.path.join(out, 'collide.SLDASM'))\n"
      "y, z = list(c2.Transform2.ArrayData)[10:12]\n"
      "got = [ca.collides({c2: (x, y, z)}, contact=k) for x in (.05, .02, .01) for k in (False, True)]\n"
      "by_name = ca.collides({c2.Name2: (.01, y, z)})\n"
      "pairs = [ca.collisions({c2: (x, y, z)}) for x in (.05, .02, .01)]\n"
      "left = __import__('swpy.documents').documents._sw().GetCollisionDetectionManager().GetGroupCount()\n"
      "stayed = round(list(c2.Transform2.ArrayData)[9], 9)\n")
    assert r("got") == [False, False, False, True, True, True]
    assert r("by_name") is True
    apart, touch, overlap = r("pairs")
    assert apart == touch == []             # only overlaps are listed
    assert [sorted(row["components"]) for row in overlap] == [["collide_cube-1", "collide_cube-2"]]
    assert overlap[0]["penetrating"] is True
    assert r("left") == 0                  # the collision groups are removed again
    assert r("stayed") == .05


# -- Batch 78: SOLIDWORKS Utilities (geometry check, geometry comparison)

def test_utilities_geometry_check_and_compare(r):
    """A 50 mm wedge rising 3 degrees has one knife edge below a 5 degree threshold and none below
    2 degrees, and two 2.6 mm edges shorter than 3 mm. A 60 x 40 x 2 plate with a 10 x 10 x 10 boss
    against the same plate with a 12 mm wide boss: 5800 vs 6000 mm3, the boss's top and three sides
    modified, two regions of material added, none removed."""
    r("import math\nfrom swpy import utilities\n"
      "wg = Model.new_part(units='mm')\nopened.append(wg)\n"
      "h = .05 * math.tan(math.radians(3))\n"
      "with wg.sketch(wg.planes.front) as s:\n"
      "    s.line((0, 0), (.05, 0)); s.line((.05, 0), (.05, h)); s.line((.05, h), (0, 0))\n"
      "wg.extrude(s, .01)\nwg.save(os.path.join(out, 'knife_wedge.SLDPRT'))\n"
      "knife5 = wg.geometry_check(knife_angle=math.radians(5), short_edge=.003)\n"
      "knife2 = wg.geometry_check(knife_angle=math.radians(2))['knife_edges']\n"
      "def plate(name, w):\n"
      "    m = Model.new_part(units='mm'); opened.append(m)\n"
      "    with m.sketch(m.planes.top) as s:\n        s.rect((0, 0), .06, .04)\n"
      "    m.extrude(s, .002)\n"
      "    with m.sketch(m.planes.top) as s:\n        s.rect((0, 0), w, .01)\n"
      "    m.extrude(s, .012)\n"
      "    return m, m.save(os.path.join(out, name))\n"
      "pa, path_a = plate('cmp_a.SLDPRT', .01)\npb, path_b = plate('cmp_b.SLDPRT', .012)\n"
      "diff = pa.compare_geometry(pb)\n"
      "kept = utilities.compare_geometry(path_a, path_b, report=os.path.join(out, 'cmp_report'))['report']\n"
      "kept_ok = os.path.isfile(os.path.join(kept, 'gtReport', 'details.htm'))\n"
      "try:\n    pa.compare_geometry(path_a)\n    same = None\nexcept ValueError as e:\n    same = str(e)\n"
      "try:\n    pa.compare_geometry(pb, report=kept)\n    again = None\nexcept ValueError as e:\n    again = str(e)\n")
    k5 = r("knife5")
    assert k5["knife_edges"] == 1 and k5["short_edges"] == 2
    assert r("knife2") == 0
    d = r("diff")
    assert d["faces"]["modified"] == [4, 4]
    assert d["volumes"] == {"removed": 0, "added": 2, "common": 1}
    assert abs(d["volume"][0] - 5800e-9) < 1e-12 and abs(d["volume"][1] - 6000e-9) < 1e-12
    assert d["report"] is None
    assert r("kept_ok") is True
    assert "different" in r("same")
    assert "exists" in r("again")          # an existing report folder hung the tool: refused


# -- Batch 79: SOLIDWORKS Design Checker

def test_design_check_dimensioning_standard(r):
    """Against the shipped GB standard, a part whose dimensioning standard is ISO fails the
    document dimensioning standard check and a GB part passes it; the per-check failures add up to
    the summary; with a report folder kept, the XML report is there; the documents are not changed."""
    r("from swpy import designcheck\nshipped = designcheck.standards()\n"
      "dcs = {}\n"
      "for name, std in (('gb', 7), ('iso', 2)):\n"
      "    m = Model.new_part(units='mm'); opened.append(m)\n"
      "    with m.sketch(m.planes.top) as s:\n        s.rect((0, 0), .02, .02)\n"
      "    m.extrude(s, .01)\n"
      "    m.doc.Extension.SetUserPreferenceInteger(13, 0, std)\n"
      "    m.save(os.path.join(out, f'dc_{name}.SLDPRT'))\n"
      "    dcs[name] = m\n"
      "res = {k: dcs[k].design_check('gb') for k in dcs}\n"
      "kept = dcs['iso'].design_check('iso', report=os.path.join(out, 'dc_report'))['report']\n"
      "kept_ok = os.path.isfile(os.path.join(kept, 'Report', 'SWDCReport.xml'))\n"
      "std_after = dcs['iso'].doc.Extension.GetUserPreferenceInteger(13, 0)\n"
      "def dim(result):\n"
      "    return next(c for c in result['checks'] if c['type'] == 101)\n"
      "flags = {k: dim(v)['passed'] for k, v in res.items()}\n"
      "sums = {k: {lv: sum(c['failures'] for c in v['checks'] if c['criticality'] == lv)\n"
      "            for lv in designcheck.LEVELS} == v['failures'] for k, v in res.items()}\n"
      "")
    assert {"gb", "iso", "ansi"} <= set(r("shipped"))
    assert r("flags") == {"gb": True, "iso": False}
    assert r("sums") == {"gb": True, "iso": True}
    assert r("kept_ok") is True
    assert r("std_after") == 2              # checking does not change the document

