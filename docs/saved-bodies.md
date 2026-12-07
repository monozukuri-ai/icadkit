# Saved final bodies

The saved-body viewer supports qualified V7L6/V7L7 and V8L1/V8L2/V8L3/V8L4 display
paths using saved final B-Rep solids. This displays the saved result without replaying feature history.
It is separate from `--csg` and does not claim support for unknown CSG operations.

```sh
uv run --extra preview icadkit view model.icd --saved-brep \
  --schema /path/to/sch_26105.sch_txt --schema-id 26105
```

For an installed updated package, install `icadkit[preview]` and run the same
`icadkit view` command. iCAD and its SDK are not runtime dependencies. An exact
built-in geometry profile is used when available; otherwise the matching catalog
must be supplied explicitly. `--schema-sha256` optionally pins its bytes. Catalogs
are never searched for automatically or included in the distribution.
`--schema-id 26105` applies to resources requesting that exact provider, not to
arbitrary V7L7 files. Missing/mismatched catalogs retain diagnostics and no mesh.

```python
import icadkit

model = icadkit.read("model.icd")
index = icadkit.read_saved_bodies(model)
schema = icadkit.SchemaCatalog.from_file("sch_26105.sch_txt", expected_id="26105")
for body in index.bodies:
    if body.status == "complete":
        mesh = icadkit.evaluate_saved_body(model, body, schema=schema)
        print(mesh.volume_mm3, mesh.area_mm2, mesh.centroid_mm, mesh.face_count)
```

`read_saved_bodies()` is dependency-free. Its `complete` status establishes
binding and placement, not geometry conversion or whole-model coverage. Evaluation
requires a complete parsed B-Rep and topology plus the optional preview runtime.
`model_status` remains `partial` in the index and viewer.

## Qualified binding and geometry

