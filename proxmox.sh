#!/usr/bin/env bash
set -Eeuo pipefail
trap 'rc=$?; echo "[PVE] Villa við uppsetningu CT ${id:-?} í línu $LINENO (kóði $rc)." >&2; exit "$rc"' ERR
repo=https://github.com/davidthr/eos-autosave.git
command -v pct >/dev/null || { echo "Run on a Proxmox VE host as root"; exit 1; }
[[ $EUID == 0 ]]
if [[ $# == 2 && $1 == --repair && $2 =~ ^[1-9][0-9]{2,8}$ ]]; then
  id=$2
  echo "[PVE] Klára uppsetningu í CT $id"
  [[ $(pct status "$id") == "status: running" ]] || { echo "CT $id er ekki í gangi"; exit 1; }
  pct exec "$id" -- bash -ec '
    . /etc/os-release
    [[ $ID == debian && $EUID == 0 ]] || { echo "Þarf Debian og root"; exit 1; }
    for path in /opt/eos-autosave /etc/systemd/system/eos-server.service /etc/nginx/conf.d/eos.conf /opt/eos-venv /data /backups; do
      if [[ -e $path || -L $path ]]; then
        echo "Stöðvað. $path er þegar til. Athugaðu uppsetninguna áður en haldið er áfram." >&2
        exit 1
      fi
    done
  '
elif [[ $# == 0 ]]; then
  id=${CTID:-$(pvesh get /cluster/nextid)}
  storage=${STORAGE:-local-lvm}
  templates=${TEMPLATES:-local}
  bridge=${BRIDGE:-vmbr0}
  [[ $id =~ ^[1-9][0-9]{2,8}$ ]]
  echo "Creating unprivileged CT $id on $storage ($bridge, DHCP)"
  pveam update
  template=$(pveam available --section system | awk '$2 ~ /^debian-13-standard_.*_amd64.tar.zst$/ {print $2}' | sort -V | tail -1)
  [[ -n $template ]] || { echo "No Debian 13 template"; exit 1; }
  pveam download "$templates" "$template"
  pct create "$id" "$templates:vztmpl/$template" --unprivileged 1 --hostname eos-autosave \
    --rootfs "$storage:${DISK_GB:-32}" --cores 2 --memory 1024 --swap 512 --onboot 1 \
    --net0 "name=eth0,bridge=$bridge,ip=dhcp,type=veth"
  pct start "$id"
else
  echo "Notkun: bash proxmox.sh [--repair CTID]" >&2
  exit 2
fi
echo "[PVE] Bíð eftir nettengingu á CT $id"
for attempt in {1..45}; do
  if pct exec "$id" -- getent hosts github.com >/dev/null 2>&1; then break; fi
  if (( attempt == 45 )); then echo "[PVE] CT $id nær ekki að fletta upp github.com. Athugaðu DNS og DHCP." >&2; exit 1; fi
  if (( attempt % 5 == 0 )); then echo "[PVE] Bíð enn eftir neti ($attempt/45)…"; fi
  sleep 2
done
echo "[PVE] Uppfæri pakkalista og sæki nauðsynlega pakka"
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 update
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get install -y git ca-certificates python3-venv iproute2 nginx apache2-utils openssl curl
echo "[PVE] Sæki Eos Autosave frá GitHub"
pct exec "$id" -- env GIT_TERMINAL_PROMPT=0 timeout 120 git clone --progress --branch main "$repo" /opt/eos-autosave
pct exec "$id" -- bash /opt/eos-autosave/deploy/install.sh
echo "Update with: pct exec $id -- /usr/local/bin/eos-update"
