"""Explicitly bound qualified saved bodies, independent of feature replay."""

from __future__ import annotations

import math
import struct
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .csg import CsgMesh, _leaf_owner, _leaf_tree, _owner_metadata, _subrecords
from .errors import (
    IcadError,
    InvalidFormatError,
    LimitExceededError,
    UnsupportedFormatError,
)
from .geometry import GeometryLimits, GeometryResult
from .models import ByteRange, Diagnostic, ResourceAssociation, Status
from .native import NativeAppearance
from .parts import PartIndex, PartLimits, _frame, _relative
from .schema import SchemaCatalog

if TYPE_CHECKING:
    from .document import Document


@dataclass(frozen=True)
class SavedBodyLimits:
    max_bodies: int = 256
    max_entities: int = 100_000
    max_subshapes: int = 20_000
    max_triangles: int = 250_000
    max_vertices: int = 500_000
    # Tolerant edges and vertices up to this bound convert and validate; the
    # 2026 production corpus converted 50 of its 54 bodies between 0.01 and
    # 0.5 mm, and none of the 9 bodies above 0.5 mm.
    max_source_tolerance_mm: float = 0.5

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            value = getattr(self, name)
            if name == "max_source_tolerance_mm":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value <= 0
                ):
                    raise ValueError(f"{name} must be positive and finite")
            elif (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 < value <= 2**31 - 1
            ):
                raise ValueError(f"{name} must be a positive bounded integer")


@dataclass(frozen=True)
class SavedBody:
    body_id: str
    owner_id: str
    source_id: int
    source_sha256: str
    resource_id: str | None
    byte_range: ByteRange
    resource_frame_range: ByteRange | None
    raw_resource_frame: bytes
    world_transform: tuple[tuple[float, ...], ...] | None
    appearance: NativeAppearance
    status: Status
    diagnostics: tuple[Diagnostic, ...]
    resource_source_id: int | None = None
    binding_kind: str | None = None
    frame_source: str | None = None


@dataclass(frozen=True)
class SavedBodyIndex:
    source_sha256: str
    bodies: tuple[SavedBody, ...]
    status: Status
    diagnostics: tuple[Diagnostic, ...]
    model_status: str = "partial"


@dataclass(frozen=True)
class SavedBodyMesh(CsgMesh):
    resource_id: str
    payload_sha256: str
    face_count: int
    representation_operations: tuple[str, ...]


def _error(
    code: str, message: str, offset: int | None = None
) -> UnsupportedFormatError:
    return UnsupportedFormatError(
        Diagnostic("unsupported", "saved." + code, offset, message)
    )


