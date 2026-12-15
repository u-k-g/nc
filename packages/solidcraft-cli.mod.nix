{ ... }:

{
  perSystem =
    { lib, pkgs, ... }:
    let
      inherit (lib.attrsets) optionalAttrs;
      inherit (lib.strings) makeLibraryPath;
    in
    {
      # Launcher only. The solidcraft NixOS module installs the latest release
      # binary into ~/.local/share/solidcraft-cli on activation, and this
      # wrapper supplies Vulkan and GL loaders so headless GPU rendering works
      # on NixOS.
      packages = optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
        solidcraft-cli = pkgs.callPackage (
          {
            libglvnd,
            stdenv,
            vulkan-loader,
            writeShellApplication,
          }:
          let
            runtimeLibPath = "${
              makeLibraryPath [
                vulkan-loader
                libglvnd
                stdenv.cc.cc.lib
              ]
            }:/run/opengl-driver/lib";
          in
          writeShellApplication {
            name = "solidcraft-cli";
            text = /* bash */ ''
              binary="''${XDG_DATA_HOME:-$HOME/.local/share}/solidcraft-cli/solidcraft-cli"
              if [[ ! -x "$binary" ]]; then
                printf 'solidcraft-cli is not installed at %s\n' "$binary" >&2
                exit 127
              fi

              export LD_LIBRARY_PATH="${runtimeLibPath}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
              export XDG_DATA_DIRS="/run/opengl-driver/share:''${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
              exec "$binary" "$@"
            '';
            meta = {
              description = "Headless parametric 3D CAD CLI and MCP server";
              homepage = "https://github.com/tangency-labs/solidcraft";
              license = with lib.licenses; [
                mit
                asl20
              ];
              platforms = [
                "x86_64-linux"
                "aarch64-linux"
              ];
              mainProgram = "solidcraft-cli";
            };
          }
        ) { };
      };
    };
}
