//
// 文件模型验证：用 std::vector<u8> 作参照模型，随机执行
// 覆盖写 / 插入 / 删除 / 截断，逐步对照整个逻辑流；再验证撤销/重做/保存。
//
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <vector>

#include "HexFileModel.h"

// 本文件直接使用 Win32 文件 API（_wfopen / CreateFileW / DeleteFileW 等）。
// Windows 下是系统头；非 Windows 下由 swinx 提供同名头（CMake 已把
// swinx/include 加入本目标的包含路径）。此前只靠 HexFileModel.h 在 _WIN32
// 下传递包含 windows.h，非 Windows 构建会报未声明——即各 workflow 注释里
// 说的“已知编译错误”。
#include <windows.h>

using namespace hexmodel;

static int g_fail = 0;

#define CHECK(cond, msg)                                           \
    do                                                             \
    {                                                              \
        if (!(cond))                                               \
        {                                                          \
            printf("FAIL: %s (%s:%d)\n", msg, __FILE__, __LINE__); \
            g_fail++;                                              \
        }                                                          \
        else                                                       \
        {                                                          \
            printf("ok  : %s\n", msg);                             \
        }                                                          \
    } while (0)

/** 参照模型：直接操作内存向量，语义与 HexFileModel 公开 API 一致 */
struct RefModel
{
    std::vector<u8> buf;
    void Write(u64 pos, const u8 *data, u64 len)
    {
        if (pos > buf.size())
            buf.resize(pos, 0);
        if (pos + len > buf.size())
            buf.resize(pos + len, 0);
        memcpy(&buf[pos], data, (size_t)len);
    }
    void Insert(u64 pos, const u8 *data, u64 len)
    {
        if (pos > buf.size())
            pos = buf.size();
        buf.insert(buf.begin() + pos, data, data + len);
    }
    void Delete(u64 pos, u64 len)
    {
        if (pos >= buf.size())
            return;
        if (len > buf.size() - pos)
            len = buf.size() - pos;
        buf.erase(buf.begin() + pos, buf.begin() + pos + len);
    }
};

static unsigned g_seed = 12345;
static unsigned rnd()
{
    g_seed = g_seed * 1103515245 + 12345;
    return (g_seed >> 16) & 0x7FFFFFFF;
}

static void makeFile(const wchar_t *path, size_t size, unsigned seed)
{
    FILE *fp = _wfopen(path, L"wb");
    unsigned s = seed;
    for (size_t i = 0; i < size; i++)
    {
        s = s * 1103515245 + 12345;
        fputc((s >> 16) & 0xFF, fp);
    }
    fclose(fp);
}

static void readWholeFile(const wchar_t *path, std::vector<u8> &out)
{
    out.clear();
    FILE *fp = _wfopen(path, L"rb");
    if (!fp)
        return;
    int c;
    while ((c = fgetc(fp)) != EOF)
        out.push_back((u8)c);
    fclose(fp);
}

/** 全流对照：模型逻辑流 vs 参照向量 */
static bool compareFull(HexFileModel &m, const std::vector<u8> &ref, int *pDiffPos = NULL)
{
    if (m.Size() != ref.size())
    {
        if (pDiffPos)
            *pDiffPos = -1;
        return false;
    }
    std::vector<u8> tmp(ref.size() ? ref.size() : 1);
    u64 got = m.Read(0, &tmp[0], ref.size());
    if (got != ref.size())
        return false;
    for (size_t i = 0; i < ref.size(); i++)
    {
        if (tmp[i] != ref[i])
        {
            if (pDiffPos)
                *pDiffPos = (int)i;
            return false;
        }
    }
    return true;
}

