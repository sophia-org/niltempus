# The one release this flake builds. Change the pins, build `pull-clients`,
# review its files, then write their hashes here. A build never approves itself.
{
  pins = {
    sophia = "facd70285aefb11dc25575058cffe247de08ae32";
    konche = "f9cb2eb28beea78eaf336bede589e77eb10467bf";
    focus = "3c7a5ab4e339130ef5ae7d5ef77d1ff07c181aff";
    focusNarHash = "sha256-LlJFY1l49wWqbMJWATUerIrfeEfPbbR0Vnq1FY5RVSE=";
  };
  # The pins again, written out: a changed pin has no review until its files have one.
  review = {
    pins = {
      sophia = "facd70285aefb11dc25575058cffe247de08ae32";
      konche = "f9cb2eb28beea78eaf336bede589e77eb10467bf";
      focus = "3c7a5ab4e339130ef5ae7d5ef77d1ff07c181aff";
      focusNarHash = "sha256-LlJFY1l49wWqbMJWATUerIrfeEfPbbR0Vnq1FY5RVSE=";
    };
    clients = {
      konche = "05027b3af02615fee658b58481ab87c371bd1553d19701fe8f44274ba993c9ea";
      konche-closure = "07fcb1078e251811e6b087fbf3f3638daa00b40fb238d67acc1339888399cf6f";
      konche-launcher = "672e23ad990d2b53b631831ea7137dc093c92d1d988b4593b4dae6ec9d7ae104";
      sophia-battery = "46302cb8c154a896c33f05cb6dc25360f9b1054988be629d1d3c429e362edf2f";
      sophia-colour-c = "51d95697daf1b21346c6df77bf8f2b1756c48d3ee0e1e261aac917fe4f0a46eb";
      sophia-colour-rs = "c143a1a6178cff79122170a5f16ac0f3b7664ba7275a967f4c9bdb20143edebf";
      sophia-focus-demo = "6c5c12c3b97fcd75c84ca5b4f4491f8c518419acea4d86a0ac26c9fc083bcb65";
      sophia-network = "c5d80d616e8baa6642725f8e2b3281e3a647c2e9402b42dd6556f04681a9106f";
      sophia-volume = "d5923cc10a3d5463aca7c2f909d32f1f2b13d6b9341977448936882359c7d2ab";
    };
  };
}
