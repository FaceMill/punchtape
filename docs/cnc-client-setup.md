# Connecting the CNC machines

The admin page shows a **printable setup sheet** for each machine, with its exact IP,
share name, user name, and password (Machines → *machine* → **Print setup sheet**). Take it
to the machine. This page gives the general procedure.

> Setting numbers and menu paths are from general Haas/Siemens documentation.
> **Verify against the manual for your control and software version.**

Defaults: server `192.168.50.1`, mask `255.255.255.0`, no gateway (Haas Classic:
gateway `192.168.50.1`), workgroup `WORKGROUP`. Always connect **by IP**, not by name.

## Haas Classic control

Networking settings on the SETNG page (around settings 900–916):

| Setting                         | Value                               |
|---------------------------------|-------------------------------------|
| CNC Network Name                | short unique name, e.g. `HAAS1`     |
| Obtain Address Automatically    | OFF                                 |
| IP Address                      | from the setup sheet (e.g. 192.168.50.11) |
| Subnet Mask                     | 255.255.255.0                       |
| Default Gateway                 | `192.168.50.1` (the server): required, the Haas doesn't connect without it |
| DNS Server                      | blank, or `192.168.50.1` if the control refuses blank |
| Domain / Workgroup              | `WORKGROUP`                         |
| Remote Server Name              | `192.168.50.1`: the address, not a name |
| Remote Share Path               | share name, e.g. `HAAS1`            |
| User Name / Password            | from the setup sheet                |

The Haas keyboard has capitals only: type the share and user name in capitals (`HAAS1`);
the server accepts them. Passwords PunchTape makes up are capitals and digits, so they type as
shown; if you chose your own password for a Haas Classic, use only capitals and digits.

Press WRITE/ENTER after each value, then power-cycle the control. The share appears as the
network device in List Program. Open the settings again afterwards and check every value was
kept: a value that wasn't entered properly reverts to the old one.

