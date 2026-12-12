"""Run in the Host SOLIDWORKS Python session, or using the SwPy script runner.
Set HERE to this directory when exec() does not supply __file__.
Call generate("parts", numbers=[...]) to regenerate selected part numbers.
"""
import sys
from pathlib import Path

if "HERE" not in globals():
    HERE=Path(__file__).resolve().parent
HERE=Path(HERE).resolve()


def use_checkout_api():
    """Attach this checkout's Python wrappers to the running Host application."""
    global Model, Vec, X, Y, Z, sw
    if hasattr(Model, "new_part"):
        return
    import importlib
    import swpy
    from swpy import _host
    source = HERE.parents[1] / "python" / "swpy"
    if not (source / "model.py").is_file():
        raise FileNotFoundError("Run this example under SolidWorks-Python/examples")
    raw_sw = sw.raw
    swpy.__path__.insert(0, str(source))
    for short in ("com", "units", "props", "build", "geometry", "assembly", "drawing", "model"):
        name = "swpy." + short
        if name in sys.modules:
            importlib.reload(sys.modules[name])
    from swpy.com import Com
    _host.Com = Com
    _host.attach(raw_sw, _host._addin)
    sw = _host._sw
    from swpy.model import Model, Vec, X, Y, Z


def generate(stage, numbers=None):
    use_checkout_api()
    groups={"frame":(7,11,14,17,18,25),"sensor":(4,9,10,16,20,21,23,24,26),
            "transmission":(1,2,3,5,6,8,12,13,15,19,22,27,28)}
    if str(HERE) not in sys.path:
        sys.path.insert(0,str(HERE))

    def load(name):
        script=HERE/(name+".py")
        scope=dict(globals(),HERE=HERE)
        exec(compile(script.read_text(encoding="utf-8"),str(script),"exec"),scope)
        return scope

    if stage=="parts":
        selected=set(range(1,29) if numbers is None else numbers)
        if selected-set(range(1,29)):
            raise ValueError(f"Unknown part numbers: {selected-set(range(1,29))}")
        for name,ids in groups.items():
            batch=[n for n in ids if n in selected]
            if batch:
                load(name)["build_"+name](batch)
    elif stage=="assembly":
        asm=load("assembly")["build_assembly"]()
        asm.close()
    elif stage=="validate":
        return load("validate")["validate_assembly"](HERE)
    elif stage=="materials":
        import json
        report=load("materials")["audit_parts"](range(1,29) if numbers is None else numbers)
        if numbers is None:
            (HERE/"parts-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        return report
    elif stage=="part_exports":
        load("exports")["export_parts"](HERE,numbers)
    elif stage=="assembly_exports":
        load("exports")["export_assembly"](HERE)
    elif stage=="drawing":
        return load("drawing")["build_drawing"](HERE)
    else:
        raise ValueError(f"Unknown stage: {stage}")

