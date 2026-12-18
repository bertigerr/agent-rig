#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DST="$HOME/.local/bin"
TS="$(date +%Y%m%d-%H%M%S)"
DRY_RUN=0

TARGETS=()
ALL_AGENTS=(agy claude codex opencode pi omp hermes)

usage() {
  cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Applies unified rules, skills, hooks, and statusline across AI coding agents.

Targets (default: auto-detect installed agents):
  --all         Configure all supported agents
  --agy         Antigravity CLI (~/.gemini/)
  --claude      Claude Code (~/.claude/)
  --codex       Codex CLI (~/.codex/)
  --opencode    OpenCode (~/.config/opencode/)
  --pi          Pi coding agent (~/.pi/agent/)
  --omp         oh-my-pi (~/.omp/agent/)
  --hermes      Hermes Agent (~/.hermes/)

Options:
  --dry-run     Show planned actions without modifying any files
  -h, --help    Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --all)      TARGETS=("${ALL_AGENTS[@]}") ;;
    --agy)      TARGETS+=(agy) ;;
    --claude)   TARGETS+=(claude) ;;
    --codex)    TARGETS+=(codex) ;;
    --opencode) TARGETS+=(opencode) ;;
    --pi)       TARGETS+=(pi) ;;
    --omp)      TARGETS+=(omp) ;;
    --hermes)   TARGETS+=(hermes) ;;
    --dry-run)  DRY_RUN=1 ;;
    -h|--help)  usage; exit 0 ;;
    *)          echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
  shift
done

