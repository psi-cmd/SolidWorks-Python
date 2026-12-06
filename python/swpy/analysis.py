"""Design checks on an assembly, separate from the API layer: what holds each part, which contacts
run between parts that move against each other, and whether the mates move the parts as declared.

Nothing here is guessed from the model. The caller declares the motion groups - the rigid bodies of the
design - and the rules; the geometry only says whether the assembly agrees with them:

    groups = {
        "frame": {"parts": ["housing*", "cover*", "bushing*"], "fixed": True, "axis": AXIS},
        "shaft": {"parts": ["shaft*", "gear*", "circlip*"], "axis": AXIS},
        "planet 1": {"parts": ["planet-1"], "axis": ((0.02, 0, 0), (0, 1, 0)), "on": "carrier"},
    }
    rows = model.neighbours(2 * mm, patches=True)
    report = analysis.check(rows, groups, interfaces=[("bushing*", "*", {"journal", "thrust"}),
                                                     ("@frame", "*", set())], press=[("bushing*", "housing*")])
    report["findings"]; print(analysis.markdown(report))
    analysis.motion_check(model, groups, driver="shaft")["findings"]

A group: "parts" (fnmatch patterns on component names; every visible component must match exactly one
group), "axis" ((origin, direction), m, assembly space: the axis the group turns about, required unless
"fixed"), "fixed" (part of the frame), "on" (the group whose motion carries this one, e.g. a planet on
its carrier; default the frame), "anchor" (patterns of the parts the rest of the group is built on,
e.g. the housing: not checked for being held by the others).

check() works on the rows only (plain data, no SOLIDWORKS); motion_check() drives the assembly.
"""
import fnmatch
import math

# ---------------------------------------------------------------------------------------- vectors


def _dot(u, v):
    return sum(x * y for x, y in zip(u, v))


def _sub(u, v):
    return tuple(x - y for x, y in zip(u, v))


def _add(u, v):
    return tuple(x + y for x, y in zip(u, v))


def _mul(u, s):
    return tuple(x * s for x in u)


def _cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def _norm(u):
    return math.sqrt(_dot(u, u))


def _unit(u):
    n = _norm(u)
    if n == 0:
        raise ValueError("zero direction")
    return _mul(u, 1.0 / n)


def _off_line(p, axis):
    """Distance of point p from the axis line."""
    o, u = axis
    w = _sub(p, o)
    return _norm(_sub(w, _mul(u, _dot(w, u))))


def _rotate(p, axis, angle):
    """p rotated by angle (right-handed) about the axis line."""
    o, u = axis
    w = _sub(p, o)
    c, s = math.cos(angle), math.sin(angle)
    r = _add(_add(_mul(w, c), _mul(_cross(u, w), s)), _mul(u, _dot(u, w) * (1 - c)))
    return _add(o, r)


PARALLEL = 1e-6     # |cos| within this of 1 (or of 0) counts as parallel (or perpendicular)
ON_LINE = 1e-6      # m: a cylinder axis this close to a group axis is that axis
LEVER = 1e-6        # m: a contact force with less lever about the axis does not hold against turning
GAP_TOL = 1e-9      # m: a gap read from the model counts as up to float_ within this (a designed 0.5 mm
                    #    end play reads 0.5000000x mm)

# ---------------------------------------------------------------------------------------- groups


def _groups(groups, names):
    """Normalised group spec and the group of every component; errors for unmatched or ambiguous names."""
    spec = {}
    for g, s in groups.items():
        axis = s.get("axis")
        if axis is not None:
            axis = (tuple(float(x) for x in axis[0]), _unit(tuple(float(x) for x in axis[1])))
        fixed = bool(s.get("fixed", False))
        if axis is None and not fixed:
            raise ValueError(f"group {g!r}: a moving group needs an axis")
        spec[g] = {"parts": list(s["parts"]), "fixed": fixed, "axis": axis, "on": s.get("on"),
                   "anchor": list(s.get("anchor", ()))}
    for g, s in spec.items():
        if s["on"] is not None and s["on"] not in spec:
            raise ValueError(f"group {g!r}: 'on' names no group: {s['on']!r}")
    member, missing, double = {}, [], []
    for n in names:
        hits = [g for g, s in spec.items() if any(fnmatch.fnmatchcase(n, p) for p in s["parts"])]
        if not hits:
            missing.append(n)
        elif len(hits) > 1:
            double.append(f"{n} ({', '.join(hits)})")
        else:
            member[n] = hits[0]
    if missing or double:
        raise ValueError("every component must be in exactly one group; "
                         + "; ".join(x for x in [missing and "in none: " + ", ".join(missing),
                                                 double and "in several: " + ", ".join(double)] if x))
    return spec, member


