# The one release this flake builds. Change the pins, build `pull-clients`,
# review its files, then write their hashes here. A build never approves itself.
{
  pins = {
    sophia = "6b4d68c4a4de004438821f4c5f8866a3161ca482";
    # This Konche has the bar only. The build stops until a revision with
    # konche-launcher is published, which waits for the launcher in the public C SDK.
    konche = "b43d5a67eb155ed762525793e71abafb4f050791";
    focus = "dd2412395f38a2b5c5029e748006af15d13fe755";
    focusNarHash = "sha256-5qW2I67bjJJeQ5jHqrOs3ZFpwJVUldRRCc88HhLp4Dk=";
  };
  # { pins = <the same pins>; clients = { <name> = "<sha256>"; ... }; }
  review = null;
}
