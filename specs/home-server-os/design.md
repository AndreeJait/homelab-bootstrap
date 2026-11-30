---
feature: home-server-os
status: approved
approved: 2026-11-24
---

# Home Server OS — Design

## Decision: don't build a new OS — make the stock Ubuntu installer reproducible

"An OS based on Ubuntu Server + my setup" can be built three ways:

| Option | How | Verdict |
| --- | --- | --- |
| A. Remastered distro (Cubic / live-build) | Unpack the ISO, chroot, bake Docker, configs and images into the squashfs, repack | **Rejected.** Every Ubuntu point release and security fix means rebuilding the image; hardware-specific bits (NIC name, lid, disk) can't be baked in; the result is a 3 GB blob nobody can diff. |
| B. **Stock ISO + autoinstall + config-as-code (Ansible)** | Add an `autoinstall.yaml` to the stock Ubuntu Server ISO; on first boot it runs an Ansible playbook from this repo | **Chosen.** Ubuntu-supported mechanism (Subiquity autoinstall); the repo *is* the server's definition; the same playbook fixes a running server (AC-10); upgrading Ubuntu = download the new ISO and rebuild. |
| C. Immutable distro (NixOS, Fedora CoreOS, Ubuntu Core) | Whole system declared in one config | Strong idea, but means leaving Ubuntu and relearning the stack. Keep as a future option. |

Option B feels like "my own OS" — boot USB, walk away, get your server — while staying plain Ubuntu.

## Lifecycle

```
 Mac: scripts/build-iso.sh --release 26.04 ──► homeserver.iso (stock ISO + autoinstall + repo, no secrets) ──► USB
                                                                                           │
 Laptop boots USB ─► Subiquity autoinstall (user, SSH key, disk after confirm) ─► reboot   │
                                                                                           ▼
 first boot: `homeserver setup` wizard (network, data disk, secrets) ─► ansible-playbook site.yml (local)
                                                                                           │
 later, any time: `sudo homeserver apply`  ─► git pull ─► same playbook (idempotent) ◄─────┘
```

## Repo layout

```
home-server-os/
├── autoinstall/
│   └── autoinstall.yaml.tmpl # Subiquity autoinstall; rendered by build-iso.sh to /autoinstall.yaml
├── system/
│   └── homeserver-firstboot.service
├── iso.conf.example          # hostname, admin user, SSH public key (iso.conf is gitignored)
├── .githooks/                # pre-commit + secret-patterns (shared with build-iso.sh)
├── scripts/
│   └── build-iso.sh          # runs xorriso in a Docker container (works on macOS)
├── bin/
│   ├── homeserver            # setup | apply | status | logs | backup | restore | reset | clean
│   ├── reset                 # plan + execute for reset/clean (Python)
│   └── setup-wizard          # whiptail screens for `homeserver setup`  (installed to /usr/local/bin)
├── bootstrap.sh              # adopt an existing Ubuntu laptop (AC-12)
├── ansible/
│   ├── site.yml
│   ├── group_vars/all.yml    # shared defaults: timezone, enabled stacks, reset_folders
│   │                         # per machine: /etc/homeserver/host.yml (wizard answers)
│   └── roles/
│       ├── base/             # admin user + secrets facts, packages, timezone, unattended-upgrades, SSH
│       ├── power/            # lid, sleep, backlight, battery threshold
│       ├── docker/
│       ├── firewall/         # ufw
│       ├── folders/
│       └── stacks/           # copies stacks/*, docker compose up -d
├── stacks/
│   ├── monitoring/compose.yaml
│   ├── dashboard/compose.yaml
│   └── ...
├── secrets.env.example       # real secrets.env is gitignored
├── legacy/setup_netplan.sh  # old manual script, reference only
└── specs/home-server-os/     # this spec
```

## Component design

### Install (AC-1, AC-2)
- `autoinstall/autoinstall.yaml.tmpl` → `/autoinstall.yaml` at the ISO root (Subiquity 24.04+ reads it
  from the install media): identity (hostname, user, SHA-512 password hash asked at build time),
  `ssh.authorized-keys` (public key only), `timezone: Asia/Jakarta`, storage layout `lvm`, `ssh.allow-pw: false`.
  Values come from `iso.conf` and are validated before being substituted.
- No `packages:` list: git and ansible-core are installed by first boot after the wizard has set up the
  network, so installing on an offline (Wi-Fi-only) laptop can't fail on packages missing from the ISO.
