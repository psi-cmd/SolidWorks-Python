"""SOLIDWORKS Utilities add-in: geometry checks and geometry comparison.

    model.geometry_check(short_edge=1e-4)
    # -> {'short_edges': 0, 'small_faces': 0, 'sliver_faces': 0, 'knife_edges': 0, ...}
    utilities.compare_geometry("bracket_a.SLDPRT", "bracket_b.SLDPRT")
    # -> {'faces': {'unique': (2, 2), 'modified': (4, 4)},
    #     'volumes': {'removed': 0, 'added': 2, 'common': 1},
    #     'volume': (5.8e-06, 6e-06), 'area': (0.0056, 0.00564), 'report': None}

The add-in ships in install\\sldutils (SwLoaderSw.dll) and is loaded from there when it is not
running. Its thickness analysis (IThicknessAnalysis.RunThinAnalysis2 / RunThickAnalysis2) threw
E_FAIL for every option in SOLIDWORKS 2026 and is not wrapped. Lengths m, angles rad.
"""
import html
import math
import os
import re
import shutil
import tempfile

from swpy.build import FeatureError

_PROGID = "Utilities.UtilitiesApp"
_GEOM_CHECK, _GEOM_DIFF = 3, 2            # gtSwTools_e
_ERRORS = {1: "error opening a file", 2: "no document selected", 3: "incorrect file name",
           4: "the documents are the same", 5: "the document is empty", 6: "incompatible file",
           7: "a document of the same name is already open", 8: "the document is open view-only",
           12: "the document is in sketch edit mode", 13: "the report already exists",
           14: "could not create the report folders", 15: "incorrect report path",
           17: "invalid file", 18: "file not found", 19: "no solid bodies"}


def _sw():
    from swpy import documents
    return documents._sw()


def utilities():
    """The SOLIDWORKS Utilities add-in object (IUtilities), loading the add-in if needed."""
    sw = _sw()
    app = sw.GetAddInObject(_PROGID)
    if app is None:
        dll = os.path.join(os.path.dirname(sw.GetExecutablePath() + os.sep), "sldutils", "SwLoaderSw.dll")
        if not os.path.isfile(dll):
            raise FeatureError(f"SOLIDWORKS Utilities is not installed ({dll} missing)")
        sw.LoadAddIn(dll)
        app = sw.GetAddInObject(_PROGID)
        if app is None:
            raise FeatureError(f"SOLIDWORKS Utilities did not load from {dll}")
    return app


def _check(code, what):
    if code:
        raise FeatureError(f"{what}: {_ERRORS.get(code, f'gtError_e {code}')}")


def _tool(kind):
    found, err = utilities().GetToolInterface(kind, 0)
    _check(err, "opening the Utilities tool")
    if found is None:
        raise FeatureError("the Utilities tool is not available")
    return found


def geometry_check(model, *, short_edge=1e-4, small_face=1e-4, sliver=1e-4,
                   knife_angle=math.radians(5)):
    """Geometry check of a part (SOLIDWORKS Utilities, Check Geometry): counts of edges shorter
    than `short_edge`, small faces (every edge shorter than `small_face`), sliver faces (area below
    w * (perimeter / 2 - w) for w = `sliver`), knife edges and knife vertices (faces meeting at an
    angle below `knife_angle`, rad), discontinuous edges and faces (not G1 continuous)."""
    if min(short_edge, small_face, sliver) <= 0 or not 0 < knife_angle < math.pi:
        raise ValueError("lengths must be positive and the knife angle in (0, 180 deg)")
    from swpy import documents
    documents.activate(model)
    model.doc.ClearSelection2(True)
    tool = _tool(_GEOM_CHECK)
    _check(tool.Init(), "starting the geometry check")
    deg = math.degrees(knife_angle)    # the tool takes degrees (verified with a 3 deg wedge)
    try:
        out = {}
        for key, call in (("short_edges", lambda: tool.GetShortEdgesCount(float(short_edge), 0)),
                          ("small_faces", lambda: tool.GetSmallFacesCount(float(small_face), 0)),
                          ("sliver_faces", lambda: tool.GetSliverFacesCount(float(sliver), 0)),
                          ("knife_edges", lambda: tool.GetKnifeEdgesCount(deg, 0)),
                          ("knife_vertices", lambda: tool.GetKnifeVerticesCount(deg, 0)),
                          ("discontinuous_edges", lambda: tool.GetDiscontinuousEdgesCount(0)),
                          ("discontinuous_faces", lambda: tool.GetDiscontinuousFacesCount(0))):
            n, err = call()
            _check(err, f"counting {key.replace('_', ' ')}")
            out[key] = int(n)
        return out
    finally:
        tool.Close()