detect_agents() {
  local found=()
  ([[ -d "$HOME/.gemini" ]] || command -v agy >/dev/null 2>&1)           && found+=(agy)
  ([[ -d "$HOME/.claude" ]] || command -v claude >/dev/null 2>&1)        && found+=(claude)
  ([[ -d "$HOME/.codex" ]] || command -v codex >/dev/null 2>&1)          && found+=(codex)
  ([[ -d "$HOME/.config/opencode" ]] || command -v opencode >/dev/null 2>&1) && found+=(opencode)
  ([[ -d "$HOME/.pi" ]] || command -v pi >/dev/null 2>&1)                && found+=(pi)
  ([[ -d "$HOME/.omp" ]] || command -v omp >/dev/null 2>&1)              && found+=(omp)
  ([[ -d "$HOME/.hermes" ]] || command -v hermes >/dev/null 2>&1)        && found+=(hermes)
  echo "${found[*]}"
}

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  read -r -a TARGETS <<< "$(detect_agents)"
  if [[ ${#TARGETS[@]} -eq 0 ]]; then
    echo "No supported agents detected. Pass --all or explicit flags (e.g. --agy --claude)."
    exit 0
  fi
fi

log() {
  if [[ $DRY_RUN -eq 1 ]]; then
    printf '[dry-run] %s\n' "$*"
  else
    printf '==> %s\n' "$*"
  fi
}

link_file() {
  local src="$1" dst="$2"
  if [[ -L "$dst" && "$(readlink -f "$dst" 2>/dev/null || true)" == "$(readlink -f "$src")" ]]; then
    log "ok (symlink): $dst -> $src"
    return
  fi
  if [[ $DRY_RUN -eq 1 ]]; then
    [[ -e "$dst" && ! -L "$dst" ]] && log "backup: $dst -> ${dst}.bak.${TS}"
    log "symlink: $dst -> $src"
    return
  fi
  mkdir -p "$(dirname "$dst")"
  if [[ -e "$dst" && ! -L "$dst" ]]; then
    mv "$dst" "${dst}.bak.${TS}"
    log "backup: ${dst}.bak.${TS}"
  fi
  ln -sfn "$src" "$dst"
  log "symlink: $dst -> $src"
}

link_skills() {
  local dst_dir="$1"
  for skill_dir in "$ROOT"/skills/*; do
    [[ -d "$skill_dir" ]] || continue
    local name
    name="$(basename "$skill_dir")"
    link_file "$skill_dir" "$dst_dir/$name"
  done
}

install_bin() {
  log "Installing universal scripts to $BIN_DST"
  for f in "$ROOT"/bin/*.py; do
    [[ -f "$f" ]] || continue
    [[ $DRY_RUN -eq 0 ]] && chmod +x "$f" 2>/dev/null || true
    link_file "$f" "$BIN_DST/$(basename "$f")"
  done
}

merge_json() {
  local target="$1" mode="$2"
  if [[ $DRY_RUN -eq 1 ]]; then
    log "merge JSON ($mode): $target"
    return
  fi
  mkdir -p "$(dirname "$target")"
  if [[ -f "$target" ]]; then
    cp "$target" "${target}.bak.${TS}"
  fi
  python3 - "$target" "$mode" "$BIN_DST" <<'PY'
import json, os, sys

target, mode, bin_dst = sys.argv[1], sys.argv[2], sys.argv[3]
data = {}
if os.path.isfile(target):
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except Exception:
        data = {}

guard = f"python3 {bin_dst}/agent-file-guard.py"
syntax = f"python3 {bin_dst}/agent-syntax-check.py"
notify = f"python3 {bin_dst}/agent-notify.py"
status = f"python3 {bin_dst}/agent-statusline.py"

if mode == "agy_hooks":
    data["file-size-guard"] = {
        "PreToolUse": [{
            "matcher": "read_file|view_file|run_command",
            "hooks": [{"type": "command", "command": guard, "timeout": 5}],
        }]
    }
    data["syntax-check"] = {
        "PostToolUse": [{
            "matcher": "write_file|edit_file",
            "hooks": [{"type": "command", "command": syntax, "timeout": 5}],
        }]
    }
    data["turn-notify"] = {
        "Stop": [{"type": "command", "command": notify, "timeout": 5}]
    }

elif mode == "agy_settings":
    data["statusLine"] = {
        "type": "command",
        "command": status,
        "enabled": True,
        "stack_with_default": False,
    }

elif mode == "claude_settings":
    data["statusLine"] = {
        "type": "command",
        "command": status,
    }
    hooks = data.setdefault("hooks", {})

    def upsert_hook(event, matcher, cmd):
        entries = hooks.setdefault(event, [])
        for entry in entries:
            for h in entry.get("hooks", []):
                if h.get("command") == cmd:
                    return
        obj = {"hooks": [{"type": "command", "command": cmd, "timeout": 5}]}
        if matcher is not None:
            obj["matcher"] = matcher
        entries.append(obj)

    upsert_hook("PreToolUse", "Read|Bash", guard)
    upsert_hook("PostToolUse", "Edit|Write", syntax)
    upsert_hook("Stop", None, notify)

with open(target, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
  log "merged JSON ($mode): $target"
}

echo "Targets: ${TARGETS[*]}"
install_bin

for agent in "${TARGETS[@]}"; do
  echo ""
  echo "--- Configuring: $agent ---"
  case "$agent" in
    agy)
      link_file "$ROOT/rules/RULES.md" "$HOME/.gemini/GEMINI.md"
      link_skills "$HOME/.gemini/config/skills"
      merge_json "$HOME/.gemini/config/hooks.json" agy_hooks
      merge_json "$HOME/.gemini/antigravity-cli/settings.json" agy_settings
      ;;
    claude)
      link_file "$ROOT/rules/RULES.md" "$HOME/.claude/CLAUDE.md"
      link_skills "$HOME/.claude/skills"
      merge_json "$HOME/.claude/settings.json" claude_settings
      ;;
    codex)
      link_file "$ROOT/rules/RULES.md" "$HOME/.codex/AGENTS.md"
      link_skills "$HOME/.codex/skills"
      ;;
    opencode)
      link_file "$ROOT/rules/RULES.md" "$HOME/.config/opencode/AGENTS.md"
      link_skills "$HOME/.agents/skills"
      ;;
    pi)
      link_file "$ROOT/rules/RULES.md" "$HOME/.pi/agent/AGENTS.md"
      link_skills "$HOME/.pi/agent/skills"
      ;;
    omp)
      link_file "$ROOT/rules/RULES.md" "$HOME/.omp/agent/AGENTS.md"
      link_skills "$HOME/.omp/agent/skills"
      ;;
    hermes)
      link_file "$ROOT/rules/RULES.md" "$HOME/.hermes/AGENTS.md"
      link_skills "$HOME/.hermes/skills"
      ;;
  esac
done

echo ""
echo "Done."
