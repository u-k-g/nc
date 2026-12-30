{ ... }:

{
  flake.homeModules.slop =
    {
      config,
      hostName,
      lib,
      pkgs,
      ...
    }:
    let
      inherit (lib.attrsets) nameValuePair;
      inherit (lib.lists) optionals;
      inherit (lib.strings)
        concatStringsSep
        fileContents
        ;

      skills = [
        "correct"
        "design-taste-frontend"
        "handoff"
        "nix"
        "principle-boundary-discipline"
        "principle-encode-lessons-in-structure"
        "principle-fix-root-causes"
        "principle-foundational-thinking"
        "principle-guard-the-context-window"
        "principle-laziness-protocol"
        "principle-minimize-reader-load"
        "principle-subtract-before-you-add"
        "whitelist-git-ignore"
        "wrtcmtmsg"
      ];

      skillsDir = ../dotfiles/agents/skills;
      hostAgentsPath = ../dotfiles/agents + "/agents.${hostName}.md";

      agentsRules = concatStringsSep "\n\n" (
        [ (fileContents ../dotfiles/agents/agents.global.md) ]
        ++ optionals (lib.pathExists hostAgentsPath) [ (fileContents hostAgentsPath) ]
      );

      localSkill =
        name:
        pkgs.runCommand "agent-skill-${name}" { }
        <| ''
          mkdir -p "$out"
          cp -r ${skillsDir}/${name}/. "$out"/
        '';
    in
    {
      # Generate each skill as real files rather than symlinks so every harness reads them.
      files =
        {
          ".agents/AGENTS.md".text = agentsRules;

          ".config/opencode/AGENTS.md".source = config.files.".agents/AGENTS.md".target;
          # Antigravity reads ~/.agents/skills on its own but takes global rules only from ~/.gemini.
          ".gemini/AGENTS.md".source = config.files.".agents/AGENTS.md".target;
          ".grok/AGENTS.md".source = config.files.".agents/AGENTS.md".target;

          ".cursor/rules/agents.mdc".text = ''
            ---
            description: Agent instructions. Follow these rules at all times.
            alwaysApply: true
            ---

            ${agentsRules}
          '';
        }
        // lib.listToAttrs (
          map (
            name:
            nameValuePair ".agents/skills/${name}" {
              source = localSkill name;
            }
          ) skills
        );
    };
}
