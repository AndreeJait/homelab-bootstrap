---
feature: home-server-os
status: approved
approved: 2026-11-24
---

# Home Server OS — Tasks

- [x] T1 Repo skeleton, `.gitignore`, `secrets.env.example`, pre-commit hook — AC-11, AC-23 — `.gitignore`, `.githooks/`
- [x] T2 `autoinstall/autoinstall.yaml.tmpl` with storage confirmation + late-commands (boot test in T9) — AC-1, AC-2 — `autoinstall/`
- [x] T3 `scripts/build-iso.sh` (Docker + xorriso, checksum verify, `--release`, `--yes-wipe`, repo on ISO, refuse secrets) — AC-1, AC-2 — `scripts/` (real ISO build + install verified in T9)
- [x] T4 `bin/homeserver` + `homeserver-firstboot.service` + SSH profile hook — AC-3, AC-10 — `bin/`, `system/`, `ansible/site.yml` (on-device test in T9)
- [x] T4b Setup wizard: network (interfaces, DHCP/static recommendation, Wi-Fi), data disk, secrets, `host.yml`, network rollback — AC-4, AC-22 – AC-25 — `bin/setup-wizard`, `tests/` (on-device test in T9; Wi-Fi SSID scan not done yet)
- [x] T5 Roles `base`, `power` — AC-5 — `ansible/roles/{base,power}/` (on-device test in T9). No `network` role: the wizard owns netplan (T4b).
- [x] T6 Roles `docker`, `firewall` — AC-6, AC-8 — `ansible/roles/{docker,firewall}/` (on-device test in T9). The 127.0.0.1 publish rule is enforced by the stacks in T8.
- [x] T7 Cloudflare Tunnel — AC-7 — now the `tunnel` stack (`stacks/tunnel/`); the host role was replaced on 2026-11-25 (on-device test in T9)
- [x] T8 Roles `folders`, `stacks` + default stacks incl. Watchtower fork + opt-out labels — AC-9, AC-26 — `ansible/roles/{folders,stacks}/`, `stacks/`, `tests/test_stacks.py` (on-device test in T9)
- [x] T8b `homeserver backup`/`db-dump`/`backup-info` + nightly timer, DB labels on default stacks, `backup` role, Backrest UI stack — AC-28, AC-29, AC-33 — `bin/homeserver`, `system/homeserver-backup.*`, `stacks/backup/`, `ansible/roles/backup/` (on-device test in T9; failure notification not done)
- [x] T8c Wizard backup step: destinations (USB, S3-compatible, SFTP, Google Drive with own OAuth client), restic password screen; reachability checked by `backup init` during apply — AC-30, AC-31 — `bin/setup-wizard`, `ansible/roles/backup/handlers/` (on-device test in T9)
- [x] T8d `homeserver restore` — AC-32 — `bin/homeserver` (on-device test in T9 and T10)
- [ ] T9 Test in a VM (QEMU/UTM) for both 24.04 and 26.04 — the on-device check for T2–T8d: build ISO, install offline, wizard (DHCP + static + wrong IP rollback), check every AC; run `homeserver apply` twice → `changed=0`; back up to MinIO (local S3) + a folder, wipe VM, restore, check app data and DBs — all ACs
- [ ] T10 Test on the real laptop: lid closed 30 min, reboot, tunnel back; real backup to USB disk + Google Drive and restore of one app — AC-4, AC-5, AC-7, AC-30, AC-32

