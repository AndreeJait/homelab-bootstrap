# shellcheck shell=sh
# Installed as /etc/profile.d/homeserver.sh. Starts setup on SSH login until it is done (AC-3).
if [ -n "${SSH_TTY:-}" ] && [ ! -e /etc/homeserver/.setup-done ]; then
  echo "This home server isn't set up yet. Starting setup..."
  sudo /usr/local/bin/homeserver firstboot
fi
# Backups on, but nothing succeeded for 36 hours (AC-40). Written by the backup role and `homeserver backup`.
if [ -n "${SSH_TTY:-}" ] && [ -e /var/lib/homeserver/backup-enabled ] &&
  [ -n "$(find /var/lib/homeserver/backup-enabled -mmin +2160 2>/dev/null)" ] &&
  [ -z "$(find /var/lib/homeserver -maxdepth 1 -name 'backup-*.ok' -mmin -2160 2>/dev/null)" ]; then
  echo "WARNING: no successful backup in the last 36 hours. See: sudo homeserver status; homeserver logs backup"
fi
