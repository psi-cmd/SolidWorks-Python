"""Millimetres. The fixture base is the XY datum, the pin points toward +X."""
from itertools import combinations
from math import cos, radians, sin, sqrt, tan
from pathlib import Path
from time import perf_counter
import json
import sys

import cadquery as cq

ROOT = Path(__file__).resolve().parent / 'fixture'
NAMES = '底座 定位销 压板 自位支承 堵头 支承衬套 辅助支承 支承挡盖 楔形调节圆柱 调节螺杆 开槽挡圈 螺塞 螺钉轴 支承板 长支杆 弹簧 杠杆 弹簧 短支杆 支架 螺母BM12 双头螺柱M12×55 垫圈12 螺钉M8×5.5 把手 圆柱销3×14 内六角螺钉M8×20 紧定螺钉M6×25 六角头螺母M6'.split()
GRADES = 'HT200 20 45 45 Q235 45 45 Q235 45 45 30 45 45 20 45 40Mn 45 65 45 HT200 45 45 45 45 Q235 45 45 Q235 45'.split()
STANDARDS = [''] * 20 + 'GB2149 GB899-1988 GB2167 GB2268 GB2218 GB119.2-2000 GB70.1-2008 GB75-2018 GB6170-2015'.split()
AXIAL = (1, 0, 0)
TRANSVERSE = (0, 1, 0)
VERTICAL = (0, 0, 1)
ORIGIN = (0, 0, 0)
SLOPE = tan(radians(12))
WEDGE_START = 22 - 14 - 5 / SLOPE
TIP = WEDGE_START + 9.5
PIVOT = (25, -25.5)


def brick(xlo, xhi, ylo, yhi, zlo, zhi):
    return cq.Solid.makeBox(xhi-xlo, yhi-ylo, zhi-zlo, (xlo, ylo, zlo))


def cylx(start, stop, across, level, radius):
    return cq.Solid.makeCylinder(radius, stop-start, (start, across, level), AXIAL)


def cyly(start, stop, along, level, radius):
    return cq.Solid.makeCylinder(radius, stop-start, (along, start, level), TRANSVERSE)


def cylz(start, stop, along, across, radius):
    return cq.Solid.makeCylinder(radius, stop-start, (along, across, start), VERTICAL)


def prism(plane, origin, outline, length):
    return cq.Workplane(plane, origin=origin).polyline(outline).close().extrude(length).val()


def turn(profile):
    return cq.Workplane('XY').polyline(profile).close().revolve(360, (0, 0), (1, 0)).val()


def hexagon(length, flats, start=0):
    return cq.Workplane('YZ', origin=(start, 0, 0)).polygon(6, flats, circumscribed=True).extrude(length).val()


