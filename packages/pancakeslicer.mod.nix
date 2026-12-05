{ ... }:

{
  perSystem =
    { pkgs, ... }:
    {
      packages.pancakeslicer = pkgs.callPackage (
        {
          coreutils,
          fetchurl,
          ffmpeg,
          lib,
          makeWrapper,
          nodejs,
          stdenvNoCC,
          util-linux,
        }:
        let
          inherit (lib.lists) singleton;

          # Bump: set version to the new release tag, run nix build .#pancakeslicer,
          # then copy the got: sha256 into hash.
          version = "0.5.11";

          binPath = lib.makeBinPath [
            coreutils
            nodejs
            util-linux
            ffmpeg
          ];
        in
        stdenvNoCC.mkDerivation {
          pname = "pancakeslicer";
          inherit version;

          src = fetchurl {
            url = "https://github.com/ZimengXiong/PancakeSlicer/releases/download/v${version}/PancakeSlicer-${version}-linux-x64.tar.gz";
            hash = "sha256-Fo1M/nMAkR66sKvS/ZoXgnYoqcHo6QlUmZ/PGb9j+wU=";
          };

          nativeBuildInputs = singleton makeWrapper;
          dontUnpack = true;
          dontFixup = true;

          # The server hashes the engine and compares it with surface-manifest.json,
          # so the tree stays byte-identical; dontFixup skips strip and shebang edits.
          installPhase = ''
            runHook preInstall

            mkdir -p "$out/bin" "$out/lib/pancakeslicer"

            tar -xzf "$src" -C "$out/lib/pancakeslicer" --strip-components=2 --wildcards \
              '*/resources/engine' \
              '*/resources/web'

            makeWrapper "$out/lib/pancakeslicer/engine/orca-webapp-server" "$out/bin/pancakeslicer" \
              --set PATH "${binPath}" \
              --set ORCA_WEB_STATIC "$out/lib/pancakeslicer/web" \
              --set ORCA_WEB_TOOL "$out/lib/pancakeslicer/engine/nonplanar_slice_tool" \
              --set ORCA_WEB_RESOURCES "$out/lib/pancakeslicer/engine/resources" \
              --set ORCA_WEB_SURFACE_MANIFEST "$out/lib/pancakeslicer/engine/surface-manifest.json" \
              --set ORCA_WEB_ARTIFACT_QUALIFICATION "$out/lib/pancakeslicer/engine/artifact-qualification.ready" \
              --set ORCA_WEB_SUPPORT_FINS_NODE "${nodejs}/bin/node" \
              --set ORCA_WEB_SUPPORT_FINS_CLI "$out/lib/pancakeslicer/engine/support-fins/support-fins.mjs" \
              --set ORCA_WEB_SOURCE_URL "https://github.com/ZimengXiong/PancakeSlicer"

            runHook postInstall
          '';

          meta = {
            description = "Slicing engine and web UI for nonplanar 3D printing";
            homepage = "https://github.com/ZimengXiong/PancakeSlicer";
            license = lib.licenses.agpl3Only;
            platforms = singleton "x86_64-linux";
            sourceProvenance = singleton lib.sourceTypes.binaryNativeCode;
            mainProgram = "pancakeslicer";
          };
        }
      ) { };
    };
}