def _same_line(a, b):
    return (a is not None and b is not None and abs(abs(_dot(a[1], b[1])) - 1) < PARALLEL
            and _off_line(b[0], a) < ON_LINE)


def _relative_axis(spec, ga, gb):
    """Axis of the relative turning between two groups, or None when it is not one fixed axis."""
    A, B = spec[ga], spec[gb]
    if ga == gb:
        return A["axis"]
    if A["on"] == gb or (B["fixed"] and not A["fixed"] and A["on"] is None):
        return A["axis"]
    if B["on"] == ga or (A["fixed"] and not B["fixed"] and B["on"] is None):
        return B["axis"]
    if A["on"] == B["on"] and _same_line(A["axis"], B["axis"]):
        return A["axis"]
    if B["fixed"] and not A["fixed"]:          # a group carried by another, against the frame
        return A["axis"]
    if A["fixed"] and not B["fixed"]:
        return B["axis"]
    return None

# ---------------------------------------------------------------------------------------- contacts


def _match(name, pattern, member):
    if pattern.startswith("@"):
        return member.get(name) == pattern[1:]
    return fnmatch.fnmatchcase(name, pattern)


def _pair_rule(rules, a, b, member):
    for i, rule in enumerate(rules):
        pa, pb = rule[0], rule[1]
        if (_match(a, pa, member) and _match(b, pb, member)) or (_match(b, pa, member) and _match(a, pb, member)):
            return i, rule
    return None, None


def _kind(fa, fb, axis):
    """Name of a face-pair contact about the relative axis: thrust (planes square to the axis), flat
    (planes along it: key sides, flats, spline flanks), plane (other planes), journal (cylinders on
    the axis), pin (cylinders parallel to it, off it), cylinder, cone, or contact (mixed types)."""
    ta, tb = fa["type"], fb["type"]
    if ta == tb == "plane":
        if axis is None:
            return "plane"
        c = abs(_dot(fa["normal"], axis[1]))
        return "thrust" if c > 1 - PARALLEL else "flat" if c < PARALLEL else "plane"
    if ta == tb == "cylinder":
        if axis is not None and abs(abs(_dot(fa["axis"], axis[1])) - 1) < PARALLEL:
            return "journal" if _off_line(fa["origin"], axis) < ON_LINE else "pin"
        return "cylinder"
    if ta == tb == "cone":
        return "cone"
    return "contact"


def contacts(rows, groups, *, press=(), joined=(), overlap_volume=1e-10):
    """Every contact of the rows (neighbours(patches=True)) as {"parts", "groups", "kind", "faces",
    "point", "depth"}: one per face patch (kinds from _kind about the relative axis of the two groups),
    "line" per line contact (meshing flanks, rollers), "fit" per pair of faces pushed into each other
    (an overlap row's fits; also a patch between two parts that `press` pairs, (pattern, pattern), on
    cylinders - a press fit modelled line to line), "overlap" for an overlap row with no fit and more
    than `overlap_volume` (m3) - smaller ones count as touching (tangent flanks read a few um3) - and
    "edge" for a touching pair with no patch or line (edges or corners only). A touching pair that
    `joined` names, (pattern, pattern, how) - riveted, bonded, welded: a joint the geometry does not
    show - also gets one "joined" contact (with "how"), which holds both parts every way."""
    names = sorted({n for r in rows for n in r["components"]})
    spec, member = _groups(groups, names)
    out = []
    for r in rows:
        if r["kind"] == "gap":
            continue
        if "patches" not in r:
            raise ValueError("contacts need neighbours(..., patches=True)")
        a, b = r["components"]
        ga, gb = member[a], member[b]
        axis = _relative_axis(spec, ga, gb)
        base = {"parts": (a, b), "groups": (ga, gb)}
        items = []
        pressed = _pair_rule([(p[0], p[1]) for p in press], a, b, member)[0] is not None
        for p in r["patches"]:
            kind = _kind(p["faces"][0], p["faces"][1], axis)
            if pressed and kind in ("journal", "pin", "cylinder"):
                kind = "fit"
            items.append(dict(base, kind=kind, faces=p["faces"], point=p["point"], depth=0.0,
                              outline=p.get("outline") or [p["point"]]))
        for p in r.get("lines", []):
            items.append(dict(base, kind="line", faces=p["faces"], point=p["point"], depth=0.0))
        for p in r.get("fits", []):
            items.append(dict(base, kind="fit", faces=p["faces"], point=p["point"], depth=p["depth"]))
        if r["kind"] == "overlap" and not r.get("fits") and r["volume"] > overlap_volume:
            items.append(dict(base, kind="overlap", faces=r["faces"], point=r["points"][0], depth=None,
                              volume=r["volume"]))
        if not items:
            items.append(dict(base, kind="edge", faces=r["faces"], point=r["points"][0], depth=0.0))
        j = _pair_rule([(x[0], x[1]) for x in joined], a, b, member)[0]
        if j is not None:
            items.append(dict(base, kind="joined", how=joined[j][2], faces=(None, None), point=r["points"][0],
                              depth=0.0, rule=j))
        out += items
    return out

