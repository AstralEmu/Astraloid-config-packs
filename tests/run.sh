#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Red/green tests of the pack validator and of the zip builder, on throwaway
# packs: an invalid pack is refused (red), a valid one builds a reproducible zip
# with pack.json at the root (green).
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
v="$root/scripts/validate.py"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
die() { echo "FAIL: $*" >&2; exit 1; }

good() { python3 "$v" "$(dirname "$1")" "$(basename "$1")" >/dev/null 2>&1 \
    || die "valid pack refused: $1"; }
bad() { # bad <dir> <label>: validate.py takes the packs root and the package id
    if python3 "$v" "$(dirname "$1")" "$(basename "$1")" >/dev/null 2>&1; then
        die "invalid pack accepted: $2"
    fi
}

# mk <id> : a valid pack in $tmp/<id>
mk() {
    mkdir -p "$tmp/$1/files"
    printf 'hello\n' > "$tmp/$1/files/a.txt"
    printf '{"format":1,"pack":"%s","version":"1.0.0","app":"%s","files":[{"source":"files/a.txt","dest":"Documents/a.txt"}]}\n' "$1" "$1" > "$tmp/$1/pack.json"
}

# green: a fresh pack and the packs of this repository
mk com.example.good
good "$tmp/com.example.good"
for dir in "$root"/packs/*/; do
    [ -d "$dir" ] || continue
    good "${dir%/}"
done

# red: every refusal of PackManifest / PackArchive
mk not-a-package; bad "$tmp/not-a-package" 'directory is not a package id'
mk com.example.mismatch
sed -i 's/"pack":"com.example.mismatch"/"pack":"com.example.other"/' "$tmp/com.example.mismatch/pack.json"
bad "$tmp/com.example.mismatch" 'pack differs from directory'
mk com.example.format; sed -i 's/"format":1/"format":2/' "$tmp/com.example.format/pack.json"
bad "$tmp/com.example.format" 'format 2'
mk com.example.version; sed -i 's/"1.0.0"/"bad version"/' "$tmp/com.example.version/pack.json"
bad "$tmp/com.example.version" 'version with a space'
mk com.example.extra; sed -i 's/"format":1,/"format":1,"extra":1,/' "$tmp/com.example.extra/pack.json"
bad "$tmp/com.example.extra" 'unknown field'
mk com.example.trav; sed -i 's#Documents/a.txt#../a.txt#' "$tmp/com.example.trav/pack.json"
bad "$tmp/com.example.trav" 'traversal in dest'
mk com.example.src; sed -i 's#files/a.txt#a.txt#' "$tmp/com.example.src/pack.json"
bad "$tmp/com.example.src" 'source outside files/'
mk com.example.data; sed -i 's#Documents/a.txt#Android/data/com.other.app/a.txt#' "$tmp/com.example.data/pack.json"
bad "$tmp/com.example.data" 'foreign Android/data'
mk com.example.undeclared; printf 'x' > "$tmp/com.example.undeclared/files/b.txt"
bad "$tmp/com.example.undeclared" 'undeclared file'
mk com.example.missing; rm "$tmp/com.example.missing/files/a.txt"
bad "$tmp/com.example.missing" 'declared file missing'
mk com.example.nul; printf 'a\0b' > "$tmp/com.example.nul/files/a.txt"
bad "$tmp/com.example.nul" 'NUL byte'
mk com.example.utf; printf '\377\376' > "$tmp/com.example.utf/files/a.txt"
bad "$tmp/com.example.utf" 'invalid UTF-8'
mk com.example.link; ln -s a.txt "$tmp/com.example.link/files/l.txt"
bad "$tmp/com.example.link" 'symlink'
mk com.example.dup
printf '{"format":1,"format":1,"pack":"com.example.dup","version":"1","app":"com.example.dup","files":[{"source":"files/a.txt","dest":"a"}]}' > "$tmp/com.example.dup/pack.json"
bad "$tmp/com.example.dup" 'duplicate key'
mk com.example.empty; sed -i 's#"files":\[.*\]#"files":[]#' "$tmp/com.example.empty/pack.json"
bad "$tmp/com.example.empty" 'empty files'

# zip builder: pack.json at the root, one entry per declared file, stable bytes
mkdir -p "$tmp/good" && cp -R "$tmp/com.example.good" "$tmp/good/"
python3 "$root/scripts/build.py" "$tmp/good" "$tmp/out" >/dev/null
[ -f "$tmp/out/com.example.good.zip" ] || die 'zip not named after the package id'
python3 - "$tmp/out/com.example.good.zip" <<'PY' || die 'zip layout'
import sys, zipfile
names = zipfile.ZipFile(sys.argv[1]).namelist()
assert names == ["pack.json", "files/a.txt"], names
PY
a=$(sha256sum "$tmp/out/com.example.good.zip")
python3 "$root/scripts/build.py" "$tmp/good" "$tmp/out2" >/dev/null
[ "$a" = "$(sha256sum "$tmp/out2/com.example.good.zip" | sed "s#out2#out#")" ] || die 'zip is not reproducible'
echo "tests ok"
