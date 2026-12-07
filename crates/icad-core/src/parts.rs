//! Bounded V7L2 through V7L7 and V8L1 through V8L4 part records.

use std::collections::{BTreeMap, BTreeSet};

use crate::{ByteOrder, ByteRange, Diagnostic, Document, ErrorKind, InspectError, Status};

#[derive(Debug, Clone, Copy)]
pub struct PartLimits {
    pub max_parts: usize,
    pub max_entities: usize,
    pub max_depth: usize,
    pub max_property_bytes: usize,
}

impl Default for PartLimits {
    fn default() -> Self {
        Self {
            max_parts: 100_000,
            max_entities: 500_000,
            max_depth: 256,
            max_property_bytes: 1_048_576,
        }
    }
}

#[derive(Debug, Clone)]
pub struct PartRecord {
    pub byte_range: ByteRange,
    pub view_offset: u64,
    pub source_id: u32,
    pub flags: u32,
    pub is_root: bool,
    pub raw_name: Vec<u8>,
    pub raw_comment: Vec<u8>,
    /// Nine stored doubles; no assumption about local/world coordinates.
    pub placement_values: [f64; 9],
    /// Stored part frame; qualified profiles normalize by inverse(saved root frame).
    pub coordinate_values: [f64; 9],
    pub raw_reference_name: Vec<u8>,
    pub extra_fields: Vec<PartTextRecord>,
    pub opaque_attributes: Vec<PartAttributeRecord>,
    pub entities: Vec<crate::NativeEntityRecord>,
    /// Materials of the metadata blocks that follow this part record, one per
    /// saved body; see [`PartMaterialRecord`].
    pub materials: Vec<PartMaterialRecord>,
    pub parent_source_id: u32,
    pub first_child_source_id: u32,
    pub previous_source_id: u32,
    pub next_source_id: u32,
    /// Offset of the nine frame doubles inside the record: 180 in a part
    /// record, 132 in a V5 owner record, None for a document root that has no
    /// record of its own (its frame is the identity).
    pub frame_offset: Option<u32>,
}

/// A saved material subrecord (tag `0x7a`, 216 bytes) of the metadata block
/// that follows its owner's part record: CP932 name, material identifier
/// and specific gravity. Text is retained undecoded.
#[derive(Debug, Clone)]
pub struct PartMaterialRecord {
    pub byte_range: ByteRange,
    pub raw_name: Vec<u8>,
    pub raw_material_id: Vec<u8>,
    pub specific_gravity: f64,
}

#[derive(Debug, Clone)]
pub struct PartTextRecord {
    pub byte_range: ByteRange,
    pub raw_value: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct PartAttributeRecord {
    pub byte_range: ByteRange,
    pub source_id: u32,
    pub subtype: u32,
    pub raw_bytes: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct PartOpaqueRange {
    pub byte_range: ByteRange,
    pub reason: &'static str,
}

#[derive(Debug, Clone)]
pub struct PartIndex {
    pub parts: Vec<PartRecord>,
    pub opaque_ranges: Vec<PartOpaqueRange>,
    pub diagnostics: Vec<Diagnostic>,
    pub index_status: Status,
    pub hierarchy_status: Status,
    /// A profile is emitted only after matching a view header and part layout.
    /// Its policies do not override per-owner diagnostics or completeness.
    pub profile: Option<PartProfileInfo>,
    pub views: Vec<PartViewRecord>,
}

#[derive(Debug, Clone)]
pub struct PartViewRecord {
    pub byte_range: ByteRange,
    pub kind: &'static str,
}

#[derive(Debug, Clone)]
pub struct PartProfileInfo {
    pub profile_id: &'static str,
    pub byte_order: ByteOrder,
    pub raw_version: [u8; 4],
    pub part_tag: u32,
    pub coordinate_convention: &'static str,
    pub entity_policy: &'static str,
    pub source_length_unit: Option<&'static str>,
    pub saved_body_layout: Option<&'static str>,
    pub csg_layout: Option<&'static str>,
    pub mirror_policy: Option<&'static str>,
    pub view_byte_range: ByteRange,
    pub part_byte_range: ByteRange,
}

fn word(bytes: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]])
}

/// Collect the material subrecords of one qualified metadata block. The
/// block's framing was validated by `metadata_layout`; every subrecord with
/// tag `0x7a` and the observed 216-byte length is a material of the part
/// whose record precedes the block. Other tags and lengths stay opaque.
fn collect_materials(part: &mut PartRecord, block: &[u8], base: u64) {
    let count = word(block, 8) as usize;
    let mut at = 160;
    for _ in 0..count {
        if block.len() - at < 4 {
            break;
        }
        let tag = word(block, at);
        let length = (tag & 0x00ff_ffff) as usize;
        if length < 4 || length > block.len() - at {
            break;
        }
        if tag >> 24 == 0x7a && length == 216 {
            let sub = &block[at..at + length];
            part.materials.push(PartMaterialRecord {
                byte_range: ByteRange {
                    start: base + at as u64,
                    end: base + (at + length) as u64,
                },
                raw_name: sub[16..96].to_vec(),
                raw_material_id: sub[96..136].to_vec(),
                specific_gravity: f64::from_le_bytes(std::array::from_fn(|i| sub[136 + i])),
            });
        }
        at += length;
    }
}

/// Big-endian versions whose 3D view and saved root bodies are qualified.
/// V6L1, V6L2 and V7L1 save `61000001` part records; V5L1–V5L4 save one owner
/// record; the V3 documents save no owner and are their own root.
fn big_profile_id(raw_version: [u8; 4]) -> Option<&'static str> {
    match raw_version {
        [0, 3, 0, 4] => Some("icad-v3l4-big-parts-r1"),
        [0, 3, 0, 5] => Some("icad-v3l5-big-parts-r1"),
        [0, 3, 0, 8] => Some("icad-v3l8-big-parts-r1"),
        [0, 3, 0, 9] => Some("icad-v3l9-big-parts-r1"),
        [0, 5, 0, 1] => Some("icad-v5l1-big-parts-r1"),
        [0, 5, 0, 2] => Some("icad-v5l2-big-parts-r1"),
        [0, 5, 0, 3] => Some("icad-v5l3-big-parts-r1"),
        [0, 5, 0, 4] => Some("icad-v5l4-big-parts-r1"),
        [0, 6, 0, 1] => Some("icad-v6l1-big-parts-r1"),
        [0, 6, 0, 2] => Some("icad-v6l2-big-parts-r1"),
        [0, 7, 0, 1] => Some("icad-v7l1-big-parts-r1"),
        _ => None,
    }
}

