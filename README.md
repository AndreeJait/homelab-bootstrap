# home-server-os

Turns any spare x86 laptop into the same home server: Ubuntu Server LTS, Docker, Cloudflare Tunnel,
firewall, lid-closed operation, monitoring apps and nightly backups. It's plain Ubuntu, set up from this repo.
Spec: `specs/home-server-os/`.

## Build the installer USB (on your Mac)

```bash
cp iso.conf.example iso.conf      # hostname, admin user, your SSH public key
scripts/build-iso.sh --release 26.04
```

The script runs itself in Docker if `xorriso` isn't installed, asks for the admin password,
downloads and verifies the Ubuntu ISO, and writes `build/homeserver-26.04.iso`.
Add `--yes-wipe` only for a USB stick that should install without asking which disk to wipe.

The ISO contains no secrets. The Cloudflare token, backup password and Google Drive login
are entered in the setup wizard at first boot (see `secrets.env.example`).

## One-time setup per clone

```bash
git config core.hooksPath .githooks   # blocks committing secrets
```