def _read_big_saved_bodies(
    doc: Document, parts: PartIndex, limits: SavedBodyLimits
) -> SavedBodyIndex:
    """Saved root bodies of the qualified big-endian documents.

    A 48-byte body marker owned by the root binds the one resource that
    carries its identifier, and the frame in that resource's header places the
    body relative to the root frame. Marker fields are bytes or values in the
    file's byte order; the layout is otherwise that of the V7 marker. Final
    markers and the single-leaf marker named by the owner's saved tree are
    bodies; component markers are operands of another body and are skipped.
    Bodies of other parts stay unsupported: their frames are not qualified.
    """
    roots = [p for p in parts.parts if p.is_root]
    root_frame = (
        _frame([float(v) for v in roots[0].placement.coordinate_values])  # type: ignore[arg-type]
        if len(roots) == 1
        and all(v is not None for v in roots[0].placement.coordinate_values)
        else None
    )
    if root_frame is None:
        return SavedBodyIndex(
            doc.source_sha256,
            (),
            "unsupported",
            (_error("frame", "Saved root frame is not rigid").diagnostic,),
        )
    resources: dict[int, list[str]] = {}
    for r in doc.resources:
        resources.setdefault(r.source_id, []).append(r.resource_id)
    by_id = {r.resource_id: r for r in doc.resources}
    # Single-token saved trees name the leaf body of their block.
    named: set[int] = set()
    for opaque in parts.opaque_ranges:
        if opaque.reason != "entity_metadata":
            continue
        block = doc.source_bytes(opaque.byte_range)
        at = 160
        for _ in range(struct.unpack_from(">I", block, 8)[0]):
            length = struct.unpack_from(">H", block, at)[0]
            if (
                block[at + 3] == 0x79
                and length >= 20
                and struct.unpack_from(">H", block, at + 8)[0] == 1
            ):
                named.add(struct.unpack_from(">I", block, at + 16)[0])
            at += length
    source_counts: Counter[int] = Counter()
    for part in parts.parts:
        for entity in part.entities:
            b = doc.source_bytes(entity.byte_range)
            if len(b) >= 20:
                source_counts[struct.unpack_from(">I", b, 16)[0]] += 1
    bodies: list[SavedBody] = []
    for part in parts.parts:
        for entity in part.entities:
            b = doc.source_bytes(entity.byte_range)
            if entity.raw_type != 85 or len(b) < 48:
                continue
            flags = b[12] | b[13] << 8 | b[14] << 16
            # Component markers (0x109xx) are not final results.
            if flags & 0x100:
                continue
            sid = struct.unpack_from(">I", b, 16)[0]
            resource_id = None
            frame_range = None
            raw_frame = b""
            world = None
            status: Status = "complete"
            diagnostics: tuple[Diagnostic, ...] = ()
            if len(bodies) >= limits.max_bodies:
                raise LimitExceededError(
                    Diagnostic(
                        "limit_exceeded",
                        "saved.limit_bodies",
                        entity.byte_range.start,
                        "Saved body count exceeds max_bodies",
                    )
                )
            try:
                if not part.is_root:
                    raise _error(
                        "owner", "Unqualified saved body owner", part.byte_range.start
                    )
                final = flags in (0x108C1, 0x10881, 0x108C0, 0x10880)
                leaf = flags in (0x108E1, 0x108A1) and sid in named
                if (
                    len(b) != 48
                    or struct.unpack_from(">I", b, 0)[0] != 48
                    or not any(b[4:8])
                    or any(b[8:12])
                    or not (final or leaf)
                    or sid & 0xF0000000 != 0x80000000
                    or any(b[20:24])
                    or b[24:28] != b"\x00\x18\x00\xfd"
                    or b[28:32] not in (bytes(4), b"\x00\x00\x00\x01")
                    or not any(b[32:36])
                    # Observed final-result states; as in the V7 marker these
                    # bytes establish neither body type nor a binding.
                    or b[44] != 0x04 | (flags & 0x40)
                    or b[45]
                    or b[46] not in (0x00, 0x80)
                    or b[47] not in (0, 1, 3, 4)
                ):
                    raise _error(
                        "result_layout",
                        "Unqualified saved final-body marker",
                        entity.byte_range.start,
                    )
                matches = resources.get(sid, [])
                if source_counts[sid] != 1 or len(matches) != 1:
                    raise _error(
                        "binding",
                        "Final body requires one unique source-ID match",
                        entity.byte_range.start,
                    )
                resource_id = matches[0]
                resource = by_id[resource_id]
                # Layout 2 up to V5L4, 3 in V6L1 and 4 in V6L2/V7L1: the
                # same fixed header with the frame at +32.
                if (resource.owner_type, resource.layout_version) not in (
                    (134, 2),
                    (134, 3),
                    (134, 4),
                ):
                    raise _error(
                        "resource_layout",
                        "Resource layout does not match the saved body profile",
                        resource.owner_range.start,
                    )
                frame_start = resource.owner_range.start + 32
                frame_range = ByteRange(frame_start, frame_start + 72)
                raw_frame = doc.source_bytes(frame_range)
                frame = _frame(list(struct.unpack(">9d", raw_frame)))
                if frame is None:
                    raise _error(
                        "frame", "Non-rigid saved resource frame", frame_range.start
                    )
                world = _relative(root_frame, frame)
                if world is None:
                    raise _error(
                        "frame", "Saved global frame overflow", frame_range.start
                    )
            except IcadError as exc:
                status = "unsupported"
                diagnostics = (exc.diagnostic,)
            bodies.append(
                SavedBody(
                    entity.entity_id,
                    part.part_id,
                    sid,
                    doc.source_sha256,
                    resource_id,
                    entity.byte_range,
                    frame_range,
                    raw_frame,
                    world,
                    # The palette bytes of a big-endian marker are not qualified.
                    NativeAppearance(
                        None,
                        bool(flags & 0x40),
                        None,
                        "unsupported",
                        entity.byte_range,
                        b,
                    ),
                    status,
                    diagnostics,
                    sid if resource_id is not None else None,
                    "native_source_id" if resource_id is not None else None,
                    "root_relative_resource" if world is not None else None,
                )
            )
    return SavedBodyIndex(
        doc.source_sha256,
        tuple(bodies),
        "complete" if all(b.status == "complete" for b in bodies) else "partial",
        (),
    )


