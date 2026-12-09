//! Rust port of HexEditor's `HexFileModel` (src/HexFileModel.h/.cpp).
//!
//! Design (identical to the C++ original):
//! 1. Opening a file performs a single read-only mmap, so opening a file of
//!    any size is O(1); pages are faulted in on demand by the OS.
//! 2. Writes never touch the mmap (it stays read-only, so other processes can
//!    keep the file open for reading); they go to a 4 KB page overlay
//!    (copy-on-write).
//! 3. Inserts/deletes are described by a piece table (live base ranges /
//!    insert-store ranges), so mid-file edits never move data.
//! 4. An edit log provides multi-level undo/redo in Begin/End groups,
//!    capped at 200 groups.
//!
//! The semantics mirror the C++ implementation method-for-method, including
//! its edge cases; see the notes in this file and the port report for the
//! places where the C++ original has observable quirks that are preserved
//! on purpose.

use std::collections::BTreeMap;
use std::fs::{File, OpenOptions};
use std::io::{Seek, SeekFrom, Write as IoWrite};
use std::path::{Path, PathBuf};

use memmap2::Mmap;

pub mod ffi;

pub const PAGE_SIZE: u64 = 4096;

/// Minimum file size for the fast (dirty-page write-back) save path: 8 MB.
/// Below this, a full rewrite is already milliseconds, so Save keeps the
/// atomic temp-file path. Mirrors `kDirtyMin` in HexFileModel.cpp.
const FAST_SAVE_MIN_SIZE: u64 = 8 * 1024 * 1024;

/// Undo history cap in groups. Mirrors the `> 200` trim in `EndUndo`.
const UNDO_GROUP_CAP: usize = 200;

// NOTE (2026-12-09): the C++ original used to snapshot deleted bytes into
// the undo record only for deletes <= 1 MB, which made larger deletes
// un-undoable (silent data loss). The C++ fix stores the removed piece
// references in the DEL record instead of copying bytes; this port always
// snapshots the deleted bytes, which has the same fixed observable
// behaviour: undoing a delete of any size restores it byte-exactly.

/// Chunk size used when streaming the logical stream out during Save.
const SAVE_CHUNK: u64 = 1 << 20;

// ---------------------------------------------------------------------------
// MappedFile: read-only memory mapping of the base file
// ---------------------------------------------------------------------------

#[derive(Default)]
struct MappedFile {
    map: Option<Mmap>,
    size: u64,
}

impl MappedFile {
    fn open(path: &Path) -> Option<MappedFile> {
        let file = File::open(path).ok()?;
        let size = file.metadata().ok()?.len();
        if size == 0 {
            // Empty file: no mapping needed (mirrors the C++ early return).
            return Some(MappedFile { map: None, size: 0 });
        }
        // SAFETY: the file is opened read-only and we never write through the
        // mapping; the C++ original uses the same MAP_PRIVATE read-only
        // arrangement. The mapping is dropped before Save replaces the file.
        let map = unsafe { Mmap::map(&file) }.ok()?;
        Some(MappedFile {
            map: Some(map),
            size,
        })
    }

    fn data(&self) -> Option<&[u8]> {
        self.map.as_deref()
    }
}

// ---------------------------------------------------------------------------
// Piece table
// ---------------------------------------------------------------------------

/// One segment of the logical stream.
/// Base piece: a live range of the base stream (`src_off` = base offset).
/// Insert piece: content in the insert store (`src_off` = store offset).
#[derive(Clone, Copy, Debug)]
struct Piece {
    /// Cached start position in the logical stream.
    logical_start: u64,
    src_off: u64,
    length: u64,
    is_insert: bool,
}

// ---------------------------------------------------------------------------
// Undo records
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum UndoKind {
    Ovr,
    Del,
    Ins,
}

