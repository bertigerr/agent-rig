---
name: log-triage
description: >-
  Context-economical workflow for analyzing large log files, crash dumps, JSONL traces,
  or archived logs without flooding the context window. Use when investigating errors,
  latency spikes, or incidents in large logs.
---

# Log Triage Workflow

Never read large log files (>100 KB) sequentially into context. Use a script-first triage loop:

1. **Probe metadata first:**
   - Check size and line count: `ls -lh <file>` and `wc -l <file>`.
   - If archived (`.zip`, `.tar*`, `.gz`, `.rar`, `.7z`), inspect listing and uncompressed size first (`unzip -l`, `tar -tvf`, `gzip -l`, `7z l`) and stream directly (`zcat`, `python3` `gzip`/`zipfile`/`tarfile`) instead of extracting huge files to disk.
2. **Sample structure:** Inspect 5–10 lines (`head -n 10` / `tail -n 10`) to identify timestamp format, severity field, and structure (plain text vs JSONL).
3. **Aggregate with a short script (`python3` / `jq` / `rg`):**
   - Count entries by severity (`ERROR`, `WARN`, `FATAL`, HTTP 5xx).
   - Deduplicate and rank top error signatures (normalize UUIDs, numbers, timestamps before grouping) with first-seen, last-seen, and occurrence count.
   - Identify timeline spikes (errors per minute/hour).
4. **Zoom into root cause:** Only after ranking signatures, extract bounded context windows (`rg -n -C 5` or `StartLine`/`EndLine`) around the first occurrence and peak spike of the top failure.
5. **Report concisely:** Lead with top root-cause candidates, exact counts, time window, and 1–2 representative stack traces/lines.