def _read_saved_bodies(
    doc: Document, parts: PartIndex, limits: SavedBodyLimits
) -> SavedBodyIndex:
    profile = parts.profile
    v7 = profile is not None and profile.saved_body_layout in (
        "v7_legacy_source_id",
        "v7l6_source_id",
        "v7_source_id",
    )
    if (
        profile is None
        or profile.saved_body_layout
        not in (
            "v7_legacy_source_id",
            "v7l6_source_id",
            "v7_source_id",
            "v8_resource_association",
            "v8l1_saved_body",
            "big_source_id",
        )
        or parts.status.index != "complete"
        or parts.source_length_unit != "mm"
        or parts.status.hierarchy not in ("complete", "partial")
        or doc.resource_index_status != "complete"
    ):
        return SavedBodyIndex(
            doc.source_sha256,
            (),
            "unsupported",
            (
                _error(
                    "profile",
                    "Saved bodies require complete qualified indexes "
                    "and qualified units",
                ).diagnostic,
            ),
        )
    if profile.saved_body_layout == "big_source_id":
        return _read_big_saved_bodies(doc, parts, limits)
    root = next(p for p in parts.parts if p.is_root)
    root_frame = _frame(list(struct.unpack("<9d", root.placement.raw_coordinate_bytes)))
    if root_frame is None:
        return SavedBodyIndex(
            doc.source_sha256,
            (),
            "unsupported",
            (_error("frame", "Saved root frame is not rigid").diagnostic,),
        )
    source_counts: Counter[int] = Counter()
    owners = {p.part_id: p for p in parts.parts}

    def qualified_owner(owner_id: str) -> bool:
        seen: set[str] = set()
        while owner_id not in seen:
            seen.add(owner_id)
            owner = owners.get(owner_id)
            if (
                owner is None
                or owner.is_external
                or (owner.is_mirror and profile.mirror_policy != "stored_parity")
                or owner.placement.world_transform is None
            ):
                return False
            if owner.is_root:
                return True
            if owner.parent_id is None:
                return False
            owner_id = owner.parent_id
        return False

    for part in parts.parts:
        for entity in part.entities:
            b = doc.source_bytes(entity.byte_range)
            if len(b) >= 20:
                source_counts[struct.unpack_from("<I", b, 16)[0]] += 1
    resources: dict[int, list[str]] = {}
    for r in doc.resources:
        resources.setdefault(r.source_id, []).append(r.resource_id)
    by_id = {r.resource_id: r for r in doc.resources}
    # V8 files name each entity's resource in a saved association record. The
    # word at marker +32 is not that reference: copies keep it while resource
    # numbers are reassigned, so it must never select a resource.
    associations: dict[int, list[ResourceAssociation]] = {}
    for association in doc.resource_associations:
        associations.setdefault(association.entity_source_id, []).append(association)
    # A saved B-Rep can also be the single leaf of its owner's saved tree: the
    # marker then carries the component bit without the explicit-result bit
    # (0x108e1/0x108a1). V7L2-V7L5 list that marker behind the metadata block
    # whose tree names it; V8 files save it inside the block, with its
    # identifier in the third word. Both bind and place like a final marker.
    leaf_layout = profile.saved_body_layout in (
        "v7_legacy_source_id",
        "v8_resource_association",
    )
    metadata = _owner_metadata(parts) if leaf_layout else {}
    headers = (0xC9500088, 0xC9510088, 0xC9580088)
    # (owner, body identifier, record range, record bytes with the identifier
    # in the fifth word, listed appearance, single-leaf marker)
    candidates: list[tuple[Any, str, ByteRange, bytes, NativeAppearance, bool]] = []
    for part in parts.parts:
        named: set[int] = set()
        blocks = metadata.get(part.part_id, [])
        # A V8 owner that lists a possible result of a leaf keeps its leaves
        # unread: the listed record, not the leaf, may be the saved body.
        leaves_only = v7 or not blocks or _leaf_owner(doc, part, blocks)
        for meta in blocks:
            block = doc.source_bytes(meta)
            try:
                _, records = _subrecords(block, meta.start, headers)
            except IcadError:
                continue
            tree = _leaf_tree(block, records, "v7_leaf" if v7 else "v8_embedded_leaf")
            if tree is None:
                continue
            if v7:
                named.add(tree[0])
                continue
            if not leaves_only:
                continue
            holders = [
                (pos, length)
                for tag, pos, length in records
                if tag == 0x7C
                and struct.unpack_from("<I", block, pos + 12)[0] == tree[0]
            ]
            if len(holders) != 1:
                continue
            pos, length = holders[0]
            inner = block[pos + 16 : pos + length]
            if (
                len(inner) < 48
                or inner[15] != 85
                or struct.unpack_from("<I", block, pos + 4)[0]
                or struct.unpack_from("<I", block, pos + 8)[0] != length - 8
                or struct.unpack_from("<I", inner, 16)[0]
            ):
                continue
            listed = bytearray(inner)
            listed[16:20] = inner[8:12]
            listed[8:12] = bytes(4)
            span = ByteRange(meta.start + pos + 16, meta.start + pos + length)
            source_counts[struct.unpack_from("<I", listed, 16)[0]] += 1
            candidates.append(
                (
                    part,
                    f"entity:{span.start:x}",
                    span,
                    bytes(listed),
                    NativeAppearance(None, None, None, "unsupported", span, b""),
                    True,
                )
            )
        for entity in part.entities:
            b = doc.source_bytes(entity.byte_range)
            # Component markers (0x109e1/0x109a1) are not final results.
            if (
                entity.raw_type != 85
                or len(b) < 48
                or struct.unpack_from("<I", b, 12)[0] & 0xFFFFFF in (0x109E1, 0x109A1)
            ):
                continue
            leaf = (
                v7
                and leaf_layout
                and struct.unpack_from("<I", b, 12)[0] & 0xFFFFFF in (0x108E1, 0x108A1)
                and struct.unpack_from("<I", b, 16)[0] in named
            )
            candidates.append(
                (part, entity.entity_id, entity.byte_range, b, entity.appearance, leaf)
            )
    bodies: list[SavedBody] = []
    for part, body_id, body_range, b, listed_appearance, leaf in candidates:
        words = struct.unpack("<12I", b[:48])
        sid = words[4]
        resource_id = None
        frame_range = None
        raw_frame = b""
        world = None
        resource_source_id = None
        binding_kind = None
        frame_source = None
        appearance = listed_appearance
        status: Status = "complete"
        diagnostics: tuple[Diagnostic, ...] = ()
        if len(bodies) >= limits.max_bodies:
            raise LimitExceededError(
                Diagnostic(
                    "limit_exceeded",
                    "saved.limit_bodies",
                    body_range.start,
                    "Saved body count exceeds max_bodies",
                )
            )
        try:
            if not qualified_owner(part.part_id):
                raise _error(
                    "owner", "Unqualified saved body owner", part.byte_range.start
                )
            if (
                len(b) != (48 if v7 else 152)
                or words[0] != len(b)
                or not words[1]
                or words[2]
                or (
                    words[3] not in (0x550108C1, 0x55010881)
                    and not (leaf and words[3] in (0x550108E1, 0x550108A1))
                    # The 0xc0 state (bit 0 clear) and its hidden form 0x80
                    # are observed on V8 extended owners, on 352-byte V8L4
                    # purchased parts whose only bodies carry it and on the
                    # V8L3 resaves of V1-V3 documents, whose markers carry it
                    # in the original file; binding and conversion qualify
                    # those bodies like the 0xc1 state. Earlier V8 profiles
                    # keep the state unqualified on 352-byte parts.
                    and not (
                        not v7
                        and (
                            part.byte_range.length == 704
                            or profile.profile_id
                            in ("icad-v8l3-parts-r3", "icad-v8l4-parts-r3")
                        )
                        and words[3] in (0x550108C0, 0x55010880)
                    )
                )
                or sid & 0xF0000000 != 0x80000000
                or words[5]
                or words[6] != (0xFD000018 if v7 else 0xFD000080)
                # Both states occur on final solids. Keep their meaning
                # opaque; neither state establishes binding.
                or words[7] not in (0, 0x01000000)
                or not words[8]
                or words[9]
                # Observed final-result states; these bits do not establish
                # body type, appearance or a resource association by themselves.
                or words[11]
                not in (
                    0x01800004 | (words[3] & 0x40),
                    0x01000004 | (words[3] & 0x40),
                    0x03800004 | (words[3] & 0x40),
                    0x03000004 | (words[3] & 0x40),
                    0x04800004 | (words[3] & 0x40),
                    0x04000004 | (words[3] & 0x40),
                )
            ):
                raise _error(
                    "result_layout",
                    "Unqualified saved final-body marker",
                    body_range.start,
                )
            # Repeated occurrences may share one resource number, while
            # their native IDs and frames remain independent. Resource
            # enumeration order never supplies ownership.
            legacy_template = profile.saved_body_layout == "v8l1_saved_body" and any(
                by_id[r].owner_type == 134 for r in resources.get(sid, [])
            )
            link = None
            if v7 or legacy_template:
                resource_source_id = sid
            else:
                links = associations.get(sid, [])
                if source_counts[sid] != 1 or len(links) != 1:
                    raise _error(
                        "binding",
                        "Final body requires one unique resource association",
                        body_range.start,
                    )
                link = links[0]
                resource_source_id = link.resource_source_id
            matches = resources.get(resource_source_id, [])
            if source_counts[sid] != 1 or len(matches) != 1:
                raise _error(
                    "binding",
                    "Final body requires one unique source-ID match",
                    body_range.start,
                )
            resource_id = matches[0]
            resource = by_id[resource_id]
            expected_layout = (
                (134, 4)
                if profile.saved_body_layout
                in ("v7_legacy_source_id", "v7l6_source_id")
                else (134, 5)
                if v7 or legacy_template
                else (135, 6)
            )
            if (resource.owner_type, resource.layout_version) != expected_layout:
                raise _error(
                    "resource_layout",
                    "Resource layout does not match the saved body profile",
                    resource.owner_range.start,
                )
            frame_start = (
                resource.owner_range.start + 32 if v7 else body_range.start + 48
            )
            frame_range = ByteRange(frame_start, frame_start + 72)
            raw_frame = doc.source_bytes(frame_range)
            frame = _frame(list(struct.unpack("<9d", raw_frame)))
            if frame is None:
                raise _error(
                    "frame", "Non-rigid saved resource frame", frame_range.start
                )
            if link is not None and raw_frame != doc.source_bytes(
                ByteRange(link.byte_range.start + 24, link.byte_range.end)
            ):
                # The association repeats the marker frame. A difference
                # is unobserved; neither frame is chosen over the other.
                raise _error(
                    "association_frame",
                    "Marker and association frames differ",
                    link.byte_range.start + 24,
                )
            if legacy_template:
                # Original V8L1 parametric templates use native IDs for
                # layout 134/5. Only the observed root-owned template
                # with an identity root and identical marker/resource
                # frames is qualified. Do not choose between conflicting frames.
                identity = _frame([0, 0, 0, 0, 0, 1, 1, 0, 0])
                resource_frame = doc.source_bytes(
                    ByteRange(
                        resource.owner_range.start + 32,
                        resource.owner_range.start + 104,
                    )
                )
                if (
                    not part.is_root
                    or part.byte_range.length != 704
                    or root_frame != identity
                    or resource_frame != raw_frame
                    or resources.get(words[8])
                ):
                    raise _error(
                        "legacy_template",
                        "Unqualified V8L1 source-ID template",
                        body_range.start,
                    )
            world = (
                _relative(root_frame, frame)
                if profile.coordinate_convention == "root_relative"
                else frame
            )
            if world is None:
                raise _error("frame", "Saved global frame overflow", frame_range.start)
            binding_kind = (
                "native_source_id" if v7 or legacy_template else "resource_association"
            )
            frame_source = (
                "root_relative_resource"
                if v7
                else "root_relative_native"
                if profile.coordinate_convention == "root_relative"
                else "native_global"
            )
            color = (b[41] & 15) | (b[40] & 16)
            appearance = NativeAppearance(
                color or None,
                bool(words[3] & 0x40),
                words[1],
                "complete" if color else "unsupported",
                body_range,
                b,
            )
        except IcadError as exc:
            status = "unsupported"
            diagnostics = (exc.diagnostic,)
        bodies.append(
            SavedBody(
                body_id,
                part.part_id,
                sid,
                doc.source_sha256,
                resource_id,
                body_range,
                frame_range,
                raw_frame,
                world,
                appearance,
                status,
                diagnostics,
                resource_source_id,
                binding_kind,
                frame_source,
            )
        )
    return SavedBodyIndex(
        doc.source_sha256,
        tuple(bodies),
        "complete" if all(b.status == "complete" for b in bodies) else "partial",
        (),
    )