#[derive(Clone, Debug)]
struct UndoRec {
    kind: UndoKind,
    pos: u64,
    len: u64,
    /// OVR: original data / DEL: deleted data (always snapshotted).
    data: Vec<u8>,
    /// OVR: newly written data / INS: inserted data (needed for redo).
    new_data: Vec<u8>,
    /// INS: offset of the data in the insert store (kept for parity; the
    /// C++ removal path matches by logical range and ignores it).
    store_off: u64,
    /// OVR: logical size before the operation.
    old_size: u64,
    /// OVR: logical size after the operation.
    new_size: u64,
}

impl UndoRec {
    fn new(kind: UndoKind, pos: u64, len: u64) -> UndoRec {
        UndoRec {
            kind,
            pos,
            len,
            data: Vec::new(),
            new_data: Vec::new(),
            store_off: 0,
            old_size: 0,
            new_size: 0,
        }
    }
}

type UndoGroup = Vec<UndoRec>;
type Page = Box<[u8; PAGE_SIZE as usize]>;

// ---------------------------------------------------------------------------
// HexFileModel
// ---------------------------------------------------------------------------

pub struct HexFileModel {
    open: bool,
    path: PathBuf,
    save_path: PathBuf,
    base: MappedFile,

    /// Logical stream size.
    size: u64,
    /// Size of the base stream as seen through the overlay. Can grow past
    /// the mmap size when an overwrite extends it (see `apply_overwrite`).
    base_size: u64,
    modified: bool,
    read_only: bool,
    fast_save_enabled: bool,
    last_save_fast: bool,

    /// Page overlay: base page index -> page data.
    overlay: BTreeMap<u64, Page>,
    /// Insert store: all inserted bytes, appended sequentially.
    store: Vec<u8>,
    /// Piece table, ordered by logical start.
    pieces: Vec<Piece>,

    undo_stack: Vec<UndoGroup>,
    redo_stack: Vec<UndoGroup>,
    pending: UndoGroup,
    in_undo: bool,
    suppress: bool,
}

impl Default for HexFileModel {
    fn default() -> Self {
        Self::new()
    }
}

impl HexFileModel {
    pub fn new() -> HexFileModel {
        HexFileModel {
            open: false,
            path: PathBuf::new(),
            save_path: PathBuf::new(),
            base: MappedFile::default(),
            size: 0,
            base_size: 0,
            modified: false,
            read_only: false,
            fast_save_enabled: true,
            last_save_fast: false,
            overlay: BTreeMap::new(),
            store: Vec::new(),
            pieces: Vec::new(),
            undo_stack: Vec::new(),
            redo_stack: Vec::new(),
            pending: Vec::new(),
            in_undo: false,
            suppress: false,
        }
    }

    // -- lifecycle ---------------------------------------------------------

    pub fn open(&mut self, path: &Path) -> bool {
        self.close();
        let mapped = match MappedFile::open(path) {
            Some(m) => m,
            None => return false,
        };
        self.base = mapped;
        self.path = path.to_path_buf();
        self.save_path = path.to_path_buf();
        self.size = self.base.size;
        self.base_size = self.base.size;
        if self.base.size > 0 {
            // Initial state: the whole file is one base piece.
            self.pieces.push(Piece {
                logical_start: 0,
                src_off: 0,
                length: self.base.size,
                is_insert: false,
            });
        }
        self.modified = false;
        self.read_only = false;
        self.in_undo = false;
        self.open = true;
        true
    }

    pub fn close(&mut self) {
        self.clear_edits();
        self.base = MappedFile::default();
        self.path.clear();
        self.save_path.clear();
        self.size = 0;
        self.base_size = 0;
        self.modified = false;
        self.open = false;
    }

    /// Create an unsaved in-memory model. `name` is the display name the host
    /// shows; the save path stays empty so the first `save` must name a file.
    /// Mirrors C++ `CreateNew` (including that it does not reset read-only).
    pub fn create_new(&mut self, name: &Path, init_size: u64) -> bool {
        self.close();
        self.path = name.to_path_buf();
        self.save_path = PathBuf::new();
        self.size = init_size;
        self.base_size = 0;
        if init_size > 0 {
            self.pieces.push(Piece {
                logical_start: 0,
                src_off: 0,
                length: init_size,
                is_insert: true, // content comes from the store (all zero)
            });
            self.store = vec![0u8; init_size as usize];
        }
        self.modified = init_size > 0;
        self.in_undo = false;
        self.open = true;
        true
    }

