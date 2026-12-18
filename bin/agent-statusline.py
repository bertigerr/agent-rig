#!/usr/bin/env python3
"""Universal extended TrueColor statusline for Antigravity CLI (agy) and Claude Code (claude)."""

import json
import os
import re
import subprocess
import sys


def rgb(r, g, b):
    return f"\033[38;2;{r};{g};{b}m"


RST = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

C_MODEL = rgb(96, 165, 250)      # Синий
C_EFFORT = rgb(196, 181, 253)    # Лавандовый
C_DIR = rgb(243, 244, 246)       # Белый
C_GIT = rgb(56, 189, 248)        # Голубой
C_PERM = rgb(255, 214, 10)       # Жёлтый сигнальный
C_TOK = rgb(156, 163, 175)       # Серый
C_CACHE = rgb(45, 212, 191)      # Бирюза
C_SEP = rgb(107, 114, 128)       # Разделитель

GRN = rgb(74, 222, 128)
YEL = rgb(250, 204, 21)
RED = rgb(248, 113, 113)


def fmt_num(n):
    if n is None:
        return "0"
    n = float(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(int(n))


def pct_color(pct, invert=False):
    if invert:
        if pct <= 15:
            return RED
        if pct <= 40:
            return YEL
        return GRN
    if pct >= 80:
        return RED
    if pct >= 60:
        return YEL
    return GRN


def extract_quota_pct(quota_obj, group_patterns, window_patterns):
    if not isinstance(quota_obj, dict):
        return None
    candidates = []
    for k, v in quota_obj.items():
        kl = k.lower()
        if isinstance(v, dict):
            if any(f in v for f in ("remaining_fraction", "remainingFraction", "remaining_percentage", "remaining", "used_percentage", "utilization")):
                candidates.append((kl, v))
            else:
                for sk, sv in v.items():
                    if isinstance(sv, dict):
                        candidates.append((f"{kl}-{sk.lower()}", sv))

    for key, bucket in candidates:
        if any(g in key for g in group_patterns) and any(w in key for w in window_patterns):
            if bucket.get("remaining_fraction") is not None:
                return round(float(bucket["remaining_fraction"]) * 100)
            if bucket.get("remainingFraction") is not None:
                return round(float(bucket["remainingFraction"]) * 100)
            if bucket.get("remaining_percentage") is not None:
                return round(float(bucket["remaining_percentage"]))
            if bucket.get("remaining") is not None:
                val = float(bucket["remaining"])
                return round(val * 100 if val <= 1.0 else val)
            if bucket.get("used_percentage") is not None:
                return round(max(0.0, 100.0 - float(bucket["used_percentage"])))
            if bucket.get("utilization") is not None:
                val = float(bucket["utilization"])
                return round(max(0.0, 100.0 - (val * 100 if val <= 1.0 else val)))
    return None


def fmt_quota(label, pct):
    if pct is None:
        return f"{DIM}{label}:—{RST}"
    return f"{DIM}{label}:{RST}{pct_color(pct, invert=True)}{pct}%{RST}"


def fmt_dir(path):
    if not path:
        return ""
    home = os.path.expanduser("~")
    if path == home:
        return "~"
    if path.startswith(home + "/"):
        path = "~/" + path[len(home) + 1:]
    parts = [p for p in path.split("/") if p]
    if len(parts) > 2:
        return "…/" + "/".join(parts[-2:])
    return path


def git_fallback(cwd):
    if not cwd or not os.path.isdir(cwd):
        return "", False
    try:
        br = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=0.5,
        )
        if br.returncode != 0:
            return "", False
        branch = br.stdout.strip()
        st = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=0.5,
        )
        return branch, bool(st.stdout.strip())
    except Exception:
        return "", False


def strip_ansi(s):
    return re.sub(r"\033\[[0-9;]*m", "", s)


