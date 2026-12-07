"""Single-leaf bodies: one saved primitive or one saved B-Rep named by its
owner's saved tree, listed in V7L2-V7L5 and saved inside the owner metadata in
V8. Authored records, not iCAD exports."""

import math
import struct

import pytest
from fixture_builders import association, document_factory
from part_fixtures import ROOT, A, B, part, view_parts
from test_csg import component
from test_saved import resource
from test_v8l4_saved import marker

import icadkit

LEAF, HOLDER, RECORD = 0x80000003, 0x80000001, 0x80000002


def leaf(sid=LEAF, *, flags=0x100E1, height=10.0, origin=(0, 0, 0)):
    """A box component without the explicit-result bit: 10 by 10 by |height|."""
    b = bytearray(component(sid, origin=origin, parameters=(height, 0, 0, 10, 10)))
    struct.pack_into("<I", b, 12, 75 << 24 | flags)
    return bytes(b)


def result_record(sid=RECORD, *, state=0x560124C1):
    return struct.pack("<10I", 40, 1, 0, state, sid, 0, 0xFD000010, 0x01000000, 0, 0)


def block(records, *, header=0xC9500088):
    """One owner metadata block holding the given length-framed records."""
    b = bytearray(160)
    struct.pack_into(
        "<5I", b, 0, 0x21000000, 156 + len(b"".join(records)), len(records), 0, header
    )
    struct.pack_into("<I", b, 152, 0xC0000001)
    return bytes(b) + b"".join(records)


def tree(token, *, word=1):
    return struct.pack("<5I", 0x79000014, 0, 1, word, token)


def envelope(word=1):
    b = bytearray(80)
    struct.pack_into("<4I", b, 0, 0x81000050, 0, 1, word)
    return bytes(b)


def material():
    b = bytearray(216)
    struct.pack_into("<I", b, 0, 0x7A0000D8)
    return bytes(b)


def embedded(record, *, holder=HOLDER):
    """A record saved inside the block: its identifier moves to the third word."""
    inner = bytearray(record)
    inner[8:12] = record[16:20]
    inner[16:20] = bytes(4)
    return (
        struct.pack("<4I", 0x7C000000 | (16 + len(inner)), 0, 8 + len(inner), holder)
        + inner
    )


def listed_document(
    profile="v7l4", *, records=None, entities=None, flags=None, word=1, extra=()
):
    """A root and one child whose only body is a listed single leaf."""
    if records is None:
        records = [material(), envelope(word), tree(LEAF, word=word), *extra]
    if entities is None:
        entities = [leaf(), result_record()]
    return icadkit.read(
        view_parts(
            [
                part(ROOT, root=True, child=A, profile=profile, position=(1, 2, 3)),
                part(A, parent=ROOT, profile=profile, flags=flags, position=(7, 8, 9)),
                block(records),
                struct.pack("<I", 0x30010000),
                *entities,
            ],
            profile=profile,
        )
    )


def embedded_document(profile="v8l4", *, blocks=None, flags=None, entities=()):
    if blocks is None:
        blocks = [block([material(), tree(HOLDER, word=0), embedded(leaf())])]
    records = [
        part(ROOT, root=True, child=A, profile=profile, position=(1, 2, 3)),
        part(A, parent=ROOT, profile=profile, flags=flags, position=(7, 8, 9)),
        *blocks,
    ]
    if entities:
        records += [struct.pack("<I", 0x30010000), *entities]
    return icadkit.read(view_parts(records, profile=profile))


def one(doc):
    (body,) = icadkit.read_csg(doc).bodies
    return body


@pytest.mark.parametrize("profile", ["v7l2", "v7l3", "v7l4", "v7l5"])
@pytest.mark.parametrize("word", [1, 0x801])
def test_listed_leaf_is_one_body_in_root_relative_millimetres(profile, word):
    doc = listed_document(profile, word=word)
    body = one(doc)
    assert body.status == "complete" and body.tokens == (LEAF,)
    assert body.source_id == LEAF and body.tree_id == 1
    (operand,) = body.operands
    primitive = operand.primitive
    assert primitive.kind == "box" and primitive.box_dimensions == (10, 10, 10)
    # The stored frame is absolute; the saved root frame is removed once and
    # the part placement is not applied again.
    assert [row[3] for row in primitive.world_transform[:3]] == [-1, -2, -3]
    assert doc.source_bytes(body.byte_range) == leaf()
    assert body.appearance.layer == 1 and body.appearance.visible
    # The part inventory keeps both listed records opaque.
    owner = doc.read_parts().parts[1]
    assert [e.primitive for e in owner.entities] == [None, None]


