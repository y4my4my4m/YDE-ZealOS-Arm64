#!/bin/bash
# gameiso.sh OUT.iso PATH...: an ISO from the current build with git-ignored files added. PATH is a
# folder or file below GAMES, which goes to /Apps, or HOSTFILE=/PATH/ON/B.
. "$(dirname "$0")/env.sh"
OUT=$(realpath -m "$1"); shift
A=("/Compiler/Compiler.ZXE=$R/build/CompilerA64.ZXE" "/Compiler/Compiler.MAP=$R/build/CompilerA64.MAP"
	"/Kernel/Kernel.MAP=$R/build/KernelA64.MAP")
for p; do
	case $p in
	*=/*) A+=("${p#*=}=${p%%=*}");;
	*)	while IFS= read -r f; do	# RedSea names hold 37 characters.
			n=${f##*/}; [ ${#n} -lt 38 ] && A+=("/Apps/${f#$GAMES/}=$f")
		done < <(find -L "$GAMES/$p" -type f ! -name '*=*');;
	esac
done
B=$(mktemp "$W/ram.XXXXXX"); trap 'rm -f "$B"' EXIT
python3 "$R/utils/arm64host/mkredsea.py" "$B" "${A[@]}" && rm -f "$OUT" &&
	RAMIMG=$B OUT=$OUT "$R/build/build-iso-arm64.sh" | tail -1
