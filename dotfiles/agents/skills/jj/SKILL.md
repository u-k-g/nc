---
name: jj
description: Run Jujutsu (jj) workflows for fetching, branching, rebasing, resolving conflicts, committing, bookmarking, pushing, and reading diffs cleanly. Use when doing VCS work in a jj repo.
---

# jj

Never run mutating `jj` commands unless the user explicitly asks.

## Reading status, logs, and diffs

Default `jj diff` runs difftastic with `--color always`, which floods context with ANSI escapes. Always use git diff without color:

- Diff: `jj gd --color=never --no-pager` (alias for `jj diff --git`)
- Status: `jj st --color=never`
- Log: `jj l --color=never --no-pager`
- Files: `jj ls`

## Common workflows

### Start work off a base branch

1. `jj f` (fetches all remotes)
2. `jj new dev@origin` or `jj new main@origin` (match the repo's base branch)

### Commit vs describe

- `jj c -m "<msg>"` sets the message on `@` and starts a new empty working-copy commit so the checkout is clean.
- `jj desc -m "<msg>"` only edits the message on `@` and leaves `@` as the active commit. Use this when updating a message without creating a new commit, not when finishing a change that should leave a clean checkout.

### Bookmarks and pushing

Pick the case that matches what the user asked for (assuming you already ran `jj c -m "<msg>"`, so the finished commit is `@-`):

- **Working right off `main` (or advancing a known branch):** `jj ba main` (or `jj ba` to advance the closest bookmark to `@-`), then `jj p`.
- **Updating an existing feature/PR bookmark:** `jj ba <bookmark>` (or `jj b s <bookmark> -r @-`), then `jj p`. If you have not run `jj c` yet, run `jj b s <bookmark> -r @`, then `jj c -m "<msg>"`, then `jj p`.
- **New branch / PR with an auto-named bookmark:** `jj p -c @-` creates `ukg/change-<short-change-id>` on `@-` and pushes it in one command.
- **New branch with an explicit name:** `jj b c <name> -r @-` (or `jj b s <name> -r @-`), then `jj p`.

### Merge base into a bookmark and resolve conflicts

1. `jj f`
2. `jj new <bookmark>@origin <base>@origin` (for example `dev@origin`)
3. Resolve conflicts (`jj resolve-ast` uses `mergiraf`, or edit files directly; conflict markers use `snapshot` style)
4. `jj b s <bookmark> -r @`
5. `jj c -m "<simple msg>"`
6. `jj p`

### Rebase onto another branch

`jj rebase -b <source>@origin -d <target>@origin` (or `@upstream`).

## Useful aliases configured in nc

- `jj f` = `jj git fetch --all-remotes`
- `jj p` = `jj git push`
- `jj c` = `jj commit`
- `jj ba` = `jj bookmark advance`
- `jj gd` = `jj diff --git`
- `jj sq` = `jj squash`
- `jj a` = `jj abandon`
- `jj u` = `jj undo`
- `jj resolve-ast` = `jj resolve --tool mergiraf`