def test_listed_leaf_converts_with_the_part_frame_removed():
    pytest.importorskip("OCP")
    pytest.importorskip("parasolid_kit")
    doc = listed_document()
    shape = icadkit.read_part_shapes(doc, frame="world").shapes[1]
    assert shape.status == "complete" and [b.source for b in shape.bodies] == ["csg"]
    assert shape.volume_mm3 == pytest.approx(1000)
    assert shape.centroid_mm == pytest.approx((4, 3, 2))
    local = icadkit.read_part_shapes(doc, frame="part").shapes[1]
    assert local.centroid_mm == pytest.approx((4 - 6, 3 - 6, 2 - 6))


@pytest.mark.parametrize(
    "change,code",
    [
        ({"entities": [leaf()]}, "csg.owner"),
        ({"entities": [leaf(), result_record(state=0x560124C0)]}, "csg.owner"),
        (
            {"entities": [leaf(), result_record(), result_record(0x80000009)]},
            "csg.owner",
        ),
        ({"entities": [leaf(flags=0x110E1), result_record()]}, "csg.operand_layout"),
        ({"entities": [leaf(flags=0x101E1), result_record()]}, "csg.operand_layout"),
        (
            {
                "records": [
                    envelope(),
                    tree(LEAF),
                    struct.pack("<4I", 0x7B000010, 0, 0, 0),
                ]
            },
            "csg.metadata",
        ),
        ({"records": [tree(LEAF)]}, "csg.metadata"),
        ({"entities": [leaf(height=0.0), result_record()]}, "csg.operand_dimensions"),
    ],
)
def test_unqualified_listed_leaf_is_reported_and_never_drawn(change, code):
    body = one(listed_document(**change))
    assert body.status != "complete" and body.operands == ()
    assert body.diagnostics[0].code == code


def test_other_trees_and_other_layouts_are_not_leaf_bodies():
    # A tree naming another record, a tree of several tokens and the V8 word.
    for records in (
        [envelope(), tree(0x80000077)],
        [envelope(), struct.pack("<7I", 0x7900001C, 0, 3, 1, LEAF, RECORD, 2)],
        [envelope(), tree(LEAF, word=0)],
    ):
        assert icadkit.read_csg(listed_document(records=records)).bodies == ()
    # A listed leaf is a V7L2-V7L5 layout; V7L6 keeps its own readers.
    doc = listed_document("v7l6")
    assert icadkit.read_csg(doc).status == "unsupported"


def test_mirrored_owner_requires_and_accepts_the_mirrored_leaf():
    mirrored = listed_document(
        flags=8, entities=[leaf(flags=0x110E1, height=-10.0), result_record()]
    )
    body = one(mirrored)
    assert body.status == "complete"
    assert body.operands[0].primitive.mirror_convention == "signed_height"
    plain = one(listed_document(flags=8))
    assert plain.diagnostics[0].code == "csg.operand_layout"


def test_leaf_below_a_mirrored_ancestor_stays_unsupported():
    doc = icadkit.read(
        view_parts(
            [
                part(ROOT, root=True, child=A, profile="v7l4"),
                part(A, parent=ROOT, child=B, flags=8, profile="v7l4"),
                part(B, parent=A, profile="v7l4"),
                block([envelope(), tree(LEAF)]),
                struct.pack("<I", 0x30010000),
                leaf(),
                result_record(),
            ],
            profile="v7l4",
        )
    )
    assert one(doc).diagnostics[0].code == "csg.owner"


