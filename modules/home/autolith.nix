{
  config,
  inputs,
  lib,
  pkgs,
  ...
}:

let
  inherit (lib.attrsets) isAttrs;
  inherit (lib.lists) singleton;
  inherit (lib.modules) mkIf;
  inherit (lib.options) mkOption;
  inherit (lib.types) bool;

  # WORKAROUND: Upstream autolith's fff-c build does not include libgit2 in
  # buildInputs, which fails under nixpkgs' cargoUseSystemLibs (LIBGIT2_NO_VENDOR=1).
  autolith = import "${inputs.autolith}/nix/package.nix" {
    inherit (inputs.autolith.inputs) crane;
    src = inputs.autolith;

    pkgs = pkgs // {
      rustPlatform = pkgs.rustPlatform // {
        buildRustPackage =
          args:
          pkgs.rustPlatform.buildRustPackage (
            if isAttrs args && args.pname or null == "fff-c" then
              args
              // {
                buildInputs = (args.buildInputs or [ ]) ++ singleton pkgs.libgit2;
              }
            else
              args
          );
      };
    };
  };
in
{
  options.nc.autolith.enable = mkOption {
    type = bool;
    default = true;
    description = "Whether to install Autolith for the user.";
  };

  # Autolith keeps its mutable images and private state per user, so it belongs
  # in the user's profile rather than the system profile.
  config.home.users.${config.nc.user.name}.packages =
    mkIf config.nc.autolith.enable <| singleton autolith;
}