def main():
    raw = sys.stdin.read()
    if os.environ.get("AGENT_STATUSLINE_DEBUG") == "1" or os.environ.get("AGY_STATUSLINE_DEBUG") == "1":
        try:
            with open("/tmp/agent-statusline-debug.json", "w", encoding="utf-8") as f:
                f.write(raw)
        except OSError:
            pass

    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        data = {}

    model_obj = data.get("model") or {}
    if isinstance(model_obj, str):
        model_name, effort = model_obj, ""
    else:
        model_name = model_obj.get("display_name") or model_obj.get("name") or model_obj.get("id") or "agent"
        effort = (
            model_obj.get("effort")
            or model_obj.get("thinking_level")
            or model_obj.get("reasoning_effort")
            or data.get("thinking_level")
            or data.get("reasoning_effort")
            or ""
        )

    m = re.match(r"^(.*?)\s*\((Low|Medium|High|Extra|xhigh|Minimal|None)\)\s*$", str(model_name), re.IGNORECASE)
    if m:
        model_name = m.group(1).strip()
        if not effort:
            effort = m.group(2)

    perm_mode = (
        data.get("permission_mode")
        or (data.get("permissions") or {}).get("mode")
        or data.get("mode")
        or data.get("approval_mode")
        or ""
    )
    if not perm_mode and isinstance(data.get("sandbox"), dict):
        perm_mode = "sandbox" if data["sandbox"].get("enabled") else "unsandboxed"
    if not perm_mode:
        perm_mode = "default"

    ctx = data.get("context_window") or {}
    used_pct = ctx.get("used_percentage")
    ctx_size = ctx.get("context_window_size")
    tot_in = ctx.get("total_input_tokens")
    tot_out = ctx.get("total_output_tokens")
    cur = ctx.get("current_usage") or {}

    if used_pct is None and ctx_size and (tot_in is not None):
        used_pct = (float(tot_in) / float(ctx_size)) * 100.0
    used_pct_i = round(float(used_pct)) if used_pct is not None else 0

    filled = max(0, min(8, round(used_pct_i / 12.5)))
    bar = "█" * filled + "░" * (8 - filled)
    c_ctx = pct_color(used_pct_i, invert=False)

    in_tok = tot_in if tot_in is not None else cur.get("input_tokens")
    out_tok = tot_out if tot_out is not None else cur.get("output_tokens")
    tok_str = f"{fmt_num(in_tok or 0)}↑/{fmt_num(out_tok or 0)}↓" if (in_tok is not None or out_tok is not None) else "—"

    cache_read = (
        cur.get("cache_read_input_tokens")
        or cur.get("cached_tokens")
        or ctx.get("cache_read_input_tokens")
        or ctx.get("cached_input_tokens")
        or ctx.get("cached_tokens")
    )
    cache_create = cur.get("cache_creation_input_tokens") or ctx.get("cache_creation_input_tokens")
    cur_in = cur.get("input_tokens") or in_tok or 0
    if cache_read is not None:
        denom = float(cache_read) + float(cur_in) + float(cache_create or 0)
        hit_pct = round((float(cache_read) / denom) * 100) if denom > 0 else 0
        kv_str = f"{C_CACHE}{hit_pct}%({fmt_num(cache_read)}){RST}"
    else:
        kv_str = f"{DIM}—{RST}"

    quota_src = data.get("quota") or data.get("rate_limits") or data.get("quotas") or {}
    g5h = extract_quota_pct(quota_src, ("gemini",), ("5h", "5_h", "five_hour", "session"))
    gwk = extract_quota_pct(quota_src, ("gemini",), ("week", "7d"))
    c5h = extract_quota_pct(quota_src, ("3p", "claude", "anthropic", "partner", "third", "gpt", "five_hour"), ("5h", "5_h", "five_hour", "session"))
    cwk = extract_quota_pct(quota_src, ("3p", "claude", "anthropic", "partner", "third", "gpt", "seven_day"), ("week", "7d", "seven_day"))

    quota_str = (
        f"{fmt_quota('G-5H', g5h)} {fmt_quota('G-W', gwk)}"
        f" {DIM}_{RST} "
        f"{fmt_quota('C-5H', c5h)} {fmt_quota('C-W', cwk)}"
    )

    ws = data.get("workspace") or {}
    raw_dir = ws.get("current_dir") or data.get("cwd") or ws.get("project_dir") or ""
    cur_dir = fmt_dir(raw_dir)
    vcs = data.get("vcs") or data.get("git") or {}
    branch = vcs.get("branch") or ""
    dirty = bool(vcs.get("dirty"))
    if not branch and raw_dir:
        branch, dirty = git_fallback(raw_dir)

    loc_parts = []
    if cur_dir:
        loc_parts.append(f"{C_DIR}{cur_dir}{RST}")
    if branch:
        mark = f"{C_PERM}*{RST}" if dirty else ""
        loc_parts.append(f"{C_GIT}{branch}{RST}{mark}")
    loc_str = " ".join(loc_parts)

    sess_obj = data.get("session") if isinstance(data.get("session"), dict) else {}
    conv_obj = data.get("conversation") if isinstance(data.get("conversation"), dict) else {}
    session_name = (
        data.get("session_name")
        or data.get("session_title")
        or data.get("conversation_title")
        or data.get("title")
        or sess_obj.get("name")
        or sess_obj.get("title")
        or conv_obj.get("title")
        or conv_obj.get("name")
        or ""
    )
    session_name = str(session_name).strip()
    if not session_name:
        sid = str(data.get("session_id") or data.get("conversation_id") or sess_obj.get("id") or "").strip()
        if sid:
            session_name = f"#{sid[:8]}"
    if len(session_name) > 28:
        session_name = session_name[:27] + "…"

    sep = f" {C_SEP}│{RST} "
    head_parts = [f"{BOLD}{C_MODEL}{model_name}{RST}" + (f" {C_EFFORT}({effort}){RST}" if effort else "")]
    if loc_str:
        head_parts.append(loc_str)
    head_parts.append(f"{BOLD}{C_PERM}{perm_mode}{RST}")

    metrics_parts = [
        f"{c_ctx}{bar} {used_pct_i}%{RST}",
        f"{C_TOK}tok:{tok_str}{RST}",
        f"{C_CACHE}KV:{RST}{kv_str}",
        quota_str,
    ]
    if session_name:
        metrics_parts.append(f"{C_DIR}{session_name}{RST}")

    single_line = sep.join(head_parts + metrics_parts)
    term_width = int(data.get("terminal_width") or 0)
    if term_width > 0 and len(strip_ansi(single_line)) > term_width:
        print(sep.join(head_parts))
        print(sep.join(metrics_parts))
    else:
        print(single_line)


if __name__ == "__main__":
    main()
