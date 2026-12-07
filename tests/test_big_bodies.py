"""Big-endian roots and their saved bodies: a V3 document root, a V5 owner
record and a V6L1/V6L2/V7L1 root part. Authored records, not iCAD exports."""

import struct

import pytest
from drawing_fixtures import big_part, drawing
from fixture_builders import document_factory, resource_factory
from preview_fixtures import box_payload

import icadkit

BODY, RECORD = 0x80000009, 0x80000002
V3L8, V5L4, V6L1, V7L1 = (
    b"\0\x03\0\x08",
    b"\0\x05\0\x04",
    b"\0\x06\0\x01",
    b"\0\x07\0\x01",
)


def owner(*, tag=0x60000002, position=(100, 200, 300), count=1):
    """A V5 owner record: name, comment and one frame."""
    size = 204 if tag == 0x60000001 else 244
    b = bytearray(size)
    struct.pack_into(">3I", b, 0, tag, size - 4, count)
    b[12:52] = "旧版の本体".encode("cp932").ljust(40, b" ")
    b[52:100] = b"comment".ljust(48, b" ")
    struct.pack_into(">9d", b, 132, *position, 0, 0, 1, 1, 0, 0)
    return bytes(b)


def block(records, *, tag=0x21000000, state=0x50):
    """A metadata block: 16-bit record lengths and the tag in the fourth byte."""
    b = bytearray(160)
    body = b"".join(records)
    struct.pack_into(">4I", b, 0, tag, 156 + len(body), len(records), 0)
    b[16:20] = bytes([0x00, 0x88, state, 0xC9])
    struct.pack_into(">I", b, 152, 0xC0000001)
    return bytes(b) + body


def tree(*tokens, size=80):
    b = bytearray(size)
    struct.pack_into(">HBB", b, 0, size, 0, 0x79)
    struct.pack_into(">H", b, 8, len(tokens))
    struct.pack_into(f">{len(tokens)}I", b, 16, *tokens)
    return bytes(b)


def envelope():
    b = bytearray(80)
    struct.pack_into(">HBB", b, 0, 80, 0, 0x81)
    struct.pack_into(">2I", b, 4, 0, 1)
    return bytes(b)


def marker(sid=BODY, *, state=0xC1, kind=0x08, last=0x01):
    """A 48-byte body marker: values in file order, flags and states as bytes."""
    b = bytearray(48)
    struct.pack_into(">I", b, 0, 48)
    b[4] = 1
    b[12:16] = bytes([state, kind, 0x01, 0x55])
    struct.pack_into(">I", b, 16, sid)
    b[24:28] = b"\x00\x18\x00\xfd"
    b[28:32] = b"\x00\x00\x00\x01"
    struct.pack_into(">I", b, 32, 238)
    b[40:44] = b"\x11\x02\x01\x02"
    b[44:48] = bytes([0x04 | (state & 0x40), 0x00, 0x80, last])
    return bytes(b)


def result_record(sid=RECORD):
    b = bytearray(40)
    struct.pack_into(">I", b, 0, 40)
    b[4] = 1
    b[12:16] = b"\xc1\x24\x01\x56"
    struct.pack_into(">I", b, 16, sid)
    b[24:28] = b"\x00\x10\x00\xfd"
    b[28:32] = b"\x00\x00\x00\x01"
    return bytes(b)


def big_resource(sid=BODY, *, version=2, origin=(10, 20, 30), bad_frame=False):
    data, _ = resource_factory()(
        box_payload(embedded=True),
        version=version,
        order="big",
        source_id=sid,
        count=0,
    )
    b = bytearray(data)
    struct.pack_into(">9d", b, 32, *origin, 0, 0, 1, 2 if bad_frame else 1, 0, 0)
    return bytes(b)


def document(stream, *, version=V5L4, resources=None):
    """A big-endian document: one 3D view and the given resources."""
    plain = drawing(name=b"3DGLOBAL", stream=stream, version=version, extension=132)
    size = int.from_bytes(plain[500:504], "big") * 4
    data = bytearray(
        document_factory()(
            [big_resource()] if resources is None else resources,
            order="big",
            view_payload=plain[504 : 496 + size - 4],
            tail=b"",
        )
    )
    data[12:16] = version
    return icadkit.read(bytes(data))


LIST = (0x30010000).to_bytes(4, "big")


