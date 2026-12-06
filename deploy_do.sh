#!/bin/bash
set -e
MIN=${MIN:-200}; MAX=${MAX:-2600}; REGION=${REGION:-nyc1}; SIZE=${SIZE:-s-1vcpu-2gb-50gb}; IMAGE=${IMAGE:-ubuntu-24-04-x64}; DROPLET_NAME=${DROPLET_NAME:-surplus-hunter-playwright}
while [[ $# -gt 0 ]]; do case $1 in --min) MIN="$2"; shift 2;; --max) MAX="$2"; shift 2;; --region) REGION="$2"; shift 2;; --size) SIZE="$2"; shift 2;; --name) DROPLET_NAME="$2"; shift 2;; *) shift;; esac; done
echo "SURPLUS HUNTER PLAYWRIGHT - DIGITALOCEAN - $MIN-$MAX - $REGION - $SIZE - Email"
if ! command -v doctl &> /dev/null; then echo "Install doctl: brew install doctl, then doctl auth init"; exit 1; fi
if ! doctl account get &> /dev/null; then echo "Run: doctl auth init"; exit 1; fi
doctl compute ssh-key list
read -p "Enter SSH Key ID (or Enter to create new): " KEY_ID
if [ -z "$KEY_ID" ]; then if [ ! -f ~/.ssh/id_ed25519 ]; then ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""; fi; KEY_ID=$(doctl compute ssh-key create "surplus-hunter-key" --public-key "$(cat ~/.ssh/id_ed25519.pub)" --format ID --no-header); fi
DROPLET_ID=$(doctl compute droplet create $DROPLET_NAME --region $REGION --size $SIZE --image $IMAGE --ssh-keys $KEY_ID --tag-names surplus-hunter-playwright --format ID --no-header)
echo "Droplet ID: $DROPLET_ID - waiting for IP..."; sleep 15
IP=""; for i in {1..20}; do IP=$(doctl compute droplet get $DROPLET_ID --format PublicIPv4 --no-header); if [ -n "$IP" ] && [ "$IP" != "0.0.0.0" ]; then break; fi; sleep 10; done
echo "IP: $IP"; echo "$IP" > .droplet_ip.txt; echo "$DROPLET_ID" > .droplet_id.txt
for i in {1..30}; do if ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 -i ~/.ssh/id_ed25519 root@$IP "echo ready" 2>/dev/null | grep -q ready; then echo "SSH ready"; break; fi; sleep 10; done
if [ ! -f surplus-hunter-playwright.zip ]; then zip -r surplus-hunter-playwright.zip . -x "*.git*" -x ".venv/*" -x "*.zip"; fi
scp -o StrictHostKeyChecking=no -i ~/.ssh/id_ed25519 surplus-hunter-playwright.zip root@$IP:/root/
ssh -o StrictHostKeyChecking=no -i ~/.ssh/id_ed25519 root@$IP "cd /root && apt update && apt install -y unzip && unzip -o surplus-hunter-playwright.zip -d surplus-hunter && cd surplus-hunter && chmod +x deploy.sh && echo Uploaded"
ssh -t -o StrictHostKeyChecking=no -i ~/.ssh/id_ed25519 root@$IP "cd /root/surplus-hunter && export SMTP_USER=\"$SMTP_USER\" SMTP_PASS=\"$SMTP_PASS\" ALERT_EMAIL=\"$ALERT_EMAIL\" OPENAI_API_KEY=\"$OPENAI_API_KEY\" && ./deploy.sh"
echo "✅ DONE - Droplet $DROPLET_NAME ($DROPLET_ID) IP $IP"
echo "SSH: ssh root@$IP | Logs: ssh root@$IP 'journalctl -u hunter -f' | Destroy: ./destroy_do.sh"