"""Check the exported STEP solids independently with Gmsh/Open CASCADE (mm)."""
import json
from pathlib import Path

import gmsh

from parts_list import PARTS


def check_step(here):
    audit=json.loads((here/"parts-audit.json").read_text(encoding="utf-8-sig"))
    checks={}
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal",0)
        for name in [f"{n:02}" for n in PARTS]+["indexing_head"]:
            gmsh.clear()
            gmsh.open(str(here/"STEP"/(name+".stp")))
            solids=gmsh.model.getEntities(3)
            measured=sum(gmsh.model.occ.getMass(d,t) for d,t in solids)
            if name=="indexing_head":
                count=sum(row[1] for row in PARTS.values())
                reference=sum(audit[str(n)]["volume_mm3"]*row[1] for n,row in PARTS.items())
            else:
                count=1
                reference=audit[str(int(name))]["volume_mm3"]
            error=abs(measured-reference)/reference
            checks[name]=dict(solids=len(solids),expected_solids=count,volume_mm3=round(measured,3),
                              native_volume_mm3=round(reference,3),relative_error=round(error,9),
                              passed=len(solids)==count and error<=0.001)
    finally:
        gmsh.finalize()
    (here/"step-audit.json").write_text(json.dumps(checks,indent=2),encoding="utf-8")
    failures=[k for k,v in checks.items() if not v["passed"]]
    if failures:
        raise ValueError(f"STEP body count or volume outside tolerance: {failures}")
    return checks


if __name__=="__main__":
    check_step(Path(__file__).resolve().parent)
