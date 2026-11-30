---
feature: home-server-os
tier: full
status: approved
approved: 2026-11-24
paths: ["autoinstall/**", "ansible/**", "stacks/**", "scripts/**", "bin/**", "bootstrap.sh"]
---

# Home Server OS — Requirements

## Problem

The home server is an old laptop running Ubuntu Server + cloudflared (Zero Trust).
Every reinstall or hardware swap means repeating the same manual setup by hand:
static IP, lid/sleep behaviour, Docker, cloudflared, firewall, folders, apps.
It is slow, easy to get subtly wrong, and nothing records what the "correct" server looks like.

## Goal

One USB stick + one git repo turns any spare x86 laptop into the same, fully configured
home server. The only manual steps are: boot from USB, confirm the disk, and answer a short
first-boot wizard (network + secrets). An existing laptop can be wiped back to that fresh state
and re-set-up without reinstalling. Re-running the configuration is always safe.

## Acceptance criteria

### Install & first boot
- **AC-1 Unattended install.** Booting the built ISO installs Ubuntu Server LTS — the release the
  ISO was built from (`build-iso.sh --release 24.04|26.04`) — with the admin user, SSH public key,
  hostname, timezone (Asia/Jakarta) and the repo copied onto the disk. No prompts except AC-2.
  The install works with no network (the repo is on the ISO).
- **AC-2 Disk safety.** The installer never wipes a disk without an on-screen confirmation,
  unless the ISO was explicitly built with `--yes-wipe`.
- **AC-3 First-boot wizard.** On first boot the laptop console (and any SSH login) opens
  `homeserver setup`, which asks for network (AC-22), data location (AC-24) and secrets (AC-23).
  When it finishes, provisioning (AC-4 – AC-9) runs on its own and writes a pass/fail summary to
  `/var/log/homeserver/provision.log` and the console login banner.
- **AC-22 Network choice with a recommendation.** The wizard lists every network interface
  (name, type Ethernet/Wi-Fi, MAC, link up/down) and lets the user pick one, then pick
  **DHCP** or **static**. For static it pre-fills a recommendation from the current DHCP lease:
  same subnet/prefix, same gateway, DNS `1.1.1.1, 8.8.8.8`, and an address the user can accept or
  change; it warns if that address already answers on the LAN. For Wi-Fi it scans and asks
  SSID + passphrase (WPA2/WPA3-Personal). The screen recommends Ethernet and, for static, using an
  address outside the router's DHCP range (or a router reservation).
- **AC-23 Secrets at first boot.** The wizard asks for each secret (Cloudflare tunnel token,
  notification URL, optional others) by typing/pasting, or by giving a path to a `secrets.env`
  on a USB stick. Input is hidden; secrets go only to `/etc/homeserver/secrets.env` (0600 root).
  The ISO and repo contain no secrets, so the ISO is safe to share. A secret left empty
  skips that feature (provision log says so) instead of failing.
- **AC-24 Data location.** The wizard asks where app data lives: on the OS disk (default) or on
  another detected disk/partition. Choosing a disk that has data mounts it at
  `/srv/homeserver/data`; formatting a disk only happens after typing its device name to confirm.
- **AC-25 Answers saved per machine.** Wizard answers (not secrets) go to `/etc/homeserver/host.yml`.
  `homeserver setup` can be re-run any time, whole or per section (`network`, `secrets`, `data`).

### Configuration
- **AC-4 Network.** The server comes up with the interface, mode and addresses chosen in AC-22,
  whatever the interface is called on that laptop. A wrong static address is rolled back
  automatically if connectivity is lost (no lock-out).
- **AC-5 Lid & power.** Closing the lid does not suspend, hibernate or power off the machine,
  on AC or battery; sleep targets are masked; the screen backlight turns off after 1 minute.
- **AC-6 Docker.** Docker Engine + compose plugin from Docker's apt repo are installed and the
  admin user can run `docker` without sudo.
- **AC-7 Cloudflare Tunnel.** cloudflared runs as a container (`tunnel` stack) on the shared `homeserver`
  Docker network, using the tunnel token from secrets, and reconnects after reboot; no inbound port is opened
  on the router or host for it. *(Changed 2026-11-25, user decision: was a host systemd service.)*
- **AC-8 Firewall.** UFW is active: deny incoming by default, allow SSH from the LAN subnet and from the
  `homeserver` Docker network (SSH through the tunnel). No app publishes a port at all: apps are reached only
  by the tunnel container, by container name. *(Changed 2026-11-25: was ports bound to 127.0.0.1.)*
