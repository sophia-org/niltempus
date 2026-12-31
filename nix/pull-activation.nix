{ pkgs, desktop }:
{
  pull-vt = pkgs.runCommandCC "sophia-pull-vt" {
    nativeBuildInputs = [ pkgs.pkg-config ];
    buildInputs = [ pkgs.elogind ];
  } ''
    mkdir -p "$out"
    cc -std=c11 -O2 -Wall -Wextra -Werror $(pkg-config --cflags libelogind) \
      ${../tools/pull-vt/controller.c} -o "$out/controller" $(pkg-config --libs libelogind)
    cc -std=c11 -O2 -Wall -Wextra -Werror $(pkg-config --cflags libelogind) \
      ${../tools/pull-vt}/check.c -o check-vt $(pkg-config --libs libelogind)
    ./check-vt
    for name in seat.rules activate; do
      substitute "${../tools/pull-vt}/$name" "$out/$name" --replace-fail '@bundle@' "$out"
    done
    chmod 0755 "$out/activate"
    bash -n "$out/activate"
  '';
  pull-default = pkgs.runCommand "sophia-pull-default" {} ''
    mkdir -p "$out"
    # Nothing this login can reach may be a retired client.
    bash ${./check-retired.sh} ${desktop} ${pkgs.closureInfo { rootPaths = [ desktop ]; }}/store-paths
    cp ${../tools/default-login/run} "$out/run"
    for name in login.policy login.rules; do
      substitute "${../tools/default-login}/$name" "$out/$name" \
        --replace-fail '@id@' '${desktop.releaseId}'
    done
    substitute ${../tools/default-login/activate} "$out/activate" \
      --replace-fail '@bundle@' "$out" --replace-fail '@desktop@' '${desktop}' \
      --replace-fail '@id@' '${desktop.releaseId}'
    chmod 0755 "$out/activate" "$out/run"
    bash -n "$out/activate"
    sh -n "$out/run"
    cmp "$out/run" ${../tools/default-login/run}
    cmp "${desktop}/bin/sophia-pull-login" "${desktop.pullLogin}/bin/login"
  '';
}
