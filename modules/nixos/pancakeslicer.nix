{
  config,
  lib,
  pkgs,
  ...
}:

let
  inherit (lib.attrsets) genAttrs;
  inherit (lib.lists) singleton;
  inherit (lib.meta) getExe;
  inherit (lib.modules) mkIf;
  inherit (lib.options) mkEnableOption mkOption;
  inherit (lib.strings) makeBinPath;
  inherit (lib.types)
    listOf
    nullOr
    port
    str
    ;

  cfg = config.nc.nixos.pancakeslicer;

  # Activation installs the latest release here, on the persisted volume, and
  # the service runs it in place.
  releaseDir = "/var/lib/pancakeslicer/release";
  restartMarker = "/var/lib/pancakeslicer/restart-pending";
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
    # Install the latest GitHub release on every activation. A failed check or
    # download keeps the installed version. A new version restarts the service.
    # The server hashes the engine and compares it with surface-manifest.json,
    # so the tree is extracted unmodified.
    system.activationScripts.pancakeslicer-latest = /* bash */ ''
      (
        set -euo pipefail

        export PATH=${
          makeBinPath [
            pkgs.coreutils
            pkgs.curl
            pkgs.gnutar
            pkgs.gzip
            pkgs.jq
          ]
        }
        export CURL_CA_BUNDLE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt

        release_dir=${releaseDir}
        new_dir="$release_dir.new"
        old_dir="$release_dir.old"
        state_file="$release_dir.source"

        release_is_valid() {
          [ -x "$1/engine/orca-webapp-server" ] && [ -d "$1/web" ]
        }

        mkdir --parents "$(dirname "$release_dir")"
        if [ ! -e "$release_dir" ] && [ -e "$old_dir" ]; then
          mv "$old_dir" "$release_dir"
        fi
        rm -rf "$new_dir"
        if [ -e "$release_dir" ]; then
          rm -rf "$old_dir"
        fi

        if ! release="$(curl --fail --location --silent --show-error --retry 3 \
          https://api.github.com/repos/ZimengXiong/PancakeSlicer/releases/latest)"; then
          printf 'warning: failed to check the latest PancakeSlicer release; keeping the installed version\n' >&2
          exit 0
        fi

        tag="$(printf '%s' "$release" | jq --raw-output '
          select(.draft == false and .prerelease == false)
          | .tag_name
          | select(test("^v[0-9]+[.][0-9]+[.][0-9]+$"))
        ')"
        asset_url="$(printf '%s' "$release" | jq --raw-output --arg name "PancakeSlicer-''${tag#v}-linux-x64.tar.gz" '
          [.assets[] | select(.name == $name) | .browser_download_url] | first // empty
        ')"
        if [ -z "$tag" ] || [ -z "$asset_url" ]; then
          printf 'warning: no linux-x64 tarball in the latest PancakeSlicer release; keeping the installed version\n' >&2
          exit 0
        fi

        if release_is_valid "$release_dir" \
          && [ -f "$state_file" ] \
          && [ "$(< "$state_file")" = "$asset_url" ]; then
          printf 'PancakeSlicer %s is already installed\n' "$tag"
          exit 0
        fi

        printf 'Installing PancakeSlicer %s from %s\n' "$tag" "$asset_url"
        mkdir "$new_dir"
        if ! curl --fail --location --silent --show-error --retry 3 "$asset_url" \
          | tar -xz -C "$new_dir" --strip-components=2 --wildcards \
            '*/resources/engine' \
            '*/resources/web' \
          || ! release_is_valid "$new_dir"; then
          rm -rf "$new_dir"
          printf 'warning: failed to install PancakeSlicer %s; keeping the installed version\n' "$tag" >&2
          exit 0
        fi

        if [ -e "$release_dir" ]; then
          mv "$release_dir" "$old_dir"
        fi
        mv "$new_dir" "$release_dir"
        rm -rf "$old_dir"
        printf '%s' "$asset_url" > "$state_file"
        touch ${restartMarker}
      )
    '';

    # The new release lands outside the unit file, so the switch cannot see
    # it. The install script leaves a marker, and this path unit restarts the
    # service when it appears.
    systemd.paths.pancakeslicer-restart = {
      wantedBy = singleton "multi-user.target";
      pathConfig.PathExists = restartMarker;
    };

    systemd.services.pancakeslicer-restart = {
      description = "Restart PancakeSlicer onto a newly installed release";
      serviceConfig.Type = "oneshot";
      script = /* bash */ ''
        # Activation touches the marker while switch-to-configuration may still
        # be running daemon-reexec, so retry until the system bus accepts the
        # restart and only remove the marker once it succeeds.
        for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
          if systemctl try-restart pancakeslicer.service; then
            rm -f ${restartMarker}
            exit 0
          fi
          sleep 5
        done
        exit 1
      '';
    };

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
        ORCA_WEB_TRUSTED_PROXIES = mkIf (cfg.tailnetPort != null) "127.0.0.1/32,::1/128";
        ORCA_WEB_DATA_DIR = "/var/lib/pancakeslicer/library";
        ORCA_WEB_JOB_ROOT = "/var/lib/pancakeslicer/jobs";
        ORCA_WEB_PRINTER_NETWORK = "lan";
        HOME = "/var/lib/pancakeslicer";
        LANG = "C.UTF-8";

        ORCA_WEB_STATIC = "${releaseDir}/web";
        ORCA_WEB_TOOL = "${releaseDir}/engine/nonplanar_slice_tool";
        ORCA_WEB_RESOURCES = "${releaseDir}/engine/resources";
        ORCA_WEB_SURFACE_MANIFEST = "${releaseDir}/engine/surface-manifest.json";
        ORCA_WEB_ARTIFACT_QUALIFICATION = "${releaseDir}/engine/artifact-qualification.ready";
        ORCA_WEB_SUPPORT_FINS_NODE = getExe pkgs.nodejs;
        ORCA_WEB_SUPPORT_FINS_CLI = "${releaseDir}/engine/support-fins/support-fins.mjs";
        ORCA_WEB_SOURCE_URL = "https://github.com/ZimengXiong/PancakeSlicer";
      };

      path = [
        pkgs.coreutils
        pkgs.ffmpeg
        pkgs.nodejs
        pkgs.util-linux
      ];

      serviceConfig = {
        ExecStart = "${releaseDir}/engine/orca-webapp-server";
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
        ExecStop = "${tailscale} serve --https=${toString cfg.tailnetPort} off";
      };

      script = /* bash */ ''
        # tailscaled can still be in NoState right after boot; retry until
        # tailscale serve succeeds.
        for _ in $(seq 1 24); do
          if ${tailscale} serve --bg --https=${toString cfg.tailnetPort} http://127.0.0.1:${toString cfg.port}; then
            exit 0
          fi
          sleep 5
        done
        exit 1
      '';
    };
  };
}