- **AC-9 Folders & apps.** The folder layout under `/srv/homeserver` exists with correct owners, and the default
  apps are running: cloudflared (tunnel), Komodo (with FerretDB), Nexterm and Backrest, plus Pocket ID when
  chosen (AC-35). *(Changed 2026-11-26, user decision: replaces Beszel, Uptime Kuma, Dozzle, Homepage, Dockge,
  Watchtower.)* Stacks that are no longer active are stopped and their files removed on the next apply.
- **AC-26 Container updates.** `sudo homeserver update` pulls new images for the default apps and restarts the
  ones that changed; stacks created in Komodo update from Komodo. Ubuntu security updates install automatically
  (unattended-upgrades). *(Changed 2026-11-26: Watchtower's nightly auto-update was removed with the app switch.)*
- **AC-10 Idempotent re-apply.** `sudo homeserver apply` pulls the repo and re-applies everything
  using the saved answers (AC-25); a second run in a row reports zero changes.
- **AC-11 No secrets in git.** A pre-commit check fails if `secrets.env` or a token-looking string is staged.

- **AC-34 Password before any app.** *Removed 2026-11-26 (user decision):* Komodo and Nexterm have their own
  logins and single sign-on via Pocket ID; Cloudflare Access can be added in front of any hostname.
- **AC-35 Optional single sign-on.** Pocket ID is installed only when `POCKET_ID_URL` is set in the wizard. When
  it is, and a Komodo OIDC client ID is set, Komodo offers "log in with Pocket ID"; Nexterm's OIDC is set in its UI.
- **AC-36 Generated app secrets.** The database password, JWT/webhook secrets and the Nexterm and Pocket ID
  encryption keys are generated once by `homeserver apply`, never asked, never changed afterwards, and included in
  the encrypted nightly backup (a restore needs them).

### Backups
- **AC-28 Backups are optional.** *(Changed 2026-11-30, user decision.)* The wizard asks "Set up backups?" at
  first setup and after a reset. No → no destinations, no timer, no Backrest; `homeserver status` shows
  "backups: off"; `homeserver setup backup` turns them on later. Yes → `homeserver-backup.timer` runs
  `homeserver backup` nightly at 02:00 Asia/Jakarta: database dumps (AC-29), then restic backs up the discovered
  paths (AC-39), the dumps and `/etc/homeserver/{host.yml,secrets.env}` to every destination. Backrest runs as the
  web UI only while backups are on.
- **AC-29 Database dumps, discovered.** *(Changed 2026-11-30.)* Each run dumps every running container that is a
  database by its image — `postgres`/`postgis`/`timescale`/`documentdb` (pg_dumpall), `mysql`/`mariadb`
  (`--all-databases --single-transaction`), `mongo` (mongodump --archive), `redis` (`SAVE`, the RDB file is then in
  its mounted folder) — or by label `homeserver.backup.db=postgres|mysql|mongo|redis|sqlite` (the label wins;
  SQLite needs `homeserver.backup.db.dir`). Credentials come from the container's own environment. Containers
  labelled `homeserver.backup=false` are skipped. A failed dump marks the run failed but the file backup still
  happens. `homeserver db-dump` runs the dumps alone.
- **AC-30 Choose destinations.** `homeserver setup backup` (also a wizard step) lets the user add one or more
  destinations: local/USB disk, S3-compatible (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO),
  SFTP, or Google Drive (rclone). Google Drive needs the user's own Google OAuth client (rclone's shared client
  stops working in 2026); the wizard shows the `rclone authorize` command to run on the Mac. A new or changed
  destination is reached and its repository created during `homeserver apply`, so a wrong setting fails there,
  not at 02:00. One destination failing never stops the others.
- **AC-31 Encryption password safety.** The restic repository password is generated (or typed), stored in
  `secrets.env`, and shown once with a clear "save this somewhere off the server" warning;
  setup does not continue until the user confirms. Without it, backups cannot be restored.
- **AC-32 Restore works.** `homeserver restore [destination]` lists snapshots, asks for the hostname, stops all
  apps, restores every backed-up path except `/etc/homeserver` (those two files land in
  `/srv/homeserver/restore/etc-homeserver/` to copy back by hand), puts the databases back from the dumps, and
  starts the apps.
  `homeserver backup-info` prints the repository URIs and password for connecting Backrest's UI.
