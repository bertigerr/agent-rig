#!/usr/bin/env python3
"""Universal PreToolUse guard for Antigravity CLI (agy) and Claude Code (claude).

Auto-detects input/output JSON contract:
  - Antigravity: toolCall.name / toolCall.args -> {"decision": "allow"|"deny"|"force_ask", "reason": ...}
  - Claude Code: tool_name / tool_input        -> {"hookSpecificOutput": {"hookEventName": "PreToolUse", ...}}
"""

import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile

MAX_TEXT_BYTES = 100 * 1024
MAX_BOUNDED_LINES = 400
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_VIDEO_BYTES = 5 * 1024 * 1024
MAX_VIDEO_SECS = 60
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECS = 180
MAX_PDF_BYTES = 2 * 1024 * 1024
MAX_PDF_PAGES = 15

MAX_LINECOUNT_BYTES = 20 * 1024 * 1024
MAX_TAR_INSPECT_BYTES = 50 * 1024 * 1024

ARCHIVE_EXTS = (
    ".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst",
    ".tgz", ".tbz2", ".txz", ".tar", ".zip", ".rar", ".7z",
)
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".avif")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus")

SECRET_EXACT_NAMES = {
    ".env", ".netrc", ".npmrc", ".pypirc", ".pgpass",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
    "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml",
    "master.key", "credentials.yml.enc",
}
SECRET_EXTS = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
SECRET_SAFE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".pub")
SECRET_PATH_PARTS = ("/.aws/credentials", "/.kube/config", "/.ssh/id_", "/.gnupg/")

DANGEROUS_CMD_RULES = [
    (re.compile(r"\bgit\s+push\b.*(\s--force\b|\s-f\b|\s--force-with-lease\b)"), "git push --force"),
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "git reset --hard"),
    (re.compile(r"\bgit\s+clean\b.*-[a-zA-Z]*f"), "git clean -f"),
    (re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(sh|bash|zsh)\b"), "pipe remote script to shell"),
    (re.compile(r"\b(drop\s+table|drop\s+database|truncate\s+table)\b", re.IGNORECASE), "destructive SQL"),
    (re.compile(r"\bchmod\b.*(\s-R\s+)?\b777\b"), "chmod 777"),
    (re.compile(r"\b(mkfs(\.[a-z0-9]+)?|dd\s+if=)\b"), "low-level disk operation"),
]

IS_CLAUDE = False


def fmt_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0 or unit == "GB":
            return f"{int(n)} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def fmt_duration(secs):
    secs = int(round(float(secs)))
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h{m:02d}m{s:02d}s"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


def is_secret_path(path):
    norm = path.replace("\\", "/")
    lower = norm.lower()
    base = os.path.basename(lower)
    if any(base.endswith(s) for s in SECRET_SAFE_SUFFIXES):
        return False
    if base in SECRET_EXACT_NAMES:
        return True
    if base.startswith(".env.") or (base.startswith("service-account") and base.endswith(".json")):
        return True
    if any(base.endswith(ext) for ext in SECRET_EXTS):
        return True
    if any(part in lower for part in SECRET_PATH_PARTS):
        return True
    return False


def is_dangerous_rm(cmd):
    if not re.search(r"\brm\b", cmd):
        return False
    for seg in re.split(r"&&|\|\||;|\n", cmd):
        seg = seg.strip()
        if not re.match(r"^(sudo\s+)?rm\b", seg):
            continue
        if re.search(r"\s-[a-zA-Z]*r[a-zA-Z]*", seg) or "--recursive" in seg:
            try:
                tokens = shlex.split(seg)
            except ValueError:
                return True
            targets = [t for t in tokens[1:] if not t.startswith("-") and t != "rm"]
            for t in targets:
                if not t.startswith("/tmp/"):
                    return True
    return False


def image_dimensions(path):
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
                return struct.unpack(">II", head[16:24])
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
                return struct.unpack("<HH", head[6:10])
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    marker = f.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        break
                    while marker[1] == 0xFF:
                        b = f.read(1)
                        if not b:
                            return None
                        marker = bytes([0xFF, b[0]])
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3):
                        seg = f.read(7)
                        if len(seg) == 7:
                            h, w = struct.unpack(">HH", seg[3:7])
                            return w, h
                        break
                    seg_len_b = f.read(2)
                    if len(seg_len_b) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_b)[0]
                    if seg_len < 2:
                        break
                    f.seek(seg_len - 2, os.SEEK_CUR)
    except OSError:
        pass
    return None


def ffprobe_info(path):
    if not shutil.which("ffprobe"):
        return None, None, None
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height", "-of", "json", path],
            capture_output=True, text=True, timeout=2,
        )
        if res.returncode != 0:
            return None, None, None
        info = json.loads(res.stdout or "{}")
        dur = (info.get("format") or {}).get("duration")
        dur_f = float(dur) if dur is not None else None
        w = h = None
        for st in info.get("streams") or []:
            if st.get("width") and st.get("height"):
                w, h = int(st["width"]), int(st["height"])
                break
        return dur_f, w, h
    except Exception:
        return None, None, None


