#!/usr/bin/env bash
# Builds an Ubuntu Server ISO that installs itself and then sets up the home server
# from this repo. Spec: specs/home-server-os (AC-1, AC-2, AC-23).
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/build-iso.sh --release 24.04|26.04 [--yes-wipe]

  --release   Ubuntu Server LTS release to build from
  --yes-wipe  skip the disk confirmation screen: the install wipes the disk on its own

Reads iso.conf (copy iso.conf.example). Asks for the admin password.
Output: build/homeserver-<release>.iso
Needs xorriso, curl and openssl, or Docker (then it runs itself in an Ubuntu container).
USAGE
}

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

fail() {
  echo "build-iso: $*" >&2
  exit 1
}

load_config() {
  [[ -f "$repo_dir/iso.conf" ]] || fail "iso.conf not found. Copy iso.conf.example to iso.conf and edit it."
  # shellcheck source=/dev/null
  source "$repo_dir/iso.conf"

  # These values are pasted into YAML with sed, so only plain characters are allowed.
  [[ "${SERVER_HOSTNAME:-}" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]] \
    || fail "SERVER_HOSTNAME must be lowercase letters, digits and dashes."
  [[ "${ADMIN_USER:-}" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] \
    || fail "ADMIN_USER must be a lowercase Linux user name."
  [[ "${SSH_PUBKEY:-}" =~ ^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp[0-9]+|sk-ssh-ed25519@openssh\.com)\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9@._-]+)?$ ]] \
    || fail "SSH_PUBKEY must be one public key line, e.g. the contents of ~/.ssh/id_ed25519.pub."
}

check_repo_ready() {
  # The installer's late-commands need these (task T4).
  local f
  for f in bin/homeserver system/homeserver-firstboot.service; do
    [[ -f "$repo_dir/$f" ]] || fail "$f is missing; the installed system could not finish setup."
  done
}

ask_password_hash() {
  local password confirm
  read -rsp "Admin password for $ADMIN_USER (console login and sudo): " password; echo >&2
  read -rsp "Same password again: " confirm; echo >&2
  [[ -n "$password" ]] || fail "The password must not be empty."
  [[ "$password" == "$confirm" ]] || fail "The passwords do not match."
  printf '%s' "$password" | openssl passwd -6 -stdin
}

download_iso() {
  local release=$1 cache=$2
  local base="https://releases.ubuntu.com/$release"
  mkdir -p "$cache"
  curl -fsSL "$base/SHA256SUMS" -o "$cache/SHA256SUMS"
  local iso_name
  iso_name=$(grep -oE "ubuntu-${release//./\\.}(\.[0-9]+)?-live-server-amd64\.iso" "$cache/SHA256SUMS" | head -n1)
  [[ -n "$iso_name" ]] || fail "No server ISO listed in $base/SHA256SUMS."

  echo "Downloading $iso_name (resumes if partly downloaded)..." >&2
  curl -fL -C - -o "$cache/$iso_name" "$base/$iso_name"
  (cd "$cache" && awk -v n="$iso_name" '$2 == n || $2 == "*" n' SHA256SUMS | sha256sum -c --quiet -) \
    || fail "Checksum of $iso_name does not match; delete $cache/$iso_name and run again."
  echo "$cache/$iso_name"
}

stage_repo() {
  local dest=$1
  mkdir -p "$dest"
  tar -C "$repo_dir" --exclude=./.git --exclude=./build --exclude=./iso.conf \
    --exclude=./secrets.env --exclude='*.iso' --exclude=__pycache__ --exclude=./ansible/collections -cf - . | tar -C "$dest" -xf -

  # The ISO must be safe to share (AC-23).
  if [[ -n "$(find "$dest" -name secrets.env)" ]] \
    || grep -rqEf "$repo_dir/.githooks/secret-patterns" --exclude=secret-patterns "$dest"; then
    fail "The repo contains a secret (secrets.env, tunnel token or private key); refusing to put it on the ISO."
  fi
}

