"""SOLIDWORKS Design Checker: check the active document against a standards file.

    model.design_check("gb")
    # -> {'failures': {'critical': 0, 'high': 5, 'medium': 0, 'low': 0},
    #     'checks': [{'name': "Document's Dimensioning Standard Check", 'type': 101,
    #                 'criticality': 'high', 'failures': 1, 'passed': False}, ...], 'report': None}

Standards: a .swstd file, or the name of one shipped in install\\dsgnchk\\Data (ansi, bsi, din, gb,
gost, iso, jis). The add-in is loaded from install\\dsgnchk\\Dsgnchku.dll when not running. Its
interactive calls (CreateChecksFromSWFile, CheckAgainstExistingFile) open Check Builder and wait
for the user, so they are not wrapped.
"""
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET

from swpy.build import FeatureError

_PROGID = "SWDesignChecker.SWDesignCheck"
LEVELS = ("critical", "high", "medium", "low")      # Criticality 0-3 and the summary order
_ERRORS = {1: "the report already exists", 2: "could not create the report folder",
           3: "no active document", 4: "the standards file does not exist"}


def _sw():
    from swpy import documents
    return documents._sw()


def _install():
    return os.path.dirname(_sw().GetExecutablePath() + os.sep)


def design_checker():
    """The SOLIDWORKS Design Checker add-in object (ISWDesignCheck), loading it if needed."""
    sw = _sw()
    app = sw.GetAddInObject(_PROGID)
    if app is None:
        dll = os.path.join(_install(), "dsgnchk", "Dsgnchku.dll")
        if not os.path.isfile(dll):
            raise FeatureError(f"SOLIDWORKS Design Checker is not installed ({dll} missing)")
        sw.LoadAddIn(dll)
        app = sw.GetAddInObject(_PROGID)
        if app is None:
            raise FeatureError(f"SOLIDWORKS Design Checker did not load from {dll}")
    return app


def standards():
    """Names of the standards files shipped with Design Checker."""
    folder = os.path.join(_install(), "dsgnchk", "Data")
    return sorted(os.path.splitext(f)[0].lower() for f in os.listdir(folder) if f.lower().endswith(".swstd"))


def _standard(standard):
    if os.path.splitext(standard)[1].lower() == ".swstd":
        path = os.path.abspath(standard)
    else:
        path = os.path.join(_install(), "dsgnchk", "Data", standard.lower() + ".swstd")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no standards file {path} (shipped: {', '.join(standards())})")
    return path


def _parse_report(path):
    root = ET.parse(path).getroot()
    checks = []
    for check in root.findall("Check"):
        summary = check.find("Result/Summary")
        failures = int(summary.get("FailureCnt", "0")) if summary is not None else 0
        level = int(check.get("Criticality", "1"))
        checks.append({"name": check.get("Name"), "type": int(check.get("Type", "0")),
                       "criticality": LEVELS[level] if 0 <= level < 4 else str(level),
                       "failures": failures, "passed": failures == 0})
    return checks


def _counts(text):
    parts = [int(x) for x in str(text).split("@") if x.strip()]
    if len(parts) not in (4, 8):
        raise FeatureError(f"unexpected Design Checker summary {text!r}")
    return [dict(zip(LEVELS, parts[k:k + 4])) for k in range(0, len(parts), 4)]


def design_check(model, standard="gb", *, report=None):
    """Check `model` (made the active document) against a Design Checker standard: a shipped name
    (see `standards()`: gb, iso, ansi ...) or a .swstd path. The document is not changed: Design
    Checker's auto-correct shows a modal "Failed to Auto Correct" box for every check it cannot fix
    and waits for OK, so it is not offered.
    Returns {'failures': {level: count}, 'checks': [{'name', 'type', 'criticality', 'failures',
    'passed'}], 'report': folder or None}; levels are 'critical', 'high', 'medium', 'low'.
    report: a new folder to keep the XML report in (default: read and deleted)."""
    std = _standard(standard)
    if report and os.path.exists(report):
        raise ValueError(f"the report folder {report} exists; give a new folder")
    from swpy import documents
    documents.activate(model)
    model.doc.ClearSelection2(True)
    scratch = None if report else tempfile.mkdtemp(prefix="swpy_designcheck_")
    folder = os.path.abspath(report) if report else os.path.join(scratch, "check")
    try:
        err, _, summary = design_checker().RunDesignCheck5(std, folder, False, True, False, 0, "")
        if err:
            raise FeatureError(f"Design Checker: {_ERRORS.get(err, f'dsgnchkError_e {err}')}")
        xml = os.path.join(folder, "Report", "SWDCReport.xml")
        if not os.path.isfile(xml):
            raise FeatureError(f"Design Checker wrote no report (summary {summary!r})")
        checks = _parse_report(xml)
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return {"failures": _counts(summary)[0], "checks": checks, "report": folder if report else None}
