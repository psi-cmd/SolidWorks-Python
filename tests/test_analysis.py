"""swpy.analysis decisions on hand-made neighbour rows, without SOLIDWORKS (`pytest -m "not sw"`).

The rows have the shape Model.neighbours(patches=True) returns; the geometry facts themselves are
tested live in test_build.py. A shaft turns about Y in a housing through a pressed-in bushing; a gear
sits on the shaft's flats between a shoulder and a circlip.
"""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))

from swpy import analysis                                # noqa: E402  (import without SOLIDWORKS)

Y = ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
GROUPS = {"frame": {"parts": ["housing-*", "bush-*"], "fixed": True, "axis": Y, "anchor": ["housing-*"]},
          "shaft": {"parts": ["shaft-*", "gear-*", "clip-*"], "axis": Y, "anchor": ["shaft-*"]}}


def plane(nx, ny, nz):
    return {"type": "plane", "normal": (float(nx), float(ny), float(nz))}


def cyl(r, origin=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0)):
    return {"type": "cylinder", "radius": r, "axis": axis, "origin": origin}


def row(a, b, kind="contact", patches=(), lines=(), fits=(), gaps=(), distance=0.0, volume=0.0, faces=(None, None)):
    r = {"components": (a, b), "kind": kind, "distance": distance, "volume": volume,
         "points": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), "faces": faces, "gaps": list(gaps)}
    if kind != "gap":
        r["patches"] = [{"faces": f, "point": p} for f, p in patches]
        r["lines"] = [{"faces": f, "point": (0.0, 0.0, 0.0)} for f in lines]
    if kind == "overlap":
        r["fits"] = [{"faces": f, "depth": d, "point": (0.0, 0.0, 0.0)} for f, d in fits]
    return r


O = (0.0, 0.0, 0.0)
JOURNAL = ((cyl(0.006), cyl(0.006)), O)


def base_rows(clip=True, shaft_stop=True):
    """Shaft in bushing (journal); shaft shoulder +Y on the bushing; clip -Y on the bushing's other end;
    bushing pressed into the housing; gear on flats between a shaft shoulder and the clip."""
    rows = [row("bush-1", "shaft-1", patches=[JOURNAL] + ([((plane(0, -1, 0), plane(0, 1, 0)), O)] if shaft_stop else [])),
            row("bush-1", "housing-1", patches=[((cyl(0.008), cyl(0.008)), O), ((plane(0, 1, 0), plane(0, -1, 0)), O)]),
            row("gear-1", "shaft-1", patches=[JOURNAL,
                                              ((plane(1, 0, 0), plane(-1, 0, 0)), (0.0, 0.0, 0.003)),
                                              ((plane(-1, 0, 0), plane(1, 0, 0)), (0.0, 0.0, 0.003)),
                                              ((plane(0, -1, 0), plane(0, 1, 0)), O)])]
    if clip:
        rows += [row("bush-1", "clip-1", patches=[((plane(0, 1, 0), plane(0, -1, 0)), O)]),
                 row("clip-1", "shaft-1", patches=[((cyl(0.005, ), cyl(0.005)), O), ((plane(0, 1, 0), plane(0, -1, 0)), O)]),
                 row("clip-1", "gear-1", patches=[((plane(0, -1, 0), plane(0, 1, 0)), O)])]
    return rows


PRESS = [("bush-*", "housing-*")]