# ---------------------------------------------------------------------------------------- closure


def _holds(own, other, kind, points, axis):
    """What one contact keeps the body with face `own` from doing, about axis (origin, direction):
    a set of "axial+", "axial-", "radial", "turn+", "turn-" (+ along / right-handed about the axis)
    and, for a plane, its in-plane radial direction. A plane stops motion along its outward normal; a
    cylinder parallel to the axis stops radial motion (off the axis also turning: a pin); any other
    cylinder (a cross pin) stops axial motion and turning; a fit holds everything; a line contact
    (gear mesh) passes torque both ways. A plane along the axis holds against turning the way its
    contact points (the patch outline) push into the neighbour: a flat reaching both sides of the foot
    of the axis (a square, a double flat) both ways, a key side one way."""
    o, u = axis
    if kind in ("fit", "joined"):
        return {"axial+", "axial-", "radial", "turn+", "turn-"}, None
    if kind == "line":
        return {"turn+", "turn-"}, None
    if kind in ("overlap", "edge"):
        return set(), None
    held, radial_dir = set(), None
    if own["type"] == "plane" and other["type"] == "plane":
        n = own["normal"]
        c = _dot(n, u)
        if c > PARALLEL:
            held.add("axial+")
        elif c < -PARALLEL:
            held.add("axial-")
        rad = _sub(n, _mul(u, c))
        if _norm(rad) > PARALLEL:
            radial_dir = _unit(rad)
            for point in points:
                m = _dot(_cross(_sub(point, o), n), u)
                if m > LEVER:
                    held.add("turn+")
                elif m < -LEVER:
                    held.add("turn-")
    elif own["type"] == "cylinder" and other["type"] == "cylinder":
        if abs(abs(_dot(own["axis"], u)) - 1) < PARALLEL:
            held.add("radial")
            if _off_line(own["origin"], axis) >= ON_LINE:
                held |= {"turn+", "turn-"}
        else:
            held |= {"axial+", "axial-", "turn+", "turn-"}
    elif own["type"] == "cone" and other["type"] == "cone":
        held.add("radial")
    return held, radial_dir


def _spans(dirs):
    """Unit directions in a plane positively span it: no half-plane is free of them."""
    if len(dirs) < 3:
        return False
    ref = dirs[0]
    side = _unit(_cross(_cross(ref, dirs[1]), ref)) if _norm(_cross(ref, dirs[1])) > PARALLEL else None
    if side is None:
        for d in dirs[2:]:
            if _norm(_cross(ref, d)) > PARALLEL:
                side = _unit(_cross(_cross(ref, d), ref))
                break
    if side is None:
        return False
    ang = sorted(math.atan2(_dot(d, side), _dot(d, ref)) % (2 * math.pi) for d in dirs)
    gaps = [b - a for a, b in zip(ang, ang[1:])] + [ang[0] + 2 * math.pi - ang[-1]]
    return max(gaps) < math.pi - 1e-9


