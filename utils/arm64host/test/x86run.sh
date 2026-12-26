#!/bin/bash
# x86run.sh FILE.ZC [qemu args]: run FILE.ZC on the x86 guest and print what it printed.
#	SECS=60		time limit
#	NET=1		take Home/Net from this tree
#	APPS, DATA	src/Apps folders from this tree, and paths below GAMES
#	E9=1		add the last byte written to port 0xE9
. "$(dirname "$0")/env.sh"
D=$(mktemp -d); trap 'rm -rf $D' EXIT
F=$1; shift
x86_disk $D/d.raw
mmd -i "$I" ::/Tmp 2>/dev/null
mcopy -Q -n -o -i "$I" "$F" ::/Tmp/T.ZC </dev/null
cat >$D/once <<'Z'
{
	CDoc *_ed = DocNew("/Tmp/OUT.DD"), *_op = Fs->put_doc;
	Fs->put_doc = _ed;
	try
		ExeFile("/Tmp/T.ZC");
	catch
		PutExcept(OFF);
	Fs->put_doc = _op;
	DocWrite(_ed);
}
OutU8(0x501, 0x31);
Z
mcopy -Q -n -o -i "$I" $D/once ::/Home/Once.ZC </dev/null
timeout ${SECS:-60} qemu-system-x86_64 -machine q35 -accel kvm -accel tcg -m ${MEM:-1G} -smp 4 \
	-rtc base=localtime -drive format=raw,file=$D/d.raw -device isa-debug-exit \
	-debugcon file:$D/e9 -display none "$@" >/dev/null 2>&1
mcopy -n -i "$I" ::/Tmp/OUT.DD $D/out 2>/dev/null
tr -d '\0' <$D/out
[ -n "${E9:-}" ] && echo "last mark $(tail -c 1 $D/e9 | od -An -tu1)"
echo