def base():
    foot = cylz(0, 25, 0, 0, 109.5).intersect(brick(-110, 110, -52.5, 52.5, 0, 25))
    upright = brick(-65, 65, -52.5, -16.5, 0, 112).fuse(
        brick(-65, 65, -16.5, 17.5, 0, 80), brick(-65, -15, -52.5, 52.5, 0, 112),
        cylx(-65, -15, 27.5, 120, 25), brick(-65, -15, 2.5, 52.5, 110, 120),
        cyly(-55.5, -52.5, 22, 100, 9))
    top = cq.Workplane('XY', origin=(-40, -27.5, 112)).rect(50, 50).extrude(14).edges('|Z').chamfer(14).val()
    part = foot.fuse(upright, top).clean()
    cuts = [brick(-15, 65, 17.5, 53, 22, 26), brick(-43, 53, -40.5, 5.5, -1, 60),
            cylx(-70, -14, 27.5, 120, 9), cylx(-17, -14, 27.5, 120, 20),
            cylx(-66, 66, -37.5, 78, 10), cylx(-66, -55, -37.5, 78, 12),
            cylx(-55, -48, -37.5, 78, 11), cylx(35, 66, -27.5, 100, 6),
            cylz(91, 130, -29, -27.5, 10), cylz(106, 130, -53, -27.5, 4),
            cylz(77, 113, 22, -37.5, 8), cylz(109, 113, 22, -37.5, 14),
            cyly(-56, -37.5, 22, 100, 3), cyly(-53, -27.5, -29, 100, 3),
            cyly(4.5, 19, 0, 50, 6), cylx(52, 66, -27.5, 50, 6),
            cylz(55, 76, *PIVOT, 4),
            prism('YZ', (-66, 0, 0), [(45.5,41.5),(45.5,58.5),(53,59.25),(53,40.75)], 52)]
    for side in [-1, 1]:
        station = side*85
        left, right = sorted((station, side*115))
        cuts.extend([cylz(-1, 26, station, side*40, 8), cylz(-1,26,station,0,7),
                     brick(left,right,-7,7,-1,26), cylz(22,26,station,0,15), brick(left,right,-15,15,22,26),
                     cylz(-1,4,side*60,-37.5,7), cylz(3,18,side*60,-37.5,2.5)])
    for station in (-53,-27):
        cuts.append(cyly(25.5,46,station,50,4))
    part = part.cut(*cuts).clean()
    return part.fuse(cylz(56,60,*PIVOT,12.5).cut(cylz(55,61,*PIVOT,4)), cyly(-40.5,-37.5,0,50,3))


def bracket():
    arm = brick(-12,56,-57.5,53.5,126,138)
    tube = cylx(-12,56,27.5,120,26)
    boss = cyly(27.5,62.5,22,133.5,12.5)
    pad = cylz(138,146,22,27.5,26).fuse(brick(4,40,-31.5,27.5,138,146),cylz(138,146,22,-31.5,18))
    end_cut = prism('YZ',(-13,0,0),[(-61,142),(-41.5,142),(-41.5,147),(-61,147)],70)
    pad = pad.cut(end_cut)
    foot = brick(-12,56,31.5,45.5,40,102)
    ribs=[]
    for start in [-12,48]:
        ribs.append(cylx(start,start+8,27.5,120,35).intersect(brick(start,start+8,-10,43,84,128)))
    part = arm.fuse(tube,boss,pad,foot,*ribs).clean()
    return part.cut(cylx(-13,57,27.5,120,17.5),cyly(46,64,22,133.5,4),
                    cylz(138,150,22,27.5,17.5),brick(12,32,-31.5,27.5,138,150),cylz(138,150,22,-31.5,10),
                    brick(11,33,30,48,39,75),cyly(30,48,22,75,11),
                    brick(4,40,40.5,48,39,75),cyly(40.5,48,22,75,18)).clean()


def rocker_support():
    head = cylz(126,136,-12,-27.5,34).intersect(brick(-47,-12,-53.5,-1.5,126,136))
    relief = prism('XZ',(0,0,0),[(-12,136),(-13.76327,126),(-10,126),(-10,136)],55)
    head = head.cut(relief,brick(-16,-10,-40.5,-14.5,125,137),cylz(131,137,-53,-27.5,14))
    shank = cylz(96,126,-29,-27.5,10)
    return head.fuse(shank)


def sleeve():
    return cylz(91,109,22,-37.5,8).fuse(cylz(109,115,22,-37.5,10)).cut(
        cylz(90,116,22,-37.5,6),cyly(-46,-37.5,22,100,4))


def auxiliary():
    stem = cylz(80,115,22,-37.5,6).fuse(cylz(115,126,22,-37.5,5.5))
    cap = cq.Solid.makeSphere(10,(22,-37.5,116),angleDegrees1=-90)
    stem = stem.intersect(cap.fuse(brick(15,29,-44,-31,75,116)))
    plane = prism('XZ',(0,-30,0),[(10,70),(35,70),(35,83-13*SLOPE),(10,83+12*SLOPE)],16)
    slot=brick(19.5,24.5,-46,-41,95,103).fuse(cyly(-46,-41,22,95,2.5),cyly(-46,-41,22,103,2.5))
    return stem.cut(plane,slot)