def pdf_page_count(path, size):
    if shutil.which("pdfinfo"):
        try:
            res = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=2)
            if res.returncode == 0:
                m = re.search(r"^Pages:\s*(\d+)", res.stdout, re.MULTILINE)
                if m:
                    return int(m.group(1))
        except Exception:
            pass
    if size <= 10 * 1024 * 1024:
        try:
            with open(path, "rb") as f:
                pages = len(re.findall(rb"/Type\s*/Page\b", f.read()))
            if pages > 0:
                return pages
        except OSError:
            pass
    return None


def inspect_archive(path, comp_size):
    pl = path.lower()
    name = os.path.basename(path)
    if pl.endswith(".zip"):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                uncomp = sum(i.file_size for i in infos)
                sample = ", ".join(i.filename for i in infos[:5])
                more = f" (+{len(infos) - 5} more)" if len(infos) > 5 else ""
                return (
                    f"Archive '{name}' ({fmt_size(comp_size)} compressed, "
                    f"{fmt_size(uncomp)} uncompressed, {len(infos)} entries: {sample}{more}). "
                    f"Do not read archives directly; inspect with `unzip -l` or a short python3 script."
                )
        except Exception:
            pass

    if any(pl.endswith(ext) for ext in (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        if comp_size <= MAX_TAR_INSPECT_BYTES:
            try:
                with tarfile.open(path, "r:*") as tf:
                    members = tf.getmembers()
                    uncomp = sum(m.size for m in members)
                    sample = ", ".join(m.name for m in members[:5])
                    more = f" (+{len(members) - 5} more)" if len(members) > 5 else ""
                    return (
                        f"Archive '{name}' ({fmt_size(comp_size)} compressed, "
                        f"{fmt_size(uncomp)} uncompressed, {len(members)} entries: {sample}{more}). "
                        f"Do not read archives directly; inspect with `tar -tvf` or a short python3 script."
                    )
            except Exception:
                pass
        return f"Archive '{name}' ({fmt_size(comp_size)} compressed). Inspect listing/sizes with `tar -tvf` first."

    if pl.endswith(".rar") or pl.endswith(".7z"):
        tool = shutil.which("7z") or (shutil.which("unrar") if pl.endswith(".rar") else None)
        hint = "`7z l`" if tool and tool.endswith("7z") else "`unrar l` / `7z l`"
        return f"Archive '{name}' ({fmt_size(comp_size)} compressed). Inspect listing and uncompressed size with {hint} first."

    return f"Archive '{name}' ({fmt_size(comp_size)} compressed). Inspect listing before extracting."


def count_lines_fast(path):
    lines = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            lines += chunk.count(b"\n")
    return lines


def respond(decision, reason=None):
    if IS_CLAUDE:
        if decision == "allow":
            print("{}")
            sys.exit(0)
        claude_dec = "ask" if decision == "force_ask" else decision
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": claude_dec,
            }
        }
        if reason:
            out["hookSpecificOutput"]["permissionDecisionReason"] = reason
        print(json.dumps(out))
        sys.exit(0)

    out = {"decision": decision}
    if reason:
        out["reason"] = reason
    print(json.dumps(out))
    sys.exit(0)


def is_bounded_read(args):
    # Antigravity: StartLine & EndLine
    start_line = args.get("StartLine")
    end_line = args.get("EndLine")
    if isinstance(start_line, int) and isinstance(end_line, int) and end_line >= start_line:
        if (end_line - start_line + 1) <= MAX_BOUNDED_LINES:
            return True
    # Claude Code: limit (and optional offset)
    limit = args.get("limit")
    if isinstance(limit, int) and 0 < limit <= MAX_BOUNDED_LINES:
        return True
    return False