@pytest.mark.parametrize("profile", ["v8l2", "v8l3", "v8l4"])
def test_embedded_leaf_is_one_body_without_a_listed_record(profile):
    doc = embedded_document(profile)
    body = one(doc)
    assert body.status == "complete" and body.tokens == (HOLDER,)
    # The tree names the holding record; the primitive keeps its own identifier.
    assert body.source_id == LEAF and body.operands[0].source_id == HOLDER
    primitive = body.operands[0].primitive
    assert primitive.kind == "box" and primitive.box_dimensions == (10, 10, 10)
    assert [row[3] for row in primitive.world_transform[:3]] == [-1, -2, -3]
    assert doc.source_bytes(body.byte_range)[12:16] == leaf()[12:16]
    assert doc.read_parts().parts[1].entities == ()


def test_each_block_of_an_owner_is_its_own_embedded_body():
    blocks = [
        block([tree(HOLDER, word=0), embedded(leaf())]),
        block(
            [
                tree(0x80000011, word=0),
                embedded(leaf(0x80000013, origin=(50, 0, 0)), holder=0x80000011),
            ]
        ),
    ]
    bodies = icadkit.read_csg(embedded_document(blocks=blocks)).bodies
    assert [b.status for b in bodies] == ["complete", "complete"]
    assert [b.source_id for b in bodies] == [LEAF, 0x80000013]


@pytest.mark.parametrize(
    "records,code",
    [
        ([tree(HOLDER, word=0), embedded(leaf(flags=0x101E1))], "csg.operand_layout"),
        ([tree(HOLDER, word=0), embedded(leaf(flags=0x110E1))], "csg.operand_layout"),
        (
            [
                tree(HOLDER, word=0),
                embedded(leaf()),
                struct.pack("<4I", 0x7B000010, 0, 0, 0),
            ],
            "csg.metadata",
        ),
        ([tree(HOLDER, word=0), embedded(leaf(height=0.0))], "csg.operand_dimensions"),
    ],
)
def test_unqualified_embedded_leaf_is_reported_and_never_drawn(records, code):
    body = one(embedded_document(blocks=[block(records)]))
    assert body.status != "complete" and body.operands == ()
    assert body.diagnostics[0].code == code


def test_embedded_record_must_be_named_and_framed_by_its_block():
    # Another holder, a listed-style record and a wrong inner length are not
    # single-leaf bodies; nothing inside the block is searched for.
    stale = bytearray(embedded(leaf()))
    struct.pack_into("<I", stale, 8, 4)
    for records in (
        [tree(HOLDER, word=0), embedded(leaf(), holder=0x80000077)],
        [tree(HOLDER, word=1), embedded(leaf())],
    ):
        assert icadkit.read_csg(embedded_document(blocks=[block(records)])).bodies == ()
    body = one(embedded_document(blocks=[block([tree(HOLDER, word=0), bytes(stale)])]))
    assert body.diagnostics[0].code == "csg.owner"
    # V8L1 has no qualified leaf layout.
    assert icadkit.read_csg(embedded_document("v8l1")).status == "unsupported"


def boolean_block():
    """The block of a body made by one operation on two operands: its result
    is a listed final marker."""
    program = struct.pack("<7I", 0x7900001C, 0, 3, 0, 0x80000001, 0x80000002, 2)
    return block([program])


def owner_with_final_marker(*blocks, profile="v8l4"):
    """A root owning the given blocks and one listed final B-Rep marker."""
    body, frame = marker(0x550108C1, sid=0x80000021, origin=(0, 0, 0))
    view = view_parts(
        [
            part(ROOT, root=True, profile=profile),
            *blocks,
            struct.pack("<I", 0x30010000),
            body,
        ],
        profile=profile,
    )
    size = int.from_bytes(view[500:504], "little") * 4
    data = bytearray(
        document_factory()(
            [resource(sid=901, version=6), association(0x80000021, 901, frame)],
            view_payload=view[504 : 496 + size - 4],
            tail=b"",
        )
    )
    data[12:16] = view[12:16]
    return icadkit.read(bytes(data))


def test_leaf_bodies_and_saved_bodies_of_one_owner_are_all_converted():
    pytest.importorskip("OCP")
    pytest.importorskip("parasolid_kit")
    # One block per body: the leaf, and the body whose result is the marker.
    doc = owner_with_final_marker(
        block([tree(HOLDER, word=0), embedded(leaf())]), boolean_block()
    )
    shape = icadkit.read_part_shapes(doc, frame="world").shapes[0]
    assert sorted(b.source for b in shape.bodies) == ["csg", "saved"]
    assert shape.status == "complete"
    leaf_body = next(b for b in shape.bodies if b.source == "csg")
    assert leaf_body.volume_mm3 == pytest.approx(1000)
    assert math.isfinite(shape.volume_mm3) and shape.volume_mm3 > 1000