patch_grub() {
  local grub_cfg=$1
  # `autoinstall` on the kernel line starts the install without the "Continue with autoinstall?" prompt.
  sed -E -i 's#^([[:space:]]*linux[[:space:]]+/casper/[^[:space:]]*vmlinuz.*) ---#\1 autoinstall ---#' "$grub_cfg"
  grep -q 'autoinstall ---' "$grub_cfg" || fail "Could not find the kernel line in the ISO's grub.cfg."
}

render_autoinstall() {
  local out=$1 password_hash=$2 yes_wipe=$3
  sed -e "s|@SERVER_HOSTNAME@|$SERVER_HOSTNAME|" \
      -e "s|@ADMIN_USER@|$ADMIN_USER|" \
      -e "s|@PASSWORD_HASH@|$password_hash|" \
      -e "s|@SSH_PUBKEY@|$SSH_PUBKEY|" \
      "$repo_dir/autoinstall/autoinstall.yaml.tmpl" > "$out"
  if [[ "$yes_wipe" == 1 ]]; then
    sed -i '/# BEGIN interactive-storage/,/# END interactive-storage/d' "$out"
  fi
}

run_in_docker() {
  command -v docker >/dev/null || fail "Needs xorriso, curl and openssl, or Docker."
  local tty=()
  [[ -t 0 ]] && tty=(-t)
  # Same path inside the container, so repo paths stay valid.
  # ${tty[@]+...}: macOS bash 3.2 treats an empty array as unset under set -u.
  exec docker run --rm -i ${tty[@]+"${tty[@]}"} -v "$repo_dir:$repo_dir" -w "$repo_dir" ubuntu:24.04 bash -c '
    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq xorriso curl ca-certificates openssl >/dev/null
    exec scripts/build-iso.sh "$@"' build-iso "$@"
}

main() {
  local release="" yes_wipe=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --release) release="${2:-}"; shift ;;
      --yes-wipe) yes_wipe=1 ;;
      -h|--help) usage; exit 0 ;;
      *) usage >&2; fail "unknown argument: $1" ;;
    esac
    shift
  done
  [[ "$release" == 24.04 || "$release" == 26.04 ]] || { usage >&2; fail "--release must be 24.04 or 26.04."; }

  load_config
  check_repo_ready

  if ! command -v xorriso >/dev/null || ! command -v sha256sum >/dev/null; then
    local args=(--release "$release")
    [[ "$yes_wipe" == 1 ]] && args+=(--yes-wipe)
    run_in_docker "${args[@]}"
  fi

  local password_hash
  password_hash=$(ask_password_hash)

  local iso work="$repo_dir/build/work-$release" out="$repo_dir/build/homeserver-$release.iso"
  iso=$(download_iso "$release" "$repo_dir/build/cache/$release")

  rm -rf "$work" "$out"
  mkdir -p "$work"
  stage_repo "$work/homeserver"
  render_autoinstall "$work/autoinstall.yaml" "$password_hash" "$yes_wipe"
  xorriso -osirrox on -indev "$iso" -extract /boot/grub/grub.cfg "$work/grub.cfg"
  chmod u+w "$work/grub.cfg"
  patch_grub "$work/grub.cfg"

  xorriso -indev "$iso" -outdev "$out" \
    -map "$work/autoinstall.yaml" /autoinstall.yaml \
    -map "$work/grub.cfg" /boot/grub/grub.cfg \
    -map "$work/homeserver" /homeserver \
    -boot_image any replay

  echo
  echo "Built $out"
  if [[ "$yes_wipe" == 1 ]]; then
    echo "WARNING: this ISO wipes the target disk without asking. Label the USB stick."
  fi
  echo "Write it to a USB stick, e.g. with balenaEtcher, or on macOS: sudo dd if=$out of=/dev/rdiskN bs=4m"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
