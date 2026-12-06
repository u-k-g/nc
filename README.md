# nix config

Update the inputs that i care to update frequently, leaving nixpkgs and the infrastructure inputs where they are.

```nu
nix flake update edge helium homebrew homebrew-apple homebrew-ardia homebrew-cask homebrew-core homebrew-felixkratz homebrew-osx-cross-arm homebrew-tinycast paneru
```

rebuild with `./rebuild.nu`.