def _closure(body, outside, cts, gap_rows, axis, float_):
    """Holds of a set of parts (body) against parts for which outside(name) is True, about axis."""
    held = {k: set() for k in ("axial+", "axial-", "radial", "turn+", "turn-")}
    dirs, how = [], {}
    for c in cts:
        for i in (0, 1):
            s, o = c["parts"][i], c["parts"][1 - i]
            if s not in body or not outside(o):
                continue
            h, rd = _holds(c["faces"][i] or {"type": "?"}, c["faces"][1 - i] or {"type": "?"}, c["kind"],
                           c.get("outline") or [c["point"]], axis)
            for k in h:
                held[k].add(o)
            if rd is not None:
                dirs.append(rd)
                held.setdefault("_flat", set()).add(o)
            if h & {"turn+", "turn-"}:
                how.setdefault(o, set()).add(c["kind"])
    flats = held.pop("_flat", set())
    if not held["radial"] and _spans(dirs):
        held["radial"] |= flats
    floats = {}
    for d in ("axial+", "axial-"):
        if held[d]:
            continue
        sign = 1 if d == "axial+" else -1
        near = []
        for r in gap_rows:
            facing = list(r.get("gaps", []))
            if r["kind"] == "gap":                  # the closest faces, also beyond `facing`
                facing.append({"faces": r["faces"], "distance": r["distance"]})
            for g in facing:
                for i in (0, 1):
                    s, o = r["components"][i], r["components"][1 - i]
                    f = g["faces"][i]
                    if (s in body and outside(o) and f and f["type"] == "plane"
                            and sign * _dot(f["normal"], axis[1]) > 1 - PARALLEL):
                        near.append((g["distance"], o))
        if near:
            floats[d] = min(near)
    clamped = bool(held["axial+"] and held["axial-"])
    return {"held": {k: sorted(v) for k, v in held.items()}, "float": floats, "clamped": clamped,
            "turned_by": {o: sorted(k) for o, k in sorted(how.items())}}


def _free_axial(cl, float_):
    """Axial directions a closure leaves free (no stop, or only beyond float_)."""
    out = []
    for d in ("axial+", "axial-"):
        f = cl["float"].get(d)
        if not cl["held"][d] and not (f and f[0] <= float_ + GAP_TOL):
            out.append(d)
    return out


def _captured(cl, d):
    """Text for a direction a part's own group leaves free but other groups stop."""
    by = cl.get("captured", {}).get(d)
    if not by:
        return None
    gap, names = by
    return f"captured by {', '.join(names)}, " + (f"gap {gap * 1e3:.2f} mm" if gap else "touching")


def _missing(cl, float_, need_turn=False):
    """Directions a closure leaves free (beyond float_), as text."""
    out = []
    for d in _free_axial(cl, float_):
        f = cl["float"].get(d)
        cap = _captured(cl, d)
        out.append(d + (f" ({cap})" if cap else f" (gap {f[0] * 1e3:.2f} mm to {f[1]})" if f else ""))
    if not cl["held"]["radial"] and not cl["clamped"]:
        out.append("radial")
    if need_turn and not (cl["held"]["turn+"] and cl["held"]["turn-"]):     # torque needs a positive lock
        out.append("turning")
    return out