def read_saved_bodies(
    document: Document,
    *,
    part_limits: PartLimits | None = None,
    limits: SavedBodyLimits | None = None,
) -> SavedBodyIndex:
    """Index explicit final markers and unique resources without converting geometry."""
    from .document import Document

    if not isinstance(document, Document):
        raise TypeError("document must be an icadkit.Document")
    limits = SavedBodyLimits() if limits is None else limits
    if not isinstance(limits, SavedBodyLimits):
        raise TypeError("limits must be SavedBodyLimits")
    return _read_saved_bodies(document, document.read_parts(limits=part_limits), limits)


def _qualified_geometry(
    document: Document,
    body: SavedBody,
    schema: SchemaCatalog | None,
    geometry_limits: GeometryLimits | None,
    limits: SavedBodyLimits,
) -> GeometryResult:
    """The complete, diagnostic-free B-Rep of a qualified saved body."""
    if body.source_sha256 != document.source_sha256:
        raise InvalidFormatError(
            Diagnostic(
                "invalid",
                "saved.source_mismatch",
                None,
                "Saved body belongs to another document",
            )
        )
    if (
        body.status != "complete"
        or body.resource_id is None
        or body.world_transform is None
    ):
        raise _error("incomplete", "Cannot evaluate an unqualified saved body")
    geometry = document.read_geometry(
        body.resource_id, schema=schema, limits=geometry_limits
    )
    geometry.require_complete("brep").require_complete("topology")
    if geometry.diagnostics:
        raise _error(
            "geometry_diagnostics", "Saved resource has unresolved geometry diagnostics"
        )
    assert geometry.brep is not None and geometry.source is not None
    if sum(geometry.brep.counts.values()) > limits.max_entities:
        raise LimitExceededError(
            Diagnostic(
                "limit_exceeded",
                "saved.limit_entities",
                None,
                "Saved B-Rep exceeds max_entities",
            )
        )
    return geometry


