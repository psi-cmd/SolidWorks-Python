# SwPy capability coverage

This is a coverage index, not a second API reference. Use Python signatures and docstrings first;
the guide adds examples and shared conventions. All modeling distances use metres and angles radians.
2D sketch coordinates are local; 3D sketch and geometry coordinates are model-space. Native COM
is available independently of the high-level wrappers.

For parameter-level gaps, incomplete validation and known native failures, see
[COMPLETENESS_AUDIT.md](COMPLETENESS_AUDIT.md).

| Area | High-level support | Verified / remaining |
| --- | --- | --- |
| Sketches | Sketch, Sketch3D, lines/arcs/circles/ellipse/polygon/spline, involute gear outline, equation_curve, project, offset, constrain, dimension, fillet, chamfer, trim, trim_picks, extend, split, slot, fully_define | Basic geometry, 2D explicit/parametric and 3D parametric equation curves (document units), dimensions, all seven trim modes, driven dimension, extension, open/closed split, all four slot modes, selected/full definition with independent datums and dimension schemes tested; full-length slot option and other combinations pending |
| Solid features | extrude, cut, revolve, sweep, loft, rib, fillet, face_fillet, variable_fillet, chamfer, shell, thin_extrude, draft_faces, simple_hole | Basic features, signed draft, independent depths, start references/offset, inclined direction, point end, scoped cut, external axis, per-edge radii, face/full-round fillet, single-straight-edge variable-radius fillet with midpoint control, constant-normal sweep, double-distance chamfer, four thin-wall modes, open/closed inward/outward and multi-thickness shell with thickness edits, sweep guide/minimum-twist/direction orientation and end-face alignment, loft tangent/curvature-to-face ends, one-end weights and guide influence, drafted ribs, exact planar blind/through simple holes tested; other variants per audit |
| Reference geometry | offset_plane, reference_plane, reference_axis, reference_points, coordinate_system, projected_curve | Offset/midplane, axes from planes/points/edge/cylinder, reference points and numeric/associative coordinate systems tested; parametric projected curve; after rebuilds where native segment access fails, curve_edges reads the current edges in the session (see audit C03) |
| Patterns and Boolean features | combine, mirror, linear_pattern, circular_pattern, curve_pattern, sketch_pattern, table_pattern, fill_pattern | Basic tests; 2D grid, seed-only second direction, linear/circular skipped instances, circular incremental spacing and opposite direction tested; square fill of an existing feature on a planar face tested by exact hole centres, volume, rebuild and save/reopen; circular, polygon and perforated fill layouts tested by ring radii, angles and row offsets; instance-count mode and seed cuts ignored natively (not offered) |
| Surface creation | surface_extrude, surface_revolve, surface_sweep, surface_loft, planar_surface, fill_surface, ruled_surface, boundary_surface | Basic sheet examples, constant-normal sweep, cylindrical rim tangent fill tested; G2 refused: native downgrade to G1 on steep walls or non-tangent plane on cones (2026 SP4.1); ruled tangent/normal/sweep tested; tapered/perpendicular variants pending. boundary_surface: whole sketches, model edges, one segment-group curve, three curves per direction and trim verified against the exact bilinear patch, a parent edit, rebuild and reopen. A second segment group crashes SOLIDWORKS natively (refused); curve_sketch makes further chains linked sketches (source edit verified); tangency and closed are not applied natively (not offered) |
| Surface processing | surface_offset, surface_extend, surface_cut, surface_trim, surface_untrim, knit, thicken | Sketch trim, surface-tool trim, mutual trim, internal-hole untrim, point and plane extension (including cylinder), scoped surface cut, scoped cut thickening and all three planar thickening directions tested; trim picks require an unambiguous view (default isometric); other variants per audit |
| Temporary B-Rep | planar_body, polyhedron, insert_body, boolean, translated, rotated, transformed, box, cylinder, cone, sheet_from_surface, trimmed_sheet, offset_surface, extruded_body, thickened_body, knit_sheets, wire_body | Native solids, analytic primitives, copy/transform, sheet extrusion/thickening, single-loop trimming, sheet/solid/either knitting, finite spline wire and disjoint/touching/identical box Boolean tests; trimmed sheets with holes (area exact), temporary loft (frustum volume, sheet area) and sweep bodies (cylinder volume) tested; multi-curve wire bodies (open/closed paths of curves and edges, tangent merge) tested |
| Conics, replace face, freeform | Sketch.conic, replace_face, freeform | Conic points on the rational quadratic Bezier to 1e-9 m and its area x depth; replace face against the exact volume under a plane and an arc; freeform points on rotated, trapezoid and side faces hit to 5 um with fixed edges |
| Mold tools | parting_line, shut_off_surface, parting_surface, tooling_split, mold_surface_bodies | Core / cavity volumes exact for a drafted block with and without a through hole (pin to the core); interlock: block filled but for a small native void at the parting surface's corners |
| Analytic geometry | line, arc, ellipse, plane, cylindrical_surface, conical_surface, spherical_surface, toroidal_surface, bspline_curve, bspline_surface, interference, project_curve, project_point | Basic native construction, rational/nonrational periodic and nonperiodic curves, separate U/V periodic surfaces, interference, planar projection, directed cylinder point projection and adaptive cubic curve projection with sampled tolerance tested; general curved surfaces, continuity, doubly periodic surfaces, overlap degeneracies and finite-face clipping pending (see audit) |
| Direct editing | move_copy_body, delete_bodies, scale, offset_faces, move_faces, delete_faces, split_body, split_line | Body translation/copy, corrected XYZ rotation, delete/keep, origin/centroid/coordinate-system scale, signed face offset, triad face translation/rotation, open deletion, patch and fill, parametric plane split and projection split line tested; complex healing, other split tools and face replacement pending |
| Feature modification | suppress, modify_feature | Active/all/named configuration suppression, dependent unsuppression and extrusion FeatureData edit tested; data-specific edits pending |
| Helix | helix, variable_helix | Constant pitch/revolutions, height/revolutions, height/pitch, planar spiral readback and variable-pitch height/revolutions regions tested; other variable pitch modes and thread features pending |
| Geometry queries | curve_point/tangent/derivatives/curvature, edge_length, closest_point, surface_point/normal/derivatives/curvatures, surface_intersections, curve_surface_intersections | Analytic curvature, higher spline derivatives, sphere pole normal, bounded cylinder intersections and periodic curve hits tested; arbitrary freeform and degeneracies not exhaustive |
| Finite topology | contains_point, face_normal, edge_face_intersections, face_face_intersections, ray_intersections, classify_point | Finite faces, oriented annular normals, multi-body ray hits/topology, box/annular solid point classification tested; coincident overlap, grazing and complex classification limitations per audit |
| Object lifetime | compat.PersistentReference (from_bytes, same_as, resolve), safe_entity; native Copy | Rebuild and save/reopen tested; reacquire derived curves/surfaces after topology changes |
| Provenance | geometry.Tracker | Explicit body/face/edge/vertex labels; split/merge/copy tested; rebuild may lose labels |
| Assembly/drawing | components, mates, BOM, transform_component, interference, neighbours, views, add_sheet, activate_sheet, export | Existing-configuration insertion, free occurrence transform, BOM exclusion, distance/angle/parallel/perpendicular mates, positioning-only and initial limit-mate geometry, interference volumes (overlap/touch) tested, neighbour distances with face types (gap/contact/overlap), face-to-face contact patches with outlines, line contacts, fits and facing gaps tested, design checks (swpy.analysis: declared motion groups, interfaces, closure, driven motion) tested, gear mates (ratio and sense) tested, cam mates with split eccentric cylinders and planar followers tested by driven motion; tutorial vertex follower recreated, 33-component planetary gearbox assembled and driven (11/3); custom sheets, view scale/configuration and PDF page counts tested; nested component tree, lightweight/virtual components, first-angle layout, break/crop/broken-out views, STEP/STL export options and save warnings tested; limit motion and lock-rotation enforcement not verified, other advanced mates and drawing modes pending |
| Sheet metal | base_flange | Closed planar, symmetric/reverse thickness, open L-profile with reverse direction and reverse_thickness side, allowance/deduction readback tested; intermittent volume discrepancy in combined regression recorded in audit; relief, flat-pattern effects and edge flanges pending |
| Weldments | structural_member, weldment_trim, end_cap, gusset, cut_list, cosmetic_weld_bead, fillet_weld_bead | Cosmetic face mode verified on 24 mm seam; solid full-length one-sided no-penetration mode verified on vendor sample; both rebuild and save/reopen; some solid joint geometries rejected, other bead modes pending |
| Specialized operations | native COM | Additional weldment, mold, thread and other unwrapped options (see audit) |

Do not cache transient B-Rep proxies across modeling operations. Use the existing compat helpers or
native independent copies, depending on whether current topology or old geometry is needed.
Tracking is opt-in: native operations propagate labels without automatic global tagging.
A passing basic test does not imply that every native feature option or geometric degeneracy is supported.

Explicit `Model.mass_properties` uses IMassProperty2 with empty selection,
body scope, hidden inclusion, coordinate system and accuracy. Part body
enumeration accepts include_hidden=True. Native mass-property interaction
with selection/body lifetime has caused process exits; explicit item scope clears its temporary selection on exit. Raw SelectedItems=None causes a native crash (R7); historical enumeration crash remains unresolved.

Configuration management supports regular configuration creation, activation,
listing and inactive deletion; Dims.set/get_values and existing Globals.set
support explicit configuration scopes (see Batch 10 for restrictions).
Multi-configuration dimension reads switch configurations and restore the
original; reacquire geometry proxies afterwards. Explicit-unit numeric global
literals return SI independently of document units.

Circular profile sweep (sweep/surface_sweep with profile=None and
circular_diameter) verified on straight paths and quarter-circle arcs;
straight-path cut verified. Nondefault normal-end loft weights change
actual geometry; native circular cap approximation and box error are
recorded in Batch 16.
