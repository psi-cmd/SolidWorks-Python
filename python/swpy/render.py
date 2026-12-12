"""Cameras, scenes and lights; rendering where a renderer is installed.

    model.add_camera((0, .2, .3), target=(0, 0, 0), name="Front high")   # m; the view looks through it
    model.view_camera("Front high")          # {'position', 'direction'} read from the view
    model.set_scene("Plain White")           # a scene file (.p2s) by name or path
    model.set_scene(background=(1, 1, 1))    # plain background colour, 0..1 RGB
    model.set_scene(gradient=((.8, .9, 1), (1, 1, 1)))
    model.reset_scene()                      # back to the default scene
    model.render("shot.png")                 # needs PhotoView 360 (gone from SOLIDWORKS 2024 on)

Camera traps: a camera's own getters keep the values it was created with (position, view
vector), and InsertCamera ignores the definition GetCameraDefinition hands out, so a camera is
made first and then aimed; its position is checked through the view (IModelView.Camera after
SetCameraByName), which reads it correctly. Field of view cannot be set (CameraClass throws
NotImplemented). Colours are 0xBBGGRR integers natively.
"""

import glob
import math
import os

from swpy.build import FeatureError

__all__ = ["add_camera", "cameras", "view_camera", "scene", "set_scene", "reset_scene", "lights",
           "render", "renderer_available"]

_BACKGROUND = {0: "none", 1: "plain", 2: "gradient", 3: "image", 4: "environment", 5: "colour"}


def _sw():
    from swpy import documents
    return documents._sw()


