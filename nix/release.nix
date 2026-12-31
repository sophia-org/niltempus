# The one release this flake builds. Change the pins, build `pull-clients`,
# review its files, then write their hashes here. A build never approves itself.
{
  pins = {
    sophia = "164a196699df5c20dc54302e55943ea0e68181ba";
    konche = "985dd2fe11a1fc1e6129bf8e841e5b7a1fefd216";
    focus = "3c7a5ab4e339130ef5ae7d5ef77d1ff07c181aff";
    focusNarHash = "sha256-LlJFY1l49wWqbMJWATUerIrfeEfPbbR0Vnq1FY5RVSE=";
  };
  # The pins again, written out: a changed pin has no review until its files have one.
  review = {
    pins = {
      sophia = "164a196699df5c20dc54302e55943ea0e68181ba";
      konche = "985dd2fe11a1fc1e6129bf8e841e5b7a1fefd216";
      focus = "3c7a5ab4e339130ef5ae7d5ef77d1ff07c181aff";
      focusNarHash = "sha256-LlJFY1l49wWqbMJWATUerIrfeEfPbbR0Vnq1FY5RVSE=";
    };
    clients = {
      konche = "dcfe9a7e00caf12bac0ff7638b2810b7d2133f918657bd784e3aa72d69f27e04";
      konche-closure = "f5dc7aebf64b37cfe509e61c8ccfe0dcb4ca172d2c6f14dc0b457e7d9f29c2f9";
      konche-launcher = "6229d70a8f1b5ea74c25a09cb2e6030f1e98f24cb7eb32994a4353351d545ddf";
      sophia-battery = "46302cb8c154a896c33f05cb6dc25360f9b1054988be629d1d3c429e362edf2f";
      sophia-colour-c = "51d95697daf1b21346c6df77bf8f2b1756c48d3ee0e1e261aac917fe4f0a46eb";
      sophia-colour-rs = "c143a1a6178cff79122170a5f16ac0f3b7664ba7275a967f4c9bdb20143edebf";
      sophia-focus-demo = "6c5c12c3b97fcd75c84ca5b4f4491f8c518419acea4d86a0ac26c9fc083bcb65";
      sophia-network = "c5d80d616e8baa6642725f8e2b3281e3a647c2e9402b42dd6556f04681a9106f";
      sophia-volume = "d5923cc10a3d5463aca7c2f909d32f1f2b13d6b9341977448936882359c7d2ab";
    };
  };
}
