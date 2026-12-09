//! Differential test suite mirroring the C++ oracle in
//! `tools/test_model.cpp`: the model is driven through randomized
//! overwrite/insert/delete/truncate operations and compared byte-for-byte
//! against a plain `Vec<u8>` reference after every undo group; undo/redo is
//! verified step by step; save/reopen consistency, 512 MB sparse-file
//! behaviour and the fast-save path are checked the same way.
//!
//! The RNG is the same LCG as the C++ test (seed 12345, shared across the
//! fuzz and undo phases), so runs are reproducible.

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::Instant;

use hexcore::HexFileModel;

// ---------------------------------------------------------------------------
// Helpers mirroring the C++ test
// ---------------------------------------------------------------------------

/// The C++ test's LCG: state = state * 1103515245 + 12345 (32-bit wrap).
struct Lcg {
    state: u32,
}

impl Lcg {
    fn new(seed: u32) -> Lcg {
        Lcg { state: seed }
    }
    fn raw(&mut self) -> u32 {
        self.state = self
            .state
            .wrapping_mul(1103515245)
            .wrapping_add(12345);
        self.state
    }
    /// C++ `rnd()`.
    fn rnd(&mut self) -> u32 {
        (self.raw() >> 16) & 0x7FFF_FFFF
    }
    /// C++ makeFile byte generator.
    fn byte(&mut self) -> u8 {
        ((self.raw() >> 16) & 0xFF) as u8
    }
}

/// Reference model: a plain byte vector with the same public-API semantics
/// as HexFileModel (translation of the C++ RefModel).
struct RefModel {
    buf: Vec<u8>,
}

impl RefModel {
    fn write(&mut self, pos: u64, data: &[u8]) {
        let pos = pos as usize;
        if pos > self.buf.len() {
            self.buf.resize(pos, 0);
        }
        if pos + data.len() > self.buf.len() {
            self.buf.resize(pos + data.len(), 0);
        }
        self.buf[pos..pos + data.len()].copy_from_slice(data);
    }
    fn insert(&mut self, pos: u64, data: &[u8]) {
        let mut pos = pos as usize;
        if pos > self.buf.len() {
            pos = self.buf.len();
        }
        let tail = self.buf.split_off(pos);
        self.buf.extend_from_slice(data);
        self.buf.extend_from_slice(&tail);
    }
    fn delete(&mut self, pos: u64, len: u64) {
        let pos = pos as usize;
        if pos >= self.buf.len() {
            return;
        }
        let mut len = len as usize;
        if len > self.buf.len() - pos {
            len = self.buf.len() - pos;
        }
        self.buf.drain(pos..pos + len);
    }
}

fn make_file(path: &Path, size: usize, seed: u32) {
    let mut lcg = Lcg::new(seed);
    let mut bytes = Vec::with_capacity(size);
    for _ in 0..size {
        bytes.push(lcg.byte());
    }
    std::fs::write(path, &bytes).expect("make_file write");
}

fn read_whole_file(path: &Path) -> Vec<u8> {
    std::fs::read(path).expect("read_whole_file")
}

/// Full-stream comparison: model logical stream vs reference vector.
/// On mismatch, returns a description of the first difference.
fn compare_full(m: &HexFileModel, refr: &[u8]) -> Result<(), String> {
    if m.size() != refr.len() as u64 {
        return Err(format!(
            "size differs: model {} vs ref {}",
            m.size(),
            refr.len()
        ));
    }
    let mut tmp = vec![0u8; refr.len()];
    let got = m.read(0, &mut tmp);
    if got != refr.len() as u64 {
        return Err(format!("short read: {} of {}", got, refr.len()));
    }
    for (i, (&a, &b)) in tmp.iter().zip(refr.iter()).enumerate() {
        if a != b {
            return Err(format!(
                "first difference at {}: model {:02X} vs ref {:02X}",
                i, a, b
            ));
        }
    }
    Ok(())
}

