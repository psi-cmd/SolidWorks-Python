# Neighbour analysis of the assembled gearbox (gearbox.SLDASM from assembly.py): tests the design reading
# by what touches what, not only by what collides.
#   1. every component pair within 2 mm: overlap / contact / gap, with the faces lying on each other;
#   2. the parts grouped by how they move in service (one rigid body each); every contact between two
#      groups must be a designed running interface - a journal (shaft in bushing), a thrust face, a seal
#      lip or a gear mesh - and the housing and cover may touch the turning parts only through the
#      bushings and the seal; the internal gear (the reaction member of the gear train, not housing)
#      through its teeth and, for the planets only, its dia 60 lip;
#   3. closure: each moving group needs a stop in -Y and +Y (axial) and a radial support; each part
#      needs the same against its neighbours plus a lock against turning (keys, splines, flats, a press
#      fit or a thread). An axial gap up to 0.5 mm to a facing plane counts as a stop with end float;
#      a missing stop is reported with the nearest gap in that direction.
# Assembly Y = h - 40 (h: axial distance from the housing's open end): +Y towards the housing floor and
# the input pulley, -Y towards the cover and the output shaft.
import os

M = mm  # noqa: F821  (swpy session globals)
HERE = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition"
PATH = os.path.join(HERE, "gearbox.SLDASM")
doc = sw.ActiveDoc  # noqa: F821
if doc is None or os.path.normcase(doc.GetPathName()) != os.path.normcase(PATH):
    doc = sw.OpenDoc6(PATH, 2, 1, "", 0, 0)[0]  # noqa: F821  (assembly, silent)
asm = Model(doc)  # noqa: F821

GROUPS = {
    "stationary": ["housing", "02_upper_cover", "11_internal_gear", "04_bushing", "18_screw", "06_oil_seal",
                   "08_seal_ring"],
    "input": ["14_input_shaft", "13_sun_gear", "15_pulley", "16_washer", "17_nut", "07_circlip_12-1",
              "07_circlip_12-2"],
    "carrier": ["03_planet_carrier", "12_carrier_support", "10_planet_shaft", "05_output_shaft",
                "07_circlip_12-3", "07_circlip_12-4"],
}


def group(name):
    for g, prefixes in GROUPS.items():
        if any(name.startswith(p) for p in prefixes):
            return g
    if name.startswith("09_planet_gear"):
        return "planet " + name.rsplit("-", 1)[1]
    raise KeyError(name)


def axial(face):
    """+1 / -1 for a plane facing +Y / -Y (outward normal), else None."""
    if face and face["type"] == "plane" and abs(abs(face["normal"][1]) - 1) < 1e-6:
        return 1 if face["normal"][1] > 0 else -1
    return None


def coaxial(face):
    """Cylinder about an axis parallel to Y (the main axis or a planet pin)."""
    return face and face["type"] == "cylinder" and abs(abs(face["axis"][1]) - 1) < 1e-6


def off_axis(face):
    """Cylinder parallel to Y but away from the main axis: a pin that carries torque about it."""
    return coaxial(face) and (face["origin"][0] ** 2 + face["origin"][2] ** 2) ** 0.5 > 0.1 * M


def turning_lock(face):
    """A face parallel to the axis that is not a cylinder about it: key side, spline flank, square, flat."""
    return face and face["type"] == "plane" and abs(face["normal"][1]) < 1e-6


def desc(face):
    if face is None:
        return "-"
    if face["type"] == "plane":
        n = face["normal"]
        return {1: "plane +Y", -1: "plane -Y"}.get(axial(face), "plane (%.2f, %.2f, %.2f)" % n)
    if face["type"] == "cylinder":
        return "cyl R%.2f" % (face["radius"] / M)
    return face["type"]


def short(name):
    return name.split("_", 1)[1] if name[:2].isdigit() else name


rows = asm.neighbours(2 * M, patches=True)
gears = ("13_sun_gear", "09_planet_gear", "11_internal_gear")

