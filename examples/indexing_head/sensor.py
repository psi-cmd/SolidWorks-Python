"""Sheet 8 inductive sensor and standard fasteners. All dimensions in mm.
Local +Z is axial. Screw z=0 is the underside of its head, shank toward +Z.
Tooth flanks use interpolated involutes, with pitch and tip diameters per sheet 8.
"""
import math
from pathlib import Path


def build_sensor(numbers=(4, 9, 10, 16, 20, 21, 23, 24, 26)):
    folder = HERE / "parts"
    folder.mkdir(exist_ok=True)
    for n in numbers:
        m = Model.new_part(units="mm")

        def turn(rz):
            with m.sketch(m.planes.right) as s:
                points = [s.to_sketch((0, r*mm, z*mm))[:2] for r, z in rz]
                s.polyline(points)
                s.centerline(s.to_sketch((0, 0, 0))[:2], s.to_sketch((0, 0, .1))[:2])
            return m.revolve(s)

        def plane(z):
            return m.planes.front if z == 0 else m.offset_plane(m.planes.front, z*mm)

        def circles(z, xy, diameter, depth=None):
            with m.sketch(plane(z)) as s:
                for x, y in xy:
                    s.circle((x*mm, y*mm), diameter*mm/2)
            return m.cut(s, depth*mm if depth else None)

        def slots(od, width, depth):
            with m.sketch(m.planes.front) as s:
                for k in range(4):
                    a=k*math.pi/2
                    pts=[(x*math.cos(a)-y*math.sin(a),x*math.sin(a)+y*math.cos(a))
                         for x,y in [(od/2-depth,-width/2),(od/2+1,-width/2),
                                     (od/2+1,width/2),(od/2-depth,width/2)]]
                    s.polyline([(x*mm,y*mm) for x,y in pts])
            m.cut(s)

        def teeth(count, internal):
            pitch=count/2
            base=pitch*math.cos(math.radians(20))
            low, high = (60,62.25) if internal else (57.75,60)
            inv=lambda r: math.sqrt((r/base)**2-1)-math.acos(base/r)
            # angular half-width of the material removed, increasing toward the OD
            def point(r, sign):
                angle=sign*(math.pi/(2*count)+inv(r)-inv(pitch))
                return (r*math.cos(angle)*mm,r*math.sin(angle)*mm)
            # Internal tooth gaps narrow toward their root.
            def flank(r, sign):
                if not internal:
                    return point(r,sign)
                angle=sign*(math.pi/(2*count)-inv(r)+inv(pitch))
                return (r*math.cos(angle)*mm,r*math.sin(angle)*mm)
            start=low-.25 if internal else low
            end=high if internal else high+.25
            with m.sketch(m.planes.front) as s:
                radii=[start+(end-start)*i/5 for i in range(6)]
                for sign in [-1,1]:
                    s.spline([flank(r,sign) for r in radii])
                s.arc((0,0),flank(end,-1),flank(end,1))
                s.arc((0,0),flank(start,-1),flank(start,1))
            gap=m.cut(s)
            axis=m.reference_axis([m.planes.top,m.planes.right])
            m.circular_pattern([gap],axis,count,geometry=True)

        if n in (4,16):
            d,od,t,b,h=(52,78,12,8,3.5) if n==4 else (14,28,8,4,2)
            turn([(d/2,0),(od/2-1,0),(od/2,1),(od/2,t-1),(od/2-1,t),(d/2,t)])
            slots(od,b,h)
        elif n in (9,10):
            length=35 if n==9 else 25
            turn([(0,-8),(5.9,-8),(6.5,-7.4),(6.5,0),(4,0),(4,length-.6),(3.4,length),(0,length)])
            with m.sketch(plane(-8)) as s:
                s.polygon((0,0),(3.464101615*mm,0),6)
            m.cut(s,4*mm)
        elif n==20:
            # The two basic tip diameters are both 120. Give the rotor a
            # 0.025 mm radial operating clearance for the noncontact sensor.
            tip=59.975
            turn([(38.5,0),(tip,0),(tip,5),(45,5),(45,15),(tip,15),(tip,20),
                  (38.5,20),(37.5,19),(37.5,1)])
            teeth(118,False)
            # The two axial wiring holes cross the first flange.
            circles(0,[(0,47),(0,-47)],3,5)
        elif n==21:
            turn([(37.5,0),(45,0),(45,10),(37.5,10)])
            with m.sketch(m.planes.top) as s:
                s.circle(s.to_sketch((0,0,.005))[:2],3*mm)
            m.cut(s,46*mm)
        elif n==23:
            turn([(60,0),(71.5,0),(72.5,1),(72.5,49),(71.5,50),(60,50)])
            teeth(122,True)
        elif n==24:
            turn([(44,0),(52.5,0),(49.5,3),(40,3),(40,4),(36,4),(36,1.5),(43,1.5)])
        elif n==26:
            rsmall=37.5
            rlarge=rsmall+36*math.tan(math.radians(10))
            turn([(rlarge,0),(51.5,0),(51.5,5),(60.5,5),(60.5,0),(86.5,0),
                  (87.5,1),(87.5,17),(86.5,18),(72.5,18),(72.5,27),(71.5,28),
                  (50,28),(50,35),(49,36),(rsmall,36)])
            holes=[(79*math.cos(k*math.pi/3),79*math.sin(k*math.pi/3)) for k in range(6)]
            circles(0,holes,8.5)
            circles(0,holes,14,9)
            # Two annular oil grooves on the taper and feed drilling at the top.
            for z in (6,30):
                r=rlarge-z*math.tan(math.radians(10))
                with m.sketch(m.planes.right) as s:
                    s.circle(s.to_sketch((0,r*mm,z*mm))[:2],2*mm)
                    s.centerline(s.to_sketch((0,0,0))[:2],s.to_sketch((0,0,.1))[:2])
                m.revolve(s,cut=True)
            with m.sketch(m.offset_plane(m.planes.top,87.5*mm)) as s:
                s.circle(s.to_sketch((0,87.5*mm,9*mm))[:2],5*mm)
            m.cut(s,12*mm)
            with m.sketch(m.offset_plane(m.planes.top,87.5*mm)) as s:
                s.circle(s.to_sketch((0,87.5*mm,9*mm))[:2],1.5*mm)
            m.cut(s,51*mm)
        else:
            raise ValueError(n)
        if not m.doc.ForceRebuild3(False) or len(m.bodies())!=1:
            raise RuntimeError(f"part {n} failed rebuild or single body check")
        m.save(str(folder/f"{n:02}.SLDPRT"))
        m.close()
