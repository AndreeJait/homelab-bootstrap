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
│   ├── homeserver            # setup | apply | reset | clean | status | logs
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
│       ├── cloudflared/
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
  If an SSH session is on an address that's going away (`ss` shows sessions; env vars don't survive sudo),
  the wizard first says: reconnect to the new address and run `sudo homeserver confirm-network`
  within 3 minutes. `netplan try` isn't used because its confirmation has to come from the session that dies.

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
- Screen off after 60 s: `consoleblank=60` via `/etc/default/grub.d/90-homeserver.cfg` + `update-grub`
  for next boots, and written to `/sys/module/kernel/parameters/consoleblank` now.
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
  (`ansible_default_ipv4.network/prefix`, so it follows DHCP or static). The SSH rule is added before ufw is enabled.
- **Important gotcha:** ports published by Docker (`ports: "8080:80"`) skip UFW entirely.
  Rule: every stack publishes on `127.0.0.1` only (`"127.0.0.1:8080:80"`). cloudflared runs on the
  host, so it reaches `localhost:8080` and Zero Trust puts the login in front. A stack that must be
  reachable on the LAN sets `lan: true` in `group_vars` and gets an explicit UFW rule.

### Cloudflare Tunnel (AC-7)
- Install `cloudflared` from Cloudflare's apt repo (`cloudflare-public-v2.gpg`, suite `any`). Own unit
  `/etc/systemd/system/cloudflared.service` runs `cloudflared --no-autoupdate tunnel run` with
  `EnvironmentFile=/etc/homeserver/cloudflared.env` (`TUNNEL_TOKEN=`, 0600): unlike `cloudflared service install`,
  a changed token is picked up on the next apply and the token isn't visible in the unit or `ps`.
  Remotely-managed tunnel: hostnames and Access policies stay in the Zero Trust dashboard.
  Empty `CF_TUNNEL_TOKEN` → the role is skipped with a message (AC-23).
- Runs on the host (not in Docker) so SSH-over-tunnel keeps working even if Docker is broken.

### Folders (AC-9)
```
/srv/homeserver/
├── stacks/<name>/        # default stacks: compose.yaml + .env (0600), managed by Ansible, don't hand-edit
├── user-stacks/<name>/   # your own apps, managed in Dockge; Ansible never touches them
├── data/<app>/           # bind mounts; the data disk is mounted here if one was chosen (AC-24)
└── backups/              # DB dumps (T8b)
```
- `folders` role mounts the chosen data disk by UUID with `nofail,x-systemd.device-timeout=10s`
  (`ansible.posix.mount`, added to `requirements.yml`), so a missing disk never blocks boot.
