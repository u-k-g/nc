---
name: handoff
description: Write a handoff document for a fresh agent to continue this work. Use when the user asks for a handoff.
---

Write a handoff document summarizing the current conversation so a fresh agent can continue the work. Save it to the OS temporary directory (for example `$TMPDIR/handoff-<topic>.md`), not the workspace, and print the exact path.

Include a "suggested skills" section naming the skills the next agent should load (for example via `@skill-name` or its `skill` tool).

Do not duplicate content already captured in other artifacts (specs, plans, ADRs, issues, commits, diffs). Reference them by path or URL instead.

Redact any sensitive information such as API keys, passwords, or personally identifiable information.

If the user gave a focus for the next session, tailor the document to it.
