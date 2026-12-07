from typing import Any, Literal, TypedDict

from .models import ErrorCategory, Status, UnparsedReason

class InspectionError(Exception): ...

class RawHeader(TypedDict):
    byte_order: Literal["little", "big"]
    raw_version: bytes
    raw_name: bytes
    raw_mod: bytes

class RawRecord(TypedDict):
    tag: str
    byte_range: tuple[int, int]
    payload_range: tuple[int, int]

class RawUnparsedRange(TypedDict):
    byte_range: tuple[int, int]
    reason: UnparsedReason
    record_tag: str | None

class RawStatus(TypedDict):
    header: Status
    container: Status
    extraction: Status
    raw_geometry: Status
    brep: Status
    model: Status

class RawInspection(TypedDict):
    file_size: int
    bytes_read: int
    header: RawHeader
    leading_records: list[RawRecord]
    unparsed_ranges: list[RawUnparsedRange]
    status: RawStatus

def build_info() -> tuple[str, str, list[str]]: ...
def inspect_bytes(
    data: bytes, max_file_bytes: int, max_record_bytes: int
) -> RawInspection: ...
def inspect_path(
    path: str, max_file_bytes: int, max_record_bytes: int
) -> RawInspection: ...

class RawResource(TypedDict):
    resource_id: str
    kind: Literal["parasolid_x_b"]
    owner_range: tuple[int, int]
    storage_range: tuple[int, int]
    encoding: Literal["raw", "zlib"]
    declared_decoded_bytes: int
    owner_type: int
    layout_version: int
    source_id: int

class RawDiagnostic(TypedDict):
    category: ErrorCategory
    code: str
    byte_offset: int
    message: str

class RawAssociation(TypedDict):
    byte_range: tuple[int, int]
    entity_source_id: int
    resource_source_id: int
    frame: list[float]

class RawDocument(TypedDict):
    inspection: RawInspection
    source_sha256: str
    records: list[RawRecord]
    resources: list[RawResource]
    associations: list[RawAssociation]
    unparsed_ranges: list[RawUnparsedRange]
    diagnostics: list[RawDiagnostic]
    resource_index_status: Literal["complete", "partial"]

class RawExtraction(TypedDict):
    payload: bytes
    source_sha256: str
    resource_id: str
    container_range: tuple[int, int]
    decoded_range: tuple[int, int]
    payload_sha256: str
    encoding: Literal["raw", "zlib"]

class RawTrailerView(TypedDict):
    byte_range: tuple[int, int]
    raw_name: bytes
    block_count: int

class RawTrailerIndex(TypedDict):
    status: Status
    byte_range: tuple[int, int] | None
    revision: int | None
    views: list[RawTrailerView]
    blocks: list[tuple[tuple[int, int], tuple[int, int], int, int, int]]
    tables: list[tuple[tuple[int, int], tuple[int, int]]]
    opaque_ranges: list[tuple[int, int]]
    diagnostics: list[RawDiagnostic]

class RawTrailerSurface(TypedDict):
    kind: Literal["plane", "cylinder", "cone", "sphere", "torus"]
    point: list[float]
    axis: list[float] | None
    x_axis: list[float] | None
    radius: float | None
    half_angle_tangent: float | None
    major_radius: float | None
    minor_radius: float | None

class RawTrailerBlock(TypedDict):
    source_id: int
    payload: bytes
    payload_sha256: str
    raw_kind: int | None
    bounds: list[float] | None
    faces: list[tuple[int, int, list[float] | None, int, int, RawTrailerSurface | None]]
    edges: list[
        tuple[int, list[int], int, int, tuple[list[float], list[float], float] | None]
    ]
    status: Status
    diagnostics: list[RawDiagnostic]

class DocumentHandle:
    def read_views(self, policy: tuple[int, int]) -> RawViewIndex: ...
    def read_trailer(self, policy: tuple[int, int]) -> RawTrailerIndex: ...
    def read_trailer_block(
        self, block_start: int, policy: tuple[int, int]
    ) -> RawTrailerBlock: ...
    def read_parts(self, policy: tuple[int, int, int, int]) -> RawPartIndex: ...
    def read_component(self, start: int, end: int) -> RawNativeEntity: ...
    def read_embedded_component(self, start: int, end: int) -> RawNativeEntity: ...
    def read_geometry(
        self,
        resource_id: str,
        catalog: CatalogHandle | None,
        policy: tuple[int, int, int, int, int, int, int],
    ) -> GeometryHandle: ...
    def summary(self) -> RawDocument: ...
    def extract(self, resource_id: str) -> RawExtraction: ...
    def source_bytes(self, start: int, end: int) -> bytes: ...
    def container_bytes(self) -> bytes: ...
    def container_parts(self) -> RawContainer: ...

class RawContainer(TypedDict):
    byte_order: Literal["little", "big"]
    mod_record: bytes
    drw_word: bytes
    view_names: list[bytes]
    records: list[tuple[str, int, bytes]]
    tail: bytes
    diagnostics: list[RawDiagnostic]

def serialize_container(
    byte_order: str,
    mod_record: bytes,
    drw_word: bytes,
    view_names: list[bytes],
    records: list[tuple[str, int, bytes]],
    tail: bytes,
) -> bytes: ...