def test_contact_kinds_about_the_relative_axis():
    groups = dict(GROUPS, planet={"parts": ["planet-*"], "axis": ((0.02, 0.0, 0.0), (0.0, 1.0, 0.0)), "on": "shaft"})
    rows = base_rows() + [
        row("planet-1", "shaft-1", patches=[((cyl(0.0025, (0.02, 0.0, 0.0)), cyl(0.0025, (0.02, 0.0, 0.0))), O)]),
        row("housing-1", "planet-1", lines=[({"type": "other"}, {"type": "other"})])]
    kinds = {(c["parts"], c["kind"]) for c in analysis.contacts(rows, groups, press=PRESS)}
    assert (("bush-1", "shaft-1"), "journal") in kinds
    assert (("bush-1", "shaft-1"), "thrust") in kinds
    assert (("gear-1", "shaft-1"), "flat") in kinds
    assert (("bush-1", "housing-1"), "fit") in kinds                 # pressed, modelled line to line
    assert (("planet-1", "shaft-1"), "journal") in kinds             # about the planet's own axis
    assert (("housing-1", "planet-1"), "line") in kinds
    # without the press rule the bushing is only a cylinder on the housing axis
    assert (("bush-1", "housing-1"), "journal") in {(c["parts"], c["kind"]) for c in analysis.contacts(rows, groups)}
    # the same pin seen about the main axis is off it: it carries torque round
    assert analysis._kind(cyl(0.0025, (0.02, 0.0, 0.0)), cyl(0.0025, (0.02, 0.0, 0.0)), Y) == "pin"


def test_relative_axis():
    spec, _ = analysis._groups(dict(GROUPS, planet={"parts": ["p"], "axis": ((0.02, 0, 0), (0, 1, 0)), "on": "shaft"},
                                    sun={"parts": ["s"], "axis": ((0.05, 0, 0), (0, 1, 0))}),
                               ["housing-1", "bush-1", "shaft-1", "p", "s"])
    assert analysis._relative_axis(spec, "planet", "shaft")[0] == (0.02, 0.0, 0.0)
    assert analysis._relative_axis(spec, "frame", "planet")[0] == (0.02, 0.0, 0.0)
    assert analysis._relative_axis(spec, "shaft", "frame")[0] == (0.0, 0.0, 0.0)
    assert analysis._relative_axis(spec, "planet", "sun") is None


def test_clean_assembly_has_no_findings():
    rep = analysis.check(base_rows(), GROUPS, press=PRESS, turn_lock=["gear-*"])
    assert rep["findings"] == []
    g = rep["groups"]["shaft"]
    assert g["held"]["axial+"] == ["bush-1"] and g["held"]["axial-"] == ["bush-1"]
    assert g["held"]["radial"] == ["bush-1"]
    p = rep["parts"]["gear-1"]
    assert p["held"]["turn+"] == ["shaft-1"] and p["held"]["turn-"] == ["shaft-1"]
    assert rep["parts"]["bush-1"]["held"]["axial-"] == ["housing-1"]   # held by the press fit
    assert "housing-1" not in rep["parts"]                             # the anchor is not checked
    assert "# Assembly check" in analysis.markdown(rep)


def test_end_play_counts_as_a_stop_up_to_float():
    rows = base_rows(clip=False)
    # without the clip nothing stops the shaft group -Y; the gear's -Y face looks at the bushing 0.2 mm away
    rows.append(row("bush-1", "gear-1", kind="gap", distance=0.0002, faces=(plane(0, 1, 0), plane(0, -1, 0))))
    rep = analysis.check(rows, GROUPS, press=PRESS)
    assert rep["groups"]["shaft"]["float"]["axial-"] == (0.0002, "bush-1")
    assert not any(f.startswith("group shaft") for f in rep["findings"])
    rep = analysis.check(rows, GROUPS, press=PRESS, float_=0.0001)
    assert "group shaft: free axial- (gap 0.20 mm to bush-1)" in rep["findings"]
    rows[-1]["distance"] = 0.0002 + 1e-13                 # a designed 0.2 mm as the model reads it
    rep = analysis.check(rows, GROUPS, press=PRESS, float_=0.0002)
    assert not any(f.startswith("group shaft") for f in rep["findings"])
    assert "float 0.20 to bush-1" in analysis.markdown(rep, float_=0.0002)


