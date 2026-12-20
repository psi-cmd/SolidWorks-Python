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
| `mass_properties(items=None, *, include_hidden=True, coordinate_system=None, accuracy="medium")` | Explicit SI mass properties (`IMassProperty2`), same keys as `mass`. `items` restricts it to bodies/components; `coordinate_system` (a coordinate-system feature or `IMathTransform`) changes the reported centre; `accuracy` is `"lower"`, `"medium"` or `"higher"`. The selection must be empty (else `FeatureError`); explicit items temporarily populate it and the method clears it on exit |
| `configurations()`, `active_configuration` | Names of the document's configurations; name of the active one |
| `add_configuration(name, *, activate=True, comment="", description="", parent=None)`, `activate_configuration(name)`, `delete_configuration(name)` | Create a configuration (derived from `parent` if given) (name must be non-empty and unique, else `ValueError`); activate one (`KeyError` if missing; reacquire features and topology afterwards); delete an inactive one (the active one cannot be deleted) |
| `configuration_info(name=None)`, `rename_configuration(old, new)`, `update_configuration(name, *, description=, comment=, part_number=)` | `{"name", "description", "comment", "part_number", "parent", "children", "derived", "active"}` (default the active configuration); rename (the active one too; names must be unique); set description, comment, BOM part number (`None`: the document name) |
| `configuration_params(name=None)`, `set_configuration_params(name, values)` | A configuration's design-table parameters as text (`{"D1@Boss-Extrude1": "25.000000", "$STATE@Cut-Extrude1": "S", "$DESCRIPTION": ...}`, dimensions in document units); set them without Excel, creating the configuration if missing. Floats on dimensions are SI, a bool on `$STATE` means suppressed, text passes as is (`"25mm"`). Headers SOLIDWORKS refuses raise `FeatureError` naming them. See [swpy.configurations](#swpyconfigurations) |
| `design_table()`, `create_design_table(rows)` | The document's [`DesignTable`](#class-designtable) or `None`; insert one from `{configuration: {header: value}}` (needs Excel; `ValueError` if there is one already) |
| `Model.new_part(template=None, *, units=None)`, `Model.new_assembly(template=None, *, units=None)` | New document from a template path (default: the SOLIDWORKS default template); `units` `"mm"`, `"cm"`, `"m"` or `"inch"` (default: the template's) |
| `Model.open(path, *, configuration=None, read_only=False)` | Open a part, assembly or drawing silently; an open document is returned as is. Missing file `FileNotFoundError`, native load errors `FeatureError` |
| `Model.import_file(path, *, interconnect=False, structure=None, units=None, heal=None)` | Open a STEP, IGES, Parasolid, ACIS, ... file as a new unsaved document. Each option is a SOLIDWORKS import preference set for this load only and restored (`None` leaves the user's): `interconnect=False` turns 3D Interconnect off so the geometry becomes plain imported bodies; `structure` `"assembly"` (one part per body of a multi-part file) or `"part"` (one multibody part); `units` `"file"`, `"template"` or a unit name (`"mm"`, ... set after the import; the geometry is the same); `heal` turns check-and-repair and the automatic import diagnostics on or off. SOLIDWORKS documents and bad options raise `ValueError`, a missing file `FileNotFoundError`, native load errors `FeatureError` |
| `save_imported(path, *, folder=None, on_conflict="raise")` | Save an imported document. An imported assembly's components exist only in memory (paths inside the SOLIDWORKS installation) and saving the assembly alone leaves them there: each is saved first into `folder` (default the assembly's) under its own name, deepest first, then the assembly. Two components of different files with the same name, or a file already there: `on_conflict` `"raise"` (`FileExistsError`, nothing written), `"rename"` (`name_2`, `name_3`, ...) or `"overwrite"`. Returns the paths written |
| `activate()`, `close(*, save=False, discard=False)` | Make the document active; close it. Unsaved changes raise `FeatureError` unless `save=True` (saved first) or `discard=True` |
| `units` | Document unit system `"mm"`, `"cm"`, `"m"`, `"inch"` or `"custom"`; assignable. Only the user interface and equations change - the API stays SI |
| `material`, `set_material(name, *, database=None, configuration=None)`, `Model.materials(database=None)` | Part material name in the active configuration (or `None`); assign by name (`None` removes it) in the active configuration, a named one, a list or `"all"`, optionally from one database (`"SOLIDWORKS Materials"`; by default the one database that has the name, so DIN names such as `"1.0503 (C45)"` work). SOLIDWORKS ignores unknown names: they raise `ValueError` with close matches and the material unchanged. `materials()` lists the installed databases' materials as `{'name', 'database', 'category', 'density'}` (kg/m³) |
| `display_states()`, `display_state` (property), `add_display_state(name, *, activate=True)`, `rename_display_state(old, new)`, `delete_display_state(name)` | Display states of the active configuration, the active one first; `model.display_state = name` activates one. A new state copies the active one; the only state cannot be deleted. Visibility, colours and appearances are stored per display state |
| `color(component=None)`, `transparency(component=None)`, `set_color(rgb, *, component=None, transparency=None, display_state=None)` | Colour of a part, or of one assembly component (IComponent2 or name) without touching its part, in the active display state, a named one, a list or `"all"`; `rgb` and `transparency` in 0..1, lighting values kept. SOLIDWORKS keeps a colour as an appearance: on an entity without one it adds a `color` appearance, on one with an appearance it recolours that appearance; either way the latest of `set_color` and `set_appearance` shows. Channels are truncated to 8 bits (0.65 is stored as 165/255): `set_color` returns the colour read back. `color` / `transparency` are `None` for a component without its own |
| `set_appearance(appearance, *, on=None, display_state=None)`, `remove_appearance(*, on=None, display_state=None)`, `appearances()`, `Model.appearance_library(search=None)` | SOLIDWORKS appearances (`.p2m`): a library name (`"polished brass"`, or `"metal/brass/polished brass"` when the short name is ambiguous) or a path, on the whole part or `on=` a component (object or name; the part file is untouched), body, face or feature, in the active display state, a named one, a list or `"all"`; unknown names raise `ValueError` with similar ones. `remove_appearance` takes the appearances and colour off that entity only (a face keeps its own when the part's go). `appearances` lists the applied ones in the active display state as `{'file', 'entities'}`, `appearance_library` the installed ones as `{'name', 'path'}` |
| `set_decal(image, on, *, width=None, height=None, position=(0, 0), angle=0)`, `decals()`, `hide_decal(decal, hidden=True)`, `remove_decal(decal=None)` | Decals: an image file (png, jpg, bmp, tif, gif) on faces, a body, feature or component; `width` / `height` in m (one keeps the image's aspect ratio; neither leaves SOLIDWORKS' 1 m), `position` (x, y) m in the projection plane, `angle` deg. Returns and lists `{'id', 'image', 'width', 'height', 'position', 'angle', 'hidden', 'entities'}`; `hide_decal` / `remove_decal` take the id or that dict, `remove_decal()` removes all. Whether decals are drawn follows the user's display setting (Tools > Options > Display > Display decals) |
| `check_bodies()` | Geometry check of the part's bodies (`IBody2.Check3`), e.g. after an import: `[{'body', 'fault', 'entity'}]`, empty when every body is valid |
| `delete_features(features, *, children=False, absorbed=False)` | Delete features (`IFeature`, names or `Sketch` objects; in an assembly also mates); features depending on them raise `FeatureError` unless `children=True` deletes them too; `absorbed=True` also deletes consumed sketches; built-in features are refused before anything changes. Returns the deleted names in tree order |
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
| `sketch3d()` | `with model.sketch3d() as s:` - a spatial [`Sketch3D`](#class-sketch3d) with model-space `(x, y, z)` points in m |
| `extrude(sketch, depth, reverse=False, both=False, merge=True, draft=0, ..., end="surface", until2=None)` | Boss-extrude; `end="surface"`/`"vertex"`/`"body"` with `until`, `"next"` (up to next) or `"through_all"` without; `until2` ends the second direction (`both=True`) at a surface (`offset2`, `translate2`), a vertex or body (`end2`), or `end2="next"`. All options: [guide](12-building-models.md) |
| `cut(sketch, depth=None, reverse=None, both=False, ..., end="surface")` | Cut-extrude (`depth=None`: through all; `end` also `"body"`, `"through_next"`; `both=True` with depth and `end2="vertex"` (`until2`) or `"through_next"` ends the second direction; `reverse=None` tries the sketch normal, then the other direction when the first fails) |
| `revolve(sketch, angle=None, cut=False, merge=True, reverse=False, both=False, angle2=None, *, axis=None, thickness=None, thickness2=None, wall="center", until=None, end="surface", offset=0., until2=None, end2="surface", offset2=0., bodies=None)` | Revolve around the sketch's centerline (or `axis`) by `angle` (rad, full turn by default), or up to a face/plane (`until`, `offset` in m) or vertex (`end="vertex"`); `both=True` with `until` ends both directions there, `until2` ends the second (`offset2`, `end2="vertex"`); `bodies` sets the feature scope; thin wall as in `thin_extrude` |
| `fillet(edges, radius, *, propagate=True, distance2=None, distance2_face=None, conic_rho=None, conic_radius=None, curvature_continuous=False)` / `chamfer(edges, distance, angle=None, *, distance2=None, distance3=None, distance_face=None, propagate=True)` | Edge features; `distance2` makes the fillet asymmetric (`distance2_face` gets it), `conic_rho` / `conic_radius` / `curvature_continuous` set the profile (one radius only). Chamfer: `distance_face` takes `distance`; vertices take `distance`, `distance2`, `distance3` along `vertex.GetEdges()` |
| `dome(faces, height, *, reverse=False, elliptical=False)` | Dome of `height` m on faces (a spherical cap on a circular face; `elliptical=True` an elliptical surface on round faces); `reverse=True` makes a dent. Height and type are read back and the volume must grow (shrink when reversed). Deform features have no API in SOLIDWORKS 2026 |
| `shell(faces, thickness, outward=False, *, alternate=None)` | Shell; `alternate` = ordered `(face, thickness)` pairs |
| `edit_shell(feature, *, thickness=None, alternate=None)` | Change a shell's wall thickness and/or its other-thickness faces' thicknesses (one per face, in the creation order); faces cannot be added or removed (recreate the shell) |
| `sweep(profile, path, *, cut=False, merge=True, guides=None, twist=0.0, thickness=None, thickness2=None, wall="center", keep_normal=False, circular_diameter=None, orientation="path", direction=None, align_end_faces=False)` | Sweep a closed profile along a sketch or edge path; `twist` in rad, `guides` optional guide curves, `cut=True` removes material, `thickness` (m) makes a thin-wall sweep (`wall="two_side"` takes `thickness2`), `keep_normal` keeps the profile orientation instead of following the path tangent. `orientation`: `"path"`, `"guide"` (path and first guide), `"guides"` (first two guides), `"min_twist"` (3D paths) or `"direction"` (aligned with `direction=`, a plane, planar face, edge or axis); twist and guides together are refused (SOLIDWORKS drops the guides). `align_end_faces` carries the sweep through the faces the path starts and ends on |
| `loft(profiles, *, cut=False, merge=True, guides=None, closed=False, start_normal=False, end_normal=False, start_weight=None, end_weight=None, start_tangency=None, end_tangency=None, guide_influence="next_guide")` | Loft ordered profiles (sketches or model faces). `start_tangency`/`end_tangency`: `None`, `"normal"` (= the normal flags), `"faces"` (tangent to the faces around a face profile) or `"curvature"` (curvature continuous to them); the weights are positive native tangent lengths for boss lofts, at either end alone; `guide_influence`: `"next_guide"`, `"next_sharp"`, `"next_edge"` or `"global"` |
| `rib(sketch, thickness, *, both=True, reverse=False, reverse_material=None, normal=False, draft=None, draft_outward=False, draft_from_wall=False)` | Native rib from an open sketch. `reverse_material=None` picks the material side that meets the body (native side first); `True`/`False` force one side. `draft` (rad) tapers each face from the sketch plane (`draft_outward` widens; `draft_from_wall` holds the thickness where the rib meets the body) |
| `thin_extrude(sketch, depth=None, thickness=None, *, cut=False, reverse=False, merge=True, wall="center", thickness2=None, both=False, depth2=None, draft=0., draft2=None, until=None, offset=0., translate=False, end="surface", until2=None, direction=None, start=None, start_offset=0., bodies=None, cap_ends=None, corner_radius=None, end2="surface", offset2=0., translate2=False)` | Thin-wall extrusion or cut; `depth` and total wall `thickness` (required) in m. `wall`: `"center"` (symmetric), `"one_side"`, `"opposite"`, `"two_side"` (`thickness` / `thickness2` on each side). End conditions, draft, start and scope as in `extrude`; a thin cut goes against the sketch normal unless `reverse`. `cap_ends` closes a closed profile's ends, `corner_radius` rounds an open profile's corners; `merge=False` is boss-only |
| `base_flange(sketch, thickness, bend_radius, *, k_factor=0.5, symmetric=False, reverse=False, depth=None, bend_allowance=None, bend_deduction=None, reverse_thickness=False)` | Sheet-metal base flange (lengths in m, dimensionless K-factor). Open profiles require `depth`; `reverse_thickness` flips the side of the sketch the material lies on; an explicit bend allowance or deduction replaces the K-factor calculation |
| `edge_flange(edges, length, angle=pi/2, *, length_from="outer", position="inside", bend_radius=None)` | Edge flange on straight sheet-metal edges, one profile each. `length_from`: `"outer"` / `"inner"` virtual sharp or bend `"tangent"` (several edges: `"inner"` only); `position`: `"inside"`, `"outside"`, `"bend_outside"`; `bend_radius=None` takes the sheet-metal default |
| `miter_flange(sketch, edges, *, position="inside", bend_radius=None, gap=0.1e-3)` | Miter flange: an open profile on a plane normal to the first edge at its end, run along the edges; `gap` is the rip gap |
| `hem(edges, kind="open", *, length=None, gap=None, angle=None, radius=None, outside=False)` | Hem: `"open"` (length, gap), `"closed"` (length), `"tear_drop"` / `"rolled"` (angle, radius) |
| `sketched_bend(sketch, fixed, angle=pi/2, *, position="inside", reverse=False, bend_radius=None)` | Bend along sketch lines on a sheet-metal face; `fixed` is a point (x, y, z) on the side that stays; `position` also takes `"centerline"` |
| `lofted_bend(profiles, thickness, *, formed=True, bends=4)` | Lofted bend between two open profiles on parallel planes: formed, or bent with `bends` bend lines per segment |
| `convert_to_sheet_metal(fixed_face, thickness, bend_radius, *, bend_edges=(), gap=0.1e-3, keep_body=False)` | Turn a solid into sheet metal: `fixed_face` is the base, the faces at `bend_edges` become flanges |
| `break_corner(edges, distance, kind="fillet")` | Fillet or `"chamfer"` sheet-metal corner edges through the thickness |
| `jog(sketch, fixed, offset, angle=pi/2, *, dimension="inside", position="inside", flip=False, fix_projected_length=False, bend_radius=None)` | Jog along a one-line sketch on a sheet-metal face: the side away from the point `fixed` moves `offset` (`"inside"`: its faces shift by offset; `"outside"`: offset clear between the parts) through two bends of `angle`; the material is kept |
| `closed_corner(extend, match, kind="butt", gap=0.1e-3)` | Close the corner between two flanges: end faces `extend` of one against end faces `match` of the other. `"overlap"`: the extended flange runs to the other's outer face, the other stops `gap` short; `"underlap"`: the other way round; `"butt"`: both end `gap` apart across the diagonal |
| `sheet_metal_gusset(face1, face2, depth, width, thickness, *, offset, back="rounded")` | Formed gusset across a bend, between its two flat faces: `depth` from the bend's inner arc, `width` across, centred `offset` from the bend's end; back `"rounded"` or `"flat"` |
| `flattened` / `flatten(flat=True)` | Whether the flat pattern shows; unsuppress the Flat-Pattern (`flat=False` folds back) |
| `export_flat_pattern(path, *, bend_lines=True)` | Flat pattern to `.dxf` / `.dwg` (the part must be saved); returns the path |
| `helix(sketch, pitch=None, revolutions=None, *, clockwise=True, reverse=False, start_angle=0.0, taper=0.0, outward=False, height=None, spiral=False)` | Helix or spiral: give two of `pitch` / `height` (m) and `revolutions`; angles in rad |
| `variable_helix(sketch, first_pitch, first_diameter, regions, *, clockwise=True, reverse=False, start_angle=0.0)` | Variable-pitch helix; `regions` are cumulative `(height, diameter, revolutions)` tuples, lengths in m |
| `mirror(features, plane, merge=True, geometry=False, *, knit=False)` | Mirror features, or bodies (`merge` joins copies touching the plane, `knit` joins sheets), about a plane |
| `linear_pattern(features, direction, count, spacing, reverse=False, geometry=False, *, direction2=None, count2=1, spacing2=0., reverse2=False, seed_only2=False, skip=None)` | One- or two-direction pattern; counts include the seed, spacings in m. `seed_only2` patterns only the original seed along `direction2`; `skip` takes `(i, j)` pairs (`(0, 0)` is the seed) or native indices `i * count2 + j` |
| `circular_pattern(features, axis, count, angle=None, reverse=False, geometry=False, *, equal_spacing=True, count2=None, angle2=None, equal_spacing2=True, symmetric=False, skip=None)` | Pattern about an axis; `angle` is the total span in rad, or the increment if `equal_spacing=False`; counts include the seed. `count2` / `angle2` define the opposite direction, `symmetric=True` mirrors the first; `skip` lists first-direction instances (1..count-1) |
| `curve_pattern(features, curve, count, spacing=None, *, reverse=False, geometry=False, alignment="tangent", method="transform")` | Pattern along an edge, sketch segment or sketch; `count` includes the seed; `spacing` (m) between copies, or `None` to spread them equally from the seed to the curve's end (all the way round a closed curve). `alignment` `"tangent"` or `"seed"`; `method` `"transform"` or `"offset"`. A pattern whose copies fall off the body or past the curve's end (SOLIDWORKS keeps it with some or none) is removed and raises `FeatureError` |
| `fill_pattern(features, boundary, direction, spacing, *, margin=0., loop_spacing=None, geometry=False, layout="square", sides=6, stagger=None, count=None, seed_cut=None, seed_rotation=0.)` | Fill of existing features (or of a seed cut) on a planar face, oriented by a straight edge. `layout` (`build.FILL_LAYOUTS`): `"square"` rows, `"circular"` rings round the seed `loop_spacing` apart with copies about `spacing` apart, `"polygon"` regular `sides`-gon rings, `"perforated"` staggered rows (neighbours in the next row `spacing` away at +-`stagger` rad, default 60 deg). All lengths in metres; count determined by SOLIDWORKS unless `count` (instances per loop; not perforated). `seed_cut` (`build.FILL_SEED_CUTS`) with `features=None`: `("circle", diameter)`, `("square", side)`, `("diamond", diagonal)` or `("polygon", corner radius)` with `sides` sides, cut at the face centre and turned by `seed_rotation` rad. Count and seed size are applied through ModifyDefinition because SOLIDWORKS's own calls drop them |
| `sketch_pattern(features, sketch, *, centroid=True, geometry=False)` | Pattern to the sketch points of a sketch: the seed's centroid lands on each |
| `table_pattern(features, points, coordinate_system, *, centroid=True, geometry=False)` | Pattern to a table of `(x, y, z)` points (m) in a coordinate system's axes, the positions of each copy's reference point; the seed is not listed |
| `combine(bodies, operation="add", main=None)` | Native Boolean feature (`"add"`, `"intersect"`, `"subtract"`). Subtract: `bodies` are the tools and `main` the retained target; add / intersect: pass all input bodies and leave `main=None` |
| `replace_face(faces, surface)` | Replace faces with a sheet body (or a surface feature's body); the neighbouring faces extend or trim to it. The sheet stays in the part |
| `freeform(face, height=None, *, points=None)` | Deform a four-sided planar face with its edges fixed. `height` (m): push (> 0) or pull its centre along the outward normal. `points`: (point on the face, height) pairs; the surface passes through each point + height x normal. Native Freeform interpolates, so the highest point need not be a requested one and several points can overshoot between them; add height-0 points to hold areas down. A surface that misses a point by more than 10 um is removed and raises FeatureError |
| `parting_line(edges, pull, *, flip=False)`, `shut_off_surface(edges)`, `parting_surface(distance, *, mode="perpendicular", angle=0.0, reverse=False, knit=True, smooth=None)`, `tooling_split(sketch, cavity_depth, core_depth, *, interlock=None)`, `mold_surface_bodies()` | Mold tools, see [swpy.mold](#swpymold) |
| `draft_analysis(pull=(0, 1, 0), angle=radians(1), *, samples=48)`, `undercut_analysis(pull=(0, 1, 0), *, samples=24, offset=1e-6)` | Part: draft of every face against the pull - `[{'face', 'kind', 'min', 'max'}]` (rad; kind from `mold.DRAFT_KINDS`: 'positive', 'negative', 'requires draft', 'straddle') from the exact normals at tessellation samples - and undercuts: rays from each face along +-pull, `[{'face', 'up', 'down' (share seen from each side), 'kind': 'up' / 'down' / 'both' / 'undercut'}]`. Computed, since SOLIDWORKS' own analysis tools have no working API |
| `split_body(tools)` | Split bodies by cutting references, keeping the results in this part |
| `face_fillet(first, second, radius=None, *, center=None, propagate=True)` | Face-set fillet (radius in m); `center` selects a full-round middle face set |
| `variable_fillet(edge, start_radius, end_radius, *, middle_radius, view="*Isometric")` | Variable-radius fillet on one straight edge with midpoint control (radii in m) |
| `draft_faces(faces, neutral_plane, angle, *, reverse=False, propagate=None)` | Neutral-plane draft (rad, below 90 degrees): faces widen away from the neutral plane, `reverse` narrows; `propagate` adds tangent faces or the outer / inner / all loops |
| `delete_faces(faces, *, mode="delete")` | Delete faces; `mode` `"delete"`, `"patch"` (patch the adjacent faces) or `"fill"` (fill the opening) |
| `offset_faces(faces, distance)`, `move_faces(faces, *, translation=None, rotation=None, origin=(0, 0, 0))` | Native Move Face: signed normal offset (m); XYZ translation (m) or rotation (rad) about `origin` (m) |
| `move_copy_body(bodies, translation=(0, 0, 0), *, rotation=(0, 0, 0), origin=(0, 0, 0), copies=0)`, `delete_bodies(bodies, *, keep=False)` | Native Move/Copy Body (translation and origin in m, rotation in rad; `copies=0` moves, a positive count keeps the originals); delete bodies, or keep only them with `keep=True` |
| `polyhedron(faces, *, name=None)` | Solid from closed, outward-oriented planar polygon loops (SI) |
| `modify_feature(feature, edit, *, component=None)` | Call `edit(native_feature_data)` and commit it; do not rebuild inside the callback. `component` edits a part feature from an assembly; refused values raise `FeatureError` |
| `offset_plane(reference, distance)`, `reference_plane(references)` | Signed offset along the reference normal (m, outward for faces); plane from `(entity, constraint, SI value)` references, constraint native or a name (`"angle"`, `"tangent flip"`, `"mid"`, ...) |
| `reference_axis(references, *, auto_size=True)` | Reference axis, e.g. from two planes, points or a cylindrical face |
| `reference_points(references, *, kind="sketch_point", distance=None, percent=None, count=1)` | Reference point features; `kind` is `sketch_point`, `edge_center` (the centre of a circular edge, not a straight-edge midpoint), `face_center`, `intersection`, `projection` or `along_curve` (`distance` in m, `percent` 0-100, or `count` evenly spaced interior points) |
| `coordinate_system(origin=(0, 0, 0), *, rotation=(0, 0, 0), origin_ref=None, x_axis=None, y_axis=None, z_axis=None)` | Numeric (m / rad) or associative coordinate system with origin and axis references |
| `projected_curve(sketch, faces, *, reverse=False, view="*Isometric")`, `curve_edges(feature)`, `split_line(sketch, faces, *, both=False, reverse=False)` | Parametric sketch-on-face curve along the sketch normal; the curve's current edges, also after rebuilds where native `GetSegments` returns None; project a sketch onto faces and split their topology |
| `surface_extrude(sketch, depth=None, *, reverse=False, both=False, depth2=None, direction=None, start=None, start_offset=0., draft=0., draft2=None, until=None, offset=0., translate=False, end="surface", until2=None, cap_ends=False, delete_face=False, knit=None)` | Extrude open or closed sketch curves (or a face's outline: `delete_face` removes the face, `knit` joins the walls to the rest) into a sheet (`depth` in m; `both` splits it equally unless `depth2` is given). End conditions (`until`, `end` "surface"/"vertex"/"next"/"through_all", `offset`, `until2`), draft, `direction` / `start` / signed `start_offset` as in `extrude`; `cap_ends` closes the far end of a closed profile (both ends both ways, giving a solid) |
| `surface_revolve(sketch, angle=None, *, reverse=False, both=False, angle2=None, axis=None)` | Revolve sketch curves around a centerline (rad, full turn if `angle=None`; `axis` selects an external axis) |
| `surface_sweep(profile, path, *, guides=None, twist=0.0, keep_normal=False, circular_diameter=None, orientation="path", direction=None)`, `surface_loft(profiles, *, guides=None, closed=False, start_normal=False, end_normal=False, start_tangency=None, end_tangency=None)` | Sweep open or closed profile curves along a sketch or edge path (`twist` in rad, `orientation` as for `sweep`); loft ordered curves (sketches or model edges) into a sheet, `start_tangency`/`end_tangency` `None`, `"normal"` or `"faces"` (a surface loft has no feature data: no curvature end, weights or guide influence) |
| `boundary_surface(direction1, direction2=None, *, trim=False)` | Boundary surface through curves in one or two directions: whole sketches, model edges, and at most one curve as a list of sketch segments; `trim` cuts direction-1 curves at the outer direction-2 curves; no tangency or closed option (not applied by SOLIDWORKS); for more chains (or a chain of edges) make each curve a linked sketch with `curve_sketch(items)` |
| `curve_sketch(items)` | New 3D sketch of sketch segments or model edges converted from their source (SketchUseEdge3), so they follow parent edits: one curve as a whole sketch. Adds a sketch feature |
| `surface_offset(surfaces, distance, *, reverse=False)`, `surface_extend(edges, distance=None, *, linear=False, until=None, until_surface=None)` | Offset faces or surface features by `distance` (m), `reverse` flips the side; extend surface boundaries by `distance` (m), to a point or to a surface |
| `planar_surface(boundaries)`, `fill_surface(boundaries, *, resolution=2, continuity=None, faces=None, constraints=None, optimize=False, merge=False, solid=False)` | Planar sheet bounded by closed planar contours; fill a closed edge or sketch loop with a sheet; `continuity` "contact"/"tangent" per edge, `constraints` sketches, `merge` / `solid` knit or close |
| `ruled_surface(edges, length, *, mode="normal", direction=None, reverse=False, alternate_face=False, sew=False, reference=None, angle=None)` | Ruled sheet from edges (`length` in m). `mode`: `"tangent"`, `"normal"`, `"tapered"` / `"perpendicular"` (a `reference` plane, edge or axis; tapered takes `angle` 0..pi rad), `"sweep"` (requires a model-space `direction` vector); `alternate_face` selects the other adjacent face, `sew` requests knitting |
| `surface_cut(surface, *, reverse=False, keep_piece=-1, bodies=None)` | Cut solids with a surface or plane; `reverse` flips the retained side and every piece on it stays (`keep_piece` accepts only -1: SOLIDWORKS ignores a piece index), `bodies` restricts the affected solids |
| `surface_trim(tool, keep_points, *, mutual=False, sew=False, view="*Isometric", remove=False)`, `surface_untrim(entities, *, face_edges="internal", edge_mode="extend", distance=0.0, merge=True, trim_opposite=False)` | Parametric trim, one interior model-space point (m) per retained region (`tool` is a sketch or surface, or several surfaces with `mutual=True`; `remove=True` removes the picked regions instead; the selection view must not see the sheet edge-on, `view=None` uses the current one; a point off every region raises with the model unchanged); restore surface boundaries or fill holes (`trim_opposite` requires `merge=False`) |
| `thicken(surfaces, thickness, *, direction=0, merge=True, cut=False, bodies=None, fill_volume=False)`, `knit(surfaces, *, solid=False, merge=True, tolerance=1e-5)` | Thicken one sheet - a body, its feature or its faces (several sheets are refused; `direction`: 0 side 1, 1 side 2, 2 both; `cut=True` removes material; `fill_volume` makes or removes the solid a closed sheet encloses); knit surfaces (`solid=True` makes a solid from a closed shell and raises when it does not close; `tolerance` in m is the widest gap closed; `merge` joins coplanar faces) |
| `simple_hole(face, point, diameter, depth=None)` | Native simple hole (not Hole Wizard) |
| `hole(face, points, size, *, kind="tap", standard="GB", depth=None, drill_depth=None, fit="normal", fastener=None)`, `cosmetic_thread(edge, size, *, depth=None, standard="GB")` | Hole Wizard holes (`tap`, `clearance`, `cbore`, `csink`) and cosmetic threads, sized from the native tables and checked on the model ([swpy.holes](#swpyholes)) |
| `components(top_level=True)`, `component(name)`, `add_component(path, at, config, *, anchor="center")` | Assembly components; `anchor="origin"` puts the component origin at `at` (SOLIDWORKS puts the bounding-box centre there) |
| `add_components(items, *, fixed=False, anchor="origin")`, `fix(components, fixed=True)` | Insert many components in one native call (`AddComponents3`): `items` are `(path, at)`, `(path, at, rotation)` or dicts with `path`, `at`, `rotation`, `config`; `anchor="origin"` puts each component's origin at `at` (what `AddComponents3` does), `"center"` its bounding-box centre. `rotation` is 9 numbers or 3 rows giving the component's X, Y and Z axes in assembly coordinates (`Transform2` order, checked orthonormal and not mirrored). The files need not be open. Returns the components in order, each checked for its file, configuration and placement; nothing is fixed unless `fixed=True`. `fix` fixes components (objects, names or a list), `fixed=False` floats them |
| `remove_components(components)`, `replace_component(component, path, *, all_instances=False, config="", reattach_mates=True)` | Delete components (objects, names or a list) with the mates that use them, returning the names; replace one component, or every instance of its file, by another file in place (mates reattached), returning the new components |
| `hide(components, hidden=True, *, display_state=None)`, `show(components, *, display_state=None)` | Hide or show components in the active display state, a named one, a list or `"all"` (each state is activated in turn: the native call given names changes the active state) |
| `add_mate_reference(name, primary, kind="default", align="any", *, secondary=None, secondary_kind="default", secondary_align="any", tertiary=None, tertiary_kind="default", tertiary_align="any")`, `mate_references()`, `smart_mate(component, others=None)` | Mate references and SmartMates. A mate reference names up to three entities of a part or assembly with a kind (`assembly.MATE_REFERENCE_KINDS`: default, tangent, coincident, concentric, parallel) and an alignment (`assembly.MATE_REFERENCE_ALIGN`: any, aligned, anti_aligned, closest); it is read back (`mate_references()` lists `{'name', 'feature', 'references': [{'kind', 'align', 'entity'}]}`). SOLIDWORKS uses them only when a component is dragged in, not on AddComponent, so `smart_mate` does the matching: every reference of `component` meets the same-named one of another component and their entities are mated pairwise (the given kind; for default, concentric between round faces, else coincident). Returns `[(name, kind, mate)]`. Smart Fasteners have no API |
| `add_speedpak(kind="geometry", threshold=0.5, *, activate=False)`, `speedpaks()`, `use_speedpak(components, used=True)` | SpeedPak. `add_speedpak` adds a SpeedPak configuration under the active configuration of this assembly (`assembly.SPEEDPAK_KINDS`: 'geometry' - faces plus the bodies the threshold picks, 0 every body and 1 none - or 'graphics'), switches back to the parent unless `activate=True`, and returns its name; `speedpaks()` maps each SpeedPak configuration to its parent; `use_speedpak` makes subassembly components show the SpeedPak of their configuration, or the full one again |
| `set_flexible(components, flexible=True)`, `add_envelope(path, at=(0, 0, 0), config="", *, anchor="center")`, `set_envelope(components, envelope=True)`, `envelopes()` | Flexible subassemblies (their own mates solve in this assembly; SOLIDWORKS 2026 keeps the state as a `Default-_flexible1` configuration of the subassembly) and envelope components (reference only, out of BOMs). `add_envelope` puts the box centre (or the origin with `anchor="origin"`) at `at` - InsertEnvelope's own point lands elsewhere, so the component is moved there. Both go through `CompConfigProperties6` with every other setting kept and are read back |
| `add_exploded_view()`, `exploded_views()`, `explode_step(components, distance=0.0, direction="y", *, angle=0.0, axis="z", about_origin=False)`, `explode_steps()`, `delete_explode_step(name)`, `show_exploded(shown=True, name=None, *, view=None)` | Exploded views of the active configuration. `explode_step` moves components (objects, names or a list) `distance` m along an assembly axis (`"x"`, `"-y"` ...) and/or turns them `angle` degrees about `axis` (about each origin with `about_origin=True`); it makes an exploded view first if there is none, leaves it shown, and checks the movement by box centres and the turn by the component transforms. `explode_steps` lists `{'name', 'components', 'distance', 'direction', 'reverse', 'angle', 'axis', 'type'}`. `show_exploded` explodes or collapses the assembly, or in a drawing the drawing view given as `view=` (`swpy.drawing.show_exploded(view, shown=True)`) |
| `transform_component(component, transform)` | Apply an absolute assembly-space native `IMathTransform` to a component and solve the mates (existing mates may constrain the result; a fixed or suppressed component raises `FeatureError`) |
| `mate(a, b, kind, align, flip, distance, angle, ratio=None, pitch=None, plane=None, position="center")`, `mates()`, `component_planes(component)` | Mates (`kind="gear"` with `ratio=(teeth_a, teeth_b)`; `"screw"` / `"rack_pinion"` with `pitch=` travel per revolution; `"width"` / `"slot"` with `position`, `"symmetric"` with `plane`, `"hinge"` with entity pairs, `"linear_coupler"` with `ratio`, `"universal_joint"`, `"profile_center"`, `"lock"`, `"cam"` (multi-face tangent cam; planar follower face or vertex) - see the building guide). A refused mate is removed |
| `component_feature(component, name)`, `component_plane(component, name)`, `component_axis(component, name)` | A component feature's specific object (IRefPlane, IRefAxis, ...) taken from the component's part document, and a reference plane (`{"origin", "normal"}`) or axis (`{"origin", "direction"}`) mapped into assembly space. Use these instead of `GetSpecificFeature2()` on a feature reached through the component: that object reads part-space values too (one object shared by every instance), and after taking it from the assembly side, closing the part after the assembly crashed SOLIDWORKS in 5 of 10 runs (part side: 0 of 5; R4) |
| `component_point(component, point)`, `component_direction(component, direction)` | A part-space point (m) or direction of the component in assembly space (`swpy.assembly`; directions are rotated only) |
| `component_linear_pattern(...)`, `component_circular_pattern(...)`, `component_feature_pattern(components, pattern)`, `component_sketch_pattern(components, sketch, *, reference="center")`, `mirror_components(components, plane)` | Component patterns (linear with an optional second direction, circular over a total angle or by step, pattern-driven, sketch-driven) and mirrored copies; see the building guide |
| `motion_study(name=None, *, kind="basic")` / `motion_studies()` | Assembly: the motion study called `name` or a new one, activated (`"basic"` Basic Motion, `"animation"`, `"analysis"` Motion Analysis, with the SOLIDWORKS Motion add-in loaded) - a `swpy.motion.MotionStudy`; the names of the studies |
| `drive(driver, to=None, *, by=None, step=None, track=())` | Move a mechanism by stepping a distance or angle mate, or a temporary one between a pair of planes (past 90 deg, which the measurement folds back, the supplement is used so nothing jumps), to `to` or by `by`; stops at the first step the mate solver cannot meet (limits, locked rotation, a jammed chain). Returns `{"kind", "start", "value", "target", "complete", "stopped", "path"}` |
| `bom(top_level=True, *, include_excluded=False, parts_only=False)` | Bill of materials; `top_level=False` counts nested occurrences, `parts_only=True` leaves subassemblies out |
| `component_tree()` | Every component, nested ones included, in tree order: `{name, parent, depth, path, config, state, virtual, fixed}` |
| `set_component_state(component, state)` | `"suppressed"`, `"lightweight"` or `"resolved"`. Lightweight goes with the referenced file (every occurrence of it) and does not take while that file is open in its own window (raises) |
| `make_virtual(component)`, `add_virtual_part()`, `edit_virtual_part(component)` | Make a component virtual (returns the replacing virtual component); insert an empty virtual part; `with asm.edit_virtual_part(c) as part:` builds it (opens it in its own window, closes and rebuilds on exit) |
| `interference(coincident=False)` | Assembly interference detection: `[{"components", "volume"}]`, largest first |
| `collides(moves, *, contact=False)` | Assembly collision detection: `moves` maps components (or names) to a position (x, y, z) or a 16-number transform; the placed copies are checked against each other and the rest without moving anything; `contact=True` counts touching. Returns True / False. `collisions(moves)`: the overlapping pairs, `[{'components': (name, name), 'penetrating': True}]` (touching is not listed) |
| `neighbours(within=2e-3, *, contact=1e-6, patches=False, fit_depth=1e-3, facing=1e-3)` | Component pairs within `within` (m): kind overlap/contact/gap, closest distance, points, face type at each point (plane normal / cylinder axis and origin), nearest first; `patches=True` lists for touching pairs the faces lying on each other ("patches", planes with an "outline"), curved faces touching along a line ("lines"), on overlaps the faces pushed into each other by up to `fit_depth` ("fits"), and on every row the faces facing each other across up to `facing` ("gaps") |
| `create_drawing(template=None, views="standard", *, units=None)`, `add_view(..., scale=None)` (a number or a pair `(1, 1.5)`, stored as a ratio so the label reads 1:1.5), `add_sheet(name, size, *, scale, first_angle, template)`, `delete_sheet(name)`, `activate_sheet(name)`, `sheets()`, `views()` | A sheet keeps its scale, also a non-integer one like (1, 1.5) and after its first view (SOLIDWORKS rounds it on creation and rescales the sheet for the first view when automatic view scaling is on).  Drawings (`template`: path or name, e.g. `"gb"`; sheet `template`: `.slddrt` path or name such as `"a3 - gb"`) |
| `section_view(view, line, at, label="A", *, flip=False, exclude=None, auto_hatch=True)` (`exclude`: assembly components or names - `'bolt'` for every instance - shown uncut, such as shafts, pins and fasteners; `auto_hatch`: adjacent components get different hatch directions, the pattern still follows each material since the API cannot set a face hatch pattern), `detail_view(view, center, radius, at, label="B", *, scale=None)` | Drawing views; points are model points (3-tuples) or sheet positions (2-tuples). A section that cuts nothing raises `FeatureError` |
| `dimension(view, *entities, at=None, kind="smart")`, `model_items(view=None, kinds=("dimensions",))` | Drawing dimensions (kinds smart/horizontal/vertical/diameter/radius; `angular` - two straight edges, by default the angle the segments form; `chamfer` - the chamfer edge then the edge the angle is taken from: dimension 0 the angle, 1 the chamfer edge's length) and model items (each dimension once) |
| `tolerance(dd, kind="bilateral", lower=None, upper=None, *, hole_fit="", shaft_fit="")` | Dimension tolerance: `bilateral` (signed SI deviations), `symmetric` (`upper`), `limit`, `min`, `max`, `basic`, `none`, `fit` / `fit_with_tolerance` / `fit_tolerance_only` (`hole_fit="H7"`, `shaft_fit="g6"`). Returns `{"kind", "lower", "upper"}` as stored |
| `surface_finish(view, entity, at, roughness, *, kind="machined", method="", sampling="")`, `datum(view, entity, label, at)` | Surface-finish symbol with a leader to an edge/face (`machined`, `basic`, `not_machined`; `roughness` text such as `"Ra 1.6"`); datum feature symbol |
| `geometric_tolerance(view, entity, symbol, value, datums=(), *, at, diameter=False, material=None)` | Feature control frame: `symbol` from `drawing.GTOL_SYMBOLS` (flatness, parallelism, perpendicularity, position, runouts, ...), `value` in m (shown in drawing units) or text, up to three datums, `material` `mmc`/`lmc`/`rfs`; `entity` None for a free frame |
| `table(rows, at, *, template="", widths=None, row_height=None, text_height=None, font=None, merge=(), border=None)` (lengths m; FangSong for Chinese text by default; `merge` cell ranges `(row, col, last row, last col)`; `border` `"thin"`/`"normal"`/`"thick"` - a GB title block or parts list), `frame(*, binding=0.025, margin=0.01, thick=0.0005, thin=0.00025)` (sheet edge and GB border frame on a sheet without a sheet format; returns the frame box), `place_view(view, at)` (move a view, breaking its alignment), `view_arrow(at, label, *, direction=(0, -1), length=0.012, head=(0.0038, 0.0012), width=0.00025)` (GB viewing arrow and letter for a reference view), `revision(description, *, revision=None, approved="", at=None, template=None)`, `hole_table(view, at, *, origin=None, holes=None, start="A", template=None)` | General table (on a drawing sheet, or an annotation table in a part or assembly) of texts; a revision row (the sheet's one revision table is made on first use, top-right by default; returns its rows); hole table measured from a vertex (default the view's lower-left) over the view's circular edges |
| `weld_symbol(entity, symbol="FILL", left="", right="", *, contour="none", other_side=None, field=None, all_around=False)` | ISO weld symbol on an edge, face or sketch segment, in a part, assembly or drawing view: `symbol` from `drawing.WELD_SYMBOLS` (FILL, BUTT, BUSV ...), `left` / `right` texts (throat, length), `contour` from `drawing.WELD_CONTOURS`, `other_side=(symbol, left, right[, contour])`, `field` None / 'up' / 'down', `all_around`. Read back; `drawing.weld_symbol_text(weld)` gives `{'arrow', 'other', 'field', 'all_around'}` |
| `flat_pattern_view(part_path, at=(0.15, 0.15), *, config="", bend_lines=True)`, `bend_table(view, at, *, start="A", template=None)` | Drawing: a flat pattern view of a sheet-metal part, and its bend table (SOLIDWORKS' bendtable-standard template by default) with tags from `start` on the bends; returns the table rows, header first. `table(rows, at, ...)` also works in a part or assembly, as an annotation table at `at` (m) |
| `projected_view(view, at)`, `auxiliary_view(view, edge, at, label="C", *, flip=False)` | View projected towards `at`; view square onto a straight edge |
| `break_view(view, start, end, *, axis="x", style="straight")`, `crop_view(view, center, radius)`, `broken_out_section(view, center, radius, depth)` | Leave out the stretch between two points along the sheet's x or y (the view shortens by it less the break gap; `to_sheet` does not know the break); crop to a circle; cut a circular broken-out section `depth` deep (raises if nothing is hatched) |
| `note(text, at, *, view=None, font=None)`, `requirements(items, at, title="技术要求", *, font=None)` | Notes; Chinese text gets FangSong |
| `center_marks(view, *, holes=True, fillets=False, slots=False)`, `center_line(view, a, b=None)`, `axis_line(view, a, b, *, width=0.00025)` | Centre marks (each once), centre lines; an axis (thin dash-dot sketch line in the view between sheet positions) that dimensions measure from at model size - on a sheet not at 1:1 dimensions to a `center_line` measure wrongly |
| `bom_table(view, at, *, kind="top", template=None, config=None)`, `balloons(view, *, layout="square", style=None, numbers=None, gap=0.015, pitch=0.008)` | BOM table (`ITableAnnotation`), balloons `[(text, component)]`: BOM item numbers, or your own `numbers` (`{name: text}` or a function of the component name; made as note balloons, since SOLIDWORKS shows the BOM number whatever custom text it is given). `style` from `drawing.BALLOON_STYLES` (`"underline"` for GB); `layout="sides"` puts the balloons in a column each side of the view, slotted so no two leaders cross |
| `title_block(**fields)` | Set title-block properties; `{property: shown text}` |
| `save(path=None, *, on_warning="warn", references=False)`, `export(path, all_sheets=True, *, sheets=None, options=None, on_warning="warn")` | Save / save a copy in another format; images (`.jpg`, `.png` ...) bring the document to the front and redraw it first; image `options` `{"references": False}` (hide planes, axes, sketches, curves for the image) and `{"fit": True}` (zoom to the bodies / shown components, not counting hidden references). `options`: STEP `{"ap": 203 or 214}`, STL `{"binary", "units": "mm"/"cm"/"m"/"inch", "quality": "coarse"/"fine"}` (application settings, restored after the export). Native warnings (e.g. `RebuildError`) go out as `swpy.drawing.SaveWarning`; `on_warning="raise"` makes them a `FeatureError`, `"ignore"` drops them. `references=True` also saves changed documents the file references (an assembly after a component file was renamed) |
| `pack_and_go(folder, *, prefix="", suffix="", flatten=True, drawings=False, overwrite=False)`, `rename_component_file(component, name, *, save=True)` | Pack and Go: copy the document and every file it references into `folder`, names with `prefix` / `suffix`, the copies referring to each other (`flatten=False` keeps subfolders, `drawings=True` adds drawings found next to the files); the open document keeps its file; existing files raise `FileExistsError` unless `overwrite=True`. SOLIDWORKS leaves referenced files under the Windows temp folder out of Pack and Go, which raises `FeatureError` instead of packing part of the set. Returns the paths written, the document's first. `rename_component_file` renames a component's file in its folder (e.g. `"bracket_v2"`) and updates this assembly, saving it with its references unless `save=False`; other assemblies and drawings using the old file are not updated |
| `recognize_features(kinds=("extrude", "revolve", "holes", "fillets"), *, fix_sketches=False, allow_errors=False)` | FeatureWorks (`swpy.featureworks`): an imported part's dumb body (BaseBody feature) is recognized and rebuilt as features (`featureworks.RECOGNIZE`: extrude, volume, revolve, holes, fillets, ribs, base_flange, sketched_bend, edge_flange, hem). The add-in is loaded from install\\fworks\\fworks.dll when needed; the volume is checked against the body's. Returns the new feature names |
| `geometry_check(*, short_edge=1e-4, small_face=1e-4, sliver=1e-4, knife_angle=radians(5))`, `compare_geometry(modified, *, config="", modified_config="", report=None)` | SOLIDWORKS Utilities (loaded from install\sldutils when not running): counts of short edges, small and sliver faces, knife edges and vertices, discontinuous edges and faces; and the geometry comparison of this saved part with another - `{'faces': {'unique', 'modified'}, 'volumes': {'removed', 'added', 'common'}, 'area', 'volume', 'report'}` ((reference, modified) pairs, m2 / m3), read from the tool's HTML report. `report` must be a new folder |
| `design_check(standard="gb", *, report=None)` | SOLIDWORKS Design Checker against a shipped standard (`designcheck.standards()`: ansi, bsi, din, gb, gost, iso, jis) or a .swstd file: `{'failures': {'critical', 'high', 'medium', 'low'}, 'checks': [{'name', 'type', 'criticality', 'failures', 'passed'}], 'report'}`. Checks only (auto-correct shows a modal box per check it cannot fix, so it is not offered); `report` must be a new folder |
| `static_study(name="Static 1")`, `studies()`, `delete_study(name)` | SOLIDWORKS Simulation linear static study (`swpy.simulation.Study`, the add-in is loaded when needed; the document must be saved): `material(name, database=None)` on every solid body (default: the part's own), `fix(faces)`, `force(faces, (fx, fy, fz))` N in model coordinates or `force(faces, normal=N)`, `pressure(faces, Pa)` normal to the faces, `gravity((0, -9.81, 0))`, `mesh(size=None, tolerance=None, *, quality="high")` (m; returns nodes, elements), `run()` -> `{'stress' (max von Mises Pa), 'displacement' (max m), 'safety_factor' (yield / max von Mises), 'reaction' (N), 'nodes', 'elements'}`; `stress(component="von_mises")` and `displacement(component="resultant")` give (min, max), `reactions()` the summed reaction, `materials()` `[(name, E, yield)]`. Every fixture and load is read back; `run()` refuses a study without a fixture, load or material instead of letting the solver open a dialog |
| `add_camera(position, target=(0, 0, 0), *, name=None)`, `cameras()`, `view_camera(name)`, `scene()`, `set_scene(file=None, *, background=None, gradient=None, floor_shadows=None)`, `reset_scene()`, `lights()`, `render(path, *, width=1920, height=1080, quality="good")` | Cameras, scenes, lights (`swpy.render`). `add_camera` puts an aimed camera at `position` looking at `target` (m) and looks through it, checking position and direction through the view; `view_camera` returns `{'position', 'direction'}`. `set_scene` loads a `.p2s` scene by path or by the name of one SOLIDWORKS ships (`'Plain White'`), and/or sets a plain `background` or a `gradient` (top, bottom) in 0..1 RGB; `scene()` reads `{'file', 'background', 'top', 'bottom', 'floor_shadows', 'floor_reflections'}`; `reset_scene` goes back to the default. `lights()` lists `{'id', 'name'}`. `render` needs PhotoView 360, which SOLIDWORKS 2024 and later no longer have: it raises there (use `export` for a shaded image) |
| `zebra(on=True, *, stripes=None, ratio=None, colors=None)` | Zebra stripes on / off, stripe count, light-stripe share and the two colours (0-1 RGB); returns `{'on', 'stripes', 'ratio', 'colors'}` read back |
| `batch(rebuild=True)` | Context manager: freeze graphics and the feature tree, rebuild once at the end (if anything changed and `rebuild` is true). Nestable |

### `class Sketch`
Returned by `model.sketch(on)`; use it in a `with` block. Methods (sketch coordinates, m): `line`,
`centerline`, `circle`, `arc`, `rect`, `corner_rect`, `polyline`, `point`. Attributes: `feature` (the
sketch feature after the block), `segments`, `model`, `on`.

More sketch methods (`build.Sketch`; all coordinates in sketch space, m):

| Method | Description |
|---|---|
| `spline(points, natural=True)` | Interpolating spline through 2D points |
| `equation_curve(x, y, lower, upper, *, z=None)` | Native equation-driven spline. Expressions and bounds are native strings in document units, not SI. `x=""` gives explicit `y=f(x)` in 2D; otherwise `x`, `y` are functions of `t`; in 3D give all of `x`, `y`, `z` |
| `ellipse(center, major, minor)` | Ellipse from the centre and the major / minor axis endpoints |
| `conic(start, end, control, rho=0.5)` | Conic from `start` to `end`, tangent at both ends to the lines through `control` (the top vertex); the shoulder point `M + rho (control - M)` (M: chord midpoint) lies on it. `rho` in (0, 1): below 0.5 an ellipse arc, 0.5 a parabola, above a hyperbola |
| `polygon(center, vertex, sides, inscribed=True)` | Regular polygon; `inscribed=True`: `vertex` is a corner, `False`: `vertex` is an edge midpoint (across-flats = 2r, e.g. a hex nut) |
| `slot(start, end, width, *, dimension=False, mode="straight", third=None, clockwise=False)` | Slot; `mode`: `"straight"` (two cap centres), `"center"` (midpoint and one cap centre), `"center_arc"` (arc centre, first cap centre, `third` = second cap centre), `"three_point_arc"` (two cap centres, `third` = point on the centreline arc); `clockwise` only for `center_arc` |
| `gear(center, module, teeth, **options)` | Closed involute spur gear outline; options as for `gear_outline` |
| `to_sketch(point)`, `to_model(point)` | Transform a model-space 3D point to sketch space; a sketch-space point (2D or 3D) to model space |
| `project(items, chain=False, inner_loops=False)` | Convert / project model edges, faces or sketch entities onto the sketch (a face: outer loop; `inner_loops=True`: only the holes; `chain=True` refused, SOLIDWORKS ignores it; FeatureError when nothing converts) |
| `offset(items, distance, both=False, chain=False, construction=False, dimensions=False, *, cap_ends=None, base_construction=False)` | Native sketch offset; the signed distance follows SOLIDWORKS' offset orientation (closed profile: positive outward), `chain` follows connected segments, `cap_ends` `"arc"`/`"line"` closes an open chain offset both ways, `construction=True` / `base_construction=True` make the new / original segments construction geometry |
| `constrain(items, kind)` | Add a geometric relation by native enum value or name (`"tangent"`, `"equal"`, `"midpoint"`, `"pierce"`, any `swConstraintType_e` name); refused when not allowed for the entities (FeatureError), removed and raised when it over-defines the sketch |
| `dimension(items, at, *, kind="auto", value=None, driven=False, configurations=None)` | Sketch dimension (`kind` `"auto"` - an angle between two lines -, `"horizontal"`, `"vertical"`, `"radius"`, `"diameter"`); `value` in m or rad for the active configuration, or `configurations` `"all"` / names; a driving dimension on fully defined geometry is refused, `driven=True` measures |
| `trim(segment, at)` | Trim the part of a segment picked at `at` to its nearest intersections (`at` must pick `segment`); returns the current segments |
| `trim_picks(picks, *, mode)` | Trim by sketch pick positions; `mode` `"corner"` (two picks on the portions to keep), `"outside"` / `"inside"` (two boundary picks, then crossing-segment picks), `"two_entities"`, `"entity_point"` (one pick), `"entities"` (power trim at nearest intersections) |
| `extend(segment, at)` | Extend a segment near `at` (a point on it) to the next intersection |
| `split(segment, at, *, second=None)` | Split an open segment at one point, or a closed segment at two (`second`) |
| `fully_define(*, datum=None, relations=1023, dimensions=True, items=None, horizontal_datum=None, vertical_datum=None, horizontal_scheme="baseline", vertical_scheme="baseline", horizontal_placement="below", vertical_placement="left")` | Automatically constrain the whole sketch or `items`; `datum` defaults to the origin point, the schemes are `"chain"`, `"baseline"`, `"ordinate"`. Returns whether the *entire* sketch is fully constrained |

`build.gear_outline(module, teeth, *, pressure_angle=radians(20), addendum=1.0, dedendum=1.25, rotation=0.0, points=8)`
returns the closed outline of a standard involute spur gear around the origin as drawing steps:
`("spline", [points])` for flanks and `("arc", start, end)` (counter-clockwise about the origin) for tips
and roots. `addendum` / `dedendum` are multiples of the module; tooth 0 is centred on `rotation` (rad); an
internal gear's tooth spaces use the same outline with the two swapped.

### `class Sketch3D`
Returned by `model.sketch3d()`; a [`Sketch`](#class-sketch) whose points are model-space `(x, y, z)`
triples in m. Supports `line`, `centerline`, `point`, `spline`, `equation_curve` (all three of `x`, `y`,
`z`) and `to_sketch` / `to_model` (identity); planar-only operations (`circle`,
`arc`, `rect`, `ellipse`, `polygon`, `offset`, `project`, `trim`, `extend`, `split`, `slot`,
`fully_define`, ...) raise `TypeError`.

### `class FeatureError(RuntimeError)`
Raised by the building, assembly, drawing and export methods when SOLIDWORKS refuses an operation.
Predefined in scripts. Attributes: `what` (the operation, e.g. `"extrude"`, or `None`), `native`
(SOLIDWORKS' own messages about the failure, also appended to the message), `advice` (SwPy's
suggestion of what to change, such as `try the other direction (reverse)`; it stays in the message
next to SOLIDWORKS' reasons, while a guess is replaced by them). A merging feature that
only touches the part (zero-thickness contact) is deleted and raised as well.

### Modules `swpy.build`, `swpy.assembly`, `swpy.drawing`
`swpy.simulation`: `simulation()` (the ICosmosWorks API object; the add-in is loaded only when `GetAddInObject` has none - LoadAddIn on a loaded add-in unloaded it), `static_study(model, name)`, `studies(model)`, `delete_study(model, name)`, `Study`, constants `STRESS` and `DISPLACEMENT` (component names).

`swpy.render`: `add_camera(model, position, target=(0, 0, 0), *, name=None)`, `cameras(model)`, `view_camera(model, name)`, `scene(model)`, `set_scene(model, file=None, *, background=None, gradient=None, floor_shadows=None)`, `reset_scene(model)`, `lights(model)`, `render(model, path, *, width=1920, height=1080, quality='good')`, `renderer_available()` - the Model methods above. Camera getters keep the values a camera was made with and `InsertCamera` ignores `GetCameraDefinition`, so cameras are made, then aimed, then checked through the view; the field of view cannot be set (`NotImplemented`).

`swpy.featureworks`: `featureworks()` (the IFeatureWorksApp object; SOLIDWORKS 2026 does not register the add-in, so it is loaded by path, only when `GetAddInObject` has none), `recognize_features(model, kinds=..., *, fix_sketches=False, allow_errors=False)`, `RECOGNIZE` (kind -> fwAutomaticRecognitionOptions_e bit). Routing (the add-in is not installed here - only its interop library) and PDM (no vault view) are not wrapped.

`swpy.utilities`: `utilities()` (the IUtilities add-in object, loaded by path when not running), `geometry_check(model, ...)`, `compare_geometry(reference, modified, *, reference_config="", modified_config="", report=None)` (Models or paths of saved parts). The thickness analysis of the add-in threw E_FAIL in SOLIDWORKS 2026 and is not wrapped.

`swpy.designcheck`: `design_checker()` (the ISWDesignCheck add-in object, loaded from install\dsgnchk when not running), `standards()`, `design_check(model, standard="gb", *, report=None)`, `LEVELS` (critical, high, medium, low). Check Builder calls (CreateChecksFromSWFile, CheckAgainstExistingFile) wait for the user and are not wrapped.

The implementations behind the `Model` methods above, as functions taking the model first
(`build.extrude(model, ...)`); constants `assembly.MATES` (made with `AddMate5`), `assembly.DATA_MATES` (screw, rack_pinion: `CreateMate`), `assembly.ADVANCED_MATES` (width ... lock: `CreateMate`), `assembly.EXPLODE_AXES` (axis names of explode steps), `assembly.MATE_REFERENCE_KINDS` and `assembly.MATE_REFERENCE_ALIGN` (mate reference kinds and alignments), `assembly.SPEEDPAK_KINDS` (SpeedPak types) and `assembly.ALIGN` list the mate kinds and
alignments, `assembly.LINE_ANGLE` is how far from opposite (rad) the normals of a line contact may be.
`swpy.drawing` also has view helpers: `show_exploded(view, shown=True)` (an assembly view exploded or collapsed), `to_sheet(view, point, component=None)` (sheet position of a model point, or of a point in `component`'s part space), `entity_component(entity)` (the component an edge/face of an assembly view belongs to; its geometry is in part space),
`view_edges(view, component=None)` (`Edges` shown in a view; in an assembly view, of every visible component, or of one given as a component or its name - in a section view, of the view's own copy of it), `dimension_value(display_dimension)` (SI value),
`table_text(table)` (rows of a drawing table), `drawing_templates()` and `sheet_formats()`
(`{name: path}` of the installed `.drwdot` / `.slddrt` files).
`swpy.build` also has the diagnostics: `native_messages()` (SOLIDWORKS' queued messages as
`[(text, id, type)]`, emptying the queue), `diagnosed(fn)` (decorator: a `FeatureError` from `fn`
carries the native reasons; applied to every public function of build, assembly, drawing and holes
that takes the model first) and `problems(model, rebuild=True)` (behind `Model.problems`).

Pattern option maps: `build.CURVE_ALIGNMENTS` (tangent, seed) and
`build.CURVE_METHODS` (transform, offset).
Sheet-metal option maps: `sheetmetal.JOG_DIMENSIONS` (inside, outside),
`sheetmetal.JOG_POSITIONS` (centerline, inside, outside, bend_outside),
`sheetmetal.CLOSED_CORNERS` (butt, overlap, underlap) and
`sheetmetal.GUSSET_BACKS` (rounded, flat).

### `class Dims`
Returned by `model.dims`.

| Member | Description |
|---|---|
| `dims[name]` | SI value of a dimension (`"D1@Boss-Extrude1"`); `KeyError` if missing |
| `dims[name] = value` | Set the SI value and rebuild (deferred inside `model.batch()`) |
| `name in dims` | Whether the dimension exists |
| `names()` | Names of all displayed dimensions of all features |
| `items()` | `{name: SI value}` |
| `get_values(name, configurations=None, *, activate="auto")` | SI values of one dimension by configuration, `{configuration: value}` in the requested order. `configurations` is `None` (active), `"all"`, a name or a list of names; an unknown name raises `ValueError`. Read without activating anything; the native read gives a false 0 for a configuration not built since its value changed, so `"auto"` checks an inactive 0 by activating it (and restores the original; geometry proxies obtained earlier are then invalid). `activate=False` returns such a value as `None`; `True` reads all by activation |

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

### `dispatch_array(items)`
Explicit `SAFEARRAY(VT_DISPATCH)` (a .NET `DispatchWrapper[]`) from a sequence of objects, instead of the
default `SAFEARRAY(VT_VARIANT)`. Used for the API arguments that need it; an array that is already one is
returned unchanged.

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

## swpy.documents
The implementations behind `Model.new_part`, `new_assembly`, `open`, `activate`, `close`, `units`,
`material` and `materials`, as functions: `new(kind, template=None, *, units=None)` (`kind` `"part"`
or `"assembly"`), `open_doc(path, *, configuration=None, read_only=False)`, `activate(model)`,
`import_file(path, *, interconnect=False, structure=None, units=None, heal=None)`, `save_imported(model, path, *, folder=None, on_conflict="raise")`, `pack_and_go(model, folder, *, prefix="", suffix="", flatten=True, drawings=False, overwrite=False)`, `close(model, *, save=False, discard=False)`, `units(model)`, `set_units(model, value)`,
`color(model, component=None)`, `transparency(model, component=None)`, `set_color(model, rgb, *, component=None, transparency=None, display_state=None)`, `remove_appearance(model, *, on=None, display_state=None)`, `set_decal(model, image, on, *, width=None, height=None, position=(0, 0), angle=0)`, `decals(model)`, `hide_decal(model, decal, hidden=True)`, `remove_decal(model, decal=None)`,
`set_appearance(model, appearance, *, on=None, display_state=None)`, `appearances(model)`, `appearance_library(search=None)`, `check_bodies(model)`,
`display_states(model)`, `active_display_state(model)`, `add_display_state(model, name, *, activate=True)`, `activate_display_state(model, name)`, `rename_display_state(model, old, new)`, `delete_display_state(model, name)`,
`material(model, configuration=None)` (`(name, database)` or `None`),
`set_material(model, name, *, database=None, configuration=None)` and `materials(database=None)`
(read from the `.sldmat` files SOLIDWORKS lists, read-only). `UNITS` maps the unit names to
`swUnitSystem_e` values.

## swpy.sheetmetal
The implementations behind the `Model` sheet-metal methods (`edge_flange`, `miter_flange`, `hem`,
`sketched_bend`, `lofted_bend`, `convert_to_sheet_metal`, `break_corner`, `jog`, `closed_corner`, `gusset` (`Model.sheet_metal_gusset`), `flattened`, `flatten`,
`export_flat_pattern`) as functions taking the model first. `POSITIONS` maps `"inside"`,
`"outside"`, `"bend_outside"` to `swFlangePositionTypes_e`, `LENGTH_FROM` the length references to
`swFlangeDimTypes_e`, `HEMS` the hem kinds to `(swHemTypes_e, required arguments)`, `CORNERS` the
break-corner kinds to `swBreakCornerTypes_e`.

## swpy.motion
`motion_study(model, name=None, *, kind="basic")` and `motion_studies(model)` behind the `Model`
methods; `KINDS` maps the study kinds to `swMotionStudyType_e`, `GRAVITY` the gravity directions to
`(swSimulationGravityAxisName_e, reversed)`.

### `class MotionStudy`
| Member | Description |
| --- | --- |
| `name`, `study` | The study's name and its native `IMotionStudy` |
| `motor(face, speed=None, *, linear=False, distance=None, start=0.0, duration=None, amplitude=None, frequency=None, reverse=False, direction=None)` | Rotary (or `linear=True`) motor on the component owning `face`: constant `speed` (rad/s, m/s), a `distance` over `duration` s from `start`, or an oscillation `amplitude` at `frequency` Hz; returns the motor feature |
| `gravity(direction="-z", strength=9.80665)` | Gravity along `"x"`, `"-x"`, `"y"`, `"-y"`, `"z"`, `"-z"` (m/s2) |
| `force(face, magnitude, *, torque=False, direction=None, reverse=False)` | Constant action-only force (N) along the face normal or axis, or torque (N m); Motion Analysis |
| `spring(end1, end2, stiffness, free_length)` | Linear spring (N/m, m) between faces, edges or vertices of two components; exact in Motion Analysis, rough in Basic Motion; returns the spring feature |
| `motors()` | The study's motor features |
| `duration` | Study length in s (settable) |
| `calculate()` | Run the study |
| `kind`, `frame_rate` | `"basic"` / `"animation"` / `"analysis"`; output frames per second (16 Basic Motion, 25 Motion Analysis) |
| `poses(times, components=None)` | `[{"time", "transforms": {name: Transform2 ArrayData}}]` at the output frame at or before each time (`"time"` is the frame's), for the components (default all) |
| `end_state(component)` | Motion Analysis, at the end of the study: `{"position" (centre of mass), "velocity", "acceleration", "angular_velocity", "angular_acceleration", "euler_angles"}` in SI and radians |
| `mate_load(mate)` | Motion Analysis, at the end of the study: `{"force" (N), "torque" (N m about the assembly origin)}` |
| `history(components=(), mates=())` | Motion Analysis: calculates and records every solver step (~600/s): `[{"time", "components": {name: end_state-like}, "mates": {name: mate_load-like}}]` |
| `close()` / `delete()` | Back to the Model tab (components return) / close and delete the study |

`rotation_about(transform0, transform1, axis)` gives the signed angle (rad, -pi..pi) a component
turned about a unit axis between two `Transform2` arrays.

## swpy.configurations
Configurations through the configuration API (no Excel) and design tables (an Excel workbook
embedded in the document) behind the `Model` methods. Headers are SOLIDWORKS' design-table
parameters: `D1@Feature` dimensions, `$STATE@feature` (S/U), `$STATE@comp<n>` (R/S),
`$CONFIGURATION@comp<n>`, `$DESCRIPTION`, `$PARTNUMBER`, `$COMMENT`, `$PRP@property`, `$COLOR`, ...
`component_ref(component)` gives the `comp<n>` part (`bracket<2>` for component `bracket-2`).
Values are converted as in `set_configuration_params`; cells read back as stored (`"0.015m"`,
`"25mm"`, `"S"`).

### `class DesignTable`
| Member | Description |
| --- | --- |
| `rows()`, `headers()` | `{configuration: {header: text}}` read from the embedded worksheet (stops at the first empty header or name); the header row |
| `update(rows)` | Merge rows: new headers and configurations are appended, `None` clears a cell; SOLIDWORKS creates the configurations and applies the table. Returns `rows()` |
| `export(path)` | Save as `.xlsx` / `.xls`; returns the absolute path |
| `delete()` | Delete the table; its configurations stay |

Each call opens the embedded workbook in Excel from SOLIDWORKS' thread (a few seconds to create).
An Excel add-in that raises a dialog while the workbook opens (a VBA error) stalls the call until the
dialog is closed: disable it in Excel. A configuration made by `SetConfigurationParams` directly
(not through `set_configuration_params`, which creates it first) is a table configuration that a
later table update offers to delete in a modal prompt.

## swpy.weldments
Structural members from SOLIDWORKS' weldment profile library (the `.sldlfp` library parts in the
configured weldment-profile folder, sizes are their configurations; no dimensions kept here), behind
the `Model` methods:

| Member | Description |
| --- | --- |
| `profiles(standard=None)`, `profile_sizes(standard, kind)` | `{standard: [kinds]}` (or `{kind: path}` for one standard); sizes of a kind (`'40 x 40 x 4'`) |
| `Model.structural_member(path, standard, kind, size, *, corner="miter", angle=0.0, mirror=False, groups=None)` | Member along a sketch (its non-construction segments) or segments; corner treatment `miter` / `butt1` / `butt2` / `None` where a group's segments meet; `groups` - several segment lists in one feature (later groups are trimmed against earlier ones). Adds the weldment feature first if missing. Unknown standards, kinds and sizes raise `ValueError` listing what is installed |
| `Model.weldment_trim(bodies, boundary, *, gap=0.0)` | Trim/extend bodies to bodies or faces (a body in both lists is refused) |
| `Model.end_cap(faces, thickness, *, offset=0.0)` | End caps on open member ends, outward, inset by `offset` |
| `Model.gusset(face1, face2, thickness, d1, d2, *, location="middle", sides="both")` | Triangular gusset between two planar member faces meeting at an edge |
| `Model.cosmetic_weld_bead(faces, other_faces, size)` | Cosmetic welds between two nonempty face sets; returns a list of weld features; no added solid material |
| `Model.fillet_weld_bead(faces, other_faces, size, *, edge_count=1)` | Full-length one-sided solid fillet, no penetration, all specified intersecting edges included; native geometry restrictions apply |
| `Model.cut_list()` | Updated cut list: `[{"name", "quantity", "length" (m, at the document's display precision), "description", "material", "bodies", "properties"}]` |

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

## swpy.mold
Mold tools in SOLIDWORKS' order, behind the `Model` methods of the same names (lengths m, angles rad):

| Function | Description |
|---|---|
| `parting_line(model, edges, pull, *, flip=False)` | Parting line along a closed edge loop (checked here: SOLIDWORKS calls an open chain separable), pull direction normal to the plane or planar face `pull` (`flip` reverses). SOLIDWORKS sorts the faces into core and cavity surface bodies; a part that does not separate raises `FeatureError` and the feature is removed |
| `shut_off_surface(model, edges)` | Close the through-openings bounded by `edges` (an edge of each opening's loop) |
| `parting_surface(model, distance, *, mode="perpendicular", angle=0.0, reverse=False, knit=True, smooth=None)` | Sheet grown `distance` out from the parting line; `mode` `"perpendicular"` (to the pull), `"tangent"` / `"normal"` (to the faces, tilted by `angle`); `smooth` a blend distance between edges (None: sharp) |
| `tooling_split(model, sketch, cavity_depth, core_depth, *, interlock=None)` | Extrude the block outline `sketch` `cavity_depth` along the pull and `core_depth` against it, and cut it into cavity and core solids with the surfaces from the mold folders. With `interlock=angle` the parting surface stays inside the outline and the sketch plane lies off it; ruled interlock faces join them (SOLIDWORKS leaves a small void at the parting surface's corners). Raises `FeatureError` when the surfaces are missing or no core and cavity were made |
| `mold_surface_bodies(model)` | `{"core": [...], "cavity": [...], "parting": [...]}` sheets of the mold folders |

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