    fn clear_edits(&mut self) {
        self.overlay.clear();
        self.store.clear();
        self.pieces.clear();
        self.undo_stack.clear();
        self.redo_stack.clear();
        self.pending.clear();
    }

    // -- simple accessors ----------------------------------------------------

    pub fn is_open(&self) -> bool {
        self.open
    }

    /// Logical stream size.
    pub fn size(&self) -> u64 {
        self.size
    }

    /// Original file size (the mmap size), excluding edits.
    pub fn original_size(&self) -> u64 {
        self.base.size
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Path used by `save(None)` (mirrors C++ `GetSavePath`).
    pub fn save_path(&self) -> PathBuf {
        self.save_path.clone()
    }

    pub fn is_modified(&self) -> bool {
        self.modified
    }

    pub fn is_read_only(&self) -> bool {
        self.read_only
    }

    pub fn set_read_only(&mut self, b: bool) {
        self.read_only = b;
    }

    pub fn is_fast_save_enabled(&self) -> bool {
        self.fast_save_enabled
    }

    pub fn set_fast_save_enabled(&mut self, b: bool) {
        self.fast_save_enabled = b;
    }

    pub fn last_save_was_fast(&self) -> bool {
        self.last_save_fast
    }

    // -- piece table internals ------------------------------------------------

    /// Rebuild the cached logical starts; also recomputes the logical size.
    fn rebuild_pieces(&mut self) {
        let mut pos = 0u64;
        for p in self.pieces.iter_mut() {
            p.logical_start = pos;
            pos += p.length;
        }
        self.size = pos;
    }

    /// Merge adjacent pieces of the same kind whose data is contiguous.
    fn merge_pieces(&mut self) {
        if self.pieces.len() < 2 {
            return;
        }
        let mut out: Vec<Piece> = Vec::with_capacity(self.pieces.len());
        out.push(self.pieces[0]);
        for i in 1..self.pieces.len() {
            let p = self.pieces[i];
            let last = out.last_mut().expect("out is non-empty");
            if last.is_insert == p.is_insert
                && last.src_off + last.length == p.src_off
                && p.length > 0
                && last.length > 0
            {
                last.length += p.length;
                continue;
            }
            out.push(p);
        }
        self.pieces = out;
    }

    /// Index of the piece covering logical position `pos`
    /// (`pos == size` yields None, like the C++ -1).
    fn find_piece(&self, pos: u64) -> Option<usize> {
        if self.pieces.is_empty() || pos < self.pieces[0].logical_start {
            return None;
        }
        if pos >= self.size {
            return None;
        }
        let mut lo: i64 = 0;
        let mut hi: i64 = self.pieces.len() as i64 - 1;
        while lo <= hi {
            let mid = (lo + hi) / 2;
            let p = &self.pieces[mid as usize];
            if pos < p.logical_start {
                hi = mid - 1;
            } else if pos >= p.logical_start + p.length {
                lo = mid + 1;
            } else {
                return Some(mid as usize);
            }
        }
        None
    }

    /// Split the piece at `idx` at logical position `pos`; returns the index
    /// of the right half, or None if `pos` is not strictly inside the piece.
    fn split_piece(&mut self, idx: usize, pos: u64) -> Option<usize> {
        if idx >= self.pieces.len() {
            return None;
        }
        let p = self.pieces[idx];
        if pos <= p.logical_start || pos >= p.logical_start + p.length {
            return None;
        }
        let cut = pos - p.logical_start;
        let mut left = p;
        left.length = cut;
        let mut right = p;
        right.logical_start = pos;
        right.src_off = p.src_off + cut;
        right.length = p.length - cut;
        self.pieces[idx] = left;
        self.pieces.insert(idx + 1, right);
        Some(idx + 1)
    }

    // -- reading ---------------------------------------------------------------

    /// Byte of the base stream at `pos`, with the overlay applied.
    /// Kept for parity with the C++ original (whose `Read` is chunked the
    /// same way and no longer calls it per byte); useful when debugging.
    #[allow(dead_code)]
    fn base_byte(&self, pos: u64) -> u8 {
        if pos >= self.base_size {
            return 0;
        }
        let page = pos / PAGE_SIZE;
        if let Some(pg) = self.overlay.get(&page) {
            return pg[(pos % PAGE_SIZE) as usize];
        }
        if let Some(data) = self.base.data() {
            if pos < self.base.size {
                return data[pos as usize];
            }
        }
        0 // region grown past the original file
    }

    /// Read from the logical stream; returns the number of bytes read.
    pub fn read(&self, pos: u64, buf: &mut [u8]) -> u64 {
        if !self.open || buf.is_empty() {
            return 0;
        }
        if pos >= self.size {
            return 0;
        }
        let mut len = buf.len() as u64;
        if len > self.size - pos {
            len = self.size - pos;
        }
        let len = len as usize;

        let mut done: u64 = 0;
        while done < len as u64 {
            let p = pos + done;
            let idx = match self.find_piece(p) {
                Some(i) => i,
                None => {
                    // Should not happen; mirror the C++ out-of-range guard.
                    buf[done as usize] = 0;
                    done += 1;
                    continue;
                }
            };
            let pc = self.pieces[idx];
            let off = p - pc.logical_start;
            let mut n = pc.length - off;
            if n > len as u64 - done {
                n = len as u64 - done;
            }
            if pc.is_insert {
                if pc.src_off + off + n <= self.store.len() as u64 && n > 0 {
                    let s = (pc.src_off + off) as usize;
                    buf[done as usize..(done + n) as usize]
                        .copy_from_slice(&self.store[s..s + n as usize]);
                } else {
                    buf[done as usize..(done + n) as usize].fill(0);
                }
            } else {
                // Base stream: copy page by page (one overlay lookup per page).
                // Semantics are identical to calling base_byte per byte:
                // overlay first, then mmap, holes past base_size read as 0.
                let mut src = pc.src_off + off;
                let mut left = n;
                let mut seg: u64 = 0; // offset within this piece already written
                while left > 0 {
                    let page = src / PAGE_SIZE;
                    let in_page = src % PAGE_SIZE;
                    let mut chunk = PAGE_SIZE - in_page;
                    if chunk > left {
                        chunk = left;
                    }
                    let in_base = if src < self.base_size {
                        self.base_size - src
                    } else {
                        0
                    };
                    let mut use_n = chunk;
                    if use_n > in_base {
                        use_n = in_base;
                    }
                    if use_n > 0 {
                        let dst0 = (done + seg) as usize;
                        match self.overlay.get(&page) {
                            Some(pg) => {
                                buf[dst0..dst0 + use_n as usize].copy_from_slice(
                                    &pg[in_page as usize..(in_page + use_n) as usize],
                                );
                            }
                            None => match self.base.data() {
                                Some(data) if src < self.base.size => {
                                    let mut avail = self.base.size - src;
                                    if avail > use_n {
                                        avail = use_n;
                                    }
                                    buf[dst0..dst0 + avail as usize].copy_from_slice(
                                        &data[src as usize..(src + avail) as usize],
                                    );
                                    if avail < use_n {
                                        buf[dst0 + avail as usize..dst0 + use_n as usize].fill(0);
                                    }
                                }
                                _ => {
                                    buf[dst0..dst0 + use_n as usize].fill(0);
                                }
                            },
                        }
                    }
                    if use_n < chunk {
                        let z0 = (done + seg + use_n) as usize;
                        buf[z0..z0 + (chunk - use_n) as usize].fill(0);
                    }
                    seg += chunk;
                    src += chunk;
                    left -= chunk;
                }
            }
            done += n;
        }
        len as u64
    }

    /// Single byte of the logical stream (0 when out of range).
    pub fn at(&self, pos: u64) -> u8 {
        if !self.open || pos >= self.size {
            return 0;
        }
        let mut v = [0u8; 1];
        self.read(pos, &mut v);
        v[0]
    }

    /// Debug rendering of the piece table, in the C++ `DumpSegs` format.
    pub fn dump_segs(&self) -> String {
        let mut s = format!(
            "pieces: baseSize={} size={} store={} count={}\n",
            self.base_size,
            self.size,
            self.store.len(),
            self.pieces.len()
        );
        for (i, p) in self.pieces.iter().enumerate() {
            s += &format!(
                "  [{}] {} logical={} src={} len={}\n",
                i,
                if p.is_insert { "INS" } else { "BASE" },
                p.logical_start,
                p.src_off,
                p.length
            );
        }
        s
    }
}

// ---------------------------------------------------------------------------
// Editing operations, undo/redo, save
// ---------------------------------------------------------------------------

impl HexFileModel {
    /// Apply an overwrite to the base stream at base offset `bpos`, creating
    /// overlay pages (pre-filled from the mmap) as needed. Extends
    /// `base_size` when the write runs past it, like the C++ original.
    fn apply_overwrite(&mut self, bpos: u64, data: &[u8]) {
        let len = data.len() as u64;
        let mut i: u64 = 0;
        while i < len {
            let off = bpos + i;
            let page = off / PAGE_SIZE;
            let in_page = (off % PAGE_SIZE) as usize;
            let mut chunk = (PAGE_SIZE as usize) - in_page;
            if chunk as u64 > len - i {
                chunk = (len - i) as usize;
            }
            if !self.overlay.contains_key(&page) {
                let mut pg: Page = Box::new([0u8; PAGE_SIZE as usize]);
                if let Some(map_data) = self.base.data() {
                    let page_base = (page * PAGE_SIZE) as usize;
                    if page_base < map_data.len() {
                        let avail = (map_data.len() - page_base).min(PAGE_SIZE as usize);
                        pg[..avail].copy_from_slice(&map_data[page_base..page_base + avail]);
                    }
                }
                self.overlay.insert(page, pg);
            }
            let pg = self.overlay.get_mut(&page).expect("page just inserted");
            pg[in_page..in_page + chunk]
                .copy_from_slice(&data[i as usize..i as usize + chunk]);
            i += chunk as u64;
        }
        if bpos + len > self.base_size {
            self.base_size = bpos + len;
        }
    }

