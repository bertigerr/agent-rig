# agent-rig

Drop-in guardrails, lifecycle hooks, skills, and a live TrueColor status line for CLI coding agents (**Antigravity**, **Claude Code**, **Codex**, **OpenCode**, **Pi**, **oh-my-pi**, **Hermes**).

Stock coding agents are fast, but they fly blind: they dump 2 MB logs and `package-lock.json` into context, ingest 10-minute videos without checking duration, happily read your `.env`, or run `git push --force` when autonomous mode is on.

`agent-rig` is a small, deterministic layer that enforces hygiene at the tool boundary—without bloating your prompts, running background daemons, or locking you into one harness.

![Status Line Preview](./assets/statusline.jpg)

```text
Gemini 4 Neon (Medium) │ …/projects/my-app main* │ auto-sandbox │ ██░░░░░░ 24% │ tok:42.0k↑/5.4k↓ │ KV:90%(38.0k) │ G-5H:92% G-W:81% _ C-5H:74% C-W:63% │ Setup CLI
```

---

## What It Enforces

| Layer | Concrete Behavior | Why It Matters |
| :--- | :--- | :--- |
| **Context Hygiene** | Blocks unbounded reads of text/log/lockfiles **> 100 KB** (both `read_file`/`Read` and unpiped `cat`/`bat` in shell). Allows bounded slices (`≤ 400` lines) and piped commands (`cat big.log \| rg ERROR`). | Stops silent context rot and wasted tokens; routes the agent to `rg`, line slices, or a short `python3`/`jq` script instead. |
| **Archive Gate** | Intercepts `.zip`, `.tar*`, `.rar`, `.7z` reads and returns compressed/uncompressed size + entry preview before anything is extracted. | Prevents blindly unpacking multi-GB archives or feeding binary garbage into context. |
| **Media & PDF Gate** | Passes normal screenshots (`≤ 5 MB`), blocks oversized images (`> 5 MB` with pixel dimensions), videos (`> 5 MB` or `> 60s` via `ffprobe`), audio (`> 10 MB` / `> 3m`), and PDFs (`> 2 MB` / `> 15 pages`). | Avoids 150k-token accidental video/PDF dumps while keeping zero friction on everyday UI screenshots. |
| **Secret & Blast-Radius Shield** | Forces explicit confirmation (`force_ask`/`ask`) on reading `.env`, `*.pem`, `*.key`, `id_rsa`, `credentials.json`, `.aws/credentials`, `.kube/config` (allows `.env.example`/`.sample`), and on destructive commands (`git push --force`, `git reset --hard`, `git clean -f`, `rm -rf` outside `/tmp`, `DROP TABLE`, `curl \| sh`). | Deterministic safety net at the tool boundary—doesn't rely on the model "remembering" not to leak keys or nuke a repo. |
| **Instant Syntax Check** | `PostToolUse` runs sub-50ms syntax validation on `.py`, `.json`, and `.sh` immediately after edits and feeds exact line errors back to the agent. | Catches typos and broken JSON in the same turn without heavy linter latency. |
| **Live Status Line & Alerts** | TrueColor status bar (model, reasoning effort, dir + git branch/dirty, permission mode, context bar, tokens, KV-cache hit rate, 5h/weekly quotas, session name) + `Stop` hook desktop/OSC-9 turn-finished notification. | See what the harness is actually doing at a glance; stop alt-tabbing during long runs. |
| **On-Demand Skills** | Portable `agentskills.io` workflows (`safe-commit`, `log-triage`) loaded only when relevant. | Reusable procedures with zero baseline context cost. |

---

## Harness Support

One source of truth (`rules/RULES.md`, `skills/`, `bin/`). No fake parity—here is what works natively today vs. via rules:

| Harness | Global Rules (symlink) | Skills (`SKILL.md`) | `PreToolUse` / `PostToolUse` / `Stop` Hooks | Live Status Line |
| :--- | :--- | :--- | :--- | :--- |
| **Antigravity CLI (`agy`)** | `~/.gemini/GEMINI.md` | `~/.gemini/config/skills/` | **Native** (`~/.gemini/config/hooks.json`) | **Native** (`settings.json`) |
| **Claude Code (`claude`)** | `~/.claude/CLAUDE.md` | `~/.claude/skills/` | **Native** (`~/.claude/settings.json`) | **Native** (`settings.json`) |
| **Codex CLI (`codex`)** | `~/.codex/AGENTS.md` | `~/.codex/skills/` | Rules only | Built-in TUI |
| **OpenCode (`opencode`)** | `~/.config/opencode/AGENTS.md` | `~/.agents/skills/` | Rules only | Built-in TUI |
| **Pi (`pi`)** | `~/.pi/agent/AGENTS.md` | `~/.pi/agent/skills/` | Rules only | Built-in TUI |
| **oh-my-pi (`omp`)** | `~/.omp/agent/AGENTS.md` | `~/.omp/agent/skills/` | Rules only | Built-in TUI |
| **Hermes (`hermes`)** | `~/.hermes/AGENTS.md` | `~/.hermes/skills/` | Rules only | Built-in TUI |

> **Dual-contract scripts:** The Python scripts in `bin/` auto-detect the stdin JSON schema—Antigravity (`toolCall` camelCase) and Claude Code (`tool_name`/`tool_input` snake_case)—so there is zero duplicated logic between the two harnesses.

---

## Repo Layout

```text
agent-rig/
├── bin/
│   ├── agent-file-guard.py     # PreToolUse: >100KB gate, secrets, destructive cmds, archives, media/PDF
│   ├── agent-syntax-check.py   # PostToolUse: fast syntax check for .py, .json, .sh
│   ├── agent-notify.py         # Stop: notify-send / OSC-9 + bell turn-completion alert
│   └── agent-statusline.py     # TrueColor status line (auto-wraps on narrow terminals)
├── rules/
│   └── RULES.md                # Harness-agnostic behavioral & context-economy rules
├── skills/
│   ├── safe-commit/SKILL.md    # Pre-commit secret scan, diff hygiene, fast check
│   └── log-triage/SKILL.md     # Script-first triage for large logs and archives
└── install.sh                  # Auto-detects harnesses, backs up configs, symlinks & merges JSON
```

---

## Quick Start

Requires Python 3 (stdlib only—no `pip install`). Optional: `ffprobe`, `pdfinfo`, `notify-send`.

```bash
git clone https://github.com/bertigerr/agent-rig.git
cd agent-rig
chmod +x install.sh

# Preview every planned symlink and JSON merge without changing anything
./install.sh --dry-run

# Apply to all harnesses detected on this machine
./install.sh

# Or target specific harnesses explicitly
./install.sh --agy --claude --codex --opencode --pi --omp --hermes
./install.sh --all
```

`install.sh` never clobbers existing setups:
- Non-symlink files and JSON configs are backed up to `*.bak.<timestamp>` before any change.
- JSON merges preserve existing keys and third-party hooks (such as `herdr` or custom preferences).
- Rules and skills are symlinked—edit once in `agent-rig/`, and every configured harness picks it up.

---

## Tuning Thresholds

All limits live as top-level constants in [`bin/agent-file-guard.py`](./bin/agent-file-guard.py):

- `MAX_TEXT_BYTES = 100 * 1024` (set to `50 * 1024` for stricter 200k-context conservation)
- `MAX_BOUNDED_LINES = 400`
- `MAX_IMAGE_BYTES = 5 * 1024 * 1024`
- `MAX_VIDEO_BYTES = 5 * 1024 * 1024`, `MAX_VIDEO_SECS = 60`
- `MAX_PDF_BYTES = 2 * 1024 * 1024`, `MAX_PDF_PAGES = 15`

---

## Design Philosophy

- **Deterministic boundaries over prompt begging.** If a guardrail can be enforced in 20 lines of Python before a tool runs, don't leave it solely to system-prompt compliance.
- **Minimal surface area.** No frameworks, no npm/pip dependencies, no background daemons—just readable stdlib Python scripts and Markdown you can audit in five minutes.
- **Zero-friction defaults.** Normal source files, screenshots, bounded line slices, and piped searches pass untouched; only genuinely wasteful or risky operations get gated.

---

## License

Apache-2.0 — see [LICENSE](./LICENSE).