def test_play_beside_a_contact_comes_from_the_rows_gaps():
    rows = base_rows(clip=False)
    gap = {"faces": (plane(0, 1, 0), plane(0, -1, 0)), "distance": 0.0001, "point": O}
    rows[0]["gaps"].append(gap)              # shaft and bushing touch elsewhere: no gap row of their own
    rep = analysis.check(rows, GROUPS, press=PRESS)
    assert rep["groups"]["shaft"]["float"]["axial-"] == (0.0001, "bush-1")


def test_missing_stop_and_unheld_part():
    rep = analysis.check(base_rows(shaft_stop=False, clip=False), GROUPS, press=PRESS)
    assert "group shaft: free axial+, axial-" in rep["findings"]
    rep = analysis.check(base_rows(), GROUPS)                          # no press rule: the bushing floats
    # only the shaft's shoulder (another group) stops it
    assert "bush-1: not held in group frame: axial- (captured by shaft-1, touching)" in rep["findings"]


def test_interface_rules_first_match():
    rows = base_rows() + [row("housing-1", "shaft-1", patches=[((cyl(0.01), cyl(0.01)), O)])]
    rules = [("bush-*", "*", {"journal", "thrust"}), ("@frame", "*", set())]
    rep = analysis.check(rows, GROUPS, interfaces=rules, press=PRESS)
    assert rep["findings"] == ["housing-1 / shaft-1: journal contact is not an allowed interface between frame and shaft"]
    rep = analysis.check(base_rows(), GROUPS, interfaces=[("@frame", "*", set())], press=PRESS)
    # without the bushing rule first, "@frame" forbids the bushing's journal and both thrust faces too
    assert len([f for f in rep["findings"] if "not an allowed interface" in f]) == 3


def test_overlaps_fits_edges_and_accept():
    tight = row("bush-1", "shaft-1", kind="overlap", volume=2e-9, fits=[((cyl(0.006), cyl(0.0061)), 1e-4)])
    rep = analysis.check(base_rows() + [tight], GROUPS, press=PRESS)
    assert "bush-1 / shaft-1: fit between parts that move against each other (frame / shaft)" in rep["findings"]
    stray = row("gear-1", "shaft-1", kind="overlap", volume=3e-9)
    rep = analysis.check(base_rows() + [stray], GROUPS, press=PRESS)
    assert "gear-1 / shaft-1: overlap 3.000 mm3 that is no fit" in rep["findings"]
    rep = analysis.check(base_rows() + [stray], GROUPS, press=PRESS, accept=[("gear-*", "shaft-*", "sharp key corners")])
    assert rep["findings"] == [] and rep["accepted"] == ["gear-1 / shaft-1: overlap 3.000 mm3 that is no fit - sharp key corners"]
    tangent = row("gear-1", "shaft-1", kind="overlap", volume=5e-11)        # a few um3: touching
    assert analysis.check(base_rows() + [tangent], GROUPS, press=PRESS)["findings"] == []
    edge = row("housing-1", "gear-1")                                        # no patch, no line
    rep = analysis.check(base_rows() + [edge], GROUPS, press=PRESS)
    assert rep["findings"] == ["housing-1 / gear-1: touch at edges only between frame and shaft"]


def test_turn_lock_and_clamping():
    rows = base_rows()
    rows[2]["patches"] = [p for p in rows[2]["patches"] if p["faces"][0]["normal" if p["faces"][0]["type"] == "plane" else "type"] != (-1.0, 0.0, 0.0)]
    rep = analysis.check(rows, GROUPS, press=PRESS, turn_lock=["gear-*"])
    # one flat holds one way; the clip and shoulder clamp the gear, but friction is no torque lock
    assert rep["findings"] == ["gear-1: not held in group shaft: turning"]
    # a washer with faces on both sides is clamped: held radially by friction (and need not be torque-locked)
    washer_groups = dict(GROUPS, shaft=dict(GROUPS["shaft"], parts=GROUPS["shaft"]["parts"] + ["washer-*"]))
    rows = base_rows() + [row("washer-1", "gear-1", patches=[((plane(0, -1, 0), plane(0, 1, 0)), O)]),
                          row("washer-1", "clip-1", patches=[((plane(0, 1, 0), plane(0, -1, 0)), O)])]
    rep = analysis.check(rows, washer_groups, press=PRESS)
    assert rep["parts"]["washer-1"]["clamped"] and rep["findings"] == []
    assert rep["parts"]["washer-1"]["held"]["radial"] == []
    rep = analysis.check(rows, washer_groups, press=PRESS, turn_lock=["washer-*"])
    assert rep["findings"] == ["washer-1: not held in group shaft: turning"]


