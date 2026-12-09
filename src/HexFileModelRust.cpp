//
// HexFileModelRust - hexmodel::HexFileModel 的 Rust 内核实现（可选）
//
// 与 HexFileModel.cpp 二选一编译（CMake 选项 HEXEDITOR_USE_RUST_CORE）：
// 本文件实现 HexFileModel.h 声明的同一套类 API，内部把每个操作转发给
// rust/hexcore 的 C ABI（hexcore.h），类本身只做三件事：
//   1. 持有不透明的 HexModel* 句柄（经一张 this -> handle 注册表关联，
//      因为类布局由 HexFileModel.h 固定，没有多余的成员槽位）；
//   2. wchar_t 路径与 UTF-8 之间的转换（ABI 统一用 UTF-8）；
//   3. 把 Rust 侧状态同步回头文件里 inline 访问器直接读取的成员
//      （m_bOpen / m_size / m_bModified / m_strPath / m_strSavePath /
//      m_undoStack / m_redoStack 的空与非空 / m_mmap 的大小）。
//      SetReadOnly / SetFastSaveEnabled 在头文件里是 inline 的，只写
//      C++ 成员，所以写操作转发前先把这两个标志推给 Rust 侧。
//
// 同步逻辑写成宏在成员函数体内展开：头文件不能改，没法给类新增私有
// 辅助函数，而自由函数又访问不到私有成员。
//
// MappedFile 在此只是一个「垫片」：OriginalSize() 在头文件里 inline 读
// m_mmap.Size()，垫片的 Open 只 stat 文件大小、不真正 mmap（数据全程
// 由 Rust 内核的映射提供）。Data() 因此恒为 NULL —— 模型之外没有任何
// 代码调用它（已核查），模型内部也不再使用。
//
#include "HexFileModel.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <vector>

#include "hexcore.h"

#ifndef _WIN32
#include <sys/stat.h>
#endif

