"""A1 assembly drawing: a full section along the spindle as the main view (base down, worm below the
spindle as on the exam sheet), section B-B through the worm cut from it, the top view below the main
view (first angle) and an isometric view. Dimensions: specification (centre height), assembly (worm
centre distance and fits), mounting (slot spacing) and overall sizes, all taken from model edges."""
import json
from swpy import drawing as D

FITS = {  # chosen fits: rotating spindle in its bushing, tilting housing in the base cheeks
    "spindle": ("H7", "f6"),
    "housing": ("H7", "g6"),
}


def build_drawing(here):
    from parts_list import PARTS
    path = str(here / "indexing_head.SLDASM")
    asm = Model.open(path).activate()
    drw = asm.create_drawing("gb", views=None, units="mm")
    base = D.sheets(drw)[0]
    drw.add_sheet("装配图", (0.841, 0.594), scale=(1, 1.5), first_angle=True)
    drw.delete_sheet(base)
    drw.frame()
    uncut = ["27", "28", "04", "09", "10", "12", "16", "17", "18"]
    top = drw.add_view(path, "*Top", (0.200, 0.150))
    # Looking towards -Z from the front: base down, worm below the spindle.
    main = drw.section_view(top, ((-.180, 0, 0), (.180, 0, 0)), (.200, .430), "A", flip=True, exclude=uncut)
    side = drw.section_view(main, ((0, -.200, 0), (0, .200, 0)), (.515, .430), "B", exclude=uncut)
    iso = drw.add_view(path, "*Isometric", (0.760, 0.450), scale=(1, 3))
    # The mounting slots lie under the housing and flanges in the top view: a reference view from below.
    under = drw.add_view(path, "*Bottom", (0.490, 0.160))

    def ends(view, e):
        c = D.entity_component(e)
        cv = e.GetCurve()
        lo, hi = cv.GetEndParams()[1:3]
        return [D.to_sheet(view, cv.Evaluate2(t, 0)[:3], c) for t in (lo, hi)]

    def centre(view, e):
        return D.to_sheet(view, e.GetCurve().CircleParams[:3], D.entity_component(e))

    def lines(view, name, axis=1):
        """Straight edges of a component across `axis` (1: horizontal lines) as (level, lo, hi, edge)."""
        out = []
        for e in D.view_edges(view, name):
            if e.GetCurve().IsLine():
                p, q = ends(view, e)
                if abs(p[axis] - q[axis]) < 1e-7 and abs(p[1 - axis] - q[1 - axis]) > 1e-4:
                    out.append((p[axis], min(p[1 - axis], q[1 - axis]), max(p[1 - axis], q[1 - axis]), e))
        if not out:
            raise RuntimeError(f"no straight edge of {name} in {view.Name}")
        return out

    def circles(view, name, radius=None):
        out = [e for e in D.view_edges(view, name) if e.GetCurve().IsCircle()
               and (radius is None or abs(e.GetCurve().CircleParams[6] - radius) < 1e-6)]
        if not out:
            raise RuntimeError(f"no circle of {name} (r {radius}) in {view.Name}")
        return out

    def bore(view, name, size):
        """Two horizontal edges of a component `size` apart (model m) facing each other: a cut bore."""
        k = view.ScaleDecimal
        found = lines(view, name)
        for a in found:
            for b in found:
                if b[0] > a[0] and abs((b[0] - a[0]) / k - size) < 1e-6 and min(a[2], b[2]) > max(a[1], b[1]):
                    return a, b
        raise RuntimeError(f"no {size * 1000:g} mm bore of {name} in {view.Name}")

    def fitted(view, name, size, fit, at):
        a, b = bore(view, name, size)
        dd = drw.dimension(view, a[3], b[3], kind="vertical", at=at)
        dd.SetText(D._c.swDimensionTextParts_e.swDimensionTextPrefix, "<MOD-DIAM>")
        dd.ShowParenthesis = False
        D.tolerance(dd, "fit", hole_fit=fit[0], shaft_fit=fit[1])
        return dd

    def dim(view, a, b, kind, at):
        dd = drw.dimension(view, a, b, kind=kind, at=at)
        dd.ShowParenthesis = False
        return round(D.dimension_value(dd) * 1000, 3)

    sizes = {}
    # Main view: spindle axis from the spindle's circular edges, worm centre from its end circles.
    x0, y0, x1, y1 = main.GetOutline()
    spindle_y = centre(main, circles(main, "27-1")[0])[1]
    spindle = drw.axis_line(main, (x0 - .006, spindle_y), (x1 + .006, spindle_y))
    worm_c = centre(main, circles(main, "12-1")[0])
    drw.axis_line(main, (worm_c[0] - .016, worm_c[1]), (worm_c[0] + .016, worm_c[1]))
    drw.axis_line(main, (worm_c[0], worm_c[1] - .016), (worm_c[0], worm_c[1] + .016))
    bottom = min(lines(main, "11-1"), key=lambda l: l[0])[3]
    top_edge = max(lines(main, "07-1"), key=lambda l: l[0])[3]
    sizes["centre_height"] = dim(main, spindle, bottom, "vertical", (x0 - .036, (y0 + spindle_y) / 2))
    sizes["height"] = dim(main, bottom, top_edge, "vertical", (x0 - .048, (y0 + y1) / 2))
    sizes["worm_centre"] = dim(main, spindle, circles(main, "12-1")[0], "vertical",
                               (x1 + .052, (spindle_y + worm_c[1]) / 2))
    sizes["spindle_fit"] = D.dimension_value(fitted(main, "06-1", .040, FITS["spindle"],
                                                    (x1 + .036, spindle_y + .02))) * 1000
    # Section B-B: spindle and worm axes, the housing's trunnion fit in the base cheeks.
    bx0, by0, bx1, by1 = side.GetOutline()
    shaft_c = centre(side, circles(side, "27-1")[0])
    drw.axis_line(side, (shaft_c[0], by0 + .03), (shaft_c[0], by1 + .006))
    worm_y = centre(side, circles(side, "12-1")[0])[1]
    drw.axis_line(side, (bx0 - .006, worm_y), (bx1 + .02, worm_y))
    drw.axis_line(side, (bx0 - .006, shaft_c[1]), (bx1 + .006, shaft_c[1]))
    sizes["housing_fit"] = D.dimension_value(fitted(side, "11-1", .155, FITS["housing"],
                                                    (bx1 + .02, shaft_c[1] - .02))) * 1000
    # Top view: overall length and width of the base, and the spacing of its mounting slots.
    tx0, ty0, tx1, ty1 = top.GetOutline()
    across = lines(top, "11-1", axis=0)
    along = lines(top, "11-1", axis=1)
    left, right = min(across, key=lambda l: (round(l[0], 6), -(l[2] - l[1]))), max(across, key=lambda l: (round(l[0], 6), l[2] - l[1]))
    low, high = min(along, key=lambda l: (round(l[0], 6), -(l[2] - l[1]))), max(along, key=lambda l: (round(l[0], 6), l[2] - l[1]))
    sizes["length"] = dim(top, left[3], right[3], "horizontal", ((tx0 + tx1) / 2, ty1 + .012))
    sizes["width"] = dim(top, low[3], high[3], "vertical", (tx0 - .025, (ty0 + ty1) / 2))
    # View C from below: the two U-slots for the mounting bolts, their spacing and width.
    ux0, uy0, ux1, uy1 = under.GetOutline()
    slots = sorted(circles(under, "11-1", .008), key=lambda e: centre(under, e)[0])
    sizes["slot_spacing"] = dim(under, slots[0], slots[-1], "horizontal", ((ux0 + ux1) / 2, uy1 + .012))
    sx, sy = centre(under, slots[-1])
    slot = drw.dimension(under, slots[-1], kind="radius", at=(sx + .018, sy - .022))
    slot.SetText(D._c.swDimensionTextParts_e.swDimensionTextPrefix, "2×R")
    slot.ShowParenthesis = False
    sizes["slot_radius"] = round(D.dimension_value(slot) * 1000, 3)
    drw.note("C", ((ux0 + ux1) / 2, uy1 + .030))
    drw.view_arrow((x0 + .05, y0 - .004), "C", direction=(0, 1))
    # One number per part family across both sections, then the top view for what they hide.
    seen = set()
    for view in (main, side, top):
        def num(name):
            n = int(name.split("/")[-1].split("-")[0])
            if n not in PARTS or n in seen:
                return None
            seen.add(n)
            return str(n)
        drw.balloons(view, layout="sides", style="underline", numbers=num, gap=.012, pitch=.006)
    right = .646
    rows = [[str(n), name, str(q), material or "—", standard] for n, (name, q, material, standard)
            in reversed(list(PARTS.items()))]
    rows.append(["序号", "名称", "数量", "材料", "标准"])
    drw.table(rows, (right, .057 + .0065 * len(rows)), widths=[.012, .062, .014, .027, .070],
              row_height=.0065, text_height=.0035, border="thick")
    drw.table([["电感分度头", "装配图"], ["第十三届全国成图大赛", "机械类"], ["图号  FD-00", "比例  1:1.5"]],
              (right, .057), widths=[.113, .072], row_height=.0155, text_height=.004, border="thick")
    drw.requirements(["转动蜗杆 12，蜗轮 1 通过平键 28 带动主轴 27 转动。",
                      "齿圈 23 固定，齿轮 20 随主轴转动。内外齿间应保留感应间隙。"],
                     (.665, .330))
    drw.doc.ForceRebuild3(False)
    drw.save(str(here / "indexing_head.SLDDRW"))
    drw.export(str(here / "indexing_head.pdf"))
    bounds = {tag: list(view.GetOutline()) for tag, view in
              (("top", top), ("iso", iso), ("section-a", main), ("section-b", side), ("bottom", under))}
    (here / "views").mkdir(exist_ok=True)
    (here / "views" / "drawing_views.json").write_text(json.dumps(bounds), encoding="utf-8")
    drw.close(discard=True)
    asm.close(discard=True)
    return {"dimensions_mm": sizes, "balloons": sorted(seen), "views": bounds}
