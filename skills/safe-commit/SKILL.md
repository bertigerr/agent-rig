---
name: safe-commit
description: >-
  Pre-commit safety and quality workflow. Use when the user asks to commit changes,
  prepare a commit, or review staged/unstaged git diffs before committing.
---

# Safe Commit Workflow

Follow this checklist before creating any git commit:

1. **Inspect scope:** Run `git status --short` and `git diff --stat` (plus `git diff --cached --stat` if staged).
2. **Secret & hygiene scan:** Check added lines (`git diff` / `git diff --cached`) for:
   - API keys, tokens, private keys, `.env` values, hardcoded passwords;
   - Leftover debug prints (`console.log`, `print("DEBUG`, `pdb.set_trace`), commented-out blocks, or unintended files.
   - If secrets or unintended files are found, stop and flag them before staging/committing.
3. **Quick verification:** Run the fastest authoritative check available in the repo (e.g. targeted unit tests, typecheck, or linter on changed files). Skip only if no test/check suite exists or the user explicitly skipped it.
4. **Stage cleanly:** Stage only files relevant to the task (avoid blind `git add -A` when unrelated untracked/modified files exist).
5. **Commit message:** Match the repository's recent commit style (`git log -n 5 --oneline`). Write a concise subject explaining *why* / *what*, not a list of filenames.
6. **Never push automatically** unless the user explicitly asked to push.
