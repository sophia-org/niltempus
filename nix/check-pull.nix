# No store inputs, fetches or builds.
let
  p = import ./pull-review.nix;
  pins = {
    sophia = p.sdkRs; konche = p.sdkRs; bemenu = p.sdkC; focus = p.sdkRs;
    focusNarHash = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
  };
  digest = builtins.hashString "sha256" "fixture";
  clients = builtins.listToAttrs (map (name: { inherit name; value = digest; }) p.names);
  check = entries: p.approved pins { inherit pins; clients = entries; };
  package = {
    name = "sophia-shell-client";
    source = "git+https://github.com/sophia-org/sophia-desktop-sdk-rs?rev=${p.sdkRs}#${p.sdkRs}";
  };
  locked = p.locked [ package.name ];
  # The refusal must precede evaluation of any release inputs.
  packages = import ./pull.nix {
    pkgs.lib.assertMsg = ok: reason: if ok then true else throw reason;
    desktopFor = _: "assembled";
    system = "x86_64-linux";
    craneLib = {};
  };
  accepted = args: (builtins.tryEval (packages (args // { inherit pins; })).desktop-pull).success;
in
assert p.validPins pins;
assert !(accepted {});
assert !(accepted { review = { inherit pins; clients = {}; }; });
assert accepted { review = { inherit pins clients; }; };
assert !(p.validPins (pins // { konche = "master"; }));
assert !(p.approved pins null);
assert !(p.approved pins { pins = pins // { konche = p.sdkC; }; inherit clients; });
assert check clients;
assert !(check (clients // { konche = "abc"; }));
assert !(check (builtins.removeAttrs clients [ "sophia-focus-demo" ]));
assert !(check (clients // { extra = digest; }));
assert locked [ package ];
assert !(locked []);
assert !(locked [ (builtins.removeAttrs package [ "source" ]) ]);
assert !(locked [ package (package // { source = "${package.source}0"; }) ]);
true
