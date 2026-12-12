"""Question 3, sheet 5. Build six R40 burr puzzle pieces and find their poses.

Requires CadQuery 2.8. Coordinates are in millimetres. X is horizontal in the
main view, Y increases towards the back of the plan and Z is height above the
diametral plane. The paper's two identical bridges are separate numbered parts.
"""
from itertools import permutations, product, combinations
import json
from pathlib import Path

RADIUS = 40.0
PITCH = 9.0

# Axis-aligned cuts, listed in local coordinates in multiples of 9 mm.
# Each row is (left, right, front, back, bottom, top).
UPPER_GROOVE = (-1, 1, -1, 1, 2, 5)
HALF_THICKNESS = (-1, 1, -1, 0, 0, 2)
WIDE_UNDERCUT = (-2, 2, -1, 1, 0, 1)
LEFT_FOOT = (-2, -1, -1, 1, 0, 1)
RIGHT_FOOT = (1, 2, -1, 1, 0, 1)
CUTS = {
    1: (UPPER_GROOVE, HALF_THICKNESS, LEFT_FOOT, RIGHT_FOOT),
    2: (UPPER_GROOVE, HALF_THICKNESS, WIDE_UNDERCUT),
    3: (UPPER_GROOVE, (0, 1, -1, 1, 0, 1)),
    4: (UPPER_GROOVE, HALF_THICKNESS),
    5: (UPPER_GROOVE, HALF_THICKNESS, WIDE_UNDERCUT),
    6: (UPPER_GROOVE, HALF_THICKNESS, LEFT_FOOT),
}

def local_cells(number):
    # Cell centres are odd integers in half-pitch units.
    result = set()
    for x,y,z in product(range(-9,10,2),(-1,1),range(1,10,2)):
        if (x*x+z*z)*(PITCH/2)**2 >= RADIUS**2:
            continue
        if not any(2*a<x<2*b and 2*c<y<2*d and 2*e<z<2*f
                   for a,b,c,d,e,f in CUTS[number]):
            result.add((x,y,z))
    return result

def rotations():
    for p in permutations(range(3)):
        inversions = sum(p[i]>p[j] for i,j in combinations(range(3),2))
        for signs in product((-1,1),repeat=3):
            if signs[0]*signs[1]*signs[2]*(-1)**inversions == 1:
                yield tuple(tuple(signs[i] if j==p[i] else 0 for j in range(3))
                            for i in range(3))

def transform(R, p):
    return tuple(sum(a*b for a,b in zip(row,p)) for row in R)

def find_pose():
    identity=((1,0,0),(0,1,0),(0,0,1))
    alternatives={}
    for n in CUTS:
        cells=local_cells(n)
        alternatives[n]=[(R,transform(R,(0,0,1)),{transform(R,p) for p in cells})
                         for R in ([identity] if n==1 else rotations())]
    def search(placed,filled,radials):
        if len(placed)==6:
            return placed
        # Most constrained piece first.
        options={}
        for n in alternatives.keys()-placed.keys():
            options[n]=[(R,r,c) for R,r,c in alternatives[n]
                        if r not in radials and c.isdisjoint(filled)]
        n=min(options,key=lambda i:(len(options[i]),i))
        for R,r,c in options[n]:
            solution=search({**placed,n:R},filled|c,radials|{r})
            if solution: return solution
        return None
    poses=search({},set(),set())
    if poses is None:
        raise ValueError("No six-direction interlocking poses")
    return poses

def make_piece(cq,n):
    def block(x0,x1,y0,y1,z0,z1):
        return cq.Solid.makeBox(x1-x0,y1-y0,z1-z0,cq.Vector(x0,y0,z0))
    cylinder=cq.Solid.makeCylinder(RADIUS,2*PITCH,cq.Vector(0,-PITCH,0),cq.Vector(0,1,0))
    shape=cylinder.intersect(block(-RADIUS,RADIUS,-PITCH,PITCH,0,RADIUS))
    for cut in CUTS[n]:
        shape=shape.cut(block(*(v*PITCH for v in cut)))
    return shape.clean().Solids()[0]

def build(folder):
    import cadquery as cq
    from OCP.gp import gp_Trsf
    poses=find_pose()
    assembly=cq.Assembly(name="Nu")
    parts={}
    colors=["#D2A269","#B67D52","#CCA182","#AC704D","#DDB68C","#966B50"]
    volumes={}
    for n in range(1,7):
        shape=make_piece(cq,n)
        if not shape.isValid(): raise ValueError(f"Invalid part {n}")
        R=poses[n]
        tr=gp_Trsf()
        tr.SetValues(*(float(x) for row in R for x in (*row,0)))
        loc=cq.Location(tr)
        path=folder/f"{n}.stp"
        cq.exporters.export(shape,str(path),exportType="STEP")
        vol=cq.importers.importStep(str(path)).val().Volume()
        if abs(vol-shape.Volume())>1e-5: raise ValueError(path)
        volumes[n]=round(vol,6)
        parts[n]=shape.moved(loc)
        assembly.add(shape,loc=loc,name=str(n),color=cq.Color(colors[n-1]))
    out=folder/"Nu.stp"
    assembly.export(str(out),exportType="STEP")
    saved=cq.importers.importStep(str(out)).val()
    solids=saved.Solids()
    if len(solids)!=6 or not saved.isValid():
        raise ValueError("Expected 6 valid solids in the delivered STEP")
    measured=[(a,b,parts[a].intersect(parts[b]).Volume()) for a,b in combinations(parts,2)]
    if max(v for _,_,v in measured)>1e-6:
        raise ValueError(f"Volumetric interference {measured}")
    # The assembled central 18 mm cube is filled, in addition to all fits
    # passing intersection tests outside that cube.
    core=cq.Solid.makeBox(18,18,18,cq.Vector(-9,-9,-9))
    core_volume=sum(s.intersect(core).Volume() for s in solids)
    box=saved.BoundingBox()
    span=[round(v,6) for v in (box.xlen,box.ylen,box.zlen)]
    if abs(core_volume-18**3)>1e-5 or max(abs(s-80) for s in span)>1e-5:
        raise ValueError((span,core_volume))
    audit=dict(units="mm",radius=RADIUS,plate_thickness=2*PITCH,part_volumes_mm3=volumes,
               pose_matrices_local_to_world=poses,step_solid_count=len(solids),bounds_mm=span,
               central_cube_filled_mm3=round(core_volume,6),step_assembly_volume_mm3=round(saved.Volume(),6),
               pairwise_intersection_mm3={f"{a}-{b}":round(v,8) for a,b,v in measured})
    (folder/"validation.json").write_text(json.dumps(audit,indent=2),encoding="utf-8")
    print("Validated",out,span,volumes)
if __name__=="__main__":
    build(Path(__file__).resolve().parent)
