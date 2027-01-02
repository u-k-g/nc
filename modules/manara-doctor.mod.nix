{ ... }:

{
  perSystem =
    { lib, pkgs, ... }:
    let
      inherit (lib.attrsets) optionalAttrs;
      inherit (lib.meta) getExe;
      inherit (lib.strings) makeBinPath;
    in
    {
      packages = optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
        manara-doctor = pkgs.callPackage (
          {
            bashInteractive,
            bubblewrap,
            chromium,
            chrony,
            coreutils,
            iproute2,
            iptables,
            lib,
            makeWrapper,
            nftables,
            nushell,
            power-profiles-daemon,
            python3,
            stdenvNoCC,
            systemd,
            tailscale,
            util-linux,
          }:
          stdenvNoCC.mkDerivation {
            pname = "manara-doctor";
            version = "0.1.0";

            src = ../packages/manara-doctor/manara-doctor.py;

            dontUnpack = true;

            nativeBuildInputs = [ makeWrapper ];

            installPhase = ''
              runHook preInstall

              install -Dm0644 "$src" "$out/share/manara-doctor/manara-doctor.py"
              makeWrapper "${getExe python3}" "$out/bin/manara-doctor" \
                --add-flags "$out/share/manara-doctor/manara-doctor.py" \
                --prefix PATH : "${makeBinPath [
                  bashInteractive
                  bubblewrap
                  chromium
                  chrony
                  coreutils
                  iproute2
                  iptables
                  nftables
                  nushell
                  power-profiles-daemon
                  python3
                  systemd
                  tailscale
                  util-linux
                ]}"

              runHook postInstall
            '';

            meta = {
              description = "Read-only diagnostics for the Manara agent host";
              mainProgram = "manara-doctor";
              platforms = lib.platforms.linux;
            };
          }
        ) { };
      };
    };
}
