# No store inputs, fetches or builds.
let
  p = import ./pull-review.nix;
  pins = {
    sophia = p.sdkRs; konche = p.sdkC; focus = p.sdkRs;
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
assert !(p.approved pins { pins = pins // { konche = p.sdkRs; }; inherit clients; });
assert check clients;
# Konche fills both roles. A retired client is neither a pin nor a reviewed file.
assert builtins.all (name: builtins.elem name p.names) [ "konche" "konche-launcher" ];
assert builtins.all (name: builtins.match ".*(lom|bemenu).*" name == null) p.names;
assert !(builtins.tryEval (p.approved (pins // { bemenu = p.sdkC; }) { inherit pins clients; })).value;
assert !(check (clients // { bemenu-sophia = digest; }));
assert !(check (removeAttrs clients [ "konche-launcher" ] // { lom = digest; }));
assert !(check (clients // { konche = "abc"; }));
assert !(check (builtins.removeAttrs clients [ "sophia-focus-demo" ]));
assert !(check (clients // { extra = digest; }));
assert locked [ package ];
assert !(locked []);
assert !(locked [ (builtins.removeAttrs package [ "source" ]) ]);
assert !(locked [ package (package // { source = "${package.source}0"; }) ]);
true
