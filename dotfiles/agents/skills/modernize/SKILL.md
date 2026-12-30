---
name: modernize
description: Update a stale PR or bookmark onto a moved base branch. Use when asked to rebase a PR or "modernize".
---

# Modernize

Modernize the idea, not just the branch. A clean rebase does not prove the PR still belongs.

## Guardrails

- Use the `jj` skill for all VCS commands.
- If the active checkout has unrelated edits, use a temporary workspace (`jj workspace add /tmp/<name> --revision <bookmark>@origin` and `jj workspace forget <name>` when done).
- Authorizes rebasing and pushing the PR bookmark with `jj p`. Never merge, close, retarget, or post unasked PR comments.

## Check intent and drift

1. Run `jj f` and read the PR's goal, reviews, and full diff against `<base>@origin`.
2. Inspect commits merged into `<base>@origin` since divergence for conceptual conflicts:
   - Was the problem already solved or replaced?
   - Did APIs, types, schemas, protocols, or ownership boundaries change?
   - Was the touched code deleted, moved, or simplified?
   - Would landing this restore old behavior or create two ways to do the same thing?

## Choose a disposition before pushing

- **MODERNIZE:** Goal and shape still fit. Run `jj rebase -b <bookmark> -d <base>@origin`, resolve conflicts preserving intent and newer invariants (reassess if a conflict reveals an architecture clash), inspect `jj gd --color=never --no-pager`, run focused checks, and push with `jj p`.
- **REWORK:** Goal still holds, but a mechanical rebase keeps the wrong design. Explain the smallest rewrite and stop before pushing unless rework was asked.
- **CLOSE:** Superseded, obsolete, or not worth the cost. Cite concrete evidence and stop. Do not rebase or close without permission.

## Report

Lead with `MODERNIZE`, `REWORK`, or `CLOSE` and the reason. Include clickable PR link, meaningful base-branch changes or conceptual conflicts, rebase/push and check results, and any remaining decision or unverified gaps.
