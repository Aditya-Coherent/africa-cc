#!/usr/bin/env bash
# CoherentConnect — EC2 bootstrap script
# Run ONCE on a fresh Ubuntu 24.04 LTS instance.
#
# Usage (from your laptop):
#   scp -i cc-deploy.pem deploy/bootstrap.sh ubuntu@<EIP>:/tmp/
#   ssh -i cc-deploy.pem ubuntu@<EIP> "sudo bash /tmp/bootstrap.sh"
#
# What it does:
#   1. Installs Docker Engine + compose plugin
#   2. Installs fail2ban (SSH brute-force protection)
#   3. Enables unattended-upgrades (OS security patches)
#   4. Configures swap (2 GB) — helps Playwright headroom on 4 GB boxes
#   5. Clones the repo to /opt/coherentconnect
#   6. Creates a systemd unit so the stack comes back up after reboots
#
# After this runs, you'll:
#   - Put your real .env at /opt/coherentconnect/deploy/.env
#   - Run: sudo systemctl start coherentconnect

set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Aditya-Coherent/sales-agent-draft-.git}"
REPO_BRANCH="${REPO_BRANCH:-6.33-pm}"   # live branch — only this one deploys
APP_DIR="/opt/coherentconnect"
DEPLOY_USER="ubuntu"

if [[ $EUID -ne 0 ]]; then
    echo "❌ Run with sudo"
    exit 1
fi

echo "▶ Updating apt…"
apt-get update -y
apt-get upgrade -y

echo "▶ Installing base packages…"
apt-get install -y \
    ca-certificates curl gnupg lsb-release \
    fail2ban unattended-upgrades \
    git jq

echo "▶ Installing Docker Engine + compose plugin…"
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
    https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

usermod -aG docker "$DEPLOY_USER"

echo "▶ Enabling automatic security updates…"
dpkg-reconfigure -plow unattended-upgrades || true
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF

echo "▶ Starting fail2ban…"
systemctl enable --now fail2ban

echo "▶ Creating 2 GB swap (safety net for Playwright)…"
if ! swapon --show | grep -q /swapfile; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    echo "/swapfile none swap sw 0 0" >>/etc/fstab
fi

echo "▶ Cloning repo to $APP_DIR…"
if [[ -z "$REPO_URL" ]]; then
    echo "⚠  REPO_URL not set. Skipping clone."
    echo "   Run manually:  sudo -u $DEPLOY_USER git clone <url> $APP_DIR"
else
    if [[ -d "$APP_DIR/.git" ]]; then
        echo "   Repo already exists, pulling latest…"
        sudo -u "$DEPLOY_USER" git -C "$APP_DIR" fetch origin
        sudo -u "$DEPLOY_USER" git -C "$APP_DIR" reset --hard "origin/$REPO_BRANCH"
    else
        sudo -u "$DEPLOY_USER" git clone -b "$REPO_BRANCH" "$REPO_URL" "$APP_DIR"
    fi
fi

echo "▶ Installing systemd unit for auto-start on reboot…"
cat >/etc/systemd/system/coherentconnect.service <<EOF
[Unit]
Description=CoherentConnect docker-compose stack
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$APP_DIR/deploy
ExecStart=/usr/bin/docker compose up -d --remove-orphans
ExecStop=/usr/bin/docker compose down
ExecReload=/usr/bin/docker compose up -d --build --remove-orphans
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable coherentconnect.service
# Do NOT start it yet — waits until .env is in place

cat <<EOF

✅ Bootstrap complete.

Next steps:
  1. Copy your production env file:
       sudo cp /path/to/your/.env $APP_DIR/deploy/.env
       sudo chmod 600 $APP_DIR/deploy/.env
       sudo chown $DEPLOY_USER:$DEPLOY_USER $APP_DIR/deploy/.env

  2. Start the stack:
       sudo systemctl start coherentconnect

  3. Watch logs:
       cd $APP_DIR/deploy && docker compose logs -f

  4. Visit: https://<your-DOMAIN-from-env>

EOF