- [x] T11 `bootstrap.sh` (adopt) — AC-12 — `bootstrap.sh` (on-device test in T13)
- [x] T12 `homeserver reset`: plan builder, user removal (AC-27), `--reconfigure`, hostname prompt, backup, systemd-run re-exec, wipe steps, re-apply — AC-13 – AC-17 — `bin/homeserver`, `ansible/reset.yml` (on-device test in T13)
- [x] T12b Folder picker (whiptail + text fallback), defaults in `bin/reset`, protected-path check, `homeserver clean` — AC-18 – AC-21 — `bin/homeserver`, `ansible/group_vars/all.yml` (on-device test in T13)
- [ ] T13 Test reset in a VM that was "messed up" on purpose (extra packages, containers, users, edited netplan); verify plan output, wrong-hostname abort, SSH-drop survival, keep/clean/remove per folder, protected paths refused, symlink to `/etc` refused, mount point never removed, and that AC-4 – AC-9 pass after — AC-13 – AC-17
- [x] T14 Password gate (Caddy basic_auth) in front of every web app, hash made only when the password changes — AC-34 — `stacks/gate/`, `ansible/roles/stacks/`, `secrets.env.example` (on-device test in T9/T10) — *removed by T15*
- [x] T15 Switch apps to cloudflared + Komodo (FerretDB) + Nexterm + Backrest + optional Pocket ID; remove gate, Beszel, Uptime Kuma, Dozzle, Homepage, Dockge, Watchtower; generated secrets; stop retired stacks; `homeserver update` — AC-9, AC-26, AC-35, AC-36 — `stacks/`, `ansible/roles/{base,stacks,folders}/`, `bin/`, `secrets.env.example` (on-device test in T9/T10)
- [x] T16 Docker repair + force reinstall with reboot (reset uses it), optional backups, discovered backup paths and
  DB dumps, `backup --plan`, webhook, 36-hour warning, minimal `secrets.env` — AC-28, AC-29, AC-32, AC-37 – AC-41 —
  `bin/{homeserver,reset,setup-wizard,backup-plan}`, `system/homeserver-after-boot.service`,
  `ansible/roles/{backup,stacks,base}/`, `secrets.env.example`, `tests/`, `docs/` (on-device test in T10/T13)

## Verification log

(record commands + results per task here)

### 2026-11-24 — T1, T2, T3 (first pass)
- `shellcheck scripts/build-iso.sh .githooks/pre-commit` → no findings.
- Sourced `scripts/build-iso.sh` and ran its functions in a scratch copy of the repo:
  - `load_config`: valid conf passes; `SERVER_HOSTNAME=Bad_Host` and an SSH key containing `"`/`|` are rejected.
  - `check_repo_ready`: fails with "bin/homeserver is missing" (expected until T4). `--release 22.04` rejected.
  - `render_autoinstall`: output parses as YAML (PyYAML); identity, key, `interactive-sections: [storage]`,
    4 late-commands. With `--yes-wipe`: `interactive-sections` gone, storage layout kept.
  - `patch_grub`: `linux /casper/vmlinuz  ---` and `/casper/hwe-vmlinuz` lines get `autoinstall`; a grub.cfg
    without a casper kernel line fails.
  - `stage_repo`: clean repo staged, `iso.conf` excluded; refused with a 40-char tunnel token, a
    `BEGIN OPENSSH PRIVATE KEY` file, or `x/secrets.env`. (First run found `design.md` mentioning the token
    prefix; pattern tightened to prefix + 20 token chars.)
- Pre-commit hook in a scratch git repo: blocks `secrets.env` and a staged token; allows
  `secrets.env.example` and the patterns file.
- Not yet verified: ISO download, xorriso repack and an actual Subiquity install (needs T4, then T9).

### 2026-11-24 — T4, T4b (first pass)
- `python3 -B -m unittest discover -s tests` → 16 tests OK: interface listing/order, lease + gateway parsing,
  suggested address (.200, skip taken/current, small subnet, /8 without enumerating, none free),
  static validation (7 bad inputs rejected), netplan render (static Ethernet, DHCP Wi-Fi), data-disk
  candidates (OS LVM disk, installer USB and loop devices skipped), secrets example parsing, env round-trip
  with `=`/`&` and 0600 mode, secrets screen (empty keeps current, bad token refused, RESTIC/WIFI not asked).
