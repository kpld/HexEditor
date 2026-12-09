// Force the non-Windows compat branch of CrtCompat.h to compile under MSVC,
// then exercise _wcstoi64 / _stprintf_s semantics at runtime.
// Build (MSVC x64, from build.bat env):
//   cl /nologo /EHsc /D HEX_FORCE_CRT_COMPAT /I ..\src test_crtcompat.cpp
#define HEX_FORCE_CRT_COMPAT
#include "CrtCompat.h"

#include <climits>
#include <cstdio>
#include <cwchar>

static int g_fail = 0;
static void check(bool ok, const char *what)
{
    std::printf("  [%s] %s\n", ok ? "OK" : "FAIL", what);
    if (!ok)
        g_fail++;
}

int main()
{
    std::printf("=== _wcstoi64 (compat = std::wcstoll) ===\n");
    {
        wchar_t *end = NULL;
        long long v = _wcstoi64(L"2147483648", &end, 10); // > INT_MAX
        check(v == 2147483648LL, "2147483648 parsed as 64-bit");
        check(end != NULL && *end == 0, "end points to terminator");
    }
    {
        wchar_t *end = NULL;
        long long v = _wcstoi64(L"99999999999999999999999", &end, 10); // overflow
        check(v == LLONG_MAX, "huge number saturates to LLONG_MAX");
    }
    {
        wchar_t *end = NULL;
        long long v = _wcstoi64(L"-99999999999999999999999", &end, 10);
        check(v == LLONG_MIN, "huge negative saturates to LLONG_MIN");
    }
    {
        wchar_t *end = NULL;
        long long v = _wcstoi64(L"4097abc", &end, 10);
        check(v == 4097, "prefix number parsed");
        check(end != NULL && *end == L'a', "end stops at first non-digit");
    }
    {
        const wchar_t *s = L"abc";
        wchar_t *end = (wchar_t *)0x1;
        long long v = _wcstoi64(s, &end, 10);
        check(v == 0, "no digits -> 0");
        check(end == (wchar_t *)s, "no digits -> end==start (same buffer)");
    }
    // ClampBpr semantics used by ParseBprRaw: saturate then clamp to 1..4096.
    {
        const int kMin = 1, kMax = 4096;
        auto clamp = [&](long long n) -> int {
            if (n < kMin) return kMin;
            if (n > kMax) return kMax;
            return (int)n;
        };
        wchar_t *end = NULL;
        long long huge = _wcstoi64(L"99999999999999999999", &end, 10);
        long long neg = _wcstoi64(L"-99999999999999999999", &end, 10);
        check(clamp(huge) == kMax, "huge number clamps to 4096");
        check(clamp(neg) == kMin, "huge negative clamps to 1");
    }

    std::printf("=== _stprintf_s (compat = vswprintf into fixed array) ===\n");
    {
        wchar_t buf[16] = {0};
        int r = _stprintf_s(buf, L"%d", 2);
        check(r == 1 && std::wcscmp(buf, L"2") == 0, "format %d of 2 -> L\"2\"");
    }
    {
        wchar_t buf[16] = {0};
        _stprintf_s(buf, L"%d", 0);
        check(std::wcscmp(buf, L"0") == 0, "format %d of 0 -> L\"0\"");
    }
    {
        wchar_t buf[16] = {0};
        _stprintf_s(buf, L"%d", 4096);
        check(std::wcscmp(buf, L"4096") == 0, "format %d of 4096 -> L\"4096\"");
    }

    std::printf("\nRESULT: %s\n", g_fail == 0 ? "PASS" : "FAIL");
    return g_fail == 0 ? 0 : 1;
}