    /// Grow the logical stream to `new_size` with zeros (no undo record).
    fn grow_to(&mut self, new_size: u64) -> bool {
        if new_size <= self.size {
            return true;
        }
        let n = new_size - self.size;
        let off = self.store.len() as u64;
        self.store.resize((off + n) as usize, 0);
        self.pieces.push(Piece {
            logical_start: self.size,
            src_off: off,
            length: n,
            is_insert: true,
        });
        self.rebuild_pieces();
        self.modified = true;
        true
    }

    /// Remove the insert pieces covering `[pos, pos+len)` (undo of an insert;
    /// LIFO order guarantees the range matches the original insert, though
    /// neighbouring insert pieces may since have been merged). Returns the
    /// number of bytes removed.
    fn remove_insert_pieces(&mut self, pos: u64, len: u64, _store_off: u64) -> u64 {
        let end = pos + len;
        let mut removed: u64 = 0;
        let mut out: Vec<Piece> = Vec::with_capacity(self.pieces.len() + 2);
        for p in self.pieces.iter().copied() {
            let p_end = p.logical_start + p.length;
            if p_end <= pos || p.logical_start >= end || !p.is_insert {
                out.push(p);
                continue;
            }
            if p.logical_start < pos {
                let mut left = p;
                left.length = pos - p.logical_start;
                out.push(left);
            }
            if p_end > end {
                let cut = end - p.logical_start;
                let mut right = p;
                right.src_off = p.src_off + cut;
                right.length = p_end - end;
                out.push(right);
            }
            let ov_start = p.logical_start.max(pos);
            let ov_end = p_end.min(end);
            if ov_end > ov_start {
                removed += ov_end - ov_start;
            }
        }
        self.pieces = out;
        self.rebuild_pieces();
        self.merge_pieces();
        removed
    }

