"""USB serial adapters the container can see, for the machine form's adapter list.

Each adapter is one /dev/ttyUSB* or /dev/ttyACM* node. Its details come from sysfs
(/sys is mounted read-only in every container), so no udev access is needed. Its
names come from the symlinks pointing at it: /dev/cnc-* (custom udev names), then
/dev/serial/by-id (follows the adapter), then /dev/serial/by-path (follows the USB
socket). See docs/SERIAL-PORTS.md.
"""
import glob
import os

# Linux driver name -> chip family shown in the list
DRIVERS = {"ftdi_sio": "FTDI", "pl2303": "Prolific PL2303", "ch341-uart": "WCH CH340/CH341", "ch341": "WCH CH340/CH341",
           "cp210x": "Silicon Labs CP210x", "cdc_acm": "USB modem class (ACM)"}


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _usb_info(sys_root, tty):
    """Vendor, product, serial number and driver of the USB device behind a tty."""
    dev = os.path.join(sys_root, "class", "tty", tty, "device")
    driver = os.path.basename(os.path.realpath(os.path.join(dev, "driver"))) if os.path.exists(os.path.join(dev, "driver")) else ""
    # Walk up from the interface to the USB device, the first parent with idVendor.
    path = os.path.realpath(dev)
    for _ in range(6):
        if os.path.isfile(os.path.join(path, "idVendor")):
            return {"vendor_id": _read(os.path.join(path, "idVendor")), "product_id": _read(os.path.join(path, "idProduct")),
                    "manufacturer": _read(os.path.join(path, "manufacturer")), "product": _read(os.path.join(path, "product")),
                    "serial": _read(os.path.join(path, "serial")), "driver": driver}
        path = os.path.dirname(path)
    return {"vendor_id": "", "product_id": "", "manufacturer": "", "product": "", "serial": "", "driver": driver}


def _links(pattern):
    """{real tty path: [symlink, ...]} for the symlinks matching a glob."""
    out = {}
    for link in sorted(glob.glob(pattern)):
        out.setdefault(os.path.realpath(link), []).append(link)
    return out


def scan(machines=(), current="", dev_root="/dev", sys_root="/sys"):
    """List the adapters, each with the name to use and which machine already has it.

    machines: the site's machine list; current: the machine being edited (not "in use").
    """
    custom = _links(os.path.join(dev_root, "cnc-*"))
    by_id = _links(os.path.join(dev_root, "serial", "by-id", "*"))
    by_path = _links(os.path.join(dev_root, "serial", "by-path", "*"))
    used = {}
    for m in machines:
        s = m.get("serial") or {}
        if m.get("name") != current and s.get("transport", "usb") == "usb" and s.get("device"):
            used.setdefault(os.path.realpath(s["device"]), []).append(m.get("label") or m.get("name"))

    adapters = []
    ttys = glob.glob(os.path.join(dev_root, "ttyUSB*")) + glob.glob(os.path.join(dev_root, "ttyACM*"))
    for tty_path in sorted(ttys, key=lambda p: (p.rstrip("0123456789"), int("0" + p[len(p.rstrip("0123456789")):]))):
        real = os.path.realpath(tty_path)
        tty = os.path.basename(tty_path)
        info = _usb_info(sys_root, tty)
        names = custom.get(real, []) + by_id.get(real, []) + by_path.get(real, [])
        warnings = []
        if not by_id.get(real):
            warnings.append("No serial number, so the name follows the USB socket: keep it in the same socket.")
        if not names:
            warnings.append("No stable name: it may change after a reboot or replug.")
        adapters.append({
            "tty": tty_path,
            "path": names[0] if names else tty_path,  # the name to use
            "names": names,
            "chip": DRIVERS.get(info["driver"], info["driver"]),
            "description": " ".join(x for x in (info["manufacturer"], info["product"]) if x),
            "serial": info["serial"],
            "usb_id": f"{info['vendor_id']}:{info['product_id']}" if info["vendor_id"] else "",
            "used_by": used.get(real, []),
            "warnings": warnings,
        })
    return adapters
