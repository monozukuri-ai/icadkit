# Changelog

## Unreleased

### Added

- Single-leaf bodies: a body whose saved tree is one leaf is read from that
  leaf. Such documents save no final B-Rep for the body, so they converted to
  nothing before.
  - `read_csg()` reads one saved primitive named by its owner's saved tree in
    V7L2–V7L5 (listed behind the owner's metadata block, followed by one fixed
    result record) and in V8L2–V8L4 (saved inside the metadata block). The
    primitive has the component layout of a V7L7 leaf and is decoded by the
    same core rules as a standalone record, in root-relative millimetres; a
    mirrored owner requires the mirrored record. `PartProfile.csg_layout` is
    `"v7_leaf"` and `"v8_embedded_leaf"` for these profiles, and `read_csg()`
    no longer answers `csg.profile` for them: without such a tree the index
    is `complete` and has no bodies. Unqualified records are reported as
    `csg.metadata`, `csg.owner` or `csg.operand_layout` and never drawn. A V8
    owner that lists native geometry, or a result marker that is not the
    result of another of its blocks, keeps its listed bodies and its leaves
    are not read. See [single-leaf bodies](csg.md#single-leaf-bodies).
  - `read_saved_bodies()` binds a saved B-Rep that is the single leaf of its
    owner's tree (marker states `0x108e1`/`0x108a1`): listed in V7L2–V7L5,
    where it reported `saved.result_layout`, and saved inside the owner
    metadata in V8L2–V8L4, where it was not found at all. Binding, frame and
    units are those of a final marker; the same owner rule applies in V8.
  - `read_part_shapes()` converts the saved bodies and the leaf bodies of one
    owner together in these profiles.
- Big-endian saved bodies. `read_parts()` now answers for big-endian V3L4,
  V3L5, V3L8, V3L9 and V5L1–V5L4 as well as V6L1, V6L2 and V7L1: a V3
  document is its own root, a V5 document's one owner record is the root, and
  the later versions keep their `61000001` root part. `read_saved_bodies()`
  binds the 48-byte markers owned by that root to the resource carrying the
  same identifier and places it with the resource header frame relative to
  the root frame, in millimetres (`saved_body_layout="big_source_id"`);
  `read_part_shapes()` converts them. See
  [big-endian documents](saved-bodies.md#big-endian-documents).
- `PartProfile.mirror_policy="stored_frame"` for V7L2–V7L5: a mirrored
  internal occurrence exposes its stored rigid frame as `world_transform`.

### Changed

- Big-endian V6L1/V6L2/V7L1 part profiles report
  `coordinate_convention="root_relative"`, `source_length_unit="mm"` and
  `saved_body_layout="big_source_id"` (were `"unqualified"`, `None`, `None`).
  The root part's `world_transform` is the identity instead of `None`; frames
  of other big-endian parts remain `None`. A metadata block whose counted
  records consume it exactly no longer makes the index `partial`;
  `parts.legacy_metadata` is kept for other metadata records.
- V7L2–V7L5 no longer report `parts.mirrored_placement` for a mirrored
  internal occurrence: `placement.world_transform` is its stored rigid frame.
  `orientation_world_transform` stays `None`, parts beneath it stay unplaced
  and saved bodies under a mirrored owner stay unsupported.
- The saved marker state `0x108c0` binds on 352-byte V8L3 parts as it does on
  V8L4 and on extended owners, and so does its hidden form `0x10880`: V8L3
  resaves of V1–V3 documents keep the state of their original markers.
  V8L1/V8L2 still report `saved.result_layout` for it on 352-byte parts.

### Fixed

- `read_assembly` places an external reference with the first coordinate
  block of its record. A reference record keeps two frames: the first maps
  the target's stored coordinates into the source document, and the second
  is the occurrence's own part frame, the first composed with the target's
  root frame as it was when the source was saved. The second block was read
  as the reference frame, and because the target's root frame is then
  applied once more, a target whose root frame is not the identity was
  placed with that frame applied twice whenever the source had been saved
  after the target's root frame was set. A source saved before the target's
  root frame moved stores the same frame in both blocks and places as
  before. The single-file reader is unchanged: `Part.placement` of a
  reference record still reports the occurrence's own part frame, and the
  first block stays in `values` / `raw_bytes`.
- Part records that left the index partial, so that no part frame was
  evaluated and `read_part_shapes` reported every part `shape.frame`, now
  read:
  - a V8L4 700-byte owner whose 348-byte extension saves 2 instead of 1 in
    its third word. The extension stays opaque `part_metadata_extension`;
    V8L1–V8L3 headers still require 1 and report `parts.record_layout`.
  - single-fragment binary attributes of subtype `0x19000000` (88 bytes)
    with a leading byte of 3, and of subtype `0x1a000000`, a counted list
    with a 40-byte head and one 56-byte entry per count (96 bytes for one
    entry, 152 for two). They are retained as `PartOpaqueAttribute`; another
    length or count still reports `parts.attribute_layout`.
  - under V8L4, a one-fragment attribute of subtype `0xb0000000` whose second
    word is 15 (the payload that other V8L4 records split into two
    fragments), retained as `PartOpaqueAttribute`. Saved bodies, which need
    a complete index, then bind to their parts.
  - V7L5 assemblies. A linked root and its child parts use the V7L2–V7L4
    records and pass the same hierarchy checks; `parts.legacy_root_only` is
    no longer reported.
- Leader notes whose drawn leader has more than three points (the tip, two
  or more elbows and the end of the shelf; a 2026 production drawing) read
  `complete` with the full `path`. 0.3.11 unpacked exactly three points and
  the whole drawing failed with "too many values to unpack".
- `read_drawing()` keeps an entity whose record raises while it is decoded
  (`ValueError`, `IndexError`, `struct.error`) in place as `invalid` with a
  `drawing.entity_error` diagnostic instead of failing the drawing; size
  limits still raise `LimitExceededError`.

### Added

- The saved-body decoder (Rust) moves to `parasolid-core` 0.3.13: a
  construction blend with null thumb weights no longer fails its body with
  "double array contains null or non-finite data" (four bodies of a 2026
  production file).
- Saved **wire bodies** (edges without faces: construction curves) convert
  to their edges, chained into wires where they connect. `read_saved_bodies`
  and `read_part_shapes` report them `complete` with `solid_count` 0, no
  volume and no area (`None` in part shapes, `0.0` in meshes) and the length
  centroid; their mesh is the edge polylines without triangles, which
  `cad3d-ir-icad` already draws as lines. Fourteen bodies of a 2026
  production file were refused as "Only saved solid and sheet bodies are
  qualified" before. Requires `parasolid-kit` 0.3.14.
- A saved FIN whose source geometry leaves its declared edge tolerance (plus
  the conversion budget) no longer fails the body while the deviation stays
  within `SavedBodyLimits.max_source_tolerance_mm`, the bound that also
  qualifies declared tolerances: the output edge tolerance covers the
  measured deviation and the operation
  `source_fin_deviation_within_tolerance_bound` records it (three bodies of
  a 2026 production file whose FINs differ from the shared edge by 3.5 to
  3.9 µm against a declared 1 µm).
- Blend-heavy saved bodies convert with `parasolid-kit` 0.3.14, which
  rebuilds rolling-ball blends (pipes around their spines, with a fixed frame
  around a closed spine), their contact curves and the edges between blends,
  reads periodic B-surfaces and ring FINs stored a period away from their
  curve, and revolves a spun profile that meets its axis at one end. On the
  three largest V8L4 production files, 407 of 417, 40 of 40 and 199 of 199
  saved bodies convert; the nine others of the first declare edge or vertex
  tolerances above `max_source_tolerance_mm` and the last fails its output
  tolerance where faces reach several millimetres into a B-surface's linear
  extension.
- iCAD SX **V8L4** (header bytes `00 08 00 04`) is qualified for the part,
  view and drawing readers, observed on seven 2026 production files. Its part
  records carry the new tag `0x61000004` with the V8L3 352-byte layout
  (`icad-v8l4-parts-r3`, `saved_entities`, `v8_resource_association`);
  external occurrences (flags `0x50`) may append a 564-byte extension behind
  a `0x101` marker (counted UTF-16 attribute strings and resource links),
  retained as opaque `part_metadata_extension`; and the user attribute text
  record (`User_*,"value"` pairs) saves 230 instead of 1 in its second word.
  V8L4 2D views and composite records use the V8L3 layouts unchanged.
  `qualified_versions()` lists V8L4 for parts, little-endian views and the
  drawing layout. The saved final bodies of V8L4 files are Parasolid V35
  streams (`SCH_3501238_35102_13006`), which parasolid-core 0.3.12 resolves
  through its `family-35102-13006` profile (coverage `family_inferred`); on
  the seven files, 365 of 460 saved bodies converted to OCCT solids.
- `NativeEntity.kind` names the qualified record kind, and construction
  geometry and annotations read `complete` without a primitive instead of
  `unsupported` (`native.layout`): reference points (type 1, 80 bytes),
  reference planes (type 2, 104 bytes; marker byte `0xc0` on the three
  default planes, `0xc1` on placed ones) and reference axes (type 5, 152
  bytes), whose records hold two retained values, a point and, for planes a
  unit normal, for axes the half-length, a unit direction and the two end
  offsets; and the annotation class (marker class byte `0x80`): text (21),
  leader notes (22), length, angular and diameter dimensions (25, 26, 27),
  coordinate-system tables (248) and type-15 labels, whose 96-byte block
  holds two retained values and a rigid frame before the attribute block,
  text runs and items that stay raw. Qualified on 57 points, 607 planes, 82
  axes and 1,761 annotations of V7L2–V8L4 files, including the 2026
  production files. Primitives report their primitive kind in the same field.
- Final-body markers in the `0x550108c0` state on 352-byte V8L4 parts bind
  and convert like the `0xc1` state (a purchased part whose three bodies
  carry only that state: 8 faces, 7,528 mm³ each, placed on the part).
  Before, V8 accepted that state only on 704-byte extended owners.

- Saved **sheet bodies** convert to their open shells: `read_saved_bodies`,
  `read_part_shapes`, `evaluate_saved_body` and the viewer mesh them like
  solids, with `solid_count` 0, no volume (`ShapeBody.volume_mm3` is None,
  `CsgMesh.volume_mm3` is 0.0) and the area centroid. Wire bodies (curves
  without faces; 14 of the 40 bodies of a 2026 production part) and other
  body kinds stay unqualified (`saved.body_kind`).
- The preview bridge maps swept surfaces (`swept`, parasolid-core
  `SurfaceKind::Swept`), so saved bodies bounded by them convert instead of
  stopping with `preview.geometry_kind`.
- `GeometryLimits.max_nodes` defaults to 1,000,000 (was 100,000); a 4.6 MB
  production body streams 108,613 nodes, and the payload bound still applies.
- Non-fatal backend diagnostics no longer fail a saved-body conversion. The
  only one the builder raises, `occt.parametric_approximation` (sampled
  FIN-to-output differences above the source edge tolerance while the
  conversion error budget passed), is recorded as the operation
  `source_fin_deviation_within_conversion_budget`; fatal or error-level
  diagnostics still raise `saved.conversion_diagnostics`.

### Changed

- The `preview` extra accepts `parasolid-kit` 0.4: the requirement is
  `parasolid-kit[occt]>=0.3.14,<0.5` (was `<0.4`). The code is unchanged; an
  environment that needs `parasolid-kit` 0.4 can now install the extra.
- `SavedBodyLimits.max_source_tolerance_mm` defaults to 0.5 mm (was 0.01).
  Tolerant edges and vertices above 0.01 mm are common in production bodies
  (63 of 659 in the 2026 corpus); with the new bound 50 of the 54 bodies
  between 0.01 and 0.5 mm convert and validate, the other four fail closed
  with their kernel diagnostics, and none of the nine bodies above 0.5 mm
  converted. The bound is still a rejection policy; nothing is healed.

### Changed

- The native extension now embeds `parasolid-core` 0.3.12 (was 0.3.7) and
  the `preview` extra requires `parasolid-kit[occt]>=0.3.12`. Another
  modeller build of a reviewed schema resolves through its schema family
  instead of failing with `schema.missing_base_schema`; four standard iCAD
  profiles carry new revisions (`icad-1700000-16100-r2`,
  `icad-2401000-20000-r3`, `icad-2901000-28101-r2`, `icad-3200000-32001-r2`);
  SWEPT_SURF (67) is declared for the 13006 keys and `SurfaceKind::Swept`
  (`section`, `direction`) reaches Python as the `swept` surface kind, which
  the saved-body conversion now accepts.
- `DrawingText.underline`: view labels ("A-A", "Z矢視図") append one line
  item after their runs; it is read like a dimension item in both byte
  orders, and the fixed words of such labels (+14, +46, +60, +76) read
  `complete`. V5-V7 elliptical arcs saved as curves carry `0x90` in header byte
  7 and are accepted, and 3D projection frames (type 211, a rotation matrix
  without drawn items) are attribute records.
- `read_drawing()` interprets five more saved 2D record types. Ellipses and
  elliptical arcs (types 88 and 89) become `DrawingPrimitive` kinds
  `ellipse` / `elliptical_arc` with the semi-axes, the axis rotation and
  parametric start/sweep angles; free curves (type 16) become
  `DrawingCurve` (knots, chord lengths, length, saved extent; the six
  segment words are retained raw); leader notes (type 22) become
  `DrawingNote` (text runs, arrowhead, leader path, arrow parameters);
  symbols (type 212) become `DrawingSymbol` (drawn point markers, lines,
  arcs, vectors, text runs and the nested member lists of groups as opaque
  ranges). Angle dimensions (type 26) and the leader variant of diameter
  and radius dimensions are interpreted (`center`, `radius`, `arc_start`,
  `arc_sweep`, `measured`, `value` in degrees; `leader`), and text records
  with the 88-byte attribute block of V8 labels read `complete`. Composite
  records share one framing; sizes follow the file byte order, the marker
  bytes do not. `DrawingWriter` gains `Ellipse2D`, `EllipticalArc2D`,
  `Curve2D`, `LeaderNote2D` and `AngleDimension2D`. See
  [drawing scope](drawing.md#drawing-scope).
- Legacy composite records read too: text records and the text runs of
  dimensions, notes and symbols decode CP932 runs (flag byte `0x40`) in
  big-endian documents (V1L9–V7L1) and little-endian V7L2–V7L5, with all
  numbers in the file byte order, so dimensions and texts are no longer
  gated by version. Diameter dimensions on arcs (three arcs before the pick
  point), points with an appended attribute record (128-byte type 1) and
  line-information records (type 224: the framed lines, circles and text
  runs of P&ID and circuit drawings, with the saved `name`) are
  interpreted; motion-verification records (230–234) and line information
  without framed items are reported as `drawing.attribute_record`.
- Further legacy layouts: the big-endian hatch (rendered lines without a
  boundary), the half-arrow length dimension (type 29), the older leader
  note with a two-point leader (type 34) and the leader without text (44),
  blocks of text lines (14), the trajectory lines and labels of motion
  verification (230, 234) and its circles (232), texts with a trailing
  attribute chunk (view labels, update marks) and hidden runs inside
  composite records. Type 29 is a chamfer dimension (`kind="chamfer"`: the
  chamfer size of the text, one drawn arrowhead on a leader) and the older
  note (34) is a balloon whose circle is `DrawingNote.circle`.
- UTF-16LE runs accept the flag variants at `+49` (view labels of frame
  files), `vectors` items carry one, two or three vectors (surface-texture
  symbols, type 28, read as `DrawingSymbol`), the elliptical arcs of V5–V7
  (a free curve with an appended chunk) read as `DrawingCurve`, and type 12
  (a point with two segments) is the `vectors` primitive.
- `View.placement` and `ViewIndex.placements` decode the 264-byte control
  records of the 2D global view as `ViewPlacement`: the view origin on the
  sheet (millimetres of the 2D global view), the view scale, the saved record
  identifier and the 2D view name, in the file byte order. Records are matched
  to `2d_view` entries by name; `views.placement`, `views.placement_view`,
  `views.placement_ambiguous` and `views.placement_missing` report deviating
  records, records without a view, repeated names and views without a record.
  Geometry stays view-local; see [view placement](drawing.md#view-placement-on-the-sheet).
  In the installed corpus 817 of 855 2D views have a record and every one
  agrees with the view header's scale.
- `Header.version_label` (`V8L3`), `Header.version` (`(8, 3)`),
  `icadkit.version_label()` and `icadkit.qualified_versions()`
  (`VersionSupport`) name the saved product version and the versions each
  scope is qualified for, so an unqualified version such as `V8L4` can be
  reported before its `*.profile` diagnostics. `icadkit inspect --json` adds
  `version_label`.

- `Document.to_bytes()` serializes the directory-indexed container with its
  framing recomputed (directory offsets and lengths, `RES`/`V/W` length
  words, the MOD total-word field) while unknown fields, record payloads, the
  `USR` length word and the tail are copied. Unmodified documents reproduce
  their input byte for byte; `scripts/verify_roundtrip.py` checks a directory
  of files. The Rust crate exposes the same model as `Container`. This is the
  foundation for writing, not a writer: nothing is interpreted or invented,
  and no output has been opened by iCAD.

- `Document.container()` exposes that model as `Container` and
  `ContainerRecord` for byte-exact editing from Python; `Container.to_bytes()`
  serializes an edited copy through the same native serializer.
- `Part.materials` and `Part.material` read the saved material records
  (CP932 name, identifier such as `SS400`, specific gravity) of the counted
  metadata block that follows a part record in the qualified little-endian
  layouts; an all-zero record is an empty material (`is_empty`). See
  [materials](parts.md#materials). Rows include them as `materials`.
- `icadkit.read_part_shape()` and `read_part_shapes()` collect a part's
  qualified solids (saved final bodies, else CSG results, else standalone
  native primitives) into one OCCT compound in the part frame or the
  document frame, with exact mass properties, a per-part drawability status
  and reason, JSON rows and STEP/BREP export (`PartShape`, `ShapeBody`,
  `PartShapeIndex`, `PartShapeLimits`). Native spheres, cones, tori and
  revolutions and primitives with an improper frame (signed heights,
  mirrored entities) are built for this. See [part shapes](shapes.md).
- `DrawingWriter.delete_entities()`, `clear_view()`, `delete_view()` and
  `entity_ids()` remove saved or added records and views; `WriteResult`
  reports `deleted_entities` and `deleted_views`. Deleting the captured
  text, length and diameter dimension records and the captured local view
  reproduces iCAD's own earlier files up to save noise.
- `add_view()` takes `origin` and writes the view's placement record into
  the 2D global view (origin on the sheet, scale, name), as every observed
  document stores one per 2D view; `delete_view()` removes it, keeps at
  least one 2D view and retargets the active-view name in RES. The MOD
  view counts and the global view's placement count are maintained.
  `DrawingWriter.MAX_VIEW_NUMBER`, `MAX_VIEW_NAME_BYTES` and
  `view_capacity` expose the observed bounds. See
  [writing](writing.md#per-part-drawing-files).
- `DrawingDimension` interprets the diameter family (record type 27) as
  `diameter` or `radius`: the measured circle, pick point, dimension line,
  line point and arrowheads, with arc items (`DimensionItem.kind="arc"`);
  43 records with SDK observations agree in centre, value and line point.
  The writer's `DiameterDimension2D` writes the observed default placement
  and reproduces the captured pair bit for bit up to save noise.
- `icadkit.DrawingWriter` writes a copy of a document with new 2D views and
  point, line, circle and arc records (`Point2D`, `Line2D`, `Circle2D`,
  `Arc2D`, `EntityStyle`, `WriteResult`), appending saved records verbatim
  with `add_raw_entity()`. Entity IDs continue after the largest saved record
  ID, view bookkeeping (length, group words, count, extent) is updated and the
  container framing is recomputed. The output reproduces captured iCAD pairs
  up to save noise but has never been opened by iCAD:
  `WriteResult.verification` is `corpus_consistent`. See
  [writing](writing.md).
- `DrawingText` qualifies the saved text layout: base point, writing
  direction, raw way code, character height, width and pitch, per-line
  origins, scale factor and rotation, with the derived cell-based box and
  anchor for unrotated text; 183 text entities with SDK observations match.
  A complete layout makes the text entity `complete`, and the writer's
  `Text2D` writes one or two lines in that layout without the glyph cache.
  See [views and drawing](drawing.md#drawing-scope) and [writing](writing.md).
- `DrawingDimension` frames every little-endian dimension record and
  interprets the length layout: measured points, dimension line, line
  point, value text, arrowheads, aux lines, value and arrow parameters;
  126 length dimensions with SDK observations agree. The writer's
  `LengthDimension2D` writes that layout with its rendered items. See
  [views and drawing](drawing.md#drawing-scope) and [writing](writing.md).
- `DrawingHatch` reads hatch records: anchor, boundary edges and the
  rendered lines with their angle and spacing; every hatch of the local
  corpus frames this way. The writer's `Hatch2D` hatches a simple polygon
  in that layout. See [views and drawing](drawing.md#drawing-scope) and
  [writing](writing.md).
- `View` qualifies the saved entity count, scale and extent of 2D views
  (`entity_count`, `scale`, `raw_scale_text`, `extent`, `extent_kind`) and
  retains the record word `+24` as `raw_entity_words`. In the local corpus
  every one of the 4,050 2D views stores the entity count, a positive scale
  and a box or the empty sentinel; 62 views with SDK observations match
  their scale and extent. 3D views keep these fields unqualified. See
  [views](drawing.md#qualified-formats-and-classification).

### Changed

- Package releases use `python3 scripts/bump_version.py X.Y.Z` to update the
  shared Cargo version and synchronize lock files, restoring them on failure.
  CI checks crate inheritance, dynamic Python metadata, lock versions and
  release tags. Dependency versions and historical release notes remain
  independent of the package version.
- README and usage guides describe capabilities without repeating the package
  release number. Version-update examples use placeholders; historical release
  notes and validation results retain the versions they describe.
- The authored framing fixtures (`tests/fixture_builders.py`, the public
  corpus) now store the MOD total-word count the way every observed iCAD
  file does, so `corpus/public.jsonl` pins new hashes for the same eight
  cases and `scripts/verify_corpus.py` additionally requires each case to
  serialize byte for byte.

## 0.3.7

### Added

- Saved bodies on rolling-ball blend surfaces convert. A BLENDED_EDGE with
  equal offsets is built as the pipe of the blend radius around its spine, and
  an intersection with a BLEND_BOUND construction surface is taken as the
  blend's contact curve on the support that the reference assigns to it,
  interpolated from the spine and checked against the source chart points. In
  the local sample 477 of the 518 bodies with blend surfaces convert, every
  one with stored bounds lies within them and six match saved SDK
  observations; the whole sample rises from 28,896 to 29,386 of 29,703 bound
  bodies, and the bodies that converted before give the same volumes and
  face counts. See [saved bodies](saved-bodies.md) and the
  [roadmap](roadmap.md#version-037-blends-and-the-remaining-conversion-limits).
- Saved bodies whose toroidal face reaches its axis convert: an apple or horn
  torus (minor radius not below the major radius), or a lemon torus, stores
  that axis point as a loop of one vertex-only half-edge, and the adapter
  closes the face there with one degenerated edge like a cone apex
  (`degenerated_torus_axis_boundary`).

### Changed

- The registry dependency is `parasolid-core 0.3.7`, which keeps the
  profiles, IDs and hashes of 0.3.6, and the `preview` extra pins
  `parasolid-kit[occt]==0.3.7` instead of 0.3.6. That release's OCCT interop
  builds rolling-ball blends, rational and stored-periodic NURBS, edges whose
  own geometry is a surface parameter curve, and parameter curves on offset
  surfaces.
- Backend versions are declared only in `Cargo.toml` and `pyproject.toml`.
  `build_info().parasolid_core_version` is read from `Cargo.lock` when the
  crate is built, `scripts/check_license.py --write` rewrites the ledger
  headers and crate notices from the lock, and the artifact and install
  verifications check structure instead of literal versions. The runtime
  checks that refused any parasolid-kit release other than the pin
  (`csg.backend_version`, `preview.backend_version`) are gone: the `preview`
  extra's exact requirement is what installs the qualified release.
- The install commands in the documentation no longer pin the icadkit
  version.

### Upgrade from 0.3.6

Version 0.3.6 was tagged but its publication to PyPI did not complete, so
PyPI installations move from 0.3.5 to 0.3.7 and should read the 0.3.6 notes
as well. Existing APIs keep their signatures and no public name is removed.
The package still has no mandatory Python runtime dependencies. The
`preview` extra now pins `parasolid-kit[occt]==0.3.7`; environments that
installed an earlier pin must upgrade it together with icadkit.
`build_info().parasolid_core_version` and `icadkit info` report 0.3.7 with
unchanged built-in profile IDs and hashes.

The diagnostics `csg.backend_version` and `preview.backend_version` no longer
occur; a missing backend still raises `csg.missing_dependency` or
`preview.missing_dependency`. Saved bodies that 0.3.6 rejected for blend
surfaces (`preview.geometry_kind`) or for a torus axis vertex loop
(`saved.half_edge`) may now convert, and
`SavedBodyMesh.representation_operations` may list further operation names
such as `degenerated_torus_axis_boundary`. JSON consumers must allow the
additional values while continuing to check each scope's status; results
that depended on either rejection should be read again.

### Scope

Mirrored CSG history, complete assembly geometry, inherited attributes and
complete drawing reconstruction remain unsupported. Of the bound saved bodies
in the local sample, 317 still do not convert: periodic faces whose loops
cross the seam or are split by a neighbour's seam, edge tolerances above the
configured bound after a seam fix, sheet bodies, an intersection limit of
kind `B`, a blend family whose NURBS support does not contain its own chart
points, and cliff-edge blends. Offset surfaces are read but not converted.
Trailer edge items on cones, spheres and tori, free-form items, older block
revisions, the `0x1x`/`0x2x` block kinds and the named table stay opaque. See
the [support boundaries](support.md) and the [source roadmap](roadmap.md) for
the version-support stages and their local validation scope.

## 0.3.6

### Added

- Line/arc profile extrusions as CSG operands, including saved single-leaf
  bodies whose only record is the extrusion. The profile follows the rules that
  qualify standalone records; a negative height moves the base along the axis,
  as for prism operands, and evaluation sweeps the exact arcs. Mirrored leaves
  and sphere, cone, torus or revolution operands remain unsupported. In a local
  sample, 125 of the 134 bodies rejected as `csg.operand_layout` now evaluate,
  and 21 saved SDK observations match volume, area and centroid. See
  [CSG](csg.md).
- `TrailerFace.surface` and `TrailerEdge.parameter_line`, with the
  `TrailerSurface` and `TrailerParameterLine` types, decode the analytic items
  of qualified blocks: plane, cylinder, cone, sphere and torus parameters in
  the entity's local millimetre frame, and the straight parameter-space image
  of an edge entry in its first face entry. Against 4,710 bound bodies, every
  decoded surface equals the saved one and every decoded edge image ends
  inside its face entry's box. See
  [trailing container](trailer.md#surface-and-edge-items).
- Saved bodies on spun surfaces (SPUN_SURF) convert. A profile end on the spin
  axis, stored as a loop of one vertex-only half-edge, closes the face with one
  degenerated edge like a cone apex (`degenerated_spun_axis_boundary`). In the
  local sample 31 of the 35 saved bodies on spun surfaces convert and two match
  saved SDK observations; the other four fail for reasons that are not spun
  specific. See [saved bodies](saved-bodies.md).

### Changed

- The registry dependency is `parasolid-core 0.3.6`. SPUN_SURF (68) maps as a
  `spun` surface (profile curve, spin axis, degeneracy points and parameters,
  x axis) instead of a partial B-Rep: in the local sample of 33,943 resources
  all 66 occurrences are complete, 33,902 resources map completely and the 11
  mapping failures are unchanged. Built-in profile IDs and hashes are
  unchanged.
- The `preview` extra pins `parasolid-kit[occt]==0.3.6` instead of 0.2.0. Its
  OCCT interop fixes conversion failures that icadkit had traced to the
  adapter: loops of a face that opposes its surface, closed intersection
  branches, horn and apple tori, loops through a sphere pole or cone apex, and
  the arc chosen on a closed analytic branch. Of the 2,610 bodies that failed
  under 0.3.5, 1,770 now convert within their stored bounds, and the whole
  sample rises from 27,093 to 28,896 of 29,703 bound bodies; the bodies that
  converted before give the same volumes and face counts.
- Saved-body conversion compares source vertices with their curves within the
  body's declared linear resolution (never below 1e-6 mm) instead of the
  backend default alone. Nothing is moved or healed. In the local sample, 101
  of the 107 bodies rejected for a line vertex off its curve now convert and
  lie within their stored bounds.

### Upgrade from 0.3.5

Existing APIs keep their signatures and no public name is removed. The package
still has no mandatory Python runtime dependencies. The `preview` extra now
pins `parasolid-kit[occt]==0.3.6`; environments that installed the 0.2.0 pin
must upgrade it together with icadkit. The compiled Rust reader uses
`parasolid-core 0.3.6` with unchanged built-in profile IDs and hashes.

B-Reps that contain SPUN_SURF are complete: `require_complete()` accepts them,
their surfaces report kind `spun` with `profile`, `base`, `axis`, `start`,
`end`, `start_parameter`, `end_parameter` and `x_axis` attributes, and the
`geometry.unsupported_surface` diagnostic no longer appears for them. Saved
bodies that were rejected under 0.3.5 may now convert. Results that depended
on either rejection should be read again.

`TrailerFace.surface` and `TrailerEdge.parameter_line` are `None` for layouts
that are not decoded. CSG bodies may contain `profile_extrusion` operands, and
`SavedBodyMesh.representation_operations` may list
`degenerated_spun_axis_boundary`. JSON consumers must allow the additional
fields and values while continuing to check each scope's status.

### Scope

Mirrored CSG history, complete assembly geometry, inherited attributes and
complete drawing reconstruction remain unsupported. Blend surfaces, rational
or periodic NURBS and offset surfaces are read from the source but not
converted to solids, and an intersection limit of kind `B` is rejected.
Trailer edge items on cones, spheres and tori, free-form items, older block
revisions, the `0x1x`/`0x2x` block kinds and the named table stay opaque. See
the [support boundaries](support.md) and the [source roadmap](roadmap.md) for
the version-support stages and their local validation scope.

## 0.3.5

### Added

- `read_views()` / `read_drawing()` with the `views` / `drawing` CLI commands:
  direct old-format view/registered-part inventories and bounded big-endian
  V6L1/V6L2/V7L1 internal part inventories. Saved 2D points, lines, circles and
  arcs use view-local millimetres. UTF-16LE text content is exposed separately
  from unsupported text layout. See [views and 2D entities](drawing.md) for
  exact profiles and limits.
- Explicit `read_assembly()` resolution and `assembly` / `view --reference-root`
  CLI support for qualified V7L6/V7L7/V8L1/V8L2/V8L3 external assemblies,
  including mirrored references. Separate document/occurrence identities,
  dependency hashes, bounded per-call caches and explicit
  missing/ambiguous/cycle/limit states preserve provenance. Single-file reads
  keep their existing behavior. See [external references](references.md).
- Internal mirror occurrence orientation in V7L6/V7L7 and V8L1/V8L2/V8L3.
  SDK-compatible part frames remain separate from signed orientation; stored
  raw coordinates and parameters are preserved. Qualified native mirrors and
  saved final B-Reps display without applying reflection twice. Reflected
  box/cone meshes preserve outward triangle winding.
- `read_parameters()` for [saved 3D parameter tables](parameters.md) in
  qualified V8L1 standard-part templates, their V8L3 resaves and V7L7/V8L3
  internal placements. Root-owned template entities appear in the part
  inventory. Expressions are retained, not executed.
- `Document.read_trailer()`, `Document.read_trailer_block()` and the
  `icadkit trailer` command for the container after the indexed records. Its
  framing is the same in both byte orders. Each compressed block is stored under
  a saved entity identifier; revisions 7 and 8 expose a stored single-precision
  enclosing box in the entity's local frame, which is not always the smallest
  one, and their face and edge tables as `TrailerBlockData.faces` and `.edges`:
  saved node identifiers, the stored surface type code, a parameter-space box
  per face entry and the two face entries of each edge. Surface and curve
  parameters, older revisions and the named table remain opaque. See
  [trailing container](trailer.md).
- V8 association records as `Document.resource_associations`.
- Qualified six-vertex polygon extrusions, including concave profiles, negative
  heights and negative-height mirrored records, decoded and displayed. Local
  SDK comparisons cover 21 mirrored records. Other polygon layouts, holes and
  tapers remain unsupported.
- Standalone extrusions with straight and circular profile segments
  (`profile_extrusion`, `NativePrimitive.profile`) and revolved profiles
  (`revolution`, `NativePrimitive.revolution_profile`), displayed in the native
  viewer. See [native primitives](native.md).
- Negative heights in qualified cylinders, with or without the mirror flag:
  the solid extends along the frame's negative Z. `height` stays positive and
  the exposed Z column is reversed once. Qualified nonmirrored boxes accept
  negative heights too, retaining the source sign and reversing the display
  frame's Z axis once.
- Saved bodies with elliptical edges, source-identified intersection curves and
  cone apexes convert. Other curve kinds, vertex loops away from a cone apex
  and non-solid bodies remain unsupported. See [saved bodies](saved-bodies.md).
- Six-vertex convex prism operands, with a signed height, in the bounded CSG
  reader. In the checked inputs these records occur only in owners outside the
  CSG scope, so no additional body is evaluated yet.
- `icadkit view --max-bodies` for `--saved-brep` and `--csg`.

### Changed

- V8 saved final bodies bind through the saved association records. The word
  at marker `+32` no longer selects a resource: it is not a resource reference.
  This binds bodies previously left with `saved.binding` and corrects bodies
  that were bound to another body's resource. `SavedBody.binding_kind` is now
  `resource_association` for V8, replacing `saved_resource_key`, and
  `PartProfile.saved_body_layout` is `v8_resource_association`. A frame conflict
  yields `saved.association_frame`.
- V7L2–V7L5 saved final bodies bind by native source ID
  (`saved_body_layout="v7_legacy_source_id"`), as V7L6 already did. Their entity
  geometry, appearance and mirrors keep the existing limits.
- Observed type-85 final-result variants `03` and `04` bind with the existing
  unique-ID/resource/frame checks. Ambiguous V8 associations remain unsupported.
  The observed `+28=0` state is accepted with the same guards, adding 2,305
  bound records in the local installed corpus.
- The registry dependency is `parasolid-core 0.3.5`. Its twenty-six further
  exact iCAD profiles give catalog-free raw parsing and source B-Rep mapping
  for fifteen embedded keys and eleven standard keys. Offset surfaces are read
  under the keys where they were observed, and a trimmed curve on a line with
  unset parameters is mapped from its end points. In a local sample of 33,943
  resources, 33,913 parse without a catalog and agree with the catalog path;
  the others keep their diagnostics. Profile IDs and hashes come from the
  backend; see [supported schemas](support.md#schemas).
- Attribute records with several fragments, or with the saved visibility bit,
  are retained as `Part.opaque_attributes` instead of geometry entities. Text
  fragments inside them are not promoted to extended text.
- View framing traverses repeated 264-byte view-control records under a
  qualified `40000000` metadata group in either byte order. Unknown framing
  still stops. The observed big-endian V5L1/V5L3 `50000001` groups of
  112/192-byte records are traversed while keeping their links and names
  opaque. Ten more real files have complete view framing; part/assembly
  semantics remain separately qualified.

### Upgrade from 0.3.0

Existing APIs keep their signatures and no public name is removed. The package
still has no mandatory Python runtime dependencies. The `preview` extra remains
pinned to `parasolid-kit[occt]==0.2.0`; the compiled Rust reader uses
`parasolid-core 0.3.5`.

V8 saved bodies may bind to a different resource than before, or bind where
they were rejected. Results that depended on the earlier marker-word rule
should be read again. Their `binding_kind` is `resource_association` instead of
`saved_resource_key`.

`NativePrimitive.kind` now also includes `polygon_extrusion`,
`profile_extrusion` and `revolution`. The new fields `profile_points`,
`profile`, `revolution_profile` and `mirror_convention` are `None` where they do
not apply. JSON consumers must allow additional fields while continuing to
check each scope's status.

The exact V34 built-in profile is now `icad-sch34101-13006-r3` and the embedded
V30 profile `icad-sch30000-13006-r6`. Consumers pinning the old profile IDs or
hashes must update their expectations; `icadkit.build_info()` lists the
identifiers and `GeometryResult.schema` reports the selected hash. Nearby
schema keys and unknown base types do not gain implicit support.

### Scope

Mirrored CSG history, complete assembly geometry, inherited attributes and
complete drawing reconstruction remain unsupported. Offset surfaces are read
from the source but not converted to solids. Trailer surface and curve
parameters stay opaque. See the [support boundaries](support.md) and the
[source roadmap](roadmap.md) for the version-support stages and their local
validation scope.

## 0.3.0

### Added

- `icadkit view` and `icadkit.viewer` for offline native display, part/property
  inspection, selection and saved visibility. Unsupported entities retain their
  diagnostics; unreadable inventories fail before opening an empty viewer.
- Bounded V7L7 part access with root-relative millimetre frames and standalone
  primitive ownership. Counted metadata framing extends V7L7/V8L3 traversal;
  unknown framing preserves the unparsed tail and scoped status.
- V8L1/V8L2 inventories with names, hierarchy, stored text and external names.
  Units, evaluated frames, native geometry and appearance remain unavailable.
- `Part.opaque_attributes` retains qualified binary attribute records, source
  ranges and ownership. Values are not interpreted as typed properties or BOM.
- Full native spheres, circular cones/frusta and full ring tori in V7L7/V8L3,
  with dimensions, frames, saved appearance and bounded viewer meshes.
- `read_csg()`, optional `evaluate_csg()` and `view --csg` for qualified V7L7
  box/cylinder unions, differences and intersections. Operands remain undrawn.
- `read_saved_bodies()`, optional `evaluate_saved_body()` and `view --saved-brep`
  for qualified V7L7/V8L3 saved final solids. V8L3 uses explicit resource keys;
  shared resources retain each occurrence's placement. Spherical, conical and
  toroidal saved surfaces have bounded conversion support.
- Published `parasolid-core 0.3.1` supplies exact V34 profile revision 2 with
  TORUS (54), removing the catalog requirement for qualified toroidal resources.

### Upgrade from 0.2.0

The package still has no mandatory Python runtime dependencies. The `preview`
extra remains pinned to `parasolid-kit[occt]==0.2.0`; the compiled Rust reader
uses `parasolid-core 0.3.1`. Install the extra for CSG, saved-body evaluation or
resource preview/GLB. Native parameter viewing needs only the base package.

`NativePrimitive.kind` now also includes `sphere`, `cone` and `torus`.
`height` can be `None` for spheres/tori. Cones use `radius`, `top_radius` and
`height`; tori use `major_radius` and `minor_radius`. The new radius fields are
`None` for other kinds. JSON consumers must allow additional fields, including
`opaque_attributes`, while continuing to check each scope's status.

The exact V34 built-in profile is `icad-sch34101-13006-r2`, revision 2, with
SHA-256 `eaebc3477246b7a6b56d1b5dc500029beba46f54e9226973883bc444684f26eb`.
Consumers pinning the old profile ID/hash must update their expectations.
Nearby schema keys and unknown base types do not gain implicit support.

Part and primitive frame conventions remain profile-specific. V7L7 is relative
to the saved root; V8L3 retains saved-global frames. Do not apply part placement
again to an already placed primitive or evaluated saved body.

### Scope

Every viewer is a partial model. V8L1/V8L2 provide inventory only. Binary
attribute values, mirrors, automatic external loading, whole-scene GLB,
drawings and general feature/history evaluation remain unsupported. Partial
native spheres/tori, offset cones and horn/spindle tori do not gain substitute
meshes. See [support boundaries](support.md).

## 0.2.0

### Added

- `Document.read_parts()`, `PartIndex.walk()` and `to_rows()` for bounded native
  part hierarchy, snapshot definitions and unresolved external references.
- Qualified millimetre part frames, names/comments and stored extended text,
  retaining raw bytes, ownership, scoped diagnostics and unknown values.
- Native box/cylinder dimensions and global frames, plus saved entity palette
  index, visibility and layer. Unsupported shapes remain in the inventory.
- `icadkit parts` with JSON output, explicit scope statuses and resource limits.
- Exact built-in `SCH_3401212_34101_13006` support via `parasolid-core 0.3.0`.
- Optional `icadkit[preview]`, Python preview/server APIs and `icadkit preview`
  for one solid resource, metre-based GLB and an offline browser viewer.
  The caller declares resource units; hashes and source mappings accompany export.
- Preview dependencies and synthetic geometry checks in platform wheel CI.

### Upgrade from 0.1.0

Existing inspection, resource extraction, geometry APIs and CLI commands retain
their contracts. The base package still has no mandatory Python dependencies.
Install the preview extra only when conversion/viewing is needed. Native part
access does not require iCAD, Wine, a schema catalog, or the preview extra.

Qualified resources using the new exact V34 profile can omit the explicit schema
catalog. An explicitly supplied catalog remains authoritative. Availability of a
profile does not imply support for arbitrary geometry with that schema key.

Part frames and native primitive frames use millimetres; resource geometry
retains its own coordinates and requires independently established units.
A primitive's stored frame is already global, so applying the part frame again
would transform it twice. Resource-to-part placement remains unresolved.

### Known limits

- Native layout support is limited to the qualified little-endian V8L3 profile.
  Mirrored frame evaluation, typed/custom attributes, inheritance, automatic
  external loading and persistent cross-save identities are not provided.
- Native primitive parameters do not constitute an evaluated B-Rep. Saved
  appearance is per entity, not effective part/face appearance or RGB color.
- Preview supports a bounded solid/analytic topology subset. Unsupported trimming
  and invalid OCCT conversions are rejected without partial output or healing.
  One authored through-hole resource is known to fail with `occt.invalid_shape`.
- GLB retains resource coordinates and illustrative colors; complete assemblies,
  native CSG, drawing interpretation, STEP export and ICD writing remain outside
  this release. See [support](support.md) and [preview](preview.md).

## 0.1.0

Initial release with bounded header inspection, owner-based resource indexing,
validated X_B extraction, exact-schema raw geometry/B-Rep access, provenance,
CLI diagnostics, and platform wheel/source distribution verification.
