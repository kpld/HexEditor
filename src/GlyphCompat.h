//
// GlyphCompat - 非 Windows 平台的 Segoe MDL2 字形替换
//
// HexEditor 的主窗口标题栏/工具栏/标签栏、查找/检查器/输入提示框的关闭按钮，
// XML 里都写死了 Segoe MDL2 Assets 的 PUA 码点（如 &#xE8BB; = 关闭）。
// Linux/macOS 没有这个 Windows 内置字体，PUA 码点会渲染成 .notdef 豆腐块。
//
// CodeEditor2 的做法（MainWnd.cpp）：非 Windows 时用 FindChildByName 按名字找到按钮，
// SetAttribute(font) 去掉专属字体 + SetWindowText 换成通用符号。这里把它集中成一个
// 工具头，供所有窗口复用；头文件内联实现，避免新增 .cpp 触发 CMake 的 file(GLOB)
// 重新配置（HexEditor 改头文件已有 OBJECT_DEPENDS 强制全量重编）。
//
// Windows 下所有函数都是空操作（宏 HEX_FORCE_GLYPH_COMPAT 仅供本机自检时强制走
// 替换分支，正式构建不会定义）。
//
#ifndef HEX_GLYPH_COMPAT_H
#define HEX_GLYPH_COMPAT_H

#include <souistd.h>
#include <core/SWnd.h>

using namespace SOUI;

class GlyphCompat
{
  public:
    struct Item
    {
        const wchar_t *pszName; // 按钮 name
        const wchar_t *pszText; // 通用 Unicode 符号
        const wchar_t *pszFont; // 去掉 Segoe face 后的字号，如 L"size:14"
    };

    // 对单个按钮：换文字 + 去掉专属字体
    static void FixOne(SWindow *pRoot, const wchar_t *pszName, const wchar_t *pszText,
                       const wchar_t *pszFont)
    {
#if !defined(_WIN32) || defined(HEX_FORCE_GLYPH_COMPAT)
        if (SWindow *p = pRoot->FindChildByName(pszName))
        {
            p->SetAttribute(L"font", pszFont);
            p->SetWindowText(pszText);
        }
#else
        (void)pRoot;
        (void)pszName;
        (void)pszText;
        (void)pszFont;
#endif
    }

    // 批量替换
    static void Apply(SWindow *pRoot, const Item *items, int nCount)
    {
#if !defined(_WIN32) || defined(HEX_FORCE_GLYPH_COMPAT)
        if (!pRoot)
            return;
        for (int i = 0; i < nCount; i++)
            FixOne(pRoot, items[i].pszName, items[i].pszText, items[i].pszFont);
#else
        (void)pRoot;
        (void)items;
        (void)nCount;
#endif
    }

    // 运行时切换的 tb_mode 字形（SyncModeUi 用）：插入 / 覆盖
    static const wchar_t *ModeGlyph(bool bInsert)
    {
#if !defined(_WIN32) || defined(HEX_FORCE_GLYPH_COMPAT)
        return bInsert ? L"\u270E" : L"\u270D"; // ✎ 铅笔 / ✍ 书写手
#else
        return bInsert ? L"\xE710" : L"\xE70F";
#endif
    }

    // 主窗口：caption 4 + toolbar 12 + tab 3
    static void ApplyMain(SWindow *pRoot)
    {
        static const Item kItems[] = {
            // 标题栏窗口按钮
            {L"btn_min", L"\u2212", L"size:14"},         // −  最小化 (E921)
            {L"btn_max", L"\u25A1", L"size:14"},         // □  最大化 (E922)
            {L"btn_restore", L"\u2753", L"size:14"},     // ❓ 向下还原 (E923，同 CodeEditor2)
            {L"btn_close", L"\u00D7", L"size:14"},       // ×  关闭 (E8BB)
            // 工具栏按钮
            {L"tb_new", L"\u271A", L"size:15"},          // ✚  新建 (E8A5)
            {L"tb_open", L"\u229E", L"size:15"},         // ⊞  打开 (E8E5)
            {L"tb_save", L"\u25A3", L"size:15"},         // ▣  保存 (E74E)
            {L"tb_undo", L"\u21B6", L"size:15"},         // ↶  撤销 (E7A7)
            {L"tb_redo", L"\u21B7", L"size:15"},         // ↷  重做 (E7A6)
            {L"tb_cut", L"\u2702", L"size:15"},          // ✂  剪切 (E8C6)
            {L"tb_copy", L"\u2750", L"size:15"},         // ❐  复制 (E8C8)
            {L"tb_paste", L"\u25A4", L"size:15"},        // ▤  粘贴 (E77F)
            {L"tb_delete", L"\u2716", L"size:15"},       // ✖  删除 (E74D)
            {L"tb_find", L"\u2315", L"size:15"},         // ⌕  查找 (E721)
            {L"tb_goto", L"\u2192", L"size:15"},         // →  转到 (E72A)
            {L"tb_mode", L"\u270E", L"size:15"},         // ✎  插入/覆盖 (E70F/E710)
            // 标签栏按钮
            {L"tab_scroll_left", L"\u25C0", L"size:12"}, // ◀ 左翻标签 (E76B)
            {L"tab_scroll_right", L"\u25B6", L"size:12"},// ▶ 右翻标签 (E76C)
            {L"tab_list_files", L"\u2630", L"size:12"},  // ☰ 文件列表 (E70D)
        };
        Apply(pRoot, kItems, (int)(sizeof(kItems) / sizeof(kItems[0])));
    }

    // 浮窗/对话框的关闭按钮（查找、检查器、输入提示框共用同一个 name）
    static void ApplyClose(SWindow *pRoot)
    {
        static const Item kItems[] = {
            {L"btn_close", L"\u00D7", L"size:14"}, // × 关闭 (E8BB)
        };
        Apply(pRoot, kItems, (int)(sizeof(kItems) / sizeof(kItems[0])));
    }
};

#endif // HEX_GLYPH_COMPAT_H
