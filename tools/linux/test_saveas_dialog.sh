#!/bin/sh
# 验证「另存为」：打开 demo.bin → 文件→另存为 → 名字改成 saved.bin → 回车
BIN=/home/kpld/HexEditor/build-linux/bin
DISP=:99

pkill -f "Xvfb $DISP" 2>/dev/null
pkill -x HexEditor 2>/dev/null
pkill -x zenity 2>/dev/null
rm -f /tmp/pick/saved.bin
sleep 1
setsid Xvfb $DISP -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 </dev/null &
sleep 3

cd $BIN || exit 1
DISPLAY=$DISP setsid ./HexEditor /tmp/pick/demo.bin >/tmp/dlgB.log 2>&1 </dev/null &
sleep 5
export DISPLAY=$DISP

WID=$(xdotool search --name "HexEditor" | head -1)
xdotool mousemove --window $WID 28 35 click 1
sleep 1
# 另存为(A)... 在菜单第 4 项
xdotool mousemove --window $WID 60 138 click 1
sleep 5
import -window root /tmp/dlgB_dlg.png

ZWID=$(xdotool search --name "Select File" | head -1)
echo "ZWID=$ZWID"
if [ -n "$ZWID" ]; then xdotool windowactivate $ZWID 2>/dev/null; fi
sleep 1

xdotool key --clearmodifiers ctrl+a
sleep 1
xdotool type --delay 60 "saved.bin"
sleep 1
import -window root /tmp/dlgB_typed.png
xdotool key --clearmodifiers Return
sleep 3
import -window root /tmp/dlgB_done.png

echo "--- 结果:"
ls -l /tmp/pick/saved.bin 2>&1
xdotool search --name "" getwindowname %@ 2>/dev/null | grep -v '^$' | grep -v tooltip | head -4
