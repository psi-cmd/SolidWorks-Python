"""Indexing-head transmission, competition sheets 4, 6, 7 (millimetres).

Run with the Host SolidWorks Python globals and HERE pointing at this example.
Axial parts use +Z from the left face of their dimensioned section.
"""
from math import asin, atan, cos, pi, radians, sin, sqrt, tan


def build_transmission(only=None):
    folder = HERE / "parts"
    folder.mkdir(exist_ok=True)
    report = {}

    def xy(x, y):
        return x * mm, y * mm

    def q(sk, x, y, z):
        return sk.to_sketch((x * mm, y * mm, z * mm))[:2]

    def turn(m, profile):
        # (axial station, radius), axis on the Top plane.
        with m.sketch(m.planes.top) as sk:
            sk.polyline([q(sk, r, 0, z) for z, r in profile])
            sk.centerline(q(sk, 0, 0, 0), q(sk, 0, 0, 300))
        return m.revolve(sk)

    def plane(m, z):
        return m.offset_plane(m.planes.front, z * mm) if z else m.planes.front

    def ring(m, z, height, outside, inside=0, center=(0, 0)):
        with m.sketch(plane(m, z)) as sk:
            sk.circle(xy(*center), outside/2 * mm)
            if inside:
                sk.circle(xy(*center), inside/2 * mm)
        return m.extrude(sk, height * mm)

    def circles(m, z, specs, depth=None, backwards=False):
        with m.sketch(plane(m, z)) as sk:
            for x, y, dia in specs:
                sk.circle(xy(x, y), dia / 2 * mm)
        # A blind cut from a front datum defaults to -Z.
        return m.cut(sk, None if depth is None else depth * mm, reverse=not backwards)

    def polar(radius, degrees, dia):
        a = radians(degrees)
        return radius*cos(a), radius*sin(a), dia

    def trans_hole(m, x, y, z, diameter, side="right", depth=None, reverse=None):
        datum = m.planes.right if side == "right" else m.planes.top
        with m.sketch(datum) as sk:
            sk.circle(q(sk, x, y, z), diameter / 2 * mm)
        if depth is None:
            return m.cut(sk, both=True)
        return m.cut(sk, depth * mm, reverse=reverse)

    def pin_slots(m, z, radius, depth, width, count, length):
        with m.sketch(plane(m, z)) as sk:
            for i in range(count):
                a = i*2*pi/count
                points = [(r*cos(a)-t*sin(a), r*sin(a)+t*cos(a))
                          for r,t in [(radius-depth,-width/2),(radius+1,-width/2),
                                      (radius+1,width/2),(radius-depth,width/2)]]
                sk.polyline([xy(*p) for p in points])
        m.cut(sk, length*mm, reverse=True)

    def wanted(number):
        return only is None or number in only

    def finish(m, number, name, material):
        m.doc.ForceRebuild3(False)
        failed = [(f.Name, f.GetErrorCode2()[0]) for f in m.features() if f.GetErrorCode2()[0]]
        if failed or len(m.bodies()) != 1:
            raise RuntimeError(f"part {number:02}: {failed}, {len(m.bodies())} bodies")
        manager = m.doc.Extension.get_CustomPropertyManager("")
        for key, value in [("名称",name),("材料",material),("序号",str(number))]:
            manager.Add3(key,30,value,2)
        report[number] = dict(name=name, volume_mm3=m.mass["volume"]/mm**3)
        m.save(str(folder / f"{number:02}.SLDPRT"))
        m.close()

    if wanted(2):
        m = Model.new_part(units="mm")
        turn(m, [(0,27.5),(0,40),(2,40),(2,34),(6,34),(6,27.5)])
        # Single axial wire-relief notch, 4 wide, 2 deep in the spigot.
        with m.sketch(plane(m, 6)) as sk:
            sk.rect(xy(0,31), 4*mm, 8*mm)
        m.cut(sk, 2*mm, reverse=False)
        finish(m,2,"绝缘环","胶木")

    if wanted(3):
        m = Model.new_part(units="mm")
        ring(m,0,22,80,68)
        finish(m,3,"铜环","锡青铜")

    if wanted(5):
        m = Model.new_part(units="mm")
        ring(m,0,8,60,42)
        finish(m,5,"止推垫","45")

    if wanted(6):
        m = Model.new_part(units="mm")
        turn(m, [(0,20.75),(0,41.5),(1,42.5),(7,42.5),(8,41.5),
                 (8,25),(27,25),(28,24),(28,21),(27,20),
                 (24,20),(24,21),(22,21),(22,20),(6,20),(6,21),(4,21),(4,20),(0.75,20)])
        circles(m,0,[polar(35,45+i*90,6.8) for i in range(4)],8)
        # One radial lubricator hole only (not diametral).
        trans_hole(m,0,0,18,3,"top",28)
        finish(m,6,"轴套","40Cr")

    if wanted(19):
        m = Model.new_part(units="mm")
        turn(m,[(0,32),(0,40),(1,41),(5,41),(6,40),(6,32)])
        pin_slots(m,0,41,3,5,4,6)
        finish(m,19,"锁紧螺母","锡青铜")

    if wanted(22):
        m = Model.new_part(units="mm")
        turn(m,[(0,33.5),(0,36.5),(1,37.5),(49,37.5),(50,36.5),
                (50,33.5),(49,32.5),(1,32.5)])
        trans_hole(m,0,0,25,6,"top",45)
        finish(m,22,"衬套","锡青铜")

    if wanted(28):
        m = Model.new_part(units="mm")
        # Flat key GB/T 1096 A 8x7x32; longitudinal direction +Z.
        with m.sketch(m.planes.top) as sk:
            sk.slot(q(sk,0,0,4),q(sk,0,0,28),8*mm)
        m.extrude(sk,7*mm,both=True)
        finish(m,28,"平键 8×32","45")

    if wanted(8):
        m = Model.new_part(units="mm")
        turn(m,[(0,0),(0,77.5),(34,77.5),(35,76.5),(35,65),(9,65),(9,0)])
        # The pocket follows raised pads round the five screws and two ejector holes.
        bosses = [polar(70,90+72*i,15) for i in range(5)]
        ejectors = [polar(70,108,15),polar(70,288,15)]
        with m.sketch(plane(m,9)) as sk:
            for x,y,d in bosses+ejectors:
                sk.circle(xy(x,y),d/2*mm)
        m.extrude(sk,26*mm)
        circles(m,0,[(x,y,8.5) for x,y,_ in bosses]+[(x,y,6.8) for x,y,_ in ejectors]+[(-27,0,30)],35)
        circles(m,0,[(x,y,14) for x,y,_ in bosses],9)
        finish(m,8,"后法兰盘","HT150")

    if wanted(13):
        m = Model.new_part(units="mm")
        turn(m, [(0,0),(0,19),(1,20),(139,20),(140,19),(140,0)])
        ring(m,140,60,30)
        circles(m,0,[(-4,0,27)],28)
        circles(m,28,[(-4,0,27.5)],72)
        circles(m,100,[(-4,0,16)],80)
        circles(m,180,[(-4,0,15)],20)
        # The milled opening has two R20 corners and a 30 mm straight floor.
        # Rotate the cutting direction 10 degrees about the sleeve axis (view A-A).
        axis = m.reference_axis([m.planes.top,m.planes.right])
        datum = m.reference_plane([(axis,"coincident",0),(m.planes.right,"angle",radians(10))])
        with m.sketch(datum) as sk:
            def side(y,z):
                a=radians(10)
                # Resolve the side of SolidWorks' unsigned plane-angle convention.
                for sign in (1,-1):
                    p=(sign*y*sin(a)*mm,y*cos(a)*mm,z*mm)
                    c=sk.to_sketch(p)
                    if abs(c[2]) < 1.e-8:
                        return c[:2]
                raise ValueError("inclined sleeve plane")
            # Native plane coordinates can reverse either axis; use a three-point arc.
            def arc3(a,b,c):
                sk._add(sk._sm.Create3PointArc(*a,0,*c,0,*b,0),"R20")
            sk.line(side(30,25),side(20,25))
            arc3(side(20,25),side(20-20/sqrt(2),45-20/sqrt(2)),side(0,45))
            sk.line(side(0,45),side(0,75))
            arc3(side(0,75),side(20-20/sqrt(2),75+20/sqrt(2)),side(20,95))
            sk.line(side(20,95),side(30,95))
            sk.line(side(30,95),side(30,25))
        m.cut(sk,both=True)
        finish(m,13,"偏心套","HT150")

    if wanted(27):
        m = Model.new_part(units="mm")
        turn(m,[(0,15.5),(0,27.5),(10,27.5),(10,24.5),(15,24.5),(15,27.5),
                (18,27.5),(18,44),(55,36+2*tan(radians(10))),(55,36),(60,36),
                (60,32.5),(107,32.5),(107,32),(116,32),(117,31),(117,27.5),
                (192,27.5),(193,26.5),(193,25),(195,25),(195,26),(207,26),
                (208,25),(208,20),(249,20),(250,19),(250,17),(252,17),(252,18),
                (274,18),(275,17),(275,9),(274,8),(107,8),(107,14),(92,14),(92,15.5-92/32)])
        # Flat-bottom wire channel, 8 wide, R35 runouts. Floor at y=22.5.
        with m.sketch(m.planes.right) as sk:
            point=lambda y,z:q(sk,0,y,z)
            z1=68+sqrt(35**2-25**2)
            z2=188-sqrt(35**2-30**2)
            # Position radius centres from the two specified transition heights.
            pts=[point(45,68),point(32.5,68)]
            sk.line(*pts)
            def arc3(a,b,c):
                sk._add(sk._sm.Create3PointArc(*a,0,*c,0,*b,0),"R35")
            for_z=lambda z,c:57.5-sqrt(max(0,35**2-(z-c)**2))
            mid=(68+z1)/2
            arc3(point(32.5,68),point(for_z(mid,z1),mid),point(22.5,z1))
            sk.line(point(22.5,z1),point(22.5,z2))
            mid=(z2+188)/2
            arc3(point(22.5,z2),point(for_z(mid,z2),mid),point(27.5,188))
            sk.line(point(27.5,188),point(45,188))
            sk.line(point(45,188),point(45,68))
        m.cut(sk,8*mm,both=True)
        # Opposite 8x32 keyway, 5 deep relative to the 55 journal.
        datum=m.offset_plane(m.planes.top,-22.5*mm)
        with m.sketch(datum) as sk:
            sk.slot(q(sk,0,-22.5,131),q(sk,0,-22.5,155),8*mm)
        m.cut(sk,8*mm,reverse=False)
        finish(m,27,"主轴","40Cr")

    if wanted(15):
        m = Model.new_part(units="mm")
        # The two tangent flanks surround a cored U-section web. The roof
        # rises 25 degrees and meets the small boss 6.5 below its upper face.
        # Use a centre distance within the specified 57 +/- 0.20 mm so the
        # pin lands on the centre of the front flange with the sleeve engaged.
        span=sqrt(57**2+4**2)
        a=(24-10)/span
        b=sqrt(1-a*a)
        x0,x1=24*a,span+10*a
        with m.sketch(plane(m,3)) as sk:
            sk.polyline([xy(x,y) for x,y in [(x0,24*b),(x1,10*b),(x1,-10*b),(x0,-24*b)]])
        m.extrude(sk,35*mm)
        slope=tan(radians(25))
        roof=lambda x:27.5+(x-span+10)*slope
        knee=span-10+(18-27.5)/slope
        with m.sketch(m.planes.top) as sk:
            sk.polyline([q(sk,x,0,z) for x,z in [(x0-1,18),(knee,18),(x1+1,roof(x1+1)),
                                                   (x1+1,40),(x0-1,40)]])
        m.cut(sk,both=True)
        sections=[]
        for x in (x0-0.2,x1+0.2):
            # 5 mm wall measured normal to each tangent and to the upper roof.
            half=(24-a*x-5)/b
            ceiling=roof(x)-5/cos(radians(25))
            datum=m.offset_plane(m.planes.right,x*mm)
            with m.sketch(datum) as sk:
                sk.polyline([q(sk,x,y,z) for y,z in [(-half,-1),(half,-1),
                                                       (half,ceiling),(-half,ceiling)]])
            sections.append(sk)
        m.loft(sections,cut=True)
        ring(m,0,18,48)
        ring(m,2,32,20,center=(span,0))
        circles(m,0,[(0,0,30)],18)
        circles(m,2,[(span,0,14.5)],25)
        circles(m,27,[(span,0,8)],7)
        # Threaded M8 cross-hole for the locking screw at half the hub thickness.
        trans_hole(m,0,0,9,6.8,"top",27)
        finish(m,15,"拨杆","HT150")

    if wanted(12):
        m = Model.new_part(units="mm")
        turn(m, [(0,0),(0,15),(1,16),(7,16),(8,15),(8,12.5),(10,12.5),
                 (10,13.5),(37,13.5),(38,12.5),(38,10),(40,9),(44,9),(46,10),
                 (46,13.5),(91,13.5),(91,10),(93,9),(99,9),(99,7.5),
                 (204,7.5),(204,7),(227,7),(228,6),(228,5.75),(250,5.75),
                 (250,5),(264,5),(265,4),(265,0)])
        # Cut the one-start, right-handed 40 degree trapezoidal space on a helix.
        # Pitch pi*m, pitch diameter 24, tip diameter 27, depth 3.3.
        pitch=1.5*pi
        with m.sketch(plane(m,45)) as sk:
            sk.circle((0,0),12*mm)
        path=m.helix(sk,pitch=pitch*mm,height=47*mm,clockwise=False)
        with m.sketch(m.planes.top) as sk:
            # At the pitch cylinder the space is half a pitch wide.
            profile=[(r,45+t*(pitch/4+(r-12)*tan(radians(20))))
                     for r,t in [(10.2,-1),(15,-1),(15,1),(10.2,1)]]
            sk.polyline([q(sk,r,0,z) for r,z in profile])
        m.sweep(sk,path,cut=True)
        trans_hole(m,0,0,259,3,"top")
        finish(m,12,"蜗杆","45")

    if wanted(1):
        m=Model.new_part(units="mm")
        # Radii in the throat follow the R10.5 cutter arc, capped at OD 96.
        throat=lambda t:min(48,57-sqrt(max(0,10.5**2-t*t)))
        shoulder=sqrt(10.5**2-9**2)
        stations=[-10,-shoulder,-4,-2,0,2,4,shoulder,10]
        profile=[(0,28.5),(0,56.5),(1,57.5),(11,57.5),(12,56.5),
                 (12,52.5),(6,52.5),(6,43),(12,43),(12,40),(27,40)]
        profile += [(37+t,throat(t)) for t in stations]
        profile += [(47,40),(50,40),(50,28.5),(49,27.5),(1,27.5)]
        turn(m,profile)
        # At each radius, roll the worm past the wheel in the exact 1:60 ratio.
        # Project both flanks of its 40-degree trapezoid to the stationary wheel
        # and keep their envelope. Distances are mm; delta is wheel roll angle.
        from math import acos, atan2, hypot
        pitch=pi*1.5
        pitch_radius=45
        center_distance=57
        worm_tip=13.5
        backlash_per_flank=0.055

        def gap_limits(t,r):
            contact_y=sqrt(worm_tip**2-t*t)
            limit=acos(min(1,(center_distance-contact_y)/r))
            lo,hi=1.,-1.
            for j in range(65):
                delta=limit*(2*j/64-1)
                height=center_distance-r*cos(delta)
                cutter_radius=hypot(t,height)
                # Wheel roll, worm advance, and axial lead around the worm.
                center=(delta-r*sin(delta)/pitch_radius
                        +(pi/2-atan2(height,t))/60)
                half=(pitch/4-(cutter_radius-12)*tan(radians(20))
                      +backlash_per_flank)/pitch_radius
                lo=min(lo,center-half)
                hi=max(hi,center+half)
            return lo,hi

        sections=[]
        for t in (-10,-9,-8,-7,-shoulder,-4,-2,0,2,4,shoulder,7,8,9,10):
            root=center_distance-sqrt(worm_tip**2-t*t)-0.3
            top=throat(t)+0.4
            with m.sketch(plane(m,37+t)) as sk:
                flanks=[[],[]]
                for k in range(7):
                    r=root+(top-root)*k/6
                    for side,angle in zip(flanks,gap_limits(t,r)):
                        side.append(xy(r*cos(angle),r*sin(angle)))
                for side in flanks:
                    sk.spline(side)
                sk.line(flanks[0][0],flanks[1][0])
                sk.line(flanks[0][-1],flanks[1][-1])
            sections.append(sk)
        space=m.loft(sections,cut=True)
        axis=m.reference_axis([m.planes.top,m.planes.right])
        m.circular_pattern([space],axis,60,geometry=True)
        with m.sketch(m.planes.front) as sk:
            sk.rect(xy(0,-28.1),8*mm,4*mm)
        m.cut(sk,50*mm,reverse=True)
        finish(m,1,"蜗轮","锡青铜")

    return report





