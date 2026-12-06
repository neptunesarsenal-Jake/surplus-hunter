#!/bin/bash
set -e
MIN=${MIN:-200}
MAX=${MAX:-2600}
cd "$(dirname "$0")"
echo "============================================"
echo " SURPLUS HUNTER PLAYWRIGHT - DEPLOY"
echo " Price: $MIN-$MAX - Email only"
echo "============================================"
USER_NAME=$(whoami)
WORK_DIR=$(pwd)
echo "[1/6] Installing Python + Chromium deps..."
sudo apt update
sudo apt install -y python3 python3-pip python3-venv unzip curl git \
  libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 libcups2 \
  libdrm2 libxcb1 libxkbcommon0 libatspi2.0-0 libx11-6 libxcomposite1 \
  libxdamage1 libxext6 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2
echo "[2/6] Venv + deps..."
if [ ! -d .venv ]; then python3 -m venv .venv; fi
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
echo "[3/6] Playwright Chromium..."
playwright install --with-deps chromium
echo "[4/6] .env - Email keys..."
if [ ! -f .env ]; then touch .env; fi
ask() {
  local key=$1 prompt=$2
  local val=$(grep "^$key=" .env | cut -d'=' -f2-)
  if [ -z "$val" ] && [ -n "${!key}" ]; then val="${!key}"; fi
  if [ -z "$val" ]; then read -p "$prompt: " val; fi
  if [ -n "$val" ]; then grep -v "^$key=" .env > .env.tmp || true; mv .env.tmp .env; echo "$key=$val" >> .env; echo "  Set $key"; fi
}
ask SMTP_USER "Gmail address (for alerts)"
ask SMTP_PASS "Gmail App Password - 16 chars from myaccount.google.com/apppasswords"
ask ALERT_EMAIL "Alert email (where to send deals)"
ask OPENAI_API_KEY "OpenAI Key (optional, Enter to skip)"
set -a; source .env; set +a
if [ -z "$ALERT_EMAIL" ]; then echo "ALERT_EMAIL=$SMTP_USER" >> .env; fi
echo "[5/6] Test run - GunBroker via Playwright..."
python3 hunter.py --once --min $MIN --max $MAX --no-ai --query "Mauser" || echo "Test run had errors, continuing..."
python3 hunter.py --test-email || echo "Email test failed - check SMTP_PASS is App Password"
echo "[6/6] systemd service (runs on boot)..."
ENV_LINES=""
while IFS='=' read -r k v; do if [ -n "$k" ] && [ -n "$v" ]; then ENV_LINES="$ENV_LINES\nEnvironment=$k=$v"; fi; done < .env
sudo tee /etc/systemd/system/hunter.service > /dev/null << EOF
[Unit]
Description=Surplus Hunter Playwright - DO + Email
After=network.target
[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$WORK_DIR
ExecStart=$WORK_DIR/.venv/bin/python $WORK_DIR/hunter.py --watch --min $MIN --max $MAX
Restart=always
RestartSec=10
Environment=PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
$ENV_LINES
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable hunter
sudo systemctl restart hunter
sleep 3
sudo systemctl status hunter --no-pager || true
echo "✅ DEPLOY DONE - Playwright watching $MIN-$MAX, emailing deals"
echo "Logs: sudo journalctl -u hunter -f"