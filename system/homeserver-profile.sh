# shellcheck shell=sh
# Installed as /etc/profile.d/homeserver.sh. Starts setup on SSH login until it is done (AC-3).
if [ -n "${SSH_TTY:-}" ] && [ ! -e /etc/homeserver/.setup-done ]; then
  echo "This home server isn't set up yet. Starting setup..."
  sudo /usr/local/bin/homeserver firstboot
fi