namespace hexmodel
{

// ---------------------------------------------------------------------------
// wchar_t <-> UTF-8 转换（与 HexFileModel.cpp 的 Narrow 同一套规则）
// ---------------------------------------------------------------------------
#ifdef _WIN32
static std::string WideToUtf8(const std::wstring &s)
{
    if (s.empty())
        return std::string();
    int n = WideCharToMultiByte(CP_UTF8, 0, s.c_str(), (int)s.size(), NULL, 0, NULL, NULL);
    std::string out;
    out.resize(n > 0 ? n : 0);
    if (n > 0)
        WideCharToMultiByte(CP_UTF8, 0, s.c_str(), (int)s.size(), &out[0], n, NULL, NULL);
    return out;
}

static std::wstring Utf8ToWide(const std::string &s)
{
    if (s.empty())
        return std::wstring();
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), NULL, 0);
    std::wstring out;
    out.resize(n > 0 ? n : 0);
    if (n > 0)
        MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), &out[0], n);
    return out;
}
#else
static std::string WideToUtf8(const std::wstring &s)
{
    // POSIX 的 wchar_t 为 4 字节（UTF-32 码点），手写转换，不依赖 locale。
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); i++)
    {
        uint32_t cp = static_cast<uint32_t>(s[i]);
        if (cp < 0x80)
        {
            out.push_back(static_cast<char>(cp));
        }
        else if (cp < 0x800)
        {
            out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
        else if (cp < 0x10000)
        {
            out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
        else if (cp < 0x110000)
        {
            out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
        else
        {
            out.push_back('?'); // 非法码点
        }
    }
    return out;
}

static std::wstring Utf8ToWide(const std::string &s)
{
    std::wstring out;
    out.reserve(s.size());
    size_t i = 0;
    while (i < s.size())
    {
        unsigned char c = static_cast<unsigned char>(s[i]);
        uint32_t cp;
        size_t n; // 本码点的字节数
        if (c < 0x80)
        {
            cp = c;
            n = 1;
        }
        else if ((c & 0xE0) == 0xC0)
        {
            cp = c & 0x1F;
            n = 2;
        }
        else if ((c & 0xF0) == 0xE0)
        {
            cp = c & 0x0F;
            n = 3;
        }
        else if ((c & 0xF8) == 0xF0)
        {
            cp = c & 0x07;
            n = 4;
        }
        else
        {
            out.push_back(L'?'); // 非法起始字节
            i++;
            continue;
        }
        if (i + n > s.size())
        {
            out.push_back(L'?'); // 截断的多字节序列
            break;
        }
        bool ok = true;
        for (size_t k = 1; k < n; k++)
        {
            unsigned char cc = static_cast<unsigned char>(s[i + k]);
            if ((cc & 0xC0) != 0x80)
            {
                ok = false;
                break;
            }
            cp = (cp << 6) | (cc & 0x3F);
        }
        if (!ok || cp >= 0x110000)
        {
            out.push_back(L'?');
            i++;
            continue;
        }
        out.push_back(static_cast<wchar_t>(cp));
        i += n;
    }
    return out;
}
#endif

// ---------------------------------------------------------------------------
// this -> HexModel* 句柄注册表
// 类布局由头文件固定、没有空闲成员槽位，句柄只能放在类外关联。
// 模型对象在应用里按指针持有（每标签一个），从不拷贝，注册表足够安全；
// 加锁是因为 HexSearch 的后台线程会与 UI 线程同时调用 Read/At。
// ---------------------------------------------------------------------------
namespace
{
std::mutex &RegistryMutex()
{
    static std::mutex m;
    return m;
}

std::map<const HexFileModel *, HexModel *> &Registry()
{
    static std::map<const HexFileModel *, HexModel *> r;
    return r;
}

HexModel *HandleOf(const HexFileModel *self)
{
    std::lock_guard<std::mutex> lock(RegistryMutex());
    std::map<const HexFileModel *, HexModel *>::const_iterator it = Registry().find(self);
    return it == Registry().end() ? NULL : it->second;
}

void RegisterHandle(const HexFileModel *self, HexModel *h)
{
    std::lock_guard<std::mutex> lock(RegistryMutex());
    Registry()[self] = h;
}

HexModel *UnregisterHandle(const HexFileModel *self)
{
    std::lock_guard<std::mutex> lock(RegistryMutex());
    std::map<const HexFileModel *, HexModel *>::iterator it = Registry().find(self);
    if (it == Registry().end())
        return NULL;
    HexModel *h = it->second;
    Registry().erase(it);
    return h;
}

// 从 ABI 取回一条 UTF-8 路径并转成宽串（两段式：先问长度再取内容）
std::wstring FetchWidePath(uint64_t (*getter)(const HexModel *, char *, uint64_t),
                           const HexModel *h)
{
    uint64_t n = getter(h, NULL, 0);
    if (n == 0)
        return std::wstring();
    std::vector<char> buf((size_t)n + 1, 0);
    getter(h, &buf[0], (uint64_t)buf.size());
    return Utf8ToWide(std::string(&buf[0], (size_t)n));
}
} // namespace

// 把 Rust 侧状态同步回头文件 inline 访问器直接读取的成员（在成员函数
// 体内展开）。不触碰 m_bReadOnly / m_bFastSaveEnabled：它们由 inline 的
// setter 写、getter 读，C++ 成员就是事实源，转发前由 PUSH_FLAGS 推给
// Rust（见下）。
#define SYNC_FROM_RUST()                                                                           \
    do                                                                                             \
    {                                                                                              \
        HexModel *_h = HandleOf(this);                                                             \
        m_bOpen = hex_model_is_open(_h) != 0;                                                      \
        m_size = hex_model_size(_h);                                                               \
        m_baseSize = hex_model_original_size(_h); /* 仅内部参考，非 inline 可见 */                 \
        m_bModified = hex_model_is_modified(_h) != 0;                                              \
        m_bLastSaveFast = hex_model_last_save_was_fast(_h) != 0;                                   \
        m_strPath = FetchWidePath(hex_model_path, _h);                                             \
        m_strSavePath = FetchWidePath(hex_model_save_path, _h);                                    \
        /* 撤销/重做栈在头文件里只以「空/非空」被 inline 观察，影子栈只同步空性 */                \
        if (hex_model_can_undo(_h))                                                                \
        {                                                                                          \
            if (m_undoStack.empty())                                                               \
                m_undoStack.push_back(UndoGroup());                                                \
        }                                                                                          \
        else                                                                                       \
        {                                                                                          \
            m_undoStack.clear();                                                                   \
        }                                                                                          \
        if (hex_model_can_redo(_h))                                                                \
        {                                                                                          \
            if (m_redoStack.empty())                                                               \
                m_redoStack.push_back(UndoGroup());                                                \
        }                                                                                          \
        else                                                                                       \
        {                                                                                          \
            m_redoStack.clear();                                                                   \
        }                                                                                          \
        /* m_mmap 垫片：让 OriginalSize()（inline 读 m_mmap.Size()）与 Rust 一致。                 \
           已打开且路径对应真实文件时 stat 刷新；新建模型的名字不是真实文件，                     \
           stat 失败保持 0，与原实现 OriginalSize()==0 一致。 */                                   \
        if (m_bOpen && !m_strPath.empty() && m_mmap.Size() != hex_model_original_size(_h))         \
        {                                                                                          \
            m_mmap.Close();                                                                        \
            m_mmap.Open(m_strPath.c_str());                                                        \
        }                                                                                          \
        if (!m_bOpen)                                                                              \
            m_mmap.Close();                                                                        \
    } while (0)

// SetReadOnly / SetFastSaveEnabled 是头文件 inline 函数，只改 C++ 成员，
// 转发层拦截不到；因此在每个受这两个标志影响的操作之前，先把成员值
// 推给 Rust，保证两侧判断一致（C++ 原实现里 Write 等直接读成员）。
#define PUSH_FLAGS()                                                                               \
    do                                                                                             \
    {                                                                                              \
        HexModel *_h = HandleOf(this);                                                             \
        hex_model_set_read_only(_h, m_bReadOnly ? 1 : 0);                                          \
        hex_model_set_fast_save_enabled(_h, m_bFastSaveEnabled ? 1 : 0);                           \
    } while (0)

// ---------------------------------------------------------------------------
// MappedFile 垫片：只维护文件大小（供头文件 inline 的 OriginalSize 读取）
// ---------------------------------------------------------------------------
MappedFile::MappedFile()
    : m_pData(NULL)
    , m_size(0)
#ifdef _WIN32
    , m_hFile(INVALID_HANDLE_VALUE)
    , m_hMapping(NULL)
#else
    , m_fd(-1)
#endif
    , m_bOk(false)
{
}

MappedFile::~MappedFile()
{
    Close();
}

bool MappedFile::Open(const wchar_t *pszPath)
{
    Close();
    if (!pszPath)
        return false;
#ifdef _WIN32
    HANDLE h = CreateFileW(pszPath, GENERIC_READ,
                           FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return false;
    LARGE_INTEGER li;
    bool ok = GetFileSizeEx(h, &li) != 0;
    CloseHandle(h);
    if (!ok)
        return false;
    m_size = (u64)li.QuadPart;
#else
    struct stat st;
    if (stat(WideToUtf8(pszPath).c_str(), &st) != 0)
        return false;
    m_size = (u64)st.st_size;
#endif
    m_bOk = true; // 注意：不做真实映射，m_pData 恒为 NULL
    return true;
}

void MappedFile::Close()
{
    m_pData = NULL;
#ifdef _WIN32
    m_hMapping = NULL;
    m_hFile = INVALID_HANDLE_VALUE;
#else
    m_fd = -1;
#endif
    m_size = 0;
    m_bOk = false;
}

// ---------------------------------------------------------------------------
// HexFileModel 转发层
// ---------------------------------------------------------------------------
HexFileModel::HexFileModel()
    : m_bOpen(false)
    , m_size(0)
    , m_baseSize(0)
    , m_bModified(false)
    , m_bReadOnly(false)
    , m_bFastSaveEnabled(true)
    , m_bLastSaveFast(false)
    , m_bInUndo(false)
    , m_bSuppress(false)
{
    RegisterHandle(this, hex_model_new());
}

HexFileModel::~HexFileModel()
{
    Close();
    hex_model_free(UnregisterHandle(this));
}

bool HexFileModel::Open(const wchar_t *pszPath)
{
    // 与原实现一致：先 Close，pszPath 为 NULL 时返回 false（模型已关闭）
    Close();
    if (!pszPath)
        return false;
    std::string u8 = WideToUtf8(pszPath);
    bool ok = hex_model_open(HandleOf(this), u8.c_str()) != 0;
    if (ok)
        m_bReadOnly = false; // 原实现 Open 会复位只读标志
    SYNC_FROM_RUST();
    return ok;
}

void HexFileModel::Close()
{
    hex_model_close(HandleOf(this));
    // 逐项镜像原实现 Close 的成员复位（它不复位只读/快速保存/上次保存标志）
    m_mmap.Close();
    m_strPath.clear();
    m_strSavePath.clear();
    m_size = 0;
    m_baseSize = 0;
    m_bModified = false;
    m_bOpen = false;
    m_overlay.clear();
    m_store.clear();
    m_pieces.clear();
    m_undoStack.clear();
    m_redoStack.clear();
    m_pending.clear();
}

bool HexFileModel::CreateNew(const wchar_t *pszName, u64 initSize)
{
    // 与原实现一致：先 Close，pszName 为 NULL 时返回 false
    Close();
    if (!pszName)
        return false;
    std::string u8 = WideToUtf8(pszName);
    bool ok = hex_model_create_new(HandleOf(this), u8.c_str(), initSize) != 0;
    SYNC_FROM_RUST();
    return ok;
}

u64 HexFileModel::Read(u64 pos, u8 *buf, u64 len) const
{
    return hex_model_read(HandleOf(this), pos, buf, len);
}

u8 HexFileModel::At(u64 pos) const
{
    return hex_model_at(HandleOf(this), pos);
}

bool HexFileModel::Write(u64 pos, const u8 *data, u64 len)
{
    PUSH_FLAGS();
    bool ok = hex_model_write(HandleOf(this), pos, data, len) != 0;
    SYNC_FROM_RUST();
    return ok;
}

bool HexFileModel::Insert(u64 pos, const u8 *data, u64 len)
{
    PUSH_FLAGS();
    bool ok = hex_model_insert(HandleOf(this), pos, data, len) != 0;
    SYNC_FROM_RUST();
    return ok;
}

bool HexFileModel::Delete(u64 pos, u64 len)
{
    PUSH_FLAGS();
    bool ok = hex_model_delete(HandleOf(this), pos, len) != 0;
    SYNC_FROM_RUST();
    return ok;
}

bool HexFileModel::Truncate(u64 newSize)
{
    PUSH_FLAGS();
    bool ok = hex_model_truncate(HandleOf(this), newSize) != 0;
    SYNC_FROM_RUST();
    return ok;
}

void HexFileModel::BeginUndo()
{
    hex_model_begin_undo(HandleOf(this));
    SYNC_FROM_RUST();
}

void HexFileModel::EndUndo()
{
    hex_model_end_undo(HandleOf(this));
    SYNC_FROM_RUST();
}

bool HexFileModel::Undo()
{
    bool ok = hex_model_undo(HandleOf(this)) != 0;
    SYNC_FROM_RUST();
    return ok;
}

bool HexFileModel::Redo()
{
    bool ok = hex_model_redo(HandleOf(this)) != 0;
    SYNC_FROM_RUST();
    return ok;
}

bool HexFileModel::Save(const wchar_t *pszPath)
{
    PUSH_FLAGS(); // 快速保存开关影响 Rust 侧 Save 的路径选择
    bool ok;
    if (pszPath)
    {
        std::string u8 = WideToUtf8(pszPath);
        ok = hex_model_save(HandleOf(this), u8.c_str()) != 0;
    }
    else
    {
        ok = hex_model_save(HandleOf(this), NULL) != 0;
    }
    SYNC_FROM_RUST();
    return ok;
}

void HexFileModel::DumpSegs() const
{
    // Rust 内核的 dump_segs 与原实现的 printf 格式逐字一致，经 ABI 取回
    // 整段文本后原样写到 stdout（原实现用 printf，这里等价）。
    const HexModel *h = HandleOf(this);
    uint64_t n = hex_model_dump_segs(h, NULL, 0);
    if (n == 0)
        return;
    std::vector<char> buf((size_t)n + 1, 0);
    hex_model_dump_segs(h, &buf[0], (uint64_t)buf.size());
    fwrite(&buf[0], 1, (size_t)n, stdout);
}

} // namespace hexmodel
