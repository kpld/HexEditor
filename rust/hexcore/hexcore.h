/*
 * hexcore.h - C ABI for the Rust port of HexEditor's HexFileModel.
 *
 * The model: a read-only mmap of the base file, a 4 KB page overlay for
 * overwrites, a piece table for inserts/deletes, and a grouped undo log.
 * Opening a file of any size is O(1); mid-file edits never move data.
 *
 * Conventions:
 *   - Paths are UTF-8, NUL-terminated `const char*` (the C++ API uses wide
 *     strings; this ABI standardises on UTF-8). A NULL path is only
 *     meaningful for hex_model_save, where it selects the current save
 *     path. Non-UTF-8 paths are rejected.
 *   - Functions returning int return 1 for true / success, 0 otherwise.
 *   - A NULL model handle is always safe: getters return 0 and mutators
 *     do nothing / return 0.
 *   - Handles are owned by the caller: create with hex_model_new, release
 *     with hex_model_free. A handle must not be shared between threads
 *     without external synchronisation.
 */
#ifndef HEXCORE_H
#define HEXCORE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct HexModel HexModel;

/* Lifecycle ------------------------------------------------------------ */
HexModel *hex_model_new(void);
void      hex_model_free(HexModel *m);
int       hex_model_open(HexModel *m, const char *path);
void      hex_model_close(HexModel *m);
/* Create an unsaved in-memory model; `name` is a display name. */
int       hex_model_create_new(HexModel *m, const char *name, uint64_t init_size);

/* Accessors ------------------------------------------------------------ */
int      hex_model_is_open(const HexModel *m);
uint64_t hex_model_size(const HexModel *m);           /* logical stream size */
uint64_t hex_model_original_size(const HexModel *m);  /* size of the base file */
int      hex_model_is_modified(const HexModel *m);
int      hex_model_is_read_only(const HexModel *m);
void     hex_model_set_read_only(HexModel *m, int b);
int      hex_model_is_fast_save_enabled(const HexModel *m);
void     hex_model_set_fast_save_enabled(HexModel *m, int b);
/* 1 if the last successful save used the dirty-page fast path. */
int      hex_model_last_save_was_fast(const HexModel *m);
/* Copy the model's path (UTF-8) into buf, NUL-terminated. Returns the full
 * byte length of the path excluding the terminator; pass NULL/0 to query
 * the required size. */
uint64_t hex_model_path(const HexModel *m, char *buf, uint64_t buf_len);
uint64_t hex_model_save_path(const HexModel *m, char *buf, uint64_t buf_len);

/* Data access ------------------------------------------------------------ */
/* Returns the number of bytes actually read (0 at/past the end). */
uint64_t hex_model_read(const HexModel *m, uint64_t pos, uint8_t *buf, uint64_t len);
/* Single byte; 0 when out of range. */
uint8_t  hex_model_at(const HexModel *m, uint64_t pos);
/* Overwrite; writing at/past the tail extends the stream, zero-filling
 * any gap. Rejected (0) in read-only mode. */
int      hex_model_write(HexModel *m, uint64_t pos, const uint8_t *data, uint64_t len);
int      hex_model_insert(HexModel *m, uint64_t pos, const uint8_t *data, uint64_t len);
int      hex_model_delete(HexModel *m, uint64_t pos, uint64_t len);
/* Shrink-only; truncating to >= current size is a no-op returning 1. */
int      hex_model_truncate(HexModel *m, uint64_t new_size);

/* Undo / redo ------------------------------------------------------------ */
/* Operations between begin/end form one undo group (max 200 groups).
 * Operations performed outside a group are not recorded. */
void     hex_model_begin_undo(HexModel *m);
void     hex_model_end_undo(HexModel *m);
int      hex_model_undo(HexModel *m);
int      hex_model_redo(HexModel *m);
int      hex_model_can_undo(const HexModel *m);
int      hex_model_can_redo(const HexModel *m);

/* Debug ------------------------------------------------------------------ */
/* Render the piece table in the C++ HexFileModel::DumpSegs printf format.
 * Same buffer convention as hex_model_path: returns the full byte length
 * excluding the terminator; pass NULL/0 to query the required size. */
uint64_t hex_model_dump_segs(const HexModel *m, char *buf, uint64_t buf_len);

/* Save ------------------------------------------------------------------- */
/* Save to `path`, or to the current save path when `path` is NULL.
 * On success the saved file is re-opened and the edit history cleared. */
int      hex_model_save(HexModel *m, const char *path);

#ifdef __cplusplus
}
#endif

#endif /* HEXCORE_H */
