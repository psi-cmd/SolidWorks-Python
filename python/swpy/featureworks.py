"""FeatureWorks: turn an imported (dumb) body into SOLIDWORKS features.

    part = Model.import_file("bracket.step")
    part.recognize_features()            # extrudes, revolves, holes, fillets/chamfers ...
    # -> ['Sketch1', 'Boss-Extrude1', ...]; the imported body feature is replaced

The add-in ships with SOLIDWORKS (install\\fworks\\fworks.dll) but is not registered in SOLIDWORKS
2026, so it is loaded by path when GetAddInObject has none (only then: LoadAddIn on a loaded
add-in unloads it, as seen with Simulation). Recognition works on the active document; while it
runs the imported body disappears from the tree until CreateFeatures builds the features.
"""

import os

from swpy.build import FeatureError

__all__ = ["featureworks", "recognize_features", "RECOGNIZE"]

RECOGNIZE = {"extrude": 0x1, "volume": 0x2, "revolve": 0x4, "holes": 0x8, "fillets": 0x10,
             "ribs": 0x20, "base_flange": 0x40, "sketched_bend": 0x80, "edge_flange": 0x100,
             "hem": 0x200}
_DEFAULT = ("extrude", "revolve", "holes", "fillets")
_FIX_SKETCHES = 0x1          # fwAddConstraintsToSketch
_ALLOW_ERRORS = 0x2          # fwAllowFailFeatureCreation
_PROGID = "FeatureWorks.FeatureWorksApp"


def _sw():
    from swpy import documents
    return documents._sw()


def featureworks():
    """The IFeatureWorksApp object, loading the add-in from the install folder if needed."""
    sw = _sw()
    app = sw.GetAddInObject(_PROGID)
    if app is None:
        dll = os.path.join(os.path.dirname(sw.GetExecutablePath() + os.sep), "fworks", "fworks.dll")
        if not os.path.isfile(dll):
            raise FeatureError(f"FeatureWorks is not installed ({dll} missing)")
        sw.LoadAddIn(dll)
        app = sw.GetAddInObject(_PROGID)
        if app is None:
            raise FeatureError(f"FeatureWorks did not load from {dll}")
    return app


def _tree(model):
    return [(f.Name, f.GetTypeName2()) for f in model.doc.FeatureManager.GetFeatures(False) or []]


def recognize_features(model, kinds=_DEFAULT, *, fix_sketches=False, allow_errors=False):
    """Recognize features on an imported part's body and build them (FeatureWorks automatic
    recognition). kinds: names from RECOGNIZE (extrude, volume, revolve, holes, fillets, ribs and
    the sheet-metal base_flange, sketched_bend, edge_flange, hem). fix_sketches=True fully defines
    the new sketches with Fix relations; allow_errors=True keeps features that rebuild with errors.
    The volume is checked against the imported body's. Returns the new features' names."""
    if isinstance(kinds, str):
        kinds = [kinds]
    kinds = list(kinds)
    bad = [k for k in kinds if k not in RECOGNIZE]
    if bad or not kinds:
        raise ValueError(f"kinds must be names from {sorted(RECOGNIZE)}, got {kinds!r}")
    options = 0
    for k in kinds:
        options |= RECOGNIZE[k]
    from swpy import documents
    doc = model.doc
    if doc.GetType() != 1:
        raise ValueError("FeatureWorks works on parts")
    before = _tree(model)
    if not any(t == "BaseBody" for _, t in before):
        raise ValueError("the part has no imported body (BaseBody feature) to recognize")
    app = featureworks()
    documents.activate(model)
    doc.ClearSelection2(True)
    volume = model.mass_properties()["volume"]
    found = app.RecognizeFeatureAutomatic(options)
    if not found:
        raise FeatureError(f"FeatureWorks recognized no {', '.join(kinds)} features")
    flags = (_FIX_SKETCHES if fix_sketches else 0) | (_ALLOW_ERRORS if allow_errors else 0)
    if not app.CreateFeatures(flags):
        raise FeatureError(f"FeatureWorks recognized {found} feature(s) but could not create them "
                           f"(allow_errors=True keeps features with rebuild errors)")
    doc.ForceRebuild3(False)
    doc.ClearSelection2(True)
    old = {name for name, _ in before}
    new = [name for name, _ in _tree(model) if name not in old]
    if any(t == "BaseBody" for _, t in _tree(model)) or not new:
        raise FeatureError(f"the imported body is still there or nothing was built (new: {new})")
    after = model.mass_properties()["volume"]
    if abs(after - volume) > 1e-6 * max(volume, 1e-12):
        raise FeatureError(f"the recognized features have volume {after}, the body had {volume}")
    return new
