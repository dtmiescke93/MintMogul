#!/bin/bash
# MintMogul on Oracle Cloud "Always Free" (Ubuntu 24.04, Ampere A1 recommended: 4 OCPU / 24 GB).
# Paste this whole file into: Create instance -> Show advanced options -> Management -> "Paste cloud-init script".
# Edit the three lines under SETTINGS first. Everything else is automatic (about 10-15 minutes after boot):
# Docker, the MintMogul image (MintMogul + MIDAS + Goldloop via ops/run_all.py), HTTPS with a free certificate
# on https://<your-ip-with-dashes>.sslip.io, automatic restarts, and an update script.
set -euo pipefail

# ===================== SETTINGS (edit these) =====================
PAY_TO="0xYOUR_PUBLIC_RECEIVING_ADDRESS"   # public address only, never a private key
OWNER_TOKEN="CHANGE-ME-to-a-long-password"  # your dashboard password
REPO="https://github.com/dtmiescke93/MintMogul.git"
# Optional keys, one NAME=value per line (see docs/ALL_KEYS.md). Leave empty to add later.
EXTRA='
'
# =================================================================

exec > /var/log/mintmogul-setup.log 2>&1
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y docker.io git curl netfilter-persistent iptables-persistent
systemctl enable --now docker

# Oracle's Ubuntu images block inbound traffic in iptables: open HTTP/HTTPS (the VCN security list must allow
# them too; see docs/DEPLOY_ORACLE.md).
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
netfilter-persistent save

IP=$(curl -fsS https://ifconfig.me || curl -fsS https://api.ipify.org)
HOST="$(echo "$IP" | tr . -).sslip.io"

mkdir -p /opt/mintmogul /srv/mintmogul-data /srv/caddy
git clone --depth 1 "$REPO" /opt/mintmogul/src
chown -R 1000:1000 /srv/mintmogul-data

cat > /opt/mintmogul/env <<EOF
MINTMOGUL_PAY_TO_EVM=$PAY_TO
MINTMOGUL_OWNER_TOKEN=$OWNER_TOKEN
MINTMOGUL_PUBLIC_URL=https://$HOST
MINTMOGUL_DATA=/data
PORT=8080
EOF
printf '%s\n' "$EXTRA" | grep -E '^[A-Z][A-Z0-9_]*=' >> /opt/mintmogul/env || true
chmod 600 /opt/mintmogul/env

cat > /opt/mintmogul/update.sh <<'EOF'
#!/bin/bash
# Pull the latest code, rebuild and restart (data on /srv/mintmogul-data is kept).
set -euo pipefail
cd /opt/mintmogul/src && git pull --ff-only
docker build -t mintmogul /opt/mintmogul/src
docker rm -f mintmogul 2>/dev/null || true
docker run -d --name mintmogul --restart unless-stopped --network mm \
  --env-file /opt/mintmogul/env -v /srv/mintmogul-data:/data mintmogul
EOF
chmod +x /opt/mintmogul/update.sh

docker network create mm || true
/opt/mintmogul/update.sh

# HTTPS front door (free Let's Encrypt certificate for the sslip.io name)
cat > /srv/caddy/Caddyfile <<EOF
$HOST {
    reverse_proxy mintmogul:8080
}
EOF
docker rm -f caddy 2>/dev/null || true
docker run -d --name caddy --restart unless-stopped --network mm -p 80:80 -p 443:443 \
  -v /srv/caddy/Caddyfile:/etc/caddy/Caddyfile -v /srv/caddy/data:/data caddy:2.8

# Daily update at 04:17 (picks up merged changes from GitHub; GitHub only stores the code)
echo "17 4 * * * root /opt/mintmogul/update.sh >> /var/log/mintmogul-update.log 2>&1" > /etc/cron.d/mintmogul-update
echo "MintMogul is starting at https://$HOST" > /opt/mintmogul/URL.txt
echo "done: https://$HOST"
