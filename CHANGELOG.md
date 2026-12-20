# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2026-12-20

The fork's own version line starts here. Everything since 0.2.0 is listed below, including the
headless runtime first released as host-v0.2.0.3 on 2026-12-04.

### Changed
- `view_edges(view, component)` finds a component's edges in a section view (it shows its own copies
  of the components, and the assembly's component gave none); a component name works too.
- Image export options `references` (hide planes, axes, sketches) and `fit` (zoom to the bodies; zoom
  to fit counted hidden planes and left small parts in a corner).
- New `axis_line(view, a, b)`: an axis in a view that dimensions measure from (`dimension` takes view
  sketch lines); dimensions to a native centre line read wrongly on a 1:1.5 sheet.
- `frame` and `view_arrow` draw at true size on sheets not at 1:1: the sheet sketch multiplies its
  coordinates by the sheet scale, and a 1:1.5 sheet got a frame two thirds of the sheet.
- `set_material(name)` without a database uses the database that has the name: names from 'SolidWorks DIN
  Materials' such as '1.0503 (C45)' were refused by the native search.
- Image exports (.jpg/.png/.bmp/.tif) bring the document to the front and redraw it first: a document
  behind another one was saved as an empty background. The active document is restored.
- `drive((plane, plane), ...)` takes the supplement of the measured angle when the temporary angle mate at
  the measured value would move parts (IMeasure folds angles past 90 deg; a phased gear pair jumped to
  its mirror pose and drive raised). Parts moved by a rejected try are put back.
- Drawing view scales are stored as ratios: `add_view(scale=2/3)` or `scale=(1, 1.5)` labels the view 2:3 /
  1:1.5 (it was written as a decimal and labelled "0.666667 : 1"; sections and details inherit it).
- `section_view` turns on SOLIDWORKS auto hatching (`auto_hatch=True`): adjacent components get different
  hatch directions, as GB/ISO assembly drawings require; every part had shared one direction.
- `balloons(layout="sides")` assigns the balloons to the column slots by shortest total leader length, so
  no two leaders cross; the height order alone crossed them when leader ends bunched at different depths
  (indexing head, competition 13).
- Drawing sheets keep their scale: `add_sheet(scale=(1, 1.5))` was rounded to 1:2 by SOLIDWORKS, and the
  first view rescaled the sheet when automatic view scaling is on.
- `view_edges` of an assembly view returns the edges of every visible component (the native call with no
  component missed most); `to_sheet(view, p, component)` maps part-space points of a component.
- `fill_pattern` builds through `FeatureFillPattern` with every setting as an argument: the feature-data
  route dropped the polygon side count.
- `geometry.trimmed_sheet` takes a list of loops (outer boundary, then holes).
- `dims.get_values` reads other configurations without activating them (`activate="auto"` activates only
  to check a native false 0).
- `component(name)` returns the component with exactly that name: the native lookup answered `bolt-1`
  with a nested `sub-1/bolt-1`.

### Added
- `freeform(face, points=[(point, height), ...])`: the face passes through each point moved `height`
  along its normal, anywhere on the face. The points are mapped into Freeform's own frame of the face
  (surface UV, or the first edge for faces not aligned with it); off-centre points looked unpredictable
  only because native Freeform interpolates, so its peak is not at the requested point.
- `fill_pattern(count=..., seed_cut=(shape, size), seed_rotation=...)`: instances per loop and generated
  seed cuts (circle, square, diamond, polygon). FeatureFillPattern drops these natively; they are written
  through the feature definition afterwards.
- SOLIDWORKS Design Checker: `design_check` against the shipped standards (GB, ISO ...) or a .swstd file.
- SOLIDWORKS Utilities: geometry check (`geometry_check`) and geometry comparison of two parts
  (`compare_geometry`).
- Draft and undercut analysis (`draft_analysis`, `undercut_analysis`), zebra stripes (`zebra`) and
  collision detection with placed copies of components (`collides`, and the overlapping pairs
  from `collisions`).
- Weld symbols (`weld_symbol`), general tables in parts and assemblies (`table`), flat pattern views
  and bend tables (`flat_pattern_view`, `bend_table`).
