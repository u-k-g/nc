{
  config,
  lib,
  pkgs,
  ...
}:

let
  inherit (lib.meta) getExe;
  inherit (lib.modules) mkIf;
  user = config.nc.user;

  switchbladeConfigDir = "${user.homeDirectory}/.config/switchblade";
  switchbladeDataDir = "${user.homeDirectory}/.local/share/switchblade";
  switchbladeApp = "${switchbladeDataDir}/Switchblade.app";
  switchbladeState = "${user.homeDirectory}/.local/state/switchblade/source";
in
{
  home.users.${user.name} = {
    activationScripts.switchblade-config =
      mkIf pkgs.stdenv.hostPlatform.isDarwin
      <| ''
        (
          set -euo pipefail

          config_dir=${lib.escapeShellArg switchbladeConfigDir}
          ${pkgs.coreutils}/bin/mkdir --parents --mode=0700 "$config_dir"

          for name in glass.tsv overrides.tsv snippets.tsv widgets.tsv; do
            source=${lib.escapeShellArg "${../../dotfiles/config/switchblade}"}/"$name"
            ${pkgs.coreutils}/bin/install --mode=0600 "$source" "$config_dir/$name.new"
            ${pkgs.coreutils}/bin/mv --force "$config_dir/$name.new" "$config_dir/$name"
          done
        )
      '';

    activationScripts.switchblade-latest =
      mkIf pkgs.stdenv.hostPlatform.isDarwin
      <| ''
        (
          set -euo pipefail

          export CURL_CA_BUNDLE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt

          api='https://api.github.com/repos/anomalyco/switchblade/releases/latest'
          switchblade_app=${lib.escapeShellArg switchbladeApp}
          switchblade_data_dir=${lib.escapeShellArg switchbladeDataDir}
          state_file=${lib.escapeShellArg switchbladeState}
          new_app="$switchblade_data_dir/.Switchblade.app.new"
          old_app="$switchblade_data_dir/.Switchblade.app.old"

          ${pkgs.coreutils}/bin/mkdir --parents ${lib.escapeShellArg "${user.homeDirectory}/Applications"}
          ${pkgs.coreutils}/bin/ln --symbolic --force --no-dereference "$switchblade_app" ${lib.escapeShellArg "${user.homeDirectory}/Applications/Switchblade.app"}

          app_is_valid() {
            local app=$1
            local executable
            local identifier

            [ -f "$app/Contents/Info.plist" ] || return 1
            executable="$(/usr/bin/plutil -extract CFBundleExecutable raw "$app/Contents/Info.plist")" || return 1
            [ "$executable" = switchblade ] || return 1
            [ -x "$app/Contents/MacOS/$executable" ] || return 1
            identifier="$(/usr/bin/plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")" || return 1
            [ "$identifier" = anomaly.switchblade ] || return 1
            /usr/bin/codesign --verify --deep --strict "$app"
          }

          ${pkgs.coreutils}/bin/mkdir --parents "$switchblade_data_dir"
          if [ ! -e "$switchblade_app" ] && [ -e "$old_app" ]; then
            ${pkgs.coreutils}/bin/mv "$old_app" "$switchblade_app"
          fi
          ${pkgs.coreutils}/bin/rm -rf "$new_app"
          if [ -e "$switchblade_app" ]; then
            ${pkgs.coreutils}/bin/rm -rf "$old_app"
          fi

          release_probe="$switchblade_data_dir/.switchblade-release.json"
          if ${getExe pkgs.curl} --fail --location --silent --show-error --retry 3 "$api" --output "$release_probe"; then
            release="$(${getExe pkgs.jq} --compact-output '
              [
                select(.draft == false and .prerelease == false)
                | select(.tag_name | test("^v[0-9]+[.][0-9]+[.][0-9]+$")) as $release
                | ($release.tag_name | ltrimstr("v")) as $version
                | (
                    $release.assets
                    | map(select(.name == "Switchblade-\($version)-macos-arm64.dmg"))
                    | first
                    // (
                      $release.assets
                      | map(select(.name | test("^Switchblade-.*-macos-arm64[.]dmg$")))
                      | first
                    )
                  ) as $dmg
                | select($dmg != null)
                | $release.assets[]
                | select(.name == ($dmg.name + ".sha256")) as $checksum
                | {
                    tag: $release.tag_name,
                    version: $version,
                    asset_name: $dmg.name,
                    asset_url: $dmg.browser_download_url,
                    checksum_name: $checksum.name,
                    checksum_url: $checksum.browser_download_url
                  }
              ]
              | first // {}
            ' "$release_probe")"
            ${pkgs.coreutils}/bin/rm -f "$release_probe"
            tag="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.tag // empty')"
            version="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.version // empty')"
            asset_name="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.asset_name // empty')"
            asset_url="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.asset_url // empty')"
            checksum_name="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.checksum_name // empty')"
            checksum_url="$(printf '%s' "$release" | ${getExe pkgs.jq} --raw-output '.checksum_url // empty')"
          else
            ${pkgs.coreutils}/bin/rm -f "$release_probe"
            if app_is_valid "$switchblade_app"; then
              installed_version="$(/usr/bin/plutil \
                -extract CFBundleShortVersionString raw \
                "$switchblade_app/Contents/Info.plist")"
              printf 'warning: failed to check latest Switchblade release; keeping Switchblade %s\n' "$installed_version" >&2
              exit 0
            fi
            printf 'warning: failed to check latest Switchblade release; skipping Switchblade install\n' >&2
            exit 0
          fi

          if [ -z "$tag" ] || [ -z "$version" ] || [ -z "$asset_name" ] || [ -z "$asset_url" ] || [ -z "$checksum_name" ] || [ -z "$checksum_url" ]; then
            printf 'error: failed to resolve the latest stable Switchblade macOS arm64 DMG and checksum from release metadata\n' >&2
            exit 1
          fi

          state_value="$tag $asset_name $asset_url $checksum_name $checksum_url"
          if app_is_valid "$switchblade_app" \
            && [ -f "$state_file" ] \
            && [ "$(< "$state_file")" = "$state_value" ]; then
            printf 'Switchblade %s is already installed\n' "$version"
            exit 0
          fi

          temp_dir="$(${pkgs.coreutils}/bin/mktemp --directory -t switchblade.XXXXXXXXXX)"
          mount_dir="$temp_dir/mount"
          mounted=false
          cleanup() {
            if [ "$mounted" = true ]; then
              /usr/sbin/diskutil eject "$mount_dir" >/dev/null || true
            fi
            ${pkgs.coreutils}/bin/rm -rf "$temp_dir"
          }
          trap cleanup EXIT

          dmg="$temp_dir/$asset_name"
          checksum_file="$temp_dir/$checksum_name"
          printf 'Installing Switchblade %s from %s\n' "$tag" "$asset_url"
          ${getExe pkgs.curl} --fail --location --silent --show-error --retry 3 "$asset_url" --output "$dmg"
          ${getExe pkgs.curl} --fail --location --silent --show-error --retry 3 "$checksum_url" --output "$checksum_file"

          expected_hash=
          expected_name=
          if ! read -r expected_hash expected_name < "$checksum_file"; then
            printf 'error: the Switchblade checksum sidecar is empty\n' >&2
            exit 1
          fi
          case "$expected_hash" in
            "" | *[!0-9a-fA-F]*)
              printf 'error: the Switchblade checksum sidecar does not contain a hex digest\n' >&2
              exit 1
              ;;
          esac
          if [ "''${#expected_hash}" -ne 64 ]; then
            printf 'error: the Switchblade checksum digest has unexpected length\n' >&2
            exit 1
          fi
          if [ "$expected_name" != "$asset_name" ]; then
            printf 'error: the Switchblade checksum sidecar names %s instead of %s\n' "$expected_name" "$asset_name" >&2
            exit 1
          fi
          actual_hash="$(${pkgs.coreutils}/bin/sha256sum "$dmg" | ${pkgs.coreutils}/bin/cut -d' ' -f1)"
          expected_hash="$(printf '%s' "$expected_hash" | ${pkgs.coreutils}/bin/tr 'A-F' 'a-f')"
          if [ "$actual_hash" != "$expected_hash" ]; then
            printf 'error: Switchblade DMG checksum mismatch: expected %s, got %s\n' "$expected_hash" "$actual_hash" >&2
            exit 1
          fi

          ${pkgs.coreutils}/bin/mkdir --parents "$mount_dir"
          /usr/sbin/diskutil image attach \
            --readOnly \
            --nobrowse \
            --mountPoint "$mount_dir" \
            "$dmg" >/dev/null
          mounted=true

          source_app=
          for candidate in "$mount_dir"/*.app; do
            [ -d "$candidate" ] || continue
            if [ -n "$source_app" ]; then
              printf 'error: the Switchblade disk image contains multiple top-level app bundles\n' >&2
              exit 1
            fi
            source_app=$candidate
          done

          if [ -z "$source_app" ] || ! app_is_valid "$source_app"; then
            printf 'error: the Switchblade disk image does not contain one valid top-level app bundle\n' >&2
            exit 1
          fi

          /usr/bin/ditto "$source_app" "$new_app"
          /usr/bin/codesign --verify --deep --strict "$new_app"

          /usr/sbin/diskutil eject "$mount_dir" >/dev/null
          mounted=false

          if [ -e "$switchblade_app" ]; then
            ${pkgs.coreutils}/bin/mv "$switchblade_app" "$old_app"
          fi
          if ! ${pkgs.coreutils}/bin/mv "$new_app" "$switchblade_app"; then
            if [ -e "$old_app" ]; then
              ${pkgs.coreutils}/bin/mv "$old_app" "$switchblade_app"
            fi
            exit 1
          fi
          ${pkgs.coreutils}/bin/rm -rf "$old_app"

          state_dir="$(${pkgs.coreutils}/bin/dirname "$state_file")"
          ${pkgs.coreutils}/bin/mkdir --parents "$state_dir"
          printf '%s' "$state_value" > "$state_file.new"
          ${pkgs.coreutils}/bin/mv --force "$state_file.new" "$state_file"

          printf 'Installed Switchblade %s at %s\n' "$version" "$switchblade_app"
        )
      '';
  };
}