def wedge():
    body=turn([(0,4),(2,4),(2,4.01),(9.5,4.01),(9.5+4/sqrt(3),0),(64,0),(64,9),(63,10),(0,10)])
    cut=prism('XZ',(0,11,0),[(14,10),(65,10-51*SLOPE),(65,15),(14,15)],22)
    return body.cut(cut).translate((WEDGE_START,-37.5,78))


def adjuster():
    body=turn([(0,0),(4/sqrt(3),4),(9.5,4),(11.5,6),(26.2,6),(26.2,5),(28.2,5),(28.2,6),
               (67,6),(69,4),(85,4),(85,0)])
    return body.cut(cylz(-5,5,77,0,1.5)).rotate(ORIGIN,VERTICAL,180).translate((TIP,-37.5,78))


def plug():
    return cylx(-65,-55,-37.5,78,12).cut(cylx(-66,-54,-37.5,78,6),
        cylx(-66,-60,-37.5,70,1.5),cylx(-66,-60,-37.5,86,1.5))


def pivot():
    body=hexagon(14,25).fuse(cylx(14,26,0,0,8),cylx(26,38,0,0,4))
    return body.rotate(ORIGIN,TRANSVERSE,-90).translate((*PIVOT,30))


def support_plate():
    part=prism('YZ',(-65,0,0),[(45.5,41.5),(45.5,58.5),(60.5,60),(60.5,40)],72)
    cuts=[]
    for station in (-53,-27):
        cuts.extend([cyly(44,61,station,50,4.2),cyly(52.5,61,station,50,7.5)])
    return part.cut(*cuts)


def plunger(length, radius):
    shoulder=radius-sqrt(radius**2-7**2)
    nose=length-12+sqrt(12**2-5.5**2)
    return (cq.Workplane('XY').moveTo(0,0).radiusArc((shoulder,7),radius)
            .lineTo(3,7).lineTo(3,5.5).lineTo(nose,5.5).radiusArc((length,0),12)
            .close().revolve(360,(0,0),(1,0)).val())


def spring(length, turns):
    rise=length-1.2
    helix=cq.Wire.makeHelix(rise/turns,rise,6.12)
    wire=cq.Workplane('XZ',origin=(6.12,0,0)).circle(.6).sweep(helix,isFrenet=True).val()
    return wire.translate((0,0,.6))


def lever():
    hub=cylz(44,56,*PIVOT,15)
    tip=cylz(44,56,0,-25.5,8)
    middle=prism('XY',(0,0,45),[(0,-33.5),(35,-37.5),(39,-37.5),(40,-35),(40,-25.5),
                                  (28,-11),(20,-11.5),(7,-20),(0,-17.5)],10)
    return hub.fuse(tip,middle).cut(cylz(43,57,*PIVOT,8))


def main_nut():
    collar=turn([(0,6.5),(0,12),(3,12),(3,10),(5,10),(5,6.5)])
    return collar.fuse(hexagon(15,19,5)).cut(cylx(-1,21,0,0,6),cylx(-1,9,0,0,6.5)).translate((95.7,-27.5,100))


def washer():
    body=turn([(0,8),(0,16),(3.7,16),(4.7,15),(4.7,10),(2.2,8)])
    retaining=turn([(4.7,13),(4.7,15),(9.5,15),(9.5,11.75),(7.9,11.75),(7.9,13)]).intersect(brick(4,10,-17,17,0,17))
    return body.fuse(retaining).translate((91,-27.5,100))


def retainer():
    body=cylz(114.5,126,-53,-27.5,4).fuse(cylz(126,131,-53,-27.5,6),cylz(131,136.5,-53,-27.5,10))
    return body.cut(brick(-64,-42,-28.5,-26.5,134,137))


