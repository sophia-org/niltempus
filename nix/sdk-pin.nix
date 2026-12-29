# Check the resolved Git commit as well as the requested rev. Lom owns
# sophia-shell-gpu locally, so it is not an SDK package.
packages:
let
  rev = "71b3e74ed070688f403ab1790c5543643026d93c";
  source = "git+https://github.com/sophia-org/sophia-desktop-sdk-rs?rev=${rev}#${rev}";
  names = [
    "sophia-9p-client" "sophia-9p-records" "sophia-desktop-ids"
    "sophia-image-producer" "sophia-isb" "sophia-launch-client"
    "sophia-lock-protocol" "sophia-pixel-transfer" "sophia-ring-transport"
    "sophia-shell-client" "sophia-shell-protocol"
  ];
  sdk = builtins.filter (p: builtins.elem p.name names
    || builtins.match ".*sophia-desktop-sdk-rs.*" (p.source or "") != null) packages;
in
if builtins.sort builtins.lessThan (map (p: p.name) sdk) == names
  && builtins.all (p: (p.source or null) == source) sdk
then rev
else throw "Lom Cargo.lock must pin the complete official Sophia SDK at ${rev}"