_SCALE = {"mm": 1e-3, "cm": 1e-2, "m": 1.0, "in": 0.0254, "ft": 0.3048, "um": 1e-6}


def _report_text(path):
    raw = open(path, "rb").read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "ignore")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))


def _pair(text, label, power):
    num = r"(-?[\d,]*\.?\d+(?:[eE][-+]?\d+)?)\s*([a-z]+)\^" + str(power)
    m = re.search(re.escape(label) + r" " + num + r" " + num, text)
    if not m:
        raise FeatureError(f"no {label} in the comparison report")
    return tuple(float(m.group(i).replace(",", "")) * _SCALE[m.group(i + 1)] ** power for i in (1, 3))


def _parse_compare(text):
    def count(pattern):
        m = re.search(pattern, text)
        if not m:
            raise FeatureError(f"the comparison report has no {pattern!r}")
        return tuple(int(g) for g in m.groups())
    return {"faces": {"unique": count(r"Unique Face\(s\) (\d+) (\d+)"),
                      "modified": count(r"Modified Face\(s\) (\d+) (\d+)")},
            "volumes": {"removed": count(r"Material Removed (\d+)")[0],
                        "added": count(r"Material Added (\d+)")[0],
                        "common": count(r"Common Volume\(s\) (\d+)")[0]},
            "area": _pair(text, "Surface Area", 2), "volume": _pair(text, "Volume", 3)}


def _long_path(path):
    """Expand 8.3 short names (LONGNA~1) in an existing path's existing part."""
    if os.name != "nt" or "~" not in path:
        return path
    import ctypes
    head, tail = path, ""
    while head and not os.path.exists(head):
        head, part = os.path.split(head)
        tail = os.path.join(part, tail) if tail else part
    buf = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.kernel32.GetLongPathNameW(head, buf, len(buf)):
        head = buf.value
    return os.path.join(head, tail) if tail else head


def _path(doc_or_path, label):
    path = doc_or_path if isinstance(doc_or_path, str) else doc_or_path.doc.GetPathName()
    if not path:
        raise ValueError(f"save the {label} part first")
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return path


def compare_geometry(reference, modified, *, reference_config="", modified_config="", report=None):
    """Compare the geometry of two parts (Models or paths of saved parts; SOLIDWORKS Utilities,
    Compare Geometry, faces and volumes): {'faces': {'unique': (ref, mod), 'modified': (ref, mod)},
    'volumes': {'removed', 'added', 'common'} (region counts), 'area': (ref, mod) m2, 'volume':
    (ref, mod) m3, 'report': the report folder or None}. report: a new folder (it must not exist)
    to keep the HTML report in (default: read and deleted). The same file twice raises ValueError."""
    ref, mod = _path(reference, "reference"), _path(modified, "modified")
    if os.path.normcase(ref) == os.path.normcase(mod) and reference_config == modified_config:
        raise ValueError("compare two different parts (or configurations)")
    # The report folder must not exist yet: into an existing (even empty) folder the tool wrote
    # nothing, or showed "Could not generate report" over and over, hanging SOLIDWORKS.
    if report and os.path.exists(report):
        raise ValueError(f"the report folder {report} exists; give a new folder")
    scratch = None if report else tempfile.mkdtemp(prefix="swpy_compare_")
    folder = _long_path(os.path.abspath(report) if report else os.path.join(scratch, "report"))
    tool = _tool(_GEOM_DIFF)
    try:
        err, vol_status, face_status = tool.CompareGeometry3(
            ref, reference_config, mod, modified_config, 2, 2, folder, False, True, 0, 0)
        _check(err, "comparing the geometry")
        details = os.path.join(folder, "gtReport", "details.htm")
        if not os.path.isfile(details):
            raise FeatureError(f"the comparison wrote no report (volume status {vol_status}, "
                               f"face status {face_status})")
        out = _parse_compare(_report_text(details))
    finally:
        tool.Close()
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    out["report"] = folder if report else None
    return out