- `shellcheck bin/homeserver system/homeserver-profile.sh scripts/build-iso.sh` → clean.
  `systemd-analyze verify system/homeserver-firstboot.service` → only "homeserver not installed" (expected).
- Smoke (non-root): `--help`, unknown command → exit 1, `apply`/`setup` → "run it with sudo", `logs nope` refused,
  `status` printed. Found and fixed: `status` exited 1 when only `lo` existed (grep + pipefail) → awk.
- `build-iso.sh` functions re-run: `check_repo_ready` passes; rendered config has 5 late-commands (adds the
  profile hook); staged repo contains `bin/`, `system/`, no `__pycache__`.
- Not verified yet (needs root on a real install, T9): whiptail screens, netplan apply/rollback, disk
  formatting, USB secrets loading, first-boot service on tty1, ansible run.

### 2026-11-24 — T5, T6, T7 (first pass)
- `ansible-playbook --syntax-check -i localhost, ansible/site.yml` → ok (ansible-core 2.16, same as Ubuntu 24.04;
  `community.general` from the PyPI `ansible` 9 bundle because galaxy.ansible.com isn't reachable from the test sandbox).
- `ansible-lint --offline ansible/site.yml ansible/roles` → passed, profile `production`. Fixed on the way:
  role-prefixed variable names (`power_*`, `docker_*`, `base_*`; cross-role facts are `base_admin_user`, `base_secrets`),
  and a documented `noqa` for `systemctl try-reload-or-restart ssh` (no module equivalent; sshd is socket-activated).
- Scratch playbook with sample data: secrets parsing keeps `==` and `&` in values, keeps empty values, skips
  comments; admin user resolves to the UID 1000 account; token checks are boolean (`| length > 0`), which
  ansible-core 2.19+ requires.
- `shellcheck bin/homeserver scripts/build-iso.sh` → clean after adding the collection install + ANSIBLE_CONFIG.
- Not verified yet (needs root on a real install, T9): apt repos for Docker/Cloudflare on 24.04 and 26.04,
  ufw enable over SSH, logind restart, grub update, battery tmpfiles, cloudflared connecting with a real token,
  and a second `homeserver apply` reporting changed=0 (AC-10).

### 2026-11-24 — T8
- Checked current upstream setup before writing stacks: Beszel same-host hub + agent need the hub's KEY and a
  (universal) TOKEN → agent is its own stack, started once both secrets are set; Uptime Kuma recommends tag `2`;
  Homepage ≥ 1.0 requires `HOMEPAGE_ALLOWED_HOSTS` → asked in the wizard (added to `secrets.env.example`).
- `python3 -B -m unittest discover -s tests` → 22 tests OK. New `tests/test_stacks.py`: every published port is
  `127.0.0.1:` (AC-8), only `beszel-agent` uses host networking and publishes nothing, every service has
  `restart: unless-stopped` + `container_name`, every `${VAR}` in a compose file is written to that stack's
  `.env`, and every `stacks_env` key is in `secrets.env.example`. The secrets-screen test was updated for the 3 new keys.
- `ansible-playbook --syntax-check` → ok; `ansible-lint --offline` → passed, profile `production`.
- Scratch playbook rendering the role's templates: `.env` values single-quoted; Beszel agent added only when key
  and token are both set; `notify.env` has `WATCHTOWER_NOTIFICATION_URL` only when `NOTIFY_URL` is set (`&` kept).
- Not verified yet (needs Docker, T9): `docker compose config`/`up` for each stack, images pulling on amd64,
  Homepage seeing containers, Watchtower schedule and notification, data-disk mount.

### 2026-11-24 — T8b, T8c, T8d
- Design change agreed with the user: restic on the host (systemd timer) runs the backups; Backrest is the UI only.
  Reason: Backrest's `config.json` format is undocumented (pkg.go.dev shows field names, not version/clock/guid)
  and Backrest rewrites it. Checked upstream: Backrest hook `onError` values; rclone's shared Google Drive client
  ID is retired in 2026 (own OAuth client needed; Testing-mode logins expire after a week).
- `rclone_authorize_blob` checked against rclone's own example: `{"scope":"drive.readonly"}` encodes to
  `eyJzY29wZSI6ImRyaXZlLnJlYWRvbmx5In0` (compact JSON, standard base64, no padding).
- `python3 -B -m unittest discover -s tests` → 30 tests OK. New: authorize blob, token parsing (JSON, base64,
  wrapped, rejects bad), rclone.conf, backup step flows (Google Drive with a wrong then right paste, password
  generated and confirmed after a wrong try, existing password not re-asked, nothing off-site → must confirm),
  SQLite labels point at a mounted folder.
- `shellcheck bin/homeserver` → clean (SC2016 disabled per function with reason: `$VAR`s expand in the DB container).
- `ansible-playbook --syntax-check` → ok; `ansible-lint --offline` → passed, `production` (repo creation moved to a handler).
- Template render: env files for local, rclone, s3 (secret with `/` and `+` kept), sftp; stale-destination cleanup
  removes only the deleted one.
- End-to-end with real restic 0.18.1 (arm64) in a scratch folder, fake `docker`, Python stand-in for `sqlite3 .backup`:
  `backup init` creates the USB repo, reports the broken one and exits 1, second init is a no-op; `run_backup`
  dumps the SQLite app, succeeds on USB, fails on the broken destination, exits 1 with `failed: broken`, writes
  `backup-usb.ok`; the snapshot contains the dump; `backup-info` prints URI + password; second run ok with
  2 snapshots kept. `restore_dumps` replaced a changed live DB with the dump and removed stale `-wal`/`-shm`.
  Full `restic restore --target /` needs root (lchown) → verified in T9.

### 2026-11-24 — T11, T12, T12b
- `bootstrap.sh`: Ubuntu 24.04/26.04 check, installs git/ansible-core/whiptail/python3-yaml, `REPO_URL` clone or copy
  of its own folder (keeps `.git`), first-boot hooks, setup prompt read from `/dev/tty` so `curl | bash` works.
- `bin/reset` (plan/execute) + `homeserver reset|reset-execute|clean`; reset's wipe runs in
  `systemd-run --unit=homeserver-reset` and the caller follows the log.
- Design adjustments recorded in design.md: no package purge when the installer's package list is missing
  (instead of guessing); openssh conffiles and the SSH drop-in are kept; folder defaults live in `bin/reset`
  (`DEFAULT_ACTIONS`) instead of `group_vars`; `--reconfigure` brings the first-boot questions back instead of
  running the wizard inside the detached unit (no terminal there).
- `python3 -B -m unittest discover -s tests` → 45 tests OK. New `tests/test_reset.py`: installed-package parsing
  from dpkg status, purge list (keeps git/ansible-core/linux-*, strips `:amd64`), changed-conffile parsing,
  users to remove (admin, system and nobody kept), protected paths (13 refused incl. `/`, `/home/<admin>`,
  `/opt`, `/opt/homeserver/bin`, `/mnt/backup`, `/etc/ssh`, a relative path, a symlink to `/etc`,
  `/srv/../etc/homeserver`; 5 data paths allowed), mount point remove → clean, folder actions on a scratch tree
  (clean keeps the folder, remove doesn't follow a symlink out, a kept subfolder survives its parent's
  remove/clean, missing folders are skipped), plan text for reset/clean/missing installer list.
- `shellcheck bin/homeserver bootstrap.sh` → clean.
- Not verified yet (needs root on a messed-up VM, T13): plan building on a real system, the picker screens,
  apt purge/reinstall, user removal, the detached unit surviving an SSH drop, re-apply afterwards.
- Fix before first real use (adopting an existing 24.04 server): the admin was assumed to be UID 1000; on a laptop
  set up by hand the owner may be another UID and would have been deleted with its ~/.ssh. Now the account that ran
  `sudo` is the admin (plan records it; shown as "Kept: your account (…)"). Tests: sudo user kept when it isn't 1000,
  `admin_account()` follows `SUDO_USER`. 47 tests OK.

### 2026-11-25 — no published ports, cloudflared in Docker (user decision)
- Every stack joins the external `homeserver` network (created by the stacks role with subnet 172.30.0.0/24); all
  `ports:` removed; Beszel agent moved off host networking (`HUB_URL: http://beszel:8090`); new `stacks/tunnel`
  (cloudflared, token from `.env`, `host.docker.internal:host-gateway`), started only when `CF_TUNNEL_TOKEN` is set;
  host `cloudflared` role removed; ufw allows SSH from the Docker subnet; `homeserver status` lists containers.
- `python3 -B -m unittest discover -s tests` → 48 OK. `test_stacks.py` now checks: no `ports`/`network_mode` on any
  service, every service and stack on the external `homeserver` network, tunnel-target comments name real containers.
- `ansible-playbook --syntax-check` ok; `ansible-lint --offline` → `production`; shellcheck clean; tunnel `.env`
  render keeps the token's `==`.

### 2026-11-25 — first real run (hand-installed 24.04 server)
- User hit "another homeserver command is running" right after bootstrap. `take_lock` now names the holder
  (`fuser` → `ps -o pid,etime,args`) and says how to follow or stop it. Checked with a held lock in a scratch folder.
  `confirm-network` doesn't take the lock, so a pending network rollback can always be confirmed.
- Bug found on the real server: choosing a new static address over SSH dropped the session while the wizard
  waited for "Keep these settings?", so `homeserver apply` never ran (Docker missing, setup not finished) and the
  dead wizard kept the lock. Fix: when the change can cut the session (`ssh_will_drop`: new static address, or DHCP),
  the wizard writes `/var/lib/homeserver/apply-after-confirm`, shows the reconnect instructions, ignores SIGHUP while
  `netplan apply` runs, and exits 20; `homeserver setup`/`firstboot` then stop without starting the install, and
  `homeserver confirm-network` keeps the settings and runs the apply. A rollback removes the marker.
  Tests: 4 new `ssh_will_drop` cases → 52 OK; shellcheck clean.
- Bug found on the real server: `bootstrap.sh` copied the Mac checkout with `.git` but no remote, so `git pull`
  failed and `homeserver apply` stopped before Ansible. `update_repo` now pulls only when the branch has an
  upstream, otherwise applies the copy. `bootstrap.sh` extracts with `--no-same-owner` so `/opt/homeserver` is
  root-owned. Checked in a scratch folder: copy without upstream → applied as is; clone with upstream → pulled;
  copy without `.git` → applied as is. shellcheck clean.
- Bug found on the real server: `power` failed with "Destination directory /etc/systemd/logind.conf.d does not exist"
  (copy doesn't create parents; a fresh 24.04 has no such folder). All `dest:` paths checked: `power` now creates
  `/etc/systemd/logind.conf.d` and `/etc/default/grub.d`, `docker` creates `/etc/apt/keyrings` and `/etc/docker`;
  the rest are always present or created earlier. syntax-check ok, ansible-lint `production`.
- Bug found on the real server: writing `/sys/module/kernel/parameters/consoleblank` fails ("Permission denied",
  the parameter is read-only). Removed the runtime step; `consoleblank=60` on the kernel command line applies from
  the next boot (design updated). syntax-check ok, ansible-lint `production`.

### 2026-11-25 — T14 password gate (user decision)
- Real Caddy v2.10.2 (arm64) with the repo's Caddyfile: `caddy validate` → valid. Run on a test port with the app names
  pointed at 6 local test servers: no password / wrong password / wrong user → 401; right password → each of home.,
  beszel., uptime., logs., dockge., backup. reaches its own app (200); `home.example.co.id` works; `homex.` and unknown
  hosts → 404 page, and only after the password. First version used `host home.*`, which only matches one extra label
  (every real hostname got the 404) → switched to `header_regexp Host ^home\.`.
- Gate hash logic run as a scratch playbook with a stand-in `docker`: new password → hashed (1 docker call, changed);
  same password again → 0 docker calls, changed=0; changed password → re-hashed.
- `python3 -B -m unittest discover -s tests` → 52 OK (`test_stacks`: gate routes exactly the 6 web apps to real
  containers, nothing else is routed, `basic_auth` present; secrets order now includes GATE_USER/GATE_PASSWORD).
  ansible-lint `production`, syntax-check ok.
- 2026-11-25, real server (T10, part): `busctl get-property … HandleLidSwitch HandleLidSwitchExternalPower
  HandleLidSwitchDocked` → `ignore` ×3; `systemctl is-enabled sleep.target suspend.target hibernate.target` → `masked` ×3.
  logind journal during a lid test: `Lid closed.` / `Lid opened.` ×2, then `Lid closed.` at 06:58:56 and a new SSH
  session accepted at 06:59:55 with the lid still closed; no suspend lines. Short test (~1 min) passed.
  Still to do for T10: lid closed 30 min, reboot, tunnel back, real backup + restore.
- 2026-11-25, real server: Dozzle's setup screen warned "/data is not mounted" (users/settings would be lost on
  recreate). `stacks/logs` now mounts `${HOMESERVER_DATA}/dozzle:/data` (also backed up nightly). Docker socket
  stays read-only, so Dozzle's container actions/shell stay off. Tests: 52 OK.

### 2026-11-26 — T15 app switch (user decision)
- Decisions (asked): identity provider Pocket ID (optional install); Komodo database FerretDB (no AVX needed, Postgres
  dump); password gate removed; nightly restic backup and the Backrest UI kept; Watchtower removed.
- Checked upstream before writing: Komodo v2 FerretDB compose (postgres-documentdb + ferretdb + core + periphery,
  `PERIPHERY_CORE_ADDRESS=ws://core:9120`, `PERIPHERY_CONNECT_AS`, keys in `/config/keys`, root dir same path
  inside/outside), Komodo compose.env variables (init admin, registration, OIDC provider/client), Nexterm docs
  (`nexterm/aio`, port 6989, `ENCRYPTION_KEY` from `openssl rand -hex 32`, host network only needed for WoL/localhost),
  Pocket ID (only `ENCRYPTION_KEY` required, `APP_URL`, `/app/data`, port 1411, `TRUST_PROXY`).
- `python3 -B -m unittest discover -s tests` → 54 OK. New/changed: tunnel targets in comments match containers and the
  tunnel comment (komodo-core:9120, nexterm:6989, backrest:9898, pocket-id:1411); Komodo Periphery root is the same
  path inside and out; generated secrets listed empty in the example; secrets screen asks only the 7 typed values,
  refuses an http URL with a path, strips a trailing slash, never asks generated/backup/Wi-Fi keys.
- Scratch playbook (real role tasks, sample secrets.env): generated secrets filled only where empty, an existing
  Nexterm key kept, placeholders removed, second run changed=0 with secrets.env byte-identical; stale stack folders
  `beszel-old`, `gate` picked for shutdown; active stacks follow the settings (full → komodo + pocket-id + OIDC on;
  admin only → komodo, OIDC off, KOMODO_URL falls back to localhost; token only → tunnel, no komodo).
- ansible-lint `production`, syntax-check ok, shellcheck clean.
- Not verified yet (needs Docker, T9/T10): the images starting together, Periphery connecting to Core, FerretDB auth
  with the generated password, Pocket ID ↔ Komodo OIDC, Nexterm SSH to host.docker.internal, `homeserver update`.

- 2026-11-26 T13 real run: after reset, every image pull failed (`mkdir /var/lib/containerd/.../ingest: no such file or directory`): containerd kept running after its state folder was deleted. Fix: reset stops docker.socket/docker/containerd before deleting `/var/lib/docker` and `/var/lib/containerd`; the docker role starts containerd and docker. Server workaround: `systemctl restart containerd docker`. 54 tests OK, ansible-lint production passed.
- 2026-11-26 T13 real run: after reset the tunnel container had no internet (`homeserver` network 000, default bridge 301): two MASQUERADE rules for 172.30.0.0/24 on two bridges — the old network's bridge survived deleting /var/lib/docker and took the replies. Fix: reset deletes leftover `br-*`/`docker0` bridges and their NAT rules after removing Docker state. Server workaround: delete the stale bridge + its rule, restart docker.
- 2026-11-26 T15 real run: Komodo Core never came up — FerretDB crash-looped on `open /state/state.json: permission denied (running as 1000:1000)` because Docker created the bind folder as root; Core then exits (no database) and Periphery gets connection refused. Fix: stacks role creates `komodo/ferretdb-state` owned by 1000 (`stacks_owned_folders`); FerretDB 2.7.0 and postgres-documentdb 0.107.0~ferretdb~2.7.0 pinned by digest. 54 tests OK, ansible-lint production passed.
- 2026-11-26 AC-35 real run: first Pocket ID sign-in to Komodo failed with `User registration is disabled` — KOMODO_DISABLE_USER_REGISTRATION also blocks OIDC users. Fix: KOMODO_DISABLE_LOCAL_USER_REGISTRATION=true + KOMODO_DISABLE_OIDC_USER_REGISTRATION=false; new OIDC users stay disabled until an admin enables them.

### 2026-11-30 — T16 Docker repair/reinstall, optional discovered backups, minimal secrets (user decision)

- `homeserver docker repair` (stop → delete docker0/br-*/veth + Docker iptables rules/chains, ufw untouched →
  start → apply) and `docker reinstall --force [--confirm HOST]` (purge, delete state, network cleanup, arm
  `homeserver-after-boot.service`, reboot; after boot: apply, then `up -d` of Komodo stack folders). `reset` now
  ends with the same arm + reboot; `--reconfigure` hands over to the first-boot questions. The unit is also kept by
  reset (`KEEP_UNITS`) and installed by the base role and on the fly by `arm_after_boot`.
- Backups optional (wizard "Set up backups?" → no = no destinations, no timer, no Backrest; `backup-enabled`
  marker). `bin/backup-plan` discovers paths/dumps/excludes from `docker inspect`; dumps for postgres, mysql,
  mongo, redis by image or label, sqlite by label; `backup --plan`; optional `BACKUP_WEBHOOK_URL` JSON report;
  36-hour warning in `status` and the login message. Restore puts back every snapshot path except `/etc/homeserver`
  (copied to `restore/etc-homeserver`), then loads Postgres/MySQL/Mongo/SQLite dumps.
- `secrets.env.example` lists 4 required keys + the Pocket ID group (asked only after a yes); empty values are
  not written; backup/Wi-Fi keys are taken from a USB secrets.env when present.
- `python3 -B -m unittest discover -s tests`: 65 tests OK (new `tests/test_backup_plan.py`: image detection,
  bind/volume/system paths, DB data folders left to the dump, stopped DB copied, opt-out/exclude/sqlite labels,
  nesting, single files). shellcheck clean; `ansible-playbook --syntax-check` ok; ansible-lint `production` passed.
- Not verified yet (needs the server): a real reboot through `homeserver-after-boot.service`, `docker repair`
  on the broken-bridge state, dumps of the user's MySQL/Postgres/Redis stack and n8n/MinIO volumes, webhook to n8n.