def test_leaf_beside_a_possible_listed_result_is_left_to_the_other_readers():
    # A final marker that is not the result of another block of the owner may
    # be the saved result of the leaf: the leaf is then only its definition.
    doc = owner_with_final_marker(block([tree(HOLDER, word=0), embedded(leaf())]))
    assert icadkit.read_csg(doc).bodies == ()
    (saved,) = icadkit.read_saved_bodies(doc).bodies
    assert saved.status == "complete" and saved.source_id == 0x80000021
    # So may a listed primitive, qualified or not.
    listed = leaf(0x80000005, flags=0x100C1, origin=(50, 0, 0))
    doc = embedded_document(entities=[listed])
    assert icadkit.read_csg(doc).status == "complete"
    assert icadkit.read_csg(doc).bodies == ()
    # A component marker is an operand of another tree, never such a result.
    doc = embedded_document(entities=[brep_marker(0x80000031, state=0x550109E1)])
    assert one(doc).status == "complete"


def test_listed_primitive_stays_the_body_of_an_owner_with_a_leaf_block():
    pytest.importorskip("OCP")
    listed = leaf(0x80000005, flags=0x100C1, origin=(50, 0, 0))
    doc = embedded_document(entities=[listed])
    shape = icadkit.read_part_shapes(doc, frame="world").shapes[1]
    assert [b.source for b in shape.bodies] == ["native"]


# -- saved B-Rep leaves ---------------------------------------------------------


def brep_marker(sid=LEAF, *, state=0x550108E1):
    return struct.pack(
        "<12I",
        48,
        9,
        0,
        state,
        sid,
        0,
        0xFD000018,
        0x01000000,
        11,
        0,
        0x212,
        0x03000044,
    )


def saved_listed(profile="v7l5", *, records=None, markers=None, resources=None):
    if records is None:
        records = [envelope(0x801), tree(LEAF, word=0x801)]
    view = view_parts(
        [
            part(ROOT, root=True, profile=profile, position=(100, 200, 300)),
            *([block(records)] if records else []),
            struct.pack("<I", 0x30010000),
            *([brep_marker()] if markers is None else markers),
        ],
        profile=profile,
    )
    size = int.from_bytes(view[500:504], "little") * 4
    data = bytearray(
        document_factory()(
            [resource(LEAF, version=4)] if resources is None else resources,
            view_payload=view[504 : 496 + size - 4],
            tail=b"",
        )
    )
    data[12:16] = view[12:16]
    return icadkit.read(bytes(data))


@pytest.mark.parametrize("profile", ["v7l2", "v7l3", "v7l4", "v7l5"])
def test_listed_brep_leaf_binds_and_places_like_a_final_marker(profile):
    doc = saved_listed(profile)
    (body,) = icadkit.read_saved_bodies(doc).bodies
    assert body.status == "complete" and body.source_id == LEAF
    assert body.binding_kind == "native_source_id"
    assert body.frame_source == "root_relative_resource"
    # Resource frame (10, 20, 30) relative to the saved root frame.
    assert [row[3] for row in body.world_transform[:3]] == [-90, -180, -270]
    # The saved-body reader owns the leaf: it is not also a primitive body.
    assert icadkit.read_csg(doc).bodies == ()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"records": []},
        {"records": [envelope(), tree(0x80000077)]},
        {"records": [envelope(), struct.pack("<6I", 0x79000018, 0, 2, 1, LEAF, 1)]},
        {"profile": "v7l6"},
        {"profile": "v7l7", "records": []},
    ],
)
def test_brep_leaf_state_needs_the_single_leaf_tree_of_its_owner(kwargs):
    (body,) = icadkit.read_saved_bodies(saved_listed(**kwargs)).bodies
    assert body.status == "unsupported"
    assert body.diagnostics[0].code == "saved.result_layout"