    /// Overwrite at `pos`. Does not change the logical length except that
    /// writing at/past the tail extends the stream, zero-filling the gap.
    pub fn write(&mut self, pos_in: u64, data: &[u8]) -> bool {
        if !self.open || data.is_empty() || self.read_only {
            return false;
        }
        let len = data.len() as u64;
        let mut pos = pos_in;
        if pos > self.size {
            pos = self.size;
        }
        let old_size = self.size;
        if pos + len > self.size && !self.grow_to(pos + len) {
            return false;
        }

        if !self.suppress {
            let mut old = vec![0u8; data.len()];
            self.read(pos, &mut old);
            let mut rec = UndoRec::new(UndoKind::Ovr, pos, len);
            rec.data = old;
            rec.new_data = data.to_vec();
            rec.old_size = old_size;
            rec.new_size = self.size;
            self.pending.push(rec);
        }

        // Overwriting never changes the piece structure: base ranges go to
        // the overlay, insert ranges go to the store.
        let mut done: u64 = 0;
        while done < len {
            let p = pos + done;
            let idx = match self.find_piece(p) {
                Some(i) => i,
                None => break,
            };
            let pc = self.pieces[idx];
            let off = p - pc.logical_start;
            let mut n = pc.length - off;
            if n > len - done {
                n = len - done;
            }
            if pc.is_insert {
                let s = (pc.src_off + off) as usize;
                self.store[s..s + n as usize]
                    .copy_from_slice(&data[done as usize..(done + n) as usize]);
            } else {
                self.apply_overwrite(
                    pc.src_off + off,
                    &data[done as usize..(done + n) as usize],
                );
            }
            done += n;
        }

        self.modified = true;
        true
    }