The adapter accepts qualified little-endian V7L2–V7L7 and V8L1/V8L2/V8L3/V8L4
and the root bodies of the [qualified big-endian documents](#big-endian-documents),
complete part/resource indexes, qualified internal owners (including mirrors
where the profile qualifies them) and saved root frames.
External ancestors in a single-file index prevent evaluation. The separate
[assembly viewer](references.md) evaluates each explicitly resolved source in its
own document, then applies the external occurrence transform to its saved result.
Final type-85 markers are distinguished from component markers. Each binding is
an explicit saved reference: a native entity identifier stored in the resource
header, or a saved association record. Resource order, geometry and mass
properties never supply ownership. Unknown layouts, missing or repeated
references are rejected. Imported-solid and evaluated-native final markers are
qualified separately from feature replay.

V8 files that store numbered resources also store one fixed 96-byte
**association record** per entity: the entity identifier, the resource number
and the entity frame. `Document.resource_associations` exposes these records.
A V8 final marker binds through the single association for its identifier; the
association frame must equal the marker frame byte for byte. The word at marker
offset `+32` is not a resource reference: after copies and edits it keeps an
earlier value while resource numbers are reassigned, so it never selects a
resource. Earlier source used that word and therefore rejected owners with
several distinct values (`saved.owner_resource_keys`) and bound some bodies to
another body's resource. Both are replaced by the association rule.

The observed final-result state words at marker offset `+44` include
`01000004`, `01800004`, `03000004`, `03800004`, `04000004` and `04800004`,
with the saved visibility bit `40` added when present. Their other bits are
retained without assigning semantics. Offset `+28` admits the observed words
`00000000` and `01000000`, with the same unique-ID, owner, resource and frame
checks for both. Other states remain unsupported. Local checks add 2,305 bound
records in the installed corpus; separate SDK comparisons match five newly
bound records in volume, area and centroid. Accepting a marker does not qualify
its resource's schema, surfaces or tessellation.

| Profile | Binding | Frame applied after scaling resource metres to mm |
| --- | --- | --- |
| V7L2–V7L6 | Native marker source ID to a unique type-134/version-4 resource | `inverse(saved_root_frame) * saved_resource_frame` |
| V7L7 | Native marker source ID to a unique type-134/version-5 resource | `inverse(saved_root_frame) * saved_resource_frame` |
| V8L1/V8L2/V8L3/V8L4 | The marker's unique association record to a unique type-135/version-6 resource number | `inverse(saved_root_frame) * saved_marker_frame` |
| Original V8L1 template | Native source ID to a unique type-134/version-5 resource; root-owned 704-byte part with identity root and identical marker/resource frames | Qualified marker frame |
| Big-endian V3L4–V3L9, V5L1–V5L4, V6L1, V6L2, V7L1 | Native marker source ID of a root-owned marker to a unique type-134 resource (version 2, 3 or 4) | `inverse(saved_root_frame) * saved_resource_frame` |

V8 occurrences can share one resource number while retaining distinct native
IDs, owners and frames; each has its own association record. Multiple bodies can
belong to the same part in every profile. The marker byte is `0xc1` (or `0x81`
when hidden) on ordinary final bodies; the `0xc0` state is accepted on V8
extended (704-byte) owners and, since 0.3.14, on 352-byte V8L4 parts, where a
purchased part stored its three bodies in that state alone and they bound and
converted like the others. A marker without an association, with
several associations, or whose association names a missing or repeated resource
number has `saved.binding`. A frame that differs between marker and association
has `saved.association_frame`; neither frame is chosen.
Part placement is never applied again. V8 profile revision 2 and later normalize the saved root once,
matching the reopened SDK coordinate system. The older V8L1 template binding
rejects a resource numbered like the marker's `+32` word, conflicting frames and
unqualified owners.
`resource_source_id`, `binding_kind` (`native_source_id` or
`resource_association`) and `frame_source` describe the binding.
`resource_frame_range` locates the frame in the resource header for V7L6/V7L7 and
the native marker for V8 profiles. Original bytes and payload hashes remain available.
The final marker supplies visibility, palette index and layer; colors are
illustrative and layer visibility is not interpreted.

The current converter covers solid and sheet bodies with planes, cylinders,
spheres, cones and tori, bounded by lines, circles, ellipses, source-identified
surface-intersection curves and explicit trims of those curves. A sheet body
becomes its open shell: it meshes and exports like a solid, with no volume
(`solid_count` 0) and the area centroid as its centroid. A wire body (edges
without faces, as iCAD saves construction curves) becomes its edges, chained
into wires where they connect: its mesh is the edge polylines with no
triangles, `volume_mm3` 0.0 and `area_mm2` 0.0, the part shape reports
`volume_mm3` and `area_mm2` as `None` with the length centroid, and the GLB
of `cad3d-ir-icad` draws it as lines. Other body kinds stay unqualified. This is a
bounded surface/boundary combination, not support for arbitrary solids
containing those surfaces. Faces require explicit boundary loops. A conical
face that ends in its apex is stored with a loop of one vertex and no edge; the
adapter closes it with one degenerated boundary edge when that vertex lies at
the cone's apex. Vertex loops elsewhere, on other surfaces, or as a face's only
loop remain unsupported (`saved.half_edge`); the adapter also closes
an apple, horn or lemon torus at its axis point the same way, with one
degenerated edge per axis point. Intersection curves are rebuilt
by the pinned adapter from their two support surfaces and saved chart points;
closed or unresolved branches are rejected without a substitute curve.
Shared source vertices/edges/loops and
material-region shells are preserved. Surface parameter curves, periodic seams
and wire orientation are constructed by the pinned parasolid-kit OCCT
adapter. Generated edges/vertices retain the declared body resolution; existing
source tolerances are preserved, and a source vertex is accepted on its curve
within that declared resolution (never below 1e-6 mm). Surfaces and source
points are not moved, faces
are not sewn or discarded, and no feature operation is guessed. Unresolved
conversion diagnostics, changed face counts, open/invalid solids and incomplete
triangulation reject the whole body.

Tolerance is part of the saved representation, so this is not an exact-arithmetic
claim. `SavedBodyMesh.representation_operations` records the construction steps.
Volume, area and centroid come from the resulting analytic solid; display meshes
use an absolute linear deflection of 0.05 mm by default. Nonanalytic surfaces,
unqualified resource layouts, implicit external-file loading and complete feature
history remain unsupported. Existing `--csg` evaluation remains separately scoped.

An exact built-in schema profile can still lack a base type required by a
resource. Such resources need the explicitly matching catalog. The exact V34
profile includes TORUS (54): qualified trimmed-torus and swept-arc solids do not
require a catalog. Other uncompiled types retain a diagnostic when no catalog
is supplied. Catalogs are not bundled.

The pinned `parasolid-core` backend supplies reviewed B-Rep mappings for
[the built-in schema keys](support.md#schemas), allowing catalog-free reads
within their qualified subsets. The backend maps SPUN_SURF as a surface of
revolution; the adapter admits spun faces, closing a profile end on the spin axis with one
degenerated edge like a cone apex
(`degenerated_spun_axis_boundary`), see the
[roadmap](roadmap.md#version-036-spun-surfaces). Offset surfaces are read but
not converted. Resource parsing does not establish a saved-body binding or
extend the converter's supported surfaces and topology.

## Saved mirrors

For qualified internal part mirrors in V7L6/V7L7/V8L1/V8L2/V8L3/V8L4, reflection is
already present in the saved final B-Rep and its proper marker/resource frame.
The adapter applies only the frame in the table above. It does not reflect by
`Part.is_mirror` or multiply an occurrence orientation matrix. This prevents
reflection from being applied twice. CSG history under mirrored ancestry remains
unsupported by the separate `--csg` evaluator.

Local save/reopen checks cover axis/oblique planes, same/different-plane double
mirrors, mirrored parents and children, rotation/translation after reflection,
and changed root coordinates. The evaluated analytic volume, area and centroid
match SDK observations; closed mesh winding is checked separately. V7L7
within-owner entity mirrors qualify through unique native source IDs, and V8
within-owner mirror copies through their association records.

## Limits and viewer

`SavedBodyLimits` defaults to 256 bodies, 100,000 B-Rep entities, 20,000 traversed
subshape occurrences, 250,000 triangles and 500,000 mesh vertices per body. Source
and output edge/vertex tolerances must not exceed `max_source_tolerance_mm`,
0.5 mm by default (0.01 mm before 0.3.14). Tolerant edges above 0.01 mm are
common in production bodies: of 659 bodies in a 2026 corpus, 63 exceeded it;
with the 0.5 mm bound 50 of the 54 bodies between 0.01 and 0.5 mm converted
and validated, the other four failed closed with kernel diagnostics, and none
of the nine bodies above 0.5 mm converted. The tolerance ceiling is a rejection
policy, not a request to expand source tolerances; nothing is healed.

`read_saved_bodies` accepts `part_limits` and `limits`; `evaluate_saved_body`
accepts `geometry_limits`, `limits` and `linear_deflection_mm`.
`write_native_viewer(..., saved_brep=True, schema=schema)` also accepts
`saved_limits`, `geometry_limits` and the aggregate viewer limits. The CLI uses
the default saved-body/geometry limits and existing read/part/viewer limits.
These guards do not cap native-kernel execution time or total process memory.

The viewer uses `scope="qualified_saved_brep"`, reports evaluated/omitted saved
bodies in `scene.saved_brep`, and labels source components without drawing them
separately. `resources_evaluated` counts distinct resources; `evaluated` counts
body occurrences, including copies that share a resource. Selecting the saved
final body shows its properties and diagnostics.
The model summary continues counting saved records, which include components.
`--saved-brep` and `--csg` are alternative evaluation modes. The default viewer
continues to display only qualified standalone native primitives.

Local qualification includes the design-change tutorial, its changed root frame
and saved visibility, and independently authored boolean models. SDK comparisons
check final face counts, volume, area, centroid and appearance. Synthetic tests
cover independent unit/placement expectations, reordered/duplicate/missing
resources, invalid frames, missing catalogs, limits and optional dependencies.

V7L2–V7L6 use the observed 48-byte final marker and a unique type-134/version-4
resource binding. CSG operands/programs remain opaque; this path reads the saved
final B-Rep without evaluating history. V7L2–V7L5 keep their other limits:
entity geometry and appearance stay opaque and the signed orientation of a
mirrored placement is unqualified, so bodies under a mirrored owner are not
bound there.

### Single-leaf B-Rep markers

A saved B-Rep can be the only leaf of its owner's saved tree instead of the
result of an explicit program. Its marker then carries the component bit
without the explicit-result bit (`0x108e1`, hidden `0x108a1`); the component
states `0x109e1`/`0x109a1` remain operands of another body and are never
bodies. Such a marker binds and is placed exactly like a final marker when:

- V7L2–V7L5: it is listed behind the owner's metadata block and that block's
  saved tree is the one token naming the marker;
- V8L2–V8L4: it is saved inside the owner's metadata block, in the record the
  one-token tree names, with its identifier in the third word. It binds
  through its association record; `SavedBody.byte_range` is the record inside
  the block and the marker frame is read there. The owner must list no native
  geometry, and its listed result markers must be exactly the results of its
  other blocks; otherwise a listed record may be the saved result of the
  leaf, and the leaf is not a body.

Without that tree the state stays `saved.result_layout`. V7L6 and V7L7 do not
qualify the state. The state `0x108c0` (bit 0 clear) and its hidden form
`0x10880` are accepted on V8L3 as well as V8L4 and extended owners: V8L3
resaves of V1–V3 documents keep the state their original markers carry.

### Big-endian documents

The qualified big-endian profiles bind the 48-byte markers owned by the root.
Multi-byte values are in the file's byte order while the flag, state and tag
fields are single bytes in the same positions as in the little-endian marker.
Final states are `0x108c1`/`0x10881` and, in V3 documents, `0x108c0`/`0x10880`;
the single-leaf state binds when a saved tree of the 3D view is the one token
naming the marker. The resource frame is the nine doubles at `+32` of the
resource header, relative to the root frame: the root part record's frame, the
V5 owner record's frame, or the identity for a V3 document. Bodies of non-root
parts report `saved.owner`: their frames are not qualified. The marker's
palette bytes are not qualified, so `appearance.color_index` is `None` and
only the visibility bit is reported. Placement by a non-identity V5 owner
frame follows the little-endian root rule and has no independent reference
measurement yet.

## Local evidence for bindings and conversion

The conversion results below are historical measurements for the named releases.

In a local sample of 305 V8 files with numbered resources, every one of 28,685
indexed resources is named by an association record and every final marker has
exactly one; 27,118 marker frames equal their association frames byte for byte,
while the word at marker `+32` differs from the associated resource number for
6,957 markers. Against the previous rule, 6,739 bodies that were rejected now
bind and 2,670 bodies now bind to a different resource. For every one of 6,059
evaluated bodies the saved [per-entity box](trailer.md) contains the solid in
its local frame, and it is tight for 6,040 of them.

The version 0.3.5 checks convert 27,093 of the sample's 29,703 distinct bound
resources to valid solids. An explicit schema catalog is needed only where no built-in profile
applies: for six of these resources, compared with 27,796 under core 0.3.3.
Results agree with the catalog path, except that 253 resources whose line trims
store unset parameters are now mapped; 168 of them convert. The others keep
their diagnostics: unsupported curve or surface kinds, kernel validation
failures, an intersection limit kind the mapper does not accept and, in
version 0.3.5, SPUN_SURF surfaces.

Version 0.3.6, with its backend release and the adapter changes above,
converts 28,896 of the same 29,703 bodies: 1,803 more and none fewer,
while the 27,093 that converted before keep their volumes and face counts.
Every newly converted body with stored bounds lies within them (17 instances
of one pipe fitting only loosely, with a source vertex box equal to the
converted box), and 120 of them match saved SDK observations. The remaining 807 are
blend or NURBS surfaces (518), kernel failures and invalid faces (199), edge
tolerances above the configured bound (34), vertex loops that are not an axis
end or apex (23), sheet bodies (16), the intersection limit kind (10) and
seven others.

Version 0.3.7 goes further with `parasolid-kit 0.3.7`, which
builds rolling-ball blends, rational and stored-periodic NURBS
and surface-parametric edge curves, while the adapter closes toroidal faces
at their axis point: 29,386 of the same bodies convert, 490 more and none
fewer, with the previously converted bodies unchanged. See the
[roadmap](roadmap.md#version-037-blends-and-the-remaining-conversion-limits)
for what remains.

Saved SDK observations cover 1,789 evaluated bodies from V7L2–V7L7 and
V8L1–V8L3 inputs: volume, area and centroid match for all of them, including
153 with elliptical edges, 347 with intersection curves and 103 cone apexes.
V7L5 has no SDK observation with an evaluated body; its seven evaluated bodies
are checked against the saved bounds only. Bodies that fail conversion keep
their diagnostics; none is reported as matched.
