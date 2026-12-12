"""13th competition, sheets 2, 3 and 5. Dimensions in mm; model coordinates match the assembly.
X = spindle axis (nose at negative X), Y = up, Z = tilt axis. Frame and housing share a datum.
Call build_frame() in a SwPy session with HERE pointing to the example directory.
"""
import math


def build_frame(numbers=(7, 11, 14, 17, 18, 25)):
    from pathlib import Path
    out = Path(HERE) / "parts"
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    scale = 0.001

    def slab(axis, lo, hi, draw, boss=False):
        # A symmetric extrude from its mid-station is independent of sketch face orientation.
        station = (lo + hi) / 2
        key = (axis, station)
        if key not in planes:
            datum = {"x": m.planes.right, "y": m.planes.top, "z": m.planes.front}[axis]
            planes[key] = m.offset_plane(datum, station * scale) if station else datum
        with m.sketch(planes[key]) as s:
            def pt(u, v):
                xyz = {"x": (station,u,v), "y": (u,station,v), "z": (u,v,station)}[axis]
                a,b,c = s.to_sketch(tuple(q * scale for q in xyz))
                if abs(c) > 1e-7:
                    raise ValueError(f"Incorrect {axis} datum for station {station}: {c}")
                return (a,b)
            draw(s, pt)
        feature = m.extrude if boss else m.cut
        return feature(s, (hi-lo)*scale, both=True)

    def circles(axis, lo, hi, centers, boss=False):
        def draw(s,p):
            for u,v,r in centers:
                s.circle(p(u,v), r*scale)
        return slab(axis,lo,hi,draw,boss)

    def box(axis,lo,hi,u0,v0,u1,v1,boss=False,radius=0):
        def draw(s,p):
            if not radius:
                s.corner_rect(p(u0,v0),p(u1,v1))
                return
            r=radius
            vertices=[(u0+r,v0),(u1-r,v0),(u1,v0+r),(u1,v1-r),
                      (u1-r,v1),(u0+r,v1),(u0,v1-r),(u0,v0+r)]
            centers=[(u1-r,v0+r),(u1-r,v1-r),(u0+r,v1-r),(u0+r,v0+r)]
            for i,c in enumerate(centers):
                a,b,e=[p(*vertices[j%8]) for j in (2*i,2*i+1,2*i+2)]
                s.line(a,b)
                o=p(*c)
                cw=(b[0]-o[0])*(e[1]-o[1])-(b[1]-o[1])*(e[0]-o[0])<0
                s.arc(o,b,e,clockwise=cw)
        return slab(axis,lo,hi,draw,boss)

    def polar(radius, angles, hole, u=0,v=0):
        return [(u+radius*math.cos(math.radians(a)),v+radius*math.sin(math.radians(a)),hole) for a in angles]

    def turned(points):
        with m.sketch(m.planes.front) as s:
            s.polyline([(r*scale,a*scale) for r,a in points])
            s.centerline((0,0),(0,0.1))
        m.revolve(s)

    for number in numbers:
        m = Model.new_part(units="mm")
        planes = {}
        if number==7:
            # Cast drum and perpendicular spindle neck.
            circles("z",-90,90,[(0,0,105)],True)
            circles("x",-117,-40,[(0,0,87.5)],True)
            # Hollow core, with the R87.5 cast lower wall and a flat roof at 64.
            def cavity(s,p):
                l,r=-44,62
                ly,ry=[-math.sqrt(87.5**2-t**2) for t in (l,r)]
                s.line(p(l,64),p(l,ly))
                s.arc(p(0,0),p(l,ly),p(r,ry))
                s.line(p(r,ry),p(r,64))
                s.line(p(r,64),p(l,64))
            slab("z",-70,70,cavity)
            # Bored seats from both sides, then cast bearing lugs and their bearing bores.
            for side in (-1,1):
                def extent(a,b):
                    return sorted((side*a,side*b))
                circles("z",*extent(80,91),[(0,0,77.5)])
                circles("z",*extent(69.5,80),[(0,0,60)])
                # Lower bearing lug extends to the curved floor.
                circles("z",*extent(44,80),[(4,-57,30)],True)
                box("z",*extent(44,80),-26,-83,34,-57,True)
                circles("z",*extent(43.8,80.1),[(4,-57,20)])
                circles("z",*extent(62,81),polar(70,[90+j*72 for j in range(5)],3.4))
            # Rear locking-pin bearing, mounted on a 15 mm inner cheek.
            circles("z",-80,-65,[(-27,0,25)],True)
            box("z",-80,-65,-46,-25,-27,25,True)
            circles("z",-81,-64,[(-27,0,15)])
            circles("z",-81,-64,polar(20,[0,90,180,270],2.5,-27,0))
            # Spindle bearings and fasteners (tap-drill diameters).
            circles("x",-118,-44,[(0,0,72.5)])
            circles("x",-118,-91,polar(79,[j*60 for j in range(6)],3.4))
            circles("x",61.9,106,[(0,0,25)])
            # Mill the input-side round bearing seat; spot face and retaining-screw holes.
            circles("x",90,106,[(0,0,45)])
            circles("x",62,70,[(0,0,45)])
            bolt_circle=polar(35,[45+j*90 for j in range(4)],4.5)
            circles("x",69.9,90.1,bolt_circle)
            circles("x",84,90.1,[(u,v,7) for u,v,r in bolt_circle])
            # Top instrument recess, mounting pattern, cable opening and drain.
            box("y",72,107,-6,-32.5,59,32.5,radius=8)
            box("y",63.9,72.1,9.5,-17,43.5,17,radius=4)
            circles("y",63.9,72.1,[(x,z,1.65) for x in (4,49) for z in (-22.5,22.5)])
            circles("y",77,106,[(0,-60,5.1),(0,60,5.1)])
            circles("y",-106,-87,[(0,0,2.5)])
            circles("y",24.9,61.1,[(79.5,0,1.5)])
            circles("y",61,91,[(79.5,0,5)])
            circles("y",72,88,[(-69,0,3.4)])
        elif number==11:
            box("y",-140,-110,-145,-115,105,115,True)
            for lo,hi in [(-115,-90),(90,115)]:
                def ear(s,p):
                    s.line(p(-105,-110),p(105,-110))
                    s.line(p(105,-110),p(105,0))
                    s.arc(p(0,0),p(105,0),p(-105,0))
                    s.line(p(-105,0),p(-105,-110))
                slab("z",lo,hi,ear,True)
            circles("z",-116,116,[(0,0,77.5)])
            # R120 relief under the housing only between the cheeks.
            circles("z",-90,90,[(0,0,120)])
            box("y",-141,-130,-70,-90,55,90,radius=8)
            for side in (-1,1):
                # Edge-entering open U-slot, one pilot and one counterbore.
                inner=-125 if side==-1 else 85
                outer=-158 if side==-1 else 118
                for rad,lo,hi in ((8,-141,-109),(16,-113,-109)):
                    def uslot(s,p):
                        s.slot(p(outer,0),p(inner,0),2*rad*scale)
                    slab("y",lo,hi,uslot)
            box("z",-116,116,76,-1,106,1)
            for lo,hi,rad in [(-30,0,4.25),(0,16,5.5),(16,110,8.5)]:
                circles("y",lo,hi,[(93,-102.5,rad),(93,102.5,rad)])
        elif number==14:
            circles("z",0,35,[(0,0,77.5)],True)
            circles("z",-0.1,24,[(0,0,65)])
            angles=[90+72*k for k in range(5)]
            tapped=[36,216]
            # Full-height bosses run into the turned rim; finish-turn the OD in one pass.
            circles("z",0,24.2,polar(70,angles+tapped,10)+[(4,-57,25)],True)
            circles("z",-0.1,35.1,[(0,0,88),(0,0,77.5)])
            circles("z",-0.1,35.1,polar(70,angles,4.25)+polar(70,tapped,3.4)+[(4,-57,15)])
            circles("z",26,35.1,polar(70,angles,7))
            circles("z",27,35.1,[(0,0,4)])
        elif number==17:
            # Spherical SR25 cap, with 8 mm blind socket and its drill point.
            tangent=-7+math.sqrt(25**2-10**2)
            with m.sketch(m.planes.front) as s:
                def p(r,y): return (r*scale,y*scale)
                vertices=[(4,0),(7.5,0),(7.5,8),(10,8),(10,tangent)]
                s.polyline([p(*v) for v in vertices],close=False)
                s.arc(p(0,-7),p(10,tangent),p(0,18))
                s.polyline([p(0,18),p(0,10.4),p(4,8),p(4,0)],close=False)
                s.centerline((0,0),(0,0.1))
            m.revolve(s)
            circles("z",-11,11,[(0,4,1.5)])
        elif number==18:
            turned([(0,0),(3.5,0),(4,0.5),(4,8),(6.5,8),(7,8.5),(7,11.5),
                    (6.5,12),(4,12),(4,49.5),(3.5,50),(0,50)])
            circles("z",-5,5,[(0,46,1.5)])
        elif number==25:
            turned([(36,0),(40,0),(40,1.8),(36,1.8)])
        else:
            raise ValueError(f"Unknown frame part {number}")
        m.doc.ForceRebuild3(False)
        errors=[(f.Name,int(f.GetErrorCode2()[0])) for f in m.features() if f.GetErrorCode2()[0]]
        bodies=m.bodies()
        if len(bodies)!=1 or errors:
            raise RuntimeError(f"Part {number}: {len(bodies)} bodies, feature errors {errors}")
        results[number]=round(m.mass["volume"]*1e9,2)
        m.save(str(out / f"{number:02}.SLDPRT"))
        m.close()
    return results
