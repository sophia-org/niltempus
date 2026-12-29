{ pkgs, craneLib, vulkanLoader, panelLom, ownerKey, digest }:
let
  role = builtins.fromTOML (builtins.readFile (panelLom.outPath + "/crates/panel-role/Cargo.toml"));
  target = "lom-panel-sheet";
  declared = builtins.any (bin: bin.name == target) (role.bin or []);
in
assert pkgs.lib.assertMsg (role.package.name == "lom-panel-role" && declared)
  "Blocked: missing explicit lom-panel-role binary lom-panel-sheet";
assert pkgs.lib.assertMsg (builtins.isString ownerKey && builtins.match "[0-9a-f]{64}" ownerKey != null)
  "Blocked: missing or malformed pinned panel owner public key";
craneLib.buildPackage {
  SOPHIA_PANEL_OWNER_PUBLIC_KEY = ownerKey;
  pname = target;
  version = role.package.version;
  src = panelLom.outPath;
  strictDeps = true;
  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = [ pkgs.fontconfig ];
  cargoVendorDir = craneLib.vendorCargoDeps { cargoLock = panelLom.outPath + "/Cargo.lock"; };
  cargoArtifacts = null;
  cargoExtraArgs = "--locked -p lom-panel-role --bin lom-panel-sheet --features experimental-panel-sheet";
  doCheck = false;
  postFixup = ''
    exe="$out/bin/${target}"
    test -f "$exe" && test ! -L "$exe" || exit 1
    patchelf --add-rpath ${vulkanLoader}/lib "$exe"
    bash ${./check-panel.sh} "$exe" "${digest}"
  '';
}
