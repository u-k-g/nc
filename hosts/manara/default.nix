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
  inherit (lib.modules) mkForce;

  curl = getExe pkgs.curl;
  install = getExe' pkgs.coreutils "install";
  grep = getExe' pkgs.gnugrep "grep";
  ip = getExe' pkgs.iproute2 "ip";
  mkdir = getExe' pkgs.coreutils "mkdir";
  mktemp = getExe' pkgs.coreutils "mktemp";
  nmcli = getExe' pkgs.networkmanager "nmcli";
  ping = getExe' pkgs.iputils "ping";
  powerProfilesCtl = getExe' pkgs.power-profiles-daemon "powerprofilesctl";
  systemctl = getExe' pkgs.systemd "systemctl";
  tailscale = getExe pkgs.tailscale;
  remove = getExe' pkgs.coreutils "rm";
  systemdId128 = getExe' pkgs.systemd "systemd-id128";
  test = getExe' pkgs.coreutils "test";
  uname = getExe' pkgs.coreutils "uname";
in
{
  imports = singleton ./hardware.nix;

  nc.user = {
    name = "ukg";
    handle = "ukg";
    homeDirectory = "/home/ukg";
  };

  nc.nixos.agent-screen.enable = true;
  nc.nixos.pancakeslicer.enable = true;
  nc.nixos.server.enable = true;
  nc.nixos.solidcraft.enable = true;
  nc.nixos.t3-server.enable = true;

  programs.blip.enable = true;

  nc.syncthing.enable = true;

  networking.hostName = "manara";

  # T3 Code renders HTML with a downloaded chrome-headless-shell, which is a
  # generic Linux binary. nix-ld supplies the loader and these are its libs.
  programs.nix-ld = {
    enable = true;
    libraries = with pkgs; [
      alsa-lib
      at-spi2-atk
      at-spi2-core
      cairo
      cups
      dbus
      expat
      glib
      gtk3
      libdrm
      libgbm
      libxkbcommon
      nspr
      nss
      pango
      systemd
      xorg.libX11
      xorg.libXcomposite
      xorg.libXdamage
      xorg.libXext
      xorg.libXfixes
      xorg.libXrandr
      xorg.libxcb
    ];
  };

  disko.devices.disk.main = {
    device = "/dev/nvme0n1";
    type = "disk";

    content.type = "gpt";

    content.partitions.boot = {
      priority = 100;
      size = "1G";
      type = "EF00";

      content = {
        type = "filesystem";
        format = "vfat";
        mountpoint = "/boot";
        mountOptions = [
          "fmask=0077"
          "dmask=0077"
        ];
      };
    };

    content.partitions.bcachefs = {
      priority = 200;
      size = "100%";

      content.type = "bcachefs";
      content = {
        filesystem = config.persist.filesystemName;
        label = "nvme.manara";
      };
    };
  };

  persist = {
    enable = true;
    mountOptions = [
      "noatime"
    ];
    mountpoints = [
      "/nix"
      "/home"
      "/root"
      "/etc/NetworkManager/system-connections"
      "/etc/ssh"
      "/var/lib/AccountsService"
      "/var/lib/NetworkManager"
      "/var/lib/bluetooth"
      # The slicer keeps projects, profiles, printers and job files here. The
      # root tmpfs would wipe them. On an existing install, mount the volume and
      # run bcachefs subvolume create <mnt>/var/lib/pancakeslicer first.
      "/var/lib/pancakeslicer"
      "/var/lib/fwupd"
      # iwd stores the wifi network and passphrase here, and NetworkManager
      # regenerates that file from the profile. Without this the tmpfs root wipes
      # it and NM asks an agent for the secret a headless box lacks. Existing
      # installs: mount, then bcachefs subvolume create <mnt>/var/lib/iwd.
      "/var/lib/iwd"
      "/var/lib/systemd"
      "/var/lib/tailscale"
      "/var/lib/upower"
      "/var/log"
      # Root is a 25%-of-RAM tmpfs; multi-GB developer scratch belongs on the SSD.
      "/tmp"
      "/var/tmp"
    ];
  };

  boot = {
    initrd.systemd.enable = true;
    kernelPackages = pkgs.linuxPackages_latest;
    kernelParams = singleton "zswap.enabled=0";

    loader = {
      timeout = 0;

      systemd-boot = {
        enable = true;
        editor = false;
        configurationLimit = 10;
        consoleMode = "keep";
      };

      efi.canTouchEfiVariables = true;
    };
  };

  # 12 cores, but most of a system rebuild is single-threaded python and node
  # builds. Two jobs used two cores and left the rest idle, which is what made
  # the 2026-11-12 nixpkgs bump (310 locally built paths) take two hours.
  nix.settings = {
    cores = 2;
    max-jobs = 6;
  };

  # Replace systemd's default tmp.conf instead of adding duplicate path rules.
  environment.etc."tmpfiles.d/tmp.conf".text = ''
    d /tmp 1777 root root 21d
    d /var/tmp 1777 root root 21d
  '';

  # Linux 7.2 rejects compression= and background_compression= at mount time.
  # systemd-tmpfiles-setup runs after local-fs.target, so the mounted
  # filesystem's sysfs options exist before the globs are expanded.
  systemd.tmpfiles.rules = [
    "w /sys/fs/bcachefs/*/options/compression - - - - none"
    "w /sys/fs/bcachefs/*/options/background_compression - - - - zstd:3"
  ];

  # NixOS's getaddrinfo module owns gai.conf by default; force IPv4 preference.
  environment.etc."gai.conf".text = mkForce "precedence ::ffff:0:0/96 100\n";

  # Daemon builds and agent subprocesses do not inherit interactive shell settings.
  # Keep this scoped to developer services; ordinary services retain their environment.
  systemd.services.nix-daemon.environment = {
    inherit (config.home.users.${config.nc.user.name}.environment.sessionVariables) TMPDIR TMP TEMP;
  };

  systemd.services.t3code.environment = {
    inherit (config.home.users.${config.nc.user.name}.environment.sessionVariables) TMPDIR TMP TEMP;
  };

  swapDevices = mkForce [ ];

  zramSwap = {
    enable = true;
    algorithm = "zstd";
    memoryPercent = 100;
    priority = 100;
  };

  services.bcachefs.autoScrub.enable = true;
  services.fstrim.enable = true;

  services.fwupd.enable = true;
  services.thermald.enable = true;

  services.chrony = {
    enable = true;
    enableNTS = true;
    servers = [ ];
    extraConfig = ''
      server time.cloudflare.com iburst nts ipv4
      server time.cloudflare.com iburst nts ipv6
    '';
  };

  services.timesyncd.enable = mkForce false;

  networking.networkmanager.wifi.powersave = false;

  # Avoid stranding Tailscale's coordination connection on an expired temporary address.
  networking.tempAddresses = "disabled";

  # Crash recovery and resource guardrails for long-running agent work.
  boot.kernel.sysctl = {
    "fs.inotify.max_user_instances" = 1024;
    "fs.inotify.max_user_watches" = 524288;
    "kernel.panic" = 10;
    "kernel.panic_on_oops" = 1;
    # Fail established TCP connections sooner when their path stops acknowledging data.
    "net.ipv4.tcp_retries2" = 8;
    "vm.max_map_count" = 1048576;
  };

  services.tailscale = {
    enable = true;
    openFirewall = true;
  };

  networking.firewall = {
    enable = true;
    checkReversePath = "loose";
    extraReversePathFilterRules = ''iifname "${config.services.tailscale.interfaceName}" accept'';
    trustedInterfaces = singleton "tailscale0";
  };

  services.openssh = {
    enable = true;
    openFirewall = false;

    settings = {
      KbdInteractiveAuthentication = false;
      PasswordAuthentication = false;
      PermitRootLogin = "no";
    };
  };

  security.pam.loginLimits = [
    {
      domain = "*";
      type = "soft";
      item = "nofile";
      value = "65536";
    }
    {
      domain = "*";
      type = "hard";
      item = "nofile";
      value = "1048576";
    }
  ];

  security.sudo.wheelNeedsPassword = mkForce false;

  systemd.settings.Manager = {
    DefaultLimitNOFILE = "65536:1048576";
    RebootWatchdogSec = "2min";
    RuntimeWatchdogSec = "30s";
  };

  systemd.user.settings.Manager.DefaultLimitNOFILE = "65536:1048576";

  services.logind.settings.Login = {
    HandleLidSwitch = "ignore";
    HandleLidSwitchDocked = "ignore";
    HandleLidSwitchExternalPower = "ignore";
    IdleAction = "ignore";
  };

  services.upower = {
    ignoreLid = true;
    # The AC-aware policy below owns shutdown; UPower's HybridSleep default
    # falls back to PowerOff when sleep and hibernation are disabled.
    allowRiskyCriticalPowerAction = true;
    criticalPowerAction = "Ignore";
  };

  services.power-profiles-daemon.enable = true;

  systemd.sleep.settings.Sleep = {
    AllowSuspend = false;
    AllowHibernation = false;
    AllowSuspendThenHibernate = false;
    AllowHybridSleep = false;
  };

  environment.etc."machine-id".source = "/var/lib/systemd/machine-id";

  system.activationScripts.manara-machine-id = {
    deps = singleton "etc";
    text = /* bash */ ''
      if ! ${test} -s /var/lib/systemd/machine-id; then
        machineIdFile="$(${mktemp})"
        trap '${remove} --force "$machineIdFile"' EXIT
        ${systemdId128} new > "$machineIdFile"
        ${install} --group=root --mode=0444 --owner=root "$machineIdFile" /var/lib/systemd/machine-id
      fi
    '';
  };

  systemd.services.manara-battery-conservation = {
    description = "Enable Lenovo battery conservation mode";
    after = singleton "systemd-modules-load.service";
    wantedBy = singleton "multi-user.target";

    script = /* bash */ ''
      configured=false

      for setting in /sys/class/power_supply/*/charge_types; do
        if [[ -w "$setting" ]] && ${grep} --quiet --extended-regexp 'Long(_| )Life' "$setting"; then
          printf 'Long_Life\n' > "$setting"
          configured=true
        fi
      done

      if [[ "$configured" == false ]]; then
        for setting in /sys/bus/platform/devices/VPC2004:*/conservation_mode; do
          if [[ -w "$setting" ]]; then
            printf '1\n' > "$setting"
          fi
        done
      fi
    '';

    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
  };

  systemd.services.manara-power-profile = {
    description = "Manage AC/battery power and shut down at 20% on battery";
    after = singleton "power-profiles-daemon.service";
    requires = singleton "power-profiles-daemon.service";

    serviceConfig = {
      Type = "oneshot";
      ExecStart =
        getExe
        <| pkgs.writers.writeNuBin "manara-power-policy" /* nu */ ''
          def read-power [name: string]: nothing -> string {
            open --raw $"/sys/class/power_supply/($name)" | str trim
          }

          # Unknown or unreadable AC state must never authorize a shutdown.
          let ac = read-power "ACAD/online"
          let capacity = read-power "BAT1/capacity" | into int
          let status = read-power "BAT1/status"
          print $"AC=($ac) battery=($capacity)% status=($status)"

          let profile = match $ac {
            "1" => "performance"
            "0" => "power-saver"
            _ => { error make { msg: "Unknown AC state; skipping power policy" } }
          }
          let current = ^${powerProfilesCtl} get | complete
          if $current.exit_code != 0 or ($current.stdout | str trim) != $profile {
            let result = ^${powerProfilesCtl} set $profile | complete
            if $result.exit_code != 0 {
              print --stderr $"Failed to select ($profile): ($result.stderr)"
            }
          }

          if $ac == "0" and $status == "Discharging" and $capacity >= 0 and $capacity <= 20 {
            # Recheck immediately before shutdown in case AC was reconnected.
            if (read-power "ACAD/online") == "0" and (read-power "BAT1/status") == "Discharging" {
              print $"Battery at ($capacity)% without AC; powering off"
              let result = ^${systemctl} poweroff | complete
              if $result.exit_code != 0 {
                error make { msg: $"Shutdown failed: ($result.stderr)" }
              }
            }
          }
        '';
    };
  };

  systemd.timers.manara-power-profile = {
    description = "Check Manara's power source and battery every minute";
    wantedBy = singleton "timers.target";
    timerConfig = {
      OnBootSec = "30s";
      OnUnitInactiveSec = "60s";
      AccuracySec = "1s";
    };
  };

  systemd.services.manara-net-watchdog = {
    description = "Recover Wi-Fi and Tailscale connectivity when offline";
    after = [
      "NetworkManager.service"
      "tailscaled.service"
    ];

    serviceConfig = {
      Type = "oneshot";
      ExecStart =
        getExe
        <| pkgs.writers.writeNuBin "manara-net-watchdog" /* nu */ ''
          def read-counter [path: string]: nothing -> int {
            if not ($path | path exists) {
              return 0
            }
            try { open --raw $path | str trim | into int } catch { 0 }
          }

          def default-gateway []: nothing -> string {
            let route = (^${ip} -4 route show default | complete)
            if $route.exit_code != 0 {
              return ""
            }
            let parsed = ($route.stdout | lines | parse --regex 'default via (?<gateway>\S+)')
            if ($parsed | is-empty) {
              ""
            } else {
              $parsed | first | get gateway
            }
          }

          def internet-reachable []: nothing -> bool {
            let gateway = (default-gateway)
            if $gateway == "" {
              print "No default IPv4 gateway"
              return false
            }
            let gateway_ping = (^${ping} -4 -c 1 -W 2 $gateway | complete)
            if $gateway_ping.exit_code != 0 {
              print $"Default IPv4 gateway ($gateway) is unreachable"
              return false
            }
            let public_ping = (^${ping} -4 -c 1 -W 2 1.1.1.1 | complete)
            if $public_ping.exit_code != 0 {
              print "1.1.1.1 is unreachable"
              return false
            }
            let http = (^${curl} --ipv4 --fail --silent --show-error --max-time 5 --output /dev/null https://pkgs.tailscale.com/ | complete)
            if $http.exit_code != 0 {
              print $"HTTPS probe failed: ($http.stderr | str trim)"
              return false
            }
            true
          }

          def tailscale-healthy []: nothing -> bool {
            let status = (^${tailscale} status --json --peers=false | complete)
            if $status.exit_code != 0 {
              return false
            }
            let parsed = (try { $status.stdout | from json } catch { {} })
            ($parsed.BackendState? == "Running") and ($parsed.Self?.Online? == true)
          }

          let counter_file = "/run/manara-net-watchdog-fails"
          let internet_ok = (internet-reachable)
          let tailscale_ok = (tailscale-healthy)

          if $internet_ok and $tailscale_ok {
            if ($counter_file | path exists) {
              rm --force $counter_file
            }
            return
          }

          let fails = (read-counter $counter_file) + 1
          $"($fails)\n" | save --force $counter_file

          if $fails < 2 {
            print $"Connectivity unhealthy: internet=($internet_ok) tailscale=($tailscale_ok), attempt ($fails)/2; waiting before recovery"
            return
          }

          if not $internet_ok {
            print "Internet probe failed; resetting NetworkManager and restarting tailscaled.service"
            ^${nmcli} networking on | complete | ignore
            ^${nmcli} device wifi rescan | complete | ignore
            ^${systemctl} try-restart NetworkManager.service | complete | ignore
            ^${systemctl} try-restart tailscaled.service | complete | ignore
          } else {
            print "Internet is up but Tailscale is unhealthy; restarting tailscaled.service"
            ^${systemctl} try-restart tailscaled.service | complete | ignore
          }

          rm --force $counter_file
        '';
    };
  };

  systemd.timers.manara-net-watchdog = {
    description = "Check Manara's Wi-Fi and Tailscale connectivity every 2 minutes";
    wantedBy = singleton "timers.target";
    timerConfig = {
      OnBootSec = "5min";
      OnUnitActiveSec = "2min";
      AccuracySec = "15s";
    };
  };

  systemd.services.manara-kernel-check = {
    description = "Record kernel oops/panic and missing PCI network drivers";
    after = [
      "systemd-pstore.service"
      "systemd-udev-settle.service"
    ];
    wantedBy = singleton "multi-user.target";

    serviceConfig = {
      Type = "oneshot";
      ExecStart =
        getExe
        <| pkgs.writers.writeNuBin "manara-kernel-check" /* nu */ ''
          def pstore-issues [release: string]: nothing -> list<string> {
            let root = "/var/lib/systemd/pstore"
            if not ($root | path exists) {
              return []
            }
            let found = (^${grep} --recursive --files-with-matches --ignore-case --extended-regexp -- "oops|panic" $root | complete)
            if $found.exit_code > 1 {
              return []
            }
            $found.stdout
            | lines
            | where { |file| (^${grep} --quiet --fixed-strings -- $release $file | complete).exit_code == 0 }
            | each { |file| $"pstore oops/panic for ($release): ($file)" }
          }

          def missing-pci-drivers []: nothing -> list<string> {
            let root = "/sys/bus/pci/devices"
            if not ($root | path exists) {
              return []
            }
            ls $root
            | get name
            | where { |device|
                let class_file = ($device | path join "class")
                if not ($class_file | path exists) {
                  false
                } else {
                  let pci_class = (open --raw $class_file | str trim)
                  ($pci_class | str starts-with "0x02") and not (($device | path join "driver") | path exists)
                }
              }
            | each { |device| $"PCI network device ($device | path basename) has no driver" }
          }

          let release = (^${uname} --kernel-release | str trim)
          let issues = ((pstore-issues $release) | append (missing-pci-drivers))

          let error_file = "/run/manara-kernel-error"
          let motd_dir = "/run/motd.d"
          let motd_file = ($motd_dir | path join "90-manara-kernel")

          if ($issues | is-empty) {
            if ($error_file | path exists) {
              rm --force $error_file
            }
            if ($motd_file | path exists) {
              rm --force $motd_file
            }
          } else {
            ^${mkdir} --parents $motd_dir
            let details = ($issues | str join "\n")
            $"($details)\n" | save --force $error_file
            $"Kernel check failed:\n($details)\n" | save --force $motd_file
          }
        '';
    };
  };

  users.users.${config.nc.user.name} = {
    isNormalUser = true;
    linger = true;
    home = config.nc.user.homeDirectory;
    shell = pkgs.nushell;

    extraGroups = [
      "input"
      "kvm"
      "networkmanager"
      "render"
      "video"
      "wheel"
    ];

    packages = with pkgs; [
      bc
      file
      gcc
      gnumake
      inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.manara-doctor
    ];

    openssh.authorizedKeys.keys = singleton "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPVbh74Osri8TqrnMnwMIN4RWJhXSRpyZ5HJpEK5PTwX ukghori08@gmail.com";
  };

  system.stateVersion = "26.05";
}
