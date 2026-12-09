# 12th "Gaojiao Cup" planetary gearbox: assembly drawing (question 1, part 3; drawing page 1, box 2).
# A2, 1:1, GB frame with a binding edge and a title block of our own (no SOLIDWORKS sheet format: the
# installed 'a2 - gb' format has an English title block). Main view: full section A-A through the axis
# (shafts, pins and fasteners uncut, GB/T 4458.6) over the left of the sheet. The top view is moved to
# the upper right, out of its projection place, so it is a reference view "B" with the viewing arrow
# above the main view (GB/T 4458.1). Balloons carry the numbers of table 1; the parts list (明细栏)
# sits on the title block, numbered upwards, header at the bottom (GB/T 10609.2).
import math
import os
from swpy import drawing as D, swconst as C

HERE = r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\competition"
ASM = os.path.join(HERE, "gearbox.SLDASM")
OUT = os.path.join(HERE, "gearbox_drawing")
MM = 1e-3

# Table 1 of the paper: number, code, name, quantity, material, mass (g).
PARTS = [
    (1, "XYJJSQ-01", "减速器箱体", 1, "ABS", "64"),
    (2, "XYJJSQ-02", "上端盖", 1, "ABS", "68"),
    (3, "XYJJSQ-03", "行星轮轴架", 1, "ZL102", "111"),
    (4, "XYJJSQ-04", "轴套", 4, "ZQSn5-5-5", "14"),
    (5, "XYJJSQ-05", "输出轴", 1, "45", "89"),
    (6, "", "骨架式油封", 1, "耐油橡胶", "1"),
    (7, "", "轴用挡圈 12", 4, "65Mn", "0.52"),
    (8, "", "密封圈", 1, "耐油橡胶", "5"),
    (9, "XYJJSQ-06", "行星齿轮 z=20", 4, "尼龙", "5.23"),
    (10, "GB/T 119.1", "行星轮轴", 4, "35", "4"),
    (11, "XYJJSQ-07", "内齿轮 z=64", 1, "尼龙", "24.113"),
    (12, "XYJJSQ-08", "行星轮支架", 1, "PVC", "58"),
    (13, "XYJJSQ-09", "主动齿轮 z=24", 1, "尼龙", "8.556"),
    (14, "XYJJSQ-10", "输入轴", 1, "45", "68"),
    (15, "XYJJSQ-11", "皮带轮", 1, "PVC", "73"),
    (16, "GB/T 97.1", "垫圈 8", 1, "Q235", "1"),
    (17, "GB/T 6170", "螺母 M8", 1, "35", "4"),
    (18, "GB/T 845", "螺钉 ST3.5X12", 4, "35", "1.19"),
]


def number(name):
    """Table-1 number of a component file name: 'housing' is part 1, the others start with it."""
    return "1" if name == "housing" else str(int(name[:2]))


# Shafts, pins and standard parts cut along their axis are drawn uncut.
UNCUT = ["05_output_shaft", "10_planet_shaft", "14_input_shaft", "16_washer_8", "17_nut_M8",
         "18_screw_ST3_5x12"]

asm = Model.open(ASM)
drw = asm.create_drawing("gb", views=None, units="mm")
first = D.sheets(drw)[0]
drw.add_sheet("装配图", (0.594, 0.42), scale=(1, 1), first_angle=True)
drw.delete_sheet(first)
X0, Y0, X1, Y1 = drw.frame()                       # 25 / 10 mm margins: frame 25..584 x 10..410
# GB balloons end in a dot on the part, also where SOLIDWORKS attaches them to an edge.
drw.doc.SetUserPreferenceIntegerValue(C.swUserPreferenceIntegerValue_e.swDetailingArrowStyleForEdgeVertexAttachment,
                                      C.swArrowStyle_e.swDOT_ARROWHEAD)

