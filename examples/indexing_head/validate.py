"""Reopen the saved native assembly and check this example's mechanical interfaces."""
import json
import math
from pathlib import Path


def validate_assembly(here):
    from parts_list import PARTS
    asm=Model.open(str(here/"indexing_head.SLDASM")).activate()
    try:
        ok=asm.doc.ForceRebuild3(False)
        grouped={}
        for comp in asm.components():
            if comp.IsSuppressed() or not comp.GetModelDoc2():
                raise RuntimeError(f"Unresolved component {comp.Name2}")
            n=int(Path(comp.GetPathName()).stem)
            grouped.setdefault(n,[]).append(comp)
        counts={n:len(v) for n,v in grouped.items()}
        if counts!={n:v[1] for n,v in PARTS.items()}:
            raise RuntimeError(f"BOM mismatch: {counts}")
        ring=grouped[23][0]
        gaps=[asm.doc.ClosestDistance(c,ring)[0]/mm for c in grouped[20]]
        errors=[(f.Name,int(f.GetErrorCode2()[0])) for f in asm.features() if f.GetErrorCode2()[0]]
        overlaps=[dict(pair=r['components'],mm3=round(r['volume']/mm**3,4))
                  for r in asm.interference() if r['volume']>1e-13]
        shaft,worm=grouped[27][0],grouped[12][0]
        result=dict(rebuild=bool(ok),feature_errors=errors,part_types=len(counts),
                    occurrences=sum(counts.values()),sensor_clearance_mm=gaps,interference=overlaps)
        try:
            # Start the temporary motion test at a defined angle. An unsigned
            # plane measurement can identify the supplementary assembly pose.
            driver=asm.mate(asm.component_planes(worm).right,asm.component_planes(grouped[13][0]).top,
                            "angle",angle=math.pi/2)
            driven=asm.drive(driver,by=math.radians(6),step=math.radians(2),track=[shaft,worm])
            move={}
            for c in (shaft,worm):
                start=driven["path"][0]["transforms"][c.Name2]
                end=driven["path"][-1]["transforms"][c.Name2]
                trace=sum(a*b for a,b in zip(start[:9],end[:9]))
                move[c.Name2]=math.degrees(math.acos(max(-1,min(1,(trace-1)/2))))
            result["motion"]={"complete":driven["complete"],"degrees":move,"stopped":driven["stopped"]}
        except Exception as e:
            result["motion"]={"error":str(e)}
        (here/"validation.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
        return result
    finally:
        asm.close(discard=True)
