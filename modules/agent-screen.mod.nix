{ self, ... }:

{
  perSystem =
    { lib, pkgs, ... }:
    let
      inherit (lib.attrsets) optionalAttrs;
      inherit (lib.meta) getExe getExe';
      inherit (lib.strings) escapeShellArg makeBinPath makeLibraryPath;

      runtimePackages = [
        pkgs.python3
        pkgs.bashInteractive
        pkgs.tigervnc
        pkgs.openbox
        pkgs.tint2
        pkgs.feh
        pkgs.xterm
        pkgs.xdotool
        pkgs.xorg.xprop
        pkgs.xorg.xwininfo
        pkgs.xorg.xmodmap
        pkgs.xorg.xrdb
        pkgs.xorg.xsetroot
        pkgs.xorg.xdpyinfo
        pkgs.imagemagick
        pkgs.chromium
        pkgs.tailscale
        pkgs.systemd
        pkgs.coreutils
        pkgs.procps
        pkgs.findutils
      ];

      runtimePath = makeBinPath runtimePackages;
      runtimeLibraryPath = makeLibraryPath [
        pkgs.openssl
        pkgs.xorg.libX11
      ];
    in
    {
      packages = optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
        agent-screen = pkgs.stdenvNoCC.mkDerivation {
          pname = "agent-screen";
          version = "0.1.0";
          src = ../packages/agent-screen;
          nativeBuildInputs = [
            pkgs.makeWrapper
            pkgs.bashInteractive
            pkgs.python3
          ];

          dontBuild = true;

          installPhase = /* bash */ ''
            runHook preInstall

            mkdir -p $out/libexec $out/etc/xdg/t3os $out/bin
            install -m 0755 desktop_mcp.py wait_button.py t3os-space panel $out/libexec/
            install -m 0644 tint2rc Xresources openbox-menu.xml openbox-rc.xml $out/etc/xdg/t3os/

            substituteInPlace $out/etc/xdg/t3os/openbox-menu.xml \
              --replace-fail '@T3OS_SPACE@' "$out/bin/t3os-space"
            substituteInPlace $out/etc/xdg/t3os/openbox-rc.xml \
              --replace-fail '@T3OS_MENU@' "$out/etc/xdg/t3os/openbox-menu.xml"

            patchShebangs $out/libexec

            makeWrapper ${getExe' pkgs.python3 "python3"} $out/bin/desktop-mcp \
              --add-flags $out/libexec/desktop_mcp.py \
              --prefix PATH : ${runtimePath} \
              --prefix LD_LIBRARY_PATH : ${runtimeLibraryPath} \
              --set T3OS_LIB_DIR "$out/libexec" \
              --set T3OS_XDG_DIR "$out/etc/xdg/t3os" \
              --set T3OS_BROWSER ${escapeShellArg (getExe pkgs.chromium)} \
              --set T3OS_SHELL ${escapeShellArg (getExe pkgs.bashInteractive)}

            makeWrapper ${getExe' pkgs.python3 "python3"} $out/bin/t3os-space \
              --add-flags $out/libexec/t3os-space \
              --prefix PATH : ${runtimePath} \
              --prefix LD_LIBRARY_PATH : ${runtimeLibraryPath} \
              --set T3OS_LIB_DIR "$out/libexec" \
              --set T3OS_XDG_DIR "$out/etc/xdg/t3os" \
              --set T3OS_BROWSER ${escapeShellArg (getExe pkgs.chromium)} \
              --set T3OS_PANEL "$out/bin/panel" \
              --set T3OS_XVNC ${escapeShellArg (getExe' pkgs.tigervnc "Xvnc")} \
              --set T3OS_OPENBOX ${escapeShellArg (getExe' pkgs.openbox "openbox")} \
              --set T3OS_TAILSCALE ${escapeShellArg (getExe pkgs.tailscale)} \
              --set T3OS_SYSTEMCTL ${escapeShellArg (getExe' pkgs.systemd "systemctl")} \
              --set T3OS_SYSTEMD_RUN ${escapeShellArg (getExe' pkgs.systemd "systemd-run")} \
              --set T3OS_VNCVIEWER ${escapeShellArg (getExe' pkgs.tigervnc "vncviewer")}

            makeWrapper ${getExe pkgs.bashInteractive} $out/bin/panel \
              --add-flags $out/libexec/panel \
              --prefix PATH : ${runtimePath} \
              --prefix LD_LIBRARY_PATH : ${runtimeLibraryPath} \
              --set T3OS_XDG_DIR "$out/etc/xdg/t3os"

            runHook postInstall
          '';

          meta = {
            description = "t3os-style virtual Xvnc screen stack and desktop MCP server";
            license = lib.licenses.asl20;
            mainProgram = "desktop-mcp";
            platforms = [
              "x86_64-linux"
              "aarch64-linux"
            ];
          };
        };
      };
    };

  flake.nixosModules.agent-screen =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      inherit (lib.meta) getExe getExe';
      inherit (lib.modules) mkIf;
      inherit (lib.options) mkEnableOption;
      inherit (lib.strings) makeBinPath;

      cfg = config.nc.nixos.agent-screen;
      user = config.nc.user;
      agentScreenPkg = self.packages.${pkgs.stdenv.hostPlatform.system}.agent-screen;
      xdgDir = "${agentScreenPkg}/etc/xdg/t3os";

      runtimePackages = [
        agentScreenPkg
        pkgs.chromium
        pkgs.tigervnc
        pkgs.openbox
        pkgs.tint2
        pkgs.feh
        pkgs.xterm
        pkgs.xdotool
        pkgs.xorg.xprop
        pkgs.xorg.xwininfo
        pkgs.xorg.xmodmap
        pkgs.xorg.xrdb
        pkgs.xorg.xsetroot
        pkgs.xorg.xdpyinfo
        pkgs.imagemagick
        pkgs.tailscale
        pkgs.systemd
        pkgs.coreutils
        pkgs.procps
        pkgs.findutils
        pkgs.bashInteractive
      ];

      waitForX = pkgs.writeShellScript "t3os-wm-wait" /* bash */ ''
        for ((i = 0; i < 200; i++)); do
          if [ -S /tmp/.X11-unix/X99 ]; then
            exit 0
          fi
          ${getExe' pkgs.coreutils "sleep"} 0.2
        done
        exit 1
      '';

      startDisplay = pkgs.writeShellScript "t3os-display-start" /* bash */ ''
        gpu=
        for ((i = 0; i < 60; i++)); do
          gpu=
          for node in /dev/dri/renderD*; do
            if [ -e "$node" ]; then
              gpu=$node
              break
            fi
          done
          if [ -n "$gpu" ]; then
            break
          fi
          ${getExe' pkgs.coreutils "sleep"} 0.5
        done

        args=(
          :99
          -geometry 1440x900
          -depth 24
          -localhost
          -rfbport 5999
          -SecurityTypes VncAuth
          -PasswordFile "$HOME/.config/t3os/vncpasswd"
          -AlwaysShared
          -desktop "$(${getExe' pkgs.coreutils "uname"} -n)"
        )
        if [ -n "$gpu" ]; then
          args+=(-rendernode "$gpu")
        fi
        exec ${getExe' pkgs.tigervnc "Xvnc"} "''${args[@]}"
      '';
    in
    {
      options.nc.nixos.agent-screen.enable =
        mkEnableOption "t3os-style virtual Xvnc screen stack and desktop MCP";

      config = mkIf cfg.enable {
        systemd.tmpfiles.rules = [ "x /tmp/t3os-spaces" ];

        fonts.packages = [
          pkgs.noto-fonts
          pkgs.liberation_ttf
          pkgs.dejavu_fonts
        ];

        environment.systemPackages = [
          pkgs.chromium
          pkgs.openbox
          pkgs.tigervnc
          pkgs.xdotool
          pkgs.xorg.xprop
          pkgs.xorg.xwininfo
          pkgs.xorg.xmodmap
        ];

        home.users.${user.name}.packages = [
          agentScreenPkg
        ];

        nc.userActivationScripts.agent-screen-vnc = /* bash */ ''
          (
            set -euo pipefail

            export PATH=${makeBinPath [
              pkgs.coreutils
              pkgs.python3
              pkgs.tigervnc
            ]}:"$PATH"

            conf_dir="$HOME/.config/t3os"
            password_file="$conf_dir/vnc-password"
            password_hash="$conf_dir/vncpasswd"

            ${getExe' pkgs.coreutils "mkdir"} --parents "$conf_dir"

            if [ ! -s "$password_file" ]; then
              umask 077
              ${getExe' pkgs.python3 "python3"} -c 'import secrets, string
print("".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(8)), end="")' > "$password_file"
              ${getExe' pkgs.coreutils "rm"} --force "$password_hash"
            fi

            if [ ! -s "$password_hash" ]; then
              umask 077
              ${getExe' pkgs.tigervnc "vncpasswd"} -f < "$password_file" > "$password_hash"
            fi

            ${getExe' pkgs.coreutils "chmod"} 0600 "$password_file" "$password_hash"
          )
        '';

        systemd.user.slices."t3os-space-".sliceConfig = {
          MemoryMax = "6G";
          MemorySwapMax = "1G";
        };

        systemd.user.services.t3os-display = {
          description = "Agent screen (Xvnc :99)";
          wantedBy = [ "default.target" ];
          path = runtimePackages;
          serviceConfig = {
            Type = "simple";
            ExecStart = "${startDisplay}";
            Restart = "on-failure";
            RestartSec = "10s";
          };
        };

        systemd.user.services.t3os-wm = {
          description = "Agent screen window manager (openbox on :99)";
          wants = [ "t3os-display.service" ];
          after = [ "t3os-display.service" ];
          wantedBy = [ "default.target" ];
          environment.DISPLAY = ":99";
          path = runtimePackages;
          serviceConfig = {
            Type = "simple";
            ExecStartPre = "${waitForX}";
            ExecStart = "${getExe' pkgs.openbox "openbox"} --config-file ${xdgDir}/openbox-rc.xml";
            Restart = "on-failure";
            RestartSec = "10s";
          };
        };

        systemd.user.services.t3os-panel = {
          description = "Main screen bar (tint2 on :99)";
          wants = [ "t3os-wm.service" ];
          after = [ "t3os-wm.service" ];
          wantedBy = [ "default.target" ];
          environment.DISPLAY = ":99";
          path = runtimePackages;
          serviceConfig = {
            Type = "simple";
            ExecStart = "${agentScreenPkg}/bin/panel main";
            Restart = "on-failure";
            RestartSec = "10s";
          };
        };

        systemd.user.services.t3os-spaced = {
          description = "Agent screens daemon (t3os-space)";
          wants = [ "t3os-wm.service" ];
          after = [ "t3os-wm.service" ];
          wantedBy = [ "default.target" ];
          path = runtimePackages;
          serviceConfig = {
            Type = "simple";
            ExecStart = "${agentScreenPkg}/bin/t3os-space daemon";
            Restart = "always";
            RestartSec = "5s";
          };
        };

        systemd.user.services.t3os-display-serve = {
          description = "Share the agent screen VNC on the tailnet";
          wants = [ "t3os-display.service" ];
          after = [ "t3os-display.service" ];
          wantedBy = [ "default.target" ];
          path = runtimePackages;
          serviceConfig = {
            Type = "oneshot";
            ExecStart = "${getExe pkgs.tailscale} serve --bg --tcp 5999 tcp://localhost:5999";
          };
        };
      };
    };
}
