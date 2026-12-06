#!/bin/sh
# Real Samba with a rendered CNC config where siemens1 allows the DOS network client
# (PCU 50 Ghost backup boot). Runs in local/punchtape-samba; /gen holds the files
# rendered by punchtape-admin (siemens1 password Ghost1x, haas1 password Haas1x).
set -u
fails=0
check() {  # description, expected (ok|fail), command...
    what=$1 want=$2; shift 2
    if "$@" >/dev/null 2>&1; then got=ok; else got=fail; fi
    if [ "$got" = "$want" ]; then echo "PASS $what"; else echo "FAIL $what (got $got)"; fails=$((fails + 1)); fi
}

mkdir -p /etc/cnc /srv/cnc/siemens1 /srv/cnc/haas1
chown -R "$CNC_UID:$CNC_GID" /srv/cnc   # owned by cncfiles, as on the Pi
cp /gen/* /etc/cnc/
# Serve on loopback for the test client.
sed -i -e 's/interfaces = .*/interfaces = lo/' -e 's/hosts allow = .*/hosts allow = 127.0.0.1/' /etc/cnc/smb-cnc.conf
apt-get -qq update >/dev/null && apt-get -qq install -y smbclient >/dev/null 2>&1
SMB_ROLE=cnc /usr/local/bin/entrypoint.sh >/tmp/smbd.log 2>&1 &
# Wait for smbd to accept connections (users are created first), up to a minute.
i=0
until smbclient //127.0.0.1/haas1 -U haas1%Haas1x -m NT1 --option=clientminprotocol=NT1 -c exit >/dev/null 2>&1; do
    i=$((i + 1)); [ "$i" -ge 60 ] && { echo "FAIL smbd did not start"; cat /tmp/smbd.log; exit 1; }
    sleep 1
done

lm() { pdbedit -Lw | grep "^$1:" | cut -d: -f3; }
check "siemens1 has a LAN Manager hash" ok test "$(lm siemens1)" = 302458DE20C4CEA8AAD3B435B51404EE
check "haas1 has no LAN Manager hash" ok test "$(lm haas1)" = XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

# Deprecated options are the only way to make smbclient behave like the DOS client.
DOS="-m LANMAN1 --option=clientminprotocol=LANMAN1 --option=clientmaxprotocol=LANMAN2 --option=clientlanmanauth=yes --option=clientntlmv2auth=no --option=clientusespnego=no"
NT="-m NT1 --option=clientminprotocol=NT1 --option=clientntlmv2auth=no"
# shellcheck disable=SC2086  # option lists
{
check "LANMAN-only client: siemens1 logs in and writes" ok smbclient //127.0.0.1/siemens1 -U siemens1%Ghost1x $DOS -c "put /etc/hostname ghost.txt"
check "LANMAN-only client: password case doesn't matter" ok smbclient //127.0.0.1/siemens1 -U siemens1%GHOST1X $DOS -c ls
check "LANMAN-only client: wrong password refused" fail smbclient //127.0.0.1/siemens1 -U siemens1%wrong $DOS -c ls
check "LANMAN-only client: haas1 refused (option off)" fail smbclient //127.0.0.1/haas1 -U haas1%Haas1x $DOS -c ls
check "NT1/NTLMv1 (Haas Classic): haas1 still works" ok smbclient //127.0.0.1/haas1 -U haas1%Haas1x $NT -c ls
check "NT1/NTLMv1 (Windows XP): siemens1 still works" ok smbclient //127.0.0.1/siemens1 -U siemens1%Ghost1x $NT -c ls
check "SMB3: siemens1 still works" ok smbclient //127.0.0.1/siemens1 -U siemens1%Ghost1x -m SMB3 -c ls
check "SMB3: password stays case-sensitive" fail smbclient //127.0.0.1/siemens1 -U siemens1%ghost1x -m SMB3 -c ls
}
check "file written by the LANMAN client is there" ok test -f /srv/cnc/siemens1/ghost.txt

if [ "$fails" -eq 0 ]; then echo "ALL PASSED"; else echo "$fails FAILED"; exit 1; fi