def v5(*, records=None, entities=None, **kwargs):
    if records is None:
        records = [tree(BODY), envelope()]
    if entities is None:
        entities = [marker(state=0xE1), result_record()]
    return document(owner() + block(records) + LIST + b"".join(entities), **kwargs)


def one(doc):
    (body,) = icadkit.read_saved_bodies(doc).bodies
    return body


@pytest.mark.parametrize("tag", [0x60000001, 0x60000002])
@pytest.mark.parametrize("version", [b"\0\x05\0\x01", b"\0\x05\0\x02", V5L4])
def test_v5_owner_record_is_the_root_with_its_frame(tag, version):
    doc = document(
        owner(tag=tag) + block([tree(BODY), envelope()]) + LIST + marker(state=0xE1),
        version=version,
    )
    index = doc.read_parts()
    (root,) = index.parts
    assert index.status.index == index.status.hierarchy == "complete"
    assert index.source_length_unit == "mm"
    assert index.profile.byte_order == "big" and index.profile.part_tag == tag
    assert index.profile.saved_body_layout == "big_source_id"
    assert index.profile.entity_policy == "inventory_only"
    assert root.is_root and root.name == "旧版の本体"
    # The root frame is the document frame; its stored frame is retained.
    assert [row[3] for row in root.placement.world_transform[:3]] == [0, 0, 0]
    assert root.placement.coordinate_values[:3] == (100, 200, 300)
    assert root.placement.coordinate_byte_range.start == root.byte_range.start + 132
    assert root.placement.raw_bytes == b""
    assert len(root.entities) == 1 and root.entities[0].primitive is None
    assert [d.code for d in index.diagnostics] == ["parts.inventory_profile"]


def test_v5_leaf_marker_binds_its_resource_relative_to_the_root():
    doc = v5()
    body = one(doc)
    assert body.status == "complete" and body.source_id == BODY
    assert body.resource_id == doc.resources[0].resource_id
    assert body.binding_kind == "native_source_id"
    assert body.frame_source == "root_relative_resource"
    assert body.resource_frame_range.start == doc.resources[0].owner_range.start + 32
    assert [row[3] for row in body.world_transform[:3]] == [-90, -180, -270]
    # Visibility is a marker bit; the palette bytes are not qualified.
    assert body.appearance.visible and body.appearance.color_index is None
    assert body.appearance.status == "unsupported"


def test_v5_saved_body_converts_in_millimetres():
    pytest.importorskip("OCP")
    pytest.importorskip("parasolid_kit")
    shape = icadkit.read_part_shapes(v5(), frame="world").shapes[0]
    assert shape.status == "complete" and [b.source for b in shape.bodies] == ["saved"]
    assert shape.bodies[0].solid_count == 1 and shape.volume_mm3 > 0
    part = icadkit.read_part_shapes(v5(), frame="part").shapes[0]
    assert part.centroid_mm == pytest.approx(shape.centroid_mm)


@pytest.mark.parametrize("state", [0xC1, 0x81, 0xC0, 0x80])
@pytest.mark.parametrize("last", [0, 1, 3, 4])
def test_final_marker_states_bind_without_a_tree(state, last):
    doc = v5(records=[envelope()], entities=[marker(state=state, last=last)])
    assert one(doc).status == "complete"


@pytest.mark.parametrize(
    "kwargs,code",
    [
        ({"records": [envelope()]}, "saved.result_layout"),
        ({"records": [tree(0x80000077), envelope()]}, "saved.result_layout"),
        ({"records": [tree(BODY, RECORD, 1), envelope()]}, "saved.result_layout"),
        ({"entities": [marker(state=0xE1, last=2)]}, "saved.result_layout"),
        ({"entities": [marker(state=0xE1, kind=0x18)]}, "saved.result_layout"),
        ({"resources": []}, "saved.binding"),
        ({"resources": [big_resource(), big_resource()]}, "saved.binding"),
        ({"entities": [marker(state=0xE1)] * 2}, "saved.binding"),
        ({"resources": [big_resource(version=5)]}, "saved.resource_layout"),
        ({"resources": [big_resource(bad_frame=True)]}, "saved.frame"),
    ],
)
def test_unqualified_marker_or_binding_is_reported_without_a_body(kwargs, code):
    bodies = icadkit.read_saved_bodies(v5(**kwargs)).bodies
    assert bodies and all(b.status == "unsupported" for b in bodies)
    assert all(b.diagnostics[0].code == code for b in bodies)
    assert all(b.world_transform is None for b in bodies)