A control that was on an office network before still has its old **Remote Server Name**
(a Windows PC's name), DNS servers, share path and login. On the CNC network it can't find
that server: it looks the name up in the old DNS, gives up, and shows **alarm 971 FAILED
LOAD** at power-up, or simply never connects. Write the old values down, then replace all of
them with the ones above: the server name and gateway with `192.168.50.1`, and the old DNS
servers cleared.
The control goes into *Drivers not Loaded* mode after the alarm, where the settings can be
changed. Avoid the restore-defaults key sequence at power-up unless nothing else works.

Troubleshooting:
- Alarm 971 at power-up, or no connection: see above. To see what the control does while it
  starts up, run on the server `sudo timeout 180 tcpdump -ni <CNC port> host <machine IP>` and
  power-cycle it:
  - DNS lookups (`... > x.x.x.x.53: A? NAME`) or name broadcasts to `192.168.50.255.137` with
    nothing to `192.168.50.1.445`: the Remote Server Name is still a name.
  - Traffic to `192.168.50.1.445` or `.139`: the network settings are right. If it still
    fails, check the share, user name and password.
- Admin page → Status: is the machine "reachable"? If not, check the cable, switch, and IP settings.
- Admin page → Logs → `samba-cnc`: look for authentication errors from the machine's IP.
- After the CNC file server restarts (adding, editing, or removing a machine), the Haas
  may need to reselect the network device or be power-cycled.

## Siemens Sinumerik 840D powerline, PCU 50 (Windows XP, HMI Advanced)

The PCU 50 has two network ports:
- **Eth 1, company network**: connect this to the CNC switch.
- **Eth 2, system network** (192.168.214.x): connects to the NCU and the machine
  control panel. **Do not change it.**

1. Exit to Windows with the service/OEM login.
2. Control Panel → Network Connections → **Eth 1** → TCP/IP properties:
   IP from the setup sheet (e.g. `192.168.50.13`), mask `255.255.255.0`, no gateway, no DNS.
3. In Explorer, choose Tools → Map Network Drive: drive `N:`, folder `\\192.168.50.1\siemens1`,
   tick **Reconnect at logon**, choose "Connect using a different user name", and enter
   `siemens1` with the password from the setup sheet.
4. Make the drive visible in HMI Advanced (Services area). The exact steps depend on
   the HMI version, so check the HMI Advanced commissioning manual. Restart the HMI.

Windows XP uses SMB1 with NTLMv1 by default, which the CNC side accepts. No registry
changes should be needed.

### Ghost backup over the network (service menu)

One-page version with troubleshooting: [GHOST-BACKUP.md](GHOST-BACKUP.md). The admin app's **Help** page has the same, with this server's values.

The PCU's hard-disk backup doesn't run in Windows: it boots the DOS service menu and
uses the old DOS network client. That client is different from Windows XP in two ways:

- It finds the server by **name only**. Given `192.168.50.1` it looks for a server
  *called* "192.168.50.1" and finds nothing. Use the server's CNC-side name `CNCSRV`, and
  set `ENABLE_NMBD=yes` in the server's `.env` (then `sudo docker compose up -d samba-cnc`)
  so the server answers to that name.
- It only speaks the LAN Manager protocols and logs in with a LAN Manager password
  hash. The server refuses both unless you allow them for this machine: **Machines →
  the PCU 50 → Edit → Allow the DOS network client**.

Then, in the Ghost network settings of the service menu:
- the PCU's IP: the same as in Windows (e.g. `192.168.50.13`), mask `255.255.255.0`
- server `CNCSRV`, share `siemens1`, user `siemens1` and its password
- workgroup/domain as on the machine's page in the admin app, no domain logon

LAN Manager is much weaker than NTLM. Only this machine's login accepts it, only from
its IP and only on the CNC switch; turn the option off when you don't need backups.
The password isn't case-sensitive for the DOS client (it still is for Windows XP).

## Other control types

The admin page has setup instructions for every supported control type
(Machines → *machine* → **Print setup sheet**, and **Help → Connecting each type of control**). In summary:

### Network share (SMB)
Haas NGC (Settings → Network / Net Share), Siemens 840D sl / 828D (Commissioning → HMI →
Logical drives), Heidenhain TNC (Program Management → Net → mount SMB), and Windows-based
controls (map a network drive in Windows). Server `192.168.50.1`, share = machine ID.

### FTP: FANUC with Data Server, FANUC embedded Ethernet, Mitsubishi, Brother
The machine is the FTP **client**; the server is the FTP host.

| FANUC screen / parameter            | Value                                     |
|-------------------------------------|-------------------------------------------|
| ETHPRM → COMMON: IP / mask / router | machine IP, 255.255.255.0, blank          |
| FTP TRANSFER (host 1): host / port  | `192.168.50.1` / `21`                     |
| User / password / login folder      | machine ID / from setup sheet / blank     |
| Parameter 20 (I/O channel)          | `5` = Data Server, `9` = embedded Ethernet |
| Data Server mode                    | FTP mode (to work directly on the server's folder) |

Screen names differ between 0i-D/F and 30i/31i/32i. Check the FANUC Ethernet
or Data Server manual. Active and passive FTP both work.

**Live status as well (FOCAS, read-only):** a FANUC with Ethernet can move programs over FTP and
still show its state on the Status page. Tick *Also show this control's live status over FOCAS* in
the machine's settings: the server reads mode, run state, alarms and the active program over FOCAS
(TCP 8193, the FOCAS2 screen on the control), and nothing is written to the CNC.

### FOCAS: FANUC with Ethernet (the server pushes and pulls programs)
Instead of the operator fetching files, the server writes and reads programs directly in CNC memory.
On the control: SYSTEM → ETHPRM → embedded port → COMMON (IP, mask, no router) and the **FOCAS2** screen
(TCP port 8193). Turn the program-protect key off to allow writing. O8000–O9999 may be protected by
parameter 3202. The machine's admin page shows the CNC status (with the control model, alarm text and
operator message) and its program directory, with *Send to CNC*, *Read*, and *Delete* buttons. The active
program can't be overwritten or deleted. On 30i/31i/32i and 0i-F the page browses the program folders
(`//CNC_MEM/USER/PATH1/` and below) and handles named programs (first line `<NAME>`) and 8-digit O-numbers.
Test a new control with a spare program number or a scratch folder first.

The FOCAS library is FANUC's software; see `focas/lib/README.md` about licensing.

### RS-232 serial DNC
For machines with no Ethernet port. The engine comes from serial-dnc: the server listens on each serial port all the time.
**[SERIAL-PORTS.md](SERIAL-PORTS.md)** covers adapters, null-modem wiring (including the jumpers that avoid
FANUC alarm 086), stable port names, and testing.

Connect each machine to a USB-to-RS-232 adapter on the server (FTDI chipset recommended) or to a serial device
server on the CNC switch (Moxa NPort in TCP Server mode, with its serial settings matching the control).

**Calling a program from the machine:** punch out a small program with `(SEND O1234)` in it
(`O9999 (SEND O1234)` then `M30`, between `%` lines). `SEND` takes a file name, a name without
extension, a program number, or `NEWEST` for the file that arrived last in the machine's folder.
Within the send delay, switch the control to DNC/Remote/Tape and press Cycle Start; the server
streams the file as it runs. The admin page's **Help → Loading and saving programs** has the full
operator instructions.

- **Saving to the server:** punch out any other program. It's saved to `<machine>/received/O<number>_<date-time>.nc`.
- **Abort:** reset the control and punch the call program again, or press *Cancel send* on the machine's page.
- **Manual send:** each program on the machine's page has a *Send* button with its own delay.

Fanuc (0i/16i/18i/21i/30i): 0020 = I/O channel (0); 0101 bit 0 = 1 (2 stop bits); 0102 = 0; 0103 = 10/11/12
(4800/9600/19200 baud). ISO code, 7 data bits, even parity, XON/XOFF.
Haas: settings 11 (baud), 12 (parity), 13 (stop bits), 14 = XON/XOFF, 37 (data bits), 55 (DNC from MDI) = ON.

## File names

Keep names short and plain for the older controls:
- Haas: `O` plus 5 digits, e.g. `O01234.NC`
- Siemens: `PARTNAME.MPF` (main program) and `SUBNAME.SPF` (subroutine), upper case
