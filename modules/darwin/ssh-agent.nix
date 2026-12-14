{ ... }:

{
  # The macOS ssh-agent starts empty at login. AddKeysToAgent in ~/.ssh/config
  # only loads a key after ssh itself uses it, so jj's ssh signing fails with
  # "No private key found" until then. Load the keys whose passphrases are in
  # the login Keychain at every login. Apple's ssh-add is the one that reads the
  # Keychain; the nix openssh build has no --apple-load-keychain.
  # nix-darwin prefixes the label with org.nixos.
  launchd.user.agents."ssh-add".serviceConfig = {
    ProgramArguments = [
      "/usr/bin/ssh-add"
      "--apple-load-keychain"
    ];
    RunAtLoad = true;
  };
}
