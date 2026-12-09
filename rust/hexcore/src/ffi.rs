//! C ABI for the hexcore model: an opaque `HexModel` handle plus plain
//! functions mirroring the C++ `HexFileModel` API. Declared in `hexcore.h`.
//!
//! Conventions:
//! - Paths are UTF-8 `const char*` (the C++ API uses wide strings; the ABI
//!   standardises on UTF-8). A null path pointer is only meaningful for
//!   `hex_model_save`, where it selects the current save path.
//! - Functions returning `int` return 1 for true / success, 0 otherwise.
//! - A null model handle is always safe: getters return 0, mutators no-op
//!   or return 0.

use std::ffi::CStr;
use std::os::raw::c_char;
use std::path::{Path, PathBuf};
use std::ptr;

use crate::HexFileModel;

/// Opaque handle; on the Rust side this is the core model type itself.
pub type HexModel = HexFileModel;

fn path_from_c(s: *const c_char) -> Option<PathBuf> {
    if s.is_null() {
        return None;
    }
    let cstr = unsafe { CStr::from_ptr(s) };
    let text = cstr.to_str().ok()?; // ABI paths must be valid UTF-8
    Some(PathBuf::from(text))
}

fn as_ref<'a>(m: *const HexModel) -> Option<&'a HexFileModel> {
    if m.is_null() {
        None
    } else {
        Some(unsafe { &*m })
    }
}

fn as_mut<'a>(m: *mut HexModel) -> Option<&'a mut HexFileModel> {
    if m.is_null() {
        None
    } else {
        Some(unsafe { &mut *m })
    }
}

fn b2i(b: bool) -> i32 {
    if b {
        1
    } else {
        0
    }
}

/// Copy bytes into a caller buffer, NUL-terminating when the buffer is
/// non-null with room for at least the terminator. Returns the full byte
/// length of the source (excluding the terminator), so callers can size a
/// buffer with a first call passing NULL / 0.
fn write_bytes_to_buf(bytes: &[u8], buf: *mut c_char, buf_len: u64) -> u64 {
    if !buf.is_null() && buf_len > 0 {
        let cap = (buf_len - 1) as usize;
        let n = cap.min(bytes.len());
        unsafe {
            ptr::copy_nonoverlapping(bytes.as_ptr(), buf as *mut u8, n);
            *buf.add(n) = 0;
        }
    }
    bytes.len() as u64
}

/// Copy a path's UTF-8 bytes into a caller buffer (see `write_bytes_to_buf`).
fn write_path_to_buf(path: &Path, buf: *mut c_char, buf_len: u64) -> u64 {
    let text = path.to_string_lossy();
    write_bytes_to_buf(text.as_bytes(), buf, buf_len)
}

// -- lifecycle ---------------------------------------------------------------

#[no_mangle]
pub extern "C" fn hex_model_new() -> *mut HexModel {
    Box::into_raw(Box::new(HexFileModel::new()))
}

/// # Safety
/// `m` must be null or a handle returned by `hex_model_new` that has not
/// already been freed.
#[no_mangle]
pub unsafe extern "C" fn hex_model_free(m: *mut HexModel) {
    if !m.is_null() {
        drop(Box::from_raw(m));
    }
}

/// # Safety
/// `path` must be null or point to a valid NUL-terminated UTF-8 string.
#[no_mangle]
pub unsafe extern "C" fn hex_model_open(m: *mut HexModel, path: *const c_char) -> i32 {
    let model = match as_mut(m) {
        Some(x) => x,
        None => return 0,
    };
    match path_from_c(path) {
        Some(p) => b2i(model.open(&p)),
        None => 0,
    }
}

#[no_mangle]
pub extern "C" fn hex_model_close(m: *mut HexModel) {
    if let Some(model) = as_mut(m) {
        model.close();
    }
}

/// # Safety
/// `name` must be null or point to a valid NUL-terminated UTF-8 string.
/// (Null mirrors the C++ `CreateNew(NULL)` failure.)
#[no_mangle]
pub unsafe extern "C" fn hex_model_create_new(
    m: *mut HexModel,
    name: *const c_char,
    init_size: u64,
) -> i32 {
    let model = match as_mut(m) {
        Some(x) => x,
        None => return 0,
    };
    match path_from_c(name) {
        Some(p) => b2i(model.create_new(&p, init_size)),
        None => 0,
    }
}

// -- accessors -----------------------------------------------------------------

#[no_mangle]
pub extern "C" fn hex_model_is_open(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.is_open()))
}

#[no_mangle]
pub extern "C" fn hex_model_size(m: *const HexModel) -> u64 {
    as_ref(m).map_or(0, |x| x.size())
}

#[no_mangle]
pub extern "C" fn hex_model_original_size(m: *const HexModel) -> u64 {
    as_ref(m).map_or(0, |x| x.original_size())
}

#[no_mangle]
pub extern "C" fn hex_model_is_modified(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.is_modified()))
}

#[no_mangle]
pub extern "C" fn hex_model_is_read_only(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.is_read_only()))
}

#[no_mangle]
pub extern "C" fn hex_model_set_read_only(m: *mut HexModel, b: i32) {
    if let Some(model) = as_mut(m) {
        model.set_read_only(b != 0);
    }
}

#[no_mangle]
pub extern "C" fn hex_model_is_fast_save_enabled(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.is_fast_save_enabled()))
}

