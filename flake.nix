{
  description = "The niltempus desktop: Sophia, Hagia, Konche and kleis, built as one release";

  # The components and their reviewed bytes are pinned in nix/release.nix.
  # These inputs are what builds them, and the separate dock.
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/c59305bab2065cfecc4944690d9eedbb56f3a9fa";
    crane.url = "github:ipetkov/crane";
    rust-overlay = {
      url = "github:oxalica/rust-overlay";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    provlita = {
      url = "github:sophia-org/provlita/da4a15adb9a6555441653a9dd9ec0e4d69f3d6af";
      flake = false;
    };
  };

  outputs = { self, nixpkgs, crane, rust-overlay, provlita }:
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

      revision = input: input.rev or (throw "${input} has uncommitted changes; commit them to build the desktop");

      # The release is named by every locked input's content and commit,
      # which the manifest records: one name is always one release, and any
      # change, even a new commit of the same tree, names a new one. The
      # profile names the components by their installed paths under it.
      desktopFor = { sources, pull }:
      let
      inherit (sources) sophia hagia konche kleis narthex;
      hagiaPackage = hagia.packages.${system}.default;
      narthexPackage = narthex.packages.${system}.default;
      sdk = "${hagia}/vendor/sophia-desktop-sdk";
      sdkRevision = (builtins.fromJSON (builtins.readFile "${sdk}/manifest.json")).revision;
      sophiaPackage = pull.package;
      releaseId = "niltempus-" + builtins.substring 0 20 (builtins.hashString "sha256"
        (lib.concatMapStringsSep "\n" (input: "${input.narHash} ${revision input}")
          [ self sophia hagia narthex konche kleis ] + pull.identity));
      installed = "/opt/sophia-niltempus-desktop/releases/${releaseId}/target/release";
      verifier = import ./nix/pull-login.nix { inherit pkgs; }
        "/opt/sophia-niltempus-desktop/releases/${releaseId}";
      wallpaper = import ./nix/wallpaper.nix { inherit pkgs; source = ./assets/wallpaper/strait.svg; };
      profile = pkgs.replaceVars ./profiles/desktop.kdl {
        share = "/opt/sophia-niltempus-desktop/releases/${releaseId}/share/sophia-niltempus-desktop";
        hagia = "${installed}/hagia";
        konche = "${installed}/konche";
        koncheLauncher = "${installed}/konche-launcher";
        kleis = "${installed}/kleis";
        focusDemo = "${installed}/sophia-focus-demo";
        colourC = "${installed}/sophia-colour-c";
        colourRs = "${installed}/sophia-colour-rs";
        batteryProvider = "${installed}/sophia-battery";
        networkProvider = "${installed}/sophia-network";
        volumeProvider = "${installed}/sophia-volume";
        DEFAULT_AUDIO_SINK = null;
        DEFAULT_AUDIO_SOURCE = null;
      };
      components = lib.genAttrs pull.names (name: "${pull.clients}/bin/${name}")
        // { kleis = "${kleis.packages.${system}.default}/bin/kleis"; };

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
        passthru = { inherit releaseId; pullLogin = verifier; };
      } ''
        cmp ${pull.manifest} ${pull.clients}/SHA256SUMS
        bash ${./tools/pull-login/stage.sh} ${self} ${sophia} ${verifier}/bin/verify
        for component in '"panel" "bar"' '"menu" "application-launcher"'; do
          grep -A4 "shell-component $component" ${profile} > role
          grep -q 'gpu "denied"' role
          grep -qE 'executable "${installed}/konche(-launcher)?"' role
        done
        # The launcher checks Hagia's WM environment contract at every login;
        # check the packaged Hagia against the same line now.
        hagia=${hagiaPackage}/bin/hagia
        expected=$(sed -n "s/^expected='\(.*\)'$/\1/p" ${self}/tools/installed/sophia-niltempus-desktop-session)
        contract=$($hagia config check-environment-contract)
        test -n "$expected" && test "$contract" = "$expected" \
          || { echo "Hagia does not confirm the WM environment contract: $contract" >&2; exit 1; }

        mkdir check
        : > check/private-config
        printf '#!${pkgs.bash}/bin/sh\nset -eu\ntest "$#" = 1\nexec %s config check --config="$1"\n' "$hagia" > check/policy-checker
        chmod 0755 check/policy-checker
        sed -E \
          -e "s|${installed}/hagia\"|${hagiaPackage}/bin/hagia\"|" \
          ${lib.concatStringsSep " " (lib.mapAttrsToList
            (name: path: ''-e "s|${installed}/${name}\"|${path}\"|g"'') components)} \
          -e "s|^([[:space:]]*config )\"[^\"]*\"|\1\"$PWD/check/private-config\"|" \
          ${profile} > check/desktop.kdl
        if grep -q "${installed}" check/desktop.kdl; then
          echo "the profile names an installed path the check does not cover" >&2
          exit 1
        fi
        ${sophiaPackage}/bin/sophia config check-session-profile \
          --desktop-profile=$PWD/check/desktop.kdl --default-wm=${hagiaPackage}/bin/hagia \
          --policy-checker=$PWD/check/policy-checker | tee check/preflight.log
        test "$(grep '^sophia_session_profile_preflight ' check/preflight.log)" \
          = "sophia_session_profile_preflight schema=1 status=accepted policy=validated"

        draw=${sophiaPackage}/bin/sophia-draw-raster
        if [[ ! -e "$draw" && ! -L "$draw" ]]; then draw=none; fi
        built=$(date -u -d @${toString self.lastModified} +%Y-%m-%dT%H:%M:%SZ)
        ${xtask}/bin/xtask assemble-nix \
          --out=$out --built-at-utc=$built --release-id=${releaseId} \
          --repo=$PWD/repo --integration-commit=${revision self} \
          --sophia-tree=$PWD/session --sophia-rev=${revision sophia} \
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
          --file=bin/sophia-pull-login=${verifier}/bin/login \
          ${lib.concatStringsSep " " (lib.mapAttrsToList
            (name: path: "--file=target/release/${name}=${path}") components)} \
          --file=share/sophia-niltempus-desktop/wallpaper-2560x1440.ppm=${wallpaper}/wallpaper-2560x1440.ppm \
          --file=share/sophia-niltempus-desktop/wallpaper-1920x1080.ppm=${wallpaper}/wallpaper-1920x1080.ppm \
          --file=share/sophia-niltempus-desktop/desktop.kdl=${profile}
        (cd "$out/target/release" && sha256sum --strict -c ${pull.manifest})
        bash ${./nix/check-retired.sh} "$out"
      '';
      pullPackages = import ./nix/pull.nix { inherit pkgs system craneLib desktopFor; };
      release = pullPackages (import ./nix/release.nix);
    in
    {
      # Another set of pins and reviewed bytes, for a trial or a site flake.
      lib = { inherit pullPackages; };
      packages.${system} = release // {
        inherit xtask;
        # A dock for another desktop. This one does not contain it.
        provlita = import ./nix/provlita.nix { inherit pkgs craneLib; source = provlita; };
        desktop = release.desktop-pull;
        default = release.desktop-pull;
      };
    };
}
