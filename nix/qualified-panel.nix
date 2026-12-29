{ pkgs, craneLib, system }:
{ sophia, recovery, panelLom, site, review, owner }:
let
  identity = import ./panel-review.nix {
    inherit sophia recovery panelLom site review;
  };
  panel = import ./panel.nix {
    inherit pkgs craneLib panelLom;
    vulkanLoader = recovery.packages.${system}.vulkan-loader;
    ownerKey = site.publicKey;
    digest = review.siblingSha256;
  };
in
assert pkgs.lib.assertMsg (owner != null && builtins.hasContext (toString owner))
  "Panel requires a pinned owner output";
builtins.seq identity {
  inherit identity;
  host = sophia;
  lom = recovery;
  package = sophia.packages.${system}.sophia-review.overrideAttrs (_: {
    SOPHIA_PANEL_PROGRAM_NAME = "lom-panel-sheet";
    SOPHIA_PANEL_PROGRAM_SHA256 = review.siblingSha256;
  });
  files = "--file=target/release/lom-panel-sheet=${panel}/bin/lom-panel-sheet";
  check = ''
    bash ${./check-panel.sh} "${panel}/bin/lom-panel-sheet" "${review.siblingSha256}"
    (
    cd ${pkgs.lib.escapeShellArg (toString owner)} || exit 1
    for file in sophia-panel-owner run log-run; do
      test -f "$file" && test -x "$file" && test ! -L "$file" || exit 1
    done
    sha256sum --strict -c <<'SUMS' || exit 1
    ${site.ownerSha256}  sophia-panel-owner
    ${site.runSha256}  run
    ${site.logRunSha256}  log-run
    SUMS
    grep -aFq '${site.publicKey}' sophia-panel-owner || exit 1
    grep -aFq '${site.publicKey}' "${panel}/bin/lom-panel-sheet" || exit 1
    )
  '';
  sealed = ''
    cd "$out"
    grep -aFq '${review.siblingSha256}' target/release/sophia || exit 1
    grep -aFq 'lom-panel-sheet' target/release/sophia || exit 1
    bash ${./check-panel.sh} "$PWD/target/release/lom-panel-sheet" "${review.siblingSha256}"
    for file in target/release/lom target/release/lom-panel-sheet; do
      test -x "$file" && test ! -L "$file" || exit 1
      grep -Fxq -- "$(sha256sum "$file")" SHA256SUMS || exit 1
    done
    echo '${review.recoverySha256}  target/release/lom' | sha256sum --strict -c
  '';
}