def test_component_markers_are_operands_not_bodies():
    doc = v5(entities=[marker(state=0xE1, kind=0x09), marker(0x8000000A, kind=0x09)])
    assert icadkit.read_saved_bodies(doc).bodies == ()


@pytest.mark.parametrize(
    "version", [b"\0\x03\0\x04", b"\0\x03\0\x05", V3L8, b"\0\x03\0\x09"]
)
def test_v3_document_is_its_own_root_in_document_coordinates(version):
    stream = (
        block([envelope(), tree(BODY)], tag=0x20000000, state=0x51)
        + LIST
        + marker(state=0xC0, last=0)
        + result_record()
    )
    doc = document(stream, version=version)
    index = doc.read_parts()
    (root,) = index.parts
    assert index.status.index == "complete" and index.source_length_unit == "mm"
    assert root.is_root and root.name == "合成試験"
    assert index.profile.part_tag == 0
    assert root.byte_range == index.profile.part_byte_range
    assert root.byte_range.length == 8
    # No stored frame: both ranges are empty and the frame is the identity.
    assert root.placement.raw_bytes == b"" == root.placement.raw_coordinate_bytes
    assert root.placement.coordinate_values == (0, 0, 0, 0, 0, 1, 1, 0, 0)
    assert len(root.entities) == 2
    body = one(doc)
    assert body.status == "complete" and body.owner_id == root.part_id
    assert [row[3] for row in body.world_transform[:3]] == [10, 20, 30]


@pytest.mark.parametrize("version,layout", [(V6L1, 3), (b"\0\x06\0\x02", 4), (V7L1, 4)])
def test_root_part_bodies_bind_and_child_part_bodies_stay_unsupported(version, layout):
    stream = (
        big_part(child=0xA0000002)
        + block([envelope(), tree(BODY, 0x80000003, 1)])
        + LIST
        + marker()
        + big_part(0xA0000002, root=False, parent=0xE0000001)
        + LIST
        + marker(0x8000000B)
    )
    doc = document(
        stream,
        version=version,
        resources=[
            big_resource(version=layout),
            big_resource(0x8000000B, version=layout),
        ],
    )
    index = doc.read_parts()
    assert index.status.index == "complete" and len(index.parts) == 2
    assert index.parts[1].placement.world_transform is None
    root_body, child_body = icadkit.read_saved_bodies(doc).bodies
    assert root_body.status == "complete"
    # big_part stores the root frame at (13, -7, 5).
    assert [row[3] for row in root_body.world_transform[:3]] == [-3, 27, 25]
    assert child_body.status == "unsupported"
    assert child_body.diagnostics[0].code == "saved.owner"


def test_unqualified_metadata_or_owner_keeps_the_index_partial():
    bad = bytearray(block([envelope(), tree(BODY)]))
    bad[160 + 3] = 0x70  # an unknown record tag
    doc = document(owner() + bytes(bad) + LIST + marker(state=0xE1))
    index = doc.read_parts()
    assert index.status.index == "partial"
    assert "parts.legacy_metadata" in [d.code for d in index.diagnostics]
    saved = icadkit.read_saved_bodies(doc)
    assert saved.status == "unsupported" and not saved.bodies
    assert saved.diagnostics[0].code == "saved.profile"
    # A second owner record and an owner record of another layout stop the index.
    for stream in (
        owner() + owner() + LIST + marker(),
        owner(count=2) + LIST + marker(),
        owner()[:240] + LIST + marker(),
    ):
        partial = document(stream).read_parts()
        assert partial.status.index != "complete"
    # A V3 document has no owner record to accept.
    assert document(
        owner() + LIST + marker(), version=V3L8
    ).read_parts().status.index != ("complete")


@pytest.mark.parametrize("version", [b"\0\x01\0\x09", b"\0\x03\0\x03", b"\0\x03\0\x07"])
def test_other_big_endian_versions_remain_unqualified(version):
    doc = document(LIST + marker(state=0xC0, last=0), version=version)
    index = doc.read_parts()
    assert index.profile is None and not index.parts
    assert [d.code for d in index.diagnostics] == ["parts.profile"]
    assert icadkit.read_saved_bodies(doc).status == "unsupported"