- `interactive-sections: [storage]` by default so the disk is confirmed on screen (AC-2);
  `build-iso.sh --yes-wipe` drops it for fully hands-off installs.
- `late-commands` copy the repo from the ISO (`/cdrom/homeserver/`) to `/target/opt/homeserver`,
  install and enable `system/homeserver-firstboot.service`, and link `/usr/local/bin/homeserver`.
  The copy has no `.git`, so the first `homeserver apply` turns it into a clone of the repo remote (T4).
- `build-iso.sh --release 24.04|26.04`: downloads that release's current point ISO and checks it against
  `SHA256SUMS`, adds `autoinstall` to every `/casper/*vmlinuz` GRUB line, maps `/autoinstall.yaml`,
  the patched `grub.cfg` and a copy of the repo into the image (`xorriso ... -boot_image any replay`,
  keeping BIOS + UEFI boot). Refuses to build if the staged repo has a `secrets.env` or text matching
  `.githooks/secret-patterns`. Runs itself in `ubuntu:24.04` via Docker when xorriso isn't installed (macOS).
  Refuses to build until `bin/homeserver` and the first-boot unit exist (T4).
- The playbook reads `ansible_distribution_version` and supports both releases; release-specific
  differences live in `roles/*/vars/<version>.yml`. Runs inside
  `docker run ubuntu` so it works from the Mac.

### First boot & setup wizard (AC-3, AC-22 – AC-25)
- `homeserver-firstboot.service` (oneshot, `TTYPath=/dev/tty1`, `Before=getty@tty1.service`,
  `ConditionPathExists=!/etc/homeserver/.setup-done`) runs `homeserver firstboot` on the laptop screen:
  wizard if there are no answers yet, then apply. The login prompt appears after it ends, whatever the result.
  `.setup-done` is written only by a successful apply, so a failed setup runs again next boot without
  re-asking (answers are already saved).
- `/etc/profile.d/homeserver.sh` runs `sudo homeserver firstboot` on SSH login until setup is done.
  All `homeserver` commands take `/run/homeserver.lock`; if the console wizard holds it, SSH users are told
  to finish on screen or `sudo systemctl stop homeserver-firstboot && sudo homeserver setup`.
- `bin/setup-wizard` is Python 3 + PyYAML (both already on Ubuntu Server, cloud-init depends on them):
  it parses `ip -j` / `lsblk -J` output, which bash can't do without `jq`. whiptail UI, plain-text fallback.