#[no_mangle]
pub extern "C" fn hex_model_set_fast_save_enabled(m: *mut HexModel, b: i32) {
    if let Some(model) = as_mut(m) {
        model.set_fast_save_enabled(b != 0);
    }
}

#[no_mangle]
pub extern "C" fn hex_model_last_save_was_fast(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.last_save_was_fast()))
}

/// # Safety
/// `buf` must be null or writable for `buf_len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_path(
    m: *const HexModel,
    buf: *mut c_char,
    buf_len: u64,
) -> u64 {
    match as_ref(m) {
        Some(x) => write_path_to_buf(x.path(), buf, buf_len),
        None => 0,
    }
}

/// # Safety
/// `buf` must be null or writable for `buf_len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_save_path(
    m: *const HexModel,
    buf: *mut c_char,
    buf_len: u64,
) -> u64 {
    match as_ref(m) {
        Some(x) => write_path_to_buf(&x.save_path(), buf, buf_len),
        None => 0,
    }
}

// -- data access -----------------------------------------------------------------

/// # Safety
/// `buf` must be null (returns 0, mirroring the C++ null-buffer check) or
/// writable for `len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_read(
    m: *const HexModel,
    pos: u64,
    buf: *mut u8,
    len: u64,
) -> u64 {
    let model = match as_ref(m) {
        Some(x) => x,
        None => return 0,
    };
    if buf.is_null() {
        return 0;
    }
    let slice = std::slice::from_raw_parts_mut(buf, len as usize);
    model.read(pos, slice)
}

#[no_mangle]
pub extern "C" fn hex_model_at(m: *const HexModel, pos: u64) -> u8 {
    as_ref(m).map_or(0, |x| x.at(pos))
}

/// # Safety
/// `data` must be readable for `len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_write(
    m: *mut HexModel,
    pos: u64,
    data: *const u8,
    len: u64,
) -> i32 {
    let model = match as_mut(m) {
        Some(x) => x,
        None => return 0,
    };
    if data.is_null() {
        return 0;
    }
    let slice = std::slice::from_raw_parts(data, len as usize);
    b2i(model.write(pos, slice))
}

/// # Safety
/// `data` must be readable for `len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_insert(
    m: *mut HexModel,
    pos: u64,
    data: *const u8,
    len: u64,
) -> i32 {
    let model = match as_mut(m) {
        Some(x) => x,
        None => return 0,
    };
    if data.is_null() {
        return 0;
    }
    let slice = std::slice::from_raw_parts(data, len as usize);
    b2i(model.insert(pos, slice))
}

#[no_mangle]
pub extern "C" fn hex_model_delete(m: *mut HexModel, pos: u64, len: u64) -> i32 {
    as_mut(m).map_or(0, |x| b2i(x.delete(pos, len)))
}

#[no_mangle]
pub extern "C" fn hex_model_truncate(m: *mut HexModel, new_size: u64) -> i32 {
    as_mut(m).map_or(0, |x| b2i(x.truncate(new_size)))
}

// -- undo / redo -------------------------------------------------------------------

#[no_mangle]
pub extern "C" fn hex_model_begin_undo(m: *mut HexModel) {
    if let Some(model) = as_mut(m) {
        model.begin_undo();
    }
}

#[no_mangle]
pub extern "C" fn hex_model_end_undo(m: *mut HexModel) {
    if let Some(model) = as_mut(m) {
        model.end_undo();
    }
}

#[no_mangle]
pub extern "C" fn hex_model_undo(m: *mut HexModel) -> i32 {
    as_mut(m).map_or(0, |x| b2i(x.undo()))
}

#[no_mangle]
pub extern "C" fn hex_model_redo(m: *mut HexModel) -> i32 {
    as_mut(m).map_or(0, |x| b2i(x.redo()))
}

#[no_mangle]
pub extern "C" fn hex_model_can_undo(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.can_undo()))
}

#[no_mangle]
pub extern "C" fn hex_model_can_redo(m: *const HexModel) -> i32 {
    as_ref(m).map_or(0, |x| b2i(x.can_redo()))
}

// -- debug -----------------------------------------------------------------------------

/// Render the piece table in the C++ `HexFileModel::DumpSegs` printf format
/// (UTF-8 text, lines separated by '\n'). Same buffer convention as
/// `hex_model_path`: returns the full byte length excluding the terminator.
///
/// # Safety
/// `buf` must be null or writable for `buf_len` bytes.
#[no_mangle]
pub unsafe extern "C" fn hex_model_dump_segs(
    m: *const HexModel,
    buf: *mut c_char,
    buf_len: u64,
) -> u64 {
    match as_ref(m) {
        Some(x) => write_bytes_to_buf(x.dump_segs().as_bytes(), buf, buf_len),
        None => 0,
    }
}

// -- save ----------------------------------------------------------------------------

/// # Safety
/// `path` must be null (save to the current save path) or point to a valid
/// NUL-terminated UTF-8 string.
#[no_mangle]
pub unsafe extern "C" fn hex_model_save(m: *mut HexModel, path: *const c_char) -> i32 {
    let model = match as_mut(m) {
        Some(x) => x,
        None => return 0,
    };
    if path.is_null() {
        return b2i(model.save(None));
    }
    match path_from_c(path) {
        Some(p) => b2i(model.save(Some(&p))),
        None => 0,
    }
}
