"""Settings -> Updates: the admin side of host/auto-update.py.

This container can't update the host, so it talks to the host's updater through files
in config/: it writes update-request.json ("check" or "install"), which a systemd path
unit acts on at once, and reads update-status.json, which the updater writes. It also
keeps activity.json fresh with the serial transfers in progress, so an update never cuts
a drip-feed off.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

from . import config, serial_dnc

log = logging.getLogger("punchtape")

STATUS_FILE = os.path.join(config.CONFIG_DIR, "update-status.json")
REQUEST_FILE = os.path.join(config.CONFIG_DIR, "update-request.json")
ACTIVITY_FILE = os.path.join(config.CONFIG_DIR, "activity.json")
ACTIVITY_SECONDS = 20
# The timer checks every 15 minutes; no check for much longer means the updater isn't running.
STALE_SECONDS = 3 * 3600
STATE_WORDS = {"waiting": "about to send", "sending": "sending", "receiving": "receiving"}


def _read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def status() -> dict:
    """What the host's updater last reported, plus whether it is installed and alive."""
    s = _read(STATUS_FILE)
    if s is None:
        return {"installed": False, "pending": os.path.exists(REQUEST_FILE)}
    s["installed"] = True
    s["pending"] = os.path.exists(REQUEST_FILE)
    s["stale"] = time.time() - (s.get("checked_at") or 0) > STALE_SECONDS
    return s


def request(action: str, version: str = ""):
    _write(REQUEST_FILE, {"action": action, "version": version, "time": time.time()})


def busy() -> list[str]:
    """Serial machines in the middle of a transfer, as "Haas 1 (sending O1234.nc)"."""
    out = []
    for w in list(serial_dnc.manager.workers.values()):
        if w.state in STATE_WORDS:
            what = STATE_WORDS[w.state] + (f" {w.current_file}" if w.current_file else "")
            out.append(f"{w.m['name']} ({what})")
    return out


def _activity_loop():
    while True:
        try:
            _write(ACTIVITY_FILE, {"time": time.time(), "busy": busy()})
        except OSError as e:
            log.warning("Could not write %s: %s", ACTIVITY_FILE, e)
        time.sleep(ACTIVITY_SECONDS)


def start():
    threading.Thread(target=_activity_loop, daemon=True, name="activity").start()
