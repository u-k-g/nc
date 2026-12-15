{ self, ... }:

{
  flake.nixosModules.solidcraft =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      inherit (lib.lists) singleton;
      inherit (lib.modules) mkIf;
      inherit (lib.options) mkEnableOption;
      inherit (lib.strings) escapeShellArg makeBinPath;

      cfg = config.nc.nixos.solidcraft;
      user = config.nc.user;
      solidcraftCli = self.packages.${pkgs.stdenv.hostPlatform.system}.solidcraft-cli;
      arch = if pkgs.stdenv.hostPlatform.isAarch64 then "aarch64" else "x86_64";
    in
    {
      options.nc.nixos.solidcraft.enable = mkEnableOption "headless SolidCraft CLI and agent skills";

      config = {
        programs.nix-ld.enable = mkIf cfg.enable true;

        home.users.${user.name} = {
          packages = mkIf cfg.enable <| singleton solidcraftCli;

          # Install the latest stable solidcraft-cli release tarball into
          # ~/.local/share/solidcraft-cli and extract its built-in agent skills
          # into ~/.agents/skills and ~/.claude/skills on activation.
          activationScripts.solidcraft-cli-latest =
            mkIf cfg.enable /* bash */ ''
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

                home_dir=${escapeShellArg user.homeDirectory}
                data_dir="$home_dir/.local/share/solidcraft-cli"
                new_dir="$data_dir.new"
                old_dir="$data_dir.old"
                state_file="$home_dir/.local/state/solidcraft-cli/source"
                agents_skills_dir="$home_dir/.agents/skills"
                claude_skills_dir="$home_dir/.claude/skills"

                release_is_valid() {
                  [ -x "$1/solidcraft-cli" ]
                }

                install_skills() {
                  local bin=$1
                  local skill="" line files file target

                  mkdir --parents "$agents_skills_dir" "$claude_skills_dir"

                  while IFS= read -r line; do
                    if [[ "$line" =~ ^solidcraft-[a-z0-9-]+$ ]]; then
                      skill="$line"
                    elif [[ -n "$skill" && "$line" == "  files: "* ]]; then
                      files="''${line#  files: }"
                      IFS=',' read -r -a file_list <<< "$files"

                      for target in "$agents_skills_dir/$skill" "$claude_skills_dir/$skill"; do
                        rm --recursive --force "$target.new"
                        mkdir --parents "$target.new"
                      done

                      for file in "''${file_list[@]}"; do
                        file="''${file# }"
                        for target in "$agents_skills_dir/$skill" "$claude_skills_dir/$skill"; do
                          mkdir --parents "$target.new/$(dirname "$file")"
                        done

                        if [[ "$file" == "SKILL.md" ]]; then
                          LD_LIBRARY_PATH=${pkgs.stdenv.cc.cc.lib}/lib "$bin" skill "$skill" \
                            > "$agents_skills_dir/$skill.new/$file"
                        else
                          LD_LIBRARY_PATH=${pkgs.stdenv.cc.cc.lib}/lib "$bin" skill "$skill" "$file" \
                            > "$agents_skills_dir/$skill.new/$file"
                        fi

                        cp "$agents_skills_dir/$skill.new/$file" "$claude_skills_dir/$skill.new/$file"
                      done

                      for target in "$agents_skills_dir/$skill" "$claude_skills_dir/$skill"; do
                        rm --recursive --force "$target"
                        mv "$target.new" "$target"
                      done

                      skill=""
                    fi
                  done < <(LD_LIBRARY_PATH=${pkgs.stdenv.cc.cc.lib}/lib "$bin" skill)
                }

                mkdir --parents "$(dirname "$data_dir")"
                if [ ! -e "$data_dir" ] && [ -e "$old_dir" ]; then
                  mv "$old_dir" "$data_dir"
                fi
                rm --recursive --force "$new_dir"
                if [ -e "$data_dir" ]; then
                  rm --recursive --force "$old_dir"
                fi

                if ! release="$(curl --fail --location --silent --show-error --retry 3 \
                  https://api.github.com/repos/tangency-labs/solidcraft/releases/latest)"; then
                  printf 'warning: failed to check the latest SolidCraft release; keeping the installed version\n' >&2
                  if release_is_valid "$data_dir" && [ ! -f "$agents_skills_dir/solidcraft-modeling/SKILL.md" ]; then
                    install_skills "$data_dir/solidcraft-cli"
                  fi
                  exit 0
                fi

                tag="$(printf '%s' "$release" | jq --raw-output '
                  select(.draft == false and .prerelease == false)
                  | .tag_name
                  | select(test("^v[0-9]+[.][0-9]+[.][0-9]+$"))
                ')"
                asset_url="$(printf '%s' "$release" | jq --raw-output --arg name "solidcraft-cli-''${tag#v}-linux-${arch}.tar.gz" '
                  [.assets[] | select(.name == $name) | .browser_download_url] | first // empty
                ')"
                if [ -z "$tag" ] || [ -z "$asset_url" ]; then
                  printf 'warning: no linux-${arch} CLI tarball in the latest SolidCraft release; keeping the installed version\n' >&2
                  exit 0
                fi

                if release_is_valid "$data_dir" \
                  && [ -f "$state_file" ] \
                  && [ "$(< "$state_file")" = "$asset_url" ]; then
                  if [ ! -f "$agents_skills_dir/solidcraft-modeling/SKILL.md" ] \
                    || [ ! -f "$claude_skills_dir/solidcraft-modeling/SKILL.md" ]; then
                    install_skills "$data_dir/solidcraft-cli"
                  fi
                  printf 'SolidCraft CLI %s is already installed\n' "$tag"
                  exit 0
                fi

                printf 'Installing SolidCraft CLI %s from %s\n' "$tag" "$asset_url"
                mkdir "$new_dir"
                if ! curl --fail --location --silent --show-error --retry 3 "$asset_url" \
                  | tar --extract --gzip --directory "$new_dir" --strip-components=1 \
                  || ! release_is_valid "$new_dir"; then
                  rm --recursive --force "$new_dir"
                  printf 'warning: failed to install SolidCraft CLI %s; keeping the installed version\n' "$tag" >&2
                  exit 0
                fi

                if [ -e "$data_dir" ]; then
                  mv "$data_dir" "$old_dir"
                fi
                mv "$new_dir" "$data_dir"
                rm --recursive --force "$old_dir"

                mkdir --parents "$(dirname "$state_file")"
                printf '%s' "$asset_url" > "$state_file"

                install_skills "$data_dir/solidcraft-cli"
              )
            '';
        };
      };
    };
}
