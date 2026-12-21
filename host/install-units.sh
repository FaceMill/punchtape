#!/bin/bash
# Install or refresh PunchTape's systemd units: nightly backup, host health snapshot and
# the updater behind Settings -> Updates. Run by install.sh and by update.sh.
set -euo pipefail
PROJECT_DIR=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_DIR"

UNITS="punchtape-backup.service punchtape-backup.timer punchtape-health.service punchtape-health.timer
punchtape-update.service punchtape-update.timer punchtape-update.path"
for unit in $UNITS; do
    sed "s|@PROJECT_DIR@|$PROJECT_DIR|g" "host/systemd/$unit" > "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable --quiet --now punchtape-health.timer punchtape-backup.timer punchtape-update.timer punchtape-update.path
