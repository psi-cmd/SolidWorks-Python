# 12. Building models

Create parts, assemblies and drawings from Python with a few readable calls. Everything is in SI units,
works with any document template, and **raises `FeatureError` with a reason** where the raw API would
fail silently.

## Parts: sketch, then feature

```python live
import os, tempfile
out = os.path.join(tempfile.gettempdir(), "swpy-guide")

tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
plate = Model(sw.NewDocument(tpl, 0, 0, 0))

with plate.sketch(plate.planes.front) as s:          # sketch on a plane ...
    s.rect((0, 0), 100 * mm, 60 * mm)
plate.extrude(s, 20 * mm)

with plate.sketch(plate.faces.normal(Z).largest()) as s:   # ... or on a planar face
    s.circle((0, 0), 10 * mm)
plate.cut(s)                                           # through all

plate.fillet(plate.edges.parallel(Z), 5 * mm)          # the four vertical edges
plate.chamfer(plate.faces.normal(Z).edges.circular(), 1 * mm)
print(round(to(plate.mass["volume"], mm**3)), "mm^3")
```

### Sketching

`with model.sketch(on) as s:` opens a sketch on a plane (`model.planes.front`, a reference plane
feature) or a planar face, and closes it at the end of the block. Coordinates are **sketch
coordinates** `(x, y)` in metres; entities are placed exactly (no snapping).

| Method | Draws |
|---|---|
| `s.line(start, end)` | Line |
| `s.centerline(start, end)` | Construction centerline (the axis for `revolve`) |
| `s.rect(center, width, height)` | Rectangle around a center |
| `s.corner_rect(corner1, corner2)` | Rectangle by two corners |
| `s.circle(center, radius)` | Circle |
| `s.arc(center, start, end, clockwise=False)` | Arc |
| `s.polyline(points, close=True)` | Connected lines |
| `s.point(p)` | Sketch point |
| `s.spline(points, natural=True)` | Interpolating spline |
| `s.ellipse(center, major, minor)` | Ellipse by axis endpoints |
| `s.polygon(center, vertex, sides, inscribed=True)` | Regular polygon; `vertex` lies on the defining circle: a corner when `inscribed=True` (across corners = 2r), the middle of a flat when `False` (across flats = 2r, e.g. a hex nut) |
| `s.gear(center, module, teeth, *, pressure_angle=20°, addendum=1.0, dedendum=1.25, rotation=0, points=8)` | Closed involute spur gear outline (flank splines, tip and root arcs; no undercut). Internal gear: cut `addendum=1.25, dedendum=1.0` from a ring. The pure outline is `swpy.build.gear_outline` |
| `s.project(items, chain=False, inner_loops=False)` | Native Convert Entities projection: a face gives its outer loop, `inner_loops=True` only its holes; `chain=True` is refused (SOLIDWORKS ignores it); nothing converted (edge-on) raises |
| `s.constrain(items, kind)` | Geometric sketch relation by native enum or name (horizontal, vertical, parallel, perpendicular, tangent, coincident, concentric, equal, collinear, midpoint, pierce, fixed, ...). Relations SOLIDWORKS does not allow for the entities are refused before adding; one that over-defines the sketch is removed and raises |
| `s.offset(items, distance, both=False, chain=False, construction=False, dimensions=False, *, cap_ends=None, base_construction=False)` | Native sketch offset; returns new segments. Closed profiles: positive outward; `chain` follows connected segments; `cap_ends` `"arc"`/`"line"` closes an open chain offset both ways; zero distance refused |
| `s.to_sketch(point)` / `s.to_model(point)` | Convert between model and sketch coordinates |

After the block, `s.feature` is the sketch feature; pass `s` (or any sketch feature) to the feature
methods.

### Features

