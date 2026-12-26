#!/usr/bin/env bash
set -euo pipefail
cd /opt/eos-autosave
git diff --quiet HEAD || { echo "Local changes found"; exit 1; }
git pull --ff-only origin main
exec bash deploy/install.sh
