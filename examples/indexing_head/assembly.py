"""Assembly datum is the intersection of the spindle axis (X) and the tilt axis (Z).
The fixed base supports the clamped housing. Two revolute joints and a native
gear mate drive the spindle from the worm. Axial stations are in millimetres.
"""
import math
from System import Array, Double


def build_assembly():
    from parts_list import PARTS
    asm = Model.new_assembly(units="mm")
    here = HERE / "parts"
    I = (1,0,0, 0,1,0, 0,0,1)
    # Local X,Y,Z directions expressed in assembly coordinates.
    Xp = (0,0,-1, 0,1,0, 1,0,0)
    Xm = (0,0,1, 0,1,0, -1,0,0)
    Zm = (-1,0,0, 0,1,0, 0,0,-1)
    YtoZ = (1,0,0, 0,0,1, 0,-1,0)
    YtoX = (0,0,1, 1,0,0, 0,1,0)
    components = {}

    def add(n, pos=(0,0,0), rotation=I, parent=None):
        c=asm.add_component(str(here/f"{n:02}.SLDPRT"))
        values=list(rotation)+[v*mm for v in pos]+[1,0,0,0]
        native=asm.doc.as_("IAssemblyDoc")
        if c.IsFixed():
            c.Select4(False,None,False)
            native.UnfixComponent()
            asm.doc.ClearSelection2(True)
        asm.transform_component(c,sw.GetMathUtility().CreateTransform(Array[Double](values)))
        if parent is None:
            c.Select4(False,None,False)
            native.FixComponent()
            asm.doc.ClearSelection2(True)
        elif parent:
            asm.mate(c,parent,"lock")
        components.setdefault(n,[]).append(c)
        return c

    def faces(c):
        raw=c.GetBodies3(0,None)
        bodies=raw[0] if isinstance(raw,tuple) else raw
        return [f for b in bodies for f in b.GetFaces()]

    def cylinder(c,r):
        return max((f for f in faces(c) if f.GetSurface().IsCylinder()
                    and abs(f.GetSurface().CylinderParams[6]/mm-r)<1e-5
                    and abs(f.GetSurface().CylinderParams[5])>.999),key=lambda f:f.GetArea())

    def end(c,z):
        return max((f for f in faces(c) if f.GetSurface().IsPlane() and
                    abs(f.GetBox()[2]/mm-z)<1e-4 and abs(f.GetBox()[5]/mm-z)<1e-4),
                   key=lambda f:f.GetArea())

    base=add(11)
    case=add(7,parent=base)
    rear=add(8,(0,0,-115),I,case)
    front=add(14,(0,0,80),I,case)
    cone=add(26,(-135,0,0),(0,1,0, 0,0,1, 1,0,0),case)
    ring=add(23,(-94,0,0),Xp,case)
    add(24,(-99,0,0),Xp,cone)
    add(25,(-99,0,0),YtoX,cone)
    bearing=add(6,(62,0,0),Xp,case)
    thrust=add(5,(54,0,0),Xp,bearing)
    shaft=add(27,(-154,0,0),Xp,False)
    asm.mate(cylinder(shaft,20),cylinder(bearing,20),"concentric")
    asm.mate(end(shaft,208),end(thrust,0),"coincident")
    for n,x,orient in [(22,-94,Xp),(20,-94,Xp),(21,-74,Xp),(20,-64,Xp),
                       (19,-44,Xp),(1,-37,Xp),(2,13,Xp),(3,15,Xp),(2,39,Xm),(4,39,Xp)]:
        add(n,(x,0,0),orient,shaft)
    add(28,(-27,-26,0),Xp,shaft)
    sleeve=add(13,(4,-57,-60),I,case)
    phase=math.radians(-47)
    orientation=(math.cos(phase),math.sin(phase),0,-math.sin(phase),math.cos(phase),0,0,0,1)
    worm=add(12,(0,-57,-68),orientation,False)
    asm.mate(cylinder(worm,7.5),cylinder(sleeve,7.5),"concentric")
    asm.mate(end(worm,8),end(sleeve,0),"coincident")
    asm.mate(cylinder(worm,7.5),cylinder(shaft,20),"gear",ratio=(1,60))
    add(16,(0,-57,140),I,worm)
    a=math.atan2(57,-4)
    arm=add(15,(4,-57,115),(math.cos(a),math.sin(a),0,-math.sin(a),math.cos(a),0,0,0,1),sleeve)
    pin_center=(0,0)
    pin=add(18,(*pin_center,112),YtoZ,arm)
    add(17,(*pin_center,154),YtoZ,pin)
    for k in range(5):
        a=math.radians(90+72*k)
        x,y=70*math.cos(a),70*math.sin(a)
        add(9,(x,y,106),Zm,front)
        add(9,(x,y,-106),I,rear)
    for k in range(6):
        a=k*math.pi/3
        add(10,(-126,79*math.cos(a),79*math.sin(a)),Xp,cone)
    for k in range(4):
        a=math.radians(45+90*k)
        add(10,(84,35*math.sin(a),-35*math.cos(a)),Xm,bearing)
    counts={n:len(v) for n,v in components.items()}
    if counts!={n:row[1] for n,row in PARTS.items()}:
        raise RuntimeError(counts)
    asm.doc.ForceRebuild3(False)
    asm.doc.ShowNamedView2("*Isometric",7)
    asm.doc.ViewZoomtofit2()
    asm.save(str(HERE/"indexing_head.SLDASM"))
    return asm
