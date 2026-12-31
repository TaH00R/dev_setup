#!/usr/bin/env bash
# Publish only the two AUR files. Use a separate, disposable Git checkout.
set -euo pipefail
cd "$(dirname "$0")"
version=$(sed -n 's/^pkgver=//p' PKGBUILD)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${1:-} == "v$version" ]] || {
    echo 'Pass the matching published tag, for example v1.1.0.' >&2
    exit 1
}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
filename="DevSetup-$version-linux-x86_64.tar.gz"
digest=$(sed -n "s/^sha256sums=('\\([0-9a-f]\\{64\\}\\)')$/\\1/p" PKGBUILD)
[[ -n $digest ]]
curl -fLsS --proto '=https' --proto-redir '=https' \
    "https://github.com/TaH00R/dev_setup/releases/download/$1/$filename" -o "$work/archive"
printf '%s  %s\n' "$digest" "$work/archive" | sha256sum -c -
grep -Fxq "pkgbase = dev-setup-bin" .SRCINFO
grep -Fxq $'\tpkgver = '"$version" .SRCINFO
grep -Fxq $'\tsha256sums = '"$digest" .SRCINFO
git clone ssh://aur@aur.archlinux.org/dev-setup-bin.git "$work/aur"
cp PKGBUILD .SRCINFO "$work/aur/"
cd "$work/aur"
git add -- PKGBUILD .SRCINFO
if git diff --cached --quiet; then
    echo 'AUR recipe is already current.'
    exit 0
fi
git -c user.name=TaH00R -c user.email=217968657+TaH00R@users.noreply.github.com \
    commit -m "Update dev-setup-bin to $version"
git push origin HEAD:master
