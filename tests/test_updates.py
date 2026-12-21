"""Settings -> Updates (admin side), the update banner, friendly error pages and the UX
audit's page fixes. The host's updater is tests/test_auto_update.py; here its status
file is written by hand."""
import json, os, re, time, types
from werkzeug.security import generate_password_hash
from punchtape import config, create_app, serial_dnc, updates


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    assert cond, msg


config.set_admin_password_hash(generate_password_hash("correct-horse-1"))
app = create_app()
cl = app.test_client(); cl.environ_base["REMOTE_ADDR"] = "10.20.5.5"
BASE = "https://localhost"

r = cl.get(BASE + "/no-such-page")
check(r.status_code == 404 and b"Not found" in r.data and b"Go back" in r.data, "404 is a friendly page")

cl.get(BASE + "/login")
with cl.session_transaction(base_url=BASE) as s:
    tok = s["csrf"]
cl.post(BASE + "/login", data={"csrf": tok, "username": "admin", "password": "correct-horse-1"}, follow_redirects=True)
cl.get(BASE + "/")
with cl.session_transaction(base_url=BASE) as s:
    tok = s["csrf"]   # a new session after login


def post(path, **data):
    return cl.post(BASE + path, data={"csrf": tok, **data}, follow_redirects=True)


def flashes(r):
    return [m for _, m in re.findall(r'<div class="flash (\w+)">(.*?)</div>', r.get_data(as_text=True), re.S)]


def page(path="/settings"):
    return cl.get(BASE + path).get_data(as_text=True)


r = cl.post(BASE + "/settings/updates/check", data={"csrf": "wrong"})
check(r.status_code == 400 and b"open too long" in r.data, "expired form: friendly 400 page")
check(cl.get(BASE + "/machines/nope").status_code == 404, "unknown machine: 404")

# 1. Not installed yet (server updated from an older version)
for f in (updates.STATUS_FILE, updates.REQUEST_FILE):
    if os.path.exists(f):
        os.remove(f)
html = page()
check("install-units.sh" in html and 'id="updates"' in html, "explains how to set up the updater")
check(config.load()["updates"] == {"mode": "notify", "hour": 3}, "default: tell me")

# 2. A newer release: banner on other pages, details on Settings
status = {"checked_at": time.time(), "current": "v0.15", "commit": "9ae308f", "on_release": True,
          "latest": "v0.16", "available": True, "releases": ["v0.16", "v0.15", "v0.14"],
          "whats_new": ["Settings: updates from the web page", "Help: <b>rewritten</b>"],
          "running": False, "message": "", "level": "ok", "last": None, "log": []}
with open(updates.STATUS_FILE, "w") as f:
    json.dump(status, f)
dash = page("/")
check("PunchTape v0.16 is available" in dash and "PunchTape v0.15" in dash, "banner on the Status page, version in the footer")
html = page()
check("Update to v0.16 now" in html and "&lt;b&gt;rewritten" in html, "what's new listed (escaped) with an Update button")
check("PunchTape v0.16 is available" not in html, "no banner on Settings itself")

# 3. Update now: refused during a drip-feed, then requested
fake = types.SimpleNamespace(state="sending", current_file="O1234.nc", m={"name": "haas1"})
serial_dnc.manager.workers["haas1"] = fake
check("Wait to update: haas1 (sending O1234.nc)" in page(), "busy machine shown, button disabled")
r = post("/settings/updates/install", version="v0.16")
f = flashes(r)
check(any("haas1 (sending O1234.nc)" in m for m in f) and not os.path.exists(updates.REQUEST_FILE),
      f"Update now refused during a transfer: {f}")
del serial_dnc.manager.workers["haas1"]
r = post("/settings/updates/install", version="v9.9")
check(any("Unknown version" in m for m in flashes(r)) and not os.path.exists(updates.REQUEST_FILE), "made-up version refused")
r = post("/settings/updates/install", version="v0.16")
req = json.load(open(updates.REQUEST_FILE))
check(req["action"] == "install" and req["version"] == "v0.16", "Update now writes the request for the host")
check("this page reloads by itself" in page() and "settings/updates/status" in page(), "page waits for the result")
js = cl.get(BASE + "/settings/updates/status").get_json()
check(js["pending"] and js["latest"] == "v0.16", "status JSON for the reload")
os.remove(updates.REQUEST_FILE)

# 4. Check now
post("/settings/updates/check")
check(json.load(open(updates.REQUEST_FILE))["action"] == "check", "Check now writes a check request")
os.remove(updates.REQUEST_FILE)

# 5. Settings: automatic at an hour, validation, off hides the banner
r = post("/settings/updates", mode="auto", hour="2")
check(config.load()["updates"] == {"mode": "auto", "hour": 2} and any("02:00" in m for m in flashes(r)), "automatic at 02:00 saved")
r = post("/settings/updates", mode="auto", hour="25")
check(any("0 to 23" in m for m in flashes(r)) and config.load()["updates"]["hour"] == 2, "hour 25 refused")
r = post("/settings/updates", mode="sometimes", hour="2")
check(config.load()["updates"]["mode"] == "auto", "unknown mode refused")
post("/settings/updates", mode="off", hour="2")
check("is available" not in page("/"), "mode off: no banner")

# 6. A failed update shows the log, opened
status.update(available=False, current="v0.16", level="error", message="The update to v0.16 failed; see the log below.",
              last={"from": "v0.15", "to": "v0.16", "ok": False, "started": 1, "finished": 2}, log=["building images...", "error: disk full"])
with open(updates.STATUS_FILE, "w") as f:
    json.dump(status, f)
html = page()
check("flash error" in html and "error: disk full" in html and "<details open" in html, "failed update: error and log shown")

# 7. Activity file for the host: busy serial machines
serial_dnc.manager.workers["haas1"] = fake
check(updates.busy() == ["haas1 (sending O1234.nc)"], "busy list for the host updater")
del serial_dnc.manager.workers["haas1"]

# 8. Audit fixes that are easy to lose
check(page("/").count("<footer") == 1, "Status page renders with the footer")
html = page("/machines/new")
check("Hover a field" not in html and 'for="serial_send_delay"' in html, "timing fields have labels and visible hints")
check("A Haas Classic keyboard can only type capitals" in html, "password hint warns about the Haas keyboard")
check("the Pi" not in html and "the Pi" not in page("/network") and "the Pi" not in page(), "no 'the Pi' in the pages")
html = page("/network")
check("confirmChanged" in html, "CNC network and workgroup changes ask first")
print("ALL PASSED")
