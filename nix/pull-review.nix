# Pure checks shared by the evaluator and the offline controls.
let
  hex = n: v: builtins.isString v && builtins.match "[0-9a-f]{${toString n}}" v != null;
  names = [ "bemenu-sophia" "konche" "konche-closure" "sophia-battery" "sophia-colour-c" "sophia-colour-rs" "sophia-focus-demo" "sophia-network" "sophia-volume" ];
  providers = [ "sophia-battery" "sophia-network" "sophia-volume" ];
  sdkRs = "b00260dfe7cedf7a6dc37cc7f8195a8f9da3d4cb";
  sdkC = "fe34192a5e93256d514d8807893a66d93dc0cd10";
  source = "git+https://github.com/sophia-org/sophia-desktop-sdk-rs?rev=${sdkRs}#${sdkRs}";
in {
  inherit names providers sdkRs sdkC;
  validPins = { sophia, konche, bemenu, focus, focusNarHash }:
    builtins.all (hex 40) [ sophia konche bemenu focus ]
    && builtins.match "sha256-[A-Za-z0-9+/]{43}=" focusNarHash != null;
  approved = pins: review:
    review != null && (review.pins or null) == pins
    && builtins.attrNames review.clients == names
    && builtins.all (hex 64) (builtins.attrValues review.clients);
  # Reject even a second SDK revision, including transitive dependencies.
  locked = required: packages:
    let
      sdk = builtins.filter (p:
        (builtins.match "sophia-.*" p.name != null &&
          !(builtins.elem p.name [ "sophia-focus-demo" "sophia-shell-gpu" ]))
        || builtins.match ".*sophia-desktop-sdk-rs.*" (p.source or "") != null) packages;
    in builtins.all (p: (p.source or null) == source) sdk
      && builtins.all (name: builtins.any (p: p.name == name) sdk) required;
}