- `stacks` role: copies `stacks/<name>/` from the repo, writes `.env` (single-quoted values: `TZ`,
  `HOMESERVER_DATA` and the stack's keys from `stacks_env`, refusing secrets that contain `'`), then
  `docker compose up -d --remove-orphans` per stack (changed only when compose created/recreated/started/removed
  something). Enabled stacks: `stacks_enabled` in role defaults.

### Default app stacks (AC-9) — recommended

All published ports bind to `127.0.0.1` (a unit test enforces it): Beszel 8090, Uptime Kuma 3001,
Dozzle 8081, Homepage 3000, Dockge 5001. Point Cloudflare Tunnel public hostnames at `http://localhost:<port>`.

| Stack | App | Why |
| --- | --- | --- |
| monitoring | **Beszel** | Light CPU/RAM/disk/temp + per-container history; a few MB of RAM. Netdata is the heavier alternative. |
| monitoring | **Uptime Kuma** (`:2`) | Checks your sites/tunnel hostnames, notifies Telegram/Discord when down. |
| monitoring-agent | **Beszel agent** | Host network, talks to the hub over a unix socket. Needs the hub's key + universal token, which only exist after the hub's first start: set `BESZEL_KEY`/`BESZEL_TOKEN` with `homeserver setup secrets`, and the stack is added on the next apply. In Beszel, add the system with host `/beszel_socket/beszel.sock`. |
| logs | **Dozzle** | Live container logs in the browser, no database. |
| dashboard | **Homepage** | One start page with container status + resource widgets. Needs `HOMEPAGE_ALLOWED_HOSTS` (asked in the wizard) to be opened via the tunnel hostname. Config in `data/homepage`, seeded once from `config-seed/` and then yours. |
| manage | **Dockge** | Web UI for your own compose apps in `user-stacks/` (kept separate so `homeserver apply` never overwrites your edits). |
| updates | **Watchtower (maintained fork `nickfedor/watchtower`)** | Auto-updates containers nightly (AC-26): `WATCHTOWER_SCHEDULE` at 03:00 Asia/Jakarta, `WATCHTOWER_CLEANUP=true`, notifications to `NOTIFY_URL` (shoutrrr: Telegram/Discord/...). Containers opt out with label `com.centurylinklabs.watchtower.enable=false`; database containers in the default stacks carry it. The original containrrr/watchtower was archived in Dec 2025 and doesn't work with Docker Engine 29+. |
| backup | **Backrest** | Web UI for restic; nightly encrypted backups to the destinations chosen in setup (see Backups). |

All bound to `127.0.0.1` and published through the tunnel behind Zero Trust Access.

### Re-apply (AC-10)
`homeserver apply` = install git + ansible-core if missing → `git pull --ff-only` if `/opt/homeserver` is a
clone (the copy from the USB isn't; see open question on the repo remote) → `ansible-playbook -c local
-i localhost, ansible/site.yml -e @/etc/homeserver/host.yml`, output appended to
`/var/log/homeserver/provision.log` with `=== apply` / `=== result ok|failed` markers, and a one-line
result in `/etc/issue.d/homeserver.issue` (shown above the console login).
Each role uses Ansible modules (not shell) so a second run reports `changed=0`.
`homeserver status` shows service health, tunnel status and running stacks.

### Adopt & reset an existing laptop (AC-12 – AC-17)

Two commands, so an already-running laptop never needs the USB:

```
curl -fsSL <repo>/bootstrap.sh | sudo bash   # adopt: git + ansible + repo + homeserver CLI
sudo homeserver reset                        # plan → type hostname → backup? → wipe → apply
```

**What "fresh" means** — the reference is what Ubuntu itself installed:
- Packages: `/var/log/installer/` holds the package state from install time (`initial-status.gz`;
  to verify on 24.04 and 26.04). Packages installed since then that the repo doesn't declare are purged.
  Fallback if that file is missing: `apt-mark showmanual` minus the `ubuntu-server` metapackage's dependencies.
- Config: files the playbook manages are removed (netplan `60-homeserver.yaml`, logind drop-in,
  UFW rules → `ufw --force reset`, `/etc/docker`, `/etc/cloudflared`, cron/systemd units we installed).
  Changed files that belong to packages are restored from the package
  (`dpkg --verify` finds them, `apt-get install --reinstall -o Dpkg::Options::=--force-confask,confnew`).
- Docker: all containers, images, volumes, networks removed, then Docker purged with `/var/lib/docker`.
- cloudflared: service uninstalled, `/etc/cloudflared` removed (the tunnel itself stays in the
  Cloudflare dashboard, so the token from secrets works again).
- Folders: whatever the folder picker chose (AC-18); `/opt/homeserver` is always re-cloned fresh.
- Users (AC-27): every user with UID ≥ 1000 except the admin and `nobody` — processes killed
  (`loginctl terminate-user`, `pkill -u`), crontab removed, `userdel -r`. Listed in the plan with home size.

**Folder picker (AC-18 – AC-21)**

Candidates = `reset_folders` from `group_vars` + every top-level dir under `/srv`, `/opt`, `/data`, `/mnt`
+ non-hidden dirs in the admin's home folder + any `--keep/--clean/--remove` path. Each row shows size (`du -sh`)
and owner. UI is `whiptail` (in Ubuntu Server by default) with a plain-text prompt fallback:

```
 Folder                         Size   Action
 /srv/homeserver/data/uptime    120M   [clean ]
 /srv/homeserver/data/beszel     40M   [clean ]
 /srv/homeserver/backups        8.2G   [keep  ]
 /home/andree/projects          2.1G   [keep  ]
 /mnt/external (mount)          1.1T   [keep  ]   remove → acts as clean
 + add path...
```

```yaml
# group_vars/all.yml
reset_folders:            # defaults are only remove or clean (decision Q8)
  - { path: /srv/homeserver/data,    default: clean }    # mount point if on a data disk → clean
  - { path: /srv/homeserver/stacks,  default: remove }   # re-created by apply
  - { path: /srv/homeserver/backups, default: clean }
  - { path: /opt,                    default: clean }    # except /opt/homeserver (re-cloned)
  - { path: "~admin/*",              default: clean }    # non-hidden dirs; ~/.ssh protected
```

- **clean** = `find PATH -mindepth 1 -delete` (keeps the dir, owner and mode). **remove** = `rm -rf PATH`.
- Paths are resolved with `realpath` before checking the protected list (AC-20).
- Order: stop stacks → back up (if chosen) → folder actions → rest of the reset.
- `homeserver clean` = picker + plan + hostname prompt + folder actions only (AC-19), then restarts the
  stacks it stopped.

**Kept on purpose (AC-16):** admin user + `~/.ssh`, `openssh-server`, hostname,
`/etc/homeserver/` (`host.yml` + `secrets.env`, needed to re-setup), the network config while wiping
(re-rendered from `host.yml` at the end), the reset/provision logs.

**Flow**
1. Compute the plan (pure read), print it grouped by category, write it to `reset-plan.txt`.
2. Prompt: `Type the hostname "<name>" to wipe and re-setup:`; anything else aborts with no change.
3. Folder picker (AC-18), then offer backup (AC-17) → `tar` to the given path; reset refuses to back up to the disk being wiped.
4. Re-exec itself with `systemd-run --unit=homeserver-reset --collect` so it survives the SSH
   session and the tunnel going down (AC-16); the caller can follow with `homeserver logs reset`.
5. Wipe in order: stacks → Docker → cloudflared → firewall → managed config → extra packages
   (`apt-get purge` + `autoremove`) → folders. Each step is idempotent, so an interrupted reset is re-run.
6. `git clone` fresh repo, `homeserver apply`, then print the same pass/fail summary as first boot.

**Why not snapshot/rollback instead?** A Btrfs/LVM snapshot of the fresh install would make reset
instant, but only works for laptops installed from the ISO with that layout; the current laptop
wasn't. Possible v2 for ISO-installed machines: take an LVM snapshot right after first boot.

### Backups (AC-28 – AC-33)

```
01:30  homeserver-db-dump.timer (host)  ─► docker exec <db> pg_dump / mysqldump / sqlite3 .backup
                                           └► /srv/homeserver/backups/db/<container>.<ext>
02:00  Backrest plan "nightly"          ─► hook CONDITION_SNAPSHOT_START: check dumps < 1h old (else abort)
                                           └► restic backup → every destination (encrypted)
03:00  Watchtower                       ─► updates containers after a fresh backup
```

- **Dumps run on the host, not in Backrest**, so Backrest needs no Docker socket (socket access = root).
  Backrest mounts data and dumps read-only.
- Default stacks label their DBs: Uptime Kuma and Beszel use SQLite → `homeserver.backup.db=sqlite`
  + `homeserver.backup.db.path=<file>`. Postgres/MySQL labels read user/db from the container's env.
- **Destinations** (wizard step "Backup", or `homeserver setup backup`), saved in `host.yml`, credentials in `secrets.env`:

  | Type | restic repo | Asks for |
  | --- | --- | --- |
  | USB / local disk | `/mnt/backup/restic` (mounted by UUID) | which disk |
  | S3-compatible (S3, R2, B2, Wasabi, MinIO) | `s3:<endpoint>/<bucket>/homeserver` | endpoint, bucket, access key, secret |
  | SFTP | `sftp:user@host:/path` | host, user, SSH key |
  | rclone (Google Drive, OneDrive, Dropbox, ...) | `rclone:<remote>:homeserver-backup` | provider, then token (below) |

- **Google Drive / OneDrive login on a headless server:** the wizard prints
  `rclone authorize "drive"`; you run it on the Mac (browser opens, log in), paste the token back.
  Written to `/etc/homeserver/rclone.conf` (0600), mounted read-only into Backrest.
- Each destination: `restic init` (or reuse an existing repo), test backup of a small file, read it back,
  then saved. Backrest's `config.json` is rendered by Ansible from `host.yml`, so a reset or new laptop
  gets the same plans without clicking in the UI.
- **Restic password:** one per server, generated with 32 random characters (or typed), in `secrets.env`.
  Shown once with a warning to save it in a password manager; restore is impossible without it.
- **Restore** (`homeserver restore`): choose destination → snapshot → folders; stops affected stacks,
  restores files, re-imports dumps (`psql`, `mysql`, copy SQLite file), starts stacks.
- Retention via Backrest plan: `--keep-daily 7 --keep-weekly 4 --keep-monthly 6`, prune Sundays.
- Default selection in the wizard (decision Q11): **USB disk + Google Drive**. Skipping either is allowed;
  skipping both shows a warning that the server has no off-machine backup.
- Google Drive remote created with `scope = drive.file` (rclone can only see files it created, not the
  rest of your Drive) and `root_folder_id` of a `homeserver-backup` folder.

### Secrets (AC-11, AC-23)
- Entered in the wizard at first boot (typed/pasted, or `secrets.env` loaded from a USB stick).
  Stored only in `/etc/homeserver/secrets.env` (0600 root); Ansible reads it with `no_log: true`.
- The ISO and repo hold no secrets, so the ISO can be shared or kept on any USB.
- `secrets.env.example` in git lists the keys with comments; `.githooks/pre-commit` blocks `secrets.env`
  and strings like `eyJhIjoi` (tunnel token prefix).
- Later: SOPS + age, if you want encrypted secrets in git.

## Risks

- Autoinstall wipes disks → mitigated by AC-2 default confirmation.
- Auto-updates can break an app → databases opted out; previous image kept until next prune; notify on every update.
- Wi-Fi server drops off the network more often than Ethernet → wizard recommends Ethernet.
- Laptop NIC/driver quirks → netplan `match`, and Ubuntu 26.04 installs OEM/HWE kernels by default.
- Data lost on reinstall if it lives on the OS disk → backups stack + Q5.
