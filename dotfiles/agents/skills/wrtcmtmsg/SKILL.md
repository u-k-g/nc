---
name: wrtcmtmsg
description: Write a one-line commit message subject. Use when asked for a commit message, commit subject, or $wrtcmtmsg.
---

# Write Commit Message

Return a single plain-text line in `<scope>: <description>` format, and nothing else.

## Source

- Use the provided diff or summary if the user gave one.
- Otherwise inspect local changes with `jj gd --color=never --no-pager` and `jj st --color=never`.
- If there are no changes, say so in one short line.

## Rules

- `<scope>` is the changed area (module, package, directory, subsystem), not a conventional-commit type like `feat` or `fix` unless that is the area name.
- Capture the highest-level intent, not mechanical edits or formatting.
- Imperative verb, active voice, sentence case, no trailing period.
- Use the codebase's real names without backticks. One thought per subject.
- Output plain text only: no backticks, code fences, bullets, quotes, or prefixes.

BAD

> ❌ fix: update `SyncWorker` and refactor helper methods for better reliability

GOOD

> ✅ sync: retry failed SyncWorker uploads with exponential backoff