fn test_dir(tag: &str) -> PathBuf {
    // The 512 MB tests need a real disk: on some systems (including the
    // development VM) /tmp is a small tmpfs that cannot hold a materialised
    // 512 MB file plus its save-as copy. Put test files under the crate's
    // target directory, which lives on the workspace disk.
    let base = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("target")
        .join("test-tmp");
    let dir = base.join(format!("hexcore_test_{}_{}", tag, std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).expect("create test dir");
    dir
}

/// One random operation, applied to both the model and the reference,
/// exactly as in the C++ test's switch. Returns the op code.
fn random_op(lcg: &mut Lcg, m: &mut HexFileModel, refr: &mut RefModel) -> u32 {
    let op = lcg.rnd() % 4;
    let size = m.size();
    match op {
        0 => {
            // overwrite (may run past the tail)
            let mut v = [0u8; 16];
            for x in v.iter_mut() {
                *x = lcg.rnd() as u8;
            }
            let len = 1 + (lcg.rnd() % 12) as usize;
            let mut pos = if size > 0 { (lcg.rnd() as u64) % (size + 8) } else { 0 };
            if pos > size {
                pos = size;
            }
            m.write(pos, &v[..len]);
            refr.write(pos, &v[..len]);
        }
        1 => {
            // insert
            let mut v = [0u8; 24];
            for x in v.iter_mut() {
                *x = lcg.rnd() as u8;
            }
            let len = 1 + (lcg.rnd() % 20) as usize;
            let pos = if size > 0 { (lcg.rnd() as u64) % size } else { 0 };
            m.insert(pos, &v[..len]);
            refr.insert(pos, &v[..len]);
        }
        2 => {
            // delete
            if size != 0 {
                let pos = (lcg.rnd() as u64) % size;
                let len = 1 + (lcg.rnd() as u64) % 64;
                m.delete(pos, len);
                refr.delete(pos, len);
            }
        }
        _ => {
            // truncate (shrink-only, matching Truncate semantics)
            let new_size = (lcg.rnd() as u64) % (size + 32);
            m.truncate(new_size);
            if new_size < refr.buf.len() as u64 {
                refr.buf.resize(new_size as usize, 0);
            }
        }
    }
    op
}

// ---------------------------------------------------------------------------
// Main flow: fuzz (400 groups) -> save-as -> undo/redo phase (120 groups)
// -> reopen. Mirrors wmain in tools/test_model.cpp, sharing one LCG.
// ---------------------------------------------------------------------------

#[test]
fn fuzz_save_and_undo_redo_phases() {
    let dir = test_dir("main");
    let path_src = dir.join("src.bin");
    let path_dst = dir.join("dst.bin");

    const N: usize = 4096 * 3 + 17; // a bit over 3 pages: forces page crossings
    make_file(&path_src, N, 2024);

    let mut lcg = Lcg::new(12345);
    let mut m = HexFileModel::new();
    let mut refr = RefModel {
        buf: read_whole_file(&path_src),
    };
    assert!(m.open(&path_src), "open source file");
    assert_eq!(m.size(), N as u64, "size after open");
    compare_full(&m, &refr.buf).expect("stream matches right after open");
    assert!(!m.is_modified(), "not modified right after open");

    // -- randomized fuzz: write / insert / delete / truncate ---------------
    let (mut n_writes, mut n_inserts, mut n_deletes, mut n_truncs) = (0, 0, 0, 0);
    const ROUNDS: usize = 400;
    for r in 0..ROUNDS {
        m.begin_undo();
        let op = random_op(&mut lcg, &mut m, &mut refr);
        match op {
            0 => n_writes += 1,
            1 => n_inserts += 1,
            2 => n_deletes += 1,
            _ => n_truncs += 1,
        }
        m.end_undo();
        if let Err(e) = compare_full(&m, &refr.buf) {
            panic!(
                "round {} (op={}): {}\n{}",
                r,
                op,
                e,
                m.dump_segs()
            );
        }
    }
    println!(
        "fuzz: {} writes, {} inserts, {} deletes, {} truncates in {} groups",
        n_writes, n_inserts, n_deletes, n_truncs, ROUNDS
    );
    assert_eq!(m.size(), refr.buf.len() as u64, "size after fuzz");

    // -- save-as and byte-exact disk verification ---------------------------
    let final_content = refr.buf.clone();
    assert!(m.save(Some(&path_dst)), "save-as after fuzz");
    let disk = read_whole_file(&path_dst);
    assert_eq!(disk, final_content, "saved bytes equal the final logical stream");
    assert!(!m.is_modified(), "modified flag cleared by save");
    m.close();

    // -- undo/redo phase: 120 groups, step-by-step verification -------------
    {
        let mut m2 = HexFileModel::new();
        let mut ref2 = RefModel {
            buf: read_whole_file(&path_src),
        };
        assert!(m2.open(&path_src), "undo phase: reopen source");
        let initial = ref2.buf.clone();
        const R2: usize = 120;
        let mut n_changed = 0usize;
        for r in 0..R2 {
            let before_op = ref2.buf.clone();
            m2.begin_undo();
            let op = random_op(&mut lcg, &mut m2, &mut ref2);
            m2.end_undo();
            let after_op = ref2.buf.clone();
            if after_op == before_op {
                // no-op (e.g. truncate to a larger size): no undo record
            } else if !m2.undo() {
                panic!("step {} (op={}): content changed but no undo record", r, op);
            } else {
                n_changed += 1;
                compare_full(&m2, &before_op)
                    .unwrap_or_else(|e| panic!("step {} (op={}) undo: {}", r, op, e));
                assert!(m2.redo(), "step {} (op={}): redo failed", r, op);
                compare_full(&m2, &after_op)
                    .unwrap_or_else(|e| panic!("step {} (op={}) redo: {}", r, op, e));
            }
        }
        let edited = ref2.buf.clone();
        compare_full(&m2, &edited).expect("undo phase: edited stream matches");

        let mut n_undo = 0usize;
        while m2.undo() {
            n_undo += 1;
        }
        assert_eq!(n_undo, n_changed, "undo-all count equals changed-group count");
        assert_eq!(m2.size(), initial.len() as u64, "size restored by undo-all");
        compare_full(&m2, &initial).expect("content restored by undo-all");
        assert!(!m2.is_modified(), "not modified after undo-all");

        let mut n_redo = 0usize;
        while m2.redo() {
            n_redo += 1;
        }
        assert_eq!(n_redo, n_changed, "redo-all count equals changed-group count");
        compare_full(&m2, &edited).expect("content restored by redo-all");
        assert!(m2.is_modified(), "modified after redo-all");
        m2.close();
    }

    // -- reopen the saved file ----------------------------------------------
    assert!(m.open(&path_dst), "reopen saved file");
    compare_full(&m, &final_content).expect("reopened content matches");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

// ---------------------------------------------------------------------------
// 512 MB sparse file: instant open, spot reads, mid-file insert, undo.
// ---------------------------------------------------------------------------

fn make_sparse(path: &Path, size: u64) {
    let f = File::create(path).expect("create sparse file");
    f.set_len(size).expect("set_len sparse");
}

#[test]
fn big_file_512mb_open_insert_undo() {
    let dir = test_dir("big");
    let path_big = dir.join("big.bin");
    const BIG: u64 = 512 * 1024 * 1024;

    make_sparse(&path_big, BIG);

    let mut m = HexFileModel::new();
    let t0 = Instant::now();
    let opened = m.open(&path_big);
    let open_ms = t0.elapsed().as_secs_f64() * 1000.0;
    println!("open 512 MB took {:.2} ms", open_ms);
    assert!(opened, "open big file");
    assert_eq!(m.size(), BIG, "big file size");
    assert!(
        open_ms < 1000.0,
        "big file open must be < 1 s (mmap), took {:.2} ms",
        open_ms
    );

    // Spot reads: the sparse file is all zeros.
    for &off in &[0u64, 4096 * 10, BIG / 3, BIG - 16] {
        let mut buf = [0xFFu8; 16];
        assert_eq!(m.read(off, &mut buf), 16, "spot read at {}", off);
        assert!(buf.iter().all(|&b| b == 0), "sparse zeros at {}", off);
    }

    // Mid-file insert, read back immediately.
    let pattern: [u8; 5] = [b'S', b'O', b'U', b'I', b'!'];
    m.begin_undo();
    m.insert(BIG / 2, &pattern);
    m.end_undo();
    assert_eq!(m.size(), BIG + 5, "size after mid-file insert");
    let mut back = [0u8; 5];
    m.read(BIG / 2, &mut back);
    assert_eq!(back, pattern, "inserted bytes read back");
    // The byte right after the insert is the original (zero) byte.
    assert_eq!(m.at(BIG / 2 + 5), 0, "byte after insert");
    let mut tail = [0u8; 8];
    assert_eq!(m.read(m.size() - 8, &mut tail), 8, "read last 8 bytes");

    assert!(m.undo(), "big-file insert is undoable");
    assert_eq!(m.size(), BIG, "size restored after undo");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

// ---------------------------------------------------------------------------
// Fast save: overwrite-only edits on a 512 MB file write back dirty pages.
// Mirrors the C++ fast-save section (whose assertions hold for the Windows
// implementation; the C++ POSIX build stubs the fast path out).
// ---------------------------------------------------------------------------

fn read_disk_at(path: &Path, off: u64, buf: &mut [u8]) {
    let mut f = File::open(path).expect("open for disk verify");
    f.seek(SeekFrom::Start(off)).expect("seek");
    f.read_exact(buf).expect("read_exact");
}

#[test]
fn fast_save_512mb_dirty_pages() {
    let dir = test_dir("fast");
    let path_big = dir.join("big.bin");
    let path_dst = dir.join("dst.bin");
    const SZ: u64 = 512 * 1024 * 1024;

    make_sparse(&path_big, SZ);

    let a: [u8; 4] = [0xDE, 0xAD, 0xBE, 0xEF];
    let b: [u8; 8] = [1, 2, 3, 4, 5, 6, 7, 8];
    let c: [u8; 1] = [0x5A];

    let mut m = HexFileModel::new();
    assert!(m.open(&path_big), "fast save: open 512 MB");
    m.begin_undo();
    m.write(0, &a);
    m.write(12345, &b);
    m.write(SZ - 1, &c);
    m.end_undo();
    assert!(m.is_modified(), "fast save: modified after edits");

    let t0 = Instant::now();
    assert!(m.save(None), "fast save: save succeeds");
    println!(
        "512 MB overwrite-only save (dirty pages) took {:.2} ms",
        t0.elapsed().as_secs_f64() * 1000.0
    );
    assert!(m.last_save_was_fast(), "fast save: fast path taken");
    assert!(!m.is_modified(), "fast save: modified cleared");
    assert_eq!(m.size(), SZ, "fast save: size unchanged");

    // In-memory read-back.
    let mut rb = [0u8; 8];
    m.read(0, &mut rb[..4]);
    assert_eq!(&rb[..4], &a, "fast save: head read-back");
    m.read(12345, &mut rb);
    assert_eq!(rb, b, "fast save: middle read-back");
    m.read(SZ - 1, &mut rb[..1]);
    assert_eq!(rb[0], 0x5A, "fast save: tail read-back");
    m.close();

    // Independent disk verification (not the model's in-memory view).
    let mut d = [0u8; 8];
    read_disk_at(&path_big, 0, &mut d[..4]);
    assert_eq!(&d[..4], &a, "fast save: disk head");
    read_disk_at(&path_big, 12345, &mut d);
    assert_eq!(d, b, "fast save: disk middle");
    read_disk_at(&path_big, SZ - 1, &mut d[..1]);
    assert_eq!(d[0], 0x5A, "fast save: disk tail");
    let mut dz = [0xFFu8; 16];
    read_disk_at(&path_big, 4096 * 10, &mut dz);
    assert!(dz.iter().all(|&x| x == 0), "fast save: untouched region stays zero");

    // Comparison: save-as takes the full-rewrite path.
    assert!(m.open(&path_big), "fast save: reopen for save-as");
    m.begin_undo();
    m.write(0, &a);
    m.end_undo();
    let t0 = Instant::now();
    assert!(m.save(Some(&path_dst)), "fast save: save-as succeeds");
    println!(
        "512 MB save-as (full rewrite) took {:.2} ms",
        t0.elapsed().as_secs_f64() * 1000.0
    );
    assert!(!m.last_save_was_fast(), "save-as must not use the fast path");
    m.close();
    let _ = std::fs::remove_file(&path_dst);

    // Switch off: the same overwrite-only save must take the full rewrite.
    assert!(m.open(&path_big), "fast save: reopen for switch-off test");
    m.set_fast_save_enabled(false);
    m.begin_undo();
    m.write(0, &a);
    m.end_undo();
    assert!(m.save(None), "fast save: save with switch off succeeds");
    assert!(!m.last_save_was_fast(), "switch off: fast path not taken");
    m.close();

    // Switch on: fast path again.
    assert!(m.open(&path_big), "fast save: reopen for switch-on test");
    m.set_fast_save_enabled(true);
    m.begin_undo();
    m.write(0, &a);
    m.end_undo();
    assert!(m.save(None), "fast save: save with switch on succeeds");
    assert!(m.last_save_was_fast(), "switch on: fast path taken");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

// ---------------------------------------------------------------------------
// Targeted edge cases
// ---------------------------------------------------------------------------

#[test]
fn read_only_rejects_all_writes() {
    let dir = test_dir("ro");
    let path = dir.join("ro.bin");
    make_file(&path, 8192, 7);
    let before = read_whole_file(&path);

    let mut m = HexFileModel::new();
    assert!(m.open(&path));
    m.set_read_only(true);
    assert!(m.is_read_only());
    assert!(!m.write(0, &[1, 2, 3]), "write rejected");
    assert!(!m.insert(0, &[1]), "insert rejected");
    assert!(!m.delete(0, 4), "delete rejected");
    assert!(!m.truncate(10), "truncate rejected");
    assert!(!m.is_modified(), "no modification recorded");
    compare_full(&m, &before).expect("content untouched");
    m.set_read_only(false);
    assert!(m.write(0, &[9]), "write works after read-only cleared");
    assert_eq!(m.at(0), 9);
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn create_new_then_save() {
    let dir = test_dir("new");
    let path = dir.join("created.bin");

    let mut m = HexFileModel::new();
    assert!(m.create_new(Path::new("Untitled"), 0));
    assert!(m.is_open());
    assert_eq!(m.size(), 0);
    assert!(!m.is_modified(), "empty new model is unmodified");
    // Save with no save path set must fail (host must save-as first).
    assert!(!m.save(None), "save without a path fails");

    m.begin_undo();
    assert!(m.write(0, b"hello"));
    assert!(m.insert(5, b" world"));
    m.end_undo();
    assert_eq!(m.size(), 11);
    assert!(m.save(Some(&path)), "save-as the new model");
    assert!(!m.is_modified());
    assert_eq!(read_whole_file(&path), b"hello world");
    m.close();

    // create_new with an initial size: zero-filled insert-backed stream.
    assert!(m.create_new(Path::new("Untitled2"), 100));
    assert_eq!(m.size(), 100);
    assert!(m.is_modified(), "init_size > 0 marks the model modified");
    let mut buf = [0xFFu8; 100];
    assert_eq!(m.read(0, &mut buf), 100);
    assert!(buf.iter().all(|&x| x == 0), "initial content is zeros");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn undo_group_cap_trims_to_200() {
    let dir = test_dir("cap");
    let path = dir.join("cap.bin");
    make_file(&path, 64, 3);

    let mut m = HexFileModel::new();
    assert!(m.open(&path));
    // 250 single-byte groups; only the newest 200 may be undoable.
    for i in 0..250u64 {
        m.begin_undo();
        m.write(0, &[i as u8]);
        m.end_undo();
    }
    let mut n = 0;
    while m.undo() {
        n += 1;
    }
    assert_eq!(n, 200, "undo stack capped at 200 groups");
    // After 200 undos the byte equals the value written by group 50 (0-based
    // 49): groups 0..50 remain un-undone, last applied write was i=49.
    assert_eq!(m.at(0), 49, "oldest 50 groups were trimmed, not undone");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn large_delete_undo_restores_bytes_after_cpp_fix() {
    // BEHAVIOUR CHANGED 2026-12-09 with the C++ fix: the C++ original used
    // to store no data in the undo record for deletes over 1 MB, so Undo
    // popped the group but restored nothing (silent data loss). The C++
    // model now keeps the removed piece references in the DEL record and
    // restores the range byte-exactly; this port always snapshots the
    // deleted bytes, which has the same fixed behaviour. This test replaces
    // the old one that locked in the buggy no-op undo.
    let dir = test_dir("bigdel");
    let path = dir.join("bigdel.bin");
    let n = 2 * 1024 * 1024usize;
    make_file(&path, n, 99);
    let original = read_whole_file(&path);

    let mut m = HexFileModel::new();
    assert!(m.open(&path));
    let del_len = 1536 * 1024u64; // 1.5 MB > the old 1 MB snapshot limit
    m.begin_undo();
    assert!(m.delete(0, del_len));
    m.end_undo();
    let after_delete_len = n as u64 - del_len;
    assert_eq!(m.size(), after_delete_len);
    let mut after = vec![0u8; after_delete_len as usize];
    assert_eq!(m.read(0, &mut after), after_delete_len);
    assert_eq!(after, original[del_len as usize..], "delete applied");

    assert!(m.undo(), "undo returns true (group exists)");
    assert_eq!(m.size(), n as u64, "undo restores the size");
    let mut now = vec![0u8; n];
    assert_eq!(m.read(0, &mut now), n as u64);
    assert_eq!(now, original, "undo restores the deleted bytes byte-exactly");

    assert!(m.redo(), "redo returns true");
    assert_eq!(m.size(), after_delete_len, "redo re-deletes");
    let mut again = vec![0u8; after_delete_len as usize];
    m.read(0, &mut again);
    assert_eq!(again, after, "redo restores the post-delete state");
    m.close();

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn ffi_smoke() {
    use hexcore::ffi::*;
    use std::ffi::CString;

    let dir = test_dir("ffi");
    let path = dir.join("ffi.bin");
    make_file(&path, 4096, 5);
    let cpath = CString::new(path.to_str().unwrap()).unwrap();

    unsafe {
        let m = hex_model_new();
        assert!(!m.is_null());
        assert_eq!(hex_model_open(m, cpath.as_ptr()), 1);
        assert_eq!(hex_model_size(m), 4096);
        assert_eq!(hex_model_original_size(m), 4096);
        assert_eq!(hex_model_is_modified(m), 0);

        hex_model_begin_undo(m);
        let data: [u8; 3] = [0xAA, 0xBB, 0xCC];
        assert_eq!(hex_model_write(m, 10, data.as_ptr(), 3), 1);
        hex_model_end_undo(m);
        assert_eq!(hex_model_is_modified(m), 1);
        assert_eq!(hex_model_at(m, 10), 0xAA);
        assert_eq!(hex_model_can_undo(m), 1);
        assert_eq!(hex_model_undo(m), 1);
        assert_eq!(hex_model_can_redo(m), 1);
        assert_eq!(hex_model_redo(m), 1);
        assert_eq!(hex_model_at(m, 11), 0xBB);

        // Save in place (small file: full rewrite path).
        assert_eq!(hex_model_save(m, std::ptr::null()), 1);
        assert_eq!(hex_model_is_modified(m), 0);
        assert_eq!(hex_model_last_save_was_fast(m), 0);

        // Path getter: query length, then fetch.
        let need = hex_model_path(m, std::ptr::null_mut(), 0);
        assert_eq!(need as usize, path.to_str().unwrap().len());
        let mut buf = vec![0i8; need as usize + 1];
        let wrote = hex_model_path(m, buf.as_mut_ptr(), buf.len() as u64);
        assert_eq!(wrote, need);

        // Null-handle safety.
        assert_eq!(hex_model_size(std::ptr::null()), 0);
        assert_eq!(hex_model_undo(std::ptr::null_mut()), 0);

        hex_model_close(m);
        hex_model_free(m);
    }

    let _ = std::fs::remove_dir_all(&dir);
}
