#!/bin/bash
# x86shot.sh FILE.ZC OUT SECS|key:KEY...: run FILE.ZC on the x86 desktop; shoot OUT1.png, OUT2.png...
# after each delay, press KEY (QEMU's names) in between. NET, APPS and DATA as in x86run.sh.
. "$(dirname "$0")/env.sh"
D=$(mktemp -d); trap 'rm -rf $D' EXIT
F=$1 OUT=$2 n=0; shift 2
x86_disk $D/d.raw
mcopy -Q -n -o -i "$I" "$F" ::/Home/Once.ZC </dev/null
qemu-system-x86_64 -machine q35 -accel kvm -accel tcg -m 3G -smp 4 -rtc base=localtime \
	-drive format=raw,file=$D/d.raw -device isa-debug-exit -display none \
	-monitor unix:$D/mon,server,nowait >/dev/null 2>&1 &
p=$!
mon() { echo "$1" | timeout 5 socat - UNIX-CONNECT:$D/mon >/dev/null 2>&1; }
for s; do
	case $s in
	key:*)	sleep .4; mon "sendkey ${s#key:}";;
	*)		sleep $s; mon "screendump $D/s.ppm"; sleep .3; n=$((n + 1))
			python3 -c "from PIL import Image; Image.open('$D/s.ppm').save('$OUT$n.png')";;
	esac
done
kill $p; wait $p 2>/dev/null
