{
  config,
  inputs,
  ...
}:

{
  nix-homebrew = {
    enable = true;
    autoMigrate = true;
    enableRosetta = true;
    user = config.nc.user.name;

    taps = {
      "abue-ammar/homebrew-tinycast" = inputs.homebrew-tinycast;
      "apple/homebrew-apple" = inputs.homebrew-apple;
      "ardia-browser/homebrew-tap" = inputs.homebrew-ardia;
      "felixkratz/homebrew-formulae" = inputs.homebrew-felixkratz;
      "homebrew/homebrew-cask" = inputs.homebrew-cask;
      "homebrew/homebrew-core" = inputs.homebrew-core;
      "osx-cross/homebrew-arm" = inputs.homebrew-osx-cross-arm;
    };

    mutableTaps = false;

    trust.casks = [ "ardia-browser/tap/ardia" ];
  };

  homebrew = {
    enable = true;

    onActivation = {
      autoUpdate = false;
      cleanup = "uninstall";
      upgrade = true;
    };

    taps = [
      "abue-ammar/tinycast"
      "apple/apple"
      "ardia-browser/tap"
      "felixkratz/formulae"
      "homebrew/cask"
      "homebrew/core"
      "osx-cross/arm"
    ];

    brews = [
      "colima"
      "create-dmg"
      "espeak-ng"
      "glslviewer"
      "mas"
      "ruby"
      "unar"
      {
        name = "felixkratz/formulae/sketchybar";
        start_service = true;
      }
      "osx-cross/arm/arm-gcc-bin@10"
    ];

    casks = [
      "abue-ammar/tinycast/tinycast@beta"
      "ardia-browser/tap/ardia"
      "battery"
      "blip"
      "font-sketchybar-app-font"
      "hammerspoon"
      "karabiner-elements"
      "orcaslicer"
      "sf-symbols"
      "solidcraft"
      "thaw"
      "vesktop"
      "zed"
      "zulu@17"
    ];

    masApps = { };
  };
}
