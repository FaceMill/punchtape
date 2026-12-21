"""Help page: setup steps for every control type (shared with the machine pages), office PCs,
PCU 50 Ghost backup with live state, troubleshooting."""
import os
from werkzeug.security import generate_password_hash
from punchtape import config, create_app

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


config.set_admin_password_hash(generate_password_hash("correct-horse-1"))
c = create_app().test_client()
BASE = "https://localhost"


def post(path, **data):
    c.get(BASE + "/login")
    with c.session_transaction(base_url=BASE) as s:
        data.setdefault("csrf", s["csrf"])
    return c.post(BASE + path, data=data, follow_redirects=True)


check(c.get(BASE + "/help").status_code == 302, "Help needs a login")
post("/login", username="admin", password="correct-horse-1")


def page():
    r = c.get(BASE + "/help")
    return r.status_code, r.get_data(as_text=True)


status, html = page()
check(status == 200, "Help renders")
check('href="/help"' in html and 'class="active">Help' in html, "Help in the navigation, marked active")
for key, info in config.MACHINE_TYPES.items():
    check(f'id="type-{key}"' in html and info["label"].replace("&", "&amp;") in html, f"steps for {key}")
check("On the SETNG page" in html and "[ETHPRM]" in html and "Logical drives" in html, "steps come from the shared partial")
check("&lt;name&gt;" in html and "<name>" not in html, "placeholder machine name is escaped")
check("\\\\192.168.50.1\\&lt;name&gt;" in html, "share path with this Pi's CNC address")
check("CNC-FILES\\&lt;user&gt;" in html, "office login prefix")
check("CNCSRV" in html and "name lookup off" in html, "Ghost: server name, name lookup shown as off")
check('href="/machines/siemens1">Siemens 840D</a>' in html and 'pill idle">off' in html, "Ghost: the PCU listed, DOS client off")
check("Restore over the network hasn&#39;t been tried" in html or "Restore over the network hasn't been tried" in html,
      "Ghost: limitations")
check("alarm 971" in html and "reset-admin-password.sh" in html, "troubleshooting table")
nport = html.split('id="nport"')[1].split('id="office"')[0]
check('href="#nport"' in html and "Serial device server: Moxa NPort" in nport, "NPort section, in the contents")
check("TCP Server" in nport and "4001" in nport and "4002" in nport and "Flow control <strong>XON/XOFF</strong>" in nport and "<strong>Device server handles it</strong>" in nport
      and "FIFO <strong>Disable</strong>" in nport, "NPort settings table")
check("only <span class=\"mono\">192.168.50.1</span>" in nport and "255.255.255.0" in nport, "NPort section uses this Pi's values")
order = [html.index(f'id="{i}"') for i in ("everyday", "office", "status", "trouble", "setup-ref", "controls",
                                             "serial-hw", "admin", "ghost", "about")]
check(order == sorted(order), "sections in order: everyday use first, setup and reference after")
check("1. Loading and saving programs" in html and "2. Office PCs" in html and "4. When something" in html
      and "9. Siemens PCU 50" in html and 'href="#ghost">section 9' in html, "sections numbered")
check("(SEND NEWEST)" in html and "(SEND O1234)" in html, "everyday use: call program incl. SEND NEWEST")
check(".recycle" in html and "Hidden items" in html, "everyday use: getting a deleted file back")
check("Rescan" in html and "Use</strong>" in html, "USB adapters: Rescan and Use")
check('id="updates-help"' in html and "Update now" in html and "install-units.sh" in html, "admin: software updates")
check('<details class="card" id="admin">' in html and "docker compose" in html.split('id="admin"')[1],
      "shell commands only in the collapsed administrator section")
own = html.split('id="controls"')[0] + html.split('id="serial-hw"')[1]   # minus the shared per-control steps
check("the Pi" not in own and "this Pi" not in own, "says 'the server', not 'the Pi'")
check("github.com/FaceMill/punchtape/blob/main/docs/SERIAL-PORTS.md" in html and "docs/SERIAL-PORTS.md</span>" not in own,
      "docs linked on GitHub, not as bare file names")
check("d.open = true" in html, "links into a collapsed section open it")

site = config.load()
config.find_machine(site, "siemens1")["dos_client"] = True
config.save(site)
os.environ["ENABLE_NMBD"] = "yes"
status, html = page()
check('pill ok">allowed' in html and "name lookup on" in html, "Ghost: live state after turning both on")

# The machine pages still render their steps (now from the shared partial) and the Ghost block.
for m in config.load()["machines"]:
    detail = c.get(BASE + f"/machines/{m['name']}").get_data(as_text=True)
    check("How to connect" in detail and "<ol>" in detail.split("How to connect")[1], f"machine page {m['name']}: steps")
detail = c.get(BASE + "/machines/siemens1").get_data(as_text=True)
check("\\\\192.168.50.1\\siemens1" in detail and "Ghost backup over the network" in detail and "CNCSRV" in detail,
      "PCU machine page: real values and Ghost steps")
check("Ghost backup" not in c.get(BASE + "/machines/haas1").get_data(as_text=True), "Haas page: no Ghost block")

print("ALL PASSED" if not fails else f"{len(fails)} FAILED", flush=True)
os._exit(1 if fails else 0)
