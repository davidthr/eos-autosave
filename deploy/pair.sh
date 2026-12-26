#!/usr/bin/env bash
set -euo pipefail
umask 077
file=/etc/nginx/eos-instilling.passwd
token=$(openssl rand -hex 32)
printf '%s\n' "$token" | htpasswd -icB "$file.new" instilling
chown root:www-data "$file.new"
chmod 640 "$file.new"
mv "$file.new" "$file"
ip -4 -o addr show dev eth0 scope global | awk 'NR==1 {split($4,a,"/"); print "IP: " a[1]}'
openssl x509 -in /etc/nginx/eos.crt -noout -fingerprint -sha256
printf 'Instilling tengilykill (eldri lykill ógildur): %s\n' "$token"
