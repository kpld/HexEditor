#!/bin/sh
# 测量 Linux 下打开大文件到主窗口可见的耗时
# 用法: bench_open.sh <file>
BIN=/home/kpld/HexEditor/build-linux/bin
FILE=${1:-/tmp/big512.bin}
DISP=:99
export DISPLAY=$DISP

pkill -x HexEditor 2>/dev/null
sleep 1

START=$(date +%s%3N)
cd $BIN || exit 1
setsid ./HexEditor "$FILE" >/tmp/bench_app.log 2>&1 </dev/null &

NAME=$(basename "$FILE")
for i in $(seq 1 200); do
    if xdotool search --name "$NAME" >/dev/null 2>&1; then
        break
    fi
    sleep 0.02
done
END=$(date +%s%3N)
echo "OPEN_MS=$((END - START))"
echo "WIN_COUNT=$(xdotool search --name "$NAME" 2>/dev/null | wc -l)"
