#!/bin/bash
# With no arguments this never boots a guest.
set -euo pipefail
[[ $(uname -sm) == "Linux x86_64" && $(id -u) != 0 ]] || exit 2
[[ $# == 0 || ($# == 2 && $1 == --guest && $2 == /*) ]] || exit 2
cd "$(dirname "$0")"
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
release=/opt/sophia-niltempus-desktop/releases/niltempus-fixture
build() {
    cc -std=c11 -O2 -Wall -Wextra -Werror "-DRELEASE_DIR=\"$release\"" "$@"
}
read -ra flags <<<"$(pkg-config --cflags libelogind)"
read -ra libs <<<"$(pkg-config --libs libelogind)"
build "${flags[@]}" login.c -o "$root/login" "${libs[@]}"
build "${flags[@]}" seat_test.c -o "$root/seat-test"
"$root/seat-test"
build verify.c -o "$root/verify"
refuses() {
    local result=0
    "$@" || result=$?
    test "$result" = 126
}
refuses "$root/verify"
refuses "$root/verify" /bin/false session run
refuses "$root/verify" "$release/target/release/sophia" session check-launch
image=$root/image
mkdir -p "$image"/{proc,sys/fs/cgroup,home/niltempus} "$image$release"/{bin,target/release}
build -static -DDISPOSABLE_TEST login.c -o "$image/login"
build -static verify.c -o "$image/verify"
build -static guest.c -o "$image/init"
ln "$image/init" "$image$release/bin/sophia-niltempus-desktop-session"
ln "$image/init" "$image$release/target/release/sophia"
chmod -R a+rX "$image"
sha256sum "$image"/{login,verify,init}
echo "login6 compiled and declined missing, foreign and non-run arguments"
if [[ $# == 0 ]]; then exit 0; fi
cp -L /boot/vmlinuz-6.18.71_1 "$root/kernel"
sha256sum -c <<SUM
23b880aa693264acd9d81c4858982803c36650eb3ad06471bc9d95c6e20aba2d  $root/kernel
SUM
(cd "$image"; find . -print0 | sort -z | cpio --null --quiet -o -H newc --owner=0:0 | gzip -1 >"$root/initrd")
sha256sum "$root/initrd"
bash "$2/tools/probes/t461/linux/boot.sh" "$root"
test "$(grep -Fxc 'login6 PASS absent disabled writable stale argv short split delegation migration lock disposal residual' "$root/console")" = 1
! grep -E 'login6 fail|Kernel panic|Oops:' "$root/console" || exit 1