def _point(value, label):
    try:
        x, y, z = (float(v) for v in value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be (x, y, z) in m, got {value!r}") from None
    return x, y, z


def _rgb_int(rgb, label):
    try:
        r, g, b = (float(v) for v in rgb)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be (r, g, b) in 0..1, got {rgb!r}") from None
    if not all(0.0 <= v <= 1.0 for v in (r, g, b)):
        raise ValueError(f"{label} must be (r, g, b) in 0..1, got {rgb!r}")
    return round(r * 255) | round(g * 255) << 8 | round(b * 255) << 16


def _rgb(value):
    value = int(value)
    return tuple(round(((value >> s) & 0xFF) / 255, 3) for s in (0, 8, 16))


# ---------------------------------------------------------------- cameras

def cameras(model):
    """Names of the document's cameras."""
    return [f.Name for f in model.doc.FeatureManager.GetFeatures(False) or []
            if f.GetTypeName2() == "CameraFeature"]


def _look(model):
    from swpy._interop import sldworks
    view = model.doc.ActiveView
    camera = sldworks.ICamera(view.Camera)
    o = list(view.Orientation3.ArrayData)
    return {"position": tuple(camera.GetPositionCartesian(0, 0, 0)),
            "direction": (-o[2], -o[5], -o[8])}


def view_camera(model, name):
    """Look through a camera. Returns {'position' (m), 'direction' (unit, eye towards target)}."""
    if name not in cameras(model):
        raise ValueError(f"no camera {name!r}; cameras: {cameras(model)}")
    view = model.doc.ActiveView
    if view is None:
        raise FeatureError("the document has no view to look through a camera")
    view.SetCameraByName(name)
    return _look(model)


def add_camera(model, position, target=(0.0, 0.0, 0.0), *, name=None):
    """Add a camera at `position` aimed at `target` (both m, model coordinates) and look through
    it; the position and direction are checked through the view. Returns the camera's name."""
    eye, aim = _point(position, "position"), _point(target, "target")
    line = [e - a for e, a in zip(eye, aim)]
    distance = math.sqrt(sum(v * v for v in line))
    if distance < 1e-6:
        raise ValueError("position and target must differ")
    if abs(line[1]) / distance > 0.9999:
        line[2] += distance * 1e-3          # straight down or up has no defined up vector
        eye = (eye[0], eye[1], eye[2] + distance * 1e-3)
    if name is not None and name in cameras(model):
        raise ValueError(f"a camera {name!r} exists")
    from swpy import documents
    from swpy._interop import sldworks
    feature = model.doc.Extension.InsertCamera()
    if feature is None:
        raise FeatureError("InsertCamera returned nothing")
    camera = sldworks.ICamera(feature)
    camera.Type = 1                                  # swCameraType_AimedAtTarget
    camera.TargetPointPosition = documents._sw().GetMathUtility().CreatePoint(list(aim))
    camera.PositionType = 1                          # swCameraPosition_Cartesian
    camera.SetPositionCartesian(*eye)
    feature = sldworks.IFeature(feature)
    if name is not None:
        feature.Name = name
        if feature.Name != name:
            raise FeatureError(f"the camera could not be named {name!r} (got {feature.Name!r})")
    model.doc.EditRebuild3()
    seen = view_camera(model, feature.Name)
    want = [-v / distance for v in line]
    if max(abs(a - b) for a, b in zip(seen["position"], eye)) > 1e-6 or \
            max(abs(a - b) for a, b in zip(seen["direction"], want)) > 1e-3:
        raise FeatureError(f"camera {feature.Name} looks from {seen['position']} along "
                           f"{seen['direction']}, not from {eye} along {tuple(want)}")
    return feature.Name


# ---------------------------------------------------------------- scenes

def _scene(model):
    from swpy._interop import sldworks
    found = model.doc.GetActiveConfiguration().GetScene()
    if found is None:
        raise FeatureError("the active configuration has no scene")
    return sldworks.ISwScene(found)


def scene(model):
    """The active configuration's scene: {'file', 'background' ('plain', 'gradient', 'image',
    'environment' ...), 'top', 'bottom' (0..1 RGB of the plain / gradient colours),
    'floor_shadows', 'floor_reflections'}."""
    s = _scene(model)
    found = s.GetP2SFileName("")
    return {"file": found[-1] if isinstance(found, tuple) else found,
            "background": _BACKGROUND.get(s.BackgroundType, s.BackgroundType),
            "top": _rgb(s.BackgroundTopGradientColor), "bottom": _rgb(s.BackgroundBottomGradientColor),
            "floor_shadows": bool(s.FloorShadows), "floor_reflections": bool(s.FloorReflections)}


def _scene_file(name):
    if os.path.isfile(name):
        return os.path.abspath(name)
    root = os.path.join(os.path.dirname(_sw().GetExecutablePath() + os.sep), "data", "graphics", "scenes")
    stem = os.path.splitext(os.path.basename(name))[0].lower()
    found = [f for f in glob.glob(os.path.join(root, "**", "*.p2s"), recursive=True)
             if os.path.splitext(os.path.basename(f))[0].lower() == stem]
    if not found:
        known = sorted(os.path.splitext(os.path.basename(f))[0]
                       for f in glob.glob(os.path.join(root, "**", "*.p2s"), recursive=True))
        raise ValueError(f"no scene {name!r}; scenes under {root}: {known}")
    return found[0]


def set_scene(model, file=None, *, background=None, gradient=None, floor_shadows=None):
    """Apply a scene file (.p2s path, or the name of one SOLIDWORKS ships such as 'Plain White'),
    then optionally a plain `background` colour or a `gradient` (top, bottom) - 0..1 RGB - and
    floor shadows on or off. Returns scene()."""
    if background is not None and gradient is not None:
        raise ValueError("give background= or gradient=, not both")
    plain = _rgb_int(background, "background") if background is not None else None
    if gradient is not None:
        try:
            top, bottom = gradient
        except (TypeError, ValueError):
            raise ValueError("gradient must be ((r, g, b) top, (r, g, b) bottom)") from None
        top, bottom = _rgb_int(top, "gradient top"), _rgb_int(bottom, "gradient bottom")
    if file is None and plain is None and gradient is None and floor_shadows is None:
        raise ValueError("nothing to set: give a scene file, background=, gradient= or floor_shadows=")
    if file is not None:
        path = _scene_file(file)
        if not model.doc.Extension.InsertScene(path):
            raise FeatureError(f"InsertScene refused {path}")
        if os.path.normcase(scene(model)["file"] or "") != os.path.normcase(path):
            raise FeatureError(f"the scene reads {scene(model)['file']}, not {path}")
    if plain is not None or gradient is not None or floor_shadows is not None:
        s = _scene(model)
        if plain is not None:
            s.BackgroundType = 1
            s.BackgroundTopGradientColor = plain
        if gradient is not None:
            s.BackgroundType = 2
            s.BackgroundTopGradientColor, s.BackgroundBottomGradientColor = top, bottom
        if floor_shadows is not None:
            s.FloorShadows = bool(floor_shadows)
        s.Modify()
        s = _scene(model)
        if plain is not None and (s.BackgroundType != 1 or s.BackgroundTopGradientColor != plain):
            raise FeatureError("the plain background did not take")
        if gradient is not None and (s.BackgroundType != 2 or s.BackgroundTopGradientColor != top
                                     or s.BackgroundBottomGradientColor != bottom):
            raise FeatureError("the gradient background did not take")
        if floor_shadows is not None and bool(s.FloorShadows) != bool(floor_shadows):
            raise FeatureError("floor shadows did not change")
    model.doc.GraphicsRedraw2()
    return scene(model)


def reset_scene(model):
    """Go back to SOLIDWORKS' default scene."""
    model.doc.Extension.DeleteScene()
    model.doc.GraphicsRedraw2()
    return scene(model)


def lights(model):
    """Light sources: [{'id', 'name'}] (name as the FeatureManager shows it)."""
    doc = model.doc
    return [{"id": i, "name": doc.get_LightSourceUserName(i)} for i in range(doc.GetLightSourceCount())]


# ---------------------------------------------------------------- rendering

def zebra(model, on=True, *, stripes=None, ratio=None, colors=None):
    """Zebra stripes on the model view (on / off), with `stripes` (the stripe count, 1 or more),
    `ratio` (the share of the light stripe, 0-1) and `colors` ((r, g, b), (r, g, b)) 0-1 for the
    two stripes. Returns the settings read back: {'on', 'stripes', 'ratio', 'colors'}."""
    if stripes is not None and not stripes >= 1:
        raise ValueError("stripes must be at least 1")
    if ratio is not None and not 0 < ratio < 1:
        raise ValueError("ratio must be between 0 and 1")
    if colors is not None:
        if len(colors) != 2:
            raise ValueError("colors are two (r, g, b) triples")
        colors = [_rgb_int(c, "zebra colour") for c in colors]
    doc = model.doc
    size, share, c1, c2 = doc.GetZebraStripeData(0.0, 0.0, 0, 0)
    if stripes is not None or ratio is not None or colors is not None:
        size = float(stripes) if stripes is not None else size
        share = float(ratio) if ratio is not None else share
        c1, c2 = colors if colors is not None else (c1, c2)
        doc.SetZebraStripeData(size, share, c1, c2)
    view = doc.ActiveView
    view.DisplayZebraStripes = bool(on)
    doc.GraphicsRedraw2()
    size, share, c1, c2 = doc.GetZebraStripeData(0.0, 0.0, 0, 0)
    got = {"on": bool(view.DisplayZebraStripes), "stripes": size, "ratio": share,
           "colors": (_rgb(c1), _rgb(c2))}
    if got["on"] != bool(on) or (stripes is not None and abs(size - stripes) > 1e-9) or \
            (ratio is not None and abs(share - ratio) > 1e-9):
        raise FeatureError(f"zebra stripe settings read back {got}")
    return got


def _renderer():
    return _sw().GetRayTraceRenderer(1)              # swRayTraceRenderType_e.swPhotoView


def renderer_available():
    """True when a PhotoView 360 renderer answers (SOLIDWORKS 2023 and earlier, add-in loaded)."""
    return _renderer() is not None


def render(model, path, *, width=1920, height=1080, quality="good"):
    """Render the active view to an image with PhotoView 360. SOLIDWORKS 2024 and later do not
    have PhotoView 360 (Visualize is a separate program): then this raises, and export() of a
    shaded image is the fallback."""
    qualities = {"good": 0, "better": 1, "best": 2, "maximum": 3}
    if quality not in qualities:
        raise ValueError(f"quality must be one of {sorted(qualities)}")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width and height must be > 0 pixels")
    renderer = _renderer()
    if renderer is None:
        raise FeatureError("no PhotoView 360 renderer in this SOLIDWORKS (removed in 2024; use "
                           "SOLIDWORKS Visualize, or model.export(path) for a shaded image)")
    path = os.path.abspath(path)
    options = renderer.RayTraceRendererOptions
    options.FinalRenderQuality = qualities[quality]
    options.UseSolidWorksViewAspectRatio = False
    options.ImageWidth, options.ImageHeight = int(width), int(height)
    try:
        renderer.RenderToFile(path, 0, 0)
    finally:
        renderer.CloseRayTraceRender()
    if not os.path.isfile(path):
        raise FeatureError(f"the renderer wrote no {path}")
    return path
