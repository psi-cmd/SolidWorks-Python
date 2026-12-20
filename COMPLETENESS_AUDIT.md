# SwPy high-level API completeness audit

Started 2026-12-04 at rt20 / SOLIDWORKS 2026 SP4.1; current status refreshed 2026-12-12 after Batch 66 (rt55).
Scope: existing modeling, geometric, document, assembly and drawing abstractions.
Compare the implementation and actual installed Interop signatures, not the number
of COM methods. The raw COM proxy remains accessible independently.

This is an implementation backlog, not an API reference or a new runtime layer.
Signatures and docstrings remain the public contract. Update the relevant row
when changing an implementation or adding a regression.

## Reading the audit

- **V**: specific cases verified in previous live runs; not blanket approval.
- **T**: public option or input combination needs a regression.
- **G**: native capability not exposed by this high-level abstraction.
- **B**: observed unexpected native behavior or failure; investigate before exposing.
- **R**: implementation risk identified by reading source; reproduce before calling it a bug.
- **D**: deliberate narrow contract; no need to expose every native housekeeping flag.

P0 = wrong or silently ignored semantics, native crash, common feature direction/scope;
P1 = useful missing modes or validation; P2 = specialized or less common variants.
Status labels are independent of priority. A row may have both T and G.
Evidence: actual source in python/swpy/{build,geometry,model,compat,assembly,drawing,props}.py,
local Interop reflection, prior live probes, and tests/test_{build,compat,model,props,offline}.py.
At rt55 / Batch 66: 798 build instances, 493 offline; last full ordered run rt41 360/361 (batch 17); since then only changed code is run per batch.
V/T/G/B/R/D labels appear in the rt20 appendix rows; Current status uses plain
status words. Test names omit the test_ prefix.

## Current status (refreshed 2026-12-12, after Batch 66)

One row per audit item: where it stands now and what remains. Evidence is in the
batch log (section 1); the original rt20 rows are kept unchanged in the appendix.
Update this table when a batch changes an item, and the batch log with the evidence.

Status: **done** = the planned modes are exposed and verified, the row lists only
deliberate omissions and native refusals; **partial** = worked in at least one batch,
remaining list still open; **untouched** = no batch work since the rt20 snapshot (its
basic V cases exist, parameter audit not done); **blocked** = native blocker documented,
not exposed; **process** = suite-level item. Priority (P0-P2) from the rt20 audit; rows
added after rt20 (N, H, E, I, X) carry none.

| Category | Items | Done | Partial | Blocked | Untouched |
| --- | ---: | ---: | ---: | ---: | ---: |
| C correctness / protocol | 16 (1 process) | 3 | 12 | 0 | 0 |
| S sketch | 14 | 7 | 3 | 0 | 4 |
| F solid features | 16 | 10 | 5 | 0 | 1 |
| U surfaces | 14 | 7 | 4 | 0 | 3 |
| D reference / direct edit / sheet metal | 13 | 4 | 9 | 0 | 0 |
| G temporary geometry | 17 | 3 | 10 | 0 | 4 |
| M / A model, assembly, drawing | 17 | 5 | 11 | 0 | 1 |
| N / H / E / I / X drawings, holes, diagnostics, delivery | 12 | 7 | 5 | 0 | 0 |
| **Total** | **119** (1 process) | **46** | **59** | **0** | **13** |

### C — correctness and protocol

| ID | Subject | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| C01 | base_flange reverse semantics | done | B18, B37 | ReverseThickness is the open-profile material side (reverse_thickness); closed ignores it (B18). Open symmetric + reverse allowed and verified, closed symmetric + reverse refused; flat-pattern lengths exact for K-factor, bend allowance and deduction (B37). Relief settings belong to edge flanges (separate capability). |
| C02 | Boundary Surface (InsertNetBlend2) | partial | B53 | Whole sketches, model edges, at most one curve given as sketch segments (one SELOBJGROUP), any number of curves, trim by direction 1. A second segment group crashes SOLIDWORKS natively and is refused; ungrouped segments are the original R5 recursion. Tangency and closed are documented but not applied natively; edges cannot be grouped. B57 (C02 native analysis): tangency values reach sldrefgeomu but the API path never builds the face contact references the UI makes (no supported route); SetNetBlendDirectionData stores the direction index as BlendClosed (closed in direction 1 unreachable). B57 (R5b): more chains via `curve_sketch` (linked 3D sketch per curve, SketchUseEdge3): two 2-segment chains build, bilinear area exact and follows a source-point edit 10 -> 15 mm. |
| C03 | parametric projected curve (swFmRefCurve) | partial | B7, B57 | Native segments unreadable after ordinary rebuild: the IReferenceCurve wrapper is cached on the feature (moRefCurve+0x948) with its first wire and never invalidated; `curve_edges` reads the current edges via persistent seeds + wire body (planar 3-segment depth changes, cylinder branch split 1/2/2 matched reopened control). Open: all seeds replaced and raw None, several wire bodies; AccessSelections on rebuilt FeatureData exits the process. Bidirectional/multi-face and in-session retrieval open. |
| C04 | edge length curve domain | partial | B18 | Verified correct (trimmed curve domain), regression for seam/split/spline/fillet arcs. Left: periodic B-spline edges, imported bodies. |
| C05 | selection counts / partial features | partial | B18 | Fixed foreign-document false success and cleanup. Left: assembly component entities across documents, drawing views. |
| C06 | boss-only / ignored arguments | partial | B18 | merge on cut branches and merge=False scope rejected. Left: selected contours, other features' scope. |
| C07 | native feature error checks | partial | B13 | Other direct return paths, rebuild errors, warning semantics; multi-thickness shell protocol (see F09); other rib modes; reference-point face/edge cases. |
| C08 | surface_trim picks return False | done | B39 | Off-region and edge-on picks fail unchanged, repeated trims, keep/remove identity, no other-body selection (B39). A pick on the trim boundary is resolved natively (inside kept). |
| C09 | Sketch.trim False despite effect | partial | B38 | Trim/extend picks in sketch coordinates; the pick must hit the given segment, a far or wrong-segment pick is refused with the sketch unchanged; success compares lengths captured before (B38). Left: same-length topology change, repeated trim on the same segment. |
| C10 | curve_surface_intersections bounds | partial | B12, B39 | Bounds list is flat (B39); a curve lying on the surface is refused instead of reporting its end points (B39). Left: native failure (not provoked). |
| C11 | surface_intersections failure vs none | partial | B2, B39 | Curved multi-branch (two closed loops), sphere-cylinder circles and tangent contact line verified (B39). Left: native failure reproduction, coincident area. |
| C12 | modify_feature access lifecycle | done | B10, B37 | Failed commit released and rebuilt, other data types, component context, all-configuration scope (B37); topology must be reacquired after an edit. |
| C13 | Sketch.segments bookkeeping | partial | B4 | Point bookkeeping; failure during initial sketch creation. |
| C14 | temporary preference changes | partial | B5 | Mixed schemes, relation-only/dimension-only, non-English template. |
| C15 | SAFEARRAY typing at native boundaries | partial | B41 | AddRelation / GetAllowedRelations / DeleteRelation with dispatch arrays of segments, points and external 3D segments (B41). Left: int/float mixtures, by-ref outputs. |
| C16 | single-version regression | process | B17 | rt41 full ordered run 360/361; simple_hole intermittent unexplained (not reproduced in 31 tries, plausibly process growth). Rerun on a fresh process when the user asks; per-batch runs cover changed code only. |

### S — sketch

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| S01 P1 | line, centerline, circle, arc, rect, corner_rect, polyline, point | untouched | — | Clockwise major/minor arcs, degenerate endpoints, open polyline, off-origin/other planes. |
| S02 P1 | spline, ellipse, polygon, equation_curve, gear | partial | B16, B20, B22 | Gear: undercut, profile shift, helical; other equation expressions, equation editing, error recovery, reference/global expressions, changed document units. |
| S03 P1 | Sketch3D | untouched | — | Spatial spline, constraints, construction, transforms; spatial arc/circle; 3D dimensions. |
| S04 P1 | to_sketch / to_model | done | B41 | Standard, offset, 30 degree inclined planes and block faces: axis-verified, inverse, normal sign (B41). |
| S05 P1 | project (SketchUseEdge3) | done | B41 | Face outer loop / inner loops, edges, inclined plane, edge-on refused; native Chain ignored, chain=True refused (B41). |
| S06 P1 | offset (SketchOffset2) | done | B41 | Out/in/both, chain, cap ends arc/line, construction new/base, dimensions, too far, zero refused, front and right planes (B41). |
| S07 P1 | constrain (AddRelation) | done | B41 | Allowed-relation check (GetAllowedRelations) before adding, over-define removal (DeleteRelation), aliases, 11 relations on two planes, pierce, 3D parallel (B41). |
| S08 P0 | dimension | done | B4, B38 | Angular, over-defining refused (driven measures), configuration scope (B38). |
| S09 P1 | sketch fillet | untouched | — | Delete/stop, selected vertex, existing constraints, curved edges. |
| S10 P1 | sketch chamfer | untouched | — | Unequal distances, angle mode, corner/vertex selection. |
| S11 P0 | trim | done | B5, B38 | Arcs, front/top/right planes (sketch-coordinate fix), off-segment and other-segment picks refused (B38). |
| S12 P1 | extend / split | done | B38, B41 | Sketch coordinates on all planes (B38); arcs and circles, relations after split, invalid points (B41). |
| S13 P1 | slot | partial | B3 | Dimension=True, other planes; FullLength flag had no geometric effect (not exposed). |
| S14 P1 | fully_define | partial | B5 | Mixed schemes, relation-only/dimension-only, non-English template. |