def test_component_marker_is_still_not_a_body():
    doc = saved_listed(markers=[brep_marker(state=0x550109E1)])
    assert icadkit.read_saved_bodies(doc).bodies == ()


def saved_embedded(profile="v8l3", *, state=0x550108E1, links=None, records=None):
    body, frame = marker(state, sid=LEAF, origin=(100, 200, 300))
    if records is None:
        records = [material(), tree(HOLDER, word=0), embedded(body)]
    view = view_parts(
        [
            part(ROOT, root=True, profile=profile, position=(100, 200, 300)),
            block(records, header=0xC9510088),
        ],
        profile=profile,
    )
    size = int.from_bytes(view[500:504], "little") * 4
    if links is None:
        links = [association(LEAF, 901, frame)]
    data = bytearray(
        document_factory()(
            [resource(sid=901, version=6), *links],
            view_payload=view[504 : 496 + size - 4],
            tail=b"",
        )
    )
    data[12:16] = view[12:16]
    return icadkit.read(bytes(data))


@pytest.mark.parametrize("profile", ["v8l2", "v8l3", "v8l4"])
def test_embedded_brep_leaf_binds_through_its_association(profile):
    doc = saved_embedded(profile)
    (body,) = icadkit.read_saved_bodies(doc).bodies
    assert body.status == "complete" and body.source_id == LEAF
    assert body.binding_kind == "resource_association"
    assert body.resource_id == doc.resources[0].resource_id
    # The marker frame equals the root frame here: the body is not moved.
    assert [row[3] for row in body.world_transform[:3]] == [0, 0, 0]
    # The frame is read from the record inside the block.
    record = doc.source_bytes(body.byte_range)
    assert record[12:16] == struct.pack("<I", 0x550108E1)
    assert body.resource_frame_range.start == body.byte_range.start + 48
    assert icadkit.read_csg(doc).bodies == ()


def test_embedded_brep_leaf_beside_a_possible_listed_result_is_not_a_body():
    leaf_marker, leaf_frame = marker(0x550108E1, sid=LEAF, origin=(100, 200, 300))
    final, frame = marker(0x550108C1, sid=0x80000021, origin=(100, 200, 300))

    def document(*blocks):
        view = view_parts(
            [
                part(ROOT, root=True, profile="v8l3", position=(100, 200, 300)),
                *blocks,
                struct.pack("<I", 0x30010000),
                final,
            ],
            profile="v8l3",
        )
        size = int.from_bytes(view[500:504], "little") * 4
        data = bytearray(
            document_factory()(
                [
                    resource(sid=901, version=6),
                    association(LEAF, 901, leaf_frame),
                    resource(sid=902, version=6),
                    association(0x80000021, 902, frame),
                ],
                view_payload=view[504 : 496 + size - 4],
                tail=b"",
            )
        )
        data[12:16] = view[12:16]
        return icadkit.read(bytes(data))

    holder = block([tree(HOLDER, word=0), embedded(leaf_marker)], header=0xC9510088)
    # The listed final marker may be the saved result of the leaf.
    (body,) = icadkit.read_saved_bodies(document(holder)).bodies
    assert body.status == "complete" and body.source_id == 0x80000021
    # With the block of the marker's own body, both are bodies.
    bodies = icadkit.read_saved_bodies(document(holder, boolean_block())).bodies
    assert sorted(b.source_id for b in bodies) == [LEAF, 0x80000021]
    assert [b.status for b in bodies] == ["complete", "complete"]


def test_embedded_brep_leaf_never_binds_without_one_association():
    for links in ([], [association(LEAF, 901, (0, 0, 0, 0, 0, 1, 1, 0, 0))] * 2):
        (body,) = icadkit.read_saved_bodies(saved_embedded(links=links)).bodies
        assert body.status == "unsupported"
        assert body.diagnostics[0].code == "saved.binding"
    # A component state inside the block is an operand, not a body.
    (body,) = icadkit.read_saved_bodies(saved_embedded(state=0x550109E1)).bodies
    assert body.diagnostics[0].code == "saved.result_layout"
    # A block whose tree names another record holds no body.
    other = [tree(0x80000077, word=0), embedded(marker(0x550108E1, sid=LEAF)[0])]
    assert icadkit.read_saved_bodies(saved_embedded(records=other)).bodies == ()