def check(rows, groups, *, interfaces=None, press=(), joined=(), turn_lock=(), accept=(), float_=0.5e-3,
          running_gap=None, overlap_volume=1e-10):
    """Check an assembly's contacts (rows: Model.neighbours(within, patches=True)) against declared
    motion groups. Returns {"findings": [text], "accepted": [text], "contacts": [...], "groups":
    {name: closure}, "parts": {name: closure}}.

    Contacts between groups (parts that move against each other) must be running interfaces:
    `interfaces` is a list of (pattern, pattern, kinds) checked in order, the first rule matching the
    pair (either way round) decides; patterns are fnmatch on component names or "@group"; kinds from
    contacts(). Unmatched pairs fall back to ("*", "*", {"journal", "thrust", "line"}). A fit or an
    overlap between groups is always a finding.
    Each moving group must be stopped both ways along its axis and radially by the other groups; a gap
    of up to float_ (m) to a facing plane is end play (from the rows' "gaps", so also the play beside
    a contact, as of a circlip in its groove). Each part must be held the same way by its own
    group (a part with contacts on both axial sides is clamped: held radially by friction); parts
    matching `turn_lock` patterns (torque-carrying) must also be locked both ways against turning in
    their group by flats, pins, a fit or a mesh - clamping does not count.
    A fixed group without an axis, a group of one part and a group's anchor parts are not checked part
    by part. Where its own group leaves a part free along the axis, the finding says whether parts of
    other groups stop it ("captured by ..., gap ...": it cannot leave, but it would run against them
    under an axial load) or nothing does.
    joined: (pattern, pattern, how) for joints the geometry does not show (riveted, bonded, welded):
    a touching pair they name holds each other every way; a rule that names no touching pair, or a
    pair in different groups, is a finding.
    running_gap (m): report gaps under this between groups other than axial end play.
    accept: (pattern, pattern, reason) for known simplifications and design choices: an overlap or edge
    contact between those parts, or a part held only that way - the part and, for each direction it
    is not held in, a part that captures it ("*" also matches a direction nothing stops) - is listed
    under "accepted" instead of "findings"."""
    names = sorted({n for r in rows for n in r["components"]})
    spec, member = _groups(groups, names)
    cts = contacts(rows, groups, press=press, joined=joined, overlap_volume=overlap_volume)
    rules = list(interfaces or []) + [("*", "*", {"journal", "thrust", "line"})]
    findings, accepted = [], []
    gap_rows = [r for r in rows if r["kind"] == "gap"]
    facing_rows = [r for r in rows if r["kind"] == "gap" or "gaps" in r]

    def note(a, b, text):
        i, rule = _pair_rule([(x[0], x[1]) for x in accept], a, b, member)
        if rule is not None:
            accepted.append(f"{text} - {accept[i][2]}")
        else:
            findings.append(text)

    used = {c["rule"] for c in cts if c["kind"] == "joined"}
    for i, rule in enumerate(joined):
        if i not in used:
            findings.append(f"joined {rule[0]} / {rule[1]} ({rule[2]}): no touching pair")
    for c in cts:
        a, b = c["parts"]
        ga, gb = c["groups"]
        c["ok"] = True
        if c["kind"] == "joined":
            if ga != gb:
                c["ok"] = False
                findings.append(f"{a} / {b}: {c['how']} together but in different groups ({ga} / {gb})")
            continue
        if c["kind"] == "overlap":
            c["ok"] = False
            note(a, b, f"{a} / {b}: overlap {c['volume'] * 1e9:.3f} mm3 that is no fit")
            continue
        if ga == gb:
            if c["kind"] == "edge":
                c["ok"] = True
            continue
        if c["kind"] == "fit":
            c["ok"] = False
            note(a, b, f"{a} / {b}: fit between parts that move against each other ({ga} / {gb})")
            continue
        i, rule = _pair_rule(rules, a, b, member)
        if c["kind"] not in rule[2]:
            c["ok"] = False
            if c["kind"] == "edge":
                note(a, b, f"{a} / {b}: touch at edges only between {ga} and {gb}")
            else:
                note(a, b, f"{a} / {b}: {c['kind']} contact is not an allowed interface between {ga} and {gb}")

    group_out = {}
    for g, s in spec.items():
        if s["fixed"]:
            continue
        body = {n for n in names if member[n] == g}
        if not body:
            continue
        cl = _closure(body, lambda o, g=g: member[o] != g, cts, facing_rows, s["axis"], float_)
        group_out[g] = cl
        miss = _missing(cl, float_)
        if miss:
            findings.append(f"group {g}: free {', '.join(miss)}")

    part_out = {}
    size = {g: sum(member[n] == g for n in names) for g in spec}
    for n in names:
        s = spec[member[n]]
        if s["axis"] is None or size[member[n]] < 2 or any(fnmatch.fnmatchcase(n, p) for p in s["anchor"]):
            continue
        cl = _closure({n}, lambda o, n=n: o != n and member[o] == member[n], cts, facing_rows, s["axis"], float_)
        part_out[n] = cl
        free = _free_axial(cl, float_)
        if free:
            other = _closure({n}, lambda o, n=n: member[o] != member[n], cts, facing_rows, s["axis"], float_)
            cl["captured"] = {}
            for d in free:
                if other["held"][d]:
                    cl["captured"][d] = (0.0, other["held"][d])
                elif d in other["float"]:
                    cl["captured"][d] = (other["float"][d][0], [other["float"][d][1]])
        lock = any(fnmatch.fnmatchcase(n, p) for p in turn_lock)
        miss = _missing(cl, float_, need_turn=lock)
        if miss:
            text = f"{n}: not held in group {member[n]}: {', '.join(miss)}"
            # every free direction needs its own acceptance: by a capturing part, or "*" for none
            by = [cl.get("captured", {}).get(d, (None, [""]))[1] for d in free]
            if len(by) < len(miss):
                by.append([""])                     # radial or turning: nothing captures those
            hit = None
            for i, rule in enumerate(accept):
                if _match(n, rule[0], member) and all(any(_match(p, rule[1], member) for p in ps) for ps in by):
                    hit = i
                    break
            if hit is not None:
                accepted.append(f"{text} - {accept[hit][2]}")
            else:
                findings.append(text)

    if running_gap is not None:
        for r in gap_rows:
            a, b = r["components"]
            if member[a] == member[b] or r["distance"] >= running_gap:
                continue
            fa, fb = r["faces"]
            if fa and fb and fa["type"] == fb["type"] == "plane" and _dot(fa["normal"], fb["normal"]) < -1 + PARALLEL:
                continue
            findings.append(f"{a} / {b}: running gap only {r['distance'] * 1e3:.2f} mm")
    return {"findings": findings, "accepted": accepted, "contacts": cts, "groups": group_out,
            "parts": part_out, "member": member}


