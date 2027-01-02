---
name: jj
description: Run Jujutsu (jj) VCS workflows. Use when doing any VCS work in a jj repo.
---

# jj

## Rules

- Always use `jj`, never `git` branches or commits.
- Never run mutating `jj` commands unless asked.
- Never squash (`jj sq`) or move commits across PR branches unless asked.
- Always pass `-m "<msg>"` to `jj c` and `jj desc`.
- Use aliases (`jj f`, `jj c -m`, `jj ba`, `jj p`, `jj p -c @-`, `jj gd`, `jj st`, `jj l`, `jj ls`, `jj u`, `jj a`).

## Read

- Diff: `jj gd --color=never --no-pager`
- Status: `jj st --color=never`
- Log: `jj l --color=never --no-pager`
- Bookmarks: `jj bookmark list --color=never`
- Files: `jj ls`

## Workflows

### Start work
`jj f`, then `jj new <main branch>@origin`.

### Commit and push
Finish work with `jj c -m "<msg>"`, which sets the message and opens a clean empty `@`. Do not use `jj desc -m` to finish work (it leaves the working copy dirty); reserve `jj desc` only for rewording an existing commit.

If the user did not specify which bookmark to update or create, **ask before pushing**. Do not create a new bookmark when working on an existing PR branch.

- Advance `main`: `jj ba main`, then `jj p`
- Advance existing PR bookmark: `jj ba` (or `jj b s <bookmark> -r @-`), then `jj p`
- New auto-named PR bookmark: `jj p -c @-`
- New named bookmark: `jj b c <name> -r @-`, then `jj p --bookmark <name>`
- Delete bookmark locally and remotely: `jj bookmark delete <name>`, then `jj p --deleted`
- Rewritten bookmarks: plain `jj p` (no `--force-with-lease`)
- Open PR: `gh pr create --base <base> --head <bookmark>`

### Catch up onto moved base
1. `jj f`
2. `jj rebase -b <bookmark> -d <base>@origin` (e.g. `dev@origin` or `main@origin`; use `-s`/`-r` for partial stacks)
3. For stack conflicts, resolve at the earliest conflicted commit (`jj new <rev>`), `jj sq` the fix into it, and `jj a` any duplicate empty commits
4. Verify `jj resolve --list` is empty and downstream code still fits the updated base, then `jj p`

### Recovery and temp checkouts
- Undo last op: `jj u`
- Revert multi-step rewrite: `jj op log`, then `jj op restore <opid>`
- Recover squashed commit: `jj evolog -r <change>`, then `jj restore --from <rev>`
- Discard file edits: `jj restore <path>`
- Temp checkout of old rev: `jj workspace add /tmp/<name> --revision <rev>` (`jj workspace forget <name>` when done)
