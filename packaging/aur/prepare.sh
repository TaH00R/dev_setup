#!/usr/bin/env bash
# Refresh the recipe from the exact Linux archive destined for GitHub Releases.
set -euo pipefail
archive=$(realpath "${1:?Usage: prepare.sh DevSetup-VERSION-linux-x86_64.tar.gz}")
cd "$(dirname "$0")"
version=$(sed -n 's/^__version__ = "\([0-9.]*\)"$/\1/p' ../../app/__init__.py)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${archive##*/} == "DevSetup-$version-linux-x86_64.tar.gz" ]] || {
    echo 'Expected the Linux archive for the current stable application version.' >&2
    exit 1
}
digest=$(sha256sum < "$archive" | cut -d' ' -f1)
jq -e --arg name "${archive##*/}" --arg version "$version" --arg digest "$digest" \
    '.filename == $name and .version == $version and .sha256 == $digest
     and .os == "linux" and .architecture == "x86_64"' "$archive.json" >/dev/null
if ! grep -Fxq "pkgver=$version" PKGBUILD; then
    sed -i 's/^pkgrel=.*/pkgrel=1/' PKGBUILD
fi
sed -i -e "s/^pkgver=.*/pkgver=$version/" -e "s/^sha256sums=.*/sha256sums=('$digest')/" PKGBUILD
makepkg --printsrcinfo > .SRCINFO
