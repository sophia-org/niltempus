#!/usr/bin/env bash
# Inert sources and files only. No builds, owner connection or program execution.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
session=crates/sophia-session/src/live_session/metadata_shell/component_session/sheet_launch.rs
entry=crates/panel-role/src/entry.rs
mkdir -p "$tmp/$(dirname "$session")" "$tmp/$(dirname "$entry")"
printf session > "$tmp/$session"
printf entry > "$tmp/$entry"
rev=71b3e74ed070688f403ab1790c5543643026d93c
for name in 9p-client 9p-records desktop-ids image-producer isb launch-client \
    lock-protocol pixel-transfer ring-transport shell-client shell-protocol; do
    cat >> "$tmp/Cargo.lock" <<EOF
[[package]]
name = "sophia-$name"
source = "git+https://github.com/sophia-org/sophia-desktop-sdk-rs?rev=$rev#$rev"
EOF
done
nix-instantiate --eval --strict --argstr root "$tmp" -E '
{ root }:
let
  hash = builtins.hashString "sha256";
  input = {
    rev = builtins.substring 0 40 (hash "fixture");
    narHash = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
  };
  inputs = { sophia = input; recovery = input; panelLom = input; };
  site = {
    service = "sophia-panel-owner";
    socket = "/run/sophia-panel/owner.sock";
    publicKey = hash "public";
    ownerSha256 = hash "owner";
    runSha256 = hash "run";
    logRunSha256 = hash "log";
  };
  review = {
    inherit inputs;
    sdkRev = "71b3e74ed070688f403ab1790c5543643026d93c";
    entrySha256 = hash "entry";
    sessionSha256 = hash "session";
    siteSha256 = hash (builtins.toJSON site);
    siblingSha256 = hash "sheet";
    recoverySha256 = hash "lean";
  };
  args = builtins.mapAttrs (_: pin: pin // { outPath = root; }) inputs // { inherit site review; };
  lock = (builtins.fromTOML (builtins.readFile (root + "/Cargo.lock"))).package;
  badLock = packages: !(builtins.tryEval (import ./sdk-pin.nix packages)).success;
  first = builtins.head lock;
  badSource = source: badLock ([ (first // { inherit source; }) ] ++ builtins.tail lock);
  gate = changes: import ./panel-review.nix (args // changes);
  rejects = changes: !(builtins.tryEval (gate changes)).success;
in
assert gate {} == hash (builtins.toJSON review);
assert badLock (builtins.tail lock);
assert badLock (lock ++ [ first ]);
assert badLock ([ { inherit (first) name; } ] ++ builtins.tail lock);
assert badSource (builtins.replaceStrings [ "sophia-org" ] [ "fork" ] first.source);
assert badSource (builtins.replaceStrings [ "?rev=71" ] [ "?rev=72" ] first.source);
assert badSource (builtins.replaceStrings [ "#71" ] [ "#72" ] first.source);
assert rejects { review = review // { sdkRev = input.rev; }; };
assert rejects { review = null; };
assert rejects { site = null; };
assert rejects { site = site // { publicKey = hash "changed"; }; };
assert rejects { site = site // { service = "other"; }; };
assert rejects { review = review // { siblingSha256 = ""; }; };
assert rejects { review = review // { sessionSha256 = hash "changed"; }; };
assert rejects { review = review // { entrySha256 = hash "changed"; }; };
assert builtins.all (name: rejects { ${name} = input // { outPath = root; rev = builtins.substring 0 40 (hash "changed"); }; }) (builtins.attrNames inputs);
true'
exe=$tmp/panel
printf fixture > "$exe"
chmod +x "$exe"
digest=$(sha256sum "$exe" | cut -d' ' -f1)
bash check-panel.sh "$exe" "$digest"
reject() { if bash check-panel.sh "$1" "$2"; then exit 1; fi; }
ln -s "$exe" "$tmp/link"
reject "$tmp/link" "$digest"
printf changed > "$exe"
reject "$exe" "$digest"
for size in 0 67108865; do
    truncate -s "$size" "$exe"
    reject "$exe" "$(sha256sum "$exe" | cut -d' ' -f1)"
done