const IDENTITY_FRAME: [f64; 9] = [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0];

/// Identifier of a root that stores none: a V3 document root and a V5 owner
/// record. It has the root prefix and no stored record uses it; zero would
/// read as "no parent" in the hierarchy links.
const UNSTORED_ROOT_ID: u32 = 0xe000_0000;

/// The framing of one big-endian metadata block: the fixed header and its
/// counted, length-framed records. Lengths are 16-bit, in the file's byte
/// order, and the record tag is the fourth byte in either byte order. The
/// records must consume the block exactly; their contents stay opaque.
fn big_metadata_layout(b: &[u8]) -> bool {
    let u = |i: usize| u32::from_be_bytes([b[i], b[i + 1], b[i + 2], b[i + 3]]);
    if b.len() < 164
        || !matches!(u(0), 0x20000000 | 0x21000000)
        || u(4) as usize + 4 != b.len()
        || u(12) != 0
        || b[16] != 0
        || b[17] != 0x88
        || !matches!(b[18], 0x00 | 0x50 | 0x51 | 0x58)
        || b[19] != 0xc9
    {
        return false;
    }
    let count = u(8) as usize;
    if count == 0 || count > (b.len() - 160) / 4 {
        return false;
    }
    let mut at = 160;
    for _ in 0..count {
        if b.len() - at < 4 {
            return false;
        }
        let length = u16::from_be_bytes([b[at], b[at + 1]]) as usize;
        if length < 4
            || !length.is_multiple_of(4)
            || length > b.len() - at
            || b[at + 2] != 0
            || !matches!(b[at + 3], 0x79..=0x7c | 0x81)
        {
            return false;
        }
        at += length;
    }
    at == b.len()
}

