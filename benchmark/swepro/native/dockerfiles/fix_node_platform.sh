#!/bin/sh
# Swap x64-only native npm packages under /app for their arm64 builds at the SAME version.
# - "<name>-linux-x64[-gnu|-musl]" platform packages -> sibling "<name>-linux-arm64[...]" from the npm tarball
#   (the x64 copy is left in place; it is never loaded on arm64)
# - sharp: reinstalled at the same version in isolation (its install script fetches the arm64 libvips)
set -eu
cd /app
log=/tmp/platform-fixes.txt; : > $log
find /app -path '*/node_modules/*' -type d \( -name '*linux-x64' -o -name '*linux-x64-gnu' -o -name '*linux-x64-musl' -o -name '*linuxmusl-x64' \) -prune 2>/dev/null \
 | grep -v '/sharp/vendor/' | while read -r d; do
  [ -f "$d/package.json" ] || continue
  name=$(node -p "require('$d/package.json').name"); ver=$(node -p "require('$d/package.json').version")
  arm=$(echo "$name" | sed -e 's/linuxmusl-x64/linuxmusl-arm64/' -e 's/linux-x64/linux-arm64/')
  tgt="$(dirname "$d")/$(basename "$d" | sed -e 's/linuxmusl-x64/linuxmusl-arm64/' -e 's/linux-x64/linux-arm64/')"
  [ -e "$tgt" ] && { echo "have $arm@$ver" >> $log; continue; }
  tmp=$(mktemp -d); (cd $tmp && npm pack --silent "$arm@$ver" >/dev/null && mkdir -p "$tgt" && tar -xzf *.tgz -C "$tgt" --strip-components=1)
  rm -rf $tmp; echo "added $arm@$ver at ${tgt#/app/}" >> $log
done
find /app -path '*/node_modules/sharp/package.json' 2>/dev/null | while read -r p; do
  d=$(dirname "$p"); ver=$(node -p "require('$p').version")
  tmp=$(mktemp -d); (cd $tmp && npm init -y >/dev/null && npm install --no-audit --no-fund --no-save "sharp@$ver" >/dev/null)
  rm -rf "$d" && cp -a $tmp/node_modules/sharp "$d"; rm -rf $tmp
  (cd "$(dirname "$d")/.." && node -e "require('sharp')") && echo "sharp@$ver rebuilt at ${d#/app/}" >> $log
done
cat $log