- Dome features: `dome` (raised or reversed, spherical or elliptical).
- FeatureWorks (`swpy.featureworks`): `recognize_features` rebuilds an imported body as features.
- SpeedPak: `add_speedpak`, `speedpaks`, `use_speedpak`.
- Mate references and SmartMates: `add_mate_reference`, `mate_references`, `smart_mate`.
- Flexible subassemblies and envelopes: `set_flexible`, `add_envelope`, `set_envelope`, `envelopes`.
- Cameras, scenes and lights (`swpy.render`): `add_camera`, `cameras`, `view_camera`, `scene`, `set_scene`
  (scene file, plain or gradient background), `reset_scene`, `lights`; `render` (PhotoView 360 where present).
- Decals: `set_decal` (image on faces, bodies or components; size, position, angle), `decals`, `hide_decal`,
  `remove_decal`.
- Exploded views: `add_exploded_view`, `explode_step` (move along an axis, turn about one), `explode_steps`,
  `delete_explode_step`, `show_exploded` (assembly or drawing view).
- `swpy.simulation` / `Model.static_study`: SOLIDWORKS Simulation linear static studies (material, fixed
  faces, forces, pressure, gravity, mesh, run; stress, displacement, reactions, safety factor).
- `pack_and_go` (prefix, suffix, flatten, drawings; refuses to pack part of the set when SOLIDWORKS skips files
  under the Windows temp folder), `rename_component_file`, `save(references=True)`, and
  `save_imported(on_conflict="raise" | "rename" | "overwrite")` for same-named components and existing files.
- Colours and appearances per display state (`display_state=`), `set_color(transparency=)` and
  `transparency()`, `remove_appearance(on=)` for a part, component, body, face or feature. The latest of a
  colour and an appearance shows (a colour recolours an appearance already there).
- `remove_components`, `replace_component` (one instance or all, in place, mates reattached), `hide` / `show`
  (per display state), and `add_components` items as dicts with `config`, `anchor="center"`.
- Display states: `display_states()`, `display_state` (property), `add_display_state`, `rename_display_state`,
  `delete_display_state`.
- `Model.import_file(path)`: a STEP/IGES/Parasolid/... file as a new document with plain imported bodies
  (3D Interconnect turned off for the load and restored; `LoadFile4` also refuses forward slashes).
- `add_components(items, *, fixed=False)`: many components in one `AddComponents3` call, each placed by
  its origin with an optional rotation, returned in order and checked; `fix(components, fixed=True)`
  fixes or floats components by object or name.
- `import_file` options `structure` ('assembly' / 'part' for multi-part files), `units` ('file', 'template' or a
  unit name) and `heal`, each a preference set for the load only; `save_imported(path)` saves an imported
  assembly with the components that only existed in memory.
- `set_appearance(appearance, *, on=None)`, `appearances()`, `appearance_library()`: SOLIDWORKS `.p2m`
  appearances by library name or path on a part, component, body, face or feature.
- `check_bodies()`: body geometry faults (`IBody2.Check3`), e.g. after an import.
- `color()` / `set_color(rgb, *, component=None)`: part colour, or one component's in an assembly
  (SOLIDWORKS truncates each channel to 8 bits).
- `add_component(..., anchor="origin")`: the component origin goes to `at` (SOLIDWORKS places the
  bounding-box centre there; a part whose origin is a corner landed off by half its size).
- `curve_sketch(items)`: a linked 3D sketch of sketch segments or edges (SketchUseEdge3), so
  `boundary_surface` can take more than one multi-segment curve (a second segment group crashes SOLIDWORKS, R5b).
- `geometry.wire_body([curves...], merge=)`: wire bodies from several curves or edges forming one path or
  loop (the native call needs a dispatch array); branches and gaps are refused, not silently truncated.
- `curve_edges(feature)`: current edges of a projected (reference) curve after rebuilds where
  `IReferenceCurve.GetSegments` returns None (SOLIDWORKS keeps the first wrapper): persistent IDs recorded
  by `projected_curve` and the wire body of the surviving edges, also when the curve splits.
- **Assembly drawings** (worked through on the competition gearbox, `examples/gearbox/drawing.py`):
  `section_view(exclude=)` leaves shafts, pins and fasteners uncut; `balloons(numbers=, style=, layout="sides")`
  numbers balloons from your own parts list (GB underline style) in columns that keep leaders apart;
  `table(widths=, row_height=, text_height=, font=, merge=, border=)` for a GB parts list and title block;
  `frame` (GB border on a sheet without a format), `place_view`, `view_arrow`; `delete_sheet`; `entity_component`.