# contact list per part: (part, other, own face, other face, row kind)
touch, gaps = {}, {}
for r in rows:
    a, b = r["components"]
    if r["kind"] == "gap":
        for s, o, fs in ((a, b, r["faces"][0]), (b, a, r["faces"][1])):
            gaps.setdefault(s, []).append((o, r["distance"], fs))
        continue
    pairs = [(p["faces"][0], p["faces"][1]) for p in r["patches"]]
    if not pairs and a.startswith(gears) and b.startswith(gears):
        pairs = [({"type": "mesh"}, {"type": "mesh"})]
    if not pairs and r["kind"] == "overlap":
        pairs = [({"type": "overlap"}, {"type": "overlap"})]
    for fa, fb in pairs:
        touch.setdefault(a, []).append((b, fa, fb, r))
        touch.setdefault(b, []).append((a, fb, fa, r))


def interface(s, o, fs, fo):
    """Name of the running interface between two groups, or None when the contact is not one."""
    if fs["type"] == "mesh":
        return "gear mesh"
    if coaxial(fs) and coaxial(fo):
        return "seal lip" if "oil_seal" in s + o else "journal"
    if axial(fs) and axial(fo):
        return "thrust"
    return None


# Stationary parts a turning part may touch, and how; "kind:prefix" limits a kind to one partner.
# The internal gear's dia 60 x 1 lip (a=7..8, 1 mm inside the dia 62 tooth tips) is the planet stage's
# thrust face towards the floor: the drawing gives it no other use (the dia 58 support passes inside it
# and it is no relief groove), it lies on the ring swept by the planet tooth ends (r=30..31), and it is
# the only stop near that side (sun to carrier 2.3 mm, support to housing 3.8 mm). With the output
# shaft up, as the reducer sits under a pulsator washer's tub, the stage's weight rests on it.
ALLOWED_STATIONARY = {"04_bushing": ("journal", "thrust"), "06_oil_seal": ("seal lip",),
                      "11_internal_gear": ("gear mesh", "thrust:09_planet_gear")}
cross, findings = [], []
for s, items in sorted(touch.items()):
    for o, fs, fo, r in items:
        gs, go = group(s), group(o)
        if gs == go or s > o:
            continue
        kind = interface(s, o, fs, fo)
        ok = kind is not None
        st = s if gs == "stationary" else o if go == "stationary" else None
        mover = o if st == s else s
        allowed = [a for k, v in ALLOWED_STATIONARY.items() if st and st.startswith(k) for a in v
                   if a.split(":")[0] == kind and (":" not in a or mover.startswith(a.split(":")[1]))]
        if st and not allowed:
            ok, kind = False, (kind or "contact") + " with " + short(st)
        cross.append((gs, go, s, o, desc(fs), desc(fo), kind or r["kind"], ok))
        if not ok:
            findings.append(f"{short(s)} / {short(o)}: {kind or r['kind']} ({desc(fs)} / {desc(fo)})")


def threaded(s, o):
    return any(n.startswith(("18_screw", "17_nut")) for n in (s, o))


def off_axis_self(s, fs):
    """A planet turning on its own pin: the pin carries it round but does not stop it spinning."""
    return s.startswith("09_planet_gear")


FLOAT = 0.5 * M  # an axial gap up to this on a facing plane is end play, not a missing stop


