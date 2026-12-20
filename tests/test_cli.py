"""punchtape.cli commands used from the shell: set-admin-password --stdin (the installer's
password step) and office-subnet (allow a VPN when the admin page can't be reached)."""
import os
import subprocess
import sys

from werkzeug.security import check_password_hash

from punchtape import config, render

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def cli(*args, stdin=""):
    return subprocess.run([sys.executable, "-m", "punchtape.cli", *args], input=stdin,
                          capture_output=True, text=True)


# --- set-admin-password --stdin ---------------------------------------------------
r = cli("set-admin-password", "--stdin", stdin="correct-horse-battery\n")
check(r.returncode == 0 and check_password_hash(config.admin_password_hash(), "correct-horse-battery"),
      "--stdin sets the password read from standard input")
r = cli("set-admin-password", "--stdin", stdin="short\n")
check(r.returncode == 1 and check_password_hash(config.admin_password_hash(), "correct-horse-battery"),
      "--stdin refuses a short password and keeps the old one")
r = cli("set-admin-password", "--stdin", "--generate")
check(r.returncode != 0, "--stdin and --generate can't be combined")

# --- office-subnet ----------------------------------------------------------------
before = config.load()["office"]["allowed_subnets"]
r = cli("office-subnet", "--add", "192.168.2.7/24")
nets = config.load()["office"]["allowed_subnets"]
check(r.returncode == 0 and nets == before + ["192.168.2.0/24"], f"--add normalises and appends ({nets})")
check("192.168.2.0/24" in open(os.path.join(render.GENERATED_DIR, "nftables.conf")).read(),
      "...and the firewall is re-rendered with it")
check("192.168.2.0/24" in open(os.path.join(render.GENERATED_DIR, "smb-office.conf")).read(),
      "...and the office share's hosts allow")
r = cli("office-subnet", "--add", "192.168.2.0/24")
check(r.returncode == 0 and config.load()["office"]["allowed_subnets"].count("192.168.2.0/24") == 1,
      "adding it again changes nothing")
r = cli("office-subnet", "--list")
check("192.168.2.0/24" in r.stdout, "--list shows it")
r = cli("office-subnet", "--add", "not-a-subnet")
check(r.returncode == 1 and "not a valid subnet" in r.stderr, "a bad subnet is refused")
r = cli("office-subnet", "--remove", "192.168.2.0/24")
check(r.returncode == 2 and "locked out" in r.stderr and "192.168.2.0/24" in config.load()["office"]["allowed_subnets"],
      "--remove without --yes warns about lockout and changes nothing")
r = cli("office-subnet", "--remove", "192.168.2.0/24", "--yes")
check(r.returncode == 0 and config.load()["office"]["allowed_subnets"] == before, "--remove --yes takes it out")
for n in before[1:]:
    cli("office-subnet", "--remove", n, "--yes")
r = cli("office-subnet", "--remove", before[0], "--yes")
check(r.returncode == 1 and config.load()["office"]["allowed_subnets"] == before[:1],
      "the last allowed subnet can't be removed (that would lock everyone out)")

print("ALL PASSED" if not fails else f"{len(fails)} FAILED", flush=True)
sys.exit(1 if fails else 0)
