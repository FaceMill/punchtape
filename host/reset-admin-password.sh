#!/bin/bash
# Reset the admin page password (user 'admin'). Needs a login on the Pi itself (keyboard,
# SSH or Pi Connect) with sudo: that is the proof of who you are, so there is no reset link
# on the web page. Every browser that was logged in is logged out. host/install.sh uses it too.
#
#   sudo ./host/reset-admin-password.sh             type a new password (at least 10 characters)
#   sudo ./host/reset-admin-password.sh --generate  set a random password and print it
#
# The password is asked here, on the terminal (/dev/tty), and piped into the container:
# "docker compose run" gets no terminal when the output goes through a pipe, e.g.
# "sudo ./host/install.sh | tee install.log", and its own prompt then can't be answered.
set -euo pipefail

PROJECT_DIR=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_DIR"

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo: sudo $0 $*" >&2
    exit 1
fi
case "${1:-}" in
    ""|--generate) ;;
    *) echo "Usage: sudo $0 [--generate]" >&2; exit 1 ;;
esac

set_password() {  # stdin: the password
    docker compose run -T --rm --no-deps punchtape-admin python -m punchtape.cli set-admin-password --stdin
}
generate() {
    docker compose run -T --rm --no-deps punchtape-admin python -m punchtape.cli set-admin-password --generate </dev/null
}

if [ "${1:-}" = --generate ]; then
    generate
elif ! { : </dev/tty; } 2>/dev/null; then
    # No terminal at all (run from a script or a service): a random one, printed.
    echo "No terminal to type a password on; setting a random one."
    generate
else
    done_=no
    for _ in 1 2 3; do
        IFS= read -rs -p "New admin password (at least 10 characters): " pw </dev/tty; echo >/dev/tty
        if [ ${#pw} -lt 10 ]; then
            echo "Use at least 10 characters." >/dev/tty; continue
        fi
        IFS= read -rs -p "Repeat: " pw2 </dev/tty; echo >/dev/tty
        if [ "$pw" != "$pw2" ]; then
            echo "Passwords do not match." >/dev/tty; continue
        fi
        printf '%s\n' "$pw" | set_password
        done_=yes; break
    done
    unset pw pw2
    if [ "$done_" != yes ]; then
        echo "No password set; run again: sudo ./host/reset-admin-password.sh" >&2
        exit 1
    fi
fi
[ -n "${PUNCHTAPE_INSTALL:-}" ] || \
    echo "After 5 wrong passwords the login page locks that computer out for 5 minutes; wait it out if it still refuses."
