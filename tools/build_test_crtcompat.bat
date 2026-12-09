@echo off
rem Compile & run the CRT-compat self test with MSVC x64 (ASCII-only).
setlocal
set VSDIR=C:\VS2022
set VCVER=14.44.35207
set SDKROOT=C:\Program Files (x86)\Windows Kits\10
set SDKVER=10.0.17763.0
set "PATH=%VSDIR%\VC\Tools\MSVC\%VCVER%\bin\Hostx64\x64;%SDKROOT%\bin\%SDKVER%\x64;%PATH%"
set "INCLUDE=%VSDIR%\VC\Tools\MSVC\%VCVER%\include;%SDKROOT%\Include\%SDKVER%\ucrt;%SDKROOT%\Include\%SDKVER%\um;%SDKROOT%\Include\%SDKVER%\shared"
set "LIB=%VSDIR%\VC\Tools\MSVC\%VCVER%\lib\x64;%SDKROOT%\Lib\%SDKVER%\ucrt\x64;%SDKROOT%\Lib\%SDKVER%\um\x64"
cd /d "%~dp0"
rem /utf-8 is required: CrtCompat.h has Chinese comments; without it cl reads
rem them as CP936 and a trailing 0x5C byte becomes a line-continuation, which
rem swallows the next #ifndef and produces a bogus C1020 "unexpected #endif".
rem HEX_FORCE_CRT_COMPAT is defined inside the .cpp (no /D here, avoids C4005).
cl /nologo /EHsc /W3 /utf-8 /I ..\src test_crtcompat.cpp /Fe:test_crtcompat.exe
if errorlevel 1 (echo [COMPILE FAILED] & exit /b 1)
echo.
echo [RUN]
test_crtcompat.exe
set RC=%ERRORLEVEL%
echo [TEST_EXIT]=%RC%
exit /b %RC%
