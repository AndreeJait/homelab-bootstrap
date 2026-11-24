---
feature: home-server-os
status: approved
approved: 2026-11-24
---

# Home Server OS — Tasks

- [ ] T1 Repo skeleton, `.gitignore`, `secrets.env.example`, pre-commit hook — AC-11, AC-23 — `.gitignore`, `.githooks/`
- [ ] T2 `autoinstall/user-data.tmpl` with storage confirmation + late-commands — AC-1, AC-2 — `autoinstall/`
- [ ] T3 `scripts/build-iso.sh` (Docker + xorriso, checksum verify, `--release`, `--yes-wipe`, repo on ISO, refuse secrets) — AC-1, AC-2 — `scripts/`
- [ ] T4 `bin/homeserver` + `homeserver-firstboot.service` — AC-3, AC-10 — `bin/`, `ansible/roles/base/`
- [ ] T4b Setup wizard: network (interfaces, DHCP/static recommendation, Wi-Fi scan), data disk, secrets, `host.yml` — AC-22 – AC-25 — `bin/setup-wizard`
- [ ] T5 Roles `base`, `network`, `power` — AC-4, AC-5 — `ansible/roles/{base,network,power}/`
- [ ] T6 Roles `docker`, `firewall` (+ 127.0.0.1 publish rule) — AC-6, AC-8 — `ansible/roles/{docker,firewall}/`
- [ ] T7 Role `cloudflared` — AC-7 — `ansible/roles/cloudflared/`
- [ ] T8 Roles `folders`, `stacks` + default stacks incl. Watchtower fork + opt-out labels — AC-9, AC-26 — `ansible/roles/{folders,stacks}/`, `stacks/`
- [ ] T8b `homeserver db-dump` + timer, DB labels on default stacks, Backrest stack with rendered config + snapshot-start hook — AC-28, AC-29, AC-33 — `bin/`, `stacks/backup/`, `ansible/roles/backup/`
- [ ] T8c Wizard backup step: destinations (USB, S3-compatible, SFTP, rclone/Google Drive), test upload, restic password screen — AC-30, AC-31 — `bin/setup-wizard`
- [ ] T8d `homeserver restore` — AC-32 — `bin/homeserver`
- [ ] T9 Test in a VM (QEMU/UTM) for both 24.04 and 26.04: build ISO, install offline, wizard (DHCP + static + wrong IP rollback), check every AC; run `homeserver apply` twice → `changed=0`; back up to MinIO (local S3) + a folder, wipe VM, restore, check app data and DBs — all ACs
- [ ] T10 Test on the real laptop: lid closed 30 min, reboot, tunnel back; real backup to USB disk + Google Drive and restore of one app — AC-4, AC-5, AC-7, AC-30, AC-32

- [ ] T11 `bootstrap.sh` (adopt) — AC-12 — `bootstrap.sh`
- [ ] T12 `homeserver reset`: plan builder, user removal (AC-27), `--reconfigure`, hostname prompt, backup, systemd-run re-exec, wipe steps, re-apply — AC-13 – AC-17 — `bin/homeserver`, `ansible/reset.yml`
- [ ] T12b Folder picker (whiptail + text fallback), `reset_folders` defaults, protected-path check, `homeserver clean` — AC-18 – AC-21 — `bin/homeserver`, `ansible/group_vars/all.yml`
- [ ] T13 Test reset in a VM that was "messed up" on purpose (extra packages, containers, users, edited netplan); verify plan output, wrong-hostname abort, SSH-drop survival, keep/clean/remove per folder, protected paths refused, symlink to `/etc` refused, mount point never removed, and that AC-4 – AC-9 pass after — AC-13 – AC-17

## Verification log

(record commands + results per task here)
