# The operator's explicit Void profile is separate from the daily packages and WM trials.
{ pkgs, system, craneLib, desktopFor }:
{ pins, review ? null }:
let
  policy = import ./pull-review.nix;
  github = name: rev: builtins.getFlake "github:sophia-org/${name}/${rev}";
  sources = {
    sophia = github "sophia" pins.sophia;
    lom = github "lom" pins.lom;
    bemenu = github "bemenu" pins.bemenu;
    hagia = github "hagia" "f969e7b0ac30a47d696fc7d727038626734fc068";
    kleis = github "kleis" "192c6cb43c03d032df0f2423a52d96ade048fb86";
    narthex = github "narthex" "0d960d7c6de9cde791a588cbc3ea523a317ba8fb";
  };
  demo = builtins.fetchTree {
    type = "git";
    url = "ssh://git@github.com/sophia-org/pinentry-sophia.git";
    rev = pins.focus;
    narHash = pins.focusNarHash;
  };
  # Sophia's importers already checked these complete upstream trees.
  sdk = language: suffix: revision:
    let
      base = "${sources.sophia}/vendor/${language}-desktop-sdk";
      manifest = builtins.fromJSON (builtins.readFile "${base}/manifest.json");
    in assert manifest.revision == revision &&
      manifest.repository == "https://github.com/sophia-org/sophia-desktop-sdk-${suffix}";
    "${base}/source";
  lock = src: (builtins.fromTOML (builtins.readFile "${src}/Cargo.lock")).package;
  clients =
    assert policy.locked [ "sophia-shell-client" "sophia-service-client" ] (lock sources.lom);
    assert policy.locked [ "sophia-application-client" ] (lock demo);
    import ./pull-clients.nix {
      inherit pkgs craneLib;
      inherit (sources) lom bemenu;
      demo = demo.outPath;
      sdkRs = sdk "rust" "rs" policy.sdkRs;
      sdkC = sdk "c" "c" policy.sdkC;
    };
  pull = {
    inherit clients;
    inherit (policy) names;
    identity = "pull-v1-" + builtins.hashString "sha256" (builtins.toJSON review);
    manifest = pkgs.writeText "reviewed-pull-clients" (builtins.concatStringsSep ""
      (map (name: "${review.clients.${name}}  ${name}\n") policy.names));
    package = sources.sophia.packages.${system}.sophia-pull-popout.overrideAttrs (_: {
      SOPHIA_PULL_FOCUS_SHA256 = review.clients.sophia-focus-demo;
      SOPHIA_PULL_COLOUR_C_SHA256 = review.clients.sophia-colour-c;
      SOPHIA_PULL_COLOUR_RS_SHA256 = review.clients.sophia-colour-rs;
    });
  };
  desktop = assert pkgs.lib.assertMsg (policy.approved pins review)
    "Supply all five independently reviewed hashes for these exact pull inputs";
    desktopFor { inherit sources pull; };
in
assert policy.validPins pins;
{
  pull-clients = clients;
  desktop-pull = desktop;
  pull-login = desktop.pullLogin;
} // import ./pull-activation.nix { inherit pkgs desktop; }
