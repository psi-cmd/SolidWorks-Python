"""第十五届全国成图大赛机械类 A 卷，第 2 题。所有模型尺寸单位均为 mm。

运行本文件生成 1、2 及保留原始实体名称的装配 STEP。脚本依赖 CadQuery 和 SciPy。
图纸主视图使用 x,z；俯视图中的深度 d 从纸面上方向下增加，故世界 y=92-d。
"""
import json
from math import radians, sqrt, tan
from pathlib import Path

import cadquery as cq
import numpy as np
from OCP.BRepLib import BRepLib
from scipy.optimize import linprog

OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 92., 110.
LENGTH = 72. + 50. / tan(radians(42))


def xyz(x, d, z):
    return (x, WIDTH - d, z)


def face(points):
    wire = cq.Wire.makePolygon([cq.Vector(*p) for p in points], close=True)
    return cq.Face.makeFromWires(wire)


def slab(first, last):
    """Join matching vertices with planar faces, preserving straight drawing edges."""
    count = len(first)
    sides = [face([first[i], first[(i+1)%count], last[(i+1)%count], last[i]])
             for i in range(count)]
    solid = cq.Solid.makeSolid(cq.Shell.makeShell([face(first[::-1]), face(last), *sides]))
    BRepLib.OrientClosedSolid_s(solid.wrapped)
    assert solid.isValid() and solid.Volume() > 0
    return solid


def build():
    # Below z=40 the front 68 mm contain two levels 6 mm apart joined by
    # a 30-degree ramp; its leading edge moves from d=68.3 to d=54.
    def base_profile(x):
        f = min(x/40, 1.)
        low = 16 + 18*f
        start = 24 + 44.3 - 14.3*f
        end = start + 6/tan(radians(30))
        return [xyz(x,d,z) for d,z in [(0,0),(92,0),(92,low+6),
                (end,low+6),(start,low),(24,low),(24,40),(0,40)]]

    base = slab(base_profile(0),base_profile(40)).fuse(slab(base_profile(40),base_profile(72)))
    # The web is 92-68 = 24 deep. Its two sides are the 35 and 132 degree lines.
    left90 = 50*tan(radians(35))
    web = [(0,40),(72,40),(LENGTH,90),(left90,90)]
    stem = slab([xyz(x,0,z) for x,z in web],[xyz(x,24,z) for x,z in web])

    def cap_profile(z):
        left = (z-40)*tan(radians(35))
        s = (z-90)/20
        diagonal = (40-12*s)/sqrt(2)
        end = 60-(z-90)/tan(radians(60))
        return [xyz(x,d,z) for x,d in [(left,0),(LENGTH,0),(LENGTH,end),
                                        (left+diagonal,end),(left,end-diagonal)]]

    cap = slab(cap_profile(90),cap_profile(110))
    # The final 10 mm on the right retain the full 60 mm depth above the bevel.
    wedge = [(60,90),(60,110),(60-20/tan(radians(60)),110)]
    tab = slab([xyz(LENGTH-10,d,z) for d,z in wedge], [xyz(LENGTH,d,z) for d,z in wedge])
    a = base.fuse(stem,cap,tab).clean().Solids()[0]
    box = cq.Solid.makeBox(LENGTH,WIDTH,HEIGHT)
    b = box.cut(a).clean().Solids()[0]
    assert all(p.isValid() for p in (a,b))
    return a,b,box


def release_test(a):
    """A rigid B can start moving only if its normal speed at every contact is >=0.
    On a planar face this speed is affine, so checking its boundary vertices suffices.
    Maximize each signed twist coordinate under these inequalities; a zero bounded
    feasible cone excludes translation, rotation and simultaneous screw motion.
    """
    row = []
    limits = np.array([LENGTH, WIDTH, HEIGHT])
    origin = limits/2
    scale = max(limits)
    for f in a.Faces():
        pts = np.array([v.Center().toTuple() for v in f.Vertices()])
        if any(np.all(abs(pts[:,i]-v)<1e-7) for i in range(3) for v in (0,limits[i])):
            continue
        n = np.array(f.normalAt().toTuple())
        for pt in pts:
            row.append(np.r_[n, np.cross((pt-origin)/scale,n)])
    W = np.array(row)
    max_motion = []
    for axis in np.eye(6):
        scores=[]
        for direction in [-axis,axis]:
            result = linprog(direction,A_ub=-W,b_ub=np.zeros(len(W)),bounds=[(-1,1)]*6,
                             method="highs")
            assert result.success
            scores.append(max(0., -result.fun))
        max_motion.append(max(scores))
    return {"contact_vertex_constraints":len(row),"max_normalized_twist":max_motion,
            "rigidly_locked":max(max_motion)<1e-7}


def main():
    a,b,box = build()
    for name,solid in [("1",a),("2",b)]:
        cq.exporters.export(solid,str(OUT/(name+".stp")),exportType="STEP")
    assembly = cq.Assembly(name="12")
    assembly.add(a,name="1",color=cq.Color(.27,.48,.67))
    assembly.add(b,name="2",color=cq.Color(.90,.66,.34))
    assembly.export(str(OUT/"12.stp"),exportType="STEP")
    two = cq.importers.importStep(str(OUT/"12.stp")).val().Solids()
    assert len(two)==2 and all(s.isValid() for s in two)
    volumes=sorted(s.Volume() for s in two)
    assert all(abs(v-w)<1e-4 for v,w in zip(volumes, sorted([a.Volume(),b.Volume()])))
    excess=two[0].fuse(two[1]).cut(box).Volume()
    void=box.cut(two[0],two[1]).Volume()
    overlap=two[0].intersect(two[1]).Volume()
    assert max(excess,void,overlap)<1e-4
    result=dict(X_mm=LENGTH,width_mm=WIDTH,height_mm=HEIGHT,A_mm3=a.Volume(),B_mm3=b.Volume(),
                box_mm3=box.Volume(),STEP_solid_count=len(two),overlap_mm3=overlap,
                void_mm3=void,excess_mm3=excess,release=release_test(a))
    (OUT/"verification.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
