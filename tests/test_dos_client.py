"""DOS network client (PCU 50 Ghost backup boot): opt-in per machine, only for the PCU 50 type.
When on, the CNC Samba config allows LANMAN dialects and LAN Manager logins, and only that
machine's account gets a LAN Manager hash."""
import os
from werkzeug.security import generate_password_hash
from punchtape import config, create_app, render
from punchtape.ntlm import des_encrypt_block, lm_hash

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def rejected(site):
    try:
        config.validate(site)
    except ValueError as e:
        return str(e)
    return None


# Known answers: FIPS DES example, LM hashes as stored by Samba's own smbpasswd.
check(des_encrypt_block(bytes.fromhex("133457799BBCDFF1"), bytes.fromhex("0123456789ABCDEF")).hex().upper()
      == "85E813540F0AB405", "DES known answer")
for pw, want in [("Pass123", "4FB7D301186E0EB3AAD3B435B51404EE"), ("password", "E52CAC67419A9A224A3B108F3FA6CB6D"),
                 ("PASSWORD", "E52CAC67419A9A224A3B108F3FA6CB6D"), ("", "AAD3B435B51404EEAAD3B435B51404EE"),
                 ("!~Ab3456789xyz", lm_hash("!~AB3456789XYZ"))]:
    check(lm_hash(pw) == want, f"LM hash of {pw!r}")


def files(site):
    out = render.render_all(site)
    users = {line.split()[0]: line.split()[1:] for line in out["cnc-users.txt"][0].splitlines()}
    return out["smb-cnc.conf"][0], users


site = config.load()
conf, users = files(site)
check("server min protocol = NT1" in conf and "lanman auth" not in conf, "off by default: NT1, no LANMAN")
check(all(len(h) == 1 for h in users.values()), "off by default: no LAN Manager hashes")

pcu = config.find_machine(site, "siemens1")
pcu["dos_client"] = True
config.save(site)
conf, users = files(config.load())
check("server min protocol = LANMAN1" in conf and "lanman auth = yes" in conf, "on: LANMAN1 + lanman auth")
check("ntlm auth = ntlmv1-permitted" in conf, "on: NTLM settings for the others unchanged")
check(users["siemens1"] == [render.nt_hash(pcu["password"]), lm_hash(pcu["password"])], "on: PCU account has NT + LM hash")
check(all(len(h) == 1 for n, h in users.items() if n != "siemens1"), "on: other accounts still NT hash only")

bad = config.load()
config.find_machine(bad, "haas1")["dos_client"] = True
check("only for" in (rejected(bad) or ""), "rejected on a non-PCU 50 machine")
bad = config.load()
for v in ("yes", 1, 0):
    bad = config.load()
    config.find_machine(bad, "siemens1")["dos_client"] = v
    check(rejected(bad) is not None, f"rejected when not true/false: {v!r}")

# Web form: checkbox saved for the PCU 50, ignored for other types, steps shown on the machine page.
config.set_admin_password_hash(generate_password_hash("correct-horse-1"))
c = create_app().test_client()
BASE = "https://localhost"


def post(path, **data):
    c.get(BASE + "/login")
    with c.session_transaction(base_url=BASE) as s:
        data.setdefault("csrf", s["csrf"])
    return c.post(BASE + path, data=data, follow_redirects=True)


post("/login", username="admin", password="correct-horse-1")
check('name="dos_client"' in c.get(BASE + "/machines/siemens1/edit").get_data(as_text=True), "form has the checkbox")
page = c.get(BASE + "/machines/siemens1").get_data(as_text=True)
check("CNCSRV" in page and "is <strong>allowed</strong>" in page, "machine page: Ghost steps with CNCSRV")

post("/machines/siemens1/edit", label="Siemens 840D", type="siemens-840d-pcu50", ip="192.168.50.13", password="")
check(config.find_machine(config.load(), "siemens1")["dos_client"] is False, "unticked: saved off")
check("is <strong>off</strong>" in c.get(BASE + "/machines/siemens1").get_data(as_text=True), "machine page: says off")
post("/machines/siemens1/edit", label="Siemens 840D", type="siemens-840d-pcu50", ip="192.168.50.13", password="",
     dos_client="on")
check(config.find_machine(config.load(), "siemens1")["dos_client"] is True, "ticked: saved on")

post("/machines/haas1/edit", label="Haas #1", type="haas-classic", ip="192.168.50.11", password="", dos_client="on")
check("dos_client" not in config.find_machine(config.load(), "haas1"), "ignored for a Haas")
check("lanman auth = yes" in open(render.path("smb-cnc.conf")).read(), "generated config written with LANMAN")

print("ALL PASSED" if not fails else f"{len(fails)} FAILED", flush=True)
os._exit(1 if fails else 0)