def handle_read_file(args, cwd):
    raw_path = args.get("Path") or args.get("AbsolutePath") or args.get("path") or args.get("file_path")
    if not raw_path or not isinstance(raw_path, str):
        respond("allow")

    path = os.path.expanduser(raw_path)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)

    name = os.path.basename(path)
    if is_secret_path(path):
        respond("force_ask", f"Sensitive file '{name}' may contain secrets/credentials. Confirm before loading into context.")

    if not os.path.isfile(path):
        respond("allow")

    try:
        size = os.path.getsize(path)
    except OSError:
        respond("allow")

    pl = path.lower()

    if any(pl.endswith(ext) for ext in ARCHIVE_EXTS):
        respond("deny", inspect_archive(path, size))

    if any(pl.endswith(ext) for ext in IMAGE_EXTS):
        if size <= MAX_IMAGE_BYTES:
            respond("allow")
        dims = image_dimensions(path)
        dim_str = f", {dims[0]}x{dims[1]}" if dims else ""
        respond(
            "deny",
            f"Image '{name}' is {fmt_size(size)}{dim_str} (limit: {fmt_size(MAX_IMAGE_BYTES)}). "
            f"Downscale to ~1600px or crop the target region to a temp file before reading.",
        )

    if any(pl.endswith(ext) for ext in VIDEO_EXTS):
        dur, w, h = ffprobe_info(path)
        if size <= MAX_VIDEO_BYTES and not (dur is not None and dur > MAX_VIDEO_SECS):
            respond("allow")
        meta = [fmt_size(size)]
        if dur is not None:
            meta.append(fmt_duration(dur))
        if w and h:
            meta.append(f"{w}x{h}")
        respond(
            "deny",
            f"Video '{name}' ({', '.join(meta)}) exceeds direct-read limits ({fmt_size(MAX_VIDEO_BYTES)} / {MAX_VIDEO_SECS}s). "
            f"Inspect with `ffprobe`, then use `ffmpeg` to trim (`-ss`/`-t`), extract keyframes, or build a contact sheet (`tile=4x4`).",
        )

    if any(pl.endswith(ext) for ext in AUDIO_EXTS):
        dur, _, _ = ffprobe_info(path)
        if size <= MAX_AUDIO_BYTES and not (dur is not None and dur > MAX_AUDIO_SECS):
            respond("allow")
        dur_str = f", {fmt_duration(dur)}" if dur is not None else ""
        respond(
            "deny",
            f"Audio '{name}' ({fmt_size(size)}{dur_str}) exceeds direct-read limits ({fmt_size(MAX_AUDIO_BYTES)} / {MAX_AUDIO_SECS}s). "
            f"Trim with `ffmpeg` or transcribe first.",
        )

    if pl.endswith(".pdf"):
        pages = pdf_page_count(path, size)
        if size <= MAX_PDF_BYTES and not (pages is not None and pages > MAX_PDF_PAGES):
            respond("allow")
        page_str = f", {pages} pages" if pages is not None else ""
        respond(
            "deny",
            f"PDF '{name}' ({fmt_size(size)}{page_str}) exceeds direct-read limits ({fmt_size(MAX_PDF_BYTES)} / {MAX_PDF_PAGES} pages). "
            f"Extract text or only the needed page range with a short script first.",
        )

    if size <= MAX_TEXT_BYTES or is_bounded_read(args):
        respond("allow")

    line_info = ""
    if size <= MAX_LINECOUNT_BYTES:
        try:
            line_info = f", ~{count_lines_fast(path)} lines"
        except OSError:
            pass

    respond(
        "deny",
        f"File '{name}' is {fmt_size(size)}{line_info} (limit: {fmt_size(MAX_TEXT_BYTES)} for unbounded reads). "
        f"Use rg/grep, a bounded line slice (<= {MAX_BOUNDED_LINES} lines), or a short python3/jq/awk script instead.",
    )


def handle_run_command(args, cwd):
    cmd = args.get("CommandLine") or args.get("command") or ""
    if not isinstance(cmd, str) or not cmd.strip():
        respond("allow")

    for pattern, label in DANGEROUS_CMD_RULES:
        if pattern.search(cmd):
            respond("force_ask", f"Potentially destructive command detected ({label}). Confirm execution.")

    if is_dangerous_rm(cmd):
        respond("force_ask", "Recursive `rm` outside /tmp detected. Confirm execution.")

    for seg in re.split(r"&&|\|\||;|\n", cmd):
        seg = seg.strip()
        if not seg:
            continue
        has_pipe = "|" in seg
        first_pipe = seg.split("|", 1)[0].strip()
        try:
            tokens = shlex.split(first_pipe)
        except ValueError:
            continue
        if not tokens:
            continue
        prog = os.path.basename(tokens[0])
        if prog in ("cat", "bat", "less", "more", "head", "tail"):
            for fa in (t for t in tokens[1:] if not t.startswith("-")):
                fpath = os.path.expanduser(fa)
                if not os.path.isabs(fpath):
                    fpath = os.path.join(cwd, fpath)
                if is_secret_path(fpath):
                    respond("force_ask", f"Command reads sensitive file '{os.path.basename(fpath)}'. Confirm execution.")
                if prog in ("cat", "bat") and not has_pipe and os.path.isfile(fpath):
                    try:
                        sz = os.path.getsize(fpath)
                    except OSError:
                        continue
                    if sz > MAX_TEXT_BYTES or any(fpath.lower().endswith(e) for e in ARCHIVE_EXTS):
                        respond(
                            "deny",
                            f"Unpiped `{prog} {os.path.basename(fpath)}` would dump {fmt_size(sz)} into context "
                            f"(limit: {fmt_size(MAX_TEXT_BYTES)}). Use `rg`, `head`/`tail`, or a short script instead.",
                        )

    respond("allow")


def main():
    global IS_CLAUDE
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        respond("allow")

    if "tool_name" in payload or "tool_input" in payload:
        IS_CLAUDE = True
        name = (payload.get("tool_name") or "").lower()
        args = payload.get("tool_input") or {}
    else:
        tc = payload.get("toolCall") or {}
        name = (tc.get("name") or "").lower()
        args = tc.get("args") or {}

    cwd = payload.get("cwd") or os.getcwd()

    if name in ("run_command", "bash"):
        handle_run_command(args, cwd)
    else:
        handle_read_file(args, cwd)


if __name__ == "__main__":
    main()