int wmain(int argc, wchar_t **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);

    const wchar_t *dir = L"D:\\tmp\\hexmodel_test";
    CreateDirectoryW(dir, NULL);
    wchar_t pathSrc[512], pathDst[512], pathBig[512];
    swprintf(pathSrc, 511, L"%s\\src.bin", dir);
    swprintf(pathDst, 511, L"%s\\dst.bin", dir);
    swprintf(pathBig, 511, L"%s\\big.bin", dir);
    DeleteFileW(pathDst);

    const size_t N = 4096 * 3 + 17; // 3 页多一点，强制跨页
    makeFile(pathSrc, N, 2024);

    HexFileModel m;
    RefModel ref;
    CHECK(m.Open(pathSrc), "打开文件");
    readWholeFile(pathSrc, ref.buf);
    CHECK(m.Size() == N, "大小正确");
    CHECK(compareFull(m, ref.buf), "打开后全流一致");
    CHECK(!m.IsModified(), "打开后未修改");

    // ------------------------------------------------------------------
    // 随机操作模糊测试：写 / 插入 / 删除 / 截断
    // ------------------------------------------------------------------
    int nWrites = 0, nInserts = 0, nDeletes = 0, nTruncs = 0, nGroups = 0;
    const int ROUNDS = 400;
    for (int r = 0; r < ROUNDS; r++)
    {
        int op = (int)(rnd() % 4);
        u64 size = m.Size();
        m.BeginUndo();
        nGroups++;
        switch (op)
        {
        case 0: { // 覆盖写（含越过文件尾）
            u8 v[16];
            for (int i = 0; i < 16; i++)
                v[i] = (u8)rnd();
            u64 len = 1 + rnd() % 12;
            u64 pos = size ? (u64)(rnd() % (size + 8)) : 0;
            if (pos > size)
                pos = size;
            bool bOk = m.Write(pos, v, len);
            ref.Write(pos, v, len);
            if (bOk)
                nWrites++;
            break;
        }
        case 1: { // 插入
            u8 v[24];
            for (int i = 0; i < 24; i++)
                v[i] = (u8)rnd();
            u64 len = 1 + rnd() % 20;
            u64 pos = size ? (u64)(rnd() % size) : 0;
            m.Insert(pos, v, len);
            ref.Insert(pos, v, len);
            nInserts++;
            break;
        }
        case 2: { // 删除
            if (size == 0)
                break;
            u64 pos = (u64)(rnd() % size);
            u64 len = 1 + rnd() % 64;
            m.Delete(pos, len);
            ref.Delete(pos, len);
            nDeletes++;
            break;
        }
        case 3: { // 截断（只缩不放，与 Truncate 语义一致）
            u64 newSize = (u64)(rnd() % (size + 32));
            m.Truncate(newSize);
            if (newSize < ref.buf.size())
                ref.buf.resize(newSize);
            nTruncs++;
            break;
        }
        }
        m.EndUndo();
        int diff = 0;
        bool bOkNow = compareFull(m, ref.buf, &diff);
        if (!bOkNow)
        {
            m.DumpSegs();
            int lo = diff - 8;
            if (lo < 0)
                lo = 0;
            printf("model:");
            for (int i = lo; i < lo + 24 && i < (int)m.Size(); i++)
                printf(" %02X", m.At((u64)i));
            printf("\nref  :");
            for (int i = lo; i < lo + 24 && i < (int)ref.buf.size(); i++)
                printf(" %02X", ref.buf[i]);
            printf("\n");
            printf("FAIL: 第 %d 轮(op=%d) 全流不一致，size=%llu/%u，首个差异 %d\n", r, op,
                   (unsigned long long)m.Size(), (unsigned)ref.buf.size(), diff);
            g_fail++;
            break;
        }
    }
    printf("模糊测试：写 %d、插 %d、删 %d、截断 %d，共 %d 组操作\n", nWrites, nInserts, nDeletes,
           nTruncs, nGroups);
    CHECK(g_fail == 0, "随机操作全流一致");
    CHECK(m.Size() == ref.buf.size(), "模糊测试后大小一致");

    // ------------------------------------------------------------------
    // 保存并逐字节校验（大压力段的结果）
    // ------------------------------------------------------------------
    std::vector<u8> finalContent = ref.buf;
    CHECK(m.Save(pathDst), "另存为（压力测试结果）");
    {
        std::vector<u8> disk;
        readWholeFile(pathDst, disk);
        CHECK(disk.size() == finalContent.size() &&
                  memcmp(&disk[0], &finalContent[0], disk.size()) == 0,
              "保存内容与最终逻辑流逐字节一致");
        CHECK(!m.IsModified(), "保存后清除修改标志");
    }
    m.Close();

    // ------------------------------------------------------------------
    // 撤销 / 重做阶段：重开原文件，做 120 组操作（小于撤销栈上限）
    // ------------------------------------------------------------------
    {
        HexFileModel m2;
        RefModel ref2;
        CHECK(m2.Open(pathSrc), "撤销阶段：重开原文件");
        readWholeFile(pathSrc, ref2.buf);
        std::vector<u8> initial = ref2.buf;
        const int R2 = 120;
        int nChanged = 0;
        for (int r = 0; r < R2; r++)
        {
            int op = (int)(rnd() % 4);
            u64 size = m2.Size();
            std::vector<u8> beforeOp = ref2.buf;
            m2.BeginUndo();
            switch (op)
            {
            case 0: {
                u8 v[16];
                for (int i = 0; i < 16; i++)
                    v[i] = (u8)rnd();
                u64 len = 1 + rnd() % 12;
                u64 pos = size ? (u64)(rnd() % (size + 8)) : 0;
                if (pos > size)
                    pos = size;
                m2.Write(pos, v, len);
                ref2.Write(pos, v, len);
                break;
            }
            case 1: {
                u8 v[24];
                for (int i = 0; i < 24; i++)
                    v[i] = (u8)rnd();
                u64 len = 1 + rnd() % 20;
                u64 pos = size ? (u64)(rnd() % size) : 0;
                m2.Insert(pos, v, len);
                ref2.Insert(pos, v, len);
                break;
            }
            case 2: {
                if (size == 0)
                    break;
                u64 pos = (u64)(rnd() % size);
                u64 len = 1 + rnd() % 64;
                m2.Delete(pos, len);
                ref2.Delete(pos, len);
                break;
            }
            case 3: {
                u64 newSize = (u64)(rnd() % (size + 32));
                m2.Truncate(newSize);
                if (newSize < ref2.buf.size())
                    ref2.buf.resize(newSize);
                break;
            }
            }
            m2.EndUndo();

            // 逐步校验：撤销后应回到操作前，重做后应回到操作后
            // 空操作（如 Truncate 到更大尺寸）不产生撤销记录，跳过
            std::vector<u8> afterOp = ref2.buf;
            if (afterOp == beforeOp)
            {
                // 空操作：不应产生撤销记录
            }
            else if (!m2.Undo())
            {
                printf("FAIL: 第 %d 步(op=%d) 有改动但无撤销记录\n", r, op);
                g_fail++;
                break;
            }
            else
            {
                nChanged++;
                if (!compareFull(m2, beforeOp))
                {
                    printf("FAIL: 第 %d 步(op=%d) 撤销后与操作前不一致 (size %llu/%u)\n", r, op,
                           (unsigned long long)m2.Size(), (unsigned)beforeOp.size());
                    g_fail++;
                    break;
                }
                if (!m2.Redo() || !compareFull(m2, afterOp))
                {
                    printf("FAIL: 第 %d 步(op=%d) 重做后与操作后不一致\n", r, op);
                    g_fail++;
                    break;
                }
            }
        }
        std::vector<u8> edited = ref2.buf;
        CHECK(compareFull(m2, edited), "撤销阶段：编辑结果一致");

        int nUndo = 0;
        while (m2.Undo())
            nUndo++;
        printf("    撤销 %d 次，size=%llu，初始 size=%u\n", nUndo,
               (unsigned long long)m2.Size(), (unsigned)initial.size());
        printf("    有效操作 %d 组，撤销 %d 次\n", nChanged, nUndo);
        CHECK(nUndo == nChanged, "撤销次数等于有效操作组数");
        CHECK(m2.Size() == initial.size(), "撤销后大小恢复");
        CHECK(compareFull(m2, initial), "撤销后内容与初始一致");
        CHECK(!m2.IsModified(), "撤销后未修改");

        int nRedo = 0;
        while (m2.Redo())
            nRedo++;
        CHECK(nRedo == nChanged, "重做次数等于有效操作组数");
        CHECK(compareFull(m2, edited), "重做后内容与最终一致");
        CHECK(m2.IsModified(), "重做后为已修改");
        m2.Close();
    }

    // 重新打开压力测试保存的文件，内容应保持不变
    CHECK(m.Open(pathDst), "重新打开保存后的文件");
    CHECK(compareFull(m, finalContent), "重新打开后内容一致");
    m.Close();


    // ------------------------------------------------------------------
    // 回归：>1MB 删除的撤销/重做。旧实现 Delete 只在 len <= 1MB 时快照
    // 被删字节，更大的删除撤销时恢复不出任何内容（数据丢失）。修复后 DEL
    // 记录保存被删区间的 Piece 引用，撤销应逐字节恢复、重做应再次删除。
    // ------------------------------------------------------------------
    {
        const size_t BN = 3 * 1024 * 1024 + 123; // 3MB 多一点
        makeFile(pathBig, BN, 777);
        HexFileModel m3;
        RefModel ref3;
        CHECK(m3.Open(pathBig), "大删除回归：打开 3MB 文件");
        readWholeFile(pathBig, ref3.buf);
        std::vector<u8> orig = ref3.buf;
        const u64 delPos = 512 * 1024;
        const u64 delLen = 2 * 1024 * 1024; // 2MB > 1MB 旧快照上限
        m3.BeginUndo();
        m3.Delete(delPos, delLen);
        m3.EndUndo();
        ref3.Delete(delPos, delLen);
        CHECK(compareFull(m3, ref3.buf), "大删除回归：删除后全流一致");
        CHECK(m3.Undo(), "大删除回归：撤销有记录");
        CHECK(compareFull(m3, orig), "大删除回归：撤销后逐字节恢复");
        CHECK(m3.Redo(), "大删除回归：重做有记录");
        CHECK(compareFull(m3, ref3.buf), "大删除回归：重做后全流一致");
        m3.Close();
        DeleteFileW(pathBig);
    }

    // ------------------------------------------------------------------
    // 大文件秒开
    // ------------------------------------------------------------------
    {
        const u64 BIG = 512ULL * 1024 * 1024; // 512MB
        HANDLE h = CreateFileW(pathBig, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                               FILE_ATTRIBUTE_NORMAL, NULL);
        if (h != INVALID_HANDLE_VALUE)
        {
            LARGE_INTEGER li;
            li.QuadPart = (LONGLONG)BIG;
            SetFilePointerEx(h, li, NULL, FILE_BEGIN);
            SetEndOfFile(h);
            CloseHandle(h);
        }
        clock_t t0 = clock();
        bool bOpen = m.Open(pathBig);
        clock_t t1 = clock();
        double ms = (double)(t1 - t0) * 1000.0 / CLOCKS_PER_SEC;
        printf("打开 %llu MB 用时 %.2f ms\n", (unsigned long long)(BIG >> 20), ms);
        CHECK(bOpen, "打开大文件");
        CHECK(m.Size() == BIG, "大文件大小正确");
        CHECK(ms < 1000.0, "大文件打开耗时 < 1 秒（mmap 秒开）");

        // 中部插入后立刻读回
        u8 pattern[5] = { 'S', 'O', 'U', 'I', '!' };
        m.BeginUndo();
        m.Insert(BIG / 2, pattern, 5);
        m.EndUndo();
        CHECK(m.Size() == BIG + 5, "大文件中部插入");
        u8 back[5] = { 0 };
        m.Read(BIG / 2, back, 5);
        CHECK(memcmp(back, pattern, 5) == 0, "大文件中部插入内容读回正确");
        u8 tail[8] = { 0 };
        u64 got = m.Read(m.Size() - 8, tail, 8);
        CHECK(got == 8, "读取文件尾部 8 字节");
        CHECK(m.Undo(), "大文件插入可撤销");
        CHECK(m.Size() == BIG, "撤销后大小恢复");
        m.Close();
        DeleteFileW(pathBig);
    }

    // ------------------------------------------------------------------
    // 快速保存：纯覆盖编辑只写脏页（>8MB 走 SaveOverwriteInPlace）
    // ------------------------------------------------------------------
    {
        const u64 SZ = 512ULL * 1024 * 1024; // 512MB
        HANDLE h = CreateFileW(pathBig, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                               FILE_ATTRIBUTE_NORMAL, NULL);
        if (h != INVALID_HANDLE_VALUE)
        {
            LARGE_INTEGER li;
            li.QuadPart = (LONGLONG)SZ;
            SetFilePointerEx(h, li, NULL, FILE_BEGIN);
            SetEndOfFile(h);
            CloseHandle(h);
        }
        CHECK(m.Open(pathBig), "快速保存：打开 512MB 文件");
        u8 a[4] = { 0xDE, 0xAD, 0xBE, 0xEF };
        u8 b[8] = { 1, 2, 3, 4, 5, 6, 7, 8 };
        u8 c[1] = { 0x5A };
        m.BeginUndo();
        m.Write(0, a, 4);
        m.Write(12345, b, 8);
        m.Write(SZ - 1, c, 1);
        m.EndUndo();
        CHECK(m.IsModified(), "快速保存：编辑后为已修改");

        ULONGLONG t0 = GetTickCount64();
        bool bSave = m.Save();
        ULONGLONG t1 = GetTickCount64();
        printf("512MB 纯覆盖保存（脏页回写）用时 %llu ms\n", (unsigned long long)(t1 - t0));
        CHECK(bSave, "快速保存：Save 成功");
        CHECK(m.LastSaveWasFast(), "快速保存：主保存走了脏页回写快速路径");
        CHECK(!m.IsModified(), "快速保存：保存后清除修改标志");
        CHECK(m.Size() == SZ, "快速保存：文件大小不变");

        // 内存视图读回
        u8 rb[8] = { 0 };
        m.Read(0, rb, 4);
        CHECK(memcmp(rb, a, 4) == 0, "快速保存：内存读回头部正确");
        m.Read(12345, rb, 8);
        CHECK(memcmp(rb, b, 8) == 0, "快速保存：内存读回中部正确");
        m.Read(SZ - 1, rb, 1);
        CHECK(rb[0] == 0x5A, "快速保存：内存读回尾部正确");
        m.Close();

        // 独立句柄直接读磁盘，确认不是内存假象
        HANDLE hr = CreateFileW(pathBig, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                                OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (hr != INVALID_HANDLE_VALUE)
        {
            DWORD rd = 0;
            LARGE_INTEGER li;
            li.QuadPart = 0;
            SetFilePointerEx(hr, li, NULL, FILE_BEGIN);
            u8 d0[4] = { 0 };
            ReadFile(hr, d0, 4, &rd, NULL);
            CHECK(rd == 4 && memcmp(d0, a, 4) == 0, "快速保存：磁盘独立校验头部");
            li.QuadPart = 12345;
            SetFilePointerEx(hr, li, NULL, FILE_BEGIN);
            u8 d1[8] = { 0 };
            ReadFile(hr, d1, 8, &rd, NULL);
            CHECK(rd == 8 && memcmp(d1, b, 8) == 0, "快速保存：磁盘独立校验中部");
            li.QuadPart = (LONGLONG)(SZ - 1);
            SetFilePointerEx(hr, li, NULL, FILE_BEGIN);
            u8 d2[1] = { 0 };
            ReadFile(hr, d2, 1, &rd, NULL);
            CHECK(rd == 1 && d2[0] == 0x5A, "快速保存：磁盘独立校验尾部");
            // 未修改区域应仍为 0
            li.QuadPart = 4096 * 10;
            SetFilePointerEx(hr, li, NULL, FILE_BEGIN);
            u8 d3[16] = { 0 };
            ReadFile(hr, d3, 16, &rd, NULL);
            bool bZero = true;
            for (int i = 0; i < 16; i++)
                if (d3[i] != 0)
                    bZero = false;
            CHECK(bZero, "快速保存：未修改区域保持原值");
            CloseHandle(hr);
        }

        // 对照：另存为走整文件重写（同样的 512MB，只改 1 个字节）
        DeleteFileW(pathDst);
        CHECK(m.Open(pathBig), "快速保存：重新打开用于对照");
        m.BeginUndo();
        m.Write(0, a, 4);
        m.EndUndo();
        ULONGLONG t2 = GetTickCount64();
        bool bSaveAs = m.Save(pathDst);
        ULONGLONG t3 = GetTickCount64();
        printf("512MB 另存为（整文件重写）用时 %llu ms\n", (unsigned long long)(t3 - t2));
        CHECK(bSaveAs, "快速保存：另存为成功");
        m.Close();
        DeleteFileW(pathDst);

        // 开关关闭：同样的纯覆盖也必须整文件重写
        CHECK(m.Open(pathBig), "快速保存：重新打开用于开关测试");
        m.SetFastSaveEnabled(false);
        m.BeginUndo();
        m.Write(0, a, 4);
        m.EndUndo();
        ULONGLONG t4 = GetTickCount64();
        bool bSlow = m.Save();
        ULONGLONG t5 = GetTickCount64();
        printf("512MB 纯覆盖保存（关闭快速保存）用时 %llu ms\n", (unsigned long long)(t5 - t4));
        CHECK(bSlow, "快速保存：关闭开关后 Save 成功");
        CHECK(!m.LastSaveWasFast(), "快速保存：关闭开关后未走快速路径");
        m.Close();

        // 开关打开：走快速路径
        CHECK(m.Open(pathBig), "快速保存：再次打开用于开关测试");
        m.SetFastSaveEnabled(true);
        m.BeginUndo();
        m.Write(0, a, 4);
        m.EndUndo();
        ULONGLONG t6 = GetTickCount64();
        bool bFast = m.Save();
        ULONGLONG t7 = GetTickCount64();
        printf("512MB 纯覆盖保存（开启快速保存）用时 %llu ms\n", (unsigned long long)(t7 - t6));
        CHECK(bFast, "快速保存：开启开关后 Save 成功");
        CHECK(m.LastSaveWasFast(), "快速保存：开启开关后走了快速路径");
        m.Close();
        DeleteFileW(pathBig);
    }

    printf("\n%s (%d failures)\n", g_fail ? "==> FAILED" : "==> ALL PASSED", g_fail);
    return g_fail ? 1 : 0;
}
