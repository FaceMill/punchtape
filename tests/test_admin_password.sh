#!/bin/bash
# shellcheck disable=SC2034  # variables are used inside the eval'd check expressions
# host/reset-admin-password.sh (also the installer's password step) against a fake docker:
# the password is asked on the terminal and piped into the container, so it works when the
# output goes through tee -- the case where the container's own prompt couldn't be answered.
# `script` gives the run a real pseudo-terminal, as an SSH session does.
set -u
# A writable copy: with no terminal, the script reads and writes config/.
rm -rf /tmp/proj && mkdir -p /tmp/proj/config && cp -r /project/host /tmp/proj/
RESET=/tmp/proj/host/reset-admin-password.sh
fails=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

mkdir -p /tmp/bin
cat > /tmp/bin/docker <<'EOF'
#!/bin/bash
echo "$*" >> /tmp/docker.args
cat > /tmp/docker.stdin
EOF
chmod +x /tmp/bin/docker
export PATH=/tmp/bin:$PATH
reset_fake() { rm -f /tmp/docker.args /tmp/docker.stdin /tmp/out; }
on_tty() {  # $1: what is typed; $2: command line, run on a pseudo-terminal
    printf '%b' "$1" | script -qec "$2" /dev/null >/tmp/tty.log 2>&1
}

reset_fake
on_tty 'correct-horse-battery\ncorrect-horse-battery\n' "bash $RESET 2>&1 | tee /tmp/out"
check "through tee: the password typed on the terminal reaches the container" \
      '[ "$(cat /tmp/docker.stdin)" = correct-horse-battery ]'
check "...via docker compose run -T (no terminal needed in the container) --stdin" \
      'grep -q -- "compose run -T --rm --no-deps punchtape-admin python -m punchtape.cli set-admin-password --stdin" /tmp/docker.args'
check "...and it isn't in the tee'd log" '! grep -q correct-horse /tmp/out'
check "the lockout note is shown for a reset" 'grep -q "locks that computer out" /tmp/out'

reset_fake
on_tty 'short\ncorrect-horse-battery\ncorrect-horse-battery\n' "bash $RESET"
check "too short: asked again, then set" \
      'grep -q "at least 10" /tmp/tty.log && [ "$(cat /tmp/docker.stdin)" = correct-horse-battery ]'

reset_fake
on_tty 'correct-horse-1\nwrong-horse-111\ncorrect-horse-2\nwrong-horse-222\ncorrect-horse-3\nwrong-horse-333\n' \
       "bash $RESET; echo rc=\$? > /tmp/rc"
check "three mismatches: nothing set, fails" '[ ! -f /tmp/docker.args ] && grep -q "rc=1" /tmp/rc && grep -q "do not match" /tmp/tty.log'

reset_fake
PUNCHTAPE_INSTALL=1 on_tty 'correct-horse-battery\ncorrect-horse-battery\n' "bash $RESET"
check "from the installer: no lockout note" '[ -s /tmp/docker.stdin ] && ! grep -q "locks that computer out" /tmp/tty.log'

# --- no terminal at all (ssh without -t, a script) ------------------------------------
reset_fake
setsid bash "$RESET" </dev/null >/tmp/out 2>&1; rc=$?
check "no terminal, manual reset: refuses (exit 1), sets nothing" \
      '[ $rc -eq 1 ] && [ ! -f /tmp/docker.args ] && grep -q "No terminal" /tmp/out'

reset_fake
echo '{"password_hash": "existing"}' > /tmp/proj/config/admin.json
PUNCHTAPE_INSTALL=1 setsid bash "$RESET" </dev/null >/tmp/out 2>&1; rc=$?
check "no terminal, install re-run: the existing password is kept, nothing sent to the container" \
      '[ $rc -eq 0 ] && [ ! -f /tmp/docker.args ] && grep -q "keeping the existing" /tmp/out'

reset_fake
rm -f /tmp/proj/config/admin.json /tmp/proj/config/initial-admin-password
PUNCHTAPE_INSTALL=1 setsid bash "$RESET" </dev/null 2>&1 | tee /tmp/out >/dev/null; rc=${PIPESTATUS[0]}
pw=$(cat /tmp/proj/config/initial-admin-password 2>/dev/null)
check "no terminal, first install: a random password in a root-only file" \
      '[ $rc -eq 0 ] && [ ${#pw} -ge 12 ] && [ "$(stat -c %a /tmp/proj/config/initial-admin-password)" = 600 ]'
check "...the same password is set in the container (--stdin)" \
      '[ "$(cat /tmp/docker.stdin)" = "$pw" ] && grep -q -- "--stdin" /tmp/docker.args'
check "...and it is NOT printed (so not in a tee'd install log); the file is named instead" \
      '! grep -qF -- "$pw" /tmp/out && grep -q "initial-admin-password" /tmp/out'

reset_fake
bash "$RESET" --generate </dev/null >/dev/null 2>&1
check "--generate still works" 'grep -q -- "set-admin-password --generate" /tmp/docker.args'
check "bad option refused" '! bash "$RESET" --bogus >/dev/null 2>&1'

[ $fails -eq 0 ] && echo "ALL PASSED" || { echo "$fails FAILED"; exit 1; }