fn limit(at: u64, code: &'static str, message: &str) -> InspectError {
    InspectError::format(ErrorKind::LimitExceeded, code, at, message)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum PartProfile {
    V7L2,
    V7L3,
    V7L4,
    V7L5,
    V7L6,
    V7L7,
    V8L1,
    V8L2,
    V8L3,
    V8L4,
}

impl PartProfile {
    fn describe(
        self,
        raw_version: [u8; 4],
        view_byte_range: ByteRange,
        part_byte_range: ByteRange,
    ) -> PartProfileInfo {
        let (profile_id, coordinate_convention, entity_policy, unit, saved, csg) = match self {
            Self::V7L2 => (
                "icad-v7l2-parts-r1",
                "root_relative",
                "opaque_entities",
                Some("mm"),
                Some("v7_legacy_source_id"),
                Some("v7_leaf"),
            ),
            Self::V7L3 => (
                "icad-v7l3-parts-r1",
                "root_relative",
                "opaque_entities",
                Some("mm"),
                Some("v7_legacy_source_id"),
                Some("v7_leaf"),
            ),
            Self::V7L4 => (
                "icad-v7l4-parts-r1",
                "root_relative",
                "opaque_entities",
                Some("mm"),
                Some("v7_legacy_source_id"),
                Some("v7_leaf"),
            ),
            Self::V7L5 => (
                "icad-v7l5-parts-r1",
                "root_relative",
                "opaque_entities",
                Some("mm"),
                Some("v7_legacy_source_id"),
                Some("v7_leaf"),
            ),
            Self::V7L6 => (
                "icad-v7l6-parts-r2",
                "root_relative",
                "standalone_owner",
                Some("mm"),
                Some("v7l6_source_id"),
                None,
            ),
            Self::V7L7 => (
                "icad-v7l7-parts-r2",
                "root_relative",
                "standalone_owner",
                Some("mm"),
                Some("v7_source_id"),
                Some("v7_postfix"),
            ),
            Self::V8L1 => (
                "icad-v8l1-parts-r3",
                "root_relative",
                "standalone_owner",
                Some("mm"),
                Some("v8l1_saved_body"),
                None,
            ),
            Self::V8L2 => (
                "icad-v8l2-parts-r3",
                "root_relative",
                "standalone_owner",
                Some("mm"),
                Some("v8_resource_association"),
                Some("v8_embedded_leaf"),
            ),
            Self::V8L3 => (
                "icad-v8l3-parts-r3",
                "root_relative",
                "saved_entities",
                Some("mm"),
                Some("v8_resource_association"),
                Some("v8_embedded_leaf"),
            ),
            Self::V8L4 => (
                "icad-v8l4-parts-r3",
                "root_relative",
                "saved_entities",
                Some("mm"),
                Some("v8_resource_association"),
                Some("v8_embedded_leaf"),
            ),
        };
        PartProfileInfo {
            profile_id,
            byte_order: ByteOrder::Little,
            raw_version,
            part_tag: self.part_tag(),
            coordinate_convention,
            entity_policy,
            source_length_unit: unit,
            saved_body_layout: saved,
            csg_layout: csg,
            // V7L2–V7L5 mirrored occurrences keep the same stored frame, but
            // their signed orientation, descendants and saved bodies are not
            // qualified: only the rigid frame is exposed.
            mirror_policy: if self.mirrors() {
                Some("stored_parity")
            } else {
                Some("stored_frame")
            },
            view_byte_range,
            part_byte_range,
        }
    }

    fn from_header(order: ByteOrder, version: [u8; 4]) -> Option<Self> {
        if order != ByteOrder::Little {
            return None;
        }
        match version {
            [0, 7, 0, 2] => Some(Self::V7L2),
            [0, 7, 0, 3] => Some(Self::V7L3),
            [0, 7, 0, 4] => Some(Self::V7L4),
            [0, 7, 0, 5] => Some(Self::V7L5),
            [0, 7, 0, 6] => Some(Self::V7L6),
            [0, 7, 0, 7] => Some(Self::V7L7),
            [0, 8, 0, 1] => Some(Self::V8L1),
            [0, 8, 0, 2] => Some(Self::V8L2),
            [0, 8, 0, 3] => Some(Self::V8L3),
            [0, 8, 0, 4] => Some(Self::V8L4),
            _ => None,
        }
    }

    fn part_tag(self) -> u32 {
        match self {
            Self::V7L2 | Self::V7L3 | Self::V7L4 | Self::V7L5 => 0x61000001,
            Self::V7L6 | Self::V7L7 => 0x61000002,
            Self::V8L1 | Self::V8L2 | Self::V8L3 => 0x61000003,
            Self::V8L4 => 0x61000004,
        }
    }

    fn mirrors(self) -> bool {
        matches!(
            self,
            Self::V7L6 | Self::V7L7 | Self::V8L1 | Self::V8L2 | Self::V8L3 | Self::V8L4
        )
    }

    fn legacy_v7(self) -> bool {
        matches!(
            self,
            Self::V7L2 | Self::V7L3 | Self::V7L4 | Self::V7L5 | Self::V7L6
        )
    }

    fn v8(self) -> bool {
        matches!(self, Self::V8L1 | Self::V8L2 | Self::V8L3 | Self::V8L4)
    }

    fn metadata_layout(self, bytes: &[u8]) -> bool {
        // Qualified profiles use a fixed header followed by counted,
        // length-framed records. Validate every boundary without interpreting
        // the payload or searching it for entity signatures.
        if bytes.len() < 164
            || word(bytes, 12) != 0
            || !matches!(word(bytes, 16), 0xc9500088 | 0xc9510088 | 0xc9580088)
        {
            return false;
        }
        let count = word(bytes, 8) as usize;
        if count == 0 || count > (bytes.len() - 160) / 4 {
            return false;
        }
        let mut at = 160;
        for _ in 0..count {
            if bytes.len() - at < 4 {
                return false;
            }
            let tag = word(bytes, at);
            let length = (tag & 0x00ffffff) as usize;
            if length < 4 || !length.is_multiple_of(4) || length > bytes.len() - at {
                return false;
            }
            // Old V7 metadata has an additional fixed-size envelope. Its
            // payload stays opaque; only its framing has been qualified.
            let legacy_envelope = self.legacy_v7()
                && tag == 0x81000050
                && word(bytes, at + 4) == 0
                && word(bytes, at + 8) == 1;
            if !matches!(tag >> 24, 0x79..=0x7c) && !legacy_envelope {
                return false;
            }
            at += length;
        }
        at == bytes.len()
    }
}

/// Validate an attribute record made of length-framed fragments and return
/// the first fragment's subtype. The declared fragment count must match and
/// the fragments must consume the record exactly; nothing is searched for.
fn attribute_fragments(record: &[u8], profile: PartProfile) -> Option<u32> {
    if record.len() < 32 {
        return None;
    }
    let flags = word(record, 12);
    let mirror_bit = if profile.mirrors() { 0x1000 } else { 0 };
    if flags >> 24 != 0xcf
        || word(record, 4) != 1
        || word(record, 8) != 0
        || word(record, 16) & 0xf0000000 != 0x80000000
        || word(record, 20) != 0
        || (flags & 0xffff) & !(0x40 | mirror_bit) != 0x0081
    {
        return None;
    }
    let declared = ((flags >> 16) & 0xff) as usize;
    let mut cursor = 24;
    let mut found = 0;
    while cursor < record.len() {
        if record.len() - cursor < 8 {
            return None;
        }
        let tag = word(record, cursor);
        let size = (tag & 0x00ffffff) as usize;
        if tag >> 24 != 0xfd || size < 8 || !size.is_multiple_of(4) || size > record.len() - cursor
        {
            return None;
        }
        found += 1;
        cursor += size;
    }
    (found == declared && found > 0).then(|| word(record, 28))
}

impl PartIndex {
    fn issue(&mut self, kind: ErrorKind, code: &'static str, at: u64, message: &str) {
        self.diagnostics.push(Diagnostic {
            kind,
            code,
            byte_offset: at,
            message: message.to_owned(),
        });
    }

    fn opaque(&mut self, start: u64, end: u64, reason: &'static str) {
        if start < end {
            self.opaque_ranges.push(PartOpaqueRange {
                byte_range: ByteRange { start, end },
                reason,
            });
        }
    }

    fn hierarchy(&mut self, limits: PartLimits) -> Result<(), InspectError> {
        let mut by_id = BTreeMap::new();
        let mut problem = None;
        for (i, p) in self.parts.iter().enumerate() {
            if by_id.insert((p.view_offset, p.source_id), i).is_some() {
                problem = Some((
                    p.byte_range.start + 16,
                    "parts.duplicate_id",
                    "duplicate part source ID",
                ));
                break;
            }
        }
        if problem.is_none() {
            let mut linked = BTreeSet::new();
            let mut roots = 0;
            for p in &self.parts {
                if p.is_root {
                    roots += 1;
                }
                if (p.is_root
                    && (p.parent_source_id != 0
                        || p.previous_source_id != 0
                        || p.next_source_id != 0))
                    || (!p.is_root
                        && (p.parent_source_id == 0
                            || !by_id.contains_key(&(p.view_offset, p.parent_source_id))))
                {
                    problem = Some((
                        p.byte_range.start + 260,
                        "parts.parent",
                        "missing or inconsistent parent reference",
                    ));
                    break;
                }
                let mut child = p.first_child_source_id;
                let mut previous = 0;
                while child != 0 {
                    let key = (p.view_offset, child);
                    let Some(&i) = by_id.get(&key) else {
                        problem = Some((
                            p.byte_range.start + 264,
                            "parts.child",
                            "missing child reference",
                        ));
                        break;
                    };
                    let c = &self.parts[i];
                    if !linked.insert(key)
                        || c.is_root
                        || c.parent_source_id != p.source_id
                        || c.previous_source_id != previous
                    {
                        problem = Some((
                            c.byte_range.start + 260,
                            "parts.child_chain",
                            "inconsistent or cyclic child/sibling chain",
                        ));
                        break;
                    }
                    previous = child;
                    child = c.next_source_id;
                }
                if problem.is_some() {
                    break;
                }
            }
            if problem.is_none() && (roots != 1 || linked.len() + roots != self.parts.len()) {
                problem = Some((
                    0,
                    "parts.roots",
                    "expected one root and a child link for every non-root part",
                ));
            }
            // Memoized parent depths bound both cycles and deep inputs without recursion.
            if problem.is_none() {
                let mut depths = vec![None; self.parts.len()];
                for start in 0..self.parts.len() {
                    let mut path = Vec::new();
                    let mut seen = BTreeSet::new();
                    let mut i = start;
                    let depth = loop {
                        if let Some(depth) = depths[i] {
                            break depth;
                        }
                        if !seen.insert(i) {
                            problem = Some((
                                self.parts[i].byte_range.start,
                                "parts.cycle",
                                "cyclic parent references",
                            ));
                            break 0;
                        }
                        if path.len() >= limits.max_depth {
                            return Err(limit(
                                self.parts[i].byte_range.start,
                                "limit.part_depth",
                                "part hierarchy exceeds max_depth",
                            ));
                        }
                        path.push(i);
                        let p = &self.parts[i];
                        if p.is_root {
                            break 0;
                        }
                        let Some(&parent) = by_id.get(&(p.view_offset, p.parent_source_id)) else {
                            break 0;
                        };
                        i = parent;
                    };
                    if problem.is_some() {
                        break;
                    }
                    let mut depth = depth;
                    for i in path.into_iter().rev() {
                        depth += 1;
                        if depth > limits.max_depth {
                            return Err(limit(
                                self.parts[i].byte_range.start,
                                "limit.part_depth",
                                "part hierarchy exceeds max_depth",
                            ));
                        }
                        depths[i] = Some(depth);
                    }
                }
            }
        }
        if let Some((at, code, message)) = problem {
            self.issue(ErrorKind::Invalid, code, at, message);
            self.hierarchy_status = Status::Invalid;
        } else {
            self.hierarchy_status = self.index_status;
        }
        Ok(())
    }
}

impl Document {
    /// Read observed little-endian V7L2–V7L7/V8L1–V8L4 3DGLOBAL part records.
    /// Unknown entities stop the view; their bytes are never scanned for parts.
    pub fn read_parts(&self, limits: PartLimits) -> Result<PartIndex, InspectError> {
        if limits.max_parts == 0
            || limits.max_entities == 0
            || limits.max_depth == 0
            || limits.max_property_bytes == 0
        {
            return Err(limit(0, "limit.invalid", "part limits must be positive"));
        }
        let mut result = PartIndex {
            parts: Vec::new(),
            opaque_ranges: Vec::new(),
            diagnostics: Vec::new(),
            index_status: Status::Unsupported,
            hierarchy_status: Status::Unsupported,
            profile: None,
            views: self
                .records()
                .iter()
                .filter(|r| r.tag == "V/W")
                .map(|r| PartViewRecord {
                    byte_range: r.byte_range,
                    kind: "unknown",
                })
                .collect(),
        };
        let h = &self.inspection().header;
        if h.byte_order == ByteOrder::Big && big_profile_id(h.raw_version).is_some() {
            return self.read_big_parts(result, limits);
        }
        let Some(profile) = PartProfile::from_header(h.byte_order, h.raw_version) else {
            result.issue(
                ErrorKind::Unsupported,
                "parts.profile",
                12,
                "part records require an observed little-endian V7L2 through V7L7 or V8L1 through V8L4 profile",
            );
            for r in self.records().iter().filter(|r| r.tag == "V/W") {
                result.opaque(
                    r.payload_range.start,
                    r.payload_range.end,
                    "unsupported_view",
                );
            }
            return Ok(result);
        };
        let mut views = 0;
        let mut entities = 0;
        for (view_index, view) in self.records().iter().filter(|r| r.tag == "V/W").enumerate() {
            let bytes = self.source_bytes(view.byte_range)?;
            let base = view.byte_range.start;
            if bytes.len() < 804 || bytes.get(564..572) != Some(b"3DGLOBAL") {
                result.opaque(
                    view.payload_range.start,
                    view.payload_range.end,
                    "unsupported_view",
                );
                continue;
            }
            views += 1;
            if views > 1 {
                if result.index_status != Status::Invalid {
                    result.index_status = Status::Partial;
                }
                result.issue(
                    ErrorKind::Unsupported,
                    "parts.multiple_views",
                    base,
                    "multiple 3DGLOBAL views are not qualified",
                );
                result.opaque(base + 8, view.payload_range.end, "unsupported_view");
                continue;
            }
            // These markers anchor the fixed view header, rather than a signature search.
            if word(bytes, 16) != 132
                || word(bytes, 20) != 60
                || word(bytes, 28) != 0xff12
                || word(bytes, 44) != 0x02000110
                || word(bytes, 556) != 0x00800011
            {
                result.issue(
                    ErrorKind::Unsupported,
                    "parts.view_layout",
                    base,
                    "unqualified 3D view header",
                );
                result.opaque(base + 8, view.payload_range.end, "unsupported_view");
                continue;
            }
            result.index_status = Status::Complete;
            result.views[view_index].kind = "3d_global";
            result.opaque(base + 8, base + 796, "view_metadata");
            let mut at = 796;
            let mut in_entities = false;
            let mut parametric_owner = false;
            let end = bytes.len() - 4;
            loop {
                if at + 4 > end {
                    result.index_status = Status::Invalid;
                    result.issue(
                        ErrorKind::Invalid,
                        "parts.missing_end",
                        base + at as u64,
                        "missing view entity terminator",
                    );
                    break;
                }
                let tag = word(bytes, at);
                // The observed template preamble is a counted metadata record,
                // not a part or a geometry entity. Its single nested record
                // ends exactly where the real root part begins.
                if tag == 0x20000000 && at == 796 && (profile.legacy_v7() || profile.v8()) {
                    if end - at < 240
                        || word(bytes, at + 4) != 236
                        || word(bytes, at + 8) != 1
                        || word(bytes, at + 12) != 0
                        || word(bytes, at + 16) != 0xc9000088
                        || bytes.get(at + 80..at + 104) != Some(b"#-PARAMETRIC-CONDITION-#")
                        || word(bytes, at + 160) != 0x81000050
                    {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.parametric_preamble",
                            base + at as u64,
                            "unqualified parametric preamble; subsequent bytes remain opaque",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    if limits.max_entities.saturating_sub(entities) < 2 {
                        return Err(limit(
                            base + at as u64,
                            "limit.part_entities",
                            "view entity count exceeds max_entities",
                        ));
                    }
                    entities += 2;
                    result.opaque(
                        base + at as u64,
                        base + at as u64 + 240,
                        "parametric_preamble",
                    );
                    at += 240;
                    continue;
                }
                if tag == 0xfe000000 {
                    if at + 4 != end {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.after_end",
                            base + at as u64 + 4,
                            "bytes after view entity terminator",
                        );
                        result.opaque(base + at as u64 + 4, base + end as u64, "unparsed_entities");
                    }
                    break;
                }
                if matches!(tag, 0x61000001..=0x61000004) && tag != profile.part_tag() {
                    result.index_status = if result.parts.is_empty() {
                        Status::Unsupported
                    } else {
                        Status::Partial
                    };
                    result.issue(
                        ErrorKind::Unsupported,
                        "parts.record_profile",
                        base + at as u64,
                        "part record tag does not match the saved native profile",
                    );
                    result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                    break;
                }
                // Metadata has its own framing, outside the length-prefixed
                // entity group. Never scan its payload for part signatures.
                if tag == 0x21000000 && !in_entities && !result.parts.is_empty() {
                    if end - at < 20 {
                        result.index_status = Status::Invalid;
                        result.issue(
                            ErrorKind::Invalid,
                            "parts.metadata_length",
                            base + at as u64,
                            "truncated metadata header",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    let length = word(bytes, at + 4);
                    if length < 16 || !length.is_multiple_of(4) || length as usize > end - at - 4 {
                        result.index_status = Status::Invalid;
                        result.issue(
                            ErrorKind::Invalid,
                            "parts.metadata_length",
                            base + at as u64 + 4,
                            "invalid metadata byte length",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    let next = at + length as usize + 4;
                    if !profile.metadata_layout(&bytes[at..next]) {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.metadata_layout",
                            base + at as u64,
                            "unqualified metadata layout; subsequent bytes remain opaque",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    let metadata_entities = word(bytes, at + 8) as usize + 1;
                    if metadata_entities > limits.max_entities.saturating_sub(entities) {
                        return Err(limit(
                            base + at as u64,
                            "limit.part_entities",
                            "view entity count exceeds max_entities",
                        ));
                    }
                    entities += metadata_entities;
                    result.opaque(base + at as u64, base + next as u64, "entity_metadata");
                    if let Some(part) = result.parts.last_mut() {
                        collect_materials(part, &bytes[at..next], base + at as u64);
                    }
                    at = next;
                    continue;
                }
                // A list marker is followed by length-prefixed entities. Only the
                // first entity has this marker; subsequent entities begin with
                // their own byte length, not another marker.
                if tag == 0x30010000 && !in_entities && !result.parts.is_empty() {
                    if end - at >= 8
                        && matches!(word(bytes, at + 4), 0xfe000000 | 0x61000001..=0x61000004)
                    {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.empty_entity_group",
                            base + at as u64,
                            "Empty native entity group is not qualified",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    in_entities = true;
                    at += 4;
                    continue;
                }
                if entities >= limits.max_entities {
                    return Err(limit(
                        base + at as u64,
                        "limit.part_entities",
                        "view entity count exceeds max_entities",
                    ));
                }
                entities += 1;
                if tag != profile.part_tag() && !in_entities {
                    result.index_status = Status::Partial;
                    result.issue(
                        ErrorKind::Unsupported,
                        "parts.entity",
                        base + at as u64,
                        "unknown view entity; subsequent bytes remain opaque",
                    );
                    result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                    break;
                }
                if at + 8 > end {
                    result.index_status = Status::Invalid;
                    result.issue(
                        ErrorKind::Invalid,
                        "parts.truncated",
                        base + at as u64,
                        "truncated entity header",
                    );
                    result.opaque(base + at as u64, base + end as u64, "invalid_entity");
                    break;
                }
                let is_part = tag == profile.part_tag();
                let prefix = if is_part { 4 } else { 0 };
                let length = word(bytes, at + prefix) as usize;
                if length < 4 || !length.is_multiple_of(4) || length > end - at - prefix {
                    result.index_status = Status::Invalid;
                    result.issue(
                        ErrorKind::Invalid,
                        "parts.length",
                        base + (at + prefix) as u64,
                        "invalid entity byte length",
                    );
                    result.opaque(base + at as u64, base + end as u64, "invalid_entity");
                    break;
                }
                let next = at + length + prefix;
                if is_part {
                    in_entities = false;
                    // V8L4 external occurrences (flags 0x50) append a 564-byte
                    // extension behind a 0x101 marker: counted UTF-16 attribute
                    // strings and resource links. It is retained as opaque bytes.
                    let v8l4_external_extension = profile == PartProfile::V8L4
                        && length == 916
                        && word(bytes, at + 8) == 0x50
                        && word(bytes, at + 360) == 0x101;
                    let extended_part = ((length == 700 && profile.v8())
                        || (matches!(profile, PartProfile::V8L1 | PartProfile::V8L2)
                            && length == 22364)
                        || v8l4_external_extension)
                        && word(bytes, at + 12) == 1
                        && word(bytes, at + 356) as usize == length - 352
                        && (word(bytes, at + 360) == 1 || v8l4_external_extension)
                        // V8L4 also saves 2 in the third word of the 700-byte owner.
                        && (word(bytes, at + 364) == 1
                            || (profile == PartProfile::V8L4
                                && length == 700
                                && word(bytes, at + 364) == 2));
                    if length != 352 && !extended_part {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.record_layout",
                            base + at as u64,
                            "unqualified part record length",
                        );
                        result.opaque(base + at as u64, base + end as u64, "unparsed_entities");
                        break;
                    }
                    if extended_part {
                        if length - 352 > limits.max_property_bytes {
                            return Err(limit(
                                base + at as u64 + 356,
                                "limit.part_property_bytes",
                                "part metadata extension exceeds max_property_bytes",
                            ));
                        }
                        result.opaque(
                            base + at as u64 + 356,
                            base + next as u64,
                            "part_metadata_extension",
                        );
                    }
                    parametric_owner = extended_part
                        && length == 700
                        && matches!(
                            profile,
                            PartProfile::V8L1
                                | PartProfile::V8L2
                                | PartProfile::V8L3
                                | PartProfile::V8L4
                        );
                    if result.parts.len() >= limits.max_parts {
                        return Err(limit(
                            base + at as u64,
                            "limit.parts",
                            "part count exceeds max_parts",
                        ));
                    }
                    let flags = word(bytes, at + 8);
                    let source_id = word(bytes, at + 16);
                    // Saving a model used as an external reference can change
                    // its root source ID from E... to A.... Root flags and the
                    // parent/child graph, not the ID prefix alone, identify it.
                    let is_root =
                        flags == 64 && matches!(source_id & 0xf0000000, 0xe0000000 | 0xa0000000);
                    // V7L5 assemblies save their child parts in the V7L2–V7L4
                    // records; the hierarchy check below validates every link.
                    if !is_root
                        && (!matches!(flags, 0 | 8 | 0x50 | 0x58)
                            || source_id & 0xf0000000 != 0xa0000000)
                    {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.kind",
                            base + at as u64,
                            "part kind is outside the qualified internal/external layouts",
                        );
                    }
                    let mut values = [0.0; 9];
                    let mut coordinates = [0.0; 9];
                    for (i, v) in values.iter_mut().enumerate() {
                        let p = at + 108 + i * 8;
                        let mut raw = [0; 8];
                        raw.copy_from_slice(&bytes[p..p + 8]);
                        *v = f64::from_le_bytes(raw);
                        raw.copy_from_slice(&bytes[p + 72..p + 80]);
                        coordinates[i] = f64::from_le_bytes(raw);
                    }
                    let part_range = ByteRange {
                        start: base + at as u64,
                        end: base + next as u64,
                    };
                    if result.profile.is_none() {
                        result.profile =
                            Some(profile.describe(h.raw_version, view.byte_range, part_range));
                    }
                    result.parts.push(PartRecord {
                        byte_range: ByteRange {
                            start: base + at as u64,
                            end: base + next as u64,
                        },
                        view_offset: base,
                        source_id,
                        flags,
                        is_root,
                        raw_name: bytes[at + 20..at + 60].to_vec(),
                        raw_comment: bytes[at + 60..at + 108].to_vec(),
                        placement_values: values,
                        coordinate_values: coordinates,
                        raw_reference_name: bytes[at + 276..at + 316].to_vec(),
                        extra_fields: Vec::new(),
                        opaque_attributes: Vec::new(),
                        entities: Vec::new(),
                        materials: Vec::new(),
                        parent_source_id: word(bytes, at + 260),
                        first_child_source_id: word(bytes, at + 264),
                        previous_source_id: word(bytes, at + 268),
                        next_source_id: word(bytes, at + 272),
                        frame_offset: Some(180),
                    });
                    for (start, stop) in [(12, 16), (252, 260), (316, 356)] {
                        result.opaque(
                            base + (at + start) as u64,
                            base + (at + stop) as u64,
                            "part_metadata",
                        );
                    }
                    if !matches!(flags, 0x50 | 0x58) {
                        result.opaque(
                            base + at as u64 + 276,
                            base + at as u64 + 316,
                            "part_metadata",
                        );
                    }
                } else if length >= 24
                    && (word(bytes, at + 12) == 0xcf010081
                        || (profile.mirrors() && word(bytes, at + 12) == 0xcf011081))
                {
                    // The second word is 1 in every V7L7–V8L3 record; V8L4 user
                    // attribute text (the same `User_*,"value"` list) saves 230, and
                    // a V8L4 record of subtype 0xb0000000 in one fragment saves 15.
                    if length >= 32
                        && (word(bytes, at + 4) == 1
                            || (profile == PartProfile::V8L4
                                && (word(bytes, at + 4) == 230
                                    || (word(bytes, at + 4) == 15
                                        && word(bytes, at + 28) == 0xb0000000))))
                        && word(bytes, at + 8) == 0
                        && word(bytes, at + 20) == 0
                        && word(bytes, at + 24) & 0xff000000 == 0xfd000000
                        && (word(bytes, at + 24) & 0x00ffffff) as usize == length - 24
                    {
                        if length - 32 > limits.max_property_bytes {
                            return Err(limit(
                                base + at as u64,
                                "limit.part_property_bytes",
                                "part property exceeds max_property_bytes",
                            ));
                        }
                        let subtype = word(bytes, at + 28);
                        if subtype == 0x10000000 {
                            if let Some(part) = result.parts.last_mut() {
                                part.extra_fields.push(PartTextRecord {
                                    byte_range: ByteRange {
                                        start: base + at as u64 + 32,
                                        end: base + next as u64,
                                    },
                                    raw_value: bytes[at + 32..next].to_vec(),
                                });
                            }
                            result.opaque(
                                base + at as u64,
                                base + at as u64 + 32,
                                "attribute_metadata",
                            );
                        } else if length >= 36
                            && word(bytes, at + 16) & 0xf0000000 == 0x80000000
                            && match (subtype, length) {
                                (0x02000000, 408 | 472 | 616)
                                | (0x03000000 | 0x04000000, 56)
                                | (0x06000000, 48) => bytes[at + 32] == 1,
                                // The leading byte is 1, 2 or 3 in the same 88 bytes.
                                (0x19000000, 88) => matches!(bytes[at + 32], 1..=3),
                                // A counted list: the leading byte counts 56-byte
                                // entries behind the 40-byte head (one and two observed).
                                (0x1a000000, 96) => bytes[at + 32] == 1,
                                (0x1a000000, 152) => bytes[at + 32] == 2,
                                // The V8L4 payload that other records split into two
                                // fragments; its length varies and is framed above.
                                (0xb0000000, _) => {
                                    profile == PartProfile::V8L4 && word(bytes, at + 4) == 15
                                }
                                _ => false,
                            }
                        {
                            // Qualified framing only. Do not interpret binary attributes
                            // as text or claim their material/BOM/constraint semantics.
                            if let Some(part) = result.parts.last_mut() {
                                part.opaque_attributes.push(PartAttributeRecord {
                                    byte_range: ByteRange {
                                        start: base + at as u64,
                                        end: base + next as u64,
                                    },
                                    source_id: word(bytes, at + 16),
                                    subtype,
                                    raw_bytes: bytes[at..next].to_vec(),
                                });
                            }
                            result.opaque(
                                base + at as u64,
                                base + next as u64,
                                "attribute_payload",
                            );
                        } else {
                            result.issue(
                                ErrorKind::Unsupported,
                                "parts.attribute_layout",
                                base + at as u64,
                                "unqualified extended part information layout",
                            );
                            result.index_status = Status::Partial;
                            result.opaque(
                                base + at as u64,
                                base + next as u64,
                                "unknown_attribute",
                            );
                        }
                    } else {
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.attribute_layout",
                            base + at as u64,
                            "unqualified extended part information layout",
                        );
                        result.index_status = Status::Partial;
                        result.opaque(base + at as u64, base + next as u64, "unknown_attribute");
                    }
                } else if let Some(subtype) = attribute_fragments(&bytes[at..next], profile) {
                    // Other attribute records: several length-framed fragments,
                    // or the saved visibility bit. Framing and ownership are
                    // qualified; no fragment is interpreted, including text.
                    if length - 24 > limits.max_property_bytes {
                        return Err(limit(
                            base + at as u64,
                            "limit.part_property_bytes",
                            "part property exceeds max_property_bytes",
                        ));
                    }
                    if let Some(part) = result.parts.last_mut() {
                        part.opaque_attributes.push(PartAttributeRecord {
                            byte_range: ByteRange {
                                start: base + at as u64,
                                end: base + next as u64,
                            },
                            source_id: word(bytes, at + 16),
                            subtype,
                            raw_bytes: bytes[at..next].to_vec(),
                        });
                    }
                    result.opaque(base + at as u64, base + next as u64, "attribute_payload");
                } else {
                    if let Some(part) = result.parts.last_mut() {
                        let range = ByteRange {
                            start: base + at as u64,
                            end: base + next as u64,
                        };
                        part.entities.push(if parametric_owner {
                            crate::native::read_parametric_entity(&bytes[at..next], range)
                        } else if matches!(profile, PartProfile::V8L3 | PartProfile::V8L4) {
                            crate::native::read_entity(&bytes[at..next], range)
                        } else if profile == PartProfile::V7L7 {
                            crate::native::read_opaque_entity(&bytes[at..next], range)
                        } else if profile.legacy_v7() {
                            crate::native::read_legacy_entity(&bytes[at..next], range)
                        } else {
                            crate::native::read_unqualified_owner_entity(&bytes[at..next], range)
                        });
                    }
                    result.opaque(base + at as u64, base + next as u64, "geometry_entity");
                }
                at = next;
            }
        }
        if views == 0 {
            result.issue(
                ErrorKind::Unsupported,
                "parts.no_3d_view",
                0,
                "no qualified 3DGLOBAL view",
            );
        }
        if !result.parts.is_empty() {
            result.hierarchy(limits)?;
        } else {
            if result.index_status == Status::Complete {
                result.index_status = Status::Invalid;
                result.issue(
                    ErrorKind::Invalid,
                    "parts.no_root",
                    0,
                    "qualified 3D view has no document root part",
                );
            }
            result.hierarchy_status = result.index_status;
        }
        // Older CSG operands can have primitive-shaped records. Only promote a
        // complete owner's list when every entity has a qualified standalone
        // layout. An unknown sibling, external owner, or unparsed tail
        // keeps the entire owner's list opaque, never a guessed final shape.
        if matches!(
            profile,
            PartProfile::V7L6 | PartProfile::V7L7 | PartProfile::V8L1 | PartProfile::V8L2
        ) && result.index_status == Status::Complete
            && result.hierarchy_status == Status::Complete
        {
            for part in &mut result.parts {
                if !matches!(part.flags, 0 | 8 | 64) {
                    continue;
                }
                let candidates = part
                    .entities
                    .iter()
                    .map(|e| {
                        self.source_bytes(e.byte_range)
                            .map(|bytes| crate::native::read_entity(bytes, e.byte_range))
                    })
                    .collect::<Result<Vec<_>, _>>()?;
                if candidates
                    .iter()
                    .all(|e| e.source_id.is_some() && e.is_mirror.is_some())
                {
                    part.entities = candidates;
                }
            }
        }
        Ok(result)
    }

    fn read_big_parts(
        &self,
        mut result: PartIndex,
        limits: PartLimits,
    ) -> Result<PartIndex, InspectError> {
        let index = self.read_views(crate::ViewLimits {
            max_views: limits.max_entities,
            max_records: limits.max_parts.saturating_add(limits.max_entities),
        })?;
        let header = &self.inspection().header;
        let mut entities = 0usize;
        let mut qualified_views = 0;
        for (vi, view) in index.views.iter().enumerate() {
            if view.kind != "3d_global" {
                result.opaque(
                    view.byte_range.start + 8,
                    view.byte_range.end - 4,
                    "unsupported_view",
                );
                continue;
            }
            qualified_views += 1;
            if qualified_views > 1 {
                result.index_status = Status::Partial;
                result.issue(
                    ErrorKind::Unsupported,
                    "parts.multiple_views",
                    view.byte_range.start,
                    "Multiple 3D views are not qualified",
                );
                result.opaque(
                    view.byte_range.start + 8,
                    view.byte_range.end - 4,
                    "unsupported_view",
                );
                continue;
            }
            result.views[vi].kind = "3d_global";
            result.index_status = view.status;
            result.diagnostics.extend(view.diagnostics.clone());
            for r in &view.opaque_ranges {
                result.opaque(r.start, r.end, "view_metadata");
            }
            let profile = |part_tag: u32, part_byte_range: ByteRange| PartProfileInfo {
                profile_id: big_profile_id(header.raw_version).unwrap_or("icad-big-parts-r1"),
                byte_order: ByteOrder::Big,
                raw_version: header.raw_version,
                part_tag,
                // Saved root bodies are relative to the root frame, in
                // millimetres. Frames of other parts are retained raw.
                coordinate_convention: "root_relative",
                entity_policy: "inventory_only",
                source_length_unit: Some("mm"),
                saved_body_layout: Some("big_source_id"),
                csg_layout: None,
                mirror_policy: None,
                view_byte_range: view.byte_range,
                part_byte_range,
            };
            // A V3 document saves no owner record: the view itself is the
            // root, with the header name and the identity frame.
            let document_root = header.raw_version[1] == 3;
            if document_root {
                let range = ByteRange {
                    start: view.byte_range.start,
                    end: view.byte_range.start + 8,
                };
                result.profile = Some(profile(0, range));
                result.parts.push(PartRecord {
                    byte_range: range,
                    view_offset: view.byte_range.start,
                    source_id: UNSTORED_ROOT_ID,
                    flags: 64,
                    is_root: true,
                    raw_name: header.raw_name.to_vec(),
                    raw_comment: vec![0; 48],
                    placement_values: IDENTITY_FRAME,
                    coordinate_values: IDENTITY_FRAME,
                    raw_reference_name: vec![0; 40],
                    extra_fields: Vec::new(),
                    opaque_attributes: Vec::new(),
                    entities: Vec::new(),
                    materials: Vec::new(),
                    parent_source_id: 0,
                    first_child_source_id: 0,
                    previous_source_id: 0,
                    next_source_id: 0,
                    frame_offset: None,
                });
            }
            for entry in &view.entries {
                let b = self.source_bytes(entry.byte_range)?;
                let at = entry.byte_range.start;
                let u = |i: usize| ByteOrder::Big.u32(std::array::from_fn(|j| b[i + j]));
                if entry.kind == "legacy_owner" {
                    // One V5 owner record: a name, a comment and one frame.
                    let layout = header.raw_version[1] == 5
                        && result.parts.is_empty()
                        && matches!(
                            (entry.tag, b.len()),
                            (Some(0x60000001), 204) | (Some(0x60000002), 244)
                        )
                        && u(8) == 1
                        && b[204..].iter().all(|v| *v == 0);
                    if !layout {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.record_profile",
                            at,
                            "Unqualified big-endian owner layout; remainder retained",
                        );
                        result.opaque(at, view.byte_range.end - 4, "unparsed_entities");
                        break;
                    }
                    let frame: [f64; 9] = std::array::from_fn(|i| {
                        ByteOrder::Big.f64(std::array::from_fn(|j| b[132 + 8 * i + j]))
                    });
                    result.profile = Some(profile(entry.tag.unwrap_or(0), entry.byte_range));
                    result.parts.push(PartRecord {
                        byte_range: entry.byte_range,
                        view_offset: view.byte_range.start,
                        source_id: UNSTORED_ROOT_ID,
                        flags: 64,
                        is_root: true,
                        raw_name: b[12..52].to_vec(),
                        raw_comment: b[52..100].to_vec(),
                        placement_values: frame,
                        coordinate_values: frame,
                        raw_reference_name: vec![0; 40],
                        extra_fields: Vec::new(),
                        opaque_attributes: Vec::new(),
                        entities: Vec::new(),
                        materials: Vec::new(),
                        parent_source_id: 0,
                        first_child_source_id: 0,
                        previous_source_id: 0,
                        next_source_id: 0,
                        frame_offset: Some(132),
                    });
                    for (a, z) in [(8, 12), (100, 132)] {
                        result.opaque(at + a, at + z, "part_metadata");
                    }
                    continue;
                }
                if entry.kind == "part" {
                    if entry.tag != Some(0x61000001)
                        || b.len() != 356
                        || b[10..12] != [0, 0]
                        || header.raw_version[1] < 6
                    {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.record_profile",
                            at,
                            "Unqualified big-endian part layout; remainder retained",
                        );
                        result.opaque(at, view.byte_range.end - 4, "unparsed_entities");
                        break;
                    }
                    if result.parts.len() >= limits.max_parts {
                        return Err(limit(at, "limit.parts", "part count exceeds max_parts"));
                    }
                    let flags = ByteOrder::Big.u16([b[8], b[9]]) as u32;
                    let source_id = u(16);
                    let is_root = flags == 64 && source_id >> 28 == 0xe;
                    if !(is_root || flags == 0 && source_id >> 28 == 0xa) {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.kind",
                            at + 8,
                            "Only observed internal big-endian parts are qualified",
                        );
                        result.opaque(at, view.byte_range.end - 4, "unparsed_entities");
                        break;
                    }
                    let doubles = |start: usize| {
                        std::array::from_fn(|i| {
                            ByteOrder::Big.f64(std::array::from_fn(|j| b[start + 8 * i + j]))
                        })
                    };
                    if result.profile.is_none() {
                        result.profile = Some(profile(0x61000001, entry.byte_range));
                    }
                    result.parts.push(PartRecord {
                        byte_range: entry.byte_range,
                        view_offset: view.byte_range.start,
                        source_id,
                        flags,
                        is_root,
                        raw_name: b[20..60].to_vec(),
                        raw_comment: b[60..108].to_vec(),
                        placement_values: doubles(108),
                        coordinate_values: doubles(180),
                        raw_reference_name: b[276..316].to_vec(),
                        extra_fields: Vec::new(),
                        opaque_attributes: Vec::new(),
                        entities: Vec::new(),
                        materials: Vec::new(),
                        parent_source_id: u(260),
                        first_child_source_id: u(264),
                        previous_source_id: u(268),
                        next_source_id: u(272),
                        frame_offset: Some(180),
                    });
                    for (a, z) in [(12, 16), (252, 260), (276, 356)] {
                        result.opaque(at + a, at + z, "part_metadata");
                    }
                } else {
                    if entities >= limits.max_entities {
                        return Err(limit(
                            at,
                            "limit.part_entities",
                            "view record count exceeds max_entities",
                        ));
                    }
                    entities += 1;
                    if entry.kind == "entity" {
                        if let Some(part) = result.parts.last_mut().filter(|p| {
                            entry.owner_offset == Some(p.byte_range.start)
                                || (document_root && entry.owner_offset.is_none())
                        }) {
                            part.entities
                                .push(crate::native::read_legacy_entity(b, entry.byte_range));
                        } else {
                            result.index_status = Status::Partial;
                        }
                    } else if entry.kind == "metadata" && big_metadata_layout(b) {
                        // Framing only: the saved trees and attributes inside
                        // the block are read by the body readers, if at all.
                        result.opaque(at, entry.byte_range.end, "entity_metadata");
                        continue;
                    } else {
                        result.index_status = Status::Partial;
                        result.issue(
                            ErrorKind::Unsupported,
                            "parts.legacy_metadata",
                            at,
                            "Old owner or metadata semantics remain opaque",
                        );
                    }
                    result.opaque(at, entry.byte_range.end, "unparsed_entities");
                }
            }
        }
        if result.parts.is_empty() {
            if result.index_status != Status::Invalid {
                result.index_status = Status::Unsupported;
            }
            result.hierarchy_status = result.index_status;
            result.issue(
                ErrorKind::Unsupported,
                "parts.no_legacy_root",
                0,
                "No qualified big-endian root in a 3D view; use read_views for inventory",
            );
        } else {
            result.hierarchy(limits)?;
        }
        Ok(result)
    }
}