- Wizard screens (whiptail, plain-text fallback):
  1. **Network** — interfaces from `ip -j link` + `/sys/class/net/*/wireless` (Docker/veth/bridges hidden):
     name, Ethernet/Wi-Fi, MAC, link; Ethernet with a cable listed first. Pick one → static (default) or DHCP.
     Wi-Fi: SSID typed, hidden passphrase (8–63 chars, stored in `secrets.env`). v1 has no SSID scan, and a
     wrong passphrase shows up as "Internet: NOT reachable" after applying (then roll back and re-run).
     Needs `wpasupplicant`; if missing the wizard says to use Ethernet for the first setup.
  2. **Static values** — pre-filled from the current lease (`ip -j addr`, `ip -j route`):
     prefix and gateway from the lease, DNS `1.1.1.1, 8.8.8.8`, suggested address `<subnet>.200`
     (middle of the subnet if it's smaller than that), skipping the gateway and the current lease.
     `arping -D` (or `ping` if arping is missing) checks it's free; if taken, tries the next 20.
     Note on screen: "or keep DHCP and reserve this MAC on your router".
  3. **Data disk** — `lsblk -J` minus the OS disk: OS disk (default) or another disk/partition.
     Skips the OS disk (anything mounted at `/`, `/boot`, swap) and the installer USB (iso9660).
     Existing filesystem → its UUID is saved; the folders role (T8) mounts it at `/srv/homeserver/data`.
     Empty disk → formatted ext4 (label `homeserver-data`) only after typing the device name, and only
     after the summary is confirmed.
  4. **Secrets** — hidden input per key from `secrets.env.example` (`CF_TUNNEL_TOKEN`, `NOTIFY_URL`, ...),
     or "load from USB": lists mounted removable media, reads a `secrets.env` there.
  5. **Summary** → confirm → write `/etc/homeserver/host.yml` + `/etc/homeserver/secrets.env` (0600),
     atomically → apply network (below) → `homeserver apply`.
  The backup step (destinations, restic password) is added to the wizard by T8c.
- Answers live in `host.yml`, so `apply` and `reset` never ask again unless `homeserver setup [section]`
  or `reset --reconfigure`.
- Results go to `/var/log/homeserver/provision.log`; a short summary goes to `/etc/issue.d/` so
  it shows on the laptop screen.

### Prior art: `legacy/setup_netplan.sh`
The existing manual script (static IP / DHCP via netplan, lid-close ignore via logind) is the
source for the `network` and `power` roles. Kept as-is under `legacy/` for reference; not run by provisioning.
Carried over: static vs DHCP choice, `IP_CIDR`/`GW`/`DNS` inputs (default DNS `1.1.1.1, 8.8.8.8`),
the three `HandleLidSwitch*=ignore` keys, the status view (becomes `homeserver status`).
Changed when porting:
- Hard-coded `enp2s0` → `match: name: "en*"` + `set-name: lan0` (NIC names differ per laptop).
- Overwrites `50-cloud-init.yaml` → own file `60-homeserver.yaml`, and cloud-init network config
  disabled (`/etc/cloud/cloud.cfg.d/99-disable-network-config.cfg`) so it can't regenerate/override it.
- `netplan apply || true` hides failures → fail loudly; when applied over SSH use `netplan try`
  semantics (auto-revert) so a bad IP can't lock you out.
- `sed` edits on `/etc/systemd/logind.conf` → drop-in under `logind.conf.d/` (survives package upgrades, idempotent).
- Lid ignore alone doesn't stop idle/other suspend → also mask sleep targets (AC-5).

### Network (AC-4)
- **Owned by the wizard, not Ansible**, so there's one renderer: `/etc/netplan/60-homeserver.yaml`
  (0600, `renderer: networkd`), `ethernets:` or `wifis:`, matched by MAC. The interface keeps its kernel
  name (no `set-name`: a rename only takes effect after reboot, which breaks apply-and-confirm).
- Before applying: existing `/etc/netplan/*.yaml` (e.g. the installer's `50-cloud-init.yaml`) move to
  `/etc/homeserver/netplan-previous/`; cloud-init network config is disabled; `netplan generate` must pass.
- Rollback (AC-4): `systemd-run --on-active=180 homeserver revert-network` is scheduled, then
  `netplan apply`. The wizard shows the new address and whether the internet works; "keep" stops the timer.
  If the change can cut the SSH session (a new static address, or DHCP; `ss` shows sessions since env vars
  don't survive sudo), the wizard says to reconnect and run `sudo homeserver confirm-network` within 3 minutes,
  writes `/var/lib/homeserver/apply-after-confirm`, applies netplan with SIGHUP ignored and exits 20 without
  starting the install; `confirm-network` then keeps the settings and runs `homeserver apply` (found on the first
  real server: before this, setup stopped half-done when the session dropped). `netplan try` isn't used because its confirmation has to come from the session that dies.

### Password gate (AC-34) — removed 2026-11-26

The Caddy basic-auth gate (added 2026-11-25) was removed with the switch to Komodo/Nexterm (user decision):
those apps have their own logins, plus single sign-on through the optional Pocket ID; Cloudflare Access can
still be put in front of any hostname. The tunnel points straight at the containers again.

### Ansible runtime
- `ansible/ansible.cfg` (via `ANSIBLE_CONFIG`) and `ansible/requirements.yml`: Ubuntu's `ansible-core` has no
  collections, so `homeserver apply` installs `community.general` (>=9,<11; `timezone`, `ufw`) into
  `ansible/collections/` (gitignored, excluded from the ISO). Needs galaxy.ansible.com on first apply.
- `base` sets two facts other roles use: `base_admin_user` (the UID 1000 account the installer created) and
  `base_secrets` (parsed from `/etc/homeserver/secrets.env`, `no_log`). SSH drop-in is `10-homeserver.conf`
  (sshd keeps the first value it reads, so it wins over the installer's `50-cloud-init.conf`), validated with
  `sshd -t`; reloaded with `systemctl try-reload-or-restart` because sshd is socket-activated on 24.04+.

### Power (AC-5)
- `/etc/systemd/logind.conf.d/homeserver.conf`: `HandleLidSwitch=ignore`,
  `HandleLidSwitchExternalPower=ignore`, `HandleLidSwitchDocked=ignore`.
- `systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`.
- Screen off after 60 s: `consoleblank=60` via `/etc/default/grub.d/90-homeserver.cfg` + `update-grub`,
  effective from the next boot (`/sys/module/kernel/parameters/consoleblank` is read-only, found on the real server).
- Every `charge_control_end_threshold` under `/sys/class/power_supply` is set to 80 through
  `/etc/tmpfiles.d/homeserver-battery.conf` (re-applied each boot; sysfs doesn't persist). Old batteries
  swell when held at 100% for years. Laptops without the file are left alone.

### Docker (AC-6)
- Ubuntu's conflicting packages removed (`docker.io`, `docker-compose-v2`, `containerd`, `runc`, ...), then Docker's
  deb822 repo (`/etc/apt/sources.list.d/docker.sources`, suite = release codename; Docker supports noble and resolute)
  + `docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin`; admin user in `docker` group.
- `/etc/docker/daemon.json`: `log-driver: local` with size limits, so logs don't fill the disk.

### Firewall (AC-8)
- `ufw default deny incoming`, `default allow outgoing`, allow TCP 22 from the LAN subnet
  (`ansible_default_ipv4.network/prefix`, so it follows DHCP or static) and from `homeserver_network_subnet`
  (172.30.0.0/24, for SSH through the tunnel container). The SSH rules are added before ufw is enabled.
- **Why no app publishes ports:** ports published by Docker (`ports: "8080:80"`) skip UFW entirely, so any
  published port would be open to the LAN. Apps publish nothing; the tunnel container reaches them on the
  `homeserver` network and Zero Trust puts the login in front (see below).

### Cloudflare Tunnel (AC-7) and app networking (AC-8)

*Changed 2026-11-25 (user decision): no app publishes a port; cloudflared runs in Docker.*
- `stacks` role creates the external Docker network `homeserver` with a fixed subnet
  (`homeserver_network_subnet: 172.30.0.0/24`, play var in `site.yml`) before any stack starts. Every service joins
  it; no service has `ports:` or `network_mode` (unit-tested).
- `stacks/tunnel`: `cloudflare/cloudflared` with `tunnel --no-autoupdate run`, `TUNNEL_TOKEN` from the stack's
  `.env` (0600), `extra_hosts: host.docker.internal:host-gateway`. Added to the active stacks only when
  `CF_TUNNEL_TOKEN` is set (otherwise a message says how to add it).
- Tunnel public hostnames in the Zero Trust dashboard point at container names: `http://komodo-core:9120`,
  `http://nexterm:6989`, `http://backrest:9898`, `http://pocket-id:1411` (if installed); SSH at
  `ssh://host.docker.internal:22`. Apps you add in Komodo join `homeserver` the same way.
- Trade-offs accepted: SSH through the tunnel now depends on Docker running (LAN SSH and the console don't);
  Nexterm runs on the `homeserver` network rather than the host network its docs recommend, so it loses
  Wake-on-LAN; it reaches this server as `host.docker.internal`.
- The host cloudflared role is gone; `homeserver reset` still disables a host `cloudflared.service` left over from
  a hand-made setup.

### Folders (AC-9)
```
/srv/homeserver/
├── stacks/<name>/        # default stacks: compose.yaml + .env (0600), managed by Ansible, don't hand-edit
├── komodo/              # Komodo Periphery root: stacks/repos you create in Komodo; Ansible never touches them
├── data/<app>/           # bind mounts; the data disk is mounted here if one was chosen (AC-24)
└── backups/              # DB dumps (T8b)
```
- `folders` role mounts the chosen data disk by UUID with `nofail,x-systemd.device-timeout=10s`
  (`ansible.posix.mount`, added to `requirements.yml`), so a missing disk never blocks boot.
- `stacks` role: copies `stacks/<name>/` from the repo, writes `.env` (single-quoted values: `TZ`,
  `HOMESERVER_DATA` and the stack's keys from `stacks_env`, refusing secrets that contain `'`), then
  `docker compose up -d --remove-orphans` per stack (changed only when compose created/recreated/started/removed
  something). Enabled stacks: `stacks_enabled` in role defaults.

### Default app stacks (AC-9) — changed 2026-11-26

*User decision: only these apps.* Monitoring, logs, dashboard and container management now come from Komodo;
Beszel, Uptime Kuma, Dozzle, Homepage, Dockge, Watchtower and the gate were removed. No app publishes a port
(unit-tested); each is reached through the tunnel by container name.

| Stack | App | Tunnel target | Notes |
| --- | --- | --- | --- |
| tunnel | **cloudflared** | — | Started once `CF_TUNNEL_TOKEN` is set. |
| komodo | **Komodo** v2 (Core + Periphery) + **FerretDB** on **postgres-documentdb** | `http://komodo-core:9120` | FerretDB instead of MongoDB: no AVX CPU needed, and the nightly Postgres dump covers it. Periphery connects out to `ws://komodo-core:9120` as the server named after the hostname; Core/Periphery keys in `data/komodo/keys`. Root directory `/srv/homeserver/komodo` (same path inside/outside). User registration off; first admin from `KOMODO_ADMIN_USERNAME`/`_PASSWORD`, so the stack only starts once both are set. OIDC on when Pocket ID is installed and `KOMODO_OIDC_CLIENT_ID` is set (provider = `POCKET_ID_URL`, callback `<KOMODO_URL>/auth/oidc/callback`). |
| nexterm | **Nexterm** (`nexterm/aio`) | `http://nexterm:6989` | SSH/VNC/RDP in the browser; `ENCRYPTION_KEY` generated once (losing it makes saved credentials unreadable). SQLite in `data/nexterm`. OIDC configured in Nexterm's own settings. |
| backup | **Backrest** | `http://backrest:9898` | UI only, over the host's restic repositories (see Backups). |
| pocket-id | **Pocket ID** v2 (optional) | `http://pocket-id:1411` | Passkey-only OIDC provider. Started only when `POCKET_ID_URL` is set; `ENCRYPTION_KEY` generated once; `TRUST_PROXY=true`. SQLite in `data/pocket-id`. |

- **Generated secrets** (AC-36): `KOMODO_DB_PASSWORD`, `KOMODO_JWT_SECRET`, `KOMODO_WEBHOOK_SECRET`,
  `NEXTERM_ENCRYPTION_KEY`, `POCKET_ID_ENCRYPTION_KEY` are written to `secrets.env` by the base role (64 hex chars)
  only when empty, and never asked in the wizard; `secrets.env` is in the nightly backup because a restore needs them.
- **Retired stacks:** the stacks role stops (`docker compose down`) and deletes the folder of any stack in
  `/srv/homeserver/stacks` that isn't active any more (removed from the repo, or its setting emptied). App data
  under `/srv/homeserver/data` is kept; `homeserver clean` removes it.
- **Updates (AC-26, changed):** no Watchtower. `homeserver update` pulls new images for the base stacks and
  restarts changed ones; stacks created in Komodo update from Komodo.

### Re-apply (AC-10)
`homeserver apply` = install git + ansible-core if missing → `git pull --ff-only` if `/opt/homeserver` is a
clone (the copy from the USB isn't; see open question on the repo remote) → `ansible-playbook -c local
-i localhost, ansible/site.yml -e @/etc/homeserver/host.yml`, output appended to
`/var/log/homeserver/provision.log` with `=== apply` / `=== result ok|failed` markers, and a one-line
result in `/etc/issue.d/homeserver.issue` (shown above the console login).
Each role uses Ansible modules (not shell) so a second run reports `changed=0`.
`homeserver status` shows service health, tunnel status and running stacks.

### Adopt & reset an existing laptop (AC-12 – AC-21, AC-27)

```
curl -fsSL <raw URL>/bootstrap.sh | sudo REPO_URL=<git URL> bash   # or: sudo ./bootstrap.sh from a copy
sudo homeserver reset [--dry-run] [--reconfigure]                   # plan → folders → backup? → hostname → wipe → apply
sudo homeserver clean                                               # same picker and confirmation, folders only
```

**bootstrap.sh** checks Ubuntu 24.04/26.04, installs `git ansible-core whiptail python3-yaml`, puts the repo in
`/opt/homeserver` (`git clone $REPO_URL`, or a copy of the folder it runs from, keeping `.git`), links
`/usr/local/bin/homeserver`, installs `homeserver-firstboot.service` + the SSH profile hook (inert once setup is
done), then asks (on `/dev/tty`, so it works piped) whether to run `homeserver setup`.

**bin/reset** (Python, reuses the wizard's whiptail/text UI) has three parts:
- `reset|clean` (interactive, holds the homeserver lock): builds the plan, folder picker, shows the plan
  (also saved to `/var/lib/homeserver/<mode>-plan.txt`), asks about a backup, asks for the hostname
  (or `--confirm=<hostname>`; required when not in a terminal), writes `/var/lib/homeserver/<mode>-plan.json`.
  `--dry-run` stops after showing the plan.
- `homeserver reset` then releases the lock and starts `systemd-run --unit=homeserver-reset homeserver reset-execute`,
  following `/var/log/homeserver/reset.log` until the unit ends; disconnecting doesn't stop it (AC-16).
- `execute` (in that unit, lock taken again): runs the plan, then `homeserver apply` unless `--reconfigure`
  removed `host.yml` + `.setup-done` (then the setup questions come back at the next boot or SSH login).
  Ends with `=== reset result ok|failed: …`. `clean` executes in the foreground and restarts the apps.

**What "fresh" means**
- Packages: purge `apt-mark showmanual` minus the installer's list (`/var/log/installer/initial-status.gz`, dpkg
  status format) minus a keep set (openssh, sudo, git, ansible-core, python3, python3-yaml, whiptail, netplan.io,
  cloud-init, `linux-*`), then `autoremove --purge`. If the installer list is missing (some adopted laptops),
  packages are **not** purged and the plan says so, rather than guessing. (Replaces the earlier
  "showmanual minus ubuntu-server dependencies" fallback, which could purge things the system needs.)
- Changed or missing conffiles (`dpkg --verify`, `c` marker) are restored with
  `apt-get install --reinstall -o Dpkg::Options::=--force-confask,confnew,confmiss`, except openssh's (SSH access)
  and those of packages being purged.
- Docker: all containers removed, `docker system prune -af --volumes`, Docker purged with the packages, then
  `/var/lib/docker` and `/var/lib/containerd` deleted.
- cloudflared and the backup timer disabled; `ufw --force reset`; files the roles wrote are removed
  (logind/grub/tmpfiles drop-ins, auto-upgrades, Docker/Cloudflare apt sources + keys, `/etc/docker`); sleep targets unmasked.
- Services/timers in `/etc/systemd/system` and files in `/etc/cron.d` that no package owns (`dpkg -S`), plus root's
  crontab, are disabled and deleted; `homeserver-firstboot.service` is kept.
- Users (AC-27): every account with UID 1000–59999 except the admin — the account that ran `sudo`
  (`SUDO_USER`; UID 1000 only when there is no sudo user), so an adopted laptop whose owner isn't UID 1000
  keeps its login: `loginctl terminate-user`,
  `pkill -KILL`, `crontab -r`, `userdel -r`.
- Repo: if `/opt/homeserver` is a clone: `git fetch` → `reset --hard @{upstream}` → `clean -fdx` (skipped quietly offline).

**Kept on purpose (AC-16):** admin user + `~/.ssh`, the SSH drop-in (removing it mid-reset would re-enable
passwords until apply), hostname, `/etc/homeserver/` (answers + secrets), the netplan file, `/var/log/homeserver`,
`/var/lib/homeserver`, the data-disk fstab entry.

**Folder picker (AC-18 – AC-21)**
- Candidates: the defaults below, every folder directly under `/srv`, `/srv/homeserver`, `/opt`, `/data`, `/mnt`,
  the admin's non-hidden home folders (default remove), and any `--keep/--clean/--remove` path. Each row shows the
  action, `du -sh` size (10 s limit) and "mount". Select a row to change keep/clean/remove; "+add" adds a path.

  | Folder | Default |
  | --- | --- |
  | `/srv/homeserver/data` | clean |
  | `/srv/homeserver/stacks` | remove (re-created by apply) |
  | `/srv/homeserver/komodo` | clean |
  | `/srv/homeserver/backups` | clean (decision Q10) |
  | `/srv/homeserver/backrest`, `/srv/homeserver/restore` | remove |
  | anything else found | remove (a mount point: clean) |

- Protected (AC-20): `~/.ssh`, `/etc/homeserver`, `/opt/homeserver`, `/mnt/backup`, `/var/log/homeserver`,
  `/var/lib/homeserver`, the backup target: refused if picked, if inside one, or if containing one (so `/`, `/home`,
  `/var`, `/opt` are refused too). Everything inside `/etc`, `/usr`, `/boot`, `/proc`, `/sys`, `/dev`, `/run`,
  `/var/lib/dpkg`, `/var/lib/apt` is refused. Paths are resolved with `realpath` first. `/mnt/backup` is skipped by
  name before any `stat`, so listing folders never wakes the USB automount.
- Executing: deepest path first; a folder with a more specific path inside keeps that path (and the folders
  leading to it). clean = delete contents; remove = delete the folder; a mount point is only emptied, never
  unmounted. Symlinks are deleted, not followed.
- Backup before wiping (AC-17): `tar -czf <dir>/homeserver-<mode>-<host>-<time>.tar.gz` of every non-keep folder +
  `/etc/homeserver`; the target can't be inside a folder being cleaned or removed. It runs first in `execute`;
  if it fails, nothing is wiped.

**Why not snapshot/rollback instead?** A Btrfs/LVM snapshot of the fresh install would make reset
instant, but only works for laptops installed from the ISO with that layout; the current laptop
wasn't. Possible v2 for ISO-installed machines: take an LVM snapshot right after first boot.

### Backups, changed 2026-11-30 (AC-28, AC-29, AC-39, AC-40)

*User decision: backups become optional; what to back up is discovered instead of listed; the host timer stays
the scheduler; an optional webhook (e.g. n8n) reports each run.* Discussed alternatives:
- **Komodo procedure as scheduler:** no Komodo → no backups (Komodo was down for a day on 2026-11-26 from the
  FerretDB permission bug), and restore would need Komodo first. Rejected.
- **n8n as scheduler:** it decides *when*, not *what*; it would need the Docker socket or root SSH from an
  internet-facing app, and gives no encryption/dedup/retention. Kept as an optional receiver of the webhook.

`bin/backup-plan` (Python, pure functions + unit tests) reads `docker inspect` of every container and prints the
plan as JSON: `{"paths": [...], "dumps": [{"container", "kind", "dir"?}]}`. `homeserver backup` dumps with that
list, backs up `paths + dumps + host.yml + secrets.env`, then posts the result to `BACKUP_WEBHOOK_URL` if set.

How a stack opts out or in (documented in `docs/operations.md`):

```yaml
labels:
  homeserver.backup: "false"                         # skip this container completely
  homeserver.backup.exclude: /srv/app/cache          # skip some of its mounts
  homeserver.backup.db: sqlite                       # dump SQLite (can't be detected from the image)
  homeserver.backup.db.dir: /srv/homeserver/data/app # where its *.db files are
```

### Backups (AC-28 – AC-33), first version
### Backups (AC-28 – AC-33)

*Changed 2026-11-24 (user decision): restic runs on the host; Backrest is only the UI.* Backrest's
`config.json` isn't a documented format (field names are visible in its Go package, version/clock/guid aren't)
and Backrest rewrites the file, so Ansible can't own it without fighting it on every apply.

```
02:00  homeserver-backup.timer → `homeserver backup`
         1. db-dump: every running container with homeserver.backup.db=… → /srv/homeserver/backups/db/
         2. for each /etc/homeserver/restic/<destination>.env:
              restic backup --tag nightly data/ komodo/ backups/db/ /etc/homeserver/{host.yml,secrets.env}
              restic forget --tag nightly --keep-daily 7 --keep-weekly 4 --keep-monthly 6 [--prune on Sundays]
         3. "=== backup result ok|failed: <destinations>" in /var/log/homeserver/backup.log,
            last success per destination in /var/lib/homeserver/backup-<name>.ok (shown by `homeserver status`)
```

- **Dumps run on the host**, so nothing needs a Docker socket beyond what the host already has.
  SQLite apps (Nexterm, Pocket ID) carry `homeserver.backup.db: sqlite` + `homeserver.backup.db.dir`; Komodo's
  Postgres carries `homeserver.backup.db: postgres`. SQLite files matched: `*.db`, `*.sqlite`, `*.sqlite3`
  (a unit test checks the folder is one of the container's mounts); every `*.db` there is copied with SQLite's
  online backup API, which is safe while the app writes. Postgres/MySQL read user/password from the container env.
- **Destinations** (wizard step "backup", saved in `host.yml`; secrets in `secrets.env`). The `backup` role turns
  them into `/etc/homeserver/restic/<name>.env` (0600, single-quoted values) and removes files of deleted ones:

  | Type | restic repo | From the wizard |
  | --- | --- | --- |
  | USB disk (`local`) | `/mnt/backup/homeserver-restic` | disk (formatted ext4 `homeserver-backup` only after typing its name); fstab `noauto,x-systemd.automount,nofail`, so an unplugged disk fails only that destination |
  | Google Drive (`rclone`) | `rclone:gdrive:homeserver-backup` | own OAuth client ID/secret → `rclone authorize "drive" "<base64 {client_id, client_secret, scope: drive.file}>"` on the Mac → pasted token → `/etc/homeserver/rclone/rclone.conf` (0600) |
  | S3-compatible | `s3:<endpoint>/<bucket>/homeserver` | endpoint, bucket, access key, secret |
  | SFTP | `sftp:<user>@<host>:<path>` | host, user, folder; root's ed25519 key is created and shown to add on the other machine; `-oStrictHostKeyChecking=accept-new -oBatchMode=yes` |

- A changed destination file notifies a handler that runs `homeserver backup init`: reaches each repository
  and creates it if missing (AC-30's reachability check), so a wrong setting fails the apply, not the 02:00 run.
- **Restic password:** typed or generated (24 random bytes, URL-safe) in the wizard, shown once; the wizard
  continues only after the last 4 characters are typed back (AC-31). Stored in `secrets.env` and
  `/etc/homeserver/restic/password` (0600).
- **Backrest (UI only):** `stacks/backup`, tunnel target `http://backrest:9898`, state in `/srv/homeserver/backrest/` (outside
  `data/`, so the backup doesn't back up its own cache), rclone login mounted at `/root/.config/rclone`, USB disk
  at `/mnt/backup` (`rslave`), UI restores land in `/srv/homeserver/restore`. Connect each repository once in its
  UI using `sudo homeserver backup-info`.
- **Restore** (`homeserver restore [destination]`): pick destination → `restic snapshots` → snapshot (default
  latest) → type the hostname → stop every compose stack → `restic restore --target / --include data, komodo,
  backups/db` → put SQLite dumps back over the live files (removing stale `-wal`/`-shm`), re-import Postgres/MySQL
  dumps into the started DB container → start the stacks.
- Not done yet: push notification when a backup fails (Komodo alerters could do this later).

### Docker repair and reinstall (AC-37, AC-38), added 2026-11-30

The post-reset network fault (two `br-*` bridges with the same subnet, 2026-11-26) lived in the *running kernel*,
which deleting files can't fix. So: `docker repair` cleans the kernel state with Docker stopped; `docker reinstall
--force` and `reset` purge, delete Docker's state, **reboot**, and apply again after boot.

```
docker repair:   stop docker.socket, docker, containerd → ip link delete docker0, br-*, veth*
                 → iptables/ip6tables: delete rules that jump to DOCKER* chains, flush + delete DOCKER* chains
                   (filter + nat; ufw chains untouched) → start containerd, docker → homeserver apply
docker reinstall --force:
                 confirm hostname → stop stacks → purge docker-ce, docker-ce-cli, containerd.io, plugins
                 → rm /var/lib/docker /var/lib/containerd /etc/docker → network cleanup as above
                 → touch /var/lib/homeserver/apply-after-boot → reboot
after boot:      homeserver-after-boot.service (ConditionPathExists=…/apply-after-boot) → `homeserver after-boot`:
                 removes the marker; host.yml present → apply (log + "=== … result" line), otherwise the
                 first-boot setup questions take over (reset --reconfigure)
```

### Secrets (AC-11, AC-23)
- Entered in the wizard at first boot (typed/pasted, or `secrets.env` loaded from a USB stick).
  Stored only in `/etc/homeserver/secrets.env` (0600 root); Ansible reads it with `no_log: true`.
- The ISO and repo hold no secrets, so the ISO can be shared or kept on any USB.
- `secrets.env.example` in git lists only the keys the secrets screen asks (AC-41, changed 2026-11-30): four
  required, the Pocket ID group behind a yes/no; Wi-Fi and backup keys are asked on their own screens;
- `secrets.env.example` comments are the help text the wizard shows; `.githooks/pre-commit` blocks `secrets.env`
  and strings like `eyJhIjoi` (tunnel token prefix).
- Later: SOPS + age, if you want encrypted secrets in git.

## Risks

- Autoinstall wipes disks → mitigated by AC-2 default confirmation.
- Auto-updates can break an app → databases opted out; previous image kept until next prune; notify on every update.
- Wi-Fi server drops off the network more often than Ethernet → wizard recommends Ethernet.
- Laptop NIC/driver quirks → netplan `match`, and Ubuntu 26.04 installs OEM/HWE kernels by default.
- Data lost on reinstall if it lives on the OS disk → backups stack + Q5.
