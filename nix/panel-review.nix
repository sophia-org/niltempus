# The site supplies this decision independently of the outputs under review.
{ sophia, recovery, panelLom, site, review }:
let
  valid = pattern: value: builtins.isString value && builtins.match pattern value != null;
  sha = valid "[0-9a-f]{64}";
  pin = input:
    if valid "[0-9a-f]{40}" (input.rev or null)
      && valid "sha256-[A-Za-z0-9+/]{43}=" (input.narHash or null)
    then { inherit (input) rev narHash; }
    else throw "Panel requires locked Git inputs";
  lock = builtins.fromTOML (builtins.readFile (panelLom.outPath + "/Cargo.lock"));
  sdkRev = import ./sdk-pin.nix lock.package;
  session = builtins.hashFile "sha256"
    (sophia.outPath + "/crates/sophia-session/src/live_session/metadata_shell/component_session/sheet_launch.rs");
  entry = builtins.hashFile "sha256" (panelLom.outPath + "/crates/panel-role/src/entry.rs");
in
if !(builtins.isAttrs site && site == {
  service = "sophia-panel-owner";
  socket = "/run/sophia-panel/owner.sock";
  inherit (site) publicKey ownerSha256 runSha256 logRunSha256;
} && builtins.all sha [ site.publicKey site.ownerSha256 site.runSha256 site.logRunSha256 ])
then throw "Missing or invalid panel owner site record"
else if !(builtins.isAttrs review && sha (review.siblingSha256 or null)
  && sha (review.recoverySha256 or null))
then throw "Missing reviewed panel or recovery digest"
else if builtins.elem session [
  "3fa75e9bd4d19ddb85244e8e013dc11f56c66dcc42b16b686e3695935083c019"
  "10b5ee75ca3a988ada8f414e70e5d146f9fd1218db7726f5e14747a25b384e3e"
] || entry == "3dc4c28febe8832edca6d834933cb62cb46716922e515447674642cc33917d06"
then throw "Panel launch is closed in these sources"
else if builtins.seq sdkRev review != {
  inherit sdkRev;
  inputs = builtins.mapAttrs (_: pin) { inherit sophia recovery panelLom; };
  siteSha256 = builtins.hashString "sha256" (builtins.toJSON site);
  sessionSha256 = session;
  entrySha256 = entry;
  inherit (review) siblingSha256 recoverySha256;
}
then throw "Panel review does not match sources or site"
else builtins.hashString "sha256" (builtins.toJSON review)