def _status(cl, d, float_):
    if cl["held"][d]:
        return ", ".join(cl["held"][d])
    f = cl["float"].get(d)
    if f and f[0] <= float_ + GAP_TOL:
        return f"float {f[0] * 1e3:.2f} to {f[1]}"
    cap = _captured(cl, d)
    if cap:
        return cap
    return "free" + (f" (gap {f[0] * 1e3:.2f} to {f[1]})" if f else "")


def _turn(cl):
    if cl["turned_by"]:
        return ", ".join(f"{o} ({'/'.join(k)})" for o, k in cl["turned_by"].items())
    return "clamped" if cl["clamped"] else "-"


def markdown(report, title="Assembly check", float_=0.5e-3):
    """The report of check() as Markdown tables."""
    rows = [f"# {title}", "", "## Findings", ""] + [f"- {x}" for x in report["findings"]]
    if report["accepted"]:
        rows += ["", "## Accepted", ""] + [f"- {x}" for x in report["accepted"]]
    rows += ["", "## Contacts between groups", "", "| groups | parts | kind | ok |", "| --- | --- | --- | --- |"]
    seen = set()
    for c in report["contacts"]:
        if c["groups"][0] == c["groups"][1]:
            continue
        key = (c["parts"], c["kind"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(f"| {c['groups'][0]} / {c['groups'][1]} | {c['parts'][0]} / {c['parts'][1]} | {c['kind']} | "
                    f"{'yes' if c['ok'] else '**no**'} |")
    head = "| {} | axial - | axial + | radial | turning held by |"
    rows += ["", "## Moving groups against the others", "", head.format("group"), "| --- | --- | --- | --- | --- |"]
    for g, cl in report["groups"].items():
        rows.append(f"| {g} | {_status(cl, 'axial-', float_)} | {_status(cl, 'axial+', float_)} | "
                    f"{', '.join(cl['held']['radial']) or '-'} | {_turn(cl)} |")
    rows += ["", "## Parts in their group", "", head.format("part"), "| --- | --- | --- | --- | --- |"]
    for n, cl in report["parts"].items():
        rad = ", ".join(cl["held"]["radial"]) or ("clamped" if cl["clamped"] else "-")
        rows.append(f"| {n} | {_status(cl, 'axial-', float_)} | {_status(cl, 'axial+', float_)} | {rad} | {_turn(cl)} |")
    return "\n".join(rows) + "\n"

# ---------------------------------------------------------------------------------------- motion

_SAMPLE = [(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.0), (0.0, 0.0, 0.01)]


def _points(mu, transform):
    return [tuple(mu.CreatePoint(list(p)).MultiplyTransform(transform).ArrayData) for p in _SAMPLE]


_DEFAULT_NORMALS = ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0))   # Front, Top, Right in part space


def _plane_normal(mu, component, index):
    """Assembly-space normal of a component's default plane (0 Front, 1 Top, 2 Right). The default
    planes keep their orientation whatever the template names them. Not read from
    IRefPlane.Transform: an IRefPlane of a component plane taken in assembly context crashes
    SOLIDWORKS when it is released after its part document has closed."""
    v = mu.CreateVector(list(_DEFAULT_NORMALS[index])).MultiplyTransform(component.Transform2)
    return _unit(tuple(v.ArrayData))


