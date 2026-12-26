#!/bin/bash
# guests.sh up [N] [SMP]	boot guests f1..fN (4) with SMP cores (2) from the newest ISO, dismiss
#							the splash, report frames a second and faults; the guests keep running
# guests.sh quit			end them
# LIFE=seconds caps a guest's life, 3500. ISO=file picks an image. JUNK=seed starts with random RAM.
. "$(dirname "$0")/env.sh"
case ${1:-up} in
quit)
	for d in "$W"/f[0-9]; do [ -S "$d/qmp.sock" ] && $DBG do "$d" quit >/dev/null 2>&1; done;;
up)
	n=${2:-4}; iso=${ISO:-$(ls -t "$R"/build/YDE-arm64-*.iso | head -1)}; echo "$iso"
	for ((i = 1; i <= n; i++)); do
		d=$W/f$i; mkdir -p "$d"; rm -f "$d"/{desktop.ppm,serial.log,ram.bin,qmp.sock}
		setsid timeout ${LIFE:-3500} $DBG run "$d" --iso "$iso" --smp ${3:-2} --nostop \
			${JUNK:+--junk $((JUNK + i))} --timeout $((${LIFE:-3500} - 50)) >"$d/run.txt" 2>&1 &
	done
	for ((i = 1; i <= n; i++)); do python3 "$(dirname "$0")/desktop.py" "$W/f$i" & done
	wait $(jobs -p | tail -$n);;
esac