class RawViewEntry(TypedDict):
    byte_range: tuple[int, int]
    kind: Literal["entity", "part", "legacy_owner", "metadata"]
    tag: int | None
    owner_offset: int | None

class RawView(TypedDict):
    byte_range: tuple[int, int]
    header_range: tuple[int, int] | None
    raw_name: bytes
    kind: Literal["unknown", "3d_global", "2d_global", "2d_view", "registered_part"]
    raw_view_number: int | None
    entity_count: int | None
    raw_entity_words: int | None
    scale: float | None
    raw_scale_text: bytes
    extent: tuple[float, float, float, float] | None
    extent_kind: Literal["box", "empty", "unqualified"]
    entries: list[RawViewEntry]
    opaque_ranges: list[tuple[int, int]]
    diagnostics: list[RawDiagnostic]
    status: Status

class RawViewIndex(TypedDict):
    document_kind: Literal["unknown", "document", "registered_part"]
    profile_id: str | None
    views: list[RawView]
    diagnostics: list[RawDiagnostic]
    status: Status

class RawNativePrimitive(TypedDict):
    kind: Literal[
        "box",
        "cylinder",
        "sphere",
        "cone",
        "torus",
        "polygon_extrusion",
        "profile_extrusion",
        "revolution",
    ]
    frame: list[float]
    parameters: list[float]

class RawNativeEntity(TypedDict):
    byte_range: tuple[int, int]
    source_id: int | None
    raw_type: int | None
    kind: str | None
    layer: int | None
    color_index: int | None
    visible: bool | None
    is_mirror: bool | None
    appearance_status: Status
    geometry_status: Status
    primitive: RawNativePrimitive | None
    diagnostics: list[RawDiagnostic]

class RawPart(TypedDict):
    entities: list[RawNativeEntity]
    byte_range: tuple[int, int]
    view_offset: int
    source_id: int
    flags: int
    is_root: bool
    raw_name: bytes
    raw_comment: bytes
    placement_values: list[float]
    coordinate_values: list[float]
    frame_offset: int | None
    raw_reference_name: bytes
    extra_fields: list[tuple[tuple[int, int], bytes]]
    opaque_attributes: list[tuple[tuple[int, int], int, int, bytes]]
    materials: list[tuple[tuple[int, int], bytes, bytes, float]]
    parent_source_id: int
    first_child_source_id: int
    previous_source_id: int
    next_source_id: int

class RawPartProfile(TypedDict):
    profile_id: str
    byte_order: Literal["little", "big"]
    raw_version: bytes
    part_tag: int
    coordinate_convention: Literal["root_relative", "saved_global", "unqualified"]
    entity_policy: Literal[
        "standalone_owner", "saved_entities", "inventory_only", "opaque_entities"
    ]
    source_length_unit: Literal["mm"] | None
    saved_body_layout: (
        Literal[
            "v7_legacy_source_id",
            "v7l6_source_id",
            "v7_source_id",
            "v8_resource_association",
            "v8l1_saved_body",
            "big_source_id",
        ]
        | None
    )
    csg_layout: Literal["v7_postfix", "v7_leaf", "v8_embedded_leaf"] | None
    mirror_policy: Literal["stored_parity", "stored_frame"] | None
    view_byte_range: tuple[int, int]
    part_byte_range: tuple[int, int]

class RawPartView(TypedDict):
    byte_range: tuple[int, int]
    kind: Literal["3d_global", "unknown"]

class RawPartIndex(TypedDict):
    profile: RawPartProfile | None
    views: list[RawPartView]
    document_kind: Literal["unknown"]
    index_status: Status
    hierarchy_status: Status
    parts: list[RawPart]
    diagnostics: list[RawDiagnostic]
    opaque_ranges: list[tuple[tuple[int, int], str]]

def read_bytes(
    data: bytes, policy: tuple[int, int, int, int, int]
) -> DocumentHandle: ...
def read_path(path: str, policy: tuple[int, int, int, int, int]) -> DocumentHandle: ...

class GeometryError(Exception): ...

class CatalogHandle:
    def summary(self) -> tuple[str, str, str, int]: ...

def catalog_bytes(
    data: bytes,
    expected_id: str,
    expected_sha256: str | None,
    policy: tuple[int, int, int, int],
) -> CatalogHandle: ...
def catalog_path(
    path: str,
    expected_id: str,
    expected_sha256: str | None,
    policy: tuple[int, int, int, int],
) -> CatalogHandle: ...

class GeometryHandle:
    def summary(self) -> dict[str, Any]: ...
    def raw_summary(self) -> dict[str, Any]: ...
    def brep_summary(self) -> dict[str, Any]: ...
    def nodes(self, start: int, count: int) -> list[dict[str, Any]]: ...
    def node(self, index: int) -> dict[str, Any]: ...
    def fields(self, index: int, start: int, count: int) -> list[dict[str, Any]]: ...
    def field_values(
        self, index: int, field: int, start: int, count: int
    ) -> list[Any]: ...
    def user_fields(self, index: int, start: int, count: int) -> list[int | None]: ...
    def raw_bytes(self) -> bytes: ...
    def entities(
        self, collection: str, start: int, count: int
    ) -> list[dict[str, Any]]: ...