def _angle_about(before, after, axis):
    """Signed turn about the axis taking the before points to the after points (from the point
    farthest from the axis)."""
    o, u = axis
    best = max(range(len(before)), key=lambda i: _off_line(before[i], axis))
    v, w = _sub(before[best], o), _sub(after[best], o)
    v, w = _sub(v, _mul(u, _dot(v, u))), _sub(w, _mul(u, _dot(w, u)))
    return math.atan2(_dot(u, _cross(v, w)), _dot(v, w))


def motion_check(model, groups, driver, *, angle=math.radians(2), step=math.radians(0.5), tol=1e-6,
                 spin=()):
    """Turn the driver group about its axis with a temporary angle mate (a moved position is not
    passed on through gear mates; a driving mate is) and compare how every group moves with the
    declaration: frame parts must not move, each group must move as one rigid body - measured against
    its best-held part (a fixed component, else an anchor, else a fully constrained part) - turning
    about its axis relative to the group it rides on. Parts matching `spin` patterns (circlips, pins,
    screws, seals: turned parts mated only on their axis and a face) may also turn about one of their
    own cylinder axes; frame parts not matching them must be fully constrained. The driving mate is
    turned back and deleted.
    Returns {"turned": driver angle (rad), "groups": {name: {"turn", "ratio", "rigid", "axis", "ref"}}
    (turn relative to the group it rides on; rigid: largest deviation of a part from the group's motion,
    axis: largest deviation from a turn about the axis, m), "findings", "mate_errors", "restored"
    (largest residual after turning back, m), "driven_by"}. The document is left modified (the mate
    was added and deleted)."""
    from swpy import _host
    from swpy import swconst as c
    from swpy.assembly import _component_faces, _describe_face
    mu = _host._sw.GetMathUtility()
    comps = {x.Name2: x for x in model.components() if not x.IsSuppressed() and x.Visible}
    spec, member = _groups(groups, sorted(comps))
    if driver not in spec or spec[driver]["fixed"]:
        raise ValueError(f"driver must be a moving group, not {driver!r}")
    d_axis = spec[driver]["axis"]
    base = spec[driver]["on"]
    ref_groups = [base] if base else [g for g, s in spec.items() if s["fixed"]]
    if not ref_groups:
        raise ValueError("motion_check needs a fixed group (or the driver's 'on' group) to turn against")
    spins = {n for n in comps if any(fnmatch.fnmatchcase(n, p) for p in spin)}
    status = {n: x.GetConstrainedStatus() for n, x in comps.items()}
    findings = []
    for n, comp in comps.items():
        if spec[member[n]]["fixed"] and not comp.IsFixed() and n not in spins \
                and status[n] != c.swConstrainedStatus_e.swFullyConstrained:
            findings.append(f"{n}: frame part not fully constrained (status {status[n]})")
    axes = {}
    for n in spins:
        t, lines = comps[n].Transform2, []
        for f in _component_faces(comps[n]):
            if f.GetSurface().IsCylinder():
                d = _describe_face(f, t, mu)
                line = (d["origin"], _unit(d["axis"]))
                if not any(_same_line(line, x) for x in lines):
                    lines.append(line)
        axes[n] = lines

    def rank(n):
        x, s = comps[n], spec[member[n]]
        return (not x.IsFixed(), not any(fnmatch.fnmatchcase(n, p) for p in s["anchor"]),
                status[n] != c.swConstrainedStatus_e.swFullyConstrained, n in spins, n)
    ref = {g: min((n for n in comps if member[n] == g), key=rank) for g in spec if any(member[n] == g for n in comps)}

    def square(comp):
        planes = []
        for i, f in enumerate(model.component_planes(comp)):
            n = _plane_normal(mu, comp, i)
            if abs(_dot(n, d_axis[1])) < PARALLEL:
                planes.append((f, n))
        return planes
    drivers = sorted((n for n in comps if member[n] == driver), key=rank)
    refs = sorted((n for n in comps if member[n] in ref_groups), key=rank)
    best = None
    for dn in drivers:                          # the best-ranked pair of parts with usable planes,
        for rn in refs:                         # then the planes nearest to square
            for fd, nd in square(comps[dn]):
                for fr, nr in square(comps[rn]):
                    a = math.acos(max(-1.0, min(1.0, _dot(nd, nr))))
                    if math.radians(30) <= a <= math.radians(150) and (best is None or abs(a - math.pi / 2) < abs(best[0] - math.pi / 2)):
                        best = (a, fd, fr, dn, rn)
            if best:
                break
        if best:
            break
    if best is None:
        raise ValueError("no reference plane pair along the driver axis to drive with")
    a0, fd, fr, dn, rn = best
    before0 = {n: _points(mu, x.Transform2) for n, x in comps.items()}
    mate = model.mate(fd, fr, "angle", angle=a0)
    dim = "D1@" + mate.Name
    try:
        model.doc.EditRebuild3()
        t0 = {n: x.Transform2 for n, x in comps.items()}
        p0 = {n: _points(mu, t0[n]) for n in comps}
        jump = max(_norm(_sub(p, q)) for n in comps for p, q in zip(before0[n], p0[n]))
        if jump > tol:
            findings.append(f"adding the driving mate moved the assembly by {jump * 1e3:.4f} mm")
        sign = 1 if a0 + angle <= math.radians(175) else -1
        k = 0.0
        while k < angle - 1e-12:
            k = min(angle, k + step)
            model.dims[dim] = a0 + sign * k
            model.doc.EditRebuild3()
        mate_errors = [m.Name for m in model.mates() if m.GetErrorCode2()[0]]
        t1 = {n: x.Transform2 for n, x in comps.items()}
        p1 = {n: _points(mu, t1[n]) for n in comps}
    finally:
        try:
            while k > 1e-12:
                k = max(0.0, k - step)
                model.dims[dim] = a0 + sign * k
                model.doc.EditRebuild3()
        finally:
            model.doc.ClearSelection2(True)
            mate.Select2(False, 0)
            model.doc.Extension.DeleteSelection2(0)
            model.doc.EditRebuild3()
    back = {n: max(_norm(_sub(p, q)) for p, q in zip(before0[n], _points(mu, x.Transform2))) for n, x in comps.items()}
    worst = max(back, key=back.get)
    restored = back[worst]
    if restored > tol:
        findings.append(f"not back in place after turning back: {worst} by {restored * 1e3:.4f} mm")

    def undo(points, r):
        """Points after the drive, with part r's motion undone (seen from r)."""
        inv = t1[r].Inverse()
        return [tuple(mu.CreatePoint(list(q)).MultiplyTransform(inv).MultiplyTransform(t0[r]).ArrayData) for q in points]

    def deviation(n, before, after):
        dev = max(_norm(_sub(a, b)) for a, b in zip(after, before))
        if dev > tol and n in spins:
            for line in axes[n]:
                turn = _angle_about(before, after, line)
                dev = min(dev, max(_norm(_sub(_rotate(p, line, turn), a)) for p, a in zip(before, after)))
        return dev
    turned = _angle_about(p0[dn], p1[dn], d_axis)
    if abs(turned) < 1e-6:
        findings.append(f"driver {driver} did not turn")
    out = {}
    for g, s in spec.items():
        mem = [n for n in sorted(comps) if member[n] == g]
        if not mem:
            continue
        if s["fixed"]:
            dev = {n: deviation(n, p0[n], p1[n]) for n in mem}
            out[g] = {"moved": max(dev.values())}
            who = [n for n in mem if dev[n] > tol]
            if who:
                findings.append(f"frame group {g} moved {max(dev.values()) * 1e3:.4f} mm: {', '.join(who)}")
            continue
        r = ref[g]
        dev = {n: deviation(n, p0[n], undo(p1[n], r)) for n in mem if n != r}
        rigid = max(dev.values(), default=0.0)
        q = undo(p1[r], ref[s["on"]]) if s["on"] else p1[r]
        turn = _angle_about(p0[r], q, s["axis"])
        axis_dev = max(_norm(_sub(_rotate(p, s["axis"], turn), b)) for p, b in zip(p0[r], q))
        out[g] = {"turn": turn, "ratio": turn / turned if turned else None, "rigid": rigid, "axis": axis_dev, "ref": r}
        loose = [n for n in dev if dev[n] > tol]
        if loose:
            findings.append(f"group {g} does not move as one body: {', '.join(loose)} move against {r}")
        if axis_dev > tol:
            findings.append(f"group {g} moves other than turning about its axis (by {axis_dev * 1e3:.4f} mm)")
    return {"turned": turned, "groups": out, "findings": findings, "mate_errors": mate_errors,
            "restored": restored, "driven_by": (dn, rn)}
