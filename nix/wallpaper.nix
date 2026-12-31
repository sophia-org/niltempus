# The still background, drawn once from its SVG at the exact size of each named
# output. Sophia reads only binary PPM, and only at the output's own size.
{ pkgs, source }:
pkgs.runCommand "niltempus-wallpaper" {
  nativeBuildInputs = [ pkgs.librsvg pkgs.netpbm ];
} ''
  mkdir "$out"
  for size in 2560x1440 1920x1080; do
    w=''${size%x*} h=''${size#*x} image=$out/wallpaper-$size.ppm
    rsvg-convert --width="$w" --height="$h" --background-color=#142E50 ${source} > drawn.png
    pngtopnm drawn.png > "$image"
    printf 'P6\n%s %s\n255\n' "$w" "$h" > header
    cmp -n "$(stat -c %s header)" header "$image"
    test "$(stat -c %s "$image")" = $(($(stat -c %s header) + w * h * 3))
  done
''