def inspect_transmission(worm, wheel):
    """Sample the saved B-reps, measuring worm helix hand, axial pitch and wheel tooth count."""
    from cmath import phase
    from swpy.geometry import ray_intersections

    def radii(m, samples, outside):
        origins=[(outside*mm*cos(a),outside*mm*sin(a),z*mm) for a,z in samples]
        rays=[(-cos(a),-sin(a),0) for a,z in samples]
        hits=ray_intersections(m,m.bodies(),origins,rays)
        distances=[float("inf")]*len(samples)
        for hit in hits:
            i=hit["ray_index"]
            distances[i]=min(distances[i],hit["distance"]/mm)
        if any(d==float("inf") for d in distances):
            raise RuntimeError("A radial inspection ray missed the body")
        return [outside-d for d in distances]

    pitch=1.5*pi
    size=48
    worm_values=radii(worm,[(angle,59.013+i*pitch/size)
                            for angle in (0,pi/2) for i in range(2*size)],18)
    wave=worm_values[:size]
    normal=worm_values[2*size:3*size]
    harmonic=lambda vals:sum(r*complex(cos(2*pi*i/size),sin(2*pi*i/size))
                             for i,r in enumerate(vals))
    advance=phase(harmonic(normal)/harmonic(wave))*pitch/(2*pi)
    repeat_error=max(abs(x-y) for x,y in zip(wave,worm_values[size:2*size]))
    if abs(advance-pitch/4)>.1 or repeat_error>.08 or max(wave)-min(wave)<3:
        raise ValueError(f"worm axial advance per quarter-turn {advance:.3f}, "
                         f"pitch repeat error {repeat_error:.3f}, radii {min(wave):.3f}..{max(wave):.3f} mm")
    wheel_values=radii(wheel,[(.0001+2*pi*i/720,37) for i in range(720)],52)
    median=(min(wheel_values)+max(wheel_values))/2
    tooth_count=sum(wheel_values[i-1]<median<=x for i,x in enumerate(wheel_values))
    if tooth_count!=60:
        raise ValueError(f"{tooth_count} distinct teeth in wheel midplane")
    return dict(worm_pitch_mm=round(pitch,4),worm_quarter_turn_advance_mm=round(advance,4),
                worm_pitch_repeat_error_mm=round(repeat_error,4),wheel_teeth=tooth_count,
                wheel_midplane_root_radius_mm=round(min(wheel_values),3),
                wheel_midplane_tip_radius_mm=round(max(wheel_values),3))



def inspect_worm_mesh(worm, wheel, phase_deg=-47, poses=(0,120,240)):
    """Intersect temporary copies in the assembly's X-spindle, Z-worm frame."""
    from swpy import geometry as g
    wheel_body=g.translated(wheel.bodies()[0],sw,(0,0,-37*mm))
    wheel_body=g.rotated(wheel_body,sw,(0,1,0),pi/2)
    worm_body=g.translated(worm.bodies()[0],sw,(0,0,-68*mm))
    results=[]
    for travel in poses:
        screw=g.rotated(worm_body,sw,(0,0,1),radians(phase_deg+travel))
        screw=g.translated(screw,sw,(0,-57*mm,0))
        gear=g.rotated(wheel_body,sw,(1,0,0),radians(travel/60))
        hit,_,_,bodies=g.interference(sw,screw,gear)
        volume=sum(b.GetMassProperties(1)[3] for b in bodies)/mm**3
        results.append(dict(worm_travel_deg=travel,wheel_travel_deg=travel/60,
                            intersecting=hit,overlap_mm3=round(volume,7)))
    return dict(worm_initial_phase_deg=phase_deg,poses=results)
