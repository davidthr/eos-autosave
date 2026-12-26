#!/usr/bin/env bash
set -Eeuo pipefail
stage="undirbúningur"
trap 'rc=$?; echo "[Eos] VILLA · $stage · lína $LINENO · villukóði $rc" >&2; echo "Athugaðu journalctl -u eos-server -u nginx -n 30 --no-pager" >&2; exit "$rc"' ERR
step() { stage=$1; echo "[Eos] $stage"; }
step "1/6 Undirbý gagnamöppur"
cd /opt/eos-autosave
id eosbackup >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin eosbackup
install -d -m 700 -o eosbackup -g eosbackup /data /backups
step "2/6 Set upp Python-pakka"
python3 -m venv /opt/eos-venv
timeout 300 /opt/eos-venv/bin/pip install --disable-pip-version-check -r requirements.txt
step "3/6 Keyri próf"
/opt/eos-venv/bin/python -B -m unittest
/opt/eos-venv/bin/python -B check_web.py
step "4/6 Stilli þjónustur og HTTPS"
install -m 755 deploy/update.sh /usr/local/bin/eos-update
install -m 755 deploy/pair.sh /usr/local/bin/eos-pair
for script in server relay; do
  cat > "/etc/systemd/system/eos-$script.service" <<UNIT
[Unit]
Description=Eos Autosave $script
After=network-online.target
[Service]
User=eosbackup
WorkingDirectory=/opt/eos-autosave
Environment=EOS_LISTEN=127.0.0.1
Environment=EOS_REVISION=$(git rev-parse HEAD)
ExecStart=/opt/eos-venv/bin/python -Bu /opt/eos-autosave/$script.py
Restart=always
RestartSec=4
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=/data /backups -/mirror
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
UNIT
done
ip=$(ip -4 -o addr show dev eth0 scope global | awk 'NR==1 {split($4,a,"/"); print a[1]}')
[[ -n $ip ]] || { echo "[Eos] Vantar IPv4-fang á eth0. Athugaðu DHCP og netbrú." >&2; exit 1; }
if [[ ! -f /etc/nginx/eos.passwd ]]; then
  password=$(openssl rand -hex 16)
  printf '%s\n' "$password" | htpasswd -icB /etc/nginx/eos.passwd admin
  chown root:www-data /etc/nginx/eos.passwd
  chmod 640 /etc/nginx/eos.passwd
  printf 'Eos admin password (save now): %s\n' "$password"
fi
if [[ ! -f /etc/nginx/eos.crt ]]; then
  openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj /CN=eos-autosave \
    -addext "subjectAltName=IP:$ip" -keyout /etc/nginx/eos.key -out /etc/nginx/eos.crt
fi
# Debian enables its welcome page as the default listener on port 80.
default=/etc/nginx/sites-enabled/default
if [[ -L $default && $(readlink -f "$default") == /etc/nginx/sites-available/default ]]; then
  unlink "$default"
fi
install -m 644 deploy/eos.conf /etc/nginx/conf.d/eos.conf
nginx -t
install -m 644 deploy/eos-updater.service /etc/systemd/system/eos-updater.service
step "5/6 Endurræsi þjónustur"
systemctl daemon-reload
systemctl enable eos-server eos-relay nginx
systemctl restart eos-server eos-relay nginx
systemctl enable --now eos-updater
step "6/6 Prófa vefþjón, HTTP-tilvísun og HTTPS"
curl --max-time 5 --retry 8 --retry-connrefused -fsS http://127.0.0.1:8787/boards -o /dev/null
redirect=$(curl --max-time 5 -fsS -o /dev/null -w '%{http_code} %{redirect_url}' 'http://127.0.0.1/boards?test=1')
[[ $redirect == '308 https://127.0.0.1/boards?test=1' ]] || { echo "HTTP redirect check failed"; exit 1; }
code=$(curl --max-time 5 -ksS -o /dev/null -w '%{http_code}' https://127.0.0.1/)
[[ $code == 401 ]] || { echo "[Eos] HTTPS svaraði $code, bjóst við 401." >&2; exit 1; }
for unit in eos-server eos-relay nginx eos-updater; do systemctl is-active --quiet "$unit"; done
echo "[Eos] Uppsetning tókst · v$(cat VERSION) · $(git rev-parse --short HEAD)"
echo "https://$ip/ (admin)"
openssl x509 -in /etc/nginx/eos.crt -noout -fingerprint -sha256
