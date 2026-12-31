{ pkgs, craneLib, source }:
let
  # Mesa's own drivers by path, never the host's.
  vulkanLoader = pkgs.vulkan-loader.overrideAttrs (old: {
    cmakeFlags = builtins.filter (flag: !pkgs.lib.hasPrefix "-DSYSCONFDIR=" flag) old.cmakeFlags ++ [
      "-DSYSCONFDIR=${pkgs.mesa}/share"
      "-DFALLBACK_DATA_DIRS=${placeholder "out"}/share"
      "-DFALLBACK_CONFIG_DIRS=${placeholder "out"}/etc/xdg"
    ];
  });
  common = {
    src = pkgs.lib.cleanSourceWith {
      src = source;
      # The renderer embeds this font at compile time.
      filter = path: type:
        craneLib.filterCargoSources path type
        || pkgs.lib.hasPrefix "${source}/assets/fonts/" path;
    };
    strictDeps = true;
    nativeBuildInputs = [ pkgs.pkg-config ];
    buildInputs = [ pkgs.fontconfig ];
    cargoExtraArgs = "--locked --bin provlita";
  };
in craneLib.buildPackage (common // {
  cargoArtifacts = craneLib.buildDepsOnly common;
  doCheck = false;
  # The protected process receives no ambient loader configuration.
  postFixup = ''
    patchelf --add-rpath ${vulkanLoader}/lib $out/bin/provlita
    $out/bin/provlita check --config ${../profiles/provlita.kdl}
  '';
})
