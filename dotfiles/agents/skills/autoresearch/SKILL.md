---
name: autoresearch
description: Run an autonomous measure-change-measure optimization loop against a locked metric until a target or budget is hit. Use for benchmark tuning, eval hill-climbing, or iterative performance work.
---

# Autoresearch

Iterate on one target against one locked, objective metric. Keep changes that move the metric and pass correctness checks; revert everything else.

## Lock the contract before looping

Define and confirm these four items before editing anything:

1. **Mutable scope:** the exact files or functions you may edit.
2. **Immutable metric:** one command that outputs a single scalar number (latency, accuracy, size, throughput) and whether higher or lower wins. Never edit the eval harness or relax assertions to game the score.
3. **Correctness gate:** the tests or typechecks that must stay green for a change to count.
4. **Budget:** max iterations, wall-clock cap, or target score that ends the loop.

## Loop

1. **Baseline:** run the correctness gate and metric command on the unmodified code. Record the baseline number.
2. **Hypothesize:** pick one specific change based on profiling, error analysis, or prior results. Avoid blind random edits.
3. **Apply:** make the smallest edit that tests that single hypothesis.
4. **Measure:** run the correctness gate, then the metric command (repeat noisy benchmarks enough to separate signal from jitter).
5. **Keep or revert:**
   - **Improved and green:** keep the edit, log the delta and what changed (keep a short log in `/tmp/autoresearch-<topic>.tsv` or in notes), and set the new baseline.
   - **Flat, regressed, or failed gate:** revert immediately (`jj restore <files>`) and log the failed hypothesis so you do not retry it.
6. **Stop:** end when you hit the target, exhaust the budget, or see diminishing returns across 3 consecutive attempts.

## VCS guardrails

- Use `jj`, never `git`.
- Never push, rebase, or touch unrelated files.
- Keep failed attempts out of the working copy; leave only verified improvements when done.

## Report

Lead with baseline vs final metric (absolute and percentage delta), then list kept changes, rejected hypotheses that taught something useful, and the exact command used to measure.
