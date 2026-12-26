#!/bin/bash
# cmp.sh GUEST TEST...: run zc/TEST.ZC (or a file) on the live ARM guest and on x86, diff what they print.
# A test prints "TEST" first and "TEST done" last. WAIT=20 caps each ARM run, LINES_=40 the diff.
. "$(dirname "$0")/env.sh"
Z=$(cd "$(dirname "$0")" && pwd); D=$W/$1; O=$W/out; shift; rc=0
[ -f $D/desktop.ppm ] || { echo "$D: no desktop"; exit 2; }
file() { [ -f "$1" ] && echo "$1" || echo "$Z/zc/$1.ZC"; }
body() {	# from the last line "TEST" to "TEST done", without DolDoc commands
	tr -d '\r' <$2 | sed -E 's/\$LK,"([^"]*)",A="[^"]*"\$/\1/g; s/\$[A-Z]+(,[^$]*)?\$//g' |
		awk -v T="$1" '$0==T{b="";on=1} on{b=b $0 "\n"} $0==T" done"{on=0;l=b} END{printf "%s", l!=""?l:b}'
}
for t; do n=$(basename $t .ZC); "$Z/x86run.sh" "$(file $t)" >$O/$n.x86 & done
for t; do
	n=$(basename $t .ZC)
	$DBG do $D "exe $(file $t)" >/dev/null
	for ((i = 0; i < ${WAIT:-20} * 5; i++)); do
		sleep .2
		$DBG doc $D Terminal >$O/$n.a64
		[ "$(tail -4 $O/$n.a64 | grep -ac "^$n done")" = 1 ] && break
	done
done
wait
for t; do
	n=$(basename $t .ZC)
	body $n $O/$n.x86 >$O/$n.x; body $n $O/$n.a64 >$O/$n.a
	if ! [ -s $O/$n.x ]; then
		rc=1; echo "$n: nothing from x86"
	elif diff $O/$n.x $O/$n.a >$O/$n.diff; then
		echo "$n same, $(wc -l <$O/$n.x) lines"
	else
		rc=1; echo "$n differs"; head -${LINES_:-40} $O/$n.diff | cut -c1-230
	fi
done
exit $rc
