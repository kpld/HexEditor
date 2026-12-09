#!/bin/sh
# 把 HexEditor 编译所需的最小文件集复制到目标目录，用于推送到 GitHub 跑 macOS CI。
# 用法（Git Bash 里执行）：
#   sh tools/package_for_ci.sh ../hexeditor-ci-src
#
# 排除：build/ 构建产物、demos/games/doc/tools 等被 CMake option 关掉的目录、
#       顶层一堆调试截图、.git。
set -e

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-"$ROOT/../hexeditor-ci-src"}

case "$OUT" in
  /*) ;;
  *) OUT="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd)/$(basename "$OUT")" ;;
esac

echo "源目录: $ROOT"
echo "输出目录: $OUT"
rm -rf "$OUT"
mkdir -p "$OUT/soui4" "$OUT/.github/workflows"

# 顶层
cp "$ROOT/CMakeLists.txt" "$OUT/"
cp "$ROOT/README.md" "$OUT/" 2>/dev/null || true
cp "$ROOT/README_CN.md" "$OUT/" 2>/dev/null || true

# 应用源码 / 资源 / 测试工具（顶层 CMake 引用 tools/test_model.cpp，必须带上）
for d in src uires tools; do
  cp -r "$ROOT/$d" "$OUT/"
done

# soui4 里 add_subdirectory 无条件引入的部分
for d in config third-part utilities components SOUI \
         soui-sys-resource soui-sys-resource2 soui-sys-resource-dark \
         soui-sys-resource-light controls.extend swinx; do
  cp -r "$ROOT/soui4/$d" "$OUT/soui4/"
done
cp "$ROOT/soui4/CMakeLists.txt" "$OUT/soui4/"
cp "$ROOT/soui4/soui-sys-resource.zip" "$OUT/soui4/"

# workflow：6 个独立文件，Actions 页面左侧列 6 项，点哪个只跑哪个。
# 都不带 push 触发，避免一次 push 把 6 个平台全跑一遍。
cp "$ROOT"/.github/workflows/*.yml "$OUT/.github/workflows/"

# 清掉可能混进来的构建产物和 .git
find "$OUT" -type d \( -name .git -o -name build -o -name build-linux -o -name __pycache__ \) -prune -exec rm -rf {} + 2>/dev/null || true

echo "--- 打包完成 ---"
du -sh "$OUT" 2>/dev/null || true
find "$OUT" -type f | wc -l
echo "下一步：cd $OUT && git init && git add . && git commit -m init"
