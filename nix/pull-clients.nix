{ pkgs, craneLib, lom, bemenu, sdkRs, sdkC, demo }:
let
  windows = import ./native-windows.nix {
    inherit pkgs craneLib demo sdkRs sdkC;
  };
  bar = craneLib.buildPackage {
    pname = "lom-pull";
    version = "0.1.0";
    src = lom;
    strictDeps = true;
    nativeBuildInputs = [ pkgs.pkg-config ];
    buildInputs = [ pkgs.fontconfig ];
    cargoExtraArgs = "--locked -p lom --bin lom-pull --features experimental-panel-pull";
    CARGO_PROFILE_RELEASE_STRIP = "symbols";
    doCheck = false;
  };
  # Bemenu builds a private Fontconfig index before its first draw.
  # Bound discovery to the faces used by this launcher. A host can have
  # gigabytes of additional fonts and the shell has a 128 MiB budget.
  menuFonts = pkgs.runCommand "sophia-bemenu-fonts" {} ''
    mkdir -p "$out/mono" "$out/sans"
    for style in "" -Bold; do
      fonts=${pkgs.dejavu_fonts}/share/fonts/truetype
      cp "$fonts/DejaVuSansMono$style.ttf" "$out/mono/"
      cp "$fonts/DejaVuSans$style.ttf" "$out/sans/"
    done
    test "$(du -sb "$out" | cut -f1)" -lt 3145728
  '';
  menu = bemenu.packages.${pkgs.stdenv.hostPlatform.system}.bemenu-sophia.overrideAttrs (_: {
    postPatch = ''
      substituteInPlace lib/renderers/sophia/main.c --replace-fail \
        '"/usr/share/fonts", "/usr/local/share/fonts"' \
        '"${menuFonts}/mono", "${menuFonts}/sans"'
    '';
    buildPhase = ''
      make -j$NIX_BUILD_CORES bemenu-sophia-pull EXTRA_WARNINGS=-Werror \
        PULL_SDK=${sdkC} GIT_SHA1=${bemenu.rev} GIT_TAG=${bemenu.rev}
    '';
    installPhase = "install -Dm755 bemenu-sophia-pull $out/bin/bemenu-sophia";
  });
in
# Collect final post-fixup bytes for review independently of Session.
pkgs.runCommand "pull-clients" { } ''
  mkdir -p "$out/bin"
  cd "$out/bin"
  cp ${bar}/bin/lom-pull lom
  cp ${menu}/bin/bemenu-sophia .
  ${pkgs.lib.concatMapStringsSep "\n" (name: ''
    cp ${windows.${name}}/bin/${name} .
    test "$(stat -c %s ${name})" -le 16777216
  '') (builtins.attrNames windows)}
  for file in *; do test -x "$file" && test -s "$file" || exit 1; done
  sha256sum * > ../SHA256SUMS
''