- **AC-33 Retention.** Keep 7 daily, 4 weekly, 6 monthly (`restic forget` after each backup); prune on Sundays.
- **AC-39 Back up what the containers use.** *(Added 2026-11-30.)* The paths are discovered from Docker at backup
  time: every bind-mount source folder and named volume of every container (running or stopped), plus
  `/srv/homeserver/data` and `/srv/homeserver/komodo`. Skipped: containers labelled `homeserver.backup=false`;
  mounts labelled out with `homeserver.backup.exclude=<path>[,<path>]`; system paths (`/proc`, `/sys`, `/dev`,
  `/run`, `/var/run`, `/etc`, `/usr`, `/boot`, `/`), single files, the Docker socket, the backup disk; and the data
  folders of dumped Postgres/MySQL/Mongo containers (`/var/lib/postgresql*`, `/var/lib/mysql`, `/data/db`), which
  the dumps cover. `homeserver backup --plan` prints what would be backed up and dumped, without backing up.
- **AC-40 Know when backups stop.** *(Added 2026-11-30.)* `homeserver status` and the SSH login message warn when
  backups are on and the newest successful snapshot is older than 36 hours. Optional `BACKUP_WEBHOOK_URL`: after
  every run, a JSON POST `{host, result, failed, started, finished, paths, dumps}` (e.g. to an n8n webhook for
  Telegram/e-mail alerts); a webhook failure never fails the backup.

### Docker
- **AC-37 Repair Docker networking.** *(Added 2026-11-30.)* `homeserver docker repair` stops Docker, deletes
  leftover bridges (`docker0`, `br-*`), veth links and Docker's iptables rules/chains (ufw's stay), starts Docker
  and re-applies. Images, containers, volumes and data are kept.
- **AC-38 Force-reinstall Docker.** *(Added 2026-11-30.)* `homeserver docker reinstall --force` (asks for the
  hostname unless `--confirm=<hostname>`) purges Docker and containerd, deletes `/var/lib/docker`,
  `/var/lib/containerd` and `/etc/docker` (containers, images and named volumes are lost; bind-mounted folders
  are kept), reboots so no kernel state survives, and re-applies after boot (`homeserver-after-boot.service`).
  `homeserver reset` uses the same path: it reboots after the wipe and re-applies (or starts the setup questions
  with `--reconfigure`) after boot.

### Secrets
- **AC-41 Only the needed values.** *(Added 2026-11-30.)* `secrets.env.example` lists only what the secrets screen
  asks: the four required values (`CF_TUNNEL_TOKEN`, `KOMODO_ADMIN_USERNAME`, `KOMODO_ADMIN_PASSWORD`, `KOMODO_URL`)
  and the Pocket ID group, which is asked only after "Use Pocket ID single sign-on?" = yes. Wi-Fi and backup values
  are asked on their own screens only when used. Generated keys (AC-36) are not listed. Empty values are not
  written to `/etc/homeserver/secrets.env`.

### Existing laptops: adopt, reset, clean
- **AC-12 Adopt existing laptop.** A server not installed from the ISO joins with one command
  (`curl .../bootstrap.sh | sudo REPO_URL=<git URL> bash`, or `sudo ./bootstrap.sh` from a copy of the repo):
  installs git + ansible, puts the repo in `/opt/homeserver` and `homeserver` on the PATH, installs the same
  first-boot hooks a USB install has, changes nothing else, then offers to run `homeserver setup`.
- **AC-13 Reset plan first.** `sudo homeserver reset` first prints exactly what will be removed
  (containers, images, volumes, folders, packages, services, config files, users) and changes nothing.
  `--dry-run` stops there.
- **AC-14 Explicit agreement.** Reset only proceeds after the user types the server's hostname.
  Unattended use needs `--confirm=<hostname>` with the matching name.
- **AC-15 Back to fresh, then re-setup.** After reset the machine matches a fresh install of the
  **Ubuntu release already installed** (no release change), then `homeserver apply` runs and
  AC-4 – AC-9 pass again. Saved network answers are reused unless `--reconfigure` is given,
  which re-runs the wizard. The OS is not reinstalled.
- **AC-16 Never lose access.** Reset keeps the admin user, its `~/.ssh`, SSH access from the LAN,
  `/etc/homeserver` (answers + secrets), and keeps running if the SSH session or tunnel drops.
  Progress goes to `/var/log/homeserver/reset.log`.
- **AC-17 Optional backup.** Before wiping, reset offers to save chosen folders and
  `/etc/homeserver` to a tarball on another disk/USB (`--backup-to=<path>`); default is to ask.
- **AC-27 Remove other users.** Reset removes every non-system user except the admin
  (UID ≥ 1000), with their home folders, cron jobs and running processes. Each one is listed in the plan.
