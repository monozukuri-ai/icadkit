"""Independently authored old V7 layouts and fail-closed boundaries."""

import struct

import pytest
from parameter_fixtures import parametric_part, preamble
from part_fixtures import ROOT, A, B, part, view_parts
from test_native import native
from test_saved import document as saved_document

import icadkit

LEGACY = [f"v7l{i}" for i in range(2, 7)]


def metadata():
    raw = bytearray(260)
    struct.pack_into("<5I", raw, 0, 0x21000000, 256, 2, 0, 0xC9500088)
    struct.pack_into("<3I", raw, 160, 0x81000050, 0, 1)
    # Plausible entity/part signatures inside an opaque envelope are ignored.
    raw[180:188] = part(A)[:8]
    struct.pack_into("<I", raw, 240, 0x79000014)
    return raw


@pytest.mark.parametrize("profile", LEGACY)
def test_counted_legacy_metadata_and_preamble_preserve_raw_ranges(profile):
    doc = icadkit.read(
        view_parts(
            [preamble(), part(ROOT, root=True, profile=profile), metadata()],
            profile=profile,
        )
    )
    ix = doc.read_parts()
    assert ix.status.index == ix.status.hierarchy == "complete"
    assert len(ix.parts) == 1 and not ix.parts[0].entities
    opaque = next(r for r in ix.opaque_ranges if r.reason == "entity_metadata")
    assert doc.source_bytes(opaque.byte_range) == metadata()
    with pytest.raises(icadkit.LimitExceededError):
        doc.read_parts(limits=icadkit.PartLimits(max_entities=1))


@pytest.mark.parametrize("profile", LEGACY)
@pytest.mark.parametrize(
    "offset,value", [(8, 1), (160, 0x8100004C), (164, 1), (168, 0), (240, 0x79000018)]
)
def test_unqualified_nested_metadata_stops_without_resynchronizing(
    profile, offset, value
):
    raw = metadata()
    struct.pack_into("<I", raw, offset, value)
    ix = icadkit.read(
        view_parts(
            [part(ROOT, root=True, profile=profile), raw, part(A, profile=profile)],
            profile=profile,
        )
    ).read_parts()
    assert ix.status.index == "partial" and len(ix.parts) == 1
    assert any(d.code == "parts.metadata_layout" for d in ix.diagnostics)


@pytest.mark.parametrize("profile", LEGACY)
def test_wrong_tag_extended_owner_and_non3d_view_never_gain_a_profile(profile):
    for records, prefix in (
        ([part(ROOT, root=True, profile="v8l3")], None),
        ([parametric_part(root=True, profile=profile)], None),
        ([part(ROOT, root=True, profile=profile)], bytes(796)),
    ):
        ix = icadkit.read(
            view_parts(records, prefix=prefix, profile=profile)
        ).read_parts()
        assert ix.profile is None and not ix.parts
        assert ix.source_length_unit is None


@pytest.mark.parametrize("profile", LEGACY[:3])
def test_old_index_qualifies_frames_but_retains_geometry_as_opaque(profile):
    doc = icadkit.read(
        view_parts(
            [
                part(
                    ROOT, root=True, child=A, position=(100, 200, 300), profile=profile
                ),
                part(A, parent=ROOT, position=(107, 211, 313), profile=profile),
                native(),
            ],
            profile=profile,
        )
    )
    ix = doc.read_parts()
    assert ix.status.index == ix.status.placements == "complete"
    child = ix.parts[1]
    assert tuple(row[3] for row in child.placement.world_transform[:3]) == (7, 11, 13)
    assert child.entities[0].primitive is None
    assert child.entities[0].diagnostics[0].code == "native.legacy_inventory"
    assert ix.status.native_geometry == ix.status.appearance == "unsupported"
    # Saved final bodies are indexed separately; no marker means no body.
    saved = icadkit.read_saved_bodies(doc)
    assert saved.status == "complete" and not saved.bodies
    # A listed record without a saved single-leaf tree is not a body either.
    assert icadkit.read_csg(doc).bodies == ()


@pytest.mark.parametrize("profile", LEGACY)
@pytest.mark.parametrize(
    "defect", [None, "missing", "duplicate", "frame", "wrong_version"]
)
def test_old_saved_binding_uses_native_ids_and_resource_guards(profile, defect):
    from test_saved import resource

    resources = [resource(version=4)]
    if defect == "missing":
        resources = []
    elif defect == "duplicate":
        resources = [resource(version=4), resource(version=4)]
    elif defect == "frame":
        resources = [resource(version=4, bad_frame=True)]
    elif defect == "wrong_version":
        resources = [resource(version=5)]
    doc = saved_document(resources=resources, profile=profile)
    assert doc.header.raw_version == bytes((0, 7, 0, int(profile[-1])))
    bodies = icadkit.read_saved_bodies(doc)
    (body,) = bodies.bodies
    assert body.status == ("complete" if defect is None else "unsupported")
    if defect is None:
        assert body.binding_kind == "native_source_id"
        assert body.frame_source == "root_relative_resource"
        assert body.resource_frame_range.start == (
            doc.resources[0].owner_range.start + 32
        )
    assert icadkit.read_csg(doc).bodies == ()


@pytest.mark.parametrize("profile", ["v7l2", "v7l3", "v7l4", "v7l5"])
def test_legacy_assemblies_read_their_child_parts(profile):
    # V7L5 saves an assembly in the same records as V7L2–V7L4: a linked root,
    # its children and their sibling chain.
    ix = icadkit.read(
        view_parts(
            [
                part(ROOT, root=True, child=A, name="Assembly", profile=profile),
                part(A, parent=ROOT, next_id=B, position=(10, 0, 0), profile=profile),
                part(B, parent=ROOT, previous=A, name="部品2", profile=profile),
            ],
            profile=profile,
        )
    ).read_parts()
    assert ix.status.index == ix.status.hierarchy == "complete"
    assert ix.status.placements == "complete"
    assert not ix.diagnostics
    assert ix.profile.profile_id == f"icad-{profile}-parts-r1"
    root, first, second = ix.parts
    assert [p.part_id for p in ix.children(root.part_id)] == [
        first.part_id,
        second.part_id,
    ]
    assert first.placement.world_transform[0][3] == pytest.approx(10.0)


@pytest.mark.parametrize(
    "offset,code",
    [
        # A root that names a child the view does not hold, a root with a
        # parent or a sibling, and a root that is not flagged as one.
        (264, "parts.child"),
        (260, "parts.parent"),
        (268, "parts.parent"),
        (272, "parts.parent"),
        (8, "parts.kind"),
    ],
)
def test_v7l5_links_are_checked_like_the_other_legacy_profiles(offset, code):
    raw = bytearray(part(ROOT, root=True, profile="v7l5"))
    struct.pack_into("<I", raw, offset, A if offset != 8 else 0)
    ix = icadkit.read(view_parts([raw], profile="v7l5")).read_parts()
    assert ix.status.hierarchy != "complete"
    assert ix.status.placements == "unsupported"
    assert any(d.code == code for d in ix.diagnostics)
    assert not any(d.code == "parts.legacy_root_only" for d in ix.diagnostics)
