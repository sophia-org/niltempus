#!/usr/bin/env bash
# Offline: Konche holds both roles, and check-retired.sh accepts this desktop
# and refuses each stale way back to Lom or Bemenu.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d); trap 'chmod -R u+rwX "$work"; rm -rf "$work"' EXIT
r=$work/release
die() { echo "test-retired: $*" >&2; exit 1; }
fresh() {
    rm -rf "$r"; mkdir -p "$r/target/release" "$r/share"
    echo 'exec quickshell -p launcher.qml' > "$r/target/release/konche-launcher"
    ln -s konche-launcher "$r/target/release/menu"
    cp ../profiles/desktop.kdl "$r/share/"
    printf '/nix/store/%s-konche\n' 00000000000000000000000000000000 > "$work/closure"
}
accept() { bash ./check-retired.sh "$r" "$work/closure"; }
refuse() { # MESSAGE EXIT-CODE
    local rc=0; accept 2> "$work/said" || rc=$?
    [[ $rc == "$2" ]] || die "$1: exit $rc, expected $2"
}
role() { awk -v role="shell-component $1 {" 'index($0, role) { on = 1 } on && /executable/ { print $2; exit }' ../profiles/desktop.kdl; }
[[ $(role '"panel" "bar"') == '"@konche@"' ]] || die 'Konche is not the bar'
[[ $(role '"menu" "application-launcher"') == '"@koncheLauncher@"' ]] || die 'Konche is not the launcher'
[[ $(grep -c '^    shell-component ' ../profiles/desktop.kdl) == 2 ]] || die 'the profile has another shell component'

fresh; accept
echo 'blom lomond' > "$r/share/note"; accept   # Only words that contain the letters.
for name in lom lom-panel-sheet bemenu bemenu-sophia; do
    fresh; : > "$r/target/release/$name"; refuse "file $name" 1
    fresh; ln -s "/opt/old/$name" "$r/target/release/tool"; refuse "link to $name" 1
    fresh; echo "executable \"/opt/old/$name\"" >> "$r/share/desktop.kdl"; refuse "profile path $name" 1
    fresh; echo "/nix/store/00000000000000000000000000000000-$name-0.1.0" >> "$work/closure"; refuse "closure path $name" 1
done
fresh; echo 'config "/home/niltempus/.config/lom/config.kdl"' >> "$r/share/desktop.kdl"; refuse 'old settings path' 1
fresh; : > "$work/closure"; refuse 'empty closure list' 2
fresh; rm "$work/closure"; refuse 'missing closure list' 2
fresh; rm -rf "$r"; refuse 'missing release' 2
if [[ $(id -u) != 0 ]]; then
    fresh; chmod 000 "$r/share/desktop.kdl"; refuse 'unreadable file' 2
    fresh; chmod 000 "$r/share"; refuse 'unreadable directory' 2; chmod 755 "$r/share"
fi
# Every build step that could ship an old client runs the check.
for user in ../flake.nix pull-clients.nix pull-activation.nix; do
    grep -q 'bash ${.*check-retired.sh}' "$user" || die "$user does not run the check"
done
echo 'retired client checks passed'