    /// Insert `data` at `pos` (clamped to the stream size).
    pub fn insert(&mut self, pos_in: u64, data: &[u8]) -> bool {
        if !self.open || data.is_empty() || self.read_only {
            return false;
        }
        let len = data.len() as u64;
        let mut pos = pos_in;
        if pos > self.size {
            pos = self.size;
        }

        // If the point falls strictly inside a piece, split it first.
        if let Some(idx) = self.find_piece(pos) {
            if pos > self.pieces[idx].logical_start {
                self.split_piece(idx, pos);
            }
        }

        let store_off = self.store.len() as u64;
        self.store.extend_from_slice(data);
        let piece = Piece {
            logical_start: pos,
            src_off: store_off,
            length: len,
            is_insert: true,
        };
        // Insert before the first piece whose logical start is >= pos.
        let mut ins_at = self.pieces.len();
        for (i, p) in self.pieces.iter().enumerate() {
            if p.logical_start >= pos {
                ins_at = i;
                break;
            }
        }
        self.pieces.insert(ins_at, piece);
        self.rebuild_pieces();
        self.merge_pieces();
        self.modified = true;

        if !self.suppress {
            let mut rec = UndoRec::new(UndoKind::Ins, pos, len);
            rec.store_off = store_off;
            rec.new_data = data.to_vec(); // needed for redo
            self.pending.push(rec);
        }
        true
    }

    /// Delete the range `[pos, pos+len)` (clamped to the stream).
    pub fn delete(&mut self, pos: u64, len_in: u64) -> bool {
        if !self.open || len_in == 0 || pos >= self.size || self.read_only {
            return false;
        }
        let mut len = len_in;
        if len > self.size - pos {
            len = self.size - pos;
        }

        let mut rec = UndoRec::new(UndoKind::Del, pos, len);
        rec.data = vec![0u8; len as usize];
        self.read(pos, &mut rec.data);

        let end = pos + len;
        let mut out: Vec<Piece> = Vec::with_capacity(self.pieces.len() + 2);
        for p in self.pieces.iter().copied() {
            let p_end = p.logical_start + p.length;
            if p_end <= pos || p.logical_start >= end {
                out.push(p); // no overlap with the deleted range
                continue;
            }
            if p.logical_start < pos {
                let mut left = p;
                left.length = pos - p.logical_start;
                out.push(left);
            }
            if p_end > end {
                let cut = end - p.logical_start;
                let mut right = p;
                right.src_off = p.src_off + cut;
                right.length = p_end - end;
                out.push(right);
            }
            // the remaining part is deleted: drop it
        }
        self.pieces = out;
        self.rebuild_pieces();
        self.merge_pieces();
        self.modified = true;

        if !self.suppress {
            self.pending.push(rec);
        }
        true
    }

