#!/usr/bin/env bash
set -Eeuo pipefail
stage="ræsing"
trap 'rc=$?; printf "[Eos] VILLA · %s · lína %s · villukóði %s\n" "$stage" "$LINENO" "$rc" >&2; exit "$rc"' ERR
echo "[Eos] Uppfærsla hefst"

# Run this same file from PVE or directly inside the guest.
if command -v pct >/dev/null; then
  if [[ ! ${1:-} =~ ^[1-9][0-9]{2,8}$ ]]; then
    echo "Notkun í PVE Shell: bash eos-update.sh CTID (sjá pct list)" >&2
    exit 2
  fi
  stage="athuga CT $1"
  echo "[PVE] Athuga CT $1"
  status=$(pct status "$1")
  echo "$status"
  if [[ $status != "status: running" ]]; then
    echo "[PVE] CT $1 þarf að vera í gangi." >&2
    exit 1
  fi
  stage="uppfæra CT $1"
  # Pass the script as an argument, independent of the guest PATH and installed updater.
  pct exec "$1" -- bash -c "$(cat "$0")" eos-update
  echo "[PVE] Uppfærslu á CT $1 lokið."
  exit 0
fi

stage="athuga uppsetningu"
if [[ $EUID != 0 || ! -d /opt/eos-autosave/.git ]]; then
  echo "[Eos] Vantar root-aðgang eða /opt/eos-autosave/.git. Athugaðu CT-númer og fyrri uppsetningu." >&2
  exit 1
fi
cd /opt/eos-autosave
echo "[Eos] Núverandi kóði $(git rev-parse --short HEAD)"
if ! git diff --quiet HEAD; then
  echo "[Eos] Stöðvað vegna staðbundinna breytinga." >&2
  git status --short
  exit 1
fi
stage="sækja main frá GitHub"
echo "[Eos] Sæki main frá GitHub (hámark 90 sekúndur)…"
export GIT_TERMINAL_PROMPT=0
timeout 90 git fetch --progress --no-tags https://github.com/davidthr/eos-autosave.git refs/heads/main
stage="sameina breytingar"
git merge-base --is-ancestor HEAD FETCH_HEAD
git merge --ff-only FETCH_HEAD
echo "[Eos] Set upp $(git rev-parse --short HEAD), jafnvel þótt kóðinn sé óbreyttur."
exec bash deploy/install.sh
