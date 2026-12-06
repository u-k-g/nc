{ ... }:

{
  perSystem =
    { lib, pkgs, ... }:
    let
      inherit (lib.attrsets) optionalAttrs;
    in
    {
      # Launcher only. The nixos suzuri module installs the latest release into
      # ~/.local/share/suzuri on every activation, and this runs it inside an FHS
      # environment with Zed's runtime libraries. $HOME expands at launch.
      packages = optionalAttrs (pkgs.stdenv.hostPlatform.system == "x86_64-linux") {
        suzuri = pkgs.buildFHSEnv {
          name = "suzuri";
          targetPkgs =
            p:
            p.zed-editor.buildInputs
            ++ [
              p.stdenv.cc.cc.lib
              p.vulkan-loader
            ];
          runScript = ''"$HOME/.local/share/suzuri/suzuri.app/bin/suzuri"'';
          meta = {
            description = "Writing environment built on Zed";
            homepage = "https://github.com/harrywang/suzuri";
            license = lib.licenses.gpl3Plus;
            platforms = lib.lists.singleton "x86_64-linux";
            mainProgram = "suzuri";
          };
        };
      };
    };
}