    /// Truncate to `new_size`. Growing via truncate is a no-op returning
    /// true, exactly like the C++ original.
    pub fn truncate(&mut self, new_size: u64) -> bool {
        if !self.open || self.read_only {
            return false;
        }
        if new_size >= self.size {
            return true;
        }
        let n = self.size - new_size;
        self.delete(new_size, n)
    }

    // -- undo / redo -----------------------------------------------------------

    pub fn begin_undo(&mut self) {
        if self.in_undo {
            return;
        }
        self.in_undo = true;
        // Mirrors the C++ original: operations performed outside a group sit
        // in `pending` and are discarded here.
        self.pending.clear();
    }

    pub fn end_undo(&mut self) {
        if !self.in_undo {
            return;
        }
        self.in_undo = false;
        if !self.pending.is_empty() {
            let group = std::mem::take(&mut self.pending);
            self.undo_stack.push(group);
            if self.undo_stack.len() > UNDO_GROUP_CAP {
                // C++ erases exactly one group from the front.
                self.undo_stack.remove(0);
            }
            self.redo_stack.clear();
        }
        self.pending.clear();
    }

    pub fn can_undo(&self) -> bool {
        !self.undo_stack.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.redo_stack.is_empty()
    }

    pub fn undo(&mut self) -> bool {
        let group = match self.undo_stack.pop() {
            Some(g) => g,
            None => return false,
        };
        self.suppress = true;
        for r in group.iter().rev() {
            match r.kind {
                UndoKind::Ovr => {
                    if !r.data.is_empty() {
                        self.write(r.pos, &r.data);
                    }
                    if self.size > r.old_size {
                        let n = self.size - r.old_size;
                        self.delete(r.old_size, n);
                    }
                }
                UndoKind::Ins => {
                    self.remove_insert_pieces(r.pos, r.len, r.store_off);
                }
                UndoKind::Del => {
                    if !r.data.is_empty() {
                        self.insert(r.pos, &r.data);
                    }
                }
            }
        }
        self.suppress = false;
        self.redo_stack.push(group);
        if self.undo_stack.is_empty() {
            self.modified = false;
        }
        true
    }

    pub fn redo(&mut self) -> bool {
        let group = match self.redo_stack.pop() {
            Some(g) => g,
            None => return false,
        };
        self.suppress = true;
        for r in group.iter() {
            match r.kind {
                UndoKind::Ovr => {
                    if !r.new_data.is_empty() {
                        self.write(r.pos, &r.new_data);
                    }
                    if self.size < r.new_size {
                        self.grow_to(r.new_size);
                    }
                }
                UndoKind::Ins => {
                    if !r.new_data.is_empty() {
                        self.insert(r.pos, &r.new_data);
                    }
                }
                UndoKind::Del => {
                    self.delete(r.pos, r.len);
                }
            }
        }
        self.suppress = false;
        // Note: the C++ original pushes the group back without applying the
        // 200-group trim here (the trim only happens in EndUndo). Preserved.
        self.undo_stack.push(group);
        self.modified = true;
        true
    }

    // -- save --------------------------------------------------------------------

