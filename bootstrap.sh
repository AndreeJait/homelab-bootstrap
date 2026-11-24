#!/usr/bin/env bash
# Adopts an Ubuntu Server laptop that wasn't installed from the USB (spec AC-12).
# Changes nothing but what `homeserver` itself needs, then offers to run the setup.
#
#   From a git remote:   curl -fsSL <raw URL of this file> | sudo REPO_URL=<git URL> bash
#   From a copy:         copy this repo to the laptop, then: sudo ./bootstrap.sh
set -euo pipefail

DEST=/opt/homeserver

die() {
  echo "bootstrap: $*" >&2
  exit 1
}

[[ $EUID -eq 0 ]] || die "run it with sudo."
# shellcheck source=/dev/null
. /etc/os-release
[[ $ID == ubuntu && ($VERSION_ID == 24.04 || $VERSION_ID == 26.04) ]] ||
  die "needs Ubuntu Server 24.04 or 26.04; this is $PRETTY_NAME."

apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q git ansible-core whiptail python3-yaml

# Empty when piped from curl.
source_dir=""
if [[ -f ${BASH_SOURCE[0]:-} ]]; then
  source_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
fi

if [[ -e $DEST ]]; then
  echo "$DEST already exists; using it as it is."
elif [[ -n ${REPO_URL:-} ]]; then
  git clone "$REPO_URL" "$DEST"
elif [[ -n $source_dir && -f $source_dir/bin/homeserver ]]; then
  # Keeps .git when it's a clone, so `homeserver apply` can pull updates.
  mkdir -p "$DEST"
  # Owned by root: it runs as root, so your user must not be able to change it.
  tar -C "$source_dir" --exclude=./build --exclude=./iso.conf --exclude=./secrets.env -cf - . |
    tar -C "$DEST" --no-same-owner -xf -
else
  die "set REPO_URL, or run bootstrap.sh from a copy of the repo."
fi

ln -sfn "$DEST/bin/homeserver" /usr/local/bin/homeserver
# The same first-boot hooks a USB install gets: setup starts on the console at boot and on SSH login until done.
install -m 0644 "$DEST/system/homeserver-firstboot.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable homeserver-firstboot.service
install -m 0644 "$DEST/system/homeserver-profile.sh" /etc/profile.d/homeserver.sh

echo
echo "homeserver is installed. Nothing else on this laptop was changed."
echo "To start over from a clean Ubuntu first (wipes apps, users and extra packages): sudo homeserver reset"
read -rp "Run the setup now? [Y/n] " answer < /dev/tty
if [[ ${answer:-y} =~ ^[Yy] ]]; then
  exec /usr/local/bin/homeserver setup
fi
echo "Later: sudo homeserver setup"