def handle():
    neck=cylx(0,20,0,0,7.5).fuse(cylx(0,3,0,0,9))
    knob=cylx(20,30,0,0,15.5)
    for angle in range(0,360,45):
        knob=knob.fuse(cylx(20,30,12.5*cos(radians(angle)),12.5*sin(radians(angle)),5))
    dome=cq.Solid.makeSphere(35,(-5,0,0),angleDegrees1=-90)
    return neck.fuse(knob.intersect(dome)).cut(cylx(-1,20,0,0,4),cylz(-9,9,8,0,1.5)).rotate(
        ORIGIN,VERTICAL,180).translate((TIP-69,-37.5,78))


def pin():
    # Part 2 in its own frame: axis X from the entry end, profile radius in Y.
    # Detail I: 0.4 mm relief and R1 root. Placed by the pose in placements().
    run=[(0,17.5-6*tan(radians(30))),(6,17.5),(70,17.5),(70,12),(69.6,12),(69.6,9.6)]
    tail=[(72.6,8.6),(73,9),(99,9),(100,8),(100,0)]
    outline=cq.Workplane('XY').moveTo(0,0)
    for point in run:
        outline=outline.lineTo(*point)
    outline=outline.threePointArc((70.6-sqrt(.5),9.6-sqrt(.5)),(70.6,8.6))
    for point in tail:
        outline=outline.lineTo(*point)
    return outline.close().revolve(360,(0,0,0),(1,0,0)).val()


def plate():
    # Part 3 in its own frame: Y from the bottom, +Z from the inner face towards the nut.
    body=prism('XY',ORIGIN,[(-15,0),(15,0),(26,40),(26,95),(-26,95),(-26,40)],18)
    body=body.cut(cylz(-1,19,0,40,16.5),cylz(-1,19,0,57,7))
    slot=cq.Workplane('XY').moveTo(-6,-1).lineTo(-6,14).threePointArc((0,20),(6,14)).lineTo(6,-1).close().extrude(5).val()
    body=body.cut(slot)
    # The two 10-degree jaw faces meet at the ear tip; each ear is 13 mm wide about x = +-19.5.
    t=tan(radians(10))
    drop=(20-17*t)/(1-t*t)
    ear=[(95,0),(95,-17),(95-drop,-17+drop*t),(75,0)]
    for x in (-19.5,19.5):
        body=body.fuse(prism('YZ',(x-6.5,0,0),ear,13))
    return body.clean()


def parts():
    return {1:base,2:pin,3:plate,4:rocker_support,
        5:lambda:cylx(62,65,-37.5,78,10).cut(cylx(61,66,-37.5,78,2)),6:sleeve,7:auxiliary,
        8:lambda:cylz(109,119,22,-37.5,12).cut(cylz(108,115,22,-37.5,10),cylz(114,120,22,-37.5,5.5)),
        9:wedge,10:adjuster,11:lambda:cylx(TIP-28,TIP-26.4,-37.5,78,6.7).cut(
            cylx(TIP-29,TIP-26,-37.5,78,5.1),brick(TIP-29,TIP-26,-38.25,-36.75,78,86)),
        12:plug,13:pivot,14:support_plate,
        15:lambda:plunger(49,13).rotate(ORIGIN,VERTICAL,90).translate((0,-17.5,50)),
        16:lambda:spring(20,6).rotate(ORIGIN,AXIAL,-90).translate((0,-14.5,50)),17:lever,
        18:lambda:spring(10,3.5).rotate(ORIGIN,TRANSVERSE,90).translate((43,-27.5,50)),
        19:lambda:plunger(38,14).translate((40,-27.5,50)),20:bracket,21:main_nut,
        22:lambda:turn([(0,0),(0,5),(1,6),(19,6),(20,5.5),(38,5.5),(39,6),(72,6),(73,5),(73,0)]).translate((47,-27.5,100)),
        23:washer,24:retainer,25:handle,26:lambda:cylz(71,85,TIP-77,-37.5,1.5),
        27:lambda:cyly(32.5,52.5,0,0,4).fuse(cyly(52.5,60.5,0,0,6.5)).cut(
            hexagon(5,6).rotate(ORIGIN,VERTICAL,90).translate((0,56.5,0))),
        28:lambda:cyly(-25,-2,0,0,3).fuse(cyly(-2,0,0,0,2)).cut(brick(-4,4,-26,-23,-.5,.5)),
        29:lambda:hexagon(5,10).rotate(ORIGIN,VERTICAL,90).cut(cyly(-1,6,0,0,3))}