def evaluate_saved_body(
    document: Document,
    body: SavedBody,
    *,
    schema: SchemaCatalog | None = None,
    geometry_limits: GeometryLimits | None = None,
    limits: SavedBodyLimits | None = None,
    linear_deflection_mm: float = 0.05,
) -> SavedBodyMesh:
    """Convert a saved final solid from resource metres to placed native mm.

    Catalog selection is explicit. Limits bound input/output complexity, not
    native-kernel memory or execution time. Feature history is not evaluated.
    """
    from .document import Document

    if not isinstance(document, Document) or not isinstance(body, SavedBody):
        raise TypeError("document/body must be Document/SavedBody")
    limits = SavedBodyLimits() if limits is None else limits
    if not isinstance(limits, SavedBodyLimits):
        raise TypeError("limits must be SavedBodyLimits")
    if (
        isinstance(linear_deflection_mm, bool)
        or not isinstance(linear_deflection_mm, (int, float))
        or not math.isfinite(linear_deflection_mm)
        or linear_deflection_mm <= 0
    ):
        raise ValueError("linear_deflection_mm must be positive and finite")
    geometry = _qualified_geometry(document, body, schema, geometry_limits, limits)
    assert geometry.brep is not None and geometry.source is not None
    from ._saved_occt import convert

    return convert(
        geometry.brep,
        body,
        geometry.source.payload_sha256,
        limits,
        linear_deflection_mm,
    )
