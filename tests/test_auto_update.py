"""host/auto-update.py: finds releases, obeys the admin page's settings and requests,
never installs during a transfer, and reports back in config/update-status.json.

Runs against throwaway git repositories with a fake update.sh, so nothing is built or
restarted. Needs git and python3 (run_all.sh: debian:bookworm-slim + git).
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "host", "auto-update.py")
WORK = tempfile.mkdtemp()
fails = 0


def check(cond, what):
    global fails
    print(("PASS " if cond else "FAIL ") + what)
    fails += not cond


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                    *args], cwd=cwd, check=True, capture_output=True)


def commit(cwd, msg, tag=None):
    with open(os.path.join(cwd, "file.txt"), "w") as f:
        f.write(msg)
    git(cwd, "add", "-A")
    git(cwd, "commit", "-m", msg)
    if tag:
        git(cwd, "tag", "-a", tag, "-m", tag)


origin = os.path.join(WORK, "origin")
os.makedirs(origin)
git(origin, "init", "-b", "main")
commit(origin, "first", "v0.9")
commit(origin, "Serial: SEND NEWEST")
commit(origin, "Settings: updates from the web page", "v0.10")

server = os.path.join(WORK, "server")
git(WORK, "clone", "-q", origin, server)
git(server, "-c", "advice.detachedHead=false", "checkout", "-q", "v0.9")
cfg = os.path.join(server, "config")
os.makedirs(cfg)
with open(os.path.join(server, ".git", "info", "exclude"), "w") as f:
    f.write("config/\n")   # as .gitignore does on a real server
# Fake update.sh: records the call and checks out the version, like the real one.
fake = os.path.join(WORK, "update.sh")
with open(fake, "w") as f:
    f.write('#!/bin/sh\necho "update.sh $1" >> "$PROJECT_DIR/config/calls"\n'
            'echo "building images..."\n[ "$1" = v0.10 ] && [ -e "$PROJECT_DIR/config/fail" ] && exit 1\n'
            'git -c advice.detachedHead=false checkout -q "$1"\n')
os.chmod(fake, 0o755)


def site(mode, hour=3):
    with open(os.path.join(cfg, "site.json"), "w") as f:
        json.dump({"updates": {"mode": mode, "hour": hour}}, f)


def request(action, version=""):
    with open(os.path.join(cfg, "update-request.json"), "w") as f:
        json.dump({"action": action, "version": version}, f)


def activity(busy):
    with open(os.path.join(cfg, "activity.json"), "w") as f:
        json.dump({"time": time.time(), "busy": busy}, f)


def run():
    env = {**os.environ, "PROJECT_DIR": server, "UPDATE_CMD": fake, "UPDATE_SKIP_DOCKER": "1"}
    r = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
    with open(os.path.join(cfg, "update-status.json")) as f:
        return json.load(f)


def calls():
    try:
        with open(os.path.join(cfg, "calls")) as f:
            return f.read().splitlines()
    except OSError:
        return []


now_hour = datetime.datetime.now().hour
other_hour = (now_hour + 12) % 24

# 1. A check: sees the newer release and what's in it, installs nothing
site("notify")
s = run()
check(s["current"] == "v0.9" and s["latest"] == "v0.10" and s["available"], f"new release found: {s['current']} -> {s['latest']}")
check(s["whats_new"] == ["Settings: updates from the web page", "Serial: SEND NEWEST"], f"what's new lists the changes: {s['whats_new']}")
check(s["releases"] == ["v0.10", "v0.9"], "releases in version order (v0.10 above v0.9)")
check(calls() == [], "notify mode installs nothing")

# 2. Auto mode outside its hour: nothing; inside its hour but busy: nothing, with the reason
site("auto", other_hour)
run()
check(calls() == [], "auto mode waits for its hour")
site("auto", now_hour)
activity(["haas1 (sending O1234.nc)"])
s = run()
check(calls() == [] and "haas1 (sending O1234.nc)" in s["message"] and s["level"] == "error",
      f"no update during a drip-feed: {s['message']}")

# 3. A stale activity file (admin not running) doesn't block; the update fails -> reported, not retried at once
with open(os.path.join(cfg, "activity.json"), "w") as f:
    json.dump({"time": time.time() - 600, "busy": ["haas1 (sending)"]}, f)
open(os.path.join(cfg, "fail"), "w").close()
s = run()
check(calls() == ["update.sh v0.10"] and s["last"]["ok"] is False and "failed" in s["message"], "failed update reported")
check(any("building images" in line for line in s["log"]), "update log shown")
run()
check(calls() == ["update.sh v0.10"], "a failed automatic update isn't retried every 15 minutes")

# 4. "Update now" from the page retries at once and succeeds
os.remove(os.path.join(cfg, "fail"))
request("install", "v0.10")
s = run()
check(not os.path.exists(os.path.join(cfg, "update-request.json")), "request file consumed")
check(calls()[-1] == "update.sh v0.10" and s["last"]["ok"] and s["current"] == "v0.10" and not s["available"],
      f"Update now installed v0.10: {s['current']}")

# 5. Going back from the page, and refusing a made-up version
request("install", "v0.9")
s = run()
check(s["current"] == "v0.9", "an older release can be installed (rollback)")
n = len(calls())
request("install", "v9.9; rm -rf /")
s = run()
check(len(calls()) == n and "no release called" in s["message"], "unknown version refused")

# 6. A server following a branch is never auto-updated
git(server, "checkout", "-q", "main")
commit(server, "unreleased work on the branch")
site("auto", now_hour)
s = run()
check(not s["on_release"] and not s["available"] and len(calls()) == n, "branch-following server left alone")

# 7. No network: says so, keeps what it knows
git(server, "-c", "advice.detachedHead=false", "checkout", "-q", "v0.9")
git(server, "remote", "set-url", "origin", os.path.join(WORK, "nowhere"))
site("notify")
s = run()
check(not s["reachable"] and "Couldn't reach" in s["message"] and s["latest"] == "v0.10", "offline: reported, releases still known")

shutil.rmtree(WORK)
print("ALL PASSED" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
