"""USB serial adapter list on the machine form: scanning a fake /dev + /sys tree, the
Rescan endpoint (login required, JSON), "already used by", and the form's list."""
import functools, os, tempfile
from werkzeug.security import generate_password_hash
from punchtape import config, create_app, serial_ports


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    assert cond, msg


# ---- fake tree -------------------------------------------------------------
root = tempfile.mkdtemp()
dev, sysfs = os.path.join(root, "dev"), os.path.join(root, "sys")


def mk(path, text=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text or "")


def link(target, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(target, path)


def usb(bus_dev, tty, driver, **attrs):
    """A USB device with one serial interface, like the kernel lays it out."""
    d = os.path.join(sysfs, "devices", "pci0000:00", "usb1", bus_dev)
    for k, v in attrs.items():
        mk(os.path.join(d, k), v + "\n")
    port = os.path.join(d, bus_dev + ":1.0", tty)
    os.makedirs(port)
    drv = os.path.join(sysfs, "bus", "usb-serial", "drivers", driver)
    os.makedirs(drv, exist_ok=True)
    os.symlink(drv, os.path.join(port, "driver"))
    link(port, os.path.join(sysfs, "class", "tty", tty, "device"))


for t in ("ttyUSB0", "ttyUSB1", "ttyUSB10", "ttyACM0"):
    mk(os.path.join(dev, t))
FTDI_ID = "usb-FTDI_FT232R_USB_UART_A10K1234-if00-port0"
link("../../ttyUSB0", os.path.join(dev, "serial", "by-id", FTDI_ID))
link("../../ttyUSB0", os.path.join(dev, "serial", "by-path", "pci-0000:00:14.0-usb-0:2:1.0-port0"))
link("../../ttyUSB1", os.path.join(dev, "serial", "by-path", "pci-0000:00:14.0-usb-0:3:1.0-port0"))
link("ttyUSB1", os.path.join(dev, "cnc-fanuc"))
usb("1-2", "ttyUSB0", "ftdi_sio", idVendor="0403", idProduct="6001", manufacturer="FTDI",
    product="FT232R USB UART", serial="A10K1234")
usb("1-3", "ttyUSB1", "ch341-uart", idVendor="1a86", idProduct="7523", product="USB Serial")   # CH340: no serial number

machines = [{"name": "haas2", "label": "Haas 2", "serial": {"transport": "usb", "device": os.path.join(dev, "serial", "by-id", FTDI_ID)}},
            {"name": "moxa1", "label": "Moxa", "serial": {"transport": "tcp", "device": os.path.join(dev, "ttyUSB1")}},
            {"name": "smb1", "label": "SMB"}]

# ---- scan ------------------------------------------------------------------
a = serial_ports.scan(machines, "", dev_root=dev, sys_root=sysfs)
by_tty = {x["tty"].rsplit("/", 1)[1]: x for x in a}
check([x["tty"].rsplit("/", 1)[1] for x in a] == ["ttyACM0", "ttyUSB0", "ttyUSB1", "ttyUSB10"], f"all 4 adapters, in natural order: {[x['tty'] for x in a]}")

f = by_tty["ttyUSB0"]
check(f["path"] == os.path.join(dev, "serial", "by-id", FTDI_ID), "FTDI: by-id name is the one to use")
check(len(f["names"]) == 2 and "by-path" in f["names"][1], "FTDI: by-path listed after by-id")
check(f["chip"] == "FTDI" and f["serial"] == "A10K1234" and f["usb_id"] == "0403:6001", f"FTDI details from sysfs: {f}")
check(f["description"] == "FTDI FT232R USB UART", "FTDI: manufacturer + product")
check(f["used_by"] == ["Haas 2"] and not f["warnings"], "FTDI: already used by Haas 2, no warnings")

c = by_tty["ttyUSB1"]
check(c["path"] == os.path.join(dev, "cnc-fanuc"), "CH340: custom /dev/cnc-* name comes first")
check(c["chip"] == "WCH CH340/CH341" and c["serial"] == "", "CH340: chip named, no serial number")
check(len(c["warnings"]) == 1 and "USB socket" in c["warnings"][0], "CH340: warned the name follows the USB socket")
check(c["used_by"] == [], "a device-server machine's leftover device path doesn't count as in use")

for t in ("ttyACM0", "ttyUSB10"):
    x = by_tty[t]
    check(x["path"] == os.path.join(dev, t) and len(x["warnings"]) == 2 and x["chip"] == "",
          f"{t}: no names, no sysfs: raw node with both warnings")

a = serial_ports.scan(machines, "haas2", dev_root=dev, sys_root=sysfs)
check(next(x for x in a if x["tty"].endswith("ttyUSB0"))["used_by"] == [], "the machine being edited doesn't count as in use")
check(serial_ports.scan([], "", dev_root=os.path.join(root, "nope"), sys_root=sysfs) == [], "no /dev entries: empty list")

# ---- web -------------------------------------------------------------------
serial_ports.scan = functools.partial(serial_ports.scan, dev_root=dev, sys_root=sysfs)
config.set_admin_password_hash(generate_password_hash("correct-horse-1"))
app = create_app()
cl = app.test_client(); cl.environ_base["REMOTE_ADDR"] = "10.20.5.5"
BASE = "https://localhost"

r = cl.get(BASE + "/machines/serial-adapters")
check(r.status_code in (302, 401) or b"login" in r.data.lower(), "Rescan endpoint needs a login")

cl.get(BASE + "/login")
with cl.session_transaction(base_url=BASE) as s:
    tok = s["csrf"]
cl.post(BASE + "/login", data={"csrf": tok, "username": "admin", "password": "correct-horse-1"}, follow_redirects=True)

r = cl.get(BASE + "/machines/serial-adapters?machine=")
check(r.status_code == 200 and r.is_json and len(r.get_json()) == 4, f"Rescan returns the 4 adapters as JSON ({r.status_code})")

r = cl.get(BASE + "/machines/new")
html = r.get_data(as_text=True)
check('id="adapters-rescan"' in html and 'id="adapters"' in html, "form has the Rescan button and adapter list")
check(FTDI_ID in html and "A10K1234" in html, "form embeds the scanned adapters")
check("/machines/serial-adapters?machine=" in html, "form's Rescan URL points at the endpoint")
check("plugged into this server" in html and "plugged into the Pi" not in html, "USB option no longer says 'the Pi'")

# Adapter text comes from USB descriptors (anyone can program those): it must not break out of the script.
nasty = "</script><script>alert(1)</script>"
serial_ports.scan = lambda *a, **k: [{"tty": "/dev/ttyUSB0", "path": "/dev/ttyUSB0", "names": [], "chip": "",
                                      "description": nasty, "serial": nasty, "usb_id": "", "used_by": [nasty], "warnings": []}]
html = cl.get(BASE + "/machines/new").get_data(as_text=True)
check(nasty not in html and "alert(1)" in html, "USB descriptor text is escaped inside the page script")

print("ALL PASSED")
