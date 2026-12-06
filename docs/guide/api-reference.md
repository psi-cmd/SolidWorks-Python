# API reference

All names below are SI-based. In editor scripts the most used ones are predefined (see
[Scripting basics](03-scripting-basics.md)); elsewhere import them from their module.

* [`swpy.units`](#swpyunits) - units and conversion
* [`swpy.model`](#swpymodel) - `Model`, queries, `Vec`, `Planes`, `Dims`, `Globals`
* [`swpy.com`](#swpycom) - auto-typed proxies over SOLIDWORKS objects
* [`swpy._interop`](#interop-sldworks-and-swconst) - `sldworks` casts and `swconst` enums
* [`swpy.events`](#swpyevents) - event handlers
* [`swpy.ui`](#swpyui) - progress bar, messages, dialogs
* [`swpy.packages`](#swpypackages) - `# r:` requirements
* [`swpy.client`](#swpyclient) - remote control from another Python

---

## swpy.units

Unit factors: multiply to convert **to** SI, divide (or use `to`) to convert **from** SI.

| Name | Value | | Name | Value |
|---|---|---|---|---|
| `m` | 1.0 | | `rad` | 1.0 |
| `cm` | 0.01 | | `deg` | π / 180 |
| `mm` | 0.001 | | `kg` | 1.0 |
| `um` | 1e-6 | | `g` | 0.001 |
| `inch` | 0.0254 | | `lb` | 0.45359237 |
| `ft` | 0.3048 | | | |

### `to(value, unit)`
Convert an SI value to `unit`: `to(0.05, mm) -> 50.0`. Works with derived units: `to(area, mm**2)`.

### `EQUATION_UNITS`
`{"mm": mm, "cm": cm, "m": m, "in": inch, "ft": ft, "deg": deg, "rad": rad, "um": um}` - unit suffixes
understood in equation-manager expressions.

---

## swpy.model

### `class Model(doc)`
Pythonic wrapper around an `IModelDoc2` (a proxy or a raw COM object). In scripts, `model` is
`Model(doc)` for the active document.

| Member | Description |
|---|---|
| `doc` | The wrapped document (auto-typed proxy) |
| `title` | Window title, e.g. `'Part1'` |
| `dims` | [`Dims`](#class-dims) - dimensions by full name |
| `globals` | [`Globals`](#class-globals) - equation-manager global variables |
| `props` | [`Props`](#class-props) - custom properties (`props.config(name)` for a configuration) |
| `mass` | `dict` with `mass` (kg), `volume` (m³), `area` (m²), `center` (`Vec`), `density` (kg/m³) |
| `bodies(solid=True)` | Solid bodies (or surface bodies with `solid=False`) of a part, as `IBody2` |
| `faces` | [`Faces`](#class-faces) query over all faces of all solid bodies |
| `edges` | [`Edges`](#class-edges) query over all edges of all solid bodies |
| `features()` | All features in tree order (`IFeature`), including hidden system features |
| `feature(name)` | Feature by name, or `None` |
| `planes` | [`Planes`](#class-planes) - the default Front/Top/Right planes by position |
| `is_part`, `is_assembly`, `is_drawing`, `path` | Document type and file path |
| `rebuild(force=False)` | Rebuild changed features (`EditRebuild3`); `force=True` rebuilds all (`ForceRebuild3`) |
| `problems(rebuild=True)` | Features with rebuild errors or warnings (What's Wrong), with SOLIDWORKS' messages: `[{"feature", "type", "code", "error", "warning", "messages"}]`; `[]` for a clean model. `rebuild=True` force-rebuilds first |
| `sketch(on)` | `with model.sketch(plane_or_face) as s:` - a [`Sketch`](#class-sketch) |
| `extrude(sketch, depth, reverse=False, both=False, merge=True, draft=0)` | Boss-extrude |
| `cut(sketch, depth=None, reverse=None, both=False)` | Cut-extrude (`depth=None`: through all; `reverse=None` tries the sketch normal, then the other direction) |
| `revolve(sketch, angle=None, cut=False, merge=True)` | Revolve around the sketch's centerline |
| `fillet(edges, radius)` / `chamfer(edges, distance, angle=None)` | Edge features |
| `shell(faces, thickness, outward=False)` | Shell |
| `simple_hole(face, point, diameter, depth=None)` | Native simple hole (not Hole Wizard) |
| `hole(face, points, size, *, kind="tap", standard="GB", depth=None, drill_depth=None, fit="normal", fastener=None)`, `cosmetic_thread(edge, size, *, depth=None, standard="GB")` | Hole Wizard holes (`tap`, `clearance`, `cbore`, `csink`) and cosmetic threads, sized from the native tables and checked on the model ([swpy.holes](#swpyholes)) |
| `components(top_level=True)`, `component(name)`, `add_component(path, at, config)` | Assembly components |
| `mate(a, b, kind, align, flip, distance, angle, ratio=None)`, `mates()`, `component_planes(component)` | Mates (`kind="gear"` with `ratio=(teeth_a, teeth_b)`) |
| `bom(top_level=True)` | Bill of materials |
| `interference(coincident=False)` | Assembly interference detection: `[{"components", "volume"}]`, largest first |
| `neighbours(within=2e-3, *, contact=1e-6, patches=False, fit_depth=1e-3, facing=1e-3)` | Component pairs within `within` (m): kind overlap/contact/gap, closest distance, points, face type at each point (plane normal / cylinder axis and origin), nearest first; `patches=True` lists for touching pairs the faces lying on each other ("patches", planes with an "outline"), curved faces touching along a line ("lines"), on overlaps the faces pushed into each other by up to `fit_depth` ("fits"), and on every row the faces facing each other across up to `facing` ("gaps") |
| `create_drawing(template=None, views="standard", *, units=None)`, `add_view(...)`, `add_sheet(name, size, *, scale, first_angle, template)`, `activate_sheet(name)`, `sheets()`, `views()` | Drawings (`template`: path or name, e.g. `"gb"`; sheet `template`: `.slddrt` path or name such as `"a3 - gb"`) |
| `section_view(view, line, at, label="A", *, flip=False)`, `detail_view(view, center, radius, at, label="B", *, scale=None)` | Drawing views; points are model points (3-tuples) or sheet positions (2-tuples). A section that cuts nothing raises `FeatureError` |
| `dimension(view, *entities, at=None, kind="smart")`, `model_items(view=None, kinds=("dimensions",))` | Drawing dimensions (kinds smart/horizontal/vertical/diameter/radius) and model items (each dimension once) |
| `note(text, at, *, view=None, font=None)`, `requirements(items, at, title="技术要求", *, font=None)` | Notes; Chinese text gets FangSong |
| `center_marks(view, *, holes=True, fillets=False, slots=False)`, `center_line(view, a, b=None)` | Centre marks (each once), centre lines |
| `bom_table(view, at, *, kind="top", template=None, config=None)`, `balloons(view, *, layout="square")` | BOM table (`ITableAnnotation`), balloons `[(number, component)]` |
| `title_block(**fields)` | Set title-block properties; `{property: shown text}` |
| `save(path=None)`, `export(path, all_sheets=True)` | Save / save a copy in another format |
| `batch(rebuild=True)` | Context manager: freeze graphics and the feature tree, rebuild once at the end (if anything changed and `rebuild` is true). Nestable |

### `class Sketch`
Returned by `model.sketch(on)`; use it in a `with` block. Methods (sketch coordinates, m): `line`,
`centerline`, `circle`, `arc`, `rect`, `corner_rect`, `polyline`, `point`. Attributes: `feature` (the
sketch feature after the block), `segments`, `model`, `on`.

### `class FeatureError(RuntimeError)`
Raised by the building, assembly, drawing and export methods when SOLIDWORKS refuses an operation.
Predefined in scripts. Attributes: `what` (the operation, e.g. `"extrude"`, or `None`), `native`
(SOLIDWORKS' own messages about the failure, also appended to the message). A merging feature that
only touches the part (zero-thickness contact) is deleted and raised as well.

### Modules `swpy.build`, `swpy.assembly`, `swpy.drawing`
The implementations behind the `Model` methods above, as functions taking the model first
(`build.extrude(model, ...)`); constants `assembly.MATES` and `assembly.ALIGN` list the mate kinds and
alignments, `assembly.LINE_ANGLE` is how far from opposite (rad) the normals of a line contact may be.
`swpy.drawing` also has view helpers: `to_sheet(view, point)` (sheet position of a model point),
`view_edges(view)` (`Edges` shown in a view), `dimension_value(display_dimension)` (SI value),
`table_text(table)` (rows of a drawing table), `drawing_templates()` and `sheet_formats()`
(`{name: path}` of the installed `.drwdot` / `.slddrt` files).
`swpy.build` also has the diagnostics: `native_messages()` (SOLIDWORKS' queued messages as
`[(text, id, type)]`, emptying the queue), `diagnosed(fn)` (decorator: a `FeatureError` from `fn`
carries the native reasons; applied to every public function of build, assembly, drawing and holes
that takes the model first) and `problems(model, rebuild=True)` (behind `Model.problems`).

### `class Dims`
Returned by `model.dims`.

| Member | Description |
|---|---|
| `dims[name]` | SI value of a dimension (`"D1@Boss-Extrude1"`); `KeyError` if missing |
| `dims[name] = value` | Set the SI value and rebuild (deferred inside `model.batch()`) |
| `name in dims` | Whether the dimension exists |
| `names()` | Names of all displayed dimensions of all features |
| `items()` | `{name: SI value}` |

### `class Globals`
Returned by `model.globals`.

| Member | Description |
|---|---|
| `globals[name]` | SI value for "number + unit" expressions, else the evaluated number (`float`); `KeyError` if missing |
| `globals[name] = value` | `float`: a length in mm (or the variable's existing unit); `int`: a plain number; `str`: a raw expression. Creates the variable if needed, evaluates equations, rebuilds |
| `del globals[name]` | Delete the variable |
| `name in globals` | Whether it exists |
| `names()` | Variable names |
| `items()` | `{name: value}` |

Raises `ValueError` if SOLIDWORKS rejects an expression.

### `class Props`
Returned by `model.props` (file properties) and `props.config(name)` (configuration properties);
module `swpy.props`. A mutable mapping: `get`, `update`, `pop`, `keys`, `values`, `len`, iteration work.
Names are case-insensitive.

| Member | Description |
|---|---|
| `props[name]` | Resolved value (`str`), e.g. `'127.85'` for a link to `SW-Mass`; `KeyError` if missing |
| `props[name] = value` | Create or update: `str` → Text, `int`/`float` → Number, `bool` → Yes or no, `date`/`datetime` → Date |
| `set(name, value, kind=None)` | Same, with the type forced: `'text'`, `'number'`, `'yesno'` or `'date'` (numbers, `'Yes'`/`'No'` and `'YYYY-MM-DD'` strings accepted). A type change moves the property to the end |
| `link(name, source)` | Text property linked to a system property (`'SW-Mass'`, `'SW-Material'` ...) or a dimension (`'D1@Boss-Extrude1'`) |
| `raw(name)` | The stored expression |
| `kind(name)` | `'text'`, `'number'`, `'yesno'` or `'date'` |
| `del props[name]` | Delete; `KeyError` if missing |
| `name in props`, `names()`, `items()` | Existence, names in SOLIDWORKS order, `{name: resolved value}` |
| `config(name)` | `Props` of a configuration; `KeyError` if it does not exist (drawings have none) |
| `config_name` | `''` for file properties, else the configuration name |

Writes raise `TypeError` for unsupported values and `ValueError` for invalid ones (empty name, `nan`,
text that is not a number or date) or when SOLIDWORKS rejects the property; the existing value is
kept. `KINDS` maps `swCustomInfoType_e` values to these kind names.

### `class Query(list)`
Base class of `Faces` and `Edges`: a list with chainable filters. Every filter returns a new query of
the same class.

| Member | Description |
|---|---|
| `where(predicate)` | Items for which `predicate(item)` is true; exceptions count as false |
| `largest()` / `smallest()` | Item with the largest / smallest size (area for faces, length for edges), or `None` |
| `sort(key=None, reverse=False)` | Sorted copy, by size by default |
| `select(append=False)` | Select all items in the viewport (clearing the selection first unless `append`). Returns the number selected |
| `ITEM` | Name of the item interface (`"IFace2"`, `"IEdge"`) - used by editor completion |

### `class Faces(Query)`
Items are `IFace2` proxies.

| Member | Description |
|---|---|
| `planar()` | Flat faces |
| `cylindrical()` | Cylindrical faces |
| `normal(direction, tol=1e-6)` | Planar faces whose outward normal points along `direction` (any 3-sequence) |
| `radius(r, tol=1e-9)` | Cylindrical faces with radius `r` |
| `area(lo=0.0, hi=inf)` | Faces with `lo <= area <= hi` |
| `edges` | [`Edges`](#class-edges) bounding these faces, each once |

### `class Edges(Query)`
Items are `IEdge` proxies.

| Member | Description |
|---|---|
| `linear()` | Straight edges |
| `circular()` | Circular edges (circles and arcs) |
| `parallel(direction, tol=1e-6)` | Straight edges parallel to `direction` (either sense) |
| `radius(r, tol=1e-9)` | Circular edges with radius `r` |
| `length(lo=0.0, hi=inf)` | Edges with `lo <= length <= hi` |

### `class Planes(tuple)`
Returned by `model.planes`: the three default reference planes (`IFeature`), found by position in the
feature tree (SOLIDWORKS keeps them first; they cannot be deleted or reordered), so it works with
templates that rename them. Raises `LookupError` if fewer than three planes exist.

| Member | Description |
|---|---|
| `front` / `planes[0]` | Front plane (XY in standard templates) |
| `top` / `planes[1]` | Top plane (XZ) |
| `right` / `planes[2]` | Right plane (YZ) |

### `class Vec(tuple)`
`Vec(x, y, z)` or `Vec(sequence)` - a 3D vector of floats.

| Member | Description |
|---|---|
| `-v` | Negated vector |
| `dot(o)` | Dot product with any 3-sequence |
| `length` | Euclidean length (property) |
| `unit()` | Normalised copy |
| `angle(o)` | Angle to `o` in radians |

### `X`, `Y`, `Z`
Unit vectors `Vec(1, 0, 0)`, `Vec(0, 1, 0)`, `Vec(0, 0, 1)`.

---

## swpy.com

Every SOLIDWORKS object returned to Python is wrapped in a `Com` proxy.

### `class Com(raw, prefer=None)`
Proxy over one COM object. It detects which of ~50 common SOLIDWORKS interfaces the object implements
and forwards attribute access to all of them (`prefer` is tried first). Results of calls and properties
are wrapped again with `auto`; arguments are converted with `unwrap`.

| Member | Description |
|---|---|
| `obj.<api member>` | Any property or method of the detected interfaces |
| `interfaces` | Tuple of detected interface names, in lookup order |
| `raw` | The underlying COM object |
| `as_(interface)` | Proxy that prefers `interface` (also interfaces outside the built-in list) |
| `==`, `hash()` | By COM identity: two proxies of the same SOLIDWORKS object are equal |
| `dir(obj)` | All member names (used by completion) |

### `auto(value)`
API result -> Python: COM objects become `Com`, .NET arrays become lists (primitive arrays become
`NetList`), tuples (out-parameters) are converted element-wise.

### `unwrap(value)`
Python argument -> API: `Com` -> raw object, `NetList` -> its original array type, lists/tuples -> a
typed .NET array inferred from the elements (objects, `bool`, `int`, `float`, `str`).

### `class NetList(list)`
A list from a primitive .NET array that remembers its `element_type`, so passing it back recreates
exactly that array (e.g. persistent reference IDs as `byte[]`).

### `is_com(value)`, `interfaces_of(raw, detect=True)`, `identity(raw)`
Low-level helpers: whether a value is a COM object; the interfaces it implements (curated list first,
then - with `detect` - every interface of every API library); its COM identity (an integer, equal for
all references to the same object).

### Interface names
Interfaces of the core library are named plainly (`"IFace2"`); interfaces of other API libraries are
qualified with the library (`"swmotionstudy.IMotionStudyManager"`). `Com.interfaces`, `as_()` and
`prefer=` all use these names.

| Function | Description |
|---|---|
| `detect_all(raw)` | Comma-separated interfaces from the full cross-library check (cached per COM class) |
| `caster(name)` | The typed-view function for an interface name |
| `net_type(name)` | The .NET interop type of an interface name, or `None` |
| `qualified_name(net_type)` | Interface name of a .NET interop type (`"IFace2"`, `"cosworks.ICWStudy"`), or `None` |
| `library_casts(library)` | The generated cast class of a library (loads its interop assembly) |

### `observed_returns`
`{(interface, member): interfaces}` - what API members declared as returning `object` actually returned
when code last ran. Used by editor completion.

### `CANDIDATES`
The interface names `Com` detects automatically, most specific first.

---

## Interop: `sldworks` and `swconst`

### `sldworks.<Interface>(obj)`
Typed cast for any interface of `SolidWorks.Interop.sldworks`: returns a `Com` proxy that prefers that
interface, or `None` for `None`. `dir(sldworks)` lists all ~930 interfaces.

### `swconst`
All SOLIDWORKS API enumerations as classes of integer constants, e.g.
`swconst.swDocumentTypes_e.swDocPART == 1`. Generated from the interop assembly
(`tools/gen_interop.py`). Every enum class also has `name(value)` (reverse lookup) and `items()`.

### Other API libraries: `cosworks`, `swmotionstudy`, `swdimxpert`, ...
One object per library ([list](05-solidworks-api.md#other-api-libraries)), predefined in scripts and in
`swpy._interop.libraries`. `<library>.<Interface>(obj)` casts (returns a `Com` preferring
`"<library>.<Interface>"`, `None` for `None`); `<library>.<Enum_e>` are its constants (generated into
`swpy.libs.<library>`). `swpy.libs.LIBRARIES` holds the metadata (title, namespace, counts).

---

## swpy.events

See [Events](10-events.md). `on` and `off` are predefined in scripts.

| Name | Description |
|---|---|
| `on(source, event, fn=None)` | Subscribe `fn` to `event` (API name or alias) of a SOLIDWORKS object; returns a `Handler`. Without `fn`: a decorator. Raises `ValueError` for unknown events or a `None` source |
| `off(handler_or_fn)` | Remove a `Handler`, or all handlers using a function; returns how many |
| `available(source)` | Aliases and API event names the source supports |
| `handlers(session=None)` | Active handlers |
| `remove_session(session)` | Remove a session's handlers (done by Reset) |
| `remove_all()` | Remove every handler (done when the add-in unloads) |
| `ALIASES` | `{alias: (API event names ...)}` |
| `MAX_ERRORS` | Consecutive failures after which a handler is switched off (5) |

### `class Handler`
Returned by `on`. Attributes: `source`, `event`, `api_event`, `fn`, `session`, `active`, `calls`,
`errors`; `remove()` unsubscribes (idempotent).

---

## swpy.ui

Predefined in scripts as `ui`. See [Script buttons and user interaction](11-scripts-and-ui.md).

| Name | Description |
|---|---|
| `progress(items_or_total=None, title="SwPy", total=None)` | SOLIDWORKS progress bar. Iterate over items, or use as a context manager with `step(n=1, title=None)`; `position` holds the progress. Esc raises `Cancelled` at the next step |
| `Cancelled` | Exception raised when the user pressed Esc |
| `message(text, icon="info", buttons="ok")` | Message box; icon `info`/`warning`/`error`/`question`, buttons `ok`/`ok_cancel`/`yes_no`/`yes_no_cancel`/`retry_cancel`; returns `'ok'`, `'cancel'`, `'yes'`, `'no'`, `'retry'` ... |
| `ask(text, cancel=False)` | Yes/No question -> `True`/`False` (`None` for Cancel with `cancel=True`) |
| `prompt(text, default="", title="SwPy")` | One line of text input; `None` if cancelled |
| `open_file(filter, title, folder)` / `open_files(...)` | File-open dialog -> path / list of paths |
| `save_file(filter, title, name, folder)` | File-save dialog -> path or `None` |
| `folder(title, start)` | Folder picker -> path or `None` |
| `status(text)` | Text in the SOLIDWORKS status bar |

---

## swpy.analysis

Design checks on an assembly, kept apart from the API layer: the caller declares the motion groups and
rules, the geometry says whether the assembly agrees (guide: [Building models](12-building-models.md#checking-a-design-reading)).
A group is `{"parts": [patterns], "axis": (origin, direction), "fixed": bool, "on": group, "anchor": [patterns]}`.

| Function | Description |
|---|---|
| `check(rows, groups, *, interfaces=None, press=(), joined=(), turn_lock=(), accept=(), float_=0.5e-3, running_gap=None, overlap_volume=1e-10)` | From `Model.neighbours(within, patches=True)` rows (no SOLIDWORKS call): contacts between groups must be allowed interfaces (`interfaces`: `(pattern, pattern, kinds)`, first match decides; default journal, thrust, line); each moving group must be stopped both ways along its axis and radially (a facing gap up to `float_` is end play); each part held in its group, `turn_lock` parts also against turning. Where its own group leaves a part free along the axis, the finding says whether other groups capture it (`captured by ..., gap ...` or `touching`). `joined`: `(pattern, pattern, how)` joints the geometry does not show (riveted, bonded): a touching pair holds each other every way; a rule with no touching pair, or across groups, is a finding. `accept`: `(pattern, pattern, reason)` - an overlap or edge contact between those parts, or a part held only by other groups (the part, and per free direction a capturing part; `"*"` also matches nothing) - listed under `accepted`. Returns `{"findings", "accepted", "contacts", "groups", "parts", "member"}`; a part's closure has `captured` `{direction: (gap, [parts])}` |
| `contacts(rows, groups, *, press=(), overlap_volume=1e-10)` | The rows' contacts with kinds about the relative axis of the two groups: `thrust`, `flat`, `plane`, `journal`, `pin`, `cylinder`, `cone`, `contact`, `line`, `fit`, `overlap`, `edge` |
| `markdown(report, title="Assembly check", float_=0.5e-3)` | A `check()` report as Markdown tables |
| `motion_check(model, groups, driver, *, angle=radians(2), step=radians(0.5), tol=1e-6, spin=())` | Turn the driver group with a temporary angle mate and compare every group's motion with the declaration (frame still, groups rigid, turning about their axes); `spin` patterns may also turn about their own cylinder axes. Returns `{"turned", "groups": {g: {"turn", "ratio", "rigid", "axis", "ref"}}, "findings", "mate_errors", "restored", "driven_by"}` |
| `PARALLEL`, `ON_LINE`, `LEVER`, `GAP_TOL` | Tolerances: cosine to 1 (or 0) for parallel (square), m from an axis line, m of lever against turning, m a gap may exceed `float_` and still count as end play (a designed 0.5 mm reads 0.5000000x) |

---

## swpy.holes

Hole Wizard data and features (guide: [Building models](12-building-models.md#holes-threads-and-standard-parts)).

| Name | Description |
|---|---|
| `standards()` | Hole standards SOLIDWORKS knows (`GB`, `ISO`, `DIN`, `Ansi Metric` ...) |
| `fastener_types(kind, standard="GB")` | `{native fastener-type name: id}` of a hole kind |
| `size_data(kind, size, standard="GB", fastener=None)` | Sizes from the native table in m and rad: `tap` pitch, tap_drill, thread_diameter; `clearance` close/normal/loose; `cbore` plus cbore_diameter, cbore_depth; `csink` plus csink_diameter, csink_angle; and `fastener` |
| `hole(model, face, points, size, ...)`, `cosmetic_thread(model, edge, size, ...)` | Behind `Model.hole` / `Model.cosmetic_thread` |
| `KINDS`, `FITS`, `DRILL_ANGLE` | Hole kinds (`tap`, `clearance`, `cbore`, `csink`), clearance fits, drill point angle (118°, rad) |

## swpy.toolbox

Toolbox standard parts from the Toolbox database, read-only (guide:
[Building models](12-building-models.md#holes-threads-and-standard-parts)). `name` is a type name or a
unique part of it, spaces ignored (`"GB/T 70.1"`); options are the type's choosable items in
snake_case (`length`, `thread_display`, `production_grade` ...).

| Name | Description |
|---|---|
| `standards()`, `types(standard="GB", contains="")`, `find(name, standard="GB")`, `master(name, standard="GB")` | Installed standards, type names, the full name of a type, the master part path |
| `sizes(name, standard="GB")`, `options(name, size, standard="GB", **choices)` | Sizes in table order; `{option: allowed values}` of a size |
| `values(name, size, standard="GB", **choices)` | The evaluated configuration: `configuration`, `dimensions` (`{"s@Sketch1": 13.0}` in the table's mm or inch), `unsuppress`, `suppress`, `designation` and every named item. A missing required option (a screw's `length`) or a value not in the table raises `ValueError` |
| `part(name, size, folder, *, standard="GB", toolbox_flag="copied", **choices)` | Generate or reuse a sized copy: `Part(path, config, values)`. Configuration properties `Designation`, `Description`, `Size`, `Material`. `toolbox_flag`: `copied`, `standard` or `none` (`none` is not treated as a fastener). Refuses a folder inside the Toolbox folder |
| `class Database(path=None)` | Read-only database: `rows(table)`, `standards()`, `types(standard)`, `type(name, standard)`, `table(standard, name)`, `version`, `root`; `Database(path)` needs no SOLIDWORKS. `database()` is the cached one SOLIDWORKS uses, `data_folder()` its folder |
| `class Part`, `class ToolboxError(FeatureError)` | Result tuple; unknown database version, missing master, or a configuration that does not build |
| `DB_MAJOR`, `THREAD_DISPLAY` | Understood database major version (29); default thread display (`Cosmetic`) |

---

## swpy.packages

| Function | Description |
|---|---|
| `requirements(code)` | Requirement strings from all `# r:` lines of a script |
| `ensure(reqs, log=print)` | Install the missing ones with pip into `site_dir()`; returns the list installed. Raises `RuntimeError` with pip's output on failure |
| `satisfied(req)` | Whether a requirement is installed (exact `==` pins are compared, other specifiers only check presence) |
| `site_dir()` | `%LOCALAPPDATA%\SwPy\site-packages\py3.X`, created and added to `sys.path` |
| `python_exe()` / `pip_command()` | The runtime's `python.exe` and the pip command used for installs |

---

## swpy.client

Remote control from another Python process (needs `pywin32`). See [Remote control](07-remote-control.md).

### `connect(session="client", start=False, timeout=300)`
Attach to the running SOLIDWORKS (`start=True`: launch it and wait up to `timeout` seconds), load the
SwPy add-in if needed, and return a `Client`.

### `class Client`

| Member | Description |
|---|---|
| `eval(expr, session=None)` / `client(expr)` | Evaluate; JSON-able values are returned as Python values, others as their `repr` |
| `exec(code, session=None)` | Run statements; returns captured stdout |
| `run(code, session=None)` | Raw result dict: `ok`, `stdout`, `result`, `value` (if JSON-able), `error` |
| `reset(session=None)` | Clear the session's variables |
| `version()` | Add-in version string |
| `sw` | The pywin32 `SldWorks.Application` object |
| `session` | Default session name |

### `class SwPyError(RuntimeError)`
Raised by `exec`/`eval` when the code failed inside SOLIDWORKS; the message is the remote traceback.

### `addin_dll()`
Path of the registered add-in DLL (per-user or per-machine registration).

### `PROGID`, `CLSID`
COM identifiers of the add-in: `"SwPy.AddIn"`, `"{10C1BD59-4D33-4878-BDDA-DE5D879D6213}"`.
