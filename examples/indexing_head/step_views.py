"""Render two views and real axial sections from the SOLIDWORKS STEP exports.

    pip install gmsh numpy vtk
    python step_views.py [--output FOLDER] [1 2 ...]

Gmsh reads each B-rep through Open CASCADE. VTK shades the triangulated
boundary and caps the cut faces. All dimensions and positions come from STEP.
"""
import argparse
from pathlib import Path
import gmsh
import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from parts_list import PARTS, SECTION_PARTS

MM_COLORS = {
    "锡青铜": (.72,.50,.29), "胶木": (.36,.22,.15), "毛毡": (.47,.43,.37),
    "HT150": (.51,.55,.59),
}
DEFAULT_COLOR = (.61,.66,.71)

def read_boundary(path):
    gmsh.clear()
    gmsh.model.occ.importShapes(str(path))
    gmsh.model.occ.synchronize()
    volumes = gmsh.model.getEntities(3)
    if not volumes:
        raise ValueError(f"No STEP solids in {path}")
    b = gmsh.model.getBoundingBox(-1,-1)
    scale = np.linalg.norm(np.array(b[3:])-b[:3])
    gmsh.option.setNumber("Mesh.MeshSizeMax",scale/16)
    gmsh.option.setNumber("Mesh.MeshSizeMin",scale/300)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature",65)
    gmsh.model.mesh.generate(2)
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    tri = gmsh.model.mesh.getElementsByType(2)[1].reshape(-1,3)
    order = np.argsort(tags)
    triangles = np.ascontiguousarray(order[np.searchsorted(tags[order],tri)],dtype=np.int64)
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(xyz.reshape(-1,3),deep=True))
    cells = vtk.vtkCellArray()
    cells.SetData(3,numpy_to_vtkIdTypeArray(triangles.ravel(),deep=True))
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    return poly

def cross_section(poly,n):
    # Plane through the spindle for the housing and frame; other sleeves are
    # modelled about local Z. The front flange's secondary bore is at X=4.
    axis = 2 if n in (7,11) else 0
    pos = [0.,0.,0.]
    if n == 14: pos[0]=4.
    normal = [0.,0.,0.]
    normal[axis]=-1.
    plane=vtk.vtkPlane()
    plane.SetOrigin(pos)
    plane.SetNormal(normal)
    planes=vtk.vtkPlaneCollection()
    planes.AddItem(plane)
    clip=vtk.vtkClipClosedSurface()
    clip.SetInputData(poly)
    clip.SetClippingPlanes(planes)
    clip.GenerateFacesOn()
    clip.SetScalarModeToLabels()
    clip.SetTolerance(1e-7)
    clip.Update()
    shell=clip.GetOutput()
    if not shell.GetNumberOfPolys() or shell.GetCellData().GetScalars().GetRange()[1] < 1:
        raise ValueError(f"Section did not produce cap faces for {n:02d}")
    return shell

