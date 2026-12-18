#!/usr/bin/env python3
"""Universal PostToolUse syntax check (.py, .json, .sh) for Antigravity CLI and Claude Code."""

import json
import os
import shutil
import subprocess
import sys


def ok():
    print("{}")
    sys.exit(0)


def fail(path, err, is_claude):
    msg = (
        f"File '{os.path.basename(path)}' was written, BUT syntax check FAILED:\n"
        f"{err.strip()}\n"
        f"Fix this syntax error before continuing."
    )
    if is_claude:
        print(json.dumps({"decision": "block", "reason": msg}))
    else:
        print(json.dumps({"overwriteResult": msg}))
    sys.exit(0)


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        ok()

    if payload.get("error"):
        ok()

    is_claude = "tool_name" in payload or "tool_input" in payload
    args = (payload.get("tool_input") or {}) if is_claude else ((payload.get("toolCall") or {}).get("args") or {})
    raw_path = args.get("Path") or args.get("AbsolutePath") or args.get("path") or args.get("file_path")
    if not raw_path or not isinstance(raw_path, str):
        ok()

    path = os.path.expanduser(raw_path)
    if not os.path.isabs(path):
        path = os.path.join(payload.get("cwd") or os.getcwd(), path)

    if not os.path.isfile(path):
        ok()

    try:
        if os.path.getsize(path) > 2 * 1024 * 1024:
            ok()
    except OSError:
        ok()

    pl = path.lower()

    if pl.endswith(".json"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                json.load(f)
        except Exception as e:
            fail(path, str(e), is_claude)
        ok()

    if pl.endswith(".py"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            compile(src, path, "exec")
        except SyntaxError as e:
            fail(path, f"Line {e.lineno}: {e.msg}", is_claude)
        except Exception:
            pass
        ok()

    if pl.endswith(".sh") or pl.endswith(".bash"):
        bash = shutil.which("bash")
        if bash:
            try:
                res = subprocess.run([bash, "-n", path], capture_output=True, text=True, timeout=2)
                if res.returncode != 0:
                    fail(path, res.stderr or res.stdout or "bash -n failed", is_claude)
            except Exception:
                pass
        ok()

    ok()


if __name__ == "__main__":
    main()