def test_a_flat_across_the_axis_holds_both_ways():
    """One flat whose contact reaches both sides of the axis foot (a square) holds against turning both
    ways; the same flat reaching one side only (a key side) holds one way."""
    rows = base_rows()
    square = {"faces": (plane(1, 0, 0), plane(-1, 0, 0)), "point": (0.003, 0.0, 0.0),
              "outline": [(0.003, 0.0, -0.002), (0.003, 0.0, 0.002)]}
    rows[2]["patches"] = [rows[2]["patches"][0], square, rows[2]["patches"][3]]
    rep = analysis.check(rows, GROUPS, press=PRESS, turn_lock=["gear-*"])
    assert rep["findings"] == []
    square["outline"] = [(0.003, 0.0, 0.001), (0.003, 0.0, 0.002)]
    rep = analysis.check(rows, GROUPS, press=PRESS, turn_lock=["gear-*"])
    assert rep["findings"] == ["gear-1: not held in group shaft: turning"]
    assert rep["parts"]["gear-1"]["held"]["turn+"] == ["shaft-1"] and rep["parts"]["gear-1"]["held"]["turn-"] == []


def test_captured_by_another_group_and_accept():
    """A part its own group leaves free along the axis: the finding names what stops it in other groups
    (or nothing), and accept takes it per direction by the capturing part."""
    rows = base_rows()
    rows[5]["patches"] = []                               # the clip no longer bears on the gear: free +Y
    rows[4]["patches"].append({"faces": (plane(0, -1, 0), plane(0, 1, 0)), "point": O})   # clip on both groove walls
    rows.append(row("gear-1", "housing-1", kind="gap", distance=0.002, faces=(plane(0, 1, 0), plane(0, -1, 0))))
    rep = analysis.check(rows, GROUPS, press=PRESS)
    assert rep["findings"] == ["gear-1: not held in group shaft: axial+ (captured by housing-1, gap 2.00 mm)"]
    assert rep["parts"]["gear-1"]["captured"] == {"axial+": (0.002, ["housing-1"])}
    assert "captured by housing-1, gap 2.00 mm" in analysis.markdown(rep)
    why = "spur teeth: no axial load"
    rep = analysis.check(rows, GROUPS, press=PRESS, accept=[("gear-*", "housing-*", why)])
    assert rep["findings"] == [] and rep["accepted"] == [
        f"gear-1: not held in group shaft: axial+ (captured by housing-1, gap 2.00 mm) - {why}"]
    rep = analysis.check(rows, GROUPS, press=PRESS, accept=[("gear-*", "bush-*", why)])   # not the capturer
    assert len(rep["findings"]) == 1
    # touching a part of another group is captured too; nothing at all is plain free, accepted by "*" only
    rows[-1] = row("gear-1", "housing-1", patches=[((plane(0, 1, 0), plane(0, -1, 0)), O)])
    rep = analysis.check(rows, GROUPS, press=PRESS, interfaces=[("housing-*", "gear-*", {"thrust"})])
    assert rep["findings"] == ["gear-1: not held in group shaft: axial+ (captured by housing-1, touching)"]
    rows.pop()
    rep = analysis.check(rows, GROUPS, press=PRESS)
    assert rep["findings"] == ["gear-1: not held in group shaft: axial+"]
    rep = analysis.check(rows, GROUPS, press=PRESS, accept=[("gear-*", "*", "held by the mounting")])
    assert rep["findings"] == [] and rep["accepted"] == ["gear-1: not held in group shaft: axial+ - held by the mounting"]


