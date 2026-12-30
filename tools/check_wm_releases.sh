#!/usr/bin/env bash
# Test sealed WM releases and rollback with a private installation prefix.
set -euo pipefail
[[ $# = 3 ]] || { echo "usage: $0 NATIVE CONTROL FALLBACK" >&2; exit 2; }
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d "${XDG_CACHE_HOME:-$HOME/.cache}/wm-release.XXXXXXXX")
trap 'chmod -R u+w "$work" 2>/dev/null; rm -rf "$work"' EXIT
mkdir "$work"/{state,opt,sessions}
prefix=/opt/sophia-niltempus-desktop
name=sophia-niltempus-desktop
desktop() {
    bwrap --unshare-user --uid 0 --gid 0 --die-with-parent --ro-bind / / \
        --dev /dev --proc /proc --tmpfs /tmp --tmpfs /opt \
        --bind "$work/opt" "$prefix" --bind "$work/sessions" /usr/share/wayland-sessions \
        --bind "$work/state" "$work/state" --setenv HOME "$work" \
        --setenv XDG_STATE_HOME "$work/state" "$repo/tools/desktop" "$@"
}
declare -A ids paths
check() {
    local mode=$1 out id wm=hagia launch
    out=$(readlink -f "$2")
    [[ $out == /nix/store/* ]]
    id=$(sed -n 's/^release_id=//p' "$out/manifest")
    [[ $id =~ ^niltempus-[0-9a-f]{20}$ ]]
    (cd "$out"; sha256sum --strict --quiet -c SHA256SUMS)
    "$repo/tools/verify_packaged_policy.sh" "$out"
    [[ -x $out/tools/sophia_tty_mode.py && -x $out/target/release/sophia-factotum-pam ]]
    launch=$out/bin/$name-session
    if [[ $mode == fallback ]]; then
        [[ ! -e $out/target/release/hagia-private && ! -e $out/share/$name/wm-launch ]]
        if grep -q -- '--wm-launch' "$launch"; then exit 1; fi
    else
        wm=hagia-private
        [[ -x $out/target/release/$wm ]]
        grep -Fxq "launcher=$mode" "$out/share/$name/wm-launch"
        grep -Fq -- " --wm-launch=$mode " "$launch"
        grep -Fq '"$release/target/release/hagia" config check-environment-contract' "$launch"
        grep -Fq 'target/release/hagia-private' "$out/SHA256SUMS"
        grep -Fq "share/$name/wm-launch" "$out/SHA256SUMS"
    fi
    grep -Fxq "wm=\"\$release/target/release/$wm\"" "$launch"
    grep -Fq "window-manager \"$prefix/releases/$id/target/release/$wm\"" "$out/share/$name/desktop.kdl"
    ids[$mode]=$id paths[$mode]=$out
}
check native "$1"
check private-bubblewrap "$2"
check fallback "$3"
for bin in hagia-private hagia sophia sophia-factotum sophia-factotum-pam lom bemenu-sophia kleis; do
    cmp "${paths[native]}/target/release/$bin" "${paths[private-bubblewrap]}/target/release/$bin"
done
current() { [[ $(readlink "$work/opt/current") == "releases/${ids[$1]}" ]]; }
for mode in fallback native private-bubblewrap; do
    desktop install "${paths[$mode]}"
    current "$mode"
    grep -Fxq "Exec=$prefix/current/bin/$name-session" "$work/sessions/$name.desktop"
done
desktop rollback
current native
desktop install "${paths[fallback]}"
current fallback
echo 'WM release checks passed'
