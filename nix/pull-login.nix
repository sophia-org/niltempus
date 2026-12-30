{ pkgs }: releaseDir:
pkgs.runCommandCC "pull-verifier" {
  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = [ pkgs.elogind ];
} ''
  mkdir -p "$out/bin"
  cc -std=c11 -O2 -Wall -Wextra -Werror '-DRELEASE_DIR="${releaseDir}"' \
    ${../tools/pull-login}/verify.c -o "$out/bin/verify"
  cc -std=c11 -O2 -Wall -Wextra -Werror '-DRELEASE_DIR="${releaseDir}"' \
    $(pkg-config --cflags libelogind) ${../tools/pull-login}/login.c \
    -o "$out/bin/login" $(pkg-config --libs libelogind)
  cc -std=c11 -O2 -Wall -Wextra -Werror '-DRELEASE_DIR="${releaseDir}"' $(pkg-config --cflags libelogind) \
    ${../tools/pull-login}/seat_test.c -o seat-test
  ./seat-test
''