- **AC-18 Choose folders.** Before wiping, reset shows a folder list (path, size, owner); the user
  picks **keep**, **clean** (delete contents, keep folder/owner/mode) or **remove** per folder.
  Default actions come from `reset_folders`; none default to keep. The user can add any path.
  The choices appear in the plan before the hostname prompt.
- **AC-19 Folder clean on its own.** `sudo homeserver clean` runs the same picker, plan and hostname
  confirmation, but touches only the chosen folders.
- **AC-20 Protected paths.** The picker refuses `/`, `/boot`, `/etc`, `/usr`, `/var/lib/dpkg`,
  the admin's `~/.ssh`, `/etc/homeserver`, the backup target, and paths resolving to them via symlinks or `..`.
- **AC-21 Non-interactive folder choice.** `--keep=PATH`, `--clean=PATH`, `--remove=PATH` (repeatable).

## Out of scope (v1)

- A custom-branded distro, live-build/Cubic remastered root filesystem, or own apt repo.
- Wi-Fi with WPA-Enterprise or captive portals.
- Changing Ubuntu release during reset (use `do-release-upgrade` or reinstall from ISO).
- Multi-node / Kubernetes, high availability.

## Edge cases

- Laptop has no Ethernet port, two NICs, or Ethernet + Wi-Fi both up → wizard picks one; the other is left unconfigured.
- No DHCP lease (cable unplugged) → no recommendation; user types subnet/gateway, wizard says so.
- Suggested static IP is already in use → warn and suggest the next free one.
- Wi-Fi passphrase wrong → wizard retries before saving.
- Laptop has two disks → data can go on the second one (AC-24); OS disk choice stays at install time.
- Provisioning fails midway (no network, Docker repo down) → safe to re-run.
- Tunnel token missing or wrong → everything else finishes; provision log says cloudflared failed.
- Auto-update breaks an app → previous image is still on disk until the next prune; rollback steps documented.
- Reset on a laptop with hand-installed packages, extra users, or cron jobs from years of tinkering.
- Reset started over the Cloudflare tunnel: the tunnel is removed and reinstalled mid-run.
- Reset interrupted (power loss) → re-running continues; the plan is recomputed.
- Folder is a mount point (external disk) → "remove" acts like "clean"; never unmounted.
- Folder used by a running container → stacks are stopped first.
- Overlapping paths with different actions → the most specific path wins; the plan shows it.

- Google Drive needs a browser login; the server is headless → `rclone authorize "drive" "<blob>"` runs on the
  Mac and the token is pasted into the wizard. In Google's Testing mode the login expires after a week, so the
  Google app must be published.
- Cloud destination unreachable at backup time → other destinations still run; the run is marked failed in
  `homeserver status` and the backup log (push notification for backup failures: not done yet).
- Google Drive daily upload limit (about 750 GB/day) slows a large first backup → it resumes next night.
- Laptop lost entirely → restore needs only: the repo, a destination's credentials, and the restic password.

## Decisions (from review, 2026-11-24)

- Q1 Ubuntu release: whatever the user installs — ISO builds for 24.04 or 26.04; reset keeps the installed release.
- Q2 Network: user picks interface and DHCP/static at first boot; wizard recommends values (AC-22).
- Q3 Ethernet or Wi-Fi: user's choice in the wizard (AC-22).
- Q4 Secrets: typed/pasted or copied from USB at first boot; nothing secret in the ISO (AC-23).
- Q5 Folders / data disk: chosen per machine (AC-24, AC-25).
- Q6 Containers: auto-update (AC-26).
- Q7 Reset removes all other users and their homes (AC-27).
- Q8 Default folder actions: only remove or clean, no keep (AC-18).

- Backups: Backrest becomes a default stack; database dumps before every backup; destinations chosen in the wizard (AC-28 – AC-33).

- Q9 SSH port: not configurable; stays 22, reachable from the LAN only (AC-8) and through the tunnel.
- Q10 `/srv/homeserver/backups` defaults to clean on reset — accepted (real backups live off the laptop).
- Q11 Backup destinations to start: USB disk + Google Drive (via rclone). The wizard pre-selects these two;
  others (S3-compatible, SFTP) stay available.

## Open questions

- Q12: Where will this repo live (GitHub? private?) so the server can `git pull` updates? Partly answered in code:
  `bootstrap.sh` clones from `REPO_URL` (then `apply` and `reset` pull). A USB install still gets a copy
  without `.git`, so updating it means rebuilding the USB or copying files until the remote is decided.