| Method | Creates |
|---|---|
| `extrude(sketch, depth=None, reverse=False, both=False, merge=True, draft=0, draft2=None, *, until=None, offset=0, translate=False, depth2=None, end="surface", direction=None, start=None, start_offset=0, bodies=None, until2=None, end2="surface", offset2=0, translate2=False)` | Boss-extrude; `end`: `"surface"`, `"vertex"`, `"body"`, `"next"`, `"through_all"` |
| `cut(sketch, depth=None, reverse=None, both=False, draft=0, draft2=None, *, until=None, offset=0, translate=False, flip=False, depth2=None, end="surface", direction=None, start=None, start_offset=0, bodies=None, until2=None, end2=None)` | Cut-extrude; default through all; `end`: `"surface"`, `"vertex"`, `"body"`, `"through_next"`. `reverse=None` (single direction) tries the sketch normal, then the opposite direction if the first fails (a sketch beside the part, an `until` target on the other side); `True`/`False` force it |
| `revolve(sketch, angle=None, cut=False, merge=True, reverse=False, both=False, angle2=None, *, axis=None, thickness=None, thickness2=None, wall="center", until=None, end="surface", offset=0., until2=None, end2="surface", offset2=0., bodies=None)` | Revolve around sketch centerline or explicit axis, by angle or up to a surface/vertex |
| `offset_plane(reference, distance)` | Signed offset along the reference's normal (outward for a face) |
| `reference_plane(references)` | One to three (entity, constraint, SI value) tuples; constraint native or `"parallel"`, `"perpendicular"`, `"coincident"`, `"distance"`, `"angle"`, `"tangent"`, `"project"`, `"mid"`, with `" flip"` for the other rotation or side |
| `draft_faces(faces, neutral_plane, angle, *, reverse=False, propagate=None)` | Neutral-plane draft: faces widen away from the neutral plane, `reverse` narrows; `propagate` `"tangent"`/`"outer"`/`"inner"`/`"all"` adds faces |
| `sweep(profile, path, *, cut=False, merge=True, guides=None, twist=0, thickness=None, thickness2=None, wall="center", keep_normal=False, orientation="path", direction=None, align_end_faces=False)` | Solid sweep or sweep cut. `orientation="guide"`/`"guides"` turns the profile with the first (two) guide curves, `"min_twist"` for 3D paths, `"direction"` keeps it aligned with `direction=`; `align_end_faces` ends a cut on slanted start/end faces instead of square to the path |
| `loft(profiles, *, cut=False, merge=True, guides=None, closed=False, start_normal=False, end_normal=False, start_weight=None, end_weight=None)` | Ordered profile loft or loft cut |
| `rib(sketch, thickness, *, both=True, reverse=False, reverse_material=None, normal=False)` | Rib from an open profile; `reverse_material=None` picks the side that reaches the body (the native side depends on the line direction), `True`/`False` force it |
| `polyhedron(faces, *, name=None)` | Native planar B-Rep solid |
| `combine(bodies, operation="add", main=None)` | Native Boolean add, intersect or subtract |
| `mirror(features, plane, merge=True, geometry=False, *, knit=False)` | Feature mirror (`geometry=True`: faces only); bodies mirror as bodies (`merge` joins a copy touching the plane, `knit` joins mirrored sheets). A mirror with nothing to attach to raises with SOLIDWORKS' reason |
| `linear_pattern(features, direction, count, spacing, reverse=False, geometry=False, *, direction2=None, count2=1, spacing2=0, reverse2=False, seed_only2=False, skip=None)` | One/two-direction feature pattern |
| `circular_pattern(features, axis, count, angle=None, reverse=False, geometry=False, *, equal_spacing=True, count2=None, angle2=None, equal_spacing2=True, symmetric=False, skip=None)` | Circular pattern by total span or increment; second direction or symmetric mirror |
| `curve_pattern(features, curve, count, spacing=None, *, reverse=False, geometry=False, alignment="tangent", method="transform")` | Pattern along a curve; equal spacing with `spacing=None` |
| `fill_pattern(features, boundary, direction, spacing, *, margin=0., loop_spacing=None, geometry=False, layout="square", sides=6, stagger=None, count=None, seed_cut=None, seed_rotation=0.)` | Fill of existing features (or of a seed cut) on a planar face, oriented by a straight edge. `layout` (`build.FILL_LAYOUTS`): `"square"` rows, `"circular"` rings round the seed `loop_spacing` apart with copies about `spacing` apart, `"polygon"` regular `sides`-gon rings, `"perforated"` staggered rows (neighbours in the next row `spacing` away at +-`stagger` rad, default 60 deg). All lengths in metres; count determined by SOLIDWORKS unless `count` (instances per loop; not perforated). `seed_cut` (`build.FILL_SEED_CUTS`) with `features=None`: `("circle", diameter)`, `("square", side)`, `("diamond", diagonal)` or `("polygon", corner radius)` with `sides` sides, cut at the face centre and turned by `seed_rotation` rad. Count and seed size are applied through ModifyDefinition because SOLIDWORKS's own calls drop them |
| `replace_face(faces, surface)` | Replace faces with a sheet body (or a surface feature's body); the neighbouring faces extend or trim to it. The sheet stays in the part |
| `freeform(face, height=None, *, points=None)` | Deform a four-sided planar face with its edges fixed. `height` (m): push (> 0) or pull its centre along the outward normal. `points`: (point on the face, height) pairs; the surface passes through each point + height x normal. Native Freeform interpolates, so the highest point need not be a requested one and several points can overshoot between them; add height-0 points to hold areas down. A surface that misses a point by more than 10 um is removed and raises FeatureError |
| `parting_line(edges, pull, *, flip=False)`, `shut_off_surface(edges)`, `parting_surface(distance, *, mode="perpendicular", angle=0.0, reverse=False, knit=True, smooth=None)`, `tooling_split(sketch, cavity_depth, core_depth, *, interlock=None)`, `mold_surface_bodies()` | Mold tools, see [swpy.mold](#swpymold) |
| `sketch_pattern(features, sketch, *, centroid=True, geometry=False)` | Pattern to a sketch's points |
| `table_pattern(features, points, coordinate_system, *, centroid=True, geometry=False)` | Pattern to a table of points in a coordinate system |
| `fillet(edges, radius, *, propagate=True, distance2=None, distance2_face=None, conic_rho=None, conic_radius=None, curvature_continuous=False)` | Uniform radius or one constant radius per edge; asymmetric, conic or curvature-continuous profile |
| `face_fillet(first, second, radius=None, *, center=None, propagate=True)` | Face fillet or full round with center face set |
| `chamfer(edges, distance, angle=None, *, distance2=None, distance3=None, distance_face=None, propagate=True)` | Distance-angle (45° default, other leg distance·tan(angle)) or two distances; `distance_face` takes `distance` (default: the edge's second adjacent face). Vertices: three distances along `vertex.GetEdges()`. An oversized chamfer is a plane cut, not an error |
| `shell(faces, thickness, outward=False)` | Hollow the part, removing the given faces |
| `thin_extrude(sketch, depth=None, thickness=None, *, cut=False, reverse=False, merge=True, wall="center", thickness2=None, both, depth2, draft, draft2, until, offset, translate, end, until2, direction, start, start_offset, bodies, cap_ends=None, corner_radius=None, end2, offset2, translate2)` | Thin-wall boss/cut with extrude's end conditions; end caps for closed profiles, rounded corners for open ones |
| `base_flange(sketch, thickness, bend_radius, *, k_factor=0.5, symmetric=False, reverse=False, depth=None, bend_allowance=None, bend_deduction=None, reverse_thickness=False)` | Sheet metal base. Closed profile: `reverse` flips the thickness side. Open profile (needs `depth`): `reverse` flips the extension, `reverse_thickness` the material side |

`edges` and `faces` can be a single entity, a list or a [query](04-model-api.md#faces-and-edges)
(`model.edges.parallel(Z)`). Each method returns the new feature.

For both extrusion and cut, draft angles are signed radians: zero disables draft, positive
narrows the extruded (or removed) profile away from the sketch, and negative widens it.
`reverse` changes direction 1 independently of draft. With `both=True`, finite depth is
the total depth, split equally; omit `draft2` to use the same angle on both sides, or set it
explicitly (including zero) for the opposite side. `draft2` requires `both=True`.
If `depth2` is supplied with `both=True`, depth and depth2 instead specify
independent depths for directions 1 and 2. `direction` accepts a linear reference.
`start=face_or_plane` or `start_offset` (signed metres) sets the starting plane.
`bodies` selects the explicit feature scope (None retains automatic scope).

For surface termination, pass `until=face_or_plane` instead of a finite depth or `both=True`.
An offset of zero ends at the surface; a positive offset stops short and a negative offset
extends past it (a cut cannot remove material outside its body). `translate=True` translates
the end surface rather than making a normal offset. `cut(flip=True)` removes the outside of
the profile, independently of `reverse`.
`end="vertex"` with `until=point_or_vertex` terminates at the point. `end="body"` with
`until=body` ends at a body (extrude and cut). Extrude also accepts `end="next"`, which ends at
the next face the whole profile meets, and `end="through_all"`, which goes through all geometry
(both ways with `both=True`). Neither takes `until` or depth. Up to next and up to body need the
whole profile to end on the target: a profile partly over a hole in the target fails. With
`both=True`, `until2=face_or_plane` ends the second direction at a surface; the first direction
then takes `depth` (its full length) or `until`. The second direction takes `offset2` and
`translate2` like `offset` / `translate`, `end2="vertex"` (`until2` a vertex), `end2="body"`
(`until2` a body) or `end2="next"` (no `until2`). A cut's second direction ends only with
`end2="vertex"` (`until2` a vertex) or `end2="through_next"`, after a blind first direction:
SOLIDWORKS refuses every surface end there ("The end face cannot terminate the extrusion"). For
cuts, `"through_next"` is also SOLIDWORKS' "up to next" (the same result). A negative `start_offset` starts behind the
sketch plane. Some extrusions report the type name `"ICE"` rather than `"Extrusion"` or `"Cut"`
(seen with sketches away from the part and with start offsets). Offset and
translate are for surface termination only. Merge is a boss-only setting;
passing merge=False to a cut-style sweep/loft/revolve/thin_extrude is an error.

For revolve, `both=True` with no `angle2` uses a symmetric total angle; with `angle2` the
two angles are independent. Angles are in radians. Pattern counts include the seed.
Instead of an angle, `until=face_or_plane` ends a revolve at a surface (each radius stops where it
meets it; `offset` in metres, positive stops short, negative goes past), and `until=vertex,
end="vertex"` at a model vertex (sketch points are refused by SOLIDWORKS). With `both=True`,
`until` alone ends both directions there and `until2` ends the second direction (`offset2` as
`offset`, `end2="vertex"` at a model vertex). `bodies` limits a revolve to those bodies (feature
scope). Revolve has no up to body: SOLIDWORKS accepts it and revolves the blind angle, so swpy refuses it. Thin revolve walls:
`"center"`, `"one_side"`/`"opposite"` (the whole wall on one side of the profile), `"two_side"`
(`thickness` and `thickness2`).

`thin_extrude` takes the same end conditions as `extrude` (depth, `both`/`depth2`, `until` with
`end`, `offset` and `translate`, `"next"`, `"through_all"`, `until2` with `end2` / `offset2`,
`start_offset`, `direction`, `bodies`); a sketch with several contours walls each of them.
A draft tapers the whole thin outline, wall thickness included. `cap_ends=t` closes both ends
of a closed profile with that thickness (inside the depth); `corner_radius=r` rounds an open
profile's corners with r on the sketch line. Like cut, a thin cut goes against the sketch normal
by default: from a plane under the part, pass `reverse=True`.
Cut additionally accepts `end="through_next"` without depth or until. Thin-wall revolve and sweep use thickness in metres; wall="two_side" accepts thickness2. Normal-to-profile loft ends use start_normal/end_normal, and optional positive native tangent weights for boss lofts (at either end alone). A loft from a model face can leave it tangent (`start_tangency="faces"`) or curvature continuous (`"curvature"`); `guide_influence="next_sharp"` keeps a guide's pull local. Pattern `skip` takes `(i, j)` pairs (i along direction 1, j along direction 2, `(0, 0)` the seed)
or native indices `i * count2 + j`; the seed, out-of-range indices and, for circular patterns,
second-direction instances are refused (SOLIDWORKS drops them silently). Every pattern count
includes the seed, also an incremental circular second direction (natively it does not).
`circular_pattern(symmetric=True)` mirrors the first direction. Linear "up to reference" spacing is
not exposed: setting it through the feature data is stored but the instances keep count and spacing.

Driven patterns place copies by a curve, a sketch's points or a table:

```python
hole = plate.cut(s)                                   # a 6 mm hole near one corner
plate.curve_pattern(hole, bottom_edge, 4, 20*mm)      # 4 holes 20 mm apart along the edge
plate.curve_pattern(hole, circle_sketch, 6)           # 6 equally round a circle
plate.sketch_pattern(hole, points_sketch)             # one copy on each sketch point
cs = plate.coordinate_system((10*mm, 5*mm, 0))
plate.table_pattern(hole, [(0, 0, 0), (20*mm, 10*mm, 0)], cs)
```

With `spacing=None` a curve pattern spreads its copies from the seed to the curve's end, not over the
whole curve. SOLIDWORKS keeps a curve or table pattern whose copies fall off the body or past the
curve's end with some or none of them; swpy removes it and raises `FeatureError` ("made about 1 of 3
copies"). For fill patterns, select an existing seed feature, a planar face and a straight
direction edge, e.g. `plate.fill_pattern(hole, top_face, bottom_edge, 20*mm, margin=4*mm)`;
`layout="circular"` / `"polygon"` (with `sides`) put rings round the seed, `"perforated"`
staggers the rows. The number of copies is determined by the native fill calculation unless
`count` asks for that many instances per loop. `seed_cut=("circle", 6*mm)` (with `features=None`)
cuts a new seed at the face centre instead of copying a feature. SOLIDWORKS's own fill calls drop
the count and every seed size, and its spacing-type flag is the inverse of the documented enum, so
swpy makes the pattern first and sets them through ModifyDefinition. Non-face boundaries have not
been validated.

For subtraction, pass the tool bodies as `bodies` and the retained target as `main`.

### Spatial sketches and direct geometry

Use `with model.sketch3d() as path:` for model-space triples in metres.
Spatial sketches provide line, centerline, polyline, point and spline; planar-only
methods are not available. Sweep paths and guide curves can be spatial sketches.

```python
with model.sketch(model.planes.front) as profile:
    profile.circle((0, 0), 3 * mm)
with model.sketch3d() as path:
    path.line((0, 0, 0), (0, 0, 30 * mm))
model.sweep(profile, path)
```

For algorithmic geometry, `model.polyhedron(faces)` accepts a closed shell of ordered
outward-facing planar polygons. It creates an exact native B-Rep feature rather than
a mesh or a sketch-based feature tree. The lower-level `swpy.geometry.planar_body(model, faces)`
returns a temporary solid; `swpy.geometry.insert_body(model, body)` inserts it into the document.

### Temporary geometry and sheets

`swpy.geometry.boolean(target, tool, operation="subtract")` returns a list of temporary
bodies (add/intersect/subtract), without modifying the inputs or the feature tree.
`translated(body, sw, vector)`, `rotated(body, sw, axis, angle, origin=(0,0,0))`
and `transformed(body, native_transform)` also return temporary copies.
Insert only the final results with `insert_body`.

Geometry queries: `curve_point(curve,t)`, `curve_tangent(curve,t)`, `edge_length(edge)`,
`closest_point(entity,point)`, `surface_point(surface,u,v)`, and
`surface_intersections(first,second)`. Parameters use native curve/UV units, not a
normalized 0..1 domain. Surface intersections concern underlying surfaces, not trimmed faces;
each branch is its own curve (two crossing cylinders give two loops) and `bounds` is the flat
native list `[start, end, ...]`, one pair per curve. `closest_point` on a face stays within the
face's trimmed boundary, on a surface it does not; non-finite or 2D points raise ValueError.

| Method | Creates |
|---|---|
| `surface_extrude(sketch, depth=None, *, reverse=False, both=False, depth2=None, direction=None, start=None, start_offset=0, draft=0, draft2=None, until=None, offset=0, translate=False, end="surface", until2=None, cap_ends=False, delete_face=False, knit=None)` | Sheet from open or closed curves or a face's outline, with extrude's end conditions |
| `surface_revolve(sketch, angle=None, *, reverse=False, both=False, angle2=None, axis=None)` | Revolved sheet |
| `surface_sweep(profile, path, *, guides=None, twist=0, keep_normal=False, orientation="path", direction=None)` | Swept sheet; orientation as for `sweep` |
| `surface_loft(profiles, *, guides=None, closed=False, start_normal=False, end_normal=False)` | Lofted sheet |
| `boundary_surface(direction1, direction2=None, *, trim=False)` | Boundary surface through curves in one or two directions. A curve is a whole sketch, a model edge, or a list of sketch segments; only one curve may be given as segments, because SOLIDWORKS crashes on a second segment group (R5b, a re-entrant selection-owner lookup); give further chains as linked sketches made by `curve_sketch(segments)`, which adds a 3D sketch feature per curve but follows edits to the source. `trim` cuts direction-1 curves that run past the direction-2 curves. SOLIDWORKS ignores tangency and closed settings given through the API, so neither is offered: the tangency values reach the native command, but only the UI builds the face contact references they need, and the direction setter stores the direction index in place of the closed flag |
| `planar_surface(boundaries)` | Planar sheet |
| `fill_surface(boundaries, *, resolution=2, continuity=None, faces=None, constraints=None, optimize=False, merge=False, solid=False)` | Filled sheet; explicit options use boundary edges: `continuity` "contact"/"tangent" (one or per edge), constraint sketches, `merge` / `solid` |
| `surface_offset(surfaces, distance, *, reverse=False)` | Normal-offset sheet |
| `surface_extend(edges, distance=None, *, linear=False, until=None)` | Extend sheet edges by distance or to point |
| `surface_cut(surface, *, reverse=False, keep_piece=-1, bodies=None)` | Cut solids using a sheet or plane (every piece on the kept side stays) |
| `surface_trim(tool, keep_points, *, mutual=False, sew=False, view="*Isometric", remove=False)` | Parametric trim; model-space interior points (m) identify the regions to retain (`remove=True`: to remove), also behind other sheets; the view must not see the sheet edge-on, `view=None` uses the current view |
| `surface_untrim(entities, *, face_edges="internal", edge_mode="extend", distance=0, merge=True, trim_opposite=False)` | Restore surface boundaries or fill holes |
| `ruled_surface(edges, length, *, mode="normal", direction=None, reverse=False, alternate_face=False, sew=False, reference=None, angle=None)` | Tangent, normal, tapered / perpendicular to a reference, or vector-swept ruled sheet |
| `knit(surfaces, *, solid=False, merge=True, tolerance=1e-5)` | Knit sheets; `solid=True` makes a closed result a solid (raises when it does not close), `tolerance` (m) is the widest gap closed, `merge` joins coplanar faces |
| `thicken(surfaces, thickness, *, direction=0, merge=True, cut=False, bodies=None, fill_volume=False)` | Solid or cut thickening of sheets; `fill_volume` fills a closed sheet |

Thicken direction uses the native 0/1/2 side setting. Which side 0 and 1 take follows the sheet's
face normals (on a knitted closed sheet it can be inside); the two-sided mode (2) uses the supplied
thickness on each side. `fill_volume=True` turns a closed (knitted) sheet into the solid it
encloses, ignoring the thickness; with `cut=True` it removes that volume. `surfaces` is one
sheet (a body, its feature or faces of one sheet): given several sheets SOLIDWORKS thickens one
(its FaceIndex picks which) and removes the others, so swpy refuses them; thicken each separately.

`surface_extrude` takes extrude's end conditions (`until` with `end="surface"`/`"vertex"` and
`offset`, `"next"`, `"through_all"`, `until2`, draft, `direction`, `start`; `start_offset` may be
negative). It has no up to body: SOLIDWORKS creates no feature, so swpy refuses it. `cap_ends=True`
closes the far end of a closed profile; extruding both ways with `depth2` or `until2` caps both ends,
and the closed result is a solid body, not a sheet. Given a model face, it extrudes the face's
outline (side walls, no cap). `delete_face=True` removes the face from its body, so a solid becomes
an open sheet, and `knit` (default: `delete_face`) joins the walls to it. Knitting while keeping
the face is refused: SOLIDWORKS then deletes the whole solid.

`surface_cut` keeps every piece on the retained side (`reverse` picks the side). SOLIDWORKS ignores
the native piece index, so `keep_piece` accepts only -1; remove unwanted pieces with
`delete_bodies`. Explicit fill
continuity accepts "contact", "tangent", or "curvature", either globally or
per edge. See the completeness audit for validated cases and remaining modes.

Differential queries: `curve_derivatives(curve,t,order=2)` returns the point and
parameter derivatives; `curve_curvature(curve,t)` returns unsigned curvature (1/m).
`surface_normal(surface,u,v)` returns the underlying surface normal, which can differ
in orientation from the topological face normal.

### Reference lifetime and topology tracking

Choose the mechanism that matches the intended semantics. A raw edge/face/curve
can become invalid when the model changes.

* `swpy.compat.safe_entity(edge)` retains a surviving current topological entity across rebuilds.
* `PersistentReference(doc, edge)` resolves the current entity explicitly.
  Store `ref.bytes` and use `PersistentReference.from_bytes(reopened_doc, data)` to rebind
  to the same saved document. Use `ref.same_as(other)` for native ID comparison in one document.
* `edge.GetCurve().Copy()`, `face.GetSurface().Copy()` and `body.Copy()` capture independent
  geometry; they do not follow later changes to the source geometry.
* `swpy.geometry.Tracker(sw, name)` marks selected topology explicitly. The kernel propagates
  labels through copy and Boolean operations; ordinary modeling does not tag anything automatically.

```python
from swpy import geometry as geo
tracker = geo.Tracker(sw, "my-operation")
tracker.set(face, 201)
results = geo.boolean(body, tool, "subtract")
successors = tracker.find(results, 201, kind="face")
```

Tracking definitions with the same name share a cookie within a SOLIDWORKS process.
`set(entity,id)` replaces the label for that definition; `ids(entity)` returns all
inherited labels, `find(bodies,id,kind)` finds every successor (body/face/edge/vertex),
and `remove(entity)` removes the labels for this definition. Split results can share
an ID and merged results can inherit several IDs. Tracking IDs are not persistent
document identities and can disappear during rebuild.

`geo.curve_surface_intersections(surface, curve, bounds=None)` returns a list of
`(point_xyz, curve_parameter, surface_uv)` tuples. Use a live, already trimmed curve,
or provide two distinct model-space endpoints as `bounds=((x1,y1,z1),(x2,y2,z2))`
to trim it first. The parameters refer to the intersected curve. Empty results mean
successful evaluation without intersections; native failure raises `FeatureError`, and so
does a curve lying on the surface (natively reported as its two end points with UV (-1, -1)).
This intersects the underlying surface, not the trimmed topological face.

For finite topology, use `geo.contains_point(face, point, tolerance=1e-8)`,
`geo.edge_face_intersections(edge, face)`, and `geo.face_face_intersections(first, second)`.
The last returns independent copied curves from temporary sheet intersections; coincident
areas and isolated point contacts are not represented. All tolerances are in metres.

```python live
tpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplatePart)
pin = Model(sw.NewDocument(tpl, 0, 0, 0))
with pin.sketch(pin.planes.front) as s:
    s.centerline((0, -50 * mm), (0, 50 * mm))
    s.polyline([(0, -40 * mm), (10 * mm, -40 * mm), (10 * mm, 40 * mm), (0, 40 * mm)])
pin.revolve(s)                                         # a 20 x 80 mm pin
print(round(to(pin.mass["volume"], mm**3)), "mm^3")
```

When SOLIDWORKS refuses a feature, you get an exception that says so:

```python live
try:
    plate.fillet(plate.edges.parallel(Z), 500 * mm)
except FeatureError as e:
    print(e)                                           # fillet failed: Cannot fillet a tangent edge.
```

The message carries SOLIDWORKS' own reasons when it gave any, e.g. `extrude failed: The sketch contains
an open contour.` The error also has `e.what` (the operation, e.g. `"extrude"`) and `e.native` (the
native messages, a list of strings).

A merging boss, revolve, sweep, loft or thin extrude that only *touches* the part (along an edge, a
tangent line or at a point) has zero-thickness contact. SOLIDWORKS then keeps it as a separate body
without any message. SwPy deletes that feature (its sketch stays) and raises `FeatureError`, naming
the body it touched and where. A new body clear of the part is fine: that is a multibody part. Use
`merge=False` when you want a separate touching body.

To check a whole model, for example after changing dimensions, use `model.problems()`. It rebuilds
the model and returns the What's Wrong list, one dict per feature with an error or warning:
`feature`, `type`, `code`, `error` (the `swFeatureError_e` name without its prefix), `warning`
(True for a warning) and `messages` (SOLIDWORKS' text). A clean model gives `[]`:

```python live
print(plate.problems())                                # []
```

### Sheet metal

After `base_flange`, the sheet-metal features work on the part's edges and faces (lengths in m,
angles in rad; each returns its feature):

```python
part.base_flange(sketch, 2*mm, 1*mm)                    # 60 x 40 plate, t 2, R1
part.edge_flange(top_edge, 15*mm)                       # 90 deg up; 15 from the outer virtual sharp
part.edge_flange([e1, e2], 15*mm, length_from="inner", position="outside")
part.hem(edge, "open", length=6*mm, gap=1*mm)           # or "closed", "tear_drop", "rolled"
part.sketched_bend(line_sketch, fixed=(50*mm, 20*mm, 0))   # the side holding the point stays
part.break_corner(corner_edges, 5*mm, "chamfer")
part.jog(line_sketch, (30*mm, 10*mm, 0), 5*mm)            # far side 5 mm down, two 90 deg bends
part.closed_corner(top_flange_end, right_flange_end, "underlap", 0.5*mm)
part.sheet_metal_gusset(base_face, flange_inner_face, 5*mm, 10*mm, 2*mm, offset=30*mm)
part.flatten(); print(part.flattened); part.flatten(False)
part.save(path); part.export_flat_pattern(path_dxf)     # outline + bend lines
```

- **Jog, closed corner, gusset.** A jog keeps the material (same volume, the same flat pattern);
  `dimension="inside"` shifts the moved part's faces by `offset`, `"outside"` leaves `offset` clear
  between the parts (a shift of offset + t). A closed corner takes the end faces of the two flanges
  across the corner gap (with a flange's side face nothing is made); an overlap whose gap is too small
  to fold is refused by SOLIDWORKS and nothing is left. A gusset's `offset` runs from one end of the
  bend (in the tests the end at the larger x), its depth from the bend's inner arc to the gusset's back.
- **Length and position.** `length_from="outer"` measures to the outer virtual sharp (a 90° flange
  on a t 2 plate ends `length - t` above the face), `"inner"` to the inner one, `"tangent"` to the
  bend tangent. `position="inside"` keeps the flange's outer face on the edge, `"outside"` moves it out
  by t, `"bend_outside"` by t + r. One feature on several edges measures from the inner sharp only
  (SOLIDWORKS sizes the edges after the first from their profiles): other references are refused.
- **Miter flange** takes an open profile drawn on a plane normal to the first edge at its end.
- **Sketched bend**: SOLIDWORKS takes the fixed side from where the face is picked, so `fixed` is a
  point on the face; a point off the faces is refused.
- **Convert** (`convert_to_sheet_metal(face, t, r, bend_edges=...)`) keeps the fixed face as the base and
  turns the faces at the bend edges into flanges, ripped where they meet.
- **Lofted bend** joins two open profiles on parallel planes, `formed=True` smooth or bent with
  `bends` bend lines.
- Not wrapped: the double hem (the native call fails), hem `reverse` (no effect), jogs, closed corners
  and gussets (use the raw API).

## Saving and exporting

```python live
plate.save(os.path.join(out, "plate.SLDPRT"))          # save as; then plate.save() saves in place
pin.save(os.path.join(out, "pin.SLDPRT"))
for ext in (".step", ".x_t", ".stl"):
    print(plate.export(os.path.join(out, "plate" + ext)))
```

`export` writes a copy in the format given by the extension (`.step`, `.x_t`, `.igs`, `.stl`, `.3mf`,
`.pdf`, `.dxf`, `.dwg`, `.png`, `.jpg` ...) and leaves the document as it is. Drawings export **all
sheets** to PDF (`all_sheets=False` for the active sheet only). Failures raise `FeatureError` with
SOLIDWORKS' reasons (`swFileSaveAsInvalidFileExtension`, `swFileLockError` ...).

## Assemblies

```python live
atpl = sw.GetUserPreferenceStringValue(swconst.swUserPreferenceStringValue_e.swDefaultTemplateAssembly)
asm = Model(sw.NewDocument(atpl, 0, 0, 0))
base = asm.add_component(plate.path)                       # the first component is fixed
pin1 = asm.add_component(pin.path, at=(0.2, 0, 0))

pin_face = [f for f in asm.faces.radius(10 * mm) if f.GetComponent() == pin1][0]
hole_face = [f for f in asm.faces.radius(10 * mm) if f.GetComponent() == base][0]
asm.mate(pin_face, hole_face, "concentric")                # pin into the hole

for row in asm.bom():
    print(row["quantity"], "x", row["name"], f"({row['config']})")
print([m.GetTypeName2() for m in asm.mates()])
```

| Method | Does |
|---|---|
| `add_component(path, at=(x, y, z), config="", *, anchor="center")` | Insert a part/assembly file (opened silently if needed); returns the component. SOLIDWORKS puts the centre of the bounding box at `at`; `anchor="origin"` puts the part origin there |
| `components(top_level=True)` / `component(name)` | Components (`IComponent2`) / one by name (`"pin-1"`) |
| `mate(a, b, kind="coincident", align="closest", flip=False, distance=0, angle=0, ratio=None, pitch=None, plane=None, position="center")` | Mate two entities; kinds: `coincident`, `concentric`, `parallel`, `perpendicular`, `tangent`, `distance`, `angle`, `gear` (`ratio=(teeth_a, teeth_b)`), `screw` and `rack_pinion` (`pitch=` travel per revolution), and the advanced `width`, `slot`, `symmetric`, `hinge`, `linear_coupler`, `universal_joint`, `profile_center`, `lock`, `cam`, see below. A mate SOLIDWORKS refuses is removed again |
| `component_linear_pattern(components, direction, count, spacing, *, reverse=False, direction2=None, count2=1, spacing2=0, reverse2=False)` | Copies of components along an edge or axis (counts include the seed), optionally in a second direction |
| `component_circular_pattern(components, axis, count, angle=None, *, equal_spacing=True, reverse=False)` | Copies about an axis, cylindrical face or circular edge: `count` equally over `angle` (default the full circle), or `angle` apart with `equal_spacing=False` |
| `component_feature_pattern(components, pattern)` | Pattern-driven: copies wherever a part's pattern feature repeats its seed (`pattern = component.FeatureByName("LPattern1")`) |
| `component_sketch_pattern(components, sketch, *, reference="center")` | A copy at every point of an assembly sketch (`"center"`: the bounding box centre, `"origin"`: the component origin goes onto the point) |
| `mirror_components(components, plane)` | Mirrored copies (same parts) about a plane |
| `mates()` | Mate features |
| `drive(driver, to=None, *, by=None, step=None, track=())` | Move the mechanism by stepping a distance or angle mate, see below |
| `motion_study(name=None, *, kind="basic")` | Motion study with motors, calculated over time, see below |
| `component_planes(component)` | The component's Front/Top/Right planes, for plane mates |
| `component_plane(component, name)`, `component_axis(component, name)`, `component_feature(component, name)` | A component's reference plane / axis in assembly space, or the feature's specific object read from the part side (see below) |
| `bom(top_level=True)` | `[{"path", "name", "config", "quantity"}]`, suppressed components excluded |
| `interference(coincident=False)` | Native interference detection over the assembly (hidden bodies ignored): `[{"components": (name, name), "volume": m3}]`, largest first, one row per interfering region. `coincident=True` also reports touching faces (volume 0); tangent contact such as meshing gear flanks can appear as volume 0 either way. A volume-0 row does not prove a clean fit: at an exactly symmetric pose a real overlap can read 0, so recheck at a slightly moved position |
| `neighbours(within=2e-3, *, contact=1e-6, patches=False, fit_depth=1e-3, facing=1e-3)` | Every pair of visible top-level components whose bodies come within `within` (m), from the native closest distance (`IModelDoc2.ClosestDistance`): `[{"components": (a, b), "kind": "overlap" \| "contact" \| "gap", "distance": m, "volume": m3, "points": (pa, pb), "faces": (fa, fb)}]`, nearest first. Overlaps take their volume from interference detection; "contact" is a distance up to `contact`. Each face is described at its closest point in assembly space: `{"type": "plane", "normal"}`, `{"type": "cylinder", "radius", "axis", "origin"}`, `{"type": "cone", "axis"}` or `{"type": "other"}`. `faces` describes one closest point per pair; `patches=True` adds the facts per face pair: `"patches"` (contact and overlap rows) `[{"faces", "point"}]`, faces lying on each other - within `contact`, opposite outward normals, a common interior point, and on curved faces normals still opposite 10 um away (faces meeting along an edge, flush faces and curved faces touching along a line are left out) - with `"outline"` points around the shared region for plane pairs; `"lines"` `[{"faces", "point"}]`, a curved face touching another along a line or at a point (meshing gear flanks, parallel pins; normals opposite within 10 degrees); `"fits"` (overlap rows) `[{"faces", "depth", "point"}]`, faces pushed into each other without cutting - a shaft cylinder in a smaller coaxial bore (press fit, or a thread modelled at nominal diameter) or two facing planes (a squeezed seal), up to `fit_depth`; and `"gaps"` (every row) `[{"faces", "distance", "point"}]`, planes facing each other on a common normal and coaxial shaft/bore clearances up to `facing`, also beside a contact (a circlip's play in its groove). A shaft in a bushing lists the bore and the flange face separately. About 0.5 s per pair. `swpy.analysis` builds design checks on it (below) |

Reading a component's reference geometry: `GetSpecificFeature2()` on a feature reached through the
component (`component.FirstFeature()`, `FeatureByName`) returns the part-space definition, not the
assembly one, and the same object for every instance of the part. After taking it from the assembly
side, closing the part after the assembly crashed SOLIDWORKS in 5 of 10 runs (taken from the part side:
0 of 5; R4; collecting garbage before closing does not help). `component_plane` / `component_axis` read the feature
from the part document and apply the instance's transform (`p R s + T`):

```python
fp = asm.component_plane(bolt, "Front Plane")   # {"origin": Vec, "normal": Vec}, assembly space
ax = asm.component_axis(bolt, "Axis1")          # {"origin": Vec, "direction": Vec}
```

**Gear mates.** `mate(face_a, face_b, "gear", ratio=(teeth_a, teeth_b))` takes cylindrical faces (or
circular edges) of two gears: b turns teeth_a/teeth_b times as far as a, in the opposite sense about the
selected axes; `flip=True` for the same sense. A component mounted the other way round has its axis
reversed, so an internal gear mounted face-down needs no flip. Rotations count relative to the line
joining the two axes, so planets carried round by a carrier mesh correctly: sun-planet and
planet-ring gear mates plus a free carrier give the planetary ratio (examples/gearbox/assembly.py,
11/3 measured). Mate the parts that carry the planet axes to the carrier, not to the housing, or the
gear chain locks.

**Screw and rack-and-pinion mates.** `mate(a, b, "screw", pitch=p)` takes two cylindrical faces (or
axes) and makes them concentric. One turn moves them `p` apart along the axis. `flip=True` reverses
the direction. `mate(rack_edge, pinion_face, "rack_pinion", pitch=p)` takes a linear edge of the rack
along its travel and the pinion's cylindrical face (or circular edge). The rack moves `p` per pinion
revolution; for a pinion of pitch diameter d, `p` is pi x d.

**Advanced mates.**

* `width`: `a` = the two tab faces of the moving part, `b` = the two width (groove) faces.
  `slot`: `a` = a face of the slot, `b` = the pin's cylindrical face or axis. For both,
  `position` is `"center"`, `"free"`, `("distance", m)` from one end (`flip=True`: the other end) or
  `("percent", fraction)` of the travel (width: from the -x end of the travel; slot: from the end
  `("distance", m)` measures from).
* `symmetric`: `a` and `b` mirror each other about `plane=`.
* `hinge`: `a = (cylinder, face)`, `b = (cylinder, face)` - concentric and coincident in one mate.
* `linear_coupler`: `a` and `b` linear edges (or axes); `b` moves `ratio=(a_travel, b_travel)` as
  far as `a`. No `flip`: the native Reverse is stored but changes nothing, so pick the other edge.
* `universal_joint`: the two shafts' cylindrical faces or axes.
* `profile_center`: planar faces (or profile edges) centred on each other, `distance` apart
  (`flip=True` overlaps instead; the native flag is the other way round), `lock_rotation`.
* `lock`: two components fixed to each other.
* `cam`: `a` is a face of a closed tangent cam contour, `b` a planar follower face or vertex;
  e.g. `assembly.mate(cam_face, follower_face, "cam")`. Uses native selection marks 1/8.
  A full 360-degree cylindrical cam face is refused because it crashes SOLIDWORKS 2026 SP4.1;
  use Split Line to partition it without changing physical geometry before mating.
  Split eccentric cylinders and stadium cams with planar followers, and a vertex follower in
  the installed tutorial, were verified. Roller followers and other profiles remain unverified;
  this is not a general geometric validity check. Path mate data remains unavailable.

**Component patterns** take their references from the selection, as in the API help examples
(seed components mark 1, direction or axis 2, second direction 4, sketch 16): setting them on the
feature data is ignored. A circular pattern's native "equal spacing" always spreads over the full
circle, so a partial total angle is passed as its step.

**Moving a mechanism.** `drive(driver, to=None, *, by=None, step=None, track=())` moves a mechanism
by stepping a mate. A position set with `transform_component` is not passed on through gear, screw or
rack-and-pinion mates, and limits and locked rotations don't stop it; a driving mate goes through the
mate solver. One large step can leave the solve unconverged, so the mate is stepped and rebuilt each
step (default steps: 5 degrees or 1 mm).

* `driver` is a distance or angle mate of the assembly, or a pair of planes or planar faces. For a
  pair, a temporary mate is added at their measured distance (parallel) or angle and deleted
  afterwards.
* Give the target value of the mate with `to`, or the change with `by`.
* Driving stops at the first step the solver cannot meet: a limit mate's bound, a rotation locked
  with `lock_rotation=True`, or a jammed chain. The mate goes back to the last good value, and the
  mechanism stays where it got to. A pair whose temporary mate over-defines the assembly (turning
  about a locked axis) raises `FeatureError`.

It returns `{"kind", "start", "value", "target", "complete", "stopped", "path"}`:

* `value` is the value reached.
* `stopped` is None, or `{"at", "errors": [{"mate", "error", "warning"}], "recovered"}`.
* `path` has the start and every good step, with the `Transform2.ArrayData` of each tracked
  component (names or components).

```python
nut_mate = asm.mate(nut_bore, shaft, "screw", pitch=4 * mm)
res = asm.drive((asm.component_planes(nut).right, asm.component_planes(shaft).front),
                by=-math.radians(60), track=[nut])
res["complete"], res["path"][-1]["transforms"][nut.Name2][10]  # the nut moved 4/6 mm along y
```

A limit mate holds the same way: `drive` on a pair past `limits=(lo, hi)` stops at the bound with
the driving mate in error (`MateIlldefined`).

**Motion studies.** `drive` poses a mechanism through its mates; a motion study runs it in time.
`asm.motion_study(name)` returns a new study (or the existing one of that name) of kind `"basic"`
(Basic Motion), `"animation"` or `"analysis"` (Motion Analysis, with the SOLIDWORKS Motion add-in
loaded under Tools > Add-Ins):

```python
study = asm.motion_study("Spin")
study.motor(rotor_bore, 10.0)                    # rad/s about the face's axis; reverse=True turns back
study.motor(slider_face, 0.01, linear=True)      # m/s along the face normal
study.duration = 2.0
study.calculate()
poses = study.poses([0, 0.5, 1.0, 2.0], [rotor])
turn = motion.rotation_about(poses[0]["transforms"]["rotor-1"], poses[-1]["transforms"]["rotor-1"], (0, 0, 1))
study.close()                                    # Model tab: components back where they were
```

Motors also take `distance=` with `duration=` (and `start=`), or `amplitude=` with `frequency=`.
Basic Motion integrates the motion at 16 frames per second: constant speeds are followed to about
1e-5, a distance motor's end point too, but intermediate positions of distance and oscillating
motors follow its own profile and vary between calculations. Positions come from the component
transforms at each time: the native results object (`IMotionStudyResults`) gives zeros in Basic
Motion.

Motion Analysis adds physics and results:

```python
study = asm.motion_study(kind="analysis")
study.gravity("-z")                              # 9.80665 m/s2 along -Z
study.force(top_face, 0.1)                       # N along the face normal; torque=True for N m
study.spring(base_top, slider_bottom, 0.1, 0.03) # 0.1 N/m, free length 30 mm
study.duration = 0.4
study.calculate()
study.poses([0.3])[0]["time"]                    # 0.28: the 25 frames/s output frame at or before 0.3
study.end_state(slider)["velocity"]              # m/s at the end of the study
study.mate_load(asm.mates()[0])                  # {"force": N, "torque": N m about the origin}
steps = study.history([slider], [asm.mates()[0]])  # recalculates, every solver step
steps[10]["components"][slider.Name2]["velocity"]
```

The native results ignore the time they are given: after a calculation they hold the end of the
study (`end_state`, `mate_load`), during it the current solver step. `history` reads them from the
step event the calculation fires, about 600 times a second. Angular results come in degrees natively
and are converted to radians. A spring pushes or pulls by stiffness times the difference between the
distance of its ends and its free length (no force when the two are equal); Motion Analysis follows
it exactly, Basic Motion uses a plain spring type and is about 10-35 % off and varies between runs.

### Checking a design reading

`swpy.analysis` tests an assumed design intent by what touches what. The motion groups (the rigid
bodies of the design) and the rules are declared - by reading the drawings, not guessed from the model;
the geometry only says whether the assembly agrees:

```python
from swpy import analysis
AXIS = ((0, 0, 0), (0, 1, 0))
groups = {
    "frame": {"parts": ["housing-*", "cover-*", "bushing-*"], "fixed": True, "axis": AXIS, "anchor": ["housing-*"]},
    "input": {"parts": ["shaft-*", "sun-*", "circlip-*"], "axis": AXIS, "anchor": ["shaft-*"]},
    "planet 1": {"parts": ["planet-1"], "axis": ((0.022, 0, 0), (0, 1, 0)), "on": "carrier"},
    # ...
}
report = analysis.check(asm.neighbours(2 * mm, patches=True), groups,
                        interfaces=[("bushing-*", "*", {"journal", "thrust"}), ("@frame", "*", set())],
                        press=[("bushing-*", "housing-*")], joined=[("carrier-*", "support-*", "riveted")],
                        turn_lock=["sun-*"], accept=[("sun-*", "planet-*", "spur teeth: no axial load")],
                        float_=0.5 * mm)
print(report["findings"]); print(analysis.markdown(report))
motion = analysis.motion_check(asm, groups, driver="carrier", spin=["circlip-*", "bushing-*"])
print(motion["groups"]["input"]["ratio"], motion["findings"])
```

* **Interfaces.** A contact between two groups (parts moving against each other) must be a running
  interface. Contact kinds are named about the axis of the relative turning: `journal` (cylinders on
  it), `thrust` (planes square to it), `flat` (planes along it: keys, flats, squares), `pin` (cylinders
  parallel to it, off it), `line` (gear mesh), `fit`, `overlap` (no fit), `edge` (edges only). The
  `interfaces` rules are tried in order, `"@group"` matches a group's parts; unmatched pairs may run on
  journals, thrust faces and lines. A fit or overlap between groups is always a finding.
* **Closure.** Each moving group must be stopped both ways along its axis and radially by the others; a
  facing gap up to `float_` counts as end play. Each part must be held the same way by its own group:
  plane contacts stop motion along their outward normal, cylinders along their axis hold radially,
  fits hold everything, a part with contacts on both axial sides is clamped (held radially by friction).
  `turn_lock` parts (torque carriers) need a positive lock both ways - flats reaching both sides of the
  axis, pins, a fit or a mesh. `press` declares line-to-line cylinder contacts that are press fits,
  `joined` joints the model does not show (`("carrier-*", "support-*", "riveted")`): the pair holds
  each other every way, and a rule naming no touching pair is itself a finding.
* **Held, captured or free.** A part its own group does not hold along the axis is reported with what
  stops it in other groups: `captured by planet-2, gap 0.90 mm` (it cannot leave, but would run
  against that part under an axial load - fine for spur gears, not for helical ones) or nothing at all.
  Whether that is the design is the reader's call: `accept` takes it with a reason, per direction by
  the capturing part (`("sun-*", "planet-*", "spur teeth: no axial load")`; `"*"` also matches a
  direction nothing stops, e.g. a seal pressed by a mounting outside the assembly). `accept` also lists
  known modelling simplifications (overlaps, edge contacts). Accepted items are reported apart from the
  findings, with their reasons.
* **Motion.** `motion_check` drives the driver group through a temporary angle mate and turns it back:
  frame parts must not move, every group must move as one body (measured against its fixed, anchor or
  fully constrained part) about its axis, relative to the group it rides on. `spin` exempts turned parts
  mated only on their axis (circlips, pins, screws, seals) from turning about their own axis.
* What it does not check: strength, tolerance stacks beyond the nominal model, tilt about axes square
  to the group axis, and whether the declaration itself is right. No findings means the model agrees
  with the declared reading, not that the design is correct. examples/gearbox/neighbours.py is the
  full check of a planetary gearbox.

In assemblies, `model.faces` / `model.edges` cover **all components**, in assembly context: filter them
with the usual queries and `face.GetComponent()`, then mate or select them. Their geometry (normals,
boxes, radii, surface parameters) is in **each part's own coordinates**, not the assembly's: select a
component's faces by the dimensions of its part drawing, which stay valid however the component is placed. A mate SOLIDWORKS rejects
raises `FeatureError` with its reason, e.g. `concentric mate failed: OverDefinedAssembly`.

## Drawings

```python live
drawing = plate.create_drawing()                           # front/top/right + isometric, third angle
print(drawing.sheets(), [v.Name for v in drawing.views()])
print(drawing.export(os.path.join(out, "plate.pdf")))
```

| Method | Does |
|---|---|
| `create_drawing(template=None, views="standard", *, units=None)` | New drawing of a **saved** part/assembly. `template`: a path or a name from `drawing.drawing_templates()` (`"gb"`, `"iso"` ...); `units`: `"mm"`, `"inch"` ... (the installed standard templates use inches). `views`: `"standard"`, `"first_angle"`, a list like `["*Front", "*Isometric"]`, or `None`. Returns a `Model` |
| `add_view(model_path, view="*Front", at=(x, y), *, scale=None)` | Add a named view at a sheet position (m); `scale` 2/3 or (1, 1.5) is labelled as that ratio |
| `add_sheet(name, size, template=...)` | New sheet; `template` a `.slddrt` path or a name from `drawing.sheet_formats()` such as `"a3 - gb"` |
| `sheets()` / `views()` | Sheet names / views of the active sheet (`IView`) |

### Annotating a drawing

Geometry is given in model terms: a point `(x, y, z)` in the coordinates of the view's model (a
2-tuple is a sheet position), lengths in m at model size. Text positions `at` are sheet positions (m).

```python
from swpy import drawing as D
d = part.create_drawing("gb", units="mm")
front = d.views()[0]
a = d.section_view(front, ((0, 0, 0), (1, 0, 0)), at=(.06, .03))       # cut along y = 0, label A-A
b = d.detail_view(front, (5*mm, 0, 0), 6*mm, at=(.22, .17))              # circle r6 around the point, 2x
e = D.view_edges(front)                                                  # an Edges query of what the view shows
d.dimension(front, e.circular()[0], kind="diameter")                     # 45 deg leader outside the circle
d.dimension(front, *e.parallel(Y), kind="horizontal")                    # stacked outside the view
d.dimension(front, part.edges.radius(5*mm)[0])                           # edges of the part work too
d.model_items()                                                          # feature dimensions, each once
d.center_marks(front)
d.requirements(["未注倒角 C0.5", "去毛刺"], at=(.2, .06))                   # 技术要求 + numbered lines
d.add_sheet("A3", (.42, .297), template="a3 - gb")
d.title_block(DrawnBy="Li", Material="ABS")                              # {property: text shown}
```

| Method | Does |
|---|---|
| `section_view(view, line, at, label="A", *, flip=False, exclude=None, auto_hatch=True)` | Full section along the line through two points, extended across the view; auto hatching gives adjacent components different hatch directions. Raises `FeatureError` (and leaves no view) if nothing is cut |
| `detail_view(view, center, radius, at, label="B", *, scale=None)` | Detail circle; `scale` absolute, default twice the parent's |
| `dimension(view, *entities, at=None, kind="smart")` | One or two edges/faces/vertices; `kind` `smart`, `horizontal`, `vertical`, `diameter`, `radius`. Returns the `IDisplayDimension`; `drawing.dimension_value(dd)` is its SI value |
| `model_items(view=None, kinds=("dimensions",))` | Insert model dimensions (`all_dimensions`, `notes`, `cosmetic_threads`, `hole_callouts`); duplicates across views removed |
| `note(text, at, *, view=None, font=None)` / `requirements(items, at, title="技术要求")` | Notes on the sheet (or in `view`). Text with Chinese characters gets FangSong: the default Century Gothic draws no line that starts with one |
| `center_marks(view, *, holes=True, fillets=False, slots=False)` / `center_line(view, a, b=None)` | Centre marks (each once) / a centre line of a cylindrical face or between two edges |
| `bom_table(view, at, *, kind="top", template=None, config=None)` | BOM of the assembly in the view (`top`, `parts`, `indented`); `drawing.table_text(table)` reads its rows |
| `balloons(view, *, layout="square")` | One balloon per component, numbered from the BOM: `[(number, component), ...]` |
| `title_block(**fields)` | Set the drawing's custom properties; returns what the sheet format's linked notes show |
| `dimension(view, a, b, kind="angular")` / `kind="chamfer"` | The angle two straight edges form (text towards `at`, default between the segments) / chamfer "4 X 45°" (chamfer edge first) |
| `tolerance(dd, "bilateral", -0.02*mm, 0.05*mm)` | Also `"symmetric"` (`upper=`), `"limit"`, `"min"`, `"max"`, `"basic"`, `"fit"` (`hole_fit="H7"`) |
| `surface_finish(view, edge, at, "Ra 1.6")`, `datum(view, edge, "A", at)` | Surface-finish symbol and datum feature on an edge or face |
| `geometric_tolerance(view, edge, "parallelism", 0.02*mm, "A", at=...)` | Feature control frame; `diameter=True`, `material="mmc"`, up to three datums |
| `hole_table(view, at)`, `revision("first issue", approved="Li")`, `table(rows, at)` | Hole table from the lower-left vertex; a revision row (table made on first use); a general table |
| `projected_view(view, at)`, `auxiliary_view(view, edge, at, "C")` | Projected view towards `at`; auxiliary view square onto an edge |

Sketch coordinates inside an active drawing view are model-size and relative to the model origin, not
sheet positions; `section_view` and `detail_view` convert for you (`drawing.to_sheet(view, point)` goes
the other way).

## Weldments

Structural members follow sketch lines with a profile from SOLIDWORKS' weldment profile library
(`swpy.weldments.profiles()` lists the installed standards and kinds, `profile_sizes("iso", "square tube")`
the sizes):

```python
frame = Model.new_part(units="mm")
with frame.sketch(frame.planes.front) as s:
    s.rect((0, 0), 400*mm, 300*mm)
frame.structural_member(s, "iso", "square tube", "40 x 40 x 4")        # mitred corners
frame.cut_list()   # [{"name": "TUBE, SQUARE 40.00 X 40.00 X 4.00<1>", "quantity": 2, "length": 0.44, ...}, ...]
```

`weldment_trim(bodies, boundary)` trims members made in separate features against each other,
`end_cap(faces, 5*mm, offset=2*mm)` closes open ends and `gusset(face1, face2, 5*mm, 60*mm, 60*mm)` adds a
triangular plate where two members meet.

```python
beads = frame.cosmetic_weld_bead(face1, face2, 3*mm)
solid = frame.fillet_weld_bead(solid_faces1, solid_faces2, 3*mm, edge_count=1)  # suitable joint
```

The cosmetic method creates one or more non-solid weld features from two face sets (a single
face or a list each). The solid method creates a full-length, one-sided fillet weld without
penetration, including all `edge_count` intersecting edges (caller supplies the count; one edge verified). Both clear their temporary
selection on success or failure. A cosmetic seam does not imply that the same joint admits
a solid weld: SOLIDWORKS rejects some geometries. A rejected creation raises `FeatureError`.
Face mode only for cosmetic welds; edge/path mode and other solid weld settings are not wrapped.

## Holes, threads and standard parts

Hole Wizard holes and cosmetic threads are sized from the standards tables SOLIDWORKS ships
(`swpy.holes`); standard parts are sized copies of the Toolbox master parts (`swpy.toolbox`). Neither
keeps dimension data of its own.

```python
top = part.faces.normal((0, 1, 0)).largest()
part.hole(top, [(10*mm, 20*mm, 0), (30*mm, 20*mm, 0)], "M6", depth=12*mm)   # tapped, cosmetic thread
part.hole(top, [(50*mm, 20*mm, 0)], "M6", kind="cbore")                      # GB/T 70.1 counterbore
part.cosmetic_thread(shaft.edges.radius(3*mm)[0], "M6", depth=15*mm)        # external thread

from swpy import toolbox
toolbox.sizes("GB/T 6170")                                  # ['M1.6', 'M2', ...]
toolbox.options("GB/T 70.1", "M6")                          # {'length': ['10', '12', ...], 'thread_display': [...]}
p = toolbox.part("GB/T 70.1", "M6", r"C:\workasteners", length=20)
asm.add_component(p.path, config=p.config)
```

| Function | Does |
|---|---|
| `hole(face, points, size, *, kind="tap", standard="GB", depth=None, drill_depth=None, fit="normal", fastener=None)` | Hole Wizard holes at model points on a planar face: `tap` (tap drill, cosmetic thread), `clearance`, `cbore`, `csink`; `depth=None` is through all. Each hole's diameter (and the 118° drill point of blind holes) is checked on the model; a failed hole is deleted and raises |
| `cosmetic_thread(edge, size, *, depth=None, standard="GB")` | Cosmetic thread from a circular edge; `depth=None` up to the next feature. An unknown size raises (SOLIDWORKS would silently use another one) |
| `toolbox.part(name, size, folder, *, standard="GB", toolbox_flag="copied", **options)` | Copy the type's master part into `folder` once and add the size as a configuration (reused when it exists); dimensions, thread display and properties come from the Toolbox database. Returns `Part(path, config, values)` |

Toolbox notes: the database maps each master dimension to its value, so the column names inside it
do not matter (the GB/T 6170 table calls the width across flats `Inside_Diameter`). Only database
version 29.x is understood. SOLIDWORKS treats a part as a fastener (interference detection's fastener
folder, section views that skip fasteners) by its Toolbox flag: `copied` and `standard` are fasteners,
`none` is not. Parts generated from one master share its file name, so two folders' copies of the same
type cannot be open at once.

## Document type

`model.is_part`, `model.is_assembly`, `model.is_drawing` and `model.path` tell you what you are working
on; assembly and drawing methods raise `TypeError` on the wrong document type.

### Additional sketch and feature modes

`Sketch.slot(start, end, width, *, dimension=False, mode="straight", third=None, clockwise=False)`
uses sketch-space metres. The center mode takes midpoint and cap centre;
center_arc takes arc centre, first cap centre and third=second cap centre;
three_point_arc takes cap centres and third=point on the centreline arc.
Width is the total slot width. Centerline length, not overall end-to-end length,
is the native contract used here.

`Model.delete_faces(faces, mode="delete")` supports delete, patch and fill.
`fillet(edge, 3 * mm, distance2=5 * mm, distance2_face=face)` is asymmetric (an elliptical
section, 3 mm on one face and 5 mm on `distance2_face`, which must border every edge on the same
side; without it SOLIDWORKS puts `distance2` on `edge.GetTwoAdjacentFaces2()[0]`).
`conic_rho` (0.05..0.95; 0.5 is a parabola) or `conic_radius` (curvature radius at the shoulder)
make a conic section, `curvature_continuous=True` a section that meets the faces with zero
curvature. These options take one radius for every edge: with per-edge radii SOLIDWORKS drops the
second distance and the conic.

`fill_surface(edges, continuity=[...])` takes "contact" or "tangent" per boundary edge, in the
order given. Tangency needs a smooth boundary: across sharp corners (an open box) SOLIDWORKS
silently makes a plane. "curvature" is refused: on SOLIDWORKS 2026 SP4.1, native G2 can downgrade to G1 on steep walls or return a non-tangent plane on conical supports.
`constraints=[sketch]` makes the fill pass through the sketch curves; `merge=True` knits it into
the adjacent surface and `solid=True` turns a closed result into a solid.

`ruled_surface(edge, length, mode="tapered", reference=plane_or_edge, angle=a)` makes rulings at
`a` (0..pi rad) to the reference vector; SOLIDWORKS picks the side the angle turns to and
`reverse` has no effect, so it is refused. `mode="perpendicular"` rulings are at right angles to
the reference, `reverse=True` flips them. A coordinate vector does not work for these modes
(SOLIDWORKS reports error 1 and builds no faces), and the angle is applied after creation (the
creation argument is ignored).

`face_fillet(first, second, radius)` uses face sets; for a full round, omit radius
and pass center=middle_face_set. Sweep keep_normal selects the native constant
normal mode; twisted/guide combinations and surface variants still need tests.

Open-profile base flange uses depth in metres and reverse controls extension
direction (also with symmetric=True); closed profiles use reverse for thickness direction on this version.
Explicit bend_allowance or bend_deduction replaces K-factor calculation. The flat pattern is the
flat legs plus the allowance pi/2 (R + K T) per 90 degree bend (or the given allowance), or the outer
lengths minus the deduction; with the default side the open sketch is the outer mould line,
with reverse_thickness the inner one.
The completeness audit records the verified combinations and remaining issues.

### Additional dimension, trimming and geometry modes

`Sketch.dimension(..., driven=True)` creates a measured reference dimension;
do not supply value. `kind="auto"` on two lines is an angle (value in radians).
A driving dimension on geometry that is already defined is refused and removed
(SOLIDWORKS would add it as driven). `configurations="all"` or a list of names
sets the value there only; by default it goes to the active configuration.
`trim`, `extend` and `split` take sketch-space points on any plane (natively
these calls use sketch coordinates); the trim/extend point must lie on the
given segment, otherwise FeatureError and nothing changes. Sketch contexts restore previous edit flags on exit and
reject nested active-sketch editing. `Sketch.trim_picks(picks, mode="corner")`
takes two sketch-space picks on retained portions. Inside/outside modes take
two boundary picks followed by crossing-segment picks.

`geometry.bspline_curve(..., periodic=True)` and
`geometry.bspline_surface(..., periodic_u=True, periodic_v=False)`
accept native periodic knot vectors (no repeated seam control point, first
knot multiplicity 1, end multiplicity degree+1), or generate uniform ones.
Separate U/V periodic surface cases and periodic rational/nonrational curves
are tested; see the audit for unverified combinations.

`Model.scale(factor, about="coordinate_system", coordinate_system=cs)`
scales about a selected native coordinate system.
`Model.helix(sketch, pitch=None, revolutions=None, *, height=None, spiral=False, ...)`
takes exactly two of pitch, height and revolutions. Planar spiral takes pitch
and revolutions. Fill continuity expands a scalar mode into a native integer
array; tangency is verified per edge, curvature is refused because native G2 is unreliable.

### Selected sketch definition, power trim and variable-pitch helices

`Sketch.trim_picks` also accepts two_entities (target pick then limiting
segment pick), entity_point (one point), and entities (one or more power-trim
picks). Together with closest trim, all seven native modes have basic tests.

`Sketch.fully_define(items=None, datum=None, horizontal_datum=None,
vertical_datum=None, relations=1023, dimensions=True,
horizontal_scheme="baseline", vertical_scheme="baseline",
horizontal_placement="below", vertical_placement="left")` supports selected
entities, chain/baseline/ordinate schemes and independent datum references.
Default datum is the origin sketch point identified by feature type.
Returns whether the entire sketch is fully constrained, even with items set.

`Model.variable_helix(sketch, first_pitch, first_diameter, regions,
clockwise=True, reverse=False, start_angle=0)` takes cumulative
(height, diameter, revolutions) regions following the initial region at
zero height/revolutions. Lengths are metres, angles radians. Uses native
Height-and-Revolution variable-pitch mode.

`Model.suppress(features, suppressed=True, configurations=None,
dependents=False)` selects active configuration (None), all ("all"), or
named configuration(s). dependents=True is for unsuppression only.

Curved underlying-surface projection is not guaranteed exact: see audit
Batch 5 for cylinder probe and branch/approximation limitations.

### Parametric projection and additional reference/direct editing modes

`Model.projected_curve(sketch, faces, reverse=False, view="*Isometric")`
creates a native sketch-on-face projected reference curve. The default view
is part of the selection protocol; reverse follows the sketch normal.
Planar and cylindrical geometry and parent-depth changes are verified after
saving/reopening a disposable part. **Native limitation in SW 2026 SP4.1:**
after rebuild, IReferenceCurve.GetSegments/GetFirstSegment may return None
despite a positive segment count and no feature error. SOLIDWORKS caches the
IReferenceCurve wrapper on the feature with the wire of its first read and
does not refresh it on rebuild; GetSegmentCount keeps the old count too.
Read the curve with `Model.curve_edges(feature)` instead: it takes the
native segments when they come back, otherwise resolves the persistent IDs
recorded at the last successful read (`projected_curve` records them), and
returns every edge of their wire body, so a curve that moved, split into
branches or gained segments is read whole in the same session (verified
against reopened controls). It raises when every recorded edge was replaced
or the feature was never read in this session; then save/reopen restores
native access. Separate wire bodies of one feature are not covered. Do not
automatically save/reopen user documents; AccessSelections on rebuilt
projection data caused a native process exit in a probe. See C03 in the audit.

`geometry.project_point(app, point, surface, direction)` projects a single
point along a directed ray and returns coordinates or None (no forward hit).
This is an underlying-surface query, not finite-face clipping.
`geometry.project_curve` remains a native approximate projection on curved
surfaces, with no guaranteed branch or tolerance; do not assume exactness.

`Model.reference_points(..., kind="edge_center")` means the centre of a
circular edge, not an arbitrary edge midpoint. The reference_points API
rejects missing native feature results.

`Model.coordinate_system(origin_ref=point, x_axis=line1, y_axis=line2)`
creates an associative coordinate system; axes accept native entities or
entity lists. Numeric origin/rotation and reference mode are exclusive.

`Model.move_faces(faces, translation=(dx,dy,dz))` translates selected faces.
`Model.move_faces(faces, rotation=(ax,ay,az), origin=(x,y,z))` rotates them
using the native triad. Distances are metres and angles radians.

### Temporary directed projection, trimmed sheets and knitting

`geometry.project_curve(app, curve, surface, direction, tolerance=1e-6)`
uses directed native point projection and adaptive cubic B-spline fitting.
Tolerance is in metres; each fitted span checks five additional interior
samples. This is not a certified global error bound, and higher-order
continuity at joins is not guaranteed. Output parameter 0..1 corresponds
to normalized source parameter. Missed sampled rays and exhausted max_depth
raise FeatureError; a ray tangent to the surface counts as a miss. Closed
sources give closed results. Omitting tolerance retains the native approximate
mode, which first checks 17 sample rays (natively, missed rays gave a
degenerate curve at the origin and grazing rays an off-surface one).
Cylinder tests compare 201 independent samples against analytic ray hits.

`geometry.trimmed_sheet(surface, curves, tolerance=1e-6)` accepts one
ordered closed loop of curves already on the surface, or a list of loops: the
outer boundary first, then holes, each running the same way round as the
outer one (SOLIDWORKS returns nothing for a reversed hole or a second outer
loop). Planar and cylindrical patches and a rectangle with a round hole tested.
`geometry.loft_body(model, profiles, *, guides=None, solid=True, closed=False)`
and `geometry.sweep_body(model, profile, path, *, guides=None)` build temporary
loft and sweep bodies from sketches (nothing is added to the part; insert one
with `insert_body`).
`geometry.knit_sheets(app, sheets, tolerance=1e-6)` knits copies and returns
all resulting bodies. Tested native option 1 returns a sheet even for a
closed six-face shell; do not assume a solid. Temporary thickening direction
0/1/2 is verified on planar sheets; 2 uses the supplied thickness on both sides.

### Solid knitting and configuration insertion

`geometry.knit_sheets(app, sheets, mode="sheet", tolerance=1e-6)`
also accepts mode="solid" (requires solids) and mode="either" (solid or
sheet). Closed six-face shell and open-sheet cases tested. All modes
operate on copies. A finite B-spline is accepted by wire_body even if the
native trimmed flag is false.

`geometry.wire_body(curves, *, merge=False, tol=1e-8)` also takes a list of
bounded curves and edges that run end to end as one open path or one closed
loop, in any order and direction (3D paths, rectangles, a face's edges
tested); `merge=True` joins collinear and tangent curves into one edge. It
passes IModeler.CreateWireBody a SAFEARRAY(VT_DISPATCH): the default VARIANT
array returns a type-3 body with no edges and no error. Branches and gaps
are refused before the native call, which silently drops the first curve
of a T junction and returns None for a gap.

`Model.add_component(path, at=(0,0,0), config="Alt")` selects an existing
source configuration rather than creating a new configuration. Unknown
configuration names are rejected. Source initially open/closed cases are
tested. Model.batch restores prior feature-tree and graphics-update flags
on exit, including nested exceptions.

### Mass properties, component transforms and multiple drawing sheets

`Model.mass_properties(items=None, include_hidden=True, coordinate_system=None,
accuracy="medium")` uses IMassProperty2 with SI units and explicit recalculation.
Accuracy accepts lower/medium/higher. Clear the selection before calling;
explicit item scope temporarily populates native selection and clears it on exit. Use current body references after
topology changes. See audit Batch 9 for native selection/lifetime process
exit evidence. Legacy Model.mass retains its previous implementation.

`Model.bodies(include_hidden=True)` includes hidden part bodies; assembly
enumeration semantics are unchanged. `Model.bom(include_excluded=True)`
includes occurrences explicitly excluded from BOM (suppressed occurrences
remain excluded). This is a computed BOM, not a native BOM table.
`Model.transform_component(component, transform)` applies an absolute
assembly-space IMathTransform to an unfixed, unsuppressed component and
returns its actual solved transform; mates may constrain the result.

`drawing.add_sheet(name, (width,height), scale=(1,1), first_angle=False,
template=None)` creates and activates a custom-size sheet in metres.
`drawing.activate_sheet(name)` switches sheets. add_view accepts scale and
config; view scale is verified, alternate config and custom sheet format
need further tests. `drawing.export(path, sheets=["Second"])` selects PDF
pages explicitly; all_sheets=False exports the active sheet when sheets
is omitted. Actual all/current/specified page counts tested.

### Configuration management and scoped parameter editing

Use `model.add_configuration("Alt", activate=False)`,
`model.activate_configuration("Alt")`, `model.configurations()` and
`model.active_configuration`. `delete_configuration(name)` explicitly deletes
an inactive configuration; it refuses the active configuration.

`model.dims.set(name, value, configurations=None)` selects the active
configuration by default, "all" for all, or a name/list for specified ones.
`model.dims.get_values(name, configurations="all")` reads a dictionary of
SI values, switching configurations and restoring the original. This avoids
native inactive GetSystemValue3 false-zero results. Switching may invalidate
existing feature/body/face/edge references. Save feature names before
switching; `model.modify_feature(feature_name, callback)` reacquires the
feature in the current configuration. A FeatureData edit changes every
configuration; use explicit Dims.set for dimension scope. In an assembly pass
`component=` (the component whose part feature is edited, by name or feature).
Values SOLIDWORKS refuses (a zero depth, a fillet larger than the part) raise
FeatureError after a rebuild restores the model.

`model.globals.set(name, value, configurations=["Alt"])` updates an existing
global; activate a target configuration first. Create globals with ordinary
assignment. Explicit numeric unit literals return SI; complex expressions
retain native evaluated units. Scoped creation and equation error handling
remain incomplete. Drawing add_view(config=...) was verified against two
configurations with distinct geometric depth.

Configurations can also be driven by design-table parameters, without Excel:

```python
part.add_configuration("Kid", parent="Default", activate=False)    # derived
part.rename_configuration("Kid", "Short")
part.update_configuration("Short", part_number="BR-015", description="short bracket")
part.set_configuration_params("Long", {          # creates "Long"
    "D1@Boss-Extrude1": 25 * mm,                 # SI float -> "0.025m"
    "$STATE@Cut-Extrude1": True,                 # suppressed
    "$DESCRIPTION": "long bracket"})
part.configuration_params("Long")                # {"D1@Boss-Extrude1": "25.000000", ...} (mm part)
```

A design table keeps the same rows in an Excel workbook inside the document (Excel required):

```python
dt = part.create_design_table({
    "T1": {"D1@Boss-Extrude1": 15 * mm, "$STATE@Cut-Extrude1": False},
    "T2": {"D1@Boss-Extrude1": "25mm",  "$STATE@Cut-Extrude1": True}})
dt.update({"T3": {"D1@Boss-Extrude1": 35 * mm}})  # appends a row -> configuration T3
dt.rows(); dt.export("bracket_family.xlsx"); dt.delete()   # configurations stay
```

In an assembly, `component_ref(c)` (from `swpy.configurations`) names a component in a header:
`{"$CONFIGURATION@" + component_ref(c1): "Long", "$STATE@" + component_ref(c2): True}`.
An Excel add-in that pops up a dialog while the embedded workbook opens stalls the call; disable it.

### Body rotation and additional mate options

Move/copy-body rotation uses model XYZ angle components in radians, applied
in Z, Y, X order about the specified model-space origin. The native argument
mapping is corrected for the observed SW 2026 SP4.1 X/Z reversal. Nonzero
translation and rotation must be separate features, because combining them
in the native call silently discards translation. Copy rotation, keep-body
mode and nonuniform centroid scaling have geometric regressions.

`assembly.mate(a, b, kind="distance", distance=.03, limits=(.02,.04))`
creates a native limit mate. Angle limits use radians. Initial geometry and
native limits are verified; the full permitted motion range is not.
`positioning_only=True` positions components without adding a persistent
mate and can return None on success. `lock_rotation=True` sets the native
concentric mate option; do not rely on it to prevent direct API transforms.
Both SetTransformAndSolve2 and DragOperator permitted axial rotation despite
the native flag in probes. See Batch 11 of the completeness audit.

### Differential geometry and finite-body ray queries

`geometry.surface_derivatives(surface, u, v, order_u=2, order_v=2)`
returns a dictionary keyed by derivative orders (du,dv); (0,0) is the
point. Parameters are native, not normalized. `surface_curvatures`
returns two signed principal curvatures in ascending order (1/m),
relative to the underlying surface normal. Under this convention the
outward sphere has negative curvature. Singular parameterizations raise.
`face_normal(face, point, tolerance=1e-8)` returns the oriented finite
face normal at the supplied model-space point (metres), including reversal
on the inner cylindrical surface of a hole.

`geometry.ray_intersections(model, bodies, origins, directions,
tolerance=1e-9, topology=False)` uses native finite-body ray intersections.
Supply one XYZ origin/direction triple per ray; direction is normalized.
Each result contains body_index, ray_index, flags, point, normal, distance
and optionally entity. Flags are native swRayPtsResults_e bits (face 1,
enter 16, exit 32, etc.). Native edge/vertex events may be duplicated with
zero normals. Returned topology is transient; reacquire after model edits.

`geometry.classify_point(model, body, point, tolerance=1e-8)` returns
inside, outside or boundary for a solid. It checks closest finite face
distance, then three native ray directions. Conflicting or ambiguous
results raise. Box and annular solid examples are verified; this is not
a certified classifier for all grazing or degenerate geometries.

### Native simple holes and additional shell verification

`model.simple_hole(face, point, diameter, depth=None)` creates a native
SketchHole on a planar face. Point is a model-space XYZ coordinate on the
finite face; diameter and depth are metres. None means through all.
Direct entity selection with ISelectData avoids screen-coordinate picking
error. Blind and through volumes, axis positions and rebuild are tested.
This is not a standard Hole Wizard feature.

Shell supports an empty face list for a closed shell, and outward=True
for external thickening. Both directions for closed shells and outward
open shell have geometric regressions. Multiple thicknesses remain
unverified. Thin cuts use the ordinary cut direction convention.

### Multi-thickness shell and parametric body splitting

`model.shell(faces, thickness, outward=False, alternate=[(face, thickness)])`
creates a native shell with ordered alternate thickness assignments. The
removed and alternate faces must be distinct. One and two alternate faces
on an inward open shell have volume/rebuild regressions; other combinations
and editing existing assignments remain pending.

`model.split_body(cutting_plane)` creates a native Split feature and retains
all resulting bodies in the current part. The offset plane can be edited
and the split recomputes. No external part files are saved or consumed.
Other cutting references have not yet received equivalent regressions.

All four blind thin-wall modes have basic boss and cut volume tests;
one_side and opposite select opposite sides of the open sketch, and
two_side accepts separate thickness and thickness2.

### Variable-radius fillet, projection split line and up-to-plane extension

`model.variable_fillet(edge, start_radius, end_radius, middle_radius=...)`
creates a native variable-radius fillet on one straight edge. The radii
(metres) refer to GetStartVertex, GetEndVertex and the midpoint respectively.
The native POINTREF pick requires an unambiguous view; the default isometric
view and selection checks are used. Two mid-radius cases were verified by
end cap area and midsection ray hits before and after rebuild. Arbitrary
control points and multiple/curved edges are not yet exposed.

`model.split_line(sketch, faces, both=False, reverse=False)` projects a
sketch to divide selected face topology without removing material. The
default direction is opposite the sketch normal; reverse=True projects
along it, and both=True projects both ways. Planar circular splits in
all three modes have area, volume and rebuild regressions.

`model.surface_extend(edges, until_surface=plane, linear=True)` extends
to a reference surface; distance, until and until_surface are exclusive.
Plane targets have been tested on planar and cylindrical sheets. General
nonplanar target faces need additional regression.

### Circular profile sweeps and equation curves

`model.sweep(None, path, circular_diameter=.006)` creates a circular
profile sweep without a profile sketch. Use cut=True for a cut, or
`model.surface_sweep(None, path, circular_diameter=.006)` for a sheet.
Diameter is metres. Circular mode excludes a separately supplied profile,
guides, twist, keep_normal and thin-wall options. Straight and quarter
circle paths have geometric regressions, including straight-path cut.

`s.equation_curve("t", "t*t", "0", "1")` creates a native parametric 2D
equation-driven curve. Use x="" and y expressed in x for explicit 2D
curves; in a 3D sketch supply z="..." as the third expression. Expressions
and bounds are native strings; unlike ordinary sketch coordinates,
equation coordinates use the document length unit. IPS and MM document
examples tested. Explicit-unit suffixes are not guaranteed.

Nondefault loft tangent weights 0.5 and 2 have geometric regressions.
Native freeform lofts can approximate the profile and body box; use
actual face coordinates when exact end position is needed.

### Conics, replace face, freeform and mold tools

`s.conic(start, end, control, rho)` draws the sketch conic of the UI: tangent at
both ends to the lines through `control`, through the shoulder point at `rho`
along the line from the chord's midpoint to `control` (0.5: a parabola).

`part.replace_face(top_face, sheet)` swaps a face for a surface body; the side
faces extend or trim to it. `part.freeform(face, 5*mm)` raises a four-sided
planar face's centre into a smooth bump with its edges fixed;
`part.freeform(face, points=[((x, y, z), 4*mm), ((x2, y2, z2), 0)])` makes the
face pass through each point moved along the normal by its height. The surface
interpolates the points, it does not peak at them: one off-centre point gives a
bump through that point but centred between the edges, so add points of height 0
where the surface should stay down.

A mold, in SOLIDWORKS' order:

```python
pl = part.parting_line(bottom_edges, part.planes.front)   # pull +Z
part.shut_off_surface([hole_top_edge])                     # close through holes
part.parting_surface(20*mm)                                 # perpendicular sheet
with part.sketch(part.planes.front) as block:
    block.rect((0, 0), 60*mm, 50*mm)
part.tooling_split(block, 20*mm, 15*mm)                     # cavity up, core down
```

The cavity is the block above the parting surface minus the part, the core the
block below plus any pins the shut-off surfaces made. `interlock=angle` adds
ruled interlock faces between a parting surface kept inside the block and a
block sketch off its plane.
