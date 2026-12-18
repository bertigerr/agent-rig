#!/usr/bin/env python3
"""Universal Stop notification hook for Antigravity CLI and Claude Code."""

import json
import shutil
import subprocess
import sys


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        payload = {}

    reason = (payload.get("terminationReason") or "").upper()
    if reason == "USER_CANCELED" or payload.get("stop_hook_active"):
        print("{}")
        sys.exit(0)

    is_claude = "hook_event_name" in payload or "session_id" in payload and "terminationReason" not in payload
    title = "Claude Code" if is_claude else "Antigravity CLI"

    if reason == "ERROR" or payload.get("error"):
        body = "Завершено с ошибкой — проверь терминал"
    else:
        prompt = (payload.get("lastUserInput") or "").strip().replace("\n", " ")
        if len(prompt) > 60:
            prompt = prompt[:57] + "..."
        body = f"Готово: {prompt}" if prompt else "Задача завершена"

    notified = False
    notify_send = shutil.which("notify-send")
    if notify_send:
        try:
            subprocess.run(
                [notify_send, "-a", title, title, body],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
            )
            notified = True
        except Exception:
            pass

    if not notified:
        try:
            with open("/dev/tty", "w", encoding="utf-8") as tty:
                tty.write(f"\033]9;{title}: {body}\007\a")
                tty.flush()
        except OSError:
            pass

    print("{}")
    sys.exit(0)


if __name__ == "__main__":
    main()