- **Conics**: `Sketch.conic(start, end, control, rho)` - the UI conic (end tangents through `control`,
  shoulder point at `rho`).
- **Replace face**: `replace_face(faces, surface)`.
- **Freeform**: `freeform(face, height)` pulls a four-sided planar face's centre into a bump with its
  edges fixed (other Freeform points are not placed predictably by SOLIDWORKS, so only the centre).
- **Fill pattern layouts**: `fill_pattern(layout="circular" / "polygon" / "perforated", sides=, stagger=)`.
  The instance-count mode and seed cuts are not offered: SOLIDWORKS ignores their settings.
- **Mold tools** (`swpy.mold`): `parting_line`, `shut_off_surface`, `parting_surface`, `tooling_split`
  (core and cavity solids, optional interlock) and `mold_surface_bodies`. The tooling split selects the
  core, cavity and parting surface bodies itself, which the native call needs and does not document.
- **Temporary loft and sweep bodies**: `geometry.loft_body`, `geometry.sweep_body`; trimmed sheets
  with holes.
- **Sweep orientation**: `sweep(orientation=...)` follows the first guide, the first two guides, minimum
  twist or a direction vector (`direction=`), also for `surface_sweep`; `align_end_faces=True` carries a
  sweep through the faces its path starts and ends on. Twist together with guides is refused, because
  SOLIDWORKS drops the guides.
- **Loft ends**: `loft(start_tangency=/end_tangency=)` adds tangency or curvature continuity to the faces
  next to a face profile (curvature is set through the feature data). Tangent weights work at one end
  alone, and `guide_influence` sets how far a guide pulls the faces. `surface_loft` takes `"faces"` from
  model edges.
- **Rib draft**: `rib(draft=, draft_outward=, draft_from_wall=)`.
- **Shell thickness edits**: `edit_shell(feature, thickness=, alternate=)` changes the wall and
  other-thickness values of an existing shell.
- **Components**: `component_tree()` (nested, with state and virtual flags), `bom(parts_only=True)`,
  `set_component_state` (suppressed / lightweight / resolved), `make_virtual`, `add_virtual_part` and
  `edit_virtual_part`.
- **Drawing views**: `break_view`, `crop_view` and `broken_out_section`. The first-angle layout of
  `create_drawing(views="first_angle")` is now checked by tests.
- **Export options and warnings**: `export(options=)` for the STEP AP (203/214) and the STL format,
  units and quality (the settings are restored afterwards). `save` and `export` report SOLIDWORKS
  warnings as `SaveWarning` (`on_warning="raise"` / `"ignore"`).
- **Boundary surface**: `boundary_surface(direction1, direction2=None)` makes a boundary surface from whole
  sketches, model edges and at most one curve given as a list of sketch segments (grouped as one selection
  object), with any number of curves and `trim=True` to cut direction-1 curves at the outer direction-2
  curves. The function refuses a second segment curve, because SOLIDWORKS crashes while making a second
  selection group. Tangency and closed are not offered: SOLIDWORKS does not apply them through the API.
- **Component reference geometry**: `component_plane(component, name)` / `component_axis` return a
  component's plane (origin, normal) or axis (origin, direction) in assembly space. `component_feature`
  returns its specific feature object. All three take the feature from the component's own part, because
  taking it through the assembly lets SOLIDWORKS crash when the part is closed after the assembly
  (R4: 5 of 10 runs, part side 0 of 5).
- **Cam follower mate**: `mate(cam_face, follower, "cam")` uses native marked selections
  with planar or vertex followers. Full periodic cylindrical cam faces are refused
  before native creation; Split Line preserves physical geometry.
- **Square fill pattern**: `fill_pattern` for existing features on a planar face, with a straight
  direction edge, target spacing and margin. The native API determines the copy count.
- **Sheet metal: jogs, closed corners, sheet-metal gussets**: `jog` (inside/outside offset, angle, bend
  position), `closed_corner` (butt, overlap, underlap with a gap) and `sheet_metal_gusset` (depth, width,
  offset along the bend, rounded or flat back).
- **Curve, sketch and table patterns**: `curve_pattern` (spacing or equal spacing, along an edge, segment or
  sketch, tangent or seed alignment), `sketch_pattern` (to a sketch's points) and `table_pattern` (to
  points in a coordinate system); a pattern that made fewer copies than asked raises instead of staying.