def placements():
    poses = {number: [(ORIGIN, [])] for number in range(1,30)}
    poses[2]=[((53,27.5,120),[(VERTICAL,180)])]
    poses[3]=[((73,-27.5,43),[((1,1,1),120)])]
    poses[27]=[((station,0,50),[]) for station in (-53,-27)]
    poses[28]=[((-29,-37.5,100),[]),((22,-41,100),[])]
    poses[29]=[((-29,-57.5,100),[]),((22,-60.5,100),[])]
    return poses


def load(number):
    return cq.importers.importStep(str(ROOT/f'{number}.stp')).val()


def locate(shape,position,rotations):
    for axis,angle in rotations:
        shape=shape.rotate(ORIGIN,axis,angle)
    return shape.translate(position)


def check_pairs(instances,changed,previous):
    boxes={key:shape.BoundingBox() for key,shape in instances.items()}
    candidates={}
    for first,second in combinations(instances,2):
        key=f'{first}/{second}'
        if not changed.intersection([int(first.split('-')[0]),int(second.split('-')[0])]) and key in previous:
            candidates[key]=previous[key]
            continue
        if any(min(getattr(boxes[item],axis+'max') for item in (first,second)) -
               max(getattr(boxes[item],axis+'min') for item in (first,second)) < 1e-5 for axis in 'xyz'):
            continue
        overlap=instances[first].intersect(instances[second])
        candidates[key]=round(sum(solid.Volume() for solid in overlap.Solids()),6)
    return candidates


def generate(numbers):
    start=perf_counter()
    output=ROOT/'layout.json'
    old=json.loads(output.read_text('utf8')) if output.exists() else {}
    poses=placements()
    inventory={}
    instances={}
    for number,make in parts().items():
        path=ROOT/f'{number}.stp'
        if number in numbers or not path.exists():
            shape=make().clean()
            valid=shape.isValid()
            solid_count=len(shape.Solids())
            if not valid or solid_count != 1:
                raise ValueError((number,valid,solid_count))
            shape.exportStep(str(path))
        else:
            shape=load(number)
        inventory[number]=dict(name=NAMES[number-1],material=GRADES[number-1],standard=STANDARDS[number-1],
                               volume=round(shape.Volume(),6),poses=poses[number])
        if json.loads(json.dumps(inventory[number])) != old.get('parts',{}).get(str(number)):
            numbers.add(number)
        for index,pose in enumerate(poses[number],1):
            instances[f'{number}-{index}']=locate(shape,*pose)
    built=perf_counter()
    print('parts',len(inventory),'instances',len(instances),'build',round(built-start,3),flush=True)
    candidates=check_pairs(instances,numbers,old.get('candidates',{}))
    collisions={key:value for key,value in candidates.items() if value>1e-4}
    result=dict(parts=inventory,instances=len(instances),candidates=candidates,interference_mm3=collisions,
                generated=sorted(numbers),build_seconds=built-start,check_seconds=perf_counter()-built)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
    print('check',round(result['check_seconds'],3),len(candidates),collisions)


if __name__ == '__main__':
    generate(set(map(int,sys.argv[1:])) if sys.argv[1:] else set(range(1,30)))
