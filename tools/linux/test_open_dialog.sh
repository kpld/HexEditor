#!/bin/sh
# 端到端验证（键盘版）：预选 big.bin(4096) → 下移一格选 demo.bin(2048) → 回车确认
# 判定：状态栏「大小」由 4096 变成 2048
BIN=/home/kpld/HexEditor/build-linux/bin
DISP=:99

pkill -f "Xvfb $DISP" 2>/dev/null
pkill -x HexEditor 2>/dev/null
pkill -x zenity 2>/dev/null
sleep 1
setsid Xvfb $DISP -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 </dev/null &
sleep 3

cd $BIN || exit 1
DISPLAY=$DISP setsid ./HexEditor /tmp/pick/big.bin >/tmp/dlgA.log 2>&1 </dev/null &
sleep 5
export DISPLAY=$DISP

WID=$(xdotool search --name "HexEditor" | head -1)
xdotool mousemove --window $WID 28 35 click 1
sleep 1
xdotool mousemove --window $WID 60 97 click 1
sleep 5

ZWID=$(xdotool search --name "Select File" | head -1)
echo "ZWID=$ZWID"
if [ -n "$ZWID" ]; then xdotool windowactivate $ZWID 2>/dev/null; fi
sleep 1
import -window root /tmp/dlgA_dlg.png

xdotool key --clearmodifiers Down
sleep 1
import -window root /tmp/dlgA_moved.png
xdotool key --clearmodifiers Return
sleep 3
import -window root /tmp/dlgA_done.png

echo "--- 窗口标题:"
xdotool search --name "" getwindowname %@ 2>/dev/null | grep -v '^$' | grep -v tooltip | head -4
