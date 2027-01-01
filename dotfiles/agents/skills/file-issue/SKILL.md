---
name: file-issue
description: File a concise issue. Use when the user asks to file, open, or create an issue.
---

# File Issue

Search existing issues (open and closed) first. If one already covers the
problem, say so and offer to comment or reopen it instead of filing a duplicate.

Follow the repository's conventions. Check for issue templates or forms in
`.github/ISSUE_TEMPLATE` and use them when present, filling in the sections they
ask for. Check `CONTRIBUTING.md` and other repo docs too for issue instructions.
Otherwise look at recently filed issues for the format, title style, and labels
the repo uses. Include the labels that fit.

Write a concise, human-readable title that explains the problem:

BAD

> ❌ perf(server): per-frame deflate negotiation missing on upgraded sockets

GOOD

> ✅ WebSocket frames are not compressed, burning 70%+ more bandwidth

Open the description with a simple explanation of the problem based on the
user's original prompt. Include a concrete reproduction or example when you have
one, plus the relevant version, platform, or error output. Do not lead with an
implementation inventory or a proposed fix unless the repo's template asks for
one:

BAD

> ❌ Removed implicit workspace carry-over from every "new thread" entry point.
> Deleted buildContextualThreadOptions and the v1 sidebar's seed-context machinery.

GOOD

> ✅ My "new worktree" default was ignored when starting new threads on existing
> worktrees. Expected my preferences to apply.

Attach logs, screenshots, or command output only when they help and do not
contain secrets or private details. Before submission, check the title,
description, quotes, and attachments for secrets and private details.

Open the issue, don't leave it as a draft. If `gh issue create` fails because of
a rate limit, open it through the REST API with
`gh api repos/<owner>/<repo>/issues -f title=... -F body=@<file> -f labels=...`.

End the description with the model name that wrote it in small footer HTML, for
example `<sub><sup>made with <model>.</sup></sub>`. Include subagent models that
wrote part of the issue. Do not omit or replace a known model name because it
is unfamiliar.
