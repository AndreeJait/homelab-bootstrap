#!/usr/bin/env bash
set -euo pipefail

# ==============================================
# Ubuntu Netplan + Lid-Close Helper
# ----------------------------------------------
# Usage examples:
#   sudo IFACE=enp2s0 IP_CIDR=192.168.1.100/24 GW=192.168.1.1 DNS="1.1.1.1,8.8.8.8" ./setup_netplan.sh --apply-static
#   sudo IFACE=enp2s0 ./setup_netplan.sh --apply-dhcp
#   sudo ./setup_netplan.sh --keep-awake
#
# Defaults assume your interface is enp2s0 and your netplan file is /etc/netplan/50-cloud-init.yaml
# ==============================================

# ---- Config (override via env) ----
IFACE="${IFACE:-enp2s0}"
IP_CIDR="${IP_CIDR:-}"                         # e.g. 192.168.1.100/24
GW="${GW:-}"                                   # e.g. 192.168.1.1
DNS="${DNS:-1.1.1.1,8.8.8.8}"                  # comma-separated
NETPLAN_FILE="${NETPLAN_FILE:-/etc/netplan/50-cloud-init.yaml}"
BACKUP_DIR="/etc/netplan/backups"

print_help() {
  cat <<EOF
Usage:
  sudo IFACE=<iface> IP_CIDR=<ip/cidr> GW=<gateway> [DNS="1.1.1.1,8.8.8.8"] $0 --apply-static
  sudo IFACE=<iface> $0 --apply-dhcp
  sudo $0 --keep-awake
  sudo $0 --show

Flags:
  --apply-static   Write static config for \$IFACE and apply it
  --apply-dhcp     Switch \$IFACE back to DHCP and apply it
  --keep-awake     Ignore laptop lid close (no suspend), via systemd-logind
  --show           Print current IP/route/DNS summary

Env vars:
  IFACE   -> Interface name (default: enp2s0)
  IP_CIDR -> Static IP with CIDR mask (e.g., 192.168.1.100/24)
  GW      -> Default gateway (e.g., 192.168.1.1)
  DNS     -> Comma-separated DNS (default: 1.1.1.1,8.8.8.8)
  NETPLAN_FILE -> Netplan file path (default: /etc/netplan/50-cloud-init.yaml)
EOF
}

require_root() {
  if [[ $EUID -ne 0 ]]; then
    echo "[ERR] Please run as root (use sudo)."
    exit 1
  fi
}

ensure_iface_exists() {
  if ! ip link show "$IFACE" &>/dev/null; then
    echo "[ERR] Interface '$IFACE' not found. Use 'ip link show' to list interfaces."
    exit 1
  fi
}

backup_netplan() {
  mkdir -p "$BACKUP_DIR"
  if [[ -f "$NETPLAN_FILE" ]]; then
    local ts; ts="$(date +%F-%H%M%S)"
    cp -a "$NETPLAN_FILE" "$BACKUP_DIR/$(basename "$NETPLAN_FILE").bak.$ts"
    echo "[OK] Backup created: $BACKUP_DIR/$(basename "$NETPLAN_FILE").bak.$ts"
  else
    echo "[WARN] Netplan file not found at $NETPLAN_FILE; a new one will be created."
  fi
}

write_static_yaml() {
  if [[ -z "$IP_CIDR" || -z "$GW" ]]; then
    echo "[ERR] IP_CIDR and GW are required for --apply-static."
    exit 1
  fi

  # Turn "1.1.1.1,8.8.8.8" into "[1.1.1.1, 8.8.8.8]" for clean YAML
  local DNS_INLINE="[${DNS//,/, }]"

  cat > "$NETPLAN_FILE" <<YAML
# Managed by setup_netplan.sh
network:
  version: 2
  ethernets:
    ${IFACE}:
      dhcp4: false
      addresses:
        - ${IP_CIDR}
      routes:
        - to: default
          via: ${GW}
      nameservers:
        addresses: ${DNS_INLINE}
YAML

  echo "[OK] Wrote static config to $NETPLAN_FILE"
}

write_dhcp_yaml() {
  cat > "$NETPLAN_FILE" <<YAML
# Managed by setup_netplan.sh
network:
  version: 2
  ethernets:
    ${IFACE}:
      dhcp4: true
YAML

  echo "[OK] Wrote DHCP config to $NETPLAN_FILE"
}

apply_netplan() {
  echo "[..] netplan --debug generate"
  netplan --debug generate
  echo "[..] netplan apply"
  netplan apply || true
  sleep 2
}

show_status() {
  echo
  echo "=== IPs on ${IFACE} ==="
  ip -4 addr show "$IFACE" || true
  echo
  echo "=== Default route ==="
  ip route | grep ^default || true
  echo
  echo "=== DNS (systemd-resolved) ==="
  if command -v resolvectl >/dev/null 2>&1; then
    resolvectl status 2>/dev/null | sed -n '/Global/,/Link [0-9]/p' || true
  else
    grep -E 'nameserver|search' /etc/resolv.conf || true
  fi
  echo
}

keep_awake_on_lid_close() {
  local F="/etc/systemd/logind.conf"
  [[ -f "$F" ]] && cp -a "$F" "$F.bak.$(date +%F-%H%M%S)" || true

  # Ensure keys exist and set to 'ignore'
  if grep -q '^#\?HandleLidSwitch' "$F" 2>/dev/null; then
    sed -i 's/^#\?HandleLidSwitch=.*/HandleLidSwitch=ignore/' "$F"
  else
    echo "HandleLidSwitch=ignore" >> "$F"
  fi

  if grep -q '^#\?HandleLidSwitchDocked' "$F" 2>/dev/null; then
    sed -i 's/^#\?HandleLidSwitchDocked=.*/HandleLidSwitchDocked=ignore/' "$F"
  else
    echo "HandleLidSwitchDocked=ignore" >> "$F"
  fi

  if grep -q '^#\?HandleLidSwitchExternalPower' "$F" 2>/dev/null; then
    sed -i 's/^#\?HandleLidSwitchExternalPower=.*/HandleLidSwitchExternalPower=ignore/' "$F"
  else
    echo "HandleLidSwitchExternalPower=ignore" >> "$F"
  fi

  systemctl restart systemd-logind
  echo "[OK] Lid-close behavior set to 'ignore'. The system will NOT sleep when you close the lid."
}

# ---------- main ----------
if [[ $# -eq 0 ]]; then
  print_help
  exit 0
fi

require_root

ACTION_STATIC=0
ACTION_DHCP=0
ACTION_KEEP_AWAKE=0
ACTION_SHOW=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply-static) ACTION_STATIC=1 ;;
    --apply-dhcp) ACTION_DHCP=1 ;;
    --keep-awake) ACTION_KEEP_AWAKE=1 ;;
    --show) ACTION_SHOW=1 ;;
    -h|--help) print_help; exit 0 ;;
    *) echo "[ERR] Unknown argument: $1"; print_help; exit 1 ;;
  esac
  shift
done

ensure_iface_exists

if [[ $ACTION_STATIC -eq 1 ]]; then
  backup_netplan
  write_static_yaml
  apply_netplan
  show_status
fi

if [[ $ACTION_DHCP -eq 1 ]]; then
  backup_netplan
  write_dhcp_yaml
  apply_netplan
  show_status
fi

if [[ $ACTION_KEEP_AWAKE -eq 1 ]]; then
  keep_awake_on_lid_close
fi

if [[ $ACTION_SHOW -eq 1 ]]; then
  show_status
fi

echo "[DONE]"
