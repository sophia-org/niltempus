{ pkgs, craneLib, demo, sdkRs, sdkC }:
let
  rust = name: args: craneLib.buildPackage ({
    pname = name;
    version = "0.1.0";
    strictDeps = true;
    cargoArtifacts = null;
    cargoExtraArgs = "--locked -p ${name} --bin ${name}"
      + " --features experimental-pixel-pull";
    # Session reviews the installed file by its hash and reads at most 16 MiB.
    CARGO_PROFILE_RELEASE_STRIP = "symbols";
    doCheck = false;
  } // args);
in {
  sophia-focus-demo = rust "sophia-focus-demo" {
    # Keep the complete pinned source. The first-frame corpus is outside src/.
    src = assert builtins.pathExists "${demo}/tests/support/first-frame.tsv"; demo;
  };
  sophia-colour-rs = rust "sophia-colour-rs" { src = sdkRs; };
  sophia-colour-c = pkgs.stdenv.mkDerivation {
    pname = "sophia-colour-c";
    version = "0.1.0";
    src = sdkC;
    buildPhase = ''
      make -j$NIX_BUILD_CORES BUILD=build/release CFLAGS="-O2 -DNDEBUG" LDFLAGS=-s build/release/sophia-colour-c-pull
    '';
    installPhase = "install -D build/release/sophia-colour-c-pull $out/bin/sophia-colour-c";
  };
}
