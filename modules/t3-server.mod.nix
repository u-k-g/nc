{ ... }:

{
  flake.nixosModules.t3-server =
    {
      config,
      inputs,
      lib,
      pkgs,
      ...
    }:
    let
      inherit (lib.lists) singleton;
      inherit (lib.meta) getExe getExe';
      inherit (lib.modules) mkIf;
      inherit (lib.options) mkEnableOption;
      inherit (lib.strings) escapeShellArg;

      home = config.nc.user.homeDirectory;
      pnpmHome = "${home}/.local/share/pnpm";
      stateDir = "${home}/.local/state/nc";

      # edge tracks pnpm 12, the same pnpm the interactive profile and the
      # OpenCode activation scripts use; nixpkgs' pnpm 11 is a version behind.
      edgePkgs = inputs.edge.legacyPackages.${pkgs.stdenv.hostPlatform.system};

      # node-pty compiles native code through node-gyp, so keep the toolchain
      # next to the interpreter and shell pnpm's lifecycle scripts need.
      pnpm = lib.mkExtraPath pkgs edgePkgs.pnpm [
        pkgs.nodejs
        pkgs.bashInteractive
        pkgs.coreutils
        pkgs.gnused
        pkgs.python3
        pkgs.gnumake
        pkgs.stdenv.cc
      ];
    in
    {
      options.nc.nixos.t3-server = {
        enable = mkEnableOption "headless T3 Code over Tailscale";

      };

      config = {
        # Install the latest release as the host user during activation. A
        # failed download keeps the installed version instead of failing the
        # switch, the same way the OpenCode activation script does.
        nc.userActivationScripts.t3-install = mkIf config.nc.nixos.t3-server.enable /* bash */ ''
          (
            set -euo pipefail

            export PNPM_HOME=${escapeShellArg pnpmHome}
            export PATH="$PNPM_HOME/bin:${pkgs.nodejs}/bin:${pkgs.coreutils}/bin:${pkgs.gnused}/bin:${pkgs.gnutar}/bin:${pkgs.gzip}/bin:$PATH"
            export SHELL=${getExe pkgs.bashInteractive}

            # --config.allowBuilds.<pkg>=true overrides any "ignored" entry a
            # past manual install wrote to the global pnpm-workspace.yaml;
            # --allow-build hard-errors against such an entry instead.
            if ! ${getExe pnpm} add --global \
              --config.allowBuilds.node-pty=true \
              --config.allowBuilds.msgpackr-extract=true \
              --config.minimumReleaseAge=0 \
              t3@latest; then
              if [ ! -x "$PNPM_HOME/bin/t3" ]; then
                printf 'error: failed to install t3 and none is installed\n' >&2
                exit 1
              fi
              printf 'warning: failed to update t3; keeping the installed version\n' >&2
            fi

            # Restart the unit only when the version actually moved, so a
            # rebuild that changes nothing else leaves running sessions alone.
            # The shim needs node, coreutils, tar and gzip on PATH (the
            # runtime tarball is extracted on first run), hence the export
            # above.
            version="$("$PNPM_HOME/bin/t3" --version 2>/dev/null \
              | ${getExe' pkgs.gnugrep "grep"} --only-matching --extended-regexp '[0-9]+\.[0-9]+\.[0-9]+' || true)"
            ${pkgs.coreutils}/bin/mkdir --parents ${escapeShellArg stateDir}
            if [ -z "$version" ]; then
              # A t3 that cannot even print its version is never restarted:
              # the running service keeps the version it already loaded, and
              # the next switch retries. Restarting onto a broken shim is
              # what took the unit down for good.
              printf 'warning: could not read the t3 version; leaving t3code.service alone\n' >&2
            else
              previous="$(${pkgs.coreutils}/bin/cat ${escapeShellArg "${stateDir}/t3-version"} 2>/dev/null || true)"
              printf '%s' "$version" > ${escapeShellArg "${stateDir}/t3-version"}
              if [ "$version" != "$previous" ]; then
                printf 't3 %s -> %s; restarting t3code.service\n' "''${previous:-none}" "$version"
                printf '%s' "$version" > ${escapeShellArg "${stateDir}/t3-restart-pending"}
              fi
            fi
          )
        '';

        # T3's sleep inhibitor blocks suspend while agents are busy, which
        # makes the host fail to suspend. Turn it off in the user settings.
        nc.userActivationScripts.t3-settings = mkIf config.nc.nixos.t3-server.enable /* bash */ ''
          settings_dir=${escapeShellArg "${home}/.t3/userdata"}
          settings="$settings_dir/settings.json"

          ${getExe' pkgs.coreutils "mkdir"} --parents "$settings_dir"

          if [ ! -e "$settings" ]; then
            umask 077
            printf '%s\n' '{"keepAwakeWhileAgentsWork": false}' > "$settings"
          elif ! ${getExe pkgs.jq} --exit-status '.keepAwakeWhileAgentsWork == false' "$settings" >/dev/null 2>&1; then
            tmp="$settings.tmp.$$"
            umask 077
            ${getExe pkgs.jq} '.keepAwakeWhileAgentsWork = false' "$settings" > "$tmp"
            ${getExe' pkgs.coreutils "chmod"} 0600 "$tmp"
            ${getExe' pkgs.coreutils "mv"} --force "$tmp" "$settings"
          fi
        '';

        # `t3 service install` writes a user unit whose ExecStart pins a
        # versioned runtime path. Keeping it alongside this module's system
        # unit makes both claim 127.0.0.1:3773 and ~/.t3/userdata, and the
        # pinned path goes stale on every t3 upgrade. Remove it so the system
        # unit is the only owner. t3 itself stays installed by pnpm.
        nc.userActivationScripts.t3-user-service-cleanup =
          mkIf config.nc.nixos.t3-server.enable /* bash */ ''
            unit_dir="$HOME/.config/systemd/user"
            unit="$unit_dir/t3code.service"
            wants="$unit_dir/default.target.wants/t3code.service"
            if [ -e "$unit" ] || [ -L "$wants" ]; then
              export XDG_RUNTIME_DIR="/run/user/$(${pkgs.coreutils}/bin/id -u)"
              export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
              ${getExe' pkgs.systemd "systemctl"} --user disable --now t3code.service || true
              ${pkgs.coreutils}/bin/rm -f "$unit" "$wants"
              ${pkgs.coreutils}/bin/rm -rf "$unit_dir/t3code.service.d"
              ${getExe' pkgs.systemd "systemctl"} --user daemon-reload || true
              ${getExe' pkgs.systemd "systemctl"} --user reset-failed t3code.service || true
            fi
          '';

        # The unit file never changes when pnpm installs a new t3, so the
        # switch cannot see a new version. The user activation leaves a
        # marker only when the version moved, and this path unit restarts the
        # service when it appears.
        systemd.paths.t3code-restart = mkIf config.nc.nixos.t3-server.enable {
          wantedBy = singleton "multi-user.target";
          pathConfig.PathExists = "${stateDir}/t3-restart-pending";
        };

        systemd.services.t3code-restart = mkIf config.nc.nixos.t3-server.enable {
          description = "Restart T3 Code onto a newly installed version";
          serviceConfig.Type = "oneshot";
          script = ''
            rm -f ${escapeShellArg "${stateDir}/t3-restart-pending"}
            systemctl try-restart t3code.service
          '';
        };

        services.tailscale.enable = mkIf config.nc.nixos.t3-server.enable true;
        services.tailscale.extraSetFlags =
          mkIf config.nc.nixos.t3-server.enable <| singleton "--operator=${config.nc.user.name}";

        systemd.services.t3code = mkIf config.nc.nixos.t3-server.enable {
          description = "T3 Code over Tailscale";
          after = [
            "network-online.target"
            "tailscaled.service"
            "tailscaled-set.service"
          ];
          wants = singleton "network-online.target";
          requires = singleton "tailscaled.service";
          wantedBy = singleton "multi-user.target";

          path = [
            "/etc/profiles/per-user/${config.nc.user.name}"
            "${home}/.local"
            pnpmHome
            "/run/current-system/sw"
            pkgs.nodejs
            pkgs.git
            pkgs.tailscale
            # t3 extracts its runtime tarball on first launch; without tar and
            # gzip the service crash-loops downloading 170MB per restart.
            pkgs.coreutils
            pkgs.gnutar
            pkgs.gzip
          ];

          environment =
            let
              userUid =
                if config.users.users.${config.nc.user.name}.uid != null then
                  toString config.users.users.${config.nc.user.name}.uid
                else
                  "1000";
            in
            {
              HOME = home;
              PNPM_HOME = pnpmHome;
              SHELL = getExe config.users.users.${config.nc.user.name}.shell;
              XDG_RUNTIME_DIR = "/run/user/${userUid}";
              DBUS_SESSION_BUS_ADDRESS = "unix:path=/run/user/${userUid}/bus";
              T3CODE_HOME = "${home}/.t3";
              T3CODE_HOST = "127.0.0.1";
              T3CODE_PORT = "3773";
              T3CODE_TAILSCALE_SERVE = "true";
              OPENCODE_DISABLE_AUTOUPDATE = "true";
              # nix-ld only reads its library path from the environment, and
              # systemd services do not inherit environment.variables. Without
              # this the downloaded chrome-headless-shell cannot start, so
              # html_render fails with a list of missing libraries.
              NIX_LD_LIBRARY_PATH = lib.makeLibraryPath config.programs.nix-ld.libraries;
            };

          serviceConfig = {
            User = config.nc.user.name;
            WorkingDirectory = home;
            ExecStart = "${pnpmHome}/bin/t3 serve";
            Restart = "on-failure";
            RestartSec = 5;
            KillMode = "control-group";
          };
        };
      };
    };
}
