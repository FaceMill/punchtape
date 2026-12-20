"""Command-line setup used by host/install.sh.

    python -m punchtape.cli init [--office-subnet CIDR] [--force]
    python -m punchtape.cli render
    python -m punchtape.cli set-admin-password [--generate | --stdin]
    python -m punchtape.cli office-mode --hotspot SSID [--password PW] | --client [--office-subnet CIDR]
    python -m punchtape.cli companion --add NAME --port PORT [--note TEXT] | --remove NAME | --list
    python -m punchtape.cli office-subnet --add CIDR | --remove CIDR --yes | --list
"""
import argparse
import getpass
import sys

from werkzeug.security import generate_password_hash

from . import config, render, system


def cmd_init(args):
    if config.exists() and not args.force:
        print(f"{config.SITE_FILE} already exists; use --force to overwrite.")
        return 1
    subnet = args.office_subnet or system.interface_subnet(args.office_if)
    if not subnet:
        print(f"Could not detect the subnet of {args.office_if}; pass --office-subnet.", file=sys.stderr)
        return 1
    site = config.default_site(subnet, args.office_if, args.cnc_if)
    config.save(site)
    cmd_render(args)
    print(f"Created {config.SITE_FILE}. Office access allowed from {subnet}.")
    print("Machine share passwords (also shown in the web UI):")
    for m in site["machines"]:
        print(f"  {m['name']:<10} {m['ip']:<15} {m['password']}")
    return 0


def cmd_render(args):
    config.focas_token()  # the FOCAS bridge container mounts this file
    site = config.load()
    for m in site["machines"]:
        system.ensure_machine_dir(m["name"])
    changed = render.write_all(render.render_all(site))
    print("Rendered:", ", ".join(sorted(changed)) or "no changes")
    return 0


def cmd_office_mode(args):
    """Record whether the office side is the Pi's setup hotspot (host/setup-hotspot.sh runs
    the hotspot itself); re-renders the firewall and Samba config. The office addressing is
    kept, for when the Pi goes back to the office network."""
    site = config.load()
    office = site["office"]
    if args.hotspot:
        password = args.password or office.get("hotspot_password") or config.gen_password(12)
        office.update(hotspot=True, hotspot_ssid=args.hotspot, hotspot_password=password)
        if config.HOTSPOT_SUBNET not in office["allowed_subnets"]:
            office["allowed_subnets"].append(config.HOTSPOT_SUBNET)
        what = f"the setup hotspot '{args.hotspot}' ({config.HOTSPOT_SUBNET})"
    else:
        was_hotspot = office.get("hotspot")
        office["hotspot"] = False  # name and password are kept for the next time
        if was_hotspot:
            office["allowed_subnets"] = [s for s in office["allowed_subnets"] if s != config.HOTSPOT_SUBNET]
        detect = was_hotspot or not office["allowed_subnets"]  # back on the office network: allow its subnet
        subnet = args.office_subnet or (system.interface_subnet(office["interface"]) if detect else None)
        if subnet and subnet not in office["allowed_subnets"]:
            office["allowed_subnets"].append(subnet)
        if not office["allowed_subnets"]:
            print(f"Could not detect the subnet of {office['interface']}; pass --office-subnet.", file=sys.stderr)
            return 1
        what = f"the office network ({', '.join(office['allowed_subnets'])})"
    try:
        config.save(site)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    cmd_render(args)
    print(f"Office side: {what}.")
    return 0


def cmd_office_subnet(args):
    """Allow (or stop allowing) another office-side subnet, e.g. a VPN, and apply it to the
    running firewall and office share. The shell way to do what the Network page does, for
    when the admin page itself can't be reached from where you are."""
    site = config.load()
    nets = site["office"]["allowed_subnets"]
    if args.list:
        print("\n".join(f"  {n}" for n in nets))
        return 0
    try:
        cidr = str(config._subnet(args.add or args.remove, "Subnet"))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if args.add:
        if cidr in nets:
            print(f"{cidr} is already allowed.")
            return 0
        nets.append(cidr)
        what = f"Office access now allowed from {cidr}."
    else:
        if cidr not in nets:
            print(f"{cidr} isn't in the allowed list.", file=sys.stderr)
            return 1
        if not args.yes:
            # The Network page refuses to drop the subnet you're browsing from; here the
            # container can't see where the SSH session comes from, so the caller confirms.
            print(f"Removing {cidr} refuses new SSH, admin page and share connections from it.\n"
                  "If you're connected from that network, you'll be locked out. "
                  "Add --yes to remove it.", file=sys.stderr)
            return 2
        nets.remove(cidr)
        what = f"Office access from {cidr} removed."
    try:
        config.save(site)          # refuses an empty list
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    try:
        system.apply_site(site)
    except Exception as e:
        print(f"Saved, but applying it failed: {e}", file=sys.stderr)
        return 1
    print(what)
    return 0


