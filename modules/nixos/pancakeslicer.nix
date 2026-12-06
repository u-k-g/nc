{
  config,
  lib,
  pkgs,
  self,
  ...
}:

let
  inherit (lib.attrsets) genAttrs;
  inherit (lib.lists) singleton;
  inherit (lib.meta) getExe;
  inherit (lib.modules) mkIf;
  inherit (lib.options) mkEnableOption mkOption;
  inherit (lib.types)
    listOf
    nullOr
    port
    str
    ;

  cfg = config.nc.nixos.pancakeslicer;

  package = self.packages.${pkgs.stdenv.hostPlatform.system}.pancakeslicer;
  tailscale = getExe pkgs.tailscale;
in
{
  options.nc.nixos.pancakeslicer = {
    enable = mkEnableOption "the PancakeSlicer web slicer, published on the tailnet";

    port = mkOption {
      type = port;
      default = 6868;
      description = "Loopback port the service listens on.";
    };

    lanInterfaces = mkOption {
      type = listOf str;
      default = [ ];
      description = "Interfaces the slicer is served on over plain HTTP. Empty keeps it loopback-only.";
    };

    tailnetPort = mkOption {
      type = nullOr port;
      default = 8443;
      description = "Tailnet HTTPS port published by tailscale serve; null leaves the service unpublished.";
    };
  };

  config = mkIf cfg.enable {
    users.groups.pancakeslicer = { };
    users.users.pancakeslicer = {
      isSystemUser = true;
      group = "pancakeslicer";
      description = "PancakeSlicer web slicer";
    };

    networking.firewall.interfaces = mkIf (cfg.lanInterfaces != [ ]) (
      genAttrs cfg.lanInterfaces (_: {
        allowedTCPPorts = [ cfg.port ];
      })
    );

    systemd.services.pancakeslicer = {
      description = "PancakeSlicer web slicer";
      wantedBy = singleton "multi-user.target";
      after = singleton "network-online.target";
      wants = singleton "network-online.target";

      environment = {
        ORCA_WEB_LISTEN =
          if cfg.lanInterfaces == [ ] then
            "127.0.0.1:${toString cfg.port}"
          else
            "0.0.0.0:${toString cfg.port}";
        ORCA_WEB_DATA_DIR = "/var/lib/pancakeslicer/library";
        ORCA_WEB_JOB_ROOT = "/var/lib/pancakeslicer/jobs";
        ORCA_WEB_PRINTER_NETWORK = "lan";
        HOME = "/var/lib/pancakeslicer";
        LANG = "C.UTF-8";
      };

      serviceConfig = {
        ExecStart = "${package}/bin/pancakeslicer";
        StateDirectory = "pancakeslicer";
        # A dynamic user cannot own a state directory that is a mount point, because systemd migrates it into /var/lib/private.
        User = "pancakeslicer";
        Group = "pancakeslicer";
        # Upstream's compose value. A slicing spike should not swap the machine.
        MemoryMax = "8G";
        NoNewPrivileges = true;
        # The engine probes its CI build path (/home/runner/work/PancakeSlicer/...) with
        # boost::filesystem::status. ProtectHome=true makes /home mode 0000 (EACCES, throws);
        # tmpfs keeps real homes hidden while returning ENOENT.
        ProtectHome = "tmpfs";
        ProtectSystem = "strict";
        PrivateTmp = true;
        Restart = "on-failure";
        RestartSec = 5;
      };
    };

    systemd.services.pancakeslicer-serve = mkIf (cfg.tailnetPort != null) {
      description = "Publish PancakeSlicer on the tailnet over HTTPS";
      after = [
        "pancakeslicer.service"
        "tailscaled.service"
      ];
      wants = singleton "tailscaled.service";
      wantedBy = singleton "multi-user.target";

      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${tailscale} serve --bg --https=${toString cfg.tailnetPort} http://127.0.0.1:${toString cfg.port}";
        ExecStop = "${tailscale} serve --https=${toString cfg.tailnetPort} off";
      };
    };
  };
}
