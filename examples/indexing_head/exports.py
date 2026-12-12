"""Produce AP214 files, model views and an editable assembly explosion in SOLIDWORKS."""
from collections import defaultdict
from pathlib import Path
import json

def snap(model, stem, folder, view="iso"):
    doc = model.doc
    doc.ClearSelection2(True)
    if view == "reverse":
        doc.ShowNamedView2("*Back", 2)
        doc.ActiveView.RotateAboutCenter(0.38, -0.62)
    else:
        doc.ShowNamedView2("*Isometric", 7)
    path = folder / (stem + ".jpg")
    # Hide every reference type and zoom to the bodies: zoom to fit also counts
    # hidden planes and sketches, which left small parts in a corner.
    model.export(str(path), options={"references": False, "fit": True})
    return path

def section_image(model, number, work):
    # Use the datum through the spindle and sleeve axes. The section is a display
    # state only; the complete part was already exported and is never resaved.
    doc = model.doc
    plane = model.planes.front if number in (0,7,11) else model.planes.right
    doc.ClearSelection2(True)
    plane.Select2(False, 1)
    mgr = doc.ModelViewManager
    data = mgr.CreateSectionViewData()
    data.FirstPlane = doc.SelectionManager.GetSelectedObject6(1,1)
    data.FirstReverseDirection = False
    data.ShowSectionCap = True
    data.KeepCapColor = True
    data.FirstColor = 0x589FDB
    data.GraphicsOnlySection = False
    data.Redraw = True
    try:
        if not mgr.CreateSectionView(data):
            raise RuntimeError(f"Invalid model section, item {number}")
        doc.ClearSelection2(True)
        snap(model, f"{number:02d}-section", work)
    finally:
        mgr.RemoveSectionView()

def export_parts(here, numbers=None):
    from parts_list import PARTS, SECTION_PARTS
    captures = here / "views"
    step = here / "STEP"
    for directory in (captures,step):
        directory.mkdir(exist_ok=True)
    for n in PARTS if numbers is None else numbers:
        model = Model.open(str(here / "parts" / f"{n:02d}.SLDPRT"))
        model.doc.Visible = True
        model.activate()
        try:
            model.export(str(step / f"{n:02d}.stp"), options={"ap":214})
            snap(model, f"{n:02d}-iso", captures)
            snap(model, f"{n:02d}-reverse", captures, "reverse")
            if n in SECTION_PARTS:
                section_image(model,n,captures)
        finally:
            model.close(discard=True)

def explode(asm):
    # Distance is an additional translation from the assembled pose in mm.
    x, y, z = 0,1,2
    moves = {1:(x,55),3:(x,145),4:(x,305),5:(x,250),6:(x,350),
             8:(z,-135),11:(y,-165),12:(z,230),13:(z,120),14:(z,330),
             15:(z,430),16:(z,570),17:(z,505),18:(y,-285),19:(x,-40),
             21:(x,-140),22:(x,-220),23:(x,-285),24:(x,-350),25:(x,-410),
             26:(x,-485),27:(x,-590),28:(y,125)}
    groups = defaultdict(list)
    twins = defaultdict(list)
    for c in asm.components():
        n = int(Path(c.GetPathName()).stem)
        if n in (2,20):
            twins[n].append(c)
        elif n in (9,10):
            # Shank points toward local +Z. Withdraw the fastener in the
            # opposite direction along its mounted axis.
            a = list(c.Transform2.ArrayData)[6:9]
            axis = max(range(3),key=lambda j:abs(a[j]))
            distance = {x:530,y:300,z:470}[axis]
            groups[axis, -distance if a[axis] > 0 else distance].append(c)
        elif n in moves:
            groups[moves[n]].append(c)
    # Keep the original fore/aft sequence of twin rings.
    for n,components in twins.items():
        for c,distance in zip(sorted(components,key=lambda v:v.Transform2.ArrayData[9]),
                              (100,195) if n == 2 else (-180,-95)):
            groups[x,distance].append(c)
    native = asm.doc.as_("IAssemblyDoc")
    cfg = asm.doc.ConfigurationManager.ActiveConfiguration
    names = list(native.GetExplodedViewNames2(cfg.Name) or ())
    if names:
        return native, names[-1]
    if not native.CreateExplodedView():
        raise RuntimeError("CreateExplodedView failed")
    name = list(native.GetExplodedViewNames2(cfg.Name))[-1]
    native.ShowExploded2(True, name)
    # CreateExplodedView generates automatic steps. Replace them with the
    # axial disassembly order above in the newly created view.
    for _ in range(cfg.GetNumberOfExplodeSteps()):
        if not cfg.DeleteExplodeStep(cfg.GetExplodeStep(0).Name):
            raise RuntimeError("Could not remove a generated explosion step")
    for (axis,delta), components in groups.items():
        asm.doc.ClearSelection2(True)
        for c in components:
            if not asm.doc.Extension.SelectByID2(c.GetSelectByIDString(),"COMPONENT",
                                                 0,0,0,True,1,None,0):
                raise RuntimeError(f"Could not select {c.Name2}")
        obj,err = cfg.AddExplodeStep2(abs(delta)*0.001,axis,delta<0,0.0,-1,False,False,False,0)
        if obj is None or err:
            raise RuntimeError(f"Explode step {axis,delta} failed, code {err}")
    asm.doc.EditRebuild3()
    if cfg.GetNumberOfExplodeSteps()!=len(groups):
        raise RuntimeError("Explosion step count mismatch")
    return native,name

def export_assembly(here):
    step = here / "STEP"
    captures = here / "views"
    for directory in (captures,step):
        directory.mkdir(exist_ok=True)
    asm = Model.open(str(here/"indexing_head.SLDASM"))
    asm.doc.Visible = True
    asm.activate()
    try:
        def poses(exploded=False):
            result={}
            for c in asm.components():
                t=c.GetTotalTransform(True) if exploded else c.Transform2
                result[c.Name2]=list((t or c.Transform2).ArrayData)
            return result
        (captures/"assembled.json").write_text(json.dumps(poses()),encoding="utf-8")
        asm.export(str(step/"indexing_head.stp"),options={"ap":214})
        snap(asm,"00-iso",captures)
        snap(asm,"00-reverse",captures,"reverse")
        section_image(asm,0,captures)
        native,name=explode(asm)
        if not native.ShowExploded2(True,name):
            raise RuntimeError("Could not show the assembly explosion")
        (captures/"exploded.json").write_text(json.dumps(poses(True)),encoding="utf-8")
        snap(asm,"00-exploded",captures)
        native.ShowExploded2(False,name)
        asm.doc.ShowNamedView2("*Isometric",7)
        asm.doc.ViewZoomtofit2()
        asm.save()
    finally:
        asm.close(discard=True)