# Right column, 180 mm wide (title block width): parts list on the title block; the top view above it.
TB_W, TB_H, ROW = 180 * MM, 56 * MM, 7 * MM
RIGHT = X1 - TB_W
top = drw.add_view(ASM, "*Top", (0.44, 0.30))           # upper right, above the parts list
sec = drw.section_view(top, ((-0.1, 0, 0), (0.1, 0, 0)), (0.2, 0.2), "A", exclude=UNCUT)
drw.place_view(sec, (0.175, 0.225))
balloons = drw.balloons(sec, layout="sides", style="underline", numbers=number)


def ends(view):
    """The top-most and bottom-most edges that show as horizontal lines in the view (straight edges,
    and circles seen edge-on, such as a shaft's end face)."""
    flat = []
    for e in D.view_edges(view):
        c = e.GetCurve()
        lo, hi = c.GetEndParams()[1:3]
        if c.IsCircle() and abs(hi - lo) < 1e-9:
            lo, hi = 0.0, 2 * math.pi
        comp = D.entity_component(e)
        pts = [D.to_sheet(view, c.Evaluate2(lo + (hi - lo) * i / 8, 0)[:3], comp) for i in range(9)]
        ys, xs = [q[1] for q in pts], [q[0] for q in pts]
        if max(ys) - min(ys) < 1e-6 and max(xs) - min(xs) > 1e-4:
            flat.append((ys[0], e))
    return max(flat, key=lambda p: p[0])[1], min(flat, key=lambda p: p[0])[1]


hi, lo = ends(sec)
x0, y0, x1, y1 = sec.GetOutline()
height = drw.dimension(sec, hi, lo, kind="vertical", at=(x0 - 0.035, (y0 + y1) / 2))
circles = [e for e in D.view_edges(top) if e.GetCurve().IsCircle()]
rim = max(circles, key=lambda e: e.GetCurve().CircleParams[6])
diameter = drw.dimension(top, rim, kind="diameter")
for d in (height, diameter):
    d.ShowParenthesis = False          # overall sizes of an assembly drawing, not reference values

# Reference view B: its letter above it, the viewing arrow with the letter above the main view.
tx0, ty0, tx1, ty1 = top.GetOutline()
drw.note("B", ((tx0 + tx1) / 2 - 2 * MM, ty1 + 8 * MM))
# Arrow 12 mm above the output shaft's end, beside the axis, looking down.
end_x, end_y = D._entity_point(sec, hi)
drw.view_arrow((end_x + 25 * MM, end_y + 4 * MM), "B")

drw.requirements(["行星轮组件装配完成后，将行星轮轴架和行星轮支架铆接在一起。",
                  "减速箱装配完成后，转动灵活，不能出现卡阻、爬行现象。",
                  "检验合格后，减速箱内部加注润滑脂。"], (X0 + 10 * MM, Y0 + 45 * MM))

# Parts list: header at the bottom, numbered upwards, on top of the title block.
rows = [[str(n), code, name, str(q), mat, mass, ""] for n, code, name, q, mat, mass in reversed(PARTS)]
rows.append(["序号", "代号", "名称", "数量", "材料", "质量(g)", "备注"])
parts_list = drw.table(rows, (RIGHT, Y0 + TB_H + ROW * len(rows)),
                       widths=[w * MM for w in (10, 38, 44, 10, 36, 22, 20)], row_height=ROW, text_height=3.5 * MM,
                       border="thick")

# Title block, 180 x 56 (layout after GB/T 10609.1, simplified as in the competition papers):
# name and drawing number in the top rows, the exam number in the bottom-right corner.
title = drw.table([
    ["洗衣机减速器", "", "", "比例", "1:1", "XYJJSQ-00", ""],
    ["", "", "", "件数", "1", "", ""],
    ["制图", "", "", "材料", "", "", ""],
    ["审核", "", "", "质量", "", "考号：", ""],
], (RIGHT, Y0 + TB_H), widths=[w * MM for w in (15, 35, 25, 15, 25, 30, 35)], row_height=14 * MM,
    text_height=3.5 * MM, merge=[(0, 0, 1, 2), (0, 5, 1, 6), (2, 5, 2, 6), (3, 5, 3, 6)],
    border="thick")

drw.doc.ForceRebuild3(False)
D.save(drw, OUT + ".SLDDRW")
D.export(drw, OUT + ".pdf")
