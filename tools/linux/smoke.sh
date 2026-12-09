#!/bin/sh
# Linux GUI smoke test: start Xvfb, launch HexEditor, grab a screenshot.
# Usage: sh smoke.sh [file] [out.png]
BIN=/home/kpld/HexEditor/build-linux/bin
FILE=${1:-/tmp/sample.bin}
OUT=${2:-/tmp/shot1.png}
DISP=:99

pkill -f "Xvfb $DISP" 2>/dev/null
pkill -x HexEditor 2>/dev/null
sleep 1

setsid Xvfb $DISP -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 </dev/null &
sleep 3

cd $BIN || exit 1
DISPLAY=$DISP setsid ./HexEditor "$FILE" >/tmp/app.log 2>&1 </dev/null &
sleep 5

DISPLAY=$DISP import -window root "$OUT"
echo "SHOT_EXIT=$?"
ls -l "$OUT" 2>/dev/null
echo "--- app.log (tail) ---"
tail -20 /tmp/app.log
echo "--- procs ---"
pgrep -a HexEditor | head -3
