# SwPy — headless runtime fork

A fork of [muerus/SolidWorks-Python](https://github.com/muerus/SolidWorks-Python), retaining embedded CPython and the native SolidWorks COM API. This branch removes the task-pane/launcher requirement and adds targeted COM interoperability fixes for arbitrary in-process Python execution. It can be driven by Host or another COM client. The original IDE-oriented documentation and source history remain available upstream.

## Runtime contract

- Windows x64, .NET Framework 4.8+, installed SOLIDWORKS, base x64 CPython 3.11–3.14 (tested: 2026 SP4.1 and CPython 3.11.9).
- DLL: `HostSolidWorks.Runtime.Probe2.dll`; ProgID: `HostSolidWorks.RuntimeProbe2`; CLSID: `{8E2D37B6-524E-49CB-B018-89AC1A56A635}`. The historical names are retained for compatibility.
- `ISldWorks.GetAddInObject(PROGID)` exposes `Version()`, `Execute(session, code)` and `Inspect(method, json)`. Execute returns JSON with ok/stdout/result/value/error; named sessions persist. Code executes on the application's main thread.
- The runtime is headless; do not load upstream SwPy alongside it in the same application. Restart SOLIDWORKS to change an already loaded assembly or Python interpreter.
- The Python package directory is beside the DLL (`python/swpy/`). Python is found via adjacent `python-home.txt` (base Python home), then `SWPY_PYTHON_HOME`, then PEP 514 registration. No bundled CPython.
- DLL registration is per user and SOLIDWORKS must run non-elevated as that user. The observed SW 2026 SP4.1 CodeBase length limit is 129 UTF-16 code units, including file:///; use a short absolute path.

## Obtain a runtime

[Release archives](https://github.com/psi-cmd/SolidWorks-Python/releases) contain the managed add-in, Python.Runtime.dll, Python package, licenses, register.ps1 and manifest. No proprietary SolidWorks interop DLLs or CPython are distributed. Match the manifest's full interop assembly identities against the installed SolidWorks libraries before use. A release built against one SolidWorks version is not presumed compatible with another.

Alternatively build from this source revision with Git, .NET SDK/net48 targeting support, NuGet and installed SolidWorks. Example (optional ordinary development commands):

```powershell
dotnet build src/SwPy.AddIn/SwPy.AddIn.csproj -c Release "-p:SwInstallDir=D:/SOLIDWORKS Corp/SOLIDWORKS" -o dist/local
# Or create the same archive format as the releases:
pwsh -File tools/package.ps1 -SwInstallDir "D:/SOLIDWORKS Corp/SOLIDWORKS" -Label sw2026-sp4.1
```

Use an existing compatible build, or stage the extracted runtime to a short writable directory. Add the required matching interop DLLs from the installed SOLIDWORKS directory or its api/redist subdirectory. For a direct source build they are already in the build output. If needed, write a base CPython home in python-home.txt (UTF-8). Register the actual runtime DLL, e.g.:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/register.ps1 -Dll "$env:LOCALAPPDATA/Host/sw/rt3/HostSolidWorks.Runtime.Probe2.dll"
```

This is an example, not a required installer workflow. Do not register a new runtime over an already loaded one and expect the active process to change. Check the local log at %LOCALAPPDATA%/HostSolidWorks/logs/swpy.log if loading or initialization fails.

From another Python process, use the existing client (pywin32 required only in this external client):

```python
from swpy.client import connect
sw = connect()
print(sw.eval("import os; os.getpid()"))
```

Or use any COM client with the three methods above. The runtime itself does not depend on pywin32.

## Native COM compatibility

The proxy automatically uses SAFEARRAY(VT_DISPATCH) for the first argument of ISketchRelationManager.AddRelation, IModelDocExtension.MultiSelect2 and ISelectionMgr.AddSelectionListObjects. Other arrays retain upstream conversion. SW 2026 SP4.1 crashed reproducibly on AddRelation with SAFEARRAY(VT_VARIANT), both with and without a preceding coincident constraint. Dispatch arrays succeeded.

```python
from swpy.com import dispatch_array
from swpy.compat import PersistentReference, safe_entity, selection_scope

sketch.RelationManager.AddRelation([point, line], 12)
# Explicit typed array for other APIs, where documented:
items = dispatch_array([point, line])

ref = PersistentReference(doc, feature)
model.rebuild()
feature = ref.resolve()
face = safe_entity(face)

with selection_scope(doc, [face]) as manager:
    pass  # call an API that consumes the system selection list
```

Raw CLR interfaces bypass the proxy conversion. Persistent references and safe entities cannot restore deleted topology; no automatic geometry guessing or mutation retry. System selection is distinct from UI selection. Selection scopes restore on normal/exceptional exit; nested scopes and application termination are not covered. The pre-2020 restoration branch is untested.

Design references: [xCAD](https://github.com/xarial/xcad/tree/f9feb293f74576a6a5dbb3ffcca99502e0a257ed) (SelectionGroup, SwFeature, SwEntity) and [SolidDNA](https://github.com/CAD-Booster/SolidDNA/tree/d4d6cc995530bd8b6c9cc6e6c82c04f00d1f52b5) (dispatch helper, shared RCW lifecycle). No dependency on either framework.

## Tests and documentation

The upstream Python API guide is in [docs/guide](docs/guide); IDE, launcher, bundled Python and original ProgID instructions do not apply on this branch. Native compatibility tests: with a compatible runtime loaded and no other unsaved work, run `python -m pytest tests/test_compat.py tests/test_com.py -q` (external Python with pywin32 and pytest). Set SWPY_ADDIN_DLL to the registered runtime if needed. Other inherited tests for the omitted IDE/launcher are not applicable.

MIT; original copyright and license preserved. See [LICENSE](LICENSE).
