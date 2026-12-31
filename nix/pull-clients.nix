{ pkgs, craneLib, konche, sdkRs, sdkC, demo, services }:
let
  windows = import ./native-windows.nix {
    inherit pkgs craneLib demo sdkRs sdkC;
  };
  providers = craneLib.buildPackage {
    pname = "sophia-services";
    version = "0.1.0";
    src = services;
    strictDeps = true;
    cargoExtraArgs = "--locked --bin sophia-battery --bin sophia-network --bin sophia-volume";
    CARGO_PROFILE_RELEASE_STRIP = "symbols";
    doCheck = false;
  };
in
# Collect final post-fixup bytes for review independently of Session.
pkgs.runCommand "pull-clients" { } ''
  mkdir -p "$out/bin"
  cd "$out/bin"
  # The bar and the launcher are scripts that name Quickshell, their QML and
  # their fonts by store path. The third file gives the content hash of every
  # path they can reach, so a review of all three covers the code they run.
  cp ${konche}/bin/{konche,konche-launcher} .
  cp ${pkgs.closureInfo { rootPaths = [ konche ]; }}/registration konche-closure
  cp ${providers}/bin/* .
  ${pkgs.lib.concatMapStringsSep "\n" (name: ''
    cp ${windows.${name}}/bin/${name} .
    test "$(stat -c %s ${name})" -le 16777216
  '') (builtins.attrNames windows)}
  for file in *; do test -s "$file" || exit 1; [ "$file" = konche-closure ] || test -x "$file" || exit 1; done
  bash ${./check-retired.sh} "$out/bin"
  sha256sum * > ../SHA256SUMS
''