def closure(parts, outside):
    """Stops of a set of parts against components for which outside(name) is True."""
    stop = {1: [], -1: []}  # +1: the parts cannot move +Y
    radial, lock = [], []
    for s in parts:
        for o, fs, fo, r in touch.get(s, []):
            if not outside(o):
                continue
            ax = axial(fs)
            if ax and axial(fo) == -ax:
                stop[ax].append(short(o))
            if coaxial(fs) and coaxial(fo):
                radial.append(short(o))
            if fs["type"] == "mesh":
                lock.append(short(o) + " (mesh)")
            elif turning_lock(fs):
                lock.append(short(o) + " (flats)")
            elif off_axis(fs) and off_axis(fo) and not off_axis_self(s, fs):
                lock.append(short(o) + " (pin)")
            elif fs["type"] == "overlap" and threaded(s, o):
                lock.append(short(o) + " (thread)")
    out = {}
    for d in (-1, 1):
        if stop[d]:
            out[d] = ", ".join(sorted(set(stop[d])))
        else:
            near = [(dist, short(o)) for s in parts for o, dist, fs in gaps.get(s, [])
                    if outside(o) and axial(fs) == d]
            if near and min(near)[0] <= FLOAT:
                out[d] = "float %.2f to %s" % (min(near)[0] / M, min(near)[1])
            else:
                out[d] = "free" + (" (gap %.2f to %s)" % (min(near)[0] / M, min(near)[1]) if near else "")
    return out, ", ".join(sorted(set(radial))) or "-", ", ".join(sorted(set(lock))) or "-"


names = sorted({n for r in rows for n in r["components"]})
groups = sorted({group(n) for n in names})
group_rows = []
for g in groups:
    if g == "stationary":
        continue
    members = [n for n in names if group(n) == g]
    (st, rad, lk) = closure(members, lambda o, g=g: group(o) != g)
    group_rows.append((g, st[-1], st[1], rad, lk))
    if st[-1].startswith("free") or st[1].startswith("free") or rad == "-":
        findings.append(f"group {g}: -Y {st[-1]}, +Y {st[1]}, radial {rad}")

part_rows = []
for n in names:
    (st, rad, lk) = closure([n], lambda o, n=n: o != n)
    part_rows.append((short(n), group(n), st[-1], st[1], rad, lk))

# tight running gaps across the axis or on curved faces (an axial gap between facing planes is end play)
near_gaps = sorted((d, short(a), short(b)) for r in rows if r["kind"] == "gap"
                   for a, b, d in [(*r["components"], r["distance"])]
                   if group(a) != group(b) and d < 0.3 * M
                   and not (axial(r["faces"][0]) and axial(r["faces"][1]) == -axial(r["faces"][0])))
for d, a, b in near_gaps:
    findings.append(f"{a} / {b}: running gap only {d / M:.2f} mm between parts that turn relative to each other")

lines = ["# Gearbox neighbour analysis", "",
         f"{len(rows)} component pairs within 2 mm: "
         + ", ".join(f"{sum(r['kind'] == k for r in rows)} {k}" for k in ("overlap", "contact", "gap")), "",
         "## Findings", ""] + [f"- {x}" for x in findings] + [
         "", "## Contacts between motion groups", "",
         "| groups | part | neighbour | faces | interface | ok |", "| --- | --- | --- | --- | --- | --- |"]
seen = set()
for gs, go, s, o, ds, do, kind, ok in cross:
    key = (s, o, ds, do)
    if key in seen:
        continue
    seen.add(key)
    lines.append(f"| {gs} / {go} | {short(s)} | {short(o)} | {ds} / {do} | {kind} | {'yes' if ok else '**no**'} |")
lines += ["", "## Moving groups: stops against the other groups", "",
          "| group | -Y (towards cover) | +Y (towards floor) | radial | driven / held by |", "| --- | --- | --- | --- | --- |"]
lines += [f"| {g} | {a} | {b} | {r} | {l} |" for g, a, b, r, l in group_rows]
lines += ["", "## Parts: stops against any neighbour", "",
          "| part | group | -Y | +Y | radial | turning lock / drive |", "| --- | --- | --- | --- | --- | --- |"]
lines += [f"| {' | '.join(x)} |" for x in part_rows]
lines += ["", "## Gaps under 2 mm", "", "| pair | gap (mm) | faces |", "| --- | --- | --- |"]
lines += [f"| {short(r['components'][0])} / {short(r['components'][1])} | {r['distance'] / M:.2f} | "
          f"{desc(r['faces'][0])} / {desc(r['faces'][1])} |" for r in rows if r["kind"] == "gap"]
with open(os.path.join(HERE, "neighbours.md"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
dict(pairs=len(rows), findings=findings)
