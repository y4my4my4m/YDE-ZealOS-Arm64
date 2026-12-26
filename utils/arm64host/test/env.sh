# Shared by the test scripts.
#   A64TEST   work folder; every guest keeps its RAM there, 2 to 3 GB each
#   GAMES     folder with the git-ignored game data, laid out like src/Apps
R=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
W=${A64TEST:-/tmp/a64test}
GAMES=${GAMES:-$R/src/Apps}
DBG="python3 $R/utils/arm64host/a64dbg.py"
export A64TEST=$W GAMES MTOOLS_SKIP_CHECK=1
mkdir -p "$W/out"
[ -z "${ISO:-}" ] || ISO=$(realpath "$ISO") || exit 1

x86_disk() {	# DISK: copy of the installed x86 guest, with the env's NET, APPS and DATA put in
	cp --sparse=always "$R/build/.cache-guest.raw" "$1"
	I="$1@@$(($(od -An -tu4 -j454 -N4 "$1") * 512))"
	local a
	[ -n "${NET:-}" ] && { mdeltree -i "$I" ::/Home/Net 2>/dev/null
		mcopy -s -Q -n -o -i "$I" "$R/src/Home/Net" ::/Home/ </dev/null; }
	for a in ${APPS:-}; do
		mdeltree -i "$I" ::/Apps/$a 2>/dev/null
		mcopy -s -Q -n -o -i "$I" "$R/src/Apps/$a" ::/Apps/ </dev/null
	done
	for a in ${DATA:-}; do
		mcopy -s -Q -n -o -i "$I" "$GAMES/$a" ::/Apps/$(dirname $a)/ </dev/null
	done
	[ -n "${DATA:-}" ] && python3 "$R/utils/arm64host/test/fatlfn.py" "$1" \
		$(for a in $DATA; do echo /Apps/${a%%/*}; done | sort -u) >&2
	return 0
}
