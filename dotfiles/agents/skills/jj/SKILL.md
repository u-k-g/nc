---
name: jj
description: Run Jujutsu (jj) workflows for fetching, branching, rebasing, resolving conflicts, committing, bookmarking, pushing, recovery, and reading diffs cleanly. Use when doing VCS work in a jj repo.
---

# jj

## Hard rules

- Never use `git` branches (`git switch`, `git checkout`, `git commit`). Always use `jj`.
- Never run mutating `jj` commands unless the user explicitly asks.
- Never squash (`jj sq`) unless explicitly asked (except folding a conflict fix into its conflicted rebased commit). Keep separate commits per logical change.
- Never move commits across PR branches without asking first.
- Verify the checkout directory (`pwd`) before mutating when multiple clones exist (e.g. `vigil`, `vigilthree`, `vigilfour`).
- Always pass `-m "<msg>"` to `jj c` / `jj desc`. Bare `jj c` opens `hx` and fails in headless shells.
- Prefer the user's aliases (`jj f`, `jj c -m`, `jj ba`, `jj p`, `jj p -c @-`) over verbose `jj git ...` equivalents.

## Reading status, logs, and diffs

Default `jj diff` runs difftastic and can flood context with ANSI escapes. Always pass `--color=never --no-pager`:

- Diff: `jj gd --color=never --no-pager` (alias for `jj diff --git`)
- Status: `jj st --color=never`
- Log: `jj l --color=never --no-pager`
- Bookmarks: `jj bookmark list --color=never` (check exact names before moving or pushing)
- Files: `jj ls`

Note: a `*` on a bookmark (like `main*`) can mean a stale tracked remote (such as `rad`), not just unpushed commits. Check `jj bookmark list` and `jj git remote list` before assuming it is unpushed.

## Common workflows

### Start fresh work off a base branch

1. `jj f`
2. `jj new dev@origin` or `jj new main@origin` (match the repo's base branch)

### Finish a change: `jj c -m` vs `jj desc -m`

- `jj c -m "<msg>"` finalizes `@` and opens a clean empty child so the checkout is not left dirty. Use this when finishing work.
- `jj desc -m "<msg>"` only edits `@`'s message and leaves `@` active. Only use this when updating a message without opening a new empty commit.

### Bookmarks and pushing

If the user did not say whether to advance `main`, advance an existing bookmark, or create a new bookmark, **ask before pushing**. Do not create a new bookmark when changes belong on an existing PR branch.

Assuming `jj c -m "<msg>"` already ran (finished commit is `@-`):

- **Working right off `main`:** `jj ba main` (or `jj ba`), then `jj p`.
- **Updating an existing PR/feature bookmark:** `jj ba` (or `jj ba <bookmark>` / `jj b s <bookmark> -r @-`), then `jj p`. If you have not run `jj c` yet: `jj b s <bookmark> -r @`, then `jj c -m "<msg>"`, then `jj p`.
- **New PR off `dev`/`main` (auto-named bookmark):** `jj p -c @-` creates `ukg/change-<short-change-id>` on `@-` and pushes it.
- **New explicitly named bookmark:** `jj b c <name> -r @-` (or `jj b s <name> -r @-`), then `jj p --bookmark <name>` (add `--allow-new` if jj requires it).
- **Delete a bookmark locally and remotely:** `jj bookmark delete <name>`, then `jj p --deleted`.
- **Rewritten bookmarks:** do not pass `--force-with-lease` (unsupported). Plain `jj p` / `jj p --bookmark <name>` handles rewritten bookmarks.
- **PR creation:** `jj` checkouts are detached HEAD in Git, so pass the bookmark explicitly with `gh pr create --base <base> --head <bookmark>`.

### Merge base into a bookmark and resolve conflicts

1. `jj f`
2. `jj new <bookmark>@origin <base>@origin` (e.g. `dev@origin`; for fork/upstream sync use `<bookmark>@origin <branch>@upstream` and prefer upstream's implementation when both sides solved the same thing)
3. Check `jj resolve --list` and resolve conflicts (`jj resolve-ast` uses `mergiraf`, or edit files directly; markers use `snapshot` style)
4. `jj b s <bookmark> -r @`
5. `jj c -m "<simple msg>"`
6. `jj p`

### Rebase / catch up onto moved base

1. `jj f`
2. `jj rebase -b <bookmark> -d dev@origin` (or `-s <rev>` / `-r <rev>` for partial stacks)
3. If conflicts appear across a stack, resolve at the earliest conflicted commit (`jj new <first-conflict>`), fix, `jj sq` the resolution into that commit, and `jj a` any duplicate empty commits. Verify `jj resolve --list` is empty.
4. If `jj rebase -b` explodes across many historical merge commits, linearize the net diff onto the target instead.
5. Check whether upstream changes broke downstream assumptions on the branch, then push (`jj p`).

### Remote host rebuild (e.g. `manara`)

Push first from the local machine (`jj c -m`, `jj ba main`, `jj p`), then on the remote host run `jj f; jj new main@origin` before rebuilding. Never deploy unpushed local edits.

### Recovery and temporary checkouts

- Undo last op: `jj u`
- Revert a multi-step rewrite: `jj op log`, then `jj op restore <opid>`
- Recover a collapsed/squashed commit: `jj evolog -r <change>`, then `jj restore --from <old-rev>`
- Discard file edits: `jj restore <path>`
- Build/inspect an old commit without disturbing `@`: `jj workspace add /tmp/<name> --revision <rev>` (clean up with `jj workspace forget <name>`)

## Aliases configured in nc

`jj f` (`git fetch --all-remotes`), `jj p` (`git push`), `jj c` (`commit`), `jj ba` (`bookmark advance`), `jj gd` (`diff --git`), `jj sq` (`squash`), `jj a` (`abandon`), `jj u` (`undo`), `jj l` (`log`), `jj la` (`log -r ::`), `jj ls` (`file list`), `jj resolve-ast` (`resolve --tool mergiraf`).
