# Design check of the assembled gearbox (gearbox.SLDASM from assembly.py) with swpy.analysis: the
# motion groups and rules below are the design reading; the geometry says whether the model agrees.
#   1. contacts between groups must be running interfaces - the housing side touches the turning parts
#      only through the bushings (journal, thrust) and the oil seal; the internal gear (the reaction
#      member, part of the frame) through its teeth and, for the planets only, its dia 60 lip;
#   2. every moving group is stopped both ways along its axis and radially; every part is held in its
#      group, torque-carrying parts also against turning; an axial gap up to 0.5 mm is end play; parts
#      that only other groups keep in place are accepted one by one with the drawing's reason;
#   3. driving the carrier moves the frame not at all and every group as one body about its axis.
# Assembly Y = h - 40 (h: axial distance from the housing's open end): +Y towards the housing floor and
# the input pulley, -Y towards the cover and the output shaft.
import math
import os

from swpy import analysis

M = mm  # noqa: F821  (swpy session globals)
HERE = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition"
PATH = os.path.join(HERE, "gearbox.SLDASM")
doc = sw.ActiveDoc  # noqa: F821
if doc is None or os.path.normcase(doc.GetPathName()) != os.path.normcase(PATH):
    doc = sw.OpenDoc6(PATH, 2, 1, "", 0, 0)[0]  # noqa: F821  (assembly, silent)
asm = Model(doc)  # noqa: F821

AXIS = ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
GROUPS = {
    "frame": {"parts": ["housing-*", "02_upper_cover*", "11_internal_gear*", "04_bushing*", "18_screw*",
                        "06_oil_seal*", "08_seal_ring*"], "fixed": True, "axis": AXIS, "anchor": ["housing-*"]},
    "input": {"parts": ["14_input_shaft*", "13_sun_gear*", "15_pulley*", "16_washer*", "17_nut*",
                        "07_circlip_12-1", "07_circlip_12-2"], "axis": AXIS, "anchor": ["14_input_shaft*"]},
    "carrier": {"parts": ["03_planet_carrier*", "12_carrier_support*", "10_planet_shaft*", "05_output_shaft*",
                          "07_circlip_12-3", "07_circlip_12-4"], "axis": AXIS, "anchor": ["03_planet_carrier*"]},
}
for c in asm.components():                    # each planet turns on its own pin, carried by the carrier
    if c.Name2.startswith("09_planet_gear"):
        t = c.Transform2.ArrayData
        GROUPS["planet " + c.Name2.rsplit("-", 1)[1]] = {
            "parts": [c.Name2], "axis": ((t[9], 0.0, t[11]), (0.0, 1.0, 0.0)), "on": "carrier"}

# The internal gear's dia 60 x 1 lip (a=7..8, 1 mm inside the dia 62 tooth tips) is the planet stage's
# thrust face towards the floor: the drawing gives it no other use (the dia 58 support passes inside it
# and it is no relief groove), it lies on the ring swept by the planet tooth ends (r=30..31), and it is
# the only stop near that side (sun to carrier 2.3 mm, support to housing 3.8 mm). With the output
# shaft up, as the reducer sits under a pulsator washer's tub, the stage's weight rests on it.
INTERFACES = [("11_internal_gear*", "09_planet_gear*", {"line", "thrust"}),
              ("04_bushing*", "*", {"journal", "thrust"}),
              ("06_oil_seal*", "*", {"journal"}),
              ("@frame", "*", set())]
# Fits modelled line to line: the bushings pressed into the housing and cover bores, the oil seal into
# the cover's dia 21 bore.
PRESS = [("04_bushing*", "housing-*"), ("04_bushing*", "02_upper_cover*"), ("06_oil_seal*", "02_upper_cover*")]
TURN_LOCK = ["13_sun_gear*", "15_pulley*", "05_output_shaft*", "12_carrier_support*"]
# Technical requirement 1 (page 1): after the planet stage is assembled, carrier and support are riveted
# together (the carrier's four cast pins, flared into the support's dia 7 counterbores - the riveted
# shape is drawn beside the carrier; the model keeps the pins as cast).
JOINED = [("03_planet_carrier*", "12_carrier_support*", "riveted")]
# Parts that only other groups keep in place, as the drawings design them:
ACCEPT = [
    # the sun's spline bore is a clearance fit (8x2 H11 / d11, dia 10 H8 / f7) and the shaft has one
    # circlip groove, on the housing side: straight spur teeth push it nowhere, and if it drifts the
    # planets' dia 24 collars, which reach over its end face, stop it
    ("13_sun_gear*", "09_planet_gear*", "spur teeth: no axial load; the planet collars keep it on the shaft"),
    # the internal gear lies loose on the housing floor, turned by the 8 keys; nothing of the frame is
    # drawn over it - its weight (output shaft up) holds it down and lifting it lifts the planet stage
    ("11_internal_gear*", "09_planet_gear*", "lies on the housing floor; the planet stage stops it lifting"),
    # the seal ring sits on the cover's outer hub: what it seals against is the washer tub the reducer is
    # mounted on, which is not part of this assembly
    ("08_seal_ring*", "*", "sealed against the mounting (washer tub), not part of this assembly"),
]

rows = asm.neighbours(2 * M, patches=True)
report = analysis.check(rows, GROUPS, interfaces=INTERFACES, press=PRESS, joined=JOINED, turn_lock=TURN_LOCK,
                        accept=ACCEPT, float_=0.5 * M, running_gap=0.3 * M)
# Turned parts mated only on their axis and a face may spin about it in the model.
SPIN = ["04_bushing*", "06_oil_seal*", "08_seal_ring*", "18_screw*", "07_circlip*", "10_planet_shaft*", "16_washer*"]
motion = analysis.motion_check(asm, GROUPS, driver="carrier", spin=SPIN)

text = analysis.markdown(report, "Gearbox design check")
text += "\n## Driving the carrier\n\n"
text += f"Carrier turned {math.degrees(motion['turned']):.3f} degrees; mate errors: {motion['mate_errors'] or 'none'}; "
text += f"back in place to {motion['restored'] / M:.6f} mm.\n\n"
text += "| group | turn per carrier turn | rigid (mm) | off axis (mm) |\n| --- | --- | --- | --- |\n"
for g, m in motion["groups"].items():
    if "turn" in m:
        ratio = "-" if m["ratio"] is None else f"{m['ratio']:.4f}"
        text += f"| {g} | {ratio} | {m['rigid'] / M:.6f} | {m['axis'] / M:.6f} |\n"
    else:
        text += f"| {g} | fixed, moved {m['moved'] / M:.6f} | | |\n"
text += "\n" + "".join(f"- {x}\n" for x in motion["findings"])
with open(os.path.join(HERE, "neighbours.md"), "w", encoding="utf-8") as fh:
    fh.write(text)
result = dict(pairs=len(rows), findings=report["findings"], accepted=report["accepted"], motion=motion["findings"],
     ratios={g: round(m.get("ratio") or 0, 4) for g, m in motion["groups"].items()},
     turned=motion["turned"], driven_by=motion["driven_by"], mate_errors=motion["mate_errors"])
result
