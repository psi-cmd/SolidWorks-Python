"""L2 regression tests for native dispatch arrays and explicit reference/selection helpers."""
import pytest

from test_host import PART


def test_compat(swpy):
    session = "compat-tests"
    swpy.ok(PART, session)
    try:
        swpy.ok("""
from swpy.com import dispatch_array, unwrap
from swpy.compat import PersistentReference, safe_entity, selection_scope
face = part.GetBodies2(0, True)[0].GetFaces()[0]
assert str(dispatch_array([face]).GetType()) == "System.Runtime.InteropServices.DispatchWrapper[]"
assert str(unwrap([face]).GetType()) == "System.Object[]"
ref = PersistentReference(part, face)
assert ref.resolve() == face
assert safe_entity(face).IsSafe
part.ClearSelection2(True)
assert face.Select4(False, None)
try:
    with selection_scope(part, [part.GetBodies2(0, True)[0].GetFaces()[1]]):
        raise ValueError("exercise restoration")
except ValueError:
    pass
assert part.SelectionManager.GetSelectedObjectCount2(-1) == 1
assert part.SelectionManager.GetSelectedObject6(1, -1) == face
part.ClearSelection2(True)
assert part.Extension.MultiSelect2([face], False, None) == 1
with selection_scope(part) as manager:
    assert manager.AddSelectionListObjects([face], None) == 1
assert part.SelectionManager.GetSelectedObject6(1, -1) == face
m = Model(part)
m.dims["D1@Boss-Extrude1"] = 21 * mm
assert ref.resolve().GetArea() > 0
m.dims["D1@Boss-Extrude1"] = 20 * mm
assert part.ForceRebuild3(False)
""", session)
    finally:
        swpy.ok("sw.CloseDoc(part.GetTitle())", session)


def test_persistent_reference_roundtrip(swpy, tmp_path):
    session = "persistent-reference-roundtrip"
    swpy.ok("from swpy.compat import PersistentReference, safe_entity\n"
            "from swpy import geometry as geo\n"
            "from System import Array, Double\n"
            "p=Model(sw.NewPart())", session)
    try:
        swpy.ok("""
with p.sketch(p.planes.front) as s:
    s.rect((0,0),20*mm,30*mm)
f=p.extrude(s,20*mm)
e=p.edges.parallel(Z).largest()
ref=PersistentReference(p.doc,e)
safe=safe_entity(e)
curve=e.GetCurve().Copy()
p.doc.Parameter("D1@"+f.Name).SystemValue=40*mm
assert p.doc.ForceRebuild3(False)
assert abs(geo.edge_length(safe)-40*mm)<1e-9
assert abs(geo.edge_length(ref.resolve())-40*mm)<1e-9
def length(c):
    ok,lo,hi,_,_=c.GetEndParams(0.,0.,False,False)
    assert ok
    return c.GetLength3(lo,hi)
assert abs(length(curve)-20*mm)<1e-9
assert ref.same_as(PersistentReference(p.doc,ref.resolve()))
data=ref.bytes
""", session)
        swpy.ok(f"p.save({str(tmp_path / 'persist.SLDPRT')!r})\n"
                "path=p.path\nsw.CloseDoc(p.title)\np=None\n"
                "doc,err,warn=sw.OpenDoc6(path,1,1,'',0,0)\n"
                "assert doc is not None\np=Model(doc)\n"
                "restored=PersistentReference.from_bytes(doc,data)\n"
                "assert restored.same_as(PersistentReference(doc,restored.resolve()))\n"
                "assert abs(geo.edge_length(restored.resolve())-40*mm)<1e-9\n"
                "assert abs(length(curve)-20*mm)<1e-9", session)
    finally:
        swpy.ok("if p is not None:\n    sw.CloseDoc(p.title)", session)


@pytest.mark.parametrize("prior", [False, True])
def test_add_relation_dispatch_array(swpy, prior):
    session = f"relation-compat-tests-{prior}"
    swpy.ok(f"prior = {prior!r}\n" + """
tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
p = Model(sw.NewDocument(tpl, 0, 0, 0))
with p.sketch(p.planes.front) as sk:
    sk.line((-10*mm, 0), (10*mm, 0))
    sk.circle((0, 0), 2*mm)
p.doc.ClearSelection2(True)
sk.feature.Select2(False, 0)
p.doc.EditSketch()
active = p.doc.GetActiveSketch2()
segs = active.GetSketchSegments()
line = next(x for x in segs if "ISketchLine" in x.interfaces)
point = next(x.GetCenterPoint2() for x in segs if "ISketchArc" in x.interfaces)
p.doc.ClearSelection2(True)
if prior:
    assert p.doc.Extension.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, False, 0, None, 0)
    assert point.Select4(True, None)
    p.doc.SketchAddConstraints("sgCOINCIDENT")
    p.doc.ClearSelection2(True)
    from System import Array, Object
    entities = Array[Object]([point.raw, line.raw])
else:
    entities = [point, line]
assert active.RelationManager.AddRelation(entities, 12) is not None
assert 12 in [int(r.GetRelationType()) for r in active.RelationManager.GetRelations(0)]
p.doc.SketchManager.InsertSketch(True)
""", session)
    swpy.ok("sw.CloseDoc(p.doc.GetTitle())", session)
