#!/usr/bin/env bash
# Run once on a fresh Ubuntu server, as root:  bash deploy/setup.sh
# Safe to run again after an update.
set -euo pipefail
APP=/opt/market-making-detective
apt-get update -q && apt-get install -y -q python3-venv git chrony
id detective &>/dev/null || useradd --system --create-home --shell /usr/sbin/nologin detective
mkdir -p "$APP" && cp -r "$(cd "$(dirname "$0")/.." && pwd)"/. "$APP"/
python3 -m venv "$APP/.venv" && "$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
if [ ! -f /etc/detective.env ]; then
  printf 'ANTHROPIC_API_KEY=\nGITHUB_REPO=\nGITHUB_PRIVATE_REPO=\nGITHUB_TOKEN=\n' > /etc/detective.env
fi
chown root:detective /etc/detective.env && chmod 640 /etc/detective.env     # only root and the app can read your keys
chown -R detective:detective "$APP" && chmod 750 "$APP"                    # the publishing folder holds a token
cp "$APP"/deploy/*.service "$APP"/deploy/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now detective-recorder.service detective-nightly.timer detective-release.timer
systemctl restart detective-recorder.service
echo "Recording. Now put your keys in /etc/detective.env:  nano /etc/detective.env"
