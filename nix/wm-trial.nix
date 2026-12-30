# Matched Linux WM trials. Leave the daily desktop and its lockfile alone.
{ self, desktopFor, system, pkgs, lib }:
let
  pinned = name: rev: builtins.getFlake "github:sophia-org/${name}/${rev}";
  sources = {
    sophia = pinned "sophia" "ae2f4fd75b881dfcdd830d6a0f4f92382946d77d";
    hagia = pinned "hagia" "8f648b595e953cdfa7802838a2159c29ce4c6fa7";
    lom = pinned "lom" "2338b8ab9834aff2d6f466e939346943134fdcde";
    bemenu = pinned "bemenu" "f494e888cf28917486787f8be0f8b20c8e46c1ab";
    kleis = pinned "kleis" "192c6cb43c03d032df0f2423a52d96ade048fb86";
  };
  sdk = builtins.fetchTree {
    type = "github";
    owner = "sophia-org";
    repo = "sophia-desktop-sdk-c";
    rev = "aef70c9863809f92661cb9d68f1b55889a74927d";
    narHash = "sha256-bRwNGIVeReyKkYsV9XJ3cd4SZXSZVFApqejrcX/V/Y8=";
  };
  # Refuse a changed build command instead of silently shipping a stock binary.
  flags = package: from: to: package.overrideAttrs (old: {
    buildPhase =
      assert lib.assertMsg (builtins.length (lib.splitString from old.buildPhase) == 2)
        "Expected one occurrence of ${from} in the pinned build command";
      builtins.replaceStrings [ from ] [ to ] old.buildPhase;
  });
  session = flags sources.sophia.packages.${system}.sophia
    "sophia-cli/native-session" "sophia-cli/experimental-linux-wm";
  private = flags sources.hagia.packages.${system}.default "nim c -d:release"
    ("nim c -d:release --passL:-Wl,--as-needed -d:sophiaPrivateWm -d:sophiaPolicy9p"
      + " -d:sophiaCheckpoint9p -d:sophiaCheckpointSdk=${sdk.outPath}");
  # The private root contains only the host glibc loader, libc and libm.
  # Nim adds librt even though glibc provides the clock functions in libc.
  image = pkgs.runCommand "hagia-private" { nativeBuildInputs = [ pkgs.patchelf pkgs.binutils ]; } ''
    install -Dm755 ${private}/bin/hagia "$out/bin/hagia"
    wm=$out/bin/hagia
    if readelf -V "$wm" | grep -q 'File: librt.so.1'; then exit 1; fi
    patchelf --remove-needed librt.so.1 --remove-rpath \
      --set-interpreter /lib64/ld-linux-x86-64.so.2 "$wm"
    test "$(patchelf --print-needed "$wm" | sort)" = "$(printf '%s\n' libc.so.6 libm.so.6)"
    test "$(patchelf --print-interpreter "$wm")" = /lib64/ld-linux-x86-64.so.2
  '';
  trial = launch: desktopFor {
    inherit sources;
    wmTrial = {
      identity = "wm-${launch}-${sdk.rev}-${sdk.narHash}";
      package = session;
      binary = "${image}/bin/hagia";
      repo = pkgs.runCommand "wm-launcher-${launch}" {} ''
        cp -r ${self} "$out"
        chmod -R u+w "$out/tools/installed"
        substituteInPlace "$out/tools/installed/sophia-niltempus-desktop-session" \
          --replace-fail 'wm="$release/target/release/hagia"' 'wm="$release/target/release/hagia-private"' \
          --replace-fail '"$wm" config check-environment-contract' '"$release/target/release/hagia" config check-environment-contract' \
          --replace-fail '"--wm-transport=9p2000.L" "$@"' '"--wm-transport=9p2000.L" --wm-launch=${launch} "$@"'
      '';
      files = let record = pkgs.writeText "wm-launch" ''
        launcher=${launch}
        hagia=${sources.hagia.rev}
        checkpoint_sdk=${sdk.rev}
        checkpoint_sdk_nar_hash=${sdk.narHash}
      ''; in "--file=target/release/hagia-private=${image}/bin/hagia "
        + "--file=share/sophia-niltempus-desktop/wm-launch=${record}";
    };
  };
in {
  desktop-wm-native = trial "native";
  desktop-wm-control = trial "private-bubblewrap";
  desktop-wm-fallback = desktopFor { inherit sources; };
}
