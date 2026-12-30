---
name: babysit-pr
description: Monitor a PR through CI and reviews, fixing real findings until ready to merge. Use when asked to monitor, watch, or babysit a PR.
---

# Babysit PR

Watch an open PR until checks are green, real findings are fixed, and the branch is current with its base. Never merge unless explicitly asked.

## Waiting

- Never write a polling or sleep loop.
- Handle current checks and comments first, then call `watch_pull_request` and end your turn.
- If a wake needs no action, end your turn silently. Never post "still waiting".
- Call `unwatch_pull_request` before handing off, blocking, or asking a question.
- If `gh` hits a GraphQL rate limit, fall back to REST via `gh api repos/<owner>/<repo>/pulls/<n>` and `check-runs`.

## Checks and reviews

- Act only on checks and comments newer than the latest push.
- Verify every CI failure or reviewer/bot finding against the actual code before editing. Separate real bugs from flakes or false positives.
- Keep the PR small. Fix real bugs, prove each fix before pushing with `jj`, and keep a permanent test only if it clears the repo's testing bar.
- Do not chase nits or bloat the diff. If fixes start growing the PR meaningfully, unwatch and check with the user.
- Do not post PR comments unless serving the user's request or dismissing a blocking review thread with a short factual reason.

## Base drift and handoff

- Run `jj f` and check `<base>@origin` before declaring the PR ready. If the branch is behind, dirty, or base commits touched files in the PR, run `modernize`.
- If another PR makes this one obsolete, unwatch, report evidence, and ask if you should close.
- Once open, current with base, mergeable, non-draft, and all required checks and reviews are green, call `unwatch_pull_request` and report the PR link, head SHA, checks/reviews state, and proof.
