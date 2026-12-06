# nc

## Updating

Update the inputs that carry frequently used software: edge (kitty, zed,
t3code on Linux, nushell, pnpm, jj, gh), Helium, every homebrew tap, and
paneru. This leaves nixpkgs and the infrastructure inputs where they are.

```nu
nix flake update edge helium homebrew homebrew-apple homebrew-ardia homebrew-cask homebrew-core homebrew-felixkratz homebrew-osx-cross-arm homebrew-tinycast paneru
```

Then rebuild with `./rebuild.nu`.