def test_joined_parts_hold_each_other():
    """A plate riveted to the gear touches it on one face only: joined, it is held every way."""
    groups = dict(GROUPS, shaft=dict(GROUPS["shaft"], parts=GROUPS["shaft"]["parts"] + ["plate-*"]))
    rows = base_rows() + [row("plate-1", "gear-1", patches=[((plane(0, 1, 0), plane(0, -1, 0)), O)])]
    rep = analysis.check(rows, groups, press=PRESS)
    assert rep["findings"] == ["plate-1: not held in group shaft: axial-, radial"]
    rivet = [("gear-*", "plate-*", "riveted")]
    rep = analysis.check(rows, groups, press=PRESS, joined=rivet)
    assert rep["findings"] == []
    assert ("joined" in rep["parts"]["plate-1"]["turned_by"]["gear-1"])
    assert [c["how"] for c in rep["contacts"] if c["kind"] == "joined"] == ["riveted"]
    rep = analysis.check(rows, groups, press=PRESS, joined=rivet + [("clip-*", "housing-*", "bonded")])
    assert rep["findings"] == ["joined clip-* / housing-* (bonded): no touching pair"]
    rep = analysis.check(rows, groups, press=PRESS, joined=rivet + [("bush-*", "shaft-*", "welded")])
    assert rep["findings"] == ["bush-1 / shaft-1: welded together but in different groups (frame / shaft)"]


def test_running_gap():
    rows = base_rows() + [row("housing-1", "gear-1", kind="gap", distance=0.0001, faces=(cyl(0.02), cyl(0.0199)))]
    assert analysis.check(rows, GROUPS, press=PRESS, running_gap=0.0003)["findings"] == [
        "housing-1 / gear-1: running gap only 0.10 mm"]
    assert analysis.check(rows, GROUPS, press=PRESS)["findings"] == []


def test_group_declaration_errors():
    rows = base_rows()
    with pytest.raises(ValueError, match="in none: shaft-1"):
        analysis.check(rows, dict(GROUPS, shaft=dict(GROUPS["shaft"], parts=["gear-*", "clip-*"])))
    with pytest.raises(ValueError, match=r"in several: gear-1 \(shaft, extra\)"):
        analysis.check(rows, dict(GROUPS, extra={"parts": ["gear-*"], "fixed": True}))
    with pytest.raises(ValueError, match="needs an axis"):
        analysis.check(rows, dict(GROUPS, shaft={"parts": ["shaft-*", "gear-*", "clip-*"]}))
    with pytest.raises(ValueError, match="names no group"):
        analysis.check(rows, dict(GROUPS, shaft=dict(GROUPS["shaft"], on="nowhere")))
    with pytest.raises(ValueError, match="patches=True"):
        analysis.contacts([{"components": ("bush-1", "shaft-1"), "kind": "contact"}], GROUPS)


def test_radial_hold_by_flats_needs_them_all_round():
    dirs = [(1.0, 0.0, 0.0), (-0.5, 0.0, math.sqrt(3) / 2), (-0.5, 0.0, -math.sqrt(3) / 2)]
    assert analysis._spans(dirs)
    assert not analysis._spans([(1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)])
    assert not analysis._spans([(1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.7071, 0.0, 0.7071)])


def test_turn_about_an_axis():
    pts = [(0.01, 0.0, 0.0), (0.0, 0.0, 0.01)]
    moved = [analysis._rotate(p, Y, 0.3) for p in pts]
    assert analysis._angle_about(pts, moved, Y) == pytest.approx(0.3)
    assert analysis._rotate((0.01, 0.0, 0.0), Y, math.pi / 2) == pytest.approx((0.0, 0.0, -0.01))
