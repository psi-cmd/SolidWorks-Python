"""Apply drawing BOM properties and installed library materials, then audit rebuilt parts.

Call audit_parts() in the SolidWorks Host session after creating the parts and before
STEP export. Names and grades come from page 1. Library names are engineering
equivalents, recorded separately from the drawing grade. Without a grade or density
for wool felt, mass is intentionally omitted for part 25.
"""
from math import isclose, pi
from pathlib import Path


from parts_list import PARTS

MATERIALS = {
    "HT150": "0.6015 (EN-GJL-150)",
    "40Cr": "1.7035 (41Cr4)",
    "45": "1.0503 (C45)",
    "15": "AISI 1015 Steel, Cold Drawn (SS)",
    "锡青铜": "Tin Bearing Bronze",
    "胶木": "PF",
    "毛毡": None,
    "": "Plain Carbon Steel",  # standard hardware; sheet 1 gives a standard but no grade
}


def audit_parts(numbers=range(1, 29), apply=True):
    """Return a JSON-safe dimensional/material audit; apply=False leaves the native files alone."""
    from System import Array, Double
    catalog = {row["name"]:row for row in Model.materials()}
    report = {}
    for n in numbers:
        name, _, grade, _ = PARTS[n]
        lib = MATERIALS[grade]
        path = Path(HERE) / "parts" / f"{n:02}.SLDPRT"
        already_open = sw.GetOpenDocumentByName(str(path)) is not None
        m = Model.open(str(path), read_only=not apply).activate().activate()
        try:
            if apply:
                m.props["名称"] = name
                m.props["序号"] = str(n)
                m.props["材料"] = grade or "原卷未注明，标准件按普通碳钢建模"
                m.props["材料库映射"] = lib or "未指定毛毡密度"
                if m.material != lib:
                    m.set_material(lib, database=catalog[lib]["database"] if lib else None)
                if grade in ("毛毡","胶木"):
                    rgb = (0.45,0.40,0.33) if grade=="毛毡" else (0.25,0.13,0.08)
                    m.doc.MaterialPropertyValues = Array[Double]([*rgb,0.35,0.75,0.12,0.12,0.0,0.0])
            m.doc.ForceRebuild3(False)
            errors = [(f.Name,int(f.GetErrorCode2()[0])) for f in m.features() if f.GetErrorCode2()[0]]
            bodies = m.bodies()
            if len(bodies)!=1 or errors:
                raise ValueError(f"{n:02} {name}: bodies={len(bodies)}, errors={errors}")
            if m.material!=lib or m.props["名称"]!=name:
                raise ValueError(f"{n:02} {name}: expected material {lib}, found {m.material}")
            mass = m.mass
            volume=mass["volume"]*1.e9
            if not volume>0:
                raise ValueError(f"{n:02} {name}: volume {volume}")
            if lib and not isclose(mass["mass"]/mass["volume"], catalog[lib]["density"], rel_tol=0.005):
                raise ValueError(f"{n:02}: library density and measured mass/volume differ")
            if n==25 and not isclose(volume,pi*(40**2-36**2)*1.8,rel_tol=1e-5):
                raise ValueError(f"25: felt washer volume {volume} mm3")
            report[n] = dict(name=name, drawing_grade=grade, library=lib, bodies=len(bodies),
                             feature_errors=errors, volume_mm3=round(volume,3),
                             mass_g=round(mass["mass"]*1000,3) if lib else None)
            if apply:
                m.save()
        finally:
            if not already_open:
                m.close(discard=True)
    return report