- **Weldments** (`swpy.weldments`): structural members from SOLIDWORKS' profile library (`profiles()`,
  `profile_sizes()`; mitre/butt corner treatment, groups), `weldment_trim`, `end_cap`, `gusset` and
  `cut_list()` (quantities, lengths, descriptions).
- **Drawing annotation, second set**: angular and chamfer dimensions, dimension tolerances (bilateral,
  symmetric, limit, fits), surface-finish symbols, datum features, geometric tolerances (feature control
  frames), general tables, revision rows (the sheet's revision table made on first use), hole tables,
  projected and auxiliary views.
- **Configurations and design tables** (`swpy.configurations`): derived configurations
  (`add_configuration(parent=)`), `configuration_info`, `rename_configuration`, `update_configuration`
  (description, comment, BOM part number), `configuration_params` / `set_configuration_params` (design-table
  parameters without Excel: dimensions, feature and component states, component configurations,
  description, properties), and design tables: `create_design_table(rows)`, `design_table()` with
  `rows()`, `update()` (cells, new rows and columns), `export()` and `delete()`. Rows read from the
  worksheet, since the table's own row count is not refreshed after rows are added; configurations
  are created before their parameters are set, since SetConfigurationParams would make table
  configurations that a later table update offers to delete in a modal prompt.
- **Custom properties**: `model.props` - a dictionary of file properties with types from the Python
  value (text, number, yes/no, date), resolved values, `raw()` expressions, `kind()`, `link()` to system
  properties and dimensions, and `props.config(name)` for configuration properties. Works around
  SOLIDWORKS quirks (numbers in exponent notation and the literal "No" create broken or rejected
  properties; a failed write never deletes the existing property).
- **Documents**: `Model.new_part` / `Model.new_assembly(template=, units=)`, `Model.open(path,
  configuration=, read_only=)`, `model.activate()`, `model.close(save=, discard=)` (unsaved changes are
  refused, where native `CloseDoc` discards them silently), and `model.units`.
- **Material**: `model.material`, `set_material(name, database=, configuration=)` and
  `Model.materials()` (read from the installed `.sldmat` databases). Unknown names, which SOLIDWORKS
  ignores silently, raise `ValueError` with close matches.
- `model.delete_features(features, children=, absorbed=)` (also mates): dependents are refused unless deleted too;
  deleted one at a time (a native multiple selection deletes only part of it).
- **Advanced mates**: `mate(kind="width" | "slot")` with `position=` (centre, free, distance, percent),
  `"symmetric"` (`plane=`), `"hinge"`, `"linear_coupler"` (`ratio=`), `"universal_joint"`,
  `"profile_center"` (`distance=` apart) and `"lock"`.
- **Component patterns**: `component_linear_pattern` (two directions), `component_circular_pattern`,
  `component_feature_pattern` (pattern-driven), `component_sketch_pattern` and `mirror_components`.
- **Sheet metal**: `edge_flange` (length from the outer / inner sharp or tangent, positions, several
  edges), `miter_flange`, `hem` (open, closed, tear drop, rolled), `sketched_bend` (fixed side by a
  point), `lofted_bend` (formed or bent), `convert_to_sheet_metal`, `break_corner`, `flatten` /
  `flattened`, and `export_flat_pattern` to DXF/DWG with bend lines (module `swpy.sheetmetal`).
- **Motion studies**: `asm.motion_study(name, kind="basic" | "animation" | "analysis")` with
  `motor()` (rotary or linear; constant speed, distance or oscillating), `duration`, `calculate()`,
  `poses(times, components)` from the component transforms, `close()` / `delete()`, and
  `motion.rotation_about()` (module `swpy.motion`). The motor needs its speed set through the native
  `ConstantSpeedMotor` - without it (B31) nothing moved. Motion Analysis (SOLIDWORKS Motion add-in loaded):
  `gravity(direction, strength)`, `force(face, magnitude, torque=)`, `end_state(component)` (centre of
  mass, velocities, accelerations, Euler angles at the end of the study, angular values in radians) and
  `mate_load(mate)`; `poses()` snaps to the output frames and reports the frame time.
  `spring(end1, end2, stiffness, free_length)` (Motion Analysis exact, Basic Motion rough) and
  `history(components, mates)`, which records the results at every solver step through the
  calculation's step event (the native results otherwise give only the end).
- `fillet(distance2=, distance2_face=, conic_rho=, conic_radius=, curvature_continuous=)`: asymmetric,
  conic and curvature-continuous profiles.
- `surface_trim(remove=True)` removes the picked regions instead of keeping them.
- `ruled_surface(mode="tapered" | "perpendicular", reference=, angle=)`: rulings at an angle to, or
  perpendicular to, a reference plane, edge or axis.
- Second-direction ends: `extrude` / `thin_extrude(end2="vertex" | "body" | "next", offset2=,
  translate2=)`, `cut(end2="vertex" | "through_next", until2=)`, `revolve(end2="vertex", offset2=)`.
- `revolve(bodies=)` feature scope.
- `Sketch.offset(cap_ends="arc" | "line", base_construction=)`.
- `chamfer(distance_face=, propagate=)` and vertex chamfers (`distance2`, `distance3`).
- `mirror` of bodies (`merge`, `knit=`).
- `draft_faces(propagate=)`; `reference_plane` takes constraint names (`"angle flip"`, `"tangent flip"`, `"mid"`, ...).
- `surface_extrude(face, delete_face=, knit=)` extrudes a face's outline, optionally removing the face
  and knitting the walls to the remaining sheet.

### Fixed
- COM proxy property assignment now checks interop metadata instead of reading the property first.
  This avoids a native null dereference in the getter of fresh FillPatternFeatureData.
- `Sketch.trim`, `extend`, `split` and `trim_picks(mode="entity_point")` passed model coordinates
  where SOLIDWORKS expects sketch coordinates: on the top and right planes (and faces) they trimmed
  or split the wrong portion (a whole circle instead of half). The trim/extend point must now pick
  the given segment.
- `geometry.project_curve` without tolerance raised nothing when rays missed the surface and returned
  a degenerate or off-surface curve; it now checks sample rays first. `curve_surface_intersections`
  raises for a curve lying on the surface instead of reporting its end points as crossings;
  `closest_point` refuses non-finite and 2D points.
- `surface_extrude` of a model face always knitted, which made SOLIDWORKS delete the face's solid; it
  now knits only with `delete_face=True`.
- `Sketch.project` returned an empty list when nothing converted (geometry edge-on to the sketch
  plane); it now raises FeatureError. `chain=True` is refused: SOLIDWORKS ignores it. A zero
  `Sketch.offset` distance (which duplicated the segments) is refused.
- `knit` ignored `solid`, `merge` and `tolerance`: SOLIDWORKS applies them only with gap filters on,
  which swpy left off (a closed box stayed a sheet). Gap filters are now on; `solid=True` on sheets
  that do not close raises instead of returning a sheet.
- `Sketch.constrain` checks the relations SOLIDWORKS allows for the entities first: a parallel with
  one line crashed SOLIDWORKS, a tangent between two lines was recorded without effect, and a
  concentric between lines added nothing yet returned a stale relation. A relation that
  over-defines the sketch is removed and raises FeatureError. Names `equal`, `midpoint`,
  `collinear`, `pierce` now work (they map to SAMELENGTH, ATMIDDLE, COLINEAR, ATPIERCE).
- `thicken` refuses several sheets at once: SOLIDWORKS thickened one of them and removed the others.
- `Sketch.dimension` no longer leaves a driven dimension behind when a driving one would
  over-define the sketch: it is removed and FeatureError raised.

### Changed
- `circular_pattern`: an incremental second direction (`equal_spacing2=False`) now counts the seed in
  `count2`, like every other pattern count (SOLIDWORKS counts it only for equal spacing); `count2=2`
  used to give two extra instances, now one. New `symmetric=True` mirrors the first direction.
- Pattern `skip` takes `(i, j)` pairs or native indices and refuses the seed, out-of-range and
  direction-2 circular indices, which SOLIDWORKS dropped silently.
- `surface_cut(keep_piece=...)` refuses anything but -1: SOLIDWORKS ignores the piece index and keeps
  every piece.
- `thin_extrude(sketch, depth=None, thickness=None, ...)`: thickness is required, depth optional (up-to
  end conditions); `surface_extrude` depth is optional the same way.
- `fill_surface(continuity="curvature")` is refused: SOLIDWORKS built exactly the tangent surface.
  `constraints` take sketches (a `Sketch` is passed as its feature); sketch segments, which SOLIDWORKS
  ignored, are refused.
- `base_flange(symmetric=True, reverse=True)` is allowed for open profiles (reverse flips the extension).
- `revolve` refuses an up-to-body end (`end="body"`); SOLIDWORKS revolved the blind angle instead.

## [0.2.0] - 2026-10-06 - first public release

### Security
- `# r:` headers only accept PyPI package names and version specifiers (pip options, URLs and paths
  are rejected).
- `tools/fetch_python.ps1` pins Python and pip and verifies their SHA-256.
- F1 help only opens help.solidworks.com URLs.
- `SECURITY.md`: trust model and private vulnerability reporting.

### Added
- **Building models**: `model.sketch(...)` (line, rect, circle, arc, polyline, centerline ...),
  `extrude`, `cut`, `revolve`, `fillet`, `chamfer`, `shell`; assemblies (`add_component`, `components`,
  `mate`, `mates`, `bom`, `component_planes`, faces/edges across components); drawings
  (`create_drawing`, `add_view`, `sheets`, `views`); `save` and `export` by file extension (PDF of all
  sheets); `FeatureError` instead of silent failures.
- **Script buttons**: every `.py` in the script folder (default `Documents\SwPy\Scripts`) is a tool in
  the pane's Scripts menu and on a SwPy toolbar / menu / CommandManager tab (shown by SOLIDWORKS for
  machine-wide installs); `startup\` scripts run when SOLIDWORKS is first idle; failing scripts open with
  the error line marked.
- **`swpy.ui`** (`ui` in scripts): progress bar with Esc to cancel, message boxes, yes/no questions, text
  prompt, file/folder dialogs, status bar text.
- **Events** (`swpy.events`, `on`/`off` in scripts): Python handlers for any SOLIDWORKS event with
  friendly aliases, flexible handler signatures, error isolation, automatic removal on Reset, document
  close and add-in unload.
- **All SOLIDWORKS API libraries**: Simulation (`cosworks`), motion studies, DimXpert, Routing, Costing,
  Design Checker, FeatureWorks, Utilities, Toolbox, Sustainability, 3D printing, Design Library,
  command IDs (`swcommands`), Document Manager, PDM (`EdmLib`) and Workgroup PDM - typed casts and
  constants generated for each, available in scripts under their interop namespace names.
- Objects returned as plain `object` are typed across all libraries (detection cached per COM class).
- Editor completion learns the actual return types of `object`-returning API members once code ran.
- **Task-pane IDE**: tabs with automatic backups of untitled scripts, recent files, IntelliSense from the
  live session (follows SOLIDWORKS API return types without executing), signature help, hover info,
  F1 to the online SOLIDWORKS API help, live syntax checking, runtime-error markers, find/replace with
  regex, go to line, multi-caret editing, line operations, folding, light/dark themes, REPL Tab
  completion. Settings in `%LOCALAPPDATA%\SwPy\editor.json`.
- `swpy._editor` editor services and `swpy._host.call` entry point.
- `Model.planes`: default Front/Top/Right planes by position (works with templates that rename them).
- Return annotations and docstrings across `swpy.model` (power completion, hover and docs).
- User guide (`docs/guide`) with getting started, editor, scripting, model API, SOLIDWORKS API, packages,
  remote control, recipes, troubleshooting and a full API reference. Every runnable example is executed
  by the test suite (`tests/test_docs.py`).
- `pyproject.toml`, MIT license, contributing guide, `.editorconfig`, `.gitattributes`.
- Release package (`tools/package.ps1`): the SOLIDWORKS interop assemblies are no longer shipped; the
  add-in loads them from the user's SOLIDWORKS installation, whatever its version.

### Fixed
- Test fixtures no longer depend on stock plane names or on the selection state after closing a sketch.
- Closing a tab right after editing no longer raises an error dialog (syntax-check timer on a disposed editor).

### Removed
- Research spikes, the exit-crash bisection script and `tools/load.py` (superseded by `SwPy.Launcher`).

## [0.1.0] - 2026-10-06 (internal milestone)

### Added
- SOLIDWORKS add-in hosting embedded CPython via pythonnet, per-user COM registration without admin rights.
- Sessions, live output streaming, REPL-style results, user-only tracebacks, logging.
- Auto-typed COM proxies (`swpy.com`), generated typed casts and `swconst` enums.
- Pythonic model layer: units, dimensions, global variables, batch edits, mass, face/edge queries.
- Task-pane script editor with REPL.
- Out-of-process client (`swpy.client`), `# r:` package requirements, launcher, installer, bundled runtime.