def cmd_companion(args):
    """Open (or close) an office-side port for another app running on this Pi, and
    re-render the firewall. PunchTape does not start, stop or update that app; the port
    is all it manages. See docs/COMPANIONS.md."""
    site = config.load()
    companions = site["companions"]
    if args.list:
        if not companions:
            print("No companion apps. Add one with: punchtape companion --add NAME --port PORT")
        for c in companions:
            print(f"  {c['name']:<24} tcp/{c['port']}" + (f"  {c['note']}" if c.get("note") else ""))
        return 0
    if args.remove:
        if not any(c["name"] == args.remove for c in companions):
            print(f"No companion app called '{args.remove}'.", file=sys.stderr)
            return 1
        site["companions"] = [c for c in companions if c["name"] != args.remove]
        what = f"Closed the office-side port for '{args.remove}'."
    else:
        if args.port is None:
            print("--add needs --port.", file=sys.stderr)
            return 1
        entry = {"name": args.add, "port": args.port, "note": args.note or ""}
        # Re-adding a name replaces it, so changing a port is one command.
        site["companions"] = [c for c in companions if c["name"] != args.add] + [entry]
        what = f"Office PCs can reach '{args.add}' on tcp/{args.port}."
    try:
        config.save(site)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    # apply_site, not cmd_render: the rule has to reach the running firewall, not just
    # generated/nftables.conf. It checks the ruleset with `nft -c` before loading it.
    try:
        system.apply_site(site)
    except Exception as e:
        print(f"Saved, but applying the firewall failed: {e}", file=sys.stderr)
        return 1
    print(what)
    return 0


def cmd_set_admin_password(args):
    if args.generate:
        pw = config.gen_password(14)
        config.set_admin_password_hash(generate_password_hash(pw))
        print(f"Admin password set to: {pw}")
        print("Log in as 'admin' and change it under Account.")
        return 0
    if args.stdin:
        # host/reset-admin-password.sh asks on the host's terminal and pipes the password in:
        # "docker compose run" has no terminal when the installer's output goes through tee.
        pw = sys.stdin.readline().rstrip("\n")
        if len(pw) < 10:
            print("Use at least 10 characters.", file=sys.stderr)
            return 1
        config.set_admin_password_hash(generate_password_hash(pw))
        print("Admin password set. Log in as 'admin'.")
        return 0
    # Ask again on a typo instead of failing: the installer stops if this fails.
    for _ in range(3):
        pw = getpass.getpass("New admin password (at least 10 characters): ")
        if len(pw) < 10:
            print("Use at least 10 characters.", file=sys.stderr)
            continue
        if getpass.getpass("Repeat: ") != pw:
            print("Passwords do not match.", file=sys.stderr)
            continue
        config.set_admin_password_hash(generate_password_hash(pw))
        print("Admin password set. Log in as 'admin'.")
        return 0
    print("No password set; run: sudo host/reset-admin-password.sh", file=sys.stderr)
    return 1


def main():
    parser = argparse.ArgumentParser(prog="punchtape")
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("init")
    p.add_argument("--office-subnet")
    p.add_argument("--office-if", default="eth0")
    p.add_argument("--cnc-if", default="eth1")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)
    sub.add_parser("render").set_defaults(func=cmd_render)
    p = sub.add_parser("set-admin-password")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--generate", action="store_true", help="set a random password and print it")
    g.add_argument("--stdin", action="store_true", help="read the password from standard input (one line)")
    p.set_defaults(func=cmd_set_admin_password)
    p = sub.add_parser("companion", help="open an office-side port for another app on this Pi")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--add", metavar="NAME", help="name for the app, e.g. chatter")
    g.add_argument("--remove", metavar="NAME")
    g.add_argument("--list", action="store_true")
    p.add_argument("--port", type=int, help="the TCP port it listens on")
    p.add_argument("--note", help="what it is, shown by --list")
    p.set_defaults(func=cmd_companion)
    p = sub.add_parser("office-subnet", help="allow another office-side subnet (e.g. a VPN)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--add", metavar="CIDR")
    g.add_argument("--remove", metavar="CIDR")
    g.add_argument("--list", action="store_true")
    p.add_argument("--yes", action="store_true", help="confirm --remove (it can lock you out)")
    p.set_defaults(func=cmd_office_subnet)
    p = sub.add_parser("office-mode")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--hotspot", metavar="SSID")
    g.add_argument("--client", action="store_true")
    p.add_argument("--password", help="hotspot password (default: the saved one, else a new one)")
    p.add_argument("--office-subnet")
    p.set_defaults(func=cmd_office_mode)
    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