### F — solid features and patterns

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| F01 P0 | extrude | done | B1, B32, B40 | Up to next/body, through all (one way and both), second direction up to surface and negative start offset (B32); second-direction offset/translate, vertex, body and next (B40). Not exposed: selected contours, assembly options (P2). |
| F02 P0 | cut | done | B2, B22, B32, B40 | Direction auto-found (B22, B32); up to body, negative start offset (B32); second direction to a vertex or through next (B40). Up to next = through next for cuts; second-direction surface ends refused natively (B40). Not exposed: assembly options (P2). |
| F03 P0 | revolve | done | B2, B33, B40 | Up to surface/vertex, offset, until2, both to one target, thin walls, external-axis cuts (B33); second direction to a vertex or offset surface, feature scope (B40). Sketch points refused natively (B40). |
| F04 P1 | sweep | partial | B16, B54 | Wall modes, thin cut, start/end tangency, tangent-to-adjacent-faces alignment, circular profile reverse/bidirectional, scope. Orientation (guide, two guides, minimum twist, direction vector) and end-face alignment done (B54); twist with guides refused (SOLIDWORKS drops the guides; confirmed 2026-12-15 as a native product rule, see debug/g10/F04_SWEEP_TWIST_GUIDES.md: the sweep PM's twist handler shows "No guide curve allowed for this option. Remove all guide curves before selecting this option?" and clears the guide list, while the API stores the guide unvalidated and the rebuild ignores it; the refusal is correct). |
| F05 P1 | loft | partial | B16, B54 | Cut combinations, direction-vector ends, per-guide tangency (SetGuideTangencyType accepted, reads back 0, no change; root cause traced 2026-12-14 with strata-embedded in sldapiu.dll, see debug/g10/F05_GUIDE_TANGENCY.md: the setter is gated off while AccessSelections has the part rolled back, the getter and apiLoftModifier both rebuild the guide moWireContact_c with a constructor that zeroes the flag, so ModifyDefinition discards it before uoBlendData_c::iStoreToFeature; with the flag forced at store it persists but the geometry is still unchanged; UI control 2026-12-15: Normal To Profile is only offered for a planar 2D guide, Direction Vector needs a reference and angle that the API cannot set, and on a 2D guide the UI changes the volume while the same forced flag through the API does not, so the API also misses the UI's matching-vector update; Census UI-vs-API 2026-12-15: the UI builds a moDirectionSpec_c and installs it on the guide's moContact_c through uoBlendData_c::setGuideMatchingDirection (condition 4 for normal-to-profile, 8 for direction vector), and the API never does this, so +0xF0 is only a label; possible workaround is driving the loft PM through Win32 messages, which reproduces the UI result), analytical weight semantics, exact profile fidelity. One-end weights, tangent/curvature to faces and guide influence done (B54). |
| F06 P1 | rib | partial | B13, B19, B54 | Material side auto-picked (B19); draft in/out, from sketch or wall (B54). Other rib extents, ReferenceEdgeIndex. |
| F07 P0 | fillet / variable_fillet / face_fillet | done | B15, B36 | Asymmetric with face choice, conic rho/radius, curvature continuous (B36). Not exposed: variable radius on curved edges or with several controls, partial-edge fillets, overflow/corner options (P2). |
| F08 P1 | chamfer | done | B41 | Angle and two-distance sides with distance_face, vertex chamfer, propagation, multiple edges, oversized (plane cut) (B41). Equal-distance type not exposed (no effect natively). |
| F09 P1 | shell | partial | B14, B54 | Editing thicknesses done (B54: `edit_shell`); adding or removing other-thickness faces by edit (an added face gets 0, clearing crashes SOLIDWORKS: recreate), alternate thickness on closed/outward/curved shells, failure recovery. |
| F10 P0 | thin_extrude | done | B14, B33, B40 | Extrude's end conditions, draft, start offset, cap ends, corner radius, thin cuts (B33); translate, scope, second-direction offset/vertex, two contours (B40). |
| F11 P1 | draft_faces | done | B41 | Out/in, mid-plane neutral, cylinder, one face, propagation tangent/outer/inner/all exposed and verified by exact volumes (B41). Parting-line and step drafts are separate features (not exposed). |
| F12 P1 | helix / variable_helix | partial | B5 | Other variable-pitch modes, region editing, direction/taper geometry, failure cleanup. |
| F13 P1 | combine | untouched | — | Disconnected results, multiple tools, invalid body selection. |
| F14 P1 | mirror | done | B41 | Feature mirror with and without geometry pattern, floating copies refused with the native reason; body mirror merge / separate / knit (B41). Scope options not exposed. |
| F15 P0 | linear_pattern | done | B2, B35 | reverse/reverse2, geometry, (i, j) skip with range and readback (B35). Not exposed: up to reference (feature data stored, geometry unchanged), vary instance (P2). |
| F16 P0 | circular_pattern | done | B5, B35 | Reverse, second direction equal/incremental (seed counted consistently), symmetric, skip range (B35). Not exposed: vary instance (P2). |

### U — surfaces

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| U01 P0 | surface_extrude | done | B2, B34, B40 | Extrude's end conditions, draft, negative start offset, cap ends (B34); face input with DeleteOriginalFace/KnitResult, custom direction (B40). |
| U02 P1 | surface_revolve | partial | B2 | Further direction/end modes. |
| U03 P1 | surface_sweep | partial | B16, B54 | Orientation as for sweep (B54). End matching, tangent-to-faces alignment, circular profile reverse/bidirectional, scope. |
| U04 P1 | surface_loft | partial | B2, B54 | Tangent to faces from model edges (B54). Weights, curvature ends and guide influence: a surface loft has no feature data (GetDefinition None), so they cannot be set. Direction-vector ends. |
| U05 P0 | fill_surface | done | B4, B36 | Per-edge contact/tangent, constraint sketches, merge and solid (B36). Curvature refused (native G2 unreliable; see U05 follow-up). Not exposed: optimize verified only to create (P2). |
| U06 P1 | planar_surface | untouched | — | Independent edges, disconnected contours, noncoplanar rejection. |
| U07 P1 | surface_offset | untouched | — | Surface feature selection, curved/multiple faces, failures, zero offset. |
| U08 P1 | surface_extend | partial | B15 | Nonplanar target surface, multiple edges, other curved extensions. |
| U09 P0 | surface_trim | done | B39 | Views, occlusion, edge-on and off-sheet picks, remove flag, repeated trims (B39). Split flags kept fixed (no effect found). |
| U10 P1 | surface_untrim | untouched | — | face_edges all/external, connect/extend, distance, merge=False, trim_opposite. |
| U11 P0 | ruled_surface | done | B6, B36 | Tangent/normal/sweep; tapered and perpendicular to a reference with angle and flip (B36). Not exposed: connect surfaces (no geometric effect found), sweep by reference (P2). |
| U12 P1 | knit | done | B41 | Gap filters on (solid/merge/tolerance were ignored), solid from a closed box, open box refused, gap vs tolerance, coplanar merge (B41). |
| U13 P0 | thicken | done | B18, B34, B40 | Fill volume, curved sheet all directions, scoped boss (B34); FaceIndex only picks among several selected sheets (the rest are removed): several sheets refused (B40). |
| U14 P0 | surface_cut | done | B2, B34, B40 | Curved tool with two pieces, reversed side (B34); square-wave tool, five strips alternating sides (B40). Native keep_piece ignored, refused. |

### D — reference, direct editing, sheet metal

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| D01 P1 | offset_plane / reference_plane | done | B41 | Offset sign, distance/angle/tangent flips, three points, parallel through point, perpendicular at vertex, mid-plane; constraint names (B41). |
| D02 P1 | reference_axis | partial | B6 | Regression automation, additional axis references. |
| D03 P1 | reference_points | partial | B6 | Other face/edge configurations, midpoint via along_curve. |
| D04 P1 | coordinate_system | partial | B6 | More reference combinations, rotated axes, flips. |
| D05 P1 | move_copy_body | partial | B11 | Reference-driven translation/rotation, other native versions. |
| D06 P1 | delete_bodies | partial | B11 | Other multibody cases. |
| D07 P1 | scale | partial | B11 | Rotated/nonuniform, multibody, centroid combinations. |
| D08 P1 | offset_faces / move_faces | partial | B6 | Multiple/curved faces, reference-driven end conditions, alternate protocols. |
| D09 P1 | delete_faces | partial | B3 | Complex curved/multiple faces. |
| D10 P0 | base_flange | done | B18, B37 | Flat-pattern lengths of K-factor, allowance, deduction, sides; open symmetric + reverse (B37). Reliefs do not apply to a lone base flange (no corners); the B3 1800 mm3 run never recurred. |
| D13 P1 | edge/miter flange, hem, sketched/lofted bend, convert, break corner, flatten, flat-pattern DXF | done | B44 | Double hem (native call returns None), hem reverse (no effect), tab and slot not wrapped (jog, closed corner, gusset: B52); multi-edge edge flanges measure from the inner sharp only. |
| D11 P1 | suppress | partial | B5 | Invalid config names, dependent graphs. |
| D12 P0 | modify_feature | done | B10, B37 | Refused commits, fillet/shell/pattern data, all-configuration scope, component context (B37). |

### G — temporary geometry and topology

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| G01 P1 | box, cylinder, cone | partial | B7 | Arbitrary axes, zero-height cylinder, invalid input. |
| G02 P1 | line, arc, ellipse | untouched | — | Arbitrary axes, major/minor arc direction, ellipse orientation, closed bounds. |
| G03 P1 | analytic surfaces | untouched | — | Nondefault origin/axes, radius/semi-angle geometry, degenerate input, normal orientation. |
| G04 P1 | bspline_curve / bspline_surface | partial | B4 | Both-direction periodic, custom knots, higher degree, curvature continuity. |
| G05 P1 | sheet_from_surface, offset_surface | partial | B7, B55 | Holes in trimmed sheets done (B55: holes run the same way as the outer loop). Curved trim with holes, tolerance degeneracies. |
| G06 P1 | extruded_body, thickened_body, wire_body | partial | B8, B55 | Temporary loft and sweep bodies done (B55). Multi-curve wire done (B57, E1: dispatch array; open/closed paths, edges, merge; branches and gaps refused). Disconnected/curved shells open. |
| G07 P1 | planar_body / polyhedron / insert_body | partial | B7, B55 | Hole protocol known (B55, trimmed_sheet). Curved trim, tolerance degeneracies. |
| G08 P1 | boolean, transforms | partial | B8 | Containment, near-tangency, curved bodies. |
| G09 P1 | interference | partial | B8 | Containment, near-tangency, face ownership; coincident flag does not report touching as interference. |
| G10 P0 | project_curve | done | B7, B39 | Closed sources, missed and grazing rays in both modes, native result checked (B39). By design: a sampled (not certified) bound; underlying surfaces, not faces (clip with contains_point). |
| G11 P1 | curve evaluation | partial | B12 | High-order rational/periodic, degenerate parameters. |
| G12 P0 | edge_length / closest_point | done | B18, B39 | Curved trimmed face vs surface, invalid points refused (B39). |
| G13 P1 | surface_point, surface_normal | partial | B12 | Freeform/singular parameterisations, transformed faces, tolerance cases. |
| G14 P0 | surface/curve intersections | done | B12, B39 | Multiple curved branches, tangent contact, coincident curve refused (B39). Native failure path not provoked (raises FeatureError by contract). |
| G15 P1 | contains_point, edge/face intersections | partial | B12 | Transient topology references; grazing/touching, assemblies, sheet/wire cases. |
| G16 P1 | Tracker | untouched | — | Named definition lifecycle, no-arg app, repeated definitions, all topology kinds. |
| G17 P1 | PersistentReference / safe_entity / selection_scope | untouched | — | Deleted/ambiguous IDs, topology changes, nested scopes, restoration after exception. |

### M / A — model, assembly, drawing

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| M01 P1 | faces/edges queries, Vec, Planes | untouched | — | Multibody, assembly transformed entities, empty/invalid query, partial selection. |
| M02 P1 | bodies/features/title/path/type checks | partial | B9 | Wire/all body types, nested assembly traversal. |
| M03 P1 | mass | partial | B9 | Selected-body scope clears its temporary selection on exit; raw SelectedItems=None crashes natively (R7 follow-up). Historical enumeration crash remains unresolved. |
| M04 P1 | dims/globals/rebuild/batch | partial | B10, B54 | Inactive-config read without activation done (B54; a native false 0 is checked by activation). Suppressed dimensions, failed rebuild, invalid values, equation rollback, scoped Add3 (returned -1, not exposed). |
| M05 P2 | props | partial | B17 | Locale date format, IPS units, Host result rendering handled in tests. Left: suppressed/missing links, save/reopen, cut-list scope. |
| M06 P1 | new/open/activate/close, units, material, delete_features | done | B42, B59 | Material names found in the one database that lists them (B59). Left: per-body material (IBody2.SetMaterialProperty returned 1 and changed nothing in a first probe), assembly component materials, custom material databases. |
| M07 P1 | configurations: derived, info, rename, description/comment/BOM part number, parameters; design tables | done | B48 | Linked (external) design tables, InsertFamilyTableOpen (returned False for every file tried), deleting table rows, configuration-specific properties beyond $PRP. Display states: row X02. |
| F17 P1 | curve / sketch / table / fill patterns | partial | B51, R2, B55 | Circular, polygon and perforated fill layouts done (B55). Instance count per loop and seed cuts (circle, square, diamond, polygon; size and rotation) done 2026-12-15 by making the pattern and then ModifyDefinition (native calls ignore them; root cause traced 2026-12-15, see debug/g10/F17_FILL_PATTERN.md: slduiu auModelDoc_c::iApiFeatureAreaPattern, reached by both FeatureFillPattern and CreateFeature, never copies the spacing type, seed-cut flag or seed sizes into its new dialog data; the native spacing flag is also the inverse of swPatternLayoutSpacingType_e, 0 = instances per loop; fill_pattern(count=, seed_cut=, seed_rotation=) uses it; perforated has no count; a polygon seed's sides are the layout's sides (one field); CreateSeedCutPolygonSides and InnerRadius setters do not work; the earlier CreateDefinition crash was the rt41 Com.__setattr__ reading get_FeaturesToPatternType on a null sub-object); non-face boundaries; curve second direction, skip lists, vary sketch. |
| W01 P1 | weldments: structural members, trim, end caps, gussets, cut list, cosmetic/solid weld beads | partial | B50, E6 | Cosmetic edge/path modes; solid intermittent/staggered, penetration, two-sided, tangent propagation and geometry-admissibility boundaries; custom profiles, sub-weld folders, end-cap chamfer and inward caps, polygon gussets. |
| A01 P1 | components / mates / bom / interference | partial | B9, B23, B25, B26, B54, B64 | Nested tree, lightweight/resolved/suppressed state, virtual components done (B54); neighbours / contact facts (B25, B26); remove, replace, hide (B64, row X01). Interference bodies not returned; lightweight is per referenced file and does not take while that file is open in a window; editing file-based components in place. |
| A02 P1 | add_component / add_components | partial | B9, B31, B59, B62, B64 | `anchor="origin"` (B59), batch insert with rotations, fixed, per-item configuration and box-centre anchor (B62, B64). The assembly is active again after insertion (B31). Left: constrained transforms, SmartMates on insertion. |
| A03 P1 | mate / drive | partial | B11, B24, B31, B43 | Limits and LockRotation are held by the mate solver under `drive` (B31). Gear (B24), screw and rack-pinion (B31), width, slot, symmetric, hinge, linear coupler, universal joint, profile center, lock (B43) done. Cam: CreateMate and AddMate5 crash SOLIDWORKS (B43); path: no CreateMateData; hinge angle limits not exposed. drive tries the supplementary angle where IMeasure folds plane angles to 0..90 deg (B59). Motion studies: A08 (B45). |
| A07 P1 | component patterns / mirror components | done | B43 | Curve-driven and chain patterns, opposite-hand mirrors (new files). |
| A08 P1 | motion study: motors, gravity, forces/torques, springs, calculate, poses, end state, mate loads, results per step | done | B45, B46, B47 | Dampers, contact, step / harmonic / expression forces, AVI export. |
| A04 P2 | create_drawing / add_view | partial | B10, B28, B54, B58 | Templates by name and drawing units (B28); first-angle layout verified; break, crop and broken-out section views (B54); scale ratios such as 2:3 and (1, 1.5) (B58). Alternate-position and relative views, non-circular crop/broken-out profiles, format templates. |
| A05 P2 | sheets / views | partial | B9 | View configuration change and sheet-format template untested. |
| A06 P1 | save / export | partial | B9, B54, B59, B61, B66 | STEP AP203/214 and STL binary/units/quality options, native warnings reported (B54); images of a background document, without references, fitted (B59, B61); save(references=True) (B66). Page identity beyond count; STEP AP242 (setting accepted, file still AP203); IGES/Parasolid/DXF options. |

### N, H, E, I, X — added after rt20 (drawings, holes, diagnostics, delivery)

| ID | API | Status | Last | Remaining |
| --- | --- | --- | --- | --- |
| N01 | section / detail views, BOM table, balloons, notes, dimensions, centre marks | partial | B28, B56, B58 | Excluded components in sections, auto hatching, balloons in columns without crossings, own numbers as note balloons. Left: GB single-line metal hatch (per-component hatch not settable), BOM balloons with custom text (number kept natively), simplified gears. |
| N02 | angular/chamfer dimensions, tolerances, surface finish, datums, geometric tolerances, tables, revisions, hole tables, projected/auxiliary views, frame, view arrows | partial | B49, B56, B60 | Frame and view arrows on scaled sheets (B60). Left: weld symbols, general/bend tables, sheet-format templates. |
| N03 | view_edges, axis_line, to_sheet | done | B28, B61 | Section-view component copies (B61); native centre-line dimensions on scaled sheets stay wrong (axis_line instead). |
| H01 | Hole Wizard tap / clearance / cbore / csink, cosmetic threads | done | B29 | Slots per type documented; pipe taps, slots, legacy holes not wrapped. |
| H02 | Toolbox standard parts from the database | partial | B29 | No sizing API natively: parts are configured from the database tables. Left: standards other than the GB sets used. |
| E01 | FeatureError with native reasons, zero-thickness contact, What's Wrong (`problems`) | done | B30 | Warnings of features that rebuild with a message but no error. |
| A09 | design checks: neighbours, fits, held/captured/free, end play (`swpy.analysis`) | partial | B25, B26, B27 | Judgement on declared intent with thresholds; clearance verification returns nothing natively for some inputs. |
| I01 | import_file (STEP/IGES/Parasolid...), structure, units, healing, check_bodies, save_imported (conflicts) | done | B62, B63, B66 | ImportDiagnosis crashes SOLIDWORKS (not wrapped); healing not seen on a defective file. |
| I02 | pack_and_go, rename_component_file | partial | B66 | Drawings packed with their models; renaming updates only the open assembly (no Where Used); files under %TEMP% left out natively (raises). |
| X01 | remove / replace / hide / show components | done | B64 | Replacing by a configuration chosen manually across differently named configurations. |
| X02 | display states: list, activate, add, rename, delete; visibility per state | done | B64 | Display states of configurations other than the active one. |
| X03 | colour, transparency, appearances (library .p2m), removal, per display state | done | B59, B62, B63, B65 | Decals; texture mapping / scale of appearances; other configurations' display states. |

### Separate capabilities (section 8) and documentation

| Capability | Status | Remaining |
| --- | --- | --- |
| Equation-driven sketch curves | partial (S02, B16) | Expression variants, editing, units. |
| Ray intersections, solid containment | partial (B12) | Certified classifier, degeneracies, nonmanifold/curved cases. |
| Simple hole | partial (B13) | Hole Wizard with countersink / counterbore / tap, several positions, cosmetic threads moved to row H01 (B29). Left for simple_hole: scope, other face orientations. |
| Split body | partial (B14) | Multiple/nonplanar cutters, multibody, missed cutter, save/consume variants. |
| Split line | partial (B15) | Silhouette/intersection variants, curved targets, failed/multiple profiles. |
| Boundary Surface | partial (C02, B53) | Tangency, closed, edge chains (not applied or refused natively), more than one segment curve (native crash). |
| Parametric projected curve | partial (C03, B57) | Current edges read via persistent seeds; see the C03 row. |
| Conics, freeform surface, arbitrary trim loops, modeler sweep/loft/knit, face replacement, other fill pattern modes, mold tools | partial (B55) | Conic, replace face, freeform centre pull, circular/polygon/perforated fill, mold parting line to tooling split, trimmed sheets with holes, temporary loft/sweep done. Freeform off-centre points and fill instance count / seed cuts done 2026-12-15 (both dropped or misread natively, worked around). Left: interlock void (native), draft/undercut analysis. |
| Advanced assembly mates/patterns (B43; interference B23), drawing annotation/BOM (B28, B49), sheet metal (B44, B52) | partial | See rows A03, A07, N01-N03, D13. |
| api-reference.md | done | Every public name documented; test_docs passes (22, 2026-12-06). |

## 1. Batch log (evidence)

Per-batch implementation and verification evidence, oldest first. The
current state of each item is summarised in Current status above.

### Batch 1 — rt21, 2026-12-04

The following deltas supersede the corresponding baseline entries below. The
remaining options in each row are still open; a checked mode is not a claim of
complete API coverage.

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C01, D10 | Closed profile base_flange(reverse=True) uses ReverseDirection; actual opposite bounds and rebuild pass. ReverseThickness changes the flag but not geometry, even after ModifyDefinition. K-factor .4, thickness 2 mm, bend radius 3 mm read back in native probe. | Open profile and other bend/relief settings; raw ReverseThickness behavior remains unresolved. |
| C04, G12 | edge_length uses curve.GetEndParams consistently with Edges._size; nonuniform interpolating spline length matches Simpson integration (51.375672406 vs 51.375672219 mm). | Probe did not reproduce a length error from the previous parameter domain; reversed/split/periodic edge cases still need regression. |
| C05 | _marked now required by extrude, cut, revolve, fillet, chamfer, sketch derived operations; shell checks count while allowing empty face list. Fillet([edge,None],...) rejected without adding feature. | Other failed selection combinations and selection cleanup. |
| C06 | merge=False rejected on cut-style revolve/sweep/loft/thin_extrude; thin cut invalid combination tested. translate without offset rejected. | Audit remaining mode-specific arguments, especially feature scopes and selected contours. |
| C07 | _check and _last_feature check native feature errors (warnings allowed). Native tapered/perpendicular ruled attempts returned feature with error 1 and no faces; not exposed. | Wrappers using other direct return paths, rebuild errors, exact warning semantics. |
| F01/F02 | New depth2, end="vertex", direction, start, start_offset, bodies. Verified independent boss depths, positive offset and plane start, vertex termination, inclined axis, explicit cut body scope. | Cut-specific direction/start/depth2/vertex combinations, boss scope, negative start offset, remaining end types and assembly options. |
| F03 | Explicit external axis verified by half-revolution volume. | Thin and advanced end conditions, external-axis cut variants. |
| F07 | Per-edge constant radii and propagate toggle; R1/R2 cylinder radii verified. | Along-edge variable radius, conic, face/full-round. |
| F10 | wall="two_side", thickness2, actual asymmetric bounds and volume. | Other termination, cap, bend, draft and scope modes; thin cut two-side regression. |
| F15/F16 | Two-direction grid, second-direction seed-only, incremental circular angle verified. | reverse2, geometry pattern variants, skip, second circular direction, offsets and vary. |
| U01 | Independent surface depths plus positive offset start verified. | Direction, start reference, negative offset and advanced end/draft/cap modes. |
| U05 | Explicit contact/tangent/curvature via InsertFillSurface2; planar circular hole, area/rebuild verified for each. Per-edge continuity/faces/constraints/optimize/merge/solid options exposed but not yet regression-tested. | Nonplanar G1/G2 continuity, per-edge controls and other explicit options. |
| U13 | All three thickening directions verified; direction 2 gives the supplied thickness on each side. | Scope, fill volume, cut thickening, curved faces. |
| C16 | rt21: 21/21 new targeted test cases passed; first 28 historical tests of the 207-item combined suite passed before intentional stop to prioritize new tests. | Full combined suite not completed. |

Batch 1 used rt21. Test results are specific to SOLIDWORKS 2026 SP4.1.
No known crashing Boundary selection combination was repeated in this batch.

### Batch 2 — rt22/rt23, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C10/G14 | Finite untrimmed B-spline accepted using its native parameter bounds; intersected quadratic spline at t=.5. Full circle with coincident endpoints returns two distinct plane hits. | Periodic spline and additional tangent/multiple-hit cases. |
| C11/G14 | Parallel and coincident planes return native success with empty curves. False now raises instead of masquerading as a successful empty query. | Native failure reproduction and curved/coincident area cases. |
| C12/D12 | Callback abort after modifying depth restores selection access, original volume and subsequent edit work. | Failed commit, other FeatureData types, assembly context. |
| C07/U01 | Surface extrusion now checks feature error status. | Remaining direct return paths and warning semantics. |
| F02 | end="through_next" verified on a through hole. | Multilayer next-boundary and remaining end conditions. |
| F03 | Centered thin revolve verified on open line around centerline; R9..11 mm and volume 800*pi mm3. | Two-side, one-side, thin cut and more end conditions. |
| F04 | Thin sweep of circular profile on straight path, centered thickness verified. | Other wall modes, thin cut, path/end alignment and guide/twist combinations. |
| F05/U04 | Normal-to-profile end tangency for solid and surface loft; default tangent weights on boss produce positive solid volume. Native direction flags False/False yielded zero solid volume, True/True succeeded. | Nondefault weights, one-end/cut combinations, curvature/vector/guide constraints. |
| F15/F16 | Native SkippedItemArray update tested for linear pattern; circular opposite direction with independent angle/increment tested, five holes. | Circular skip, reverse2, equal spacing in second direction, index range/invalid inputs, variation. |
| U02 | External axis, two independent angles; area verified. | Further direction/end modes. |
| U08 | Linear extension to a selected point, sheet area verified. | Up-to-surface, nonlinear and curved geometry. |
| U13 | Cut thicken, removed volume verified. Body scope option exposed using mark 8 but not separately tested. | Scoped cut/boss, fill volume and curved cases. |
| U14 | Scoped surface cut on two disjoint bodies, retained volumes 2000/4000 mm3. | keep_piece and curved/multiple-region cases. |
| F07 | Tried variable-radius native creation with edge mark 1 and endpoint controls mark 256, and edge alone; returned None. | Still blocked: no along-edge variable-radius wrapper. |
| C16 | rt22: 11/11 new cases. rt23: 3/3 additional cases, original curve intersection and four affected older cases passed; sweep/loft group 5/5 including normal-end loft. | Full historical suite pending; no claim that all previous cases reran on rt23. |

Final installed runtime rt23 differs from rt22 only in geometry.py. No Boundary
crash repro or vendor binary modification attempted in this batch.

### Batch 3 — rt24, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F07 | face_fillet uses ISimpleFilletFeatureData2 Initialize(2/3) and explicit face sets. R2 face fillet and full-round with middle face verified by analytical volume and rebuild. | Curvature/conic/asymmetric/partial fillets; along-edge variable radius still returns None even with coordinate EDGE/VERTEX picks (marks 1/256) succeeding. |
| S13 | All four slot creation types exposed; center, center-arc, three-point arc and clockwise 270-degree arc verified by extruded volume. | FullLength native flag did not change the centre-to-centre geometry in probe; not exposed. Dimension=True and other planes need tests. |
| D09 | Delete, patch and fill modes exposed. Cylindrical hole patched to original block; planar top deleted and filled back to a six-face solid. | Complex curved/multiple face cases. |
| D10 | Open L-profile with depth=40 mm produced bent sheet and expected bounds; explicit direct allowance and deduction read back on closed planar flange. | Actual flat-pattern effects of allowance/deduction, open profile direction/thickness and relief controls. One combined run gave 1800 instead of 2400 mm3 for closed flange allowance despite correct allowance readback. Five individual probes and repeated 7-case group passed; enhanced thickness, body bounds and body mass assertions. Cause not established, stability gap remains. |
| F04/U03 | keep_normal selects native mode 1 (or 9 with twist); inclined-path solid sweep tested with rectangular profile, mode readback, volume and bounds. | Surface sweep, twist/guide and cut combinations, end matching. |
| C16 | rt24 new cases 12/12 initially passed, combined existing/new group 6/7 then 7/7 with additional assertions. | Intermittent flange discrepancy above; complete historical suite pending. |

Batch 3 used rt24. No native binary changes or new runtime management layer.

### Batch 4 — rt25/rt26, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C13 | Sketch and Sketch3D restore prior AddToDB/DisplayWhenAdded on exit; nested sketch contexts rejected before changing active sketch. Exception path tests passed for both. | Point bookkeeping and failure during initial sketch creation. |
| S08 | driven=True sets native DrivenState=1 and retains measured dimension; incompatible value rejected. Horizontal line tested. | Driven dimensions on already fully constrained geometry, angular and configuration-specific dimensions. |
| S11 | trim_picks exposes Corner, Outside, Inside using native coordinate selection. Actual retained line lengths checked. | TwoEntities, EntityPoint, Entities, curved/non-front-plane examples; closest-trim fallback C09. |
| G04 | Native periodic knot generation and flags; quadratic rational/nonrational periodic curves and separate U/V periodic surfaces. Seam position and first derivative verified. | Both directions periodic, custom knots, higher-degree and curvature continuity cases. |
| D07 | Coordinate-system scaling via InsertScale type 2; off-origin reference, bounding box and volume verified. | Rotated/nonuniform combinations, multibody and centroid cases. |
| F12 | Constant pitch, height/revolutions, height/pitch and planar spiral definition modes. Native pitch/height/revolutions readback tested. | Variable pitch and detailed spiral geometry/taper/direction combinations. |
| U05 | Fixed scalar curvature control silently ignored by InsertFillSurface2: scalar user input now expands to Int32 array, one per edge. Cylinder-rim tangent fill now produces B-spline, not flat cap; four sampled boundary points have distance <1e-6 m and absolute normal dot >.9999. | G2 probe produced same surface as G1; curvature equality not established. Per-edge mixed controls and constraint curves still pending. |
| D10 | Six flange cases reran successfully on rt26 including open profile and explicit allowance/deduction. | Prior transient volume discrepancy did not recur; root cause remains unknown. |
| C16 | rt25 14/14 new, 2 older helix/NURBS cases passed. rt26 1/1 new curved support fill and 3 existing planar fill tests, 6 flange tests passed. Total 197 build cases collected. | Complete historical regression pending. |

Final runtime rt26 differs from rt25 only in build.py's fill continuity fix/docstring.

### Batch 5 — rt27, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S11 | All seven native trim modes now exposed. TwoEntities uses ordered mark-0 picks, EntityPoint passes the selected coordinate, Entities uses mark-2 picks. Verified retained line lengths for each. | Curved, non-front-plane and ambiguous/failed picks; closest-trim fallback C09. |
| S14/C14 | fully_define items selection mark 1, separate H/V datum marks 6/8, all three dimension schemes and placement arguments. Default origin resolved by OriginProfileFeature and sketch point rather than English name. Subset leaves unrelated line unchanged; return remains whole-sketch constraint state. Independent external points and three schemes tested. | Mixed schemes, relation-only/dimension-only and non-English template regression; no claim every subset becomes fully constrained. |
| F12 | variable_helix creates native Height-and-Revolution variable pitch using initial pitch/diameter and cumulative (height,diameter,revolutions) regions. Three records read back including derived pitch 5/5/10 mm; rebuild passes. Native indices are one-based. Direct modes 0 and 2 did not commit in probes. | Other native variable-pitch modes, region editing, direction/taper geometry and failure cleanup. |
| D11 | Active/all/named configurations and dependent unsuppression. Named suppression verified by changing configurations and checking body presence; all-config resume and dependent cut recovery verified. | Invalid config names, additional dependent graphs. |
| U13 | Scoped cut thicken on two bodies with sheet circles inside each: volumes 4000-48*pi and 4000 mm3. | Scoped boss, fill-volume and curved cases. |
| F16 | Circular skipped instance via SkippedItemArray; three holes out of four, volume and index verified. | Other second-direction, variation and skip combinations. |
| U03 | Surface sweep keep_normal: inclined path with transverse line, native mode 1, area 300 mm2 and bounds verified. | Twist, guides and advanced alignment/matching combinations. |
| G10 | Curved projection probe: cylindrical surface radius 20 mm, quadratic input at X=30 mm, direction -X; output sampled at midpoint radius 19.682458 mm and negative-X branch. Endpoints lie on cylinder. Native output is not an exact on-surface curve in this case. | Establish approximation and branch semantics, tolerance controls or alternate native projection method before claiming curved projection coverage. |
| U11 | Repeated tapered/perpendicular attempts with coordinate vector returned native error 1 and no faces. | Still not exposed. |
| C16 | rt27 14/14 new tests and 5/5 affected older tests passed. Total 211 build test instances. | Full historical suite still pending. |

Batch 5 used rt27. No vendor binary modifications or runtime management layer.

### Batch 6 — rt28, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C03/G10 | Parametric projected_curve uses InsertProjectedSketch2, isometric view, face mark 0 followed by sketch mark 2. Planar and cylindrical RefCurve created, parents verified, nine sampled points on target surface. Parent depth changed 20->25 mm; saved/reopened disposable document contains projected curve at Z=25 mm. | Native GetFirstSegment/GetSegments can return None after ordinary rebuild despite count=1 and error=0. Reproduced with marks (face,sketch)=(0,0),(1,2),(0,2) and swapped order. Save/reopen restores readable segments; do NOT silently save/close user documents. AccessSelections on the rebuilt projection FeatureData caused process exit; avoid this path pending native investigation. No evidence yet that every rebuild loses actual geometry. Bidirectional/multiple faces and robust in-session retrieval remain open. |
| G10 | project_point wraps ISurface.GetProjectedPointOn with native MathPoint/MathVector. Cylinder R20, source (30,5,10) mm, -X hits (sqrt(375),5,10) mm; +X has no forward hit. | Temporary ProjectCurveOnSurface still has curved-surface approximation/branch issue. Swept-surface intersection yielded full closed unbounded-support intersection rather than finite projected segment; finite trimming/branch algorithm not established. |
| D02 | Live probes for axis from two points, linear edge, cylindrical face with auto_size=False; native axis endpoints verified. | Regression automation and additional axis references. |
| D03/C07 | edge_center is native circular-edge centre, not general midpoint. Detect [None] result and check each returned feature status. Face centre, circle centre, point projection, line-plane intersection and invalid straight edge all tested. | Other face/edge configurations and midpoint via along_curve on edge need independent cases. |
| D04 | Associative coordinate system from origin sketch point and two line references, explicit dispatch arrays, transform/rebuild verified. | More reference combinations, rotated axes and reference flips. |
| D08 | move_faces supports native triad translation/rotation. Translation of top face +5 mm and rotation about its original centre by 0.1 rad verified via volume and bounds. Rotation array is XYZ origin followed by XYZ angles (not axis vector). | Multiple/curved faces, reference-driven end conditions and alternate translation/rotation protocols. |
| U11 | Tapered/perpendicular native zero-based types 2/3 tried with selected axis rather than coordinate input, both error 1 and no faces. | Still blocked; selection/direction protocol or alternative feature data needs investigation. Do not confuse InsertRuledSurfaceFromEdge2 zero-based Type with IRuledSurfaceFeatureData.Type enum (1..5). |
| C16 | rt28: 11/11 new test instances passed after adjusting projection regression to verify persisted geometry. Initial immediate segment-access assertion failed, one native process exit during rebuilt projection AccessSelections investigation. SW restarted and no user docs involved. Total 222 build test instances. | Full historical regression pending. In-session projection retrieval and native crash remain explicit blockers, not passing tests. |

Final runtime rt28. No vendor binary modifications. Projection save/reopen is
only performed on disposable regression/probe documents.

### Batch 7 — rt29, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| G10 | project_curve(tolerance=...,max_depth=...) uses directed native point hits, adaptive cubic Bezier spans and native B-spline assembly. R20 cylinder case: 201 independent analytic samples, max positional error 1.4206e-7 m at tolerance 1e-6 m and 7.8349e-9 m at tolerance 1e-8 m; correct near-side branch and radial errors checked, source unchanged. Missed rays and exhausted budget raise. | Sampled criterion, not certified global bound; span joins need not be C1/G2. More general surfaces, grazing rays, disconnected branches, closed/periodic curves, finite-face clipping. Default retains native approximate behavior for compatibility. |
| C03 | Reproduced post-rebuild RefCurve segment retrieval failure. Reacquiring feature by name and selecting feature do not restore access. | Native access-state root cause unresolved; did not repeat crashing AccessSelections path. |
| G05/G07 | trimmed_sheet wraps CreateTrimmedSheet5 for a single ordered closed boundary loop; planar 20x30 mm rectangle and cylindrical quarter patch R20/H30 verified areas 600 and 300*pi mm2. | Multiple loops/hole separator protocol returned None in probe; not exposed. Curved trim and tolerance degeneracies. |
| G06 | knit_sheets wraps CreateBodiesFromSheets2 option 1 on copies; two adjacent sheets knit into one two-face sheet, six box face sheets into one closed six-face SHEET (not solid), areas and original sheets checked. All temporary thickening directions 0/1/2 verified by volume and bounds; 2 gives thickness on each side. | Solid conversion, disconnected sheets, multi-curve wire (native curve array probes returned None or DivideByZeroException; no wrapper), sweep/loft. |
| G01 | Box/cylinder/expanding frustum along X axis at nonzero base centre: analytical volumes and bounds verified. | Arbitrary axes, zero-height cylinder and invalid input cases. |
| C16 | rt29 13/13 new instances, 2/2 older projection instances passed; 235 build cases collected. | Full historical regression pending. |

Final runtime rt29; no native process exit in this batch.

### Batch 8 — rt30, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| G06 | knit_sheets mode sheet/solid/either maps to native 1/0/2. Closed six-face box shell produces solid with options 0 and 2, volume 24000 mm3; open planar sheet rejects solid mode and succeeds in either mode. Inputs unchanged. Finite untrimmed B-spline wire creation accepts native finite bounds, analytical arc length verified. | Disconnected/curved shell cases, multiple-curve wire and temporary sweep/loft. |
| G08/G09 | Disjoint, face-touching and identical boxes: all three Boolean operations return expected counts and volumes, including successful empty results, originals unchanged. Interference with coincident=False/True returns false for disjoint/face-touching and true for identical boxes. | Containment, near-tangency, curved bodies, interference face ownership; coincident flag alone does not report touching as volumetric interference. |
| M04 | Model.batch restores previous tree/graphics flags instead of forcing True. Nested exception path tested with both original flags disabled. | Rebuild failure handling, dimension/equation configuration scope. |
| A02 | Correct existing configuration insertion protocol: AddComponent5 ConfigOption=0, UseConfigForPartReferences=bool(config); 1/2 are new-config modes. Validate named config before insertion, close only opened source doc in finally. Tested source already open and initially closed; original config has solid, Alt has suppressed solid, no extra configurations created, unknown config rejected without component insertion. | Original active-document restoration, rotation/transform, assembly references and new-config modes (not exposed). |
| C12 | Probe modifying a previously obtained extrusion FeatureData after configuration switch returned AccessSelections=False; no crash. Used suppression to distinguish configuration geometry for A02 tests. | Reacquisition/context of feature data across configuration changes still requires investigation. |
| C16 | rt30 10/10 distinct new targeted instances passed (9 initial, plus both open/closed source configurations retested). 245 build cases collected. | Complete combined historical regression pending. |

Final runtime rt30. No vendor binary changes or process crashes in this batch.

### Batch 9 — rt31/rt32, 2026-12-04

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| M03 | mass_properties uses IMassProperty2, explicit SI units, Recalculate, selected native body array, hidden inclusion, coordinate-system transform and accuracy. Two-body volume 16000 mm3, scoped 12000 mm3, visible 4000 mm3; area, centre and mass/density consistency verified. Legacy mass retained. | Old IMassProperty.AddBodies gave inconsistent zero volume/area and infinite density. New API selection interaction: one process exit in selected-body probe before/while obtaining or clearing SelectedItems, another after successful calculations during later body enumeration on rt31. Exact native fault unresolved. rt32 requires empty selection, avoids suspended-list protocol and uses fresh body references. Assembly all-body volume tested; scoped components, surfaces, material and override options pending. |
| M02 | Part bodies(include_hidden=True) enumerates hidden as well as visible bodies, counts 2 vs 1 verified. | Assembly hidden semantics unchanged; wire/all body types and nested assembly traversal pending. |
| A01 | Computed BOM now excludes ExcludeFromBOM occurrences by default, include_excluded=True restores them. Two occurrences tested; assembly mass unaffected by BOM exclusion. | Nested and lightweight/virtual component behavior; not native drawing BOM. |
| A02 | transform_component uses SetTransformAndSolve2, rejects fixed/suppressed components, returns actual absolute assembly transform. Free occurrence rotated 90 degrees about Z and translated; transform retained after rebuild. AddComponent5 at parameter is placement, not guaranteed component origin. | Constrained transforms, first fixed occurrence handling and active-document restoration. |
| A04/A05 | add_sheet custom size, scale and first-angle setting via NewSheet3; activate_sheet; add_view scale/config options. Two sheets, 300x200 mm second sheet, named front views, 2x view outline and active-sheet traversal verified. | View configuration change and sheet-format template exposed but not regression-tested; first-angle standard views and derived views pending. |
| A06 | PDF export explicit sheet names, all/current/specified selection. Native SetSheets modes 1/2 with None return False despite exporting correctly; mode 3 with explicit names returns True. Verified actual page counts 2/1/1. | Selected-page identity beyond page count, other export formats/options and warnings. |
| C16 | rt32 3/3 new comprehensive tests passed in two groups. rt31 initial mass test numerical assertions passed but later native process exit interrupted suite; independent rerun assembly passed, PDF rejected false SetSheets status until corrected. 248 build cases collected. | Full combined regression pending; do not equate guarded mass property tests with native crash resolution. |

Final runtime rt32. Two native process exits during disposable mass property
experiments/regression, application recovered. No user document affected.

### Batch 10 — rt33/rt34/rt35

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| M04 | Configuration create/query/activate/delete-inactive; explicit Dims.set active/all/named scope and Dims.get_values. Named write gives depths 10/20 mm and volumes 6000/12000 mm3. All-config write gives 30 mm in both. Same-config ShowConfiguration2 returns false, so activation is idempotent. Native GetSystemValue3 returned false zero for inactive configurations after all-config write; switching and reading SystemValue gives correct values. Multi-config read now explicitly activates each and restores original. | Switches invalidate prior geometry proxies; inactive read without activation remains unresolved. Suppressed dimensions, failed rebuild and invalid values need further coverage. |
| M04 | Globals literal unit fix: native EquationMgr.get_Value reports document units (20mm -> 0.78740157 in inch template); parse explicit numeric literal and convert its own unit. Existing global set with named/all scope verified 20/30 mm then 40/40 mm. Ordinary assignment remains compatible. | Complex expression values retain native evaluated units; scoped creation via Add3 returned -1 for current/named modes in probes, not exposed. Equation failure/rollback and all expression/unit variants pending. |
| C12/D12 | Saved feature name before configuration switch: old proxy can return RPC_E_DISCONNECTED even on Name. Reacquiring by name allowed edit/rebuild; modify_feature now accepts a name. Actual volume verified after edit. | Name identifies current feature only; topology references must still be reacquired. Does not change native FeatureData configuration scope (probe depth edit affected both configs); projection AccessSelections crash not retried. |
| A04 | Drawing named configuration tested: same part with 10 mm/40 mm depth gives right-view outline width difference 30 mm at scale 1. | Other drawing view variants and format templates pending. |
| C16 | rt35: three new comprehensive cases passed; five existing model dimension/global/equation/batch cases passed. 251 build instances collected. rt33/34 identified and corrected same-config activation and inactive dimension read issues. | Full historical suite remains pending. |

Final runtime rt35. No native process exits observed in Batch 10.

### Batch 11 — rt36

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D05 | Corrected native InsertMoveCopyBody2 rotation mapping: RotAngleX/Z arguments are reversed relative to actual model axes on SW 2026 SP4.1, confirmed by FeatureData TransformX/Y/Z and geometric bounds. Wrapper passes reversed angles; actual order is Z,Y,X. Three axis rotations and composite rotation/copy about offset origin verified against all vertices, volume and rebuild. Native combined nonzero translation/rotation silently ignored translation, so wrapper rejects combination; use separate features. | Reference-driven translation/rotation and other native versions. |
| D06/D07 | Keep-body mode on two solids retains only selected 12000 mm3 body; subsequent nonuniform centroid scale (2,3,4) yields 288000 mm3 and correct bounds. | Other multibody and rotated coordinate-system scaling combinations. |
| A03 | Four existing mate types (distance, angle, parallel, perpendicular) validated by relative occurrence transforms and rebuild. Added positioning_only, limits=(lower,upper) for distance/angle, lock_rotation for concentric. Positioning-only distance moves component 30 mm with no persistent mate; native success returns None. Limit-distance and limit-planar-angle feature types, initial placement and min/max values verified. | Limit movement over range not proven: SetTransformAndSolve2 held the nominal distance. LockRotation flag and coaxial geometry verified but both SetTransformAndSolve2 and DragOperator permitted 90-degree axial rotation despite flag True and no feature error. Do not claim mechanical locking. Tangent, gear, width and other advanced mates still pending. |
| C16 | rt36: 13 distinct new cases passed after correcting native limit-angle type name and retaining lock enforcement as an explicit unresolved issue. Three affected older direct-edit/coordinate-scale/component-transform tests passed. 264 build instances collected. | Full historical suite remains pending. |

No native process exit in Batch 11; no vendor binaries modified.

### Batch 12 — rt37

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| G11 | Quadratic spline derivatives through order 3, arbitrary parameter .3, analytical curvature and zero-speed tangent/curvature rejection verified. | Other high-order rational/periodic and degenerate parameters. |
| G13 | surface_derivatives uses native V-major/U-minor rectangular partial derivative array; surface_curvatures computes signed principal curvatures from fundamental forms. Plane (0,0), R20 cylinder (-50,0), sphere (-50,-50) 1/m verified; mixed sphere partial checked. Sphere pole normal valid, singular curvature parameterization rejected. face_normal uses closest finite face UV and reverses when FaceInSurfaceSense=True; annular inner/outer normals verified. | Other freeform and singular parameterizations, additional transformed faces, tolerance cases. |
| G14/C10 | Bounded line-cylinder two-hit/tangent/miss cases verified, including curve parameter and UV reconstruction; periodic quadratic spline-plane four hits including seam without duplicated endpoint. | Curved surface-surface multiple branches, native failures and coincident curve overlap. |
| G15 / independent ray backlog | ray_intersections uses IModelDocExtension.RayIntersections with explicit dispatch bodies, double arrays and options NORMALS/ENTRY_EXIT plus optional TOPOLS. Parses nine doubles per hit; actual finite intersection coordinates, normals, distances, indices, topology ownership verified on single and multiple temporary solids. Rays from inside/outside and miss tested. Boundary probes returned multiple coincident edge/vertex hits with zero normals; retain native records. | Native topology references remain transient; grazing/touching/complex assemblies, sheet and wire cases not exhaustively tested. |
| Independent solid containment | classify_point first checks finite face boundary distance, then three non-axis-aligned native rays and consistent first unambiguous face entry/exit. Box inside/outside, edge/vertex/near-boundary and annular hole/solid interior verified. Contradictory or wholly ambiguous results raise. | Sampled directions are not a general certified classifier; degeneracy, disconnected/nonmanifold and complex curved cases need tests. |
| C16 | rt37 12/12 new cases and 4/4 older intersection/finite topology cases passed. 276 build instances collected. | Full combined historical regression still pending. |

Final runtime rt37. No native process exit during Batch 12.

### Batch 13 — rt38

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| Independent hole backlog | simple_hole wraps SimpleHole2 for planar face, exact XYZ selection with ISelectData and Face.Select4. Coordinate SelectByID2 produced screen-pick error (~28 um); direct select data gives exact cylinder axis within 1e-10 m test tolerance. Blind 10 mm and through 20 mm holes D6 at (3,4) mm verified volume, axis, radius and rebuild. Off-face location rejected. | Hole Wizard, countersink/counterbore, thread, multiple positions, scope and additional face orientations. |
| F09/C07 | Shell checks native error status and positive thickness. Outward open, inward closed, outward closed shell on 20x30x20 mm block verified volumes 5952/5344/7584 mm3 and bounds/rebuild. | Multi-thickness shell: CreateDefinition(8) returns None; editing existing shell with MultipleThicknessFaces and SetMultipleThicknessAtIndex(0,.003) gave thickness 0 and unexpected geometry. Not exposed. Need native index/selection contract. |
| F10 | Thin cut center wall on top face default direction and front-plane reverse verified 200 mm3 removed, rebuild passes. Thin boss forward/reverse bounds confirmed by probes. | Remaining wall modes and scoped/other end conditions. |
| F06/C07 | Rib now validates positive thickness and native feature error; existing rib regression passed. | Other rib modes. |
| F07 | CreateDefinition(swFmVarFillet=23) returned None despite selected edge; no new variable-radius wrapper. | Continue investigation of documented selection/FeatureFillet3 protocol; prior attempts returned None. |
| C16 | rt38 seven distinct new cases passed. Seven older distinct cases passed (rib, two thin extrude cases, and stateful plate creation/cut/fillet/shell). A broad test invocation exceeded Host deadline; later process check showed no pytest process. Isolated old test_shell failed because it depends on plate created by preceding tests; full prerequisite subset passed 4/4. 283 build cases collected. | Full historical suite still pending; preserve prerequisite order. |

Final runtime rt38. No native process exit during Batch 13.

### Batch 14 — rt39

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F09 | Multi-thickness shell creation solved using removed faces mark 1, alternate faces mark 2, ordered InsertFeatureShellAddThickness calls, then InsertFeatureShell. One and two alternate faces verified on 20x30x20 mm block: 4980/5520 mm3, native thicknesses 3/4 mm in probes and rebuild volume. Previous direct FeatureData editing and index-1 attempt yielded zero thickness; creation protocol is now verified. | Editing existing multi-thickness assignments, alternate thickness on closed/outward or curved shell, native failure recovery. |
| Independent split body | split_body wraps PreSplitBody2/PostSplitBody2 with equal-length dispatch arrays of preview bodies and MathPoint origins, empty String save paths, ConsumeCut=False. None origins failed; explicit zero MathPoints succeeded. Offset plane at Z7 mm splits block into volumes 4200/7800 mm3, plane edit to Z9 gives 5400/6600 mm3 after rebuild. No external files. | Multiple cutters, nonplanar cutter, multibody and missed cutter cases, save/consume variants and split line. |
| F10 | one_side/opposite/two_side blind thin bosses and cuts verified: boss bounds show Y[-2,0], [0,2], [-2,4] mm respectively, volumes 200/200/600 mm3; cuts remove same volumes, rebuild succeeds. | Scope, other end conditions and more complex sketches. |
| C16 | rt39 nine distinct new cases and four older stateful plate creation/cut/fillet/shell cases passed. 292 build instances collected. | Complete historical suite on a final common installation remains pending. |

Final runtime rt39. No native process exit during Batch 14.

### Batch 15 — rt40

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F07 | Variable radius creation solved for a single straight edge: mark 1 edge, mark 256 native POINTREF selected at midpoint, two endpoint radii in Radii, one midpoint radius in PointRadiusArray; options 7. Legacy FeatureFillet and FeatureFillet3 both produced VarFillet. Direct edge object selection and POINTREF coordinate verified, including selection count/type/position. R1/R3 endpoints and R2/R4 midpoint cases verified by cap face areas and diagonal ray intersection before/after rebuild. | Curved edges, multiple edges/control points, other transitions, asymmetric/conic/partial fillets, post-creation control editing. FeatureData GetFilletEdgeAtIndex(0) returned None in probe without selection access; not used for geometry verification. Coordinate POINTREF depends on view. |
| U08 | surface_extend(until_surface=...) uses native end condition 2, target mark 1. Planar extension to X20 mm yields area 900 mm2; cylindrical R20 extension to Z30 mm yields 1200*pi mm2, both bounds and rebuild verified. Positive finite distance and exclusive end modes checked. | Nonplanar target surface, multiple edges and other curved extensions. |
| Independent split line | split_line wraps InsertSplitLineProject with sketch mark 4, faces mark 1. Single negative/positive direction and bidirectional projection of R5 circle onto block faces: two faces of areas 25*pi and 600-25*pi mm2, no volume change, rebuild verified. | Silhouette/intersection variants, curved targets, failed/multiple-profile projections. |
| C16 | rt40 seven new cases and two older extension cases passed; 299 build instances collected. | Complete historical suite pending. |

Final runtime rt40. No native process exit observed in Batch 15.

### Batch 16 — rt41

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F04/U03 | Circular profile sweep via InsertProtrusionSwept4, InsertCutSwept5, InsertSweepSurface3; only path mark 4 required, profile=None and circular_diameter in metres. Straight path L30/D6 boss, cut and sheet match analytical volumes/area. R20 quarter-circle path boss and sheet match toroidal sector volume/area, rebuild verified. | Circular profile reverse/bidirectional, more complex paths, scope and other sweep alignment/guide/twist controls. Incompatible circular profile options rejected. |
| S02 / independent equation-curve backlog | Sketch/Sketch3D.equation_curve wraps CreateEquationSpline2. Explicit 2D, parametric 2D/3D expressions, native parameter bounds. In IPS documents t,t*t over 0..1 ends at 25.4,25.4 mm; in MM document 20*t,10*t*t ends at 20,10 mm. Sampled equation geometry (21 points) after rebuild checked within 2 um. Native expression coordinates use document units, not SI; explicit unit suffix probe returned None. | Other equation expressions, equation editing, error recovery, reference/global expressions and changed document units. |
| F05 | Nondefault normal-end tangent weights 0.5 and 2 tested on R10/R6 separated 20 mm loft; measured volumes 4124.6728/4183.2840 mm3, cap planes and midsection radius distinguished. Native cap area differs from exact circle by about 0.033%; cap checks use 0.05% relative tolerance. Approximate body box extends ~24.5 um beyond end plane; use actual face coordinates instead. | Independent analytical reconstruction of native weight semantics, exact profile fidelity, asymmetric/one-end weights and higher continuity. |
| C16 | rt41 eleven new cases passed (3 straight circular sweeps, 2 arc sweeps, 4 equation curves, 2 nondefault weights). Two old normal-end loft cases passed. Initial loft assertions exposed approximate body box and cap profile approximation; replaced box check with actual face positions, documented area discrepancy and checked ray sections. 310 build cases collected. | Full historical suite pending. |

Final runtime rt41. No native process exit observed in Batch 16.

### Batch 17 — rt41 combined regression (in progress)

C16 intermediate checkpoint, 2026-12-04 18:24 local start. Installed
runtime verified at rt41, document count zero before launch. A single
ordered pytest invocation covers tests/test_build.py, tests/test_compat.py,
tests/test_model.py, tests/test_props.py and tests/test_com.py (361 cases).
PID 62392; logs under %TEMP%/swpy-rt41-full/stdout.txt and stderr.txt;
JUnit output %TEMP%/swpy-rt41-full/result.xml expected after completion.
First observed checkpoint: 31 passed, 0 failed, 0 errors; process alive,
no JUnit file yet. This is partial evidence, not a completed regression.

Before further modeling probes or deployment, inspect the process and
logs, do not duplicate the run while alive, and record actual terminal
summary/failed cases. No source changes in this checkpoint. The module
fixture retains documents until teardown; document count during execution
must not be interpreted as abandoned documents or trigger automatic cleanup.
Other suites (UI, editor, event, client, host, package/library, docs/static)
are outside this modeling/COM run and are not claimed tested.

#### Batch 17 continuation — resource exhaustion and fixture correction

Original rt41 run terminated: 83 passed, 231 failed, 47 errors in
272.94 s. The first document-related failures were cut_until_face.
During cascading failures, SLDWORKS PID 58752 had 9943 GDI and 9907
USER objects, private memory 15.38 GB. NewDocument returned proxies
without IModelDoc2, causing FeatureManager/GetActiveSketch2/etc. attribute
errors. Temporary modeler-only operations still passed. This is strong
evidence of document/GUI resource exhaustion, not proof of independent
feature failures. Original result.xml and stdout/stderr retained.
Module teardown aborted on an invalid document proxy; 37 actual open
documents exactly matched the valid references in the test's opened list.
Closed only these test-owned documents, reset test sessions, verified
document count zero, then restarted the same registered rt41 installation.

Changed tests/test_build.py fixture: keep only the original plate/pin/
assembly/drawing workflow in a separate module-scoped chain; all other
cases close their owned documents and reset their session after each case.
NewDocument is checked for IModelDoc2 before use. The empty fillet test
accepts the explicit selection failure diagnostic introduced by C05 as
well as the original diagnostic, still requiring rejection. No runtime
implementation changed. The first failed cut_until_face cases and the
plate creation/cut/fillet/error/shell chain passed 8/8 in a targeted rerun.

Second full ordered run on rt41 started with the corrected fixture,
PID 54824, logs %TEMP%/swpy-rt41-isolated/{stdout.txt,stderr.txt,result.xml}.
361 collected. Terminal summary: 357 passed, 4 failed in 1185.48 s.
All test_build/test_compat/test_model/test_com cases passed. Failures
were test_props numbers, dates, link_system_property and
link_dimension_follows_changes; committed as 5a87c82 with the fixture
change above.

#### Batch 17 continuation — test_props environment assumptions

Live probes on rt41 (SLDWORKS PID 21276) classified all four as test
assumptions about the machine, not swpy defects; props.py unchanged:

- The default part template (C:/ProgramData/SolidWorks/SOLIDWORKS
  2026/templates/Part.prtdot, modified 2026-12-04 05:56 local, before
  this audit session) is IPS: GetUnits() = [3,1,8,2,0], swUnitSystem 3.
  SW-Mass and dimension links resolve in document units, so D1 = 20 mm
  read 0.79. Fixture now sets its own document to swUnitSystem_MMGS.
  The template was not modified.
- Date properties: written ISO, SOLIDWORKS returns Get6 raw and
  resolved as '10/8/2026', matching the Windows user short-date format
  (en-US, sShortDate M/d/yyyy). This matches the documented contract
  (value as SOLIDWORKS shows it); the test now builds expected strings
  with GetDateFormatEx(DATE_SHORTDATE). Guide example corrected. ISO
  normalization of reads deliberately not added (locale-dependent parse).
- Set result rendered as a list: in the live add-in, swpy._host.run is
  replaced at runtime (co_firstlineno 1, extra _host_serialize_result
  not in the repo) by the attached Host bridge, which renders non-JSON
  values (sets, functions) as lists/preview dicts. Repo _host.py and C#
  ExecResult return plain repr. Test compares sorted(...) instead. Tests
  must not depend on repr of non-JSON results while Host is attached.

test_props on rt41 after the change: 20/20 passed, document count zero.

Test layering: live tests (anything using the swpy fixture) are marked
`sw` automatically in conftest; tests/test_offline.py (50 cases, <0.1 s)
covers pure decisions without pythonnet: props _number/_encode, units,
geometry _unit/_spline_knots/_spline_points, build _thin_wall/_as_list
and validation-before-native-call. `pytest -m "not sw"` exposed a docs
gap not seen in the live runs: test_docs api-reference coverage fails for
model, build, com, assembly, drawing (~80 public names added in batches
1-16 are absent from docs/guide/api-reference.md, e.g. surface_*,
reference_*, helix, sweep/loft, add_sheet, transform_component,
dispatch_array). Open item; guide 12 documents usage, reference does not.
Geometry tests: 31/44 already use modeler bodies without documents; ray
and classification need a document (Extension.RayIntersections); the rest
build a feature only to obtain an edge (~6 s total), not converted.
Final single ordered run (same five files, rt41), logs
%TEMP%/swpy-rt41-final/: 360 passed, 1 failed in 1505 s.
test_simple_hole_exact_position[None] volume 7434.513 mm3 instead of
11434.513 (= 8000 - 565.513: hole correct, base block 2/3 of 20x30x20);
the position/radius assertions before it passed. Same case passed in the
previous run at the same position. Not reproduced: 25 isolated loops of
the exact scenario and 6 reruns of the preceding ray/classification block
plus both hole cases all gave 12000/11434.513. C16 stays open; this is an
unresolved intermittent, not a pass.

Process growth, measured on SLDWORKS PID 21276 after ~1000 documents:
private memory 27.7 GB, 51k handles, GPU dedicated usage ~37 GB (RTX 4090
24 GB, oversubscribed). Per created+closed visible part with one extrude:
~145-165 MB private and ~46 MB GPU never returned, independent of Python
references (keeping refs, session reset, del+gc before CloseDoc all
similar). Empty part: ~9 MB. Modeler-only geometry tests: 0 MB.
Per-case time doubles as the process grows (cut/extrude direction cases
3-4 s early in a fresh process, 8 s now), which is why full runs went
from 20 to 25 min. The intermittent above occurred late in this state;
the link is plausible but unproven.
DocumentVisible(False, part) was tried as a mitigation: InsertSketch then
fails ("could not start a sketch"), so hidden documents are not usable
with the current Sketch entry; not pursued.

SOLIDWORKS then exited cleanly (no documents open; GPU usage 22.5 GB ->
15 MB) and restarted, rt41 loaded (PID 94804, 1.2 GB private).
simple_hole_exact_position [None] and [0.01] passed in the fresh process.
By user direction the full suite was not rerun; later batches' targeted
runs will surface remaining issues. C16 bookkeeping: rt41 full ordered
run 360/361 plus the failing case passing in isolation; the intermittent
remains recorded above and is not counted as resolved. Proposed, not
implemented: harness-driven SOLIDWORKS restart at safe boundaries above a
memory threshold (requires making the plate chain in test_build
contiguous, since its document spans the module).

### Batch 18 — rt42

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C01 | Native flag matrix probed (open L-profile depth 40 mm and closed 40x30 rect, ReverseDirection x ReverseThickness, getters before/after creation agree with assignment). Closed: ReverseDirection flips thickness (Z -2..0 -> 0..2), ReverseThickness no geometric effect. Open: ReverseDirection flips extension (Z 0..40 -> -40..0), ReverseThickness flips material side (box X/Y 0..20/0..30 vol 3702.65 mm3 -> -2..22 outer, 4022.65 mm3). base_flange gains reverse_thickness (toggles relative to native default; open profile only); closed or symmetric reverse_thickness rejected before native call. open_base_flange_sides 4/4 incl. rebuild. ReverseThickness is therefore not a native defect but an open-profile-only control. | Open profile with symmetric+reverse untested (still rejected); relief/bend settings (D10). |
| C04 | No code change needed. edge.GetCurve() is already trimmed and reparameterised (quarter fillet arc [0,pi/2] while GetCurveParams3 is [pi/2,pi] etc.; seam-crossing arc params 5.236..7.330 > 2pi), so GetEndParams of the edge curve is the correct domain for geometry.edge_length and Edges._size; mixing GetCurveParams3 with GetCurve would be wrong. Verified: fillet arcs both senses = 5pi/2 mm, 120 deg seam arc = 20.944 mm, spline edge = sketch spline length within 3e-9 rel, split spline halves sum to whole within 2.3e-9 rel. edge_length_curve_domains passed. | Periodic B-spline edge and edges of imported bodies not covered. |
| C05 | Found: Select4 on an edge of another open document returns True (selected there), so fillet([own, foreign]) created a fillet on the own edge only (silent partial feature); [foreign, own] raised a raw COM exception. _select now counts what landed in doc's own SelectionManager, drops repeats by COM identity, treats Select exceptions as failure, and also selects bodies; _marked rejects None items and clears the selection on failure. Body scope (extrude/cut/thicken) and _select_bodies go through _marked. selection_rejects_foreign_and_partial: four failing combinations and a foreign body scope raise FeatureError with no feature added and nothing selected; repeated edge is one selection and fillet succeeds. | Assembly component entities across documents, drawing views not covered. |
| C06 | Boss feature scope with merge=False probed: identical bodies with and without scope (scope ignored natively). extrude and thicken now reject bodies with merge=False before native access (offline tests). | Remaining mode-specific arguments (selected contours, other features' scope) not re-audited this batch. |

Runtime rt42: completeness-batch18 build, python/swpy hashes verified;
model.py updated in place before any rt42 evidence (base_flange
forwarding), all hashes re-verified, SOLIDWORKS restarted. Offline tests
54/54. New live cases 6/6. Selection-affected live subset on rt42
(fillet/chamfer/scope/thicken/body selection/combine/patterns/mirror/
mates/sweep/loft/flanges/shell/simple hole/split/compat): 101 passed,
2 failed; both failures were assembly chain cases whose prerequisites
(save_and_export, revolve) the -k filter deselected (plate.path empty).
Full plate chain rerun in order: 18/18 passed. Full suite not rerun
(per user: test changed code only).

### Batch 19 — rt43 (driven by a real task)

Task: 12th Gaojiao Cup planetary gearbox, part 1 housing, from the
competition drawing (examples/gearbox/housing.py): 2 mm shell revolve,
counterbored and self-tapping bosses, 8 keys, 3 rib sets with mirror,
45-degree reference plane through the axis and circular patterns. Result
61.878 cm3, 65.0 g at ABS 1.05 vs 64 g in the parts table; one body, no
feature errors, rebuild True. Plugin issues found on the way are fixed first.

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F06 | All three rib sets of the housing failed with the default material side: the native side follows the sketch line direction, so a correctly placed rib drawn end-to-start fails. rib(reverse_material=None) (new default) tries the native side, then the flipped one; explicit True/False force one side and fail cleanly ("no material side of the sketch reaches the body", no feature left, selection cleared). rib_material_side_follows_line_direction: reversed line, forced False rejected with state [0 features, 0 selected], default builds the same 2828.889 mm3 rib as the forward line; housing script rebuilt identically without flags. | If both sides succeed the native side wins (not chosen by geometry); draft and other rib modes. |
| D01 | Angled plane through an axis works through reference_plane([(axis, Coincident, 0), (front, Angle, 45 deg)]) in the housing; no code change. | No dedicated regression yet. |

Runtime rt43: hashes verified, registered, SOLIDWORKS restarted. Live:
test_rib + new case 2/2; housing script on rt43 identical volume.

### Batch 20 — rt44 (gearbox batch A)

Task: the three gears (sun z=24, planet z=20, internal z=64, m=1) had no
sketch support for involute teeth. Parts built in
examples/gearbox/batch_a.py (8 parts, each one body, no feature errors,
rebuild True; mass vs parts table: sun 8.03/8.556 g, planet 5.34/5.23,
internal 24.64/24.113, input shaft 71.6/68, output shaft 87.4/89, bushing
14.56/14, planet shaft 3.53/4; seal ring 6.79 vs table 1 g is inconsistent
with its own drawing (dia 42/30 x 8) and left as drawn). Sun gear volume
equals the analytic value (7.0412 cm3: gear outline area, hub, straight-sided
spline bore).

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S02 | gear_outline (pure math: involute flanks, tip and root arcs, radial flank below the base circle) and Sketch.gear; internal gears by cutting the outline with addendum/dedendum swapped. Found while verifying: with uniform involute parameter and a separate radial line, the interpolating spline overshoots at the base-circle cusp (volume error up to +5.8e-4, not converging with more points). Fixed by arc-length spacing and one spline per flank including the radial part: errors 1e-5..5e-5 for 5..24 points, z=20/24/64. Offline: closure, root/tip radii, tooth thickness pi*m/2 at the pitch circle (rel 1e-5), argument rejection (12 cases). Live gear_external_and_internal: z=24 extrusion and z=64 ring vs dense polygon of the same outline within 1e-4. | Undercut and profile shift not modelled; helical gears; tip/root fillets. |

Runtime rt44: hashes verified, registered, SOLIDWORKS restarted; on rt44
(installed package, not dev override): gear + rib live cases 3/3. Offline
66/66. Gear iterations ran with the harness dev override
(SWPY_PACKAGE_DIR) instead of one runtime per iteration.

### Batch 21 — rt44 (gearbox batch B, no plugin change)

examples/gearbox/batch_b.py: upper cover (2 mm shell revolve, 8
patterned mid-plane ribs with locating tabs, boss sets with spigots),
planet carrier (spline bore, drafted cast rivet pins), carrier support,
pulley (hub with square-in-circle bore, four channel spokes built as a
stiffening-layer revolve cut to strips plus a cone revolve cut to bands,
grooved rim). Each one body, no feature errors, rebuild True. Mass vs
table: cover 70.32/68 g, pulley 72.54/73 g; carrier 40.51 vs 111 g and
support 10.09 vs 58 g cannot match their drawings at ZL102/PVC densities
(table values inconsistent). Carrier volume checked feature by feature
against hand values (all steps exact). No swpy defect found: the one
surprise (draft sign) is documented correctly in 12-building-models.md.
Harness note: tests/harness.screenshot (PrintWindow) can return the
SOLIDWORKS logo instead of the GPU viewport when the window is not in
front; IModelDocExtension.SaveAs3 to .jpg renders the view reliably.

### Batch 22 — rt45 (gearbox batch C: small parts)

examples/gearbox/batch_c.py: oil seal, circlip 12, screw ST3.5x12,
washer 8, nut M8 (drawing values). One body each, no feature errors,
rebuild True; seal, washer and nut volumes equal hand values exactly,
screw within 0.2%. Mass vs table: circlip 0.60/0.52, screw 1.30/1.19,
washer 1.33/1, nut 4.24/4 g; rubber parts' table "1" is a placeholder.

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F02 | Screw recess sketched on a plane beside the head: a blind cut along the sketch normal removed nothing and failed. cut(reverse=None) (new default; single direction, no until) tries the sketch normal, then the opposite direction; explicit True/False are honoured and fail cleanly ("try the other direction (reverse)", no feature, nothing selected). cut_direction_found_from_a_plane_beside_the_part: exactly one explicit direction fails, the other and the default both remove 84.823 mm3. | When both directions remove material the sketch normal wins (not chosen by intent). |
| S02 | polygon(inscribed=False) produced the same polygon as True: native CreatePolygon always takes its point as a corner, so a nut "12 across flats" came out 12 across corners. inscribed=False now treats the point as the middle of a flat and passes the computed corner. polygon_inscribed_and_circumscribed: hexagon areas 93.531 / 124.708 mm2 x 1 mm and bounding boxes exact (rel 1e-9); sides validated. | Polygon rotation is set by the point only. |

Runtime rt45: hashes verified, registered, SOLIDWORKS restarted; on rt45:
changed live cases and the cut plate chain 13/13; offline 66/66. Dev-mode
iterations used `swpy._host.reload_package()` after edits (harness
docstring corrected: it named a non-existent reload_swpy()).

### Batch 23 — rt46 (gearbox assembly)

examples/gearbox/assembly.py: all 18 parts, 33 components, 77 mates (concentric + coincident
face mates picked by drawing dimensions, plane parallel/angle mates for orientation and gear phase);
no mate errors, rebuild True, BOM quantities equal table 1. Every component transform was compared
with the hand-derived axial stack (housing h: cover -51, carrier 6, support 38, planets 21 at r22,
sun/input 21.8 turned 7.5 deg, output -101.5, pulley flipped at 105.6 ...): all exact.

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A01 | New `interference(coincident=False)` (hidden bodies ignored): native InterferenceDetectionManager, one row per region {"components", "volume"}, largest first, manager released in finally. assembly_interference_overlap_and_touch: blocks 20x30x40 offset 10 mm give one 12000.000 mm3 row; offset 20 mm give none, and one volume-0 row with coincident=True. On the gearbox it found the real fit problems: pulley bore 0.8 mm onto the round shaft (fixed: pulley stops at the start of the square), a circlip on the wrong groove wall (fixed). | Hidden-body, sub-assembly and multibody options fixed; no interference bodies returned. |
| A03 | Face geometry of components (Normal, GetBox, CylinderParams) is in part coordinates; guide said "usual queries in assembly context" without saying so. Documented: select faces by part-drawing dimensions. | Gear mates: done in batch 24. |

Remaining interferences are drawing-level, not modelling errors: threads not modelled (nut 82.5,
screws 4 x 10.9 mm3), sun teeth vs planet collar dia 24 (0.7 mm axial overlap with the carrier on
the cover tabs; the carrier's dia 8 seat detail in A-A is not legible enough to settle it), output
circlips 0.3 mm short of the cover bushing stack (39.7 vs 40), slot round ends vs key corners
(16 x 0.36 mm3). Planet/internal flanks touch (volume 0), confirming the tooth phase.

Runtime rt46: hashes of all 35 package files verified, registered; the interference case passes on
the installed rt46 package. (Deploy note: PowerShell 7 has no Marshal.GetActiveObject, so the first
close attempt left two SOLIDWORKS instances; the harness force-kill that followed reset the user's
toolbar layout. Close through pywin32 CloseAllDocuments + ExitApp and wait instead.)

### Batch 24 — rt47 (gearbox gear mates and rotation)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A03 | `mate(..., "gear", ratio=(teeth_a, teeth_b))` (AddMate5 swMateGEAR, numerator/denominator), `flip` = same sense; ratio required for and only for gear, two positive numbers. gear_mate_ratio_and_sense[False/True]: rings on two bosses 30 mm apart, ratio (2, 3), first ring driven 30 deg by an angle mate: second ring -20 / +20 deg (abs 1e-6), no mate errors, type MateGearDim. gear_mate_rejects_bad_ratio: 4 bad combinations raise ValueError. | Rack-pinion, cam, screw, hinge mates; no motion study API. |
| A03 | Gearbox: 8 gear mates (sun-planet 24:20, planet-ring 20:64), carrier/planet/sun orientation by positioning-only mates, support mated to the carrier. Native gear mates count rotation relative to the line of centres (planet-to-carrier test: planet followed the carrier rigidly), so the sun-planet-ring chain gives correct planetary motion once the planet axes are carried by the carrier; with the support mated to the housing the chain locked (OverDefined). The internal gear is mounted face-down, so its mate needs no flip (flip=True gave planet -9.6 instead of +9.6 deg relative to the carrier). Carrier driven -30 deg in 5 deg steps of a temporary angle mate: input/sun/pulley 3.669 (11/3 = 3.667), planet -2.2017 (-2.2), output and support 1.0, internal gear 0. SetTransformAndSolve2 on a geared component returns True but moves nothing; a single 30 deg dimension step left an unconverged state (fixed internal gear reported -28 deg). | 0.07% ratio deviation is solver tolerance; rest pose 0.01 deg off after removing the driver. |
| A01 | Interference volume 0 is not proof: the planet's dia 24 collar overlaps the internal teeth (34.65 mm3 computed offline from the same outline: annulus r7..12 x 1.5 against the teeth) but read 0.0 at the exact symmetric start pose and 30.4 after a 0.004 deg move. Documented in interference() and the guide. | |

examples/gearbox/animate.py: carrier 0..90 deg in 3 deg steps (sun 330 = 22 pitches, planets
-198 = 11 pitches, so the GIF loops), outer parts hidden, Top view, 30 JPG frames -> gearbox_rotation.gif.
Open drawing question (unchanged geometry): the planet collar dia 24 sits inside both the sun and the
internal gear tooth zones (sun 6.8, internal 34.7 mm3 per planet) with the carrier on the cover tabs.

### Batch 25 — rt48 (neighbour analysis; casts for newer interfaces)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A01 | `neighbours(within=2e-3, *, contact=1e-6)`: component pairs prefiltered by GetBox expanded by `within`, IModelDoc2.ClosestDistance per pair, kind overlap (volume from interference detection; the closest distance of overlapping bodies is 0) / contact / gap, face at each closest point found by IFace2.GetClosestPointOn in part coordinates (point through the inverse component transform) and described in assembly space (plane normal, cylinder radius/axis, cone axis). assembly_neighbours_gap_contact_overlap: two 20 x 30 x 40 blocks at 0.5 mm -> gap 0.5, plane normals +X / -X on the facing sides; touching -> contact 0; overlapping 10 mm -> overlap 12000 mm3; 10 mm apart -> no row. Gearbox (33 components): 75 pairs within 2 mm in 4.8 s. patches=True: every face pair of a touching pair, found by face boxes, IComponent2.GetCorresponding and ClosestDistance per face pair, kept when the outward normals are opposite and a point at or within 10 um of the closest point is strictly inside both faces (face-to-face distance alone is 0 for faces sharing an edge line, for flush faces and for coplanar faces meeting corner to corner); the test covers the face contact (one +X/-X pair) and the corner-to-corner edge touch (none). Gearbox with patches: 33 s. | Component order of a pair follows GetComponents and is not stable between runs. Overlap rows list only faces lying on each other, not the intersecting ones. |
| P0 | Interfaces newer than the generated Cast table (tools/gen_interop.py ran on interop 28.1; SW 2026 is 34.4) failed on attribute assignment (`Cast` has no `IClearanceVerificationMgr`). com.caster now falls back to the interface class itself when it comes from the real interop assembly (pythonnet casts by calling it), cached. clearance_manager_cast_and_component_array. | Regenerating Cast.g.cs per SOLIDWORKS version would make the fallback rarely needed. |
| P1 | Outward normal of a curved face: ISurface.EvaluateAtPoint gives the surface normal first, and the face points the other way when FaceInSurfaceSense() is True (the opposite of what the name suggests). Checked on all 496 planar faces of the gearbox parts against IFace2.Normal; cylinder bores then point to the axis, shaft faces away. Used by neighbours(patches=True). | Not exposed as its own helper. |
| P0 | IClearanceVerificationMgr.SetComponentsOrFacesToCheck returns (True, 0) for a VARIANT array but registers nothing (GetComponentsOrFacesToCheck None); added to the dispatch-array argument table, now registers both components. | CalculateClearances returned None in every combination tried (CheckClearanceBetween 0/1, threshold 1-50 mm, Faces None or empty; reading CheckClearanceBetween back gave the other value), and afterwards interference detection on the same document returned [] until it was reopened. Not wrapped; neighbours() uses ClosestDistance instead. |

Gearbox neighbour analysis (examples/gearbox/neighbours.py, report neighbours.md): parts grouped by
motion (stationary, input, carrier, 4 planets); every contact between groups is a journal, thrust face,
seal lip or gear mesh, and every moving group has stops both ways (axial gaps up to 0.5 mm count as end
float), radial support and a drive. Two readings were corrected on its evidence:
- The planet tooth ends on the internal gear's dia 60 x 1 lip, first flagged (turning on stationary),
  were re-derived and accepted as the stage's thrust face: the lip is drawn unambiguously inside the
  dia 62 tooth tips with no other use, and the other candidate stops are 2.3 mm (sun) and 3.8 mm
  (support) away.
- The 0.3 mm output circlip overlap was a modelling error: the shafts' circlip groove inner walls are
  dimensioned exactly as far apart as their bushing stacks (output 40, input 38) but were modelled 39.6
  and 37.9 apart, and two circlips sat on the groove wall that takes no load. Corrected, both shafts
  have 0.2 mm end play (1.1 circlips in 1.2 grooves); the input shaft square is 19 long, not 19.2.
Observed while rebuilding (not fixed): a positioning-only angle mate leaves the part free to turn, so a
later parallel mate may turn it back; and the solved sense of an angle mate (+30 vs -30 degrees) changed
with the other mates on the part, with the same arguments.

### Batch 26 — rt49 (design checks as their own module; more neighbour facts)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A02 | `swpy.analysis`, a module apart from the COM proxy and the `Model` methods: the proxy promises the native API without guessing, the checks are judgement on declared intent with thresholds, so they live in their own namespace and work on plain neighbour rows. `check(rows, groups, ...)`: declared motion groups (fnmatch patterns, axis, fixed, on, anchor; every component in exactly one group, else ValueError), contact kinds about the relative axis of two groups (thrust, flat, plane, journal, pin, line, fit, overlap, edge), ordered interface rules with "@group" patterns, closure per moving group and per part in its group (axial both ways with end play up to float_, radial incl. flats spanning all directions and clamping, turning by the patch outline's lever, torque lock for declared parts), press-fit and accept declarations, running gaps. 14 offline tests (test_analysis.py) on hand-made rows. `motion_check(model, groups, driver)`: a temporary angle mate between the best-held driver part and the best-held reference part (fixed, anchor, fully constrained; default planes square to the axis, normals from the component transform), stepped and turned back, then deleted; every group compared with a rigid turn about its axis relative to the group it rides on, `spin` parts modulo a turn about one of their own cylinder axes. motion_check_rigid_groups_and_spin: a collar locked to a driven shaft follows, a ring mated only on axis and face stays behind (finding, none with spin), turned 2 degrees, back in place, mate count unchanged. No automatic grouping: an agent declares groups from the drawings, and a grouping read off the mates would inherit their errors. | Tilt about axes square to the group axis not checked; cone contacts hold radially only; outline corners miss points where two face edges cross. |
| A01 | neighbours(patches=True) facts added: "lines" (curved face on another along a line, normals opposite within LINE_ANGLE = 10 degrees: involute flanks overlapping by 0.007 mm3 cross at 3.7 degrees), "fits" on overlap rows (coaxial shaft in smaller bore, facing planes pushed in, up to fit_depth), "gaps" on every row (facing planes on a common normal, coaxial clearances, up to `facing`; also beside a contact, which a pair's single closest point cannot show), "outline" on plane patches (tessellation vertices of each face on the other). assembly_neighbours_lines_fits_gaps: pin in a 0.1 mm undersize ring -> overlap with cylinder fits of depth 0.1; parallel R5 pins side by side -> contact, no patch, cylinder lines; pin in a 0.2 mm oversize ring -> gap with cylinder gaps 0.2. Touching blocks: outline = the four corners of the 30 x 40 face. | Two flanks crossing at more than 10 degrees (a deep overlap) are not lines. |
| P1 | Patches of rt48 accepted curved faces touching along a line: the interior-point probe 2.5 um off the closest point finds two R5 cylinders 1.3 nm apart. A curved patch now also needs the outward normals opposite (to 1e-4 rad) at the faces' nearest points 10 um away; ISurface.EvaluateAtPoint returns None for a point in the tangent plane off a curved face, so the normal is taken at IFace2.GetClosestPointOn first. Found by the parallel-pin test. | Faces of very low curvature (radii summing over ~200 mm) still pass as patches when touching along a line. |
| P1 | IFeature.GetSpecificFeature2() on a component's reference plane taken in assembly context (component_planes) returns an IRefPlane whose release after its part document has closed takes SOLIDWORKS down: create it (with or without reading .Transform), close the assembly, then close the part -> RPC_E_CALL_FAILED, reproduced every time; forcing gc.collect() and System.GC.Collect()/WaitForPendingFinalizers() before closing avoids it, a plain angle mate on the same planes does not trigger it. motion_check takes the default planes' normals from the component transform instead. Found as a crash in the test teardown. | The proxy does not release RCWs deterministically; other part-internal objects reached through assembly-context features may behave the same. |
| P1 | IDragOperator (BeginDrag/Drag/EndDrag, every TransformType/DragMode tried) moved only the dragged component, and the next rebuild put it back; IComponent2.SetTransformAndSolve2 returned True and changed nothing for constrained or gear-coupled components, and moved the whole assembly when given the fixed housing. Restoring Transform2 of every component after a gear-driven move left the gears out of phase by 0.77 mm. Mechanisms are therefore driven by a temporary angle mate and turned back the same way. | Not wrapped. |

Gearbox design check (examples/gearbox/neighbours.py, report neighbours.md) rewritten on swpy.analysis:
the old script's motion-group bookkeeping became declarations (groups, interface rules, press fits, torque
locks). Driving the carrier 2 degrees: frame still, every group rigid, input 3.6667 (11/3) and planets
-3.2 (64/20) per carrier turn about their own pins, back in place. New findings the old script did not
check (parts held within their own group): planet shafts and carrier support not held towards the floor,
sun gear not held towards the cover, internal gear not held towards the cover, seal ring not held
towards the cover; the 0.678 mm3 key-corner overlap of the internal gear in the housing has no fit.
These are open design-reading questions, not fixed.

### Batch 27 — rt50 (held, captured or free; joints the model does not show)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A02 | `check`: where its own group leaves a part free along the axis, the other groups' contacts and facing gaps are searched the same way and the finding says "captured by X, gap g" (or "touching") - the part cannot leave, but would run against a part moving differently under an axial load - or nothing stops it; the part closure carries `captured`. `joined=(pattern, pattern, how)` for joints the geometry does not show (riveted, bonded, welded): a touching pair gets a "joined" contact holding both every way; a rule naming no touching pair, or a pair in two groups, is a finding. `accept` now also takes part findings, per free direction by the capturing part ("*" also matches a direction nothing stops). captured_by_another_group_and_accept, joined_parts_hold_each_other (16 offline tests). | Capture is read one contact or facing plane deep: the chain beyond (what holds the capturing group) is the group check's job; a capture by a part on a crossing axis is not looked for. |
| P1 | End play compared a gap read from the model with float_ exactly: the planet shafts' designed 0.5 mm end play read 0.5000000x mm and was reported free. Gaps now count as end play up to float_ + GAP_TOL (1 nm). end_play_counts_as_a_stop_up_to_float covers a designed 0.2 mm read 1e-13 m long. Found on the gearbox. | |

Gearbox: the six open questions read against the drawings (page 1 technical requirements and question 4,
the part views) - every one was settled by the drawing:
- planet shafts: the support's dia 5 H8 planet holes are blind, 4.5 of 6 deep from the carrier side
  (the plan view of the boss side shows no hole inside the dia 8 bosses), not through as modelled; the
  GB/T 119.1 pins are now caught between the carrier's and the support's blind holes, 0.5 mm end play;
- carrier support: riveted to the carrier (technical requirement 1; question 4 asks why rivets, not
  screws; the riveted pin shape is drawn beside the carrier) - declared `joined`, the flare not modelled;
- sun gear: clearance spline (8x2 H11 / d11, dia 10 H8 / f7), one circlip groove, on the housing side;
  captured by the planets' dia 24 collars 0.9 mm away (not by the carrier, 2.3 mm, as first read) -
  accepted: spur teeth carry no axial load;
- internal gear (corrected after the cover rebuild): the housing floor and four cover lugs at h=19
  locate it axially. All four lug faces touch the ring. The housing keys resist rotation; the
  dia 60 lip still supports the planet stage. The ring no longer needs a capture exception;
- seal ring: on the cover's outer hub, its outer face free - it seals against the washer tub the reducer
  is mounted on, not part of the assembly - accepted;
- key-corner overlap (0.678 mm3): the housing keys' inner ends are drawn round (R1.5) in the plan view,
  like the internal gear's slot ends; modelled square, their corners stood 0.08 mm out of the slots
  (8 keys x 3 high x 0.028 mm2). Housing rebuilt with slot-shaped keys (63.6 g, unchanged); the
  housing/internal gear interference is gone.
Report after the cover correction: no findings; two accepted (sun gear and seal ring). Driving the
carrier gives the input ratio 11/3 and planet spin relative to the carrier -3.2.

Second review (corrections to the readings above, rebuilt and re-checked):
- cover lugs: the "4x10" lugs are 10 mm arcs of the dia 71/75 rim at the four 45-degree ribs, a=56..68 as
  drawn; A-A shows them projected (r cos 45 = 21.3..29.8), which the old script had taken for their
  radius (and so read 68 as 64). They bear on the internal gear's end face at h=19, 5.5 mm off the
  carrier. The eight 1 mm ribs end at a=49 (A-A: 1 short of the tube end), not 56. Cover 74.4 g in ABS
  against 68 g in table 1; about 6.5 g remain unexplained;
- carrier support: 1 mm bosses on both faces (A-A: 6 over the bosses, plate 4), not 2 mm on one. Carrier
  side: dia 8 (planet holes) and dia 7 (rivet holes) bosses in one plane on the rivet pin shoulders -
  the planet gears' thrust face, 0.5 clear of their ends; far side: dia 8 bosses closing the 4.5 deep
  blind planet holes and dia 7 x 2 counterbores for the flared pin heads (the counterbores cannot be
  on the carrier side: their floor on the pin shoulders would put the plate into the planets). Pins
  0.5 mm end play, planets 0.5 mm to the support, support 1.1 mm inside the internal gear's lip;
- internal gear slots: both U arcs centred on the dia 69 circle (r=34.5), not r=33.5: the slot ends at
  r=33 on the housing keys' round ends (eight R1.5 contacts), and the R2.5 wall is tangent to the
  dia 64 groove wall (joined by a 0.4 mm neck inside the arc in the model). The "slot ends reach 1 mm
  further in" above was the misread;
- not modelled (no effect on fits): the carrier's sector recesses, 45-degree dia 4 holes and dia 20 ->
  18 hub, and the flared rivet heads. Table masses of parts 3 and 12 exceed what their outlines can
  hold (part 12's full dia 58/30 x 6 envelope in PVC is 16.3 g against 58 g) and are no target.
Report: no findings, two accepted (sun gear, seal ring); driving the carrier 11/3, -3.2, rigid.
These were reading errors that the contact checks could not see: a clearance one mm too large or
material that touches nothing breaks no rule; only checking the model's dimensions against the
drawing finds them.

### Batch 28 — rt51 (drawing annotation)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A04 | `create_drawing(template, units=)`: template by name from the installation's and the configured template folders (`drawing_templates()`: ansi, gb, iso ...); `units` sets the drawing's unit system (the installed standard templates are IPS: a "gb" drawing dimensioned in inches). `add_sheet(template=)` takes a sheet-format name (`sheet_formats()`: "a3 - gb" ...). drawing_section_detail_dimensions checks MMGS. | Rotated views (`view.Angle`) are converted but untested. |
| N01 | Annotation, new in `swpy.drawing` with Model wrappers: `section_view` (full section along a line through two model points or sheet positions, clipped to the view outline plus 5 mm), `detail_view` (circle around a model point, radius at model size, absolute scale), `dimension` (one or two entities; smart/horizontal/vertical/diameter/radius; default text position: 45 deg leader for circles, otherwise outside the view stacked beyond the dimensions already on that side), `model_items` (feature dimensions; a dimension SOLIDWORKS puts into two views is kept once), `note` / `requirements` (on the sheet; CJK text in FangSong), `center_marks` (auto-inserted marks replaced, each once), `center_line`, `bom_table` + `table_text`, `balloons` (returns (number, component)), `title_block` (custom properties; returns what the format's linked notes show). Helpers `to_sheet`, `view_edges`, `dimension_value`. Three live tests: section hatched (2 faces) and a missing cut raising with no view left; detail at twice the parent scale; dimensions 10/40/40/30 mm incl. an edge taken from the part, four distinct text positions stacked outside; depth dimension shown once; centre marks 1 after two calls; centre line on the section's hole face; notes on the sheet, FangSong for 技术要求; GB A3 title block fields; BOM dblk x1 / dpin x2 and each balloon's number matching its component's BOM row. Every view was also checked in the exported PDF. | Section variants (aligned, offset, half, partial, excluded components), broken-out sections, auxiliary views; ordinate/chamfer/angular dimensions and tolerances; balloon placement control; BOM columns beyond the template's; title-block field names depend on the sheet format. |
| P1 | Found while building it: sketch coordinates in an active drawing view are at model size relative to the model origin (sheet = origin + scale x sketch), not sheet positions. The first prototype drew the section line 15 cm above the part: SOLIDWORKS made "Section A-A" anyway, unhatched, a plain projection - a non-null view that cut nothing. `section_view` now converts, and treats a view with no hatched face as a failure (deleted, FeatureError). | |
| P2 | A BOM read straight after `InsertBomTable4` listed blk 1 / pin 2; the first rebuild renumbered it pin 1 / blk 2 and the balloons follow the rebuilt order. `bom_table` rebuilds before returning. Configuration "" gave an empty three-column table (no QTY column): the view's referenced configuration is passed. Balloons placed while an empty BOM existed read "*". | |
| P3 | Notes: the default Century Gothic draws no line that starts with a Chinese character (the PDF showed "1. 未注倒角" but not the title line "技术要求"); FangSong draws them. IDisplayDimension.GetType() is not the dimension kind (5 for both diameter and radius); Type2 is. | |

### Batch 29 — rt52 (Hole Wizard, cosmetic threads, Toolbox standard parts)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| H01 | `swpy.holes` + `Model.hole` / `Model.cosmetic_thread`: Hole Wizard `tap` (tap drill + cosmetic thread), `clearance` (close/normal/loose), `cbore`, `csink`, several points per feature, blind or through. Sizes come from the native tables (`IHoleStandardsData`: `standards()`, `fastener_types()`, `size_data()`), GB/ISO/DIN/inch standards. Checked on the model: a hole cylinder of the table diameter on each point's axis, the 118 deg drill cone of blind holes, the cosmetic thread count. Live: removed volumes equal hand formulas for 7 cases (tap 2x blind 608.71 mm3, tap through 392.70, clearance through 684.24, blind close fit 364.73, cbore 1097.82, csink 815.07, blind cbore 949.38); ISO csink/cbore tables; cosmetic thread M6 x 12 on a dia 6 shaft (minor diameter 4.917). | Hole series, slots, legacy and pipe-tap holes; tapered/straight-pipe taps; near/far side countersinks beyond the defaults. |
| H02 | `swpy.toolbox` (new): Toolbox standard parts. SOLIDWORKS has no API for sizing Toolbox parts (reflection of the sldworks and Toolbox interop: only `ExportToolboxItem`/`ImportToolboxItem`, `UpdateToolboxComponent`, `ToolboxPartType`). The Toolbox database (SQLite, version 29.00) describes each type completely: master file, size table and, per configuration item, the master dimension it drives and the expression for its value. `values()` evaluates those items (column references, `<gridN>`, `$IF$`, filters with `Controller@`, `[~COL]` alternatives, literal choice lists, composite size keys such as `[size]x[pitch]`); `part()` copies the master into the caller's folder once, adds the size as a configuration, sets dimensions and thread-display suppression in that configuration, writes Designation/Description/Size/Material and the Toolbox flag, rebuilds and saves; an existing configuration is reused. Offline sweep: every type of GB (326), ISO, DIN, Ansi Metric, Ansi Inch, JIS evaluates for first/middle/last size; across all 19 installed standards 1,659 of 1,664 types, the 5 others name tables missing from the vendor database (4 ISO hexalobular screws, 1 MIL). Live: nut GB/T 6170 M8 (13 across flats, 6.8 thick, thread 6.8), screw GB/T 70.1 M6x20 / M6x40 (26 / 46 overall, thread 20 / 24 = 2d+12) in one file, reuse, Toolbox masters' mtimes unchanged, a folder inside the Toolbox folder refused. | Bearings and other types are evaluated but only fasteners were built live; Toolbox's own custom properties (it writes them from the add-in) are not reproduced; parts from one master share its file name. |
| P1 | Hole Wizard slots are per type (tap: Diameter = tap drill, Depth = drill depth, V1 = thread depth ...; clearance: V2 = drill angle; cbore: V1/V2 cbore diameter/depth, V5 drill angle; csink: V1/V2, V5). A drill angle of 0 (or -1 "default") silently builds 2-inch (50.8 mm) fallback geometry: every value is passed explicitly. | |
| P2 | Changing a tapped hole's `Type` to the cosmetic-thread variant (46/48) overwrites `DrillAngle` with the thread diameter; it is set again before `ModifyDefinition`. `InsertCosmeticThread3` with an unknown size ('M6x1.0') silently makes an M8: the size is read back, the feature deleted and FeatureError raised. | |
| P3 | Toolbox: the database's column names are not meaningful on their own (GB/T 6170 stores the width across flats as `Inside_Diameter`; the bolt table has no head size) - the configuration table's item-to-dimension mapping is what to follow. Item numbers can be negative (a flag): `<grid170>` refers to item -170. SOLIDWORKS treats a part as a fastener by its Toolbox flag: interference detection reported `IsFastener` for flags standard and copied, not for none. Two copies of one master in different folders cannot be open at once (swFileWithSameTitleAlreadyOpen). | |

### Batch 30 — rt53 (feature failure diagnostics)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| E01 | `FeatureError` carries SOLIDWORKS' own reasons. `build.native_messages()` reads the session message queue (`ISldWorks.GetErrorMessages`, which empties it on reading; the per-document "- Rebuild Errors" headers are dropped). `build.diagnosed` wraps every public function of build, assembly, drawing and holes that takes the model first: the outermost call discards stale messages, and on `FeatureError` sets `e.native` and rewrites the message to `"<what> failed: <reasons>"`. `FeatureError.what` names the operation; error codes are given by their `swFeatureError_e` name. Live: open contour, self-intersecting contour, cut that misses the part ("does not intersect the model"), revolve about an invalid axis, shell removing all faces; also checked by hand: a loft with mixed open/closed profiles, a revolve crossing the centerline. `linear_pattern` with spacing <= 0 (SOLIDWORKS accepts it without an error) is rejected before the native call. | Sweeps with a profile off the path and other silently accepted inputs are not detected. |
| E02 | Zero-thickness contact: a merging boss (extrude, revolve, thin extrude, sweep, loft) whose new solid only touches the part (an edge, a tangent line, a point) is kept as a separate body by SOLIDWORKS with no message. The body count is compared, the new bodies are found from the feature's faces and `ClosestDistance` to the others is measured; at 0 the feature is deleted (its sketch kept) and FeatureError names the touched body and the contact point. Live: edge contact and tangent contact raise (1 body left, sketch kept); a body clear of the part, an overlapping one, and a touching one with `merge=False` pass (3 bodies, volume 7000 mm3). | Circular sweep branch not checked. |
| E03 | `Model.problems(rebuild=True)` / `build.problems`: force-rebuild, then the What's Wrong list (`IModelDocExtension.GetWhatsWrong`) with each feature's messages: `[{"feature", "type", "code", "error", "warning", "messages"}]`. Live: clean model `[]`; fillet radius 10 on an r4 hole edge: Fillet, code 19 `FilletRadiusTooBig2`, error, "The radius of the fillet is too large ..."; the block made 2 mm thick so the hole edge vanishes: code 13 `FilletNoEdge`, warning, "Edge for fillet/chamfer does not exist.". The guide's refused fillet leaves the model clean (`[]`). | |
| P1 | An oversized fillet or chamfer on block corners succeeds with valid geometry (Check3: 0 faults); it is not a failure and is not diagnosed. Body names must be read before the feature is deleted (`IBody2.Name`, no `GetName`). `swFeatureError_e` values are named with `swconst._Enum.name(value)`. | |

### Batch 31 — rt54 (motion: driving mechanisms, screw and rack-pinion mates)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A03 | `drive(driver, to=None, *, by=None, step=None, track=())` (`Model.drive`, `assembly.drive`): steps a distance or angle mate - or a temporary one at the measured distance/angle of a pair of planes (IMeasure; deleted afterwards) - and rebuilds each step; stops at the first step that gives a mate an error (not a warning, not one present before), puts the mate back to the last good value and reports the errors, whether they cleared, and the path of tracked components. Limits and LockRotation, which SetTransformAndSolve2 and DragOperator ignore (batch 11), are held by the mate solver: drive_stops_at_mate_limits[distance/angle] - limit 20..40 mm at 30 driven +20 mm in 2 mm steps stops at 40 (driving mate `MateIlldefined`, recovered), -30 mm stops at 20; angle 30..90 deg at 60 driven +60 deg stops at 90, -70 deg stops at 30; temporary mates gone; a limit mate as driver is refused. lock_rotation_holds_under_drive: unlocked concentric turns 30 deg, locked raises OverDefinedAssembly. | Angle mates span 0..180 deg: a full turn needs several drivers. motion_check keeps its own stepping. |
| A03 | `mate(..., "screw", pitch=)` and `mate(..., "rack_pinion", pitch=)` through `CreateMateData` / `CreateMate` (`assembly.DATA_MATES`), pitch = travel per revolution, flip reverses. screw_mate_pitch_and_direction[False/True]: pitch 4 mm, nut turned 60 deg by drive moves 0.667 mm, RevolutionVal 4 mm, Reverse = flip; screw_mate_flip_reverses_travel: opposite signs. rack_pinion_mate_travel: pitch pi x 40 mm, pinion driven 45 deg through an existing angle mate (9 steps) moves the rack 15.708 mm both ways, DiameterVal 40 mm, Reverse = flip. Offline: pitch missing/negative/on another kind, unknown kind (hinge), drive without or with both to/by, step 0 rejected before any native call. | Hinge, cam, slot, width, symmetric, linear coupler, universal joint. |
| A03 | `mate()` deletes a mate SOLIDWORKS refuses: AddMate5 adds an over-defining mate in error and returns OverDefinedAssembly; it was left in the tree. | |
| A02 | `add_component` re-activates the assembly after closing the part it opened: closing it activated another open document, and the faces of an inactive assembly come without their component (`IFace2.GetComponent` None), so nothing could be mated. add_component_leaves_the_assembly_active (another part open). | |
| P1 | `CreateMate` ignores the screw's `RevolutionVal` (keeps the 1 mm default) and `ModifyDefinition` resets it to 1 mm: the value goes on the mate's `D1`. The rack-pinion's `D1` is the pitch diameter, its `DiameterVal` reads the travel when created in travel mode; its indexed `EntitiesToMate` takes one entity (an array raises InvalidCast); created with `Reverse=x` it reads back and behaves as not x, and `ModifyDefinition` does not change it. Hinge: `CreateMate` ignored Angle/MinVal/MaxVal (stored 30 / 70 / -20 deg) and its angle drives, so a hinge with limits is better made as concentric + coincident + limit angle mate. A refused mate's `EditRebuild3` returns True: errors are read from the mates (`GetErrorCode2`). IMeasure gives angles to 8 decimals. `reload_package` now reloads `swpy.build` first (modules reloaded before it kept the old FeatureError class). | |
| P2 | Motion study (`IModelDocExtension.GetMotionStudyManager`): study found, type set to Basic Motion, `CreateDefinition(swFmAEMRotationalMotor)` returns None until the study is activated; a rotary motor needs Location and DirectionReference; `Calculate` returns True, but component transforms after `SetTime` and `IMotionStudyResults` (CM position, Euler angles, angular velocity) are all unchanged/zero and not out of date. Not exposed. Superseded in B45: the motor had no speed - `ConstantSpeedMotor` (rad/s) makes it move; see A08. | Velocities and mate forces. |

### Batch 32 — rt55 (P0 backlog: extrude and cut end conditions)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F01 | `extrude(end=...)`: `"next"` (swEndCondUpToNext), `"body"` with `until=body` (UpToBody, mark 1), `"through_all"` (ThroughAll; `both=True` through all both ways); `until2=` ends the second direction at a face or plane (UpToSurface, mark 2) with the first direction blind (full `depth`) or up to `until`. extrude_end_conditions: block A z 0..10, separate block B z 30..40, a dia 6 cylinder, added volume in pi mm3 - next 180 and body 180 from A's top (one body after: the boss joins B), through all 220 and through all both ways from z 20 220 (B with a dia 4 hole on the axis, which through all fills), until + until2 from z 20 180, depth 5 + until2 135 (B stays separate). extrude_end_conditions_rejected: 8 bad combinations raise ValueError with no feature added. extended_extrude[negative_start]: start_offset -5 mm, depth 10 gives z -5..5. | Second-direction offset/vertex/body ends, selected contours. |
| F02 | `cut(end="body", until=body)`: cut up to body B through A removes 90 pi mm3 (through all would remove 140). `reverse=None` now also retries the other direction with `until` (the cut's first direction from a sketch on the Front plane points away from the part). cut_negative_start_offset: start 5 mm outside the block, depth 10 removes 80 pi mm3. | Up to next for cuts, second-direction surface ends. |
| E01 | `FeatureError.advice`: SwPy's actionable suggestion (cut: "try the other direction (reverse)") stays in the message beside SOLIDWORKS' reasons; batch 30 had replaced the whole message, which broke cut_direction_found_from_a_plane_beside_the_part. A guess (hint) is still replaced. | |
| P1 | Up to next and up to body need the whole profile to end on the target: a dia 6 profile over a dia 4 hole in the target fails ("Could not find any surfaces to extrude up to", "The body does not fully terminate the extrusion"). Through all adds no volume inside an existing solid, so tests need a hole to tell it from up to next. `GetTypeName2` is `"ICE"` for some extrusions (multibody part, a sketch away from the part, a start offset), not `"Extrusion"`/`"Cut"`. To reproduce: a face or body proxy looked up before `model.mass` or a new sketch could not be selected afterwards (sketch on the face failed; scope selection failed). | |

### Batch 33 — rt55 (P0 backlog: revolve ends and thin walls, thin extrude end conditions)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F03 | `revolve(until=, end="surface"/"vertex", offset=, until2=)`. FeatureRevolve2 end references take selection mark 32 (direction 1) and 64 (direction 2); marks 1, 2, 4, 8 and 16 make it return None. Up to a face/plane sweeps each radius to where it meets it; OffsetFromSurface takes a distance in m (positive stops short, OffsetReverse goes past); `both=True` with `until` alone sets BothDirectionUpToSameEntity. revolve_end_conditions (R10..20 x 30 ring about Y, swept degrees from added volume): up to the right plane 90, 5 mm short 70.474 and 5 mm past 109.526 (Simpson integral of acos(c/r)), up to a block corner (-25, 30, 40) mm 237.995 = 180 + atan2(40, 25), 30 degrees + until2 120, both to the right plane 180. thin_revolve_walls: R15 line, 2 mm wall (two_side 2 + 4 mm), boss and cut from a R25 cylinder: ring areas 64/56/60/168 mm2 and outer radius 17/15/16/17 mm for one_side/opposite/center/two_side. revolve_cut_external_axis: cuts about a reference axis, +-90 degrees by angle, both directions to the right plane, and a 1 mm thin wall: 562.5 pi, 562.5 pi, 112.5 pi mm3 removed. | Second-direction vertex/offset ends, feature scope. |
| F10 | `thin_extrude` takes extrude's end conditions through a shared `_extrusion_ends` (extrude itself now uses it; 63 existing extrude/revolve/thin cases rerun): depth, both/depth2, until with end surface/vertex/body and offset/translate, next, through_all, until2, draft/draft2, direction, start/start_offset, bodies; plus `cap_ends` (CapEnds/EndThk) and `corner_radius` (AddBends/BendRad). thickness is now required by keyword or position and depth optional. thin_extrude_end_conditions on the ends_part blocks (2 mm centred wall on a 10 mm line unless noted): up to B's face/body/next 400 mm3 (joins B), 5 mm short 300, 5 degree draft 105.219 (every side of the thin outline tapers: integral (2-2ht)(10-2ht)), from z 20 5 up + 3 down 160 (z 17..25, own body), until + until2 400, start offset 5 mm z 15..25, 10 mm square with 1 mm caps 928 (800 + 2 x 64, inside the depth: z 0..20), L with the wall outside and R3 corners 280 + 40 pi; thin cuts from the Front plane (reverse) through all 400, up to next 200, up to body B 200. | Translate, scope regression, complex sketches. |
| P1 | Revolve "up to body" (swEndCondUpToBody) is accepted with any mark and silently revolves the blind angle (the dialog has no such option): swpy refuses end="body". Up to vertex refuses 3D-sketch points with every mark; a model vertex works. A thin cut, like a cut, goes against the sketch normal by default: from the Front plane under a block every end condition returns None unless reversed. FeatureExtrusionThin2 reports `"BossThin"` (merged into a body) or `"ExtruThin"`. A body proxy taken after a new sketch went stale after later features were created and deleted in the same document (selection failed: "an item is missing, deleted or belongs to another document"); finders that query again (lambdas) work. | Root cause of the stale proxies. |

### Batch 34 — rt55 (P0 backlog: surface extrude, thicken, surface cut)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| U01 | `surface_extrude` uses `_extrusion_ends` (FeatureExtruRefSurface3's T1..TranslateSurface2 line up with it); depth now optional; draft/draft2, until/end/offset/translate, next, through_all, until2, `cap_ends` (CapEnd1, plus CapEnd2 when the second side is independent). StartCond 3 takes a signed OffsetVal (no flip argument). surface_extrude_end_conditions, a 20 mm line from the front plane with a block z 20..30 and planes at z 10/40: up to z 40 800 mm2, 5 mm short 700, up to the block's corner vertex 600, next 400 (block bottom), through all 600 (block top), from z 10 up to z 40 and down to the front plane 800, start -5 mm z -5..5; a 20 x 10 rectangle: 10 degree draft 537.637 mm2 (four trapezoids), far end capped (5 faces, 800 mm2), 5 mm each way with both caps: a 2000 mm3 solid. | Face input (DeleteOriginalFace, KnitResult false). |
| U13 | `thicken(fill_volume=)`: FillVolume on a closed knitted sheet (tube capped at the top + planar bottom + knit) gives the 2000 mm3 solid it encloses (box = the sheet's, thickness unused); as a cut it removes 2000 mm3 from a block around it. Half-cylinder sheet R10 x 20, 2 mm: out 440 pi, in 360 pi, both 800 pi mm3. A sheet on two blocks merges with both, or with bodies=[A] only with A (B stays a 3000 mm3 block). | FaceIndex. |
| U14 | Curved tool: an R12 cylinder sheet through a 40 x 20 x 20 block keeps the outside as two pieces (16000 - 8327.538 mm3), reversed the inside as one (20 x the circle clipped to abs(y) <= 10). `keep_piece` other than -1 now raises ValueError. | Other multi-region tools. |
| P1 | InsertCutSurface ignores KeepPieceIndex: -1, 0, 1 and 2 all keep both pieces of the R12 cut. Surface extrude up to body (swEndCondUpToBody) creates no feature with marks 1, 2, 8, 16 or 32. Capping both ends of a closed profile extruded both ways makes a solid body whatever KnitResult is (so it cannot feed fill volume; a knitted closed sheet can). Thicken direction 0 on a knitted closed sheet went inward in the shared test document and outward in a fresh one: side 0/1 follow the sheet's face normals. | |

### Batch 35 — rt55 (P0 backlog: linear and circular patterns)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F15 | linear_pattern_directions: a 3 x 2 grid (20 mm X, 30 mm Y) of an R2 hole; reverse flips the X offsets, reverse2 the Y offsets, all four combinations exact. Direction 2 follows its edge (on the test plate -Y by default). linear_pattern_skip_pairs: SkippedItemArray is 0-based with the seed at 0 and instance (i, j) at i * count2 + j (each of the five instances checked one at a time); skip takes (i, j) pairs or ints, refuses the seed, out-of-range indices (SOLIDWORKS drops them silently: they read back empty), duplicates and skip with seed_only2 (numbering unverified), and reads the array back. geometry=True reads back GeometryPattern. | Up to reference (D1EndCondition=1 with D1EndReference/offset/UseSpacing is stored through the feature data, but the instances keep count and spacing even after rebuild), vary instance. |
| F16 | circular_pattern_directions (3 instances 60 degrees apart, hole angles): reverse -120/-60/0; second direction equal 3 over 90 degrees adds -45/-90; incremental 30 degrees with count2=3 adds -30/-60 (natively Number2 counts the seed only with equal spacing: incremental 3 gave -30/-60/-90, so swpy passes count2 - 1); symmetric=True mirrors the first direction (-60/-120) - only when direction 2 repeats direction 1's count, angle and spacing type (equal spacing 2 with incremental 1 gave only -120), so swpy passes those; skip [2] and with a second direction skip [1]. Direction-2 instances cannot be skipped (indices past count read back empty): refused. circular_second_direction updated to count2=3 for its five holes. | Vary instance. |

### Batch 36 — rt55 (P0 backlog: fillet profiles, fill surface, ruled surface)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F07 | fillet_profiles on the 20 mm corner edge of a 20 x 30 x 20 block, section area removed: circular r3 (1 - pi/4) 9 exact; asymmetric 3/5 (1 - pi/4) 15 within 1e-3 (spline approximation) with the tangent lines at 5 and 3 mm on the named faces; conic rho 0.5 (a parabola: a third of the corner triangle) within 0.4 %, asymmetric rho 0.5 2.5 exact; conic radius 2 mm 1.4299 (weight 1.0607 by integration) within 0.3 %. Readback AsymmetricFillet, DefaultDistance, ConicTypeForCrossSectionProfile, DefaultConicRhoOrRadius. Natively distance2 goes on GetTwoAdjacentFaces2()[0] of each edge (all four block edges); ReverseFace1Dir/2Dir options have no effect, so distance2_face swaps the two values and refuses edges that border it on different sides (fillet_distance2_face_mixed). Per-edge Radii with Dist2Arr or RhoArr dropped the second distance (each edge symmetric with its radius) or created nothing: profile options need one radius. Rho is clamped to 0.05..0.95 silently: refused outside. fillet_curvature_continuous: same tangent lines as circular, principal curvature at the boundary < 1/m (circular 333/m). Validation now runs before the selection. | Variable radius on curved edges / several control points, partial-edge, setback, overflow and round-corner options. |
| U05 | fill_surface_per_edge_continuity on a stadium-shaped open wall (R10 arcs, 20 mm lines, 20 mm high), boundary edges in rim order: all contact is the flat 714.16 mm2 stadium (400 + 100 pi); all tangent meets every wall with parallel normals (> 0.9999) and domes above 23 mm; tangent on one edge only meets that wall tangentially, the opposite contact edge not (dot 0.40 / 0.58), neighbours are pulled along (0.99). Curvature gave exactly the tangent surface (cross curvature at a planar wall 40.7/m in both, every sample equal) also with explicit supporting faces, and the stored patch controls read [1, 1, 1, 1] for every mode; SetCurvatureControl in ModifyDefinition returned False: refused. On an open box (sharp corners) every mode gave the flat plane: documented. fill_surface_constraint_curve: a sketch line 5 mm above the rim is on the surface (< 1e-6 m); the line's sketch segments instead were ignored silently (flat fill): refused, Sketch passed as its feature. fill_surface_merge_solid: merge knits the fill into a closed-bottom box shell (one sheet, 6 faces), solid=True makes the 12000 mm3 block. | Optimize (option 1) only creates; resolution control. |
| U11 | Tapered / perpendicular work with the reference (plane or edge) selected with mark 1 after the edges (mark 4); the coordinate vector of earlier batches gives error 1 and no faces. The creation Angle is ignored (always 3 degrees, readback 0.0524 rad): swpy sets IRuledSurfaceFeatureData.Angle afterwards and reads it back. ruled_surface_reference_vector, 10 mm from the 20 mm top edge (y 15, z 20) of a block, sheet Y/Z extent: tapered to the top plane (+Y) 0/30/90/150 degrees gives y 15..25, y 15..23.66 z 15..20, z 10..20, y 6.34..15 z 15..20 (turning towards -Z); to the side edge as the top plane; to the front plane (+Z) 30 degrees y 15..20 z 20..28.66. Negative angles are not applied and FlipDir/FlipPullDir do not change the tapered side: refused. Perpendicular to the top plane z 20..30, FlipDir z 10..20, to the front plane y 5..15. Areas 200 mm2 everywhere. Connect surface: stored, but tangent strips on two edges meeting at a corner already fill the corner (600 mm2 with or without), normal strips unchanged - not exposed. | Connect surface, sweep by a reference direction. |

### Batch 37 — rt55 (P0 backlog: base flange, modify_feature)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D10 | open_base_flange_flat_pattern: open L 20 + 30 mm, T 2, R3, 40 mm deep; Flat-Pattern unsuppressed (SetSuppression2(1, 2)), length along Y exact to 1e-6 mm: K 0 / 0.4 / 1 give 15 + 25 + pi/2 (3 + K 2) (the sketch is the outer mould line, legs minus R + T); bend_allowance 6 gives 46; bend_deduction 3 gives 20 + 30 - 3; reverse_thickness puts the sketch on the inner mould line (legs minus R: 17 + 27 + pi/2 3); symmetric K 0.5: 16 + 26 + pi/2 4. Open symmetric + reverse now allowed: extension Z -40..0 with the thickness centred (X 0..21 / Y -1..30); closed symmetric + reverse still refused. | Relief settings belong to bends between flanges (edge flange / corners, separate capability). |
| D12, C12 | modify_feature_refused: zero and negative extrude depth and a 50 mm fillet on a 20 x 30 block make ModifyDefinition return False; the refused fillet left the model without the fillet (error 1) until a rebuild. modify_feature now releases access, rebuilds and raises FeatureError ("refused"): volume back to 6000 - 4 (1 - pi/4) 4 10, no feature error, and the next edits (R3, depth 20) are exact. modify_feature_data_types: shell Thickness 1 -> 2 mm gives 12000 - (20 - 2t)(30 - 2t)(20 - t) for both; linear pattern D1TotalInstances 2 -> 3 adds the third R2 hole (volume and cylinder count). modify_feature_all_configurations: a depth edit in the active configuration is 12000 mm3 in both configurations (native scope, documented; Dims.set for per-configuration values). modify_feature_component: AccessSelections(assembly, None) on a component's feature fails; with the component (new component= keyword, feature by name looked up on the component) the depth 10 -> 30 changes the component body (6000 -> 18000) and the part's feature. | Assembly-level features (assembly cuts) not tried. |

### Batch 38 — rt55 (P0 backlog: sketch dimensions and trims)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S08 | sketch_dimension_angle_and_overdefined (top plane): auto dimension on two lines is angular (type 1), 45 degrees drives the lines to 45.000; a second horizontal driving dimension on a dimensioned line: SOLIDWORKS adds it driven (DrivenState 1) and SetSystemValue3 returns 3 - now removed (annotation Select3 + EditDelete) and FeatureError raised, the line keeps 25 mm and only angle, length and the driven dimension remain; driven=True measures 25. sketch_dimension_configurations (3 configurations, right plane): default value only in the active one (others keep the drawn 10 mm), configurations="all" everywhere, ["Alt"] only there (SetSystemValue3 options 1/2/3). | Dimensions between sketch and model geometry. |
| S11 | Found: SketchTrim, SketchExtend, SplitOpenSegment / SplitClosedSegment take the pick in sketch coordinates; swpy passed model coordinates, identical on the front plane only. On the top plane the circle trim removed the whole circle, on the right plane the line trim removed the middle instead of the end. Fixed (trim, extend, split, trim_picks entity_point); SelectByID2 picks stay in model coordinates. sketch_trim_on_planes x front/top/right: R10 circle and a 40 mm line - trim the upper half (semicircle 10 pi), the line outside (30), extend 10 -> 20, split 30 -> 10 + 20; a pick 30/30 mm off any segment and a pick on the arc for the line are refused with the sketch unchanged (a far pick used to delete the whole arc: SketchTrim uses the preselected segment). | Closest-trim fallback when two segments overlap at the pick (C09). |

### Batch 39 — rt55 (P0 backlog: projection, closest point, intersections, surface trim)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| G10 | projection_closed_and_missing: a periodic cubic spline (8 controls, closed loop of radius 5 mm around (30, 0, 10) mm) projected along -X onto the R20 cylinder with tolerance 1e-7: closed (end gap < 1e-12) and within 1e-7 of the analytic (sqrt(R^2 - y^2), y, z) at 201 samples (4.3e-8 in the probe); natively closed but 0.1 mm off radially. A source to |y| = 25 mm (past the silhouette) and one to exactly 20 mm (tangent rays at its ends): the fitted mode raised for the missed ray, the native mode returned a degenerate curve at the origin resp. a curve from (0, -20) through (-10, 0) to (0, 20) - off the surface - without error. The native mode now checks 17 sample rays and that the result starts and ends on the surface. | Certified bound, finite-face clipping (by design: surfaces). |
| G12 | closest_point_on_trimmed_face: right half of an R20 cylinder: outside point - face and surface agree (20/sqrt(925) (30, 5)); behind it the face gives its boundary line (0, 20, 10), the surface the far side; above it the face's top edge (14.14, 14.14, 20), the surface stays at z 50. NaN / inf / 2D points: natively "closest point failed" or a TypeError, now ValueError before the call. | |
| U09, C08 | surface_trim_views_and_picks: a 40 x 40 sheet on the front plane, an R10 circle tool, and a 60 x 60 sheet 10 mm in front (it hides the target in the front view): isometric, front and back views keep the 100 pi disc and leave the front sheet whole (the 3D pick finds the hidden sheet, no other-body selection); remove=True (BRemovePickedIn) with the pick inside leaves 1600 - 100 pi, with the pick outside the disc. The top view (sheet edge-on) and a pick 100 mm off the sheet fail ("Selection Failed") with both sheets unchanged. surface_trim_repeated: keep an R15 disc, then remove an R5 centre - 200 pi, rebuild passes. Probe: BSplitSystemIn / BSplitLinearIn False/True changed nothing here; a pick exactly on the circle kept the inside. | Meaning of the split flags. |
| G14 | surface_intersection_branches: cylinders R20 about Z and R10 about X (offset 10 mm): two closed loops, one each side (x > 0, x < 0), on both surfaces to 1e-12; sphere R30 and the R20 cylinder: circles at z = +-sqrt(500) mm; a plane tangent to the cylinder: the one contact line. curve_on_surface_is_refused: a line in a plane and a cylinder generator came back as their end points with UV (-1, -1); now FeatureError ("lies on the surface"), a crossing line still gives its single hit. | Native failure not provoked. |

### Batch 40 — rt55 (P0 backlog: second-direction ends, revolve scope, face extrude, thicken, surface cut)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F01 | FeatureExtrusion3 second direction: UpToSurface ignores D2, an offset needs OffsetFromSurface (5) with OffsetReverse2 / TranslateSurface2; vertex, body and next work with until2 at mark 2. extrude_second_direction_ends (ENDS, sketch at z 20, 5 mm up): down to A's top 2 mm short (z 12), 2 mm past (z 8), translated (z 12), to A's corner and to body A (z 10). Offline: end2/offset2/translate2 combinations refused. | Selected contours; assembly options (P2). |
| F02 | FeatureCut4: UpToNext and ThroughNext give the same cut. A dual cut with any up-to-surface second end returns None; ModifyDefinition reports "The end face cannot terminate the extrusion", so swpy refuses it; vertex2 and through-next2 work. cut_second_direction_ends (40 mm block, sketch at z 20): 10 mm up plus through next / to the bottom vertex, removed lengths 30, 30, 15, 10. | Assembly options (P2). |
| F03 | FeatureRevolve2 Dir2Type UpToVertex and OffsetFromSurface (OffsetDistance2 / OffsetReverse2, mark 64); UpToSurface ignores the offset. revolve_end_conditions: 30 degrees then to the block corner 152.005 (30 + 360 - 238.0), to the right plane 5 mm short / past 30 + 70.47 / 30 + 109.53 (Simpson), right plane then corner 212.005. Feature scope takes mark 1 (8, 4, 128, 256 are ignored for a boss and fail a cut): revolve_feature_scope - a full ring through two blocks joins / splits only the chosen block (1200 + 9424.778 - 600; 300 + 300, other block 1200). A sketch point (Select4 or SelectByID2 EXTSKETCHPOINT, marks 0..128) is never accepted as the up-to-vertex target: refused. | |
| F10 | thin_extrude passes end2/offset2/translate2 to _extrusion_ends. thin_extrude_end_conditions: translated 5 mm short of B 300, scoped to A from z 20 to B and A 400 (B stays separate), from z 20 5 up and down to 2 mm above A 260 (3 bodies) or to A's corner 300, a 10 mm square with a R2 circle 800 + 80 pi (both walled). | |
| U01 | FeatureExtruRefSurface3's last two arguments are DeleteOriginalFace and KnitResult. A face extrudes its outline (four walls, 400 mm2 for a 20 x 20 face 5 mm). Kept face + knit: SOLIDWORKS deletes the whole solid (volume 0) - swpy knitted always, now only with delete_face; knit=True without it is refused. surface_extrude_face: kept (solid 1600 + walls 400), deleted and knitted (one 5-face sheet 1600, z 0..15), deleted unknitted (sheets 1200 and 400). surface_extrude_end_conditions[direction]: 10 mm along a 45 degree 3D sketch line, 141.421 mm2, z 0..7.071. | |
| U13 | FaceIndex (0, 1, 2, -1) changes nothing on a planar or L-shaped sheet. With two sheets selected (bodies or faces) it picks the one that is thickened and the other is removed. thicken_one_sheet: two sheets refused with nothing changed; both faces of an L sheet thicken it once (x to 62, y to -2). | |
| U14 | surface_cut_square_wave: a square-wave sheet (x -15, -5, 5, 15) cuts the 40 x 20 x 20 block into five strips: the default keeps the two 10 mm strips (4000 each), reverse the 5, 10, 5 mm strips (2000, 4000, 2000). | |

### Batch 41 — rt56 (P1 high-value: sketch)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S04 | No bug. sketch_transforms: a R1 circle at sketch (7, 3) mm on front/top/right, a plane at 30 degrees about Y, a plane 15 mm above top, the block's z 20 and x 40 faces, extruded 1 mm: to_model lies on the cylinder axis (distance 0) at (7,3,0) / (7,0,-3) / (0,3,-7) / (3 cos 30, -7, 1.5) / (7,15,-3) / (7,3,20) / (40,3,-7) mm; to_sketch inverts it; 2 mm along X x Y maps to sketch z 2. | |
| S12 | No bug. sketch_curved_extend_split x front/top/right: quarter arc R10 extended to x = -6 (22.143 = 10 x 126.87 deg), then from the other end round to the same line (44.286); half arc split at 60 deg 10 pi/3 + 20 pi/3 with a coradial relation (28); circle split at 0/90 deg 5 pi + 15 pi; horizontal line split 5 + 15, horizontal plus collinear (27); split 5 mm off the line, beyond its end, and extending a lone line refused, sketch unchanged. | |
| S05 | Found: SketchUseEdge3's Chain does nothing (model edges and sketch segments, also SketchUseEdge2 / SketchUseEdge: only the selected entity converts) - chain=True now refused. InnerLoops=True converts only the inner loops, not outer plus inner (documented). Geometry edge-on to the sketch plane converted to nothing and project returned [] - now FeatureError. sketch_project: top face of a 40 x 40 x 20 block with a R5 hole and a R4 edge fillet onto a plane 10 mm above: outer loop 36, 36, 40, 40 + quarter arc 6.283; inner_loops only the hole 31.416; one edge 36; four edges; onto a 30 degree plane X edges x cos 30 (34.641, 31.177), the arc an ellipse 5.870; onto the top plane FeatureError, sketch empty. | |
| S06 | Found: CapEnds was fixed at 0 (now cap_ends arc/line), a zero distance silently duplicated the segments (now refused). MakeConstruction 1/2/3 = base / new / both (construction=True already 2; base_construction added). sketch_offset x front/right: 20 x 10 rectangle from one side with chain 2 mm out 24 x 14, in 16 x 6, both 8 segments, no chain only that side (20); open step chain both ways with arc caps (two R2 semicircles) or line caps (4 mm); construction flags on new / original only; dimensions=True adds one 2 mm display dimension; 6 mm inward fails (FeatureError, 4 segments left). | |
| S07 | Found: AddRelation PARALLEL with one line crashed SOLIDWORKS (RPC failure, process gone; not repeated). TANGENT between two lines returns a relation and records it without moving anything; CONCENTRIC between two lines adds nothing and returns the previous relation; HORIZONTAL then VERTICAL on one line leaves the sketch over-defined (status 4); EditUndo2 does not remove a relation. 'equal' / 'midpoint' / 'collinear' / 'pierce' raised AttributeError (enum names SAMELENGTH, ATMIDDLE, COLINEAR, ATPIERCE). Now: GetAllowedRelations is checked first (one line: horizontal, vertical, fixed; two lines: no tangent or concentric), the count must grow, an over-defining relation is removed with DeleteRelation and raises; two coincident points merge (one point deleted, no relation recorded) and are accepted when merged. sketch_relations x front/right: parallel, perpendicular, tangent, point on line, merged ends, concentric, equal lines and circles, midpoint, collinear, perpendicular to a fixed line - residual 0 and the native relation type. sketch_relation_refused: tangent lines, one-line parallel, concentric lines, conflict - FeatureError, relations, status and geometry unchanged. sketch_relations_pierce_and_3d: a sketch point pierces a 3D line at (10, 5); a 3D line made parallel takes (1, 1, 1)/sqrt 3. | Symmetric, other relation kinds. |
| F08 | InsertFeatureChamfer: angle-distance puts distance on the edge's second adjacent face (GetTwoAdjacentFaces2()[1]) and distance tan(angle) on the first; FlipDirection swaps them. Distance-distance: Width on the second face, OtherDist on the first, FlipDirection has no effect - distance_face added (flip or swap). swChamferEqualDistance (16) creates a feature that removes nothing (not exposed). 90 degrees fails. An oversized chamfer is a plane cut (20 mm on a 20 mm face reaches the bottom edge, 40 mm leaves 2000 of 24000 mm3), no error. Vertex chamfer: VertexChamDist1..3 along vertex.GetEdges() order, volume d1 d2 d3 / 6. chamfer_sides: 30 degrees 4 mm legs (2.309, 4) / swapped with distance_face=top, 2 + 5 mm (5, 2) / (2, 5), removed 20 x legs; chamfer_vertex 2/3/4 mm removes 4 mm3 with each distance along its edge, 3 mm equal 4.5; chamfer_propagation on a R5-filleted corner: propagate runs round (0.5 x 60 + Pappus 3.665), without it stops near the tangent point. | |
| F14 | InsertMirrorFeature2: bodies take mark 256 (0 and 1 fail). A feature mirror whose copy floats off the body raised nothing in swpy before: the native warning ("instances are disjoint") now raises and nothing is left; a mirror without faces is removed and raises. Body mirror: merge=True needs the body to touch the plane (else "Failed to merge"), merge=False keeps two bodies. mirror_feature: a dia 6 boss mirrored about x = 16.75 adds 45 pi (geometry pattern or not); mirror_body touching merged 12282.743 / separate 2 x 6141.372, apart 2 x 4141.372 / merge refused; mirror_sheet_knit one 800 mm2 sheet or two. | Scope options. |
| F11 | No bug. InsertMultiFaceDraft: faces widen away from the neutral plane by default (the part grows), FlipDir narrows them; PropType 1/2/3/4 = tangent / all / inner / outer loops (exposed as propagate). draft_faces_modes, 0.1 rad: block sides from the bottom 12000 + 50 t 400 + 4 t^2 8000/3 (reverse - 50 t 400), from the mid plane 12000 + 4 t^2 2000/3, one side + 0.5 x 20 x 20t x 30, one side with outer loops = all sides, cylinder frustum out / in, one side with inner loops also drafts the R4 hole (narrowing up) - all to 1e-4 mm3. 90 degrees refused. | Parting-line / step drafts. |
| D01 | No bug in the planes; usability: reference_plane took only native constants and its flips differ per constraint - OptionFlip (256) does nothing for tangent, OptionReferenceFlip (8192) picks the other tangent side. Names with ' flip' now choose the right bit. reference_planes (n . x = d): offsets along the reference normal (front +-5, top 25 / 15, bottom +5 at z = -5), distance 10 from the x = 20 face 30 / flip 10, 30 degrees about Y (-0.5, 0, 0.866) / flip (0.5, 0, 0.866), three vertices (0, -2, 3)/sqrt 13 at 30/sqrt 13, parallel through a vertex z 20, perpendicular to a Z edge at its top vertex, mid of top and bottom z 10, tangent to an R5 cylinder at x 40 parallel to right: x 35 / tangent flip x 45. An angle without an axis fails (FeatureError). | |
| U12 | Found: InsertSewRefSurface's first argument is UseGapFilters (then TryToFormSolid, MergeEntities, KnitTolerance, MaxValueForGapRange); swpy passed False, and without gap filters SOLIDWORKS ignores the other three - a closed 20 mm box of six sheets stayed a six-face sheet with solid=True, coplanar faces never merged, a 0.05 mm gap knitted whatever the tolerance. With gap filters: the box becomes the 8000 mm3 solid; an open box with solid=True gives a five-face sheet without error (now removed, FeatureError); a 0.05 mm gap needs both tolerance and gap range >= 0.05 mm (1e-5 fails with feature error 1, 1e-4 closes it: 8006.667 mm3); merge joins two coplanar squares into one face. knit_modes (5) and knit_merge (2) pass; existing knit users (surface_knit, thicken bases, fill_surface merge/solid) pass unchanged. | Gap filter range separate from tolerance. |

### Batch 42 — rt56 (raw COM most used by scripts: documents, units, material, deleting features)

Chosen from the raw calls left in examples/gearbox and the tests: every script created parts with
NewDocument + the default template and set MMGS with SetUserPreferenceInteger, closed documents with
CloseDoc, computed mass from its own density table, and deleted features with Select2 + DeleteSelection2.

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| M06 documents | Found: CloseDoc closes a document with unsaved changes silently (changes lost) - close() refuses unless save=True / discard=True. OpenDoc6 of a missing file returns (None, 2 = swFileNotFoundError, 0); an open document is returned again. new_part_units x mm/cm/m/inch: the default template is IPS (3); units read back, a 10 mm cube is 1000 mm3 in every system, units can be changed later; new_assembly. open_activate_close: saved and closed part gone from the open documents, reopened with its volume, a second open returns the same document, activate makes it active, dirty close refused, save=True keeps a global, discard=True drops one, a missing file raises FileNotFoundError. | |
| M06 material | Found: SetMaterialPropertyName2 returns nothing and ignores unknown names (the old material stays) - set_material reads back and raises ValueError with difflib matches, restoring every configuration. An empty database name searches every database; an empty name removes the material (density back to 1000). material: Plain Carbon Steel 7800 kg/m3, 7.8 g on a 10 mm cube; misspelt name and wrong database refused with steel kept; None removes; 'all' sets two configurations; materials() reads 259 entries from SOLIDWORKS Materials (UTF-16 .sldmat, read-only). | Per-body and component materials. |
| M06 delete_features | Found: swDelete_Children is 1 and swDelete_Absorbed 2; deleting a parent with option 0 leaves its children failing (problems() reports them); a multiple selection deletes only part of it (Sketch2 + cut: only the cut; extrusion + its children: only the extrusion); swDelete_Children refuses an absorbed sketch. Now: dependents (GetChildren, recursively) are refused unless children=True, features go one at a time from the end of the tree, built-in features (up to the origin) are refused before anything changes, a string is one name. delete_features (7): refused with nothing changed; children 3 features; children + absorbed 4; a leaf by name; leaf + absorbed with its sketch; a Sketch object with its cut; front plane refused - no problems left in any case. Mates are subfeatures of the Mates folder (not in GetFeatures(True)) and were refused as built-in: the tree now includes subfeatures; delete_mate removes a coincident mate. | |

### Batch 43 — rt56 (tier 2: advanced mates, component patterns, mirror components)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A03 advanced mates | CreateMateData works for width, symmetric, hinge, slot, linear coupler, universal joint, profile center and lock (ErrorStatus 1 = no error). Width takes TabSelection / WidthSelection arrays; hinge EntitiesToMate is indexed by swHingeMateEntityType_e (concentric, coincident pairs); the linear coupler takes MateEntity1/2 singly. Found: profile center's FlipDimension=False offsets the second part into the first (now distance is a gap, flip overlaps); the linear coupler's Reverse is stored and read back, also after ModifyDefinition, but never changes the motion (flip refused). Cam follower: original B43 probes crashed (RPC failure, three restarts); R3 follow-up recovers the marked-selection path on multi-face cam contours (see below). Path: CreateMateData returns None - not exposed. width_mate (5): centred -10..10 in a 30 mm groove, free keeps the 3 mm offset, 2 mm from either end, 25 % of the 10 mm travel; slot_mate (5): centre 0, free 10, 5 mm from the +x end (15, flip -15), 25 % from the +x end (10); symmetric_hinge_lock: mirrored faces at x +-20, hinge axes and faces aligned, a locked block refuses a moving distance mate (OverDefinedAssembly); profile_center (3): touching, 3 mm gap, 3 mm overlap with flip; linear_coupler (2): 10 mm drive moves the other 20 / 5 mm; universal_joint: 30 degrees in, 30 out, no mate errors. | Unsplit periodic cam faces (native crash), roller followers, other unverified cam contours, path, hinge angle limits. |
| A07 | Found: the local pattern data ignore D1Axis / SeedComponentArray / Axis assignments (CreateFeature returned None); they take references from the selection, marks as in the API help examples (components 1, direction / axis / pattern feature 2, direction 2 4, sketch 16). swpy's _select could not select components (IComponent2.Select4 takes three arguments) - fixed. The circular pattern's EqualSpacing always spreads over 360 degrees whatever Spacing says - a partial total is passed as its step. component_linear_pattern (2): 3 x 25 mm; 2 x 2 with a 30 mm second direction; component_circular_pattern (3): full circle 90 degrees apart, 180 degrees total 60 apart, 30 degree steps; component_feature_sketch_mirror: pins copied onto three patterned holes, blocks centred on two sketch points, a block mirrored to x -40..-20. Existing assembly tests (31 chained, 26 others) pass with the selection fix. | Curve / chain patterns, opposite-hand mirror. |

### Batch 44 — rt56 (tier 2: sheet metal)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D13 flanges | Edge flange through the native recipe (InsertSketchForEdgeFlange, the edge converted into the profile sketch, a rectangle on it, EdgeFlangeFeatureData.AddEdges + CreateFeature). Found: with several edges SOLIDWORKS sizes the edges after the first from their profile sketches (the inner virtual sharp) whatever OffsetDimType says - several edges take length_from='inner' only. edge_flange (7) on a 60 x 40 x 2 R1 plate: outer 15 ends 13 above the face, inner 15, tangent = outer at 90 degrees, outside +t, bend_outside +t+r, R3, 60 degrees (15 sin 60); added volume equals 60 (2 (h-1) + 2 pi - 6) / 60 (2 (h-3) + 4 pi - 10) to 1e-3 mm3; two edges inside / outside (other references refused, nothing made). miter_flange (2): the right-plane profile along the top edge gives the inner-length flange (1696.991 mm3), along two edges a mitred second flange. | Up-to-vertex / surface lengths, per-edge profiles, reliefs. |
| D13 hems, bends | hem (5): open (gap + t = 3 high), closed, tear drop and rolled (2 r + t), outside (moves out). Double hem: InsertSheetMetalHem2 returns None with every argument set tried; Reverse changes nothing - neither exposed. Found: SketchedBendFeatureData.SetFixedFace is ignored; the fixed side is where the face is picked (SelectByID2 point) - fixed is a point, checked to lie on the picked face (SelectByID2 also picks faces a ray through an off-face point hits). sketched_bend (6): either half fixed, 45 degrees, reverse (down), centerline, off-face point refused; volume unchanged. lofted_bend (2): formed 350 degree cone R20/R10 h30 t1 = t x slant x angle x mean mid radius to 0.01 mm3; bent smaller (thickness direction 1 and 2 return None - material inside only). | Formed/bent facet options other than bends per segment. |
| D13 convert, corners, flat | InsertConvertToSheetMetal2 returns a bool and adds SolidToSheetMetal + Sheet-Metal + Flat-Pattern + folders (the feature is found by type). convert_to_sheet_metal (3): block 60 x 40 x 20 from its bottom face with 4 / 2 / 0 bend edges - flat 94.28 x 74.28 / one-sided / 60 x 40 x 2. InsertSheetMetalBreakCorner (void): break_corner (2) fillet 2 (25 - 25 pi/4), chamfer 25 mm3. Found: SetBendState returns 0 and changes nothing visible; flatten unsuppresses the Flat-Pattern. flat_pattern_export: 60 x 52.1416 flat (37 + 12 + pi/2 (1 + 0.5 x 2)); ExportToDWG2 needs the saved path (refused before saving); DXF outline 4 lines, with bend lines (option 4) the bend line at 37 + pi/2. | Other DXF options (hidden edges, sketches, forming tools), DWG content. |

### Batch 45 — rt56 (tier 2: motion studies)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A08 | API help (IMotionStudy, ISimulationMotorFeatureData, the linear motor and external-event examples, read in the built-in browser) shows the motor needs its motion set: ConstantSpeedMotor(speed) / DistanceMotor(distance, start, duration) / OscillatingMotor(amplitude, frequency). B31 had set Location and DirectionReference only - the motor existed with no speed. With ConstantSpeedMotor(10) the pin turns 2.5 rad by 0.25 s (rad/s, SI); SetTime + Component2.Transform2 give the positions (IMotionStudyResults still all zeros in Basic Motion). GetSupportedStudyTypes reports 7 but StudyType 4 (Motion Analysis) did not stick: the SOLIDWORKS Motion add-in (cmotionsw.dll) is installed but was not loaded (B46: loaded, see there) - motion_study(kind='analysis') raises and deletes the new study when it is not loaded. Found: ActivateMotionStudy('Model') returns to the model (components back); a study created while another is active starts at that study's time (motion_study goes to the Model tab first); CreateFeature returns None or an earlier motor for a study's later motors, and GetMotionFeatures can miss a new study's first motor (the new motor is found by name, the return value as fallback); SetTime returns False when the time does not change (GetTime checked instead); Basic Motion runs at 16 frames/s - constant speeds within 1e-5 rad, a distance motor's end point exact, but intermediate positions of distance and oscillating motors differed between calculations (a linear ramp in one session, an S-curve in the next; an oscillation within 0.01 rad of 0 at its period). One crash (RPC failure) while reading ISimulationMotorFeatureData.DriveType (documented as set-only) - not read. motion_rotary_motor (4): 10 rad/s, reverse, distance end points, oscillation period; motion_linear_motor: 5 / 10 / 20 mm at 10 mm/s within 2 um, no turn; motion_study_management: named studies found again with motor and duration, a new study from model positions, later motor returned, delete, analysis refused without leftovers (before the add-in was loaded), times outside the duration and parts refused. | See B46. |

### Batch 46 — rt56 (Motion Analysis)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A08 analysis | Correction to B45: the SOLIDWORKS Motion add-in was installed (cmotionsw.dll) but not loaded; with it loaded (Tools > Add-Ins, also at start-up) StudyType 4 sticks. Found: Motion Analysis outputs 25 frames/s (Basic Motion 16) and SetTime shows the last frame at or before the time while GetTime still returns the time asked for (0.5 s showed the 0.48 s frame) - poses() now snaps down to frames and reports the frame time. IMotionStudyResults gives real values in Motion Analysis but always those at the end of the study (the time argument is ignored: 0, 0.1, 1, 400, -1 all alike), linear values in SI, angular velocity / acceleration / Euler angles in degrees whatever the document's angle unit - end_state converts them to radians; GetForceFromMate / GetTorqueFromMate give the mate reaction (torque about the assembly origin). Gravity: Axis 0/1/2 + ReverseDirection (default Z reversed = -Z), Strength m/s2. Force / torque: ForceType is get-only (swFmAEMLinearForce vs swFmAEMTorque decide), action-only constant via ActionLocation / ActionDirection / FunctionConstantValue. Spring (swFmAEMLinearMotionSpring): CreateFeature returns None until coil, wire diameter and coil count are set as in the API example; then an AEMLinearSpring with the end faces exists but moves nothing (0.1 and 100 N/m, 5 mm off its free length), and later attempts in the session return None again - not exposed. motion_analysis_gravity (2): fall / rise g t2/2 at 0, 0.2, 0.28 (0.3 snapped), 0.4 s to 1e-6 m, end velocity g 0.4, acceleration g, centre of mass; motion_analysis_force (2): 0.1 N gives F t2/2m (636.62 mm in 0.2 s), 1e-6 N m gives T t2/2I and end angular velocity T t/I (rel 1e-6); motion_analysis_mate_load_and_motor: concentric mate under -Y gravity carries m g = 0.030808 N and m g x 0.03 N m, motor pose at the 0.24 s frame -2.4 rad, end angular velocity -10 rad/s. | Springs, dampers, contact, step / harmonic / expression forces, results over time (only through poses), AVI. |

### Batch 47 — rt56 (motion springs, results per step)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A08 springs, history | Correction to B46: the spring did work - in the B46 probe its ends were exactly its 20 mm free length apart, so it carried no force. With free length 30 mm (10 mm compressed) and 0.1 N/m a Motion Analysis spring (swFmAEMLinearMotionSpring, coil sizes as in the API example) pushes the 3.1416 g pin 10 (1 - cos w t) mm, w = sqrt(k/m): 2.20 / 10.08 / 20.00 mm at 0.12 / 0.28 / 0.56 s. Setting BaseComponent makes it do nothing, so it is left unset. In Basic Motion that type moves nothing; the plain swFmAEMLinearSpring (no coil sizes) moves, but roughly (13.4 to 17.9 mm where 20 is due, varying between runs). Results over time: SetTime before GetResults, or a fresh results object, still gives the end of the study, against the API help ("at the specified time"); but DMotionStudyEvents.OutputTimeStepChangeNotify, with SetFireOutputTimeStepEvents(True) (left False no event came), fires about every 1.6 ms during Calculate and the results read in it are the current step's (free fall matched g t2/2 to 1e-6 at each). pythonnet attaches the handler on the interop event interface. motion_spring (2): analysis to 2e-5 m of the formula, basic rising and 0.5 to 1.1 of it at 0.5625 s; motion_analysis_history: >100 steps to 0.2 s, position F t2/2m and speed F t/m at every step (1e-6), mate force m g and torque m g z_cm (rel 1e-4) at every step, last step = end_state; motion_arguments_rejected (+4). | Dampers, contact, step / harmonic / expression forces, AVI. |

### Batch 48 — configurations and design tables

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| M07 configurations | AddConfiguration2 with a parent makes a derived configuration (IsDerived, GetParent, parent's GetChildren); IConfiguration.Name renames (the active one too); Description, Comment, AlternateName + UseAlternateNameInBOM (BOMPartNoSource 8; cleared back to 1). SetConfigurationParams takes design-table headers and text: a dimension without a unit is in document units, "0.03m" / "1in" are converted; $STATE S/U; an unknown header or state value returns False (the error names the refused headers, found one by one). GetConfigurationParams returns text in document units plus $COLOR. A configuration that SetConfigurationParams creates is a design-table configuration: a later table update listed it in a modal "Delete Configurations?" prompt (seen twice; one created with AddConfiguration2 first was not listed), so set_configuration_params creates it first. Assembly: $CONFIGURATION@comp<n> and $STATE@comp<n> (R/S) set component configuration and suppression. configuration_management (inch template: text in inches), offline value conversion, component_ref, argument rejection (+25). | Configuration-specific properties beyond $PRP, display states, BOM child display. |
| M07 design tables | InsertFamilyTableNew leaves the table open in place with one placeholder row ("First Instance", no configuration made); UpdateTable(2, True) closes it. Edits: Attach, then cells through the IDesignTable.Worksheet (late-bound Range.Value2), UpdateModel, Detach, with Windows messages pumped (DoEvents) between steps; in-place EditTable2(False) deadlocked SOLIDWORKS and Excel (Server Busy / OLE wait) on a repeat. Cells take unit text ("0.015m" gave 15 mm). GetTotalRowCount / GetEntryText do not see rows added after creation (the exported workbook had them), so rows are read from the worksheet's UsedRange. SaveAsExcelFile exports; DeleteDesignTable keeps the configurations. InsertFamilyTableOpen returned False for every .xlsx / .xls tried (saved part, long and short paths). On this machine the ChemDraw for Excel add-in (machine-wide COM add-in, LoadBehavior 3) raises VBA error 80010108 "Method 'Name' of object '_Workbook' failed" or "Code execution has been interrupted" in some embedded workbooks, which blocks the call until the dialog is closed; a per-user LoadBehavior override did not stop it loading. design_table_part (SI, unit text, $STATE bools, update with a new row, export, second table refused, delete), design_table_assembly (component configuration and suppression by set_configuration_params and by a table). | Linked tables, row deletion, table options (allow model edits, warnings). |

### Batch 49 — drawing annotation, second set

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| N02 | `dimension(kind="angular" / "chamfer")`, `tolerance`, `surface_finish`, `datum`, `geometric_tolerance`, `table`, `revision`, `hole_table`, `projected_view`, `auxiliary_view` in swpy.drawing with Model wrappers. Angular: AddDimension2 on two lines gives the angle on the side of the text position; the default places it on the bisector between the segments (135 deg at a chamfered corner). Chamfer: Extension.AddSpecificDimension(swChamferDimension) with the chamfer edge first - dimension 0 is the 45 deg angle, dimension 1 the chamfer edge's length (4 sqrt2 for a 4 mm chamfer; shown "4 X 45.00 deg"); the other order measures the other edge. Tolerance: IDimensionTolerance.Type, then SetValues (SetValues2 returned False on drawing dimensions and left 0/0); fits through SetFitValues. Geometric tolerance: SetFrameSymbols with the swGcs / swGtolMatCondition integers; SetFrameSymbols2's strings are taken as they are (my "<IGTOL-POSITION>" was stored and read back but set no symbol, GetFrameSymbols 0). Revision table: a sheet holds one, InsertRevisionTable2 returned None when it had made the table in a call before and on every later call, so the sheet's RevisionTable is used. Hole table: origin vertex selected with mark 1 and the hole edges with mark 2 (select data bound to the view). tolerances_angles_symbols, tables_and_views (+2), drawing_arguments_rejected (+19). The PDF showed every item: "(36 +-0.1)", the diameter with +0.05/-0.02, 135 deg, "4 X 45.00 deg", Ra 1.6 and the parallelism frame with leaders to the top edge, datum A on the bottom edge, A1 at the hole, the revision row. | Ordinate dimensions, broken-out / half / offset sections, break views, weld symbols, revision clouds, hole-table tag ordering. |

### Batch 50 — weldments

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| W01 | New swpy.weldments with Model wrappers. Profiles are read from the configured weldment-profile folder (9 standards here: iso, GB, DIN, ...), sizes from the library part's configurations (sw.GetConfigurationNames on the closed file). InsertWeldmentFeature, then CreateStructuralMemberGroup with Segments as a dispatch array (a plain list was not taken) and InsertStructuralWeldment5(path, 1, True, groups, size). A rectangle's 4 segments in one group with end mitres: 4 bodies, volume = section area (from a straight member, 534.80 mm2 for ISO 40 x 40 x 4) x 1.4 m to 1.8e-5 (13 mm3 more on 749 cm3); cut list 2 x 440, 2 x 340 mm. Two segments in two groups of one feature: SOLIDWORKS trims the later group against the earlier one itself; made in two features they overlap, and InsertWeldmentTrimFeature2(swEndConditionTrim, WeldGap, 0, [upright], [crossbar]) removes exactly area x 20 mm. My first probe picked the upright as "the body that is not the crossbar" from a second bodies() call - new wrappers, so it was sometimes the crossbar itself, which the trim recorded as None (feature error 1, nothing trimmed, about half the runs); trim now refuses a body in both lists. InsertEndCapFeature2 (thickness, given offset, offset) on 3 end faces: 3 x 36 x 36 x 5 mm3 exactly; InsertGussetFeature2 with a triangle (BIsProfile False - True means polygon, which with no polygon sizes made nothing) 60 x 60 x 5: 9000 mm3 exactly. Cut list: SolidBodyFolder.UpdateCutList, CutListFolder items, properties through CustomPropertyManager.Get6 (LENGTH is display text: 0.439928 m in an inch part). InsertFilletBeadFeature3 (with the API example's arguments, with and without the faces also selected) and InsertCosmeticWeldBead2 returned None for two touching members. weldment_frame_and_cut_list, weldment_trim_caps_gusset (+2, both twice), weldment_arguments_rejected (+13). | Weld beads, custom profiles, inward / chamfered end caps, polygon gussets, sub-weld folders, cut-list templates in drawings. |

### Batch 51 — curve, sketch and table patterns

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F17 | `curve_pattern`, `sketch_pattern`, `table_pattern` in swpy.build with Model wrappers. Curve: features at mark 4, the curve at mark 1, CreateDefinition(swFmCurvePattern) with D1InstanceCount, D1Spacing or D1IsEqualSpaced, D1ReverseDirection, alignment and curve method. A 6 mm hole at (-35, -25) mm on a 100 x 80 plate along the bottom edge: 4 at 20 mm gives x -35, -15, 5, 25 exactly; equal spacing of 5 spreads them from the seed to the edge's end (21.25 mm apart), not over the whole edge; 6 round a 20 mm circle are 60 degrees apart. A first probe on an edge picked by its direction alone patterned nothing (1 hole) - the copies ran off the plate. 4 at 40 mm makes 2 of the 3 copies and a reversed run none, both kept silently: the pattern's face count is checked against the seed's times the copies, and a short pattern is deleted and raises. Sketch: FeatureSketchDrivenPattern(centroid, geometry) with the sketch at mark 64: holes on the 3 points exactly. Table: coordinate system at mark 16, PointArray flat (x, y, z) triples in the coordinate system's axes (pairs were read as triples), the copies' centroid positions, the seed not listed: (0, 0, 0) and (20, 10, 0) in a system at (10, 5) give holes at (10, 5) and (30, 15); a point off the plate fails with SOLIDWORKS' "disjoint" warning. Fill (swFmFillPattern, face 16384, direction edge 1, square layout by spacing, then every property of the API example) ended the SOLIDWORKS process both times (RPC failed): not exposed. curve_pattern, sketch_and_table_patterns (+2), driven_pattern_arguments_rejected (+15). | Fill pattern, curve second direction, skip lists, vary-sketch, body patterns. |

### Batch 52 — sheet metal: jog, closed corner, gusset

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D13 jog, corner, gusset | `jog`, `closed_corner`, `gusset` in swpy.sheetmetal (Model.jog, closed_corner, sheet_metal_gusset). Jog: there is no feature definition for it; ModelDoc2.InsertSheetMetalJog with the sketch and the fixed face selected returned None and made nothing with the angle in radians (every selection order tried) - it takes degrees: 90 makes a right-angle jog (type Jog). Bend radius None reads the Sheet-Metal feature's. On the 60 x 40 x 2 plate, a 5 mm jog at y = 20: 'inside' (swJogDimensionPositionInsideOffset) shifts the far faces 5 (z 0/-2 to -5/-7), 'outside' 7 (5 clear); 'overall' shifted them 4 and 6 - no clean reading, not exposed. Volume unchanged and the flat pattern 60 x 40 again in all. Closed corner: InsertSheetMetalClosedCorner with the end face to extend at mark 1 and the other flange's end face at mark 1073741824 (as in the API example; with its side face instead nothing is made), then type and gap through the definition (it is created as overlap, gap 0.2). On two 15 mm flanges leaving a 2 x 2 corner gap, gap 0.5: underlap runs the right flange to y 40 and stops the top one at x 57.5; overlap the reverse (60 / 37.5); butt ends both 0.354 = 0.5 / sqrt 2 short (0.5 across the diagonal). Overlap / underlap with 0.1 mm: SOLIDWORKS "intersects itself after bend operations" - refused, feature deleted. Sheet-metal gusset: InsertSheetMetalGussetFeature3 with the two flat faces of the bend, indent-depth dimensioning, offset from the bend's end: a flat back exactly 10 wide centred at 60 - offset; the back is the 45 degree line z = y - 30.343, exactly 5.000 (the depth) from the inner arc's midpoint; the flat pattern unchanged. The SOLIDWORKS process ended once during the probes (several documents open); after a restart all cases ran. jog (3), closed_corner (3), sheet_metal_gusset (3), sheet_metal_jog_corner_gusset_arguments_rejected (+14). | Jog 'overall' dimension, up-to-vertex/surface jog offsets, overlap ratio, open bend region, gusset profile dimensioning (legs / angle), draft and fillets, custom gusset profiles. |

### Batch 53 — Boundary Surface (C02)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| C02 boundary surface | `boundary_surface(direction1, direction2=None)` in swpy.build (Model.boundary_surface). The documented protocol is in the InsertNetBlend2 remarks (local sldworksapi.chm). The mark is curve number x 8192 + direction (8193, 16385, ... / 8194, 16386, ...). Inputs are sketches or faces; sketch segments go in through a selection group, `SelectByID2("Unknown", "SELOBJGROUP", ..., mark)`, which takes in the selected segments with that mark (GetSelectedObjectType3 reports the group as 155, not swSelOBJGROUP 207). The official example selects model edges. InsertNetBlend2 returns None even when the feature is made: the new feature is taken from the end of the tree and must be a NetBlend. Probes (debug/r5_boundary): whole sketches, edges and one segment group (one segment, or a two-segment chain) all work. A second group, made in any order (each curve grouped in turn, or all selected first and then grouped mark by mark), killed SOLIDWORKS while being made, in 3 of 3 runs. Ungrouped segments (the group call failed on a mismatched mark) killed it in InsertNetBlend2, which is the R5 recursion. So `boundary_surface` refuses a second segment curve before any native call, and checks that the group holds exactly the segments of its mark before calling InsertNetBlend2. Live test, with A B C D a skew quadrilateral (D lifted 10 mm): whole sketches 2 x 2, the first surface's own edges 2 x 2, and one direction with two curves are each one NetBlend face with exactly the four corners. Their area matches the bilinear patch integrated independently (Gauss-Legendre, relative 2.4e-8), and the free edges are the four sides. A-B as a two-segment chain A-M-B gives two faces split at M and at the middle of C-D, with free edges A-M, M-B, C-D, A-C, B-D. All of these are unchanged after ForceRebuild and after save and reopen. Offline: 10 argument cases refused before native access. Second round: `trim=True` (TrimCurves for direction 1). Direction-1 lines that run 10 mm past the direction-2 lines reach their ends without trim; with trim the result is exactly the A B C D bilinear patch. Three curves per direction, with splines in direction 2: every curve lies on the surface. Parent edit: a ruled surface between a line on Front Plane and one on Plane1 rebuilds to 40 x hypot(20, 40) when Plane1 moves from 30 to 40 mm. Documented but not working, so not exposed: (1) SetNetBlendCurveData tangency. Normal to profile (1), direction vector (2), tangency to faces (3) and minimum twist (10) were each tried with the call before or after the selection and with 0- or 1-based indices. The definition reads back type 0 and length 0, and the surface stays the plane. (2) BlendClosed: three lines with closed=True gave the open surface. (3) IBoundaryBossFeatureData ModifyDefinition, the only other route: it returns False and leaves the feature with error 1 and no faces, even with nothing changed. (4) Edge chains: SELOBJGROUP over two selected edges returns False and clears the selection. (5) A macro was recorded in the UI for a boundary surface with Tangency To Face. The UI additionally selects each adjacent face at curve mark + 256 and calls SetNetBlendDirectionData for both directions. The UI result is tangent (edge normals equal the strips' normals). The replayed calls, and the recorded macro run unchanged through RunMacro2, both build the flat untangent surface: tangency is out of the API's reach. | Tangency, closed and edge chains (native: see left), more than one curve given as segments (native crash), alignment (boss only). |

### Batch 54 — sweep/loft orientation and ends, rib draft, shell edit, inactive dimensions, components, drawing views, export options

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| F04/U03 sweep orientation | `sweep(orientation=, direction=, align_end_faces=)`, also `surface_sweep(orientation=, direction=)`. Native codes from the ISweepFeatureData TwistControlType remarks: guide 2, guides 3, minimum twist = PathAlign 10, direction vector = PathAlign 2 with SetPathAlignmentDirectionVector. A direction given at creation (selected with mark 8, PathAlign 2) is not taken: the feature reads 0 and builds something else. It is set afterwards through ModifyDefinition, which holds. Live, with a 10 x 4 rectangle on a 30 mm straight path and helical guides from its corners turning 90 deg: one or two guides put the far end at the rectangle turned 90 deg exactly; the volume stays 1200 mm3 (rel 5e-3, spline guides). A surface sweep of the diagonal between the two guides ends turned 90 deg, with the helicoid's area. On a 3D helix path, minimum twist ends differently from follow-path. Direction = Right Plane keeps the 10 mm edges parallel to X (end face exactly 10 mm wide in X). Twist with a guide: the profile turns by the twist and the guide does nothing (volume 1200.0), so twist and guides together are refused. align_end_faces: a cut along a 20 mm path ending on a slanted face y = 20 + x/4 removes pi r^2 x 20 - r^3/6 = 560.99 mm3 square to the path, and exactly the cylinder up to the slanted face, 565.49 mm3, aligned (measured 560.97 / 565.43). | Start/end tangency (no effect on a straight path, not verified), tangent-to-adjacent-faces alignment, guided twist. |
| F05/U04 loft ends | `loft(start_tangency=/end_tangency=` None, "normal", "faces", "curvature"`, guide_influence=)`; profiles may be model faces. Weights work at either end alone. Curvature to face is documented "not available" at creation: it is made as tangent (3) and set to 4 through ILoftFeatureData, where it holds. Live, a loft from the top face of a dia 20 cylinder to a dia 12 circle 20 mm up: free, it leaves at an angle; tangent, the normal at the joint is radial and the axial curvature is 29 /m; curvature continuous, 0.12 /m, like the cylinder. Value 5 reads back 5 and is ignored. One-end weight: start normal only, weight 2 / 0.5 give 9481.04 / 7620.04 mm3, vertical at the base, end free. Guide influence: next guide = global (the whole side bulges with the guide), next sharp = next edge (only around the guide). `surface_loft(start_tangency="faces")` from a model edge leaves the cylinder vertically. A surface loft has no feature data (GetDefinition None), so curvature, weights and guide influence are refused there. SetGuideTangencyType on a loft guide: accepted, reads back 0, no geometric change; not exposed. | Per-guide tangency, direction-vector ends, cut-loft guide influence. |
| F06 rib draft | `rib(draft=, draft_outward=, draft_from_wall=)`. Live: an open 40 x 40 x 20 box with 2 mm walls, a 2 mm rib across it from the rim to the floor (36 x 18 mm). Inward 1 deg from the sketch plane: 36 (36 - 324 tan 1 deg) = 1092.40 mm3, outward 1499.60 mm3, both exact. The half-thickness measured by rays at z 3 / 19 is 1 -/+ (distance from the sketch plane) tan 1 deg. From the wall, the thickness holds at the floor and grows away from it. | Other rib extents, ReferenceEdgeIndex. |
| F09 shell edit | `edit_shell(feature, thickness=, alternate=)`. Thicknesses of the other-thickness faces are set by index in creation order through IShellFeatureData. The earlier failure (thickness 0) came from setting the face list. Live: 20 x 30 x 20 block, +X 3, +Y 4 mm, then [5, 4], [3, 6] and wall 1 mm give the cavity volumes exactly (12000 - cavity), after ForceRebuild too. Probed, not exposed: setting MultipleThicknessFaces adds faces with thickness 0, and no later SetMultipleThicknessAtIndex changes them (order follows the list given); setting it to None crashes SOLIDWORKS. | Adding or removing faces (recreate the shell). |
| M04 inactive dimensions | `dims.get_values(name, configurations, activate="auto")` reads natively (IDimension.GetSystemValue3 with names), no activation. Probe: the read is right for values set per configuration and after activations, but gives 0 for a configuration not built since its value was set (new configurations, and after a change to "all"). So "auto" checks an inactive 0 by activating that configuration, activate=False reports it as None, and activate=True reads everything by activation. Live: per-configuration values read with no activation (a face proxy taken before still answers); after a change to all, the raw reads are None and "auto" activates exactly those two and restores. | Suppressed dimensions, equation scope. |
| A01 components | `component_tree()` (name, parent, depth, path, config, state, virtual, fixed, in tree order), `bom(top_level=False, parts_only=True)`, `set_component_state` (suppressed / lightweight / resolved), `make_virtual`, `add_virtual_part`, `edit_virtual_part` (context manager). `component(name)` checks the name: the native GetComponentByName("nblk-1") answered with "nsub-1/nblk-1". Live: a top assembly with two copies of a subassembly (two parts each) and one loose part: 7 rows, children after their parent, flat BOM 5 parts, mass 5000 mm3. Lightweight goes with the referenced file: setting nsub-1 made nsub-2 lightweight too; the parts inside stayed resolved; mass still right. In a freshly built assembly, with the part documents open in their own windows, it did not take (ChangeOk but still resolved), so a state that did not take raises. A virtual copy is "Copy of nblk^ntop". A new virtual part cannot be sketched in place (its document is not active); `edit_virtual_part` opens it with OpenCompFile, and the 10 mm cube built there counts in the assembly mass. | Interference bodies; editing file-based components in place. |
| A04 drawing views | First angle: the top view (model +y towards the viewer) is below the front, the side view to the right shows the left side (+x away from the viewer); third angle above and the right side. `break_view(view, start, end, axis=, style=)`: break-line positions are sheet distances from where the view shows the model origin. Probe: lines at -20 / +10 mm shortened the view by 30 - 10 (gap) mm, and the outline shows the break only after ForceRebuild. Live: 40 mm of model at the view scale less the gap. to_sheet() does not know the break. `crop_view(view, center, radius)` (Crop2 status 1, IsCropped; a broken view refuses). `broken_out_section(view, center, radius, depth)` (count 1, hatched). | Alternate position, relative views, non-circular profiles. |
| A06 export options and warnings | `export(options=)`: STEP {"ap": 203/214} writes CONFIG_CONTROL_DESIGN / AUTOMOTIVE_DESIGN; 242 is accepted by the setting but the file is still AP203, so it is refused. STL {"binary", "units", "quality"}: binary 84 + 50 n bytes or ASCII; 20 mm wide in mm or 0.02 in m; coarse 112 against fine 168 triangles. These are application settings: they are set for the export and restored (checked). Warnings, previously dropped: SaveAs/Save3 warnings go out as SaveWarning (on_warning "raise" / "ignore"). Live: a fillet made too big (rebuild error) still exports and saves, with RebuildError. Stale drawing views and an unrebuilt edit gave no warning. | Page identity, AP242, IGES/Parasolid/DXF options. |

### Batch 55 — conics, replace face, freeform, fill layouts, mold tools, trimmed sheets with holes, modeler loft/sweep

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S02 conic | `Sketch.conic(start, end, control, rho=0.5)`. SketchManager.CreateConic's arguments are named focus, apex, start, end, but the probe of the help example showed the first is the top vertex (the end tangents point at it) and the second the shoulder point the curve passes through at mid-parameter: the UI conic. The segment type is 5 (swSketchPARABOLA) whatever rho. Live, start (0,0), end (40,0), control (20,20) mm, rho 0.3 / 0.5 / 0.7: 21 points of the rational quadratic Bezier with middle weight rho/(1-rho) lie on the curve to 1e-9 m; profile + chord extruded 10 mm has the integrated area x 10 within 5e-4 (SOLIDWORKS' mass properties and face area of this face stray by up to 4e-4 either way; rho 0.5 is Archimedes' 800/3 mm2). | Conics in 3D sketches, dimensions on rho. |
| Face replacement | `replace_face(faces, surface)`: ModelDoc2.InsertFeatureReplaceFace with the faces mark 1 and the sheet body mark 2 (help example); it returns nothing, so the feature is taken from the tree end and checked to be ReplaceFace. Live: a 40 x 30 x 10 block's top replaced by the plane z = 15 (18000 mm3 exactly) and by the arc through (+-25, 12), (0, 16) mm extruded across it (radius 80.125; 30 x the area under the arc = 18192.0147 mm3, measured equal to 1e-9). Feature data: 1 face, 1 surface. | Several faces / sheets, faces that are not adjacent. |
| Freeform | `freeform(face, height)`. The help says Freeform cannot be fully automated. Probe: InsertFreeform2 / InsertFreeform return None with the face at mark 0 and work at mark 1. One curve (direction 0, parameter 0.5) with one point (0.5) and an offset moves the face's centre by exactly the offset in the old algorithm (InsertFreeform; centre z 15.000 for +5 mm), the new one gives 14.997. Other curve parameters and second points gave mirrored or symmetric bumps not at the requested places, so only the centre pull is offered. Live: +5 and -3 mm on a 40 x 30 top face; centre at 15 / 7 mm, edges and corners still at 10 mm. | Done 2026-12-15: `points=[(point, height)]`. Root cause: not unpredictable but interpolating; one constraint between fixed edges gives the symmetric quadratic through it (curve 0.25 with +5 mm peaks 6.667 mm at the centre, exactly 5 mm at 0.25 and 0.75). Curves sit in Freeform's own (s, t) frame: surface UV when the edges are UV iso-lines, else from GetEdges()[0] start along that edge. Several direction-1 curves, or direction-1 next to direction-0 curves, are dropped natively (only direction 0 used). Left: boundary continuity and tangents, non-planar and non-four-sided faces. |
| F17 fill layouts | `fill_pattern(layout="circular" / "polygon" / "perforated", sides=, stagger=)`. Through CreateFeature(FillPatternFeatureData), PatternLayoutPolygonSides is dropped (polygon rings had 10 sides whatever was set); FeatureFillPattern with every argument honours it, so fill_pattern now uses it for all layouts (the R2 square case still gives its 12 exact centres). Live with a 100 x 80 plate, seed hole at the centre, 20 mm spacing, 4 mm margin: circular - rings r 20 (6 copies, 60 deg apart) and r 40 (360/14 deg apart, clipped by the plate); hexagon - corners r 20 and 40, edge midpoints 34.64; square polygon - corners r 20, midpoints 14.14. Perforated, seed 15 mm in from a corner, stagger 60 / 45 deg: rows 20 sin(stagger) apart, copies in a row 2 x 20 cos(stagger) apart, the next row shifted 20 cos(stagger). Not offered, ignored natively through both calls: the instance-count mode (same copies whatever NoOfInstances) and seed cuts (always a circle r 4 / square of diagonal 8 / hexagon of side 4, whatever size, sides or rotation). | Non-face boundaries; instance-count mode and seed-cut sizes (native). |
| Mold tools | New `swpy.mold`: `parting_line` (pull plane/face mark 1, edges mark 4; IPartingLineFeatureData.Status, 3 = separable), `shut_off_surface` (an edge of each opening, mark 0; with nothing selected the feature is made with no surface), `parting_surface` (InsertMoldPartingSurface: perpendicular 4, tangent 0, normal 1; sharp 1 / smooth 2), `tooling_split`, `mold_surface_bodies`. InsertMoldCoreCavitySolids returned None for every selection of the sketch alone; a UI-recorded macro (Tooling Split PropertyManager) showed it also selects the core surface bodies (mark 1), the cavity ones (2) and the parting surface bodies (4), which `tooling_split` takes from the mold folders. Status says separable for an open chain of 3 edges too, so the loop is checked here (each end vertex shared by exactly two edges). Live: 40 x 30 rectangle extruded 10 mm with 5 deg draft, parting line round the bottom, perpendicular parting surface 20 mm, block 60 x 50 on the parting plane, cavity 20 / core 15 mm: cavity = 60 x 50 x 20 - frustum, core = 45000 mm3, both exact; with a 4 mm radius through hole and a shut-off surface at the top, the core grows by the pin (pi 16 x 10) exactly and the cavity is unchanged. Interlock (parting surface 5 mm inside the block, sketch 3 mm below): core [-18, 0], cavity [-3, 17] mm; core + cavity + part fall short of the block by 0.786 mm3 at 5 deg and 4.000 at 10 (a void at the notched corners of the perpendicular parting surface; exact without interlock). The interlock faces are ruled surfaces (4006); their slope was not checked analytically. | Draft and undercut analysis, core features, interlock geometry, tangent/normal parting surfaces checked against geometry. |
| G05/G07 trimmed sheet holes | `trimmed_sheet(surface, [outer, hole, ...])`: loops separated by a null entry (help remark). The earlier None (B7) came from the hole's direction: a hole running the same way round as the outer loop works, the other way gives None, so does a second outer loop. Live: 20 x 30 mm with a 4 mm radius hole, one face, two loops, 600 - 16 pi mm2 to 1e-9. | Curved trims with holes. |
| G06 modeler loft/sweep | `geometry.loft_body(model, profiles, guides=, solid=, closed=)` (IModeler.CreateLoftBody2 with sketch features) and `sweep_body(model, profile, path, guides=)` (CreateSweptBody: profile mark 1, path 4, guides 2, from the help remarks). Live, temporary and nothing added to the part: 20 -> 10 mm squares 30 mm apart, 7000 mm3 (frustum) to 1e-9 and as a sheet 4 x 15 x sqrt(925) mm2; circle r 3 swept 40 mm, pi 9 40 mm3. Knitting was already `knit` / `knit_sheets`. | Guided and centre-line lofts, twisted sweeps (feature versions cover them). |

### Batch 56 — assembly drawing of the competition gearbox

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A04/N02 assembly drawing | `examples/gearbox/drawing.py`: A2, 1:1, GB frame (25 / 10 mm) and a 180 x 56 title block of our own (merged cells, thick border; the installed 'a2 - gb' format has an English title block), section A-A over the left half, top view moved to the upper right as reference view B with its viewing arrow (RemoveAlignment + Position); an earlier layout was A2 GB format at 1:1.5 with full section A-A with 12 components uncut, top view, balloons 1-18 numbered as table 1, GB parts list on the title block (header at the bottom), overall height 221.6 mm (= the assembly box, -139.7..81.9) and pulley dia 150, technical requirements, title block notes. Plugin findings: CreateSectionViewAt5 ignores ExcludedComponents (IDrSection.SetExcludedComponents takes them: hatches 52 -> 44 on the gearbox, 2 fewer for two pins in the test); NewSheet3 rounds the scale to integers and the first view rescales the sheet (swAutomaticScaling3ViewDrawings), ISheet.SetScale keeps 1:1.5; BOM balloons keep the BOM number whatever custom text SetBomBalloonText is given (returns True), so own numbers are note balloons (SetBalloon) attached to the same entity, whose leader then ends at the same point; GetVisibleEntities2(None) on an assembly view misses most components, and component edges are in part space; a sheet selected by name is deleted by DeleteSelection2, not EditDelete; after automatic view scaling the first view keeps the rescaled sheet's scale (UseSheetScale set back); unconstrained sheet-sketch lines print blue, fixed ones black. Live test: block + two pins (scale 1:1.5 kept, components mapped 20 mm x 2/3 apart, 2 hatches fewer, note balloons beside the view, table widths / FangSong). | GB gear and thread conventions (SOLIDWORKS draws real teeth), fit dimensions from the part drawings, part 9 redesign drawing (question 5). |

### Batch 58 — assembly drawing fixes from competition 13 (indexing head)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| N01/N02 drawing views | Found reviewing `examples/indexing_head` (A1 drawing at 2:3). (1) View scales: `add_view(scale=2/3)` wrote `ScaleDecimal` and the label read "0.666667 : 1"; scales are now set through `IView.ScaleRatio` (a number becomes its nearest small fraction, a pair such as (1, 1.5) is kept), labels read 2:3 / 1:1.5, sections inherit the ratio; live 1/3 -> [1, 3], (1, 1.5) -> [1, 1.5]. (2) Section hatching: every part had the same direction, adjacent parts indistinguishable. `IFaceHatch.Face` gives no component (GetComponent None, not selectable in the view, visible-face matching only hits parts at the origin), and the setters of `Pattern`, `PatternId` and `Definition` throw NotImplementedException, so per-component hatching of our own is out of reach. `IDrSection.SetAutoHatch(True)` (SOLIDWORKS auto hatching, now `section_view(auto_hatch=True)` by default) alternates the direction (0 / 90 deg on top of the 45 deg pattern) between touching components only: live, two blocks side by side get two angles with it and one without; pins standing apart keep the block's direction. On the indexing head housing / flanges / base alternate in both sections (PDF checked). The pattern still follows each part's material (ANSI32 steel, ANSI33 bronze); `UseMaterialHatch=False` keeps it, and the part preference swMaterialPropertyCrosshatchPattern is accepted but not taken up by the drawing. (3) `balloons(layout="sides")`: ordering the column by leader-end height crossed leaders when ends bunched at different depths (A-A bottom left, 10 balloons); slots are now assigned by 2-opt on total leader length (a crossing pair is always longer than the swapped pair). Offline: 300 random bunches, the height order crossed, the assignment never; the A-A column no longer crosses (PDF). | GB single-line metal pattern (needs per-material hatch), simplified gear representation, leader ends SOLIDWORKS attaches to nearly the same point. |

### Batch 59 — interface problems reported by competition 13

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D/A interfaces | From `examples/indexing_head/README.md`. (1) Materials: SetMaterialPropertyName2 with an empty database refuses '1.0503 (C45)' and '0.6015 (EN-GJL-150)' (only in 'SolidWorks DIN Materials'); `set_material` now passes the one database listing the name. Live: densities read back from mass properties 7800 / 7250 / 8300 kg/m3 for C45, EN-GJL-150, Tin Bearing Bronze; an unknown name still raises. (2) Images: a part behind a newer document saved as background only (lightest pixel 212/255); `export` of .jpg/.png/.bmp/.tif activates and redraws the document, then reactivates the previous one. Live: the block shows, the newer document is active afterwards. (3) Placement: AddComponent5 puts the bounding-box centre at the given point (a corner-origin block's origin at -20, -10, -5 mm for (0, 0, 0)); `add_component(anchor="origin")` moves it so the origin is there, unfixing and refixing the first component. Live: (0, 0, 0) and (100, 20, 0) mm exact, first fixed, default unchanged (80, 10, -5). The default stays the native centre: existing assemblies and tests rely on it. (4) drive: IMeasure folds plane angles into 0..90 deg (a pair at 100 deg reads 80), and an angle mate at that value flipped a phased gear pair; drive raised and left the parts moved. It now tries the supplement after restoring the transforms. Live, 2:3 gear pair at phases 30/100/160/200/250/320 deg: every 10 deg drive completes, driven / driving exactly -2/3, only the original mates remain (tests at 100 and 250). | Distance drivers with the same sign ambiguity (not seen). |

### Batch 60 — sheet-scale frame (competition 13 regenerated)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| N02 frame / view_arrow | Regenerating the indexing head drawing on a 1:1.5 A1 sheet: the frame came out at two thirds of the sheet (the gearbox sheet was 1:1). Sheet-sketch coordinates are multiplied by the sheet scale; `frame` and `view_arrow` now divide by it (`_sheet_lines`). Live: on the 1:1.5 test sheet the frame's sketch span times the scale is the sheet width 0.42 m (0.28 m before); the regenerated A1 PDF has the frame at the sheet edge, 1:1.5 views unlabelled (sheet scale), auto-hatched sections, fasteners uncut. | Other sheet-sketch drawing (none in swpy besides these). |

### Batch 61 — assembly drawing dimensions, clean screenshots (competition 13)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| N03 view_edges in section views | A section view holds its own component copies (`Draw24-SectionAssembly-1-1/indexing_head-1/06-1`); the assembly's component gave no edges. A component or its name now maps to the view's copy. Live: block found by name and by component in a section, an unknown name gives none. | — |
| N04 axis_line | Dimensions to an `InsertCenterLine2` centre line read 498.75 for 140 mm on a 1:1.5 sheet. `axis_line` draws a fixed dash-dot sketch line in the view; `dimension` selects sketch lines. Live: two pin axes dimension to 20 mm on the 1:1.5 sheet; on the indexing head 140 centre height and 57 worm centre distance. | Native centre-line dimensions on scaled sheets stay wrong. |
| N05 image export references / fit | Zoom to fit counted hidden planes and sketches (part 13 at 30 % of the image, part 12 showed its helix). `references=False` hides all reference types for the image, `fit=True` zooms to the bodies / components. Live: 20 mm block with a sketch 0.5 m away fills > 5x the dark area; the setting is back afterwards. Regenerated 28 part views 47-78 % of the frame. | — |

### Batch 62 — import and batch assembly (milling fixture)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D/A import, batch insertion, fixing, colour | From `examples/milling_fixture/deliver.py`, which built all 29 CadQuery parts into SOLIDWORKS with raw calls. (1) `import_file`: `LoadFile4` returns no document for a path with forward slashes (the path is normalised); with 3D Interconnect on the import is a linked `MBimport` feature, so the preference is turned off for the load and restored (also on errors). Live: a corner-origin block exported to STEP comes back as one `BaseBody` with the same volume, no path, preference unchanged. (2) `add_components`: `AddComponents3` places components by their origins exactly (`AddComponent5` puts the box centre there), keeps the order, fixes none, and returns an empty list for a missing file; items are checked first, every result for its file and transform. Rotations are the component's axes in assembly coordinates (Transform2 order), checked orthonormal and not mirrored. Live: three blocks in one call at exact positions, the turned one's assembly box x 80..100, y 30..50 mm as the convention says, none fixed; `fixed=True` fixes both. (3) `fix`: by object or name, only the ones that change are selected. Live: [T, F, T] then [F, F, T]. (4) `set_color`: `MaterialPropertyValues` keeps lighting values, channels are truncated to 8 bits (0.65 -> 165/255), so the read-back check allows one step. Live: part and component colours, the part untouched by the component's. The fixture rebuilt with them: 29 imports 32.3 s, insert + fix + rebuild 3.2 s (32 components), assembly volume and STEP read-back identical. | See Batch 63. |

### Batch 63 — import options, imported assemblies, appearances

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D/A import options | Import behaviour is user preferences: swImportNeutralAssemblyStructureMapping (default and 'multiple parts' give an assembly for a two-part STEP, 'multibody part' one part with two bodies), swImportNeutralUnits (file units / template units: a mm STEP opens as mm or as the template's inch; the geometry is identical; swImportUnitPreference has no effect on STEP), swImportCheckAndRepair and swImportAutoRunImportDiagnostics (both on here). `import_file(structure=, units=, heal=)` sets them for the load and restores them; a unit name sets the document units after the import. Live: two-part STEP as assembly and as a two-body part, units file / template / cm with the same 13000 mm3, heal=False import, all five preferences unchanged afterwards. IPartDoc.ImportDiagnosis crashed SOLIDWORKS (RPC failed) on an imported component and is not wrapped; `check_bodies` reports IBody2.Check3 faults instead (none on the imported block). | Healing effect on a defective file (none at hand); ImportDiagnosis. |
| D/A imported assemblies | An imported assembly's components get paths in the installation's `spiop` folder and only exist in memory; SaveAs3 of the assembly returns success but writes only the assembly. `save_imported` saves each component without a file first (deepest first) into the assembly's folder or `folder`, then the assembly. Live: the assembly reopens with both parts from the folder. | Name clashes between imported components of different files. |
| D/A appearances | `CreateRenderMaterial(p2m)` + `AddEntity` + `AddDisplayStateSpecificRenderMaterial(material, this display state)` (returns (True, ids)); the appearance survives save and reopen. The library is `data/graphics/Materials` under the installation (736 .p2m; the appearance file-location preference is empty here). `set_appearance` resolves library names (full or unique short name, close matches in the error) or paths, on the part, a component (the part file keeps none), body, face or feature. Live: polished brass on a part, after reopening, and on a component. | Removing appearances, display states other than the active one, decals. |

### Batch 64 — component lifecycle, display states

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A components | `remove_components`: select + DeleteSelection2, the mates using them go too (live: 2 mates -> 1). `replace_component`: ReplaceComponents2 keeps the transform and reattaches mates (live: one instance at 100 mm replaced, mate kept; then every instance of the new file back to the old one). `add_components`: dict items with `config` (ReferencedConfiguration set and checked after the batch insert), `anchor="center"` moves each component so its box centre is at `at` (live: corner-origin block at origin - (20, 10, 5) mm). `hide` / `show`. | Replacing with a configuration chosen by name across differently named configurations (ManuallySelect path) is not tested live. |
| A display states | IConfiguration GetDisplayStates (active first), CreateDisplayState (copies and activates), ApplyDisplayState, RenameDisplayState, DeleteDisplayState. IComponent2.SetVisibility with swSpecifyDisplayState and a name changes the *active* state instead (live: hidden in the active state, visible in the named one), so `hide` activates each state in turn and restores the active one. Live: component hidden only in 'Alt', rename, delete, the only state refused. | Display states of other configurations. |

### Batch 65 — colours and appearances together

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| D colour / appearance | A colour is an appearance: on an entity without one, MaterialPropertyValues / IComponent2.SetMaterialPropertyValues2 add a `color.p2m` render material; on one with an appearance they recolour it (the brass entry stays listed, the image shows blue). The latest of set_color / set_appearance shows (live: image centre blue -> yellow -> blue). Removal: IModelDocExtension.DeleteDisplayStateSpecificRenderMaterial returned False with the ids from GetMaterialIds or the add call, or True without removing anything; RemoveMaterialProperty (part, body) / RemoveMaterialProperty2 (component, face, feature) take the entity's appearances and colour off (live: face appearance off, the part's kept; then the part's off). Component colours given display-state names did not take (SetMaterialPropertyValues2 with swSpecifyDisplayState), so colours, appearances and removal visit each state like `hide`. Transparency is value 7. Live: a component colour and an appearance only in 'Alt', removed there. Two image-export runs of the new tests together crashed SOLIDWORKS once (RPC failed) and passed on rerun; not reproduced alone. | Decals; appearances on other configurations' display states. |

### Batch 66 — delivering files

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A files | `pack_and_go`: IModelDocExtension.GetPackAndGo, IPackAndGo FlattenToSingleFolder / IncludeDrawings / SetSaveToName / AddPrefix / AddSuffix, GetDocumentSaveToNames, SavePackAndGo (status per file). Live: P_ assembly and parts written, the packed assembly refers to the packed parts, the open assembly keeps its file, a second run raises FileExistsError. Seen live: Pack and Go lists only the top document when its references are under %TEMP% (GetDocumentDependencies2 lists them), so the two lists are compared and that raises. `rename_component_file`: select + RenameDocument (0 = done, the component refers to the new path at once), then Save3 needs swSaveAsOptions_SaveReferenced (without it: swFileSaveRequiresSavingReferences, 8192); live: new file on disk, the reopened assembly refers to it. `save(references=True)`; a plain save failing that way says so. `save_imported(on_conflict)`: existing files or two components of different files with one name raise before anything is written, 'rename' writes name_2 (live), 'overwrite'. | Pack and Go of drawings with their models; renaming updates only the open assembly (no Where Used). AddComponents3 refused one file name ('qa.SLDPRT', any content) for the rest of a session after a crashed probe used it; not reproduced with other names. |

### Batch 67 — Simulation: linear static studies

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| S01 simulation | `swpy.simulation` over the cosworks API. Add-in: GetAddInObject('SldWorks.Simulation'), LoadAddIn(install\Simulation\cosworks.dll) only when it has none (LoadAddIn on the loaded add-in returned -1 and left no object). CreateNewStudy3 static/solid, ICWSolidBody.SetLibraryMaterial2, AddRestraint fixed, AddForce3, AddPressure, AddGravity, CreateMesh (m), RunAnalysis, GetMinMaxStress / GetMinMaxDisplacement, GetReactionForcesAndMoments (9 values per node, summed). Native traps: AddForce3 returned a force and error 0 but stored no components (all flags False): the solver then reported 'no loads' in a modal dialog and the run sat at 18 % for minutes; components are now set in ForceBeginEdit / SetForceComponentValues2 and read back. Components on a plane reference are (in-plane 1, in-plane 2, normal); for the Top Plane that is (X, -Z, Y). A new study's Mesh.NodeCount reported an earlier study's mesh (RunAnalysis: MeshNotFound), so meshing is tracked per study. A study made before the part had a material keeps none (RunAnalysis error 19): run() checks. Live: cantilever 100 x 10 x 10 mm Alloy Steel, 100 N: tip -0.1907 mm (FL3/3EI 0.1905), reaction (0, 100, 0); (30, 0, 40) N: +Z 0.0763 mm, reaction (-30, 0, -40); 1 MPa on the top face 1000 N; gravity = weight; normal 100 N axial; refusals without fixture / load. Solve 2 s. | Frequency, buckling, thermal, nonlinear, fatigue, drop test studies; contacts and connectors in assemblies; shells and beams; mesh controls; plots and reports; remote loads, bearing loads. |

### Batch 68 — exploded views

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| A exploded views | IAssemblyDoc.CreateExplodedView (it starts with an empty step: distance 0, every component - removed), GetExplodedViewNames2, ShowExploded2, IConfiguration.AddExplodeStep2 / GetExplodeStep / DeleteExplodeStep, IExplodeStep readback, IView.ShowExploded. Native traps: components selected with mark 0 gave NoComponents (3), mark 1 works; the rotation axis index is not the direction index (0 turns about z, 1 about x, 2 about y). Live: 50 mm along y and 30 mm along -x measured by box centres, 90 deg about x (a 10 x 10 x 30 block's box becomes 10 x 30 x 10, transform rows checked), list, delete, collapse back to the original boxes, drawing view exploded and collapsed. | Radial steps (need an axis selection), directions along edges / faces, sub-assembly steps, explode lines, part (multibody) exploded views, animation. |

### Batch 69 — decals

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| X03 decals | IModelDocExtension.CreateDecal, the decal as IRenderMaterial (TextureFilename, AddEntity, Width / Height / FixedAspectRatio, XPosition / YPosition, RotationAngle), AddDecal (returns (True, id)), GetDecal / GetDecals, HideDecal, DeleteDecal / DeleteAllDecals. Live: red decal on a plate's top face shows red in a top-view image, not when hidden or removed; width 20 mm, position (5, -4) mm, angle 30 deg, image path read back. This session draws every decal as its mean colour (a red/blue image showed purple over the whole face at 1 m and at 20 mm; swDisplayDecals was off and turning it on changed nothing - restored), so size and position are verified by readback only. | Masks (MaskType / MaskFilename), mapping types other than projection, decals on assembly components tested live, visual size check on a machine that renders textures. |

### Batch 70 — cameras, scenes, lights, rendering

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| rendering | IModelDocExtension.InsertCamera / GetCameraCount, ICamera (Type aimed at target, TargetPointPosition, PositionType, SetPositionCartesian), IModelView.SetCameraByName / Camera / Orientation3, IConfiguration.GetScene -> ISwScene (BackgroundType, top / bottom colours as 0xBBGGRR, FloorShadows, Modify, GetP2SFileName), InsertScene, DeleteScene, light source names. Native traps: InsertCamera ignores the GetCameraDefinition object; a camera's own getters keep their first values, the view's Camera reads correctly; FieldOfViewAngle setter throws NotImplemented; Orientation3's third column points at the eye. Live: front camera at (0, 5, 300) mm looks along -z, an iso camera along -(1, 1, 1)/sqrt 3; plain red background gives a red image corner, a blue-to-green gradient a blue top and green bottom; 'Plain White' loads by name; reset restores the default scene file. PhotoView 360 is gone in SOLIDWORKS 2026 (GetRayTraceRenderer returns None, no add-in): `render` raises there, untested. | Rendering (needs PhotoView 360 or Visualize), field of view, camera on a sketch point / path, scene floor and environment image, light creation and editing, walk-throughs. |

### Batch 71 — flexible subassemblies, envelopes (SpeedPak deferred)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| flexible / envelopes | IAssemblyDoc.CompConfigProperties6 (Solving, IsEnvelope; other settings passed back unchanged), IComponent2.Solving / IsEnvelope / ExcludeFromBOM, IAssemblyDoc.InsertEnvelope. Live: a subassembly rigid -> flexible (a 'Default-_flexible1' configuration appears in it) -> rigid; an envelope inserted with its box centre at (100, 0, 0) mm and another with its origin at (0, 50, 0) mm (InsertEnvelope itself put the origin at (84, -31, -30) mm for (100, 0, 0), so it is moved after insertion), both envelopes and out of the BOM, one turned back. | SpeedPak: `IConfigurationManager.AddSpeedPak2` with type 0 crashed SOLIDWORKS 2026 (RPC failure), the type enum is not in swconst and the local API help is a 69 KB stub - needs the documented type values and a session with no user documents open. Flexible behaviour (a top-level mate moving a part inside the subassembly) is not checked, only the solving state. |

### Batch 72 — mate references, SmartMates (Smart Fasteners: no API)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| SmartMates | IFeatureManager.InsertMateReference2, IMateReference readback (Name, ReferenceEntityCount, ReferenceType / Alignment / Entity per index; the features are 'PosGroupFolder' under 'MateReferences', named 'pin-<1>' for a reference 'pin'), IComponent2.GetCorrespondingEntity, mates through assembly.mate. Native fact: AddComponent does not apply SmartMates (no mate after inserting a part whose mate reference matches one in the assembly), so smart_mate matches references by name itself. Live: plate (hole + top face) and pin (side + end) with references 'pin'; smart_mate added a concentric and a coincident mate; the pin's axis lands on the hole's (face boxes read in part coordinates, shifted by the plate's transform) and its end on the plate's top. | Geometry-based SmartMates without references (edge-to-hole, peg-in-hole guessing), mate references in assemblies used one level up, Smart Fasteners (no API: an interactive Toolbox command), Smart Components. |

### Batch 73 — SpeedPak

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| SpeedPak | IConfigurationManager.AddSpeedPak2 (type 1 geometry / 2 graphics per the installed sldworksapi.chm - the 0 tried in B71 is invalid and crashed SOLIDWORKS; returns None even when it works, and activates the new configuration), IConfiguration.IsSpeedPak / GetParent, IComponent2.ReferencedConfiguration / IsSpeedPak. Live: a geometry SpeedPak 'Default_speedpak' under Default with Default kept active, a graphics one under a second configuration, both listed with their parents; in a top assembly the subassembly switched to its SpeedPak (IsSpeedPak true) and back. | IAssemblyDoc.CreateSpeedPak on selected subassemblies, SetSpeedPakToParent / UpdateSpeedPak, SpeedPak face / body picks. |

### Batch 74 — FeatureWorks (Routing, PDM: not available here)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| FeatureWorks | GetAddInObject('FeatureWorks.FeatureWorksApp') (None at first: the add-in is not registered in SOLIDWORKS 2026, so LoadAddIn(install\\fworks\\fworks.dll), which returned 0 and made the object available), IFeatureWorksApp.RecognizeFeatureAutomatic (options per fworksapi.chm; needs the document active and nothing selected - a second call right after returned 0) and CreateFeatures (returned False with 0, True with fwAllowFailFeatureCreation on the same model; the wrapper uses the flags the caller asks for and checks the tree and volume either way). Live: a 50 x 30 x 10 mm plate with a hole and a revolved ring exported to STEP and imported; recognition rebuilt an Extrusion and a Revolution of the same volume and removed the BaseBody. | Interactive recognition (RecognizeFeatureInteractive with face selections), sheet-metal recognition tested live, SetAdvancedOptions / SetPerformanceOptions. |
| Routing | not available: SOLIDWORKS 2026 here has the Routing interop library and API help but no Routing add-in (none registered, no add-in DLL), so nothing can be created. | Needs the Routing add-in installed. |
| PDM | not available: the PDM client is installed, but no vault view is configured (no PDMWorks Enterprise databases in the registry), and the PDM API needs a vault and a login. | Needs a vault view and credentials from the user. |

### Batch 75 — dome (deform: no API)

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| dome / deform | IModelDoc2.InsertDome (faces selected with mark 1; returns nothing, the new feature is found as the last 'Dome'), IDomeFeatureData2.Height / Elliptical readback. Live: a 5 mm dome on a 40 mm cylinder's top adds pi h (3a^2 + h^2) / 6 (rel 1e-4), a reversed one on the bottom removes the same, an elliptical dome on a 40 x 30 mm block top reaches 5 mm above it (body extreme point). Deform (point / curve-to-curve / surface push): the installed sldworksapi.chm has no deform method, data interface or feature definition, so it cannot be created by API. | Dome constraint sketch / point (ConstraintPointOrSketch), direction entity, editing an existing dome; flex (IFeatureManager.InsertFlexFeature) is separate and not wrapped. |

### Batch 76 — weld symbols, general tables in models, bend tables

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| weld symbols / tables | IModelDoc2.InsertWeldSymbol3 on a selected entity, IWeldSymbol.SetText / GetText (symbol names from sldworksapi.chm: BUTT ... FILL ... JSM), SetFieldWeld, SetPeripheral, GetContour; IModelDocExtension.InsertGeneralTableAnnotation for parts and assemblies (drawings keep InsertTableAnnotation2); IDrawingDoc.CreateFlatPatternViewFromModelView3, IView.InsertBendTable (the returned IBendTableAnnotation is the table: IView.GetTableAnnotations did not list it). Live: a fillet 5 / 100 convex weld symbol with a butt weld below, site flag up and all around on a block edge, read back; a 2 x 2 general table in a part; a plate with two edge flanges gets a bend table tagged A, B with 90 deg and inner radius 1, and the tags on the bends. | Weld symbols in drawings tested live (same call on a view edge), stagger and process text, GB / ANSI symbol sets, bend table styles / tag order, weld tables (IView.InsertWeldTable). |

### Batch 77 — draft / undercut analysis, zebra stripes, collision detection

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| analysis / collisions | IModelDoc2.MoldDraftAnalysis and IFeatureManager.MoldUndercutDetect2 return without colouring a face (checked in an exported image), so draft and undercut are computed: exact oriented normals (geometry.face_normal) at tessellation samples, and IModelDocExtension.RayIntersections along +-pull; IModelDoc2.Get/SetZebraStripeData with IModelView.DisplayZebraStripes; ICollisionDetectionManager with one group per moved component and one for the rest, IMathTransform arrays passed as VT_DISPATCH (a VARIANT array reads as a size mismatch), IsCollisionPresent for collides, GetCollisions(False) for the overlapping pairs; each placement answers only its first query (later ones read nothing), so every query gets fresh groups, removed afterwards by index; GetCollisions(True) read no collision even for an overlap, so touching pairs are not listed. (A SOLIDWORKS crash during the first probe was blamed on GetCollisions; run like the official example it works.) Live: a grooved block's ten faces classified by normal, the groove's three faces the only undercuts; a cylinder across the pull straddles; 24 zebra stripes read back; two cubes placed 50 / 20 / 10 mm apart give no collision / contact only / collision, the overlap names both cubes as penetrating, no group is left behind, and the cubes stay put. | Touching pairs by name (GetCollisions with contact), curvature display, draft colours on the faces, analysis of assemblies, ray sampling finer than the tessellation. |

### Batch 78 — SOLIDWORKS Utilities

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| utilities | Add-in loaded from install\sldutils\SwLoaderSw.dll (GetAddInObject("Utilities.UtilitiesApp")); IUtilities.GetToolInterface; IGeometryAnalysis Init / Get*Count / Close (the knife angle is in degrees); ICompareGeometry.CompareGeometry3 with a saved report, parsed from gtReport\details.htm. Traps: a report folder that already exists (even empty) makes the tool write nothing or show "Could not generate report" without end (hundreds of message boxes; only ending SOLIDWORKS stopped it), so the folder must be new; a tool left open answers gtErrUtilityAlreadyRunning (24) until SOLIDWORKS restarts. Live: a 3 deg wedge has 1 knife edge under 5 deg and none under 2 deg and two 2.6 mm edges under 3 mm; a plate with a 10 mm and a 12 mm boss compare as 5800 / 6000 mm3, 4 modified faces, 2 regions added, none removed. | Thickness analysis (RunThinAnalysis2 / RunThickAnalysis2 throw E_FAIL), compare features / documents / BOMs, Power Select, feature paint, find / replace annotations, symmetry check. |

### Batch 79 — SOLIDWORKS Design Checker

| ID | Implemented / verified | Remaining |
| --- | --- | --- |
| design checker | Add-in loaded from install\dsgnchk\Dsgnchku.dll (GetAddInObject("SWDesignChecker.SWDesignCheck")); ISWDesignCheck.RunDesignCheck5 with a shipped standard (install\dsgnchk\Data\*.swstd, zip archives of XML checks) into a new report folder, XML format; failure counts from the '@' summary and per check from Report\SWDCReport.xml. Auto-correct is left out: for checks it cannot fix it shows a modal "Failed to Auto Correct" box and waits. Live: against GB, a part whose dimensioning standard is ISO fails check 101 and a GB part passes it; per-check failures add up to the summary per criticality; a kept report holds SWDCReport.xml; checking leaves the document's standard unchanged. | Auto-correct, building standards (Check Builder is interactive), custom checks (SetCustomCheckResult). Routing: the add-in is offered in Tools > Add-Ins but its program files are not installed (only the API interop and help), so it needs Installation Manager first. |

## 8. Separate capability backlog (not missing arguments of existing functions)

These remain distinct from longitudinal completion: Boundary Surface beyond B53 (C02),
parametric projected curve (C03), equation-driven sketch curves, conics (B55), freeform
surface (centre pull, B55), arbitrary trim loops (holes, B55)/curved B-Rep, modeler sweep/loft (B55)/knit, ray intersections,
solid containment, face replacement (B55), split body/line, Hole Wizard/advanced hole
(first set B29), thread (cosmetic, B29), Toolbox parts (B29), fill patterns (curve/sketch/table: B51), weldments (B50), mold tools (B55), other sheet-metal
features (jog / closed corner / gusset: B52), advanced assembly mates/patterns, drawing annotation/BOM
(configuration management: B48). Native availability and valid call protocols
must be established individually. Do not expand horizontally before P0 is addressed.

Not wrapped at all (2026-12-12; no swpy module or Model method uses them, the raw COM proxy
still reaches them; Simulation static studies B67, exploded views B68, decals B69, cameras / scenes B70, flexible / envelopes B71, mate references / SmartMates B72, SpeedPak B73, FeatureWorks B74, dome B75, weld symbols / tables B76, analysis / collisions B77, Utilities B78 and Design Checker B79 since): PhotoView rendering (absent from SOLIDWORKS 2026), 
Smart Fasteners (no API), Routing (add-in not installed), PDM (no vault), deform features (no API).

## 9. Execution order and acceptance

Status after Batch 40: every P0 row is done; options deliberately not exposed are named in
the row with the native reason (assembly-context options are P2).
Batch 41: the high-value P1 group (S04, S05, S06, S07, S12, F08, F11, F14, D01, U12) is done;
the remaining P1/P2 rows are left for when a real task needs them.
Batch 42: the raw COM calls scripts used most (documents, units, material, deleting features) are wrapped (M06).
Batches 43-47: tier 2 - advanced mates and component patterns (A03, A07), sheet-metal features (D13), motion studies with Motion Analysis, springs and per-step results (A08).
Batch 48: configurations and design tables (M07).
Batch 49: drawing annotation, second set (N02).
Batch 50: weldments (W01).
Batch 51: curve, sketch and table patterns (F17); fill patterns crash SOLIDWORKS.
Batch 52: sheet-metal jogs, closed corners and gussets (D13).
Batch 56: assembly drawing of the competition gearbox (section exclusions, own-number balloons in columns, GB parts list, sheet scale kept, assembly view edges).
Batch 55: conics, replace face, freeform centre pull, circular/polygon/perforated fill layouts, mold tools (parting line, shut-off, parting surface, tooling split with interlock), trimmed sheets with holes, temporary loft/sweep bodies (S02, F17, G05, G06, G07, section 8).
Batch 54: sweep orientation and end faces, loft ends and guide influence, rib draft, shell thickness edits, inactive-configuration dimensions, nested/lightweight/virtual components, first-angle check and break/crop/broken-out views, export options and warnings (F04, F05, F06, F09, U03, U04, M04, A01, A04, A06).

1. Reproduce C01/C04/C05/C06 and audit direction/selection semantics first.
   Isolate C02/C03 and do not block all other completion on them.
2. F01/F02/F03/F10/U01/U13/U14/F15/F16: termination, directions, scope,
   thin-wall and pattern variants.
3. F07/U05/U11: radius and continuity modes; F04/F05/U03/U04: guide/end controls.
4. D10 sheet metal, S08/S11/S13/S14 sketch options, D01-D12 existing edit/datum
   options; G04/G10/G12-G15 geometry correctness.
5. Remaining T rows, older assembly/document/drawing abstractions, then new
   independent features.

For each meaningful new mode, use a minimal model, assert native type and
geometry (bounds/area/volume/curve evaluation or topology), check parameters and
rebuild when applicable. For non-geometric options assert the actual resulting
state. Cover at least default, alternate direction/mode, and one representative
invalid or incompatible combination. Do not infer correctness from a non-null
feature alone. Avoid combinatorial testing of irrelevant options: select
semantically distinct combinations. Test native failure paths on disposable
documents; no patching vendor binaries or adding runtime scaffolding for the audit.

When a mode is intentionally not exposed, document its native alternative and
reason rather than counting it as an unfinished proxy. Update CAPABILITIES.md
only as a concise capability index; this file holds the parameter-level backlog.

## Appendix: rt20 snapshot (original rows, unchanged)

The audit as written at rt20, before batch work. Kept for traceability of the
original V/T/G labels; current state is in Current status.

### 1. Correctness and protocol debt (P0)

| ID | API / observed condition | Required work / acceptance |
| --- | --- | --- |
| C01 | B: base_flange: ReverseThickness can be assigned but produces the same -2..0 mm bounds as False. SymmetricThickness=True gives -1..1 mm. | Compare getter after assignment, after creation and after ModifyDefinition; determine setting order, orientation convention or native limitation. Only expose reverse after verifying opposite bounds and rebuild. |
| C02 | B: Boundary Surface, InsertNetBlend2 with four external sketch segments, marks 1/2, can enter native recursive selection group lookup. | Reproduce with genuine Selection Group protocol or documented native example, capture successful feature and nonplanar geometry; never blindly retry the known crashing combination. Recursion: hasGhostSelObjects -> getAllSelectedObj -> findGroupOwner -> hasSpecialHighLightData. Suspended selection list did not solve it. |
| C03 | B: parameterized projected curve, CreateDefinition(swFmRefCurve) returns IProjectionCurveFeatureData but CreateFeature returns None for tested sketch/face setups. | Establish correct selection and feature-data creation protocol; verify projected location, parent dependence, rebuild. Temporary project_curve already works for planar projection. |
| C04 | R: edge_length uses GetCurveParams3 UMin/UMax on GetCurve; their orientation/domain mismatch was observed in prior edge-face investigation. Edges._size already uses the curve's own GetEndParams, so the two length implementations are inconsistent. | Compare curved reversed edges, nonuniform splines, split edges against native physical length; use correct curve domain in all length/size consumers. |
| C05 | R: extrude/cut/revolve ignore initial _select count; fillet/chamfer accept any nonzero count; shell ignores count. _derived accepts partial selection. | Intentionally fail one of several selections and confirm no unintended partial feature is created. Check zero-selection behavior; empty shell face list is intentionally allowed. Do not add global selection machinery. |
| C06 | R: thin_extrude(cut=True, merge=...) cannot forward merge; sweep/loft/revolve also expose merge on cut branches where native behavior may ignore it. | Distinguish boss-only arguments, reject or explicitly document incompatible combinations; test no silent semantic loss. |
| C07 | R: _check only rejects None, and _last_feature only checks a different last feature. Many wrappers do not verify GetErrorCode2 or expected type. | Investigate feature returned with rebuild error and stale feature tree result. Check native status where meaningful; do not add redundant global rebuilds. |
| C08 | B/R: surface_trim coordinate picks return False despite effect; mixed Body.Select/Select2 preview paths can dereference NULL. Current code trusts PostTrimSurface and error code. | Retain working path; test off-region point, ambiguous visibility, failed preview/commit and repeated operations. Verify keep/remove region identity and no accidental other-body selection. |
| C09 | B/R: Sketch.trim can return False despite changed geometry. Current fallback compares sorted lengths only. | Test same-length topology change, no-op, failed pick and repeated trim. Use appropriate postcondition without adding whole-model snapshots. |
| C10 | R: curve_surface_intersections requires IsTrimmedCurve, while finite native B-spline may report False; closed curves have coincident endpoints. | Test nonperiodic spline with finite domain, closed curve, tangency/multiple hits; clarify parameter provenance and explicit bounds. Do not weaken native trim requirement indiscriminately. |
| C11 | R: surface_intersections maps native False to ([],[]); indistinguishable from no intersection. | Determine native failure vs no-hit semantics; preserve truthful status/raise only for actual failure. |
| C12 | R: modify_feature uses hasattr(AccessSelections), releases access only on failure; native access semantics differ by FeatureData. | Test edit callback exception, failed commit, dimension-only data, assembly component context; no lingering rollback state. |
| C13 | R: Sketch.segments mixes sketch points and segments; corner/split/slot refresh from GetSketchSegments and drop stored points. Sketch/Sketch3D context sets AddToDB/DisplayWhenAdded to fixed values. | Specify segments contract, test point bookkeeping and context restoration (including exception); reject unintended nested edit states. |
| C14 | R: dimension, fully_define, slot temporarily alter application preference; dimension uses current config only; fully_define assumes English Point1@Origin. | Test custom datum, non-English origin/template, failure restoration and angular/driven dimensions. Prefer object-based origin resolution. |
| C15 | R: numeric arrays and COM return values: direct native methods may require SAFEARRAY(Double) or SAFEARRAY(Dispatch), not inferred Variant. | Keep explicit types at known boundaries. Regression with int/float mixtures, multi-entity selection and by-ref outputs. Existing AddRelation crash regression retained. |
| C16 | R: current runtime loading is confirmed, but test evidence spans rt4..rt20 and candidate probes. | Run entire relevant regression suite on one installed version, then document failures separately from coverage gaps. |

### 2. Sketch completeness

| ID / priority | Existing API / native contract | V / T / G |
| --- | --- | --- |
| S01 P1 | line, centerline, circle, arc, rect, corner_rect, polyline, point; CreateLine/CenterLine/CircleByRadius/Arc/Rectangle/Point | V: common profiles, signed arc orientation. T: clockwise major/minor arcs, degenerate endpoints, open polyline, off-origin/other planes. D: local 2D coordinates, no gratuitous global coordinate options. |
| S02 P1 | spline, ellipse, polygon; CreateSpline2, CreateEllipse, CreatePolygon | V: basic spline/ellipse/inscribed hexagon. T: natural=False, circumscribed polygon, rotated ellipse. G: tangent/curvature control, periodic interpolation, partial ellipse. |
| S03 P1 | Sketch3D line/centerline/point/spline/polyline; planar methods deliberately rejected | V: spatial line/point. T: spatial spline, constraints, construction, transforms. G: spatial arc/circle where supported by native API; investigate 3D dimensions separately. |
| S04 P1 | to_sketch/to_model; ModelToSketchTransform | V: front/top round trip. T: arbitrary offset/rotated planar face, 3D identity, inverse consistency. |
| S05 P1 | project; SketchUseEdge3(chain, inner_loops) | V: circle edge conversion. T: chain=True, face with holes, multiple selections, transformed sketches. |
| S06 P1 | offset; SketchOffset2(Offset,BothDirections,Chain,CapEnds,MakeConstruction,AddDimensions) | V: basic offset and construction flags. T: both/chain/dimensions, negative distance. G: CapEnds fixed 0, other construction policies; test dialog behavior. |
| S07 P1 | constrain; RelationManager.AddRelation | V: horizontal relation, explicit dispatch arrays. T: tangent/parallel/perpendicular/coincident/concentric/equal/pierce/fixed, invalid combinations and 3D. G: relation removal/suppression is separate edit operation. |
| S08 P0 | dimension; AddDimension2 / AddHorizontalDimension2 / AddVerticalDimension2 / AddRadialDimension2 / AddDiameterDimension2 + SetSystemValue3 | V: horizontal/vertical/radius/diameter values. T: auto distance/angle, multiple selections, driven vs driving, existing fully-constrained geometry. G: reference/driven, configuration-specific values, dimension naming as appropriate. See C14. |
| S09 P1 | fillet; CreateFillet(Radius,ConstrainedCorners) | V: keep on two lines. T: delete/stop, selected vertex, existing constraints, curved edges. All native arguments exposed. |
| S10 P1 | chamfer; CreateChamfer(Type,Distance,AngleORdist) | V: equal distances. T: unequal distances and angle modes, selecting corners/vertices. All 3 native modes exposed. |
| S11 P0 | trim; SketchTrim(Option,X,Y,Z) | V: closest trim. G: Corner, TwoEntities, EntityPoint, Entities, Outside, Inside (options 1..6), each requires its own selection protocol. T: arc/spline trim; see C09. |
| S12 P1 | extend/split; SketchExtend / SplitOpenSegment / SplitClosedSegment | V: line extension, open line and closed circle split. T: curved and non-front-plane input, invalid endpoints, parametric relations after split. Native positional arguments covered. |
| S13 P1 | slot; CreateSketchSlot(SlotCreationType,SlotLengthType,Width,XYZ1,XYZ2,XYZ3,CenterArcDirection,AddDimension) | V: straight centre-centre slot. T: dimension=True, rotated/non-front sketch. G: centre-point straight slot, centre-arc/three-point-arc slot, full-length mode, arc direction. |
| S14 P1 | fully_define; FullyDefineSketch(EntitiesToFullyDefine,UseRelations,RelationsToApply,UseDimensions,HorizontalDimScheme,HorizontalDatumDisp,VerticalDimScheme,VerticalDatumDisp,HorizontalDimPlacement,VerticalDimPlacement) | V: whole rectangle from origin. T: explicit datum, relation-only, dimensions-only, mixed/overdefined sketch. G: selected subset, independent H/V datums and scheme/placement. |

### 3. Solid features and patterns

| ID / priority | Existing API / native contract | V / T / G |
| --- | --- | --- |
| F01 P0 | extrude / FeatureExtrusion3 | V: blind, reverse, symmetric, signed draft, distinct draft2, until plane and offsets. T: translate on curved target, separate-body merge=False and scope. G: T1/T2 other termination modes, independent D1/D2, Dir2 surface/offset/translate, start T0/StartOffset/FlipStartOffset, custom direction/selected contours, UseFeatScope/UseAutoSelect. |
| F02 P0 | cut / FeatureCut4 | V: blind, through-all, both directions, draft, flip, until face. T: negative offset with internal reference (not clipped by stock), translate on curved target. G: F01 end/start/scope modes plus NormalCut, OptimizeGeometry and assembly scope/component propagation. |
| F03 P0 | revolve / FeatureRevolve2 | V: basic angle/reverse/midplane/angle2. T: cut direction, merge=False, partial arcs. G: IsThin/ThinType/ThinThickness1/2, external axis, Dir1Type/Dir2Type other end conditions, BothDirectionUpToSameEntity, offsets and feature scope. |
| F04 P1 | sweep / InsertProtrusionSwept4, InsertCutSwept5 | V: simple boss/cut; prior guided and twisted boss probes. T: guide/twist regression, curved path, cut and merge variants. G: Propagate, Alignment, TwistCtrlOption modes, KeepTangency, smoothing, start/end matching, thin thickness/type, PathAlign, CircularProfile/diameter/direction, scope and assembly options, MergeSmoothFaces. |
| F05 P1 | loft / InsertProtrusionBlend2, InsertCutBlend | V: basic boss/cut, prior guided boss probe. T: guides regression, closed, cut and merge variants. G: tangency/nonrational/tolerance, start/end matching; boss tangent length/direction, thin type/thickness, guide influence, scope; centreline via appropriate native protocol. |
| F06 P1 | rib / InsertRib | V: default two-sided rib. T: both=False, reverse, reverse_material, normal. G: ReferenceEdgeIndex, IsDrafted/DraftOutward/DraftAngle/IsDraftedFromWall. |
| F07 P0 | fillet / FeatureFillet3 | V: uniform edge radius. T: face selection and partial selection failure. G: propagation option, Ftyp, R2/Rho, overflow/conic rho, Radii/Dist2Arr/RhoArr/SetBackDistances/PointRadiusArray/PointDist2Array/PointRhoArray; face, full-round and variable radius selection protocols. |
| F08 P1 | chamfer / InsertFeatureChamfer | V: angle-distance and two distances. T: non-45 angle, unequal orientation, multiple edges. G: Options, tangent propagation toggle, vertex chamfer distances and native direction/flip controls. |
| F09 P1 | shell / InsertFeatureShell | V: simple shell inward/outward probes. T: closed shell and multiple removed faces, invalid thickness. G: per-face thickness, advanced shell data via appropriate newer API. |
| F10 P0 | thin_extrude / FeatureExtrusionThin2, FeatureCutThin2 | V: centred blind boss and reverse cut. T: one_side/opposite, reverse boss, merge=False. G: Thk2/RevThinDir two-direction, EndThk/CapEnds, AddBends/BendRad, full end/start/draft/scope semantics analogous to F01/F02. See C06. |
| F11 P1 | draft_faces / InsertMultiFaceDraft | V: neutral plane default direction. T: reverse, curved faces. G: EdgeDraft, PropType, IsStepDraft, IsBodyDraft, appropriate parting-line selection. |
| F12 P1 | helix / InsertHelix | V: pitch + revolution. T: reverse, clockwise=False, starting angle, taper/outward, geometry vs properties. G: Helixdef height+pitch/height+revolution/spiral, variable pitch regions through IHelixFeatureData. |
| F13 P1 | combine / InsertCombineFeature | V: add/intersect/subtract. T: disconnected results, multiple tools, invalid body selection; native operation arguments already exposed. |
| F14 P1 | mirror / InsertMirrorFeature2(BMirrorBody,BGeometryPattern,BMerge,BKnit,ScopeOptions) | V: basic feature mirror. T: geometry, merge=False. G: body mirror, knit, scope. |
| F15 P0 | linear_pattern / FeatureLinearPattern5 | V: one-direction count and spacing. T: reverse, geometry, partial selections. G: Num2/Spacing2/FlipDir2, direction names, VaryInstance, offsets/centroid/reversal, CtrlByNum1/2, D2PatternSeedOnly, SyncSubAssemblies, skipped instances via data. |
| F16 P0 | circular_pattern / FeatureCircularPattern5 | V: full-circle equal spacing. T: partial angle, reverse, geometry. G: EqualSpacing=False, DName, VaryInstance, SyncSubAssemblies, BDir2/BSymmetric/Number2/Spacing2/DName2/EqualSpacing2, skipped instances. |

### 4. Surface features

| ID / priority | Existing API / native contract | V / T / G |
| --- | --- | --- |
| U01 P0 | surface_extrude / FeatureExtruRefSurface3 | V: blind, symmetric. T: reverse, closed profile. G: Sd dual directions, StartCond/OffsetVal, T1/T2/D1/D2, both drafts, offset/translate, CapEnd1/2, DeleteOriginalFace, KnitResult and custom direction selection. |
| U02 P1 | surface_revolve / FeatureRevolve2(IsSolid=False) | V: full turn. T: partial/reverse/both. G: independent angle2, external axis, termination/offset modes. |
| U03 P1 | surface_sweep / InsertSweepSurface2 | V: straight path. T: guides, twist, curved path. G: Propagate, TwistCtrlOption, KeepTangency, BAdvancedSmoothing, Start/EndMatchingType, PathAlign, scope and BMergeSmoothFaces. |
| U04 P1 | surface_loft / InsertLoftRefSurface2 | V: two open profiles. T: guides, closed, curved/nonparallel profiles. G: KeepTangency, ForceNonRational, TessToleranceFactor, Start/EndMatchingType; more advanced continuity if available in feature data. |
| U05 P0 | fill_surface / InsertFillSurface(Resolution) | V: planar closed boundary. T: nonplanar, multiple boundaries and resolution. G: InsertFillSurface2 Options, VPatchBoundaries, VCurvatureControlType, VFaces, VConstraintCurves (G0/G1/G2); require geometric continuity checks. |
| U06 P1 | planar_surface / InsertPlanarRefSurface | V: planar closed sketch, hole. T: independent edges, disconnected contours, noncoplanar rejection. D: no native extra scalar parameters. |
| U07 P1 | surface_offset / InsertOffsetSurface(Thickness,Reverse) | V: flat face +/- offset. T: surface feature selection, curved/multiple faces, offset failures, zero offset. Native scalar args covered. |
| U08 P1 | surface_extend / InsertExtendSurface(ExtendLinear,EndCondition,Distance) | V: distance mode. T: linear=True, curved edges. G: end conditions other than distance, point/surface target selection. |
| U09 P0 | surface_trim / PreTrimSurface + PostTrimSurface | V: inside/outside, multiple regions, surface-tool and mutual trim, sew, rebuild. T: custom view, difficult occlusion, invalid picks; see C08. G: BSplitSystemIn, BSplitLinearIn, BRemovePickedIn currently fixed. |
| U10 P1 | surface_untrim / InsertUntrimSurface2 | V: internal hole. T: face_edges all/external, edge_mode connect/extend, distance, merge=False and trim_opposite. All five native options exposed; no need to add unrelated parameters. |
| U11 P0 | ruled_surface / InsertRuledSurfaceFromEdge2(Type,Length,FlipPullDir,FlipDir,TrimAndSew,Angle,CoordInput,X,Y,Z,BConnectSurface) | V: tangent/normal/sweep and normal/sweep reverse, native FlipDir correction. T: alternate_face, sew. G: tapered/perpendicular-to-vector types, angle, independent pull flip, reference direction instead of coordinate input, connect surface. |
| U12 P1 | knit / InsertSewRefSurface | V: two adjacent sheets. T: solid=True, merge=False, tolerance sensitivity, gaps. G: UseGapFilters and independent MaxValueForGapRange. |
| U13 P0 | thicken / FeatureBossThicken | V: default direction. T: 1/2, merge=False, curved sheet, multibody. G: FaceIndex, FillVolume, feature scope, FeatureCutThicken. |
| U14 P0 | surface_cut / InsertCutSurface | V: both sides of plane. T: keep_piece on multiple regions, real curved tool. G: UseFeatScope/UseAutoSelect/Bodies. |

### 5. Reference and direct editing, sheet metal

| ID / priority | Existing API / native contract | V / T / G |
| --- | --- | --- |
| D01 P1 | offset_plane/reference_plane / InsertRefPlane | V: signed offset and midplane. T: 1/2/3 refs, angle/coincident/tangent/parallel/perpendicular/flip and value conventions. D: reference_plane already exposes native constraint bitmask and SI value; no one-wrapper-per-constraint needed. |
| D02 P1 | reference_axis / InsertAxis2 | V: two planes. T: two points, cylindrical face, straight edge, auto_size=False. Native bool exposed. |
| D03 P1 | reference_points / InsertReferencePoint | V: sketch point, distance/percent/even count along curve. T: edge_center, face_center, intersection, projection, endpoint/direction semantics and multiple curve cases. G: remaining native ref-point types only if meaningful. |
| D04 P1 | coordinate_system / CreateCoordinateSystemUsingNumericalValues | V: origin plus single Z rotation. T: combined XYZ rotations/order, negative angles. G: associative origin and axes from selected references; numeric UseLocation/UseRotation intentionally fixed true. |
| D05 P1 | move_copy_body / InsertMoveCopyBody2 | V: translation and one copy. T: copies=0, >1, rotations/origin, mixed transforms and multiple bodies. G: TransDist reference-direction move, mate-based positioning where needed. |
| D06 P1 | delete_bodies / InsertDeleteBody2 | V: delete one body. T: keep=True, multiple bodies, sheets. Native bool exposed. |
| D07 P1 | scale / InsertScale | V: origin uniform and XYZ scale. T: centroid, multibody. G: coordinate-system type and selection. |
| D08 P1 | offset_faces / InsertMoveFace3 | V: signed offset. T: multiple/curved faces, non-default end conditions. G: translate/rotate, TranslationParams/RotationParams, EndConditionType/OffsetDistance. |
| D09 P1 | delete_faces / InsertDeleteFace2(Refill) | V: open deletion (0). G: delete and patch, delete and fill via correct native modes/FeatureData. T: adjacent/multiple/curved faces. |
| D10 P0 | base_flange / IBaseFlangeFeatureData.Initialize + CreateFeature | V: closed planar and symmetric thickness. B: reverse thickness (C01). T: K-factor and bend radius readback, rebuild/flatten with actual bends. G: open sketch, D1/D2 end/offset/ReverseDirection, bend allowance types/table/gauge/override, material defaults, relief type/ratio/width/depth. Separate edge flange, bends, flatten wrappers remain new capabilities. |
| D11 P1 | suppress / SetSuppression2(SuppressionState,Config_opt,Config_names) | V: active config suppress/resume. G: all/named config, unSuppressDependent; test dependent features and state readback. |
| D12 P0 | modify_feature / AccessSelections + ModifyDefinition | V: extrusion SetDepth. T/R: C12. G: component context for assembly edits; do not duplicate every FeatureData property as custom Python keywords. |

### 6. Temporary geometry and topology

| ID / priority | Existing API | V / T / G |
| --- | --- | --- |
| G01 P1 | box, cylinder, cone / CreateBodyFromBox3/Cyl/Cone | V: Z-oriented box/cylinder/cone/frustum, expected volume. T: arbitrary base and axis, zero-height cylinder sheet, invalid inputs, top radius greater than base, orientation about axis. D: box axial roll can use rotated/transform rather than another argument if documented. |
| G02 P1 | line, arc, ellipse / CreateLine/Arc/Ellipse | V: analytic types and quarter arc length. T: arbitrary axes, major/minor arc direction, ellipse orientation, full-circle/closed bounds. D: line is unbounded; ellipse is full underlying curve; arc explicitly trims native circle. |
| G03 P1 | plane, cylindrical_surface, conical_surface, spherical_surface, toroidal_surface | V: type identity and simple evaluations. T: nondefault origin, axis/ref axes, radius and semi-angle geometry; nonperpendicular/degenerate input; correct normal orientation. Native construction arguments exposed. |
| G04 P1 | bspline_curve / bspline_surface | V: nonperiodic rational/nonrational, default knots, exact quarter-circle evaluations, asymmetric grid. T: supplied nonuniform knots, higher degrees, multiple spans, parameter bounds, validation; G: periodic flags fixed to 0, closed/periodic semantics, periodic U/V independently. |
| G05 P1 | sheet_from_surface, offset_surface | V: rectangular UV planar/rational sheet and positive planar offset. T: reversed/oriented UV, periodic seam, curved negative offset, invalid bounds. G: arbitrary trim loop (CreateTrimmedSheet5) is separate from UV rectangle. |
| G06 P1 | extruded_body, thickened_body, wire_body | V: planar sheet extrusion/thickening direction 0, trimmed arc wire. T: arbitrary vector, thickening other directions, curved sheet, closed finite curves including B-splines (IsTrimmedCurve distinction). G: multi-curve wire creation / sheet knitting via modeler. |
| G07 P1 | planar_body/polyhedron/insert_body | V: closed tetrahedron and contest polyhedron; insert sheet/solid. T: concave faces, winding, holes, invalid shell and simplify=False. G: arbitrary curved B-Rep construction (separate capability). |
| G08 P1 | boolean / Operations2; transformed, translated, rotated | V: overlapping box Boolean, multi-result subtract and tracking, translation, Z90 rotation. T: disjoint/tangent/coincident bodies, arbitrary origin/axis and scale, copy lifetime, array types; distinguish empty intersection from error. |
| G09 P1 | interference / CheckInterferenceBetweenTwoBodies | V: overlapping box, overlap volume. T: disjoint/coincident=True/touching/containment, face array ownership and independent overlap result. |
| G10 P0 | project_curve / ProjectCurveOnSurface + MakeBsplineCurve2 | V: finite line, arc and B-spline onto plane, both signs for spline in probes. T: curved surface, tangent direction, multiple branches, periodic/closed curves, output domain and original unaffected. G: finite-face clipping / multiple projected components if native capability supports them; parametric projection is C03. |
| G11 P1 | curve_point, curve_tangent, curve_derivatives, curve_curvature | V: simple line/circle and spline point. T: arbitrary parameters, higher derivative orders, zero-speed/cusp, periodic boundaries. D: parameter is native, not normalized; curvature unsigned. |
| G12 P0 | edge_length / closest_point | V: simple straight edge and face. T: reversed nonuniform spline, bounded edge, periodic seam, curved trimmed face, absent/invalid point. See C04. G: native parameter return optionally if needed; do not conflate surface and face. |
| G13 P1 | surface_point, surface_normal | V: simple plane and NURBS points. T: curved normal incl. poles, UV seam, outward face sense. G: surface derivatives and curvatures as distinct useful query. |
| G14 P0 | surface_intersections/curve_surface_intersections | V: simple plane-plane and bounded line-plane, miss; persistent/safe/copy lifetime. T: curved/multiple/tangent/closed/bounded B-spline, miss vs native failure; see C10/C11. D: underlying geometry, not trimmed topology. |
| G15 P1 | contains_point/edge_face_intersections/face_face_intersections | V: planar face with hole, finite edge hits, finite curve segments survive closing doc. T: curved holes, tangency, tolerance, orientation, near boundaries. G: coincident area/curve overlaps and isolated point contacts currently not represented; solid point containment is separate. |
| G16 P1 | Tracker set/ids/find/remove | V: body/face/edge/vertex labels, replacement/removal and native copy/Boolean propagation. T: named definition lifecycle, no-arg app, repeated definitions, find all topology kinds. D: rebuild not guaranteed, no global tagging. |
| G17 P1 | PersistentReference / safe_entity / selection_scope | V: persistent ID roundtrip, save/reopen, rebuild, safe entity vs copy; basic selection scope test exists. T: deleted/ambiguous IDs, topology changes, nested scopes, selection restoration after exception, version differences. D: does not promise restoration of deleted topology or crash recovery. |

### 7. Existing document, assembly and drawing abstractions

Lower priority than geometry semantics, but included so older wrappers are not
mistaken for fully audited complete features.

| ID / priority | API | V / T / G |
| --- | --- | --- |
| M01 P1 | Model.faces/edges, Query.select/largest/smallest/filters, Vec, Planes | Existing tests for basic filters and vectors. T: multibody, assembly transformed entities, reversed curves (C04), empty/invalid query and partial selection. D: convenience filters, not exhaustive geometry classifier. |
| M02 P1 | Model.bodies/features/feature/planes/title/path/is_part/is_assembly/is_drawing | Existing basic tests; T: sheet vs solid vs wire semantics, suppressed/hidden bodies and subfeatures, renamed/reordered planes, assembly occurrence context. G: broader topology traversal as needed. |
| M03 P1 | Model.mass | Existing volume use throughout tests. T: density/material, surface/assembly mass, units and coordinate system. G: explicit mass-property selection/scope, accuracy/override options if useful. |
| M04 P1 | Dims/Globals, Model.rebuild/batch | Existing tests for dimension write, equation-driven dimensions and one rebuild. T: other configurations, suppressed dimensions, equation errors, nested batches and restoration of previous graphics/tree flags. G: per-configuration equation/dimension control and explicit rebuild failure reporting. |
| M05 P2 | Props (file/config scope, set/link/raw/kind/names/items/delete) | Existing test_props suite; T: locale, date/decimal formatting, linked/missing/suppressed properties and save/reopen. G: cut-list property scope, explicit cache/resolution metadata only if needed. |
| A01 P1 | components/component/component_planes/mates/bom | Existing basic assembly tests. T: nested subassembly, lightweight/suppressed/virtual components, occurrence transform, BOM grouping by path/config, excluded-from-BOM semantics. D: BOM here is computed list, not native drawing BOM table. |
| A02 P1 | add_component / OpenDoc6 + AddComponent5 | G: ConfigOption/NewConfigName/UseConfigForPartReferences and exact existing-config semantics, rotation/transform and multiple insertions. T: explicit config, assembly component, original active doc and exception cleanup. |
| A03 P1 | mate / AddMate5 | G: distance and angle min/max, gear ratio, positioning only, LockRotation, WidthMateOption and other mate types; marks/multi-entity protocol as applicable. T: all seven exposed kinds, align/flip, units and assembly occurrence refs; return object type contract. |
| A04 P2 | create_drawing/add_view / Create1stAngleViews2/Create3rdAngleViews2/CreateDrawViewFromModelView3 | Existing drawing view/PDF tests. T: first-angle, named views, multiple sheets, unsaved model. G: sheet size/template config, view scale/config/orientation and derived views (section/detail/projection as separate operations). |
| A05 P2 | sheets/views | T: multiple sheets, active sheet, empty/hidden views and traversal order. G: explicit sheet creation/activation separate. |
| A06 P1 | save/export / Save3, Extension.SaveAs, PDF SetSheets | Existing saved model/export/PDF tests. T: selected/current sheet, non-PDF formats advertised in docstring, warnings, errors and paths. G: selected PDF sheets, export data/options, referenced-document and format-specific options; do not advertise unverified export formats as regression-tested. |

### U05 follow-up (2026-12-14)

SOLIDWORKS 2026 SP4.1: native InsertFillSurface2 receives the requested
per-edge Int32 G2 values correctly; runtime observations follow the order
through the geometry request into CATSurfacicGeoOperators.dll. The public
swpy G2 refusal is retained, but its reason is native unreliability, not
an unconditional conversion to tangent.

Two observed failure mechanisms:
- Vertical cylinders and stadium walls: native steep-slope branch in
  +0x19910 reduces solver order from 2 to 1 (status field +1372 = 2).
  Paired G1/G2 samples match; the stadium straight-wall fill does not meet
  curvature continuity.
- Conical supports: solver order remains 2. Initial normal check correctly
  rejects the plane (14.036 degrees for the 5 mm drop fixture). Constraint
  generation +0x15740 leaves the tangent-zero flag +1413 set on the G2 path,
  unlike G1; +0x1b350 sets +1272 = 1 and returns the initial plane without
  a deformation result. The G2 path's transverse normal curvature is near
  zero (480 observed calls in three G2 runs, max abs 6.796e-13 in native
  units), consistent with a cone's generator direction. The G2 path fails
  to account for the normal mismatch in its zero-deformation decision.
  G1 area 1274.567540 mm2, G2 area 1256.637061 mm2 (planar disk); normal
  dot minima 0.999991609 and 0.970142500. Rebuild repeats the result.
  Not a proof that every G2 input fails, or that bypassing the early
  return would yield a correct G2 surface.

Evidence: independent native probes in
Documents/Codex/2026-12-12/new-chat-2/outputs/u05 and
StrataRE/.scratch/cone-g2-reclaim-regression/continuous-probe.json plus
cmd-09-measure.json. The final joint capture covered eight functions,
six solves, 8784 events, zero drops, all 4392 ENTER/LEAVE pairs intact.
No vendor patch or private state mutation. G0/G1 public behavior unchanged;
no G2 recipe established. Original batch records retain historical evidence.

### R7 follow-up (2026-12-14)

SOLIDWORKS 2026 SP4.1, isolated PID 36768, two solids of 12000 and
4000 mm3. The first control Census covered sldapiu/sldprtu: 62 hit
functions, 1253 entries, 45181 not evaluated. All 62 hit pseudocodes
available. Joint nine-function probe: 60 events, complete, no drops.

SelectedItems is a view of the document selection list, not private
mass-property storage. Native setter sldapiu+0x4a4de0 modifies the
SelectionManager; getter +0x4a2eb0 and calculation +0x4a6ed0 read
that list. Setting a body changes the selection, but the cached
volume changes only on Recalculate. Clearing the document selection
restores the whole-part calculation (16000 mm3); assigning a valid
empty VT_DISPATCH array does not clear a selected body. The wrapper
previously left its temporary selection behind despite its documented
contract. Fix: preserve the empty-input-selection requirement, and
ClearSelection2(True) in finally when explicit items were supplied.
No changes to unscoped calculations or raw COM access.

Live source-level check: the isolated driver initially loaded rt41,
whose generic setter still called hasattr/getters. Execute the current
repo's mass_properties and current metadata-based COM setter in that
disposable process without changing installed runtime. Ten alternating
scoped calculations returned correct volumes, zero remaining selections
and two enumerable bodies each; subsequent whole-part volume correct.
A Python exception after scope assignment also left zero selections.
Full current-runtime deployment/regression remains to be done.

One targeted raw API crash trial, after the safe tests: set a valid body
then assign SelectedItems=None using current metadata-based setter.
Probe observed a complete normal setter call (VT 8201, nonnull array),
then entries to +0x4a7d00 and +0x4a4de0 with VT_EMPTY (0) and null
array, neither returned; test process exited. Six events retained,
INTERRUPTED, zero drops. Static implementation calls SafeArrayAccessData
and unconditionally reads array->rgsabound[0].cElements before testing
the HRESULT. This explains a reproducible null-array crash; subsequent independent Windows Application Error (Event 1000) for PID
36768 records 0xc0000005 at sldapiu+0x4a4e84. On-disk disassembly
confirms MOVSXD RDI,DWORD PTR [R13+0x18], immediately after
SafeArrayAccessData and before TEST EAX,EAX. R13 was loaded from
the incoming variant payload (+8); the earlier probe measured NULL. Do not clear via SelectedItems=None.
Independent crash Trace repeat in PID 89320 (same two-solid fixture):
Census RETURN_SITE_COUNT + maxEventsPerThread 100000 on sldapiu/sldprtu.
After confirmed target exit, first stop failed with SESSION_INVALIDATED
because frida-inject exited before reply; second stop recovered the held
shared-memory result, INTERRUPTED. 357 committed entries across five
threads, no omitted or uncommitted entries. Main action thread 98604
has 329 entries, last two at +0x4a7d00 and +0x4a4de0 (positions
327, 328), agreeing with the earlier Probe and Windows fault offset.
42 observed functions; unassessed functions cannot be treated as absent.
Trace is function-entry order, not an exception context. StrataRE commit
104326ef fixes terminal RPC exit races; Host docs commit 2e33116.
Post-restart repeat (PID 36352): first stop recovered 365 entries, six
threads, zero omissions/uncommitted entries; main thread again had 329
entries ending at the same two RVAs. Evidence: StrataRE/.scratch/
r7-first-stop-regression/crash-trace.json.
Evidence: StrataRE/.scratch/r7-crash-trace/crash-trace.json.

The historical getter/clear crash may be this path, but its exact
arguments are unknown. The historical post-calculation enumeration
crash is not reproduced or explained. Do not generalize this finding
to every R7 crash or relax the existing empty-selection restriction.
Disposition: defer the historical intermittent enumeration crash until
a reproducible case is available; do not block unrelated capabilities.
The null-array crash and selection cleanup are established separately.

Evidence: StrataRE/.scratch/r7-mass-properties/{cmd-02-control.json,
cmd-03-selection.json,cmd-04-wrapper.json,cmd-06-current-source.json,
selection-probe.json,null-before.json,null-probe.json}. Only disposable
test document/process used; workspace closed. No vendor binary patches.

### R8 follow-up (2026-12-14)

Historical B52 closed-corner exit with dozens of open documents: no
original exception context; same operation succeeded after restart.
Bounded live comparison on 2026 SP4.1, disposable PID 73132, rt41
add-in with current repository Python source (confirmed swpy.__file__).
The attempted rt55 add-in load failed before any document creation;
its empty PID 45072 was stopped after ExitApp did not finish. No
registration or installed-runtime change.

Use the exact 60 x 40 x 2 mm sheet-metal plate / two 15 mm flanges
fixture from test_closed_corner, overlap with 0.5 mm gap. At one
document and again at ten open documents, both returned CornerFeat,
type 2, end positions 60 / 37.5 mm, volume 7549.612978 mm3. No crash.
Same shared Census owner, sldapiu/sldprtu RETURN_SITE_COUNT + Trace:
4252 versus 2798 entries, 152 versus 141 observed functions (137
common), no omitted/uncommitted entries. 58465 of 161010 requested
functions not evaluated in each window; not a complete execution trace.

External process-handle sampling after each of eight additional
simple extruded parts: private memory grew from 2734.60 to 6620.27 MiB
(~486 MiB/open part in this workload), GDI 1537 to 3276, USER 1829
to 3033. Ten-document corner pre/post private MiB 7086.96/7317.34,
GDI 3482/3484, USER 3156/3158. After closing all ten owned documents
and dropping Python/CLR references: 1980.64 MiB, 1201 GDI, 1663 USER.
After releasing the Census owner: 1700.61 MiB, 4150 handles.
Three further uninstrumented create/close cycles (zero open documents
after each): 2055.73, 2138.91, 2215.78 MiB; 4347, 4479, 4616 handles.
GDI remained 1201. Retained process resources grow even without
instrumentation, but this short run cannot distinguish permanent leaks
from caches or prove resource exhaustion caused the historical exit.
Historical B17 measured ~9943 GDI / 9907 USER during cascading
document failures. The open-document growth here is consistent with
that resource-pressure hypothesis.

No deliberate exhaustion test: stop after ten documents; no reason
to force a system-wide resource failure for this intermittent case.
Keep the existing closed_corner implementation and geometric regression.
Close test-owned documents promptly, use fresh test processes for long
runs as needed, and retain Trace and resource counters if the failure
recurs. R8 remains historical intermittent, not independently reproduced
or a proven native corner-specific bug. No new public wrapper policy.
Evidence: StrataRE/.scratch/r8-resource/{control-trace.json,
loaded-trace.json,trace-comparison.json,cmd-*-resource.json,sample-*.json,
cmd-02-control.json,cmd-12-loaded.json,cmd-13-close-docs.json}.

### E4/E5 follow-up (2026-12-14)

E4: isolated SW 2026 SP4.1 PID 55472, rt41 add-in with current
repository Python source, disposable drawing. Reflect IGtol signature:
SetFrameSymbols2(Int16, String, Boolean, String, Boolean, String,
String, String, String). Integer symbol/material arguments reproduce
the Python binding type mismatch before a native call. Create position
frame with the working integer API, then GetFrameSymbols2 returns
<GTOL-POSI>, <MOD-MMC>, and four empty strings. Installed
lang/english/gtol97.sym confirms library and symbol identifiers.
On the same frame, historical <IGTOL-POSITION> maps to numeric 0
despite string readback; <GTOL-POSI> maps to 23, <GTOL-PARA> to 22,
<GTOL-FLAT> to 15, <GTOL-PERP> to 21. MMC maps to 1, LMC to 3;
diameter flag and frame values preserved. Repeating position restores
the original numeric symbols. The defect in this reproduction was
argument type and symbol identifier, not native symbol mapping.
Integer-based public geometric_tolerance is already correct; no new
string-based wrapper required. Native semantic readback verified,
not a new rendered drawing/PDF comparison.

E5: on the fresh drawing sheet with no revision table, first
InsertRevisionTable2 returned a table and sheet.RevisionTable was
nonnull. The identical second insert returned None while the existing
table remained. Existing dt.revision then produced A/B with the two
descriptions and approved LB on A. Supports the existing one-table
per-sheet wrapper; historical first-insert-None-with-side-effect not
reproduced. Keep the property re-read rather than require a nonnull
return. No additional production changes. Both disposable documents
closed; process exit requested.

Evidence: StrataRE/.scratch/e4-e5-drawing/cmd-01-setup.json,
cmd-02-strings.json, cmd-03-revision.json, cmd-04-close.json.
No binary reverse engineering required: reflection, native API
differential, installed symbol library. E1 already implemented (B57);
E2 already mitigated by current reference reacquisition (C12/D12);
E3 native stale wire analysis recorded under R6. E6 weld beads are
the next unresolved native-result investigation.

### E6 / W01 follow-up (2026-12-14)

Native weld bead investigation on isolated SW 2026 SP4.1 PID 78228,
rt41 add-in with current repository Python source. Read the installed
sldworksapi.chm examples and reflected IFeatureManager signatures.
T-joint: two ISO 40 x 40 x 4 square tubes, perpendicular 200 mm
members; trim upright to crossbar, reference edge at x=y=20 mm,
z=-12..12 mm. Same entities and 3 mm size, no model change between
the two cosmetic calls:

- InsertCosmeticWeldBead2(0, dispatch face arrays, 0.003) with an empty
  selection: None, no feature or body change. With weld-from mark 4
  and weld-to mark 8 (as documented), both counts=1, it returns an
  array containing Weld Bead1 (CosmeticWeldBead). Reference edge
  endpoints match the 24 mm seam, BeadSize=.003, folder TotalLength=24
  in the mm document, TotalNumber=1. Solid volume unchanged at
  203222.650001478 mm3, two solid bodies. Forced rebuild and save/reopen
  preserve size, length, reference geometry and volume. This is a
  reproducible selection-contract failure, not a missing native
  capability. Narrow face-mode wrapper is feasible; edge/path mode and
  other settings not yet verified. No public wrapper added in this
  investigation.

- InsertFilletBeadFeature3 on the T-joint with the documented full
  length, one-sided, no penetration, 3 mm parameters and Int32
  deselection array: None, zero added volume/bodies/features, whether
  using both faces in one set or separated sets with marks 1/2.
  Installed official weldment_box2.sldprt copied to scratch (not
  modified in place). Selected the three API example coordinates
  with marks 1/2/4, dispatched one face and the other two as the two
  arrays. Same scalar parameters produce Fillet Bead5 (WeldBeadFeat),
  added solid volume 220.497363962 mm3, 32 total bodies after creation,
  error code 0. This was a direct call on the copied sample, not the
  complete example macro. ForceRebuild3 and save/reopen retained the
  feature, error code, body count and total volume. No independent
  exact volume prediction for the complex sample. Therefore the API
  is not generally broken; exact geometry-admissibility boundary is
  not established and a generic fillet wrapper is not yet verified.

StrataRE: shared Census RETURN_SITE_COUNT + per-thread Trace on
sldapiu/sldprtu captured 44/83 observed functions and 1150/1471 entries
for the cosmetic fail/success windows respectively, including model
state reads. Fillet failure: 92 functions/2041 entries. Batch inspect
identified sldapiu+0x86af00 API_SelectionSwitch and +0x86ac30 dispatch
to sldfuiu InsertFilletBeadFeature2. Census of sldfuiu: 15 hit
functions/30 entries. Batch inspect identified +0x41a9c0 (parameter
consumption/command), +0x416620 (feature creation/finishAddingFeature,
abort on failed utStatus), +0x417bc0 (copy weld data). Joint Probe of
all three, failure and official success, captured all six entry/return
events each, zero drops. Same scalar payload, failure returns null and
status data nonnull; success returns feature and null status data.
SLDMFCU static inspect of utStatus_c constructor, assignment, and
status-data initialization established message ID at data+8 and severity
at data+24. Final two-function Probe on the reopened T-joint (4 events,
zero drops) measured message ID 17218, severity 2. Read-only LoadStringW
via runtime.eval found matching message in both sldresu.dll and
sldfeaturetranslationsu.dll: "Fillet weld bead failed due to geometric
conditions." This localizes the rejection to native geometric feature
creation, not COM argument binding. It does not prove which geometric
condition failed or whether the T-joint ought to be accepted.

Evidence: StrataRE/.scratch/e6-weld-beads, cmd-*.json, census-*.json,
fillet-probe.json, official-fillet-probe.json, fillet-status.json,
fillet-status-resource.json, fillet-result.SLDPRT and
cosmetic-result.SLDPRT. Tool-use notes in tool-use.md. All experiments
used disposable documents; no vendor binary changes and no new public
wrapper or installed-runtime change.

### E6 implementation follow-up (2026-12-14)

Added Model.cosmetic_weld_bead(faces, other_faces, size) returning
a list of native features; face mode, marks 4/8, dispatch arrays.
Added Model.fillet_weld_bead(faces, other_faces, size, edge_count=1)
for the tested full-length, one-sided, no-penetration solid weld,
using the native face sets, marks 1/2, typed Int32 edge flags, with
all requested intersecting edges included. Both activate their model,
validate face sets and positive finite size before selection, and
clear selection in finally. Geometry refusal becomes FeatureError;
no synthetic solid substitute or unsupported-geometry guarantee.
Explicit edge_count is the caller's native intersection count (not
computed by the wrapper); only count=1 verified. Other modes pending.

Live source-runtime verification (isolated PID 93896, rt41 add-in,
current repository Python package): cosmetic T-joint one seam of
24 mm, 3 mm size, unchanged two solids and volume; same after
rebuild and reopen. The solid T-joint rejection raises FeatureError
and leaves selection empty and volume unchanged. Official copied
weldment_box2 sample: Fillet Bead5, added 220.497363962 mm3, 32 bodies,
zero feature error, rebuild and reopen preserve volume and body count.
Two permanent targeted live pytest cases passed (19.09 s); 547
offline cases passed. The sample regression skips if the installed
tutorial part is absent. No vendor sample edits, no deployment.
Evidence: StrataRE/.scratch/e6-wrapper-regression/pytest-live.log,
cmd-01-setup.json, cmd-02-fillet.json.

### E7 follow-up (2026-12-14)

Rechecked the original InsertSheetMetalJog angle-unit anomaly on
isolated SW 2026 SP4.1 PID 92792, rt41 add-in and current repository
Python source. Same 60 x 40 x 2 mm plate, same one-line sketch and
fixed point, R1, 5 mm inside offset. Raw pi/2: None, no added feature,
original box [0,0,-2,60,40,0] mm. Raw 90: also None (return value is
not a success criterion), adds Jog2 / Jog, box [0,0,-7,60,36.7168,0]
mm, volume preserved at 4800 mm3. Flatten recovers the original
box; fold and forced rebuild retain the jog box. Current jog()
already uses math.degrees(angle) at the native boundary. Existing
three live test_jog parameterizations (90 inside/outside and 45
inside) all passed in 21.46 s. No production change needed.
Evidence: StrataRE/.scratch/e7-jog/cmd-01-raw.json, pytest-live.log.
Public API differential is decisive here; no binary reverse
engineering or independent debugger needed.

### F09 follow-up (2026-12-14)

Reproduced the alternate-face addition defect in isolated SW 2026
SP4.1 PID 76880, rt41 add-in/current repository Python package.
An unrelated SW PID 6164 was not attached or used. Parent geometry:
20 x 30 x 20 mm block, open +Z, wall 2 mm, +X alternate 3 mm.
Initial 4980 mm3; existing index 0 edit to 5 mm yields 5916 mm3,
as predicted by the cavity dimensions. During AccessSelections
reacquire the +Y face from the rolled-back parent, and obtain the
existing +X face from MultipleThicknessFaces. Both valid planar
parent faces. Assign [old,+Y] using a dispatch array, then set
indices 0/1 to .003/.004. Face count becomes 2 but thickness
readback is [.003,0]; ModifyDefinition reports success, error
code 0, volume 4440 instead of 5520 mm3. A subsequent freshly
obtained definition also fails to set index 1. One later wrapper
commit was refused with a modeler-limit message; after rebuild
the malformed shell remains 4440 mm3. A fresh creation with the
existing shell(alternate=...) protocol, 3/4 mm, gives 5520 mm3
and the same volume after forced rebuild. No null-array test
was attempted (known crash).

StrataRE Census on sldapiu: control 83 observed functions/621
entries, treatment 78/656, 87 distinct functions batch inspected.
44685 of 132711 functions not evaluated in each window; no omitted
or uncommitted Trace entries. Static evidence, sldapiu build
0b49965b538d26d5b6520e9b73453181917e07557c41352687b4a4606c0ed5ca:
+63f770 dispatch setter delegates to +63f5b0, which deletes/rebuilds
face array at FeatureData+200 (count +216) without changing numeric
thickness array. +63ed20 index setter and +63e880 getter use separate
dynamic double array via dispatch this-128 -> uoShellData+120 -> +8
and amDynamicArrayCount; the getter defaults to zero, setter ignores
out-of-range positive index. SLDMGU +1ec50 static inspection confirms
the dynamic array element count at data-16. Joint FunctionProbe of
+63f5b0 and +63ed20: 12 entry/leave records, no dropped events.
Control count 1/length 1 and first value .005 -> .0045. List setter
count 1 -> 2, length 1 -> 1, first value .003 unchanged. Subsequent
index setters (including freshly reacquired data) still see
count 2/length 1. Index fields incorrectly requested I32 memory
decode on integer register bases, hence UNREADABLE; call order and
Python inputs establish the indices, not those failed reads. All
face counts, array lengths and first-element observations succeeded.
Thus this is a native independent-array synchronization defect,
not stale COM face proxies, indexing convention or marshaling.
The dispatch setter also dereferences SAFEARRAY before testing
the access HRESULT, consistent with the historical null-array
crash; this crash was not independently reproduced here.

Keep existing edit_shell restriction: existing thickness values
only, no adding/removing alternate faces. Recreate with the verified
creation API if changing the face set is appropriate; recreation
does not guarantee preservation of dependent references. No native
memory writes, binary patching, or production API change. Exact
internal repair path / UI edit equivalence not established.
Evidence: StrataRE/.scratch/f09-shell-edit/{cmd-01-setup.json,
cmd-02-control.json,cmd-03-add-face.json,cmd-04-second-edit.json,
array-probe.json,cmd-06-correct-creation.json,census-*.json,
native-code.json,tool-use.md}. Owned documents closed and isolated
process exit requested.

### R2 follow-up (2026-12-07)

The reconstructed fill pattern case crashed before CreateFeature: the proxy's hasattr
called FeaturesToPatternType's native getter, which dereferenced a NULL object
(sldapiu.dll RVA 0x497267). Typed setters succeeded with the same selection marks
4/16384/1. The generic COM setter now uses cached writable interop metadata.
Square fill of an existing hole on a planar plate is exposed as fill_pattern.
The independent native probe verified 12 holes at the exact grid positions, volume,
forced rebuild and save/reopen. Historical B51 crashes have no dumps; their precise
origin is not proven. See debug/sw_crashes/work/R2_ROOT_CAUSE.md for the evidence.
Other fill layouts and selection combinations are not verified.

### R3 follow-up (2026-12-07)

`mate(cam_face, follower, "cam")` uses CreateMateData / marked selections 1/8 /
CreateMate. R3 traced the crash to invalid native geometry references for a
single full periodic cylindrical cam. Split Line preserves geometry and removes
the failure in the eccentric-cylinder fixture. The public wrapper rejects a
full cylindrical face before entering native mate creation, and does not alter
the part. Independent native probes verified the official vertex-follower
sample, stadium cam, and a split eccentric cylinder with a planar follower.
The latter two followed the analytical displacement over 90 degrees.
Roller followers and arbitrary contour validity are not established.
See debug/sw_crashes/work/R3_ROOT_CAUSE.md.

### R4 follow-up (2026-12-07)

R4 involves taking a component's reference plane through the assembly
(GetSpecificFeature2 on the component feature), then closing the assembly and then the part,
with the part open in its own window. SOLIDWORKS died on the part close in 5 of 10 runs.
Taking the same plane from the component's own part document crashed 0 of 5 times;
taking nothing crashed 0 of 3. A garbage collection before each close did not help (3 of 5).
Both sides return the same wrapper object and part-space values, so the
assembly side offers nothing the part side lacks.

`component_feature`, `component_plane` and `component_axis` (swpy.assembly, Model)
always take the feature from the component's part and map it with the component transform
(p' = s p R + T, row vectors).
The live test uses three instances, one rotated Rz30 Rx45. The back face lies in Front Plane,
the top face is 5 mm short of Plane1, and the four z edges are at the expected distances from Axis1.
The faces' vertices are reported in part space and mapped independently by IMathUtility.
See debug/r4_geometry/README.md.
Raw `GetSpecificFeature2` through the assembly is still reachable and still unsafe.
