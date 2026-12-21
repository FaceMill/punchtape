#!/usr/bin/env python3
"""Software updates driven from the admin page (Settings -> Updates).

Run by punchtape-update.service, which is started
  - every 15 minutes by punchtape-update.timer: look for a new release, and install it
    if the admin page says "install automatically" and it is the chosen hour; and
  - at once by punchtape-update.path when the admin page drops config/update-request.json
    ("Check now" or "Update now").

The admin container can't update the host itself, so the two talk through files in
config/: it writes the request and reads config/update-status.json, which this writes.
The install is host/update.sh, exactly as from the command line; its output goes to
config/update.log. Never installs while a machine is transferring a program.
Standard library only.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time

PROJECT_DIR = os.environ.get("PROJECT_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_DIR = os.path.join(PROJECT_DIR, "config")
SITE_FILE = os.path.join(CONFIG_DIR, "site.json")
REQUEST_FILE = os.path.join(CONFIG_DIR, "update-request.json")
STATUS_FILE = os.path.join(CONFIG_DIR, "update-status.json")
ACTIVITY_FILE = os.path.join(CONFIG_DIR, "activity.json")
LOG_FILE = os.path.join(CONFIG_DIR, "update.log")
UPDATE_CMD = os.environ.get("UPDATE_CMD", os.path.join(PROJECT_DIR, "host", "update.sh"))
DEFAULTS = {"mode": "notify", "hour": 3}
ACTIVITY_FRESH = 120        # seconds; older means punchtape-admin isn't running
RETRY_FAILED_AFTER = 20 * 3600
LOG_TAIL = 60               # lines kept in the status file


def git(*args, check=False):
    r = subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=PROJECT_DIR,
                       capture_output=True, text=True, timeout=120)
    if check and r.returncode:
        raise RuntimeError(r.stderr.strip() or f"git {args[0]} failed")
    return r.stdout.strip() if r.returncode == 0 else ""


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def version_key(tag):
    """v0.10 > v0.9; None for tags that aren't releases."""
    m = re.fullmatch(r"v(\d+)(?:\.(\d+))?(?:\.(\d+))?", tag or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


def settings():
    site = read_json(SITE_FILE, {}) or {}
    s = {**DEFAULTS, **(site.get("updates") or {})}
    if s["mode"] not in ("off", "notify", "auto"):
        s["mode"] = DEFAULTS["mode"]
    return s


def where_now():
    tag = git("describe", "--tags", "--exact-match")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    return {"current": tag or (branch if branch and branch != "HEAD" else git("rev-parse", "--short", "HEAD")),
            "on_release": bool(version_key(tag)), "commit": git("rev-parse", "--short", "HEAD")}


def releases():
    tags = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").splitlines() if version_key(t)]
    return sorted(tags, key=version_key, reverse=True)


def whats_new(current, latest):
    """One line per change between the running release and the newest one."""
    if not (current and latest) or current == latest:
        return []
    out = git("log", "--no-merges", "--format=%s", f"{current}..{latest}")
    return out.splitlines()[:40]


def busy():
    """What is transferring right now: an update would cut it off."""
    out = []
    act = read_json(ACTIVITY_FILE)
    if act and time.time() - act.get("time", 0) < ACTIVITY_FRESH:
        out += act.get("busy", [])
    if shutil.which("docker") and not os.environ.get("UPDATE_SKIP_DOCKER"):
        try:
            r = subprocess.run(["docker", "exec", "samba-cnc", "smbstatus", "-L", "--json"],
                               capture_output=True, text=True, timeout=20)
            files = (json.loads(r.stdout or "{}").get("open_files") or {}).values()
            out += [f"{f.get('service_path', '')}/{f.get('filename', '')} is open on the CNC share"
                    for f in files]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        try:
            r = subprocess.run(["docker", "exec", "ftp-cnc", "ps", "-eo", "args"],
                               capture_output=True, text=True, timeout=20)
            out += [f"FTP transfer: {m}" for m in re.findall(r"vsftpd: [\d.]+/(\S+: (?:RETR|STOR|APPE)\b.*)", r.stdout)]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return out


def install(version, status, why):
    status.update(running=True, message=f"Installing {version} ({why})...")
    status["last"] = {"from": status.get("current"), "to": version, "why": why,
                      "started": time.time(), "finished": None, "ok": None}
    write_json(STATUS_FILE, status)
    with open(LOG_FILE, "w") as log:
        log.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} update to {version} ({why})\n")
        log.flush()
        try:
            code = subprocess.run([UPDATE_CMD, version], cwd=PROJECT_DIR, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=3600).returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            log.write(f"\n{e}\n")
            code = 1
    status["last"].update(finished=time.time(), ok=code == 0)
    status["running"] = False
    status["level"] = "ok" if code == 0 else "error"
    status["message"] = (f"Updated to {version}." if code == 0
                         else f"The update to {version} failed; see the log below. "
                              f"The server is still on {status['last']['from']} unless the log says otherwise.")


def log_tail():
    try:
        with open(LOG_FILE, errors="replace") as f:
            return f.read().splitlines()[-LOG_TAIL:]
    except OSError:
        return []


def main():
    request = read_json(REQUEST_FILE)
    if request is not None or os.path.exists(REQUEST_FILE):
        os.remove(REQUEST_FILE)   # first, so a failure here can't re-trigger the path unit forever
    request = request or {}
    action = request.get("action") if request.get("action") in ("check", "install") else "check"

    s = settings()
    prev = read_json(STATUS_FILE, {}) or {}
    status = {"last": prev.get("last"), "mode": s["mode"], "hour": s["hour"], "running": False}

    fetched = subprocess.run(["git", "-c", "safe.directory=*", "fetch", "--quiet", "--tags", "--force", "origin"],
                             cwd=PROJECT_DIR, capture_output=True, text=True, timeout=120).returncode == 0
    status.update(where_now())
    tags = releases()
    latest = tags[0] if tags else ""
    status.update(checked_at=time.time(), reachable=fetched, latest=latest, releases=tags[:15],
                  available=bool(latest and status["on_release"]
                                 and version_key(latest) > version_key(status["current"])),
                  whats_new=whats_new(status["current"], latest) if status["on_release"] else [],
                  level="error" if not fetched else "ok",
                  message="" if fetched else "Couldn't reach GitHub to look for updates; "
                                             "showing what this server already knows.")

    target, why = None, ""
    if action == "install":
        target, why = request.get("version") or latest, "Update now from the admin page"
        if target not in tags:
            status.update(level="error", message=f"There's no release called {target}.")
            target = None
    elif s["mode"] == "auto" and status["available"] and datetime.datetime.now().hour == int(s["hour"]):
        last = status["last"] or {}
        if not (last.get("to") == latest and last.get("ok") is False
                and time.time() - (last.get("finished") or 0) < RETRY_FAILED_AFTER):
            target, why = latest, "automatic"

    if target:
        b = busy()
        if b:
            status["level"] = "error"
            status["message"] = ("Not updated: a transfer is running (" + "; ".join(b[:3]) + "). "
                                 + ("It will try again in 15 minutes." if why == "automatic"
                                    else "Try again when it has finished."))
        else:
            install(target, status, why)
            status.update(where_now())
            status["available"] = bool(latest and status["on_release"]
                                       and version_key(latest) > version_key(status["current"]))
            status["whats_new"] = whats_new(status["current"], latest) if status["on_release"] else []

    status["log"] = log_tail()
    write_json(STATUS_FILE, status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