    /// Fast save: when the edits are overwrite-only (the logical stream is
    /// still the original file, same length), write back only the dirty
    /// overlay pages. Not crash-atomic; any failure returns false and the
    /// caller falls back to a full rewrite.
    ///
    /// The C++ POSIX build stubs this out (`return false`); this port
    /// implements the documented semantics of the C++ Windows implementation,
    /// which is the behavior the original test suite asserts.
    fn save_overwrite_in_place(&mut self, dst: &Path) -> bool {
        let write_result = (|| -> std::io::Result<()> {
            let mut f = OpenOptions::new().write(true).open(dst)?;
            for (page, data) in self.overlay.iter() {
                let page_off = page * PAGE_SIZE;
                if page_off >= self.base_size {
                    continue;
                }
                let mut n = self.base_size - page_off;
                if n > PAGE_SIZE {
                    n = PAGE_SIZE;
                }
                f.seek(SeekFrom::Start(page_off))?;
                f.write_all(&data[..n as usize])?;
            }
            f.sync_all()?;
            Ok(())
        })();
        if write_result.is_err() {
            return false;
        }
        // Re-map so the in-memory view matches the disk, clearing edit
        // history (Open does all of that).
        let p = dst.to_path_buf();
        if !self.open(&p) {
            return false;
        }
        self.save_path = p;
        true
    }

    fn save_full_rewrite(&mut self, dst: &Path) -> bool {
        // The target file may still be mapped (and on Windows a mapped file
        // cannot be replaced), so write to a sibling temp file first, then
        // close the mapping and atomically rename over the target.
        let mut tmp_os = dst.as_os_str().to_owned();
        tmp_os.push(".~hextmp");
        let tmp = PathBuf::from(tmp_os);

        let write_ok = (|| -> bool {
            let mut f = match File::create(&tmp) {
                Ok(f) => f,
                Err(_) => return false,
            };
            let mut buf = vec![0u8; SAVE_CHUNK as usize];
            let mut off: u64 = 0;
            while off < self.size {
                let mut n = self.size - off;
                if n > SAVE_CHUNK {
                    n = SAVE_CHUNK;
                }
                self.read(off, &mut buf[..n as usize]);
                if f.write_all(&buf[..n as usize]).is_err() {
                    return false;
                }
                off += n;
            }
            true
        })();
        if !write_ok {
            let _ = std::fs::remove_file(&tmp);
            return false;
        }

        // Release the mapping, then replace the target.
        self.base = MappedFile::default();
        if std::fs::rename(&tmp, dst).is_err() {
            let _ = std::fs::remove_file(&tmp);
            let p = dst.to_path_buf();
            self.open(&p); // restore the scene as best we can
            return false;
        }

        // Re-map the new file; edit history is cleared by Open.
        let p = dst.to_path_buf();
        self.open(&p);
        self.save_path = p;
        true
    }

    /// Save to `path`, or to the current save path when `path` is None.
    /// On success the saved file is re-opened and the edit history cleared.
    pub fn save(&mut self, path: Option<&Path>) -> bool {
        if !self.open {
            return false;
        }
        let dst: PathBuf = match path {
            Some(p) => p.to_path_buf(),
            None => self.save_path.clone(),
        };
        if dst.as_os_str().is_empty() {
            return false;
        }
        // Note: the C++ compares paths case-insensitively on Windows and
        // exactly elsewhere; this port compares exactly (PathBuf equality).
        let same_file = !self.path.as_os_str().is_empty() && dst == self.path;

        self.last_save_fast = false;

        // Saving to the original file with no modifications: nothing to do.
        // (Like the C++ original, the undo history is left untouched.)
        if same_file && !self.modified {
            return true;
        }

        // Fast path: overwrite-only edits (no insert/delete/truncate, size
        // unchanged) on a large file — the piece table is a single base
        // piece covering [0, base_size), so every difference lives in the
        // overlay pages.
        if self.fast_save_enabled
            && same_file
            && self.size == self.base_size
            && self.size >= FAST_SAVE_MIN_SIZE
            && !self.overlay.is_empty()
            && self.pieces.len() == 1
            && !self.pieces[0].is_insert
            && self.pieces[0].src_off == 0
            && self.pieces[0].length == self.base_size
        {
            if self.save_overwrite_in_place(&dst) {
                self.last_save_fast = true;
                return true;
            }
            // fall through to the full rewrite
        }

        self.save_full_rewrite(&dst)
    }
}
