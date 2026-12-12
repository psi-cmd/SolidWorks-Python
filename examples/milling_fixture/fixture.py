"""2022 A, sheet 3. Run in the SOLIDWORKS Host with HERE set to this folder."""
import math
import json
from pathlib import Path


def xy(x,y):
    return x*mm,y*mm


def pin(m):
    # Local X from the entry end. Detail I: 0.4 mm relief and R1 root.
    with m.sketch(m.planes.front) as s:
        run=[(0,0),(0,17.5-6*math.tan(math.radians(30))),(6,17.5),
             (70,17.5),(70,12),(69.6,12),(69.6,9.6)]
        s.polyline([xy(*p) for p in run],close=False)
        s.arc(xy(70.6,9.6),xy(69.6,9.6),xy(70.6,8.6))
        tail=[(70.6,8.6),(72.6,8.6),(73,9),(99,9),(100,8),(100,0),(0,0)]
        s.polyline([xy(*p) for p in tail],close=False)
        s.centerline(xy(-5,0),xy(105,0))
    m.revolve(s)
    m.props["配合"]="工作段 Ø35g6；安装段 Ø18r6；同轴度 Ø0.02 A"
    m.props["热处理"]="渗碳深度 0.8–1.2 mm，HRC55–60"


def plate(m):
    # Y from bottom, +Z from inner face towards the clamping nut.
    with m.sketch(m.planes.front) as s:
        s.polyline([xy(*p) for p in [(-15,0),(15,0),(26,40),(26,95),(-26,95),(-26,40)]])
    m.extrude(s,18*mm)
    for y,d in [(40,33),(57,14)]:
        with m.sketch(m.planes.front) as s:
            s.circle(xy(0,y),d*mm/2)
        m.cut(s,both=True)
    with m.sketch(m.planes.front) as s:
        s.line(xy(-6,-1),xy(-6,14))
        s.arc(xy(0,14),xy(-6,14),xy(6,14),clockwise=True)
        s.line(xy(6,14),xy(6,-1))
        s.line(xy(6,-1),xy(-6,-1))
    m.cut(s,5*mm,reverse=True)
    # Intersect the two 10-degree jaw faces, then extrude each ear symmetrically.
    t=math.tan(math.radians(10))
    drop=(20-17*t)/(1-t*t)
    for x in (-19.5,19.5):
        plane=m.offset_plane(m.planes.right,x*mm)
        with m.sketch(plane) as s:
            points=[(95,0),(95,-17),(95-drop,-17+drop*t),(75,0)]
            s.polyline([s.to_sketch((x*mm,y*mm,z*mm))[:2] for y,z in points])
        m.extrude(s,13*mm,both=True)
    m.props["热处理"]="HRC35–40，发黑"


def build(here,numbers=(2,3)):
    folder=Path(here)/"fixture"
    folder.mkdir(exist_ok=True)
    details={2:(pin,"定位销","20"),3:(plate,"压板","45")}
    audit={}
    for n in numbers:
        make,name,grade=details[n]
        m=Model.new_part(units="mm")
        try:
            make(m)
            m.props["名称"]=name
            m.props["材料"]=grade
            ok=m.doc.ForceRebuild3(False)
            bad=[f.Name for f in m.features() if f.GetErrorCode2()[0]]
            bodies=m.bodies()
            if not ok or bad or len(bodies)!=1:
                raise RuntimeError((n,ok,bad,len(bodies)))
            b=bodies[0]
            spans=[]
            for axis in [(1,0,0),(0,1,0),(0,0,1)]:
                i=axis.index(1)+1
                spans.append(round((b.GetExtremePoint(*axis)[i]-
                                    b.GetExtremePoint(*[-v for v in axis])[i])/mm,4))
            expected={2:[100,35,35],3:[52,95,35]}[n]
            if spans!=expected:
                raise RuntimeError((name,spans,expected))
            m.doc.ShowNamedView2("*Isometric",7)
            m.doc.ViewZoomtofit2()
            m.save(str(folder/f"{n}.SLDPRT"))
            m.export(str(folder/f"{n}.stp"),options={"ap":214})
            audit[n]=dict(name=name,extent_mm=spans,volume_mm3=m.mass["volume"]/mm**3,
                          bodies=len(bodies),feature_errors=bad)
        finally:
            m.close(discard=True)
    return audit

