"""Check the delivered assembly STEP and the removal path in millimetres."""
import json
from time import perf_counter

import cadquery as cq
import jig


def check_extraction(instances, wedge_sweep):
    # Conservative solid envelopes for the successive movements, with #7 held.
    tip = jig.TIP
    pin = jig.cylz(71, 120, tip-77, -37.5, 1.5)
    handle = jig.cylx(-157, tip-69, -37.5, 78, 17.5).cut(
        jig.cylx(tip-90, tip-68, -37.5, 78, 4))
    screw = jig.turn([(-205,0),(-205,12),(-55,12),(-55,6.7),(tip-26.4,6.7),
                      (tip-26.4,6),(tip-11.5,6),(tip-9.5,4),(tip-4/3**.5,4),
                      (tip,0)]).translate((0,-37.5,78))
    stationary = instances.copy()
    results = {}
    for numbers, sweep in [((26,), pin), ((25,), handle), ((12,10,11), screw), ((9,), wedge_sweep)]:
        for number in numbers:
            stationary.pop(f'{number}-1')
        box = sweep.BoundingBox()
        stage = {}
        for key, solid in stationary.items():
            bounds = solid.BoundingBox()
            if any(getattr(bounds, axis+'min') > getattr(box, axis+'max') or
                   getattr(bounds, axis+'max') < getattr(box, axis+'min') for axis in 'xyz'):
                continue
            stage[key] = round(sum(body.Volume() for body in sweep.intersect(solid).Solids()), 6)
        results['+'.join(map(str, numbers))] = stage
    return results


def verify():
    start = perf_counter()
    solids = cq.importers.importStep(str(jig.ROOT / 'JJ.stp')).solids().vals()
    instances = {}
    errors = {}
    for number, poses in jig.placements().items():
        source = jig.load(number)
        for index, pose in enumerate(poses, 1):
            key = f'{number}-{index}'
            center = jig.locate(source, *pose).Center()
            nearest = min(range(len(solids)), key=lambda i: (solids[i].Center()-center).Length)
            actual = solids.pop(nearest)
            errors[key] = round((actual.Center()-center).Length, 7)
            instances[key] = actual
    if solids or max(errors.values()) > .05:
        raise ValueError((len(solids), errors))

    pairs = jig.check_pairs(instances, set(jig.parts()), {})
    contacts = [(1,2),(2,20),(14,20),(3,20),(4,20),(7,20),(7,9),(9,10),
                (19,3),(17,19),(15,17),(15,20),(23,3),(21,23)]
    gaps = {f'{a}/{b}': round(instances[f'{a}-1'].distance(instances[f'{b}-1']), 7)
            for a, b in contacts}
    # The upper ramp falls towards +X. Its initial face bounds the entire
    # -X sweep from above. Fill in the bore and chamfer conservatively.
    end = jig.WEDGE_START+64
    ramp = jig.WEDGE_START+14
    sweep = jig.cylx(-155, end, -37.5, 78, 10).cut(jig.prism('XZ', (0,-25,0),
        [(ramp,88),(end+1,88-51*jig.SLOPE),(end+1,95),(ramp,95)], 25))
    path = check_extraction(instances, sweep)
    result = dict(solids=len(instances), volume_mm3=sum(s.Volume() for s in instances.values()),
                  centroid_deviation_mm=errors, candidate_pairs=len(pairs),
                  interference_mm3={key:v for key,v in pairs.items() if v > 1e-4},
                  minimum_gap_mm=gaps, extraction_overlap_mm3=path, seconds=perf_counter()-start)
    (jig.ROOT/'verification.json').write_text(json.dumps(result, indent=2), 'utf8')
    print(result)
    if result['interference_mm3'] or any(v > 1e-4 for stage in path.values() for v in stage.values()):
        raise ValueError('Check interference report')


if __name__ == '__main__':
    verify()