def render(poly, color, direction, out, section=False):
    ren=vtk.vtkRenderer()
    ren.SetBackground(.965,.969,.971)
    win=vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetSize(1150,870)
    win.SetMultiSamples(4)
    win.AddRenderer(ren)
    normals=vtk.vtkPolyDataNormals()
    normals.SetInputData(poly)
    normals.SplittingOn()
    normals.SetFeatureAngle(39)
    normals.ComputePointNormalsOn()
    mapper=vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    if section:
        lut=vtk.vtkLookupTable()
        lut.SetNumberOfTableValues(3)
        lut.SetTableRange(0,2)
        for i,rgb in enumerate([color,(.91,.58,.24),(.91,.58,.24)]):
            lut.SetTableValue(i,*rgb,1)
        lut.Build()
        mapper.SetLookupTable(lut)
        mapper.SetScalarRange(0,2)
        mapper.SetScalarModeToUseCellData()
        mapper.SetColorModeToMapScalars()
    else:
        mapper.ScalarVisibilityOff()
    actor=vtk.vtkActor()
    actor.SetMapper(mapper)
    prop=actor.GetProperty()
    prop.SetColor(*( (1,1,1) if section else color ))
    prop.SetAmbient(.26); prop.SetDiffuse(.77); prop.SetSpecular(.21); prop.SetSpecularPower(26)
    ren.AddActor(actor)
    camera=ren.GetActiveCamera()
    center=np.array(poly.GetCenter())
    dims=poly.GetBounds()
    diag=np.linalg.norm(np.array(dims[1::2])-dims[::2])
    camera.SetFocalPoint(*center)
    camera.SetPosition(*(center+3*diag*np.array(direction)))
    camera.SetViewUp(0,1,0)
    camera.ParallelProjectionOn()
    # Fit the projected geometry, including long shafts and slender keys.
    look=np.array(direction,dtype=float)
    look/=np.linalg.norm(look)
    right=np.cross([0,1,0],look); right/=np.linalg.norm(right)
    up=np.cross(look,right)
    from vtk.util.numpy_support import vtk_to_numpy
    pts=vtk_to_numpy(poly.GetPoints().GetData())
    xx, yy=(pts-center)@right, (pts-center)@up
    shift=right*((xx.min()+xx.max())/2)+up*((yy.min()+yy.max())/2)
    camera.SetFocalPoint(*(center+shift))
    camera.SetPosition(*(center+shift+3*diag*look))
    camera.SetParallelScale(max(np.ptp(yy)/2,np.ptp(xx)*870/1150/2)*1.16)
    # True silhouettes and sharp creases distinguish faces on monochrome parts.
    outline=vtk.vtkPolyDataSilhouette()
    outline.SetInputData(poly); outline.SetCamera(camera)
    outline.SetEnableFeatureAngle(1); outline.SetFeatureAngle(48)
    outline_map=vtk.vtkPolyDataMapper()
    outline_map.SetInputConnection(outline.GetOutputPort()); outline_map.ScalarVisibilityOff()
    outline_map.SetResolveCoincidentTopologyToPolygonOffset()
    ink=vtk.vtkActor(); ink.SetMapper(outline_map)
    ink.GetProperty().SetColor(.14,.17,.19)
    ink.GetProperty().SetLineWidth(1.0)
    ink.GetProperty().LightingOff()
    ren.AddActor(ink)
    ren.ResetCameraClippingRange()
    win.Render()
    image=vtk.vtkWindowToImageFilter()
    image.SetInput(win); image.ReadFrontBufferOff(); image.Update()
    jpg=vtk.vtkJPEGWriter()
    jpg.SetFileName(str(out)); jpg.SetQuality(95)
    jpg.SetInputConnection(image.GetOutputPort()); jpg.Write()
    win.Finalize()

def write_views(step_folder, output, numbers):
    output.mkdir(exist_ok=True,parents=True)
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal",0)
    gmsh.option.setNumber("General.NumThreads",3)
    try:
        for n in numbers:
            poly=read_boundary(step_folder/f"{n:02d}.stp")
            color=MM_COLORS.get(PARTS[n][2],DEFAULT_COLOR)
            render(poly,color,(1.32,.83,.81),output/f"{n:02d}-iso.jpg")
            render(poly,color,(-1.12,.70,-1.38),output/f"{n:02d}-reverse.jpg")
            if n in SECTION_PARTS:
                cut=cross_section(poly,n)
                render(cut,color,(1.65,.76,.98),output/f"{n:02d}-section.jpg",True)
            print(f"{n:02d}  {poly.GetNumberOfPolys()} triangles",flush=True)
    finally:
        gmsh.finalize()

if __name__=="__main__":
    here=Path(__file__).resolve().parent
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("numbers",nargs="*",type=int)
    p.add_argument("--output",type=Path,default=here/"views")
    args=p.parse_args()
    write_views(here/"STEP",args.output,args.numbers or list(PARTS))
