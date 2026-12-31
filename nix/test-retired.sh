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
# A background whose pixels spell a name, and each thing that is not one.
{ printf 'P6\n1920 1080\n255\n lom '; head -c $((1920 * 1080 * 3 - 5)) /dev/zero | tr '\0' 9; } > "$work/drawn"
d=share/sophia-niltempus-desktop; p=$d/wallpaper-1920x1080.ppm
drawn() { fresh; mkdir "$r/$d"; cp "$work/drawn" "$r/${1:-$p}"; }
drawn; accept
echo '/opt/old/lom' > "$r/$d/desktop.kdl"; refuse 'a name beside the picture' 1
drawn share/wallpaper-1920x1080.ppm; refuse 'a picture in another folder' 1
drawn $d/wallpaper-1920x1081.ppm; refuse 'a picture of another name' 1
drawn $d/wallpaper-2560x1440.ppm; refuse 'a picture of the wrong size' 2
drawn; truncate -s -1 "$r/$p"; refuse 'a short picture' 2
drawn; echo /opt/old/lom >> "$r/$p"; refuse 'a picture with text after it' 2
drawn; printf 'P3' | dd of="$r/$p" conv=notrunc status=none; refuse 'another format' 2
drawn; mv "$r/$p" "$r/$d/x"; ln -s x "$r/$p"; refuse 'a link to a picture' 2
for name in lom lom-panel-sheet bemenu bemenu-sophia; do
    fresh; : > "$r/target/release/$name"; refuse "file $name" 1
    fresh; ln -s "/opt/old/$name" "$r/target/release/tool"; refuse "link to $name" 1
    fresh; echo "executable \"/opt/old/$name\"" >> "$r/share/desktop.kdl"; refuse "profile path $name" 1
    fresh; echo "/nix/store/00000000000000000000000000000000-$name-0.1.0" >> "$work/closure"; refuse "closure path $name" 1
done
fresh; echo 'config "/home/niltempus/.config/lom/config.kdl"' >> "$r/share/desktop.kdl"; refuse 'old settings path' 1
# A listing that fails part way: first the names, then the files to search.
real=$(command -v find); mkdir "$work/bin"
cat > "$work/bin/find" <<EOF
#!$BASH
echo >> "$work/calls"
"$real" "\$@"
[[ \$(wc -l < "$work/calls") != "\$FAIL" ]]
EOF
chmod +x "$work/bin/find"
for call in 1 2; do
    fresh; : > "$work/calls"; FAIL=$call PATH=$work/bin:$PATH refuse "failed listing $call" 2
    [[ $(wc -l < "$work/calls") == "$call" ]] || die "listing $call did not run"
done
fresh; : > "$work/closure"; refuse 'empty closure list' 2
fresh; rm "$work/closure"; refuse 'missing closure list' 2
fresh; rm -rf "$r"; refuse 'missing release' 2
if [[ $(id -u) != 0 ]]; then
    drawn; chmod 000 "$r/$p"; refuse 'unreadable picture' 2
    fresh; chmod 000 "$r/share/desktop.kdl"; refuse 'unreadable file' 2
    fresh; chmod 000 "$r/share"; refuse 'unreadable directory' 2; chmod 755 "$r/share"
fi
# Every build step that could ship an old client runs the check.
for user in ../flake.nix pull-clients.nix pull-activation.nix; do
    grep -q 'bash ${.*check-retired.sh}' "$user" || die "$user does not run the check"
done
echo 'retired client checks passed'
