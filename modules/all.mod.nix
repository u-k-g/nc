{ ... }:

{
  commonModules = {
    fonts = ./common/fonts.nix;
    inputs-gcroot = ./common/inputs-gcroot.nix;
    nix = ./common/nix.nix;
    theme = ./theme/default.nix;
    user = ./common/user.nix;

    apps = ./home/apps.nix;
    autolith = ./home/autolith.nix;
    bat = ./home/bat.nix;
    btop = ./home/btop.nix;
    communication = ./home/communication.nix;
    desktop-theme = ./home/desktop-theme.nix;
    difftastic = ./home/difftastic.nix;
    editor = ./home/editor.nix;
    freecad = ./home/freecad.nix;
    file-explorer = ./home/file-explorer.nix;
    ghostty = ./home/ghostty.nix;
    kitty = ./home/kitty.nix;
    opencode = ./home/opencode.nix;
    packages = ./home/packages.nix;
    prismlauncher = ./home/prismlauncher.nix;
    t3-code = ./home/t3-code.nix;
    version-control = ./home/version-control.nix;
    watchman = ./home/watchman.nix;
  };

  flake.darwinModules = {
    desktop = ./darwin/desktop.nix;
    dock = ./darwin/dock.nix;
    darwin-essentials = ./darwin/essentials.nix;
    finder = ./darwin/finder.nix;
    freecad = ./darwin/freecad.nix;
    homebrew = ./darwin/homebrew.nix;
    karabiner = ./darwin/karabiner.nix;
    launchd-env = ./darwin/launchd-env.nix;
    login = ./darwin/login.nix;
    menu = ./darwin/menu.nix;
    mullvad-dns = ./darwin/mullvad-dns.nix;
    nehir = ./darwin/nehir.nix;
    paneru = ./darwin/paneru.nix;
    paperwm = ./darwin/paperwm.nix;
    screencapture = ./darwin/screencapture.nix;
    sudo = ./darwin/sudo.nix;
    trackpad = ./darwin/trackpad.nix;
  };

  flake.homeModules = {
    base = ./home/base.nix;
  };

  flake.nixosModules = {
    browse-kiosk = ./nixos/browse-kiosk.nix;
    audio = ./nixos/audio.nix;
    cosmic = ./nixos/cosmic.nix;
    desktop = ./nixos/desktop.nix;
    flatpak = ./nixos/flatpak.nix;
    gaming = ./nixos/gaming.nix;
    graphics = ./nixos/graphics.nix;
    hardware = ./nixos/hardware.nix;
    keycode-remap = ./nixos/keycode-remap.nix;
    mullvad-dns = ./nixos/mullvad-dns.nix;
    nixos = ./nixos/default.nix;
    niri = ./nixos/niri.nix;
    nvidia = ./nixos/nvidia.nix;
    pancakeslicer = ./nixos/pancakeslicer.nix;
    printing = ./nixos/printing.nix;
    server = ./nixos/server.nix;
    steam = ./nixos/steam.nix;
    workstation = ./nixos/workstation.nix;
  };
}
