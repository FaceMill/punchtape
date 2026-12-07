# Ghost backup of a Siemens 840D PCU 50 to PunchTape

The PCU 50's hard-disk backup doesn't run in Windows XP. It boots the **DOS service
menu** and uses the old **DOS network client**. Windows XP on the same PCU connects
without any of this; the DOS client needs three things XP doesn't.

## Why it fails out of the box

| What the DOS client does | Effect | Fix |
|---|---|---|
| Finds the server **by name only**. Given `192.168.50.1`, it broadcasts a lookup for a server *named* "192.168.50.1" | No reply; it never tries to log in | Server name **`CNCSRV`**, and name lookup turned on on the Pi |
| Speaks only the **LANMAN** protocols (older than NT1) | The Pi answers "no acceptable protocol" and closes the connection | "Allow the DOS network client" on the machine |
| Logs in with a **LAN Manager** password hash | The Pi stores only NT hashes, so the login fails | The same setting stores an LM hash for this machine only |

## Pi: once

1. PunchTape **v0.10 or later**: `cd /opt/punchtape` (older installs: `/opt/cnc-server`), then `sudo ./host/update.sh`.
2. Name lookup on: `ENABLE_NMBD=yes` in `.env`, then `sudo docker compose up -d samba-cnc`.
   Check: `sudo docker exec samba-cnc nmblookup -U 192.168.50.1 CNCSRV` → `192.168.50.1 CNCSRV<00>`.
3. Admin page → **Machines → the PCU 50 → Edit → tick "Allow the DOS network client" → Save.**
   Check: `sudo docker logs samba-cnc 2>&1 | grep "DOS network client"`.

## PCU: Ghost network settings in the service menu

| Setting | Value |
|---|---|
| PCU IP address | **The same as in Windows** (the IP saved for the machine, e.g. `192.168.50.13`) |
| Subnet mask | `255.255.255.0` |
| Server / computer name | **`CNCSRV`**, not the IP address |
| Share | the machine name, e.g. `siemens1` |
| User / password | the machine name and its password (shown on the machine's page) |
| Workgroup / domain | as on the machine's page (default `WORKGROUP`); **domain logon off** |
| Image file name | **8.3** (DOS), e.g. `PCU50_01.GHO` |

## If it doesn't connect

On the Pi, run `sudo tcpdump -ni eth1 host <PCU IP>` (install it with `sudo apt-get install -y tcpdump`), then start the connection again.

| What you see | Cause |
|---|---|
| Nothing at all | PCU not on the network: cable, link light, IP or mask in the Ghost settings |
| Port 137 broadcasts, no answer from `.1` | Wrong server name, `ENABLE_NMBD` off, or the PCU's IP isn't the one saved on the admin page |
| Port 139 opens, Pi closes it at once | "Allow the DOS network client" isn't on (or the Pi isn't on v0.10 or later) |
| Port 139 session, then a login error | Password, or the user isn't the machine name. Check `sudo docker logs --since 5m samba-cnc` |

## Limitations

- **Weak security.** LAN Manager is easily cracked. Only this machine's login accepts it, only from its IP, only on the
  CNC switch. Turn the setting off when you aren't taking backups.
- **Passwords aren't case-sensitive** for the DOS client (Windows XP's login still is). At most 14 characters.
- **The PCU's IP must match** the one saved on the admin page. The firewall ignores any other address.
- **Name lookup is a broadcast.** A plain switch between the PCU and the Pi is fine: switches pass broadcasts on
  without decoding them. A router, or a managed switch with separate VLANs or port isolation, blocks it.
  Workaround: an `LMHOSTS` entry `192.168.50.1 CNCSRV` in the DOS network client (untested).
- **Tested so far:** the backup connection, on the real PCU (with the setting applied by hand before v0.10). v0.10 is
  tested against real Samba with a LANMAN-only client, not yet on the PCU. **Restore over the network is untested.**
- **Disk space and visibility.** Images go into the machine's folder on the Pi, so office users can see them.
  Deleted images stay in the recycle folder until it is emptied.
