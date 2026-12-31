# The operator's explicit Void profile is separate from the daily packages and WM trials.
{ pkgs, system, craneLib, desktopFor }:
{ pins, review ? null }:
let
  policy = import ./pull-review.nix;
  github = name: rev: builtins.getFlake "github:sophia-org/${name}/${rev}";
  sources = {
    sophia = github "sophia" pins.sophia;
    konche = github "konche" pins.konche;
    bemenu = github "bemenu" pins.bemenu;
    hagia = github "hagia" "eb3697707787f207d4a9a062618dc0c77e5a95fa";
    kleis = github "kleis" "a122e3339060ea95677e8247d1e418fed32a8a1c";
    narthex = github "narthex" "90402cb28e7fa965448613394d2ed905b4d79270";
  };
  demo = builtins.fetchTree {
    type = "git";
    url = "ssh://git@github.com/sophia-org/pinentry-sophia.git";
    rev = pins.focus;
    narHash = pins.focusNarHash;
  };
  # Session starts these to read the host for the bar, which cannot.
  services = builtins.fetchTree {
    type = "github";
    owner = "sophia-org";
    repo = "sophia-services";
    rev = "8ae67d66485089f6367241c9dcbb119f4b95aa06";
    narHash = "sha256-isq8VLEUzaUnqgah8sE8/r17jAxUzYJzAC2D25EUAPw=";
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
    assert policy.locked [ "sophia-application-client" ] (lock demo);
    import ./pull-clients.nix {
      inherit pkgs craneLib;
      inherit (sources) bemenu;
      konche = sources.konche.packages.${system}.konche;
      demo = demo.outPath;
      services = services.outPath;
      sdkRs = sdk "rust" "rs" policy.sdkRs;
      sdkC = sdk "c" "c" policy.sdkC;
    };
  pull = {
    inherit clients;
    inherit (policy) names providers;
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
    "Supply all the independently reviewed hashes for these exact pull inputs";
    desktopFor { inherit sources pull; };
in
assert policy.validPins pins;
{
  pull-clients = clients;
  desktop-pull = desktop;
  pull-login = desktop.pullLogin;
} // import ./pull-activation.nix { inherit pkgs desktop; }
