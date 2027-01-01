---
name: full-stop
description: Own a task end-to-end until the PR is green and ready to merge, without merging. Trigger only when the user explicitly asks for "full stop".
---

# Full Stop

Own the work from implementation through a merge-ready PR, and **never merge it**.

If the user did not explicitly request "full stop", do not assume autonomy or mutate VCS.

## Permissions and guardrails

- Authorizes creating a task bookmark, committing, rebasing, and pushing with `jj`, opening or updating the PR with `file-pr`, running checks/repros, and watching CI with `babysit-pr`.
- **Never merge**, enable auto-merge, enter a merge queue, push directly to `main`/`dev`, or delegate merging.
- Disable auto-merge if enabled before starting and before every push.

## Steps

1. **Implement:** Start from `<base>@origin` (`jj f`, `jj new <base>@origin`) if not already on a task branch. Make the smallest change that solves the goal.
2. **Prove it:** Verify with real command output, a before/after repro, or repo checks. Delete temporary repro tests unless they clear the repo's testing bar.
3. **File the PR:** Rebase onto latest `<base>@origin` if needed, commit (`jj c -m`), push (`jj p -c @-` for a new PR or `jj ba` + `jj p` for an existing bookmark), and open a real non-draft PR via `file-pr`.
4. **Babysit to ready:** Use `babysit-pr` to fix real CI failures and review findings until the PR is open, current with base, mergeable, non-draft, required checks are green, and no review requests remain.
5. **Hand off:** Call `unwatch_pull_request` and report the PR link, head SHA, proof, review outcome, risks, and explicit confirmation that the PR is open and unmerged.

## Pushback on an open PR

If the user questions or disagrees with an open PR, mark it WIP before investigating: convert to draft (`gh pr ready --undo`), prefix the title with `WIP:`, and confirm auto-merge is off. Once resolved and pushed, remove `WIP:`, run `gh pr ready`, and re-verify with `babysit-pr`.

## Asking the user

Ask only when genuinely blocked. Stop watching first, use the `decisions` skill, and include the PR link, blocker, and a recommended option.
