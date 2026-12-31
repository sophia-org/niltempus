{
  description = "The niltempus desktop: Sophia, Hagia, Lom, Bemenu and kleis, built as one release";

  # Each component is a flake input that follows its main branch; `nix flake
  # update` moves them and flake.lock records what was built. Build work in
  # progress with `--override-input NAME git+file:///path?ref=BRANCH`.
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/c59305bab2065cfecc4944690d9eedbb56f3a9fa";
    crane.url = "github:ipetkov/crane";
    rust-overlay = {
      url = "github:oxalica/rust-overlay";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    sophia = {
      url = "github:sophia-org/sophia/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    hagia = {
      url = "github:sophia-org/hagia/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    narthex = {
      url = "github:sophia-org/narthex/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    lom = {
      url = "github:sophia-org/lom/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    bemenu = {
      url = "github:sophia-org/bemenu/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    kleis = {
      url = "github:sophia-org/kleis/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    provlita = {
      url = "github:sophia-org/provlita/da4a15adb9a6555441653a9dd9ec0e4d69f3d6af";
      flake = false;
    };
  };

  outputs = inputs@{ self, nixpkgs, crane, rust-overlay, sophia, hagia, narthex, lom, bemenu, kleis, provlita }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        overlays = [ (import rust-overlay) ];
      };
      lib = pkgs.lib;
      toolchain = pkgs.rust-bin.stable."1.96.1".minimal;
      craneLib = (crane.mkLib pkgs).overrideToolchain toolchain;

      # Every git dependency, Sophia's crates included, is fetched as
      # Cargo.lock names it.
      xtaskSrc = craneLib.cleanCargoSource self;
      cargoVendorDir = craneLib.vendorCargoDeps { src = xtaskSrc; };

      # The session recipe tool (xtask) and the host checker the session runs.
      xtaskArgs = {
        pname = "niltempus-xtask";
        version = "0.1.0";
        src = xtaskSrc;
        inherit cargoVendorDir;
        strictDeps = true;
        cargoExtraArgs = "--locked -p xtask --bins";
        nativeBuildInputs = [ pkgs.pkg-config ];
        buildInputs = [ pkgs.libxkbcommon ];
        doCheck = false;
      };
      xtask = craneLib.buildPackage (xtaskArgs // {
        cargoArtifacts = craneLib.buildDepsOnly xtaskArgs;
      });

      provlitaPackage = import ./nix/provlita.nix {
        inherit pkgs craneLib;
        source = provlita;
        vulkanLoader = lom.packages.${system}.vulkan-loader;
      };
      revision = input: input.rev or (throw "${input} has uncommitted changes; commit them to build the desktop");

      # The release is named by every locked input's content and commit,
      # which the manifest records: one name is always one release, and any
      # change, even a new commit of the same tree, names a new one. The
      # profile names the components by their installed paths under it.
      desktopFor = { withDock ? false, drawHost ? null, panel ? null, sources ? inputs, wmTrial ? null, pull ? null }:
      assert pull == null || (wmTrial == null && panel == null && drawHost == null && !withDock);
      let
      pulling = pull != null;
      narthex = sources.narthex or inputs.narthex;
      narthexPackage = narthex.packages.${system}.default;
      inherit (sources) hagia bemenu kleis;
      hagiaPackage = hagia.packages.${system}.default;
      wm = if wmTrial == null then "hagia" else "hagia-private";
      wmBinary = if wmTrial == null then "${hagiaPackage}/bin/hagia" else wmTrial.binary;
      sdk = "${hagia}/vendor/sophia-desktop-sdk";
      sdkRevision = (builtins.fromJSON (builtins.readFile "${sdk}/manifest.json")).revision;
      qualified = panel != null;
      host = if qualified then panel.host else if drawHost != null then drawHost else sources.sophia;
      # The matched login runs Konche as its bar. The others run Lom.
      barName = if pulling then "konche" else "lom";
      bar = if qualified then panel.lom else sources.${barName};
      sophiaPackage = if pulling then pull.package else if wmTrial != null then wmTrial.package
        else if qualified then panel.package else host.packages.${system}.sophia;
      # Only the paired variant enables the lean frame transaction at login.
      repo = if wmTrial != null then wmTrial.repo else if !qualified then self else pkgs.runCommand "panel-launcher" {} ''
        cp -r ${self} "$out"
        chmod -R u+w "$out/tools/installed"
        substituteInPlace "$out/tools/installed/sophia-niltempus-desktop-session" \
          --replace-fail '"--wm-transport=9p2000.L" "$@"' \
          '"--wm-transport=9p2000.L" --experimental-native-frame-transaction --experimental-native-frame-terminal-only --experimental-native-frame-lean "$@"'
      '';
      variant = if pulling then pull.identity else if wmTrial != null then wmTrial.identity
        else if qualified then "panel-${panel.identity}" else if drawHost != null then "draw" else "";
      releaseId = "niltempus-" + builtins.substring 0 20 (builtins.hashString "sha256"
        (lib.concatMapStringsSep "\n" (input: "${input.narHash} ${revision input}")
          ([ self host hagia narthex bar bemenu kleis ] ++ lib.optional withDock provlita) + variant));
      installed = "/opt/sophia-niltempus-desktop/releases/${releaseId}/target/release";
      verifier = import ./nix/pull-login.nix { inherit pkgs; }
        "/opt/sophia-niltempus-desktop/releases/${releaseId}";
      windows = [ "sophia-focus-demo" "sophia-colour-c" "sophia-colour-rs" ] ++ pull.providers or [];
      profileTemplate = if pulling then ./profiles/pull.kdl else if withDock then pkgs.writeText "desktop-dock.kdl"
        (builtins.replaceStrings [ "    application-catalog \"installed\"" ] [ ''
            shell-component "dock" "dock" {
                executable "@provlita@"
                transport "9p2000.L"
                config "@dockConfig@"
                gpu "direct"
                reservation "bottom" 64
            }
            application-catalog "installed"
        '' ] (builtins.readFile ./profiles/desktop.kdl)) else ./profiles/desktop.kdl;
      dockConfig = pkgs.writeText "provlita-config.kdl" (builtins.readFile ./profiles/provlita.kdl);
      dockSource = pkgs.writeText "provlita-source" "${revision provlita}\n";
      profile = pkgs.replaceVars profileTemplate ({
        hagia = "${installed}/${wm}";
        ${barName} = "${installed}/${barName}";
        bemenu = "${installed}/bemenu-sophia";
        kleis = "${installed}/kleis";
      } // lib.optionalAttrs pulling {
        focusDemo = "${installed}/sophia-focus-demo";
        colourC = "${installed}/sophia-colour-c";
        colourRs = "${installed}/sophia-colour-rs";
        batteryProvider = "${installed}/sophia-battery";
        networkProvider = "${installed}/sophia-network";
        volumeProvider = "${installed}/sophia-volume";
        DEFAULT_AUDIO_SINK = null;
        DEFAULT_AUDIO_SOURCE = null;
      } // lib.optionalAttrs withDock {
        provlita = "${installed}/provlita";
        dockConfig = "/opt/sophia-niltempus-desktop/releases/${releaseId}/share/sophia-niltempus-desktop/provlita.kdl";
      });
      components = {
        bemenu-sophia = "${bemenu.packages.${system}.bemenu-sophia}/bin/bemenu-sophia";
        kleis = "${kleis.packages.${system}.default}/bin/kleis";
      } // lib.optionalAttrs (!pulling) {
        lom = "${if qualified then bar.packages.${system}.lom-lean else bar.packages.${system}.default}/bin/lom";
      } // lib.optionalAttrs pulling (lib.genAttrs pull.names
        (name: "${pull.clients}/bin/${name}")) // lib.optionalAttrs withDock { provlita = "${provlitaPackage}/bin/provlita"; };

      # The release as the session runs it. The build time is the newest
      # input's commit time, so the same lock builds the same release.
      #
      # Before anything is laid out, Sophia checks the profile and Hagia its
      # policy, as at login. The check reads a copy that names the store
      # binaries instead of the installed paths, and an empty file for each
      # component's private config: those live in the user's home, which the
      # build cannot read, and only their presence is checked here.
      in pkgs.runCommand "niltempus-desktop-${releaseId}" {
        # git hashes the vendored C SDK snapshot to check its revision.
        nativeBuildInputs = [ pkgs.bash pkgs.coreutils pkgs.gnused pkgs.gawk pkgs.gnugrep pkgs.git ];
        passthru = { inherit releaseId; } // lib.optionalAttrs pulling { pullLogin = verifier; };
      } ''
        ${lib.optionalString qualified panel.check}
        ${lib.optionalString pulling ''
          cmp ${pull.manifest} ${pull.clients}/SHA256SUMS
          bash ${./tools/pull-login/stage.sh} ${self} ${host} ${verifier}/bin/verify
          grep -A4 'shell-component "panel" "bar"' ${profile} | grep -q 'gpu "denied"'
        ''}
        # The launcher checks Hagia's WM environment contract at every login;
        # check the packaged Hagia against the same line now.
        hagia=${hagiaPackage}/bin/hagia
        expected=$(sed -n "s/^expected='\(.*\)'$/\1/p" ${self}/tools/installed/sophia-niltempus-desktop-session)
        contract=$($hagia config check-environment-contract)
        test -n "$expected" && test "$contract" = "$expected" \
          || { echo "Hagia does not confirm the WM environment contract: $contract" >&2; exit 1; }
        ${lib.optionalString withDock ''${components.provlita} check --config ${dockConfig}''}

        mkdir check
        : > check/private-config
        printf '#!${pkgs.bash}/bin/sh\nset -eu\ntest "$#" = 1\nexec %s config check --config="$1"\n' "$hagia" > check/policy-checker
        chmod 0755 check/policy-checker
        sed -E \
          -e "s|${installed}/${wm}|${wmBinary}|" \
          -e "s|${installed}/${barName}|${components.${barName}}|" \
          -e "s|${installed}/bemenu-sophia|${components.bemenu-sophia}|" \
          -e "s|${installed}/kleis|${components.kleis}|g" \
          ${lib.optionalString pulling (lib.concatMapStringsSep " "
            (name: ''-e "s|${installed}/${name}|${components.${name}}|g"'') windows)} \
          ${lib.optionalString withDock ''-e "s|${installed}/provlita|${components.provlita}|g"''} \
          -e "s|^([[:space:]]*config )\"[^\"]*\"|\1\"$PWD/check/private-config\"|" \
          ${profile} > check/desktop.kdl
        if grep -q "${installed}" check/desktop.kdl; then
          echo "the profile names an installed path the check does not cover" >&2
          exit 1
        fi
        ${sophiaPackage}/bin/sophia config check-session-profile \
          --desktop-profile=$PWD/check/desktop.kdl --default-wm=${wmBinary} \
          --policy-checker=$PWD/check/policy-checker | tee check/preflight.log
        test "$(grep '^sophia_session_profile_preflight ' check/preflight.log)" \
          = "sophia_session_profile_preflight schema=1 status=accepted policy=validated"

        draw=${sophiaPackage}/bin/sophia-draw-raster
        ${lib.optionalString (drawHost == null) ''
          if [[ ! -e "$draw" && ! -L "$draw" ]]; then draw=none; fi
        ''}
        built=$(date -u -d @${toString self.lastModified} +%Y-%m-%dT%H:%M:%SZ)
        ${xtask}/bin/xtask assemble-nix \
          --out=$out --built-at-utc=$built --release-id=${releaseId} \
          --repo=${if pulling then "$PWD/repo" else repo} --integration-commit=${revision self} \
          --sophia-tree=${if pulling then "$PWD/session" else host} --sophia-rev=${revision host} \
          --sophia=${sophiaPackage}/bin/sophia \
          --factotum=${sophiaPackage}/bin/sophia-factotum \
          --pam-helper=${sophiaPackage}/bin/sophia-factotum-pam \
          --draw-raster="$draw" \
          --xtask=${xtask}/bin/xtask --preflight=${xtask}/bin/active-session-preflight \
          --hagia=$hagia --hagia-commit=${revision hagia} \
          --narthex=${narthexPackage}/bin/narthex --narthex-commit=${revision narthex} \
          --profile=${hagia}/examples/config/default.kdl \
          --c-sdk=${sdk} --c-sdk-rev=${sdkRevision} \
          --verifier-interpreter=${pkgs.bash}/bin/bash \
          ${lib.optionalString (wmTrial != null) wmTrial.files} \
          ${lib.optionalString qualified panel.files} \
          ${lib.optionalString pulling "--file=bin/sophia-pull-login=${verifier}/bin/login"} \
          ${lib.optionalString pulling (lib.concatMapStringsSep " "
            (name: "--file=target/release/${name}=${components.${name}}") windows)} \
          --file=target/release/${barName}=${components.${barName}} \
          ${lib.optionalString pulling "--file=target/release/konche-closure=${components.konche-closure}"} \
          --file=target/release/bemenu-sophia=${components.bemenu-sophia} \
          --file=target/release/kleis=${components.kleis} \
          ${lib.optionalString withDock ''--file=target/release/provlita=${components.provlita}''} \
          ${lib.optionalString withDock ''--file=share/sophia-niltempus-desktop/provlita-source=${dockSource}''} \
          ${lib.optionalString withDock ''--file=share/sophia-niltempus-desktop/provlita.kdl=${dockConfig}''} \
          --file=share/sophia-niltempus-desktop/desktop.kdl=${profile}
        ${lib.optionalString qualified panel.sealed}
        ${lib.optionalString pulling ''
          (cd "$out/target/release" && sha256sum --strict -c ${pull.manifest})
          test ! -e "$out/target/release/lom-panel-sheet"
        ''}
      '';
      desktop = desktopFor {};
      desktop-dock = desktopFor { withDock = true; };
    in
    {
      # A site flake supplies its own locked inputs. Ordinary packages neither
      # fetch those trees nor select a site owner.
      lib.pullPackages = import ./nix/pull.nix { inherit pkgs system craneLib desktopFor; };
      lib.desktopWithDraw = drawHost:
        assert lib.assertMsg (builtins.pathExists (drawHost.outPath + "/crates/sophia-runtime/src/bin/sophia-draw-raster.rs"))
          "The draw variant requires a matching Sophia raster helper";
        desktopFor { inherit drawHost; };
      lib.desktopWithPanel = args: desktopFor {
        panel = import ./nix/qualified-panel.nix { inherit pkgs craneLib system; } args;
      };
      packages.${system} = {
        inherit xtask desktop desktop-dock;
        provlita = provlitaPackage;
        default = desktop;
      } // import ./nix/wm-trial.nix { inherit self desktopFor system pkgs lib; };
    };
}
