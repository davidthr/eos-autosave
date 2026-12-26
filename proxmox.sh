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
  ask() {
    local prompt=$1 default=$2 answer
    read -r -p "$prompt [$default]: " answer
    REPLY=${answer:-$default}
  }
  secret() {
    local value again
    while true; do
      read -rs -p "$1 (minnst 12 stafir): " value; echo
      read -rs -p "Endurtaktu: " again; echo
      if [[ $value == "$again" && ${#value} -ge 12 && ${#value} -le 64 && $value != *:* ]]; then
        REPLY=$value; return
      fi
      echo "Veldu 12–64 stafi án tvípunkts og endurtaktu nákvæmlega."
    done
  }
  ask "CT-númer" "${CTID:-$(pvesh get /cluster/nextid)}"; id=$REPLY
  ask "Vélarheiti" eos-autosave; hostname=$REPLY
  ask "Geymsla sniðmáta" "${TEMPLATES:-local}"; templates=$REPLY
  ask "Diskageymsla" "${STORAGE:-local-lvm}"; storage=$REPLY
  ask "Diskur (GiB)" "${DISK_GB:-32}"; disk=$REPLY
  ask "Örgjörvakjarnar" 2; cores=$REPLY
  ask "Minni (MiB)" 1024; memory=$REPLY
  ask "Swap (MiB)" 512; swap=$REPLY
  ask "Ræsa sjálfkrafa (1/0)" 1; onboot=$REPLY
  ask "Netbrú" "${BRIDGE:-vmbr0}"; bridge=$REPLY
  ask "VLAN (0 án merkis)" 0; vlan=$REPLY
  ask "Proxmox eldveggur á eth0 (1/0)" 0; firewall=$REPLY
  ask "IPv4 með forskeyti eða dhcp" dhcp; ip=$REPLY
  gw=
  if [[ $ip != dhcp ]]; then ask "Gátt (auð ef engin)" ""; gw=$REPLY; fi
  ask "DNS (auður erfir frá PVE)" ""; dns=$REPLY
  ask "Tímabelti" Atlantic/Reykjavik; timezone=$REPLY
  [[ $id =~ ^[1-9][0-9]{2,8}$ && $hostname =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]
  for v in "$templates" "$storage" "$bridge"; do [[ $v =~ ^[a-zA-Z0-9_.-]+$ ]]; done
  for v in "$disk" "$cores" "$memory"; do [[ $v =~ ^[1-9][0-9]*$ ]]; done
  [[ $swap =~ ^[0-9]+$ && $onboot =~ ^[01]$ && $firewall =~ ^[01]$ ]]
  [[ $vlan =~ ^[0-9]{1,4}$ && 10#$vlan -le 4094 ]]
  [[ $ip == dhcp || $ip =~ ^[0-9.]+/[0-9]{1,2}$ ]]
  [[ -z $gw || $gw =~ ^[0-9.]+$ ]]
  net="name=eth0,bridge=$bridge,ip=$ip,type=veth,firewall=$firewall"
  if [[ $vlan != 0 ]]; then net+=",tag=$vlan"; fi
  if [[ -n $gw ]]; then net+=",gw=$gw"; fi
  extra=(--timezone "$timezone")
  if [[ -n $dns ]]; then extra+=(--nameserver "$dns"); fi
  echo "CT $id · $hostname · $storage $disk GiB · $cores CPU · $memory MiB · $net"
  ask "Stofna óforréttinda Debian 13 gám? (j/n)" n
  [[ $REPLY == j ]] || { echo "Hætt við."; exit 0; }
  secret "Root-lykilorð gáms"; rootpass=$REPLY
  secret "Neyðarlykilorð vefstjóra admin"; webpass=$REPLY
  unset REPLY
  pveam update
  template=$(pveam available --section system | awk '$2 ~ /^debian-13-standard_.*_amd64.tar.zst$/ {print $2}' | sort -V | tail -1)
  [[ -n $template ]] || { echo "No Debian 13 template"; exit 1; }
  pveam download "$templates" "$template"
  pct create "$id" "$templates:vztmpl/$template" --unprivileged 1 --hostname "$hostname" \
    --rootfs "$storage:$disk" --cores "$cores" --memory "$memory" --swap "$swap" --onboot "$onboot" \
    --net0 "$net" "${extra[@]}"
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
if [[ -n ${rootpass:-} ]]; then
  printf 'root:%s\n' "$rootpass" | pct exec "$id" -- chpasswd
  unset rootpass
fi
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 update
pct exec "$id" -- env DEBIAN_FRONTEND=noninteractive apt-get install -y git ca-certificates python3-venv iproute2 nginx apache2-utils openssl curl
echo "[PVE] Sæki Eos Autosave frá GitHub"
pct exec "$id" -- env GIT_TERMINAL_PROMPT=0 timeout 120 git clone --progress --branch main "$repo" /opt/eos-autosave
if [[ -n ${webpass:-} ]]; then
  printf '%s\n' "$webpass" | pct exec "$id" -- bash -ec 'umask 077; htpasswd -icB /etc/nginx/eos.passwd admin; chown root:www-data /etc/nginx/eos.passwd; chmod 640 /etc/nginx/eos.passwd'
  unset webpass
fi
pct exec "$id" -- bash /opt/eos-autosave/deploy/install.sh
echo "Update with: pct exec $id -- /usr/local/bin/eos-update"
