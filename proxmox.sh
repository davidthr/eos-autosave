#!/usr/bin/env bash
set -Eeuo pipefail
trap 'rc=$?; echo "[PVE] Villa við uppsetningu CT ${id:-?} í línu $LINENO (kóði $rc)." >&2; exit "$rc"' ERR
echo "[PVE] Hef nýja Eos-uppsetningu"
repo=https://github.com/davidthr/eos-autosave.git
command -v pct >/dev/null || { echo "Run on a Proxmox VE host as root"; exit 1; }
[[ $EUID == 0 ]]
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
echo "[PVE] Bíð eftir nettengingu á CT $id"
for attempt in {1..45}; do
  if pct exec "$id" -- getent hosts github.com >/dev/null 2>&1; then break; fi
  if (( attempt == 45 )); then echo "[PVE] CT $id nær ekki að fletta upp github.com. Athugaðu DNS og DHCP." >&2; exit 1; fi
  if (( attempt % 5 == 0 )); then echo "[PVE] Bíð enn eftir neti ($attempt/45)…"; fi
  sleep 2
done
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 update
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get install -y git ca-certificates python3-venv iproute2 nginx apache2-utils openssl curl
pct exec "$id" -- git clone --branch main "$repo" /opt/eos-autosave
pct exec "$id" -- bash /opt/eos-autosave/deploy/install.sh
echo "Update with: pct exec $id -- /usr/local/bin/eos-update"
