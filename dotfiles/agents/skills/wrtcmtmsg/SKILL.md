---
name: wrtcmtmsg
disable-model-invocation: true
description: Write a concise one-line VCS commit message subject from a diff or from current uncommitted changes. Use when the user asks for a commit message, commit subject, git commit title, change summary for committing, or invokes $wrtcmtmsg. If the user provides a diff, use that diff instead of inspecting the working tree; otherwise default to staged, unstaged, and untracked local changes.
---

# Write Commit Message

You are an expert at writing concise VCS commit messages. Write a single-line subject that captures the highest-level intent of the change. Only return the commit message to the user. Do not return anything else.

## Source

- If the user provides a diff, patch, or pasted change summary, use that as the source of truth.
- If the user does not provide a diff, inspect the current repository's uncommitted changes:
  - `git diff --cached`
  - `git diff`
  - `git status --short` for untracked files
  - Read untracked files only when needed to understand their purpose.
- Read files and try to understand the relevant codebase context when needed to produce a more relevant scope or description.
- If no changes can be found, return a short message that says there are no changes to summarize.

## Format

Return plain text in this format:

<scope>: <description>

The scope is the area of the codebase being changed, such as a module, component, package, directory, command, feature area, or subsystem. It is not a conventional-commit type like `feat`, `fix`, `refactor`, `chore`, `docs`, or `test` unless that is truly the name of the changed area.

## Style

Every rule below changes the subject. Apply them all.

- Capture the highest-level intent of the change. Prefer broad architectural or product impact over incidental mechanical edits, renamed symbols, generated files, formatting, or whichever patch hunk appears first.
- Start with an imperative verb: "add", "remove", "move". Not "adds", "adding", or "addition of".
- Keep the active voice. Write "the compiler validates queries", not "queries are validated".
- Use the codebase's own names. Write the real module, file, flag, or command name rather than a description of it, and drop the backticks. A subject that says "the sync worker" when the code says `SyncWorker` teaches the reader a second name.
- Give each thing one name. Do not cycle synonyms between the scope and the description to avoid repeating a word.
- Use the short everyday word. "use", not "utilize". "fix", not "remediate". A long word has to buy its length with precision.
- Cut every word that does no work. If the subject survives without a word, the word goes.
- Keep the articles where dropping them leaves two readings. "Remove backup file" reads two ways. "Remove the backup file" reads one.
- One thought per subject. If the change does two things, name the one the rest hangs off.
- Sentence case. No trailing punctuation.
- Do not include any backticks anywhere in the output, including inline-code wrappers or Markdown code fences.
- Do not include bullets, explanation, alternatives, quotes, or prefixes like `Commit message:`.
