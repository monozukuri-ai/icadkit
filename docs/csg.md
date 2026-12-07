# Bounded V7L7 CSG

The CSG API reads selected saved V7L7 final-body programs and the
[single-leaf bodies](#single-leaf-bodies) of V7L2–V7L5 and V8L2–V8L4.
`read_csg()` is dependency-free. `evaluate_csg()` uses the optional `preview`
extra to evaluate analytic solids with OCCT and generate a display mesh.
This is partial model support; it does not reconstruct feature history or
provide a whole-model B-Rep/STEP export.

```sh
uv run --extra preview icadkit view model.icd --csg
uv run --extra preview icadkit view model.icd --csg --write-only --output csg-view
```

For an installed updated package, install `icadkit[preview]` and use
`icadkit view model.icd --csg`. Neither iCAD nor its SDK is a runtime dependency.
The default viewer keeps its dependency-free standalone primitive path.

```python
import icadkit

document = icadkit.read("model.icd")
index = icadkit.read_csg(document)
for body in index.bodies:
    if body.status != "complete":
        print(body.body_id, body.diagnostics)
        continue
    mesh = icadkit.evaluate_csg(body)
    print(mesh.volume_mm3, mesh.area_mm2, mesh.centroid_mm)
```

Saved results of unqualified programs may be available through the separate
[saved final body mode](saved-bodies.md). That path reads a saved B-Rep and does
not interpret those feature operations.

## Qualified scope

- Little-endian V7L7, a complete part index/hierarchy and a qualified rigid root
  frame. Internal, nonmirrored owners with one explicitly framed tree are supported.
  Mirrored or external ancestors also keep CSG history evaluation unsupported,
  even when their part coordinate frames are available.
- Saved postfix union, difference and intersection of positive-height boxes and
  cylinders, including the qualified saved checkpoints between operations.
  Multiple independent owners and disconnected solid results are supported.
- Six-vertex prism operands: a frame, a signed
  height along its Z axis and six XY vertices of a strictly convex profile. A
  negative height moves the base along the axis; the frame stays rigid and the
  profile is used as saved. The operand is exposed as a `polygon_extrusion`
  primitive with `profile_points`. Other profiles are `csg.operand_layout`.
- Profile extrusion operands: the
  variable-length line/arc layout of [native primitives](native.md), with a
  frame, a signed height and a closed profile decoded by the same core rules as
  a standalone record. A negative height moves the base along the axis, as for
  prisms; the frame stays rigid and the saved profile is unchanged. The operand
  is exposed as a `profile_extrusion` primitive with `profile`, and evaluation
  sweeps the exact arcs. In the local sample these records occur as single-leaf
  bodies: an owner whose only record is the extrusion and whose saved tree
  names it. Mirrored leaves remain unsupported.
- A single box, cylinder or profile-extrusion leaf with its explicit saved tree
  can also be evaluated.
- Explicit source identifiers, same-owner operands, tree/result binding and
  component backlinks are checked. Resource ordering and cached Parasolid streams
  are not used to infer body ownership.
- Operand frames use `inverse(saved_root_frame) * saved_operand_frame`, in mm.
  Part placement is not applied again. No unit scale is guessed.
- Qualified final markers expose saved color index, visibility and layer. Other
  appearance remains unknown; colors in the viewer are illustrative.

Saved parameter bytes, program metadata bytes, source ranges and identifiers are
retained by `CsgBody` and its operands. The `PartIndex` native entity view remains
unchanged: component records are not promoted to finished standalone primitives.
`parts --require-native` still checks that separate native-primitive scope.
`CsgIndex.status="complete"` describes candidate programs in the indexed scope;
it does not mean that all model entities have geometry. `model_status` stays
`partial`, even when every candidate is evaluated.

Negative box and cylinder heights, sphere/cone/torus and revolution operands,
fillets, mirrors,
additional history/transformation opcodes, imported B-Rep markers, multiple trees
per owner, unknown metadata layouts and automatic external-file loading remain
unsupported. Empty or lower-dimensional boolean results are also unsupported.
An unknown instruction or missing/ambiguous reference rejects the entire body;
no intermediate solid, operand-only replacement, healing or fuzzy repair is used.
Other independent, qualified bodies can still be displayed.

## Single-leaf bodies

A body whose saved tree is exactly one leaf needs no program. V7L7 reads such
a leaf as described above. `read_csg()` also reads it in the profiles whose
`PartProfile.csg_layout` is `"v7_leaf"` (V7L2–V7L5) or `"v8_embedded_leaf"`
(V8L2–V8L4); these profiles qualify no other program, and `read_csg()` returns
an index without bodies when a document has no such tree.

- V7L2–V7L5 list the primitive behind the owner's metadata block, followed by
  one fixed 40-byte result record. The block holds the one-token tree naming
  the primitive, the fixed envelope record and at most one material record.
  The owner's list must be exactly those two records.
- V8L2–V8L4 save the primitive inside the metadata block, in the record the
  one-token tree names, with the primitive's identifier in the third word, and
  list no result for it. An owner saves one block per such body, so it can
  hold several leaves, next to listed saved final bodies that are the results
  of its other blocks. An owner that lists native geometry, or whose listed
  result markers are not exactly the results of its other blocks, is not read
  this way: a listed record may be the saved result of a leaf, and the leaf
  only its definition. Its leaves are left alone and the owner keeps its
  listed bodies.

The primitive has the component layout of a V7L7 leaf (component bit set, no
explicit-result bit, no result backlink) and is decoded by the same core rules
as a standalone record: boxes, cylinders, spheres, cones, tori, extrusions and
revolutions, in `inverse(saved_root_frame) * saved_frame` millimetres. A
mirrored owner requires the mirrored form of the record and the other way
round; a leaf below a mirrored or external ancestor stays `csg.owner`.
`CsgBody.tokens` is the one saved token. In a V8 body that token names the
holding record, so `CsgOperand.source_id` is that token while
`CsgBody.source_id` is the primitive's own identifier. A saved B-Rep leaf is
left to the [saved-body reader](saved-bodies.md#single-leaf-b-rep-markers).

Other records beside the tree are `csg.metadata`, another listed record or
result record is `csg.owner`, and an unqualified component header, mirror
state or primitive layout is `csg.operand_layout`; nothing is drawn for those
bodies. `read_part_shapes()` converts the saved bodies and the leaf bodies of
one owner together in these profiles: they are distinct bodies.

## Evaluation and limits

Mass properties come from the evaluated analytic solid. Display triangles use
an absolute linear deflection of 0.05 mm by default, configurable through
`evaluate_csg(linear_deflection_mm=...)`; triangles are an approximation.
The result includes volume, area, centroid, solid count, vertices, triangles and
face-boundary edges. Invalid/open solids or incomplete triangulation are rejected.

`CsgLimits` defaults to 256 candidate bodies, 64 distinct operands per body,
128 operations, stack depth 64, 20,000 traversed subshape occurrences,
250,000 triangles and 500,000 vertices per evaluation. `read_csg` accepts both
`limits=CsgLimits(...)` and `part_limits=PartLimits(...)`.
`write_native_viewer(..., csg=True, csg_limits=CsgLimits(...))` also enforces its
aggregate `ViewerLimits` triangle/output-byte bounds. The CLI uses the CSG
defaults and exposes the existing read/part/viewer limits.

These are complexity/output guards, not native-kernel memory or execution-time
limits. A single boolean or meshing operation can be expensive before its output
is checked. Optional dependencies are imported only when a qualified body is
evaluated. Missing dependencies and exceeded limits abort before viewer output
is published; individual unsupported/invalid bodies retain scoped diagnostics.

CSG viewer exports use `scope="qualified_native_csg"` when units are qualified.
`scene.csg` reports candidate, evaluated and omitted body counts. Indexed saved
operand records remain selectable, are labelled as operands and are not drawn
separately. Saved record counts include these operands and must not be interpreted
as counts of finished solids. Selecting a result displays its mass properties
and CSG diagnostics; the original saved-record diagnostics remain available.

Qualification uses synthetic malformed programs and independent analytic checks,
plus local saved/reopened SDK comparisons for boolean operations, repeated cuts,
compound programs, disconnected results, transformed roots, held-out dimensions
and final appearance. Single-leaf profile extrusions are compared with 21 saved
SDK observations of volume, area and centroid, including one negative height;
in the local sample all 125 nonmirrored leaves evaluate. This does not
establish general V7L7 compatibility.
