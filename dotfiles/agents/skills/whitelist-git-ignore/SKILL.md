---
name: whitelist-git-ignore
description: Create or update a deny-by-default .gitignore. Use for whitelist-only, allowlist, or nc-style .gitignore requests.
---

# Whitelist Git Ignore

Start with `*` and admit only what belongs in version control: scoped source extensions in source directories, and exact paths for everything else.

## Order

```gitignore
*

!/.gitignore

!/src/
!/src/**/
!/docs/

!/src/**/*.ts

!/README.md
!/docs/architecture.md
```

## Rules

- Inspect `AGENTS.md`, existing `.gitignore`, `jj file list`, and `jj st` first. Keep every intentionally tracked file admitted; flag surprising tracked artifacts instead of blindly whitelisting them.
- Reopen only source directories where new source files belong, and scope extension rules to them (e.g. `!/src/**/*.ts`, not repo-wide `!*.ts`).
- Admit Markdown, Nu, shell scripts, configs, assets, and agent skills by exact path. Never use broad `!*.md`, `!*.nu`, or `!*.sh`.
- Never reopen generated directories (`node_modules`, `dist`, `build`, `.direnv`, caches) or admit secrets.
- Do not change VCS tracking state unless asked.

## Verify

Check `jj diff -- .gitignore` and `jj st`. Confirm every intended tracked file is covered and that new notes, scripts, skills, or build outputs stay ignored.
